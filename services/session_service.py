"""Operation sessions (e.g. 'Session #20261124-001')."""
from __future__ import annotations

import threading
from datetime import datetime

from database.repositories.repos import SessionRepository


class SessionService:
    def __init__(self, repo: SessionRepository) -> None:
        self._repo = repo
        self._lock = threading.Lock()      # next_id + create must be one step, or two callers get the same id

    def start(self, mode: str, device: dict, firmware_source: str, partitions: list[str], simulated: bool) -> str:
        with self._lock:
            sid = self._repo.next_id(datetime.now().strftime("%Y%m%d"))
            self._repo.create(sid, mode, device, firmware_source, partitions, simulated)
        return sid

    def finish(self, sid: str, result: str, logs: list[str]) -> None:
        self._repo.finish(sid, result, "\n".join(logs))

    def reconcile_interrupted(self) -> list[str]:
        return self._repo.mark_interrupted()

    def list(self):
        return self._repo.list()

    def get(self, sid: str):
        return self._repo.get(sid)
