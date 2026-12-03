"""Abstract backend interface for communicating with an iOS device."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Callable, Optional

from pocketpull.core.models import AppContainer, DateFilterSpec, DeviceInfo, FileSection, RemoteFile

ProgressCallback = Callable[[int, int], None]


class BackendError(RuntimeError):
    """Raised when a device communication or file operation fails."""


class DeviceBackend(ABC):
    """Contract implemented by real USB iOS backends and the Demo backend."""

    @abstractmethod
    def list_devices(self) -> list[DeviceInfo]:
        """Discover currently connected devices."""

    @abstractmethod
    def connect(self, udid: str) -> DeviceInfo:
        """Connect to the device identified by `udid` and return detailed info."""

    @abstractmethod
    def disconnect(self) -> None:
        """Close active connections and release resources."""

    @abstractmethod
    def current_device(self) -> Optional[DeviceInfo]:
        """Return currently connected device info, if any."""

    @abstractmethod
    def list_file_sharing_apps(self) -> list[AppContainer]:
        """Return installed apps that expose user documents over USB."""

    @abstractmethod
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
        """List files belonging to a specific UI section.

        Args:
            section: Target section (Photos & Videos, Voice Memos, etc.).
            app_bundle_id: When listing APP_DOCUMENTS, optionally restrict to one app.
            root_path: Optional subfolder or WPD object ID override.
            progress_cb: Optional status text callback while scanning.
            batch_cb: Optional callback receiving incremental batches as folders finish.
            cancel_check: Optional predicate returning True to stop scanning early.
        """

    def list_section_folders(self, section: FileSection) -> list[tuple[str, str]]:
        """Return selectable `(display_label, folder_key)` pairs for `section`, if any."""
        return []

    @abstractmethod
    def pull_file(
        self,
        remote_file: RemoteFile,
        local_dest: Path,
        progress_cb: Optional[ProgressCallback] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> int:
        """Stream `remote_file` to `local_dest` and return total bytes written."""

    @abstractmethod
    def delete_file(self, remote_file: RemoteFile) -> None:
        """Permanently delete `remote_file` from the connected device."""

    def supported_sections(self) -> tuple[FileSection, ...]:
        """Return which sections this backend can browse."""
        return tuple(FileSection)

    def get_thumbnail(self, remote_file: RemoteFile, max_size: int = 256) -> Optional[bytes]:
        """Return PNG or JPEG thumbnail bytes for `remote_file`, or None if unavailable."""
        return None

    def close(self) -> None:
        """Release any background threads or OS handles."""
        self.disconnect()
