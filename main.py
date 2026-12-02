"""Nexus Flash Studio entry point. Keep this file thin."""
from __future__ import annotations

import sys
from pathlib import Path

if __name__ == "__main__":
    # ============================================================
    # 1. EXCEPTION HANDLER SETUP (Baris PERTAMA sebelum code lain)
    # ============================================================
    import logging
    import traceback
    import faulthandler

    # Enable faulthandler untuk crash C-level detection
    faulthandler.enable()

    # Setup logging KE FILE SEBARU (krusial sebelum GUI/dll)
    log_dir = Path.home() / ".nexus_flash_studio" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "application.log"

    logging.basicConfig(
        level=logging.DEBUG,
        format="[%(asctime)s] [%(levelname)s] [%(threadName)s] %(message)s",
        handlers=[
            logging.FileHandler(log_file, encoding="utf-8", mode="a"),
            logging.StreamHandler(sys.stderr)
        ]
    )
    log = logging.getLogger(__name__)
    log.info("Application starting...")

    # Custom exception class yang informatif
    class NexusFlashError(Exception):
        """Base exception untuk Nexus Flash Studio"""
        def __init__(self, code, message, exit_code=1):
            self.code = code
            self.exit_code = exit_code
            super().__init__(f"[{code}] {message}")

    # Global exception handler untuk main thread
    def handle_main_exception(exc_type, exc_value, exc_tb):
        """Handler yang TETAP menampilkan pesan ke user"""
        tb_str = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))

        # Log KE FILE (ALWAYS succeeds, tidak peduli GUI error)
        try:
            log_msg = f"CRITICAL MAIN EXCEPTION:\n{tb_str}\n\n"
            log_msg += f"Lihat log lengkap di: {log_file}\n"
            log.critical(log_msg)
        except Exception:
            pass  # Jika log error, abaikan (sudah ada fallback)

        # Tampilkan dialog ke user (jika QApplication sudah tersedia)
        try:
            from PySide6.QtWidgets import QMessageBox, QApplication
            app = QApplication.instance()
            if app is not None:
                # Handle kasus pesan kosong
                if not exc_value or str(exc_value).strip() == "":
                    exc_value = "Terjadi kesalahan yang tidak diketahui"

                # Escape karakter special agar tidak error display
                msg = str(exc_value).replace("&", "\\&").replace("<", "&lt;").replace(">", "&gt;")

                msg_box = QMessageBox()
                msg_box.setWindowTitle("Aplikasi Telah Berhenti")
                msg_box.setText(msg)
                msg_box.setInformativeText(f"Lihat log di: {log_file}")
                msg_box.setIcon(QMessageBox.Critical)
                msg_box.setStandardButtons(QMessageBox.Ok)
                msg_box.setWindowFlags(msg_box.windowFlags() | Qt.WindowStaysOnTopHint)
                msg_box.exec()
        except Exception:
            # Fallback: cetak ke stderr jika GUI error
            print(f"CRITICAL EXCEPTION: {exc_value}", file=sys.stderr)

    # Pastikan handler terdaftar SEKARANG (baris paling awal)
    sys.excepthook = handle_main_exception

    # 2. STARTUP VALIDASI (sebelum GUI muncul)
    # Deteksi masalah SEBELUM GUI utama muncul
    errors = []

    # Cek Python version
    if sys.version_info < (3, 8):
        errors.append(f"Python 3.8+ required, found {sys.version_info}")

    # Cek dependency utama
    try:
        import PySide6
        import sqlite3
    except ImportError as e:
        errors.append(f"Missing required module: {e}")

    # Jika ada error, tampilkan dialog dan exit SEKARANG
    if errors:
        error_msg = "Aplikasi tidak bisa dimulai:\n\n" + "\n".join(f"• {e}" for e in errors)

        # Coba tampilkan dialog (jika Python masih bisa jalan)
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox
            app = QApplication.instance()
            if app:
                msg = QMessageBox()
                msg.setWindowTitle("Startup Error")
                msg.setText(error_msg)
                msg.setIcon(QMessageBox.Critical)
                msg.setStandardButtons(QMessageBox.Ok)
                msg.exec()
        except Exception:
            print(error_msg, file=sys.stderr)

        sys.exit(1)

    # 3. AUTOMATIC UPDATE CHECK (yang sudah ada)
    # Cek versi saat startup dan mulai updater jika ada update baru
    import subprocess

    # Baca versi current dari VERSION.txt
    version_file = Path(__file__).parent / "VERSION.txt"
    current_version = "0.1.0"  # default fallback
    if version_file.exists():
        with open(version_file, "r") as f:
            current_version = f.read().strip()

    # Simulasi: Cek versi latest (dalam implementasi nyari, ini dari API/server)
    latest_version = "0.1.1"  # Dari version.json atau API remote

    if latest_version > current_version:
        print(f"[Main] Terdapat update: {current_version} -> {latest_version}")

        # Jalankan updater sebagai proses terpisah
        updater_path = Path(__file__).parent / "updater.py"

        # Pastikan menggunakan python yang benar (frozen atau development)
        python_exe = sys.executable

        # Jalankan updater dengan subprocess - CONSINYA: main app akan exit
        subprocess.Popen(
            [python_exe, str(updater_path)],
            creationflags=subprocess.CREATE_NEW_CONSOLE
            if not getattr(sys, 'frozen', False) else 0
        )

        # KRUSIAL: Exit main app segera setelah memulai updater
        # Ini agar updater bisa mengambil kendali dan melakukan restart dengan file baru
        print("[Main] Mentransfer kontrol ke Updater...")
        sys.exit(0)

    # Tidak ada update, lanjutkan normal ke GUI utama
    print(f"[Main] Menjalankan versi {current_version}...")

    # Lanjutkan ke GUI utama (blok ini akan dieksekusi jika tidak ada update)
    from app.application import run

    sys.exit(run(Path(__file__).resolve().parent))