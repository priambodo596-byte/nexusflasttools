"""Nexus Flash Studio entry point. Keep this file thin.

Startup update checks happen inside the running app (see core/update/ and ui/main_window.py's topbar
button), not here. This file only gets the process to a point where that GUI can run.
"""
from __future__ import annotations

import logging
import sys
import traceback
from pathlib import Path


def _early_crash_handler(log_dir: Path) -> None:
    """Catches anything that goes wrong before app/application.py installs its own, fuller crash handler
    (e.g. a broken import). Writes to a file first -- that always works -- then tries a dialog box."""
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "startup_crash.log"

    def hook(exc_type, exc, tb) -> None:
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        try:
            with log_file.open("a", encoding="utf-8") as fh:
                fh.write(text + "\n")
        except OSError:
            pass
        try:
            print(text, file=sys.stderr if sys.stderr is not None else sys.__stderr__)
        except Exception:
            pass
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox
            app = QApplication.instance() or QApplication(sys.argv)
            box = QMessageBox()
            box.setWindowTitle("Nexus Flash Studio could not start")
            box.setIcon(QMessageBox.Icon.Critical)
            box.setText(str(exc) or "An unexpected error occurred.")
            box.setInformativeText(f"Details were saved to:\n{log_file}")
            box.exec()
        except Exception:
            pass        # no Qt available either; the file log above is the fallback of last resort

    sys.excepthook = hook


if __name__ == "__main__":
    _early_crash_handler(Path.home() / ".nexus_flash_studio" / "logs")

    if sys.version_info < (3, 11):
        print(f"Python 3.11+ is required (found {sys.version_info.major}.{sys.version_info.minor}).",
              file=sys.stderr if sys.stderr is not None else sys.__stderr__)
        sys.exit(2)

    from app.application import run

    sys.exit(run(Path(__file__).resolve().parent))
