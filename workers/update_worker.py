"""Background update check (QThread). Detection only; never downloads or runs anything."""
from __future__ import annotations

import logging

from PySide6.QtCore import QThread, Signal

from core.update.update_checker import UpdateResult, UpdateStatus, check_for_update

log = logging.getLogger(__name__)


class UpdateCheckThread(QThread):
    finished_check = Signal(object)          # UpdateResult

    def __init__(self, manual: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.manual = manual                 # manual checks also report "up to date" and errors to the user

    def run(self) -> None:
        try:
            result = check_for_update()
        except Exception as exc:             # the checker should not raise; a worker thread must never die silently
            log.exception("Update check crashed")
            result = UpdateResult(UpdateStatus.ERROR, "", error=str(exc))
        if result.status is UpdateStatus.ERROR:
            log.warning("Update check: error - %s", result.error or "unknown error")
        else:
            log.info("Update check: %s (latest=%s)", result.status.value, result.latest or "-")
        self.finished_check.emit(result)
