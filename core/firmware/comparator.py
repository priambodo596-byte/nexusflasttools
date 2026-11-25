"""Compare two firmware analysis reports."""
from __future__ import annotations

from dataclasses import dataclass, field

from core.firmware.analyzer import FirmwareReport

_META = ("firmware_type", "device_model", "product", "platform", "chipset", "android_version",
         "build_number", "storage", "gpt")


@dataclass
class Comparison:
    only_a: list[str] = field(default_factory=list)
    only_b: list[str] = field(default_factory=list)
    size_diff: list[tuple[str, int, int]] = field(default_factory=list)
    hash_diff: list[tuple[str, str, str]] = field(default_factory=list)
    hash_unverified: list[str] = field(default_factory=list)
    metadata_diff: list[tuple[str, str, str]] = field(default_factory=list)
    missing_partitions_in_b: list[str] = field(default_factory=list)
    missing_partitions_in_a: list[str] = field(default_factory=list)

    @property
    def identical(self) -> bool:
        return not (self.only_a or self.only_b or self.size_diff or self.hash_diff or self.metadata_diff
                    or self.missing_partitions_in_a or self.missing_partitions_in_b)


def compare(a: FirmwareReport, b: FirmwareReport) -> Comparison:
    out = Comparison()
    fa, fb = {f.path: f for f in a.files}, {f.path: f for f in b.files}
    out.only_a = sorted(set(fa) - set(fb))
    out.only_b = sorted(set(fb) - set(fa))
    for path in sorted(set(fa) & set(fb)):
        x, y = fa[path], fb[path]
        if x.size != y.size:
            out.size_diff.append((path, x.size, y.size))
        if x.sha256 and y.sha256:
            if x.sha256 != y.sha256:
                out.hash_diff.append((path, x.sha256, y.sha256))
        elif x.size == y.size:
            out.hash_unverified.append(path)   # same size but no hashes: cannot claim identical
    for attr in _META:
        va, vb = getattr(a, attr), getattr(b, attr)
        if va != vb:
            out.metadata_diff.append((attr, str(va), str(vb)))
    pa, pb = set(a.partitions), set(b.partitions)
    out.missing_partitions_in_b = sorted(pa - pb)
    out.missing_partitions_in_a = sorted(pb - pa)
    return out
