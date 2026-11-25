"""Amendment A11 (2026-11-25): Import... - the engine reads a picked file;
its values replace the form like a preset ("<name> (modified)"), its notes
are shown; its refusal is shown unchanged and nothing changes; a command
that could not run is one line. The import is a real subprocess
(tests/preflight_fake.py)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase

from lithocloud.ui import engine_panel as panel_module

from preflight_fake import Fake, isolated_settings, no_dialog_left_open  # noqa: F401 - fixtures


@pytest.fixture()
def fake(qtbot, tmp_path: Path) -> Fake:
    return Fake(qtbot, tmp_path)


def picked(tmp_path: Path, content, name: str = "site config é.json") -> Path:
    folder = tmp_path / "configs here"
    folder.mkdir(exist_ok=True)
    path = folder / name
    path.write_text(json.dumps(content), encoding="utf-8")
    return path


def do_import(fake: Fake, monkeypatch, path: Path | None):
    monkeypatch.setattr(panel_module.QFileDialog, "getOpenFileName",
                        lambda *a: (str(path) if path else "", ""))
    if path is None:
        fake.panel._import_button.click()
        return None
    with fake.qtbot.waitSignal(fake.panel.command_finished, timeout=20000) as blocker:
        fake.panel._import_button.click()
    return blocker.args[0]


def test_the_button_is_shown_only_for_an_action_with_import_config(qtbot, tmp_path: Path) -> None:
    fake = Fake(qtbot, tmp_path)
    button = fake.panel._import_button
    assert button.isVisible() and button.isEnabled() and button.text() == "Import..."
    for action in ("needs_input", "plain"):
        fake.panel._action_combo.setCurrentIndex([a.id for a in fake.engine.actions].index(action))
        assert not button.isVisible()


def test_values_replace_the_form_like_a_preset(fake: Fake, tmp_path: Path, monkeypatch) -> None:
    form = fake.form
    form.widget("site").setText("Typed site")
    form.widget("big").setValue(99)
    fake.panel.choose_preset("basic")
    form.widget("ratio").setValue(0.25)
    path = picked(tmp_path, {"answer": {"values": {"rows": 321, "site": "Imported site",
                                                     "point": [1.5, 2.5]},
                                          "notes": ["Read 3 values.", "'big' is not in the file:\n  it keeps its default."]}})
    outcome = do_import(fake, monkeypatch, path)
    assert outcome.kind == "import" and outcome.status == "done"
    values = form.values()
    assert values["rows"] == 321 and values["site"] == "Imported site" and values["point"] == [1.5, 2.5]
    assert values["ratio"] == 0.5 and values["big"] == 5                 # the rest: params defaults
    assert fake.panel.current_preset() == ("basic", True)
    assert fake.panel._preset_status.text() == "basic (modified)"
    assert fake.panel._status.text() == "Imported site config é.json."
    dialog = fake.panel.import_dialog
    assert dialog is not None and dialog.isVisible()
    assert dialog.headline.text() == "Imported site config é.json. The engine notes:"
    assert dialog.texts() == ["Read 3 values.", "'big' is not in the file:\n  it keeps its default."]
    labels = dialog.items.labels()
    assert labels[1].font() == QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    assert all(label.textFormat() == Qt.TextFormat.PlainText for label in labels)
    dialog.close_button.click()
    assert fake.panel.import_dialog is None
    assert fake.seen()[0] == {"kind": "import", "file": str(path)}       # the picked file, spaces and all
    assert fake.checks() == [] and fake.sent == []


def test_values_without_notes_need_no_dialog(fake: Fake, tmp_path: Path, monkeypatch) -> None:
    do_import(fake, monkeypatch, picked(tmp_path, {"answer": {"values": {"rows": 7}}}))
    assert fake.form.values()["rows"] == 7 and fake.panel.import_dialog is None


def test_the_preset_key_of_a_runs_params_is_ignored(fake: Fake, tmp_path: Path, monkeypatch) -> None:
    do_import(fake, monkeypatch, picked(tmp_path, {"answer": {"values": {"rows": 8, "preset": "other"}}}))
    assert fake.form.values()["rows"] == 8
    assert fake.panel.current_preset() == ("basic", True)               # the preset row is not changed


def test_the_engines_refusal_is_shown_unchanged_and_nothing_changes(fake: Fake, tmp_path: Path,
                                                                    monkeypatch) -> None:
    fake.form.widget("rows").setValue(55)
    before = fake.form.raw_values()
    preset_before = fake.panel.current_preset()
    text = "Not a config file:\n  line 3: 'K' must be a whole number <here> & there"
    do_import(fake, monkeypatch, picked(tmp_path, {"answer": {"error": text}}))
    assert fake.form.raw_values() == before and fake.panel.current_preset() == preset_before
    dialog = fake.panel.import_dialog
    assert dialog.windowTitle() == "Import refused - Checked action"
    assert dialog.headline.text() == "The engine refused site config é.json:"
    assert dialog.texts() == [text]
    assert fake.panel._status.text() == "The engine refused site config é.json - nothing changed."
    dialog.reject()


def test_values_the_params_refuse_refuse_the_whole_import(fake: Fake, tmp_path: Path, monkeypatch) -> None:
    before = fake.form.raw_values()
    do_import(fake, monkeypatch, picked(tmp_path, {"answer": {"values": {
        "rows": 3, "rowz": 1, "case": "nope"}}}))
    assert fake.form.raw_values() == before
    dialog = fake.panel.import_dialog
    assert dialog.texts()[0].startswith("key 'rowz' is not a field of the action's params")
    assert dialog.texts()[1].startswith("key 'case': case: 'nope' is not one of ")
    assert len(dialog.texts()) == 2
    assert fake.panel._status.text() == "The engine's values for site config é.json were refused - nothing changed."
    dialog.reject()


def test_a_value_the_form_cannot_hold_refuses_the_import(fake: Fake, tmp_path: Path, monkeypatch) -> None:
    before = fake.form.raw_values()
    do_import(fake, monkeypatch, picked(tmp_path, {"answer": {"values": {"rows": 3, "ratio": 0.1234567}}}))
    assert fake.form.raw_values() == before
    assert fake.panel.import_dialog.texts() == [
        "key 'ratio': the form cannot hold 0.1234567 - its box shows 6 decimals"]
    fake.panel.import_dialog.reject()


@pytest.mark.parametrize(
    "content, reason",
    [
        ({"exit": 2}, "the command exited with code 2"),
        ({"answer": {"values": {}, "error": "x"}}, "import.json must hold either 'values' or 'error', not both"),
        ({"answer": []}, "import.json must hold an object, got a list"),
    ],
)
def test_an_import_that_could_not_run_is_one_line(fake: Fake, tmp_path: Path, monkeypatch, content,
                                                  reason: str) -> None:
    before = fake.form.raw_values()
    outcome = do_import(fake, monkeypatch, picked(tmp_path, content))
    assert outcome.status == "failed" and outcome.reason == reason
    assert fake.form.raw_values() == before and fake.panel.import_dialog is None
    assert fake.panel._status.text() == "The import could not run: {0} - nothing changed.".format(reason)
    assert "the import could not run: " + reason in fake.logs


def test_an_import_can_be_cancelled(qtbot, fake: Fake, tmp_path: Path, monkeypatch) -> None:
    before = fake.form.raw_values()
    path = picked(tmp_path, {"sleep": 30, "answer": {"values": {"rows": 2}}})
    monkeypatch.setattr(panel_module.QFileDialog, "getOpenFileName", lambda *a: (str(path), ""))
    with qtbot.waitSignal(fake.panel.command_started, timeout=5000):
        fake.panel._import_button.click()
    assert fake.panel.busy_text() == "Reading the config file..." and not fake.panel._import_button.isEnabled()
    with qtbot.waitSignal(fake.panel.command_finished, timeout=20000):
        fake.panel._busy_cancel.click()
    assert fake.panel._status.text() == "The import was cancelled - nothing changed."
    assert fake.form.raw_values() == before


def test_no_file_picked_does_nothing(fake: Fake, monkeypatch) -> None:
    kinds: list[str] = []
    fake.panel.command_started.connect(kinds.append)
    do_import(fake, monkeypatch, None)
    assert kinds == []


def test_an_import_needs_neither_a_valid_form_nor_a_filled_required_field(fake: Fake, tmp_path: Path,
                                                                         monkeypatch) -> None:
    """Its template does not use {params_file}: a broken form can be
    replaced by an import (Mohammad, 2026-11-25)."""
    fake.form.widget("point").boxes[0].setText("1")                     # a partial tuple
    fake.form.widget("site").setText("")
    do_import(fake, monkeypatch, picked(tmp_path, {"answer": {"values": {"site": "S", "point": [3, 4]}}}))
    assert fake.form.values()["point"] == [3.0, 4.0] and fake.form.values()["site"] == "S"


def test_the_saved_settings_note_is_cleared(fake: Fake, tmp_path: Path, monkeypatch) -> None:
    fake.panel._set_note(2)
    assert fake.panel.state_note
    do_import(fake, monkeypatch, picked(tmp_path, {"answer": {"values": {}}}))
    assert fake.panel.state_note == ""


# -- review of V8 ---------------------------------------------------------------------- #


def test_every_bad_key_is_named_those_the_form_cannot_hold_too(fake: Fake, tmp_path: Path, monkeypatch) -> None:
    before = fake.form.raw_values()
    do_import(fake, monkeypatch, picked(tmp_path, {"answer": {"values": {"rows": 0, "ratio": 0.1234567}}}))
    assert fake.form.raw_values() == before
    assert fake.panel.import_dialog.texts() == [
        "key 'rows': rows: 0 is below the minimum 1",
        "key 'ratio': the form cannot hold 0.1234567 - its box shows 6 decimals",
    ]
    fake.panel.import_dialog.reject()


def test_a_refresh_during_an_import_keeps_its_line(qtbot, fake: Fake, tmp_path: Path, monkeypatch) -> None:
    path = picked(tmp_path, {"exit": 2})
    monkeypatch.setattr(panel_module.QFileDialog, "getOpenFileName", lambda *a: (str(path), ""))
    with qtbot.waitSignal(fake.panel.command_finished, timeout=20000):
        fake.panel._import_button.click()
        fake.panel.set_artifacts([])                                     # a job finished meanwhile
    assert fake.panel._status.text() == "The import could not run: the command exited with code 2 - nothing changed."
