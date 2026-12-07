# SC-01 - Existing Architecture Audit & Integration Design (System Clone)

Status: DESIGN ONLY. No System Clone logic is implemented yet. No tests were run for this phase
(instruction: write code/folders first, test only after all work is finished).

## 1. Architecture as found in C:\flastools\flastools

| Layer | Location | Notes (read from source) |
|---|---|---|
| Bootstrap / DI | `app/bootstrap.py`, `app/dependency_container.py` | `bootstrap()` builds everything and registers instances with `c.register_instance(Type, obj)`; pages resolve via `UiContext._r(Type)`. |
| Event bus | `app/event_bus.py` | `EventBus`; topics e.g. `device.connected`, `devices.snapshot`, `TOPIC_TASK`. |
| Devices | `core/devices/` | `DeviceManager.scan()` -> `DeviceRegistry.update()` (diff + events); models `DeviceInfo`, `DeviceKind`, `DeviceState`, `Vendor`; `DeviceProfile`, `discovery.py`. |
| ADB / Fastboot | `core/android/` | `AdbManager`, `FastbootManager` (guarded by `ModeGuard`), `platform_tools.locate()`. |
| Firmware | `core/firmware/` | `analyzer.py`, `comparator.py`, `compatibility.py`, `integrity.py`, `metadata.py`. |
| MTK | `core/mtk/` | `scatter_parser`, `flash_engine`, `hardware_engine`, `pipeline`, `da_manager`, `mtk_adapter`, `interfaces`. |
| Packaging | `core/packaging/` | `bundle_creator`, `manifest_generator`, `archive_validator` (ZIP / .nfb). |
| Safety | `core/safety.py`, `core/errors.py` | `ModeGuard` (simulation vs hardware mode), `risk_level()`, `NexusError(code, detail)`. |
| Services | `services/` | `TaskService` (+`task_dispatch`), `SessionService`, `NotificationService`, `PluginService`, logging. |
| Workers | `workers/` | `DeviceMonitorThread` (QThread poll), `task_jobs`, update workers. |
| Database | `database/database.py`, `database/repositories/repos.py` | SQLite (WAL), append-only `MIGRATIONS` list (3 applied: base tables, `device_profiles`, `compatibility_results`), auto-backup before migration. |
| UI | `ui/main_window.py`, `ui/navigation.py`, `ui/pages/*`, `ui/components/*` | FluentWindow; pages registered in `PAGES` dict and `NAV_ITEMS`; helpers `card/labeled/row/muted/output_box/FilePicker`, `DevicePicker`, `confirm()`. |
| Plugins | `plugins/`, `services/plugin_service.py` | `plugin_interface.py`, `registry.py`, permission grants in settings. |
| Utils | `utils/` | `process_utils.run_command` (no shell, timeout, output cap), `hash_utils`, `archive_safety`, `fs_security`, `validators`, `redaction`/`masking`. |

## 2. Reuse (no duplication)

- Device selection and detection: `DeviceManager`, `DeviceRegistry`, `DevicePicker`, `DeviceProfile`.
- ADB/Fastboot access: `AdbManager`, `FastbootManager` (read-only calls only; getvar, device_info, pull of readable data).
- Hashing / integrity: `utils/hash_utils.py`, `core/firmware/integrity.py`.
- Firmware import and analysis: `core/firmware/analyzer.py`, `metadata.py`, `core/mtk/scatter_parser.py`.
- Compatibility: `core/firmware/compatibility.py`, `core/compatibility/`, `CompatibilityRepository`.
- Packaging/export: `core/packaging/bundle_creator.py`, `manifest_generator.py`, `archive_validator.py`.
- Background work: `TaskService` + `workers/task_jobs.py`; progress via `ui/components/progress_panel.py`.
- Sessions: `SessionService` (a clone/acquisition run is a session).
- Safety: `ModeGuard`, `utils/archive_safety.py`, `utils/fs_security.py`, redaction of serials in logs.
- UI: `BasePage.run_task`, `card/labeled/row/muted/output_box`, `confirm()`, design tokens in `ui/theme`.

## 3. Extend (small, additive changes)

- `ui/navigation.py`: add one `NavItem("system_clone", "System Clone", ...)`.
- `ui/main_window.py`: register `"system_clone": SystemClonePage` in `PAGES` (+ one import).
- `database/database.py`: append migration #4 (new tables only; see SC-02). No existing table altered.
- `app/bootstrap.py`: register the new `CloneRepository` / `SystemCloneService` instances (additive).
- `database/repositories/repos.py` or new `repositories/clone_repo.py` (preferred: new file).

## 4. New files planned (created in later phases, not now)

```
core/clone/__init__.py            (planned for SC-02; folder creation did not complete in SC-01)
core/clone/models.py              SC-02  SystemSnapshot, PartitionEntry, CloneManifest, CompatibilityVerdict
core/clone/manifest.py            SC-02  manifest read/write + schema version (reuses manifest_generator patterns)
core/clone/acquisition.py         SC-03  read-only acquisition (ADB/fastboot getvar, offline import)
core/clone/imaging.py             SC-04  image hashing + integrity verification (reuses hash_utils/integrity)
core/clone/compat.py              SC-06  source-target compatibility + migration plan
core/clone/compare.py             SC-07  snapshot comparison
core/clone/package.py             SC-07  migration package export (reuses bundle_creator/archive_validator)
database/repositories/clone_repo.py  SC-02
services/clone_service.py         SC-03  orchestrates via TaskService
ui/pages/system_clone.py          SC-05  page (tabs: Snapshot, Partition Explorer, Digital Twin, Compare, Plan)
tests/test_clone_*.py             written per phase; RUN only at the end
```

## 5. Database changes (planned, SC-02)

Migration #4, additive only: `clone_snapshots`, `clone_partitions`, `clone_plans`. Existing tables and data untouched;
rollback = restore the automatic pre-migration backup already performed by `Database.migrate()` (no down-migration exists).

## 6. Dependency changes

None planned. Existing stdlib + PySide6/qfluentwidgets only.

## 7. Regression risks

- `ui/navigation.py` gains an item: `tests/test_navigation.py` may assert the item count/order.
- Migration list length: tests that assert `user_version == 3` (if any) must be updated.
- `PAGES` dict must stay in sync with `NAV_ITEMS`.
- Hardware mode: acquisition must stay READ-ONLY; any write path stays behind `ModeGuard`.

## 8. Known limits of this audit

Not yet read in detail: `workers/base_worker.py` (EventBridge), `services/task_service.py` job API, `core/hardware/*`,
`core/compatibility/*`, `plugins/*`, and the existing tests' exact assertions. Verify these at the start of SC-02.

## 9. Completion report (SC-01)

1. Reused: see section 2 (audit only, nothing reused in code yet).
2. Extended: none yet (planned in section 3).
3. New files: `docs/SYSTEM_CLONE_SC01_DESIGN.md` (the `core/clone/` folder was not created; folder creation timed out).
4. Existing files modified for System Clone: none.
5. Database changes: none (planned migration #4 in SC-02).
6. Tests before/after: not run (by instruction).
7. Regression results: not run.
8. Limitations: section 8.
9. Remaining: SC-02 .. SC-08.

---

# SC-02 - Domain Model and Manifest Integration (code written, NOT tested)

Correction to section 4: `CloneManifest` lives in `core/clone/manifest.py` (not `models.py`).

## Completion report (SC-02)

1. Existing components reused: `DeviceProfile` (embedded in the snapshot, with its own `to_dict/from_dict`),
   `Database` (`transaction`, `execute`, `execute_count`, `query`), `utils.redaction.redact_text`, `NexusError`,
   `config.constants.APP_VERSION`, the append-only migration system and its automatic pre-migration backup,
   `DependencyContainer.register_instance`.
2. Existing components extended: `database/database.py` (migration #4 appended), `app/bootstrap.py`
   (registers `CloneRepository`).
3. New files: `core/clone/__init__.py`, `core/clone/models.py`, `core/clone/manifest.py`,
   `database/repositories/clone_repo.py`.
4. Existing files modified: `database/database.py` (+1 migration entry, nothing else), `app/bootstrap.py`
   (+1 import, +1 registration line).
5. Database changes: migration #4 adds `clone_snapshots`, `clone_partitions`, `clone_plans` (+ indexes).
   No existing table touched. Rollback: restore the `pre-migration-v3` backup that `Database.migrate()` creates
   automatically (there is no down-migration). Schema version becomes 4.
6. Tests before/after: not run (instruction: test only after all work is finished).
7. Regression results: not run.
8. Known limitations:
   - Manifest schema v1 only; unknown versions are rejected.
   - `CompatibilityVerdict` is defined but not used until SC-06.
   - `save_snapshot` stores metadata only; image files and the manifest file are written by later phases.
   - A database upgraded to v4 cannot be opened by an older app build (existing guard: "schema newer than supported").
9. Remaining work: SC-03 .. SC-08, plus tests (`tests/test_clone_*.py`) which are still to be written.

---

# SC-03 - Acquisition Integration (code written, NOT tested)

## Completion report (SC-03)

1. Existing components reused: `AdbManager.device_info` / `FastbootManager.device_info`,
   `core.devices.discovery.profile_from_adb_info` / `profile_from_fastboot_info`, `DeviceProfile`,
   `core.mtk.scatter_parser.parse_scatter_text`, `utils.file_utils.safe_child_path`, `TaskService` /
   `TaskContext` (progress, cancel, timeout), `NexusError`, `CloneRepository` + manifest from SC-02,
   `DependencyContainer`.
2. Existing components extended: `AdbManager.read_partition_info()` (two fixed read-only commands:
   `cat /proc/partitions`, `ls -l /dev/block/by-name`; the guarded `shell()` is untouched),
   `FastbootManager.getvar_all()` (read-only), `core/clone/models.py` (`SystemSnapshot.source_path`, additive).
3. New files: `core/clone/acquisition.py`, `services/clone_service.py`.
4. Existing files modified: `core/android/adb_manager.py`, `core/android/fastboot_manager.py`,
   `core/clone/models.py`, `app/bootstrap.py` (import, `clone_repo` variable, `CloneService` registration).
5. Database changes: none (uses the SC-02 tables).
6. Tests before/after: not run (instruction: test only after all work is finished).
7. Regression results: not run.
8. Known limitations:
   - Live acquisition is METADATA only (device info + partition table). Raw partition images are not read;
     each snapshot carries a warning saying so. No root, EDL or protection-bypass paths exist.
   - Without root, ADB cannot read `/dev/block/by-name`; partitions then appear under block-device names.
   - Offline import references images in place (no copy); hashing/integrity is SC-04.
   - `getvar all` output differs between bootloaders; unknown lines are ignored, so some devices list fewer partitions.
   - No UI yet (SC-05); jobs are started through `CloneService.start_*`.
9. Remaining work: SC-04 .. SC-08 and all `tests/test_clone_*.py`.

---

# SC-04 - Imaging and Integrity Integration (code written, NOT tested)

## Completion report (SC-04)

1. Existing components reused: `utils.hash_utils.hash_file` (chunked, cancellable, progress callback),
   `utils.file_utils.safe_child_path`, the `checksums.sha256` convention of `core.firmware.integrity`,
   `TaskContext` (progress / cancel), `NexusError`, SC-02/SC-03 manifest + repository + `CloneService._save`.
2. Existing components extended: `IntegrityStatus` (new `HASHED` value, additive; old manifests still load),
   `CloneService` (`start_verify`).
3. New files: `core/clone/imaging.py` (`hash_and_verify`, `ImagingReport`, `read_checksum_file`).
4. Existing files modified: `core/clone/models.py`, `services/clone_service.py`.
5. Database changes: none.
6. Tests before/after: not run (instruction: test only after all work is finished).
7. Regression results: not run.
8. Known limitations:
   - Verification needs an image folder: live (ADB/fastboot) snapshots hold metadata only and are refused with a clear message.
   - `VERIFIED` against an "earlier baseline" only proves the file did not change since the first hash; an independent
     `checksums.sha256` is the stronger check. The note on each partition says which source was used.
   - Sparse / compressed images are smaller than their partition: only "image larger than partition" is flagged.
   - Images are referenced in place; copying them into a package is SC-07.
   - Hashing a very large folder is sequential (one file at a time); the job timeout is 1 hour.
9. Remaining work: SC-05 .. SC-08 and all `tests/test_clone_*.py`.

---

# SC-05 - Digital Twin UI Integration (code written, NOT tested)

## Completion report (SC-05)

1. Existing components reused: `BasePage` (`run_task`, `on_show`), `ui/components/common.py` (`card`, `row`,
   `labeled`, `make_table`, `fill_table`, `muted`, `output_box`, `FilePicker`), `DevicePicker`, `confirm()`,
   design tokens `DARK`/`LIGHT` + `isDarkTheme()`, `UiContext`, `NAV_ITEMS`/`PAGES`, `NotificationService` toasts,
   Task Manager (jobs are submitted through `TaskService`), `CloneService` from SC-03/SC-04.
2. Existing components extended: `ui/navigation.py` (+1 `NavItem`), `ui/main_window.py` (+1 import, +1 `PAGES` entry),
   `ui/context.py` (+`clone` accessor), `services/clone_service.py` (synchronous `acquire_adb`, `acquire_fastboot`,
   `import_folder`, `verify` used by the page; `start_*` methods kept).
3. New files: `ui/pages/system_clone.py` (`SystemClonePage`, `StorageMap`).
4. Existing files modified: `ui/navigation.py`, `ui/main_window.py`, `ui/context.py`, `services/clone_service.py`.
5. Database changes: none.
6. Tests before/after: not run (instruction: test only after all work is finished).
7. Regression results: not run.
8. Known limitations:
   - Digital Twin = proportional storage map + device summary built from real snapshot data (no 3D / no device image).
   - No snapshot comparison, compatibility or export controls yet (SC-06 / SC-07).
   - Snapshot manifests are loaded on the GUI thread (small JSON, capped at 32 MB).
   - Sidebar placement: the item sits after Bundle Creator; adjust order in `NAV_ITEMS` if preferred.
   - Likely test impact: any test asserting the exact number/order of `NAV_ITEMS` or `PAGES`.
9. Remaining work: SC-06 .. SC-08 and all `tests/test_clone_*.py`.

---

# SC-06 - Compatibility and Migration Planning (code written, NOT tested)

## Completion report (SC-06)

1. Existing components reused: `core.firmware.compatibility.check` + `Facts` (identity matching; model name alone never
   gives "Compatible"), `core.safety.risk_level` (critical/high/medium/normal), `CompatibilityVerdict` / `CompatLevel`
   (defined in SC-02), `CloneRepository.save_plan` + `clone_plans` table (SC-02), `CloneService.load`, the SC-05 page.
2. Existing components extended: `services/clone_service.py` (`plan`), `ui/pages/system_clone.py` (new card).
3. New files: `core/clone/compat.py` (`analyze`, `plan_migration`, `MigrationPlan`, `PlanStep`, `profile_facts`).
4. Existing files modified: `services/clone_service.py`, `ui/pages/system_clone.py`.
5. Database changes: none (plans are written to the existing `clone_plans` table).
6. Tests before/after: not run (instruction: test only after all work is finished).
7. Regression results: not run.
8. Rules implemented:
   - Verdict `compatible` requires: identity check says Compatible, the target partition layout was read, no warnings.
   - Layout checks: slot scheme (A/B) mismatch, missing partition on target, source larger than target = blocking.
   - Plan actions: `include` (verified image, normal/medium risk), `review` (high-risk or unverified image),
     `blocked` (incompatible/unknown verdict, mismatch/missing image), `exclude` (critical identity/calibration data,
     or no image in the snapshot). `ready` only when the verdict is fully compatible and nothing is blocked.
9. Known limitations:
   - The plan is a document; nothing executes it (no flashing path is added).
   - The target must exist as a snapshot (read the target device with "Read device" first).
   - Live snapshots have no images, so a plan from a live source has only `exclude` steps.
   - Identity matching is only as good as the fields the devices reported; unknown fields give "unknown", never a guess.
   - Simulated sources are flagged in the verdict warnings.
10. Remaining work: SC-07 (snapshot comparison, package export), SC-08 (regression / cross-platform QA), and all
    `tests/test_clone_*.py`.
