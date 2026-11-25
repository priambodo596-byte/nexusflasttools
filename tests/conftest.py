"""Shared fixtures. No physical device is ever required."""
from __future__ import annotations

from pathlib import Path

import pytest

SCATTER = """\
############################################################################################################
#  General Setting
############################################################################################################
- general: MTK_PLATFORM_CFG
  info:
    - config_version: V1.1.2
      platform: MT6765
      project: k62v1_64_bsp
      storage: EMMC
      boot_channel: MSDC_0
      block_size: 0x20000
############################################################################################################
#  Layout Setting
############################################################################################################
- partition_index: SYS0
  partition_name: preloader
  file_name: preloader.bin
  is_download: true
  linear_start_addr: 0x0
  physical_start_addr: 0x0
  partition_size: 0x40000
  region: EMMC_BOOT1
- partition_index: SYS1
  partition_name: nvram
  file_name: nvram.img
  is_download: true
  linear_start_addr: 0x100000
  physical_start_addr: 0x100000
  partition_size: 0x500000
  region: EMMC_USER
- partition_index: SYS2
  partition_name: boot
  file_name: boot.img
  is_download: true
  linear_start_addr: 0x600000
  physical_start_addr: 0x600000
  partition_size: 0x100000
  region: EMMC_USER
- partition_index: SYS3
  partition_name: system
  file_name: system.img
  is_download: true
  linear_start_addr: 0x700000
  physical_start_addr: 0x700000
  partition_size: 0x400000
  region: EMMC_USER
"""


@pytest.fixture
def scatter_text() -> str:
    return SCATTER


@pytest.fixture
def firmware_dir(tmp_path: Path) -> Path:
    d = tmp_path / "fw"
    d.mkdir()
    (d / "MT6765_Android_scatter.txt").write_text(SCATTER)
    (d / "preloader.bin").write_bytes(b"\x00" * 2048)
    (d / "nvram.img").write_bytes(b"\x01" * 1024)
    (d / "boot.img").write_bytes(b"\x02" * 4096)
    (d / "system.img").write_bytes(b"\x03" * 8192)
    return d
