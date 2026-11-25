"""Job functions submitted to TaskService (flash, packaging, analysis). Qt-free; run in worker threads."""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

from core.firmware.analyzer import FirmwareReport, analyze
from core.firmware.integrity import IntegrityReport, scan_folder
from core.mtk.flash_engine import BaseFlashEngine
from core.mtk.models import FlashPlan, FlashProgress, FlashState
from core.mtk.pipeline import FlashPipeline
from core.packaging.bundle_creator import BundleResult, BundleSpec, build_bundle
from services.task_service import TaskContext


def analysis_job(path: Path, hashes: bool) -> Callable[[TaskContext], FirmwareReport]:
    def job(ctx: TaskContext) -> FirmwareReport:
        ctx.log(f"Analyzing {path}")
        rep = analyze(path, hashes, ctx.cancel_event, lambda p, m: ctx.progress(p, m))
        ctx.log(f"Analysis finished: {len(rep.files)} files")
        return rep
    return job


def integrity_job(path: Path) -> Callable[[TaskContext], IntegrityReport]:
    def job(ctx: TaskContext) -> IntegrityReport:
        ctx.log(f"Integrity scan of {path}")
        rep = scan_folder(path, ctx.cancel_event, lambda p, m: ctx.progress(p, m))
        ctx.log("Integrity scan: " + ("OK" if rep.ok else "PROBLEMS FOUND"))
        return rep
    return job


def packaging_job(spec: BundleSpec) -> Callable[[TaskContext], BundleResult]:
    def job(ctx: TaskContext) -> BundleResult:
        ctx.log(f"Creating {spec.fmt} bundle in {spec.output_dir}")

        def on_prog(p) -> None:
            ctx.check()
            ctx.progress(p.percent, p.current_file)
        res = build_bundle(spec, on_prog, ctx.cancel_event)
        ctx.log(f"Bundle written: {res.path} (validation {'OK' if res.validation.ok else 'FAILED'})")
        return res
    return job


def flash_job(engine: BaseFlashEngine, plan: FlashPlan, pipeline: FlashPipeline,
              on_flash_progress: Callable[[FlashProgress], None]) -> Callable[[TaskContext], FlashProgress]:
    def job(ctx: TaskContext) -> FlashProgress:
        tag = "SIMULATION" if engine.is_simulation else "HARDWARE"
        ctx.log(f"Flash started via {engine.name} engine ({tag})")

        def cb(p: FlashProgress) -> None:
            ctx.progress(p.percent, p.message)
            on_flash_progress(p)

        final = engine.run(plan, cb, ctx.cancel_event, pipeline)
        ctx.log(f"Flash finished with state {final.state.value}")
        if final.state is FlashState.FAILED:
            from core.errors import NexusError
            raise NexusError("E1005", final.message)
        return final
    return job
