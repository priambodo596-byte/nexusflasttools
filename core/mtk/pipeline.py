"""Visual flash pipeline model: ordered stages with status, duration, progress and error."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from enum import Enum


class StageStatus(str, Enum):
    PENDING = "Pending"
    RUNNING = "Running"
    DONE = "Done"
    FAILED = "Failed"
    SKIPPED = "Skipped"


STAGE_NAMES = (
    "Device Detection", "Firmware Validation", "Partition Analysis", "Compatibility Check",
    "DA Initialization", "Flash Operation", "Integrity Verification", "Operation Completed",
)


@dataclass
class Stage:
    name: str
    status: StageStatus = StageStatus.PENDING
    progress: float = 0.0
    error: str = ""
    started: float | None = None
    duration: float = 0.0


@dataclass
class FlashPipeline:
    stages: list[Stage] = field(default_factory=lambda: [Stage(n) for n in STAGE_NAMES])
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def _get(self, name: str) -> Stage:
        for s in self.stages:
            if s.name == name:
                return s
        raise KeyError(name)

    def start(self, name: str) -> None:
        with self._lock:
            s = self._get(name)
            s.status, s.started = StageStatus.RUNNING, time.monotonic()

    def update(self, name: str, progress: float) -> None:
        with self._lock:
            self._get(name).progress = max(0.0, min(100.0, progress))

    def finish(self, name: str) -> None:
        with self._lock:
            s = self._get(name)
            s.status, s.progress = StageStatus.DONE, 100.0
            if s.started is not None:
                s.duration = time.monotonic() - s.started

    def fail(self, name: str, error: str) -> None:
        with self._lock:
            s = self._get(name)
            s.status, s.error = StageStatus.FAILED, error
            if s.started is not None:
                s.duration = time.monotonic() - s.started
            for later in self.stages[self.stages.index(s) + 1:]:
                later.status = StageStatus.SKIPPED

    def snapshot(self) -> list[Stage]:
        with self._lock:
            now = time.monotonic()
            return [Stage(s.name, s.status, s.progress, s.error, s.started,
                          s.duration if s.status is not StageStatus.RUNNING or s.started is None
                          else now - s.started) for s in self.stages]
