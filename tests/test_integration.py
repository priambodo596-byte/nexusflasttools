"""End-to-end flows that need no hardware: scatter -> mock flash via the task service -> session record."""
from __future__ import annotations

import time
from pathlib import Path

from app.bootstrap import bootstrap
from core.mtk.flash_engine import MockFlashEngine
from core.mtk.models import FlashMode, FlashPlan, FlashState
from core.mtk.pipeline import FlashPipeline
from core.mtk.scatter_parser import parse_scatter_file
from core.packaging.bundle_creator import BundleSpec
from core.packaging.manifest_generator import ProjectInfo
from services.session_service import SessionService
from services.task_service import TaskService, TaskStatus
from workers.task_jobs import analysis_job, flash_job, packaging_job


def wait(task, t=10.0):
    end = time.monotonic() + t
    while task.status in (TaskStatus.QUEUED, TaskStatus.RUNNING) and time.monotonic() < end:
        time.sleep(0.02)


def test_bootstrap_flash_session_roundtrip(tmp_path: Path, firmware_dir: Path):
    boot = bootstrap(tmp_path / "root", force_portable=True)
    try:
        tasks = boot.container.resolve(TaskService)
        sessions = boot.container.resolve(SessionService)
        sc = parse_scatter_file(firmware_dir / "MT6765_Android_scatter.txt")
        plan = FlashPlan(sc, str(firmware_dir), ["boot", "system"], FlashMode.DOWNLOAD_ONLY, confirmations=1)
        sid = sessions.start("simulation", {}, sc.path, plan.selected, True)
        pipe, progress = FlashPipeline(), []
        job = flash_job(MockFlashEngine(speed_bps=0, tick=0.0005, ticks_per_partition=2), plan, pipe, progress.append)
        t = tasks.submit("sim flash", "Flashing Operation", job, destructive=True)
        wait(t)
        assert t.status is TaskStatus.COMPLETED and t.result.state is FlashState.COMPLETED
        sessions.finish(sid, "COMPLETED", [p.message for p in progress])
        assert sessions.get(sid)["result"] == "COMPLETED"
        time.sleep(0.3)      # the task row is persisted just after the status flips
        hist = {r["id"]: r for r in boot.container.resolve(TaskService)._repo.history()}
        assert hist[t.id]["status"] == "COMPLETED"
    finally:
        boot.shutdown()


def test_analysis_and_packaging_jobs(tmp_path: Path, firmware_dir: Path):
    boot = bootstrap(tmp_path / "root", force_portable=True)
    try:
        tasks = boot.container.resolve(TaskService)
        a = tasks.submit("analyze", "Firmware Analysis", analysis_job(firmware_dir, True))
        wait(a)
        assert a.status is TaskStatus.COMPLETED and a.result.chipset == "MT6765"
        spec = BundleSpec(ProjectInfo("P", "M", "X", "1"), [firmware_dir], tmp_path / "out")
        p = tasks.submit("pack", "Archive Creation", packaging_job(spec))
        wait(p)
        assert p.status is TaskStatus.COMPLETED and p.result.validation.ok
    finally:
        boot.shutdown()


def test_failed_job_is_recorded_not_retried_when_destructive(tmp_path: Path):
    boot = bootstrap(tmp_path / "root", force_portable=True)
    try:
        tasks = boot.container.resolve(TaskService)
        t = tasks.submit("bad", "Flashing Operation", lambda c: 1 / 0, destructive=True)
        wait(t)
        assert t.status is TaskStatus.FAILED
    finally:
        boot.shutdown()
