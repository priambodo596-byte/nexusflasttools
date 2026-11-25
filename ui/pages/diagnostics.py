"""Driver & Diagnostics center plus the Smart Recovery Assistant (advice only)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QWidget
from qfluentwidgets import PlainTextEdit, PrimaryPushButton, PushButton

from core.diagnostics.recovery_assistant import advise
from core.diagnostics.system_check import DiagnosticReport, export_report, open_device_manager, run_diagnostics
from ui.components.common import card, make_table, fill_table, muted, output_box, row
from ui.context import UiContext
from ui.navigation import NavItem
from ui.pages.base_page import BasePage


class DiagnosticsPage(BasePage):
    def __init__(self, item: NavItem, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(item, ctx, parent)
        self.report: DiagnosticReport | None = None
        c, lay = card("System diagnostics", self)
        scan = PrimaryPushButton("Scan System", self)
        refresh = PushButton("Refresh Devices", self)
        dm = PushButton("Open Device Manager", self)
        exp = PushButton("Export Diagnostic Report", self)
        scan.clicked.connect(self.scan)
        refresh.clicked.connect(ctx.monitor.request_scan)
        dm.clicked.connect(self.open_dm)
        exp.clicked.connect(self.export)
        lay.addLayout(row(scan, refresh, dm, exp))
        lay.addWidget(muted("Diagnostics only read system state. No driver is installed and no configuration is "
                            "changed; use Windows Device Manager for driver changes.", self))
        self.out = output_box(self, 260)
        lay.addWidget(self.out)
        self.root.addWidget(c)

        c, lay = card("USB / COM devices", self)
        self.table = make_table(self, ["Type", "Label", "VID:PID", "Vendor (from VID)", "Serial", "Port / note"], stretch_col=5, min_height=180)
        lay.addWidget(self.table)
        self.root.addWidget(c)

        c, lay = card("Smart Recovery Assistant", self)
        self.log_in = PlainTextEdit(self)
        self.log_in.setPlaceholderText("Paste an error / log excerpt from a failed operation")
        self.log_in.setFixedHeight(110)
        lay.addWidget(self.log_in)
        an = PushButton("Analyze", self)
        an.clicked.connect(self.analyze)
        lay.addLayout(row(an))
        self.advice = output_box(self, 140)
        lay.addWidget(self.advice)
        lay.addWidget(muted("The assistant only suggests; it never performs a repair on its own.", self))
        self.root.addWidget(c)
        self.root.addStretch(1)

    def scan(self) -> None:
        s = self.ctx.settings
        self.out.setPlainText("Scanning...")
        self.run_task("Diagnostic scan", "Diagnostic Scan", lambda _c: run_diagnostics(s.adb_path, s.fastboot_path),
                      self._show, lambda e: (self.out.setPlainText(f"ERROR: {e}"), self.ctx.toast("error", "Scan failed", e)),
                      timeout=120)

    def _show(self, r: DiagnosticReport) -> None:
        self.report = r
        L = [f"Python {r.python['version']} ({'supported' if r.python['supported'] else 'UNSUPPORTED'})  {r.python['executable']}",
             f"Platform: {r.platform['system']} {r.platform['release']} {r.platform['machine']}", "", "Tools:"]
        L += [f"  {t['name']}: " + (f"{t['version']}  ({t['path']})" if t['found'] else f"NOT FOUND - {t['detail']}") for t in r.tools]
        L += ["", "Dependencies:"] + [f"  {'OK     ' if d['installed'] else 'MISSING'} {d['requirement']}"
                                       + ("" if d["required"] else " (optional)") for d in r.dependencies]
        L += ["", "Driver status:"] + [f"  {d}" for d in r.drivers]
        L += ["", "Issues:"] + ([f"  - {i}" for i in r.issues] or ["  none"])
        self.out.setPlainText("\n".join(L))
        rows = [("USB", d["label"], d["vid_pid"], d["vendor"], d["serial"], d["note"]) for d in r.usb_devices]
        rows += [("COM", d["label"], d["vid_pid"], d["vendor"], d["serial"], d.get("port", "")) for d in r.com_ports]
        fill_table(self.table, rows)

    def open_dm(self) -> None:
        try:
            if not open_device_manager():
                self.ctx.toast("info", "Device Manager is Windows-only")
        except OSError as exc:
            self.ctx.toast("error", "Could not open Device Manager", str(exc))

    def export(self) -> None:
        if self.report is None:
            self.ctx.toast("warning", "Run Scan System first")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export diagnostic report",
                                              str(self.ctx.boot.paths.reports_dir / "diagnostics.json"), "JSON (*.json)")
        if path:
            try:
                export_report(self.report, Path(path))
                self.ctx.toast("success", "Report exported", path)
            except OSError as exc:
                self.ctx.toast("error", "Export failed", str(exc))

    def analyze(self) -> None:
        a = advise(self.log_in.toPlainText())
        self.advice.setPlainText(f"Category: {a.category.value}\nError description: {a.error_description}\n"
                                 f"Possible cause: {a.possible_cause}\nRecommended diagnostic: {a.recommended_diagnostic}\n"
                                 f"Safe next step: {a.safe_next_step}")
