"""Penyimpanan lokal lisensi (key, token offline, kunci publik server, jam terakhir aplikasi dibuka)."""
from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any

from utils.fs_security import restrict_file

log = logging.getLogger(__name__)


class LicenseStore:
    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> dict[str, Any]:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def save(self, data: dict[str, Any]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self._path.parent, prefix=".license-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh)
            os.replace(tmp, self._path)  # atomik
        except OSError:
            log.exception("gagal menyimpan lisensi")
            try:
                os.unlink(tmp)
            except OSError:
                pass
            return
        restrict_file(self._path)

    def update(self, **fields: Any) -> dict[str, Any]:
        data = self.load()
        data.update(fields)
        self.save(data)
        return data

    def clear(self) -> None:
        try:
            self._path.unlink()
        except OSError:
            pass
