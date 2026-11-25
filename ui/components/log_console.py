"""Collapsible log console fed by the logging system (thread-safe through a Qt signal)."""
from __future__ import annotations

import logging

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QHBoxLayout, QPlainTextEdit, QVBoxLayout, QWidget
from qfluentwidgets import ComboBox, PushButton, StrongBodyLabel, TransparentToolButton
from qfluentwidgets import FluentIcon as FIF

from services.logging_service import CallbackHandler, add_sink, remove_sink


class _Emitter(QObject):
    line = Signal(int, str)


class LogConsole(QWidget):
    MAX_BLOCKS = 3000

    def __init__(self, visible: bool = True, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("NexusPanel")
        self._min_level = logging.INFO
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 4, 10, 6)
        head = QHBoxLayout()
        head.addWidget(StrongBodyLabel("Log Console", self))
        head.addStretch(1)
        self.level_box = ComboBox(self)
        for name in ("DEBUG", "INFO", "WARNING", "ERROR"):
            self.level_box.addItem(name, userData=getattr(logging, name))
        self.level_box.setCurrentIndex(1)
        self.level_box.currentIndexChanged.connect(lambda _i: setattr(self, "_min_level", self.level_box.currentData()))
        clear = PushButton("Clear", self)
        clear.clicked.connect(lambda: self.text.clear())
        self.toggle_btn = TransparentToolButton(FIF.DOWN, self)
        self.toggle_btn.clicked.connect(self.toggle)
        for w in (self.level_box, clear, self.toggle_btn):
            head.addWidget(w)
        lay.addLayout(head)
        self.text = QPlainTextEdit(self)
        self.text.setObjectName("NexusConsole")
        self.text.setReadOnly(True)
        self.text.setMaximumBlockCount(self.MAX_BLOCKS)
        self.text.setMinimumHeight(110)
        self.text.setMaximumHeight(220)
        lay.addWidget(self.text)
        self._emitter = _Emitter()
        self._emitter.line.connect(self._append)
        self._sink: CallbackHandler | None = add_sink(lambda lvl, msg: self._emitter.line.emit(lvl, msg))
        self.set_expanded(visible)

    def _append(self, level: int, msg: str) -> None:
        if level >= self._min_level:
            self.text.appendPlainText(msg)

    @property
    def expanded(self) -> bool:
        return self.text.isVisible() or not self.text.isHidden()

    def set_expanded(self, on: bool) -> None:
        self.text.setVisible(on)
        self.toggle_btn.setIcon(FIF.DOWN if on else FIF.UP)

    def toggle(self) -> None:
        self.set_expanded(self.text.isHidden())

    def is_expanded(self) -> bool:
        return not self.text.isHidden()

    def detach(self) -> None:
        if self._sink is not None:
            remove_sink(self._sink)
            self._sink = None
