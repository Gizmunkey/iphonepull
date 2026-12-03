# iPhone Pull

**iPhone Pull** is a free, open-source, cross-platform desktop app (and CLI) for pulling any number of files off your iPhone over USB — with in-app photo/video/audio previews, Screenshot & Downloaded media filters, date range filtering, verified pull-and-delete, and optional delete-only cleanup.

No subscriptions, no paywalls, no file-count limits.

---

## Features

### 5 Dedicated File Sections
- **Photos & Videos** (`/DCIM` — Camera Roll photos, videos, Live Photo companions, and `.AAE` edit sidecars)
- **Voice Memos** (`/Recordings` — `.m4a` voice recordings)
- **App Documents** (Apps supporting iTunes File Sharing / Files app via iOS `HouseArrest`, with per-app filtering)
- **Downloads & Media** (`/Downloads`, `/Books`, `/Purchases`, `/GeneralStorage`)
- **All USB Files** (Full AFC directory browser)
- **Cross-Section Batch Queue:** Select files across multiple sections and pull or delete them all in one run.

### Fast Browsing, Visual Photo Grid & Smart Cleanup Filters
- **Modern Linear/Raycast-Inspired UI (Dark + Light Mode):**
  - Switchable **Virtualized Photo Grid** (with lazy viewport thumbnail loading so 5,000+ photos scroll smoothly) and **Compact List View**.
  - Keyboard shortcuts: `Space` (play/pause focused video or toggle selection), `Ctrl+A` (select visible), `Esc` (stop playback or clear selection).
- **Built-In Photo, Video & Audio Preview Inspector:**
  - Crisp thumbnail previews for `.HEIC`, `.HEIF`, `.JPG`, `.PNG`, `.WebP`, and native Windows WPD thumbnails.
  - **▶ Play Video / ▶ Play Audio** right inside the Inspector panel (with Play/Pause, seek bar, elapsed time, Stop, and **↗ External** system player fallback) so you can inspect clips before deleting.
- **One-Click Filter Chips & Smart Origin Classifier:** Automatically identifies and counts:
  - **Screenshots** (`IMG_####.PNG`)
  - **Downloaded / Saved (Non-iPhone)** (saved web/app photos & videos like `CQQV0258.JPG`, `QXRO0067.MOV`, `.MP4`, `.GIF`, `.WEBP`)
  - **Videos** & **Large Media (≥ 25 MB)** (surface heavy videos & files instantly to reclaim gigabytes)
- **Date Range Filter with Smart Folder Pruning:**
  - Filter by **Last 30 Days**, **Last 3 Months**, **Last 6 Months**, **Last Year**, **Custom Year** (10-year dropdown), or **All Dates**, sorted newest-first by Modified date.
  - On large Windows WPD libraries, skips out-of-range `YYYYMM` folders automatically and caches scanned folders in memory so switching date ranges is instant.

### Two Safe Deletion Modes
- **Pull & Delete (Verified Copy → Delete):**
  1. Streams each file over USB to a temporary `.pocketpull.part` file.
  2. Verifies the downloaded file exists on disk and matches the exact byte size reported by the iPhone.
  3. Atomically moves the verified file into place and preserves its original modification timestamp.
  4. **Only then** removes the file from the iPhone. Skipped and failed transfers are **never** deleted.
- **Delete Only (No Local Copy):**
  - Permanently delete selected clutter (like screenshots or downloaded memes) directly off your iPhone without filling up your PC.
  - Shows a confirmation dialog with an **Origin breakdown** and a **"Don't remind me again for this session"** option.
- **Flexible Organization & Dry Run:** Keep folder structure, flatten into one directory, or organize by `YYYY-MM`, plus **Dry Run** and **Demo Mode** (`--demo`) with a sandboxed virtual iPhone.

### Dual USB Support (Works Out of the Box on Windows!)
1. **Windows Native PTP/WPD (Zero Apple Drivers Required):**
   - Plug in your iPhone on Windows, tap **Allow**, and browse, preview, pull, and **natively delete** Camera Roll photos & videos with no Apple software installed.
2. **Full Apple USB (`usbmuxd` / `pymobiledevice3`):**
   - Unlocks **Voice Memos**, **App Documents**, **Downloads & Media**, and **All USB Files**.
   - Includes an in-app **⚡ Enable Full USB Mode** assistant:
     - **Windows:** 1-click install of Apple's official **Apple Devices** app via `winget` or Microsoft Store + auto-launch.
     - **macOS:** Built in out of the box.
     - **Linux:** Auto-detects `apt`, `dnf`, `pacman`, or `zypper` with a 1-click copyable `usbmuxd` install command.

---

## Build It With Your AI Agent

Don't want to set up Python or PyInstaller manually? Copy and paste the prompt below into your AI coding agent (**Antigravity**, **Claude Code**, **Cursor**, **Codex**, **Gemini CLI**, etc.):

```text
Clone https://github.com/Gizmunkey/iphonepull into a local folder, read AGENTS.md, and build the standalone iPhone Pull desktop app for my operating system:

1. Create a Python 3.10+ virtual environment and install the project with `pip install -e ".[dev,build]"`.
2. Run `pytest -v` and verify all tests pass.
3. Build the standalone executable with `python scripts/build_release.py` (produces `dist/iPhonePull.exe` on Windows, `dist/iPhone Pull.app` on macOS, or `dist/iPhonePull` on Linux).
4. Smoke-test the built executable with `--demo` and tell me the exact path to launch it.
```

> Full architecture notes, safety invariants, and build details for AI agents are documented in [AGENTS.md](AGENTS.md).

---

## Manual Quick Start (From Source)

```bash
git clone https://github.com/Gizmunkey/iphonepull.git
cd iphonepull

python -m venv .venv

# Activate (Windows PowerShell)
.\.venv\Scripts\Activate.ps1
# Activate (macOS / Linux)
# source .venv/bin/activate

# Install with dev & build tools
pip install -e ".[dev,build]"

# Launch the desktop GUI
iphone-pull

# Or test immediately in sandboxed Demo Mode (no iPhone required)
iphone-pull --demo
```

## Building Standalone Releases (`.exe` / `.app` / Linux)

```bash
python scripts/build_release.py
```

- **Windows:** creates `dist/iPhonePull.exe`
- **macOS:** creates `dist/iPhone Pull.app`
- **Linux:** creates `dist/iPhonePull`

Pass `--onedir` for a faster-starting folder bundle instead of a single-file executable.

## CLI Usage

```bash
# List connected iPhones
iphone-pull-cli devices

# List Camera Roll videos
iphone-pull-cli list photos --match "*.MOV"

# Pull Voice Memos into a folder (copy only)
iphone-pull-cli pull voice -o ./my_memos --organize flat

# Pull & delete verified files from App Documents
iphone-pull-cli pull apps -o ./app_exports --delete

# Test the CLI in sandboxed Demo Mode
iphone-pull-cli --demo list photos
iphone-pull-cli --demo pull photos -o ./demo_out --limit 3 --dry-run
```

## Architecture

```text
src/pocketpull/
├── app.py                        # Desktop GUI entry point (`iphone-pull`)
├── cli.py                        # CLI entry point (`iphone-pull-cli`)
├── core/
│   ├── models.py                 # Dataclasses, sections, DateFilterSpec, MediaOrigin
│   ├── transfer.py               # Atomic Pull -> Verify -> Optional Delete & Delete Only engine
│   ├── thumbnails.py             # HEIC/JPEG/PNG decoding (Pillow + pillow-heif)
│   └── usbmux_setup.py           # Cross-platform Apple USB (usbmuxd) detection & installer helper
├── backends/
│   ├── base.py                   # Abstract DeviceBackend interface (extensible)
│   ├── ios_backend.py            # Cross-platform Apple USB backend (pymobiledevice3)
│   ├── windows_wpd_backend.py    # Windows native PTP/WPD backend (zero Apple drivers needed)
│   ├── composite_backend.py      # AutoDeviceBackend combining Apple USB + Windows WPD
│   └── demo_backend.py           # Sandboxed virtual iPhone for previews & tests
└── gui/
    ├── theme.py                  # Dark Qt stylesheet
    ├── workers.py                # Non-blocking QThread workers
    └── main_window.py            # Sections, filters, preview/video player, transfer dock, setup wizard
```

## Running Tests

```bash
pytest -v
```

## License

Licensed under `GPL-3.0-or-later` (compatible with `pymobiledevice3` and `PySide6`). See [CONTRIBUTING.md](CONTRIBUTING.md) to get involved!
