"""Session V12: the geohazard plug's questions through the shell (driven mode
with the prompt panel, architecture sections 24 and 25).

The generated prompts_run.json as the shell's own loader reads it for both run
actions, the classes, the run option 'Accept input proposals' and its auto_if,
free_text, the buttons against the engine interface's (EI) accepted answers,
the headers on real question lines, the generator's refusals, and the
adapter's evidence command (the K table copied from the engine's own files) on
fake run folders. Tests that read EI or run the generator carry the sibling
mark: skipped, never failed, without ../geohazard-pipeline.
"""

from __future__ import annotations

import copy
import csv
import json
import re
from pathlib import Path

import pytest

from geohazard_support import ENGINE_DIR, RUN_ACTIONS, adapter, generator, interface, preset_params, sibling
from lithocloud.core import load_manifest, load_params
from lithocloud.core.evidence import parse_evidence
from lithocloud.core.manifest import render_prompt_command
from lithocloud.core.prompts import PROMPT_MODES, PROMPTS_SCHEMA_VERSION, load_prompts

PROMPTS = json.loads((ENGINE_DIR / "prompts_run.json").read_text(encoding="utf-8"))
TABLE = json.loads((ENGINE_DIR / "form_table.json").read_text(encoding="utf-8"))
OVERLAY = json.loads((ENGINE_DIR / "form_overlay.json").read_text(encoding="utf-8"))
ENTRIES = {entry["id"]: entry for entry in PROMPTS["prompts"]}
OPTION = "accept_input_proposals"

#: the classes of the brief (V12 item 2), entry ids in EI order
AUTO = ("03.normal_radius", "03.normals_source", "03.flip_normals", "05.legacy_exclusion", "05.friction",
        "05.legacy_min_chain_length", "05.legacy_edge_categories", "06.point_radius")
CHECK = ("01.mapping_accept", "01.mapping_index", "01.spacing", "01.spacing_confirm", "02.crs_las_trust",
         "02.crs_magnitude_confirm", "02.local_frame_choice", "02.rotation_angle", "04.legacy_normal_radius",
         "05.face_adopt")
DECISION = ("03.joint_set_review", "03.adoption_confirmation", "05.candidate_role", "05.role_justification")
#: the only entries 'Accept input proposals' answers (brief item 2b; decisions 9 and 10)
AUTO_IF = ("01.mapping_accept", "01.spacing", "02.crs_las_trust", "02.crs_magnitude_confirm")
#: the check / decision questions EI marks as crashing (unguarded) or stopping at the first bad answer
NO_FREE_TEXT = ("02.rotation_angle", "04.legacy_normal_radius", "05.face_adopt")
#: every button: (entry, label) -> (template, terminal)
BUTTONS = {
    ("01.mapping_accept", "Accept the mapping"): ("y", True),
    ("01.mapping_accept", "Edit the mapping"): ("e", False),
    ("01.mapping_accept", "Quit"): ("q", True),
    ("01.mapping_index", "Keep"): ("", True),
    ("01.mapping_index", "None"): ("-", True),
    ("01.mapping_index", "Column index"): ("{index}", True),
    ("01.spacing", "Use the measured spacing"): ("", True),
    ("01.spacing", "Use another value (m)"): ("{spacing}", True),
    ("01.spacing_confirm", "Confirm"): ("YES", True),
    ("01.spacing_confirm", "Choose again"): ("", False),
    ("02.crs_las_trust", "Yes"): ("y", True),
    ("02.crs_las_trust", "No"): ("n", True),
    ("02.crs_magnitude_confirm", "Yes"): ("y", True),
    ("02.crs_magnitude_confirm", "No"): ("n", True),
    ("02.local_frame_choice", "+Y is north (I am sure)"): ("1", True),
    ("02.local_frame_choice", "Give a rotation"): ("2", False),
    ("02.local_frame_choice", "Stop"): ("3", True),
    ("02.rotation_angle", "Use this angle"): ("{angle}", True),
    ("03.joint_set_review", "Adopt a method's fit at K"): ("{method} {K}", True),
    ("03.joint_set_review", "Accept the selected valid K"): ("accept", True),
    ("03.joint_set_review", "Keep the model shown"): ("", True),
    ("03.joint_set_review", "Refit with N sets"): ("k {N}", False),
    ("03.joint_set_review", "Merge sets"): ("m {ids}", False),
    ("03.joint_set_review", "Undo"): ("u", False),
    ("03.adoption_confirmation", "Save and continue"): ("s", True),
    ("03.adoption_confirmation", "Back to the review"): ("b", False),
    ("03.adoption_confirmation", "Quit — nothing is saved"): ("q", True),
    ("04.legacy_normal_radius", "Use this radius (m)"): ("{radius}", True),
    ("04.legacy_normal_radius", "Stop"): ("", True),
    ("05.face_adopt", "Adopt the proposed face"): ("", True),
    ("05.face_adopt", "PCA estimate"): ("2", True),
    ("05.face_adopt", "Axial estimate"): ("3", True),
    ("05.face_adopt", "Flip 180 deg"): ("f", True),
    ("05.face_adopt", "Set by hand"): ("{dip},{dipdir}", True),
    ("05.candidate_role", "Joint family"): ("j", False),
    ("05.candidate_role", "Face surface"): ("f", False),
    ("05.candidate_role", "Leave unresolved"): ("u", True),
    ("05.candidate_role", "Exclude"): ("x", True),
    ("05.role_justification", "No justification"): ("", True),
    ("05.role_justification", "Give a justification"): ("{text}", True),
}
#: the EI answers no button offers, each left to 'Other answer...' (brief item 7: named)
LEFT = {
    "01.spacing": ["<not a number>"],
    "01.spacing_confirm": ["<the same number retyped>", "<anything else>"],
    "05.candidate_role": [""],
}
#: what each EI answer text stands for, as a regex of the text a button sends (V12 item 7)
NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
EI_ANSWER_TEXT = {
    "": r"", "y": r"y", "e": r"e", "q": r"q", "-": r"-", "YES": r"YES", "y / yes": r"y|yes", "n / no": r"n|no",
    "1": r"1", "2": r"2", "3": r"3", "f": r"f", "s": r"s", "b": r"b", "u": r"u", "j": r"j", "x": r"x",
    "accept": r"accept",
    "<int 0..n_columns-1>": r"\d+",
    "<number, ratio to the measured median in [0.5, 2]>": NUMBER,
    "<number, ratio in [0.1, 0.5) or (2, 10]>": NUMBER,
    "<number, ratio < 0.1 or > 10, not finite or <= 0>": NUMBER,
    "<number in degrees>": NUMBER,
    "<number in metres, finite and > 0>": NUMBER,
    "<method> K": r"(?:watson|spherical_kmeans|gmm) \d+",
    "k N": r"k \d+",
    "m i,j,...": r"m \d+(?:,\d+)+",
    "dip,dipdir": NUMBER + "," + NUMBER,
    "<free text, one line>": r"[^\r\n]+",
}


def loaded(action: str = "run"):
    """The file as the shell loads it when *action* starts driven (job_runner.py)."""
    engine = load_manifest(ENGINE_DIR)
    act = engine.action(action)
    return load_prompts(engine.prompts_path(action), params=load_params(engine.params_path(action)),
                        inputs={slot.key: slot.multiple for slot in act.inputs})


def entry_of(spec, pid: str):
    return next(entry for entry in spec.entries if entry.id == pid)


def sample_texts(answer) -> dict:
    """A valid text for every field of a panel answer."""
    texts = {}
    for field in answer.fields:
        if field.type == "choice":
            texts[field.key] = field.choices[-1]
        elif field.type == "text":
            texts[field.key] = "the set is a sheeting joint"
        elif field.type == "int_list":
            texts[field.key] = "0,2"
        elif field.type == "int":
            texts[field.key] = str(max(int(field.min or 0), 3))
        else:
            low = float(field.min) if field.min is not None else 0.0
            texts[field.key] = str(low + 2.5)
    return texts


# --------------------------------------------------------------------------- #
# The file as the shell reads it
# --------------------------------------------------------------------------- #


def test_the_shell_loads_the_file_for_both_run_actions() -> None:
    """Item 1: the shell's own loader accepts prompts_run.json for run (params_run.json,
    input cloud) and redo_stage (params_redo.json, input previous_run)."""
    assert PROMPTS["schema"] == PROMPTS_SCHEMA_VERSION == generator.PROMPTS_SCHEMA
    for action in RUN_ACTIONS:
        spec = loaded(action)
        assert [entry.id for entry in spec.entries] == list(ENTRIES)
        assert (spec.settle_ms, spec.unknown_ms) == (800, 3000)     # the shell's defaults: no number typed
    assert len(ENTRIES) == 22


def test_engine_yaml_declares_the_prompts_the_generator_composed() -> None:
    """Item 6: 'prompts:' on both run actions, checked against form_table.json like the
    other blocks; the stereonets action asks nothing."""
    engine = load_manifest(ENGINE_DIR)
    block = TABLE["prompts"]
    assert block["file"] == generator.PROMPTS_FILE == "prompts_run.json"
    assert block["actions"] == list(RUN_ACTIONS)
    for action in RUN_ACTIONS:
        assert engine.action(action).interactive is True
        assert engine.action(action).prompts == block["file"]
    assert engine.action("stereonets").prompts is None
    assert engine.version == "1.10.0"


def test_the_classes_are_the_briefs() -> None:
    """Item 2: auto / check / decision, as the shell's modes."""
    assert set(PROMPT_MODES) == set(generator.PROMPT_CLASSES)
    assert tuple(pid for pid, entry in ENTRIES.items() if entry["mode"] == "auto") == AUTO
    assert tuple(pid for pid, entry in ENTRIES.items() if entry["mode"] == "check") == CHECK
    assert tuple(pid for pid, entry in ENTRIES.items() if entry["mode"] == "decision") == DECISION
    for pid in AUTO:
        assert ENTRIES[pid]["answer"] == "" and "answers" not in ENTRIES[pid]


def test_accept_input_proposals_answers_the_four_input_checks_only() -> None:
    """Item 2b: the run option is the auto_if of the 01 mapping, the 01 spacing and the two
    02 CRS questions only, and sends their proposal; never the local-frame menu, its angle,
    the out-of-band confirmation or the global face."""
    assert tuple(pid for pid, entry in ENTRIES.items() if "auto_if" in entry) == AUTO_IF
    for pid in AUTO_IF:
        proposal = next(answer for answer in ENTRIES[pid]["answers"] if answer.get("proposal"))
        assert ENTRIES[pid]["auto_if"] == {"param": OPTION, "answer": proposal["template"]}
    for action in RUN_ACTIONS:
        field = load_params(load_manifest(ENGINE_DIR).params_path(action)).field(OPTION)
        assert (field.type, field.default, field.label) == ("bool", False, "Accept input proposals")
        assert len(field.label) <= 28
    assert TABLE["prompts"]["options"] == [OPTION]
    assert OPTION not in TABLE["run_options"]          # a tick box of the plug: never passed to the engine


def test_free_text_is_off_exactly_where_a_bad_answer_crashes_or_stops() -> None:
    """Item 2: 'Other answer...' is removed where EI says a bad answer crashes (unguarded)
    or stops the run (single_shot)."""
    assert tuple(pid for pid, entry in ENTRIES.items() if entry.get("free_text") is False) == NO_FREE_TEXT
    spec = loaded()
    for pid in CHECK + DECISION:
        assert entry_of(spec, pid).panel.free_text is (pid not in NO_FREE_TEXT)


def test_every_button_its_template_and_whether_it_is_terminal() -> None:
    """Item 2: the labels, templates and terminal flags (not terminal: the engine always
    asks a known question the operator answers next)."""
    found = {(pid, answer["label"]): (answer["template"], answer["terminal"])
             for pid, entry in ENTRIES.items() for answer in entry.get("answers", [])}
    assert found == BUTTONS
    proposals = {pid: answer["label"] for pid, entry in ENTRIES.items()
                 for answer in entry.get("answers", []) if answer.get("proposal")}
    assert proposals == {"01.mapping_accept": "Accept the mapping", "01.mapping_index": "Keep",
                         "01.spacing": "Use the measured spacing", "02.crs_las_trust": "Yes",
                         "02.crs_magnitude_confirm": "Yes", "05.face_adopt": "Adopt the proposed face"}
    for pid in DECISION:
        assert ENTRIES[pid].get("layout", "decision") == "decision"


def test_the_review_and_its_evidence() -> None:
    """Items 2c, 3 and the V12 follow-up: every review answer is offered on every review line
    (the engine reads '<method> K' and accept in a Watson-only review too); only 'Exclude' of
    the set role is tied to its question line; a K-table row fills method and K of 'Adopt a
    method's fit at K'; the review, the confirmation and the two role questions run the
    evidence command."""
    review = ENTRIES["03.joint_set_review"]
    tied = [(pid, answer["label"], answer["enabled_when"]) for pid, entry in ENTRIES.items()
            for answer in entry.get("answers", []) if "enabled_when" in answer]
    assert tied == [("05.candidate_role", "Exclude", "x = exclude")]
    assert review["row_fill"] == [{"file": "k_table.csv", "answer": "Adopt a method's fit at K",
                                   "map": {"method": "method", "K": "K"}}]
    command = TABLE["prompts"]["evidence"]["command"]
    assert command == "{python} adapter.py evidence --prompt {prompt_id} --params {params_file} --out {evidence_dir}"
    with_evidence = tuple(pid for pid, entry in ENTRIES.items() if "evidence_command" in entry)
    assert with_evidence == DECISION
    assert all(ENTRIES[pid]["evidence_command"] == command for pid in DECISION)
    method = next(answer for answer in review["answers"] if answer["label"] == "Adopt a method's fit at K")
    assert method["fields"][0]["choices"] == TABLE["prompts"]["evidence"]["methods"]
    assert TABLE["prompts"]["evidence"]["k_table_columns"] == list(adapter.K_TABLE_ROW)


def test_no_text_calls_an_adopted_model_resolved_by_the_algorithm_or_anything_safe() -> None:
    """Item 2: the wording rule on every title, help, label and header."""
    texts = []
    for entry in ENTRIES.values():
        texts += [entry["title"], entry["help"], entry.get("header", "")]
        for answer in entry.get("answers", []):
            texts.append(answer["label"])
            texts += [field["label"] for field in answer.get("fields", [])]
    texts += [tab["label"] for point in TABLE["prompts"]["evidence"]["points"].values() for tab in point["tabs"]]
    texts += [note["text"] for point in TABLE["prompts"]["evidence"]["points"].values() for note in point["notes"]]
    for text in texts:
        assert "resolved by the algorithm" not in text.lower(), text
        assert "safe" not in re.findall(r"[a-z0-9]+", text.lower()), text


#: real question lines (the engine's format strings, values as the stages print them) -> the header
HEADER_LINES = {
    "01.mapping_index": [
        ("  index for X (enter=keep 0, '-'=none): ", "Column for X (Keep = 0)"),
        ("  index for Intensity (AMBIGUOUS: 3, 4) (enter=keep None, '-'=none): ",
         "Column for Intensity (AMBIGUOUS: 3, 4) (Keep = None)"),
        ("  index for NumberOfReturns (enter=keep None, '-'=none): ", "Column for NumberOfReturns (Keep = None)"),
    ],
    "01.spacing": [
        ("Use s = 0.0213 m for all spacing-relative parameters? [enter = yes / type value in metres]: ",
         "Measured median spacing: 0.0213 m"),
    ],
    "05.face_adopt": [
        ("  Adopt [1] 27.9/131.3? [enter = yes | 2 = PCA | 3 = axial | f = flip 180 deg | 'dip,dipdir' = manual]: ",
         "Proposed face: dip 27.9 / dip direction 131.3"),
        ("  Adopt [1] 95.3/0.0? [enter = yes | 2 = PCA | 3 = axial | f = flip 180 deg | 'dip,dipdir' = manual]: ",
         "Proposed face: dip 95.3 / dip direction 0.0"),
        ("  Adopt [1] nan/nan? [enter = yes | 2 = PCA | 3 = axial | f = flip 180 deg | 'dip,dipdir' = manual]: ",
         "Proposed face: dip nan / dip direction nan"),
    ],
    "05.candidate_role": [
        ("     Face-parallel candidate set 2 (30.7/300.3, 58.3 deg from the face): role? [j = joint family / "
         "f = face surface / u = leave unresolved, Enter = u / x = exclude]: ",
         "Set 2: dip 30.7 / dip direction 300.3, 58.3 deg from the face"),
        ("     Face-parallel candidate set 12 (89.0/5.5, 0.4 deg from the face): role? [j = joint family / "
         "f = face surface / u = leave unresolved, Enter = u]: ",
         "Set 12: dip 89.0 / dip direction 5.5, 0.4 deg from the face"),
    ],
    "05.role_justification": [
        ("     Justification for set 2 as a joint family (one line; Enter = none): ", "Set 2 as a joint family"),
        ("     Justification for set 0 as a face surface (one line; Enter = none): ", "Set 0 as a face surface"),
    ],
}


def test_the_headers_on_real_question_lines() -> None:
    """The headers the panel shows, from question lines as the stages print them (an
    unmapped role shows None, a directed dip may pass 90 or be nan, both role kinds)."""
    spec = loaded()
    assert {pid for pid, entry in ENTRIES.items() if "header" in entry} == set(HEADER_LINES)
    for pid, cases in HEADER_LINES.items():
        entry = entry_of(spec, pid)
        for line, header in cases:
            assert entry.anchor in line
            assert spec.match(line) is entry
            assert entry.panel.header_text(line) == header, line


def test_the_role_question_offers_exclude_only_when_the_line_does() -> None:
    entry = entry_of(loaded(), "05.candidate_role")
    with_x, without_x = (line for line, _header in HEADER_LINES["05.candidate_role"])
    assert [answer.label for answer in entry.panel.offered(with_x)][-1] == "Exclude"
    assert "Exclude" not in [answer.label for answer in entry.panel.offered(without_x)]


# --------------------------------------------------------------------------- #
# Against the engine interface (sibling)
# --------------------------------------------------------------------------- #


def ei_prompts() -> dict:
    return {prompt["id"]: prompt for prompt in interface()["prompts"]}


@sibling
def test_every_ei_prompt_has_one_entry_and_every_anchor_is_eis() -> None:
    """Item 1: every EI prompt id is covered (the two 06 radius prompts by one entry);
    ids and anchors are EI's, in EI order."""
    prompts = ei_prompts()
    covered = list(ENTRIES) + ["06.legacy_point_radius"]
    assert sorted(covered) == sorted(prompts) and len(prompts) == 23
    assert [pid for pid in prompts if pid in ENTRIES] == list(ENTRIES)
    for pid, entry in ENTRIES.items():
        assert entry["anchor"] == prompts[pid]["anchor"]
    assert prompts["06.legacy_point_radius"]["anchor"] == ENTRIES["06.point_radius"]["anchor"]
    assert prompts["06.legacy_point_radius"]["template"] == prompts["06.point_radius"]["template"]


@sibling
def test_free_text_follows_eis_bad_answers() -> None:
    prompts = ei_prompts()
    for pid, entry in ENTRIES.items():
        if entry["mode"] == "auto":
            continue
        crashes = prompts[pid]["bad_answers"] in ("unguarded", "single_shot")
        assert (entry.get("free_text") is False) is crashes, pid


@sibling
def test_enter_is_the_forms_answer_for_every_auto_question_under_every_preset() -> None:
    """Item 2a, from EI (enter, pre_answer_keys, suppress): under each preset a question an
    auto entry answers is either suppressed by a value the adapter writes or answered by
    Enter on a pre-answer key the adapter writes; Enter is never unusable."""
    prompts = ei_prompts()
    builder = generator.build(*generator.read_inputs())
    asked = [pid for pid in prompts if pid in AUTO or pid == "06.legacy_point_radius"]
    assert sorted(builder.auto_facts) == sorted(asked)
    for pid in asked:
        enter = prompts[pid]["enter"]
        assert not enter.startswith(("unusable", "unguarded", "stops", "not confirmed")), pid
        for preset, fact in builder.auto_facts[pid].items():
            assert fact.startswith(("not asked", "Enter (")), (pid, preset, fact)
    for pid, key in (("03.normals_source", "facets.use_input_normals"), ("03.flip_normals", "facets.flip_normals")):
        assert "when the config file gives {0}".format(key) in prompts[pid]["enter"]
        section, _dot, name = key.partition(".")
        for preset, config in builder.preset_configs.items():
            assert name in config[section], (pid, preset)
    # the brief's list: Enter on 04's legacy radius stops the run - a check entry, never auto
    assert prompts["04.legacy_normal_radius"]["enter"].startswith("stops")


@sibling
def test_every_template_sends_an_ei_answer_and_every_ei_answer_is_offered() -> None:
    """Item 7: each button, its fields filled with valid values, sends text one of the EI
    answers it is linked to stands for; every EI answer is a button's or left to
    'Other answer...' (named in LEFT)."""
    prompts = ei_prompts()
    spec = loaded()
    for pid in CHECK + DECISION:
        raw = OVERLAY["prompts"]["entries"][pid]
        ei_answers = [answer["answer"] for answer in prompts[pid]["answers"]]
        linked = []
        for given, answer in zip(raw["answers"], entry_of(spec, pid).panel.answers):
            links = given["ei"] if isinstance(given["ei"], list) else [given["ei"]]
            texts = sample_texts(answer)
            _values, problems = answer.values(texts)
            assert not problems, (pid, answer.label, problems)
            sent = answer.render(texts)
            assert any(re.fullmatch(EI_ANSWER_TEXT[link], sent) for link in links), (pid, answer.label, sent)
            for link in links:
                assert link in ei_answers or (link == "" and not prompts[pid]["enter"].startswith("unusable"))
            linked += links
        assert sorted(raw.get("left", {})) == sorted(LEFT.get(pid, [])), pid
        assert sorted(text for text in ei_answers if text not in linked) == sorted(LEFT.get(pid, [])), pid


@sibling
def test_the_watson_only_line_offers_every_review_answer() -> None:
    """V12 follow-up: a Watson-only review line does not show '<method> K' and 'accept', but
    EI says the engine reads them there too (pipeline s2_facets.py: '<method> K' and accept
    are parsed whenever the run is multi_start), so the panel offers them on both lines."""
    prompt = ei_prompts()["03.joint_set_review"]
    expansion = re.search(r"\{method_commands\} is '(.+?)' in multi_start", prompt["condition"]).group(1)
    short = prompt["template"].replace("{method_commands}", "")
    full = prompt["template"].replace("{method_commands}", expansion)
    entry = entry_of(loaded(), "03.joint_set_review")
    assert entry.anchor in short and entry.anchor in full
    offered_short = [answer.label for answer in entry.panel.offered(short)]
    offered_full = [answer.label for answer in entry.panel.offered(full)]
    assert offered_full == offered_short == [answer.label for answer in entry.panel.answers]
    assert "<method> K = adopt" not in short and "accept = adopt" not in short
    assert "also parsed in the watson-only form" in " ".join(
        answer["effect"] for answer in prompt["answers"] if answer["answer"] in ("<method> K", "accept"))
    assert entry.panel.free_text is True


@sibling
def test_enabled_when_and_header_regex_are_eis_question_lines() -> None:
    prompts = ei_prompts()
    for pid, entry in ENTRIES.items():
        for answer in entry.get("answers", []):
            if "enabled_when" in answer:
                text = answer["enabled_when"]
                assert text in prompts[pid]["template"] or text in prompts[pid]["condition"], (pid, text)
        if "header_regex" in entry:
            line = generator.Builder._sample_line(prompts[pid]["template"])
            assert re.search(entry["header_regex"], line), (pid, line)


@sibling
def test_the_evidence_plan_names_eis_evidence_files_only() -> None:
    """Item 3: every tab file of the plan is an evidence_before path of its EI decision
    point, the tabs in the brief's order."""
    points = {point["id"]: point for point in interface()["decision_points"]}
    plan = TABLE["prompts"]["evidence"]
    assert plan["prompts"] == {"03.joint_set_review": "joint_set_review",
                               "03.adoption_confirmation": "joint_set_review",
                               "05.candidate_role": "role_question", "05.role_justification": "role_question"}
    for name, point in plan["points"].items():
        paths = [item["path"] for item in points[name]["evidence_before"]]
        assert point["stage"] == points[name]["stage"]
        for tab in point["tabs"]:
            files = tab.get("files") or [tab["k_table"][key] for key in ("per_k", "criteria", "selected")]
            assert all(path in paths for path in files), (name, tab)
    assert [tab["label"] for tab in plan["points"]["joint_set_review"]["tabs"]] == \
        ["Edge-free", "{method}", "K table", "Comparison"]
    assert [tab["label"] for tab in plan["points"]["role_question"]["tabs"]] == \
        ["Joint sets", "Stereonet ({method})", "Edge-free"]


# --------------------------------------------------------------------------- #
# The generator's refusals (sibling)
# --------------------------------------------------------------------------- #


_READ: list = []


class Doctor:
    """Deep copies of the generator's inputs, to doctor and build."""

    def __init__(self) -> None:
        if not _READ:
            _READ.append(generator.read_inputs())
        self.interface, self.overlay, self.configs = copy.deepcopy(_READ[0])
        self.entries = self.overlay["prompts"]["entries"]

    def prompt(self, pid: str) -> dict:
        return next(prompt for prompt in self.interface["prompts"] if prompt["id"] == pid)

    def refused(self, *fragments: str) -> str:
        with pytest.raises(generator.GeneratorError) as caught:
            generator.build(self.interface, self.overlay, self.configs, adapter)
        message = str(caught.value)
        for fragment in fragments:
            assert fragment in message, message
        return message


def _answer(doctor: Doctor, pid: str, label: str) -> dict:
    return next(answer for answer in doctor.entries[pid]["answers"] if answer["label"] == label)


DOCTORS = {
    "an auto entry whose Enter is unusable":
        (lambda d: d.entries.__setitem__("02.crs_las_trust", {"class": "auto", "title": "t", "help": "h"}),
         ["an auto entry is answered with Enter"]),
    "auto_if on a decision":
        (lambda d: d.entries["03.adoption_confirmation"].__setitem__("auto_if", OPTION),
         ["only a check entry with a proposal"]),
    "auto_if on a check without a proposal (the local-frame menu)":
        (lambda d: d.entries["02.local_frame_choice"].__setitem__("auto_if", OPTION),
         ["only a check entry with a proposal"]),
    "an EI answer sent twice":
        (lambda d: d.entries["01.mapping_accept"].__setitem__("left", {"q": "twice"}), ["already sent by 'Quit'"]),
    "an EI answer no button sends":
        (lambda d: d.entries["01.mapping_accept"]["answers"].pop(), ["sent by no button and not in 'left'"]),
    "an answer EI does not have":
        (lambda d: _answer(d, "01.mapping_accept", "Quit").__setitem__("ei", "quit"),
         ["is not an answer of 01.mapping_accept"]),
    "enabled_when that is not EI's text":
        (lambda d: _answer(d, "03.joint_set_review", "Undo").__setitem__("enabled_when", "u = undo it"),
         ["is not text of 03.joint_set_review's question line"]),
    "a header_regex that does not match EI's line":
        (lambda d: d.entries["01.spacing"].__setitem__("header_regex", r"Use (?P<s>\d+) m"), ["does not match"]),
    "an evidence file EI does not list":
        (lambda d: d.overlay["prompts"]["evidence"]["points"]["joint_set_review"]["tabs"][0]["files"].__setitem__(
            0, "03_facets/joint_sets/edge_free/stereonet_other.png"), ["is not in the decision point's evidence_before"]),
    "an entry for an id EI does not have":
        (lambda d: d.entries.__setitem__("09.no_such_prompt", {"class": "auto", "title": "t", "help": "h"}),
         ["is not a prompt of the engine interface"]),
    "an EI prompt without an entry":
        (lambda d: d.entries.pop("05.friction"), ["05.friction have no entry"]),
    "free_text typed":
        (lambda d: d.entries["05.face_adopt"].__setitem__("free_text", False), ["unknown attribute(s) ['free_text']"]),
    "a label over 28 characters":
        (lambda d: _answer(d, "01.mapping_accept", "Quit").__setitem__("label", "Quit the run and keep nothing at all"),
         ["the limit is 28"]),
    "an answer left to a missing 'Other answer...' line":
        (lambda d: (d.entries["05.face_adopt"]["answers"].pop(),
                    d.entries["05.face_adopt"].__setitem__("left", {"dip,dipdir": "typed"})),
         ["has no 'Other answer...' line"]),
    "a pattern answer without a template":
        (lambda d: [_answer(d, "05.face_adopt", "Set by hand").pop(key) for key in ("template", "fields")],
         ["is a pattern - give a template with fields"]),
    "a template of another shape":
        (lambda d: _answer(d, "03.joint_set_review", "Refit with N sets").__setitem__("template", "r {N}"),
         ["does not have the shape of the engine interface answer 'k N'"]),
    "a plug tick box no output and no question names":
        (lambda d: [entry.pop("auto_if", None) for entry in d.entries.values()],
         ["accept_input_proposals", "named by no output's only_when and by no prompts entry's auto_if"]),
    "an unknown choices_from path":
        (lambda d: _answer(d, "03.joint_set_review", "Adopt a method's fit at K")["fields"][0].__setitem__(
            "choices_from", "facets.no_such_key"), ["which the engine interface does not know"]),
    "a K table column EI does not list":
        (lambda d: d.overlay["prompts"]["evidence"]["points"]["joint_set_review"]["tabs"][2]["k_table"][
            "per_k_columns"].__setitem__("stable", "verdict"), ["'verdict' is not a column of"]),
    "row_fill into a field the answer lacks":
        (lambda d: d.entries["03.joint_set_review"]["row_fill"]["map"].__setitem__("K", "N"), ["row_fill"]),
    # the engine interface doctored
    "an auto question whose Enter needs a key no preset writes":
        (lambda d: d.prompt("03.flip_normals").__setitem__(
            "enter", "n when the config file gives edges.legacy_normal_radius_m; otherwise unusable"),
         ["does not write it"]),
    "an 'also' prompt with another template":
        (lambda d: d.prompt("06.legacy_point_radius").__setitem__("template", "  Radius (m)? "),
         ["does not share the anchor, the template and the answers"]),
    "the adopted method's record no longer recorded":
        (lambda d: next(point for point in d.interface["decision_points"] if point["id"] == "joint_set_review")
         .__setitem__("recorded", ["manifest.json decisions: joint_sets_final"]), ["does not record"]),
    "an evidence point EI does not have":
        (lambda d: d.entries["05.candidate_role"].__setitem__("evidence", "no_such_point"),
         ["is not a decision point of the engine interface"]),
}


@sibling
@pytest.mark.parametrize("name", list(DOCTORS))
def test_the_generator_refuses(name: str) -> None:
    doctor = Doctor()
    change, fragments = DOCTORS[name]
    change(doctor)
    doctor.refused(*fragments)


@sibling
def test_the_report_lists_the_23_questions_and_the_auto_facts(tmp_path: Path) -> None:
    builder = generator.build(*generator.read_inputs())
    text = builder.report_text()
    assert "| EI prompt | class | answers offered | auto_if | free_text |" in text
    rows = [line for line in text.splitlines() if re.match(r"\| \d\d\.", line)]
    assert len(rows) == 23
    assert "| 06.legacy_point_radius (entry 06.point_radius) | auto |" in text
    assert "## Auto questions: why Enter is the form's answer, per preset" in text


# --------------------------------------------------------------------------- #
# The evidence command on fake run folders (no sibling)
# --------------------------------------------------------------------------- #

PER_K_COLUMNS = ["K", "fitted", "score", "valid", "component_counts", "restart_verdict", "stop_reason", "starts_used",
                 "n_in_best_basin", "n_basins", "n_competing", "unseen_basin_mass", "objective"]
GMM_EXTRA = ["log_likelihood", "n_params", "bic_n_eff", "icl", "weighted_entropy", "n_non_converged", "selected"]
CRITERIA_COLUMNS = ["criterion", "K", "value", "suggested_K", "suggestion_rule", "eligible", "rule_statistic",
                    "n_facets_evaluated", "replicates_ok", "note"]
#: per method: (per K: valid, restart verdict), the criteria's suggested K, the selected K
FAKE = {
    "watson": ({1: ("True", "stable"), 2: ("True", "stable"), 3: ("True", "unstable"), 4: ("True", "stable"),
                5: ("False", "")}, {"silhouette_axial": 4, "elbow_kneedle": 4, "calinski_harabasz_axial": 3}, 4),
    "spherical_kmeans": ({1: ("True", "stable"), 2: ("True", "stable"), 3: ("True", "stable"), 4: ("True", "stable"),
                          5: ("True", "stable")}, {"silhouette_axial": 4, "elbow_kneedle": None,
                                                    "calinski_harabasz_axial": 4}, None),
    "gmm": ({1: ("True", "stable"), 2: ("True", "unstable"), 3: ("True", "stable"), 4: ("True", "stable"),
             5: ("False", "")}, {"silhouette_axial": 4, "elbow_kneedle": 3, "calinski_harabasz_axial": 4}, 3),
}


def _write_csv(path: Path, columns, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\r\n")     # the engine writes in text mode on Windows
        writer.writerow(columns)
        writer.writerows(rows)


def fake_03(native: Path, methods=("watson",), *, clean=False, done=None) -> Path:
    """A native run folder holding what stage 03 leaves on disk while it waits at the
    review (EI evidence_before): one folder per method, comparison.csv with two or more
    methods, the edge-free folder under fit_on clean; *done* (an adoption record) adds
    joint_sets.csv and _DONE.json as after a save."""
    native.mkdir(parents=True, exist_ok=True)
    (native / "manifest.json").write_text("{}", encoding="utf-8")
    sets = native / "03_facets" / "joint_sets"
    for method in methods:
        verdicts, suggested, selected = FAKE[method]
        folder = sets / method
        columns = PER_K_COLUMNS + (GMM_EXTRA if method == "gmm" else [])
        rows = []
        for k, (valid, verdict) in verdicts.items():
            row = [str(k), valid, "12.5", valid, "3;2", verdict, "converged", "8", "6", "1", "0", "0.0", "1.0"]
            if method == "gmm":
                row += ["-10.0", "9", "30.0", "40.0", "0.2", "0", "True" if k == selected else "False"]
            rows.append(row)
        _write_csv(folder / "per_k.csv", columns, rows)
        criteria = []
        for name, k_suggested in suggested.items():
            for k in verdicts:
                criteria.append([name, str(k), "0.5", "" if k_suggested is None else str(k_suggested), "max", "1",
                                 "", "30", "True", ""])
        _write_csv(folder / "criteria.csv", CRITERIA_COLUMNS, criteria)
        (folder / "criteria_plot_data.json").write_text(json.dumps({"method": method, "selected_K": selected}),
                                                        encoding="utf-8")
        for name in ("criteria_{0}.png".format(method), "stereonet_{0}.png".format(method), "manifest.json",
                     "centres.csv", "assignments.csv"):
            (folder / name).write_bytes(b"x")
    if len(methods) > 1:
        _write_csv(sets / "comparison.csv", ["method_a", "method_b", "K"], [["watson", "gmm", "4"]])
    if clean:
        free = sets / "edge_free"
        free.mkdir(parents=True, exist_ok=True)
        (free / "stereonet_comparison.png").write_bytes(b"x")
        (free / "manifest.json").write_text(json.dumps({
            "fit_on": "clean", "counts": {"populations": {"CLEAN": 100, "EDGE": 20}},
            "facets": {"n_in_fit": 30, "n_left_out": 2}}), encoding="utf-8")
    if done is not None:
        (native / "03_facets" / "joint_sets.csv").write_text("set_id,dip_deg\n0,75.0\n", encoding="utf-8")
        (native / "03_facets" / "_DONE.json").write_text(
            json.dumps({"stage": "03_facets", "stats": {"joint_sets": done}}), encoding="utf-8")
    return native


def evidence(job: Path, prompt: str) -> "tuple[int, Path]":
    """Run the evidence command as the shell renders and runs it: {evidence_dir} =
    <run_dir>/_evidence/<prompt id>, made beforehand (core/evidence.py)."""
    engine = load_manifest(ENGINE_DIR)
    out = job / "_evidence" / prompt
    out.mkdir(parents=True, exist_ok=True)
    (job / "params.json").write_text("{}", encoding="utf-8")
    argv = render_prompt_command(engine, engine.action("run"), ENTRIES[prompt]["evidence_command"], python="python",
                                 run_dir=job, params_file=job / "params.json", inputs={"cloud": job / "c.txt"},
                                 prompt_id=prompt, evidence_dir=out)
    assert argv[1:3] == ["adapter.py", "evidence"]
    return adapter.main(argv[2:]), out


def answer_of(out: Path):
    return parse_evidence(out / "evidence.json")


def tab_files(answer) -> dict:
    return {tab.label: [Path(path) for path in tab.files] for tab in answer.tabs}


def test_one_method_with_fit_on_all(tmp_path: Path) -> None:
    job = tmp_path / "job"
    native = fake_03(job / "2026-11-26_10-00-00_audited")
    code, out = evidence(job, "03.joint_set_review")
    assert code == 0
    answer = answer_of(out)
    files = tab_files(answer)
    assert list(files) == ["watson", "K table"]                  # no Edge-free (fit_on all), no Comparison
    sets = native / "03_facets" / "joint_sets" / "watson"
    assert files["watson"] == [sets / "criteria_watson.png", sets / "stereonet_watson.png"]   # side by side
    assert files["K table"] == [out / "k_table.csv"]
    assert all(path.is_file() for paths in files.values() for path in paths)
    assert answer.notes == ()
    assert sorted(path.name for path in job.iterdir()) == ["2026-11-26_10-00-00_audited", "_evidence", "params.json"]


def test_three_methods_with_fit_on_clean(tmp_path: Path) -> None:
    job = tmp_path / "job"
    native = fake_03(job / "2026-11-26_10-00-00_working_set", ("gmm", "watson", "spherical_kmeans"), clean=True)
    code, out = evidence(job, "03.joint_set_review")
    assert code == 0
    answer = answer_of(out)
    files = tab_files(answer)
    assert list(files) == ["Edge-free", "watson", "spherical_kmeans", "gmm", "K table", "Comparison"]
    sets = native / "03_facets" / "joint_sets"
    assert files["Edge-free"] == [sets / "edge_free" / "stereonet_comparison.png"]
    assert files["Comparison"] == [sets / "comparison.csv"]
    assert answer.notes == ("Edge-free fit: CLEAN 100 / EDGE 20 points; 30 facets in the fit, 2 left out.",)
    # the confirmation shows the same evidence
    code, again = evidence(job, "03.adoption_confirmation")
    assert code == 0 and list(tab_files(answer_of(again))) == list(files)


def test_the_k_table_copies_its_sources(tmp_path: Path) -> None:
    """Item 3 (GA1 5.2): one row per per_k.csv row of each method, values copied; suggested
    by = the criteria whose suggested_K is that K; selected from criteria_plot_data.json
    (the gmm row marked True is per_k.csv's selected row; spherical K-means records none)."""
    job = tmp_path / "job"
    native = fake_03(job / "2026-11-26_10-00-00_working_set", ("watson", "spherical_kmeans", "gmm"), clean=True)
    code, out = evidence(job, "03.joint_set_review")
    assert code == 0
    with open(out / "k_table.csv", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert list(rows[0]) == list(adapter.K_TABLE_ROW) == ["method", "K", "valid", "stable", "suggested by", "selected"]
    expected = []
    for method in ("watson", "spherical_kmeans", "gmm"):
        folder = native / "03_facets" / "joint_sets" / method
        with open(folder / "per_k.csv", encoding="utf-8", newline="") as handle:
            per_k = list(csv.DictReader(handle))
        with open(folder / "criteria.csv", encoding="utf-8", newline="") as handle:
            criteria = list(csv.DictReader(handle))
        selected = json.loads((folder / "criteria_plot_data.json").read_text(encoding="utf-8"))["selected_K"]
        for row in per_k:
            names = []
            for item in criteria:
                if item["suggested_K"] == row["K"] and item["criterion"] not in names:
                    names.append(item["criterion"])
            mark = "" if selected is None else str(str(selected) == row["K"])
            if method == "gmm":
                assert (mark == "True") == (row["selected"] == "True")
            expected.append({"method": method, "K": row["K"], "valid": row["valid"], "stable": row["restart_verdict"],
                             "suggested by": ", ".join(names), "selected": mark})
    assert rows == expected
    assert [row["selected"] for row in rows if row["method"] == "spherical_kmeans"] == [""] * 5
    assert [row["K"] for row in rows if row["selected"] == "True"] == ["4", "3"]       # watson 4, gmm 3
    assert {row["suggested by"] for row in rows if row["method"] == "watson" and row["K"] == "4"} == \
        {"silhouette_axial, elbow_kneedle"}
    # a row can fill the review's 'Adopt a method's fit at K': its method a choice, its K whole-number text
    choices = TABLE["prompts"]["evidence"]["methods"]
    assert all(row["method"] in choices and re.fullmatch(r"\d+", row["K"]) for row in rows)


def test_a_redo_of_stage_03_shows_the_review_of_this_run_not_the_card(tmp_path: Path) -> None:
    """While 03 waits in a run that redoes it, resolved_run.json may already name the
    earlier run's 03 ('resolved_at_refresh'): the asking stage's files are this run's."""
    old = fake_03(tmp_path / "old" / "2026-11-20_10-00-00_audited", ("watson", "gmm"), done={"adoption": "automatic"})
    job = tmp_path / "job"
    native = fake_03(job / "2026-11-26_10-00-00_audited", ("watson",))
    (native / "resolved_run.json").write_text(json.dumps({"stages": {"03_facets": {
        "source_run": str(old), "resolution": "resolved_at_refresh"}}}), encoding="utf-8")
    code, out = evidence(job, "03.joint_set_review")
    assert code == 0
    files = tab_files(answer_of(out))
    assert list(files) == ["watson", "K table"]
    assert files["watson"][0].parents[3] == native


def test_the_role_question_of_a_continued_run_reads_stage_03_through_the_run_card(tmp_path: Path) -> None:
    """Item 3: the adopted joint sets, the stereonet of the adopted method and the edge-free
    comparison; stage 03 reused from the earlier run is found through the run card."""
    adoption = {"adoption": "operator_adopted", "adoption_details": {"method": "gmm", "K": 4}}
    old = fake_03(tmp_path / "old" / "2026-11-20_10-00-00_working_set", ("watson", "gmm"), clean=True, done=adoption)
    job = tmp_path / "job"
    native = job / "2026-11-26_10-00-00_working_set"
    native.mkdir(parents=True)
    (native / "manifest.json").write_text(json.dumps({"resume_from": str(old)}), encoding="utf-8")
    (native / "resolved_run.json").write_text(json.dumps({"stages": {"03_facets": {
        "source_run": str(old), "resolution": "consumed"}}}), encoding="utf-8")
    for prompt in ("05.candidate_role", "05.role_justification"):
        code, out = evidence(job, prompt)
        assert code == 0
        answer = answer_of(out)
        files = tab_files(answer)
        facets = old / "03_facets"
        assert files == {"Joint sets": [facets / "joint_sets.csv"],
                         "Stereonet (gmm)": [facets / "joint_sets" / "gmm" / "stereonet_gmm.png"],
                         "Edge-free": [facets / "joint_sets" / "edge_free" / "stereonet_comparison.png"]}
        assert answer.notes == ("Stage 03 adoption: operator_adopted (method gmm, K = 4).",
                                "03_facets is reused from the earlier run {0}".format(old))


def test_the_role_question_without_an_adopted_method(tmp_path: Path) -> None:
    """The K1 path (or no valid model): adoption none, no method folder - the joint sets and
    the edge-free comparison are still shown, with a note instead of the stereonet."""
    job = tmp_path / "job"
    native = fake_03(job / "2026-11-26_10-00-00_audited", (), clean=True,
                     done={"adoption": "none", "adoption_details": None})
    code, out = evidence(job, "05.candidate_role")
    assert code == 0
    answer = answer_of(out)
    assert list(tab_files(answer)) == ["Joint sets", "Edge-free"]
    assert answer.notes == ("03_facets/_DONE.json names no adopted method: no method stereonet",
                            "Stage 03 adoption: none (method none, K = none).")
    assert native.is_dir()


def test_a_legacy_single_start_review_has_no_search_to_show(tmp_path: Path) -> None:
    job = tmp_path / "job"
    native = job / "2026-11-26_10-00-00_legacy_aug2026"
    (native / "03_facets").mkdir(parents=True)
    (native / "manifest.json").write_text("{}", encoding="utf-8")
    code, out = evidence(job, "03.joint_set_review")
    assert code == 0
    answer = answer_of(out)
    assert answer.tabs == () and answer.notes == ()
    assert not (out / "k_table.csv").exists()


def test_a_wrong_folder_or_question_fails_into_the_evidence_folder_only(tmp_path: Path) -> None:
    job = tmp_path / "job"
    fake_03(job / "2026-11-26_10-00-00_audited")
    (job / "params.json").write_text("{}", encoding="utf-8")
    elsewhere = tmp_path / "somewhere"
    elsewhere.mkdir()
    code = adapter.main(["evidence", "--prompt", "03.joint_set_review", "--params", str(job / "params.json"),
                         "--out", str(elsewhere)])
    assert code == 1
    assert "must be the shell's evidence folder" in (elsewhere / "adapter_error.txt").read_text(encoding="utf-8")
    out = job / "_evidence" / "05.friction"
    out.mkdir(parents=True)
    code = adapter.main(["evidence", "--prompt", "05.friction", "--params", str(job / "params.json"), "--out", str(out)])
    assert code == 1
    assert "no question with evidence" in (out / "adapter_error.txt").read_text(encoding="utf-8")
    assert not (job / "adapter_error.txt").exists() and not (job / "outputs.json").exists()
    with pytest.raises(SystemExit):
        adapter.main(["evidence", "--params", str(job / "params.json"), "--out", str(out)])


def test_an_engine_folder_not_there_yet(tmp_path: Path) -> None:
    job = tmp_path / "job"
    job.mkdir()
    code, out = evidence(job, "03.joint_set_review")
    assert code == 1
    assert "has no run folder" in (out / "adapter_error.txt").read_text(encoding="utf-8")


# --------------------------------------------------------------------------- #
# 'Same as the continued run' and the run option
# --------------------------------------------------------------------------- #


def test_a_continued_run_takes_accept_input_proposals_from_its_own_form() -> None:
    """D8: a run option, not a setting - taken from this form, so a record made before V12
    (without it) stays usable."""
    assert OPTION in adapter.this_form_fields()
    params = preset_params("audited", action="redo_stage")
    assert params[OPTION] is False
