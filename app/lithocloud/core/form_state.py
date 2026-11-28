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
                                        "inputs": {"<slot key>": <entry> | [<entry>, ...] | null},
                                        "preset_user": "<name>"}}}

``preset_user`` (amendment A12, 2026-11-27: user presets) is written only
while one of the operator's own presets is chosen - ``preset`` is then its
base engine preset; an action showing an engine preset is recorded as
before. On restore the engine panel falls back to that base engine preset
with the remembered values and "(modified)" when the user preset is gone or
no longer fits, counted in its one-line note.

An input ``entry`` is ``{"artifact": "<artifact id>"}`` or
``{"file": "<absolute path>"}``; a ``multiple`` slot holds the ordered list.
``null`` records a slot the operator left empty: it stays empty when the
action is shown again. A slot that is absent was never recorded and is shown
as a fresh form shows it.

The file is a convenience record, so reading it is tolerant and never fatal:

* a missing file is an empty store; a corrupt or unreadable one is ignored and
  :attr:`FormStateStore.problem` says why (the shell reports it in the log).
  The next save replaces it;
* a file written by a newer schema is ignored too and is **not** overwritten;
* :meth:`FormStateStore.save` writes only the actions this store changed, over
  the file as it is on disk at that moment - two studios open on one project
  do not undo each other's records;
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

    *stored* is one entry, a list of entries, or ``None`` (a slot recorded as
    empty: nothing to offer, nothing dropped). A malformed entry is dropped;
    so is a browsed file that no longer exists or cannot be reached (the slot
    is then left without it). An artifact entry is kept as it is: whether the
    artifact still exists is the project's question, answered by whoever holds
    the artifact list.
    """
    if stored is None:
        return [], 0
    items = stored if isinstance(stored, list) else [stored]
    kept: list[dict[str, str]] = []
    dropped = 0
    for item in items:
        target = entry_target(item)
        if target is None:
            dropped += 1
        elif target[0] == "file" and not _is_file(target[1]):
            dropped += 1
        else:
            kept.append({target[0]: target[1]})
    return kept, dropped


def _is_file(path: str) -> bool:
    """Whether *path* is a file that can be seen right now. A path that cannot
    be examined (no permission, a drive that is not ready, a name the system
    refuses) counts as not there - restoring must never raise."""
    try:
        return Path(path).is_file()
    except (OSError, ValueError):
        return False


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
    #: amendment A12: the chosen user preset's name (``preset`` is then its
    #: base engine preset); ``None`` when an engine preset is chosen
    preset_user: "str | None" = None

    def to_dict(self) -> dict[str, Any]:
        out = {
            "preset": self.preset,
            "preset_modified": bool(self.preset_modified),
            "values": dict(self.values),
            "inputs": dict(self.inputs),
        }
        if self.preset_user is not None:
            out["preset_user"] = self.preset_user   # A12: only then - an engine preset's record is as before
        return out

    @classmethod
    def from_dict(cls, data: Any) -> "ActionState":
        """Tolerant of shape: a part of the wrong type reads as empty."""
        if not isinstance(data, Mapping):
            return cls()
        preset = data.get("preset")
        values = data.get("values")
        inputs = data.get("inputs")
        user = data.get("preset_user")
        return cls(
            preset=preset if isinstance(preset, str) and preset else None,
            preset_modified=data.get("preset_modified") is True,
            values=dict(values) if isinstance(values, Mapping) else {},
            inputs=dict(inputs) if isinstance(inputs, Mapping) else {},
            preset_user=user if isinstance(user, str) and user.strip() else None,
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

    :meth:`save` writes only what this store changed (:meth:`put`,
    :meth:`forget`), over the file as it is on disk at that moment. States of
    actions this session never shows are therefore kept - an engine that is not
    installed today loses nothing - and a second studio open on the same
    project keeps the records it saved meanwhile.
    """

    def __init__(self, workspace: "PathLike | None" = None) -> None:
        self.path: "Path | None" = None if workspace is None else form_state_path(workspace)
        #: why the file on disk was ignored (``None`` when it was read, or absent)
        self.problem: "str | None" = None
        self._actions: dict[str, dict[str, Any]] = {}
        #: keys put / forgotten since the last save
        self._changed: set[str] = set()
        self._forgotten: set[str] = set()
        self._writable = True
        if self.path is not None:
            actions, self.problem, newer = self._read()
            self._actions = actions or {}
            self._writable = not newer

    # -- reading ------------------------------------------------------------ #

    def _read(self) -> "tuple[dict[str, dict[str, Any]] | None, str | None, bool]":
        """``(actions, problem, newer)`` of the file on disk. *actions* is
        ``None`` when the file is absent or cannot be used (*problem* then says
        why, ``None`` for an absent file); *newer* is True for a file written by
        a later schema, which must be left alone."""
        assert self.path is not None
        try:
            data = read_json(self.path)
        except FileNotFoundError:
            return None, None, False
        except (OSError, ValueError) as exc:
            return None, "{0}: unreadable, ignored - {1}".format(self.path, exc), False

        if not isinstance(data, Mapping):
            return None, "{0}: not a JSON object, ignored".format(self.path), False
        schema = data.get("schema")
        if schema != FORM_STATE_SCHEMA:
            newer = (isinstance(schema, int) and not isinstance(schema, bool)
                     and schema > FORM_STATE_SCHEMA)
            return None, "{0}: schema {1!r} is not {2}, ignored{3}".format(
                self.path, schema, FORM_STATE_SCHEMA,
                " and left as it is (form state is not saved in this session)" if newer else "",
            ), newer
        actions = data.get("actions")
        if not isinstance(actions, Mapping):
            return None, "{0}: 'actions' is not an object, ignored".format(self.path), False
        kept: dict[str, dict[str, Any]] = {}
        skipped = 0
        for key, state in actions.items():
            if isinstance(key, str) and isinstance(state, Mapping):
                kept[key] = dict(state)
            else:
                skipped += 1
        problem = None
        if skipped:
            problem = "{0}: {1} malformed action entr{2} ignored".format(
                self.path, skipped, "y" if skipped == 1 else "ies"
            )
        return kept, problem, False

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
        """Remember *state* (in memory; :meth:`save` writes it). A state equal
        to the one already held changes nothing and is not written: a studio
        that only shows an action must not put its own, possibly older, copy
        over a record another studio saved meanwhile."""
        new = state.to_dict()
        if self._actions.get(key) == new:
            return
        self._actions[key] = new
        self._changed.add(key)
        self._forgotten.discard(key)

    def forget(self, key: str) -> None:
        self._actions.pop(key, None)
        self._changed.discard(key)
        self._forgotten.add(key)

    def to_dict(self) -> dict[str, Any]:
        return {"schema": FORM_STATE_SCHEMA, "actions": dict(self._actions)}

    def save(self) -> "Path | None":
        """Write the file atomically: the actions this store changed since its
        last save, over the file as it is on disk now (another studio may have
        saved its own records meanwhile; an unusable file is replaced by what
        this store holds). Returns the path, or ``None`` when this store does
        not write (memory only, or a newer-schema file on disk). Raises
        :class:`FormStateError` when the write fails."""
        if not self.writable:
            return None
        assert self.path is not None
        on_disk, _problem, newer = self._read()
        if newer:
            # a newer LithoCloud wrote the file since this store was opened
            self._writable = False
            return None
        merged = dict(self._actions if on_disk is None else on_disk)
        for key in self._changed:
            merged[key] = self._actions[key]
        for key in self._forgotten:
            merged.pop(key, None)
        try:
            # no retry (fix A): what is written was merged with the file as
            # read just now; written later it could undo another studio's
            # save, so a busy file fails and the next save merges again
            written = atomic_write_json(
                self.path, {"schema": FORM_STATE_SCHEMA, "actions": merged}, retry=False
            )
        except (OSError, TypeError, ValueError) as exc:
            raise FormStateError("cannot write {0} - {1}".format(self.path, exc)) from exc
        self._actions = merged
        self._changed.clear()
        self._forgotten.clear()
        return written
