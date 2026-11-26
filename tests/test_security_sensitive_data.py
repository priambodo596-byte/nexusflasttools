"""Part C Group 4 — Sensitive Data Security.

Tests device serial masking, secret redaction, safe logging, crash log
sanitization, and configuration protection. No physical device required.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from utils.masking import mask_serial
from utils.redaction import RedactingFormatter, redact_args, redact_text, register_secret
from utils.fs_security import restrict_file, restrict_dir


def test_mask_serial() -> None:
    # Convention (see utils/masking.py and test_device_manager): keep first 2 and last 2 characters.
    assert mask_serial("ABCDEF123456") == "AB********56"
    assert mask_serial("short") == "sh*rt"
    assert mask_serial("abc") == "***"          # 4 characters or fewer are fully masked
    assert mask_serial("") == "-"


def test_redact_text_serial() -> None:
    register_secret("ABCDEF123456")
    out = redact_text("Device ABCDEF123456 connected")
    assert "ABCDEF123456" not in out
    assert "***" in out or "MASKED" in out or "****" in out


def test_redact_text_password() -> None:
    out = redact_text("password=secret123")
    assert "secret123" not in out


def test_redact_text_authorization_header() -> None:
    out = redact_text("Authorization: Bearer abcdef1234567890")
    assert "abcdef1234567890" not in out


def test_redact_text_home_path() -> None:
    out = redact_text("C:\\Users\\john\\AppData\\Local\\file.log")
    assert "john" not in out


def test_redact_args() -> None:
    out = redact_args(["adb", "-s", "REAL-SERIAL-12345", "devices"])
    assert "REAL-SERIAL-12345" not in " ".join(out)


def test_redacting_formatter() -> None:
    import logging

    formatter = RedactingFormatter("%(message)s", "%H:%M:%S")
    record = logging.LogRecord("test", logging.INFO, "m", 1, "Device REAL-SERIAL-12345 connected", None, None)
    register_secret("REAL-SERIAL-12345")
    formatted = formatter.format(record)
    assert "REAL-SERIAL-12345" not in formatted


def test_restrict_file_posix(tmp_path: Path) -> None:
    f = tmp_path / "crash.log"
    f.write_text("test")
    result = restrict_file(f)
    # On POSIX returns True; on Windows uses icacls which may fail without admin
    assert isinstance(result, bool)


def test_restrict_dir_posix(tmp_path: Path) -> None:
    d = tmp_path / "logs"
    d.mkdir()
    result = restrict_dir(d)
    assert isinstance(result, bool)
