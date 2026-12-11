"""Photoshop-style keyboard support: the actions that exist mainly as
shortcuts (layer stacking order, Image ▸ Adjustments, Tab to hide panels,
D for default colors, 1…0 for opacity, Shift+[ ] for hardness, Alt+click
to sample), plus the switchable keymap scheme (``ui/keymap.py``).

A mixin of :class:`ui.main_window.MainWindow` (see D55).
"""

from __future__ import annotations

from functools import partial

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QActionGroup, QKeySequence, QShortcut

from glitcher import PipelineStep, get_effect
from ui import settings
from ui.keymap import SCHEME_LABELS, keymap
from ui.tools import BrushTool

KEYMAP_SETTINGS_KEY = "ui/keymap"
DEFAULT_FOREGROUND = (255, 255, 255)
DEFAULT_BACKGROUND = (0, 0, 0)
HARDNESS_STEP = 0.25  # Photoshop's Shift+[ / ] step
# Image ▸ Adjustments: (action attribute, menu label, effect, values over its defaults)
ADJUSTMENTS = (
    ("levels_action", "Levels…", "levels", {}),
    ("hue_saturation_action", "Hue/Saturation…", "hue_saturation", {}),
    ("desaturate_action", "Desaturate", "hue_saturation", {"saturation": 0.0}),
    ("invert_action", "Invert", "solarize", {"threshold": 0}),
)


class ShortcutsMixin:
    def _build_shortcut_actions(self) -> None:
        """Called right after ``_build_actions`` — before the menus and the
        toolbar, which place these actions."""

        def action(attr: str, label: str, tip: str, slot) -> QAction:
            act = QAction(label, self)
            act.setStatusTip(tip)
            act.triggered.connect(slot)
            setattr(self, attr, act)
            return act

        action("save_project_as_action", "Save Project As…", "Save the project under a new name",
               self._on_save_project_as)
        action("free_transform_action", "Free Transform", "Move, scale and rotate the selected layer with a box",
               self._on_free_transform)
        action("default_colors_action", "Default Colors", "Reset foreground/background to white/black",
               self._default_colors)
        action("layer_forward_action", "Bring Forward", "Move the selected layer one step up",
               lambda: self._restack_selected_layer(1))
        action("layer_backward_action", "Send Backward", "Move the selected layer one step down",
               lambda: self._restack_selected_layer(-1))
        action("layer_to_front_action", "Bring to Front", "Move the selected layer to the top",
               lambda: self._restack_selected_layer(len(self._document.layers) if self._document else 0))
        action("layer_to_back_action", "Send to Back", "Move the selected layer to the bottom",
               lambda: self._restack_selected_layer(-len(self._document.layers) if self._document else 0))
        action("select_layer_above_action", "Select Layer Above", "Select the next layer up",
               lambda: self._select_adjacent_layer(1))
        action("select_layer_below_action", "Select Layer Below", "Select the next layer down",
               lambda: self._select_adjacent_layer(-1))
        for attr, label, effect_name, overrides in ADJUSTMENTS:
            action(attr, label, f"Add a {get_effect(effect_name).label} step to the selected layer",
                   partial(self._add_adjustment, effect_name, overrides))
        action("toggle_panels_action", "Hide Panels", "Hide or show every panel and the toolbar (Tab)",
               self._toggle_panels)

        self.keymap_action_group = QActionGroup(self)
        self.keymap_action_group.setExclusive(True)
        current = self._keymap_scheme()
        for scheme, label in SCHEME_LABELS.items():
            act = QAction(label, self, checkable=True)
            act.setData(scheme)
            act.setChecked(scheme == current)
            self.keymap_action_group.addAction(act)
        self.keymap_action_group.triggered.connect(lambda act: settings.manager().set(KEYMAP_SETTINGS_KEY, act.data()))

    def _install_shortcuts(self) -> None:
        """Called once menus/toolbar exist: makes menu-less actions live,
        adds the plain QShortcuts, applies the saved scheme."""
        for attr in ("default_colors_action", "select_layer_above_action", "select_layer_below_action"):
            self.addAction(getattr(self, attr))
        # Tab only while the canvas has focus — anywhere else it must keep
        # moving focus between fields.
        self.toggle_panels_action.setShortcutContext(Qt.WidgetWithChildrenShortcut)
        self.centralWidget().addAction(self.toggle_panels_action)
        self._preview.setFocusPolicy(Qt.StrongFocus)

        self._opacity_shortcuts = []
        for digit in range(10):
            shortcut = QShortcut(QKeySequence(str(digit)), self)
            shortcut.activated.connect(partial(self._on_opacity_key, (digit or 10) / 10))
            self._opacity_shortcuts.append(shortcut)
        self._hardness_shortcuts = []
        for keys, delta in ((("Shift+[", "{", "Shift+{"), -HARDNESS_STEP), (("Shift+]", "}", "Shift+}"), HARDNESS_STEP)):
            for key in keys:
                shortcut = QShortcut(QKeySequence(key), self)
                shortcut.activated.connect(partial(self._change_hardness, delta))
                self._hardness_shortcuts.append(shortcut)
        self._apply_keymap(self._keymap_scheme())

    # ------------------------------------------------------------- keymap

    def _keymap_scheme(self) -> str:
        return settings.get(KEYMAP_SETTINGS_KEY)

    def _apply_keymap(self, scheme: str) -> None:
        for attr, keys in keymap(scheme).items():
            act = getattr(self, attr)
            act.setShortcuts([QKeySequence(k) for k in keys])
            description = act.statusTip() or act.text().replace("&", "")
            shortcut = act.shortcut().toString(QKeySequence.NativeText)
            act.setToolTip(f"{description} ({shortcut})" if shortcut else description)
        for act in self.keymap_action_group.actions():
            act.setChecked(act.data() == scheme)

    # ----------------------------------------------------------- handlers

    def _default_colors(self) -> None:
        self._foreground_color, self._background_color = DEFAULT_FOREGROUND, DEFAULT_BACKGROUND
        self._update_color_swatch()

    def _brush_like_tool(self) -> BrushTool | None:
        return self._active_tool if isinstance(self._active_tool, BrushTool) else None

    def _on_opacity_key(self, fraction: float) -> None:
        """Photoshop's number keys: the paint tool's opacity while one is
        active, otherwise the selected layer's opacity."""
        tool = self._brush_like_tool()
        if tool is not None:
            tool.opacity = fraction
            self._update_tool_options_panel()
            self.statusBar().showMessage(f"{tool.label} opacity: {round(fraction * 100)}%")
            return
        if self._document is None or self._selected_layer_id is None:
            return
        self._on_layer_property_changed(self._selected_layer_id, {"opacity": fraction})
        self._refresh_layers_panel()
        self.statusBar().showMessage(f"Layer opacity: {round(fraction * 100)}%")

    def _change_hardness(self, delta: float) -> None:
        tool = self._brush_like_tool()
        if tool is None:
            return
        tool.hardness = max(0.0, min(1.0, tool.hardness + delta))
        self._update_tool_options_panel()
        self.statusBar().showMessage(f"{tool.label} hardness: {round(tool.hardness * 100)}%")

    def _selected_layer_index(self) -> int | None:
        layers = self._document.layers if self._document is not None else []
        return next((i for i, layer in enumerate(layers) if layer.id == self._selected_layer_id), None)

    def _restack_selected_layer(self, delta: int) -> None:
        if self._selected_layer_index() is not None:
            self._on_layer_move_requested(self._selected_layer_id, delta)

    def _select_adjacent_layer(self, delta: int) -> None:
        index = self._selected_layer_index()
        if index is None:
            return
        target = max(0, min(len(self._document.layers) - 1, index + delta))
        if target != index:
            self._select_layer(self._document.layers[target].id)

    def _add_adjustment(self, effect_name: str, overrides: dict) -> None:
        """Image ▸ Adjustments: a regular pipeline step (non-destructive,
        editable afterwards), preset to what the Photoshop command does."""
        if self._document is None or not self._document.layers:
            self.statusBar().showMessage("Open an image first")
            return
        effect = get_effect(effect_name)()
        self._append_step(PipelineStep(effect=effect, values={**effect.default_values(), **overrides}))

    def _toggle_panels(self) -> None:
        """Tab: hide every panel and the toolbar, then bring them back
        exactly as they were. Showing docks one by one let QMainWindow
        re-split the column with different proportions (Mood ended up
        squeezed), so the whole window state is saved and restored instead."""
        if self._hidden_panels_state is not None:
            self.restoreState(self._hidden_panels_state)
            self._hidden_panels_state = None
            self.toggle_panels_action.setText("Hide Panels")
            return
        self._hidden_panels_state = self.saveState()
        for widget in (*self._docks, self._toolbar, self._tools_toolbar):
            widget.hide()
        self.toggle_panels_action.setText("Show Panels")
