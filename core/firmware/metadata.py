"""Image-type detection from real file headers. Unknown stays Unknown; nothing is guessed."""
from __future__ import annotations

import struct
from dataclasses import dataclass, field


@dataclass
class ImageInfo:
    kind: str = "Unknown"
    detail: dict[str, str] = field(default_factory=dict)
    compression: str = "None"


def _boot_os_version(data: bytes) -> dict[str, str]:
    """Parse header_version / os_version / patch level from an Android boot image header."""
    out: dict[str, str] = {}
    if len(data) < 48:
        return out
    header_version, os_version = struct.unpack_from("<II", data, 40)
    if header_version <= 4:
        out["Boot header version"] = str(header_version)
    if os_version:
        a, b, c = (os_version >> 25) & 0x7F, (os_version >> 18) & 0x7F, (os_version >> 11) & 0x7F
        year, month = ((os_version >> 4) & 0x7F) + 2000, os_version & 0xF
        if 1 <= a <= 30 and 1 <= month <= 12:
            out["Android version"] = f"{a}.{b}.{c}"
            out["Security patch"] = f"{year}-{month:02d}"
    return out


def detect_image(head: bytes) -> ImageInfo:
    """Identify an image from (up to) its first 8 KiB."""
    if head.startswith(b"ANDROID!"):
        return ImageInfo("Android boot image", _boot_os_version(head))
    if head.startswith(b"VNDRBOOT"):
        return ImageInfo("Android vendor boot image")
    if head.startswith(b"\x3a\xff\x26\xed"):
        return ImageInfo("Android sparse image", compression="Sparse")
    if head.startswith(b"AVB0"):
        return ImageInfo("AVB vbmeta image")
    if head.startswith(b"\xd7\xb7\xab\x1e"):
        return ImageInfo("DTBO image")
    if head.startswith(b"\xd0\x0d\xfe\xed"):
        return ImageInfo("Device tree blob")
    if len(head) > 4100 and head[4096:4100] == b"gDla":
        return ImageInfo("Android super (LP metadata)")
    if len(head) >= 520 and head[512:520] == b"EFI PART":
        return ImageInfo("GPT partition table")
    if head.startswith(b"hsqs"):
        return ImageInfo("SquashFS", compression="SquashFS")
    if len(head) > 1028 and head[1024:1028] == b"\xe2\xe1\xf5\xe0":
        return ImageInfo("EROFS filesystem", compression="EROFS")
    if len(head) > 1082 and head[1080:1082] == b"\x53\xef":
        return ImageInfo("ext4 filesystem")
    if head.startswith(b"\x88\x16\x58\x88"):
        return ImageInfo("MediaTek image (MTK header)")
    if head.startswith(b"PK\x03\x04"):
        return ImageInfo("ZIP archive", compression="Deflate/ZIP")
    if head.startswith(b"\x1f\x8b"):
        return ImageInfo("gzip data", compression="gzip")
    if head.startswith(b"\x28\xb5\x2f\xfd"):
        return ImageInfo("Zstandard data", compression="zstd")
    if head.startswith(b"\x7fELF"):
        return ImageInfo("ELF binary")
    return ImageInfo()


def parse_key_value_text(text: str) -> dict[str, str]:
    """Parse `key=value` (build.prop) or `key: value` (android-info.txt) lines."""
    out: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        for sep in ("=", ":"):
            if sep in line:
                k, v = line.split(sep, 1)
                out[k.strip()] = v.strip()
                break
    return out
