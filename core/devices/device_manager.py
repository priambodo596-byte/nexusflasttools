"""Aggregates ADB, Fastboot, USB and COM detection into one registry. Detection is read-only."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Callable

from core.devices.device_registry import DeviceRegistry
from core.devices.models import DeviceInfo, DeviceKind, DeviceState
from core.devices.usb_detector import ScanResult, enumerate_serial_ports, enumerate_usb_devices
from core.errors import NexusError

log = logging.getLogger(__name__)

Provider = Callable[[], list[DeviceInfo]]
ScanProvider = Callable[[], ScanResult]


@dataclass
class ScanSummary:
    devices: list[DeviceInfo] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def count(self, kind: DeviceKind) -> int:
        return sum(1 for d in self.devices if d.kind is kind)

    @property
    def total(self) -> int:
        return len(self.devices)

    @property
    def multiple_android(self) -> bool:
        return sum(1 for d in self.devices if d.kind in (DeviceKind.ADB, DeviceKind.FASTBOOT)) > 1


class DeviceManager:
    """Providers are injectable so the manager is testable without hardware."""

    def __init__(self, registry: DeviceRegistry, adb: Provider | None = None, fastboot: Provider | None = None,
                 usb: ScanProvider = enumerate_usb_devices, serial: ScanProvider = enumerate_serial_ports) -> None:
        self.registry = registry
        self._adb, self._fastboot, self._usb, self._serial = adb, fastboot, usb, serial
        self.last_summary = ScanSummary()

    def scan(self) -> ScanSummary:
        """Run all providers. A failing provider is recorded in `errors`, never hidden."""
        summary = ScanSummary()
        for name, prov in (("ADB", self._adb), ("Fastboot", self._fastboot)):
            if prov is None:
                continue
            try:
                summary.devices.extend(prov())
            except NexusError as exc:
                summary.errors.append(f"{name}: {exc.detail or exc.info.title}")
            except Exception as exc:
                log.exception("%s provider crashed", name)
                summary.errors.append(f"{name}: {exc}")
        for name, prov in (("COM", self._serial), ("USB", self._usb)):
            try:
                res = prov()
            except Exception as exc:
                log.exception("%s provider crashed", name)
                summary.errors.append(f"{name}: {exc}")
                continue
            summary.devices.extend(res.devices)
            summary.errors.extend(res.errors)
        self.registry.update(summary.devices)
        self.last_summary = summary
        return summary

    def android_devices(self) -> list[DeviceInfo]:
        return [d for d in self.registry.snapshot() if d.kind in (DeviceKind.ADB, DeviceKind.FASTBOOT)]

    def overall_status(self) -> str:
        """One of: No Device, Multiple Devices, ADB Device, ADB Unauthorized, ADB Offline, Fastboot Device."""
        dev = self.android_devices()
        if not dev:
            return "No Device"
        if len(dev) > 1:
            return "Multiple Devices"
        d = dev[0]
        if d.kind is DeviceKind.FASTBOOT:
            return "Fastboot Device"
        return {DeviceState.CONNECTED: "ADB Device", DeviceState.UNAUTHORIZED: "ADB Unauthorized",
                DeviceState.OFFLINE: "ADB Offline"}.get(d.state, "ADB Device")
