"""Base classes for hardware simulators.

Every simulator result carries ``connection_mode="simulated"`` and
``detection_confidence`` so callers can distinguish simulated data from real
device data.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from core.devices.profile import DeviceProfile


@dataclass
class SimulatedDevice:
    """A device seen by a simulator. Never a real physical device."""

    uid: str
    serial: str
    state: str   # e.g. "device", "unauthorized", "offline", "fastboot", "brom", "vcom"
    connection_mode: str  # "adb" | "fastboot" | "mtk"
    manufacturer: str = "Unknown"
    model: str = "Unknown"
    codename: str = "Unknown"
    product: str = "Unknown"
    chipset: str = "UNKNOWN"
    board_platform: str = "Unknown"
    android_version: str = "Unknown"
    build_fingerprint: str = "Unknown"
    bootloader_state: str = "Unknown"
    detection_confidence: str = "low"
    last_seen: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    def to_profile(self) -> DeviceProfile:
        """Convert to a DeviceProfile (vendor-agnostic, chipset UNKNOWN if not reported)."""
        return DeviceProfile(
            manufacturer=self.manufacturer,
            model=self.model,
            codename=self.codename,
            product=self.product,
            chipset=self.chipset,
            board_platform=self.board_platform,
            android_version=self.android_version,
            build_fingerprint=self.build_fingerprint,
            connection_mode=self.connection_mode,
            bootloader_state=self.bootloader_state,
            detection_confidence=self.detection_confidence,
            last_seen=self.last_seen,
        )


class BaseSimulator:
    """Base class for all hardware simulators.

    Subclasses implement ``scan()`` and return a list of :class:`SimulatedDevice`.
    """

    name: str = "base"
    connection_mode: str = "simulated"

    def scan(self) -> list[SimulatedDevice]:
        """Return simulated devices. Subclasses must implement."""
        raise NotImplementedError

    def available(self) -> bool:
        """Simulators are always available (no hardware required)."""
        return True
