"""Phase 16 regression tests: one or more tests for each bug found in the stabilization audit.

STATUS: written in Phase 16 but NOT RUN (the project owner asked for code only, no test execution). They are
unverified until someone runs ``python -m pytest tests/test_phase16_regressions.py``.
UI-only fixes (B-07 MTK Flasher button state, B-08 Comparator, B-13 Logs "Open folder", B-14 lambda connect) need a
Qt GUI session and have no automated test; they are listed as NOT_TESTED in docs/PHASE16_KNOWN_ISSUES.md.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path

import pytest

from app.bootstrap import bootstrap
from app.event_bus import EventBus
from config.settings import SettingsManager
from core.mtk.flash_engine import validate_plan
from core.mtk.models import FlashMode, FlashPlan
from core.mtk.scatter_parser import parse_scatter_file
from database.database import Database
from database.repositories.repos import SessionRepository
from services.plugin_service import PluginService
from services.session_service import SessionService
from services.task_service import TaskService, TaskStatus
from utils.file_utils import safe_child_path


def _wait_final(task, timeout=5.0):
    end = time.monotonic() + timeout
    while task.status in (TaskStatus.QUEUED, TaskStatus.RUNNING, TaskStatus.PAUSED) and time.monotonic() < end:
        time.sleep(0.01)
    return task.status


# ---- B-01: path traversal through scatter file_name ---------------------------------------------------------
@pytest.mark.parametrize("name", ["../x.img", "..\\x.img", "a/../../x.img", "C:\\Windows\\x.img", "/etc/passwd",
                                  "\\\\server\\share\\x.img", "boot.img:stream", "bad\x01name.img", "", "   "])
def test_safe_child_path_rejects_escapes(tmp_path: Path, name: str):
    assert safe_child_path(tmp_path, name) is None


def test_safe_child_path_accepts_plain_and_nested_names(tmp_path: Path):
    assert safe_child_path(tmp_path, "boot.img") == tmp_path / "boot.img"
    assert safe_child_path(tmp_path, "sub/boot.img") == tmp_path / "sub" / "boot.img"
    assert safe_child_path(tmp_path, "sub\\boot.img") == tmp_path / "sub" / "boot.img"


def test_scatter_with_traversal_name_is_flagged(firmware_dir: Path, tmp_path: Path):
    (tmp_path / "outside.img").write_bytes(b"\x00" * 16)
    scatter = firmware_dir / "MT6765_Android_scatter.txt"
    scatter.write_text(scatter.read_text().replace("file_name: boot.img", "file_name: ../outside.img"))
    sc = parse_scatter_file(scatter)
    boot = next(p for p in sc.partitions if p.name == "boot")
    assert boot.file_status == "Unsafe path"          # the file exists, but outside the firmware folder
    assert any("outside the firmware folder" in i.message for i in sc.errors)


def test_validate_plan_rejects_path_outside_firmware_folder(firmware_dir: Path, tmp_path: Path):
    (tmp_path / "outside.img").write_bytes(b"\x00" * 16)
    sc = parse_scatter_file(firmware_dir / "MT6765_Android_scatter.txt")
    boot = next(p for p in sc.partitions if p.name == "boot")
    for hostile in ("../outside.img", str(tmp_path / "outside.img")):
        boot.file_name = hostile                       # tampered after parsing: validate_plan must not trust it
        plan = FlashPlan(sc, str(firmware_dir), ["boot"], FlashMode.DOWNLOAD_ONLY, "", "", "", 1, False, False)
        problems = validate_plan(plan)
        assert any("outside the firmware folder" in p for p in problems), (hostile, problems)


# ---- B-02: valid JSON with wrong types must not crash settings ----------------------------------------------
def test_settings_with_wrong_json_types_fall_back(tmp_path: Path):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"theme": ["dark"], "operation_mode": 5, "log_level": {"a": 1}}))
    s = SettingsManager(p).load()                       # must not raise
    assert s.theme == "dark" and s.operation_mode == "simulation" and s.log_level == "INFO"
    assert len(s.warnings) >= 3


# ---- B-03 / B-04: task cancel and pause races -----------------------------------------------------------------
def test_cancelled_queued_task_never_runs():
    svc = TaskService(EventBus(), workers=1)
    gate, ran = threading.Event(), threading.Event()
    try:
        svc.submit("blocker", "t", lambda c: gate.wait(3))
        queued = svc.submit("queued", "t", lambda c: ran.set())
        svc.cancel(queued.id)
        gate.set()
        time.sleep(0.3)                                 # give the worker every chance to pick it up
        assert queued.status is TaskStatus.CANCELLED
        assert not ran.is_set()
    finally:
        gate.set()
        svc.shutdown()


def test_pause_and_resume_on_finished_task_do_nothing():
    svc = TaskService(EventBus(), workers=1)
    try:
        t = svc.submit("quick", "t", lambda c: 1)
        assert _wait_final(t) is TaskStatus.COMPLETED
        svc.pause(t.id)
        assert t.status is TaskStatus.COMPLETED         # a finished task must never turn PAUSED
        svc.resume(t.id)
        assert t.status is TaskStatus.COMPLETED
    finally:
        svc.shutdown()


# ---- B-05: shutdown reporting and isolation -------------------------------------------------------------------
def test_task_shutdown_returns_empty_list_when_idle():
    svc = TaskService(EventBus(), workers=2)
    assert svc.shutdown(2.0) == []


def test_task_shutdown_reports_threads_that_ignore_cancel():
    svc = TaskService(EventBus(), workers=1)
    release = threading.Event()
    started = threading.Event()

    def stubborn(ctx):                                  # never calls ctx.check(), so it cannot be cancelled
        started.set()
        release.wait(5)

    try:
        svc.submit("stubborn", "t", stubborn)
        assert started.wait(2)
        alive = svc.shutdown(0.2)
        assert alive and alive[0].startswith("task-worker-")
    finally:
        release.set()


def test_plugin_service_shutdown_deactivates_everything(tmp_path: Path):
    from tests.test_services import write_plugin

    root = tmp_path / "plugins"
    write_plugin(root)
    sm = SettingsManager(tmp_path / "s.json")
    sm.load()
    svc = PluginService(root, sm)
    m = svc.discover()[0]
    svc.set_enabled("demo", True)
    svc.grant("demo", "firmware.read", True)
    svc.activate(m)
    assert "demo" in svc.active
    svc.shutdown()
    assert svc.active == {}


def test_bootstrap_shutdown_still_closes_database_when_task_service_fails(tmp_path: Path, monkeypatch):
    res = bootstrap(tmp_path, force_portable=True)
    tasks = res.container.resolve(TaskService)
    monkeypatch.setattr(tasks, "shutdown", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    res.shutdown()                                      # must not raise
    with pytest.raises(Exception):                      # the database connection is closed despite the failure
        res.container.resolve(Database).query("SELECT 1")


# ---- B-06: device monitor wake-up must not be lost ------------------------------------------------------------
def test_monitor_request_during_scan_is_not_lost():
    pytest.importorskip("PySide6")
    from workers.device_worker import DeviceMonitorThread

    class SlowManager:
        def __init__(self) -> None:
            self.count = 0
            self.first_started = threading.Event()
            self.gate = threading.Event()
            self.second_done = threading.Event()

        def scan(self):
            self.count += 1
            if self.count == 1:
                self.first_started.set()
                self.gate.wait(3)
            else:
                self.second_done.set()
            return object()

    mgr = SlowManager()
    mon = DeviceMonitorThread(mgr, 60_000)              # long interval: only an explicit request can trigger scan #2
    mon.start()
    try:
        assert mgr.first_started.wait(2)
        mon.request_scan()                              # arrives while scan #1 is still running
        mgr.gate.set()
        assert mgr.second_done.wait(2), "request_scan() made during a scan was lost"
    finally:
        assert mon.stop(3000) is True


# ---- B-09: session ids must not collide ----------------------------------------------------------------------
def test_session_id_does_not_repeat_after_a_row_is_removed(tmp_path: Path):
    db = Database(tmp_path / "n.db")
    try:
        svc = SessionService(SessionRepository(db))
        a = svc.start("simulation", {}, "s.txt", [], True)
        b = svc.start("simulation", {}, "s.txt", [], True)
        c = svc.start("simulation", {}, "s.txt", [], True)
        assert (a[-3:], b[-3:], c[-3:]) == ("001", "002", "003")
        db.execute("DELETE FROM sessions WHERE id=?", (b,))
        d = svc.start("simulation", {}, "s.txt", [], True)      # COUNT(*)+1 would give 003 again and violate the PK
        assert d[-3:] == "004"
    finally:
        db.close()


def test_concurrent_session_start_yields_unique_ids(tmp_path: Path):
    db = Database(tmp_path / "n.db")
    try:
        svc = SessionService(SessionRepository(db))
        ids: list[str] = []
        errors: list[BaseException] = []

        def work() -> None:
            try:
                ids.append(svc.start("simulation", {}, "s.txt", [], True))
            except BaseException as exc:                # noqa: BLE001 - collected for the assertion below
                errors.append(exc)

        threads = [threading.Thread(target=work) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(5)
        assert not errors and len(set(ids)) == 8
    finally:
        db.close()


# ---- B-10: damaged JSON in a stored session must not crash the page ----------------------------------------
def test_sessions_page_json_helper_tolerates_damaged_text():
    pytest.importorskip("qfluentwidgets")
    from ui.pages.sessions import _loads

    assert _loads('{"a": 1}', {}) == {"a": 1}
    assert _loads('{"a": [REDACTED}', {}) == {}
    assert _loads(None, []) == []


# ---- B-11: real-backend failures are logged, not swallowed ------------------------------------------------
def test_hardware_adapter_logs_real_backend_failure(caplog):
    from core.hardware.adapter import HardwareAdapter, HardwareBackend

    adapter = HardwareAdapter(HardwareBackend.SIMULATED)
    adapter.backend = HardwareBackend.REAL

    class Broken:
        def list_devices(self):
            raise OSError("adb exploded")

    adapter._real_adb = Broken()
    with caplog.at_level(logging.ERROR, logger="core.hardware.adapter"):
        assert adapter.discover_adb() == []
    assert "Real ADB discovery failed" in caplog.text


# ---- B-15: a single CompatibilityRepository implementation ---------------------------------------------------
def test_compatibility_repository_is_not_duplicated():
    from core.compatibility.repository import CompatibilityRepository as via_core
    from database.repositories.repos import CompatibilityRepository as canonical

    assert via_core is canonical


# ---- K-08: running on a Python newer than the declared target is flagged, not silent ---------------------
def test_runtime_report_flags_python_newer_than_target():
    import sys
    from app.runtime_check import check_runtime
    from config.constants import TESTED_PYTHON_MAX

    rep = check_runtime()
    assert rep.python_untested == ((sys.version_info.major, sys.version_info.minor) > TESTED_PYTHON_MAX)
