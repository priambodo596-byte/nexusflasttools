"""Device card for the dashboard. Shows only data that was actually read; serials are masked."""
from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import BodyLabel, CaptionLabel, CardWidget, PushButton, StrongBodyLabel

from core.devices.models import DeviceInfo, DeviceKind, DeviceState
from ui.components.common import tinted

_STATE_KIND = {DeviceState.CONNECTED: "ok", DeviceState.UNAUTHORIZED: "warn", DeviceState.OFFLINE: "warn",
               DeviceState.BUSY: "accent", DeviceState.UNSUPPORTED: "danger", DeviceState.DISCONNECTED: "muted"}


class DeviceCard(CardWidget):
    def __init__(self, dev: DeviceInfo, info: dict[str, str] | None, shortcut_text: str = "",
                 on_shortcut=None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        head = QHBoxLayout()
        head.addWidget(StrongBodyLabel(f"{dev.kind.value.upper()}  -  {dev.label or 'Device'}", self), 1)
        state = BodyLabel(dev.state.value, self)
        tinted(state, _STATE_KIND.get(dev.state, "muted"))
        head.addWidget(state)
        lay.addLayout(head)
        lines = [f"Serial: {dev.masked_serial}", f"Vendor (from USB VID): {dev.vendor.value}"
                 if dev.kind is not DeviceKind.ADB else ""]
        if dev.kind is DeviceKind.ADB and dev.state is DeviceState.UNAUTHORIZED:
            lines.append("Authorise this computer on the device screen.")
        for k, v in (info or {}).items():
            if k != "Serial":
                lines.append(f"{k}: {v}")
        if info is None and dev.kind in (DeviceKind.ADB, DeviceKind.FASTBOOT) and dev.state is DeviceState.CONNECTED:
            lines.append("Reading device information...")
        for ln in lines:
            if ln:
                lay.addWidget(BodyLabel(ln, self))
        if dev.note:
            lay.addWidget(CaptionLabel(dev.note, self))
        if shortcut_text and on_shortcut:
            btn = PushButton(shortcut_text, self)
            btn.clicked.connect(on_shortcut)
            lay.addWidget(btn)
