"""Chunked hashing with progress and cancellation."""
from __future__ import annotations

import hashlib
import threading
from pathlib import Path
from typing import Callable

CHUNK = 1024 * 1024


class HashCancelled(Exception):
    pass


def hash_file(path: Path, algorithms: tuple[str, ...] = ("sha256",),
              on_bytes: Callable[[int], None] | None = None,
              cancel: threading.Event | None = None) -> dict[str, str]:
    """Return {algorithm: hexdigest}. Raises HashCancelled if cancel is set."""
    hashers = {a: hashlib.new(a) for a in algorithms}
    with path.open("rb") as fh:
        while chunk := fh.read(CHUNK):
            if cancel is not None and cancel.is_set():
                raise HashCancelled(str(path))
            for h in hashers.values():
                h.update(chunk)
            if on_bytes:
                on_bytes(len(chunk))
    return {a: h.hexdigest() for a, h in hashers.items()}


def sha256_file(path: Path) -> str:
    return hash_file(path)["sha256"]
