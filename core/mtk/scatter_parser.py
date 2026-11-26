"""Parser for the modern MediaTek scatter format (YAML-like `- partition_index:` blocks).

The legacy brace format (`PRELOADER 0x0 { ... }`) is detected and rejected with a clear message.
"""
from __future__ import annotations

import re
from pathlib import Path

from core.errors import NexusError
from core.mtk.models import Partition, ScatterFile, ScatterIssue
from core.safety import risk_level
from utils.file_utils import safe_child_path

_TOP_RE = re.compile(r"^-\s+(\w+)\s*:\s*(.*)$")
_KV_RE = re.compile(r"^\s+(?:-\s+)?(\w+)\s*:\s*(.*)$")
_LEGACY_RE = re.compile(r"^\s*\w+\s+0x[0-9A-Fa-f]+\s*$")

_REQUIRED = ("partition_name", "linear_start_addr", "partition_size")


def _parse_int(text: str) -> int:
    v = int(text.strip(), 0)
    if v < 0:
        raise ValueError("negative value")
    return v


def _blocks(text: str) -> list[tuple[str, str, dict[str, str]]]:
    """Split into (first_key, first_value, fields) blocks. Comments and blanks are skipped."""
    blocks: list[tuple[str, str, dict[str, str]]] = []
    current: dict[str, str] | None = None
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        m = _TOP_RE.match(line)
        if m:
            current = {m.group(1): m.group(2).strip()}
            blocks.append((m.group(1), m.group(2).strip(), current))
            continue
        m = _KV_RE.match(line)
        if m and current is not None:
            current[m.group(1)] = m.group(2).strip()
    return blocks


def parse_scatter_text(text: str, path: str = "<memory>", base_dir: Path | None = None) -> ScatterFile:
    """Parse scatter text. Structural problems become issues; unusable input raises E1002."""
    if not text.strip():
        raise NexusError("E1002", "scatter file is empty")
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    if lines and _LEGACY_RE.match(lines[0]) and any(ln.strip() == "{" for ln in lines[:3]):
        raise NexusError("E1002", "legacy brace-style scatter format is not supported; use a modern "
                                  "(partition_index/partition_name) scatter file")

    sc = ScatterFile(path=path)
    for first_key, _first_val, f in _blocks(text):
        if first_key == "general":
            sc.platform = f.get("platform", sc.platform)
            sc.project = f.get("project", sc.project)
            sc.storage = f.get("storage", sc.storage)
            sc.config_version = f.get("config_version", sc.config_version)
            if "block_size" in f:
                try:
                    sc.block_size = _parse_int(f["block_size"])
                except ValueError:
                    sc.issues.append(ScatterIssue("warning", f"invalid block_size {f['block_size']!r}"))
        elif first_key == "partition_index":
            _add_partition(sc, f)
        # other top-level blocks are ignored

    if not sc.partitions:
        raise NexusError("E1002", "no partitions found (expected '- partition_index:' blocks)")
    _validate(sc, base_dir)
    return sc


def _add_partition(sc: ScatterFile, f: dict[str, str]) -> None:
    name = f.get("partition_name", "").strip()
    missing = [k for k in _REQUIRED if not f.get(k)]
    if missing:
        sc.issues.append(ScatterIssue("error", f"missing field(s): {', '.join(missing)}", name or f.get("partition_index", "?")))
        if not name:
            return
    p = Partition(
        name=name, index=f.get("partition_index", ""), file_name=f.get("file_name", "").strip(),
        is_download=f.get("is_download", "false").lower() == "true",
        region=f.get("region", ""), storage=f.get("storage", ""), type=f.get("type", ""),
        operation_type=f.get("operation_type", ""), protection=risk_level(name))
    for attr, key in (("linear_start", "linear_start_addr"), ("physical_start", "physical_start_addr"),
                      ("size", "partition_size")):
        if f.get(key):
            try:
                setattr(p, attr, _parse_int(f[key]))
            except ValueError:
                sc.issues.append(ScatterIssue("error", f"invalid {key} {f[key]!r}", name))
    sc.partitions.append(p)


def _validate(sc: ScatterFile, base_dir: Path | None) -> None:
    seen: dict[str, int] = {}
    for p in sc.partitions:
        seen[p.name] = seen.get(p.name, 0) + 1
    for name, n in seen.items():
        if n > 1:
            sc.issues.append(ScatterIssue("error", f"duplicate partition ({n} entries)", name))

    # overlap check per region (zero-size partitions ignored)
    by_region: dict[str, list[Partition]] = {}
    for p in sc.partitions:
        if p.linear_start is not None and p.size:
            by_region.setdefault(p.region or "?", []).append(p)
    for region, parts in by_region.items():
        parts.sort(key=lambda x: x.linear_start or 0)
        for a, b in zip(parts, parts[1:]):
            if a.linear_end is not None and b.linear_start is not None and a.linear_end > b.linear_start:
                sc.issues.append(ScatterIssue("error", f"overlaps '{b.name}' in region {region}", a.name))

    for p in sc.partitions:
        if p.size == 0:
            sc.issues.append(ScatterIssue("warning", "partition size is 0", p.name))
        if p.physical_start is not None and p.linear_start is not None and p.physical_start > p.linear_start \
                and (p.region or "").upper().startswith("EMMC_USER"):
            sc.issues.append(ScatterIssue("warning", "physical start is beyond linear start", p.name))
        _check_file(p, sc, base_dir)
        # Default selection: downloadable, file present, only normal/medium risk.
        p.selected = p.is_download and p.file_status == "OK" and p.protection in ("normal", "medium")


def _check_file(p: Partition, sc: ScatterFile, base_dir: Path | None) -> None:
    if not p.file_name or p.file_name.upper() == "NONE":
        p.file_status = "No file"
        return
    if base_dir is None:
        p.file_status = "Not checked"
        return
    target = safe_child_path(base_dir, p.file_name)
    if target is None:
        # A scatter file is untrusted input: an image name must never point outside the firmware folder.
        p.file_status = "Unsafe path"
        sc.issues.append(ScatterIssue("error", f"image path '{p.file_name}' is outside the firmware folder", p.name))
        return
    if target.is_file():
        p.file_status = "OK"
    else:
        p.file_status = "Missing"
        if p.is_download:
            sc.issues.append(ScatterIssue("warning", f"image '{p.file_name}' not found", p.name))


def parse_scatter_file(path: Path) -> ScatterFile:
    """Read a scatter file from disk; the firmware directory is the file's parent."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise NexusError("E1002", f"cannot read {path}: {exc}") from exc
    return parse_scatter_text(text, str(path), path.parent)
