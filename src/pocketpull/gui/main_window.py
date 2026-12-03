"""Main PySide6 window for iPhone Pull — Linear / Raycast Pro UI."""

from __future__ import annotations

from collections import Counter, deque
from datetime import datetime
from pathlib import Path
import re
import shutil
import sys
import tempfile
from typing import Optional

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSlider,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    from PySide6.QtMultimediaWidgets import QVideoWidget

    _HAS_MULTIMEDIA = True
except Exception:
    QAudioOutput = None  # type: ignore[assignment]
    QMediaPlayer = None  # type: ignore[assignment]
    QVideoWidget = None  # type: ignore[assignment]
    _HAS_MULTIMEDIA = False

from pocketpull import __app_name__, __version__
from pocketpull.backends.base import DeviceBackend
from pocketpull.backends.composite_backend import AutoDeviceBackend
from pocketpull.backends.demo_backend import DemoDeviceBackend
from pocketpull.core.models import (
    AppContainer,
    CollisionPolicy,
    DateFilterPreset,
    DateFilterSpec,
    DeviceInfo,
    FileSection,
    MediaOrigin,
    OrganizationMode,
    RemoteFile,
    TransferItemResult,
    TransferOptions,
    TransferSummary,
    format_bytes,
)
from pocketpull.core.resources import get_asset_path
from pocketpull.core.usbmux_setup import (
    get_usbmux_status,
    has_winget,
    is_apple_devices_installed,
    is_usbmux_running,
    launch_apple_devices_app,
    linux_install_command,
    open_microsoft_store_apple_devices,
    windows_apple_devices_winget_cmd,
)
from pocketpull.gui.gallery_view import LARGE_MEDIA_BYTES, PhotoGridView, make_file_key
from pocketpull.gui.theme import LINEAR_DARK_STYLESHEET, LINEAR_LIGHT_STYLESHEET
from pocketpull.gui.workers import (
    CommandInstallWorker,
    ConnectWorker,
    DeviceScanWorker,
    PreviewMediaWorker,
    SectionScanWorker,
    ThumbnailWorker,
    TransferWorker,
)

SECTION_ICONS = {
    FileSection.PHOTOS_VIDEOS: "📷",
    FileSection.VOICE_MEMOS: "🎙️",
    FileSection.APP_DOCUMENTS: "📱",
    FileSection.DOWNLOADS_MEDIA: "📂",
    FileSection.ALL_USB_FILES: "🗂️",
}

FILTER_CHIPS = [
    ("all", "All"),
    ("screenshot", "Screenshots"),
    ("downloaded", "Downloaded"),
    ("video", "Videos"),
    ("large", "Large Media ≥ 25 MB"),
]


def file_key(rf: RemoteFile) -> tuple[str, str]:
    """Stable unique key for a RemoteFile across sections and filters."""
    return make_file_key(rf)


class SortableTableItem(QTableWidgetItem):
    """Table item that sorts by an explicit numeric/string sort key."""

    def __init__(self, text: str, sort_value: object) -> None:
        super().__init__(text)
        self._sort_value = sort_value

    def __lt__(self, other: QTableWidgetItem) -> bool:
        if isinstance(other, SortableTableItem):
            try:
                return self._sort_value < other._sort_value  # type: ignore[operator]
            except TypeError:
                pass
        return super().__lt__(other)


def _format_ms(ms: int) -> str:
    total_sec = max(0, int(ms // 1000))
    mins, secs = divmod(total_sec, 60)
    hours, mins = divmod(mins, 60)
    if hours:
        return f"{hours}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


class DeleteOnlyConfirmDialog(QDialog):
    """Safety prompt before permanently deleting files without copying them to disk."""

    def __init__(self, files: list[RemoteFile], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Confirm Permanent Delete (No Copy)")
        self.resize(470, 260)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        title = QLabel("⚠ Permanently Delete Files from iPhone?")
        title.setObjectName("SectionTitle")
        title.setStyleSheet("color: #f43f5e;")
        layout.addWidget(title)

        total_bytes = sum(f.size for f in files)
        origin_counts = Counter(f.media_origin.label for f in files)
        breakdown = ", ".join(f"{cnt} {label}" for label, cnt in origin_counts.most_common(4))

        body = QLabel(
            f"You are about to permanently delete <b>{len(files)} file(s)</b> "
            f"(<b>{format_bytes(total_bytes)}</b>) directly from your iPhone "
            "<b>WITHOUT saving a copy to your computer</b>.<br><br>"
            f"<b>Breakdown:</b> {breakdown}<br><br>"
            "This cannot be undone from iPhone Pull."
        )
        body.setWordWrap(True)
        body.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(body)

        self._dont_remind_cb = QCheckBox("Don't remind me again for this session")
        layout.addWidget(self._dont_remind_cb)
        layout.addStretch()

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setDefault(True)
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)

        delete_btn = QPushButton(f"Delete {len(files)} File(s) Permanently")
        delete_btn.setObjectName("DangerButton")
        delete_btn.clicked.connect(self.accept)
        btn_row.addWidget(delete_btn)
        layout.addLayout(btn_row)

    @property
    def dont_remind_for_session(self) -> bool:
        return self._dont_remind_cb.isChecked()


class AppleUsbSetupDialog(QDialog):
    """Guided one-click installer / setup dialog for Apple USB Support (usbmuxd)."""

    def __init__(self, on_refresh_devices=None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{__app_name__} — Apple USB Support (usbmuxd)")
        self.resize(580, 430)
        self._on_refresh_devices = on_refresh_devices
        self._install_worker: Optional[CommandInstallWorker] = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        title = QLabel("Enable Full iPhone USB Support (usbmuxd)")
        title.setObjectName("SectionTitle")
        layout.addWidget(title)

        self._status_badge = QLabel("")
        layout.addWidget(self._status_badge)

        self._detail_label = QLabel("")
        self._detail_label.setWordWrap(True)
        self._detail_label.setObjectName("MutedText")
        layout.addWidget(self._detail_label)

        if sys.platform == "win32":
            win_box = QFrame()
            win_box.setObjectName("Card")
            w_layout = QVBoxLayout(win_box)
            w_layout.setContentsMargins(14, 14, 14, 14)
            w_layout.setSpacing(10)

            win_heading = QLabel('Windows: Install Apple\'s Official "Apple Devices" App')
            win_heading.setStyleSheet("font-weight: 600;")
            w_layout.addWidget(win_heading)

            win_note = QLabel(
                "Apple Devices is Apple's free official app on the Microsoft Store. "
                "Installing it adds Apple Mobile Device Support (usbmuxd), unlocking Voice Memos, "
                "App Documents, Downloads & Media, and faster full-library USB scanning."
            )
            win_note.setWordWrap(True)
            win_note.setObjectName("MutedText")
            w_layout.addWidget(win_note)

            installed = is_apple_devices_installed()
            btn_row = QHBoxLayout()
            btn_row.setSpacing(8)

            self._launch_apple_btn = QPushButton("▶ Launch Apple Devices")
            self._launch_apple_btn.setObjectName("PrimaryButton")
            self._launch_apple_btn.setVisible(installed)
            self._launch_apple_btn.clicked.connect(self._launch_apple_devices)
            btn_row.addWidget(self._launch_apple_btn)

            self._winget_btn = QPushButton("⬇ Install Apple Devices (Winget)")
            self._winget_btn.setObjectName("" if installed else "PrimaryButton")
            self._winget_btn.setEnabled(has_winget())
            if not has_winget():
                self._winget_btn.setToolTip("winget was not found on this system — use Microsoft Store instead")
            self._winget_btn.clicked.connect(self._run_winget_install)
            btn_row.addWidget(self._winget_btn)

            self._store_btn = QPushButton("🛍 Open in Microsoft Store")
            self._store_btn.clicked.connect(self._open_ms_store)
            btn_row.addWidget(self._store_btn)
            btn_row.addStretch()
            w_layout.addLayout(btn_row)

            self._install_log = QPlainTextEdit()
            self._install_log.setObjectName("TransferLog")
            self._install_log.setReadOnly(True)
            self._install_log.setMaximumHeight(125)
            self._install_log.setVisible(False)
            w_layout.addWidget(self._install_log)

            layout.addWidget(win_box)

        elif sys.platform == "darwin":
            mac_box = QFrame()
            mac_box.setObjectName("Card")
            m_layout = QVBoxLayout(mac_box)
            m_layout.setContentsMargins(14, 14, 14, 14)
            mac_lbl = QLabel(
                "<b>macOS includes Apple USB support out of the box.</b><br><br>"
                "If your iPhone isn't appearing:<br>"
                "1. Unplug and reconnect the USB cable.<br>"
                "2. Unlock your iPhone and tap <b>Trust This Computer</b>.<br>"
                "3. Click <b>Check Status & Refresh Devices</b> below."
            )
            mac_lbl.setWordWrap(True)
            mac_lbl.setTextFormat(Qt.TextFormat.RichText)
            m_layout.addWidget(mac_lbl)
            layout.addWidget(mac_box)

        else:
            distro, cmd = linux_install_command()
            linux_box = QFrame()
            linux_box.setObjectName("Card")
            l_layout = QVBoxLayout(linux_box)
            l_layout.setContentsMargins(14, 14, 14, 14)
            l_layout.setSpacing(8)

            l_head = QLabel(f"Linux ({distro}): Install & Enable usbmuxd")
            l_head.setStyleSheet("font-weight: 600;")
            l_layout.addWidget(l_head)

            l_note = QLabel("Run this command in your terminal to install and start usbmuxd:")
            l_note.setWordWrap(True)
            l_note.setObjectName("MutedText")
            l_layout.addWidget(l_note)

            cmd_row = QHBoxLayout()
            self._linux_cmd_input = QLineEdit(cmd)
            self._linux_cmd_input.setReadOnly(True)
            cmd_row.addWidget(self._linux_cmd_input, stretch=1)

            copy_btn = QPushButton("📋 Copy Command")
            copy_btn.setObjectName("PrimaryButton")
            copy_btn.clicked.connect(self._copy_linux_cmd)
            cmd_row.addWidget(copy_btn)
            l_layout.addLayout(cmd_row)

            layout.addWidget(linux_box)

        layout.addStretch()

        footer = QHBoxLayout()
        self._recheck_btn = QPushButton("↻ Check Status & Refresh Devices")
        self._recheck_btn.clicked.connect(self._recheck_and_refresh)
        footer.addWidget(self._recheck_btn)
        footer.addStretch()

        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        layout.addLayout(footer)

        self._refresh_status_ui()

    def _refresh_status_ui(self) -> None:
        st = get_usbmux_status()
        if st.available:
            self._status_badge.setText(f"✓  {st.summary}")
            self._status_badge.setObjectName("BadgeSafe")
        else:
            self._status_badge.setText(f"⚡  {st.summary}")
            self._status_badge.setObjectName("BadgeInfo")
        self._status_badge.style().unpolish(self._status_badge)
        self._status_badge.style().polish(self._status_badge)
        self._detail_label.setText(st.detail)

    def _open_ms_store(self) -> None:
        err = open_microsoft_store_apple_devices()
        if err:
            QMessageBox.warning(self, "Could Not Open Microsoft Store", err)
        elif hasattr(self, "_install_log"):
            self._install_log.setVisible(True)
            self._install_log.appendPlainText(
                "Opened Microsoft Store to Apple Devices. Click 'Get' / 'Install', then click "
                "'Check Status & Refresh Devices' once finished."
            )

    def _run_winget_install(self) -> None:
        if self._install_worker and self._install_worker.isRunning():
            return
        cmd = windows_apple_devices_winget_cmd()
        self._install_log.setVisible(True)
        self._install_log.clear()
        self._install_log.appendPlainText(f"Running: {' '.join(cmd)}")
        self._winget_btn.setEnabled(False)
        self._winget_btn.setText("Installing Apple Devices...")

        self._install_worker = CommandInstallWorker(cmd, self)
        self._install_worker.output_line.connect(self._install_log.appendPlainText)
        self._install_worker.finished_code.connect(self._on_winget_done)
        self._install_worker.start()

    def _launch_apple_devices(self) -> None:
        err = launch_apple_devices_app()
        if err:
            QMessageBox.warning(self, "Could Not Launch Apple Devices", err)
        elif hasattr(self, "_install_log"):
            self._install_log.setVisible(True)
            self._install_log.appendPlainText(
                "Launched Apple Devices! Accept any welcome/trust prompt, wait a few seconds "
                "for Apple's USB service to start, then unplug/replug your iPhone once and click "
                "'Check Status & Refresh Devices'."
            )

    def _on_winget_done(self, code: int) -> None:
        self._winget_btn.setEnabled(has_winget())
        self._winget_btn.setText("⬇ Install Apple Devices (Winget)")
        if hasattr(self, "_launch_apple_btn"):
            self._launch_apple_btn.setVisible(is_apple_devices_installed())
        if code == 0:
            self._install_log.appendPlainText(
                "\nInstallation completed! Launching Apple Devices to start Apple's USB service..."
            )
            self._launch_apple_devices()
            self._recheck_and_refresh()
        else:
            self._install_log.appendPlainText(
                f"\nwinget exited with code {code}. You can also click 'Open in Microsoft Store' above."
            )

    def _copy_linux_cmd(self) -> None:
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(self._linux_cmd_input.text())
        QMessageBox.information(
            self,
            "Copied",
            "Command copied to clipboard! Run it in your terminal, then click 'Check Status & Refresh Devices'.",
        )

    def _recheck_and_refresh(self) -> None:
        self._refresh_status_ui()
        if self._on_refresh_devices is not None:
            self._on_refresh_devices()

    def closeEvent(self, event) -> None:  # type: ignore[override]
        if self._install_worker and self._install_worker.isRunning():
            self._install_worker.request_cancel()
            self._install_worker.wait(2000)
        super().closeEvent(event)


class HelpDialog(QDialog):
    """Explains cross-platform USB prerequisites, shortcuts, and deletion safety."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{__app_name__} — USB Setup & Safety Guide")
        self.resize(560, 450)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        title = QLabel("Connecting Your iPhone Over USB")
        title.setObjectName("SectionTitle")
        layout.addWidget(title)

        body = QLabel(
            "<b>1. Plug in & Trust</b><br>"
            "Connect your iPhone with a USB cable, unlock the screen, and tap "
            "<b>Trust This Computer</b> (or <b>Allow</b> for photos).<br><br>"
            "<b>2. Platform USB Modes</b><br>"
            "• <b>Windows (Zero-Driver Photos):</b> Built-in <i>Windows Native PTP/WPD</i> lets you "
            "browse, preview, pull, and natively delete Camera Roll photos & videos with "
            "<b>no Apple software required</b>.<br>"
            "• <b>Windows (Full 5-Section Access):</b> Click <b>Enable Full USB Mode</b> to install "
            "Apple's official <i>Apple Devices</i> app for Voice Memos, App Documents, and Downloads.<br>"
            "• <b>macOS:</b> Works out of the box.<br>"
            "• <b>Linux:</b> Install and start <code>usbmuxd</code>.<br><br>"
            "<b>3. Verified Pull & Delete Safety</b><br>"
            "In <b>Pull & Delete</b> mode, iPhone Pull writes to a temporary <code>.part</code> file, "
            "verifies the exact byte size on disk, atomically renames it into place, and <i>only then</i> "
            "deletes the file from your iPhone.<br><br>"
            "<b>4. Keyboard Shortcuts</b><br>"
            "• <b>Space</b> — Play/pause focused video, or toggle file selection<br>"
            "• <b>Ctrl+A</b> — Select all visible files<br>"
            "• <b>Esc</b> — Stop playback or clear selection"
        )
        body.setWordWrap(True)
        body.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(body)
        layout.addStretch()

        close_btn = QPushButton("Got It")
        close_btn.setObjectName("PrimaryButton")
        close_btn.clicked.connect(self.accept)
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)


class MainWindow(QMainWindow):
    """Primary Linear / Raycast Pro desktop window for iPhone Pull."""

    def __init__(self, start_demo: bool = False) -> None:
        super().__init__()
        self.setWindowTitle(f"{__app_name__} v{__version__} — Open-Source iPhone File Extractor")
        self.resize(1300, 820)
        self.setMinimumSize(1020, 680)

        icon_path = get_asset_path("iphonepull.ico") or get_asset_path("iphonepull.png")
        if icon_path is not None:
            self.setWindowIcon(QIcon(str(icon_path)))

        self._ios_backend = AutoDeviceBackend()
        self._demo_backend: Optional[DemoDeviceBackend] = None
        self._demo_mode = False
        self._active_backend: DeviceBackend = self._ios_backend

        self._light_mode = False
        self._view_mode = "grid"  # "grid" | "list"
        self._active_chip = "all"  # "all" | "screenshot" | "downloaded" | "video" | "large"
        self._pre_large_sort: Optional[str] = None
        self._transfer_mode = "copy"  # "copy" | "move" | "delete"

        self._devices: list[DeviceInfo] = []
        self._apps: list[AppContainer] = []
        self._photo_folders: list[tuple[str, str]] = []
        self._current_section: FileSection = FileSection.PHOTOS_VIDEOS
        self._section_files: list[RemoteFile] = []
        self._visible_files: list[RemoteFile] = []
        self._streamed_any_batch = False
        self._selected_files: dict[tuple[str, str], RemoteFile] = {}
        self._previewed_file: Optional[RemoteFile] = None

        self._thumb_cache: dict[tuple[str, str], Optional[bytes]] = {}
        self._thumb_queue: deque[RemoteFile] = deque()
        self._thumb_queued_keys: set[tuple[str, str]] = set()
        self._thumb_worker_busy = False

        self._preview_media_dir = Path(tempfile.mkdtemp(prefix="pocketpull_preview_"))
        self._preview_media_cache: dict[tuple[str, str], Path] = {}
        self._suppress_delete_only_prompt = False
        self._updating_table = False

        self._scan_worker: Optional[DeviceScanWorker] = None
        self._connect_worker: Optional[ConnectWorker] = None
        self._section_worker: Optional[SectionScanWorker] = None
        self._retiring_section_workers: list[SectionScanWorker] = []
        self._scan_generation = 0
        self._transfer_worker: Optional[TransferWorker] = None
        self._active_thumb_workers: list[ThumbnailWorker] = []
        self._preview_media_worker: Optional[PreviewMediaWorker] = None
        self._media_player = None
        self._audio_output = None
        self._current_media_path: Optional[Path] = None

        self._build_ui()
        self._setup_shortcuts()

        if start_demo:
            self._toggle_demo_mode(True)
        else:
            self._refresh_devices()

    # ------------------------------------------------------------------ UI setup

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        root_layout.addWidget(self._build_header())

        body_layout = QHBoxLayout()
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)
        body_layout.addWidget(self._build_sidebar())

        right_container = QWidget()
        right_layout = QVBoxLayout(right_container)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        self._workspace_stack = QStackedWidget()
        self._workspace_stack.addWidget(self._build_welcome_page())
        self._workspace_stack.addWidget(self._build_browser_page())
        right_layout.addWidget(self._workspace_stack, stretch=1)
        right_layout.addWidget(self._build_transfer_dock())

        body_layout.addWidget(right_container, stretch=1)
        root_layout.addLayout(body_layout, stretch=1)

    def _build_header(self) -> QFrame:
        header = QFrame()
        header.setObjectName("HeaderBar")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(12)

        # App Icon + Brand
        logo_lbl = QLabel()
        logo_path = get_asset_path("iphonepull.png")
        if logo_path is not None:
            pix = QPixmap(str(logo_path)).scaled(
                30, 30, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            logo_lbl.setPixmap(pix)
            layout.addWidget(logo_lbl)

        brand_box = QVBoxLayout()
        brand_box.setSpacing(0)
        title = QLabel(__app_name__)
        title.setObjectName("AppTitle")
        subtitle = QLabel("Open-Source iPhone USB Extractor")
        subtitle.setObjectName("MutedText")
        brand_box.addWidget(title)
        brand_box.addWidget(subtitle)
        layout.addLayout(brand_box)

        layout.addSpacing(14)

        self._device_combo = QComboBox()
        self._device_combo.setMinimumWidth(290)
        self._device_combo.currentIndexChanged.connect(self._on_device_selected)
        layout.addWidget(self._device_combo)

        self._storage_badge = QLabel("Disconnected")
        self._storage_badge.setObjectName("BadgeInfo")
        layout.addWidget(self._storage_badge)

        layout.addStretch()

        self._refresh_devices_btn = QPushButton("↻ Refresh")
        self._refresh_devices_btn.clicked.connect(self._refresh_devices)
        layout.addWidget(self._refresh_devices_btn)

        self._demo_btn = QPushButton("🧪 Demo")
        self._demo_btn.setObjectName("DemoButton")
        self._demo_btn.setCheckable(True)
        self._demo_btn.setToolTip("Launch a sandboxed virtual iPhone to test pulling and deleting safely")
        self._demo_btn.clicked.connect(lambda checked: self._toggle_demo_mode(checked))
        layout.addWidget(self._demo_btn)

        self._theme_btn = QPushButton("☀ Light")
        self._theme_btn.setToolTip("Toggle between Linear Dark and Light theme")
        self._theme_btn.clicked.connect(self._toggle_theme)
        layout.addWidget(self._theme_btn)

        return header

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(232)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(12, 14, 12, 12)
        layout.setSpacing(8)

        # Device Storage Card
        storage_card = QFrame()
        storage_card.setObjectName("Card")
        sc_layout = QVBoxLayout(storage_card)
        sc_layout.setContentsMargins(12, 10, 12, 10)
        sc_layout.setSpacing(6)

        sc_top = QHBoxLayout()
        sc_lbl = QLabel("iPhone Storage")
        sc_lbl.setObjectName("MutedText")
        self._sidebar_free_label = QLabel("—")
        self._sidebar_free_label.setStyleSheet("font-size: 11px; font-weight: 600;")
        sc_top.addWidget(sc_lbl)
        sc_top.addStretch()
        sc_top.addWidget(self._sidebar_free_label)
        sc_layout.addLayout(sc_top)

        self._storage_bar = QProgressBar()
        self._storage_bar.setObjectName("StorageBar")
        self._storage_bar.setTextVisible(False)
        self._storage_bar.setRange(0, 100)
        self._storage_bar.setValue(0)
        sc_layout.addWidget(self._storage_bar)

        self._sidebar_cap_label = QLabel("No device connected")
        self._sidebar_cap_label.setObjectName("MutedText")
        sc_layout.addWidget(self._sidebar_cap_label)
        layout.addWidget(storage_card)

        # Navigation
        sec_heading = QLabel("LIBRARY")
        sec_heading.setObjectName("MutedText")
        sec_heading.setStyleSheet("font-size: 11px; font-weight: 600; letter-spacing: 0.8px; padding-left: 6px;")
        layout.addWidget(sec_heading)

        self._nav_buttons: dict[FileSection, QPushButton] = {}
        for section in FileSection:
            btn = QPushButton(f"{SECTION_ICONS[section]}  {section.label}")
            btn.setObjectName("NavButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, s=section: self._select_section(s))
            layout.addWidget(btn)
            self._nav_buttons[section] = btn

        self._update_nav_styles()
        layout.addStretch()

        # Selection Queue Card
        self._queue_card = QFrame()
        self._queue_card.setObjectName("Card")
        q_layout = QVBoxLayout(self._queue_card)
        q_layout.setContentsMargins(12, 10, 12, 10)
        q_layout.setSpacing(6)
        q_head = QHBoxLayout()
        q_title = QLabel("Selection Queue")
        q_title.setStyleSheet("font-weight: 600; font-size: 12px;")
        q_head.addWidget(q_title)
        q_head.addStretch()
        q_layout.addLayout(q_head)

        self._queue_summary_label = QLabel("0 files · 0 B")
        self._queue_summary_label.setObjectName("MutedText")
        self._clear_all_selected_btn = QPushButton("Clear Selection")
        self._clear_all_selected_btn.clicked.connect(self._clear_all_selected)
        self._clear_all_selected_btn.setEnabled(False)
        q_layout.addWidget(self._queue_summary_label)
        q_layout.addWidget(self._clear_all_selected_btn)
        layout.addWidget(self._queue_card)

        self._apple_usb_btn = QPushButton("⚡ Enable Full USB Mode")
        self._apple_usb_btn.setToolTip(
            "Check or install Apple USB Support (usbmuxd) for Voice Memos, App Documents, and Downloads"
        )
        self._apple_usb_btn.clicked.connect(self._open_apple_usb_setup_dialog)
        layout.addWidget(self._apple_usb_btn)
        self._refresh_apple_usb_button()

        help_btn = QPushButton("ℹ USB & Safety Guide")
        help_btn.clicked.connect(self._open_help_dialog)
        layout.addWidget(help_btn)

        return sidebar

    def _build_welcome_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(40, 40, 40, 40)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        card = QFrame()
        card.setObjectName("Card")
        card.setMaximumWidth(560)
        c_layout = QVBoxLayout(card)
        c_layout.setContentsMargins(28, 28, 28, 28)
        c_layout.setSpacing(14)

        heading = QLabel("Connect Your iPhone to Get Started")
        heading.setObjectName("SectionTitle")
        c_layout.addWidget(heading)

        self._welcome_status = QLabel(
            "Plug your iPhone in over USB, unlock the screen, and tap <b>Trust This Computer</b>.<br>"
            "Then click <b>Scan for iPhone</b> to browse Photos & Videos, Voice Memos, "
            "App Documents, Downloads, and all USB-accessible files."
        )
        self._welcome_status.setWordWrap(True)
        self._welcome_status.setTextFormat(Qt.TextFormat.RichText)
        self._welcome_status.setObjectName("MutedText")
        c_layout.addWidget(self._welcome_status)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        retry_btn = QPushButton("↻ Scan for iPhone")
        retry_btn.setObjectName("PrimaryButton")
        retry_btn.clicked.connect(self._refresh_devices)

        try_demo_btn = QPushButton("🧪 Try Demo iPhone")
        try_demo_btn.clicked.connect(lambda: self._toggle_demo_mode(True))

        help_btn = QPushButton("USB Setup Help")
        help_btn.clicked.connect(self._open_help_dialog)

        btn_row.addWidget(retry_btn)
        btn_row.addWidget(try_demo_btn)
        btn_row.addWidget(help_btn)
        btn_row.addStretch()
        c_layout.addLayout(btn_row)

        layout.addWidget(card)
        return page

    def _build_browser_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 12, 16, 10)
        layout.setSpacing(8)

        # Row 1: Title + Search + Date/Year + Sort + Grid/List Toggle
        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        self._section_title_label = QLabel(self._current_section.label)
        self._section_title_label.setObjectName("SectionTitle")
        top_row.addWidget(self._section_title_label)

        self._section_stats_badge = QLabel("0 items · 0 B")
        self._section_stats_badge.setObjectName("BadgeInfo")
        top_row.addWidget(self._section_stats_badge)

        top_row.addStretch()

        self._search_input = QLineEdit()
        self._search_input.setPlaceholderText("Search filename, origin, or path...")
        self._search_input.setClearButtonEnabled(True)
        self._search_input.setMinimumWidth(180)
        self._search_input.setMaximumWidth(250)
        self._search_input.textChanged.connect(self._apply_filters)
        top_row.addWidget(self._search_input)

        # Date range filter (prunes WPD YYYYMM folders for instant scanning)
        self._date_filter_combo = QComboBox()
        for preset in DateFilterPreset:
            self._date_filter_combo.addItem(preset.label, preset.value)
        self._date_filter_combo.currentIndexChanged.connect(self._on_date_filter_changed)
        top_row.addWidget(self._date_filter_combo)

        self._custom_year_combo = QComboBox()
        self._custom_year_combo.setEditable(False)
        self._custom_year_combo.setMinimumWidth(82)
        self._populate_year_choices([])
        self._custom_year_combo.currentIndexChanged.connect(self._on_custom_year_changed)
        self._custom_year_combo.setVisible(False)
        top_row.addWidget(self._custom_year_combo)

        self._sort_combo = QComboBox()
        self._sort_combo.addItem("Newest First", "newest")
        self._sort_combo.addItem("Largest First", "largest")
        self._sort_combo.addItem("Oldest First", "oldest")
        self._sort_combo.addItem("Name (A–Z)", "name")
        self._sort_combo.currentIndexChanged.connect(self._on_sort_changed)
        top_row.addWidget(self._sort_combo)

        # Segmented Grid / List View Switcher
        view_seg = QFrame()
        view_seg.setObjectName("SegmentedBar")
        vs_layout = QHBoxLayout(view_seg)
        vs_layout.setContentsMargins(2, 2, 2, 2)
        vs_layout.setSpacing(2)

        self._grid_view_btn = QPushButton("⊞ Grid")
        self._grid_view_btn.setObjectName("SegButton")
        self._grid_view_btn.clicked.connect(lambda: self._set_view_mode("grid"))
        self._list_view_btn = QPushButton("☰ List")
        self._list_view_btn.setObjectName("SegButton")
        self._list_view_btn.clicked.connect(lambda: self._set_view_mode("list"))
        vs_layout.addWidget(self._grid_view_btn)
        vs_layout.addWidget(self._list_view_btn)
        top_row.addWidget(view_seg)

        self._refresh_section_btn = QPushButton("↻")
        self._refresh_section_btn.setToolTip("Reload current section")
        self._refresh_section_btn.setFixedWidth(32)
        self._refresh_section_btn.clicked.connect(self._load_current_section)
        top_row.addWidget(self._refresh_section_btn)

        layout.addLayout(top_row)

        # Row 2: Clickable Filter Chips + Contextual Folder/App/AFC Root + Selection Controls
        chips_row = QHBoxLayout()
        chips_row.setSpacing(6)

        self._chip_buttons: dict[str, QPushButton] = {}
        self._chips_container = QWidget()
        cc_layout = QHBoxLayout(self._chips_container)
        cc_layout.setContentsMargins(0, 0, 0, 0)
        cc_layout.setSpacing(6)
        for chip_id, chip_label in FILTER_CHIPS:
            btn = QPushButton(chip_label)
            btn.setObjectName("ChipButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, cid=chip_id: self._select_chip(cid))
            cc_layout.addWidget(btn)
            self._chip_buttons[chip_id] = btn
        chips_row.addWidget(self._chips_container)

        # Contextual Folder / App / AFC Root selectors
        self._folder_filter = QComboBox()
        self._folder_filter.setMinimumWidth(145)
        self._folder_filter.currentIndexChanged.connect(self._on_folder_filter_changed)
        self._folder_filter.setVisible(False)
        chips_row.addWidget(self._folder_filter)

        self._app_filter = QComboBox()
        self._app_filter.setMinimumWidth(180)
        self._app_filter.currentIndexChanged.connect(self._on_app_filter_changed)
        self._app_filter.setVisible(False)
        chips_row.addWidget(self._app_filter)

        self._root_path_input = QLineEdit("/")
        self._root_path_input.setMaximumWidth(180)
        self._root_path_input.setPlaceholderText("AFC root path (e.g. /)")
        self._root_path_input.returnPressed.connect(self._load_current_section)
        self._root_path_input.setVisible(False)
        chips_row.addWidget(self._root_path_input)

        self._root_go_btn = QPushButton("Go")
        self._root_go_btn.clicked.connect(self._load_current_section)
        self._root_go_btn.setVisible(False)
        chips_row.addWidget(self._root_go_btn)

        chips_row.addStretch()

        select_visible_btn = QPushButton("Select Visible")
        select_visible_btn.setToolTip("Select all currently filtered items (Ctrl+A)")
        select_visible_btn.clicked.connect(self._select_all_visible)
        chips_row.addWidget(select_visible_btn)

        deselect_visible_btn = QPushButton("Deselect")
        deselect_visible_btn.clicked.connect(self._deselect_all_visible)
        chips_row.addWidget(deselect_visible_btn)

        self._preview_toggle_btn = QPushButton("Inspector")
        self._preview_toggle_btn.setCheckable(True)
        self._preview_toggle_btn.setChecked(True)
        self._preview_toggle_btn.toggled.connect(self._on_preview_toggled)
        chips_row.addWidget(self._preview_toggle_btn)

        layout.addLayout(chips_row)

        # Scan Status Row
        scan_row = QHBoxLayout()
        scan_row.setSpacing(8)
        self._scan_status_label = QLabel("")
        self._scan_status_label.setObjectName("MutedText")
        self._scan_status_label.setVisible(False)
        scan_row.addWidget(self._scan_status_label, stretch=1)

        self._stop_scan_btn = QPushButton("⏹ Stop Scan")
        self._stop_scan_btn.setVisible(False)
        self._stop_scan_btn.clicked.connect(self._stop_section_scan)
        scan_row.addWidget(self._stop_scan_btn)

        self._unlock_usb_btn = QPushButton("⚡ Install Apple USB Support")
        self._unlock_usb_btn.setObjectName("PrimaryButton")
        self._unlock_usb_btn.setVisible(False)
        self._unlock_usb_btn.clicked.connect(self._open_apple_usb_setup_dialog)
        scan_row.addWidget(self._unlock_usb_btn)
        layout.addLayout(scan_row)

        # Splitter: (Grid / List Stack) + Right Slide-out Inspector
        self._browser_splitter = QSplitter(Qt.Orientation.Horizontal)

        self._view_stack = QStackedWidget()

        # Page 0: Virtualized Photo Grid
        self._grid_view = PhotoGridView()
        self._grid_view.file_focused.connect(self._update_preview_for_file)
        self._grid_view.toggle_selection_requested.connect(self._toggle_file_selection)
        self._grid_view.visible_thumbnails_needed.connect(self._queue_grid_thumbnails)
        self._view_stack.addWidget(self._grid_view)

        # Page 1: High-Performance List Table
        self._table = QTableWidget(0, 8)
        self._table.setHorizontalHeaderLabels(
            ["", "Name", "Type", "Origin", "Source", "Size", "Modified", "Device Path"]
        )
        self._table.setAlternatingRowColors(True)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.setSortingEnabled(True)
        self._table.itemChanged.connect(self._on_table_item_changed)
        self._table.cellDoubleClicked.connect(self._on_table_double_click)
        self._table.currentCellChanged.connect(self._on_current_row_changed)

        hdr = self._table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(0, 38)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self._table.setColumnWidth(1, 210)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self._table.setColumnWidth(2, 74)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self._table.setColumnWidth(3, 138)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
        self._table.setColumnWidth(4, 115)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Interactive)
        self._table.setColumnWidth(5, 88)
        hdr.setSectionResizeMode(6, QHeaderView.ResizeMode.Interactive)
        self._table.setColumnWidth(6, 132)
        hdr.setSectionResizeMode(7, QHeaderView.ResizeMode.Stretch)
        hdr.setSortIndicatorShown(True)
        hdr.setSortIndicator(6, Qt.SortOrder.DescendingOrder)
        self._view_stack.addWidget(self._table)

        self._browser_splitter.addWidget(self._view_stack)
        self._preview_panel = self._build_preview_panel()
        self._browser_splitter.addWidget(self._preview_panel)
        self._browser_splitter.setStretchFactor(0, 3)
        self._browser_splitter.setStretchFactor(1, 1)
        self._browser_splitter.setSizes([760, 310])

        layout.addWidget(self._browser_splitter, stretch=1)

        self._update_chip_styles()
        self._set_view_mode("grid")
        return page

    def _build_preview_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("Card")
        panel.setMinimumWidth(270)
        panel.setMaximumWidth(400)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        head_row = QHBoxLayout()
        heading = QLabel("INSPECTOR")
        heading.setObjectName("MutedText")
        heading.setStyleSheet("font-size: 11px; font-weight: 700; letter-spacing: 0.8px;")
        self._inspector_origin_badge = QLabel("—")
        self._inspector_origin_badge.setObjectName("BadgeInfo")
        head_row.addWidget(heading)
        head_row.addStretch()
        head_row.addWidget(self._inspector_origin_badge)
        layout.addLayout(head_row)

        self._preview_visual_stack = QStackedWidget()
        self._preview_visual_stack.setMinimumHeight(210)

        self._preview_image_label = QLabel("Select a file to preview")
        self._preview_image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._preview_image_label.setMinimumHeight(210)
        self._preview_image_label.setWordWrap(True)
        self._preview_image_label.setStyleSheet(
            "background-color: #070709; border: 1px solid #222229; border-radius: 7px; color: #6b6b7a; padding: 12px;"
        )
        self._preview_visual_stack.addWidget(self._preview_image_label)

        if _HAS_MULTIMEDIA:
            self._video_widget = QVideoWidget()
            self._video_widget.setMinimumHeight(210)
            self._video_widget.setStyleSheet("background-color: #000000; border-radius: 7px;")
            self._preview_visual_stack.addWidget(self._video_widget)

            self._media_player = QMediaPlayer(self)
            self._audio_output = QAudioOutput(self)
            self._media_player.setAudioOutput(self._audio_output)
            self._media_player.setVideoOutput(self._video_widget)
            self._media_player.positionChanged.connect(self._on_media_position_changed)
            self._media_player.durationChanged.connect(self._on_media_duration_changed)
            self._media_player.playbackStateChanged.connect(self._on_media_state_changed)
            self._media_player.errorOccurred.connect(self._on_media_error)
        else:
            self._video_widget = None

        layout.addWidget(self._preview_visual_stack)

        # Media playback controls
        self._media_controls_frame = QFrame()
        mc_layout = QVBoxLayout(self._media_controls_frame)
        mc_layout.setContentsMargins(0, 0, 0, 0)
        mc_layout.setSpacing(6)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        self._play_media_btn = QPushButton("▶ Play Video")
        self._play_media_btn.setObjectName("PrimaryButton")
        self._play_media_btn.clicked.connect(self._on_play_media_clicked)
        btn_row.addWidget(self._play_media_btn)

        self._stop_media_btn = QPushButton("⏹ Stop")
        self._stop_media_btn.setVisible(False)
        self._stop_media_btn.clicked.connect(self._stop_media_playback)
        btn_row.addWidget(self._stop_media_btn)

        self._open_ext_player_btn = QPushButton("↗ External")
        self._open_ext_player_btn.setVisible(False)
        self._open_ext_player_btn.clicked.connect(self._open_in_external_player)
        btn_row.addWidget(self._open_ext_player_btn)
        mc_layout.addLayout(btn_row)

        seek_row = QHBoxLayout()
        seek_row.setSpacing(6)
        self._media_slider = QSlider(Qt.Orientation.Horizontal)
        self._media_slider.setRange(0, 0)
        self._media_slider.sliderMoved.connect(self._on_media_seek)
        self._media_slider.setVisible(False)
        seek_row.addWidget(self._media_slider, stretch=1)

        self._media_time_label = QLabel("00:00 / 00:00")
        self._media_time_label.setObjectName("MutedText")
        self._media_time_label.setVisible(False)
        seek_row.addWidget(self._media_time_label)
        mc_layout.addLayout(seek_row)

        self._media_status_label = QLabel("")
        self._media_status_label.setObjectName("MutedText")
        self._media_status_label.setWordWrap(True)
        self._media_status_label.setVisible(False)
        mc_layout.addWidget(self._media_status_label)

        self._media_controls_frame.setVisible(False)
        layout.addWidget(self._media_controls_frame)

        self._preview_name_label = QLabel("—")
        self._preview_name_label.setWordWrap(True)
        self._preview_name_label.setStyleSheet("font-weight: 600; font-size: 13px;")
        layout.addWidget(self._preview_name_label)

        self._preview_meta_label = QLabel("Click any photo, video, or file to inspect details.")
        self._preview_meta_label.setObjectName("MutedText")
        self._preview_meta_label.setWordWrap(True)
        layout.addWidget(self._preview_meta_label)

        self._preview_toggle_select_btn = QPushButton("Select This File")
        self._preview_toggle_select_btn.setEnabled(False)
        self._preview_toggle_select_btn.clicked.connect(self._toggle_previewed_selection)
        layout.addWidget(self._preview_toggle_select_btn)

        layout.addStretch()
        return panel

    def _build_transfer_dock(self) -> QFrame:
        dock = QFrame()
        dock.setObjectName("TransferDock")
        layout = QVBoxLayout(dock)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(8)

        # Row 1: Segmented 3-Mode Switcher + Destination + Primary CTA
        top_row = QHBoxLayout()
        top_row.setSpacing(10)

        mode_seg = QFrame()
        mode_seg.setObjectName("SegmentedBar")
        ms_layout = QHBoxLayout(mode_seg)
        ms_layout.setContentsMargins(3, 3, 3, 3)
        ms_layout.setSpacing(2)

        self._mode_copy_btn = QPushButton("Copy Only")
        self._mode_copy_btn.setObjectName("SegButton")
        self._mode_copy_btn.clicked.connect(lambda: self._set_transfer_mode("copy"))

        self._mode_move_btn = QPushButton("Pull & Delete")
        self._mode_move_btn.setObjectName("SegButton")
        self._mode_move_btn.clicked.connect(lambda: self._set_transfer_mode("move"))

        self._mode_delete_btn = QPushButton("Delete Only")
        self._mode_delete_btn.setObjectName("SegButton")
        self._mode_delete_btn.clicked.connect(lambda: self._set_transfer_mode("delete"))

        ms_layout.addWidget(self._mode_copy_btn)
        ms_layout.addWidget(self._mode_move_btn)
        ms_layout.addWidget(self._mode_delete_btn)
        top_row.addWidget(mode_seg)

        # Destination controls
        self._dest_row_widget = QWidget()
        dest_row = QHBoxLayout(self._dest_row_widget)
        dest_row.setContentsMargins(0, 0, 0, 0)
        dest_row.setSpacing(6)

        dest_label = QLabel("Save to:")
        dest_label.setObjectName("MutedText")
        dest_row.addWidget(dest_label)

        default_dest = str(Path.home() / "iPhonePull_Exports")
        self._dest_input = QLineEdit(default_dest)
        dest_row.addWidget(self._dest_input, stretch=2)

        browse_btn = QPushButton("Browse")
        browse_btn.clicked.connect(self._browse_destination)
        dest_row.addWidget(browse_btn)

        open_dest_btn = QPushButton("Open")
        open_dest_btn.clicked.connect(self._open_destination_folder)
        dest_row.addWidget(open_dest_btn)

        self._org_combo = QComboBox()
        for mode in OrganizationMode:
            self._org_combo.addItem(mode.label, mode.value)
        dest_row.addWidget(self._org_combo)

        self._collision_combo = QComboBox()
        for pol in CollisionPolicy:
            self._collision_combo.addItem(pol.label, pol.value)
        dest_row.addWidget(self._collision_combo)

        top_row.addWidget(self._dest_row_widget, stretch=1)

        self._cancel_btn = QPushButton("Cancel")
        self._cancel_btn.setVisible(False)
        self._cancel_btn.clicked.connect(self._cancel_transfer)
        top_row.addWidget(self._cancel_btn)

        self._pull_btn = QPushButton("Pull Selected Files")
        self._pull_btn.setObjectName("PrimaryButton")
        self._pull_btn.setEnabled(False)
        self._pull_btn.clicked.connect(self._start_transfer)
        top_row.addWidget(self._pull_btn)

        layout.addLayout(top_row)

        # Row 2: Safety Pill + Dry Run + Log + Keyboard Hints
        sub_row = QHBoxLayout()
        sub_row.setSpacing(10)

        self._safety_pill = QLabel("Copy Only — iPhone files remain untouched")
        self._safety_pill.setObjectName("BadgeSafe")
        sub_row.addWidget(self._safety_pill)

        self._dry_run_checkbox = QCheckBox("Dry Run")
        self._dry_run_checkbox.setToolTip("Simulate without writing or deleting any files")
        sub_row.addWidget(self._dry_run_checkbox)

        sub_row.addStretch()

        kbd_hint = QLabel("Space: Play/Select  ·  Ctrl+A: Select Visible  ·  Esc: Clear")
        kbd_hint.setObjectName("KbdHint")
        sub_row.addWidget(kbd_hint)

        self._log_toggle_btn = QPushButton("Log")
        self._log_toggle_btn.setCheckable(True)
        self._log_toggle_btn.toggled.connect(lambda checked: self._log_view.setVisible(checked))
        sub_row.addWidget(self._log_toggle_btn)

        layout.addLayout(sub_row)

        # Row 3: Live Progress Bar
        prog_row = QHBoxLayout()
        prog_row.setSpacing(10)
        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._progress_bar.setVisible(False)
        prog_row.addWidget(self._progress_bar, stretch=1)

        self._progress_label = QLabel("")
        self._progress_label.setObjectName("MutedText")
        self._progress_label.setVisible(False)
        prog_row.addWidget(self._progress_label)
        layout.addLayout(prog_row)

        # Collapsible Log
        self._log_view = QPlainTextEdit()
        self._log_view.setObjectName("TransferLog")
        self._log_view.setReadOnly(True)
        self._log_view.setMaximumHeight(120)
        self._log_view.setVisible(False)
        layout.addWidget(self._log_view)

        self._set_transfer_mode("copy")
        return dock

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+A"), self).activated.connect(self._shortcut_select_all)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self).activated.connect(self._shortcut_escape)
        QShortcut(QKeySequence(Qt.Key.Key_Space), self).activated.connect(self._shortcut_space)

    def _is_text_input_focused(self) -> bool:
        w = QApplication.focusWidget()
        return isinstance(w, (QLineEdit, QPlainTextEdit))

    def _shortcut_select_all(self) -> None:
        if not self._is_text_input_focused() and self._workspace_stack.currentIndex() == 1:
            self._select_all_visible()

    def _shortcut_escape(self) -> None:
        if _HAS_MULTIMEDIA and self._media_player is not None:
            if self._media_player.playbackState() != QMediaPlayer.PlaybackState.StoppedState:
                self._stop_media_playback()
                return
        if not self._is_text_input_focused() and self._selected_files:
            self._clear_all_selected()

    def _shortcut_space(self) -> None:
        if self._is_text_input_focused() or self._workspace_stack.currentIndex() != 1:
            return
        if self._previewed_file is None:
            return
        if self._previewed_file.media_kind in {"Video", "Audio"} and self._preview_panel.isVisible():
            self._on_play_media_clicked()
        else:
            self._toggle_file_selection(self._previewed_file)

    # ------------------------------------------------------------ Theme & View Mode

    def _toggle_theme(self) -> None:
        self._light_mode = not self._light_mode
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(LINEAR_LIGHT_STYLESHEET if self._light_mode else LINEAR_DARK_STYLESHEET)
        self._grid_view.set_light_mode(self._light_mode)
        self._theme_btn.setText("🌙 Dark" if self._light_mode else "☀ Light")
        self._preview_image_label.setStyleSheet(
            "background-color: #f4f4f6; border: 1px solid #e4e4e7; border-radius: 7px; color: #71717a; padding: 12px;"
            if self._light_mode
            else "background-color: #070709; border: 1px solid #222229; border-radius: 7px; color: #6b6b7a; padding: 12px;"
        )

    def _set_view_mode(self, mode: str) -> None:
        self._view_mode = "grid" if mode == "grid" else "list"
        self._view_stack.setCurrentIndex(0 if self._view_mode == "grid" else 1)

        self._grid_view_btn.setProperty("segState", "active" if self._view_mode == "grid" else "")
        self._list_view_btn.setProperty("segState", "active" if self._view_mode == "list" else "")
        for b in (self._grid_view_btn, self._list_view_btn):
            b.style().unpolish(b)
            b.style().polish(b)

        if self._view_mode == "grid":
            self._grid_view.schedule_visible_thumbnails()

    def _set_transfer_mode(self, mode: str) -> None:
        if mode not in {"copy", "move", "delete"}:
            mode = "copy"
        self._transfer_mode = mode
        self._mode_copy_btn.setProperty("segState", "copy" if mode == "copy" else "")
        self._mode_move_btn.setProperty("segState", "move" if mode == "move" else "")
        self._mode_delete_btn.setProperty("segState", "delete" if mode == "delete" else "")
        for b in (self._mode_copy_btn, self._mode_move_btn, self._mode_delete_btn):
            b.style().unpolish(b)
            b.style().polish(b)
        self._update_delete_ui()

    # ------------------------------------------------------------ Mode & Devices

    def _toggle_demo_mode(self, enabled: bool) -> None:
        self._demo_mode = enabled
        self._demo_btn.blockSignals(True)
        self._demo_btn.setChecked(enabled)
        self._demo_btn.setProperty("active", "true" if enabled else "false")
        self._demo_btn.style().unpolish(self._demo_btn)
        self._demo_btn.style().polish(self._demo_btn)
        self._demo_btn.blockSignals(False)

        self._selected_files.clear()
        self._section_files.clear()
        self._visible_files.clear()
        self._thumb_cache.clear()
        self._thumb_queue.clear()
        self._thumb_queued_keys.clear()
        self._grid_view.grid_model.clear_pixmaps()
        self._clear_preview()
        self._update_selection_summary()

        if enabled:
            if self._demo_backend is None:
                self._demo_backend = DemoDeviceBackend()
            self._active_backend = self._demo_backend
            self._append_log("Switched to Demo Mode (sandboxed virtual iPhone).")
        else:
            self._active_backend = self._ios_backend
            self._append_log("Switched to Real USB iPhone mode.")

        self._refresh_devices()

    def _refresh_devices(self) -> None:
        if self._scan_worker and self._scan_worker.isRunning():
            return
        self._refresh_devices_btn.setEnabled(False)
        self._storage_badge.setText("Scanning...")
        self._scan_worker = DeviceScanWorker(self._active_backend, self)
        self._scan_worker.devices_found.connect(self._on_devices_found)
        self._scan_worker.failed.connect(self._on_device_scan_error)
        self._scan_worker.start()

    def _on_devices_found(self, devices: list[DeviceInfo]) -> None:
        self._refresh_devices_btn.setEnabled(True)
        self._devices = devices

        self._device_combo.blockSignals(True)
        self._device_combo.clear()
        if not devices:
            self._device_combo.addItem("No iPhone detected", None)
            self._storage_badge.setText("Disconnected")
            self._sidebar_free_label.setText("—")
            self._sidebar_cap_label.setText("No device connected")
            self._storage_bar.setValue(0)
            self._workspace_stack.setCurrentIndex(0)
            self._welcome_status.setText(
                "No iPhone detected over USB.<br>"
                "Plug in your device, unlock it, and tap <b>Trust This Computer</b>, then click <b>Scan for iPhone</b>.<br>"
                "Or click <b>Try Demo iPhone</b> to explore every section safely right now."
            )
        else:
            for dev in devices:
                self._device_combo.addItem(dev.display_title, dev.udid)
        self._device_combo.blockSignals(False)

        if devices:
            self._connect_to_device(devices[0].udid)

    def _on_device_scan_error(self, message: str) -> None:
        self._refresh_devices_btn.setEnabled(True)
        self._storage_badge.setText("USB service unavailable")
        self._workspace_stack.setCurrentIndex(0)
        self._welcome_status.setText(
            f"<span style='color:#fda4af;'>{message}</span><br><br>"
            "You can still click <b>Try Demo iPhone</b> to test the full app immediately."
        )
        self._append_log(f"Device scan error: {message}")

    def _on_device_selected(self, index: int) -> None:
        udid = self._device_combo.itemData(index)
        if udid:
            self._connect_to_device(str(udid))

    def _connect_to_device(self, udid: str) -> None:
        if self._connect_worker and self._connect_worker.isRunning():
            return
        self._storage_badge.setText("Connecting...")
        self._connect_worker = ConnectWorker(self._active_backend, udid, self)
        self._connect_worker.connected.connect(self._on_device_connected)
        self._connect_worker.failed.connect(self._on_connect_error)
        self._connect_worker.start()

    def _on_device_connected(
        self,
        info: DeviceInfo,
        apps: list[AppContainer],
        photo_folders: list[tuple[str, str]],
    ) -> None:
        self._apps = apps
        self._photo_folders = photo_folders
        if info.total_disk_bytes and info.free_disk_bytes is not None:
            used = info.used_disk_bytes or 0
            pct = int(min(100, max(0, (used / info.total_disk_bytes) * 100)))
            self._storage_badge.setText(f"{format_bytes(info.free_disk_bytes)} free")
            self._sidebar_free_label.setText(f"{format_bytes(info.free_disk_bytes)} free")
            self._sidebar_cap_label.setText(
                f"{format_bytes(used)} / {format_bytes(info.total_disk_bytes)} ({pct}%)"
            )
            self._storage_bar.setValue(pct)
            self._storage_bar.setProperty("high", "true" if pct >= 90 else "false")
            self._storage_bar.style().unpolish(self._storage_bar)
            self._storage_bar.style().polish(self._storage_bar)
        else:
            self._storage_badge.setText(f"Connected ({info.connection_type})")
            self._sidebar_free_label.setText("Connected")
            self._sidebar_cap_label.setText(info.connection_type)
            self._storage_bar.setValue(0)

        self._app_filter.blockSignals(True)
        self._app_filter.clear()
        self._app_filter.addItem(f"All Apps ({len(apps)})", None)
        for app in apps:
            label = f"{app.display_name} ({app.version})" if app.version else app.display_name
            self._app_filter.addItem(label, app.bundle_id)
        self._app_filter.blockSignals(False)

        self._folder_filter.blockSignals(True)
        self._folder_filter.clear()
        self._folder_filter.addItem(f"All Folders ({len(photo_folders)})", None)
        for label, folder_id in photo_folders:
            self._folder_filter.addItem(label, folder_id)
        self._folder_filter.blockSignals(False)
        self._folder_filter.setVisible(
            self._current_section == FileSection.PHOTOS_VIDEOS and len(photo_folders) > 0
        )

        self._populate_year_choices([label for label, _ in photo_folders])

        self._date_filter_combo.blockSignals(True)
        if info.backend_kind == "windows_wpd" and len(photo_folders) > 12:
            idx_30 = self._date_filter_combo.findData(DateFilterPreset.LAST_30_DAYS.value)
            if idx_30 >= 0:
                self._date_filter_combo.setCurrentIndex(idx_30)
            self._custom_year_combo.setVisible(False)
        else:
            idx_all = self._date_filter_combo.findData(DateFilterPreset.ALL.value)
            if idx_all >= 0:
                self._date_filter_combo.setCurrentIndex(idx_all)
            self._custom_year_combo.setVisible(False)
        self._date_filter_combo.blockSignals(False)

        self._workspace_stack.setCurrentIndex(1)
        self._append_log(
            f"Connected to {info.display_title} ({len(photo_folders)} photo folders, {len(apps)} file-sharing apps)."
        )
        self._load_current_section()

    def _on_connect_error(self, message: str) -> None:
        self._storage_badge.setText("Connection failed")
        self._workspace_stack.setCurrentIndex(0)
        self._welcome_status.setText(f"<span style='color:#fda4af;'>{message}</span>")
        self._append_log(f"Connect error: {message}")

    # ------------------------------------------------------------ Sections & Chips

    def _select_section(self, section: FileSection) -> None:
        self._current_section = section
        self._update_nav_styles()
        self._section_title_label.setText(section.label)

        is_media_section = section in {FileSection.PHOTOS_VIDEOS, FileSection.ALL_USB_FILES}
        self._chips_container.setVisible(is_media_section)
        if not is_media_section:
            self._active_chip = "all"
            self._update_chip_styles()

        self._app_filter.setVisible(section == FileSection.APP_DOCUMENTS)
        self._folder_filter.setVisible(
            section == FileSection.PHOTOS_VIDEOS and len(self._photo_folders) > 0
        )
        is_all_usb = section == FileSection.ALL_USB_FILES
        self._root_path_input.setVisible(is_all_usb)
        self._root_go_btn.setVisible(is_all_usb)

        # Smart view default: Grid in Photos & Videos, List in Voice Memos / Apps / Downloads / All USB
        self._set_view_mode("grid" if section == FileSection.PHOTOS_VIDEOS else "list")

        if self._active_backend.current_device() is not None:
            self._load_current_section()

    def _update_nav_styles(self) -> None:
        for sec, btn in self._nav_buttons.items():
            btn.setProperty("active", "true" if sec == self._current_section else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _select_chip(self, chip_id: str) -> None:
        prev_chip = self._active_chip
        self._active_chip = chip_id
        self._update_chip_styles()

        # Auto-sort Largest First when viewing Large Media >= 25 MB, and restore prior sort when leaving
        if chip_id == "large" and prev_chip != "large":
            self._pre_large_sort = str(self._sort_combo.currentData() or "newest")
            idx_lg = self._sort_combo.findData("largest")
            if idx_lg >= 0:
                self._sort_combo.blockSignals(True)
                self._sort_combo.setCurrentIndex(idx_lg)
                self._sort_combo.blockSignals(False)
        elif prev_chip == "large" and chip_id != "large" and self._pre_large_sort:
            idx_prev = self._sort_combo.findData(self._pre_large_sort)
            if idx_prev >= 0:
                self._sort_combo.blockSignals(True)
                self._sort_combo.setCurrentIndex(idx_prev)
                self._sort_combo.blockSignals(False)
            self._pre_large_sort = None

        self._apply_filters()

    def _update_chip_styles(self) -> None:
        for cid, btn in self._chip_buttons.items():
            btn.setProperty("active", "true" if cid == self._active_chip else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _update_chip_counts(self) -> None:
        base = [rf for rf in self._section_files if self._matches_base_filter(rf)]
        counts = {
            "all": len(base),
            "screenshot": sum(1 for f in base if f.media_origin == MediaOrigin.SCREENSHOT),
            "downloaded": sum(1 for f in base if f.media_origin == MediaOrigin.DOWNLOADED),
            "video": sum(1 for f in base if f.media_kind == "Video"),
            "large": sum(1 for f in base if f.size >= LARGE_MEDIA_BYTES),
        }
        for cid, label in FILTER_CHIPS:
            btn = self._chip_buttons.get(cid)
            if btn is not None:
                btn.setText(f"{label} ({counts[cid]})")

    def _on_app_filter_changed(self) -> None:
        if self._current_section == FileSection.APP_DOCUMENTS and self._active_backend.current_device():
            self._load_current_section()

    def _populate_year_choices(self, folder_labels: list[str]) -> None:
        now_yr = datetime.now().year
        years: set[int] = set(range(now_yr - 9, now_yr + 1))
        for label in folder_labels:
            m = re.search(r"((?:19|20)\d{2})", label)
            if m:
                yr = int(m.group(1))
                if 2007 <= yr <= now_yr + 1:
                    years.add(yr)

        self._custom_year_combo.blockSignals(True)
        prev_year = self._custom_year_combo.currentData()
        self._custom_year_combo.clear()
        for yr in sorted(years, reverse=True):
            self._custom_year_combo.addItem(str(yr), yr)
        if prev_year is not None:
            idx = self._custom_year_combo.findData(prev_year)
            if idx >= 0:
                self._custom_year_combo.setCurrentIndex(idx)
        self._custom_year_combo.blockSignals(False)

    def _current_date_preset(self) -> DateFilterPreset:
        raw = self._date_filter_combo.currentData()
        try:
            return DateFilterPreset(raw)
        except Exception:
            return DateFilterPreset.ALL

    def _active_date_filter(self) -> DateFilterSpec:
        preset = self._current_date_preset()
        custom_year: Optional[int] = None
        if preset == DateFilterPreset.CUSTOM_YEAR:
            yr_data = self._custom_year_combo.currentData()
            if isinstance(yr_data, int):
                custom_year = yr_data
            else:
                txt = self._custom_year_combo.currentText().strip()
                if txt.isdigit() and len(txt) == 4:
                    custom_year = int(txt)
        return DateFilterSpec(preset=preset, custom_year=custom_year)

    def _reset_folder_filter_to_all(self) -> None:
        if self._folder_filter.count() > 0 and self._folder_filter.currentIndex() != 0:
            self._folder_filter.blockSignals(True)
            self._folder_filter.setCurrentIndex(0)
            self._folder_filter.blockSignals(False)

    def _on_date_filter_changed(self) -> None:
        preset = self._current_date_preset()
        self._custom_year_combo.setVisible(preset == DateFilterPreset.CUSTOM_YEAR)
        self._reset_folder_filter_to_all()

        dev = self._active_backend.current_device()
        if dev is not None and dev.backend_kind == "windows_wpd":
            self._load_current_section()
        else:
            self._apply_filters()

    def _on_custom_year_changed(self, _index: int = -1) -> None:
        if self._current_date_preset() != DateFilterPreset.CUSTOM_YEAR:
            return
        self._reset_folder_filter_to_all()
        dev = self._active_backend.current_device()
        if dev is not None and dev.backend_kind == "windows_wpd":
            self._load_current_section()
        else:
            self._apply_filters()

    def _on_sort_changed(self) -> None:
        self._apply_filters()

    def _on_folder_filter_changed(self) -> None:
        if self._current_section == FileSection.PHOTOS_VIDEOS and self._active_backend.current_device():
            self._load_current_section()

    def _stop_section_scan(self) -> None:
        if self._section_worker and self._section_worker.isRunning():
            self._section_worker.request_cancel()
            self._scan_status_label.setText("Stopping scan (keeping loaded files)...")

    def _retire_section_worker(self, worker: SectionScanWorker) -> None:
        if worker in self._retiring_section_workers:
            self._retiring_section_workers.remove(worker)
        if self._section_worker is worker:
            self._section_worker = None
        worker.deleteLater()

    def _load_current_section(self) -> None:
        if self._active_backend.current_device() is None:
            return

        if self._section_worker is not None and self._section_worker.isRunning():
            old_worker = self._section_worker
            old_worker.request_cancel()
            if old_worker not in self._retiring_section_workers:
                self._retiring_section_workers.append(old_worker)

        self._scan_generation += 1
        gen = self._scan_generation

        app_id = self._app_filter.currentData() if self._current_section == FileSection.APP_DOCUMENTS else None
        if self._current_section == FileSection.ALL_USB_FILES:
            root_path = self._root_path_input.text().strip() or "/"
        elif self._current_section == FileSection.PHOTOS_VIDEOS and self._folder_filter.isVisible():
            root_path = self._folder_filter.currentData()
        else:
            root_path = None

        self._section_files = []
        self._visible_files = []
        self._streamed_any_batch = False
        self._thumb_queue.clear()
        self._thumb_queued_keys.clear()
        self._populate_views([])
        self._update_chip_counts()
        self._section_stats_badge.setText("Scanning...")

        self._refresh_section_btn.setEnabled(False)
        self._scan_status_label.setText(f"Scanning {self._current_section.label}...")
        self._scan_status_label.setVisible(True)
        self._stop_scan_btn.setVisible(True)
        self._unlock_usb_btn.setVisible(False)
        self._table.setSortingEnabled(False)

        worker = SectionScanWorker(
            self._active_backend,
            self._current_section,
            generation=gen,
            app_bundle_id=app_id,
            root_path=root_path,
            date_filter=self._active_date_filter(),
            parent=self,
        )
        worker.status_updated.connect(self._on_scan_status_updated)
        worker.files_batch.connect(self._on_section_batch)
        worker.files_loaded.connect(self._on_section_loaded)
        worker.failed.connect(self._on_section_error)
        worker.finished.connect(lambda w=worker: self._retire_section_worker(w))
        self._section_worker = worker
        worker.start()

    def _on_scan_status_updated(self, gen: int, text: str) -> None:
        if gen != self._scan_generation:
            return
        self._scan_status_label.setText(text)

    def _update_section_stats_badge(self) -> None:
        vis_size = sum(f.size for f in self._visible_files)
        self._section_stats_badge.setText(f"{len(self._visible_files)} items · {format_bytes(vis_size)}")

    def _on_section_batch(self, gen: int, section: FileSection, batch: list[RemoteFile]) -> None:
        if gen != self._scan_generation or section != self._current_section or not batch:
            return
        self._streamed_any_batch = True
        self._section_files.extend(batch)
        self._append_rows_matching_filter(batch)
        self._update_section_stats_badge()

    def _on_section_loaded(self, gen: int, section: FileSection, files: list[RemoteFile]) -> None:
        if gen != self._scan_generation:
            return
        self._refresh_section_btn.setEnabled(True)
        self._scan_status_label.setVisible(False)
        self._stop_scan_btn.setVisible(False)
        if section != self._current_section:
            return
        self._section_files = files
        self._apply_filters()

    def _on_section_error(self, gen: int, message: str) -> None:
        if gen != self._scan_generation:
            return
        self._refresh_section_btn.setEnabled(True)
        self._stop_scan_btn.setVisible(False)
        self._table.setSortingEnabled(True)
        self._scan_status_label.setText(f"Error: {message}")
        self._scan_status_label.setVisible(True)
        self._unlock_usb_btn.setVisible("usbmuxd" in message.lower() or "apple devices" in message.lower())
        self._append_log(f"Scan error in {self._current_section.label}: {message}")

    # ------------------------------------------------------------ Filtering & Sorting

    def _matches_base_filter(self, rf: RemoteFile) -> bool:
        date_spec = self._active_date_filter()
        if not date_spec.matches_datetime(rf.modified_at):
            return False
        query = self._search_input.text().strip().lower()
        if query:
            haystack = f"{rf.name} {rf.media_origin.label} {rf.source_label} {rf.remote_path}".lower()
            if query not in haystack:
                return False
        return True

    def _matches_active_filter(self, rf: RemoteFile) -> bool:
        if not self._matches_base_filter(rf):
            return False
        if self._chips_container.isVisible():
            if self._active_chip == "screenshot" and rf.media_origin != MediaOrigin.SCREENSHOT:
                return False
            if self._active_chip == "downloaded" and rf.media_origin != MediaOrigin.DOWNLOADED:
                return False
            if self._active_chip == "video" and rf.media_kind != "Video":
                return False
            if self._active_chip == "large" and rf.size < LARGE_MEDIA_BYTES:
                return False
        return True

    def _sort_files(self, files: list[RemoteFile]) -> list[RemoteFile]:
        mode = str(self._sort_combo.currentData() or "newest")
        if mode == "largest":
            return sorted(files, key=lambda f: f.size, reverse=True)
        if mode == "oldest":
            return sorted(files, key=lambda f: f.modified_at.timestamp() if f.modified_at else 0.0)
        if mode == "name":
            return sorted(files, key=lambda f: f.name.lower())
        return sorted(files, key=lambda f: f.modified_at.timestamp() if f.modified_at else 0.0, reverse=True)

    def _apply_filters(self) -> None:
        self._update_chip_counts()
        filtered = [rf for rf in self._section_files if self._matches_active_filter(rf)]
        ordered = self._sort_files(filtered)
        self._visible_files = ordered
        self._populate_views(ordered)
        self._update_section_stats_badge()

    def _append_rows_matching_filter(self, batch: list[RemoteFile]) -> None:
        matched = [rf for rf in batch if self._matches_active_filter(rf)]
        if not matched:
            return
        was_empty = len(self._visible_files) == 0
        self._visible_files.extend(matched)

        # Update Grid model incrementally
        self._grid_view.grid_model.append_files(matched)
        # Seed any already-cached thumbnails into grid model
        for rf in matched:
            k = file_key(rf)
            raw = self._thumb_cache.get(k)
            if raw and not self._grid_view.grid_model.has_pixmap(k):
                pix = QPixmap()
                if pix.loadFromData(raw):
                    self._grid_view.grid_model.set_pixmap(k, pix)

        # Update Table incrementally
        self._updating_table = True
        self._table.blockSignals(True)
        self._table.setUpdatesEnabled(False)
        start_row = self._table.rowCount()
        self._table.setRowCount(start_row + len(matched))
        for offset, rf in enumerate(matched):
            self._fill_table_row(start_row + offset, rf)
        self._table.setUpdatesEnabled(True)
        self._table.blockSignals(False)
        self._updating_table = False

        if was_empty and self._visible_files:
            self._focus_first_visible()
        if self._view_mode == "grid":
            self._grid_view.schedule_visible_thumbnails()

    def _fill_table_row(self, row: int, rf: RemoteFile) -> None:
        key = file_key(rf)
        checked = key in self._selected_files

        chk_item = QTableWidgetItem()
        chk_item.setFlags(
            Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        )
        chk_item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        chk_item.setData(Qt.ItemDataRole.UserRole, rf)
        self._table.setItem(row, 0, chk_item)

        self._table.setItem(row, 1, SortableTableItem(rf.name, rf.name.lower()))
        self._table.setItem(row, 2, SortableTableItem(rf.media_kind, rf.media_kind))
        self._table.setItem(row, 3, SortableTableItem(rf.media_origin.label, rf.media_origin.label.lower()))
        self._table.setItem(row, 4, SortableTableItem(rf.source_label, rf.source_label.lower()))

        size_item = SortableTableItem(format_bytes(rf.size), rf.size)
        size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._table.setItem(row, 5, size_item)

        if rf.modified_at:
            mod_str = rf.modified_at.strftime("%Y-%m-%d %H:%M")
            mod_ts = rf.modified_at.timestamp()
        else:
            mod_str = "—"
            mod_ts = 0.0
        self._table.setItem(row, 6, SortableTableItem(mod_str, mod_ts))
        self._table.setItem(row, 7, SortableTableItem(rf.remote_path, rf.remote_path.lower()))

    def _populate_views(self, files: list[RemoteFile]) -> None:
        # 1. Populate Grid Model
        self._grid_view.grid_model.set_files(files)
        self._grid_view.grid_model.set_selected_keys(set(self._selected_files.keys()))
        for rf in files:
            k = file_key(rf)
            raw = self._thumb_cache.get(k)
            if raw and not self._grid_view.grid_model.has_pixmap(k):
                pix = QPixmap()
                if pix.loadFromData(raw):
                    self._grid_view.grid_model.set_pixmap(k, pix)

        # 2. Populate Table
        self._updating_table = True
        self._table.blockSignals(True)
        self._table.setUpdatesEnabled(False)
        self._table.setSortingEnabled(False)
        self._table.setRowCount(len(files))
        for row, rf in enumerate(files):
            self._fill_table_row(row, rf)
        self._table.setUpdatesEnabled(True)
        self._table.blockSignals(False)
        self._sync_table_sort_indicator()
        self._table.setSortingEnabled(True)
        self._updating_table = False

        self._update_selection_summary()
        if files:
            self._focus_first_visible()
            if self._view_mode == "grid":
                self._grid_view.schedule_visible_thumbnails()
        else:
            self._clear_preview()

    def _sync_table_sort_indicator(self) -> None:
        mode = str(self._sort_combo.currentData() or "newest")
        hdr = self._table.horizontalHeader()
        if mode == "largest":
            hdr.setSortIndicator(5, Qt.SortOrder.DescendingOrder)
        elif mode == "oldest":
            hdr.setSortIndicator(6, Qt.SortOrder.AscendingOrder)
        elif mode == "name":
            hdr.setSortIndicator(1, Qt.SortOrder.AscendingOrder)
        else:
            hdr.setSortIndicator(6, Qt.SortOrder.DescendingOrder)

    def _focus_first_visible(self) -> None:
        if not self._visible_files:
            return
        self._table.selectRow(0)
        if self._grid_view.grid_model.rowCount() > 0:
            self._grid_view.setCurrentIndex(self._grid_view.grid_model.index(0, 0))
        self._update_preview_for_file(self._visible_files[0])

    # ------------------------------------------------------------ Preview & Lazy Thumbnails

    def _on_preview_toggled(self, visible: bool) -> None:
        self._preview_panel.setVisible(visible)

    def _on_current_row_changed(self, current_row: int, _cur_col: int, _prev_row: int, _prev_col: int) -> None:
        if current_row >= 0:
            self._update_preview_for_row(current_row)

    def _clear_preview(self) -> None:
        self._stop_media_playback()
        self._previewed_file = None
        self._inspector_origin_badge.setText("—")
        self._preview_image_label.setPixmap(QPixmap())
        self._preview_image_label.setText("Select a file to preview")
        self._preview_name_label.setText("—")
        self._preview_meta_label.setText("Click any photo, video, or file to inspect details.")
        self._preview_toggle_select_btn.setEnabled(False)
        self._preview_toggle_select_btn.setText("Select This File")
        self._media_controls_frame.setVisible(False)

    def _update_preview_for_row(self, row: int) -> None:
        chk = self._table.item(row, 0)
        if chk is None:
            self._clear_preview()
            return
        rf = chk.data(Qt.ItemDataRole.UserRole)
        if isinstance(rf, RemoteFile):
            self._update_preview_for_file(rf)

    def _update_preview_for_file(self, rf: RemoteFile) -> None:
        if self._previewed_file is not None and file_key(self._previewed_file) == file_key(rf):
            self._sync_preview_select_button()
            return

        self._stop_media_playback()
        self._previewed_file = rf
        self._inspector_origin_badge.setText(rf.media_origin.label)
        self._preview_name_label.setText(rf.name)
        mod_text = rf.modified_at.strftime("%Y-%m-%d %H:%M") if rf.modified_at else "Unknown"
        self._preview_meta_label.setText(
            f"Type: {rf.media_kind}\n"
            f"Origin: {rf.media_origin.label}\n"
            f"Size: {format_bytes(rf.size)}\n"
            f"Modified: {mod_text}\n"
            f"Source: {rf.source_label}\n"
            f"Path: {rf.remote_path}"
        )
        self._sync_preview_select_button()

        is_playable = rf.media_kind in {"Video", "Audio"}
        self._media_controls_frame.setVisible(is_playable)
        if is_playable:
            self._play_media_btn.setEnabled(True)
            self._play_media_btn.setText("▶ Play Video" if rf.media_kind == "Video" else "▶ Play Audio")
            self._stop_media_btn.setVisible(False)
            self._open_ext_player_btn.setVisible(file_key(rf) in self._preview_media_cache)
            self._media_slider.setVisible(False)
            self._media_time_label.setVisible(False)
            self._media_status_label.setVisible(False)

        key = file_key(rf)
        if key in self._thumb_cache:
            self._render_preview_bytes(rf, self._thumb_cache[key])
            return

        can_thumb = rf.media_kind in {"Photo", "Video"}
        if not can_thumb:
            self._render_preview_bytes(rf, None)
            return

        self._preview_image_label.setPixmap(QPixmap())
        self._preview_image_label.setText("Loading preview...")
        self._enqueue_thumbnail(rf, high_priority=True)

    def _queue_grid_thumbnails(self, files: list[RemoteFile]) -> None:
        # Keep queue focused on the current viewport so scrolling fast skips off-screen cards
        self._thumb_queue.clear()
        self._thumb_queued_keys.clear()
        for rf in files:
            self._enqueue_thumbnail(rf, high_priority=False)

    def _enqueue_thumbnail(self, rf: RemoteFile, high_priority: bool = False) -> None:
        key = file_key(rf)
        if key in self._thumb_cache or key in self._thumb_queued_keys:
            return
        self._thumb_queued_keys.add(key)
        if high_priority:
            self._thumb_queue.appendleft(rf)
        else:
            self._thumb_queue.append(rf)
        self._pump_thumbnail_queue()

    def _pump_thumbnail_queue(self) -> None:
        if self._thumb_worker_busy or not self._thumb_queue:
            return
        if self._active_backend.current_device() is None:
            self._thumb_queue.clear()
            self._thumb_queued_keys.clear()
            return
        rf = self._thumb_queue.popleft()
        key = file_key(rf)
        self._thumb_queued_keys.discard(key)
        if key in self._thumb_cache:
            self._pump_thumbnail_queue()
            return

        self._thumb_worker_busy = True
        worker = ThumbnailWorker(self._active_backend, key, rf, max_size=320, parent=self)
        worker.thumbnail_ready.connect(self._on_thumbnail_ready)
        worker.finished.connect(lambda w=worker: self._retire_thumb_worker(w))
        self._active_thumb_workers.append(worker)
        worker.start()

    def _retire_thumb_worker(self, worker: ThumbnailWorker) -> None:
        if worker in self._active_thumb_workers:
            self._active_thumb_workers.remove(worker)
        worker.deleteLater()
        self._thumb_worker_busy = False
        self._pump_thumbnail_queue()

    def _on_thumbnail_ready(self, key: tuple[str, str], data: Optional[bytes]) -> None:
        if len(self._thumb_cache) > 400:
            self._thumb_cache.clear()
        self._thumb_cache[key] = data
        if data:
            pix = QPixmap()
            if pix.loadFromData(data):
                self._grid_view.grid_model.set_pixmap(key, pix)
        if self._previewed_file is not None and file_key(self._previewed_file) == key:
            self._render_preview_bytes(self._previewed_file, data)

    def _render_preview_bytes(self, rf: RemoteFile, data: Optional[bytes]) -> None:
        if data:
            pix = QPixmap()
            if pix.loadFromData(data):
                scaled = pix.scaled(
                    260,
                    210,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                self._preview_image_label.setText("")
                self._preview_image_label.setPixmap(scaled)
                return

        self._preview_image_label.setPixmap(QPixmap())
        icon_map = {
            "Photo": "🖼",
            "Video": "🎬",
            "Audio": "🎵",
            "Document": "📄",
            "Archive": "📦",
            "Edit/Meta": "⚙️",
        }
        icon = icon_map.get(rf.media_kind, "📁")
        self._preview_image_label.setText(f"{icon}\n\n{rf.media_kind}\n{rf.extension.upper() or 'FILE'}")

    # ------------------------------------------------------------ Media Playback

    def _on_play_media_clicked(self) -> None:
        rf = self._previewed_file
        if rf is None or rf.media_kind not in {"Video", "Audio"}:
            return

        if (
            _HAS_MULTIMEDIA
            and self._media_player is not None
            and self._current_media_path is not None
            and self._preview_media_cache.get(file_key(rf)) == self._current_media_path
        ):
            if self._media_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                self._media_player.pause()
            else:
                self._media_player.play()
            return

        key = file_key(rf)
        cached_path = self._preview_media_cache.get(key)
        if cached_path is not None and cached_path.exists():
            self._start_local_media_playback(rf, cached_path)
            return

        if self._preview_media_worker and self._preview_media_worker.isRunning():
            self._preview_media_worker.request_cancel()
            self._preview_media_worker.wait(1000)

        safe_ext = rf.extension or ".bin"
        dest_path = self._preview_media_dir / f"preview_{abs(hash(key))}{safe_ext}"
        self._play_media_btn.setEnabled(False)
        self._media_status_label.setText(f"Downloading preview ({format_bytes(rf.size)})...")
        self._media_status_label.setVisible(True)

        self._preview_media_worker = PreviewMediaWorker(
            self._active_backend, key, rf, dest_path, parent=self
        )
        self._preview_media_worker.progress.connect(self._on_preview_media_progress)
        self._preview_media_worker.ready.connect(self._on_preview_media_ready)
        self._preview_media_worker.failed.connect(self._on_preview_media_failed)
        self._preview_media_worker.start()

    def _on_preview_media_progress(self, written: int, total: int) -> None:
        if total > 0:
            pct = int((written / total) * 100)
            self._media_status_label.setText(
                f"Loading preview: {pct}% ({format_bytes(written)} / {format_bytes(total)})"
            )
        else:
            self._media_status_label.setText(f"Loading preview: {format_bytes(written)}")

    def _on_preview_media_ready(self, key: tuple[str, str], local_path_str: str) -> None:
        path = Path(local_path_str)
        self._preview_media_cache[key] = path
        self._play_media_btn.setEnabled(True)
        if self._previewed_file is not None and file_key(self._previewed_file) == key:
            self._start_local_media_playback(self._previewed_file, path)

    def _on_preview_media_failed(self, key: tuple[str, str], message: str) -> None:
        self._play_media_btn.setEnabled(True)
        if self._previewed_file is not None and file_key(self._previewed_file) == key:
            self._media_status_label.setText(f"Preview error: {message}")
            self._media_status_label.setVisible(True)

    def _start_local_media_playback(self, rf: RemoteFile, local_path: Path) -> None:
        self._current_media_path = local_path
        self._open_ext_player_btn.setVisible(True)
        self._media_status_label.setVisible(False)

        if not _HAS_MULTIMEDIA or self._media_player is None:
            self._media_status_label.setText("Opening in system player...")
            self._media_status_label.setVisible(True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(local_path)))
            return

        self._preview_visual_stack.setCurrentIndex(
            1 if (rf.media_kind == "Video" and self._video_widget is not None) else 0
        )
        self._media_slider.setVisible(True)
        self._media_time_label.setVisible(True)
        self._stop_media_btn.setVisible(True)
        self._media_player.setSource(QUrl.fromLocalFile(str(local_path)))
        self._media_player.play()

    def _stop_media_playback(self) -> None:
        if self._preview_media_worker and self._preview_media_worker.isRunning():
            self._preview_media_worker.request_cancel()
        if _HAS_MULTIMEDIA and self._media_player is not None:
            self._media_player.stop()
            self._media_player.setSource(QUrl())
        self._current_media_path = None
        if hasattr(self, "_preview_visual_stack"):
            self._preview_visual_stack.setCurrentIndex(0)
        if hasattr(self, "_stop_media_btn"):
            self._stop_media_btn.setVisible(False)
            self._media_slider.setVisible(False)
            self._media_time_label.setVisible(False)
            self._media_status_label.setVisible(False)
            if self._previewed_file is not None:
                self._play_media_btn.setEnabled(True)
                self._play_media_btn.setText(
                    "▶ Play Video" if self._previewed_file.media_kind == "Video" else "▶ Play Audio"
                )

    def _open_in_external_player(self) -> None:
        if self._current_media_path and self._current_media_path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._current_media_path)))
        elif self._previewed_file is not None:
            cached = self._preview_media_cache.get(file_key(self._previewed_file))
            if cached and cached.exists():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(cached)))

    def _on_media_position_changed(self, position: int) -> None:
        if not self._media_slider.isSliderDown():
            self._media_slider.setValue(position)
        dur = self._media_player.duration() if self._media_player is not None else 0
        self._media_time_label.setText(f"{_format_ms(position)} / {_format_ms(dur)}")

    def _on_media_duration_changed(self, duration: int) -> None:
        self._media_slider.setRange(0, max(0, duration))
        pos = self._media_player.position() if self._media_player is not None else 0
        self._media_time_label.setText(f"{_format_ms(pos)} / {_format_ms(duration)}")

    def _on_media_seek(self, position: int) -> None:
        if self._media_player is not None:
            self._media_player.setPosition(position)

    def _on_media_state_changed(self, state) -> None:
        if not _HAS_MULTIMEDIA:
            return
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self._play_media_btn.setText("⏸ Pause")
        elif state == QMediaPlayer.PlaybackState.PausedState:
            self._play_media_btn.setText("▶ Resume")
        elif self._previewed_file is not None:
            self._play_media_btn.setText(
                "▶ Play Video" if self._previewed_file.media_kind == "Video" else "▶ Play Audio"
            )

    def _on_media_error(self, _error, error_string: str) -> None:
        self._media_status_label.setText(
            f"In-app playback error ({error_string}). Click '↗ External' to play in your system player."
        )
        self._media_status_label.setVisible(True)
        self._open_ext_player_btn.setVisible(True)

    # ------------------------------------------------------------ Selection Sync

    def _toggle_file_selection(self, rf: RemoteFile) -> None:
        key = file_key(rf)
        now_selected = key not in self._selected_files
        if now_selected:
            self._selected_files[key] = rf
        else:
            self._selected_files.pop(key, None)

        self._grid_view.grid_model.update_key_selection(key, now_selected)
        self._sync_table_checkbox_for_key(key, now_selected)
        self._update_selection_summary()

    def _sync_table_checkbox_for_key(self, key: tuple[str, str], checked: bool) -> None:
        self._updating_table = True
        self._table.blockSignals(True)
        for row in range(self._table.rowCount()):
            chk = self._table.item(row, 0)
            if chk is None:
                continue
            rf = chk.data(Qt.ItemDataRole.UserRole)
            if isinstance(rf, RemoteFile) and file_key(rf) == key:
                chk.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
                break
        self._table.blockSignals(False)
        self._updating_table = False

    def _sync_preview_select_button(self) -> None:
        if self._previewed_file is None:
            self._preview_toggle_select_btn.setEnabled(False)
            return
        self._preview_toggle_select_btn.setEnabled(True)
        selected = file_key(self._previewed_file) in self._selected_files
        self._preview_toggle_select_btn.setText("✓ Selected in Queue (Remove)" if selected else "+ Add to Queue")

    def _toggle_previewed_selection(self) -> None:
        if self._previewed_file is not None:
            self._toggle_file_selection(self._previewed_file)

    def _on_table_item_changed(self, item: QTableWidgetItem) -> None:
        if self._updating_table or item.column() != 0:
            return
        rf = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(rf, RemoteFile):
            return
        key = file_key(rf)
        checked = item.checkState() == Qt.CheckState.Checked
        if checked:
            self._selected_files[key] = rf
        else:
            self._selected_files.pop(key, None)
        self._grid_view.grid_model.update_key_selection(key, checked)
        self._update_selection_summary()

    def _on_table_double_click(self, row: int, _col: int) -> None:
        chk = self._table.item(row, 0)
        if chk is not None:
            rf = chk.data(Qt.ItemDataRole.UserRole)
            if isinstance(rf, RemoteFile):
                self._toggle_file_selection(rf)

    def _select_all_visible(self) -> None:
        for rf in self._visible_files:
            self._selected_files[file_key(rf)] = rf
        self._grid_view.grid_model.set_selected_keys(set(self._selected_files.keys()))
        self._updating_table = True
        self._table.blockSignals(True)
        self._table.setUpdatesEnabled(False)
        for row in range(self._table.rowCount()):
            chk = self._table.item(row, 0)
            if chk is not None:
                chk.setCheckState(Qt.CheckState.Checked)
        self._table.setUpdatesEnabled(True)
        self._table.blockSignals(False)
        self._updating_table = False
        self._update_selection_summary()

    def _deselect_all_visible(self) -> None:
        for rf in self._visible_files:
            self._selected_files.pop(file_key(rf), None)
        self._grid_view.grid_model.set_selected_keys(set(self._selected_files.keys()))
        self._updating_table = True
        self._table.blockSignals(True)
        self._table.setUpdatesEnabled(False)
        for row in range(self._table.rowCount()):
            chk = self._table.item(row, 0)
            if chk is not None:
                chk.setCheckState(Qt.CheckState.Unchecked)
        self._table.setUpdatesEnabled(True)
        self._table.blockSignals(False)
        self._updating_table = False
        self._update_selection_summary()

    def _clear_all_selected(self) -> None:
        self._selected_files.clear()
        self._grid_view.grid_model.set_selected_keys(set())
        self._updating_table = True
        self._table.blockSignals(True)
        self._table.setUpdatesEnabled(False)
        for row in range(self._table.rowCount()):
            chk = self._table.item(row, 0)
            if chk is not None:
                chk.setCheckState(Qt.CheckState.Unchecked)
        self._table.setUpdatesEnabled(True)
        self._table.blockSignals(False)
        self._updating_table = False
        self._update_selection_summary()

    def _update_selection_summary(self) -> None:
        count = len(self._selected_files)
        total_bytes = sum(f.size for f in self._selected_files.values())
        self._queue_summary_label.setText(
            f"{count} file{'s' if count != 1 else ''} · {format_bytes(total_bytes)}"
        )
        self._clear_all_selected_btn.setEnabled(count > 0)

        busy = self._transfer_worker is not None and self._transfer_worker.isRunning()
        self._pull_btn.setEnabled(count > 0 and not busy and self._active_backend.current_device() is not None)
        self._sync_preview_select_button()
        self._update_delete_ui()

    def _update_delete_ui(self) -> None:
        count = len(self._selected_files)
        total_bytes = sum(f.size for f in self._selected_files.values())
        suffix = f" ({count} · {format_bytes(total_bytes)})" if count > 0 else ""

        self._dest_row_widget.setEnabled(self._transfer_mode != "delete")

        if self._transfer_mode == "delete":
            self._safety_pill.setText("⚠ DELETE ONLY — No local copy will be saved")
            self._safety_pill.setObjectName("BadgeDanger")
            self._pull_btn.setText(f"Delete from iPhone{suffix}")
            self._pull_btn.setObjectName("DangerButton")
        elif self._transfer_mode == "move":
            self._safety_pill.setText("⚠ Verifies exact file size on disk before deleting from iPhone")
            self._safety_pill.setObjectName("BadgeWarn")
            self._pull_btn.setText(f"Pull & Delete{suffix}")
            self._pull_btn.setObjectName("WarnButton")
        else:
            self._safety_pill.setText("✓ Copy Only — iPhone files remain untouched")
            self._safety_pill.setObjectName("BadgeSafe")
            self._pull_btn.setText(f"Pull Selected{suffix}")
            self._pull_btn.setObjectName("PrimaryButton")

        for widget in (self._safety_pill, self._pull_btn):
            widget.style().unpolish(widget)
            widget.style().polish(widget)

    # ------------------------------------------------------------ Transfer Flow

    def _browse_destination(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Choose Destination Folder", self._dest_input.text())
        if chosen:
            self._dest_input.setText(chosen)

    def _open_destination_folder(self) -> None:
        dest = Path(self._dest_input.text().strip())
        dest.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(dest)))

    def _start_transfer(self) -> None:
        files = list(self._selected_files.values())
        if not files:
            return

        delete_only = self._transfer_mode == "delete"
        delete_after = self._transfer_mode == "move"
        dry_run = self._dry_run_checkbox.isChecked()
        total_bytes = sum(f.size for f in files)

        dest_text = self._dest_input.text().strip()
        if not delete_only and not dest_text:
            QMessageBox.warning(self, "Destination Required", "Please select a destination folder first.")
            return

        if delete_only and not dry_run:
            if not self._suppress_delete_only_prompt:
                dlg = DeleteOnlyConfirmDialog(files, self)
                if dlg.exec() != QDialog.DialogCode.Accepted:
                    return
                if dlg.dont_remind_for_session:
                    self._suppress_delete_only_prompt = True
        elif delete_after and not dry_run:
            has_dcim = any(f.section == FileSection.PHOTOS_VIDEOS for f in files)
            dcim_note = (
                "\n\nNote: If you use iCloud Photos, test with 1–2 files first."
                if has_dcim
                else ""
            )
            reply = QMessageBox.warning(
                self,
                "Confirm Pull & Delete",
                f"You are about to pull {len(files)} file(s) ({format_bytes(total_bytes)}) to:\n"
                f"{dest_text}\n\n"
                "Each file will be verified on disk before being PERMANENTLY DELETED from your iPhone.\n"
                f"Any file that fails verification or is skipped will NOT be deleted.{dcim_note}\n\n"
                "Proceed?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        self._stop_media_playback()

        options = TransferOptions(
            destination_dir=Path(dest_text) if dest_text else Path.home(),
            delete_after_transfer=delete_after,
            delete_only=delete_only,
            verify_size=True,
            organization=OrganizationMode(self._org_combo.currentData()),
            collision_policy=CollisionPolicy(self._collision_combo.currentData()),
            dry_run=dry_run,
        )

        self._set_transfer_busy(True)
        self._progress_bar.setRange(0, len(files))
        self._progress_bar.setValue(0)
        verb = "Deleting" if delete_only else "Starting transfer of"
        self._progress_label.setText(f"{verb} {len(files)} file(s)...")
        self._append_log(
            f"--- Starting {'DRY RUN ' if dry_run else ''}{'DELETE ONLY' if delete_only else 'transfer'}: "
            f"{len(files)} file(s), {format_bytes(total_bytes)}, mode={self._transfer_mode} ---"
        )

        self._transfer_worker = TransferWorker(self._active_backend, files, options, self)
        self._transfer_worker.file_started.connect(self._on_transfer_file_started)
        self._transfer_worker.file_done.connect(self._on_transfer_file_done)
        self._transfer_worker.log_message.connect(self._append_log)
        self._transfer_worker.completed.connect(self._on_transfer_completed)
        self._transfer_worker.start()

    def _cancel_transfer(self) -> None:
        if self._transfer_worker and self._transfer_worker.isRunning():
            self._transfer_worker.request_cancel()
            self._progress_label.setText("Cancelling after current chunk...")

    def _on_transfer_file_started(self, idx: int, total: int, rf: RemoteFile) -> None:
        action = "Deleting" if self._transfer_mode == "delete" else "Pulling"
        self._progress_label.setText(f"[{idx}/{total}] {action} {rf.name} ({format_bytes(rf.size)})...")

    def _on_transfer_file_done(self, idx: int, total: int, result: TransferItemResult) -> None:
        self._progress_bar.setValue(idx)
        if result.deleted_remote:
            self._selected_files.pop(file_key(result.remote_file), None)

    def _on_transfer_completed(self, summary: TransferSummary) -> None:
        self._set_transfer_busy(False)
        status_word = "Cancelled" if summary.cancelled else "Complete"
        if self._transfer_mode == "delete":
            msg = (
                f"Delete {status_word}: {summary.deleted_count} deleted from iPhone, "
                f"{summary.failed_count} failed."
            )
            title_prefix = "Delete"
        else:
            msg = (
                f"Transfer {status_word}: {summary.succeeded_count} pulled "
                f"({format_bytes(summary.total_bytes)}), "
                f"{summary.deleted_count} deleted from iPhone, "
                f"{summary.skipped_count} skipped, {summary.failed_count} failed."
            )
            title_prefix = "Transfer"
        self._progress_label.setText(msg)
        self._append_log(msg)

        if summary.deleted_count > 0:
            self._load_current_section()
        else:
            self._update_selection_summary()

        if summary.failed_count > 0:
            self._log_toggle_btn.setChecked(True)
            QMessageBox.warning(self, f"{title_prefix} {status_word} with Errors", msg)
        else:
            QMessageBox.information(self, f"{title_prefix} {status_word}", msg)

    def _set_transfer_busy(self, busy: bool) -> None:
        self._pull_btn.setEnabled(not busy and len(self._selected_files) > 0)
        self._cancel_btn.setVisible(busy)
        self._progress_bar.setVisible(True)
        self._progress_label.setVisible(True)
        for btn in (self._mode_copy_btn, self._mode_move_btn, self._mode_delete_btn):
            btn.setEnabled(not busy)
        self._dry_run_checkbox.setEnabled(not busy)
        self._demo_btn.setEnabled(not busy)
        self._refresh_devices_btn.setEnabled(not busy)

    def _append_log(self, text: str) -> None:
        self._log_view.appendPlainText(text)

    def _open_help_dialog(self) -> None:
        HelpDialog(self).exec()

    def _refresh_apple_usb_button(self) -> None:
        if is_usbmux_running():
            self._apple_usb_btn.setText("✓ Apple USB Ready")
        else:
            self._apple_usb_btn.setText("⚡ Enable Full USB Mode")

    def _open_apple_usb_setup_dialog(self) -> None:
        def _refresh() -> None:
            self._refresh_apple_usb_button()
            if not self._demo_mode:
                self._refresh_devices()

        AppleUsbSetupDialog(on_refresh_devices=_refresh, parent=self).exec()
        self._refresh_apple_usb_button()

    # ------------------------------------------------------------ Cleanup

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self._stop_media_playback()
        self._thumb_queue.clear()
        self._thumb_queued_keys.clear()
        if self._section_worker and self._section_worker.isRunning():
            self._section_worker.request_cancel()
        if self._transfer_worker and self._transfer_worker.isRunning():
            self._transfer_worker.request_cancel()
            self._transfer_worker.wait(3000)
        for worker in (
            self._scan_worker,
            self._connect_worker,
            self._section_worker,
            *list(self._retiring_section_workers),
            self._preview_media_worker,
            *list(self._active_thumb_workers),
        ):
            if worker and worker.isRunning():
                if hasattr(worker, "request_cancel"):
                    worker.request_cancel()
                worker.wait(2000)
        self._ios_backend.close()
        if self._demo_backend is not None:
            self._demo_backend.cleanup()
        shutil.rmtree(self._preview_media_dir, ignore_errors=True)
        super().closeEvent(event)
