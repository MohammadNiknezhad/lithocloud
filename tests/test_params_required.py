"""Amendment A13 (2026-11-24): 'required' and 'required_note' in a params
file - accepted where a field can be empty, refused elsewhere with a clear
error; never part of a value."""

from __future__ import annotations

import pytest

from lithocloud.core import REQUIRABLE_TYPES, ParamsError, ParamSpec
from lithocloud.core.params import ParamField

DEFAULTS = {
    "str": "", "edge_list": [], "xyz_list": [], "indexed_xyz_list": [], "record_list": [], "number_tuple": None,
    "float": 0.0, "int": 0, "bool": False,
}
#: what a type needs besides its default (A10: a record_list declares its columns)
EXTRA = {"record_list": {"columns": [{"key": "a", "label": "A", "type": "float"}]},
         "number_tuple": {"count": 2, "labels": ["A", "B"]}}


def field(**extra) -> dict:
    data = {"key": "k", "label": "K", "type": "str", "default": ""}
    data.update(extra)
    return data


def spec(*fields, version: int = 2) -> ParamSpec:
    return ParamSpec.from_dict({"version": version, "fields": list(fields)})


def refusal(*fields, version: int = 2) -> str:
    with pytest.raises(ParamsError) as caught:
        spec(*fields, version=version)
    return str(caught.value)


def test_the_requirable_types() -> None:
    assert REQUIRABLE_TYPES == ("str", "edge_list", "xyz_list", "indexed_xyz_list", "record_list", "number_tuple")


@pytest.mark.parametrize("ftype", REQUIRABLE_TYPES)
@pytest.mark.parametrize("required", [True, "confirm"])
def test_required_is_accepted_where_a_field_can_be_empty(ftype: str, required) -> None:
    item = spec(field(type=ftype, default=DEFAULTS[ftype], required=required, **EXTRA.get(ftype, {}))).field("k")
    assert item.required == required
    assert item.must_fill is (required is True) and item.should_fill is (required == "confirm")


@pytest.mark.parametrize("ftype, extra", [
    ("bool", {"default": False}),
    ("choice", {"default": "a", "choices": ["a", "b"]}),
    ("float", {"default": 0.0}),
    ("int", {"default": 0}),
])
def test_required_is_refused_where_the_widget_always_holds_a_value(ftype: str, extra: dict) -> None:
    message = refusal(field(type=ftype, required=True, **extra))
    assert "field 'k': 'required' is not allowed on a {0} field".format(ftype) in message
    assert "always holds a value" in message
    assert "str, edge_list, xyz_list, indexed_xyz_list" in message


@pytest.mark.parametrize("value", [1, 0, "yes", "true", None, ["confirm"]])
def test_required_must_be_true_false_or_confirm(value) -> None:
    message = refusal(field(required=value))
    assert "field 'k': 'required' must be true, false or \"confirm\", got {0!r}".format(value) in message


def test_required_false_is_the_same_as_absent() -> None:
    item = spec(field(required=False)).field("k")
    assert item.required is False and not item.must_fill and not item.should_fill
    assert "required" not in item.to_dict()


def test_a_note_goes_with_confirm_only() -> None:
    item = spec(field(required="confirm", required_note="  Sets the run's label.  ")).field("k")
    assert item.required_note == "Sets the run's label."
    assert "'required_note' goes with \"required\": \"confirm\" only" in refusal(
        field(required=True, required_note="x")
    )
    assert "'required_note' goes with" in refusal(field(required_note="x"))


@pytest.mark.parametrize("note", ["", "   ", 5, ["a"]])
def test_a_note_must_be_a_sentence(note) -> None:
    assert "'required_note' must be a non-empty sentence" in refusal(
        field(required="confirm", required_note=note)
    )


def test_the_keys_need_schema_version_2() -> None:
    message = refusal(field(required=True), version=1)
    assert "need \"version\": 2" in message and "required" in message


def test_to_dict_round_trips() -> None:
    item = spec(field(required="confirm", required_note="Why.")).field("k")
    assert item.to_dict()["required"] == "confirm" and item.to_dict()["required_note"] == "Why."
    assert ParamField.from_dict(item.to_dict()) == item


@pytest.mark.parametrize("ftype, empty, filled", [
    ("str", ["", "   ", "\t\n"], ["x", " x "]),
    ("edge_list", [[]], [[[0, 1]]]),
    ("xyz_list", [[]], [[[1.0, 2.0, 3.0]]]),
    ("indexed_xyz_list", [[]], [[[0, 1.0, 2.0, 3.0]]]),
])
def test_empty_is_the_fields_own_empty_value(ftype: str, empty: list, filled: list) -> None:
    item = spec(field(type=ftype, default=DEFAULTS[ftype], required=True)).field("k")
    assert all(item.is_empty(value) for value in empty)
    assert not any(item.is_empty(value) for value in filled)


def test_empty_required_skips_hidden_and_filled_fields() -> None:
    params = spec(
        {"key": "mode", "type": "choice", "default": "a", "choices": ["a", "b"]},
        field(key="must", required=True),
        field(key="should", required="confirm"),
        field(key="hidden", required=True, visible_when={"field": "mode", "in": ["b"]}),
        field(key="filled", required=True, default="x"),
    )
    values = params.defaults()
    assert [f.key for f in params.empty_required(values)] == ["must"]
    assert [f.key for f in params.empty_required(values, confirm=True)] == ["should"]
    values["mode"] = "b"
    assert [f.key for f in params.empty_required(values)] == ["must", "hidden"]


def test_a_hidden_chain_is_never_required() -> None:
    params = spec(
        {"key": "a", "type": "bool", "default": False},
        {"key": "b", "type": "bool", "default": True, "visible_when": {"field": "a", "in": [True]}},
        field(key="c", required=True, visible_when={"field": "b", "in": [True]}),
    )
    assert params.empty_required(params.defaults()) == ()              # a hides b hides c
    assert [f.key for f in params.empty_required({**params.defaults(), "a": True})] == ["c"]


def test_required_is_never_part_of_a_value() -> None:
    params = spec(field(required=True))
    assert params.validate({"k": ""}) == {"k": ""}                      # empty is a valid value
