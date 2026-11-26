"""MediaTek flasher page: inputs, scatter table, configuration, monitoring, pipeline, recovery advice."""
from __future__ import annotations

import logging
import threading
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTableWidgetItem, QWidget
from qfluentwidgets import (
    BodyLabel, CaptionLabel, CheckBox, ComboBox, PrimaryPushButton, PushButton, SearchLineEdit)

from config.constants import OperationMode
from core.devices.models import DeviceKind
from core.errors import NexusError
from core.diagnostics.recovery_assistant import advise
from core.mtk.da_manager import inspect_input
from core.mtk.flash_engine import FlashRejected, MockFlashEngine, validate_plan
from core.mtk.models import MODE_INFO, FlashMode, FlashPlan, FlashProgress, FlashState, ScatterFile
from core.mtk.mtk_adapter import MTKFlashAdapter, availability
from core.mtk.pipeline import FlashPipeline
from core.mtk.scatter_parser import parse_scatter_file
from core.safety import risk_level
from ui.components.common import (
    FilePicker, NumItem, card, labeled, make_table, muted, output_box, row, tinted)
from ui.components.confirmation_dialog import confirm
from ui.components.device_picker import DevicePicker
from ui.components.pipeline_view import PipelineView
from ui.components.progress_panel import ProgressPanel
from ui.context import UiContext
from ui.navigation import NavItem
from ui.pages.base_page import BasePage
from utils.file_utils import human_size
from workers.task_jobs import flash_job

log = logging.getLogger(__name__)
COLS = ["Select", "Partition", "Linear Start", "Physical Start", "Size", "Region", "File", "Status", "Protection"]
TERMINAL = (FlashState.COMPLETED, FlashState.FAILED, FlashState.CANCELLED)


def _hex(v: int | None) -> str:
    return "-" if v is None else f"0x{v:X}"


class MtkFlasherPage(BasePage):
    def __init__(self, item: NavItem, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(item, ctx, parent)
        self.scatter: ScatterFile | None = None
        self.pipeline = FlashPipeline()
        self.current_task = None
        self.cancel_event: threading.Event | None = None
        self._session_id = ""
        self._pending_selection: set[str] | None = None
        self._session_log: list[str] = []
        self._loading = False

        # ---- B1 inputs
        c, lay = card("Firmware Input", self)
        self.scatter_pick = FilePicker("Scatter file (.txt)", "file", "Scatter (*.txt);;All files (*)", self)
        self.da_pick = FilePicker("Download Agent (.bin) - optional", "file", "DA (*.bin);;All files (*)", self)
        self.auth_pick = FilePicker("Authentication file (.auth) - optional", "file", "Auth (*.auth);;All files (*)", self)
        self.pre_pick = FilePicker("Preloader file - optional", "file", "Preloader (*.bin *.img);;All files (*)", self)
        for lbl, w in (("Scatter file", self.scatter_pick), ("Download Agent", self.da_pick),
                       ("Authentication", self.auth_pick), ("Preloader", self.pre_pick)):
            lay.addLayout(labeled(lbl, w, self))
        self.load_btn = PrimaryPushButton("Load && Validate", self)
        self.load_btn.clicked.connect(self.load_inputs)
        lay.addLayout(row(self.load_btn))
        self.input_out = output_box(self, 90)
        lay.addWidget(self.input_out)
        lay.addWidget(muted("A DA/AUTH/firmware file is never assumed compatible with every chipset. "
                            "The scatter folder is used as the firmware directory.", self))
        self.root.addWidget(c)

        # ---- B2 partition table
        c, lay = card("Partitions", self)
        self.search = SearchLineEdit(self)
        self.search.setPlaceholderText("Search partition")
        self.search.textChanged.connect(self._apply_filter)
        self.region_box = ComboBox(self)
        self.region_box.addItem("All regions", userData="")
        self.region_box.currentIndexChanged.connect(self._apply_filter)
        sel_all, sel_none = PushButton("Select all", self), PushButton("Deselect all", self)
        sel_all.clicked.connect(lambda: self._set_all(True))
        sel_none.clicked.connect(lambda: self._set_all(False))
        lay.addLayout(row((self.search, 1), self.region_box, sel_all, sel_none))
        self.table = make_table(self, COLS, stretch_col=6, min_height=280)
        lay.addWidget(self.table)
        self.summary = CaptionLabel("No scatter loaded.", self)
        self.summary.setWordWrap(True)
        lay.addWidget(self.summary)
        self.issues_out = output_box(self, 90)
        lay.addWidget(self.issues_out)
        self.root.addWidget(c)

        # ---- B3 configuration
        c, lay = card("Flash Configuration", self)
        self.mode_box = ComboBox(self)
        for m, (title, _d, _r) in MODE_INFO.items():
            self.mode_box.addItem(title, userData=m.value)
        self.mode_box.currentIndexChanged.connect(self._mode_changed)
        lay.addLayout(labeled("Mode", self.mode_box, self))
        self.mode_desc = BodyLabel("", self)
        self.mode_desc.setWordWrap(True)
        lay.addWidget(self.mode_desc)
        self.allow_format = CheckBox("Enable 'Format All + Download' (destroys user data)", self)
        self.allow_format.setChecked(False)
        lay.addWidget(self.allow_format)
        self.device_pick = DevicePicker((DeviceKind.MTK, DeviceKind.SERIAL, DeviceKind.USB), self)
        lay.addLayout(labeled("Target port (informational)", self.device_pick, self))
        self.engine_label = BodyLabel("", self)
        self.engine_label.setWordWrap(True)
        lay.addWidget(self.engine_label)
        lay.addWidget(muted("Protected partitions (nvram, nvdata, nvcfg, protect1/2, proinfo, persist, efuse, seccfg, ...) "
                            "are never selected automatically and cannot be written. IMEI editing is not offered.", self))
        self.start_btn = PrimaryPushButton("Start", self)
        self.cancel_btn = PushButton("Cancel", self)
        self.cancel_btn.setEnabled(False)
        self.start_btn.clicked.connect(self.start_flash)
        self.cancel_btn.clicked.connect(self.cancel_flash)
        self.save_preset_btn, self.load_preset_btn = PushButton("Save preset", self), PushButton("Load preset", self)
        self.preset_box = ComboBox(self)
        self.save_preset_btn.clicked.connect(self.save_preset)
        self.load_preset_btn.clicked.connect(self.load_preset)
        lay.addLayout(row(self.start_btn, self.cancel_btn, self.preset_box, self.load_preset_btn, self.save_preset_btn))
        self.root.addWidget(c)

        # ---- B5 monitoring + pipeline
        c, lay = card("Flash Monitoring", self)
        self.state_label = BodyLabel("State: IDLE", self)
        self.cur_label = CaptionLabel("", self)
        self.progress = ProgressPanel(self)
        lay.addWidget(self.state_label)
        lay.addWidget(self.cur_label)
        lay.addWidget(self.progress)
        self.pipe_view = PipelineView(self)
        lay.addWidget(self.pipe_view)
        self.flash_log = output_box(self, 130)
        lay.addWidget(self.flash_log)
        self.root.addWidget(c)

        # ---- Smart Recovery Assistant
        self.rec_card, rl = card("Smart Recovery Assistant", self)
        self.rec_out = output_box(self, 110)
        rl.addWidget(self.rec_out)
        self.rec_card.setVisible(False)
        self.root.addWidget(self.rec_card)
        self.root.addStretch(1)

        ctx.events.devices_snapshot.connect(self.device_pick.set_devices)
        self.device_pick.set_devices(ctx.devices.registry.snapshot())
        self._mode_changed()
        self._refresh_presets()
        self._refresh_engine_label()
        self.on_show()

    def on_show(self) -> None:
        self._refresh_engine_label()

    # ------------------------------------------------------------------ inputs
    def load_inputs(self) -> None:
        text = self.scatter_pick.text()
        if not text:
            self.ctx.toast("warning", "Select a scatter file first")
            return
        path = Path(text)
        da, auth, pre = self.da_pick.text(), self.auth_pick.text(), self.pre_pick.text()
        self.load_btn.setEnabled(False)

        def job(c):
            c.log(f"Parsing scatter {path}")
            sc = parse_scatter_file(path)
            files = [i for i in (inspect_input("DA", da), inspect_input("AUTH", auth),
                                 inspect_input("Preloader", pre)) if i]
            return sc, files

        def ok(res) -> None:
            self.load_btn.setEnabled(True)
            sc, files = res
            self.scatter = sc
            lines = [f"Scatter: {sc.path}", f"Platform: {sc.platform or 'Unknown'}   Project: {sc.project or 'Unknown'}   "
                     f"Storage: {sc.storage or 'Unknown'}   Partitions: {len(sc.partitions)}"]
            for f in files:
                lines.append(f"{f.role}: {'OK' if f.ok else 'PROBLEM'}  {f.size}  sha256={f.sha256[:16]}...  "
                             + "; ".join(f.problems + f.notes))
            self.input_out.setPlainText("\n".join(lines))
            self._fill_table()
            self._show_issues()
            self._apply_pending_selection()
            self.ctx.activity.add("firmware", f"Scatter loaded: {path.name} ({sc.platform or 'unknown platform'})")

        def fail(err: str) -> None:
            self.load_btn.setEnabled(True)
            self.scatter = None
            self._pending_selection = None
            self.table.setRowCount(0)
            self.input_out.setPlainText(f"ERROR: {err}")
            self.ctx.toast("error", "Invalid scatter file", err)

        self.run_task("Parse scatter", "Firmware Analysis", job, ok, fail, timeout=60)

    def _fill_table(self) -> None:
        sc = self.scatter
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(sc.partitions) if sc else 0)
        regions = sorted({p.region for p in sc.partitions if p.region}) if sc else []
        self.region_box.blockSignals(True)
        self.region_box.clear()
        self.region_box.addItem("All regions", userData="")
        for r in regions:
            self.region_box.addItem(r, userData=r)
        self.region_box.blockSignals(False)
        for r, p in enumerate(sc.partitions if sc else []):
            chk = QTableWidgetItem()
            can = p.protection != "critical" and p.file_status == "OK" and p.is_download
            chk.setFlags((Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled) if can else Qt.ItemFlag.NoItemFlags)
            chk.setCheckState(Qt.CheckState.Checked if p.selected else Qt.CheckState.Unchecked)
            self.table.setItem(r, 0, chk)
            self.table.setItem(r, 1, QTableWidgetItem(p.name))
            self.table.setItem(r, 2, NumItem(_hex(p.linear_start), p.linear_start or 0))
            self.table.setItem(r, 3, NumItem(_hex(p.physical_start), p.physical_start or 0))
            self.table.setItem(r, 4, NumItem(human_size(p.size) if p.size is not None else "-", p.size or 0))
            self.table.setItem(r, 5, QTableWidgetItem(p.region))
            self.table.setItem(r, 6, QTableWidgetItem(p.file_name))
            self.table.setItem(r, 7, QTableWidgetItem(p.file_status))
            prot = QTableWidgetItem(p.protection.upper())
            if p.protection in ("critical", "high"):
                prot.setForeground(Qt.GlobalColor.red if p.protection == "critical" else Qt.GlobalColor.yellow)
            self.table.setItem(r, 8, prot)
            if p.file_status == "Missing" and p.is_download:
                self.table.item(r, 7).setForeground(Qt.GlobalColor.red)
        self.table.setSortingEnabled(True)
        self._update_summary()

    def _show_issues(self) -> None:
        sc = self.scatter
        if not sc:
            return
        lines = [f"[{i.level.upper()}] {i.partition + ': ' if i.partition else ''}{i.message}" for i in sc.issues]
        self.issues_out.setPlainText("\n".join(lines) or "No issues found.")

    def _update_summary(self) -> None:
        sc = self.scatter
        if not sc:
            self.summary.setText("No scatter loaded.")
            return
        n_sel = len(self.selected_names())
        total = sum(p.size or 0 for p in sc.partitions if p.name in self.selected_names())
        self.summary.setText(f"{len(sc.partitions)} partitions, {n_sel} selected ({human_size(total)} partition space), "
                             f"{len(sc.errors)} error(s), {len(sc.warnings)} warning(s).")

    def selected_names(self) -> list[str]:
        out = []
        for r in range(self.table.rowCount()):
            chk, name = self.table.item(r, 0), self.table.item(r, 1)
            if chk and name and chk.checkState() == Qt.CheckState.Checked:
                out.append(name.text())
        return out

    def _set_all(self, on: bool) -> None:
        for r in range(self.table.rowCount()):
            chk = self.table.item(r, 0)
            if chk and chk.flags() & Qt.ItemFlag.ItemIsUserCheckable and not self.table.isRowHidden(r):
                prot = self.table.item(r, 8).text().lower()
                if on and prot in ("critical", "high"):
                    continue      # bulk select never includes risky partitions
                chk.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self._update_summary()

    def _apply_filter(self) -> None:
        q, region = self.search.text().strip().lower(), self.region_box.currentData() or ""
        for r in range(self.table.rowCount()):
            name, reg = self.table.item(r, 1).text().lower(), self.table.item(r, 5).text()
            self.table.setRowHidden(r, bool((q and q not in name) or (region and reg != region)))

    # ------------------------------------------------------------------ config
    def _mode(self) -> FlashMode:
        return FlashMode(self.mode_box.currentData() or FlashMode.DOWNLOAD_ONLY.value)

    def _mode_changed(self) -> None:
        title, desc, risk = MODE_INFO[self._mode()]
        self.mode_desc.setText(f"{desc}\nRisk: {risk}")
        tinted(self.mode_desc, "danger" if self._mode() is FlashMode.FORMAT_ALL_DOWNLOAD else "muted")
        self.allow_format.setVisible(self._mode() is FlashMode.FORMAT_ALL_DOWNLOAD)

    def _refresh_engine_label(self) -> None:
        mode = self.ctx.guard.mode
        if mode is OperationMode.HARDWARE:
            ready, reasons = availability()
            text = ("Engine: MediaTek hardware adapter - " + ("ready" if ready else "NOT AVAILABLE: " + " ".join(reasons)))
            tinted(self.engine_label, "ok" if ready else "danger")
            # Start stays disabled while the adapter is unavailable or an operation is already running.
            self.start_btn.setEnabled(ready and self.current_task is None)
        elif mode is OperationMode.SIMULATION:
            text = "Engine: SIMULATION (MOCK). Nothing is written to any device."
            tinted(self.engine_label, "warn")
            self.start_btn.setEnabled(self.current_task is None)
        else:
            text = "Read-only Diagnostic mode: flashing is disabled. Change the mode in Settings."
            tinted(self.engine_label, "danger")
            self.start_btn.setEnabled(False)
        self.engine_label.setText(text)

    # ------------------------------------------------------------------ flashing
    def start_flash(self) -> None:
        if self.current_task is not None:
            return
        sc = self.scatter
        if sc is None:
            self.ctx.toast("warning", "Load a scatter file first")
            return
        mode, guard_mode = self._mode(), self.ctx.guard.mode
        if guard_mode is OperationMode.READ_ONLY:
            self.ctx.toast("warning", "Flashing is disabled in Read-only mode")
            return
        if guard_mode is OperationMode.HARDWARE:
            ready, reasons = availability()
            if not ready:      # refuse before any confirmation dialog or session record for an operation that cannot run
                self.ctx.toast("error", "MediaTek hardware adapter is not available", " ".join(reasons))
                self._refresh_engine_label()
                return
        names = self.selected_names()
        plan = FlashPlan(sc, str(Path(sc.path).parent), names, mode, self.da_pick.text(), self.auth_pick.text(),
                         self.pre_pick.text(), 0, self.allow_format.isChecked(), False)

        high = [n for n in names if risk_level(n) == "high"]
        if high:
            if not confirm(self, "High-risk partitions selected",
                           f"{', '.join(high)} are bootloader-level. A wrong image can make the device unbootable.\n"
                           "Continue only if you are certain the images match this exact device.", "HIGH RISK"):
                return
            plan.high_risk_confirmed = True
        simulated = guard_mode is OperationMode.SIMULATION
        label = "SIMULATION (nothing will be written)" if simulated else "REAL HARDWARE"
        if not confirm(self, "Confirm operation",
                       f"Mode: {MODE_INFO[mode][0]}\nEngine: {label}\nPartitions ({len(names)}): {', '.join(names)}"):
            return
        plan.confirmations = 1
        if mode is FlashMode.FORMAT_ALL_DOWNLOAD:
            if not self.allow_format.isChecked():
                self.ctx.toast("warning", "Format All is disabled", "Tick the enable box first.")
                return
            if not confirm(self, "Second confirmation - DATA LOSS",
                           "Format All erases ALL user data and cannot be undone.", "FORMAT"):
                return
            plan.confirmations = 2

        problems = validate_plan(plan)
        if problems:
            self.flash_log.setPlainText("Rejected by safety validation:\n- " + "\n- ".join(problems))
            self.ctx.toast("error", "Operation rejected", problems[0])
            return

        engine = MockFlashEngine() if simulated else MTKFlashAdapter()
        self.pipeline = FlashPipeline()
        self.cancel_event = None
        self._session_log = []
        self.rec_card.setVisible(False)
        self.flash_log.clear()
        self._session_id = self.ctx.sessions.start(
            guard_mode.value, {"selected_port": self.device_pick.currentText(), "simulated": simulated},
            sc.path, names, simulated)
        self._log(f"Session #{self._session_id} started ({'SIMULATION' if simulated else 'HARDWARE'}, {mode.value})")

        def on_progress(p: FlashProgress) -> None:
            self.ctx.ui.post(lambda p=p: self._apply_progress(p))

        job = flash_job(engine, plan, self.pipeline, on_progress)
        self.start_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.current_task = self.run_task(f"Flash ({'simulation' if simulated else 'hardware'})", "Flashing Operation",
                                          job, lambda r: self._finished("COMPLETED" if r.state is FlashState.COMPLETED
                                                                         else r.state.value, ""),
                                          lambda e: self._finished("FAILED", e), destructive=True,
                                          on_cancel=lambda: self._finished(
                                              "CANCELLED" if simulated else "REQUIRES_INSPECTION", ""))
        self.cancel_event = self.current_task.cancel_event

    def cancel_flash(self) -> None:
        if self.current_task is not None:
            self.ctx.tasks.cancel(self.current_task.id)
            self._log("Cancel requested (the engine stops at the next safe point)")

    def _apply_progress(self, p: FlashProgress) -> None:
        self.state_label.setText(f"State: {p.state.value}" + ("   [MOCK]" if p.simulated else ""))
        self.cur_label.setText(f"Operation: {p.operation or '-'}   Partition: {p.partition or '-'}   "
                               f"Device connection: {'connected' if p.connected else 'not connected'}")
        self.progress.set_bytes(p.percent, p.operation or p.state.value, p.bytes_written, p.total_bytes,
                                p.speed_bps, p.eta_seconds)
        self.pipe_view.update_stages(self.pipeline.snapshot())
        self.ctx.bus.publish("flash.speed", f"{human_size(p.speed_bps)}/s" if p.speed_bps else "-")
        if p.message and (not self._session_log or self._session_log[-1] != p.message):
            self._log(p.message)

    def _finished(self, result: str, error: str) -> None:
        self.current_task = None
        self.cancel_btn.setEnabled(False)
        self.start_btn.setEnabled(True)
        self.pipe_view.update_stages(self.pipeline.snapshot())
        self._refresh_engine_label()
        if error:
            self._log(f"ERROR: {error}")
        if self._session_id:
            self.ctx.sessions.finish(self._session_id, result, self._session_log)
        if result == "COMPLETED":
            self.ctx.toast("success", "Flash simulation completed" if self.ctx.guard.mode is OperationMode.SIMULATION
                           else "Flash completed")
        elif result == "CANCELLED":
            self.ctx.toast("info", "Operation cancelled")
        elif result == "REQUIRES_INSPECTION":
            self.ctx.toast("warning", "Cancelled during a hardware operation",
                           "The device state is unknown. Inspect the device before continuing.")
        else:
            adv = advise("\n".join(self._session_log[-15:]) + "\n" + error)
            self.rec_out.setPlainText(
                f"Category: {adv.category.value}\nError: {adv.error_description}\nPossible cause: {adv.possible_cause}\n"
                f"Recommended diagnostic: {adv.recommended_diagnostic}\nSafe next step: {adv.safe_next_step}\n\n"
                "No automatic repair is performed; destructive operations are never retried automatically.")
            self.rec_card.setVisible(True)
            self.ctx.toast("error", "Operation failed", error or result)

    def _log(self, line: str) -> None:
        self._session_log.append(line)
        self.flash_log.appendPlainText(line)
        log.info(line, extra={"tag": "FLASH"})

    # ------------------------------------------------------------------ presets
    def _refresh_presets(self) -> None:
        self.preset_box.clear()
        for r in self.ctx.presets.list("mtk"):
            self.preset_box.addItem(r["name"], userData=r["name"])

    def save_preset(self) -> None:
        name = f"mtk-{Path(self.scatter_pick.text()).parent.name or 'preset'}"
        data = {"scatter": self.scatter_pick.text(), "da": self.da_pick.text(), "auth": self.auth_pick.text(),
                "preloader": self.pre_pick.text(), "selected": self.selected_names(), "mode": self._mode().value}
        self.ctx.presets.save(name, "mtk", data)
        self._refresh_presets()
        self.ctx.toast("success", "Preset saved", f"{name} (configuration only; files are re-validated on load)")

    def load_preset(self) -> None:
        name = self.preset_box.currentData()
        data = self.ctx.presets.load(name) if name else None
        if not data:
            self.ctx.toast("warning", "No preset selected")
            return
        self.scatter_pick.edit.setText(data.get("scatter", ""))
        self.da_pick.edit.setText(data.get("da", ""))
        self.auth_pick.edit.setText(data.get("auth", ""))
        self.pre_pick.edit.setText(data.get("preloader", ""))
        idx = self.mode_box.findData(data.get("mode", FlashMode.DOWNLOAD_ONLY.value))
        self.mode_box.setCurrentIndex(max(idx, 0))
        wanted = set(data.get("selected", []))
        self.load_inputs()      # full re-validation of files; selection is re-applied afterwards

        self._pending_selection = wanted    # applied once by load_inputs' success callback (no signal connections)

    def _apply_pending_selection(self) -> None:
        wanted, self._pending_selection = self._pending_selection, None
        if wanted is None or self.scatter is None:
            return
        for r in range(self.table.rowCount()):
            chk = self.table.item(r, 0)
            if chk and chk.flags() & Qt.ItemFlag.ItemIsUserCheckable:
                chk.setCheckState(Qt.CheckState.Checked if self.table.item(r, 1).text() in wanted
                                  else Qt.CheckState.Unchecked)
        self._update_summary()
