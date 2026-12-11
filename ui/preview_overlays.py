"""Overlay, compare, proof and checkerboard drawing for :class:`ui.preview.PreviewLabel`.

Moved verbatim out of ``preview.py`` (plan v3 R0) to keep it under the size
cap; the mixin relies on the attributes ``PreviewLabel.__init__`` creates.
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QComboBox, QLineEdit, QPlainTextEdit, QTextEdit

from ui.image_qt import array_to_qimage
from ui.keymap import HOLD_CLEAN_KEYS
from ui.theme import get_theme_manager

# How far past the canvas a mask-overlay half-plane/line extends, so it
# always reaches the edge of the (rotated) view — cheap and shape-agnostic
# compared to intersecting with the exact viewport each time.
_OVERLAY_REACH = 100_000.0
HANDLE_SIZE = 7.0  # px, selected-layer corner/side handles (non-interactive, see Stage 1.3)


class PreviewOverlaysMixin:
    def set_overlays_visible(self, visible: bool) -> None:
        """Show Guides toggle (Stage 1.4) — hides every overlay at once."""
        self._overlays_visible = visible
        self.viewport().update()

    def set_layer_outline(self, rect: QRectF | None, active: bool = True) -> None:
        """Outline (+ non-interactive handles) for the selected layer."""
        self._layer_outline = rect
        self._layer_outline_active = active
        self.viewport().update()

    def set_hover_outline(self, rect: QRectF | None) -> None:
        """Faint dashed outline for the layer under the cursor (Move tool)."""
        self._hover_outline = rect
        self.viewport().update()

    def set_mask_overlay(self, geometry: dict | None) -> None:
        """Geometry dict from ``glitcher.mask.mask_overlay_geometry``,
        already scaled to scene coordinates by the caller."""
        self._mask_overlay = geometry
        self.viewport().update()

    def set_selected_layer_name(self, name: str | None) -> None:
        self._layer_name = name
        self.viewport().update()

    def set_drag_badge(self, text: str | None, scene_pos: QPointF | None = None) -> None:
        """Small "x, y" readout shown near the cursor while dragging a layer."""
        self._drag_badge = text
        self._drag_badge_pos = scene_pos
        self.viewport().update()

    def set_paint_preview(self, image: QImage | None, rect: QRectF | None = None) -> None:
        """The active tool's in-progress visual (Stage 4 — e.g. Brush's wet
        stroke), stretched into ``rect`` (the selected layer's placement in
        scene coordinates). Cheaper than touching the document for every
        mouse move: nothing here is composited into the real pixels until
        the tool commits its patch."""
        self._paint_preview = image
        self._paint_preview_rect = rect
        self.viewport().update()

    def set_compare_image(self, arr: np.ndarray | None) -> None:
        """The before/after comparison image (Stage 7.4) — same dimensions as
        the live preview, since both come from the same render. ``None``
        turns comparison off."""
        self._compare_pixmap = None if arr is None else QPixmap.fromImage(array_to_qimage(arr))
        self.viewport().update()

    # ------------------------------------------------- hold to see the clean image

    @property
    def holding_clean(self) -> bool:
        return self._hold_clean

    @property
    def has_clean_image(self) -> bool:
        return self._compare_pixmap is not None or self._clean_pixmap is not None

    def set_clean_image(self, arr: np.ndarray | None) -> None:
        """The clean render for a key-hold when Compare is off (Compare keeps
        its own); dropped when the hold ends."""
        self._clean_pixmap = None if arr is None else QPixmap.fromImage(array_to_qimage(arr))
        self._sync_hold()

    def begin_hold_clean(self, key: int, modifiers) -> bool:
        """Start showing the clean render over the whole canvas; ``False`` when
        the canvas cannot take it (hidden, Proof, mid-drag). Until the clean
        render arrives the live image stays. While held, an app-level filter
        (installed only for the duration) ends it on key release, window or
        app deactivation, so the view can never get stuck on the "before"."""
        if (self._hold_clean or not self._has_image or self._proof_mode
                or self._dragging_layer or not self.isVisible()):
            return False
        self._hold_clean = True
        self._hold_release_keys = {key} | {
            k for m, k in ((Qt.AltModifier, Qt.Key_Alt), (Qt.ShiftModifier, Qt.Key_Shift)) if modifiers & m
        }
        self._sync_hold()
        self.holdCleanStarted.emit()
        return True

    def end_hold_clean(self) -> None:
        if not self._hold_clean:
            return
        self._hold_clean = False
        self._clean_pixmap = None
        self._sync_hold()

    @staticmethod
    def _hold_key_codes() -> dict[int, bool]:
        """Qt key code -> "must be pressed with no modifiers", from
        ``HOLD_CLEAN_KEYS`` (a letter must be plain; backslash may arrive with
        Option/Shift on an Italian keyboard)."""
        return {int(QKeySequence(k)[0].key()): k.isalpha() for k in HOLD_CLEAN_KEYS}

    def _is_hold_press(self, event) -> bool:
        plain_required = self._hold_key_codes().get(int(event.key()))
        if plain_required is None:
            return False
        return not (plain_required and (event.modifiers() & ~Qt.KeypadModifier) != Qt.NoModifier)

    @staticmethod
    def _typing_into_text(widget) -> bool:
        """True only for real text entry (not lists/combos, whose type-ahead
        must give way to the hold key)."""
        if isinstance(widget, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox)):
            return True
        return isinstance(widget, QComboBox) and widget.isEditable()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt naming)
        kind = event.type()
        if kind == QEvent.KeyPress:
            if self._is_hold_press(event):
                if self._hold_clean:
                    return True  # auto-repeat of the held key: swallow it
                if (not self._typing_into_text(QApplication.focusWidget()) and self.window().isActiveWindow()
                        and self.begin_hold_clean(event.key(), event.modifiers())):
                    return True
            elif self._hold_clean and not event.isAutoRepeat():
                self.end_hold_clean()  # another key (Cmd/Ctrl...) can hide the release of ours
        elif self._hold_clean:
            if kind == QEvent.KeyRelease and not event.isAutoRepeat() and event.key() in self._hold_release_keys:
                self.end_hold_clean()
                return event.key() not in (Qt.Key_Alt, Qt.Key_Shift)
            if kind in (QEvent.WindowDeactivate, QEvent.ApplicationDeactivate, QEvent.MouseButtonPress):
                self.end_hold_clean()
        return super().eventFilter(watched, event)

    def _sync_hold(self) -> None:
        """The real pixmap item hides while the clean one is drawn over it, so
        a transparent clean image does not show the glitch through."""
        showing = self._hold_clean and self.has_clean_image
        self._pixmap_item.setVisible(not showing)
        self.viewport().update()

    def _draw_hold_clean(self, painter: QPainter, exposed: QRectF, palette) -> None:
        scene_rect = self._scene.sceneRect()
        # Same sampling as the live pixmap item, so the swap does not shift a single pixel.
        painter.setRenderHint(QPainter.SmoothPixmapTransform,
                              self._pixmap_item.transformationMode() == Qt.SmoothTransformation)
        painter.drawPixmap(scene_rect, self._compare_pixmap or self._clean_pixmap, scene_rect)
        # The badge is drawn at screen size: undo the view's zoom around its corner.
        painter.save()
        painter.translate(max(exposed.left(), scene_rect.left()), max(exposed.top(), scene_rect.top()))
        painter.scale(1 / max(self._zoom, 1e-6), 1 / max(self._zoom, 1e-6))
        text, pad = "Original", 4
        metrics = painter.fontMetrics()
        box = QRectF(6, 6, metrics.horizontalAdvance(text) + 2 * pad, metrics.height() + 2 * pad)
        bg = QColor(palette.surface)
        bg.setAlphaF(0.85)
        painter.setPen(Qt.NoPen)
        painter.setBrush(bg)
        painter.drawRect(box)
        painter.setPen(QColor(palette.muted))
        painter.drawText(box, Qt.AlignCenter, text)
        painter.restore()

    def set_proof_mode(self, active: bool) -> None:
        """Proof at 100% (Stage 7.5): what's on screen is a full-resolution
        crop, not the scaled live preview, so overlays and tools stand down
        until it's switched off."""
        self._proof_mode = active
        self._apply_drag_mode()
        self._update_cursor()
        self.viewport().update()

    def _split_scene_x(self) -> float:
        scene_rect = self._scene.sceneRect()
        return scene_rect.left() + self._compare_split * scene_rect.width()

    def _near_split(self, view_pos) -> bool:
        if self._compare_pixmap is None or not self._has_image:
            return False
        tolerance = 10.0 / max(self._zoom, 1e-6)  # ~10 screen px, whatever the zoom
        return abs(self.mapToScene(view_pos).x() - self._split_scene_x()) <= tolerance

    def _set_split_from(self, view_pos) -> None:
        scene_rect = self._scene.sceneRect()
        if scene_rect.width() <= 0:
            return
        x = self.mapToScene(view_pos).x() - scene_rect.left()
        self._compare_split = max(0.0, min(1.0, x / scene_rect.width()))
        self.viewport().update()

    def _build_checker_brush(self) -> QBrush:
        """A 16x16 two-tone tile, built once (not painted cell-by-cell) —
        the standard "transparency" checkerboard, in the theme's own
        surface/surface_alt grays so it changes with light/dark."""
        palette = get_theme_manager().palette
        tile = QPixmap(16, 16)
        tile.fill(QColor(palette.surface))
        painter = QPainter(tile)
        painter.fillRect(0, 0, 8, 8, QColor(palette.surface_alt))
        painter.fillRect(8, 8, 8, 8, QColor(palette.surface_alt))
        painter.end()
        return QBrush(tile)

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:  # noqa: N802
        """Stage 7.1: the checkerboard (transparency) only inside the
        document's own bounds, plus a 1px border so it's clear where the
        canvas ends — everywhere else stays the plain view background."""
        palette = get_theme_manager().palette
        painter.fillRect(rect, QColor(palette.bg))
        if not self._has_image:
            return
        scene_rect = self._scene.sceneRect()
        painter.save()
        painter.fillRect(scene_rect, self._checker_brush)
        pen = QPen(QColor(palette.border), 1)
        pen.setCosmetic(True)  # a hairline at any zoom, not a scaled-up bar
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(scene_rect)
        painter.restore()

    def drawForeground(self, painter: QPainter, rect: QRectF) -> None:  # noqa: N802
        """All Stage-1 canvas hints in one place (plan 1.1) — drawn in scene
        coordinates, over the composited pixmap, after every scene repaint."""
        super().drawForeground(painter, rect)
        if not self._has_image:
            return
        if self._proof_mode:
            return  # a full-res crop: none of the scene-space overlays line up with it
        if self._hold_clean and self.has_clean_image:
            self._draw_hold_clean(painter, rect, get_theme_manager().palette)
            return
        if self._compare_pixmap is not None:
            self._draw_compare(painter, rect, get_theme_manager().palette)
        # The wet-stroke preview (Stage 4) is the actual paint being applied,
        # not a "guide" — it stays visible even with Show Guides off.
        if self._paint_preview is not None and self._paint_preview_rect is not None:
            clip = self._paint_clip() if self._paint_clip is not None else None
            painter.save()
            if clip is not None:
                painter.setClipRegion(clip, Qt.IntersectClip)
            painter.drawImage(self._paint_preview_rect, self._paint_preview)
            painter.restore()
        if self._overlays_visible:
            self._draw_guides(painter)
        if self._selection_overlay is not None:  # marching ants: visible with any tool (WP5)
            painter.save()
            self._selection_overlay(painter)
            painter.restore()
        # The tool's own UI (rubber band, handles) is part of using the tool,
        # not a guide: it stays with Show Guides off.
        if self._tool_overlay is not None:
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing, True)
            self._tool_overlay(painter, self._zoom)
            painter.restore()

    def _draw_guides(self, painter: QPainter) -> None:
        palette = get_theme_manager().palette
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        if self._mask_overlay is not None:
            self._draw_mask_overlay(painter, palette)
        if self._hover_outline is not None:
            self._draw_dashed_rect(painter, self._hover_outline, QColor(palette.muted))
        if self._layer_outline is not None:
            self._draw_layer_outline(painter, palette)
        if self._layer_name:
            self._draw_layer_label(painter, palette)
        if self._drag_badge and self._drag_badge_pos is not None:
            self._draw_drag_badge(painter, palette)
        painter.restore()

    def _draw_compare(self, painter: QPainter, exposed: QRectF, palette) -> None:
        """Stage 7.4 — the clean render over the left of the split, plus the
        draggable divider. Drawn regardless of Show Guides: the left half is
        image content, not a hint."""
        scene_rect = self._scene.sceneRect()
        split_x = self._split_scene_x()
        left = QRectF(scene_rect.left(), scene_rect.top(), split_x - scene_rect.left(), scene_rect.height())
        if left.width() > 0:
            # Source and destination coincide: the clean render is the same
            # size as the live one (same document, same scale).
            painter.drawPixmap(left, self._compare_pixmap, left)

        painter.save()
        pen = QPen(QColor(palette.accent), 1.5)
        pen.setCosmetic(True)  # a constant hairline at any zoom
        painter.setPen(pen)
        painter.drawLine(QPointF(split_x, scene_rect.top()), QPointF(split_x, scene_rect.bottom()))

        # The grab handle rides the middle of whatever is on screen, so it
        # stays reachable when zoomed into a corner.
        radius = 7.0 / max(self._zoom, 1e-6)
        center = QPointF(split_x, exposed.center().y())
        painter.setBrush(QBrush(QColor(palette.accent)))
        painter.drawEllipse(center, radius, radius)
        painter.restore()

        self._draw_compare_labels(painter, exposed, palette, split_x)

    def _draw_compare_labels(self, painter: QPainter, exposed: QRectF, palette, split_x: float) -> None:
        scene_rect = self._scene.sceneRect()
        top = max(exposed.top(), scene_rect.top())
        for text, x, align in (
            ("Original", max(exposed.left(), scene_rect.left()), Qt.AlignLeft),
            ("Glitched", split_x, Qt.AlignLeft),
        ):
            if align is Qt.AlignLeft and x >= scene_rect.right():
                continue
            metrics = painter.fontMetrics()
            pad = 4
            text_rect = metrics.boundingRect(text)
            box = QRectF(x + 6, top + 6, text_rect.width() + 2 * pad, text_rect.height() + 2 * pad)
            bg = QColor(palette.surface)
            bg.setAlphaF(0.85)
            painter.setPen(Qt.NoPen)
            painter.setBrush(bg)
            painter.drawRect(box)
            painter.setPen(QColor(palette.muted))
            painter.drawText(box, Qt.AlignCenter, text)

    def _draw_dashed_rect(self, painter: QPainter, rect: QRectF, color: QColor) -> None:
        pen = QPen(color, 1.2, Qt.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(rect)

    def _draw_layer_outline(self, painter: QPainter, palette) -> None:
        rect = self._layer_outline
        color = QColor(palette.accent)
        color.setAlphaF(0.7 if self._layer_outline_active else 0.35)
        painter.setPen(QPen(color, 1.2))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(rect)

        # Corner/side handles — indicators only, not interactive (plan: "Fuori
        # scope" excludes drag-to-resize).
        handle_brush = QBrush(color)
        half = HANDLE_SIZE / 2
        xs = (rect.left(), rect.center().x(), rect.right())
        ys = (rect.top(), rect.center().y(), rect.bottom())
        painter.setPen(Qt.NoPen)
        painter.setBrush(handle_brush)
        for x in xs:
            for y in ys:
                if x == rect.center().x() and y == rect.center().y():
                    continue
                painter.drawRect(QRectF(x - half, y - half, HANDLE_SIZE, HANDLE_SIZE))

    def _draw_layer_label(self, painter: QPainter, palette) -> None:
        # Viewport coordinates, not scene: a label drawn in the scene grows
        # with the zoom (it was 3x the UI font at 300%).
        painter.save()
        painter.resetTransform()
        text = self._layer_name
        metrics = painter.fontMetrics()
        pad = 5
        text_rect = metrics.boundingRect(text)
        box = QRectF(8, 8, text_rect.width() + 2 * pad, text_rect.height() + 2 * pad)
        bg = QColor(palette.surface)
        bg.setAlphaF(0.85)
        painter.setPen(Qt.NoPen)
        painter.setBrush(bg)
        painter.drawRect(box)
        painter.setPen(QColor(palette.muted))
        painter.drawText(box, Qt.AlignCenter, text)
        painter.restore()

    def _draw_drag_badge(self, painter: QPainter, palette) -> None:
        painter.save()
        painter.resetTransform()  # viewport coordinates, see _draw_layer_label
        text = self._drag_badge
        metrics = painter.fontMetrics()
        pad = 4
        text_rect = metrics.boundingRect(text)
        pos = QPointF(self.mapFromScene(self._drag_badge_pos)) + QPointF(14, 14)
        box = QRectF(pos.x(), pos.y(), text_rect.width() + 2 * pad, text_rect.height() + 2 * pad)
        bg = QColor(palette.surface)
        bg.setAlphaF(0.9)
        painter.setPen(Qt.NoPen)
        painter.setBrush(bg)
        painter.drawRect(box)
        painter.setPen(QColor(palette.text))
        painter.drawText(box, Qt.AlignCenter, text)
        painter.restore()

    def _draw_mask_overlay(self, painter: QPainter, palette) -> None:
        geometry = self._mask_overlay
        shape = geometry["shape"]
        accent = QColor(palette.accent)
        solid_pen = QPen(accent, 1.3)
        dashed_color = QColor(palette.accent)
        dashed_color.setAlphaF(0.55)
        dashed_pen = QPen(dashed_color, 1.0, Qt.DashLine)
        fill_color = QColor(accent)
        fill_color.setAlphaF(0.12)

        scene_rect = self._scene.sceneRect()
        inside_path = QPainterPath()
        if shape == "rect":
            cx, cy = geometry["cx"], geometry["cy"]
            mid = QRectF(
                cx - geometry["half_w_mid"], cy - geometry["half_h_mid"],
                2 * geometry["half_w_mid"], 2 * geometry["half_h_mid"],
            )
            outer = QRectF(
                cx - geometry["half_w_outer"], cy - geometry["half_h_outer"],
                2 * geometry["half_w_outer"], 2 * geometry["half_h_outer"],
            )
            inside_path.addRect(mid)
            painter.setPen(dashed_pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(outer)
            painter.setPen(solid_pen)
            painter.drawRect(mid)
        elif shape == "radial":
            cx, cy = geometry["cx"], geometry["cy"]
            r_mid, r_outer = geometry["r_mid"], geometry["r_outer"]
            inside_path.addEllipse(QPointF(cx, cy), r_mid, r_mid)
            painter.setPen(dashed_pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(QPointF(cx, cy), r_outer, r_outer)
            painter.setPen(solid_pen)
            painter.drawEllipse(QPointF(cx, cy), r_mid, r_mid)
        else:  # linear
            cx, cy, nx, ny = geometry["cx"], geometry["cy"], geometry["nx"], geometry["ny"]
            tx, ty = -ny, nx
            center = QPointF(cx, cy)
            reach = QPointF(tx, ty) * _OVERLAY_REACH
            painter.setPen(solid_pen)
            painter.drawLine(center - reach, center + reach)
            offset = geometry["offset"]
            normal = QPointF(nx, ny)
            for sign in (-1, 1):
                line_center = center + normal * (sign * offset)
                painter.setPen(dashed_pen)
                painter.drawLine(line_center - reach, line_center + reach)
            # Half-plane on the "positive" (non-inverted) side of the line,
            # far enough to always cover the canvas.
            far = normal * _OVERLAY_REACH
            p0 = center + reach
            p1 = center - reach
            inside_path.addPolygon(QPolygonF([p0, p1, p1 + far, p0 + far]))

        full_path = QPainterPath()
        full_path.addRect(scene_rect)
        fill_path = full_path.subtracted(inside_path) if geometry["invert"] else inside_path.intersected(full_path)
        painter.setPen(Qt.NoPen)
        painter.setBrush(fill_color)
        painter.drawPath(fill_path)
