"""Background update download + verify (QThread). Only runs when a SHA256 is given; never launches anything
unverified. See core/update/update_installer.py for the actual download/verify/launch logic."""
from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from core.update.update_installer import DownloadError, download_installer

log = logging.getLogger(__name__)


class UpdateDownloadThread(QThread):
    finished_download = Signal(object, str)     # (Path | None, error message, empty on success)

    def __init__(self, url: str, sha256: str, parent=None) -> None:
        super().__init__(parent)
        self.url, self.sha256 = url, sha256

    def run(self) -> None:
        try:
            path: Path | None = download_installer(self.url, self.sha256)
        except DownloadError as exc:
            log.warning("Update download failed: %s", exc)
            self.finished_download.emit(None, str(exc))
            return
        except Exception as exc:                # a worker thread must never die silently
            log.exception("Update download crashed")
            self.finished_download.emit(None, str(exc))
            return
        self.finished_download.emit(path, "")
