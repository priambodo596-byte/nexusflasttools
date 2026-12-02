"""Download a release asset, verify its SHA256, then launch it. No Qt here; see workers/update_download_worker.py
for the threaded wrapper used by the UI.

This is strictly opt-in and only ever called when the manifest published a "sha256" for the asset (see
update_checker.UpdateResult.sha256) -- callers must check that themselves before calling download_installer;
this module does not fall back to running something unverified.
"""
from __future__ import annotations

import hashlib
import logging
import os
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from config.constants import APP_ID, APP_VERSION, UPDATE_REPO_PATH_PREFIX
from core.update.update_checker import DOWNLOAD_HOSTS, DOWNLOAD_REDIRECT_HOSTS, is_trusted_url

log = logging.getLogger(__name__)

MAX_DOWNLOAD_BYTES = 300 * 1024 * 1024     # generous ceiling for a Windows installer; still bounded
DEFAULT_TIMEOUT_S = 20.0
CHUNK_SIZE = 256 * 1024


class DownloadError(Exception):
    """Anything that stops a safe, verified download: bad URL, network failure, size or hash mismatch."""


def download_installer(url: str, sha256: str, dest_dir: Path | None = None,
                       timeout: float = DEFAULT_TIMEOUT_S) -> Path:
    """Download `url` to a temp file, verify it against `sha256` (required, 64 lowercase hex chars), and return
    its path. Raises DownloadError on any failure; the temp file is removed before raising so nothing unverified
    is left on disk. Blocking: call from a worker thread, never from the GUI thread."""
    if not sha256 or len(sha256) != 64:
        raise DownloadError("no published checksum for this release; refusing to download automatically")
    if not is_trusted_url(url, DOWNLOAD_HOSTS, UPDATE_REPO_PATH_PREFIX):
        raise DownloadError("download URL is not an allowed GitHub address")

    dest_dir = dest_dir or Path(tempfile.gettempdir())
    name = Path(urlparse(url).path).name or f"{APP_ID}_update.exe"
    dest = dest_dir / f"{APP_ID}_update_{sha256[:12]}_{name}"

    req = urllib.request.Request(url, headers={"User-Agent": f"{APP_ID}/{APP_VERSION}"})
    digest = hashlib.sha256()
    written = 0
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:          # noqa: S310 (host checked above)
            final_host = urlparse(resp.geturl()).hostname
            if final_host not in (DOWNLOAD_HOSTS | DOWNLOAD_REDIRECT_HOSTS):
                raise DownloadError(f"unexpected redirect to {final_host}")
            with dest.open("wb") as fh:
                while True:
                    chunk = resp.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > MAX_DOWNLOAD_BYTES:
                        raise DownloadError("download exceeded the size limit")
                    digest.update(chunk)
                    fh.write(chunk)
    except urllib.error.HTTPError as exc:
        _cleanup(dest)
        raise DownloadError(f"server answered HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        _cleanup(dest)
        raise DownloadError(f"network error: {exc}") from exc
    except DownloadError:
        _cleanup(dest)
        raise

    if digest.hexdigest().lower() != sha256.lower():
        _cleanup(dest)
        raise DownloadError("checksum does not match the published value; download discarded")
    log.info("Update download verified: %s (%d bytes)", dest.name, written)
    return dest


def _cleanup(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def launch_installer(path: Path) -> None:
    """Start the installer as a detached process. Does not wait for it and does not elevate it itself; the
    installer's own manifest (Inno Setup) handles any UAC prompt. Caller is responsible for closing this app
    afterwards so Windows can replace the running files."""
    if os.name == "nt":
        os.startfile(str(path))              # noqa: S606 (local file we just downloaded and hash-verified)
    else:
        subprocess.Popen([str(path)])         # pragma: no cover (Windows-only app)
