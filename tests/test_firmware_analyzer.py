from __future__ import annotations

import struct
import zipfile
from pathlib import Path

import pytest

from core.errors import NexusError
from core.firmware.analyzer import analyze
from core.firmware.comparator import compare
from core.firmware.compatibility import Compat, Facts, check
from core.firmware.integrity import check_archive, scan_folder
from core.firmware.metadata import detect_image


def boot_header(a=13, b=0, c=0, year=2023, month=5, header_version=0) -> bytes:
    os_version = (a << 25) | (b << 18) | (c << 11) | ((year - 2000) << 4) | month
    return b"ANDROID!" + b"\x00" * 32 + struct.pack("<II", header_version, os_version) + b"\x00" * 4096


def test_detect_image_types():
    assert detect_image(boot_header()).kind == "Android boot image"
    assert detect_image(b"\x3a\xff\x26\xed" + b"\0" * 64).compression == "Sparse"
    assert detect_image(b"AVB0" + b"\0" * 64).kind == "AVB vbmeta image"
    assert detect_image(b"\xd7\xb7\xab\x1e").kind == "DTBO image"
    assert detect_image(b"random bytes here").kind == "Unknown"
    ext4 = b"\0" * 1080 + b"\x53\xef" + b"\0" * 100
    assert detect_image(ext4).kind == "ext4 filesystem"


def test_boot_header_metadata():
    info = detect_image(boot_header(13, 0, 0, 2023, 5))
    assert info.detail["Android version"] == "13.0.0" and info.detail["Security patch"] == "2023-05"


def test_analyze_folder(firmware_dir):
    (firmware_dir / "boot.img").write_bytes(boot_header())
    (firmware_dir / "build.prop").write_text("ro.product.model=Phone X\nro.board.platform=mt6765\n")
    rep = analyze(firmware_dir, compute_hashes=True)
    assert rep.firmware_type == "MediaTek scatter firmware" and rep.chipset == "MT6765"
    assert rep.device_model == "Phone X" and rep.storage == "EMMC"
    assert rep.key_images["boot"].endswith("boot.img") and rep.key_images["vendor"] == "Not found"
    assert rep.android_version.startswith("13.0.0")
    assert all(f.sha256 for f in rep.files)
    assert "preloader" in rep.partitions


def test_unknown_stays_unknown(tmp_path):
    d = tmp_path / "x"
    d.mkdir()
    (d / "mystery.bin").write_bytes(b"hello")
    rep = analyze(d)
    assert rep.firmware_type == "Unknown" and rep.device_model == "Unknown" and rep.android_version == "Unknown"
    assert rep.gpt == "Not found"


def test_analyze_archive(firmware_dir, tmp_path):
    z = tmp_path / "fw.zip"
    with zipfile.ZipFile(z, "w") as zf:
        for p in firmware_dir.iterdir():
            zf.write(p, p.name)
    rep = analyze(z)
    assert rep.source_type == "archive" and rep.chipset == "MT6765" and len(rep.files) == 5


def test_analyze_invalid_inputs(tmp_path):
    with pytest.raises(NexusError):
        analyze(tmp_path / "missing")
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(NexusError):
        analyze(empty)


def test_integrity_scan_and_duplicates(firmware_dir):
    (firmware_dir / "copy.img").write_bytes((firmware_dir / "boot.img").read_bytes())
    rep = scan_folder(firmware_dir)
    assert rep.ok and len(rep.files) == 6
    assert any({"boot.img", "copy.img"} <= set(g) for g in rep.duplicates)
    assert '"ok": true' in rep.to_json() and "<html" in rep.to_html()


def test_integrity_detects_checksum_mismatch_and_missing(firmware_dir):
    good = scan_folder(firmware_dir)
    sums = {f.path: f.sha256 for f in good.files}
    (firmware_dir / "checksums.sha256").write_text(
        f"{'0' * 64}  boot.img\n{sums['system.img']}  system.img\n{'1' * 64}  ghost.img\n")
    rep = scan_folder(firmware_dir)
    assert not rep.ok and "boot.img" in rep.mismatched and "ghost.img" in rep.missing


def test_check_archive(tmp_path):
    z = tmp_path / "a.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("a", "1")
    assert check_archive(z).archive_ok is True
    bad = tmp_path / "b.zip"
    bad.write_bytes(b"nope")
    assert check_archive(bad).archive_ok is False


# ---- compatibility
def test_compat_never_from_model_alone():
    r = check(Facts(model="Phone X"), Facts(model="Phone X"))
    assert r.status is Compat.POTENTIAL
    assert any("weak" in x.lower() for x in r.reasons)


def test_compat_levels():
    dev = Facts(model="X", product="k62v1", platform="mt6765")
    assert check(dev, Facts(model="X", product="k62v1", platform="MT6765")).status is Compat.COMPATIBLE
    assert check(dev, Facts(platform="mt6580")).status is Compat.INCOMPATIBLE
    assert check(dev, Facts(platform="MT6765")).status is Compat.POTENTIAL
    assert check(Facts(), Facts()).status is Compat.INSUFFICIENT
    assert check(Facts(model="Unknown"), Facts(model="Unknown")).status is Compat.INSUFFICIENT


def test_compat_model_mismatch_blocks_compatible():
    dev = Facts(model="A", product="p", platform="mt6765")
    assert check(dev, Facts(model="B", product="p", platform="mt6765")).status is Compat.POTENTIAL


# ---- comparator
def test_compare_firmware(firmware_dir, tmp_path):
    other = tmp_path / "fw2"
    other.mkdir()
    for p in firmware_dir.iterdir():
        (other / p.name).write_bytes(p.read_bytes())
    (other / "boot.img").write_bytes(b"\x09" * 4096)             # same size, different content
    (other / "system.img").write_bytes(b"\x03" * 100)            # different size
    (other / "extra.img").write_bytes(b"x")
    (other / "nvram.img").unlink()
    d = compare(analyze(firmware_dir, True), analyze(other, True))
    assert d.only_b == ["extra.img"] and d.only_a == ["nvram.img"]
    assert [x[0] for x in d.size_diff] == ["system.img"]
    assert "boot.img" in [x[0] for x in d.hash_diff]
    assert not d.identical


def test_compare_without_hashes_is_unverified(firmware_dir):
    a, b = analyze(firmware_dir), analyze(firmware_dir)
    d = compare(a, b)
    assert d.hash_unverified and d.identical
