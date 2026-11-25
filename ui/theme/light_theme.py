from __future__ import annotations

from ui.theme.design_tokens import LIGHT
from ui.theme.stylesheet import build_stylesheet


def stylesheet() -> str:
    return build_stylesheet(LIGHT)
