"""Registry that diffs successive scans and publishes connect/disconnect events."""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass

from app.event_bus import EventBus
from core.devices.models import DeviceInfo, DeviceState

log = logging.getLogger(__name__)

TOPIC_CONNECTED = "device.connected"
TOPIC_DISCONNECTED = "device.disconnected"
TOPIC_CHANGED = "device.changed"
TOPIC_SNAPSHOT = "devices.snapshot"


@dataclass(frozen=True)
class RegistryDiff:
    connected: tuple[DeviceInfo, ...]
    disconnected: tuple[DeviceInfo, ...]
    changed: tuple[DeviceInfo, ...]


class DeviceRegistry:
    def __init__(self, bus: EventBus | None = None) -> None:
        self._devices: dict[str, DeviceInfo] = {}
        self._lock = threading.RLock()
        self._bus = bus

    def snapshot(self) -> list[DeviceInfo]:
        with self._lock:
            return list(self._devices.values())

    def get(self, uid: str) -> DeviceInfo | None:
        with self._lock:
            return self._devices.get(uid)

    def update(self, scan: list[DeviceInfo]) -> RegistryDiff:
        new = {d.uid: d for d in scan}
        with self._lock:
            old = self._devices
            connected = tuple(d for u, d in new.items() if u not in old)
            gone = tuple(d for u, d in old.items() if u not in new)
            changed = tuple(d for u, d in new.items() if u in old and (old[u].state != d.state or old[u].kind != d.kind))
            self._devices = new
        for d in connected:
            log.info("Device connected: %s %s (%s)", d.kind.value, d.masked_serial, d.label,
                     extra={"tag": "DEVICE"})
            self._publish(TOPIC_CONNECTED, d)
        for d in gone:
            log.info("Device disconnected: %s %s", d.kind.value, d.masked_serial, extra={"tag": "DEVICE"})
            d.state = DeviceState.DISCONNECTED
            self._publish(TOPIC_DISCONNECTED, d)
        for d in changed:
            self._publish(TOPIC_CHANGED, d)
        if connected or gone or changed:
            self._publish(TOPIC_SNAPSHOT, self.snapshot())
        return RegistryDiff(connected, gone, changed)

    def _publish(self, topic: str, payload: object) -> None:
        if self._bus is not None:
            self._bus.publish(topic, payload)
