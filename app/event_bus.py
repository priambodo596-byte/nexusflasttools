"""Minimal thread-safe publish/subscribe bus (Qt-free; the UI marshals to its own thread)."""
from __future__ import annotations

import logging
import threading
from collections import defaultdict
from typing import Any, Callable

log = logging.getLogger(__name__)
Handler = Callable[[Any], None]


class EventBus:
    def __init__(self) -> None:
        self._handlers: dict[str, list[Handler]] = defaultdict(list)
        self._lock = threading.RLock()

    def subscribe(self, topic: str, handler: Handler) -> Callable[[], None]:
        """Register a handler; returns an unsubscribe function."""
        with self._lock:
            self._handlers[topic].append(handler)

        def _unsubscribe() -> None:
            with self._lock:
                if handler in self._handlers.get(topic, []):
                    self._handlers[topic].remove(handler)

        return _unsubscribe

    def publish(self, topic: str, payload: Any = None) -> int:
        """Call all handlers for a topic. A failing handler is logged, not swallowed silently."""
        with self._lock:
            handlers = list(self._handlers.get(topic, []))
        for h in handlers:
            try:
                h(payload)
            except Exception:
                log.exception("Event handler failed for topic %r", topic)
        return len(handlers)
