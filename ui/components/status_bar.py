"""Bottom status bar: mode | device | task | speed | connection."""
from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QWidget
from qfluentwidgets import CaptionLabel


class AppStatusBar(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("NexusPanel")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 4, 12, 4)
        lay.setSpacing(24)
        self.mode = CaptionLabel("Mode: -", self)
        self.device = CaptionLabel("Device: scanning...", self)
        self.task = CaptionLabel("Task: idle", self)
        self.speed = CaptionLabel("Speed: -", self)
        self.conn = CaptionLabel("Connection: -", self)
        for w in (self.mode, self.device, self.task, self.speed, self.conn):
            lay.addWidget(w)
        lay.addStretch(1)

    def set_mode(self, mode: str) -> None:
        self.mode.setText(f"Mode: {mode.upper()}")

    def set_device(self, text: str) -> None:
        self.device.setText(f"Device: {text}")

    def set_task(self, text: str) -> None:
        self.task.setText(f"Task: {text}")

    def set_speed(self, text: str) -> None:
        self.speed.setText(f"Speed: {text}")

    def set_connection(self, text: str) -> None:
        self.conn.setText(f"Connection: {text}")
