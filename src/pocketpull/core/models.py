"""Core data models for PocketPull."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
import re
from typing import Optional

_YYYYMM_RE = re.compile(r"(?:^|/)((?:19|20)\d{2})(0[1-9]|1[0-2])(?:[^0-9]|$)")
_IPHONE_CAMERA_STEM_RE = re.compile(r"^(?:IMG_E?\d{4,}|FullSizeRender|DSC_?\d{4,})$", re.IGNORECASE)
_IOS_SAVED_RANDOM_RE = re.compile(r"^[A-Z]{4}\d{4}$")
_SCREEN_RECORDING_RE = re.compile(r"^(?:RPReplay_|ScreenRecording_)", re.IGNORECASE)


class MediaOrigin(str, Enum):
    """Best-effort classification of where an iOS photo/video originated."""

    CAMERA = "camera"
    SCREENSHOT = "screenshot"
    SCREEN_RECORDING = "screen_recording"
    DOWNLOADED = "downloaded"
    EDIT_SIDECAR = "edit_sidecar"
    OTHER = "other"

    @property
    def label(self) -> str:
        return {
            MediaOrigin.CAMERA: "iPhone Camera",
            MediaOrigin.SCREENSHOT: "Screenshot",
            MediaOrigin.SCREEN_RECORDING: "Screen Recording",
            MediaOrigin.DOWNLOADED: "Downloaded / Saved",
            MediaOrigin.EDIT_SIDECAR: "Edit Metadata",
            MediaOrigin.OTHER: "Other / App File",
        }[self]


class DateFilterPreset(str, Enum):
    """Date range presets for filtering photos, videos, and files."""

    ALL = "all"
    LAST_30_DAYS = "last_30_days"
    LAST_3_MONTHS = "last_3_months"
    LAST_6_MONTHS = "last_6_months"
    LAST_YEAR = "last_year"
    CUSTOM_YEAR = "custom_year"

    @property
    def label(self) -> str:
        return {
            DateFilterPreset.ALL: "All Dates",
            DateFilterPreset.LAST_30_DAYS: "Last 30 Days",
            DateFilterPreset.LAST_3_MONTHS: "Last 3 Months",
            DateFilterPreset.LAST_6_MONTHS: "Last 6 Months",
            DateFilterPreset.LAST_YEAR: "Last Year",
            DateFilterPreset.CUSTOM_YEAR: "Custom Year...",
        }[self]


@dataclass(frozen=True, slots=True)
class DateFilterSpec:
    """Resolved date filter used both for UI filtering and WPD folder pruning."""

    preset: DateFilterPreset = DateFilterPreset.ALL
    custom_year: Optional[int] = None

    def bounds(self, now: Optional[datetime] = None) -> tuple[Optional[datetime], Optional[datetime]]:
        ref = now or datetime.now()
        if self.preset == DateFilterPreset.ALL:
            return None, None
        if self.preset == DateFilterPreset.LAST_30_DAYS:
            return ref - timedelta(days=30), ref
        if self.preset == DateFilterPreset.LAST_3_MONTHS:
            return ref - timedelta(days=92), ref
        if self.preset == DateFilterPreset.LAST_6_MONTHS:
            return ref - timedelta(days=183), ref
        if self.preset == DateFilterPreset.LAST_YEAR:
            return ref - timedelta(days=366), ref
        if self.preset == DateFilterPreset.CUSTOM_YEAR and self.custom_year is not None:
            start = datetime(self.custom_year, 1, 1, 0, 0, 0)
            end = datetime(self.custom_year, 12, 31, 23, 59, 59)
            return start, end
        return None, None

    def matches_datetime(self, dt: Optional[datetime], now: Optional[datetime] = None) -> bool:
        if self.preset == DateFilterPreset.ALL:
            return True
        if dt is None:
            return False
        start, end = self.bounds(now)
        if start is not None and dt < start:
            return False
        if end is not None and dt > end:
            return False
        return True

    def matches_folder_name(self, folder_name: str, now: Optional[datetime] = None) -> bool:
        """Return False only if `folder_name` encodes a YYYYMM month clearly outside the date range."""
        if self.preset == DateFilterPreset.ALL:
            return True
        m = _YYYYMM_RE.search(folder_name.replace("\\", "/"))
        if not m:
            # Non-date folder (e.g., Internal Storage, DCIM, 100APPLE) — must still inspect
            return True
        year = int(m.group(1))
        month = int(m.group(2))
        month_start = datetime(year, month, 1)
        if month == 12:
            month_end = datetime(year + 1, 1, 1) - timedelta(seconds=1)
        else:
            month_end = datetime(year, month + 1, 1) - timedelta(seconds=1)

        start, end = self.bounds(now)
        # 2-day buffer around month edges avoids timezone drift missing boundary photos
        buf = timedelta(days=2)
        if start is not None and (month_end + buf) < start:
            return False
        if end is not None and (month_start - buf) > end:
            return False
        return True


class FileSection(str, Enum):
    """Logical file sections displayed in the sidebar."""

    PHOTOS_VIDEOS = "photos_videos"
    VOICE_MEMOS = "voice_memos"
    APP_DOCUMENTS = "app_documents"
    DOWNLOADS_MEDIA = "downloads_media"
    ALL_USB_FILES = "all_usb_files"

    @property
    def label(self) -> str:
        return {
            FileSection.PHOTOS_VIDEOS: "Photos & Videos",
            FileSection.VOICE_MEMOS: "Voice Memos",
            FileSection.APP_DOCUMENTS: "App Documents",
            FileSection.DOWNLOADS_MEDIA: "Downloads & Media",
            FileSection.ALL_USB_FILES: "All USB Files",
        }[self]

    @property
    def description(self) -> str:
        return {
            FileSection.PHOTOS_VIDEOS: "Camera Roll photos, videos, and Live Photo companions (/DCIM)",
            FileSection.VOICE_MEMOS: "Recorded voice memos and audio files (/Recordings)",
            FileSection.APP_DOCUMENTS: "Files shared by apps supporting File Sharing / Files app",
            FileSection.DOWNLOADS_MEDIA: "Downloads, Books, Purchases, and other user media folders",
            FileSection.ALL_USB_FILES: "Browse all USB-accessible AFC directories on the device",
        }[self]


class OrganizationMode(str, Enum):
    """How pulled files are arranged in the destination folder."""

    PRESERVE_STRUCTURE = "preserve"
    FLAT = "flat"
    BY_DATE = "by_date"

    @property
    def label(self) -> str:
        return {
            OrganizationMode.PRESERVE_STRUCTURE: "Keep device folder structure",
            OrganizationMode.FLAT: "Flat (all in one folder)",
            OrganizationMode.BY_DATE: "Organize by Year / Month (YYYY-MM)",
        }[self]


class CollisionPolicy(str, Enum):
    """How to handle existing files at the destination path."""

    RENAME = "rename"
    SKIP = "skip"
    OVERWRITE = "overwrite"

    @property
    def label(self) -> str:
        return {
            CollisionPolicy.RENAME: "Keep both (auto-rename)",
            CollisionPolicy.SKIP: "Skip existing",
            CollisionPolicy.OVERWRITE: "Overwrite existing",
        }[self]


@dataclass(slots=True)
class DeviceInfo:
    """Represents a connected iOS device (or demo device)."""

    udid: str
    name: str
    product_type: str = ""
    product_version: str = ""
    connection_type: str = "USB"
    total_disk_bytes: Optional[int] = None
    free_disk_bytes: Optional[int] = None
    is_demo: bool = False
    backend_kind: str = "ios_usb"

    @property
    def display_title(self) -> str:
        parts = [self.name]
        if self.product_version:
            parts.append(f"iOS {self.product_version}")
        if self.is_demo:
            parts.append("Demo")
        else:
            parts.append(self.connection_type)
        return " · ".join(parts)

    @property
    def used_disk_bytes(self) -> Optional[int]:
        if self.total_disk_bytes is None or self.free_disk_bytes is None:
            return None
        return max(0, self.total_disk_bytes - self.free_disk_bytes)


@dataclass(slots=True)
class AppContainer:
    """An installed iOS app exposing documents via HouseArrest."""

    bundle_id: str
    display_name: str
    version: str = ""
    documents_only: bool = True


@dataclass(slots=True)
class RemoteFile:
    """A single file located on the iPhone."""

    remote_path: str
    name: str
    size: int
    modified_at: Optional[datetime]
    section: FileSection
    relative_path: str
    source_label: str = ""
    app_bundle_id: Optional[str] = None
    object_id: Optional[str] = None
    is_dir: bool = False

    @property
    def extension(self) -> str:
        return Path(self.name).suffix.lower()

    @property
    def media_kind(self) -> str:
        ext = self.extension
        if ext in {".jpg", ".jpeg", ".heic", ".heif", ".png", ".gif", ".webp", ".dng", ".raw", ".tiff", ".tif", ".bmp"}:
            return "Photo"
        if ext in {".mov", ".mp4", ".m4v", ".avi", ".mkv", ".3gp"}:
            return "Video"
        if ext in {".m4a", ".mp3", ".wav", ".aac", ".flac", ".ogg", ".caf", ".aiff"}:
            return "Audio"
        if ext in {".aae", ".xmp"}:
            return "Edit/Meta"
        if ext in {".pdf", ".doc", ".docx", ".txt", ".md", ".rtf", ".csv", ".xlsx", ".pptx", ".epub"}:
            return "Document"
        if ext in {".zip", ".tar", ".gz", ".7z", ".rar"}:
            return "Archive"
        return "File"

    @property
    def media_origin(self) -> MediaOrigin:
        """Classify whether a media file is an iPhone Camera shot, Screenshot, Screen Recording, or Downloaded/Saved."""
        ext = self.extension
        stem = Path(self.name).stem
        low_name = self.name.lower()

        if ext in {".aae", ".xmp"}:
            return MediaOrigin.EDIT_SIDECAR

        if self.media_kind not in {"Photo", "Video"}:
            return MediaOrigin.OTHER

        # Screen recordings (iOS ReplayKit)
        if _SCREEN_RECORDING_RE.match(stem) or "screen recording" in low_name:
            return MediaOrigin.SCREEN_RECORDING

        # Screenshots: iOS saves screenshots as IMG_####.PNG (camera never produces PNG)
        if "screenshot" in low_name or (ext == ".png" and _IPHONE_CAMERA_STEM_RE.match(stem)):
            return MediaOrigin.SCREENSHOT

        # Explicit downloaded / saved / third-party media patterns:
        # - 4 random letters + 4 digits (e.g. CQQV0258.JPG, QXRO0067.MOV) assigned by iOS to saved media
        # - Formats the iPhone camera never shoots natively (.mp4, .gif, .webp, .bmp, non-IMG .png)
        if _IOS_SAVED_RANDOM_RE.match(stem):
            return MediaOrigin.DOWNLOADED
        if ext in {".gif", ".webp", ".bmp", ".mp4", ".m4v", ".avi", ".mkv", ".png"}:
            return MediaOrigin.DOWNLOADED

        # Standard iPhone Camera naming (IMG_1234.HEIC / .JPG / .MOV / .DNG, IMG_E1234.JPG)
        if _IPHONE_CAMERA_STEM_RE.match(stem):
            return MediaOrigin.CAMERA

        return MediaOrigin.DOWNLOADED


@dataclass(slots=True)
class TransferOptions:
    """Configuration for a pull (and optional delete) or delete-only job."""

    destination_dir: Path
    delete_after_transfer: bool = False
    delete_only: bool = False
    verify_size: bool = True
    organization: OrganizationMode = OrganizationMode.PRESERVE_STRUCTURE
    collision_policy: CollisionPolicy = CollisionPolicy.RENAME
    dry_run: bool = False


class TransferStatus(str, Enum):
    """Result state for an individual transferred file."""

    COPIED = "copied"
    MOVED = "moved"  # copied, verified, and deleted from iPhone
    DELETED_ONLY = "deleted_only"  # deleted directly from iPhone without copying
    SKIPPED = "skipped"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(slots=True)
class TransferItemResult:
    """Outcome of transferring a single RemoteFile."""

    remote_file: RemoteFile
    status: TransferStatus
    local_path: Optional[Path] = None
    bytes_transferred: int = 0
    verified: bool = False
    deleted_remote: bool = False
    error: Optional[str] = None


@dataclass(slots=True)
class TransferSummary:
    """Aggregate summary of a completed transfer job."""

    results: list[TransferItemResult] = field(default_factory=list)
    cancelled: bool = False

    @property
    def total_files(self) -> int:
        return len(self.results)

    @property
    def succeeded_count(self) -> int:
        return sum(
            1
            for r in self.results
            if r.status in {TransferStatus.COPIED, TransferStatus.MOVED, TransferStatus.DELETED_ONLY}
        )

    @property
    def deleted_count(self) -> int:
        return sum(1 for r in self.results if r.deleted_remote)

    @property
    def skipped_count(self) -> int:
        return sum(1 for r in self.results if r.status == TransferStatus.SKIPPED)

    @property
    def failed_count(self) -> int:
        return sum(1 for r in self.results if r.status == TransferStatus.FAILED)

    @property
    def total_bytes(self) -> int:
        return sum(r.bytes_transferred for r in self.results)


def format_bytes(num_bytes: int) -> str:
    """Format byte count as human-readable text."""
    if num_bytes < 0:
        return "0 B"
    units = ("B", "KB", "MB", "GB", "TB")
    value = float(num_bytes)
    for unit in units:
        if value < 1024.0 or unit == units[-1]:
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.2f} {unit}"
        value /= 1024.0
    return f"{num_bytes} B"
