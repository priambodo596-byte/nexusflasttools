"""Top bar: logo, global search (jumps to pages), notifications, update button, settings."""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QCompleter, QHBoxLayout, QMenu, QWidget
from qfluentwidgets import FluentIcon as FIF
from qfluentwidgets import PushButton, SearchLineEdit, StrongBodyLabel, TransparentToolButton

from config.constants import APP_NAME
from services.notification_service import Notification
from ui.navigation import NAV_ITEMS, search


class TopBar(QWidget):
    def __init__(self, navigate: Callable[[str], None], history: Callable[[], list[Notification]],
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("NexusTopBar")
        self._navigate, self._history = navigate, history
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 6, 14, 6)
        lay.addWidget(StrongBodyLabel(f"◆ {APP_NAME}", self))
        lay.addStretch(1)
        self.search = SearchLineEdit(self)
        self.search.setPlaceholderText("Go to page...   (Ctrl+K)")
        self.search.setFixedWidth(300)
        comp = QCompleter([i.title for i in NAV_ITEMS], self.search)
        comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.search.setCompleter(comp)
        self.search.returnPressed.connect(self._go)
        self.search.searchSignal.connect(lambda _t: self._go())
        lay.addWidget(self.search)

        # Hidden until a check finds a newer version (see set_update_available); never shown speculatively.
        self._update_url = ""
        self.update_btn = PushButton(FIF.UPDATE, "Update available", self)
        self.update_btn.setToolTip("A newer version is available - click to open the download page")
        self.update_btn.clicked.connect(self._open_update)
        self.update_btn.setVisible(False)
        lay.addWidget(self.update_btn)

        self.bell = TransparentToolButton(FIF.RINGER, self)
        self.bell.setToolTip("Notifications")
        self.bell.clicked.connect(self._show_notifications)
        lay.addWidget(self.bell)
        gear = TransparentToolButton(FIF.SETTING, self)
        gear.setToolTip("Settings")
        gear.clicked.connect(lambda: navigate("settings"))
        lay.addWidget(gear)

    def _go(self) -> None:
        item = search(self.search.text())
        if item:
            self._navigate(item.key)
            self.search.clear()

    def _show_notifications(self) -> None:
        menu = QMenu(self)
        items = self._history()[-10:][::-1]
        if not items:
            menu.addAction("No notifications").setEnabled(False)
        for n in items:
            menu.addAction(f"[{n.level}] {n.title}" + (f" - {n.message}" if n.message else "")[:120])
        menu.exec(self.bell.mapToGlobal(self.bell.rect().bottomLeft()))

    def focus_search(self) -> None:
        self.search.setFocus()
        self.search.selectAll()

    def set_update_available(self, version: str, url: str) -> None:
        """Show and enable the button for a newer version at url. Call with ("", "") to hide it again
        (no update, or the installed version is current)."""
        self._update_url = url
        has_update = bool(version and url)
        self.update_btn.setText(f"Update to {version}" if has_update else "Update available")
        self.update_btn.setVisible(has_update)
        self.update_btn.setEnabled(has_update)

    def _open_update(self) -> None:
        if self._update_url:
            QDesktopServices.openUrl(QUrl(self._update_url))
