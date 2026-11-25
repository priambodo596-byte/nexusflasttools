"""Validate bundles created by this application (and any ZIP with a compatible manifest).

The archive metadata is audited (traversal, duplicates, symlinks, size/ratio limits) *before* any member is
decompressed, so a hostile archive is rejected without being read.
"""
from __future__ import annotations

import hashlib
import json
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from core.packaging.manifest_generator import BUNDLE_FORMAT
from utils.archive_safety import DEFAULT_LIMITS, ArchiveLimits, audit_infolist

REQUIRED = ("metadata.json", "manifest.json", "checksums.sha256")
_MAX_JSON = 16 * 1024 * 1024      # metadata / manifest / checksums are text; anything bigger is rejected


@dataclass
class ValidationReport:
    ok: bool = False
    checked_files: int = 0
    issues: list[str] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)


def _read_small(zf: zipfile.ZipFile, name: str) -> bytes:
    info = zf.getinfo(name)
    if info.file_size > _MAX_JSON:
        raise ValueError(f"{name} is larger than {_MAX_JSON} bytes")
    with zf.open(info) as fh:
        data = fh.read(_MAX_JSON + 1)
    if len(data) > _MAX_JSON:
        raise ValueError(f"{name} is larger than {_MAX_JSON} bytes")
    return data


def validate_bundle(path: Path, limits: ArchiveLimits = DEFAULT_LIMITS) -> ValidationReport:
    rep = ValidationReport()
    if not path.is_file() or not zipfile.is_zipfile(path):
        rep.issues.append("Not a valid ZIP/.nfb container.")
        return rep
    try:
        zf = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        rep.issues.append(f"Cannot open archive: {exc}")
        return rep
    with zf:
        # 1. metadata audit first: nothing is decompressed if the archive is unsafe
        unsafe = audit_infolist(zf.infolist(), limits)
        if unsafe:
            rep.issues.extend(unsafe)
            return rep
        # 2. integrity (CRC of every member)
        try:
            bad = zf.testzip()
        except (zipfile.BadZipFile, OSError, RuntimeError, EOFError, NotImplementedError) as exc:
            rep.issues.append(f"Archive is corrupt or unreadable: {exc}")
            return rep
        if bad:
            rep.issues.append(f"CRC failure in '{bad}'.")
        names = {i.filename for i in zf.infolist()}
        for req in REQUIRED:
            if req not in names:
                rep.issues.append(f"Missing required file {req}.")
        if any("Missing required" in i for i in rep.issues):
            return rep
        try:
            rep.metadata = json.loads(_read_small(zf, "metadata.json"))
            if not isinstance(rep.metadata, dict) or rep.metadata.get("format") != BUNDLE_FORMAT:
                rep.issues.append("metadata.json: unrecognised bundle format.")
            manifest = json.loads(_read_small(zf, "manifest.json"))["files"]
            if not isinstance(manifest, list) or not all(isinstance(e, dict) for e in manifest):
                raise TypeError("'files' must be a list of objects")
        except (ValueError, KeyError, TypeError) as exc:
            rep.issues.append(f"Invalid metadata/manifest: {exc}")
            return rep
        listed: set[str] = set()
        for ent in manifest:
            name = ent.get("path", "")
            if not isinstance(name, str):
                rep.issues.append("Manifest entry with a non-text path.")
                continue
            if name in listed:
                rep.issues.append(f"Manifest lists '{name}' more than once.")
                continue
            listed.add(name)
            if name not in names:
                rep.issues.append(f"Manifest lists '{name}' but it is not in the archive.")
                continue
            declared = zf.getinfo(name).file_size
            h, size = hashlib.sha256(), 0
            with zf.open(name) as fh:
                while chunk := fh.read(1024 * 1024):
                    size += len(chunk)
                    if size > declared or size > limits.max_entry_size:
                        break          # content is larger than its header claims: stop reading
                    h.update(chunk)
            if size != ent.get("size") or size != declared:
                rep.issues.append(f"Size mismatch for '{name}'.")
            elif h.hexdigest() != ent.get("sha256"):
                rep.issues.append(f"SHA256 mismatch for '{name}'.")
            rep.checked_files += 1
        # checksums.sha256 must agree with the manifest
        sums = {}
        try:
            checks = _read_small(zf, "checksums.sha256").decode("utf-8", "replace")
        except ValueError as exc:
            rep.issues.append(f"Invalid checksums.sha256: {exc}")
            checks = ""
        for line in checks.splitlines():
            parts = line.split(None, 1)
            if len(parts) == 2:
                sums[parts[1].strip()] = parts[0]
        by_manifest = {e["path"]: e["sha256"] for e in manifest if "path" in e and "sha256" in e}
        if sums != by_manifest:
            rep.issues.append("checksums.sha256 does not match manifest.json.")
        extras = [n for n in names if n.startswith("firmware/") and n not in listed]
        for n in extras:
            rep.issues.append(f"File '{n}' is not listed in the manifest.")
    rep.ok = not rep.issues
    return rep
