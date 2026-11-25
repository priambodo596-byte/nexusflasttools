"""Smart Recovery Assistant: advice only. It never executes a repair automatically."""
from __future__ import annotations

from dataclasses import dataclass

from core.diagnostics.error_analyzer import FailureCategory, classify_failure


@dataclass(frozen=True)
class RecoveryAdvice:
    category: FailureCategory
    error_description: str
    possible_cause: str
    recommended_diagnostic: str
    safe_next_step: str


_ADVICE: dict[FailureCategory, tuple[str, str, str]] = {
    FailureCategory.DEVICE_DISCONNECTED: (
        "The device stopped responding or was not found.",
        "Check the cable/port (use a direct USB port), the device mode and drivers in Diagnostics > Scan System.",
        "Reconnect the device, rescan, and retry only after it appears in the Devices list."),
    FailureCategory.MISSING_FILE: (
        "A file required by the firmware package could not be found.",
        "Re-run the Firmware Analyzer and Integrity Scanner on the firmware folder.",
        "Restore the missing file from the original firmware package; do not substitute another image."),
    FailureCategory.PARTITION_MAPPING: (
        "Partition addresses/names do not form a consistent layout.",
        "Open the scatter in the MTK Flasher table and review the reported errors (duplicates, overlaps).",
        "Use the scatter file shipped with the exact firmware build; do not edit addresses by hand."),
    FailureCategory.UNSUPPORTED_DEVICE: (
        "The device or firmware was not recognised as compatible.",
        "Run the Compatibility Checker and compare platform/product/chipset values.",
        "Obtain firmware that matches the device's platform and product name."),
    FailureCategory.AUTH_FAILURE: (
        "The device or tool rejected authorisation.",
        "For ADB, check the on-device authorisation prompt; for DA/AUTH files, confirm they belong to this device.",
        "Authorise the computer on the device, or obtain the correct files from the manufacturer. "
        "This app does not bypass authentication."),
    FailureCategory.TIMEOUT: (
        "The device did not answer in time.",
        "Check the cable, the USB port and whether the device is busy or in the expected mode.",
        "Reconnect and retry once; if it repeats, stop and run Diagnostics."),
    FailureCategory.STORAGE: (
        "An image does not fit or storage is insufficient.",
        "Compare image sizes with partition sizes in the scatter table.",
        "Use the firmware intended for this device's storage layout."),
    FailureCategory.INVALID_IMAGE: (
        "An image or archive failed validation.",
        "Run the Integrity Scanner and compare SHA256 with the publisher's value.",
        "Download the firmware again from the original source."),
    FailureCategory.UNKNOWN: (
        "The cause could not be determined from the log.",
        "Export the log from the Logs page and the diagnostic report.",
        "Do not retry destructive operations until the cause is understood."),
}


def advise(log_text: str) -> RecoveryAdvice:
    cat = classify_failure(log_text)
    cause, diag, step = _ADVICE[cat]
    last = next((ln for ln in reversed((log_text or "").splitlines()) if ln.strip()), "No log text.")
    return RecoveryAdvice(cat, last.strip(), cause, diag, step)
