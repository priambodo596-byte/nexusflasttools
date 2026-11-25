"""MediaTek (BROM / preloader / VCOM) simulator for offline development and testing.

Returns simulated MediaTek device results. Never talks to a physical device.
Every device carries ``connection_mode="mtk"`` and ``detection_confidence``.

This simulator does NOT implement bootloader unlock, authentication bypass,
FRP bypass, IMEI modification, or any destructive operation.
"""
from __future__ import annotations

from typing import Optional

from core.hardware.simulator.base import BaseSimulator, SimulatedDevice


class MediaTekSimulator(BaseSimulator):
    """Simulates MediaTek BROM / preloader / VCOM device detection."""

    name = "mtk_simulator"
    connection_mode = "mtk"

    def __init__(
        self,
        devices: Optional[list[dict]] = None,
        brom: bool = False,
        vcom: bool = False,
        unsupported_chipset: bool = False,
        da_unavailable: bool = False,
        connection_timeout: bool = False,
        disconnect: bool = False,
    ) -> None:
        """Configure the simulated MediaTek environment.

        Parameters
        ----------
        devices:
            List of device dicts with keys: serial, hw_code, chipset, port,
            state ("brom" | "vcom" | "preloader").
        brom:
            If True, simulate BROM mode detection.
        vcom:
            If True, simulate VCOM port detection.
        unsupported_chipset:
            If True, the chipset reports "UNKNOWN".
        da_unavailable:
            If True, DA (Download Agent) is unavailable.
        connection_timeout:
            If True, simulate a connection timeout.
        disconnect:
            If True, simulate no devices (disconnected).
        """
        self.devices = devices or []
        self.brom = brom
        self.vcom = vcom
        self.unsupported_chipset = unsupported_chipset
        self.da_unavailable = da_unavailable
        self.connection_timeout = connection_timeout
        self.disconnect = disconnect

    def scan(self) -> list[SimulatedDevice]:
        """Return simulated MediaTek devices."""
        if self.disconnect:
            return []
        if self.connection_timeout:
            raise TimeoutError("simulated MediaTek connection timed out")

        simulated: list[SimulatedDevice] = []
        source = self.devices if self.devices else _default_mtk_devices()

        for d in source:
            state = d.get("state", "brom" if self.brom else "vcom" if self.vcom else "unknown")
            simulated.append(
                SimulatedDevice(
                    uid=f"mtk:{d.get('serial', 'unknown')}",
                    serial=d.get("serial", "unknown"),
                    state=state,
                    connection_mode="mtk",
                    manufacturer=d.get("manufacturer", "Unknown"),
                    model=d.get("model", "Unknown"),
                    codename=d.get("codename", "Unknown"),
                    product=d.get("product", "Unknown"),
                    chipset="UNKNOWN" if self.unsupported_chipset else d.get("chipset", "UNKNOWN"),
                    board_platform=d.get("board_platform", "Unknown"),
                    android_version="Unknown",
                    build_fingerprint="Unknown",
                    bootloader_state="unknown",
                    detection_confidence=_confidence(d, self.unsupported_chipset),
                )
            )
        return simulated

    def identify(self, serial: str) -> dict[str, str]:
        """Simulate device identification (hw_code, etc.).

        Returns facts actually "reported" by the simulated device. Never invents
        values not present in the configuration.
        """
        if self.connection_timeout:
            raise TimeoutError("simulated MediaTek identify timed out")
        if self.da_unavailable:
            raise RuntimeError("DA unavailable: cannot identify device")
        for d in self.devices or _default_mtk_devices():
            if d.get("serial") == serial:
                return {
                    "hw_code": d.get("hw_code", "UNKNOWN"),
                    "chipset": "UNKNOWN" if self.unsupported_chipset else d.get("chipset", "UNKNOWN"),
                    "port": d.get("port", "Unknown"),
                    "state": d.get("state", "unknown"),
                }
        return {"hw_code": "UNKNOWN", "chipset": "UNKNOWN", "port": "Unknown", "state": "not_found"}

    def da_status(self) -> str:
        """Simulate DA availability status.

        Returns "available" or "unavailable" based on configuration.
        """
        return "unavailable" if self.da_unavailable else "available"


def _confidence(d: dict, unsupported_chipset: bool) -> str:
    present = sum(
        1
        for k in ("manufacturer", "model", "codename", "product", "chipset", "board_platform")
        if d.get(k) and d.get(k) not in ("Unknown", "UNKNOWN")
    )
    if unsupported_chipset:
        present = max(0, present - 1)
    if present >= 4:
        return "high"
    if present >= 2:
        return "medium"
    return "low"


def _default_mtk_devices() -> list[dict]:
    return [
        {
            "serial": "SIMULATED-MTK-001",
            "state": "brom",
            "manufacturer": "Unknown",
            "model": "Unknown",
            "codename": "Unknown",
            "product": "Unknown",
            "chipset": "UNKNOWN",
            "board_platform": "Unknown",
            "hw_code": "UNKNOWN",
            "port": "Unknown",
        }
    ]
