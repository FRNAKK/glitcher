"""First-run guided tour (ui/tour.py): every step's target still exists, each
step puts the spotlight on it, keys navigate, shortcuts underneath stay quiet,
Help ▸ Show Tutorial replays it and the first-run flag is set."""

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QMenu

from ui.tour import TOUR_DONE_KEY, TOUR_STEPS, TourOverlay, resolve_target


def run(h):
    w = h.w
    for step in TOUR_STEPS:
        if step.target is not None:
            h.check(f"tour target '{step.target}' exists", resolve_target(w, step.target) is not None)

    QSettings().remove(TOUR_DONE_KEY)
    w.start_first_run_tour()
    h.pump(0.4)
    overlay = w.findChild(TourOverlay)
    h.check("first run starts the tour", overlay is not None and overlay.isVisible())
    h.check("first run flag is set once started", QSettings().value(TOUR_DONE_KEY, False, type=bool))
    h.check("Back disabled on the first step", not overlay.back_button.isEnabled())

    seen = []
    for n in range(len(TOUR_STEPS)):
        step = overlay.steps[overlay.index]
        seen.append(step.title)
        if step.target is not None:
            h.check(f"step '{step.title}' has a spotlight", overlay._hole is not None)
        h.check(f"step '{step.title}': card inside the window",
                overlay.rect().contains(overlay._card.geometry()))
        h.shot(f"{n:02d}_{step.target or 'welcome'}")
        if overlay.next_button.text() == "Done":
            break
        before = overlay.index
        h.key(overlay, Qt.Key_Right, settle=0.3)
        h.check(f"Right arrow advances from '{step.title}'", overlay.index > before)
    h.check(f"every step shown ({len(seen)}/{len(TOUR_STEPS)})", len(seen) == len(TOUR_STEPS))

    h.key(overlay, Qt.Key_Left, settle=0.3)
    h.check("Left arrow goes back", overlay.steps[overlay.index].title == seen[-2])
    tool_before = w._active_tool
    h.key(overlay, Qt.Key_B, settle=0.2)
    h.check("tool shortcuts stay quiet during the tour", w._active_tool is tool_before)
    h.key(overlay, Qt.Key_Escape, settle=0.3)
    h.check("Esc closes the tour", w.findChild(TourOverlay) is None or not overlay.isVisible())

    w.start_first_run_tour()
    h.pump(0.3)
    h.check("not offered a second time", w.findChild(TourOverlay) is None)

    help_menu = next(m for m in w.menuBar().findChildren(QMenu) if m.objectName() == "helpMenu")
    h.check("Help menu has Show Tutorial", w.tour_action in help_menu.actions())
    w.tour_action.trigger()
    h.pump(0.4)
    overlay = w.findChild(TourOverlay)
    h.check("Help > Show Tutorial replays it", overlay is not None and overlay.isVisible())
    overlay.skip_button.click()
    h.pump(0.3)
    h.check("Skip closes it", w.findChild(TourOverlay) is None)
