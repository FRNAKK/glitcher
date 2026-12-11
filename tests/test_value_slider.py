"""ValueSlider's pure math: displayed precision, clamping, scrub distance."""

from ui.value_slider import clamp_round, decimals_for, fill_span, scrub


def test_decimals_cover_step_min_and_default():
    assert decimals_for(1, 0, 10) == 0
    assert decimals_for(0.05, 0.0, 0.5) == 2
    # an off-grid default must stay visible, not be rounded to the step
    assert decimals_for(0.1, 0.0, 0.125) == 3


def test_clamp_round_never_snaps_to_the_step_grid():
    assert clamp_round(0.5, 0.05, 1.0, 2) == 0.5
    assert clamp_round(-3, 0, 10, 0) == 0
    assert clamp_round(99, 0, 10, 0) == 10


def test_full_width_drag_spans_full_range_and_shift_is_finer():
    assert scrub(0, 200, 200, 0, 100, fine=False) == 100
    assert scrub(50, -100, 200, 0, 100, fine=False) == 0
    assert scrub(50, 200, 200, 0, 100, fine=True) == 60
    assert scrub(7, 50, 0, 0, 100, fine=False) == 7


def test_signed_ranges_fill_from_zero():
    assert fill_span(5, 0, 10) == (0.0, 0.5)
    assert fill_span(-5, -10, 10) == (0.25, 0.5)
    assert fill_span(10, -10, 10) == (0.5, 1.0)
