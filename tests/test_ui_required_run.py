"""Amendment A13 (2026-11-24): the Run rule for required fields - an empty
required field stops the run with "Fill first: ..." beside Run; an empty
"confirm" field is asked about once, [Fill it] or [Run anyway]."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from conftest import write_manifest
from lithocloud.core import ActionState, FormStateStore, ParamsError, load_manifest
from lithocloud.ui import settings
from lithocloud.ui.engine_panel import FILL_IT, RUN_ANYWAY, EnginePanel

NOTE = "It names the output files; leave it empty for a test run."

MANIFEST = """\
id: req
name: Required
version: "1.0"
actions:
  - id: run
    label: Run
    inputs:
      - {key: cloud, type: table, optional: true}
    params: params_run.json
  - id: preset
    label: With presets
    params: params_run.json
    presets: presets_run.json
  - id: needs_input
    label: Needs an input
    inputs:
      - {key: cloud, type: table}
    params: params_run.json
run:
  command: "{python} x.py {action} {params_file} {input:cloud}"
"""

PARAMS = {"version": 2, "fields": [
    {"key": "site", "label": "Site name", "type": "str", "default": "", "required": True},
    {"key": "tag", "label": "Run tag", "type": "str", "default": "", "required": "confirm",
     "required_note": NOTE},
    {"key": "comment", "label": "Comment", "type": "str", "default": "", "required": "confirm"},
    {"key": "mode", "label": "Mode", "type": "choice", "default": "simple", "choices": ["simple", "expert"]},
    {"key": "expert_note", "label": "Expert note", "type": "str", "default": "", "required": True,
     "visible_when": {"field": "mode", "in": ["expert"]}},
    {"key": "operator", "label": "Operator", "type": "str", "default": "", "required": True,
     "group": "Details", "collapsed": True},
]}

PRESETS = {"schema": 1, "default": "filled", "presets": {
    "filled": {"label": "Filled", "values": {"site": "Francon", "operator": "M. N.", "tag": "t", "comment": "c"}},
    "bare": {"label": "Bare", "values": {}},
}}


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch, tmp_path: Path):
    """Never the registry: a collapsed group's state is a setting."""
    new_ini, legacy_ini = str(tmp_path / "lithocloud.ini"), str(tmp_path / "legacy.ini")
    monkeypatch.setattr(settings, "_store", lambda: QSettings(new_ini, QSettings.Format.IniFormat))
    monkeypatch.setattr(settings, "_legacy_store", lambda: QSettings(legacy_ini, QSettings.Format.IniFormat))


@pytest.fixture(autouse=True)
def no_dialog_left_open(qtbot):
    """A dialog nobody answers would hang the suite (review TESTS-2): any
    modal box open for more than 3 s is closed (= Fill it) and the test
    fails at its end."""
    stuck: list[str] = []
    first_seen: dict[int, float] = {}

    def check() -> None:
        box = QApplication.activeModalWidget()
        if box is None:
            return
        since = first_seen.setdefault(id(box), time.monotonic())
        if time.monotonic() - since > 3.0:
            stuck.append(getattr(box, "text", lambda: str(box))())
            box.reject()

    timer = QTimer()
    timer.setInterval(250)
    timer.timeout.connect(check)
    timer.start()
    yield
    timer.stop()
    assert stuck == [], "a dialog was left open: {0}".format(stuck)


@pytest.fixture()
def engine(tmp_path: Path):
    folder = tmp_path / "engines" / "req"
    write_manifest(folder, MANIFEST)
    (folder / "params_run.json").write_text(json.dumps(PARAMS), encoding="utf-8")
    (folder / "presets_run.json").write_text(json.dumps(PRESETS), encoding="utf-8")
    return load_manifest(folder)


def make_panel(qtbot, engine, action: str = "run", store: FormStateStore | None = None) -> EnginePanel:
    panel = EnginePanel()
    qtbot.addWidget(panel)
    if store is not None:
        panel.set_form_state_store(store)
    panel.set_engines([engine])
    panel._action_combo.setCurrentIndex([a.id for a in engine.actions].index(action))
    panel.resize(520, 700)
    panel.show()
    return panel


@pytest.fixture()
def requests(qtbot, engine) -> tuple[EnginePanel, list]:
    panel = make_panel(qtbot, engine)
    sent: list = []
    panel.run_requested.connect(sent.append)
    return panel, sent


def answer(text: str, seen: list, details: dict | None = None) -> None:
    """Click *text* in the dialog Run opens, and note that it was shown (and,
    in *details*, its default and escape buttons). Esc presses the key."""
    def click() -> None:
        box = QApplication.activeModalWidget()
        seen.append(box.text() if box is not None else None)
        if box is None:
            return
        if details is not None:
            details["default"] = box.defaultButton().text()
            details["escape"] = box.escapeButton().text()
        if text == "Esc":
            QTest.keyClick(box, Qt.Key.Key_Escape)
            return
        for button in box.buttons():
            if button.text() == text:
                button.click()
                return
        box.reject()                                                # not found: never hang
    QTimer.singleShot(0, click)


def fill(panel: EnginePanel, **values) -> None:
    for key, value in values.items():
        panel.form.widget(key).setText(value)


def test_an_empty_required_field_stops_the_run(qtbot, requests) -> None:
    panel, sent = requests
    panel._run_button.click()
    assert sent == []
    assert panel.fill_line_text() == "Fill first: Site name, Operator"
    assert panel.form.is_section_collapsed("Details")              # Site name comes first: not opened
    qtbot.waitUntil(lambda: panel.form.widget("site").hasFocus(), timeout=2_000)


def test_the_group_opens_when_the_first_empty_field_is_inside_it(qtbot, requests) -> None:
    panel, sent = requests
    fill(panel, site="Francon")
    assert panel.form.is_section_collapsed("Details")
    panel._run_button.click()
    assert sent == [] and panel.fill_line_text() == "Fill first: Operator"
    assert not panel.form.is_section_collapsed("Details")


def test_more_than_three_labels_end_in_n_more(qtbot, requests) -> None:
    panel, _sent = requests
    panel._set_fill_line([panel.form.spec.field(k) for k in ("site", "tag", "comment", "operator", "expert_note")])
    assert panel.fill_line_text() == "Fill first: Site name, Run tag, Comment + 2 more"


def test_a_hidden_required_field_never_stops_the_run(qtbot, requests) -> None:
    panel, sent = requests
    fill(panel, site="Francon", operator="M. N.", tag="t", comment="c")
    panel._run_button.click()
    assert len(sent) == 1                                          # expert_note is hidden
    panel.form.widget("mode").setCurrentIndex(1)                   # now shown, and empty
    panel._run_button.click()
    assert len(sent) == 1 and panel.fill_line_text() == "Fill first: Expert note"


def test_the_line_follows_the_fields_as_they_are_filled(qtbot, requests) -> None:
    panel, _sent = requests
    panel._run_button.click()
    fill(panel, site="Francon")
    assert panel.fill_line_text() == "Fill first: Operator"
    fill(panel, operator="M. N.")
    assert panel.fill_line_text() == ""


def test_unchosen_inputs_are_checked_first(qtbot, engine) -> None:
    panel = make_panel(qtbot, engine, "needs_input")
    sent: list = []
    panel.run_requested.connect(sent.append)
    panel._run_button.click()
    assert sent == [] and panel.fill_line_text() == ""
    assert "Choose an artifact or a file for input 'cloud' first." in panel._status.text()


def test_confirm_fields_are_asked_about_once_and_fill_it_does_not_run(qtbot, requests) -> None:
    panel, sent = requests
    fill(panel, site="Francon", operator="M. N.")
    seen: list = []
    answer(FILL_IT, seen)
    panel._run_button.click()
    assert sent == []
    assert seen == ["Run tag is empty. " + NOTE + "\n\nComment is empty."]
    # the window's focus child (offscreen re-activates no window after a
    # modal dialog; on Windows the panel's window is active again)
    qtbot.waitUntil(lambda: panel.focusWidget() is panel.form.widget("tag"), timeout=2_000)


def test_run_anyway_runs(qtbot, requests) -> None:
    panel, sent = requests
    fill(panel, site="Francon", operator="M. N.")
    seen: list = []
    answer(RUN_ANYWAY, seen)
    panel._run_button.click()
    assert len(seen) == 1 and len(sent) == 1
    assert sent[0].params["tag"] == "" and sent[0].params["comment"] == ""


def test_fill_it_is_the_default_and_esc_counts_as_fill_it(qtbot, requests) -> None:
    """Brief 7c and review TESTS-3: Enter or Esc never start the run."""
    panel, sent = requests
    fill(panel, site="Francon", operator="M. N.")
    seen: list = []
    details: dict = {}
    answer("Esc", seen, details)
    panel._run_button.click()
    assert details == {"default": FILL_IT, "escape": FILL_IT}
    assert len(seen) == 1 and sent == []


def test_fill_it_opens_a_collapsed_group(qtbot, tmp_path: Path) -> None:
    params = json.loads(json.dumps(PARAMS))
    for field in params["fields"]:
        if field["key"] in ("tag", "comment"):
            field["required"] = False
            field.pop("required_note", None)
    params["fields"].append({"key": "note", "label": "Note", "type": "str", "default": "",
                             "required": "confirm", "group": "Details"})
    folder = tmp_path / "engines" / "req2"
    write_manifest(folder, MANIFEST.replace("id: req", "id: req2"))
    (folder / "params_run.json").write_text(json.dumps(params), encoding="utf-8")
    (folder / "presets_run.json").write_text(json.dumps(PRESETS), encoding="utf-8")
    panel = make_panel(qtbot, load_manifest(folder))
    sent: list = []
    panel.run_requested.connect(sent.append)
    fill(panel, site="Francon")
    panel.form.widget("operator").setText("M. N.")                    # filled while hidden
    assert panel.form.is_section_collapsed("Details")
    seen: list = []
    answer(FILL_IT, seen)
    panel._run_button.click()
    assert seen == ["Note is empty."] and sent == []
    qtbot.waitUntil(lambda: not panel.form.is_section_collapsed("Details"), timeout=2_000)
    qtbot.waitUntil(lambda: panel.focusWidget() is panel.form.widget("note"), timeout=2_000)


def test_the_line_follows_a_preset_and_a_reset(qtbot, engine) -> None:
    """Review REQUIRED-1: values set without an edit (A4 preset, Reset)."""
    panel = make_panel(qtbot, engine, "preset")
    panel.choose_preset("bare")
    panel._run_button.click()
    assert panel.fill_line_text() == "Fill first: Site name, Operator"
    panel.choose_preset("filled")
    assert panel.fill_line_text() == ""
    panel.choose_preset("bare")
    panel._run_button.click()
    panel.form.set_values({**panel.form.spec.defaults(), "site": "X"})   # what a reset or restore does
    assert panel.fill_line_text() == "Fill first: Operator"


def test_a_field_in_a_group_just_opened_is_scrolled_into_view(qtbot, tmp_path: Path) -> None:
    """Review REQUIRED-2: the scroll ran before the opened group was laid out."""
    fields = [{"key": "row{0}".format(i), "label": "Row {0}".format(i), "type": "str", "default": "x"}
              for i in range(40)]
    fields.append({"key": "adv0", "label": "Adv 0", "type": "str", "default": "y",
                   "group": "Advanced", "collapsed": True})
    fields.extend({"key": "adv{0}".format(i), "label": "Adv {0}".format(i), "type": "str",
                   "default": "y", "group": "Advanced"} for i in range(1, 15))
    # last in the group: only a scroll made after the group is laid out reaches it
    fields.append({"key": "operator", "label": "Operator", "type": "str", "default": "",
                   "required": True, "group": "Advanced"})
    folder = tmp_path / "engines" / "long"
    write_manifest(folder, 'id: long\nname: Long\nversion: "1.0"\n'
                   "actions: [{id: run, label: Run, params: params_run.json}]\n"
                   'run: {command: "{python} x.py {params_file}"}\n')
    (folder / "params_run.json").write_text(json.dumps({"version": 2, "fields": fields}), encoding="utf-8")
    panel = make_panel(qtbot, load_manifest(folder))
    panel.resize(520, 420)
    panel._run_button.click()
    target = panel.form.widget("operator")
    viewport = panel._scroll.viewport()

    def in_view() -> bool:
        top = target.mapTo(viewport, QPoint(0, 0)).y()
        return 0 <= top and top + target.height() <= viewport.height()

    # right after the click the old geometry still looks in view; the opened
    # group's layout runs in the next events and moves the field down
    qtbot.wait(250)
    qtbot.waitUntil(in_view, timeout=2_000)


def test_a_params_error_comes_before_the_required_rule(qtbot, requests, monkeypatch) -> None:
    """Brief 7c and review TESTS-6: the existing checks keep their place."""
    panel, sent = requests

    def broken() -> dict:
        raise ParamsError("site: expected a string")

    monkeypatch.setattr(panel.form, "values", broken)
    panel._run_button.click()
    assert sent == [] and panel.fill_line_text() == ""
    assert panel._status.text() == "site: expected a string"


def test_the_line_goes_when_another_action_is_shown(qtbot, requests) -> None:
    panel, _sent = requests
    panel._run_button.click()
    assert panel.fill_line_text()
    panel._action_combo.setCurrentIndex(2)                                 # 'needs_input'
    assert panel.fill_line_text() == ""


def test_the_dialog_does_not_come_when_everything_is_filled(qtbot, requests, monkeypatch) -> None:
    panel, sent = requests
    asked: list = []
    monkeypatch.setattr(panel, "_confirm_empty", lambda fields: asked.append(fields) or True)
    fill(panel, site="Francon", operator="M. N.", tag="t", comment="c")
    panel._run_button.click()
    assert asked == [] and len(sent) == 1


def test_nothing_about_it_reaches_the_request(qtbot, requests) -> None:
    panel, sent = requests
    fill(panel, site="Francon", operator="M. N.", tag="t", comment="c")
    panel._run_button.click()
    assert set(sent[0].params) == {"site", "tag", "comment", "mode", "expert_note", "operator"}


def test_a_preset_that_fills_the_fields_lets_the_run_go(qtbot, engine) -> None:
    panel = make_panel(qtbot, engine, "preset")
    sent: list = []
    panel.run_requested.connect(sent.append)
    assert panel.current_preset() == ("filled", False)
    assert not panel.form.is_marked_empty("site")
    panel._run_button.click()
    assert len(sent) == 1
    panel.choose_preset("bare")
    assert panel.form.is_marked_empty("site")
    panel._run_button.click()
    assert len(sent) == 1 and panel.fill_line_text() == "Fill first: Site name, Operator"


def test_a_restored_empty_required_field_is_marked_and_stops_the_run(qtbot, engine, tmp_path: Path) -> None:
    store = FormStateStore(tmp_path / "ws")
    store.put("req/run", ActionState(
        preset=None, preset_modified=False,
        values={"site": "", "operator": "M. N.", "tag": "t", "comment": "c"}, inputs={"cloud": None},
    ))
    store.save()
    panel = make_panel(qtbot, engine, "run", store=FormStateStore(tmp_path / "ws"))
    sent: list = []
    panel.run_requested.connect(sent.append)
    assert panel.form.widget("operator").text() == "M. N."          # restored
    assert panel.form.is_marked_empty("site") and not panel.form.is_marked_empty("operator")
    panel._run_button.click()
    assert sent == [] and panel.fill_line_text() == "Fill first: Site name"
