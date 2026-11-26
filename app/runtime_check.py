"""Runtime environment validation (Python version and dependencies)."""
from __future__ import annotations

import importlib.util
import sys
from dataclasses import dataclass

from config.constants import DEPENDENCIES, MIN_PYTHON, TESTED_PYTHON_MAX


@dataclass(frozen=True)
class DependencyStatus:
    module: str
    requirement: str
    required: bool
    installed: bool


@dataclass(frozen=True)
class RuntimeReport:
    python_ok: bool
    python_version: str
    dependencies: tuple[DependencyStatus, ...]
    python_untested: bool = False      # newer than TESTED_PYTHON_MAX: allowed to run, but dependency support unverified

    @property
    def missing_required(self) -> list[DependencyStatus]:
        return [d for d in self.dependencies if d.required and not d.installed]

    @property
    def missing_optional(self) -> list[DependencyStatus]:
        return [d for d in self.dependencies if not d.required and not d.installed]

    @property
    def ok(self) -> bool:
        return self.python_ok and not self.missing_required


def check_runtime() -> RuntimeReport:
    deps = tuple(
        DependencyStatus(mod, req, required, importlib.util.find_spec(mod) is not None)
        for mod, (req, required) in DEPENDENCIES.items()
    )
    v = sys.version_info
    return RuntimeReport(
        python_ok=(v.major, v.minor) >= MIN_PYTHON,
        python_version=f"{v.major}.{v.minor}.{v.micro}",
        dependencies=deps,
        python_untested=(v.major, v.minor) > TESTED_PYTHON_MAX,
    )
