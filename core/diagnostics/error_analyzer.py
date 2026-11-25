"""Classify failure logs into known categories (keyword rules; no guessing beyond the evidence)."""
from __future__ import annotations

import re
from enum import Enum


class FailureCategory(str, Enum):
    DEVICE_DISCONNECTED = "Device disconnected"
    MISSING_FILE = "Missing firmware file"
    PARTITION_MAPPING = "Incorrect partition mapping"
    UNSUPPORTED_DEVICE = "Unsupported device"
    AUTH_FAILURE = "Authentication failure"
    TIMEOUT = "Timeout"
    STORAGE = "Insufficient storage"
    INVALID_IMAGE = "Invalid image"
    UNKNOWN = "Unknown"


# Order matters: first matching rule wins.
_RULES: list[tuple[FailureCategory, re.Pattern[str]]] = [
    (FailureCategory.DEVICE_DISCONNECTED, re.compile(r"disconnect|device not found|no devices?|lost connection|E1001|usb.*(error|reset)|E1005", re.I)),
    (FailureCategory.TIMEOUT, re.compile(r"time(d)? ?out|E1008", re.I)),
    (FailureCategory.AUTH_FAILURE, re.compile(r"auth(entication|orization)?|unauthori[sz]ed|permission denied|not allowed", re.I)),
    (FailureCategory.MISSING_FILE, re.compile(r"missing|not found|no such file|E1003", re.I)),
    (FailureCategory.PARTITION_MAPPING, re.compile(r"partition|overlap|address|scatter|E1002", re.I)),
    (FailureCategory.UNSUPPORTED_DEVICE, re.compile(r"unsupported|not supported|incompatible|mismatch|E1004", re.I)),
    (FailureCategory.STORAGE, re.compile(r"no space|insufficient|too large|larger than|storage full", re.I)),
    (FailureCategory.INVALID_IMAGE, re.compile(r"invalid image|corrupt|bad magic|crc|checksum|sha256|E1007", re.I)),
]


def classify_failure(text: str) -> FailureCategory:
    for cat, rx in _RULES:
        if rx.search(text or ""):
            return cat
    return FailureCategory.UNKNOWN
