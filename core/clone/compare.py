"""System Clone snapshot comparison (SC-07). Pure logic: no I/O, no device access.

Partitions are matched by (name, slot). A SHA-256 difference is only reported when both sides really have a hash.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from core.clone.models import PartitionEntry, SystemSnapshot

_IGNORED_DEVICE_FIELDS = {"detection_confidence", "connection_mode"}


@dataclass
class PartitionChange:
    name: str
    slot: str
    kind: str          # added | removed | changed
    detail: str

    def to_dict(self) -> dict[str, str]:
        return {"partition": self.name, "slot": self.slot, "kind": self.kind, "detail": self.detail}


@dataclass
class SnapshotDiff:
    left_label: str
    right_label: str
    device_changes: list[str] = field(default_factory=list)
    partition_changes: list[PartitionChange] = field(default_factory=list)
    unchanged_partitions: int = 0

    @property
    def identical(self) -> bool:
        return not self.device_changes and not self.partition_changes

    def to_dict(self) -> dict[str, object]:
        return {"left": self.left_label, "right": self.right_label, "identical": self.identical,
                "device_changes": list(self.device_changes), "unchanged_partitions": self.unchanged_partitions,
                "partition_changes": [c.to_dict() for c in self.partition_changes]}


def _key(p: PartitionEntry) -> tuple[str, str]:
    return (p.name, p.slot)


def _partition_changes(a: PartitionEntry, b: PartitionEntry) -> list[str]:
    out: list[str] = []
    if a.size_bytes != b.size_bytes and (a.size_bytes is not None and b.size_bytes is not None):
        out.append(f"size {a.size_bytes} -> {b.size_bytes} bytes")
    elif (a.size_bytes is None) != (b.size_bytes is None):
        out.append("size known on one side only")
    if a.sha256 and b.sha256 and a.sha256 != b.sha256:
        out.append(f"sha256 {a.sha256[:12]}... -> {b.sha256[:12]}...")
    elif bool(a.sha256) != bool(b.sha256):
        out.append("image hash available on one side only")
    return out


def compare_snapshots(left: SystemSnapshot, right: SystemSnapshot) -> SnapshotDiff:
    diff = SnapshotDiff(left.label or left.snapshot_id[:8], right.label or right.snapshot_id[:8])
    ld, rd = left.device.to_dict(), right.device.to_dict()
    for key in sorted(set(ld) | set(rd)):
        if key in _IGNORED_DEVICE_FIELDS:
            continue
        if ld.get(key) != rd.get(key):
            diff.device_changes.append(f"{key}: {ld.get(key)!s} -> {rd.get(key)!s}")
    lp, rp = {_key(p): p for p in left.partitions}, {_key(p): p for p in right.partitions}
    for k in sorted(set(lp) | set(rp)):
        name, slot = k
        if k not in rp:
            diff.partition_changes.append(PartitionChange(name, slot, "removed", "only in the left snapshot"))
        elif k not in lp:
            diff.partition_changes.append(PartitionChange(name, slot, "added", "only in the right snapshot"))
        else:
            changes = _partition_changes(lp[k], rp[k])
            if changes:
                diff.partition_changes.append(PartitionChange(name, slot, "changed", "; ".join(changes)))
            else:
                diff.unchanged_partitions += 1
    return diff
