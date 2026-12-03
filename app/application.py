"""Qt application entry (imported only when the GUI is actually launched)."""
from __future__ import annotations

import logging
import sys
import traceback
from datetime import datetime
from pathlib import Path

from app.bootstrap import bootstrap
from utils.fs_security import restrict_dir, restrict_file
from utils.redaction import redact_text

log = logging.getLogger(__name__)


def _install_crash_log(logs_dir: Path) -> None:
    """Uncaught exceptions are written to crash.log (and the normal log) before the default handler runs."""
    default = sys.excepthook

    def hook(exc_type, exc, tb) -> None:
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        try:
            crash_path = logs_dir / "crash.log"
            with crash_path.open("a", encoding="utf-8") as fh:
                fh.write(f"--- {datetime.now().isoformat(timespec='seconds')} ---\n{text}\n")
            # Sanitasi crash.log: hapus rahasia dari isi yang ditulis ke berkas.
            raw = crash_path.read_text(encoding="utf-8")
            crash_path.write_text(redact_text(raw), encoding="utf-8")
        except OSError:
            pass
        log.critical("Unhandled exception:\n%s", text)
        default(exc_type, exc, tb)

    sys.excepthook = hook


def run(project_root: Path) -> int:
    boot = bootstrap(project_root)
    _install_crash_log(boot.paths.logs_dir)

    if not boot.runtime.ok:
        lines = [f"- {d.module}: pip install {d.requirement}" for d in boot.runtime.missing_required]
        if not boot.runtime.python_ok:
            lines.append(f"- Python 3.11+ required (found {boot.runtime.python_version})")
        message = "Nexus Flash Studio cannot start:\n" + "\n".join(lines) + "\nRun: pip install -r requirements.txt\n"
        # Write to stderr if available, otherwise use print (which may also fail if stdout is redirected)
        if sys.stderr is not None:
            sys.stderr.write(message)
        else:
            print(message, file=sys.__stderr__)
        boot.shutdown()
        return 2

    from PySide6.QtWidgets import QApplication

    from ui.main_window import MainWindow, _app_icon

    app = QApplication(sys.argv)
    app.setWindowIcon(_app_icon())

    # Gerbang lisensi: validasi ke server (atau token offline bertanda tangan) sebelum jendela utama dibuat.
    from ui.license_gate import ensure_licensed

    license_state = ensure_licensed(boot.paths)
    if license_state is None:
        boot.shutdown()
        return 0

    # Batasi akses ke berkas dan folder log hanya untuk pengguna saat ini (hanya jalur GUI;
    # pytest tidak melewati sini, sehingga tidak terkena icacls/chmod).
    restrict_file(boot.paths.logs_dir / "crash.log")
    restrict_dir(boot.paths.logs_dir)

    try:
        window = MainWindow(boot)
    except Exception:
        log.exception("Failed to build main window")
        boot.shutdown()
        return 1
    window.show()
    return app.exec()
