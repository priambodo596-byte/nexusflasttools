"""Compare two firmware packages."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QWidget
from qfluentwidgets import CheckBox, PrimaryPushButton

from core.firmware.analyzer import FirmwareReport, analyze
from core.firmware.comparator import compare
from ui.components.common import FilePicker, card, labeled, muted, output_box, row
from ui.context import UiContext
from ui.navigation import NavItem
from ui.pages.base_page import BasePage
from utils.file_utils import human_size


class FirmwareComparatorPage(BasePage):
    def __init__(self, item: NavItem, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(item, ctx, parent)
        c, lay = card("Firmware A and B", self)
        self.a = FilePicker("Firmware A (folder or archive)", "dir", parent=self)
        self.b = FilePicker("Firmware B (folder or archive)", "dir", parent=self)
        lay.addLayout(labeled("Firmware A", self.a, self))
        lay.addLayout(labeled("Firmware B", self.b, self))
        self.hashes = CheckBox("Compare SHA256 (folders only; slower but conclusive)", self)
        self.hashes.setChecked(True)
        self.btn = PrimaryPushButton("Compare", self)
        self.btn.clicked.connect(self.run)
        lay.addLayout(row(self.hashes, self.btn))
        lay.addWidget(muted("Archives are compared by name and size only; same size without hashes is reported as "
                            "'unverified', never as identical.", self))
        self.root.addWidget(c)
        c, lay = card("Differences", self)
        self.out = output_box(self, 420)
        lay.addWidget(self.out)
        self.root.addWidget(c)
        self.root.addStretch(1)

    def run(self) -> None:
        ta, tb = self.a.text().strip(), self.b.text().strip()
        if not ta or not tb:       # an empty field must never fall back to "." (the current working directory)
            self.ctx.toast("warning", "Select both firmware sources")
            return
        pa, pb = Path(ta), Path(tb)
        if not pa.exists() or not pb.exists():
            self.ctx.toast("warning", "Firmware source not found", f"A: {pa}\nB: {pb}")
            return
        hashes = self.hashes.isChecked()
        self.btn.setEnabled(False)

        def job(c) -> tuple[FirmwareReport, FirmwareReport]:
            c.log("Analyzing A")
            ra = analyze(pa, hashes and pa.is_dir(), c.cancel_event, lambda p, m: c.progress(p / 2, m))
            c.log("Analyzing B")
            rb = analyze(pb, hashes and pb.is_dir(), c.cancel_event, lambda p, m: c.progress(50 + p / 2, m))
            return ra, rb

        def ok(res) -> None:
            self.btn.setEnabled(True)
            ra, rb = res
            d = compare(ra, rb)
            L = [f"A: {ra.source}  ({len(ra.files)} files)", f"B: {rb.source}  ({len(rb.files)} files)", "",
                 "RESULT: " + ("no differences found" if d.identical else "DIFFERENCES FOUND"), ""]
            L += ["Metadata differences:"] + [f"  {k}: A='{x}'  B='{y}'" for k, x, y in d.metadata_diff]
            L += ["Partitions missing in B:"] + [f"  {p}" for p in d.missing_partitions_in_b]
            L += ["Partitions missing in A:"] + [f"  {p}" for p in d.missing_partitions_in_a]
            L += ["Only in A:"] + [f"  {p}" for p in d.only_a] + ["Only in B:"] + [f"  {p}" for p in d.only_b]
            L += ["Size differences:"] + [f"  {p}: {human_size(x)} vs {human_size(y)}" for p, x, y in d.size_diff]
            L += ["Hash differences:"] + [f"  {p}: {x[:12]}... vs {y[:12]}..." for p, x, y in d.hash_diff]
            L += ["Same size, content not verified (no hashes):"] + [f"  {p}" for p in d.hash_unverified]
            self.out.setPlainText("\n".join(L))

        def fail(e: str) -> None:
            self.btn.setEnabled(True)
            self.out.setPlainText(f"ERROR: {e}")
            self.ctx.toast("error", "Comparison failed", e)

        self.run_task("Compare firmware", "Firmware Analysis", job, ok, fail, timeout=3600)
