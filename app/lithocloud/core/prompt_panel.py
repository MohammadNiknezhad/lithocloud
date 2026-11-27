"""The keys of the prompt panel (amendment A7, 2026-11-26).

Pure Python, no Qt: the meaning of the prompts-file keys V10 reserved -
``answers``, ``header`` / ``header_regex``, ``layout``, ``evidence``,
``evidence_command``, ``row_fill`` - their validation (every refusal names
the file, the entry and the key: the caller gives the prefix), and the rules
the panel applies to them: typed field values, the text an answer sends,
the answers a question line offers, the header it shows. The shell learns
no engine word: every text comes from the file.

::

    "answers": [
      {"label": "Refit with N",          # the button text
       "template": "k {n}",              # the text sent; {key} = a field;
                                         #   {{ and }} for braces; "" = Enter
       "fields": [{"key": "n", "label": "N", "type": "int", "min": 2, "max": 9}],
       "terminal": false,                # false: the same question comes back
       "enabled_when": "k N = refit",    # optional: offered only when the
                                         #   question line contains this text
       "proposal": true,                 # optional, at most one: the engine's
                                         #   own proposal
       "role": "stop"}],                 # optional (A15): only "stop" - listed
                                         #   last, under "Stop the run"
    "free_text": false,                  # optional (default true): false = no
                                         #   "Other answer..." line (a question
                                         #   a bad answer would crash)
    "header": "Set {set}", "header_regex": "set (?P<set>\\d+)",
    "layout": "decision",                # check | decision (default: the mode)
    "evidence": {"figures": ["**/*.png"], "tables": ["model/*.csv"]},
    "evidence_command": "{python} adapter.py evidence {prompt_id} --out {evidence_dir}",
    "row_fill": [{"file": "k_table.csv", "answer": "Adopt",
                  "map": {"method": "method", "K": "k"}}]

Field types: ``int`` and ``float`` (optional inclusive ``min`` / ``max``; a
float may make either bound exclusive with ``min_exclusive`` /
``max_exclusive``), ``choice`` (``choices``), ``text`` (one non-blank line)
and ``int_list`` (distinct integers split by ``separator``, default ",";
``min_items``, default 1; ``min`` / ``max`` per item). No field has a
default: the panel never fills one in.

Amendment A15 (2026-11-27): an answer may say ``"role": "stop"`` - it ends
the run (a quit). It is listed last, under "Stop the run", and is chosen and
sent like any answer; ``role`` takes no other value (the schema stays 1).
"""

from __future__ import annotations

import math
import re
import string
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from .manifest import FIXED_PLACEHOLDERS, JSON_FILE_PLACEHOLDER, PLACEHOLDER_RE, template_placeholders
from .progress import ProgressError, _check_glob

__all__ = [
    "ANSWER_KEYS",
    "EVIDENCE_KINDS",
    "FIELD_TYPES",
    "LAYOUTS",
    "PANEL_KEYS",
    "ROLES",
    "AnswerField",
    "EvidenceSpec",
    "PanelError",
    "PanelSpec",
    "PromptAnswer",
    "RowFill",
    "parse_panel_keys",
]

#: the keys an entry may carry for the panel (all optional)
PANEL_KEYS: tuple[str, ...] = (
    "answers", "header", "header_regex", "layout", "evidence", "evidence_command", "row_fill",
    "free_text",
)
LAYOUTS: tuple[str, ...] = ("check", "decision")
FIELD_TYPES: tuple[str, ...] = ("int", "float", "choice", "text", "int_list")
EVIDENCE_KINDS: tuple[str, ...] = ("figures", "tables", "records")
ANSWER_KEYS: tuple[str, ...] = (
    "label", "template", "fields", "terminal", "enabled_when", "proposal", "role",
)
#: A15: the values an answer's optional ``role`` may take
ROLES: tuple[str, ...] = ("stop",)
_FIELD_KEYS: tuple[str, ...] = (
    "key", "label", "type", "min", "max", "min_exclusive", "max_exclusive", "choices",
    "min_items", "separator",
)
#: which optional keys each field type takes
_TYPE_KEYS: dict[str, tuple[str, ...]] = {
    "int": ("min", "max"),
    "float": ("min", "max", "min_exclusive", "max_exclusive"),
    "choice": ("choices",),
    "text": (),
    "int_list": ("min", "max", "min_items", "separator"),
}
_ROW_FILL_KEYS: tuple[str, ...] = ("file", "answer", "map")
_INT_RE = re.compile(r"[+-]?[0-9]+\Z")
_FLOAT_RE = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z")
_KEY_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
#: a typed whole number longer than this is refused (Python refuses to read
#: more than 4300 digits; no engine needs that many)
_MAX_DIGITS = 100
#: an entry whose evidence_command names a folder after its id needs an id
#: that is a safe Windows folder name
_SAFE_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
_DEVICE_NAMES = frozenset(
    ["con", "prn", "aux", "nul"] + ["com%d" % i for i in range(1, 10)] + ["lpt%d" % i for i in range(1, 10)]
)
#: the placeholders an evidence_command may use besides {input:<key>}:
#: {evidence_dir} is <run_dir>/_evidence/<prompt_id>, made before the start
EVIDENCE_PLACEHOLDERS: tuple[str, ...] = FIXED_PLACEHOLDERS + ("prompt_id", "evidence_dir")
_FORMATTER = string.Formatter()


class PanelError(ValueError):
    """A panel key that cannot be used; the caller adds the file and entry."""


# --------------------------------------------------------------------------- #
# the models
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class AnswerField:
    """One typed field of an answer. No default: it starts empty."""

    key: str
    label: str
    type: str
    min: float | int | None = None
    max: float | int | None = None
    choices: tuple[str, ...] = ()
    min_items: int = 1
    separator: str = ","
    min_exclusive: bool = False
    max_exclusive: bool = False

    def parse(self, text: str) -> tuple[Any, str]:
        """The value of *text* typed into this field: ``(value, "")``, or
        ``(None, reason)`` when it cannot be sent. *value* is what the record
        keeps (int, float, str or a list of int)."""
        if self.type == "choice":
            if text in self.choices:
                return text, ""
            return None, "choose one of the offered values"
        if self.type == "text":
            if "\n" in text or "\r" in text:
                return None, "one line only"
            if not text.strip():
                return None, "type a text"
            return text, ""
        if self.type == "int_list":
            return self._parse_list(text)
        stripped = text.strip()
        if not stripped:
            return None, "type a value"
        if self.type == "int":
            if not _INT_RE.match(stripped):
                return None, "a whole number"
            if len(stripped) > _MAX_DIGITS:
                return None, "a whole number of at most {0} digits".format(_MAX_DIGITS)
            value: float | int = int(stripped)
        else:
            if not _FLOAT_RE.match(stripped):
                return None, "a number"
            value = float(stripped)
            if not math.isfinite(value):
                return None, "a finite number"
        problem = self._bounds(value)
        return (None, problem) if problem else (value, "")

    def sent_text(self, text: str) -> str:
        """What a valid *text* puts into the template: int, float and text as
        typed (int / float stripped), a choice as is, an int_list as its
        items joined by the separator."""
        if self.type in ("int", "float"):
            return text.strip()
        if self.type == "int_list":
            value, _ = self._parse_list(text)
            sep = self.separator if self.separator.strip() else " "
            return sep.join(str(item) for item in (value or []))
        return text

    def _bounds(self, value: float | int) -> str:
        if self.min is not None:
            if self.min_exclusive and value <= self.min:
                return "more than {0}".format(self.min)
            if value < self.min:
                return "at least {0}".format(self.min)
        if self.max is not None:
            if self.max_exclusive and value >= self.max:
                return "less than {0}".format(self.max)
            if value > self.max:
                return "at most {0}".format(self.max)
        return ""

    def _parse_list(self, text: str) -> tuple[Any, str]:
        if "\n" in text or "\r" in text:
            return None, "one line only"
        if self.separator.strip():
            items = [item.strip() for item in text.split(self.separator)]
        else:
            items = text.split()
        if items == [""]:
            items = []
        if any(not item for item in items):
            return None, "an empty item between separators"
        values: list[int] = []
        for item in items:
            if not _INT_RE.match(item):
                return None, "whole numbers separated by {0!r}".format(self.separator)
            if len(item) > _MAX_DIGITS:
                return None, "whole numbers of at most {0} digits".format(_MAX_DIGITS)
            number = int(item)
            problem = self._bounds(number)
            if problem:
                return None, "each item {0}".format(problem)
            if number in values:
                return None, "each value once ({0} is there twice)".format(number)
            values.append(number)
        if len(values) < self.min_items:
            return None, "at least {0} item{1}".format(self.min_items, "" if self.min_items == 1 else "s")
        return values, ""


@dataclass(frozen=True)
class PromptAnswer:
    """One answer the operator may give: a button and its fields."""

    label: str
    template: str
    fields: tuple[AnswerField, ...]
    terminal: bool
    enabled_when: str | None = None
    proposal: bool = False
    #: A15: "stop" (the answer ends the run) or None
    role: str | None = None

    @property
    def stops(self) -> bool:
        """A15: a stop answer - listed last, under "Stop the run"."""
        return self.role == "stop"

    def field(self, key: str) -> AnswerField:
        for item in self.fields:
            if item.key == key:
                return item
        raise KeyError(key)

    def offered(self, line: str) -> bool:
        """Offered on this question line (``enabled_when`` inside it, or none)."""
        return self.enabled_when is None or self.enabled_when in line

    def render(self, texts: Mapping[str, str]) -> str:
        """The text sent for these field texts (each valid: see
        :meth:`AnswerField.parse`)."""
        values = {item.key: item.sent_text(texts.get(item.key, "")) for item in self.fields}
        return self.template.format(**values)

    def values(self, texts: Mapping[str, str]) -> tuple[dict[str, Any], dict[str, str]]:
        """``(typed values, problems)`` for these field texts; *problems*
        maps a field key to its reason, empty when every field is valid."""
        values: dict[str, Any] = {}
        problems: dict[str, str] = {}
        for item in self.fields:
            value, problem = item.parse(texts.get(item.key, ""))
            if problem:
                problems[item.key] = problem
            else:
                values[item.key] = value
        return values, problems


@dataclass(frozen=True)
class EvidenceSpec:
    """Globs relative to the run folder, per kind of evidence."""

    figures: tuple[str, ...] = ()
    tables: tuple[str, ...] = ()
    records: tuple[str, ...] = ()

    def globs(self) -> tuple[tuple[str, str], ...]:
        """``(kind, glob)`` in display order: figures, tables, records."""
        return tuple((kind, pattern) for kind in EVIDENCE_KINDS for pattern in getattr(self, kind))


@dataclass(frozen=True)
class RowFill:
    """A row clicked in a table named *file* fills fields of an answer."""

    file: str
    answer: str
    map: tuple[tuple[str, str], ...]     # (column, field key)


@dataclass(frozen=True)
class PanelSpec:
    """An entry's panel keys, validated (all empty for a V10-style entry)."""

    answers: tuple[PromptAnswer, ...] = ()
    header: str | None = None
    header_regex: "re.Pattern[str] | None" = None
    layout: str = ""
    evidence: EvidenceSpec | None = None
    evidence_command: str | None = None
    row_fill: tuple[RowFill, ...] = ()
    #: False: no "Other answer..." line (only the typed answers can be sent)
    free_text: bool = True

    @property
    def has_panel(self) -> bool:
        return bool(self.answers)

    @property
    def declares_evidence(self) -> bool:
        return self.evidence is not None or self.evidence_command is not None

    @property
    def is_new_style(self) -> bool:
        """The entry uses a key of A7 (it gets the panel's room)."""
        return self.has_panel or self.declares_evidence

    def answer(self, label: str) -> PromptAnswer:
        for item in self.answers:
            if item.label == label:
                return item
        raise KeyError(label)

    def offered(self, line: str) -> tuple[PromptAnswer, ...]:
        """The answers this question line offers, in the order they are
        listed: file order, the stop answers last (A15)."""
        offered = [item for item in self.answers if item.offered(line)]
        return tuple([item for item in offered if not item.stops] + [item for item in offered if item.stops])

    def header_text(self, line: str) -> str | None:
        """The header for this question line: None when there is none or the
        regex does not match (never an error); a group that took no part is
        shown as ''."""
        if self.header is None or self.header_regex is None:
            return None
        match = self.header_regex.search(line)
        if match is None:
            return None
        groups = {name: (value if value is not None else "") for name, value in match.groupdict().items()}
        try:
            return self.header.format(**groups)
        except (KeyError, IndexError, ValueError):   # pragma: no cover - checked at load
            return None


# --------------------------------------------------------------------------- #
# validation
# --------------------------------------------------------------------------- #


def _fail(where: str, text: str) -> None:
    raise PanelError(where + text)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    if not (_is_int(value) or isinstance(value, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:                  # an integer too large for a float
        return False


def _one_line_text(raw: Any, where: str, *, blank_ok: bool) -> str:
    if not isinstance(raw, str):
        _fail(where, "must be a text, not {0!r}".format(raw))
    if "\n" in raw or "\r" in raw:
        _fail(where, "must be one line")
    if not blank_ok and not raw.strip():
        _fail(where, "is blank")
    return raw


def _unknown(raw: Mapping[str, Any], allowed: Sequence[str], where: str) -> None:
    unknown = sorted(set(raw) - set(allowed))
    if unknown:
        _fail(where, "unknown key {0!r} (allowed: {1})".format(unknown[0], ", ".join(allowed)))


def _format_fields(text: str, where: str) -> list[str]:
    """The {name} placeholders of a str.format text, in order; anything but a
    plain name ({x!r}, {x:5}, {x.y}, {0}) or an unbalanced brace is refused."""
    try:
        parsed = list(_FORMATTER.parse(text))
    except ValueError as exc:
        _fail(where, "{0!r} is not a valid template - {1} (write {{{{ or }}}} for a brace)".format(text, exc))
    names: list[str] = []
    for _literal, name, spec, conversion in parsed:
        if name is None:
            continue
        if not _KEY_RE.match(name) or spec or conversion:
            _fail(where, "{0!r}: {{{1}{2}{3}}} - a placeholder is a plain name in braces, e.g. {{n}}".format(
                text, name, "!" + conversion if conversion else "", ":" + spec if spec else ""))
        names.append(name)
    return names


def _parse_field(raw: Any, where: str) -> AnswerField:
    if not isinstance(raw, dict):
        _fail(where, "must be an object, not {0!r}".format(raw))
    _unknown(raw, _FIELD_KEYS, where)
    for key in ("key", "label", "type"):
        if key not in raw:
            _fail(where, "'{0}' is missing".format(key))
    key = raw["key"]
    if not isinstance(key, str) or not _KEY_RE.match(key):
        _fail(where, "'key' {0!r} must be a name of letters, digits and '_' (not starting with a digit)".format(key))
    where = where[:-2] + " (key {0!r}): ".format(key) if where.endswith(": ") else where
    label = _one_line_text(raw["label"], where + "'label' ", blank_ok=False)
    kind = raw["type"]
    if kind not in FIELD_TYPES:
        _fail(where, "'type' {0!r} is not one of {1}".format(kind, ", ".join(FIELD_TYPES)))
    for extra in set(raw) - {"key", "label", "type"}:
        if extra not in _TYPE_KEYS[kind]:
            _fail(where, "'{0}' does not apply to a {1} field".format(extra, kind))
    bounds: dict[str, float | int | None] = {"min": None, "max": None}
    for name in ("min", "max"):
        if name in raw:
            value = raw[name]
            ok = _is_int(value) if kind in ("int", "int_list") else _is_number(value)
            if not ok:
                _fail(where, "'{0}' must be {1}, not {2!r}".format(
                    name, "a whole number" if kind in ("int", "int_list") else "a finite number", value))
            bounds[name] = value
    if bounds["min"] is not None and bounds["max"] is not None and bounds["min"] > bounds["max"]:
        _fail(where, "'min' ({0}) is greater than 'max' ({1})".format(bounds["min"], bounds["max"]))
    exclusive: dict[str, bool] = {}
    for name, bound in (("min_exclusive", "min"), ("max_exclusive", "max")):
        value = raw.get(name, False)
        if not isinstance(value, bool):
            _fail(where, "'{0}' must be true or false, not {1!r}".format(name, value))
        if value and bounds[bound] is None:
            _fail(where, "'{0}' needs '{1}'".format(name, bound))
        exclusive[name] = value
    if (exclusive.get("min_exclusive") or exclusive.get("max_exclusive")) and bounds["min"] is not None \
            and bounds["max"] is not None and bounds["min"] == bounds["max"]:
        _fail(where, "no value is between 'min' and 'max' ({0}) once a bound is exclusive".format(bounds["min"]))
    choices: tuple[str, ...] = ()
    if kind == "choice":
        raw_choices = raw.get("choices")
        if not isinstance(raw_choices, list) or not raw_choices:
            _fail(where, "'choices' must be a non-empty list of texts")
        for item in raw_choices:
            if not isinstance(item, str) or not item.strip() or "\n" in item or "\r" in item:
                _fail(where, "'choices' {0!r}: every choice is a non-blank one-line text".format(item))
        if len(set(raw_choices)) != len(raw_choices):
            _fail(where, "'choices' lists a value twice")
        choices = tuple(raw_choices)
    min_items = 1
    separator = ","
    if kind == "int_list":
        if "min_items" in raw:
            min_items = raw["min_items"]
            if not _is_int(min_items) or min_items < 1:
                _fail(where, "'min_items' must be a whole number of at least 1, not {0!r}".format(min_items))
        if "separator" in raw:
            separator = raw["separator"]
            if not isinstance(separator, str) or separator == "" or "\n" in separator or "\r" in separator:
                _fail(where, "'separator' must be a one-line text, not {0!r}".format(separator))
            if any(ch.isdigit() or ch in "+-" for ch in separator):
                _fail(where, "'separator' {0!r} may not hold a digit, '+' or '-'".format(separator))
        if bounds["min"] is not None and bounds["max"] is not None and \
                min_items > bounds["max"] - bounds["min"] + 1:
            _fail(where, "no list of {0} distinct values fits between 'min' ({1}) and 'max' ({2})".format(
                min_items, bounds["min"], bounds["max"]))
    return AnswerField(
        key=key, label=label, type=kind, min=bounds["min"], max=bounds["max"],
        choices=choices, min_items=min_items, separator=separator,
        min_exclusive=exclusive.get("min_exclusive", False), max_exclusive=exclusive.get("max_exclusive", False),
    )


def _parse_answer(raw: Any, where: str) -> PromptAnswer:
    if not isinstance(raw, dict):
        _fail(where, "must be an object, not {0!r}".format(raw))
    _unknown(raw, ANSWER_KEYS, where)
    for key in ("label", "template", "terminal"):
        if key not in raw:
            _fail(where, "'{0}' is missing".format(key))
    label = _one_line_text(raw["label"], where + "'label' ", blank_ok=False)
    where = where[:-2] + " ({0!r}): ".format(label)
    template = _one_line_text(raw["template"], where + "'template' ", blank_ok=True)
    names = _format_fields(template, where + "'template' ")
    raw_fields = raw.get("fields", [])
    if not isinstance(raw_fields, list):
        _fail(where, "'fields' must be a list, not {0!r}".format(raw_fields))
    fields: list[AnswerField] = []
    for index, item in enumerate(raw_fields):
        parsed = _parse_field(item, where + "fields[{0}]: ".format(index))
        if any(other.key == parsed.key for other in fields):
            _fail(where, "fields[{0}]: duplicate key {1!r}".format(index, parsed.key))
        fields.append(parsed)
    keys = [item.key for item in fields]
    for name in names:
        if name not in keys:
            _fail(where, "'template' {0!r} uses {{{1}}}, which is not one of its fields ({2})".format(
                template, name, ", ".join(keys) or "none"))
    for key in keys:
        if key not in names:
            _fail(where, "field {0!r} is never used in 'template' {1!r}".format(key, template))
    terminal = raw["terminal"]
    if not isinstance(terminal, bool):
        _fail(where, "'terminal' must be true or false, not {0!r}".format(terminal))
    enabled_when = None
    if "enabled_when" in raw:
        enabled_when = _one_line_text(raw["enabled_when"], where + "'enabled_when' ", blank_ok=False)
    proposal = raw.get("proposal", False)
    if not isinstance(proposal, bool):
        _fail(where, "'proposal' must be true or false, not {0!r}".format(proposal))
    role = None
    if "role" in raw:
        role = raw["role"]
        if role not in ROLES:
            _fail(where, "'role' must be {0}, not {1!r}".format(
                " or ".join('"{0}"'.format(item) for item in ROLES), role))
    return PromptAnswer(
        label=label, template=template, fields=tuple(fields), terminal=terminal,
        enabled_when=enabled_when, proposal=proposal, role=role,
    )


def _parse_evidence(raw: Any, where: str) -> EvidenceSpec:
    where = where + "evidence: "
    if not isinstance(raw, dict):
        _fail(where, "must be an object {\"figures\": [...], \"tables\": [...], \"records\": [...]}")
    _unknown(raw, EVIDENCE_KINDS, where)
    if not raw:
        _fail(where, "names no globs - give figures, tables or records")
    kinds: dict[str, tuple[str, ...]] = {}
    for kind, patterns in raw.items():
        if not isinstance(patterns, list) or not patterns:
            _fail(where, "'{0}' must be a non-empty list of globs".format(kind))
        checked = []
        for pattern in patterns:
            try:
                checked.append(_check_glob(pattern, kind))
            except ProgressError as exc:
                _fail(where, str(exc))
        kinds[kind] = tuple(checked)
    return EvidenceSpec(**kinds)


def _check_command(
    template: Any,
    where: str,
    *,
    input_keys: "Sequence[str] | Mapping[str, bool] | None",
    no_params: bool,
) -> str:
    where = where + "evidence_command: "
    text = _one_line_text(template, where + "the template ", blank_ok=False)
    allowed = ", ".join("{" + name + "}" for name in EVIDENCE_PLACEHOLDERS) + ", {input:<key>}"
    for match in PLACEHOLDER_RE.finditer(text):
        name, arg = match.group(1), match.group(2)
        if name == "input":
            if arg is None:
                _fail(where, "'{input}' needs a key, e.g. {input:cloud}")
            if input_keys is not None and arg not in input_keys:
                _fail(where, "{{input:{0}}} names no input of this action (its inputs: {1})".format(
                    arg, ", ".join(input_keys) or "none"))
        elif arg is not None or name not in EVIDENCE_PLACEHOLDERS:
            if name == JSON_FILE_PLACEHOLDER:
                _fail(where, "'{json_file}' belongs to import_config only")
            _fail(where, "unknown placeholder {0!r} (allowed: {1})".format(match.group(0), allowed))
    multiple = {key for key, many in input_keys.items() if many} if isinstance(input_keys, Mapping) else set()
    for token in text.split():
        if PLACEHOLDER_RE.fullmatch(token):
            continue
        for match in PLACEHOLDER_RE.finditer(token):
            if match.group(1) == "input" and match.group(2) in multiple:
                _fail(where, "{{input:{0}}} is a multiple input - give it its own token, not {1!r}".format(
                    match.group(2), token))
    used = template_placeholders(text)
    if "run_dir" not in used and "evidence_dir" not in used:
        _fail(where, "uses neither {evidence_dir} nor {run_dir} - the command must be told where to "
              "write evidence.json")
    if "params_file" in used and no_params:
        _fail(where, "uses {params_file} but the action declares no params file")
    return text


def _safe_id(entry_id: str) -> bool:
    if not _SAFE_ID_RE.match(entry_id) or entry_id.endswith("."):
        return False
    return entry_id.split(".")[0].lower() not in _DEVICE_NAMES


def _parse_row_fill(raw: Any, where: str, answers: Sequence[PromptAnswer]) -> tuple[RowFill, ...]:
    where = where + "row_fill"
    if not isinstance(raw, list) or not raw:
        _fail(where + ": ", "must be a non-empty list of {\"file\", \"answer\", \"map\"}")
    if not answers:
        _fail(where + ": ", "needs 'answers' - it fills fields of one of them")
    items: list[RowFill] = []
    for index, item in enumerate(raw):
        at = "{0}[{1}]: ".format(where, index)
        if not isinstance(item, dict):
            _fail(at, "must be an object, not {0!r}".format(item))
        _unknown(item, _ROW_FILL_KEYS, at)
        for key in _ROW_FILL_KEYS:
            if key not in item:
                _fail(at, "'{0}' is missing".format(key))
        file_name = _one_line_text(item["file"], at + "'file' ", blank_ok=False)
        if "/" in file_name or "\\" in file_name:
            _fail(at, "'file' {0!r} is a file name, without a folder".format(file_name))
        label = _one_line_text(item["answer"], at + "'answer' ", blank_ok=False)
        answer = next((a for a in answers if a.label == label), None)
        if answer is None:
            _fail(at, "'answer' {0!r} is not the label of one of the answers ({1})".format(
                label, ", ".join(a.label for a in answers)))
        mapping = item["map"]
        if not isinstance(mapping, dict) or not mapping:
            _fail(at, "'map' must be a non-empty object {\"<column>\": \"<field key>\"}")
        pairs: list[tuple[str, str]] = []
        for column, key in mapping.items():
            if not column.strip():
                _fail(at, "'map' has a blank column name")
            if not isinstance(key, str) or not any(f.key == key for f in answer.fields):
                _fail(at, "'map' {0!r}: {1!r} is not a field of the answer {2!r} ({3})".format(
                    column, key, label, ", ".join(f.key for f in answer.fields) or "no fields"))
            pairs.append((column, key))
        items.append(RowFill(file=file_name, answer=label, map=tuple(pairs)))
    return tuple(items)


def parse_panel_keys(
    raw: Mapping[str, Any],
    where: str,
    *,
    entry_id: str,
    mode: str,
    input_keys: "Sequence[str] | Mapping[str, bool] | None" = None,
    no_params: bool = False,
) -> PanelSpec:
    """Validate the panel keys of one prompts entry *raw*; *where* is the
    entry's prefix ("<file>: prompts[i] (id 'x'): "). Raises
    :class:`PanelError`. *input_keys* - the action's inputs, as keys or as
    {key: multiple} - checks an ``{input:<key>}`` of the evidence command
    when given (a multiple input must be its own token, as in A11);
    *no_params* refuses its ``{params_file}``."""
    present = [key for key in PANEL_KEYS if key in raw]
    if not present:
        return PanelSpec()
    if mode not in LAYOUTS:
        _fail(where, "'{0}' applies to check and decision entries only, not to an {1} entry".format(
            present[0], mode))

    answers: tuple[PromptAnswer, ...] = ()
    if "answers" in raw:
        items = raw["answers"]
        if not isinstance(items, list) or not items:
            _fail(where, "'answers' must be a non-empty list")
        parsed: list[PromptAnswer] = []
        for index, item in enumerate(items):
            answer = _parse_answer(item, where + "answers[{0}]: ".format(index))
            if any(other.label == answer.label for other in parsed):
                _fail(where, "answers[{0}]: duplicate label {1!r}".format(index, answer.label))
            parsed.append(answer)
        if sum(1 for item in parsed if item.proposal) > 1:
            _fail(where, "'answers': more than one answer is the proposal - at most one may be")
        answers = tuple(parsed)

    header = header_regex = None
    if ("header" in raw) != ("header_regex" in raw):
        _fail(where, "'header' and 'header_regex' go together - give both or neither")
    if "header" in raw:
        header = _one_line_text(raw["header"], where + "'header' ", blank_ok=False)
        pattern = raw["header_regex"]
        if not isinstance(pattern, str) or not pattern:
            _fail(where, "'header_regex' must be a non-empty text")
        try:
            header_regex = re.compile(pattern)
        except (re.error, OverflowError, RecursionError) as exc:
            _fail(where, "'header_regex' {0!r} is not a valid regular expression - {1}".format(pattern, exc))
        groups = set(header_regex.groupindex)
        for name in _format_fields(header, where + "'header' "):
            if name not in groups:
                _fail(where, "'header' uses {{{0}}}, which is not a named group of 'header_regex' "
                      "({1})".format(name, ", ".join(sorted(groups)) or "it has none"))

    layout = mode
    if "layout" in raw:
        layout = raw["layout"]
        if layout not in LAYOUTS:
            _fail(where, "'layout' {0!r} is not one of {1}".format(layout, ", ".join(LAYOUTS)))

    evidence = _parse_evidence(raw["evidence"], where) if "evidence" in raw else None

    command = None
    if "evidence_command" in raw:
        command = _check_command(raw["evidence_command"], where, input_keys=input_keys, no_params=no_params)
        if not _safe_id(entry_id):
            _fail(where, "evidence_command: the entry's id {0!r} names its evidence folder - use letters, "
                  "digits, '.', '_' or '-' (up to 64, not ending in '.', not a device name such as "
                  "CON)".format(entry_id))

    row_fill: tuple[RowFill, ...] = ()
    if "row_fill" in raw:
        row_fill = _parse_row_fill(raw["row_fill"], where, answers)

    free_text = raw.get("free_text", True)
    if not isinstance(free_text, bool):
        _fail(where, "'free_text' must be true or false, not {0!r}".format(free_text))
    if not free_text and not answers:
        _fail(where, "'free_text': false needs 'answers' - without them the free line is the only way to answer")

    return PanelSpec(
        answers=answers, header=header, header_regex=header_regex, layout=layout,
        evidence=evidence, evidence_command=command, row_fill=row_fill, free_text=free_text,
    )
