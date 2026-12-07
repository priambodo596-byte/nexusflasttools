"""Masking helpers shared by logging and display code (lowest layer: no project imports)."""
from __future__ import annotations


def mask_serial(serial: str) -> str:
    """Mask a serial for general display: keep first 2 and last 2 characters."""
    if not serial:
        return "-"
    if len(serial) <= 4:
        return "*" * len(serial)
    return f"{serial[:2]}{'*' * (len(serial) - 4)}{serial[-2:]}"
