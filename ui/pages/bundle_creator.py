"""Firmware Bundle Creator: metadata form, source list, preview, byte-accurate packaging, validation, presets."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QListWidget, QWidget
from qfluentwidgets import (
    BodyLabel, CheckBox, ComboBox, LineEdit, PlainTextEdit, PrimaryPushButton, PushButton, SpinBox)

from core.errors import NexusError
from core.packaging.archive_validator import validate_bundle
from core.packaging.bundle_creator import BundleResult, BundleSpec, PackProgress, plan_items
from core.packaging.manifest_generator import ProjectInfo
from ui.components.common import FilePicker, card, fill_table, labeled, make_table, muted, output_box, row
from ui.components.progress_panel import ProgressPanel
from ui.context import UiContext
from ui.navigation import NavItem
from ui.pages.base_page import BasePage
from utils import validators
from utils.file_utils import human_size
from workers.task_jobs import packaging_job

FIELDS = (("project_name", "Project name *"), ("manufacturer", "Device manufacturer *"), ("device_model", "Device model *"),
          ("firmware_version", "Firmware version *"), ("region", "Region"), ("android_version", "Android version"),
          ("build_number", "Build number"), ("author", "Author"))


class BundleCreatorPage(BasePage):
    def __init__(self, item: NavItem, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(item, ctx, parent)
        self.task = None

        c, lay = card("Project", self)
        self.edits = {k: LineEdit(self) for k, _ in FIELDS}
        for k, label in FIELDS:
            lay.addLayout(labeled(label, self.edits[k], self))
        self.desc = PlainTextEdit(self)
        self.desc.setPlaceholderText("Description")
        self.desc.setFixedHeight(70)
        lay.addWidget(self.desc)
        self.root.addWidget(c)

        c, lay = card("Files", self)
        self.sources = QListWidget(self)
        self.sources.setAcceptDrops(True)
        self.sources.setMinimumHeight(110)
        self.sources.setAcceptDrops(False)
        lay.addWidget(self.sources)
        add_f, add_d, rm = PushButton("Add files", self), PushButton("Add folder", self), PushButton("Remove selected", self)
        add_f.clicked.connect(self.add_files)
        add_d.clicked.connect(self.add_folder)
        rm.clicked.connect(lambda: [self.sources.takeItem(self.sources.row(i)) for i in self.sources.selectedItems()])
        self.drop = FilePicker("...or drag a file/folder here, then press Enter", "file", parent=self)
        self.drop.edit.returnPressed.connect(self._add_dropped)
        self.drop.edit.editingFinished.connect(self._add_dropped)
        lay.addLayout(row(add_f, add_d, rm))
        lay.addWidget(self.drop)
        self.exclude = LineEdit(self)
        self.exclude.setPlaceholderText("Exclude patterns, comma separated (e.g. *.log, Thumbs.db)")
        lay.addLayout(labeled("Exclude", self.exclude, self))
        self.root.addWidget(c)

        c, lay = card("Output", self)
        self.fmt = ComboBox(self)
        self.fmt.addItem("Nexus Firmware Bundle (.nfb)", userData="nfb")
        self.fmt.addItem("ZIP archive (.zip)", userData="zip")
        lay.addLayout(labeled("Format", self.fmt, self))
        lay.addWidget(muted("These containers are for Nexus Flash Studio. They are NOT recovery-flashable ZIPs and NOT "
                            "Sony FTF files (FTF is not implemented).", self))
        self.level = SpinBox(self)
        self.level.setRange(0, 9)
        self.level.setValue(6)
        lay.addLayout(labeled("Compression level (0-9)", self.level, self))
        self.outdir = FilePicker("Output directory", "dir", parent=self)
        self.outdir.setText(str(ctx.output_dir() / "bundles"))
        lay.addLayout(labeled("Output directory", self.outdir, self))
        self.overwrite = CheckBox("Overwrite if the output file exists", self)
        lay.addWidget(self.overwrite)
        self.root.addWidget(c)

        c, lay = card("Packaging preview", self)
        self.preview_btn = PushButton("Preview", self)
        self.preview_btn.clicked.connect(self.preview)
        lay.addLayout(row(self.preview_btn))
        self.table = make_table(self, ["Archive path", "Size", "Source"], stretch_col=2, min_height=170)
        lay.addWidget(self.table)
        self.preview_info = BodyLabel("", self)
        lay.addWidget(self.preview_info)
        self.root.addWidget(c)

        c, lay = card("Create", self)
        self.create_btn = PrimaryPushButton("Create bundle", self)
        self.cancel_btn = PushButton("Cancel", self)
        self.cancel_btn.setEnabled(False)
        self.create_btn.clicked.connect(self.create)
        self.cancel_btn.clicked.connect(lambda: self.task and self.ctx.tasks.cancel(self.task.id))
        self.validate_btn = PushButton("Validate existing bundle...", self)
        self.validate_btn.clicked.connect(self.validate_existing)
        lay.addLayout(row(self.create_btn, self.cancel_btn, self.validate_btn))
        self.progress = ProgressPanel(self)
        lay.addWidget(self.progress)
        self.stats = BodyLabel("", self)
        lay.addWidget(self.stats)
        self.result = output_box(self, 130)
        lay.addWidget(self.result)
        self.preset_box = ComboBox(self)
        sp, lp = PushButton("Save preset", self), PushButton("Load preset", self)
        sp.clicked.connect(self.save_preset)
        lp.clicked.connect(self.load_preset)
        lay.addLayout(row(self.preset_box, lp, sp))
        self.root.addWidget(c)
        self.root.addStretch(1)
        self._refresh_presets()

    # ---- sources
    def _add(self, path: str) -> None:
        p = Path(path)
        if not p.exists():
            self.ctx.toast("warning", "Path not found", path)
        elif path not in [self.sources.item(i).text() for i in range(self.sources.count())]:
            self.sources.addItem(path)

    def add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Add files")
        for p in paths:
            self._add(p)

    def add_folder(self) -> None:
        p = QFileDialog.getExistingDirectory(self, "Add folder")
        if p:
            self._add(p)

    def _add_dropped(self) -> None:
        t = self.drop.text()
        if t:
            self._add(t)
            self.drop.edit.clear()

    # ---- spec
    def _spec(self) -> BundleSpec:
        v = {k: e.text().strip() for k, e in self.edits.items()}
        for k, label in FIELDS:
            if label.endswith("*"):
                validators.non_empty(v[k], label.rstrip(" *"))
        info = ProjectInfo(**v, description=self.desc.toPlainText().strip())
        srcs = [Path(self.sources.item(i).text()) for i in range(self.sources.count())]
        if not srcs:
            raise ValueError("Add at least one file or folder.")
        out = validators.non_empty(self.outdir.text(), "Output directory", 500)
        pats = [p.strip() for p in self.exclude.text().split(",") if p.strip()]
        return BundleSpec(info, srcs, Path(out), self.fmt.currentData(), self.level.value(), pats, True,
                          self.overwrite.isChecked())

    def preview(self) -> None:
        try:
            spec = self._spec()
        except ValueError as exc:
            self.ctx.toast("warning", "Check the form", str(exc))
            return

        def ok(items) -> None:
            fill_table(self.table, [(i.arcname, human_size(i.size), str(i.source)) for i in items])
            self.preview_info.setText(f"{len(items)} files, {human_size(sum(i.size for i in items))} uncompressed. "
                                      f"manifest.json, metadata.json, checksums.sha256 and README.md will be added.")

        self.run_task("Packaging preview", "Archive Creation", lambda _c: plan_items(spec), ok,
                      lambda e: (self.preview_info.setText(f"ERROR: {e}"), self.ctx.toast("error", "Preview failed", e)))

    # ---- create
    def create(self) -> None:
        try:
            spec = self._spec()
        except ValueError as exc:
            self.ctx.toast("warning", "Check the form", str(exc))
            return
        self.create_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.result.clear()
        self.progress.set_progress(0, "Packaging", "")

        job = packaging_job(spec)
        self.task = self.run_task(f"Create bundle {spec.info.project_name}", "Archive Creation", job, self._ok, self._fail,
                              on_cancel=self._cancelled)
        # live byte progress comes from the task's progress events
        self.ctx.events.task_updated.connect(self._on_task)

    def _on_task(self, t) -> None:
        if self.task is not None and t.id == self.task.id and t.status.value in ("RUNNING", "PAUSED"):
            self.progress.set_progress(t.progress, "Packaging", t.message)

    def _end(self) -> None:
        self.create_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        try:
            self.ctx.events.task_updated.disconnect(self._on_task)
        except (RuntimeError, TypeError):
            pass
        self.task = None

    def _cancelled(self) -> None:
        self._end()
        self.progress.reset()
        self.ctx.toast("info", "Bundle creation cancelled", "The partial temporary file was removed.")

    def _ok(self, res: BundleResult) -> None:
        self._end()
        p: PackProgress = res.progress
        self.progress.set_progress(100, "Done", f"{p.processed_files}/{p.total_files} files")
        self.stats.setText(f"Files: {p.processed_files}/{p.total_files}   Size: {human_size(p.processed_bytes)}   "
                           f"Compressed: {human_size(p.compressed_bytes)}   Ratio: {p.ratio:.2f}   Time: {p.elapsed:.1f}s")
        v = res.validation
        self.result.setPlainText(f"Created: {res.path}\nValidation: {'OK' if v.ok else 'FAILED'} "
                                 f"({v.checked_files} files verified)\n" + "\n".join(v.issues))
        self.ctx.firmware_repo.add(res.path.name, str(res.path), self.edits["device_model"].text(),
                                   self.edits["firmware_version"].text(), res.path.stat().st_size,
                                   "Verified" if v.ok else "Failed")
        self.ctx.toast("success" if v.ok else "error", "Bundle created" if v.ok else "Bundle validation failed", str(res.path))

    def _fail(self, err: str) -> None:
        self._end()
        self.progress.reset()
        self.result.setPlainText(f"ERROR: {err}")
        self.ctx.toast("error", "Packaging failed", err)

    def validate_existing(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select bundle", "", "Bundles (*.nfb *.zip);;All files (*)")
        if not path:
            return

        def ok(v) -> None:
            self.result.setPlainText(f"{path}\nValidation: {'OK' if v.ok else 'FAILED'}  ({v.checked_files} files verified)\n"
                                     + "\n".join(v.issues) + ("\nProject: " + str(v.metadata.get("project_name", "?")) if v.metadata else ""))

        self.run_task("Validate bundle", "Firmware Verification", lambda _c: validate_bundle(Path(path)), ok,
                      lambda e: self.ctx.toast("error", "Validation failed", e), timeout=3600)

    # ---- presets (configuration only)
    def _refresh_presets(self) -> None:
        self.preset_box.clear()
        for r in self.ctx.presets.list("bundle"):
            self.preset_box.addItem(r["name"], userData=r["name"])

    def save_preset(self) -> None:
        name = self.edits["project_name"].text().strip() or "bundle-preset"
        data = {"fields": {k: e.text() for k, e in self.edits.items()}, "description": self.desc.toPlainText(),
                "sources": [self.sources.item(i).text() for i in range(self.sources.count())],
                "format": self.fmt.currentData(), "level": self.level.value(), "exclude": self.exclude.text(),
                "outdir": self.outdir.text()}
        self.ctx.presets.save(name, "bundle", data)
        self._refresh_presets()
        self.ctx.toast("success", "Preset saved", name)

    def load_preset(self) -> None:
        d = self.ctx.presets.load(self.preset_box.currentData() or "")
        if not d:
            self.ctx.toast("warning", "No preset selected")
            return
        for k, v in d.get("fields", {}).items():
            if k in self.edits:
                self.edits[k].setText(v)
        self.desc.setPlainText(d.get("description", ""))
        self.sources.clear()
        missing = []
        for s in d.get("sources", []):         # re-validate: files may have moved since the preset was saved
            (self._add if Path(s).exists() else missing.append)(s)
        self.fmt.setCurrentIndex(max(self.fmt.findData(d.get("format", "nfb")), 0))
        self.level.setValue(int(d.get("level", 6)))
        self.exclude.setText(d.get("exclude", ""))
        self.outdir.setText(d.get("outdir", ""))
        if missing:
            self.ctx.toast("warning", "Some files no longer exist", ", ".join(missing[:3]))
