# Contributing to PocketPull

Contributions, bug reports, and feature ideas are very welcome!

## Development Setup

1. Ensure Python 3.10+ is installed.
2. Create a virtual environment and install with dev dependencies:
   ```bash
   python -m venv .venv
   pip install -e ".[dev]"
   ```
3. Run the test suite:
   ```bash
   pytest
   ```
4. Test the GUI without needing a physical iPhone plugged in:
   ```bash
   pocketpull --demo
   ```

## Ideas for Contributions

- **Alternative Backends:** Implement `DeviceBackend` (`src/pocketpull/backends/base.py`) for native PTP/WPD (Windows Portable Devices) or macOS ImageCaptureCore so Camera Roll deletions also update the Photos library natively.
- **Thumbnail Previews:** Add lazy HEIC/JPG thumbnail previews in the Photos & Videos section.
- **Date Range & Size Filters:** Add quick presets (e.g., "Videos > 100 MB", "Older than 6 months").
- **Packaging:** Add PyInstaller / Briefcase build scripts for one-click Windows `.exe`, macOS `.app`, and Linux AppImage releases.

## Safety Guidelines

Any change touching `src/pocketpull/core/transfer.py` or `delete_file` implementations **must** preserve the core invariant:

> Never delete a remote file on the iPhone unless the local copy has been completely written, size-verified on disk, and atomically placed at its final destination.
