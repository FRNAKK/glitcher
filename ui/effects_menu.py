"""Shared "+ Add effect" menu builder — grouped by category.

Used by both ``ui/main_window.py`` and ``ui/custom_effect_editor.py`` (two
independent "+ Add effect" menus, same flat-list-of-25 problem — see
CLAUDE.md D24 for why duplicating this logic across files is worth avoiding).
"""

from __future__ import annotations

from typing import Callable, Sequence

import numpy as np
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QMenu, QWidget

from glitcher import EFFECT_CATEGORIES, all_effects

from ui.effect_preview_popup import EffectPreviewPopup
from ui.image_io import downscale_for_preview
from ui.image_qt import array_to_qimage

THUMBNAIL_MAX_SIDE = 48
HOVER_PREVIEW_MAX_SIDE = 220


def compute_effect_thumbnails(source: np.ndarray) -> dict[str, QIcon]:
    """One small QIcon per registered effect, rendered at its default values
    against a downscale of ``source`` — for the "+ Add effect" menu.

    Synchronous but bounded (all ~38 effects at 48px total well under 200ms
    measured) and meant to be cached by the caller, keyed on the source that
    produced it — see ``MainWindow._ensure_effect_thumbnails`` and
    ``CustomEffectEditorDialog``'s twin, both computed once per image/layer
    rather than per menu-open.
    # ponytail: if the effect count or a default's cost grows enough for this
    # to be felt on click, move it to a QThread the same way PreviewWorker
    # already does for the live preview.
    """
    thumb = downscale_for_preview(source, THUMBNAIL_MAX_SIDE)
    icons: dict[str, QIcon] = {}
    for cls in all_effects():
        effect = cls()
        try:
            out = effect.apply(thumb, effect.default_values())
        except Exception:  # noqa: BLE001 — that effect just gets no icon
            continue
        icons[cls.name] = QIcon(QPixmap.fromImage(array_to_qimage(out)))
    return icons


def _add_actions(
    menu: QMenu,
    classes: list[type],
    on_pick: Callable[[type], None],
    thumbnails: dict[str, QIcon],
) -> None:
    for cls in classes:
        action = menu.addAction(cls.label)
        action.setData(cls)  # read back by the hover-preview popup, see below
        icon = thumbnails.get(cls.name)
        if icon is not None:
            action.setIcon(icon)
        action.triggered.connect(lambda _checked=False, c=cls: on_pick(c))


def _wire_hover_preview(menu: QMenu, submenus: list[QMenu], preview_source: np.ndarray, parent: QWidget) -> None:
    """The menu's 48px icon is a hint, not enough to judge an effect by —
    show a bigger render next to whichever item the mouse is over. Rendered
    lazily per hovered effect (not upfront for all ~38) and cached for the
    life of this one menu instance."""
    popup = EffectPreviewPopup(parent)
    preview_img = downscale_for_preview(preview_source, HOVER_PREVIEW_MAX_SIDE)
    cache: dict[str, tuple[QPixmap, str]] = {}

    def on_hovered(action) -> None:
        cls = action.data()
        if cls is None:  # a category header, not a leaf effect
            popup.hide()
            return
        cached = cache.get(cls.name)
        if cached is None:
            effect = cls()
            try:
                out = effect.apply(preview_img, effect.default_values())
            except Exception:  # noqa: BLE001 — no preview for that one effect
                popup.hide()
                return
            pixmap = QPixmap.fromImage(array_to_qimage(out))
            cached = (pixmap, effect.description)
            cache[cls.name] = cached
        pixmap, description = cached
        popup.show_preview(pixmap, cls.label, description)

    for submenu in submenus:
        submenu.hovered.connect(on_hovered)
    menu.aboutToHide.connect(popup.hide)


def build_effects_menu(
    parent: QWidget,
    on_pick: Callable[[type], None],
    recent_names: Sequence[str] = (),
    thumbnails: dict[str, QIcon] | None = None,
    preview_source: np.ndarray | None = None,
) -> QMenu:
    """A QMenu with one submenu per :data:`EFFECT_CATEGORIES` present among
    the registered effects, each listing its effects; ``on_pick(cls)`` fires
    when one is chosen. Categories are skipped if empty.

    ``recent_names`` (most-recent first, from :mod:`ui.recent_effects`) adds a
    "Recent" section at the top — with 30+ effects across 6 categories,
    reusing the last one you picked shouldn't need a category lookup.
    ``thumbnails`` (from :func:`compute_effect_thumbnails`) sets a small icon
    per action where available; omitted entries just get no icon.
    ``preview_source``, if given, adds a bigger hover preview popup next to
    whichever effect the mouse is currently over.
    """
    thumbnails = thumbnails or {}
    menu = QMenu(parent)
    by_name = {cls.name: cls for cls in all_effects()}
    recent = [by_name[n] for n in recent_names if n in by_name]
    submenus: list[QMenu] = []

    if recent:
        recent_menu = menu.addMenu("Recent")
        _add_actions(recent_menu, recent, on_pick, thumbnails)
        submenus.append(recent_menu)
        menu.addSeparator()

    grouped: dict[str, list[type]] = {}
    for cls in all_effects():
        grouped.setdefault(cls.category, []).append(cls)
    for category in EFFECT_CATEGORIES:
        classes = grouped.get(category)
        if not classes:
            continue
        submenu = menu.addMenu(category)
        _add_actions(submenu, classes, on_pick, thumbnails)
        submenus.append(submenu)

    if preview_source is not None:
        _wire_hover_preview(menu, submenus, preview_source, parent)

    return menu
