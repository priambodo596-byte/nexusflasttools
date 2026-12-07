"""System Clone service (SC-03): runs acquisition / offline import as TaskService jobs and persists snapshots.

Snapshots are stored as a manifest in ``<data_dir>/clones/<snapshot_id>/`` plus metadata rows in the database.
Imported images are referenced, never copied, and are never deleted by this service.
"""
from __future__ import annotations

import hashlib
import logging
import shutil
from pathlib import Path

from core.android.adb_manager import AdbManager
from core.android.fastboot_manager import FastbootManager
from core.clone.acquisition import acquire_live_adb, acquire_live_fastboot, import_offline_folder
from core.clone.compare import SnapshotDiff, compare_snapshots
from core.clone.compat import analyze, plan_migration
from core.clone.imaging import hash_and_verify
from core.clone.manifest import CloneManifest, read_manifest, write_manifest
from core.clone.models import SystemSnapshot
from core.clone.package import export_package
from core.errors import NexusError
from database.repositories.clone_repo import CloneRepository
from services.task_service import Task, TaskService

log = logging.getLogger(__name__)
TASK_TYPE = "System Clone"


class CloneService:
    def __init__(self, repo: CloneRepository, tasks: TaskService, clones_dir: Path,
                 adb: AdbManager, fastboot: FastbootManager) -> None:
        self.repo, self.tasks, self.clones_dir = repo, tasks, Path(clones_dir)
        self.adb, self.fastboot = adb, fastboot

    # ---- synchronous jobs: call these from a task (TaskService worker or BasePage.run_task); each returns the snapshot
    def acquire_adb(self, serial: str, ctx=None, label: str = "") -> SystemSnapshot:
        return self._save(acquire_live_adb(self.adb, serial, ctx, label))

    def acquire_fastboot(self, serial: str, ctx=None, label: str = "") -> SystemSnapshot:
        return self._save(acquire_live_fastboot(self.fastboot, serial, ctx, label))

    def import_folder(self, folder: Path, ctx=None, label: str = "") -> SystemSnapshot:
        return self._save(import_offline_folder(Path(folder), ctx, label))

    def verify(self, snapshot_id: str, ctx=None):
        """Hash the snapshot's referenced images, update integrity status and re-save. Returns (snapshot, report)."""
        snap = self.load(snapshot_id)
        report = hash_and_verify(snap, ctx=ctx)
        self._save(snap)
        return snap, report

    def plan(self, source_id: str, target_id: str):
        """Compare two stored snapshots (target = the device to migrate to) and save the resulting plan.

        Returns (verdict, plan). Nothing is executed on any device.
        """
        if source_id == target_id:
            raise NexusError("E1002", "Source and target must be different snapshots.")
        source, target = self.load(source_id), self.load(target_id)
        verdict = analyze(source, target.device, target.partitions)
        plan = plan_migration(source, verdict)
        self.repo.save_plan(source_id, {"snapshot_id": target_id, "model": target.device.model,
                                        "chipset": target.device.chipset}, verdict.level.value, plan.to_dict())
        return verdict, plan

    def compare(self, left_id: str, right_id: str) -> SnapshotDiff:
        if left_id == right_id:
            raise NexusError("E1002", "Choose two different snapshots to compare.")
        return compare_snapshots(self.load(left_id), self.load(right_id))

    def export(self, snapshot_id: str, output_dir: Path, target_id: str = "", include_images: bool = True,
               ctx=None, overwrite: bool = False):
        """Export a migration package (.nfb). With ``target_id`` the compatibility plan and comparison are included.

        Returns the ``BundleResult`` (path, progress, validation report). Nothing is written to any device.
        """
        snap = self.load(snapshot_id)
        plan = diff = None
        if target_id:
            _verdict, plan = self.plan(snapshot_id, target_id)
            diff = self.compare(snapshot_id, target_id)
        return export_package(snap, Path(output_dir), plan, diff, include_images, ctx, overwrite)

    # ---- jobs (all read-only toward devices)
    def start_live_adb(self, serial: str, label: str = "", on_done=None) -> Task:
        return self.tasks.submit("System Clone: read device (ADB)", TASK_TYPE,
                                 lambda ctx: self._save(acquire_live_adb(self.adb, serial, ctx, label)),
                                 timeout=120, on_done=on_done)

    def start_live_fastboot(self, serial: str, label: str = "", on_done=None) -> Task:
        return self.tasks.submit("System Clone: read device (fastboot)", TASK_TYPE,
                                 lambda ctx: self._save(acquire_live_fastboot(self.fastboot, serial, ctx, label)),
                                 timeout=180, on_done=on_done)

    def start_offline_import(self, folder: Path, label: str = "", on_done=None) -> Task:
        folder = Path(folder)
        return self.tasks.submit("System Clone: import offline folder", TASK_TYPE,
                                 lambda ctx: self._save(import_offline_folder(folder, ctx, label)),
                                 timeout=600, on_done=on_done)

    def start_verify(self, snapshot_id: str, on_done=None) -> Task:
        """Hash the snapshot's referenced images, update integrity status and re-save the snapshot."""
        def job(ctx):
            snap = self.load(snapshot_id)
            report = hash_and_verify(snap, ctx=ctx)
            self._save(snap)
            return report
        return self.tasks.submit("System Clone: verify image integrity", TASK_TYPE, job,
                                 timeout=3600, on_done=on_done)

    # ---- persistence
    def _save(self, snap: SystemSnapshot) -> SystemSnapshot:
        folder = self.clones_dir / snap.snapshot_id
        manifest_path = write_manifest(CloneManifest(snapshot=snap), folder)
        digest = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
        self.repo.save_snapshot(snap, str(folder), digest)
        log.info("Snapshot %s saved (%d partitions)", snap.snapshot_id[:8], len(snap.partitions),
                 extra={"tag": "CLONE"})
        return snap

    def list_snapshots(self):
        return self.repo.list_snapshots()

    def load(self, snapshot_id: str) -> SystemSnapshot:
        """Load a snapshot from its manifest file (the source of truth); the database row only locates it."""
        row = self.repo.get_snapshot(snapshot_id)
        if row is None:
            raise NexusError("E1004", "Snapshot not found.")
        manifest = read_manifest(Path(row["folder"]))
        recorded = row["manifest_sha256"]
        actual = hashlib.sha256((Path(row["folder"]) / "clone_manifest.json").read_bytes()).hexdigest()
        if recorded and recorded != actual:
            manifest.snapshot.warnings.append("Manifest was modified after it was saved (checksum differs).")
        return manifest.snapshot

    def delete(self, snapshot_id: str) -> bool:
        """Remove the database rows and the snapshot's own manifest folder. Referenced image files stay untouched."""
        row = self.repo.get_snapshot(snapshot_id)
        if row is None:
            return False
        folder = Path(row["folder"]).resolve() if row["folder"] else None
        removed = self.repo.delete_snapshot(snapshot_id)
        if folder is not None and folder.parent == self.clones_dir.resolve() and folder.is_dir():
            shutil.rmtree(folder, ignore_errors=True)
        return removed
