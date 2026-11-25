"""Input validators. Each returns a cleaned value or raises ValueError with a clear message."""
from __future__ import annotations

import re
from pathlib import Path

_PARTITION_RE = re.compile(r"^[A-Za-z0-9_\-]{1,32}$")
_PACKAGE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$")
_VAR_RE = re.compile(r"^[A-Za-z0-9_\-:.]{1,64}$")
_SERIAL_RE = re.compile(r"^[A-Za-z0-9_\-:.]{1,128}$")


def partition_name(value: str) -> str:
    v = value.strip()
    if not _PARTITION_RE.match(v):
        raise ValueError("Partition name must be 1-32 chars of letters, digits, '_' or '-'.")
    return v


def package_name(value: str) -> str:
    v = value.strip()
    if not _PACKAGE_RE.match(v):
        raise ValueError("Invalid Android package name (expected e.g. com.example.app).")
    return v


def fastboot_var(value: str) -> str:
    v = value.strip()
    if not _VAR_RE.match(v):
        raise ValueError("Invalid variable name.")
    return v


def device_serial(value: str) -> str:
    v = value.strip()
    if not _SERIAL_RE.match(v):
        raise ValueError("Invalid device serial.")
    return v


def remote_path(value: str) -> str:
    """Device-side path passed to `adb pull/push`. Must not look like an option or contain control characters."""
    v = value.strip()
    if not v:
        raise ValueError("Remote path is required.")
    if len(v) > 4096:
        raise ValueError("Remote path is too long.")
    if v.startswith("-"):
        raise ValueError("Remote path must not start with '-'.")
    if any(ord(c) < 32 for c in v):
        raise ValueError("Remote path contains control characters.")
    return v


def shell_command(value: str) -> str:
    """Command text sent to the *device* shell (never a host shell). Rejects empty, NUL and oversized input."""
    v = value.strip()
    if not v:
        raise ValueError("Command is empty.")
    if len(v) > 4096:
        raise ValueError("Command is too long.")
    if "\x00" in v:
        raise ValueError("Command contains a NUL byte.")
    return v


def existing_file(value: str, suffixes: tuple[str, ...] | None = None) -> Path:
    if not value.strip():
        raise ValueError("No file selected.")
    p = Path(value.strip().strip('"'))
    if not p.is_file():
        raise ValueError(f"File not found: {p}")
    if suffixes and p.suffix.lower() not in suffixes:
        raise ValueError(f"Unexpected file type {p.suffix!r}; expected one of {', '.join(suffixes)}.")
    return p


def existing_dir(value: str) -> Path:
    if not value.strip():
        raise ValueError("No folder selected.")
    p = Path(value.strip().strip('"'))
    if not p.is_dir():
        raise ValueError(f"Folder not found: {p}")
    return p


def non_empty(value: str, label: str, max_len: int = 128) -> str:
    v = value.strip()
    if not v:
        raise ValueError(f"{label} is required.")
    if len(v) > max_len:
        raise ValueError(f"{label} is too long (max {max_len}).")
    return v
