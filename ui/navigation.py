"""Navigation model as plain data (Qt-free) so it can be unit-tested."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class NavItem:
    key: str
    title: str
    icon: str          # name of a qfluentwidgets FluentIcon member (falls back to a default if missing)
    phase: int         # development phase in which the page became functional
    bottom: bool = False
    description: str = ""


NAV_ITEMS: tuple[NavItem, ...] = (
    NavItem("dashboard", "Dashboard", "HOME", 2, description="Live device and system overview."),
    NavItem("mtk_flasher", "MTK Flasher", "SEND", 6, description="MediaTek scatter-based flashing. Simulation engine; hardware adapter pending."),
    NavItem("fastboot", "Fastboot", "DEVELOPER_TOOLS", 3, description="Fastboot device tools with pre-flash verification."),
    NavItem("adb_tools", "ADB Tools", "COMMAND_PROMPT", 3, description="ADB device tools."),
    NavItem("firmware_analyzer", "Firmware Analyzer", "SEARCH", 4, description="Analyze, scan and explore firmware; check compatibility."),
    NavItem("firmware_comparator", "Compare Firmware", "TILES", 7, description="Compare two firmware packages."),
    NavItem("bundle_creator", "Bundle Creator", "ZIP_FOLDER", 5, description="Package firmware into ZIP / .nfb bundles."),
    NavItem("system_clone", "System Clone", "COPY", 17, description="Read-only device snapshots, offline firmware import, partition explorer and integrity checks."),
    NavItem("task_manager", "Task Manager", "SYNC", 7, description="Track background operations."),
    NavItem("sessions", "Sessions", "HISTORY", 7, description="History of flash sessions."),
    NavItem("diagnostics", "Diagnostics", "HEART", 7, description="Environment, drivers and recovery assistant."),
    NavItem("plugins", "Plugins", "APPLICATION", 7, description="Plugin manager and permissions."),
    NavItem("logs", "Logs", "DOCUMENT", 2, description="Application log viewer."),
    NavItem("settings", "Settings", "SETTING", 1, bottom=True, description="Application settings."),
)


def get_item(key: str) -> NavItem:
    for item in NAV_ITEMS:
        if item.key == key:
            return item
    raise KeyError(key)


def search(query: str) -> NavItem | None:
    """First item whose title/key starts with (else contains) the query; None if no match."""
    q = query.strip().lower()
    if not q:
        return None
    for item in NAV_ITEMS:
        if item.title.lower().startswith(q) or item.key.startswith(q):
            return item
    for item in NAV_ITEMS:
        if q in item.title.lower() or q in item.description.lower():
            return item
    return None
