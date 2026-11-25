"""Amendment A11 (2026-11-25): the scratch folders, reading an answer file,
and the preflight.json / import.json contracts (core/engine_check.py)."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from lithocloud.core import engine_check as EC
from lithocloud.core.engine_check import (
    CheckWarning,
    ContractError,
    Fix,
    ImportResult,
    PreflightResult,
    checks_root,
    load_import,
    load_preflight,
    make_check_dir,
    parse_import,
    parse_preflight,
    purge_stale_check_dirs,
    read_config_bytes,
    read_contract_file,
    remove_check_dir,
)
from lithocloud.core.params import ParamSpec

SPEC = ParamSpec.from_dict({
    "version": 2,
    "fields": [
        {"key": "seconds", "label": "Seconds", "type": "float", "default": 3.0, "min": 0.0, "max": 600.0},
        {"key": "steps", "label": "Steps", "type": "int", "default": 6, "min": 1, "max": 1000},
        {"key": "mode", "label": "Mode", "type": "choice", "default": "normal", "choices": ["normal", "crash"]},
        {"key": "message", "label": "Message", "type": "str", "default": ""},
        {"key": "point", "label": "Point", "type": "number_tuple", "default": None, "count": 3,
         "labels": ["E", "N", "Z"]},
    ],
})


def write(folder: Path, name: str, content) -> Path:
    path = folder / name
    path.write_bytes(content if isinstance(content, bytes) else json.dumps(content).encode("utf-8"))
    return path


# --------------------------------------------------------------------------- #
# Scratch folders
# --------------------------------------------------------------------------- #


def test_a_check_folder_is_fresh_and_lives_in_the_workspace(tmp_path: Path) -> None:
    first = make_check_dir(tmp_path, "preflight")
    second = make_check_dir(tmp_path, "preflight")
    assert first != second and first.is_dir() and not any(first.iterdir())
    assert first.parent == tmp_path / ".lithocloud" / "checks" == checks_root(tmp_path)
    assert first.name.startswith("preflight-")
    assert make_check_dir(tmp_path, "import").name.startswith("import-")
    assert make_check_dir(tmp_path, "preview").name.startswith("preview-")


def test_an_unknown_kind_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="kind must be one of preflight, preview, import"):
        make_check_dir(tmp_path, "run")


def test_remove_takes_the_folder_and_its_files(tmp_path: Path) -> None:
    folder = make_check_dir(tmp_path, "preflight")
    (folder / "sub").mkdir()
    (folder / "sub" / "config.json").write_text("{}", encoding="utf-8")
    assert remove_check_dir(folder) is True and not folder.exists()
    assert remove_check_dir(folder) is True                     # already gone: fine
    assert remove_check_dir(None) is True


def test_purge_removes_only_old_check_folders(tmp_path: Path) -> None:
    old = make_check_dir(tmp_path, "preview")
    fresh = make_check_dir(tmp_path, "import")
    other = checks_root(tmp_path) / "notes"                     # not ours: never touched
    other.mkdir()
    stamp = time.time() - EC.STALE_AFTER_S - 60
    for folder in (old, other):
        os.utime(folder, (stamp, stamp))
    assert purge_stale_check_dirs(tmp_path) == 1
    assert not old.exists() and fresh.is_dir() and other.is_dir()


def test_purge_without_a_checks_folder_does_nothing(tmp_path: Path) -> None:
    assert purge_stale_check_dirs(tmp_path) == 0
    assert purge_stale_check_dirs(tmp_path / "missing") == 0


def test_the_stale_limit_is_one_day() -> None:
    assert EC.STALE_AFTER_S == 24 * 3600


# --------------------------------------------------------------------------- #
# Reading the answer file
# --------------------------------------------------------------------------- #


def test_reads_utf8_json_with_or_without_a_bom(tmp_path: Path) -> None:
    write(tmp_path, "a.json", '{"ok": true, "notes": ["Größe 1 µm"]}'.encode("utf-8"))
    write(tmp_path, "b.json", b"\xef\xbb\xbf" + '{"ok": true}'.encode("utf-8"))
    assert read_contract_file(tmp_path / "a.json") == {"ok": True, "notes": ["Größe 1 µm"]}
    assert read_contract_file(tmp_path / "b.json") == {"ok": True}


@pytest.mark.parametrize(
    "content, message",
    [
        (b"", r"preflight.json is not valid JSON - Expecting value \(line 1, column 1\)"),
        (b"{\"ok\": tru", r"preflight.json is not valid JSON - "),
        (b"\x89PNG\r\n\x1a\n\x00\x00", "preflight.json is not UTF-8 text"),
        (b"{\"ok\": NaN}", "preflight.json is not valid JSON - NaN is not a JSON number"),
        (b"[Infinity]", "preflight.json is not valid JSON - Infinity is not a JSON number"),
        (b"[" * 100_000 + b"]" * 100_000, "preflight.json is nested too deeply"),
        (b"[" + b"9" * 5000 + b"]", "preflight.json is not valid JSON - a whole number of 5000 digits is too large"),
        (b'{"ok": true, "ok": false}', "preflight.json is not valid JSON - the key 'ok' is given twice"),
        (b'{"ok": true, "notes": ["\\ud800"]}', r"preflight.json holds a lone surrogate"),
        (b'{"\\udfff": 1}', r"holds a lone surrogate"),
        (b'{"values": {"seconds": 1e999}}', "preflight.json is not valid JSON - 1e999 is too large for a number"),
    ],
    ids=["empty", "cut", "binary", "nan", "infinity", "deep", "digits", "twice", "surrogate", "surrogate-key",
         "huge-float"],
)
def test_an_unreadable_file_is_a_contract_error(tmp_path: Path, content: bytes, message: str) -> None:
    with pytest.raises(ContractError, match=message):
        read_contract_file(write(tmp_path, "preflight.json", content))


def test_a_missing_file_says_the_command_wrote_none(tmp_path: Path) -> None:
    with pytest.raises(ContractError, match="^the command wrote no preflight.json$"):
        read_contract_file(tmp_path / "preflight.json")
    (tmp_path / "import.json").mkdir()                          # a folder of that name
    with pytest.raises(ContractError, match="^the command wrote no import.json$"):
        read_contract_file(tmp_path / "import.json")


def test_a_file_larger_than_the_limit_is_not_read(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(EC, "MAX_RESULT_BYTES", 2 * 1024 * 1024)
    path = write(tmp_path, "preflight.json", b" " * (2 * 1024 * 1024 + 1))
    with pytest.raises(ContractError, match="^preflight.json is larger than 2 MB$"):
        read_contract_file(path)
    assert EC.MAX_RESULT_BYTES == 2 * 1024 * 1024
    path.write_bytes(b'{"ok": true}' + b" " * (2 * 1024 * 1024 - 12))  # exactly the limit: read
    assert read_contract_file(path) == {"ok": True}


# --------------------------------------------------------------------------- #
# preflight.json
# --------------------------------------------------------------------------- #


def test_the_smallest_preflight_is_ok_alone() -> None:
    assert parse_preflight({"ok": True}, SPEC) == PreflightResult(ok=True)


def test_a_full_preflight() -> None:
    result = parse_preflight(
        {
            "ok": True,
            "errors": [],
            "warnings": [
                {"text": "The run sleeps 500 s.", "fix": {"label": "Use 3 s", "set": {"seconds": 3}}},
                {"text": "Many rows.\nThe grid shows the first ones."},
            ],
            "notes": ["Checked in 0.1 s"],
            "config_file": "config.json",
            "engine_version": "9.9",                             # unknown keys are ignored
        },
        SPEC,
    )
    assert result.ok and result.errors == () and result.notes == ("Checked in 0.1 s",)
    assert result.warnings == (
        CheckWarning("The run sleeps 500 s.", fix=Fix("Use 3 s", {"seconds": 3.0})),
        CheckWarning("Many rows.\nThe grid shows the first ones."),
    )
    assert isinstance(result.warnings[0].fix.values["seconds"], float)   # coerced like a preset value
    assert result.config_file == "config.json" and result.malformed == ""


def test_errors_are_kept_unchanged() -> None:
    texts = ["Message is empty.", "  Line one\n    indented line two\n", "<b>not markup</b> & more"]
    result = parse_preflight({"ok": False, "errors": texts, "warnings": [{"text": "w"}]}, SPEC)
    assert result.errors == tuple(texts) and not result.ok and len(result.warnings) == 1


def test_unknown_keys_inside_a_warning_and_a_fix_are_ignored() -> None:
    result = parse_preflight(
        {"ok": True, "warnings": [{"text": "w", "level": 2,
                                   "fix": {"label": "L", "set": {"steps": 5}, "icon": "x"}}]},
        SPEC,
    )
    assert result.warnings[0].fix == Fix("L", {"steps": 5})


def test_config_file_may_be_null_or_a_relative_path_inside() -> None:
    assert parse_preflight({"ok": True, "config_file": None}, SPEC).config_file is None
    assert parse_preflight({"ok": True, "config_file": "out/config used.json"}, SPEC).config_file == \
        "out/config used.json"


@pytest.mark.parametrize(
    "data, message",
    [
        ([], "preflight.json must hold an object, got a list"),
        ("ok", "preflight.json must hold an object, got a text"),
        (None, "preflight.json must hold an object, got null"),
        (3, "preflight.json must hold an object, got a number"),
        ({}, "preflight.json has no 'ok'"),
        ({"errors": ["x"]}, "preflight.json has no 'ok'"),
        ({"ok": 1}, "'ok' must be true or false, got a number"),
        ({"ok": "true"}, "'ok' must be true or false, got a text"),
        ({"ok": None}, "preflight.json has no 'ok'"),
        ({"ok": []}, "'ok' must be true or false, got a list"),
        ({"ok": False}, "preflight.json says ok is false but lists no error"),
        ({"ok": False, "errors": []}, "says ok is false but lists no error"),
        ({"ok": True, "errors": ["a", "b"]}, "preflight.json says ok is true but lists 2 error"),
        ({"ok": False, "errors": "x"}, "'errors' must be a list of texts"),
        ({"ok": False, "errors": [3]}, r"errors\[0\] must be a text, got a number"),
        ({"ok": False, "errors": ["a", None]}, r"errors\[1\] must be a text, got null"),
        ({"ok": False, "errors": ["  \n"]}, r"errors\[0\] is empty"),
        ({"ok": True, "notes": "x"}, "'notes' must be a list of texts"),
        ({"ok": True, "notes": [{"t": 1}]}, r"notes\[0\] must be a text, got an object"),
        ({"ok": True, "notes": [""]}, r"notes\[0\] is empty"),
        ({"ok": True, "warnings": {"text": "w"}}, "'warnings' must be a list of objects"),
        ({"ok": True, "warnings": ["w"]}, r"warnings\[0\] must be an object with 'text', got a text"),
        ({"ok": True, "warnings": [{}]}, r"warnings\[0\]: 'text' must be a non-empty text"),
        ({"ok": True, "warnings": [{"text": 3}]}, r"warnings\[0\]: 'text' must be a non-empty text"),
        ({"ok": True, "warnings": [{"text": "a"}, {"text": " "}]}, r"warnings\[1\]: 'text' must be"),
        ({"ok": True, "warnings": [{"text": "w", "fix": "L"}]}, r"'fix' must be an object"),
        ({"ok": True, "warnings": [{"text": "w", "fix": {"set": {"steps": 2}}}]}, "fix 'label' must be one line"),
        ({"ok": True, "warnings": [{"text": "w", "fix": {"label": "", "set": {"steps": 2}}}]}, "fix 'label'"),
        ({"ok": True, "warnings": [{"text": "w", "fix": {"label": "a\nb", "set": {"steps": 2}}}]},
         "fix 'label' must be one line of text - it names a button"),
        ({"ok": True, "warnings": [{"text": "w", "fix": {"label": "L"}}]}, r"fix 'set' must be an object"),
        ({"ok": True, "warnings": [{"text": "w", "fix": {"label": "L", "set": {}}}]}, r"fix 'set' must be"),
        ({"ok": True, "warnings": [{"text": "w", "fix": {"label": "L", "set": [1]}}]}, r"fix 'set' must be"),
        ({"ok": True, "config_file": 3}, "'config_file' must name a file in the folder"),
        ({"ok": True, "config_file": " "}, "'config_file' must name a file in the folder"),
        ({"ok": True, "config_file": "C:/x/config.json"}, "must be a file inside the folder"),
        ({"ok": True, "config_file": "/etc/config.json"}, "must be a file inside the folder"),
        ({"ok": True, "config_file": "\\\\server\\share\\c.json"}, "must be a file inside the folder"),
        ({"ok": True, "config_file": "../config.json"}, "no absolute path, no '..'"),
        ({"ok": True, "config_file": "out\\..\\..\\c.json"}, "no absolute path, no '..'"),
        ({"ok": True, "config_file": "D:c.json"}, "must be a file inside the folder"),
        ({"ok": True, "config_file": "cfg.yaml:ads"}, "no ':'"),
        ({"ok": True, "warnings": [{"text": "w", "fix": {"label": "L", "set": {"steps": 2}}}, 3]},
         r"warnings\[1\] must be an object"),
    ],
)
def test_every_malformed_preflight_is_a_contract_error(data, message: str) -> None:
    with pytest.raises(ContractError, match=message):
        parse_preflight(data, SPEC)


@pytest.mark.parametrize(
    "values, problem",
    [
        ({"sconds": 3}, "fix 'Use 3 s' not offered - key 'sconds' is not a field of the action's params "
                        "(fields: seconds, steps, mode, message, point)"),
        ({"seconds": 3000}, "fix 'Use 3 s' not offered - key 'seconds': seconds: 3000.0 is above the maximum 600.0"),
        ({"steps": 2.5}, "not offered - key 'steps': steps: expected a whole number, got 2.5"),
        ({"mode": "fast"}, "not offered - key 'mode': mode: 'fast' is not one of 'normal', 'crash'"),
        ({"preset": "audited"}, "not offered - key 'preset' is not a field"),
        ({"steps": 2, "point": [1, 2]}, "not offered - key 'point': "),
    ],
)
def test_a_fix_the_params_refuse_is_not_offered(values, problem: str) -> None:
    result = parse_preflight(
        {"ok": True, "warnings": [{"text": "w", "fix": {"label": "Use 3 s", "set": values}}]}, SPEC
    )
    warning = result.warnings[0]
    assert warning.text == "w" and warning.fix is None
    assert problem in warning.fix_problem


def test_a_fix_for_an_action_without_params_is_not_offered() -> None:
    result = parse_preflight({"ok": True, "warnings": [{"text": "w", "fix": {"label": "L", "set": {"a": 1}}}]}, None)
    assert result.warnings[0].fix is None
    assert result.warnings[0].fix_problem == "fix 'L' not offered - the action has no params to set"


def test_a_warning_without_a_fix_has_no_problem() -> None:
    warning = parse_preflight({"ok": True, "warnings": [{"text": "w"}]}, SPEC).warnings[0]
    assert warning.fix is None and warning.fix_problem == ""


# --------------------------------------------------------------------------- #
# import.json
# --------------------------------------------------------------------------- #


def test_import_values_are_checked_and_coerced() -> None:
    result = parse_import({"values": {"seconds": 12, "point": [1, 2, 3]}, "notes": ["Read v2."]}, SPEC)
    assert result == ImportResult(values={"seconds": 12.0, "point": [1.0, 2.0, 3.0]}, notes=("Read v2.",))
    assert not result.refused and result.error is None


def test_import_values_may_be_empty_and_notes_absent() -> None:
    assert parse_import({"values": {}}, SPEC) == ImportResult(values={})


def test_the_engines_refusal_is_kept_unchanged() -> None:
    text = "Not a config file:\n  line 3: 'K' must be a whole number <here>"
    result = parse_import({"error": text, "hint": "ignored"}, SPEC)
    assert result.error == text and result.values is None and not result.refused


def test_a_bad_value_refuses_the_whole_import_naming_every_key() -> None:
    result = parse_import(
        {"values": {"seconds": 5, "stepz": 2, "mode": "fast", "message": "ok"}, "notes": ["n"]}, SPEC
    )
    assert result.refused and result.values is None and result.error is None
    assert result.problems == (
        "key 'stepz' is not a field of the action's params (fields: seconds, steps, mode, message, point)",
        "key 'mode': mode: 'fast' is not one of 'normal', 'crash'",
    )
    assert result.notes == ("n",)


def test_an_import_for_an_action_without_params_is_refused() -> None:
    assert parse_import({"values": {"a": 1}}, None).problems == ("the action has no params to set",)


@pytest.mark.parametrize(
    "data, message",
    [
        ([], "import.json must hold an object, got a list"),
        ({}, "import.json must hold either 'values' or 'error'$"),
        ({"notes": ["n"]}, "must hold either 'values' or 'error'$"),
        ({"values": {}, "error": "x"}, "import.json must hold either 'values' or 'error', not both"),
        ({"values": [["seconds", 3]]}, r"'values' must be an object of \{param_key: value\}, got a list"),
        ({"values": None}, "must hold either 'values' or 'error'$"),
        ({"values": None, "error": None}, "must hold either 'values' or 'error'$"),
        ({"error": ""}, "'error' must be a non-empty text"),
        ({"error": 3}, "'error' must be a non-empty text"),
        ({"error": None}, "must hold either 'values' or 'error'$"),
        ({"error": ["x"]}, "'error' must be a non-empty text"),
        ({"values": {}, "notes": "n"}, "'notes' must be a list of texts"),
        ({"values": {}, "notes": [1]}, r"notes\[0\] must be a text"),
    ],
)
def test_every_malformed_import_is_a_contract_error(data, message: str) -> None:
    with pytest.raises(ContractError, match=message):
        parse_import(data, SPEC)


def test_the_answer_file_names() -> None:
    assert EC.PREFLIGHT_NAME == "preflight.json" and EC.IMPORT_NAME == "import.json"


# -- review of the design: null, errors win, preset, huge numbers, config bytes ---------- #


def test_null_is_the_same_as_a_key_left_out() -> None:
    result = parse_preflight(
        {"ok": True, "errors": None, "warnings": [{"text": "w", "fix": None}], "notes": None,
         "config_file": None}, SPEC
    )
    assert result == PreflightResult(ok=True, warnings=(CheckWarning("w"),))
    assert parse_preflight({"ok": True, "warnings": None}, SPEC) == PreflightResult(ok=True)
    assert parse_import({"values": {"steps": 2}, "error": None, "notes": None}, SPEC) == \
        ImportResult(values={"steps": 2})
    assert parse_import({"values": None, "error": "No."}, SPEC).error == "No."


@pytest.mark.parametrize(
    "rest, malformed",
    [
        ({"warnings": [{"text": "w", "fix": {"label": "two\nlines", "set": {"steps": 2}}}]},
         "preflight.json: warnings[0]: fix 'label' must be one line of text - it names a button"),
        ({"notes": "n"}, "preflight.json: 'notes' must be a list of texts"),
        ({"config_file": "../c.json"}, "'config_file' '../c.json' must be a file inside the folder"),
        ({"warnings": {"text": "w"}}, "'warnings' must be a list of objects"),
    ],
)
def test_errors_win_over_a_malformed_rest(rest, malformed: str) -> None:
    """Mohammad, 2026-11-25: the run stays blocked by the engine's errors."""
    result = parse_preflight({"ok": False, "errors": ["Message is empty."], **rest}, SPEC)
    assert result.errors == ("Message is empty.",) and not result.ok
    assert malformed in result.malformed
    assert result.warnings == () and result.notes == () and result.config_file is None


def test_errors_do_not_win_when_ok_is_true_or_the_errors_are_bad() -> None:
    with pytest.raises(ContractError, match="'notes' must be a list"):
        parse_preflight({"ok": True, "notes": "n"}, SPEC)
    with pytest.raises(ContractError, match=r"errors\[0\] must be a text"):
        parse_preflight({"ok": False, "errors": [1], "notes": "n"}, SPEC)


def test_a_clean_result_says_nothing_is_malformed() -> None:
    assert parse_preflight({"ok": False, "errors": ["e"]}, SPEC).malformed == ""


def test_the_preset_key_of_a_runs_params_is_dropped_from_an_import() -> None:
    """Mohammad, 2026-11-25: 'preset' is the shell's own record key (A4)."""
    result = parse_import({"values": {"preset": "audited", "steps": 4}}, SPEC)
    assert result.values == {"steps": 4} and not result.refused


def test_a_field_really_named_preset_is_imported() -> None:
    spec = ParamSpec.from_dict({"version": 2, "fields": [
        {"key": "preset", "label": "Preset", "type": "str", "default": ""}]})
    assert parse_import({"values": {"preset": "x"}}, spec).values == {"preset": "x"}


def test_a_fix_may_not_set_the_preset() -> None:
    warning = parse_preflight(
        {"ok": True, "warnings": [{"text": "w", "fix": {"label": "L", "set": {"preset": "a"}}}]}, SPEC
    ).warnings[0]
    assert warning.fix is None and "key 'preset' is not a field" in warning.fix_problem


def test_a_huge_number_is_a_problem_never_an_exception() -> None:
    big = 10 ** 400
    warning = parse_preflight(
        {"ok": True, "warnings": [{"text": "w", "fix": {"label": "L", "set": {"seconds": big}}}]}, SPEC
    ).warnings[0]
    assert warning.fix is None and warning.fix_problem.startswith("fix 'L' not offered - key 'seconds': ")
    result = parse_import({"values": {"seconds": big, "steps": 2}}, SPEC)
    assert result.refused and result.problems[0].startswith("key 'seconds': ")


def test_read_config_bytes_reads_the_named_file_exactly(tmp_path: Path) -> None:
    data = '{\n    "titre": "Démo – ünïcode ✓"\n}\r\n'.encode("utf-8")
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "config used.json").write_bytes(data)
    result = PreflightResult(ok=True, config_file="out/config used.json")
    assert read_config_bytes(result, tmp_path) == (data, "")


@pytest.mark.parametrize(
    "config_file, setup, why",
    [
        (None, None, "The check names no config file."),
        ("config.json", None, "The check names the config file config.json but did not write it."),
        ("sub", "dir", "The config file sub is not a file."),
    ],
)
def test_read_config_bytes_says_why_there_is_none(tmp_path: Path, config_file, setup, why: str) -> None:
    if setup == "dir":
        (tmp_path / "sub").mkdir()
    assert read_config_bytes(PreflightResult(ok=True, config_file=config_file), tmp_path) == (None, why)


def test_read_config_bytes_refuses_a_file_larger_than_the_limit(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(EC, "MAX_CONFIG_BYTES", 1024 * 1024)
    (tmp_path / "c.json").write_bytes(b" " * (1024 * 1024 + 1))
    data, why = read_config_bytes(PreflightResult(ok=True, config_file="c.json"), tmp_path)
    assert data is None and why == "The config file c.json is larger than 1 MB; it is not shown."


def test_the_config_limit_is_16_mb() -> None:
    assert EC.MAX_CONFIG_BYTES == 16 * 1024 * 1024


def test_remove_takes_a_read_only_file_too(tmp_path: Path) -> None:
    folder = make_check_dir(tmp_path, "import")
    locked = folder / "import.json"
    locked.write_text("{}", encoding="utf-8")
    locked.chmod(0o444)
    assert remove_check_dir(folder) is True and not folder.exists()


# -- review of V8: control characters, errors win at the token level, whole numbers ----- #


@pytest.mark.parametrize("name", ["config\u0000.json", "a\nb.json", "c\x7f.json", "\tc.json"])
def test_a_control_character_in_config_file_is_refused(name: str) -> None:
    with pytest.raises(ContractError, match="'config_file' .* holds a control character"):
        parse_preflight({"ok": True, "config_file": name}, SPEC)
    result = parse_preflight({"ok": False, "errors": ["e"], "config_file": name}, SPEC)
    assert result.errors == ("e",) and "holds a control character" in result.malformed


def test_read_config_bytes_never_raises_for_a_name_no_path_can_hold(tmp_path: Path) -> None:
    data, why = read_config_bytes(PreflightResult(ok=True, config_file="a\x00b.json"), tmp_path)
    assert data is None and why.startswith("The config file 'a\\x00b.json' cannot be read - ")


@pytest.mark.parametrize(
    "text, reason",
    [
        ('{"ok": false, "errors": ["Blocked."], "warnings": [{"text": "w", "fix": {"label": "L", '
         '"set": {"seconds": NaN}}}]}', "preflight.json is not valid JSON - NaN is not a JSON number"),
        ('{"ok": false, "errors": ["Blocked."], "notes": [Infinity]}', "Infinity is not a JSON number"),
        ('{"ok": false, "errors": ["Blocked."], "notes": [1e400]}', "1e400 is too large for a number"),
        ('{"ok": false, "errors": ["Blocked."], "warnings": [{"text": "a", "text": "b"}]}',
         "the key 'text' is given twice"),
        ('{"ok": false, "errors": ["Blocked."], "notes": ["\\ud800"]}', "holds a lone surrogate"),
        ('{"ok": false, "errors": ["Blocked."], "x": ' + "9" * 400 + "}",
         "a whole number of 400 digits is too large for a number"),
    ],
)
def test_errors_win_over_a_token_the_contract_refuses(tmp_path: Path, text: str, reason: str) -> None:
    path = tmp_path / "preflight.json"
    path.write_text(text, encoding="utf-8")
    result = load_preflight(path, SPEC)
    assert result.errors == ("Blocked.",) and not result.ok and reason in result.malformed


@pytest.mark.parametrize(
    "text",
    [
        '{"ok": true, "notes": [NaN]}',                                   # ok is not false
        '{"ok": false, "ok": false, "errors": ["e"]}',                    # 'ok' given twice
        '{"ok": false, "errors": ["e"], "errors": ["f"]}',                # 'errors' given twice
        '{"ok": false, "errors": ["\\ud800"]}',                          # an error that is not text
        '{"ok": false, "errors": [], "notes": [NaN]}',                    # no error
        '{"ok": false, "errors": [NaN]}',
        '[NaN]',
    ],
)
def test_errors_do_not_win_without_good_errors(tmp_path: Path, text: str) -> None:
    path = tmp_path / "preflight.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ContractError):
        load_preflight(path, SPEC)


def test_a_whole_number_a_float_cannot_hold_is_refused(tmp_path: Path) -> None:
    path = write(tmp_path, "preflight.json", b'{"ok": true, "x": 1' + b"0" * 400 + b"}")
    with pytest.raises(ContractError, match="a whole number of 401 digits is too large for a number"):
        read_contract_file(path)
    assert read_contract_file(write(tmp_path, "b.json", b'{"n": -1' + b"0" * 300 + b"}")) == {"n": -10 ** 300}


def test_load_import_reads_and_checks(tmp_path: Path) -> None:
    path = write(tmp_path, "import.json", {"values": {"steps": 3}, "notes": ["n"]})
    assert load_import(path, SPEC) == ImportResult(values={"steps": 3}, notes=("n",))
    with pytest.raises(ContractError, match="the command wrote no import.json"):
        load_import(tmp_path / "import.json.missing" / "import.json", SPEC)


def test_a_refused_import_keeps_the_values_the_params_accepted() -> None:
    result = parse_import({"values": {"steps": 0, "seconds": 2}}, SPEC)
    assert result.refused and result.accepted == {"seconds": 2.0} and result.values is None


# -- fix-check of V8 -------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "text",
    [
        '{"ok": false, "errors": ["Blocked."], "x": ' + "9" * 5000 + "}",                    # past int()'s limit
        '{"ok": false, "errors": ["Blocked."], "warnings": [{"text": "w", "fix": {"label": "L", "set": '
        '{"steps": -' + "1" * 4400 + "}}}]}",
        '{"ok": false, "errors": ["Blocked."], "warnings": [{"text": "w", "ok": 1, "ok": 2}]}',  # nested 'ok'
        '{"ok": false, "errors": ["Blocked."], "details": {"errors": 1, "errors": 2}}',          # nested 'errors'
    ],
)
def test_errors_win_over_these_too(tmp_path: Path, text: str) -> None:
    path = tmp_path / "preflight.json"
    path.write_text(text, encoding="utf-8")
    result = load_preflight(path, SPEC)
    assert result.errors == ("Blocked.",) and result.malformed


def test_a_huge_whole_number_is_refused_before_int_is_asked(tmp_path: Path) -> None:
    path = write(tmp_path, "preflight.json", b'{"ok": true, "x": ' + b"7" * 311 + b"}")
    with pytest.raises(ContractError, match="a whole number of 311 digits is too large for a number"):
        read_contract_file(path)
    assert read_contract_file(write(tmp_path, "b.json", b'{"x": ' + b"1" + b"0" * 307 + b"}")) == {"x": 10 ** 307}


def test_read_config_bytes_never_raises_for_a_link_loop(tmp_path: Path, monkeypatch) -> None:
    def loop(self, strict=False):
        raise RuntimeError("Symlink loop from {0!r}".format(str(self)))

    monkeypatch.setattr(EC.Path, "resolve", loop)
    data, why = read_config_bytes(PreflightResult(ok=True, config_file="ja/config.json"), tmp_path)
    assert data is None and why.startswith("The config file 'ja/config.json' cannot be read - Symlink loop")
