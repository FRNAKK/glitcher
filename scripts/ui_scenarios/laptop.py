"""Default layout on common laptop window sizes: every left-column panel gets
the height its content needs (no cut-off buttons), the canvas stays dominant."""


def run(h):
    w = h.w
    # D6: the welcome screen (no document) used to demand ~720px and squeeze both docks.
    from PySide6.QtGui import QColor, QPixmap

    pix = QPixmap(104, 72)
    pix.fill(QColor("#3a6ea5"))
    w._welcome.set_featured([(f"k{i}", f"Image {i}", pix) for i in range(6)])
    w.resize(1280, 800)
    h.pump(0.6)
    w._on_reset_layout()
    h.pump(0.8)
    h.check(f"welcome 1280x800: docks keep their width (left {w._layers_dock.width()}, right {w._parameters_dock.width()})",
            w._layers_dock.width() >= 270 and w._parameters_dock.width() >= 330)
    _tabs_not_elided(h, w)
    h.shot("welcome_1280x800")
    h.load("people.png")
    h.add_steps(("pixel_sort", "rgb_shift", "scanlines"))
    for width, height in ((1280, 800), (1440, 900), (1920, 1080)):
        w.resize(width, height)
        h.pump(0.6)
        w._on_reset_layout()
        h.pump(0.8)
        for dock in (w._layers_dock, w._steps_dock):
            # the content's real height, not minimumSizeHint (a height-for-width lied, Fatti #43)
            scroll = w._dock_scroll(dock)
            needs = scroll.widget().height()
            seen = scroll.viewport().height()
            h.check(f"{width}x{height}: {dock.objectName()} fits ({seen} >= {needs})", seen >= needs)
        _layer_buttons_visible(h, w, width, height)
        for dock in (w._layers_dock, w._parameters_dock):
            bar = w._dock_scroll(dock)
            h.check(f"{width}x{height}: {dock.objectName()} has no horizontal scrollbar",
                    not bar.horizontalScrollBar().isVisible())
        h.check(f"{width}x{height}: canvas is the widest area", w._preview.width() > width * 0.5 - w._tools_toolbar.width())  # P16: the tools bar takes ~44px
        if width == 1280:
            _tabs_not_elided(h, w)
        _no_ghost_tab_bar(h, w, f"{width}x{height}")
        h.shot(f"{width}x{height}")
    # QA review: Reset Layout after a restored (saved) layout, after Tab mode and after the explorer
    state = w.saveState()
    w.restoreState(state); h.pump(0.4)
    w._on_reset_layout(); h.pump(0.8)
    _no_ghost_tab_bar(h, w, "reset after restoreState")
    w._on_toggle_panels() if hasattr(w, "_on_toggle_panels") else w.toggle_panels_action.trigger()
    h.pump(0.4)
    w._on_toggle_panels() if hasattr(w, "_on_toggle_panels") else w.toggle_panels_action.trigger()
    h.pump(0.4)
    w._on_reset_layout(); h.pump(0.8)
    _no_ghost_tab_bar(h, w, "reset after Tab mode")
    w._show_explorer(); h.pump(0.5)
    w._on_reset_layout(); h.pump(0.8)
    _no_ghost_tab_bar(h, w, "reset from the explorer")
    h.shot("reset_after_explorer")


def _no_ghost_tab_bar(h, w, tag):
    """QA M1: after Reset Layout a stale tab bar ("History") was painted over the Steps list.
    The only live tab groups are Layers/History and the right one."""
    from PySide6.QtWidgets import QTabBar
    live = [b for b in w.findChildren(QTabBar) if b.isVisible() and b.count() >= 2 and not b.visibleRegion().isEmpty()]
    h.check(f"{tag}: exactly two visible tab groups ({len(live)})", len(live) == 2)


def _tabs_not_elided(h, w):
    from PySide6.QtWidgets import QTabBar
    for bar in w.findChildren(QTabBar):
        # QMainWindow keeps stale internal tab bars around after a relayout
        # (e.g. Tab hide/show): "visible" but never on screen, so only bars
        # with a real on-screen region count.
        if not bar.isVisible() or bar.count() < 2 or bar.visibleRegion().isEmpty():
            continue
        metrics = bar.fontMetrics()
        for i in range(bar.count()):
            text = bar.tabText(i)
            h.check(f"tab '{text}' not elided (tab {bar.tabRect(i).width()}px, text {metrics.horizontalAdvance(text)}px,"
                    f" bar {bar.width()}px, right dock {w._parameters_dock.width()}px)",
                    bar.tabRect(i).width() >= metrics.horizontalAdvance(text) + 8)


def _layer_buttons_visible(h, w, width, height):
    """D4: the + ^ v trash row of the Layers panel lies wholly inside the dock."""
    layer_buttons_visible(h, w, f"{width}x{height}")


def layer_buttons_visible(h, w, tag):
    panel = w._layers_panel
    buttons = {n: getattr(panel, n) for n in ("_add_button", "_up_button", "_down_button", "_remove_button")}
    buttons_inside(h, w._layers_dock, buttons, f"{tag}: Layers")
    buttons_inside(h, w._steps_dock, {n: getattr(w, n) for n in ("_up_button", "_remove_button")}, f"{tag}: Steps")


def buttons_inside(h, dock, buttons, tag):
    """Each button lies wholly inside the dock's visible area (not scrolled out, not cut)."""
    from PySide6.QtCore import QPoint

    area = dock.widget()
    for name, button in buttons.items():
        top_left = button.mapTo(area, QPoint(0, 0))
        bottom = top_left.y() + button.height()
        h.check(f"{tag} {name} inside the dock ({top_left.y()}..{bottom} of {area.height()})",
                top_left.y() >= 0 and bottom <= area.height() and button.isVisible())
