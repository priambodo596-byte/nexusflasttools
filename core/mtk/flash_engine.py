"""Flash engines: shared safety validation, a full simulator, and the hardware adapter contract."""
from __future__ import annotations

import logging
import threading
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Callable

from core.errors import NexusError
from core.mtk.models import FlashMode, FlashPlan, FlashProgress, FlashState, ScatterFile
from core.mtk.pipeline import FlashPipeline
from core.safety import risk_level
from utils.file_utils import safe_child_path

log = logging.getLogger(__name__)

ProgressCallback = Callable[[FlashProgress], None]


class FlashRejected(NexusError):
    """Plan failed safety validation; nothing was sent anywhere."""

    def __init__(self, violations: list[str], code: str = "E3002") -> None:
        super().__init__(code, "; ".join(violations))
        self.violations = violations


def validate_plan(plan: FlashPlan) -> list[str]:
    """Return every safety violation (empty list = allowed). Pure function, no I/O except stat()."""
    problems: list[str] = []
    if not plan.selected:
        problems.append("No partitions selected.")
    by_name = {p.name: p for p in plan.scatter.partitions}
    fw = Path(plan.firmware_dir)
    for name in plan.selected:
        p = by_name.get(name)
        if p is None:
            problems.append(f"'{name}' is not in the scatter file.")
            continue
        level = risk_level(name)
        if level == "critical":
            problems.append(f"'{name}' is a protected partition (identity/security data) and cannot be written.")
        elif level == "high" and not plan.high_risk_confirmed:
            problems.append(f"'{name}' is high risk and needs explicit high-risk confirmation.")
        image: Path | None = None
        if not p.file_name or p.file_name.upper() == "NONE":
            problems.append(f"'{name}' has no image file in the scatter.")
        else:
            image = safe_child_path(fw, p.file_name)       # the scatter is untrusted: stay inside the firmware folder
            if image is None:
                problems.append(f"Image path '{p.file_name}' for '{name}' is outside the firmware folder.")
            elif not image.is_file():
                problems.append(f"Image '{p.file_name}' for '{name}' is missing.")
                image = None
        if p.size is None or p.linear_start is None:
            problems.append(f"'{name}' has an invalid address/size.")
        elif image is not None and image.stat().st_size > p.size > 0:
            problems.append(f"Image '{p.file_name}' is larger than partition '{name}'.")
    if plan.scatter.errors:
        problems.append(f"Scatter file has {len(plan.scatter.errors)} error(s); fix them first.")
    if plan.mode is FlashMode.FORMAT_ALL_DOWNLOAD:
        if not plan.allow_format:
            problems.append("Format All is disabled; enable it explicitly first.")
        if plan.confirmations < 2:
            problems.append("Format All needs two separate confirmations.")
    elif plan.mode is FlashMode.FIRMWARE_UPGRADE and plan.confirmations < 1:
        problems.append("Firmware Upgrade needs explicit confirmation.")
    elif plan.mode is FlashMode.DOWNLOAD_ONLY and plan.confirmations < 1:
        problems.append("The operation needs explicit confirmation.")
    return problems


class BaseFlashEngine(ABC):
    """Template: validate -> run. Subclasses implement `_execute`."""

    is_simulation = False
    name = "base"

    def run(self, plan: FlashPlan, on_progress: ProgressCallback, cancel: threading.Event,
            pipeline: FlashPipeline | None = None) -> FlashProgress:
        pipeline = pipeline or FlashPipeline()
        pipeline.start("Firmware Validation")
        problems = validate_plan(plan)
        if problems:
            pipeline.fail("Firmware Validation", "; ".join(problems))
            raise FlashRejected(problems)
        pipeline.finish("Firmware Validation")
        return self._execute(plan, on_progress, cancel, pipeline)

    @abstractmethod
    def _execute(self, plan: FlashPlan, on_progress: ProgressCallback, cancel: threading.Event,
                 pipeline: FlashPipeline) -> FlashProgress: ...


class MockFlashEngine(BaseFlashEngine):
    """Simulator. Writes nothing and talks to no device; every progress message is labelled MOCK."""

    is_simulation = True
    name = "mock"

    def __init__(self, speed_bps: float = 40 * 1024 * 1024, tick: float = 0.05, ticks_per_partition: int = 20,
                 fail_at: str | None = None, timeout_at: str | None = None,
                 disconnect_at: str | None = None) -> None:
        self.speed_bps, self.tick, self.ticks = speed_bps, tick, max(1, ticks_per_partition)
        self.fail_at, self.timeout_at, self.disconnect_at = fail_at, timeout_at, disconnect_at

    def _execute(self, plan: FlashPlan, on_progress: ProgressCallback, cancel: threading.Event,
                 pipeline: FlashPipeline) -> FlashProgress:
        fw = Path(plan.firmware_dir)
        by_name = {p.name: p for p in plan.scatter.partitions}

        def image_size(part: str) -> int:
            target = safe_child_path(fw, by_name[part].file_name)
            if target is None:
                raise FlashRejected([f"Image path for '{part}' is outside the firmware folder."])
            return target.stat().st_size

        sizes = {n: image_size(n) for n in plan.selected}
        total = sum(sizes.values())
        prog = FlashProgress(total_bytes=total, simulated=True, connected=True)

        def emit(state: FlashState, msg: str, **kw: object) -> None:
            prog.state, prog.message = state, f"[MOCK] {msg}"
            for k, v in kw.items():
                setattr(prog, k, v)
            on_progress(FlashProgress(**prog.__dict__))

        def abort(state: FlashState, stage: str, msg: str) -> FlashProgress:
            pipeline.fail(stage, msg)
            emit(state, msg, operation="Stopped")
            return prog

        try:
            for stage, state, msg in (
                ("Device Detection", FlashState.INITIALIZING, "Simulated device detected"),
                ("Partition Analysis", FlashState.INITIALIZING, "Partition table analysed"),
                ("Compatibility Check", FlashState.CONNECTING, "Compatibility not verified against real hardware"),
                ("DA Initialization", FlashState.AUTHENTICATING, "Simulated DA handshake"),
            ):
                if cancel.is_set():
                    return abort(FlashState.CANCELLED, stage, "Cancelled by user")
                pipeline.start(stage)
                emit(state, msg, operation=stage)
                time.sleep(self.tick)
                pipeline.finish(stage)

            pipeline.start("Flash Operation")
            start, written = time.monotonic(), 0
            for name in plan.selected:
                size = sizes[name]
                step = max(1, size // self.ticks)
                done = 0
                emit(FlashState.WRITING_PARTITION, f"Writing {name}", operation="Writing", partition=name)
                while done < size:
                    if cancel.is_set():
                        return abort(FlashState.CANCELLED, "Flash Operation", "Cancelled by user")
                    if self.disconnect_at == name and done >= size // 2:
                        prog.connected = False
                        return abort(FlashState.FAILED, "Flash Operation", f"Device disconnected while writing {name}")
                    if self.timeout_at == name and done >= size // 2:
                        return abort(FlashState.FAILED, "Flash Operation", f"Timeout while writing {name}")
                    if self.fail_at == name and done >= size // 2:
                        return abort(FlashState.FAILED, "Flash Operation", f"Simulated write failure on {name}")
                    chunk = min(step, size - done)
                    time.sleep(max(self.tick, chunk / self.speed_bps) if self.speed_bps else self.tick)
                    done += chunk
                    written += chunk
                    elapsed = max(time.monotonic() - start, 1e-6)
                    speed = written / elapsed
                    pipeline.update("Flash Operation", 100.0 * written / total if total else 100.0)
                    emit(FlashState.WRITING_PARTITION, f"Writing {name}", operation="Writing", partition=name,
                         bytes_written=written, speed_bps=speed,
                         eta_seconds=(total - written) / speed if speed else None,
                         percent=100.0 * written / total if total else 100.0)
            pipeline.finish("Flash Operation")

            pipeline.start("Integrity Verification")
            for name in plan.selected:
                if cancel.is_set():
                    return abort(FlashState.CANCELLED, "Integrity Verification", "Cancelled by user")
                emit(FlashState.VERIFYING, f"Verifying {name}", operation="Verifying", partition=name)
                time.sleep(self.tick)
            pipeline.finish("Integrity Verification")
            pipeline.start("Operation Completed")
            pipeline.finish("Operation Completed")
            emit(FlashState.COMPLETED, "Simulation completed (nothing was written to any device)",
                 operation="Completed", percent=100.0, bytes_written=total, eta_seconds=0.0)
            return prog
        except Exception as exc:
            log.exception("Mock engine crashed")
            pipeline.fail("Flash Operation", str(exc))
            emit(FlashState.FAILED, f"Internal error: {exc}")
            raise
