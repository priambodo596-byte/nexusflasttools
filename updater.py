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
"""

import os
import sys
import time
import subprocess
import shutil
import ctypes
import glob
from pathlib import Path


def get_app_info():
    """
    Resolve path executable dan folder instalasi dengan aman.
    
    Prioritas:
    1. PyInstaller frozen (sys._MEIPASS) - folder temp PyInstaller
    2. Normal Python (sys.executable + dirname)
    3. Development (sys.argv[0] + dirname)
    """
    if getattr(sys, 'frozen', False):
        # PyInstaller Bundle
        if hasattr(sys, '_MEIPASS'):
            install_dir = sys._MEIPASS  # Folder temp PyInstaller
        else:
            install_dir = os.path.dirname(sys.executable)
        exe_path = sys.executable
    else:
        # Development Mode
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
    """
    cleaned = []
    
    # 1. Hapus __pycache__ directories secara rekursif
    for pycache in glob.glob(os.path.join(install_dir, '**', '__pycache__'), recursive=True):
        try:
            shutil.rmtree(pycache)
            cleaned.append(f"✓ Removed: {pycache}")
        except Exception as e:
            cleaned.append(f"✗ Gagal: {pycache} - {e}")
    
    # 2. Hapus .pyc files secara rekursif
    for pyc in glob.glob(os.path.join(install_dir, '**', '*.pyc'), recursive=True):
        try:
            os.remove(pyc)
            cleaned.append(f"✓ Removed: {pyc}")
        except Exception as e:
            cleaned.append(f"✗ Gagal: {pyc} - {e}")
    
    return cleaned


def wait_for_main_to_die(main_process="NexusFlashStudio.exe", timeout=30):
    """
    TUNGGU hingga Main App benar-benar mati.
    
    Loop cek setiap 1 detik maksimal timeout detik.
    Fungsi ini KUNCI utamanya agar file lama bisa ditimpa.
    """
    print(f"[Updater] Menunggu proses {main_process} berhenti...")
    
    waited = 0
    while waited < timeout:
        if not is_process_running(main_process):
            print("[Updater] Proses Main App sudah mati.")
            return True
        
        time.sleep(1)
        waited += 1
    
    print("[Updater] ⚠️ Timeout menunggu proses berhenti (max 30 detik)!")
    return False


def request_admin_rights(install_dir):
    """
    Minta Hak Admin (UAC) hanya ketika butuh.
    Hanya aktif jika aplikasi diinstall di Program Files.
    """
    needs_admin = (
        install_dir.startswith(r"C:\Program Files") or
        install_dir.startswith(r"C:\Program Files (x86)")
    )
    
    if not needs_admin:
        return True  # Bisa lanjut tanpa Admin
    
    if ctypes.windll.shell32.IsUserAnAdmin():
        return True  # Sudah punya Admin
    
    # Request Admin via UAC prompt
    print("[Updater] Meminta hak Administrator untuk penimpaan file...")
    
    result = ctypes.windll.shell32.ShellExecuteW(
        None, "runas",      # "runas" = minta Admin di UAC
        sys.executable,
        __file__,           # File updater.py yang sama
        None,
        1                   # SW_SHOWNORMAL
    )
    
    # Return value > 32 = User sudah mengklik Yes di UAC
    if result > 32:
        print("[Updater] Admin rights dipertankan - Exit proses ini")
        sys.exit(0)  # KRUSIAL: Exit agar process baru yg di-minta Admin yang lanjut
    
    return False


def perform_update(new_update_path, install_dir):
    """
    Lakukan proses update lengkap:
    1. Tunggu Main App mati
    2. Clear Python Cache  
    3. Overwrite file lama
    4. Restart Main App baru
    """
    print("=" * 50)
    print("Nexus Flash Studio Auto-Update")
    print("=" * 50)
    
    exe_path, install_dir = get_app_info()
    print(f"[Updater] Executable: {exe_path}")
    print(f"[Updater] Install Dir: {install_dir}")
    
    # 1. Request Admin jika butuh (Program Files)
    request_admin_rights(install_dir)
    
    # 2. Tunggu Main App mati (wajib!)
    if not wait_for_main_to_die():
        print("[Updater] Gagal: Main app masih running")
        sys.exit(1)
    
    # 3. Clear Python Cache (sangat krusial!)
    print("[Updater] Membersihkan __pycache__ dan .pyc...")
    cache_results = clear_python_cache(install_dir)
    for msg in cache_results:
        print(f"[Updater] {msg}")
    
    # 4. Overwrite file lama dengan baru
    print(f"[Updater] Menimpa file lama dengan update dari: {new_update_path}")
    try:
        if os.path.isfile(new_update_path):
            # Copy file update ke install dir (menimpa exe lama)
            shutil.copy2(new_update_path, os.path.join(install_dir, "NexusFlashStudio.exe"))
            print("[✓] File berhasil ditimpa")
    except Exception as e:
        print(f"[✗] Error menyalin file: {e}")
        sys.exit(1)
    
    # 5. Restart Main App baru
    print("[Updater] Menjalankan Main App versi baru...")
    
    python_exe = sys.executable
    main_app = os.path.join(install_dir, "NexusFlashStudio.exe")
    
    # Jalankan process baru
    new_process = subprocess.Popen(
        [python_exe, main_app],
        creationflags=subprocess.CREATE_NEW_CONSOLE 
        if not getattr(sys, 'frozen', False) else 0
    )
    
    print(f"[✓] New process started: PID {new_process.pid}")
    
    # 6. SANGAT KRUSIAL: Exit proses ini SEKARANG
    # Tanpa ini, keduanya (lama + baru) akan running bersamaan
    # Keduanya akan membaca file executable YANG SAMA (lama)
    print("[✓] Keluar proses updater - Proses baru akan membaca file baru")
    sys.exit(0)


def main():
    print("[INFO] Memulai proses Auto-Update Nexus Flash Studio...")
    
    # Contoh: Path ke file update yang sudah didownload
    # new_update = r"C:\Users\...\Downloads\NexusFlashStudio_1.0.1.exe"
    # perform_update(new_update, install_dir)
    
    # Untuk demonstrasi, simulate update dengan file lokal jika ada
    install_dir = get_app_info()[1]
    update_file = os.path.join(install_dir, "update_temp.exe")
    if os.path.exists(update_file):
        print(f"[INFO] Ditemukan file update sementara: {update_file}")
        perform_update(update_file, install_dir)
    else:
        print("[INFO] Tidak ada file update sementara, keluar.")
        print("[INFO] Jalankan update manually dari server.")


if __name__ == "__main__":
    main()