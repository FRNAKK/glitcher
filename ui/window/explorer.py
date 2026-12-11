"""Image exploration: the explorer page in the central stack, the "featured" strip on the welcome
screen, downloads (progress + cancel in the status bar) and File > Image Credits.

A mixin of :class:`ui.main_window.MainWindow` (D55). The service is created lazily and can be
replaced (``self._explorer_svc``) so the harness runs on fixture data with no network.
"""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction, QPixmap
from PySide6.QtWidgets import QApplication, QDockWidget, QMessageBox, QProgressBar, QPushButton

from ui import settings
from ui.explorer.detail import CreditsDialog
from ui.explorer.models import ImageItem
from ui.explorer.page import ExplorerPage
from ui.explorer.shortcut_guard import ShortcutGuard
from ui.explorer.service import ExplorerService, result_key
from ui.icons import make_icon
from ui.theme import get_theme_manager

FEATURED_SHOWN = 6
FEATURED_DELAY_MS = 1500  # after the window is up: never competes with startup
SERVICE_FACTORY = ExplorerService  # replaceable in tests


class ExplorerMixin:
    def _build_explorer_actions(self) -> None:
        """Before the menus/toolbar/keymap place these actions."""
        explore = QAction(make_icon("explore", get_theme_manager().palette.text), "Explore Images…", self)
        explore.setStatusTip("Browse free images from the web and open one")
        explore.triggered.connect(lambda _checked=False: self._show_explorer())
        self.explore_action = explore
        self._icon_actions["explore"] = explore
        credits = QAction("Image Credits…", self)
        credits.setStatusTip("Attribution for the explorer images used in this document")
        credits.triggered.connect(lambda _checked=False: self._on_image_credits())
        self.image_credits_action = credits

    def _build_explorer(self) -> None:
        """After ``_build_ui``: wire the welcome screen and schedule the launch fetch."""
        self._welcome.exploreRequested.connect(lambda: self._show_explorer())
        self._welcome.featuredRequested.connect(lambda key: self._show_explorer(key))
        if settings.get("explorer/fetch_on_start"):
            # ``startup_hold_ms``: set by ui/app.py to the startup glitch's length,
            # whose animation would stutter while the welcome screen relays out.
            QTimer.singleShot(FEATURED_DELAY_MS + getattr(self, "startup_hold_ms", 0), self._fetch_featured)

    # ------------------------------------------------------------- service

    def _explorer_service(self):
        if self._explorer_svc is None:
            self._explorer_svc = SERVICE_FACTORY(parent=self)
            self._connect_explorer_service(self._explorer_svc)
        return self._explorer_svc

    def _connect_explorer_service(self, service) -> None:
        service.itemsReady.connect(self._on_featured_items)
        service.thumbReady.connect(self._on_featured_thumb)
        service.downloadProgress.connect(self._on_download_progress)
        service.downloadFinished.connect(self._on_download_finished)
        service.downloadFailed.connect(self._on_explorer_download_failed)

    def _fetch_featured(self) -> None:
        self._explorer_service().fetch_featured()  # silent when offline; never a dialog

    # ---------------------------------------------------------------- page

    def _explorer_active(self) -> bool:
        return self._explorer_page is not None and self._central_stack.currentWidget() is self._explorer_page

    def _show_explorer(self, select_key: str | None = None) -> None:
        if self._explorer_page is None:
            page = ExplorerPage(self._explorer_service())
            page.backRequested.connect(self._close_explorer)
            page.openRequested.connect(self._on_explorer_open)
            page.openKeysRequested.connect(self._open_keys_file)
            self._central_stack.addWidget(page)
            self._explorer_page = page
            self._central_stack.currentChanged.connect(self._on_central_changed)
        if not self._explorer_active():
            self._explorer_return = self._central_stack.currentWidget()
        self._explorer_layer_ids = self._document_layer_ids()
        # Before the switch: once the wide page is current the docks are already squeezed, and
        # that squeezed layout would be the one saved and restored.
        self._explorer_hides_docks(True)
        self._central_stack.setCurrentWidget(self._explorer_page)
        self._explorer_page.activate(select_key)
        self.statusBar().showMessage("Explorer: arrows to move, Enter to open, Esc to go back", 5000)

    def _close_explorer(self) -> None:
        if not self._explorer_active():
            return
        has_layers = bool(self._document is not None and self._document.layers)
        back = self._explorer_return
        if back is None or (back is self._welcome and has_layers):
            back = self._preview if has_layers else self._welcome
        self._central_stack.setCurrentWidget(back)

    DOCUMENT_MENUS = ("Image", "Layer", "Select")  # Edit stays (Settings lives there), minus these:
    HIDDEN_DOCUMENT_ACTIONS = (
        "undo_action", "redo_action", "free_transform_action", "reset_action",  # Edit
        "add_layer_action", "load_preset_action", "save_preset_action", "export_recipe_text_action",
        "animate_action", "batch_action", "save_action",  # File: they read or change the hidden document
        "toggle_panels_action",  # its Tab shortcut would swallow Tab and stop focus moving in the page
    )

    def _on_central_changed(self, _index: int) -> None:
        """While the explorer covers the canvas the hidden document must not react: shortcuts are
        swallowed (except the allow-list), docks, toolbar and the document menus are disabled."""
        active = self._explorer_active()
        if active == (self._shortcut_guard is not None):
            return
        app = QApplication.instance()
        if active:
            allowed = ["Esc"] + [
                key.toString() for act in (self.explore_action, self.open_action, self.quit_action,
                                           self.settings_action, self.fullscreen_action)
                for key in act.shortcuts()
            ]
            self._shortcut_guard = ShortcutGuard(allowed, self._guard_applies, self)
            app.installEventFilter(self._shortcut_guard)
            self._hidden_action_states = [(getattr(self, n), getattr(self, n).isEnabled())
                                          for n in self.HIDDEN_DOCUMENT_ACTIONS]
            for act, _was in self._hidden_action_states:
                act.setEnabled(False)
        else:
            app.removeEventFilter(self._shortcut_guard)
            self._shortcut_guard = None
            for act, was in self._hidden_action_states:
                act.setEnabled(was)
            self._hidden_action_states = []
        for dock in self.findChildren(QDockWidget):
            dock.setEnabled(not active)
        self._explorer_hides_docks(active)
        self._toolbar.setEnabled(not active)
        self._tools_toolbar.setEnabled(not active)
        for menu_action in self.menuBar().actions():
            if menu_action.text().replace("&", "") in self.DOCUMENT_MENUS:
                menu_action.setEnabled(not active)

    def _explorer_hides_docks(self, active: bool) -> None:
        """The explorer needs the whole width (sources + grid + detail ~ 800px): with the docks
        beside it a 1280px window squeezed them to ~170px and cut the search field. They are
        useless under it anyway (disabled), so hide them and bring the layout back exactly,
        the same way Tab does (restoreState, not dock.show(): that re-splits the column)."""
        self.panels_menu.menuAction().setEnabled(not active)  # it would show docks over the page
        if active and self._explorer_dock_state is None:
            self._explorer_dock_state = self.saveState()
            for dock in self._docks:
                dock.hide()
        elif not active and self._explorer_dock_state is not None:
            state, self._explorer_dock_state = self._explorer_dock_state, None
            self.restoreState(state)

    def _guard_applies(self) -> bool:
        """Only while this window is the active one: a dialog on top keeps its own shortcuts."""
        return self.isVisible() and self._explorer_active() and QApplication.activeWindow() is self

    def _document_layer_ids(self) -> tuple[str, ...]:
        return tuple(layer.id for layer in self._document.layers) if self._document is not None else ()

    def _sync_central_stack(self, has_layers: bool) -> None:
        """Preview when there are layers, else the welcome screen — except while the explorer is
        up and the layers did not change (a thumbnail refresh must not throw the user out of it)."""
        if self._explorer_active() and self._document_layer_ids() == self._explorer_layer_ids:
            return
        self._central_stack.setCurrentWidget(self._preview if has_layers else self._welcome)

    def _sync_canvas_chrome(self, _index: int = -1) -> None:
        """D14: the zoom controls and the tool hint ("Pan: drag to look around") belong to the
        canvas — off on the welcome screen and under the explorer."""
        self._zoom_bar.setEnabled(self._canvas_shown())
        self._update_tool_hint()  # empty off the canvas (hiding the label let the zoom bar stretch)

    def _canvas_shown(self) -> bool:
        return self._central_stack.currentWidget() is self._preview

    # ---------------------------------------------------------------- open

    def _on_explorer_open(self, item: ImageItem, as_layer: bool) -> None:
        """Start the download. Nothing is replaced yet: the document is only touched (after asking,
        if needed) when the file is ready, because it may have changed meanwhile."""
        self._cancel_download(silent=True)
        self._explorer_pending = (item, as_layer, self._document_layer_ids())
        self._show_download_bar(f"Downloading {item.title}…")
        self._explorer_page.set_busy(True, item.key)
        self._explorer_service().download(item)

    def _on_download_progress(self, key: str, received: int, total: int) -> None:
        pending = self._explorer_pending
        if pending is None or pending[0].key != key:
            return
        bar = self._download_bar
        bar.setRange(0, 0 if total <= 0 else total)  # busy indicator when the size is unknown
        if total > 0:
            bar.setValue(min(received, total))

    def _on_download_finished(self, key: str, path: str) -> None:
        pending = self._explorer_pending
        if pending is None or pending[0].key != key:
            return  # cancelled
        item, as_layer, layer_ids = pending
        self._end_download()
        if as_layer:
            if self._document_layer_ids() != layer_ids and not self._ask_add_to_changed_document():
                self.statusBar().showMessage("Image downloaded but not added: the document changed.", 6000)
                return
        elif not self._confirm_discard_document("opening a new image"):
            self.statusBar().showMessage("Image downloaded but not opened.", 6000)
            return
        # Opens asynchronously: a failed load says why and leaves the explorer page up; a
        # successful one reaches _sync_central_stack, which leaves the page itself.
        (self._import_layer if as_layer else self._load_path)(path, credit=item.credit_text)

    def _ask_add_to_changed_document(self) -> bool:
        reply = QMessageBox.question(
            self, "Document changed",
            "The document changed while the image was downloading.\nAdd it to the current document anyway?",
        )
        return reply == QMessageBox.Yes

    def _on_explorer_download_failed(self, key: str, message: str) -> None:
        pending = self._explorer_pending
        if pending is not None and pending[0].key == key:
            self._end_download()
            self.statusBar().showMessage(message, 8000)  # the page shows it too; no dialog

    # ------------------------------------------------------ download status

    def _show_download_bar(self, text: str) -> None:
        if self._download_bar is None:
            self._download_bar = QProgressBar()
            self._download_bar.setFixedWidth(160)
            self._download_bar.setTextVisible(False)
            self._download_cancel = QPushButton("Cancel")
            self._download_cancel.clicked.connect(self._cancel_download)
            self.statusBar().addPermanentWidget(self._download_bar)
            self.statusBar().addPermanentWidget(self._download_cancel)
        self._download_bar.setRange(0, 0)
        self._download_bar.show()
        self._download_cancel.show()
        self.statusBar().showMessage(text)

    def _end_download(self) -> None:
        self._explorer_pending = None
        if self._download_bar is not None:
            self._download_bar.hide()
            self._download_cancel.hide()
        if self._explorer_page is not None:
            self._explorer_page.set_busy(False)

    def _cancel_download(self, silent: bool = False) -> None:
        if self._explorer_pending is not None:
            item = self._explorer_pending[0]
            self._end_download()
            self._explorer_service().cancel_download(item)  # frees the network slot
            if not silent:
                self.statusBar().showMessage("Download cancelled", 3000)

    # ------------------------------------------------------- featured strip

    def _on_featured_items(self, source: str, key: str, items: list) -> None:
        if key != result_key(source, None, None, 1):
            return
        self._featured_by_source[source] = list(items)
        picks, rank = [], 0
        while len(picks) < FEATURED_SHOWN and any(rank < len(v) for v in self._featured_by_source.values()):
            for entries in self._featured_by_source.values():
                if rank < len(entries) and len(picks) < FEATURED_SHOWN:
                    picks.append(entries[rank])
            rank += 1
        self._featured_items = {item.key: item for item in picks}
        service = self._explorer_service()
        for item in picks:
            if item.key not in self._featured_requested:
                self._featured_requested.add(item.key)
                service.request_thumb(item)

    def _on_featured_thumb(self, key: str, image) -> None:
        if key not in self._featured_items or image.isNull():
            return
        self._featured_pixmaps = {**self._featured_pixmaps, key: QPixmap.fromImage(image)}  # GUI-thread slot
        self._welcome.set_featured([
            (k, f"{item.title} - {item.author}", self._featured_pixmaps[k])
            for k, item in self._featured_items.items() if k in self._featured_pixmaps
        ])

    # -------------------------------------------------------------- credits

    def _on_image_credits(self) -> None:
        layers = self._document.layers if self._document is not None else []
        CreditsDialog([f"{layer.name}\n{layer.credit}" for layer in layers if layer.credit], self).exec()
