# DEPENDENCY LICENSE AUDIT

**Tanggal:** 2026-11-25  
**Proyek:** Nexus Flash Studio  
**Lisensi proyek:** GPLv3 (lihat `LICENSE`)  
**Catatan:** Penggunaan QFluentWidgets sesuai GPLv3 tidak berarti seluruh proyek otomatis memenuhi GPLv3. Setiap dependency dievaluasi secara individu.

---

## 1. Ringkasan Dependensi

| Dependency | Versi | Lisensi | Sumber | Kondisi Redistribusi | Kompatibilitas GPLv3 |
|------------|-------|---------|--------|----------------------|----------------------|
| PySide6 | >=6.6 | LGPL | https://www.qt.io | Lisensi LGPL, kode sumber tersedia | Kompatibel (LGPL ↔ GPLv3) |
| PySide6-Fluent-Widgets | >=1.5 | GPLv3 | https://github.com/zhiyiYo/PySide6-Fluent-Widgets | GPLv3, source code tersedia | Kompatibel (GPLv3 ↔ GPLv3) |
| platformdirs | >=4.0 | MIT | https://github.com/platformdirs/platformdirs | MIT, permissive | Kompatibel |
| pyserial | >=3.5 | BSD-3-Clause | https://github.com/pyserial/pyserial | BSD-3-Clause, permissive | Kompatibel |
| pyusb | >=1.2 | LGPL | https://github.com/pyusb/pyusb | LGPL, source code tersedia | Kompatibel (LGPL ↔ GPLv3) |
| pytest | >=8.0 | MIT | https://docs.pytest.org | MIT, dev-only | Kompatibel (dev-only) |
| pyinstaller | >=6.0 | GPLv2+ | https://www.pyinstaller.org | GPLv2+, build-only | Kompatibel (build-only) |

---

## 2. Catatan per Dependency

### PySide6 (LGPL)
- Digunakan untuk UI framework (Qt untuk Python).
- LGPL memungkinkan linking statis/dinamis dengan syarat pengguna dapat mengganti library Qt.
- Kompatibel dengan GPLv3 proyek.

### PySide6-Fluent-Widgets (GPLv3)
- Digunakan untuk komponen UI modern (QFluentWidgets).
- Lisensi GPLv3 sama dengan proyek, kompatibel sepenuhnya.
- Source code harus tersedia saat mendistribusikan biner.

### platformdirs (MIT)
- Digunakan untuk menentukan path direktori sesuai platform.
- MIT adalah lisensi permissive, kompatibel dengan GPLv3.

### pyserial (BSD-3-Clause)
- Digunakan untuk enumerasi port COM.
- BSD-3-Clause adalah lisensi permissive, kompatibel dengan GPLv3.

### pyusb (LGPL)
- Digunakan untuk enumerasi USB device (perlu libusb backend).
- LGPL kompatibel dengan GPLv3.

### pytest (MIT)
- Dev dependency untuk testing.
- Tidak termasuk dalam distribusi runtime.

### pyinstaller (GPLv2+)
- Dev dependency untuk build executable.
- Tidak termasuk dalam distribusi runtime.

---

## 3. Dependensi Opsional (tidak diimpor secara default)

| Dependency | Status | Lisensi | Catatan |
|------------|--------|---------|---------|
| mtkclient | Tidak terpasang, komentar dalam requirements.txt | GPLv3 | Hanya untuk integrasi hardware MTK di masa depan, belum digunakan |

---

## 4. Persyaratan Distribusi

Saat mendistribusikan Nexus Flash Studio (biner atau source):

1. Sertakan file `LICENSE` (GPLv3).
2. Sertakan `THIRD_PARTY_LICENSES.md` (lisensi setiap dependency).
3. Sediakan source code atau penawaran tertulis untuk source code (syarat GPLv3).
4. Jika menggunakan PySide6-Fluent-Widgets, sertakan lisensi GPLv3-nya juga.
5. Jangan klaim seluruh proyek otomatis GPLv3 hanya karena satu library menggunakan GPLv3 — evaluasi setiap dependency secara individu.

---

## 5. Referensi

- `LICENSE` — lisensi utama proyek (GPLv3)
- `docs/THIRD_PARTY_LICENSES.md` — teks lengkap lisensi third-party
- `requirements.txt` — daftar dependensi runtime dan dev
