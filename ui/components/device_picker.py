"""ComboBox listing detected devices of given kinds; explicit selection is required before actions."""
from __future__ import annotations

from PySide6.QtWidgets import QWidget
from qfluentwidgets import ComboBox

from core.devices.models import DeviceInfo, DeviceKind


class DevicePicker(ComboBox):
    def __init__(self, kinds: tuple[DeviceKind, ...], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._kinds = kinds
        self.setMinimumWidth(320)
        self.set_devices([])

    def set_devices(self, devices: list[DeviceInfo]) -> None:
        keep = self.serial()
        self.clear()
        mine = [d for d in devices if d.kind in self._kinds]
        if not mine:
            self.addItem("No device detected", userData="")
            return
        self.addItem("Select a device...", userData="")
        for d in mine:
            self.addItem(f"{d.kind.value}: {d.label}  [{d.masked_serial}]  ({d.state.value})", userData=d.serial)
        idx = next((i for i in range(self.count()) if self.itemData(i) == keep and keep), 0)
        self.setCurrentIndex(idx)

    def serial(self) -> str:
        """Serial of the explicitly selected device, or '' when none is selected."""
        if self.count() == 0:
            return ""
        return self.currentData() or ""
