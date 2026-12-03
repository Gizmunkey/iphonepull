"""Cross-platform release builder for PocketPull using PyInstaller.

Usage:
    python scripts/build_release.py            # Builds dist/PocketPull.exe (Windows) / .app (macOS) / binary (Linux)
    python scripts/build_release.py --onedir   # Builds folder bundle dist/PocketPull/
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = ROOT / "packaging" / "pocketpull.spec"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build standalone PocketPull release via PyInstaller")
    parser.add_argument(
        "--onedir",
        action="store_true",
        help="Build a directory bundle instead of a single-file executable",
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        default=True,
        help="Clean PyInstaller cache before building (default: True)",
    )
    args = parser.parse_args(argv)

    env = os.environ.copy()
    env["POCKETPULL_ONEFILE"] = "0" if args.onedir else "1"

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--distpath",
        str(ROOT / "dist"),
        "--workpath",
        str(ROOT / "build" / "pyinstaller"),
    ]
    if args.clean:
        cmd.append("--clean")
    cmd.append(str(SPEC_PATH))

    print(f"Building iPhone Pull ({'onedir' if args.onedir else 'onefile'})...")
    print("Command:", " ".join(cmd))
    result = subprocess.run(cmd, cwd=str(ROOT), env=env)
    if result.returncode != 0:
        return result.returncode

    if sys.platform == "win32":
        artifact = ROOT / "dist" / ("iPhonePull/iPhonePull.exe" if args.onedir else "iPhonePull.exe")
    elif sys.platform == "darwin":
        artifact = ROOT / "dist" / "iPhone Pull.app"
    else:
        artifact = ROOT / "dist" / ("iPhonePull/iPhonePull" if args.onedir else "iPhonePull")

    print(f"\nBuild succeeded! Output: {artifact}")
    if artifact.exists() and artifact.is_file():
        size_mb = artifact.stat().st_size / (1024 * 1024)
        print(f"Executable size: {size_mb:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
