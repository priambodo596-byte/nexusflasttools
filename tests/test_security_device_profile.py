"""Part C Group 8 — Device Profile.

Tests DeviceProfile persistence, chipset UNKNOWN default, detection confidence,
and repository operations. No physical device required.
"""
from __future__ import annotations

import time

from core.devices.profile import DeviceProfile
from database.repositories.repos import DeviceProfileRepository


def test_device_profile_defaults() -> None:
    p = DeviceProfile()
    assert p.manufacturer == "Unknown"
    assert p.model == "Unknown"
    assert p.chipset == "UNKNOWN"
    assert p.connection_mode == "Unknown"
    assert p.detection_confidence == "low"


def test_device_profile_to_dict_and_back() -> None:
    p = DeviceProfile(
        manufacturer="Xiaomi",
        model="Redmi Note",
        chipset="UNKNOWN",
        connection_mode="adb",
        detection_confidence="high",
    )
    d = p.to_dict()
    assert d["manufacturer"] == "Xiaomi"
    assert d["chipset"] == "UNKNOWN"
    p2 = DeviceProfile.from_dict(d)
    assert p2.manufacturer == "Xiaomi"
    assert p2.chipset == "UNKNOWN"


def test_device_profile_vid_pid() -> None:
    p = DeviceProfile(usb_vid=0x2717, usb_pid=0x4102)
    assert p.vid_pid == "2717:4102"

    p2 = DeviceProfile()
    assert p2.vid_pid == "-"


def test_device_profile_repository_save_and_list(tmp_path, monkeypatch) -> None:
    from database.database import Database

    db = Database(tmp_path / "nexus.db")
    repo = DeviceProfileRepository(db)
    try:
        p = DeviceProfile(
            manufacturer="Xiaomi",
            model="Redmi Note",
            chipset="UNKNOWN",
            connection_mode="adb",
            detection_confidence="high",
        )
        repo.save("adb:SERIAL001", p)
        time.sleep(0.01)
        latest = repo.latest_for_uid("adb:SERIAL001")
        assert latest is not None
        assert latest["manufacturer"] == "Xiaomi"
        assert latest["chipset"] == "UNKNOWN"

        all_profiles = repo.list(limit=10)
        assert len(all_profiles) >= 1

        unknown_chipset = repo.by_chipset("UNKNOWN", limit=10)
        assert len(unknown_chipset) >= 1
    finally:
        db.close()


def test_device_profile_repository_empty_uid(tmp_path, monkeypatch) -> None:
    from database.database import Database

    db = Database(tmp_path / "nexus.db")
    repo = DeviceProfileRepository(db)
    try:
        assert repo.latest_for_uid("nonexistent") is None
        assert repo.list(limit=5) == []
    finally:
        db.close()
