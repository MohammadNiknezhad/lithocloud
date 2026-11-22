"""``form_state.json`` - the last state of each action's form, per project.

Amendment A5 (2026-11-21, architecture section 18): the form remembers. The
shell stores what an action's form showed - the preset, whether it was edited,
every field value (hidden ones included) and every input slot - and restores
it when that action is shown again, in this session or the next.

One file per project, inside the workspace, never in QSettings::

    <workspace>/
    ├── .lithocloud/
    │   └── form_state.json
    ├── raw/
    ├── runs/
    └── project.json

    {"schema": 1,
     "actions": {"<engine>/<action>": {"preset": "<name>" | null,
                                        "preset_modified": false,
                                        "values": {"<field key>": <value>},
                                        "inputs": {"<slot key>": <entry> | [<entry>, ...]}}}}

An input ``entry`` is ``{"artifact": "<artifact id>"}`` or
``{"file": "<absolute path>"}``; a ``multiple`` slot holds the ordered list.
A slot with nothing chosen is absent.

The file is a convenience record, so reading it is tolerant and never fatal:

* a missing file is an empty store; a corrupt or unreadable one is ignored and
  :attr:`FormStateStore.problem` says why (the shell reports it in the log).
  The next save replaces it;
* a file written by a newer schema is ignored too and is **not** overwritten;
* :func:`restore_values`, :func:`restore_preset` and
  :func:`usable_input_entries` apply the per-item rules - an unknown field key
  is ignored, a value that no longer passes its field's own check falls back,
  a preset that no longer exists falls back to the default preset, a browsed
  file that no longer exists is left out - and count what they dropped.

Writes are atomic (temp file + replace). No Qt in this module.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence, Union

from ._util import atomic_write_json, read_json
from .params import ParamSpec, ParamsError

__all__ = [
    "FORM_STATE_DIRNAME",
    "FORM_STATE_FILENAME",
    "FORM_STATE_SCHEMA",
    "ActionState",
    "FormStateError",
    "FormStateStore",
    "action_key",
    "artifact_entry",
    "entry_target",
    "file_entry",
    "form_state_path",
    "restore_preset",
    "restore_values",
    "usable_input_entries",
]

FORM_STATE_DIRNAME = ".lithocloud"
FORM_STATE_FILENAME = "form_state.json"
FORM_STATE_SCHEMA = 1

PathLike = Union[str, Path]


class FormStateError(ValueError):
    """The form state could not be written."""


def form_state_path(workspace: PathLike) -> Path:
    """``<workspace>/.lithocloud/form_state.json``."""
    return Path(workspace) / FORM_STATE_DIRNAME / FORM_STATE_FILENAME


def action_key(engine_id: str, action_id: str) -> str:
    """The key of one action in the file: ``<engine>/<action>``."""
    return "{0}/{1}".format(engine_id, action_id)


# --------------------------------------------------------------------------- #
# Input entries
# --------------------------------------------------------------------------- #


def artifact_entry(artifact_id: str) -> dict[str, str]:
    return {"artifact": str(artifact_id)}


def file_entry(path: PathLike) -> dict[str, str]:
    return {"file": str(path)}


def entry_target(entry: Any) -> "tuple[str, str] | None":
    """``("artifact", id)`` or ``("file", path)``; ``None`` for anything that is
    not a well-formed entry."""
    if not isinstance(entry, Mapping) or len(entry) != 1:
        return None
    (kind, target), = entry.items()
    if kind not in ("artifact", "file") or not isinstance(target, str) or not target:
        return None
    return kind, target


def usable_input_entries(stored: Any) -> "tuple[list[dict[str, str]], int]":
    """The entries of one stored slot that can still be offered, in order, and
    how many were dropped.

    *stored* is one entry or a list of entries. A malformed entry is dropped;
    so is a browsed file that no longer exists (the slot is then left without
    it). An artifact entry is kept as it is: whether the artifact still exists
    is the project's question, answered by whoever holds the artifact list.
    """
    items = stored if isinstance(stored, list) else [stored]
    kept: list[dict[str, str]] = []
    dropped = 0
    for item in items:
        target = entry_target(item)
        if target is None:
            dropped += 1
        elif target[0] == "file" and not Path(target[1]).is_file():
            dropped += 1
        else:
            kept.append({target[0]: target[1]})
    return kept, dropped


# --------------------------------------------------------------------------- #
# One action's state
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class ActionState:
    """What one action's form showed."""

    #: the chosen preset; ``None`` for an action without presets
    preset: "str | None" = None
    #: a field was edited after the preset was applied
    preset_modified: bool = False
    #: every field value, hidden ones included, as the widgets held them
    values: Mapping[str, Any] = field(default_factory=dict)
    #: slot key -> entry, or the ordered list of entries of a ``multiple`` slot
    inputs: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "preset": self.preset,
            "preset_modified": bool(self.preset_modified),
            "values": dict(self.values),
            "inputs": dict(self.inputs),
        }

    @classmethod
    def from_dict(cls, data: Any) -> "ActionState":
        """Tolerant of shape: a part of the wrong type reads as empty."""
        if not isinstance(data, Mapping):
            return cls()
        preset = data.get("preset")
        values = data.get("values")
        inputs = data.get("inputs")
        return cls(
            preset=preset if isinstance(preset, str) and preset else None,
            preset_modified=data.get("preset_modified") is True,
            values=dict(values) if isinstance(values, Mapping) else {},
            inputs=dict(inputs) if isinstance(inputs, Mapping) else {},
        )


# --------------------------------------------------------------------------- #
# Tolerant restore
# --------------------------------------------------------------------------- #


def restore_values(
    spec: ParamSpec,
    stored: Mapping[str, Any],
    base: "Mapping[str, Any] | None" = None,
) -> "tuple[dict[str, Any], int]":
    """A complete, valid set of values for *spec* from *stored*, and how many
    stored values were dropped.

    Every field starts at *base* (the values the form shows before anything is
    restored: the chosen preset over the params defaults; the params defaults
    when *base* is ``None``). A stored value replaces it when the field still
    exists and the value passes that field's own check. A key that is no
    longer a field is ignored; a value that no longer passes falls back to the
    base value. Both count as dropped.
    """
    merged = spec.defaults()
    if base is not None:
        merged.update({key: value for key, value in base.items() if key in spec})
    dropped = 0
    if not isinstance(stored, Mapping):
        return merged, 0
    for key, value in stored.items():
        if key not in spec:
            dropped += 1
            continue
        try:
            merged[key] = spec.field(key).check(value)
        except ParamsError:
            dropped += 1
    return merged, dropped


def restore_preset(
    names: Sequence[str], default: str, stored: "str | None"
) -> "tuple[str, int]":
    """The preset to show and whether the stored one was dropped (0 or 1).

    A stored preset that no longer exists falls back to *default*. Nothing
    stored (an action that gained presets since) is the default too, without
    counting as dropped.
    """
    if stored is None:
        return default, 0
    if stored in names:
        return stored, 0
    return default, 1


# --------------------------------------------------------------------------- #
# The store
# --------------------------------------------------------------------------- #


class FormStateStore:
    """The form states of one project.

    ``FormStateStore(workspace)`` reads ``<workspace>/.lithocloud/
    form_state.json`` once; :meth:`put` changes the copy in memory and
    :meth:`save` writes it. ``FormStateStore(None)`` is memory only (a panel
    without a project, tests): :meth:`save` then writes nothing.

    States of actions this session never shows are kept as they were read, so
    an engine that is not installed today loses nothing.
    """

    def __init__(self, workspace: "PathLike | None" = None) -> None:
        self.path: "Path | None" = None if workspace is None else form_state_path(workspace)
        #: why the file on disk was ignored (``None`` when it was read, or absent)
        self.problem: "str | None" = None
        self._actions: dict[str, dict[str, Any]] = {}
        self._writable = True
        if self.path is not None:
            self._load()

    # -- reading ------------------------------------------------------------ #

    def _load(self) -> None:
        assert self.path is not None
        try:
            data = read_json(self.path)
        except FileNotFoundError:
            return
        except (OSError, ValueError) as exc:
            self.problem = "{0}: unreadable, ignored - {1}".format(self.path, exc)
            return

        if not isinstance(data, Mapping):
            self.problem = "{0}: not a JSON object, ignored".format(self.path)
            return
        schema = data.get("schema")
        if schema != FORM_STATE_SCHEMA:
            newer = isinstance(schema, int) and not isinstance(schema, bool) and schema > FORM_STATE_SCHEMA
            # a newer LithoCloud wrote it: leave that file alone
            self._writable = not newer
            self.problem = "{0}: schema {1!r} is not {2}, ignored{3}".format(
                self.path, schema, FORM_STATE_SCHEMA,
                " and left as it is (form state is not saved in this session)" if newer else "",
            )
            return
        actions = data.get("actions")
        if not isinstance(actions, Mapping):
            self.problem = "{0}: 'actions' is not an object, ignored".format(self.path)
            return
        skipped = 0
        for key, state in actions.items():
            if isinstance(key, str) and isinstance(state, Mapping):
                self._actions[key] = dict(state)
            else:
                skipped += 1
        if skipped:
            self.problem = "{0}: {1} malformed action entr{2} ignored".format(
                self.path, skipped, "y" if skipped == 1 else "ies"
            )

    @property
    def writable(self) -> bool:
        """False for a memory-only store and for a file left to a newer schema."""
        return self.path is not None and self._writable

    def keys(self) -> tuple[str, ...]:
        return tuple(self._actions)

    def __contains__(self, key: object) -> bool:
        return key in self._actions

    def get(self, key: str) -> "ActionState | None":
        """The remembered state of ``<engine>/<action>``, or ``None``."""
        state = self._actions.get(key)
        return None if state is None else ActionState.from_dict(state)

    # -- writing ------------------------------------------------------------ #

    def put(self, key: str, state: ActionState) -> None:
        """Remember *state* (in memory; :meth:`save` writes it)."""
        self._actions[key] = state.to_dict()

    def forget(self, key: str) -> None:
        self._actions.pop(key, None)

    def to_dict(self) -> dict[str, Any]:
        return {"schema": FORM_STATE_SCHEMA, "actions": dict(self._actions)}

    def save(self) -> "Path | None":
        """Write the file atomically. Returns its path, or ``None`` when this
        store does not write (memory only, or a newer-schema file on disk).
        Raises :class:`FormStateError` when the write fails."""
        if not self.writable:
            return None
        assert self.path is not None
        try:
            return atomic_write_json(self.path, self.to_dict())
        except (OSError, TypeError, ValueError) as exc:
            raise FormStateError("cannot write {0} - {1}".format(self.path, exc)) from exc
