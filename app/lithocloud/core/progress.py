"""Progress from a file the engine writes (amendment A8, 2026-11-24).

Pure Python, no Qt: the manifest's ``progress:`` block and a reader the job
panel polls. The shell learns no engine word here: the block maps the
shell's display slots to the keys of the engine's file, and every value is
shown as written.

::

    progress:
      file: "*/status.json"     # glob relative to the run folder ('**/' allowed);
                                # the newest matching file wins
      schema: status-1          # the file's "schema" value must equal this
      poll_ms: 1000             # 250..5000, default 1000
      fields:                   # display slot -> key in the file
        state: state            # required
        stage: phase
        step: activity
        sub: variant
        fraction: fraction      # a number 0..1; null or absent -> busy bar
        done: done
        total: total
        detail: note
        elapsed_s: seconds
        updated: written_at
      terminal: [done, error]   # state values after which polling stops
      stages: [prepare, compute, write]   # optional: "stage i of n"

Composed text slots (2026-11-25): ``step``, ``sub`` and ``detail`` may name
one key (as above) or give a LIST of templates, e.g.
``sub: ["{variant}", "pass {pass}", "({done} of {total})"]``. Each template
names one or more keys in braces; it is rendered only when every key it
names is present and not null, the values inserted as written; the rendered
templates are joined by one space (nothing rendered = no text). A template
without a key, with unbalanced braces or an empty key is a manifest error.

The file never decides a run's result - the exit code alone does. A missing,
partial, unreadable or wrong-schema file keeps the last good reading; the
reader never raises.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath, PurePosixPath
from typing import Any, Mapping, Sequence

__all__ = [
    "COMPOSABLE_SLOTS",
    "MAX_PROGRESS_BYTES",
    "POLL_MS_DEFAULT",
    "POLL_MS_MAX",
    "POLL_MS_MIN",
    "PROGRESS_SLOTS",
    "ProgressError",
    "ProgressReader",
    "ProgressSnapshot",
    "ProgressSpec",
    "as_written",
    "find_progress_file",
    "read_snapshot",
    "render_templates",
    "template_keys",
]

#: The shell's display slots, in the order the block lists them.
PROGRESS_SLOTS: tuple[str, ...] = (
    "state", "stage", "step", "sub", "fraction", "done", "total", "detail", "elapsed_s", "updated",
)
POLL_MS_MIN, POLL_MS_MAX, POLL_MS_DEFAULT = 250, 5_000, 1_000
#: the text slots that may be composed from a list of templates (2026-11-25)
COMPOSABLE_SLOTS: tuple[str, ...] = ("step", "sub", "detail")
_PLACEHOLDER = re.compile(r"\{([^{}]*)\}")


def as_written(value: Any) -> str:
    """A value of the file as text, unchanged: a string as it is, anything
    else as JSON writes it (numbers, true / false, lists). Never raises."""
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False)
    except Exception:  # noqa: BLE001 - too deep, not JSON: say so plainly
        try:
            return str(value)
        except Exception:  # noqa: BLE001
            return "(cannot be shown)"


def template_keys(template: Any) -> tuple[str, ...]:
    """The keys a template names in braces; raises :class:`ProgressError` for
    a template that is not a text, names no key, has unbalanced braces or an
    empty key."""
    if not isinstance(template, str) or not template.strip():
        raise ProgressError("a template must be a non-empty text, got {0!r}".format(template))
    keys = []
    for match in _PLACEHOLDER.finditer(template):
        key = match.group(1).strip()
        if not key:
            raise ProgressError("template {0!r} has an empty key in braces".format(template))
        keys.append(key)
    if "{" in _PLACEHOLDER.sub("", template) or "}" in _PLACEHOLDER.sub("", template):
        raise ProgressError("template {0!r} has unbalanced braces".format(template))
    if not keys:
        raise ProgressError(
            "template {0!r} names no key - put a key of the file in braces, e.g. \"K={{K}}\"".format(template)
        )
    return tuple(keys)


def render_templates(templates: Sequence[str], data: Mapping[str, Any]) -> str | None:
    """The templates whose every key is present and not null, the values
    inserted as written, joined by one space; None when none renders."""
    rendered = []
    for template in templates:
        keys = template_keys(template)
        if all(data.get(key) is not None for key in keys):
            rendered.append(_PLACEHOLDER.sub(lambda match: as_written(data[match.group(1).strip()]), template))
    return " ".join(rendered) if rendered else None
#: A progress file larger than this is not read (the last reading stays):
#: a status record is a few hundred bytes.
MAX_PROGRESS_BYTES = 1_000_000

_KEYS = ("file", "schema", "poll_ms", "fields", "terminal", "stages")


class ProgressError(ValueError):
    """A ``progress:`` block is invalid (the manifest names the action)."""


def _is_whole(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _text_list(value: Any, what: str, *, allow_empty: bool) -> tuple[str, ...]:
    if isinstance(value, str) or not isinstance(value, Sequence):
        raise ProgressError("'{0}' must be a list of texts".format(what))
    items = tuple(value)
    if not items and not allow_empty:
        raise ProgressError("'{0}' must not be empty - leave the key out for none".format(what))
    for item in items:
        if not isinstance(item, str) or not item.strip():
            raise ProgressError(
                "'{0}' must hold non-empty texts, got {1!r}".format(what, item)
            )
    if len(set(items)) != len(items):
        raise ProgressError("'{0}' lists a value twice".format(what))
    return items


def _check_glob(pattern: Any, key: str = "file") -> str:
    """A glob inside the run folder (the A8 rules); *key* names it in the
    refusal (A7's evidence globs use these rules too)."""
    if not isinstance(pattern, str) or not pattern.strip():
        raise ProgressError("'{0}' must be a non-empty glob, e.g. \"*/progress.json\"".format(key))
    pattern = pattern.strip()
    windows, posix = PureWindowsPath(pattern), PurePosixPath(pattern)
    rooted = windows.is_absolute() or bool(windows.drive) or pattern[:1] in ("/", "\\")
    if rooted or ".." in windows.parts or ".." in posix.parts:
        raise ProgressError(
            "'{1}' {0!r} must be relative to the run folder, inside it (no "
            "absolute path, no '..')".format(pattern, key)
        )
    parts = pattern.replace("\\", "/").split("/")
    if parts[-1] in ("", ".", "**"):
        raise ProgressError(
            "'{1}' {0!r} must end in a file name or a file-name pattern, e.g. "
            "\"*/status.json\" - it names a folder".format(pattern, key)
        )
    if any("**" in part and part != "**" for part in parts):
        # Path.glob refuses it with a ValueError at every poll (review REG-2)
        raise ProgressError(
            "'{1}' {0!r}: '**' must stand alone between slashes, e.g. "
            "\"**/status.json\"".format(pattern, key)
        )
    return pattern


@dataclass(frozen=True)
class ProgressSpec:
    """A validated ``progress:`` block."""

    file: str
    schema: Any
    #: (slot, the file's key) - or, for step / sub / detail, (slot, templates)
    fields: tuple[tuple[str, "str | tuple[str, ...]"], ...]
    terminal: tuple[str, ...]
    poll_ms: int = POLL_MS_DEFAULT
    stages: tuple[str, ...] | None = None

    @classmethod
    def from_dict(cls, data: Any) -> "ProgressSpec":
        if not isinstance(data, Mapping):
            raise ProgressError("must be a mapping of file, schema, fields, terminal ...")
        unknown = sorted(str(key) for key in data if key not in _KEYS)
        if unknown:
            raise ProgressError(
                "unknown key(s) {0} (allowed: {1})".format(", ".join(unknown), ", ".join(_KEYS))
            )
        for needed in ("file", "schema", "fields", "terminal"):
            if needed not in data:
                raise ProgressError("missing {0!r}".format(needed))

        pattern = _check_glob(data["file"])

        schema = data["schema"]
        if isinstance(schema, bool) or not (
            (isinstance(schema, str) and schema.strip()) or _is_whole(schema)
        ):
            raise ProgressError(
                "'schema' must be a non-empty text (or a whole number) that the "
                "file's \"schema\" value equals, got {0!r}".format(schema)
            )

        poll_ms = data.get("poll_ms", POLL_MS_DEFAULT)
        if not _is_whole(poll_ms) or not POLL_MS_MIN <= poll_ms <= POLL_MS_MAX:
            raise ProgressError(
                "'poll_ms' must be a whole number from {0} to {1}, got {2!r}".format(
                    POLL_MS_MIN, POLL_MS_MAX, poll_ms
                )
            )

        mapping = data["fields"]
        if not isinstance(mapping, Mapping) or not mapping:
            raise ProgressError("'fields' must map display slots to keys of the file")
        given: dict[str, "str | tuple[str, ...]"] = {}
        for slot, key in mapping.items():
            if slot not in PROGRESS_SLOTS:
                raise ProgressError(
                    "'fields' has an unknown display slot {0!r} (slots: {1})".format(
                        slot, ", ".join(PROGRESS_SLOTS)
                    )
                )
            if isinstance(key, list):
                if slot not in COMPOSABLE_SLOTS:
                    raise ProgressError(
                        "'fields': slot {0!r} must name one key of the file - only {1} may be a list of "
                        "templates, got {2!r}".format(slot, ", ".join(COMPOSABLE_SLOTS), key)
                    )
                if not key:
                    raise ProgressError(
                        "'fields': slot {0!r} must name a key of the file or give a non-empty list of "
                        "templates".format(slot)
                    )
                for template in key:
                    try:
                        template_keys(template)
                    except ProgressError as exc:
                        raise ProgressError("'fields': slot {0!r}: {1}".format(slot, exc)) from None
                given[slot] = tuple(key)
                continue
            if not isinstance(key, str) or not key.strip():
                raise ProgressError(
                    "'fields': slot {0!r} must name a key of the file, got {1!r}".format(slot, key)
                )
            given[slot] = key.strip()
        if "state" not in mapping:
            raise ProgressError("'fields' must map the slot 'state' (it is required)")
        fields = tuple((slot, given[slot]) for slot in PROGRESS_SLOTS if slot in given)

        terminal = _text_list(data["terminal"], "terminal", allow_empty=True)
        stages = None
        if data.get("stages") is not None:
            stages = _text_list(data["stages"], "stages", allow_empty=False)

        return cls(
            file=pattern, schema=schema, fields=fields, terminal=terminal,
            poll_ms=poll_ms, stages=stages,
        )

    def key(self, slot: str) -> str | None:
        """The file's key for *slot*, or None when the block does not map it
        to one key (unmapped, or composed from templates)."""
        given = dict(self.fields).get(slot)
        return given if isinstance(given, str) else None

    def templates(self, slot: str) -> tuple[str, ...] | None:
        """The templates *slot* is composed from, or None (one key, or unmapped)."""
        given = dict(self.fields).get(slot)
        return given if isinstance(given, tuple) else None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "file": self.file,
            "schema": self.schema,
            "poll_ms": self.poll_ms,
            "fields": {slot: list(given) if isinstance(given, tuple) else given for slot, given in self.fields},
            "terminal": list(self.terminal),
        }
        if self.stages is not None:
            out["stages"] = list(self.stages)
        return out


@dataclass(frozen=True)
class ProgressSnapshot:
    """One good reading: each slot mapped to one key holds the value as the
    file wrote it (None when the key is absent); a composed slot (step / sub /
    detail given as a list of templates) holds the rendered text, or None
    when no template rendered (review PROG-2)."""

    values: Mapping[str, Any] = field(default_factory=dict)
    path: Path | None = None
    mtime: float = 0.0

    def get(self, slot: str) -> Any:
        return self.values.get(slot)

    @property
    def state(self) -> Any:
        return self.values.get("state")

    def fraction(self) -> float | None:
        """The bar's fraction: a finite number from 0 to 1, else None (busy)."""
        value = self.values.get("fraction")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        if isinstance(value, float) and not math.isfinite(value):
            return None
        # a whole number compares exactly, however large (review REG-1)
        if not 0 <= value <= 1:
            return None
        return float(value)

    def counts(self) -> tuple[Any, Any] | None:
        """``(done, total)`` when both are numbers, else None."""
        done, total = self.values.get("done"), self.values.get("total")
        numbers = all(
            isinstance(v, (int, float)) and not isinstance(v, bool) for v in (done, total)
        )
        return (done, total) if numbers else None

    def stage_position(self, spec: ProgressSpec) -> tuple[int, int] | None:
        """``(i, n)`` for "stage i of n" when the stage is one of the block's
        stages, else None."""
        stage = self.values.get("stage")
        if spec.stages is None or not isinstance(stage, str) or stage not in spec.stages:
            return None
        return spec.stages.index(stage) + 1, len(spec.stages)

    def is_terminal(self, spec: ProgressSpec) -> bool:
        return isinstance(self.state, str) and self.state in spec.terminal


def find_progress_file(run_dir: Path, pattern: str) -> Path | None:
    """The newest file under *run_dir* matching *pattern* (by modification
    time, then by path), or None. Never raises."""
    newest: tuple[float, str, Path] | None = None
    try:
        for path in Path(run_dir).glob(pattern):
            try:
                stat = path.stat()
            except OSError:
                continue
            if not path.is_file():
                continue
            candidate = (stat.st_mtime, str(path), path)
            if newest is None or candidate[:2] > newest[:2]:
                newest = candidate
    except Exception:  # noqa: BLE001 - a status display never raises
        return None
    return newest[2] if newest else None


def read_snapshot(path: Path, spec: ProgressSpec) -> ProgressSnapshot | None:
    """Read *path* whole and close it; a good reading, or None for a file that
    is missing, too large, partial, not JSON, of another schema, or without a
    state. Never raises."""
    try:
        stat = path.stat()
        if stat.st_size > MAX_PROGRESS_BYTES:
            return None
        with open(path, "rb") as handle:
            raw = handle.read(MAX_PROGRESS_BYTES + 1)
        data = json.loads(raw.decode("utf-8-sig"))
    except Exception:  # noqa: BLE001 - missing, locked, partial, too deep: keep the last
        return None
    if not isinstance(data, dict) or data.get("schema") != spec.schema:
        return None
    if isinstance(spec.schema, int) and isinstance(data.get("schema"), bool):
        return None  # True == 1 in Python; a bool is never a schema number
    state_key = spec.key("state")
    if data.get(state_key) is None:
        return None
    try:
        values = {
            slot: render_templates(given, data) if isinstance(given, tuple) else data.get(given)
            for slot, given in spec.fields
        }
    except Exception:  # noqa: BLE001 - a reading that cannot be rendered keeps the last one
        return None
    return ProgressSnapshot(values=values, path=path, mtime=stat.st_mtime)


class ProgressReader:
    """Polled by the display: each :meth:`poll` looks for the newest matching
    file, reads it whole and keeps the last good reading. Once a reading's
    state is terminal, :attr:`finished` is True (the caller stops polling)."""

    def __init__(self, run_dir: Path, spec: ProgressSpec) -> None:
        self.run_dir = Path(run_dir)
        self.spec = spec
        self.last: ProgressSnapshot | None = None
        self.finished = False

    def poll(self) -> ProgressSnapshot | None:
        """Read once; return the last good reading (None until there is one)."""
        path = find_progress_file(self.run_dir, self.spec.file)
        if path is not None:
            snapshot = read_snapshot(path, self.spec)
            if snapshot is not None:
                self.last = snapshot
                if snapshot.is_terminal(self.spec):
                    self.finished = True
        return self.last
