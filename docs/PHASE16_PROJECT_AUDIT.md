# PHASE 16 PROJECT AUDIT

**Tanggal:** 2026-11-25
**Scope:** Stabilisasi & audit integrasi seluruh project Nexus Flash Studio (hasil Phase 1–15)
**Metode:** pembacaan kode manual + analisis statis berbasis AST (`scripts/phase16_static_audit.py`, parse-only, tidak meng-import atau menjalankan kode project)
**Status test:** **NOT_RUN.** Atas arahan pemilik project, tidak ada test yang dijalankan pada Phase 16. Tidak ada klaim "passed" di dokumen ini.
**Validasi hardware:** **NOT_TESTED.** Tidak ada perangkat fisik yang dipakai.

---

## 1. Ringkasan kondisi project

| Metrik (static scan) | Nilai |
|---|---|
| Modul Python (termasuk `tests/` dan `scripts/`) | 142 |
| Total baris | 12.356 |
| Import internal rusak | 0 |
| Siklus import (semua import / level modul) | 0 / 0 |
| Modul tidak pernah diimpor | 2 (`core.compatibility.repository`, `core.mtk.interfaces`) |
| Fungsi stub | 11 (semua method abstract / hook kosong yang sah, kecuali yang dicatat di bawah) |
| Fungsi duplikat (isi identik) | 0 |
| `except` lebar yang ditelan diam-diam | 2 (`utils/process_utils.py`, best-effort kill) |
| `connect()` dengan lambda | 18 dari 97 |
| Definisi tingkat modul tanpa referensi | 8 |

Arsitektur: bootstrap Qt-free (`app/bootstrap.py`) → DI container → service (`TaskService`, `SessionService`, `PluginService`, `NotificationService`) → UI (`FluentWindow`, 12 halaman + Settings). Event lintas thread lewat `EventBus` → `EventBridge`/`UiBridge` (signal-slot). SQLite satu koneksi dengan `RLock`.

Kesimpulan singkat: struktur sehat (tanpa siklus dan import rusak), safety layer (`ModeGuard`, `validate_plan`, validator input, redaksi log) konsisten. Ditemukan 2 bug prioritas tinggi (path traversal scatter, crash startup pada settings bertipe salah), beberapa race condition pada `TaskService`/`DeviceMonitorThread`, dan beberapa fitur yang hanya memiliki backend atau hanya UI.

### Cakupan pembacaan

| Dibaca baris per baris | Hanya static scan (AST), belum dibaca detail |
|---|---|
| `app/*`, `config/settings.py`, `core/safety.py`, `core/mtk/*`, `core/android/*`, `core/devices/device_manager.py`, `core/devices/device_registry.py`, `core/hardware/adapter.py`, `core/compatibility/repository.py`, `core/packaging/bundle_creator.py`, `database/*`, `services/*` (task, session, plugin, logging), `workers/*`, `plugins/*`, `utils/process_utils.py`, `utils/archive_safety.py`, `utils/redaction.py`, `utils/fs_security.py`, `utils/file_utils.py`, seluruh `ui/pages/*`, `ui/main_window.py`, `ui/context.py`, `ui/components/log_console.py`, `ui/components/device_picker.py`, `tests/conftest.py`, `tests/test_integration.py`, `tests/test_navigation.py` | `core/devices/discovery.py`, `usb_detector.py`, `device_classifier.py`, `profile.py`, `core/firmware/*`, `core/packaging/archive_validator.py`, `manifest_generator.py`, `core/diagnostics/*`, `utils/validators.py`, `hash_utils.py`, `masking.py`, `ui/components/*` (selain dua di kiri), `ui/theme/*`, `core/hardware/simulator/*`, sisa file `tests/*` |

---

## 2. Temuan per area

### 2.1 Struktur, dependency, import
- Tidak ada import rusak dan tidak ada siklus. `core.mtk.interfaces` hanya kontrak dokumentasi untuk integrasi mtkclient (tidak dipakai; sengaja).
- `core/compatibility/repository.py` adalah **duplikat** `CompatibilityRepository` di `database/repositories/repos.py` dan tidak diimpor siapa pun. Docstring `summary()`-nya menyebut "hasil terbaik (prioritas ...)" padahal SQL-nya tidak melakukan itu.
- `requirements.txt` menyebut target Python 3.11–3.13, sedangkan `.venv` dan `__pycache__` di mesin ini bertanda `cpython-314`. Kompatibilitas PySide6, PySide6-Fluent-Widgets, dan PyInstaller pada Python 3.14 **belum diverifikasi**.
- Tidak ada pin versi atas (`>=` saja) sehingga build ulang bisa berbeda.

### 2.2 Database
- Migrasi versioned, backup sebelum migrasi, quarantine file korup: baik. Satu koneksi `check_same_thread=False` dilindungi `RLock`; `transaction()` re-entrant. Aman untuk akses multi-thread.
- `SessionRepository.next_id` memakai `COUNT(*)+1` → rawan tabrakan primary key (B-09).
- Setelah `Database.close()`, thread yang masih hidup akan mendapat `ProgrammingError` (tertangkap dan dilog oleh `EventBus`/`TaskService`, tetapi berisik). Terkait B-05.

### 2.3 Worker, thread, shutdown
- `TaskService`: 3 thread daemon + queue. Ditemukan race (B-03, B-04). `shutdown()` hanya menunggu 3 detik total dan tidak melaporkan thread yang tersisa (B-05).
- `DeviceMonitorThread` (QThread): `request_scan()` bisa hilang jika datang saat scan sedang berjalan; `stop(5000)` bisa kedaluwarsa karena subprocess ADB/Fastboot punya timeout 10–15 detik; jika objek terlepas saat thread masih jalan, Qt mencetak "Destroyed while thread is still running" (B-06).
- `closeEvent` mengurutkan: simpan settings → `monitor.stop()` → `console.detach()` → `boot.shutdown()`. Urutan benar, tetapi `BootstrapResult.shutdown` memakai satu blok `try` untuk dua langkah (B-05).
- Plugin aktif tidak pernah di-deactivate saat aplikasi ditutup.

### 2.4 Keamanan
- **B-01 (P1):** `file_name` dari scatter tidak dibatasi ke folder firmware. `base_dir / "..\\..\\x.img"` atau path absolut lolos sebagai `file_status == "OK"` dan lolos `validate_plan`. Dampak saat ini terbatas karena engine hardware belum ada (mock hanya `stat()`), tetapi begitu `MTKFlashAdapter` terintegrasi, file sembarang bisa ditulis ke partisi.
- Arsip: kontrol Phase 12 (`check_entry_name`, `safe_extract`, audit metadata) konsisten dipakai di analyzer, integrity, dan bundle creator.
- Plugin: kapabilitas hanya deklaratif (lihat K-02).
- Redaksi log berbasis regex; `redact_text` pada JSON bisa merusak sintaks pada kasus langka (nilai kunci sensitif diikuti `}`), sehingga pembaca JSON hasilnya harus defensif (B-10).

### 2.5 UI/UX
- Semua tombol di halaman yang dibaca memiliki handler dan jalur error (toast + output box). Tidak ditemukan tombol dekoratif.
- Empty state: Dashboard (panduan koneksi), DevicePicker ("No device detected"), tabel kosong. Loading state: tombol dinonaktifkan selama task. Progress: `ProgressPanel`, `PipelineView`.
- Inkonsistensi: MTK Flasher mode Hardware (B-07); Comparator memproses "." jika kosong (B-08); tombol "Open folder" tidak berfungsi di Linux (B-13).
- Tema: token gelap/terang + `themed_stylesheet`; fallback tema tidak valid ada di `MainWindow` dan di `AppSettings.validate` (kecuali B-02).
- Navigasi keyboard: shortcut global ada (Ctrl+K/L/B/1/`,`, F5). Tab-order dan fokus pada widget QFluentWidgets **tidak diaudit** (NOT_TESTED).

### 2.6 Lintas platform
- Path: `pathlib` konsisten; kode khusus Windows (`icacls`, `taskkill`, `os.startfile`, `open_device_manager`) berada di balik `sys.platform`.
- Linux: `os.killpg` + `start_new_session` untuk proses; `chmod 600/700` untuk file privat; "Open folder" belum berfungsi (B-13); `locate()` memakai `shutil.which`. Izin udev/akses USB tidak ditangani (hanya informasi).
- **Semua klaim lintas platform: NOT_TESTED.** Lingkungan audit ini tidak menjalankan GUI maupun Linux.

---

## 3. Daftar bug (sebelum perbaikan)

| ID | Prioritas | Ringkasan | File |
|---|---|---|---|
| B-01 | P1 | Path traversal `file_name` scatter | `core/mtk/scatter_parser.py`, `core/mtk/flash_engine.py` |
| B-02 | P1 | `AppSettings.validate()` crash untuk JSON valid bertipe salah, aplikasi gagal start | `config/settings.py` |
| B-03 | P2 | Race `cancel()` vs klaim task di `_loop` (task yang dibatalkan tetap berjalan) | `services/task_service.py` |
| B-04 | P2 | `pause()`/`resume()` tidak disinkronkan dengan `_finish` (status PAUSED permanen) | `services/task_service.py` |
| B-05 | P2 | `BootstrapResult.shutdown`: langkah DB terlewat jika task service error; thread tersisa tidak dilaporkan; plugin tidak di-deactivate | `app/bootstrap.py`, `services/task_service.py`, `services/plugin_service.py` |
| B-06 | P2 | `DeviceMonitorThread`: wakeup hilang; QThread bisa dihancurkan saat masih berjalan | `workers/device_worker.py` |
| B-07 | P2 | MTK Flasher mode Hardware: Start aktif walau adapter tidak tersedia / flash berjalan; sesi HARDWARE dibuat untuk operasi yang pasti gagal | `ui/pages/mtk_flasher.py` |
| B-08 | P2 | Comparator menganalisis direktori kerja jika input kosong | `ui/pages/firmware_comparator.py` |
| B-09 | P2 | ID sesi berbasis COUNT, rawan tabrakan PK | `database/repositories/repos.py`, `services/session_service.py` |
| B-10 | P3 | `SessionsPage` memanggil `json.loads` tanpa guard | `ui/pages/sessions.py` |
| B-11 | P3 | `HardwareAdapter` menelan exception tanpa log | `core/hardware/adapter.py` |
| B-12 | P3 | `kill_process_tree` menelan error tanpa jejak | `utils/process_utils.py` |
| B-13 | P3 | "Open folder" Logs hanya toast di non-Windows | `ui/pages/logs.py` |
| B-14 | P3 | Lambda pada `monitor.failed` mengubah widget dari sinyal lintas thread | `ui/main_window.py` |
| B-15 | P3 | Duplikat/mati: `core/compatibility/repository.py` | `core/compatibility/repository.py` |

Isu yang **tidak** diperbaiki di Phase 16 (butuh keputusan desain atau termasuk fitur baru) ada di `PHASE16_KNOWN_ISSUES.md`.

---

## 4. Instruksi menjalankan aplikasi

Windows 10/11 (target utama):

```
cd C:\flastools\flastools
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Alternatif: `run_app.bat`. Mode default adalah **Simulation**; mode Hardware harus diaktifkan manual di Settings dan membutuhkan `adb`/`fastboot` yang valid.
Linux: perintah sama (`source .venv/bin/activate`), **belum diuji**.
Menjalankan test (tidak dilakukan pada Phase 16): `python -m pytest`.

---

## 5. Status perbaikan

Semua bug B-01 sampai B-15 **sudah diperbaiki di kode**. Tidak satu pun **terverifikasi lewat test** (test tidak dijalankan di Phase 16). Pengecekan yang dijalankan hanya `py_compile` (sintaks) dan static audit AST.

| ID | Perbaikan di kode | Test regresi (ditulis, NOT_RUN) |
|---|---|---|
| B-01 | `safe_child_path()` dipakai di parser scatter, `validate_plan`, dan `MockFlashEngine`; status `Unsafe path` | `test_phase16_regressions.py` |
| B-02 | Pemeriksaan tipe sebelum validasi nilai di `AppSettings.validate` | ya |
| B-03, B-04 | Klaim, cancel, pause, resume, dan `_finish` memakai lock yang sama | ya |
| B-05 | Shutdown per langkah terisolasi; `TaskService.shutdown()` mengembalikan thread tersisa; `PluginService.shutdown()` | ya |
| B-06 | Wake-up tidak hilang; `stop()` mengembalikan bool; thread yang belum selesai ditahan di `_ORPHANS` | ya |
| B-07 | Start nonaktif bila adapter tidak tersedia atau task berjalan; cek ketersediaan sebelum konfirmasi dan sebelum sesi dibuat | tidak ada (butuh GUI) |
| B-08 | Input kosong ditolak, tidak lagi jatuh ke `.` | tidak ada (butuh GUI) |
| B-09 | `MAX(suffix)` menggantikan `COUNT(*)`; `next_id` + `create` serial dengan lock | ya |
| B-10 | `_loads()` aman terhadap JSON rusak | ya |
| B-11 | Kegagalan backend nyata dilog (`log.exception`) | ya |
| B-12 | Kegagalan kill dilog level debug | tidak ada |
| B-13 | `QDesktopServices.openUrl` | tidak ada (butuh GUI) |
| B-14 | Slot berupa method terikat (`_scan_failed`), bukan lambda | tidak ada (butuh GUI) |
| B-15 | `core/compatibility/repository.py` menjadi re-export dari kelas kanonik | ya |

Perubahan perilaku yang perlu diketahui: `DeviceMonitorThread.stop()` dan `TaskService.shutdown()` kini mengembalikan nilai (sebelumnya `None`). Pemanggil di kode produksi: `MainWindow.closeEvent` mengabaikan nilai kembalian `stop()`, dan hanya `BootstrapResult.shutdown` yang memakai nilai kembalian `TaskService.shutdown()` (untuk logging), jadi tidak ada pemanggil yang terpengaruh.

### 5.1 Tindak lanjut K-13, K-08, K-01

- **K-13** ditinjau secara statis terhadap kode sumber: perubahan di 7 file test keamanan adalah koreksi test, tanpa perubahan kode produksi dan tanpa pelonggaran aturan keamanan. Tinggal di-commit.
- **K-08** dimitigasi: warning saat start dan di Diagnostics untuk Python > 3.13, plus equirements-snapshot.txt. Kompatibilitas Python 3.14 tetap **tidak terverifikasi**.
- **K-01** sebagian: orkestrasi engine hardware (core/mtk/hardware_engine.py) ditambahkan dan diuji dengan backend palsu (test NOT_RUN). **Backend mtkclient nyata belum ada**; INTEGRATED tetap False dan adapter tetap terkunci. Tidak ada klaim hardware.

Isu yang belum diperbaiki: `PHASE16_KNOWN_ISSUES.md`. Detail integrasi dan daftar file: `PHASE16_INTEGRATION_REPORT.md`.
