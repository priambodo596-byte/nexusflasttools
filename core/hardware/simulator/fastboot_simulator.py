"""Fastboot simulator for offline development and testing.

Returns simulated fastboot device results. Never talks to a physical device.
Every device carries ``connection_mode="fastboot"`` and ``detection_confidence``.
"""
from __future__ import annotations

from typing import Optional

from core.hardware.simulator.base import BaseSimulator, SimulatedDevice


class FastbootSimulator(BaseSimulator):
    """Simulates `fastboot devices` and `fastboot getvar` results."""

    name = "fastboot_simulator"
    connection_mode = "fastboot"

    def __init__(
        self,
        devices: Optional[list[dict]] = None,
        locked: bool = True,
        unknown_product: bool = False,
        unsupported_command: bool = False,
        disconnect: bool = False,
    ) -> None:
        """Configure the simulated fastboot environment.

        Parameters
        ----------
        devices:
            List of device dicts with keys: serial, product, unlocked,
            current_slot, version_bootloader.
        locked:
            If True, the bootloader is locked.
        unknown_product:
            If True, the product reports "Unknown".
        unsupported_command:
            If True, getvar raises on unsupported variables.
        disconnect:
            If True, simulate no devices (disconnected).
        """
        self.devices = devices or []
        self.locked = locked
        self.unknown_product = unknown_product
        self.unsupported_command = unsupported_command
        self.disconnect = disconnect

    def scan(self) -> list[SimulatedDevice]:
        """Return simulated fastboot devices."""
        if self.disconnect:
            return []

        simulated: list[SimulatedDevice] = []
        source = self.devices if self.devices else _default_fastboot_devices()

        for d in source:
            simulated.append(
                SimulatedDevice(
                    uid=f"fastboot:{d.get('serial', 'unknown')}",
                    serial=d.get("serial", "unknown"),
                    state="fastboot",
                    connection_mode="fastboot",
                    manufacturer="Unknown",
                    model=d.get("product", "Unknown"),
                    codename="Unknown",
                    product=d.get("product", "Unknown"),
                    chipset="UNKNOWN",
                    board_platform="Unknown",
                    android_version="Unknown",
                    build_fingerprint="Unknown",
                    bootloader_state="locked" if self.locked else "unlocked",
                    detection_confidence=_confidence(d),
                )
            )
        return simulated

    def getvar(self, serial: str, var: str) -> str:
        """Simulate `fastboot getvar <var>`.

        Raises TimeoutError on unsupported command when configured.
        Returns "Unknown" when the variable is not reported.
        """
        if self.unsupported_command and var not in ("product", "unlocked", "version-bootloader", "current-slot"):
            raise TimeoutError(f"simulated fastboot getvar {var} timed out / unsupported")

        for d in self.devices or _default_fastboot_devices():
            if d.get("serial") == serial:
                if var == "product":
                    return "Unknown" if self.unknown_product else d.get("product", "Unknown")
                if var == "unlocked":
                    return "false" if self.locked else "true"
                if var == "version-bootloader":
                    return d.get("version_bootloader", "Unknown")
                if var == "current-slot":
                    return d.get("current_slot", "Unknown")
        return "Unknown"

    def devices(self) -> list[str]:
        """Simulate `fastboot devices` output lines: ``<serial>\tfastboot``."""
        if self.disconnect:
            return []
        return [d.get("serial", "unknown") for d in (self.devices or _default_fastboot_devices())]


def _confidence(d: dict) -> str:
    present = sum(
        1
        for k in ("product", "version_bootloader", "current_slot")
        if d.get(k) and d.get(k) != "Unknown"
    )
    if present >= 3:
        return "high"
    if present >= 1:
        return "medium"
    return "low"


def _default_fastboot_devices() -> list[dict]:
    return [
        {
            "serial": "SIMULATED-FASTBOOT-001",
            "product": "merlin",
            "unlocked": False,
            "current_slot": "a",
            "version_bootloader": "1.0.0",
        }
    ]
