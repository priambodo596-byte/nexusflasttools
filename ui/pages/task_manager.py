"""Task Manager: live task table, cancel/pause/resume/retry, log export, persisted history."""
from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFileDialog, QWidget
from qfluentwidgets import PushButton

from core.errors import NexusError
from services.task_service import Task, TaskStatus
from ui.components.common import card, fill_table, make_table, muted, row
from ui.context import UiContext
from ui.navigation import NavItem
from ui.pages.base_page import BasePage
from utils.file_utils import human_duration

HEAD = ["ID", "Name", "Type", "Started", "Duration", "Progress", "Status", "Error"]


class TaskManagerPage(BasePage):
    def __init__(self, item: NavItem, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(item, ctx, parent)
        c, lay = card("Tasks (this session)", self)
        self.table = make_table(self, HEAD, stretch_col=7, min_height=260)
        lay.addWidget(self.table)
        self.btns = {}
        for text, fn in (("Cancel", self.cancel), ("Pause", self.pause), ("Resume", self.resume),
                         ("Retry failed", self.retry), ("Export task log", self.export)):
            b = PushButton(text, self)
            b.clicked.connect(fn)
            self.btns[text] = b
        lay.addLayout(row(*self.btns.values()))
        lay.addWidget(muted("Pause/cancel are cooperative: a task stops at its next safe point. Destructive hardware "
                            "operations are never retried automatically; start them again manually.", self))
        self.root.addWidget(c)

        c, lay = card("Task history (saved)", self)
        self.hist = make_table(self, ["ID", "Name", "Type", "Status", "Started", "Finished", "Error"], stretch_col=6, min_height=200)
        lay.addWidget(self.hist)
        self.root.addWidget(c)
        self.root.addStretch(1)

        self._dirty = True
        self._timer = QTimer(self)
        self._timer.setInterval(400)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        ctx.events.task_updated.connect(lambda _t: setattr(self, "_dirty", True))

    def on_show(self) -> None:
        self._dirty = True
        self._load_history()

    def _tick(self) -> None:
        if self._dirty and self.isVisible():
            self._dirty = False
            self._refresh()

    def _refresh(self) -> None:
        sel = self._selected_id()
        tasks = self.ctx.tasks.list()
        fill_table(self.table, [(t.id, t.name, t.type, t.started_at.strftime("%H:%M:%S") if t.started_at else "-",
                                 human_duration(t.duration), f"{t.progress:.0f}%", t.status.value, t.error) for t in tasks])
        if sel:
            for r in range(self.table.rowCount()):
                if self.table.item(r, 0).text() == sel:
                    self.table.selectRow(r)
        if any(t.status in (TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED) for t in tasks):
            self._load_history()

    def _load_history(self) -> None:
        fill_table(self.hist, [(r["id"], r["name"], r["type"], r["status"], r["started"] or "-", r["finished"] or "-",
                                r["error"]) for r in self.ctx.task_history.history(100)])

    def _selected_id(self) -> str | None:
        rows = self.table.selectionModel().selectedRows()
        return self.table.item(rows[0].row(), 0).text() if rows else None

    def _task(self) -> Task | None:
        tid = self._selected_id()
        t = self.ctx.tasks.get(tid) if tid else None
        if t is None:
            self.ctx.toast("warning", "Select a task first")
        return t

    def cancel(self) -> None:
        if t := self._task():
            self.ctx.tasks.cancel(t.id)

    def pause(self) -> None:
        if t := self._task():
            self.ctx.tasks.pause(t.id)

    def resume(self) -> None:
        if t := self._task():
            self.ctx.tasks.resume(t.id)

    def retry(self) -> None:
        if t := self._task():
            try:
                self.ctx.tasks.retry(t.id)
            except (ValueError, NexusError) as exc:
                self.ctx.toast("warning", "Cannot retry", getattr(exc, "detail", "") or str(exc))

    def export(self) -> None:
        t = self._task()
        if not t:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export task log", f"task_{t.id}.log", "Log (*.log *.txt)")
        if path:
            from pathlib import Path
            try:
                self.ctx.tasks.export_log(t.id, Path(path))
                self.ctx.toast("success", "Task log exported", path)
            except OSError as exc:
                self.ctx.toast("error", "Export failed", str(exc))
