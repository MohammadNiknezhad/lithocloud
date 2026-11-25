"""Session V7 item 5 (2026-11-25): the demo engine's 'fields' action - record
rows (an optional column, bounds), a three-number point with Browse
(required) and a two-number face without, a preset that sets them - end to
end; and the demo progress action's composed sub text (A8 extension)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings

from lithocloud.core import load_manifest, load_params
from lithocloud.core.presets import load_presets
from lithocloud.ui import settings
from lithocloud.ui.engine_panel import EnginePanel
from lithocloud.ui.job_panel import JobPanel
from lithocloud.ui.job_runner import JobRequest, JobRunner
from lithocloud.ui.number_tuple_widget import NumberTupleWidget
from lithocloud.ui.record_list_widget import RecordListWidget

TIMEOUT_MS = 60_000
EXAMPLE = {
    "sets": [{"id": 1, "dip": 62.0, "dip_direction": 135.0}, {"dip": 10.5, "dip_direction": 300.0}],
    "point": [607760.5, 5047840.25, -10.0],
    "face": [75.0, 200.0],
}


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch, tmp_path: Path):
    new_ini, legacy_ini = str(tmp_path / "lithocloud.ini"), str(tmp_path / "legacy.ini")
    monkeypatch.setattr(settings, "_store", lambda: QSettings(new_ini, QSettings.Format.IniFormat))
    monkeypatch.setattr(settings, "_legacy_store", lambda: QSettings(legacy_ini, QSettings.Format.IniFormat))


@pytest.fixture()
def demo(repo_root: Path):
    return load_manifest(repo_root / "engines" / "_demo")


def test_the_fields_action_declares_both_types_and_a_preset_that_sets_them(demo) -> None:
    action = demo.action("fields")
    params = load_params(demo.params_path("fields"))
    sets, point, face = params.field("sets"), params.field("point"), params.field("face")
    assert sets.type == "record_list" and [c.key for c in sets.columns] == ["id", "dip", "dip_direction"]
    assert sets.columns[0].optional and sets.columns[2].max_exclusive and sets.columns[1].max == 90
    assert (point.type, point.count, point.browse, point.required) == ("number_tuple", 3, True, True)
    assert (face.type, face.count, face.browse, face.required) == ("number_tuple", 2, False, False)
    presets = load_presets(demo.presets_path("fields"), params)
    assert presets.default == "blank" and presets.get("example").values == EXAMPLE
    assert action.progress is None and [o.key for o in action.outputs] == ["received"]


def test_the_example_runs_end_to_end(qtbot, tmp_path: Path, demo) -> None:
    runner = JobRunner(tmp_path / "ws")
    lines: list = []
    finished: list = []
    runner.job_log.connect(lines.append)
    runner.job_finished.connect(lambda job, code, ok: finished.append((job, ok)))
    runner.submit(JobRequest(engine=demo, action=demo.action("fields"), params=EXAMPLE, preset="example"))
    qtbot.waitUntil(lambda: bool(finished), timeout=TIMEOUT_MS)
    job, ok = finished[0]
    assert ok, lines[-10:]
    assert [line for line in lines if line.startswith("WARNING")] == []
    assert json.loads((job.run_dir / "fields.json").read_text(encoding="utf-8")) == EXAMPLE
    assert json.loads((job.run_dir / "outputs.json").read_text(encoding="utf-8")) == {"received": ["fields.json"]}


def test_the_panel_asks_for_the_point_then_sends_the_example(qtbot, demo) -> None:
    panel = EnginePanel()
    qtbot.addWidget(panel)
    panel.set_engines([demo])
    panel._action_combo.setCurrentIndex([a.id for a in demo.actions].index("fields"))
    panel.resize(560, 760)
    panel.show()
    sent: list = []
    panel.run_requested.connect(sent.append)
    assert isinstance(panel.form.widget("sets"), RecordListWidget)
    assert isinstance(panel.form.widget("point"), NumberTupleWidget)
    assert panel.form.widget("point").browse_button is not None and panel.form.widget("face").browse_button is None
    panel._run_button.click()                                                # 'Blank': the point is empty
    assert sent == [] and panel.fill_line_text() == "Fill first: Reference point"
    panel.choose_preset("example")
    panel._run_button.click()
    assert len(sent) == 1 and {key: sent[0].params[key] for key in EXAMPLE} == EXAMPLE
    panel.form.widget("face").boxes[1].setText("")                           # a partial face
    panel._run_button.click()
    assert len(sent) == 1
    assert panel._status.text() == "Face (dip, direction): fill all 2 boxes (Dip, Dip direction) or none - " \
                                   "Dip direction is empty"


def test_the_demo_progress_shows_a_composed_sub_text(qtbot, tmp_path: Path, demo, repo_root: Path) -> None:
    """The search stage writes method, K, k_index and k_total; the other stages
    write them null, so the sub text is there only while it searches."""
    assert demo.action("progress").progress.templates("sub") == ("{method}", "K={K}", "({k_index} of {k_total})")
    params = {**load_params(demo.params_path("progress")).defaults(), "seconds": 2.5}
    runner = JobRunner(tmp_path / "ws")
    panel = JobPanel()
    qtbot.addWidget(panel)
    panel.show()
    runner.job_started.connect(lambda job: panel.job_started(job.run_dir.name, runner.queued, run_dir=job.run_dir,
                                                             progress=job.request.action.progress))
    display = panel.progress_display
    steps: list = []
    display.updated.connect(lambda: steps.append(display.step_label.text()))
    finished: list = []
    runner.job_finished.connect(lambda job, code, ok: finished.append(ok))
    runner.job_finished.connect(lambda *_args: panel.job_finished())
    runner.submit(JobRequest(engine=demo, action=demo.action("progress"), params=params))
    qtbot.waitUntil(lambda: bool(finished), timeout=TIMEOUT_MS)
    assert finished == [True]
    searching = [text for text in steps if text.startswith("searching")]
    assert searching, steps
    assert all(text.startswith("searching  ·  multi-start K=") and " of 4)" in text for text in searching), searching
    assert any(text.startswith("counting rows") and "·" not in text for text in steps)   # no sub there
