"""Part C Group 7 — Device Discovery: USB.

Tests USB VID/PID enumeration, invalid USB descriptor detection.
Uses simulators and discovery helpers; no physical device required.
"""
from __future__ import annotations

from core.devices.discovery import profile_from_usb_descriptor


def test_usb_descriptor_creates_profile() -> None:
    profile = profile_from_usb_descriptor(0x2717, 0x4102, "Xiaomi Device", "SERIAL123")
    assert profile.usb_vid == 0x2717
    assert profile.usb_pid == 0x4102
    assert profile.connection_mode == "usb"
    assert profile.chipset == "UNKNOWN"


def test_usb_descriptor_no_vid_pid() -> None:
    profile = profile_from_usb_descriptor(None, None, "Unknown Device")
    assert profile.usb_vid is None
    assert profile.usb_pid is None
    assert profile.vid_pid == "-"


def test_usb_chipset_unknown() -> None:
    # USB VID/PID alone never determines chipset
    profile = profile_from_usb_descriptor(0x2717, 0x4102, "Xiaomi")
    assert profile.chipset == "UNKNOWN"


def test_usb_low_confidence() -> None:
    profile = profile_from_usb_descriptor(0x2717, 0x4102, "Xiaomi Device")
    assert profile.detection_confidence == "low"
