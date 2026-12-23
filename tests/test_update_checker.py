"""Update checker: version parsing, signed-manifest verification and URL allow-listing (no network)."""
from __future__ import annotations

import base64
import json

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from core.update import update_checker as uc
from core.update.update_checker import UpdateStatus, is_newer, is_trusted_url, parse_version

OK_URL = "https://github.com/priambodo596-byte/nexusflasttools/releases/download/v1.1/Setup.exe"


_SIGNING_KEY = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
TEST_PUBLIC_KEY_B64 = base64.b64encode(_SIGNING_KEY.public_key().public_bytes_raw()).decode()


def _manifest(**kw) -> bytes:
    payload = {
        "schema": 1,
        "product": "Nexus Flash Studio",
        "publisher": "PT PALOS",
        "publisher_full_name": "PT PALOS - Palembang Security Operating System",
        "version": "1.1.0",
        "download_url": OK_URL,
        "release_notes": "fixes",
        "sha256": "",
        "published_at": "",
    }
    payload.update(kw)
    raw = json.dumps(payload, separators=(",", ":")).encode()
    data = {
        "signature_algorithm": "ed25519",
        "signed_payload_b64url": base64.urlsafe_b64encode(raw).decode().rstrip("="),
        "signature_b64url": base64.urlsafe_b64encode(_SIGNING_KEY.sign(raw)).decode().rstrip("="),
    }
    return json.dumps(data).encode()


def _parse(raw: bytes, current: str = "1.0.0"):
    return uc.parse_manifest(raw, current, public_key_b64=TEST_PUBLIC_KEY_B64)


def test_parse_version_accepts_plain_and_v_prefix():
    assert parse_version("1.2") == (1, 2, 0, 0)
    assert parse_version("v1.2.3") == (1, 2, 3, 0)


@pytest.mark.parametrize("bad", ["", "abc", "1.2.x", "1..2", "1.2.3.4.5", None, 12, "1.2-beta", "../1"])
def test_parse_version_rejects_junk(bad):
    with pytest.raises(ValueError):
        parse_version(bad)


def test_is_newer_compares_numerically_not_textually():
    assert is_newer("0.10.0", "0.9.0")
    assert not is_newer("0.1.0", "0.1.0")
    assert not is_newer("0.1.0", "0.2.0")


def test_manifest_available_and_up_to_date():
    assert _parse(_manifest(), "1.0.0").status is UpdateStatus.AVAILABLE
    assert _parse(_manifest(), "1.1.0").status is UpdateStatus.UP_TO_DATE
    assert _parse(_manifest(), "2.0.0").status is UpdateStatus.UP_TO_DATE


@pytest.mark.parametrize("raw", [b"", b"not json", b"[]", b'{"version": "x"}', b'{"url": "https://github.com"}',
                                 b"\xff\xfe"])
def test_malformed_manifest_is_an_error_result_not_an_exception(raw):
    assert _parse(raw).status is UpdateStatus.ERROR


@pytest.mark.parametrize("url", ["http://github.com/priambodo596-byte/nexusflasttools/releases",
                                 "https://evil.example/priambodo596-byte/nexusflasttools/x.exe",
                                 "https://github.com/someone-else/repo/releases",
                                 "https://user:pw@github.com/priambodo596-byte/nexusflasttools/x",
                                 "https://github.com:8443/priambodo596-byte/nexusflasttools/x",
                                 "file:///C:/Windows/System32/calc.exe", "javascript:alert(1)", 5])
def test_untrusted_manifest_url_falls_back_to_releases_page(url):
    r = _parse(_manifest(download_url=url))
    assert r.status is UpdateStatus.AVAILABLE
    assert r.url == uc.RELEASES_PAGE_URL


def test_trusted_manifest_url_is_kept():
    assert _parse(_manifest(), "1.0.0").url == OK_URL


def test_notes_are_truncated_and_non_text_ignored():
    assert len(_parse(_manifest(release_notes="x" * 5000)).notes) == 500
    assert _parse(_manifest(release_notes=["a"])).notes == ""


def test_check_refuses_manifest_url_outside_the_nexus_server():
    r = uc.check_for_update("1.0.0", "https://raw.githubusercontent.com/priambodo596-byte/nexusflasttools/main/version.json")
    assert r.status is UpdateStatus.ERROR
    assert not uc._is_allowed_manifest_url("https://evil.example/v1/app/latest")
    assert uc._is_allowed_manifest_url(uc.UPDATE_MANIFEST_URL)


def test_unsigned_manifest_is_rejected():
    raw = json.dumps({"version": "9.9.9", "download_url": OK_URL}).encode()
    assert _parse(raw).status is UpdateStatus.ERROR


def test_tampered_signed_manifest_is_rejected():
    data = json.loads(_manifest())
    payload = bytearray(base64.urlsafe_b64decode(data["signed_payload_b64url"] + "=="))
    payload[30] ^= 1
    data["signed_payload_b64url"] = base64.urlsafe_b64encode(bytes(payload)).decode().rstrip("=")
    assert _parse(json.dumps(data).encode()).status is UpdateStatus.ERROR


def test_signed_manifest_reports_pt_palos_publisher():
    r = _parse(_manifest())
    assert r.status is UpdateStatus.AVAILABLE
    assert r.publisher == "PT PALOS"


VALID_SHA = "a" * 64


def test_valid_sha256_is_kept():
    assert _parse(_manifest(sha256=VALID_SHA)).sha256 == VALID_SHA


def test_uppercase_sha256_is_normalized_to_lowercase():
    assert _parse(_manifest(sha256="A" * 64)).sha256 == "a" * 64


@pytest.mark.parametrize("bad", ["", "xyz", "a" * 63, "a" * 65, None, 123, "g" * 64])
def test_invalid_sha256_is_dropped_not_errored(bad):
    r = _parse(_manifest(sha256=bad))
    assert r.status is not UpdateStatus.ERROR
    assert r.sha256 == ""


def test_missing_sha256_defaults_to_empty():
    assert _parse(_manifest(), "1.0.0").sha256 == ""

