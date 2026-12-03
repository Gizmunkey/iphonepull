"""Tests for Windows WPD backend, AutoDeviceBackend routing, and HEIC/JPEG thumbnails."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from pocketpull.backends.base import BackendError
from pocketpull.backends.composite_backend import AutoDeviceBackend
from pocketpull.backends.demo_backend import DEMO_UDID, DemoDeviceBackend
from pocketpull.backends.windows_wpd_backend import (
    WindowsWpdBackend,
    _ole_date_to_datetime,
    is_wpd_available,
)
from pocketpull.core.models import FileSection
from pocketpull.core.thumbnails import generate_demo_image_bytes, render_thumbnail_bytes


def test_thumbnail_decoding_jpeg_png_and_heif() -> None:
    for fmt in ("JPEG", "PNG", "HEIF"):
        raw = generate_demo_image_bytes(f"Test {fmt}", (37, 99, 235), fmt=fmt)
        assert len(raw) > 100
        thumb = render_thumbnail_bytes(raw, max_size=128)
        assert thumb is not None
        assert thumb.startswith(b"\x89PNG\r\n\x1a\n")


def test_demo_backend_returns_real_thumbnails_for_photos(tmp_path: Path) -> None:
    backend = DemoDeviceBackend(root_dir=tmp_path / "sandbox")
    backend.connect(DEMO_UDID)
    photos = [f for f in backend.list_section_files(FileSection.PHOTOS_VIDEOS) if f.media_kind == "Photo"]
    assert len(photos) >= 4
    for photo in photos:
        thumb = backend.get_thumbnail(photo, max_size=200)
        assert thumb is not None, f"Expected thumbnail for {photo.name}"
        assert thumb.startswith(b"\x89PNG")


def test_wpd_ole_date_conversion() -> None:
    dt = _ole_date_to_datetime(46000.5)
    assert dt is not None
    assert dt.year >= 2025
    assert _ole_date_to_datetime(0.0) is None


def test_wpd_backend_lists_devices_and_guards_unsupported_sections() -> None:
    backend = WindowsWpdBackend()
    try:
        if sys.platform == "win32":
            assert is_wpd_available() is True
            devices = backend.list_devices()
            assert isinstance(devices, list)

        with pytest.raises(BackendError, match="Windows Native PTP/WPD"):
            backend.list_section_files(FileSection.VOICE_MEMOS)
    finally:
        backend.close()


def test_auto_backend_lists_without_crashing_when_usbmux_missing() -> None:
    backend = AutoDeviceBackend()
    try:
        # On Windows without Apple Devices installed, AutoDeviceBackend falls back
        # cleanly to WPD instead of raising a hard usbmuxd failure
        if sys.platform == "win32":
            devices = backend.list_devices()
            assert isinstance(devices, list)
    finally:
        backend.close()
