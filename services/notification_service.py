"""Toast notifications as events; the UI subscribes and shows them."""
from __future__ import annotations

from dataclasses import dataclass

from app.event_bus import EventBus

TOPIC_NOTIFY = "notify"


@dataclass(frozen=True)
class Notification:
    level: str      # info | success | warning | error
    title: str
    message: str = ""


class NotificationService:
    def __init__(self, bus: EventBus) -> None:
        self._bus = bus
        self.history: list[Notification] = []

    def notify(self, level: str, title: str, message: str = "") -> None:
        n = Notification(level, title, message)
        self.history.append(n)
        del self.history[:-100]
        self._bus.publish(TOPIC_NOTIFY, n)
