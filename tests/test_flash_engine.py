from __future__ import annotations

import threading
from pathlib import Path

import pytest

from core.mtk.flash_engine import FlashRejected, MockFlashEngine, validate_plan
from core.mtk.models import FlashMode, FlashPlan, FlashState
from core.mtk.mtk_adapter import MTKFlashAdapter, availability
from core.mtk.pipeline import FlashPipeline, StageStatus
from core.mtk.scatter_parser import parse_scatter_file
from core.errors import NexusError


def make_plan(fw: Path, selected, **kw) -> FlashPlan:
    sc = parse_scatter_file(fw / "MT6765_Android_scatter.txt")
    return FlashPlan(sc, str(fw), list(selected), kw.pop("mode", FlashMode.DOWNLOAD_ONLY),
                     confirmations=kw.pop("confirmations", 1), **kw)


def fast_engine(**kw) -> MockFlashEngine:
    return MockFlashEngine(speed_bps=0, tick=0.0005, ticks_per_partition=2, **kw)


def run(engine, plan, cancel=None):
    events = []
    pipe = FlashPipeline()
    final = engine.run(plan, events.append, cancel or threading.Event(), pipe)
    return final, events, pipe


def test_mock_success(firmware_dir):
    final, events, pipe = run(fast_engine(), make_plan(firmware_dir, ["boot", "system"]))
    assert final.state is FlashState.COMPLETED and final.simulated
    assert final.bytes_written == final.total_bytes == 4096 + 8192
    assert all(s.status is StageStatus.DONE for s in pipe.snapshot())
    assert all(e.message.startswith("[MOCK]") for e in events)
    assert max(e.percent for e in events) == 100.0


def test_mock_failure(firmware_dir):
    final, events, pipe = run(fast_engine(fail_at="system"), make_plan(firmware_dir, ["boot", "system"]))
    assert final.state is FlashState.FAILED
    stages = {s.name: s for s in pipe.snapshot()}
    assert stages["Flash Operation"].status is StageStatus.FAILED
    assert stages["Operation Completed"].status is StageStatus.SKIPPED


def test_mock_timeout_and_disconnect(firmware_dir):
    final, *_ = run(fast_engine(timeout_at="boot"), make_plan(firmware_dir, ["boot"]))
    assert final.state is FlashState.FAILED and "Timeout" in final.message
    final, *_ = run(fast_engine(disconnect_at="boot"), make_plan(firmware_dir, ["boot"]))
    assert final.state is FlashState.FAILED and "disconnected" in final.message and not final.connected


def test_cancellation(firmware_dir):
    cancel = threading.Event()
    cancel.set()
    final, *_ = run(fast_engine(), make_plan(firmware_dir, ["boot"]), cancel)
    assert final.state is FlashState.CANCELLED


def test_protected_partition_rejected(firmware_dir):
    with pytest.raises(FlashRejected) as e:
        run(fast_engine(), make_plan(firmware_dir, ["nvram", "boot"]))
    assert e.value.code == "E3002" and any("nvram" in v for v in e.value.violations)


def test_high_risk_needs_confirmation(firmware_dir):
    plan = make_plan(firmware_dir, ["preloader"])
    assert any("high risk" in p for p in validate_plan(plan))
    plan.high_risk_confirmed = True
    assert validate_plan(plan) == []


def test_format_all_needs_enable_and_two_confirmations(firmware_dir):
    plan = make_plan(firmware_dir, ["boot"], mode=FlashMode.FORMAT_ALL_DOWNLOAD, confirmations=1)
    msgs = validate_plan(plan)
    assert any("disabled" in m for m in msgs) and any("two" in m for m in msgs)
    plan.allow_format, plan.confirmations = True, 2
    assert validate_plan(plan) == []


def test_unconfirmed_and_empty_and_missing_image(firmware_dir):
    assert validate_plan(make_plan(firmware_dir, ["boot"], confirmations=0))
    assert validate_plan(make_plan(firmware_dir, []))
    (firmware_dir / "boot.img").unlink()
    assert any("missing" in m for m in validate_plan(make_plan(firmware_dir, ["boot"])))


def test_image_larger_than_partition(firmware_dir):
    (firmware_dir / "boot.img").write_bytes(b"\x00" * 0x200000)
    assert any("larger" in m for m in validate_plan(make_plan(firmware_dir, ["boot"])))


def test_hardware_adapter_never_claims_success(firmware_dir):
    ready, reasons = availability()
    assert not ready and reasons
    with pytest.raises(NexusError) as e:
        MTKFlashAdapter().run(make_plan(firmware_dir, ["boot"]), lambda p: None, threading.Event())
    assert e.value.code == "E3003"
