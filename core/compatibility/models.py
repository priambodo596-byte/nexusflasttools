"""Hardware compatibility framework.

Merekam hasil uji kompatibilitas perangkat per protokol. Status hanya diberikan setelah
terdapat bukti pengujian yang berhasil; default adalah NOT_TESTED.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class CompatibilityStatus(str, Enum):
    SUPPORTED = "SUPPORTED"
    PARTIALLY_SUPPORTED = "PARTIALLY_SUPPORTED"
    UNSUPPORTED = "UNSUPPORTED"
    NOT_TESTED = "NOT_TESTED"


class CompatibilityProtocol(str, Enum):
    ADB = "ADB"
    FASTBOOT = "Fastboot"
    USB = "USB"
    MTK = "MTK"
    FIRMWARE = "Firmware"


@dataclass
class CompatibilityResult:
    """Hasil satu uji kompatibilitas perangkat."""

    device_model: str = "Unknown"
    chipset: str = "UNKNOWN"
    protocol: str = "ADB"
    driver: str = ""
    adapter_version: str = ""
    test_date: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    test_result: CompatibilityStatus = CompatibilityStatus.NOT_TESTED
    evidence_log: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "device_model": self.device_model,
            "chipset": self.chipset,
            "protocol": self.protocol,
            "driver": self.driver,
            "adapter_version": self.adapter_version,
            "test_date": self.test_date,
            "test_result": self.test_result.value,
            "evidence_log": self.evidence_log,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "CompatibilityResult":
        return cls(
            device_model=str(data.get("device_model", "Unknown")),
            chipset=str(data.get("chipset", "UNKNOWN")),
            protocol=str(data.get("protocol", "ADB")),
            driver=str(data.get("driver", "")),
            adapter_version=str(data.get("adapter_version", "")),
            test_date=str(data.get("test_date", datetime.now().isoformat(timespec="seconds"))),
            test_result=CompatibilityStatus(str(data.get("test_result", "NOT_TESTED"))),
            evidence_log=str(data.get("evidence_log", "")),
        )
