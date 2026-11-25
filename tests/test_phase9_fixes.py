"""Phase 9 fixes: cancel dispatch (F1/F2), interrupted-session reconciliation (F3), task buffer (F7), log masking (F8)."""
from __future__ import annotations

import logging
import threading
import time

from app.bootstrap import bootstrap
from app.event_bus import EventBus
from database.database import Database
from database.repositories.repos import SessionRepository
from services.session_service import SessionService
from services.task_dispatch import dispatch_result
from services.task_service import MAX_KEPT_TASKS, TaskService, TaskStatus
from utils.masking import mask_serial
from utils.process_utils import _mask_args, run_command


def _wait(task, timeout=5.0):
    end = time.time() + timeout
    while task.status not in (TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED) and time.time() < end:
        time.sleep(0.01)
    return task


def _calls():
    calls = []
    return calls, (lambda r: calls.append(("ok", r))), (lambda e: calls.append(("fail", e))), (lambda: calls.append(("cancel",)))


def test_every_final_status_reaches_exactly_one_callback():
    svc = TaskService(EventBus())
    try:
        ok = _wait(svc.submit("a", "t", lambda c: 42))
        bad = _wait(svc.submit("b", "t", lambda c: 1 / 0))
        started = threading.Event()

        def slow(c):
            started.set()
            while True:
                c.check()
                time.sleep(0.01)
        slow_task = svc.submit("c", "t", slow)
        assert started.wait(2)
        svc.cancel(slow_task.id)
        _wait(slow_task)
        for task, expected in ((ok, "ok"), (bad, "fail"), (slow_task, "cancel")):
            calls, on_ok, on_fail, on_cancel = _calls()
            dispatch_result(task, on_ok, on_fail, on_cancel)
            assert [c[0] for c in calls] == [expected], (task.name, calls)
    finally:
        svc.shutdown()


def test_cancel_of_queued_task_is_final_and_dispatched():
    svc = TaskService(EventBus(), workers=1)
    gate = threading.Event()
    try:
        svc.submit("blocker", "t", lambda c: gate.wait(3))
        queued = svc.submit("queued", "t", lambda c: 1)
        svc.cancel(queued.id)
        assert queued.status is TaskStatus.CANCELLED
        calls, *cbs = _calls()
        dispatch_result(queued, *cbs)
        assert calls == [("cancel",)]
    finally:
        gate.set()
        svc.shutdown()


def test_interrupted_sessions_are_marked_not_left_running(tmp_path):
    db = Database(tmp_path / "n.db")
    svc = SessionService(SessionRepository(db))
    hw = svc.start("hardware", {}, "x.txt", ["boot"], simulated=False)
    sim = svc.start("simulation", {}, "x.txt", ["boot"], simulated=True)
    done = svc.start("simulation", {}, "x.txt", ["boot"], simulated=True)
    svc.finish(done, "COMPLETED", ["ok"])
    assert set(svc.reconcile_interrupted()) == {hw, sim}
    assert svc.get(hw)["result"] == "REQUIRES_INSPECTION"      # device state unknown: never auto FAILED/SUCCESS
    assert svc.get(sim)["result"] == "INTERRUPTED"
    assert svc.get(done)["result"] == "COMPLETED"
    assert svc.reconcile_interrupted() == []                    # idempotent
    db.close()


def test_bootstrap_reconciles_after_simulated_crash(tmp_path):
    first = bootstrap(tmp_path, force_portable=True)
    sid = first.container.resolve(SessionService).start("hardware", {}, "s.txt", ["boot"], simulated=False)
    first.shutdown()                                            # session never finished = crash / forced close
    second = bootstrap(tmp_path, force_portable=True)
    try:
        assert sid in second.interrupted_sessions
        assert second.container.resolve(SessionService).get(sid)["result"] == "REQUIRES_INSPECTION"
    finally:
        second.shutdown()


def test_internal_tasks_hidden_and_not_persisted_unless_failed(tmp_path):
    db = Database(tmp_path / "n.db")
    from database.repositories.repos import TaskRepository
    repo = TaskRepository(db)
    svc = TaskService(EventBus(), repo)
    try:
        _wait(svc.submit("probe", "t", lambda c: 1, internal=True))
        _wait(svc.submit("probe-bad", "t", lambda c: 1 / 0, internal=True))
        _wait(svc.submit("user", "t", lambda c: 1))
        assert [t.name for t in svc.list()] == ["user"]
        assert {t.name for t in svc.list(include_internal=True)} == {"probe", "probe-bad", "user"}
        assert {r["name"] for r in repo.history()} == {"probe-bad", "user"}
    finally:
        svc.shutdown()
        db.close()


def test_finished_tasks_are_capped_but_active_ones_are_kept():
    svc = TaskService(EventBus(), workers=1)
    gate = threading.Event()
    try:
        running = svc.submit("long", "t", lambda c: gate.wait(10))
        time.sleep(0.1)
        for _ in range(MAX_KEPT_TASKS + 50):
            t = svc.submit("x", "t", lambda c: 1)
            svc.cancel(t.id)          # queued -> CANCELLED immediately (final)
        assert len(svc.list(include_internal=True)) <= MAX_KEPT_TASKS + 1
        assert svc.get(running.id) is running and running.status is TaskStatus.RUNNING
    finally:
        gate.set()
        svc.shutdown()


def test_serial_masked_in_logged_command(caplog):
    assert _mask_args(["adb", "-s", "ABCDEF123456", "shell"]) == ["adb", "-s", mask_serial("ABCDEF123456"), "shell"]
    with caplog.at_level(logging.DEBUG, logger="utils.process_utils"):
        run_command(["definitely-not-a-real-binary-xyz", "-s", "SECRETSERIAL99"])
    assert "SECRETSERIAL99" not in caplog.text
