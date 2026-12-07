"""SQLite access with versioned migrations (PRAGMA user_version). Thread-safe via a single lock.

Reliability features:
- WAL journal, FULL synchronous, busy timeout (concurrent readers/writers, crash recovery by SQLite itself)
- ``transaction()`` context manager: all-or-nothing multi-statement writes; ``execute`` rolls back on error
- startup integrity check; a corrupt file is quarantined (never deleted) and the newest healthy backup restored
- automatic backup before every migration and at most once a day at startup, rotating
- post-migration verification (integrity + foreign keys); on failure the pre-migration backup is restored
"""
from __future__ import annotations

import contextlib
import logging
import os
import shutil
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Iterator

log = logging.getLogger(__name__)

BUSY_TIMEOUT_MS = 10_000
BACKUP_KEEP = 5

# Append-only list: index+1 is the schema version. Never edit an applied migration; add a new one.
MIGRATIONS: list[str] = [
    """
    CREATE TABLE activity (
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, category TEXT NOT NULL,
        level TEXT NOT NULL DEFAULT 'INFO', message TEXT NOT NULL);
    CREATE TABLE sessions (
        id TEXT PRIMARY KEY, started TEXT NOT NULL, finished TEXT, mode TEXT NOT NULL,
        device_json TEXT NOT NULL DEFAULT '{}', firmware_source TEXT NOT NULL DEFAULT '',
        partitions_json TEXT NOT NULL DEFAULT '[]', result TEXT NOT NULL DEFAULT 'RUNNING',
        simulated INTEGER NOT NULL DEFAULT 1, logs TEXT NOT NULL DEFAULT '');
    CREATE TABLE tasks (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, type TEXT NOT NULL, status TEXT NOT NULL,
        started TEXT, finished TEXT, error TEXT NOT NULL DEFAULT '', log TEXT NOT NULL DEFAULT '');
    CREATE TABLE firmware (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, path TEXT NOT NULL, model TEXT NOT NULL,
        version TEXT NOT NULL, size INTEGER NOT NULL, status TEXT NOT NULL, ts TEXT NOT NULL);
    CREATE TABLE presets (
        name TEXT PRIMARY KEY, kind TEXT NOT NULL, data_json TEXT NOT NULL, updated TEXT NOT NULL);
    CREATE TABLE device_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, kind TEXT NOT NULL, vendor TEXT NOT NULL,
        label TEXT NOT NULL, masked_serial TEXT NOT NULL, event TEXT NOT NULL);
    """,
    """
    CREATE TABLE device_profiles (
        id INTEGER PRIMARY KEY AUTOINCREMENT, uid TEXT NOT NULL UNIQUE, ts TEXT NOT NULL,
        manufacturer TEXT NOT NULL DEFAULT 'Unknown', model TEXT NOT NULL DEFAULT 'Unknown',
        codename TEXT NOT NULL DEFAULT 'Unknown', product TEXT NOT NULL DEFAULT 'Unknown',
        chipset TEXT NOT NULL DEFAULT 'UNKNOWN', board_platform TEXT NOT NULL DEFAULT 'Unknown',
        android_version TEXT NOT NULL DEFAULT 'Unknown', build_fingerprint TEXT NOT NULL DEFAULT 'Unknown',
        usb_vid INTEGER, usb_pid INTEGER, connection_mode TEXT NOT NULL DEFAULT 'Unknown',
        bootloader_state TEXT NOT NULL DEFAULT 'Unknown',
        detection_confidence TEXT NOT NULL DEFAULT 'low', profile_json TEXT NOT NULL DEFAULT '{}');
    CREATE INDEX idx_device_profiles_uid ON device_profiles(uid);
    CREATE INDEX idx_device_profiles_ts ON device_profiles(ts);
    """,
    """
    CREATE TABLE compatibility_results (
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL,
        device_model TEXT NOT NULL DEFAULT 'Unknown', chipset TEXT NOT NULL DEFAULT 'UNKNOWN',
        protocol TEXT NOT NULL, driver TEXT NOT NULL DEFAULT '', adapter_version TEXT NOT NULL DEFAULT '',
        test_date TEXT NOT NULL, test_result TEXT NOT NULL DEFAULT 'NOT_TESTED', evidence_log TEXT NOT NULL DEFAULT '');
    CREATE INDEX idx_compatibility_results_model ON compatibility_results(device_model);
    CREATE INDEX idx_compatibility_results_protocol ON compatibility_results(protocol);
    CREATE INDEX idx_compatibility_results_result ON compatibility_results(test_result);
    """,
    """
    CREATE TABLE clone_snapshots (
        snapshot_id TEXT PRIMARY KEY, ts TEXT NOT NULL, label TEXT NOT NULL DEFAULT '',
        source_kind TEXT NOT NULL, simulated INTEGER NOT NULL DEFAULT 0,
        device_model TEXT NOT NULL DEFAULT 'Unknown', chipset TEXT NOT NULL DEFAULT 'UNKNOWN',
        folder TEXT NOT NULL DEFAULT '', manifest_sha256 TEXT NOT NULL DEFAULT '',
        total_bytes INTEGER NOT NULL DEFAULT 0, profile_json TEXT NOT NULL DEFAULT '{}');
    CREATE INDEX idx_clone_snapshots_ts ON clone_snapshots(ts);
    CREATE TABLE clone_partitions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        snapshot_id TEXT NOT NULL REFERENCES clone_snapshots(snapshot_id) ON DELETE CASCADE,
        name TEXT NOT NULL, slot TEXT NOT NULL DEFAULT '', size_bytes INTEGER,
        sha256 TEXT NOT NULL DEFAULT '', image_file TEXT NOT NULL DEFAULT '',
        acquired INTEGER NOT NULL DEFAULT 0, integrity TEXT NOT NULL DEFAULT 'unverified',
        notes TEXT NOT NULL DEFAULT '', UNIQUE(snapshot_id, name, slot));
    CREATE INDEX idx_clone_partitions_snapshot ON clone_partitions(snapshot_id);
    CREATE TABLE clone_plans (
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL,
        source_snapshot_id TEXT NOT NULL REFERENCES clone_snapshots(snapshot_id) ON DELETE CASCADE,
        target_json TEXT NOT NULL DEFAULT '{}', verdict TEXT NOT NULL DEFAULT 'unknown',
        plan_json TEXT NOT NULL DEFAULT '{}');
    CREATE INDEX idx_clone_plans_source ON clone_plans(source_snapshot_id);
    """,
]


def validate_migrations(migrations: list[str] = MIGRATIONS) -> list[str]:
    """Static sanity check of the migration list. Returns problems (empty when fine)."""
    problems: list[str] = []
    if not migrations:
        problems.append("no migrations defined")
    for i, sql in enumerate(migrations, 1):
        if not sql.strip():
            problems.append(f"migration {i} is empty")
        low = sql.lower()
        if any(word in low for word in ("begin;", "commit;", "pragma user_version")):
            problems.append(f"migration {i} must not manage transactions or user_version itself")
    return problems


class Database:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()
        self._tx_depth = 0
        self.recovery_note = ""             # set when the file had to be quarantined/restored (shown at startup)
        self.last_backup: Path | None = None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = self._open_checked()
        try:
            self.migrate()
        except BaseException:
            self._conn.close()
            raise

    # ---- opening / recovery
    @property
    def backup_dir(self) -> Path:
        return self.path.parent / "backups"

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, check_same_thread=False, timeout=BUSY_TIMEOUT_MS / 1000)
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=FULL")
        return conn

    @staticmethod
    def _quick_check(conn: sqlite3.Connection) -> bool:
        rows = conn.execute("PRAGMA quick_check").fetchall()
        return len(rows) == 1 and rows[0][0] == "ok"

    def _open_checked(self) -> sqlite3.Connection:
        """Open the database; if it is unreadable or fails the integrity check, quarantine and recover."""
        existed = self.path.exists()
        try:
            conn = self._connect()
            if existed and not self._quick_check(conn):
                conn.close()
                raise sqlite3.DatabaseError("integrity check failed")
            return conn
        except sqlite3.DatabaseError as exc:
            if not existed:
                raise
            return self._recover(exc)

    def _recover(self, cause: Exception) -> sqlite3.Connection:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        quarantine = self.path.with_name(f"{self.path.name}.corrupt-{stamp}")
        for suffix in ("", "-wal", "-shm"):
            src = Path(str(self.path) + suffix)
            if src.exists():
                shutil.move(str(src), str(quarantine) + suffix)         # keep the evidence; never delete user data
        log.critical("Database %s is damaged (%s); moved to %s", self.path.name, cause, quarantine.name)
        for candidate in self._backups_newest_first():
            try:
                shutil.copy2(candidate, self.path)
                conn = self._connect()
                if self._quick_check(conn):
                    self.recovery_note = (f"Database was damaged and restored from backup {candidate.name}; "
                                          f"the damaged file was kept as {quarantine.name}. "
                                          "Recent activity may be missing: inspect devices before continuing.")
                    log.warning(self.recovery_note)
                    return conn
                conn.close()
            except (OSError, sqlite3.DatabaseError):
                log.exception("Backup %s could not be used", candidate.name)
            self.path.unlink(missing_ok=True)
        self.recovery_note = (f"Database was damaged and no usable backup exists; a new database was created. "
                              f"The damaged file was kept as {quarantine.name}. "
                              "Previous sessions are not visible: inspect devices before continuing.")
        log.error(self.recovery_note)
        return self._connect()

    # ---- backups
    def _backups_newest_first(self) -> list[Path]:
        if not self.backup_dir.is_dir():
            return []
        return sorted(self.backup_dir.glob("nexus-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)

    def backup(self, reason: str = "manual") -> Path:
        """Consistent online backup (SQLite backup API), verified, with rotation."""
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in reason)[:40] or "manual"
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        dest = self.backup_dir / f"nexus-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}-{safe}.db"
        tmp = dest.with_suffix(".db.tmp")
        with self._lock:
            target = sqlite3.connect(tmp)
            try:
                self._conn.backup(target)
                if not self._quick_check(target):
                    raise sqlite3.DatabaseError("backup failed its integrity check")
            except BaseException:
                target.close()
                tmp.unlink(missing_ok=True)
                raise
            target.close()
        os.replace(tmp, dest)
        self.last_backup = dest
        for old in self._backups_newest_first()[BACKUP_KEEP:]:
            old.unlink(missing_ok=True)
        log.info("Database backup written: %s", dest.name)
        return dest

    def backup_if_stale(self, max_age_hours: float = 24.0, reason: str = "startup") -> Path | None:
        newest = self._backups_newest_first()
        if newest and time.time() - newest[0].stat().st_mtime < max_age_hours * 3600:
            return None
        try:
            return self.backup(reason)
        except (OSError, sqlite3.Error):
            log.exception("Database backup failed")
            return None

    # ---- schema
    @property
    def version(self) -> int:
        with self._lock:
            return self._conn.execute("PRAGMA user_version").fetchone()[0]

    def migrate(self) -> int:
        """Apply pending migrations, each in its own transaction. Existing data is kept."""
        with self._lock:
            problems = validate_migrations()
            if problems:
                raise RuntimeError("Invalid migration list: " + "; ".join(problems))
            current = self.version
            if current > len(MIGRATIONS):
                raise RuntimeError(f"Database schema v{current} is newer than this application supports "
                                   f"(v{len(MIGRATIONS)}). Update the application.")
            pending = range(current, len(MIGRATIONS))
            backup: Path | None = None
            if len(pending) and current > 0:
                backup = self.backup(f"pre-migration-v{current}")       # safety net before touching real data
            for i in pending:
                log.info("Applying database migration %d", i + 1)
                try:
                    self._conn.executescript("BEGIN;" + MIGRATIONS[i] + f"PRAGMA user_version={i + 1};COMMIT;")
                except sqlite3.Error:
                    if self._conn.in_transaction:
                        self._conn.rollback()
                    log.error("Migration %d failed and was rolled back%s", i + 1,
                              f"; pre-migration backup: {backup.name}" if backup else "")
                    raise
            if len(pending):
                self._verify_after_migration(backup)
            return self.version

    def _verify_after_migration(self, backup: Path | None) -> None:
        ok = self._quick_check(self._conn) and not self._conn.execute("PRAGMA foreign_key_check").fetchall()
        if ok:
            return
        msg = "Database failed verification after migration"
        log.critical("%s%s", msg, f"; pre-migration backup kept as {backup}" if backup else "")
        raise RuntimeError(msg + (f" (backup: {backup.name})" if backup else ""))

    # ---- statements
    @contextlib.contextmanager
    def transaction(self) -> Iterator[None]:
        """All-or-nothing group of statements. Nested use joins the outer transaction."""
        with self._lock:
            outer = self._tx_depth == 0
            if outer and not self._conn.in_transaction:
                self._conn.execute("BEGIN IMMEDIATE")           # take the write lock up front
            self._tx_depth += 1
            try:
                yield
            except BaseException:
                self._tx_depth -= 1
                if outer and self._conn.in_transaction:
                    self._conn.rollback()
                raise
            else:
                self._tx_depth -= 1
                if outer and self._conn.in_transaction:
                    self._conn.commit()

    def _run(self, sql: str, params: Iterable[Any]) -> sqlite3.Cursor:
        try:
            cur = self._conn.execute(sql, tuple(params))
            if self._tx_depth == 0:
                self._conn.commit()
            return cur
        except sqlite3.Error:
            if self._tx_depth == 0 and self._conn.in_transaction:
                self._conn.rollback()                           # never leave a half-finished implicit transaction
            raise

    def execute(self, sql: str, params: Iterable[Any] = ()) -> int:
        with self._lock:
            return self._run(sql, params).lastrowid or 0

    def execute_count(self, sql: str, params: Iterable[Any] = ()) -> int:
        """Like ``execute`` but returns the number of rows changed."""
        with self._lock:
            return max(self._run(sql, params).rowcount, 0)

    def query(self, sql: str, params: Iterable[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, tuple(params)).fetchall()

    def integrity_ok(self) -> bool:
        with self._lock:
            return self._quick_check(self._conn)

    def close(self) -> None:
        with self._lock:
            try:
                if self._conn.in_transaction:
                    self._conn.rollback()
                self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except sqlite3.Error:
                pass
            self._conn.close()
