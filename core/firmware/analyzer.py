"""Firmware analyzer for folders and ZIP/.nfb archives. Reads real metadata only."""
from __future__ import annotations

import json
import logging
import re
import threading
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from core.errors import NexusError
from core.firmware.metadata import ImageInfo, detect_image, parse_key_value_text
from core.mtk.scatter_parser import parse_scatter_text
from utils.archive_safety import ArchiveSecurityError, open_zip_checked
from utils.file_utils import iter_files
from utils.hash_utils import hash_file

log = logging.getLogger(__name__)
UNKNOWN = "Unknown"
KEY_PARTITIONS = ("boot", "vendor", "system", "super", "recovery", "vbmeta", "dtbo")
_TEXT_NAMES = {"build.prop", "android-info.txt", "metadata.json", "manifest.json"}
_MAX_TEXT = 512 * 1024


@dataclass
class FirmwareFile:
    path: str
    size: int
    kind: str = UNKNOWN
    compression: str = "None"
    sha256: str = ""
    detail: dict[str, str] = field(default_factory=dict)


@dataclass
class FirmwareReport:
    source: str
    source_type: str                      # folder | archive
    firmware_type: str = UNKNOWN
    device_model: str = UNKNOWN
    product: str = UNKNOWN
    platform: str = UNKNOWN
    chipset: str = UNKNOWN
    android_version: str = UNKNOWN
    build_number: str = UNKNOWN
    storage: str = UNKNOWN
    gpt: str = "Not found"
    key_images: dict[str, str] = field(default_factory=dict)   # partition -> file or "Not found"
    partitions: list[str] = field(default_factory=list)
    files: list[FirmwareFile] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def total_size(self) -> int:
        return sum(f.size for f in self.files)


class _Source:
    """Uniform read access over a folder or a zip."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.zip: zipfile.ZipFile | None = None
        if path.is_dir():
            self.type = "folder"
        elif path.is_file() and zipfile.is_zipfile(path):
            self.type = "archive"
            try:
                self.zip = open_zip_checked(path)       # traversal, duplicates, symlinks, size/ratio limits
            except ArchiveSecurityError as exc:
                raise NexusError("E1007", str(exc)) from exc
        else:
            raise NexusError("E1003", f"{path} is neither a folder nor a ZIP/.nfb archive")

    def entries(self) -> list[tuple[str, int]]:
        if self.zip:
            return [(i.filename, i.file_size) for i in self.zip.infolist() if not i.is_dir()]
        return [(p.relative_to(self.path).as_posix(), p.stat().st_size) for p in iter_files(self.path)]

    def read(self, name: str, limit: int) -> bytes:
        if self.zip:
            with self.zip.open(name) as fh:
                return fh.read(limit)
        with (self.path / name).open("rb") as fh:
            return fh.read(limit)

    def close(self) -> None:
        if self.zip:
            self.zip.close()


def analyze(path: Path, compute_hashes: bool = False, cancel: threading.Event | None = None,
            on_progress: Callable[[float, str], None] | None = None) -> FirmwareReport:
    src = _Source(path)
    try:
        rep = FirmwareReport(str(path), src.type)
        entries = src.entries()
        if not entries:
            raise NexusError("E1003", "no files found in the firmware source")
        texts: dict[str, str] = {}
        scatter_text = ""
        for i, (name, size) in enumerate(entries):
            if cancel is not None and cancel.is_set():
                raise NexusError("E1006")
            if on_progress:
                on_progress(100.0 * i / len(entries), name)
            base = name.rsplit("/", 1)[-1].lower()
            head = src.read(name, 8192) if size else b""
            info: ImageInfo = detect_image(head)
            ff = FirmwareFile(name, size, info.kind, info.compression, detail=info.detail)
            if src.type == "folder" and compute_hashes:
                ff.sha256 = hash_file(path / name, ("sha256",), cancel=cancel)["sha256"]
            rep.files.append(ff)
            if base in _TEXT_NAMES and size <= _MAX_TEXT:
                texts[base] = src.read(name, _MAX_TEXT).decode("utf-8", "replace")
            if base.endswith(".txt") and "scatter" in base and size <= _MAX_TEXT:
                scatter_text = src.read(name, _MAX_TEXT).decode("utf-8", "replace")
        _fill_identity(rep, texts, scatter_text)
        _fill_partitions(rep)
        if on_progress:
            on_progress(100.0, "done")
        return rep
    finally:
        src.close()


def _fill_identity(rep: FirmwareReport, texts: dict[str, str], scatter_text: str) -> None:
    props = parse_key_value_text(texts.get("build.prop", ""))
    info = parse_key_value_text(texts.get("android-info.txt", ""))
    if props:
        rep.device_model = props.get("ro.product.model", rep.device_model)
        rep.product = props.get("ro.product.device", rep.product)
        rep.platform = props.get("ro.board.platform", rep.platform)
        rep.android_version = props.get("ro.build.version.release", rep.android_version)
        rep.build_number = props.get("ro.build.display.id", rep.build_number)
    if info:
        board = info.get("board") or info.get("require board")
        if board:
            rep.product = board
        rep.notes.append("android-info.txt found")
    meta = texts.get("metadata.json")
    if meta:
        try:
            m = json.loads(meta)
            if m.get("format") == "nexus-firmware-bundle":
                rep.firmware_type = "Nexus Firmware Bundle"
                rep.device_model = m.get("device_model") or rep.device_model
                rep.android_version = m.get("android_version") or rep.android_version
                rep.build_number = m.get("build_number") or rep.build_number
        except ValueError:
            rep.notes.append("metadata.json is not valid JSON")
    if scatter_text:
        try:
            sc = parse_scatter_text(scatter_text)
            rep.firmware_type = "MediaTek scatter firmware"
            rep.chipset = sc.platform or rep.chipset
            rep.platform = sc.platform or rep.platform
            rep.product = sc.project or rep.product
            rep.storage = sc.storage or rep.storage
            rep.partitions = [p.name for p in sc.partitions]
        except NexusError as exc:
            rep.notes.append(f"scatter present but unreadable: {exc.detail}")
    if rep.firmware_type == UNKNOWN and "android-info.txt" in texts:
        rep.firmware_type = "Fastboot image set"
    if rep.firmware_type == UNKNOWN and any(f.kind.startswith("Android") or f.kind.startswith("AVB") for f in rep.files):
        rep.firmware_type = "Android partition images"
    # Android version from boot image header when no text source supplied one
    if rep.android_version == UNKNOWN:
        for f in rep.files:
            v = f.detail.get("Android version")
            if v:
                rep.android_version = f"{v} (boot header)"
                break


def _fill_partitions(rep: FirmwareReport) -> None:
    names = {Path(f.path).stem.lower(): f.path for f in rep.files}
    for part in KEY_PARTITIONS:
        hit = names.get(part) or next((p for stem, p in names.items() if stem.startswith(part + "_") or stem.startswith(part + ".")), None)
        rep.key_images[part] = hit or "Not found"
    if not rep.partitions:
        rep.partitions = sorted({Path(f.path).stem for f in rep.files if f.kind != UNKNOWN})
    for f in rep.files:
        if f.kind == "GPT partition table" or re.match(r"(p|s)?gpt(_main|_backup)?\d*\.bin$", f.path.rsplit("/", 1)[-1].lower()):
            rep.gpt = f"Present ({f.path})"
            break
