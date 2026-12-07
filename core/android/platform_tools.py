"""Locate Android Platform Tools executables and read their versions."""
from __future__ import annotations

import logging
import os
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


def _fallback_dirs() -> list[Path]:
    """Well-known folders searched when the tool is neither configured nor on PATH.

    Order: next to the app (bundled platform-tools), SDK environment variables, then common install locations.
    """
    dirs: list[Path] = []
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
        dirs += [base, base / "platform-tools", base / "tools" / "platform-tools",
                 base / "_internal" / "platform-tools"]
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            dirs += [Path(meipass), Path(meipass) / "platform-tools"]
    root = Path(__file__).resolve().parents[2]
    dirs += [root / "platform-tools", root / "tools" / "platform-tools"]
    for var in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        val = os.environ.get(var, "").strip()
        if val:
            dirs.append(Path(val) / "platform-tools")
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA", "").strip()
        if local:
            dirs.append(Path(local) / "Android" / "Sdk" / "platform-tools")
        for pf in (os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", "")):
            if pf.strip():
                dirs += [Path(pf) / "Minimal ADB and Fastboot", Path(pf) / "Android" / "platform-tools"]
        dirs += [Path("C:/platform-tools"), Path("C:/adb"), Path("C:/Android/platform-tools")]
    else:
        home = Path.home()
        dirs += [home / "Android" / "Sdk" / "platform-tools", home / "platform-tools",
                 Path("/opt/platform-tools"), Path("/usr/local/bin"), Path("/usr/bin")]
    return dirs


def locate(name: str, custom_path: str = "") -> Path | None:
    """Resolve an executable. A custom path (file or its folder) wins over PATH.

    Without a custom path: PATH first, then the well-known folders from ``_fallback_dirs()``.
    A custom path that is set but invalid is NOT silently replaced (the user asked for that exact tool).
    """
    exe = f"{name}.exe" if sys.platform == "win32" else name
    if custom_path.strip():
        p = Path(custom_path.strip().strip('"'))
        if p.is_dir():
            p = p / exe
        return _checked(name, p)
    found = shutil.which(name)
    if found:
        checked = _checked(name, Path(found).absolute())
        if checked is not None:
            return checked
    for d in _fallback_dirs():
        cand = d / exe
        try:
            if cand.is_file():
                checked = _checked(name, cand.absolute())
                if checked is not None:
                    return checked
        except OSError:
            continue
    return None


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
