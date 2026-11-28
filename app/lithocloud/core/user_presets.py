"""User presets: the operator's own named copies of a whole form (Amendment
A12, 2026-11-27: docs/specs/shell-user-presets.md, recorded as
docs/architecture.md section 28).

One file per action, in the project, never in QSettings - they are site
records and travel with the project::

    <workspace>/presets/<engine>/<action>.json

    {"schema": 1,
     "presets": [{"name": "Francon bench 3",
                  "based_on": "audited",
                  "engine_version": "1.10.0",
                  "created": "2026-11-27T18:04:11Z",
                  "values": {"<field key>": <value>, ...}}]}

* ``values`` is a **full snapshot**: every field of the form, hidden ones
  included, as the form held them when saved - a later change of an engine
  default never changes a saved preset;
* ``based_on`` is the engine preset (A4) in effect when it was saved: the
  chosen engine preset, or the base of the chosen user preset. Everything an
  engine side receives - the ``preset`` of params.json, the pre-flight, the
  import, the evidence command, the run folder's name - is what it would be
  for that engine preset: an engine never learns that user presets exist;
* ``name``: one line, 1 to :data:`USER_PRESET_NAME_MAX` characters after
  trimming, free text; unique among the action's user presets compared
  without regard to case; never equal to an engine preset's name or label
  (compared without regard to case too) - :func:`name_problem`;
* the file is written whole and replaced in one step; a save or a delete
  rewrites only the preset it concerns over the file as it is on disk at that
  moment (two studios on one project keep each other's presets, as A5's form
  state does) - :func:`save_user_preset`, :func:`delete_user_preset`. An entry
  this module cannot read is kept on disk as it is.

Reading is tolerant and never fatal (:func:`read_user_presets`):

* a missing file is no user presets;
* a file that cannot be read - corrupt, not an object, a ``presets`` that is
  not a list, or another schema (a newer one included) - is ignored and left
  untouched: :attr:`UserPresetFile.problem` says why, and a save or a delete
  is then refused (:class:`UserPresetsError`) so nothing is lost by
  overwriting it;
* a preset that no longer fits today's form - a key the form no longer has, a
  value its field now refuses, a ``based_on`` the engine no longer ships, a
  name the rules refuse - is listed with its reasons
  (:attr:`UserPreset.problems`, each naming the key) and cannot be applied;
  it never affects another preset;
* a field the engine added since the preset was saved
  (:attr:`UserPreset.newer`) takes the base preset's value, else the params
  default (:func:`preset_values`).

No Qt in this module.
"""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, Mapping, Union

from ._util import atomic_write_json, read_json, utc_now_iso
from .params import ParamSpec, ParamsError
from .presets import PresetSpec

__all__ = [
    "PRESET_ORIGIN_USER",
    "USER_PRESETS_DIRNAME",
    "USER_PRESETS_SCHEMA",
    "USER_PRESET_NAME_MAX",
    "UserPreset",
    "UserPresetFile",
    "UserPresetsError",
    "delete_user_preset",
    "local_date",
    "name_problem",
    "new_user_preset",
    "preset_values",
    "read_user_presets",
    "same_name",
    "save_user_preset",
    "user_preset_line",
    "user_presets_path",
]

USER_PRESETS_DIRNAME = "presets"
USER_PRESETS_SCHEMA = 1
USER_PRESET_NAME_MAX = 40
#: the run manifest's ``preset_origin`` of a run from a user preset
PRESET_ORIGIN_USER = "user"

_STAMP_FMT = "%Y-%m-%dT%H:%M:%SZ"
_DATE_FMT = "%Y-%m-%d"

PathLike = Union[str, Path]


class UserPresetsError(ValueError):
    """A save or a delete was refused (the file cannot be read, or the name
    was saved meanwhile) or the file could not be written."""


def user_presets_path(workspace: PathLike, engine_id: str, action_id: str) -> Path:
    """``<workspace>/presets/<engine>/<action>.json`` (engine and action ids
    are ``[a-z0-9][a-z0-9_-]*``, safe in a path)."""
    return Path(workspace) / USER_PRESETS_DIRNAME / engine_id / "{0}.json".format(action_id)


# --------------------------------------------------------------------------- #
# Names
# --------------------------------------------------------------------------- #


def same_name(first: str, second: str) -> bool:
    """Whether two names are the same name: trimmed, compared without regard
    to case."""
    return first.strip().casefold() == second.strip().casefold()


def name_problem(name: str, engine_presets: PresetSpec) -> "str | None":
    """Why *name* cannot name a user preset of an action with *engine_presets*
    (``None`` when it can). An existing user preset's name is not refused
    here: saving under it asks "Replace it?"."""
    trimmed = name.strip()
    if not trimmed:
        return "Type a name, 1 to {0} characters.".format(USER_PRESET_NAME_MAX)
    if trimmed.splitlines() != [trimmed]:
        return "The name must be one line."
    if len(trimmed) > USER_PRESET_NAME_MAX:
        return "The name is {0} characters long; at most {1}.".format(len(trimmed), USER_PRESET_NAME_MAX)
    for preset in engine_presets:
        if same_name(trimmed, preset.name) or same_name(trimmed, preset.label):
            which = "" if same_name(trimmed, preset.label) else " ({0})".format(preset.label)
            return "“{0}” is the name of one of the engine's presets{1} - choose another.".format(
                trimmed, which)
    return None


# --------------------------------------------------------------------------- #
# One preset
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class UserPreset:
    """One user preset as read from the file and checked against today's
    form. ``values`` holds the checked values of the keys that fit."""

    name: str
    based_on: str = ""
    engine_version: str = ""
    created: str = ""
    values: Mapping[str, Any] = field(default_factory=dict)
    #: why it cannot be chosen today, one line each, naming the key (empty: it fits)
    problems: tuple[str, ...] = ()
    #: the fields of today's form the preset does not hold (the engine added them since)
    newer: tuple[str, ...] = ()

    @property
    def usable(self) -> bool:
        return not self.problems

    def with_problems(self, more: "list[str] | tuple[str, ...]") -> "UserPreset":
        """The same preset with more reasons (the panel adds what the form's
        widgets cannot hold)."""
        if not more:
            return self
        return UserPreset(self.name, self.based_on, self.engine_version, self.created, self.values,
                          self.problems + tuple(more), self.newer)


@dataclass(frozen=True)
class UserPresetFile:
    """The user presets of one action, sorted by name (without regard to
    case), or why the file was ignored."""

    path: Path
    presets: tuple[UserPreset, ...] = ()
    #: why the file was ignored and is left untouched (``None``: it was read, or is absent)
    problem: "str | None" = None
    #: entries without a usable name: not listed, kept on disk as they are
    unnamed: int = 0

    def __iter__(self) -> Iterator[UserPreset]:
        return iter(self.presets)

    def __len__(self) -> int:
        return len(self.presets)

    @property
    def readable(self) -> bool:
        return self.problem is None

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(preset.name for preset in self.presets)

    def get(self, name: str) -> "UserPreset | None":
        """The preset of exactly this name (the first, should two share it)."""
        return next((preset for preset in self.presets if preset.name == name), None)

    def find(self, name: str) -> "UserPreset | None":
        """The preset a save under *name* would replace (:func:`same_name`) -
        the one that fits, should a hand-edited file hold the name twice."""
        matches = [preset for preset in self.presets if same_name(preset.name, name)]
        return next((preset for preset in matches if preset.usable), matches[0] if matches else None)

    def replace(self, presets: "tuple[UserPreset, ...]") -> "UserPresetFile":
        return UserPresetFile(self.path, presets, self.problem, self.unnamed)


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _entry_name(raw: Any) -> "str | None":
    """The trimmed name of a file entry, or ``None`` when it has none."""
    if not isinstance(raw, Mapping):
        return None
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip():
        return None
    return name.strip()


def _check_entry(raw: Mapping[str, Any], name: str, spec: ParamSpec, engine_presets: PresetSpec) -> UserPreset:
    """One named file entry checked against today's form and engine presets."""
    problems: list[str] = []
    refused = name_problem(name, engine_presets)
    if refused is not None:
        problems.append("its name: " + refused)
    based_on = raw.get("based_on")
    if not isinstance(based_on, str) or not based_on:
        problems.append("it has no 'based_on' (the engine preset it was saved from)")
        based_on = ""
    elif based_on not in engine_presets:
        problems.append("based on {0!r}, which the engine no longer ships".format(based_on))
    raw_values = raw.get("values")
    values: dict[str, Any] = {}
    newer: tuple[str, ...] = ()
    if not isinstance(raw_values, Mapping):
        problems.append("its 'values' is not an object of field values")
    else:
        for key, value in raw_values.items():
            if key not in spec:
                problems.append("key {0!r} is no longer a field of the form".format(key))
                continue
            try:
                values[key] = spec.field(key).check(value)
            except ParamsError as exc:
                problems.append("key {0!r}: {1}".format(key, exc))
        newer = tuple(key for key in spec.keys if key not in raw_values)
    return UserPreset(
        name=name,
        based_on=based_on,
        engine_version=_text(raw.get("engine_version")),
        created=_text(raw.get("created")),
        values=values,
        problems=tuple(problems),
        newer=newer,
    )


# --------------------------------------------------------------------------- #
# The file
# --------------------------------------------------------------------------- #


def _read_raw(path: Path) -> "tuple[dict[str, Any] | None, str | None]":
    """``(document, problem)``: the file's object (an absent file is an empty
    one), or ``None`` and why it cannot be used."""
    left = "ignored and left as it is"
    try:
        data = read_json(path)
    except FileNotFoundError:
        return {"schema": USER_PRESETS_SCHEMA, "presets": []}, None
    except (OSError, ValueError) as exc:
        text = str(exc)
        prefix = "{0}: ".format(path)
        if text.startswith(prefix):
            text = text[len(prefix):]
        return None, "{0}: cannot be read ({1}) - {2}".format(path, text, left)
    if not isinstance(data, dict):
        return None, "{0}: not a JSON object - {1}".format(path, left)
    schema = data.get("schema")
    if isinstance(schema, bool) or schema != USER_PRESETS_SCHEMA:
        if isinstance(schema, int) and not isinstance(schema, bool) and schema > USER_PRESETS_SCHEMA:
            return None, "{0}: written by a newer LithoCloud (schema {1}) - {2}".format(path, schema, left)
        return None, "{0}: schema {1!r} is not {2} - {3}".format(path, schema, USER_PRESETS_SCHEMA, left)
    presets = data.get("presets", [])
    if not isinstance(presets, list):
        return None, "{0}: 'presets' is not a list - {1}".format(path, left)
    return data, None


def read_user_presets(path: PathLike, spec: ParamSpec, engine_presets: PresetSpec) -> UserPresetFile:
    """The user presets of one action, each checked against *spec* (today's
    params) and *engine_presets*. Never raises."""
    path = Path(path)
    data, problem = _read_raw(path)
    if data is None:
        return UserPresetFile(path, (), problem)
    checked: list[UserPreset] = []
    unnamed = 0
    for raw in data.get("presets", []):
        name = _entry_name(raw)
        if name is None:
            unnamed += 1
            continue
        preset = _check_entry(raw, name, spec, engine_presets)
        if any(same_name(name, earlier.name) for earlier in checked):
            preset = preset.with_problems(["another of your presets earlier in the file has this name"])
        checked.append(preset)
    ordered = tuple(sorted(checked, key=lambda preset: (preset.name.casefold(), preset.name)))
    return UserPresetFile(path, ordered, None, unnamed)


def new_user_preset(
    name: str, based_on: str, engine_version: str, values: Mapping[str, Any], *, created: "str | None" = None
) -> dict[str, Any]:
    """The file entry of a preset saved now: the trimmed name, its base, the
    engine's version, the UTC time and the full snapshot of *values*."""
    return {
        "name": name.strip(),
        "based_on": based_on,
        "engine_version": engine_version,
        "created": created or utc_now_iso(),
        "values": dict(values),
    }


def _write(path: Path, data: Mapping[str, Any], entries: list) -> Path:
    payload: dict[str, Any] = {"schema": USER_PRESETS_SCHEMA, "presets": entries}
    payload.update({key: value for key, value in data.items() if key not in payload})
    try:
        # no retry: what is written was merged with the file as read just
        # now; written later it could undo another studio's save (as A5)
        return atomic_write_json(path, payload, retry=False)
    except (OSError, TypeError, ValueError) as exc:
        raise UserPresetsError("cannot write {0} - {1}".format(path, exc)) from exc


def save_user_preset(path: PathLike, entry: Mapping[str, Any], *, replace: bool = False) -> Path:
    """Write *entry* (:func:`new_user_preset`) into the file as it is on disk
    now: in place of the preset of the same name (:func:`same_name`) when
    *replace*, else added at the end. Every other entry is kept as it is.
    Raises :class:`UserPresetsError` when the file cannot be read (it is left
    untouched), when a preset of that name is on disk but *replace* was not
    asked (another studio saved it meanwhile), or when the write fails."""
    path = Path(path)
    data, problem = _read_raw(path)
    if data is None:
        raise UserPresetsError(problem)
    name = str(entry["name"])
    entries: list = []
    placed = False
    for raw in data.get("presets", []):
        other = _entry_name(raw)
        if other is not None and same_name(other, name):
            if not replace:
                raise UserPresetsError(
                    "“{0}” is already one of your presets in {1} (saved meanwhile?) - nothing was "
                    "saved".format(other, path))
            if not placed:
                entries.append(dict(entry))
                placed = True
            continue
        entries.append(raw)
    if not placed:
        entries.append(dict(entry))
    return _write(path, data, entries)


def delete_user_preset(path: PathLike, name: str) -> "Path | None":
    """Remove the preset(s) of exactly this (trimmed) name from the file as it
    is on disk now; every other entry is kept as it is. Returns the path, or
    ``None`` when no such preset is on disk (nothing is written). Raises
    :class:`UserPresetsError` when the file cannot be read (it is left
    untouched) or the write fails."""
    path = Path(path)
    data, problem = _read_raw(path)
    if data is None:
        raise UserPresetsError(problem)
    before = list(data.get("presets", []))
    kept = [raw for raw in before if _entry_name(raw) != name.strip()]
    if len(kept) == len(before):
        return None
    return _write(path, data, kept)


# --------------------------------------------------------------------------- #
# Applying and showing one
# --------------------------------------------------------------------------- #


def preset_values(preset: UserPreset, spec: ParamSpec, engine_presets: PresetSpec) -> dict[str, Any]:
    """Every field's value under a usable *preset*: its own values; a newer
    field the base preset's value, else the params default."""
    base = spec.validate(dict(engine_presets.get(preset.based_on).values))
    base.update(preset.values)
    return base


def local_date(created: str) -> str:
    """The local date (``YYYY-MM-DD``) of a ``created`` UTC stamp; ``''`` when
    it cannot be read."""
    try:
        stamp = _dt.datetime.strptime(created, _STAMP_FMT).replace(tzinfo=_dt.timezone.utc)
        return stamp.astimezone().strftime(_DATE_FMT)
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def user_preset_line(preset: UserPreset, *, base_label: str, engine_name: str, engine_version: str) -> str:
    """The grey line under the Preset row while *preset* is chosen:
    "Your preset — based on <base label>, saved <local date> with <engine
    name> <version>." - "; the engine is now <version>." when the engine's
    version differs from the saved one - and "<n> newer setting(s) take the
    base preset's values." when the engine added fields since."""
    saved_with = engine_name if not preset.engine_version else "{0} {1}".format(engine_name, preset.engine_version)
    line = "Your preset — based on {0}, saved {1} with {2}".format(
        base_label, local_date(preset.created) or "(date unknown)", saved_with)
    if preset.engine_version != engine_version:
        line += "; the engine is now {0}".format(engine_version)
    line += "."
    if preset.newer:
        line += " {0} newer setting(s) take the base preset's values.".format(len(preset.newer))
    return line
