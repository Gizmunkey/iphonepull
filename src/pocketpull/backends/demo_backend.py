"""Sandboxed Demo iPhone backend for testing, previews, and automated tests."""

from __future__ import annotations

import shutil
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, Optional

from pocketpull.backends.base import BackendError, DeviceBackend, ProgressCallback
from pocketpull.core.models import AppContainer, DateFilterSpec, DeviceInfo, FileSection, RemoteFile

DEMO_UDID = "DEMO-IPHONE-16-PRO-0001"


class DemoDeviceBackend(DeviceBackend):
    """Simulates a connected iPhone backed by a temporary local filesystem.

    Supports full listing, streaming copy, and real deletion inside the temp sandbox
    so users and tests can exercise every feature safely without touching a real phone.
    """

    def __init__(self, root_dir: Optional[Path] = None) -> None:
        self._owns_temp = root_dir is None
        self._root = root_dir if root_dir is not None else Path(tempfile.mkdtemp(prefix="pocketpull_demo_"))
        self._connected_device: Optional[DeviceInfo] = None
        self._apps = [
            AppContainer(bundle_id="org.videolan.vlc-ios", display_name="VLC for Mobile", version="3.6.0"),
            AppContainer(bundle_id="com.apple.mobilegarageband", display_name="GarageBand", version="2.3.16"),
            AppContainer(bundle_id="com.readdle.PDFExpert5", display_name="PDF Expert", version="7.12.2"),
        ]
        self._seed_demo_files()

    @property
    def sandbox_root(self) -> Path:
        return self._root

    def _seed_demo_files(self) -> None:
        afc_root = self._root / "afc"
        apps_root = self._root / "apps"
        if afc_root.exists():
            return

        now = datetime.now()
        sample_files: list[tuple[Path, int, int]] = [
            # Photos & Videos (/DCIM)
            (afc_root / "DCIM/100APPLE/IMG_0142.HEIC", 2_450_120, 1),
            (afc_root / "DCIM/100APPLE/IMG_0142.MOV", 3_120_800, 1),
            (afc_root / "DCIM/100APPLE/IMG_0143.JPG", 1_840_500, 2),
            (afc_root / "DCIM/100APPLE/IMG_0143.AAE", 2_140, 2),
            (afc_root / "DCIM/100APPLE/IMG_0144.MOV", 14_200_000, 3),
            (afc_root / "DCIM/101APPLE/IMG_0201.HEIC", 3_110_400, 15),
            (afc_root / "DCIM/101APPLE/IMG_0202.PNG", 940_220, 20),
            (afc_root / "DCIM/101APPLE/IMG_0203.PNG", 720_100, 21),
            (afc_root / "DCIM/101APPLE/CQQV0258.JPG", 580_000, 18),
            (afc_root / "DCIM/101APPLE/QXRO0067.MOV", 4_450_000, 22),
            (afc_root / "DCIM/101APPLE/RPReplay_Final1730001234.MP4", 6_150_000, 25),
            (afc_root / "DCIM/101APPLE/IMG_0205.MP4", 8_650_000, 35),
            # Voice Memos (/Recordings)
            (afc_root / "Recordings/20261128 091502-Meeting Notes.m4a", 1_420_000, 4),
            (afc_root / "Recordings/20261115 184410-Guitar Riff Idea.m4a", 780_500, 17),
            (afc_root / "Recordings/20261002 110233-Quick Reminder.m4a", 310_200, 61),
            # Downloads & Media
            (afc_root / "Downloads/Flight_Boarding_Pass.pdf", 425_000, 5),
            (afc_root / "Downloads/Podcast_Episode_42.mp3", 5_210_000, 10),
            (afc_root / "Books/Field_Guide_Sample.epub", 1_150_000, 45),
            (afc_root / "Purchases/Ringtone_Custom.m4r", 240_000, 90),
            # Extra USB / AFC files
            (afc_root / "PhotoData/Metadata_Note.txt", 4_096, 12),
            # App Documents (HouseArrest)
            (apps_root / "org.videolan.vlc-ios/Documents/Roadtrip_4K_Clip.mp4", 9_450_000, 6),
            (apps_root / "org.videolan.vlc-ios/Documents/Subtitles/Roadtrip.srt", 12_800, 6),
            (apps_root / "com.apple.mobilegarageband/Documents/Synth_Demo_Mix.wav", 4_800_000, 14),
            (apps_root / "com.readdle.PDFExpert5/Documents/Tax_Receipts_2026.pdf", 890_000, 8),
            (apps_root / "com.readdle.PDFExpert5/Documents/Contracts/NDA_Signed.pdf", 315_000, 25),
        ]

        # Seed real images for Demo photos so thumbnail previews work out of the box
        demo_images: dict[str, tuple[tuple[int, int, int], str]] = {
            "IMG_0142.HEIC": ((37, 99, 235), "HEIF"),
            "IMG_0143.JPG": ((234, 88, 12), "JPEG"),
            "IMG_0201.HEIC": ((16, 185, 129), "HEIF"),
            "IMG_0202.PNG": ((139, 92, 246), "PNG"),
            "IMG_0203.PNG": ((236, 72, 153), "PNG"),
            "CQQV0258.JPG": ((245, 158, 11), "JPEG"),
        }

        chunk = (b"POCKETPULL_DEMO_DATA_" * 512)
        for path, raw_size, days_ago in sample_files:
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.name in demo_images:
                accent, fmt = demo_images[path.name]
                try:
                    from pocketpull.core.thumbnails import generate_demo_image_bytes

                    img_bytes = generate_demo_image_bytes(path.name, accent, fmt=fmt)
                    path.write_bytes(img_bytes)
                except Exception:
                    path.write_bytes(chunk[: min(len(chunk), raw_size)])
            else:
                # Keep demo non-image files fast (max ~1.2 MB each) while preserving variety
                size = min(raw_size, 1_200_000) if raw_size > 1_200_000 else raw_size
                with path.open("wb") as fh:
                    remaining = size
                    while remaining > 0:
                        piece = chunk[: min(len(chunk), remaining)]
                        fh.write(piece)
                        remaining -= len(piece)
            mtime = (now - timedelta(days=days_ago)).timestamp()
            try:
                import os
                os.utime(path, (mtime, mtime))
            except OSError:
                pass

    def cleanup(self) -> None:
        if self._owns_temp and self._root.exists():
            shutil.rmtree(self._root, ignore_errors=True)

    def list_devices(self) -> list[DeviceInfo]:
        return [
            DeviceInfo(
                udid=DEMO_UDID,
                name="Alex's iPhone 16 Pro (Demo)",
                product_type="iPhone17,1",
                product_version="18.2",
                connection_type="Demo Sandbox",
                total_disk_bytes=256 * 1024**3,
                free_disk_bytes=84 * 1024**3,
                is_demo=True,
            )
        ]

    def connect(self, udid: str) -> DeviceInfo:
        for dev in self.list_devices():
            if dev.udid == udid:
                self._connected_device = dev
                return dev
        raise BackendError(f"Demo device not found: {udid}")

    def disconnect(self) -> None:
        self._connected_device = None

    def current_device(self) -> Optional[DeviceInfo]:
        return self._connected_device

    def list_file_sharing_apps(self) -> list[AppContainer]:
        return list(self._apps)

    def _scan_dir(
        self,
        local_base: Path,
        remote_prefix: str,
        section: FileSection,
        source_label: str,
        app_bundle_id: Optional[str] = None,
    ) -> list[RemoteFile]:
        results: list[RemoteFile] = []
        if not local_base.exists():
            return results
        for item in sorted(local_base.rglob("*")):
            if not item.is_file():
                continue
            rel = item.relative_to(local_base).as_posix()
            st = item.stat()
            remote_path = f"{remote_prefix.rstrip('/')}/{rel}"
            rel_with_prefix = (
                f"{source_label}/{rel}" if app_bundle_id else remote_path.lstrip("/")
            )
            results.append(
                RemoteFile(
                    remote_path=remote_path,
                    name=item.name,
                    size=st.st_size,
                    modified_at=datetime.fromtimestamp(st.st_mtime),
                    section=section,
                    relative_path=rel_with_prefix,
                    source_label=source_label,
                    app_bundle_id=app_bundle_id,
                )
            )
        return results

    def list_section_files(
        self,
        section: FileSection,
        app_bundle_id: Optional[str] = None,
        root_path: Optional[str] = None,
        progress_cb: Optional[Callable[[str], None]] = None,
        batch_cb: Optional[Callable[[list[RemoteFile]], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
        date_filter: Optional[DateFilterSpec] = None,
    ) -> list[RemoteFile]:
        afc_root = self._root / "afc"
        apps_root = self._root / "apps"

        if progress_cb:
            progress_cb(f"Scanning {section.label}...")

        if section == FileSection.PHOTOS_VIDEOS:
            return self._scan_dir(afc_root / "DCIM", "/DCIM", section, "Camera Roll")

        if section == FileSection.VOICE_MEMOS:
            return self._scan_dir(afc_root / "Recordings", "/Recordings", section, "Voice Memos")

        if section == FileSection.DOWNLOADS_MEDIA:
            files: list[RemoteFile] = []
            for folder in ("Downloads", "Books", "Purchases"):
                files.extend(
                    self._scan_dir(afc_root / folder, f"/{folder}", section, folder)
                )
            return files

        if section == FileSection.APP_DOCUMENTS:
            files = []
            apps = [a for a in self._apps if app_bundle_id is None or a.bundle_id == app_bundle_id]
            for app in apps:
                docs_dir = apps_root / app.bundle_id / "Documents"
                files.extend(
                    self._scan_dir(
                        docs_dir,
                        "/Documents",
                        section,
                        app.display_name,
                        app_bundle_id=app.bundle_id,
                    )
                )
            return files

        # ALL_USB_FILES
        sub = (root_path or "/").strip("/")
        target = afc_root / sub if sub else afc_root
        prefix = f"/{sub}" if sub else ""
        return self._scan_dir(target, prefix, section, "USB AFC")

    def _resolve_local_backing(self, remote_file: RemoteFile) -> Path:
        rel = remote_file.remote_path.lstrip("/")
        if remote_file.app_bundle_id:
            return self._root / "apps" / remote_file.app_bundle_id / rel
        return self._root / "afc" / rel

    def pull_file(
        self,
        remote_file: RemoteFile,
        local_dest: Path,
        progress_cb: Optional[ProgressCallback] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> int:
        src = self._resolve_local_backing(remote_file)
        if not src.exists():
            raise BackendError(f"Remote demo file not found: {remote_file.remote_path}")

        total = src.stat().st_size
        written = 0
        chunk_size = 128 * 1024
        with src.open("rb") as fin, local_dest.open("wb") as fout:
            while True:
                if cancel_check and cancel_check():
                    break
                buf = fin.read(chunk_size)
                if not buf:
                    break
                fout.write(buf)
                written += len(buf)
                if progress_cb:
                    progress_cb(written, total)
        return written

    def delete_file(self, remote_file: RemoteFile) -> None:
        src = self._resolve_local_backing(remote_file)
        if not src.exists():
            raise BackendError(f"Remote demo file already missing: {remote_file.remote_path}")
        src.unlink()

    def get_thumbnail(self, remote_file: RemoteFile, max_size: int = 360) -> Optional[bytes]:
        if remote_file.media_kind == "Photo":
            src = self._resolve_local_backing(remote_file)
            if not src.exists():
                return None
            from pocketpull.core.thumbnails import render_thumbnail_bytes

            return render_thumbnail_bytes(src.read_bytes(), max_size=max_size)
        if remote_file.media_kind == "Video":
            from pocketpull.core.thumbnails import generate_demo_image_bytes, render_thumbnail_bytes

            raw = generate_demo_image_bytes(f"Video · {remote_file.name}", (99, 102, 241), fmt="PNG")
            return render_thumbnail_bytes(raw, max_size=max_size)
        return None
