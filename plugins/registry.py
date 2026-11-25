"""Plugin discovery and validation. Loading is explicit: only enabled plugins with granted capabilities run."""
from __future__ import annotations

import importlib.util
import json
import logging
import sys
from dataclasses import dataclass, field
from pathlib import Path

from plugins.plugin_interface import KNOWN_CAPABILITIES, NexusPlugin, PluginContext

log = logging.getLogger(__name__)
_REQUIRED = ("name", "version", "entrypoint", "supported_platforms", "capabilities", "dependencies")


@dataclass
class PluginManifest:
    name: str
    version: str
    entrypoint: str
    dependencies: list[str]
    supported_platforms: list[str]
    capabilities: list[str]
    folder: Path
    problems: list[str] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return not self.problems


def read_manifest(folder: Path) -> PluginManifest | None:
    f = folder / "plugin.json"
    if not f.is_file():
        return None
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(d, dict):
            raise ValueError("plugin.json must be a JSON object")
    except (OSError, ValueError) as exc:
        return PluginManifest(folder.name, "?", "", [], [], [], folder, [f"plugin.json unreadable: {exc}"])
    problems = [f"missing field '{k}'" for k in _REQUIRED if k not in d]
    for k in ("dependencies", "supported_platforms", "capabilities"):
        if k in d and not (isinstance(d[k], list) and all(isinstance(x, str) for x in d[k])):
            problems.append(f"'{k}' must be a list of strings")
    caps = d.get("capabilities", []) if isinstance(d.get("capabilities"), list) else []
    problems += [f"unknown capability '{c}'" for c in caps if c not in KNOWN_CAPABILITIES]
    entry = str(d.get("entrypoint", ""))
    if entry and (Path(entry).is_absolute() or ".." in Path(entry).parts):
        problems.append("entrypoint must be a relative path inside the plugin folder")
    return PluginManifest(str(d.get("name", folder.name)), str(d.get("version", "?")), entry,
                          d.get("dependencies", []) if isinstance(d.get("dependencies"), list) else [],
                          d.get("supported_platforms", []) if isinstance(d.get("supported_platforms"), list) else [],
                          list(caps), folder, problems)


def discover(root: Path) -> list[PluginManifest]:
    if not root.is_dir():
        return []
    out = []
    for sub in sorted(p for p in root.iterdir() if p.is_dir()):
        m = read_manifest(sub)
        if m is not None:
            out.append(m)
    return out


def load_plugin(m: PluginManifest, ctx: PluginContext) -> NexusPlugin:
    """Import the entrypoint and instantiate its `Plugin` class. Caller must have checked enable/grants."""
    if not m.valid:
        raise ValueError("; ".join(m.problems))
    if sys.platform not in m.supported_platforms:
        raise ValueError(f"plugin does not support platform {sys.platform}")
    path = (m.folder / m.entrypoint).resolve()
    if m.folder.resolve() not in path.parents or not path.is_file():
        raise ValueError("entrypoint not found inside plugin folder")
    spec = importlib.util.spec_from_file_location(f"nexus_plugin_{m.name}", path)
    if spec is None or spec.loader is None:
        raise ValueError("cannot import entrypoint")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cls = getattr(mod, "Plugin", None)
    if cls is None or not issubclass(cls, NexusPlugin):
        raise ValueError("entrypoint must define a class 'Plugin' deriving from NexusPlugin")
    inst = cls()
    inst.activate(ctx)
    return inst
