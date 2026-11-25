"""Best-effort restriction of file/folder access to the current user (lowest layer: standard library only).

POSIX: chmod 600 / 700. Windows: grant the current user full control first and only then remove inherited
access (so a failed grant can never lock the user out). Every function returns True/False and never raises.
"""
from __future__ import annotations

import getpass
import logging
import os
import subprocess
import sys
from pathlib import Path

log = logging.getLogger(__name__)
_MARKER = ".nexus-private"


def _icacls(args: list[str]) -> bool:
    try:
        res = subprocess.run(["icacls", *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             stdin=subprocess.DEVNULL, timeout=15, shell=False,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return res.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _windows_user() -> str:
    domain, user = os.environ.get("USERDOMAIN", ""), os.environ.get("USERNAME") or getpass.getuser()
    return f"{domain}\\{user}" if domain else user


def restrict_file(path: Path) -> bool:
    """Make a single file readable/writable by the current user only (e.g. crash.log)."""
    try:
        if sys.platform == "win32":
            grant = f"{_windows_user()}:(R,W,D)"
            return _icacls([str(path), "/grant:r", grant]) and _icacls([str(path), "/inheritance:r"])
        os.chmod(path, 0o600)
        return True
    except OSError:
        return False


def restrict_dir(path: Path) -> bool:
    """Make a folder (and what it contains) private to the current user. Applied once per folder."""
    try:
        path.mkdir(parents=True, exist_ok=True)
        marker = path / _MARKER
        if marker.exists():
            return True
        if sys.platform == "win32":
            grant = f"{_windows_user()}:(OI)(CI)F"
            ok = _icacls([str(path), "/grant:r", grant]) and _icacls([str(path), "/inheritance:r"])
        else:
            os.chmod(path, 0o700)
            ok = True
        if ok:
            marker.write_text("access restricted to the current user\n", encoding="utf-8")
        else:
            log.info("Could not restrict permissions on %s (not supported on this volume/account)", path.name)
        return ok
    except OSError:
        return False
