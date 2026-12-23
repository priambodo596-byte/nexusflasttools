"""Main window: FluentWindow navigation + top bar, status bar and collapsible log console."""
from __future__ import annotations

import logging
import sys
from pathlib import Path

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget
from qfluentwidgets import FluentIcon as FIF
from qfluentwidgets import (
    FluentWindow, InfoBar, InfoBarPosition, NavigationItemPosition, PushButton, Theme, qconfig, setTheme,
    setThemeColor)

from app.bootstrap import BootstrapResult
from config.constants import APP_NAME, APP_VERSION, ThemeName
from core.devices.device_manager import ScanSummary
from core.update.update_checker import UpdateResult, UpdateStatus
from core.update.update_installer import launch_installer
from ui.components.confirmation_dialog import confirm
from ui.components.log_console import LogConsole
from ui.components.status_bar import AppStatusBar
from ui.components.topbar import TopBar
from ui.context import UiContext
from ui.navigation import NAV_ITEMS, NavItem
from ui.pages.adb_tools import AdbToolsPage
from ui.pages.base_page import BasePage
from ui.pages.bundle_creator import BundleCreatorPage
from ui.pages.dashboard import DashboardPage
from ui.pages.diagnostics import DiagnosticsPage
from ui.pages.fastboot import FastbootPage
from ui.pages.firmware_analyzer import FirmwareAnalyzerPage
from ui.pages.firmware_comparator import FirmwareComparatorPage
from ui.pages.logs import LogsPage
from ui.pages.mtk_flasher import MtkFlasherPage
from ui.pages.plugins import PluginsPage
from ui.pages.sessions import SessionsPage
from ui.pages.settings import SettingsPage
from ui.pages.system_clone import SystemClonePage
from ui.pages.task_manager import TaskManagerPage
from ui.theme import themed_stylesheet
from ui.theme.design_tokens import DARK
from services.task_service import Task, TaskStatus
from workers.base_worker import EventBridge, UiBridge
from workers.device_worker import DeviceMonitorThread
from workers.update_download_worker import UpdateDownloadThread
from workers.update_worker import UpdateCheckThread

log = logging.getLogger(__name__)

# An update check (or download) still waiting on the network at exit is parked here until Qt reports ``finished``
# (same reason as the device monitor: the Python wrapper must not be collected while the OS thread is running).
_UPDATE_ORPHANS: set[UpdateCheckThread | UpdateDownloadThread] = set()


def _app_icon() -> QIcon:
    """Locate resources/icons/app.ico both when run from source and when frozen by PyInstaller (one-folder
    build: resources/ sits next to the .exe, not next to this source file)."""
    base = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]
    path = base / "resources" / "icons" / "app.ico"
    return QIcon(str(path)) if path.is_file() else QIcon()

PAGES: dict[str, type[BasePage]] = {
    "dashboard": DashboardPage, "mtk_flasher": MtkFlasherPage, "fastboot": FastbootPage, "adb_tools": AdbToolsPage,
    "firmware_analyzer": FirmwareAnalyzerPage, "firmware_comparator": FirmwareComparatorPage,
    "bundle_creator": BundleCreatorPage, "system_clone": SystemClonePage, "task_manager": TaskManagerPage,
    "sessions": SessionsPage,
    "diagnostics": DiagnosticsPage, "plugins": PluginsPage, "logs": LogsPage,
}


def apply_theme(name: str) -> None:
    setTheme({"dark": Theme.DARK, "light": Theme.LIGHT}.get(name, Theme.AUTO))
    setThemeColor(DARK.accent)


class MainWindow(FluentWindow):
    def __init__(self, boot: BootstrapResult) -> None:
        super().__init__()
        self._boot = boot
        from config.settings import SettingsManager
        from core.devices.device_manager import DeviceManager
        from app.event_bus import EventBus

        c = boot.container
        self._sm = c.resolve(SettingsManager)
        s = self._sm.settings
        apply_theme(s.theme if s.theme in {t.value for t in ThemeName} else "dark")
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(_app_icon())
        self.resize(1280, 820)
        self.setMinimumSize(980, 640)

        self.ui = UiBridge()
        self.events = EventBridge(c.resolve(EventBus))
        self.monitor = DeviceMonitorThread(c.resolve(DeviceManager), s.device_poll_interval_ms)
        self.ctx = UiContext(boot, self.navigate, self.ui, self.events, self.monitor)

        self.pages: dict[str, QWidget] = {}
        for item in NAV_ITEMS:
            page = self._build_page(item)
            self.pages[item.key] = page
            icon = getattr(FIF, item.icon, FIF.APPLICATION)
            pos = NavigationItemPosition.BOTTOM if item.bottom else NavigationItemPosition.TOP
            self.addSubInterface(page, icon, item.title, pos)
        self.navigationInterface.setExpandWidth(230)
        self.stackedWidget.currentChanged.connect(self._page_changed)

        self.topbar = TopBar(self.navigate, lambda: self.ctx.notifier.history, self._on_update_button, self)
        self.status = AppStatusBar(self)
        self.console = LogConsole(s.log_console_visible, self)
        self._install_chrome()
        self._restyle()
        qconfig.themeChanged.connect(lambda _t: self._restyle())

        self.status.set_mode(s.operation_mode)
        self.events.notification.connect(self._toast)
        self.events.task_updated.connect(self._task_status)
        self.monitor.scanned.connect(self._scanned)
        self.monitor.failed.connect(self._scan_failed)      # bound method of a QObject: delivered in the GUI thread
        c.resolve(EventBus).subscribe("flash.speed", lambda txt: self.ui.post(lambda: self.status.set_speed(str(txt))))
        self._sidebar_collapsed = False
        self._shortcuts()
        self._update_thread: UpdateCheckThread | None = None
        self._download_thread: UpdateDownloadThread | None = None
        self._last_update: UpdateResult | None = None
        if s.check_updates_on_startup:
            QTimer.singleShot(4000, lambda: self.check_updates(manual=False))   # after the window is up
        self.monitor.start()
        log.info("Main window ready with %d pages", len(self.pages))

    # ---- construction
    def _build_page(self, item: NavItem) -> BasePage:
        if item.key == "settings":
            return SettingsPage(item, self.ctx, self._settings_applied)
        return PAGES[item.key](item, self.ctx)

    def _install_chrome(self) -> None:
        """Wrap the page stack: top bar above, log console + status bar below."""
        host = next((lay for lay in (getattr(self, "hBoxLayout", None), getattr(self, "widgetLayout", None))
                     if lay is not None and lay.indexOf(self.stackedWidget) >= 0), None)
        if host is None:
            log.warning("Could not locate the page stack layout; top bar/status bar/console are not shown")
            return
        idx = host.indexOf(self.stackedWidget)
        host.removeWidget(self.stackedWidget)
        container = QWidget(self)
        col = QVBoxLayout(container)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        col.addWidget(self.topbar)
        col.addWidget(self.stackedWidget, 1)
        col.addWidget(self.console)
        col.addWidget(self.status)
        host.insertWidget(idx, container, 1)

    def _restyle(self) -> None:
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(themed_stylesheet())

    def _shortcuts(self) -> None:
        for seq, fn in (("Ctrl+K", self.topbar.focus_search), ("Ctrl+L", self.console.toggle),
                        ("Ctrl+B", self._toggle_sidebar), ("F5", self.monitor.request_scan),
                        ("Ctrl+,", lambda: self.navigate("settings")), ("Ctrl+1", lambda: self.navigate("dashboard")),
                        ("Ctrl+U", lambda: self.check_updates(manual=True))):
            QShortcut(QKeySequence(seq), self, activated=fn)

    # ---- updates (signed manifest from the Nexus server; see core/update/)
    def check_updates(self, manual: bool = False) -> None:
        if self._update_thread is not None and self._update_thread.isRunning():
            return
        t = UpdateCheckThread(manual)       # no Qt parent: it may outlive the window (see closeEvent)
        t.finished_check.connect(self._update_checked)     # bound method of a QObject: delivered in the GUI thread
        self._update_thread = t
        t.start()
        if manual:
            self.ctx.toast("info", "Checking for updates", "Contacting the Nexus update server...")

    def _update_checked(self, r: UpdateResult) -> None:
        manual = bool(self._update_thread and self._update_thread.manual)
        if r.status is UpdateStatus.AVAILABLE:
            self._last_update = r
            self.topbar.set_update_available(r.latest)
            bar = InfoBar.info(f"Version {r.latest} is available", r.notes or f"You have {APP_VERSION}.",
                               duration=-1, position=InfoBarPosition.TOP_RIGHT, parent=self)
            btn = PushButton("Open download page", bar)
            btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(r.url)))
            bar.addWidget(btn)
        else:
            self._last_update = None
            self.topbar.set_update_available("")    # no update, or the check failed: button stays hidden
            if manual and r.status is UpdateStatus.UP_TO_DATE:
                self.ctx.toast("success", "You are up to date", f"Version {APP_VERSION} is the latest.")
            elif manual:
                self.ctx.toast("warning", "Could not check for updates", r.error or "Unknown error")

    def _on_update_button(self) -> None:
        """Topbar 'Update to X' button. With a published checksum: confirm, then download + verify + launch.
        Without one, there is nothing to safely verify, so this only opens the release page instead."""
        r = self._last_update
        if r is None:
            return
        if not r.sha256:
            QDesktopServices.openUrl(QUrl(r.url))
            return
        if self._download_thread is not None and self._download_thread.isRunning():
            return
        if not confirm(self, f"Update to {r.latest}?",
                       f"This downloads the signed PT PALOS release, checks its checksum, then runs it.\n"
                       f"{APP_NAME} will close so the installer can replace its files.\n\n"
                       + (r.notes or "")):
            return
        self._download_thread = UpdateDownloadThread(r.url, r.sha256)
        self._download_thread.finished_download.connect(self._update_downloaded)
        self.ctx.toast("info", "Downloading update", f"Getting version {r.latest}...")
        self._download_thread.start()

    def _update_downloaded(self, path, error: str) -> None:
        if not path:
            self.ctx.toast("warning", "Update download failed", error or "Unknown error")
            return
        self.ctx.toast("success", "Update downloaded", "Starting the installer...")
        try:
            launch_installer(path)
        except OSError as exc:
            log.exception("Could not launch the downloaded installer")
            self.ctx.toast("warning", "Could not start the installer", str(exc))
            return
        QTimer.singleShot(400, self.close)     # let the toast render, then quit so the installer can write files

    # ---- behaviour
    def navigate(self, key: str) -> None:
        page = self.pages.get(key)
        if page is not None:
            self.switchTo(page)

    def _page_changed(self, _index: int) -> None:
        page = self.stackedWidget.currentWidget()
        if isinstance(page, BasePage):
            try:
                page.on_show()
            except Exception:
                log.exception("on_show failed for %s", page.objectName())

    def _toggle_sidebar(self) -> None:
        self._sidebar_collapsed = not self._sidebar_collapsed
        try:
            self.navigationInterface.toggle()
        except AttributeError:
            log.warning("This QFluentWidgets version has no navigation toggle()")

    def _settings_applied(self) -> None:
        s = self._sm.settings
        apply_theme(s.theme)
        self._restyle()
        self.status.set_mode(s.operation_mode)

    def _scanned(self, summary: ScanSummary) -> None:
        dm = self.ctx.devices
        self.status.set_device(dm.overall_status())
        self.status.set_connection(f"{summary.total} device(s)" + (" - scan notes in Dashboard" if summary.errors else ""))

    def _scan_failed(self, message: str) -> None:
        self.status.set_connection(f"scan error: {message}")

    def _task_status(self, t: Task) -> None:
        active = [x for x in self.ctx.tasks.list() if x.status in (TaskStatus.RUNNING, TaskStatus.PAUSED)]
        if active:
            a = active[0]
            self.status.set_task(f"{a.name} {a.progress:.0f}%" + (f" (+{len(active) - 1})" if len(active) > 1 else ""))
        else:
            self.status.set_task("idle")
            self.status.set_speed("-")

    def _toast(self, n) -> None:
        fn = {"success": InfoBar.success, "warning": InfoBar.warning, "error": InfoBar.error}.get(n.level, InfoBar.info)
        fn(n.title, n.message, duration=6000 if n.level == "error" else 3500, position=InfoBarPosition.TOP_RIGHT, parent=self)

    def closeEvent(self, e) -> None:  # noqa: N802 (Qt API)
        s = self._sm.settings
        s.log_console_visible = self.console.is_expanded()
        s.sidebar_collapsed = self._sidebar_collapsed
        try:
            self._sm.save()
        except OSError:
            log.exception("Could not save settings on exit")
        self.monitor.stop()
        ut = self._update_thread
        if ut is not None and ut.isRunning() and not ut.wait(1000):
            _UPDATE_ORPHANS.add(ut)                         # still waiting on the network: keep it alive until done
            ut.finished.connect(lambda t=ut: _UPDATE_ORPHANS.discard(t))
        dt = self._download_thread
        if dt is not None and dt.isRunning() and not dt.wait(1000):
            _UPDATE_ORPHANS.add(dt)                         # a download in progress: let it finish (or fail) in peace
            dt.finished.connect(lambda t=dt: _UPDATE_ORPHANS.discard(t))
        self.console.detach()
        self._boot.shutdown()
        super().closeEvent(e)
