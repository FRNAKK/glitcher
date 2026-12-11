"""Keyboard shortcut schemes: which keys trigger which ``MainWindow`` action.

Keyed by the action's attribute name on ``MainWindow`` (``"undo_action"`` …),
so this module stays Qt-free and testable. Key strings use Qt's portable
notation: ``Ctrl`` is ⌘ on macOS, ``Alt`` is ⌥.

The two schemes only disagree on what "save" means. Photoshop's Ctrl+S saves
the *document* (here: the .glitchproj project) and exporting a flat image is a
separate command; the original Glitcher scheme kept Ctrl+S for "save the
rendered image". Everything else is Photoshop-compatible in both.
"""

from __future__ import annotations

DEFAULT_SCHEME = "photoshop"

SCHEME_LABELS = {
    "photoshop": "Photoshop",
    "glitcher": "Glitcher (classic)",
}

COMMON: dict[str, list[str]] = {
    # File
    "open_action": ["Ctrl+O"],
    "explore_action": ["Ctrl+Shift+X"],
    "quit_action": ["Ctrl+Q"],
    # Edit — Ctrl+Alt+Z is Photoshop's legacy "step backward"
    "undo_action": ["Ctrl+Z", "Ctrl+Alt+Z"],
    "redo_action": ["Ctrl+Shift+Z", "Ctrl+Y"],
    "free_transform_action": ["Ctrl+T"],
    "copy_action": ["Ctrl+C"],
    "copy_merged_action": ["Ctrl+Shift+C"],
    "paste_action": ["Ctrl+V"],
    "paste_new_document_action": ["Ctrl+Alt+V"],
    # Tools
    "move_tool_action": ["V"],
    "pan_tool_action": ["H"],
    "brush_tool_action": ["B"],
    "eraser_tool_action": ["E"],
    "fill_tool_action": ["G"],
    "picker_tool_action": ["I"],
    "text_tool_action": ["T"],
    "zoom_tool_action": ["Z"],
    "marquee_tool_action": ["M"],
    "ellipse_marquee_tool_action": ["Shift+M"],
    "lasso_tool_action": ["L"],
    # Select
    "select_all_action": ["Ctrl+A"],
    "deselect_action": ["Ctrl+D"],
    "reselect_action": ["Ctrl+Shift+D"],
    "select_inverse_action": ["Ctrl+Shift+I"],
    "feather_selection_action": ["Shift+F6"],
    "default_colors_action": ["D"],
    # Layer — the Shift+bracket variants are also listed as the braces they
    # produce, since some platforms report the shifted character instead.
    "new_empty_layer_action": ["Ctrl+Shift+N"],
    "duplicate_layer_action": ["Ctrl+J"],
    "merge_down_action": ["Ctrl+E"],
    "flatten_action": ["Ctrl+Shift+E"],
    "layer_forward_action": ["Ctrl+]"],
    "layer_backward_action": ["Ctrl+["],
    "layer_to_front_action": ["Ctrl+Shift+]", "Ctrl+}", "Ctrl+Shift+}"],
    "layer_to_back_action": ["Ctrl+Shift+[", "Ctrl+{", "Ctrl+Shift+{"],
    "select_layer_above_action": ["Alt+]"],
    "select_layer_below_action": ["Alt+["],
    # Image
    "canvas_size_action": ["Ctrl+Alt+C"],
    "levels_action": ["Ctrl+L"],
    "hue_saturation_action": ["Ctrl+U"],
    "desaturate_action": ["Ctrl+Shift+U"],
    "invert_action": ["Ctrl+I"],
    # Edit / View — preferences and the interface scale (applied after a restart)
    "settings_action": ["Ctrl+,"],
    "interface_larger_action": ["Ctrl+Alt+=", "Ctrl+Alt++"],
    "interface_smaller_action": ["Ctrl+Alt+-"],
    "interface_actual_action": ["Ctrl+Alt+0"],
    # View
    "show_guides_action": ["Ctrl+H"],
    "fullscreen_action": ["F", "F11"],
    "toggle_panels_action": ["Tab"],
    # Canvas — Compare/Proof toggles (holding the clean view is a plain key
    # press, not an action: see HOLD_CLEAN_KEYS)
    "compare_action": ["Ctrl+Shift+B"],
    "proof_action": ["Ctrl+Shift+P"],
}

# Held, not toggled: shows the image without its effects while the key is down.
# Backslash is the Photoshop-style key but on an Italian keyboard it needs
# Option+Shift+7, which Qt may deliver as another key — so a plain C is the
# always-reachable alternative. Keep these out of COMMON (they are not
# QActions); tests check they collide with no shortcut.
HOLD_CLEAN_KEYS = ["\\", "C"]

SCHEMES: dict[str, dict[str, list[str]]] = {
    "photoshop": {
        "save_project_action": ["Ctrl+S"],
        "save_project_as_action": ["Ctrl+Shift+S"],
        "save_action": ["Ctrl+Alt+Shift+W", "Ctrl+Alt+Shift+S"],
    },
    "glitcher": {
        "save_project_action": [],
        "save_project_as_action": [],
        "save_action": ["Ctrl+S"],
    },
}


def keymap(scheme: str) -> dict[str, list[str]]:
    """The full action → keys mapping for ``scheme`` (unknown → default)."""
    overrides = SCHEMES.get(scheme, SCHEMES[DEFAULT_SCHEME])
    return {**COMMON, **overrides}


def conflicts(mapping: dict[str, list[str]]) -> dict[str, list[str]]:
    """Keys bound to more than one action — must be empty for every scheme."""
    owners: dict[str, list[str]] = {}
    for action, keys in mapping.items():
        for key in keys:
            owners.setdefault(key.lower(), []).append(action)
    return {key: actions for key, actions in owners.items() if len(actions) > 1}
