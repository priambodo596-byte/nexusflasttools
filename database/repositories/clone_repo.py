"""Repository for System Clone snapshots (SC-02). Same style as database/repositories/repos.py.

Stores metadata only (the images stay on disk in the snapshot folder). Device profile JSON is passed through
``redact_text`` so serial numbers never reach the database.
"""
from __future__ import annotations

import json
from datetime import datetime

from core.clone.models import PartitionEntry, SystemSnapshot
from database.database import Database
from utils.redaction import redact_text


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class CloneRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def save_snapshot(self, snap: SystemSnapshot, folder: str = "", manifest_sha256: str = "") -> None:
        """Insert or update a snapshot and replace its partitions in one transaction (plans are kept)."""
        with self.db.transaction():
            self.db.execute(
                "INSERT INTO clone_snapshots(snapshot_id,ts,label,source_kind,simulated,device_model,chipset,"
                "folder,manifest_sha256,total_bytes,profile_json) VALUES(?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(snapshot_id) DO UPDATE SET ts=excluded.ts, label=excluded.label, "
                "source_kind=excluded.source_kind, simulated=excluded.simulated, "
                "device_model=excluded.device_model, chipset=excluded.chipset, folder=excluded.folder, "
                "manifest_sha256=excluded.manifest_sha256, total_bytes=excluded.total_bytes, "
                "profile_json=excluded.profile_json",
                (snap.snapshot_id, snap.created or _now(), snap.label, snap.source_kind.value, int(snap.simulated),
                 snap.device.model, snap.device.chipset, folder, manifest_sha256, snap.total_bytes,
                 redact_text(json.dumps(snap.device.to_dict()))))
            self.db.execute("DELETE FROM clone_partitions WHERE snapshot_id=?", (snap.snapshot_id,))
            for p in snap.partitions:
                self.db.execute(
                    "INSERT INTO clone_partitions(snapshot_id,name,slot,size_bytes,sha256,image_file,acquired,"
                    "integrity,notes) VALUES(?,?,?,?,?,?,?,?,?)",
                    (snap.snapshot_id, p.name, p.slot, p.size_bytes, p.sha256, p.image_file, int(p.acquired),
                     p.integrity.value, p.notes))

    def list_snapshots(self, limit: int = 100):
        return self.db.query("SELECT * FROM clone_snapshots ORDER BY ts DESC LIMIT ?", (limit,))

    def get_snapshot(self, snapshot_id: str):
        rows = self.db.query("SELECT * FROM clone_snapshots WHERE snapshot_id=?", (snapshot_id,))
        return rows[0] if rows else None

    def partitions(self, snapshot_id: str) -> list[PartitionEntry]:
        rows = self.db.query("SELECT * FROM clone_partitions WHERE snapshot_id=? ORDER BY name, slot",
                             (snapshot_id,))
        return [PartitionEntry.from_dict(dict(r)) for r in rows]

    def delete_snapshot(self, snapshot_id: str) -> bool:
        """Remove the metadata rows only (partitions and plans cascade). Image files are never deleted here."""
        return bool(self.db.execute_count("DELETE FROM clone_snapshots WHERE snapshot_id=?", (snapshot_id,)))

    def save_plan(self, source_snapshot_id: str, target: dict, verdict: str, plan: dict) -> int:
        return self.db.execute(
            "INSERT INTO clone_plans(ts,source_snapshot_id,target_json,verdict,plan_json) VALUES(?,?,?,?,?)",
            (_now(), source_snapshot_id, redact_text(json.dumps(target)), verdict, json.dumps(plan)))

    def plans(self, source_snapshot_id: str):
        return self.db.query("SELECT * FROM clone_plans WHERE source_snapshot_id=? ORDER BY id DESC",
                             (source_snapshot_id,))
