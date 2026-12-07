"""System Clone imaging + integrity (SC-04): hash referenced images and verify them against expected digests.

Reuses ``utils.hash_utils.hash_file`` (chunked, cancellable) and follows the same ``checksums.sha256`` convention as
``core.firmware.integrity``. Read-only: image files are only ever opened for reading.

Status rules per partition image:
  * digest in ``checksums.sha256`` (independent source)  -> VERIFIED if equal, MISMATCH if not
  * else a baseline recorded earlier in the manifest      -> VERIFIED if equal, MISMATCH if not
  * else                                                  -> HASHED (baseline recorded, nothing to compare yet)
  * file absent / unsafe path                             -> MISSING
On MISMATCH the previously expected digest is kept in the manifest so the evidence is not overwritten.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.clone.models import IntegrityStatus, SystemSnapshot
from core.errors import NexusError
from utils.file_utils import safe_child_path
from utils.hash_utils import HashCancelled, hash_file

CHECKSUM_FILE = "checksums.sha256"
_WARN_PREFIX = "integrity: "


@dataclass
class ImagingReport:
    hashed: int = 0
    verified: int = 0
    mismatched: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not (self.mismatched or self.missing or self.problems)


def read_checksum_file(base_dir: Path) -> dict[str, str]:
    """Parse ``<sha256>  <relative path>`` lines (``*`` binary marker allowed). Missing file -> empty dict."""
    path = Path(base_dir) / CHECKSUM_FILE
    expected: dict[str, str] = {}
    if not path.is_file():
        return expected
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2 and len(parts[0]) == 64:
            name = parts[1].lstrip("*").strip().replace("\\", "/")
            expected[name] = parts[0].lower()
            if name.startswith("firmware/"):       # checksums.sha256 of an extracted migration package / bundle
                expected.setdefault(name[len("firmware/"):], parts[0].lower())
    return expected


def hash_and_verify(snap: SystemSnapshot, base_dir: Path | None = None, ctx: Any = None,
                    cancel: threading.Event | None = None) -> ImagingReport:
    """Hash every referenced image of ``snap`` and update partition integrity in place."""
    root = Path(base_dir) if base_dir else (Path(snap.source_path) if snap.source_path else None)
    if root is None or not root.is_dir():
        raise NexusError("E1002", "This snapshot has no image folder to verify (live snapshots hold metadata only).")
    cancel = cancel or (ctx.cancel_event if ctx is not None else None)
    expected_files = read_checksum_file(root)
    rep = ImagingReport()

    items = [(p, safe_child_path(root, p.image_file)) for p in snap.partitions if p.image_file]
    total = sum(t.stat().st_size for _, t in items if t is not None and t.is_file()) or 1
    done = 0
    snap.warnings = [w for w in snap.warnings if not w.startswith(_WARN_PREFIX)]

    for p, target in items:
        label = f"{p.name}{('_' + p.slot) if p.slot else ''}"
        if ctx is not None:
            ctx.check()
        if target is None or not target.is_file():
            p.integrity = IntegrityStatus.MISSING
            p.acquired = False
            p.notes = "image file missing" if target is not None else "unsafe image path"
            rep.missing.append(label)
            continue

        def add(n: int, _label: str = label) -> None:
            nonlocal done
            done += n
            if ctx is not None:
                ctx.progress(100.0 * done / total, f"Hashing {_label}")

        try:
            digest = hash_file(target, ("sha256",), on_bytes=add, cancel=cancel)["sha256"]
        except HashCancelled as exc:
            raise NexusError("E1006", str(exc)) from exc
        except OSError as exc:
            p.integrity = IntegrityStatus.MISSING
            p.notes = f"image unreadable: {exc.strerror or exc}"
            rep.problems.append(f"{label}: {p.notes}")
            continue

        rep.hashed += 1
        size = target.stat().st_size
        note = ""
        if p.size_bytes is not None and size > p.size_bytes:
            note = "image is larger than the partition"
            rep.problems.append(f"{label}: {note}")
        want = expected_files.get(p.image_file) or p.sha256
        source = "checksums.sha256" if p.image_file in expected_files else "earlier baseline"
        if want and want != digest:
            p.integrity = IntegrityStatus.MISMATCH           # keep p.sha256: the expected value stays as evidence
            p.notes = f"SHA-256 differs from {source} (actual {digest[:12]}...)" + (f"; {note}" if note else "")
            rep.mismatched.append(label)
        else:
            p.sha256 = digest
            p.acquired = True
            if want:
                p.integrity = IntegrityStatus.VERIFIED
                p.notes = f"matches {source}" + (f"; {note}" if note else "")
                rep.verified += 1
            else:
                p.integrity = IntegrityStatus.HASHED
                p.notes = "hash recorded (no expected value to compare)" + (f"; {note}" if note else "")

    for name in rep.mismatched:
        snap.warnings.append(f"{_WARN_PREFIX}{name}: checksum mismatch")
    for name in rep.missing:
        snap.warnings.append(f"{_WARN_PREFIX}{name}: image missing")
    return rep
