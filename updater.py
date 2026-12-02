#!/usr/bin/env python3
"""
updater.py - Auto-Update Script for Nexus Flash Studio
Dengan arsitektur Two-Process Approach untuk menghindari file locking OS.

FITUR:
- Menunggu proses Main App benar-benar mati
- Membersihkan __pycache__ dan .pyc files
- Menimpa file lama dengan file baru (overwrite)
- Request Admin Rights (UAC) hanya ketika butuh
- Me-restart aplikasi dengan benar (sys.exit setelah POpen)
- Exception handling komprehensif untuk mencegah dialog error kosong
"""

import os
import sys
import time
import subprocess
import shutil
import ctypes
import glob
import hashlib
import traceback
from pathlib import Path

# Setup logging KE FILE SEKARANG (crusial sebelum ada GUI/EXE error)
log_dir = Path.home() / ".nexus_flash_studio" / "logs"
log_dir.mkdir(parents=True, exist_ok=True)
log_file = log_dir / "updater.log"

logging.basicConfig(
    level=logging.DEBUG,
    format="[%(asctime)s] [%(levelname)s] [%(threadName)s] %(message)s",
    handlers=[
        logging.FileHandler(log_file, encoding="utf-8", mode="a"),
        logging.StreamHandler(sys.stderr)
    )
log = logging.getLogger(__name__)


# Custom exception class yang informatif
class UpdaterError(Exception):
    """Custom exception untuk updater dengan kode error dan exit code"""
    def __init__(self, code, message, exit_code=1):
        self.code = code
        self.exit_code = exit_code
        super().__init__(f"[{code}] {message}")


# Fungsi bantuan: tampilkan error dialog yang TETEP punya pesan
def show_error(title, message):
    """Menampilkan dialog error dengan handle kasus pesan kosong"""
    # Handle kasus pesan kosong/None
    if not message or str(message).strip() == "":
        message = "Terjadi kesalahan yang tidak diketahui."
        message += "\nLihat file log untuk detail lengkap: " + str(log_file)
    
    # Escape karakter special yang bisa error di display
    message = str(message).replace("&", "\\&").replace("<", "&lt;").replace(">", "&gt;")
    
    # Try tampilkan dialog (jika QApplication tersedia)
    try:
        from PySide6.QtWidgets import QMessageBox
        from PySide6.QtCore import Qt
        
        app = QApplication.instance()
        if app is not None:
            msg_box = QMessageBox()
            msg_box.setWindowTitle(title)
            msg_box.setText(message)
            msg_box.setIcon(QMessageBox.Critical)
            msg_box.setStandardButtons(QMessageBox.Ok)
            msg_box.setWindowFlags(msg_box.windowFlags() | Qt.WindowStaysOnTopHint)
            msg_box.exec()
            return True
    except Exception:
        pass  # Jika GUI error, fallback ke stderr
    
    # Fallback: cetak ke stderr
    print(f"[{title}] {message}", file=sys.stderr)
    return False


def get_app_info():
    """
    Resolve path executable dan folder instalasi dengan aman.
    Prioritas: PyInstaller frozen > Normal Python > Development
    """
    if getattr(sys, 'frozen', False):
        if hasattr(sys, '_MEIPASS'):
            install_dir = sys._MEIPASS  # Folder temp PyInstaller
        else:
            install_dir = os.path.dirname(sys.executable)
        exe_path = sys.executable
    else:
        install_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
        exe_path = os.path.abspath(sys.argv[0])
    return exe_path, install_dir


def is_process_running(process_name):
    """Cek apakah proses main app masih hidup di Windows via tasklist"""
    try:
        result = subprocess.run(
            ['tasklist', '/FI', f'IMAGE eq {process_name}', '/FO', 'LIST'],
            capture_output=True, text=True, timeout=5
        )
        return process_name in result.stdout
    except Exception:
        return False


def clear_python_cache(install_dir):
    """
    SAMPELAS: Bersihkan __pycache__ dan .pyc files.
    INI KRUSIAL agar proses baru membaca kode terbaru, bukan bytecode lama.
    Setiap kegagalan log ke file, tidak biarkan kotak error kosong.
    """
    cleaned = []
    
    # 1. Hapus __pycache__ directories secara rekursif
    for pycache in glob.glob(os.path.join(install_dir, '**', '__pycache__'), recursive=True):
        try:
            shutil.rmtree(pycache)
            cleaned.append(f"✓ Removed: {pycache}")
            log.info(f"Removed pycache: {pycache}")
        except Exception as e:
            cleaned.append(f"✗ Gagal: {pycache} - {e}")
            log.error(f"Failed to remove pycache {pycache}: {e}", exc_info=True)
    
    # 2. Hapus .pyc files secara rekursif
    for pyc in glob.glob(os.path.join(install_dir, '**', '*.pyc'), recursive=True):
        try:
            os.remove(pyc)
            cleaned.append(f"✓ Removed: {pyc}")
            log.info(f"Removed pyc: {pyc}")
        except Exception as e:
            cleaned.append(f"✗ Gagal: {pyc} - {e}")
            log.error(f"Failed to remove pyc {pyc}: {e}", exc_info=True)
    
    return cleaned


def wait_for_main_to_die(main_process="NexusFlashStudio.exe", timeout=30):
    """
    TUNGGU hingga Main App benar-benar mati.
    Loop cek setiap 1 detik maksimal timeout detik.
    Fungsi ini KUNCI utamanya agar file lama bisa ditimpa.
    """
    log.info(f"Menunggu proses {main_process} berhenti...")
    
    waited = 0
    while waited < timeout:
        if not is_process_running(main_process):
            log.info("Proses Main App sudah mati.")
            return True
        
        time.sleep(1)
        waited += 1
    
    log.warning("Timeout menunggu proses berhenti (max 30 detik)!")
    return False


def request_admin_rights(install_dir):
    """
    Minta Hak Admin (UAC) hanya ketika butuh.
    Hanya aktif jika aplikasi diinstall di Program Files.
    Setiap kegagalan log ke file dan tampilkan pesan ke user.
    """
    needs_admin = (
        install_dir.startswith(r"C:\Program Files") or
        install_dir.startswith(r"C:\Program Files (x86)")
    )
    
    if not needs_admin:
        log.info("Tidak perlu Admin rights - instalasi di luar Program Files")
        return True
    
    if ctypes.windll.shell32.IsUserAnAdmin():
        log.info("Sudah punya Admin rights")
        return True
    
    # Request Admin via UAC prompt
    log.info("Meminta hak Administrator untuk penimpaan file...")
    
    try:
        result = ctypes.windll.shell32.ShellExecuteW(
            None, "runas",      # "runas" = minta Admin di UAC
            sys.executable,
            __file__,           # File updater.py yang sama
            None,
            1                   # SW_SHOWNORMAL
        )
        
        # Return value > 32 = User sudah mengklik Yes di UAC
        if result > 32:
            log.info("Admin rights dipertankan - Exit proses ini")
            sys.exit(0)  # KRUSIAL: Exit agar process baru yg di-minta Admin yang lanjut
        else:
            log.error("Gagal minta Admin rights - pengguna mungkin menutup dialog")
            show_error("Akses Ditolak", "Aplikasi butuh hak Administrator untuk menimpa file di Program Files.")
            sys.exit(1)
    except Exception as e:
        log.error(f"Error saat minta Admin: {e}", exc_info=True)
        show_error("Error Sistem", f"Gagal minta hak Administrator:\n{str(e)}")
        sys.exit(1)


def validate_update_file(filepath):
    """
    Validasi file update SEBELUM dieksekusi.
    Mencegah error di runtime (file corrupt, ukuran salah, dll).
    """
    errors = []
    
    # 1. Cek file ada
    if not os.path.exists(filepath):
        errors.append("File update tidak ditemukan")
        log.error("Update file not found: %s", filepath)
    
    # 2. Cek ukuran minimal ( minimal 1KB )
    try:
        size = os.path.getsize(filepath)
        if size < 1024:
            errors.append("File update terlalu kecil (kurup kemungkinan)")
            log.warning("Update file too small: %d bytes", size)
    except OSError as e:
        errors.append("Tidak bisa membaca ukuran file: " + str(e))
        log.error("Cannot read file size: %s", e)
    
    # 3. Validasi checksum SHA256 (jika ada file .sha256 berserta)
    sha256_file = filepath + ".sha256"
    if os.path.exists(sha256_file):
        try:
            with open(sha256_file, 'r') as f:
                expected_hash = f.read().strip()
            
            sha256_obj = hashlib.sha256()
            with open(filepath, 'rb') as f:
                for chunk in iter(lambda: f.read(8192), b""):
                    sha256_obj.update(chunk)
            actual_hash = sha256_obj.hexdigest()
            
            if actual_hash != expected_hash:
                errors.append("Checksum mismatch - file kemungkinan corrupt/damaged")
                log.error("Checksum mismatch: expected=%s, actual=%s", expected_hash, actual_hash)
            else:
                log.info("Checksum valid: %s", actual_hash)
        except Exception as e:
            log.warning("Checksum validation error (optional, skip): %s", e)
    
    # 4. Cek versi (jika ada file VERSION di dalam archive - opsional)
    
    if errors:
        return False, "; ".join(errors)
    
    return True, "Valid"


def perform_update(new_update_path, install_dir):
    """
    Lakukan proses update lengkap dengan exception handling komprehensif.
    Setiap kegagalan log ke file dan tampilkan pesan user-friendly.
    """
    log.info("Mulai proses Auto-Update Nexus Flash Studio")
    
    # 1. Request Admin jika butuh (Program Files)
    try:
        request_admin_rights(install_dir)
    except Exception as e:
        log.critical("Gagal request Admin: %s", e, exc_info=True)
        show_error("Error Kritis", f"Gagal meminta hak Administrator:\n{str(e)}")
        sys.exit(1)
    
    # 2. Tunggu Main App mati (wajib!)
    if not wait_for_main_to_die():
        log.error("Gagal: Main app masih running setelah timeout")
        show_error("Gagal Update", "Tidak bisa memproses update: aplikasi utama masih running.")
        sys.exit(1)
    
    # 3. Clear Python Cache (sangat krusial!)
    log.info("Membersihkan __pycache__ dan .pyc...")
    try:
        cache_results = clear_python_cache(install_dir)
        for msg in cache_results:
            log.info(msg)
    except Exception as e:
        log.error("Gagal membersihkan cache: %s", e, exc_info=True)
        # Lanjutkan meski cache clear gagal, bukan crash fatal
    
    # 4. Overwrite file lama dengan baru
    log.info("Menimpa file lama dengan update dari: %s", new_update_path)
    try:
        if os.path.isfile(new_update_path):
            # Validasi file sebelum overwrite
            valid, validation_msg = validate_update_file(new_update_path)
            if not valid:
                show_error("File Tidak Valid", validation_msg)
                sys.exit(1)
            
            # Copy file update ke install dir (menimpa exe lama)
            shutil.copy2(new_update_path, os.path.join(install_dir, "NexusFlashStudio.exe"))
            log.info("File berhasil ditimpa")
            show_info("Sukses", "File aplikasi berhasil diperbarui.")
        else:
            show_error("File Tidak Ditemukan", "File update target tidak ditemukan.")
            sys.exit(1)
    except PermissionError as e:
        log.error("Permission error saat menimpa file: %s", e, exc_info=True)
        show_error("Akses Ditolak", "Tidak bisa menimpa file: kemungkinan file sedang dibuka oleh proses lain atau butuh Admin rights.")
        sys.exit(1)
    except shutil.Error as e:
        log.error("Shutil error saat menimpa file: %s", e, exc_info=True)
        show_error("Error File", "Gagal menimpa file: kemungkinan file sedang dikunci oleh sistem.")
        sys.exit(1)
    except Exception as e:
        log.error("Unexpected error saat menimpa file: %s", e, exc_info=True)
        show_error("Error Tidak Terduga", f"Gagal menimpa file:\n{str(e)}")
        # Jangan exit crash, biarkan aplikasi tetap running di versi lama
        # sys.exit(1)  # Dihapus: biarkan aplikasi tetap running
    
    # 5. Restart Main App baru
    log.info("Menjalankan Main App versi baru...")
    
    python_exe = sys.executable
    main_app = os.path.join(install_dir, "NexusFlashStudio.exe")
    
    # Jalankan process baru
    try:
        new_process = subprocess.Popen(
            [python_exe, main_app],
            creationflags=subprocess.CREATE_NEW_CONSOLE
            if not getattr(sys, 'frozen', False) else 0
        )
        log.info("New process started: PID %d", new_process.pid)
    except Exception as e:
        log.error("Gagal memulai process baru: %s", e, exc_info=True)
        show_error("Error Restart", f"Gagal memulai aplikasi baru:\n{str(e)}")
        # Biarkan aplikasi tetap running di versi lama rather than crash
        sys.exit(1)
    
    # 6. SANGAT KRUSIAL: Exit proses ini SEKARANG
    # Tanpa ini, keduanya (lama + baru) akan running bersamaan
    # Keduanya akan membaca file executable YANG SAMA (lama)
    log.info("Keluar proses updater - Proses baru akan membaca file baru")
    sys.exit(0)


def main():
    print("[INFO] Memulai proses Auto-Update Nexus Flash Studio...")
    
    # Log info startup
    log.info("Auto-Update process started")
    
    # Contoh: Path ke file update yang sudah didownload
    # new_update = r"C:\Users\...\Downloads\NexusFlashStudio_1.0.1.exe"
    # perform_update(new_update, install_dir)
    
    # Untuk demonstrasi, simulate update dengan file lokal jika ada
    install_dir = get_app_info()[1]
    update_file = os.path.join(install_dir, "update_temp.exe")
    if os.path.exists(update_file):
        log.info("Ditemukan file update sementara: %s", update_file)
        try:
            perform_update(update_file, install_dir)
        except Exception as e:
            log.critical("Update process failed: %s", e, exc_info=True)
            show_error("Update Gagal", f"Proses update gagal:\n{str(e)}")
            # Jangan exit dengan code error yang membuat user bingung
            # Hanya exit jika sudah pasti update gagal total
            sys.exit(1)
    else:
        log.info("Tidak ada file update sementara di direktori install")
        print("[INFO] Tidak ada file update sementara di direktori instalasi.")
        print("[INFO] Jalankan update manually dari situs resmi.")
        # Tidak ada file update, tapi jangan exit dengan error code yang membingungkan
        # sys.exit(0)  # Commented: biarkan bisa menjalankan aplikasi lama


if __name__ == "__main__":
    main()