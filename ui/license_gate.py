"""Gerbang lisensi saat start-up (Qt). Dipanggil dari app/application.py sebelum MainWindow dibuat."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from config.constants import APP_VERSION, LICENSE_API_BASE_URL, LICENSE_API_FALLBACK_URLS, LICENSE_PUBLIC_KEY_B64
from config.settings import AppPaths
from core.licensing.client import LicenseManager, LicenseState
from core.licensing.fingerprint import get_device_fingerprint
from core.licensing.store import LicenseStore

log = logging.getLogger(__name__)


class ActivationDialog(QDialog):
    def __init__(self, manager: LicenseManager, first_message: str = "") -> None:
        super().__init__()
        self._manager = manager
        self.state: LicenseState | None = None
        self.setWindowTitle("Aktivasi Nexus Flash Studio")
        self.setMinimumWidth(440)

        self._info = QLabel(first_message or "Masukkan license key Anda untuk mengaktifkan aplikasi.")
        self._info.setWordWrap(True)
        self._key = QLineEdit()
        self._key.setPlaceholderText("XXXX-XXXX-XXXX-XXXX")
        self._key.returnPressed.connect(self._activate)
        self._btn_ok = QPushButton("Aktifkan")
        self._btn_ok.setDefault(True)
        self._btn_ok.clicked.connect(self._activate)
        btn_quit = QPushButton("Keluar")
        btn_quit.clicked.connect(self.reject)

        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(btn_quit)
        row.addWidget(self._btn_ok)
        lay = QVBoxLayout(self)
        lay.addWidget(self._info)
        lay.addWidget(self._key)
        lay.addLayout(row)

    def _activate(self) -> None:
        self._btn_ok.setEnabled(False)
        self._info.setText("Menghubungi server...")
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        QApplication.processEvents()
        try:
            state = self._manager.activate(self._key.text())
        finally:
            QApplication.restoreOverrideCursor()
            self._btn_ok.setEnabled(True)
        if state.ok:
            self.state = state
            self.accept()
        else:
            self._info.setText(state.message or "Aktivasi gagal.")


def build_manager(paths: AppPaths) -> LicenseManager:
    return LicenseManager(
        store=LicenseStore(paths.config_dir / "license.json"),
        base_url=LICENSE_API_BASE_URL,
        fingerprint=get_device_fingerprint(),
        app_version=APP_VERSION,
        pinned_public_key_b64=LICENSE_PUBLIC_KEY_B64,
        fallback_urls=LICENSE_API_FALLBACK_URLS,
    )


def ensure_licensed(paths: AppPaths) -> LicenseState | None:
    """Mengembalikan LicenseState yang sah, atau None bila pengguna membatalkan / lisensi tidak sah."""
    manager = build_manager(paths)
    state = manager.check()
    if state.ok:
        if state.status.value == "valid_offline":
            log.warning("berjalan dengan token offline sampai %s", state.offline_until)
        return state

    # Lisensi ditolak server -> key tersimpan tidak berguna lagi; minta key baru.
    message = state.message
    if state.code in ("network", "offline_invalid", "no_token", "clock", "bad_config", "bad_signature"):
        # Masalah koneksi/konfigurasi: tetap tampilkan dialog supaya pengguna bisa mencoba lagi atau keluar.
        pass
    dlg = ActivationDialog(manager, message)
    if dlg.exec() == QDialog.DialogCode.Accepted and dlg.state and dlg.state.ok:
        return dlg.state
    QMessageBox.information(None, "Nexus Flash Studio", "Aplikasi memerlukan lisensi yang aktif untuk dijalankan.")
    return None
