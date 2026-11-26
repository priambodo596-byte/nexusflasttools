"""Session history."""
from __future__ import annotations

import json

from PySide6.QtWidgets import QWidget
from qfluentwidgets import PushButton

from ui.components.common import card, fill_table, make_table, output_box, row
from ui.context import UiContext
from ui.navigation import NavItem
from ui.pages.base_page import BasePage


class SessionsPage(BasePage):
    def __init__(self, item: NavItem, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(item, ctx, parent)
        c, lay = card("Sessions", self)
        self.table = make_table(self, ["Session", "Started", "Finished", "Mode", "Result", "Simulated"], min_height=240)
        self.table.itemSelectionChanged.connect(self._show)
        lay.addWidget(self.table)
        refresh = PushButton("Refresh", self)
        refresh.clicked.connect(self.on_show)
        lay.addLayout(row(refresh))
        self.root.addWidget(c)
        c, lay = card("Details and complete log", self)
        self.detail = output_box(self, 300)
        lay.addWidget(self.detail)
        self.root.addWidget(c)
        self.root.addStretch(1)
        self.on_show()

    def on_show(self) -> None:
        fill_table(self.table, [(r["id"], r["started"], r["finished"] or "-", r["mode"], r["result"],
                                 "yes" if r["simulated"] else "no") for r in self.ctx.sessions.list()])

    def _show(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        s = self.ctx.sessions.get(self.table.item(rows[0].row(), 0).text())
        if s is None:
            return
        # Stored JSON passes through log redaction and may be damaged; show it raw instead of crashing the page.
        device = _loads(s["device_json"], {})
        parts = _loads(s["partitions_json"], [])
        parts_text = ", ".join(str(x) for x in parts) if isinstance(parts, list) and parts else "-"
        device_text = json.dumps(device) if device != {} or s["device_json"] in ("{}", "") else s["device_json"]
        self.detail.setPlainText(
            f"Session #{s['id']}\nMode: {s['mode']}   Simulated: {'yes' if s['simulated'] else 'no'}\n"
            f"Started: {s['started']}   Finished: {s['finished'] or '-'}   Result: {s['result']}\n"
            f"Firmware source: {s['firmware_source']}\nDevice: {device_text}\n"
            f"Selected partitions: {parts_text}\n\n{s['logs']}")


def _loads(text: str, default):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return default
