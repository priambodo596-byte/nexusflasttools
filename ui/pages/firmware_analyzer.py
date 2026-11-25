"""Firmware Intelligence: analyzer, explorer tree, integrity scanner (JSON/HTML) and compatibility checker."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QWidget
from qfluentwidgets import BodyLabel, CheckBox, LineEdit, PrimaryPushButton, PushButton, TreeWidget
from PySide6.QtWidgets import QTreeWidgetItem

from core.devices.models import DeviceKind
from core.firmware.analyzer import FirmwareReport
from core.firmware.compatibility import Compat, Facts, check
from core.firmware.integrity import IntegrityReport
from ui.components.common import FilePicker, card, labeled, muted, output_box, row, tinted
from ui.components.progress_panel import ProgressPanel
from ui.context import UiContext
from ui.navigation import NavItem
from ui.pages.base_page import BasePage
from utils.file_utils import human_size
from workers.task_jobs import analysis_job, integrity_job


class FirmwareAnalyzerPage(BasePage):
    def __init__(self, item: NavItem, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(item, ctx, parent)
        self.report: FirmwareReport | None = None
        self.integrity: IntegrityReport | None = None

        c, lay = card("Source", self)
        self.source = FilePicker("Firmware folder or ZIP/.nfb archive (drag and drop supported)", "dir", parent=self)
        lay.addLayout(labeled("Source", self.source, self))
        pick_file = PushButton("Browse archive...", self)
        pick_file.clicked.connect(self._browse_archive)
        self.hashes = CheckBox("Compute SHA256 for every file (folders only)", self)
        self.analyze_btn = PrimaryPushButton("Analyze", self)
        self.analyze_btn.clicked.connect(self.analyze)
        self.integrity_btn = PushButton("Run integrity scan (folder)", self)
        self.integrity_btn.clicked.connect(self.run_integrity)
        lay.addLayout(row(pick_file, self.hashes, self.analyze_btn, self.integrity_btn))
        self.progress = ProgressPanel(self)
        lay.addWidget(self.progress)
        self.root.addWidget(c)

        c, lay = card("Analysis result", self)
        self.summary = output_box(self, 230)
        lay.addWidget(self.summary)
        lay.addWidget(muted("Values that are not present in the files are shown as Unknown; nothing is guessed.", self))
        self.root.addWidget(c)

        c, lay = card("Firmware Explorer", self)
        self.tree = TreeWidget(self)
        self.tree.setHeaderLabels(["Name", "Type", "Size", "Compression", "SHA256 / detail"])
        self.tree.setMinimumHeight(260)
        self.tree.setColumnWidth(0, 320)
        lay.addWidget(self.tree)
        self.root.addWidget(c)

        c, lay = card("Integrity report", self)
        self.integrity_out = output_box(self, 140)
        lay.addWidget(self.integrity_out)
        self.exp_json, self.exp_html = PushButton("Export JSON", self), PushButton("Export HTML", self)
        self.exp_json.clicked.connect(lambda: self.export("json"))
        self.exp_html.clicked.connect(lambda: self.export("html"))
        lay.addLayout(row(self.exp_json, self.exp_html))
        self.root.addWidget(c)

        c, lay = card("Compatibility checker", self)
        self.edits = {k: LineEdit(self) for k in ("model", "product", "platform", "chipset", "android_version", "build")}
        for k, e in self.edits.items():
            e.setPlaceholderText(f"Device {k.replace('_', ' ')} (leave empty if unknown)")
            lay.addLayout(labeled(k.replace("_", " ").title(), e, self))
        fill = PushButton("Fill from detected ADB device", self)
        fill.clicked.connect(self.fill_from_adb)
        run = PrimaryPushButton("Check compatibility", self)
        run.clicked.connect(self.check_compat)
        lay.addLayout(row(fill, run))
        self.compat_status = BodyLabel("", self)
        self.compat_out = output_box(self, 130)
        lay.addWidget(self.compat_status)
        lay.addWidget(self.compat_out)
        self.root.addWidget(c)
        self.root.addStretch(1)

    # ---- helpers
    def _browse_archive(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select firmware archive", "", "Archives (*.zip *.nfb);;All files (*)")
        if path:
            self.source.setText(path)

    def _src(self) -> Path | None:
        t = self.source.text()
        if not t or not Path(t).exists():
            self.ctx.toast("warning", "Select an existing folder or archive")
            return None
        return Path(t)

    # ---- analyze
    def analyze(self) -> None:
        src = self._src()
        if not src:
            return
        self.analyze_btn.setEnabled(False)
        self.progress.set_progress(0, "Analyzing", "")

        def ok(rep: FirmwareReport) -> None:
            self.analyze_btn.setEnabled(True)
            self.report = rep
            self.progress.set_progress(100, "Analysis complete", f"{len(rep.files)} files, {human_size(rep.total_size)}")
            self._show_report(rep)
            self.ctx.firmware_repo.add(src.name, str(src), rep.device_model, rep.build_number, rep.total_size,
                                       "Analysed")
            self.ctx.activity.add("firmware", f"Analysed {src.name} ({rep.firmware_type})")

        def fail(e: str) -> None:
            self.analyze_btn.setEnabled(True)
            self.progress.reset()
            self.summary.setPlainText(f"ERROR: {e}")
            self.ctx.toast("error", "Analysis failed", e)

        job = analysis_job(src, self.hashes.isChecked() and src.is_dir())
        self.run_task(f"Analyze {src.name}", "Firmware Analysis", job, ok, fail, timeout=600)

    def _show_report(self, r: FirmwareReport) -> None:
        lines = [f"Source: {r.source}  ({r.source_type})", f"Firmware type: {r.firmware_type}",
                 f"Device model: {r.device_model}", f"Product: {r.product}", f"Platform: {r.platform}",
                 f"Chipset: {r.chipset}", f"Android version: {r.android_version}", f"Build number: {r.build_number}",
                 f"Storage: {r.storage}", f"GPT: {r.gpt}", "", "Key images:"]
        lines += [f"  {k}: {v}" for k, v in r.key_images.items()]
        lines += ["", f"Partitions ({len(r.partitions)}): " + (", ".join(r.partitions) or "Unknown")]
        lines += [f"Note: {n}" for n in r.notes]
        self.summary.setPlainText("\n".join(lines))
        self.tree.clear()
        root = QTreeWidgetItem(self.tree, [Path(r.source).name, r.source_type, human_size(r.total_size), "", ""])
        nodes: dict[str, QTreeWidgetItem] = {"": root}
        for f in sorted(r.files, key=lambda x: x.path):
            parent_path, _, name = f.path.rpartition("/")
            parent = root
            acc = ""
            for part in filter(None, parent_path.split("/")):
                acc = f"{acc}/{part}" if acc else part
                if acc not in nodes:
                    nodes[acc] = QTreeWidgetItem(nodes.get(acc.rpartition("/")[0], root), [part, "folder", "", "", ""])
                parent = nodes[acc]
            detail = f.sha256 or "; ".join(f"{k}={v}" for k, v in f.detail.items())
            QTreeWidgetItem(parent, [name, f.kind, human_size(f.size), f.compression, detail])
        root.setExpanded(True)

    # ---- integrity
    def run_integrity(self) -> None:
        src = self._src()
        if not src:
            return
        if not src.is_dir():
            self.ctx.toast("info", "Integrity scan needs a folder", "Archives are CRC-checked by the Bundle Creator validator.")
            return
        self.progress.set_progress(0, "Hashing", "")

        def ok(rep: IntegrityReport) -> None:
            self.integrity = rep
            self.progress.set_progress(100, "Integrity scan complete", "")
            lines = [f"Result: {'OK' if rep.ok else 'PROBLEMS FOUND'}", f"Files: {len(rep.files)}",
                     f"Manifest checked: {'yes' if rep.manifest_checked else 'no manifest.json'}"]
            lines += [f"Missing: {m}" for m in rep.missing] + [f"Mismatch: {m}" for m in rep.mismatched]
            lines += [f"Problem: {p}" for p in rep.problems] + [f"Duplicates: {', '.join(g)}" for g in rep.duplicates]
            self.integrity_out.setPlainText("\n".join(lines))

        self.run_task(f"Integrity scan {src.name}", "Firmware Verification", integrity_job(src), ok,
                      lambda e: (self.progress.reset(), self.integrity_out.setPlainText(f"ERROR: {e}"),
                                 self.ctx.toast("error", "Integrity scan failed", e)), timeout=3600)

    def export(self, kind: str) -> None:
        if self.integrity is None:
            self.ctx.toast("warning", "Run an integrity scan first")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export report", str(self.ctx.boot.paths.reports_dir / f"integrity.{kind}"),
                                              f"{kind.upper()} (*.{kind})")
        if not path:
            return
        try:
            Path(path).write_text(self.integrity.to_json() if kind == "json" else self.integrity.to_html(), encoding="utf-8")
        except OSError as exc:
            self.ctx.toast("error", "Export failed", str(exc))
            return
        self.ctx.toast("success", "Report exported", path)

    # ---- compatibility
    def fill_from_adb(self) -> None:
        dev = next((d for d in self.ctx.devices.registry.snapshot() if d.kind is DeviceKind.ADB), None)
        if dev is None:
            self.ctx.toast("warning", "No ADB device detected")
            return

        def ok(info: dict) -> None:
            m = {"model": "Model", "product": "Codename", "platform": "Hardware Platform",
                 "android_version": "Android Version", "build": "Build Number"}
            for k, key in m.items():
                v = info.get(key, "")
                self.edits[k].setText("" if v == "Unknown" else v)
            self.ctx.toast("success", "Device facts loaded", "Chipset is not reported by ADB; enter it if known.")

        self.run_task("Read device facts", "Device Scanning", lambda _c: self.ctx.adb.device_info(dev.serial), ok,
                      timeout=60)

    def check_compat(self) -> None:
        if self.report is None:
            self.ctx.toast("warning", "Analyze a firmware first")
            return
        r = self.report
        dev = Facts(**{k: e.text().strip() for k, e in self.edits.items()})
        fw = Facts(r.device_model if r.device_model != "Unknown" else "", r.product if r.product != "Unknown" else "",
                   r.platform if r.platform != "Unknown" else "", r.chipset if r.chipset != "Unknown" else "",
                   r.android_version if r.android_version != "Unknown" else "",
                   r.build_number if r.build_number != "Unknown" else "")
        res = check(dev, fw)
        self.compat_status.setText(f"Result: {res.status.value}")
        tinted(self.compat_status, {Compat.COMPATIBLE: "ok", Compat.POTENTIAL: "warn", Compat.INCOMPATIBLE: "danger"}
               .get(res.status, "muted"))
        self.compat_out.setPlainText("\n".join(res.reasons))
