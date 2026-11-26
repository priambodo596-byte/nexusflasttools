"""Tests for core.mtk.hardware_engine using a FAKE backend. No device, no mtkclient.

STATUS: written in Phase 16, NOT RUN (code-only phase). These tests prove the orchestration rules only; they say
nothing about any real MediaTek device.
"""
from __future__ import annotations

import threading
from pathlib import Path

import pytest

from core.errors import NexusError
from core.mtk import mtk_adapter
from core.mtk.flash_engine import FlashRejected
from core.mtk.hardware_engine import BackendFlashEngine, MtkBackend
from core.mtk.interfaces import DAInterface, DeviceInterface, FlashOperationInterface, TransportInterface
from core.mtk.models import FlashMode, FlashState
from core.mtk.pipeline import FlashPipeline, StageStatus
from tests.test_flash_engine import make_plan


class _Calls(list):
    pass


class FakeTransport(TransportInterface):
    def __init__(self, calls: _Calls, connected: bool = True) -> None:
        self.calls, self.connected = calls, connected

    def open(self) -> None:
        self.calls.append("open")

    def close(self) -> None:
        self.calls.append("close")

    def is_connected(self) -> bool:
        return self.connected


class FakeDevice(DeviceInterface):
    def __init__(self, calls: _Calls, facts: dict[str, str]) -> None:
        self.calls, self.facts = calls, facts

    def identify(self) -> dict[str, str]:
        self.calls.append("identify")
        return self.facts


class FakeDA(DAInterface):
    def __init__(self, calls: _Calls) -> None:
        self.calls = calls

    def load(self, da_file: Path, auth_file: Path | None) -> None:
        self.calls.append("da.load")


class FakeFlash(FlashOperationInterface):
    def __init__(self, calls: _Calls, verify: bool = True, fail: bool = False,
                 cancel_after_first_chunk: threading.Event | None = None) -> None:
        self.calls, self.verify, self.fail, self.cancel_evt = calls, verify, fail, cancel_after_first_chunk

    def write_partition(self, name: str, image: Path, on_bytes) -> None:
        self.calls.append(f"write:{name}")
        size = image.stat().st_size
        on_bytes(size // 2)
        if self.cancel_evt is not None:
            self.cancel_evt.set()
        if self.fail:
            raise OSError("usb write error")
        on_bytes(size - size // 2)               # raises the engine's cancel exception when cancelled

    def verify_partition(self, name: str, image: Path) -> bool:
        self.calls.append(f"verify:{name}")
        return self.verify


def _setup(tmp_path: Path, firmware_dir: Path, *, chipset: str | None = "MT6765", connected: bool = True,
           verify: bool = True, fail: bool = False, cancel: threading.Event | None = None):
    calls = _Calls()
    facts = {} if chipset is None else {"chipset": chipset}
    created: list[int] = []

    def factory(plan):
        created.append(1)
        return MtkBackend(FakeTransport(calls, connected), FakeDevice(calls, facts), FakeDA(calls),
                          FakeFlash(calls, verify, fail, cancel))

    da = tmp_path / "da.bin"
    da.write_bytes(b"da")
    plan = make_plan(firmware_dir, ["boot"], da_file=str(da))
    return BackendFlashEngine(factory), plan, calls, created


def _run(engine, plan, cancel: threading.Event | None = None):
    seen = []
    pipeline = FlashPipeline()
    result = engine.run(plan, seen.append, cancel or threading.Event(), pipeline)
    return result, seen, pipeline


def test_happy_path_order_and_verified_completion(tmp_path, firmware_dir):
    engine, plan, calls, _ = _setup(tmp_path, firmware_dir)
    result, seen, pipeline = _run(engine, plan)
    assert result.state is FlashState.COMPLETED and result.simulated is False
    assert calls == ["open", "identify", "da.load", "write:boot", "verify:boot", "close"]
    assert result.bytes_written == result.total_bytes == 4096
    assert all(s.status is StageStatus.DONE for s in pipeline.stages)


@pytest.mark.parametrize("chipset", ["MT6580", "UNKNOWN", "", None])
def test_chipset_mismatch_or_unknown_writes_nothing(tmp_path, firmware_dir, chipset):
    engine, plan, calls, _ = _setup(tmp_path, firmware_dir, chipset=chipset)
    result, _, pipeline = _run(engine, plan)
    assert result.state is FlashState.FAILED
    assert "Nothing was written" in result.message
    assert not any(c.startswith(("write", "da.load", "verify")) for c in calls)
    assert calls[-1] == "close"                         # the connection is closed even on failure


def test_no_connection_after_open_fails(tmp_path, firmware_dir):
    engine, plan, calls, _ = _setup(tmp_path, firmware_dir, connected=False)
    result, _, _ = _run(engine, plan)
    assert result.state is FlashState.FAILED and "identify" not in calls and calls[-1] == "close"


def test_failed_verification_is_never_reported_as_success(tmp_path, firmware_dir):
    engine, plan, calls, _ = _setup(tmp_path, firmware_dir, verify=False)
    result, seen, pipeline = _run(engine, plan)
    assert result.state is FlashState.FAILED and "Verification FAILED" in result.message
    assert all(p.state is not FlashState.COMPLETED for p in seen)


def test_write_error_is_reported_with_partial_write_warning(tmp_path, firmware_dir):
    engine, plan, calls, _ = _setup(tmp_path, firmware_dir, fail=True)
    result, _, _ = _run(engine, plan)
    assert result.state is FlashState.FAILED
    assert "usb write error" in result.message and "partially written" in result.message
    assert "verify:boot" not in calls and calls[-1] == "close"


def test_cancel_during_write_is_reported_as_cancelled(tmp_path, firmware_dir):
    cancel = threading.Event()
    engine, plan, calls, _ = _setup(tmp_path, firmware_dir, cancel=cancel)
    result, _, _ = _run(engine, plan, cancel)
    assert result.state is FlashState.CANCELLED and "partially written" in result.message
    assert "verify:boot" not in calls and calls[-1] == "close"


def test_cancel_before_start_writes_nothing(tmp_path, firmware_dir):
    cancel = threading.Event()
    cancel.set()
    engine, plan, calls, created = _setup(tmp_path, firmware_dir)
    result, _, _ = _run(engine, plan, cancel)
    assert result.state is FlashState.CANCELLED and "Nothing was written" in result.message
    assert created == [] and calls == []


def test_format_all_is_rejected_before_any_backend_is_created(tmp_path, firmware_dir):
    engine, plan, calls, created = _setup(tmp_path, firmware_dir)
    plan.mode, plan.allow_format, plan.confirmations = FlashMode.FORMAT_ALL_DOWNLOAD, True, 2
    with pytest.raises(FlashRejected):
        engine.run(plan, lambda p: None, threading.Event())
    assert created == [] and calls == []


@pytest.mark.parametrize("da_file", ["", "does-not-exist.bin"])
def test_missing_da_file_is_rejected_before_any_backend_is_created(tmp_path, firmware_dir, da_file):
    engine, plan, calls, created = _setup(tmp_path, firmware_dir)
    plan.da_file = da_file
    with pytest.raises(FlashRejected):
        engine.run(plan, lambda p: None, threading.Event())
    assert created == []


def test_adapter_stays_locked_even_with_a_registered_factory(tmp_path, firmware_dir):
    engine, plan, calls, created = _setup(tmp_path, firmware_dir)
    mtk_adapter.register_backend_factory(engine._factory)
    try:
        ready, reasons = mtk_adapter.availability()
        assert not ready                                    # INTEGRATED is still False
        with pytest.raises(NexusError) as e:
            mtk_adapter.MTKFlashAdapter().run(plan, lambda p: None, threading.Event())
        assert e.value.code == "E3003" and created == []
    finally:
        mtk_adapter.register_backend_factory(None)
