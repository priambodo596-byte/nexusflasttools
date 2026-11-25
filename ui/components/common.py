"""Reusable widgets and helpers shared by all pages."""
from __future__ import annotations

from pathlib import Path
from typing import Iterable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QFileDialog, QHBoxLayout, QHeaderView, QTableWidgetItem, QVBoxLayout, QWidget)
from qfluentwidgets import (
    BodyLabel, CardWidget, CaptionLabel, LineEdit, PlainTextEdit, PushButton, StrongBodyLabel, TableWidget)

from ui.theme.design_tokens import SPACING


class NumItem(QTableWidgetItem):
    """Table item that shows text but sorts by a numeric value."""

    def __init__(self, text: str, value: float) -> None:
        super().__init__(text)
        self.setData(Qt.ItemDataRole.UserRole, value)

    def __lt__(self, other: QTableWidgetItem) -> bool:
        a, b = self.data(Qt.ItemDataRole.UserRole), other.data(Qt.ItemDataRole.UserRole)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return a < b
        return super().__lt__(other)


class DropLineEdit(LineEdit):
    """Line edit accepting a dropped file/folder path."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, e) -> None:  # noqa: N802 (Qt API)
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragEnterEvent(e)

    def dropEvent(self, e) -> None:  # noqa: N802
        urls = e.mimeData().urls()
        if urls and urls[0].isLocalFile():
            self.setText(urls[0].toLocalFile())
            self.editingFinished.emit()
        else:
            super().dropEvent(e)


class FilePicker(QWidget):
    """Path field + Browse button. mode: 'file' | 'dir' | 'save'."""

    changed = Signal(str)

    def __init__(self, placeholder: str, mode: str = "file", name_filter: str = "All files (*)",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.mode, self.name_filter = mode, name_filter
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.edit = DropLineEdit(self)
        self.edit.setPlaceholderText(placeholder)
        self.edit.setClearButtonEnabled(True)
        self.btn = PushButton("Browse", self)
        lay.addWidget(self.edit, 1)
        lay.addWidget(self.btn)
        self.btn.clicked.connect(self._browse)
        self.edit.editingFinished.connect(lambda: self.changed.emit(self.text()))

    def text(self) -> str:
        return self.edit.text().strip().strip('"')

    def setText(self, t: str) -> None:
        self.edit.setText(t)
        self.changed.emit(self.text())

    def _browse(self) -> None:
        start = self.text() or str(Path.home())
        if self.mode == "dir":
            path = QFileDialog.getExistingDirectory(self, "Select folder", start)
        elif self.mode == "save":
            path, _ = QFileDialog.getSaveFileName(self, "Save as", start, self.name_filter)
        else:
            path, _ = QFileDialog.getOpenFileName(self, "Select file", start, self.name_filter)
        if path:
            self.setText(path)


def make_table(parent: QWidget, headers: list[str], stretch_col: int | None = None,
               min_height: int = 160) -> TableWidget:
    t = TableWidget(parent)
    t.setColumnCount(len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().hide()
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setBorderVisible(True)
    t.setBorderRadius(8)
    t.setMinimumHeight(min_height)
    hdr = t.horizontalHeader()
    hdr.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    if stretch_col is not None:
        hdr.setSectionResizeMode(stretch_col, QHeaderView.ResizeMode.Stretch)
    return t


def fill_table(t: TableWidget, rows: Iterable[Iterable[str]]) -> None:
    t.setSortingEnabled(False)
    rows = [list(r) for r in rows]
    t.setRowCount(len(rows))
    for r, vals in enumerate(rows):
        for c, v in enumerate(vals):
            t.setItem(r, c, QTableWidgetItem(str(v)))


def card(title: str, parent: QWidget) -> tuple[CardWidget, QVBoxLayout]:
    c = CardWidget(parent)
    lay = QVBoxLayout(c)
    m = SPACING["md"]
    lay.setContentsMargins(m, m, m, m)
    lay.setSpacing(SPACING["sm"])
    if title:
        lay.addWidget(StrongBodyLabel(title, c))
    return c, lay


def row(*widgets: QWidget | tuple[QWidget, int]) -> QHBoxLayout:
    lay = QHBoxLayout()
    lay.setSpacing(SPACING["sm"])
    for w in widgets:
        if isinstance(w, tuple):
            lay.addWidget(w[0], w[1])
        else:
            lay.addWidget(w)
    return lay


def labeled(label: str, widget: QWidget, parent: QWidget, label_width: int = 150) -> QHBoxLayout:
    lb = BodyLabel(label, parent)
    lb.setMinimumWidth(label_width)
    return row(lb, (widget, 1))


def output_box(parent: QWidget, height: int = 180) -> PlainTextEdit:
    e = PlainTextEdit(parent)
    e.setReadOnly(True)
    e.setMinimumHeight(height)
    return e


def muted(text: str, parent: QWidget) -> CaptionLabel:
    lb = CaptionLabel(text, parent)
    lb.setWordWrap(True)
    return lb


def tinted(label: BodyLabel | CaptionLabel, kind: str) -> None:
    """Colour a label with a theme-aware object name: ok | warn | danger | accent | muted."""
    label.setObjectName({"ok": "NexusOk", "warn": "NexusWarn", "danger": "NexusDanger",
                         "accent": "NexusAccent"}.get(kind, "NexusMuted"))
    label.style().unpolish(label)
    label.style().polish(label)
