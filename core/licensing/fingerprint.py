"""Device fingerprint: hash dari hardware ID, bukan data pribadi. Server menghash lagi sebelum menyimpan."""
from __future__ import annotations

import hashlib
import platform
import uuid


def _machine_guid() -> str:
    try:
        import winreg  # hanya ada di Windows

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY
        ) as key:
            value, _ = winreg.QueryValueEx(key, "MachineGuid")
            return str(value)
    except (ImportError, OSError):
        return f"mac-{uuid.getnode():012x}"


def get_device_fingerprint() -> str:
    """SHA-256 hex (64 karakter) yang stabil untuk satu mesin."""
    raw = "|".join(("nexus-fp-v1", _machine_guid(), platform.machine(), platform.system()))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
