"""Presets: named, validated sets of parameter values an action offers
(Amendment A4, 2026-11-09: docs/specs/engine-geohazard-v2.md section 1.3,
recorded as docs/architecture.md section 17).

One file per action, beside the params file, declared in ``engine.yaml`` by
``actions[].presets``::

    {
      "schema": 1,
      "default": "audited",
      "presets": {
        "audited": {
          "label": "Audited (default)",
          "values": {"friction_deg": 34.0, "exclude_sets": ""}
        },
        "legacy_aug2026": {
          "label": "Legacy reproduction (Aug 2026)",
          "warning": "Reproduces the August 2026 results; not for new analyses.",
          "values": {"friction_deg": 34.0}
        }
      }
    }

Rules - each refusal names the file, the engine and action, the preset and
the key:

* ``schema`` must be 1; ``presets`` must hold at least one preset; ``default``
  must name one of them; a preset name is ``[a-z0-9_]+`` (it becomes part of
  the run folder name);
* every key of ``values`` must be a field of the action's params file and its
  value must pass that field's own check (type, bounds, choices) - the same
  :meth:`ParamField.check` the form uses, so a preset can never hand an engine
  something the params file rejects;
* ``preset`` is a reserved field name: the shell exposes the current preset's
  NAME to ``visible_when`` as a virtual field called ``preset``, so the params
  file of an action WITH presets must not declare a field by that name.

A preset's ``values`` may be partial: applying it (``ParamForm.set_values``)
fills the named fields and puts every other field back to its params default,
so a chosen preset is always one complete, reproducible configuration. Actions
without ``presets`` are untouched - nothing in this module runs for them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Mapping, Union

from ._util import read_json
from .params import PRESET_FIELD_KEY, ParamSpec, ParamsError

__all__ = [
    "PRESETS_SCHEMA_VERSION",
    "PRESET_FIELD_KEY",
    "PRESET_NAME_RE",
    "Preset",
    "PresetSpec",
    "PresetsError",
    "load_presets",
    "parse_presets",
]

PRESETS_SCHEMA_VERSION = 1
#: PRESET_FIELD_KEY ("preset"), the virtual field through which visible_when
#: sees the current preset's name, lives in core.params and is re-exported
#: here; a params file of an action with presets may not declare it.
#: A preset name ends up in folder names and manifests: keep it plain. Anchored
#: with \A..\Z (a '$' would let one trailing newline through) and applied with
#: fullmatch.
PRESET_NAME_RE = re.compile(r"\A[a-z0-9_]+\Z")

_TOP_KEYS = ("schema", "default", "presets")
_PRESET_KEYS = ("label", "warning", "values")

PathLike = Union[str, Path]


class PresetsError(ValueError):
    """A presets file is missing, unreadable or invalid."""


@dataclass(frozen=True)
class Preset:
    """One named configuration: the values it sets (checked and coerced by the
    params file's own field checks) plus its display label and optional
    warning."""

    name: str
    label: str
    values: Mapping[str, Any]
    warning: str = ""


@dataclass(frozen=True)
class PresetSpec:
    """The presets of one action, in file order, with the default's name."""

    presets: tuple[Preset, ...]
    default: str
    path: Path | None = None

    def __iter__(self) -> Iterator[Preset]:
        return iter(self.presets)

    def __len__(self) -> int:
        return len(self.presets)

    def __contains__(self, name: object) -> bool:
        return any(p.name == name for p in self.presets)

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(p.name for p in self.presets)

    @property
    def labels(self) -> tuple[str, ...]:
        return tuple(p.label for p in self.presets)

    def get(self, name: str) -> Preset:
        for preset in self.presets:
            if preset.name == name:
                return preset
        raise KeyError(
            "no preset {0!r} (have: {1})".format(name, ", ".join(self.names))
        )

    @property
    def default_preset(self) -> Preset:
        return self.get(self.default)


# --------------------------------------------------------------------------- #
# Parsing
# --------------------------------------------------------------------------- #


def _context(path: "PathLike | None", engine: str, action: str) -> str:
    """'<path> (engine 'x', action 'y')' - the prefix of every refusal."""
    text = str(path) if path is not None else "presets"
    scope = ", ".join(
        part
        for part in (
            "engine {0!r}".format(engine) if engine else "",
            "action {0!r}".format(action) if action else "",
        )
        if part
    )
    return "{0} ({1})".format(text, scope) if scope else text


def parse_presets(
    data: Any,
    params_spec: ParamSpec,
    *,
    where: str = "presets",
    path: Path | None = None,
) -> PresetSpec:
    """Validate the decoded JSON of a presets file against *params_spec*.

    *where* prefixes every error (see :func:`load_presets`, which builds it
    from the file, the engine and the action).
    """
    if not isinstance(data, Mapping):
        raise PresetsError(
            "{0}: top level must be an object with 'schema', 'default' and 'presets', "
            "got {1}".format(where, type(data).__name__)
        )

    unknown = set(data) - set(_TOP_KEYS)
    if unknown:
        raise PresetsError(
            "{0}: unknown key(s) {1} (allowed: {2})".format(
                where, ", ".join(sorted(map(repr, unknown))), ", ".join(_TOP_KEYS)
            )
        )

    schema = data.get("schema")
    if isinstance(schema, bool) or schema != PRESETS_SCHEMA_VERSION:
        raise PresetsError(
            "{0}: 'schema' must be {1}, got {2!r}".format(where, PRESETS_SCHEMA_VERSION, schema)
        )

    raw_presets = data.get("presets")
    if not isinstance(raw_presets, Mapping) or not raw_presets:
        raise PresetsError(
            "{0}: 'presets' must be an object with at least one preset, got {1!r}".format(
                where, raw_presets
            )
        )

    # The reserved name: the current preset is itself a (virtual) field.
    if PRESET_FIELD_KEY in params_spec:
        raise PresetsError(
            "{0}: the params file {1} declares a field named {2!r}, which is reserved - "
            "the shell exposes the current preset's name to visible_when under that "
            "name".format(where, params_spec.path or "", PRESET_FIELD_KEY)
        )

    presets: list[Preset] = []
    for name, body in raw_presets.items():
        if not isinstance(name, str) or not PRESET_NAME_RE.fullmatch(name):
            raise PresetsError(
                "{0}: preset name {1!r} must match [a-z0-9_]+ (it becomes part of the "
                "run folder name)".format(where, name)
            )
        prefix = "{0}: preset {1!r}".format(where, name)
        if not isinstance(body, Mapping):
            raise PresetsError(
                prefix + ": must be an object with 'label', 'values' and an optional "
                "'warning', got {0}".format(type(body).__name__)
            )
        unknown = set(body) - set(_PRESET_KEYS)
        if unknown:
            raise PresetsError(
                prefix + ": unknown key(s) {0} (allowed: {1})".format(
                    ", ".join(sorted(map(repr, unknown))), ", ".join(_PRESET_KEYS)
                )
            )
        label = body.get("label")
        if not isinstance(label, str) or not label.strip():
            raise PresetsError(prefix + ": 'label' must be a non-empty string")
        warning = body.get("warning", "")
        if not isinstance(warning, str):
            raise PresetsError(prefix + ": 'warning' must be a string when given")
        raw_values = body.get("values")
        if not isinstance(raw_values, Mapping):
            raise PresetsError(
                prefix + ": 'values' must be an object of {{param_key: value}}, got "
                "{0!r}".format(raw_values)
            )

        values: dict[str, Any] = {}
        for key, value in raw_values.items():
            if key not in params_spec:
                raise PresetsError(
                    prefix + ": key {0!r} is not a field of the action's params file "
                    "{1} (fields: {2})".format(
                        key, params_spec.path or "", ", ".join(params_spec.keys)
                    )
                )
            try:
                values[key] = params_spec.field(key).check(value)
            except ParamsError as exc:
                raise PresetsError(prefix + ": key {0!r}: {1}".format(key, exc)) from None
        presets.append(
            Preset(name=name, label=label.strip(), values=values, warning=warning.strip())
        )

    default = data.get("default")
    names = tuple(p.name for p in presets)
    if not isinstance(default, str) or default not in names:
        raise PresetsError(
            "{0}: 'default' must name one of the presets ({1}), got {2!r}".format(
                where, ", ".join(names), default
            )
        )

    return PresetSpec(presets=tuple(presets), default=default, path=path)


def load_presets(
    path: PathLike, params_spec: ParamSpec, *, engine: str = "", action: str = ""
) -> PresetSpec:
    """Load and validate one presets JSON file against the action's params.

    *engine* and *action* are only used to name the owner in error messages.
    Raises :class:`PresetsError` for a missing, unreadable or non-JSON file and
    for every rule in the module docstring.
    """
    path = Path(path)
    where = _context(path, engine, action)
    try:
        data = read_json(path)
    except FileNotFoundError as exc:
        raise PresetsError("{0}: no such presets file".format(where)) from exc
    except OSError as exc:
        raise PresetsError("{0}: cannot read presets file - {1}".format(where, exc)) from exc
    except ValueError as exc:
        # read_json prefixes decode errors with the path; *where* names it already
        text = str(exc)
        prefix = "{0}: ".format(path)
        if text.startswith(prefix):
            text = text[len(prefix):]
        raise PresetsError("{0}: {1}".format(where, text)) from exc
    return parse_presets(data, params_spec, where=where, path=path.resolve())
