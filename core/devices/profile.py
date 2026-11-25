"""Device profile: a read-only, vendor-agnostic description of any detected device.

All fields come from actual discovery (ADB getprop, fastboot getvar, USB descriptors,
COM port info). Nothing is guessed from VID/PID alone: when the real chipset is not
reported, it stays ``UNKNOWN``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class DeviceProfile:
    """A single device's identity, filled only from data the device itself reports."""

    # Identity
    manufacturer: str = "Unknown"
    model: str = "Unknown"
    codename: str = "Unknown"
    product: str = "Unknown"

    # Platform
    chipset: str = "UNKNOWN"
    board_platform: str = "Unknown"
    android_version: str = "Unknown"
    build_fingerprint: str = "Unknown"

    # USB
    usb_vid: Optional[int] = None
    usb_pid: Optional[int] = None

    # Connection
    connection_mode: str = "Unknown"   # adb | fastboot | usb | serial | unknown
    bootloader_state: str = "Unknown"

    # Detection metadata
    detection_confidence: str = "low"  # low | medium | high
    last_seen: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    @property
    def vid_pid(self) -> str:
        if self.usb_vid is None or self.usb_pid is None:
            return "-"
        return f"{self.usb_vid:04X}:{self.usb_pid:04X}"

    def to_dict(self) -> dict[str, object]:
        return {
            "manufacturer": self.manufacturer,
            "model": self.model,
            "codename": self.codename,
            "product": self.product,
            "chipset": self.chipset,
            "board_platform": self.board_platform,
            "android_version": self.android_version,
            "build_fingerprint": self.build_fingerprint,
            "usb_vid": self.usb_vid,
            "usb_pid": self.usb_pid,
            "connection_mode": self.connection_mode,
            "bootloader_state": self.bootloader_state,
            "detection_confidence": self.detection_confidence,
            "last_seen": self.last_seen,
            "vid_pid": self.vid_pid,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "DeviceProfile":
        return cls(
            manufacturer=str(data.get("manufacturer", "Unknown")),
            model=str(data.get("model", "Unknown")),
            codename=str(data.get("codename", "Unknown")),
            product=str(data.get("product", "Unknown")),
            chipset=str(data.get("chipset", "UNKNOWN")),
            board_platform=str(data.get("board_platform", "Unknown")),
            android_version=str(data.get("android_version", "Unknown")),
            build_fingerprint=str(data.get("build_fingerprint", "Unknown")),
            usb_vid=data.get("usb_vid"),
            usb_pid=data.get("usb_pid"),
            connection_mode=str(data.get("connection_mode", "Unknown")),
            bootloader_state=str(data.get("bootloader_state", "Unknown")),
            detection_confidence=str(data.get("detection_confidence", "low")),
            last_seen=str(data.get("last_seen", datetime.now().isoformat(timespec="seconds"))),
        )
