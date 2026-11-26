"""Background device monitor (QThread). Detection only; never writes to devices."""
from __future__ import annotations

import logging
import threading

from PySide6.QtCore import QThread, Signal

from core.devices.device_manager import DeviceManager, ScanSummary

log = logging.getLogger(__name__)

# A monitor that outlived ``stop()`` (a scan blocked on an ADB/Fastboot subprocess) is parked here until Qt reports
# ``finished``. Without this the Python wrapper could be garbage-collected while the OS thread is still running,
# which makes Qt abort with "QThread: Destroyed while thread is still running".
_ORPHANS: set["DeviceMonitorThread"] = set()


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
        """Ask for a scan as soon as possible. Safe to call while a scan is running: the request is kept."""
        self._wake.set()

    def stop(self, timeout_ms: int = 5000) -> bool:
        """Stop the loop and wait for the thread. Returns True when the thread has finished.

        The loop checks the stop flag between scans, so a scan blocked on an external tool delays the stop by at most
        that tool's own timeout. Nothing is terminated forcibly; if the wait expires the thread is kept alive in
        ``_ORPHANS`` until it ends by itself."""
        self._stop_evt.set()
        self._wake.set()
        if self.wait(timeout_ms):
            return True
        log.warning("Device monitor did not stop within %d ms; it will finish after the running scan", timeout_ms)
        _ORPHANS.add(self)
        self.finished.connect(self._release)
        return False

    def _release(self) -> None:
        _ORPHANS.discard(self)

    def run(self) -> None:
        while not self._stop_evt.is_set():
            # Clear BEFORE scanning: a request_scan() that arrives during the scan stays set, so the wait below
            # returns immediately and the request is not lost.
            self._wake.clear()
            try:
                summary: ScanSummary = self._manager.scan()
                if self._stop_evt.is_set():
                    break
                self.scanned.emit(summary)
            except Exception as exc:
                log.exception("Device scan failed")
                if not self._stop_evt.is_set():
                    self.failed.emit(str(exc))
            self._wake.wait(self._interval)
