"""Mood editor: create a 2-effect mood -> in the combo -> Generate uses only those effects;
edit, duplicate, delete (selected one falls back), a built-in is not editable, validation
errors inline, nothing written outside the throwaway moods folder. Previews come from a worker."""

import glitcher.user_moods as user_moods
from glitcher.mood import MOODS
from PySide6.QtWidgets import QApplication
from ui.mood_editor import MoodEditorDialog


def run(h):
    w = h.w
    moods_dir = h.tmp / "moods_editor"  # own folder: the `mood` scenario leaves files in h.tmp/moods
    user_moods.DEFAULT_USER_MOODS_DIR = moods_dir
    h.load("people.png")
    h.pump(0.5)
    combo = w._mood_combo
    first_id = combo.itemData(0)

    # built-in selected: Delete disabled, Edit opens a copy
    h.check("Delete is disabled on a built-in", not w._mood_delete_button.isEnabled())

    # --- new mood with exactly two effects
    dlg = MoodEditorDialog(thumb=w._preview_source, parent=w)
    dlg.setWindowTitle("New mood")
    dlg.resize(900, 640)
    dlg.show()
    h.pump(0.3)
    h.check("a fresh dialog shows no error and Save is disabled", dlg._error.text() == "" and not dlg._save_button.isEnabled())
    dlg._label_edit.setText("Two Fx")
    h.check("after the first change the core's message is shown", dlg._error.text() != "")
    dlg._sliders["glow"]._set(5)
    dlg._sliders["rgb_shift"]._set(2)
    dlg._steps_lo._set(1)
    dlg._steps_hi._set(2)
    h.pump(0.3)
    h.check("valid draft clears the error and enables Save", dlg._error.text() == "" and dlg._save_button.isEnabled())
    dlg._int_lo._set(90)
    dlg._int_hi._set(40)
    h.check("intensity Low <= High is kept", dlg._int_lo.value() <= dlg._int_hi.value())
    dlg._int_lo._set(20)
    dlg._int_hi._set(80)
    dlg._steps_hi._set(4)
    h.check("steps max above the pool size shows the core's message", "exceeds" in dlg._error.text())
    dlg._steps_hi._set(2)
    h.pump(1.5)
    h.check("previews arrive from the worker", all(t.pixmap() is not None and not t.pixmap().isNull() for t in dlg._previews))
    dlg._search.setText("glow")
    h.check("search hides other effects", not dlg._rows["rgb_shift"].isVisibleTo(dlg) and dlg._rows["glow"].isVisibleTo(dlg))
    dlg._search.setText("")
    h.shot("dialog", dlg)
    dlg._on_save()
    h.check("saved under the throwaway folder only", [p.name for p in moods_dir.iterdir()] == ["two_fx.json"])
    h.check("dialog reports the new id", dlg.saved_mood_id == "user_two_fx")
    dlg.close()

    # --- via the window: combo gets the mood, Generate uses only its effects
    combo.select("user_two_fx")
    h.check("mood appears in the combo", combo.currentData() == "user_two_fx")
    h.check("Delete enabled on a user mood", w._mood_delete_button.isEnabled())
    for seed in (1, 2, 3, 4, 5):
        w._seed_spin.setValue(seed)
        w._on_generate_pipeline()
        names = {s.effect.name for s in w._pipeline.steps}
        h.check(f"Generate seed {seed} uses only the two effects", names <= {"glow", "rgb_shift"} and names)

    # --- edit keeps the id and updates the file
    existing = user_moods.load_user_mood("two_fx")
    edit = MoodEditorDialog(existing=existing, thumb=None, parent=w)
    edit.show()
    h.pump(0.2)
    edit._label_edit.setText("Two Fx v2")
    edit._sliders["scanlines"].setValue(1)
    edit._on_save()
    h.check("edit rewrites the same file", [p.name for p in moods_dir.iterdir()] == ["two_fx.json"]
            and user_moods.load_user_mood("two_fx").label == "Two Fx v2"
            and "scanlines" in user_moods.load_user_mood("two_fx").weights)
    edit.close()

    # --- built-in as a start: "Duplicate as new", the built-in is untouched
    before = repr(MOODS)  # deep: weights/intensity/steps of every Mood
    dup = MoodEditorDialog(start_from=first_id, thumb=None, parent=w)
    h.check("built-in opens as 'Duplicate as new'", "Duplicate" in dup.windowTitle())
    dup._on_save()
    h.check("duplicate is a new user file, built-ins unchanged",
            len(list(moods_dir.iterdir())) == 2 and repr(MOODS) == before)
    dup.close()

    # --- save failure: read-only target gives a clear message, no crash
    bad = MoodEditorDialog(start_from=first_id, thumb=None, parent=w)
    user_moods.DEFAULT_USER_MOODS_DIR = moods_dir / "two_fx.json" / "nope"  # parent is a file
    bad._on_save()
    h.check("save error is shown inline", bad._error.text().startswith("Could not save"))
    bad.close()
    user_moods.DEFAULT_USER_MOODS_DIR = moods_dir

    # --- weights beyond 10 or finer than the slider survive Edit + Save untouched
    exotic = {"glow": 50.0, "rgb_shift": 5.0, "scanlines": 0.25, "vhs_tape": 0.333}
    user_moods.save_user_mood(user_moods.UserMoodDef(
        id="exotic", label="Exotic", weights=exotic, intensity=(0.25, 0.75), step_range=(1, 3)))
    rt = MoodEditorDialog(existing=user_moods.load_user_mood("exotic"), thumb=None, parent=w)
    rt._on_save()
    h.check("round-trip of {50, 5, 0.25, 0.333} is identical",
            user_moods.load_user_mood("exotic").weights == dict(sorted(exotic.items())))
    rt.close()

    # --- an invalid file still owns its name: the new mood gets a free id
    (moods_dir / "broken.json").write_text("not json")
    clash = MoodEditorDialog(thumb=None, parent=w)
    clash._label_edit.setText("Broken")
    clash._sliders["glow"]._set(3)
    clash._steps_hi._set(1)
    clash._on_save()
    h.check("collision with an invalid file picks another id", clash.saved_mood_id == "user_broken_2")
    clash.close()

    # --- a hostile label is shown as plain text in the delete confirmation
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QMessageBox
    user_moods.save_user_mood(user_moods.UserMoodDef(
        id="evil", label="<img src=file:///etc/x.png>", weights={"glow": 1}, intensity=(0.2, 0.8), step_range=(1, 1)))
    seen = []
    real_exec = QMessageBox.exec

    def fake_exec(box):
        seen.append((box.textFormat(), box.text()))
        box.button(QMessageBox.Yes).click()
        return 0

    QMessageBox.exec = fake_exec  # the scenario's delete confirmations: answer Yes, record the box
    try:
        combo.reload()
        combo.select("user_evil")
        w._on_delete_mood()
    except BaseException:
        QMessageBox.exec = real_exec
        raise
    h.check("delete confirmation is PlainText and carries the label",
            len(seen) == 1 and seen[0][0] == Qt.PlainText and "<img src=file:///etc/x.png>" in seen[0][1])
    h.check("…and the mood was deleted", not (moods_dir / "evil.json").exists())

    # --- delete the selected mood through the window handler (harness answers Yes)
    combo.reload()
    combo.select("user_two_fx")
    w._on_delete_mood()
    h.check("deleted mood falls back to a built-in", combo.currentData() in MOODS)
    h.check("…with a message", "deleted" in w.statusBar().currentMessage())
    h.check("file is gone", not (moods_dir / "two_fx.json").exists())
    w._generate(None)  # still works after the fallback
    h.check("Generate works after the fallback", len(w._pipeline.steps) > 0)

    # --- the mood section with the new buttons
    w._mood_dock.show()
    w._mood_dock.raise_()
    h.pump(0.3)
    h.shot("mood_dock", w._mood_dock)
    QApplication.processEvents()
    QMessageBox.exec = real_exec
