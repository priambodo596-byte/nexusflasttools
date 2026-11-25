"""QSS for Nexus-specific widgets only (selected by objectName so QFluentWidgets styling is untouched)."""
from __future__ import annotations

from ui.theme.design_tokens import RADIUS, Palette


def build_stylesheet(p: Palette) -> str:
    return f"""
QWidget#NexusPanel {{ background: {p.bg_secondary}; border-top: 1px solid {p.border}; }}
QWidget#NexusTopBar {{ background: {p.bg_secondary}; border-bottom: 1px solid {p.border}; }}
QLabel#NexusMuted {{ color: {p.text_secondary}; }}
QLabel#NexusOk {{ color: {p.success}; font-weight: 600; }}
QLabel#NexusWarn {{ color: {p.warning}; font-weight: 600; }}
QLabel#NexusDanger {{ color: {p.danger}; font-weight: 600; }}
QLabel#NexusAccent {{ color: {p.accent}; font-weight: 600; }}
QPlainTextEdit#NexusConsole {{
    background: {p.bg_primary}; color: {p.text_primary}; border: 1px solid {p.border};
    border-radius: {RADIUS - 2}px; font-family: Consolas, 'Cascadia Mono', monospace; font-size: 12px; }}
QFrame#NexusStageRow {{ background: {p.bg_tertiary}; border: 1px solid {p.border}; border-radius: {RADIUS - 2}px; }}
"""
