"""The engine's own check before a run, and its reader of a config file
(amendment A11, 2026-11-25).

An action may declare two command templates in ``engine.yaml`` -
``preflight`` and ``import_config`` (core/manifest.py). The shell runs them in
a fresh scratch folder, ``{run_dir}``, and reads back one small UTF-8 JSON
file the command writes there. This module holds everything about that
exchange that needs no Qt: the scratch folders, reading the files, and the
two contracts. The shell learns no engine word here - every check, every
config and every reading of a config is the engine's.

``preflight`` writes ``preflight.json``::

    {"ok": bool,
     "errors":   [text, ...],
     "warnings": [{"text": text,
                   "fix": {"label": text, "set": {param_key: value, ...}}?}, ...],
     "notes":    [text, ...],
     "config_file": "<a file in {run_dir}>"?}

``import_config`` writes ``import.json``::

    {"values": {param_key: value, ...}, "notes": [text, ...]}   or   {"error": text}

Rules (Mohammad's decisions of 2026-11-25 are marked M):

* Unknown keys are ignored; ``null`` is the same as a key left out.
* ``ok`` must agree with ``errors``: false with at least one error, true with
  none (M). When ``ok`` is false and ``errors`` is a good list, the errors
  stand even if another part of the file is malformed - the run stays
  blocked and the malformed part is named (M, "errors win").
* Anything else that does not match - and a missing file, text that is not
  UTF-8, a key given twice, a lone surrogate, NaN or a number too large for a
  float (a decimal or a whole number) - is a :class:`ContractError`, which the
  shell reports as "the check could not run"; it never raises past it. Errors
  win over these too: :func:`load_preflight` reads such a file once more,
  leniently, for ``ok`` false and its errors.
* A fix's ``set`` and an import's ``values`` are checked against the action's
  params like a preset's values: a fix that fails is not offered and its
  warning says why; an import that fails is refused whole, every bad key named
  (M). An import's ``"preset"`` - the shell's own record key in a run's
  params.json (A4), not a parameter - is dropped (M).
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath
from typing import Any, Mapping, Union

from .form_state import FORM_STATE_DIRNAME
from .params import PRESET_FIELD_KEY, ParamSpec

__all__ = [
    "CHECKS_DIRNAME",
    "CHECK_KINDS",
    "IMPORT_NAME",
    "MAX_CONFIG_BYTES",
    "MAX_RESULT_BYTES",
    "PREFLIGHT_NAME",
    "STALE_AFTER_S",
    "CheckWarning",
    "ContractError",
    "Fix",
    "ImportResult",
    "PreflightResult",
    "checks_root",
    "make_check_dir",
    "load_import",
    "load_preflight",
    "parse_import",
    "parse_preflight",
    "purge_stale_check_dirs",
    "read_config_bytes",
    "read_contract_file",
    "remove_check_dir",
]

PathLike = Union[str, Path]

#: The file a ``preflight`` command writes into its ``{run_dir}``.
PREFLIGHT_NAME = "preflight.json"
#: The file an ``import_config`` command writes into its ``{run_dir}``.
IMPORT_NAME = "import.json"
#: A larger answer file is not read (a runaway command must not fill the
#: studio's memory): the check could not run.
MAX_RESULT_BYTES = 4 * 1024 * 1024
#: A larger config file is neither shown nor exported by the config view.
MAX_CONFIG_BYTES = 16 * 1024 * 1024

#: The scratch folders live in ``<workspace>/.lithocloud/checks/``, one per
#: call, named ``<kind>-<random>``.
CHECKS_DIRNAME = "checks"
CHECK_KINDS: tuple[str, ...] = ("preflight", "preview", "import")
#: A scratch folder left behind (the studio was killed, or Windows still held
#: a file of a killed command) is removed by a later call once it is this old
#: - a day, so a call of a second studio on the same project is never touched.
STALE_AFTER_S = 24 * 3600


class ContractError(ValueError):
    """The answer file is missing, unreadable or does not match the contract.
    The message is one line saying why; the shell shows it as the reason the
    check could not run.

    For a file refused for a token JSON allows but the contract does not (NaN,
    a number too large, a key given twice, a lone surrogate), :attr:`loose` is
    the file read leniently - None otherwise - and :attr:`loose_twice` the
    keys it gives twice, so that the engine's errors can still win."""

    def __init__(self, message: str, *, loose: Any = None, loose_twice: "frozenset[str]" = frozenset()) -> None:
        super().__init__(message)
        self.loose = loose
        self.loose_twice = loose_twice


# --------------------------------------------------------------------------- #
# Scratch folders
# --------------------------------------------------------------------------- #


def checks_root(workspace: PathLike) -> Path:
    """``<workspace>/.lithocloud/checks``."""
    return Path(workspace) / FORM_STATE_DIRNAME / CHECKS_DIRNAME


def make_check_dir(workspace: PathLike, kind: str) -> Path:
    """A fresh, empty scratch folder for one call: ``checks/<kind>-<random>``."""
    if kind not in CHECK_KINDS:
        raise ValueError("kind must be one of {0}, got {1!r}".format(", ".join(CHECK_KINDS), kind))
    root = checks_root(workspace)
    root.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=kind + "-", dir=str(root)))


def _writable_and_retry(function, path, _info) -> None:
    """rmtree's error handler: a read-only file is made writable and tried
    once more (a plain ignore would leave it - and its folder - for ever)."""
    try:
        os.chmod(path, stat.S_IWRITE)
        function(path)
    except OSError:
        pass


def remove_check_dir(folder: "PathLike | None") -> bool:
    """Remove a scratch folder and everything in it; never raises. True when
    it is gone (a file a killed command still holds may keep it a while -
    :func:`purge_stale_check_dirs` takes it later)."""
    if folder is None:
        return True
    folder = Path(folder)
    try:
        shutil.rmtree(folder, onerror=_writable_and_retry)
    except OSError:
        pass
    return not folder.exists()


def purge_stale_check_dirs(
    workspace: PathLike, *, older_than_s: float = STALE_AFTER_S, now: float | None = None
) -> int:
    """Remove the scratch folders older than *older_than_s* seconds; returns
    how many went. Only ``<kind>-*`` folders are touched; never raises."""
    root = checks_root(workspace)
    limit = (time.time() if now is None else now) - older_than_s
    removed = 0
    try:
        entries = list(root.iterdir())
    except OSError:
        return 0
    for entry in entries:
        try:
            if not entry.is_dir() or not entry.name.startswith(tuple(k + "-" for k in CHECK_KINDS)):
                continue
            if entry.stat().st_mtime >= limit:
                continue
        except OSError:
            continue
        if remove_check_dir(entry):
            removed += 1
    return removed


# --------------------------------------------------------------------------- #
# Reading the answer file
# --------------------------------------------------------------------------- #


class _Refused(Exception):
    """A token or key JSON allows but the contract does not."""


def _no_constant(token: str) -> Any:
    raise _Refused("{0} is not a JSON number".format(token))


def _finite_float(text: str) -> float:
    number = float(text)
    if number in (float("inf"), float("-inf")):
        raise _Refused("{0} is too large for a number".format(text))
    return number


#: More digits than any whole number a float can hold (1.8e308 has 309):
#: refused before int() - which stops at 4300 digits (fix-check FC-CORE-1)
_MAX_DIGITS = 310


def _whole_number(text: str) -> int:
    """A JSON integer, refused when a float cannot hold it (review CORE-3)."""
    digits = len(text.lstrip("-"))
    too_large = _Refused("a whole number of {0} digits is too large for a number".format(digits))
    if digits > _MAX_DIGITS:
        raise too_large
    number = int(text)
    try:
        float(number)
    except OverflowError:
        raise too_large from None
    return number


def _loose_int(text: str) -> Any:
    """A JSON integer for the lenient reading: never refused (a number too
    long for int() becomes infinity - only ok and errors are read then)."""
    try:
        return int(text)
    except ValueError:
        return float("inf")


def _loose(text: str) -> "tuple[Any, frozenset[str]]":
    """*text* read as Python reads JSON - NaN, any number, a key given twice
    (the last wins) - and the keys the TOP-LEVEL object gives twice (the
    hook builds the outermost object last; fix-check FC-CORE-2); ``(None,
    ...)`` when even that fails."""
    last: list[frozenset[str]] = [frozenset()]

    def pairs(items: list) -> dict:
        out: dict = {}
        twice = set()
        for key, value in items:
            if key in out:
                twice.add(key)
            out[key] = value
        last[0] = frozenset(twice)
        return out

    try:
        return json.loads(text, object_pairs_hook=pairs, parse_int=_loose_int), last[0]
    except (ValueError, RecursionError):
        return None, frozenset()


def _no_duplicates(pairs: list) -> dict:
    out: dict = {}
    for key, value in pairs:
        if key in out:
            raise _Refused("the key {0!r} is given twice".format(key))
        out[key] = value
    return out


def _lone_surrogate(data: Any) -> bool:
    """Whether any text in *data* (keys included) holds a lone surrogate
    ("\\ud800" in JSON): it can be neither shown nor written back."""
    stack = [data]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            try:
                item.encode("utf-8")
            except UnicodeEncodeError:
                return True
        elif isinstance(item, dict):
            stack.extend(item.keys())
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return False


def read_contract_file(path: PathLike) -> Any:
    """The decoded JSON of an answer file (UTF-8; a byte-order mark is
    allowed). Raises :class:`ContractError` with one line saying why it
    cannot be read."""
    path = Path(path)
    name = path.name
    try:
        if not path.is_file():
            raise ContractError("the command wrote no {0}".format(name))
        size = path.stat().st_size
        if size > MAX_RESULT_BYTES:
            raise ContractError(
                "{0} is larger than {1} MB".format(name, MAX_RESULT_BYTES // (1024 * 1024))
            )
        data = path.read_bytes()
    except OSError as exc:
        raise ContractError("{0} cannot be read - {1}".format(name, exc)) from None
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ContractError("{0} is not UTF-8 text".format(name)) from None
    try:
        decoded = json.loads(
            text,
            parse_constant=_no_constant,
            parse_float=_finite_float,
            parse_int=_whole_number,
            object_pairs_hook=_no_duplicates,
        )
    except _Refused as exc:
        loose, twice = _loose(text)
        raise ContractError(
            "{0} is not valid JSON - {1}".format(name, exc), loose=loose, loose_twice=twice
        ) from None
    except json.JSONDecodeError as exc:
        raise ContractError(
            "{0} is not valid JSON - {1} (line {2}, column {3})".format(name, exc.msg, exc.lineno, exc.colno)
        ) from None
    except RecursionError:
        raise ContractError("{0} is nested too deeply".format(name)) from None
    except ValueError as exc:      # e.g. an integer with more digits than Python reads
        raise ContractError("{0} cannot be read as JSON - {1}".format(name, exc)) from None
    if _lone_surrogate(decoded):
        raise ContractError(
            "{0} holds a lone surrogate (\\ud800-\\udfff), which is not text".format(name), loose=decoded
        )
    return decoded


# --------------------------------------------------------------------------- #
# The two contracts
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Fix:
    """A one-click fix offered with a warning: its button label and the
    values it sets, checked and coerced by the params spec."""

    label: str
    values: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CheckWarning:
    """One warning of a pre-flight."""

    text: str
    #: the fix the engine offers, or None
    fix: Fix | None = None
    #: why the engine's fix is not offered - its label and the first value
    #: the params refuse - or '' (a warning without a fix has none either)
    fix_problem: str = ""


@dataclass(frozen=True)
class PreflightResult:
    """What a ``preflight.json`` says."""

    ok: bool
    errors: tuple[str, ...] = ()
    warnings: tuple[CheckWarning, ...] = ()
    notes: tuple[str, ...] = ()
    #: the exact config a run would get: a path relative to the scratch
    #: folder, or None
    config_file: str | None = None
    #: "errors win": the engine's errors stand, and this says what else in
    #: the file is malformed ('' when nothing is)
    malformed: str = ""


@dataclass(frozen=True)
class ImportResult:
    """What an ``import.json`` says, checked against the params.

    Exactly one of three: ``values`` (to apply); ``error`` (the engine's own
    refusal, shown unchanged); ``problems`` (the shell's refusal - the values
    the params refuse, one line per key; nothing is applied)."""

    values: Mapping[str, Any] | None = None
    notes: tuple[str, ...] = ()
    error: str | None = None
    problems: tuple[str, ...] = ()
    #: with ``problems``: the values the params did accept, so that the
    #: shell can name every bad key - those its form cannot hold too
    accepted: Mapping[str, Any] = field(default_factory=dict)

    @property
    def refused(self) -> bool:
        return bool(self.problems)


def _get(data: Mapping[str, Any], key: str, default: Any) -> Any:
    """*key*'s value, *default* when it is missing or null."""
    value = data.get(key)
    return default if value is None else value


def _texts(data: Mapping[str, Any], key: str, name: str) -> tuple[str, ...]:
    """An optional list of non-empty texts."""
    value = _get(data, key, [])
    if not isinstance(value, list):
        raise ContractError("{0}: '{1}' must be a list of texts".format(name, key))
    for index, item in enumerate(value):
        if not isinstance(item, str):
            raise ContractError("{0}: {1}[{2}] must be a text, got {3}".format(name, key, index, _kind(item)))
        if not item.strip():
            raise ContractError("{0}: {1}[{2}] is empty".format(name, key, index))
    return tuple(value)


def _kind(value: Any) -> str:
    """The JSON name of *value*'s type, for a message."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true/false"
    if isinstance(value, (int, float)):
        return "a number"
    if isinstance(value, str):
        return "a text"
    if isinstance(value, list):
        return "a list"
    if isinstance(value, dict):
        return "an object"
    return type(value).__name__


def _check_values(values: Mapping[str, Any], spec: "ParamSpec | None") -> tuple[dict[str, Any], list[str]]:
    """*values* checked like a preset's values: every key a field of the
    action's params, every value passing that field's own check. Returns the
    coerced values and one problem line per refused key."""
    if spec is None:
        return {}, ["the action has no params to set"]
    checked: dict[str, Any] = {}
    problems: list[str] = []
    for key, value in values.items():
        if key not in spec:
            problems.append(
                "key {0!r} is not a field of the action's params (fields: {1})".format(key, ", ".join(spec.keys))
            )
            continue
        try:
            checked[key] = spec.field(key).check(value)
        except Exception as exc:  # noqa: BLE001 - a refused value is reported, never raised
            problems.append("key {0!r}: {1}".format(key, exc))
    return checked, problems


def _config_file(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ContractError("{0}: 'config_file' must name a file in the folder".format(name))
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ContractError(
            "{0}: 'config_file' {1!r} holds a control character - it must name a file in the "
            "folder".format(name, value)
        )
    rooted = value[:1] in ("/", "\\") or Path(value).is_absolute() or bool(PureWindowsPath(value).drive)
    if rooted or ":" in value or ".." in PureWindowsPath(value).parts:
        raise ContractError(
            "{0}: 'config_file' {1!r} must be a file inside the folder (no absolute path, "
            "no '..', no ':')".format(name, value)
        )
    return value


def _warnings(data: Mapping[str, Any], spec: "ParamSpec | None", name: str) -> tuple[CheckWarning, ...]:
    raw_warnings = _get(data, "warnings", [])
    if not isinstance(raw_warnings, list):
        raise ContractError("{0}: 'warnings' must be a list of objects".format(name))
    warnings: list[CheckWarning] = []
    for index, raw in enumerate(raw_warnings):
        where = "{0}: warnings[{1}]".format(name, index)
        if not isinstance(raw, dict):
            raise ContractError("{0} must be an object with 'text', got {1}".format(where, _kind(raw)))
        text = raw.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ContractError("{0}: 'text' must be a non-empty text".format(where))
        fix = raw.get("fix")
        if fix is None:
            warnings.append(CheckWarning(text))
            continue
        if not isinstance(fix, dict):
            raise ContractError("{0}: 'fix' must be an object with 'label' and 'set'".format(where))
        label = fix.get("label")
        if not isinstance(label, str) or not label.strip() or len(label.strip().splitlines()) > 1:
            raise ContractError("{0}: fix 'label' must be one line of text - it names a button".format(where))
        values = fix.get("set")
        if not isinstance(values, dict) or not values:
            raise ContractError("{0}: fix 'set' must be an object of {{param_key: value}}".format(where))
        checked, problems = _check_values(values, spec)
        if problems:
            warnings.append(CheckWarning(
                text, fix_problem="fix {0!r} not offered - {1}".format(label.strip(), problems[0])
            ))
        else:
            warnings.append(CheckWarning(text, fix=Fix(label.strip(), checked)))
    return tuple(warnings)


def parse_preflight(data: Any, spec: "ParamSpec | None") -> PreflightResult:
    """Read the decoded ``preflight.json`` (see the module docstring). *spec*
    is the action's params (None for an action without params), against
    which each fix's ``set`` is checked. Raises :class:`ContractError`."""
    name = PREFLIGHT_NAME
    if not isinstance(data, dict):
        raise ContractError("{0} must hold an object, got {1}".format(name, _kind(data)))
    ok = data.get("ok")
    if ok is None:
        raise ContractError("{0} has no 'ok'".format(name))
    if not isinstance(ok, bool):
        raise ContractError("{0}: 'ok' must be true or false, got {1}".format(name, _kind(ok)))
    errors = _texts(data, "errors", name)
    if not ok and not errors:
        raise ContractError("{0} says ok is false but lists no error".format(name))
    if ok and errors:
        raise ContractError("{0} says ok is true but lists {1} error(s)".format(name, len(errors)))
    try:
        notes = _texts(data, "notes", name)
        warnings = _warnings(data, spec, name)
        config_file = data.get("config_file")
        if config_file is not None:
            config_file = _config_file(config_file, name)
    except ContractError as exc:
        if ok:
            raise
        # errors win (Mohammad, 2026-11-25): the run stays blocked
        return PreflightResult(ok=False, errors=errors, malformed=str(exc))
    return PreflightResult(
        ok=ok, errors=errors, warnings=warnings, notes=notes, config_file=config_file
    )


def parse_import(data: Any, spec: "ParamSpec | None") -> ImportResult:
    """Read the decoded ``import.json`` (see the module docstring). Raises
    :class:`ContractError` for a file that does not match; values the params
    refuse come back as :attr:`ImportResult.problems` - the whole import is
    refused (Mohammad, 2026-11-25)."""
    name = IMPORT_NAME
    if not isinstance(data, dict):
        raise ContractError("{0} must hold an object, got {1}".format(name, _kind(data)))
    values, error = data.get("values"), data.get("error")
    if (values is None) == (error is None):
        raise ContractError(
            "{0} must hold either 'values' or 'error'{1}".format(name, ", not both" if values is not None else "")
        )
    notes = _texts(data, "notes", name)
    if error is not None:
        if not isinstance(error, str) or not error.strip():
            raise ContractError("{0}: 'error' must be a non-empty text".format(name))
        return ImportResult(error=error, notes=notes)
    if not isinstance(values, dict):
        raise ContractError(
            "{0}: 'values' must be an object of {{param_key: value}}, got {1}".format(name, _kind(values))
        )
    if PRESET_FIELD_KEY in values and (spec is None or PRESET_FIELD_KEY not in spec):
        # the shell's own record key of a run's params.json (A4), not a parameter
        values = {key: value for key, value in values.items() if key != PRESET_FIELD_KEY}
    checked, problems = _check_values(values, spec)
    if problems:
        return ImportResult(notes=notes, problems=tuple(problems), accepted=checked)
    return ImportResult(values=checked, notes=notes)


def _errors_win(data: Any, twice: "frozenset[str]", reason: str) -> "PreflightResult | None":
    """A ``preflight.json`` refused for a token (NaN, a key given twice, ...)
    whose ``ok`` is false and whose errors are good texts: those errors stand
    (Mohammad, 2026-11-25), the reason is named. None otherwise - also when
    ``ok`` or ``errors`` itself is given twice."""
    if not isinstance(data, dict) or twice & {"ok", "errors"} or data.get("ok") is not False:
        return None
    errors = data.get("errors")
    if not isinstance(errors, list) or not errors:
        return None
    for text in errors:
        if not isinstance(text, str) or not text.strip() or _lone_surrogate(text):
            return None
    return PreflightResult(ok=False, errors=tuple(errors), malformed=reason)


def load_preflight(path: PathLike, spec: "ParamSpec | None") -> PreflightResult:
    """Read and check a ``preflight.json``: :func:`read_contract_file` then
    :func:`parse_preflight`, the engine's errors winning over a malformed rest
    - also one refused for a token. Raises :class:`ContractError`."""
    try:
        data = read_contract_file(path)
    except ContractError as exc:
        salvaged = _errors_win(exc.loose, exc.loose_twice, str(exc))
        if salvaged is None:
            raise
        return salvaged
    return parse_preflight(data, spec)


def load_import(path: PathLike, spec: "ParamSpec | None") -> ImportResult:
    """Read and check an ``import.json``. Raises :class:`ContractError`."""
    return parse_import(read_contract_file(path), spec)


def read_config_bytes(result: PreflightResult, folder: PathLike) -> "tuple[bytes | None, str]":
    """The config file a pre-flight names, as bytes - read once, so the
    scratch folder can go at once and Export writes these very bytes - or
    ``(None, why)``: no config file named, not written, not a file, outside
    the folder, unreadable, or larger than :data:`MAX_CONFIG_BYTES`."""
    if result.config_file is None:
        return None, "The check names no config file."
    folder = Path(folder)
    name = result.config_file
    try:
        path = (folder / name).resolve()
        if not path.is_relative_to(folder.resolve()):
            return None, "The config file {0} lies outside the check's folder.".format(name)
        if not path.exists():
            return None, "The check names the config file {0} but did not write it.".format(name)
        if not path.is_file():
            return None, "The config file {0} is not a file.".format(name)
        if path.stat().st_size > MAX_CONFIG_BYTES:
            return None, "The config file {0} is larger than {1} MB; it is not shown.".format(
                name, MAX_CONFIG_BYTES // (1024 * 1024)
            )
        return path.read_bytes(), ""
    except (OSError, ValueError, RuntimeError) as exc:   # a name no path can hold; a link loop
        return None, "The config file {0!r} cannot be read - {1}".format(name, exc)
