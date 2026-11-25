"""Phase 1 tests: settings, logging, event bus, DI container, errors, navigation, bootstrap."""
from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from app.bootstrap import bootstrap
from app.dependency_container import DependencyContainer
from app.event_bus import EventBus
from config.settings import AppSettings, SettingsManager, resolve_paths
from core.errors import ERROR_CATALOG, NexusError
from services.logging_service import add_sink, remove_sink, reset_operation_id, set_operation_id, setup_logging
from ui.navigation import NAV_ITEMS, get_item


# ---- settings -------------------------------------------------------------
def test_defaults_are_safe():
    s = AppSettings()
    assert s.theme == "dark"
    assert s.operation_mode == "simulation"
    assert s.validate() == []


def test_load_missing_file_gives_defaults(tmp_path: Path):
    m = SettingsManager(tmp_path / "settings.json")
    assert m.load().operation_mode == "simulation"


def test_save_and_reload_roundtrip(tmp_path: Path):
    m = SettingsManager(tmp_path / "cfg" / "settings.json")
    m.load()
    m.settings.theme = "light"
    m.save()
    m2 = SettingsManager(m.path)
    assert m2.load().theme == "light"
    assert not list(m.path.parent.glob(".settings-*.tmp"))


def test_invalid_values_fall_back_with_warnings(tmp_path: Path):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"theme": "neon", "operation_mode": "hardware_yolo",
                             "device_poll_interval_ms": 5, "bogus": 1}))
    s = SettingsManager(p).load()
    assert s.theme == "dark" and s.operation_mode == "simulation"
    assert s.device_poll_interval_ms == 2000
    assert any("bogus" in w for w in s.warnings)
    assert len(s.warnings) >= 4


def test_corrupt_file_is_backed_up_not_crashing(tmp_path: Path):
    p = tmp_path / "settings.json"
    p.write_text("{not json")
    s = SettingsManager(p).load()
    assert s.theme == "dark"
    assert any("unreadable" in w for w in s.warnings)
    assert p.with_suffix(".json.corrupt").exists()


def test_bool_not_accepted_as_poll_interval():
    s = AppSettings(device_poll_interval_ms=True)  # type: ignore[arg-type]
    assert s.validate()


def test_portable_paths(tmp_path: Path):
    paths = resolve_paths(tmp_path, force_portable=True)
    assert paths.portable and paths.logs_dir == tmp_path / "data" / "logs"
    (tmp_path / "portable.flag").touch()
    assert resolve_paths(tmp_path).portable


# ---- logging --------------------------------------------------------------
def test_logging_file_format_and_operation_id(tmp_path: Path):
    path = setup_logging(tmp_path, "DEBUG")
    token = set_operation_id("OP-42")
    try:
        logging.getLogger("core.firmware").warning("Protected partition detected.", extra={"tag": "SAFETY"})
    finally:
        reset_operation_id(token)
    for h in logging.getLogger().handlers:
        h.flush()
    text = path.read_text(encoding="utf-8")
    assert "[WARNING] [SAFETY] [OP-42] Protected partition detected." in text


def test_sink_receives_records_and_can_be_removed(tmp_path: Path):
    setup_logging(tmp_path, "INFO")
    got: list[tuple[int, str]] = []
    h = add_sink(lambda lvl, msg: got.append((lvl, msg)))
    logging.getLogger("x.device").error("boom")
    remove_sink(h)
    logging.getLogger("x.device").error("after")
    assert len(got) == 1 and "boom" in got[0][1] and got[0][0] == logging.ERROR


def test_setup_logging_is_idempotent(tmp_path: Path):
    setup_logging(tmp_path)
    setup_logging(tmp_path)
    nexus = [h for h in logging.getLogger().handlers if getattr(h, "_nexus", False)]
    assert len(nexus) == 2  # one file + one stream


# ---- event bus ------------------------------------------------------------
def test_event_bus_publish_unsubscribe_and_handler_failure(caplog):
    bus = EventBus()
    seen: list[int] = []
    unsub = bus.subscribe("t", seen.append)
    bus.subscribe("t", lambda _p: 1 / 0)
    assert bus.publish("t", 1) == 2
    assert seen == [1]
    assert "Event handler failed" in caplog.text  # error is logged, not hidden
    unsub()
    bus.publish("t", 2)
    assert seen == [1]


# ---- container ------------------------------------------------------------
def test_container_instance_factory_and_missing():
    c = DependencyContainer()
    c.register_instance(int, 5)
    calls = []
    c.register_factory(str, lambda: calls.append(1) or "x")
    assert c.resolve(int) == 5
    assert c.resolve(str) == "x" and c.resolve(str) == "x" and len(calls) == 1
    with pytest.raises(KeyError):
        c.resolve(float)


# ---- errors ---------------------------------------------------------------
def test_error_catalog_has_spec_codes():
    for code in ("E1001", "E1002", "E1003", "E1004", "E1005", "E1006", "E1007"):
        assert code in ERROR_CATALOG


def test_nexus_error_unknown_code_maps_to_generic():
    e = NexusError("E1002", "line 3")
    assert e.code == "E1002" and "line 3" in str(e) and e.user_message
    assert NexusError("E0000").code == "E9000"


# ---- navigation -----------------------------------------------------------
def test_navigation_keys_unique_and_dashboard_first():
    keys = [i.key for i in NAV_ITEMS]
    assert len(keys) == len(set(keys)) and keys[0] == "dashboard"
    assert get_item("settings").bottom
    with pytest.raises(KeyError):
        get_item("nope")


# ---- bootstrap ------------------------------------------------------------
def test_bootstrap_creates_dirs_and_registers_services(tmp_path: Path):
    from app.runtime_check import RuntimeReport

    res = bootstrap(tmp_path, force_portable=True)
    assert res.paths.logs_dir.is_dir() and res.log_file.exists()
    assert isinstance(res.container.resolve(EventBus), EventBus)
    assert isinstance(res.container.resolve(RuntimeReport), RuntimeReport)
    assert res.runtime.python_ok
