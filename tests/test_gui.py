"""Headless PySide6 GUI smoke tests for PocketPull."""

from __future__ import annotations

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from datetime import datetime
from pocketpull.core.models import DateFilterPreset, FileSection, RemoteFile
from pocketpull.gui.main_window import AppleUsbSetupDialog, MainWindow
from pocketpull.gui.theme import DARK_STYLESHEET


def _pump_events(app: QApplication, predicate, timeout_s: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.02)
    return predicate()


def test_gui_demo_mode_loads_sections_and_toggles_delete() -> None:
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(DARK_STYLESHEET)

    win = MainWindow(start_demo=True)
    win.show()
    try:
        # Wait for demo device connection & initial Photos & Videos scan
        assert _pump_events(app, lambda: win._table.rowCount() > 0), "Demo Photos & Videos did not load"
        assert win._workspace_stack.currentIndex() == 1

        # Wait for the initial photo thumbnail preview to render in the side panel
        assert _pump_events(
            app,
            lambda: not win._preview_image_label.pixmap().isNull(),
        ), "Expected thumbnail pixmap to render for first Demo photo"

        # Select visible files and verify Pull button activates
        win._select_all_visible()
        assert len(win._selected_files) == win._table.rowCount()
        assert win._pull_btn.isEnabled()
        assert "Pull Selected Files" in win._pull_btn.text()

        # Toggle delete option and verify button & badge switch to warning state
        win._delete_checkbox.setChecked(True)
        assert "Pull & Delete Selected" in win._pull_btn.text()
        assert win._pull_btn.objectName() == "DangerButton"

        # Toggle Delete Only and verify mutual exclusion & destination disabled
        win._delete_only_checkbox.setChecked(True)
        assert not win._delete_checkbox.isChecked()
        assert not win._dest_row_widget.isEnabled()
        assert "Delete Selected from iPhone" in win._pull_btn.text()

        # Filter by Screenshots and verify only screenshots remain visible
        idx_ss = win._origin_filter.findData("screenshot")
        assert idx_ss >= 0
        win._origin_filter.setCurrentIndex(idx_ss)
        assert win._table.rowCount() >= 2
        assert all(f.name.upper().endswith(".PNG") for f in win._visible_files)

        # Reset Origin filter, select a Video row, and verify Play Video control appears
        win._origin_filter.setCurrentIndex(0)
        video_row = next(i for i, f in enumerate(win._visible_files) if f.media_kind == "Video")
        win._table.selectRow(video_row)
        win._update_preview_for_row(video_row)
        assert win._media_controls_frame.isVisible()
        assert "Play Video" in win._play_media_btn.text()

        # Switch to App Documents and ensure app filter becomes visible & files load
        win._select_section(FileSection.APP_DOCUMENTS)
        assert win._app_filter.isVisible()
        assert _pump_events(
            app,
            lambda: win._current_section == FileSection.APP_DOCUMENTS
            and (win._section_worker is None or not win._section_worker.isRunning())
            and win._table.rowCount() > 0,
        )

        # Verify Apple USB Setup dialog instantiates cleanly on current OS
        dlg = AppleUsbSetupDialog(parent=win)
        dlg.show()
        app.processEvents()
        assert dlg._status_badge.text()
        dlg.close()

        # Switch to Voice Memos and verify files load
        win._select_section(FileSection.VOICE_MEMOS)
        assert _pump_events(
            app,
            lambda: win._current_section == FileSection.VOICE_MEMOS
            and (win._section_worker is None or not win._section_worker.isRunning())
            and win._table.rowCount() > 0,
        )
    finally:
        win.close()
        app.processEvents()


def test_gui_large_custom_year_streaming_does_not_hang() -> None:
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(DARK_STYLESHEET)

    win = MainWindow(start_demo=True)
    win.show()
    try:
        assert _pump_events(app, lambda: win._table.rowCount() > 0)

        # Switch to Custom Year and select 2024 from the non-editable 10-year dropdown
        idx_custom = win._date_filter_combo.findData(DateFilterPreset.CUSTOM_YEAR)
        assert idx_custom >= 0
        win._date_filter_combo.setCurrentIndex(idx_custom)
        assert not win._custom_year_combo.isEditable()
        assert win._custom_year_combo.count() >= 10
        idx_2024 = win._custom_year_combo.findData(2024)
        assert idx_2024 >= 0
        win._custom_year_combo.setCurrentIndex(idx_2024)
        app.processEvents()

        win._section_files = []
        win._visible_files = []
        win._populate_table([])
        win._table.setSortingEnabled(False)
        gen = win._scan_generation
        dt_2024 = datetime(2024, 6, 15, 12, 0, 0)

        t0 = time.monotonic()
        all_items: list[RemoteFile] = []
        for b_idx in range(10):
            batch = [
                RemoteFile(
                    remote_path=f"/Internal Storage/202406_a/IMG_{b_idx:02d}{i:03d}.JPG",
                    name=f"IMG_{b_idx:02d}{i:03d}.JPG",
                    size=1_500_000,
                    modified_at=dt_2024,
                    section=FileSection.PHOTOS_VIDEOS,
                    relative_path=f"202406_a/IMG_{b_idx:02d}{i:03d}.JPG",
                    source_label="202406_a",
                )
                for i in range(500)
            ]
            all_items.extend(batch)
            win._on_section_batch(gen, FileSection.PHOTOS_VIDEOS, batch)
        win._on_section_loaded(gen, FileSection.PHOTOS_VIDEOS, all_items)
        app.processEvents()
        elapsed = time.monotonic() - t0

        assert win._table.rowCount() == 5000
        assert elapsed < 5.0, f"5,000-row Custom Year streaming took too long: {elapsed:.2f}s"
    finally:
        win.close()
        app.processEvents()
