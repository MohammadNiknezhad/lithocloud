"""Amendment A6 (session V10): the manifest's ``prompts`` key and the prompts
file - every refusal names the file and the entry, the valid file's
defaults, and how an entry is matched and answered by itself."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import write_manifest
from lithocloud.core import (
    ManifestError,
    PromptsError,
    load_manifest,
    load_params,
    load_prompts,
    parse_prompts,
)
from lithocloud.core.prompts import DEFAULT_SETTLE_MS, DEFAULT_UNKNOWN_MS, MAX_QUIET_MS

SOURCE = "C:/engines/x/prompts_ask.json"


def entry(**over):
    base = {"id": "grid", "anchor": "default grid", "mode": "auto", "answer": ""}
    base.update(over)
    return {key: value for key, value in base.items() if value is not ...}


def doc(*entries, **top):
    data = {"schema": 1, "prompts": list(entries)}
    data.update(top)
    return {key: value for key, value in data.items() if value is not ...}


def refused(data, *expected, params=None) -> str:
    with pytest.raises(PromptsError) as info:
        parse_prompts(data, source=SOURCE, params=params)
    text = str(info.value)
    assert text.startswith(SOURCE + ": "), text
    for part in expected:
        assert part in text, (part, text)
    return text


# --------------------------------------------------------------------------- #
# a valid file
# --------------------------------------------------------------------------- #


def test_a_minimal_file_gets_the_defaults() -> None:
    spec = parse_prompts(doc(entry()), source=SOURCE)
    assert (spec.settle_ms, spec.unknown_ms) == (DEFAULT_SETTLE_MS, DEFAULT_UNKNOWN_MS) == (800, 3000)
    (grid,) = spec.entries
    assert (grid.id, grid.anchor, grid.mode, grid.answer) == ("grid", "default grid", "auto", "")
    assert grid.title == "grid" and grid.help == "" and grid.auto_if is None
    assert not grid.panel.has_panel                    # A7: no panel keys


def test_an_empty_list_is_valid_every_question_goes_to_the_operator() -> None:
    spec = parse_prompts(doc(), source=SOURCE)
    assert spec.entries == () and spec.match("Anything? ") is None


def test_every_key_is_kept() -> None:
    """(V10 kept the reserved keys uninterpreted; since A7 they have their
    meaning - tests/test_prompt_panel_keys.py tests each one.)"""
    reserved = {
        "answers": [{"label": "Yes", "template": "y", "terminal": True, "proposal": True}],
        "evidence": {"figures": ["*.png"]},
        "evidence_command": "{python} x.py {run_dir}",
        "header": "set {n}", "header_regex": "set (?P<n>\\d+)", "layout": "check",
    }
    data = doc(
        entry(id="map", anchor="column mapping", mode="check", answer=...,
              auto_if={"param": "accept", "answer": "y"}, title="Column mapping",
              help="Check the columns.", **reserved),
        settle_ms=50, unknown_ms=50,
    )
    spec = parse_prompts(data, source=SOURCE)
    (item,) = spec.entries
    assert (spec.settle_ms, spec.unknown_ms) == (50, 50)
    assert item.mode == "check" and item.answer is None
    assert (item.auto_if.param, item.auto_if.answer) == ("accept", "y")
    assert (item.title, item.help) == ("Column mapping", "Check the columns.")
    assert [a.label for a in item.panel.answers] == ["Yes"] and item.panel.layout == "check"
    assert item.panel.evidence.figures == ("*.png",)
    assert item.panel.evidence_command == "{python} x.py {run_dir}"
    assert item.panel.header_text("set 4: ") == "set 4"


def test_a_blank_title_falls_back_to_the_id() -> None:
    (item,) = parse_prompts(doc(entry(title="  ")), source=SOURCE).entries
    assert item.title == "grid"


def test_the_anchor_is_found_inside_the_line_and_the_first_entry_wins() -> None:
    spec = parse_prompts(
        doc(
            entry(id="a", anchor="mapping", mode="decision", answer=...),
            entry(id="b", anchor="column", mode="decision", answer=...),
        ),
        source=SOURCE,
    )
    line = "Accept the proposed column mapping x, y, z -> E, N, Z? [y/n] "
    assert spec.match(line).id == "a"                  # file order, not position in the line
    assert spec.match("Which column? ").id == "b"
    assert spec.match("mappin") is None


def test_two_entries_may_share_an_anchor_when_otherwise_identical() -> None:
    twin = {"anchor": "m / 0 = skip / ", "mode": "auto", "answer": "", "title": "Radius"}
    spec = parse_prompts(doc({"id": "r1", **twin}, {"id": "r2", **twin}), source=SOURCE)
    assert [e.id for e in spec.entries] == ["r1", "r2"]
    assert spec.match("  Radius? [enter = 2.00 m / 0 = skip / value in m]: ").id == "r1"


def test_auto_answers() -> None:
    spec = parse_prompts(
        doc(
            entry(),
            entry(id="map", anchor="mapping", mode="check", answer=...,
                  auto_if={"param": "accept", "answer": "y"}),
            entry(id="plain", anchor="plain", mode="check", answer=...),
            entry(id="face", anchor="face", mode="decision", answer=...),
        ),
        source=SOURCE,
    )
    grid, mapping, plain, face = spec.entries
    assert spec.auto_answer(grid, {}) == ""
    assert spec.auto_answer(mapping, {"accept": True}) == "y"
    assert spec.auto_answer(mapping, {"accept": False}) is None
    assert spec.auto_answer(mapping, {}) is None
    assert spec.auto_answer(mapping, {"accept": "true"}) is None      # only a real True
    assert spec.auto_answer(mapping, {"accept": 1}) is None
    assert spec.auto_answer(plain, {"accept": True}) is None
    assert spec.auto_answer(face, {"accept": True}) is None           # never a decision
    assert spec.auto_answer(None, {"accept": True}) is None           # never an unknown


# --------------------------------------------------------------------------- #
# refusals: the top level
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("data", [[], "x", 1, None])
def test_the_file_must_be_an_object(data) -> None:
    refused(data, "must be a JSON object")


def test_an_unknown_top_level_key_is_refused() -> None:
    refused(doc(entry(), settle=5), "unknown key 'settle'", "allowed: schema, settle_ms, unknown_ms, prompts")


@pytest.mark.parametrize("key", ["answers", "evidence", "evidence_command", "row_fill", "header", "header_regex",
                                 "layout", "free_text"])
def test_the_panel_keys_are_refused_at_the_top_level(key) -> None:
    """(V10 accepted its reserved keys here, uninterpreted; since A7 they have
    a meaning, on an entry only.)"""
    refused(doc(entry(), **{key: "x"}), "{0!r} belongs on an entry (in 'prompts'), not at the top level".format(key))


def test_the_schema_is_required_and_must_be_1() -> None:
    refused(doc(entry(), schema=...), "'schema' is missing")
    for value in (2, "1", True, 1.0):
        refused(doc(entry(), schema=value), "schema {0!r} is not supported".format(value))


@pytest.mark.parametrize("key", ["settle_ms", "unknown_ms"])
@pytest.mark.parametrize("value", [0, -5, MAX_QUIET_MS + 1, 1.5, "800", True, None])
def test_quiet_times_are_whole_milliseconds_in_range(key, value) -> None:
    other = {"settle_ms": 1} if key == "unknown_ms" else {"unknown_ms": MAX_QUIET_MS}
    refused(doc(entry(), **{key: value}, **other), key, "from 1 to {0}".format(MAX_QUIET_MS))


def test_unknown_ms_may_not_be_shorter_than_settle_ms() -> None:
    refused(doc(entry(), settle_ms=800, unknown_ms=799), "unknown_ms (799) is shorter than settle_ms (800)")
    refused(doc(entry(), settle_ms=4000), "unknown_ms (3000) is shorter than settle_ms (4000)")


def test_the_prompts_list_is_required_and_a_list() -> None:
    refused({"schema": 1}, "'prompts' is missing")
    refused({"schema": 1, "prompts": {"id": "x"}}, "'prompts' must be a list")


# --------------------------------------------------------------------------- #
# refusals: an entry (each names the file, the index and the id)
# --------------------------------------------------------------------------- #


def test_an_entry_must_be_an_object() -> None:
    refused(doc(entry(), "grid"), "prompts[1]: must be an object")


def test_an_unknown_entry_key_is_refused_and_names_the_entry() -> None:
    text = refused(doc(entry(), entry(id="b", anchor="b", answr="y")), "prompts[1] (id 'b'): unknown key 'answr'")
    # A7: the keys V10 reserved are the panel's keys now
    assert "answers, header, header_regex, layout, evidence, evidence_command, row_fill" in text


@pytest.mark.parametrize("key", ["id", "anchor", "mode"])
def test_the_entry_keys_id_anchor_and_mode_are_required(key) -> None:
    refused(doc(entry(**{key: ...})), "prompts[0]", "'{0}' is missing".format(key))


@pytest.mark.parametrize("key", ["id", "anchor", "mode", "title", "help"])
def test_texts_must_be_texts(key) -> None:
    refused(doc(entry(**{key: 5})), "prompts[0]", "'{0}' must be a text".format(key))


def test_a_blank_id_or_anchor_is_refused() -> None:
    refused(doc(entry(id=" ")), "prompts[0]: 'id' is blank")
    refused(doc(entry(anchor="")), "prompts[0] (id 'grid'): 'anchor' is blank")
    refused(doc(entry(anchor="   ")), "'anchor' is blank")


@pytest.mark.parametrize("anchor", ["two\nlines", "a\rb"])
def test_an_anchor_is_one_line(anchor) -> None:
    refused(doc(entry(anchor=anchor)), "prompts[0] (id 'grid'): 'anchor' must be one line")


def test_an_unknown_mode_is_refused() -> None:
    refused(doc(entry(mode="ask")), "prompts[0] (id 'grid'): 'mode' 'ask' is not one of auto, check, decision")


def test_an_auto_entry_needs_its_answer_as_one_line_of_text() -> None:
    refused(doc(entry(answer=...)), "prompts[0] (id 'grid'): 'answer' is missing")
    refused(doc(entry(answer=None)), "'answer' must be a text")
    refused(doc(entry(answer="y\n")), "'answer' must be one line")
    refused(doc(entry(answer="y\rn")), "'answer' must be one line")


@pytest.mark.parametrize("mode", ["check", "decision"])
def test_an_answer_on_a_check_or_decision_entry_is_refused(mode) -> None:
    refused(doc(entry(mode=mode, answer="y")), "'answer' applies to mode auto only - a {0} question".format(mode))


@pytest.mark.parametrize("mode", ["auto", "decision"])
def test_auto_if_belongs_to_check_entries_only(mode) -> None:
    extra = {} if mode == "auto" else {"answer": ...}
    refused(doc(entry(mode=mode, auto_if={"param": "accept", "answer": "y"}, **extra)),
            "'auto_if' applies to mode check only, not {0}".format(mode))


@pytest.mark.parametrize(
    "auto_if, expected",
    [
        ("accept", "auto_if: must be an object"),
        ({"param": "accept", "answer": "y", "when": 1}, "auto_if: unknown key 'when'"),
        ({"answer": "y"}, "auto_if: 'param' is missing"),
        ({"param": " ", "answer": "y"}, "auto_if: 'param' is blank"),
        ({"param": 3, "answer": "y"}, "auto_if: 'param' must be a text"),
        ({"param": "accept"}, "auto_if: 'answer' is missing"),
        ({"param": "accept", "answer": "y\n"}, "auto_if: 'answer' must be one line"),
    ],
)
def test_auto_if_shape(auto_if, expected) -> None:
    refused(doc(entry(mode="check", answer=..., auto_if=auto_if)), "prompts[0] (id 'grid'): " + expected)


def _params(tmp_path: Path):
    path = tmp_path / "params.json"
    path.write_text(json.dumps({"version": 2, "fields": [
        {"key": "accept", "label": "Accept", "type": "bool", "default": False},
        {"key": "message", "label": "Message", "type": "str", "default": "x"},
    ]}), encoding="utf-8")
    return load_params(path)


def test_auto_if_names_a_bool_field_of_the_params_file(tmp_path: Path) -> None:
    params = _params(tmp_path)
    good = doc(entry(mode="check", answer=..., auto_if={"param": "accept", "answer": "y"}))
    assert parse_prompts(good, source=SOURCE, params=params).entries[0].auto_if.param == "accept"
    refused(doc(entry(mode="check", answer=..., auto_if={"param": "acept", "answer": "y"})),
            "'param' 'acept' is not a field of the action's params file", params=params)
    refused(doc(entry(mode="check", answer=..., auto_if={"param": "message", "answer": "y"})),
            "'param' 'message' is a str field - it must be a bool field", params=params)


def test_auto_if_is_refused_when_the_action_has_no_params_file() -> None:
    data = doc(entry(), entry(id="map", anchor="mapping", mode="check", answer=...,
                              auto_if={"param": "accept", "answer": "y"}))
    with pytest.raises(PromptsError) as info:
        parse_prompts(data, source=SOURCE, no_params=True)
    assert str(info.value).startswith(SOURCE + ": prompts[1] (id 'map'): auto_if: the action declares no params file")
    # without auto_if, an action without params may be driven
    assert parse_prompts(doc(entry()), source=SOURCE, no_params=True).entries[0].id == "grid"


def test_an_entry_that_could_never_match_is_refused() -> None:
    refused(doc(entry(id="a", anchor="mapping"), entry(id="b", anchor="column mapping", mode="decision", answer=...)),
            "prompts[1] (id 'b'): can never match - prompts[0]'s anchor 'mapping' is inside its anchor 'column mapping'")
    # the longer anchor first is fine: each entry can match
    spec = parse_prompts(doc(entry(id="b", anchor="column mapping", mode="decision", answer=...),
                             entry(id="a", anchor="mapping")), source=SOURCE)
    assert spec.match("Accept the column mapping? ").id == "b" and spec.match("mapping? ").id == "a"


def test_a_duplicate_id_is_refused() -> None:
    refused(doc(entry(), entry(anchor="other")), "prompts[1] (id 'grid'): duplicate id - prompts[0] has it too")


def test_a_shared_anchor_with_any_other_difference_is_refused() -> None:
    refused(doc(entry(id="a"), entry(id="b", answer="y")),
            "prompts[1] (id 'b'): anchor 'default grid' is also prompts[0]'s",
            "only when they are otherwise identical")
    refused(doc(entry(id="a"), entry(id="b", title="Other")), "is also prompts[0]'s")


# --------------------------------------------------------------------------- #
# the file on disk
# --------------------------------------------------------------------------- #


def test_load_prompts_reads_a_file(tmp_path: Path) -> None:
    path = tmp_path / "prompts_ask.json"
    path.write_text(json.dumps(doc(entry(title="Grid \u2014 caf\u00e9"))), encoding="utf-8")
    spec = load_prompts(path)
    assert spec.path == path.resolve() and spec.entries[0].title == "Grid \u2014 caf\u00e9"


def test_a_missing_or_broken_file_names_itself(tmp_path: Path) -> None:
    missing = tmp_path / "nope.json"
    with pytest.raises(PromptsError, match="no such prompts file"):
        load_prompts(missing)
    broken = tmp_path / "broken.json"
    broken.write_text("{\"schema\": 1,", encoding="utf-8")
    with pytest.raises(PromptsError) as info:
        load_prompts(broken)
    assert str(broken) in str(info.value) and "invalid JSON" in str(info.value)
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(doc(entry(mode="x"))), encoding="utf-8")
    with pytest.raises(PromptsError) as info:
        load_prompts(bad)
    assert str(info.value).startswith(str(bad) + ": prompts[0] (id 'grid'): ")


# --------------------------------------------------------------------------- #
# the manifest key
# --------------------------------------------------------------------------- #

MANIFEST = """
id: lab
name: Lab
version: "1.0"
actions:
  - id: ask
    label: Ask
    {flag}
    {prompts}
run:
  command: "{{python}} x.py {{run_dir}}"
  cwd: .
"""


def _manifest(tmp_path: Path, *, interactive: bool = True, prompts: str | None = "prompts_ask.json"):
    folder = tmp_path / "lab"
    write_manifest(folder, MANIFEST.format(
        flag="interactive: true" if interactive else "",
        prompts="prompts: {0}".format(json.dumps(prompts)) if prompts is not None else "",
    ))
    return folder


def test_an_interactive_action_may_declare_prompts(tmp_path: Path) -> None:
    folder = _manifest(tmp_path)
    engine = load_manifest(folder)
    action = engine.action("ask")
    assert action.prompts == "prompts_ask.json"
    assert engine.prompts_path(action) == (folder / "prompts_ask.json").resolve()
    assert engine.prompts_path("ask") == (folder / "prompts_ask.json").resolve()


def test_without_prompts_nothing_changes(tmp_path: Path) -> None:
    engine = load_manifest(_manifest(tmp_path, prompts=None))
    assert engine.action("ask").prompts is None and engine.prompts_path("ask") is None


def test_prompts_on_a_non_interactive_action_is_refused(tmp_path: Path) -> None:
    folder = _manifest(tmp_path, interactive=False)
    with pytest.raises(ManifestError) as info:
        load_manifest(folder)
    text = str(info.value)
    assert "action 'ask': prompts: only an interactive action can be driven" in text
    assert "engine.yaml" in text


@pytest.mark.parametrize("bad", ["C:/x/prompts.json", "/prompts.json", "\\prompts.json", "../prompts.json",
                                 "sub/../../prompts.json", " "])
def test_the_prompts_file_lies_inside_the_engine_folder(tmp_path: Path, bad: str) -> None:
    folder = _manifest(tmp_path, prompts=bad)
    with pytest.raises(ManifestError, match="must be a path relative to the engine folder"):
        load_manifest(folder)


def test_prompts_must_be_a_non_empty_text(tmp_path: Path) -> None:
    folder = tmp_path / "lab"
    write_manifest(folder, MANIFEST.format(flag="interactive: true", prompts="prompts: 3"))
    with pytest.raises(ManifestError, match="prompts"):
        load_manifest(folder)
    write_manifest(folder, MANIFEST.format(flag="interactive: true", prompts="prompts: ''"))
    with pytest.raises(ManifestError, match="prompts"):
        load_manifest(folder)
