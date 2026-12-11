"""Menu bar, toolbar, theme switching and the Help menu's dialogs.

A mixin of :class:`ui.main_window.MainWindow` — split out of that file
verbatim (2026-10-04); it reads and writes the window's own state via
``self``.
"""

from __future__ import annotations

import shiboken6

from PySide6.QtCore import QSettings, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QMenu,
    QMessageBox,
    QSizePolicy,
    QTextBrowser,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from glitcher import __version__, all_effects
from ui.error_logging import LOG_DIR
from ui.icons import make_icon
from ui.recent_files import clear_recent_files, get_recent_files
from ui.theme import get_theme_manager
from ui.theme_tokens import ICON_MD
from ui.color_swatch import ColorSwatch
from ui.tools import GROUP_ORDER, TOOL_SPECS
from ui.tour import TOUR_DONE_KEY, TourOverlay

TOOL_BUTTON = 36  # square buttons of the vertical tools bar, px
TOOL_BUTTON_COMPACT = 28  # below COMPACT_HEIGHT the bar would overflow (Text and the swatch hidden)
COMPACT_HEIGHT = 700  # window height, px


# Help ▸ Getting Started (Stage 6 of the pro-UI-tools plan): the mental
# model of the app in five short paragraphs, not a manual.
_GETTING_STARTED_HTML = """
<html><body>
<p><b>Layers.</b> A document is a stack of layers, bottom to top — an image
you open, an empty layer you paint on, or a text layer. Each layer has its
own position, scale, rotation, opacity, and blend mode, all editable in the
Layers panel.</p>
<p><b>Pipeline.</b> Each layer has its own effect pipeline: an ordered list
of steps, applied top to bottom, editable in the Effects panel. Add an effect
with the toolbar's Add effect button (or Ctrl+K), or let the Mood panel build
a whole set with Generate / Surprise me; reorder by dragging, lock a step so
they leave it alone.</p>
<p><b>Mix &amp; Mask.</b> Every step can blend back over its input (partial
strength) and/or apply only inside a region — a box, a circle, a gradient,
or a mask painted by hand with the brush. Open a step's Parameters panel to
find it.</p>
<p><b>Tools.</b> Pan and Move work the canvas itself; Brush, Fill, Picker,
and Text paint directly onto the selected layer's own pixels, underneath
its effects — so every stroke is glitched along with the image.</p>
<p><b>Selections.</b> Marquee (M), Ellipse Marquee (Shift+M) and Lasso (L)
select an area; Shift adds, Alt subtracts. While something is selected,
a new effect starts masked by the selection, and Brush, Eraser and Fill only
touch the selected pixels; Delete clears them. The selection is not part
of the undo history: Ctrl+Z reverts edits, not selecting.</p>
<p><b>Save and export.</b> Export Image renders the whole composited
document to a flat file. Save Project keeps every layer, its pipeline, and its placement, so you can
reopen and keep working — image files it doesn't already know the source
of are kept alongside the project as a small sidecar folder.</p>
</body></html>
"""



def _leaf_actions(menu):
    """Every non-separator action of ``menu``, submenus flattened in place."""
    for action in menu.actions():
        if action.isSeparator():
            continue
        if action.menu() is not None:
            yield from _leaf_actions(action.menu())
        else:
            yield action


class MenusMixin:

    def _build_menus(self) -> None:
        menubar = self.menuBar()
        file_menu = menubar.addMenu("&File")
        file_menu.addAction(self.open_action)
        self._recent_menu = file_menu.addMenu("Open Recent")
        self._recent_menu.aboutToShow.connect(self._populate_recent_menu)
        file_menu.addAction(self.sample_action)
        file_menu.addAction(self.explore_action)
        file_menu.addAction(self.image_credits_action)
        file_menu.addAction(self.add_layer_action)
        file_menu.addAction(self.save_action)
        file_menu.addSeparator()
        file_menu.addAction(self.open_project_action)
        file_menu.addAction(self.save_project_action)
        file_menu.addAction(self.save_project_as_action)
        file_menu.addSeparator()
        file_menu.addAction(self.load_preset_action)
        file_menu.addAction(self.save_preset_action)
        file_menu.addAction(self.export_recipe_text_action)
        file_menu.addSeparator()
        file_menu.addAction(self.animate_action)
        file_menu.addAction(self.batch_action)
        file_menu.addSeparator()
        file_menu.addAction(self.quit_action)

        edit_menu = menubar.addMenu("&Edit")
        edit_menu.addAction(self.undo_action)
        edit_menu.addAction(self.redo_action)
        edit_menu.addSeparator()
        edit_menu.addAction(self.copy_action)
        edit_menu.addAction(self.copy_merged_action)
        edit_menu.addAction(self.paste_action)
        edit_menu.addAction(self.paste_new_document_action)
        edit_menu.aboutToShow.connect(self._refresh_clipboard_actions)
        edit_menu.addSeparator()
        edit_menu.addAction(self.free_transform_action)
        edit_menu.addSeparator()
        edit_menu.addAction(self.reset_action)
        edit_menu.addSeparator()
        edit_menu.addAction(self.settings_action)

        effects_menu = menubar.addMenu("E&ffects")
        effects_menu.setObjectName("effectsMenu")
        effects_menu.addAction(self.add_effect_action)
        effects_menu.addAction(self.generate_action)
        effects_menu.addAction(self.surprise_action)
        effects_menu.addSeparator()
        effects_menu.addAction(self.keep_action)

        image_menu = menubar.addMenu("&Image")
        adjustments_menu = image_menu.addMenu("Adjustments")
        for attr in ("levels_action", "hue_saturation_action", "desaturate_action", "invert_action"):
            adjustments_menu.addAction(getattr(self, attr))
        image_menu.addSeparator()
        image_menu.addAction(self.canvas_size_action)
        image_menu.addAction(self.fit_canvas_action)

        layer_menu = menubar.addMenu("&Layer")
        layer_menu.addAction(self.add_layer_action)
        layer_menu.addAction(self.new_empty_layer_action)
        layer_menu.addAction(self.duplicate_layer_action)
        layer_menu.addSeparator()
        arrange_menu = layer_menu.addMenu("Arrange")
        for attr in ("layer_to_front_action", "layer_forward_action", "layer_backward_action", "layer_to_back_action"):
            arrange_menu.addAction(getattr(self, attr))
        layer_menu.addAction(self.select_layer_above_action)
        layer_menu.addAction(self.select_layer_below_action)
        layer_menu.addSeparator()
        layer_menu.addAction(self.flip_h_action)
        layer_menu.addAction(self.flip_v_action)
        layer_menu.addSeparator()
        layer_menu.addAction(self.merge_down_action)
        layer_menu.addAction(self.flatten_action)

        select_menu = menubar.addMenu("&Select")
        for attr in ("select_all_action", "deselect_action", "reselect_action", "select_inverse_action"):
            select_menu.addAction(getattr(self, attr))
        select_menu.addSeparator()
        select_menu.addAction(self.feather_selection_action)
        select_menu.addSeparator()
        select_menu.addAction(self.mask_from_selection_action)

        view_menu = menubar.addMenu("&View")
        view_menu.addAction(self.theme_action)
        view_menu.addAction(self.fullscreen_action)
        view_menu.addSeparator()
        view_menu.addAction(self.compare_action)
        view_menu.addAction(self.proof_action)
        view_menu.addAction(self.show_guides_action)
        view_menu.addAction(self.toggle_panels_action)
        view_menu.addSeparator()
        keymap_menu = view_menu.addMenu("Keyboard Shortcuts")
        for act in self.keymap_action_group.actions():
            keymap_menu.addAction(act)
        self.panels_menu = QMenu("Panels", self)
        self.panels_menu.aboutToShow.connect(self._refresh_panels_menu)
        view_menu.addMenu(self.panels_menu)
        size_menu = view_menu.addMenu("Interface Size")
        for attr in ("interface_larger_action", "interface_smaller_action", "interface_actual_action"):
            size_menu.addAction(getattr(self, attr))
        view_menu.addAction(self.reset_layout_action)

        help_menu = menubar.addMenu("&Help")
        help_menu.setObjectName("helpMenu")  # a guided-tour target (ui/tour.py)
        tour_action = help_menu.addAction("Show Tutorial")
        tour_action.setToolTip("Replay the short guided tour of the main areas of the window")
        tour_action.setStatusTip("Replay the short guided tour of the main areas of the window")
        tour_action.triggered.connect(self._start_tour)
        self.tour_action = tour_action
        getting_started_action = help_menu.addAction("Getting Started…")
        getting_started_action.setToolTip("A five-paragraph tour of how this app is organized")
        getting_started_action.setStatusTip("A five-paragraph tour of how this app is organized")
        getting_started_action.triggered.connect(self._on_show_getting_started)
        shortcuts_action = help_menu.addAction("Keyboard Shortcuts…")
        shortcuts_action.setToolTip("Every keyboard shortcut in the app, grouped by menu")
        shortcuts_action.setStatusTip("Every keyboard shortcut in the app, grouped by menu")
        shortcuts_action.triggered.connect(self._on_show_shortcuts)
        help_menu.addSeparator()
        open_log_action = help_menu.addAction("Open Log Folder…")
        open_log_action.setToolTip("Open the folder with this session's error log")
        open_log_action.setStatusTip("Open the folder with this session's error log")
        open_log_action.triggered.connect(self._open_log_folder)
        help_menu.addSeparator()
        # macOS moves an AboutRole action into the application menu.
        about_action = help_menu.addAction("About Glitcher")
        about_action.setMenuRole(QAction.AboutRole)
        about_action.triggered.connect(self._on_about)

    def _start_tour(self) -> None:
        """The guided tour (ui/tour.py). Marks it seen as soon as it starts: it is
        offered once, never again after a crash or a quit mid-tour."""
        QSettings().setValue(TOUR_DONE_KEY, True)
        if self._explorer_active():
            self._close_explorer()  # the explorer hides the panels the tour points at
        overlay = self.findChild(TourOverlay)
        if overlay is not None:
            overlay.finish()
        TourOverlay(self).start()

    def start_first_run_tour(self) -> None:
        """Called by ui/app.py once the launch splash is gone; waits for any modal
        dialog (autosave recovery) to close first."""
        if QSettings().value(TOUR_DONE_KEY, False, type=bool):
            return
        if QApplication.activeModalWidget() is not None or not self.isVisible():
            QTimer.singleShot(500, self.start_first_run_tour)
            return
        self._start_tour()

    def _on_about(self) -> None:
        builtin = sum(1 for cls in all_effects() if not cls.name.startswith("custom_"))
        QMessageBox.about(
            self,
            "About Glitcher",
            f"<h3>Glitcher v{__version__}</h3>"
            f"<p>A layered glitch and databending studio — {builtin} effects, live preview, "
            "masks, animation and batch export.</p>"
            "<p>A reworking of several scripts found on the web, "
            "by Gabriele Franchino and Paolo Cante.</p>"
            "<p>Built with Qt for Python (PySide6), NumPy and Pillow. "
            "Icons: Phosphor Icons (MIT).</p>",
        )

    def _show_help_dialog(self, title: str, html: str) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.resize(460, 520)
        layout = QVBoxLayout(dialog)
        browser = QTextBrowser()
        browser.setOpenExternalLinks(False)
        browser.setHtml(html)
        layout.addWidget(browser)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(dialog.reject)
        buttons.button(QDialogButtonBox.Close).clicked.connect(dialog.accept)
        layout.addWidget(buttons)
        dialog.exec()

    def _on_show_getting_started(self) -> None:
        self._show_help_dialog("Getting Started", _GETTING_STARTED_HTML)

    def _on_show_shortcuts(self) -> None:
        self._show_help_dialog("Keyboard Shortcuts", self._build_shortcuts_html())

    def _build_shortcuts_html(self) -> str:
        """Generated from the real `QAction`s (plan Stage 6: "leggendo le
        QAction reali", not a hand-written list that goes stale) — grouped
        by the menu each action lives in. A short "Other" section at the
        end lists the handful of bindings implemented as a plain
        `QShortcut` instead of a `QAction` (Ctrl+K, zoom, X, [ ], Esc) —
        those genuinely aren't `QAction`s, so `findChildren(QAction)` can't
        find them; this part alone is a maintained-by-hand list."""
        seen = set()
        sections = []
        for menu_action in self.menuBar().actions():
            menu = menu_action.menu()
            if menu is None:
                continue
            rows = []
            for action in _leaf_actions(menu):
                shortcut = action.shortcut().toString(QKeySequence.NativeText)
                if not shortcut:
                    continue
                seen.add(action)
                rows.append(f"<tr><td>{action.text().replace('&', '')}</td><td><i>{shortcut}</i></td></tr>")
            if rows:
                title = menu_action.text().replace("&", "")
                sections.append(f"<h4>{title}</h4><table cellspacing='4'>{''.join(rows)}</table>")

        tool_rows = []
        for action in self.tool_action_group.actions():
            shortcut = action.shortcut().toString(QKeySequence.NativeText)
            if shortcut and action not in seen:
                tool_rows.append(f"<tr><td>{action.text()}</td><td><i>{shortcut}</i></td></tr>")
        if tool_rows:
            sections.append(f"<h4>Tools</h4><table cellspacing='4'>{''.join(tool_rows)}</table>")

        other = [
            ("Command Palette", "Ctrl+K"),
            ("Zoom In", "Ctrl++"),
            ("Zoom Out", "Ctrl+-"),
            ("Zoom to Fit", "Ctrl+0"),
            ("Zoom to 100%", "Ctrl+1"),
            ("Swap foreground/background color", "X"),
            ("Default colors (white/black)", "D"),
            ("Shrink / grow the Brush or Eraser", "[ / ]"),
            ("Softer / harder Brush or Eraser", "Shift+[ / Shift+]"),
            ("Brush/Eraser opacity, or the layer's with no paint tool", "1 … 9, 0 = 100%"),
            ("Sample a color while painting", "Alt+click"),
            ("Pan while any tool is active", "hold Space"),
            ("Exit fullscreen, Paint Mask, or Esc-cancel", "Esc"),
        ]
        other_rows = "".join(f"<tr><td>{label}</td><td><i>{key}</i></td></tr>" for label, key in other)
        sections.append(f"<h4>Other</h4><table cellspacing='4'>{other_rows}</table>")
        return "<html><body>" + "".join(sections) + "</body></html>"

    def _open_log_folder(self) -> None:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(LOG_DIR)))

    def _build_toolbar(self) -> None:
        """Two bars (P16): the top one holds commands only — File · History · View
        (toggles) · Effects · Export · a spacer · Theme — and a vertical bar on the
        left holds the canvas tools, grouped by ``ToolSpec.group``, with the
        foreground/background swatch at the bottom."""
        toolbar = QToolBar("Main", self)
        toolbar.setObjectName("mainToolbar")
        toolbar.setToolButtonStyle(Qt.ToolButtonIconOnly)
        toolbar.setIconSize(QSize(ICON_MD, ICON_MD))
        self.addToolBar(Qt.TopToolBarArea, toolbar)
        self._toolbar = toolbar

        # 2026-12 friendlier-UI pass: fewer buttons, and the everyday ones carry their name.
        # Reset Pipeline (Edit menu), Animate and Batch (File menu) left the bar; every action
        # here is also in a menu, so the command palette and the shortcuts still reach them.
        for group in (
            (self.open_action, self.explore_action, self.save_project_action),
            (self.undo_action, self.redo_action),
            (self.add_effect_action, self.surprise_action, self.generate_action, self.keep_action),
            (self.compare_action, self.proof_action, self.show_guides_action),
        ):
            for action in group:
                toolbar.addAction(action)
            toolbar.addSeparator()
        # Mode switches, not tools: the QSS draws them underlined instead of filled.
        for action in (self.show_guides_action, self.compare_action, self.proof_action):
            self._mark_toggle(toolbar.widgetForAction(action))

        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        toolbar.addWidget(spacer)
        toolbar.addAction(self.save_action)
        toolbar.addAction(self.theme_action)
        for action, label in ((self.add_effect_action, "Add effect"), (self.surprise_action, "Surprise me"),
                              (self.compare_action, "Compare"), (self.save_action, "Export")):
            action.setIconText(label)
            button = toolbar.widgetForAction(action)
            button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            if button.property("class") is None:
                button.setProperty("class", "labeled")

        toolbar.toggleViewAction().setToolTip("Show or hide the main toolbar")
        toolbar.toggleViewAction().setStatusTip("Show or hide the main toolbar")
        self._make_buttons_tabbable(toolbar)
        self._build_tools_toolbar()

    @staticmethod
    def _mark_toggle(button: QWidget) -> None:
        button.setProperty("class", "toggle")

    def _build_tools_toolbar(self) -> None:
        bar = QToolBar("Tools", self)
        bar.setObjectName("toolsToolbar")
        bar.setOrientation(Qt.Vertical)
        bar.setToolButtonStyle(Qt.ToolButtonIconOnly)
        bar.setIconSize(QSize(ICON_MD, ICON_MD))
        self.addToolBar(Qt.LeftToolBarArea, bar)
        self._tools_toolbar = bar
        self._bar_tool_actions: list = []

        for group in GROUP_ORDER:
            for spec in TOOL_SPECS:
                if spec.toolbar and spec.group == group:
                    action = getattr(self, f"{spec.name}_tool_action")
                    bar.addAction(action)
                    self._bar_tool_actions.append(action)
            bar.addSeparator()
        # The shortcuts (V/B/E/H/M/L/Z/T) must not depend on the bar being visible: a hidden
        # widget deactivates its actions' shortcuts. The same QAction on the window is still one
        # activation, not two.
        self.addActions(self._bar_tool_actions)
        self._color_swatch = ColorSwatch()
        self._color_swatch.foreground_clicked.connect(self._on_pick_foreground_color)
        self._color_swatch.background_clicked.connect(self._on_pick_background_color)
        self._color_swatch.swap_clicked.connect(self._swap_colors)
        self._color_swatch.default_clicked.connect(self._default_colors)
        self._update_color_swatch()
        bar.addWidget(self._color_swatch)
        bar.toggleViewAction().setToolTip("Show or hide the tools bar")
        bar.toggleViewAction().setStatusTip("Show or hide the tools bar")
        self._make_buttons_tabbable(bar)
        self._fit_tools_toolbar()

    def _fit_tools_toolbar(self) -> None:
        """36 px buttons, 30 px on a short window: at 600 px tall the bar did not fit and Text and
        the swatch fell into Qt's invisible overflow button."""
        size = TOOL_BUTTON_COMPACT if self.height() < COMPACT_HEIGHT else TOOL_BUTTON
        for action in self._bar_tool_actions:
            button = self._tools_toolbar.widgetForAction(action)
            if button.width() != size:
                button.setFixedSize(size, size)

    @staticmethod
    def _make_buttons_tabbable(toolbar: QToolBar) -> None:
        """QToolBar gives its buttons Qt.NoFocus, so Tab skipped all of them (Fatti #52).
        TabFocus: Tab and Shift+Tab reach them, a click does not take focus from the canvas."""
        for button in toolbar.findChildren(QToolButton):
            button.setFocusPolicy(Qt.TabFocus)

    def _populate_recent_menu(self) -> None:
        # ponytail: guard only — logged once (2026-10-04 14:52, "QMenu already
        # deleted" here), most likely the macOS native menu bar firing
        # aboutToShow while the window was being torn down on quit; not
        # reproducible offscreen (no native menu bar there).
        if not shiboken6.isValid(self._recent_menu):
            return
        self._recent_menu.clear()
        recent = get_recent_files()
        for path in recent:
            action = self._recent_menu.addAction(path.name)
            action.setToolTip(str(path))
            action.setStatusTip(str(path))
            action.triggered.connect(lambda _checked=False, p=str(path): self._open_recent(p))
        if not recent:
            self._recent_menu.addAction("No recent files").setEnabled(False)
            return
        self._recent_menu.addSeparator()
        clear = self._recent_menu.addAction("Clear Recent")
        clear.triggered.connect(lambda: (clear_recent_files(), self._refresh_recent_files()))

    def _update_theme_action(self) -> None:
        manager = get_theme_manager()
        icon_name = "sun" if manager.is_dark else "moon"
        label = "Switch to Light Theme" if manager.is_dark else "Switch to Dark Theme"
        self.theme_action.setIcon(make_icon(icon_name, manager.palette.text))
        self.theme_action.setText(label)
        self.theme_action.setToolTip(label)
        self.theme_action.setStatusTip(label)

    def _refresh_action_icons(self) -> None:
        """Checkable actions (tools, guides, compare, proof) show the solid
        accent-colored icon while checked."""
        palette = get_theme_manager().palette
        for name, action in self._icon_actions.items():
            active = palette.accent if action.isCheckable() else None
            action.setIcon(make_icon(name, palette.text, active_color=active))

    def _on_theme_changed(self) -> None:
        self._refresh_action_icons()
        self._update_theme_action()
        self._preview.apply_palette()
