"""Blend modes (A2): a layer in overlay (driven through the real Blend combo,
18 entries) and a step blended in difference with a luma mask."""

import numpy as np

from glitcher.blend import BLEND_MODES
from glitcher.mask import MASK_PARAMS


def run(h):
    w = h.w
    h.load("people.png")
    w._on_duplicate_layer()
    h.pump(1.0)

    combo = w._layers_panel._blend_combo
    h.check("layer Blend combo lists every mode", combo.count() == len(BLEND_MODES) == 18)
    plain = w._last_rendered_array.copy()
    combo.setCurrentText("overlay")
    h.pump(2.0)
    top = next(layer for layer in w._document.layers if layer.id == w._selected_layer_id)
    h.check("combo change reaches the document", top.blend_mode == "overlay")
    h.check("overlay changes the composite", not np.array_equal(plain, w._last_rendered_array))
    h.shot("blend_layer_overlay", w._layers_dock)

    h.add_steps(("rgb_shift",))
    step = w._pipeline.steps[-1]
    h.check("mask params expose blend and luma", {"blend", "luma_low", "luma_high"} <= {p.name for p in MASK_PARAMS})
    before = w._last_rendered_array.copy()
    w._on_step_mask_changed({**step.mask, "blend": "difference", "shape": "luma", "luma_low": 0.4})
    h.pump(2.5)
    h.check("difference + luma mask changes the render", not np.array_equal(before, w._last_rendered_array))
    h.shot("blend_step_difference_luma")
