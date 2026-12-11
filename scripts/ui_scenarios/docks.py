"""Dock geometry is stable: a saved layout survives a restart, a visit to the explorer leaves the
docks as they were, Reset Layout / View > Panels cannot be used under the explorer, and the Layers
fit never steals Steps' minimum on short windows."""

from PySide6.QtCore import QSettings, Qt

from ui.dock_title_bar import DockTitleBar
from ui.window.docks import WINDOW_STATE_KEY
from ui_scenarios.explorer import FakeService
from ui_scenarios.laptop import layer_buttons_visible

TOLERANCE = 4  # px


def _widths(w):
    return w._layers_dock.width(), w._parameters_dock.width()


def _explorer(h, w):
    w._explorer_svc = FakeService(h.tmp)
    w._connect_explorer_service(w._explorer_svc)
    w._show_explorer()
    h.pump(0.5)


def _no_hint(w):
    """The status bar's left label shows no tool hint (at most the temporary message)."""
    return w._tool_hint_label.text() in ("", w.statusBar().currentMessage())


def _same(a, b):
    return all(abs(x - y) <= TOLERANCE for x, y in zip(a, b))


def run(h):
    w = h.w
    # Fatti #39: with the machine-wide store a parallel harness run overwrote the saved layout
    h.check("QSettings store is private to this run", QSettings().fileName().startswith(str(h.tmp)))
    # 1) a layout the user saved is not overwritten by the default fit at the next start (~350).
    # 200 px of the real column (resizeDocks scales sizes that overflow it), not near the minimum:
    # restoreState lifts a tabbed dock to its minimum *plus the tab bar* (Fatti #43), a Qt clamp
    # unrelated to the fit.
    column = w._layers_dock.height() + w._steps_dock.height()
    w.resizeDocks([w._layers_dock, w._steps_dock], [200, column - 200], Qt.Vertical)
    h.pump(0.5)
    saved = w._layers_dock.height()
    h.close_window()
    w = h.new_window()
    h.pump(1.0)
    h.check(f"saved Layers height survives a restart ({saved} -> {w._layers_dock.height()})",
            abs(w._layers_dock.height() - saved) <= TOLERANCE)
    h.check("restart (state v8): tools bar still at the left, vertical, and the main bar on top",
            WINDOW_STATE_KEY.endswith("_v8") and w.toolBarArea(w._tools_toolbar) == Qt.LeftToolBarArea
            and w._tools_toolbar.orientation() == Qt.Vertical and w._tools_toolbar.isVisible()
            and w.toolBarArea(w._toolbar) == Qt.TopToolBarArea)
    # a toolbar the user dragged elsewhere is remembered by saveState
    w.addToolBar(Qt.RightToolBarArea, w._tools_toolbar)
    h.close_window()
    w = h.new_window()
    h.pump(0.8)
    h.check("a tools bar moved to the right survives a restart", w.toolBarArea(w._tools_toolbar) == Qt.RightToolBarArea)
    w._on_reset_layout()
    h.pump(0.5)
    h.check("Reset Layout puts the tools bar back at the left",
            w.toolBarArea(w._tools_toolbar) == Qt.LeftToolBarArea and w._tools_toolbar.isVisible())

    # D14: canvas chrome only where there is a canvas, "+ Add effect" only with a layer
    h.check("welcome: '+ Add effect' off without a document",
            not w._add_button.isEnabled() and not w.add_effect_action.isEnabled())
    h.check("welcome: zoom controls off, no tool hint", not w._zoom_bar.isEnabled() and _no_hint(w))
    w.statusBar().showMessage("temporary")
    h.check("a temporary status message is visible", w._tool_hint_label.text() == "temporary")
    w.statusBar().clearMessage()

    # 2) explorer round trip leaves the docks where they were (and after Reset Layout)
    h.load("people.png")
    w.statusBar().clearMessage()
    h.check("canvas: '+ Add effect', zoom controls and tool hint on",
            w._add_button.isEnabled() and w.add_effect_action.isEnabled()
            and w._zoom_bar.isEnabled() and not _no_hint(w))
    hint = w._tool_hint_label.text()
    w.statusBar().showMessage("a message with no timeout")
    h.check("a message with no timeout stays beside the hint",
            w._tool_hint_label.text() == f"a message with no timeout   —   {hint}")
    w.statusBar().showMessage("timed", 300)
    h.pump(0.6)
    h.check("a timed message expires on its own timeout, the hint stays", w._tool_hint_label.text() == hint)
    title = '<img src="file:///etc/hosts">'  # a network title in "Downloading {title}…" (vincolo 11)
    w.statusBar().showMessage(f"Downloading {title}…")
    h.check("status label is plain text: a network title shows literally",
            w._tool_hint_label.textFormat() == Qt.PlainText and title in w._tool_hint_label.text())
    w.statusBar().clearMessage()
    w._on_reset_layout()
    h.pump(1.0)
    before = _widths(w)
    _explorer(h, w)
    h.check("explorer: toolbar, zoom controls off, no tool hint",
            not w._toolbar.isEnabled() and not w._tools_toolbar.isEnabled() and not w._zoom_bar.isEnabled() and _no_hint(w))
    h.shot("explorer_chrome")
    w._close_explorer()
    h.pump(0.8)
    h.check(f"dock widths identical after Back from the explorer ({before} -> {_widths(w)})",
            _same(before, _widths(w)))
    w._on_reset_layout()
    h.pump(0.8)
    h.check(f"dock widths default after Reset Layout post-explorer ({_widths(w)})", _same(before, _widths(w)))
    h.shot(f"after_explorer_{h.size[0]}x{h.size[1]}")

    # 3) Reset Layout / View > Panels under the explorer
    _explorer(h, w)
    h.check("View > Panels is disabled under the explorer", not w.panels_menu.menuAction().isEnabled())
    w._on_reset_layout()
    h.pump(0.8)
    h.check("Reset Layout under the explorer returns to the canvas first", not w._explorer_active())
    h.check(f"... and leaves the default docks ({_widths(w)})", _same(before, _widths(w)))
    h.check("... with all docks visible", all(d.isVisible() for d in w._docks[:2]))

    # 4) a short window: Layers may not take more than Steps can spare
    w.resize(1280, 600)
    h.pump(0.4)
    w._on_reset_layout()
    h.pump(1.2)
    steps = w._dock_scroll(w._steps_dock)
    content = steps.widget()  # its real height, not minimumSizeHint: a height-for-width lied (183 vs 307)
    h.check(f"1280x600: Steps content not scrolled ({content.height()} <= {steps.viewport().height()})",
            content.height() <= steps.viewport().height())
    layer_buttons_visible(h, w, "1280x600")  # Layers and Steps button rows
    h.shot("1280x600")

    # D15: a tabbed dock shows its name once (on the tab); alone or floating it has its title bar
    h.check("tabbed Layers/History/Parameters have no title bar",
            all(not isinstance(d.titleBarWidget(), DockTitleBar) and d.titleBarWidget() is not None
                for d in (w._layers_dock, w._history_dock, w._parameters_dock)))
    h.check("Steps (alone) keeps its title bar", isinstance(w._steps_dock.titleBarWidget(), DockTitleBar))
    w._history_dock.close()
    h.pump(0.3)
    h.check("History closed: Layers alone gets its title bar back", isinstance(w._layers_dock.titleBarWidget(), DockTitleBar))
    w._history_dock.show()
    h.pump(0.3)
    w._layers_dock.setFloating(True)
    h.pump(0.3)
    h.check("floating Layers has its title bar", isinstance(w._layers_dock.titleBarWidget(), DockTitleBar))
    w._on_reset_layout()
    h.pump(0.6)
    h.check("Reset Layout: tabbed again, no title bar", not isinstance(w._layers_dock.titleBarWidget(), DockTitleBar)
            and w._layers_dock.titleBarWidget() is not None)
