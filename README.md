# iPhone Pull

**iPhone Pull** is a free, open-source, cross-platform desktop app (and CLI) for pulling any number of files off your iPhone over USB — with in-app photo/video previews, Screenshot & Downloaded media filters, verified pull-and-delete, and optional delete-only cleanup.

No subscriptions, no paywalls, no file-count limits.

## Features

- **Dedicated Sections for Every USB-Accessible File Type:**
  - **Photos & Videos** (`/DCIM` — Camera Roll photos, videos, Live Photo companions, and `.AAE` edit sidecars)
  - **Voice Memos** (`/Recordings` — `.m4a` voice recordings)
  - **App Documents** (Apps supporting iTunes File Sharing / Files app via iOS `HouseArrest`)
  - **Downloads & Media** (`/Downloads`, `/Books`, `/Purchases`, `/GeneralStorage`)
  - **All USB Files** (Full AFC root directory browser)
- **Cross-Section Batch Queue:** Pick files from multiple sections and pull (or pull & delete) them all in one run.
- **Verified Pull-and-Delete Safety Pipeline:**
  1. Streams each file over USB to a temporary `.pocketpull.part` file.
  2. Verifies the downloaded file exists on disk and matches the exact byte size reported by the iPhone.
  3. Atomically moves the verified file into place and preserves its original modification timestamp.
  4. **Only then** removes the file from the iPhone (if *"Delete files from iPhone after verified transfer"* is checked).
  5. Skipped files and failed transfers are **never** deleted from the iPhone.
- **Flexible Organization:** Keep device folder structure, flatten into one directory, or organize by `YYYY-MM`.
- **Dry Run Mode & Demo Mode:** Test everything safely with a sandboxed virtual iPhone (`--demo`) or preview exact file paths before writing/deleting.
- **Desktop GUI + CLI:** Modern PySide6 desktop interface plus a scriptable `pocketpull-cli` sharing the same transfer engine.

## Platform Requirements & USB Modes

PocketPull supports **two complementary USB backends** automatically:

1. **Windows Native PTP/WPD (Zero Apple Drivers Required!):**
   - Built directly on Windows `PortableDeviceApi` — plug in your iPhone, tap **Allow**, and browse, preview, pull, and **natively delete** Camera Roll photos & videos without installing iTunes or Apple Devices.
2. **Cross-Platform Apple USB (`pymobiledevice3` / `usbmuxd`):**
   - Unlocks all 5 sections (Photos & Videos, Voice Memos, App Documents, Downloads & Media, and All USB Files).
   - **Windows:** Install **Apple Devices** (Microsoft Store) or **iTunes** for `usbmuxd`.
   - **macOS:** Works out of the box.
   - **Linux:** Install and start `usbmuxd` (e.g., `sudo apt install usbmuxd`).

Before connecting, unlock your iPhone and tap **Trust This Computer** (or **Allow** for photos).

## Building Standalone Releases (`.exe` / `.app` / Linux)

```bash
pip install -e ".[build]"
python scripts/build_release.py
```

- **Windows:** creates `dist/iPhonePull.exe`
- **macOS:** creates `dist/iPhone Pull.app`
- **Linux:** creates `dist/iPhonePull`

> **For AI Agents:** See [AGENTS.md](AGENTS.md) for architecture details, safety invariants, test commands, and PyInstaller build instructions.

## Quick Start

```bash
# Clone and create a virtual environment
python -m venv .venv

# Activate (Windows PowerShell)
.\.venv\Scripts\Activate.ps1
# Activate (macOS / Linux)
# source .venv/bin/activate

# Install PocketPull in editable mode
pip install -e ".[dev]"

# Launch the desktop GUI
pocketpull

# Or launch directly in sandboxed Demo Mode (no iPhone required)
pocketpull --demo
```

## CLI Usage

```bash
# List connected iPhones
pocketpull-cli devices

# List Camera Roll videos
pocketpull-cli list photos --match "*.MOV"

# Pull Voice Memos into a folder (copy only)
pocketpull-cli pull voice -o ./my_memos --organize flat

# Pull & delete verified files from App Documents
pocketpull-cli pull apps -o ./app_exports --delete

# Test the CLI in sandboxed Demo Mode
pocketpull-cli --demo list photos
pocketpull-cli --demo pull photos -o ./demo_out --limit 3 --dry-run
```

## Architecture

```text
src/pocketpull/
├── app.py                  # GUI entry point (`pocketpull`)
├── cli.py                  # CLI entry point (`pocketpull-cli`)
├── core/
│   ├── models.py           # Dataclasses, sections, enums, formatting helpers
│   └── transfer.py         # Atomic Pull -> Verify -> Optional Delete engine
├── backends/
│   ├── base.py             # Abstract DeviceBackend interface (extensible!)
│   ├── ios_backend.py      # Real USB iPhone backend (pymobiledevice3)
│   └── demo_backend.py     # Sandboxed virtual iPhone for previews & tests
└── gui/
    ├── theme.py            # Modern dark Qt stylesheet
    ├── workers.py          # Non-blocking QThread workers
    └── main_window.py      # Sidebar sections, filterable table, transfer dock
```

## Note on Deleting Camera Roll (`/DCIM`) Files

PocketPull deletes files via Apple's AFC service. For **Voice Memos**, **App Documents**, and **Downloads**, deletion is immediate and clean. For **Photos & Videos (`/DCIM`)**, deleting removes the underlying files and frees storage, though iOS's Photos app may briefly show cached thumbnails until it re-indexes. If you use **iCloud Photos**, test with 1–2 non-critical items first.

## Running Tests

```bash
pytest
```

## License

Licensed under `GPL-3.0-or-later` (compatible with `pymobiledevice3` and `PySide6`). See [CONTRIBUTING.md](CONTRIBUTING.md) to get involved!
