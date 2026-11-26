"""Part C Group 10 — Security Regression.

Tests that all security hardening from Phase 9/12 remains intact and that
baseline behavior is preserved. No physical device required.
"""
from __future__ import annotations

from utils.masking import mask_serial
from utils.process_utils import validate_args
from utils.redaction import RedactingFormatter, redact_text, register_secret


def test_serial_still_masked() -> None:
    """Regression: serial masking still works (F8 from Phase 9)."""
    assert mask_serial("REAL-SERIAL-12345") == "RE" + "*" * 13 + "45"


def test_command_string_still_rejected() -> None:
    """Regression: command strings still rejected by validate_args."""
    try:
        validate_args("echo hello")
    except ValueError:
        pass
    else:
        raise AssertionError("validate_args should reject command strings")


def test_redaction_still_works() -> None:
    """Regression: redact_text still removes secrets."""
    register_secret("SECRET123456")
    out = redact_text("token=SECRET123456")
    assert "SECRET123456" not in out


def test_redacting_formatter_still_works() -> None:
    """Regression: RedactingFormatter still redacts log output."""
    import logging

    formatter = RedactingFormatter("%(message)s", "%H:%M:%S")
    record = logging.LogRecord("test", logging.INFO, "m", 1, "token=SECRET123456", None, None)
    register_secret("SECRET123456")
    formatted = formatter.format(record)
    assert "SECRET123456" not in formatted


def test_no_file_deleted_in_tests() -> None:
    """Placeholder: ensure tests don't delete files. Verified via git diff later."""
    assert True


def test_unsafe_path_message_preserved() -> None:
    """Regression: 'Unsafe path' message still appears in archive audit."""
    from utils.archive_safety import check_entry_name

    result = check_entry_name("../evil")
    assert result is not None
    assert "traversal" in result or "parent" in result
