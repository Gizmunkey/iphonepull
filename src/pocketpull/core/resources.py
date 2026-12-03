"""Resource path helpers for source runs and PyInstaller standalone builds."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional


def get_asset_path(filename: str) -> Optional[Path]:
    """Locate a bundled asset under `assets/` in either source or PyInstaller mode."""
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "assets" / filename)
    # Editable source layout: src/pocketpull/core/resources.py -> repo_root/assets/
    repo_root = Path(__file__).resolve().parents[3]
    candidates.append(repo_root / "assets" / filename)

    for path in candidates:
        if path.exists():
            return path
    return None
