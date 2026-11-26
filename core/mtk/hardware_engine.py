"""Backend-driven hardware flash engine (orchestration only).

This module contains NO vendor code and never talks to a device by itself. It drives a ``MtkBackend`` (the four
interfaces in ``core.mtk.interfaces``) through the pipeline and enforces the safety rules around it:

* detect -> identify -> chipset/scatter match -> DA load -> write -> verify, in that order, stopping at the first failure;
* the chipset must be REPORTED by the device and must equal the scatter platform; anything unknown is a failure,
  never a guess;
* COMPLETED is only reported after every selected partition's verification returned True;
* cancellation is cooperative (checked between partitions and on every byte-progress callback). A cancel or failure
  while writing says plainly that the device may be partially written;
* "Format All" is rejected: this engine has no erase path.

STATUS: the orchestration is covered by tests with a fake backend. No real backend exists in this repository yet, so
nothing here has been verified on hardware.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from core.mtk.flash_engine import BaseFlashEngine, FlashRejected, ProgressCallback
from core.mtk.interfaces import DAInterface, DeviceInterface, FlashOperationInterface, TransportInterface
from core.mtk.models import FlashMode, FlashPlan, FlashProgress, FlashState
from core.mtk.pipeline import FlashPipeline
from utils.file_utils import safe_child_path

log = logging.getLogger(__name__)


class _Cancelled(Exception):
    """Raised from the byte-progress callback to abort a write cooperatively."""


@dataclass
class MtkBackend:
    transport: TransportInterface
    device: DeviceInterface
    da: DAInterface
    flash: FlashOperationInterface


BackendFactory = Callable[[FlashPlan], MtkBackend]


def _norm(text: str) -> str:
    return "".join(ch for ch in (text or "").upper() if ch.isalnum())


class BackendFlashEngine(BaseFlashEngine):
    name = "mtk-backend"
    is_simulation = False

    def __init__(self, factory: BackendFactory) -> None:
        self._factory = factory

    def _execute(self, plan: FlashPlan, on_progress: ProgressCallback, cancel: threading.Event,
                 pipeline: FlashPipeline) -> FlashProgress:
        def reject(msg: str) -> None:
            pipeline.start("Device Detection")
            pipeline.fail("Device Detection", msg)
            raise FlashRejected([msg])

        if plan.mode is FlashMode.FORMAT_ALL_DOWNLOAD:
            reject("Format All is not supported by the hardware engine (it has no erase path). "
                   "Use Download Only or Firmware Upgrade.")
        fw = Path(plan.firmware_dir)
        by_name = {p.name: p for p in plan.scatter.partitions}
        images: dict[str, Path] = {}
        for name in plan.selected:
            part = by_name.get(name)
            img = safe_child_path(fw, part.file_name) if part is not None else None
            if img is None or not img.is_file():
                reject(f"Image for '{name}' is missing or outside the firmware folder.")
            images[name] = img                                   # type: ignore[assignment]
        da_file = Path(plan.da_file) if plan.da_file else None
        if da_file is None or not da_file.is_file():
            reject("A Download Agent (DA) file is required for hardware flashing and was not found.")
        auth_file = Path(plan.auth_file) if plan.auth_file else None
        if auth_file is not None and not auth_file.is_file():
            reject("The selected AUTH file was not found.")

        sizes = {n: images[n].stat().st_size for n in plan.selected}
        total = sum(sizes.values())
        prog = FlashProgress(total_bytes=total, simulated=False)
        stage = "Device Detection"
        written = 0
        backend: MtkBackend | None = None

        def emit(state: FlashState, msg: str, **kw: object) -> None:
            prog.state, prog.message = state, msg
            for k, v in kw.items():
                setattr(prog, k, v)
            on_progress(FlashProgress(**prog.__dict__))

        def abort(state: FlashState, at: str, msg: str) -> FlashProgress:
            pipeline.fail(at, msg)
            emit(state, msg, operation="Stopped")
            return prog

        def cancelled_msg() -> str:
            if written > 0:
                return ("Cancelled by user while writing. The device may be partially written; inspect it "
                        "before rebooting or using it.")
            return "Cancelled by user. Nothing was written."

        try:
            if cancel.is_set():
                return abort(FlashState.CANCELLED, stage, cancelled_msg())
            pipeline.start(stage)
            emit(FlashState.INITIALIZING, "Opening device connection", operation=stage)
            backend = self._factory(plan)
            backend.transport.open()
            if not backend.transport.is_connected():
                return abort(FlashState.FAILED, stage, "No device connection after opening the transport.")
            prog.connected = True
            facts = backend.device.identify()
            pipeline.finish(stage)

            stage = "Partition Analysis"
            pipeline.start(stage)
            emit(FlashState.INITIALIZING, f"{len(images)} partition(s), {total} bytes to write", operation=stage)
            pipeline.finish(stage)

            stage = "Compatibility Check"
            pipeline.start(stage)
            reported = str(facts.get("chipset", ""))
            if not _norm(reported) or _norm(reported) == "UNKNOWN":
                return abort(FlashState.FAILED, stage,
                             "The device did not report its chipset, so compatibility cannot be verified. "
                             "Nothing was written.")
            if not _norm(plan.scatter.platform):
                return abort(FlashState.FAILED, stage,
                             "The scatter file has no platform, so compatibility cannot be verified. "
                             "Nothing was written.")
            if _norm(reported) != _norm(plan.scatter.platform):
                return abort(FlashState.FAILED, stage,
                             f"The scatter targets {plan.scatter.platform} but the device reports {reported}. "
                             "Nothing was written.")
            emit(FlashState.CONNECTING, f"Chipset {reported} matches the scatter platform", operation=stage)
            pipeline.finish(stage)

            stage = "DA Initialization"
            if cancel.is_set():
                return abort(FlashState.CANCELLED, stage, cancelled_msg())
            pipeline.start(stage)
            emit(FlashState.AUTHENTICATING, "Loading Download Agent", operation=stage)
            backend.da.load(da_file, auth_file)                  # type: ignore[arg-type]
            pipeline.finish(stage)

            stage = "Flash Operation"
            pipeline.start(stage)
            start = time.monotonic()
            for name in plan.selected:
                if cancel.is_set():
                    return abort(FlashState.CANCELLED, stage, cancelled_msg())
                emit(FlashState.WRITING_PARTITION, f"Writing {name}", operation="Writing", partition=name)

                def on_bytes(n: int, _name: str = name) -> None:
                    nonlocal written
                    if cancel.is_set():
                        raise _Cancelled()
                    written += max(0, int(n))
                    speed = written / max(time.monotonic() - start, 1e-6)
                    pct = min(100.0, 100.0 * written / total) if total else 100.0
                    pipeline.update(stage, pct)
                    emit(FlashState.WRITING_PARTITION, f"Writing {_name}", operation="Writing", partition=_name,
                         bytes_written=min(written, total), speed_bps=speed, percent=pct,
                         eta_seconds=max(0.0, (total - written) / speed) if speed else None)

                backend.flash.write_partition(name, images[name], on_bytes)
            pipeline.finish(stage)

            stage = "Integrity Verification"
            pipeline.start(stage)
            for name in plan.selected:
                if cancel.is_set():
                    return abort(FlashState.CANCELLED, stage, cancelled_msg())
                emit(FlashState.VERIFYING, f"Verifying {name}", operation="Verifying", partition=name)
                if not backend.flash.verify_partition(name, images[name]):
                    return abort(FlashState.FAILED, stage,
                                 f"Verification FAILED for '{name}'. The partition does not match the image; "
                                 "do not reboot the device into it.")
            pipeline.finish(stage)

            stage = "Operation Completed"
            pipeline.start(stage)
            pipeline.finish(stage)
            emit(FlashState.COMPLETED, "All selected partitions were written and verified by the backend.",
                 operation="Completed", percent=100.0, bytes_written=total, eta_seconds=0.0)
            return prog
        except _Cancelled:
            return abort(FlashState.CANCELLED, stage, cancelled_msg())
        except Exception as exc:                                  # noqa: BLE001 - any backend error ends the run
            log.exception("Hardware flash failed during %s", stage)
            msg = f"{stage} failed: {exc}"
            if stage == "Flash Operation" and written > 0:
                msg += " Partitions may be partially written; inspect the device before rebooting it."
            return abort(FlashState.FAILED, stage, msg)
        finally:
            if backend is not None:
                try:
                    backend.transport.close()
                except Exception:                                 # noqa: BLE001 - closing must never mask the result
                    log.exception("Closing the MediaTek transport failed")
