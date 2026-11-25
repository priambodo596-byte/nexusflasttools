"""Vendor classification from USB VID/PID. This is a hint, never proof of the chipset."""
from __future__ import annotations

from dataclasses import dataclass

from core.devices.models import Vendor

_VENDOR_BY_VID: dict[int, Vendor] = {
    0x0E8D: Vendor.MEDIATEK,
    0x05C6: Vendor.QUALCOMM,
    0x04E8: Vendor.SAMSUNG,
    0x18D1: Vendor.GOOGLE,
    0x22B8: Vendor.GENERIC_ANDROID,  # Motorola
    0x2717: Vendor.GENERIC_ANDROID,  # Xiaomi
    0x12D1: Vendor.GENERIC_ANDROID,  # Huawei
    0x2A70: Vendor.GENERIC_ANDROID,  # OnePlus
    0x0BB4: Vendor.GENERIC_ANDROID,  # HTC
    0x0FCE: Vendor.GENERIC_ANDROID,  # Sony
    0x1004: Vendor.GENERIC_ANDROID,  # LG
    0x2D95: Vendor.GENERIC_ANDROID,  # Vivo/Oppo family
    0x22D9: Vendor.GENERIC_ANDROID,  # Oppo
}

# (vid, pid) -> protocol hint
_MODE_HINTS: dict[tuple[int, int], str] = {
    (0x0E8D, 0x0003): "MediaTek preloader / BROM port",
    (0x0E8D, 0x2000): "MediaTek preloader / BROM port",
    (0x0E8D, 0x2001): "MediaTek preloader / BROM port",
    (0x05C6, 0x9008): "Qualcomm EDL (Emergency Download) mode",
    (0x05C6, 0x900E): "Qualcomm diagnostic port",
    (0x18D1, 0x4EE0): "Android fastboot interface",
}


@dataclass(frozen=True)
class Classification:
    vendor: Vendor
    hint: str
    note: str


def classify(vid: int | None, pid: int | None) -> Classification:
    """Classify by VID/PID only. The note always states the limits of this inference."""
    if vid is None:
        return Classification(Vendor.UNKNOWN, "", "No VID/PID available.")
    vendor = _VENDOR_BY_VID.get(vid, Vendor.UNKNOWN)
    hint = _MODE_HINTS.get((vid, pid or -1), "")
    if vendor is Vendor.UNKNOWN:
        note = "Vendor ID not recognised."
    else:
        note = "Vendor inferred from USB VID only; the chipset is not guaranteed."
    return Classification(vendor, hint, note)
