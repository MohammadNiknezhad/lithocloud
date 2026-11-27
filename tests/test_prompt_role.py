"""Amendment A15 (session L2): the answer key "role" - its only value
"stop", refused otherwise (naming the file, the entry and the answer), a
file without it loading as before, and the stop answers listed last. Pure
Python, no Qt."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from lithocloud.core import PromptsError, load_manifest, load_params, parse_prompts
from lithocloud.core.prompt_panel import ANSWER_KEYS, ROLES
from lithocloud.core.prompts import PROMPTS_SCHEMA_VERSION, load_prompts

SOURCE = "C:/engines/x/prompts_ask.json"
REPO = Path(__file__).resolve().parents[1]

QUIT = {"label": "Quit — nothing is saved", "template": "q", "terminal": True, "role": "stop"}
SAVE = {"label": "Save", "template": "s", "terminal": True}
BACK = {"label": "Back to the review", "template": "b", "terminal": False}
ADOPT = {"label": "Adopt", "template": "{method} {k}", "terminal": True,
         "fields": [{"key": "method", "label": "Method", "type": "choice", "choices": ["ward", "kmeans"]},
                    {"key": "k", "label": "K", "type": "int", "min": 2, "max": 9}]}


def doc(*answers, **entry_over) -> dict:
    entry = {"id": "confirm", "anchor": "Save this model", "mode": "decision",
             "answers": [copy.deepcopy(answer) for answer in answers]}
    entry.update(entry_over)
    return {"schema": 1, "prompts": [entry]}


def panel(*answers, **entry_over):
    return parse_prompts(doc(*answers, **entry_over), source=SOURCE).entries[0].panel


def test_role_is_an_answer_key_whose_only_value_is_stop() -> None:
    assert "role" in ANSWER_KEYS and ROLES == ("stop",)
    spec = panel(SAVE, QUIT)
    quit_answer = spec.answer("Quit — nothing is saved")
    assert quit_answer.role == "stop" and quit_answer.stops
    assert spec.answer("Save").role is None and not spec.answer("Save").stops


def test_the_schema_stays_1() -> None:
    assert PROMPTS_SCHEMA_VERSION == 1
    data = doc(SAVE, QUIT)
    data["schema"] = 2
    with pytest.raises(PromptsError, match="schema 2 is not supported"):
        parse_prompts(data, source=SOURCE)


@pytest.mark.parametrize("value", ["quit", "Stop", "STOP", "", " stop", None, True, 1, ["stop"], {"stop": True}])
def test_any_other_role_is_refused_naming_the_file_the_entry_and_the_answer(value) -> None:
    bad = dict(QUIT, role=value)
    with pytest.raises(PromptsError) as info:
        parse_prompts(doc(SAVE, bad), source=SOURCE)
    text = str(info.value)
    assert text.startswith(SOURCE + ": prompts[0] (id 'confirm'): answers[1] ('Quit — nothing is saved'): "), text
    assert "'role' must be \"stop\", not {0!r}".format(value) in text, text


def test_stop_answers_are_listed_last_in_file_order_the_others_unchanged() -> None:
    other_quit = dict(QUIT, label="Abort", template="a")
    spec = panel(QUIT, SAVE, other_quit, BACK, ADOPT)
    assert [item.label for item in spec.offered("Save this model? ")] == [
        "Save", "Back to the review", "Adopt", "Quit — nothing is saved", "Abort"]
    assert [item.label for item in spec.answers] == [                   # the file's order is kept as read
        "Quit — nothing is saved", "Save", "Abort", "Back to the review", "Adopt"]


def test_enabled_when_still_decides_what_is_offered() -> None:
    gated = dict(QUIT, enabled_when="q = quit")
    spec = panel(SAVE, gated)
    assert [item.label for item in spec.offered("Save? [s = save / q = quit]")] == ["Save", "Quit — nothing is saved"]
    assert [item.label for item in spec.offered("Save? [s = save]")] == ["Save"]


def test_a_file_without_the_key_loads_and_lists_as_before() -> None:
    spec = panel(SAVE, BACK, ADOPT)
    assert all(item.role is None for item in spec.answers)
    assert spec.offered("x") == spec.answers                            # file order, nothing moved


def test_a_stop_answer_is_chosen_and_sent_like_any_answer() -> None:
    spec = panel(SAVE, dict(QUIT, fields=[{"key": "why", "label": "Why", "type": "text"}], template="q {why}"))
    quit_answer = spec.answer("Quit — nothing is saved")
    values, problems = quit_answer.values({"why": "bad data"})
    assert problems == {} and values == {"why": "bad data"}
    assert quit_answer.render({"why": "bad data"}) == "q bad data"


def test_the_demo_marks_one_answer_stop_its_quit() -> None:
    engine = load_manifest(REPO / "engines" / "_demo")
    action = engine.action("ask")
    spec = load_prompts(engine.prompts_path("ask"), params=load_params(engine.params_path("ask")),
                        inputs={slot.key: slot.multiple for slot in action.inputs})
    stops = [(entry.id, answer.label) for entry in spec.entries for answer in entry.panel.answers if answer.stops]
    assert stops == [("confirm", "Quit")]


def test_the_geohazard_prompts_file_loads_and_without_the_key_lists_as_before() -> None:
    """Session L3 gave four geohazard answers "role": "stop" (from its engine
    interface): the file loads, its only role is stop, its stop answers come
    last; and the same file without the key - as it was at L2 - loads and
    lists every answer in file order."""
    engine = load_manifest(REPO / "engines" / "geohazard")
    for action_id in ("run", "redo_stage"):
        action = engine.action(action_id)
        if action.prompts is None:
            continue
        how = {"params": load_params(engine.params_path(action_id)),
               "inputs": {slot.key: slot.multiple for slot in action.inputs}}
        spec = load_prompts(engine.prompts_path(action_id), **how)
        for entry in spec.entries:
            assert all(answer.role in (None, "stop") for answer in entry.panel.answers), entry.id
            offered = entry.panel.offered("")
            stops = [answer for answer in offered if answer.stops]
            assert list(offered[len(offered) - len(stops):]) == stops, entry.id
        data = json.loads(engine.prompts_path(action_id).read_text(encoding="utf-8"))
        for item in data["prompts"]:
            for answer in item.get("answers", []):
                answer.pop("role", None)
        without = parse_prompts(data, source="prompts_run.json without role", **how)
        for entry in without.entries:
            assert all(answer.role is None for answer in entry.panel.answers), entry.id
            assert entry.panel.offered("") == tuple(
                answer for answer in entry.panel.answers if answer.enabled_when is None), entry.id
