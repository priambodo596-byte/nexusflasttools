"""Plugin manager: discovery, enable/grant state (persisted in settings), explicit activation."""
from __future__ import annotations

import logging
from pathlib import Path

from config.constants import OperationMode
from config.settings import SettingsManager
from plugins.plugin_interface import KNOWN_CAPABILITIES, NexusPlugin, PluginContext
from plugins.registry import PluginManifest, discover, load_plugin

log = logging.getLogger(__name__)


class PluginService:
    def __init__(self, plugins_dir: Path, settings: SettingsManager) -> None:
        self.dir = plugins_dir
        self._settings = settings
        self.active: dict[str, NexusPlugin] = {}

    def discover(self) -> list[PluginManifest]:
        return discover(self.dir)

    def is_enabled(self, name: str) -> bool:
        return name in self._settings.settings.enabled_plugins

    def granted(self, name: str) -> set[str]:
        return set(self._settings.settings.plugin_grants.get(name, []))

    def set_enabled(self, name: str, enabled: bool) -> None:
        s = self._settings.settings
        s.enabled_plugins = [n for n in s.enabled_plugins if n != name] + ([name] if enabled else [])
        if not enabled:
            self.deactivate(name)
        self._settings.save()

    def grant(self, name: str, capability: str, allowed: bool) -> None:
        if capability not in KNOWN_CAPABILITIES:
            raise ValueError(f"unknown capability {capability}")
        if allowed and capability == "hardware" and \
                OperationMode(self._settings.settings.operation_mode) is not OperationMode.HARDWARE:
            raise ValueError("The 'hardware' capability can only be granted while Hardware Mode is active.")
        s = self._settings.settings
        caps = set(s.plugin_grants.get(name, []))
        (caps.add if allowed else caps.discard)(capability)
        s.plugin_grants[name] = sorted(caps)
        self._settings.save()

    def activate(self, m: PluginManifest) -> None:
        if not self.is_enabled(m.name):
            raise ValueError("Plugin is not enabled.")
        missing = set(m.capabilities) - self.granted(m.name)
        if missing:
            raise ValueError(f"Capabilities not granted: {', '.join(sorted(missing))}")
        self.deactivate(m.name)
        self.active[m.name] = load_plugin(m, PluginContext(frozenset(self.granted(m.name))))
        log.info("Plugin activated: %s %s", m.name, m.version, extra={"tag": "PLUGIN"})

    def shutdown(self) -> None:
        """Deactivate every active plugin (called once when the application closes)."""
        for name in list(self.active):
            self.deactivate(name)

    def deactivate(self, name: str) -> None:
        p = self.active.pop(name, None)
        if p is not None:
            try:
                p.deactivate()
            except Exception:
                log.exception("Plugin %s failed to deactivate", name)
