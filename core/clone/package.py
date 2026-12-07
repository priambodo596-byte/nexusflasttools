"""System Clone migration package export (SC-07). Reuses the existing bundle format (``core.packaging``).

The package is a ``.nfb`` container holding, under ``firmware/``: ``clone_manifest.json`` (the snapshot), optionally
``migration_plan.json`` / ``snapshot_comparison.json``, and the snapshot's images. ``manifest.json`` and
``checksums.sha256`` at the archive root cover every file, and ``build_bundle`` validates the archive after writing.

Safety rules:
  * identity / calibration partitions (``core.safety`` "critical") are never packaged;
  * a snapshot with a MISMATCH image is refused until it is re-verified or fixed;
  * the local source path is removed from the packaged manifest;
  * it is NOT a recovery-flashable ZIP and nothing here writes to a device.
"""
from __future__ import annotations

import copy
import glob
import json
import tempfile
from pathlib import Path
from typing import Any

from core.clone.compare import SnapshotDiff
from core.clone.compat import MigrationPlan
from core.clone.manifest import CloneManifest, write_manifest
from core.clone.models import IntegrityStatus, SystemSnapshot
from core.errors import NexusError
from core.packaging.bundle_creator import BundleResult, BundleSpec, PackProgress, build_bundle
from core.packaging.manifest_generator import ProjectInfo
from core.safety import risk_level
from utils.file_utils import iter_files, safe_child_path

PLAN_FILE = "migration_plan.json"
DIFF_FILE = "snapshot_comparison.json"
_STAGED_NAMES = {"clone_manifest.json", PLAN_FILE, DIFF_FILE}


def _prepare_snapshot(snap: SystemSnapshot, include_images: bool) -> tuple[SystemSnapshot, set[str], Path | None]:
    """Copy of the snapshot as it will be packaged, plus the set of image paths that really go into the archive."""
    pkg = copy.deepcopy(snap)
    root = Path(snap.source_path) if snap.source_path else None
    if include_images and (root is None or not root.is_dir()):
        include_images = False
        pkg.warnings.append("package: no image folder available, metadata only")
    keep: set[str] = set()
    for p in pkg.partitions:
        if not p.image_file:
            continue
        reason = ""
        target = safe_child_path(root, p.image_file) if root is not None else None
        if not include_images:
            reason = "images not included in this package"
        elif p.integrity is IntegrityStatus.MISMATCH:
            raise NexusError("E1007", f"The image of {p.name!r} failed its integrity check. Re-verify or fix it "
                                      "before exporting.")
        elif risk_level(p.name) == "critical":
            reason = "identity / calibration partitions are never packaged"
        elif target is None or not target.is_file():
            reason = "image file missing"
        if reason:
            p.image_file, p.acquired = "", False
            p.notes = (p.notes + "; " if p.notes else "") + f"not packaged: {reason}"
        else:
            keep.add(p.image_file)
    pkg.source_path = ""                                   # never ship a local absolute path
    return pkg, keep, root


def _exclude_patterns(root: Path, keep: set[str]) -> list[str]:
    """fnmatch patterns that exclude every file of ``root`` except the images in ``keep``."""
    kept_names = {Path(k).name for k in keep}
    patterns: list[str] = []
    for f in iter_files(root):
        rel = f.relative_to(root).as_posix()
        if rel in keep:
            continue
        if rel in _STAGED_NAMES:
            raise NexusError("E1007", f"The image folder contains {rel!r}, which is reserved for the package.")
        if "/" not in rel and rel in kept_names:
            raise NexusError("E1007", f"Ambiguous layout: {rel!r} cannot be excluded because a packaged image in "
                                      "a sub-folder has the same name.")
        patterns.append(glob.escape(rel))
    return patterns


def export_package(snap: SystemSnapshot, output_dir: Path, plan: MigrationPlan | None = None,
                   diff: SnapshotDiff | None = None, include_images: bool = True, ctx: Any = None,
                   overwrite: bool = False) -> BundleResult:
    pkg, keep, root = _prepare_snapshot(snap, include_images)
    d = pkg.device
    info = ProjectInfo(
        project_name=f"clone_{pkg.label or pkg.snapshot_id[:8]}", manufacturer=d.manufacturer, device_model=d.model,
        firmware_version=d.build_fingerprint, android_version=d.android_version, build_number=d.build_fingerprint,
        description="System Clone migration package: snapshot manifest, optional migration plan / comparison and "
                    "images. Verify checksums.sha256 first. Not flashable by itself.")

    def progress(pr: PackProgress) -> None:
        if ctx is not None:
            ctx.progress(pr.percent, pr.current_file)

    with tempfile.TemporaryDirectory(prefix="nexus-clone-") as tmp:
        stage = Path(tmp)
        write_manifest(CloneManifest(snapshot=pkg), stage)
        if plan is not None:
            (stage / PLAN_FILE).write_text(json.dumps(plan.to_dict(), indent=2), encoding="utf-8")
        if diff is not None:
            (stage / DIFF_FILE).write_text(json.dumps(diff.to_dict(), indent=2), encoding="utf-8")
        sources = [stage]
        patterns: list[str] = []
        if keep and root is not None:
            sources.append(root)
            patterns = _exclude_patterns(root, keep)
        spec = BundleSpec(info=info, sources=sources, output_dir=Path(output_dir), fmt="nfb", compression_level=1,
                          exclude_patterns=patterns, overwrite=overwrite)
        return build_bundle(spec, on_progress=progress, cancel=ctx.cancel_event if ctx is not None else None)
