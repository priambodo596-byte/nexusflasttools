"""System Clone page (SC-05): snapshot sources, snapshot list, Digital Twin storage map and Partition Explorer.

Read-only toward devices: it reads properties / partition tables or imports an offline folder, never writes to a
device. Work runs through ``BasePage.run_task`` (so it shows up in the Task Manager) using ``CloneService``.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QToolTip, QWidget
from qfluentwidgets import BodyLabel, CheckBox, ComboBox, LineEdit, PrimaryPushButton, PushButton, isDarkTheme

from core.clone.models import IntegrityStatus, PartitionEntry, SystemSnapshot
from core.devices.models import DeviceKind
from ui.components.common import FilePicker, card, fill_table, labeled, make_table, muted, output_box, row
from ui.components.confirmation_dialog import confirm
from ui.components.device_picker import DevicePicker
from ui.navigation import NavItem
from ui.pages.base_page import BasePage
from ui.theme.design_tokens import DARK, LIGHT
from utils.file_utils import human_size

TASK_TYPE = "System Clone"


def _fmt_size(n: int | None) -> str:
    return human_size(n) if n else "Unknown"


class StorageMap(QWidget):
    """Digital Twin: one bar, one segment per partition, width proportional to size, colour = integrity status."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(64)
        self.setMouseTracking(True)
        self._parts: list[PartitionEntry] = []
        self._rects: list[tuple[QRectF, PartitionEntry]] = []

    def set_partitions(self, parts: list[PartitionEntry]) -> None:
        self._parts = [p for p in parts if p.size_bytes]
        self.update()

    def _colour(self, p: PartitionEntry) -> QColor:
        pal = DARK if isDarkTheme() else LIGHT
        if p.integrity is IntegrityStatus.VERIFIED:
            return QColor(pal.success)
        if p.integrity is IntegrityStatus.MISMATCH:
            return QColor(pal.danger)
        if p.integrity is IntegrityStatus.MISSING:
            return QColor(pal.warning)
        if p.integrity is IntegrityStatus.HASHED:
            return QColor(pal.accent)
        neutral = QColor(pal.text_secondary)
        neutral.setAlpha(110)
        return neutral

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt API)
        pal = DARK if isDarkTheme() else LIGHT
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._rects = []
        full = float(max(1, self.width() - 2))
        if not self._parts:
            painter.setPen(QColor(pal.text_secondary))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No partition sizes to display")
            return
        total = float(sum(p.size_bytes or 0 for p in self._parts))
        widths = [max(3.0, (p.size_bytes or 0) / total * full) for p in self._parts]
        scale = full / sum(widths)
        x, top, height = 1.0, 6.0, float(self.height()) - 12.0
        painter.setPen(QPen(QColor(pal.bg_primary), 1))
        for p, w in zip(self._parts, widths):
            rect = QRectF(x, top, max(1.0, w * scale), height)
            painter.setBrush(self._colour(p))
            painter.drawRoundedRect(rect, 2, 2)
            self._rects.append((rect, p))
            x += w * scale

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position()
        for rect, p in self._rects:
            if rect.contains(pos):
                slot = f" ({p.slot})" if p.slot else ""
                QToolTip.showText(event.globalPosition().toPoint(),
                                  f"{p.name}{slot}\n{_fmt_size(p.size_bytes)}\n{p.integrity.value}", self)
                return
        QToolTip.hideText()


class SystemClonePage(BasePage):
    def __init__(self, item: NavItem, ctx, parent: QWidget | None = None) -> None:
        super().__init__(item, ctx, parent)
        self._snap: SystemSnapshot | None = None
        self._ids: list[str] = []
        self._busy = False

        # ---- sources
        c, lay = card("Create a snapshot", self)
        self.picker = DevicePicker((DeviceKind.ADB, DeviceKind.FASTBOOT), self)
        self.read_btn = PrimaryPushButton("Read device (read-only)", self)
        self.read_btn.clicked.connect(self.read_device)
        lay.addLayout(labeled("Connected device", self.picker, self))
        lay.addLayout(row(self.read_btn))
        self.folder = FilePicker("Firmware / backup folder (scatter file or image files)", "dir", parent=self)
        self.import_btn = PushButton("Import offline folder", self)
        self.import_btn.clicked.connect(self.import_folder)
        lay.addLayout(labeled("Offline folder", self.folder, self))
        lay.addLayout(row(self.import_btn))
        lay.addWidget(muted("Live reading collects device properties and the partition table only. Partition images "
                            "are never read from a device, and nothing is written to it.", self))
        self.status = muted("", self)
        lay.addWidget(self.status)
        self.root.addWidget(c)
        ctx.events.devices_snapshot.connect(self.picker.set_devices)
        self.picker.set_devices(ctx.devices.registry.snapshot())

        # ---- snapshot list
        c, lay = card("Snapshots", self)
        self.snap_table = make_table(self, ["Label", "Source", "Device", "Chipset", "Size", "Created"],
                                     stretch_col=0, min_height=150)
        self.snap_table.itemSelectionChanged.connect(self._on_select)
        lay.addWidget(self.snap_table)
        self.verify_btn = PushButton("Verify image integrity", self)
        self.verify_btn.clicked.connect(self.verify)
        self.delete_btn = PushButton("Delete snapshot", self)
        self.delete_btn.clicked.connect(self.delete)
        refresh = PushButton("Refresh", self)
        refresh.clicked.connect(self.refresh)
        lay.addLayout(row(self.verify_btn, self.delete_btn, refresh))
        self.root.addWidget(c)

        # ---- digital twin
        c, lay = card("Digital Twin", self)
        self.twin_info = BodyLabel("Select or create a snapshot.", self)
        self.twin_info.setWordWrap(True)
        lay.addWidget(self.twin_info)
        self.map = StorageMap(self)
        lay.addWidget(self.map)
        lay.addWidget(muted("Segment width = partition size. Green: verified, blue: hashed, red: mismatch, amber: "
                            "image missing, grey: not hashed. Hover a segment for details.", self))
        self.root.addWidget(c)

        # ---- partition explorer
        c, lay = card("Partition Explorer", self)
        self.filter = LineEdit(self)
        self.filter.setPlaceholderText("Filter by partition name")
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self._fill_partitions)
        lay.addWidget(self.filter)
        self.part_table = make_table(self, ["Partition", "Slot", "Size", "Image", "SHA-256", "Integrity", "Notes"],
                                     stretch_col=6, min_height=260)
        lay.addWidget(self.part_table)
        self.root.addWidget(c)

        # ---- compatibility + migration plan
        c, lay = card("Compatibility and Migration Plan", self)
        self.target_combo = ComboBox(self)
        self.target_combo.setMinimumWidth(320)
        lay.addLayout(labeled("Target snapshot", self.target_combo, self))
        self.plan_btn = PushButton("Analyze: selected snapshot (source) to target", self)
        self.plan_btn.clicked.connect(self.make_plan)
        lay.addLayout(row(self.plan_btn))
        self.verdict_lbl = BodyLabel("Select a source snapshot above and a target snapshot here "
                                     "(read the target device first with 'Read device').", self)
        self.verdict_lbl.setWordWrap(True)
        lay.addWidget(self.verdict_lbl)
        self.plan_table = make_table(self, ["Action", "Partition", "Slot", "Risk", "Reason"],
                                     stretch_col=4, min_height=200)
        lay.addWidget(self.plan_table)
        self.plan_notes = output_box(self, 110)
        lay.addWidget(self.plan_notes)
        lay.addWidget(muted("The plan is a document only: this tool does not execute it. Identity and calibration "
                            "partitions are always excluded.", self))
        self.root.addWidget(c)

        # ---- compare + export
        c, lay = card("Compare and Export", self)
        self.compare_btn = PushButton("Compare selected snapshot with target", self)
        self.compare_btn.clicked.connect(self.compare)
        lay.addLayout(row(self.compare_btn))
        self.diff_box = output_box(self, 150)
        lay.addWidget(self.diff_box)
        self.out_dir = FilePicker("Output folder for the migration package", "dir", parent=self)
        self.out_dir.setText(str(ctx.output_dir()))
        lay.addLayout(labeled("Output folder", self.out_dir, self))
        self.with_images = CheckBox("Include images (identity / calibration partitions are never packaged)", self)
        self.with_images.setChecked(True)
        self.with_plan = CheckBox("Include plan and comparison with the target snapshot", self)
        self.with_plan.setChecked(True)
        self.export_btn = PrimaryPushButton("Export migration package (.nfb)", self)
        self.export_btn.clicked.connect(self.export)
        lay.addWidget(self.with_images)
        lay.addWidget(self.with_plan)
        lay.addLayout(row(self.export_btn))
        lay.addWidget(muted("The package is a Nexus bundle (not recovery-flashable). It is written to the output "
                            "folder only; nothing is written to a device.", self))
        self.root.addWidget(c)

    # ---- actions
    def compare(self) -> None:
        """Compare the selected snapshot with the target snapshot and show the diff."""
        source = self._selected_id()
        target = self.target_combo.currentData() or ""
        if not source:
            self.ctx.toast("info", "System Clone", "Select the source snapshot in the Snapshots table first.")
            return
        if not target:
            self.ctx.toast("info", "System Clone", "Choose a target snapshot.")
            return
        if source == target:
            self.ctx.toast("info", "System Clone", "Source and target must be different snapshots.")
            return
        clone = self.ctx.clone
        self._set_busy(True, "Comparing snapshots...")
        self.run_task("System Clone: compare snapshots", TASK_TYPE, lambda _c: clone.compare(source, target),
                      self._comparison_done, self._fail, timeout=120)

    def _comparison_done(self, diff) -> None:
        self._set_busy(False, "Comparison complete.")
        lines: list[str] = []
        if diff.device_changes:
            lines.append("Device changes:")
            for c in diff.device_changes:
                lines.append("  " + c)
        if diff.partition_changes:
            lines.append("\nPartition changes:")
            for c in diff.partition_changes:
                lines.append("  " + c.name + " (" + c.slot + "): " + c.kind + " - " + c.detail)
        if not lines:
            lines.append("No differences found.")
        self.diff_box.setPlainText("\n".join(lines))
        self.ctx.toast("success" if diff.identical else "warning", "Snapshot comparison", "Snapshots are identical." if diff.identical else "Differences found; see above.")

    def export(self) -> None:
        """Export the selected snapshot as a migration package (.nfb), optionally with plan and comparison."""
        source = self._selected_id()
        target = self.target_combo.currentData() or ""
        if not source:
            self.ctx.toast("info", "System Clone", "Select the source snapshot in the Snapshots table first.")
            return
        if not target:
            self.ctx.toast("info", "System Clone", "Choose a target snapshot.")
            return
        if source == target:
            self.ctx.toast("info", "System Clone", "Source and target must be different snapshots.")
            return
        include_images = self.with_images.isChecked()
        include_plan = self.with_plan.isChecked()
        clone = self.ctx.clone
        self._set_busy(True, "Exporting package...")
        self.run_task("System Clone: export migration package", TASK_TYPE, lambda _c: clone.export(source, self.out_dir.text(), target_id=target, include_images=include_images, ctx=_c, overwrite=False),
                      self._export_done, self._fail, timeout=300)

    def _export_done(self, result) -> None:
        self._set_busy(False, "Export complete.")
        path = result.path if hasattr(result, 'path') else str(result)
        self.ctx.toast("success", "Package exported", f"Migration package written to: {path}")
        self.ctx.open_file(path)

    # ---- lifecycle
    def on_show(self) -> None:
        self.refresh()

    def _set_busy(self, busy: bool, text: str = "") -> None:
        self._busy = busy
        for b in (self.read_btn, self.import_btn, self.verify_btn, self.delete_btn, self.plan_btn):
            b.setEnabled(not busy)
        self.status.setText(text)

    def _fail(self, message: str) -> None:
        self._set_busy(False, message)
        self.ctx.toast("error", "System Clone", message)

    # ---- list / selection
    def refresh(self) -> None:
        rows = self.ctx.clone.list_snapshots()
        self._ids = [r["snapshot_id"] for r in rows]
        fill_table(self.snap_table, [
            (r["label"] or "(no label)", r["source_kind"] + (" [simulated]" if r["simulated"] else ""),
             r["device_model"], r["chipset"], _fmt_size(r["total_bytes"]), r["ts"]) for r in rows])
        keep = self.target_combo.currentData()
        self.target_combo.clear()
        for r in rows:
            self.target_combo.addItem(f"{r['label'] or '(no label)'}  [{r['device_model']}]", userData=r["snapshot_id"])
        idx = next((i for i in range(self.target_combo.count()) if self.target_combo.itemData(i) == keep), 0)
        if self.target_combo.count():
            self.target_combo.setCurrentIndex(idx)

    def _selected_id(self) -> str:
        r = self.snap_table.currentRow()
        return self._ids[r] if 0 <= r < len(self._ids) else ""

    def _on_select(self) -> None:
        sid = self._selected_id()
        if not sid:
            return
        try:
            self._show(self.ctx.clone.load(sid))
        except Exception as exc:    # noqa: BLE001 - a damaged manifest must be reported, not crash the page
            self._snap = None
            self.twin_info.setText(f"Snapshot could not be loaded: {exc}")
            self.map.set_partitions([])
            self._fill_partitions()

    def _show(self, snap: SystemSnapshot) -> None:
        self._snap = snap
        d = snap.device
        self.twin_info.setText(
            f"{d.manufacturer} {d.model} | chipset {d.chipset} | Android {d.android_version} | "
            f"bootloader {d.bootloader_state} | mode {d.connection_mode}\n"
            f"{len(snap.partitions)} partitions, {_fmt_size(snap.total_bytes)} total, "
            f"{snap.acquired_count} with an image | source: {snap.source_kind.value}"
            + (" | SIMULATED DATA" if snap.simulated else ""))
        self.map.set_partitions(snap.partitions)
        self.warnings.setPlainText("\n".join(snap.warnings) or "No warnings.")
        self._fill_partitions()

    def _fill_partitions(self) -> None:
        if self._snap is None:
            fill_table(self.part_table, [])
            return
        q = self.filter.text().strip().lower()
        fill_table(self.part_table, [
            (p.name, p.slot or "-", _fmt_size(p.size_bytes), p.image_file or "-",
             (p.sha256[:16] + "...") if p.sha256 else "-", p.integrity.value, p.notes)
            for p in self._snap.partitions if not q or q in p.name.lower()])

    # ---- actions
    def read_device(self) -> None:
        serial = self.picker.serial()
        if not serial:
            self.ctx.toast("info", "System Clone", "Select a connected device first.")
            return
        dev = next((d for d in self.ctx.devices.registry.snapshot() if d.serial == serial), None)
        if dev is None or dev.kind not in (DeviceKind.ADB, DeviceKind.FASTBOOT):
            self.ctx.toast("warning", "System Clone", "The selected device is no longer connected.")
            return
        clone = self.ctx.clone
        fn = ((lambda c: clone.acquire_adb(serial, c)) if dev.kind is DeviceKind.ADB
              else (lambda c: clone.acquire_fastboot(serial, c)))
        self._set_busy(True, "Reading device...")
        self.run_task("System Clone: read device", TASK_TYPE, fn, self._created, self._fail, timeout=180)

    def import_folder(self) -> None:
        path = self.folder.text()
        if not path or not Path(path).is_dir():
            self.ctx.toast("info", "System Clone", "Choose an existing firmware / backup folder first.")
            return
        clone = self.ctx.clone
        self._set_busy(True, "Importing folder...")
        self.run_task("System Clone: import offline folder", TASK_TYPE,
                      lambda c: clone.import_folder(Path(path), c), self._created, self._fail, timeout=600)

    def _created(self, snap: SystemSnapshot) -> None:
        self._set_busy(False, f"Snapshot saved: {snap.label} ({len(snap.partitions)} partitions)")
        self.refresh()
        self._show(snap)

    def verify(self) -> None:
        sid = self._selected_id()
        if not sid:
            self.ctx.toast("info", "System Clone", "Select a snapshot first.")
            return
        clone = self.ctx.clone
        self._set_busy(True, "Hashing images...")
        self.run_task("System Clone: verify image integrity", TASK_TYPE,
                      lambda c: clone.verify(sid, c), self._verified, self._fail, timeout=3600)

    def _verified(self, result) -> None:
        snap, report = result
        self._set_busy(False, f"Verified {report.verified}, hashed {report.hashed}, mismatched "
                              f"{len(report.mismatched)}, missing {len(report.missing)}")
        self.ctx.toast("success" if report.ok else "warning", "Image integrity",
                       "All images match." if report.ok else "Problems were found; see Warnings.")
        self.refresh()
        self._show(snap)

    def delete(self) -> None:
        sid = self._selected_id()
        if not sid:
            self.ctx.toast("info", "System Clone", "Select a snapshot first.")
            return
        if not confirm(self, "Delete snapshot",
                       "This removes the snapshot record and its manifest. Firmware or image files you imported "
                       "are not touched."):
            return
        self.ctx.clone.delete(sid)
        self._snap = None
        self.map.set_partitions([])
        self.twin_info.setText("Select or create a snapshot.")
        self.warnings.setPlainText("")
        self._fill_partitions()
        self.refresh()

    def make_plan(self) -> None:
        source, target = self._selected_id(), self.target_combo.currentData() or ""
        if not source:
            self.ctx.toast("info", "System Clone", "Select the source snapshot in the Snapshots table first.")
            return
        if not target:
            self.ctx.toast("info", "System Clone", "Choose a target snapshot.")
            return
        if source == target:
            self.ctx.toast("info", "System Clone", "Source and target must be different snapshots.")
            return
        clone = self.ctx.clone
        self._set_busy(True, "Analyzing...")
        self.run_task("System Clone: compatibility analysis", TASK_TYPE, lambda _c: clone.plan(source, target),
                      self._planned, self._fail, timeout=120)

    def _planned(self, result) -> None:
        verdict, plan = result
        self._set_busy(False, "Plan saved.")
        self.verdict_lbl.setText(f"Verdict: {verdict.level.value}"
                                 + ("  (ready for review)" if plan.ready else "  (not ready)")
                                 + "\n" + "\n".join(verdict.reasons))
        fill_table(self.plan_table, [(s.action, s.partition, s.slot or "-", s.risk, s.reason) for s in plan.steps])
        self.plan_notes.setPlainText("\n".join(plan.notes) or "No notes.")
