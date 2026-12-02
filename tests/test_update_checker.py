"""Update checker: version parsing, manifest validation and URL allow-listing (no network)."""
from __future__ import annotations

import json

import pytest

from core.update import update_checker as uc
from core.update.update_checker import UpdateStatus, is_newer, is_trusted_url, parse_manifest, parse_version

OK_URL = "https://github.com/priambodo596-byte/nexusflasttools/releases/download/v1.1/Setup.exe"


def _manifest(**kw) -> bytes:
    data = {"version": "1.1.0", "url": OK_URL, "notes": "fixes"}
    data.update(kw)
    return json.dumps(data).encode()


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
    assert parse_manifest(_manifest(), "1.0.0").status is UpdateStatus.AVAILABLE
    assert parse_manifest(_manifest(), "1.1.0").status is UpdateStatus.UP_TO_DATE
    assert parse_manifest(_manifest(), "2.0.0").status is UpdateStatus.UP_TO_DATE


@pytest.mark.parametrize("raw", [b"", b"not json", b"[]", b'{"version": "x"}', b'{"url": "https://github.com"}',
                                 b"\xff\xfe"])
def test_malformed_manifest_is_an_error_result_not_an_exception(raw):
    assert parse_manifest(raw, "1.0.0").status is UpdateStatus.ERROR


@pytest.mark.parametrize("url", ["http://github.com/priambodo596-byte/nexusflasttools/releases",
                                 "https://evil.example/priambodo596-byte/nexusflasttools/x.exe",
                                 "https://github.com/someone-else/repo/releases",
                                 "https://user:pw@github.com/priambodo596-byte/nexusflasttools/x",
                                 "https://github.com:8443/priambodo596-byte/nexusflasttools/x",
                                 "file:///C:/Windows/System32/calc.exe", "javascript:alert(1)", 5])
def test_untrusted_manifest_url_falls_back_to_releases_page(url):
    r = parse_manifest(_manifest(url=url), "1.0.0")
    assert r.status is UpdateStatus.AVAILABLE
    assert r.url == uc.RELEASES_PAGE_URL


def test_trusted_manifest_url_is_kept():
    assert parse_manifest(_manifest(), "1.0.0").url == OK_URL


def test_notes_are_truncated_and_non_text_ignored():
    assert len(parse_manifest(_manifest(notes="x" * 5000), "1.0.0").notes) == 500
    assert parse_manifest(_manifest(notes=["a"]), "1.0.0").notes == ""


def test_check_refuses_manifest_url_outside_the_repository():
    r = uc.check_for_update("1.0.0", "https://raw.githubusercontent.com/other/repo/main/version.json")
    assert r.status is UpdateStatus.ERROR
    assert not is_trusted_url("http://raw.githubusercontent.com/priambodo596-byte/nexusflasttools/main/version.json",
                              uc._MANIFEST_HOSTS, uc.UPDATE_REPO_PATH_PREFIX)


VALID_SHA = "a" * 64


def test_valid_sha256_is_kept():
    assert parse_manifest(_manifest(sha256=VALID_SHA), "1.0.0").sha256 == VALID_SHA


def test_uppercase_sha256_is_normalized_to_lowercase():
    assert parse_manifest(_manifest(sha256="A" * 64), "1.0.0").sha256 == "a" * 64


@pytest.mark.parametrize("bad", ["", "xyz", "a" * 63, "a" * 65, None, 123, "g" * 64])
def test_invalid_sha256_is_dropped_not_errored(bad):
    r = parse_manifest(_manifest(sha256=bad), "1.0.0")
    assert r.status is not UpdateStatus.ERROR
    assert r.sha256 == ""


def test_missing_sha256_defaults_to_empty():
    assert parse_manifest(_manifest(), "1.0.0").sha256 == ""

