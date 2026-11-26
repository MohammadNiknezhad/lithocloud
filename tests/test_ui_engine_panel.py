"""Engine panel: discovery listing, action switching, pickers, run requests."""

from __future__ import annotations

from pathlib import Path

import pytest

from lithocloud.core import Artifact, find_engines
from lithocloud.ui.engine_panel import EnginePanel
from lithocloud.ui.job_runner import JobRequest


def fake_artifact(artifact_id: str, type_: str) -> Artifact:
    return Artifact(artifact_id=artifact_id, type=type_, files=("f",))


@pytest.fixture()
def panel(qtbot, repo_root: Path) -> EnginePanel:
    widget = EnginePanel()
    qtbot.addWidget(widget)
    engines = [e for e in find_engines(repo_root, include_private=True) if e.id == "demo"]
    assert [e.id for e in engines] == ["demo"], "the _demo engine must exist"
    widget.set_engines(engines)
    return widget


def test_selecting_the_engine_offers_its_actions(panel: EnginePanel) -> None:
    engine = panel.current_engine()
    assert engine is not None and engine.id == "demo"

    action = panel.current_action()
    assert action is not None and action.id == "run"

    panel._action_combo.setCurrentIndex(1)
    assert panel.current_action().id == "ask"


def test_the_form_is_generated_from_the_params_json(panel: EnginePanel) -> None:
    form = panel.form
    assert form is not None
    assert set(form.spec.keys) == {"seconds", "steps", "rows", "mode", "message"}
    # the demo's default preset 'quick' is applied on load (A4): its three
    # values over the params defaults, everything else at the default
    assert form.values() == {**form.spec.defaults(), "seconds": 1.0, "steps": 3, "rows": 10}
    assert panel.current_preset() == ("quick", False)


def test_the_demo_crash_mode_shows_only_under_the_crash_preset(panel: EnginePanel) -> None:
    """The demo exercises the virtual 'preset' field: 'mode' is gated on the
    'slow_crash' preset, whose warning line appears with it."""
    form = panel.form
    assert not form.widget("mode").isVisibleTo(form)              # 'quick': hidden
    assert panel._preset_warning.isHidden()

    panel.choose_preset("slow_crash")
    assert form.widget("mode").isVisibleTo(form)
    assert form.values()["mode"] == "crash" and form.values()["steps"] == 12
    assert not panel._preset_warning.isHidden()
    assert "exit" in panel._preset_warning.text().lower()
    assert panel.current_preset() == ("slow_crash", False)

    # 'ask' declares no presets: no preset row; since A6 it has its own params
    # file (params_ask.json), whose 'mode' has no preset gate - the form opens
    # at its defaults
    panel._action_combo.setCurrentIndex(1)
    assert panel.current_preset() is None
    assert set(panel.form.spec.keys) == {"message", "accept_mapping", "mode"}
    assert panel.form.values() == panel.form.spec.defaults()
    assert panel.form.values()["mode"] == "normal"


def test_pickers_offer_only_type_compatible_artifacts(panel: EnginePanel) -> None:
    panel.set_artifacts(
        [
            fake_artifact("a__stats", "table"),
            fake_artifact("b__cloud", "pointcloud"),
            fake_artifact("c__older_stats", "table"),
        ]
    )

    picker = panel.picker("previous")
    assert picker is not None
    combo = picker._combo
    # "(none)" for the optional slot + the two tables; the pointcloud is absent
    labels = [combo.itemText(i) for i in range(combo.count())]
    assert labels == ["(none)", "a__stats", "c__older_stats"]


def test_run_emits_a_complete_job_request(qtbot, panel: EnginePanel) -> None:
    stats = fake_artifact("a__stats", "table")
    panel.set_artifacts([stats])
    panel.picker("previous")._combo.setCurrentIndex(1)  # choose the artifact
    panel.form.widget("steps").setValue(4)                # an edit after the 'quick' preset

    captured: list[JobRequest] = []
    panel.run_requested.connect(captured.append)
    panel._run_button.click()

    assert len(captured) == 1
    request = captured[0]
    assert request.engine.id == "demo"
    assert request.action.id == "run"
    assert request.params["steps"] == 4
    assert request.inputs == {"previous": stats}
    assert request.input_ids() == {"previous": "a__stats"}
    assert (request.preset, request.preset_modified) == ("quick", True)   # A4


def test_optional_input_may_stay_none(qtbot, panel: EnginePanel) -> None:
    panel.set_artifacts([])

    captured: list[JobRequest] = []
    panel.run_requested.connect(captured.append)
    panel._run_button.click()

    assert len(captured) == 1
    assert captured[0].inputs == {}


def test_no_engines_disables_run(qtbot) -> None:
    widget = EnginePanel()
    qtbot.addWidget(widget)
    widget.set_engines([])
    assert widget._run_button.isEnabled() is False


def test_refreshing_artifacts_rebuilds_pickers(panel: EnginePanel) -> None:
    panel.set_artifacts([])
    assert panel.picker("previous")._combo.count() == 1  # just "(none)"

    panel.set_artifacts([fake_artifact("new__stats", "table")])
    assert panel.picker("previous")._combo.count() == 2
