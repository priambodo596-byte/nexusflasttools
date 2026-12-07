"""Snapshot manifest read/write/validate (SC-02). JSON, atomic writes, strict validation of untrusted input.

A manifest may come from an imported package, so every field is treated as untrusted: unknown schema versions
are rejected, partition image paths must stay inside the snapshot folder, and nothing is executed.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath

from config.constants import APP_VERSION
from core.clone.models import MANIFEST_SCHEMA_VERSION, SystemSnapshot
from core.errors import NexusError

MANIFEST_FILENAME = "clone_manifest.json"
MAX_MANIFEST_BYTES = 32 * 1024 * 1024
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass
class CloneManifest:
    snapshot: SystemSnapshot
    schema_version: int = MANIFEST_SCHEMA_VERSION
    app_version: str = APP_VERSION

    def to_dict(self) -> dict[str, object]:
        return {"schema_version": self.schema_version, "app_version": self.app_version,
                "snapshot": self.snapshot.to_dict()}


def _safe_relative(path: str) -> bool:
    """True for an empty path or a plain relative path that cannot leave the snapshot folder."""
    if not path:
        return True
    if "\x00" in path or path.startswith(("/", "\\")):
        return False
    for cls in (PurePosixPath, PureWindowsPath):
        p = cls(path)
        if p.is_absolute() or p.drive or ".." in p.parts:
            return False
    return True


def validate(manifest: CloneManifest) -> list[str]:
    """Return a list of problems (empty when the manifest is consistent)."""
    problems: list[str] = []
    if manifest.schema_version != MANIFEST_SCHEMA_VERSION:
        problems.append(f"unsupported manifest schema {manifest.schema_version} "
                        f"(this build reads {MANIFEST_SCHEMA_VERSION})")
    seen: set[tuple[str, str]] = set()
    for p in manifest.snapshot.partitions:
        if not p.name.strip():
            problems.append("partition with empty name")
            continue
        key = (p.name, p.slot)
        if key in seen:
            problems.append(f"duplicate partition {p.name!r} slot {p.slot!r}")
        seen.add(key)
        if p.sha256 and not _SHA256_RE.match(p.sha256):
            problems.append(f"partition {p.name!r}: sha256 is not 64 hex characters")
        if not _safe_relative(p.image_file):
            problems.append(f"partition {p.name!r}: unsafe image path")
        if p.acquired and not p.image_file:
            problems.append(f"partition {p.name!r}: marked acquired but has no image file")
    return problems


def write_manifest(manifest: CloneManifest, folder: Path) -> Path:
    """Validate, then write ``clone_manifest.json`` atomically (temp file + replace)."""
    problems = validate(manifest)
    if problems:
        raise NexusError("E1004", "Invalid clone manifest: " + "; ".join(problems))
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / MANIFEST_FILENAME
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".manifest-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(manifest.to_dict(), fh, indent=2, ensure_ascii=False)
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return target


def read_manifest(path: Path) -> CloneManifest:
    """Load and validate a manifest file or a snapshot folder containing one."""
    path = Path(path)
    if path.is_dir():
        path = path / MANIFEST_FILENAME
    if not path.is_file():
        raise NexusError("E1004", f"Clone manifest not found: {path.name}")
    if path.stat().st_size > MAX_MANIFEST_BYTES:
        raise NexusError("E1004", "Clone manifest is too large.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("snapshot"), dict):
            raise ValueError("top-level structure is not a manifest")
        version = data.get("schema_version")
        if not isinstance(version, int) or isinstance(version, bool):
            raise ValueError("schema_version missing or not an integer")
        manifest = CloneManifest(snapshot=SystemSnapshot.from_dict(data["snapshot"]), schema_version=version,
                                 app_version=str(data.get("app_version", "")))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise NexusError("E1004", f"Clone manifest unreadable: {exc}") from exc
    problems = validate(manifest)
    if problems:
        raise NexusError("E1004", "Invalid clone manifest: " + "; ".join(problems))
    return manifest
