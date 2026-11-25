"""Part C Group 9 — Compatibility.

Tests compatibility status validation, summary, NOT_TESTED default, and
repository operations. No physical device required.
"""
from __future__ import annotations

from core.compatibility.models import (
    CompatibilityProtocol,
    CompatibilityResult,
    CompatibilityStatus,
)
from database.repositories.repos import CompatibilityRepository


def test_compatibility_status_enum() -> None:
    assert CompatibilityStatus.SUPPORTED.value == "SUPPORTED"
    assert CompatibilityStatus.PARTIALLY_SUPPORTED.value == "PARTIALLY_SUPPORTED"
    assert CompatibilityStatus.UNSUPPORTED.value == "UNSUPPORTED"
    assert CompatibilityStatus.NOT_TESTED.value == "NOT_TESTED"


def test_compatibility_protocol_enum() -> None:
    assert CompatibilityProtocol.ADB.value == "ADB"
    assert CompatibilityProtocol.FASTBOOT.value == "Fastboot"
    assert CompatibilityProtocol.USB.value == "USB"
    assert CompatibilityProtocol.MTK.value == "MTK"
    assert CompatibilityProtocol.FIRMWARE.value == "Firmware"


def test_compatibility_result_default_not_tested() -> None:
    r = CompatibilityResult(device_model="X", protocol="ADB")
    assert r.test_result == CompatibilityStatus.NOT_TESTED


def test_compatibility_result_to_dict_and_back() -> None:
    r = CompatibilityResult(
        device_model="Xiaomi Redmi",
        chipset="UNKNOWN",
        protocol="Fastboot",
        test_result=CompatibilityStatus.SUPPORTED,
        evidence_log="fastboot devices OK",
    )
    d = r.to_dict()
    assert d["test_result"] == "SUPPORTED"
    r2 = CompatibilityResult.from_dict(d)
    assert r2.test_result == CompatibilityStatus.SUPPORTED
    assert r2.device_model == "Xiaomi Redmi"


def test_compatibility_repository_save_and_list(tmp_path, monkeypatch) -> None:
    from database.database import Database

    db = Database(tmp_path / "nexus.db")
    repo = CompatibilityRepository(db)
    try:
        r = CompatibilityResult(
            device_model="Redmi Note",
            chipset="UNKNOWN",
            protocol="ADB",
            test_result=CompatibilityStatus.SUPPORTED,
            evidence_log="adb devices -l OK",
        )
        rid = repo.save(r)
        assert isinstance(rid, int)

        latest = repo.latest_for("Redmi Note", "ADB", limit=5)
        assert len(latest) == 1
        assert latest[0]["test_result"] == "SUPPORTED"

        all_results = repo.list_all(limit=10)
        assert len(all_results) >= 1

        supported = repo.by_status(CompatibilityStatus.SUPPORTED, limit=10)
        assert len(supported) >= 1

        summary = repo.summary()
        assert len(summary) >= 1
    finally:
        db.close()


def test_compatibility_no_claimed_support_without_evidence() -> None:
    # Default must be NOT_TESTED; SUPPORTED requires explicit evidence log
    r = CompatibilityResult(device_model="X", protocol="ADB")
    assert r.test_result == CompatibilityStatus.NOT_TESTED
    assert r.evidence_log == ""
