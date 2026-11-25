"""Integrity scanner: hashes, sizes, missing/duplicate files, archive and manifest checks, JSON/HTML reports."""
from __future__ import annotations

import html
import json
import threading
import zipfile
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from core.errors import NexusError
from utils.archive_safety import audit_zip
from utils.file_utils import human_size, iter_files
from utils.hash_utils import HashCancelled, hash_file


@dataclass
class FileCheck:
    path: str
    size: int
    sha256: str
    md5: str


@dataclass
class IntegrityReport:
    source: str
    created: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    files: list[FileCheck] = field(default_factory=list)
    duplicates: list[list[str]] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    mismatched: list[str] = field(default_factory=list)
    archive_ok: bool | None = None
    manifest_checked: bool = False
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not (self.missing or self.mismatched or self.problems) and self.archive_ok in (None, True)

    def to_json(self) -> str:
        d = asdict(self)
        d["ok"] = self.ok
        return json.dumps(d, indent=2)

    def to_html(self) -> str:
        e = html.escape
        rows = "".join(
            f"<tr><td>{e(f.path)}</td><td>{human_size(f.size)}</td><td><code>{e(f.sha256)}</code></td>"
            f"<td><code>{e(f.md5)}</code></td></tr>" for f in self.files)
        probs = "".join(f"<li>{e(p)}</li>" for p in
                        self.problems + [f"Missing: {m}" for m in self.missing] +
                        [f"Mismatch: {m}" for m in self.mismatched]) or "<li>None</li>"
        dups = "".join(f"<li>{e(', '.join(g))}</li>" for g in self.duplicates) or "<li>None</li>"
        return (f"<!doctype html><html><head><meta charset='utf-8'><title>Integrity report</title>"
                f"<style>body{{font-family:Segoe UI,sans-serif;margin:2em}}td,th{{border:1px solid #999;padding:4px 8px}}"
                f"table{{border-collapse:collapse}}</style></head><body><h1>Firmware integrity report</h1>"
                f"<p>Source: {e(self.source)}<br>Created: {e(self.created)}<br>Result: <b>{'OK' if self.ok else 'PROBLEMS FOUND'}</b></p>"
                f"<h2>Problems</h2><ul>{probs}</ul><h2>Duplicate files</h2><ul>{dups}</ul>"
                f"<h2>Files ({len(self.files)})</h2><table><tr><th>Path</th><th>Size</th><th>SHA256</th><th>MD5</th></tr>{rows}</table>"
                f"</body></html>")


def scan_folder(root: Path, cancel: threading.Event | None = None,
                on_progress: Callable[[float, str], None] | None = None) -> IntegrityReport:
    if not root.is_dir():
        raise NexusError("E1003", f"{root} is not a folder")
    rep = IntegrityReport(str(root))
    files = list(iter_files(root))
    total = sum(f.stat().st_size for f in files) or 1
    done = 0

    def add(n: int) -> None:
        nonlocal done
        done += n
        if on_progress:
            on_progress(100.0 * done / total, current)

    try:
        for f in files:
            current = f.name
            h = hash_file(f, ("sha256", "md5"), on_bytes=add, cancel=cancel)
            rep.files.append(FileCheck(f.relative_to(root).as_posix(), f.stat().st_size, h["sha256"], h["md5"]))
    except HashCancelled as exc:
        raise NexusError("E1006", str(exc)) from exc

    by_hash: dict[str, list[str]] = {}
    for fc in rep.files:
        if fc.size:
            by_hash.setdefault(fc.sha256, []).append(fc.path)
    rep.duplicates = [g for g in by_hash.values() if len(g) > 1]

    _check_checksum_file(root, rep)
    _check_manifest(root, rep)
    return rep


def _check_checksum_file(root: Path, rep: IntegrityReport) -> None:
    cs = root / "checksums.sha256"
    if not cs.is_file():
        return
    known = {f.path: f for f in rep.files}
    for line in cs.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) != 2:
            continue
        digest, name = parts[0], parts[1].lstrip("*").strip()
        fc = known.get(name)
        if fc is None:
            rep.missing.append(name)
        elif fc.sha256 != digest.lower():
            rep.mismatched.append(name)


def _check_manifest(root: Path, rep: IntegrityReport) -> None:
    mf = root / "manifest.json"
    if not mf.is_file():
        return
    rep.manifest_checked = True
    try:
        data = json.loads(mf.read_text(encoding="utf-8"))
        entries = data["files"]
    except (ValueError, KeyError, TypeError) as exc:
        rep.problems.append(f"manifest.json is invalid: {exc}")
        return
    known = {f.path: f for f in rep.files}
    for ent in entries:
        name = ent.get("path", "")
        for cand in (name, f"firmware/{name}" if not name.startswith("firmware/") else name):
            if cand in known:
                fc = known[cand]
                if fc.size != ent.get("size") or fc.sha256 != ent.get("sha256"):
                    rep.mismatched.append(cand)
                break
        else:
            rep.missing.append(name)


def check_archive(path: Path) -> IntegrityReport:
    """CRC-test a ZIP/.nfb archive."""
    rep = IntegrityReport(str(path))
    if not zipfile.is_zipfile(path):
        rep.archive_ok = False
        rep.problems.append("Not a valid ZIP container.")
        return rep
    with zipfile.ZipFile(path) as zf:
        unsafe = audit_zip(zf)                      # reject hostile metadata before decompressing anything
        if unsafe:
            rep.archive_ok = False
            rep.problems.extend(unsafe)
            return rep
        try:
            bad = zf.testzip()
        except (zipfile.BadZipFile, OSError, RuntimeError, EOFError, NotImplementedError) as exc:
            rep.archive_ok = False
            rep.problems.append(f"Archive is corrupt or unreadable: {exc}")
            return rep
        rep.archive_ok = bad is None
        if bad:
            rep.problems.append(f"CRC failure in {bad}")
        rep.files = [FileCheck(i.filename, i.file_size, "", "") for i in zf.infolist() if not i.is_dir()]
    return rep
