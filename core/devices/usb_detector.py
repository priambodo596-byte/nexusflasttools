"""Read-only USB / COM enumeration. Never opens a device for writing."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from core.devices.device_classifier import classify
from core.devices.models import DeviceInfo, DeviceKind, DeviceState, Vendor

log = logging.getLogger(__name__)


@dataclass
class ScanResult:
    devices: list[DeviceInfo] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def enumerate_serial_ports() -> ScanResult:
    """List COM/tty ports through pyserial (metadata only)."""
    res = ScanResult()
    try:
        from serial.tools import list_ports
    except ImportError:
        res.errors.append("pyserial is not installed (pip install pyserial).")
        return res
    try:
        ports = list(list_ports.comports())
    except Exception as exc:  # platform backends can raise OSError and others
        log.exception("COM port enumeration failed")
        res.errors.append(f"COM port enumeration failed: {exc}")
        return res
    for p in ports:
        c = classify(p.vid, p.pid)
        kind = DeviceKind.MTK if c.vendor is Vendor.MEDIATEK else DeviceKind.SERIAL
        res.devices.append(DeviceInfo(
            uid=f"serial:{p.device}", kind=kind, state=DeviceState.CONNECTED, vendor=c.vendor,
            label=p.description or p.device, vid=p.vid, pid=p.pid, serial=p.serial_number or "",
            note=" ".join(x for x in (c.hint, c.note) if x),
            extra={"port": p.device, "hwid": p.hwid or ""},
        ))
    return res


def enumerate_usb_devices() -> ScanResult:
    """List USB devices through pyusb (descriptors only; needs a libusb backend)."""
    res = ScanResult()
    try:
        import usb.core
        import usb.backend.libusb1 as libusb1
    except ImportError:
        res.errors.append("pyusb is not installed (pip install pyusb).")
        return res
    try:
        if libusb1.get_backend() is None:
            res.errors.append("No libusb backend found; USB enumeration unavailable "
                              "(install libusb, e.g. the libusb-1.0.dll next to python).")
            return res
        found = list(usb.core.find(find_all=True) or [])
    except Exception as exc:
        log.exception("USB enumeration failed")
        res.errors.append(f"USB enumeration failed: {exc}")
        return res
    for d in found:
        c = classify(d.idVendor, d.idProduct)
        res.devices.append(DeviceInfo(
            uid=f"usb:{d.bus}:{d.address}:{d.idVendor:04x}:{d.idProduct:04x}", kind=DeviceKind.USB,
            state=DeviceState.CONNECTED, vendor=c.vendor,
            label=f"USB device {d.idVendor:04X}:{d.idProduct:04X}", vid=d.idVendor, pid=d.idProduct,
            note=" ".join(x for x in (c.hint, c.note) if x),
            extra={"bus": str(d.bus), "address": str(d.address)},
        ))
    return res
