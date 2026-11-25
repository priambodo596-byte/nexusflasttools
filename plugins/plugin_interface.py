"""Plugin contract and permission model.

A plugin lives in plugins/<name>/ with a plugin.json:
{
  "name": "...", "version": "1.0.0", "entrypoint": "main.py", "dependencies": [],
  "supported_platforms": ["win32", "linux"], "capabilities": ["firmware.read", ...]
}
Capabilities are requested by the plugin and must be granted by the user; none are granted by default.
The 'hardware' capability is never auto-granted and cannot be granted while Simulation mode is active.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

KNOWN_CAPABILITIES = {
    "firmware.read": "Read firmware analysis results",
    "files.read": "Read files you select",
    "ui.page": "Add a page to the sidebar",
    "hardware": "Communicate with connected devices (high risk)",
}


@dataclass
class PluginContext:
    """What a plugin may use. Only granted capabilities are populated."""

    granted: frozenset[str]
    services: dict[str, Any] = field(default_factory=dict)

    def has(self, capability: str) -> bool:
        return capability in self.granted


class NexusPlugin(ABC):
    @abstractmethod
    def activate(self, ctx: PluginContext) -> None: ...

    def deactivate(self) -> None:  # optional
        return None
