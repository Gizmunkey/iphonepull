"""Real iOS USB backend powered by pymobiledevice3 (Lockdown, AFC, HouseArrest)."""

from __future__ import annotations

import asyncio
import os
import posixpath
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Coroutine, Optional, TypeVar

from pocketpull.backends.base import BackendError, DeviceBackend, ProgressCallback
from pocketpull.core.models import AppContainer, DateFilterSpec, DeviceInfo, FileSection, RemoteFile

T = TypeVar("T")

_CHUNK_SIZE = 1024 * 1024  # 1 MiB streaming reads


class _AsyncLoopRunner:
    """Runs a dedicated asyncio event loop on a background daemon thread.

    Keeps all pymobiledevice3 sockets and AFC reader tasks bound to one stable loop,
    allowing safe synchronous calls from Qt worker threads or CLI commands.
    """

    def __init__(self) -> None:
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run_loop, name="pocketpull-ios-loop", daemon=True)
        self._thread.start()

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    def run(self, coro: Coroutine[Any, Any, T], timeout: Optional[float] = None) -> T:
        if self._loop.is_closed():
            raise BackendError("iOS event loop is closed.")
        fut = asyncio.run_coroutine_threadsafe(coro, self._loop)
        return fut.result(timeout=timeout)

    def shutdown(self) -> None:
        if not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._thread.join(timeout=2.0)
            self._loop.close()


class IOSDeviceBackend(DeviceBackend):
    """Cross-platform iOS USB backend using pymobiledevice3."""

    def __init__(self) -> None:
        self._runner = _AsyncLoopRunner()
        self._lockdown: Any = None
        self._afc: Any = None
        self._connected_info: Optional[DeviceInfo] = None

    def list_devices(self) -> list[DeviceInfo]:
        try:
            return self._runner.run(self._list_devices_async(), timeout=15.0)
        except BackendError:
            raise
        except Exception as exc:
            raise BackendError(self._friendly_error(exc)) from exc

    async def _list_devices_async(self) -> list[DeviceInfo]:
        from pymobiledevice3 import usbmux
        from pymobiledevice3.lockdown import create_using_usbmux

        mux_devices = await asyncio.wait_for(usbmux.list_devices(), timeout=4.0)
        seen: dict[str, DeviceInfo] = {}

        # Prefer USB entries over Network entries for the same UDID
        ordered = sorted(mux_devices, key=lambda d: (0 if d.is_usb else 1, d.serial))
        for mux_dev in ordered:
            if mux_dev.serial in seen:
                continue

            name = f"iPhone ({mux_dev.serial[:8]}...)"
            product_type = ""
            product_version = ""
            total_disk: Optional[int] = None
            free_disk: Optional[int] = None

            try:
                lockdown = await asyncio.wait_for(
                    create_using_usbmux(
                        serial=mux_dev.serial,
                        connection_type=mux_dev.connection_type,
                        autopair=False,
                        pair_timeout=2.0,
                    ),
                    timeout=4.0,
                )
                async with lockdown:
                    name = await lockdown.get_value(key="DeviceName") or name
                    product_type = await lockdown.get_value(key="ProductType") or ""
                    product_version = await lockdown.get_value(key="ProductVersion") or ""
                    try:
                        disk_info = await lockdown.get_value(domain="com.apple.disk_usage")
                        if isinstance(disk_info, dict):
                            total_disk = disk_info.get("TotalDataCapacity")
                            free_disk = disk_info.get("TotalDataAvailable")
                    except Exception:
                        pass
            except Exception:
                # Device may still be locked or waiting for Trust tap — still show it in the list
                pass

            seen[mux_dev.serial] = DeviceInfo(
                udid=mux_dev.serial,
                name=str(name),
                product_type=str(product_type),
                product_version=str(product_version),
                connection_type=mux_dev.connection_type,
                total_disk_bytes=int(total_disk) if isinstance(total_disk, int) else None,
                free_disk_bytes=int(free_disk) if isinstance(free_disk, int) else None,
                is_demo=False,
            )

        return list(seen.values())

    def connect(self, udid: str) -> DeviceInfo:
        try:
            return self._runner.run(self._connect_async(udid), timeout=30.0)
        except BackendError:
            raise
        except Exception as exc:
            raise BackendError(self._friendly_error(exc)) from exc

    async def _connect_async(self, udid: str) -> DeviceInfo:
        from pymobiledevice3.lockdown import create_using_usbmux
        from pymobiledevice3.services.afc import AfcService

        await self._disconnect_async()

        lockdown = await create_using_usbmux(serial=udid, autopair=True)
        afc = AfcService(lockdown)
        try:
            await afc.__aenter__()
        except Exception:
            await lockdown.close()
            raise

        name = await lockdown.get_value(key="DeviceName") or f"iPhone ({udid[:8]})"
        product_type = await lockdown.get_value(key="ProductType") or ""
        product_version = await lockdown.get_value(key="ProductVersion") or ""
        total_disk: Optional[int] = None
        free_disk: Optional[int] = None
        try:
            disk_info = await lockdown.get_value(domain="com.apple.disk_usage")
            if isinstance(disk_info, dict):
                total_disk = disk_info.get("TotalDataCapacity")
                free_disk = disk_info.get("TotalDataAvailable")
        except Exception:
            pass

        self._lockdown = lockdown
        self._afc = afc
        self._connected_info = DeviceInfo(
            udid=udid,
            name=str(name),
            product_type=str(product_type),
            product_version=str(product_version),
            connection_type="USB",
            total_disk_bytes=int(total_disk) if isinstance(total_disk, int) else None,
            free_disk_bytes=int(free_disk) if isinstance(free_disk, int) else None,
            is_demo=False,
        )
        return self._connected_info

    def disconnect(self) -> None:
        try:
            self._runner.run(self._disconnect_async(), timeout=10.0)
        except Exception:
            self._lockdown = None
            self._afc = None
            self._connected_info = None

    async def _disconnect_async(self) -> None:
        if self._afc is not None:
            try:
                await self._afc.aclose()
            except Exception:
                pass
            self._afc = None
        if self._lockdown is not None:
            try:
                await self._lockdown.close()
            except Exception:
                pass
            self._lockdown = None
        self._connected_info = None

    def current_device(self) -> Optional[DeviceInfo]:
        return self._connected_info

    def _ensure_connected(self) -> None:
        if self._lockdown is None or self._afc is None:
            raise BackendError("No iPhone is currently connected.")

    def list_file_sharing_apps(self) -> list[AppContainer]:
        self._ensure_connected()
        try:
            return self._runner.run(self._list_file_sharing_apps_async(), timeout=30.0)
        except BackendError:
            raise
        except Exception as exc:
            raise BackendError(self._friendly_error(exc)) from exc

    async def _list_file_sharing_apps_async(self) -> list[AppContainer]:
        from pymobiledevice3.services.installation_proxy import InstallationProxyService

        apps: list[AppContainer] = []
        async with InstallationProxyService(self._lockdown) as proxy:
            installed = await proxy.get_apps(application_type="User")

        for bundle_id, meta in installed.items():
            if not isinstance(meta, dict):
                continue
            file_sharing = bool(meta.get("UIFileSharingEnabled"))
            open_in_place = bool(meta.get("LSSupportsOpeningDocumentsInPlace"))
            if not (file_sharing or open_in_place):
                continue
            display_name = (
                meta.get("CFBundleDisplayName")
                or meta.get("CFBundleName")
                or bundle_id
            )
            version = str(meta.get("CFBundleShortVersionString") or meta.get("CFBundleVersion") or "")
            apps.append(
                AppContainer(
                    bundle_id=bundle_id,
                    display_name=str(display_name),
                    version=version,
                    documents_only=True,
                )
            )
        apps.sort(key=lambda a: a.display_name.lower())
        return apps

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
        self._ensure_connected()
        try:
            return self._runner.run(
                self._list_section_files_async(
                    section, app_bundle_id, root_path, progress_cb, batch_cb, cancel_check
                )
            )
        except BackendError:
            raise
        except Exception as exc:
            raise BackendError(self._friendly_error(exc)) from exc

    async def _walk_afc(
        self,
        afc_client: Any,
        start_dir: str,
        section: FileSection,
        source_label: str,
        app_bundle_id: Optional[str] = None,
        progress_cb: Optional[Callable[[str], None]] = None,
        batch_cb: Optional[Callable[[list[RemoteFile]], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> list[RemoteFile]:
        if not await afc_client.exists(start_dir):
            return []

        sem = asyncio.Semaphore(24)
        results: list[RemoteFile] = []

        async def _stat_one(dirpath: str, fname: str) -> Optional[RemoteFile]:
            full_path = posixpath.join(dirpath, fname)
            async with sem:
                try:
                    st = await afc_client.stat(full_path)
                except Exception:
                    return None
            if st.get("st_ifmt") != "S_IFREG":
                return None
            size = int(st.get("st_size", 0))
            mtime = st.get("st_mtime")
            if not isinstance(mtime, datetime):
                mtime = None

            if app_bundle_id:
                rel_inner = posixpath.relpath(full_path, "/Documents")
                rel_path = f"{source_label}/{rel_inner}"
            else:
                rel_path = full_path.lstrip("/")

            return RemoteFile(
                remote_path=full_path,
                name=fname,
                size=size,
                modified_at=mtime,
                section=section,
                relative_path=rel_path,
                source_label=source_label,
                app_bundle_id=app_bundle_id,
            )

        async for dirpath, _dirnames, filenames in afc_client.walk(start_dir):
            if cancel_check and cancel_check():
                break
            if progress_cb:
                progress_cb(f"Scanning {source_label}: {dirpath} ({len(results)} files)...")
            valid_names = [
                fn
                for fn in filenames
                if fn not in {".DS_Store", ".com.apple.mobile_container_manager.metadata.plist"}
            ]
            if not valid_names:
                continue
            batch_raw = await asyncio.gather(*(_stat_one(dirpath, fn) for fn in valid_names))
            batch = [r for r in batch_raw if r is not None]
            if batch:
                results.extend(batch)
                if batch_cb:
                    batch_cb(batch)

        results.sort(key=lambda r: r.remote_path.lower())
        return results

    async def _list_section_files_async(
        self,
        section: FileSection,
        app_bundle_id: Optional[str],
        root_path: Optional[str],
        progress_cb: Optional[Callable[[str], None]],
        batch_cb: Optional[Callable[[list[RemoteFile]], None]],
        cancel_check: Optional[Callable[[], bool]],
    ) -> list[RemoteFile]:
        if section == FileSection.PHOTOS_VIDEOS:
            return await self._walk_afc(
                self._afc,
                "/DCIM",
                section,
                "Camera Roll",
                progress_cb=progress_cb,
                batch_cb=batch_cb,
                cancel_check=cancel_check,
            )

        if section == FileSection.VOICE_MEMOS:
            return await self._walk_afc(
                self._afc,
                "/Recordings",
                section,
                "Voice Memos",
                progress_cb=progress_cb,
                batch_cb=batch_cb,
                cancel_check=cancel_check,
            )

        if section == FileSection.DOWNLOADS_MEDIA:
            files: list[RemoteFile] = []
            for folder in ("/Downloads", "/Books", "/Purchases", "/GeneralStorage"):
                if cancel_check and cancel_check():
                    break
                label = folder.lstrip("/")
                files.extend(
                    await self._walk_afc(
                        self._afc,
                        folder,
                        section,
                        label,
                        progress_cb=progress_cb,
                        batch_cb=batch_cb,
                        cancel_check=cancel_check,
                    )
                )
            return files

        if section == FileSection.APP_DOCUMENTS:
            from pymobiledevice3.services.house_arrest import HouseArrestService

            apps = await self._list_file_sharing_apps_async()
            if app_bundle_id:
                apps = [a for a in apps if a.bundle_id == app_bundle_id]

            files = []
            for app in apps:
                if cancel_check and cancel_check():
                    break
                if progress_cb:
                    progress_cb(f"Opening app documents: {app.display_name}...")
                try:
                    ha = await HouseArrestService.create(
                        self._lockdown, app.bundle_id, documents_only=True
                    )
                    async with ha:
                        files.extend(
                            await self._walk_afc(
                                ha,
                                "/Documents",
                                section,
                                app.display_name,
                                app_bundle_id=app.bundle_id,
                                progress_cb=progress_cb,
                                batch_cb=batch_cb,
                                cancel_check=cancel_check,
                            )
                        )
                except Exception:
                    continue
            return files

        target_root = root_path or "/"
        return await self._walk_afc(
            self._afc,
            target_root,
            section,
            "USB AFC",
            progress_cb=progress_cb,
            batch_cb=batch_cb,
            cancel_check=cancel_check,
        )

    def pull_file(
        self,
        remote_file: RemoteFile,
        local_dest: Path,
        progress_cb: Optional[ProgressCallback] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> int:
        self._ensure_connected()
        try:
            return self._runner.run(
                self._pull_file_async(remote_file, local_dest, progress_cb, cancel_check)
            )
        except BackendError:
            raise
        except Exception as exc:
            raise BackendError(self._friendly_error(exc)) from exc

    async def _pull_with_afc(
        self,
        afc_client: Any,
        remote_file: RemoteFile,
        local_dest: Path,
        progress_cb: Optional[ProgressCallback],
        cancel_check: Optional[Callable[[], bool]],
    ) -> int:
        total = remote_file.size
        written = 0
        handle = await afc_client.fopen(remote_file.remote_path, "r")
        try:
            with local_dest.open("wb") as fout:
                remaining = total
                while remaining > 0:
                    if cancel_check and cancel_check():
                        break
                    to_read = min(_CHUNK_SIZE, remaining)
                    chunk = await afc_client.fread(handle, to_read)
                    if not chunk:
                        break
                    fout.write(chunk)
                    written += len(chunk)
                    remaining -= len(chunk)
                    if progress_cb:
                        progress_cb(written, total)
                if total == 0 and progress_cb:
                    progress_cb(0, 0)
        finally:
            await afc_client.fclose(handle)
        return written

    async def _pull_file_async(
        self,
        remote_file: RemoteFile,
        local_dest: Path,
        progress_cb: Optional[ProgressCallback],
        cancel_check: Optional[Callable[[], bool]],
    ) -> int:
        if remote_file.app_bundle_id:
            from pymobiledevice3.services.house_arrest import HouseArrestService

            ha = await HouseArrestService.create(
                self._lockdown, remote_file.app_bundle_id, documents_only=True
            )
            async with ha:
                return await self._pull_with_afc(ha, remote_file, local_dest, progress_cb, cancel_check)
        return await self._pull_with_afc(self._afc, remote_file, local_dest, progress_cb, cancel_check)

    def delete_file(self, remote_file: RemoteFile) -> None:
        self._ensure_connected()
        try:
            self._runner.run(self._delete_file_async(remote_file), timeout=30.0)
        except BackendError:
            raise
        except Exception as exc:
            raise BackendError(self._friendly_error(exc)) from exc

    async def _delete_file_async(self, remote_file: RemoteFile) -> None:
        if remote_file.app_bundle_id:
            from pymobiledevice3.services.house_arrest import HouseArrestService

            ha = await HouseArrestService.create(
                self._lockdown, remote_file.app_bundle_id, documents_only=True
            )
            async with ha:
                await ha.rm_single(remote_file.remote_path, force=False)
            return

        await self._afc.rm_single(remote_file.remote_path, force=False)

    def get_thumbnail(self, remote_file: RemoteFile, max_size: int = 360) -> Optional[bytes]:
        if remote_file.size <= 0:
            return None
        if self._lockdown is None or self._afc is None:
            return None

        if remote_file.media_kind == "Photo":
            if remote_file.size > 25 * 1024 * 1024:
                return None
            try:
                raw = self._runner.run(self._read_file_bytes_async(remote_file), timeout=15.0)
                from pocketpull.core.thumbnails import render_thumbnail_bytes

                return render_thumbnail_bytes(raw, max_size=max_size)
            except Exception:
                return None

        if remote_file.media_kind == "Video":
            return self._get_video_thumbnail(remote_file, max_size=max_size)

        return None

    def _get_video_thumbnail(self, remote_file: RemoteFile, max_size: int = 360) -> Optional[bytes]:
        """Extract first keyframe of an iOS video over AFC using seekable reads (no full download)."""
        from pocketpull.core.thumbnails import render_video_thumbnail_from_fileobj

        runner = self._runner

        class _AfcSeekableReader:
            def __init__(self, afc_client: Any, handle: int, size: int) -> None:
                self._afc_client = afc_client
                self._handle = handle
                self._size = size
                self._pos = 0

            def read(self, n: int = -1) -> bytes:
                if n is None or n < 0:
                    n = self._size - self._pos
                n = min(n, max(0, self._size - self._pos))
                if n <= 0:
                    return b""
                data = runner.run(self._afc_client.fread(self._handle, n), timeout=10.0)
                self._pos += len(data)
                return data

            def seek(self, offset: int, whence: int = os.SEEK_SET) -> int:
                if whence == os.SEEK_SET:
                    new_pos = offset
                elif whence == os.SEEK_CUR:
                    new_pos = self._pos + offset
                elif whence == os.SEEK_END:
                    new_pos = self._size + offset
                else:
                    raise ValueError(f"Unsupported whence: {whence}")
                new_pos = max(0, min(self._size, new_pos))
                if new_pos != self._pos:
                    runner.run(
                        self._afc_client.fseek(self._handle, new_pos, os.SEEK_SET),
                        timeout=10.0,
                    )
                    self._pos = new_pos
                return self._pos

            def tell(self) -> int:
                return self._pos

            def seekable(self) -> bool:
                return True

        # Only use persistent self._afc for standard media paths (HouseArrest needs its own session)
        if remote_file.app_bundle_id:
            return None
        try:
            handle = runner.run(self._afc.fopen(remote_file.remote_path, "r"), timeout=10.0)
            try:
                reader = _AfcSeekableReader(self._afc, handle, remote_file.size)
                return render_video_thumbnail_from_fileobj(reader, max_size=max_size)
            finally:
                try:
                    runner.run(self._afc.fclose(handle), timeout=10.0)
                except Exception:
                    pass
        except Exception:
            return None

    async def _read_file_bytes_async(self, remote_file: RemoteFile) -> bytes:
        async def _read_from(afc_client: Any) -> bytes:
            handle = await afc_client.fopen(remote_file.remote_path, "r")
            try:
                remaining = remote_file.size
                chunks: list[bytes] = []
                while remaining > 0:
                    chunk = await afc_client.fread(handle, min(_CHUNK_SIZE, remaining))
                    if not chunk:
                        break
                    chunks.append(chunk)
                    remaining -= len(chunk)
                return b"".join(chunks)
            finally:
                await afc_client.fclose(handle)

        if remote_file.app_bundle_id:
            from pymobiledevice3.services.house_arrest import HouseArrestService

            ha = await HouseArrestService.create(
                self._lockdown, remote_file.app_bundle_id, documents_only=True
            )
            async with ha:
                return await _read_from(ha)
        return await _read_from(self._afc)

    @staticmethod
    def _friendly_error(exc: Exception) -> str:
        msg = str(exc)
        low = msg.lower()
        if "connectionrefused" in low or "usbmux" in low or "no such file or directory" in low:
            return (
                "Could not reach the iPhone USB service (usbmuxd). "
                "On Windows, install Apple Devices (Microsoft Store) or iTunes for Apple Mobile Device Support. "
                "On Linux, ensure the `usbmuxd` service is running. "
                f"Details: {msg}"
            )
        if "pair" in low or "trust" in low or "passcode" in low or "invalidhostid" in low:
            return (
                "Your iPhone needs to be unlocked and trusted. "
                "Unlock the screen, tap 'Trust This Computer', enter your passcode, and click Refresh. "
                f"Details: {msg}"
            )
        return msg

    def close(self) -> None:
        self.disconnect()
        self._runner.shutdown()
