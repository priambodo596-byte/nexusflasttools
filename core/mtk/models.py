"""MediaTek domain models."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class FlashMode(str, Enum):
    DOWNLOAD_ONLY = "download_only"
    FIRMWARE_UPGRADE = "firmware_upgrade"
    FORMAT_ALL_DOWNLOAD = "format_all_download"


MODE_INFO: dict[FlashMode, tuple[str, str, str]] = {
    FlashMode.DOWNLOAD_ONLY: (
        "Download Only", "Writes only the selected partitions.", "Low: other partitions untouched."),
    FlashMode.FIRMWARE_UPGRADE: (
        "Firmware Upgrade", "Writes selected partitions and may update layout-dependent data.",
        "Medium: user data may be affected depending on the firmware."),
    FlashMode.FORMAT_ALL_DOWNLOAD: (
        "Format All + Download", "Erases storage, then writes the selected partitions.",
        "HIGH: destroys user data; disabled by default and needs layered confirmation."),
}


class FlashState(str, Enum):
    IDLE = "IDLE"
    INITIALIZING = "INITIALIZING"
    CONNECTING = "CONNECTING"
    AUTHENTICATING = "AUTHENTICATING"
    READING_PARTITION = "READING_PARTITION"
    WRITING_PARTITION = "WRITING_PARTITION"
    VERIFYING = "VERIFYING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


@dataclass
class Partition:
    name: str
    index: str = ""
    file_name: str = ""
    is_download: bool = False
    linear_start: int | None = None
    physical_start: int | None = None
    size: int | None = None
    region: str = ""
    storage: str = ""
    type: str = ""
    operation_type: str = ""
    protection: str = "normal"       # critical | high | medium | normal
    file_status: str = "Unknown"     # OK | Missing | No file | Not checked | Unsafe path
    selected: bool = False

    @property
    def linear_end(self) -> int | None:
        if self.linear_start is None or self.size is None:
            return None
        return self.linear_start + self.size


@dataclass
class ScatterIssue:
    level: str          # error | warning
    message: str
    partition: str = ""


@dataclass
class ScatterFile:
    path: str
    platform: str = ""
    project: str = ""
    storage: str = ""
    config_version: str = ""
    block_size: int | None = None
    partitions: list[Partition] = field(default_factory=list)
    issues: list[ScatterIssue] = field(default_factory=list)

    @property
    def errors(self) -> list[ScatterIssue]:
        return [i for i in self.issues if i.level == "error"]

    @property
    def warnings(self) -> list[ScatterIssue]:
        return [i for i in self.issues if i.level == "warning"]


@dataclass
class FlashPlan:
    scatter: ScatterFile
    firmware_dir: str
    selected: list[str]
    mode: FlashMode = FlashMode.DOWNLOAD_ONLY
    da_file: str = ""
    auth_file: str = ""
    preloader_file: str = ""
    confirmations: int = 0           # number of explicit confirmations the user gave
    allow_format: bool = False       # checkbox enabling the format mode
    high_risk_confirmed: bool = False


@dataclass
class FlashProgress:
    state: FlashState = FlashState.IDLE
    operation: str = ""
    partition: str = ""
    bytes_written: int = 0
    total_bytes: int = 0
    speed_bps: float = 0.0
    eta_seconds: float | None = None
    percent: float = 0.0
    connected: bool = False
    message: str = ""
    simulated: bool = False
