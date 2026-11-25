"""Operation-mode guard and protected-partition knowledge shared across modules."""
from __future__ import annotations

from typing import Callable

from config.constants import OperationMode
from core.errors import NexusError

# Identity / calibration / security data. Never auto-selected, never flashable through this app.
CRITICAL_PARTITIONS = frozenset({
    "nvram", "nvdata", "nvcfg", "protect1", "protect2", "proinfo", "persist",
    "efuse", "seccfg", "otp", "frp", "secro", "sec1", "persistent", "modemst1", "modemst2",
    "fsg", "fsc", "devinfo",
})
# Bootloader-level: a wrong image can brick the device. Unselected by default, extra confirmation.
HIGH_RISK_PARTITIONS = frozenset({
    "preloader", "lk", "lk2", "bootloader", "tee1", "tee2", "sbl1", "aboot", "xbl", "abl",
    "gpt", "pgpt", "sgpt", "boot_para", "para",
})
MEDIUM_RISK_PARTITIONS = frozenset({
    "boot", "recovery", "vbmeta", "vbmeta_system", "vbmeta_vendor", "dtbo", "md1img", "md1dsp",
    "scp1", "scp2", "sspm_1", "sspm_2", "spmfw", "mcupm_1", "mcupm_2", "init_boot", "vendor_boot",
    "super", "logo", "radio", "modem",
})


def risk_level(partition: str) -> str:
    """Return 'critical' | 'high' | 'medium' | 'normal' for a partition name."""
    n = partition.lower()
    if n in CRITICAL_PARTITIONS:
        return "critical"
    if n in HIGH_RISK_PARTITIONS:
        return "high"
    if n in MEDIUM_RISK_PARTITIONS:
        return "medium"
    return "normal"


class ModeGuard:
    """Gate for operations that change device state.

    SIMULATION / READ_ONLY never allow real writes. Only HARDWARE does, and even then
    each operation still needs its own explicit user confirmation in the UI.
    """

    def __init__(self, get_mode: Callable[[], str]) -> None:
        self._get_mode = get_mode

    @property
    def mode(self) -> OperationMode:
        try:
            return OperationMode(self._get_mode())
        except ValueError:
            return OperationMode.SIMULATION

    @property
    def can_write(self) -> bool:
        return self.mode is OperationMode.HARDWARE

    def require_write(self, what: str) -> None:
        if not self.can_write:
            raise NexusError(
                "E3001", f"'{what}' needs Hardware Mode (current: {self.mode.value}). Change it in Settings.")
