"""Tests for the verified Pull-and-Delete transfer engine and Demo backend."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

import pytest

from pocketpull.backends.base import BackendError, DeviceBackend, ProgressCallback
from pocketpull.backends.demo_backend import DEMO_UDID, DemoDeviceBackend
from pocketpull.core.models import (
    AppContainer,
    CollisionPolicy,
    DeviceInfo,
    FileSection,
    MediaOrigin,
    OrganizationMode,
    RemoteFile,
    TransferOptions,
    TransferStatus,
)
from pocketpull.core.transfer import TransferCallbacks, TransferEngine, sanitize_segment


class CorruptingBackend(DemoDeviceBackend):
    """Test backend that simulates a truncated/corrupted USB transfer."""

    def pull_file(
        self,
        remote_file: RemoteFile,
        local_dest: Path,
        progress_cb: Optional[ProgressCallback] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> int:
        # Write fewer bytes than remote_file.size to simulate a dropped USB cable
        truncated = b"CORRUPT_SHORT_DATA"
        local_dest.write_bytes(truncated)
        if progress_cb:
            progress_cb(len(truncated), remote_file.size)
        return len(truncated)


def test_demo_backend_lists_all_sections(tmp_path: Path) -> None:
    backend = DemoDeviceBackend(root_dir=tmp_path / "sandbox")
    devices = backend.list_devices()
    assert len(devices) == 1
    assert devices[0].udid == DEMO_UDID

    connected = backend.connect(DEMO_UDID)
    assert connected.is_demo is True

    apps = backend.list_file_sharing_apps()
    assert len(apps) >= 3

    for section in FileSection:
        files = backend.list_section_files(section)
        assert len(files) > 0, f"Expected demo files in section {section}"


def test_copy_only_preserves_remote_files(tmp_path: Path) -> None:
    backend = DemoDeviceBackend(root_dir=tmp_path / "sandbox")
    backend.connect(DEMO_UDID)
    photos = backend.list_section_files(FileSection.PHOTOS_VIDEOS)
    selected = photos[:2]

    out_dir = tmp_path / "exports"
    engine = TransferEngine(backend)
    summary = engine.run(
        selected,
        TransferOptions(
            destination_dir=out_dir,
            delete_after_transfer=False,
            organization=OrganizationMode.PRESERVE_STRUCTURE,
        ),
    )

    assert summary.succeeded_count == 2
    assert summary.deleted_count == 0
    assert summary.failed_count == 0
    for res in summary.results:
        assert res.status == TransferStatus.COPIED
        assert res.local_path is not None and res.local_path.exists()
        assert res.local_path.stat().st_size == res.remote_file.size

    # Verify files still exist on the iPhone
    remaining = backend.list_section_files(FileSection.PHOTOS_VIDEOS)
    assert len(remaining) == len(photos)


def test_pull_and_delete_removes_verified_remote_files(tmp_path: Path) -> None:
    backend = DemoDeviceBackend(root_dir=tmp_path / "sandbox")
    backend.connect(DEMO_UDID)
    memos = backend.list_section_files(FileSection.VOICE_MEMOS)
    assert len(memos) >= 2
    target = memos[0]

    out_dir = tmp_path / "exports"
    engine = TransferEngine(backend)
    summary = engine.run(
        [target],
        TransferOptions(
            destination_dir=out_dir,
            delete_after_transfer=True,
            organization=OrganizationMode.FLAT,
        ),
    )

    assert summary.succeeded_count == 1
    assert summary.deleted_count == 1
    assert summary.failed_count == 0
    assert summary.results[0].status == TransferStatus.MOVED
    assert (out_dir / target.name).exists()
    assert (out_dir / target.name).stat().st_size == target.size

    # Confirm deleted on device
    after = backend.list_section_files(FileSection.VOICE_MEMOS)
    assert len(after) == len(memos) - 1
    assert all(f.remote_path != target.remote_path for f in after)


def test_failed_verification_never_deletes_remote_file(tmp_path: Path) -> None:
    backend = CorruptingBackend(root_dir=tmp_path / "sandbox")
    backend.connect(DEMO_UDID)
    memos = backend.list_section_files(FileSection.VOICE_MEMOS)
    target = memos[0]

    out_dir = tmp_path / "exports"
    engine = TransferEngine(backend)
    summary = engine.run(
        [target],
        TransferOptions(
            destination_dir=out_dir,
            delete_after_transfer=True,
            organization=OrganizationMode.FLAT,
        ),
    )

    assert summary.failed_count == 1
    assert summary.deleted_count == 0
    assert summary.results[0].status == TransferStatus.FAILED
    assert "Size verification failed" in (summary.results[0].error or "")
    # Final file and .part file must NOT exist
    assert not (out_dir / target.name).exists()
    assert list(out_dir.glob("*.part")) == []
    # Remote file MUST still be intact on the device!
    after = backend.list_section_files(FileSection.VOICE_MEMOS)
    assert len(after) == len(memos)


def test_skip_collision_never_deletes_remote_file(tmp_path: Path) -> None:
    backend = DemoDeviceBackend(root_dir=tmp_path / "sandbox")
    backend.connect(DEMO_UDID)
    downloads = backend.list_section_files(FileSection.DOWNLOADS_MEDIA)
    target = downloads[0]

    out_dir = tmp_path / "exports"
    out_dir.mkdir(parents=True)
    existing = out_dir / target.name
    existing.write_bytes(b"preexisting-different-content")

    engine = TransferEngine(backend)
    summary = engine.run(
        [target],
        TransferOptions(
            destination_dir=out_dir,
            delete_after_transfer=True,
            organization=OrganizationMode.FLAT,
            collision_policy=CollisionPolicy.SKIP,
        ),
    )

    assert summary.skipped_count == 1
    assert summary.deleted_count == 0
    assert existing.read_bytes() == b"preexisting-different-content"
    assert len(backend.list_section_files(FileSection.DOWNLOADS_MEDIA)) == len(downloads)


def test_rename_collision_and_by_date_organization(tmp_path: Path) -> None:
    backend = DemoDeviceBackend(root_dir=tmp_path / "sandbox")
    backend.connect(DEMO_UDID)
    app_files = backend.list_section_files(FileSection.APP_DOCUMENTS)
    target = app_files[0]

    out_dir = tmp_path / "exports"
    engine = TransferEngine(backend)

    # First pull (BY_DATE)
    s1 = engine.run(
        [target],
        TransferOptions(
            destination_dir=out_dir,
            organization=OrganizationMode.BY_DATE,
            collision_policy=CollisionPolicy.RENAME,
        ),
    )
    assert s1.succeeded_count == 1
    first_path = s1.results[0].local_path
    assert first_path is not None and first_path.exists()

    # Second pull of same file -> auto-renamed `(1)`
    s2 = engine.run(
        [target],
        TransferOptions(
            destination_dir=out_dir,
            organization=OrganizationMode.BY_DATE,
            collision_policy=CollisionPolicy.RENAME,
        ),
    )
    assert s2.succeeded_count == 1
    second_path = s2.results[0].local_path
    assert second_path is not None and second_path.exists()
    assert second_path != first_path
    assert "(1)" in second_path.name


def test_dry_run_makes_no_changes(tmp_path: Path) -> None:
    backend = DemoDeviceBackend(root_dir=tmp_path / "sandbox")
    backend.connect(DEMO_UDID)
    files = backend.list_section_files(FileSection.VOICE_MEMOS)

    out_dir = tmp_path / "dry_exports"
    engine = TransferEngine(backend)
    summary = engine.run(
        files,
        TransferOptions(
            destination_dir=out_dir,
            delete_after_transfer=True,
            dry_run=True,
        ),
    )

    assert summary.succeeded_count == len(files)
    assert summary.deleted_count == 0
    assert not out_dir.exists()
    assert len(backend.list_section_files(FileSection.VOICE_MEMOS)) == len(files)


def test_sanitize_segment_prevents_traversal() -> None:
    assert sanitize_segment("..") == "_"
    assert sanitize_segment("bad:name*file?.jpg") == "bad_name_file_.jpg"


def test_media_origin_classification() -> None:
    def _rf(name: str) -> RemoteFile:
        return RemoteFile(
            remote_path=f"/DCIM/100APPLE/{name}",
            name=name,
            size=1024,
            modified_at=None,
            section=FileSection.PHOTOS_VIDEOS,
            relative_path=f"DCIM/100APPLE/{name}",
        )

    assert _rf("IMG_2272.JPG").media_origin == MediaOrigin.CAMERA
    assert _rf("IMG_0142.HEIC").media_origin == MediaOrigin.CAMERA
    assert _rf("IMG_2104.MOV").media_origin == MediaOrigin.CAMERA
    assert _rf("IMG_E1234.JPG").media_origin == MediaOrigin.CAMERA
    assert _rf("IMG_2264.PNG").media_origin == MediaOrigin.SCREENSHOT
    assert _rf("RPReplay_Final1730001234.MP4").media_origin == MediaOrigin.SCREEN_RECORDING
    assert _rf("CQQV0258.JPG").media_origin == MediaOrigin.DOWNLOADED
    assert _rf("QXRO0067.MOV").media_origin == MediaOrigin.DOWNLOADED
    assert _rf("funny_meme.gif").media_origin == MediaOrigin.DOWNLOADED
    assert _rf("IMG_2055.MP4").media_origin == MediaOrigin.DOWNLOADED
    assert _rf("IMG_1980.AAE").media_origin == MediaOrigin.EDIT_SIDECAR


def test_delete_only_deletes_without_creating_local_copy(tmp_path: Path) -> None:
    backend = DemoDeviceBackend(root_dir=tmp_path / "sandbox")
    backend.connect(DEMO_UDID)
    photos = backend.list_section_files(FileSection.PHOTOS_VIDEOS)
    screenshots = [f for f in photos if f.media_origin == MediaOrigin.SCREENSHOT]
    assert len(screenshots) >= 1
    target = screenshots[0]

    unused_out = tmp_path / "should_not_exist"
    engine = TransferEngine(backend)
    summary = engine.run(
        [target],
        TransferOptions(destination_dir=unused_out, delete_only=True),
    )

    assert summary.deleted_count == 1
    assert summary.failed_count == 0
    assert summary.results[0].status == TransferStatus.DELETED_ONLY
    assert not unused_out.exists()
    remaining = backend.list_section_files(FileSection.PHOTOS_VIDEOS)
    assert all(f.remote_path != target.remote_path for f in remaining)
