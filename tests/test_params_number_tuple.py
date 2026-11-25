"""Amendment A10 (2026-11-25): the ``number_tuple`` field type in a params file.

The declaration (``count`` 2 or 3, ``labels``, ``min`` / ``max`` for every box
or per box, ``browse``), its schema errors, the check - null while every box
is empty, a partial tuple refused naming the empty boxes, each number inside
its box's bounds -, the default, A13 (null is the field's empty), presets and
the remembered form.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lithocloud.core import REQUIRABLE_TYPES, ParamsError, ParamSpec, load_params
from lithocloud.core.form_state import restore_values
from lithocloud.core.presets import PresetsError, load_presets


def field(**extra) -> dict:
    data = {"key": "ref", "label": "Reference point", "type": "number_tuple", "default": None,
            "count": 3, "labels": ["E", "N", "Z"]}
    data.update(extra)
    return data


def spec(*fields, version: int = 2) -> ParamSpec:
    return ParamSpec.from_dict({"version": version, "fields": list(fields) or [field()]})


def refusal(*fields, version: int = 2) -> str:
    with pytest.raises(ParamsError) as caught:
        spec(*fields, version=version)
    return str(caught.value)


def checked(value, **extra):
    return spec(field(**extra)).field("ref").check(value)


def check_refusal(value, **extra) -> str:
    with pytest.raises(ParamsError) as caught:
        checked(value, **extra)
    return str(caught.value)


# -- the declaration --------------------------------------------------------------- #


def test_a_declaration_is_read_and_written_back() -> None:
    item = spec(field(min=-1e7, max=[1e7, 1e7, 9000], browse=True)).field("ref")
    assert (item.count, item.labels, item.browse) == (3, ("E", "N", "Z"), True)
    assert item.min == (-1e7, -1e7, -1e7) and item.max == (1e7, 1e7, 9000)    # one value for every box, or a list
    assert item.to_dict() == {"key": "ref", "label": "Reference point", "type": "number_tuple", "default": None,
                              "count": 3, "labels": ["E", "N", "Z"], "min": [-1e7, -1e7, -1e7],
                              "max": [1e7, 1e7, 9000], "browse": True}
    assert ParamSpec.from_dict(spec(field(min=0)).to_dict()) == spec(field(min=0))
    two = spec(field(count=2, labels=["Dip", "Dip direction"], default=[70, 200])).field("ref")
    assert two.count == 2 and two.default == [70, 200] and not two.browse
    assert "number_tuple" in REQUIRABLE_TYPES


def test_the_type_needs_schema_v2() -> None:
    message = refusal(field(), version=1)
    assert 'need "version": 2' in message and "number_tuple" in message


@pytest.mark.parametrize("extra, fragment", [
    ({"count": 1}, "field 'ref': 'count' must be 2 or 3 (the number of boxes), got 1"),
    ({"count": 4, "labels": ["a", "b", "c", "d"]}, "'count' must be 2 or 3 (the number of boxes), got 4"),
    ({"count": "3"}, "'count' must be 2 or 3 (the number of boxes), got '3'"),
    ({"count": True}, "'count' must be 2 or 3 (the number of boxes), got True"),
    ({"count": None}, "'count' must be 2 or 3"),
    ({"labels": ["E", "N"]}, "'labels' must list 3 non-empty labels, one per box, got ['E', 'N']"),
    ({"labels": None}, "'labels' must list 3 non-empty labels"),
    ({"labels": "E N Z"}, "'labels' must list 3 non-empty labels"),
    ({"labels": ["E", "", "Z"]}, "'labels' must list 3 non-empty labels"),
    ({"labels": ["E", 2, "Z"]}, "'labels' must list 3 non-empty labels"),
    ({"min": "0"}, "'min' must be a number (for every box) or a list of 3 numbers (one per box), got '0'"),
    ({"max": True}, "'max' must be a number (for every box) or a list of 3 numbers"),
    ({"min": float("nan")}, "'min' must be a number"),
    ({"min": [0, 0]}, "'min' must be a number (for every box) or a list of 3 numbers (one per box), got [0, 0]"),
    ({"max": [1, "2", 3]}, "'max' must be a number (for every box) or a list of 3 numbers"),
    ({"max": [1, None, 3]}, "'max' must be a number (for every box) or a list of 3 numbers"),
    ({"min": [0, 5, 0], "max": 4}, "box 2: min (5) is greater than max (4)"),
    ({"browse": "yes"}, "'browse' must be true or false, got 'yes'"),
])
def test_a_bad_declaration_is_a_clear_error(extra: dict, fragment: str) -> None:
    assert fragment in refusal(field(**extra))                       # a None stands for a key left out


def test_a_missing_count_or_labels_is_named() -> None:
    no_count, no_labels = field(), field()
    del no_count["count"], no_labels["labels"]
    assert "'count' must be 2 or 3 (the number of boxes), got None" in refusal(no_count)
    assert "'labels' must list 3 non-empty labels, one per box, got None" in refusal(no_labels)


def test_its_keys_belong_to_number_tuple_only() -> None:
    for name, value in (("count", 3), ("labels", ["a", "b"]), ("browse", True)):
        message = refusal({"key": "x", "label": "X", "type": "str", "default": "", name: value})
        assert "{0!r} is only allowed for type 'number_tuple'".format(name) in message
    # the wording of before A10 stays the start of the message (tests elsewhere match it)
    assert "'min'/'max' are only allowed for 'float' and 'int' (and, per box, for 'number_tuple')" in refusal(
        {"key": "x", "label": "X", "type": "str", "default": "", "min": 0})


# -- the check ------------------------------------------------------------------------- #


def test_good_values() -> None:
    assert checked(None) is None                                              # every box empty
    assert checked([None, None, None]) is None
    assert checked([607760, 5047840.5, -10]) == [607760.0, 5047840.5, -10.0]
    assert all(isinstance(number, float) for number in checked([1, 2, 3]))
    assert checked([0, 90, 45], min=0, max=[90, 90, 45]) == [0.0, 90.0, 45.0]   # bounds are inclusive


@pytest.mark.parametrize("value, extra, message", [
    ([1, None, None], {}, "Reference point: fill all 3 boxes (E, N, Z) or none - N and Z are empty"),
    ([None, 2, 3], {}, "Reference point: fill all 3 boxes (E, N, Z) or none - E is empty"),
    ([1, 2], {}, "Reference point: expected 3 numbers (E, N, Z) or null, got [1, 2]"),
    ("1 2 3", {}, "Reference point: expected 3 numbers (E, N, Z) or null, got '1 2 3'"),
    (7, {}, "Reference point: expected 3 numbers (E, N, Z) or null, got 7"),
    ([1, "x", 3], {}, "Reference point: N: expected a number, got 'x'"),
    ([1, 2, True], {}, "Reference point: Z: expected a number, got True"),
    ([float("inf"), 2, 3], {}, "Reference point: E: expected a finite number, got inf"),
    ([-1, 2, 3], {"min": 0}, "Reference point: E: -1.0 is below the minimum 0"),
    ([1, 2, 9001], {"max": [1e7, 1e7, 9000]}, "Reference point: Z: 9001.0 is above the maximum 9000"),
])
def test_every_refusal_names_the_field_and_the_box(value, extra: dict, message: str) -> None:
    assert check_refusal(value, **extra) == message


def test_a_default_is_checked_like_any_value() -> None:
    assert "invalid default - Reference point: fill all 3 boxes (E, N, Z) or none - Z is empty" in refusal(
        field(default=[1, 2, None]))
    assert "invalid default" in refusal(field(default=[1, 2, 3], max=2))
    assert spec(field(default=[1, 2, 3])).field("ref").default == [1, 2, 3]


# -- A13, presets, the remembered form ---------------------------------------------- #


@pytest.mark.parametrize("required", [True, "confirm"])
def test_a_tuple_can_be_required_and_its_empty_is_null(required) -> None:
    item = spec(field(required=required)).field("ref")
    assert item.required == required
    assert item.is_empty(None) and item.is_empty([None, None, None])
    assert not item.is_empty([0, 0, 0]) and not item.is_empty([1, None, None])   # partial: refused, not empty
    wanted = spec(field(required=required))
    confirm = required == "confirm"
    assert [f.key for f in wanted.empty_required({"ref": None}, confirm=confirm)] == ["ref"]
    assert wanted.empty_required({"ref": [1.0, 2.0, 3.0]}, confirm=confirm) == ()


def write(folder: Path, name: str, data) -> Path:
    path = folder / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_a_preset_is_checked_with_the_same_check(tmp_path: Path) -> None:
    params = load_params(write(tmp_path, "params.json", {"version": 2, "fields": [field()]}))
    good = {"schema": 1, "default": "a", "presets": {"a": {"label": "A", "values": {"ref": [1, 2, 3]}}}}
    assert load_presets(write(tmp_path, "good.json", good), params).get("a").values == {"ref": [1.0, 2.0, 3.0]}
    bad = {"schema": 1, "default": "a", "presets": {"a": {"label": "A", "values": {"ref": [1, 2, None]}}}}
    with pytest.raises(PresetsError) as caught:
        load_presets(write(tmp_path, "bad.json", bad), params)
    assert "key 'ref': Reference point: fill all 3 boxes (E, N, Z) or none - Z is empty" in str(caught.value)


def test_the_remembered_form_keeps_a_tuple_and_drops_a_partial_one() -> None:
    assert restore_values(spec(), {"ref": [1.0, 2.0, 3.0]}) == ({"ref": [1.0, 2.0, 3.0]}, 0)
    assert restore_values(spec(), {"ref": None}) == ({"ref": None}, 0)
    assert restore_values(spec(), {"ref": [1.0, None, None]}) == ({"ref": None}, 1)


# -- review fixes -------------------------------------------------------------------- #


def test_a_count_must_be_a_whole_number() -> None:
    """Review CORE-3: 2.0 == 2 in Python, and (bound,) * 2.0 raised TypeError."""
    assert "'count' must be 2 or 3 (the number of boxes), got 2.0" in refusal(
        field(count=2.0, labels=["a", "b"], min=0))


def test_a_number_too_large_for_a_float_is_a_named_refusal() -> None:
    """Review CORE-2: math.isfinite(10 ** 400) raises OverflowError."""
    huge = 10 ** 400
    assert check_refusal([huge, 1, 2]) == "Reference point: E: the number is too large"
    assert "'min' must be a number (for every box)" in refusal(field(min=huge))
