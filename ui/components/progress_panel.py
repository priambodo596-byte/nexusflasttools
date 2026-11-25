"""Progress panel: bar + operation, speed, bytes and ETA labels."""
from __future__ import annotations

from PySide6.QtWidgets import QVBoxLayout, QWidget
from qfluentwidgets import BodyLabel, CaptionLabel, ProgressBar

from utils.file_utils import human_duration, human_size


class ProgressPanel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.title = BodyLabel("Idle", self)
        self.bar = ProgressBar(self)
        self.bar.setRange(0, 1000)
        self.detail = CaptionLabel("", self)
        for w in (self.title, self.bar, self.detail):
            lay.addWidget(w)

    def reset(self) -> None:
        self.set_progress(0.0, "Idle", "")

    def set_progress(self, percent: float, title: str, detail: str) -> None:
        self.bar.setValue(int(max(0.0, min(100.0, percent)) * 10))
        self.title.setText(f"{title}  -  {percent:.1f}%")
        self.detail.setText(detail)

    def set_bytes(self, percent: float, title: str, done: int, total: int, speed: float, eta: float | None,
                  extra: str = "") -> None:
        detail = (f"{human_size(done)} / {human_size(total)}  |  {human_size(speed)}/s  |  "
                  f"ETA {human_duration(eta)}" + (f"  |  {extra}" if extra else ""))
        self.set_progress(percent, title, detail)
