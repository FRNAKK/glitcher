"""Zoom tool (Z): click, Alt+click, rectangle drag (with its overlay), Esc to
cancel, and leaving the tool — real key and mouse events, which also exercises
the WP3 tool hooks (modifiers, hover cursor, paint_overlay, key_press)."""

from PySide6.QtCore import QPointF, Qt

from ui.zoom_math import zoom_for_rect


def near(a, b, tol):
    return abs(a - b) <= tol


def run(h):
    w = h.w
    h.load("people.png")
    h.add_steps(("rgb_shift",))
    view = w._preview
    port = view.viewport()
    view.setFocus()
    h.key(view, Qt.Key_Z)
    h.check("Z selects the Zoom tool", w._active_tool is w._tools["zoom"] and w.zoom_tool_action.isChecked())
    h.check("tool overlay is registered", view._tool_overlay is not None)
    h.check("cursor is the lens pixmap", port.cursor().shape() == Qt.BitmapCursor)

    def to_view(scene_pt):
        return QPointF(view.mapFromScene(scene_pt))

    def view_center_scene():
        return view.mapToScene(port.rect().center())

    scene = view.sceneRect()
    z0 = view.zoom_level

    # click: x2, centered on the clicked point
    target = QPointF(scene.width() * 0.45, scene.height() * 0.45)
    h.click(port, to_view(target))
    h.check("click zooms in x2", near(view.zoom_level, z0 * 2, 0.01 * z0))
    centre = view_center_scene()
    h.check("click centers on the point", near(centre.x(), target.x(), 2) and near(centre.y(), target.y(), 2))

    # Alt+click: out
    h.click(port, port.rect().center(), Qt.AltModifier)
    h.check("Alt+click zooms out x0.5", near(view.zoom_level, z0, 0.01 * z0))

    # hover with Alt swaps the cursor to the minus lens
    h.mouse(port, "move", port.rect().center(), Qt.AltModifier)
    h.check("Alt hover shows the zoom-out cursor", view._hover_cursor is not None)
    h.mouse(port, "move", port.rect().center())
    h.check("hover without Alt goes back to the default lens", view._hover_cursor is None)

    # rectangle drag: overlay while dragging, zoom to the rectangle on release
    view.reset_view()  # back to fit, so the target zoom is below the 800% clamp
    h.pump(0.3)
    a = QPointF(port.width() * 0.20, port.height() * 0.20)
    b = QPointF(port.width() * 0.75, port.height() * 0.70)
    scene_a, scene_b = view.mapToScene(a.toPoint()), view.mapToScene(b.toPoint())
    h.drag(port, a, b, release=False)
    h.check("rubber band exists mid-drag", w._active_tool._start is not None and w._active_tool._current is not None)
    h.shot("rect_overlay")
    h.mouse(port, "release", b)
    h.pump(0.4)
    rect_w, rect_h = abs(scene_b.x() - scene_a.x()), abs(scene_b.y() - scene_a.y())
    expected = zoom_for_rect(port.width(), port.height(), rect_w, rect_h)
    h.check("drag zooms to the rectangle", expected < 8.0 and near(view.zoom_level, expected, 0.02 * expected))
    mid = QPointF((scene_a.x() + scene_b.x()) / 2, (scene_a.y() + scene_b.y()) / 2)
    centre = view_center_scene()
    h.check("rectangle ends up centered", near(centre.x(), mid.x(), 3) and near(centre.y(), mid.y(), 3))
    h.check("rubber band cleared after release", w._active_tool._start is None)
    h.shot("after_rect")

    # Esc mid-drag cancels (key_press hook, ahead of the global Esc shortcut)
    z2 = view.zoom_level
    h.drag(port, QPointF(100, 100), QPointF(300, 250), release=False)
    h.key(view, Qt.Key_Escape)
    h.check("Esc drops the rubber band", w._active_tool._start is None)
    h.mouse(port, "release", QPointF(300, 250))
    h.pump(0.3)
    h.check("Esc cancels the zoom", near(view.zoom_level, z2, 1e-6))

    # leaving the tool
    h.key(view, Qt.Key_H)
    h.check("H leaves Zoom and clears the overlay", view._tool_overlay is None and w._active_tool is None)

    # the tool can be re-entered and drags again (try it with --theme light)
    h.key(view, Qt.Key_Z)
    h.drag(port, QPointF(200, 200), QPointF(500, 400), release=False)
    h.shot("rect_overlay_again")
    h.mouse(port, "release", QPointF(500, 400))
