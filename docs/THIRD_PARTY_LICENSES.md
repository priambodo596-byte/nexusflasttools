# THIRD PARTY LICENSES

**Tanggal:** 2026-11-25  
**Proyek:** Nexus Flash Studio

Berikut adalah daftar lisensi dari setiap dependensi pihak ketiga yang digunakan oleh proyek ini.

---

## 1. PySide6

**Lisensi:** GNU Lesser General Public License v3 (LGPLv3)  
**Sumber:** https://www.qt.io  
**Digunakan untuk:** UI framework (Qt untuk Python)  

> LGPLv3 memungkinkan aplikasi yang menggunakan PySide6 untuk didistribusikan dalam bentuk proprietary asalkan memungkinkan pengguna untuk mengganti atau memodifikasi library Qt/PySide6 yang digunakan. Source code PySide6 harus tersedia.

---

## 2. PySide6-Fluent-Widgets (QFluentWidgets)

**Lisensi:** GNU General Public License v3 (GPLv3)  
**Sumber:** https://github.com/zhiyiYo/PySide6-Fluent-Widgets  
**Digunakan untuk:** Komponen UI modern (fluent design widgets)  

> Lisensi GPLv3 sama dengan lisensi utama proyek. Semua kode yang terintegrasi dengan QFluentWidgets menjadi tertutup GPLv3 saat didistribusikan.

---

## 3. platformdirs

**Lisensi:** MIT License  
**Sumber:** https://github.com/platformdirs/platformdirs  
**Digunakan untuk:** Menentukan path direktori konfigurasi, cache, dan log sesuai platform  

> MIT adalah lisensi permissive. Izin diberikan untuk penggunaan, salinan, modifikasi, penggabungan, penerbitan, distribusi, dan penjualan tanpa batas.

---

## 4. pyserial

**Lisensi:** BSD-3-Clause License  
**Sumber:** https://github.com/pyserial/pyserial  
**Digunakan untuk:** Enumerasi port serial / COM  

> BSD-3-Clause adalah lisensi permissive. Persyaratan utama adalah mencantumkan pemberitahuan lisensi dalam distribusi.

---

## 5. pyusb

**Lisensi:** GNU Lesser General Public License (LGPL)  
**Sumber:** https://github.com/pyusb/pyusb  
**Digunakan untuk:** Enumerasi USB device (perlu libusb backend)  

> LGPL kompatibel dengan GPLv3. Source code pyusb harus tersedia saat mendistribusikan.

---

## 6. pytest (dev-only)

**Lisensi:** MIT License  
**Sumber:** https://docs.pytest.org  
**Digunakan untuk:** Framework pengujian (hanya development)  

> Tidak termasuk dalam distribusi runtime.

---

## 7. pyinstaller (dev-only, build)

**Lisensi:** GNU General Public License v2+ (GPLv2+)  
**Sumber:** https://www.pyinstaller.org  
**Digunakan untuk:** Build executable (hanya development)  

> Tidak termasuk dalam distribusi runtime.

---

## 8. Dependensi Opsional (tidak digunakan saat ini)

| Dependency | Lisensi | Catatan |
|------------|---------|---------|
| mtkclient | GPLv3 | Hanya untuk integrasi hardware MTK di masa depan, belum diimpor |

---

## 9. Pernyataan Kompatibilitas

Penggunaan QFluentWidgets (GPLv3) dalam proyek ini berarti seluruh proyek terikat GPLv3 saat didistribusikan. Namun, ini **tidak berarti secara otomatis** semua dependensi lain juga GPLv3 — setiap dependensi memiliki lisensi sendiri yang harus dipatuhi saat redistribusi.

Proyek ini **tidak mengklaim** secara otomatis memenuhi GPLv3 hanya karena satu library menggunakan GPLv3. Evaluasi setiap dependensi dilakukan secara individu (lihat `docs/DEPENDENCY_LICENSE_AUDIT.md`).
