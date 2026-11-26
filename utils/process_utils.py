"""Safe subprocess execution.

Rules enforced here: argument lists only (never a shell), validated arguments, timeout, hard output cap
that bounds memory *while* the process runs, cooperative cancellation, whole process-tree cleanup, explicit
exit-code policy, and redacted command logging. ``run_command`` never raises for normal failures; inspect
the returned ``CommandResult``.
"""
from __future__ import annotations

import logging
import os
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping

from utils.masking import mask_serial
from utils.redaction import redact_args

log = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 15.0
MAX_OUTPUT_BYTES = 2 * 1024 * 1024
MAX_ARG_LENGTH = 32 * 1024
_READ_CHUNK = 64 * 1024
_POLL = 0.05


@dataclass(frozen=True)
class CommandResult:
    args: tuple[str, ...]
    returncode: int | None      # None when the process never ran / timed out / was cancelled
    stdout: str
    stderr: str
    timed_out: bool = False
    truncated: bool = False
    error: str = ""             # e.g. executable not found, invalid arguments
    stdout_bytes: bytes = b""
    cancelled: bool = False
    expected_codes: tuple[int, ...] = (0,)

    @property
    def ok(self) -> bool:
        return (self.returncode is not None and self.returncode in self.expected_codes
                and not self.timed_out and not self.cancelled and not self.error)


def _mask_args(args: list[str]) -> list[str]:
    """Hide device serials (the value after -s) before an argument list is logged."""
    out: list[str] = []
    for i, a in enumerate(args):
        out.append(mask_serial(a) if i > 0 and args[i - 1] == "-s" else a)
    return out


def validate_args(args: object) -> list[str]:
    """Return the cleaned argument list or raise ValueError. A command string is never accepted."""
    if isinstance(args, (str, bytes)) or not isinstance(args, (list, tuple)):
        raise ValueError("command must be an argument list, not a string")
    items = list(args)
    if not items:
        raise ValueError("empty command")
    for a in items:
        if not isinstance(a, str):
            raise ValueError(f"argument is not text: {type(a).__name__}")
        if "\x00" in a:
            raise ValueError("NUL byte in argument")
        if len(a) > MAX_ARG_LENGTH:
            raise ValueError("argument too long")
    if not items[0].strip():
        raise ValueError("empty executable")
    return items


def validate_executable(path: str | Path, allowed_stems: Iterable[str] | None = None) -> Path:
    """Check an executable chosen by the user: absolute, an existing regular file, optionally a known name.

    ``allowed_stems`` compares the file name without extension, case-insensitively (e.g. {"adb"}).
    """
    p = Path(str(path).strip().strip('"'))
    if not p.is_absolute():
        raise ValueError("executable path must be absolute")
    if not p.is_file():
        raise ValueError(f"executable not found: {p.name}")
    if allowed_stems is not None and p.stem.lower() not in {s.lower() for s in allowed_stems}:
        raise ValueError(f"unexpected executable name {p.name!r}")
    return p


def kill_process_tree(proc: subprocess.Popen) -> None:
    """Terminate the process and everything it started. Best effort; never raises."""
    try:
        if sys.platform == "win32":
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=10, creationflags=flags)
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except Exception as exc:       # noqa: BLE001 - fall back to killing just the parent
        log.debug("Process-tree kill failed for pid %s (%s); falling back to killing the parent only", proc.pid, exc)
    try:
        proc.kill()
    except Exception as exc:       # noqa: BLE001 - already exited is normal here
        log.debug("proc.kill() for pid %s: %s", proc.pid, exc)


class _Capture(threading.Thread):
    """Drains a pipe, keeping at most ``limit`` bytes; the rest is read and discarded so the child never blocks."""

    def __init__(self, stream, limit: int) -> None:
        super().__init__(daemon=True)
        self._stream, self._limit = stream, limit
        self.buf = bytearray()
        self.truncated = False

    def run(self) -> None:
        try:
            while chunk := self._stream.read(_READ_CHUNK):
                room = self._limit - len(self.buf)
                if room > 0:
                    self.buf += chunk[:room]
                if len(chunk) > max(room, 0):
                    self.truncated = True
        except (OSError, ValueError):
            pass


def run_command(args: list[str], timeout: float = DEFAULT_TIMEOUT, binary: bool = False,
                max_output: int = MAX_OUTPUT_BYTES, cancel: threading.Event | None = None,
                expected_codes: Iterable[int] = (0,), cwd: str | Path | None = None,
                env: Mapping[str, str] | None = None) -> CommandResult:
    """Run a command without a shell. Never raises for normal failures; inspect the result."""
    codes = tuple(expected_codes)
    try:
        cmd = validate_args(args)
    except ValueError as exc:
        return CommandResult(tuple(str(a) for a in args) if isinstance(args, (list, tuple)) else (), None, "", "",
                             error=f"ValueError: {exc}", expected_codes=codes)
    log.debug("run: %s", " ".join(redact_args(cmd)))
    kwargs: dict = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    else:
        kwargs["start_new_session"] = True            # lets us kill the whole group on timeout/cancel
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                                shell=False, cwd=cwd, env=dict(env) if env is not None else None, **kwargs)
    except (FileNotFoundError, PermissionError, OSError, ValueError) as exc:
        return CommandResult(tuple(cmd), None, "", "", error=f"{type(exc).__name__}: {exc}", expected_codes=codes)

    out_cap, err_cap = _Capture(proc.stdout, max_output), _Capture(proc.stderr, max_output)
    out_cap.start()
    err_cap.start()
    deadline = time.monotonic() + timeout if timeout else None
    timed_out = cancelled = False
    try:
        while True:
            try:
                proc.wait(timeout=_POLL)
                break
            except subprocess.TimeoutExpired:
                pass
            if cancel is not None and cancel.is_set():
                cancelled = True
            elif deadline is not None and time.monotonic() >= deadline:
                timed_out = True
            if cancelled or timed_out:
                kill_process_tree(proc)
                proc.wait()
                break
    except BaseException:                               # e.g. KeyboardInterrupt: never leave the child behind
        kill_process_tree(proc)
        raise
    finally:
        for cap in (out_cap, err_cap):
            cap.join(timeout=2.0)
        for stream in (proc.stdout, proc.stderr):
            try:
                stream.close()
            except OSError:
                pass
    out, err = bytes(out_cap.buf), bytes(err_cap.buf)
    gone = timed_out or cancelled
    return CommandResult(
        tuple(cmd), None if gone else proc.returncode,
        out.decode("utf-8", "replace"), err.decode("utf-8", "replace"),
        timed_out=timed_out, truncated=out_cap.truncated or err_cap.truncated,
        stdout_bytes=out if binary else b"", cancelled=cancelled, expected_codes=codes,
    )
