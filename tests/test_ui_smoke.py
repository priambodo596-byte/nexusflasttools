"""GUI smoke test: the main window and every page must be constructible.

Regression for a missing import (CheckBox) in the System Clone page that made the whole
window fail to build while the rest of the test suite stayed green. Runs headless
(offscreen) in a throwaway portable data directory, so it never touches real user data.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6")
pytest.importorskip("qfluentwidgets")


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


def test_main_window_builds_every_page(qapp, tmp_path: Path) -> None:
    from app.bootstrap import bootstrap
    from ui.main_window import PAGES, MainWindow

    boot = bootstrap(tmp_path, force_portable=True)
    window = None
    try:
        window = MainWindow(boot)  # raises if any page fails to construct
        assert PAGES, "no pages registered"
    finally:
        if window is not None:
            window.close()
            window.deleteLater()
        boot.shutdown()
