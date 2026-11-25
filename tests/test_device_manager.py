from __future__ import annotations

from app.event_bus import EventBus
from core.android.adb_manager import AdbManager, parse_devices, parse_getprop
from core.android.fastboot_manager import FastbootManager, parse_getvar
from core.devices.device_classifier import classify
from core.devices.device_manager import DeviceManager
from core.devices.device_registry import TOPIC_CONNECTED, TOPIC_DISCONNECTED, DeviceRegistry
from core.devices.models import DeviceInfo, DeviceKind, DeviceState, Vendor, mask_serial
from core.devices.usb_detector import ScanResult
from core.errors import NexusError
from core.safety import ModeGuard
from utils.process_utils import CommandResult

import pytest


def dev(serial, kind=DeviceKind.ADB, state=DeviceState.CONNECTED):
    return DeviceInfo(f"{kind.value}:{serial}", kind, state, serial=serial, label="Phone")


def manager(adb=None, fb=None, bus=None):
    empty = lambda: ScanResult()  # noqa: E731
    return DeviceManager(DeviceRegistry(bus), adb, fb, usb=empty, serial=empty)


def test_no_device():
    m = manager(lambda: [])
    s = m.scan()
    assert s.total == 0 and m.overall_status() == "No Device"


def test_single_adb_device():
    m = manager(lambda: [dev("ABC123456")])
    assert m.scan().count(DeviceKind.ADB) == 1 and m.overall_status() == "ADB Device"


def test_single_fastboot_device():
    m = manager(None, lambda: [dev("FB1", DeviceKind.FASTBOOT)])
    m.scan()
    assert m.overall_status() == "Fastboot Device"


def test_multiple_devices():
    m = manager(lambda: [dev("A1"), dev("A2")])
    s = m.scan()
    assert s.multiple_android and m.overall_status() == "Multiple Devices"


def test_unauthorized_and_offline():
    m = manager(lambda: [dev("A1", state=DeviceState.UNAUTHORIZED)])
    m.scan()
    assert m.overall_status() == "ADB Unauthorized"
    m = manager(lambda: [dev("A1", state=DeviceState.OFFLINE)])
    m.scan()
    assert m.overall_status() == "ADB Offline"


def test_disconnect_and_connect_events():
    bus, events = EventBus(), []
    bus.subscribe(TOPIC_CONNECTED, lambda d: events.append(("c", d.serial)))
    bus.subscribe(TOPIC_DISCONNECTED, lambda d: events.append(("d", d.serial)))
    present = [dev("A1")]
    m = manager(lambda: list(present), bus=bus)
    m.scan()
    present.clear()
    m.scan()
    assert events == [("c", "A1"), ("d", "A1")] and m.registry.snapshot() == []


def test_provider_failure_is_reported_not_hidden():
    def boom():
        raise NexusError("E1005", "adb died")

    s = manager(boom, lambda: [dev("FB", DeviceKind.FASTBOOT)]).scan()
    assert any("adb died" in e for e in s.errors) and s.count(DeviceKind.FASTBOOT) == 1


def test_serial_masking():
    assert mask_serial("ABCDEFGH") == "AB****GH" and mask_serial("abc") == "***" and mask_serial("") == "-"


def test_classification_is_a_hint():
    c = classify(0x0E8D, 0x0003)
    assert c.vendor is Vendor.MEDIATEK and "BROM" in c.hint and "not guaranteed" in c.note
    assert classify(0x1234, 1).vendor is Vendor.UNKNOWN and classify(None, None).vendor is Vendor.UNKNOWN


def test_parse_adb_outputs():
    out = ("* daemon started successfully\nList of devices attached\n"
           "ABC123\tdevice usb:1-1 product:x model:Pixel_7 device:panther transport_id:1\n"
           "DEF456\tunauthorized usb:1-2 transport_id:2\nGHI789\toffline\n")
    rows = parse_devices(out)
    assert [(r[0], r[1]) for r in rows] == [("ABC123", "device"), ("DEF456", "unauthorized"), ("GHI789", "offline")]
    assert rows[0][2]["model"] == "Pixel_7"
    props = parse_getprop("[ro.product.model]: [Pixel 7]\n[ro.empty]: []\njunk\n")
    assert props == {"ro.product.model": "Pixel 7", "ro.empty": ""}


def test_parse_getvar_from_stderr():
    res = CommandResult(("fastboot",), 0, "", "product: panther\nFinished. Total time: 0.001s\n")
    assert parse_getvar(res, "product") == "panther"
    assert parse_getvar(res, "unlocked") == ""


def test_guard_blocks_state_changes_outside_hardware_mode(tmp_path):
    mode = {"v": "simulation"}
    guard = ModeGuard(lambda: mode["v"])
    adb, fb = AdbManager(lambda: None, guard), FastbootManager(lambda: None, guard)
    for call in (lambda: adb.reboot("S1"), lambda: adb.shell("S1", "id"), lambda: adb.uninstall("S1", "com.a.b"),
                 lambda: fb.reboot("S1"), lambda: fb.flash("S1", "boot", tmp_path / "x.img", True)):
        with pytest.raises(NexusError) as e:
            call()
        assert e.value.code == "E3001"
    mode["v"] = "read_only"
    with pytest.raises(NexusError) as e:
        adb.reboot("S1")
    assert e.value.code == "E3001"
    mode["v"] = "hardware"
    with pytest.raises(NexusError) as e:           # now permitted by mode; fails because no adb executable
        adb.reboot("S1")
    assert e.value.code == "E3005"


def test_fastboot_flash_requires_confirmation_and_blocks_critical(tmp_path):
    guard = ModeGuard(lambda: "hardware")
    fb = FastbootManager(lambda: None, guard)
    img = tmp_path / "x.img"
    img.write_bytes(b"1")
    with pytest.raises(NexusError) as e:
        fb.flash("S1", "boot", img, confirmed=False)
    assert e.value.code == "E3004"
    fb.list_devices = lambda: [dev("S1", DeviceKind.FASTBOOT)]       # type: ignore[method-assign]
    with pytest.raises(NexusError) as e:
        fb.flash("S1", "nvram", img, confirmed=True)
    assert e.value.code == "E3002"
    rep = fb.verify_before_flash("S1", "boot", img)
    assert rep.ok and rep.risk == "medium"
    assert not fb.verify_before_flash("OTHER", "boot", img).ok
    assert not fb.verify_before_flash("S1", "bad name!", img).ok
    assert not fb.verify_before_flash("S1", "boot", tmp_path / "missing.img").ok
