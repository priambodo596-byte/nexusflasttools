"""Validation of DA / AUTH / preloader input files. Compatibility with a chipset is never assumed."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from utils.file_utils import human_size
from utils.hash_utils import sha256_file


@dataclass
class InputFileInfo:
    role: str
    path: str
    ok: bool
    size: str = ""
    sha256: str = ""
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


_EXPECTED = {"DA": (".bin",), "AUTH": (".auth",), "Preloader": (".bin", ".img")}


def inspect_input(role: str, path_text: str, required: bool = False) -> InputFileInfo | None:
    """Validate an optional input file. Returns None when optional and not provided."""
    if not path_text.strip():
        if required:
            return InputFileInfo(role, "", False, problems=[f"{role} file is required."])
        return None
    p = Path(path_text.strip().strip('"'))
    info = InputFileInfo(role, str(p), True)
    if not p.is_file():
        info.ok = False
        info.problems.append("File not found.")
        return info
    size = p.stat().st_size
    info.size = human_size(size)
    if size == 0:
        info.ok = False
        info.problems.append("File is empty.")
        return info
    exts = _EXPECTED.get(role)
    if exts and p.suffix.lower() not in exts:
        info.notes.append(f"Unusual extension {p.suffix!r} (expected {', '.join(exts)}).")
    info.sha256 = sha256_file(p)
    info.notes.append("Compatibility with the connected chipset cannot be verified without the device.")
    return info
