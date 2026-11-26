"""Part C Group 6 — Device Discovery: Fastboot.

Tests fastboot device discovery, getvar, bootloader state, current slot,
unknown product, unsupported command. Uses simulators; no physical device required.
"""
from __future__ import annotations

import pytest

from core.hardware.adapter import HardwareAdapter, HardwareBackend


def test_fastboot_device_detected() -> None:
    adapter = HardwareAdapter(backend=HardwareBackend.SIMULATED)
    profiles = adapter.discover_fastboot()
    assert len(profiles) == 1
    assert profiles[0].connection_mode == "fastboot"


def test_fastboot_locked_bootloader() -> None:
    adapter = HardwareAdapter(backend=HardwareBackend.SIMULATED)
    adapter.scenario_locked_bootloader()
    info = adapter.fastboot_device_info("SIMULATED-FASTBOOT-001")
    assert info.get("unlocked") == "false"


def test_fastboot_unlocked_bootloader() -> None:
    adapter = HardwareAdapter(backend=HardwareBackend.SIMULATED)
    adapter.scenario_unlocked_bootloader()
    info = adapter.fastboot_device_info("SIMULATED-FASTBOOT-001")
    assert info.get("unlocked") == "true"


def test_fastboot_unknown_product() -> None:
    adapter = HardwareAdapter(backend=HardwareBackend.SIMULATED)
    adapter.scenario_unknown_product()
    info = adapter.fastboot_device_info("SIMULATED-FASTBOOT-001")
    assert info.get("product") == "Unknown"


def test_fastboot_current_slot() -> None:
    adapter = HardwareAdapter(backend=HardwareBackend.SIMULATED)
    info = adapter.fastboot_device_info("SIMULATED-FASTBOOT-001")
    assert "current-slot" in info


def test_fastboot_unsupported_command() -> None:
    adapter = HardwareAdapter(backend=HardwareBackend.SIMULATED)
    adapter.scenario_unsupported_command()
    with pytest.raises(TimeoutError):
        adapter._fastboot.getvar("SIMULATED-FASTBOOT-001", "unsupported-var")


def test_fastboot_device_disconnected() -> None:
    adapter = HardwareAdapter(backend=HardwareBackend.SIMULATED)
    adapter.scenario_device_disconnected()
    profiles = adapter.discover_fastboot()
    assert len(profiles) == 0
