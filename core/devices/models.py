"""Device domain models."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from utils.masking import mask_serial  # noqa: F401  (re-exported for existing importers)


class DeviceKind(str, Enum):
    ADB = "adb"
    FASTBOOT = "fastboot"
    MTK = "mtk"
    SERIAL = "serial"
    USB = "usb"


class DeviceState(str, Enum):
    CONNECTED = "Connected"
    DISCONNECTED = "Disconnected"
    BUSY = "Busy"
    UNAUTHORIZED = "Unauthorized"
    OFFLINE = "Offline"
    UNSUPPORTED = "Unsupported"


class Vendor(str, Enum):
    MEDIATEK = "MediaTek"
    QUALCOMM = "Qualcomm"
    SAMSUNG = "Samsung"
    GOOGLE = "Google Pixel"
    GENERIC_ANDROID = "Generic Android"
    UNKNOWN = "Unknown USB Device"


@dataclass
class DeviceInfo:
    uid: str
    kind: DeviceKind
    state: DeviceState
    vendor: Vendor = Vendor.UNKNOWN
    label: str = ""
    vid: int | None = None
    pid: int | None = None
    serial: str = ""
    note: str = ""
    extra: dict[str, str] = field(default_factory=dict)

    @property
    def masked_serial(self) -> str:
        return mask_serial(self.serial)

    @property
    def vid_pid(self) -> str:
        if self.vid is None or self.pid is None:
            return "-"
        return f"{self.vid:04X}:{self.pid:04X}"
