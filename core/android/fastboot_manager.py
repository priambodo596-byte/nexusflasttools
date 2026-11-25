"""Fastboot wrapper with pre-flash verification. No bootloader-unlock or protection-bypass functions exist."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from core.devices.device_classifier import classify
from core.devices.models import DeviceInfo, DeviceKind, DeviceState, Vendor
from core.errors import NexusError
from core.safety import ModeGuard, risk_level
from utils import validators
from utils.file_utils import human_size
from utils.process_utils import CommandResult, run_command
from utils.redaction import register_secret

log = logging.getLogger(__name__)

REBOOT_MODES = {"system": ["reboot"], "bootloader": ["reboot-bootloader"], "recovery": ["reboot", "recovery"]}


def parse_getvar(res: CommandResult, var: str) -> str:
    """fastboot prints `var: value` on stderr (older builds) or stdout."""
    for line in (res.stderr + "\n" + res.stdout).splitlines():
        line = line.strip()
        if line.lower().startswith(f"{var.lower()}:"):
            return line.split(":", 1)[1].strip()
    return ""


@dataclass
class PreflashReport:
    ok: bool
    partition: str
    image: str
    size: str = ""
    risk: str = "normal"
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


class FastbootManager:
    def __init__(self, get_path: Callable[[], Path | None], guard: ModeGuard) -> None:
        self._get_path = get_path
        self.guard = guard

    def _exe(self) -> str:
        p = self._get_path()
        if p is None:
            raise NexusError("E3005", "fastboot executable not found; set its path in Settings.")
        return str(p)

    @property
    def available(self) -> bool:
        return self._get_path() is not None

    def _run(self, serial: str | None, args: list[str], timeout: float = 30) -> CommandResult:
        cmd = [self._exe()]
        if serial:
            cmd += ["-s", validators.device_serial(serial)]
        return run_command(cmd + args, timeout=timeout)

    def list_devices(self) -> list[DeviceInfo]:
        res = run_command([self._exe(), "devices"], timeout=10)
        if res.error or res.timed_out:
            raise NexusError("E1005", f"fastboot devices failed: {res.error or 'timeout'}")
        out: list[DeviceInfo] = []
        for line in res.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[1].lower().startswith("fastboot"):
                register_secret(parts[0])        # masked in every log line from now on
                out.append(DeviceInfo(
                    uid=f"fastboot:{parts[0]}", kind=DeviceKind.FASTBOOT, state=DeviceState.CONNECTED,
                    vendor=Vendor.GENERIC_ANDROID, label="Fastboot device", serial=parts[0],
                    note="Detected in fastboot mode"))
        return out

    def is_in_fastboot(self, serial: str) -> bool:
        return any(d.serial == serial for d in self.list_devices())

    def getvar(self, serial: str, var: str) -> str:
        v = validators.fastboot_var(var)
        res = self._run(serial, ["getvar", v], timeout=15)
        if res.timed_out:
            raise NexusError("E1008", f"getvar {v} timed out")
        return parse_getvar(res, v) or "Unknown"

    def device_info(self, serial: str) -> dict[str, str]:
        return {
            "Product": self.getvar(serial, "product"),
            "Bootloader Unlocked": self.getvar(serial, "unlocked"),
            "Bootloader Version": self.getvar(serial, "version-bootloader"),
            "Current Slot": self.getvar(serial, "current-slot"),
            "Boot Mode": "Fastboot",
            "Serial": serial,
        }

    # ---- pre-flash verification (steps 1-5 of the spec checklist)
    def verify_before_flash(self, serial: str, partition: str, image: Path,
                            expected_product: str = "") -> PreflashReport:
        rep = PreflashReport(True, partition, str(image))
        try:
            part = validators.partition_name(partition)
            rep.partition = part
            rep.risk = risk_level(part)
        except ValueError as exc:
            rep.ok = False
            rep.problems.append(str(exc))
            return rep
        if not serial:
            rep.problems.append("No target device selected.")
        elif not self.is_in_fastboot(serial):
            rep.problems.append("Selected device is not currently detected in fastboot mode.")
        try:
            validators.existing_file(str(image))
            size = image.stat().st_size
            rep.size = human_size(size)
            if size == 0:
                rep.problems.append("Image file is empty.")
        except ValueError as exc:
            rep.problems.append(str(exc))
        if rep.risk == "critical":
            rep.problems.append(f"'{part}' holds device identity/security data and cannot be flashed here.")
        elif rep.risk == "high":
            rep.notes.append(f"'{part}' is bootloader-level; a wrong image can make the device unbootable.")
        if expected_product and serial and not rep.problems:
            actual = self.getvar(serial, "product")
            if actual != "Unknown" and actual.lower() != expected_product.lower():
                rep.problems.append(f"Firmware targets '{expected_product}' but device reports '{actual}'.")
            elif actual == "Unknown":
                rep.notes.append("Device did not report its product; compatibility not verified.")
        elif not expected_product:
            rep.notes.append("No firmware metadata supplied; compatibility not verified.")
        rep.ok = not rep.problems
        return rep

    def flash(self, serial: str, partition: str, image: Path, confirmed: bool,
              confirmed_high_risk: bool = False, expected_product: str = "") -> str:
        self.guard.require_write(f"fastboot flash {partition}")
        if not confirmed:
            raise NexusError("E3004", "Flash was not confirmed by the user.")
        rep = self.verify_before_flash(serial, partition, image, expected_product)
        if rep.risk == "critical":
            raise NexusError("E3002", "; ".join(rep.problems))
        if not rep.ok:
            raise NexusError("E1004", "; ".join(rep.problems))
        if rep.risk == "high" and not confirmed_high_risk:
            raise NexusError("E3004", f"'{rep.partition}' is high risk and needs the extra confirmation.")
        log.warning("fastboot flash %s <- %s", rep.partition, image.name, extra={"tag": "FASTBOOT"})
        res = self._run(serial, ["flash", rep.partition, str(Path(image).absolute())], timeout=900)
        return self._text(res, "flash")

    def boot_image(self, serial: str, image: Path) -> str:
        """Boot an image once without writing it to flash."""
        self.guard.require_write("fastboot boot")
        image = validators.existing_file(str(image))
        return self._text(self._run(serial, ["boot", str(image.absolute())], timeout=120), "boot")

    def reboot(self, serial: str, mode: str = "system") -> str:
        self.guard.require_write(f"fastboot reboot {mode}")
        if mode not in REBOOT_MODES:
            raise ValueError(f"Unknown reboot mode {mode!r}")
        return self._text(self._run(serial, REBOOT_MODES[mode], timeout=30), "reboot")

    @staticmethod
    def _text(res: CommandResult, op: str) -> str:
        if res.timed_out:
            raise NexusError("E1008", f"fastboot {op} timed out")
        if res.error:
            raise NexusError("E3005", res.error)
        text = (res.stdout + "\n" + res.stderr).strip()
        if res.returncode != 0:
            raise NexusError("E1005", f"fastboot {op} failed (exit {res.returncode}): {text}")
        return text or f"fastboot {op}: OK"
