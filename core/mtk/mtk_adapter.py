"""Hardware adapter for MediaTek (mtkclient). INTEGRATION PENDING: no real backend exists, so this never talks to a device.

Status (Phase 16)
-----------------
* ``core.mtk.hardware_engine.BackendFlashEngine`` implements the orchestration (detect, chipset check, DA, write,
  verify, cancel) on top of the interfaces in ``core.mtk.interfaces``. It is tested with a fake backend only.
* What is still missing is a backend that implements those interfaces with mtkclient. It must be written and
  verified on real hardware by someone who has the device; it is deliberately NOT guessed here.

Integration guide
-----------------
1. Install the optional dependency: ``pip install mtkclient`` (see its own README for drivers/libusb).
2. Implement TransportInterface / DeviceInterface / DAInterface / FlashOperationInterface from
   ``core.mtk.interfaces`` on top of mtkclient (read the contracts in that module: ``identify()`` must report the
   chipset, ``on_bytes`` is a delta, ``verify_partition`` must read back from the device).
3. Provide a ``BackendFactory`` (``plan -> MtkBackend``) and register it with ``register_backend_factory``.
4. Verify on real hardware, then flip ``INTEGRATED`` to True. Until then ``availability()`` keeps the adapter locked
   and the UI keeps the Start button disabled in Hardware mode.
"""
from __future__ import annotations

import importlib.util
import threading

from core.errors import NexusError
from core.mtk.flash_engine import BaseFlashEngine, ProgressCallback
from core.mtk.hardware_engine import BackendFactory, BackendFlashEngine
from core.mtk.models import FlashPlan
from core.mtk.pipeline import FlashPipeline

INTEGRATED = False                 # flip only after a real backend was verified on hardware
_backend_factory: BackendFactory | None = None


def register_backend_factory(factory: BackendFactory | None) -> None:
    """Install (or clear, with None) the mtkclient-backed backend factory."""
    global _backend_factory
    _backend_factory = factory


def availability() -> tuple[bool, list[str]]:
    """Return (ready, reasons-not-ready)."""
    reasons: list[str] = []
    if importlib.util.find_spec("mtkclient") is None:
        reasons.append("mtkclient is not installed.")
    if _backend_factory is None:
        reasons.append("No mtkclient backend is implemented/registered yet.")
    if not INTEGRATED:
        reasons.append("The mtkclient adapter is not integrated/verified on hardware yet.")
    return (not reasons, reasons)


class MTKFlashAdapter(BaseFlashEngine):
    name = "mtkclient"
    is_simulation = False

    def _execute(self, plan: FlashPlan, on_progress: ProgressCallback, cancel: threading.Event,
                 pipeline: FlashPipeline):
        ready, reasons = availability()
        if not ready or _backend_factory is None:
            detail = " ".join(reasons) or "adapter not implemented"
            pipeline.start("Device Detection")
            pipeline.fail("Device Detection", detail)
            raise NexusError("E3003", detail)
        return BackendFlashEngine(_backend_factory)._execute(plan, on_progress, cancel, pipeline)
