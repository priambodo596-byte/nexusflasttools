"""Hardware adapter for MediaTek (mtkclient). INTEGRATION PENDING: this adapter never talks to a device.

Integration guide
-----------------
1. Install the optional dependency: ``pip install mtkclient`` (see its own README for drivers/libusb).
2. Implement TransportInterface / DeviceInterface / DAInterface / FlashOperationInterface from
   ``core.mtk.interfaces`` on top of mtkclient and verify on real hardware.
3. Replace ``_execute`` below with: identify device -> check DA/AUTH compatibility with the reported chipset
   -> write each selected partition with byte-accurate progress -> verify -> report.
4. Flip ``INTEGRATED`` to True only after step 3 has been verified on hardware.
"""
from __future__ import annotations

import importlib.util
import threading

from core.errors import NexusError
from core.mtk.flash_engine import BaseFlashEngine, ProgressCallback
from core.mtk.models import FlashPlan
from core.mtk.pipeline import FlashPipeline

INTEGRATED = False


def availability() -> tuple[bool, list[str]]:
    """Return (ready, reasons-not-ready)."""
    reasons: list[str] = []
    if importlib.util.find_spec("mtkclient") is None:
        reasons.append("mtkclient is not installed.")
    if not INTEGRATED:
        reasons.append("The mtkclient adapter is not integrated/verified yet.")
    return (not reasons, reasons)


class MTKFlashAdapter(BaseFlashEngine):
    name = "mtkclient"
    is_simulation = False

    def _execute(self, plan: FlashPlan, on_progress: ProgressCallback, cancel: threading.Event,
                 pipeline: FlashPipeline):
        ready, reasons = availability()
        detail = " ".join(reasons) or "adapter not implemented"
        pipeline.start("Device Detection")
        pipeline.fail("Device Detection", detail)
        raise NexusError("E3003", detail)
