"""Preview widget — zoomable, pannable view of a numpy RGBA array.

Fits new images to the viewport by default; scrolling zooms (centered under
the cursor) and switches to manual zoom, click-drag pans, and a double-click
refits. :attr:`zoomChanged` reports the current zoom as a percentage so the
host window can show it in the status bar.
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsView,
    QSizePolicy,
    QWidget,
)

from ui import settings
from ui.busy_indicator import BusyIndicator
from ui.image_qt import array_to_qimage
from ui.preview_overlays import PreviewOverlaysMixin
from ui.theme import get_theme_manager
from ui.zoom_math import MAX_ZOOM, MIN_ZOOM, clamped_zoom_target, zoom_at_progress, zoom_for_rect

ZOOM_STEP = 1.15
ZOOM_ANIM_MS = 120  # Fit / 1:1 / Ctrl+= / Ctrl+-; the wheel stays immediate
EMPTY_TEXT = "Open an image to begin"
# Stage 6 ("hint everywhere"): the blank canvas walks a new artist through
# the whole workflow, not just "open an image" — the three steps that get
# from nothing to a saved glitch.
_EMPTY_STEPS = (
    "1.  Open an image (File ▸ Open, or drag one in)",
    "2.  Add an effect (+ Add effect, or Ctrl+K)",
    "3.  Export your result (File ▸ Export Image…)",
)

class PreviewLabel(PreviewOverlaysMixin, QGraphicsView):
    zoomChanged = Signal(int)  # percent, e.g. 137
    holdCleanStarted = Signal()  # hold-to-see-clean key went down (render the clean image)

    # Layer-move-tool drag events, in *scene* coordinates (the composited
    # preview pixmap's own pixel space — i.e. document coordinates scaled by
    # whatever `scale` main_window last rendered at, not the view's zoom).
    layerDragStarted = Signal(object)  # QPointF
    layerDragMoved = Signal(object)  # QPointF
    layerDragEnded = Signal()

    # Mouse moved while the Move tool is active and no drag is in progress —
    # `None` when the cursor left the view. Scene coordinates, same
    # convention as the drag signals above (Stage 1.3: "layer under cursor").
    layerHovered = Signal(object)
    # Any tool: the cursor's scene position while over an image (None on
    # leave) — drives the status bar's pixel-coordinate readout.
    cursorMoved = Signal(object)

    # A paint tool (Brush/Fill/Picker/Text, Stage 4) is active — raw press/
    # move/release in scene coordinates, forwarded as-is; MainWindow divides
    # by the preview scale and hands the result to the active CanvasTool.
    toolPressed = Signal(object)  # QPointF
    toolMoved = Signal(object)  # QPointF
    toolReleased = Signal(object)  # QPointF

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(320, 240)
        self.setBackgroundBrush(QColor(get_theme_manager().palette.bg))
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorViewCenter)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setFocusPolicy(Qt.StrongFocus)  # so this view (not just the window) gets Space
        # Panning is drag/Space-drag and zoom is the wheel, so scrollbars are
        # pure chrome — hidden (they still drive the view internally).
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMouseTracking(True)  # so mouseMoveEvent fires with no button held (hover, Stage 1.3)

        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self._pixmap_item = QGraphicsPixmapItem()
        self._scene.addItem(self._pixmap_item)

        self._has_image = False
        self._fit_mode = True
        self._zoom = 1.0
        # "pan" (default) | "move" | "paint" — Stage 4 generalizes the old
        # move/pan-only boolean into a 3-way mode so Brush/Fill/Picker/Text
        # can also claim the mouse instead of ScrollHandDrag panning it away.
        self._tool_mode = "pan"
        self._paint_cursor = Qt.CrossCursor
        self._space_held = False
        self._dragging_layer = False

        # Stage 1 — canvas hints/overlays. All geometry here is in *scene*
        # coordinates (document pixels × the scale main_window last rendered
        # at) — the caller (MainWindow) does that scaling, this widget just
        # draws what it's given (see plan section 1.1).
        self._overlays_visible = True
        self._layer_outline: QRectF | None = None
        self._layer_outline_active = True
        self._hover_outline: QRectF | None = None
        self._mask_overlay: dict | None = None
        self._layer_name: str | None = None
        self._drag_badge: str | None = None
        self._drag_badge_pos: QPointF | None = None
        self._paint_preview: QImage | None = None
        self._paint_preview_rect: QRectF | None = None
        # WP3: the active CanvasTool's overlay, `fn(painter, zoom)` in scene
        # coordinates (see ui/tools/base.py), and the modifiers of the latest
        # mouse event (what ToolContext.modifiers() reports).
        self._tool_overlay = None
        self._tool_double_click_handler = None  # fn(scene_pos) -> bool
        self._selection_overlay = None
        self._paint_clip = None  # fn() -> QRegion | None: limits the wet stroke (selection)
        self._tool_key_handler = None  # fn(key, modifiers) -> bool, see set_tool_key_handler
        self._event_modifiers = Qt.NoModifier
        self._hover_cursor = None
        self._checker_brush = self._build_checker_brush()  # Stage 7.1 — transparency checkerboard

        # Stage 7.4 — Compare: the "clean" composite (every layer's pipeline
        # emptied), drawn over the left of the split. Stage 7.5 — Proof: a
        # full-resolution crop shown in place of the live preview, during
        # which every overlay and tool is inert ("look, don't touch": the
        # image on screen is no longer at `_preview_scale`, so overlay
        # geometry and tool coordinates would both be lying).
        self._compare_pixmap: QPixmap | None = None
        self._compare_split = 0.5  # fraction of the scene width
        self._dragging_split = False
        self._proof_mode = False
        # Hold-to-see-clean (backslash / C): see PreviewOverlaysMixin.begin_hold_clean.
        self._hold_clean = False
        self._hold_release_keys: set = set()
        self._clean_pixmap: QPixmap | None = None

        self._zoom_anim = QVariantAnimation(self)
        self._zoom_anim.setDuration(ZOOM_ANIM_MS)
        self._zoom_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._zoom_anim.valueChanged.connect(self._on_zoom_anim)
        self._zoom_anim.finished.connect(self._on_zoom_anim_done)
        self._zoom_goal: float | None = None  # None = fit
        self._zoom_from = self._zoom_to_value = 1.0
        self._busy = BusyIndicator(self)
        # Permanent but cheap: it only inspects key presses for the hold keys
        # (a focused list/combo would otherwise eat them for type-ahead).
        QApplication.instance().installEventFilter(self)

    def set_busy(self, busy: bool) -> None:
        """Working badge for a long render (appears only after 200 ms)."""
        if busy:
            self._busy.begin()
        else:
            self._busy.end()

    def set_move_mode(self, enabled: bool) -> None:
        """Backward-compatible alias for ``set_tool_mode("move"/"pan")`` —
        kept because Move predates the 3-way mode (D26) and nothing about
        it needs the extra generality ``set_tool_mode`` adds for paint tools."""
        self.set_tool_mode("move" if enabled else "pan")

    def set_tool_mode(self, mode: str) -> None:
        """Switch the canvas between panning (default), the Move tool (drag
        a layer), and a paint tool (Brush/Fill/Picker/Text, Stage 4) — the
        latter forwards raw press/move/release via ``toolPressed``/
        ``toolMoved``/``toolReleased`` instead of panning them away."""
        if mode not in ("pan", "move", "paint"):
            raise ValueError(f"unknown tool mode {mode!r}")
        self._tool_mode = mode
        self._apply_drag_mode()
        if mode != "move":
            self._hover_outline = None
            self.viewport().update()
        self._update_cursor()

    def set_paint_cursor(self, shape) -> None:
        """The active paint tool's cursor (a ``Qt.CursorShape`` or a
        ``QCursor``) — Brush/Fill/Picker use ``CrossCursor``, Text uses
        ``IBeamCursor``, Zoom a pixmap lens."""
        self._paint_cursor = shape
        self._hover_cursor = None
        self._update_cursor()

    def set_hover_cursor(self, cursor) -> None:
        """A transient cursor from ``CanvasTool.hover`` (handle cursors);
        ``None`` goes back to the tool's own."""
        if cursor == self._hover_cursor:
            return
        self._hover_cursor = cursor
        self._update_cursor()

    @property
    def event_modifiers(self):
        """Keyboard modifiers of the latest mouse event."""
        return self._event_modifiers

    @property
    def zoom_level(self) -> float:
        """Screen pixels per scene unit."""
        return self._zoom

    def set_tool_overlay(self, fn) -> None:
        """Register (or clear, with ``None``) the active tool's overlay
        painter: ``fn(painter, zoom)`` is called from ``drawForeground`` after
        every other overlay, painter in scene coordinates."""
        self._tool_overlay = fn
        self.viewport().update()

    def set_tool_double_click_handler(self, fn) -> None:
        """``fn(scene_pos) -> bool``: first refusal on a double-click; ``True``
        = consumed (the view then does not fit itself)."""
        self._tool_double_click_handler = fn
    def set_paint_clip(self, fn) -> None:
        self._paint_clip = fn

    def set_selection_overlay(self, fn) -> None:
        """``fn(painter)`` draws the selection's marching ants (scene coords)."""
        self._selection_overlay = fn
        self.viewport().update()

    def set_tool_key_handler(self, fn) -> None:
        """``fn(key, modifiers) -> bool``: first refusal on every key press
        this view receives (arrows would otherwise scroll it). ``True`` =
        consumed."""
        self._tool_key_handler = fn

    def request_overlay_update(self) -> None:
        self.viewport().update()

    def _update_cursor(self) -> None:
        """Stage 1.5 — a cursor per mode (Pan/Move from Stage 1, Brush/Fill/
        Picker/Text added in Stage 4)."""
        if self._space_held or self._proof_mode:
            self.viewport().unsetCursor()
        elif self._tool_mode == "move":
            self.viewport().setCursor(Qt.SizeAllCursor)
        elif self._tool_mode == "paint":
            self.viewport().setCursor(self._paint_cursor if self._hover_cursor is None else self._hover_cursor)
        else:
            self.viewport().unsetCursor()

    # ------------------------------------------------------------ overlays

    def visible_scene_rect(self) -> QRectF:
        """The part of the scene currently on screen — what Proof renders at
        full resolution."""
        return self.mapToScene(self.viewport().rect()).boundingRect()

    def _apply_drag_mode(self) -> None:
        pan = self._proof_mode or self._tool_mode == "pan" or self._space_held
        self.setDragMode(QGraphicsView.ScrollHandDrag if pan else QGraphicsView.NoDrag)

    def set_image(self, arr: np.ndarray | None) -> None:
        if arr is None:
            self._has_image = False
            self._pixmap_item.setPixmap(QPixmap())
            self.viewport().update()
            return
        self._pixmap_item.setPixmap(QPixmap.fromImage(array_to_qimage(arr)))
        self._scene.setSceneRect(self._pixmap_item.boundingRect())
        self._has_image = True
        if self._fit_mode:
            self._fit()

    def reset_view(self) -> None:
        """Discard any manual zoom/pan and fit the image to the viewport."""
        self._stop_zoom_anim()
        self._fit_mode = True
        self._fit()

    def fit_animated(self) -> None:
        """Fit button / Ctrl+0: glides to the fit zoom, then fits exactly."""
        if not self._has_image or not self._animate_zoom(self._fit_zoom(), None):
            self.reset_view()

    def actual_size(self) -> None:
        """Zoom to exactly 100% (animated unless Reduce motion)."""
        self._zoom_to_animated(1.0)

    def zoom_in(self) -> None:
        self._zoom_to_animated(self._current_goal() * ZOOM_STEP)

    def zoom_out(self) -> None:
        self._zoom_to_animated(self._current_goal() / ZOOM_STEP)

    def _current_goal(self) -> float:
        running = self._zoom_anim.state() == QVariantAnimation.Running
        return self._zoom_goal if running and self._zoom_goal else self._zoom

    def _fit_zoom(self) -> float:
        item, view = self._pixmap_item.boundingRect(), self.viewport().size()
        if item.width() <= 0 or item.height() <= 0:
            return self._zoom
        margin = 4  # fitInView leaves 2 px on every side; match it so the glide ends where Fit lands
        return min((view.width() - margin) / item.width(), (view.height() - margin) / item.height())

    def _zoom_to_animated(self, zoom: float) -> None:
        if not self._has_image:
            return
        target = max(MIN_ZOOM, min(MAX_ZOOM, zoom))
        if not self._animate_zoom(target, target):
            self.zoom_to(target)

    def _animate_zoom(self, to_zoom: float, goal: float | None) -> bool:
        """Start the glide; ``False`` = do it instantly (Reduce motion, or nothing to move)."""
        if settings.get("ui/reduce_motion") or abs(to_zoom - self._zoom) < 1e-9:
            return False
        self._stop_zoom_anim()
        self._zoom_goal = goal
        self._zoom_from, self._zoom_to_value = self._zoom, to_zoom
        self._zoom_anim.setStartValue(0.0)
        self._zoom_anim.setEndValue(1.0)
        self._zoom_anim.start()
        return True

    def _on_zoom_anim(self, t) -> None:
        self._set_zoom(zoom_at_progress(self._zoom_from, self._zoom_to_value, float(t)))

    def _on_zoom_anim_done(self) -> None:
        if self._zoom_goal is None:  # a fit: land on the exact fit, and stay in fit mode
            self._fit_mode = True
            self._fit()
        else:
            self._set_zoom(self._zoom_goal)

    def _stop_zoom_anim(self) -> None:
        if self._zoom_anim.state() == QVariantAnimation.Running:
            self._zoom_anim.blockSignals(True)  # no "finished" landing: the caller takes over
            self._zoom_anim.stop()
            self._zoom_anim.blockSignals(False)

    def zoom_to(self, zoom: float) -> None:
        """Set an absolute zoom level (1.0 = 100%), clamped to the allowed range."""
        self._stop_zoom_anim()
        self._set_zoom(zoom)

    def _set_zoom(self, zoom: float) -> None:
        if not self._has_image:
            return
        target = max(MIN_ZOOM, min(MAX_ZOOM, zoom))
        factor = target / self._zoom
        if factor == 1.0:
            return
        self._fit_mode = False
        self.scale(factor, factor)
        self._zoom = target
        self.zoomChanged.emit(round(self._zoom * 100))

    def zoom_at(self, scene_pos: QPointF, factor: float) -> None:
        """Zoom by ``factor`` (clamped like ``zoom_to``) and center the view on
        ``scene_pos`` — the Zoom tool's click."""
        if not self._has_image:
            return
        self.zoom_to(clamped_zoom_target(self._zoom, factor))
        self.centerOn(scene_pos)

    def zoom_to_rect(self, scene_rect: QRectF) -> None:
        """Fit ``scene_rect`` to the viewport (clamped like ``zoom_to``) and
        center on it — the Zoom tool's drag."""
        if not self._has_image:
            return
        viewport = self.viewport().size()
        rect = scene_rect.normalized()
        self.zoom_to(zoom_for_rect(viewport.width(), viewport.height(), rect.width(), rect.height()))
        self.centerOn(rect.center())

    def apply_palette(self) -> None:
        """Re-read the current theme colors — call after a theme toggle."""
        self.setBackgroundBrush(QColor(get_theme_manager().palette.bg))
        self._checker_brush = self._build_checker_brush()
        self.viewport().update()

    def _fit(self) -> None:
        if not self._has_image:
            return
        self.resetTransform()
        self.fitInView(self._pixmap_item, Qt.KeepAspectRatio)
        self._zoom = self.transform().m11()
        self.zoomChanged.emit(round(self._zoom * 100))

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().resizeEvent(event)
        self._busy._place()
        if self._fit_mode:
            self._fit()

    def wheelEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if not self._has_image:
            return
        delta = event.angleDelta().y()
        if delta == 0:
            return
        # Anchor under the cursor only for wheel-zoom; button/slider zoom
        # (zoom_to called directly) anchors on the view center instead.
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.zoom_to(self._zoom * (ZOOM_STEP if delta > 0 else 1 / ZOOM_STEP))
        self.setTransformationAnchor(QGraphicsView.AnchorViewCenter)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self._event_modifiers = event.modifiers()
        if (self._tool_mode == "paint" and self._tool_double_click_handler is not None
                and self._tool_double_click_handler(self.mapToScene(event.pos()))):
            return
        super().mouseDoubleClickEvent(event)
        self.reset_view()

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if self._tool_key_handler is not None and self._tool_key_handler(event.key(), event.modifiers()):
            event.accept()
            return
        if self._tool_mode != "pan" and event.key() == Qt.Key_Space and not event.isAutoRepeat():
            self._space_held = True
            self._apply_drag_mode()
            self._update_cursor()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if self._tool_mode != "pan" and event.key() == Qt.Key_Space and not event.isAutoRepeat():
            self._space_held = False
            self._apply_drag_mode()
            self._update_cursor()
            return
        super().keyReleaseEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self._event_modifiers = event.modifiers()
        if event.button() == Qt.LeftButton and self._near_split(event.pos()):
            self._dragging_split = True
            self._set_split_from(event.pos())
            return
        if self._proof_mode:
            super().mousePressEvent(event)  # pan only — see set_proof_mode
            return
        if self._tool_mode == "move" and not self._space_held and self._has_image and event.button() == Qt.LeftButton:
            self._dragging_layer = True
            self.layerDragStarted.emit(self.mapToScene(event.pos()))
            return
        if self._tool_mode == "paint" and not self._space_held and self._has_image and event.button() == Qt.LeftButton:
            self._dragging_layer = True
            self.toolPressed.emit(self.mapToScene(event.pos()))
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self._event_modifiers = event.modifiers()
        if self._has_image:
            self.cursorMoved.emit(self.mapToScene(event.pos()))
        if self._dragging_split:
            self._set_split_from(event.pos())
            return
        if self._compare_pixmap is not None and not self._dragging_layer:
            # A split-drag cursor only right on the handle, so the rest of
            # the canvas keeps whatever cursor its tool asked for.
            if self._near_split(event.pos()):
                self.viewport().setCursor(Qt.SplitHCursor)
                return
            self._update_cursor()
        if self._proof_mode:
            super().mouseMoveEvent(event)
            return
        if self._dragging_layer:
            if self._tool_mode == "move":
                self.layerDragMoved.emit(self.mapToScene(event.pos()))
            elif self._tool_mode == "paint":
                self.toolMoved.emit(self.mapToScene(event.pos()))
            return
        if self._tool_mode == "move" and not self._space_held and self._has_image:
            self.layerHovered.emit(self.mapToScene(event.pos()))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self._event_modifiers = event.modifiers()
        if self._dragging_split:
            self._dragging_split = False
            return
        if self._dragging_layer:
            self._dragging_layer = False
            if self._tool_mode == "move":
                self.layerDragEnded.emit()
            elif self._tool_mode == "paint":
                self.toolReleased.emit(self.mapToScene(event.pos()))
            return
        super().mouseReleaseEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self.end_hold_clean()  # e.g. the explorer page covers the canvas mid-hold
        super().hideEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self.cursorMoved.emit(None)
        if self._tool_mode == "move":
            self.layerHovered.emit(None)
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().paintEvent(event)
        if not self._has_image:
            palette = get_theme_manager().palette
            painter = QPainter(self.viewport())
            rect = self.viewport().rect()

            title_font = painter.font()
            if title_font.pointSizeF() > 0:
                title_font.setPointSizeF(title_font.pointSizeF() * 1.15)
            else:
                title_font.setPixelSize(max(1, round(title_font.pixelSize() * 1.15)))
            title_font.setBold(True)
            painter.setFont(title_font)
            painter.setPen(QColor(palette.text))
            title_rect = rect.adjusted(0, -70, 0, -70)
            painter.drawText(title_rect, Qt.AlignCenter, EMPTY_TEXT)

            body_font = self.font()
            painter.setFont(body_font)
            painter.setPen(QColor(palette.muted))
            metrics = painter.fontMetrics()
            line_height = metrics.height() + 6
            top = rect.center().y() - 10
            for i, line in enumerate(_EMPTY_STEPS):
                line_rect = rect.adjusted(0, top + i * line_height - rect.top(), 0, 0)
                painter.drawText(line_rect, Qt.AlignHCenter | Qt.AlignTop, line)
            painter.end()

    # ------------------------------------------------------- overlay drawing
