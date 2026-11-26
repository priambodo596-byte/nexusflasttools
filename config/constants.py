"""Application-wide constants (no Qt imports allowed here)."""
from __future__ import annotations

from enum import Enum

APP_NAME = "Nexus Flash Studio"
APP_ID = "NexusFlashStudio"
APP_VERSION = "0.1.0"
APP_TAGLINE = "One Platform. Every Device. Smarter Firmware Operations."
MIN_PYTHON = (3, 11)
TESTED_PYTHON_MAX = (3, 13)   # newest minor release this project's dependency pins were validated against

SETTINGS_SCHEMA_VERSION = 1
PORTABLE_FLAG_FILENAME = "portable.flag"

# Update check (GitHub only; no own server). The manifest is a small JSON file in the repository root.
UPDATE_MANIFEST_URL = "https://raw.githubusercontent.com/priambodo596-byte/nexusflasttools/main/version.json"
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
    "serial": ("pyserial", False),
    "usb": ("pyusb", False),
}
