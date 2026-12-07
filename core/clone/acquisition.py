"""System Clone acquisition (SC-03): read-only metadata acquisition and offline import.

What this does:   reads device properties and the partition table (ADB / fastboot, read-only commands only) or
                  imports an offline firmware / backup folder, and returns a ``SystemSnapshot``.
What it does NOT: dump raw partition images, bypass protection, unlock or write anything to a device. Live
                  acquisition therefore yields partition METADATA (``acquired=False``); every snapshot says so in
                  its warnings. Image hashing and integrity checks come in SC-04.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from core.android.adb_manager import AdbManager
from core.android.fastboot_manager import FastbootManager
from core.clone.models import IntegrityStatus, PartitionEntry, SourceKind, SystemSnapshot
from core.devices.discovery import profile_from_adb_info, profile_from_fastboot_info
from core.devices.profile import DeviceProfile
from core.errors import NexusError
from core.mtk.scatter_parser import parse_scatter_text
from utils.file_utils import safe_child_path

_SLOT_RE = re.compile(r"^(?P<base>.+)_(?P<slot>[ab])$")
_SKIP_BLOCK_PREFIXES = ("loop", "ram", "zram", "dm-", "nbd")
_SYMLINK_RE = re.compile(r"(\S+)\s+->\s+(\S+)\s*$")
_GETVAR_RE = re.compile(r"^(?:\(bootloader\)\s*)?(?P<key>[A-Za-z0-9._\-]+):\s*(?P<rest>.*)$")
_IMAGE_SUFFIXES = {".img", ".bin", ".mbn", ".elf"}
_MAX_IMPORT_FILES = 2000
_LIVE_WARNING = ("Live acquisition collects device properties and the partition table only. Partition images "
                 "were not read: raw reads need root or a vendor-specific protocol and are outside this tool.")


def _step(ctx: Any, percent: float, message: str) -> None:
    """Report progress / honour cancel when running inside a TaskService job (ctx may be None)."""
    if ctx is not None:
        ctx.check()
        ctx.progress(percent, message)


def split_slot(name: str) -> tuple[str, str]:
    """'boot_a' -> ('boot', 'a'); names without an A/B suffix keep an empty slot."""
    m = _SLOT_RE.match(name)
    return (m.group("base"), m.group("slot")) if m else (name, "")


# ---------------------------------------------------------------------------------------------- parsers
def parse_proc_partitions(text: str) -> dict[str, int]:
    """/proc/partitions -> {block device name: size in bytes}. Header and malformed lines are skipped."""
    sizes: dict[str, int] = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 4 and parts[0].isdigit() and parts[1].isdigit() and parts[2].isdigit():
            sizes[parts[3]] = int(parts[2]) * 1024
    return sizes


def parse_by_name(text: str) -> dict[str, str]:
    """`ls -l /dev/block/by-name` -> {partition label: block device name}."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        m = _SYMLINK_RE.search(line.strip())
        if not m:
            continue
        label_tokens = line.strip().split("->")[0].split()
        if label_tokens:
            out[label_tokens[-1]] = m.group(2).rstrip("/").rsplit("/", 1)[-1]
    return out


def build_adb_partitions(proc_text: str, by_name_text: str) -> list[PartitionEntry]:
    sizes = parse_proc_partitions(proc_text)
    labels = parse_by_name(by_name_text)
    entries: list[PartitionEntry] = []
    if labels:
        for label, block in sorted(labels.items()):
            base, slot = split_slot(label)
            entries.append(PartitionEntry(name=base, slot=slot, size_bytes=sizes.get(block),
                                          notes=f"block device {block}"))
    else:
        for block, size in sorted(sizes.items()):
            if block.startswith(_SKIP_BLOCK_PREFIXES):
                continue
            entries.append(PartitionEntry(name=block, size_bytes=size,
                                          notes="partition name unknown (by-name listing needs root)"))
    return entries


def parse_getvar_all(text: str) -> tuple[dict[str, str], list[PartitionEntry]]:
    """Parse `fastboot getvar all` into (plain variables, partitions). Unknown lines (OKAY, Finished...) are ignored."""
    variables: dict[str, str] = {}
    sizes: dict[str, int | None] = {}
    types: dict[str, str] = {}
    logical: dict[str, bool] = {}
    for raw in text.splitlines():
        m = _GETVAR_RE.match(raw.strip())
        if not m:
            continue
        key, rest = m.group("key"), m.group("rest").strip()
        if key in ("partition-size", "partition-type", "is-logical"):
            name, _, value = rest.rpartition(":")
            name, value = name.strip(), value.strip()
            if not name:
                continue
            if key == "partition-size":
                try:
                    sizes[name] = int(value, 0)
                except ValueError:
                    sizes[name] = None
            elif key == "partition-type":
                types[name] = value
            else:
                logical[name] = value.lower() == "yes"
        else:
            variables.setdefault(key, rest)
    entries: list[PartitionEntry] = []
    for label in sorted(set(sizes) | set(types)):
        base, slot = split_slot(label)
        notes = ", ".join(x for x in (f"type {types[label]}" if label in types else "",
                                      "logical" if logical.get(label) else "") if x)
        entries.append(PartitionEntry(name=base, slot=slot, size_bytes=sizes.get(label), notes=notes))
    return variables, entries


# ---------------------------------------------------------------------------------------------- live
def acquire_live_adb(adb: AdbManager, serial: str, ctx: Any = None, label: str = "") -> SystemSnapshot:
    _step(ctx, 10, "Reading device properties")
    profile = profile_from_adb_info(serial, adb.device_info(serial))
    _step(ctx, 50, "Reading partition table")
    proc_text, by_name_text = adb.read_partition_info(serial)
    partitions = build_adb_partitions(proc_text, by_name_text)
    warnings = [_LIVE_WARNING]
    if not partitions:
        warnings.append("No partitions could be read from the device.")
    elif not parse_by_name(by_name_text):
        warnings.append("Partition names are unavailable without root; block device names are shown instead.")
    _step(ctx, 100, f"{len(partitions)} partition(s) listed")
    return SystemSnapshot(source_kind=SourceKind.LIVE_ADB, device=profile, label=label or profile.model,
                          partitions=partitions, warnings=warnings)


def acquire_live_fastboot(fb: FastbootManager, serial: str, ctx: Any = None, label: str = "") -> SystemSnapshot:
    _step(ctx, 10, "Reading fastboot variables")
    profile = profile_from_fastboot_info(serial, fb.device_info(serial))
    _step(ctx, 40, "Reading partition table (getvar all)")
    variables, partitions = parse_getvar_all(fb.getvar_all(serial))
    profile = _enrich_fastboot_profile(profile, variables)
    warnings = [_LIVE_WARNING]
    if not partitions:
        warnings.append("This bootloader did not report partition sizes in `getvar all`.")
    _step(ctx, 100, f"{len(partitions)} partition(s) listed")
    return SystemSnapshot(source_kind=SourceKind.LIVE_FASTBOOT, device=profile, label=label or profile.model,
                          partitions=partitions, warnings=warnings)


def _enrich_fastboot_profile(profile: DeviceProfile, variables: dict[str, str]) -> DeviceProfile:
    """Fill fields the bootloader really reported; anything else stays as discovery left it."""
    prod = variables.get("product", "").strip()
    if prod and profile.product in ("", "Unknown"):
        profile.product = prod
        if profile.model in ("", "Unknown"):
            profile.model = prod
    return profile


# ---------------------------------------------------------------------------------------------- offline
def _find_scatter(folder: Path) -> Path | None:
    for pattern in ("*scatter*.txt", "**/*scatter*.txt"):
        for cand in sorted(folder.glob(pattern)):
            if cand.is_file():
                return cand
    return None


def _relative(folder: Path, target: Path) -> str:
    return target.resolve().relative_to(folder.resolve()).as_posix()


def import_offline_folder(folder: Path, ctx: Any = None, label: str = "") -> SystemSnapshot:
    """Import a firmware / backup folder. Uses the scatter file when present, else every image file found.

    Images are referenced (relative path), not copied. Hashing is deliberately left to SC-04.
    """
    folder = Path(folder)
    if not folder.is_dir():
        raise NexusError("E1002", "Offline import needs an existing folder.")
    _step(ctx, 5, "Looking for a scatter file")
    scatter = _find_scatter(folder)
    if scatter is not None:
        return _import_scatter(folder, scatter, ctx, label)
    return _import_images(folder, ctx, label)


def _import_scatter(folder: Path, scatter: Path, ctx: Any, label: str) -> SystemSnapshot:
    _step(ctx, 15, f"Parsing {scatter.name}")
    try:
        sc = parse_scatter_text(scatter.read_text(encoding="utf-8", errors="replace"), str(scatter), scatter.parent)
    except OSError as exc:
        raise NexusError("E1002", f"Cannot read scatter file: {exc}") from exc
    profile = DeviceProfile(model=sc.project or "Unknown", chipset=sc.platform or "UNKNOWN",
                            board_platform=sc.platform or "Unknown", connection_mode="offline")
    warnings = [f"scatter {i.level}: {i.message}" + (f" ({i.partition})" if i.partition else "")
                for i in sc.issues]
    entries: list[PartitionEntry] = []
    seen: set[tuple[str, str]] = set()
    total = max(1, len(sc.partitions))
    for n, p in enumerate(sc.partitions, 1):
        _step(ctx, 15 + 80 * n / total, f"Checking {p.name}")
        base, slot = split_slot(p.name)
        if (base, slot) in seen:
            warnings.append(f"duplicate partition {p.name!r} skipped")
            continue
        seen.add((base, slot))
        image, acquired, notes = "", False, ""
        name = (p.file_name or "").strip()
        if name and name.upper() != "NONE":
            target = safe_child_path(scatter.parent, name)
            if target is None:
                notes = "unsafe image path ignored"
            elif target.is_file():
                try:
                    image, acquired = _relative(folder, target), True
                except ValueError:       # scatter lives in a sub-folder that resolves outside the import root
                    notes = "image outside the imported folder ignored"
            else:
                notes = "image file not found"
        entries.append(PartitionEntry(name=base, slot=slot, size_bytes=p.size, image_file=image, acquired=acquired,
                                      integrity=IntegrityStatus.UNVERIFIED if acquired else IntegrityStatus.MISSING,
                                      notes=notes))
    return SystemSnapshot(source_kind=SourceKind.OFFLINE_FIRMWARE, device=profile, label=label or folder.name,
                          partitions=entries, warnings=warnings, source_path=str(folder))


def _import_images(folder: Path, ctx: Any, label: str) -> SystemSnapshot:
    files = []
    for p in sorted(folder.rglob("*")):
        if p.is_file() and not p.is_symlink() and p.suffix.lower() in _IMAGE_SUFFIXES:
            files.append(p)
            if len(files) > _MAX_IMPORT_FILES:
                raise NexusError("E1002", f"More than {_MAX_IMPORT_FILES} image files: import a smaller folder.")
    if not files:
        raise NexusError("E1002", "No scatter file or image files (.img/.bin/.mbn/.elf) found in this folder.")
    entries: list[PartitionEntry] = []
    seen: set[tuple[str, str]] = set()
    warnings = ["No scatter file found: partitions are named after the image files."]
    for n, f in enumerate(files, 1):
        _step(ctx, 10 + 85 * n / len(files), f"Reading {f.name}")
        base, slot = split_slot(f.stem)
        if (base, slot) in seen:
            warnings.append(f"duplicate image name {f.name!r} skipped")
            continue
        seen.add((base, slot))
        try:
            size = f.stat().st_size
        except OSError:
            size = None
        entries.append(PartitionEntry(name=base, slot=slot, size_bytes=size, image_file=_relative(folder, f),
                                      acquired=True, integrity=IntegrityStatus.UNVERIFIED))
    return SystemSnapshot(source_kind=SourceKind.OFFLINE_BACKUP, device=DeviceProfile(connection_mode="offline"),
                          label=label or folder.name, partitions=entries, warnings=warnings,
                          source_path=str(folder))
