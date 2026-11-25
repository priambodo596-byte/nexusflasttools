"""Background device monitor (QThread). Detection only; never writes to devices."""
from __future__ import annotations

import logging
import threading

from PySide6.QtCore import QThread, Signal

from core.devices.device_manager import DeviceManager, ScanSummary

log = logging.getLogger(__name__)


class DeviceMonitorThread(QThread):
    scanned = Signal(object)          # ScanSummary
    failed = Signal(str)

    def __init__(self, manager: DeviceManager, interval_ms: int) -> None:
        super().__init__()
        self._manager = manager
        self._interval = max(250, interval_ms) / 1000.0
        self._stop_evt = threading.Event()
        self._wake = threading.Event()

    def set_interval(self, interval_ms: int) -> None:
        self._interval = max(250, interval_ms) / 1000.0

    def request_scan(self) -> None:
        self._wake.set()

    def stop(self, timeout_ms: int = 5000) -> None:
        self._stop_evt.set()
        self._wake.set()
        if not self.wait(timeout_ms):
            log.warning("Device monitor did not stop in time")

    def run(self) -> None:
        while not self._stop_evt.is_set():
            try:
                summary: ScanSummary = self._manager.scan()
                self.scanned.emit(summary)
            except Exception as exc:
                log.exception("Device scan failed")
                self.failed.emit(str(exc))
            self._wake.wait(self._interval)
            self._wake.clear()
