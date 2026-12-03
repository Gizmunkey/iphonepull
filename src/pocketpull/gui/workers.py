"""Background QThread workers for non-blocking USB device & file operations."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import threading
from typing import Optional

from PySide6.QtCore import QThread, Signal

from pocketpull.backends.base import DeviceBackend
from pocketpull.core.models import (
    AppContainer,
    DateFilterSpec,
    DeviceInfo,
    FileSection,
    RemoteFile,
    TransferItemResult,
    TransferOptions,
    TransferSummary,
)
from pocketpull.core.transfer import TransferCallbacks, TransferEngine


class DeviceScanWorker(QThread):
    """Discovers connected devices without blocking the GUI."""

    devices_found = Signal(list)
    failed = Signal(str)

    def __init__(self, backend: DeviceBackend, parent=None) -> None:
        super().__init__(parent)
        self._backend = backend

    def run(self) -> None:
        try:
            devices = self._backend.list_devices()
            self.devices_found.emit(devices)
        except Exception as exc:
            self.failed.emit(str(exc))


class ConnectWorker(QThread):
    """Connects to a chosen device and loads app & folder metadata."""

    connected = Signal(object, list, list)  # DeviceInfo, list[AppContainer], list[tuple[str, str]]
    failed = Signal(str)

    def __init__(self, backend: DeviceBackend, udid: str, parent=None) -> None:
        super().__init__(parent)
        self._backend = backend
        self._udid = udid

    def run(self) -> None:
        try:
            info = self._backend.connect(self._udid)
            try:
                apps = self._backend.list_file_sharing_apps()
            except Exception:
                apps = []
            try:
                photo_folders = self._backend.list_section_folders(FileSection.PHOTOS_VIDEOS)
            except Exception:
                photo_folders = []
            self.connected.emit(info, apps, photo_folders)
        except Exception as exc:
            self.failed.emit(str(exc))


class SectionScanWorker(QThread):
    """Scans a file section on the connected iPhone with streaming batches and cancel support."""

    status_updated = Signal(int, str)  # generation, status
    files_batch = Signal(int, object, list)  # generation, FileSection, list[RemoteFile]
    files_loaded = Signal(int, object, list)  # generation, FileSection, list[RemoteFile]
    failed = Signal(int, str)  # generation, error

    def __init__(
        self,
        backend: DeviceBackend,
        section: FileSection,
        generation: int = 0,
        app_bundle_id: Optional[str] = None,
        root_path: Optional[str] = None,
        date_filter: Optional[DateFilterSpec] = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._backend = backend
        self._section = section
        self._generation = generation
        self._app_bundle_id = app_bundle_id
        self._root_path = root_path
        self._date_filter = date_filter
        self._cancel_event = threading.Event()

    def request_cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        try:
            files = self._backend.list_section_files(
                section=self._section,
                app_bundle_id=self._app_bundle_id,
                root_path=self._root_path,
                progress_cb=lambda msg: self.status_updated.emit(self._generation, msg),
                batch_cb=lambda batch: self.files_batch.emit(self._generation, self._section, batch),
                cancel_check=self._cancel_event.is_set,
                date_filter=self._date_filter,
            )
            self.files_loaded.emit(self._generation, self._section, files)
        except Exception as exc:
            self.failed.emit(self._generation, str(exc))


class TransferWorker(QThread):
    """Runs the Pull -> Verify -> (Optional Delete) engine in a worker thread."""

    file_started = Signal(int, int, object)  # index, total, RemoteFile
    file_progress = Signal(object, int, int)  # RemoteFile, written, expected
    file_done = Signal(int, int, object)  # index, total, TransferItemResult
    log_message = Signal(str)
    completed = Signal(object)  # TransferSummary

    def __init__(
        self,
        backend: DeviceBackend,
        files: list[RemoteFile],
        options: TransferOptions,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._backend = backend
        self._files = files
        self._options = options
        self._cancel_event = threading.Event()

    def request_cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        engine = TransferEngine(self._backend)
        callbacks = TransferCallbacks(
            on_file_start=lambda idx, total, rf: self.file_started.emit(idx, total, rf),
            on_file_progress=lambda rf, written, expected: self.file_progress.emit(rf, written, expected),
            on_file_done=lambda idx, total, res: self.file_done.emit(idx, total, res),
            on_log=lambda msg: self.log_message.emit(msg),
            is_cancelled=self._cancel_event.is_set,
        )
        summary = engine.run(self._files, self._options, callbacks=callbacks)
        self.completed.emit(summary)


class ThumbnailWorker(QThread):
    """Fetches and decodes a thumbnail preview off the main UI thread."""

    thumbnail_ready = Signal(object, object)  # file_key tuple, Optional[bytes]

    def __init__(
        self,
        backend: DeviceBackend,
        file_key: tuple[str, str],
        remote_file: RemoteFile,
        max_size: int = 320,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._backend = backend
        self._file_key = file_key
        self._remote_file = remote_file
        self._max_size = max_size

    def run(self) -> None:
        try:
            data = self._backend.get_thumbnail(self._remote_file, max_size=self._max_size)
        except Exception:
            data = None
        self.thumbnail_ready.emit(self._file_key, data)


class PreviewMediaWorker(QThread):
    """Downloads a video or audio file into a temp preview path for in-app playback."""

    progress = Signal(int, int)  # written, total
    ready = Signal(object, str)  # file_key tuple, local_path string
    failed = Signal(object, str)  # file_key tuple, error message

    def __init__(
        self,
        backend: DeviceBackend,
        file_key: tuple[str, str],
        remote_file: RemoteFile,
        dest_path: Path,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._backend = backend
        self._file_key = file_key
        self._remote_file = remote_file
        self._dest_path = dest_path
        self._cancel_event = threading.Event()

    def request_cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        part = self._dest_path.with_name(self._dest_path.name + ".part")
        try:
            self._dest_path.parent.mkdir(parents=True, exist_ok=True)
            self._backend.pull_file(
                self._remote_file,
                part,
                progress_cb=lambda w, t: self.progress.emit(w, t),
                cancel_check=self._cancel_event.is_set,
            )
            if self._cancel_event.is_set():
                if part.exists():
                    part.unlink(missing_ok=True)
                return
            import os

            os.replace(part, self._dest_path)
            self.ready.emit(self._file_key, str(self._dest_path))
        except Exception as exc:
            if part.exists():
                part.unlink(missing_ok=True)
            self.failed.emit(self._file_key, str(exc))


class CommandInstallWorker(QThread):
    """Runs an external installer command (e.g. winget) off the UI thread and streams output."""

    output_line = Signal(str)
    finished_code = Signal(int)

    def __init__(self, command: list[str], parent=None) -> None:
        super().__init__(parent)
        self._command = command
        self._proc: Optional[subprocess.Popen[str]] = None

    def request_cancel(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            try:
                self._proc.terminate()
            except OSError:
                pass

    def run(self) -> None:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
        try:
            self._proc = subprocess.Popen(
                self._command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=creationflags,
            )
            assert self._proc.stdout is not None
            for raw_line in self._proc.stdout:
                line = raw_line.strip()
                if line:
                    self.output_line.emit(line)
            rc = self._proc.wait()
            self.finished_code.emit(rc)
        except Exception as exc:
            self.output_line.emit(f"Installer failed to start: {exc}")
            self.finished_code.emit(1)
