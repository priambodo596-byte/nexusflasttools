"""Settings page: theme, operation mode (Hardware Mode is validated), poll interval, tool paths, output dir."""
from __future__ import annotations

import logging

from PySide6.QtWidgets import QWidget
from qfluentwidgets import BodyLabel, CheckBox, ComboBox, PrimaryPushButton, SpinBox

from config.constants import OperationMode, ThemeName
from core.android.platform_tools import tool_status
from core.mtk.mtk_adapter import availability
from services.logging_service import setup_logging
from ui.components.common import FilePicker, card, labeled, muted, tinted
from ui.components.confirmation_dialog import confirm
from ui.context import UiContext
from ui.navigation import NavItem
from ui.pages.base_page import BasePage

log = logging.getLogger(__name__)
_MODES = [(OperationMode.SIMULATION, "Simulation (safe default)"), (OperationMode.READ_ONLY, "Read-only Diagnostic"),
          (OperationMode.HARDWARE, "Hardware Mode")]
_THEMES = [(ThemeName.DARK, "Dark"), (ThemeName.LIGHT, "Light"), (ThemeName.AUTO, "System")]


class SettingsPage(BasePage):
    def __init__(self, item: NavItem, ctx: UiContext, on_applied, parent: QWidget | None = None) -> None:
        super().__init__(item, ctx, parent)
        self._on_applied = on_applied
        s = ctx.settings

        c, lay = card("Appearance", self)
        self.theme_box = ComboBox(self)
        for v, label in _THEMES:
            self.theme_box.addItem(label, userData=v.value)
        self.theme_box.setCurrentIndex([v.value for v, _ in _THEMES].index(s.theme))
        lay.addLayout(labeled("Theme", self.theme_box, self))
        self.root.addWidget(c)

        c, lay = card("Safety", self)
        self.mode_box = ComboBox(self)
        for v, label in _MODES:
            self.mode_box.addItem(label, userData=v.value)
        self.mode_box.setCurrentIndex([v.value for v, _ in _MODES].index(s.operation_mode))
        lay.addLayout(labeled("Operation mode", self.mode_box, self))
        self.mode_note = BodyLabel("", self)
        self.mode_note.setWordWrap(True)
        lay.addWidget(self.mode_note)
        lay.addWidget(muted("Simulation: nothing is written to any device. Read-only: detection and information only. "
                            "Hardware: ADB/Fastboot state-changing actions become available (each still asks for "
                            "confirmation). Hardware Mode requires validated platform tools.", self))
        self.root.addWidget(c)

        c, lay = card("Device detection and tools", self)
        self.poll = SpinBox(self)
        self.poll.setRange(250, 60000)
        self.poll.setSingleStep(250)
        self.poll.setValue(s.device_poll_interval_ms)
        lay.addLayout(labeled("Poll interval (ms)", self.poll, self))
        self.adb = FilePicker("adb executable or its folder (empty = PATH)", "file", parent=self)
        self.fb = FilePicker("fastboot executable or its folder (empty = PATH)", "file", parent=self)
        self.adb.edit.setText(s.adb_path)
        self.fb.edit.setText(s.fastboot_path)
        lay.addLayout(labeled("adb path", self.adb, self))
        lay.addLayout(labeled("fastboot path", self.fb, self))
        self.out = FilePicker("Output directory (empty = default)", "dir", parent=self)
        self.out.edit.setText(s.output_dir)
        lay.addLayout(labeled("Output directory", self.out, self))
        self.log_level = ComboBox(self)
        for lv in ("DEBUG", "INFO", "WARNING", "ERROR"):
            self.log_level.addItem(lv)
        self.log_level.setCurrentText(s.log_level)
        lay.addLayout(labeled("Log level", self.log_level, self))
        self.root.addWidget(c)

        c, lay = card("Updates", self)
        self.check_updates = CheckBox("Check for a new version on startup", self)
        self.check_updates.setChecked(s.check_updates_on_startup)
        lay.addWidget(self.check_updates)
        lay.addWidget(muted("Reads a small version file from this project's GitHub repository. Nothing is downloaded "
                            "or installed automatically, and no device or personal data is sent. "
                            "Press Ctrl+U to check manually.", self))
        self.root.addWidget(c)

        self.save_btn = PrimaryPushButton("Save and apply", self)
        self.save_btn.clicked.connect(self.save)
        self.root.addWidget(self.save_btn)
        self.root.addStretch(1)
        self.mode_box.currentIndexChanged.connect(self._mode_note)
        self._mode_note()

    def _mode_note(self) -> None:
        if self.mode_box.currentData() == OperationMode.HARDWARE.value:
            ready, reasons = availability()
            self.mode_note.setText("MediaTek flashing stays unavailable in Hardware Mode: " + " ".join(reasons)
                                   if not ready else "MediaTek adapter ready.")
            tinted(self.mode_note, "warn")
        else:
            self.mode_note.setText("")

    def save(self) -> None:
        s = self.ctx.settings
        new_mode = self.mode_box.currentData()
        if new_mode == OperationMode.HARDWARE.value and s.operation_mode != new_mode:
            adb, fb = self.adb.text(), self.fb.text()
            self.save_btn.setEnabled(False)

            def after(found: bool) -> None:
                self.save_btn.setEnabled(True)
                if not found:
                    self.ctx.toast("error", "Hardware Mode not available",
                                   "adb/fastboot were not found. Set their paths first (or install Android Platform Tools).")
                    return
                if confirm(self, "Enable Hardware Mode",
                           "Hardware Mode allows actions that change a connected device. Every action still needs "
                           "its own confirmation, and protected partitions stay blocked.\nEnable it?"):
                    self._commit(new_mode)

            self.run_task("Validate platform tools", "Diagnostic Scan",
                          lambda _c: tool_status("adb", adb).found or tool_status("fastboot", fb).found, after,
                          lambda e: (self.save_btn.setEnabled(True), self.ctx.toast("error", "Tool check failed", e)),
                          timeout=40)
            return
        self._commit(new_mode)

    def _commit(self, new_mode: str) -> None:
        s = self.ctx.settings
        s.theme, s.operation_mode = self.theme_box.currentData(), new_mode
        s.device_poll_interval_ms, s.adb_path, s.fastboot_path = self.poll.value(), self.adb.text(), self.fb.text()
        s.output_dir, s.log_level = self.out.text(), self.log_level.currentText()
        s.check_updates_on_startup = self.check_updates.isChecked()
        problems = s.validate()
        if problems:
            self.ctx.toast("error", "Invalid settings", "; ".join(problems))
            return
        try:
            self.ctx.settings_manager.save()
        except OSError as exc:
            log.error("Failed to save settings: %s", exc)
            self.ctx.toast("error", "Save failed", str(exc))
            return
        setup_logging(self.ctx.boot.paths.logs_dir, s.log_level)
        self.ctx.monitor.set_interval(s.device_poll_interval_ms)
        self.ctx.monitor.request_scan()
        log.info("Settings saved (theme=%s, mode=%s)", s.theme, s.operation_mode)
        self._on_applied()
        self.ctx.toast("success", "Settings saved")
