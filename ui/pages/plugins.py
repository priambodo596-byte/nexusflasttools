"""Plugin manager: discovery, enable, explicit capability grants, activation."""
from __future__ import annotations

from PySide6.QtWidgets import QWidget
from qfluentwidgets import CheckBox, PrimaryPushButton, PushButton

from plugins.plugin_interface import KNOWN_CAPABILITIES
from plugins.registry import PluginManifest
from ui.components.common import card, fill_table, make_table, muted, output_box, row
from ui.context import UiContext
from ui.navigation import NavItem
from ui.pages.base_page import BasePage


class PluginsPage(BasePage):
    def __init__(self, item: NavItem, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(item, ctx, parent)
        self.manifests: list[PluginManifest] = []
        c, lay = card("Installed plugins", self)
        self.table = make_table(self, ["Name", "Version", "Platforms", "Requests", "Enabled", "Valid"], stretch_col=3, min_height=180)
        self.table.itemSelectionChanged.connect(self._select)
        lay.addWidget(self.table)
        rescan = PushButton("Rescan plugins folder", self)
        rescan.clicked.connect(self.on_show)
        lay.addLayout(row(rescan))
        lay.addWidget(muted(f"Plugins live in {ctx.plugins.dir}. They get no access until you enable them and grant "
                            "each capability. 'hardware' can only be granted in Hardware Mode.", self))
        self.root.addWidget(c)

        c, lay = card("Permissions for the selected plugin", self)
        self.enable = CheckBox("Enabled", self)
        self.enable.clicked.connect(self._toggle_enable)
        lay.addWidget(self.enable)
        self.caps = {k: CheckBox(f"{k} - {v}", self) for k, v in KNOWN_CAPABILITIES.items()}
        for k, cb in self.caps.items():
            cb.clicked.connect(lambda checked, key=k: self._toggle_cap(key, checked))
            lay.addWidget(cb)
        self.activate_btn = PrimaryPushButton("Activate", self)
        self.activate_btn.clicked.connect(self._activate)
        lay.addLayout(row(self.activate_btn))
        self.out = output_box(self, 100)
        lay.addWidget(self.out)
        self.root.addWidget(c)
        self.root.addStretch(1)
        self.on_show()

    def on_show(self) -> None:
        self.manifests = self.ctx.plugins.discover()
        fill_table(self.table, [(m.name, m.version, ", ".join(m.supported_platforms), ", ".join(m.capabilities),
                                 "yes" if self.ctx.plugins.is_enabled(m.name) else "no", "yes" if m.valid else "NO") for m in self.manifests])
        if not self.manifests:
            self.out.setPlainText("No plugins found. Place a folder with a plugin.json in the plugins directory.")

    def _current(self) -> PluginManifest | None:
        rows = self.table.selectionModel().selectedRows()
        return self.manifests[rows[0].row()] if rows else None

    def _select(self) -> None:
        m = self._current()
        if not m:
            return
        self.enable.setChecked(self.ctx.plugins.is_enabled(m.name))
        granted = self.ctx.plugins.granted(m.name)
        for k, cb in self.caps.items():
            cb.setChecked(k in granted)
            cb.setEnabled(k in m.capabilities)
        self.out.setPlainText("\n".join(m.problems) or f"{m.name} {m.version}: manifest is valid.")

    def _toggle_enable(self, on: bool) -> None:
        if m := self._current():
            self.ctx.plugins.set_enabled(m.name, on)
            self.on_show()

    def _toggle_cap(self, key: str, on: bool) -> None:
        if m := self._current():
            try:
                self.ctx.plugins.grant(m.name, key, on)
            except ValueError as exc:
                self.caps[key].setChecked(False)
                self.ctx.toast("warning", "Cannot grant", str(exc))

    def _activate(self) -> None:
        m = self._current()
        if not m:
            return
        try:
            self.ctx.plugins.activate(m)
            self.out.setPlainText(f"{m.name} activated.")
            self.ctx.toast("success", "Plugin activated", m.name)
        except Exception as exc:          # plugin code is untrusted: show whatever it raised
            self.out.setPlainText(f"Activation failed: {exc}")
            self.ctx.toast("error", "Plugin activation failed", str(exc))
