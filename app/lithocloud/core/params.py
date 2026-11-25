"""The per-action params JSON: what the shell turns into a form.

One file per action, referenced from ``engine.yaml`` by ``actions[].params``.
It lists the engine's parameters **in the order they should appear in the
form**, with the information a widget needs::

    {
      "version": 1,
      "fields": [
        {"key": "voxel_size", "label": "Voxel size (m)", "type": "float",
         "default": 0.05, "min": 0.001, "max": 5.0,
         "help": "Edge length of the subsampling voxel."}
      ]
    }

A bare JSON array of field objects is also accepted, so a hand-written file can
skip the wrapper. :func:`dump_params` always writes the versioned form.

Field types: ``float``, ``int``, ``str``, ``bool``, ``choice`` (v1), plus
``edge_list``, ``xyz_list``, ``indexed_xyz_list`` and (amendment A10, schema
v2) ``record_list`` and ``number_tuple`` - see :data:`FIELD_TYPES`.

Rule 2 of CLAUDE.md applies to these files: a ``default``, ``min`` or ``max``
is part of an engine's numeric behaviour and may not be changed without
Mohammad's explicit confirmation.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Mapping, Sequence, Union

from ._util import atomic_write_json, read_json

__all__ = [
    "FIELD_TYPES",
    "PARAMS_SCHEMA_VERSION",
    "PRESET_FIELD_KEY",
    "REQUIRABLE_TYPES",
    "REQUIRED_CONFIRM",
    "SUPPORTED_PARAMS_VERSIONS",
    "VIRTUAL_FIELDS",
    "ParamField",
    "ParamSpec",
    "ParamsError",
    "RecordColumn",
    "VisibleWhen",
    "dump_params",
    "load_params",
]

#: v1 is the flat schema. v2 (amendment A2, 2026-09-19) adds three optional
#: field keys - ``group``, ``collapsed``, ``visible_when`` - and is what
#: :func:`dump_params` writes. A file must declare version 2 to use them, so an
#: older studio can never silently ignore the grouping.
PARAMS_SCHEMA_VERSION = 2
SUPPORTED_PARAMS_VERSIONS = (1, 2)
#: ``choice_labels`` (2026-09-24, ricp 0.5.0 coarse selectors) is a v2 key too:
#: display text per choice, while the saved value stays the engine's own.
#: ``required`` / ``required_note`` (amendment A13, 2026-11-24) as well.
_V2_KEYS = ("group", "collapsed", "visible_when", "choice_labels", "required", "required_note")

#: Closed list of widget types. v1: float, int, str, bool, choice.
#: ``edge_list`` (2026-09-21, ricp projects): a list of ``[fixed, moving]``
#: scan-index pairs; the shell draws two spin-boxes + a table. Only the value
#: SHAPE is validated here - graph rules (range, connectivity) belong to the
#: engine adapter that knows how many scans there are.
#: ``xyz_list`` (2026-09-24, ricp scanner guide): repeatable ``[x, y, z]`` rows
#: of finite numbers. ``indexed_xyz_list``: ``[index, x, y, z]`` rows - a
#: non-negative whole index (a scan number) with at most one row per index.
#: As for edge_list, only the shape is checked here; what the numbers mean
#: (coordinate frame, index range) is the adapter's business.
FIELD_TYPES: tuple[str, ...] = (
    "float",
    "int",
    "str",
    "bool",
    "choice",
    "edge_list",
    "xyz_list",
    "indexed_xyz_list",
    "record_list",
    "number_tuple",
)

#: Amendment A10 (2026-11-25): ``record_list`` - rows of named numbers, one
#: object per row (``{"id": 3, "dip": 62.0}``), declared by ``columns`` (each
#: an int or float column with optional bounds; a column may be optional, and
#: an optional cell left empty is simply absent from its row). The empty list
#: is a valid value - the field's "empty" for A13.
#: ``number_tuple`` - two or three numbers in boxes of their own (``count``,
#: ``labels``, optional ``min`` / ``max`` - one number for every box or a list,
#: one per box - and ``browse``): a list of ``count`` numbers, or null while
#: every box is empty (its "empty" for A13); some boxes filled and others
#: empty is refused, naming the empty ones. Both types need schema v2.
_V2_TYPES: tuple[str, ...] = ("record_list", "number_tuple")
TUPLE_COUNTS: tuple[int, ...] = (2, 3)
#: what a record_list column may declare
_COLUMN_KEYS = frozenset({"key", "label", "type", "min", "max", "min_exclusive", "max_exclusive", "optional"})
COLUMN_TYPES: tuple[str, ...] = ("int", "float")

_NUMERIC = ("float", "int")

#: Amendment A13 (2026-11-24): the types whose value can be empty - text
#: after trimming, or a list with no row - and so may carry ``required``. A
#: number's spin box, a bool's tick and a choice's combo always hold a value.
REQUIRABLE_TYPES: tuple[str, ...] = (
    "str", "edge_list", "xyz_list", "indexed_xyz_list", "record_list", "number_tuple",
)
#: ``"required": "confirm"`` - the field should be filled: Run asks once.
REQUIRED_CONFIRM = "confirm"

#: Amendment A4 (2026-11-09): the current preset's NAME is a *virtual* field -
#: no widget, never part of values() - that ``visible_when`` may name as its
#: controller: ``{"visible_when": {"field": "preset", "in": ["legacy_aug2026"]}}``.
#: The shell supplies it when it evaluates visibility (``None`` for an action
#: without presets, so such rows stay hidden there). A params file of an action
#: WITH presets may not declare a real field by that name (``core.presets``
#: refuses it); a file that does declare one keeps the old meaning - a real
#: controller.
PRESET_FIELD_KEY = "preset"
VIRTUAL_FIELDS: tuple[str, ...] = (PRESET_FIELD_KEY,)

PathLike = Union[str, Path]


class ParamsError(ValueError):
    """A params file is invalid, or a value does not satisfy it."""


@dataclass(frozen=True)
class VisibleWhen:
    """``{"field": "<other key>", "in": [...]}`` - show a row only while the
    controlling field's current value is one of *values*."""

    field: str
    values: tuple[Any, ...]

    @classmethod
    def from_dict(cls, data: Any, *, where: str) -> "VisibleWhen":
        if not isinstance(data, Mapping):
            raise ParamsError(
                "{0}: 'visible_when' must be an object {{\"field\": ..., \"in\": [...]}}".format(
                    where
                )
            )
        unknown = set(data) - {"field", "in"}
        if unknown:
            raise ParamsError(
                "{0}: 'visible_when' has unknown key(s) {1}".format(
                    where, ", ".join(sorted(unknown))
                )
            )
        controller = data.get("field")
        if not isinstance(controller, str) or not controller:
            raise ParamsError("{0}: 'visible_when.field' must be a non-empty string".format(where))
        values = data.get("in")
        if not isinstance(values, Sequence) or isinstance(values, str) or not values:
            raise ParamsError("{0}: 'visible_when.in' must be a non-empty list".format(where))
        return cls(field=controller, values=tuple(values))

    def to_dict(self) -> dict[str, Any]:
        return {"field": self.field, "in": list(self.values)}


def _is_number(value: Any) -> bool:
    """An int or a float, never a bool."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_finite(value: Any) -> bool:
    """A number a float can hold: never NaN or infinite, and never an int too
    large for a float (math.isfinite would raise OverflowError on it -
    review CORE-2)."""
    if not _is_number(value):
        return False
    try:
        return math.isfinite(float(value))
    except OverflowError:
        return False


@dataclass(frozen=True)
class RecordColumn:
    """One column of a ``record_list`` field (amendment A10, 2026-11-25).

    ``min`` / ``max`` are inclusive bounds; ``min_exclusive`` / ``max_exclusive``
    (flags, Mohammad 2026-11-25) make them exclusive - each needs its bound.
    An ``optional`` column may be left empty: the row then has no such key."""

    key: str
    label: str
    type: str
    min: float | int | None = None
    max: float | int | None = None
    min_exclusive: bool = False
    max_exclusive: bool = False
    optional: bool = False

    @classmethod
    def from_dict(cls, data: Any, *, where: str) -> "RecordColumn":
        if not isinstance(data, Mapping):
            raise ParamsError(
                "{0} must be an object {{\"key\", \"label\", \"type\", ...}}, got {1!r}".format(where, data)
            )
        unknown = set(data) - _COLUMN_KEYS
        if unknown:
            raise ParamsError(
                "{0}: unknown key(s) {1} (a column has {2})".format(
                    where, ", ".join(sorted(map(str, unknown))), ", ".join(sorted(_COLUMN_KEYS))
                )
            )
        key = data.get("key")
        if not isinstance(key, str) or not key.strip():
            raise ParamsError("{0}: 'key' must be a non-empty string".format(where))
        where = "{0} ({1!r})".format(where, key)
        label = data.get("label")
        if not isinstance(label, str) or not label.strip():
            raise ParamsError("{0}: 'label' must be a non-empty string".format(where))
        ctype = data.get("type")
        if ctype not in COLUMN_TYPES:
            raise ParamsError(
                "{0}: type {1!r} is not a column type ({2})".format(where, ctype, " or ".join(COLUMN_TYPES))
            )
        bounds = {}
        for name in ("min", "max"):
            bound = data.get(name)
            if bound is not None and not _is_finite(bound):
                raise ParamsError("{0}: {1!r} must be a finite number, got {2!r}".format(where, name, bound))
            bounds[name] = bound
        flags = {}
        for name in ("min_exclusive", "max_exclusive", "optional"):
            flag = data.get(name, False)
            if not isinstance(flag, bool):
                raise ParamsError("{0}: {1!r} must be true or false, got {2!r}".format(where, name, flag))
            flags[name] = flag
        for name in ("min", "max"):
            if flags[name + "_exclusive"] and bounds[name] is None:
                raise ParamsError(
                    "{0}: '{1}_exclusive' makes {1!r} exclusive - it needs a {1!r}".format(where, name)
                )
        low, high = bounds["min"], bounds["max"]
        if low is not None and high is not None and (
            low > high or (low == high and (flags["min_exclusive"] or flags["max_exclusive"]))
        ):
            raise ParamsError("{0}: min ({1}) and max ({2}) leave no number".format(where, low, high))
        return cls(key=key, label=label, type=ctype, min=low, max=high, **flags)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"key": self.key, "label": self.label, "type": self.type}
        for name in ("min", "max"):
            if getattr(self, name) is not None:
                out[name] = getattr(self, name)
        for name in ("min_exclusive", "max_exclusive", "optional"):
            if getattr(self, name):
                out[name] = True
        return out

    def parse(self, text: str) -> Any:
        """A cell's text as the value it stands for: None when blank, a number
        when it reads as one (an int column keeps whole-number text as an int
        and anything else as a float, which the check refuses), else the text
        itself - the check names it. The widget uses this as the operator types."""
        text = text.strip()
        if not text:
            return None
        if self.type == "int":
            try:
                return int(text)
            except ValueError:
                pass
        try:
            return float(text)
        except ValueError:
            return text

    def problem(self, value: Any) -> str | None:
        """Why *value* cannot be this column's number, or None when it can."""
        whole = self.type == "int"
        if not _is_number(value) or (whole and not isinstance(value, int)):
            return "expected a {0}, got {1!r}".format("whole number" if whole else "number", value)
        if not _is_finite(value):
            return "expected a finite number, got {0!r}".format(value) if isinstance(value, float) else                 "the number is too large"
        if self.min is not None:
            if self.min_exclusive and not value > self.min:
                return "{0} is not above the minimum {1} (exclusive)".format(value, self.min)
            if not self.min_exclusive and value < self.min:
                return "{0} is below the minimum {1}".format(value, self.min)
        if self.max is not None:
            if self.max_exclusive and not value < self.max:
                return "{0} is not below the maximum {1} (exclusive)".format(value, self.max)
            if not self.max_exclusive and value > self.max:
                return "{0} is above the maximum {1}".format(value, self.max)
        return None

    def coerce(self, value: Any) -> Any:
        """A checked value in the column's type (a float column accepts 1 as 1.0)."""
        return int(value) if self.type == "int" else float(value)

    def bounds_text(self) -> str:
        """The bounds in words, for a tooltip: '' when there are none."""
        parts = []
        if self.min is not None:
            parts.append("{0} {1}".format("above" if self.min_exclusive else "at least", self.min))
        if self.max is not None:
            parts.append("{0} {1}".format("below" if self.max_exclusive else "at most", self.max))
        kind = "whole number" if self.type == "int" else "number"
        text = "a {0}{1}".format(kind, (" " + " and ".join(parts)) if parts else "")
        return text + ("; may stay empty" if self.optional else "")


@dataclass(frozen=True)
class ParamField:
    """One parameter: one row in the generated form."""

    key: str
    label: str
    type: str
    default: Any
    min: float | int | None = None
    max: float | int | None = None
    choices: tuple[Any, ...] | None = None
    help: str = ""
    #: schema v2 - section title; None = the first, untitled section.
    group: str | None = None
    #: schema v2 - on the first field of a titled group: render it collapsed.
    collapsed: bool = False
    #: schema v2 - conditional visibility; a display concern only.
    visible_when: VisibleWhen | None = None
    #: schema v2 - 'choice' only: the text shown for each choice, in the same
    #: order. Display only: the value saved and passed on is the choice itself.
    choice_labels: tuple[str, ...] | None = None
    #: schema v2, amendment A13 - False, True (must be filled: Run does not
    #: start while it is empty) or "confirm" (should be filled: Run asks once)
    required: bool | str = False
    #: schema v2, A13 - with "confirm" only: why the field is needed and when
    #: it may stay empty, one sentence from the engine
    required_note: str | None = None
    #: A10 - 'record_list' only: its columns, in display order
    columns: tuple[RecordColumn, ...] | None = None
    #: A10 - 'number_tuple' only: how many boxes (2 or 3) and their labels;
    #: its ``min`` / ``max`` are then tuples, one bound (or None) per box
    count: int | None = None
    labels: tuple[str, ...] | None = None
    #: A10 - 'number_tuple' only: a Browse button that reads the first
    #: numbers of a small text file
    browse: bool = False

    @property
    def uses_v2(self) -> bool:
        return (
            self.group is not None
            or self.collapsed
            or self.visible_when is not None
            or self.choice_labels is not None
            or bool(self.required)
            or self.required_note is not None
            or self.type in _V2_TYPES
        )

    @property
    def must_fill(self) -> bool:
        """``required: true`` - Run does not start while it is empty (A13)."""
        return self.required is True

    @property
    def should_fill(self) -> bool:
        """``required: "confirm"`` - Run asks once while it is empty (A13)."""
        return self.required == REQUIRED_CONFIRM

    def is_empty(self, value: Any) -> bool:
        """Whether *value* is this field's empty value: text that is blank
        after trimming, a list with no row (a record_list too), or a
        number_tuple's null. A type that cannot be empty never is (A13)."""
        if self.type == "str":
            return not isinstance(value, str) or not value.strip()
        if self.type == "number_tuple":            # null, or boxes that are all empty
            return value is None or (
                isinstance(value, Sequence) and not isinstance(value, str) and all(item is None for item in value)
            )
        if self.type in REQUIRABLE_TYPES:
            return not value
        return False

    def label_for(self, choice: Any) -> str:
        """The text a form shows for *choice* (its label, else ``str(choice)``)."""
        if self.choices is not None and self.choice_labels is not None and choice in self.choices:
            return self.choice_labels[self.choices.index(choice)]
        return str(choice)

    # -- construction ----------------------------------------------------- #

    @classmethod
    def from_dict(cls, data: Mapping[str, Any], *, where: str = "field") -> "ParamField":
        if not isinstance(data, Mapping):
            raise ParamsError(
                "{0}: must be an object, got {1}".format(where, type(data).__name__)
            )

        unknown = set(data) - {
            "key",
            "label",
            "type",
            "default",
            "min",
            "max",
            "choices",
            "help",
            "group",
            "collapsed",
            "visible_when",
            "choice_labels",
            "required",
            "required_note",
            "columns",
            "count",
            "labels",
            "browse",
        }
        if unknown:
            raise ParamsError(
                "{0}: unknown key(s) {1}".format(where, ", ".join(sorted(unknown)))
            )

        group = data.get("group")
        if group is not None and (not isinstance(group, str) or not group.strip()):
            raise ParamsError("{0}: 'group' must be a non-empty string".format(where))
        collapsed = data.get("collapsed", False)
        if not isinstance(collapsed, bool):
            raise ParamsError("{0}: 'collapsed' must be true or false".format(where))
        visible_when = (
            VisibleWhen.from_dict(data["visible_when"], where=where)
            if data.get("visible_when") is not None
            else None
        )

        for required in ("key", "type", "default"):
            if required not in data:
                raise ParamsError("{0}: missing {1!r}".format(where, required))

        key = data["key"]
        if not isinstance(key, str) or not key:
            raise ParamsError("{0}: 'key' must be a non-empty string".format(where))

        ftype = data["type"]
        if ftype not in FIELD_TYPES:
            raise ParamsError(
                "{0}: type {1!r} is not one of {2}".format(
                    where, ftype, ", ".join(FIELD_TYPES)
                )
            )

        choices = data.get("choices")
        if ftype == "choice":
            if not isinstance(choices, Sequence) or isinstance(choices, str) or not choices:
                raise ParamsError(
                    "{0}: type 'choice' needs a non-empty 'choices' list".format(where)
                )
            choices = tuple(choices)
            if len(set(map(repr, choices))) != len(choices):
                raise ParamsError("{0}: 'choices' contains duplicates".format(where))
        elif choices is not None:
            raise ParamsError(
                "{0}: 'choices' is only allowed for type 'choice'".format(where)
            )

        choice_labels = data.get("choice_labels")
        if choice_labels is not None:
            if ftype != "choice":
                raise ParamsError(
                    "{0}: 'choice_labels' is only allowed for type 'choice'".format(where)
                )
            if (
                not isinstance(choice_labels, Sequence)
                or isinstance(choice_labels, str)
                or any(not isinstance(text, str) or not text.strip() for text in choice_labels)
            ):
                raise ParamsError(
                    "{0}: 'choice_labels' must be a list of non-empty strings".format(where)
                )
            choice_labels = tuple(choice_labels)
            if len(choice_labels) != len(choices):
                raise ParamsError(
                    "{0}: 'choice_labels' has {1} entr(ies) for {2} choice(s) - one "
                    "label per choice, in the same order".format(
                        where, len(choice_labels), len(choices)
                    )
                )
            if len(set(choice_labels)) != len(choice_labels):
                raise ParamsError("{0}: 'choice_labels' contains duplicates".format(where))

        columns_data = data.get("columns")
        if ftype == "record_list":
            columns = _parse_columns(columns_data, where="{0}: field {1!r}".format(where, key))
        elif columns_data is not None:
            raise ParamsError("{0}: 'columns' is only allowed for type 'record_list'".format(where))
        else:
            columns = None

        count, labels, browse = None, None, False
        if ftype == "number_tuple":
            count, labels, browse = _parse_tuple_shape(data, where="{0}: field {1!r}".format(where, key))
        else:
            for name in ("count", "labels", "browse"):
                if name in data:
                    raise ParamsError("{0}: {1!r} is only allowed for type 'number_tuple'".format(where, name))

        low, high = data.get("min"), data.get("max")
        if ftype == "number_tuple":
            assert count is not None
            low, high = _parse_tuple_bounds(low, high, count, where="{0}: field {1!r}".format(where, key))
        else:
            if ftype not in _NUMERIC and (low is not None or high is not None):
                raise ParamsError(
                    "{0}: 'min'/'max' are only allowed for 'float' and 'int' (and, per box, for "
                    "'number_tuple')".format(where)
                )
            for name, bound in (("min", low), ("max", high)):
                if bound is not None and not isinstance(bound, (int, float)):
                    raise ParamsError("{0}: {1!r} must be a number".format(where, name))
                if isinstance(bound, bool):
                    raise ParamsError("{0}: {1!r} must be a number".format(where, name))
            if low is not None and high is not None and low > high:
                raise ParamsError("{0}: min ({1}) is greater than max ({2})".format(where, low, high))

        help_text = data.get("help", "")
        if not isinstance(help_text, str):
            raise ParamsError("{0}: 'help' must be a string".format(where))

        label = data.get("label", key)
        if not isinstance(label, str) or not label:
            raise ParamsError("{0}: 'label' must be a non-empty string".format(where))

        # A13: required / required_note
        required = data.get("required", False)
        if not (isinstance(required, bool) or required == REQUIRED_CONFIRM):
            raise ParamsError(
                "{0}: field {1!r}: 'required' must be true, false or \"confirm\", got "
                "{2!r}".format(where, key, required)
            )
        if required and ftype not in REQUIRABLE_TYPES:
            raise ParamsError(
                "{0}: field {1!r}: 'required' is not allowed on a {2} field - its widget "
                "always holds a value; it applies to {3}".format(
                    where, key, ftype, ", ".join(REQUIRABLE_TYPES)
                )
            )
        required_note = data.get("required_note")
        if required_note is not None:
            if required != REQUIRED_CONFIRM:
                raise ParamsError(
                    "{0}: field {1!r}: 'required_note' goes with \"required\": "
                    "\"confirm\" only - it is shown when Run asks".format(where, key)
                )
            if not isinstance(required_note, str) or not required_note.strip():
                raise ParamsError(
                    "{0}: field {1!r}: 'required_note' must be a non-empty sentence".format(
                        where, key
                    )
                )
            required_note = required_note.strip()

        field = cls(
            key=key,
            label=label,
            type=ftype,
            default=data["default"],
            min=low,
            max=high,
            choices=choices,
            help=help_text,
            group=group.strip() if group is not None else None,
            collapsed=collapsed,
            visible_when=visible_when,
            choice_labels=choice_labels,
            required=required,
            required_note=required_note,
            columns=columns,
            count=count,
            labels=labels,
            browse=browse,
        )
        # A default that its own field would reject is always a bug.
        try:
            field.check(field.default)
        except ParamsError as exc:
            raise ParamsError("{0}: invalid default - {1}".format(where, exc)) from None
        return field

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "key": self.key,
            "label": self.label,
            "type": self.type,
            "default": self.default,
        }
        if self.count is not None:
            out["count"] = self.count
            out["labels"] = list(self.labels or ())
        if self.min is not None:
            out["min"] = list(self.min) if isinstance(self.min, tuple) else self.min
        if self.max is not None:
            out["max"] = list(self.max) if isinstance(self.max, tuple) else self.max
        if self.browse:
            out["browse"] = True
        if self.columns is not None:
            out["columns"] = [column.to_dict() for column in self.columns]
        if self.choices is not None:
            out["choices"] = list(self.choices)
        if self.choice_labels is not None:
            out["choice_labels"] = list(self.choice_labels)
        if self.help:
            out["help"] = self.help
        if self.group is not None:
            out["group"] = self.group
        if self.collapsed:
            out["collapsed"] = True
        if self.visible_when is not None:
            out["visible_when"] = self.visible_when.to_dict()
        if self.required:
            out["required"] = self.required
        if self.required_note is not None:
            out["required_note"] = self.required_note
        return out

    # -- validation ------------------------------------------------------- #

    def check(self, value: Any) -> Any:
        """Return *value* coerced to this field's type, or raise :class:`ParamsError`.

        The only coercion is int -> float: a form that yields ``2`` for a float
        field is fine. Everything else must already have the right type, so a
        typo can never silently change an engine's numeric behaviour.
        """
        name = self.key

        if self.type == "edge_list":
            return _check_edge_list(name, value)

        if self.type in ("xyz_list", "indexed_xyz_list"):
            return _check_xyz_list(name, value, indexed=self.type == "indexed_xyz_list")

        if self.type == "record_list":
            assert self.columns is not None  # guaranteed by from_dict
            return _check_record_list(self.label, self.columns, value)

        if self.type == "number_tuple":
            return _check_number_tuple(self, value)

        if self.type == "bool":
            if not isinstance(value, bool):
                raise ParamsError(
                    "{0}: expected true/false, got {1!r}".format(name, value)
                )
            return value

        if self.type == "str":
            if not isinstance(value, str):
                raise ParamsError("{0}: expected a string, got {1!r}".format(name, value))
            return value

        if self.type == "choice":
            assert self.choices is not None  # guaranteed by from_dict
            if value not in self.choices:
                raise ParamsError(
                    "{0}: {1!r} is not one of {2}".format(
                        name, value, ", ".join(repr(c) for c in self.choices)
                    )
                )
            return value

        # float / int
        if isinstance(value, bool):
            raise ParamsError("{0}: expected a number, got {1!r}".format(name, value))
        if self.type == "int":
            if not isinstance(value, int):
                raise ParamsError(
                    "{0}: expected a whole number, got {1!r}".format(name, value)
                )
            number: float | int = value
        else:
            if not isinstance(value, (int, float)):
                raise ParamsError("{0}: expected a number, got {1!r}".format(name, value))
            number = value
        # V8 item 6 (Mohammad, 2026-11-25: overflow only): a number a float
        # cannot hold - an absurdly long integer - is refused by name, as the
        # A10 types refuse it, instead of an OverflowError from float()
        if isinstance(number, int) and not _is_finite(number):
            raise ParamsError("{0}: the number is too large".format(name))
        if self.type == "float":
            number = float(number)

        if self.min is not None and number < self.min:
            raise ParamsError("{0}: {1} is below the minimum {2}".format(name, number, self.min))
        if self.max is not None and number > self.max:
            raise ParamsError("{0}: {1} is above the maximum {2}".format(name, number, self.max))
        return number


def _parse_columns(data: Any, *, where: str) -> tuple[RecordColumn, ...]:
    """The ``columns`` of a record_list field: at least one, keys unique."""
    if not isinstance(data, list) or not data:
        raise ParamsError(
            "{0}: type 'record_list' needs a non-empty 'columns' list, one object per column".format(where)
        )
    columns: list[RecordColumn] = []
    for index, raw in enumerate(data):
        column = RecordColumn.from_dict(raw, where="{0}: columns[{1}]".format(where, index))
        if column.key in [c.key for c in columns]:
            raise ParamsError("{0}: columns[{1}]: duplicate column key {2!r}".format(where, index, column.key))
        columns.append(column)
    return tuple(columns)


def _check_record_list(name: str, columns: Sequence[RecordColumn], value: Any) -> list[dict[str, Any]]:
    """The check of a ``record_list`` value: a list of objects, every
    non-optional column present, no unknown key, each number of its column's
    type and inside its bounds. A message names the field, the row (counted
    from 1) and the column's label. Returns the rows with their columns in
    declaration order and the numbers in the column's type."""
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise ParamsError("{0}: expected a list of rows (one object per row), got {1!r}".format(name, value))
    keys = [column.key for column in columns]
    out: list[dict[str, Any]] = []
    for number, row in enumerate(value, 1):
        if not isinstance(row, Mapping):
            raise ParamsError("{0}: row {1} must be an object of column values, got {2!r}".format(name, number, row))
        unknown = [key for key in row if key not in keys]
        if unknown:
            raise ParamsError(
                "{0}: row {1} has unknown column(s) {2} - the columns are {3}".format(
                    name, number, ", ".join(repr(key) for key in unknown), ", ".join(keys)
                )
            )
        clean: dict[str, Any] = {}
        for column in columns:
            if column.key not in row:
                if column.optional:
                    continue
                raise ParamsError(
                    "{0}: row {1}, {2}: missing - every row needs it".format(name, number, column.label)
                )
            cell = row[column.key]
            if cell is None and column.optional:
                raise ParamsError(
                    "{0}: row {1}, {2}: leave it out of the row when it is empty (null is not a "
                    "number)".format(name, number, column.label)
                )
            problem = column.problem(cell)
            if problem is not None:
                raise ParamsError("{0}: row {1}, {2}: {3}".format(name, number, column.label, problem))
            clean[column.key] = column.coerce(cell)
        out.append(clean)
    return out


def _parse_tuple_shape(data: Mapping[str, Any], *, where: str) -> "tuple[int, tuple[str, ...], bool]":
    """A number_tuple's ``count`` (2 or 3), ``labels`` (one per box) and ``browse``."""
    count = data.get("count")
    if isinstance(count, bool) or not isinstance(count, int) or count not in TUPLE_COUNTS:   # 2.0 too (CORE-3)
        raise ParamsError("{0}: 'count' must be 2 or 3 (the number of boxes), got {1!r}".format(where, count))
    labels = data.get("labels")
    if (
        not isinstance(labels, list)
        or len(labels) != count
        or any(not isinstance(text, str) or not text.strip() for text in labels)
    ):
        raise ParamsError(
            "{0}: 'labels' must list {1} non-empty labels, one per box, got {2!r}".format(where, count, labels)
        )
    browse = data.get("browse", False)
    if not isinstance(browse, bool):
        raise ParamsError("{0}: 'browse' must be true or false, got {1!r}".format(where, browse))
    return count, tuple(labels), browse


def _parse_tuple_bounds(low: Any, high: Any, count: int, *, where: str):
    """A number_tuple's ``min`` / ``max``: one number for every box or a list
    of *count* numbers; returned as tuples, one bound per box (or None)."""
    def one(name: str, bound: Any) -> "tuple[Any, ...] | None":
        if bound is None:
            return None
        if _is_finite(bound):
            return (bound,) * count
        if (
            isinstance(bound, list)
            and len(bound) == count
            and all(_is_finite(item) for item in bound)
        ):
            return tuple(bound)
        raise ParamsError(
            "{0}: {1!r} must be a number (for every box) or a list of {2} numbers (one per box), got "
            "{3!r}".format(where, name, count, bound)
        )

    lows, highs = one("min", low), one("max", high)
    if lows is not None and highs is not None:
        for index, (a, b) in enumerate(zip(lows, highs)):
            if a > b:
                raise ParamsError("{0}: box {1}: min ({2}) is greater than max ({3})".format(where, index + 1, a, b))
    return lows, highs


def _check_number_tuple(field: "ParamField", value: Any) -> "list[float] | None":
    """The check of a ``number_tuple`` value: null (every box empty), or a list
    of ``count`` finite numbers inside their boxes' bounds. A list with some
    boxes empty (None) is refused, naming the empty ones; a message names the
    field (its label) and the box (its label)."""
    name, labels = field.label, field.labels or ()
    count = len(labels)
    if value is None:
        return None
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence) or len(value) != count:
        raise ParamsError(
            "{0}: expected {1} numbers ({2}) or null, got {3!r}".format(name, count, ", ".join(labels), value)
        )
    empty = [labels[index] for index, item in enumerate(value) if item is None]
    if len(empty) == count:
        return None
    if empty:
        raise ParamsError(
            "{0}: fill all {1} boxes ({2}) or none - {3} {4} empty".format(
                name, count, ", ".join(labels), " and ".join(empty), "is" if len(empty) == 1 else "are"
            )
        )
    out: list[float] = []
    for index, item in enumerate(value):
        box = labels[index]
        if not _is_number(item):
            raise ParamsError("{0}: {1}: expected a number, got {2!r}".format(name, box, item))
        if not _is_finite(item):
            problem = "expected a finite number, got {0!r}".format(item) if isinstance(item, float) else                 "the number is too large"
            raise ParamsError("{0}: {1}: {2}".format(name, box, problem))
        number = float(item)
        if isinstance(field.min, tuple) and field.min[index] is not None and number < field.min[index]:
            raise ParamsError("{0}: {1}: {2} is below the minimum {3}".format(name, box, number, field.min[index]))
        if isinstance(field.max, tuple) and field.max[index] is not None and number > field.max[index]:
            raise ParamsError("{0}: {1}: {2} is above the maximum {3}".format(name, box, number, field.max[index]))
        out.append(number)
    return out


def _check_edge_list(name: str, value: Any) -> list[list[int]]:
    """Shape check for an ``edge_list`` value: ``[[fixed, moving], ...]`` of
    non-negative whole numbers. Returns a normalised list of 2-lists."""
    if isinstance(value, str) or not isinstance(value, Sequence):
        raise ParamsError(
            "{0}: expected a list of [fixed, moving] pairs, got {1!r}".format(name, value)
        )
    out: list[list[int]] = []
    for index, item in enumerate(value):
        if isinstance(item, str) or not isinstance(item, Sequence) or len(item) != 2:
            raise ParamsError(
                "{0}: edge {1} must be a [fixed, moving] pair, got {2!r}".format(
                    name, index, item
                )
            )
        pair: list[int] = []
        for end in item:
            if isinstance(end, bool) or not isinstance(end, int) or end < 0:
                raise ParamsError(
                    "{0}: edge {1} must hold non-negative whole numbers, got {2!r}".format(
                        name, index, item
                    )
                )
            pair.append(end)
        out.append(pair)
    return out


def _check_xyz_list(name: str, value: Any, *, indexed: bool) -> list[list[Any]]:
    """Shape check for ``xyz_list`` (``[[x, y, z], ...]``) and
    ``indexed_xyz_list`` (``[[index, x, y, z], ...]``).

    Coordinates must be finite numbers (int or float, never bool - a NaN
    would otherwise reach params.json as a non-standard ``NaN`` token) and
    come back as floats. An index is a non-negative whole number, at most one
    row per index. Returns normalised lists; an empty list is valid.
    """
    what = "[index, x, y, z]" if indexed else "[x, y, z]"
    width = 4 if indexed else 3
    if isinstance(value, str) or not isinstance(value, Sequence):
        raise ParamsError("{0}: expected a list of {1} rows, got {2!r}".format(name, what, value))
    out: list[list[Any]] = []
    seen: set[int] = set()
    for row_number, item in enumerate(value):
        if isinstance(item, str) or not isinstance(item, Sequence) or len(item) != width:
            raise ParamsError(
                "{0}: row {1} must be {2}, got {3!r}".format(name, row_number, what, item)
            )
        row: list[Any] = []
        numbers = list(item)
        if indexed:
            index = numbers.pop(0)
            if isinstance(index, bool) or not isinstance(index, int) or index < 0:
                raise ParamsError(
                    "{0}: row {1} index must be a non-negative whole number, got {2!r}".format(
                        name, row_number, index
                    )
                )
            if index in seen:
                raise ParamsError(
                    "{0}: index {1} appears in more than one row".format(name, index)
                )
            seen.add(index)
            row.append(index)
        for number in numbers:
            if isinstance(number, int) and not isinstance(number, bool) and not _is_finite(number):
                # V8 item 6: named, instead of an OverflowError from isfinite
                raise ParamsError(
                    "{0}: row {1}: the number is too large".format(name, row_number)
                )
            if (
                isinstance(number, bool)
                or not isinstance(number, (int, float))
                or not math.isfinite(number)
            ):
                raise ParamsError(
                    "{0}: row {1} must hold finite numbers, got {2!r}".format(
                        name, row_number, item
                    )
                )
            row.append(float(number))
        out.append(row)
    return out


@dataclass(frozen=True)
class ParamSpec:
    """The ordered fields of one action's params file."""

    fields: tuple[ParamField, ...]
    path: Path | None = None

    # -- container behaviour ---------------------------------------------- #

    def __iter__(self) -> Iterator[ParamField]:
        return iter(self.fields)

    def __len__(self) -> int:
        return len(self.fields)

    def __contains__(self, key: object) -> bool:
        return any(f.key == key for f in self.fields)

    def field(self, key: str) -> ParamField:
        for item in self.fields:
            if item.key == key:
                return item
        raise KeyError("no parameter {0!r}".format(key))

    @property
    def keys(self) -> tuple[str, ...]:
        return tuple(f.key for f in self.fields)

    # -- groups and visibility (schema v2) ---------------------------------- #

    def groups(self) -> tuple[str | None, ...]:
        """Section titles in the order they first appear; ``None`` is the
        untitled section (fields with no ``group``)."""
        seen: list[str | None] = []
        for item in self.fields:
            if item.group not in seen:
                seen.append(item.group)
        return tuple(seen)

    def fields_in(self, group: str | None) -> tuple[ParamField, ...]:
        """The fields of one section, in file order."""
        return tuple(f for f in self.fields if f.group == group)

    def is_collapsed(self, group: str | None) -> bool:
        """Whether a titled section declares ``collapsed`` (on its first field)."""
        members = self.fields_in(group)
        return bool(members) and members[0].collapsed

    def is_virtual(self, name: str) -> bool:
        """Whether *name* is a virtual controller for this file: one of
        :data:`VIRTUAL_FIELDS` that the file does not declare as a real field."""
        return name in VIRTUAL_FIELDS and name not in self

    @property
    def uses_preset(self) -> bool:
        """Whether some row's visibility depends on the virtual ``preset`` field."""
        return self.is_virtual(PRESET_FIELD_KEY) and any(
            f.visible_when is not None and f.visible_when.field == PRESET_FIELD_KEY
            for f in self.fields
        )

    def controllers(self) -> tuple[str, ...]:
        """Real fields that some other field's visibility depends on (a virtual
        controller has no widget and is left out)."""
        out: list[str] = []
        for item in self.fields:
            rule = item.visible_when
            if rule is None or rule.field in out or self.is_virtual(rule.field):
                continue
            out.append(rule.field)
        return tuple(out)

    def is_visible(self, key: str, values: Mapping[str, Any]) -> bool:
        """Whether *key*'s row should show for the given (raw) values.

        Transitive (decided 2026-09-19): a row is visible only if its
        controller's value is in the list AND the controller itself is
        visible, so nothing depends on a value the user cannot see. A
        controller missing from *values* is judged on its default. Hidden or
        not, the field's value is untouched - hiding is display only.

        The virtual ``preset`` controller (A4) is read from *values* too - the
        shell puts the current preset's name there, ``None`` when the action
        has no presets - and counts as always visible itself.
        """
        field = self.field(key)
        rule = field.visible_when
        if rule is None:
            return True
        if self.is_virtual(rule.field):
            return values.get(rule.field) in rule.values
        controller = self.field(rule.field)
        current = values.get(rule.field, controller.default)
        return current in rule.values and self.is_visible(rule.field, values)

    def empty_required(self, values: Mapping[str, Any], *, confirm: bool = False) -> tuple[ParamField, ...]:
        """The fields, in file order, that must be filled (``required: true``;
        with *confirm*, those that should be: ``"confirm"``) and are empty in
        *values* - raw values plus the virtual ``preset``, as for
        :meth:`is_visible`. A hidden field is never required (A13)."""
        out: list[ParamField] = []
        for item in self.fields:
            wanted = item.should_fill if confirm else item.must_fill
            if not wanted or not self.is_visible(item.key, values):
                continue
            if item.is_empty(values.get(item.key, item.default)):
                out.append(item)
        return tuple(out)

    # -- values ------------------------------------------------------------ #

    def defaults(self) -> dict[str, Any]:
        """The default value of every field, in file order."""
        return {f.key: f.default for f in self.fields}

    def validate(self, values: Mapping[str, Any], *, allow_missing: bool = True) -> dict[str, Any]:
        """Check *values* against the spec and return them coerced and ordered.

        Missing keys fall back to their default unless *allow_missing* is false.
        Unknown keys are always an error: silently dropping a parameter the user
        set is exactly the kind of surprise this library must not produce.
        """
        if not isinstance(values, Mapping):
            raise ParamsError(
                "values must be a mapping, got {0}".format(type(values).__name__)
            )

        unknown = [key for key in values if key not in self]
        if unknown:
            raise ParamsError(
                "unknown parameter(s): {0}".format(", ".join(sorted(unknown)))
            )

        out: dict[str, Any] = {}
        missing: list[str] = []
        for item in self.fields:
            if item.key in values:
                out[item.key] = item.check(values[item.key])
            elif allow_missing:
                out[item.key] = item.default
            else:
                missing.append(item.key)
        if missing:
            raise ParamsError("missing parameter(s): {0}".format(", ".join(missing)))
        return out

    # -- serialisation ----------------------------------------------------- #

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": PARAMS_SCHEMA_VERSION,
            "fields": [f.to_dict() for f in self.fields],
        }

    @classmethod
    def from_dict(cls, data: Any, *, where: str = "params", path: Path | None = None) -> "ParamSpec":
        version: Any = PARAMS_SCHEMA_VERSION
        if isinstance(data, Mapping):
            version = data.get("version", PARAMS_SCHEMA_VERSION)
            if version not in SUPPORTED_PARAMS_VERSIONS:
                raise ParamsError(
                    "{0}: unsupported params version {1!r} (this studio speaks v{2})".format(
                        where, version, " and v".join(str(v) for v in SUPPORTED_PARAMS_VERSIONS)
                    )
                )
            unknown = set(data) - {"version", "fields"}
            if unknown:
                raise ParamsError(
                    "{0}: unknown key(s) {1}".format(where, ", ".join(sorted(unknown)))
                )
            if "fields" not in data:
                raise ParamsError("{0}: missing 'fields'".format(where))
            raw_fields = data["fields"]
        elif isinstance(data, list):
            raw_fields = data
        else:
            raise ParamsError(
                "{0}: expected an object with 'fields', or a list of fields, got "
                "{1}".format(where, type(data).__name__)
            )

        if not isinstance(raw_fields, list):
            raise ParamsError("{0}: 'fields' must be a list".format(where))

        fields: list[ParamField] = []
        seen: set[str] = set()
        for index, raw in enumerate(raw_fields):
            item = ParamField.from_dict(raw, where="{0}: fields[{1}]".format(where, index))
            if item.key in seen:
                raise ParamsError(
                    "{0}: duplicate parameter key {1!r}".format(where, item.key)
                )
            seen.add(item.key)
            fields.append(item)

        if version == 1:
            v2_users = [f.key for f in fields if f.uses_v2]
            if v2_users:
                raise ParamsError(
                    "{0}: field(s) {1} use {2} or the type(s) {3}, which need \"version\": 2 - "
                    "declare it so an older studio cannot silently ignore them".format(
                        where, ", ".join(repr(k) for k in v2_users), " / ".join(_V2_KEYS),
                        " / ".join(_V2_TYPES),
                    )
                )

        _check_layout_rules(fields, where)
        return cls(fields=tuple(fields), path=path)


def _check_layout_rules(fields: list[ParamField], where: str) -> None:
    """Schema v2 rules that span fields: visibility targets and 'collapsed'."""
    by_key = {f.key: f for f in fields}

    # 'collapsed' belongs on the FIRST field of a TITLED group, nowhere else.
    first_of_group: dict[str | None, str] = {}
    for f in fields:
        first_of_group.setdefault(f.group, f.key)
    for f in fields:
        if not f.collapsed:
            continue
        if f.group is None:
            raise ParamsError(
                "{0}: field {1!r}: 'collapsed' needs a 'group' - the untitled "
                "section has no box to collapse".format(where, f.key)
            )
        if first_of_group[f.group] != f.key:
            raise ParamsError(
                "{0}: field {1!r}: 'collapsed' must be on the first field of group "
                "{2!r} (that is {3!r})".format(where, f.key, f.group, first_of_group[f.group])
            )

    for f in fields:
        rule = f.visible_when
        if rule is None:
            continue
        prefix = "{0}: field {1!r}: visible_when".format(where, f.key)
        if rule.field == f.key:
            raise ParamsError(prefix + " cannot reference the field itself")
        controller = by_key.get(rule.field)
        if controller is None and rule.field in VIRTUAL_FIELDS:
            # A4: the virtual 'preset' controller - its values are preset names
            bad = [v for v in rule.values if not isinstance(v, str) or not v]
            if bad:
                raise ParamsError(
                    prefix + " lists {0}, which a preset name can never equal".format(
                        ", ".join(repr(v) for v in bad)
                    )
                )
            continue
        if controller is None:
            raise ParamsError(
                prefix + " names {0!r}, which is not a field in this file".format(rule.field)
            )
        if controller.type not in ("choice", "bool"):
            raise ParamsError(
                prefix + " controller {0!r} must be a choice or bool field, "
                "not {1}".format(rule.field, controller.type)
            )
        if controller.type == "choice":
            assert controller.choices is not None
            impossible = [v for v in rule.values if v not in controller.choices]
        else:
            impossible = [v for v in rule.values if not isinstance(v, bool)]
        if impossible:
            raise ParamsError(
                prefix + " lists {0}, which {1!r} can never equal".format(
                    ", ".join(repr(v) for v in impossible), rule.field
                )
            )

    # No cycles: follow controller -> controller; a repeat means a loop.
    for f in fields:
        trail: list[str] = [f.key]
        node = f
        while node.visible_when is not None:
            nxt = node.visible_when.field
            if nxt not in by_key:          # a virtual controller ends the chain
                break
            if nxt in trail:
                trail.append(nxt)
                raise ParamsError(
                    "{0}: visible_when forms a cycle: {1}".format(where, " -> ".join(trail))
                )
            trail.append(nxt)
            node = by_key[nxt]


def load_params(path: PathLike) -> ParamSpec:
    """Load and validate one params JSON file."""
    path = Path(path)
    try:
        data = read_json(path)
    except FileNotFoundError as exc:
        raise ParamsError("{0}: no such params file".format(path)) from exc
    except ValueError as exc:
        raise ParamsError(str(exc)) from exc
    return ParamSpec.from_dict(data, where=str(path), path=path.resolve())


def dump_params(spec: ParamSpec, path: PathLike) -> Path:
    """Write *spec* back out in the canonical versioned form."""
    return atomic_write_json(Path(path), spec.to_dict())


