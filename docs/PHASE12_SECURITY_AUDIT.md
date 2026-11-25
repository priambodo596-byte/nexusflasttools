# PHASE 12 SECURITY AUDIT

**Tanggal:** 2026-11-25  
**Scope:** Archive Security, Subprocess Security, Database Security, Sensitive Data Security  
**Status:** Implementasi selesai (code review), **belum diuji** (test ditunda per arahan)

---

## 1. Archive Security

| kontrol | Implementasi | File | Status |
|---------|-------------|------|--------|
| ZIP Slip protection | `safe_extract` mengecek setiap entry menge escape destination via `_inside()` | `utils/archive_safety.py` | Implementasi |
| Path traversal protection | `check_entry_name()` menolak `..`, backslash, absolute path, `:` | `utils/archive_safety.py` | Implementasi |
| Absolute path rejection | `check_entry_name()` menolak nama yang dimulai `/` atau `X:` | `utils/archive_safety.py` | Implementasi |
| Symlink validation | `is_symlink_member()` mendeteksi symlink / special Unix member | `utils/archive_safety.py` | Implementasi |
| Archive size limits | `ArchiveLimits.max_entries`, `max_entry_size`, `max_total_size` | `utils/archive_safety.py` | Implementasi |
| Compression bomb protection | `audit_infolist()` cek rasio kompresi per entry (ambang 1500:1) | `utils/archive_safety.py` | Implementasi |
| Temporary file cleanup | `safe_extract` gunakan `tempfile.mkdtemp`, hapus pada gagal/batal | `utils/archive_safety.py` | Implementasi |
| Atomic archive creation | `safe_extract` ekstraksi ke temp lalu `os.replace` atomik ke dest | `utils/archive_safety.py` | Implementasi |
| fsync sebelum replace | `bundle_creator.py` gunakan mkstemp, fsync, cek ulang saat overwrite | `core/packaging/bundle_creator.py` | Implementasi |
| Metadata audit sebelum isi | `archive_validator.py` audit sebelum membaca isi arsip | `core/packaging/archive_validator.py` | Implementasi |
| Manifest validation lebih ketat | `archive_validator.py` | `core/packaging/archive_validator.py` | Implementasi |
| Audit sebelum testzip | `integrity.py` gunakan audit yang sama sebelum testzip | `core/firmware/integrity.py` | Implementasi |
| open_zip_checked | `analyzer.py` buka ZIP lewat `open_zip_checked` | `core/firmware/analyzer.py` | Implementasi |

### Temuan keamanan arsip
- Semua pengecekan terjadi pada metadata **belum** membaca isi konten (mencegah decompression bomb sebelum baca data).
- Symlink dan special member ditolak secara default.
- Duplicate entry (termasuk case-insensitive) terdeteksi.
- Encrypted entry ditolak (`flag_bits & 0x1`).

---

## 2. Subprocess Security

| kontrol | Implementasi | File | Status |
|---------|-------------|------|--------|
| Safe argument handling | `validate_args()` tolak command string, hanya terima list/tuple | `utils/process_utils.py` | Implementasi |
| Shell disabled by default | `run_command()` selalu `shell=False` | `utils/process_utils.py` | Implementasi |
| Executable validation | `platform_tools.locate()` hanya terima path absolut ke file bernama `adb` / `fastboot` | `core/android/platform_tools.py` | Implementasi |
| Timeout | `run_command(timeout=...)`, whole process tree dimatikan saat timeout | `utils/process_utils.py` | Implementasi |
| Output limitation | `MAX_OUTPUT_BYTES` (2MB), `_Capture` batasi saat proses berjalan | `utils/process_utils.py` | Implementasi |
| Process cancellation | parameter `cancel` (`threading.Event`), kill process tree saat cancel | `utils/process_utils.py` | Implementasi |
| Process cleanup | `kill_process_tree()` (taskkill /WIN, os.killpg /POSIX) | `utils/process_utils.py` | Implementasi |
| Exit code verification | `CommandResult.ok` cek `expected_codes`, `expected_codes` parameter | `utils/process_utils.py` | Implementasi |
| Redacted command logging | `redact_args(cmd)` saat log debug | `utils/process_utils.py` | Implementasi |
| ADB path validation | `validators.device_serial()` untuk -s serial | `utils/validators.py` | Implementasi |
| Fastboot path validation | `validators.fastboot_var()` untuk getvar | `utils/validators.py` | Implementasi |
| Remote path validation | `validators.remote_path()` tolak awalan `-` dan control chars | `utils/validators.py` | Implementasi |

### Temuan keamanan subprocess
- `platform_tools.locate()` sekarang lebih ketat: hanya path absolut ke file bernama persis `adb` atau `fastboot`.
- `adb_manager.py` dan `fastboot_manager.py` validasi path remote dan perintah shell, path lokal absolut (mencegah injeksi opsi lewat awalan `-`).
- Serial terdaftar untuk selalu dimasking di log (`register_secret`).

---

## 3. Database Security

| kontrol | Implementasi | File | Status |
|---------|-------------|------|--------|
| WAL journal | `PRAGMA journal_mode=WAL` pada setiap koneksi | `database/database.py` | Implementasi |
| busy_timeout | `PRAGMA busy_timeout=10000` | `database/database.py` | Implementasi |
| transaction() | Context manager all-or-nothing, rollback pada error | `database/database.py` | Implementasi |
| Rollback saat error | `transaction()` dan `_run()` rollback implicit transaction | `database/database.py` | Implementasi |
| Integrity check saat startup | `_quick_check()` (`PRAGMA quick_check`) saat buka | `database/database.py` | Implementasi |
| Quarantine corrupt file | `_recover()` pindah file rusak ke `.corrupt-<stamp>` (tidak dihapus) | `database/database.py` | Implementasi |
| Restore dari backup | `_recover()` coba backup terbaru, baru buat baru jika tidak ada | `database/database.py` | Implementasi |
| Backup sebelum migrasi | `migrate()` backup pre-migration sebelum setiap migrasi | `database/database.py` | Implementasi |
| Verifikasi setelah migrasi | `_verify_after_migration()` integrity + foreign_key_check | `database/database.py` | Implementasi |
| Concurrent access protection | `threading.RLock()` pada semua operasi DB | `database/database.py` | Implementasi |
| Session consistency | `finish()` tidak menimpa REQUIRES_INSPECTION; hanya `resolve_inspection()` | `database/repositories/repos.py` | Implementasi |
| mark_interrupted satu transaksi | `SessionRepository.mark_interrupted()` dalam satu `db.transaction()` | `database/repositories/repos.py` | Implementasi |
| Redaksi data yang disimpan | `redact_text()` pada device_json, firmware_source, logs | `database/repositories/repos.py` | Implementasi |
| backup_if_stale | Backup otomatis jika lebih lama dari 24 jam | `database/database.py` | Implementasi |
| recovery_note | Diset saat database dipulihkan, dicatat ke log dan activity | `app/bootstrap.py` | Implementasi |

### Temuan keamanan database
- Database yang korup tidak pernah dihapus; dipindah ke karantina untuk bukti.
- WAL mode dan busy_timeout melindungi concurrent access.
- `finish()` tidak bisa secara otomatis mengubah REQUIRES_INSPECTION ke SUCCESS — butuh konfirmasi manusia via `resolve_inspection(note)` yang wajib diisi.

---

## 4. Sensitive Data Security

| kontrol | Implementasi | File | Status |
|---------|-------------|------|--------|
| Device serial masking | `mask_serial()` di `utils/masking.py`, re-export lewat `core.devices.models` | `utils/masking.py` | Implementasi |
| Secret redaction | `redact_text()`, `redact_args()`, `register_secret()`, `RedactingFormatter` | `utils/redaction.py` | Implementasi |
| Safe logging | `logging_service.py` pakai `RedactingFormatter` untuk file handler dan UI sink | `services/logging_service.py` | Implementasi |
| Configuration protection | `fs_security.restrict_file()` / `restrict_dir()` (chmod POSIX / icacls Windows) | `utils/fs_security.py` | Implementasi |
| Crash log sanitization | `application.py` sanitasi `crash.log` dengan `redact_text`, lalu restrict | `app/application.py` | Implementasi |
| Serial registration | `register_secret(serial)` saat device terdeteksi ADB / fastboot | `core/android/adb_manager.py`, `core/android/fastboot_manager.py` | Implementasi |
| DB data redaction | `redact_text()` pada semua data device yang disimpan ke DB | `database/repositories/repos.py` | Implementasi |

### Temuan keamanan data sensitif
- `RedactingFormatter` diterapkan baik pada file handler maupun UI sink di `logging_service.py` — tidak ada `NameError`.
- `crash.log` disanitasi saat penulisan dan dibatasi akses hanya pengguna saat ini (hanya jalur GUI).
- `restrict_file` / `restrict_dir` menggunakan icacls di Windows (grant user dulu, baru cabut pewarisan) agar tidak kunci diri sendiri.

---

## 5. Modul yang belum diaudit (catatan)

| Area | Alasan |
|------|--------|
| `core/mtk/*` | Belum diaudit — ada subprocess |
| `flash_engine` | Belum diaudit |
| `ui/pages/dashboard.py:166` | Ada subprocess, belum diaudit |

---

## 6. Risiko regresi yang diketahui

- `locate()` lebih ketat: path yang bukan absolut atau nama file bukan persis `adb`/`fastboot` akan ditolak. Pengguna yang sebelumnya memberikan path relatif akan mengalami gagal.
- Redaksi diterapkan pada data yang disimpan ke database; query yang mengharapkan serial mentah akan menerima nilai yang telah diredaksi.
- Database menggunakan WAL; environment yang tidak mendukung WAL (beberapa filesystem jaringan) dapat mengalami masalah.
- `restrict_file` / `restrict_dir` menggunakan `icacls` di Windows — hanya dijalankan pada jalur GUI, tidak pada pytest.

---

## 7. Rekomendasi langkah berikutnya

1. Jalankan pytest (baseline 113 test) untuk memastikan tidak ada regression.
2. Tulis test Part C (10 kelompok keamanan).
3. Audit `core/mtk/*`, `flash_engine`, dan `ui/pages/dashboard.py:166`.
4. Validasi timeout fastboot flash (900 detik) berakhir sebagai `REQUIRES_INSPECTION`.
5. Perbaiki screenshot ADB yang terpotong oleh batas output disimpan sebagai PNG rusak.
