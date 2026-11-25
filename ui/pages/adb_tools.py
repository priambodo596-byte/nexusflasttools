"""ADB toolkit page. Read-only actions are always available; state-changing ones need Hardware Mode."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtWidgets import QWidget
from qfluentwidgets import LineEdit, PushButton, SpinBox

from core.devices.models import DeviceKind
from core.errors import NexusError
from ui.components.common import FilePicker, card, labeled, muted, output_box, row
from ui.components.confirmation_dialog import confirm
from ui.components.device_picker import DevicePicker
from ui.context import UiContext
from ui.navigation import NavItem
from ui.pages.base_page import BasePage
from utils import validators


class AdbToolsPage(BasePage):
    def __init__(self, item: NavItem, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(item, ctx, parent)
        self.picker = DevicePicker((DeviceKind.ADB,), self)
        c, lay = card("Target Device", self)
        lay.addLayout(labeled("ADB device", self.picker, self))
        refresh, reconnect = PushButton("Refresh devices", self), PushButton("ADB reconnect", self)
        refresh.clicked.connect(ctx.monitor.request_scan)
        reconnect.clicked.connect(self.reconnect)
        lay.addLayout(row(refresh, reconnect))
        lay.addWidget(muted("Shell, install, uninstall, push and reboot change the device and need Hardware Mode "
                            "plus a confirmation. Info, logcat, screenshot and pull are read-only.", self))
        self.root.addWidget(c)

        c, lay = card("Device information", self)
        self.info_btn = PushButton("Read device info", self)
        self.info_btn.clicked.connect(self.read_info)
        lay.addLayout(row(self.info_btn))
        self.root.addWidget(c)

        c, lay = card("Reboot", self)
        btns = []
        for text, mode in (("Reboot", "system"), ("Reboot bootloader", "bootloader"), ("Reboot recovery", "recovery")):
            b = PushButton(text, self)
            b.clicked.connect(lambda _=False, m=mode: self.reboot(m))
            btns.append(b)
        lay.addLayout(row(*btns))
        self.root.addWidget(c)

        c, lay = card("Shell", self)
        self.cmd = LineEdit(self)
        self.cmd.setPlaceholderText("command, e.g. getprop ro.build.version.release")
        run = PushButton("Run", self)
        run.clicked.connect(self.shell)
        self.cmd.returnPressed.connect(self.shell)
        lay.addLayout(row((self.cmd, 1), run))
        self.root.addWidget(c)

        c, lay = card("Apps", self)
        self.apk = FilePicker("APK file", "file", "APK (*.apk)", self)
        inst = PushButton("Install APK", self)
        inst.clicked.connect(self.install)
        lay.addLayout(row((self.apk, 1), inst))
        self.pkg = LineEdit(self)
        self.pkg.setPlaceholderText("package name, e.g. com.example.app")
        uninst = PushButton("Uninstall", self)
        uninst.clicked.connect(self.uninstall)
        lay.addLayout(row((self.pkg, 1), uninst))
        self.root.addWidget(c)

        c, lay = card("Files", self)
        self.remote = LineEdit(self)
        self.remote.setPlaceholderText("remote path, e.g. /sdcard/Download/file.txt")
        self.local = FilePicker("Local file to push", "file", "All files (*)", self)
        pull, push = PushButton("Pull to output folder", self), PushButton("Push local file", self)
        pull.clicked.connect(self.pull)
        push.clicked.connect(self.push)
        lay.addLayout(labeled("Remote path", self.remote, self))
        lay.addLayout(labeled("Local file", self.local, self))
        lay.addLayout(row(pull, push))
        self.root.addWidget(c)

        c, lay = card("Logcat and screenshot", self)
        self.lines = SpinBox(self)
        self.lines.setRange(10, 5000)
        self.lines.setValue(300)
        logcat, shot = PushButton("Show logcat (last N lines)", self), PushButton("Capture screenshot", self)
        logcat.clicked.connect(self.logcat)
        shot.clicked.connect(self.screenshot)
        lay.addLayout(row(self.lines, logcat, shot))
        self.root.addWidget(c)

        c, lay = card("Output", self)
        self.out = output_box(self, 240)
        lay.addWidget(self.out)
        self.root.addWidget(c)
        self.root.addStretch(1)

        ctx.events.devices_snapshot.connect(self.picker.set_devices)
        self.picker.set_devices(ctx.devices.registry.snapshot())

    # ---- helpers
    def _serial(self) -> str | None:
        s = self.picker.serial()
        if not s:
            self.ctx.toast("warning", "Select an ADB device first")
        return s or None

    def _show(self, text: object) -> None:
        self.out.setPlainText(str(text))

    def _fail(self, err: str) -> None:
        self._show(f"ERROR: {err}")
        self.ctx.toast("error", "ADB error", err)

    def _guarded(self, what: str) -> bool:
        try:
            self.ctx.guard.require_write(what)
            return True
        except NexusError as exc:
            self.ctx.toast("warning", exc.info.title, exc.detail)
            return False

    def _run(self, name: str, fn, destructive: bool = False, timeout: float = 120) -> None:
        self.run_task(name, "Device Scanning" if not destructive else "Flashing Operation", lambda _c: fn(),
                      self._show, self._fail, destructive=destructive, timeout=timeout)

    # ---- read-only
    def reconnect(self) -> None:
        self._run("ADB reconnect", self.ctx.adb.reconnect, timeout=30)

    def read_info(self) -> None:
        s = self._serial()
        if s:
            self.run_task("ADB device info", "Device Scanning", lambda _c: self.ctx.adb.device_info(s),
                          lambda d: self._show("\n".join(f"{k}: {v}" for k, v in d.items())), self._fail, timeout=60)

    def logcat(self) -> None:
        s = self._serial()
        n = self.lines.value()
        if s:
            self._run("ADB logcat", lambda: self.ctx.adb.logcat(s, n), timeout=40)

    def screenshot(self) -> None:
        s = self._serial()
        if not s:
            return
        dest = self.ctx.output_dir() / "screenshots" / f"screen_{datetime.now():%Y%m%d_%H%M%S}.png"
        dest.parent.mkdir(parents=True, exist_ok=True)
        self._run("ADB screenshot", lambda: f"Saved: {self.ctx.adb.screenshot(s, dest)}", timeout=60)

    def pull(self) -> None:
        s = self._serial()
        if not s:
            return
        remote = self.remote.text().strip()
        out = self.ctx.output_dir() / "pulled"
        self._run("ADB pull", lambda: self.ctx.adb.pull(s, remote, out), timeout=320)

    # ---- guarded
    def reboot(self, mode: str) -> None:
        s = self._serial()
        if s and self._guarded(f"adb reboot {mode}") and confirm(self, "Confirm reboot", f"Reboot device to '{mode}'?"):
            self._run(f"ADB reboot {mode}", lambda: self.ctx.adb.reboot(s, mode), True, 40)

    def shell(self) -> None:
        s = self._serial()
        cmd = self.cmd.text().strip()
        if not s or not cmd or not self._guarded("adb shell"):
            return
        if confirm(self, "Run shell command", f"Run on the selected device:\n{cmd}"):
            self._run("ADB shell", lambda: self.ctx.adb.shell(s, cmd), True, 60)

    def install(self) -> None:
        s = self._serial()
        try:
            apk = validators.existing_file(self.apk.text(), (".apk",))
        except ValueError as exc:
            self.ctx.toast("warning", "Invalid APK", str(exc))
            return
        if s and self._guarded("adb install") and confirm(self, "Install APK", f"Install {apk.name}?"):
            self._run("ADB install", lambda: self.ctx.adb.install(s, apk), True, 320)

    def uninstall(self) -> None:
        s = self._serial()
        try:
            pkg = validators.package_name(self.pkg.text())
        except ValueError as exc:
            self.ctx.toast("warning", "Invalid package", str(exc))
            return
        if s and self._guarded("adb uninstall") and confirm(self, "Uninstall app", f"Uninstall {pkg}?"):
            self._run("ADB uninstall", lambda: self.ctx.adb.uninstall(s, pkg), True, 90)

    def push(self) -> None:
        s = self._serial()
        try:
            local = validators.existing_file(self.local.text())
        except ValueError as exc:
            self.ctx.toast("warning", "Invalid file", str(exc))
            return
        remote = self.remote.text().strip()
        if not remote:
            self.ctx.toast("warning", "Remote path is required")
            return
        if s and self._guarded("adb push") and confirm(self, "Push file", f"Push {local.name} to {remote}?"):
            self._run("ADB push", lambda: self.ctx.adb.push(s, Path(local), remote), True, 320)
