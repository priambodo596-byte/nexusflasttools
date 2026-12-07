"""System Clone compatibility analysis and migration planning (SC-06). Pure logic: no I/O, no device access.

Reuses ``core.firmware.compatibility.check`` for identity matching and ``core.safety.risk_level`` for partition risk.
The migration plan is a DOCUMENT: nothing here flashes, writes or executes anything. Partitions holding identity or
calibration data (IMEI/NVRAM, persist, security) are always excluded, and a plan is never "ready" on weak evidence.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from core.clone.models import CompatibilityVerdict, CompatLevel, PartitionEntry, SystemSnapshot
from core.devices.profile import DeviceProfile
from core.firmware.compatibility import Compat, Facts, check
from core.safety import risk_level


def profile_facts(p: DeviceProfile) -> Facts:
    return Facts(model=p.model, product=p.product, platform=p.board_platform, chipset=p.chipset,
                 android_version=p.android_version, build=p.build_fingerprint)


def _key(p: PartitionEntry) -> tuple[str, str]:
    return (p.name, p.slot)


def analyze(source: SystemSnapshot, target: DeviceProfile,
            target_partitions: list[PartitionEntry] | None = None) -> CompatibilityVerdict:
    """Compare a source snapshot with a target device. Layout is only judged when ``target_partitions`` is given."""
    ident = check(profile_facts(target), profile_facts(source.device))   # device=target, "firmware"=source
    reasons = list(ident.reasons)
    warnings: list[str] = []
    blocking = False

    if source.simulated:
        warnings.append("The source snapshot is SIMULATED data; do not treat this verdict as real.")

    if target_partitions is None:
        warnings.append("Target partition layout was not read, so layout compatibility is unverified.")
    elif not target_partitions:
        warnings.append("The target snapshot lists no partitions, so layout compatibility is unverified.")
    else:
        tgt = {_key(p): p for p in target_partitions}
        tgt_names = {p.name for p in target_partitions}
        src_ab = any(p.slot for p in source.partitions)
        tgt_ab = any(p.slot for p in target_partitions)
        if src_ab != tgt_ab:
            blocking = True
            reasons.append("Slot scheme differs: " + ("source uses A/B slots, target does not."
                                                      if src_ab else "target uses A/B slots, source does not."))
        for p in source.partitions:
            if not (p.image_file or p.acquired):
                continue                           # nothing to migrate for this entry
            t = tgt.get(_key(p))
            if t is None:
                if p.name in tgt_names and src_ab == tgt_ab:
                    continue
                reasons.append(f"Partition {p.name!r} has no counterpart on the target.")
                if risk_level(p.name) != "critical":
                    blocking = True
            elif p.size_bytes and t.size_bytes and p.size_bytes > t.size_bytes:
                blocking = True
                reasons.append(f"Partition {p.name!r}: source ({p.size_bytes} B) is larger than target "
                               f"({t.size_bytes} B).")
            elif p.size_bytes and t.size_bytes and p.size_bytes < t.size_bytes:
                warnings.append(f"Partition {p.name!r}: target is larger than source; layout differs.")

    if blocking or ident.status is Compat.INCOMPATIBLE:
        level = CompatLevel.INCOMPATIBLE
    elif ident.status is Compat.INSUFFICIENT:
        level = CompatLevel.UNKNOWN
    elif ident.status is Compat.COMPATIBLE and target_partitions and not warnings:
        level = CompatLevel.COMPATIBLE
    else:
        level = CompatLevel.COMPATIBLE_WITH_WARNINGS
    return CompatibilityVerdict(level=level, reasons=reasons, warnings=warnings)


# ---------------------------------------------------------------------------------------------- planning
@dataclass
class PlanStep:
    partition: str
    slot: str
    action: str            # include | review | exclude | blocked
    risk: str              # critical | high | medium | normal
    reason: str

    def to_dict(self) -> dict[str, str]:
        return {"partition": self.partition, "slot": self.slot, "action": self.action,
                "risk": self.risk, "reason": self.reason}


@dataclass
class MigrationPlan:
    verdict: CompatLevel
    steps: list[PlanStep] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for s in self.steps:
            out[s.action] = out.get(s.action, 0) + 1
        return out

    @property
    def ready(self) -> bool:
        """True only when the verdict is fully COMPATIBLE and nothing is blocked."""
        return self.verdict is CompatLevel.COMPATIBLE and not self.counts.get("blocked")

    def to_dict(self) -> dict[str, object]:
        return {"verdict": self.verdict.value, "ready": self.ready, "counts": self.counts,
                "notes": list(self.notes), "steps": [s.to_dict() for s in self.steps]}


def plan_migration(source: SystemSnapshot, verdict: CompatibilityVerdict) -> MigrationPlan:
    """Turn a source snapshot + verdict into an ordered, reviewable plan (no execution)."""
    plan = MigrationPlan(verdict=verdict.level)
    plan.notes.append("This plan is a document. This tool does not execute it; review every step before acting.")
    plan.notes.extend(verdict.warnings)
    blocked = verdict.level in (CompatLevel.INCOMPATIBLE, CompatLevel.UNKNOWN)
    if blocked:
        plan.notes.append("Verdict is " + verdict.level.value + ": no partition is cleared for migration.")
    for p in source.partitions:
        risk = risk_level(p.name)
        if not p.image_file:
            step = PlanStep(p.name, p.slot, "exclude", risk, "no image in the snapshot (metadata only)")
        elif risk == "critical":
            step = PlanStep(p.name, p.slot, "exclude", risk,
                            "identity / calibration / security data is device-specific and never migrated")
        elif blocked:
            step = PlanStep(p.name, p.slot, "blocked", risk, f"verdict {verdict.level.value}")
        elif p.integrity.value in ("mismatch", "missing"):
            step = PlanStep(p.name, p.slot, "blocked", risk, f"image integrity is {p.integrity.value}")
        elif risk == "high":
            step = PlanStep(p.name, p.slot, "review", risk,
                            "bootloader-level partition: a wrong image can brick the device; manual review required")
        elif p.integrity.value != "verified":
            step = PlanStep(p.name, p.slot, "review", risk, "image integrity not verified against an expected digest")
        else:
            step = PlanStep(p.name, p.slot, "include", risk,
                            "medium-risk partition" if risk == "medium" else "image verified")
        plan.steps.append(step)
    order = {"include": 0, "review": 1, "blocked": 2, "exclude": 3}
    plan.steps.sort(key=lambda s: (order[s.action], s.partition, s.slot))
    return plan
