"""Free Transform (Ctrl+T), WP4: real key and mouse events through the view.

Covers: Ctrl+T, proportional corner drag, Shift = free, rotation (Shift = 15
degree steps), move, Esc restores, Enter commits, ONE history step per session
(one Ctrl+Z undoes it all), switching tool commits, Tool Options and the Layers
panel follow the box.  Screenshots of the overlay: run once per theme."""

from PySide6.QtCore import QPointF, Qt

from glitcher import get_effect
from glitcher.canvas import find_layer
from ui.tools.transform_math import box_from_layer


def run(h):
    w = h.w
    h.load("people.png")
    h.add_steps(("rgb_shift",))
    view = w._preview
    port = view.viewport()
    view.setFocus()
    sel = w._selected_layer_id

    def layer():
        return find_layer(w._document, sel)

    def fields(l=None):
        l = l or layer()
        return (l.x, l.y, l.scale, l.scale_y, l.rotation)

    def to_view(doc_pt):
        s = w._preview_scale()
        return QPointF(view.mapFromScene(QPointF(doc_pt[0] * s, doc_pt[1] * s)))

    def corner(handle):
        return box_from_layer(layer()).handle_doc(handle)

    def outside(handle, px=14.0):
        """A view point just outside a corner (inside the rotate zone)."""
        a = to_view(corner(handle))
        c = to_view((box_from_layer(layer()).cx, box_from_layer(layer()).cy))
        d = a - c
        return a + d * (px / max(1.0, (d.x() ** 2 + d.y() ** 2) ** 0.5))

    def history_len():
        return len(w._history._states)

    # Room around the layer: shrink it and put it in the middle of the canvas.
    w._on_layer_property_changed(sel, {"scale": 0.4})
    w._document = w._document.__class__(
        layers=[l if l.id != sel else l.__class__(**{**l.__dict__, "x": w._document.width // 4, "y": w._document.height // 4})
                for l in w._document.layers],
        width=w._document.width, height=w._document.height,
    )
    w._render_preview()
    h.pump(1.5)
    w._refresh_layers_panel()
    # Offscreen the "fit" zoom came out larger than the viewport (3.16 for a 424x600 doc in
    # 978x904) so handles fell off screen; an absolute zoom keeps the whole canvas visible.
    view.zoom_to(1.3)
    h.pump(0.5)
    original = fields()
    base_history = history_len()

    # --- Ctrl+T enters the tool
    h.key(view, Qt.Key_T, Qt.ControlModifier)
    tool = w._tools["transform"]
    h.check("Ctrl+T starts a Free Transform session", w._active_tool is tool and tool.active)
    h.check("Edit menu action carries Ctrl+T and a status tip",
            w.free_transform_action.shortcut().toString() in ("Ctrl+T", "Meta+T") and bool(w.free_transform_action.statusTip()))
    h.check("overlay is registered", view._tool_overlay is not None)
    h.check("Tool Options shows the transform panel", "w" in tool._opts and "angle" in tool._opts)
    h.shot("overlay")

    # --- corner drag, proportional by default
    a = to_view(corner((1, 1)))
    h.drag(port, a, a + QPointF(60, 20))
    l1 = layer()
    h.check("corner drag scales", l1.scale > 0.4)
    h.check("corner drag is proportional", l1.scale_y is None or abs(l1.scale_y - l1.scale) < 1e-6)
    h.check("no history entry mid-session", history_len() == base_history)
    h.check("Tool Options W follows the handle", tool._opts["w"].value() == round(l1.scale * 100))
    h.check("Layers panel W follows the handle", w._layers_panel._w_slider.value() == round(l1.scale * 100))

    # --- Shift = free
    a = to_view(corner((1, 1)))
    h.drag(port, a, a + QPointF(0, 120), modifiers=Qt.ShiftModifier)
    l2 = layer()
    h.check("Shift+corner drag is free (non-uniform)", l2.scale_y is not None and abs(l2.scale_y - l2.scale) > 0.05)
    h.check("Layers panel H follows", w._layers_panel._h_slider.value() == round(l2.scale_y * 100))

    # --- Alt = from the center
    centre_before = (box_from_layer(layer()).cx, box_from_layer(layer()).cy)
    a = to_view(corner((-1, -1)))
    h.drag(port, a, a + QPointF(15, 15), modifiers=Qt.AltModifier)
    b = box_from_layer(layer())
    h.check("Alt keeps the center", abs(b.cx - centre_before[0]) < 2 and abs(b.cy - centre_before[1]) < 2)

    # --- rotation, Shift snaps to 15 degrees
    start = outside((1, -1))
    c = to_view((b.cx, b.cy))
    end = c + QPointF(-(start.y() - c.y()) * 0.6, (start.x() - c.x()) * 0.6) + (start - c) * 0.4
    h.drag(port, start, end, modifiers=Qt.ShiftModifier, steps=8)
    rot = layer().rotation
    h.check("rotation drag turns the layer", abs(rot) > 1e-6 and abs(rot - 360) > 1e-6)
    h.check("Shift rotates in 15 degree steps", abs(rot / 15 - round(rot / 15)) < 1e-6)
    h.check("Tool Options angle follows", tool._opts["angle"].value() == ((round(rot) + 180) % 360) - 180)
    h.shot("rotated")

    # --- move
    x0, y0 = layer().x, layer().y
    cc = to_view((box_from_layer(layer()).cx, box_from_layer(layer()).cy))
    h.drag(port, cc, cc + QPointF(25, 15))
    h.check("drag inside moves", (layer().x, layer().y) != (x0, y0))
    x_before = layer().x
    h.key(view, Qt.Key_Right)
    h.check("arrow nudges 1 px", layer().x == x_before + 1 and tool.active)
    y_before = layer().y
    h.key(view, Qt.Key_Down, Qt.ShiftModifier)
    h.check("Shift+arrow nudges 10 px", layer().y == y_before + 10)

    # --- Esc restores everything, no history, back to the previous tool
    h.key(view, Qt.Key_Escape)
    h.check("Esc restores the original layer", fields() == original)
    h.check("Esc leaves the tool", w._active_tool is not tool and not tool.active)
    h.check("Esc adds no history step", history_len() == base_history)

    # --- Enter commits as ONE step
    h.key(view, Qt.Key_T, Qt.ControlModifier)
    a = to_view(corner((1, 1)))
    h.drag(port, a, a + QPointF(40, 30))
    h.drag(port, to_view(corner((1, 1))), to_view(corner((1, 1))) + QPointF(-10, 10), modifiers=Qt.ShiftModifier)
    start = outside((1, 1))
    c = to_view((box_from_layer(layer()).cx, box_from_layer(layer()).cy))
    h.drag(port, start, c + QPointF(0, -(c.y() - start.y())))
    committed = fields()
    h.check("session changed the layer", committed != original)
    h.key(view, Qt.Key_Return)
    h.check("Enter keeps the transform and ends the session", fields() == committed and not tool.active)
    h.check("several gestures = ONE history step", history_len() == base_history + 1)
    w._undo()
    h.pump(1.0)
    h.check("one Ctrl+Z undoes the whole transform", fields() == original)
    w._redo()
    h.pump(1.0)
    h.check("redo brings it back", fields() == committed)
    h.shot("after_commit")

    # --- switching tool commits
    before_switch = history_len()
    h.key(view, Qt.Key_T, Qt.ControlModifier)
    a = to_view(corner((1, 1)))
    h.drag(port, a, a + QPointF(-30, -20))
    moved = fields()
    h.key(view, Qt.Key_B)
    h.check("changing tool commits", w._active_tool is w._tools["brush"] and fields() == moved and moved != committed)
    h.check("tool switch = one more history step", history_len() == before_switch + 1)
    w._undo()
    h.pump(1.0)
    h.check("Ctrl+Z after a tool switch restores the previous state", fields() == committed)

    # --- Layers panel W/H/Angle edit the layer too (linked by default)
    panel = w._layers_panel
    panel._w_slider.setValue(200)
    panel._on_dimension_changed(width=True)
    h.check("Layers panel: linked W change moves H in proportion",
            panel._h_slider.value() > 0 and abs(layer().scale - 2.0) < 1e-6)
    w._add_step(get_effect("scanlines"))  # a render with the transformed layer still works
    h.pump(2)
    h.check("render works with a non-uniform transformed layer", w._last_rendered_array is not None)
