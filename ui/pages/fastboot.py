"""Fastboot page: device info, getvar, pre-flash verification, guarded flash/boot/reboot."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QWidget
from qfluentwidgets import LineEdit, PrimaryPushButton, PushButton

from core.devices.models import DeviceKind
from core.errors import NexusError
from core.safety import risk_level
from ui.components.common import FilePicker, card, labeled, muted, output_box, row
from ui.components.confirmation_dialog import confirm
from ui.components.device_picker import DevicePicker
from ui.context import UiContext
from ui.navigation import NavItem
from ui.pages.base_page import BasePage
from utils import validators


class FastbootPage(BasePage):
    def __init__(self, item: NavItem, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(item, ctx, parent)
        self.picker = DevicePicker((DeviceKind.FASTBOOT,), self)
        c, lay = card("Target Device", self)
        lay.addLayout(labeled("Fastboot device", self.picker, self))
        self.rescan_btn = PushButton("Rescan / Diagnose", self)
        self.rescan_btn.clicked.connect(self.rescan)
        self.status_lbl = muted("", self)
        lay.addLayout(row(self.rescan_btn, (self.status_lbl, 1)))
        lay.addWidget(muted("Read-only actions work in every mode. Reboot, flash and boot need Hardware Mode "
                            "(Settings) and always ask for confirmation. Bootloader unlocking is not provided.", self))
        self.root.addWidget(c)

        c, lay = card("Information", self)
        self.info_btn = PushButton("Read device info", self)
        self.info_btn.clicked.connect(self.read_info)
        self.var_edit = LineEdit(self)
        self.var_edit.setPlaceholderText("variable, e.g. product / unlocked / version-bootloader")
        self.var_btn = PushButton("Getvar", self)
        self.var_btn.clicked.connect(self.getvar)
        lay.addLayout(row(self.info_btn, (self.var_edit, 1), self.var_btn))
        self.out = output_box(self, 150)
        lay.addWidget(self.out)
        self.root.addWidget(c)

        c, lay = card("Reboot", self)
        btns = []
        for text, mode in (("Reboot system", "system"), ("Reboot bootloader", "bootloader"), ("Reboot recovery", "recovery")):
            b = PushButton(text, self)
            b.clicked.connect(lambda _=False, m=mode: self.reboot(m))
            btns.append(b)
        lay.addLayout(row(*btns))
        self.root.addWidget(c)

        c, lay = card("Flash single partition", self)
        self.part_edit = LineEdit(self)
        self.part_edit.setPlaceholderText("partition, e.g. boot")
        self.image_pick = FilePicker("Image file (.img)", "file", "Images (*.img *.bin);;All files (*)", self)
        self.product_edit = LineEdit(self)
        self.product_edit.setPlaceholderText("Expected product (optional, from firmware metadata)")
        lay.addLayout(labeled("Partition", self.part_edit, self))
        lay.addLayout(labeled("Image", self.image_pick, self))
        lay.addLayout(labeled("Expected product", self.product_edit, self))
        self.verify_btn = PushButton("Verify image before flash", self)
        self.flash_btn = PrimaryPushButton("Flash", self)
        self.boot_btn = PushButton("Boot image (test, no write)", self)
        self.verify_btn.clicked.connect(self.verify)
        self.flash_btn.clicked.connect(self.flash)
        self.boot_btn.clicked.connect(self.boot_test)
        lay.addLayout(row(self.verify_btn, self.flash_btn, self.boot_btn))
        self.root.addWidget(c)
        self.root.addStretch(1)

        ctx.events.devices_snapshot.connect(self._on_devices)
        self._on_devices(ctx.devices.registry.snapshot())

    # ---- helpers
    def _on_devices(self, devices) -> None:
        self.picker.set_devices(devices)
        if any(d.kind is DeviceKind.FASTBOOT for d in devices):
            self.status_lbl.setText("")
        elif not self.ctx.fastboot.available:
            self.status_lbl.setText("fastboot.exe tidak ditemukan - tekan Rescan / Diagnose.")
        else:
            self.status_lbl.setText("Belum ada device fastboot - tekan Rescan / Diagnose.")

    def rescan(self) -> None:
        """Force a device scan now and explain (read-only) why no fastboot device is listed."""
        self.status_lbl.setText("Scanning...")
        try:
            self.ctx.monitor.request_scan()
        except Exception:      # noqa: BLE001 - the diagnosis below still runs
            pass

        def done(msg: str) -> None:
            self.status_lbl.setText(msg or "fastboot OK - device terdeteksi.")
            self._show(msg or "fastboot OK - device terdeteksi.")
            if not msg:
                self.picker.set_devices(self.ctx.devices.registry.snapshot())

        self.run_task("Fastboot diagnose", "Device Scanning", lambda _c: self.ctx.fastboot.diagnose(),
                      done, self._fail, timeout=30)

    def _serial(self) -> str | None:
        s = self.picker.serial()
        if not s:
            self.ctx.toast("warning", "Select a fastboot device first")
            return None
        return s

    def _show(self, text: str) -> None:
        self.out.setPlainText(text)

    def _fail(self, err: str) -> None:
        self._show(f"ERROR: {err}")
        self.ctx.toast("error", "Fastboot error", err)

    # ---- read-only
    def read_info(self) -> None:
        s = self._serial()
        if s:
            self.run_task("Fastboot device info", "Device Scanning", lambda _c: self.ctx.fastboot.device_info(s),
                          lambda d: self._show("\n".join(f"{k}: {v}" for k, v in d.items())), self._fail, timeout=60)

    def getvar(self) -> None:
        s = self._serial()
        if not s:
            return
        try:
            var = validators.fastboot_var(self.var_edit.text())
        except ValueError as exc:
            self.ctx.toast("warning", "Invalid variable", str(exc))
            return
        self.run_task(f"Fastboot getvar {var}", "Device Scanning", lambda _c: self.ctx.fastboot.getvar(s, var),
                      lambda v: self._show(f"{var}: {v}"), self._fail, timeout=30)

    def verify(self) -> None:
        s = self._serial()
        if not s:
            return
        part, img, prod = self.part_edit.text(), Path(self.image_pick.text() or "."), self.product_edit.text().strip()

        def show(rep) -> None:
            lines = [f"Partition: {rep.partition}   Risk: {rep.risk.upper()}", f"Image: {rep.image}   Size: {rep.size or '-'}",
                     "RESULT: " + ("OK to flash" if rep.ok else "BLOCKED")]
            lines += [f"PROBLEM: {p}" for p in rep.problems] + [f"Note: {n}" for n in rep.notes]
            self._show("\n".join(lines))

        self.run_task("Verify image before flash", "Firmware Verification",
                      lambda _c: self.ctx.fastboot.verify_before_flash(s, part, img, prod), show, self._fail, timeout=60)

    # ---- guarded
    def reboot(self, mode: str) -> None:
        s = self._serial()
        if not s:
            return
        try:
            self.ctx.guard.require_write(f"fastboot reboot {mode}")
        except NexusError as exc:
            self.ctx.toast("warning", exc.info.title, exc.detail)
            return
        if not confirm(self, "Confirm reboot", f"Reboot the selected device to '{mode}'?"):
            return
        self.run_task(f"Fastboot reboot {mode}", "Flashing Operation", lambda _c: self.ctx.fastboot.reboot(s, mode),
                      lambda t: self._show(t), self._fail, destructive=True, timeout=60)

    def boot_test(self) -> None:
        s = self._serial()
        if not s:
            return
        try:
            self.ctx.guard.require_write("fastboot boot")
            img = validators.existing_file(self.image_pick.text())
        except (NexusError, ValueError) as exc:
            self.ctx.toast("warning", "Cannot boot image", getattr(exc, "detail", "") or str(exc))
            return
        if not confirm(self, "Boot image once", f"Boot {img.name} without writing it to flash?"):
            return
        self.run_task("Fastboot boot image", "Flashing Operation", lambda _c: self.ctx.fastboot.boot_image(s, img),
                      self._show, self._fail, destructive=True, timeout=180)

    def flash(self) -> None:
        s = self._serial()
        if not s:
            return
        try:
            self.ctx.guard.require_write("fastboot flash")
            part = validators.partition_name(self.part_edit.text())
            img = validators.existing_file(self.image_pick.text())
        except (NexusError, ValueError) as exc:
            self.ctx.toast("warning", "Cannot flash", getattr(exc, "detail", "") or str(exc))
            return
        level, prod = risk_level(part), self.product_edit.text().strip()
        if level == "critical":
            self.ctx.toast("error", "Protected partition", f"'{part}' cannot be flashed with this tool.")
            return
        if not confirm(self, "Confirm flash",
                       f"Flash {img.name} to partition '{part}' on the selected device?\nThis changes the device."):
            return
        high = level == "high"
        if high and not confirm(self, "High-risk partition",
                                f"'{part}' is bootloader-level. A wrong image can brick the device.", "HIGH RISK"):
            return
        self.run_task(f"Fastboot flash {part}", "Flashing Operation",
                      lambda _c: self.ctx.fastboot.flash(s, part, img, True, high, prod),
                      lambda t: (self._show(t), self.ctx.toast("success", f"Flashed {part}")), self._fail,
                      destructive=True, timeout=1000)
