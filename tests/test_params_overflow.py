"""V8 item 6 (2026-11-25): a float, int or xyz-list field given a number a
float cannot hold - an absurdly long integer - gets the same named refusal
as the A10 types ("the number is too large") instead of an OverflowError.
Overflow only (Mohammad, 2026-11-25): NaN, infinity and the spin boxes'
range are as before."""

from __future__ import annotations

import math

import pytest

from lithocloud.core import ParamsError, ParamSpec, parse_presets, restore_values
from lithocloud.ui.param_form import ParamForm

BIG = 10 ** 400

SPEC = ParamSpec.from_dict({
    "version": 2,
    "fields": [
        {"key": "f", "label": "F", "type": "float", "default": 1.0},
        {"key": "fb", "label": "FB", "type": "float", "default": 1.0, "min": 0, "max": 10},
        {"key": "i", "label": "I", "type": "int", "default": 1},
        {"key": "ib", "label": "IB", "type": "int", "default": 1, "min": 0, "max": 10},
        {"key": "x", "label": "X", "type": "xyz_list", "default": []},
        {"key": "ix", "label": "IX", "type": "indexed_xyz_list", "default": []},
    ],
})


@pytest.mark.parametrize(
    "key, value, message",
    [
        ("f", BIG, "f: the number is too large"),
        ("f", -BIG, "f: the number is too large"),
        ("fb", BIG, "fb: the number is too large"),
        ("i", BIG, "i: the number is too large"),
        ("ib", BIG, "ib: the number is too large"),
        ("x", [[0.0, 1.0, 2.0], [1, BIG, 2]], "x: row 1: the number is too large"),
        ("ix", [[0, 1, 2, BIG]], "ix: row 0: the number is too large"),
    ],
)
def test_a_number_a_float_cannot_hold_is_refused_by_name(key: str, value, message: str) -> None:
    with pytest.raises(ParamsError) as info:
        SPEC.field(key).check(value)
    assert str(info.value) == message


def test_the_message_is_short() -> None:
    with pytest.raises(ParamsError) as info:
        SPEC.field("ib").check(BIG)
    assert len(str(info.value)) < 40                                  # not the 401 digits


@pytest.mark.parametrize(
    "key, value, expected",
    [
        ("f", 2, 2.0),
        ("f", 10 ** 300, 1e300),
        ("i", 10 ** 300, 10 ** 300),                                  # a float holds it: as before
        ("fb", 10, 10.0),
        ("x", [[1, 2, 3]], [[1.0, 2.0, 3.0]]),
    ],
)
def test_numbers_a_float_holds_are_as_before(key: str, value, expected) -> None:
    out = SPEC.field(key).check(value)
    assert out == expected and type(out) is type(expected)


def test_bounds_still_come_with_their_own_message() -> None:
    with pytest.raises(ParamsError, match=r"^fb: 11.0 is above the maximum 10$"):
        SPEC.field("fb").check(11)
    with pytest.raises(ParamsError, match=r"^ib: -1 is below the minimum 0$"):
        SPEC.field("ib").check(-1)


def test_nan_and_infinity_are_as_before() -> None:
    """Not part of item 6 (Mohammad, 2026-11-25): reported, unchanged."""
    assert math.isnan(SPEC.field("f").check(float("nan")))
    assert SPEC.field("f").check(float("inf")) == float("inf")
    with pytest.raises(ParamsError, match=r"x: row 0 must hold finite numbers, got \[nan, 1, 2\]"):
        SPEC.field("x").check([[float("nan"), 1, 2]])


def test_validate_presets_and_the_remembered_form_refuse_it_by_name() -> None:
    with pytest.raises(ParamsError, match="^f: the number is too large$"):
        SPEC.validate({"f": BIG})
    from lithocloud.core import PresetsError
    with pytest.raises(PresetsError, match="preset 'p': key 'f': f: the number is too large"):
        parse_presets({"schema": 1, "default": "p", "presets": {"p": {"label": "P", "values": {"f": BIG}}}}, SPEC)
    values, dropped = restore_values(SPEC, {"f": BIG, "x": [[BIG, 0, 0]], "i": 4})
    assert dropped == 2 and values["f"] == 1.0 and values["x"] == [] and values["i"] == 4


def test_the_form_refuses_it_by_name(qtbot) -> None:
    form = ParamForm(SPEC)
    qtbot.addWidget(form)
    with pytest.raises(ParamsError, match="^i: the number is too large$"):
        form.set_values({"i": BIG})
    assert form.values()["i"] == 1
