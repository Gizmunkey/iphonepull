"""Headless PySide6 GUI smoke tests for iPhone Pull Linear/Raycast Pro UI."""

from __future__ import annotations

from datetime import datetime
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from pocketpull.core.models import DateFilterPreset, FileSection, RemoteFile
from pocketpull.gui.gallery_view import LARGE_MEDIA_BYTES
from pocketpull.gui.main_window import AppleUsbSetupDialog, MainWindow
from pocketpull.gui.theme import LINEAR_DARK_STYLESHEET


def _pump_events(app: QApplication, predicate, timeout_s: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.02)
    return predicate()


def test_gui_demo_mode_grid_chips_modes_and_theme() -> None:
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(LINEAR_DARK_STYLESHEET)

    win = MainWindow(start_demo=True)
    win.show()
    try:
        # Wait for demo device connection & initial Photos & Videos scan (defaults to Grid view)
        assert _pump_events(app, lambda: len(win._visible_files) > 0), "Demo Photos & Videos did not load"
        assert win._workspace_stack.currentIndex() == 1
        assert win._view_mode == "grid"
        assert win._grid_view.grid_model.rowCount() == len(win._visible_files)

        # Wait for the initial photo thumbnail preview to render in the Inspector
        assert _pump_events(
            app,
            lambda: not win._preview_image_label.pixmap().isNull(),
        ), "Expected thumbnail pixmap to render for first Demo photo"

        # Toggle Grid -> List -> Grid
        win._set_view_mode("list")
        assert win._view_stack.currentIndex() == 1
        win._set_view_mode("grid")
        assert win._view_stack.currentIndex() == 0

        # Select visible files and verify Copy Only / Pull & Delete / Delete Only segmented dock
        win._select_all_visible()
        assert len(win._selected_files) == len(win._visible_files)
        assert win._pull_btn.isEnabled()
        assert "Pull Selected" in win._pull_btn.text()

        win._set_transfer_mode("move")
        assert "Pull & Delete" in win._pull_btn.text()
        assert win._pull_btn.objectName() == "WarnButton"

        win._set_transfer_mode("delete")
        assert not win._dest_row_widget.isEnabled()
        assert "Delete from iPhone" in win._pull_btn.text()
        assert win._pull_btn.objectName() == "DangerButton"

        # Filter by Screenshots chip
        win._select_chip("screenshot")
        assert len(win._visible_files) >= 2
        assert all(f.name.upper().endswith(".PNG") for f in win._visible_files)

        # Filter by Videos chip and confirm Play Video button AND video thumbnail render in Inspector
        win._select_chip("video")
        assert len(win._visible_files) >= 1
        assert win._media_controls_frame.isVisible()
        assert "Play Video" in win._play_media_btn.text()
        assert _pump_events(
            app,
            lambda: not win._preview_image_label.pixmap().isNull(),
        ), "Expected video thumbnail pixmap to render in Inspector"

        # Reset chip to All and toggle Light/Dark theme cleanly
        win._select_chip("all")
        win._toggle_theme()
        assert win._light_mode is True
        win._toggle_theme()
        assert win._light_mode is False

        # Switch to App Documents (defaults to List view, shows App dropdown)
        win._select_section(FileSection.APP_DOCUMENTS)
        assert win._view_mode == "list"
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


def test_gui_large_custom_year_streaming_and_large_media_chip() -> None:
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(LINEAR_DARK_STYLESHEET)

    win = MainWindow(start_demo=True)
    win.show()
    try:
        assert _pump_events(app, lambda: len(win._visible_files) > 0)

        # Switch to Custom Year and select 2024 from the non-editable 10-year dropdown
        idx_custom = win._date_filter_combo.findData(DateFilterPreset.CUSTOM_YEAR.value)
        assert idx_custom >= 0
        win._date_filter_combo.setCurrentIndex(idx_custom)
        assert not win._custom_year_combo.isEditable()
        assert win._custom_year_combo.count() >= 10
        idx_2024 = win._custom_year_combo.findData(2024)
        assert idx_2024 >= 0
        win._custom_year_combo.setCurrentIndex(idx_2024)
        app.processEvents()

        active_spec = win._active_date_filter()
        assert active_spec.preset == DateFilterPreset.CUSTOM_YEAR
        assert active_spec.custom_year == 2024

        win._section_files = []
        win._visible_files = []
        win._populate_views([])
        win._table.setSortingEnabled(False)
        gen = win._scan_generation
        dt_2024_early = datetime(2024, 2, 10, 10, 0, 0)
        dt_2024_late = datetime(2024, 11, 20, 15, 30, 0)
        dt_2021_old = datetime(2021, 5, 1, 8, 0, 0)

        t0 = time.monotonic()
        all_items: list[RemoteFile] = []
        old_item = RemoteFile(
            remote_path="/Internal Storage/202105_a/OLD_0001.JPG",
            name="OLD_0001.JPG",
            size=500_000,
            modified_at=dt_2021_old,
            section=FileSection.PHOTOS_VIDEOS,
            relative_path="202105_a/OLD_0001.JPG",
            source_label="202105_a",
        )
        all_items.append(old_item)
        win._on_section_batch(gen, FileSection.PHOTOS_VIDEOS, [old_item])

        for b_idx in range(10):
            batch_dt = dt_2024_late if b_idx == 9 else dt_2024_early
            batch = [
                RemoteFile(
                    remote_path=f"/Internal Storage/202406_a/IMG_{b_idx:02d}{i:03d}.MOV",
                    name=f"IMG_{b_idx:02d}{i:03d}.MOV",
                    size=(LARGE_MEDIA_BYTES + (i + 1) * 10_000_000) if (b_idx == 9 and i < 5) else 1_500_000,
                    modified_at=batch_dt,
                    section=FileSection.PHOTOS_VIDEOS,
                    relative_path=f"202406_a/IMG_{b_idx:02d}{i:03d}.MOV",
                    source_label="202406_a",
                )
                for i in range(500)
            ]
            all_items.extend(batch)
            win._on_section_batch(gen, FileSection.PHOTOS_VIDEOS, batch)
        win._on_section_loaded(gen, FileSection.PHOTOS_VIDEOS, all_items)
        app.processEvents()
        elapsed = time.monotonic() - t0

        # Out-of-range 2021 file must be excluded (exact 5,000 rows from 2024)
        assert win._table.rowCount() == 5000
        assert win._grid_view.grid_model.rowCount() == 5000
        # Default sort must place newest 2024-11-20 item at Row 0
        assert win._table.item(0, 6).text().startswith("2024-11-20")
        assert elapsed < 6.0, f"5,000-row Custom Year streaming took too long: {elapsed:.2f}s"

        # Verify Large Media >= 25 MB chip filters to the 5 large videos AND auto-sorts largest -> smallest
        win._select_chip("large")
        assert len(win._visible_files) == 5
        assert win._sort_combo.currentData() == "largest"
        sizes = [f.size for f in win._visible_files]
        assert sizes == sorted(sizes, reverse=True)
        assert all(s >= LARGE_MEDIA_BYTES for s in sizes)

        # Switching back to All restores prior sort (newest)
        win._select_chip("all")
        assert win._sort_combo.currentData() == "newest"
        idx_30 = win._date_filter_combo.findData(DateFilterPreset.LAST_30_DAYS.value)
        win._date_filter_combo.setCurrentIndex(idx_30)
        app.processEvents()
        assert win._active_date_filter().preset == DateFilterPreset.LAST_30_DAYS
        assert win._table.rowCount() == 0
    finally:
        win.close()
        app.processEvents()
