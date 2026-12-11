"""Main window — image preview + pipeline editor + parameter panel.

Wires the GUI features on top of the pure core: live preview (debounced),
undo/redo, JSON presets, batch export, drag-to-reorder steps, and drag & drop
to open an image.

This file holds the window's state (``__init__``) and composes its behavior
from one mixin per domain in ``ui/window/`` — build, menus, steps, file I/O,
layers, tools, history, preview.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QLabel, QMainWindow, QProgressDialog, QSizePolicy, QStatusBar

from glitcher import __version__, document_to_dict, Pipeline
from glitcher.canvas import Document, find_layer, with_layer
from ui import settings
from ui.elided_label import ElidedLabel
from ui.history import UndoStack
from ui.status_toast import StatusToast
from ui.theme import get_theme_manager
from ui.tools import CanvasTool, build_tools
from ui.workers import (
    BatchWorker,
    KeepCustomEffectWorker,
    PreviewWorker,
    SaveWorker,
    SurpriseWorker,
    ToolOpWorker,
)
from ui.window.build import WindowBuildMixin
from ui.window.clipboard import ClipboardMixin
from ui.window.docks import DocksMixin
from ui.window.menus import MenusMixin
from ui.window.steps import StepsMixin
from ui.window.file_io import FileIOMixin
from ui.window.layers import LayersMixin
from ui.window.tools import ToolsMixin
from ui.window.history import HistoryMixin
from ui.window.preview import PreviewMixin
from ui.window.settings import SettingsMixin
from ui.window.shortcuts import ShortcutsMixin
from ui.window.selection import SelectionMixin
from ui.window.explorer import ExplorerMixin

DEBOUNCE_MS = 80


class MainWindow(
    WindowBuildMixin,
    DocksMixin,
    MenusMixin,
    StepsMixin,
    FileIOMixin,
    LayersMixin,
    ToolsMixin,
    HistoryMixin,
    PreviewMixin,
    ShortcutsMixin,
    SettingsMixin,
    SelectionMixin,
    ExplorerMixin,
    ClipboardMixin,
    QMainWindow,
):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"Glitcher v{__version__}")
        self.resize(1280, 800)
        self.setAcceptDrops(True)

        # The open image is a single-layer Document (glitcher/canvas.py) —
        # see the _pipeline/_source properties below. `_pending_pipeline`
        # backs `_pipeline` before any image is loaded (no layer to hold it
        # yet), and carries over into the first layer once one is created.
        self._document: Document | None = None
        self._selected_layer_id: str | None = None
        self._pending_pipeline = Pipeline()
        self._surprise_base_len = 0  # steps already in the pipeline when Surprise me started
        # Every layer's pixels, by id, for the life of the session — never
        # pruned when a layer is removed (see ponytail note on _restore):
        # undo/redo can bring a deleted layer back and needs its source.
        self._layer_sources: dict[str, np.ndarray] = {}
        # Each layer's original file path, for "Save Project…" (Phase 6) —
        # a .glitchproj references layers by path, not embedded pixels.
        self._layer_paths: dict[str, Path] = {}
        self._preview_source: np.ndarray | None = None
        self._thumb_source: np.ndarray | None = None
        self._preview_caches_key: tuple | None = None  # (source array, max side) behind the two above
        self._selected_index: int | None = None
        self._history = UndoStack(settings.get("editing/history_limit"))
        self._restoring = False
        self._jumping_history = False
        self._jump_restored_structure = False  # a jump crossed a structural entry (see _jump_to_history)
        self._busy = 0  # operations holding the document (see _set_busy)
        self._history_label: str | None = None  # name for the next history entry

        self._preset_name: str | None = None
        self._saved_snapshot: dict[str, Any] | None = None
        self._dirty = False
        # Baseline for the "unsaved changes" guard on File > Open / Open
        # Project / Quit — updated whenever the *whole document* reaches a
        # state safe to discard (freshly loaded, or just saved to a
        # .glitchproj). Independent of `_saved_snapshot` above, which tracks
        # only the selected layer's pipeline against a *preset* file.
        self._saved_document_snapshot: dict[str, Any] = document_to_dict(Document())

        self._active_worker: SaveWorker | BatchWorker | KeepCustomEffectWorker | SurpriseWorker | None = None
        self._progress_dialog: QProgressDialog | None = None
        self._batch_requested_count = 0

        self._preview_worker: PreviewWorker | None = None
        self._preview_render_pending = False
        # True from the first push of the busy cursor in a render chain
        # until the chain fully settles — see _start_preview_render.
        self._preview_chain_active = False
        # Owned here (not per-worker) so it persists across every preview
        # render — see glitcher.canvas._transform_layer for the cache key;
        # stale entries for since-removed layers are harmless (never read
        # again), same tradeoff as _layer_sources below.
        self._layer_render_cache: dict = {}
        # "+ Add effect" menu thumbnails — recomputed only when the selected
        # layer's own image changes (see _ensure_effect_thumbnails), not on
        # every menu open.
        self._effect_thumb_cache: dict[str, Any] = {}
        self._effect_thumb_cache_key: int | None = None

        # Layer-move-tool drag state (see _on_layer_drag_started/_moved/_ended).
        # `_dragging_layer` also suppresses undo pushes mid-drag — one history
        # entry lands at mouse release, not on every move (D26 planning notes).
        self._dragging_layer = False
        self._previous_tool_action = None  # the tool Free Transform returns to
        self._drag_layer_id: str | None = None
        self._drag_origin_scene = None
        self._drag_origin_xy = (0, 0)

        # Canvas tools: generated from TOOL_SPECS (D61), instantiated once so
        # each keeps its own state (brush size, fill tolerance, ...).
        self._tools: dict[str, CanvasTool] = build_tools()
        self._active_tool: CanvasTool | None = None
        # Foreground/background color, RGB 0-255 — shared by every tool via
        # ToolContext; X swaps them (plan 4.4).
        self._foreground_color: tuple[int, int, int] = (255, 255, 255)
        self._background_color: tuple[int, int, int] = (0, 0, 0)
        self._last_rendered_array: np.ndarray | None = None  # for the Picker
        self._layer_thumbnails: dict[str, np.ndarray] = {}  # Stage 7.2 — Layers panel icons
        # Stage 7.4 — Compare renders a second, pipeline-less composite; it
        # needs its own per-layer cache, since the same layer id caches a
        # different render there than in the live one.
        self._clean_layer_render_cache: dict = {}
        self._proof_worker: ToolOpWorker | None = None  # Stage 7.5
        self._tool_worker: ToolOpWorker | None = None  # Fill's off-thread computation, if any

        # Stage 5 — Paint Mask mode: painting the selected step's mask
        # raster instead of layer pixels. `None` when not active.
        self._painting_mask_step_index: int | None = None
        self._paint_mask_button = None  # the current step panel's button, if any (for Esc)
        self._mask_paint_buffer = None  # QImage, the in-progress stroke
        self._mask_paint_last_point: tuple[float, float] | None = None

        # WP5 — pixel selection (document-sized uint8 raster, see glitcher/selection.py);
        # never part of the undo history (D63).
        self._selection: np.ndarray | None = None
        self._last_selection: np.ndarray | None = None  # for Select > Reselect

        # WP7 — image explorer (ui/window/explorer.py): service and page are created on first use.
        self._explorer_svc = None
        self._explorer_page = None
        self._explorer_return = None  # the central widget to go back to
        self._explorer_layer_ids: tuple[str, ...] | None = None
        self._explorer_pending = None  # (ImageItem, as_layer, layer ids at the start) while a download runs
        self._hidden_action_states: list = []  # (action, was enabled) while the explorer is up
        self._shortcut_guard = None  # ShortcutGuard while the explorer covers the canvas
        self._download_bar = None
        self._download_cancel = None
        self._featured_by_source: dict[str, list] = {}
        self._featured_items: dict[str, Any] = {}
        self._featured_requested: set[str] = set()
        self._featured_pixmaps: dict[str, Any] = {}

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(DEBOUNCE_MS)
        self._debounce.timeout.connect(self._render_preview)

        # Stage 7.3 — autosave/recovery.
        self._autosave_worker: ToolOpWorker | None = None
        self._autosave_timer = QTimer(self)
        self._autosave_timer.timeout.connect(self._autosave_tick)
        self._apply_autosave_settings()

        self._needs_default_dock_sizes = True
        self._project_path: Path | None = None  # the .glitchproj that File ▸ Save Project writes to
        self._explorer_dock_state = None  # saveState() taken while the explorer hides the docks
        self._hidden_panels_state = None  # saveState() taken by Tab (Hide Panels), to bring them back
        self._build_actions()
        self._build_shortcut_actions()
        self._build_clipboard_actions()
        self._build_selection_actions()
        self._build_settings_actions()
        self._build_explorer_actions()
        self._build_ui()
        self._build_explorer()
        self._build_menus()
        self._build_toolbar()
        self._install_shortcuts()
        self._install_selection()
        self._refresh_action_icons()
        self._restore_layout()
        get_theme_manager().changed.connect(self._on_theme_changed)
        self.setStatusBar(QStatusBar(self))
        self._toast = StatusToast(self)
        self.statusBar().addPermanentWidget(self._toast)
        self._tool_hint_label = QLabel("")
        self._tool_hint_label.setProperty("class", "muted-sm")
        self._tool_hint_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self._tool_hint_label.setTextFormat(Qt.PlainText)  # shows status messages: network titles (vincolo 11)
        # The hint text must not dictate the window's minimum width (it forced
        # 808 px — wider than a 1280 px screen at 200% interface scale); it
        # simply clips when the window is narrow.
        self._tool_hint_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.statusBar().addPermanentWidget(self._tool_hint_label, 1)
        self._cursor_label = QLabel("")
        self._cursor_label.setProperty("class", "muted-sm")
        self._cursor_label.setMinimumWidth(110)
        self._cursor_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self._cursor_label.setToolTip("Cursor position in document pixels")
        self.statusBar().addPermanentWidget(self._cursor_label)
        self._credit_label = ElidedLabel("")
        self._credit_label.setProperty("class", "muted-sm")
        self._credit_label.setMaximumWidth(480)  # empty label = zero width; full text is the tooltip
        self.statusBar().addPermanentWidget(self._credit_label)
        self._doc_info_label = QLabel("")
        self._doc_info_label.setProperty("class", "muted-sm")
        self._doc_info_label.setToolTip("Canvas size and layer count")
        self.statusBar().addPermanentWidget(self._doc_info_label)
        self.statusBar().addPermanentWidget(self._zoom_bar)
        self.statusBar().messageChanged.connect(lambda _text: self._update_tool_hint())
        self._preview.cursorMoved.connect(self._on_cursor_moved)
        self._update_tool_hint()
        self._preview.zoomChanged.connect(self._on_zoom_changed)
        self._preview.layerDragStarted.connect(self._on_layer_drag_started)
        self._preview.layerDragMoved.connect(self._on_layer_drag_moved)
        self._preview.layerDragEnded.connect(self._on_layer_drag_ended)
        self._preview.layerHovered.connect(self._on_layer_hovered)
        self._preview.cursorMoved.connect(self._on_tool_hover)
        self._preview.toolPressed.connect(self._on_tool_pressed)
        self._preview.toolMoved.connect(self._on_tool_moved)
        self._preview.toolReleased.connect(self._on_tool_released)

        self._history.reset(document_to_dict(Document()), "New")
        self._update_history_actions()
        self._update_step_buttons()
        self._update_layer_actions()
        self._central_stack.currentChanged.connect(self._sync_canvas_chrome)
        self._sync_canvas_chrome()
        self._update_title()

        self._palette_shortcut = QShortcut(QKeySequence("Ctrl+K"), self)
        self._palette_shortcut.activated.connect(self._open_command_palette)

        self._zoom_in_shortcuts = [
            QShortcut(QKeySequence("Ctrl+="), self),
            QShortcut(QKeySequence("Ctrl++"), self),
        ]
        for shortcut in self._zoom_in_shortcuts:
            shortcut.activated.connect(self._preview.zoom_in)
        self._zoom_out_shortcut = QShortcut(QKeySequence("Ctrl+-"), self)
        self._zoom_out_shortcut.activated.connect(self._preview.zoom_out)
        self._preview.holdCleanStarted.connect(self._on_hold_clean_started)
        self._zoom_fit_shortcut = QShortcut(QKeySequence("Ctrl+0"), self)
        self._zoom_fit_shortcut.activated.connect(self._preview.fit_animated)
        self._zoom_actual_shortcut = QShortcut(QKeySequence("Ctrl+1"), self)
        self._zoom_actual_shortcut.activated.connect(self._preview.actual_size)

        # Windows has no traffic-light control to leave fullscreen — Escape
        # is the fallback so starting maximized/fullscreen never traps you.
        self._escape_fullscreen_shortcut = QShortcut(QKeySequence("Esc"), self)
        self._escape_fullscreen_shortcut.activated.connect(self._on_escape_pressed)

        # Stage 4 canvas-tool conventions: X swaps fg/bg color, [ / ] resize
        # the brush (plan 4.3/4.4) — harmless no-ops when Brush isn't active.
        self._swap_colors_shortcut = QShortcut(QKeySequence("X"), self)
        self._swap_colors_shortcut.activated.connect(self._swap_colors)
        self._brush_smaller_shortcut = QShortcut(QKeySequence("["), self)
        self._brush_smaller_shortcut.activated.connect(lambda: self._resize_brush(-4))
        self._brush_larger_shortcut = QShortcut(QKeySequence("]"), self)
        self._brush_larger_shortcut.activated.connect(lambda: self._resize_brush(4))

        # Deferred to the next event-loop turn: by __init__ time the window
        # isn't shown yet (ui/app.py calls showMaximized() after
        # MainWindow() returns) — a modal dialog popping up in front of
        # nothing looks broken even though it works.
        QTimer.singleShot(0, self._offer_autosave_recovery)

    # The rest of this class was written against a single live `_pipeline`
    # (mutated in place) and a single `_source` array — these properties keep
    # that code working unchanged, redirecting reads/writes to the selected
    # layer of `self._document` (see D26/canvas.py). Only 7 call sites ever
    # assign `self._pipeline = ...`; everything else just reads/mutates the
    # object these getters return, which is the same live object the
    # document's layer holds — no copy involved.
    @property
    def _pipeline(self) -> Pipeline:
        if self._document is None or self._selected_layer_id is None:
            return self._pending_pipeline
        return find_layer(self._document, self._selected_layer_id).pipeline

    @_pipeline.setter
    def _pipeline(self, value: Pipeline) -> None:
        if self._document is None or self._selected_layer_id is None:
            self._pending_pipeline = value
            return
        self._document = with_layer(self._document, self._selected_layer_id, pipeline=value)

    @property
    def _source(self) -> np.ndarray | None:
        if self._document is None or self._selected_layer_id is None:
            return None
        return find_layer(self._document, self._selected_layer_id).source

    def _toggle_fullscreen(self) -> None:
        # Flip only the fullscreen bit: leaving fullscreen returns to the
        # previous state (maximized or normal) instead of always a small window.
        self.setWindowState(self.windowState() ^ Qt.WindowFullScreen)

    def _exit_fullscreen_if_active(self) -> None:
        if self.isFullScreen():
            self.setWindowState(self.windowState() & ~Qt.WindowFullScreen)

    def _on_escape_pressed(self) -> None:
        """Esc: Paint Mask mode first (Stage 5's own exit key), then
        fullscreen — never both, so it always does the one thing that
        matters most in the moment."""
        if self._explorer_active():
            self._close_explorer()
            return
        if self._painting_mask_step_index is not None:
            self._exit_paint_mask_mode()
            return
        if self._dispatch_tool_key(Qt.Key_Escape, Qt.NoModifier):  # e.g. Zoom cancels a drag
            return
        self._exit_fullscreen_if_active()
