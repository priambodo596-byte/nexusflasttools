"""Settings model, application paths and persistence (JSON, atomic writes)."""
from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

from config.constants import (
    APP_ID,
    PORTABLE_FLAG_FILENAME,
    SETTINGS_SCHEMA_VERSION,
    OperationMode,
    ThemeName,
)

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class AppPaths:
    """Resolved on-disk locations used by the application."""

    config_dir: Path
    data_dir: Path
    logs_dir: Path
    sessions_dir: Path
    firmware_dir: Path
    reports_dir: Path
    portable: bool

    @property
    def settings_file(self) -> Path:
        return self.config_dir / "settings.json"

    def ensure(self) -> None:
        for p in (self.config_dir, self.data_dir, self.logs_dir,
                  self.sessions_dir, self.firmware_dir, self.reports_dir):
            p.mkdir(parents=True, exist_ok=True)


def resolve_paths(project_root: Path, force_portable: bool | None = None) -> AppPaths:
    """Return app paths. Portable mode (flag file next to the app) keeps everything local."""
    portable = (project_root / PORTABLE_FLAG_FILENAME).exists() if force_portable is None else force_portable
    if portable:
        base = project_root / "data"
        config_dir = base / "config"
        data_dir = base
    else:
        from platformdirs import user_config_dir, user_data_dir

        config_dir = Path(user_config_dir(APP_ID, appauthor=False))
        data_dir = Path(user_data_dir(APP_ID, appauthor=False))
    return AppPaths(
        config_dir=config_dir,
        data_dir=data_dir,
        logs_dir=data_dir / "logs",
        sessions_dir=data_dir / "sessions",
        firmware_dir=data_dir / "firmware",
        reports_dir=data_dir / "reports",
        portable=portable,
    )


@dataclass
class AppSettings:
    """User-editable settings. Safe defaults: dark theme, simulation mode."""

    schema_version: int = SETTINGS_SCHEMA_VERSION
    theme: str = ThemeName.DARK.value
    operation_mode: str = OperationMode.SIMULATION.value
    sidebar_collapsed: bool = False
    log_console_visible: bool = True
    check_updates_on_startup: bool = True
    log_level: str = "INFO"
    device_poll_interval_ms: int = 2000
    adb_path: str = ""
    fastboot_path: str = ""
    output_dir: str = ""
    enabled_plugins: list[str] = field(default_factory=list)
    plugin_grants: dict[str, list[str]] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list, repr=False)  # not persisted

    def validate(self) -> list[str]:
        """Coerce invalid values back to defaults; return human-readable problems."""
        problems: list[str] = []
        defaults = AppSettings()

        # Type checks come first: a valid JSON file can still hold a list/number where text is expected.
        if not isinstance(self.theme, str) or self.theme not in {t.value for t in ThemeName}:
            problems.append(f"theme={self.theme!r} invalid, using {defaults.theme!r}")
            self.theme = defaults.theme
        if not isinstance(self.operation_mode, str) or self.operation_mode not in {m.value for m in OperationMode}:
            problems.append(f"operation_mode={self.operation_mode!r} invalid, using simulation")
            self.operation_mode = defaults.operation_mode
        if not isinstance(self.log_level, str) \
                or self.log_level.upper() not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            problems.append(f"log_level={self.log_level!r} invalid, using INFO")
            self.log_level = defaults.log_level
        else:
            self.log_level = self.log_level.upper()
        if not isinstance(self.device_poll_interval_ms, int) or isinstance(self.device_poll_interval_ms, bool) \
                or not 250 <= self.device_poll_interval_ms <= 60_000:
            problems.append("device_poll_interval_ms must be an integer 250-60000, using 2000")
            self.device_poll_interval_ms = defaults.device_poll_interval_ms
        for name in ("sidebar_collapsed", "log_console_visible", "check_updates_on_startup"):
            if not isinstance(getattr(self, name), bool):
                problems.append(f"{name} must be a boolean, using default")
                setattr(self, name, getattr(defaults, name))
        for name in ("adb_path", "fastboot_path", "output_dir"):
            if not isinstance(getattr(self, name), str):
                problems.append(f"{name} must be a string, using default")
                setattr(self, name, "")
        if not (isinstance(self.enabled_plugins, list) and all(isinstance(x, str) for x in self.enabled_plugins)):
            problems.append("enabled_plugins must be a list of strings, using empty list")
            self.enabled_plugins = []
        grants = self.plugin_grants
        if not (isinstance(grants, dict) and all(isinstance(k, str) and isinstance(v, list)
                                                 and all(isinstance(c, str) for c in v) for k, v in grants.items())):
            problems.append("plugin_grants is malformed, using empty grants")
            self.plugin_grants = {}
        return problems

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("warnings", None)
        return d


class SettingsManager:
    """Loads and saves AppSettings. Never raises on a corrupt file; reports warnings instead."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.settings = AppSettings()

    def load(self) -> AppSettings:
        known = {f.name for f in fields(AppSettings)} - {"warnings"}
        warnings: list[str] = []
        data: dict[str, Any] = {}
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    raise ValueError("top-level JSON value is not an object")
                data = {k: v for k, v in raw.items() if k in known}
                ignored = sorted(set(raw) - known)
                if ignored:
                    warnings.append(f"ignored unknown keys: {', '.join(ignored)}")
            except (OSError, ValueError) as exc:
                log.error("Could not read settings %s: %s", self.path, exc)
                warnings.append(f"settings file unreadable ({exc}); defaults used")
                self._backup_corrupt()
        settings = AppSettings(**data)
        warnings.extend(settings.validate())
        settings.warnings = warnings
        self.settings = settings
        return settings

    def save(self) -> None:
        """Atomic write: temp file in same directory, then replace."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".settings-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self.settings.to_dict(), fh, indent=2)
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def _backup_corrupt(self) -> None:
        try:
            self.path.replace(self.path.with_suffix(".json.corrupt"))
        except OSError as exc:  # keep going; do not hide it
            log.warning("Could not back up corrupt settings: %s", exc)
