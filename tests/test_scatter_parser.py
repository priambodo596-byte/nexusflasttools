from __future__ import annotations

from pathlib import Path

import pytest

from core.errors import NexusError
from core.mtk.scatter_parser import parse_scatter_file, parse_scatter_text


def test_valid_scatter(firmware_dir: Path):
    sc = parse_scatter_file(firmware_dir / "MT6765_Android_scatter.txt")
    assert (sc.platform, sc.project, sc.storage) == ("MT6765", "k62v1_64_bsp", "EMMC")
    assert sc.block_size == 0x20000
    assert [p.name for p in sc.partitions] == ["preloader", "nvram", "boot", "system"]
    assert not sc.errors


def test_default_selection_is_conservative(firmware_dir: Path):
    sc = parse_scatter_file(firmware_dir / "MT6765_Android_scatter.txt")
    sel = {p.name for p in sc.partitions if p.selected}
    assert sel == {"boot", "system"}          # nvram (critical) and preloader (high risk) are never auto-selected
    prot = {p.name: p.protection for p in sc.partitions}
    assert prot["nvram"] == "critical" and prot["preloader"] == "high"


def test_missing_image_detected(firmware_dir: Path):
    (firmware_dir / "system.img").unlink()
    sc = parse_scatter_file(firmware_dir / "MT6765_Android_scatter.txt")
    system = next(p for p in sc.partitions if p.name == "system")
    assert system.file_status == "Missing" and not system.selected
    assert any("system.img" in i.message for i in sc.warnings)


def test_invalid_scatter_raises(scatter_text):
    with pytest.raises(NexusError) as e:
        parse_scatter_text("this is not a scatter file")
    assert e.value.code == "E1002"
    with pytest.raises(NexusError):
        parse_scatter_text("")


def test_legacy_format_rejected():
    with pytest.raises(NexusError) as e:
        parse_scatter_text("PRELOADER 0x0\n{\n}\n")
    assert "legacy" in e.value.detail


def test_missing_fields_reported(scatter_text):
    text = scatter_text + "- partition_index: SYS9\n  partition_name: broken\n  file_name: x.img\n"
    sc = parse_scatter_text(text)
    assert any("missing field" in i.message and i.partition == "broken" for i in sc.errors)


def test_invalid_address(scatter_text):
    sc = parse_scatter_text(scatter_text.replace("0x600000", "0xZZ", 1))
    assert any("invalid linear_start_addr" in i.message for i in sc.errors)


def test_duplicate_partition(scatter_text):
    extra = ("- partition_index: SYS9\n  partition_name: boot\n  file_name: boot.img\n  is_download: true\n"
             "  linear_start_addr: 0x2000000\n  physical_start_addr: 0x2000000\n  partition_size: 0x100000\n"
             "  region: EMMC_USER\n")
    sc = parse_scatter_text(scatter_text + extra)
    assert any("duplicate" in i.message for i in sc.errors)


def test_overlap_detected(scatter_text):
    sc = parse_scatter_text(scatter_text.replace("linear_start_addr: 0x700000", "linear_start_addr: 0x650000"))
    assert any("overlaps" in i.message for i in sc.errors)


def test_multiple_partitions_sizes(scatter_text):
    sc = parse_scatter_text(scatter_text)
    assert sc.partitions[3].size == 0x400000 and sc.partitions[3].linear_end == 0xB00000
