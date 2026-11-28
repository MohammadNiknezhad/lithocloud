"""Amendment A12 (session V13): the Preset row with user presets - the list
(engine presets, a separator, the user presets by name), a preset that no
longer fits greyed with its reason and Run still enabled, choose / modify /
reset / replace / delete, the virtual 'preset' field and the grey line, the
Save dialog's refusals, a field that cannot be read, a file that cannot be
read, no project, an import under a user preset, and the remembered form
with its fallback. A fake engine in tmp_path (tests/user_presets_support.py)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from lithocloud.core import FormStateStore
from lithocloud.core.user_presets import local_date
from lithocloud.ui import engine_panel as panel_module
from lithocloud.ui.engine_panel import DELETE_PRESET, NO_PROJECT_TIP, SAVE_AS_PRESET
from lithocloud.ui.preset_dialogs import NOT_FITTING, REPLACE_IT, DeletePresetDialog

from user_presets_support import (  # noqa: F401 - fixtures
    ENGINE_NAME,
    Studio,
    full_values,
    isolated_settings,
    keep_studios,
    no_dialog_left_open,
    preset_entry,
    read_file,
    write_engine,
    write_user_presets,
)

DATE = local_date("2026-11-27T18:04:11Z")
BENCH = preset_entry("Bench 3", "careful", values=full_values(rows=42, mode="b", tag="bench", ratio=0.25,
                                                              careful_note="kept note"))


def studio(qtbot, tmp_path: Path, *entries, **kwargs) -> Studio:
    write_engine(tmp_path)
    if entries:
        write_user_presets(tmp_path / "ws", *entries)
    return Studio(qtbot, tmp_path, **kwargs)


@pytest.fixture()
def confirm_yes(monkeypatch):
    """Delete…'s confirmation answered "Delete"; the asked names are kept."""
    asked: list[str] = []
    monkeypatch.setattr(DeletePresetDialog, "confirm", lambda self, name: asked.append(name) or True)
    return asked


def delete(up: Studio, name: str) -> None:
    up.panel._delete_preset_button.click()
    dialog = up.panel.delete_dialog
    assert dialog is not None
    dialog.select(name)
    dialog.delete_button.click()
    up.qtbot.waitUntil(lambda: up.panel.delete_dialog is None, timeout=5000)


# --------------------------------------------------------------------------- #
# The list
# --------------------------------------------------------------------------- #


def test_without_user_presets_the_row_is_as_before(qtbot, tmp_path: Path) -> None:
    up = studio(qtbot, tmp_path)
    assert up.items() == [("Fast (default)", True), ("Careful", True)]       # no separator
    assert [up.combo.itemData(i) for i in range(up.combo.count())] == ["fast", "careful"]
    assert up.panel.current_preset() == ("fast", False) and up.panel.current_user_preset() is None
    save, remove = up.panel._save_preset_button, up.panel._delete_preset_button
    assert (save.text(), remove.text()) == (SAVE_AS_PRESET, DELETE_PRESET) == ("Save as preset…", "Delete…")
    assert save.isEnabled() and not remove.isEnabled()                       # Delete: there is none
    assert up.panel.user_preset_note() == ""


def test_the_list_is_the_engine_presets_a_separator_then_the_user_presets_by_name(qtbot, tmp_path: Path) -> None:
    gone = preset_entry("zeta")
    gone["values"]["gone_key"] = 1
    up = studio(qtbot, tmp_path, preset_entry("bench"), gone, preset_entry("Alpha"))
    assert up.items() == [("Fast (default)", True), ("Careful", True), ("---", False),
                          ("Alpha", True), ("bench", True), ("zeta", False)]
    assert up.panel.current_preset() == ("fast", False)                     # never applied by itself
    assert up.panel.current_user_preset() is None
    assert up.tip("Alpha") == "Your preset, based on Fast (default)"


def test_a_preset_that_no_longer_fits_is_greyed_with_its_reason_and_run_stays_enabled(qtbot, tmp_path: Path) -> None:
    broken = preset_entry("Broken", values=full_values(rows=5000))
    up = studio(qtbot, tmp_path, broken, preset_entry("Fine"))
    assert ("Broken", False) in up.items()
    tip = up.tip("Broken")
    assert tip.startswith(NOT_FITTING) and "key 'rows'" in tip and "above the maximum 1000" in tip
    up.pick("Broken")                                                        # cannot be chosen
    assert up.panel.current_user_preset() is None and up.panel.current_preset() == ("fast", False)
    assert up.combo.currentText() == "Fast (default)"
    with pytest.raises(ValueError, match="no longer fits"):
        up.panel.choose_user_preset("Broken")
    assert up.panel._run_button.isEnabled() and up.panel._delete_preset_button.isEnabled()
    up.pick("Fine")                                                          # the others are not affected
    assert up.panel.current_user_preset() == "Fine"


def test_a_value_the_form_cannot_hold_greys_it_too(qtbot, tmp_path: Path) -> None:
    """The A11 rule: nothing is clamped or rounded silently - a value whose
    field accepts it but whose box cannot hold it exactly is a reason too."""
    long_site = preset_entry("Long", values=full_values(site="x" * 40000))
    up = studio(qtbot, tmp_path, long_site)
    assert ("Long", False) in up.items()
    assert "key 'site': the form cannot hold a text" in up.tip("Long")


# --------------------------------------------------------------------------- #
# Choose, the virtual field, the grey line, modify, reset
# --------------------------------------------------------------------------- #


def test_choosing_a_user_preset_applies_all_its_values_and_its_base_stays_in_effect(qtbot, tmp_path: Path) -> None:
    up = studio(qtbot, tmp_path, BENCH)
    up.pick("Bench 3")
    assert up.form.values() == BENCH["values"]
    assert up.panel.current_preset() == ("careful", False)                   # the base: what engines get
    assert up.panel.current_user_preset() == "Bench 3"
    assert up.panel._preset_status.text() == "Bench 3"
    assert up.combo.currentText() == "Bench 3"
    assert not up.panel._preset_warning.isHidden()                           # the base preset's warning
    assert up.panel._preset_warning.text() == "Slow: twenty times the rows."
    assert up.panel.user_preset_note() == (
        "Your preset — based on Careful, saved {0} with {1} 2.1.".format(DATE, ENGINE_NAME))


def test_the_virtual_preset_field_holds_the_base_under_a_user_preset(qtbot, tmp_path: Path) -> None:
    on_fast = preset_entry("On fast", "fast", values=full_values(careful_note="hidden under fast"))
    up = studio(qtbot, tmp_path, BENCH, on_fast)
    up.pick("Bench 3")
    assert up.form.preset_name == "careful"
    assert up.form.is_visible("careful_note")                                # careful's row shows
    up.pick("On fast")
    assert up.form.preset_name == "fast" and not up.form.is_visible("careful_note")
    assert up.form.values()["careful_note"] == "hidden under fast"           # hidden, kept (A2)


def test_an_edit_reads_modified_and_reset_reapplies_the_user_preset(qtbot, tmp_path: Path) -> None:
    up = studio(qtbot, tmp_path, BENCH)
    up.pick("Bench 3")
    up.form.widget("rows").setValue(7)
    assert up.panel.current_preset() == ("careful", True)
    assert up.panel._preset_status.text() == "Bench 3 (modified)"
    assert up.panel.current_user_preset() == "Bench 3"
    up.panel._reset_button.click()                                           # Reset to preset
    assert up.form.values() == BENCH["values"]
    assert up.panel.current_preset() == ("careful", False) and up.panel._preset_status.text() == "Bench 3"
    up.form.widget("site").setText("edited")
    up.pick("Bench 3")                                                       # choosing it again
    assert up.form.values() == BENCH["values"] and up.panel._preset_status.text() == "Bench 3"


def test_choosing_an_engine_preset_again_leaves_the_user_preset(qtbot, tmp_path: Path) -> None:
    up = studio(qtbot, tmp_path, BENCH)
    up.pick("Bench 3")
    up.pick("Fast (default)")
    assert up.panel.current_user_preset() is None and up.panel.current_preset() == ("fast", False)
    assert up.form.values()["rows"] == 5 and up.panel.user_preset_note() == ""


def test_the_grey_line_says_a_newer_engine_and_newer_settings(qtbot, tmp_path: Path) -> None:
    old = preset_entry("Old", "careful", version="1.9")
    del old["values"]["point"], old["values"]["careful_note"]                 # saved before the engine had them
    up = studio(qtbot, tmp_path, old)
    up.pick("Old")
    assert up.panel.user_preset_note() == (
        "Your preset — based on Careful, saved {0} with {1} 1.9; the engine is now 2.1. 2 newer "
        "setting(s) take the base preset's values.".format(DATE, ENGINE_NAME))
    assert up.form.values()["careful_note"] == "under careful"               # the base preset's value
    assert up.form.values()["point"] is None                                 # the params default


# --------------------------------------------------------------------------- #
# Save as preset…
# --------------------------------------------------------------------------- #


def test_save_keeps_the_whole_form_and_chooses_the_new_preset_not_modified(qtbot, tmp_path: Path) -> None:
    up = studio(qtbot, tmp_path)
    up.panel.choose_preset("careful")
    up.form.widget("rows").setValue(77)
    up.form.widget("tag").setText("")                                        # required, empty: saved empty
    assert up.panel.current_preset() == ("careful", True)
    up.save_as("  Francon bench 3 ")
    (stored,) = read_file(up.workspace)["presets"]
    assert stored["name"] == "Francon bench 3" and stored["based_on"] == "careful"
    assert stored["engine_version"] == "2.1"
    assert stored["values"] == up.form.values()                               # every field, hidden ones included
    assert set(stored["values"]) == set(up.form.spec.keys)
    assert stored["values"]["tag"] == "" and stored["values"]["careful_note"] == "under careful"
    assert up.panel.current_user_preset() == "Francon bench 3"
    assert up.panel.current_preset() == ("careful", False)                    # chosen, not modified
    assert up.panel._preset_status.text() == "Francon bench 3"
    assert up.combo.currentText() == "Francon bench 3"
    assert up.items()[-2:] == [("---", False), ("Francon bench 3", True)]
    assert up.panel._delete_preset_button.isEnabled()
    assert up.panel._status.text() == "Saved as your preset “Francon bench 3”."


@pytest.mark.parametrize("typed, refusal", [
    ("", "Type a name, 1 to 40 characters."),
    ("x" * 41, "The name is 41 characters long; at most 40."),
    ("careful", "“careful” is the name of one of the engine's presets - choose another."),
    ("FAST", "“FAST” is the name of one of the engine's presets (Fast (default)) - choose another."),
    ("fast (DEFAULT)", "“fast (DEFAULT)” is the name of one of the engine's presets - choose another."),
])
def test_the_save_dialog_says_each_refusal_and_saves_nothing(qtbot, tmp_path: Path, typed: str, refusal: str) -> None:
    up = studio(qtbot, tmp_path)
    up.panel._save_preset_button.click()
    dialog = up.panel.save_dialog
    dialog.set_name(typed)
    assert dialog.message() == refusal and not dialog.save_button.isEnabled()
    dialog.line_edit.returnPressed.emit()                                    # Enter does nothing
    assert up.panel.save_dialog is dialog
    dialog.reject()
    qtbot.waitUntil(lambda: up.panel.save_dialog is None, timeout=5000)
    assert not (up.workspace / "presets").exists()


def test_an_existing_name_asks_replace_it_and_replaces(qtbot, tmp_path: Path) -> None:
    up = studio(qtbot, tmp_path, BENCH, preset_entry("Other"))
    up.panel._save_preset_button.click()
    dialog = up.panel.save_dialog
    dialog.set_name("bench 3")
    assert dialog.message() == "“Bench 3” is already one of your presets. " + REPLACE_IT
    assert dialog.save_button.text() == "Replace" and dialog.save_button.isEnabled()
    dialog.reject()
    qtbot.waitUntil(lambda: up.panel.save_dialog is None, timeout=5000)
    up.form.widget("rows").setValue(3)
    assert not up.form.is_visible("careful_note")                            # hidden under 'fast'
    up.save_as("bench 3", expect_replace=True)
    names = [(item["name"], item["values"]["rows"]) for item in read_file(up.workspace)["presets"]]
    assert names == [("bench 3", 3), ("Other", 5)]                           # in place, once
    assert up.panel.current_user_preset() == "bench 3" and not up.panel.current_preset()[1]
    stored = read_file(up.workspace)["presets"][0]
    assert set(stored["values"]) == set(up.form.spec.keys)                   # the hidden field included
    assert stored["values"] == up.form.values()


def test_saving_under_a_user_preset_keeps_its_base_and_offers_its_name(qtbot, tmp_path: Path) -> None:
    up = studio(qtbot, tmp_path, BENCH)
    up.pick("Bench 3")
    up.form.widget("rows").setValue(43)
    up.panel._save_preset_button.click()
    dialog = up.panel.save_dialog
    assert dialog.name() == "Bench 3" and dialog.save_button.text() == "Replace"
    dialog.set_name("Bench 4")
    dialog.save_button.click()
    qtbot.waitUntil(lambda: up.panel.save_dialog is None, timeout=5000)
    stored = {item["name"]: item for item in read_file(up.workspace)["presets"]}
    assert stored["Bench 4"]["based_on"] == "careful" and stored["Bench 4"]["values"]["rows"] == 43
    assert stored["Bench 3"]["values"]["rows"] == 42                         # untouched


def test_a_field_whose_text_cannot_be_read_refuses_the_save_naming_it(qtbot, tmp_path: Path) -> None:
    up = studio(qtbot, tmp_path)
    up.form.widget("point").boxes[0].setText("1")                            # a partial tuple
    up.panel._save_preset_button.click()
    assert up.panel.save_dialog is None
    assert up.panel._status.text().startswith("Not saved as a preset: ")
    assert "Point" in up.panel._status.text()
    assert not (up.workspace / "presets").exists()


def test_a_name_saved_meanwhile_by_another_studio_is_not_replaced(qtbot, tmp_path: Path) -> None:
    up = studio(qtbot, tmp_path)
    up.panel._save_preset_button.click()
    dialog = up.panel.save_dialog
    dialog.set_name("Shared")
    write_user_presets(up.workspace, preset_entry("shared"))                 # another studio, meanwhile
    dialog.save_button.click()
    qtbot.waitUntil(lambda: up.panel.save_dialog is None, timeout=5000)
    assert "already one of your presets" in up.panel._status.text()
    assert [item["name"] for item in read_file(up.workspace)["presets"]] == ["shared"]
    assert ("shared", True) in up.items()                                    # the list read it again


# --------------------------------------------------------------------------- #
# Delete…
# --------------------------------------------------------------------------- #


def test_delete_lists_every_user_preset_and_removes_one(qtbot, tmp_path: Path, confirm_yes) -> None:
    broken = preset_entry("Broken", based_on="legacy")
    up = studio(qtbot, tmp_path, BENCH, broken, preset_entry("Other"))
    up.panel._delete_preset_button.click()
    assert up.panel.delete_dialog.names() == ["Bench 3", "Broken", "Other"]   # the broken one included
    up.panel.delete_dialog.reject()
    qtbot.waitUntil(lambda: up.panel.delete_dialog is None, timeout=5000)
    delete(up, "Broken")
    assert confirm_yes == ["Broken"]
    assert [item["name"] for item in read_file(up.workspace)["presets"]] == ["Bench 3", "Other"]
    assert ("Broken", False) not in up.items()
    assert up.panel._status.text() == "Deleted your preset “Broken”."


def test_deleting_the_chosen_preset_goes_back_to_its_base_keeping_the_values_modified(
        qtbot, tmp_path: Path, confirm_yes) -> None:
    up = studio(qtbot, tmp_path, BENCH)
    up.pick("Bench 3")
    delete(up, "Bench 3")
    assert up.panel.current_user_preset() is None
    assert up.panel.current_preset() == ("careful", True)
    assert up.panel._preset_status.text() == "careful (modified)"
    assert up.combo.currentText() == "Careful"
    assert up.form.values() == BENCH["values"]                               # the form keeps its values
    assert up.items() == [("Fast (default)", True), ("Careful", True)]
    assert not up.panel._delete_preset_button.isEnabled()                    # none left
    assert up.panel.user_preset_note() == ""


def test_delete_asks_first_and_cancel_deletes_nothing(qtbot, tmp_path: Path) -> None:
    up = studio(qtbot, tmp_path, BENCH)
    before = read_file(up.workspace)
    seen: list[str] = []

    def answer(text: str) -> None:
        box = QApplication.activeModalWidget()
        assert isinstance(box, QMessageBox)
        assert box.textFormat() == Qt.TextFormat.PlainText                   # a name is never markup
        seen.append(box.text())
        next(b for b in box.buttons() if b.text().replace("&", "") == text).click()

    for text in ("Cancel", "Delete"):
        QTimer.singleShot(0, lambda text=text: answer(text))
        up.panel._delete_preset_button.click()
        up.panel.delete_dialog.select("Bench 3")
        up.panel.delete_dialog.delete_button.click()
        if text == "Cancel":
            assert read_file(up.workspace) == before                         # nothing deleted, dialog open
            up.panel.delete_dialog.reject()
        qtbot.waitUntil(lambda: up.panel.delete_dialog is None, timeout=5000)
    assert seen == ["Delete your preset “Bench 3”? This cannot be undone."] * 2
    assert read_file(up.workspace)["presets"] == []


# --------------------------------------------------------------------------- #
# A file that cannot be read; no project
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("raw, said", [("{broken", "cannot be read"),
                                       ('{"schema": 3, "presets": []}', "newer LithoCloud (schema 3)")])
def test_a_file_that_cannot_be_read_is_logged_once_and_save_and_delete_are_refused(
        qtbot, tmp_path: Path, raw: str, said: str) -> None:
    write_engine(tmp_path)
    path = write_user_presets(tmp_path / "ws", raw=raw)
    before = path.read_bytes()
    up = Studio(qtbot, tmp_path)
    up.panel.set_artifacts([])                                               # a rebuild: still one line
    lines = [line for line in up.logs if line.startswith("user presets: ")]
    assert len(lines) == 1 and str(path) in lines[0] and said in lines[0]
    assert up.items() == [("Fast (default)", True), ("Careful", True)]
    assert up.panel._run_button.isEnabled()
    up.panel._save_preset_button.click()
    assert up.panel.save_dialog is None
    assert up.panel._status.text().startswith("Not saved: {0}: ".format(path))
    assert up.panel._delete_preset_button.isEnabled()                        # so its refusal is said
    up.panel._delete_preset_button.click()
    assert up.panel.delete_dialog is None
    assert up.panel._status.text().startswith("Nothing deleted: {0}: ".format(path))
    assert path.read_bytes() == before                                       # left untouched


def test_without_a_project_the_buttons_are_disabled(qtbot, tmp_path: Path) -> None:
    up = studio(qtbot, tmp_path, workspace=False)
    for button in (up.panel._save_preset_button, up.panel._delete_preset_button):
        assert not button.isEnabled() and button.toolTip() == NO_PROJECT_TIP
    assert up.panel.user_presets is None
    assert up.items() == [("Fast (default)", True), ("Careful", True)]


def test_an_action_without_presets_has_no_user_presets(qtbot, tmp_path: Path) -> None:
    up = studio(qtbot, tmp_path, BENCH, action="plain")
    assert up.panel._preset_combo is None and up.panel._save_preset_button is None
    assert up.panel.current_preset() is None and up.panel.current_user_preset() is None


# --------------------------------------------------------------------------- #
# An import under a user preset
# --------------------------------------------------------------------------- #


def test_an_import_under_a_user_preset_keeps_it_chosen_and_modified(qtbot, tmp_path: Path, monkeypatch) -> None:
    up = studio(qtbot, tmp_path, BENCH)
    up.pick("Bench 3")
    picked = tmp_path / "config.json"
    picked.write_text(json.dumps({"values": {**BENCH["values"], "rows": 9}}), encoding="utf-8")
    monkeypatch.setattr(panel_module.QFileDialog, "getOpenFileName", lambda *a: (str(picked), ""))
    with qtbot.waitSignal(up.panel.command_finished, timeout=20000):
        up.panel._import_button.click()
    assert up.form.values()["rows"] == 9
    assert up.panel.current_user_preset() == "Bench 3"
    assert up.panel.current_preset() == ("careful", True)
    assert up.panel._preset_status.text() == "Bench 3 (modified)"


# --------------------------------------------------------------------------- #
# The form remembers (A5)
# --------------------------------------------------------------------------- #


def remembered(qtbot, tmp_path: Path, up: Studio) -> Studio:
    up.panel.save_form_state()
    return Studio(qtbot, tmp_path, store=FormStateStore(up.workspace))


def test_the_chosen_user_preset_is_remembered(qtbot, tmp_path: Path) -> None:
    write_engine(tmp_path)
    write_user_presets(tmp_path / "ws", BENCH)
    up = Studio(qtbot, tmp_path, store=FormStateStore(tmp_path / "ws"))
    up.pick("Bench 3")
    again = remembered(qtbot, tmp_path, up)
    assert again.panel.current_user_preset() == "Bench 3"
    assert again.panel.current_preset() == ("careful", False)
    assert again.panel._preset_status.text() == "Bench 3" and again.combo.currentText() == "Bench 3"
    assert again.form.values() == BENCH["values"] and again.panel.state_note == ""
    state = json.loads((up.workspace / ".lithocloud" / "form_state.json").read_text(encoding="utf-8"))
    assert state["actions"]["upfake/checked"]["preset_user"] == "Bench 3"
    assert state["actions"]["upfake/checked"]["preset"] == "careful"


def test_a_modified_user_preset_is_remembered_modified(qtbot, tmp_path: Path) -> None:
    write_engine(tmp_path)
    write_user_presets(tmp_path / "ws", BENCH)
    up = Studio(qtbot, tmp_path, store=FormStateStore(tmp_path / "ws"))
    up.pick("Bench 3")
    up.form.widget("rows").setValue(11)
    again = remembered(qtbot, tmp_path, up)
    assert again.panel.current_user_preset() == "Bench 3"
    assert again.panel.current_preset() == ("careful", True) and again.form.values()["rows"] == 11


@pytest.mark.parametrize("how", ["gone", "broken"])
def test_a_remembered_user_preset_gone_or_broken_falls_back_to_its_base(qtbot, tmp_path: Path, how: str) -> None:
    write_engine(tmp_path)
    write_user_presets(tmp_path / "ws", BENCH)
    up = Studio(qtbot, tmp_path, store=FormStateStore(tmp_path / "ws"))
    up.pick("Bench 3")
    up.panel.save_form_state()
    if how == "gone":
        write_user_presets(up.workspace)
    else:
        write_user_presets(up.workspace, dict(BENCH, values=dict(BENCH["values"], gone_key=1)))
    again = Studio(qtbot, tmp_path, store=FormStateStore(up.workspace))
    assert again.panel.current_user_preset() is None
    assert again.panel.current_preset() == ("careful", True)                 # its base, "(modified)"
    assert again.panel._preset_status.text() == "careful (modified)"
    assert again.form.values() == BENCH["values"]                            # the remembered values
    assert again.panel.state_note == "1 saved setting was no longer valid and was reset."


def test_the_fallback_reads_modified_even_when_the_values_equal_the_base(qtbot, tmp_path: Path) -> None:
    """Spec 4: a gone user preset falls back to its base "(modified)" - also
    when its values happen to be exactly the base preset's."""
    same = preset_entry("Same", "careful", values=full_values(rows=100, mode="b", tag="c",
                                                              careful_note="under careful"))
    write_engine(tmp_path)
    write_user_presets(tmp_path / "ws", same)
    up = Studio(qtbot, tmp_path, store=FormStateStore(tmp_path / "ws"))
    up.pick("Same")
    up.panel.save_form_state()
    write_user_presets(up.workspace)                                         # gone
    again = Studio(qtbot, tmp_path, store=FormStateStore(up.workspace))
    assert again.panel.current_preset() == ("careful", True)
    assert again.panel._preset_status.text() == "careful (modified)"


def test_a_rebuild_never_switches_the_engine_preset_when_another_studio_rebased_the_user_preset(
        qtbot, tmp_path: Path) -> None:
    """Review V13-1: another studio replaced the chosen 'Bench 3' with one
    based on 'fast'; a refresh keeps 'careful' in effect - the user preset
    is let go, the values stay, "(modified)", counted in the note."""
    up = studio(qtbot, tmp_path, BENCH)
    up.pick("Bench 3")
    write_user_presets(up.workspace, dict(BENCH, based_on="fast"))           # the other studio's Replace
    up.panel.set_artifacts([])                                               # a finished run's refresh
    assert up.panel.current_preset() == ("careful", True)
    assert up.panel.current_user_preset() is None
    assert up.form.preset_name == "careful" and up.form.values() == BENCH["values"]
    assert up.panel.state_note == "1 saved setting was no longer valid and was reset."


@pytest.mark.parametrize("rebased", [False, True])
def test_a_reload_after_another_studio_replaced_the_chosen_preset_never_reads_unmodified(
        qtbot, tmp_path: Path, confirm_yes, rebased: bool) -> None:
    """Review V13-2: deleting another preset reads the file again; the chosen
    one was replaced meanwhile - same base: still chosen, "(modified)"; on
    another base: let go, its old base kept, "(modified)"."""
    up = studio(qtbot, tmp_path, BENCH, preset_entry("Other"))
    up.pick("Bench 3")
    replaced = dict(BENCH, values=dict(BENCH["values"], rows=1))
    if rebased:
        replaced["based_on"] = "fast"
    write_user_presets(up.workspace, replaced, preset_entry("Other"))
    delete(up, "Other")
    assert up.panel.current_preset() == ("careful", True)
    assert up.panel.current_user_preset() == (None if rebased else "Bench 3")
    assert up.form.values() == BENCH["values"] and up.form.preset_name == "careful"


def test_a_dialog_holds_back_a_rebuild_until_it_closes(qtbot, tmp_path: Path) -> None:
    up = studio(qtbot, tmp_path, BENCH)
    form = up.form
    up.panel._save_preset_button.click()
    up.panel.set_artifacts([])                                               # a run ended meanwhile
    assert up.form is form                                                   # held back
    up.panel.save_dialog.reject()
    qtbot.waitUntil(lambda: up.panel.save_dialog is None, timeout=5000)
    assert up.form is not form                                               # the rebuild ran
    up.panel._delete_preset_button.click()
    form = up.form
    up.panel.set_artifacts([])
    assert up.form is form
    up.panel.delete_dialog.reject()
    qtbot.waitUntil(lambda: up.panel.delete_dialog is None, timeout=5000)
    assert up.form is not form


def test_entries_without_a_name_are_said_once_in_the_log(qtbot, tmp_path: Path) -> None:
    write_engine(tmp_path)
    path = write_user_presets(tmp_path / "ws", preset_entry("Good"), {"values": {}})
    up = Studio(qtbot, tmp_path)
    up.panel.set_artifacts([])
    assert [line for line in up.logs if line.startswith("user presets: ")] == [
        "user presets: {0}: 1 entry without a name, not listed (kept in the file)".format(path)]
    assert ("Good", True) in up.items()


def test_a_name_with_markup_is_shown_as_typed(qtbot, tmp_path: Path) -> None:
    up = studio(qtbot, tmp_path, preset_entry("<b>Bench</b> &amp; co"))
    up.pick("<b>Bench</b> &amp; co")
    status = up.panel._preset_status
    assert status.textFormat() == Qt.TextFormat.PlainText and status.text() == "<b>Bench</b> &amp; co"
    assert up.panel._user_note.textFormat() == Qt.TextFormat.PlainText


def test_a_rebuild_of_the_same_action_keeps_the_user_preset(qtbot, tmp_path: Path) -> None:
    up = studio(qtbot, tmp_path, BENCH)
    up.pick("Bench 3")
    up.form.widget("rows").setValue(12)
    up.panel.set_artifacts([])                                               # a finished run's refresh
    assert up.panel.current_user_preset() == "Bench 3"
    assert up.panel.current_preset() == ("careful", True) and up.form.values()["rows"] == 12
    assert up.panel.state_note == ""
