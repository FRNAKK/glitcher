"""Docks: building one, the default layout and its fit, saving and restoring the layout.

A mixin of :class:`ui.main_window.MainWindow` (D55), split out of ``build.py``
(2026-11-01) when that file neared the 800-line limit.
"""

from __future__ import annotations

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QDockWidget, QFrame, QScrollArea, QTabBar, QVBoxLayout, QWidget

from ui.dock_title_bar import DockTitleBar
from ui.theme_tokens import SPACE_MD, SPACE_SM, SPACE_XS

# Default dock geometry: left/right column widths (px), then the left
# column's Layers/Steps split. The canvas takes everything else.
DEFAULT_DOCK_WIDTHS = [280, 340]

DEFAULT_LEFT_DOCK_HEIGHTS = [50, 50]  # Steps/Layers — proportions, Qt scales them to the column
DEFAULT_RIGHT_DOCK_HEIGHTS = [60, 40]  # Parameters/Mood

# Versioned so a changed default actually reaches people: v2 squeezed the
# canvas to ~320px, v3 cut off the Steps buttons on 900px-tall laptop windows
# (Mood moved to the right column in v4, 2026-10-04; v5 adds the History dock,
# a saved v4 state would restore without it; v6 moves History next to Layers —
# a v5 state saved by 22d600a would put it back as a fifth right tab; v7 adds the
# vertical tools bar, a v6 state restores without it and the tools would be gone; v8 is the
# lighter 2026-12 layout — Steps over Layers, Mood under Parameters, Custom Effects hidden).
WINDOW_STATE_KEY = "ui/window_state_v8"


class DocksMixin:

    def _make_dock(
        self, object_name: str, title: str, content: QWidget, description: str, footer: QWidget | None = None
    ) -> QDockWidget:
        """One dock, its content wrapped in its own `QScrollArea` — the same
        fix D29 applied to the old sidebar splitter, needed again here: a
        `QMainWindow` with several docks stacked in one area still sums
        their minimum heights otherwise.

        ``description`` (Stage 6 — "hint everywhere") is a one-line "what is
        this panel for" shown above the content and as the dock's tooltip,
        so it's visible whether the dock is docked (hover the title) or
        floating (title bar has no room for more).

        ``footer`` (a button row) sits below the scroll area, outside it: on a
        short window the content scrolls but the buttons stay in the dock (the
        Layers row was cut in half at 1280x800 and gone at 1280x600)."""
        dock = QDockWidget(title, self)
        dock.setObjectName(object_name)
        dock.setToolTip(description)

        wrapper = QWidget()
        wrapper_layout = QVBoxLayout(wrapper)
        wrapper_layout.setContentsMargins(SPACE_MD, SPACE_SM, SPACE_MD, SPACE_MD)
        wrapper_layout.setSpacing(SPACE_SM)
        wrapper_layout.addWidget(content)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(wrapper)
        if footer is None:
            dock.setWidget(scroll)
            return dock
        body = QWidget()
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(scroll, 1)
        holder = QWidget()
        holder_layout = QVBoxLayout(holder)
        holder_layout.setContentsMargins(SPACE_MD, SPACE_XS, SPACE_MD, SPACE_SM)
        holder_layout.addWidget(footer)
        column.addWidget(holder)
        dock.setWidget(body)
        return dock

    @staticmethod
    def _dock_scroll(dock: QDockWidget) -> QScrollArea:
        """The scroll area holding a dock's content (the dock's widget, or its child with a footer)."""
        widget = dock.widget()
        if isinstance(widget, QScrollArea):
            return widget
        return widget.findChild(QScrollArea, options=Qt.FindDirectChildrenOnly)

    # ------------------------------------------------------------ title bars

    def _connect_dock_title_sync(self) -> None:
        for dock in self._docks:
            dock.topLevelChanged.connect(self._schedule_dock_title_sync)
            dock.dockLocationChanged.connect(self._schedule_dock_title_sync)
            dock.visibilityChanged.connect(self._schedule_dock_title_sync)

    def _schedule_dock_title_sync(self, *_args) -> None:
        QTimer.singleShot(0, self, self._sync_dock_title_bars)  # after Qt has finished the move

    def _sync_dock_title_bars(self) -> None:
        """D15: a docked panel in a tab group already shows its name on the tab; its own title
        bar repeated it ("Layers" twice, ~25px of a 1280x800 column). It comes back when the
        panel is alone or floating: there it is the drag handle with the float/close buttons
        (a tabbed panel floats by dragging its tab, closes from View > Panels). The bar is
        ``ui/dock_title_bar.py``: a floating panel has an explicit "Dock back" button."""
        for dock in self._docks:
            if dock.isHidden() and not dock.isFloating():
                continue  # Tab / closed: keep its bar, the next show re-syncs (swapping it changed the geometry)
            tabbed = not dock.isFloating() and any(not d.isHidden() for d in self.tabifiedDockWidgets(dock))
            old = dock.titleBarWidget()
            if tabbed == isinstance(old, DockTitleBar) or old is None:
                dock.setTitleBarWidget(QWidget() if tabbed else DockTitleBar(dock))
                if old is not None:
                    old.deleteLater()  # setTitleBarWidget does not delete the widget it replaces

    def _apply_default_dock_layout(self) -> None:
        """Canvas first, with only what a newcomer needs in view (2026-12 friendlier-UI
        pass). Left — the effect Steps on top (the heart of the app), Layers below with
        History as its tab; right — Parameters (Tool Options as its tab, raised when a tool is
        picked) over Mood, so Generate and Surprise me are always in sight. Custom Effects
        starts hidden: View ▸ Panels shows it, and saving one brings it up. Also used by
        "View > Reset Layout"."""
        # Take every dock out of the layout first: re-adding docks that are already in a tab
        # group left Qt's old tab bar painted over the Steps list (a stray "History" tab).
        for bar in self.findChildren(QTabBar):
            bar.hide()  # Qt re-shows the ones the new layout uses; the orphans left by restoreState stay hidden
        for dock in self._docks:
            dock.setFloating(False)
            self.removeDockWidget(dock)
        # The toolbars do not exist yet on the very first call (from _build_ui); they are
        # created in their default place anyway. Reset Layout brings them back too.
        for bar, area in ((getattr(self, "_toolbar", None), Qt.TopToolBarArea),
                          (getattr(self, "_tools_toolbar", None), Qt.LeftToolBarArea)):
            if bar is not None:
                self.addToolBar(area, bar)
                bar.show()

        self.addDockWidget(Qt.LeftDockWidgetArea, self._steps_dock)
        self.splitDockWidget(self._steps_dock, self._layers_dock, Qt.Vertical)
        self.tabifyDockWidget(self._layers_dock, self._history_dock)
        self._layers_dock.raise_()

        self.addDockWidget(Qt.RightDockWidgetArea, self._parameters_dock)
        self.splitDockWidget(self._parameters_dock, self._mood_dock, Qt.Vertical)
        self.tabifyDockWidget(self._parameters_dock, self._tool_options_dock)
        self.tabifyDockWidget(self._mood_dock, self._custom_effects_dock)
        self._parameters_dock.raise_()
        self._mood_dock.raise_()
        for dock in self._docks:
            dock.setVisible(dock is not self._custom_effects_dock)
        self._sync_dock_title_bars()
        self._apply_default_dock_sizes()

    def _apply_default_dock_sizes(self) -> None:
        """Split out because `resizeDocks` only means something once the
        window has its real size — called again from the first showEvent
        when no saved layout was restored."""
        self.resizeDocks([self._layers_dock, self._parameters_dock], DEFAULT_DOCK_WIDTHS, Qt.Horizontal)
        self.resizeDocks([self._steps_dock, self._layers_dock], DEFAULT_LEFT_DOCK_HEIGHTS, Qt.Vertical)
        self.resizeDocks([self._parameters_dock, self._mood_dock], DEFAULT_RIGHT_DOCK_HEIGHTS, Qt.Vertical)

    def _schedule_fit_layers_dock(self) -> None:
        # Only after a *default* layout (first run, failed restore, Reset Layout): a layout the
        # user saved is never touched. `self` as context: no call on a destroyed window.
        QTimer.singleShot(60, self, self._fit_layers_dock)  # once Qt has laid the new sizes out

    def _fit_layers_dock(self, tries: int = 4, asked: tuple[int, int] | None = None) -> None:
        """The proportional 42/58 left Layers 9px short on an 800px-tall
        window (button row clipped), and Qt can't enforce a minimum: a dock's
        scroll area reports a tiny one. So after the resize: if the Layers
        content doesn't fit its viewport, move the shortfall over from Steps
        (whose list scrolls internally) — but never beyond Steps' own minimum:
        on a very short window the Layers list scrolls instead (known limit,
        both button rows can't fit below ~700px). `resizeDocks` sizes are not
        the final dock heights (tab bar, separators land ~17px off), so each
        retry adds to what was *asked* last time, not measured."""
        layers, steps = self._layers_dock, self._steps_dock
        scroll, steps_scroll = self._dock_scroll(layers), self._dock_scroll(steps)
        shortfall = scroll.widget().minimumSizeHint().height() - scroll.viewport().height()
        spare = steps_scroll.viewport().height() - steps_scroll.widget().minimumSizeHint().height()
        give = min(shortfall, spare - 2)  # 2px: resizeDocks rounds
        if give <= 0 or tries <= 0:
            return
        top, rest = asked or (layers.height(), steps.height())
        asked = (top + give, max(rest - give, 1))
        self.resizeDocks([layers, steps], list(asked), Qt.Vertical)
        QTimer.singleShot(30, self, lambda: self._fit_layers_dock(tries - 1, asked))

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().resizeEvent(event)
        if hasattr(self, "_tools_toolbar"):
            self._fit_tools_toolbar()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().showEvent(event)
        if self._needs_default_dock_sizes:
            self._needs_default_dock_sizes = False

            def first_run_layout() -> None:
                self._apply_default_dock_sizes()
                self._schedule_fit_layers_dock()

            QTimer.singleShot(0, self, first_run_layout)

    def _on_reset_layout(self) -> None:
        if self._explorer_active():
            self._close_explorer()  # the docks come back first, then they are reset
        self._apply_default_dock_layout()
        self._schedule_fit_layers_dock()
        self.statusBar().showMessage("Layout reset to default")

    def _refresh_panels_menu(self) -> None:
        """Rebuilt on every open from `createPopupMenu()` (Qt lists every
        dock + toolbar with a checkbox for free) — keeping a live reference
        to the source menu (`_panels_popup_source`) matters: its QAction
        children would otherwise be destroyed with it once this method
        returns, even though `panels_menu` also holds them."""
        self.panels_menu.clear()
        self._panels_popup_source = self.createPopupMenu()
        if self._panels_popup_source is not None:
            for action in self._panels_popup_source.actions():
                self.panels_menu.addAction(action)
        floating = [d for d in self._docks if d.isFloating()]
        self.panels_menu.addSeparator()
        suffix = f" ({len(floating)})" if floating else ""
        dock_back = QAction(f"Dock back floating panels{suffix}", self.panels_menu)
        dock_back.setEnabled(bool(floating))
        dock_back.setToolTip("Return every floating panel to the window, where it came from")
        dock_back.triggered.connect(self._dock_back_all)
        self.panels_menu.addAction(dock_back)

    def _dock_back_all(self) -> None:
        """`setFloating(False)` returns a panel to the area (and tab group) it was floated from;
        View > Reset Layout rebuilds the default arrangement."""
        for dock in self._docks:
            if dock.isFloating():
                dock.setFloating(False)

    def _restore_layout(self) -> None:
        settings = QSettings()
        geometry = settings.value("window/geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        # Versioned key (plan 3): a layout saved before Stage 3 (splitter
        # sizes, no docks) is simply absent under this key, so restoreState
        # is skipped and the default dock layout built above stands — never
        # a half-applied mix of the old and new UI.
        state = settings.value(WINDOW_STATE_KEY)
        if state is not None:
            self._needs_default_dock_sizes = not self.restoreState(state)
            self._sync_dock_title_bars()
        self.show_guides_action.setChecked(settings.value("window/show_guides", True, type=bool))
        for attr, key in (("_foreground_color", "tools/foreground"), ("_background_color", "tools/background")):
            try:
                rgb = tuple(int(v) for v in str(settings.value(key, "")).split(","))
            except ValueError:
                continue
            if len(rgb) == 3 and all(0 <= v <= 255 for v in rgb):
                setattr(self, attr, rgb)
        self._update_color_swatch()

    def _save_layout(self) -> None:
        settings = QSettings()
        settings.setValue("window/geometry", self.saveGeometry())
        # Never the "everything hidden" state of Tab mode (or the explorer's): the layout from
        # before it, or the app would restart with no panels and no bars.
        settings.setValue(WINDOW_STATE_KEY,
                          self._hidden_panels_state or self._explorer_dock_state or self.saveState())
        settings.setValue("tools/foreground", ",".join(map(str, self._foreground_color)))
        settings.setValue("tools/background", ",".join(map(str, self._background_color)))
        settings.setValue("window/show_guides", self.show_guides_action.isChecked())
