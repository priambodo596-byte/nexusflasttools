"""Qt-free routing of a finished task to the right UI callback (completed / failed / cancelled)."""
from __future__ import annotations

from typing import Any, Callable

from services.task_service import Task, TaskStatus


def dispatch_result(task: Task, on_ok: Callable[[Any], None] | None, on_fail: Callable[[str], None],
                    on_cancel: Callable[[], None]) -> None:
    """Every final status reaches exactly one callback, so UI state (buttons, sessions) can never be left dangling."""
    if task.status is TaskStatus.COMPLETED:
        if on_ok:
            on_ok(task.result)
    elif task.status is TaskStatus.FAILED:
        on_fail(task.error)
    elif task.status is TaskStatus.CANCELLED:
        on_cancel()
