"""Editor for the user's own moods (D3): per-effect weights, intensity, steps, live preview.

All validation is the core's (:func:`glitcher.user_moods.validate_mood_data` /
``save_user_mood``); this dialog only shows its messages. Built-in moods are never
edited: they can only be a starting point ("Start from").
"""

from __future__ import annotations

import re
from pathlib import Path
from collections import defaultdict
from dataclasses import replace

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox, QDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)

from glitcher.mood import Mood, generate_pipeline
from glitcher.registry import all_effects
import glitcher.user_moods as user_moods
from glitcher.user_moods import (
    MAX_LABEL_LEN, MAX_USER_STEPS, MAX_WEIGHT, UserMoodDef, UserMoodError,
    all_moods, save_user_mood, validate_mood_data,
)
from ui.value_slider import ValueSlider
from ui.workers import SurpriseWorker

PREVIEW_SEEDS = (1, 2, 3, 4)
PREVIEW_DEBOUNCE_MS = 350
PREVIEW_W, PREVIEW_H = 150, 100
WEIGHT_STEP = 0.05  # the slider covers the core's whole range 0..MAX_WEIGHT
BLANK = "(blank)"
_DRAFT_ID = "draft"


def existing_ids(directory: Path | None = None) -> set[str]:
    """File ids present in the moods folder, valid or not (an invalid file still owns its name)."""
    directory = user_moods.DEFAULT_USER_MOODS_DIR if directory is None else directory
    try:
        return {p.stem for p in directory.glob("*.json")}
    except OSError:
        return set()


def slug_for(label: str, taken: set[str]) -> str:
    """A free file id for ``label`` (lowercase, ``[a-z0-9_-]``, at most 40 characters)."""
    base = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:34] or "mood"
    candidate, n = base, 2
    while candidate in taken:
        candidate = f"{base}_{n}"
        n += 1
    return candidate


class MoodEditorDialog(QDialog):
    """``existing``: a user mood to edit in place; ``start_from``: a mood id (built-in or
    user) whose values seed a *new* mood; ``thumb``: RGBA array for the preview strip."""

    def __init__(
        self,
        existing: UserMoodDef | None = None,
        start_from: str | None = None,
        thumb: np.ndarray | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._existing = existing
        self._thumb = thumb
        self.saved_mood_id: str | None = None
        self._worker: SurpriseWorker | None = None
        self._rerun = False
        self._touched = False  # no error shown before the user changes something
        self._exact: dict[str, float] = {}  # loaded weights a slider cannot show exactly
        self._taken = existing_ids()
        self._moods = all_moods()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(PREVIEW_DEBOUNCE_MS)
        self._timer.timeout.connect(self._start_preview)
        self.setModal(True)
        self.setWindowTitle(
            "Edit mood" if existing else ("Duplicate as new mood" if start_from else "New mood")
        )
        self._build()
        seed = existing.to_mood() if existing else self._moods.get(start_from or "")
        if seed is not None:
            self._apply_mood(seed, keep_label=False)
            if existing is None:
                self._label_edit.setText(f"Copy of {seed.label}"[:MAX_LABEL_LEN])
                self._start_combo.setCurrentIndex(self._start_combo.findData(seed.id))
        self._refresh()

    # ------------------------------------------------------------------ build

    def _build(self) -> None:
        root = QHBoxLayout(self)
        root.setSpacing(16)
        root.addLayout(self._build_effects(), 3)
        root.addLayout(self._build_settings(), 2)

    def _build_effects(self) -> QVBoxLayout:
        col = QVBoxLayout()
        col.addWidget(QLabel("Effect weights (0 = never picked)"))
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search effects")
        self._search.setClearButtonEnabled(True)
        self._search.textChanged.connect(self._apply_filter)
        col.addWidget(self._search)

        by_cat: dict[str, list] = defaultdict(list)
        for cls in all_effects():
            if not cls.name.startswith("custom_"):  # the core accepts built-in effects only
                by_cat[cls.category].append(cls)
        self._sliders: dict[str, ValueSlider] = {}
        self._rows: dict[str, QLabel] = {}
        self._headers: dict[str, QLabel] = {}
        self._cat_members: dict[str, list[str]] = {}
        self._search_text: dict[str, str] = {}
        inner = QWidget()
        grid = QGridLayout(inner)
        grid.setContentsMargins(4, 4, 8, 4)
        grid.setVerticalSpacing(4)
        grid.setColumnStretch(1, 1)
        row = 0
        for category, classes in sorted(by_cat.items()):
            header = QLabel(category)
            header.setProperty("class", "muted")
            grid.addWidget(header, row, 0, 1, 2)
            self._headers[category] = header
            self._cat_members[category] = [c.name for c in classes]
            row += 1
            for cls in classes:
                name_label = QLabel(cls.label)
                name_label.setTextFormat(Qt.PlainText)
                name_label.setToolTip(cls.description)
                slider = ValueSlider(0, MAX_WEIGHT, 0, step=WEIGHT_STEP, default=0, label=f"{cls.label} weight")
                slider.valueChanged.connect(lambda _v, n=cls.name: self._weight_touched(n))
                grid.addWidget(name_label, row, 0)
                grid.addWidget(slider, row, 1)
                self._sliders[cls.name] = slider
                self._rows[cls.name] = name_label
                self._search_text[cls.name] = f"{cls.label} {cls.name}".lower()
                row += 1
        grid.setRowStretch(row, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(inner)
        scroll.setMinimumWidth(340)
        col.addWidget(scroll, 1)
        return col

    def _build_settings(self) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(8)
        col.addWidget(QLabel("Name"))
        self._label_edit = QLineEdit()
        self._label_edit.setMaxLength(MAX_LABEL_LEN)
        self._label_edit.setPlaceholderText("My mood")
        self._label_edit.textChanged.connect(self._changed)
        col.addWidget(self._label_edit)

        col.addWidget(QLabel("Start from"))
        self._start_combo = QComboBox()
        self._start_combo.setAccessibleName("Start from mood")
        self._start_combo.addItem(BLANK, None)
        for mood in self._moods.values():
            self._start_combo.addItem(mood.label, mood.id)
        self._start_combo.setEnabled(self._existing is None)
        self._start_combo.activated.connect(self._on_start_from)
        col.addWidget(self._start_combo)

        self._int_lo = self._slider_row(col, "Intensity low", 0, 100, 20, "%", self._on_int_lo)
        self._int_hi = self._slider_row(col, "Intensity high", 0, 100, 80, "%", self._on_int_hi)
        self._steps_lo = self._slider_row(col, "Steps min", 1, MAX_USER_STEPS, 1, "", self._on_steps_lo)
        self._steps_hi = self._slider_row(col, "Steps max", 1, MAX_USER_STEPS, 3, "", self._on_steps_hi)

        col.addWidget(QLabel("Preview (seeds 1-4)"))
        grid = QGridLayout()
        grid.setSpacing(6)
        self._previews: list[QLabel] = []
        for i in range(len(PREVIEW_SEEDS)):
            tile = QLabel()
            tile.setAlignment(Qt.AlignCenter)
            tile.setFixedSize(PREVIEW_W, PREVIEW_H)
            tile.setProperty("class", "muted-sm")
            self._previews.append(tile)
            grid.addWidget(tile, i // 2, i % 2)
        col.addLayout(grid)

        self._error = QLabel()
        self._error.setProperty("class", "error")
        self._error.setWordWrap(True)
        self._error.setTextFormat(Qt.PlainText)
        col.addWidget(self._error)
        col.addStretch(1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self._save_button = QPushButton("Save")
        self._save_button.setProperty("class", "primary")
        self._save_button.setDefault(True)
        self._save_button.clicked.connect(self._on_save)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        buttons.addWidget(self._save_button)
        col.addLayout(buttons)
        return col

    def _slider_row(self, col, text, lo, hi, value, suffix, slot) -> ValueSlider:
        row = QHBoxLayout()
        label = QLabel(text)
        label.setMinimumWidth(96)
        slider = ValueSlider(lo, hi, value, integer=True, suffix=suffix, label=text)
        slider.valueChanged.connect(slot)
        row.addWidget(label)
        row.addWidget(slider, 1)
        col.addLayout(row)
        return slider

    # --------------------------------------------------------- linked ranges

    def _on_int_lo(self, v: float) -> None:
        if v > self._int_hi.value():
            self._int_hi.setValue(v)
        self._changed()

    def _on_int_hi(self, v: float) -> None:
        if v < self._int_lo.value():
            self._int_lo.setValue(v)
        self._changed()

    def _on_steps_lo(self, v: float) -> None:
        if v > self._steps_hi.value():
            self._steps_hi.setValue(v)
        self._changed()

    def _on_steps_hi(self, v: float) -> None:
        if v < self._steps_lo.value():
            self._steps_lo.setValue(v)
        self._changed()

    def _apply_filter(self, text: str) -> None:
        needle = text.strip().lower()
        for category, names in self._cat_members.items():
            shown = [n for n in names if needle in self._search_text[n]]
            for n in names:
                self._rows[n].setVisible(n in shown)
                self._sliders[n].setVisible(n in shown)
            self._headers[category].setVisible(bool(shown))

    # ------------------------------------------------------------ data <-> UI

    def _on_start_from(self) -> None:
        mood_id = self._start_combo.currentData()
        mood = Mood(_DRAFT_ID, "", {}, (0.2, 0.8), (1, 3)) if mood_id is None else self._moods[mood_id]
        self._apply_mood(mood, keep_label=True)
        self._changed()

    def _apply_mood(self, mood: Mood, keep_label: bool) -> None:
        self._exact = {}
        for name, slider in self._sliders.items():
            weight = float(mood.weights.get(name, 0))
            slider.setValue(weight)
            if slider.value() != weight:  # finer than the slider's precision: keep the real value
                self._exact[name] = weight
        self._int_lo.setValue(round(mood.intensity[0] * 100))
        self._int_hi.setValue(round(mood.intensity[1] * 100))
        self._steps_lo.setValue(mood.step_range[0])
        self._steps_hi.setValue(min(mood.step_range[1], MAX_USER_STEPS))
        if not (keep_label and self._label_edit.text()):
            self._label_edit.setText(mood.label)

    def _weight_touched(self, name: str) -> None:
        self._exact.pop(name, None)
        self._changed()

    def _file_id(self) -> str:
        if self._existing is not None:
            return self._existing.id
        return slug_for(self._label_edit.text(), self._taken)

    def _payload(self) -> dict:
        return {
            "id": self._file_id(),
            "label": self._label_edit.text(),
            "weights": {n: w for n, s in self._sliders.items() if (w := self._exact.get(n, s.value())) > 0},
            "intensity": [self._int_lo.value() / 100, self._int_hi.value() / 100],
            "step_range": [int(self._steps_lo.value()), int(self._steps_hi.value())],
            "created_at": self._existing.created_at if self._existing else "",
        }

    def _validate(self) -> UserMoodDef | None:
        """The core's validation; its message goes inline (once the user has touched
        something). ``None`` when invalid."""
        try:
            definition = validate_mood_data(self._payload())
        except UserMoodError as exc:
            self._error.setText(str(exc) if self._touched else "")
            return None
        self._error.setText("")
        return definition

    def _changed(self, *_: object) -> None:
        self._touched = True
        self._refresh()

    def _refresh(self) -> None:
        valid = self._validate() is not None
        self._save_button.setEnabled(valid)
        if valid:
            self._timer.start()
        else:
            self._timer.stop()

    # ---------------------------------------------------------------- preview

    def _start_preview(self) -> None:
        if self._thumb is None:
            for tile in self._previews:
                tile.setText("Open an image\nto preview")
            return
        if self._worker is not None:  # one at a time; re-run with the newest values when done
            self._rerun = True
            return
        definition = self._validate()
        if definition is None:
            return
        draft = replace(definition, id=_DRAFT_ID).to_mood()
        moods = {draft.id: draft}
        candidates = [generate_pipeline(draft.id, s, moods=moods) for s in PREVIEW_SEEDS]  # no rendering here
        worker = SurpriseWorker(candidates, self._thumb, self)
        worker.succeeded.connect(self._on_preview)
        worker.failed.connect(self._on_preview_failed)
        worker.finished.connect(self._on_worker_finished)
        self._worker = worker
        worker.start()

    def _on_preview(self, items: list) -> None:
        padded = list(items) + [None] * (len(self._previews) - len(items))
        for tile, item in zip(self._previews, padded):
            if item is None:
                tile.clear()
                continue
            tile.setPixmap(
                QPixmap.fromImage(item[1]).scaled(tile.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            )

    def _on_preview_failed(self, message: str) -> None:
        for tile in self._previews:
            tile.clear()
        self._error.setText(message)

    def _on_worker_finished(self) -> None:
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.deleteLater()
        if self._rerun:
            self._rerun = False
            self._timer.start()

    def done(self, result: int) -> None:  # noqa: N802 (Qt naming)
        self._timer.stop()
        self._rerun = False
        if self._worker is not None:
            self._worker.wait()
        super().done(result)

    # ------------------------------------------------------------------- save

    def _on_save(self) -> None:
        definition = self._validate()
        if definition is None:
            return
        try:
            save_user_mood(definition, overwrite=self._existing is not None)
        except UserMoodError as exc:
            self._error.setText(f"Could not save: {exc}")
            return
        self.saved_mood_id = definition.mood_id
        self._taken = existing_ids()
        self.accept()
