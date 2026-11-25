# XIAOMI HARDWARE VALIDATION

**Tanggal:** 2026-11-25  
**Scope:** Deteksi perangkat secara umum (vendor-agnostic), termasuk Xiaomi sebagai contoh merek  
**Model dan chipset:** Belum diketahui — tidak ada asumsi MediaTek berdasarkan VID/PID  
**Status:** Implementasi selesai, **belum diuji pada perangkat fisik**

---

## 1. Pendekatan Deteksi

Deteksi dilakukan untuk **semua jenis device** (tidak hanya Xiaomi), melalui tiga jalur read-only:

1. **ADB** — `adb devices -l` lalu `adb shell getprop`
2. **Fastboot** — `fastboot devices` lalu `fastboot getvar`
3. **USB / COM** — deskriptor USB (pyusb) dan port serial (pyserial)

Tidak ada klasifikasi chipset berdasarkan VID/PID alone. Jika device tidak melaporkan chipset, nilainya adalah `UNKNOWN`.

---

## 2. Data yang terkumpul per device

### ADB (via `getprop`)

| Field | Sumber getprop | Default jika tidak tersedia |
|-------|---------------|------------------------------|
| manufacturer | `ro.product.manufacturer` | Unknown |
| model | `ro.product.model` | Unknown |
| codename | `ro.product.device` | Unknown |
| android_version | `ro.build.version.release` | Unknown |
| board_platform | `ro.board.platform` / `ro.hardware` | Unknown |
| build_fingerprint | `ro.build.display.id` | Unknown |
| chipset | `ro.board.platform` / `ro.hardware` | UNKNOWN |
| bootloader_state | `ro.boot.verifiedbootstate` | Unknown |

### Fastboot (via `getvar`)

| Field | Sumber getvar | Default jika tidak tersedia |
|-------|--------------|------------------------------|
| product | `product` | Unknown |
| bootloader_state | `unlocked` | Unknown |
| current_slot | `current-slot` | Unknown |
| version_bootloader | `version-bootloader` | Unknown |

### USB / COM

| Field | Sumber | Default |
|-------|--------|---------|
| usb_vid | Deskriptor USB | None |
| usb_pid | Deskriptor USB | None |
| connection_mode | `usb` / `serial` | Unknown |
| chipset | — | UNKNOWN |

---

## 3. DeviceProfile (model data)

Semua field diisi dari data yang dilaporkan device sendiri. Tidak ada tebakan.

```python
DeviceProfile(
    manufacturer="Unknown",
    model="Unknown",
    codename="Unknown",
    product="Unknown",
    chipset="UNKNOWN",        # diisi hanya jika device melaporkan
    board_platform="Unknown",
    android_version="Unknown",
    build_fingerprint="Unknown",
    usb_vid=None,
    usb_pid=None,
    connection_mode="Unknown",
    bootloader_state="Unknown",
    detection_confidence="low",  # low | medium | high
    last_seen="2026-11-25T..."
)
```

`detection_confidence` dihitung dari proporsi field yang terisi (>=70% = high, >=40% = medium, <40% = low).

---

## 4. Deteksi untuk Xiaomi (contoh)

Xiaomi menggunakan VID `0x2717` (sudah ada di `core/devices/device_classifier.py` sebagai `GENERIC_ANDROID`). Namun, VID ini **tidak digunakan untuk menebak chipset**. Deteksi Xiaomi sebenarnya dilakukan melalui:

- **ADB:** `ro.product.manufacturer` akan mengembalikan "Xiaomi", `ro.product.model` menampilkan model (mis. "Redmi Note 10"), `ro.product.device` codename.
- **Fastboot:** `getvar product` menampilkan kode produk (mis. "merlin", "moonstone").
- **USB:** VID `0x2717` terlihat sebagai deskriptor USB, tapi chipset tetap `UNKNOWN` hingga ADB/fastboot melaporkan.

Contoh profil Xiaomi yang terdeteksi melalui ADB:

```python
DeviceProfile(
    manufacturer="Xiaomi",
    model="Redmi Note 10",
    codename="merlin",
    product="merlin",
    chipset="UNKNOWN",   # belum dilaporkan getprop, diisi UNKNOWN
    board_platform="Unknown",
    android_version="11",
    build_fingerprint="...",
    connection_mode="adb",
    detection_confidence="medium"
)
```

---

## 5. Prinsip keamanan (Hardware Safety)

Untuk pengujian pertama dan deteksi read-only:

- [x] Read-only discovery (tidak ada write ke device)
- [x] Tidak ada flashing otomatis
- [x] Tidak ada formatting otomatis
- [x] Tidak ada bootloader unlocking otomatis
- [x] Tidak ada authentication bypass
- [x] Tidak ada security bypass
- [x] Tidak ada IMEI modification
- [x] Tidak ada automatic firmware writing

Operasi hardware yang berisiko tetap memerlukan konfirmasi eksplisit pengguna (ModeGuard).

---

## 6. Belum diuji (memerlukan perangkat fisik)

| Item | Alasan |
|------|--------|
| Deteksi device Xiaomi fisik | Tidak ada perangkat Xiaomi di environment pengujian |
| Verifikasi `getprop` pada Xiaomi real | Memerlukan perangkat dengan USB debugging diaktifkan |
| Verifikasi `fastboot getvar` pada Xiaomi real | Memerlukan perangkat dalam mode fastboot |
| Deteksi USB VID/PID Xiaomi | Memerlukan libusb backend dan perangkat tersambung |
| Deteksi COM port Xiaomi | Memerlukan driver dan perangkat tersambung |
| Deteksi disconnect event | Memerlukan mencabut dan mencolokkan perangkat |
| Deteksi driver error | Memerlukan perangkat dengan driver bermasalah |

---

## 7. Rekomendasi

1. Siapkan perangkat Xiaomi (model dan chipset apa pun) untuk hardware integration testing.
2. Aktifkan USB debugging dan OEM unlocking (hanya untuk deteksi read-only, tidak untuk unlock sebenarnya).
3. Uji deteksi ADB, fastboot, dan USB secara berurutan.
4. Catat hasil deteksi ke `docs/DEVICE_COMPATIBILITY_MATRIX.md`.
5. Jangan klaim SUPPORTED sebelum terdapat bukti pengujian yang berhasil.
