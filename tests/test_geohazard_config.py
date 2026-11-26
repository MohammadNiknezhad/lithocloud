"""geohazard plug - adapter.build_config_overrides: what the form writes.

Nesting into the pipeline's sections, the write rules, the text syntaxes, the
tick lists, the gates, the slope-face control, the engine interface's own
examples as vectors, and the pipeline's strict loader.

Split out of tests/test_geohazard_adapter.py in session V1 (2026-11-22) and
rewritten against the table-driven adapter; the shared helpers live in
tests/geohazard_support.py. Expectations are read off the generated table
(adapter.TABLE) and, in the ``@sibling`` tests, off the engine interface (EI:
../geohazard-pipeline/docs/engine_interface.json) - not off retyped key lists.
The numbers of the slope-face control are the brief's own (item 4).
"""

from __future__ import annotations

import ast
import itertools
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

from geohazard_support import *  # noqa: F401,F403  (the shared names; see its __all__)
from geohazard_support import _pipeline_config_module, adapter

build = adapter.build_config_overrides

SPEC = spec_for("run")
DEFAULTS = SPEC.defaults()

#: the presets, the default one first
PRESETS = (adapter.DEFAULT_PRESET,) + tuple(
    name for name in adapter.PRESET_MODES if name != adapter.DEFAULT_PRESET)
DEFAULT_MODE_PRESETS = tuple(name for name in PRESETS if adapter.PRESET_MODES[name] == "default")
LEGACY_PRESETS = tuple(name for name in PRESETS if adapter.PRESET_MODES[name] == "legacy")


class _NotWritten:
    def __repr__(self) -> str:
        return "<not written>"


#: "the key is absent from the built config"
NOT_WRITTEN = _NotWritten()
#: "written - the value is checked elsewhere"
ANY = object()


def written(config: dict, path: str, default=NOT_WRITTEN):
    """What a built config holds at 'section.key' (a top-level key bare)."""
    section, _dot, key = path.rpartition(".")
    node = config.get(section, {}) if section else config
    return node.get(key, default)


def shipped(preset: str, **overrides) -> dict:
    """What the shell sends under *preset*, plus the reference point a
    default-mode preset needs (hidden, so unused, under a legacy one)."""
    return preset_params(preset, **{"reference_xyz": REFERENCE, **overrides})


def entry_fields(entry: dict) -> tuple:
    """Every form field of a table entry."""
    if entry["widget"] == "ticks":
        return tuple(field for field, _choice in entry["ticks"])
    if entry["widget"] == "reference":
        return tuple(entry["fields"].values())
    return (entry["field"],) + ((entry["ask"]["field"],) if "ask" in entry else ())


ENTRY_OF_FIELD = {field: entry for entry in adapter.ENTRIES for field in entry_fields(entry)}
CONTROL_OF_FIELD = {control["field"]: control for control in adapter.CONTROLS}
TICK_ENTRIES = tuple(entry for entry in adapter.ENTRIES if entry["widget"] == "ticks")
RECORD_ENTRIES = tuple(entry for entry in adapter.ENTRIES if entry["widget"] == "records")
SCALAR_ENTRIES = tuple(entry for entry in adapter.ENTRIES if entry["widget"] == "scalar")
#: text fields whose empty state means "key omitted" ('pair' = numbers with a count of 2)
OPTIONAL_WIDGETS = ("optional_number", "numbers", "json", "rotation_angle", "adopt")
OPTIONAL_ENTRIES = tuple(entry for entry in adapter.ENTRIES if entry["widget"] in OPTIONAL_WIDGETS)


def _open_gates(values: dict) -> dict:
    """*values* plus, for each field in it, every controller up its gate chain
    set to the first value that shows the field (unless *values* sets it).
    The preset is left to the caller."""
    opened = dict(values)
    for field in values:
        gate = adapter._GATES.get(field)
        while gate is not None and gate[0] != adapter.PRESET_KEY:
            controller, _default, live = gate
            opened.setdefault(controller, live[0])
            gate = adapter._GATES.get(controller)
    return opened


def shown(values: dict) -> "dict | None":
    """The params of the first preset (the default one first) under which the
    form shows every field of *values*, with those values typed and their
    controllers opened; None when no preset shows them together."""
    opened = _open_gates(values)
    for name in PRESETS:
        params = shipped(name, **opened)
        if all(adapter.is_live(field, params) for field in values):
            return params
    return None


def inside(bounds, integer: bool = False):
    """A number inside [lo, lo_closed, hi, hi_closed] (None = unbounded)."""
    low, _low_closed, high, _high_closed = bounds or (None, True, None, True)
    if low is not None and high is not None:
        value = (low + high) / 2
    elif low is not None:
        value = low + 1
    elif high is not None:
        value = high - 1
    else:
        value = 1
    return int(value) if integer else value


def sample_text(entry: dict):
    """A well-formed, non-empty value for a text, row or box field (never its
    default): a text, the rows of a record list, the numbers of a tuple
    (session V9: the record and point fields are record_list / number_tuple)."""
    widget = entry["widget"]
    if widget == "records":
        return [{"id": 1, "dip": 70.0, "dip_direction": 120.0, "tolerance_deg": 10.0}]
    if widget == "number_tuple":
        return [70.0, 135.0][:entry["count"]]
    if widget == "numbers":
        return "30, 35"
    if widget == "optional_number":
        return adapter.number_text(inside(entry.get("bounds"), entry.get("integer", False)))
    if widget == "json":
        return '["x"]'
    if widget == "rotation_angle":
        return "12.5"
    if widget == "adopt":
        return entry["tokens"][0]
    if widget == "int_or_choice":
        return entry["choices"][-1]
    if widget == "reference":
        return [1.0, 2.0, 3.0]
    raise AssertionError("no sample text for widget {0!r}".format(widget))


def another_value(field: str):
    """A valid value for *field* other than its default."""
    spec = SPEC.field(field)
    if spec.type == "bool":
        return not spec.default
    if spec.type == "choice":
        return next(choice for choice in spec.choices if choice != spec.default)
    if spec.type in ("int", "float"):
        step = 1 if spec.type == "int" else 0.5
        up = spec.default + step
        return up if spec.max is None or up <= spec.max else spec.default - step
    return sample_text(ENTRY_OF_FIELD[field])


def same_json(a, b) -> bool:
    """Equal as JSON values: 4 == 4.0 and a tuple == a list, but true is not 1."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(same_json(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same_json(a[key], b[key]) for key in a)
    return type(a) is type(b) and a == b


def _control_writes(params: dict) -> dict:
    """{path: value} the live controls write for these params."""
    out: dict = {}
    for control in adapter.CONTROLS:
        if adapter.is_live(control["field"], params):
            out.update(control["writes"].get(str(params.get(control["field"], control["default"])), {}))
    return out


def _forced(params: dict) -> dict:
    """What the chosen reference mode writes besides the reference itself."""
    entry = adapter._entry(adapter.P_REFERENCE)
    mode = entry["modes"].get(params.get(entry["fields"]["mode"]), {})
    return dict(mode.get("also_writes", {}))


def _legacy_holding_the_working_set(preset: str) -> dict:
    """The legacy *preset* as shipped, every field it hides by the preset gate
    still holding the Working set's value (the shell keeps hidden values, A2)."""
    legacy, working = shipped(preset), shipped("working_set")
    held = {field: working[field] for field, (controller, _default, live) in adapter._GATES.items()
            if controller == adapter.PRESET_KEY and preset not in live and field in working}
    return {**legacy, **held}


#: the waivers the default-mode form shows: every 'allow_*' tick box that is live there
WAIVER_FIELDS = tuple(
    entry["field"] for entry in adapter.ENTRIES
    if entry["widget"] == "scalar" and entry["path"].rpartition(".")[2].startswith("allow_")
    and adapter.is_live(entry["field"], DEFAULTS)
)

METHODS = adapter.tick_fields(adapter.P_METHODS)            # {tick box: method}, the pipeline's order


# --------------------------------------------------------------------------- #
# Nesting; nothing retired, nothing undeclared
# --------------------------------------------------------------------------- #


def test_config_overrides_nest_into_pipeline_sections() -> None:
    params = params_with_reference()
    config = build(params)

    assert config["random_seed"] == DEFAULTS["random_seed"]
    assert config["facets"]["normal_radius_mult"] == DEFAULTS["facets_normal_radius_mult"]
    assert config["facets"]["max_neighbors"] == "auto"
    assert config["joint_sets"]["methods"] == ["watson"]
    assert config["joint_sets"]["criteria"] == [
        "silhouette_axial", "elbow_kneedle", "calinski_harabasz_axial"]
    assert config["joint_sets"]["downstream_source"] == "watson"
    assert config["joint_sets"]["k_mode"] == "auto"
    assert "fixed_k" not in config["joint_sets"]                 # hidden under auto
    assert (config["joint_sets"]["k_min"], config["joint_sets"]["k_max"]) == (
        DEFAULTS["joint_sets_k_min"], DEFAULTS["joint_sets_k_max"])
    assert "stability_bootstraps" not in config["joint_sets"]    # hidden without the criterion
    assert "adopt" not in config["joint_sets"]
    assert config["edges"]["adjacency_tol_mult"] == DEFAULTS["edges_adjacency_tol_mult"]
    assert config["edges"]["min_chain_length_m"] == DEFAULTS["edges_min_chain_length_m"]
    assert config["sectors"]["mode"] == DEFAULTS["sectors_mode"]
    assert config["kinematics"]["friction_deg"] == DEFAULTS["kinematics_friction_deg"]
    assert config["kinematics"]["declared_joint_families"] == []
    assert config["kinematics"]["face_surface_families"] == []
    assert config["stereonet"]["exclude_sets"] == [-1]          # the constant: exclude nothing
    assert config["stereonet"]["wedge_edge_categories"] == list(
        adapter.tick_fields("stereonet.wedge_edge_categories").values())
    assert config["hazard"]["grid_modes"] == ["face", "plan"]
    assert config["orientation"]["reference"] == {"reference_point": [607760.0, 5047840.0, -10.0]}
    assert "rotation" not in config["orientation"]              # empty text = key omitted
    assert "multiscale_radii_mult" not in config["facets"]
    assert "face_override_dip_dipdir" not in config["stereonet"]
    assert "radius_m" not in config["point_density"]
    assert "input_normal_orientation" not in config["facets"]   # hidden without input normals
    assert "assume_yes" not in config
    assert all(config[s][f] is False for s, f in (
        ("ingest", "allow_prefix_matching"), ("orientation", "allow_unverified_outward"),
        ("convexity", "allow_unaudited_estimator")))

    # two levels, as the pipeline's config has them: section > key; a top-level key bare
    sections = {name: node for name, node in config.items() if name not in adapter.writable_config_keys()}
    assert sections and all(isinstance(node, dict) for node in sections.values())
    assert not any("." in key for node in sections.values() for key in node)
    assert set(config) - set(sections) <= {path for path in adapter.writable_config_keys() if "." not in path}
    # every one-field entry lands under its own section.key
    for entry in SCALAR_ENTRIES:
        if adapter.is_live(entry["field"], params):
            assert written(config, entry["path"]) == params[entry["field"]], entry["path"]


def _every_option(**extra) -> dict:
    return params_with_reference(
        joint_sets_method_spherical_kmeans=True, joint_sets_method_gmm=True,
        joint_sets_k_mode="fixed", joint_sets_fixed_k=4, joint_sets_crit_bootstrap=True,
        facets_use_input_normals=True, facets_input_normal_orientation="pipeline",
        facets_multiscale_radii_mult="3, 5, 8", facets_max_neighbors="64",
        orientation_rotation_angle_deg="12.5", stereonet_face_override_dip_dipdir=[70.0, 135.0],
        stereonet_exclude_sets=_EXCLUDED,
        kinematics_declared_joint_families=[{"id": 1, "dip": 45.0, "dip_direction": 90.0, "tolerance_deg": 10.0}],
        kinematics_face_surface_families=[{"id": 3, "dip": 70.0, "dip_direction": 200.0, "tolerance_deg": 15.0}],
        adopt='{"K": 4}', reference_mode="direction", reference_xyz=[0.3, -0.5, 0.8],
        batch_yes=True, point_density_radius_m="1.5", **{k: True for k in WAIVER_FIELDS}, **extra
    )


def _every_legacy_option() -> dict:
    """The Legacy preset with each of its own text fields filled and every
    Audited-only field holding the Working set's value (hidden: not written)."""
    preset = LEGACY_PRESETS[0]
    filled = {entry["field"]: sample_text(entry) for entry in OPTIONAL_ENTRIES
              if entry["path"] in adapter.LEGACY_ONLY_KEYS}
    return {**_legacy_holding_the_working_set(preset), **filled,
            "facets_use_input_normals": True, "batch_yes": True}


CODE_PATHS = {
    "defaults": params_with_reference,
    "every-option": _every_option,
    "slope-face-global": lambda: params_with_reference(slope_face="global"),
    "working-set": lambda: shipped("working_set"),
    "legacy": lambda: shipped(LEGACY_PRESETS[0]),
    "legacy-every-option": _every_legacy_option,
}


@pytest.mark.parametrize("case", sorted(CODE_PATHS))
def test_no_code_path_emits_a_retired_or_undeclared_key(case: str) -> None:
    params = CODE_PATHS[case]()
    keys = set(adapter.flat_config_keys(build(params)))
    assert not keys & set(adapter.RETIRED_CONFIG_KEYS), keys & set(adapter.RETIRED_CONFIG_KEYS)
    assert "assume_yes" not in keys                       # --yes stays a command-line flag
    assert keys <= set(adapter.writable_config_keys()), keys - set(adapter.writable_config_keys())
    if adapter.is_legacy(params):
        assert keys & set(adapter.LEGACY_ONLY_KEYS)       # the legacy block is written there ...
    else:
        assert not keys & set(adapter.LEGACY_ONLY_KEYS)   # ... and nowhere else
        # the canonical keys are there, not the retired aliases
        assert {"kinematics.friction_deg", "edges.min_chain_length_m", "joint_sets.methods",
                "joint_sets.criteria", "joint_sets.k_mode", "stereonet.exclude_sets",
                "stereonet.wedge_edge_categories", "orientation.reference"} <= keys


def test_the_writable_keys_are_sorted_path_strings_and_never_retired() -> None:
    writable = adapter.writable_config_keys()
    assert writable == tuple(sorted(set(writable))) and all(isinstance(path, str) for path in writable)
    assert not set(writable) & set(adapter.RETIRED_CONFIG_KEYS)
    assert set(adapter.LEGACY_ONLY_KEYS) <= set(writable)
    assert {entry["path"] for entry in adapter.ENTRIES} <= set(writable)
    assert WAIVER_FIELDS and all(DEFAULTS[field] is False for field in WAIVER_FIELDS)


# -- the adapter's source holds no second list of keys ------------------------- #


def _adapter_source() -> str:
    return (ENGINE_DIR / "adapter.py").read_text(encoding="utf-8")


def _adapter_code() -> str:
    """adapter.py without its comment lines and docstrings - the code paths."""
    body = re.sub(r'"""[\s\S]*?"""', '""', _adapter_source())        # drop every docstring
    return "\n".join(line for line in body.splitlines() if not line.lstrip().startswith("#"))


def _code_strings(tree: ast.AST) -> list:
    """Every string literal of the code, docstrings left out."""
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            first = node.body[0] if node.body else None
            if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                    and isinstance(first.value.value, str)):
                docstrings.add(id(first.value))
    return [node.value for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings]


def _string_pairs(tree: ast.AST):
    """Neighbouring string literals of every tuple / list literal: where a
    hand-written ("section", "key") pair would sit."""
    for node in ast.walk(tree):
        if isinstance(node, (ast.Tuple, ast.List)):
            words = [item.value for item in node.elts
                     if isinstance(item, ast.Constant) and isinstance(item.value, str)]
            for section, key in zip(words, words[1:]):
                yield node.lineno, "{0}.{1}".format(section, key)


def _names(path: str, text: str) -> bool:
    """Whether *text* names the config path as a whole token."""
    return re.search(r"(?<![\w.])" + re.escape(path) + r"(?![\w.])", text) is not None


def test_the_adapter_source_names_no_retired_key() -> None:
    """The blocklist is form_table.json's never_written, generated from EI's
    retired keys and the overlay: the code itself spells none of them, as a
    dotted literal or as a ("section", "key") pair."""
    assert adapter.RETIRED_CONFIG_KEYS == tuple(adapter.TABLE["never_written"]) != ()
    tree = ast.parse(_adapter_source())
    for text in _code_strings(tree):
        for path in adapter.RETIRED_CONFIG_KEYS:
            assert not _names(path, text), (path, text)
    for line, dotted in _string_pairs(tree):
        assert dotted not in adapter.RETIRED_CONFIG_KEYS, (line, dotted)
    code = _adapter_code()
    assert "sector_kinematics" not in code         # the v1 lookup is gone
    assert "in_file" not in code                   # A1: the cloud is an input slot


def test_the_adapter_source_holds_no_hand_written_path_table() -> None:
    """Which field writes which key comes from form_table.json. The code names
    only the paths of its own rules (NAMED_PATHS) and has no literal that maps
    field keys to config keys."""
    tree = ast.parse(_adapter_source())
    known = set(adapter.writable_config_keys()) | set(adapter.RETIRED_CONFIG_KEYS)
    strings = _code_strings(tree)
    assert {text for text in strings if text in known} == set(adapter.NAMED_PATHS)
    for text in strings:                                    # no path inside a longer literal
        assert text in known or not any(_names(path, text) for path in known), text
    for line, dotted in _string_pairs(tree):                # no ("section", "key") pair
        assert dotted not in known, (line, dotted)
    fields = set(ENTRY_OF_FIELD) | set(CONTROL_OF_FIELD)
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):                      # no {field key: ...} table
            keyed = [key.value for key in node.keys
                     if isinstance(key, ast.Constant) and isinstance(key.value, str) and key.value in fields]
            assert len(keyed) < 2, (node.lineno, keyed)
    # the hand lists of plug 1.3.2 stay gone
    for name in ("_CONFIG_MAP", "_LEGACY_CONFIG_MAP", "_BUILT_KEYS", "_CONFIG_PARSERS", "METHOD_FIELDS",
                 "CRITERION_FIELDS", "CATEGORY_FIELDS", "GRID_MODE_FIELDS", "AUDITED_ONLY",
                 "LEGACY_ALLOWED_KEYS"):
        assert not hasattr(adapter, name), name


# --------------------------------------------------------------------------- #
# The record rows (record_list since session V9: the shell sends a list of
# row objects; the adapter checks a hand-written one with the table's columns)
# --------------------------------------------------------------------------- #

COLUMNS = adapter._entry("kinematics.declared_joint_families")["columns"]


@pytest.mark.parametrize("rows", [
    [{"id": 0, "dip": 62.0, "dip_direction": 135.0, "tolerance_deg": 10.0},
     {"id": 2, "dip": 80.0, "dip_direction": 300.0, "tolerance_deg": 10.0}],
    [{"id": 0, "dip": 62, "dip_direction": 135, "tolerance_deg": 10},                  # whole numbers
     {"tolerance_deg": 10.0, "dip_direction": 300.0, "dip": 80.0, "id": 2}],            # another key order
], ids=["floats", "ints and order"])
def test_record_rows_become_config_entries(rows: list) -> None:
    """The loader's entries, keys in the columns' order, an int id and float
    angles - what the old text rows gave (session V9 item 1)."""
    out = adapter.check_rows(COLUMNS, rows, what="x")
    assert out == [
        {"id": 0, "dip": 62.0, "dip_direction": 135.0, "tolerance_deg": 10.0},
        {"id": 2, "dip": 80.0, "dip_direction": 300.0, "tolerance_deg": 10.0},
    ]
    assert [list(row) for row in out] == [["id", "dip", "dip_direction", "tolerance_deg"]] * 2
    assert [type(row["id"]) for row in out] == [int, int] and type(out[0]["dip"]) is float
    assert adapter.check_rows(COLUMNS, [], what="x") == []
    # the loader's boundary values pass: dip 0 and 90, dipdir 0, tolerance 90
    assert adapter.check_rows(COLUMNS, [{"id": 5, "dip": 0, "dip_direction": 0, "tolerance_deg": 90},
                                        {"id": 6, "dip": 90, "dip_direction": 359.9, "tolerance_deg": 0.5}],
                              what="x") == [
        {"id": 5, "dip": 0.0, "dip_direction": 0.0, "tolerance_deg": 90.0},
        {"id": 6, "dip": 90.0, "dip_direction": 359.9, "tolerance_deg": 0.5},
    ]


def _row(**changes) -> dict:
    return {**{"id": 0, "dip": 62.0, "dip_direction": 135.0, "tolerance_deg": 10.0}, **changes}


@pytest.mark.parametrize(("rows", "message"), [
    ("0 62 135 10", "expected a list of rows"),
    ([[0, 62, 135, 10]], "row 1 must be an object"),
    ([{"dip": 62.0, "dip_direction": 135.0, "tolerance_deg": 10.0}], "row 1, Set id: missing"),
    ([_row(extra=1)], "row 1 has unknown column"),
    ([_row(id=-1)], "row 1, Set id: -1 is below the minimum 0"),
    ([_row(id=1.5)], "row 1, Set id: expected a whole number"),
    ([_row(id="a")], "row 1, Set id: expected a whole number"),
    ([_row(dip=91)], r"row 1, Dip \(deg\): 91 is above the maximum 90"),
    ([_row(dip=-1)], r"row 1, Dip \(deg\): -1 is below the minimum 0"),
    ([_row(dip_direction=360)], r"Dip direction \(deg\): 360 is not below the maximum 360 \(exclusive\)"),
    ([_row(dip_direction=-5)], r"Dip direction \(deg\): -5 is below the minimum 0"),
    ([_row(tolerance_deg=0)], r"Tolerance \(deg\): 0 is not above the minimum 0 \(exclusive\)"),
    ([_row(tolerance_deg=91)], r"Tolerance \(deg\): 91 is above the maximum 90"),
    ([_row(dip_direction=float("nan"))], "expected a finite number"),
    ([_row(dip="x")], r"Dip \(deg\): expected a number"),
    ([_row(), _row(dip=95)], "row 2,"),
])
def test_record_bounds_are_the_loaders_own(rows, message: str) -> None:
    """The bounds come from the table's columns (form_overlay.json record_columns,
    the loader's; tests/test_geohazard_fields.py runs the loader on them)."""
    with pytest.raises(adapter.AdapterError, match="families: .*" + message):
        adapter.check_rows(COLUMNS, rows, what="families")


def test_exclude_sets_empty_minus_one_or_entries() -> None:
    assert build(params_with_reference())["stereonet"]["exclude_sets"] == [-1]
    assert build(params_with_reference(stereonet_ask_exclusion=True))["stereonet"]["exclude_sets"] == []
    # ask_exclusion is ignored in batch mode (an adapter rule since G3b; its form gate is the preset)
    assert build(params_with_reference(stereonet_ask_exclusion=True, batch_yes=True)
                 )["stereonet"]["exclude_sets"] == [-1]
    assert build(params_with_reference(stereonet_exclude_sets=_EXCLUDED,
                                       stereonet_ask_exclusion=True))["stereonet"]["exclude_sets"] == [
        {"id": 0, "dip": 62.0, "dip_direction": 135.0, "tolerance_deg": 10.0},
        {"id": 2, "dip": 80.0, "dip_direction": 300.0, "tolerance_deg": 10.0},
    ]
    with pytest.raises(adapter.AdapterError, match="stereonet_exclude_sets: row 1, Dip direction"):
        build(params_with_reference(stereonet_exclude_sets=[{"id": 0, "dip": 62.0, "tolerance_deg": 10.0}]))


def test_the_empty_and_ask_values_of_exclude_sets_come_from_the_table() -> None:
    entry = adapter._entry("stereonet.exclude_sets")
    assert build(params_with_reference())["stereonet"]["exclude_sets"] == entry["empty"]
    asked = params_with_reference(**{entry["ask"]["field"]: True})
    assert build(asked)["stereonet"]["exclude_sets"] == entry["ask"]["writes"]
    for preset in LEGACY_PRESETS:               # hidden there: the recorded 'exclude nothing'
        config = build(shipped(preset, **{entry["field"]: _EXCLUDED[:1], entry["ask"]["field"]: True}))
        assert config["stereonet"]["exclude_sets"] == entry["empty"]


def _axial_id(entry: dict) -> bool:
    """Whether a row may leave out its set id (an axial target): the table's id column is optional."""
    return any(column["key"] == "id" and column.get("optional") for column in entry["columns"])


def test_an_exclude_sets_row_without_an_id_is_an_axial_target() -> None:
    """A row with no set id gives an entry without id (EI's valid example
    [{dip, dip_direction, tolerance_deg}] of stereonet.exclude_sets)."""
    assert _axial_id(adapter._entry("stereonet.exclude_sets")) is True
    axial = {"dip": 75.0, "dip_direction": 120.0, "tolerance_deg": 10.0}
    assert build(params_with_reference(stereonet_exclude_sets=[axial])
                 )["stereonet"]["exclude_sets"] == [axial]
    assert build(params_with_reference(stereonet_exclude_sets=[_EXCLUDED[1], {"dip": 75, "dip_direction": 120,
                                                                             "tolerance_deg": 10}])
                 )["stereonet"]["exclude_sets"] == [_EXCLUDED[1], axial]
    # an axial row has the same bounds
    with pytest.raises(adapter.AdapterError, match=r"Dip \(deg\): 95.0 is above the maximum 90"):
        build(params_with_reference(stereonet_exclude_sets=[{**axial, "dip": 95.0}]))


@pytest.mark.parametrize("entry", [e for e in RECORD_ENTRIES if not _axial_id(e)], ids=lambda e: e["path"])
def test_a_family_list_refuses_a_row_without_an_id(entry: dict) -> None:
    with pytest.raises(adapter.AdapterError, match=entry["field"] + ": row 1, Set id: missing - every row needs it"):
        build(shown({entry["field"]: [{"dip": 75.0, "dip_direction": 120.0, "tolerance_deg": 10.0}]}))


def test_the_family_lists_use_the_same_check() -> None:
    config = build(params_with_reference(
        kinematics_declared_joint_families=[{"id": 1, "dip": 45, "dip_direction": 90, "tolerance_deg": 10}],
        kinematics_face_surface_families=[]))
    assert config["kinematics"]["declared_joint_families"] == [
        {"id": 1, "dip": 45.0, "dip_direction": 90.0, "tolerance_deg": 10.0}]
    assert config["kinematics"]["face_surface_families"] == []
    with pytest.raises(adapter.AdapterError, match="kinematics_face_surface_families: row 1, Tolerance"):
        build(params_with_reference(kinematics_face_surface_families=[
            {"id": 3, "dip": 70.0, "dip_direction": 200.0}]))


# --------------------------------------------------------------------------- #
# Tick lists: methods / criteria / categories / grid modes
# --------------------------------------------------------------------------- #


def test_methods_criteria_categories_follow_the_pipelines_order() -> None:
    config = build(params_with_reference(
        joint_sets_method_watson=False, joint_sets_method_gmm=True,
        joint_sets_method_spherical_kmeans=True, joint_sets_downstream_source="gmm",
        joint_sets_crit_silhouette=False, joint_sets_crit_bootstrap=True,
        stereonet_cat_jj=False, stereonet_cat_uu=False, hazard_grid_mode_face=False))
    assert config["joint_sets"]["methods"] == ["spherical_kmeans", "gmm"]
    assert config["joint_sets"]["criteria"] == ["elbow_kneedle", "calinski_harabasz_axial",
                                                "bootstrap_stability"]
    assert config["stereonet"]["wedge_edge_categories"] == [
        "joint-face", "face-face", "joint-unresolved", "face-unresolved"]
    assert config["hazard"]["grid_modes"] == ["plan"]
    assert (config["joint_sets"]["stability_bootstraps"], config["joint_sets"]["bootstrap_restarts"]) == (
        DEFAULTS["joint_sets_stability_bootstraps"], DEFAULTS["joint_sets_bootstrap_restarts"])


def _subsets(entry: dict):
    """Non-empty selections of a tick list: all of them for a short list, each
    single box and each all-but-one for a long one."""
    fields = [field for field, _choice in entry["ticks"]]
    if len(fields) <= 4:
        sizes = range(1, len(fields) + 1)
        return [combo for size in sizes for combo in itertools.combinations(fields, size)]
    return [(field,) for field in fields] + [tuple(f for f in fields if f != field) for field in fields]


@pytest.mark.parametrize("entry", TICK_ENTRIES, ids=lambda e: e["path"])
def test_a_tick_list_is_written_in_the_tables_order(entry: dict) -> None:
    """Whatever is ticked, the list holds the ticked names in the order of the
    table's tick boxes (= the pipeline's own order; a sibling test compares)."""
    for ticked in _subsets(entry):
        params = params_with_reference(**{field: field in ticked for field, _choice in entry["ticks"]})
        assert written(build(params), entry["path"]) == [
            choice for field, choice in entry["ticks"] if field in ticked], ticked


@pytest.mark.parametrize("entry", TICK_ENTRIES, ids=lambda e: e["path"])
def test_none_ticked_is_an_early_error(entry: dict) -> None:
    nothing = {field: False for field, _choice in entry["ticks"]}
    with pytest.raises(adapter.AdapterError, match=re.escape(entry["path"]) + ": tick at least one"):
        build(params_with_reference(**nothing))


# --------------------------------------------------------------------------- #
# The downstream source (G3c, B2)
# --------------------------------------------------------------------------- #

METHOD_KEYS = tuple(METHODS)                    # the watson, spherical_kmeans, gmm tick boxes
TICK_COMBOS = [combo for size in (1, 2, 3) for combo in itertools.combinations(METHOD_KEYS, size)]


def test_downstream_source_must_be_a_ticked_method() -> None:
    config = build(params_with_reference(joint_sets_downstream_source="gmm", joint_sets_method_gmm=True))
    assert config["joint_sets"]["downstream_source"] == "gmm"     # explicit and ticked: passed on


@pytest.mark.parametrize("combo", TICK_COMBOS, ids=lambda c: "+".join(METHODS[k] for k in c))
def test_auto_is_the_first_ticked_method_in_the_pipelines_order(combo: tuple) -> None:
    ticks = {key: key in combo for key in METHOD_KEYS}
    params = params_with_reference(joint_sets_downstream_source=adapter.DOWNSTREAM_AUTO, **ticks)
    expected = METHODS[combo[0]]                         # combinations keep the pipeline order
    assert adapter.resolve_downstream_source(params) == (expected, True)
    config = build(params)
    assert config["joint_sets"]["downstream_source"] == expected
    assert config["joint_sets"]["methods"] == [METHODS[k] for k in combo]
    assert adapter.DOWNSTREAM_AUTO not in json.dumps(config["joint_sets"]["downstream_source"])


@pytest.mark.parametrize("method", tuple(METHODS.values()))
def test_an_explicit_unticked_source_names_the_fix(method: str) -> None:
    ticks = {key: METHODS[key] != method for key in METHOD_KEYS}
    params = params_with_reference(joint_sets_downstream_source=method, **ticks)
    message = ("Downstream source is '{0}' (Advanced) but {0} is not ticked. Tick it, or set "
               "Downstream source to Auto.".format(method))
    with pytest.raises(adapter.AdapterError) as info:
        build(params)
    assert str(info.value) == message


def test_main_logs_an_auto_resolution_and_only_then(tmp_path: Path, monkeypatch, capsys) -> None:
    pin_interface(monkeypatch, tmp_path)
    monkeypatch.setattr(adapter, "run_engine", lambda command, merge_output=False: (1, [], False))
    monkeypatch.setattr(adapter, "pipeline_version",
                        lambda: {"engine": "geohazard", "pipeline_commit": "x", "dirty": False})
    for source, expected in (("auto", "downstream source: watson (auto: first ticked method)"),
                             ("watson", None)):
        run_dir = tmp_path / source
        run_dir.mkdir()
        params_file = run_dir / "params.json"
        params_file.write_text(json.dumps(params_with_reference(joint_sets_downstream_source=source)),
                               encoding="utf-8")
        adapter.main(["run", "--params", str(params_file), "--out", str(run_dir), "--cloud=" + CLOUD])
        lines = capsys.readouterr().out.splitlines()
        logged = [line for line in lines if line.startswith("downstream source:")]
        assert logged == ([expected] if expected else []), lines


# -- the early batch check (G3c, B3) ----------------------------------------- #

KMEANS_ONLY = {"joint_sets_method_watson": False, "joint_sets_method_spherical_kmeans": True}


@pytest.mark.parametrize("params", [
    dict(batch_yes=True, **KMEANS_ONLY),                                        # auto -> K-means
    dict(batch_yes=True, joint_sets_method_spherical_kmeans=True,
         joint_sets_downstream_source="spherical_kmeans"),                       # explicit K-means
], ids=["auto-kmeans", "explicit-kmeans"])
def test_batch_kmeans_without_adopt_is_refused_before_launch(params: dict) -> None:
    with pytest.raises(adapter.AdapterError) as info:
        build(params_with_reference(**params))
    assert str(info.value) == adapter.BATCH_KMEANS_MESSAGE == (
        "Running unattended (--yes) with spherical K-means as the downstream source needs 'adopt' "
        "(e.g. {\"method\": \"spherical_kmeans\", \"K\": 4}); otherwise the run would stop "
        "after stage 03.")


@pytest.mark.parametrize("params", [
    dict(batch_yes=False, **KMEANS_ONLY),                                       # interactive: the review decides
    dict(batch_yes=True, adopt='{"method": "spherical_kmeans", "K": 4}', **KMEANS_ONLY),
    dict(batch_yes=True, joint_sets_k_mode="fixed", joint_sets_fixed_k=4, **KMEANS_ONLY),
    dict(batch_yes=True),                                                       # watson: the pipeline decides
    dict(batch_yes=True, joint_sets_method_watson=False, joint_sets_method_gmm=True),       # gmm
    dict(batch_yes=True, joint_sets_method_spherical_kmeans=True),              # K-means ticked, watson first
    dict(batch_yes=True, to_stage="02_orientation", **KMEANS_ONLY),             # 03 never runs
], ids=["interactive", "adopt-given", "fixed-k", "watson", "gmm", "kmeans-not-source", "stops-before-03"])
def test_the_batch_check_fires_only_in_its_case(params: dict) -> None:
    config = build(params_with_reference(**params))
    assert config["joint_sets"]["downstream_source"] in METHODS.values()


@pytest.mark.parametrize(("redo", "refused"), [
    ("01_ingest", True), ("03_facets", True), ("04_edges", False), ("06_hazard", False)])
def test_a_batch_redo_is_checked_only_when_it_reruns_stage_03(redo: str, refused: bool) -> None:
    params = params_with_reference("redo_stage", redo=redo, batch_yes=True, **KMEANS_ONLY)
    if refused:
        with pytest.raises(adapter.AdapterError, match=r"Running unattended \(--yes\) with spherical K-means"):
            build(params)
    else:
        assert build(params)["joint_sets"]["downstream_source"] == "spherical_kmeans"


# --------------------------------------------------------------------------- #
# Write rule: a hidden field is never written (gated on its controller, never
# on emptiness)
# --------------------------------------------------------------------------- #


def test_fixed_k_is_written_only_under_k_mode_fixed() -> None:
    hidden = build(params_with_reference(joint_sets_k_mode="auto", joint_sets_fixed_k=4))["joint_sets"]
    assert "fixed_k" not in hidden and hidden["k_mode"] == "auto"
    assert (hidden["k_min"], hidden["k_max"]) == (DEFAULTS["joint_sets_k_min"], DEFAULTS["joint_sets_k_max"])

    fixed = build(params_with_reference(joint_sets_k_mode="fixed", joint_sets_fixed_k=4))["joint_sets"]
    assert (fixed["fixed_k"], fixed["k_mode"]) == (4, "fixed")
    assert "k_min" not in fixed and "k_max" not in fixed       # hidden under fixed

    missing = params_with_reference(joint_sets_k_mode="fixed")
    del missing["joint_sets_fixed_k"]
    with pytest.raises(adapter.AdapterError, match="needs a whole number >= 1"):
        build(missing)


@pytest.mark.parametrize(("overrides", "message"), [
    ({"joint_sets_k_mode": "fixed", "joint_sets_fixed_k": ""}, "needs a whole number >= 1"),
    ({"joint_sets_k_mode": "fixed", "joint_sets_fixed_k": 0}, ">= 1"),
    ({"joint_sets_k_mode": "fixed", "joint_sets_fixed_k": "four"}, "whole number"),
    ({"joint_sets_k_mode": "legacy"}, "joint_sets_k_mode"),
], ids=["empty", "zero", "not-a-number", "unknown-k-mode"])
def test_a_bad_fixed_k_or_k_mode_is_an_early_error(overrides: dict, message: str) -> None:
    """Kept from plug 1.3.2 (its _parse_fixed_k; brief item 6: 'keep
    everything else as it is'): refused before launch with exit 2, not left to
    the pipeline's loader after launch."""
    with pytest.raises(adapter.AdapterError, match=message):
        build(params_with_reference(**overrides))


def test_fixed_k_is_written_as_a_whole_number() -> None:
    """Kept from plug 1.3.2 (_parse_fixed_k): '3' and 3.0 are written as the
    whole number 3; a null Fixed K under K mode 'fixed' is refused like a
    missing one; so are a fraction and a tick-box value."""
    for typed in ("3", 3.0, 3):
        config = build(params_with_reference(joint_sets_k_mode="fixed", joint_sets_fixed_k=typed))
        assert type(config["joint_sets"]["fixed_k"]) is int and config["joint_sets"]["fixed_k"] == 3, typed
    for typed, message in ((None, "needs a whole number >= 1"), (3.5, "whole number"), (True, "whole number")):
        with pytest.raises(adapter.AdapterError, match=message):
            build(params_with_reference(joint_sets_k_mode="fixed", joint_sets_fixed_k=typed))


def test_the_friction_is_checked_against_its_interface_range() -> None:
    """The other nullable key shown as a number: a number inside its interface
    range is written as typed; the open bound itself is refused before launch."""
    entry = adapter._entry("kinematics.friction_deg")
    assert entry["nullable_number"] and not entry["integer"]
    high = entry["bounds"][2]
    assert written(build(params_with_reference(kinematics_friction_deg=34.0)), "kinematics.friction_deg") == 34.0
    with pytest.raises(adapter.AdapterError, match="must be <"):
        build(params_with_reference(kinematics_friction_deg=high))
    # a whole number beyond any float, NaN, infinity: an early error, never an
    # OverflowError (main() turns only an AdapterError into exit 2 + adapter_error.txt)
    for bad in (10 ** 400, float("nan"), float("inf")):
        with pytest.raises(adapter.AdapterError, match="not a finite number"):
            build(params_with_reference(kinematics_friction_deg=bad))


def test_each_friction_of_the_sweep_is_checked_against_the_interface_range() -> None:
    """hazard.friction_sweep_deg (Legacy only): the interface range applies to
    each element (open 0..90). An element outside it is refused before launch
    (exit 2), not by the loader after launch."""
    entry = adapter._entry("hazard.friction_sweep_deg")
    assert entry["element_bounds"] == [0, False, 90, False]
    legacy = adapter.PRESET_MODES and next(name for name, mode in adapter.PRESET_MODES.items() if mode == "legacy")
    field = entry["field"]
    assert written(build(shipped(legacy, **{field: "25, 30"})), "hazard.friction_sweep_deg") == [25.0, 30.0]
    for text in ("25, 95", "0, 30", "30, 90"):
        with pytest.raises(adapter.AdapterError, match=field):
            build(shipped(legacy, **{field: text}))


def test_bootstrap_and_input_normal_keys_follow_their_controllers() -> None:
    off = build(params_with_reference(joint_sets_stability_bootstraps=50))
    assert "stability_bootstraps" not in off["joint_sets"]
    assert "bootstrap_restarts" not in off["joint_sets"]
    on = build(params_with_reference(joint_sets_crit_bootstrap=True, joint_sets_stability_bootstraps=50))
    assert on["joint_sets"]["stability_bootstraps"] == 50
    assert "bootstrap_stability" in on["joint_sets"]["criteria"]

    off = build(params_with_reference(facets_input_normal_orientation="pipeline"))
    assert "input_normal_orientation" not in off["facets"]
    assert "invalid_input_normal_policy" not in off["facets"]
    on = build(params_with_reference(facets_use_input_normals=True,
                                     facets_input_normal_orientation="pipeline"))
    assert on["facets"]["use_input_normals"] is True
    assert on["facets"]["input_normal_orientation"] == "pipeline"
    assert on["facets"]["invalid_input_normal_policy"] == DEFAULTS["facets_invalid_input_normal_policy"]


def test_every_gate_names_fields_of_the_table() -> None:
    known = set(ENTRY_OF_FIELD) | set(CONTROL_OF_FIELD)
    for field, (controller, _default, live) in adapter._GATES.items():
        assert field in known, field
        assert controller == adapter.PRESET_KEY or controller in known, (field, controller)
        assert live, field
        if controller == adapter.PRESET_KEY:
            assert set(live) <= set(PRESETS), (field, live)


def _hidden_state(field: str) -> dict:
    """Buildable params in which the form hides *field*: its controller holds a
    value outside the gate (for a preset gate: another preset). A state in
    which the controller itself is shown comes first."""
    controller, _default, live = adapter._GATES[field]
    if controller == adapter.PRESET_KEY:
        states = [shipped(name) for name in PRESETS if name not in live]
    else:
        spec = SPEC.field(controller)
        values = (True, False) if spec.type == "bool" else spec.choices
        states = [shipped(name, **{controller: value})
                  for name in PRESETS for value in values if value not in live]
        states.sort(key=lambda params: not adapter.is_live(controller, params))
    for params in states:
        try:
            build(params)
        except adapter.AdapterError:
            continue                    # e.g. 'legacy_up' outside the Legacy preset
        return params
    raise AssertionError("no buildable state hides {0}".format(field))


@pytest.mark.parametrize("field", sorted(adapter._GATES))
def test_a_hidden_field_is_never_written(field: str) -> None:
    """Every gated field: while its controller hides it, a non-default value
    it still holds (the shell keeps it, A2) changes nothing in the built
    config, and its own key is absent unless a control writes that key."""
    params = _hidden_state(field)
    assert not adapter.is_live(field, params)
    value = another_value(field)
    assert value != params[field]
    base = build(params)
    assert build({**params, field: value}) == base

    entry = ENTRY_OF_FIELD.get(field)
    if entry is not None and entry_fields(entry) == (field,):
        assert written(base, entry["path"]) == _control_writes(params).get(entry["path"], NOT_WRITTEN)
    if field in CONTROL_OF_FIELD:
        for choice in CONTROL_OF_FIELD[field]["writes"].values():
            for path in choice:
                assert written(base, path) is NOT_WRITTEN, path


# --------------------------------------------------------------------------- #
# Write rules: an empty optional text field omits its key; the family lists
# write []; two keys are always written; every other live field is written
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("entry", OPTIONAL_ENTRIES, ids=lambda e: e["path"])
def test_an_empty_optional_text_field_omits_its_key(entry: dict) -> None:
    """Optional numbers, number lists, the two-number 'pair' fields, JSON text,
    the rotation angle and adopt: empty (or blank) = the key is not written;
    filled = written."""
    field = entry["field"]
    assert SPEC.field(field).type == "str"
    for empty in ("", "   "):
        params = shown({field: empty})
        assert params is not None, field
        assert written(build(params), entry["path"]) is NOT_WRITTEN, repr(empty)
    filled = build(shown({field: sample_text(entry)}))
    assert written(filled, entry["path"]) is not NOT_WRITTEN


TUPLE_ENTRIES = tuple(entry for entry in adapter.ENTRIES if entry["widget"] == "number_tuple")


@pytest.mark.parametrize("entry", TUPLE_ENTRIES, ids=lambda e: e["path"])
def test_an_empty_number_tuple_omits_its_key(entry: dict) -> None:
    """The global face override (session V9): its boxes all empty (null, or a
    list of empty boxes) = the key is not written; filled = the floats."""
    field = entry["field"]
    assert SPEC.field(field).type == "number_tuple" and entry["blank"] is None
    for empty in (None, [None] * entry["count"]):
        assert written(build(shown({field: empty})), entry["path"]) is NOT_WRITTEN, repr(empty)
    assert written(build(shown({field: [70, 135.5][:entry["count"]]})), entry["path"]) == [70.0, 135.5][
        :entry["count"]]


@pytest.mark.parametrize(("value", "message"), [
    ([70.0], "expected 2 numbers or null"),
    ([70.0, 135.0, 2.0], "expected 2 numbers or null"),
    ("70, 135", "expected 2 numbers or null"),
    ([70.0, None], "fill all 2 boxes or none - box 2 is empty"),
    (["70", 135.0], "box 1: expected a number"),
    ([70.0, float("inf")], "box 2: expected a finite number"),
])
def test_a_bad_number_tuple_is_an_early_error(value, message: str) -> None:
    with pytest.raises(adapter.AdapterError, match="stereonet_face_override_dip_dipdir: " + message):
        build(params_with_reference(stereonet_face_override_dip_dipdir=value))


def test_the_optional_text_fields_include_the_pair_fields() -> None:
    pairs = [entry for entry in OPTIONAL_ENTRIES if entry.get("count") == 2]
    assert pairs and all(entry["widget"] == "numbers" for entry in pairs)
    for entry in pairs:
        assert written(build(shown({entry["field"]: ""})), entry["path"]) is NOT_WRITTEN
        assert written(build(shown({entry["field"]: "30, 35"})), entry["path"]) == [30.0, 35.0]
    assert {entry["widget"] for entry in OPTIONAL_ENTRIES} == set(OPTIONAL_WIDGETS)


@pytest.mark.parametrize("entry", RECORD_ENTRIES, ids=lambda e: e["path"])
def test_an_empty_record_list_writes_its_empty_value(entry: dict) -> None:
    """The record lists are never omitted while shown: the two family lists
    write [], the exclusions the table's 'empty' ([-1], exclude nothing)."""
    config = build(shown({entry["field"]: []}))
    assert written(config, entry["path"]) == entry.get("empty", [])


def test_the_two_family_lists_write_an_empty_list() -> None:
    families = [entry for entry in RECORD_ENTRIES if "empty" not in entry]
    assert [entry["path"] for entry in families] == [
        "kinematics.declared_joint_families", "kinematics.face_surface_families"]
    for preset in DEFAULT_MODE_PRESETS:
        params = shipped(preset, **{entry["field"]: [] for entry in families})
        config = build(params)
        for entry in families:
            expected = [] if adapter.is_live(entry["field"], params) else NOT_WRITTEN
            assert written(config, entry["path"]) == expected, (preset, entry["path"])
    config = build(params_with_reference())
    assert all(written(config, entry["path"]) == [] for entry in families)


@pytest.mark.parametrize("preset", PRESETS)
@pytest.mark.parametrize("path", [adapter.P_USE_INPUT_NORMALS, "facets.flip_normals"])
@pytest.mark.parametrize("ticked", [False, True], ids=["unticked", "ticked"])
def test_use_input_normals_and_flip_normals_are_always_written(preset: str, path: str, ticked: bool) -> None:
    """Under all three presets, ticked or not: the engine's Enter at the two
    stage-03 questions takes the value only when the key is given (brief item
    3; this replaces G3b's 'under Legacy only when ticked')."""
    config = build(shipped(preset, **{field_of(path): ticked}))
    assert written(config, path) is ticked


def _expected_keys(params: dict) -> dict:
    """{path: value | ANY} a built config must hold - and nothing else - by
    the write rules, read off the table: a live scalar its value; an optional
    text only when filled; a tick list its ticked names; a record list always
    while shown (and its 'empty' when hidden with if_hidden 'empty')."""
    expected: dict = {}
    mode = adapter.PRESET_MODES.get(adapter.preset_of(params), "default")
    for entry in adapter.ENTRIES:
        path, widget = entry["path"], entry["widget"]
        if entry.get("written_under", mode) != mode:
            continue                                # V2 item 0a: Min K under the Legacy preset
        first = entry_fields(entry)[0]
        live = adapter.is_live(first, params)
        if widget == "scalar":
            if live:
                expected[path] = params[first]
        elif widget in OPTIONAL_WIDGETS:
            if live and str(params[first]).strip():
                expected[path] = ANY
        elif widget == "number_tuple":
            if live and not adapter.tuple_empty(params[first]):
                expected[path] = ANY
        elif widget == "ticks":
            if live:
                expected[path] = [choice for field, choice in entry["ticks"] if params[field] is True]
        elif widget == "records":
            if live:
                expected[path] = ANY
            elif entry.get("if_hidden") == "empty":
                expected[path] = list(entry["empty"])
        elif widget == "reference":
            expected[path] = ANY
        elif live:                                  # auto_choice, int_or_choice
            expected[path] = ANY
    expected.update(_forced(params))
    expected.update(_control_writes(params))
    return expected


@pytest.mark.parametrize("preset", PRESETS)
def test_every_live_field_is_written_defaults_included_and_nothing_else(preset: str) -> None:
    params = shipped(preset)
    config = build(params)
    expected = _expected_keys(params)
    assert set(adapter.flat_config_keys(config)) == set(expected)
    for path, value in expected.items():
        if value is not ANY:
            assert written(config, path) == value, path


@pytest.mark.parametrize("entry", SCALAR_ENTRIES, ids=lambda e: e["path"])
def test_a_live_scalar_field_is_written_with_its_value(entry: dict) -> None:
    """Shown, a field writes what it holds - its default and any other value."""
    field = entry["field"]
    for value in (DEFAULTS[field], another_value(field)):
        params = shown({field: value})
        assert params is not None, (field, value)
        expected = _forced(params).get(entry["path"], value)
        assert written(build(params), entry["path"]) == expected, value


# --------------------------------------------------------------------------- #
# Presence-sensitive keys (the table's list; a sibling test compares it with EI)
# --------------------------------------------------------------------------- #

PRESENCE = adapter.TABLE["presence_sensitive"]
ALWAYS = tuple(path for path, how in PRESENCE.items() if how == "always")
WHEN_SHOWN = tuple(path for path, how in PRESENCE.items() if how == "when_shown")


@pytest.mark.parametrize("preset", PRESETS)
def test_an_always_key_is_in_every_built_config(preset: str) -> None:
    assert ALWAYS and set(PRESENCE.values()) == {"always", "when_shown"}
    for params in (shipped(preset), shipped(preset, **{field_of(path): another_value(field_of(path))
                                                       for path in ALWAYS})):
        config = build(params)
        for path in ALWAYS:
            assert written(config, path) == params[field_of(path)], path


def _typed_everywhere() -> dict:
    """A value in the field of every when_shown key."""
    return {field_of(path): another_value(field_of(path)) for path in WHEN_SHOWN}


@pytest.mark.parametrize("preset", DEFAULT_MODE_PRESETS)
def test_a_when_shown_key_is_absent_under_a_default_mode_preset(preset: str) -> None:
    """Given at all, such a key stops a default stage 06 (its EI
    presence_sensitive text): it is never written there, whatever its hidden
    field holds."""
    assert WHEN_SHOWN
    for params in (shipped(preset), shipped(preset, **_typed_everywhere())):
        keys = set(adapter.flat_config_keys(build(params)))
        assert not keys & set(WHEN_SHOWN), keys & set(WHEN_SHOWN)


@pytest.mark.parametrize("preset", LEGACY_PRESETS)
def test_a_when_shown_key_follows_its_legacy_switch(preset: str) -> None:
    """Absent with the switch unticked; present under the preset as shipped -
    except an optional number left empty, whose key stays unsaid (a sibling
    test shows EI counts its null default as absent)."""
    for path in WHEN_SHOWN:
        field = field_of(path)
        controller, _default, live = adapter._GATES[field]
        hidden_value = next(value for value in (True, False) if value not in live)

        off = shipped(preset, **{controller: hidden_value}, **_typed_everywhere())
        assert not adapter.is_live(field, off)
        assert written(build(off), path) is NOT_WRITTEN, path      # the switch unticked

        on = shipped(preset)                                        # the preset as shipped
        assert on[controller] in live and adapter.is_live(field, on), path
        if str(on[field]).strip() == "":
            assert ENTRY_OF_FIELD[field]["widget"] == "optional_number", path
            assert written(build(on), path) is NOT_WRITTEN, path
            typed = build({**on, field: sample_text(ENTRY_OF_FIELD[field])})
            assert written(typed, path) is not NOT_WRITTEN, path
        else:
            assert written(build(on), path) is not NOT_WRITTEN, path


# --------------------------------------------------------------------------- #
# The slope-face control (spec 1.3, brief item 4)
# --------------------------------------------------------------------------- #

SLOPE_FACE = CONTROL_OF_FIELD["slope_face"]
GLOBAL_WRITES = SLOPE_FACE["writes"]["global"]
OWNED_PATHS = tuple(SLOPE_FACE["hides"]["global"])
#: what an operator might hold in the three fields the control owns
OPERATOR_VALUES = {"sectors.local_face_radius_m": 7.5, "sectors.min_local_face_points": 50,
                   "kinematics.local_face_fallback": "global"}


def _held(values: dict) -> dict:
    return {field_of(path): value for path, value in values.items()}


def test_the_slope_face_numbers_come_from_the_one_overlay_entry() -> None:
    overlay = json.loads((ENGINE_DIR / "form_overlay.json").read_text(encoding="utf-8"))
    entry = overlay["controls"]["slope_face"]
    assert [control["field"] for control in adapter.CONTROLS] == list(overlay["controls"])
    assert SLOPE_FACE["writes"] == entry["writes"] and SLOPE_FACE["hides"] == entry["hides"]
    assert SLOPE_FACE["default"] == entry["default"] == DEFAULTS["slope_face"] == "local"
    assert SPEC.field("slope_face").choices == tuple(entry["choices"]) == ("local", "global")
    # brief item 4: Global writes exactly these two values and hides these three fields
    assert entry["writes"] == {"global": {"sectors.min_local_face_points": 1000000000,
                                          "kinematics.local_face_fallback": "global"}}
    assert entry["hides"] == {"global": ["sectors.local_face_radius_m", "sectors.min_local_face_points",
                                         "kinematics.local_face_fallback"]}
    assert set(OPERATOR_VALUES) == set(OWNED_PATHS)
    # no second copy of the number: neither the adapter nor the generator spells it
    for source in (ENGINE_DIR / "adapter.py", ENGINE_DIR / "tools" / "gen_params.py"):
        text = source.read_text(encoding="utf-8")
        assert "1000000000" not in text and "1_000_000_000" not in text and "1e9" not in text, source.name
    # the three owned fields are gated on the control, as the form hides them
    for path in OWNED_PATHS:
        assert adapter._GATES[field_of(path)] == ("slope_face", "local", ("local",)), path


@pytest.mark.parametrize("preset", DEFAULT_MODE_PRESETS)
@pytest.mark.parametrize("held", [{}, OPERATOR_VALUES,
                                  {"sectors.local_face_radius_m": 0.5, "sectors.min_local_face_points": 1,
                                   "kinematics.local_face_fallback": "none"}],
                         ids=["untouched", "operator-values", "other-values"])
def test_slope_face_global_builds_exactly_the_two_values(preset: str, held: dict) -> None:
    """Whatever the three hidden fields hold."""
    config = build(shipped(preset, slope_face="global", **_held(held)))
    assert config["sectors"]["min_local_face_points"] == 1000000000
    assert config["kinematics"]["local_face_fallback"] == "global"
    assert "local_face_radius_m" not in config["sectors"]
    assert {path: written(config, path) for path in OWNED_PATHS} == {
        **{path: NOT_WRITTEN for path in OWNED_PATHS}, **GLOBAL_WRITES}
    # and nothing else moves: against Local, only the owned keys differ
    local = build(shipped(preset, slope_face="local", **_held(held)))
    differing = {path for path in set(adapter.flat_config_keys(config)) | set(adapter.flat_config_keys(local))
                 if written(config, path) != written(local, path)}
    assert differing <= set(OWNED_PATHS)


@pytest.mark.parametrize("preset", DEFAULT_MODE_PRESETS)
def test_slope_face_local_writes_the_three_fields_own_values(preset: str) -> None:
    """Local leaves the three fields to the operator: their defaults when
    untouched, the typed values when changed - and never the Global number
    unless the operator typed it."""
    params = shipped(preset)
    assert params["slope_face"] == "local"                      # the default choice
    untouched = build(params)
    for path in OWNED_PATHS:
        assert written(untouched, path) == DEFAULTS[field_of(path)], path
    assert all(written(untouched, path) != value for path, value in GLOBAL_WRITES.items())

    changed = build(shipped(preset, slope_face="local", **_held(OPERATOR_VALUES)))
    assert {path: written(changed, path) for path in OWNED_PATHS} == OPERATOR_VALUES
    assert (changed["sectors"]["local_face_radius_m"], changed["sectors"]["min_local_face_points"],
            changed["kinematics"]["local_face_fallback"]) == (7.5, 50, "global")
    assert changed["sectors"]["min_local_face_points"] != 1000000000

    typed = build(shipped(preset, slope_face="local", sectors_min_local_face_points=1000000000))
    assert typed["sectors"]["min_local_face_points"] == 1000000000      # only because it was typed
    assert typed["kinematics"]["local_face_fallback"] == DEFAULTS["kinematics_local_face_fallback"]


@pytest.mark.parametrize("preset", LEGACY_PRESETS)
@pytest.mark.parametrize("choice", SPEC.field("slope_face").choices)
def test_the_slope_face_writes_nothing_under_a_legacy_preset(preset: str, choice: str) -> None:
    for held in ({}, OPERATOR_VALUES):
        config = build(shipped(preset, slope_face=choice, **_held(held)))
        for path in OWNED_PATHS:
            assert written(config, path) is NOT_WRITTEN, (path, held)


def test_all_sets_are_joints_hides_the_face_surface_families() -> None:
    """Ticked: kinematics.face_surface_families is not written even when its
    hidden text holds rows (the engine refuses both together, EI rule X20).
    Unticked: written."""
    joints = field_of("kinematics.all_sets_are_joints")
    families = field_of("kinematics.face_surface_families")
    rows = [{"id": 1, "dip": 70.0, "dip_direction": 120.0, "tolerance_deg": 10.0}]
    for preset in DEFAULT_MODE_PRESETS:
        ticked = build(shipped(preset, **{joints: True, families: rows}))
        assert ticked["kinematics"]["all_sets_are_joints"] is True
        assert "face_surface_families" not in ticked["kinematics"]
        unticked = build(shipped(preset, **{joints: False, families: rows}))
        assert unticked["kinematics"]["all_sets_are_joints"] is False
        assert unticked["kinematics"]["face_surface_families"] == rows
        empty = build(shipped(preset, **{joints: False, families: []}))
        assert empty["kinematics"]["face_surface_families"] == []
    # the Working set ships it ticked: its config holds no face-surface families
    working = build(shipped("working_set"))
    assert working["kinematics"]["all_sets_are_joints"] is True
    assert "face_surface_families" not in working["kinematics"]


# --------------------------------------------------------------------------- #
# Text fields: parsed, or omitted; a bad one is an early error
# --------------------------------------------------------------------------- #


def test_text_fields_parse_or_are_omitted() -> None:
    config = build(_every_option())
    assert config["facets"]["multiscale_radii_mult"] == [3.0, 5.0, 8.0]
    assert config["facets"]["max_neighbors"] == 64
    assert config["orientation"]["rotation"] == {"angle_deg": 12.5, "pivot": "centroid"}
    assert config["stereonet"]["face_override_dip_dipdir"] == [70.0, 135.0]
    assert config["point_density"]["radius_m"] == 1.5
    for mode in adapter._entry("facets.max_neighbors")["choices"]:
        assert build(params_with_reference(facets_max_neighbors=mode))["facets"]["max_neighbors"] == mode
    # JSON text, and a whole optional number
    config = build(params_with_reference(ingest_comment_prefixes='["#", "//"]',
                                         stereonets_min_clean_points_per_facet="4"))
    assert config["ingest"]["comment_prefixes"] == ["#", "//"]
    assert config["stereonets"]["min_clean_points_per_facet"] == 4
    assert type(config["stereonets"]["min_clean_points_per_facet"]) is int


@pytest.mark.parametrize(("key", "value", "message"), [
    ("facets_max_neighbors", "0", "facets_max_neighbors: 0 is not a whole number >= 1"),
    ("facets_max_neighbors", "big", "facets_max_neighbors"),
    ("facets_max_neighbors", "", "facets_max_neighbors"),
    ("facets_multiscale_radii_mult", "3, x", "not a number"),
    ("orientation_rotation_angle_deg", "north", "not a number"),
    ("edges_clip_percentiles", "1", "expected 2 numbers"),
    ("point_density_radius_m", "0", "must be > 0"),
    ("point_density_radius_m", "-1", "must be > 0"),
    ("point_density_radius_m", "wide", "not a number"),
    ("point_density_radius_m", "inf", "not a finite number"),
    ("kinematics_direct_toppling_lateral_deg", "90", "must be < 90"),
    ("kinematics_direct_toppling_lateral_deg", "0", "must be > 0"),
    ("stereonets_min_clean_points_per_facet", "2", "must be >= 3"),
    ("stereonets_min_clean_points_per_facet", "3.5", "not a whole number"),
    ("ingest_comment_prefixes", '["#"', "not valid JSON"),
    ("orientation_candidate_crs", "UTM 18N", "not valid JSON"),
])
def test_bad_text_fields_are_early_errors(key: str, value: str, message: str) -> None:
    with pytest.raises(adapter.AdapterError, match=message):
        build(params_with_reference(**{key: value}))


def test_an_optional_numbers_bounds_are_the_tables() -> None:
    """The limits of an optional number are read from form_table.json (EI's
    range), open ends excluded - a sibling test compares them with EI."""
    bounded = [entry for entry in OPTIONAL_ENTRIES if entry.get("bounds")]
    assert bounded
    for entry in bounded:
        low, low_closed, high, high_closed = entry["bounds"]
        for edge, closed in ((low, low_closed), (high, high_closed)):
            if edge is None:
                continue
            params = shown({entry["field"]: adapter.number_text(edge)})
            if closed:
                assert written(build(params), entry["path"]) == edge
            else:
                with pytest.raises(adapter.AdapterError, match=entry["field"]):
                    build(params)


# -- reference / adopt (G1) -------------------------------------------------- #


@pytest.mark.parametrize("value", [[1.5, 2.0, 3.0], [1.5, 2, 3], (1.5, 2.0, 3.0)], ids=["floats", "ints", "tuple"])
@pytest.mark.parametrize("mode", adapter.REFERENCE_MODES)
def test_reference_xyz_builds_the_right_dict(value, mode: str) -> None:
    config = build(params_with_reference(reference_mode=mode, reference_xyz=value))
    assert config["orientation"]["reference"] == {mode: [1.5, 2.0, 3.0]}
    assert list(config["orientation"]["reference"]) == [mode]        # exactly one key


@pytest.mark.parametrize(
    ("value", "message"),
    [(["a", "b", "c"], "box 1: expected a number"), ([1, 2], "expected 3 numbers"),
     ([1, 2, 3, 4], "expected 3 numbers"), ([1, float("nan"), 3], "finite"), ("1 2 3", "expected 3 numbers"),
     ([1, None, 3], "fill all 3 boxes or none"), (None, "Fill the reference point"),
     ([None, None, None], "Fill the reference point")],
)
def test_bad_reference_xyz_is_an_early_error(value, message: str) -> None:
    with pytest.raises(adapter.AdapterError, match=message):
        build(params_with_reference(reference_xyz=value))


def test_a_zero_direction_and_an_unknown_mode_are_refused() -> None:
    with pytest.raises(adapter.AdapterError, match="zero vector"):
        build(params_with_reference(reference_mode="direction", reference_xyz=[0, 0, 0]))
    with pytest.raises(adapter.AdapterError, match="reference_mode"):
        build(params_with_reference(reference_mode="upward"))
    # 'legacy_up' is a known token, refused outside a legacy preset
    assert SPEC.field("reference_mode").choices == adapter.REFERENCE_MODES + adapter.REFERENCE_TOKENS
    with pytest.raises(adapter.AdapterError) as info:
        build(params_with_reference(reference_mode=adapter.LEGACY_UP))
    assert str(info.value) == adapter.LEGACY_UP_MESSAGE


def test_adopt_is_omitted_a_string_or_a_json_object() -> None:
    assert "adopt" not in build(params_with_reference(adopt=""))["joint_sets"]
    assert build(params_with_reference(adopt="selected_valid"))["joint_sets"]["adopt"] == "selected_valid"
    assert build(params_with_reference(adopt='{"K": 3}'))["joint_sets"]["adopt"] == {"K": 3}
    assert build(params_with_reference(adopt='{"method": "watson", "K": 2}'))["joint_sets"]["adopt"] == {
        "method": "watson", "K": 2}
    for bad in ("selected", "[3]", "3", "{K: 3}"):
        with pytest.raises(adapter.AdapterError, match="adopt"):
            build(params_with_reference(adopt=bad))


def test_an_empty_reference_stops_before_the_pipeline_is_launched(tmp_path: Path, monkeypatch) -> None:
    """The early error goes to adapter_error.txt with exit 2; the engine is never started
    and no config_overrides.json is written."""
    def never(_command, merge_output=False):
        raise AssertionError("the pipeline must not be launched")

    pin_interface(monkeypatch, tmp_path)
    monkeypatch.setattr(adapter, "run_engine", never)
    params_file = tmp_path / "params.json"
    params_file.write_text(json.dumps(defaults_for("run")), encoding="utf-8")
    run_dir = tmp_path / "run"
    run_dir.mkdir()

    rc = adapter.main(["run", "--params", str(params_file), "--out", str(run_dir),
                       "--cloud=" + CLOUD])

    assert rc == 2
    assert (run_dir / "adapter_error.txt").read_text(encoding="utf-8") == (
        "ERROR: " + adapter.EMPTY_REFERENCE_MESSAGE + "\n")
    assert not (run_dir / "config_overrides.json").exists()
    assert not (run_dir / "outputs.json").exists()
    assert not (run_dir / "engine_version.json").exists()


# =========================================================================== #
# Against the sibling pipeline: its interface description (EI) and its own
# strict loader. Skipped, never failed, where ../geohazard-pipeline is absent.
# =========================================================================== #


def _config_module():
    """The sibling's geohazard_pipeline.config, imported without writing a
    __pycache__ into the read-only sibling checkout."""
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        return _pipeline_config_module()
    finally:
        sys.dont_write_bytecode = previous


def _load(config: dict, folder: Path):
    """The pipeline's own strict loader on a built config (SystemExit = refused)."""
    path = Path(folder) / "config_overrides.json"
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    return _config_module().PipelineConfig.from_json(path)


def _loaded(cfg, path: str):
    """The loaded config's value at 'section.key', as plain JSON."""
    section, _dot, key = path.rpartition(".")
    value = getattr(getattr(cfg, section) if section else cfg, key)
    return json.loads(json.dumps(value))


def _quiet(capsys) -> None:
    printed = capsys.readouterr()
    text = printed.out + printed.err
    assert "WARNING" not in text, text
    assert "deprecated" not in text.lower(), text


@sibling
def test_every_path_the_adapter_can_write_exists_in_the_interface() -> None:
    """KEY-EXISTENCE, against EI (config.blocks[*].keys[*] + config.top_level):
    the table's entries, what a control writes, what a reference mode writes
    with it, and the paths the module names in its own rules."""
    known = set(ei_keys())
    assert adapter.interface_paths(interface()) == known
    assert set(adapter.writable_config_keys()) <= known, set(adapter.writable_config_keys()) - known
    for control in adapter.CONTROLS:
        for choice, values in control["writes"].items():
            assert set(values) <= known, (control["field"], choice)
        for choice, paths in control["hides"].items():
            assert set(paths) <= known, (control["field"], choice)
    also = [path for entry in adapter.ENTRIES for mode in entry.get("modes", {}).values()
            for path in mode.get("also_writes", {})]
    assert also and set(also) <= known
    assert set(adapter.NAMED_PATHS) <= known
    assert set(adapter.LEGACY_ONLY_KEYS) <= known
    assert set(PRESENCE) <= known
    # the runtime drift guard agrees, for every preset as shipped
    for preset in PRESETS:
        adapter.check_config_against_interface(build(shipped(preset)), interface())


def _in_range(value, rng: "dict | None") -> bool:
    """Whether a number lies inside an EI range {lo, lo_closed, hi, hi_closed}."""
    if not rng:
        return True
    low, high = rng.get("lo"), rng.get("hi")
    if low is not None and (value < low or (value == low and rng.get("lo_closed") is False)):
        return False
    if high is not None and (value > high or (value == high and rng.get("hi_closed") is False)):
        return False
    return True


@sibling
def test_every_choice_the_adapter_names_is_a_choice_of_the_interface() -> None:
    """Lists, tokens and stages come from EI: the tick lists equal EI's choices
    in EI's order, the stages are cli.stages, every choice a rule or a control
    names is one EI accepts, and the never-written keys hold EI's retired keys."""
    for entry in TICK_ENTRIES:
        assert [choice for _field, choice in entry["ticks"]] == ei_key(entry["path"])["choices"], entry["path"]
    assert adapter.STAGES == tuple(interface()["cli"]["stages"])
    assert set(adapter.NAMED_CHOICES) <= set(adapter.NAMED_PATHS)
    for path, choices in adapter.NAMED_CHOICES.items():
        assert set(choices) <= set(ei_key(path)["choices"]), path
    for control in adapter.CONTROLS:
        for values in control["writes"].values():
            for path, value in values.items():
                key = ei_key(path)
                if key["choices"]:
                    assert value in key["choices"], (path, value)
                else:
                    assert _in_range(value, key["range"]), (path, value)
    # retired keys (EI config.retired_keys) are never written
    retired = {item["path"] for item in interface()["config"]["retired_keys"]}
    assert retired and retired <= set(adapter.RETIRED_CONFIG_KEYS)
    assert not retired & set(adapter.writable_config_keys())
    # the options of a number-or-choice field, the adopt token, the optional numbers' bounds
    for entry in adapter.ENTRIES:
        key = ei_key(entry["path"])
        if entry["widget"] == "int_or_choice":
            assert entry["choices"] == key["choices"], entry["path"]
            assert entry.get("minimum") == key["range"]["lo"], entry["path"]
        if entry["widget"] == "adopt":
            valid = [example["value"] for example in key["examples"]["valid"]]
            assert set(entry["tokens"]) == {value for value in valid if isinstance(value, str)}
        if entry["widget"] == "optional_number" and "bounds" in entry:
            rng = key["range"]
            assert entry["bounds"] == [rng["lo"], rng["lo_closed"] is not False,
                                       rng["hi"], rng["hi_closed"] is not False], entry["path"]
            assert entry["integer"] is (rng["integer"] is True), entry["path"]


@sibling
def test_the_forms_choices_are_the_interfaces() -> None:
    """Every choice field offers EI's choices, in EI's order; the downstream
    source adds 'auto' in front, which never reaches the pipeline; the
    reference modes and the record keys are those of EI's own examples."""
    for entry in SCALAR_ENTRIES:
        if SPEC.field(entry["field"]).type == "choice":
            assert list(SPEC.field(entry["field"]).choices) == ei_key(entry["path"])["choices"], entry["path"]
    source = adapter._entry(adapter.P_DOWNSTREAM_SOURCE)
    choices = SPEC.field(source["field"]).choices
    assert choices[0] == adapter.DOWNSTREAM_AUTO == source["auto"]
    assert list(choices[1:]) == ei_key(adapter.P_DOWNSTREAM_SOURCE)["choices"] == ei_key(source["of"])["choices"]
    assert adapter.DOWNSTREAM_AUTO not in ei_key(adapter.P_DOWNSTREAM_SOURCE)["choices"]

    valid = [example["value"] for example in ei_key(adapter.P_REFERENCE)["examples"]["valid"]]
    assert set(adapter.REFERENCE_MODES) == {name for value in valid if isinstance(value, dict) for name in value}
    assert set(adapter.REFERENCE_TOKENS) == {value for value in valid if isinstance(value, str)}
    token = adapter._entry(adapter.P_REFERENCE)["modes"][adapter.LEGACY_UP]
    for path, value in ei_key(adapter.P_REFERENCE)["choice_with"][adapter.LEGACY_UP].items():
        assert token["also_writes"][path] == value                 # the waiver EI pairs with the token

    for entry in RECORD_ENTRIES:
        rows = [value for example in ei_key(entry["path"])["examples"]["valid"] if "with" not in example
                for value in example["value"] if isinstance(value, dict)]
        keys = [column["key"] for column in entry["columns"]]
        assert rows and list(max(rows, key=len)) == keys, entry["path"]
        axial = any(set(row) == set(keys) - {"id"} for row in rows)
        assert axial is _axial_id(entry), entry["path"]


@sibling
def test_the_presence_sensitive_keys_are_the_interfaces() -> None:
    """The set of EI keys with a non-null presence_sensitive is the table's;
    the when_shown ones are keys of the legacy stage 06 only."""
    declared = {path for path, key in ei_keys().items() if key["presence_sensitive"] is not None}
    assert declared == set(PRESENCE)
    for path in WHEN_SHOWN:
        assert ei_key(path)["applies"]["mode"] == "legacy", path
        assert path in adapter.LEGACY_ONLY_KEYS, path
    # a key a legacy preset leaves unsaid as shipped is nullable at its EI default
    # null, and EI says null counts as absent
    for preset in LEGACY_PRESETS:
        config = build(shipped(preset))
        for path in WHEN_SHOWN:
            if written(config, path) is NOT_WRITTEN:
                key = ei_key(path)
                assert key["nullable"] and key["default"] is None, path
                assert "null counts as absent" in key["presence_sensitive"], path


@sibling
def test_slope_face_local_untouched_writes_the_interface_defaults() -> None:
    for preset in DEFAULT_MODE_PRESETS:
        config = build(shipped(preset))
        for path in OWNED_PATHS:
            assert same_json(written(config, path), ei_key(path)["default"]), path
    for path, value in GLOBAL_WRITES.items():       # Global is a departure from the engine default
        assert not same_json(value, ei_key(path)["default"]), path


@sibling
def test_every_form_default_is_the_interface_default() -> None:
    """Transcription, not invention: a field's default is the EI default of
    its key, as the widget shows it (adapter.to_form). Three departures, each
    by a stated rule:
    * the default preset IS the form's defaults - a field it sets takes the
      value of its example config (and only keys that file sets may differ);
    * a nullable key shown as a number takes the value EI pairs with its
      controlling choice (choice_with), EI's null being 'unset';
    * the downstream source is 'auto' = the first ticked method, which with
      the default ticks sends the EI default."""
    overlay = json.loads((ENGINE_DIR / "form_overlay.json").read_text(encoding="utf-8"))["presets"]
    preset = json.loads(PRESETS_FILE.read_text(encoding="utf-8"))["presets"][adapter.DEFAULT_PRESET]["values"]
    default_spec = overlay["list"][overlay["default"]]
    example = json.loads((PIPELINE_DIR / default_spec["config"]).read_text(encoding="utf-8"))
    example_paths = set(adapter.flat_config_keys(example)) | set(default_spec.get("set", {}))
    departing = set()
    for entry in adapter.ENTRIES:
        path, key = entry["path"], ei_key(entry["path"])
        if entry["widget"] == "auto_choice":
            assert DEFAULTS[entry["field"]] == entry["auto"]
            continue
        if entry["widget"] == "reference":          # EI default null: nothing typed
            assert DEFAULTS[entry["fields"]["mode"]] == adapter.REFERENCE_MODES[0]
            assert DEFAULTS[entry["fields"]["xyz"]] is None and key["default"] is None
            continue
        expected = adapter.to_form(entry, key["default"])
        if entry.get("nullable_number") and key["default"] is None:
            paired = [needs[path] for other in ei_keys().values()
                      for needs in (other.get("choice_with") or {}).values() if path in needs]
            expected = {entry["field"]: paired[0]} if paired else {}
        for field in entry_fields(entry):
            if field in preset:
                assert same_json(DEFAULTS[field], preset[field]), field
                if field not in expected or not same_json(DEFAULTS[field], expected[field]):
                    departing.add(path)
            else:
                assert field in expected and same_json(DEFAULTS[field], expected[field]), (
                    field, DEFAULTS[field], expected.get(field))
    assert departing <= example_paths, departing - example_paths

    config = build(params_with_reference())
    for path in ("joint_sets.criteria", "joint_sets.methods", "stereonet.wedge_edge_categories",
                 "hazard.grid_modes", "random_seed", "joint_sets.downstream_source"):
        assert same_json(written(config, path), ei_key(path)["default"]), path
    # every key the form sends beyond its example config is at the EI default
    for path in set(adapter.flat_config_keys(config)) - example_paths - {adapter.P_REFERENCE}:
        assert same_json(written(config, path), ei_key(path)["default"]), path


# -- EI's own examples as vectors (GA1 section 3.3) ---------------------------- #

#: An EI example is judged with every other key at its EI default. One form
#: default is not an EI value: Downstream source 'auto' follows the ticked
#: methods (EI pairs the methods with joint_sets.downstream_source in their
#: examples), so a methods vector also types the EI default of that key.
EI_DEFAULT_CONTEXT = {"joint_sets.methods": ("joint_sets.downstream_source",)}

#: VALID EI values a widget cannot express, on purpose: kind -> why
CANNOT_EXPRESS = {
    "another pivot": "the form rotates about the centroid only (overlay: orientation.rotation "
                     "pivot 'centroid'); an [x, y, z] pivot is not offered",
    "bare set ids": "bare set ids are the legacy form of stereonet.exclude_sets (EI rule X28); "
                    "the field is hidden under a legacy preset, where [-1] is written",
    "no reference": "null is 'the point left empty', allowed only where the engine needs no "
                    "reference (S1; tests/test_geohazard_reference.py) - no field value stands for it",
    "another order": "tick boxes write the ticked names in the pipeline's own order",
}


def _cannot_express(entry: dict, value) -> "str | None":
    """The CANNOT_EXPRESS kind of a valid EI value, or None."""
    widget = entry["widget"]
    if widget == "rotation_angle" and isinstance(value, dict) and value.get("pivot") != entry["pivot"]:
        return "another pivot"
    if widget == "records" and value != entry.get("empty", []) and any(
            not isinstance(item, dict) for item in value):
        return "bare set ids"
    if widget == "reference" and value is None:
        return "no reference"
    if widget == "ticks" and list(value) != [choice for _field, choice in entry["ticks"] if choice in value]:
        return "another order"
    return None


def _vector_id(path: str, example: dict) -> str:
    slug = re.sub(r"[^A-Za-z0-9.+-]+", "_", json.dumps(example["value"])).strip("_") or "empty"
    return "{0}={1}{2}".format(path, slug[:48], "+with" if example.get("with") else "")


def _ei_vectors(kind: str, expressible: "bool | None" = None) -> list:
    """EI's examples.valid / examples.invalid of every key the form writes
    (nothing without the sibling: the tests are then skipped)."""
    if not INTERFACE_FILE.is_file():
        return []
    vectors = []
    for path, key in ei_keys().items():
        if not key.get("examples") or path not in adapter._BY_PATH:
            continue
        for example in key["examples"][kind]:
            reason = _cannot_express(adapter._BY_PATH[path], example["value"]) if kind == "valid" else None
            if expressible is None or expressible is (reason is None):
                vectors.append(pytest.param(path, example, id=_vector_id(path, example)))
    return vectors


def _vector_form(path: str, example: dict) -> dict:
    """The form values that type an EI example: its value and its 'with' keys,
    each through adapter.to_form. ValueError = the widget cannot hold it."""
    companions = example.get("with", {})
    form: dict = {}
    for other in EI_DEFAULT_CONTEXT.get(path, ()):
        if other not in companions:
            form.update(adapter.to_form(adapter._entry(other), ei_key(other)["default"]))
    form.update(adapter.to_form(adapter._entry(path), example["value"]))
    for other, value in companions.items():
        form.update(adapter.to_form(adapter._entry(other), value))
    return form


def _example_items(path: str, example: dict) -> list:
    return [(path, example["value"])] + list(example.get("with", {}).items())


@sibling
def test_the_example_vectors_cover_every_text_and_list_widget() -> None:
    covered = {adapter._BY_PATH[path]["widget"] for path, key in ei_keys().items()
               if key.get("examples") and path in adapter._BY_PATH}
    assert {"numbers", "json", "records", "ticks", "reference", "adopt", "int_or_choice",
            "rotation_angle", "number_tuple"} <= covered
    assert any(adapter._BY_PATH[path].get("count") == 2 for path, key in ei_keys().items()
               if key.get("examples") and path in adapter._BY_PATH)          # the 'pair' fields
    for path, others in EI_DEFAULT_CONTEXT.items():      # the pinned context is EI's own pairing
        paired = {other for example in ei_key(path)["examples"]["valid"] for other in example.get("with", {})}
        assert set(others) <= paired, path
        for other in others:
            assert adapter.to_form(adapter._entry(other), ei_key(other)["default"]) != {
                field: DEFAULTS[field] for field in entry_fields(adapter._entry(other))}, other


@sibling
@pytest.mark.parametrize(("path", "example"), _ei_vectors("valid", expressible=True))
def test_a_valid_interface_example_typed_into_the_form_is_written_back(path: str, example: dict) -> None:
    """examples.valid -> adapter.to_form -> otherwise-default params (the
    first preset that shows the fields) -> build_config_overrides writes the
    same JSON value; an omitted key counts as its EI default."""
    form = _vector_form(path, example)
    params = shown(form)
    assert params is not None, "no preset shows {0} together".format(sorted(form))
    config = build(params)
    for item, value in _example_items(path, example):
        got = written(config, item, default=ei_key(item)["default"])
        assert same_json(got, value), (item, got, value)


@sibling
@pytest.mark.parametrize(("path", "example"), _ei_vectors("valid", expressible=False))
def test_a_valid_interface_example_the_widget_cannot_express_is_a_listed_kind(path: str, example: dict) -> None:
    entry, value = adapter._entry(path), example["value"]
    kind = _cannot_express(entry, value)
    assert kind in CANNOT_EXPRESS
    if kind in ("another pivot", "bare set ids"):
        with pytest.raises(ValueError):                    # impossible to type
            adapter.to_form(entry, value)
    elif kind == "no reference":
        assert adapter.to_form(entry, value) == {}         # no field holds it
    else:                                                  # the same names, in the pipeline's order
        order = [choice for _field, choice in entry["ticks"]]
        config = build(shown(_vector_form(path, example)))
        assert written(config, path) == sorted(value, key=order.index)


@sibling
def test_each_listed_kind_of_inexpressible_value_occurs() -> None:
    kinds = {_cannot_express(adapter._entry(param.values[0]), param.values[1]["value"])
             for param in _ei_vectors("valid", expressible=False)}
    assert kinds == set(CANNOT_EXPRESS)                    # no stale reason in the list


@sibling
@pytest.mark.parametrize(("path", "example"), _ei_vectors("invalid"))
def test_an_invalid_interface_example_is_never_silently_accepted(path: str, example: dict, tmp_path: Path) -> None:
    """examples.invalid is impossible to type (adapter.to_form raises
    ValueError, or the form never shows the fields that would carry it
    together), or refused by the adapter before launch (AdapterError), or
    refused by the pipeline's strict loader (SystemExit)."""
    try:
        form = _vector_form(path, example)
    except ValueError:
        return                                              # impossible to type
    except Exception as exc:                                # not the contract of to_form
        pytest.fail("adapter.to_form raised {0} ({1}) for {2} = {3}, not ValueError".format(
            type(exc).__name__, exc, path, json.dumps(example["value"])))
    params = shown(form)
    if params is None:
        # impossible to type: a gate hides one of the fields for these very
        # values under every preset - and a hidden field is not written
        for preset in PRESETS:
            try:
                config = build(shipped(preset, **form))
            except adapter.AdapterError:
                continue
            assert not all(same_json(written(config, item), value)
                           for item, value in _example_items(path, example)), preset
        return
    try:
        config = build(params)
    except adapter.AdapterError:
        return                                              # refused before launch
    try:
        _load(config, tmp_path)
    except SystemExit:
        return                                              # refused by the strict loader
    pytest.fail("silently accepted: {0} = {1} was typed as {2}, the adapter wrote {3!r} and the "
                "strict loader accepted the config".format(
                    path, json.dumps(example["value"]), form, written(config, path)))


# -- the pipeline's strict loader ---------------------------------------------- #

TEXT_WIDGETS = OPTIONAL_WIDGETS + ("records", "int_or_choice", "reference", "number_tuple")


def _filled(field: str, value) -> bool:
    """A field value that fills its field: a text with something in it, a row, every box."""
    kind = SPEC.field(field).type
    if kind == "str":
        return bool(value.strip())
    if kind == "record_list":
        return bool(value)
    if kind == "number_tuple":
        return not adapter.tuple_empty(value)
    return False


def _every_text_field_filled() -> dict:
    """Every text field the default preset shows, filled with a valid value:
    an EI example the widget can express (the first that is not the EI default
    and fills the field), or - for an optional number, which has no examples -
    a number inside its EI range."""
    form: dict = {}
    for entry in adapter.ENTRIES:
        if entry["widget"] not in TEXT_WIDGETS:
            continue
        key = ei_key(entry["path"])
        if entry["widget"] == "optional_number":
            rng = key["range"] or {}
            candidates = [inside([rng.get("lo"), True, rng.get("hi"), True], rng.get("integer") is True)]
        else:
            candidates = [example["value"] for example in key["examples"]["valid"]
                          if "with" not in example and not same_json(example["value"], key["default"])
                          and _cannot_express(entry, example["value"]) is None]
        for value in candidates:
            fields = adapter.to_form(entry, value)
            typed = [field for field in fields if SPEC.field(field).type in ("str", "record_list", "number_tuple")]
            if typed and all(_filled(field, fields[field]) for field in typed) and all(
                    adapter.is_live(field, DEFAULTS) for field in fields):
                form.update(fields)
                break
    return form


STRICT_CASES = {
    "defaults": {},
    "all_methods": {"joint_sets_method_spherical_kmeans": True, "joint_sets_method_gmm": True},
    # G3c: one method only, downstream source auto -> that method
    "kmeans_only": {"joint_sets_method_watson": False, "joint_sets_method_spherical_kmeans": True},
    "gmm_only": {"joint_sets_method_watson": False, "joint_sets_method_gmm": True},
    "fixed_k": {"joint_sets_k_mode": "fixed", "joint_sets_fixed_k": 4},
    "bootstrap": {"joint_sets_crit_bootstrap": True},
    "families_exclusions": {"stereonet_exclude_sets": [
                                {"id": 0, "dip": 62.0, "dip_direction": 135.0, "tolerance_deg": 10.0},
                                {"id": 2, "dip": 80.0, "dip_direction": 300.0, "tolerance_deg": 10.0}],
                            "kinematics_declared_joint_families": [
                                {"id": 1, "dip": 45.0, "dip_direction": 90.0, "tolerance_deg": 10.0}],
                            "kinematics_face_surface_families": [
                                {"id": 3, "dip": 70.0, "dip_direction": 200.0, "tolerance_deg": 15.0}]},
    "axial_exclusion": {"stereonet_exclude_sets": [{"dip": 75.0, "dip_direction": 120.0, "tolerance_deg": 10.0}]},
    "ask_exclusion": {"stereonet_ask_exclusion": True},
    "all_waivers": {k: True for k in WAIVER_FIELDS},
    "text_fields": {"facets_multiscale_radii_mult": "3, 5, 8", "orientation_rotation_angle_deg": "12.5",
                    "stereonet_face_override_dip_dipdir": [70.0, 135.0], "facets_max_neighbors": "64",
                    "point_density_radius_m": "1.5"},
    "input_normals": {"facets_use_input_normals": True, "facets_input_normal_orientation": "pipeline",
                      "facets_invalid_input_normal_policy": "replace_with_computed"},
    "flip_normals": {"facets_flip_normals": True},
    "adopt_string": {"adopt": "selected_valid"},
    "adopt_object": {"adopt": '{"K": 3}'},
    "direction": {"reference_mode": "direction", "reference_xyz": [0.3, -0.5, 0.8]},
    # V1 (brief item 8)
    "slope_face_global": {"slope_face": "global"},
    "slope_face_global_override": {"slope_face": "global", "stereonet_face_override_dip_dipdir": [75.0, 120.0]},
    "all_sets_are_joints": {"kinematics_all_sets_are_joints": True},
    "overhang_0": {"kinematics_overhang_tolerance_deg": 0.0},
    "overhang_20": {"kinematics_overhang_tolerance_deg": 20.0},
    "fit_on_all": {"joint_sets_fit_on": "all"},
    "set_probability_off": {"kinematics_set_probability": False},
    "direct_toppling_off": {"kinematics_direct_toppling": False},
    "both_screens_off": {"kinematics_set_probability": False, "kinematics_direct_toppling": False},
    "every_text_field": _every_text_field_filled,
}

#: what each case must put into the config ({path: value}; NOT_WRITTEN = key absent)
_EXCLUDED = [{"id": 0, "dip": 62.0, "dip_direction": 135.0, "tolerance_deg": 10.0},
             {"id": 2, "dip": 80.0, "dip_direction": 300.0, "tolerance_deg": 10.0}]
STRICT_EXPECT = {
    "defaults": {"joint_sets.methods": ["watson"], "joint_sets.downstream_source": "watson",
                 "joint_sets.fixed_k": NOT_WRITTEN, "joint_sets.k_mode": "auto",
                 "joint_sets.stability_bootstraps": NOT_WRITTEN, "stereonet.exclude_sets": [-1],
                 "kinematics.declared_joint_families": [], "kinematics.face_surface_families": [],
                 "orientation.allow_unverified_outward": False, "ingest.allow_prefix_matching": False,
                 "facets.multiscale_radii_mult": NOT_WRITTEN, "facets.max_neighbors": "auto",
                 "orientation.rotation": NOT_WRITTEN, "stereonet.face_override_dip_dipdir": NOT_WRITTEN,
                 "point_density.radius_m": NOT_WRITTEN, "facets.use_input_normals": False,
                 "facets.input_normal_orientation": NOT_WRITTEN, "joint_sets.adopt": NOT_WRITTEN,
                 "orientation.reference": {"reference_point": [607760.0, 5047840.0, -10.0]},
                 "kinematics.friction_deg": DEFAULTS["kinematics_friction_deg"],
                 "edges.min_chain_length_m": DEFAULTS["edges_min_chain_length_m"]},
    "all_methods": {"joint_sets.methods": ["watson", "spherical_kmeans", "gmm"],
                    "joint_sets.downstream_source": "watson"},
    "kmeans_only": {"joint_sets.methods": ["spherical_kmeans"],
                    "joint_sets.downstream_source": "spherical_kmeans"},
    "gmm_only": {"joint_sets.methods": ["gmm"], "joint_sets.downstream_source": "gmm"},
    "fixed_k": {"joint_sets.fixed_k": 4, "joint_sets.k_mode": "fixed",
                "joint_sets.k_min": NOT_WRITTEN, "joint_sets.k_max": NOT_WRITTEN},
    "bootstrap": {"joint_sets.criteria": ["silhouette_axial", "elbow_kneedle", "calinski_harabasz_axial",
                                          "bootstrap_stability"],
                  "joint_sets.stability_bootstraps": DEFAULTS["joint_sets_stability_bootstraps"]},
    "families_exclusions": {
        "stereonet.exclude_sets": _EXCLUDED,
        "kinematics.declared_joint_families": [
            {"id": 1, "dip": 45.0, "dip_direction": 90.0, "tolerance_deg": 10.0}],
        "kinematics.face_surface_families": [
            {"id": 3, "dip": 70.0, "dip_direction": 200.0, "tolerance_deg": 15.0}]},
    "axial_exclusion": {"stereonet.exclude_sets": [{"dip": 75.0, "dip_direction": 120.0, "tolerance_deg": 10.0}]},
    "ask_exclusion": {"stereonet.exclude_sets": []},
    "text_fields": {"facets.multiscale_radii_mult": [3.0, 5.0, 8.0], "facets.max_neighbors": 64,
                    "orientation.rotation": {"angle_deg": 12.5, "pivot": "centroid"},
                    "stereonet.face_override_dip_dipdir": [70.0, 135.0], "point_density.radius_m": 1.5},
    "input_normals": {"facets.use_input_normals": True, "facets.input_normal_orientation": "pipeline",
                      "facets.invalid_input_normal_policy": "replace_with_computed"},
    "flip_normals": {"facets.flip_normals": True},
    "adopt_string": {"joint_sets.adopt": "selected_valid"},
    "adopt_object": {"joint_sets.adopt": {"K": 3}},
    "direction": {"orientation.reference": {"direction": [0.3, -0.5, 0.8]}},
    "slope_face_global": {**GLOBAL_WRITES, "sectors.local_face_radius_m": NOT_WRITTEN},
    "slope_face_global_override": {**GLOBAL_WRITES, "stereonet.face_override_dip_dipdir": [75.0, 120.0]},
    "all_sets_are_joints": {"kinematics.all_sets_are_joints": True,
                            "kinematics.face_surface_families": NOT_WRITTEN},
    "overhang_0": {"kinematics.overhang_tolerance_deg": 0.0},
    "overhang_20": {"kinematics.overhang_tolerance_deg": 20.0},
    "fit_on_all": {"joint_sets.fit_on": "all"},
    "set_probability_off": {"kinematics.set_probability": False,
                            "kinematics.set_probability_min_facets": NOT_WRITTEN},
    "direct_toppling_off": {"kinematics.direct_toppling": False,
                            "kinematics.direct_toppling_lateral_deg": NOT_WRITTEN},
}


def _strict_overrides(case: str) -> dict:
    overrides = STRICT_CASES[case]
    return overrides() if callable(overrides) else overrides


@sibling
def test_the_overhang_cases_are_the_ends_of_the_interface_range() -> None:
    rng = ei_key("kinematics.overhang_tolerance_deg")["range"]
    assert (rng["lo"], rng["lo_closed"], rng["hi"], rng["hi_closed"]) == (0.0, True, 20.0, True)


@sibling
@pytest.mark.parametrize("case", sorted(STRICT_CASES))
def test_the_pipelines_strict_loader_accepts_every_built_config(tmp_path: Path, capsys, case: str) -> None:
    overrides = _strict_overrides(case)
    assert set(overrides) <= set(SPEC.keys)        # every case is made of real form keys
    params = params_with_reference(**overrides)
    config = build(params)

    # what the case must have put into the config: the defaults' picture, the
    # scalars the case sets, and the case's own expectations on top
    expect = {} if case == "every_text_field" else dict(STRICT_EXPECT["defaults"])
    for field, value in overrides.items():
        entry = ENTRY_OF_FIELD.get(field)
        if entry is not None and entry["widget"] == "scalar":
            expect[entry["path"]] = value if adapter.is_live(field, params) else NOT_WRITTEN
    expect.update(STRICT_EXPECT.get(case, {}))
    for path, value in expect.items():
        assert written(config, path) == value, path
    if case == "every_text_field":
        filled = {ENTRY_OF_FIELD[field]["path"] for field in overrides}
        assert filled == {entry["path"] for entry in adapter.ENTRIES if entry["widget"] in TEXT_WIDGETS
                          and all(adapter.is_live(field, DEFAULTS) for field in entry_fields(entry))}
        assert all(written(config, path) is not NOT_WRITTEN for path in filled)
    adapter.check_config_against_interface(config, interface())

    cfg = _load(config, tmp_path)                  # a refusal is SystemExit -> the test fails
    _quiet(capsys)                                 # nothing with 'WARNING' or 'deprecated' printed

    # every value landed on its own key ...
    keys = adapter.flat_config_keys(config)
    for path in keys:
        assert same_json(_loaded(cfg, path), written(config, path)), path
    # ... and every key the form did not send keeps the engine default (EI), the
    # never-written ones included: nothing came in through an alias
    for path, key in ei_keys().items():
        if path not in keys:
            assert same_json(_loaded(cfg, path), key["default"]), path
    assert cfg.assume_yes is False
    assert not getattr(cfg, "deprecated_keys_used", ())
    given = set(getattr(cfg, "given_keys", ()))
    assert given == {path for path in keys if "." in path}      # the loader's own record of the file
    assert not given & set(adapter.RETIRED_CONFIG_KEYS)


#: the four keys the loader names when a legacy switch meets the Working set (brief item 8)
AUDITED_ONLY_WITNESSES = ("kinematics.all_sets_are_joints", "joint_sets.fit_on",
                          "stereonet.wedge_edge_categories", "kinematics.overhang_tolerance_deg")


@sibling
def test_the_strict_loader_refuses_the_working_set_plus_the_legacy_switch(tmp_path: Path, capsys) -> None:
    """Why the Audited-only gating is needed: the Working set's config with
    kinematics.legacy_mode switched on by hand is refused, the loader naming
    the four Audited-only keys (EI rules X21, X24, X27, X35)."""
    config = build(shipped("working_set"))
    _load(config, tmp_path)                                         # accepted as built
    _quiet(capsys)
    config["kinematics"]["legacy_mode"] = True
    config["kinematics"]["allow_legacy_kinematics"] = True
    with pytest.raises(SystemExit) as info:
        _load(config, tmp_path)
    message = str(info.value)
    for path in AUDITED_ONLY_WITNESSES:
        assert path in message, (path, message)
        assert written(config, path) is not NOT_WRITTEN, path        # the Working set sends each one


@sibling
@pytest.mark.parametrize("preset", LEGACY_PRESETS)
def test_the_gating_keeps_the_working_sets_values_out_of_a_legacy_config(
        tmp_path: Path, capsys, preset: str) -> None:
    """The same four keys, their hidden fields still holding the Working set's
    values, are not written under the Legacy preset - and the strict loader
    accepts the result without a word."""
    params = _legacy_holding_the_working_set(preset)
    working = shipped("working_set")
    for path in AUDITED_ONLY_WITNESSES:
        for field in entry_fields(adapter._entry(path)):
            assert not adapter.is_live(field, params), path
            assert params[field] == working[field], path
    config = build(params)
    for path in AUDITED_ONLY_WITNESSES:
        assert written(config, path) is NOT_WRITTEN, path
    assert config["kinematics"]["legacy_mode"] is True
    _load(config, tmp_path)
    _quiet(capsys)


# The pipeline's stops (a SystemExit with its message) are read from the engine
# process since V2: tests/test_geohazard_launch.py.


@sibling
def test_the_strict_loader_still_refuses_what_the_old_plug_sent(tmp_path: Path, capsys) -> None:
    """Why G1 exists: the v1 keys are refused or warned on by the strict loader.
    The bare set id is EI's own probe of rule X29; the retired keys are EI's."""
    rule = next(rule for rule in interface()["config"]["cross_field_rules"] if rule["id"] == "X29")
    assert rule["probe"] == {"stereonet": {"exclude_sets": [2]}}
    with pytest.raises(SystemExit, match="bare set id"):
        _load(rule["probe"], tmp_path)
    # ... and every key EI calls retired is refused or answered with its deprecation warning
    for item in interface()["config"]["retired_keys"]:
        assert item["kind"] in ("refused", "deprecated_alias"), item["path"]
        capsys.readouterr()
        if item["kind"] == "refused":
            with pytest.raises(SystemExit):
                _load(item["probe"], tmp_path)
        else:
            _load(item["probe"], tmp_path)
            printed = capsys.readouterr()
            assert item["message"] in printed.out + printed.err, item["path"]


@sibling
@pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")
def test_pipeline_version_reads_the_siblings_head(monkeypatch) -> None:
    monkeypatch.setenv("GIT_OPTIONAL_LOCKS", "0")       # git status must not refresh the sibling's index
    info = adapter.pipeline_version()
    assert info["engine"] == "geohazard"
    assert re.fullmatch(r"[0-9a-f]{40}", info["pipeline_commit"]), info
    assert isinstance(info["dirty"], bool)
    assert "git_error" not in info


# -- V2 item 0a: Min K is never written under the Legacy preset (rule X13) ------------ #

K_MIN = "joint_sets.k_min"


@pytest.mark.parametrize("value", [1, 2, 4])
def test_min_k_is_not_written_under_the_legacy_preset_though_its_field_shows(value: int) -> None:
    """The shell gives a field one controller, so Min K still shows under
    Legacy while K mode is auto (Mohammad, 2026-11-23); the adapter never
    writes it there: the engine's default 1 applies, which X13 asks for."""
    legacy = [name for name, mode in adapter.PRESET_MODES.items() if mode == "legacy"]
    assert legacy
    for preset in legacy:
        params = shipped(preset, **{field_of(K_MIN): value, field_of(adapter.P_K_MODE): "auto"})
        assert adapter.is_live(field_of(K_MIN), params)
        assert written(build(params), K_MIN) is NOT_WRITTEN, preset


@pytest.mark.parametrize("preset", DEFAULT_MODE_PRESETS)
def test_min_k_is_written_under_the_default_presets_while_k_mode_is_auto(preset: str) -> None:
    assert written(build(shipped(preset, **{field_of(K_MIN): 2})), K_MIN) == 2
    fixed = shipped(preset, **{field_of(K_MIN): 2, field_of(adapter.P_K_MODE): "fixed"})
    assert written(build(fixed), K_MIN) is NOT_WRITTEN                        # hidden under K mode fixed


def test_min_k_without_a_preset_name_is_written_as_under_the_default_preset() -> None:
    assert written(build(params_with_reference(**{field_of(K_MIN): 3})), K_MIN) == 3

