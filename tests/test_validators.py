from __future__ import annotations

import pytest

from utils import validators as v
from utils.file_utils import human_duration, human_size


def test_partition_names():
    assert v.partition_name(" boot ") == "boot" and v.partition_name("vbmeta_system") == "vbmeta_system"
    for bad in ("", "a b", "boot;rm", "x" * 40, "../etc"):
        with pytest.raises(ValueError):
            v.partition_name(bad)


def test_package_names():
    assert v.package_name("com.example.app") == "com.example.app"
    for bad in ("app", "com.1x", "com.a b", "; rm -rf /"):
        with pytest.raises(ValueError):
            v.package_name(bad)


def test_serial_and_var_validation():
    assert v.device_serial("ABC-123:1") == "ABC-123:1"
    with pytest.raises(ValueError):
        v.device_serial("a b; c")
    with pytest.raises(ValueError):
        v.fastboot_var("bad var")


def test_file_and_dir_validation(tmp_path):
    f = tmp_path / "a.apk"
    f.write_bytes(b"1")
    assert v.existing_file(str(f), (".apk",)) == f
    with pytest.raises(ValueError):
        v.existing_file(str(f), (".img",))
    with pytest.raises(ValueError):
        v.existing_file(str(tmp_path / "no"))
    with pytest.raises(ValueError):
        v.existing_dir(str(f))
    assert v.existing_dir(str(tmp_path)) == tmp_path


def test_non_empty():
    assert v.non_empty("  x ", "Name") == "x"
    with pytest.raises(ValueError):
        v.non_empty("  ", "Name")
    with pytest.raises(ValueError):
        v.non_empty("x" * 200, "Name")


def test_human_formatting():
    assert human_size(512) == "512 B" and human_size(1536) == "1.50 KB" and human_size(5 * 1024 ** 3) == "5.00 GB"
    assert human_duration(65) == "01m 05s" and human_duration(3725) == "1h 02m 05s" and human_duration(None) == "--"
