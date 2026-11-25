"""Nexus Flash Studio entry point. Keep this file thin."""
from __future__ import annotations

import sys
from pathlib import Path

if __name__ == "__main__":
    from app.application import run

    sys.exit(run(Path(__file__).resolve().parent))
