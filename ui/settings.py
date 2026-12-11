"""The settings registry: every user preference in one typed table (D59).

``SETTINGS`` is the single source of truth — the Settings dialog is generated
from it (same principle as ``ParamPanel``), and adding an option is one line
here. ``coerce`` is pure (no Qt, never raises) so bad stored values fall back
to the default instead of crashing at startup; reading and writing go through
``QSettings`` using the *same key strings* the app used before the registry
existed (``ui/dark_theme``, ``ui/keymap``, ``window/show_guides``), so nothing
is lost on upgrade.

Internal keys that are *not* options (window geometry/state, recent lists,
autosave timestamp) are deliberately absent.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QObject, QSettings, Signal

from ui.explorer.keys import LEGACY_SETTINGS, merge_legacy
from ui.keymap import DEFAULT_SCHEME, SCHEME_LABELS

ORGANIZATION = "image_glitcher"
APPLICATION = "Image Glitcher"

KINDS = ("bool", "int", "float", "choice", "str", "secret", "path", "action")

SECTIONS = (
    "General",
    "Interface",
    "Editing",
    "Files & Autosave",
    "Export",
    "Keyboard",
    "Image Sources",  # the image explorer (WP6)
    "Advanced",
)

SCALE_KEY = "ui/scale"
SCALE_CHOICES = (80, 90, 100, 110, 125, 150, 175, 200)
DEFAULT_SCALE = 100


@dataclass(frozen=True)
class Setting:
    key: str
    default: Any
    kind: str
    label: str
    section: str
    help: str = ""
    minimum: float | None = None
    maximum: float | None = None
    # (stored value, label shown) pairs — only for kind == "choice".
    choices: tuple[tuple[Any, str], ...] = ()
    restart: bool = False  # takes effect only after a restart


SETTINGS: tuple[Setting, ...] = (
    # ------------------------------------------------------------ Interface
    Setting(
        SCALE_KEY, DEFAULT_SCALE, "choice", "Interface size", "Interface",
        "Scales every control, label and icon; takes effect after a restart. Larger sizes need a "
        "larger screen: at 200% a 1280\u00d7800 screen has the room of a 640\u00d7400 one.",
        choices=tuple((s, f"{s}%") for s in SCALE_CHOICES), restart=True,
    ),
    Setting("ui/dark_theme", True, "bool", "Dark theme", "Interface",
            "Use the dark palette; turn off for the light one."),
    Setting("ui/follow_system_theme", False, "bool", "Follow system theme", "Interface",
            "Switch between the dark and light palette together with the operating system."),
    Setting("ui/reduce_motion", False, "bool", "Reduce motion", "Interface",
            "Skip animated transitions."),
    Setting("window/show_guides", True, "bool", "Show guides", "Interface",
            "Draw the selected-layer outline and the mask overlay on the canvas."),
    # -------------------------------------------------------------- Editing
    Setting(
        "editing/preview_max_side", 1024, "choice", "Preview resolution", "Editing",
        "Longest side, in pixels, of the live preview. Lower is faster, higher is sharper; "
        "exports always render at full resolution.",
        choices=tuple((s, f"{s} px") for s in (512, 1024, 1536, 2048)),
    ),
    Setting("editing/history_limit", 50, "int", "Undo steps (limit)", "Editing",
            "How many undo steps are kept. Takes effect after a restart.",
            minimum=20, maximum=500, restart=True),
    Setting("editing/new_effects_use_selection", True, "bool",
            "New effects use the selection", "Editing",
            "When a selection is active, a newly added effect is limited to it."),
    # ------------------------------------------------------ Files & Autosave
    Setting("files/autosave_enabled", True, "bool", "Autosave", "Files & Autosave",
            "Periodically save a recovery copy of the open project."),
    Setting("files/autosave_minutes", 3, "int", "Autosave interval (minutes)", "Files & Autosave",
            "Minutes between recovery saves.", minimum=1, maximum=30),
    Setting("files/recent_max", 10, "int", "Recent files kept", "Files & Autosave",
            "How many entries File ▸ Open Recent remembers.", minimum=5, maximum=30),
    Setting("files/clear_recent", None, "action", "Clear recent files", "Files & Autosave",
            "Forget every entry in File ▸ Open Recent."),
    # --------------------------------------------------------------- Export
    Setting(
        "export/default_format", "png", "choice", "Default format", "Export",
        "Format suggested by Export Image and Batch Export.",
        choices=(("png", "PNG"), ("jpg", "JPEG"), ("webp", "WebP"), ("tiff", "TIFF")),
    ),
    Setting("export/jpeg_quality", 90, "int", "JPEG quality", "Export",
            "Starting quality in the Export Options dialog (JPEG and WebP).",
            minimum=50, maximum=100),
    Setting("export/keep_metadata", False, "bool", "Keep EXIF metadata", "Export",
            "Copy the camera, date and GPS location of the opened photo into exported files. "
            "Off by default: exports carry no metadata. Starting state of the Export Options "
            "checkbox (Save Image As only)."),
    # ------------------------------------------------------------- Keyboard
    Setting("ui/keymap", DEFAULT_SCHEME, "choice", "Shortcut scheme", "Keyboard",
            "Photoshop and the classic scheme differ only in what Ctrl+S saves.",
            choices=tuple(SCHEME_LABELS.items())),
    # -------------------------------------------------------- Image Sources
    Setting("explorer/fetch_on_start", True, "bool", "Fetch featured images at launch",
            "Image Sources", "Load a fresh page of featured images from the enabled sources when "
            "the app opens (cached results are reused until they expire)."),
    Setting("explorer/refresh_hours", 6, "int", "Refresh featured every (hours)", "Image Sources",
            "How long fetched results are reused before asking the sources again "
            "(Pixabay always keeps them at least 24 h, as its terms require).",
            minimum=1, maximum=48),
    Setting("explorer/min_width", 2000, "choice", "Minimum image width", "Image Sources",
            "Hide images narrower than this. Sources that do not report a size are kept.",
            choices=tuple((w, f"{w} px") for w in (1000, 2000, 3000))),
    Setting("explorer/safe_search", True, "bool", "Safe search", "Image Sources",
            "Ask sources to leave out mature content."),
    Setting("explorer/enable_aic", True, "bool", "Art Institute of Chicago", "Image Sources",
            "Public-domain artworks (CC0). No key needed."),
    Setting("explorer/enable_nasa", True, "bool", "NASA Images", "Image Sources",
            "Space and Earth imagery. No key needed."),
    Setting("explorer/enable_wikimedia", True, "bool", "Wikimedia Commons", "Image Sources",
            "Only CC0, public domain, CC BY and CC BY-SA files. No key needed."),
    Setting("explorer/enable_picsum", True, "bool", "Lorem Picsum", "Image Sources",
            "Random photos, no categories. No key needed."),
    Setting("explorer/enable_openverse", False, "bool", "Openverse", "Image Sources",
            "Slow and limited to 5 requests/hour without credentials, so it is never used at "
            "launch unless its client ID and secret are in the API keys file."),
    Setting("explorer/enable_unsplash", True, "bool", "Unsplash", "Image Sources",
            "Needs your own free Access Key (unsplash.com/developers) in the API keys file."),
    Setting("explorer/enable_pexels", True, "bool", "Pexels", "Image Sources",
            "Needs your own free API key (pexels.com/api) in the API keys file."),
    Setting("explorer/enable_pixabay", True, "bool", "Pixabay", "Image Sources",
            "Needs your own free API key (pixabay.com/api/docs) in the API keys file; images "
            "are 1280 px unless Pixabay approved your account for full resolution."),
    Setting("explorer/open_keys_file", None, "action", "Open API keys file", "Image Sources",
            "Keys are never stored in Settings. Creates ~/.image_glitcher/explorer_keys.json "
            "if missing and opens it (set IMAGE_GLITCHER_KEYS_FILE to use another path); fill in the JSON: "
            '{"unsplash": "...", "pexels": "...", "pixabay": "...", "openverse_client_id": "...", '
            '"openverse_client_secret": "..."}. Sources without a key stay off.'),
    Setting("explorer/cache_mb", 300, "int", "Thumbnail cache size (MB)", "Image Sources",
            "Least recently used thumbnails are deleted beyond this size.",
            minimum=100, maximum=2000),
    Setting("explorer/cache_dir", "", "path", "Cache folder", "Image Sources",
            "Where responses, thumbnails and downloaded images live. Empty = "
            "~/.image_glitcher/explorer.", restart=True),
    Setting("explorer/clear_cache", None, "action", "Clear image cache", "Image Sources",
            "Delete cached responses and thumbnails (downloaded images are kept)."),
    # ------------------------------------------------------------- Advanced
    Setting("advanced/open_log_folder", None, "action", "Open log folder", "Advanced",
            "Show the folder that holds the error log."),
    Setting("advanced/reset_layout", None, "action", "Reset layout", "Advanced",
            "Restore the default panel and toolbar arrangement."),
    Setting("advanced/reset_all", None, "action", "Reset all settings…", "Advanced",
            "Return every option in this dialog to its default (asks first)."),
)

BY_KEY: dict[str, Setting] = {s.key: s for s in SETTINGS}


def in_section(section: str) -> tuple[Setting, ...]:
    return tuple(s for s in SETTINGS if s.section == section)


# ----------------------------------------------------------------- coercion

_TRUE = {"true", "1", "yes", "on"}
_FALSE = {"false", "0", "no", "off"}


def _as_number(raw: Any, integer: bool) -> float | int | None:
    if isinstance(raw, bool):
        return None
    try:
        number = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    if integer:
        return int(number) if number.is_integer() else None
    return number


def coerce(setting: Setting, raw: Any) -> Any:
    """``raw`` as a valid value of ``setting``; anything wrong (type, range,
    unknown choice) yields the default. Never raises."""
    default = setting.default
    kind = setting.kind
    if kind == "action":
        return None
    if kind == "bool":
        if isinstance(raw, bool):
            return raw
        text = str(raw).strip().lower()
        return True if text in _TRUE else False if text in _FALSE else default
    if kind in ("int", "float"):
        number = _as_number(raw, integer=kind == "int")
        if number is None:
            return default
        if setting.minimum is not None and number < setting.minimum:
            return default
        if setting.maximum is not None and number > setting.maximum:
            return default
        return number
    if kind == "choice":
        # QSettings may hand an int back as "100"; compare as text, return the real value.
        return next((value for value, _label in setting.choices if str(raw) == str(value)), default)
    # str / secret / path
    return raw if isinstance(raw, str) else default


# ----------------------------------------------------------------------- IO


def get(key: str, store: QSettings | None = None) -> Any:
    """Current value of ``key`` (default when unset or invalid). ``store`` is
    only for reading before the ``QApplication`` exists (see ``ui/app.py``)."""
    setting = BY_KEY[key]
    return coerce(setting, (store or QSettings()).value(key, setting.default))


def scale_environment(percent: Any, environ: Mapping[str, str]) -> dict[str, str]:
    """The environment variables to set so Qt starts at ``percent`` scale —
    none when the user already chose one in the environment (theirs wins) or
    the scale is 100%."""
    if "QT_SCALE_FACTOR" in environ or percent == DEFAULT_SCALE:
        return {}
    return {"QT_SCALE_FACTOR": f"{percent / 100:g}"}


class SettingsManager(QObject):
    """Writes go through here so the rest of the app can react live:
    ``changed(key)`` fires only when the stored value actually changes."""

    changed = Signal(str)

    def set(self, key: str, value: Any) -> None:
        new = coerce(BY_KEY[key], value)
        if new == get(key):
            return
        QSettings().setValue(key, new)
        self.changed.emit(key)

    def reset_all(self) -> None:
        """Every option back to its default; each one that changed is announced."""
        for setting in SETTINGS:
            if setting.kind == "action":
                continue
            before = get(setting.key)
            QSettings().remove(setting.key)
            if get(setting.key) != before:
                self.changed.emit(setting.key)
        for legacy_key in LEGACY_SETTINGS:  # pre-file API keys: not registry rows, but "reset" clears them
            QSettings().remove(legacy_key)


def migrate_legacy_keys(store: QSettings | None = None) -> None:
    """One-off, run at startup: API keys once saved in QSettings move to the keys file (never
    overwriting values already there) and are then removed from QSettings. If the file cannot
    be updated the old values stay for the next launch."""
    store = store or QSettings()
    found = {LEGACY_SETTINGS[k]: store.value(k) for k in LEGACY_SETTINGS if store.contains(k)}
    if not found:
        return
    if merge_legacy({name: value for name, value in found.items() if isinstance(value, str)}):
        for key in LEGACY_SETTINGS:
            store.remove(key)


_manager: SettingsManager | None = None


def manager() -> SettingsManager:
    global _manager
    if _manager is None:
        _manager = SettingsManager()
    return _manager
