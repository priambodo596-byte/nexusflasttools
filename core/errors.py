"""Error catalog with consistent codes and a base exception type."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ErrorInfo:
    code: str
    title: str
    user_message: str


ERROR_CATALOG: dict[str, ErrorInfo] = {
    e.code: e
    for e in (
        ErrorInfo("E1001", "Device Not Found", "No matching device was detected. Check cable, mode and drivers."),
        ErrorInfo("E1002", "Invalid Scatter File", "The scatter file is malformed or missing required fields."),
        ErrorInfo("E1003", "Missing Firmware Image", "A firmware image referenced by the package was not found."),
        ErrorInfo("E1004", "Firmware Compatibility Failure", "The firmware could not be confirmed compatible with the device."),
        ErrorInfo("E1005", "USB Communication Error", "Communication with the USB device failed."),
        ErrorInfo("E1006", "Operation Cancelled", "The operation was cancelled."),
        ErrorInfo("E1007", "Archive Validation Failed", "The archive failed integrity or manifest validation."),
        ErrorInfo("E1008", "Operation Timeout", "The operation did not finish in time."),
        ErrorInfo("E3001", "Operation Not Permitted", "This operation is not allowed in the current operation mode."),
        ErrorInfo("E3002", "Protected Partition", "A protected partition was selected and the operation was rejected."),
        ErrorInfo("E3003", "Hardware Adapter Not Integrated", "The hardware adapter is not integrated; nothing was sent to the device."),
        ErrorInfo("E3004", "Confirmation Required", "The operation requires explicit confirmation."),
        ErrorInfo("E3005", "Tool Not Found", "Android Platform Tools executable was not found."),
        ErrorInfo("E2001","Invalid Settings", "Some settings were invalid and defaults were used."),
        ErrorInfo("E2002", "Missing Dependency", "A required Python dependency is not installed."),
        ErrorInfo("E2003", "Unsupported Runtime", "The Python runtime version is not supported."),
        ErrorInfo("E9000", "Unexpected Error", "An unexpected error occurred. See the log for details."),
    )
}


class NexusError(Exception):
    """Base application error carrying a catalog code and technical detail."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.info = ERROR_CATALOG.get(code, ERROR_CATALOG["E9000"])
        self.code = self.info.code
        self.detail = detail
        super().__init__(f"{self.code} {self.info.title}: {detail}" if detail else f"{self.code} {self.info.title}")

    @property
    def user_message(self) -> str:
        return self.info.user_message
