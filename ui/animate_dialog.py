"""Set up an animated export: how many frames, how fast, and what moves.

Mirrors :mod:`glitcher.animate`: optionally reseed every effect frame by frame,
and/or add *tracks* — one parameter of one step modulated by a wave (linear,
sine, triangle, saw, noise, random) between two values. Tracks pick from the
*selected layer's* pipeline, which is the one the Steps panel is already
showing. Several tracks can run at once.
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from glitcher.animate import (
    MAX_CYCLES,
    MAX_FRAMES,
    WAVES,
    AnimationSpec,
    AnimTrack,
    animatable_params,
)
from glitcher.base import IntParam
from glitcher.pipeline import Pipeline
from ui.value_slider import ValueSlider

DEFAULT_MAX_SIDE = 720
WAVE_LABELS = {
    "linear": "Linear ramp",
    "sine": "Sine",
    "triangle": "Triangle",
    "saw": "Sawtooth",
    "noise": "Smooth noise",
    "random": "Random each frame",
}
SEEDED_WAVES = ("noise", "random")
CYCLIC_WAVES = ("sine", "triangle", "saw", "noise")


def _range_slider(param, value: float, label: str) -> ValueSlider:
    integer = isinstance(param, IntParam)
    return ValueSlider(
        param.min, param.max, value, step=param.step, default=value, integer=integer, label=label
    )


class AnimateDialog(QDialog):
    def __init__(
        self,
        pipeline: Pipeline,
        layer_id: str | None,
        *,
        has_seeds: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Animate")
        self.setMinimumWidth(520)
        self._pipeline = pipeline
        self._layer_id = layer_id
        self._has_seeds = has_seeds
        self._tracks: tuple[AnimTrack, ...] = ()
        self._dirty = False  # the track being edited differs from the last one added

        layout = QFormLayout(self)

        self._reseed = QCheckBox("Redraw every effect's Seed each frame")
        self._reseed.setChecked(has_seeds)
        self._reseed.setEnabled(has_seeds)
        self._reseed.toggled.connect(lambda _c: self._refresh_ok())
        layout.addRow(self._reseed)

        self._hint = QLabel()
        self._hint.setWordWrap(True)
        self._hint.setProperty("class", "muted-sm")
        layout.addRow(self._hint)

        self._list = QListWidget()
        self._list.setMaximumHeight(110)
        self._list.setAccessibleName("Animation tracks")
        layout.addRow("Tracks:", self._list)

        self._step_combo = QComboBox()
        for i, step in enumerate(pipeline.steps):
            if animatable_params(step):
                self._step_combo.addItem(f"{i + 1}. {step.effect.label}", i)
        self._step_combo.setAccessibleName("Step")
        self._step_combo.currentIndexChanged.connect(lambda _i: self._refresh_params())
        self._step_combo.currentIndexChanged.connect(lambda _i: self._mark_dirty())
        layout.addRow("Step:", self._step_combo)

        self._param_combo = QComboBox()
        self._param_combo.setAccessibleName("Parameter")
        self._param_combo.currentIndexChanged.connect(lambda _i: self._refresh_range())
        self._param_combo.currentIndexChanged.connect(lambda _i: self._mark_dirty())
        layout.addRow("Parameter:", self._param_combo)

        self._wave_combo = QComboBox()
        for wave in WAVES:
            self._wave_combo.addItem(WAVE_LABELS[wave], wave)
        self._wave_combo.setAccessibleName("Wave")
        self._wave_combo.currentIndexChanged.connect(lambda _i: self._refresh_wave())
        self._wave_combo.currentIndexChanged.connect(lambda _i: self._mark_dirty())
        layout.addRow("Wave:", self._wave_combo)

        # From/To sliders are rebuilt per parameter (the range is the parameter's).
        self._start_box = QVBoxLayout()
        self._end_box = QVBoxLayout()
        self._start_slider = self._end_slider = None
        layout.addRow("From:", self._start_box)
        layout.addRow("To:", self._end_box)

        self._cycles = ValueSlider(1, MAX_CYCLES, 1, integer=True, default=1, label="Cycles")
        self._cycles.valueChanged.connect(lambda _v: self._mark_dirty())
        self._cycles_label = QLabel("Cycles:")
        layout.addRow(self._cycles_label, self._cycles)
        self._seed = ValueSlider(0, 9999, 0, integer=True, default=0, label="Wave seed")
        self._seed.valueChanged.connect(lambda _v: self._mark_dirty())
        self._seed_label = QLabel("Wave seed:")
        layout.addRow(self._seed_label, self._seed)

        buttons_row = QHBoxLayout()
        self._add_btn = QPushButton("Add track")
        self._add_btn.clicked.connect(self._add_track)
        self._remove_btn = QPushButton("Remove selected")
        self._remove_btn.clicked.connect(self._remove_track)
        buttons_row.addWidget(self._add_btn)
        buttons_row.addWidget(self._remove_btn)
        buttons_row.addStretch(1)
        layout.addRow(buttons_row)

        self._pingpong = QCheckBox("Ping-pong linear ramps (play back to the start)")
        self._pingpong.setChecked(True)
        layout.addRow(self._pingpong)

        self._frames_spin = ValueSlider(2, MAX_FRAMES, 24, integer=True, default=24, label="Frames")
        layout.addRow("Frames:", self._frames_spin)

        self._fps_spin = ValueSlider(1, 60, 12, integer=True, default=12, label="Frames per second")
        layout.addRow("Frames per second:", self._fps_spin)

        self._size_spin = ValueSlider(
            64, 4096, DEFAULT_MAX_SIDE, integer=True, default=DEFAULT_MAX_SIDE,
            suffix=" px (longest side)", label="Frame size",
        )
        self._size_spin.setToolTip(
            "Frames render at this size, not full resolution — an animation is many images."
        )
        layout.addRow("Frame size:", self._size_spin)

        self._buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        layout.addRow(self._buttons)

        self._refresh_params()
        self._refresh_wave()
        self._dirty = False
        self._refresh_list()

    # ------------------------------------------------------------- internals

    def _selected_param(self):
        step_index = self._step_combo.currentData()
        if step_index is None:
            return None
        params = animatable_params(self._pipeline.steps[step_index])
        return next((p for p in params if p.name == self._param_combo.currentData()), None)

    def _refresh_params(self) -> None:
        self._param_combo.clear()
        step_index = self._step_combo.currentData()
        if step_index is not None:
            for p in animatable_params(self._pipeline.steps[step_index]):
                self._param_combo.addItem(p.label, p.name)
        self._refresh_range()

    def _refresh_range(self) -> None:
        param = self._selected_param()
        for box, old in ((self._start_box, self._start_slider), (self._end_box, self._end_slider)):
            if old is not None:
                box.removeWidget(old)
                old.hide()
                old.setParent(None)
                old.deleteLater()
        self._start_slider = self._end_slider = None
        can_add = param is not None
        if can_add:
            self._start_slider = _range_slider(param, float(param.min), "From")
            self._end_slider = _range_slider(param, float(param.max), "To")
            for slider in (self._start_slider, self._end_slider):
                slider.valueChanged.connect(lambda _v: self._mark_dirty())
            self._start_box.addWidget(self._start_slider)
            self._end_box.addWidget(self._end_slider)
        self._add_btn.setEnabled(can_add)
        self._apply_tab_order()

    def _refresh_wave(self) -> None:
        wave = self._wave_combo.currentData()
        for w in (self._cycles, self._cycles_label):
            w.setVisible(wave in CYCLIC_WAVES)
        for w in (self._seed, self._seed_label):
            w.setVisible(wave in SEEDED_WAVES)
        self.adjustSize()

    def _track_text(self, track: AnimTrack) -> str:
        step = self._pipeline.steps[track.step_index]
        label = next((p.label for p in step.effect.params if p.name == track.param), track.param)
        cyc = f" x{track.cycles}" if track.wave in CYCLIC_WAVES else ""
        return (f"{track.step_index + 1}. {step.effect.label} - {label}: "
                f"{WAVE_LABELS[track.wave]}{cyc}, {track.start:g} to {track.end:g}")

    def _refresh_list(self) -> None:
        self._list.clear()
        self._list.addItems([self._track_text(t) for t in self._tracks])
        self._remove_btn.setEnabled(bool(self._tracks))
        self._refresh_ok()

    def _mark_dirty(self) -> None:
        self._dirty = self._add_btn.isEnabled()
        self._refresh_ok()

    def _apply_tab_order(self) -> None:
        """Logical Tab chain; the From/To sliders are rebuilt, so it is re-applied."""
        ok = self._buttons.button(QDialogButtonBox.Ok)
        cancel = self._buttons.button(QDialogButtonBox.Cancel)
        chain = [
            self._reseed, self._step_combo, self._param_combo, self._wave_combo,
            self._start_slider, self._end_slider, self._cycles, self._seed,
            self._add_btn, self._remove_btn, self._list, self._pingpong,
            self._frames_spin, self._fps_spin, self._size_spin, ok, cancel,
        ]
        chain = [w for w in chain if w is not None]
        for a, b in zip(chain, chain[1:]):
            self.setTabOrder(a, b)

    def accept(self) -> None:
        if self._dirty:  # a track set up but never added: don't drop it silently
            self._add_track()
        super().accept()

    def _refresh_ok(self) -> None:
        reseeding = self._reseed.isChecked() and self._has_seeds
        ok = reseeding or bool(self._tracks) or self._dirty
        if not self._step_combo.count() and not self._has_seeds:
            hint = "Nothing to animate: no effect has a Seed and no step has a numeric parameter."
        elif not self._has_seeds:
            hint = "No effect here has a Seed to redraw — add a track to animate."
        elif self._dirty:
            hint = "The track being edited is added when you press OK (or press Add track)."
        elif self._tracks:
            hint = "Each track modulates its parameter across the frames."
        else:
            hint = "Reseeding advances every Seed one step per frame; tracks can add more."
        self._hint.setText(hint)
        self._buttons.button(QDialogButtonBox.Ok).setEnabled(ok)

    def _add_track(self) -> None:
        param = self._selected_param()
        if param is None or self._start_slider is None:
            return
        wave = self._wave_combo.currentData()
        track = AnimTrack(
            step_index=self._step_combo.currentData(),
            param=param.name,
            wave=wave,
            start=self._start_slider.value(),
            end=self._end_slider.value(),
            cycles=int(self._cycles.value()),
            seed=int(self._seed.value()),
            layer_id=self._layer_id,
        )
        self._tracks = self._tracks + (track,)
        self._dirty = False
        self._refresh_list()

    def _remove_track(self) -> None:
        row = self._list.currentRow()
        if 0 <= row < len(self._tracks):
            self._tracks = self._tracks[:row] + self._tracks[row + 1:]
            self._refresh_list()

    # ------------------------------------------------------------------- out

    def spec(self) -> AnimationSpec:
        reseeding = self._reseed.isChecked() and self._has_seeds
        return AnimationSpec(
            frames=int(self._frames_spin.value()),
            fps=int(self._fps_spin.value()),
            mode="reseed" if reseeding or not self._tracks else "tracks",
            pingpong=self._pingpong.isChecked(),
            layer_id=self._layer_id,
            tracks=self._tracks,
        )

    def max_side(self) -> int:
        return int(self._size_spin.value())

