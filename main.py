"""Nexus Flash Studio entry point. Keep this file thin."""
from __future__ import annotations

import sys
from pathlib import Path

if __name__ == "__main__":
    from app.application import run

    # === AUTOMATIC UPDATE CHECK ===
    # Cek versi saat startup dan mulai updater jika ada update baru
    import os
    import subprocess

    # Baca versi current dari VERSION.txt (akan dibuat di langkah selanjutnya)
    version_file = Path(__file__).parent / "VERSION.txt"
    current_version = "0.1.0"  # default fallback
    if version_file.exists():
        with open(version_file, "r") as f:
            current_version = f.read().strip()

    # Simulasi: Cek versi latest (dalam implementasi nyari, ini dari API/server)
    # Untuk demonstrasi, kita beri tahu ada update jika current < 0.1.1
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
    # NOTE: baris di atas tidak akan pernah tercapai jika ada update,
    # karena sys.exit() di atas akan menghentikan program sebelum mencapai baris ini.
    # Namun untuk kepatutan dan static analysis, baris ini tetap dijaga.