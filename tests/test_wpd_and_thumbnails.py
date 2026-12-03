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
from datetime import datetime
from pocketpull.core.models import DateFilterPreset, DateFilterSpec, FileSection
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


def test_date_filter_presets_and_folder_pruning() -> None:
    now = datetime(2026, 12, 2, 12, 0, 0)

    f30 = DateFilterSpec(DateFilterPreset.LAST_30_DAYS)
    assert f30.matches_datetime(datetime(2026, 11, 20), now=now) is True
    assert f30.matches_datetime(datetime(2026, 9, 1), now=now) is False
    assert f30.matches_folder_name("Internal Storage/202612_a", now=now) is True
    assert f30.matches_folder_name("Internal Storage/202611_a", now=now) is True
    assert f30.matches_folder_name("Internal Storage/202505_a", now=now) is False
    # Non-date folders must never be pruned
    assert f30.matches_folder_name("Internal Storage/DCIM/100APPLE", now=now) is True

    f3m = DateFilterSpec(DateFilterPreset.LAST_3_MONTHS)
    assert f3m.matches_folder_name("Internal Storage/202610_a", now=now) is True
    assert f3m.matches_folder_name("Internal Storage/202604_a", now=now) is False

    f6m = DateFilterSpec(DateFilterPreset.LAST_6_MONTHS)
    assert f6m.matches_folder_name("Internal Storage/202607_a", now=now) is True
    assert f6m.matches_folder_name("Internal Storage/202512_a", now=now) is False

    f1y = DateFilterSpec(DateFilterPreset.LAST_YEAR)
    assert f1y.matches_folder_name("Internal Storage/202601_a", now=now) is True
    assert f1y.matches_folder_name("Internal Storage/202410_a", now=now) is False

    f_yr = DateFilterSpec(DateFilterPreset.CUSTOM_YEAR, custom_year=2022)
    assert f_yr.matches_datetime(datetime(2022, 6, 15), now=now) is True
    assert f_yr.matches_datetime(datetime(2023, 1, 1), now=now) is False
    assert f_yr.matches_folder_name("Internal Storage/202208_a", now=now) is True
    assert f_yr.matches_folder_name("Internal Storage/202308_a", now=now) is False


def test_usbmux_setup_helpers() -> None:
    from pocketpull.core.usbmux_setup import (
        APPLE_DEVICES_MSSTORE_ID,
        get_usbmux_status,
        linux_install_command,
        windows_apple_devices_winget_cmd,
    )

    st = get_usbmux_status()
    assert isinstance(st.available, bool)
    assert len(st.summary) > 0
    assert len(st.detail) > 0

    cmd = windows_apple_devices_winget_cmd()
    assert APPLE_DEVICES_MSSTORE_ID in cmd
    assert "--source" in cmd and "msstore" in cmd

    distro, linux_cmd = linux_install_command()
    assert distro and "usbmuxd" in linux_cmd
