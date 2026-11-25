"""ZIP / .nfb bundle creation with byte-accurate progress. FTF is deliberately not implemented."""
from __future__ import annotations

import fnmatch
import hashlib
import json
import logging
import threading
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from core.errors import NexusError
from core.packaging.archive_validator import ValidationReport, validate_bundle
from core.packaging.manifest_generator import (
    BUNDLE_FORMAT, Manifest, ManifestEntry, ProjectInfo, build_metadata, checksums_text, manifest_json, readme_text)
from utils.archive_safety import DEFAULT_LIMITS, check_entry_name, fsync_path, new_temp_path
from utils.file_utils import iter_files

log = logging.getLogger(__name__)
CHUNK = 1024 * 1024
FORMATS = ("zip", "nfb")      # "ftf" is not supported: see README / error message


@dataclass
class BundleSpec:
    info: ProjectInfo
    sources: list[Path]                   # files and/or folders
    output_dir: Path
    fmt: str = "nfb"
    compression_level: int = 6            # 0 (store) .. 9
    exclude_patterns: list[str] = field(default_factory=list)
    include_manifest: bool = True
    overwrite: bool = False


@dataclass
class PackItem:
    source: Path
    arcname: str
    size: int


@dataclass
class PackProgress:
    total_files: int = 0
    processed_files: int = 0
    total_bytes: int = 0
    processed_bytes: int = 0
    compressed_bytes: int = 0
    current_file: str = ""
    elapsed: float = 0.0
    eta: float | None = None

    @property
    def percent(self) -> float:
        return 100.0 * self.processed_bytes / self.total_bytes if self.total_bytes else 100.0

    @property
    def ratio(self) -> float:
        return self.compressed_bytes / self.processed_bytes if self.processed_bytes else 0.0


@dataclass
class BundleResult:
    path: Path
    progress: PackProgress
    validation: ValidationReport


def plan_items(spec: BundleSpec) -> list[PackItem]:
    """Resolve sources into archive items (packaging preview). Raises on invalid input."""
    if spec.fmt == "ftf":
        raise NexusError("E1007", "FTF containers are not implemented; use ZIP or .nfb")
    if spec.fmt not in FORMATS:
        raise ValueError(f"Unknown format {spec.fmt!r}")
    if not 0 <= spec.compression_level <= 9:
        raise ValueError("Compression level must be 0-9.")
    items: dict[str, PackItem] = {}
    for src in spec.sources:
        if not src.exists():
            raise NexusError("E1003", f"source not found: {src}")
        if src.is_symlink():
            raise NexusError("E1007", f"symlinks are not packaged: {src}")
        if src.is_dir():
            root = src.resolve()
            found = []
            for p in iter_files(src):
                try:
                    p.resolve().relative_to(root)           # a file reached through a link must not leave the folder
                except ValueError:
                    raise NexusError("E1007", f"{p} resolves outside the selected folder") from None
                found.append((p, p.relative_to(src).as_posix()))
            prefix = ""
        elif src.is_file():
            found, prefix = [(src, src.name)], ""
        else:
            raise NexusError("E1003", f"unsupported source: {src}")
        for p, rel in found:
            if any(fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(p.name, pat) for pat in spec.exclude_patterns):
                continue
            arc = f"firmware/{prefix}{rel}"
            problem = check_entry_name(arc)
            if problem:
                raise NexusError("E1007", f"cannot package {p.name!r}: {problem}")
            if arc in items and items[arc].source != p:
                raise NexusError("E1007", f"two different sources map to '{arc}'")
            items[arc] = PackItem(p, arc, p.stat().st_size)
    if not items:
        raise NexusError("E1003", "no files to package (empty selection or everything excluded)")
    if len(items) > DEFAULT_LIMITS.max_entries:
        raise NexusError("E1007", f"too many files ({len(items)}; limit {DEFAULT_LIMITS.max_entries})")
    if sum(i.size for i in items.values()) > DEFAULT_LIMITS.max_total_size:
        raise NexusError("E1007", "selection is larger than the supported archive size limit")
    return [items[k] for k in sorted(items)]


def build_bundle(spec: BundleSpec, on_progress: Callable[[PackProgress], None] | None = None,
                 cancel: threading.Event | None = None) -> BundleResult:
    items = plan_items(spec)
    spec.output_dir.mkdir(parents=True, exist_ok=True)
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in spec.info.project_name) or "firmware"
    out = spec.output_dir / f"{safe}.{spec.fmt}"
    if out.exists() and not spec.overwrite:
        raise NexusError("E1007", f"{out} already exists (overwrite not enabled)")
    tmp = new_temp_path(spec.output_dir, f".{safe}.", ".part")     # unpredictable name, same volume as the output

    prog = PackProgress(total_files=len(items), total_bytes=sum(i.size for i in items))
    start = time.monotonic()
    manifest = Manifest()
    method = zipfile.ZIP_STORED if spec.compression_level == 0 else zipfile.ZIP_DEFLATED

    def tick() -> None:
        prog.elapsed = time.monotonic() - start
        if prog.processed_bytes:
            prog.eta = prog.elapsed * (prog.total_bytes - prog.processed_bytes) / prog.processed_bytes
        if on_progress:
            on_progress(prog)

    try:
        with zipfile.ZipFile(tmp, "w", compression=method, compresslevel=spec.compression_level) as zf:
            for item in items:
                prog.current_file = item.arcname
                zi = zipfile.ZipInfo.from_file(item.source, item.arcname)
                zi.compress_type, zi._compresslevel = method, spec.compression_level  # noqa: SLF001
                sha, size = hashlib.sha256(), 0
                try:
                    with item.source.open("rb") as src, zf.open(zi, "w", force_zip64=True) as dst:
                        while chunk := src.read(CHUNK):
                            if cancel is not None and cancel.is_set():
                                raise NexusError("E1006")
                            sha.update(chunk)
                            dst.write(chunk)
                            size += len(chunk)
                            prog.processed_bytes += len(chunk)
                            tick()
                except OSError as exc:
                    raise NexusError("E1003", f"cannot read {item.source}: {exc}") from exc
                prog.processed_files += 1
                manifest.entries.append(ManifestEntry(item.arcname, size, sha.hexdigest()))
            prog.compressed_bytes = sum(i.compress_size for i in zf.infolist())
            meta = build_metadata(spec.info, spec.fmt)
            zf.writestr("metadata.json", json.dumps(meta, indent=2))
            zf.writestr("manifest.json", manifest_json(manifest))
            zf.writestr("checksums.sha256", checksums_text(manifest))
            zf.writestr("README.md", readme_text(spec.info, spec.fmt, len(items)))
        tick()
        # first validation pass, then append the report (written to the final file after replace)
        first = validate_bundle(tmp)
        if not first.ok:
            raise NexusError("E1007", "; ".join(first.issues))
        with zipfile.ZipFile(tmp, "a", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("reports/validation.json", json.dumps(
                {"format": BUNDLE_FORMAT, "ok": first.ok, "checked_files": first.checked_files}, indent=2))
        fsync_path(tmp)
        if out.exists() and not spec.overwrite:      # re-checked right before publishing the file (race with another writer)
            raise NexusError("E1007", f"{out} already exists (overwrite not enabled)")
        tmp.replace(out)
    except BaseException:
        tmp.unlink(missing_ok=True)       # only our own partial output is removed
        raise
    final = validate_bundle(out)
    log.info("Bundle created: %s (%d files)", out, len(items), extra={"tag": "PACKAGING"})
    return BundleResult(out, prog, final)
