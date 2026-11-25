# Phase 9 Verification Report (fixes)

Date: 2026-11-25. Scope: audit findings F1, F2, F3, F6, F7, F8, F9.

| ID | Status | Change | Verification |
|---|---|---|---|
| F1 | FIXED (logic TESTED, GUI NOT TESTED) | `BasePage.run_task(on_cancel=...)`; routing in Qt-free `services/task_dispatch.py`; flasher re-enables Start and finishes the session on cancel | `test_every_final_status_reaches_exactly_one_callback`, `test_cancel_of_queued_task_is_final_and_dispatched` |
| F2 | FIXED (logic TESTED, GUI NOT TESTED) | Bundle creator `_cancelled` re-enables Create | same tests; manual cancel test needed |
| F3 | FIXED (TESTED) | Startup reconciliation: hardware sessions left RUNNING -> `REQUIRES_INSPECTION`, simulations -> `INTERRUPTED`; activity entry written; cancelling a *hardware* flash also records `REQUIRES_INSPECTION` | `test_interrupted_sessions_are_marked_not_left_running`, `test_bootstrap_reconciles_after_simulated_crash` |
| F6 | FIXED (NOT TESTED, needs Qt) | Dashboard re-renders cards only when the device/info/error signature changes; history refresh only on task completion | Manual: watch dashboard with a device attached for flicker |
| F7 | FIXED (TESTED) | `Task.internal` flag (hidden from Task Manager, persisted only on failure); finished tasks capped at 200 in memory | `test_internal_tasks_*`, `test_finished_tasks_are_capped_*` |
| F8 | FIXED (TESTED) | `-s <serial>` masked in debug command log (`utils/masking.py`, re-exported by `core.devices.models`) | `test_serial_masked_in_logged_command` |
| F9 | FIXED (NOT TESTED, needs Qt) | Preset selection applied by the parse success callback; no per-load signal connection | Manual: load a preset repeatedly |

Test suite: 113 passed (106 existing + 7 new). Layering check: no violations.

## Known limitations
- No GUI test harness yet (PySide6 not available in the sandbox): F1/F2/F6/F9 UI wiring must be confirmed by running the app.
- A hardware session can only be marked REQUIRES_INSPECTION; the application cannot determine the real device state itself.
- F4 (license), F5, F10-F14 remain open (Phase 12/14).
