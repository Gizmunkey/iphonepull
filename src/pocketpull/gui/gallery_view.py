"""Virtualized high-performance Photo Grid view with QPainter cards and lazy viewport thumbnails."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import (
    QAbstractListModel,
    QModelIndex,
    QPoint,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import QAbstractItemView, QListView, QStyle, QStyledItemDelegate, QStyleOptionViewItem

from pocketpull.core.models import MediaOrigin, RemoteFile, format_bytes

LARGE_MEDIA_BYTES = 25 * 1024 * 1024  # 25 MiB threshold for "Large Media"

CARD_W = 192
CARD_H = 194
THUMB_H = 130


def make_file_key(rf: RemoteFile) -> tuple[str, str]:
    """Stable unique key for a RemoteFile."""
    return (rf.app_bundle_id or "", rf.remote_path)


class PhotoGridModel(QAbstractListModel):
    """Lightweight model backing the virtualized Photo Grid."""

    ROLE_FILE = Qt.ItemDataRole.UserRole + 1
    ROLE_SELECTED = Qt.ItemDataRole.UserRole + 2
    ROLE_PIXMAP = Qt.ItemDataRole.UserRole + 3

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._files: list[RemoteFile] = []
        self._key_to_row: dict[tuple[str, str], int] = {}
        self._selected_keys: set[tuple[str, str]] = set()
        self._pixmaps: dict[tuple[str, str], QPixmap] = {}

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # type: ignore[override]
        if parent.isValid():
            return 0
        return len(self._files)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):  # type: ignore[override]
        if not index.isValid():
            return None
        row = index.row()
        if row < 0 or row >= len(self._files):
            return None
        rf = self._files[row]
        key = make_file_key(rf)
        if role == Qt.ItemDataRole.DisplayRole:
            return rf.name
        if role == self.ROLE_FILE:
            return rf
        if role == self.ROLE_SELECTED:
            return key in self._selected_keys
        if role == self.ROLE_PIXMAP:
            return self._pixmaps.get(key)
        return None

    def set_files(self, files: list[RemoteFile]) -> None:
        self.beginResetModel()
        self._files = list(files)
        self._key_to_row = {make_file_key(rf): i for i, rf in enumerate(self._files)}
        self.endResetModel()

    def append_files(self, batch: list[RemoteFile]) -> None:
        if not batch:
            return
        start = len(self._files)
        end = start + len(batch) - 1
        self.beginInsertRows(QModelIndex(), start, end)
        for offset, rf in enumerate(batch):
            self._files.append(rf)
            self._key_to_row[make_file_key(rf)] = start + offset
        self.endInsertRows()

    def set_selected_keys(self, keys: set[tuple[str, str]]) -> None:
        self._selected_keys = set(keys)
        if self._files:
            top = self.index(0, 0)
            bot = self.index(len(self._files) - 1, 0)
            self.dataChanged.emit(top, bot, [self.ROLE_SELECTED])

    def update_key_selection(self, key: tuple[str, str], selected: bool) -> None:
        if selected:
            self._selected_keys.add(key)
        else:
            self._selected_keys.discard(key)
        row = self._key_to_row.get(key)
        if row is not None:
            idx = self.index(row, 0)
            self.dataChanged.emit(idx, idx, [self.ROLE_SELECTED])

    def set_pixmap(self, key: tuple[str, str], pixmap: QPixmap) -> None:
        if len(self._pixmaps) > 500:
            # Keep memory bounded on huge libraries
            self._pixmaps.clear()
        self._pixmaps[key] = pixmap
        row = self._key_to_row.get(key)
        if row is not None:
            idx = self.index(row, 0)
            self.dataChanged.emit(idx, idx, [self.ROLE_PIXMAP])

    def has_pixmap(self, key: tuple[str, str]) -> bool:
        return key in self._pixmaps

    def clear_pixmaps(self) -> None:
        self._pixmaps.clear()
        if self._files:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self._files) - 1, 0), [self.ROLE_PIXMAP])

    def file_at(self, row: int) -> Optional[RemoteFile]:
        if 0 <= row < len(self._files):
            return self._files[row]
        return None

    def row_for_key(self, key: tuple[str, str]) -> int:
        return self._key_to_row.get(key, -1)


class PhotoGridDelegate(QStyledItemDelegate):
    """Linear/Raycast-styled QPainter card delegate for PhotoGridView."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._light_mode = False

    def set_light_mode(self, light: bool) -> None:
        self._light_mode = light

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:  # type: ignore[override]
        return QSize(CARD_W, CARD_H)

    @staticmethod
    def checkbox_rect(card_rect: QRect) -> QRect:
        return QRect(card_rect.left() + 10, card_rect.top() + 10, 22, 22)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:  # type: ignore[override]
        rf = index.data(PhotoGridModel.ROLE_FILE)
        if not isinstance(rf, RemoteFile):
            return

        is_checked = bool(index.data(PhotoGridModel.ROLE_SELECTED))
        pix = index.data(PhotoGridModel.ROLE_PIXMAP)
        is_focused = bool(option.state & QStyle.StateFlag.State_Selected)
        is_hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        card_rect = option.rect.adjusted(2, 2, -2, -2)

        # Palette
        if self._light_mode:
            bg_card = QColor("#ffffff")
            bg_thumb = QColor("#18181b")
            border_default = QColor("#e4e4e7")
            border_hover = QColor("#a1a1aa")
            accent = QColor("#4f46e5")
            text_primary = QColor("#18181b")
            text_muted = QColor("#71717a")
            warn_color = QColor("#b45309")
        else:
            bg_card = QColor("#141418")
            bg_thumb = QColor("#0a0a0d")
            border_default = QColor("#24242e")
            border_hover = QColor("#3e3e4e")
            accent = QColor("#6366f1")
            text_primary = QColor("#fafafa")
            text_muted = QColor("#8a8a98")
            warn_color = QColor("#fbbf24")

        # Card background & border
        card_path = QPainterPath()
        card_path.addRoundedRect(QRectF(card_rect), 8, 8)
        painter.fillPath(card_path, bg_card)

        border_color = accent if (is_checked or is_focused) else (border_hover if is_hovered else border_default)
        border_w = 2.0 if (is_checked or is_focused) else 1.0
        painter.setPen(QPen(border_color, border_w))
        painter.drawPath(card_path)

        # Thumbnail viewport (top clipped rounded rect)
        thumb_rect = QRect(card_rect.left() + 1, card_rect.top() + 1, card_rect.width() - 2, THUMB_H)
        thumb_path = QPainterPath()
        thumb_path.addRoundedRect(QRectF(thumb_rect), 7, 7)
        painter.save()
        painter.setClipPath(thumb_path)
        painter.fillRect(thumb_rect, bg_thumb)

        if isinstance(pix, QPixmap) and not pix.isNull():
            scaled = pix.scaled(
                thumb_rect.size(),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            sx = max(0, (scaled.width() - thumb_rect.width()) // 2)
            sy = max(0, (scaled.height() - thumb_rect.height()) // 2)
            painter.drawPixmap(thumb_rect, scaled, QRect(sx, sy, thumb_rect.width(), thumb_rect.height()))
        else:
            # Clean placeholder
            painter.setPen(QColor("#52525e"))
            ph_font = QFont(painter.font())
            ph_font.setPointSize(9)
            ph_font.setBold(True)
            painter.setFont(ph_font)
            icon_text = {
                "Photo": "PHOTO",
                "Video": "VIDEO",
                "Audio": "AUDIO",
                "Document": "DOC",
            }.get(rf.media_kind, rf.extension.upper().lstrip(".") or "FILE")
            painter.drawText(thumb_rect, Qt.AlignmentFlag.AlignCenter, icon_text)

        # Play badge overlay on videos
        if rf.media_kind == "Video":
            cx = thumb_rect.center().x()
            cy = thumb_rect.center().y()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(9, 9, 11, 165))
            painter.drawEllipse(QPoint(cx, cy), 19, 19)
            painter.setBrush(QColor(255, 255, 255, 235))
            tri = QPolygonF(
                [
                    QPoint(cx - 5, cy - 8),
                    QPoint(cx + 9, cy),
                    QPoint(cx - 5, cy + 8),
                ]
            )
            painter.drawPolygon(tri)

        painter.restore()  # unclip thumbnail

        # Top-left circular checkbox
        chk_rect = self.checkbox_rect(card_rect)
        painter.setPen(QPen(accent if is_checked else QColor(255, 255, 255, 130), 1.5))
        painter.setBrush(accent if is_checked else QColor(9, 9, 11, 140))
        painter.drawEllipse(chk_rect)
        if is_checked:
            painter.setPen(QPen(QColor("#ffffff"), 2.0))
            painter.drawLine(chk_rect.left() + 5, chk_rect.center().y(), chk_rect.center().x() - 1, chk_rect.bottom() - 5)
            painter.drawLine(chk_rect.center().x() - 1, chk_rect.bottom() - 5, chk_rect.right() - 4, chk_rect.top() + 6)

        # Top-right stacked pills (Origin + Large Media size)
        pill_y = card_rect.top() + 8
        badge_font = QFont(painter.font())
        badge_font.setPointSize(7)
        badge_font.setBold(True)
        painter.setFont(badge_font)
        fm_badge = QFontMetrics(badge_font)

        def _draw_pill(label: str, bg: QColor, fg: QColor) -> None:
            nonlocal pill_y
            tw = fm_badge.horizontalAdvance(label) + 12
            pr = QRect(card_rect.right() - tw - 8, pill_y, tw, 17)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bg)
            painter.drawRoundedRect(pr, 4, 4)
            painter.setPen(fg)
            painter.drawText(pr, Qt.AlignmentFlag.AlignCenter, label)
            pill_y += 21

        origin = rf.media_origin
        if origin == MediaOrigin.SCREENSHOT:
            _draw_pill("Screenshot", QColor(9, 9, 11, 185), QColor("#fafafa"))
        elif origin == MediaOrigin.DOWNLOADED:
            _draw_pill("Saved", QColor(9, 9, 11, 185), QColor("#a5b4fc"))
        elif origin == MediaOrigin.SCREEN_RECORDING:
            _draw_pill("Recording", QColor(9, 9, 11, 185), QColor("#38bdf8"))

        is_large = rf.size >= LARGE_MEDIA_BYTES
        if is_large:
            _draw_pill(format_bytes(rf.size), QColor(24, 16, 4, 215), QColor("#fbbf24"))

        # Footer metadata
        footer_rect = QRect(
            card_rect.left() + 8,
            thumb_rect.bottom() + 6,
            card_rect.width() - 16,
            card_rect.bottom() - thumb_rect.bottom() - 10,
        )

        name_font = QFont(painter.font())
        name_font.setPointSize(9)
        name_font.setBold(True)
        painter.setFont(name_font)
        painter.setPen(text_primary)
        fm_name = QFontMetrics(name_font)
        elided_name = fm_name.elidedText(rf.name, Qt.TextElideMode.ElideMiddle, footer_rect.width())
        painter.drawText(
            QRect(footer_rect.left(), footer_rect.top(), footer_rect.width(), 20),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            elided_name,
        )

        sub_font = QFont(painter.font())
        sub_font.setPointSize(8)
        sub_font.setBold(False)
        painter.setFont(sub_font)
        date_str = rf.modified_at.strftime("%Y-%m-%d") if rf.modified_at else "—"
        size_str = format_bytes(rf.size)
        sub_rect = QRect(footer_rect.left(), footer_rect.top() + 24, footer_rect.width(), 18)
        painter.setPen(text_muted)
        painter.drawText(sub_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, date_str)
        painter.setPen(warn_color if is_large else text_muted)
        painter.drawText(sub_rect, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, size_str)

        painter.restore()


class PhotoGridView(QListView):
    """Virtualized thumbnail grid with lazy viewport thumbnail scheduling."""

    file_focused = Signal(object)  # RemoteFile
    toggle_selection_requested = Signal(object)  # RemoteFile
    visible_thumbnails_needed = Signal(list)  # list[RemoteFile]

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("PhotoGrid")
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setUniformItemSizes(True)
        self.setSpacing(8)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setMouseTracking(True)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)

        self._grid_model = PhotoGridModel(self)
        self._delegate = PhotoGridDelegate(self)
        self.setModel(self._grid_model)
        self.setItemDelegate(self._delegate)

        self._viewport_timer = QTimer(self)
        self._viewport_timer.setSingleShot(True)
        self._viewport_timer.setInterval(90)
        self._viewport_timer.timeout.connect(self._emit_visible_thumbnails_needed)

        self.verticalScrollBar().valueChanged.connect(self._schedule_visible_scan)
        self.selectionModel().currentChanged.connect(self._on_current_changed)

    @property
    def grid_model(self) -> PhotoGridModel:
        return self._grid_model

    def set_light_mode(self, light: bool) -> None:
        self._delegate.set_light_mode(light)
        self.viewport().update()

    def schedule_visible_thumbnails(self) -> None:
        self._schedule_visible_scan()

    def _schedule_visible_scan(self) -> None:
        if self.isVisible():
            self._viewport_timer.start()

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._schedule_visible_scan()

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        self._schedule_visible_scan()

    def _emit_visible_thumbnails_needed(self) -> None:
        if not self.isVisible() or self._grid_model.rowCount() == 0:
            return
        vp = self.viewport().rect()
        needed: list[RemoteFile] = []
        seen: set[int] = set()

        # Sample grid coordinates across the visible viewport to find visible items in O(visible) time
        step_x = max(60, CARD_W // 2)
        step_y = max(60, CARD_H // 2)
        for y in range(vp.top() + 20, vp.bottom() + 1, step_y):
            for x in range(vp.left() + 20, vp.right() + 1, step_x):
                idx = self.indexAt(QPoint(x, y))
                if not idx.isValid():
                    continue
                row = idx.row()
                if row in seen:
                    continue
                seen.add(row)
                rf = self._grid_model.file_at(row)
                if rf is None:
                    continue
                if rf.media_kind == "Photo" or (rf.media_kind == "Video" and rf.object_id is not None):
                    if not self._grid_model.has_pixmap(make_file_key(rf)):
                        needed.append(rf)

        if needed:
            self.visible_thumbnails_needed.emit(needed)

    def _on_current_changed(self, current: QModelIndex, _prev: QModelIndex) -> None:
        if current.isValid():
            rf = self._grid_model.file_at(current.row())
            if rf is not None:
                self.file_focused.emit(rf)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        pos = event.position().toPoint()
        idx = self.indexAt(pos)
        if idx.isValid() and event.button() == Qt.MouseButton.LeftButton:
            card_rect = self.visualRect(idx).adjusted(2, 2, -2, -2)
            chk_rect = PhotoGridDelegate.checkbox_rect(card_rect).adjusted(-4, -4, 4, 4)
            rf = self._grid_model.file_at(idx.row())
            if rf is not None and chk_rect.contains(pos):
                self.toggle_selection_requested.emit(rf)
                self.setCurrentIndex(idx)
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        pos = event.position().toPoint()
        idx = self.indexAt(pos)
        if idx.isValid():
            rf = self._grid_model.file_at(idx.row())
            if rf is not None:
                self.toggle_selection_requested.emit(rf)
                return
        super().mouseDoubleClickEvent(event)
