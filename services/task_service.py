"""Task queue: background execution with progress, cancel, pause, retry (non-destructive only), and history."""
from __future__ import annotations

import logging
import queue
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Callable

from app.event_bus import EventBus
from core.errors import NexusError
from services.logging_service import reset_operation_id, set_operation_id

log = logging.getLogger(__name__)
TOPIC_TASK = "task.updated"
MAX_KEPT_TASKS = 200   # finished tasks beyond this are dropped from memory (history stays in the database)


class TaskStatus(str, Enum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


FINAL = {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED}


class TaskContext:
    """Handed to the task function. All methods are safe to call from the worker thread."""

    def __init__(self, task: "Task", service: "TaskService") -> None:
        self._t, self._s = task, service

    @property
    def cancel_event(self) -> threading.Event:
        return self._t.cancel_event

    @property
    def cancelled(self) -> bool:
        return self._t.cancel_event.is_set()

    def check(self) -> None:
        """Call regularly: honours pause, cancel and timeout."""
        self._t.resume_event.wait()
        if self.cancelled:
            raise NexusError("E1006")
        if self._t.deadline is not None and time.monotonic() > self._t.deadline:
            raise NexusError("E1008", f"task '{self._t.name}' exceeded its time limit")

    def progress(self, percent: float, message: str = "") -> None:
        self._t.progress = max(0.0, min(100.0, percent))
        if message:
            self._t.message = message
        self._s._emit(self._t)

    def log(self, message: str) -> None:
        self._t.log.append(f"[{datetime.now():%H:%M:%S}] {message}")
        log.info(message, extra={"tag": self._t.type.upper()})


@dataclass
class Task:
    id: str
    name: str
    type: str
    fn: Callable[[TaskContext], Any] = field(repr=False)
    destructive: bool = False
    timeout: float | None = None
    status: TaskStatus = TaskStatus.QUEUED
    progress: float = 0.0
    message: str = ""
    error: str = ""
    result: Any = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    log: list[str] = field(default_factory=list)
    cancel_event: threading.Event = field(default_factory=threading.Event, repr=False)
    resume_event: threading.Event = field(default_factory=threading.Event, repr=False)
    deadline: float | None = None
    internal: bool = False   # housekeeping probes: hidden from Task Manager, not persisted unless they fail
    on_done: Callable[["Task"], None] | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        self.resume_event.set()

    @property
    def duration(self) -> float | None:
        if self.started_at is None:
            return None
        return ((self.finished_at or datetime.now()) - self.started_at).total_seconds()

    def as_record(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "type": self.type, "status": self.status.value,
                "started": self.started_at.isoformat(timespec="seconds") if self.started_at else None,
                "finished": self.finished_at.isoformat(timespec="seconds") if self.finished_at else None,
                "error": self.error, "log": "\n".join(self.log)}


class TaskService:
    def __init__(self, bus: EventBus, repo: Any | None = None, workers: int = 3) -> None:
        self._bus, self._repo = bus, repo
        self._tasks: dict[str, Task] = {}
        self._order: list[str] = []
        self._q: "queue.Queue[Task | None]" = queue.Queue()
        self._lock = threading.RLock()
        self._threads = [threading.Thread(target=self._loop, name=f"task-worker-{i}", daemon=True)
                         for i in range(workers)]
        for t in self._threads:
            t.start()

    # ---- API
    def submit(self, name: str, type_: str, fn: Callable[[TaskContext], Any], destructive: bool = False,
               timeout: float | None = None, on_done: Callable[[Task], None] | None = None,
               internal: bool = False) -> Task:
        task = Task(uuid.uuid4().hex[:8], name, type_, fn, destructive, timeout, internal=internal, on_done=on_done)
        with self._lock:
            self._tasks[task.id] = task
            self._order.append(task.id)
            self._prune()
        self._emit(task)
        self._q.put(task)
        return task

    def get(self, task_id: str) -> Task | None:
        return self._tasks.get(task_id)

    def list(self, include_internal: bool = False) -> list[Task]:
        with self._lock:
            tasks = [self._tasks[i] for i in reversed(self._order)]
        return tasks if include_internal else [t for t in tasks if not t.internal]

    def _prune(self) -> None:
        """Caller holds the lock. Drop the oldest *finished* tasks once the cap is exceeded."""
        excess = len(self._order) - MAX_KEPT_TASKS
        if excess <= 0:
            return
        keep: list[str] = []
        for tid in self._order:
            if excess > 0 and self._tasks[tid].status in FINAL:
                del self._tasks[tid]
                excess -= 1
            else:
                keep.append(tid)
        self._order = keep

    def cancel(self, task_id: str) -> None:
        t = self._tasks[task_id]
        with self._lock:                    # same lock as the worker's claim in _loop: no cancelled task can start
            t.cancel_event.set()
            t.resume_event.set()
            queued = t.status is TaskStatus.QUEUED
            if queued:
                t.status = TaskStatus.CANCELLED      # claimed here, so the worker loop skips it
        if queued:
            self._finish(t, TaskStatus.CANCELLED, "")

    def pause(self, task_id: str) -> None:
        t = self._tasks[task_id]
        with self._lock:                    # _finish takes the same lock: a finished task can never turn PAUSED
            if t.status is not TaskStatus.RUNNING:
                return
            t.resume_event.clear()
            t.status = TaskStatus.PAUSED
        self._emit(t)

    def resume(self, task_id: str) -> None:
        t = self._tasks[task_id]
        with self._lock:
            if t.status is not TaskStatus.PAUSED:
                return
            t.status = TaskStatus.RUNNING
            t.resume_event.set()
        self._emit(t)

    def retry(self, task_id: str) -> Task:
        """Re-submit a FAILED/CANCELLED task. Destructive hardware tasks are never retried automatically."""
        old = self._tasks[task_id]
        if old.status not in (TaskStatus.FAILED, TaskStatus.CANCELLED):
            raise ValueError("Only failed or cancelled tasks can be retried.")
        if old.destructive:
            raise NexusError("E3004", "Destructive operations must be started again manually, not retried.")
        return self.submit(old.name, old.type, old.fn, old.destructive, old.timeout, old.on_done, old.internal)

    def export_log(self, task_id: str, path: Path) -> Path:
        t = self._tasks[task_id]
        text = "\n".join([f"Task {t.id}: {t.name} [{t.type}] {t.status.value}", f"Error: {t.error or '-'}", "", *t.log])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8")
        return path

    def shutdown(self, wait: float = 3.0) -> list[str]:
        """Ask every task to stop and join the workers. Returns the names of threads that are still alive
        (a job that never calls ``ctx.check()`` or a blocking subprocess), so the caller can report them."""
        for t in self.list(include_internal=True):
            if t.status not in FINAL:
                t.cancel_event.set()
                t.resume_event.set()
        for _ in self._threads:
            self._q.put(None)
        end = time.monotonic() + wait
        for th in self._threads:
            th.join(max(0.0, end - time.monotonic()))
        return [th.name for th in self._threads if th.is_alive()]

    # ---- internals
    def _emit(self, task: Task) -> None:
        self._bus.publish(TOPIC_TASK, task)

    def _loop(self) -> None:
        while True:
            task = self._q.get()
            if task is None:
                return
            with self._lock:                # claim atomically; cancel() uses the same lock
                if task.status is not TaskStatus.QUEUED:
                    continue
                task.status, task.started_at = TaskStatus.RUNNING, datetime.now()
            self._run(task)

    def _run(self, task: Task) -> None:
        token = set_operation_id(task.id)
        with self._lock:
            if task.status is TaskStatus.QUEUED:     # normally already claimed by _loop
                task.status = TaskStatus.RUNNING
            task.started_at = task.started_at or datetime.now()
        task.deadline = time.monotonic() + task.timeout if task.timeout else None
        self._emit(task)
        ctx = TaskContext(task, self)
        try:
            task.result = task.fn(ctx)
            if task.cancel_event.is_set():
                self._finish(task, TaskStatus.CANCELLED, "")
            else:
                task.progress = 100.0
                self._finish(task, TaskStatus.COMPLETED, "")
        except NexusError as exc:
            status = TaskStatus.CANCELLED if exc.code == "E1006" else TaskStatus.FAILED
            self._finish(task, status, "" if status is TaskStatus.CANCELLED else str(exc))
        except Exception as exc:
            log.exception("Task %s crashed", task.id)
            self._finish(task, TaskStatus.FAILED, f"{type(exc).__name__}: {exc}")
        finally:
            reset_operation_id(token)

    def _finish(self, task: Task, status: TaskStatus, error: str) -> None:
        with self._lock:
            task.status, task.error, task.finished_at = status, error, datetime.now()
        if error:
            task.log.append(f"[{task.finished_at:%H:%M:%S}] ERROR {error}")
        self._emit(task)
        if self._repo is not None and (not task.internal or status is TaskStatus.FAILED):
            try:
                self._repo.save(task.as_record())
            except Exception:
                log.exception("Could not persist task %s", task.id)
        if task.on_done is not None:
            try:
                task.on_done(task)
            except Exception:
                log.exception("on_done callback failed for task %s", task.id)
