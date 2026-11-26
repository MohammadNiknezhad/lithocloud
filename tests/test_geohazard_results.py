"""Session V6 (2026-11-24): the geohazard plug switches on the shell's progress
bar (A8), result names, captions, Key results and optional outputs (A9) and
the required reference (A13).

* engine.yaml (hand-written) declares exactly what the generator composes into
  form_table.json from the overlay and EI: every output's key, type, label,
  caption, first and optional, and the progress blocks - THIS file checks it;
* every output has a label; the Key results are the brief's list, in its order;
* each caption holds exactly its rules, by rule id (W1-W8 word for word), and
  the plug's own sentences; no plug text uses a forbidden phrase;
* 'optional': the derived list, the shell's own registration on fabricated run
  folders (a run to 04_edges, a six-stage run, a continued run: no warning; a
  missing mandatory output: a warning), and real runs;
* the progress block against EI, the shell's validator and the shell's reader;
* the reference field's required mark through the shell's params validator,
  and its note against the adapter's reference rule, clause by clause;
* real runs (the pipeline beside this repo): the wall75 fixture, the
  Working-set preset, unattended, adopt selected_valid, through the shell's
  own job runner - to 04_edges and to 06_hazard.
"""

from __future__ import annotations

import dataclasses
import itertools
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

from lithocloud.core import (
    PROGRESS_SLOTS,
    REQUIRABLE_TYPES,
    ProgressReader,
    ProgressSpec,
    group_by_run,
    load_manifest,
    load_params,
    scan_project,
)
from lithocloud.core.manifest import MAX_OUTPUT_LABEL

from geohazard_support import *  # noqa: F401,F403  (the shared names; see its __all__)
from geohazard_support import adapter, generator

OVERLAY = json.loads((ENGINE_DIR / "form_overlay.json").read_text(encoding="utf-8"))
TABLE = json.loads((ENGINE_DIR / "form_table.json").read_text(encoding="utf-8"))
STAGES = adapter.STAGES

#: spec 1.11 / session V6 item 2d - the fixed wording, word for word (method decisions)
WORDING = {
    "W1": "convex edges = blocks in place: forward-hazard reading",
    "W2": "concave edges = blocks gone: back-analysis reading",
    "W3": "uncertain / no-class edges are reported separately, in neither reading",
    "W4": "probability of kinematic instability (orientation only) — never \"probability of failure\"",
    "W5": "kinematic susceptibility, not stability",
    "W6": "layers are read side by side; there is no combined hazard index",
    "W7": "undefined = not tested, never safe; the undefined counts stand beside every feasible count",
    "W8": "overhang_as_vertical = a face leaning out by up to the tolerance, tested as a vertical face: planar "
          "sliding as on the true face (while the planar window is below 90 degrees), wedge and flexural "
          "toppling a lower bound — cases can be missed, none is added; direct toppling unchanged; free fall "
          "and forward rotation not assessed; read it with the measured face dip",
}
W8_WHEN = "When the overhang tolerance is above 0: "
#: session V6 item 2d - which rule goes on which output (the brief's table)
RULES = {
    "kinematic_tables": ("W1", "W2", "W3", "W5", "W7", "W8"),
    "stereonet_figures": ("W1", "W2", "W3", "W5"),
    "set_probability": ("W4", "W5", "W7", "W8"),
    "direct_toppling": ("W1", "W2", "W3", "W5", "W7", "W8"),
    "edge_clouds": ("W1", "W2", "W3", "W5"),
    "hazard_maps": ("W6", "W7"),
    "hazard_tables": ("W6", "W7"),
    "kinematics": ("W5",),                      # session V9 item 5a: 'every kinematic result' (Kinematic records)
}
#: ... and the plug's own sentences: the joint-set results, the edge-free results,
#: Export for Dips, config used (GA1 Table 2a)
OWN = {
    "joint_set_figures": "joint_set_model", "joint_set_search": "joint_set_model", "joint_sets": "joint_set_model",
    "joint_set_edge_free": "populations", "edge_free_stereonets": "populations",
    "dips_export": "dips_files", "config_used": "not_reusable",
}
#: the measured face dip columns W8 names per result (GA2 N4): (output, file, columns, in the file?)
W8_COLUMNS = (
    ("kinematic_tables", "05_stereonet/wedge_chains.csv", ("local_face_dip", "local_face_dipdir"), True),
    ("kinematic_tables", "05_stereonet/lineations.csv", ("local_face_dip", "local_face_dipdir"), True),
    ("kinematic_tables", "05_stereonet/facet_kinematics.csv", ("local_face_dip", "local_face_dipdir"), True),
    ("kinematic_tables", "05_stereonet/sectors.csv", ("dip_deg", "dipdir_deg"), True),
    ("set_probability", "05_stereonet/set_probability.csv", ("face_dip", "face_dipdir"), True),
    ("direct_toppling", "05_stereonet/direct_toppling_chains.csv", ("local_face_dip",), False),
)
#: ... and W8's column text per result, word for word (review T3: a caption that pairs a column with the
#: wrong file, or says the dip is in direct_toppling_chains.csv, must fail)
W8_DIP = {
    "kinematic_tables": "local_face_dip and local_face_dipdir in wedge_chains.csv, lineations.csv and "
                        "facet_kinematics.csv; dip_deg and dipdir_deg in sectors.csv",
    "set_probability": "face_dip and face_dipdir in set_probability.csv",
    "direct_toppling": "not in direct_toppling_chains.csv: local_face_dip and local_face_dipdir of wedge_chains.csv "
                       "(Kinematic tables), joined on chain_id",
}
#: session V6 item 2b (spec 1.10): the results the briefing wants first, in its order (GA1 9.2)
FIRST = ("joint_set_figures", "joint_set_edge_free", "joint_sets", "edge_free_stereonets", "stereonet_figures",
         "kinematic_tables", "set_probability", "direct_toppling", "hazard_maps")
#: session V6 item 2c: the outputs EVERY successful run of the action writes - all others are optional
MANDATORY = {
    "run": {"run_card", "run_manifest", "config_used", "stage_reports", "ingest"},
    "redo_stage": {"run_card", "run_manifest", "config_used", "stage_reports"},     # 01 is never recomputed
}
#: session V6 item 3 (wording corrected from the adapter's rule, see the test below)
REFERENCE_NOTE = (
    "Needed when the engine orients the normals (computed normals, or the cloud's normals with orientation "
    "'pipeline'), under the Legacy preset, and to reach stage 05 with the cloud's own normals kept ('preserve') "
    "unless 'Allow unverified outward' is ticked. It may stay empty only when the run stops before 03_facets, "
    "or when it keeps the cloud's own normals outside the Legacy preset and either stops at 04_edges or earlier "
    "or has 'Allow unverified outward' ticked."
)


@pytest.fixture(scope="module")
def engine():
    return load_manifest(ENGINE_DIR)


def sentence(rule: str) -> str:
    text = WORDING[rule]
    return text[:1].upper() + text[1:] + "."


def every_output(engine):
    return [(action.id, slot) for action in engine.actions for slot in action.outputs]


# -- engine.yaml against the generator's composition ------------------------------- #


def test_engine_yaml_declares_what_the_generator_composed(engine) -> None:
    """V6 brief: engine.yaml is hand-written; its outputs and progress blocks are
    checked against form_table.json, which the generator composes from the overlay
    and EI (test_geohazard_generator.py proves form_table.json is what it writes)."""
    for action in RUN_ACTIONS:
        declared = [(slot.key, slot.type, slot.label, slot.caption, slot.first, slot.optional)
                    for slot in engine.action(action).outputs]
        assert declared == [(entry["key"], entry["type"], entry["label"], entry.get("caption"), entry["first"],
                             entry["optional"][action]) for entry in TABLE["outputs"]], action
        assert engine.action(action).progress == ProgressSpec.from_dict(TABLE["progress"]["block"]), action
    assert TABLE["progress"]["actions"] == list(RUN_ACTIONS)
    stereonets = engine.action("stereonets")
    assert [(slot.key, slot.type, slot.label, slot.caption, slot.first, slot.optional) for slot in stereonets.outputs] \
        == [(entry["key"], entry["type"], entry["label"], entry.get("caption"), entry["first"], entry["optional"])
            for entry in TABLE["adapter_outputs"] if entry["action"] == "stereonets"]
    assert stereonets.progress is None                                      # V6 item 1: no block there
    assert [entry["key"] for entry in TABLE["adapter_outputs"]] == [adapter.STEREONETS_REPORT_KEY]


def test_the_outputs_follow_the_briefings_order(engine) -> None:
    """Mohammad, 2026-11-24: the order of GA1 9.2, the records last."""
    assert tuple(slot.key for slot in engine.action("run").outputs) == OUTPUT_KEYS
    assert OUTPUT_KEYS[-6:] == ("run_card", "run_manifest", "config_used", "stage_reports", "ingest", "orientation")


def test_the_generator_mirrors_the_shells_limits() -> None:
    from lithocloud.core.params import TUPLE_COUNTS
    from lithocloud.core.progress import COMPOSABLE_SLOTS
    assert generator.PROGRESS_SLOTS == PROGRESS_SLOTS
    # session V9 item 1b: the list of types that may be 'required' follows the shell's (A10: record_list and
    # number_tuple); the composed progress slots and the tuple counts are the shell's too
    assert generator.REQUIRABLE_TYPES == tuple(REQUIRABLE_TYPES)
    assert generator.COMPOSABLE_SLOTS == tuple(COMPOSABLE_SLOTS) and generator.TUPLE_COUNTS == tuple(TUPLE_COUNTS)
    assert generator.MAX_OUTPUT_LABEL == MAX_OUTPUT_LABEL == 40


# -- labels, Key results ------------------------------------------------------------- #


def test_every_output_has_a_short_plain_label(engine) -> None:
    labels = {}
    for action, slot in every_output(engine):
        assert slot.label and len(slot.label) <= 40 and len(slot.label.splitlines()) == 1, (action, slot.key)
        assert labels.setdefault(slot.key, slot.label) == slot.label         # one name per key
    assert len(set(labels.values())) == len(labels)                         # and one key per name
    for key, label in (("joint_sets", "Joint sets"), ("joint_set_figures", "Joint-set figures (per method)"),
                       ("joint_set_edge_free", "Edge-free evidence (stage 03)"),
                       ("edge_free_stereonets", "Edge-free stereonets and Fisher K"), ("dips_export", "Export for Dips"),
                       ("kinematic_tables", "Kinematic tables"), ("set_probability", "Set probability"),
                       ("direct_toppling", "Direct toppling"), ("edge_clouds", "Edge clouds"),
                       ("hazard_maps", "Hazard maps (layers)"), ("hazard_tables", "Hazard tables"),
                       ("layer_guide", "Layer guide"), ("run_card", "Run card"), ("config_used", "Config used"),
                       ("stage_reports", "Stage reports")):
        assert labels[key] == label, key                                    # the brief's examples


def test_the_key_results_are_the_briefs_list_in_its_order(engine) -> None:
    for action in RUN_ACTIONS:
        assert tuple(slot.key for slot in engine.action(action).outputs if slot.first) == FIRST, action
    assert not [slot for slot in engine.action("stereonets").outputs if slot.first]


# -- captions -------------------------------------------------------------------------- #


def test_the_overlay_keeps_w1_to_w8_word_for_word() -> None:
    wording = OVERLAY["outputs"]["wording"]
    assert {rule: wording[rule] for rule in WORDING} == WORDING
    assert wording["W8_when"] + ": " == W8_WHEN[0].lower() + W8_WHEN[1:]


def test_each_caption_holds_exactly_its_rules_and_sentences(engine) -> None:
    wording = OVERLAY["outputs"]["wording"]
    columns = {key: entry["caption"]["w8_dip"] for key, entry in OVERLAY["outputs"]["keys"].items()
               if "w8_dip" in entry.get("caption", {})}
    for action, slot in every_output(engine):
        rules, own = RULES.get(slot.key, ()), OWN.get(slot.key)
        expected = [sentence(rule) for rule in rules if rule != "W8"]
        expected += [wording[own]] if own else []
        expected += [W8_WHEN + WORDING["W8"] + " (" + columns[slot.key] + ")."] if "W8" in rules else []
        assert slot.caption == (" ".join(expected) if expected else None), (action, slot.key)
        for rule in WORDING:                                           # by rule id: present exactly when listed
            present = (W8_WHEN + WORDING["W8"]) in (slot.caption or "") if rule == "W8" else \
                sentence(rule) in (slot.caption or "")
            assert present == (rule in rules), (action, slot.key, rule)


def test_the_plugs_own_sentences_say_what_the_brief_asks() -> None:
    wording = OVERLAY["outputs"]["wording"]
    assert "adopted model and who chose it (algorithm or operator)" in wording["joint_set_model"]
    assert "stage-03 report" in wording["joint_set_model"] and "03_facets/_DONE.json" in wording["joint_set_model"]
    assert all(name + " = " in wording["populations"] for name in ("ALL", "CLEAN", "EDGE"))
    assert "edge_class -1" in wording["populations"] and "edge_class -2, 0, 1, 2" in wording["populations"]
    assert all(name in wording["dips_files"] for name in ("dips_points.csv", "dips_facets.csv"))
    assert "subsample of 'Dips max points' when that is above 0" in wording["dips_files"]      # 0 = every point
    assert spec_for("run").field("stereonets_dips_max_points").label == "Dips max points"
    assert wording["not_reusable"] == "Not a reusable config file."         # GA1 Table 2a


@sibling
def test_w8_names_the_measured_dip_columns_of_ga2_n4() -> None:
    """The caption names the columns where they are, and says so where they are not."""
    files = {item["path"]: item for folder in interface()["outputs"]["folders"] for item in folder["files"]}

    def columns(path):
        item = files[path]
        found = set(item.get("columns") or [])
        for variant in item.get("column_variants") or []:
            found |= set(variant.get("columns") or [])
        return found

    keys = OVERLAY["outputs"]["keys"]
    assert {key: entry["caption"]["w8_dip"] for key, entry in keys.items()
            if "w8_dip" in entry.get("caption", {})} == W8_DIP
    for key, path, names, in_file in W8_COLUMNS:
        assert path in keys[key]["files"], (key, path)
        dip = keys[key]["caption"]["w8_dip"]
        assert all(name in dip for name in names) and path.split("/")[-1] in dip, (key, path)
        assert (set(names) <= columns(path)) == in_file, (key, path)
    assert "local_face_dip" in columns("05_stereonet/wedge_chains.csv")      # where direct toppling's dip is joined from
    assert "chain_id" in columns("05_stereonet/wedge_chains.csv") & columns("05_stereonet/direct_toppling_chains.csv")


#: words that may stand before each forbidden phrase (a negation, or EI's own --yes help)
ALLOWED_BEFORE = {
    ("probability", "of", "failure"): (("never",), ("not", "a")),
    ("hazard", "index"): (("no", "combined"),),
    ("safe",): (("never",), ("not",), ("non", "interactive", "where")),   # EI's help of --yes, about the questions
}


def _strings(node):
    """Every text of a JSON document, keys included, decoded (a \\n is a line break)."""
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from _strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from _strings(value)


def plug_texts():
    """{file: its text}; a JSON file as its decoded strings, one per line."""
    texts = {}
    for name in ("engine.yaml", "form_overlay.json", "params_run.json", "params_redo.json", "presets_run.json",
                 "form_table.json", "prompts_run.json", "adapter.py", "tools/gen_params.py"):
        text = (ENGINE_DIR / name).read_text(encoding="utf-8")
        texts[name] = "\n".join(_strings(json.loads(text))) if name.endswith(".json") else text
    return texts


def test_no_plug_text_uses_a_forbidden_phrase(engine) -> None:
    """'probability of failure', 'hazard index' as a result name, 'safe' as a
    verdict: each only ever comes negated (W4, W6, W7)."""
    seen = {phrase: 0 for phrase in ALLOWED_BEFORE}
    for name, text in plug_texts().items():
        words = re.findall(r"[a-z0-9]+", text.lower())                 # snake_case is split too
        for phrase, allowed in ALLOWED_BEFORE.items():
            for at in range(len(words) - len(phrase) + 1):
                if tuple(words[at:at + len(phrase)]) != phrase:
                    continue
                seen[phrase] += 1
                assert any(tuple(words[at - len(before):at]) == before for before in allowed), \
                    (name, " ".join(words[max(0, at - 6):at + len(phrase) + 2]))
    assert all(seen.values()), seen                                          # each is there, negated
    for _action, slot in every_output(engine):                               # never a result's name
        assert not re.search(r"index|safe|failure", slot.label.lower() + " " + slot.key), slot.key


def test_batch_mode_is_called_run_unattended(engine) -> None:
    """V6 follow-up a, and the two leftovers the review found (Mohammad,
    2026-11-24): no label, help, description, caption or message says 'batch'."""
    for name, text in plug_texts().items():
        lines = [line for line in text.splitlines() if not line.startswith("version:")]   # the history line
        assert not [line for line in lines if "batch mode" in line.lower()], name
    shown = [text for action in RUN_ACTIONS for field in spec_for(action).fields
             for text in (field.label, field.help, *(field.choice_labels or ()))]
    shown += [engine.description] + [text for action in engine.actions for text in (action.label, action.description)]
    shown += [text for _action, slot in every_output(engine) for text in (slot.label, slot.caption or "")]
    shown += [adapter.BATCH_KMEANS_MESSAGE, adapter.UNATTENDED_MESSAGE]
    assert not [text for text in shown if re.search(r"\bbatch\b", text.lower())]
    assert spec_for("run").field("batch_yes").label == "Run unattended (--yes)"
    assert spec_for("run").field("adopt").label == "Adopt (unattended runs)"
    assert "'Run unattended (--yes)'" in spec_for("redo_stage").field("settings").help
    assert adapter.BATCH_KMEANS_MESSAGE.startswith("Running unattended (--yes) with spherical K-means")


# -- optional ------------------------------------------------------------------------- #


def test_only_what_every_run_writes_is_mandatory(engine) -> None:
    """V6 item 2c, derived by the generator from EI (outputs.computed_by_every_run)."""
    for action in RUN_ACTIONS:
        assert {slot.key for slot in engine.action(action).outputs if not slot.optional} == MANDATORY[action], action
    skipped = {key for key, entry in OVERLAY["outputs"]["keys"].items()
               if {"only_when", "skip_on_redo_when_resumed_has", "skip_when_present"} & set(entry)}
    assert skipped == {"edge_clouds", "edge_free_stereonets", "dips_export", "labeled_cloud"}
    assert all(slot.optional for slot in engine.action("run").outputs if slot.key in skipped)
    assert [slot.optional for slot in engine.action("stereonets").outputs] == [False]   # written on every success


def register(qapp, engine, action: str, run_dir: Path, used: dict, *, resumed=None) -> list[str]:
    """outputs.json as the adapter writes it, then the shell's own registration:
    its warning lines."""
    from lithocloud.ui.job_runner import Job, JobRequest, JobRunner

    outputs = adapter.collect_outputs(run_dir, used, resumed=resumed)
    (run_dir / "outputs.json").write_text(json.dumps(outputs), encoding="utf-8")
    runner = JobRunner(run_dir.parents[1])
    job = Job(JobRequest(engine=engine, action=engine.action(action)), run_dir, [], ENGINE_DIR)
    _registered, problems = runner._register_outputs(job)
    return problems


@pytest.mark.parametrize("stages", [STAGES[:1], STAGES[:4], STAGES], ids=["to 01", "to 04", "six stages"])
def test_a_run_that_stops_anywhere_registers_without_a_warning(qapp, tmp_path: Path, engine, stages) -> None:
    run_dir = tmp_path / "ws" / "runs" / "job"
    run_dir.mkdir(parents=True)
    fake_native(run_dir, stages=stages)
    assert register(qapp, engine, "run", run_dir, {"register_labeled_cloud": False}) == []


def test_a_continued_run_registers_without_a_warning(qapp, tmp_path: Path, engine) -> None:
    previous = tmp_path / "old"
    old_native = fake_native(previous)                                       # its 06 is completed
    run_dir = tmp_path / "ws" / "runs" / "job"
    run_dir.mkdir(parents=True)
    fake_native(run_dir, stages=STAGES[4:])                                  # a redo from 05: 05 and 06 only
    assert register(qapp, engine, "redo_stage", run_dir, {"register_labeled_cloud": True}, resumed=old_native) == []


def test_a_truly_missing_mandatory_output_still_warns(qapp, tmp_path: Path, engine) -> None:
    run_dir = tmp_path / "ws" / "runs" / "job"
    run_dir.mkdir(parents=True)
    native = fake_native(run_dir)
    (native / "config_used.json").unlink()
    problems = register(qapp, engine, "run", run_dir, {"register_labeled_cloud": False})
    assert problems == ["declared output 'config_used' missing from outputs.json"]


# -- the progress block ---------------------------------------------------------------- #


@sibling
def test_the_progress_block_is_eis_progress_file(engine) -> None:
    """V6 item 1: schema, keys, states and stages from EI; one folder down."""
    progress = interface()["progress"]
    names = [key["name"] for key in progress["keys"]]
    for action in RUN_ACTIONS:
        spec = engine.action(action).progress
        assert spec.file == "*/" + progress["file"] and spec.schema == progress["schema"] == "progress-1"
        assert dict(spec.fields) == {"state": "state", "stage": "stage", "step": "task",
                                     "sub": ("{method}", "K={K}", "({k_index} of {k_total})"),   # V9 item 2
                                     "fraction": "fraction", "done": "done", "total": "total", "detail": "detail",
                                     "elapsed_s": "elapsed_s", "updated": "updated"}
        read = [key for value in dict(spec.fields).values()
                for key in (re.findall(r"\{([^{}]+)\}", " ".join(value)) if isinstance(value, tuple) else [value])]
        assert set(read) <= set(names) and {"method", "K", "k_index", "k_total"} <= set(read)   # every key in EI
        assert set(dict(spec.fields)) == set(PROGRESS_SLOTS)                 # every slot the shell has
        assert spec.terminal == ("finished", "failed") and set(spec.terminal) <= set(progress["states"])
        assert spec.stages == tuple(interface()["cli"]["stages"])
    assert ei_key("progress.file")["default"] is True and "progress.file" in TABLE["never_written"]


def test_the_shells_reader_finds_the_file_in_the_native_run_folder(tmp_path: Path, engine) -> None:
    """The adapter passes --runs-dir = the job folder: the native folder is one level down."""
    native = tmp_path / "2026-11-24_10-00-00_working_set"
    native.mkdir()
    (native / "progress.json").write_text(json.dumps({
        "schema": "progress-1", "run_id": native.name, "pid": 1, "state": "running", "stage": "03_facets",
        "task": "joint sets", "method": "watson", "K": 3, "k_index": 2, "k_total": 5, "done": 40, "total": 100,
        "fraction": 0.4, "detail": "start 40 of 100", "elapsed_s": 12.5, "updated": "2026-11-24T10:00:12+01:00"}),
        encoding="utf-8")
    (native / "03_facets").mkdir()
    (native / "03_facets" / "progress.json").write_text("{}", encoding="utf-8")   # deeper: never read
    snapshot = ProgressReader(tmp_path, engine.action("run").progress).poll()
    assert snapshot is not None and snapshot.path == native / "progress.json"
    assert (snapshot.state, snapshot.get("step"), snapshot.get("sub"), snapshot.fraction(), snapshot.counts()) == \
        ("running", "joint sets", "watson K=3 (2 of 5)", 0.4, (40, 100))              # V9 item 2: method, K, k of n
    assert snapshot.stage_position(engine.action("run").progress) == (3, 6)


#: a progress.json the engine wrote during a real run (the sibling's session F-1, recorded in its test data)
F1_RECORD = PIPELINE_DIR / "tests" / "data" / "f_1" / "STEP3_F1.json"


@sibling
def test_the_composed_sub_reads_a_real_runs_progress_file(tmp_path: Path, engine) -> None:
    """V9 item 2, against a real run's file: the snapshot of progress.json the
    sibling recorded in session F-1 (gmm, K 2, 2 of 8) reads 'gmm K=2 (2 of 8)'
    through the shell's own reader - EI's console line format, without its '|'."""
    if not F1_RECORD.is_file():
        pytest.skip("the sibling's tests/data/f_1/STEP3_F1.json is not there")
    snapshot = json.loads(F1_RECORD.read_text(encoding="utf-8"))["partC"]["snapshot"]
    assert snapshot["schema"] == "progress-1" and (snapshot["method"], snapshot["K"]) == ("gmm", 2)
    native = tmp_path / snapshot["run_id"]
    native.mkdir()
    (native / "progress.json").write_text(json.dumps(snapshot), encoding="utf-8")
    reading = ProgressReader(tmp_path, engine.action("run").progress).poll()
    assert reading is not None and reading.get("sub") == "gmm K=2 (2 of 8)"
    assert reading.get("step") == "joint sets"
    # a task outside the joint-set K loops: no method, no K - nothing shown; a review refit: method and K only
    for changes, expected in (({"method": None, "K": None, "k_index": None, "k_total": None}, None),
                              ({"task": "joint sets review refit", "k_index": None, "k_total": None}, "gmm K=2")):
        (native / "progress.json").write_text(json.dumps({**snapshot, **changes}), encoding="utf-8")
        assert ProgressReader(tmp_path, engine.action("run").progress).poll().get("sub") == expected


# -- the required reference (A13) ------------------------------------------------------- #


def test_the_reference_is_asked_about_in_the_run_form_only() -> None:
    """V6 item 3 through the shell's own params validator (load_params);
    Mohammad, 2026-11-24: not in the redo form."""
    run = load_params(ENGINE_DIR / "params_run.json")
    field = run.field("reference_xyz")
    assert (field.type, field.required, field.required_note) == ("number_tuple", "confirm", REFERENCE_NOTE)   # V9
    assert [f.key for f in run.fields if f.required] == ["reference_xyz"]         # no other field is marked
    redo = load_params(ENGINE_DIR / "params_redo.json")
    assert not [f.key for f in redo.fields if f.required]
    hidden = {**run.defaults(), "reference_mode": "legacy_up", "reference_xyz": None}
    assert run.empty_required(hidden, confirm=True) == ()                    # hidden: never asked
    for empty in (None, [None, None, None]):                                 # V9: every box empty
        shown = {**run.defaults(), "reference_mode": "direction", "reference_xyz": empty}
        assert [f.key for f in run.empty_required(shown, confirm=True)] == ["reference_xyz"]
    filled = {**run.defaults(), "reference_mode": "direction", "reference_xyz": [0.0, -1.0, 0.2]}
    assert run.empty_required(filled, confirm=True) == ()


def _needed_by_the_note(legacy: bool, own: bool, policy: str, to_stage: str, waiver: bool) -> bool:
    """The note, read clause by clause."""
    if STAGES.index(to_stage) < STAGES.index("03_facets"):
        return False                                     # "...only when the run stops before 03_facets"
    keeps_own = own and policy == "preserve"
    if keeps_own and not legacy and (STAGES.index(to_stage) <= STAGES.index("04_edges") or waiver):
        return False                                     # "...or when it keeps the cloud's own normals ..."
    return True


@pytest.mark.parametrize("preset,normals", list(itertools.product(
    ("audited", "working_set", "legacy_aug2026"), ("computed", "preserve", "pipeline"))))
def test_the_note_follows_the_adapters_reference_rule(preset: str, normals: str) -> None:
    """V6 item 3: the note against adapter.reference_decision (S1 / V3) for every
    stage to stop at and both values of the waiver; the adapter stays the final word."""
    for clause in ("Needed when the engine orients the normals", "under the Legacy preset",
                   "to reach stage 05 with the cloud's own normals kept ('preserve') unless 'Allow unverified "
                   "outward' is ticked", "the run stops before 03_facets", "keeps the cloud's own normals outside the "
                   "Legacy preset and either stops at 04_edges or earlier or has 'Allow unverified outward' ticked"):
        assert clause in REFERENCE_NOTE, clause
    own = normals != "computed"
    for to_stage, waiver in itertools.product(STAGES, (False, True)):
        params = preset_params(preset, reference_mode="reference_point", reference_xyz=None, to_stage=to_stage,
                               facets_use_input_normals=own, orientation_allow_unverified_outward=waiver,
                               **({"facets_input_normal_orientation": normals} if own else {}))
        try:
            adapter.reference_decision(params, stage03_reused=True)
            refused = False
        except adapter.AdapterError:
            refused = True
        assert refused == _needed_by_the_note(preset == "legacy_aug2026", own, normals, to_stage, waiver), \
            (preset, normals, to_stage, waiver)


# -- real runs (the pipeline beside this repo) ------------------------------------------ #

#: the corrugated wall at 75 degrees of the pipeline's own tests (GA2: 55,242 points)
BUILD_WALL75 = (
    "import sys; sys.path.insert(0, sys.argv[1]); "
    "from tests.test_u6_q1_faces import wall_cloud, outward; "
    "from tests.test_k2_model_selection import write_cloud; "
    "xyz, normals = wall_cloud(outward(75.0)); write_cloud(sys.argv[2], xyz, normals)"
)
#: a direction away from the rock: the wall's outward dip direction, 200 degrees (EI example form)
WALL75_REFERENCE = {"reference_mode": "direction", "reference_xyz": [-0.342020, -0.939693, 0.0]}
#: what each real run registers (Working set: three methods, fit on CLEAN facets; the
#: labeled cloud not ticked)
REGISTERED = {
    "04_edges": {"joint_set_figures", "joint_set_search", "joint_set_edge_free", "joint_sets", "facets",
                 "edge_free_stereonets", "dips_export", "edges", "run_card", "run_manifest", "config_used",
                 "stage_reports", "ingest", "orientation"},
    "06_hazard": set(OUTPUT_KEYS) - {"labeled_cloud"},
}
RUN_TIMEOUT_S = 900


def _run_job(qapp, runner, engine, cloud: Path, to_stage: str) -> dict:
    """One headless job through the shell's own runner: the run action as a
    background process (interactive False), unattended, adopt selected_valid."""
    from PySide6.QtCore import QEventLoop

    from lithocloud.ui.input_files import ExternalFile
    from lithocloud.ui.job_runner import JobRequest

    params = preset_params("working_set", to_stage=to_stage, batch_yes=True, adopt="selected_valid",
                           **WALL75_REFERENCE)
    action = dataclasses.replace(engine.action("run"), interactive=False)
    lines: list = []
    finished: list = []
    on_line = lines.append

    def on_finished(job, code, ok):
        finished.append((job, code, ok))

    runner.job_log.connect(on_line)
    runner.job_finished.connect(on_finished)
    try:
        runner.submit(JobRequest(engine=engine, action=action, params=params,
                                 inputs={"cloud": ExternalFile(cloud)}, preset="working_set"))
        started = time.monotonic()
        while not finished and time.monotonic() - started < RUN_TIMEOUT_S:
            qapp.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 100)
            time.sleep(0.02)
    finally:
        runner.job_log.disconnect(on_line)
        runner.job_finished.disconnect(on_finished)
    assert finished, "the run did not end within {0} s".format(RUN_TIMEOUT_S)
    job, code, ok = finished[0]
    outputs = json.loads((job.run_dir / "outputs.json").read_text(encoding="utf-8")) if ok else {}
    return {"job": job, "code": code, "ok": ok, "lines": lines, "outputs": outputs,
            "warnings": [line for line in lines if line.startswith("WARNING")]}


@pytest.fixture(scope="module")
def wall75_runs(qapp, tmp_path_factory):
    """Session V6 item 6, as tests: about two minutes for both runs."""
    if not (SIBLING_CONFIG.is_file() and INTERFACE_FILE.is_file()):
        pytest.skip("../geohazard-pipeline (with docs/engine_interface.json) is not checked out beside this repo")
    from lithocloud.ui.job_runner import JobRunner

    root = tmp_path_factory.mktemp("v6")          # short: the engine's deepest file stays under Windows' 260
    cloud = root / "wall75.txt"
    subprocess.run([sys.executable, "-B", "-c", BUILD_WALL75, str(PIPELINE_DIR), str(cloud)], cwd=str(PIPELINE_DIR),
                   check=True, capture_output=True, text=True)
    engine = load_manifest(ENGINE_DIR)
    workspace = root / "ws"
    runner = JobRunner(workspace)
    runner.python = sys.executable
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PYTHONDONTWRITEBYTECODE", "1")
        runs = {stage: _run_job(qapp, runner, engine, cloud, stage) for stage in REGISTERED}
    return engine, workspace, runs


@sibling
@pytest.mark.parametrize("stage", list(REGISTERED))
def test_a_real_run_registers_without_a_warning(wall75_runs, stage: str) -> None:
    """V6 item 2c: a run that stops at 04_edges and a six-stage run: no
    'declared output missing', nothing else either."""
    _engine, _workspace, runs = wall75_runs
    run = runs[stage]
    assert run["ok"], "\n".join(run["lines"][-30:])
    assert run["warnings"] == []
    assert set(run["outputs"]) == REGISTERED[stage]


@sibling
@pytest.mark.parametrize("stage", list(REGISTERED))
def test_the_shells_reader_accepts_a_real_progress_file(wall75_runs, stage: str) -> None:
    """V6 item 1: the engine's own file, found and read by the shell's reader."""
    engine, _workspace, runs = wall75_runs
    spec = engine.action("run").progress
    run_dir = runs[stage]["job"].run_dir
    reader = ProgressReader(run_dir, spec)
    snapshot = reader.poll()
    assert snapshot is not None and reader.finished                         # a terminal state: polling stops
    assert (snapshot.state, snapshot.get("stage")) == ("finished", stage)
    assert snapshot.path.parent.parent == run_dir                           # the native folder, one level down
    assert snapshot.stage_position(spec) == (STAGES.index(stage) + 1, len(STAGES))
    written = json.loads(snapshot.path.read_text(encoding="utf-8"))
    assert set(written) == {key["name"] for key in interface()["progress"]["keys"]}   # EI's keys, all of them


@sibling
def test_the_shell_lists_a_real_runs_key_results_first_with_their_labels(wall75_runs) -> None:
    """V6 item 6b: the result list as the shell groups it (A9)."""
    engine, workspace, runs = wall75_runs
    job = runs["06_hazard"]["job"]
    artifacts = [artifact for artifact in scan_project(workspace) if artifact.run_dir == job.run_dir.resolve()]
    (group,) = group_by_run(artifacts, [engine])
    slots = {slot.key: slot for slot in engine.action("run").outputs}
    assert [(entry.key, entry.title) for entry in group.key_results] == [(key, slots[key].label) for key in FIRST]
    assert [entry.key for entry in group.other_results] == \
        [key for key in OUTPUT_KEYS if key not in FIRST and key != "labeled_cloud"]
    assert all(entry.caption == slots[entry.key].caption for entry in group.entries)
