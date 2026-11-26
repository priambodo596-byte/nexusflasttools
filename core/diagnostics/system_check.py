"""System diagnostics: environment, tools, USB and COM state. Read-only; changes nothing."""
from __future__ import annotations

import json
import os
import platform
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from app.runtime_check import check_runtime
from core.android.platform_tools import tool_status
from core.devices.usb_detector import enumerate_serial_ports, enumerate_usb_devices


@dataclass
class DiagnosticReport:
    created: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    python: dict = field(default_factory=dict)
    platform: dict = field(default_factory=dict)
    dependencies: list[dict] = field(default_factory=list)
    tools: list[dict] = field(default_factory=list)
    usb_devices: list[dict] = field(default_factory=list)
    com_ports: list[dict] = field(default_factory=list)
    drivers: list[str] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)


def _dev_dict(d) -> dict:
    return {"label": d.label, "vid_pid": d.vid_pid, "vendor": d.vendor.value, "serial": d.masked_serial,
            "note": d.note}


def run_diagnostics(adb_path: str = "", fastboot_path: str = "") -> DiagnosticReport:
    rep = DiagnosticReport()
    rt = check_runtime()
    rep.python = {"version": rt.python_version, "supported": rt.python_ok, "executable": sys.executable,
                  "untested": rt.python_untested}
    rep.platform = {"system": platform.system(), "release": platform.release(), "machine": platform.machine()}
    rep.dependencies = [asdict(d) for d in rt.dependencies]
    if rt.python_untested:
        rep.issues.append(f"Python {rt.python_version} is newer than the declared target range (3.11-3.13); "
                          "dependency compatibility is unverified.")
    for d in rt.missing_required:
        rep.issues.append(f"Missing required dependency: pip install {d.requirement}")
    for d in rt.missing_optional:
        rep.issues.append(f"Optional dependency not installed: {d.requirement}")
    for name, custom in (("adb", adb_path), ("fastboot", fastboot_path)):
        st = tool_status(name, custom)
        rep.tools.append({"name": name, "found": st.found, "path": str(st.path or ""), "version": st.version,
                          "detail": st.detail})
        if not st.found:
            rep.issues.append(f"{name}: {st.detail or 'not available'}")
    usb = enumerate_usb_devices()
    com = enumerate_serial_ports()
    rep.usb_devices = [_dev_dict(d) for d in usb.devices]
    rep.com_ports = [{**_dev_dict(d), "port": d.extra.get("port", "")} for d in com.devices]
    rep.issues.extend(usb.errors + com.errors)
    if sys.platform == "win32":
        rep.drivers.append("Driver status is shown in Windows Device Manager (use 'Open Device Manager').")
        for d in usb.devices + com.devices:
            if d.vendor.value != "Unknown USB Device" and d.note:
                rep.drivers.append(f"{d.label}: {d.note}")
    else:
        rep.drivers.append("Driver status is not inspected on this platform.")
    return rep


def open_device_manager() -> bool:
    """Open Windows Device Manager (user-initiated). Returns False on other platforms."""
    if sys.platform != "win32":
        return False
    os.startfile("devmgmt.msc")  # type: ignore[attr-defined]
    return True


def export_report(rep: DiagnosticReport, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(rep.to_json(), encoding="utf-8")
    return path
