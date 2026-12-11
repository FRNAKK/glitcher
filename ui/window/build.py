"""Building the main window: actions, docks, sidebar sections (dock layout: ``docks.py``).

A mixin of :class:`ui.main_window.MainWindow` — split out of that file
verbatim (2026-10-04); it reads and writes the window's own state via
``self``.
"""

from __future__ import annotations

import random

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QPushButton,
    QSlider,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ui.collapsible_section import CollapsibleSection
from ui.current_stack import CurrentPageStack
from ui.custom_effects_panel import CustomEffectsPanel
from ui.history_panel import HistoryPanel
from ui.icons import IconButton, make_icon
from ui.layers_panel import LayersPanel
from ui.mood_combo import MoodCombo
from ui.param_widgets import EmptyPanel, PlaceholderList
from ui.preview import MAX_ZOOM, MIN_ZOOM, PreviewLabel
from ui.recent_files import get_recent_files
from ui.theme import get_theme_manager
from ui.theme_tokens import SPACE_SM, SPACE_XS
from ui.value_slider import ValueSlider
from ui.welcome_panel import WelcomePanel
from ui.window.constants import EMPTY_PANEL_TEXT, SEED_MAX, THUMB_ICON_SIZE

STEPS_PLACEHOLDER = "No effects yet\n\n+ Add effect, or Generate in the Mood panel"

ZOOM_SLIDER_WIDTH = 120


class WindowBuildMixin:

    # ------------------------------------------------------------------ build

    def _build_actions(self) -> None:
        text_color = get_theme_manager().palette.text

        self.open_action = QAction(make_icon("open", text_color), "Open Image…", self)
        self.open_action.triggered.connect(self._on_open)

        self.sample_action = QAction("Try an Example", self)
        self.sample_action.setStatusTip("Open a built-in example image")
        self.sample_action.triggered.connect(self._open_sample)

        self.add_layer_action = QAction("Add Layer(s)…", self)
        self.add_layer_action.triggered.connect(self._on_layer_add_requested)

        self.save_action = QAction(make_icon("save", text_color), "Export Image…", self)
        self.save_action.triggered.connect(self._on_save)

        self.load_preset_action = QAction("Load Preset…", self)
        self.load_preset_action.triggered.connect(self._on_load_preset)

        self.save_preset_action = QAction("Save Preset…", self)
        self.save_preset_action.triggered.connect(self._on_save_preset)

        self.export_recipe_text_action = QAction("Export Recipe as Text…", self)
        self.export_recipe_text_action.triggered.connect(self._on_export_recipe_text)

        self.open_project_action = QAction("Open Project…", self)
        self.open_project_action.triggered.connect(self._on_open_project)

        self.save_project_action = QAction(make_icon("save_project", text_color), "Save Project", self)
        self.save_project_action.triggered.connect(self._on_save_project)

        self.animate_action = QAction(make_icon("animate", text_color), "Export Animation…", self)
        self.animate_action.triggered.connect(self._on_export_animation)

        self.batch_action = QAction(make_icon("batch", text_color), "Batch Export…", self)
        self.batch_action.triggered.connect(self._on_batch_export)

        self.canvas_size_action = QAction("Canvas Size…", self)
        self.canvas_size_action.triggered.connect(self._on_canvas_size)

        self.fit_canvas_action = QAction("Fit Canvas to Layers", self)
        self.fit_canvas_action.triggered.connect(self._on_fit_canvas_to_layers)

        self.duplicate_layer_action = QAction("Duplicate Layer", self)
        self.duplicate_layer_action.triggered.connect(self._on_duplicate_layer)

        self.merge_down_action = QAction("Merge Down", self)
        self.merge_down_action.triggered.connect(self._on_merge_down)

        self.flatten_action = QAction("Flatten Image", self)
        self.flatten_action.triggered.connect(self._on_flatten)

        self.flip_h_action = QAction("Flip Layer Horizontally", self)
        self.flip_h_action.triggered.connect(lambda: self._on_flip_layer(True))

        self.flip_v_action = QAction("Flip Layer Vertically", self)
        self.flip_v_action.triggered.connect(lambda: self._on_flip_layer(False))

        self.keep_action = QAction(make_icon("save_recipe", text_color), "Save as Custom Effect", self)
        self.keep_action.triggered.connect(self._on_keep_custom_effect)

        self.undo_action = QAction(make_icon("undo", text_color), "Undo", self)
        self.undo_action.triggered.connect(self._undo)

        self.redo_action = QAction(make_icon("redo", text_color), "Redo", self)
        self.redo_action.triggered.connect(self._redo)

        self.reset_action = QAction(make_icon("reset", text_color), "Reset Pipeline", self)
        self.reset_action.triggered.connect(self._reset_pipeline)

        self.theme_action = QAction(self)
        self.theme_action.triggered.connect(lambda: get_theme_manager().toggle())

        self.fullscreen_action = QAction("Toggle Fullscreen", self)
        self.fullscreen_action.triggered.connect(self._toggle_fullscreen)

        self.show_guides_action = QAction(make_icon("guides", text_color), "Show Guides", self)
        self.show_guides_action.setCheckable(True)
        self.show_guides_action.setChecked(True)
        self.show_guides_action.toggled.connect(self._on_show_guides_toggled)

        self.reset_layout_action = QAction("Reset Layout", self)
        self.reset_layout_action.triggered.connect(self._on_reset_layout)

        # Canvas-group placeholders (plan 2.2's toolbar layout) whose actual
        # behavior lands in Stage 7.4/7.5 — present now, disabled until then,
        # rather than reshuffling the toolbar again later.
        self.compare_action = QAction(make_icon("compare", text_color), "Compare", self)
        self.compare_action.setCheckable(True)
        self.compare_action.toggled.connect(self._on_compare_toggled)

        self.proof_action = QAction(make_icon("proof", text_color), "Proof", self)
        self.proof_action.setCheckable(True)
        self.proof_action.toggled.connect(self._on_proof_toggled)

        self.quit_action = QAction("Quit", self)
        self.quit_action.triggered.connect(self.close)

        # ---------------------------------------------------------- tools
        # Generated from ui/tools/__init__.py:TOOL_SPECS (D61) — see
        # ToolsMixin._build_tool_actions. Fills `self._icon_actions` first.
        self._build_tool_actions()

        self.new_empty_layer_action = QAction("New Empty Layer", self)
        self.new_empty_layer_action.triggered.connect(self._on_new_empty_layer)

        # ---------------------------------------------------------- create
        # Toolbar-level equivalents of the sidebar's "+ Add effect"/
        # Generate/Surprise me buttons (plan 2.2's "Crea" group) — the
        # sidebar buttons stay too (Stage 3 turns that sidebar into docks).
        self.add_effect_action = QAction(make_icon("add", text_color), "Add Effect…", self)
        self.add_effect_action.triggered.connect(self._open_add_menu_from_toolbar)

        self.generate_action = QAction(make_icon("dice", text_color), "Generate Pipeline", self)
        self.generate_action.triggered.connect(self._on_generate_pipeline)

        self.surprise_action = QAction(make_icon("surprise", text_color), "Surprise Me", self)
        self.surprise_action.triggered.connect(self._on_surprise_me)

        self._icon_actions.update({
            "open": self.open_action,
            "save": self.save_action,
            "save_project": self.save_project_action,
            "animate": self.animate_action,
            "batch": self.batch_action,
            "save_recipe": self.keep_action,
            "undo": self.undo_action,
            "redo": self.redo_action,
            "reset": self.reset_action,
            "guides": self.show_guides_action,
            "compare": self.compare_action,
            "proof": self.proof_action,
            "add": self.add_effect_action,
            "dice": self.generate_action,
            "surprise": self.surprise_action,
        })
        self._update_theme_action()
        self._finalize_action_tips()

    def _finalize_action_tips(self) -> None:
        """Every QAction gets a tooltip ("description (shortcut)") and a
        statusTip (just the description, shown in the status bar on hover) —
        plan 2.2's "hint everywhere" requirement, checked mechanically by a
        Stage 2 verification script so a future action can't be forgotten."""
        descriptions = {
            self.open_action: "Open an image",
            self.add_layer_action: "Add one or more images as new layers",
            self.save_action: "Render and save the composited image",
            self.load_preset_action: "Load a saved effect pipeline",
            self.save_preset_action: "Save the current pipeline as a reusable preset",
            self.export_recipe_text_action: "Export the current pipeline as a readable text recipe",
            self.open_project_action: "Open a .glitchproj project",
            self.save_project_action: "Save the whole layered document as a .glitchproj project",
            self.animate_action: "Export an animated GIF/WebP or a numbered PNG sequence",
            self.batch_action: "Apply the pipeline to every image in a folder",
            self.canvas_size_action: "Resize the canvas",
            self.fit_canvas_action: "Resize the canvas to fit every layer",
            self.duplicate_layer_action: "Duplicate the selected layer",
            self.merge_down_action: "Merge the selected layer into the one below it",
            self.flatten_action: "Collapse every layer into one",
            self.flip_h_action: "Flip the selected layer horizontally",
            self.flip_v_action: "Flip the selected layer vertically",
            self.keep_action: "Save the current pipeline as a reusable custom effect",
            self.undo_action: "Undo the last change",
            self.redo_action: "Redo the last undone change",
            self.reset_action: "Clear every effect from the pipeline",
            self.fullscreen_action: "Toggle fullscreen",
            self.show_guides_action: "Toggle the mask/layer overlays on the canvas",
            self.reset_layout_action: "Restore the default panel and toolbar layout",
            self.quit_action: "Quit Glitcher",
            self.add_effect_action: "Add an effect to the selected layer's pipeline",
            self.generate_action: "Generate a random pipeline from the selected mood",
            self.surprise_action: "Add new effects: render several variants and pick one",
            self.compare_action: "Compare before/after — drag the divider on the canvas",
            self.proof_action: "Proof the visible area at full resolution (what export will look like)",
            self.new_empty_layer_action: "Add a new transparent layer, sized to the canvas",
        }
        for action, description in descriptions.items():
            shortcut = action.shortcut().toString()
            action.setToolTip(f"{description} ({shortcut})" if shortcut else description)
            action.setStatusTip(description)

    def _build_ui(self) -> None:
        """Stage 3 of the pro-UI-tools plan: the 5 sidebar sections (+ a new
        Tool Options dock, Stage 4) become real `QDockWidget`s instead of
        `CollapsibleSection`s in a fixed `QSplitter` — draggable, closable,
        tabbable, floatable, with a "View > Panels" checklist and a "View >
        Reset Layout" escape hatch (see plan risk #1: this is the change most
        likely to break something invisible to the test suite)."""
        self._param_host = QWidget()
        self._param_host_layout = QVBoxLayout(self._param_host)
        self._param_host_layout.setContentsMargins(0, 0, 0, 0)
        self._param_host_layout.addWidget(EmptyPanel(EMPTY_PANEL_TEXT))

        self._tool_options_host = QWidget()
        self._tool_options_host_layout = QVBoxLayout(self._tool_options_host)
        self._tool_options_host_layout.setContentsMargins(0, 0, 0, 0)
        self._tool_options_host_layout.addWidget(
            EmptyPanel("Pick a tool in the toolbar to see its options here.")
        )

        self._layers_dock = self._make_dock(
            "layersDock",
            "Layers",
            self._build_layers_section(),
            "Every image or layer in this document, bottom to top — select one to edit its own "
            "effects, position, and blend mode.",
            footer=self._layers_panel.button_bar,
        )
        self._steps_dock = self._make_dock(
            "stepsDock",
            "Effects",
            self._build_steps_section(),
            "The selected layer's effect pipeline, applied top to bottom — add, reorder, lock, "
            "or randomize each step.",
            footer=self._steps_footer,
        )
        self._parameters_dock = self._make_dock(
            "parametersDock",
            "Parameters",
            self._param_host,
            "Controls for the selected step's effect, plus its Mix & Mask — how strongly it "
            "blends back and where on the image it applies.",
        )
        self._tool_options_dock = self._make_dock(
            "toolOptionsDock",
            "Tool Options",
            self._tool_options_host,
            "Settings for whichever tool is active in the toolbar above — Brush size, Fill "
            "tolerance, and so on.",
        )
        self._history_panel = HistoryPanel()
        self._history_panel.jumpRequested.connect(self._jump_to_history)
        self._history_dock = self._make_dock(
            "historyDock",
            "History",
            self._history_panel,
            "Every undoable step of this document, oldest first — click one to jump back (or "
            "forward) to that state; a new edit discards the grayed-out redo steps.",
        )
        self._mood_dock = self._make_dock(
            "moodDock",
            "Mood",
            self._build_mood_section(),
            "Generate a whole pipeline at once from a curated style and a seed — reroll "
            "individual unlocked steps, or share the recipe as text.",
        )
        self._custom_effects_dock = self._make_dock(
            "customEffectsDock",
            "Custom Effects",
            self._build_custom_effects_section(),
            "Save a pipeline (or part of one) as a reusable named effect, and insert it into "
            "any layer's pipeline later.",
        )
        self._docks = [
            self._layers_dock,
            self._steps_dock,
            self._parameters_dock,
            self._tool_options_dock,
            self._history_dock,
            self._mood_dock,
            self._custom_effects_dock,
        ]
        for dock in self._docks:
            self.addDockWidget(Qt.LeftDockWidgetArea, dock)  # placeholder area; real layout below
        self._connect_dock_title_sync()

        self._preview = PreviewLabel()
        self._preview.setObjectName("previewCanvas")
        self._preview.setToolTip(
            "Scroll or Ctrl+/Ctrl- to zoom · drag to pan\n"
            "Double-click or Ctrl+0 to fit · Ctrl+1 for 100%\n"
            "Hold \\ to compare with the original"
        )

        central = QWidget()
        central_layout = QVBoxLayout(central)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(0)
        self._welcome = WelcomePanel()
        self._welcome.openImageRequested.connect(self._on_open)
        self._welcome.sampleRequested.connect(self._open_sample)
        self._welcome.openProjectRequested.connect(self._on_open_project)
        self._welcome.recentRequested.connect(self._open_recent)
        self._welcome.set_recent(get_recent_files())
        self._central_stack = CurrentPageStack()
        self._central_stack.setObjectName("centralStack")  # a guided-tour target (ui/tour.py)
        self._central_stack.addWidget(self._welcome)
        self._central_stack.addWidget(self._preview)
        central_layout.addWidget(self._central_stack, 1)
        self._zoom_bar = self._build_zoom_bar()
        self.setCentralWidget(central)
        self.setDockOptions(self.dockOptions() | QMainWindow.AnimatedDocks)
        self.setTabPosition(Qt.AllDockWidgetAreas, QTabWidget.North)

        self._apply_default_dock_layout()

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if not self._confirm_discard_document("quitting"):
            event.ignore()
            return
        self._save_layout()
        self._discard_autosave()  # a clean exit needs no recovery next time (plan 7.3)
        if self._preview_chain_active:
            QApplication.restoreOverrideCursor()
        super().closeEvent(event)

    def _build_steps_section(self) -> QWidget:
        section = QWidget()
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self._add_button = QPushButton("+ Add effect")
        self._add_button.setProperty("class", "primary")
        self._add_button.setCursor(Qt.PointingHandCursor)
        self._add_button.clicked.connect(self._open_add_menu)
        layout.addWidget(self._add_button)

        self._step_list = PlaceholderList(STEPS_PLACEHOLDER)
        self._step_list.setAccessibleName("Pipeline steps")
        self._step_list.setIconSize(QSize(THUMB_ICON_SIZE, THUMB_ICON_SIZE))
        self._step_list.itemSelectionChanged.connect(self._on_selection_changed)
        self._step_list.itemChanged.connect(self._on_item_check)
        self._step_list.setSelectionMode(QListWidget.SingleSelection)
        self._step_list.setDragDropMode(QAbstractItemView.InternalMove)
        self._step_list.setDefaultDropAction(Qt.MoveAction)
        self._step_list.model().rowsMoved.connect(self._on_rows_moved)
        layout.addWidget(self._step_list, 1)
        delete_shortcut = QShortcut(QKeySequence.Delete, self._step_list)
        delete_shortcut.setContext(Qt.WidgetShortcut)
        delete_shortcut.activated.connect(self._remove_selected)
        backspace_shortcut = QShortcut(QKeySequence(Qt.Key_Backspace), self._step_list)
        backspace_shortcut.setContext(Qt.WidgetShortcut)
        backspace_shortcut.activated.connect(self._remove_selected)

        # Hint + buttons: the dock's footer, below its scroll area (see _make_dock). Inside it the
        # word-wrapped hint gave the content a height-for-width, which QScrollArea honours at the
        # preferred height (307px) instead of shrinking the list: the row scrolled out at 1280x600.
        self._steps_footer = QWidget()
        footer = QVBoxLayout(self._steps_footer)
        footer.setContentsMargins(0, 0, 0, 0)
        footer.setSpacing(8)
        hint = QLabel("Drag to reorder · uncheck to bypass")
        hint.setProperty("class", "muted-sm")
        hint.setWordWrap(True)
        footer.addWidget(hint)

        row = QHBoxLayout()
        row.setSpacing(4)
        self._up_button = IconButton("arrow_up", "Move the selected step up")
        self._down_button = IconButton("arrow_down", "Move the selected step down")
        self._duplicate_button = IconButton("duplicate", "Duplicate the selected step")
        self._randomize_button = IconButton("dice", "Randomize this effect's parameters")
        self._lock_button = IconButton("lock", "Lock — keep this step's values when rerolling")
        self._lock_button.setCheckable(True)
        self._remove_button = IconButton("trash", "Remove the selected step (Delete)")
        self._remove_button.setProperty("class", "danger")
        self._up_button.clicked.connect(lambda: self._move_selected(-1))
        self._down_button.clicked.connect(lambda: self._move_selected(1))
        self._duplicate_button.clicked.connect(self._duplicate_selected)
        self._randomize_button.clicked.connect(self._randomize_selected)
        self._lock_button.toggled.connect(self._toggle_lock_selected)
        self._remove_button.clicked.connect(self._remove_selected)
        for button in (
            self._up_button,
            self._down_button,
            self._duplicate_button,
            self._randomize_button,
            self._lock_button,
        ):
            row.addWidget(button)
        row.addStretch(1)
        row.addWidget(self._remove_button)
        footer.addLayout(row)

        return section

    def _build_zoom_bar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("zoomBar")
        bar.setAttribute(Qt.WA_StyledBackground, True)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(8, 0, 4, 0)
        layout.setSpacing(4)

        self._zoom_out_button = QPushButton("−")
        self._zoom_out_button.setProperty("class", "ghost")
        self._zoom_out_button.setCursor(Qt.PointingHandCursor)
        self._zoom_out_button.setFixedWidth(28)
        self._zoom_out_button.setToolTip("Zoom out (Ctrl+-)")
        self._zoom_out_button.clicked.connect(self._preview.zoom_out)

        self._zoom_slider = QSlider(Qt.Horizontal)
        self._zoom_slider.setRange(int(MIN_ZOOM * 100), int(MAX_ZOOM * 100))
        self._zoom_slider.setValue(100)
        self._zoom_slider.setFixedWidth(ZOOM_SLIDER_WIDTH)
        self._zoom_slider.valueChanged.connect(self._on_zoom_slider_changed)

        self._zoom_in_button = QPushButton("+")
        self._zoom_in_button.setProperty("class", "ghost")
        self._zoom_in_button.setCursor(Qt.PointingHandCursor)
        self._zoom_in_button.setFixedWidth(28)
        self._zoom_in_button.setToolTip("Zoom in (Ctrl++)")
        self._zoom_in_button.clicked.connect(self._preview.zoom_in)

        self._zoom_percent_label = QLabel("—")
        self._zoom_percent_label.setFixedWidth(48)
        self._zoom_percent_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        self._fit_button = QPushButton("Fit")
        self._fit_button.setProperty("class", "ghost")
        self._fit_button.setCursor(Qt.PointingHandCursor)
        self._fit_button.setToolTip("Fit to window (Ctrl+0, or double-click the preview)")
        self._fit_button.clicked.connect(self._preview.fit_animated)

        self._actual_size_button = QPushButton("1:1")
        self._actual_size_button.setProperty("class", "ghost")
        self._actual_size_button.setCursor(Qt.PointingHandCursor)
        self._actual_size_button.setToolTip("Actual size (Ctrl+1)")
        self._actual_size_button.clicked.connect(self._preview.actual_size)

        # Move used to be a checkable button here; it's now the Move tool
        # action in the main toolbar's exclusive tool group (plan 2.2), and
        # Guides moved to the toolbar's Canvas group + View menu.

        layout.addWidget(self._zoom_out_button)
        layout.addWidget(self._zoom_slider)
        layout.addWidget(self._zoom_in_button)
        layout.addWidget(self._zoom_percent_label)
        layout.addWidget(self._fit_button)
        layout.addWidget(self._actual_size_button)
        return bar

    def _build_mood_section(self) -> QWidget:
        """The everyday part first — pick a style, Generate or Surprise me — and the fine
        controls (seed, intensity, reroll, recipe, editing moods) folded under "More options"
        (progressive disclosure, 2026-12 friendlier-UI pass)."""
        group = QWidget()
        layout = QVBoxLayout(group)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACE_SM)

        intro = QLabel("Pick a style and let Glitcher build the effects for you.")
        intro.setProperty("class", "muted")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self._mood_combo = MoodCombo()
        self._mood_combo.setAccessibleName("Mood")
        layout.addWidget(self._mood_combo)

        action_row = QHBoxLayout()
        action_row.setSpacing(SPACE_SM)
        self._generate_button = QPushButton("Generate")
        self._generate_button.setProperty("class", "primary")
        self._generate_button.setCursor(Qt.PointingHandCursor)
        self._generate_button.setToolTip("Build a whole set of effects from this style")
        self._generate_button.clicked.connect(self._on_generate_pipeline)
        self._surprise_button = QPushButton("Surprise me")
        self._surprise_button.setCursor(Qt.PointingHandCursor)
        self._surprise_button.setToolTip("Add new effects: render several variants and pick one")
        self._surprise_button.clicked.connect(self._on_surprise_me)
        action_row.addWidget(self._generate_button, 1)
        action_row.addWidget(self._surprise_button, 1)
        layout.addLayout(action_row)

        more = QWidget()
        more_layout = QVBoxLayout(more)
        more_layout.setContentsMargins(0, 0, 0, 0)
        more_layout.setSpacing(SPACE_SM)

        mood_row = QHBoxLayout()
        mood_row.setSpacing(SPACE_XS)
        self._mood_new_button = IconButton("add", "New mood")
        self._mood_new_button.clicked.connect(self._on_new_mood)
        self._mood_edit_button = IconButton("settings", "Edit mood (a built-in one opens as a copy)")
        self._mood_edit_button.clicked.connect(self._on_edit_mood)
        self._mood_dup_button = IconButton("duplicate", "Duplicate mood")
        self._mood_dup_button.clicked.connect(self._on_duplicate_mood)
        self._mood_delete_button = IconButton("trash", "Delete mood")
        self._mood_delete_button.clicked.connect(self._on_delete_mood)
        mood_label = QLabel("Your moods:")
        mood_label.setProperty("class", "muted")
        mood_row.addWidget(mood_label)
        mood_row.addStretch(1)
        for button in (
            self._mood_new_button, self._mood_edit_button,
            self._mood_dup_button, self._mood_delete_button,
        ):
            mood_row.addWidget(button)
        self._mood_combo.currentIndexChanged.connect(self._update_mood_buttons)
        self._update_mood_buttons()
        more_layout.addLayout(mood_row)

        seed_row = QHBoxLayout()
        seed_row.setSpacing(SPACE_SM)
        self._seed_spin = ValueSlider(
            0, SEED_MAX, random.randint(0, SEED_MAX), integer=True, default=0, label="Seed"
        )
        self._seed_spin.setToolTip("Seed: the same mood + seed always gives the same pipeline")
        self._new_seed_button = IconButton("dice", "Pick a new random seed")
        self._new_seed_button.clicked.connect(self._on_new_seed)
        seed_row.addWidget(QLabel("Seed:"))
        seed_row.addWidget(self._seed_spin, 1)
        seed_row.addWidget(self._new_seed_button)
        more_layout.addLayout(seed_row)

        intensity_row = QHBoxLayout()
        intensity_row.setSpacing(SPACE_SM)
        self._intensity_slider = ValueSlider(0, 100, 50, integer=True, default=50, suffix="%", label="Mood intensity")
        self._intensity_slider.setToolTip("How strong the generated parameters are")
        self._intensity_slider.setEnabled(False)
        self._intensity_auto = QCheckBox("Auto")
        self._intensity_auto.setChecked(True)
        self._intensity_auto.setToolTip("Auto: use the mood's own intensity range")
        self._intensity_auto.toggled.connect(
            lambda auto: self._intensity_slider.setEnabled(not auto)
        )
        intensity_row.addWidget(QLabel("Intensity:"))
        intensity_row.addWidget(self._intensity_slider, 1)
        intensity_row.addWidget(self._intensity_auto)
        more_layout.addLayout(intensity_row)

        self._reroll_button = QPushButton("Reroll unlocked steps")
        self._reroll_button.setToolTip("Randomize unlocked steps, keep locked ones as-is")
        self._reroll_button.clicked.connect(self._reroll_unlocked)
        more_layout.addWidget(self._reroll_button)

        recipe_row = QHBoxLayout()
        recipe_row.setSpacing(SPACE_SM)
        self._recipe_edit = QLineEdit()
        self._recipe_edit.setPlaceholderText("mood_id:seed")
        self._recipe_edit.setToolTip(
            "Shows the last generated recipe — edit and press Enter to load\n"
            "one, or Copy to share it."
        )
        self._recipe_edit.returnPressed.connect(self._on_recipe_submitted)
        self._copy_recipe_button = QPushButton("Copy")
        self._copy_recipe_button.setProperty("class", "ghost")
        self._copy_recipe_button.setCursor(Qt.PointingHandCursor)
        self._copy_recipe_button.clicked.connect(self._on_copy_recipe)
        recipe_row.addWidget(QLabel("Recipe:"))
        recipe_row.addWidget(self._recipe_edit, 1)
        recipe_row.addWidget(self._copy_recipe_button)
        more_layout.addLayout(recipe_row)

        self._mood_more = CollapsibleSection("More options", more)
        self._mood_more.set_expanded(False)
        layout.addWidget(self._mood_more)
        layout.addStretch(1)

        return group

    def _build_layers_section(self) -> QWidget:
        group = QWidget()
        layout = QVBoxLayout(group)
        layout.setContentsMargins(0, 0, 0, 0)
        self._layers_panel = LayersPanel()
        self._layers_panel.addRequested.connect(self._on_layer_add_requested)
        self._layers_panel.selected.connect(self._on_layer_selected)
        self._layers_panel.removeRequested.connect(self._on_layer_remove_requested)
        self._layers_panel.moveRequested.connect(self._on_layer_move_requested)
        self._layers_panel.renameRequested.connect(self._on_layer_renamed)
        self._layers_panel.editTextRequested.connect(self._on_edit_text_layer)
        self._layers_panel.visibilityToggled.connect(self._on_layer_visibility_toggled)
        self._layers_panel.propertyChanged.connect(self._on_layer_property_changed)
        layout.addWidget(self._layers_panel)
        return group

    def _build_custom_effects_section(self) -> QWidget:
        group = QWidget()
        layout = QVBoxLayout(group)
        layout.setContentsMargins(0, 0, 0, 0)
        self._custom_effects_panel = CustomEffectsPanel()
        self._custom_effects_panel.createRequested.connect(self._open_custom_effect_editor)
        self._custom_effects_panel.insertRequested.connect(self._on_insert_custom_effect)
        layout.addWidget(self._custom_effects_panel)
        return group
