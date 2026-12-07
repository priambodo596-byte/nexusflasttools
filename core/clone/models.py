"""System Clone domain model (SC-02). Pure data: no I/O, no Qt, no device access.

Only facts that were really acquired or imported are stored. Unknown values stay None / empty / "Unknown";
nothing is guessed or filled with placeholder data.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from core.devices.profile import DeviceProfile

MANIFEST_SCHEMA_VERSION = 1


class SourceKind(str, Enum):
    LIVE_ADB = "live_adb"
    LIVE_FASTBOOT = "live_fastboot"
    OFFLINE_FIRMWARE = "offline_firmware"
    OFFLINE_BACKUP = "offline_backup"


class IntegrityStatus(str, Enum):
    UNVERIFIED = "unverified"        # never hashed
    HASHED = "hashed"                # SHA-256 recorded as a baseline, nothing to compare it against yet
    VERIFIED = "verified"            # SHA-256 matches an expected digest
    MISMATCH = "mismatch"
    MISSING = "missing"


class CompatLevel(str, Enum):
    COMPATIBLE = "compatible"
    COMPATIBLE_WITH_WARNINGS = "compatible_with_warnings"
    INCOMPATIBLE = "incompatible"
    UNKNOWN = "unknown"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


@dataclass
class PartitionEntry:
    name: str
    size_bytes: int | None = None
    sha256: str = ""                 # empty until an image was really hashed
    image_file: str = ""             # relative path inside the snapshot folder; empty when not acquired
    slot: str = ""                   # "", "a" or "b"
    acquired: bool = False
    integrity: IntegrityStatus = IntegrityStatus.UNVERIFIED
    notes: str = ""

    def to_dict(self) -> dict[str, object]:
        return {"name": self.name, "size_bytes": self.size_bytes, "sha256": self.sha256,
                "image_file": self.image_file, "slot": self.slot, "acquired": self.acquired,
                "integrity": self.integrity.value, "notes": self.notes}

    @classmethod
    def from_dict(cls, d: dict[str, object]) -> "PartitionEntry":
        size = d.get("size_bytes")
        try:
            integrity = IntegrityStatus(str(d.get("integrity", "unverified")))
        except ValueError:
            integrity = IntegrityStatus.UNVERIFIED
        return cls(name=str(d.get("name", "")),
                   size_bytes=size if isinstance(size, int) and not isinstance(size, bool) and size >= 0 else None,
                   sha256=str(d.get("sha256", "")), image_file=str(d.get("image_file", "")),
                   slot=str(d.get("slot", "")), acquired=bool(d.get("acquired", False)),
                   integrity=integrity, notes=str(d.get("notes", "")))


@dataclass
class SystemSnapshot:
    source_kind: SourceKind
    device: DeviceProfile = field(default_factory=DeviceProfile)
    label: str = ""
    snapshot_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    created: str = field(default_factory=_now)
    partitions: list[PartitionEntry] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    simulated: bool = False          # True when produced by a simulation engine: never presented as real data
    source_path: str = ""            # offline imports: folder the images were read from (images are referenced, not copied)

    @property
    def total_bytes(self) -> int:
        return sum(p.size_bytes or 0 for p in self.partitions)

    @property
    def acquired_count(self) -> int:
        return sum(1 for p in self.partitions if p.acquired)

    def partition(self, name: str) -> PartitionEntry | None:
        return next((p for p in self.partitions if p.name == name), None)

    def to_dict(self) -> dict[str, object]:
        return {"snapshot_id": self.snapshot_id, "created": self.created, "label": self.label,
                "source_kind": self.source_kind.value, "simulated": self.simulated, "source_path": self.source_path,
                "device": self.device.to_dict(), "warnings": list(self.warnings),
                "partitions": [p.to_dict() for p in self.partitions]}

    @classmethod
    def from_dict(cls, d: dict[str, object]) -> "SystemSnapshot":
        dev = d.get("device")
        parts = d.get("partitions")
        warns = d.get("warnings")
        return cls(
            source_kind=SourceKind(str(d.get("source_kind", ""))),
            device=DeviceProfile.from_dict(dev) if isinstance(dev, dict) else DeviceProfile(),
            label=str(d.get("label", "")),
            snapshot_id=str(d.get("snapshot_id") or uuid.uuid4().hex),
            created=str(d.get("created") or _now()),
            partitions=[PartitionEntry.from_dict(p) for p in parts if isinstance(p, dict)]
            if isinstance(parts, list) else [],
            warnings=[str(w) for w in warns] if isinstance(warns, list) else [],
            simulated=bool(d.get("simulated", False)), source_path=str(d.get("source_path", "")))


@dataclass
class CompatibilityVerdict:
    """Result of comparing a source snapshot with a target device profile (filled in SC-06)."""
    level: CompatLevel = CompatLevel.UNKNOWN
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
