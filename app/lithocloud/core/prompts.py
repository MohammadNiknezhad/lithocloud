"""The prompts file of a driven action (amendment A6, 2026-11-26).

Pure Python, no Qt. An interactive action may declare ``prompts: <file>``
(relative to the engine folder); the studio then runs it over pipes instead
of a console window, recognises the engine's questions by text the file
names, answers the routine ones and shows the others to the operator. The
shell learns no engine word here: the file holds every text.

::

    {"schema": 1,
     "settle_ms": 800,          # optional (default 800): quiet time before an
                                #   unterminated line counts as a question
     "unknown_ms": 3000,        # optional (default 3000): quiet time before an
                                #   unterminated line no entry knows is shown
     "prompts": [
       {"id": "grid",           # unique
        "anchor": "default grid",   # text searched INSIDE the unterminated
                                #   last line (never only at its end)
        "mode": "auto",         # auto | check | decision
        "answer": "",           # auto only, required there: the text sent
                                #   ("" = the engine's own Enter)
        "auto_if": {"param": "accept_mapping", "answer": "y"},
                                # check only, optional: when that bool run
                                #   option is true, answer by itself
        "title": "...", "help": "..."}]}

Rules: ``settle_ms`` and ``unknown_ms`` are whole numbers of milliseconds,
1 to 600000, and ``unknown_ms`` is not shorter than ``settle_ms``. An anchor
is one line of non-blank text; an answer is one line (the studio adds the
line break). Two entries may share an anchor only when they are otherwise
identical (their ids aside) - the first entry in file order whose anchor is
in the line answers it, so an entry whose anchor holds an earlier entry's
anchor could never match and is refused. An ``auto_if`` names a bool
field of the action's params file, so an action without one cannot use
it. Every refusal names the file and, inside ``prompts``, the entry.

Amendment A7 (2026-11-26) gives the keys V10 reserved their meaning on a
check or decision entry - ``answers``, ``header`` / ``header_regex``,
``layout``, ``evidence``, ``evidence_command``, ``row_fill`` (the prompt
panel; core/prompt_panel.py). They belong on an entry: at the top level
they are refused ("'layout' belongs on an entry"); any other unknown key
is refused too.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Mapping, Sequence, Union

#: the action's inputs: their keys, or {key: multiple}
InputKeys = Union[Sequence[str], Mapping[str, bool]]

from ._util import read_json
from .prompt_panel import PANEL_KEYS, PanelError, PanelSpec, parse_panel_keys

if TYPE_CHECKING:                       # pragma: no cover - typing only
    from .params import ParamSpec

__all__ = [
    "DEFAULT_SETTLE_MS",
    "DEFAULT_UNKNOWN_MS",
    "MAX_QUIET_MS",
    "PROMPTS_SCHEMA_VERSION",
    "PROMPT_MODES",
    "RESERVED_PROMPT_KEYS",
    "AutoIf",
    "PromptEntry",
    "PromptSpec",
    "PromptsError",
    "load_prompts",
    "parse_prompts",
]

PathLike = Union[str, Path]

PROMPTS_SCHEMA_VERSION = 1
PROMPT_MODES: tuple[str, ...] = ("auto", "check", "decision")
#: V10's reserved keys: on an entry they have their A7 meaning
#: (core/prompt_panel.py); at the top level they are refused
RESERVED_PROMPT_KEYS: tuple[str, ...] = (
    "answers", "evidence", "evidence_command", "row_fill", "header_regex", "layout",
)
DEFAULT_SETTLE_MS = 800
DEFAULT_UNKNOWN_MS = 3000
MAX_QUIET_MS = 600_000

_TOP_KEYS = ("schema", "settle_ms", "unknown_ms", "prompts")
_ENTRY_KEYS = ("id", "anchor", "mode", "answer", "auto_if", "title", "help") + PANEL_KEYS
_AUTO_IF_KEYS = ("param", "answer")


class PromptsError(ValueError):
    """A prompts file that cannot be used; the message names the file and
    the entry."""


@dataclass(frozen=True)
class AutoIf:
    """A check entry's own answer, sent when a bool run option is true."""

    param: str
    answer: str


@dataclass(frozen=True)
class PromptEntry:
    """One question the engine may ask."""

    id: str
    anchor: str
    mode: str
    #: mode auto: the text sent ("" = Enter); None for check / decision
    answer: str | None = None
    #: mode check only: the run option that answers it by itself
    auto_if: AutoIf | None = None
    title: str = ""
    help: str = ""
    #: A7: the prompt panel's keys (empty for a V10-style entry)
    panel: PanelSpec = field(default_factory=PanelSpec)


@dataclass(frozen=True)
class PromptSpec:
    """A validated prompts file."""

    path: Path | None
    settle_ms: int
    unknown_ms: int
    entries: tuple[PromptEntry, ...]

    def match(self, line: str) -> PromptEntry | None:
        """The first entry, in file order, whose anchor is inside *line*."""
        for entry in self.entries:
            if entry.anchor in line:
                return entry
        return None

    def auto_answer(self, entry: PromptEntry | None, params: Mapping[str, Any]) -> str | None:
        """The answer the studio sends by itself for *entry*, or None when
        the operator must answer: an auto entry's answer; a check entry's
        ``auto_if`` answer when that run option is exactly ``True`` in
        *params* (the run's params.json values). Never for a decision or an
        unknown question."""
        if entry is None:
            return None
        if entry.mode == "auto":
            return entry.answer
        if entry.mode == "check" and entry.auto_if is not None:
            if params.get(entry.auto_if.param) is True:
                return entry.auto_if.answer
        return None


# --------------------------------------------------------------------------- #
# validation
# --------------------------------------------------------------------------- #


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _one_line(text: str) -> bool:
    return "\n" not in text and "\r" not in text


def _quiet_ms(data: Mapping[str, Any], key: str, default: int, where: str) -> int:
    if key not in data:
        return default
    value = data[key]
    if not _is_int(value) or not 1 <= value <= MAX_QUIET_MS:
        raise PromptsError(
            "{0}{1} must be a whole number of milliseconds from 1 to {2}, not {3!r}".format(
                where, key, MAX_QUIET_MS, value
            )
        )
    return value


def _text(entry: Mapping[str, Any], key: str, where: str, *, required: bool) -> str | None:
    if key not in entry:
        if required:
            raise PromptsError("{0}'{1}' is missing".format(where, key))
        return None
    value = entry[key]
    if not isinstance(value, str):
        raise PromptsError("{0}'{1}' must be a text, not {2!r}".format(where, key, value))
    return value


def _check_answer(value: str, where: str, key: str) -> str:
    if not _one_line(value):
        raise PromptsError(
            "{0}'{1}' must be one line - the studio adds the line break itself".format(where, key)
        )
    return value


def _parse_auto_if(
    raw: Any, where: str, params: "ParamSpec | None", no_params: bool
) -> AutoIf:
    where = where + "auto_if: "
    if not isinstance(raw, dict):
        raise PromptsError(
            "{0}must be an object {{\"param\": ..., \"answer\": ...}}, not {1!r}".format(where, raw)
        )
    unknown = sorted(set(raw) - set(_AUTO_IF_KEYS))
    if unknown:
        raise PromptsError(
            "{0}unknown key {1!r} (allowed: {2})".format(where, unknown[0], ", ".join(_AUTO_IF_KEYS))
        )
    param = _text(raw, "param", where, required=True)
    if not param.strip():
        raise PromptsError("{0}'param' is blank - name a bool field of the params file".format(where))
    answer = _check_answer(_text(raw, "answer", where, required=True), where, "answer")
    if no_params:
        raise PromptsError(
            "{0}the action declares no params file - 'param' must name one of its bool "
            "fields (a run option)".format(where)
        )
    if params is not None:
        if param not in params:
            raise PromptsError(
                "{0}'param' {1!r} is not a field of the action's params file".format(where, param)
            )
        kind = params.field(param).type
        if kind != "bool":
            raise PromptsError(
                "{0}'param' {1!r} is a {2} field - it must be a bool field (a run "
                "option that is true or false)".format(where, param, kind)
            )
    return AutoIf(param=param, answer=answer)


def _parse_entry(
    raw: Any,
    index: int,
    source: str,
    params: "ParamSpec | None",
    no_params: bool,
    inputs: "InputKeys | None" = None,
) -> PromptEntry:
    where = "{0}: prompts[{1}]".format(source, index)
    if not isinstance(raw, dict):
        raise PromptsError("{0}: must be an object, not {1!r}".format(where, raw))
    if isinstance(raw.get("id"), str) and raw["id"].strip():
        where += " (id {0!r})".format(raw["id"])
    where += ": "

    unknown = sorted(set(raw) - set(_ENTRY_KEYS))
    if unknown:
        raise PromptsError(
            "{0}unknown key {1!r} (allowed: {2})".format(where, unknown[0], ", ".join(_ENTRY_KEYS))
        )

    entry_id = _text(raw, "id", where, required=True)
    if not entry_id.strip():
        raise PromptsError("{0}'id' is blank".format(where))
    anchor = _text(raw, "anchor", where, required=True)
    if not anchor.strip():
        raise PromptsError("{0}'anchor' is blank - it must name text inside the question".format(where))
    if not _one_line(anchor):
        raise PromptsError(
            "{0}'anchor' must be one line - it is searched inside the question's own line".format(where)
        )
    mode = _text(raw, "mode", where, required=True)
    if mode not in PROMPT_MODES:
        raise PromptsError(
            "{0}'mode' {1!r} is not one of {2}".format(where, mode, ", ".join(PROMPT_MODES))
        )

    answer: str | None = None
    if mode == "auto":
        answer = _text(raw, "answer", where, required=True)
        _check_answer(answer, where, "answer")
    elif "answer" in raw:
        raise PromptsError(
            "{0}'answer' applies to mode auto only - a {1} question is answered by the "
            "operator".format(where, mode)
        )

    auto_if: AutoIf | None = None
    if "auto_if" in raw:
        if mode != "check":
            raise PromptsError(
                "{0}'auto_if' applies to mode check only, not {1}".format(where, mode)
            )
        auto_if = _parse_auto_if(raw["auto_if"], where, params, no_params)

    title = _text(raw, "title", where, required=False)
    help_text = _text(raw, "help", where, required=False)
    try:
        panel = parse_panel_keys(
            raw, where, entry_id=entry_id, mode=mode, input_keys=inputs, no_params=no_params
        )
    except PanelError as exc:
        raise PromptsError(str(exc)) from exc
    return PromptEntry(
        id=entry_id,
        anchor=anchor,
        mode=mode,
        answer=answer,
        auto_if=auto_if,
        title=title if title is not None and title.strip() else entry_id,
        help=help_text or "",
        panel=panel,
    )


def parse_prompts(
    data: Any,
    *,
    source: str,
    path: Path | None = None,
    params: "ParamSpec | None" = None,
    no_params: bool = False,
    inputs: "InputKeys | None" = None,
) -> PromptSpec:
    """Validate a parsed prompts file. *source* names it in every message;
    *params*, when given, is the action's params spec: an ``auto_if`` must
    name one of its bool fields. *no_params* says the action has no params
    file: an ``auto_if`` is then refused (it could never answer), and so is
    an evidence command's ``{params_file}``. *inputs*, when given, are the
    action's input keys: an evidence command's ``{input:<key>}`` must name
    one (A7)."""
    if not isinstance(data, dict):
        raise PromptsError("{0}: must be a JSON object, not {1}".format(source, type(data).__name__))
    where = "{0}: ".format(source)
    misplaced = [key for key in PANEL_KEYS if key in data]
    if misplaced:
        raise PromptsError(
            "{0}{1!r} belongs on an entry (in 'prompts'), not at the top level".format(where, misplaced[0])
        )
    unknown = sorted(set(data) - set(_TOP_KEYS))
    if unknown:
        raise PromptsError(
            "{0}unknown key {1!r} (allowed: {2})".format(where, unknown[0], ", ".join(_TOP_KEYS))
        )
    if "schema" not in data:
        raise PromptsError("{0}'schema' is missing (expected {1})".format(where, PROMPTS_SCHEMA_VERSION))
    if not _is_int(data["schema"]) or data["schema"] != PROMPTS_SCHEMA_VERSION:
        raise PromptsError(
            "{0}schema {1!r} is not supported (expected {2})".format(
                where, data["schema"], PROMPTS_SCHEMA_VERSION
            )
        )
    settle_ms = _quiet_ms(data, "settle_ms", DEFAULT_SETTLE_MS, where)
    unknown_ms = _quiet_ms(data, "unknown_ms", DEFAULT_UNKNOWN_MS, where)
    if unknown_ms < settle_ms:
        raise PromptsError(
            "{0}unknown_ms ({1}) is shorter than settle_ms ({2}) - a question no entry knows "
            "would be shown before a known one has settled".format(where, unknown_ms, settle_ms)
        )
    if "prompts" not in data:
        raise PromptsError("{0}'prompts' is missing (a list of questions)".format(where))
    raw_entries = data["prompts"]
    if not isinstance(raw_entries, list):
        raise PromptsError("{0}'prompts' must be a list, not {1!r}".format(where, raw_entries))

    entries: list[PromptEntry] = []
    by_id: dict[str, int] = {}
    by_anchor: dict[str, int] = {}
    for index, raw in enumerate(raw_entries):
        entry = _parse_entry(raw, index, source, params, no_params, inputs)
        if entry.id in by_id:
            raise PromptsError(
                "{0}: prompts[{1}] (id {2!r}): duplicate id - prompts[{3}] has it too".format(
                    source, index, entry.id, by_id[entry.id]
                )
            )
        by_id[entry.id] = index
        if entry.anchor in by_anchor:
            first = by_anchor[entry.anchor]
            if _without_id(raw_entries[first]) != _without_id(raw):
                raise PromptsError(
                    "{0}: prompts[{1}] (id {2!r}): anchor {3!r} is also prompts[{4}]'s - two "
                    "entries may share an anchor only when they are otherwise identical".format(
                        source, index, entry.id, entry.anchor, first
                    )
                )
        else:
            by_anchor[entry.anchor] = index
        for earlier_index, earlier in enumerate(entries):
            if earlier.anchor != entry.anchor and earlier.anchor in entry.anchor:
                raise PromptsError(
                    "{0}: prompts[{1}] (id {2!r}): can never match - prompts[{3}]'s anchor "
                    "{4!r} is inside its anchor {5!r}, and the first entry in file order "
                    "wins".format(source, index, entry.id, earlier_index, earlier.anchor, entry.anchor)
                )
        entries.append(entry)
    return PromptSpec(
        path=path,
        settle_ms=settle_ms,
        unknown_ms=unknown_ms,
        entries=tuple(entries),
    )


def _without_id(raw: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in raw.items() if key != "id"}


def load_prompts(
    path: PathLike,
    *,
    params: "ParamSpec | None" = None,
    no_params: bool = False,
    inputs: "InputKeys | None" = None,
) -> PromptSpec:
    """Load and validate one prompts file (see the module docstring and
    :func:`parse_prompts` for *params*, *no_params* and *inputs*)."""
    path = Path(path)
    try:
        data = read_json(path)
    except FileNotFoundError as exc:
        raise PromptsError("{0}: no such prompts file".format(path)) from exc
    except ValueError as exc:            # invalid JSON or not UTF-8
        raise PromptsError(str(exc) if str(path) in str(exc) else "{0}: {1}".format(path, exc)) from exc
    except OSError as exc:
        raise PromptsError("{0}: cannot be read - {1}".format(path, exc)) from exc
    return parse_prompts(
        data, source=str(path), path=path.resolve(), params=params, no_params=no_params,
        inputs=inputs,
    )
