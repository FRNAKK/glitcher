"""The main window: empty, then an image with three steps."""


def run(h):
    h.check("empty window has no layers", h.w._document is None or not h.w._document.layers)
    h.shot("empty")
    h.load("people.png")
    h.add_steps()
    h.check("image loaded", h.w._document is not None and len(h.w._document.layers) == 1)
    h.check("three steps in the pipeline", len(h.w._pipeline.steps) == 3)
    h.check("a rendered preview exists", h.w._last_rendered_array is not None)
    h.check("Pan is checked at startup", h.w.pan_tool_action.isChecked())
    h.shot("loaded")
