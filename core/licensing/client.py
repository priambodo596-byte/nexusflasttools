"""Klien lisensi Nexus Flash Studio (tanpa Qt).

Alur:
1. ``LicenseManager.check()`` dipanggil saat start-up. Jika ada license key tersimpan, divalidasi online ke
   ``POST /v1/license/validate`` (key + device fingerprint).
2. Jika server tidak terjangkau, token offline bertanda tangan Ed25519 yang tersimpan dipakai selama
   ``grace_until`` belum lewat (default 72 jam dari validasi online terakhir), dengan pengecekan jam mundur.
3. Semua keputusan akses ada di server; aplikasi hanya memverifikasi tanda tangan, bukan menyimpan daftar lisensi.

Tidak pernah melempar exception ke pemanggil: semua kegagalan menjadi ``LicenseState``.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import logging
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from enum import Enum
from urllib.parse import urlparse

from core.licensing.store import LicenseStore

log = logging.getLogger(__name__)

TIMEOUT_S = 8.0
MAX_RESPONSE_BYTES = 64 * 1024
CLOCK_SKEW_S = 300  # toleransi jam mundur 5 menit


class LicenseStatus(str, Enum):
    VALID = "valid"                  # divalidasi online barusan
    VALID_OFFLINE = "valid_offline"  # server tak terjangkau, token offline masih berlaku
    NO_LICENSE = "no_license"        # belum ada key tersimpan
    REJECTED = "rejected"            # server menolak (revoked/expired/suspended/kuota/key salah)
    OFFLINE_EXPIRED = "offline_expired"  # tak ada koneksi dan masa toleransi habis / token tidak sah
    ERROR = "error"                  # konfigurasi salah (mis. URL bukan HTTPS)


@dataclass(frozen=True)
class LicenseState:
    status: LicenseStatus
    message: str = ""
    code: str = ""
    tier: str = ""
    features: tuple[str, ...] = field(default_factory=tuple)
    expires_at: int | None = None        # epoch detik
    offline_until: int | None = None     # epoch detik

    @property
    def ok(self) -> bool:
        return self.status in (LicenseStatus.VALID, LicenseStatus.VALID_OFFLINE)


class _NetworkError(Exception):
    pass


class _TokenError(Exception):
    pass


def normalize_base_url(url: str) -> str:
    """HTTPS wajib; HTTP hanya untuk localhost saat pengembangan."""
    p = urlparse(url.strip())
    local = p.hostname in ("localhost", "127.0.0.1", "::1")
    if p.scheme != "https" and not (p.scheme == "http" and local):
        raise ValueError("URL server lisensi harus HTTPS")
    if not p.hostname:
        raise ValueError("URL server lisensi tidak valid")
    return f"{p.scheme}://{p.netloc}"


def _b64url_decode(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _http_json(method: str, url: str, body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:  # noqa: S310 - skema sudah divalidasi
            status = resp.status
            raw = resp.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as e:
        status = e.code
        raw = e.read(MAX_RESPONSE_BYTES + 1)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise _NetworkError(str(e)) from e
    if status >= 500:
        # Server/proxy/platform bermasalah: bukan keputusan lisensi, perlakukan sebagai tidak terjangkau.
        raise _NetworkError(f"server error {status}")
    if len(raw) > MAX_RESPONSE_BYTES:
        raise _NetworkError("respons terlalu besar")
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except ValueError as e:
        raise _NetworkError("respons bukan JSON") from e
    return status, parsed if isinstance(parsed, dict) else {}


def verify_offline_token(token: str, public_key_b64: str, fingerprint: str, now: float | None = None) -> dict:
    """Verifikasi tanda tangan Ed25519 + keterikatan ke perangkat + masa berlaku. Mengembalikan payload."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    try:
        payload_b64, sig_b64 = token.split(".", 1)
        payload_raw = _b64url_decode(payload_b64)
        sig = _b64url_decode(sig_b64)
        pub = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key_b64))
        pub.verify(sig, payload_raw)
        payload = json.loads(payload_raw)
    except (ValueError, binascii.Error, InvalidSignature) as e:
        raise _TokenError("token offline tidak sah") from e

    if payload.get("fp") != hashlib.sha256(fingerprint.encode("utf-8")).hexdigest():
        raise _TokenError("token offline bukan untuk perangkat ini")
    t = time.time() if now is None else now
    if t > min(payload.get("grace_until", 0), payload.get("exp", 0)):
        raise _TokenError("masa toleransi offline habis, hubungkan ke internet")
    return payload


class LicenseManager:
    def __init__(
        self,
        store: LicenseStore,
        base_url: str,
        fingerprint: str,
        app_version: str,
        pinned_public_key_b64: str = "",
        fallback_urls: tuple[str, ...] = (),
    ) -> None:
        self._store = store
        self._fp = fingerprint
        self._version = app_version
        self._pinned = pinned_public_key_b64.strip()
        self._base_url_raw = base_url
        self._fallback_raw = tuple(u for u in fallback_urls if u and u.strip())
        self._bases_cache: list[str] | None = None

    # ---- util ----
    def _bases(self) -> list[str]:
        """URL utama (wajib valid) diikuti URL cadangan (yang tidak valid dilewati)."""
        if self._bases_cache is None:
            bases = [normalize_base_url(self._base_url_raw)]  # ValueError bila konfigurasi utama salah
            for raw in self._fallback_raw:
                try:
                    u = normalize_base_url(raw)
                except ValueError:
                    log.warning("URL cadangan lisensi diabaikan (tidak valid): %s", raw)
                    continue
                if u not in bases:
                    bases.append(u)
            self._bases_cache = bases
        return self._bases_cache

    def _call(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        """Coba URL utama lalu cadangan. URL yang terakhir berhasil dicoba lebih dulu pada panggilan berikutnya."""
        bases = self._bases()
        last: _NetworkError | None = None
        for base in list(bases):
            try:
                result = _http_json(method, f"{base}{path}", body)
            except _NetworkError as e:
                log.info("server lisensi %s tidak terjangkau: %s", base, e)
                last = e
                continue
            if bases[0] != base:
                bases.remove(base)
                bases.insert(0, base)
            return result
        raise last if last is not None else _NetworkError("tidak ada URL server lisensi")

    def stored_key(self) -> str:
        return str(self._store.load().get("license_key", ""))

    def _public_key(self) -> str:
        """Kunci publik: pin di aplikasi lebih disukai; jika kosong, ambil sekali lewat HTTPS lalu simpan (TOFU)."""
        if self._pinned:
            return self._pinned
        saved = str(self._store.load().get("public_key_b64", ""))
        if saved:
            return saved
        _, body = self._call("GET", "/v1/license/public-key")
        key = str(body.get("public_key_b64", ""))
        if body.get("algorithm") != "ed25519" or not key:
            raise _NetworkError("kunci publik server tidak valid")
        self._store.update(public_key_b64=key)
        return key

    def _clock_ok(self) -> bool:
        last = float(self._store.load().get("last_run_ts", 0) or 0)
        return time.time() + CLOCK_SKEW_S >= last

    def _touch_clock(self) -> None:
        now = time.time()
        last = float(self._store.load().get("last_run_ts", 0) or 0)
        if now > last:
            self._store.update(last_run_ts=now)

    # ---- API ----
    def activate(self, license_key: str) -> LicenseState:
        key = license_key.strip()
        if len(key) < 8:
            return LicenseState(LicenseStatus.REJECTED, "License key terlalu pendek.", code="invalid_key")
        try:
            return self._validate_online(key, persist=True)
        except _NetworkError:
            return LicenseState(LicenseStatus.OFFLINE_EXPIRED, "Tidak dapat menghubungi server lisensi. Periksa koneksi internet.", code="network")

    def check(self) -> LicenseState:
        key = self.stored_key()
        if not key:
            return LicenseState(LicenseStatus.NO_LICENSE, "Masukkan license key untuk mengaktifkan aplikasi.")
        try:
            return self._validate_online(key, persist=True)
        except _NetworkError as e:
            log.info("validasi online gagal, mencoba token offline: %s", e)
            return self._check_offline()

    def deactivate(self) -> None:
        self._store.clear()

    # ---- internal ----
    def _validate_online(self, key: str, persist: bool) -> LicenseState:
        try:
            self._bases()
        except ValueError as e:
            return LicenseState(LicenseStatus.ERROR, str(e), code="bad_config")

        try:
            status, body = self._call(
                "POST", "/v1/license/validate", {"license_key": key, "device_fingerprint": self._fp, "app_version": self._version}
            )
        except _NetworkError:
            if persist and self.stored_key() == key:
                raise  # check() akan jatuh ke jalur offline
            return LicenseState(LicenseStatus.OFFLINE_EXPIRED, "Tidak dapat menghubungi server lisensi. Periksa koneksi internet.", code="network")

        if status == 429:
            if persist and self.stored_key() == key:
                raise _NetworkError("rate limited")  # lisensi tersimpan tetap bisa dipakai lewat token offline
            return LicenseState(LicenseStatus.REJECTED, "Terlalu banyak percobaan. Coba lagi beberapa menit lagi.", code="rate_limited")
        if status >= 400 and not body.get("valid"):
            msg = (body.get("error") or {}).get("message") if isinstance(body.get("error"), dict) else None
            return LicenseState(LicenseStatus.REJECTED, msg or f"Server menolak permintaan ({status}).", code="http_error")
        if not body.get("valid"):
            # Penolakan eksplisit server: hapus token offline agar tidak bisa dipakai lewat jalur offline.
            if persist:
                self._store.update(offline_token="")
            return LicenseState(LicenseStatus.REJECTED, str(body.get("message", "Lisensi tidak valid.")), code=str(body.get("code", "")))

        token = str(body.get("offline_token", ""))
        try:
            pub = self._public_key()
            payload = verify_offline_token(token, pub, self._fp) if token else {}
        except (_TokenError, _NetworkError) as e:
            return LicenseState(LicenseStatus.ERROR, f"Respons server tidak dapat diverifikasi: {e}", code="bad_signature")
        if persist:
            self._store.update(license_key=key, offline_token=token)
        self._touch_clock()
        return LicenseState(
            LicenseStatus.VALID,
            code="ok",
            tier=str(body.get("tier", "")),
            features=tuple(body.get("features", []) or []),
            expires_at=payload.get("exp"),
            offline_until=payload.get("grace_until"),
        )

    def _check_offline(self) -> LicenseState:
        data = self._store.load()
        token = str(data.get("offline_token", ""))
        if not token:
            return LicenseState(LicenseStatus.OFFLINE_EXPIRED, "Tidak ada koneksi ke server lisensi dan belum ada validasi offline tersimpan.", code="no_token")
        if not self._clock_ok():
            return LicenseState(LicenseStatus.OFFLINE_EXPIRED, "Jam sistem terdeteksi mundur. Hubungkan ke internet untuk validasi ulang.", code="clock")
        try:
            pub = self._pinned or str(data.get("public_key_b64", ""))
            if not pub:
                raise _TokenError("kunci publik server belum tersimpan")
            payload = verify_offline_token(token, pub, self._fp)
        except _TokenError as e:
            return LicenseState(LicenseStatus.OFFLINE_EXPIRED, f"Validasi offline gagal: {e}.", code="offline_invalid")
        self._touch_clock()
        return LicenseState(
            LicenseStatus.VALID_OFFLINE,
            "Mode offline: terhubung ke internet sebelum masa toleransi habis.",
            code="offline",
            tier=str(payload.get("tier", "")),
            features=tuple(payload.get("features", []) or []),
            expires_at=payload.get("exp"),
            offline_until=payload.get("grace_until"),
        )
