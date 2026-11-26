"""Part C Group 2 — Subprocess Security.

Tests argument validation, shell disabled, executable validation, timeout, output
limitation, process cancellation, process cleanup, exit code verification, and
redacted command logging. No physical device required.
"""
from __future__ import annotations

import sys
import threading
from pathlib import Path

import pytest

from utils.process_utils import (
    CommandResult,
    run_command,
    validate_args,
    validate_executable,
)


_SLEEPER = [sys.executable, "-c", "import time; time.sleep(60)"]   # portable long-running command


def test_command_string_rejected() -> None:
    with pytest.raises(ValueError):
        validate_args("echo hello")


def test_empty_command_rejected() -> None:
    with pytest.raises(ValueError):
        validate_args([])


def test_nul_byte_rejected() -> None:
    with pytest.raises(ValueError):
        validate_args(["echo", "a\x00b"])


def test_argument_too_long() -> None:
    with pytest.raises(ValueError):
        validate_args(["echo", "x" * (32 * 1024 + 1)])


def test_valid_argument_list() -> None:
    result = validate_args(["echo", "hello", "world"])
    assert result == ["echo", "hello", "world"]


def test_run_command_ok() -> None:
    res = run_command([sys.executable, "-c", "print('hello')"])
    assert res.ok
    assert res.returncode == 0
    assert "hello" in res.stdout


def test_run_command_not_ok() -> None:
    res = run_command([sys.executable, "-c", "pass"], expected_codes=(0,))
    # Use a command that fails
    res = run_command([sys.executable, "-c", "raise SystemExit(1)"])
    assert not res.ok
    assert res.returncode != 0


def test_expected_codes() -> None:
    res = run_command([sys.executable, "-c", "raise SystemExit(1)"], expected_codes=(0, 1))
    assert res.ok


def test_timeout_cancels_process() -> None:
    res = run_command(_SLEEPER, timeout=0.5)
    assert res.timed_out or res.cancelled
    assert not res.ok


def test_cancel_event() -> None:
    cancel = threading.Event()
    timer = threading.Timer(0.3, cancel.set)     # cancel while the command is still running
    timer.start()
    try:
        res = run_command(_SLEEPER, timeout=30, cancel=cancel)
    finally:
        timer.cancel()
    assert res.cancelled
    assert not res.timed_out
    assert not res.ok


def test_output_limited() -> None:
    res = run_command([sys.executable, "-c", "print('x' * 100000)"], max_output=100)
    # Output should be truncated or bounded
    assert len(res.stdout) <= 100 + 1024  # small tolerance for chunk boundary


def test_validate_executable_absolute_required(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        validate_executable("adb")


def test_validate_executable_not_found(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        validate_executable(str(tmp_path / "nonexistent_adb.exe"))


def test_validate_executable_wrong_name(tmp_path: Path) -> None:
    fake = tmp_path / "notadb.exe"
    fake.write_bytes(b"x")
    with pytest.raises(ValueError):
        validate_executable(str(fake), allowed_stems={"adb"})


def test_command_logging_redacted(caplog) -> None:
    import logging

    caplog.set_level(logging.DEBUG)
    run_command(["adb", "-s", "REAL-SERIAL-12345", "devices"])
    # serial should be redacted in debug log
    redacted = [r.getMessage() for r in caplog.records if "run:" in r.getMessage()]
    assert redacted
    assert "REAL-SERIAL-12345" not in " ".join(redacted)


def _has_false() -> bool:
    import shutil

    return shutil.which("false") is not None
