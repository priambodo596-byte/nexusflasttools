"""Masking helpers shared by logging and display code (lowest layer: no project imports)."""
from __future__ import annotations


def mask_serial(serial: str) -> str:
    """Mask a serial for general display: keep first 2 and last 2 characters.

    The masked form keeps the original length, with every middle character
    replaced by ``*``. Serials of 4 characters or fewer are fully masked so
    that keeping 2 + 2 characters cannot reveal most of a short serial.
    """
    if not serial:
        return "-"
    if len(serial) <= 4:
        return "*" * len(serial)
    return f"{serial[:2]}{'*' * (len(serial) - 4)}{serial[-2:]}"
