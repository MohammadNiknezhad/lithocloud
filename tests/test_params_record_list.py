"""Amendment A10 (2026-11-25): the ``record_list`` field type in a params file.

The declaration (``columns``: int / float columns with bounds, exclusive flags
and optional columns), its schema errors, the check of a value - every refusal
names the field, the row (counted from 1) and the column's label -, the
default, A13 (the empty list is the field's empty), presets and the remembered
form, which both use the same check.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lithocloud.core import REQUIRABLE_TYPES, ParamsError, ParamSpec, RecordColumn, load_params
from lithocloud.core.form_state import restore_values
from lithocloud.core.presets import PresetsError, load_presets

COLUMNS = [
    {"key": "id", "label": "Set", "type": "int", "min": 0, "optional": True},
    {"key": "dip", "label": "Dip", "type": "float", "min": 0, "max": 90},
    {"key": "dipdir", "label": "Dip direction", "type": "float", "min": 0, "max": 360, "max_exclusive": True},
    {"key": "tol", "label": "Tolerance", "type": "float", "min": 0, "min_exclusive": True, "max": 45},
]


def field(**extra) -> dict:
    data = {"key": "sets", "label": "Excluded sets", "type": "record_list", "default": [], "columns": COLUMNS}
    data.update(extra)
    return data


def spec(*fields, version: int = 2) -> ParamSpec:
    return ParamSpec.from_dict({"version": version, "fields": list(fields) or [field()]})


def refusal(*fields, version: int = 2) -> str:
    with pytest.raises(ParamsError) as caught:
        spec(*fields, version=version)
    return str(caught.value)


def check(value):
    return spec().field("sets").check(value)


def check_refusal(value) -> str:
    with pytest.raises(ParamsError) as caught:
        check(value)
    return str(caught.value)


# -- the declaration --------------------------------------------------------------- #


def test_a_declaration_is_read_and_written_back() -> None:
    item = spec().field("sets")
    assert item.type == "record_list" and [c.key for c in item.columns] == ["id", "dip", "dipdir", "tol"]
    dipdir = item.columns[2]
    assert (dipdir.type, dipdir.min, dipdir.max, dipdir.max_exclusive, dipdir.optional) == ("float", 0, 360, True, False)
    assert item.columns[0].optional and item.columns[3].min_exclusive
    assert item.to_dict()["columns"] == COLUMNS
    assert ParamSpec.from_dict(spec().to_dict()) == spec()                  # a round trip
    assert "record_list" in REQUIRABLE_TYPES


def test_the_type_needs_schema_v2() -> None:
    message = refusal(field(), version=1)
    assert 'need "version": 2' in message and "record_list" in message and "'sets'" in message


@pytest.mark.parametrize("columns, fragments", [
    (None, ["field 'sets'", "type 'record_list' needs a non-empty 'columns' list"]),
    ([], ["needs a non-empty 'columns' list"]),
    ("id dip", ["needs a non-empty 'columns' list"]),
    (["id"], ["columns[0] must be an object"]),
    ([{"key": "a", "label": "A", "type": "float", "unit": "deg"}], ["columns[0]: unknown key(s) unit"]),
    ([{"label": "A", "type": "float"}], ["columns[0]: 'key' must be a non-empty string"]),
    ([{"key": " ", "label": "A", "type": "float"}], ["columns[0]: 'key' must be a non-empty string"]),
    ([{"key": "a", "type": "float"}], ["columns[0] ('a'): 'label' must be a non-empty string"]),
    ([{"key": "a", "label": "", "type": "float"}], ["'label' must be a non-empty string"]),
    ([{"key": "a", "label": "A", "type": "str"}], ["columns[0] ('a'): type 'str' is not a column type (int or float)"]),
    ([{"key": "a", "label": "A"}], ["type None is not a column type"]),
    ([{"key": "a", "label": "A", "type": "float"}, {"key": "a", "label": "B", "type": "int"}],
     ["columns[1]: duplicate column key 'a'"]),
    ([{"key": "a", "label": "A", "type": "float", "min": "0"}], ["'min' must be a finite number, got '0'"]),
    ([{"key": "a", "label": "A", "type": "float", "max": True}], ["'max' must be a finite number, got True"]),
    ([{"key": "a", "label": "A", "type": "float", "max": float("inf")}], ["'max' must be a finite number"]),
    ([{"key": "a", "label": "A", "type": "float", "min": 5, "max": 1}], ["min (5) and max (1) leave no number"]),
    ([{"key": "a", "label": "A", "type": "float", "min": 5, "max": 5, "max_exclusive": True}],
     ["min (5) and max (5) leave no number"]),
    ([{"key": "a", "label": "A", "type": "float", "max_exclusive": True}],
     ["'max_exclusive' makes 'max' exclusive - it needs a 'max'"]),
    ([{"key": "a", "label": "A", "type": "float", "min": 0, "min_exclusive": "yes"}],
     ["'min_exclusive' must be true or false, got 'yes'"]),
    ([{"key": "a", "label": "A", "type": "float", "optional": 1}], ["'optional' must be true or false, got 1"]),
])
def test_a_bad_declaration_is_a_clear_error(columns, fragments) -> None:
    data = field()
    if columns is None:
        data.pop("columns")
    else:
        data["columns"] = columns
    message = refusal(data)
    for fragment in fragments:
        assert fragment in message, message


def test_columns_belong_to_record_list_only_and_its_bounds_to_the_columns() -> None:
    assert "'columns' is only allowed for type 'record_list'" in refusal(
        {"key": "x", "label": "X", "type": "xyz_list", "default": [], "columns": COLUMNS})
    assert "'min'/'max' are only allowed" in refusal(field(min=0))


def test_a_minimal_equal_bound_is_one_number() -> None:
    column = RecordColumn.from_dict({"key": "a", "label": "A", "type": "int", "min": 3, "max": 3}, where="c")
    assert column.problem(3) is None and column.problem(4) is not None


# -- the check ------------------------------------------------------------------------- #


def test_good_rows_come_back_in_column_order_and_type() -> None:
    rows = check([{"tol": 10, "dipdir": 135, "dip": 62, "id": 3}, {"dip": 0, "dipdir": 359.5, "tol": 0.5}])
    assert rows == [{"id": 3, "dip": 62.0, "dipdir": 135.0, "tol": 10.0},     # a float column accepts 1
                    {"dip": 0.0, "dipdir": 359.5, "tol": 0.5}]                # an optional cell: absent
    assert [list(row) for row in rows] == [["id", "dip", "dipdir", "tol"], ["dip", "dipdir", "tol"]]
    assert isinstance(rows[0]["id"], int) and isinstance(rows[0]["dip"], float)
    assert check([]) == []                                                   # the empty list is a value


GOOD = {"dip": 10, "dipdir": 20, "tol": 5}


@pytest.mark.parametrize("value, message", [
    ("abc", "Excluded sets: expected a list of rows (one object per row), got 'abc'"),
    ({"dip": 1}, "Excluded sets: expected a list of rows (one object per row), got {'dip': 1}"),
    (12, "Excluded sets: expected a list of rows (one object per row), got 12"),
    ([GOOD, [1, 2, 3]], "Excluded sets: row 2 must be an object of column values, got [1, 2, 3]"),
    ([{**GOOD, "unit": 1}], "Excluded sets: row 1 has unknown column(s) 'unit' - the columns are id, dip, dipdir, tol"),
    ([GOOD, {"dipdir": 1, "tol": 1}], "Excluded sets: row 2, Dip: missing - every row needs it"),
    ([{**GOOD, "id": None}], "Excluded sets: row 1, Set: leave it out of the row when it is empty (null is not a number)"),
    ([{**GOOD, "dip": None}], "Excluded sets: row 1, Dip: expected a number, got None"),
    ([{**GOOD, "id": 1.5}], "Excluded sets: row 1, Set: expected a whole number, got 1.5"),
    ([{**GOOD, "id": 2.0}], "Excluded sets: row 1, Set: expected a whole number, got 2.0"),
    ([{**GOOD, "id": True}], "Excluded sets: row 1, Set: expected a whole number, got True"),
    ([{**GOOD, "dip": "62"}], "Excluded sets: row 1, Dip: expected a number, got '62'"),
    ([{**GOOD, "dip": float("nan")}], "Excluded sets: row 1, Dip: expected a finite number, got nan"),
    ([{**GOOD, "id": -1}], "Excluded sets: row 1, Set: -1 is below the minimum 0"),
    ([GOOD, GOOD, {**GOOD, "dip": 95}], "Excluded sets: row 3, Dip: 95 is above the maximum 90"),
    ([{**GOOD, "dipdir": 360}], "Excluded sets: row 1, Dip direction: 360 is not below the maximum 360 (exclusive)"),
    ([{**GOOD, "tol": 0}], "Excluded sets: row 1, Tolerance: 0 is not above the minimum 0 (exclusive)"),
])
def test_every_refusal_names_the_field_the_row_and_the_column(value, message) -> None:
    assert check_refusal(value) == message


def test_a_default_is_checked_like_any_value() -> None:
    message = refusal(field(default=[{"dip": 100, "dipdir": 1, "tol": 1}]))
    assert "invalid default" in message and "row 1, Dip: 100 is above the maximum 90" in message
    assert spec(field(default=[{"dip": 1, "dipdir": 1, "tol": 1}])).field("sets").default == \
        [{"dip": 1, "dipdir": 1, "tol": 1}]


def test_the_cell_parser_feeds_the_check() -> None:
    """What the widget makes of the text the operator types."""
    ident, dip = spec().field("sets").columns[:2]
    assert ident.parse(" 3 ") == 3 and isinstance(ident.parse("3"), int)
    assert ident.parse("1.5") == 1.5 and ident.problem(ident.parse("1.5")) == "expected a whole number, got 1.5"
    assert dip.parse("62") == 62.0 and isinstance(dip.parse("62"), float)
    assert dip.parse("") is None and dip.parse("  ") is None
    assert dip.parse("6,2") == "6,2" and dip.problem("6,2") == "expected a number, got '6,2'"
    assert dip.bounds_text() == "a number at least 0 and at most 90"
    assert ident.bounds_text() == "a whole number at least 0; may stay empty"
    assert spec().field("sets").columns[2].bounds_text() == "a number at least 0 and below 360"


# -- A13, presets, the remembered form -------------------------------------------------- #


@pytest.mark.parametrize("required", [True, "confirm"])
def test_a_record_list_can_be_required_and_its_empty_is_the_empty_list(required) -> None:
    item = spec(field(required=required)).field("sets")
    assert item.required == required
    assert item.is_empty([]) and not item.is_empty([{"dip": 1, "dipdir": 1, "tol": 1}])
    wanted = spec(field(required=required))
    assert [f.key for f in wanted.empty_required({"sets": []}, confirm=required == "confirm")] == ["sets"]
    assert wanted.empty_required({"sets": [GOOD]}, confirm=required == "confirm") == ()


def write(folder: Path, name: str, data) -> Path:
    path = folder / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_a_preset_is_checked_row_by_row_with_the_same_check(tmp_path: Path) -> None:
    params = load_params(write(tmp_path, "params.json", {"version": 2, "fields": [field()]}))
    good = {"schema": 1, "default": "a", "presets": {"a": {"label": "A", "values": {"sets": [GOOD]}}}}
    presets = load_presets(write(tmp_path, "presets.json", good), params)
    assert presets.get("a").values == {"sets": [{"dip": 10.0, "dipdir": 20.0, "tol": 5.0}]}
    bad = {"schema": 1, "default": "a", "presets": {"a": {"label": "A", "values": {"sets": [GOOD, {"dip": 91,
                                                                                                  "dipdir": 1, "tol": 1}]}}}}
    with pytest.raises(PresetsError) as caught:
        load_presets(write(tmp_path, "bad.json", bad), params)
    assert "key 'sets': Excluded sets: row 2, Dip: 91 is above the maximum 90" in str(caught.value)


def test_the_remembered_form_keeps_good_rows_and_drops_a_bad_value() -> None:
    rows = [{"id": 2, "dip": 62.0, "dipdir": 135.0, "tol": 10.0}]
    assert restore_values(spec(), {"sets": rows}) == ({"sets": rows}, 0)
    assert restore_values(spec(), {"sets": [{"dip": "x"}]}) == ({"sets": []}, 1)     # falls back, counted


# -- review fixes -------------------------------------------------------------------- #


def test_a_number_too_large_for_a_float_is_a_named_refusal() -> None:
    """Review CORE-2: math.isfinite(10 ** 400) raises OverflowError - from a
    pasted cell, a preset, a bound or a default alike."""
    huge = 10 ** 400
    assert check_refusal([{**GOOD, "id": huge}]) == "Excluded sets: row 1, Set: the number is too large"
    assert check_refusal([{**GOOD, "dip": huge}]) == "Excluded sets: row 1, Dip: the number is too large"
    assert "'max' must be a finite number" in refusal(field(columns=[{"key": "a", "label": "A", "type": "int",
                                                                      "max": huge}]))
