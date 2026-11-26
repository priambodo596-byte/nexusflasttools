"""Masking helpers shared by logging and display code (lowest layer: no project imports)."""
from __future__ import annotations


def mask_serial(serial: str) -> str:
    """Mask a serial for general display: keep first 2 and last 4 characters."""
    if not serial:
        return "-"
    if len(serial) <= 6:
        return "*" * len(serial)
    return f"{serial[:2]}{'*' * 4}{serial[-4:]}"
