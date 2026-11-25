from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

from app.event_bus import EventBus
from config.settings import SettingsManager
from core.diagnostics.error_analyzer import FailureCategory, classify_failure
from core.diagnostics.recovery_assistant import advise
from core.errors import NexusError
from database.database import MIGRATIONS, Database
from database.repositories.repos import ActivityRepository, PresetRepository, SessionRepository, TaskRepository
from plugins.registry import discover
from services.plugin_service import PluginService
from services.session_service import SessionService
from services.task_service import TaskService, TaskStatus
from utils.process_utils import run_command


def wait_final(task, timeout=5.0):
    end = time.monotonic() + timeout
    while task.status in (TaskStatus.QUEUED, TaskStatus.RUNNING, TaskStatus.PAUSED) and time.monotonic() < end:
        time.sleep(0.01)
    return task.status


@pytest.fixture
def tasks():
    svc = TaskService(EventBus(), workers=2)
    yield svc
    svc.shutdown(1)


def test_task_success_and_progress(tasks):
    seen = []
    tasks._bus.subscribe("task.updated", lambda t: seen.append(t.progress))

    def fn(ctx):
        ctx.progress(50, "half")
        return 42

    t = tasks.submit("job", "Test", fn)
    assert wait_final(t) is TaskStatus.COMPLETED and t.result == 42 and t.progress == 100
    assert 50 in seen


def test_task_failure_and_exception_propagation(tasks):
    def bad(ctx):
        raise NexusError("E1003", "gone")

    t = tasks.submit("bad", "Test", bad)
    assert wait_final(t) is TaskStatus.FAILED and "E1003" in t.error
    t2 = tasks.submit("crash", "Test", lambda c: 1 / 0)
    assert wait_final(t2) is TaskStatus.FAILED and "ZeroDivisionError" in t2.error


def test_cancel_running_task(tasks):
    def loop(ctx):
        while True:
            ctx.check()
            time.sleep(0.01)

    t = tasks.submit("loop", "Test", loop)
    time.sleep(0.1)
    tasks.cancel(t.id)
    assert wait_final(t) is TaskStatus.CANCELLED


def test_task_timeout(tasks):
    def loop(ctx):
        while True:
            ctx.check()
            time.sleep(0.01)

    t = tasks.submit("slow", "Test", loop, timeout=0.1)
    assert wait_final(t) is TaskStatus.FAILED and "E1008" in t.error


def test_pause_resume(tasks):
    def work(ctx):
        for _ in range(20):
            ctx.check()
            time.sleep(0.01)
        return "ok"

    t = tasks.submit("p", "Test", work)
    time.sleep(0.03)
    tasks.pause(t.id)
    assert t.status is TaskStatus.PAUSED
    tasks.resume(t.id)
    assert wait_final(t) is TaskStatus.COMPLETED


def test_retry_rules(tasks):
    t = tasks.submit("f", "Test", lambda c: 1 / 0)
    wait_final(t)
    r = tasks.retry(t.id)
    assert r.id != t.id
    d = tasks.submit("destructive", "Flashing Operation", lambda c: 1 / 0, destructive=True)
    wait_final(d)
    with pytest.raises(NexusError) as e:
        tasks.retry(d.id)
    assert e.value.code == "E3004"
    ok = tasks.submit("ok", "Test", lambda c: 1)
    wait_final(ok)
    with pytest.raises(ValueError):
        tasks.retry(ok.id)


def test_export_log(tasks, tmp_path):
    t = tasks.submit("log", "Test", lambda c: c.log("hello"))
    wait_final(t)
    p = tasks.export_log(t.id, tmp_path / "t.log")
    assert "hello" in p.read_text()


# ---- database
def test_database_migrations_and_persistence(tmp_path):
    p = tmp_path / "n.db"
    db = Database(p)
    assert db.version == len(MIGRATIONS)
    ActivityRepository(db).add("x", "hello")
    PresetRepository(db).save("pre", "mtk", {"a": 1})
    db.close()
    db2 = Database(p)
    assert db2.version == len(MIGRATIONS)
    assert ActivityRepository(db2).recent(5)[0]["message"] == "hello"
    assert PresetRepository(db2).load("pre") == {"a": 1}
    assert PresetRepository(db2).load("nope") is None
    db2.close()


def test_newer_database_is_refused(tmp_path):
    db = Database(tmp_path / "n.db")
    db.execute(f"PRAGMA user_version={len(MIGRATIONS) + 5}")
    db.close()
    with pytest.raises(RuntimeError):
        Database(tmp_path / "n.db")


def test_sessions_and_task_repo(tmp_path):
    db = Database(tmp_path / "n.db")
    svc = SessionService(SessionRepository(db))
    a = svc.start("simulation", {"port": "COM3"}, "scatter.txt", ["boot"], True)
    b = svc.start("simulation", {}, "s.txt", [], True)
    assert a.endswith("-001") and b.endswith("-002")
    svc.finish(a, "COMPLETED", ["l1", "l2"])
    row = svc.get(a)
    assert row["result"] == "COMPLETED" and row["logs"] == "l1\nl2" and json.loads(row["partitions_json"]) == ["boot"]
    repo = TaskRepository(db)
    repo.save({"id": "t1", "name": "n", "type": "T", "status": "FAILED", "error": "x"})
    assert repo.history()[0]["status"] == "FAILED"


# ---- plugins
def write_plugin(root: Path, name="demo", caps=("firmware.read",), extra=None):
    d = root / name
    d.mkdir(parents=True)
    manifest = {"name": name, "version": "1.0", "entrypoint": "main.py", "dependencies": [],
                "supported_platforms": [sys.platform], "capabilities": list(caps)}
    manifest.update(extra or {})
    (d / "plugin.json").write_text(json.dumps(manifest))
    (d / "main.py").write_text("from plugins.plugin_interface import NexusPlugin\n"
                               "class Plugin(NexusPlugin):\n    def activate(self, ctx):\n        self.ok = ctx.has('firmware.read')\n")
    return d


def test_plugin_discovery_validation(tmp_path):
    write_plugin(tmp_path, "good")
    write_plugin(tmp_path, "bad", caps=("root.everything",))
    write_plugin(tmp_path, "escape", extra={"entrypoint": "../x.py"})
    found = {m.name: m for m in discover(tmp_path)}
    assert found["good"].valid
    assert not found["bad"].valid and any("unknown capability" in p for p in found["bad"].problems)
    assert not found["escape"].valid


def test_plugin_permissions(tmp_path):
    root = tmp_path / "plugins"
    write_plugin(root)
    sm = SettingsManager(tmp_path / "s.json")
    sm.load()
    svc = PluginService(root, sm)
    m = svc.discover()[0]
    with pytest.raises(ValueError):                       # not enabled
        svc.activate(m)
    svc.set_enabled("demo", True)
    with pytest.raises(ValueError):                       # enabled but capability not granted
        svc.activate(m)
    svc.grant("demo", "firmware.read", True)
    svc.activate(m)
    assert svc.active["demo"].ok is True
    with pytest.raises(ValueError):                       # hardware capability blocked outside Hardware Mode
        svc.grant("demo", "hardware", True)
    svc.set_enabled("demo", False)
    assert "demo" not in svc.active
    assert SettingsManager(tmp_path / "s.json").load().plugin_grants == {"demo": ["firmware.read"]}


# ---- recovery assistant / process utils
@pytest.mark.parametrize("text,cat", [
    ("Device disconnected while writing boot", FailureCategory.DEVICE_DISCONNECTED),
    ("Timeout while writing system", FailureCategory.TIMEOUT),
    ("Image 'x.img' for 'boot' is missing", FailureCategory.MISSING_FILE),
    ("partitions overlap in scatter", FailureCategory.PARTITION_MAPPING),
    ("authentication failed", FailureCategory.AUTH_FAILURE),
    ("something odd", FailureCategory.UNKNOWN),
])
def test_failure_classification(text, cat):
    assert classify_failure(text) is cat


def test_recovery_advice_has_all_fields():
    a = advise("line1\nTimeout while writing boot")
    assert a.category is FailureCategory.TIMEOUT and "Timeout" in a.error_description
    assert a.possible_cause and a.recommended_diagnostic and a.safe_next_step


def test_run_command_ok_timeout_missing():
    ok = run_command([sys.executable, "-c", "print('hi')"])
    assert ok.ok and ok.stdout.strip() == "hi"
    slow = run_command([sys.executable, "-c", "import time; time.sleep(5)"], timeout=0.3)
    assert slow.timed_out and not slow.ok
    gone = run_command(["definitely-not-a-real-binary-xyz"])
    assert gone.error and not gone.ok
    big = run_command([sys.executable, "-c", "print('x'*5000)"], max_output=100)
    assert big.truncated and len(big.stdout) == 100
