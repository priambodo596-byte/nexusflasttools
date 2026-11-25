"""Shared page base: scrollable body, title, background task helper that returns results on the GUI thread."""
from __future__ import annotations

import logging
from typing import Any, Callable

from PySide6.QtWidgets import QFrame, QScrollArea, QVBoxLayout, QWidget
from qfluentwidgets import CaptionLabel, TitleLabel

from services.task_dispatch import dispatch_result
from services.task_service import Task, TaskContext
from ui.context import UiContext
from ui.navigation import NavItem
from ui.theme.design_tokens import SPACING

log = logging.getLogger(__name__)


class BasePage(QWidget):
    """objectName is required by FluentWindow. `self.root` is the content layout subclasses fill."""

    def __init__(self, item: NavItem, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName(f"page_{item.key}")
        self.nav_item, self.ctx = item, ctx
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea{background:transparent;border:none}")
        body = QWidget()
        body.setObjectName("pageBody")
        body.setStyleSheet("QWidget#pageBody{background:transparent}")
        scroll.setWidget(body)
        outer.addWidget(scroll)
        self.root = QVBoxLayout(body)
        m = SPACING["lg"]
        self.root.setContentsMargins(m, m, m, m)
        self.root.setSpacing(SPACING["md"])
        self.root.addWidget(TitleLabel(item.title, body))
        if item.description:
            cap = CaptionLabel(item.description, body)
            cap.setWordWrap(True)
            self.root.addWidget(cap)

    def on_show(self) -> None:
        """Hook called when the page becomes visible."""

    def run_task(self, name: str, type_: str, fn: Callable[[TaskContext], Any],
                 on_ok: Callable[[Any], None] | None = None, on_fail: Callable[[str], None] | None = None,
                 destructive: bool = False, timeout: float | None = None,
                 on_cancel: Callable[[], None] | None = None, internal: bool = False) -> Task:
        """Run `fn` on a worker thread; callbacks run on the GUI thread. Errors are shown, never swallowed."""

        def done(task: Task) -> None:
            def ui() -> None:
                try:
                    # A page that only handles failure is still told about cancellation (so its buttons are
                    # re-enabled even when the task was cancelled from the Task Manager).
                    fail = on_fail or (lambda e: self.ctx.toast("error", f"{name} failed", e))
                    cancel = on_cancel or ((lambda: on_fail("Cancelled by user")) if on_fail
                                           else (lambda: self.ctx.toast("info", f"{name} cancelled")))
                    dispatch_result(task, on_ok, fail, cancel)
                except RuntimeError:
                    log.debug("Page was destroyed before task callback ran")
                except Exception:
                    log.exception("UI callback for task %s failed", name)
                    self.ctx.toast("error", f"{name}: UI error", "See the log for details.")
            self.ctx.ui.post(ui)

        return self.ctx.tasks.submit(name, type_, fn, destructive, timeout, on_done=done, internal=internal)
