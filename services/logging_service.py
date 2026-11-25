"""Logging setup: rotating file handler, operation IDs, and a callback sink for the UI console."""
from __future__ import annotations

import contextvars
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Callable

from config.constants import LOG_BACKUP_COUNT, LOG_FILE_NAME, LOG_MAX_BYTES
from utils.redaction import RedactingFormatter

_operation_id: contextvars.ContextVar[str] = contextvars.ContextVar("operation_id", default="-")

LOG_FORMAT = "[%(asctime)s] [%(levelname)s] [%(module_tag)s] [%(operation_id)s] %(message)s"
DATE_FORMAT = "%H:%M:%S"


def set_operation_id(op_id: str) -> contextvars.Token[str]:
    """Bind an operation id to the current context; returns a token for reset."""
    return _operation_id.set(op_id)


def reset_operation_id(token: contextvars.Token[str]) -> None:
    _operation_id.reset(token)


class _ContextFilter(logging.Filter):
    """Adds operation_id and a short upper-case module tag to every record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.operation_id = _operation_id.get()
        record.module_tag = getattr(record, "tag", None) or record.name.split(".")[-1].upper()
        return True


class CallbackHandler(logging.Handler):
    """Forwards formatted records to a callable (thread-safe wrapper is the caller's job)."""

    def __init__(self, callback: Callable[[int, str], None]) -> None:
        super().__init__()
        self._callback = callback

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._callback(record.levelno, self.format(record))
        except Exception:  # never let a UI sink break logging
            self.handleError(record)


def setup_logging(logs_dir: Path, level: str = "INFO") -> Path:
    """Configure the root logger. Idempotent: replaces previously installed Nexus handlers."""
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = logs_dir / LOG_FILE_NAME

    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    for h in list(root.handlers):
        if getattr(h, "_nexus", False):
            root.removeHandler(h)
            h.close()

    formatter = RedactingFormatter(LOG_FORMAT, DATE_FORMAT)
    ctx = _ContextFilter()

    file_handler = RotatingFileHandler(
        log_path, maxBytes=LOG_MAX_BYTES, backupCount=LOG_BACKUP_COUNT, encoding="utf-8"
    )
    stream_handler = logging.StreamHandler()
    for h in (file_handler, stream_handler):
        h.setFormatter(formatter)
        h.addFilter(ctx)
        h._nexus = True  # type: ignore[attr-defined]
        root.addHandler(h)
    return log_path


def add_sink(callback: Callable[[int, str], None]) -> CallbackHandler:
    """Attach a UI sink to the root logger and return it so it can be removed later."""
    handler = CallbackHandler(callback)
    handler.setFormatter(RedactingFormatter(LOG_FORMAT, DATE_FORMAT))
    handler.addFilter(_ContextFilter())
    # not flagged `_nexus`: setup_logging() must not remove UI sinks when settings change
    logging.getLogger().addHandler(handler)
    return handler


def remove_sink(handler: CallbackHandler) -> None:
    logging.getLogger().removeHandler(handler)
    handler.close()
