from __future__ import annotations

import json
import threading
import zipfile
from pathlib import Path

import pytest

from core.errors import NexusError
from core.packaging.archive_validator import validate_bundle
from core.packaging.bundle_creator import BundleSpec, build_bundle, plan_items
from core.packaging.manifest_generator import ProjectInfo

INFO = ProjectInfo("Test FW", "Acme", "A1", "1.0", "ID", "13", "B1", "desc", "me")


def spec(tmp_path: Path, sources, **kw) -> BundleSpec:
    return BundleSpec(INFO, [Path(s) for s in sources], tmp_path / "out", kw.pop("fmt", "nfb"), **kw)


def test_zip_and_nfb_creation_and_validation(firmware_dir, tmp_path):
    for fmt in ("nfb", "zip"):
        res = build_bundle(spec(tmp_path, [firmware_dir], fmt=fmt))
        assert res.path.suffix == f".{fmt}" and res.validation.ok
        with zipfile.ZipFile(res.path) as zf:
            names = set(zf.namelist())
        assert {"metadata.json", "manifest.json", "checksums.sha256", "README.md", "reports/validation.json",
                "firmware/boot.img"} <= names
        (res.path).unlink()


def test_progress_is_byte_based(tmp_path):
    big = tmp_path / "big.bin"
    big.write_bytes(b"\x00" * (5 * 1024 * 1024 + 123))
    seen = []
    res = build_bundle(spec(tmp_path, [big]), lambda p: seen.append((p.processed_bytes, p.total_bytes)))
    assert len(seen) >= 6
    assert [s[0] for s in seen] == sorted(s[0] for s in seen)
    assert seen[-1][0] == seen[-1][1] == big.stat().st_size
    assert res.progress.compressed_bytes < res.progress.processed_bytes   # zeros compress


def test_empty_directory_and_missing_source(tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(NexusError) as e:
        build_bundle(spec(tmp_path, [tmp_path / "empty"]))
    assert e.value.code == "E1003"
    with pytest.raises(NexusError):
        build_bundle(spec(tmp_path, [tmp_path / "nope.img"]))


def test_exclude_patterns(firmware_dir, tmp_path):
    items = plan_items(spec(tmp_path, [firmware_dir], exclude_patterns=["*.txt", "nvram.img"]))
    names = {i.arcname for i in items}
    assert "firmware/boot.img" in names and "firmware/nvram.img" not in names
    assert not any(n.endswith(".txt") for n in names)


def test_invalid_options(firmware_dir, tmp_path):
    with pytest.raises(NexusError):
        plan_items(spec(tmp_path, [firmware_dir], fmt="ftf"))
    with pytest.raises(ValueError):
        plan_items(spec(tmp_path, [firmware_dir], compression_level=12))
    with pytest.raises(ValueError):
        plan_items(spec(tmp_path, [firmware_dir], fmt="rar"))


def test_existing_output_not_overwritten_by_default(firmware_dir, tmp_path):
    build_bundle(spec(tmp_path, [firmware_dir]))
    with pytest.raises(NexusError):
        build_bundle(spec(tmp_path, [firmware_dir]))
    assert build_bundle(spec(tmp_path, [firmware_dir], overwrite=True)).validation.ok


def test_tampered_bundle_fails_validation(firmware_dir, tmp_path):
    res = build_bundle(spec(tmp_path, [firmware_dir]))
    bad = tmp_path / "bad.nfb"
    with zipfile.ZipFile(res.path) as src, zipfile.ZipFile(bad, "w") as dst:
        for info in src.infolist():
            data = src.read(info.filename)
            if info.filename == "firmware/boot.img":
                data = b"\xff" * len(data)
            dst.writestr(info.filename, data)
    rep = validate_bundle(bad)
    assert not rep.ok and any("SHA256 mismatch" in i for i in rep.issues)


def test_not_a_zip_and_missing_manifest(tmp_path):
    junk = tmp_path / "junk.nfb"
    junk.write_bytes(b"not a zip")
    assert not validate_bundle(junk).ok
    z = tmp_path / "plain.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("a.txt", "x")
    rep = validate_bundle(z)
    assert not rep.ok and any("Missing required" in i for i in rep.issues)


def test_zip_slip_entry_flagged(tmp_path):
    z = tmp_path / "evil.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("../evil.txt", "x")
    assert any("Unsafe path" in i for i in validate_bundle(z).issues)


def test_cancel_leaves_no_partial_output(firmware_dir, tmp_path):
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(NexusError) as e:
        build_bundle(spec(tmp_path, [firmware_dir]), cancel=cancel)
    assert e.value.code == "E1006"
    assert not list((tmp_path / "out").glob("*"))


def test_metadata_marks_not_flashable(firmware_dir, tmp_path):
    res = build_bundle(spec(tmp_path, [firmware_dir]))
    with zipfile.ZipFile(res.path) as zf:
        meta = json.loads(zf.read("metadata.json"))
    assert meta["format"] == "nexus-firmware-bundle" and "NOT a recovery-flashable" in meta["flashable_note"]
    assert meta["device_model"] == "A1"
