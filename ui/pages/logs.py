"""Log viewer for the rotating log file."""
from __future__ import annotations

import shutil
from collections import deque

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QWidget
from qfluentwidgets import ComboBox, PushButton, SearchLineEdit

from ui.components.common import card, output_box, row
from ui.context import UiContext
from ui.navigation import NavItem
from ui.pages.base_page import BasePage

LEVELS = ("ALL", "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


class LogsPage(BasePage):
    def __init__(self, item: NavItem, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(item, ctx, parent)
        c, lay = card("", self)
        self.level = ComboBox(self)
        for lv in LEVELS:
            self.level.addItem(lv)
        self.query = SearchLineEdit(self)
        self.query.setPlaceholderText("Filter text")
        refresh, export, folder = PushButton("Refresh", self), PushButton("Export...", self), PushButton("Open folder", self)
        refresh.clicked.connect(self.on_show)
        export.clicked.connect(self.export)
        folder.clicked.connect(self.open_folder)
        self.level.currentIndexChanged.connect(self.on_show)
        self.query.textChanged.connect(self.on_show)
        lay.addLayout(row(self.level, (self.query, 1), refresh, export, folder))
        self.out = output_box(self, 520)
        lay.addWidget(self.out)
        self.root.addWidget(c)
        self.root.addStretch(1)
        self.on_show()

    def on_show(self) -> None:
        path = self.ctx.boot.log_file
        lv, q = self.level.currentText(), self.query.text().strip().lower()
        try:
            with path.open(encoding="utf-8", errors="replace") as fh:
                lines = deque(fh, maxlen=3000)
        except OSError as exc:
            self.out.setPlainText(f"Cannot read {path}: {exc}")
            return
        keep = [ln.rstrip() for ln in lines if (lv == "ALL" or f"[{lv}]" in ln) and (not q or q in ln.lower())]
        self.out.setPlainText("\n".join(keep[-1500:]))

    def export(self) -> None:
        dest, _ = QFileDialog.getSaveFileName(self, "Export log", "nexus-log.txt", "Text (*.txt *.log)")
        if dest:
            try:
                shutil.copyfile(self.ctx.boot.log_file, dest)
                self.ctx.toast("success", "Log exported", dest)
            except OSError as exc:
                self.ctx.toast("error", "Export failed", str(exc))

    def open_folder(self) -> None:
        folder = str(self.ctx.boot.paths.logs_dir)
        # QDesktopServices uses the platform handler (Explorer / xdg-open / Finder), so one code path covers all OSes.
        if QDesktopServices.openUrl(QUrl.fromLocalFile(folder)):
            return
        self.ctx.toast("warning", "Could not open the log folder automatically", folder)
