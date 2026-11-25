"""ADB simulator for offline development and testing.

Returns simulated ADB device results. Never talks to a physical device.
Every device carries ``connection_mode="adb"`` and ``detection_confidence``
reflecting how much data the simulated device reports.
"""
from __future__ import annotations

from typing import Optional

from core.hardware.simulator.base import BaseSimulator, SimulatedDevice


class AdbSimulator(BaseSimulator):
    """Simulates `adb devices -l` and `adb shell getprop` results."""

    name = "adb_simulator"
    connection_mode = "adb"

    def __init__(
        self,
        devices: Optional[list[dict]] = None,
        unauthorized: bool = False,
        multiple: bool = False,
        disconnect: bool = False,
        command_timeout: bool = False,
    ) -> None:
        """Configure the simulated ADB environment.

        Parameters
        ----------
        devices:
            List of device dicts with keys: serial, manufacturer, model, codename,
            product, chipset, board_platform, android_version, build_fingerprint,
            state.
        unauthorized:
            If True, the simulated device reports "unauthorized" state.
        multiple:
            If True, simulate two connected devices.
        disconnect:
            If True, simulate no devices (disconnected).
        command_timeout:
            If True, simulate a command timeout.
        """
        self.devices = devices or []
        self.unauthorized = unauthorized
        self.multiple = multiple
        self.disconnect = disconnect
        self.command_timeout = command_timeout

    def scan(self) -> list[SimulatedDevice]:
        """Return simulated ADB devices."""
        if self.disconnect:
            return []
        if self.command_timeout:
            raise TimeoutError("simulated adb command timed out")

        simulated: list[SimulatedDevice] = []
        source = self.devices if self.devices else _default_adb_devices()

        if self.multiple:
            # Two devices: one authorized, one unauthorized
            d1 = dict(source[0])
            d2 = dict(source[1]) if len(source) > 1 else dict(source[0])
            d2["serial"] = "SIMULATED-SERIAL-002"
            d2["state"] = "unauthorized"
            simulated.append(_build_device(d1))
            simulated.append(_build_device(d2))
        elif self.unauthorized:
            d = dict(source[0])
            d["state"] = "unauthorized"
            simulated.append(_build_device(d))
        else:
            for d in source:
                simulated.append(_build_device(d))

        return simulated

    def getprop(self, serial: str) -> dict[str, str]:
        """Simulate `adb shell getprop` for a given serial.

        Returns an empty dict when the serial is not found or a timeout is
        configured.
        """
        if self.command_timeout:
            raise TimeoutError("simulated adb getprop timed out")
        for d in self.devices or _default_adb_devices():
            if d.get("serial") == serial:
                return {
                    "ro.product.manufacturer": d.get("manufacturer", "Unknown"),
                    "ro.product.model": d.get("model", "Unknown"),
                    "ro.product.device": d.get("codename", "Unknown"),
                    "ro.build.version.release": d.get("android_version", "Unknown"),
                    "ro.board.platform": d.get("board_platform", "Unknown"),
                    "ro.build.display.id": d.get("build_fingerprint", "Unknown"),
                    "ro.boot.verifiedbootstate": d.get("bootloader_state", "Unknown"),
                }
        return {}

    def shell(self, serial: str, command: str) -> str:
        """Simulate `adb shell <command>`.

        Raises TimeoutError when command_timeout is configured.
        """
        if self.command_timeout:
            raise TimeoutError("simulated adb shell timed out")
        return f"[SIMULATED] adb shell {command} on {serial}\n"


def _build_device(d: dict) -> SimulatedDevice:
    return SimulatedDevice(
        uid=f"adb:{d.get('serial', 'unknown')}",
        serial=d.get("serial", "unknown"),
        state=d.get("state", "device"),
        connection_mode="adb",
        manufacturer=d.get("manufacturer", "Unknown"),
        model=d.get("model", "Unknown"),
        codename=d.get("codename", "Unknown"),
        product=d.get("product", "Unknown"),
        chipset=d.get("chipset", "UNKNOWN"),
        board_platform=d.get("board_platform", "Unknown"),
        android_version=d.get("android_version", "Unknown"),
        build_fingerprint=d.get("build_fingerprint", "Unknown"),
        bootloader_state=d.get("bootloader_state", "Unknown"),
        detection_confidence=_confidence(d),
    )


def _confidence(d: dict) -> str:
    present = sum(
        1
        for k in ("manufacturer", "model", "codename", "product", "chipset", "board_platform", "android_version")
        if d.get(k) and d.get(k) not in ("Unknown", "UNKNOWN")
    )
    if present >= 5:
        return "high"
    if present >= 3:
        return "medium"
    return "low"


def _default_adb_devices() -> list[dict]:
    """One default simulated Xiaomi-like device (chipset UNKNOWN unless reported)."""
    return [
        {
            "serial": "SIMULATED-SERIAL-001",
            "state": "device",
            "manufacturer": "Xiaomi",
            "model": "Redmi Note",
            "codename": "merlin",
            "product": "merlin",
            "chipset": "UNKNOWN",
            "board_platform": "mt6765",
            "android_version": "11",
            "build_fingerprint": "Xiaomi/merlin/merlin:11/RKQ1.200826.002/...:user/release-keys",
            "bootloader_state": "unknown",
        }
    ]
