"""Qt bridges: marshal results from worker threads into the GUI thread (signal/slot, queued)."""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QObject, Signal

from app.event_bus import EventBus
from services.notification_service import TOPIC_NOTIFY
from services.task_service import TOPIC_TASK


class UiBridge(QObject):
    """Run a callable on the GUI thread. Create it on the GUI thread; `post` is safe from any thread."""

    _call = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self._call.connect(self._run)

    @staticmethod
    def _run(fn: Callable[[], None]) -> None:
        fn()

    def post(self, fn: Callable[[], None]) -> None:
        self._call.emit(fn)


class EventBridge(QObject):
    """Re-emits EventBus topics as Qt signals (delivered on the GUI thread)."""

    task_updated = Signal(object)
    notification = Signal(object)
    devices_snapshot = Signal(object)
    log_line = Signal(int, str)

    def __init__(self, bus: EventBus) -> None:
        super().__init__()
        bus.subscribe(TOPIC_TASK, self.task_updated.emit)
        bus.subscribe(TOPIC_NOTIFY, self.notification.emit)
        bus.subscribe("devices.snapshot", self.devices_snapshot.emit)
