"""Application-wide constants (no Qt imports allowed here)."""
from __future__ import annotations

from enum import Enum

APP_NAME = "Nexus Flash Studio"
APP_ID = "NexusFlashStudio"
APP_VERSION = "0.1.1"
APP_TAGLINE = "One Platform. Every Device. Smarter Firmware Operations."
COMPANY_NAME = "PT PALOS"
COMPANY_FULL_NAME = "PT PALOS - Palembang Security Operating System"
MIN_PYTHON = (3, 11)
TESTED_PYTHON_MAX = (3, 13)   # newest minor release this project's dependency pins were validated against

SETTINGS_SCHEMA_VERSION = 1
PORTABLE_FLAG_FILENAME = "portable.flag"

# Update check: manifest bertanda tangan dari server Nexus sendiri
# (GET /v1/app/latest, lihat UPDATE_MANIFEST_URL di bawah setelah URL API).
RELEASES_PAGE_URL = "https://github.com/priambodo596-byte/nexusflasttools/releases/latest"
UPDATE_REPO_PATH_PREFIX = "/priambodo596-byte/nexusflasttools/"

LOG_FILE_NAME = "nexus.log"
LOG_MAX_BYTES = 2 * 1024 * 1024
LOG_BACKUP_COUNT = 5


class OperationMode(str, Enum):
    """Global safety mode. SIMULATION is the safe default."""

    SIMULATION = "simulation"
    READ_ONLY = "read_only"
    HARDWARE = "hardware"


class ThemeName(str, Enum):
    DARK = "dark"
    LIGHT = "light"
    AUTO = "auto"


# Python module name -> (pip requirement, required for Phase 1 startup?)
DEPENDENCIES: dict[str, tuple[str, bool]] = {
    "PySide6": ("PySide6", True),
    "qfluentwidgets": ("PySide6-Fluent-Widgets", True),
    "platformdirs": ("platformdirs", True),
    "cryptography": ("cryptography", True),
    "serial": ("pyserial", False),
    "usb": ("pyusb", False),
}


# ---- Lisensi (server: C:\flastools\fullstack) ----
# URL API lisensi. HTTPS wajib (HTTP hanya untuk localhost). Bisa dioverride lewat env NEXUS_LICENSE_API.
import os as _os
LICENSE_API_BASE_URL = _os.environ.get("NEXUS_LICENSE_API", "https://nexus-api.191.222.39.22.sslip.io")
# URL cadangan (dipisah koma), dicoba berurutan jika URL utama tidak terjangkau. Contoh: server kedua / domain lain.
LICENSE_API_FALLBACK_URLS: tuple[str, ...] = tuple(
    u.strip() for u in _os.environ.get("NEXUS_LICENSE_API_FALLBACK", "").split(",") if u.strip()
)
UPDATE_MANIFEST_URL = f"{LICENSE_API_BASE_URL.rstrip('/')}/v1/app/latest"
# Kunci publik Ed25519 server produksi (base64) yang di-pin di aplikasi, diambil dari
# GET /v1/license/public-key server live. Kosong = ambil sekali lewat HTTPS lalu simpan (TOFU).
LICENSE_PUBLIC_KEY_B64 = _os.environ.get("NEXUS_LICENSE_PUBLIC_KEY", "19d+6kjTq0toB4l2tlP4h0DoBs/cVKeaYkyuZOv9+cs=")

