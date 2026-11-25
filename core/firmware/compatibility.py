"""Firmware/device compatibility checker. A model name alone never yields 'Compatible'."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

UNKNOWN_VALUES = {"", "unknown", "-", "none"}


class Compat(str, Enum):
    COMPATIBLE = "Compatible"
    POTENTIAL = "Potentially Compatible"
    INCOMPATIBLE = "Incompatible"
    INSUFFICIENT = "Insufficient Information"


@dataclass
class Facts:
    model: str = ""
    product: str = ""
    platform: str = ""     # hardware platform e.g. board platform
    chipset: str = ""
    android_version: str = ""
    build: str = ""


@dataclass
class CompatResult:
    status: Compat
    reasons: list[str] = field(default_factory=list)


def _known(v: str) -> bool:
    return v.strip().lower() not in UNKNOWN_VALUES


def _norm(v: str) -> str:
    return "".join(ch for ch in v.lower() if ch.isalnum())


def check(device: Facts, firmware: Facts) -> CompatResult:
    """Strong identifiers (platform, chipset, product) can prove a match or a mismatch.
    Model name is weak evidence. Compatible needs >=2 strong matches, no mismatch."""
    reasons: list[str] = []
    strong_match = strong_mismatch = weak_match = weak_mismatch = compared = 0

    for label, a, b, strong in (
        ("Hardware platform", device.platform, firmware.platform, True),
        ("Chipset", device.chipset, firmware.chipset, True),
        ("Product name", device.product, firmware.product, True),
        ("Device model", device.model, firmware.model, False),
        ("Android version", device.android_version, firmware.android_version, False),
    ):
        if not (_known(a) and _known(b)):
            reasons.append(f"{label}: not comparable (device='{a or 'Unknown'}', firmware='{b or 'Unknown'}')")
            continue
        compared += 1
        same = _norm(a) == _norm(b)
        if label == "Android version":
            # firmware newer/older is not a mismatch of identity; report only
            reasons.append(f"{label}: device {a}, firmware {b}" + ("" if same else " (differs; check downgrade rules)"))
            continue
        if same:
            reasons.append(f"{label}: match ({a})")
            strong_match += strong
            weak_match += not strong
        else:
            reasons.append(f"{label}: MISMATCH (device '{a}' vs firmware '{b}')")
            strong_mismatch += strong
            weak_mismatch += not strong

    if strong_mismatch:
        return CompatResult(Compat.INCOMPATIBLE, reasons)
    if compared == 0:
        return CompatResult(Compat.INSUFFICIENT, reasons or ["No comparable information available."])
    if strong_match >= 2 and not weak_mismatch:
        reasons.append("Multiple independent identifiers agree; partition layout was not verified against the device.")
        return CompatResult(Compat.COMPATIBLE, reasons)
    if strong_match == 0 and weak_match == 0 and weak_mismatch == 0:
        return CompatResult(Compat.INSUFFICIENT, reasons)
    if strong_match == 0:
        reasons.append("Only weak evidence (model name) is available; this is not enough to call it compatible.")
    else:
        reasons.append("Not enough independent identifiers to confirm compatibility.")
    return CompatResult(Compat.POTENTIAL, reasons)
