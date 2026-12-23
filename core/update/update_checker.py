"""Update checker (no Qt). Reads the signed release manifest from the Nexus server.

Design rules:
- The manifest comes from our own server (``GET /v1/app/latest``) and is only
  trusted after its Ed25519 signature verifies against the public key pinned
  in the app (the same key that signs offline licence tokens). Unsigned or
  tampered manifests are an ERROR result, never an update prompt.
- Only fields inside the signed payload are used; unsigned duplicate fields
  in the response are ignored.
- HTTPS only (HTTP only for a localhost development server), and the
  installer URL inside the signed payload must still point at this project's
  GitHub repository.
- Never raises: every failure becomes an ``UpdateResult`` with a status, so a
  missing network never breaks the app.
- Automatic download and launch (see update_installer.py) is a *separate*,
  opt-in step that only ever runs when the signed manifest also publishes a
  "sha256" for that exact file; without it the UI falls back to "open the
  link" and nothing is downloaded or executed automatically.
"""
from __future__ import annotations

import base64
import binascii
import json
import logging
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from enum import Enum
from urllib.parse import urlparse

from config.constants import (
    APP_ID,
    APP_NAME,
    APP_VERSION,
    COMPANY_FULL_NAME,
    COMPANY_NAME,
    LICENSE_API_BASE_URL,
    LICENSE_PUBLIC_KEY_B64,
    RELEASES_PAGE_URL,
    UPDATE_MANIFEST_URL,
    UPDATE_REPO_PATH_PREFIX,
)

log = logging.getLogger(__name__)

MAX_MANIFEST_BYTES = 64 * 1024
DEFAULT_TIMEOUT_S = 6.0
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
    publisher: str = ""       # from the signed payload, e.g. "PT PALOS"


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


def _b64url_decode(text: object) -> bytes:
    if not isinstance(text, str) or not text or len(text) > MAX_MANIFEST_BYTES:
        raise ValueError("missing signed manifest field")
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def verify_signed_manifest(data: dict, public_key_b64: str) -> dict:
    """Verify the Ed25519 signature and return the signed payload as a dict.

    Raises ValueError for anything unsigned, tampered, or not issued for
    this product/publisher.
    """
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    if data.get("signature_algorithm") != "ed25519":
        raise ValueError("manifest is not signed (ed25519)")
    try:
        payload_raw = _b64url_decode(data.get("signed_payload_b64url"))
        signature = _b64url_decode(data.get("signature_b64url"))
        public_key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key_b64, validate=True))
        public_key.verify(signature, payload_raw)
        payload = json.loads(payload_raw.decode("utf-8"))
    except (ValueError, binascii.Error, InvalidSignature, UnicodeDecodeError) as exc:
        raise ValueError(f"manifest signature verification failed: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError("signed manifest payload is not a JSON object")
    if payload.get("schema") != 1:
        raise ValueError("unsupported signed manifest schema")
    if payload.get("product") != APP_NAME:
        raise ValueError("signed manifest is for a different product")
    if payload.get("publisher") != COMPANY_NAME or payload.get("publisher_full_name") != COMPANY_FULL_NAME:
        raise ValueError("signed manifest publisher is not PT PALOS")
    return payload


def parse_manifest(raw: bytes, current: str = APP_VERSION,
                   public_key_b64: str = LICENSE_PUBLIC_KEY_B64) -> UpdateResult:
    """Turn manifest bytes into a result. A malformed or unsigned manifest is
    an ERROR result, never an exception and never an update prompt."""
    try:
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("manifest must be a JSON object")
        payload = verify_signed_manifest(data, public_key_b64)
        latest = str(payload.get("version", "")).strip()
        parse_version(latest)
    except (ValueError, UnicodeDecodeError) as exc:
        return UpdateResult(UpdateStatus.ERROR, current, error=f"invalid manifest: {exc}")
    url = payload.get("download_url") or payload.get("url")
    if not is_trusted_url(url, _DOWNLOAD_HOSTS, UPDATE_REPO_PATH_PREFIX):
        url = RELEASES_PAGE_URL                      # ignore a manifest link that points anywhere else
    notes = payload.get("release_notes", payload.get("notes", ""))
    notes = notes.strip()[:500] if isinstance(notes, str) else ""
    sha = payload.get("sha256", "")
    sha = sha.strip().lower() if isinstance(sha, str) and _SHA256_RE.match(sha.strip()) else ""
    status = UpdateStatus.AVAILABLE if is_newer(latest, current) else UpdateStatus.UP_TO_DATE
    return UpdateResult(status, current, latest, url, notes, sha256=sha,
                        publisher=str(payload.get("publisher", "")))


def _is_allowed_manifest_url(url: object) -> bool:
    """Only the configured Nexus server's /v1/app/latest endpoint is allowed."""
    if not isinstance(url, str) or len(url) > 2048:
        return False
    try:
        target = urlparse(url)
        base = urlparse(LICENSE_API_BASE_URL)
        target_port, base_port = target.port, base.port
    except ValueError:
        return False
    local = target.hostname in ("localhost", "127.0.0.1", "::1")
    scheme_ok = target.scheme == "https" or (target.scheme == "http" and local)
    return (
        scheme_ok
        and target.hostname == base.hostname
        and target_port == base_port
        and not target.username
        and not target.password
        and target.path == "/v1/app/latest"
    )


def check_for_update(current: str = APP_VERSION, manifest_url: str = UPDATE_MANIFEST_URL,
                     timeout: float = DEFAULT_TIMEOUT_S) -> UpdateResult:
    """Fetch the signed manifest and compare. Blocking: call it from a worker
    thread, never from the GUI thread. Any failure is an ERROR result."""
    if not _is_allowed_manifest_url(manifest_url):
        return UpdateResult(UpdateStatus.ERROR, current,
                            error="manifest URL is not the Nexus server update endpoint")
    req = urllib.request.Request(manifest_url, headers={"User-Agent": f"{APP_ID}/{current}", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:      # noqa: S310 (scheme + host checked above)
            if urlparse(resp.geturl()).hostname != urlparse(manifest_url).hostname:
                return UpdateResult(UpdateStatus.ERROR, current, error="unexpected redirect")
            raw = resp.read(MAX_MANIFEST_BYTES + 1)
    except urllib.error.HTTPError as exc:
        return UpdateResult(UpdateStatus.ERROR, current, error=f"server answered HTTP {exc.code}")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return UpdateResult(UpdateStatus.ERROR, current, error=f"network unavailable: {exc}")
    if len(raw) > MAX_MANIFEST_BYTES:
        return UpdateResult(UpdateStatus.ERROR, current, error="manifest is too large")
    return parse_manifest(raw, current)
