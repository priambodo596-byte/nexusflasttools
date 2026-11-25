from __future__ import annotations

from ui.navigation import NAV_ITEMS, search
from ui.theme.design_tokens import DARK, LIGHT, palette_for
from ui.theme.stylesheet import build_stylesheet


def test_search_navigation():
    assert search("mtk").key == "mtk_flasher"
    assert search("firmware").key == "firmware_analyzer"
    assert search("zzzz") is None and search("  ") is None
    assert search("bundle").key == "bundle_creator"


def test_every_nav_item_has_unique_key_and_title():
    assert len({i.key for i in NAV_ITEMS}) == len(NAV_ITEMS) == len({i.title for i in NAV_ITEMS})


def test_theme_tokens_and_stylesheet():
    assert DARK.bg_primary == "#111318" and DARK.accent == "#4285F4" and palette_for("light") is LIGHT
    css = build_stylesheet(DARK)
    assert "#111318" in css and "NexusConsole" in css
