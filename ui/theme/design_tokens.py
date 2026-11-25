"""Design tokens from the product spec (Qt-free)."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Palette:
    bg_primary: str
    bg_secondary: str
    bg_tertiary: str
    sidebar: str
    border: str
    accent: str
    success: str
    warning: str
    danger: str
    text_primary: str
    text_secondary: str


DARK = Palette("#111318", "#191D25", "#222936", "#151922", "#303846",
               "#4285F4", "#00C896", "#F5B942", "#F05D6C", "#F2F4F8", "#929BAA")

# Light palette is a derived design choice (spec only fixes dark values).
LIGHT = Palette("#F5F7FA", "#FFFFFF", "#EAEEF4", "#EEF1F6", "#D5DBE5",
                "#4285F4", "#00A67E", "#C98A12", "#D8404F", "#1B2230", "#5B6678")

SPACING = {"xs": 4, "sm": 8, "md": 16, "lg": 24, "xl": 32}
RADIUS = 8


def palette_for(theme: str) -> Palette:
    return LIGHT if theme == "light" else DARK
