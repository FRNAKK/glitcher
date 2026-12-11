"""Selections as masks (WP5): marquee -> a new effect is masked by it, lasso
with Alt subtracts, Brush/Delete respect it, Ctrl+D / Ctrl+Shift+I, and the
marching ants in both themes. Real key and mouse events throughout."""

from dataclasses import replace

import numpy as np
from PySide6.QtCore import QPointF, Qt

from glitcher import Pipeline
from glitcher import selection as S
from glitcher.canvas import render_document
from ui.theme import get_theme_manager

CTRL, SHIFT, ALT = Qt.ControlModifier, Qt.ShiftModifier, Qt.AltModifier


def run(h):
    w = h.w
    h.load("people.png")
    view = w._preview
    port = view.viewport()
    view.setFocus()
    doc = w._document
    W, H = doc.width, doc.height
    scale = w._preview_scale()

    def vp(x, y):  # document point -> viewport point
        return QPointF(view.mapFromScene(QPointF(x * scale, y * scale)))

    def area():
        return S.is_empty(w._selection) and 0.0 or float(w._selection.astype(np.float64).sum() / 255.0)

    def source():
        return w._document.layers[0].source

    # --- marquee: drag a rectangle
    h.key(view, Qt.Key_M)
    h.check("M selects the Marquee tool", w._active_tool is w._tools["marquee"])
    x0, y0, x1, y1 = W * 0.2, H * 0.2, W * 0.6, H * 0.6
    h.drag(port, vp(x0, y0), vp(x1, y1))
    h.check("marquee drag makes a selection", w._selection is not None)
    b = S.bounds(w._selection)
    tol = 3 / scale
    h.check("selection bounds match the drag", b is not None and abs(b[0] - x0) < tol and abs(b[3] - y1) < tol)
    h.check("marching ants animate while a selection exists", w._selection_overlay.animating)

    # --- a new effect starts masked by the selection
    w._add_adjustment("hue_saturation", {"hue": 120, "brightness": 0.4})
    h.pump(2.5)
    step = w._pipeline.steps[-1]
    h.check("the new step got a painted mask", step.mask.get("shape") == "painted" and step.mask.get("mask_id"))
    clean_doc = replace(w._document, layers=[replace(l, pipeline=Pipeline()) for l in w._document.layers])
    clean = render_document(clean_doc, scale)[..., :3].astype(int)
    out = w._last_rendered_array[..., :3].astype(int)
    diff = np.abs(out - clean).sum(axis=2)
    m = 6
    px0, py0, px1, py1 = (round(v * scale) for v in (x0, y0, x1, y1))
    outside = np.ones_like(diff, dtype=bool)
    outside[max(0, py0 - m): py1 + m, max(0, px0 - m): px1 + m] = False
    inside = diff[py0 + m: py1 - m, px0 + m: px1 - m]
    h.check("pixels outside the selection are unchanged", int(diff[outside].max()) == 0)
    h.check("pixels inside the selection changed", float(inside.mean()) > 5)
    h.shot("ants_dark")
    get_theme_manager().set_dark(False)
    h.pump(0.5)
    h.shot("ants_light")
    get_theme_manager().set_dark(True)
    h.pump(0.3)

    # --- lasso with Alt subtracts a triangle
    before_area = area()
    h.key(view, Qt.Key_L)
    h.check("L selects the Lasso tool", w._active_tool is w._tools["lasso"])
    cx, cy = W * 0.4, H * 0.4
    tri = [(cx - W * 0.1, cy - H * 0.1), (cx + W * 0.1, cy - H * 0.1), (cx, cy + H * 0.1)]
    h.mouse(port, "press", vp(*tri[0]), ALT)
    for p in (*tri[1:], tri[0]):
        h.mouse(port, "move", vp(*p), ALT)
    h.mouse(port, "release", vp(*tri[0]), ALT)
    h.pump(0.3)
    h.check("lasso+Alt shrinks the selection", area() < before_area * 0.95)
    h.check("the lasso hole is unselected", w._selection[int(cy - H * 0.05), int(cx)] == 0)
    h.check("the rest of the rectangle stays selected", w._selection[int(y0 + H * 0.02), int(x0 + W * 0.02)] == 255)
    h.shot("lasso_subtracted")

    # --- brush respects the selection
    h.key(view, Qt.Key_B)
    brush = w._tools["brush"]
    brush.size, brush.hardness, brush.opacity = 24.0, 1.0, 1.0
    w._foreground_color = (255, 0, 0)
    ox, oy = W * 0.85, H * 0.85  # outside the selection
    ix, iy = x0 + W * 0.05, y0 + H * 0.15  # inside the selection, outside the lasso hole
    snapshot = np.array(source())

    def red_on_screen(x, y):
        shot = port.grab()  # physical pixels: scale the logical point by the device ratio
        ratio = shot.devicePixelRatio()
        point = vp(x, y)
        pixel = shot.toImage().pixelColor(int(point.x() * ratio), int(point.y() * ratio))
        return pixel.red() > 200 and pixel.green() < 60 and pixel.blue() < 60

    def show(x, y):  # sampling the screen needs the point inside the viewport
        view.centerOn(QPointF(x * scale, y * scale))
        h.pump(0.2)

    # mid-drag: the wet stroke is clipped too, not just the committed one
    show(ox + 20, oy)
    h.drag(port, vp(ox, oy), vp(ox + 40, oy), release=False)
    h.pump(0.3)
    h.check("while dragging outside the selection, no wet paint shows", not red_on_screen(ox + 20, oy))
    h.mouse(port, "release", vp(ox + 40, oy))
    h.pump(1.0)
    h.check("a stroke outside the selection paints nothing", np.array_equal(source(), snapshot))
    show(ix + 20, iy)
    h.drag(port, vp(ix, iy), vp(ix + 40, iy), release=False)
    h.pump(0.3)
    h.check("while dragging inside the selection, the wet paint shows", red_on_screen(ix + 20, iy))
    h.mouse(port, "release", vp(ix + 40, iy))
    h.pump(0.3)
    h.pump(1.0)
    px = source()[int(iy), int(ix + 20)]
    h.check("a stroke inside the selection paints", px[0] > 200 and px[1] < 60 and px[2] < 60)

    # --- Delete clears the selected pixels; Ctrl+Z restores them
    view.setFocus()
    h.key(view, Qt.Key_Delete)
    h.check("Delete clears selected pixels", source()[int(iy), int(ix + 20), 3] == 0)
    h.check("pixels outside the selection keep their alpha",
            source()[int(oy), int(ox), 3] == snapshot[int(oy), int(ox), 3])
    h.key(view, Qt.Key_Z, CTRL, settle=1.0)
    h.check("Ctrl+Z restores them", source()[int(iy), int(ix + 20), 3] > 0)

    # --- Ctrl+D / Ctrl+Shift+D / Ctrl+Shift+I
    kept = area()
    h.key(view, Qt.Key_D, CTRL)
    h.check("Ctrl+D deselects", w._selection is None)
    h.check("the ants stop with no selection", not w._selection_overlay.animating)
    h.key(view, Qt.Key_D, CTRL | SHIFT)
    h.check("Ctrl+Shift+D reselects", w._selection is not None and abs(area() - kept) < 1)
    h.key(view, Qt.Key_I, CTRL | SHIFT)
    h.check("Ctrl+Shift+I inverts", abs(area() - (W * H - kept)) < 2)
    h.key(view, Qt.Key_A, CTRL)
    h.check("Ctrl+A selects everything", abs(area() - W * H) < 1)
    h.shot("select_all")
    h.key(view, Qt.Key_D, CTRL)
