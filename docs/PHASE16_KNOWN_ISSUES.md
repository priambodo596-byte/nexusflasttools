# PHASE 16 KNOWN ISSUES

**Tanggal:** 2026-11-25
Isu di sini **belum selesai**: butuh keputusan desain, perangkat fisik, atau eksekusi test, atau merupakan fitur baru (aturan fase: audit dan stabilisasi dulu). K-01, K-08, dan K-13 sudah ditangani sebagian di kode/dokumen (lihat baris masing-masing) tetapi tetap terbuka sampai bagian yang disebut di kolom saran terpenuhi.

Status uji untuk semua baris: **NOT_TESTED** (tidak ada test yang dijalankan di Phase 16, tidak ada perangkat fisik).

---

## A. Belum diimplementasikan / hanya simulasi

| ID | Prioritas | Isu | Dampak | Saran |
|---|---|---|---|---|
| K-01 | P1 (sebelum rilis hardware) | **Sebagian ditangani di Phase 16.** Orkestrasi flash hardware kini ada (`core/mtk/hardware_engine.py`, `BackendFlashEngine`). **Yang masih belum ada: backend mtkclient yang mengimplementasikan `core/mtk/interfaces.py`.** `mtkclient` tidak terpasang di mesin ini dan tidak ada perangkat fisik, jadi binding sengaja tidak ditulis (akan berupa tebakan API). `INTEGRATED = False`, tidak ada backend terdaftar: adapter tetap terkunci, menolak dengan `E3003`, dan tombol Start nonaktif di mode Hardware. | Mode Hardware di MTK Flasher tetap tidak bisa menulis apa pun. | Tulis `MtkclientBackend` (4 interface + `BackendFactory`), daftarkan lewat `register_backend_factory`, uji pada perangkat fisik, baru ubah `INTEGRATED`. Kontrak yang wajib dipatuhi backend sudah didokumentasikan di `interfaces.py` (chipset wajib dilaporkan, `on_bytes` berupa delta dan harus propagate exception, verify harus baca ulang dari perangkat). Engine belum punya jalur erase, jadi Format All ditolak. |
| K-06 | P3 | Hardware Simulator tidak terhubung ke `DeviceManager` / UI; hanya dipakai test. | Mode Simulation tidak memperlihatkan perangkat simulasi di Dashboard. | Putuskan apakah `HardwareAdapter` menjadi sumber data `DeviceManager` di mode Simulation. Hasil simulasi harus tetap berlabel `SIMULATED`. |
| K-07 | P3 | Tidak ada handoff Firmware Analyzer → Bundle Creator. | Pengguna memilih folder dua kali. | Fitur baru, bukan bug. |
| K-05 | P3 | `DeviceProfileRepository` dan `CompatibilityRepository` terdaftar di DI tetapi tidak punya pemanggil produksi dan tidak ada UI. Device Profiles belum terhubung ke MTK Flasher. | Data profil / hasil uji kompatibilitas tidak pernah tersimpan dari aplikasi. | Hubungkan dari `DeviceManager.scan()` atau hapus dari DI setelah keputusan desain. |

## B. Keterbatasan desain

| ID | Prioritas | Isu | Catatan |
|---|---|---|---|
| K-02 | P2 | Plugin: kapabilitas hanya deklaratif (tidak ditegakkan saat runtime); `ui.page` tidak punya implementasi; `dependencies` tidak diperiksa. | Plugin yang diaktifkan berjalan sebagai kode Python biasa di proses aplikasi. Perlakukan plugin sebagai kode tepercaya penuh sampai ada sandbox. |
| K-03 | P3 | `SessionRepository.resolve_inspection` hanya ada di repository dan test; tidak ada jalur UI. | Sesi `REQUIRES_INSPECTION` tidak bisa ditutup dari aplikasi. Sengaja tidak ada promosi otomatis ke SUCCESS. |
| K-04 | P3 | Cancel task bersifat kooperatif: job yang tidak memanggil `ctx.check()` atau terblokir di subprocess tidak berhenti segera. | `TaskService.shutdown()` kini melaporkan thread yang tersisa. Worker adalah thread daemon. |
| K-11 | P3 | Hardware Mode hanya mensyaratkan salah satu tool (adb atau fastboot) ditemukan. | Seperti tercatat pada audit awal Phase 16; belum diubah. |
| K-12 | P4 | 17 sambungan sinyal memakai lambda (tidak bisa di-disconnect, bisa menahan objek). | Sebagian besar di widget yang hidup selama aplikasi. Yang melintasi thread (`monitor.failed`) sudah diperbaiki (B-14). |

## C. Belum diverifikasi

| ID | Prioritas | Isu | Catatan |
|---|---|---|---|
| K-08 | P2 | **Dimitigasi, belum terverifikasi.** `.venv` memakai Python 3.14.7 (PySide6 6.12.0, Fluent-Widgets 1.11.3, PyInstaller 6.22.3), di luar rentang target 3.11–3.13 di `requirements.txt` (hanya batas bawah `>=`). Kompatibilitas **tidak** dibuktikan. Perubahan: aplikasi kini mencatat warning saat start dan menampilkannya di Diagnostics bila Python > 3.13 (`TESTED_PYTHON_MAX`, `RuntimeReport.python_untested`); versi yang terpasang dicatat di `requirements-snapshot.txt` (hanya snapshot, bukan bukti validasi). | Untuk menutup K-08 sepenuhnya: jalankan seluruh test dan satu kali build PyInstaller di Python 3.14, atau buat venv 3.13 dan jalankan di sana. |
| K-09 | P2 | Linux, GUI (Qt), udev/izin USB, dan packaging (PyInstaller spec, `build.ps1`) belum pernah diuji dalam fase ini. | Tandai NOT_TESTED sampai dijalankan di OS terkait. |
| K-10 | P3 | Tab-order dan fokus keyboard di widget QFluentWidgets belum diaudit. | Shortcut global (Ctrl+K/L/B/1/`,`, F5) ada di kode. |
| K-13 | P3 | **Ditinjau (statis), tindak lanjut diperlukan hanya berupa commit.** 7 file `tests/test_security_*.py` punya perubahan yang belum di-commit (140 baris tambah, 92 hapus, bukan sekadar akhir baris). Isinya koreksi test agar sesuai perilaku kode sebenarnya, dicocokkan dengan sumber: `mask_serial` (`utils/masking.py`: `AB********56`, `sh*rt`, `***`, `-`), kunci `ro.product.*` dan `getvar` yang melempar `TimeoutError` di simulator, `finish()` konditional di `repos.py`, `zipfile.ZipInfo` yang menormalkan `\` dan memotong NUL di Windows, serta perintah lintas-OS (`sys.executable`) menggantikan `ping -n`/`echo`. Tidak ada perubahan di kode produksi dan tidak ada aturan keamanan yang dilonggarkan. Dua catatan: (1) `test_adb_device_info` dan `test_fastboot_unsupported_command` kini menguji simulator langsung, bukan jalur adapter (alasannya disimpulkan dari perubahan test: jalur adapter tampaknya tidak lagi meneruskan error itu; tidak saya verifikasi); (2) fungsi `_has_false` di `test_security_subprocess.py` kemungkinan tidak terpakai lagi. | Commit sebagai satu commit terpisah ("tests: align with actual behaviour"). Hasil lulus/gagal tetap NOT_RUN. |
| K-14 | P3 | Test dan perbaikan Phase 16 belum pernah dijalankan: `test_phase16_regressions.py` (B-01, B-02, B-03, B-04, B-05, B-06, B-09, B-10, B-11, B-15, K-08) dan `test_mtk_hardware_engine.py` (backend palsu). Asumsi API yang belum diverifikasi, mis. perilaku `Database` setelah `close()`. | Jalankan `python -m pytest` penuh; perbaiki test atau kode bila ada kegagalan, jangan menandai lulus tanpa menjalankannya. |

## D. Bug Phase 16 yang diperbaiki di kode tetapi belum diverifikasi

B-01 sampai B-15 (lihat `PHASE16_PROJECT_AUDIT.md` bagian 3 dan `PHASE16_INTEGRATION_REPORT.md` bagian 5). Semuanya **diperbaiki di kode, belum dibuktikan lewat test**. B-07, B-08, B-13, B-14 memerlukan sesi GUI.
