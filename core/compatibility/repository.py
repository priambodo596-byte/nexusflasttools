"""Persistensi hasil uji kompatibilitas ke database."""
from __future__ import annotations

from typing import Optional

from core.compatibility.models import CompatibilityResult, CompatibilityStatus, CompatibilityProtocol
from database.database import Database


class CompatibilityRepository:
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
        """Ringkasan per model + protokol: hasil terbaik (prioritas SUPPORTED > PARTIAL > UNSUPPORTED > NOT_TESTED)."""
        rows = self.db.query(
            "SELECT device_model, chipset, protocol, test_result, COUNT(*) n, MAX(test_date) last_test "
            "FROM compatibility_results GROUP BY device_model, chipset, protocol ORDER BY device_model, protocol")
        return [dict(r) for r in rows]
