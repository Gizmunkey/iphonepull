"""Auto-selecting composite backend combining Apple USB (usbmuxd) and Windows Native WPD."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from pocketpull.backends.base import BackendError, DeviceBackend, ProgressCallback
from pocketpull.backends.ios_backend import IOSDeviceBackend
from pocketpull.backends.windows_wpd_backend import WindowsWpdBackend, is_wpd_available
from pocketpull.core.models import AppContainer, DateFilterSpec, DeviceInfo, FileSection, RemoteFile

_WPD_PREFIX = "wpd::"


class AutoDeviceBackend(DeviceBackend):
    """Discovers iPhones via both Apple USB (`usbmuxd`) and Windows Native PTP/WPD.

    - If Apple Devices / iTunes (`usbmuxd`) is available, exposes full 5-section access.
    - On Windows, ALSO discovers iPhones via native Windows WPD/PTP so Camera Roll
      photos & videos work with zero Apple drivers and delete natively from iOS Photos.
    """

    def __init__(self) -> None:
        self._ios = IOSDeviceBackend()
        self._wpd: Optional[WindowsWpdBackend] = WindowsWpdBackend() if is_wpd_available() else None
        self._active: Optional[DeviceBackend] = None
        self._last_ios_error: Optional[str] = None

    @property
    def last_ios_error(self) -> Optional[str]:
        return self._last_ios_error

    def list_devices(self) -> list[DeviceInfo]:
        devices: list[DeviceInfo] = []
        self._last_ios_error = None

        # 1. Try Apple USB (usbmuxd)
        try:
            ios_devices = self._ios.list_devices()
            devices.extend(ios_devices)
        except Exception as exc:
            self._last_ios_error = str(exc)

        # 2. Try Windows Native PTP/WPD (zero Apple drivers required)
        if self._wpd is not None:
            try:
                for wpd_dev in self._wpd.list_devices():
                    devices.append(
                        DeviceInfo(
                            udid=f"{_WPD_PREFIX}{wpd_dev.udid}",
                            name=wpd_dev.name,
                            product_type=wpd_dev.product_type,
                            product_version=wpd_dev.product_version,
                            connection_type=wpd_dev.connection_type,
                            total_disk_bytes=wpd_dev.total_disk_bytes,
                            free_disk_bytes=wpd_dev.free_disk_bytes,
                            is_demo=False,
                            backend_kind="windows_wpd",
                        )
                    )
            except Exception:
                pass

        # Only surface the usbmuxd error if WPD isn't available at all (e.g., Linux/macOS)
        if not devices and self._wpd is None and self._last_ios_error:
            raise BackendError(self._last_ios_error)

        return devices

    def connect(self, udid: str) -> DeviceInfo:
        self.disconnect()
        if udid.startswith(_WPD_PREFIX):
            if self._wpd is None:
                raise BackendError("Windows WPD backend is not available on this OS.")
            real_id = udid[len(_WPD_PREFIX) :]
            info = self._wpd.connect(real_id)
            self._active = self._wpd
            return DeviceInfo(
                udid=udid,
                name=info.name,
                product_type=info.product_type,
                product_version=info.product_version,
                connection_type=info.connection_type,
                total_disk_bytes=info.total_disk_bytes,
                free_disk_bytes=info.free_disk_bytes,
                is_demo=False,
                backend_kind="windows_wpd",
            )

        info = self._ios.connect(udid)
        self._active = self._ios
        return info

    def disconnect(self) -> None:
        if self._active is not None:
            self._active.disconnect()
            self._active = None

    def current_device(self) -> Optional[DeviceInfo]:
        return self._active.current_device() if self._active is not None else None

    def supported_sections(self) -> tuple[FileSection, ...]:
        if self._active is not None:
            return self._active.supported_sections()
        return tuple(FileSection)

    def _require_active(self) -> DeviceBackend:
        if self._active is None:
            raise BackendError("No iPhone is currently connected.")
        return self._active

    def list_file_sharing_apps(self) -> list[AppContainer]:
        return self._require_active().list_file_sharing_apps()

    def list_section_folders(self, section: FileSection) -> list[tuple[str, str]]:
        return self._require_active().list_section_folders(section)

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
        return self._require_active().list_section_files(
            section=section,
            app_bundle_id=app_bundle_id,
            root_path=root_path,
            progress_cb=progress_cb,
            batch_cb=batch_cb,
            cancel_check=cancel_check,
            date_filter=date_filter,
        )

    def pull_file(
        self,
        remote_file: RemoteFile,
        local_dest: Path,
        progress_cb: Optional[ProgressCallback] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> int:
        return self._require_active().pull_file(
            remote_file=remote_file,
            local_dest=local_dest,
            progress_cb=progress_cb,
            cancel_check=cancel_check,
        )

    def delete_file(self, remote_file: RemoteFile) -> None:
        self._require_active().delete_file(remote_file)

    def get_thumbnail(self, remote_file: RemoteFile, max_size: int = 256) -> Optional[bytes]:
        if self._active is None:
            return None
        return self._active.get_thumbnail(remote_file, max_size=max_size)

    def close(self) -> None:
        self.disconnect()
        self._ios.close()
        if self._wpd is not None:
            self._wpd.close()
