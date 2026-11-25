"""Selective redaction of secrets and identifiers (lowest layer: only ``utils.masking`` is imported).

Goal: logs and crash reports stay useful for debugging (commands, error text, structure) while device
serials, tokens, credentials and the Windows/macOS/Linux account name disappear. Redaction is applied by
``RedactingFormatter`` so it also covers formatted tracebacks.
"""
from __future__ import annotations

import logging
import re
import threading
from typing import Iterable

from utils.masking import mask_serial

_MIN_SECRET_LEN = 4
_known_secrets: set[str] = set()
_lock = threading.Lock()

_SENSITIVE_KEY = r"(?:pass(?:word|wd)?|pwd|token|secret|api[_-]?key|access[_-]?key|private[_-]?key|credential[s]?|authorization|auth[_-]?token)"

# key=value, key: value, "key": "value"  ->  key=***
_KV_RE = re.compile(
    rf"(?P<key>[\"']?[\w.\-]*{_SENSITIVE_KEY}[\w.\-]*[\"']?\s*[:=]\s*)(?P<q>[\"']?)(?P<val>[^\s\"',;&]+)(?P=q)",
    re.IGNORECASE)
_BEARER_RE = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=\-]{8,}")
# command-line flags that take a secret value
_FLAG_RE = re.compile(
    rf"(?i)(?P<flag>--?{_SENSITIVE_KEY})(?P<sep>[=\s]+)(?P<val>[^\s\"']+)")
# serial given as an option or as a labelled value
_SERIAL_FLAG_RE = re.compile(r"(?P<flag>(?<!\S)(?:-s|--serial)[=\s]+)(?P<val>[A-Za-z0-9_\-:.]{4,})")
_SERIAL_LABEL_RE = re.compile(
    r"(?i)(?P<label>[\"']?\b(?:serial(?:[ _-]?no(?:umber)?)?|ro\.(?:boot\.)?serialno|iSerial)\b[\"']?\s*(?:[:=]|\]:\s*\[)\s*[\"']?)"
    r"(?P<val>[A-Za-z0-9_\-:.]{4,})")
# `adb devices` / `fastboot devices` rows: "<serial>\t<state>"
_DEVICE_ROW_RE = re.compile(
    r"(?im)^(?P<ser>[A-Za-z0-9_\-:.]{6,})(?P<gap>[ \t]+)(?P<state>device|offline|unauthorized|fastboot\w*|recovery|sideload|bootloader)\b")
# account names inside home directories
_WIN_HOME_RE = re.compile(r"(?i)(?P<pre>[A-Za-z]:[\\/]+Users[\\/]+)(?P<user>[^\\/\s\"'<>|:*?]+)")
_UNIX_HOME_RE = re.compile(r"(?P<pre>(?:/home|/Users)/)(?P<user>[^/\s\"']+)")


def register_secret(value: str) -> None:
    """Remember a value (e.g. a device serial seen by ADB) so it is masked wherever it appears in logs."""
    v = (value or "").strip()
    if len(v) >= _MIN_SECRET_LEN:
        with _lock:
            _known_secrets.add(v)


def forget_secrets() -> None:
    with _lock:
        _known_secrets.clear()


def _known() -> list[str]:
    with _lock:
        return sorted(_known_secrets, key=len, reverse=True)      # longest first: no partial overlaps


def redact_text(text: str, extra_secrets: Iterable[str] = ()) -> str:
    """Return ``text`` with secrets and identifiers masked. Never raises; returns the input on failure."""
    if not text:
        return text
    try:
        out = text
        out = _BEARER_RE.sub(lambda m: f"{m.group(1)} ***", out)
        out = _FLAG_RE.sub(lambda m: f"{m.group('flag')}{m.group('sep')}***", out)
        out = _KV_RE.sub(lambda m: f"{m.group('key')}{m.group('q')}***{m.group('q')}", out)
        out = _SERIAL_FLAG_RE.sub(lambda m: f"{m.group('flag')}{mask_serial(m.group('val'))}", out)
        out = _SERIAL_LABEL_RE.sub(lambda m: f"{m.group('label')}{mask_serial(m.group('val'))}", out)
        out = _DEVICE_ROW_RE.sub(lambda m: f"{mask_serial(m.group('ser'))}{m.group('gap')}{m.group('state')}", out)
        out = _WIN_HOME_RE.sub(lambda m: f"{m.group('pre')}<user>", out)
        out = _UNIX_HOME_RE.sub(lambda m: f"{m.group('pre')}<user>", out)
        for secret in (*_known(), *(s for s in extra_secrets if s and len(s) >= _MIN_SECRET_LEN)):
            if secret in out:
                out = out.replace(secret, mask_serial(secret))
        return out
    except Exception:                                      # redaction must never break logging
        return text


def redact_args(args: Iterable[str]) -> list[str]:
    """Redact an argument list before logging: values after -s/--serial and sensitive flags are hidden."""
    items = [str(a) for a in args]
    out: list[str] = []
    hide_next = mask_next = False
    for a in items:
        if mask_next:
            out.append(mask_serial(a))
            mask_next = False
            continue
        if hide_next:
            out.append("***")
            hide_next = False
            continue
        if a in ("-s", "--serial"):
            out.append(a)
            mask_next = True
            continue
        if re.fullmatch(rf"(?i)--?{_SENSITIVE_KEY}", a):
            out.append(a)
            hide_next = True
            continue
        out.append(redact_text(a))
    return out


class RedactingFormatter(logging.Formatter):
    """Formats the record normally (including exception text) and redacts the final string."""

    def format(self, record: logging.LogRecord) -> str:
        return redact_text(super().format(record))
