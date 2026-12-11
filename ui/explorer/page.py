"""The explorer page of the central stack: Sources and Categories on the left, search bar and
thumbnail grid in the middle, the selected item's details on the right.

Talks to an ``ExplorerService`` (injected, so the harness can pass a fake with fixture data and no
network). Never shows an error dialog: problems appear as a status line and as dots on the sources.
"""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QCheckBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)

from ui import settings
from ui.explorer import keys
from ui.explorer.detail import DetailPanel, plain_label
from ui.explorer.grid import ImageGrid, ItemModel
from ui.explorer.models import CATEGORIES, ImageItem
from ui.explorer.providers import PROVIDERS
from ui.explorer.service import result_key
from ui.theme import get_theme_manager

SOURCES_WIDTH = 250
STATE_COLORS = {"ok": "accent", "key": "warn", "limit": "warn", "offline": "danger", "off": "muted"}


def needs_credentials(source: str) -> bool:
    module = PROVIDERS[source]
    return bool(module.NEEDS_KEY or getattr(module, "LAUNCH_NEEDS_KEY", False))  # Openverse: usable but too slow anonymous


def has_credentials(source: str, loaded: dict[str, str]) -> bool:
    if source == "openverse":
        return bool(loaded["openverse_client_id"] and loaded["openverse_client_secret"])
    return bool(loaded[source]) if PROVIDERS[source].NEEDS_KEY else True


def source_status(enabled: bool, needs_key: bool, has_key: bool, offline: bool, wait_seconds: float,
                  now: float | None = None) -> tuple[str, str]:
    """(state, text) of a source's dot: off / key / limit / offline / ok; ``text`` is the short word shown next to the dot."""
    if not enabled:
        return "off", "Off"
    if needs_key and not has_key:
        return "key", "Key needed"
    if wait_seconds > 1:
        when = time.strftime("%H:%M", time.localtime((now if now is not None else time.time()) + wait_seconds))
        return "limit", f"Limit \u00b7 {when}"
    if offline:
        return "offline", "Offline"
    return "ok", "Ready"


STATE_TIPS = {
    "ok": "Ready", "off": "Switched off: tick the box to use this source",
    "key": "Needs a free key: press Open Keys File below", "offline": "No connection to this source right now",
}


class _Dot(QWidget):
    """Status dot, painted from the live palette (re-painted on a theme switch)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = "ok"
        self.setFixedSize(14, 14)
        get_theme_manager().changed.connect(self.update)

    def set_state(self, state: str) -> None:
        self.state = state
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        palette = get_theme_manager().palette
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(getattr(palette, STATE_COLORS[self.state])))
        painter.drawEllipse(3, 3, 8, 8)


class _SourceRow(QWidget):
    toggled = Signal(str, bool)
    keyRequested = Signal()

    def __init__(self, source: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.source = source
        self.check = QCheckBox(PROVIDERS[source].LABEL)
        self.check.toggled.connect(lambda on: self.toggled.emit(source, on))
        self.dot = _Dot()
        self.note = QPushButton()
        self.note.setProperty("class", "state-note")
        self.note.setCursor(Qt.PointingHandCursor)
        self.note.clicked.connect(self.keyRequested.emit)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addWidget(self.check, 1)
        top.addWidget(self.dot)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 2)
        layout.setSpacing(0)
        layout.addLayout(top)
        # the state in words (a dot alone says nothing to colour-blind users) on its own line, so
        # the row never demands more width than the column has
        layout.addWidget(self.note)

    def apply(self, enabled: bool, state: str, text: str) -> None:
        self.check.blockSignals(True)
        self.check.setChecked(enabled)
        self.check.blockSignals(False)
        self.dot.set_state(state)
        tip = STATE_TIPS.get(state) or (f"Rate limit reached: answers resume around {text.rsplit(' ', 1)[-1]}"
                                        if state == "limit" else text)
        self.dot.setToolTip(tip)
        self.note.setToolTip(tip)
        self.note.setText(text)
        actionable = state == "key"  # only the key hint is clickable: it looks like a link
        self.note.setEnabled(actionable)
        self.note.setProperty("class", "state-link" if actionable else "state-note")
        self.note.style().unpolish(self.note)
        self.note.style().polish(self.note)


class ExplorerPage(QWidget):
    backRequested = Signal()
    openRequested = Signal(object, bool)  # ImageItem, as_layer
    openKeysRequested = Signal()

    def __init__(self, service, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._service = service
        self._category: str | None = None
        self._query: str | None = None
        self._page = 1
        self._pending: dict[str, str] = {}  # result key -> source
        self._exhausted: set[str] = set()
        self._select_key: str | None = None
        self._started = False
        self._busy = False
        self._download_key: str | None = None
        self._model = ItemModel(self)

        self.grid = ImageGrid(self._model)
        self.detail = DetailPanel()
        self._rows: dict[str, _SourceRow] = {}
        self._build()

        self.grid.visibleItemsChanged.connect(self._on_visible)
        self.grid.nearEnd.connect(self._next_page)
        self.grid.itemSelected.connect(self._on_selected)
        self.grid.openRequested.connect(self._open_from_grid)
        self.detail.openRequested.connect(self.openRequested.emit)
        service.itemsReady.connect(self._on_items)
        service.thumbReady.connect(self._on_thumb)
        service.failed.connect(self._on_failed)
        service.downloadFailed.connect(self._on_download_failed)
        service.offlineChanged.connect(lambda _offline: self.refresh_sources())
        settings.manager().changed.connect(self._on_setting)

    # ----------------------------------------------------------------- build

    def _build(self) -> None:
        back = QPushButton("‹ Back")
        back.setToolTip("Return to where you were (Esc)")
        back.clicked.connect(self.backRequested.emit)
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search images…")
        self._search.setClearButtonEnabled(True)
        self._search.returnPressed.connect(self._on_search)
        refresh = QPushButton("Refresh")
        refresh.setProperty("class", "primary")
        hours = settings.get("explorer/refresh_hours")
        refresh.setToolTip(f"Reload the results. Answers fetched in the last {hours} h come from the local "
                           "cache (Settings > Image Sources); a source you just enabled is fetched fresh.")
        refresh.clicked.connect(self.refresh)
        self._updated = plain_label("", "muted-sm")
        bar = QHBoxLayout()
        bar.setSpacing(8)
        bar.addWidget(back)
        bar.addWidget(self._search, 1)
        bar.addWidget(refresh)
        bar.addWidget(self._updated)

        self._status = plain_label("", "muted-sm")
        self._status.setWordWrap(True)

        middle = QVBoxLayout()
        middle.setSpacing(6)
        middle.addLayout(bar)
        middle.addWidget(self._status)
        middle.addWidget(self.grid, 1)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(10, 8, 10, 8)
        outer.setSpacing(12)
        outer.addLayout(self._build_sources())
        outer.addLayout(middle, 1)
        outer.addWidget(self.detail)

    def _heading(self, text: str) -> QLabel:
        return plain_label(text, "muted-sm")

    def _build_sources(self) -> QVBoxLayout:
        column = QWidget()
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.setSpacing(4)
        layout.addWidget(self._heading("SOURCES"))
        for source in PROVIDERS:
            row = _SourceRow(source)
            row.toggled.connect(self._on_source_toggled)
            row.keyRequested.connect(self.openKeysRequested.emit)
            self._rows[source] = row
            layout.addWidget(row)

        layout.addSpacing(8)
        layout.addWidget(self._heading("CATEGORIES"))
        self._categories = QListWidget()
        self._categories.setAccessibleName("Categories")
        self._categories.setFrameShape(QFrame.NoFrame)
        self._categories.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._categories.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        for cat_id, label in (("", "All"), *CATEGORIES):
            entry = QListWidgetItem(label)
            entry.setData(Qt.UserRole, cat_id)
            self._categories.addItem(entry)
        self._categories.setCurrentRow(0)
        self._categories.setFixedHeight(self._categories.sizeHintForRow(0) * self._categories.count() + 6)
        self._categories.currentItemChanged.connect(self._on_category)
        layout.addWidget(self._categories)

        layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidget(column)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFixedWidth(SOURCES_WIDTH)

        # keys block outside the scroll area: the button is always reachable
        help_text = plain_label("Sources marked \u201cKey needed\u201d work with a free key. Add yours in the "
                                "keys file, then press Refresh.", "muted-sm")
        help_text.setWordWrap(True)
        self._open_keys = QPushButton("Open Keys File")
        self._open_keys.clicked.connect(self.openKeysRequested.emit)
        self._keys_block = QWidget()
        footer = QVBoxLayout(self._keys_block)
        footer.setContentsMargins(0, 0, 6, 0)
        footer.setSpacing(4)
        footer.addWidget(self._heading("API KEYS"))
        footer.addWidget(help_text)
        footer.addWidget(self._open_keys)
        side = QVBoxLayout()
        side.setSpacing(6)
        side.addWidget(scroll, 1)
        side.addWidget(self._keys_block)
        return side

    # ----------------------------------------------------------- public API

    def activate(self, select_key: str | None = None) -> None:
        """Called each time the page is shown: re-read the keys file, start on first use."""
        self._select_key = select_key
        self.refresh_sources()
        if not self._started:
            self._started = True
            self.refresh()
        elif select_key and (row := self._model.row_of(select_key)) >= 0:
            self.grid.select_row(row)
        self.grid.setFocus()

    def _on_download_failed(self, key: str, message: str) -> None:
        if key == self._download_key:  # a failure of some other item is not this page's news
            self._status.setText(message)

    def set_busy(self, busy: bool, key: str | None = None) -> None:
        """A download is running: Enter/double-click are ignored exactly like the buttons."""
        self._busy = busy
        if key is not None:
            self._download_key = key
        self.detail.set_busy(busy)

    def _open_from_grid(self, item: ImageItem) -> None:
        if not self._busy:
            self.openRequested.emit(item, False)

    def refresh_sources(self) -> None:
        loaded = keys.load_keys()
        self._open_keys.setToolTip(f"Open (and create, if missing) the API keys file\n{keys.keys_path()}")
        for source, row in self._rows.items():
            enabled = bool(settings.get(f"explorer/enable_{source}"))
            state, text = source_status(
                enabled, needs_credentials(source), has_credentials(source, loaded),
                bool(getattr(self._service, "offline", False)), self._service.rate_wait_seconds(source),
            )
            row.apply(enabled, state, text)

    def refresh(self) -> None:
        self._model.clear()
        self._pending.clear()
        self._exhausted.clear()
        self._page = 1
        self.detail.set_item(None, None)
        self.grid.verticalScrollBar().setValue(0)
        self.refresh_sources()
        self._load_page()

    # --------------------------------------------------------------- search

    def _sources_to_query(self) -> list[str]:
        loaded = keys.load_keys()
        return [
            s for s in self._service.ready_sources()
            if s not in self._exhausted and has_credentials(s, loaded)
            and (not self._category or self._category in PROVIDERS[s].CATEGORY_QUERIES)
        ]

    def _load_page(self) -> None:
        sources = self._sources_to_query()
        if not sources:
            self._status.setText("No more results." if self._exhausted and self._model.rowCount()
                                 else "No source is available for this category. Enable one on the left.")
            return
        self._status.setText("Loading…")
        for source in sources:
            key = result_key(source, self._category, self._query, self._page)
            self._pending[key] = source
            self._service.search(source, self._category, self._query, self._page)

    def _next_page(self) -> None:
        if self._pending or not self._model.rowCount():
            return
        if not self._sources_to_query():
            self._status.setText("No more results.")
            return
        self._page += 1
        self._load_page()

    def _on_search(self) -> None:
        self._query = self._search.text().strip() or None
        self.refresh()

    def _on_category(self, current: QListWidgetItem | None, _previous) -> None:
        self._category = (current.data(Qt.UserRole) or None) if current else None
        if self._started:
            self.refresh()

    def _on_source_toggled(self, source: str, on: bool) -> None:
        settings.manager().set(f"explorer/enable_{source}", on)
        self.refresh()

    def _on_setting(self, key: str) -> None:
        if key.startswith("explorer/enable_") and self.isVisible():
            self.refresh_sources()

    # ------------------------------------------------------------- results

    def _on_items(self, source: str, key: str, items: list) -> None:
        if self._pending.pop(key, None) is None:
            return  # stale (another page/category/query) or not ours
        if not items:
            self._exhausted.add(source)
        self._model.add_items(items)
        self._updated.setText(f"Updated {time.strftime('%H:%M')}")
        if not self._pending:
            self._status.setText("" if self._model.rowCount() else "No images found.")
        if self._select_key and (row := self._model.row_of(self._select_key)) >= 0:
            self._select_key = None
            self.grid.select_row(row)

    def _on_failed(self, source: str, message: str) -> None:
        for key in [k for k, s in self._pending.items() if s == source]:
            del self._pending[key]
        self._status.setText(message)
        self.refresh_sources()

    def _on_visible(self, items: list[ImageItem]) -> None:
        for item in items:
            if item.key not in self._model.requested:
                self._model.requested.add(item.key)
                self._service.request_thumb(item)

    def _on_thumb(self, key: str, image) -> None:
        if self._model.set_thumb(key, image):
            current = self.detail.current_item()
            if current is not None and current.key == key:
                self.detail.set_pixmap(self._model.pixmap(key))

    def _on_selected(self, item: ImageItem | None) -> None:
        self.detail.set_item(item, self._model.pixmap(item.key) if item else None)
