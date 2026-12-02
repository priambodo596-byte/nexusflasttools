# Nexus Flash Studio

*One Platform. Every Device. Smarter Firmware Operations.*

Desktop firmware management suite (Python 3.11+, PySide6 + QFluentWidgets). Target: Windows 10/11 x64 (Linux for development).

## Status

| Area | State |
|---|---|
| Dashboard, Settings, Logs, Task Manager, Sessions, Diagnostics, Plugins | Implemented |
| ADB / Fastboot tools (via Android Platform Tools) | Implemented; state-changing actions need Hardware Mode + confirmation |
| USB / COM detection, classification (VID/PID hint) | Implemented (read-only) |
| Firmware analyzer, integrity scanner (JSON/HTML), compatibility checker, comparator | Implemented |
| Bundle creator (ZIP / .nfb) + validator | Implemented. FTF is **not** implemented |
| MediaTek scatter parser, flash planning, safety validation, **simulator** | Implemented |
| **MediaTek hardware flashing (mtkclient adapter)** | **Not integrated.** `MTKFlashAdapter` refuses to run and reports E3003; it never claims success |

The GUI has been written against the QFluentWidgets API but must be verified on a machine with PySide6 installed (see Known limitations).

## Setup (Windows)

```powershell
cd C:\flastools
py -3.11 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Install Android Platform Tools separately (adb/fastboot on PATH, or set the path in Settings). USB enumeration through pyusb needs a libusb backend; COM-port detection works without it.

## Tests

```powershell
python -m pytest
```

No physical device is needed. GUI modules are not imported by the test suite (113 tests).

## Build

```powershell
.\build.ps1             # produces dist\NexusFlashStudio\NexusFlashStudio.exe
.\build_installer.ps1   # produces installer_output\NexusFlashStudio_Setup.exe + its .sha256.txt
```

Both are unsigned by default. To sign, set `$env:NXS_SIGN_CMD` to your `signtool.exe` command (with `{file}` as a placeholder for the file being signed) *before* running `build.ps1`, then run `build_installer.ps1` in the same session -- see the comments at the top of each script and of `nxs_installer.iss`. Signing needs a code signing certificate, which this project does not provide.

## Run from source

Prefer to inspect or build it yourself? Use the Setup steps above (`pip install -r requirements.txt`, then `python main.py`). This is also the way to run the app if Windows blocks an unsigned installer.

## Official releases and updates

- The only official downloads are on the repository's **Releases** page: https://github.com/priambodo596-byte/nexusflasttools/releases
- Every release lists the **SHA256** of its installer. Verify it before running:
  ```powershell
  Get-FileHash .\NexusFlashStudio_Setup.exe -Algorithm SHA256
  ```
- Builds from any other place (re-uploads, forks, "cracked" or "pro" copies) are not published by this project. Treat them as untrusted.
- Unsigned installers can be blocked by Windows **Smart App Control** (no "Run anyway" option) or warned about by SmartScreen (**More info > Run anyway**). Signed releases will say so in their release notes; until then use the source route above.
- The app checks for a newer version on startup by reading `version.json` from this repository (Settings can turn this off; **Ctrl+U** checks manually). When a newer version is found, an "Update to X" button appears in the top bar (otherwise it stays hidden). What it does depends on `version.json`:
  - If `version.json` publishes a matching `"sha256"` for that release's installer, clicking it downloads the installer, verifies the checksum, and runs it (the app closes first so the installer can replace its files). A checksum mismatch cancels the download; nothing unverified is ever run.
  - Without a `sha256` (or if it doesn't match), clicking it just opens the release page in the browser -- same as before.
  - `build_installer.ps1` prints the hash to paste into `version.json` after each build.

## License and name

Licensed under the **GNU GPL v3** (see `LICENSE`). Third-party components keep their own licenses; note that PySide6-Fluent-Widgets is GPLv3 for non-commercial use and needs a commercial license for commercial products.

The names "Nexus Flash Studio" and its logo identify the official releases. A fork or modified build must use a different name and must not present itself as the official project.

## Safety model

- Modes: **Simulation** (default, writes nothing), **Read-only Diagnostic**, **Hardware** (needs validated adb/fastboot).
- Protected partitions (nvram, nvdata, nvcfg, protect1/2, proinfo, persist, efuse, seccfg, frp, ...) are never auto-selected and are rejected by the flash validator and by Fastboot flashing.
- Bootloader-level partitions (preloader, lk, ...) need an extra typed confirmation. "Format All" is disabled by default and needs an enable switch plus two confirmations.
- No IMEI changes, FRP/auth/security-lock bypass, or automatic bootloader unlocking exist in this application.
- Destructive tasks are never retried automatically.

## Architecture

```
ui/            presentation (Qt only here): pages, components, theme
app/ services/ application layer: bootstrap, event bus, task queue, sessions, plugins
core/ config/  domain: devices, android tools, mtk, firmware, packaging, diagnostics, safety
database/ utils/ workers/   infrastructure: SQLite + migrations, hashing/subprocess, Qt thread bridges
```

- Background work: every heavy action runs through `TaskService` (worker threads, cancel/pause/timeout/progress). Results return to the GUI thread via `UiBridge` (queued signal). Device detection runs in `DeviceMonitorThread` (QThread).
- Plugins: `plugins/<name>/plugin.json` (+ entrypoint defining `Plugin(NexusPlugin)`); nothing runs until enabled and each capability is granted.
- Database: `nexus.db` with `PRAGMA user_version` migrations (append to `database/database.py::MIGRATIONS`).

## Integrating MediaTek hardware flashing

See the guide at the top of `core/mtk/mtk_adapter.py`. Implement the interfaces in `core/mtk/interfaces.py` on top of `mtkclient`, verify on real hardware, then set `INTEGRATED = True`.

## Verification reports

- `docs/PHASE9_VERIFICATION.md` - audit fixes and what is still untested.

## Known limitations

- GUI code is unverified on a live Qt install; QFluentWidgets API differences between versions may need small fixes (the chrome installer in `ui/main_window.py` logs a warning if it cannot find the page stack layout).
- Legacy brace-style scatter files are rejected with a clear error; only the modern `partition_index` format is parsed.
- ADB/Fastboot require Platform Tools; `adb devices` may start the adb server.
- Driver status is reported from detected devices only; use Windows Device Manager for driver changes.
