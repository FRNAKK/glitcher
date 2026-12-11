"""The thumbnail grid of the image explorer: a model (items + their pixmaps), a delegate that
paints from the live theme palette, and a ``QListView`` in icon mode that reports which items
are visible (so only those thumbnails are fetched) and when the end is near (next page).

Thumbnails arrive as ``QImage`` (decoded off the GUI thread by the service); the conversion to
``QPixmap`` happens here, in a slot on the GUI thread (CLAUDE.md constraint 6).
"""

from __future__ import annotations

from PySide6.QtCore import QAbstractListModel, QModelIndex, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QAbstractItemView, QListView, QStyle, QStyledItemDelegate

from ui.explorer.detail import plain_tooltip
from ui.explorer.models import ImageItem
from ui.theme import get_theme_manager

ItemRole = Qt.UserRole + 1
CELL = QSize(150, 112)
PAD = 5
WRAP_SLACK = 12
NEAR_END_PX = 240


class ItemModel(QAbstractListModel):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._items: list[ImageItem] = []
        self._pixmaps: dict[str, QPixmap] = {}
        self.requested: set[str] = set()  # thumbs already asked for

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._items)

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._items):
            return None
        item = self._items[index.row()]
        if role == ItemRole:
            return item
        if role == Qt.ToolTipRole:
            size = f"  ·  {item.width}×{item.height}" if item.width else ""
            return plain_tooltip(f"{item.title}\n{item.author}{size}")
        return None

    def items(self) -> list[ImageItem]:
        return list(self._items)

    def item(self, row: int) -> ImageItem | None:
        return self._items[row] if 0 <= row < len(self._items) else None

    def pixmap(self, key: str) -> QPixmap | None:
        return self._pixmaps.get(key)

    def row_of(self, key: str) -> int:
        return next((i for i, it in enumerate(self._items) if it.key == key), -1)

    def clear(self) -> None:
        self.beginResetModel()
        self._items, self._pixmaps, self.requested = [], {}, set()
        self.endResetModel()

    def add_items(self, items: list[ImageItem]) -> None:
        known = {it.key for it in self._items}
        fresh = [it for it in items if it.key not in known]
        if not fresh:
            return
        self.beginInsertRows(QModelIndex(), len(self._items), len(self._items) + len(fresh) - 1)
        self._items = [*self._items, *fresh]
        self.endInsertRows()

    def set_thumb(self, key: str, image: QImage) -> bool:
        row = self.row_of(key)
        if row < 0 or image.isNull():
            return False
        self._pixmaps = {**self._pixmaps, key: QPixmap.fromImage(image)}  # GUI-thread slot
        self.dataChanged.emit(self.index(row), self.index(row))
        return True


class ThumbDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        view = self.parent()
        return view.gridSize() if view is not None else CELL

    def paint(self, painter: QPainter, option, index: QModelIndex) -> None:
        palette = get_theme_manager().palette  # read live: a theme switch needs no rebuild
        rect: QRect = option.rect.adjusted(PAD, PAD, -PAD, -PAD)
        selected = bool(option.state & QStyle.State_Selected)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setClipRect(option.rect)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(palette.surface_alt))
        painter.drawRoundedRect(rect, 6, 6)
        pixmap = index.model().pixmap(index.data(ItemRole).key)
        if pixmap is not None and not pixmap.isNull():
            scaled = pixmap.scaled(rect.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            source = QRect((scaled.width() - rect.width()) // 2, (scaled.height() - rect.height()) // 2,
                           rect.width(), rect.height())
            painter.setClipRect(rect.intersected(option.rect))
            painter.drawPixmap(rect.topLeft(), scaled, source)
            painter.setClipRect(option.rect)
        else:
            painter.setPen(QColor(palette.muted))
            painter.drawText(rect, Qt.AlignCenter, "…")
        painter.setBrush(Qt.NoBrush)
        pen = QPen(QColor(palette.accent if selected else palette.border), 2 if selected else 1)
        painter.setPen(pen)
        painter.drawRoundedRect(rect, 6, 6)
        if option.state & QStyle.State_HasFocus and not selected:
            painter.setPen(QPen(QColor(palette.accent_alt), 1, Qt.DotLine))
            painter.drawRoundedRect(rect.adjusted(2, 2, -2, -2), 5, 5)
        painter.restore()


class ImageGrid(QListView):
    visibleItemsChanged = Signal(list)  # ImageItems on screen (coalesced)
    nearEnd = Signal()
    openRequested = Signal(object)  # ImageItem: Enter / double-click
    itemSelected = Signal(object)  # ImageItem | None

    def __init__(self, model: ItemModel, parent=None) -> None:
        super().__init__(parent)
        self.setModel(model)
        self.setItemDelegate(ThumbDelegate(self))
        self.setViewMode(QListView.IconMode)
        self.setResizeMode(QListView.Adjust)
        self.setMovement(QListView.Static)
        self.setUniformItemSizes(True)
        self.setGridSize(CELL)
        self.setSpacing(0)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QListView.NoFrame)
        self.setMouseTracking(True)
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(60)
        self._settle.timeout.connect(self._emit_visible)
        self.verticalScrollBar().valueChanged.connect(lambda _v: self._schedule())
        model.rowsInserted.connect(lambda *_: self._schedule())
        model.modelReset.connect(lambda: self._schedule())
        self.doubleClicked.connect(lambda idx: self._emit_open(idx))
        self.selectionModel().currentChanged.connect(self._on_current)
        get_theme_manager().changed.connect(self.viewport().update)

    def current_item(self) -> ImageItem | None:
        index = self.currentIndex()
        return index.data(ItemRole) if index.isValid() else None

    def select_row(self, row: int) -> None:
        index = self.model().index(row)
        if index.isValid():
            self.setCurrentIndex(index)
            self.scrollTo(index)

    def _emit_open(self, index: QModelIndex) -> None:
        if index.isValid():
            self.openRequested.emit(index.data(ItemRole))

    def _on_current(self, current: QModelIndex, _previous) -> None:
        self.itemSelected.emit(current.data(ItemRole) if current.isValid() else None)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.currentIndex().isValid():
            self._emit_open(self.currentIndex())
            return
        super().keyPressEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        # stretch the cells so whole columns fill the width (no dead strip beside the grid)
        # always reserve the scrollbar: it appears after this runs and would wrap the last column
        width = self.width() - 2 * self.frameWidth() - self.verticalScrollBar().sizeHint().width() - WRAP_SLACK
        cell = QSize(max(1, width // max(1, width // CELL.width())), CELL.height())
        if cell != self.gridSize():
            self.setGridSize(cell)
        self._schedule()

    def _schedule(self) -> None:
        self._settle.start()

    def _emit_visible(self) -> None:
        model: ItemModel = self.model()
        viewport = self.viewport().rect()
        visible = [model.item(r) for r in range(model.rowCount())
                   if self.visualRect(model.index(r)).intersects(viewport)]
        self.visibleItemsChanged.emit([it for it in visible if it is not None])
        bar = self.verticalScrollBar()
        if model.rowCount() and bar.value() >= bar.maximum() - NEAR_END_PX:
            self.nearEnd.emit()
