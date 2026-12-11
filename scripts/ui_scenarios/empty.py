"""B2: empty states (no document, no steps, no step selected), the true plural and
Retina-crisp thumbnails (DPR follows --scale)."""

from ui.collapsible_section import CollapsibleSection
from ui.param_widgets import EmptyPanel, ParamPanel


from math import ceil

import numpy as np
from PySide6.QtCore import QSize

from ui.layers_panel import LAYER_THUMB_SIZE, thumb_icon
from ui.window.constants import THUMB_MAX_SIDE


def _add_button(w):
    """The "+ Add effect" inside the Parameters hint (the panel is rebuilt on load, so look it up)."""
    return w._param_host.findChildren(EmptyPanel)[0]._add_button


def _painted(widget) -> int:
    """Pixels of the viewport that differ from its background: > 0 only if something was drawn."""
    image = widget.viewport().grab().toImage()
    bg = image.pixel(2, 2)
    return sum(image.pixel(x, y) != bg for x in range(4, image.width() - 4, 2) for y in range(4, image.height() - 4, 2))


def run(h):
    w = h.w
    panel = w._layers_panel
    h.pump(0.5)
    h.check("no document: Layers form disabled", not panel._opacity_slider.isEnabled()
            and not panel._blend_combo.isEnabled() and not panel._w_slider.isEnabled())
    h.check("no document: Layers hint visible", panel._empty_label.isVisible())
    h.check("no steps: the Steps placeholder is actually painted", w._step_list.count() == 0
            and _painted(w._step_list) > 50)
    h.check("no document: Parameters '+ Add effect' disabled", not _add_button(w).isEnabled())
    h.shot("no_document")

    h.load("people.png")
    h.check("document: Layers form enabled", panel._opacity_slider.isEnabled())
    h.check("document: Layers hint hidden", not panel._empty_label.isVisible())
    h.check("document: Steps '+ Add effect' enabled", w._add_button.isEnabled())
    h.check("document: Parameters '+ Add effect' enabled too", _add_button(w).isEnabled())
    w._set_busy(True)
    h.check("busy: Steps button off", not w._add_button.isEnabled())
    h.check("busy: Parameters button off", not _add_button(w).isEnabled())
    w._set_busy(False)
    h.check("not busy again: Parameters button back on", _add_button(w).isEnabled())
    h.shot("document_no_steps")  # Steps placeholder + Parameters hint with "+ Add effect"

    h.add_steps(("scanlines",))
    h.check("singular: '1 effect active'", "1 effect active" in w.statusBar().currentMessage())
    h.add_steps(("rgb_shift",))
    h.check("plural: '2 effects active'", "2 effects active" in w.statusBar().currentMessage())

    # DPR: the same icon helper at 1x and 2x must differ in physical pixels and in DPR.
    for dpr in (1, 2):
        side = LAYER_THUMB_SIZE * dpr
        pix = thumb_icon(np.zeros((side, side, 3), np.uint8), LAYER_THUMB_SIZE).pixmap(QSize(LAYER_THUMB_SIZE, LAYER_THUMB_SIZE), float(dpr))
        h.check(f"icon from {side}px at logical {LAYER_THUMB_SIZE}: DPR {pix.devicePixelRatio()} == {dpr}, "
                f"{pix.width()} physical px", pix.devicePixelRatio() == dpr and pix.width() == side)
    dpr = w._thumb_dpr()
    pix = panel._list.item(0).icon().pixmap(panel._list.iconSize(), dpr)
    side = max(pix.width(), pix.height())
    h.check(f"layer thumbnail: {side} physical px == ceil({LAYER_THUMB_SIZE} * window DPR {dpr})",
            side == ceil(LAYER_THUMB_SIZE * dpr))
    pix = w._step_list.item(0).icon().pixmap(w._step_list.iconSize(), 2.0)  # even asked for 2x it is 48 px
    h.check(f"step thumbnail rendered at {THUMB_MAX_SIDE} px on every screen (Q3), even asked at 2x",
            max(pix.width(), pix.height()) == THUMB_MAX_SIDE)
    h.check("layer row is 40 px", panel._list.item(0).sizeHint().height() == 40)

    w._step_list.setCurrentRow(1)
    h.pump(0.5)
    host = w._param_host
    section = host.findChildren(CollapsibleSection)[0]
    params = host.findChildren(ParamPanel)[0]
    gap = section.mapTo(host, section.rect().topLeft()).y() - params.mapTo(host, params.rect().bottomLeft()).y()
    h.check(f"Mix & Mask {gap}px under the last parameter (<= 40)", 0 <= gap <= 40)
    h.shot("params_mixmask")
