"""Tab (Hide Panels) twice must bring every dock back with the same geometry —
showing docks one by one used to re-split the left column (Mood squeezed)."""


def run(h):
    w = h.w
    h.load("people.png")
    before = {d.objectName(): d.geometry().getRect() for d in w._docks if d.isVisible()}
    w._toggle_panels()
    h.pump(0.4)
    h.check("Tab hides every dock and both toolbars", not any(d.isVisible() for d in w._docks)
            and not w._toolbar.isVisible() and not w._tools_toolbar.isVisible())
    w._toggle_panels()
    h.pump(0.8)
    after = {d.objectName(): d.geometry().getRect() for d in w._docks if d.isVisible()}
    h.check("Tab again restores the same docks", set(after) == set(before))
    h.check(f"…with the same geometry ({[(k, before[k], after[k]) for k in after if before[k] != after[k]]})", after == before)
    h.check("…and both toolbars are back", w._toolbar.isVisible() and w._tools_toolbar.isVisible())
    h.shot("restored")
