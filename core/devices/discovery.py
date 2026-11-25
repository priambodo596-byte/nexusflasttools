"""Generic device discovery: converts ADB / fastboot / USB detection results into DeviceProfile.

Read-only. Tidak melakukan flashing, formatting, unlock, atau operasi apa pun yang merusak device.
Chipset diisi UNKNOWN ketika device itself tidak melaporkannya (tidak ditebak dari VID/PID).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Callable, Optional

from core.devices.profile import DeviceProfile
from core.errors import NexusError

log = logging.getLogger(__name__)


@dataclass
class DiscoveryResult:
    profiles: list[DeviceProfile] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _confidence_from_fields(present: int, total: int) -> str:
    if total == 0:
        return "low"
    ratio = present / total
    if ratio >= 0.7:
        return "high"
    if ratio >= 0.4:
        return "medium"
    return "low"


def profile_from_adb_info(serial: str, info: dict[str, str]) -> DeviceProfile:
    """Bangun DeviceProfile dari hasil `adb shell getprop` (sudah di-parse)."""
    present = sum(1 for v in info.values() if v and v != "Unknown")
    total = len(info)
    return DeviceProfile(
        manufacturer=info.get("Manufacturer", "Unknown"),
        model=info.get("Model", "Unknown"),
        codename=info.get("Codename", "Unknown"),
        product=info.get("Android Version", "Unknown"),  # getprop doesn't expose product directly; keep version here as product fallback
        chipset=info.get("Hardware Platform", "UNKNOWN"),
        board_platform=info.get("Hardware Platform", "Unknown"),
        android_version=info.get("Android Version", "Unknown"),
        build_fingerprint=info.get("Build Number", "Unknown"),
        connection_mode="adb",
        bootloader_state=info.get("Bootloader State", "Unknown"),
        detection_confidence=_confidence_from_fields(present, total),
    )


def profile_from_fastboot_info(serial: str, info: dict[str, str]) -> DeviceProfile:
    """Bangun DeviceProfile dari hasil `fastboot getvar` (sudah di-parse)."""
    present = sum(1 for v in info.values() if v and v != "Unknown")
    total = len(info)
    return DeviceProfile(
        manufacturer="Unknown",
        model=info.get("Product", "Unknown"),
        codename="Unknown",
        product=info.get("Product", "Unknown"),
        chipset="UNKNOWN",
        board_platform="Unknown",
        android_version="Unknown",
        build_fingerprint="Unknown",
        connection_mode="fastboot",
        bootloader_state=info.get("Bootloader Unlocked", "Unknown"),
        detection_confidence=_confidence_from_fields(present, total),
    )


def profile_from_usb_descriptor(vid: Optional[int], pid: Optional[int],
                               description: str = "Unknown",
                               serial_number: str = "") -> DeviceProfile:
    """Bangun DeviceProfile hanya dari deskriptor USB (tidak ada asumsi chipset)."""
    return DeviceProfile(
        manufacturer="Unknown",
        model=description,
        codename="Unknown",
        product="Unknown",
        chipset="UNKNOWN",
        board_platform="Unknown",
        android_version="Unknown",
        build_fingerprint="Unknown",
        usb_vid=vid,
        usb_pid=pid,
        connection_mode="usb",
        bootloader_state="Unknown",
        detection_confidence="low",
    )


def discover_adb_profiles(get_adb_manager: Callable[[], object]) -> DiscoveryResult:
    """Ambil DeviceProfile untuk semua device ADB yang terdeteksi."""
    res = DiscoveryResult()
    try:
        mgr = get_adb_manager()
    except Exception as exc:  # pragma: no cover - defensive
        res.errors.append(f"ADB manager tidak tersedia: {exc}")
        return res
    if mgr is None or not getattr(mgr, "available", False):
        return res
    try:
        devices = mgr.list_devices()
    except NexusError as exc:
        res.errors.append(f"ADB list_devices gagal: {exc.detail or exc}")
        return res
    except Exception as exc:  # pragma: no cover - defensive
        log.exception("ADB list_devices crashed")
        res.errors.append(f"ADB list_devices crashed: {exc}")
        return res
    for d in devices:
        try:
            info = mgr.device_info(d.serial)
            res.profiles.append(profile_from_adb_info(d.serial, info))
        except NexusError as exc:
            res.errors.append(f"ADB getprop untuk {d.masked_serial} gagal: {exc.detail or exc}")
            res.profiles.append(DeviceProfile(
                manufacturer="Unknown", model="Unknown", chipset="UNKNOWN",
                connection_mode="adb", detection_confidence="low"))
        except Exception as exc:  # pragma: no cover - defensive
            log.exception("ADB device_info crashed for %s", d.serial)
            res.errors.append(f"ADB device_info untuk {d.serial} crashed: {exc}")
    return res


def discover_fastboot_profiles(get_fastboot_manager: Callable[[], object]) -> DiscoveryResult:
    """Ambil DeviceProfile untuk semua device fastboot yang terdeteksi."""
    res = DiscoveryResult()
    try:
        mgr = get_fastboot_manager()
    except Exception as exc:  # pragma: no cover - defensive
        res.errors.append(f"Fastboot manager tidak tersedia: {exc}")
        return res
    if mgr is None or not getattr(mgr, "available", False):
        return res
    try:
        devices = mgr.list_devices()
    except NexusError as exc:
        res.errors.append(f"Fastboot list_devices gagal: {exc.detail or exc}")
        return res
    except Exception as exc:  # pragma: no cover - defensive
        log.exception("Fastboot list_devices crashed")
        res.errors.append(f"Fastboot list_devices crashed: {exc}")
        return res
    for d in devices:
        try:
            info = mgr.device_info(d.serial)
            res.profiles.append(profile_from_fastboot_info(d.serial, info))
        except NexusError as exc:
            res.errors.append(f"Fastboot getvar untuk {d.masked_serial} gagal: {exc.detail or exc}")
            res.profiles.append(DeviceProfile(
                manufacturer="Unknown", model="Unknown", chipset="UNKNOWN",
                connection_mode="fastboot", detection_confidence="low"))
        except Exception as exc:  # pragma: no cover - defensive
            log.exception("Fastboot device_info crashed for %s", d.serial)
            res.errors.append(f"Fastboot device_info untuk {d.serial} crashed: {exc}")
    return res


def discover_all(get_adb_manager: Callable[[], object],
                 get_fastboot_manager: Callable[[], object],
                 usb_descriptors: list[tuple[Optional[int], Optional[int], str, str]] | None = None
                 ) -> DiscoveryResult:
    """Gabungkan profil dari ADB, fastboot, dan (opsional) deskriptor USB."""
    res = DiscoveryResult()
    adb = discover_adb_profiles(get_adb_manager)
    fb = discover_fastboot_profiles(get_fastboot_manager)
    res.profiles.extend(adb.profiles)
    res.profiles.extend(fb.profiles)
    res.errors.extend(adb.errors)
    res.errors.extend(fb.errors)
    if usb_descriptors:
        for vid, pid, desc, serial in usb_descriptors:
            res.profiles.append(profile_from_usb_descriptor(vid, pid, desc, serial))
    return res
