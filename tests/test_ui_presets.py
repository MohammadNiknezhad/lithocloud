"""Presets in the shell (Amendment A4, 2026-11-09): the form's virtual 'preset'
field and edit signal, and the engine panel's Preset row - default applied on
load, apply with hidden values kept, the warning line, "(modified)", the row
across an action switch (remembered since amendment A5, 2026-11-21), and what
the run request carries.

A synthetic engine in tmp_path keeps these independent of the real _demo
presets (which have their own tests in test_ui_engine_panel.py).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication, QComboBox, QLabel

from lithocloud.core import ParamSpec, load_manifest
from lithocloud.ui.engine_panel import EnginePanel
from lithocloud.ui.job_runner import JobRequest
from lithocloud.ui.param_form import ParamForm

MANIFEST = """
id: fixture
name: Fixture engine
version: 1.0.0
actions:
  - id: run
    label: Run (has presets)
    outputs:
      - {key: result, type: table}
    params: params_run.json
    presets: presets_run.json
  - id: plain
    label: Plain (no presets)
    outputs:
      - {key: result, type: table}
    params: params_run.json
run:
  command: "{python} -m fixture {action} --params {params_file} --out {run_dir}"
  cwd: .
"""

PARAMS = {
    "version": 2,
    "fields": [
        {"key": "voxel", "label": "Voxel size (m)", "type": "float", "default": 0.05,
         "min": 0.001, "max": 5.0},
        {"key": "iters", "label": "Iterations", "type": "int", "default": 30, "min": 1},
        {"key": "method", "label": "Method", "type": "choice", "default": "centroid",
         "choices": ["centroid", "nearest"]},
        {"key": "note", "label": "Careful-only note", "type": "str", "default": "",
         "visible_when": {"field": "preset", "in": ["careful"]}},
    ],
}

PRESETS = {
    "schema": 1,
    "default": "fast",
    "presets": {
        # sets 'note', a field hidden under this very preset: hidden values are kept
        "fast": {"label": "Fast (default)", "values": {"voxel": 0.1, "iters": 5, "note": "fast-note"}},
        "careful": {
            "label": "Careful",
            "warning": "Slow: ten times the iterations.",
            "values": {"voxel": 0.01, "iters": 100, "method": "nearest"},
        },
    },
}


def write_engine(root: Path, presets: dict | None = PRESETS) -> Path:
    folder = root / "engines" / "fixture"
    folder.mkdir(parents=True)
    (folder / "engine.yaml").write_text(MANIFEST, encoding="utf-8")
    (folder / "params_run.json").write_text(json.dumps(PARAMS), encoding="utf-8")
    if presets is not None:
        (folder / "presets_run.json").write_text(json.dumps(presets), encoding="utf-8")
    return folder


@pytest.fixture()
def panel(qtbot, tmp_path: Path) -> EnginePanel:
    widget = EnginePanel()
    qtbot.addWidget(widget)
    widget.set_engines([load_manifest(write_engine(tmp_path))])
    return widget


def shown(form: ParamForm, key: str) -> bool:
    label = form.label_widget(key)
    return form.widget(key).isVisibleTo(form) and (label is None or label.isVisibleTo(form))


def labels_in(panel: EnginePanel) -> list[str]:
    # a rebuild deleteLater()s the previous rows: flush them before looking
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    return [w.text() for w in panel._detail_host.findChildren(QLabel)]


# --------------------------------------------------------------------------- #
# ParamForm: the virtual field and the edit signal
# --------------------------------------------------------------------------- #


def test_the_form_exposes_the_virtual_preset_field(qtbot) -> None:
    form = ParamForm(ParamSpec.from_dict(PARAMS))
    qtbot.addWidget(form)
    form.show()
    assert form.preset_name is None
    assert not shown(form, "note")                       # no preset: the gated row is hidden
    form.set_preset_name("careful")
    assert shown(form, "note")
    form.set_preset_name("fast")
    assert not shown(form, "note")
    assert "preset" not in form.values()                 # never a value of the form
    assert form.spec.uses_preset


def test_a_real_field_named_preset_is_left_to_the_form(qtbot) -> None:
    """A params file WITHOUT presets may declare 'preset' itself (unchanged
    behaviour): the form reads that real widget, and set_preset_name never
    overrides it."""
    spec = ParamSpec.from_dict(
        {
            "version": 2,
            "fields": [
                {"key": "preset", "label": "Preset", "type": "choice", "default": "a",
                 "choices": ["a", "b"]},
                {"key": "x", "label": "X", "type": "int", "default": 1,
                 "visible_when": {"field": "preset", "in": ["b"]}},
            ],
        }
    )
    form = ParamForm(spec)
    qtbot.addWidget(form)
    form.show()
    assert form.preset_name is None and not form.spec.uses_preset
    assert not shown(form, "x")                      # the real combo is on "a"
    form.set_preset_name("b")                        # the virtual name must not win over the real field
    assert not shown(form, "x")
    form.widget("preset").setCurrentIndex(1)         # the real controller shows the row
    assert shown(form, "x")
    assert form.values() == {"preset": "b", "x": 1}  # here 'preset' IS a value: the real field


def test_value_edited_reports_operator_edits_only(qtbot) -> None:
    form = ParamForm(ParamSpec.from_dict(PARAMS))
    qtbot.addWidget(form)
    edits: list[str] = []
    form.value_edited.connect(edits.append)

    form.set_values({"voxel": 0.2, "iters": 7, "note": "x"})   # programmatic: silent
    assert edits == []
    form.widget("iters").setValue(8)
    form.widget("method").setCurrentIndex(1)
    form.widget("note").setText("typed")
    assert edits == ["iters", "method", "note"]


# --------------------------------------------------------------------------- #
# EnginePanel: the Preset row
# --------------------------------------------------------------------------- #


def test_the_default_preset_is_applied_on_load(panel: EnginePanel) -> None:
    assert panel.current_action().id == "run"
    assert panel.current_preset() == ("fast", False)
    combo = panel._preset_combo
    assert isinstance(combo, QComboBox)
    assert [combo.itemText(i) for i in range(combo.count())] == ["Fast (default)", "Careful"]
    assert [combo.itemData(i) for i in range(combo.count())] == ["fast", "careful"]
    assert panel._preset_status.text() == "fast"
    assert panel._preset_warning.isHidden()                       # 'fast' has no warning
    form = panel.form
    assert form.values() == {"voxel": 0.1, "iters": 5, "method": "centroid", "note": "fast-note"}
    assert form.preset_name == "fast"
    assert not shown(form, "note")                                # hidden under 'fast'...
    assert form.values()["note"] == "fast-note"                   # ...but its value is kept (A2)
    assert panel._run_button.isEnabled()


def test_choosing_a_preset_applies_it_and_shows_its_warning(panel: EnginePanel) -> None:
    panel.form.widget("iters").setValue(9)                        # an edit, then a new preset
    panel.choose_preset("careful")

    form = panel.form
    assert panel.current_preset() == ("careful", False)           # the edit flag is cleared
    assert panel._preset_status.text() == "careful"
    assert not panel._preset_warning.isHidden()
    assert panel._preset_warning.text() == "Slow: ten times the iterations."
    # the preset's values, and every other field back at the params default
    assert form.values() == {"voxel": 0.01, "iters": 100, "method": "nearest", "note": ""}
    assert shown(form, "note")                                    # gated row toggled by the virtual field

    panel.choose_preset("fast")
    assert panel._preset_warning.isHidden()
    assert not shown(form, "note")
    assert form.values()["note"] == "fast-note"


def test_an_edit_marks_the_preset_modified_until_it_is_chosen_again(panel: EnginePanel) -> None:
    panel.form.widget("voxel").setValue(0.3)
    assert panel.current_preset() == ("fast", True)
    assert panel._preset_status.text() == "fast (modified)"
    panel.form.widget("iters").setValue(6)                        # stays modified, no double suffix
    assert panel._preset_status.text() == "fast (modified)"

    # picking the SAME entry again re-applies it (the combo's 'activated' signal)
    panel._preset_combo.activated.emit(panel._preset_combo.currentIndex())
    assert panel.current_preset() == ("fast", False)
    assert panel._preset_status.text() == "fast"
    assert panel.form.values()["voxel"] == 0.1 and panel.form.values()["iters"] == 5


def test_switching_action_rebuilds_the_row_and_remembers_it(panel: EnginePanel) -> None:
    """A4: the row belongs to the action - an action without presets has none.
    A5 (2026-11-21) replaced "switching action resets the row": coming back,
    the action shows the preset and the values it was left with."""
    panel.form.widget("voxel").setValue(0.3)
    panel.choose_preset("careful")
    panel.form.widget("iters").setValue(1)
    assert panel.current_preset() == ("careful", True)

    panel._action_combo.setCurrentIndex(1)                        # 'plain': no presets
    assert panel.current_action().id == "plain"
    assert panel.current_preset() is None
    assert panel._preset_combo is None
    assert "Preset" not in labels_in(panel)
    assert panel.form.values() == panel.form.spec.defaults()      # plain defaults, nothing applied
    assert not shown(panel.form, "note")                          # the gated row stays hidden

    panel._action_combo.setCurrentIndex(0)                        # back: as it was left (A5)
    assert panel.current_preset() == ("careful", True)
    assert panel._preset_status.text() == "careful (modified)"
    assert panel.form.values()["iters"] == 1
    assert shown(panel.form, "note")                              # 'careful' shows its gated row again

    panel.reset_form()                                            # 'Reset to preset': the chosen preset, fresh
    assert panel.current_preset() == ("careful", False)
    assert panel.form.values()["iters"] == 100


def test_the_run_request_carries_the_preset_and_the_modified_flag(panel: EnginePanel) -> None:
    captured: list[JobRequest] = []
    panel.run_requested.connect(captured.append)

    panel._run_button.click()
    panel.form.widget("iters").setValue(6)
    panel._run_button.click()
    panel._action_combo.setCurrentIndex(1)
    panel._run_button.click()

    assert [(r.action.id, r.preset, r.preset_modified) for r in captured] == [
        ("run", "fast", False),
        ("run", "fast", True),
        ("plain", None, False),
    ]
    assert captured[1].params["iters"] == 6
    assert "preset" not in captured[1].params                     # the record is the runner's job


def test_a_broken_presets_file_disables_run_and_says_why(qtbot, tmp_path: Path) -> None:
    broken = json.loads(json.dumps(PRESETS))
    broken["presets"]["fast"]["values"]["bogus"] = 1
    widget = EnginePanel()
    qtbot.addWidget(widget)
    widget.set_engines([load_manifest(write_engine(tmp_path, broken))])

    assert widget.form is not None                                # the params file itself is fine
    assert widget.current_preset() is None
    assert widget._run_button.isEnabled() is False
    texts = labels_in(widget)
    assert any("Broken presets file" in t and "preset 'fast'" in t and "'bogus'" in t for t in texts)

    widget._action_combo.setCurrentIndex(1)                       # the preset-less action still runs
    assert widget._run_button.isEnabled() is True
