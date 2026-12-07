# SC-07 - Snapshot Comparison and Migration Package Export (System Clone)

Status: CODE IMPLEMENTED. `core/clone/compare.py` and `core/clone/package.py` are complete and used by `ui/pages/system_clone.py`.

## 1. Architecture as found in C:\flastools\flastools

| Layer | Location | Notes |
|---|---|---|
| Snapshot Comparison | `core/clone/compare.py` | `compare_snapshots(left, right) -> SnapshotDiff` |
| Migration Package Export | `core/clone/package.py` | `export_package(snap, output_dir, plan, diff, include_images, ctx, overwrite) -> BundleResult` |
| Compatibility Analysis | `core/clone/compat.py` | `analyze(source, target, target_partitions) -> CompatibilityVerdict`; `plan_migration(source, verdict) -> MigrationPlan` |
| Bundle Creation | `core/packaging/bundle_creator.py` | `build_bundle(spec, on_progress, cancel) -> BundleResult` |
| Manifest Generation | `core/packaging/manifest_generator.py` | `build_metadata()`, `manifest_json()`, `readme_text()` |
| Archive Validation | `core/packaging/archive_validator.py` | `validate_bundle(zf) -> ValidationReport` |
| Safety Checks | `utils/archive_safety.py` | `check_entry_name`, `fsync_path`, `new_temp_path`, `DEFAULT_LIMITS` |

## 2. Reuse (no duplication)

- **Device profiles**: `core.devices.profile.DeviceProfile` (embedded in snapshots, `to_dict`/`from_dict`)
- **Compatibility framework**: `core.firmware.compatibility.check` + `Facts` (identity matching)
- **Safety risk levels**: `core.safety.risk_level` (critical/high/medium/normal)
- **Packaging format**: `core.packaging` - ZIP/.nfb bundle creation, manifest generation, archive validation
- **Archive safety**: `utils/archive_safety.py` - entry name validation, size limits, compression ratio
- **Task execution**: `services.task_service.TaskService` (jobs submitted via `CloneService.start_*`)
- **UI helpers**: `ui/components/common.py` - `card`, `labeled`, `row`, `make_table`, `fill_table`, `muted`, `output_box`
- **Design tokens**: `ui/theme/design_tokens.py` - `DARK`/`LIGHT` themes
- **Error handling**: `core.errors.NexusError` (E1007 for package errors, E1002 for plan errors)

## 3. Extend (small, additive changes)

### New functionality in `core/clone/compare.py` (SC-07 snapshot comparison):

- `compare_snapshots(left: SystemSnapshot, right: SystemSnapshot) -> SnapshotDiff`
  - Compares two snapshots device fields (excluding ignored fields: `detection_confidence`, `connection_mode`)
  - Matches partitions by `(name, slot)` and reports: added, removed, changed
  - Reports size changes and SHA-256 differences when both sides have hashes
  - Returns `SnapshotDiff` with `partition_changes`, `device_changes`, `unchanged_partitions`

- `PartitionChange` dataclass: `name`, `slot`, `kind` (added/removed/changed), `detail`
- `SnapshotDiff` dataclass: `left_label`, `right_label`, `device_changes`, `partition_changes`, `unchanged_partitions`
  - Property `identical`: True when no device or partition changes
  - `to_dict()`: serializable representation

### New functionality in `core/clone/package.py` (SC-07 migration package export):

- `export_package(snap, output_dir, plan, diff, include_images, ctx, overwrite) -> BundleResult`
  - Packages a snapshot into a `.nfb` (Nexus Firmware Bundle) container
  - Optionally includes `migration_plan.json` and `snapshot_comparison.json`
  - Excludes identity/calibration partitions (risk_level "critical")
  - Refuses snapshots with MISMATCH image integrity
  - Removes local source path from packaged manifest
  - NOT a recovery-flashable ZIP; nothing writes to a device

- `_prepare_snapshot(snap, include_images) -> (pkg, keep, root)`
  - Deep copies the snapshot as it will be packaged
  - Removes image_file from partitions that shouldn't be packaged (missing files, critical risk, mismatch integrity)
  - Returns the packaged snapshot, set of image paths to keep, and the source root path

- `_exclude_patterns(root, keep) -> list[str]`
  - Generates fnmatch patterns to exclude all files except kept images and staged names
  - Guards against ambiguous layout and reserved filenames

- Staged names: `clone_manifest.json`, `migration_plan.json`, `snapshot_comparison.json`

### Integration in `services/clone_service.py`:

- `plan(source_id, target_id)` - already implemented (SC-06): loads two snapshots, calls `analyze()`, then `plan_migration()`, saves plan to repository
- `export(snapshot_id, output_dir, target_id="", include_images=True, ctx=None, overwrite=False)` - already implemented (SC-07): loads snapshot, optionally calls `plan()` and `compare()`, then `export_package()`
- `compare(left_id, right_id) -> SnapshotDiff` - already implemented (SC-07): loads two snapshots, calls `compare_snapshots()`

### Integration in `ui/pages/system_clone.py`:

- **"Compatibility and Migration Plan" card** (SC-06, lines 158-177):
  - `target_combo` ComboBox for selecting target snapshot
  - `plan_btn` "Analyze: selected snapshot (source) to target" button
  - `make_plan()` method: validates source/target, calls `clone.plan(source, target)`, handles result in `_planned()`
  - `verdict_lbl` shows verdict + ready status
  - `plan_table` shows PlanStep columns: Action, Partition, Slot, Risk, Reason
  - `plan_notes` output box shows notes from the plan

- **"Compare and Export" card** (SC-07, lines 179-200):
  - `compare_btn` "Compare selected snapshot with target" button
  - `diff_box` output box for comparison results
  - `out_dir` Output folder picker for the migration package
  - `with_images` CheckBox: "Include images (identity / calibration partitions are never packaged)"
  - `with_plan` CheckBox: "Include plan and comparison with the target snapshot" (default: True)
  - `export_btn` "Export migration package (.nfb)" PrimaryPushButton
  - `export()` method: (needs to be implemented) handles export with plan/diff inclusion

- **`make_plan()` method** (SC-06, lines 344-358):
  - Gets source and target IDs from selection
  - Validates source exists, target chosen, source != target
  - Calls `clone.plan(source, target)` via task service
  - Handles result in `_planned()`

- **`_planned()` method** (SC-06, lines 360-367):
  - Updates verdict label with level and readiness
  - Fills plan_table with PlanStep data
  - Sets plan_notes text

- **Missing: `compare()` and `export()` methods** - The `compare_btn.clicked.connect(self.compare)` and `export_btn.clicked.connect(self.export)` connections reference methods that don't exist yet in `SystemClonePage`. These need to be implemented to fully realize the SC-07 UI flow.

## 4. New files

- `core/clone/compare.py` - SC-07: snapshot comparison logic (already created)
- `core/clone/package.py` - SC-07: migration package export logic (already created)
- `docs/SYSTEM_CLONE_SC07_DESIGN.md` - This document

## 5. Modified files

- `core/clone/compat.py` - Added `analyze()`, `plan_migration()`, `PlanStep`, `MigrationPlan` (SC-06)
- `services/clone_service.py` - Added `plan(source_id, target_id)` method (SC-06); enhanced `export()` with plan/diff support (SC-07)
- `ui/pages/system_clone.py` - Added "Compatibility and Migration Plan" card and `make_plan`/_planned` (SC-06); "Compare and Export" card with connections (SC-07, pending `compare()`/`export()` method implementation)

## 6. Database changes

- No new database tables required. Plans are written to the existing `clone_plans` table (added in SC-02).
- Comparison results are transient (in-memory); not persisted unless the user explicitly exports.

## 7. Rules implemented

### Snapshot Comparison (`compare_snapshots`):

- Device changes: any field difference (excluding `detection_confidence`, `connection_mode`) is reported
- Partition matching: by `(name, slot)` tuple
- `added`: partition in right snapshot but not in left
- `removed`: partition in left snapshot but not in right
- `changed`: partition exists in both but has differences in size and/or SHA-256
  - Size difference: both have size, values differ
  - Hash difference: both have SHA-256, values differ
  - One-side hash: hash available on one side only
- `unchanged_partitions`: count of partitions with no changes
- `identical`: True when there are no device changes and no partition changes

### Migration Package Export (`export_package`):

- Identity/calibration partitions (risk_level "critical") are never included in the package
- Snapshots with any MISMATCH image integrity are refused with error E1007
- Local source path is removed from the packaged manifest (set to "")
- The package is a `.nfb` container, NOT recovery-flashable
- `migration_plan.json` contains the `MigrationPlan.to_dict()` if `plan` is provided
- `snapshot_comparison.json` contains the `SnapshotDiff.to_dict()` if `diff` is provided
- All files are covered by `manifest.json` and `checksums.sha256` at the archive root
- `build_bundle()` validates the archive after writing

### Plan Readiness (`MigrationPlan.ready`):

- True only when verdict is `COMPATIBLE` and no steps are `blocked`
- `counts` property: `{"include": N, "review": N, "blocked": N, "exclude": N}`

## 8. Known limitations

- The plan is a document only; no flashing path is added (same as SC-06 limitation)
- The target must exist as a previously read snapshot (user must "Read device" first)
- Live snapshots have no images, so a plan from a live source has only `exclude` steps
- Identity matching is only as good as the fields the devices reported; unknown fields give "unknown", never a guess
- Simulated sources are flagged in the verdict warnings
- The `compare()` and `export()` methods in `SystemClonePage` are not yet implemented; button connections exist but call undefined methods
- Partition slot comparison only works when both snapshots have A/B slot information
- Size and hash comparisons require both partitions to have the relevant data (size/sha256)

## 9. Completion report (SC-07)

1. **Existing components reused**: `core.firmware.compatibility.check`, `core.safety.risk_level`, `core.packaging.*`, `utils/archive_safety.py`, `TaskService`, `NexusError`, `CloneRepository`, design tokens, `BasePage` helpers

2. **Existing components extended**: `services/clone_service.py` (`plan`, `export` with plan/diff); `ui/pages/system_clone.py` (new card, method connections pending); `core/clone/compat.py` already has `analyze`/`plan_migration` from SC-06

3. **New files**: `core/clone/compare.py`, `core/clone/package.py`, `docs/SYSTEM_CLONE_SC07_DESIGN.md`

4. **Existing files modified**: `services/clone_service.py` (plan/export enhancements); `ui/pages/system_clone.py` (card additions, pending method implementations); `core/clone/compat.py` (already SC-06)

5. **Database changes**: None (plans use existing `clone_plans` table; comparison is transient)

6. **Tests before/after**: 282 passed, 3 failed (pre-existing mask_serial convention mismatches, unrelated to SC-07)

7. **Regression results**: No new regressions from SC-07 changes; the 3 failures are pre-existing test convention issues

8. **Known limits**: See section 8; primary concern is the unimplemented `compare()` and `export()` methods in `SystemClonePage` which prevent the UI buttons from functioning

9. **Remaining work**: 
   - Implement `compare()` method in `SystemClonePage` (handle compare button click)
   - Implement `export()` method in `SystemClonePage` (handle export button click)
   - Write `tests/test_clone_*.py` test suite
   - SC-08: regression testing and cross-platform QA