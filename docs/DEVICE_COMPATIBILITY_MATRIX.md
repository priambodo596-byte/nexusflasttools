# DEVICE COMPATIBILITY MATRIX

**Tanggal:** 2026-11-25  
**Status:** Belum ada data uji — semua status adalah `NOT_TESTED`  
**Peringatan:** Tidak ada perangkat yang diklaim SUPPORTED sebelum bukti pengujian berhasil.

---

## 1. Legenda Status

| Status | Arti |
|--------|------|
| SUPPORTED | Ada bukti pengujian yang berhasil untuk protokol ini pada perangkat ini |
| PARTIALLY_SUPPORTED | Beberapa fitur protokol berfungsi, sebagian tidak |
| UNSUPPORTED | Pengujian gagal atau protokol tidak relevan |
| NOT_TESTED | Belum ada pengujian yang dilakukan (default) |

---

## 2. Matriks Kosong (belum ada data uji)

| Device Model | Chipset | Protocol | Driver | Adapter Version | Test Date | Test Result | Evidence Log |
|--------------|---------|----------|--------|-----------------|-----------|-------------|--------------|
| — | — | — | — | — | — | — | — |

Tidak ada entri karena belum ada hardware yang diuji.

---

## 3. Protokol yang dicatat

| Protocol | Deskripsi | Status default |
|----------|-----------|----------------|
| ADB | Android Debug Bridge | NOT_TESTED |
| Fastboot | Fastboot protocol | NOT_TESTED |
| USB | USB enumeration / COM port | NOT_TESTED |
| MTK | MediaTek preloader / BROM | NOT_TESTED |
| Firmware | Firmware compatibility | NOT_TESTED |

---

## 4. Cara menambahkan entri

Setiap entri harus memiliki bukti pengujian (evidence log) dan disimpan melalui `CompatibilityRepository.save()`:

```python
from core.compatibility.models import CompatibilityResult, CompatibilityStatus
from database.repositories.repos import CompatibilityRepository
from database.database import Database

db = Database(nexus_db_path)
repo = CompatibilityRepository(db)

result = CompatibilityResult(
    device_model="Redmi Note 10",
    chipset="UNKNOWN",
    protocol="ADB",
    driver="google usb_driver",
    adapter_version="1.0.43",
    test_result=CompatibilityStatus.NOT_TESTED,  # ubah ke SUPPORTED hanya setelah bukti
    evidence_log="adb devices -l returned device; getprop OK"
)
repo.save(result)
```

---

## 5. Rekomendasi

1. Jangan mengisi matriks secara manual tanpa bukti pengujian.
2. Setiap entri baru harus melalui uji aktual pada perangkat fisik.
3. Jika chipset tidak diketahui, gunakan `UNKNOWN` — jangan ditebak dari VID/PID.
4. Status `SUPPORTED` hanya diberikan setelah pengujian berhasil teruji ulang.
