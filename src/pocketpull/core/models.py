"""Core data models for PocketPull."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Optional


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


@dataclass(slots=True)
class TransferOptions:
    """Configuration for a pull (and optional delete) job."""

    destination_dir: Path
    delete_after_transfer: bool = False
    verify_size: bool = True
    organization: OrganizationMode = OrganizationMode.PRESERVE_STRUCTURE
    collision_policy: CollisionPolicy = CollisionPolicy.RENAME
    dry_run: bool = False


class TransferStatus(str, Enum):
    """Result state for an individual transferred file."""

    COPIED = "copied"
    MOVED = "moved"  # copied, verified, and deleted from iPhone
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
        return sum(1 for r in self.results if r.status in {TransferStatus.COPIED, TransferStatus.MOVED})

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
