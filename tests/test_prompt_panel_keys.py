"""Amendment A7 (session V11): the prompt panel's keys in the prompts file -
answers and their typed fields, header / header_regex, layout, evidence,
evidence_command, row_fill. Every refusal names the file, the entry and the
key; the pure rules the panel applies (typed values, the text sent, the
answers a line offers, the header) are tested here without Qt."""

from __future__ import annotations

import copy

import pytest

from lithocloud.core import PromptsError, parse_prompts
from lithocloud.core.prompt_panel import AnswerField, PanelSpec, PromptAnswer

SOURCE = "C:/engines/x/prompts_ask.json"

ADOPT = {"label": "Adopt", "template": "{method} {k}", "terminal": True,
         "fields": [{"key": "method", "label": "Method", "type": "choice", "choices": ["ward", "kmeans"]},
                    {"key": "k", "label": "K", "type": "int", "min": 2, "max": 9}]}
REFIT = {"label": "Refit with N", "template": "k {n}", "terminal": False,
         "fields": [{"key": "n", "label": "N", "type": "int", "min": 2, "max": 9}]}
MERGE = {"label": "Merge sets", "template": "m {sets}", "terminal": False,
         "fields": [{"key": "sets", "label": "Sets", "type": "int_list", "min": 1, "min_items": 2}]}
UNDO = {"label": "Undo", "template": "u", "terminal": False, "enabled_when": "u = undo"}
ACCEPT = {"label": "Accept", "template": "accept", "terminal": True, "proposal": True}


def review(**over) -> dict:
    entry = {"id": "review", "anchor": "Model review", "mode": "decision",
             "answers": [copy.deepcopy(a) for a in (REFIT, MERGE, UNDO, ADOPT, ACCEPT)],
             "header": "K = {k}", "header_regex": r"\(K = (?P<k>\d+)\)",
             "evidence": {"figures": ["model/*.png"], "tables": ["**/*.csv"]},
             "evidence_command": "{python} demo_engine.py evidence --prompt {prompt_id} --out {run_dir}",
             "row_fill": [{"file": "k_table.csv", "answer": "Adopt", "map": {"method": "method", "K": "k"}}]}
    entry.update(over)
    return {key: value for key, value in entry.items() if value is not ...}


def doc(*entries) -> dict:
    return {"schema": 1, "prompts": list(entries)}


def load(*entries, **kwargs):
    return parse_prompts(doc(*entries), source=SOURCE, **kwargs)


def refused(entry: dict, *expected: str, **kwargs) -> str:
    with pytest.raises(PromptsError) as info:
        load(entry, **kwargs)
    text = str(info.value)
    assert text.startswith(SOURCE + ": prompts[0] (id "), text
    for part in expected:
        assert part in text, (part, text)
    return text


def with_answer(answer: dict, **entry_over) -> dict:
    return review(answers=[answer], row_fill=..., **entry_over)


def with_field(field: dict) -> dict:
    return with_answer({"label": "A", "template": "{f}", "terminal": True, "fields": [field]})


# --------------------------------------------------------------------------- #
# a valid entry, and a V10 one
# --------------------------------------------------------------------------- #


def test_a_full_decision_entry() -> None:
    (entry,) = load(review()).entries
    panel = entry.panel
    assert panel.has_panel and panel.layout == "decision"
    assert [a.label for a in panel.answers] == ["Refit with N", "Merge sets", "Undo", "Adopt", "Accept"]
    refit, merge, undo, adopt, accept = panel.answers
    assert (refit.template, refit.terminal, refit.fields[0].type) == ("k {n}", False, "int")
    assert (merge.fields[0].separator, merge.fields[0].min_items) == (",", 2)
    assert undo.enabled_when == "u = undo" and undo.fields == ()
    assert adopt.field("method").choices == ("ward", "kmeans") and adopt.terminal
    assert accept.proposal and not refit.proposal
    assert panel.evidence.figures == ("model/*.png",) and panel.evidence.tables == ("**/*.csv",)
    assert panel.evidence.globs() == (("figures", "model/*.png"), ("tables", "**/*.csv"))
    assert panel.evidence_command.startswith("{python} demo_engine.py evidence")
    (fill,) = panel.row_fill
    assert (fill.file, fill.answer, fill.map) == ("k_table.csv", "Adopt", (("method", "method"), ("K", "k")))


def test_a_v10_style_entry_has_no_panel() -> None:
    (entry,) = load({"id": "face", "anchor": "face?", "mode": "decision"}).entries
    assert entry.panel == PanelSpec() and not entry.panel.has_panel
    assert entry.panel.layout == "" and entry.panel.header_text("face? ") is None


def test_the_layout_defaults_to_the_mode_and_may_differ() -> None:
    check = {"id": "c", "anchor": "c?", "mode": "check", "answers": [ACCEPT]}
    assert load(check).entries[0].panel.layout == "check"
    assert load(dict(check, layout="decision")).entries[0].panel.layout == "decision"
    assert load(review(layout="check")).entries[0].panel.layout == "check"


def test_the_panel_keys_belong_on_an_entry() -> None:
    data = dict(doc({"id": "g", "anchor": "g", "mode": "auto", "answer": ""}), layout="decision")
    with pytest.raises(PromptsError, match="'layout' belongs on an entry"):
        parse_prompts(data, source=SOURCE)


def test_evidence_without_answers_and_a_header_alone_are_fine() -> None:
    entry = {"id": "c", "anchor": "c?", "mode": "check", "evidence": {"records": ["*.json"]}}
    spec = load(entry).entries[0].panel
    assert not spec.has_panel and spec.evidence.records == ("*.json",)


# --------------------------------------------------------------------------- #
# refusals: where the keys may be
# --------------------------------------------------------------------------- #


def test_panel_keys_are_refused_on_an_auto_entry() -> None:
    auto = {"id": "g", "anchor": "grid", "mode": "auto", "answer": "", "layout": "check"}
    refused(auto, "'layout' applies to check and decision entries only, not to an auto entry")


def test_an_unknown_entry_key_lists_the_panel_keys() -> None:
    text = refused(review(answer_list=[]), "unknown key 'answer_list'")
    assert "answers, header, header_regex, layout, evidence, evidence_command, row_fill, free_text" in text


# --------------------------------------------------------------------------- #
# refusals: answers
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("value", [[], {}, "accept", None])
def test_answers_must_be_a_non_empty_list(value) -> None:
    refused(review(answers=value, row_fill=...), "'answers' must be a non-empty list")


@pytest.mark.parametrize(
    "answer, expected",
    [
        ("accept", "answers[0]: must be an object"),
        ({"label": "A", "template": "a", "terminal": True, "send": "a"}, "answers[0]: unknown key 'send'"),
        ({"template": "a", "terminal": True}, "answers[0]: 'label' is missing"),
        ({"label": "A", "terminal": True}, "answers[0]: 'template' is missing"),
        ({"label": "A", "template": "a"}, "answers[0]: 'terminal' is missing"),
        ({"label": " ", "template": "a", "terminal": True}, "answers[0]: 'label' is blank"),
        ({"label": 3, "template": "a", "terminal": True}, "answers[0]: 'label' must be a text"),
        ({"label": "A", "template": "a\nb", "terminal": True}, "answers[0] ('A'): 'template' must be one line"),
        ({"label": "A", "template": 5, "terminal": True}, "answers[0] ('A'): 'template' must be a text"),
        ({"label": "A", "template": "a", "terminal": "yes"}, "answers[0] ('A'): 'terminal' must be true or false"),
        ({"label": "A", "template": "a", "terminal": True, "enabled_when": " "}, "'enabled_when' is blank"),
        ({"label": "A", "template": "a", "terminal": True, "enabled_when": 1}, "'enabled_when' must be a text"),
        ({"label": "A", "template": "a", "terminal": True, "proposal": "yes"}, "'proposal' must be true or false"),
        ({"label": "A", "template": "a", "terminal": True, "fields": {}}, "'fields' must be a list"),
    ],
)
def test_answer_refusals(answer, expected) -> None:
    refused(with_answer(answer), expected)


@pytest.mark.parametrize(
    "template, expected",
    [
        ("k {n", "is not a valid template"),
        ("k n}", "is not a valid template"),
        ("k {n!r}", "a placeholder is a plain name in braces"),
        ("k {n:>3}", "a placeholder is a plain name in braces"),
        ("k {n.real}", "a placeholder is a plain name in braces"),
        ("k {0}", "a placeholder is a plain name in braces"),
        ("k {m}", "uses {m}, which is not one of its fields (n)"),
        ("k", "field 'n' is never used in 'template' 'k'"),
    ],
)
def test_template_refusals(template, expected) -> None:
    refused(with_answer(dict(REFIT, template=template)), "answers[0] ('Refit with N'): ", expected)


def test_literal_braces_and_an_empty_template() -> None:
    braces = {"label": "B", "template": "{{x}} {n}", "terminal": True,
              "fields": [{"key": "n", "label": "N", "type": "int"}]}
    enter = {"label": "Keep", "template": "", "terminal": True}
    answers = load(review(answers=[braces, enter], row_fill=...)).entries[0].panel.answers
    assert answers[0].render({"n": "4"}) == "{x} 4" and answers[1].render({}) == ""


def test_labels_are_unique_and_one_proposal_at_most() -> None:
    refused(review(answers=[ACCEPT, dict(UNDO, label="Accept")], row_fill=...), "answers[1]: duplicate label 'Accept'")
    refused(review(answers=[ACCEPT, dict(UNDO, proposal=True)], row_fill=...), "more than one answer is the proposal")


# --------------------------------------------------------------------------- #
# refusals: fields
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "field, expected",
    [
        ("f", "fields[0]: must be an object"),
        ({"key": "f", "label": "F", "type": "int", "default": 1}, "fields[0]: unknown key 'default'"),
        ({"label": "F", "type": "int"}, "'key' is missing"),
        ({"key": "f", "type": "int"}, "'label' is missing"),
        ({"key": "f", "label": "F"}, "'type' is missing"),
        ({"key": "1f", "label": "F", "type": "int"}, "'key' '1f' must be a name"),
        ({"key": "f", "label": "", "type": "int"}, "fields[0] (key 'f'): 'label' is blank"),
        ({"key": "f", "label": "F", "type": "number"}, "'type' 'number' is not one of int, float, choice, text, int_list"),
        ({"key": "f", "label": "F", "type": "int", "choices": ["1"]}, "'choices' does not apply to a int field"),
        ({"key": "f", "label": "F", "type": "text", "min": 1}, "'min' does not apply to a text field"),
        ({"key": "f", "label": "F", "type": "float", "separator": ","}, "'separator' does not apply to a float field"),
        ({"key": "f", "label": "F", "type": "choice", "choices": ["a"], "min_items": 1}, "'min_items' does not apply"),
        ({"key": "f", "label": "F", "type": "int", "min": 1.5}, "'min' must be a whole number"),
        ({"key": "f", "label": "F", "type": "int", "max": True}, "'max' must be a whole number"),
        ({"key": "f", "label": "F", "type": "float", "min": "0"}, "'min' must be a finite number"),
        ({"key": "f", "label": "F", "type": "float", "max": float("inf")}, "'max' must be a finite number"),
        ({"key": "f", "label": "F", "type": "int", "min": 5, "max": 1}, "'min' (5) is greater than 'max' (1)"),
        ({"key": "f", "label": "F", "type": "choice"}, "'choices' must be a non-empty list"),
        ({"key": "f", "label": "F", "type": "choice", "choices": []}, "'choices' must be a non-empty list"),
        ({"key": "f", "label": "F", "type": "choice", "choices": ["a", " "]}, "every choice is a non-blank"),
        ({"key": "f", "label": "F", "type": "choice", "choices": ["a", "a"]}, "'choices' lists a value twice"),
        ({"key": "f", "label": "F", "type": "int_list", "min_items": 0}, "'min_items' must be a whole number of at least 1"),
        ({"key": "f", "label": "F", "type": "int_list", "separator": ""}, "'separator' must be a one-line text"),
        ({"key": "f", "label": "F", "type": "int_list", "separator": "-"}, "may not hold a digit, '+' or '-'"),
        ({"key": "f", "label": "F", "type": "int_list", "separator": "0"}, "may not hold a digit"),
    ],
)
def test_field_refusals(field, expected) -> None:
    refused(with_field(field), "answers[0] ('A'): ", expected)


@pytest.mark.parametrize(
    "field, expected",
    [
        ({"key": "f", "label": "F", "type": "int", "min": 0, "min_exclusive": True}, "'min_exclusive' does not apply to a int field"),
        ({"key": "f", "label": "F", "type": "float", "min_exclusive": True}, "'min_exclusive' needs 'min'"),
        ({"key": "f", "label": "F", "type": "float", "max": 1, "max_exclusive": "yes"}, "'max_exclusive' must be true or false"),
        ({"key": "f", "label": "F", "type": "float", "min": 2, "max": 2, "max_exclusive": True},
         "no value is between 'min' and 'max' (2) once a bound is exclusive"),
    ],
)
def test_exclusive_bound_refusals(field, expected) -> None:
    refused(with_field(field), expected)


def test_free_text_refusals() -> None:
    refused(review(free_text="no"), "'free_text' must be true or false")
    refused({"id": "c", "anchor": "c?", "mode": "check", "free_text": False}, "'free_text': false needs 'answers'")
    assert load(review(free_text=False)).entries[0].panel.free_text is False
    assert load(review()).entries[0].panel.free_text is True


def test_field_keys_are_unique() -> None:
    answer = {"label": "A", "template": "{f} {f}", "terminal": True,
              "fields": [{"key": "f", "label": "F", "type": "int"}, {"key": "f", "label": "G", "type": "int"}]}
    refused(with_answer(answer), "fields[1]: duplicate key 'f'")


# --------------------------------------------------------------------------- #
# refusals: header, layout, evidence, evidence_command, row_fill
# --------------------------------------------------------------------------- #


def test_header_refusals() -> None:
    refused(review(header_regex=...), "'header' and 'header_regex' go together")
    refused(review(header=...), "'header' and 'header_regex' go together")
    refused(review(header=" "), "'header' is blank")
    refused(review(header_regex="(?P<k>\\d+"), "'header_regex' '(?P<k>\\\\d+' is not a valid regular expression")
    refused(review(header="Set {set}"), "'header' uses {set}, which is not a named group of 'header_regex' (k)")
    refused(review(header="K {", header_regex="(?P<k>.)"), "'header' 'K {' is not a valid template")


def test_layout_refusal() -> None:
    refused(review(layout="panel"), "'layout' 'panel' is not one of check, decision")


@pytest.mark.parametrize(
    "evidence, expected",
    [
        ([], "evidence: must be an object"),
        ({}, "evidence: names no globs"),
        ({"images": ["*.png"]}, "evidence: unknown key 'images' (allowed: figures, tables, records)"),
        ({"figures": "*.png"}, "evidence: 'figures' must be a non-empty list of globs"),
        ({"tables": []}, "evidence: 'tables' must be a non-empty list of globs"),
        ({"figures": ["C:/x/*.png"]}, "evidence: 'figures' 'C:/x/*.png' must be relative to the run folder"),
        ({"tables": ["../*.csv"]}, "evidence: 'tables' '../*.csv' must be relative to the run folder"),
        ({"records": ["sub/"]}, "evidence: 'records' 'sub/' must end in a file name"),
        ({"figures": ["a**/x.png"]}, "'**' must stand alone between slashes"),
        ({"figures": [" "]}, "evidence: 'figures' must be a non-empty glob"),
    ],
)
def test_evidence_refusals(evidence, expected) -> None:
    refused(review(evidence=evidence), expected)


@pytest.mark.parametrize(
    "command, expected",
    [
        (" ", "evidence_command: the template is blank"),
        ("{python} x\n{run_dir}", "evidence_command: the template must be one line"),
        ("{python} x.py {run_dir} {json_file}", "'{json_file}' belongs to import_config only"),
        ("{python} x.py {run_dir} {when}", "unknown placeholder '{when}' (allowed: {python}, {action}, "
                                           "{params_file}, {run_dir}, {prompt_id}, {evidence_dir}, "
                                           "{input:<key>})"),
        ("{python} x.py {run_dir:x}", "unknown placeholder '{run_dir:x}'"),
        ("{python} x.py {run_dir} {input}", "'{input}' needs a key"),
        ("{python} x.py {prompt_id}", "uses neither {evidence_dir} nor {run_dir}"),
    ],
)
def test_evidence_command_refusals(command, expected) -> None:
    refused(review(evidence_command=command), expected)


def test_an_evidence_command_may_write_into_its_own_folder_only() -> None:
    command = "{python} x.py evidence {prompt_id} --out {evidence_dir}"
    assert load(review(evidence_command=command)).entries[0].panel.evidence_command == command


def test_evidence_command_inputs_and_params_follow_the_action() -> None:
    command = "{python} x.py {run_dir} {input:cloud} {params_file}"
    assert load(review(evidence_command=command), inputs=["cloud"]).entries[0].panel.evidence_command == command
    refused(review(evidence_command=command), "{input:cloud} names no input of this action (its inputs: previous)",
            inputs=["previous"])
    refused(review(evidence_command=command), "uses {params_file} but the action declares no params file",
            inputs=["cloud"], no_params=True)


@pytest.mark.parametrize("entry_id", ["a/b", "con", "CON.txt", "lpt1", "end.", "-x", "x" * 65, "a b"])
def test_an_evidence_command_needs_a_safe_id(entry_id: str) -> None:
    with pytest.raises(PromptsError, match="names its evidence folder"):
        load(review(id=entry_id))
    assert load(review(id=entry_id, evidence_command=...)).entries[0].id == entry_id   # no command: any id


@pytest.mark.parametrize(
    "row_fill, expected",
    [
        ({}, "row_fill: must be a non-empty list"),
        ([], "row_fill: must be a non-empty list"),
        (["x"], "row_fill[0]: must be an object"),
        ([{"file": "t.csv", "answer": "Adopt", "map": {"K": "k"}, "when": 1}], "row_fill[0]: unknown key 'when'"),
        ([{"answer": "Adopt", "map": {"K": "k"}}], "row_fill[0]: 'file' is missing"),
        ([{"file": "sub/t.csv", "answer": "Adopt", "map": {"K": "k"}}], "'file' 'sub/t.csv' is a file name, without a folder"),
        ([{"file": "t.csv", "answer": "Adopt K", "map": {"K": "k"}}], "'answer' 'Adopt K' is not the label of one of the answers"),
        ([{"file": "t.csv", "answer": "Adopt", "map": {}}], "'map' must be a non-empty object"),
        ([{"file": "t.csv", "answer": "Adopt", "map": {" ": "k"}}], "'map' has a blank column name"),
        ([{"file": "t.csv", "answer": "Adopt", "map": {"K": "n"}}], "'map' 'K': 'n' is not a field of the answer 'Adopt' (method, k)"),
    ],
)
def test_row_fill_refusals(row_fill, expected) -> None:
    refused(review(row_fill=row_fill), expected)


def test_row_fill_needs_answers() -> None:
    entry = {"id": "c", "anchor": "c?", "mode": "check",
             "row_fill": [{"file": "t.csv", "answer": "A", "map": {"K": "k"}}]}
    refused(entry, "row_fill: needs 'answers'")


# --------------------------------------------------------------------------- #
# the rules the panel applies
# --------------------------------------------------------------------------- #


def field(kind: str, **over) -> AnswerField:
    return AnswerField(key="f", label="F", type=kind, **over)


@pytest.mark.parametrize(
    "text, value, problem",
    [("4", 4, ""), (" +4 ", 4, ""), ("-0", None, "at least 2"), ("007", 7, ""), ("", None, "type a value"),
     ("4.0", None, "a whole number"), ("1_000", None, "a whole number"), ("4 5", None, "a whole number"),
     ("1", None, "at least 2"), ("10", None, "at most 9"), ("2", 2, ""), ("9", 9, "")],
)
def test_int_values(text, value, problem) -> None:
    assert field("int", min=2, max=9).parse(text) == (value, problem)


@pytest.mark.parametrize(
    "text, value, problem",
    [("2.5", 2.5, ""), (".5", 0.5, ""), ("1e-3", 0.001, ""), ("3", 3.0, ""), ("-0.0", -0.0, ""),
     ("2,5", None, "a number"), ("nan", None, "a number"), ("inf", None, "a number"),
     ("1e999", None, "a finite number"), ("0x10", None, "a number"), ("", None, "type a value"),
     ("10.5", None, "at most 10"), ("-1", None, "at least -0.5")],
)
def test_float_values(text, value, problem) -> None:
    assert field("float", min=-0.5, max=10).parse(text) == (value, problem)


def test_choice_text_and_list_values() -> None:
    choice = field("choice", choices=("ward", "kmeans"))
    assert choice.parse("ward") == ("ward", "") and choice.parse("Ward")[1] == "choose one of the offered values"
    text = field("text")
    assert text.parse(" a note ") == (" a note ", "") and text.parse("  ")[1] == "type a text"
    assert text.parse("a\nb")[1] == "one line only"
    strict = field("float", min=0, max=90, min_exclusive=True, max_exclusive=True)
    assert strict.parse("0") == (None, "more than 0") and strict.parse("90") == (None, "less than 90")
    assert strict.parse("45") == (45.0, "") and strict.parse("1e-12") == (1e-12, "")
    items = field("int_list", min=1, min_items=2)
    assert items.parse("1,1") == (None, "each value once (1 is there twice)")
    assert items.parse(" 1 , 2 ") == ([1, 2], "") and items.sent_text(" 1 , 2 ") == "1,2"
    assert items.parse("1")[1] == "at least 2 items"
    assert items.parse("1,,2")[1] == "an empty item between separators"
    assert items.parse("1,0")[1] == "each item at least 1"
    assert items.parse("1;2")[1] == "whole numbers separated by ','"
    assert items.parse("")[1] == "at least 2 items"
    spaced = field("int_list", separator=" ")
    assert spaced.parse(" 3  4 ") == ([3, 4], "") and spaced.sent_text(" 3  4 ") == "3 4"


def test_the_text_sent_and_the_values_recorded() -> None:
    answer = PromptAnswer(label="Adopt", template="{method} {k}", terminal=True,
                          fields=(AnswerField(key="method", label="M", type="choice", choices=("ward",)),
                                  AnswerField(key="k", label="K", type="int", min=2)))
    assert answer.render({"method": "ward", "k": " 4 "}) == "ward 4"
    assert answer.values({"method": "ward", "k": "4"}) == ({"method": "ward", "k": 4}, {})
    assert answer.values({"method": "", "k": "1"})[1] == {"method": "choose one of the offered values",
                                                         "k": "at least 2"}


def test_offered_answers_follow_enabled_when() -> None:
    panel = load(review()).entries[0].panel
    with_undo = "Model review (K = 3): action? [k N = refit / u = undo / <method> N = adopt / accept]: "
    without = "Model review (K = 3): action? [k N = refit / <method> N = adopt / accept]: "
    assert [a.label for a in panel.offered(with_undo)] == ["Refit with N", "Merge sets", "Undo", "Adopt", "Accept"]
    assert [a.label for a in panel.offered(without)] == ["Refit with N", "Merge sets", "Adopt", "Accept"]


def test_the_header_from_the_question_line() -> None:
    panel = load(review()).entries[0].panel
    assert panel.header_text("Model review (K = 3): action? ") == "K = 3"
    assert panel.header_text("Model review: action? ") is None              # no match: no header
    optional = load(review(header="K={k} {note}", header_regex=r"\(K = (?P<k>\d+)\)(?P<note> !)?")).entries[0].panel
    assert optional.header_text("(K = 4) action") == "K=4 "                  # a group that took no part


# --------------------------------------------------------------------------- #
# review V11: edges the validation and the parsing must hold
# --------------------------------------------------------------------------- #


def test_a_huge_whole_number_is_refused_not_raised() -> None:
    assert field("int", max=9).parse("5" * 5000) == (None, "a whole number of at most 100 digits")
    assert field("int_list").parse("1," + "5" * 5000)[1] == "whole numbers of at most 100 digits"


def test_overflowing_regexes_and_numbers_are_refusals() -> None:
    refused(review(header="h", header_regex="x{4294967296}"), "'header_regex'", "is not a valid regular expression")
    refused(review(header="h", header_regex="(" * 2000 + "x" + ")" * 2000), "is not a valid regular expression")
    refused(with_field({"key": "f", "label": "F", "type": "float", "min": 10 ** 400}), "'min' must be a finite number")


def test_a_multiple_input_must_be_its_own_token() -> None:
    command = "{python} x.py {evidence_dir} --clouds={input:clouds}"
    refused(review(evidence_command=command), "{input:clouds} is a multiple input - give it its own token",
            inputs={"clouds": True})
    assert load(review(evidence_command="{python} x.py {evidence_dir} {input:clouds}"), inputs={"clouds": True})
    assert load(review(evidence_command=command), inputs={"clouds": False})


def test_an_int_list_no_value_can_satisfy_is_refused() -> None:
    refused(with_field({"key": "f", "label": "F", "type": "int_list", "min": 1, "max": 2, "min_items": 3}),
            "no list of 3 distinct values fits between 'min' (1) and 'max' (2)")
    assert load(with_field({"key": "f", "label": "F", "type": "int_list", "min": 1, "max": 3, "min_items": 3}))
