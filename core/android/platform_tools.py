"""Locate Android Platform Tools executables and read their versions."""
from __future__ import annotations

import logging
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from utils.process_utils import run_command, validate_executable

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ToolStatus:
    name: str
    path: Path | None
    version: str
    found: bool
    detail: str = ""


def locate(name: str, custom_path: str = "") -> Path | None:
    """Resolve an executable. A custom path (file or its folder) wins over PATH."""
    exe = f"{name}.exe" if sys.platform == "win32" else name
    if custom_path.strip():
        p = Path(custom_path.strip().strip('"'))
        if p.is_dir():
            p = p / exe
        return _checked(name, p)
    found = shutil.which(name)
    return _checked(name, Path(found).absolute()) if found else None


def _checked(name: str, path: Path) -> Path | None:
    """Accept only an absolute path to an existing file that is really called `<name>` (adb / fastboot)."""
    try:
        return validate_executable(path, {name})
    except ValueError as exc:
        log.warning("Rejected %s executable: %s", name, exc)
        return None


_ADB_RE = re.compile(r"Android Debug Bridge version ([\d.]+)")
_FB_RE = re.compile(r"fastboot version ([\w.\-]+)")
_PT_RE = re.compile(r"Version ([\w.\-]+)")


def tool_status(name: str, custom_path: str = "") -> ToolStatus:
    path = locate(name, custom_path)
    if path is None:
        where = f"custom path {custom_path!r}" if custom_path.strip() else "PATH"
        return ToolStatus(name, None, "", False, f"{name} not found in {where}")
    args = [str(path), "version" if name == "adb" else "--version"]
    res = run_command(args, timeout=8)
    text = res.stdout + "\n" + res.stderr
    if not res.ok and not text.strip():
        return ToolStatus(name, path, "", False, res.error or "could not run executable")
    rx = _ADB_RE if name == "adb" else _FB_RE
    m = rx.search(text)
    version = m.group(1) if m else "unknown"
    pt = _PT_RE.search(text)
    if pt and name == "adb":
        version = f"{version} (platform-tools {pt.group(1)})"
    return ToolStatus(name, path, version, True)
