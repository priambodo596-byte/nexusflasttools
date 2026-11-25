"""Archive safety (lowest layer: no project imports).

Pure checks and helpers used by the firmware analyzer, the bundle validator/creator and any future
extraction. Nothing here executes archive content; ``safe_extract`` is the only way the application
should ever write archive members to disk.

Checks: absolute / drive / parent-directory paths, backslashes, NUL and control characters, alternate
data streams (``:``), over-long or too-deep names, symlinks and other special members, exact and
case-insensitive duplicate names, entry count, per-entry and total size, and per-entry compression ratio.
"""
from __future__ import annotations

import os
import shutil
import stat
import tempfile
import threading
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

CHUNK = 1024 * 1024


class ArchiveSecurityError(ValueError):
    """The archive violates a safety rule. ``issues`` lists every problem found (may be truncated)."""

    def __init__(self, issues: list[str]) -> None:
        self.issues = issues
        super().__init__("; ".join(issues[:5]) + (f" (+{len(issues) - 5} more)" if len(issues) > 5 else ""))


class ArchiveCancelled(Exception):
    """Cooperative cancellation during extraction."""


@dataclass(frozen=True)
class ArchiveLimits:
    """Defaults are sized for firmware (multi-GB images) yet stop runaway archives.

    DEFLATE cannot exceed roughly 1032:1, so the ratio check mainly guards other methods (bzip2/lzma);
    for DEFLATE the size limits are the effective protection against bombs.
    """

    max_entries: int = 20_000
    max_entry_size: int = 32 * 1024 ** 3
    max_total_size: int = 64 * 1024 ** 3
    max_ratio: float = 1500.0
    ratio_min_size: int = 1024 * 1024      # ratio is only judged for entries at least this large
    max_name_length: int = 512
    max_depth: int = 32


DEFAULT_LIMITS = ArchiveLimits()


def check_entry_name(name: str, limits: ArchiveLimits = DEFAULT_LIMITS) -> str | None:
    """Return a description of why ``name`` is unsafe, or None when it is acceptable."""
    if not name:
        return "empty entry name"
    if len(name) > limits.max_name_length:
        return f"entry name longer than {limits.max_name_length} characters"
    if "\x00" in name or any(ord(c) < 32 for c in name):
        return f"control character in entry name {name[:60]!r}"
    if "\\" in name:
        return f"backslash in entry name {name[:60]!r}"
    if name.startswith("/") or (len(name) > 1 and name[1] == ":"):
        return f"absolute path in entry {name[:60]!r}"
    parts = PurePosixPath(name).parts
    if ".." in parts:
        return f"parent directory traversal in entry {name[:60]!r}"
    if any(":" in p for p in parts):
        return f"':' in entry {name[:60]!r} (drive or alternate data stream)"
    if len(parts) > limits.max_depth:
        return f"entry nested deeper than {limits.max_depth} levels"
    return None


def is_symlink_member(info: zipfile.ZipInfo) -> bool:
    """True for symlinks and other non-regular Unix members recorded in the ZIP attributes."""
    if info.create_system != 3:          # only Unix-created archives carry a meaningful mode
        return False
    mode = info.external_attr >> 16
    if not mode:
        return False
    fmt = stat.S_IFMT(mode)
    return fmt not in (0, stat.S_IFREG, stat.S_IFDIR)


def audit_infolist(infos: list[zipfile.ZipInfo], limits: ArchiveLimits = DEFAULT_LIMITS,
                   max_issues: int = 50) -> list[str]:
    """Audit member metadata without reading any content. Returns a (possibly empty) list of issues."""
    issues: list[str] = []

    def add(msg: str) -> None:
        if len(issues) < max_issues:
            issues.append(msg)

    if len(infos) > limits.max_entries:
        add(f"archive has {len(infos)} entries (limit {limits.max_entries})")
        return issues
    seen: dict[str, str] = {}
    total = 0
    for info in infos:
        name = info.filename
        problem = check_entry_name(name, limits)
        if problem:
            add(f"Unsafe path in archive: {problem}")
        if is_symlink_member(info):
            add(f"symlink or special file in archive: {name[:60]!r}")
        key = name.rstrip("/").casefold()
        if key in seen:
            same = "duplicate" if seen[key] == name else "case-insensitive duplicate"
            add(f"{same} entry: {name[:60]!r}")
        else:
            seen[key] = name
        if info.is_dir():
            continue
        if info.flag_bits & 0x1:
            add(f"encrypted entry not supported: {name[:60]!r}")
        if info.file_size > limits.max_entry_size:
            add(f"entry {name[:60]!r} declares {info.file_size} bytes (limit {limits.max_entry_size})")
        if info.file_size >= limits.ratio_min_size:
            ratio = info.file_size / max(info.compress_size, 1)
            if ratio > limits.max_ratio:
                add(f"entry {name[:60]!r} has suspicious compression ratio {ratio:.0f}:1")
        total += info.file_size
    if total > limits.max_total_size:
        add(f"archive declares {total} bytes uncompressed (limit {limits.max_total_size})")
    return issues


def audit_zip(zf: zipfile.ZipFile, limits: ArchiveLimits = DEFAULT_LIMITS) -> list[str]:
    return audit_infolist(zf.infolist(), limits)


def open_zip_checked(path: Path, limits: ArchiveLimits = DEFAULT_LIMITS) -> zipfile.ZipFile:
    """Open a ZIP and refuse it when its metadata breaks any safety rule. Caller closes it."""
    try:
        zf = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise ArchiveSecurityError([f"cannot open archive: {exc}"]) from exc
    issues = audit_zip(zf, limits)
    if issues:
        zf.close()
        raise ArchiveSecurityError(issues)
    return zf


def read_member_limited(zf: zipfile.ZipFile, name: str, limit: int) -> bytes:
    """Read at most ``limit`` bytes of a member (never trusts the declared size)."""
    with zf.open(name) as fh:
        return fh.read(limit)


def _inside(root: Path, target: Path) -> bool:
    try:
        target.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def safe_extract(zf: zipfile.ZipFile, dest: Path, limits: ArchiveLimits = DEFAULT_LIMITS,
                 cancel: threading.Event | None = None) -> Path:
    """Extract into a private temp directory, then atomically rename it to ``dest``.

    ``dest`` must not exist. On any failure or cancellation the temp directory is removed and ``dest``
    is never created, so a partial extraction cannot be mistaken for a complete one.
    """
    dest = Path(dest)
    if dest.exists():
        raise ArchiveSecurityError([f"destination already exists: {dest}"])
    issues = audit_zip(zf, limits)
    if issues:
        raise ArchiveSecurityError(issues)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_root = Path(tempfile.mkdtemp(dir=dest.parent, prefix=".extract-"))
    try:
        written_total = 0
        for info in zf.infolist():
            if cancel is not None and cancel.is_set():
                raise ArchiveCancelled()
            target = tmp_root / PurePosixPath(info.filename)
            if not _inside(tmp_root, target):
                raise ArchiveSecurityError([f"entry escapes destination: {info.filename[:60]!r}"])
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            written = 0
            with zf.open(info) as src, target.open("xb") as out:
                while chunk := src.read(CHUNK):
                    if cancel is not None and cancel.is_set():
                        raise ArchiveCancelled()
                    written += len(chunk)
                    written_total += len(chunk)
                    if written > limits.max_entry_size or written_total > limits.max_total_size:
                        raise ArchiveSecurityError([f"extraction exceeded size limits at {info.filename[:60]!r}"])
                    out.write(chunk)
        os.replace(tmp_root, dest)
    except BaseException:
        shutil.rmtree(tmp_root, ignore_errors=True)
        raise
    return dest


def new_temp_path(directory: Path, prefix: str, suffix: str) -> Path:
    """Create an empty, unpredictably named file next to the final output and return its path."""
    directory.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=directory, prefix=prefix, suffix=suffix)
    os.close(fd)
    return Path(name)


def fsync_path(path: Path) -> None:
    """Flush a finished file to disk before it is renamed into place (best effort)."""
    try:
        with path.open("rb+") as fh:
            fh.flush()
            os.fsync(fh.fileno())
    except OSError:
        pass
