"""Application bootstrap: paths, settings, logging, services, DI container. Qt-free so it is testable."""
from __future__ import annotations

import logging
import sys
from dataclasses import dataclass
from pathlib import Path

from app.dependency_container import DependencyContainer
from app.event_bus import EventBus
from app.runtime_check import RuntimeReport, check_runtime
from config.constants import APP_NAME, APP_VERSION
from config.settings import AppPaths, SettingsManager, resolve_paths
from core.android.adb_manager import AdbManager
from core.android.fastboot_manager import FastbootManager
from core.android.platform_tools import locate
from core.devices.device_manager import DeviceManager
from core.devices.device_registry import (
    TOPIC_CONNECTED, TOPIC_DISCONNECTED, DeviceRegistry)
from core.safety import ModeGuard
from database.database import Database
from database.repositories.clone_repo import CloneRepository
from database.repositories.repos import (
    ActivityRepository, CompatibilityRepository, DeviceHistoryRepository, DeviceProfileRepository,
    FirmwareRepository, PresetRepository, SessionRepository, TaskRepository)
from services.logging_service import setup_logging
from services.clone_service import CloneService
from services.notification_service import NotificationService
from services.plugin_service import PluginService
from services.session_service import SessionService
from services.task_service import FINAL, TOPIC_TASK, Task, TaskService

log = logging.getLogger(__name__)


@dataclass
class BootstrapResult:
    container: DependencyContainer
    paths: AppPaths
    runtime: RuntimeReport
    log_file: Path
    project_root: Path
    interrupted_sessions: tuple[str, ...] = ()

    def shutdown(self) -> None:
        """Deactivate plugins, stop task workers, close the database. Each step is isolated, so a failure in one
        can never skip the next (the database must always be closed cleanly)."""
        try:
            self.container.resolve(PluginService).shutdown()
        except Exception:
            log.exception("Error while deactivating plugins")
        try:
            alive = self.container.resolve(TaskService).shutdown()
            if alive:
                log.warning("Task workers still running after the shutdown timeout: %s", ", ".join(alive))
        except Exception:
            log.exception("Error while stopping the task service")
        try:
            self.container.resolve(Database).close()
        except Exception:
            log.exception("Error while closing the database")


def bootstrap(project_root: Path, force_portable: bool | None = None) -> BootstrapResult:
    """Build everything the UI needs. Non-fatal issues are logged, never hidden."""
    paths = resolve_paths(project_root, force_portable)
    paths.ensure()

    settings_manager = SettingsManager(paths.settings_file)
    settings = settings_manager.load()
    log_file = setup_logging(paths.logs_dir, settings.log_level)

    log.info("%s %s starting (portable=%s)", APP_NAME, APP_VERSION, paths.portable)
    log.info("Python %s on %s", sys.version.split()[0], sys.platform)
    for w in settings.warnings:
        log.warning("Settings: %s", w)

    runtime = check_runtime()
    for dep in runtime.missing_required:
        log.error("Missing required dependency: %s (pip install %s)", dep.module, dep.requirement)
    for dep in runtime.missing_optional:
        log.info("Optional dependency not installed: %s", dep.requirement)
    if not runtime.python_ok:
        log.error("Unsupported Python %s", runtime.python_version)
    elif runtime.python_untested:
        log.warning("Python %s is newer than the declared target range (3.11-3.13); "
                    "PySide6 / Fluent-Widgets / PyInstaller compatibility is unverified.", runtime.python_version)

    bus = EventBus()
    db = Database(paths.data_dir / "nexus.db")
    activity, devhist = ActivityRepository(db), DeviceHistoryRepository(db)

    backup_path = db.backup_if_stale()
    if backup_path:
        log.info("Database backup ensured: %s", backup_path.name)
    if db.recovery_note:
        log.warning("Database recovery: %s", db.recovery_note)
        activity.add("database", db.recovery_note, "WARNING")

    guard = ModeGuard(lambda: settings_manager.settings.operation_mode)
    adb_path = lambda: locate("adb", settings_manager.settings.adb_path)            # noqa: E731
    fb_path = lambda: locate("fastboot", settings_manager.settings.fastboot_path)    # noqa: E731
    adb, fastboot = AdbManager(adb_path, guard), FastbootManager(fb_path, guard)

    def adb_provider():
        return adb.list_devices() if adb.available else []

    def fb_provider():
        return fastboot.list_devices() if fastboot.available else []

    registry = DeviceRegistry(bus)
    devices = DeviceManager(registry, adb_provider, fb_provider)
    tasks = TaskService(bus, TaskRepository(db))

    bus.subscribe(TOPIC_CONNECTED, lambda d: (
        devhist.add(d.kind.value, d.vendor.value, d.label, d.masked_serial, "connected"),
        activity.add("device", f"Connected: {d.kind.value} {d.label} {d.masked_serial}")))
    bus.subscribe(TOPIC_DISCONNECTED, lambda d: (
        devhist.add(d.kind.value, d.vendor.value, d.label, d.masked_serial, "disconnected"),
        activity.add("device", f"Disconnected: {d.kind.value} {d.label} {d.masked_serial}")))

    def on_task(t: Task) -> None:
        if t.status in FINAL and not t.internal:
            activity.add(t.type, f"{t.name}: {t.status.value}" + (f" - {t.error}" if t.error else ""),
                         "ERROR" if t.status.value == "FAILED" else "INFO")

    bus.subscribe(TOPIC_TASK, on_task)

    sessions = SessionService(SessionRepository(db))
    interrupted = tuple(sessions.reconcile_interrupted())
    for sid in interrupted:
        log.warning("Session %s was interrupted by an unexpected stop; marked for inspection", sid)
        activity.add("session", f"Session {sid} was interrupted; check the device before continuing", "WARNING")

    c = DependencyContainer()
    clone_repo = CloneRepository(db)
    for key, obj in (
        (AppPaths, paths), (SettingsManager, settings_manager), (EventBus, bus), (RuntimeReport, runtime),
        (Database, db), (ModeGuard, guard), (AdbManager, adb), (FastbootManager, fastboot),
        (DeviceRegistry, registry), (DeviceManager, devices), (TaskService, tasks),
        (ActivityRepository, activity), (DeviceHistoryRepository, devhist), (DeviceProfileRepository, DeviceProfileRepository(db)),
        (FirmwareRepository, FirmwareRepository(db)),
        (CompatibilityRepository, CompatibilityRepository(db)),
        (CloneRepository, clone_repo),
        (CloneService, CloneService(clone_repo, tasks, paths.data_dir / "clones", adb, fastboot)),
        (PresetRepository, PresetRepository(db)), (NotificationService, NotificationService(bus)),
        (SessionService, sessions),
        (PluginService, PluginService(project_root / "plugins", settings_manager)),
    ):
        c.register_instance(key, obj)
    return BootstrapResult(c, paths, runtime, log_file, project_root, interrupted)
