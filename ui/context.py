"""Shared UI context passed to every page (access to services without globals)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from app.bootstrap import BootstrapResult
from config.settings import AppSettings, SettingsManager
from core.android.adb_manager import AdbManager
from core.android.fastboot_manager import FastbootManager
from core.devices.device_manager import DeviceManager
from core.safety import ModeGuard
from database.database import Database
from database.repositories.repos import (
    ActivityRepository, FirmwareRepository, PresetRepository, SessionRepository, TaskRepository)
from services.notification_service import NotificationService
from services.plugin_service import PluginService
from services.session_service import SessionService
from services.task_service import TaskService
from workers.base_worker import EventBridge, UiBridge
from workers.device_worker import DeviceMonitorThread


@dataclass
class UiContext:
    boot: BootstrapResult
    navigate: Callable[[str], None]
    ui: UiBridge
    events: EventBridge
    monitor: DeviceMonitorThread

    def _r(self, t):
        return self.boot.container.resolve(t)

    @property
    def bus(self):
        from app.event_bus import EventBus
        return self._r(EventBus)

    @property
    def settings_manager(self) -> SettingsManager:
        return self._r(SettingsManager)

    @property
    def settings(self) -> AppSettings:
        return self.settings_manager.settings

    @property
    def tasks(self) -> TaskService:
        return self._r(TaskService)

    @property
    def devices(self) -> DeviceManager:
        return self._r(DeviceManager)

    @property
    def guard(self) -> ModeGuard:
        return self._r(ModeGuard)

    @property
    def adb(self) -> AdbManager:
        return self._r(AdbManager)

    @property
    def fastboot(self) -> FastbootManager:
        return self._r(FastbootManager)

    @property
    def db(self) -> Database:
        return self._r(Database)

    @property
    def activity(self) -> ActivityRepository:
        return self._r(ActivityRepository)

    @property
    def firmware_repo(self) -> FirmwareRepository:
        return self._r(FirmwareRepository)

    @property
    def presets(self) -> PresetRepository:
        return self._r(PresetRepository)

    @property
    def sessions(self) -> SessionService:
        return self._r(SessionService)

    @property
    def notifier(self) -> NotificationService:
        return self._r(NotificationService)

    @property
    def plugins(self) -> PluginService:
        return self._r(PluginService)

    @property
    def task_history(self) -> TaskRepository:
        return TaskRepository(self.db)

    @property
    def clone(self):
        from services.clone_service import CloneService
        return self._r(CloneService)

    def toast(self, level: str, title: str, message: str = "") -> None:
        self.notifier.notify(level, title, message)

    def output_dir(self):
        from pathlib import Path
        s = self.settings.output_dir.strip()
        return Path(s) if s else self.boot.paths.data_dir / "output"
