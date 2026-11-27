"""geohazard plug - the record and point fields (session V9 item 1).

stereonet.exclude_sets, kinematics.declared_joint_families and
kinematics.face_surface_families are the shell's record_list (A10): the column
keys - and which one may stay empty - read from EI's valid examples, each
column's type, label and bounds from form_overlay.json record_columns, the
pipeline loader's bounds written once (Mohammad, 2026-11-26: EI gives none) and
checked here against the real loader on both sides of every bound. The
reference and the global face override are number_tuple fields. EI's examples
are the test vectors (the shell's own field check included); an earlier run's
record that holds the older plug's text is read once by 'Same as the continued
run', with one log line.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

import pytest

from lithocloud.core import ParamsError, load_manifest, load_params

from geohazard_support import *  # noqa: F401,F403  (the shared names; see its __all__)
from geohazard_support import (  # noqa: F401  (named again for the reader)
    ENGINE_DIR, REFERENCE, adapter, ei_key, fake_engine, generator, interface, pin_interface, preset_params,
    previous_studio_run, sibling, spec_for, _pipeline_config_module,
)

STAGES = adapter.STAGES
RECORD_PATHS = ("stereonet.exclude_sets", "kinematics.declared_joint_families", "kinematics.face_surface_families")
TUPLE_PATHS = ("orientation.reference", "stereonet.face_override_dip_dipdir")
FIVE = RECORD_PATHS + TUPLE_PATHS
COLUMN_LABELS = {"id": "Set id", "dip": "Dip (deg)", "dip_direction": "Dip direction (deg)",
                 "tolerance_deg": "Tolerance (deg)"}
OVERLAY = json.loads((ENGINE_DIR / "form_overlay.json").read_text(encoding="utf-8"))


def field_key(path: str) -> str:
    entry = adapter._entry(path)
    return entry["fields"]["xyz"] if entry["widget"] == "reference" else entry["field"]


# -- the five fields as declared ------------------------------------------------------ #


@pytest.mark.parametrize("action", ["run", "redo_stage"])
def test_the_record_fields_are_record_lists_with_the_four_columns(action: str) -> None:
    spec = spec_for(action)                                     # the shell's own loader
    for path in RECORD_PATHS:
        field = spec.field(field_key(path))
        assert field.type == "record_list" and field.default == [], path
        assert [column.key for column in field.columns] == list(COLUMN_LABELS), path
        assert [column.label for column in field.columns] == list(COLUMN_LABELS.values()), path
        assert [column.type for column in field.columns] == ["int", "float", "float", "float"], path
        bounds = [(column.min, column.min_exclusive, column.max, column.max_exclusive) for column in field.columns]
        assert bounds == [(0, False, None, False), (0, False, 90, False), (0, False, 360, True),
                          (0, True, 90, False)], path
        optional = [column.key for column in field.columns if column.optional]
        assert optional == (["id"] if path == "stereonet.exclude_sets" else []), path   # the axial target
        assert field.required is False, path


@pytest.mark.parametrize("action", ["run", "redo_stage"])
def test_the_point_fields_are_number_tuples(action: str) -> None:
    spec = spec_for(action)
    reference = spec.field("reference_xyz")
    assert (reference.type, reference.default, reference.labels, reference.browse) == (
        "number_tuple", None, ("E / dx", "N / dy", "Z / dz"), True)
    assert reference.label == "Reference point (E N Z)"               # the A2-pinned label stays
    assert reference.min is None and reference.max is None
    assert reference.required == ("confirm" if action == "run" else False)     # V6: the run form only
    assert reference.visible_when.field == "reference_mode"
    face = spec.field("stereonet_face_override_dip_dipdir")
    assert (face.type, face.default, face.labels, face.browse) == (
        "number_tuple", None, ("Dip", "Dip direction"), False)
    assert face.min is None and face.max is None                  # EI gives none, the loader checks none
    assert face.required is False


def test_the_columns_are_written_once_in_the_overlay_and_cite_the_loader() -> None:
    spec = OVERLAY["record_columns"]
    assert "family_entry_errors" in spec["source"] and "exclude_sets" in spec["source"]
    assert [column["key"] for column in spec["columns"]] == list(COLUMN_LABELS)
    assert all("optional" not in column for column in spec["columns"])        # read from EI, never typed
    for path in RECORD_PATHS:
        assert "axial" not in OVERLAY["keys"][path] and "columns" not in OVERLAY["keys"][path], path
        assert adapter._entry(path)["columns"] == [
            column.to_dict() for column in spec_for("run").field(field_key(path)).columns], path
    # the adapter's typed copy of the bounds is gone (decision 1): its only record check reads the columns
    source = (ENGINE_DIR / "adapter.py").read_text(encoding="utf-8")
    for typed in ("[0, 90]", "[0, 360)", "(0, 90]", "RECORD_KEYS", "parse_records", "records_text"):
        assert typed not in source, typed


@sibling
def test_the_columns_come_from_the_interfaces_entries() -> None:
    """The generated table's columns (tests/test_geohazard_generator.py proves
    it is the generator's output) against EI: the order of the longest {...}
    list of the elements text, the keys its valid entries hold, an int column
    only where every example is a whole number (a float column takes any
    number), optional where an entry leaves the key out."""
    for path in RECORD_PATHS:
        valid = [example["value"] for example in ei_key(path)["examples"]["valid"] if "with" not in example]
        entries = [item for value in valid for item in value if isinstance(item, dict)]
        named = max(([part.strip() for part in group.split(",")]
                     for group in re.findall(r"\{([^{}]*)\}", ei_key(path)["elements"])), key=len)
        columns = adapter._entry(path)["columns"]
        assert named == [column["key"] for column in columns], path
        assert {name for item in entries for name in item} == set(named), path
        for column in columns:
            values = [item[column["key"]] for item in entries if column["key"] in item]
            assert values and all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in values)
            if column["type"] == "int":
                assert all(isinstance(value, int) for value in values), (path, column)
            assert bool(column.get("optional")) is any(column["key"] not in item for item in entries), path


def test_a_column_or_a_tuple_the_interface_does_not_give_is_refused() -> None:
    entry = {"path": "x", "examples": {"valid": [{"value": [{"id": 1, "dip": 2.0}]}]}, "elements": "{id, dip}"}
    builder = generator.Builder.__new__(generator.Builder)
    builder.overlay = OVERLAY
    with pytest.raises(generator.GeneratorError, match="elements text names the entry keys"):
        builder._record_columns(entry, "keys.x")
    with pytest.raises(generator.GeneratorError, match="one length of 2 or 3"):
        builder._tuple_count(entry, "keys.x", [[1.0], [1.0, 2.0]])
    with pytest.raises(generator.GeneratorError, match="needs 'labels', 3 non-empty texts"):
        builder._tuple_shape({"labels": ["E", "N"]}, 3, "keys.x")


# -- the loader's bounds, on both sides --------------------------------------------- #


def _loader_accepts(module, config: dict, tmp_path: Path) -> bool:
    path = tmp_path / "config.json"
    path.write_text(json.dumps(config, ensure_ascii=True), encoding="utf-8")
    try:
        module.PipelineConfig.from_json(str(path))
    except SystemExit:
        return False
    return True


def _probes(column: dict) -> list:
    """(value, inside?) on both sides of each of the column's bounds."""
    out = []
    for name, outward in (("min", -1), ("max", 1)):
        bound = column.get(name)
        if bound is None:
            continue
        exclusive = bool(column.get(name + "_exclusive"))
        step = 1 if column["type"] == "int" else 0.25
        out += [(bound, not exclusive), (bound - outward * step, True), (bound + outward * step, False)]
    if column["type"] == "int":
        out.append((1.5, False))
    return out


@sibling
@pytest.mark.parametrize("path", RECORD_PATHS)
def test_every_bound_is_the_loaders_own_on_both_sides(path: str, tmp_path: Path) -> None:
    """Decision 1 (2026-11-26): the record_columns bounds against the real
    loader - the value at each bound and on each side of it is accepted or
    refused alike by the loader, the adapter's check and the shell's."""
    module = _pipeline_config_module()
    columns = adapter._entry(path)["columns"]
    shell = {column.key: column for column in spec_for("run").field(field_key(path)).columns}
    base = {"id": 2, "dip": 62.0, "dip_direction": 135.0, "tolerance_deg": 10.0}
    section, _dot, key = path.rpartition(".")
    checked = 0
    for column in columns:
        for value, inside in _probes(column):
            row = {**base, column["key"]: value}
            loader = _loader_accepts(module, {section: {key: [row]}}, tmp_path)
            try:
                adapter.check_rows(columns, [row], what=path)
                plug = True
            except adapter.AdapterError:
                plug = False
            assert loader is plug is inside is (shell[column["key"]].problem(value) is None), (path, column, value)
            checked += 1
    assert checked >= 13, checked


@sibling
def test_an_entry_without_id_is_the_loaders_axial_target_only_for_the_exclusions(tmp_path: Path) -> None:
    module = _pipeline_config_module()
    axial = {"dip": 75.0, "dip_direction": 120.0, "tolerance_deg": 10.0}
    for path in RECORD_PATHS:
        section, _dot, key = path.rpartition(".")
        loader = _loader_accepts(module, {section: {key: [axial]}}, tmp_path)
        try:
            adapter.check_rows(adapter._entry(path)["columns"], [axial], what=path)
            plug = True
        except adapter.AdapterError:
            plug = False
        assert loader is plug is (path == "stereonet.exclude_sets"), path


# -- EI's examples as vectors: form value -> the shell's check -> config -> the loader ---- #


def _vectors(kind: str) -> list:
    if not INTERFACE_FILE.is_file():
        return []
    return [pytest.param(path, example, id="{0}[{1}]".format(path, index))
            for path in FIVE for index, example in enumerate(ei_key(path)["examples"][kind])]


def _typed(path: str, example: dict) -> dict:
    """The form values of an example (its 'with' keys too), through adapter.to_form."""
    values = dict(adapter.to_form(adapter._entry(path), example["value"]))
    for other, value in example.get("with", {}).items():
        values.update(adapter.to_form(adapter._entry(other), value))
    return values


def _preset_for(values: dict) -> str:
    legacy = any(key in values and values[key] is True for key in ("kinematics_legacy_mode",)) or \
        values.get("reference_mode") == adapter.LEGACY_UP
    return "legacy_aug2026" if legacy else "audited"


@sibling
@pytest.mark.parametrize(("path", "example"), _vectors("valid"))
def test_each_valid_example_round_trips_through_the_form(path: str, example: dict, tmp_path: Path) -> None:
    """examples.valid -> the form's value -> the shell's own field check ->
    the config the run writes -> the strict loader accepts it. Two valid
    values have no form value (bare set ids: the Legacy form of the
    exclusions, whose field is hidden under the Legacy preset; null: the
    reference left empty) - tests/test_geohazard_config.py lists them."""
    try:
        values = _typed(path, example)
    except ValueError:
        assert path == "stereonet.exclude_sets" and any(not isinstance(item, dict) for item in example["value"])
        return
    if path == "orientation.reference" and example["value"] is None:
        assert values == {}
        return
    preset = _preset_for(values)
    spec = spec_for("run")
    for key, value in values.items():
        spec.field(key).check(value)                            # the shell's own check
    params = preset_params(preset, "run", **{"reference_xyz": REFERENCE, **values})
    config = adapter.build_config_overrides(params)
    section, _dot, key = path.rpartition(".")
    written = config.get(section, {}).get(key, ei_key(path)["default"])
    expected = example["value"]
    if path == "stereonet.exclude_sets" and expected == []:
        expected = []                                            # 'Ask about exclusion': [] is written
    assert adapter.same_value(written, expected), (path, written, expected)
    assert _loader_accepts(_pipeline_config_module(), config, tmp_path), (path, example)


@sibling
@pytest.mark.parametrize(("path", "example"), _vectors("invalid"))
def test_each_invalid_example_is_refused_by_the_form_or_before_launch(path: str, example: dict) -> None:
    """examples.invalid: the form cannot hold it (to_form), or the shell's own
    field check refuses it, or the adapter refuses it before launch - or a
    field its 'with' needs hides it under every preset, so it is never sent."""
    try:
        values = _typed(path, example)
    except ValueError:
        return                                                  # no form value says it
    spec = spec_for("run")
    for key, value in values.items():
        try:
            spec.field(key).check(value)
        except ParamsError:
            return                                              # the form's own check
    for preset in ("audited", "working_set", "legacy_aug2026"):
        params = preset_params(preset, "run", **{"reference_xyz": REFERENCE, **values})
        try:
            config = adapter.build_config_overrides(params)
        except adapter.AdapterError:
            continue                                            # refused before launch
        section, _dot, key = path.rpartition(".")
        sent = config.get(section, {}).get(key, "omitted")
        if example["value"] == adapter.LEGACY_UP and sent == adapter.LEGACY_UP:
            # the token without its waiver: the form always writes the waiver with it (also_writes)
            assert config["orientation"]["allow_legacy_up"] is True, preset
            continue
        together = all(adapter.same_value(config.get(other.rpartition(".")[0], {}).get(other.rpartition(".")[2]),
                                          value) for other, value in example.get("with", {}).items())
        assert not (adapter.same_value(sent, example["value"]) and together), (preset, path, example)


# -- the older plug's text in an earlier run's record (item 1d) ----------------------- #

OLD_TEXT = {
    "reference_xyz": "607760.0, 5047840.0 -10",
    "stereonet_exclude_sets": "0 62 135 10; 75 120 10",
    "stereonet_face_override_dip_dipdir": "70, 135",
    "kinematics_declared_joint_families": "1 45 90 10",
    "kinematics_face_surface_families": "",
}
NEW_VALUES = {
    "reference_xyz": [607760.0, 5047840.0, -10.0],
    "stereonet_exclude_sets": [{"id": 0, "dip": 62.0, "dip_direction": 135.0, "tolerance_deg": 10.0},
                               {"dip": 75.0, "dip_direction": 120.0, "tolerance_deg": 10.0}],
    "stereonet_face_override_dip_dipdir": [70.0, 135.0],
    "kinematics_declared_joint_families": [{"id": 1, "dip": 45.0, "dip_direction": 90.0, "tolerance_deg": 10.0}],
    "kinematics_face_surface_families": [],
}


def _earlier(tmp_path: Path, old: dict, record: str = "form_values.json"):
    """An earlier job whose record holds *old* (the older plug's text) - its config the one the new values give."""
    new = preset_params("audited", "run", **{"reference_xyz": REFERENCE, **NEW_VALUES})
    recorded = {**new, **old}
    return previous_studio_run(tmp_path, recorded, record=record, config=adapter.settings_config(new))


@pytest.mark.parametrize("record", ["form_values.json", "params.json"])
def test_same_reads_the_older_text_as_todays_values_and_says_so_once(tmp_path: Path, record: str) -> None:
    native = _earlier(tmp_path, OLD_TEXT, record)
    older: list = []
    values = adapter.earlier_form_values(native, older)
    for key, value in NEW_VALUES.items():
        assert values[key] == value, key
    assert len(older) == 1
    line = older[0]
    assert line.startswith("settings: {0} was written by an older plug: the text of ".format(native.parent / record))
    for label in ("'Reference point (E N Z)'", "'Excluded sets'", "'Global face override'",
                  "'Declared joint families'", "'Face-surface families'"):
        assert label in line, label
    assert line.endswith("was read as today's field values") and "\n" not in line
    # the values read pass every check of today's form (the shell's too)
    spec = spec_for("redo_stage")
    for key in NEW_VALUES:
        spec.field(key).check(values[key])
    # a record without text: no line
    fresh = previous_studio_run(tmp_path / "fresh", preset_params("audited", "run", reference_xyz=REFERENCE),
                                record="form_values.json")
    older.clear()
    adapter.earlier_form_values(fresh, older)
    assert older == []


def test_an_unreadable_older_text_is_refused_unless_its_field_was_hidden(tmp_path: Path) -> None:
    native = _earlier(tmp_path / "shown", {**OLD_TEXT, "kinematics_declared_joint_families": "1 45 90"})
    with pytest.raises(adapter.AdapterError) as raised:
        adapter.earlier_form_values(native)
    text = str(raised.value)
    assert text.startswith("Settings 'Same as the continued run': the settings recorded for the run being continued")
    assert "kinematics_declared_joint_families: the older text row '1 45 90' holds 3 numbers, not 4" in text
    # a bound the text breaks: the column check says it (the bounds are written once)
    native = _earlier(tmp_path / "bound", {**OLD_TEXT, "stereonet_exclude_sets": "0 95 135 10"})
    with pytest.raises(adapter.AdapterError, match=r"stereonet_exclude_sets: row 1, Dip \(deg\): 95.0 is above"):
        adapter.earlier_form_values(native)
    # hidden in that run ('All sets are joints' ticked): never sent - left out, and said in the same line;
    # a text that reads but breaks a bound was never checked either (review of V9)
    for junk in ("half typed", "1 95 10 5"):
        hidden = {**OLD_TEXT, "kinematics_all_sets_are_joints": True, "kinematics_face_surface_families": junk}
        native = _earlier(tmp_path / ("hidden" + str(len(junk))), hidden)
        older: list = []
        values = adapter.earlier_form_values(native, older)
        assert values["kinematics_face_surface_families"] == [], junk
        assert len(older) == 1 and "the unused text of 'Face-surface families' (hidden in that run) was left out" \
            in older[0], junk


def test_same_no_longer_checks_the_fields_this_form_gives(tmp_path: Path) -> None:
    """A redo job of V3-V5 may record 'Redo from stage' = 01_ingest, which the
    form no longer offers (V9 item 5b): 'Same' replaces it with this form's
    choice, so it is not checked."""
    native = previous_studio_run(tmp_path, {**preset_params("audited", "redo_stage", reference_xyz=REFERENCE),
                                            "redo": "01_ingest"}, record="form_values.json")
    assert adapter.earlier_form_values(native)["redo"] == "01_ingest"


def test_a_continued_run_logs_the_line_and_runs_on_the_values_read(tmp_path: Path, monkeypatch, capsys) -> None:
    native = _earlier(tmp_path / "earlier", OLD_TEXT)
    pin_interface(monkeypatch, tmp_path)
    engine = fake_engine(monkeypatch)
    params = preset_params("audited", "redo_stage", reference_xyz=REFERENCE, to_stage="06_hazard", redo="05_stereonet")
    (tmp_path / "params.json").write_text(json.dumps(params), encoding="utf-8")
    run_dir = tmp_path / "job"
    run_dir.mkdir()
    code = adapter.main(["redo_stage", "--params", str(tmp_path / "params.json"), "--out", str(run_dir),
                         "--previous=" + str(native / "resolved_run.json")])
    assert code == 0 and len(engine.commands) == 1
    out = capsys.readouterr().out
    assert sum("was written by an older plug" in line for line in out.splitlines()) == 1
    config = json.loads((run_dir / adapter.CONFIG_NAME).read_text(encoding="utf-8"))
    assert config["stereonet"]["exclude_sets"] == NEW_VALUES["stereonet_exclude_sets"]
    assert config["stereonet"]["face_override_dip_dipdir"] == [70.0, 135.0]
    saved = json.loads((run_dir / adapter.FORM_VALUES_NAME).read_text(encoding="utf-8"))
    assert saved["stereonet_exclude_sets"] == NEW_VALUES["stereonet_exclude_sets"]   # today's values from now on


def test_only_the_five_fields_are_read_from_text() -> None:
    """No other compatibility code (V9 item 1d): a text in any other field is checked as it is."""
    fields = {key: field for key, field in adapter._form_fields("params_redo.json").items()
              if field["type"] in ("record_list", "number_tuple")}
    assert set(fields) == {field_key(path) for path in FIVE}
    problems: list = []
    values, note = adapter._read_older_text({"edges_min_chain_length_m": "0.4", **OLD_TEXT},
                                            adapter._form_fields("params_redo.json"), Path("x"), problems)
    assert values["edges_min_chain_length_m"] == "0.4" and problems == [] and note


def test_the_shell_builds_the_run_form_with_the_new_widgets(qapp, monkeypatch, tmp_path: Path) -> None:
    """The A10 widgets carry the five fields in the studio (the label policy of
    A2 is tests/test_ui_form_labels.py's, unchanged). Never the registry: the
    settings store is an INI file in tmp_path."""
    from PySide6.QtCore import QSettings
    from lithocloud.ui import settings
    from lithocloud.ui.param_form import ParamForm
    from lithocloud.ui.number_tuple_widget import NumberTupleWidget
    from lithocloud.ui.record_list_widget import RecordListWidget
    ini = str(tmp_path / "settings.ini")
    monkeypatch.setattr(settings, "_store", lambda: QSettings(ini, QSettings.Format.IniFormat))
    monkeypatch.setattr(settings, "_legacy_store", lambda: QSettings(ini, QSettings.Format.IniFormat))
    form = ParamForm(load_params(ENGINE_DIR / "params_run.json"))
    assert isinstance(form._widgets["stereonet_exclude_sets"], RecordListWidget)
    assert isinstance(form._widgets["reference_xyz"], NumberTupleWidget)
    assert isinstance(form._widgets["stereonet_face_override_dip_dipdir"], NumberTupleWidget)
    try:
        values = form.values()
        assert values["reference_xyz"] is None and values["stereonet_exclude_sets"] == []
        form.set_values({**values, "reference_xyz": REFERENCE, "stereonet_exclude_sets": NEW_VALUES[
            "stereonet_exclude_sets"], "stereonet_face_override_dip_dipdir": [70.0, 135.0]})
        back = form.values()
        assert back["reference_xyz"] == REFERENCE
        assert back["stereonet_exclude_sets"] == NEW_VALUES["stereonet_exclude_sets"]
        assert back["stereonet_face_override_dip_dipdir"] == [70.0, 135.0]
        assert math.isclose(back["reference_xyz"][0], 607760.0)
    finally:
        form.deleteLater()
    assert load_manifest(ENGINE_DIR).version == "1.10.0"


def test_the_checks_of_rows_and_boxes_are_the_shells() -> None:
    """Review of V9: the shape first (a list of none, or of another length, is
    no tuple), then the empty boxes; a null cell of an optional column is said
    as the shell says it."""
    spec = spec_for("run")
    for value in ([], [None, None], [None] * 4, [1.0, 2.0]):
        with pytest.raises(adapter.AdapterError, match="expected 3 numbers or null"):
            adapter.check_tuple(3, value, what="reference_xyz")
        with pytest.raises(ParamsError, match="expected 3 numbers"):
            spec.field("reference_xyz").check(value)
    assert adapter.check_tuple(3, [None, None, None], what="x") is None
    assert spec.field("reference_xyz").check([None, None, None]) is None
    row = {"id": None, "dip": 75.0, "dip_direction": 120.0, "tolerance_deg": 10.0}
    columns = adapter._entry("stereonet.exclude_sets")["columns"]
    with pytest.raises(adapter.AdapterError, match=r"row 1, Set id: leave it out of the row when it is empty \(null "
                                                   r"is not a number\)"):
        adapter.check_rows(columns, [row], what="x")
    with pytest.raises(ParamsError, match="leave it out of the row when it is empty"):
        spec.field("stereonet_exclude_sets").check([row])
