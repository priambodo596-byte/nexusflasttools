"""Part C Group 5 — Device Discovery: ADB.

Tests ADB device discovery, multiple devices, missing executable, unauthorized
device. Uses simulators; no physical device required.
"""
from __future__ import annotations

import pytest

from core.hardware.adapter import HardwareAdapter, HardwareBackend
from core.hardware.simulator.adb_simulator import AdbSimulator


def test_adb_connected_device() -> None:
    adapter = HardwareAdapter(backend=HardwareBackend.SIMULATED)
    adapter.scenario_connected_device()
    profiles = adapter.discover_adb()
    assert len(profiles) == 1
    assert profiles[0].connection_mode == "adb"
    assert profiles[0].manufacturer == "Xiaomi"


def test_adb_unauthorized_device() -> None:
    adapter = HardwareAdapter(backend=HardwareBackend.SIMULATED)
    adapter.scenario_unauthorized_device()
    profiles = adapter.discover_adb()
    assert len(profiles) == 1
    assert profiles[0].connection_mode == "adb"


def test_adb_multiple_devices() -> None:
    adapter = HardwareAdapter(backend=HardwareBackend.SIMULATED)
    adapter.scenario_multiple_devices()
    profiles = adapter.discover_adb()
    assert len(profiles) == 2


def test_adb_device_disconnected() -> None:
    adapter = HardwareAdapter(backend=HardwareBackend.SIMULATED)
    adapter.scenario_device_disconnected()
    profiles = adapter.discover_adb()
    assert len(profiles) == 0


def test_adb_command_timeout() -> None:
    adapter = HardwareAdapter(backend=HardwareBackend.SIMULATED)
    adapter.scenario_command_timeout()
    with pytest.raises(TimeoutError):
        adapter.discover_adb()


def test_adb_device_info() -> None:
    adapter = HardwareAdapter(backend=HardwareBackend.SIMULATED)
    adapter.scenario_connected_device()
    info = adapter.adb_device_info("SIMULATED-SERIAL-001")
    assert "ro.product.manufacturer" in info
    assert "ro.product.model" in info


def test_adb_profile_chipset_unknown() -> None:
    adapter = HardwareAdapter(backend=HardwareBackend.SIMULATED)
    adapter.scenario_connected_device()
    profiles = adapter.discover_adb()
    # Default simulated device doesn't report chipset -> UNKNOWN
    assert profiles[0].chipset == "UNKNOWN"
