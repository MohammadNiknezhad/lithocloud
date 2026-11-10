"""Presets files (Amendment A4, 2026-11-09): loading, every validation rule,
and the manifest's optional ``presets`` action key.

The UI row, the run record and the virtual ``preset`` field have their own
tests (test_ui_presets.py, test_runs.py) once those modules carry the feature.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from lithocloud.core import (
    PRESET_FIELD_KEY,
    PRESETS_SCHEMA_VERSION,
    ManifestError,
    ParamsError,
    ParamSpec,
    PresetsError,
    discover_engines,
    load_manifest,
    load_params,
    load_presets,
    parse_presets,
)
from lithocloud.core.manifest import Action
from lithocloud.core.params import VIRTUAL_FIELDS

from conftest import GOOD_MANIFEST, write_manifest

REPO_ROOT = Path(__file__).resolve().parents[1]

PARAMS: dict[str, Any] = {
    "version": 2,
    "fields": [
        {"key": "voxel", "label": "Voxel size (m)", "type": "float", "default": 0.05,
         "min": 0.001, "max": 5.0},
        {"key": "iters", "label": "Iterations", "type": "int", "default": 30, "min": 1},
        {"key": "tag", "label": "Tag", "type": "str", "default": "run"},
        {"key": "keep", "label": "Keep intensity", "type": "bool", "default": True},
        {"key": "method", "label": "Method", "type": "choice", "default": "centroid",
         "choices": ["centroid", "nearest"]},
        {"key": "normal_radius", "label": "Normal radius", "type": "float", "default": 1.5,
         "group": "Advanced", "collapsed": True,
         "visible_when": {"field": "method", "in": ["nearest"]}},
    ],
}

GOOD: dict[str, Any] = {
    "schema": 1,
    "default": "fast",
    "presets": {
        "fast": {"label": "Fast (default)", "values": {"voxel": 0.1, "iters": 5}},
        "careful": {
            "label": "Careful",
            "warning": "Slow: ten times the iterations.",
            "values": {"voxel": 0.01, "iters": 100, "method": "nearest", "normal_radius": 2.5},
        },
    },
}


@pytest.fixture()
def spec(tmp_path: Path) -> ParamSpec:
    path = tmp_path / "params_run.json"
    path.write_text(json.dumps(PARAMS), encoding="utf-8")
    return load_params(path)


def write_presets(tmp_path: Path, data: Any, name: str = "presets_run.json") -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def variant(**top) -> dict[str, Any]:
    """GOOD with top-level keys replaced (deep-copied)."""
    data = json.loads(json.dumps(GOOD))
    data.update(top)
    return data


def with_preset(name: str, body: Any) -> dict[str, Any]:
    data = json.loads(json.dumps(GOOD))
    data["presets"][name] = body
    return data


# --------------------------------------------------------------------------- #
# The good case
# --------------------------------------------------------------------------- #


def test_loads_a_valid_file(tmp_path: Path, spec: ParamSpec) -> None:
    path = write_presets(tmp_path, GOOD)
    presets = load_presets(path, spec, engine="demo", action="run")

    assert presets.names == ("fast", "careful")               # file order
    assert presets.labels == ("Fast (default)", "Careful")
    assert presets.default == "fast"
    assert presets.default_preset.name == "fast"
    assert presets.path == path.resolve()
    assert len(presets) == 2 and "careful" in presets and "slow" not in presets

    fast = presets.get("fast")
    assert fast.warning == ""                                 # optional, empty when absent
    assert fast.values == {"voxel": 0.1, "iters": 5}
    assert isinstance(fast.values["voxel"], float) and isinstance(fast.values["iters"], int)

    careful = presets.get("careful")
    assert careful.warning == "Slow: ten times the iterations."
    assert careful.values["normal_radius"] == 2.5             # a hidden field may be preset


def test_values_may_be_partial_or_empty(tmp_path: Path, spec: ParamSpec) -> None:
    """A preset lists what it changes; applying it fills the rest from the
    params defaults (ParamForm.set_values validates with defaults)."""
    data = with_preset("defaults", {"label": "Engine defaults", "values": {}})
    presets = parse_presets(data, spec)
    assert presets.get("defaults").values == {}
    assert spec.validate(presets.get("fast").values)["tag"] == "run"


def test_an_int_is_widened_for_a_float_field(spec: ParamSpec) -> None:
    data = with_preset("coarse", {"label": "Coarse", "values": {"voxel": 1}})
    value = parse_presets(data, spec).get("coarse").values["voxel"]
    assert isinstance(value, float) and value == 1.0        # 1 == 1.0, so check the type


def test_get_lists_the_known_names(spec: ParamSpec) -> None:
    presets = parse_presets(GOOD, spec)
    with pytest.raises(KeyError, match="no preset 'slow' \\(have: fast, careful\\)"):
        presets.get("slow")


# --------------------------------------------------------------------------- #
# Every rule, one test each (the error names engine, action, preset and key)
# --------------------------------------------------------------------------- #


def test_the_error_names_the_file_the_engine_and_the_action(tmp_path: Path, spec: ParamSpec) -> None:
    path = write_presets(tmp_path, with_preset("fast", {"label": "Fast", "values": {"bogus": 1}}))
    with pytest.raises(PresetsError) as info:
        load_presets(path, spec, engine="geohazard", action="run")
    message = str(info.value)
    assert message.startswith(str(path) + " (engine 'geohazard', action 'run'): ")
    assert "preset 'fast'" in message and "'bogus'" in message


def test_unknown_key_in_values(spec: ParamSpec) -> None:
    data = with_preset("fast", {"label": "Fast", "values": {"voxel": 0.1, "bogus": 1}})
    with pytest.raises(PresetsError, match=r"preset 'fast': key 'bogus' is not a field of the action's params file"):
        parse_presets(data, spec, where="p.json")


def test_wrong_type_in_values(spec: ParamSpec) -> None:
    data = with_preset("fast", {"label": "Fast", "values": {"voxel": "0.1"}})
    with pytest.raises(PresetsError, match=r"preset 'fast': key 'voxel': voxel: expected a number"):
        parse_presets(data, spec)
    data = with_preset("fast", {"label": "Fast", "values": {"keep": 1}})
    with pytest.raises(PresetsError, match=r"key 'keep': keep: expected true/false"):
        parse_presets(data, spec)
    data = with_preset("fast", {"label": "Fast", "values": {"iters": 2.5}})
    with pytest.raises(PresetsError, match=r"key 'iters': iters: expected a whole number"):
        parse_presets(data, spec)


def test_value_outside_the_fields_bounds(spec: ParamSpec) -> None:
    data = with_preset("fast", {"label": "Fast", "values": {"voxel": 50.0}})
    with pytest.raises(PresetsError, match=r"key 'voxel': voxel: 50.0 is above the maximum 5.0"):
        parse_presets(data, spec)
    data = with_preset("fast", {"label": "Fast", "values": {"iters": 0}})
    with pytest.raises(PresetsError, match=r"key 'iters': iters: 0 is below the minimum 1"):
        parse_presets(data, spec)


def test_value_not_among_the_choices(spec: ParamSpec) -> None:
    data = with_preset("fast", {"label": "Fast", "values": {"method": "fastest"}})
    with pytest.raises(PresetsError, match=r"key 'method': method: 'fastest' is not one of 'centroid', 'nearest'"):
        parse_presets(data, spec)


@pytest.mark.parametrize("default", ["slow", "", None, 1, ["fast"]])
def test_bad_default(spec: ParamSpec, default: Any) -> None:
    with pytest.raises(PresetsError, match=r"'default' must name one of the presets \(fast, careful\)"):
        parse_presets(variant(default=default), spec)


def test_missing_default(spec: ParamSpec) -> None:
    data = variant()
    del data["default"]
    with pytest.raises(PresetsError, match=r"'default' must name one of the presets"):
        parse_presets(data, spec)


@pytest.mark.parametrize(
    "name", ["Fast", "fast-2", "fast 2", "", "legacy.2026", "été", "fast\n", "\nfast"]
)
def test_bad_preset_name(spec: ParamSpec, name: str) -> None:
    """[a-z0-9_]+ and nothing else - a '$' anchor would let 'fast\\n' through."""
    data = variant(presets={name: {"label": "x", "values": {}}}, default=name)
    with pytest.raises(PresetsError, match=r"preset name .* must match \[a-z0-9_\]\+"):
        parse_presets(data, spec)


def test_the_reserved_field_name(tmp_path: Path) -> None:
    params = json.loads(json.dumps(PARAMS))
    params["fields"].append(
        {"key": PRESET_FIELD_KEY, "label": "Preset", "type": "str", "default": ""}
    )
    spec = ParamSpec.from_dict(params, path=tmp_path / "params_run.json")
    with pytest.raises(PresetsError, match=r"declares a field named 'preset', which is reserved"):
        parse_presets(GOOD, spec, where="presets_run.json")
    # ...but a params file WITHOUT presets may still use the name: nothing here runs for it
    assert spec.field(PRESET_FIELD_KEY).default == ""


@pytest.mark.parametrize("schema", [2, 0, "1", True, None, 1.0 + 1])
def test_schema_must_be_one(spec: ParamSpec, schema: Any) -> None:
    with pytest.raises(PresetsError, match=r"'schema' must be 1, got"):
        parse_presets(variant(schema=schema), spec)
    assert PRESETS_SCHEMA_VERSION == 1


def test_missing_schema(spec: ParamSpec) -> None:
    data = variant()
    del data["schema"]
    with pytest.raises(PresetsError, match=r"'schema' must be 1, got None"):
        parse_presets(data, spec)


@pytest.mark.parametrize("presets", [{}, [], None, "fast"])
def test_at_least_one_preset(spec: ParamSpec, presets: Any) -> None:
    with pytest.raises(PresetsError, match=r"'presets' must be an object with at least one preset"):
        parse_presets(variant(presets=presets), spec)


def test_unknown_top_level_key(spec: ParamSpec) -> None:
    with pytest.raises(PresetsError, match=r"unknown key\(s\) 'version' \(allowed: schema, default, presets\)"):
        parse_presets(variant(version=1), spec)


def test_unknown_key_inside_a_preset(spec: ParamSpec) -> None:
    data = with_preset("fast", {"label": "Fast", "values": {}, "note": "x"})
    with pytest.raises(PresetsError, match=r"preset 'fast': unknown key\(s\) 'note' \(allowed: label, warning, values\)"):
        parse_presets(data, spec)


@pytest.mark.parametrize("body", [{"values": {}}, {"label": "", "values": {}}, {"label": 3, "values": {}}])
def test_label_is_required_and_non_empty(spec: ParamSpec, body: dict) -> None:
    with pytest.raises(PresetsError, match=r"preset 'fast': 'label' must be a non-empty string"):
        parse_presets(with_preset("fast", body), spec)


def test_warning_must_be_a_string_when_given(spec: ParamSpec) -> None:
    data = with_preset("fast", {"label": "Fast", "warning": True, "values": {}})
    with pytest.raises(PresetsError, match=r"preset 'fast': 'warning' must be a string"):
        parse_presets(data, spec)


@pytest.mark.parametrize("values", [None, [], "voxel=1"])
def test_values_must_be_an_object(spec: ParamSpec, values: Any) -> None:
    data = with_preset("fast", {"label": "Fast", "values": values})
    with pytest.raises(PresetsError, match=r"preset 'fast': 'values' must be an object"):
        parse_presets(data, spec)


def test_values_key_is_required(spec: ParamSpec) -> None:
    with pytest.raises(PresetsError, match=r"preset 'fast': 'values' must be an object"):
        parse_presets(with_preset("fast", {"label": "Fast"}), spec)


def test_a_preset_body_must_be_an_object(spec: ParamSpec) -> None:
    with pytest.raises(PresetsError, match=r"preset 'fast': must be an object"):
        parse_presets(with_preset("fast", ["Fast"]), spec)


@pytest.mark.parametrize("data", [[], "x", 1, None])
def test_top_level_must_be_an_object(spec: ParamSpec, data: Any) -> None:
    with pytest.raises(PresetsError, match=r"top level must be an object"):
        parse_presets(data, spec)


def test_missing_file(tmp_path: Path, spec: ParamSpec) -> None:
    with pytest.raises(PresetsError, match=r"no such presets file"):
        load_presets(tmp_path / "nope.json", spec, engine="demo", action="run")


def test_invalid_json(tmp_path: Path, spec: ParamSpec) -> None:
    path = tmp_path / "presets_run.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(PresetsError, match=r"invalid JSON") as info:
        load_presets(path, spec, engine="demo", action="run")
    message = str(info.value)
    assert message.startswith(str(path) + " (engine 'demo', action 'run'): invalid JSON")
    assert message.count(str(path)) == 1                      # the path is named once


def test_an_unreadable_path_is_a_presets_error(tmp_path: Path, spec: ParamSpec) -> None:
    """A directory (PermissionError on Windows, IsADirectoryError elsewhere) and
    any other OSError come back as PresetsError with the scope prefix."""
    with pytest.raises(PresetsError, match=r"\(engine 'demo', action 'run'\): cannot read presets file"):
        load_presets(tmp_path, spec, engine="demo", action="run")


# --------------------------------------------------------------------------- #
# The manifest key
# --------------------------------------------------------------------------- #


def test_the_manifest_accepts_an_optional_presets_file(tmp_path: Path) -> None:
    text = GOOD_MANIFEST.replace(
        "    params: params_run.json\n", "    params: params_run.json\n    presets: presets_run.json\n"
    )
    engine = load_manifest(write_manifest(tmp_path / "engines" / "demo", text))
    assert engine.action("run").presets == "presets_run.json"
    assert engine.presets_path("run") == (tmp_path / "engines" / "demo" / "presets_run.json").resolve()
    assert engine.action("pick").presets is None            # untouched action
    assert engine.presets_path("pick") is None


def test_actions_without_presets_are_unchanged(tmp_path: Path) -> None:
    engine = load_manifest(write_manifest(tmp_path / "engines" / "demo", GOOD_MANIFEST))
    assert all(action.presets is None for action in engine.actions)
    assert Action(id="x", label="X").presets is None


def test_presets_need_a_params_file(tmp_path: Path) -> None:
    text = GOOD_MANIFEST.replace(
        "    interactive: true\n", "    interactive: true\n    presets: presets_pick.json\n"
    )
    with pytest.raises(ManifestError, match=r"action 'pick' declares presets but no params file"):
        load_manifest(write_manifest(tmp_path / "engines" / "demo", text))


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("    presets: 3\n", r"3 is not of type 'string'"),
        ('    presets: ""\n', r"'' (should be non-empty|is too short)"),
    ],
)
def test_presets_must_be_a_non_empty_string(tmp_path: Path, line: str, message: str) -> None:
    text = GOOD_MANIFEST.replace(
        "    params: params_run.json\n", "    params: params_run.json\n" + line
    )
    with pytest.raises(ManifestError, match=r"at actions/0/presets: " + message):
        load_manifest(write_manifest(tmp_path / "engines" / "demo", text))


def test_every_declared_presets_file_in_the_repo_loads_against_its_params() -> None:
    """Every presets file an engine in this repo declares validates against its
    params file (the _demo engine from A4 on; geohazard joins in G3). Engines
    without presets are not touched here - the untouched existing suites are
    the proof that they are unaffected."""
    engines, problems = discover_engines(REPO_ROOT, include_private=True)
    assert problems == []
    checked = []
    for engine in engines:
        for action in engine.actions:
            if action.presets is None:
                continue
            spec = load_params(engine.params_path(action))
            presets = load_presets(
                engine.presets_path(action), spec, engine=engine.id, action=action.id
            )
            assert presets.default in presets
            checked.append((engine.id, action.id))
    if not checked:
        pytest.skip("no engine in this checkout declares presets yet")
    assert ("demo", "run") in checked, checked             # the A4 demo presets were exercised


# --------------------------------------------------------------------------- #
# The virtual 'preset' field: a visible_when controller without a widget
# --------------------------------------------------------------------------- #

GATED: dict[str, Any] = {
    "version": 2,
    "fields": [
        {"key": "voxel", "label": "Voxel", "type": "float", "default": 0.05},
        {"key": "legacy_note", "label": "Legacy note", "type": "str", "default": "",
         "visible_when": {"field": "preset", "in": ["legacy_aug2026"]}},
    ],
}


def test_visible_when_may_name_the_virtual_preset_field() -> None:
    spec = ParamSpec.from_dict(GATED)
    assert VIRTUAL_FIELDS == ("preset",) and PRESET_FIELD_KEY == "preset"
    assert spec.uses_preset is True
    assert spec.is_virtual("preset") and not spec.is_virtual("voxel")
    assert spec.controllers() == ()                              # nothing to wire a signal to
    assert spec.is_visible("legacy_note", {"preset": "legacy_aug2026"}) is True
    assert spec.is_visible("legacy_note", {"preset": "audited"}) is False
    assert spec.is_visible("legacy_note", {"preset": None}) is False
    assert spec.is_visible("legacy_note", {}) is False           # an action without presets: hidden
    assert spec.is_visible("voxel", {}) is True
    assert spec.validate({"voxel": 0.1})["legacy_note"] == ""    # hidden or not, a real value
    with pytest.raises(ParamsError, match="unknown parameter"):
        spec.validate({"voxel": 0.1, "preset": "audited"})     # never a value of the form


@pytest.mark.parametrize("values", [[1], [""], ["ok", None], [True]])
def test_virtual_preset_values_must_be_names(values: list) -> None:
    data = json.loads(json.dumps(GATED))
    data["fields"][1]["visible_when"]["in"] = values
    with pytest.raises(ParamsError, match=r"visible_when lists .* which a preset name can never equal"):
        ParamSpec.from_dict(data)


def test_a_real_field_named_preset_still_controls_as_before() -> None:
    """A params file WITHOUT presets may declare 'preset' itself (unchanged
    behaviour); a presets file for such an action is then refused."""
    data = {
        "version": 2,
        "fields": [
            {"key": "preset", "label": "Preset", "type": "choice", "default": "a",
             "choices": ["a", "b"]},
            {"key": "x", "label": "X", "type": "int", "default": 1,
             "visible_when": {"field": "preset", "in": ["b"]}},
        ],
    }
    spec = ParamSpec.from_dict(data)
    assert spec.uses_preset is False
    assert spec.controllers() == ("preset",)                     # a real controller, with a widget
    assert spec.is_visible("x", {"preset": "b"}) and not spec.is_visible("x", {})
    with pytest.raises(PresetsError, match="reserved"):
        parse_presets({"schema": 1, "default": "p", "presets": {"p": {"label": "P", "values": {}}}}, spec)


def test_a_chain_through_the_virtual_controller_ends_cleanly() -> None:
    data = {
        "version": 2,
        "fields": [
            {"key": "flag", "label": "F", "type": "bool", "default": False,
             "visible_when": {"field": "preset", "in": ["x"]}},
            {"key": "n", "label": "N", "type": "int", "default": 1,
             "visible_when": {"field": "flag", "in": [True]}},
        ],
    }
    spec = ParamSpec.from_dict(data)                              # no cycle error, no KeyError
    assert spec.is_visible("n", {"preset": "x", "flag": True})
    assert not spec.is_visible("n", {"preset": "y", "flag": True})   # transitive: flag itself hidden
