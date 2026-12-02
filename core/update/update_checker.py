"""Update checker (no Qt). Reads a small JSON manifest hosted on GitHub and compares versions.

Design rules:
- HTTPS only, and only hosts/paths belonging to this project's GitHub repository are accepted.
- Never raises: every failure becomes an ``UpdateResult`` with a status, so a missing network never breaks the app.
- A manifest's "url" always links the browser to the release. Automatic download and launch (see
  update_installer.py) is a *separate*, opt-in step that only ever runs when the manifest also publishes a
  "sha256" for that exact file; without it the UI falls back to "open the link" and nothing is downloaded or
  executed automatically.
"""
from __future__ import annotations

import json
import logging
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from enum import Enum
from urllib.parse import urlparse

from config.constants import APP_ID, APP_VERSION, RELEASES_PAGE_URL, UPDATE_MANIFEST_URL, UPDATE_REPO_PATH_PREFIX

log = logging.getLogger(__name__)

MAX_MANIFEST_BYTES = 64 * 1024
DEFAULT_TIMEOUT_S = 6.0
_MANIFEST_HOSTS = frozenset({"raw.githubusercontent.com"})
_DOWNLOAD_HOSTS = frozenset({"github.com"})
# GitHub serves the actual release asset bytes from this CDN after a redirect, via a one-time signed URL whose
# path/query never match the repository's own path prefix -- so that prefix check is skipped for this host only
# (see update_installer.download_installer). It is still https-only and nothing else is ever accepted.
DOWNLOAD_REDIRECT_HOSTS = frozenset({"objects.githubusercontent.com"})
DOWNLOAD_HOSTS = _DOWNLOAD_HOSTS                   # public alias: update_installer.py validates against this
_VERSION_RE = re.compile(r"^v?(\d{1,6})(?:\.(\d{1,6})){0,3}$")
_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


class UpdateStatus(str, Enum):
    UP_TO_DATE = "up_to_date"
    AVAILABLE = "available"
    ERROR = "error"


@dataclass(frozen=True)
class UpdateResult:
    status: UpdateStatus
    current: str
    latest: str = ""
    url: str = RELEASES_PAGE_URL
    notes: str = ""
    error: str = ""
    sha256: str = ""          # lowercase hex, 64 chars; empty means the manifest did not publish one


def parse_version(text: object) -> tuple[int, ...]:
    """'v1.2.3' -> (1, 2, 3). Raises ValueError for anything that is not a plain dotted number."""
    if not isinstance(text, str) or not _VERSION_RE.match(text.strip()):
        raise ValueError(f"invalid version {text!r}")
    parts = tuple(int(p) for p in text.strip().lstrip("v").split("."))
    return parts + (0,) * (4 - len(parts))


def is_newer(latest: str, current: str) -> bool:
    return parse_version(latest) > parse_version(current)


def is_trusted_url(url: object, hosts: frozenset[str], path_prefix: str | None = None) -> bool:
    """True only for https URLs on an allowed host (and, when given, inside this project's repository path)."""
    if not isinstance(url, str) or len(url) > 2048:
        return False
    try:
        u = urlparse(url)
        host, port = u.hostname, u.port          # .port raises ValueError for a malformed port
    except ValueError:
        return False
    if u.scheme != "https" or host not in hosts or u.username or u.password or port not in (None, 443):
        return False
    return path_prefix is None or u.path.lower().startswith(path_prefix.lower())


def parse_manifest(raw: bytes, current: str = APP_VERSION) -> UpdateResult:
    """Turn manifest bytes into a result. A malformed manifest is an ERROR result, never an exception."""
    try:
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("manifest must be a JSON object")
        latest = str(data.get("version", "")).strip()
        parse_version(latest)
    except (ValueError, UnicodeDecodeError) as exc:
        return UpdateResult(UpdateStatus.ERROR, current, error=f"invalid manifest: {exc}")
    url = data.get("url")
    if not is_trusted_url(url, _DOWNLOAD_HOSTS, UPDATE_REPO_PATH_PREFIX):
        url = RELEASES_PAGE_URL                      # ignore a manifest link that points anywhere else
    notes = data.get("notes", "")
    notes = notes.strip()[:500] if isinstance(notes, str) else ""
    sha = data.get("sha256", "")
    sha = sha.strip().lower() if isinstance(sha, str) and _SHA256_RE.match(sha.strip()) else ""
    status = UpdateStatus.AVAILABLE if is_newer(latest, current) else UpdateStatus.UP_TO_DATE
    return UpdateResult(status, current, latest, url, notes, sha256=sha)


def check_for_update(current: str = APP_VERSION, manifest_url: str = UPDATE_MANIFEST_URL,
                     timeout: float = DEFAULT_TIMEOUT_S) -> UpdateResult:
    """Fetch the manifest and compare. Blocking: call it from a worker thread, never from the GUI thread."""
    if not is_trusted_url(manifest_url, _MANIFEST_HOSTS, UPDATE_REPO_PATH_PREFIX):
        return UpdateResult(UpdateStatus.ERROR, current, error="manifest URL is not an allowed GitHub address")
    req = urllib.request.Request(manifest_url, headers={"User-Agent": f"{APP_ID}/{current}", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:      # noqa: S310 (https + host checked above)
            if urlparse(resp.geturl()).hostname not in _MANIFEST_HOSTS:
                return UpdateResult(UpdateStatus.ERROR, current, error="unexpected redirect")
            raw = resp.read(MAX_MANIFEST_BYTES + 1)
    except urllib.error.HTTPError as exc:
        return UpdateResult(UpdateStatus.ERROR, current, error=f"server answered HTTP {exc.code}")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return UpdateResult(UpdateStatus.ERROR, current, error=f"network unavailable: {exc}")
    if len(raw) > MAX_MANIFEST_BYTES:
        return UpdateResult(UpdateStatus.ERROR, current, error="manifest is too large")
    return parse_manifest(raw, current)
