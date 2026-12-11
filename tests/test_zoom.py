"""Zoom tool: the pure zoom math, the tool's gesture logic against a fake
context, and the TOOL_SPECS/keymap wiring."""

from PySide6.QtCore import Qt

from ui.keymap import COMMON
from ui.zoom_math import MAX_ZOOM, MIN_ZOOM, clamped_zoom_target, zoom_at_progress, zoom_for_rect
from ui.tools import TOOL_SPECS, ToolContext, build_tools
from ui.tools.zoom import ZoomTool


def test_zoom_for_rect_fills_the_viewport_on_the_tighter_axis():
    assert zoom_for_rect(1000, 800, 250, 100) == 4.0  # width-bound
    assert zoom_for_rect(1000, 800, 500, 100) == 2.0
    assert zoom_for_rect(1000, 800, 100, 400) == 2.0  # height-bound


def test_zoom_for_rect_clamps_and_survives_degenerate_rects():
    assert zoom_for_rect(1000, 800, 1, 1) == MAX_ZOOM
    assert zoom_for_rect(1000, 800, 1e6, 1e6) == MIN_ZOOM
    assert zoom_for_rect(1000, 800, 0, 0) == 1.0


def test_clamped_zoom_target_never_reverses_direction():
    assert clamped_zoom_target(1.0, 2.0) == 2.0
    assert clamped_zoom_target(6.0, 2.0) == MAX_ZOOM
    assert clamped_zoom_target(0.12, 0.5) == MIN_ZOOM
    assert clamped_zoom_target(0.05, 0.5) == 0.05  # fit zoom below the minimum: zoom-out is a no-op
    assert clamped_zoom_target(16.0, 2.0) == 16.0  # tiny image fitted above the maximum


def make_ctx(calls, modifiers=Qt.NoModifier):
    nope = lambda *a, **k: None  # noqa: E731
    return ToolContext(
        get_selected_layer=nope, current_color=nope, set_current_color=nope, commit_patch=nope,
        request_render=nope, composited_pixel=nope, request_text_layer=nope, status_message=nope,
        run_heavy=nope, modifiers=lambda: modifiers, screen_scale=lambda: 2.0,
        zoom_at=lambda x, y, f: calls.append(("at", x, y, f)),
        zoom_to_rect=lambda *r: calls.append(("rect", *r)),
    )


def test_click_zooms_in_alt_click_zooms_out_drag_zooms_to_rect():
    calls, tool = [], ZoomTool()
    tool.press(make_ctx(calls), 10, 10); tool.release(make_ctx(calls), 10, 10)
    tool.press(make_ctx(calls, Qt.AltModifier), 10, 10); tool.release(make_ctx(calls, Qt.AltModifier), 11, 10)
    tool.press(make_ctx(calls), 10, 10); tool.release(make_ctx(calls), 50, 40)
    assert calls == [("at", 10, 10, 2.0), ("at", 11, 10, 0.5), ("rect", 10, 10, 50, 40)]


def test_escape_cancels_a_drag_only_while_dragging():
    calls, tool = [], ZoomTool()
    ctx = make_ctx(calls)
    assert tool.key_press(ctx, Qt.Key_Escape, Qt.NoModifier) is False
    tool.press(ctx, 0, 0); tool.move(ctx, 80, 80)
    assert tool.key_press(ctx, Qt.Key_Escape, Qt.NoModifier) is True
    tool.release(ctx, 80, 80)
    assert calls == []


def test_tool_specs_are_wired():
    names = [s.name for s in TOOL_SPECS]
    assert names[:2] == ["pan", "move"] and len(set(names)) == len(names)
    assert all(s.tip for s in TOOL_SPECS)
    assert set(build_tools()) == {s.name for s in TOOL_SPECS if s.cls is not None}
    # a tool without a toolbar button (Free Transform) is entered by its own action (Ctrl+T)
    assert all(f"{s.name}_tool_action" in COMMON for s in TOOL_SPECS if s.toolbar)
    assert "free_transform_action" in COMMON


def test_zoom_animation_lands_exactly_and_is_geometric():
    assert zoom_at_progress(0.25, 1.0, 0.0) == 0.25
    assert zoom_at_progress(0.25, 1.0, 1.0) == 1.0
    assert zoom_at_progress(0.25, 1.0, 1.7) == 1.0  # overshoot clamps to the target
    assert abs(zoom_at_progress(0.25, 1.0, 0.5) - 0.5) < 1e-12  # geometric midpoint
