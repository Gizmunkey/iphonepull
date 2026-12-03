"""Windows native PTP/WPD backend using COM PortableDeviceApi.

Allows Windows users to browse, preview, pull, and natively delete iPhone Camera Roll
photos & videos over USB WITHOUT installing Apple Devices or iTunes.
"""

from __future__ import annotations

import ctypes
import queue
import sys
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Optional, TypeVar

from pocketpull.backends.base import BackendError, DeviceBackend, ProgressCallback
from pocketpull.core.models import AppContainer, DateFilterSpec, DeviceInfo, FileSection, RemoteFile

T = TypeVar("T")

_STGM_READ = 0
_PORTABLE_DEVICE_DELETE_NO_RECURSION = 0

# WPD GUIDs & Property IDs (verified against PortableDevice.h and live iOS WPD)
_GUID_OBJECT_PROPERTIES = "{EF6B490D-5CD8-437A-AFFC-DA8B60EE4A3C}"
_PID_OBJECT_ID = 2
_PID_OBJECT_NAME = 4
_PID_OBJECT_CONTENT_TYPE = 7
_PID_OBJECT_SIZE = 11
_PID_OBJECT_ORIGINAL_FILE_NAME = 12
_PID_OBJECT_DATE_AUTHORED = 17
_PID_OBJECT_DATE_CREATED = 18
_PID_OBJECT_DATE_MODIFIED = 19

_GUID_STORAGE_PROPERTIES = "{01A3057A-74D6-4E80-BEA7-DC4C212CE50A}"
_PID_STORAGE_CAPACITY = 4
_PID_STORAGE_FREE_SPACE = 5

_GUID_RESOURCE_DEFAULT = "{E81E79BE-34F0-41BF-B53F-F1A06AE87842}"
_PID_RESOURCE_DEFAULT = 0

_GUID_RESOURCE_THUMBNAIL = "{C7C407BA-98FA-46B5-9960-23FEC124CFDE}"
_PID_RESOURCE_THUMBNAIL = 0

_GUID_CLIENT_INFO = "{204D9F0C-2292-4080-9F42-40664E70F859}"
_PID_CLIENT_NAME = 2
_PID_CLIENT_MAJOR_VERSION = 3
_PID_CLIENT_MINOR_VERSION = 4
_PID_CLIENT_REVISION = 5

_CONTENT_TYPE_FUNCTIONAL = "{99ED0160-17FF-4C44-9D98-1D7A6F941921}"
_CONTENT_TYPE_FOLDER = "{27E2E392-A111-48E0-AB0C-E17705A05F85}"

_OLE_EPOCH = datetime(1899, 12, 30)


def is_wpd_available() -> bool:
    """Return True if running on Windows with comtypes installed."""
    if sys.platform != "win32":
        return False
    try:
        import comtypes  # noqa: F401
        return True
    except ImportError:
        return False


def _ole_date_to_datetime(ole_days: float) -> Optional[datetime]:
    """Convert an OLE Automation VT_DATE double to a Python datetime."""
    if not ole_days or ole_days < 1.0:
        return None
    try:
        return _OLE_EPOCH + timedelta(days=float(ole_days))
    except (OverflowError, ValueError):
        return None


def _extract_propvariant_date(pv: Any) -> Optional[datetime]:
    """Extract datetime from a comtypes tag_inner_PROPVARIANT if vt == VT_DATE (7)."""
    if getattr(pv, "vt", 0) != 7:
        return None
    try:
        fields = getattr(pv, "_fields_", ())
        if fields:
            union = getattr(pv, fields[-1][0])
            return _ole_date_to_datetime(float(union.date))
    except Exception:
        pass
    return None


class _ComThreadRunner:
    """Dedicated STA COM worker thread so all WPD pointers stay in one apartment."""

    def __init__(self) -> None:
        self._tasks: queue.Queue[Optional[tuple[Callable[[], Any], queue.Queue[tuple[bool, Any]]]]] = queue.Queue()
        self._thread = threading.Thread(target=self._loop, name="pocketpull-wpd-sta", daemon=True)
        self._closed = False
        self._thread.start()

    def _loop(self) -> None:
        import comtypes

        comtypes.CoInitialize()
        try:
            while True:
                item = self._tasks.get()
                if item is None:
                    break
                fn, reply_q = item
                try:
                    reply_q.put((True, fn()))
                except Exception as exc:
                    reply_q.put((False, exc))
        finally:
            comtypes.CoUninitialize()

    def run(self, fn: Callable[[], T]) -> T:
        if self._closed:
            raise BackendError("Windows WPD worker thread is closed.")
        reply_q: queue.Queue[tuple[bool, Any]] = queue.Queue(maxsize=1)
        self._tasks.put((fn, reply_q))
        ok, payload = reply_q.get()
        if ok:
            return payload
        raise payload

    def shutdown(self) -> None:
        if not self._closed:
            self._closed = True
            self._tasks.put(None)
            self._thread.join(timeout=2.0)


class WindowsWpdBackend(DeviceBackend):
    """Windows Portable Devices (WPD / PTP) backend for zero-driver iPhone photo access."""

    def __init__(self, apple_only: bool = True) -> None:
        self._apple_only = apple_only
        self._runner: Optional[_ComThreadRunner] = _ComThreadRunner() if is_wpd_available() else None
        self._api: Any = None
        self._types: Any = None
        self._device: Any = None
        self._content: Any = None
        self._connected_info: Optional[DeviceInfo] = None
        # In-memory cache keyed by WPD folder object_id -> (files, subfolders)
        self._folder_cache: dict[str, tuple[list[RemoteFile], list[tuple[str, str]]]] = {}

    def supported_sections(self) -> tuple[FileSection, ...]:
        return (FileSection.PHOTOS_VIDEOS, FileSection.ALL_USB_FILES)

    def _ensure_modules(self) -> tuple[Any, Any]:
        if self._api is None or self._types is None:
            import comtypes.client

            self._api = comtypes.client.GetModule("PortableDeviceApi.dll")
            self._types = comtypes.client.GetModule("PortableDeviceTypes.dll")
        return self._api, self._types

    def _make_api_key(self, guid_str: str, pid: int) -> Any:
        import comtypes

        api, _ = self._ensure_modules()
        pk = api._tagpropertykey()
        pk.fmtid = comtypes.GUID(guid_str)
        pk.pid = pid
        return pk

    def _read_manager_string(self, com_getter: Callable[..., Any], dev_id: str) -> str:
        try:
            length = ctypes.c_ulong(0)
            com_getter(dev_id, None, ctypes.byref(length))
            if not length.value:
                return ""
            buf = (ctypes.c_ushort * length.value)()
            com_getter(dev_id, buf, ctypes.byref(length))
            return ctypes.wstring_at(ctypes.addressof(buf)).strip("\x00 ").strip()
        except Exception:
            return ""

    def list_devices(self) -> list[DeviceInfo]:
        if self._runner is None:
            return []
        try:
            return self._runner.run(self._list_devices_sta)
        except BackendError:
            raise
        except Exception as exc:
            raise BackendError(f"Windows WPD device discovery failed: {exc}") from exc

    def _list_devices_sta(self) -> list[DeviceInfo]:
        import comtypes.client

        api, _ = self._ensure_modules()
        mgr = comtypes.client.CreateObject(
            api.PortableDeviceManager, interface=api.IPortableDeviceManager
        )
        try:
            mgr.RefreshDeviceList()
        except Exception:
            pass

        # Use raw COM call so NULL pPnPDeviceIDs genuinely queries device count
        count = ctypes.c_ulong(0)
        mgr._IPortableDeviceManager__com_GetDevices(None, ctypes.byref(count))
        if not count.value:
            return []

        id_array = (ctypes.c_wchar_p * count.value)()
        mgr._IPortableDeviceManager__com_GetDevices(id_array, ctypes.byref(count))

        devices: list[DeviceInfo] = []
        for idx in range(count.value):
            pnp_id = id_array[idx]
            if not pnp_id:
                continue
            friendly = self._read_manager_string(mgr._IPortableDeviceManager__com_GetDeviceFriendlyName, pnp_id)
            manufacturer = self._read_manager_string(mgr._IPortableDeviceManager__com_GetDeviceManufacturer, pnp_id)
            description = self._read_manager_string(mgr._IPortableDeviceManager__com_GetDeviceDescription, pnp_id)

            combined = f"{friendly} {manufacturer} {description} {pnp_id}".lower()
            is_apple = any(tok in combined for tok in ("apple", "iphone", "ipad", "vid_05ac"))
            if self._apple_only and not is_apple:
                continue

            display_name = friendly or description or "Apple iPhone"
            devices.append(
                DeviceInfo(
                    udid=pnp_id,
                    name=display_name,
                    product_type=description or manufacturer,
                    product_version="",
                    connection_type="Windows Native PTP/WPD",
                    is_demo=False,
                    backend_kind="windows_wpd",
                )
            )
        return devices

    def connect(self, udid: str) -> DeviceInfo:
        if self._runner is None:
            raise BackendError("Windows WPD backend is only available on Windows.")
        try:
            return self._runner.run(lambda: self._connect_sta(udid))
        except BackendError:
            raise
        except Exception as exc:
            raise BackendError(
                "Could not open iPhone via Windows PTP/WPD. Make sure your iPhone is unlocked "
                f"and you tapped 'Allow' for photos & videos. Details: {exc}"
            ) from exc

    def _connect_sta(self, udid: str) -> DeviceInfo:
        import comtypes.client

        self._disconnect_sta()
        api, types = self._ensure_modules()

        client_info = comtypes.client.CreateObject(
            types.PortableDeviceValues, interface=api.IPortableDeviceValues
        )
        client_info.SetStringValue(self._make_api_key(_GUID_CLIENT_INFO, _PID_CLIENT_NAME), "iPhone Pull")
        client_info.SetUnsignedIntegerValue(self._make_api_key(_GUID_CLIENT_INFO, _PID_CLIENT_MAJOR_VERSION), 0)
        client_info.SetUnsignedIntegerValue(self._make_api_key(_GUID_CLIENT_INFO, _PID_CLIENT_MINOR_VERSION), 1)
        client_info.SetUnsignedIntegerValue(self._make_api_key(_GUID_CLIENT_INFO, _PID_CLIENT_REVISION), 0)

        device = comtypes.client.CreateObject(api.PortableDevice, interface=api.IPortableDevice)
        device.Open(udid, client_info)
        content = device.Content()

        mgr = comtypes.client.CreateObject(
            api.PortableDeviceManager, interface=api.IPortableDeviceManager
        )
        friendly = (
            self._read_manager_string(mgr._IPortableDeviceManager__com_GetDeviceFriendlyName, udid)
            or "Apple iPhone"
        )
        desc = self._read_manager_string(mgr._IPortableDeviceManager__com_GetDeviceDescription, udid)
        total_disk, free_disk = self._read_storage_stats_sta(content)

        self._device = device
        self._content = content
        self._connected_info = DeviceInfo(
            udid=udid,
            name=friendly,
            product_type=desc,
            product_version="",
            connection_type="Windows Native PTP/WPD",
            total_disk_bytes=total_disk,
            free_disk_bytes=free_disk,
            is_demo=False,
            backend_kind="windows_wpd",
        )
        return self._connected_info

    def _read_storage_stats_sta(self, content: Any) -> tuple[Optional[int], Optional[int]]:
        try:
            props = content.Properties()
            k_cap = self._make_api_key(_GUID_STORAGE_PROPERTIES, _PID_STORAGE_CAPACITY)
            k_free = self._make_api_key(_GUID_STORAGE_PROPERTIES, _PID_STORAGE_FREE_SPACE)
            for child_id in self._enum_children_sta(content, "DEVICE"):
                try:
                    vals = props.GetValues(child_id, None)
                    cap = int(vals.GetUnsignedLargeIntegerValue(k_cap))
                    free = int(vals.GetUnsignedLargeIntegerValue(k_free))
                    if cap > 0:
                        return cap, free
                except Exception:
                    continue
        except Exception:
            pass
        return None, None

    def disconnect(self) -> None:
        if self._runner is not None:
            try:
                self._runner.run(self._disconnect_sta)
            except Exception:
                pass
        self._connected_info = None

    def _disconnect_sta(self) -> None:
        if self._device is not None:
            try:
                self._device.Close()
            except Exception:
                pass
        self._device = None
        self._content = None
        self._connected_info = None
        self._folder_cache.clear()

    def current_device(self) -> Optional[DeviceInfo]:
        return self._connected_info

    def list_file_sharing_apps(self) -> list[AppContainer]:
        return []

    def _enum_children_sta(self, content: Any, parent_id: str) -> list[str]:
        enum_ids = content.EnumObjects(0, parent_id, None)
        result: list[str] = []
        batch_size = 64
        while True:
            buf = (ctypes.c_wchar_p * batch_size)()
            fetched = ctypes.c_ulong(0)
            try:
                hr = enum_ids._IEnumPortableDeviceObjectIDs__com_Next(
                    batch_size, buf, ctypes.byref(fetched)
                )
            except Exception:
                break
            if not fetched.value:
                break
            for i in range(fetched.value):
                if buf[i]:
                    result.append(str(buf[i]))
            if hr != 0:
                break
        return result

    def _make_meta_keys(self) -> dict[str, Any]:
        return {
            "name": self._make_api_key(_GUID_OBJECT_PROPERTIES, _PID_OBJECT_NAME),
            "orig": self._make_api_key(_GUID_OBJECT_PROPERTIES, _PID_OBJECT_ORIGINAL_FILE_NAME),
            "size": self._make_api_key(_GUID_OBJECT_PROPERTIES, _PID_OBJECT_SIZE),
            "type": self._make_api_key(_GUID_OBJECT_PROPERTIES, _PID_OBJECT_CONTENT_TYPE),
            "mod": self._make_api_key(_GUID_OBJECT_PROPERTIES, _PID_OBJECT_DATE_MODIFIED),
            "cre": self._make_api_key(_GUID_OBJECT_PROPERTIES, _PID_OBJECT_DATE_CREATED),
            "auth": self._make_api_key(_GUID_OBJECT_PROPERTIES, _PID_OBJECT_DATE_AUTHORED),
        }

    def _read_object_meta_sta(self, props: Any, obj_id: str, keys: dict[str, Any]) -> dict[str, Any]:
        # Passing None for pKeys is ~2x faster in Windows WPD than building/filtering a KeyCollection
        vals = props.GetValues(obj_id, None)

        name = ""
        for k in (keys["orig"], keys["name"]):
            try:
                v = vals.GetStringValue(k)
                if v:
                    name = str(v)
                    break
            except Exception:
                pass

        content_type = ""
        try:
            content_type = str(vals.GetGuidValue(keys["type"])).upper()
        except Exception:
            pass

        size = 0
        try:
            size = int(vals.GetUnsignedLargeIntegerValue(keys["size"]))
        except Exception:
            pass

        modified_at: Optional[datetime] = None
        for k in (keys["mod"], keys["auth"], keys["cre"]):
            try:
                pv = vals.GetValue(k)
                dt = _extract_propvariant_date(pv)
                if dt is not None:
                    modified_at = dt
                    break
            except Exception:
                pass

        is_container = content_type in {_CONTENT_TYPE_FUNCTIONAL, _CONTENT_TYPE_FOLDER}
        return {
            "name": name or obj_id,
            "size": size,
            "modified_at": modified_at,
            "is_container": is_container,
        }

    def list_section_folders(self, section: FileSection) -> list[tuple[str, str]]:
        if section not in self.supported_sections() or self._runner is None or self._content is None:
            return []
        try:
            return self._runner.run(self._list_folders_sta)
        except Exception:
            return []

    def _list_folders_sta(self) -> list[tuple[str, str]]:
        assert self._content is not None
        props = self._content.Properties()
        keys = self._make_meta_keys()
        folders: list[tuple[str, str]] = []

        # Walk top-level storage containers -> DCIM/monthly subfolders
        for storage_id in self._enum_children_sta(self._content, "DEVICE"):
            for child_id in self._enum_children_sta(self._content, storage_id):
                try:
                    meta = self._read_object_meta_sta(props, child_id, keys)
                except Exception:
                    continue
                if not meta["is_container"]:
                    continue
                name = meta["name"]
                if name.upper() == "DCIM":
                    for sub_id in self._enum_children_sta(self._content, child_id):
                        try:
                            sub_meta = self._read_object_meta_sta(props, sub_id, keys)
                            if sub_meta["is_container"]:
                                folders.append((f"DCIM/{sub_meta['name']}", sub_id))
                        except Exception:
                            continue
                else:
                    folders.append((name, child_id))

        folders.sort(key=lambda pair: pair[0].lower(), reverse=True)
        return folders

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
        if section not in self.supported_sections():
            raise BackendError(
                f"'{section.label}' requires Apple USB (usbmuxd) access. "
                "Windows Native PTP/WPD only exposes Camera Roll photos & videos. "
                "Install Apple Devices (Microsoft Store) or iTunes to browse Voice Memos, "
                "App Documents, and Downloads."
            )
        if self._runner is None or self._content is None:
            raise BackendError("No Windows WPD device is connected.")
        try:
            return self._runner.run(
                lambda: self._walk_wpd_sta(
                    section, root_path, progress_cb, batch_cb, cancel_check, date_filter
                )
            )
        except BackendError:
            raise
        except Exception as exc:
            raise BackendError(f"Failed listing Windows WPD files: {exc}") from exc

    def _walk_wpd_sta(
        self,
        section: FileSection,
        root_path: Optional[str],
        progress_cb: Optional[Callable[[str], None]],
        batch_cb: Optional[Callable[[list[RemoteFile]], None]],
        cancel_check: Optional[Callable[[], bool]],
        date_filter: Optional[DateFilterSpec],
    ) -> list[RemoteFile]:
        assert self._content is not None
        props = self._content.Properties()
        keys = self._make_meta_keys()
        files: list[RemoteFile] = []

        if root_path and root_path != "/" and not root_path.startswith("/"):
            try:
                root_meta = self._read_object_meta_sta(props, root_path, keys)
                start_prefix = root_meta["name"]
            except Exception:
                start_prefix = root_path
            stack: list[tuple[str, str]] = [(root_path, start_prefix)]
        else:
            stack = [("DEVICE", "")]

        while stack:
            if cancel_check and cancel_check():
                break
            parent_id, prefix = stack.pop()

            # Prune YYYYMM_* folders outside the requested date range before scanning their contents!
            if prefix and date_filter is not None and not date_filter.matches_folder_name(prefix):
                continue

            cached = self._folder_cache.get(parent_id)
            if cached is not None:
                folder_files, subfolders = cached
                if folder_files:
                    files.extend(folder_files)
                    if batch_cb:
                        batch_cb(list(folder_files))
                if subfolders:
                    matching_subs = [
                        (cid, rel)
                        for cid, rel in subfolders
                        if date_filter is None or date_filter.matches_folder_name(rel)
                    ]
                    matching_subs.sort(key=lambda pair: pair[1].lower())
                    stack.extend(matching_subs)
                continue

            if progress_cb and prefix:
                progress_cb(f"Scanning /{prefix} ({len(files)} files loaded)...")

            children = self._enum_children_sta(self._content, parent_id)
            folder_batch: list[RemoteFile] = []
            subfolders = []
            completed_folder = True

            for child_id in children:
                if cancel_check and cancel_check():
                    completed_folder = False
                    break
                try:
                    meta = self._read_object_meta_sta(props, child_id, keys)
                except Exception:
                    continue
                name = meta["name"]
                rel = f"{prefix}/{name}" if prefix else name
                if meta["is_container"]:
                    subfolders.append((child_id, rel))
                else:
                    dcim_idx = rel.upper().find("DCIM/")
                    clean_rel = rel[dcim_idx:] if dcim_idx >= 0 else rel
                    rf = RemoteFile(
                        remote_path="/" + rel.lstrip("/"),
                        name=name,
                        size=meta["size"],
                        modified_at=meta["modified_at"],
                        section=section,
                        relative_path=clean_rel,
                        source_label=prefix.split("/")[-1] if prefix else "Camera Roll (WPD)",
                        object_id=child_id,
                    )
                    files.append(rf)
                    folder_batch.append(rf)

            # Only cache folders that completed scanning without early cancel
            if completed_folder:
                self._folder_cache[parent_id] = (folder_batch, subfolders)

            if folder_batch and batch_cb:
                batch_cb(folder_batch)

            if subfolders:
                matching_subs = [
                    (cid, rel)
                    for cid, rel in subfolders
                    if date_filter is None or date_filter.matches_folder_name(rel)
                ]
                matching_subs.sort(key=lambda pair: pair[1].lower())
                stack.extend(matching_subs)

        return files

    def pull_file(
        self,
        remote_file: RemoteFile,
        local_dest: Path,
        progress_cb: Optional[ProgressCallback] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> int:
        if self._runner is None or self._content is None:
            raise BackendError("No Windows WPD device is connected.")
        if not remote_file.object_id:
            raise BackendError(f"Missing WPD object ID for {remote_file.remote_path}")
        try:
            return self._runner.run(
                lambda: self._pull_file_sta(remote_file, local_dest, progress_cb, cancel_check)
            )
        except BackendError:
            raise
        except Exception as exc:
            raise BackendError(f"Failed pulling WPD file '{remote_file.name}': {exc}") from exc

    def _pull_file_sta(
        self,
        remote_file: RemoteFile,
        local_dest: Path,
        progress_cb: Optional[ProgressCallback],
        cancel_check: Optional[Callable[[], bool]],
    ) -> int:
        assert self._content is not None
        api, _ = self._ensure_modules()
        resources = self._content.Transfer()
        res_key = self._make_api_key(_GUID_RESOURCE_DEFAULT, _PID_RESOURCE_DEFAULT)
        optimal_buf = ctypes.c_ulong(0)
        stream = ctypes.POINTER(api.IStream)()
        resources._IPortableDeviceResources__com_GetStream(
            remote_file.object_id,
            res_key,
            _STGM_READ,
            ctypes.byref(optimal_buf),
            ctypes.byref(stream),
        )
        chunk_size = max(65536, min(int(optimal_buf.value or 262144), 1024 * 1024))
        total = remote_file.size
        written = 0

        with local_dest.open("wb") as fout:
            while True:
                if cancel_check and cancel_check():
                    break
                buf, n_read = stream.RemoteRead(chunk_size)
                if not n_read:
                    break
                fout.write(memoryview(buf)[:n_read])
                written += n_read
                if progress_cb:
                    progress_cb(written, total)
            if total == 0 and progress_cb:
                progress_cb(0, 0)
        return written

    def delete_file(self, remote_file: RemoteFile) -> None:
        if self._runner is None or self._content is None:
            raise BackendError("No Windows WPD device is connected.")
        if not remote_file.object_id:
            raise BackendError(f"Missing WPD object ID for {remote_file.remote_path}")
        try:
            self._runner.run(lambda: self._delete_file_sta(remote_file.object_id or ""))
        except BackendError:
            raise
        except Exception as exc:
            raise BackendError(f"Failed deleting WPD file '{remote_file.name}': {exc}") from exc

    def _delete_file_sta(self, object_id: str) -> None:
        import comtypes.client

        assert self._content is not None
        api, types = self._ensure_modules()

        vals = comtypes.client.CreateObject(
            types.PortableDeviceValues, interface=api.IPortableDeviceValues
        )
        key = self._make_api_key(_GUID_OBJECT_PROPERTIES, _PID_OBJECT_ID)
        vals.SetStringValue(key, object_id)
        pv = vals.GetValue(key)

        coll = comtypes.client.CreateObject(
            types.PortableDevicePropVariantCollection,
            interface=api.IPortableDevicePropVariantCollection,
        )
        coll.Add(ctypes.byref(pv))
        self._content._IPortableDeviceContent__com_Delete(
            _PORTABLE_DEVICE_DELETE_NO_RECURSION, coll, None
        )
        # Keep in-memory folder cache consistent after deletion
        for fid, (flist, subs) in list(self._folder_cache.items()):
            filtered = [f for f in flist if f.object_id != object_id]
            if len(filtered) != len(flist):
                self._folder_cache[fid] = (filtered, subs)

    def get_thumbnail(self, remote_file: RemoteFile, max_size: int = 360) -> Optional[bytes]:
        if self._runner is None or self._content is None or not remote_file.object_id:
            return None
        try:
            raw = self._runner.run(lambda: self._get_thumbnail_sta(remote_file.object_id or ""))
            if not raw:
                return None
            from pocketpull.core.thumbnails import render_thumbnail_bytes

            return render_thumbnail_bytes(raw, max_size=max_size) or raw
        except Exception:
            return None

    def _get_thumbnail_sta(self, object_id: str) -> Optional[bytes]:
        assert self._content is not None
        api, _ = self._ensure_modules()
        resources = self._content.Transfer()
        thumb_key = self._make_api_key(_GUID_RESOURCE_THUMBNAIL, _PID_RESOURCE_THUMBNAIL)
        optimal_buf = ctypes.c_ulong(0)
        stream = ctypes.POINTER(api.IStream)()
        resources._IPortableDeviceResources__com_GetStream(
            object_id,
            thumb_key,
            _STGM_READ,
            ctypes.byref(optimal_buf),
            ctypes.byref(stream),
        )
        chunk_size = max(16384, min(int(optimal_buf.value or 65536), 262144))
        chunks: list[bytes] = []
        total = 0
        while total < 2 * 1024 * 1024:
            buf, n_read = stream.RemoteRead(chunk_size)
            if not n_read:
                break
            chunks.append(bytes(memoryview(buf)[:n_read]))
            total += n_read
        return b"".join(chunks) if chunks else None

    def close(self) -> None:
        self.disconnect()
        if self._runner is not None:
            self._runner.shutdown()
            self._runner = None
