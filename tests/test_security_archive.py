"""Part C Group 1 — Archive Security.

Tests ZIP Slip, path traversal, symlink validation, size limits, compression bomb,
atomic extraction, and temporary cleanup. No physical device required.
"""
from __future__ import annotations

import threading
import zipfile
from pathlib import Path

import pytest

from utils.archive_safety import (
    ArchiveCancelled,
    ArchiveLimits,
    ArchiveSecurityError,
    audit_infolist,
    check_entry_name,
    is_symlink_member,
    new_temp_path,
    open_zip_checked,
    safe_extract,
)


def _make_zip_file(tmp_path: Path, entries: dict[str, bytes], name: str = "test.zip") -> zipfile.ZipFile:
    p = tmp_path / name
    zf = zipfile.ZipFile(p, "w")
    for arcname, data in entries.items():
        zf.writestr(arcname, data)
    return zf


def test_safe_entry_passes(tmp_path: Path) -> None:
    zf = _make_zip_file(tmp_path, {"good.txt": b"hello", "sub/dir/file.bin": b"\x00" * 10})
    try:
        issues = audit_infolist(zf.infolist())
        assert issues == []
    finally:
        zf.close()


def test_zip_slip_rejected(tmp_path: Path) -> None:
    zf = _make_zip_file(tmp_path, {"../evil.txt": b"x"})
    try:
        issues = audit_infolist(zf.infolist())
        assert any("parent directory traversal" in i for i in issues)
    finally:
        zf.close()


def test_absolute_path_rejected(tmp_path: Path) -> None:
    zf = _make_zip_file(tmp_path, {"/etc/passwd": b"x"})
    try:
        issues = audit_infolist(zf.infolist())
        assert any("absolute path" in i for i in issues)
    finally:
        zf.close()


def test_backslash_rejected() -> None:
    # zipfile.ZipInfo.__init__ rewrites os.sep to "/" on Windows, so a literal backslash name can only be
    # produced by assigning ``filename`` afterwards (which is also how a hostile archive would present it).
    info = zipfile.ZipInfo("placeholder.txt")
    info.filename = "dir\\evil.txt"
    issues = audit_infolist([info])
    assert any("backslash" in i for i in issues)


def test_colon_in_name_rejected(tmp_path: Path) -> None:
    # Alternate data stream style name: reaches the ':' branch (a leading "C:" hits the absolute-path branch).
    zf = _make_zip_file(tmp_path, {"dir/evil.txt:stream": b"x"})
    try:
        issues = audit_infolist(zf.infolist())
        assert any("':' in entry" in i for i in issues)
    finally:
        zf.close()


def test_drive_letter_rejected(tmp_path: Path) -> None:
    zf = _make_zip_file(tmp_path, {"C:evil.txt": b"x"})
    try:
        issues = audit_infolist(zf.infolist())
        assert any("absolute path" in i for i in issues)
    finally:
        zf.close()


def test_symlink_member_flagged(tmp_path: Path) -> None:
    info = zipfile.ZipInfo("link.txt")
    info.create_system = 3  # Unix
    info.external_attr = (0o120777 << 16)  # symlink mode
    issues = audit_infolist([info])
    assert any("symlink" in i for i in issues)


@pytest.mark.filterwarnings("ignore:Duplicate name:UserWarning")
def test_duplicate_entry_flagged(tmp_path: Path) -> None:
    # Create a zip with duplicate entry names by writing twice under same name
    p = tmp_path / "dup.zip"
    with zipfile.ZipFile(p, "w") as zf:
        zf.writestr("a.txt", b"1")
        zf.writestr("a.txt", b"2")  # duplicate name
    with zipfile.ZipFile(p) as zf:
        issues = audit_infolist(zf.infolist())
        assert any("duplicate entry" in i for i in issues)


def test_case_insensitive_duplicate_flagged(tmp_path: Path) -> None:
    p = tmp_path / "dup.zip"
    with zipfile.ZipFile(p, "w") as zf:
        zf.writestr("A.txt", b"1")
        zf.writestr("a.txt", b"2")  # case-insensitive duplicate
    with zipfile.ZipFile(p) as zf:
        issues = audit_infolist(zf.infolist())
        assert any("case-insensitive duplicate" in i for i in issues)


def test_entry_count_limit(tmp_path: Path) -> None:
    entries = {f"file{i}.txt": b"x" for i in range(20_001)}
    zf = _make_zip_file(tmp_path, entries)
    try:
        issues = audit_infolist(zf.infolist())
        assert any("entries" in i for i in issues)
    finally:
        zf.close()


def test_total_size_limit(tmp_path: Path) -> None:
    # Use custom limits to avoid allocating 64GB
    zf = _make_zip_file(tmp_path, {"big.bin": b"\x00" * (10 * 1024 * 1024)})  # 10MB
    try:
        limits = ArchiveLimits(max_total_size=1024 * 1024)  # 1MB limit
        issues = audit_infolist(zf.infolist(), limits=limits)
        assert any("uncompressed" in i for i in issues)
    finally:
        zf.close()


def test_compression_bomb_flagged(tmp_path: Path) -> None:
    data = b"\x00" * (2 * 1024 * 1024)  # 2MB of zeros
    p = tmp_path / "bomb.zip"
    zf = zipfile.ZipFile(p, "w", compression=zipfile.ZIP_DEFLATED)   # default ZIP_STORED would give ratio 1:1
    zf.writestr("bomb.bin", data)
    try:
        limits = ArchiveLimits(max_ratio=10.0, ratio_min_size=1024)
        issues = audit_infolist(zf.infolist(), limits=limits)
        assert any("ratio" in i for i in issues)
    finally:
        zf.close()


def test_control_char_rejected() -> None:
    # ZipInfo truncates names at the first NUL, so assign the hostile name afterwards.
    info = zipfile.ZipInfo("placeholder.txt")
    info.filename = "bad\x00name.txt"
    issues = audit_infolist([info])
    assert any("control character" in i for i in issues)


def test_open_zip_checked_rejects_unsafe(tmp_path: Path) -> None:
    p = tmp_path / "evil.zip"
    with zipfile.ZipFile(p, "w") as zf:
        zf.writestr("../evil.txt", b"x")
    with pytest.raises(ArchiveSecurityError):
        open_zip_checked(p)


def test_safe_extract_atomic(tmp_path: Path) -> None:
    dest = tmp_path / "out"
    p = tmp_path / "src.zip"
    with zipfile.ZipFile(p, "w") as zf:
        zf.writestr("a.txt", b"hello")
    with zipfile.ZipFile(p) as zf:
        result = safe_extract(zf, dest)
        assert result == dest
        assert (dest / "a.txt").read_text() == "hello"


def test_safe_extract_dest_exists_rejected(tmp_path: Path) -> None:
    dest = tmp_path / "out"
    dest.mkdir()
    p = tmp_path / "src.zip"
    with zipfile.ZipFile(p, "w") as zf:
        zf.writestr("a.txt", b"hello")
    with zipfile.ZipFile(p) as zf:
        with pytest.raises(ArchiveSecurityError):
            safe_extract(zf, dest)


def test_safe_extract_escape_rejected(tmp_path: Path) -> None:
    dest = tmp_path / "out"
    p = tmp_path / "src.zip"
    with zipfile.ZipFile(p, "w") as zf:
        zf.writestr("../escape.txt", b"x")
    with zipfile.ZipFile(p) as zf:
        with pytest.raises(ArchiveSecurityError):
            safe_extract(zf, dest)


def test_cancel_during_extract(tmp_path: Path) -> None:
    dest = tmp_path / "out"
    cancel = threading.Event()
    cancel.set()
    p = tmp_path / "src.zip"
    with zipfile.ZipFile(p, "w") as zf:
        zf.writestr("a.txt", b"hello")
    with zipfile.ZipFile(p) as zf:
        with pytest.raises(ArchiveCancelled):
            safe_extract(zf, dest, cancel=cancel)
    assert not dest.exists()


def test_new_temp_path(tmp_path: Path) -> None:
    p = new_temp_path(tmp_path, "pre-", ".suf")
    assert p.parent == tmp_path
    assert p.name.startswith("pre-")
    assert p.name.endswith(".suf")
    assert p.exists()
    p.unlink()


def test_check_entry_name_absolute() -> None:
    assert check_entry_name("/abs/path") is not None
    assert check_entry_name("C:/abs/path") is not None
    assert check_entry_name("normal.txt") is None
