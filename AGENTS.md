# AGENTS.md — AI Agent Guide for iPhone Pull

This file gives AI coding agents everything needed to understand, modify, test, and build **iPhone Pull** (Python package `pocketpull`) safely and accurately.

## Project Overview

**PocketPull** is an open-source, cross-platform desktop app (`PySide6`) and CLI for pulling any number of files off iPhones over USB and optionally deleting them from the device after verifying each local file on disk.

### Repository Map

```text
src/pocketpull/
├── app.py                        # Desktop GUI entrypoint (`pocketpull`)
├── cli.py                        # CLI entrypoint (`pocketpull-cli`)
├── core/
│   ├── models.py                 # Dataclasses: DeviceInfo, RemoteFile, FileSection, TransferOptions, etc.
│   ├── transfer.py               # CRITICAL: Atomic Pull -> Verify -> Optional Delete engine
│   └── thumbnails.py             # HEIC/JPEG/PNG decoding (Pillow + pillow-heif) + Demo image generator
├── backends/
│   ├── base.py                   # Abstract DeviceBackend contract
│   ├── ios_backend.py            # Cross-platform Apple USB backend (pymobiledevice3 v11 async)
│   ├── windows_wpd_backend.py    # Windows native PTP/WPD COM backend (zero Apple drivers needed)
│   ├── composite_backend.py      # AutoDeviceBackend: combines IOSDeviceBackend + WindowsWpdBackend
│   └── demo_backend.py           # Sandboxed virtual iPhone for tests & `--demo` previews
└── gui/
    ├── theme.py                  # Dark Qt stylesheet
    ├── workers.py                # QThread workers (device scan, connect, section scan, transfer, thumbnails)
    └── main_window.py            # Main UI: sidebar sections, filterable table, preview pane, transfer dock
packaging/
└── pocketpull.spec               # PyInstaller spec for standalone .exe / .app / Linux binary
scripts/
└── build_release.py              # One-command cross-platform PyInstaller build script
tests/
├── test_transfer.py              # Transfer engine, verification, collision, & delete safety tests
├── test_cli.py                   # CLI end-to-end tests in Demo Mode
├── test_gui.py                   # Headless PySide6 smoke tests (QT_QPA_PLATFORM=offscreen)
└── test_wpd_and_thumbnails.py    # WPD availability, composite routing, & HEIC/JPEG thumbnail tests
```

## Non-Negotiable Safety Invariants

1. **Never delete before verification:** Any change to `src/pocketpull/core/transfer.py` or any backend `delete_file` MUST uphold:
   - Write to `.pocketpull.part` first.
   - Verify `part_path.exists()` and `part_path.stat().st_size == remote_file.size == bytes_written`.
   - Atomically promote via `os.replace(part_path, final_target)`.
   - Only then call `backend.delete_file(remote_file)`.
2. **Never delete skipped or failed files:** If `CollisionPolicy.SKIP` skips a file, or if transfer/verification fails, the remote file on the iPhone MUST remain untouched.
3. **Never block the Qt main thread:** All USB/COM I/O, scans, transfers, and thumbnail fetches MUST run in `QThread` workers (`src/pocketpull/gui/workers.py`).

## Critical Implementation Gotchas

- **`pymobiledevice3` v11+ is async:** `usbmux.list_devices()`, `create_using_usbmux()`, `AfcService` methods, and `HouseArrestService.create()` are coroutines / async context managers. `IOSDeviceBackend` keeps all of them on a single dedicated background event loop (`_AsyncLoopRunner`) so sockets and AFC reader tasks never cross event loops.
- **Windows WPD uses STA COM:** `WindowsWpdBackend` runs all `comtypes` calls on one dedicated STA thread (`_ComThreadRunner`) initialized with `CoInitialize()`. Note that `PortableDeviceApi.dll` and `PortableDeviceTypes.dll` generate separate `_tagpropertykey` classes — use `_make_type_key` for `IPortableDeviceValues`/`IPortableDeviceKeyCollection` and `_make_api_key` for `IPortableDeviceResources.GetStream`.
- **Cross-platform imports:** `WindowsWpdBackend` must always remain safe to import on macOS and Linux (guard Windows-only COM calls behind `is_wpd_available()`).
- **PySide6 test hygiene:** Always set `QT_QPA_PLATFORM=offscreen` in headless tests and call `win.close()` + `app.processEvents()` in `finally:` so `QThread` workers shut down cleanly.

## Developer & Build Commands

### 1. Setup Environment
```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -e ".[dev,build]"
```

### 2. Run Full Test Suite (No Physical iPhone Required)
```bash
pytest -v
```

### 3. Run the App & CLI Locally
```bash
pocketpull --demo                          # Launch GUI with sandboxed virtual iPhone
pocketpull                                 # Launch GUI with real USB / Windows WPD detection
pocketpull-cli --demo list photos          # Test CLI listing
pocketpull-cli --demo pull voice -o ./out --dry-run
```

### 4. Build Standalone Executable (`.exe` / `.app` / Linux)
```bash
python scripts/build_release.py
```
- **Output on Windows:** `dist/iPhonePull.exe` (one-file windowed executable)
- **Output on macOS:** `dist/iPhone Pull.app`
- **Output on Linux:** `dist/iPhonePull`
- Pass `--onedir` if you want a faster-starting folder bundle (`dist/PocketPull/`) instead of single-file `--onefile`.
- After building, verify the executable launches without missing hidden imports (e.g., `dist/PocketPull.exe --demo` or checking exit/startup cleanly).

## Guidelines for Extending PocketPull

- **Adding a new backend** (e.g., macOS `ImageCaptureCore` or `libgphoto2`):
  1. Subclass `DeviceBackend` in `src/pocketpull/backends/`.
  2. Wire it into `AutoDeviceBackend` (`src/pocketpull/backends/composite_backend.py`) with a distinct UDID prefix.
  3. Add unit tests that run cross-platform without requiring hardware.
- **Adding a new file section**:
  1. Add an enum member to `FileSection` in `src/pocketpull/core/models.py` with `label` and `description`.
  2. Add an icon entry in `SECTION_ICONS` (`src/pocketpull/gui/main_window.py`) and CLI alias in `SECTION_ALIASES` (`src/pocketpull/cli.py`).
  3. Handle it in `IOSDeviceBackend`, `DemoDeviceBackend`, and `WindowsWpdBackend` (`supported_sections()`).
