# PHASE 16 FEATURE MATRIX

**Tanggal:** 2026-11-25
**Dasar:** pembacaan kode, bukan eksekusi. Status implementasi tidak sama dengan "sudah diuji".
**Kolom Test:** nama file test yang ada di `tests/`. Semua **NOT_RUN** pada Phase 16 (test ditunda per arahan).
**Kolom Hardware:** semua **NOT_TESTED**. Tidak ada perangkat fisik yang tersedia.

Legenda status: IMPLEMENTED · PARTIALLY_IMPLEMENTED · MOCK_ONLY · UI_ONLY · NOT_IMPLEMENTED · BROKEN · NOT_TESTED

---

## 1. Fondasi

| Fitur | Status | Bukti / catatan | Test (ada, NOT_RUN) |
|---|---|---|---|
| Bootstrap, DI container, EventBus | IMPLEMENTED | `app/bootstrap.py`, `dependency_container.py`, `event_bus.py` | `test_foundation`, `test_integration` |
| Settings (JSON atomik, validasi) | IMPLEMENTED | B-02 ditemukan (crash pada tipe salah), diperbaiki di Phase 16 | `test_foundation` |
| Logging + redaksi + operation ID | IMPLEMENTED | `services/logging_service.py`, `utils/redaction.py` | `test_security_sensitive_data` |
| Database (migrasi, backup, recovery) | IMPLEMENTED | `database/database.py` | `test_security_database` |
| Crash log + permission privat | IMPLEMENTED | `app/application.py`, `utils/fs_security.py` (Windows `icacls`, POSIX `chmod`) | `test_security_regression` |

## 2. Perangkat dan hardware

| Fitur | Status | Bukti / catatan | Test |
|---|---|---|---|
| Deteksi ADB / Fastboot / USB / COM (read-only) | IMPLEMENTED | `core/devices/device_manager.py`, `core/android/*` | `test_device_manager` |
| Device Monitor (QThread, polling) | IMPLEMENTED | `workers/device_worker.py`; B-06 diperbaiki | tidak ada test khusus |
| Dashboard (overview, kartu perangkat, aktivitas) | IMPLEMENTED | Data nyata dari scan, bukan mock | tidak ada test GUI |
| Hardware Simulator (ADB/Fastboot/MTK) | MOCK_ONLY | Berlabel `SIMULATED`; **tidak terhubung** ke `DeviceManager` maupun UI, hanya dipakai test | `test_security_device_discovery_adb`, `..._fastboot`, `..._usb` |
| `HardwareAdapter` (simulated/real) | PARTIALLY_IMPLEMENTED | Backend real mengembalikan daftar kosong jika gagal (kini dilog); MTK real selalu `[]` | sama dengan di atas |
| Device Profiles (model, deteksi, penyimpanan) | PARTIALLY_IMPLEMENTED | `profile.py`, `discovery.py`, `DeviceProfileRepository` ada, **tidak ada pemanggil di kode produksi dan tidak ada UI** | `test_security_device_profile` |
| Hasil uji kompatibilitas perangkat (persistensi) | PARTIALLY_IMPLEMENTED | `CompatibilityRepository` terdaftar di DI, **tidak ada pemanggil produksi dan tidak ada UI** | `test_security_compatibility` |

## 3. Alat Android

| Fitur | Status | Bukti / catatan | Test |
|---|---|---|---|
| ADB read-only (info, logcat, screenshot, pull, reconnect) | IMPLEMENTED | `core/android/adb_manager.py`, `ui/pages/adb_tools.py` | `test_security_subprocess` |
| ADB guarded (shell, install, uninstall, push, reboot) | IMPLEMENTED | Hanya Hardware Mode + konfirmasi; hardware NOT_TESTED | `test_security_subprocess`, `test_validators` |
| Fastboot info / getvar / verifikasi pra-flash | IMPLEMENTED | `core/android/fastboot_manager.py` | `test_security_subprocess` |
| Fastboot flash / boot / reboot | IMPLEMENTED | Guarded; partisi kritis diblok; hardware NOT_TESTED | `test_security_regression` |
| Bootloader unlock / bypass proteksi | NOT_IMPLEMENTED | Sengaja tidak ada | n/a |

## 4. MediaTek

| Fitur | Status | Bukti / catatan | Test |
|---|---|---|---|
| Parser scatter (format modern) | IMPLEMENTED | B-01 (path traversal) ditemukan, diperbaiki di Phase 16. Format legacy ditolak dengan pesan jelas | `test_scatter_parser` |
| Validasi rencana flash (`validate_plan`) | IMPLEMENTED | Partisi kritis/high-risk, ukuran, konfirmasi | `test_flash_engine` |
| Validasi file DA / AUTH / Preloader | IMPLEMENTED | Hanya cek file + SHA256; kompatibilitas chipset tidak bisa diverifikasi tanpa perangkat | `test_flash_engine` |
| Engine flash simulasi (`MockFlashEngine`) | MOCK_ONLY | Berlabel `[MOCK]` di setiap pesan dan di UI | `test_flash_engine`, `test_integration` |
| Engine flash hardware (`BackendFlashEngine` + `MTKFlashAdapter`) | PARTIALLY_IMPLEMENTED | Orkestrasi ada (`core/mtk/hardware_engine.py`: deteksi, cek chipset harus dilaporkan perangkat dan sama dengan scatter, DA, tulis, verifikasi, cancel, Format All ditolak). **Backend mtkclient yang nyata belum ada**: tidak ada binding, `INTEGRATED = False`, adapter tetap terkunci dan menolak dengan `E3003` (K-01) | `test_mtk_hardware_engine` (backend palsu, NOT_RUN) |
| Pipeline view (8 tahap) | IMPLEMENTED | Hanya digerakkan oleh engine mock | `test_flash_engine` |
| Halaman MTK Flasher | PARTIALLY_IMPLEMENTED | UI lengkap; jalur nyata berakhir di adapter yang belum ada (B-07 diperbaiki: Start nonaktif dan sesi tidak dibuat bila adapter tidak tersedia; belum diuji di GUI). Tidak terhubung ke Device Profiles (picker port hanya informasional) | tidak ada test GUI |
| Preset MTK | IMPLEMENTED | Konfigurasi saja; file divalidasi ulang saat dimuat | `test_services` |

## 5. Firmware dan packaging

| Fitur | Status | Bukti / catatan | Test |
|---|---|---|---|
| Firmware Analyzer (folder / ZIP / .nfb) | IMPLEMENTED | `core/firmware/analyzer.py` (baca via static scan saja) | `test_firmware_analyzer` |
| Integrity scanner + ekspor JSON/HTML | IMPLEMENTED | `core/firmware/integrity.py` | `test_firmware_analyzer` |
| Compatibility checker firmware | IMPLEMENTED | Heuristik atas fakta yang diisi pengguna; tidak menebak | `test_firmware_analyzer` |
| Firmware Comparator | IMPLEMENTED | B-08 diperbaiki | `test_firmware_analyzer` |
| Bundle Creator (.nfb / .zip) | IMPLEMENTED | Progress byte-akurat, validasi otomatis, temp file dibersihkan | `test_bundle_creator`, `test_security_archive` |
| Validasi bundle yang sudah ada | IMPLEMENTED | `archive_validator.py` | `test_bundle_creator` |
| Format FTF / ZIP recovery-flashable | NOT_IMPLEMENTED | Sengaja; ada pesan di UI dan error `E1007` | n/a |
| Handoff Analyzer → Bundle Creator | NOT_IMPLEMENTED | Tidak ada pemindahan data antar halaman; hanya lewat file (.nfb dapat dianalisis) | n/a |

## 6. Operasional

| Fitur | Status | Bukti / catatan | Test |
|---|---|---|---|
| Task Manager (cancel, pause, resume, retry, ekspor log, riwayat) | IMPLEMENTED | B-03/B-04 diperbaiki. Cancel bersifat kooperatif (lihat K-04) | `test_services` |
| Sessions (daftar + detail) | PARTIALLY_IMPLEMENTED | `resolve_inspection` hanya di repository dan test, **tidak ada jalur UI** (K-03) | `test_security_database` |
| Diagnostics (scan sistem, ekspor JSON) | IMPLEMENTED | "Open Device Manager" hanya Windows | `test_services` |
| Smart Recovery Assistant | IMPLEMENTED | Berbasis aturan, hanya menyarankan | `test_services` |
| Logs (viewer + console) | IMPLEMENTED | B-13 diperbaiki untuk non-Windows | tidak ada test GUI |
| Settings (tema, mode, jalur tool, poll interval) | IMPLEMENTED | Hardware Mode hanya butuh salah satu tool ditemukan (K-11) | `test_foundation` |
| Plugins (temukan, aktifkan, grant, aktivasi) | PARTIALLY_IMPLEMENTED | Kapabilitas tidak ditegakkan saat runtime; `ui.page` tidak punya implementasi; `dependencies` tidak diperiksa (K-02) | `test_services` |
| Navigasi / pencarian sidebar | IMPLEMENTED | `ui/navigation.py` | `test_navigation` |
| Packaging aplikasi (PyInstaller spec, `build.ps1`) | NOT_TESTED | File ada; build tidak dijalankan | n/a |

---

## 7. Ringkasan jumlah

| Status | Jumlah baris |
|---|---|
| IMPLEMENTED | 29 |
| PARTIALLY_IMPLEMENTED | 7 |
| MOCK_ONLY | 2 |
| NOT_IMPLEMENTED | 3 (2 disengaja: bootloader unlock dan FTF; 1 belum dibuat: handoff Analyzer ke Bundle) |
| UI_ONLY | 0 |
| BROKEN | 0 (bug yang ditemukan sudah diperbaiki di kode, belum diverifikasi lewat test) |
| NOT_TESTED (baris) | 1 (packaging aplikasi) |
| Total baris | 42 |

Selain itu, seluruh validasi hardware, GUI, Linux, dan packaging berstatus NOT_TESTED di semua baris di atas.
