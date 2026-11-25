"""Dashboard: live device overview driven by real scans, system status, activity and recent firmware."""
from __future__ import annotations

import platform

from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import BodyLabel, CaptionLabel, PushButton, StrongBodyLabel, SubtitleLabel

from config.constants import APP_TAGLINE, APP_VERSION
from core.android.platform_tools import tool_status
from core.devices.device_manager import ScanSummary
from core.devices.models import DeviceInfo, DeviceKind, DeviceState
from ui.components.common import card, muted, tinted
from ui.components.device_card import DeviceCard
from ui.context import UiContext
from ui.navigation import NavItem
from ui.pages.base_page import BasePage
from utils.file_utils import human_size


class DashboardPage(BasePage):
    def __init__(self, item: NavItem, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(item, ctx, parent)
        self.root.addWidget(muted(APP_TAGLINE, self))
        self._info: dict[str, dict[str, str]] = {}      # uid -> info actually read from the device
        self._fetching: set[str] = set()
        self._last: ScanSummary | None = None

        # Quick actions
        qa, qlay = card("Quick Actions", self)
        bar = QHBoxLayout()
        for text, key in (("Open MTK Flasher", "mtk_flasher"), ("Open Fastboot Tool", "fastboot"),
                          ("Create Firmware Bundle", "bundle_creator"), ("Firmware Analyzer", "firmware_analyzer")):
            b = PushButton(text, self)
            b.clicked.connect(lambda _=False, k=key: ctx.navigate(k))
            bar.addWidget(b)
        scan = PushButton("Scan Connected Devices", self)
        scan.clicked.connect(ctx.monitor.request_scan)
        bar.addWidget(scan)
        bar.addStretch(1)
        qlay.addLayout(bar)
        self.root.addWidget(qa)

        # Device overview counters
        self.counts_card, self.counts_lay = card("Device Overview", self)
        self.counts_label = BodyLabel("Waiting for the first scan...", self)
        self.counts_lay.addWidget(self.counts_label)
        self.errors_label = CaptionLabel("", self)
        self.errors_label.setWordWrap(True)
        self.counts_lay.addWidget(self.errors_label)
        self.root.addWidget(self.counts_card)

        # Device cards / empty state
        self.cards_host = QWidget(self)
        self.cards_lay = QVBoxLayout(self.cards_host)
        self.cards_lay.setContentsMargins(0, 0, 0, 0)
        self.root.addWidget(self.cards_host)

        # System overview
        self.sys_card, self.sys_lay = card("System Overview", self)
        self.sys_labels = [BodyLabel("", self) for _ in range(7)]
        for lb in self.sys_labels:
            self.sys_lay.addWidget(lb)
        self.root.addWidget(self.sys_card)

        # Recent activity + recent firmware
        self.act_card, self.act_lay = card("Recent Activities", self)
        self.act_body = QVBoxLayout()
        self.act_lay.addLayout(self.act_body)
        self.root.addWidget(self.act_card)
        self.fw_card, self.fw_lay = card("Recent Firmware", self)
        self.fw_body = QVBoxLayout()
        self.fw_lay.addLayout(self.fw_body)
        self.root.addWidget(self.fw_card)
        self.root.addStretch(1)

        ctx.monitor.scanned.connect(self._on_scan)
        ctx.events.task_updated.connect(self._on_task_event)
        self._refresh_system()
        self._refresh_history()
        self._render_devices(None)

    def _on_task_event(self, t) -> None:
        # progress events fire many times per second; history only changes when a task finishes
        if t.status.value in ("COMPLETED", "FAILED", "CANCELLED") and not t.internal:
            self._refresh_history()

    def on_show(self) -> None:
        self._refresh_system()
        self._refresh_history()

    # ---- live devices
    def _on_scan(self, summary: ScanSummary) -> None:
        self._last = summary
        self._render_devices(summary)
        for d in summary.devices:
            if d.kind in (DeviceKind.ADB, DeviceKind.FASTBOOT) and d.state is DeviceState.CONNECTED \
                    and d.uid not in self._info and d.uid not in self._fetching:
                self._fetch_info(d)

    def _fetch_info(self, d: DeviceInfo) -> None:
        self._fetching.add(d.uid)
        mgr = self.ctx.adb if d.kind is DeviceKind.ADB else self.ctx.fastboot

        def done(info: dict) -> None:
            self._fetching.discard(d.uid)
            self._info[d.uid] = info
            if self._last:
                self._render_devices(self._last)

        def failed(err: str) -> None:
            self._fetching.discard(d.uid)
            self._info[d.uid] = {"Info": f"unavailable ({err})"}
            if self._last:
                self._render_devices(self._last)

        self.run_task(f"Read device info ({d.kind.value})", "Device Scanning",
                      lambda _c: mgr.device_info(d.serial), done, failed, timeout=60,
                      internal=True)

    def _render_signature(self, summary: ScanSummary | None) -> tuple:
        if summary is None:
            return ()
        devs = tuple((d.uid, d.kind.value, d.state.value, d.label, d.vid_pid) for d in summary.devices)
        infos = tuple(sorted((uid, tuple(sorted(i.items()))) for uid, i in self._info.items()))
        return (devs, tuple(summary.errors), infos)

    def _render_devices(self, summary: ScanSummary | None) -> None:
        sig = self._render_signature(summary)
        if sig == getattr(self, "_rendered_sig", None):
            return          # nothing visible changed: keep the existing cards (no flicker, no rebuild)
        self._rendered_sig = sig
        while self.cards_lay.count():
            w = self.cards_lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        if summary is None:
            return
        n = summary.count
        self.counts_label.setText(
            f"Connected: {summary.total}   |   ADB: {n(DeviceKind.ADB)}   |   Fastboot: {n(DeviceKind.FASTBOOT)}   |   "
            f"MTK ports: {n(DeviceKind.MTK)}   |   Other serial/USB: {n(DeviceKind.SERIAL) + n(DeviceKind.USB)}")
        self.errors_label.setText("Scan notes: " + " ; ".join(summary.errors) if summary.errors else "")
        android = [d for d in summary.devices if d.kind in (DeviceKind.ADB, DeviceKind.FASTBOOT, DeviceKind.MTK)]
        if not android:
            c, lay = card("No device connected", self.cards_host)
            lay.addWidget(SubtitleLabel("Connect a device", c))
            for step in ("1. Connect the phone with a data-capable USB cable.",
                         "2. For ADB: enable Developer options > USB debugging and accept the prompt on the phone.",
                         "3. For Fastboot: boot the phone into its bootloader (e.g. 'adb reboot bootloader').",
                         "4. MediaTek BROM/preloader ports appear here once the driver is installed."):
                lay.addWidget(BodyLabel(step, c))
            self.cards_lay.addWidget(c)
            return
        for d in android:
            if d.kind is DeviceKind.FASTBOOT:
                cardw = DeviceCard(d, self._info.get(d.uid), "Open Fastboot Utility", lambda: self.ctx.navigate("fastboot"), self.cards_host)
            elif d.kind is DeviceKind.ADB:
                cardw = DeviceCard(d, self._info.get(d.uid), "Open ADB Tools", lambda: self.ctx.navigate("adb_tools"), self.cards_host)
            else:
                cardw = DeviceCard(d, None, "Open MTK Flasher", lambda: self.ctx.navigate("mtk_flasher"), self.cards_host)
            self.cards_lay.addWidget(cardw)

    # ---- system / history
    def _refresh_system(self) -> None:
        """Tool version probes run subprocesses, so they happen on a worker thread."""
        s = self.ctx.settings
        adb_p, fb_p = s.adb_path, s.fastboot_path
        self.run_task("Check platform tools", "Diagnostic Scan",
                      lambda _c: (tool_status("adb", adb_p), tool_status("fastboot", fb_p)),
                      lambda r: self._show_system(*r), lambda e: self._show_system(None, None), timeout=30,
                      internal=True)
        self._show_system(None, None)

    def _show_system(self, adb, fb) -> None:
        s = self.ctx.settings
        rt = self.ctx.boot.runtime
        usb = self._last
        usb_ok = usb is not None and not any(e.lower().startswith("usb") or "pyusb" in e or "libusb" in e for e in usb.errors)
        vals = [
            f"Application version: {APP_VERSION}", f"Python runtime: {rt.python_version}",
            f"Platform: {platform.system()} {platform.release()} ({platform.machine()})",
            f"USB service: {'running (monitor active)' if usb_ok else 'limited - see scan notes' if usb else 'starting...'}",
            "ADB service: " + ("checking..." if adb is None else f"available {adb.version}" if adb.found else "not found"),
            "Fastboot: " + ("checking..." if fb is None else f"available {fb.version}" if fb.found else "not found"),
            f"Operation mode: {s.operation_mode.upper()}",
        ]
        for lb, v in zip(self.sys_labels, vals):
            lb.setText(v)

    def _refresh_history(self) -> None:
        self._fill(self.act_body, [f"{r['ts']}  [{r['category']}]  {r['message']}" for r in self.ctx.activity.recent(10)],
                   "No activity yet.")
        rows = self.ctx.firmware_repo.recent(5)
        self._fill(self.fw_body, [f"{r['name']}  |  {r['model']}  |  v{r['version']}  |  {human_size(r['size'])}  |  {r['status']}"
                                  for r in rows], "No firmware analysed yet.")

    @staticmethod
    def _fill(layout: QVBoxLayout, lines: list[str], empty: str) -> None:
        while layout.count():
            w = layout.takeAt(0).widget()
            if w:
                w.deleteLater()
        for ln in lines or [empty]:
            layout.addWidget(CaptionLabel(ln))
