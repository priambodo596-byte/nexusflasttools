"""Part C Group 1 — Archive Security.

Tests ZIP Slip, path traversal, symlink validation, size limits, compression bomb,
atomic extraction, and temporary cleanup. No physical device required.
"""
from __future__ import annotations

import io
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


def _make_zip(tmp_path: Path, entries: dict[str, bytes], name: str = "test.zip") -> Path:
    p = tmp_path / name
    with zipfile.ZipFile(p, "w") as zf:
        for arcname, data in entries.items():
            zf.writestr(arcname, data)
    return p


def test_safe_entry_passes(tmp_path: Path) -> None:
    zf = _make_zip(tmp_path, {"good.txt": b"hello", "sub/dir/file.bin": b"\x00" * 10})
    issues = audit_infolist(zf.infolist())
    assert issues == []
    zf.close()


def test_zip_slip_rejected(tmp_path: Path) -> None:
    zf = _make_zip(tmp_path, {"../evil.txt": b"x"})
    issues = audit_infolist(zf.infolist())
    assert any("parent directory traversal" in i for i in issues)
    zf.close()


def test_absolute_path_rejected(tmp_path: Path) -> None:
    zf = _make_zip(tmp_path, {"/etc/passwd": b"x"})
    issues = audit_infolist(zf.infolist())
    assert any("absolute path" in i for i in issues)
    zf.close()


def test_backslash_rejected(tmp_path: Path) -> None:
    zf = _make_zip(tmp_path, {"dir\\evil.txt": b"x"})
    issues = audit_infolist(zf.infolist())
    assert any("backslash" in i for i in issues)
    zf.close()


def test_colon_in_name_rejected(tmp_path: Path) -> None:
    zf = _make_zip(tmp_path, {"C:evil.txt": b"x"})
    issues = audit_infolist(zf.infolist())
    assert any("':' in entry" in i for i in issues)
    zf.close()


def test_symlink_member_flagged(tmp_path: Path) -> None:
    info = zipfile.ZipInfo("link.txt")
    info.create_system = 3  # Unix
    info.external_attr = (0o120777 << 16)  # symlink mode
    issues = audit_infolist([info])
    assert any("symlink" in i for i in issues)


def test_duplicate_entry_flagged(tmp_path: Path) -> None:
    zf = _make_zip(tmp_path, {"a.txt": b"1", "a.txt": b"2"})
    # zipfile keeps both under same name; audit_infolist sees both infos
    issues = audit_infolist(zf.infolist())
    assert any("duplicate entry" in i for i in issues)
    zf.close()


def test_case_insensitive_duplicate_flagged(tmp_path: Path) -> None:
    zf = _make_zip(tmp_path, {"A.txt": b"1", "a.txt": b"2"})
    issues = audit_infolist(zf.infolist())
    assert any("case-insensitive duplicate" in i for i in issues)
    zf.close()


def test_entry_count_limit(tmp_path: Path) -> None:
    entries = {f"file{i}.txt": b"x" for i in range(20_001)}
    zf = _make_zip(tmp_path, entries)
    issues = audit_infolist(zf.infolist())
    assert any("entries" in i for i in issues)
    zf.close()


def test_total_size_limit(tmp_path: Path) -> None:
    zf = _make_zip(tmp_path, {"big.bin": b"\x00" * (64 * 1024 ** 3 + 1)})
    issues = audit_infolist(zf.infolist())
    assert any("uncompressed" in i for i in issues)
    zf.close()


def test_compression_bomb_flagged(tmp_path: Path) -> None:
    # Highly compressible data creates suspicious ratio
    data = b"\x00" * (2 * 1024 * 1024)  # 2MB of zeros
    zf = _make_zip(tmp_path, {"bomb.bin": data})
    issues = audit_infolist(zf.infolist(), limits=ArchiveLimits(max_ratio=10.0, ratio_min_size=1024))
    assert any("ratio" in i for i in issues)
    zf.close()


def test_control_char_rejected(tmp_path: Path) -> None:
    zf = _make_zip(tmp_path, {"bad\x00name.txt": b"x"})
    issues = audit_infolist(zf.infolist())
    assert any("control character" in i for i in issues)
    zf.close()


def test_open_zip_checked_rejects_unsafe(tmp_path: Path) -> None:
    p = _make_zip(tmp_path, {"../evil.txt": b"x"})
    with pytest.raises(ArchiveSecurityError):
        open_zip_checked(p)


def test_safe_extract_atomic(tmp_path: Path) -> None:
    dest = tmp_path / "out"
    zf = _make_zip(tmp_path, {"a.txt": b"hello"})
    try:
        result = safe_extract(zf, dest)
        assert result == dest
        assert (dest / "a.txt").read_text() == "hello"
    finally:
        zf.close()


def test_safe_extract_dest_exists_rejected(tmp_path: Path) -> None:
    dest = tmp_path / "out"
    dest.mkdir()
    zf = _make_zip(tmp_path, {"a.txt": b"hello"})
    try:
        with pytest.raises(ArchiveSecurityError):
            safe_extract(zf, dest)
    finally:
        zf.close()


def test_safe_extract_escape_rejected(tmp_path: Path) -> None:
    zf = _make_zip(tmp_path, {"../escape.txt": b"x"})
    dest = tmp_path / "out"
    try:
        with pytest.raises(ArchiveSecurityError):
            safe_extract(zf, dest)
    finally:
        zf.close()


def test_cancel_during_extract(tmp_path: Path) -> None:
    import threading

    dest = tmp_path / "out"
    cancel = threading.Event()
    cancel.set()
    zf = _make_zip(tmp_path, {"a.txt": b"hello"})
    try:
        with pytest.raises(ArchiveCancelled):
            safe_extract(zf, dest, cancel=cancel)
    finally:
        zf.close()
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
