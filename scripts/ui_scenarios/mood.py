"""Mood panel: a saved user mood in the combo, Intensity + Auto, Generate with it,
recipe round trip over every slider position, paste leaves the controls alone.
The user moods live in a throwaway folder, never in ~/.image_glitcher/moods."""

from PySide6.QtCore import Qt

import glitcher.user_moods as user_moods
from glitcher.mood import MOODS, intensity_window, parse_recipe_full
from glitcher.user_moods import UserMoodDef, save_user_mood


def run(h):
    w = h.w
    user_moods.DEFAULT_USER_MOODS_DIR = h.tmp / "moods"
    save_user_mood(
        UserMoodDef(
            id="neon_tape",
            label="Neon Tape",
            weights={"rgb_shift": 3, "scanlines": 2, "glow": 2, "vhs_tape": 1},
            intensity=(0.3, 0.7),
            step_range=(2, 3),
        )
    )
    h.load("people.png")
    combo = w._mood_combo
    combo.reload()
    items = [(combo.itemText(i), combo.itemData(i)) for i in range(combo.count())]
    builtin = [(m.label, m.id) for m in MOODS.values()]
    h.check("combo = built-ins in order, one separator, then the user mood",
            items == builtin + [("", None), ("Neon Tape", "user_neon_tape")])
    h.check("the separator is a real separator item", combo.itemData(len(builtin), Qt.AccessibleDescriptionRole) == "separator")

    combo.select("user_neon_tape")
    w._seed_spin.setValue(42)
    w._on_generate_pipeline()
    h.pump(1.0)
    names = {s.effect.name for s in w._pipeline.steps}
    h.check("Generate uses the user mood",
            2 <= len(w._pipeline.steps) <= 3 and names <= {"rgb_shift", "scanlines", "glow", "vhs_tape"})
    text = w._recipe_edit.text()
    h.check("recipe of a user mood carries its content hash", text.startswith("user_neon_tape@") and text.endswith(":42"))
    w._mood_dock.show()
    w._mood_dock.raise_()
    h.pump(0.3)
    # progressive disclosure: Generate / Surprise me in sight, the fine controls folded away
    h.check("Generate and Surprise me visible, seed/recipe folded under More options",
            w._generate_button.isVisible() and w._surprise_button.isVisible()
            and not w._seed_spin.isVisible() and not w._recipe_edit.isVisible())
    w._mood_more.set_expanded(True)
    h.pump(0.3)
    h.check("More options shows seed, intensity and recipe",
            w._seed_spin.isVisible() and w._intensity_slider.isVisible() and w._recipe_edit.isVisible())
    h.shot("mood_user_auto", w._mood_dock)

    w._intensity_auto.setChecked(False)
    bad = []
    for pos in range(101):
        w._intensity_slider.setValue(pos)
        w._on_generate_pipeline()
        got = parse_recipe_full(w._recipe_edit.text(), user_moods.all_moods()).intensity
        if got != intensity_window(pos / 100):
            bad.append(pos)
    h.check("recipe reproduces the intensity at all 101 slider positions", not bad)

    w._intensity_slider.setValue(20)
    w._on_generate_pipeline()
    h.pump(1.0)
    first = [dict(s.values) for s in w._pipeline.steps]
    h.shot("mood_user_intensity", w._mood_dock)

    pasted = "user_neon_tape:7:0.1-0.9"
    w._recipe_edit.setText(pasted)
    w._on_recipe_submitted()
    h.check("pasted recipe is used with its exact range", w._recipe_edit.text().endswith(":7:0.1-0.9"))
    h.check("…and leaves Auto and the slider alone",
            not w._intensity_auto.isChecked() and w._intensity_slider.value() == 20)
    w._seed_spin.setValue(42)
    w._on_generate_pipeline()
    h.check("next Generate still uses the slider (20%)",
            first == [dict(s.values) for s in w._pipeline.steps] and w._recipe_edit.text().endswith(":42:0.0-0.45"))

    save_user_mood(
        UserMoodDef(id="neon_tape", label="Neon Tape", weights={"glow": 1, "rgb_shift": 1},
                    intensity=(0.3, 0.7), step_range=(1, 2))
    )
    w._recipe_edit.setText(text)
    w._on_recipe_submitted()
    h.check("an edited mood warns when an old recipe is loaded", "changed" in w.statusBar().currentMessage())

    n = len(w._pipeline.steps)
    w._recipe_edit.setText("user_ghost:1")
    w._on_recipe_submitted()
    h.check("unknown user mood reports an error, pipeline kept",
            len(w._pipeline.steps) == n and "unknown mood" in w.statusBar().currentMessage())
