"""Session L3: the stop answers of the geohazard questions (amendment A15,
architecture section 27) - "role": "stop" exactly on the answers whose engine
meaning is to end the run, read from the engine interface description: every
EI answer the button sends has the effect "stop: SystemExit '...'" (or, for a
button that sends Enter, the prompt's enter says "stops: SystemExit '...'").
The role comes from the overlay through the generator; nothing else in the
questions changed; the shell lists those answers under "Stop the run"."""

from __future__ import annotations

import hashlib
import json
import re

from geohazard_support import ENGINE_DIR, adapter, interface, sibling
from lithocloud.core import load_manifest, load_params
from lithocloud.core.prompts import load_prompts

PROMPTS = json.loads((ENGINE_DIR / "prompts_run.json").read_text(encoding="utf-8"))
OVERLAY = json.loads((ENGINE_DIR / "form_overlay.json").read_text(encoding="utf-8"))
STOP = re.compile(r"stops?: SystemExit '")
#: the answers the brief names as candidates, all four backed by EI (session L3)
EXPECTED = {("01.mapping_accept", "Quit"), ("02.local_frame_choice", "Stop"),
            ("03.adoption_confirmation", "Quit — nothing is saved"), ("04.legacy_normal_radius", "Stop")}


def ei_effect(prompt: dict, link: str) -> str:
    answer = next((item for item in prompt.get("answers", []) if item.get("answer") == link), None)
    if answer is not None:
        return str(answer.get("effect", ""))
    return str(prompt.get("enter", "")) if link == "" else ""


def links(pid: str, label: str) -> list:
    entry = OVERLAY["prompts"]["entries"][pid]
    button = next(item for item in entry["answers"] if item["label"] == label)
    return button["ei"] if isinstance(button["ei"], list) else [button["ei"]]


def stop_answers() -> set:
    return {(entry["id"], answer["label"]) for entry in PROMPTS["prompts"]
            for answer in entry.get("answers", []) if answer.get("role") == "stop"}


def test_the_stop_answers_of_the_generated_file() -> None:
    assert stop_answers() == EXPECTED
    for entry in PROMPTS["prompts"]:
        for answer in entry.get("answers", []):
            assert answer.get("role") in (None, "stop"), (entry["id"], answer["label"])
            if answer.get("role") == "stop":
                assert answer["terminal"] is True, (entry["id"], answer["label"])


def test_the_overlay_carries_the_role_and_the_generator_writes_it() -> None:
    marked = {(pid, item["label"]) for pid, entry in OVERLAY["prompts"]["entries"].items()
              for item in entry.get("answers", []) if item.get("role") == "stop"}
    assert marked == stop_answers() == EXPECTED


@sibling
def test_every_stop_answer_ends_the_run_in_the_engine_interface() -> None:
    prompts = {prompt["id"]: prompt for prompt in interface()["prompts"]}
    for pid, label in sorted(EXPECTED):
        effects = [ei_effect(prompts[pid], link) for link in links(pid, label)]
        assert effects and all(STOP.match(effect) for effect in effects), (pid, label, effects)


@sibling
def test_no_other_answer_ends_the_run_in_the_engine_interface() -> None:
    """Every other button - the two CRS 'No' answers among them - sends EI
    answers that go on (or stop only on a bad value, as 05.face_adopt's typed
    pair): none is a stop answer."""
    prompts = {prompt["id"]: prompt for prompt in interface()["prompts"]}
    checked = 0
    for pid, entry in OVERLAY["prompts"]["entries"].items():
        for item in entry.get("answers", []):
            if (pid, item["label"]) in EXPECTED:
                continue
            effects = [ei_effect(prompts[pid], link) for link in links(pid, item["label"])]
            assert not any(STOP.match(effect) for effect in effects), (pid, item["label"], effects)
            checked += 1
    assert checked >= 30
    crs_no = [ei_effect(prompts[pid], "n / no") for pid in ("02.crs_las_trust", "02.crs_magnitude_confirm")]
    assert all(effect.startswith("continue to ") for effect in crs_no), crs_no


@sibling
def test_the_operator_stops_of_the_launch_are_stop_answers() -> None:
    """The three operator stops the adapter reads as a cancel (launch.operator_stops,
    a SystemExit each) are stop answers too; the fourth stop answer - Enter at the
    legacy 04 radius - ends with the engine's own message, a refusal to the adapter."""
    for stop in adapter.LAUNCH["operator_stops"]:
        entry = OVERLAY["prompts"]["entries"][stop["prompt"]]
        button = next(item for item in entry["answers"]
                      if stop["answer"] in (item["ei"] if isinstance(item["ei"], list) else [item["ei"]]))
        assert button.get("role") == "stop", stop


def test_the_shell_lists_them_last_under_stop_the_run() -> None:
    engine = load_manifest(ENGINE_DIR)
    action = engine.action("run")
    spec = load_prompts(engine.prompts_path("run"), params=load_params(engine.params_path("run")),
                        inputs={slot.key: slot.multiple for slot in action.inputs})
    listed = set()
    for entry in spec.entries:
        offered = entry.panel.offered(" ".join(answer.enabled_when for answer in entry.panel.answers
                                               if answer.enabled_when))
        stops = [answer.label for answer in offered if answer.stops]
        assert stops == [answer.label for answer in offered[len(offered) - len(stops):]], entry.id
        listed |= {(entry.id, label) for label in stops}
    assert listed == EXPECTED                                          # all four, each last in its question


#: sha256 of engines/geohazard/prompts_run.json of version 1.9.1 (commit b37364a), as json.dumps(indent=2)
PROMPTS_191 = "d51778585ad3db40e339696d4dfc6dfb924b02cbef4d1a7daac77915aac989a0"


def test_nothing_else_in_the_questions_changed() -> None:
    """Session L3 adds the role only: without it, the file - labels,
    templates, fields, modes, auto_if, order, evidence - is 1.9.1's."""
    without = json.loads(json.dumps(PROMPTS))
    for entry in without["prompts"]:
        for answer in entry.get("answers", []):
            answer.pop("role", None)
    text = json.dumps(without, ensure_ascii=False, indent=2).encode("utf-8")
    assert hashlib.sha256(text).hexdigest() == PROMPTS_191
