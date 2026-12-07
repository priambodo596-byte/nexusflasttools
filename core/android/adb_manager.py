"""ADB wrapper. Read operations are always allowed; state-changing operations are guarded by ModeGuard."""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Callable

from core.devices.models import DeviceInfo, DeviceKind, DeviceState, Vendor
from core.devices.device_classifier import classify
from core.errors import NexusError
from core.safety import ModeGuard
from utils import validators
from utils.process_utils import CommandResult, run_command
from utils.redaction import register_secret

log = logging.getLogger(__name__)

_STATE_MAP = {"device": DeviceState.CONNECTED, "unauthorized": DeviceState.UNAUTHORIZED,
              "offline": DeviceState.OFFLINE}
_PROP_RE = re.compile(r"^\[(.+?)\]: \[(.*)\]$")

REBOOT_MODES = {"system": [], "bootloader": ["bootloader"], "recovery": ["recovery"]}


def parse_devices(output: str) -> list[tuple[str, str, dict[str, str]]]:
    """Parse `adb devices -l` into (serial, state, attrs)."""
    rows: list[tuple[str, str, dict[str, str]]] = []
    for line in output.splitlines():
        line = line.strip()
        if not line or line.startswith(("List of devices", "*", "adb server")):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        attrs = dict(p.split(":", 1) for p in parts[2:] if ":" in p)
        rows.append((parts[0], parts[1], attrs))
    return rows


def parse_getprop(output: str) -> dict[str, str]:
    props: dict[str, str] = {}
    for line in output.splitlines():
        m = _PROP_RE.match(line.strip())
        if m:
            props[m.group(1)] = m.group(2)
    return props


class AdbManager:
    def __init__(self, get_path: Callable[[], Path | None], guard: ModeGuard) -> None:
        self._get_path = get_path
        self.guard = guard

    # ---- helpers
    def _exe(self) -> str:
        p = self._get_path()
        if p is None:
            raise NexusError("E3005", "adb executable not found; set its path in Settings.")
        return str(p)

    def _run(self, args: list[str], serial: str | None = None, timeout: float = 20,
             binary: bool = False) -> CommandResult:
        cmd = [self._exe()]
        if serial:
            cmd += ["-s", validators.device_serial(serial)]
        return run_command(cmd + args, timeout=timeout, binary=binary)

    @property
    def available(self) -> bool:
        return self._get_path() is not None

    # ---- read-only
    def list_devices(self) -> list[DeviceInfo]:
        res = run_command([self._exe(), "devices", "-l"], timeout=10)
        if not res.ok:
            raise NexusError("E1005", f"adb devices failed: {res.error or res.stderr.strip() or 'timeout'}")
        out: list[DeviceInfo] = []
        for serial, state, attrs in parse_devices(res.stdout):
            register_secret(serial)          # from now on this serial is masked in every log line
            st = _STATE_MAP.get(state, DeviceState.UNSUPPORTED)
            out.append(DeviceInfo(
                uid=f"adb:{serial}", kind=DeviceKind.ADB, state=st, vendor=Vendor.GENERIC_ANDROID,
                label=attrs.get("model", attrs.get("device", "Android device")), serial=serial,
                note=f"adb state: {state}", extra=attrs))
        return out

    def device_info(self, serial: str) -> dict[str, str]:
        """Collect what the device exposes; missing values stay 'Unknown'."""
        res = self._run(["shell", "getprop"], serial)
        if not res.ok:
            raise NexusError("E1005", f"getprop failed: {res.error or res.stderr.strip() or 'timeout'}")
        p = parse_getprop(res.stdout)
        info = {
            "Manufacturer": p.get("ro.product.manufacturer", "Unknown"),
            "Model": p.get("ro.product.model", "Unknown"),
            "Codename": p.get("ro.product.device", "Unknown"),
            "Android Version": p.get("ro.build.version.release", "Unknown"),
            "SDK Version": p.get("ro.build.version.sdk", "Unknown"),
            "Build Number": p.get("ro.build.display.id", "Unknown"),
            "Hardware Platform": p.get("ro.board.platform", p.get("ro.hardware", "Unknown")),
            "Bootloader State": p.get("ro.boot.verifiedbootstate", "Unknown"),
            "Boot Mode": "Android (adb)",
            "Serial": validators.device_serial(serial),
        }
        bat = self._run(["shell", "dumpsys", "battery"], serial, timeout=10)
        m = re.search(r"level:\s*(\d+)", bat.stdout) if bat.ok else None
        info["Battery Level"] = f"{m.group(1)}%" if m else "Unknown"
        return info

    def logcat(self, serial: str, lines: int = 300) -> str:
        res = self._run(["logcat", "-d", "-t", str(max(1, min(lines, 5000)))], serial, timeout=20)
        if not res.ok:
            raise NexusError("E1005", f"logcat failed: {res.error or res.stderr.strip() or 'timeout'}")
        return res.stdout

    def screenshot(self, serial: str, dest: Path) -> Path:
        res = self._run(["exec-out", "screencap", "-p"], serial, timeout=30, binary=True)
        if not res.ok or not res.stdout_bytes.startswith(b"\x89PNG"):
            raise NexusError("E1005", f"screenshot failed: {res.error or res.stderr.strip() or 'invalid image data'}")
        dest.write_bytes(res.stdout_bytes)
        return dest

    def pull(self, serial: str, remote: str, local_dir: Path) -> str:
        remote = validators.remote_path(remote)
        local_dir.mkdir(parents=True, exist_ok=True)
        res = self._run(["pull", remote, str(local_dir.absolute())], serial, timeout=300)
        return self._result_text(res, "pull")

    def read_partition_info(self, serial: str) -> tuple[str, str]:
        """Read-only partition metadata for System Clone: (/proc/partitions text, /dev/block/by-name listing).

        Only two fixed, read-only commands are run (no user-supplied text reaches the device shell), so this is
        not a back door around the ``shell`` guard. The by-name listing may be empty without root; that is normal.
        """
        parts = self._run(["shell", "cat", "/proc/partitions"], serial, timeout=15)
        if not parts.ok:
            raise NexusError("E1005", f"reading /proc/partitions failed: "
                                      f"{parts.error or parts.stderr.strip() or 'timeout'}")
        names = self._run(["shell", "ls", "-l", "/dev/block/by-name"], serial, timeout=15)
        return parts.stdout, (names.stdout if names.ok else "")

    # ---- guarded (state-changing)
    def reconnect(self) -> str:
        res = run_command([self._exe(), "reconnect"], timeout=15)
        return self._result_text(res, "reconnect")

    def reboot(self, serial: str, mode: str = "system") -> str:
        self.guard.require_write(f"adb reboot {mode}")
        if mode not in REBOOT_MODES:
            raise ValueError(f"Unknown reboot mode {mode!r}")
        res = self._run(["reboot", *REBOOT_MODES[mode]], serial, timeout=20)
        return self._result_text(res, "reboot")

    def shell(self, serial: str, command: str) -> str:
        self.guard.require_write("adb shell")
        command = validators.shell_command(command)
        res = self._run(["shell", command], serial, timeout=30)
        return (res.stdout + res.stderr).strip() or self._result_text(res, "shell")

    def install(self, serial: str, apk: Path) -> str:
        self.guard.require_write("adb install")
        apk = validators.existing_file(str(apk), (".apk",))
        return self._result_text(self._run(["install", "-r", str(apk.absolute())], serial, timeout=300), "install")

    def uninstall(self, serial: str, package: str) -> str:
        self.guard.require_write("adb uninstall")
        pkg = validators.package_name(package)
        return self._result_text(self._run(["uninstall", pkg], serial, timeout=60), "uninstall")

    def push(self, serial: str, local: Path, remote: str) -> str:
        self.guard.require_write("adb push")
        local = validators.existing_file(str(local))
        remote = validators.remote_path(remote)
        return self._result_text(self._run(["push", str(local.absolute()), remote], serial, timeout=300), "push")

    @staticmethod
    def _result_text(res: CommandResult, op: str) -> str:
        if res.timed_out:
            raise NexusError("E1008", f"adb {op} timed out")
        if res.error:
            raise NexusError("E3005", res.error)
        text = (res.stdout + "\n" + res.stderr).strip()
        if res.returncode != 0:
            raise NexusError("E1005", f"adb {op} failed (exit {res.returncode}): {text}")
        return text or f"adb {op}: OK"
