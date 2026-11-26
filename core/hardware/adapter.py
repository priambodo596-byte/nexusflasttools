"""Unified hardware adapter: simulator and real adapter share the same interface.

The application can switch between simulated and real hardware backends without
changing caller code. Simulators are used for offline development and testing;
real adapters (AdbManager, FastbootManager, MTKFlashAdapter) are used when
physical hardware is available.

Every result from a simulator carries ``connection_mode="simulated"`` so it is
never mistaken for real hardware validation.
"""
from __future__ import annotations

import logging
from enum import Enum
from typing import Optional

from core.android.adb_manager import AdbManager
from core.android.fastboot_manager import FastbootManager
from core.devices.profile import DeviceProfile
from core.devices.discovery import profile_from_adb_info, profile_from_fastboot_info
from core.hardware.simulator.adb_simulator import AdbSimulator
from core.hardware.simulator.fastboot_simulator import FastbootSimulator
from core.hardware.simulator.mtk_simulator import MediaTekSimulator
from core.mtk.mtk_adapter import MTKFlashAdapter
from core.safety import ModeGuard

log = logging.getLogger(__name__)


class HardwareBackend(Enum):
    SIMULATED = "simulated"
    REAL = "real"


class HardwareAdapter:
    """Unified adapter that routes calls to either simulators or real backends.

    Parameters
    ----------
    backend:
        ``HardwareBackend.SIMULATED`` for offline development, or
        ``HardwareBackend.REAL`` for physical hardware.
    adb_path_getter:
        Callable returning the ADB executable path (real backend only).
    fastboot_path_getter:
        Callable returning the fastboot executable path (real backend only).
    guard:
        :class:`ModeGuard` for write-gated operations (real backend only).
    adb_simulator, fastboot_simulator, mtk_simulator:
        Pre-configured simulators (simulated backend only).
    """

    def __init__(
        self,
        backend: HardwareBackend = HardwareBackend.SIMULATED,
        adb_path_getter=None,
        fastboot_path_getter=None,
        guard: Optional[ModeGuard] = None,
        adb_simulator=None,
        fastboot_simulator=None,
        mtk_simulator=None,
    ) -> None:
        self.backend = backend
        self._guard = guard

        if backend is HardwareBackend.SIMULATED:
            self._adb = adb_simulator or AdbSimulator()
            self._fastboot = fastboot_simulator or FastbootSimulator()
            self._mtk = mtk_simulator or MediaTekSimulator()
            self._real_adb = None
            self._real_fastboot = None
            self._real_mtk = None
        else:
            self._adb = None
            self._fastboot = None
            self._mtk = None
            self._real_adb = AdbManager(adb_path_getter, guard) if adb_path_getter and guard else None
            self._real_fastboot = (
                FastbootManager(fastboot_path_getter, guard) if fastboot_path_getter and guard else None
            )
            self._real_mtk = MTKFlashAdapter() if guard else None

    # ---- backend info
    @property
    def mode(self) -> str:
        return self.backend.value

    @property
    def is_simulated(self) -> bool:
        return self.backend is HardwareBackend.SIMULATED

    # ---- discovery
    def discover_adb(self) -> list[DeviceProfile]:
        """Discover ADB devices (simulated or real)."""
        if self.is_simulated:
            devices = self._adb.scan()
            return [d.to_profile() for d in devices]
        if self._real_adb is None:
            return []
        try:
            infos = self._real_adb.list_devices()
            return [
                profile_from_adb_info(d.serial, self._real_adb.device_info(d.serial)) for d in infos
            ]
        except Exception:
            log.exception("Real ADB discovery failed")
            return []

    def discover_fastboot(self) -> list[DeviceProfile]:
        """Discover fastboot devices (simulated or real)."""
        if self.is_simulated:
            devices = self._fastboot.scan()
            return [d.to_profile() for d in devices]
        if self._real_fastboot is None:
            return []
        try:
            infos = self._real_fastboot.list_devices()
            return [
                profile_from_fastboot_info(d.serial, self._real_fastboot.device_info(d.serial))
                for d in infos
            ]
        except Exception:
            log.exception("Real fastboot discovery failed")
            return []

    def discover_mtk(self) -> list[DeviceProfile]:
        """Discover MediaTek devices (simulated or real)."""
        if self.is_simulated:
            devices = self._mtk.scan()
            return [d.to_profile() for d in devices]
        # Real MTK detection goes through USB/COM enumeration; not implemented here.
        return []

    def discover_all(self) -> list[DeviceProfile]:
        """Discover devices from all backends (ADB + fastboot + MTK)."""
        profiles: list[DeviceProfile] = []
        profiles.extend(self.discover_adb())
        profiles.extend(self.discover_fastboot())
        profiles.extend(self.discover_mtk())
        return profiles

    # ---- device info
    def adb_device_info(self, serial: str) -> dict[str, str]:
        """Get ADB device properties (simulated or real)."""
        if self.is_simulated:
            return self._adb.getprop(serial)
        if self._real_adb is None:
            return {}
        try:
            return self._real_adb.device_info(serial)
        except Exception:
            log.exception("Real ADB device_info failed")
            return {}

    def fastboot_device_info(self, serial: str) -> dict[str, str]:
        """Get fastboot device properties (simulated or real)."""
        if self.is_simulated:
            info = {}
            for var in ("product", "unlocked", "version-bootloader", "current-slot"):
                try:
                    info[var] = self._fastboot.getvar(serial, var)
                except Exception:
                    info[var] = "Unknown"
            return info
        if self._real_fastboot is None:
            return {}
        try:
            return self._real_fastboot.device_info(serial)
        except Exception:
            log.exception("Real fastboot device_info failed")
            return {}

    # ---- simulator configuration (simulated backend only)
    def configure_adb(self, **kwargs) -> None:
        """Reconfigure the ADB simulator (simulated backend only)."""
        if not self.is_simulated:
            raise RuntimeError("configure_adb is only available in simulated mode")
        for k, v in kwargs.items():
            setattr(self._adb, k, v)

    def configure_fastboot(self, **kwargs) -> None:
        """Reconfigure the Fastboot simulator (simulated backend only)."""
        if not self.is_simulated:
            raise RuntimeError("configure_fastboot is only available in simulated mode")
        for k, v in kwargs.items():
            setattr(self._fastboot, k, v)

    def configure_mtk(self, **kwargs) -> None:
        """Reconfigure the MediaTek simulator (simulated backend only)."""
        if not self.is_simulated:
            raise RuntimeError("configure_mtk is only available in simulated mode")
        for k, v in kwargs.items():
            setattr(self._mtk, k, v)

    # ---- simulator scenario helpers
    def scenario_connected_device(self) -> None:
        """Simulate: one authorized ADB device connected."""
        self.configure_adb(disconnect=False, unauthorized=False, multiple=False, command_timeout=False)

    def scenario_unauthorized_device(self) -> None:
        """Simulate: ADB device connected but USB debugging not authorized."""
        self.configure_adb(unauthorized=True)

    def scenario_multiple_devices(self) -> None:
        """Simulate: two ADB devices connected."""
        self.configure_adb(multiple=True)

    def scenario_device_disconnected(self) -> None:
        """Simulate: no devices connected (all backends)."""
        self.configure_adb(disconnect=True)
        self.configure_fastboot(disconnect=True)
        self.configure_mtk(disconnect=True)

    def scenario_command_timeout(self) -> None:
        """Simulate: ADB command times out."""
        self.configure_adb(command_timeout=True)

    def scenario_locked_bootloader(self) -> None:
        """Simulate: fastboot device with locked bootloader."""
        self.configure_fastboot(locked=True)

    def scenario_unlocked_bootloader(self) -> None:
        """Simulate: fastboot device with unlocked bootloader."""
        self.configure_fastboot(locked=False)

    def scenario_unknown_product(self) -> None:
        """Simulate: fastboot device reports unknown product."""
        self.configure_fastboot(unknown_product=True)

    def scenario_unsupported_command(self) -> None:
        """Simulate: fastboot getvar on unsupported variable."""
        self.configure_fastboot(unsupported_command=True)

    def scenario_brom_detected(self) -> None:
        """Simulate: MediaTek BROM device detected."""
        self.configure_mtk(brom=True, vcom=False, disconnect=False)

    def scenario_vcom_detected(self) -> None:
        """Simulate: MediaTek VCOM port detected."""
        self.configure_mtk(vcom=True, brom=False, disconnect=False)

    def scenario_unsupported_chipset(self) -> None:
        """Simulate: MediaTek device with unsupported/unknown chipset."""
        self.configure_mtk(unsupported_chipset=True)

    def scenario_da_unavailable(self) -> None:
        """Simulate: MediaTek Download Agent unavailable."""
        self.configure_mtk(da_unavailable=True)

    def scenario_mtk_timeout(self) -> None:
        """Simulate: MediaTek connection timeout."""
        self.configure_mtk(connection_timeout=True)
