"""File helpers."""
from __future__ import annotations

from pathlib import Path, PureWindowsPath


def safe_child_path(base: Path, name: str) -> Path | None:
    """Resolve ``name`` (taken from untrusted input such as a scatter file) so it stays inside ``base``.

    Returns None for an empty name, an absolute path, a drive or ``:`` (alternate data stream), control
    characters, a ``..`` component, or a result that resolves outside ``base`` (for example through a symlink).
    Both ``/`` and ``\\`` count as separators on every platform, so a Windows-style name cannot slip through on Linux.
    """
    text = (name or "").strip()
    if not text or ":" in text or any(ord(c) < 32 for c in text):
        return None
    win = PureWindowsPath(text)
    if not win.parts or win.is_absolute() or win.drive or win.root or ".." in win.parts:
        return None
    target = Path(base).joinpath(*win.parts)
    try:
        target.resolve().relative_to(Path(base).resolve())
    except (ValueError, OSError):
        return None
    return target


def human_size(n: int | float) -> str:
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.2f} {unit}"
        n /= 1024
    return f"{n:.2f} TB"


def human_duration(seconds: float | None) -> str:
    if seconds is None or seconds < 0:
        return "--"
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h}h {m:02d}m {s:02d}s" if h else f"{m:02d}m {s:02d}s"


def read_head(path: Path, size: int = 8192) -> bytes:
    with path.open("rb") as fh:
        return fh.read(size)


def iter_files(root: Path):
    """Yield regular files under root (sorted, no symlink-following into directories)."""
    for p in sorted(root.rglob("*")):
        if p.is_file() and not p.is_symlink():
            yield p
