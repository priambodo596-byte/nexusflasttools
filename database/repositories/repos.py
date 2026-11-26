"""Repositories (one small class per table). No sensitive device data is stored: serials are masked."""
from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

from database.database import Database
from core.compatibility.models import CompatibilityResult, CompatibilityStatus
from core.devices.profile import DeviceProfile
from utils.redaction import redact_text

log = logging.getLogger(__name__)


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class ActivityRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def add(self, category: str, message: str, level: str = "INFO") -> None:
        self.db.execute("INSERT INTO activity(ts,category,level,message) VALUES(?,?,?,?)",
                        (now(), category, level, message))

    def recent(self, limit: int = 20, category: str | None = None):
        if category:
            return self.db.query("SELECT * FROM activity WHERE category=? ORDER BY id DESC LIMIT ?", (category, limit))
        return self.db.query("SELECT * FROM activity ORDER BY id DESC LIMIT ?", (limit,))


class SessionRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def next_id(self, today: str) -> str:
        """Next free ``<today>-NNN``. Uses the highest existing suffix, not COUNT(*): a count repeats an id as soon as
        any row of that day is missing, and the primary key would then reject the new session."""
        rows = self.db.query(
            "SELECT MAX(CAST(SUBSTR(id, ?) AS INTEGER)) m FROM sessions WHERE id LIKE ?",
            (len(today) + 2, f"{today}-%"))
        last = rows[0]["m"] if rows and rows[0]["m"] is not None else 0
        return f"{today}-{int(last) + 1:03d}"

    def create(self, sid: str, mode: str, device: dict, firmware_source: str, partitions: list[str],
               simulated: bool) -> None:
        self.db.execute(
            "INSERT INTO sessions(id,started,mode,device_json,firmware_source,partitions_json,simulated) "
            "VALUES(?,?,?,?,?,?,?)",
            (sid, now(), mode, redact_text(json.dumps(device)), redact_text(firmware_source),
             json.dumps(partitions), int(simulated)))

    def finish(self, sid: str, result: str, logs: str) -> None:
        """Record the final result. A session already marked REQUIRES_INSPECTION is never overwritten here:
        only an explicit, human-confirmed ``resolve_inspection`` may change it (no automatic promotion to SUCCESS)."""
        changed = self.db.execute_count(
            "UPDATE sessions SET finished=?, result=?, logs=? WHERE id=? "
            "AND (result != 'REQUIRES_INSPECTION' OR ?='REQUIRES_INSPECTION')",
            (now(), result, redact_text(logs), sid, result))
        if not changed:
            log.warning("Session %s was not updated to %s (unknown session or it requires inspection)", sid, result)

    def resolve_inspection(self, sid: str, result: str, note: str) -> bool:
        """Human-confirmed resolution of a REQUIRES_INSPECTION session. ``note`` (who/what was checked) is mandatory."""
        if not note.strip():
            raise ValueError("A note describing the inspection is required.")
        changed = self.db.execute_count(
            "UPDATE sessions SET result=?, logs=logs || ? WHERE id=? AND result='REQUIRES_INSPECTION'",
            (result, f"\n[inspection] {now()} resolved as {result}: {note.strip()}", sid))
        return bool(changed)

    def mark_interrupted(self) -> list[str]:
        """Sessions still RUNNING at startup were cut off (crash, kill, power loss, forced close).
        Hardware sessions become REQUIRES_INSPECTION (the device state is unknown); simulations become INTERRUPTED.
        All updates happen in one transaction so the reconciliation itself cannot be half-applied."""
        with self.db.transaction():
            rows = self.db.query("SELECT id, simulated FROM sessions WHERE result='RUNNING'")
            for r in rows:
                result = "INTERRUPTED" if r["simulated"] else "REQUIRES_INSPECTION"
                self.db.execute("UPDATE sessions SET finished=?, result=?, logs=logs || ? WHERE id=?",
                                (now(), result, f"\n[startup] Application stopped before this session finished; marked {result}.", r["id"]))
        return [r["id"] for r in rows]

    def list(self, limit: int = 100):
        return self.db.query("SELECT * FROM sessions ORDER BY started DESC LIMIT ?", (limit,))

    def get(self, sid: str):
        rows = self.db.query("SELECT * FROM sessions WHERE id=?", (sid,))
        return rows[0] if rows else None


class TaskRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def save(self, t: dict[str, Any]) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO tasks(id,name,type,status,started,finished,error,log) VALUES(?,?,?,?,?,?,?,?)",
            (t["id"], t["name"], t["type"], t["status"], t.get("started"), t.get("finished"),
             redact_text(t.get("error", "")), redact_text(t.get("log", ""))))

    def history(self, limit: int = 200):
        return self.db.query("SELECT * FROM tasks ORDER BY COALESCE(started, finished) DESC LIMIT ?", (limit,))


class FirmwareRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def add(self, name: str, path: str, model: str, version: str, size: int, status: str) -> None:
        self.db.execute("INSERT INTO firmware(name,path,model,version,size,status,ts) VALUES(?,?,?,?,?,?,?)",
                        (name, path, model, version, size, status, now()))

    def recent(self, limit: int = 10):
        return self.db.query("SELECT * FROM firmware ORDER BY id DESC LIMIT ?", (limit,))


class PresetRepository:
    """Presets store configuration only; callers must re-validate files and devices before use."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def save(self, name: str, kind: str, data: dict) -> None:
        self.db.execute("INSERT OR REPLACE INTO presets(name,kind,data_json,updated) VALUES(?,?,?,?)",
                        (name, kind, json.dumps(data), now()))

    def list(self, kind: str | None = None):
        if kind:
            return self.db.query("SELECT * FROM presets WHERE kind=? ORDER BY name", (kind,))
        return self.db.query("SELECT * FROM presets ORDER BY name")

    def load(self, name: str) -> dict | None:
        rows = self.db.query("SELECT data_json FROM presets WHERE name=?", (name,))
        return json.loads(rows[0]["data_json"]) if rows else None

    def delete(self, name: str) -> None:
        self.db.execute("DELETE FROM presets WHERE name=?", (name,))


class DeviceHistoryRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def add(self, kind: str, vendor: str, label: str, masked_serial: str, event: str) -> None:
        self.db.execute("INSERT INTO device_history(ts,kind,vendor,label,masked_serial,event) VALUES(?,?,?,?,?,?)",
                        (now(), kind, vendor, label, masked_serial, event))

    def recent(self, limit: int = 20):
        return self.db.query("SELECT * FROM device_history ORDER BY id DESC LIMIT ?", (limit,))


class DeviceProfileRepository:
    """Persistensi riwayat deteksi device. Setiap deteksi baru membuat baris baru (tidak menimpa riwayat lama)."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def save(self, uid: str, profile: DeviceProfile) -> None:
        """Simpan profil device baru. ``uid`` adalah identifikasi unik (mis. adb:SERIAL atau usb:BUS:ADDR)."""
        self.db.execute(
            "INSERT INTO device_profiles(uid,ts,manufacturer,model,codename,product,chipset,board_platform,"
            "android_version,build_fingerprint,usb_vid,usb_pid,connection_mode,bootloader_state,"
            "detection_confidence,profile_json) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (uid, profile.last_seen, profile.manufacturer, profile.model, profile.codename, profile.product,
             profile.chipset, profile.board_platform, profile.android_version, profile.build_fingerprint,
             profile.usb_vid, profile.usb_pid, profile.connection_mode, profile.bootloader_state,
             profile.detection_confidence, json.dumps(profile.to_dict())))

    def latest_for_uid(self, uid: str) -> dict | None:
        """Profil terbaru untuk sebuah uid."""
        rows = self.db.query("SELECT * FROM device_profiles WHERE uid=? ORDER BY id DESC LIMIT 1", (uid,))
        if not rows:
            return None
        row = rows[0]
        return dict(row)

    def list(self, limit: int = 100):
        """Riwayat deteksi semua device, terbaru dulu."""
        return self.db.query("SELECT * FROM device_profiles ORDER BY id DESC LIMIT ?", (limit,))

    def by_chipset(self, chipset: str, limit: int = 50):
        return self.db.query("SELECT * FROM device_profiles WHERE chipset=? ORDER BY id DESC LIMIT ?",
                             (chipset, limit))


class CompatibilityRepository:
    """Persistensi hasil uji kompatibilitas perangkat per protokol."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def save(self, result: CompatibilityResult) -> int:
        """Simpan hasil uji kompatibilitas. Kembalikan id baris yang disisipkan."""
        return self.db.execute(
            "INSERT INTO compatibility_results(ts, device_model, chipset, protocol, driver, "
            "adapter_version, test_date, test_result, evidence_log) VALUES(?,?,?,?,?,?,?,?,?)",
            (result.test_date, result.device_model, result.chipset, result.protocol,
             result.driver, result.adapter_version, result.test_date,
             result.test_result.value, result.evidence_log))

    def latest_for(self, device_model: str, protocol: str,
                   limit: int = 10) -> list[dict]:
        """Hasil uji terbaru untuk sebuah model + protokol."""
        rows = self.db.query(
            "SELECT * FROM compatibility_results WHERE device_model=? AND protocol=? "
            "ORDER BY id DESC LIMIT ?",
            (device_model, protocol, limit))
        return [dict(r) for r in rows]

    def list_all(self, limit: int = 100) -> list[dict]:
        """Semua hasil uji, terbaru dulu."""
        rows = self.db.query("SELECT * FROM compatibility_results ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]

    def by_status(self, status: CompatibilityStatus, limit: int = 50) -> list[dict]:
        rows = self.db.query(
            "SELECT * FROM compatibility_results WHERE test_result=? ORDER BY id DESC LIMIT ?",
            (status.value, limit))
        return [dict(r) for r in rows]

    def summary(self) -> list[dict]:
        """Ringkasan per model + protokol dengan jumlah uji dan tanggal terakhir."""
        rows = self.db.query(
            "SELECT device_model, chipset, protocol, test_result, COUNT(*) n, MAX(test_date) last_test "
            "FROM compatibility_results GROUP BY device_model, chipset, protocol ORDER BY device_model, protocol")
        return [dict(r) for r in rows]
