"""Metadata, manifest, checksums and README generation for bundles."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

from config.constants import APP_NAME, APP_VERSION

BUNDLE_FORMAT = "nexus-firmware-bundle"
BUNDLE_VERSION = 1


@dataclass
class ProjectInfo:
    project_name: str
    manufacturer: str
    device_model: str
    firmware_version: str
    region: str = ""
    android_version: str = ""
    build_number: str = ""
    description: str = ""
    author: str = ""


@dataclass
class ManifestEntry:
    path: str       # path inside the archive, e.g. firmware/boot.img
    size: int
    sha256: str


@dataclass
class Manifest:
    entries: list[ManifestEntry] = field(default_factory=list)


def build_metadata(info: ProjectInfo, fmt: str) -> dict:
    d = asdict(info)
    d.update({
        "format": BUNDLE_FORMAT, "bundle_version": BUNDLE_VERSION, "container": fmt,
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "created_by": f"{APP_NAME} {APP_VERSION}",
        "flashable_note": "This archive is a firmware container for Nexus Flash Studio. It is NOT a "
                          "recovery-flashable ZIP and NOT a Sony FTF file.",
    })
    return d


def manifest_json(m: Manifest) -> str:
    return json.dumps({"files": [asdict(e) for e in m.entries]}, indent=2)


def checksums_text(m: Manifest) -> str:
    return "".join(f"{e.sha256}  {e.path}\n" for e in m.entries)


def readme_text(info: ProjectInfo, fmt: str, file_count: int) -> str:
    return (f"# {info.project_name}\n\n"
            f"- Manufacturer: {info.manufacturer}\n- Model: {info.device_model}\n"
            f"- Firmware version: {info.firmware_version}\n- Region: {info.region or 'n/a'}\n"
            f"- Android: {info.android_version or 'n/a'}\n- Build: {info.build_number or 'n/a'}\n"
            f"- Author: {info.author or 'n/a'}\n- Files: {file_count}\n- Container: {fmt}\n\n"
            f"{info.description}\n\nCreated with {APP_NAME} {APP_VERSION}.\n"
            f"Verify integrity with checksums.sha256 before use. This is not a recovery-flashable package.\n")
