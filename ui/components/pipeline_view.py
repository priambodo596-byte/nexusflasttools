"""Visual Flash Pipeline: one row per stage with icon, status, duration, progress and error."""
from __future__ import annotations

from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import BodyLabel, CaptionLabel, ProgressBar

from core.mtk.pipeline import STAGE_NAMES, Stage, StageStatus

_ICON = {StageStatus.PENDING: "○", StageStatus.RUNNING: "◐", StageStatus.DONE: "●",
         StageStatus.FAILED: "✖", StageStatus.SKIPPED: "–"}
_KIND = {StageStatus.DONE: "NexusOk", StageStatus.FAILED: "NexusDanger", StageStatus.RUNNING: "NexusAccent"}


class PipelineView(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self._rows: dict[str, tuple[BodyLabel, CaptionLabel, ProgressBar, CaptionLabel]] = {}
        for name in STAGE_NAMES:
            frame = QFrame(self)
            frame.setObjectName("NexusStageRow")
            h = QHBoxLayout(frame)
            h.setContentsMargins(10, 6, 10, 6)
            icon = BodyLabel(_ICON[StageStatus.PENDING], frame)
            icon.setFixedWidth(20)
            title = BodyLabel(name, frame)
            title.setMinimumWidth(170)
            status = CaptionLabel("Pending", frame)
            status.setMinimumWidth(80)
            bar = ProgressBar(frame)
            bar.setRange(0, 100)
            bar.setFixedWidth(160)
            dur = CaptionLabel("", frame)
            dur.setMinimumWidth(60)
            err = CaptionLabel("", frame)
            err.setObjectName("NexusDanger")
            for w in (icon, title, status, bar, dur):
                h.addWidget(w)
            h.addWidget(err, 1)
            lay.addWidget(frame)
            self._rows[name] = (icon, status, bar, dur, err)  # type: ignore[assignment]

    def update_stages(self, stages: list[Stage]) -> None:
        for s in stages:
            icon, status, bar, dur, err = self._rows[s.name]  # type: ignore[misc]
            icon.setText(_ICON[s.status])
            icon.setObjectName(_KIND.get(s.status, "NexusMuted"))
            icon.style().unpolish(icon)
            icon.style().polish(icon)
            status.setText(s.status.value)
            bar.setValue(int(s.progress))
            dur.setText(f"{s.duration:.1f}s" if s.duration else "")
            err.setText(s.error)

    def reset(self) -> None:
        self.update_stages([Stage(n) for n in STAGE_NAMES])
