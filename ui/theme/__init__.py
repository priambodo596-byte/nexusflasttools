"""Theme helpers. `themed_stylesheet()` returns QSS matching the active QFluentWidgets theme."""
from __future__ import annotations


def themed_stylesheet() -> str:
    from qfluentwidgets import isDarkTheme

    from ui.theme import dark_theme, light_theme

    return (dark_theme if isDarkTheme() else light_theme).stylesheet()
