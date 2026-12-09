"""Klien lisensi: perilaku saat server mati / lambat / menolak, dan failover antar-server."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import time
import urllib.error
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from core.licensing import client as lic
from core.licensing.client import LicenseManager, LicenseStatus, normalize_base_url
from core.licensing.store import LicenseStore

FP = "device-fingerprint-123"
KEY = "NFS-ABCD-EFGH-JKLM-NPQR"


# ---------------------------------------------------------------- helpers
def _b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


@pytest.fixture(scope="module")
def priv() -> Ed25519PrivateKey:
    return Ed25519PrivateKey.generate()


@pytest.fixture(scope="module")
def pub_b64(priv: Ed25519PrivateKey) -> str:
    raw = priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(raw).decode()


def make_token(priv: Ed25519PrivateKey, *, fp: str = FP, grace_in: float = 72 * 3600, exp_in: float = 30 * 86400, tier: str = "pro") -> str:
    now = time.time()
    payload = {
        "fp": hashlib.sha256(fp.encode()).hexdigest(),
        "exp": int(now + exp_in),
        "grace_until": int(now + grace_in),
        "tier": tier,
        "features": ["adb_fastboot"],
    }
    raw = json.dumps(payload).encode()
    return f"{_b64u(raw)}.{_b64u(priv.sign(raw))}"


def ok_body(priv: Ed25519PrivateKey) -> dict:
    return {"valid": True, "offline_token": make_token(priv), "tier": "pro", "features": ["adb_fastboot"]}


def manager(tmp_path: Path, pub_b64: str, *, fallback: tuple[str, ...] = (), base: str = "https://primary.example") -> tuple[LicenseManager, LicenseStore]:
    store = LicenseStore(tmp_path / "license.json")
    mgr = LicenseManager(store, base, FP, "0.1.1", pinned_public_key_b64=pub_b64, fallback_urls=fallback)
    return mgr, store


def seed_online_validation(mgr: LicenseManager, monkeypatch, priv) -> None:
    """Satu validasi online sukses supaya key + token offline tersimpan."""
    monkeypatch.setattr(lic, "_http_json", lambda m, u, b=None: (200, ok_body(priv)))
    assert mgr.check().status in (LicenseStatus.NO_LICENSE, LicenseStatus.VALID)
    assert mgr.activate(KEY).status is LicenseStatus.VALID


def server_down(monkeypatch, exc: Exception | None = None) -> None:
    def boom(m, u, b=None):
        raise exc or lic._NetworkError("connection refused")

    monkeypatch.setattr(lic, "_http_json", boom)


# ---------------------------------------------------------------- online
def test_no_key_means_no_license(tmp_path, pub_b64):
    mgr, _ = manager(tmp_path, pub_b64)
    assert mgr.check().status is LicenseStatus.NO_LICENSE


def test_successful_activation_persists_key_and_offline_token(tmp_path, pub_b64, priv, monkeypatch):
    mgr, store = manager(tmp_path, pub_b64)
    monkeypatch.setattr(lic, "_http_json", lambda m, u, b=None: (200, ok_body(priv)))
    st = mgr.activate(KEY)
    assert st.status is LicenseStatus.VALID and st.ok and st.tier == "pro"
    data = store.load()
    assert data["license_key"] == KEY and data["offline_token"]


def test_short_key_is_rejected_without_network(tmp_path, pub_b64, monkeypatch):
    mgr, _ = manager(tmp_path, pub_b64)
    server_down(monkeypatch)
    assert mgr.activate("abc").status is LicenseStatus.REJECTED


def test_explicit_server_rejection_clears_offline_token(tmp_path, pub_b64, priv, monkeypatch):
    mgr, store = manager(tmp_path, pub_b64)
    seed_online_validation(mgr, monkeypatch, priv)
    monkeypatch.setattr(lic, "_http_json", lambda m, u, b=None: (200, {"valid": False, "code": "revoked", "message": "Lisensi dicabut"}))
    st = mgr.check()
    assert st.status is LicenseStatus.REJECTED and st.code == "revoked"
    assert store.load()["offline_token"] == "", "lisensi yang dicabut tidak boleh bisa dipakai offline"
    server_down(monkeypatch)
    assert not mgr.check().ok


def test_forged_server_response_is_not_trusted(tmp_path, pub_b64, monkeypatch):
    mgr, _ = manager(tmp_path, pub_b64)
    other = Ed25519PrivateKey.generate()  # penyerang menandatangani dengan kunci lain
    monkeypatch.setattr(lic, "_http_json", lambda m, u, b=None: (200, ok_body(other)))
    st = mgr.activate(KEY)
    assert st.status is LicenseStatus.ERROR and st.code == "bad_signature"


# ---------------------------------------------------------------- server mati -> offline
def test_unreachable_server_uses_offline_token(tmp_path, pub_b64, priv, monkeypatch):
    mgr, _ = manager(tmp_path, pub_b64)
    seed_online_validation(mgr, monkeypatch, priv)
    server_down(monkeypatch)
    st = mgr.check()
    assert st.status is LicenseStatus.VALID_OFFLINE and st.ok and st.tier == "pro"
    assert st.offline_until and st.offline_until > time.time()


def _stored_license(store: LicenseStore, priv: Ed25519PrivateKey) -> None:
    store.update(license_key=KEY, offline_token=make_token(priv))


def _fake_http_error(monkeypatch, code: int, body: bytes) -> None:
    """Tiru respons HTTP error dari server; `_http_json` yang asli tetap berjalan."""

    def fake_urlopen(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, code, "err", {}, io.BytesIO(body))

    monkeypatch.setattr(lic.urllib.request, "urlopen", fake_urlopen)


@pytest.mark.parametrize("code", [500, 502, 503, 504])
def test_http_5xx_json_is_treated_as_server_down_not_as_rejection(tmp_path, pub_b64, priv, monkeypatch, code):
    """Regresi: sebelumnya 5xx berbentuk JSON dianggap 'server menolak' dan pengguna terkunci."""
    mgr, store = manager(tmp_path, pub_b64)
    _stored_license(store, priv)
    _fake_http_error(monkeypatch, code, b'{"error":{"code":"internal","message":"boom"}}')
    st = mgr.check()
    assert st.status is LicenseStatus.VALID_OFFLINE, st


def test_wake_page_html_is_treated_as_server_down(tmp_path, pub_b64, priv, monkeypatch):
    mgr, store = manager(tmp_path, pub_b64)
    _stored_license(store, priv)
    _fake_http_error(monkeypatch, 503, b"<html>container is waking up</html>")
    assert mgr.check().status is LicenseStatus.VALID_OFFLINE


def test_http_4xx_json_error_is_still_a_rejection(tmp_path, pub_b64, priv, monkeypatch):
    mgr, store = manager(tmp_path, pub_b64)
    _stored_license(store, priv)
    _fake_http_error(monkeypatch, 403, b'{"error":{"code":"forbidden","message":"ditolak"}}')
    st = mgr.check()
    assert st.status is LicenseStatus.REJECTED


def test_rate_limit_for_stored_key_falls_back_to_offline(tmp_path, pub_b64, priv, monkeypatch):
    mgr, _ = manager(tmp_path, pub_b64)
    seed_online_validation(mgr, monkeypatch, priv)
    monkeypatch.setattr(lic, "_http_json", lambda m, u, b=None: (429, {"error": {"code": "rate_limited"}}))
    assert mgr.check().status is LicenseStatus.VALID_OFFLINE


def test_rate_limit_on_new_activation_is_reported(tmp_path, pub_b64, monkeypatch):
    mgr, _ = manager(tmp_path, pub_b64)
    monkeypatch.setattr(lic, "_http_json", lambda m, u, b=None: (429, {}))
    st = mgr.activate(KEY)
    assert st.status is LicenseStatus.REJECTED and st.code == "rate_limited"


def test_no_stored_token_and_server_down_is_not_ok(tmp_path, pub_b64, monkeypatch):
    mgr, store = manager(tmp_path, pub_b64)
    store.update(license_key=KEY)  # key ada tapi belum pernah divalidasi online
    server_down(monkeypatch)
    st = mgr.check()
    assert st.status is LicenseStatus.OFFLINE_EXPIRED and st.code == "no_token"


# ---------------------------------------------------------------- batas masa toleransi & keamanan token
def test_grace_expired_blocks_offline_use(tmp_path, pub_b64, priv, monkeypatch):
    mgr, store = manager(tmp_path, pub_b64)
    store.update(license_key=KEY, offline_token=make_token(priv, grace_in=-10))
    server_down(monkeypatch)
    st = mgr.check()
    assert st.status is LicenseStatus.OFFLINE_EXPIRED and st.code == "offline_invalid"


def test_token_bound_to_other_device_is_rejected(tmp_path, pub_b64, priv, monkeypatch):
    mgr, store = manager(tmp_path, pub_b64)
    store.update(license_key=KEY, offline_token=make_token(priv, fp="another-machine"))
    server_down(monkeypatch)
    assert mgr.check().status is LicenseStatus.OFFLINE_EXPIRED


def test_tampered_token_is_rejected(tmp_path, pub_b64, priv, monkeypatch):
    mgr, store = manager(tmp_path, pub_b64)
    token = make_token(priv, tier="basic")
    payload_b64, sig = token.split(".")
    raw = json.loads(base64.urlsafe_b64decode(payload_b64 + "=" * (-len(payload_b64) % 4)))
    raw["tier"] = "enterprise"  # naikkan tier tanpa tanda tangan yang sah
    forged = f"{_b64u(json.dumps(raw).encode())}.{sig}"
    store.update(license_key=KEY, offline_token=forged)
    server_down(monkeypatch)
    assert mgr.check().status is LicenseStatus.OFFLINE_EXPIRED


def test_clock_rollback_blocks_offline_use(tmp_path, pub_b64, priv, monkeypatch):
    mgr, store = manager(tmp_path, pub_b64)
    store.update(license_key=KEY, offline_token=make_token(priv), last_run_ts=time.time() + 3600)
    server_down(monkeypatch)
    st = mgr.check()
    assert st.status is LicenseStatus.OFFLINE_EXPIRED and st.code == "clock"


# ---------------------------------------------------------------- failover
def test_failover_uses_fallback_when_primary_is_down(tmp_path, pub_b64, priv, monkeypatch):
    mgr, _ = manager(tmp_path, pub_b64, fallback=("https://backup.example",))
    calls: list[str] = []

    def fake(method, url, body=None):
        calls.append(url)
        if url.startswith("https://primary.example"):
            raise lic._NetworkError("down")
        return 200, ok_body(priv)

    monkeypatch.setattr(lic, "_http_json", fake)
    st = mgr.activate(KEY)
    assert st.status is LicenseStatus.VALID
    assert calls == ["https://primary.example/v1/license/validate", "https://backup.example/v1/license/validate"]

    calls.clear()
    assert mgr.check().status is LicenseStatus.VALID
    assert calls[0].startswith("https://backup.example"), "server yang terakhir berhasil dicoba lebih dulu"


def test_all_servers_down_falls_back_to_offline_token(tmp_path, pub_b64, priv, monkeypatch):
    mgr, _ = manager(tmp_path, pub_b64, fallback=("https://backup.example",))
    seed_online_validation(mgr, monkeypatch, priv)
    server_down(monkeypatch)
    assert mgr.check().status is LicenseStatus.VALID_OFFLINE


def test_invalid_fallback_url_is_ignored_but_invalid_primary_is_an_error(tmp_path, pub_b64, priv, monkeypatch):
    mgr, _ = manager(tmp_path, pub_b64, fallback=("http://insecure.example", "https://backup.example"))
    assert mgr._bases() == ["https://primary.example", "https://backup.example"]
    bad, _ = manager(tmp_path, pub_b64, base="http://insecure.example")
    monkeypatch.setattr(lic, "_http_json", lambda m, u, b=None: (200, ok_body(priv)))
    st = bad.activate(KEY)
    assert st.status is LicenseStatus.ERROR and st.code == "bad_config"


# ---------------------------------------------------------------- URL
def test_base_url_rules():
    assert normalize_base_url("https://api.example.com/") == "https://api.example.com"
    assert normalize_base_url("http://localhost:8080") == "http://localhost:8080"
    for bad in ("http://api.example.com", "ftp://x.example", "https://", "api.example.com"):
        with pytest.raises(ValueError):
            normalize_base_url(bad)
