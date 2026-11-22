"""The form remembers (amendment A5, 2026-11-21; architecture section 18).

Within a session the action detail shows after any rebuild exactly what it
showed before; across sessions each action's last state comes back from
``<workspace>/.lithocloud/form_state.json``. Headless; every project is a
tmp_path folder and QSettings goes to an INI file there - never the registry.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QPushButton

from lithocloud.core import (
    Artifact,
    FormStateStore,
    create_project,
    form_state_path,
    load_manifest,
)
from lithocloud.ui import settings
from lithocloud.ui.engine_panel import EnginePanel
from lithocloud.ui.input_files import ExternalFile
from lithocloud.ui.main_window import MainWindow

TIMEOUT_MS = 30_000

MANIFEST = """
id: fixture
name: Fixture engine
version: 1.0.0
actions:
  - id: run
    label: Run (presets, three slots)
    inputs:
      - {key: cloud, type: pointcloud}
      - {key: previous, type: table, optional: true}
      - {key: many, type: pointcloud, multiple: true, optional: true}
    outputs:
      - {key: result, type: table}
    params: params_run.json
    presets: presets_run.json
  - id: plain
    label: Plain (no presets)
    inputs:
      - {key: cloud, type: pointcloud}
    outputs:
      - {key: result, type: table}
    params: params_run.json
  - id: bare
    label: Bare (nothing to fill)
    outputs:
      - {key: result, type: table}
run:
  command: "{python} -m fixture {action} --params {params_file} --out {run_dir}"
  cwd: .
"""

#: one field of every type, plus a row shown only under the 'careful' preset
PARAMS = {
    "version": 2,
    "fields": [
        {"key": "voxel", "label": "Voxel size (m)", "type": "float", "default": 0.05, "min": 0.001, "max": 5.0},
        {"key": "iters", "label": "Iterations", "type": "int", "default": 30, "min": 1, "max": 500},
        {"key": "tag", "label": "Tag", "type": "str", "default": ""},
        {"key": "robust", "label": "Robust", "type": "bool", "default": False},
        {"key": "method", "label": "Method", "type": "choice", "default": "centroid",
         "choices": ["centroid", "nearest"]},
        {"key": "edges", "label": "Edges", "type": "edge_list", "default": []},
        {"key": "points", "label": "Points", "type": "xyz_list", "default": []},
        {"key": "ties", "label": "Ties", "type": "indexed_xyz_list", "default": []},
        {"key": "note", "label": "Careful-only note", "type": "str", "default": "",
         "visible_when": {"field": "preset", "in": ["careful"]}},
    ],
}
PRESETS = {
    "schema": 1,
    "default": "fast",
    "presets": {
        "fast": {"label": "Fast (default)", "values": {"voxel": 0.1, "iters": 5, "note": "fast-note"}},
        "careful": {"label": "Careful", "warning": "Slow: ten times the iterations.",
                    "values": {"voxel": 0.01, "iters": 100, "method": "nearest"}},
    },
}
#: an edit of every field, as an operator would leave the form
EDITS = {
    "voxel": 0.25, "iters": 7, "tag": "north wall", "robust": True, "method": "nearest",
    "edges": [[0, 1], [1, 2]], "points": [[1.0, 2.0, 3.0]], "ties": [[1, 0.5, 0.25, 0.125]],
    "note": "kept although hidden",
}


def write_engine(root: Path, *, params: dict = PARAMS, presets: "dict | None" = PRESETS) -> Path:
    folder = root / "engines" / "fixture"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "engine.yaml").write_text(MANIFEST, encoding="utf-8")
    (folder / "params_run.json").write_text(json.dumps(params), encoding="utf-8")
    if presets is not None:
        (folder / "presets_run.json").write_text(json.dumps(presets), encoding="utf-8")
    return folder


def artifact(artifact_id: str, type_: str = "pointcloud") -> Artifact:
    return Artifact(artifact_id=artifact_id, type=type_, files=("f",))


ARTIFACTS = [artifact("s1"), artifact("s2"), artifact("s3"), artifact("a__stats", "table")]


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch, tmp_path: Path) -> Path:
    """QSettings in an INI file under tmp_path: no test here reaches the registry."""
    ini = str(tmp_path / "settings.ini")
    monkeypatch.setattr(settings, "_store", lambda: QSettings(ini, QSettings.Format.IniFormat))
    monkeypatch.setattr(settings, "_legacy_store", lambda: QSettings(ini + ".old", QSettings.Format.IniFormat))
    return tmp_path


@pytest.fixture()
def engine(tmp_path: Path):
    return load_manifest(write_engine(tmp_path))


def open_panel(qtbot, engine, store: "FormStateStore | None" = None, artifacts=ARTIFACTS) -> EnginePanel:
    """A panel as the main window sets it up: store, engines, then artifacts."""
    panel = EnginePanel()
    qtbot.addWidget(panel)
    panel.set_form_state_store(store)
    panel.set_engines([engine])
    if artifacts is not None:
        panel.set_artifacts(artifacts)
    return panel


def edit_everything(panel: EnginePanel, tmp_path: Path) -> dict:
    """Choose 'careful', edit every field, fill every slot; returns what the
    panel must show from now on."""
    panel.choose_preset("careful")
    form = panel.form
    form.widget("voxel").setValue(EDITS["voxel"])
    form.widget("iters").setValue(EDITS["iters"])
    form.widget("tag").setText(EDITS["tag"])
    form.widget("robust").setChecked(True)
    form.widget("method").setCurrentIndex(1)
    form.widget("edges").set_value(EDITS["edges"])
    form.widget("points").set_value(EDITS["points"])
    form.widget("ties").set_value(EDITS["ties"])
    form.widget("note").setText(EDITS["note"])

    browsed = tmp_path / "raw scans" / "wall (north).las"
    browsed.parent.mkdir(exist_ok=True)
    browsed.write_bytes(b"")
    other = tmp_path / "raw scans" / "offered only.las"
    other.write_bytes(b"")
    cloud = panel.picker("cloud")
    cloud._add_external(ExternalFile(other))             # browsed, then another choice made
    cloud._add_external(ExternalFile(browsed))           # the file that is chosen
    panel.picker("previous")._combo.setCurrentIndex(1)   # the artifact a__stats
    many = panel.picker("many")
    many._available.setCurrentIndex(1)
    many._add_available()                                # s2
    many._add_external(ExternalFile(browsed))            # then the file
    many._available.setCurrentIndex(0)
    many._add_available()                                # then s1
    return snapshot(panel)


def snapshot(panel: EnginePanel) -> dict:
    """Everything the operator sees of the action detail."""
    def ident(value):
        if isinstance(value, list):
            return [ident(v) for v in value]
        if isinstance(value, Artifact):
            return "artifact:" + value.artifact_id
        if isinstance(value, ExternalFile):
            return "file:" + value.path.name
        return None

    return {
        "action": panel.current_action().id,
        "values": panel.form.raw_values() if panel.form is not None else None,
        "preset": panel.current_preset(),
        "status": panel._preset_status.text() if panel._preset_status is not None else None,
        "warning": (panel._preset_warning.text() if panel._preset_warning is not None
                    and not panel._preset_warning.isHidden() else ""),
        "slots": {key: ident(panel.picker(key).value()) for key in panel._pickers},
        "offered": {key: sorted(e.path.name for e in panel.picker(key).externals())
                    for key in panel._pickers},
    }


EXPECTED_AFTER_EDITS = {
    "action": "run",
    "values": EDITS,
    "preset": ("careful", True),
    "status": "careful (modified)",
    "warning": "Slow: ten times the iterations.",
    "slots": {"cloud": "file:wall (north).las", "previous": "artifact:a__stats",
              "many": ["artifact:s2", "file:wall (north).las", "artifact:s1"]},
    "offered": {"cloud": ["offered only.las", "wall (north).las"], "previous": [],
                "many": ["wall (north).las"]},
}


# --------------------------------------------------------------------------- #
# A1 - within a session
# --------------------------------------------------------------------------- #

def test_the_edits_are_what_the_helper_says(qtbot, engine, tmp_path: Path) -> None:
    panel = open_panel(qtbot, engine)
    assert edit_everything(panel, tmp_path) == EXPECTED_AFTER_EDITS


def test_an_artifact_refresh_shows_exactly_what_was_there(qtbot, engine, tmp_path: Path) -> None:
    """The bug: set_artifacts rebuilt the detail and re-applied the default
    preset. Every field (the hidden one included), the preset, "(modified)",
    every slot and every offered file must come through the rebuild."""
    panel = open_panel(qtbot, engine)
    before = edit_everything(panel, tmp_path)

    panel.set_artifacts(ARTIFACTS + [artifact("s4"), artifact("b__stats", "table")])   # a run finished
    assert snapshot(panel) == before
    panel.set_artifacts(ARTIFACTS)                                                      # the tree's Refresh
    assert snapshot(panel) == before == EXPECTED_AFTER_EDITS
    assert panel.form.is_visible("note")                           # 'careful' still shows its gated row
    assert panel.state_note == ""


def test_a_rebuild_keeps_a_slot_set_to_none_and_an_untouched_preset(qtbot, engine, tmp_path: Path) -> None:
    panel = open_panel(qtbot, engine)
    offered = ExternalFile(tmp_path / "not on disk.csv")           # a file that does not exist (yet)
    panel.picker("previous")._add_external(offered)
    panel.picker("previous")._combo.setCurrentIndex(0)             # back to "(none)"
    assert panel.picker("previous").value() is None

    panel.set_artifacts(ARTIFACTS)
    assert panel.picker("previous").value() is None                # still "(none)", not the offered file
    assert offered in panel.picker("previous").externals()         # and the file is still on offer
    assert panel.current_preset() == ("fast", False)               # the default, never marked modified
    assert panel.form.raw_values() == {**panel.form.spec.defaults(), "voxel": 0.1, "iters": 5, "note": "fast-note"}


@pytest.fixture()
def demo_window(qtbot, tmp_path: Path, repo_root: Path) -> MainWindow:
    """The real main window on a tmp project, with a copy of the _demo engine."""
    shutil.copytree(repo_root / "engines" / "_demo", tmp_path / "root" / "engines" / "_demo")
    project = create_project("Test site", tmp_path / "workspace")
    window = MainWindow(project, engines_root=tmp_path / "root", dev=True)
    qtbot.addWidget(window)
    assert window.engine_panel.current_engine().id == "demo"
    return window


@pytest.mark.parametrize("outcome", ["done", "failed", "cancelled"])
def test_the_form_survives_a_finished_a_failed_and_a_cancelled_run(
        qtbot, demo_window: MainWindow, outcome: str) -> None:
    window, panel = demo_window, demo_window.engine_panel
    if outcome == "failed":
        panel.choose_preset("slow_crash")                          # mode 'crash': exit code 3
    panel.form.widget("seconds").setValue(60.0 if outcome == "cancelled" else 0.3)
    panel.form.widget("steps").setValue(60 if outcome == "cancelled" else 2)
    panel.form.widget("rows").setValue(77)
    panel.form.widget("message").setText("kept across the run")
    before = snapshot(panel)
    assert before["preset"] == ("slow_crash" if outcome == "failed" else "quick", True)

    finished: list[tuple] = []
    window.runner.job_finished.connect(lambda job, code, ok: finished.append((job, code, ok)))
    panel._run_button.click()
    if outcome == "cancelled":
        qtbot.waitUntil(lambda: window.runner.current is not None and bool(window.runner.current.pid()),
                        timeout=TIMEOUT_MS)
        window.runner.cancel_current()
    qtbot.waitUntil(lambda: len(finished) == 1, timeout=TIMEOUT_MS)
    job, code, ok = finished[0]
    assert (ok, job.cancelled) == {"done": (True, False), "failed": (False, False),
                                   "cancelled": (False, True)}[outcome]

    assert snapshot(panel) == before                               # after the run and its artifact refresh
    stored = FormStateStore(window.project.workspace_path).get("demo/run")
    assert stored.values == before["values"]                       # Run saved what was launched
    assert (stored.preset, stored.preset_modified) == before["preset"]


# --------------------------------------------------------------------------- #
# A2 / A3 - across action switches and sessions
# --------------------------------------------------------------------------- #

def test_each_action_comes_back_as_it_was_left(qtbot, engine, tmp_path: Path) -> None:
    panel = open_panel(qtbot, engine)
    run_state = edit_everything(panel, tmp_path)

    panel._action_combo.setCurrentIndex(1)                         # 'plain': first visit, the defaults
    assert panel.current_preset() is None
    assert panel.form.raw_values() == panel.form.spec.defaults()
    panel.form.widget("iters").setValue(3)
    panel.picker("cloud")._combo.setCurrentIndex(2)                # s3
    plain_state = snapshot(panel)

    panel._action_combo.setCurrentIndex(2)                         # 'bare': nothing to show or remember
    assert panel.form is None and panel._pickers == {}
    panel._action_combo.setCurrentIndex(0)
    assert snapshot(panel) == run_state                            # the two actions do not share state
    panel._action_combo.setCurrentIndex(1)
    assert snapshot(panel) == plain_state
    assert plain_state["values"]["iters"] == 3 and plain_state["slots"] == {"cloud": "artifact:s3"}


def test_the_state_is_saved_on_run_on_leaving_the_action_and_on_close(qtbot, engine, tmp_path: Path) -> None:
    workspace = tmp_path / "ws"
    panel = open_panel(qtbot, engine, FormStateStore(workspace))
    path = form_state_path(workspace)
    assert not path.exists()                                       # showing an action writes nothing

    def on_disk(action: str = "run") -> dict:
        return json.loads(path.read_text(encoding="utf-8"))["actions"]["fixture/" + action]

    panel.form.widget("iters").setValue(11)
    panel._run_button.click()                                      # Run: the values that were launched
    assert on_disk()["values"]["iters"] == 11
    assert (on_disk()["preset"], on_disk()["preset_modified"]) == ("fast", True)
    # the optional slot left at "(none)" is recorded as null: it stays empty
    assert on_disk()["inputs"] == {"cloud": {"artifact": "s1"}, "previous": None}
    assert json.loads(path.read_text(encoding="utf-8"))["schema"] == 1

    panel.form.widget("iters").setValue(12)
    assert on_disk()["values"]["iters"] == 11                      # an edit alone is not written...
    panel._action_combo.setCurrentIndex(1)                         # ...leaving the action writes it
    assert on_disk()["values"]["iters"] == 12

    panel.form.widget("tag").setText("unsaved edit")
    panel.save_form_state()                                        # what the main window does on close
    assert on_disk("plain")["values"]["tag"] == "unsaved edit"
    assert sorted(p.name for p in path.parent.iterdir()) == ["form_state.json"]


def test_closing_the_main_window_saves_the_form(qtbot, demo_window: MainWindow) -> None:
    demo_window.engine_panel.form.widget("rows").setValue(4321)
    path = form_state_path(demo_window.project.workspace_path)
    assert not path.exists()
    demo_window.close()
    assert FormStateStore(demo_window.project.workspace_path).get("demo/run").values["rows"] == 4321


@pytest.mark.parametrize("artifacts_first", [False, True])
def test_a_new_session_restores_every_field_type_and_every_slot(
        qtbot, engine, tmp_path: Path, artifacts_first: bool) -> None:
    workspace = tmp_path / "ws"
    first = open_panel(qtbot, engine, FormStateStore(workspace))
    before = edit_everything(first, tmp_path)
    first.save_form_state()                                        # the project closes

    second = EnginePanel()                                         # LithoCloud starts again
    qtbot.addWidget(second)
    second.set_form_state_store(FormStateStore(workspace))
    if artifacts_first:
        second.set_artifacts(ARTIFACTS)
        second.set_engines([engine])
    else:
        second.set_engines([engine])                               # the main window's order: the artifact
        assert second.picker("previous").value() is None           # list arrives after the first build
        second.set_artifacts(ARTIFACTS)
    # a file that was only offered, not chosen, is not part of the record
    expected = {**before, "offered": {**before["offered"], "cloud": ["wall (north).las"]}}
    assert snapshot(second) == expected
    assert second.state_note == ""


def test_two_projects_do_not_share_state(qtbot, engine, tmp_path: Path) -> None:
    site_a, site_b = tmp_path / "Francon", tmp_path / "Camillien-Houde"
    panel_a = open_panel(qtbot, engine, FormStateStore(site_a))
    panel_a.form.widget("iters").setValue(41)
    panel_a.save_form_state()
    panel_b = open_panel(qtbot, engine, FormStateStore(site_b))
    assert panel_b.form.raw_values()["iters"] == 5                 # site B never saw site A's edit
    panel_b.form.widget("iters").setValue(42)
    panel_b.save_form_state()

    assert open_panel(qtbot, engine, FormStateStore(site_a)).form.raw_values()["iters"] == 41
    assert open_panel(qtbot, engine, FormStateStore(site_b)).form.raw_values()["iters"] == 42


def test_the_form_state_never_touches_qsettings(qtbot, engine, tmp_path: Path, monkeypatch) -> None:
    """A whole cycle - edit, run, switch, close, reopen - with the settings
    store booby-trapped: the state lives in the workspace file only."""
    def no_registry():
        raise AssertionError("the form state must not use QSettings")

    monkeypatch.setattr(settings, "_store", no_registry)
    monkeypatch.setattr(settings, "_legacy_store", no_registry)
    workspace = tmp_path / "ws"
    panel = open_panel(qtbot, engine, FormStateStore(workspace))
    before = edit_everything(panel, tmp_path)
    panel._run_button.click()
    panel._action_combo.setCurrentIndex(1)
    panel.save_form_state()
    again = open_panel(qtbot, engine, FormStateStore(workspace))
    assert snapshot(again)["values"] == before["values"]
    files = sorted(p.relative_to(workspace).as_posix() for p in workspace.rglob("*") if p.is_file())
    assert files == [".lithocloud/form_state.json"]


# --------------------------------------------------------------------------- #
# A4 - restoring is tolerant
# --------------------------------------------------------------------------- #

def write_state(workspace: Path, action: str, **state) -> None:
    path = form_state_path(workspace)
    path.parent.mkdir(parents=True, exist_ok=True)
    entry = {"preset": None, "preset_modified": False, "values": {}, "inputs": {}, **state}
    path.write_text(json.dumps({"schema": 1, "actions": {"fixture/" + action: entry}}), encoding="utf-8")


def test_an_unknown_field_key_is_ignored(qtbot, engine, tmp_path: Path) -> None:
    write_state(tmp_path, "run", preset="careful", preset_modified=True,
                values={"iters": 9, "field_removed_since": 1})
    panel = open_panel(qtbot, engine, FormStateStore(tmp_path))
    assert panel.form.raw_values()["iters"] == 9
    assert panel.current_preset() == ("careful", True)
    assert panel.state_note == "1 saved setting was no longer valid and was reset."
    assert panel._state_note.text() == panel.state_note and not panel._state_note.isHidden()


def test_a_value_that_fails_its_check_falls_back_to_the_default(qtbot, engine, tmp_path: Path) -> None:
    write_state(tmp_path, "run", preset="careful", preset_modified=True,
                values={"voxel": 99.0, "iters": "many", "method": "turbo", "tag": "kept", "robust": True})
    panel = open_panel(qtbot, engine, FormStateStore(tmp_path))
    values = panel.form.raw_values()
    # under a preset "the default" is what the form shows before restoring: the preset's value
    assert (values["voxel"], values["iters"], values["method"]) == (0.01, 100, "nearest")
    assert (values["tag"], values["robust"]) == ("kept", True)
    assert panel.state_note == "3 saved settings were no longer valid and were reset."

    write_state(tmp_path, "plain", values={"voxel": 99.0, "tag": "kept"})
    plain = open_panel(qtbot, engine, FormStateStore(tmp_path))
    plain._action_combo.setCurrentIndex(1)                         # no presets: the params default
    assert (plain.form.raw_values()["voxel"], plain.form.raw_values()["tag"]) == (0.05, "kept")
    assert plain.state_note == "1 saved setting was no longer valid and was reset."


def test_a_preset_that_no_longer_exists_falls_back_to_the_default_preset(qtbot, engine, tmp_path: Path) -> None:
    write_state(tmp_path, "run", preset="retired", preset_modified=False, values={"iters": 9, "tag": "kept"})
    panel = open_panel(qtbot, engine, FormStateStore(tmp_path))
    assert panel.current_preset() == ("fast", True)                # the default preset; the kept values differ
    assert panel._preset_status.text() == "fast (modified)"
    values = panel.form.raw_values()
    assert (values["iters"], values["tag"], values["voxel"]) == (9, "kept", 0.1)
    assert panel.state_note == "1 saved setting was no longer valid and was reset."


def test_a_browsed_file_that_no_longer_exists_leaves_the_slot_empty(qtbot, engine, tmp_path: Path) -> None:
    here = tmp_path / "still here.las"
    here.write_bytes(b"")
    gone = str(tmp_path / "deleted since.las")
    write_state(tmp_path, "run", preset="fast",
                inputs={"cloud": {"file": gone}, "previous": {"file": gone},
                        "many": [{"artifact": "s2"}, {"file": gone}, {"file": str(here)}]})
    panel = open_panel(qtbot, engine, FormStateStore(tmp_path))
    assert panel.picker("previous").value() is None                # optional: "(none)"
    # required: EMPTY - no other artifact takes the place of the operator's file
    assert panel.picker("cloud").value() is None and panel.picker("cloud")._combo.currentIndex() == -1
    assert panel.picker("cloud").externals() == []                 # the missing file is not even offered
    assert snapshot(panel)["slots"]["many"] == ["artifact:s2", "file:still here.las"]
    assert panel.state_note == "3 saved settings were no longer valid and were reset."

    requests: list = []
    panel.run_requested.connect(requests.append)
    panel._run_button.click()                                      # an empty required slot blocks Run
    assert requests == [] and "'cloud'" in panel._status.text()

    panel.set_artifacts(ARTIFACTS + [artifact("s4")])              # a refresh does not fill it either
    assert panel.picker("cloud").value() is None
    panel._action_combo.setCurrentIndex(1)
    panel._action_combo.setCurrentIndex(0)                         # nor does leaving and coming back
    assert panel.picker("cloud").value() is None
    assert panel.picker("cloud").externals() == []
    panel.save_form_state()
    assert FormStateStore(tmp_path).get("fixture/run").inputs["cloud"] is None     # recorded as empty


def test_an_artifact_that_is_not_in_the_project_waits_for_it(qtbot, engine, tmp_path: Path) -> None:
    """Not one of the 'no longer valid' cases: the slot shows nothing for it,
    no note, and the choice comes back when the artifact does - unless the
    operator chose something else meanwhile."""
    write_state(tmp_path, "run", preset="fast",
                inputs={"previous": {"artifact": "later__stats"}, "many": [{"artifact": "s9"}, {"artifact": "s1"}]})
    panel = open_panel(qtbot, engine, FormStateStore(tmp_path))
    assert panel.picker("previous").value() is None
    assert snapshot(panel)["slots"]["many"] == ["artifact:s1"]
    assert panel.state_note == ""
    assert panel.picker("cloud").value() == ARTIFACTS[0]           # a slot with no record: as a fresh form
    panel.save_form_state()                                        # still on record while it waits
    assert FormStateStore(tmp_path).get("fixture/run").inputs["previous"] == {"artifact": "later__stats"}

    panel.set_artifacts(ARTIFACTS + [artifact("later__stats", "table"), artifact("s9")])
    assert snapshot(panel)["slots"]["previous"] == "artifact:later__stats"
    assert snapshot(panel)["slots"]["many"] == ["artifact:s9", "artifact:s1"]      # the order as recorded

    waiting = open_panel(qtbot, engine, FormStateStore(tmp_path), artifacts=ARTIFACTS)
    waiting.picker("previous")._combo.setCurrentIndex(1)           # the operator picks a__stats instead
    waiting.set_artifacts(ARTIFACTS + [artifact("later__stats", "table")])
    assert snapshot(waiting)["slots"]["previous"] == "artifact:a__stats"


@pytest.mark.parametrize("text", ["{not json", '{"schema": 1, "actions": []}', "[]"])
def test_a_corrupt_state_file_is_ignored_and_reported_in_the_log(
        qtbot, tmp_path: Path, repo_root: Path, text: str) -> None:
    shutil.copytree(repo_root / "engines" / "_demo", tmp_path / "root" / "engines" / "_demo")
    project = create_project("Test site", tmp_path / "workspace")
    path = form_state_path(project.workspace_path)
    path.parent.mkdir()
    path.write_text(text, encoding="utf-8")

    window = MainWindow(project, engines_root=tmp_path / "root", dev=True)     # never fatal
    qtbot.addWidget(window)
    log = window.job_panel._log.toPlainText()
    assert "form state:" in log and "form_state.json" in log and "ignored" in log
    assert window.engine_panel.current_preset() == ("quick", False)            # the defaults, as on a first visit
    window.close()                                                             # the next save replaces the file
    assert json.loads(path.read_text(encoding="utf-8"))["schema"] == 1


def test_a_failed_save_is_a_log_line_not_an_error(qtbot, engine, tmp_path: Path) -> None:
    blocked = tmp_path / "ws"
    blocked.mkdir()
    (blocked / ".lithocloud").write_text("a file where the folder should be", encoding="utf-8")
    panel = open_panel(qtbot, engine, FormStateStore(blocked))
    lines: list[str] = []
    panel.form_state_message.connect(lines.append)
    panel.form.widget("iters").setValue(2)
    panel.save_form_state()                                        # must not raise
    assert len(lines) == 1 and lines[0].startswith("form state not saved: cannot write ")
    assert panel.form.raw_values()["iters"] == 2                   # and the form is untouched


def test_a_broken_params_file_does_not_overwrite_the_record(qtbot, tmp_path: Path) -> None:
    workspace = tmp_path / "ws"
    engine = load_manifest(write_engine(tmp_path))
    panel = open_panel(qtbot, engine, FormStateStore(workspace))
    panel.form.widget("iters").setValue(21)
    panel.save_form_state()

    (tmp_path / "engines" / "fixture" / "params_run.json").write_text("{broken", encoding="utf-8")
    broken = open_panel(qtbot, engine, FormStateStore(workspace))
    assert broken.form is None and not broken._run_button.isEnabled()
    broken._action_combo.setCurrentIndex(1)
    broken.save_form_state()
    assert FormStateStore(workspace).get("fixture/run").values["iters"] == 21   # the good record is intact


# --------------------------------------------------------------------------- #
# A5 - the reset button
# --------------------------------------------------------------------------- #

def reset_button(panel: EnginePanel) -> QPushButton:
    buttons = [b for b in panel._detail_host.findChildren(QPushButton)
               if b.objectName() == "formReset" and b is panel._reset_button]
    assert len(buttons) == 1
    return buttons[0]


def test_reset_to_preset_reapplies_the_chosen_preset(qtbot, engine, tmp_path: Path) -> None:
    panel = open_panel(qtbot, engine)
    before = edit_everything(panel, tmp_path)
    button = reset_button(panel)
    assert button.text() == "Reset to preset"

    button.click()
    assert panel.current_preset() == ("careful", False)            # the CHOSEN preset, "(modified)" cleared
    assert panel._preset_status.text() == "careful"
    assert panel.form.raw_values() == {**panel.form.spec.defaults(), "voxel": 0.01, "iters": 100,
                                       "method": "nearest"}
    assert snapshot(panel)["slots"] == before["slots"]             # the input slots are not part of a reset


def test_reset_form_returns_an_action_without_presets_to_the_params_defaults(qtbot, engine) -> None:
    panel = open_panel(qtbot, engine)
    panel._action_combo.setCurrentIndex(1)
    panel.form.widget("iters").setValue(3)
    panel.form.widget("tag").setText("edited")
    button = reset_button(panel)
    assert button.text() == "Reset form"
    button.click()
    assert panel.form.raw_values() == panel.form.spec.defaults()


def test_reset_clears_the_note_and_picking_a_preset_still_applies_it(qtbot, engine, tmp_path: Path) -> None:
    write_state(tmp_path, "run", preset="careful", preset_modified=True, values={"iters": 9, "gone": 1})
    panel = open_panel(qtbot, engine, FormStateStore(tmp_path))
    assert panel.state_note != ""
    reset_button(panel).click()
    assert panel.state_note == "" and panel._state_note.isHidden()

    panel.form.widget("iters").setValue(2)
    panel._preset_combo.setCurrentIndex(0)
    panel._preset_combo.activated.emit(0)                          # the operator picks 'fast' in the combo
    assert panel.current_preset() == ("fast", False)
    assert panel.form.raw_values()["iters"] == 5


# --------------------------------------------------------------------------- #
# Review follow-ups (2026-11-21)
# --------------------------------------------------------------------------- #

def test_a_required_slot_waits_empty_for_its_artifact(qtbot, engine, tmp_path: Path) -> None:
    """A remembered artifact that is not in the project: the required slot is
    empty, not filled with another artifact, until the artifact is there."""
    write_state(tmp_path, "run", preset="fast", inputs={"cloud": {"artifact": "s9"}})
    panel = open_panel(qtbot, engine, FormStateStore(tmp_path))
    assert panel.picker("cloud").value() is None
    panel.set_artifacts(ARTIFACTS + [artifact("s9")])
    assert snapshot(panel)["slots"]["cloud"] == "artifact:s9"


def test_a_slot_left_empty_stays_empty_in_the_next_session(qtbot, engine, tmp_path: Path) -> None:
    write_state(tmp_path, "run", preset="fast", inputs={"cloud": None, "previous": None})
    panel = open_panel(qtbot, engine, FormStateStore(tmp_path))
    assert panel.picker("cloud").value() is None and panel.picker("previous").value() is None
    assert panel.state_note == ""                                  # null is a record, not a dropped setting
    panel.picker("cloud")._combo.setCurrentIndex(1)                # the operator chooses s2
    panel.set_artifacts(ARTIFACTS)
    assert snapshot(panel)["slots"]["cloud"] == "artifact:s2"


@pytest.mark.parametrize(("stored_values", "stored_flag", "expected"), [
    ({"voxel": 0.01, "iters": 100, "method": "nearest"}, False, ("careful", False)),   # still the preset
    ({"voxel": 0.01, "iters": 100, "method": "nearest"}, True, ("careful", True)),     # as the operator saw it
    ({"voxel": 0.01, "iters": 60, "method": "nearest"}, False, ("careful", True)),     # the preset changed since
    ({"voxel": 0.01, "method": "nearest"}, False, ("careful", False)),                 # a field new since: the preset's
])
def test_the_status_says_modified_whenever_the_form_is_not_the_preset_as_defined_now(
        qtbot, engine, tmp_path: Path, stored_values: dict, stored_flag: bool, expected: tuple) -> None:
    """The record says "unmodified" - but the engine's preset (or a default)
    changed since it was written. A run must not be recorded as an unmodified
    preset with other values: the status then reads "(modified)"."""
    write_state(tmp_path, "run", preset="careful", preset_modified=stored_flag, values=stored_values)
    panel = open_panel(qtbot, engine, FormStateStore(tmp_path))
    assert panel.current_preset() == expected
    assert panel._preset_status.text() == ("careful (modified)" if expected[1] else "careful")
    assert panel.state_note == ""                                  # nothing was dropped
    requests: list = []
    panel.run_requested.connect(requests.append)
    panel._run_button.click()
    assert (requests[0].preset, requests[0].preset_modified) == expected


def test_half_typed_list_entries_survive_a_rebuild(qtbot, engine, tmp_path: Path) -> None:
    """The X / Y / Z and index boxes of the list fields are not values, but a
    run ending while a row is typed must not wipe them or reset the index."""
    panel = open_panel(qtbot, engine)
    ties = panel.form.widget("ties")
    assert ties.add_from_text("1", "2", "3", index=1)
    typed = {"index": 2, "x": "607760.5", "y": "5047840.25", "z": ""}
    ties.set_entry_state(typed)
    panel.form.widget("points").set_entry_state({"x": "1.5", "y": "", "z": ""})
    panel.form.widget("edges").set_entry_state({"fixed": 3, "moving": 7})
    before = panel.form.entry_state()
    assert before == {"edges": {"fixed": 3, "moving": 7}, "points": {"x": "1.5", "y": "", "z": ""},
                      "ties": typed}

    panel.set_artifacts(ARTIFACTS + [artifact("s4")])              # a run finished
    assert panel.form.entry_state() == before
    assert panel.form.raw_values()["ties"] == [[1, 1.0, 2.0, 3.0]]
    panel._action_combo.setCurrentIndex(1)
    panel._action_combo.setCurrentIndex(0)                         # within the session, across actions too
    assert panel.form.entry_state() == before
    assert panel.current_preset() == ("fast", True)                # typing a box is not what modified it:
    assert panel.form.raw_values()["ties"] == [[1, 1.0, 2.0, 3.0]] # the added row is


def test_a_params_file_fixed_between_rebuilds_shows_the_record_not_the_defaults(qtbot, tmp_path: Path) -> None:
    workspace = tmp_path / "ws"
    engine = load_manifest(write_engine(tmp_path))
    params_file = tmp_path / "engines" / "fixture" / "params_run.json"
    panel = open_panel(qtbot, engine, FormStateStore(workspace))
    panel.choose_preset("careful")
    panel.form.widget("iters").setValue(21)
    panel.save_form_state()

    params_file.write_text("{broken", encoding="utf-8")
    broken = open_panel(qtbot, engine, FormStateStore(workspace))
    assert broken.form is None
    params_file.write_text(json.dumps(PARAMS), encoding="utf-8")   # fixed
    broken.set_artifacts(ARTIFACTS)                                # the tree's Refresh
    assert broken.current_preset() == ("careful", True)
    assert broken.form.raw_values()["iters"] == 21
    broken.save_form_state()
    assert FormStateStore(workspace).get("fixture/run").values["iters"] == 21


def test_unsaved_edits_survive_a_params_file_that_breaks_and_is_fixed(qtbot, tmp_path: Path) -> None:
    engine = load_manifest(write_engine(tmp_path))
    params_file = tmp_path / "engines" / "fixture" / "params_run.json"
    panel = open_panel(qtbot, engine)
    panel.form.widget("iters").setValue(33)                        # never saved
    params_file.write_text("{broken", encoding="utf-8")
    panel.set_artifacts(ARTIFACTS)
    assert panel.form is None
    params_file.write_text(json.dumps(PARAMS), encoding="utf-8")
    panel.set_artifacts(ARTIFACTS)
    assert panel.form.raw_values()["iters"] == 33
    assert panel.current_preset() == ("fast", True)


def test_a_file_dropped_as_missing_does_not_come_back_from_the_session(qtbot, engine, tmp_path: Path) -> None:
    panel = open_panel(qtbot, engine)
    doomed = tmp_path / "soon deleted.csv"
    doomed.write_bytes(b"")
    panel.picker("previous")._add_external(ExternalFile(doomed))
    panel._action_combo.setCurrentIndex(1)                         # leave: the file is on record
    doomed.unlink()
    panel._action_combo.setCurrentIndex(0)                         # back: it no longer exists
    assert panel.picker("previous").value() is None
    assert panel.picker("previous").externals() == []
    assert panel.state_note == "1 saved setting was no longer valid and was reset."


def test_a_chosen_artifact_that_leaves_the_refreshed_list_is_waited_for(qtbot, engine, tmp_path: Path) -> None:
    """Within a session too: the slot never takes another artifact, and the
    choice is still on record when the artifact is back."""
    workspace = tmp_path / "ws"
    panel = open_panel(qtbot, engine, FormStateStore(workspace))
    panel.picker("cloud")._combo.setCurrentIndex(2)                # the operator chooses s3
    panel.picker("previous")._combo.setCurrentIndex(1)             # and a__stats

    panel.set_artifacts([])                                        # e.g. runs/ unreachable for a moment
    assert panel.picker("cloud").value() is None and panel.picker("previous").value() is None
    panel.set_artifacts(ARTIFACTS)
    assert snapshot(panel)["slots"]["cloud"] == "artifact:s3"      # not s1, the first entry
    assert snapshot(panel)["slots"]["previous"] == "artifact:a__stats"

    without_s3 = [a for a in ARTIFACTS if a.artifact_id != "s3"]
    panel.set_artifacts(without_s3)                                # other artifacts remain
    assert panel.picker("cloud").value() is None                   # empty, not another artifact
    panel.save_form_state()
    assert FormStateStore(workspace).get("fixture/run").inputs["cloud"] == {"artifact": "s3"}   # still on record
    panel.set_artifacts(ARTIFACTS)
    assert snapshot(panel)["slots"]["cloud"] == "artifact:s3"

    panel.set_artifacts(without_s3)
    panel.picker("cloud")._combo.setCurrentIndex(0)                # the operator picks s1 instead
    panel.set_artifacts(ARTIFACTS)
    assert snapshot(panel)["slots"]["cloud"] == "artifact:s1"      # and that choice stands


def test_a_studio_that_only_shows_an_action_does_not_undo_another_studios_run(qtbot, engine, tmp_path: Path) -> None:
    workspace = tmp_path / "ws"
    seed = open_panel(qtbot, engine, FormStateStore(workspace))
    seed.form.widget("iters").setValue(11)
    seed.save_form_state()

    idle = open_panel(qtbot, engine, FormStateStore(workspace))    # two studios on one project
    busy = open_panel(qtbot, engine, FormStateStore(workspace))
    busy.form.widget("iters").setValue(44)
    busy._run_button.click()                                       # Run saves what was launched
    idle.set_artifacts(ARTIFACTS)                                  # a refresh in the idle studio
    idle.save_form_state()                                         # and it closes, untouched
    assert FormStateStore(workspace).get("fixture/run").values["iters"] == 44
