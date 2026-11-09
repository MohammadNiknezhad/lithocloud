"""Shell additions for the ricp 0.5.0 coarse UI (2026-09-24).

* ``xyz_list`` / ``indexed_xyz_list`` field types + ``XyzListWidget``;
* ``choice_labels`` - display text per choice, the saved value unchanged;
* an operator cancel inside an engine's own window (``adapter_cancelled.txt``
  after a non-zero exit) is recorded as CANCELLED, not FAILED.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest
from PySide6.QtWidgets import QComboBox, QGroupBox

from lithocloud.core import ParamSpec, ParamsError, dump_params, list_runs, load_manifest, load_params
from lithocloud.ui.job_runner import JobRequest, JobRunner
from lithocloud.ui.param_form import ParamForm
from lithocloud.ui.xyz_list_widget import XyzListWidget

TIMEOUT_MS = 30_000


def spec_of(*fields, version: int = 2) -> ParamSpec:
    return ParamSpec.from_dict({"version": version, "fields": list(fields)})


XYZ = {"key": "pos", "label": "Positions", "type": "xyz_list", "default": []}
IXYZ = {"key": "per_scan", "label": "Per scan", "type": "indexed_xyz_list", "default": []}
MODE = {
    "key": "mode", "label": "Mode", "type": "choice", "default": "auto",
    "choices": ["auto", "gui", "none"],
    "choice_labels": ["Automatic — recommended", "Manual point picking", "None"],
}


# --------------------------------------------------------------------------- #
# xyz_list / indexed_xyz_list: the core type
# --------------------------------------------------------------------------- #


def test_xyz_list_loads_and_normalises_to_float_rows() -> None:
    spec = spec_of({**XYZ, "default": [[1, 2, 3.5]]})
    assert spec.defaults() == {"pos": [[1, 2, 3.5]]}
    assert spec.validate({"pos": ((607700.2, 5047900.4, 122),)}) == {
        "pos": [[607700.2, 5047900.4, 122.0]]
    }
    assert spec.validate({"pos": []}) == {"pos": []}
    assert all(isinstance(v, float) for v in spec.validate({"pos": [[1, 2, 3]]})["pos"][0])


@pytest.mark.parametrize(
    "bad",
    [
        "1 2 3",
        [[1, 2]],
        [[1, 2, 3, 4]],
        [["1", 2, 3]],
        [[True, 2, 3]],
        [[math.nan, 2, 3]],
        [[1, math.inf, 3]],
        [None],
        7,
    ],
)
def test_xyz_list_rejects_bad_shapes(bad) -> None:
    with pytest.raises(ParamsError, match="pos"):
        spec_of(XYZ).validate({"pos": bad})


def test_indexed_xyz_list_keeps_whole_indices_and_one_row_per_index() -> None:
    spec = spec_of(IXYZ)
    assert spec.validate({"per_scan": [[0, 1, 2, 3], [2, 4.5, 5, 6]]}) == {
        "per_scan": [[0, 1.0, 2.0, 3.0], [2, 4.5, 5.0, 6.0]]
    }
    out = spec.validate({"per_scan": [[3, 1, 2, 3]]})["per_scan"][0]
    assert isinstance(out[0], int) and not isinstance(out[0], bool)
    for bad, message in (
        ([[0, 1, 2, 3], [0, 4, 5, 6]], "more than one row"),
        ([[-1, 1, 2, 3]], "non-negative whole number"),
        ([[1.0, 1, 2, 3]], "non-negative whole number"),
        ([[True, 1, 2, 3]], "non-negative whole number"),
        ([[1, 2, 3]], r"\[index, x, y, z\]"),
        ([[1, "a", 2, 3]], "finite numbers"),
    ):
        with pytest.raises(ParamsError, match=message):
            spec.validate({"per_scan": bad})


def test_xyz_defaults_are_shape_checked_and_take_no_min_max_or_choices() -> None:
    with pytest.raises(ParamsError, match="invalid default"):
        spec_of({**XYZ, "default": [[1, 2]]})
    with pytest.raises(ParamsError, match="min"):
        spec_of({**XYZ, "min": 0})
    with pytest.raises(ParamsError, match="choices"):
        spec_of({**IXYZ, "choices": [1]})


def test_xyz_types_round_trip_through_dump(tmp_path: Path) -> None:
    spec = spec_of(
        {"key": "on", "label": "On", "type": "bool", "default": False},
        {**XYZ, "default": [[0.0, 0.0, 1.5]], "visible_when": {"field": "on", "in": [True]}},
        IXYZ,
    )
    path = dump_params(spec, tmp_path / "p.json")
    again = load_params(path)
    assert again.fields == spec.fields


def test_xyz_types_cannot_control_visibility() -> None:
    with pytest.raises(ParamsError, match="must be a choice or bool"):
        spec_of(XYZ, {"key": "x", "label": "x", "type": "str", "default": "",
                      "visible_when": {"field": "pos", "in": [[]]}})


def test_xyz_types_work_in_a_v1_file() -> None:
    """Types are not version-gated (edge_list precedent)."""
    spec = spec_of(XYZ, IXYZ, version=1)
    assert spec.keys == ("pos", "per_scan")


# --------------------------------------------------------------------------- #
# choice_labels
# --------------------------------------------------------------------------- #


def test_choice_labels_are_display_only() -> None:
    spec = spec_of(MODE)
    field = spec.field("mode")
    assert field.choice_labels == ("Automatic — recommended", "Manual point picking", "None")
    assert field.label_for("gui") == "Manual point picking"
    assert spec.validate({"mode": "gui"}) == {"mode": "gui"}     # the value, not the label
    with pytest.raises(ParamsError):
        spec.validate({"mode": "Manual point picking"})


def test_a_choice_without_labels_shows_the_choice_itself() -> None:
    field = spec_of({**MODE, "choice_labels": None}).field("mode")
    assert field.choice_labels is None and field.label_for("gui") == "gui"


@pytest.mark.parametrize(
    ("patch", "message"),
    [
        ({"choice_labels": ["a", "b"]}, "one label per choice"),
        ({"choice_labels": ["a", "a", "b"]}, "duplicates"),
        ({"choice_labels": ["a", "", "b"]}, "non-empty strings"),
        ({"choice_labels": "abc"}, "non-empty strings"),
        ({"choice_labels": ["a", 2, "b"]}, "non-empty strings"),
    ],
)
def test_choice_labels_are_validated(patch: dict, message: str) -> None:
    with pytest.raises(ParamsError, match=message):
        spec_of({**MODE, **patch})


def test_choice_labels_only_on_choice_fields_and_only_in_v2() -> None:
    with pytest.raises(ParamsError, match="only allowed for type 'choice'"):
        spec_of({"key": "s", "label": "s", "type": "str", "default": "", "choice_labels": ["x"]})
    with pytest.raises(ParamsError, match='need "version": 2'):
        spec_of(MODE, version=1)


def test_choice_labels_round_trip_through_dump(tmp_path: Path) -> None:
    spec = spec_of(MODE)
    again = load_params(dump_params(spec, tmp_path / "p.json"))
    assert again.field("mode").choice_labels == spec.field("mode").choice_labels
    assert json.loads((tmp_path / "p.json").read_text(encoding="utf-8"))["fields"][0][
        "choice_labels"
    ] == list(MODE["choice_labels"])


def test_the_form_shows_labels_and_returns_values(qtbot) -> None:
    form = ParamForm(spec_of(MODE))
    qtbot.addWidget(form)
    combo = form.widget("mode")
    assert isinstance(combo, QComboBox)
    assert [combo.itemText(i) for i in range(combo.count())] == list(MODE["choice_labels"])
    assert combo.currentText() == "Automatic — recommended"
    combo.setCurrentIndex(1)
    assert form.values() == {"mode": "gui"}
    form.set_values({"mode": "none"})
    assert combo.currentText() == "None"


# --------------------------------------------------------------------------- #
# XyzListWidget
# --------------------------------------------------------------------------- #


def test_widget_add_remove_and_exact_values(qtbot) -> None:
    widget = XyzListWidget(hint="help text")
    qtbot.addWidget(widget)
    assert widget.value() == []
    assert widget.add_from_text("607700.2", "5047900.4", "122.1")
    assert widget.add_position(1, 2, 3)
    assert widget.value() == [[607700.2, 5047900.4, 122.1], [1.0, 2.0, 3.0]]
    widget._table.selectRow(0)
    assert widget.remove_current()
    assert widget.value() == [[1.0, 2.0, 3.0]]
    widget._table.clearSelection()
    widget._table.setCurrentCell(-1, -1)
    assert not widget.remove_current() and "Select a row" in widget.message


def test_a_pasted_triple_in_x_is_split(qtbot) -> None:
    widget = XyzListWidget()
    qtbot.addWidget(widget)
    for text in ("10.2 5.4 1.7", "10.2, 5.4, 1.7", "10.2;5.4;1.7", "10.2\t5.4\t1.7"):
        widget.set_value([])
        assert widget.add_from_text(text, "", ""), text
        assert widget.value() == [[10.2, 5.4, 1.7]], text


@pytest.mark.parametrize(
    ("x", "y", "z", "message"),
    [
        ("abc", "1", "2", "not a number"),
        ("1", "", "2", "Y is empty"),
        ("nan", "1", "2", "finite"),
        ("1", "inf", "2", "finite"),
        ("1,5", "1", "2", "not a number"),
    ],
)
def test_widget_rejects_bad_entries_with_a_message(qtbot, x, y, z, message) -> None:
    widget = XyzListWidget()
    qtbot.addWidget(widget)
    assert not widget.add_from_text(x, y, z)
    assert message in widget.message
    assert widget.value() == []


def test_indexed_widget_one_position_per_scan(qtbot) -> None:
    widget = XyzListWidget(indexed=True)
    qtbot.addWidget(widget)
    assert widget.add_from_text("1", "2", "3", index=0)
    assert widget.add_from_text("4", "5", "6", index=2)
    assert not widget.add_from_text("7", "8", "9", index=2)
    assert "scan 2 already has a position" in widget.message
    assert widget.value() == [[0, 1.0, 2.0, 3.0], [2, 4.0, 5.0, 6.0]]
    assert isinstance(widget.value()[0][0], int)


def test_the_add_button_reads_the_boxes_then_clears_them(qtbot) -> None:
    widget = XyzListWidget(indexed=True)
    qtbot.addWidget(widget)
    widget._index.setValue(3)
    widget._x.setText("1.5")
    widget._y.setText("2.5")
    widget._z.setText("3.5")
    widget._add.click()
    assert widget.value() == [[3, 1.5, 2.5, 3.5]]
    assert widget._x.text() == "" and widget._index.value() == 4


def test_widget_emits_changed(qtbot) -> None:
    widget = XyzListWidget()
    qtbot.addWidget(widget)
    with qtbot.waitSignal(widget.changed, timeout=1000):
        widget.add_position(1, 2, 3)
    with qtbot.waitSignal(widget.changed, timeout=1000):
        widget.set_value([])


def test_form_round_trip_and_hidden_rows_keep_their_values(qtbot) -> None:
    spec = spec_of(
        {"key": "on", "label": "On", "type": "bool", "default": False},
        {**XYZ, "visible_when": {"field": "on", "in": [True]}},
        {**IXYZ, "visible_when": {"field": "on", "in": [True]}},
    )
    form = ParamForm(spec)
    qtbot.addWidget(form)
    form.show()
    assert form.values() == {"on": False, "pos": [], "per_scan": []}
    assert not form.is_visible("pos") and form.widget("pos").isHidden()

    form.widget("on").setChecked(True)
    assert form.is_visible("pos") and not form.widget("pos").isHidden()
    form.widget("pos").add_position(1, 2, 3)
    form.widget("per_scan").add_position(4, 5, 6, index=1)
    form.widget("on").setChecked(False)                     # hide again
    assert form.values() == {"on": False, "pos": [[1.0, 2.0, 3.0]],
                             "per_scan": [[1, 4.0, 5.0, 6.0]]}
    form.reset_to_defaults()
    assert form.values() == spec.defaults()
    assert form.findChildren(QGroupBox) == []


# --------------------------------------------------------------------------- #
# JobRunner: a cancel inside the engine's own window
# --------------------------------------------------------------------------- #


def _stub_engine(tmp_path: Path, body: str):
    folder = tmp_path / "engines" / "stub"
    folder.mkdir(parents=True)
    (folder / "adapter.py").write_text(
        "import pathlib, sys\nrun_dir = pathlib.Path(sys.argv[1])\n" + body, encoding="utf-8"
    )
    (folder / "engine.yaml").write_text(
        'id: stub\nname: Stub\nversion: "0.0"\n'
        "actions: [{id: a, label: A, outputs: [{key: out, type: report}]}]\n"
        'run: {command: "{python} adapter.py {run_dir}", cwd: .}\n',
        encoding="utf-8",
    )
    return load_manifest(folder)


def _run(qtbot, tmp_path: Path, engine) -> tuple:
    runner = JobRunner(tmp_path)
    lines: list[str] = []
    runner.job_log.connect(lines.append)
    results: list[tuple] = []
    runner.job_finished.connect(lambda job, code, ok: results.append((job, code, ok)))
    runner.submit(JobRequest(engine=engine, action=engine.action("a")))
    qtbot.waitUntil(lambda: bool(results), timeout=TIMEOUT_MS)
    return results[0], lines


def test_an_engine_window_cancel_is_recorded_as_cancelled(qtbot, tmp_path: Path) -> None:
    engine = _stub_engine(
        tmp_path,
        "run_dir.joinpath('adapter_cancelled.txt').write_text(\n"
        "    'CANCELLED by the operator in the coarse window', encoding='utf-8')\n"
        "sys.exit(1)\n",
    )
    (job, code, ok), lines = _run(qtbot, tmp_path, engine)
    assert not ok and code == 1
    assert job.engine_cancelled and not job.cancelled
    assert any("cancelled in the engine's own window" in line for line in lines)
    assert not any("FAILED" in line for line in lines)
    assert any("CANCELLED by the operator in the coarse window" in line for line in lines)
    manifest = json.loads((job.run_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["cancelled"] is True and manifest["exit_code"] == 1
    assert not (job.run_dir / "_DONE.json").exists()
    (record,) = list_runs(tmp_path)
    assert record.cancelled and not record.succeeded


def test_a_plain_failure_is_still_failed(qtbot, tmp_path: Path) -> None:
    engine = _stub_engine(tmp_path, "sys.exit(3)\n")
    (job, code, ok), lines = _run(qtbot, tmp_path, engine)
    assert not ok and code == 3 and not job.engine_cancelled
    assert any("FAILED with exit code 3" in line for line in lines)
    (record,) = list_runs(tmp_path)
    assert not record.cancelled


def test_the_cancel_file_never_un_succeeds_a_zero_exit(qtbot, tmp_path: Path) -> None:
    engine = _stub_engine(
        tmp_path,
        "import json\n"
        "run_dir.joinpath('adapter_cancelled.txt').write_text('stale', encoding='utf-8')\n"
        "run_dir.joinpath('r.txt').write_text('x', encoding='utf-8')\n"
        "run_dir.joinpath('outputs.json').write_text(json.dumps({'out': ['r.txt']}), encoding='utf-8')\n"
        "sys.exit(0)\n",
    )
    (job, code, ok), lines = _run(qtbot, tmp_path, engine)
    assert ok and code == 0 and not job.engine_cancelled
    (record,) = list_runs(tmp_path)
    assert record.succeeded and not record.cancelled
