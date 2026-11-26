"""geohazard plug - 'Continue / redo a run' (session V3 item A; spec 1.9, GA1 8).

Whose settings ('Same as the run being continued' / 'This form'), the redo
floor R1 (every key of the new config, at its effective value, against the
config_used.json of the run that computed each stage to be reused, with the
per-key earliest stage of form_table.json 'floor' and its stage rules), the
lineage R3 (the run card's done hashes), the whole config R2, a
stereonets-only change R5, and the log A6. The previous runs are fabricated
(tests/geohazard_support.py previous_studio_run): manifest.json,
config_used.json, distinct _DONE.json files and a run card that pins their
hashes, as the engine writes them. The engine's defaults come from its
interface description: those tests carry the sibling mark.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from geohazard_support import *  # noqa: F401,F403  (the shared names; see its __all__)
from geohazard_support import (  # noqa: F401  (named again for the reader)
    REFERENCE, adapter, cli_of, fake_engine, field_of, interface, pin_interface, preset_params,
    previous_studio_run, sibling, tick_field,
)

STAGES = adapter.STAGES
S1, NONE = adapter.MARK_S1, adapter.MARK_NONE

#: GA1 section 8.1, the rows "block -> earliest stage" as corrected per key, and
#: GA2 section D (the overhang tolerance and the slope-face keys feed 05)
BLOCK_STAGE = {
    "ingest": "01_ingest", "orientation": "02_orientation", "facets": "03_facets", "joint_sets": "03_facets",
    "edges": "04_edges", "convexity": "04_edges", "sectors": "05_stereonet", "stereonet": "05_stereonet",
    "kinematics": "05_stereonet", "hazard": "06_hazard", "point_density": "06_hazard", "stereonets": S1,
    "progress": NONE,
}
PER_KEY_STAGE = {
    "orientation.reference": "03_facets", "orientation.min_reference_margin": "03_facets",
    "stereonet.dpi": "03_facets", "random_seed": "01_ingest", "assume_yes": NONE,
    "facets.verify_input_normals": NONE,             # decision 8: deprecated, not read
}
#: GA1 8.1: under joint_sets.fit_on 'clean' these feed 03 (16 edges, 4 convexity, 5 stereonets keys)
CLEAN_FEEDS_03 = [
    "edges.min_internormal_angle_deg", "edges.boundary_knn", "edges.min_near_edge_points", "edges.label_probe_max",
    "edges.adjacency_tol_mult", "edges.adjacency_radius_mult", "edges.edge_band_mult",
    "edges.search_band_radius_mult", "edges.label_band_mult", "edges.min_edge_length_mult",
    "edges.contact_distance_spacings", "edges.trace_min_length_spacings", "edges.trace_min_elongation",
    "edges.clip_percentiles", "edges.support_sample_mult", "edges.annulus_inner_mult",
    "convexity.min_pair_contacts", "convexity.uncertain_sin_thr", "convexity.min_annulus_points",
    "convexity.estimator",
    "stereonets.min_clean_points_per_facet", "stereonets.counting_area_pct", "stereonets.color_scale",
    "stereonets.dpi", "stereonets.vector",
]
#: EI config.blocks[stereonets] meanings: these also feed the 05 set probability / direct toppling
SET_PROBABILITY_FEEDS_05 = ["stereonets.min_clean_points_per_facet", "stereonets.dpi", "stereonets.vector"]
DIRECT_TOPPLING_FEEDS_05 = ["stereonets.dpi", "stereonets.vector"]


def run_form(preset: str = "audited", **values) -> dict:
    """What an earlier 'run' job was started with (its params.json)."""
    return preset_params(preset, "run", **{"reference_xyz": REFERENCE, **values})


def redo_form(preset: str = "audited", **values) -> dict:
    return preset_params(preset, "redo_stage", **{"reference_xyz": REFERENCE, **values})


def this_form(**values) -> dict:
    return redo_form(settings=adapter.SETTINGS_FORM, **values)


def plan(native: Path, form: dict) -> dict:
    """plan_redo as prepare_job calls it."""
    return adapter.plan_redo(native, adapter.settings_config(form), form, interface(), skip=adapter.reference_skip(form))


def refused(native: Path, form: dict) -> str:
    with pytest.raises(adapter.PlanRefusal) as caught:
        plan(native, form)
    return str(caught.value)


def changed_paths(result: dict) -> list:
    return sorted(change["path"] for change in result["changes"])


# --------------------------------------------------------------------------- #
# The earliest-stage table (overlay earliest_stage -> form_table.json floor)
# --------------------------------------------------------------------------- #


def test_every_writable_key_has_an_earliest_stage_of_the_engine() -> None:
    """E: every key the form can write has a floor, and each is a stage of the
    engine (the table's copy of EI cli.stages) or one of the two marks: 'none'
    never moves the floor, 'S-1' is read by the edge-free stereonets only."""
    assert set(adapter.writable_config_keys()) <= set(adapter.FLOOR)
    for path in adapter.writable_config_keys():
        assert adapter.FLOOR[path] in STAGES + (S1, NONE), path


@sibling
def test_the_floor_covers_every_key_of_the_interface_but_the_retired_ones() -> None:
    config = interface()["config"]
    keys = {key["path"] for block in config["blocks"] for key in block["keys"]} | {
        key["path"] for key in config["top_level"]}
    retired = {item["path"] for item in config["retired_keys"]}
    assert set(adapter.FLOOR) == keys - retired
    assert STAGES == tuple(interface()["cli"]["stages"])
    assert set(adapter.FLOOR.values()) <= set(interface()["cli"]["stages"]) | {S1, NONE}


def test_the_floor_is_ga1s_table_with_its_per_key_corrections() -> None:
    """GA1 8.1 (block -> stage, corrected per key) and 8.4 R1: the allow_*
    waivers never move the floor - ingest.allow_prefix_matching is not a
    waiver (it changes 01's column mapping) - nor do progress.* and assume_yes."""
    expected = {}
    for path in adapter.FLOOR:
        block = path.rpartition(".")[0]
        name = path.rpartition(".")[2]
        if path in PER_KEY_STAGE:
            expected[path] = PER_KEY_STAGE[path]
        elif name.startswith("allow_") and path != "ingest.allow_prefix_matching":
            expected[path] = NONE
        else:
            expected[path] = BLOCK_STAGE[block] if block else "01_ingest"
    assert adapter.FLOOR == expected
    assert adapter.FLOOR["ingest.allow_prefix_matching"] == "01_ingest"
    assert adapter.FLOOR["kinematics.overhang_tolerance_deg"] == "05_stereonet"            # GA2 D
    assert adapter.FLOOR["sectors.local_face_radius_m"] == adapter.FLOOR["sectors.min_local_face_points"] \
        == adapter.FLOOR["kinematics.local_face_fallback"] == "05_stereonet"               # the slope face
    assert adapter.FLOOR["orientation.rotation"] == "02_orientation"


def test_the_stage_rules_are_ga1s_conditional_rows_and_the_eis_05_readers() -> None:
    rules = {(rule["path"], tuple(rule["in"])): rule for rule in adapter.STAGE_RULES}
    assert set(rules) == {("joint_sets.fit_on", ("clean",)), ("kinematics.set_probability", (True,)),
                          ("kinematics.direct_toppling", (True,))}
    assert rules[("joint_sets.fit_on", ("clean",))]["paths"] == CLEAN_FEEDS_03
    assert rules[("joint_sets.fit_on", ("clean",))]["stage"] == "03_facets"
    assert rules[("kinematics.set_probability", (True,))]["paths"] == SET_PROBABILITY_FEEDS_05
    assert rules[("kinematics.direct_toppling", (True,))]["paths"] == DIRECT_TOPPLING_FEEDS_05
    assert {rule["stage"] for path, rule in rules.items() if path[0] != "joint_sets.fit_on"} == {"05_stereonet"}


@sibling
def test_the_eis_own_meanings_name_the_05_readers_of_the_stereonets_keys() -> None:
    """Why the overlay's 'S-1' for the stereonets block is lowered: EI says so."""
    keys = {key["path"]: key for block in interface()["config"]["blocks"] for key in block["keys"]}
    assert "set probability" in keys["stereonets.min_clean_points_per_facet"]["meaning"]
    for path in DIRECT_TOPPLING_FEEDS_05:
        assert "05 set_probability and direct_toppling figures" in keys[path]["meaning"], path


@sibling
@pytest.mark.parametrize("fit_on", ["clean", "all"])
@pytest.mark.parametrize("set_probability", [True, False])
@pytest.mark.parametrize("direct_toppling", [True, False])
def test_the_conditional_rows(fit_on: str, set_probability: bool, direct_toppling: bool) -> None:
    defaults = adapter.interface_defaults(interface())
    config = {"joint_sets": {"fit_on": fit_on},
              "kinematics": {"set_probability": set_probability, "direct_toppling": direct_toppling}}
    for path in CLEAN_FEEDS_03:
        stage = adapter.floor_stage(path, config, defaults)
        if fit_on == "clean":
            assert stage == "03_facets", path
        elif path.startswith(("edges.", "convexity.")):
            assert stage == "04_edges", path                                   # fit_on all: 04 first
        elif path in DIRECT_TOPPLING_FEEDS_05 and (set_probability or direct_toppling):
            assert stage == "05_stereonet", path
        elif path in SET_PROBABILITY_FEEDS_05 and set_probability:
            assert stage == "05_stereonet", path
        else:
            assert stage == S1, path                                           # the edge-free stereonets only
    assert adapter.floor_stage("stereonets.enabled", config, defaults) == S1
    assert adapter.floor_stage("edges.min_chain_length_m", config, defaults) == "04_edges"   # never read at 03
    assert adapter.floor_stage("orientation.allow_unverified_outward", config, defaults) == NONE


# --------------------------------------------------------------------------- #
# R1: the floor of one changed setting
# --------------------------------------------------------------------------- #

#: (form field, a new value, the stage it needs) - one key of each block, under the Audited preset (fit_on clean)
ONE_PER_BLOCK = [
    ("orientation_reject_geographic", False, "02_orientation"),
    ("orientation_min_reference_margin", 0.2, "03_facets"),
    ("reference_xyz", [607770.0, 5047840.0, -10.0], "03_facets"),
    ("facets_rg_angle_deg", 15.0, "03_facets"),
    ("joint_sets_k_max", 6, "03_facets"),
    ("stereonet_dpi", 200, "03_facets"),
    ("edges_boundary_knn", 10, "03_facets"),                       # fit_on clean
    ("convexity_uncertain_sin_thr", 0.2, "03_facets"),             # fit_on clean
    ("stereonets_color_scale", "log", "03_facets"),                # fit_on clean
    ("edges_min_chain_length_m", 0.5, "04_edges"),                 # never read at 03
    ("sectors_max_drift_deg", 20.0, "05_stereonet"),
    ("stereonet_n_contours", 10, "05_stereonet"),
    ("kinematics_friction_deg", 30.0, "05_stereonet"),
    ("kinematics_overhang_tolerance_deg", 3.0, "05_stereonet"),
    ("slope_face", "global", "05_stereonet"),
    ("hazard_grid_cell_m", 3.0, "06_hazard"),
    ("point_density_radius_m", "0.5", "06_hazard"),
]


@sibling
@pytest.mark.parametrize("field,value,stage", ONE_PER_BLOCK, ids=[case[0] for case in ONE_PER_BLOCK])
def test_one_changed_key_moves_auto_to_its_earliest_stage(tmp_path: Path, field: str, value, stage: str) -> None:
    previous = previous_studio_run(tmp_path, run_form())
    form = this_form(**{field: value})
    assert form[field] != run_form()[field]
    result = plan(previous, form)
    assert (result["redo"], result["start"], result["floor"]) == (stage, stage, stage)
    assert result["changes"] and {change["stage"] for change in result["changes"]} == {stage}
    assert result["computes"] == list(STAGES[STAGES.index(stage):])
    assert list(result["reused"]) == list(STAGES[:STAGES.index(stage)])


@sibling
@pytest.mark.parametrize("field,value,stage", [
    ("edges_boundary_knn", 10, "04_edges"), ("convexity_uncertain_sin_thr", 0.2, "04_edges"),
    ("stereonets_dpi", 300, "05_stereonet"), ("stereonets_min_clean_points_per_facet", "40", "05_stereonet"),
])
def test_under_fit_on_all_the_edge_keys_feed_04_and_three_stereonets_keys_05(
        tmp_path: Path, field: str, value, stage: str) -> None:
    previous = previous_studio_run(tmp_path, run_form(joint_sets_fit_on="all"))
    result = plan(previous, this_form(joint_sets_fit_on="all", **{field: value}))
    assert result["redo"] == stage


@sibling
def test_a_05_change_on_a_run_that_never_computed_05_is_no_change(tmp_path: Path) -> None:
    """Nothing reused reads it: the continuation computes 05 with the new value."""
    previous = previous_studio_run(tmp_path, run_form(to_stage="04_edges"), done=STAGES[:4])
    result = plan(previous, this_form(kinematics_friction_deg=30.0))
    assert result["changes"] == [] and result["redo"] is None and result["computes"] == list(STAGES[4:])


@sibling
@pytest.mark.parametrize("field,value", [("ingest_sniff_lines", 60), ("random_seed", 7),
                                         ("ingest_allow_prefix_matching", True)])
def test_a_change_that_feeds_01_needs_a_new_run(tmp_path: Path, field: str, value) -> None:
    previous = previous_studio_run(tmp_path, run_form())
    for choice in (adapter.REDO_AUTO, "03_facets"):
        message = refused(previous, this_form(redo=choice, **{field: value}))
        assert message.startswith("These changes need a new run: what they need starts at 01_ingest")
        assert "Start a new run with 'Run pipeline'." in message and "(needs 01_ingest" in message
    # V6 follow-up c: an explicit 01_ingest is refused first, whatever changed
    assert refused(previous, this_form(redo="01_ingest", **{field: value})) == adapter.REDO_FROM_INGEST_MESSAGE


@sibling
@pytest.mark.parametrize("field", ["orientation_allow_unverified_outward", "facets_allow_input_sign_conflict",
                                   "ingest_allow_legacy_resume", "convexity_allow_unaudited_estimator"])
def test_a_waiver_never_moves_the_floor(tmp_path: Path, field: str) -> None:
    previous = previous_studio_run(tmp_path, run_form(to_stage="04_edges"), done=STAGES[:4])
    result = plan(previous, this_form(**{field: True}))
    assert result["changes"] == [] and result["redo"] is None             # Auto: continues


@sibling
def test_progress_and_assume_yes_never_move_the_floor(tmp_path: Path) -> None:
    previous = previous_studio_run(tmp_path, run_form(to_stage="04_edges"), done=STAGES[:4])
    form = this_form()
    config = adapter.settings_config(form)
    config["progress"] = {"console": "always", "heartbeat_s": 3.0}
    config["assume_yes"] = True
    result = adapter.plan_redo(previous, config, form, interface())
    assert result["changes"] == [] and result["redo"] is None


@sibling
def test_an_absent_key_counts_at_its_ei_default(tmp_path: Path) -> None:
    """config_used.json omits kinematics.set_probability at its default
    (EI outputs.rules[3]); the form writes it - at the default: no change, at
    another value: a change."""
    used = adapter.settings_config(run_form())
    assert used["kinematics"].pop("set_probability") is True
    previous = previous_studio_run(tmp_path, run_form(), config=used)
    assert refused(previous, this_form()).startswith("Nothing to do")
    result = plan(previous, this_form(kinematics_set_probability=False))
    assert changed_paths(result) == ["kinematics.set_probability"] and result["redo"] == "05_stereonet"


@sibling
def test_stereonets_enabled_is_compared_at_its_effective_value(tmp_path: Path) -> None:
    """config_used.json records the effective stereonets.enabled (GA1 8.4 R1):
    false there, true in the form, is a change - read by S-1 only, so alone it
    is the stereonets-only refusal (R5)."""
    used = adapter.settings_config(run_form())
    used["stereonets"]["enabled"] = False
    previous = previous_studio_run(tmp_path, run_form(), config=used)
    message = refused(previous, this_form())
    assert "stereonets.enabled: false -> true (read only by the edge-free stereonets" in message


@sibling
def test_auto_with_nothing_changed_continues_without_redo(tmp_path: Path) -> None:
    previous = previous_studio_run(tmp_path, run_form(to_stage="04_edges"), done=STAGES[:4])
    result = plan(previous, redo_form())                                   # Same, Auto, to 06
    assert result["redo"] is None and result["start"] == "05_stereonet"
    assert result["computes"] == ["05_stereonet", "06_hazard"] and list(result["reused"]) == list(STAGES[:4])


@sibling
def test_auto_with_nothing_changed_and_nothing_left_is_refused(tmp_path: Path) -> None:
    previous = previous_studio_run(tmp_path, run_form())
    assert refused(previous, redo_form()) == (
        "Nothing to do: every stage up to 06_hazard is complete and no setting changed. Choose a stage to redo.")
    assert refused(previous, redo_form(to_stage="04_edges")).startswith("Nothing to do: every stage up to 04_edges")
    assert plan(previous, redo_form(redo="05_stereonet"))["redo"] == "05_stereonet"     # an explicit stage: allowed


@sibling
def test_an_explicit_stage_may_be_earlier_or_equal_never_later(tmp_path: Path) -> None:
    previous = previous_studio_run(tmp_path, run_form())
    for choice in ("02_orientation", "03_facets"):
        result = plan(previous, this_form(joint_sets_k_max=6, redo=choice))
        assert (result["redo"], result["floor"]) == (choice, "03_facets")
    message = refused(previous, this_form(joint_sets_k_max=6, kinematics_friction_deg=30.0, redo="05_stereonet"))
    assert message.startswith("Redo from 05_stereonet is too late for these changes; each one needs the stage it names:")
    assert "joint_sets.k_max: 8 -> 6 (needs 03_facets" in message
    assert "kinematics.friction_deg" not in message                       # 05 is redone: not listed
    assert message.endswith("Choose Auto, or a stage up to 03_facets.")


@sibling
def test_a_change_compares_with_the_run_that_computed_each_reused_stage(tmp_path: Path) -> None:
    """R0 computed 01-06 with friction 34; R1 redid 05-06 with friction 30.
    Continuing R1 with friction 30: 05 and 06 came from R1 - nothing changed.
    With 34 again: R1's 05 differs - redo 05, not 01."""
    first = previous_studio_run(tmp_path, run_form(), name="2026-11-20_10-00-00_r0")
    second = previous_studio_run(tmp_path, run_form(kinematics_friction_deg=30.0), done=STAGES[4:],
                                 name="2026-11-21_10-00-00_r1", resume_from=first)
    assert refused(second, this_form(kinematics_friction_deg=30.0)).startswith("Nothing to do")
    result = plan(second, this_form())
    assert result["redo"] == "05_stereonet" and result["changes"][0]["run"] == second
    assert result["reused"] == {stage: first for stage in STAGES[:4]}


@sibling
def test_an_unreadable_config_used_counts_as_a_change_at_its_first_reused_stage(tmp_path: Path) -> None:
    first = previous_studio_run(tmp_path, run_form(), name="2026-11-20_10-00-00_r0")
    second = previous_studio_run(tmp_path, run_form(), done=STAGES[4:], name="2026-11-21_10-00-00_r1",
                                 resume_from=first)
    (second / "config_used.json").write_text("{not json", encoding="utf-8")
    result = plan(second, this_form())
    assert result["redo"] == "05_stereonet" and result["changes"][0]["path"] is None
    assert "05_stereonet of 2026-11-21_10-00-00_r1: its config_used.json cannot be read" in adapter.change_lines(
        result["changes"])
    (first / "config_used.json").write_text("{not json", encoding="utf-8")
    assert refused(second, this_form()).startswith("These changes need a new run")


# --------------------------------------------------------------------------- #
# A1: whose settings
# --------------------------------------------------------------------------- #


def test_the_settings_choices_are_the_tables() -> None:
    assert table_settings() == {"field": "settings", "choices": [adapter.SETTINGS_SAME, adapter.SETTINGS_FORM],
                                "default": adapter.SETTINGS_SAME}
    assert adapter.REDO_AUTO == adapter._RUN_OPTIONS["redo"]["auto"] == "auto"


def table_settings() -> dict:
    return adapter._RUN_OPTIONS["settings"]


def test_same_reads_the_earlier_jobs_params_and_keeps_this_forms_options(tmp_path: Path) -> None:
    earlier = run_form(kinematics_friction_deg=31.0, tag="first", batch_yes=False)
    previous = previous_studio_run(tmp_path, earlier)
    values = adapter.earlier_form_values(previous)
    assert values == earlier
    form = redo_form(kinematics_friction_deg=45.0, to_stage="05_stereonet", redo="05_stereonet", tag="second",
                     batch_yes=True, register_labeled_cloud=True)
    same = adapter.same_params(values, form)
    assert same["kinematics_friction_deg"] == 31.0                       # the earlier run's setting
    for name in ("to_stage", "redo", "tag", "batch_yes", "register_labeled_cloud", "settings"):
        assert same[name] == form[name], name                              # this form's (decided 2026-11-23)
    assert set(adapter.this_form_fields()) == {"to_stage", "redo", "tag", "batch_yes", "settings",
                                               "register_labeled_cloud", "accept_input_proposals"}   # V12


def test_same_prefers_form_values_json_written_since_v3(tmp_path: Path) -> None:
    """A 'Same' job's params.json holds its redo form as typed; its
    form_values.json the values its config was built from (decided 2026-11-23)."""
    previous = previous_studio_run(tmp_path, run_form(kinematics_friction_deg=31.0))
    (previous.parent / "params.json").write_text(json.dumps(redo_form(kinematics_friction_deg=99.0)), encoding="utf-8")
    (previous.parent / adapter.FORM_VALUES_NAME).write_text(json.dumps(run_form(kinematics_friction_deg=31.0)),
                                                            encoding="utf-8")
    assert adapter.earlier_form_values(previous)["kinematics_friction_deg"] == 31.0


def test_same_without_a_record_is_refused(tmp_path: Path) -> None:
    previous = previous_studio_run(tmp_path, run_form(), record=None)
    with pytest.raises(adapter.AdapterError) as caught:
        adapter.earlier_form_values(previous)
    assert str(caught.value) == adapter.SAME_MISSING_MESSAGE.format(folder=previous.parent)
    assert "Choose 'This form'" in str(caught.value)
    choice = dict(zip(spec_for("redo_stage").field("settings").choices,
                      spec_for("redo_stage").field("settings").choice_labels))[adapter.SETTINGS_SAME]
    for message in (adapter.SAME_MISSING_MESSAGE, adapter.SAME_OUTDATED_MESSAGE, adapter.SAME_HINT):
        assert "Settings '{0}'".format(choice) in message                 # named as the form shows it


@pytest.mark.parametrize("change,problem", [
    (lambda v: v.update(no_such_field=1), "unknown field(s): no_such_field"),
    (lambda v: v.pop("kinematics_friction_deg"), "missing field(s): kinematics_friction_deg"),
    (lambda v: v.update(kinematics_friction_deg="34"), "kinematics_friction_deg: expected a number"),
    (lambda v: v.update(kinematics_friction_deg=120.0), "kinematics_friction_deg: 120.0 is above the maximum"),
    (lambda v: v.update(joint_sets_k_max=2.5), "joint_sets_k_max: expected a whole number"),
    (lambda v: v.update(preset="pre_2025"), "preset 'pre_2025' is not a preset of this plug"),
], ids=["unknown", "missing", "type", "bound", "int", "preset"])
def test_same_with_an_outdated_record_is_refused(tmp_path: Path, change, problem: str) -> None:
    values = run_form()
    change(values)
    previous = previous_studio_run(tmp_path, run_form(), record=None)
    (previous.parent / "params.json").write_text(json.dumps(values), encoding="utf-8")
    with pytest.raises(adapter.AdapterError) as caught:
        adapter.earlier_form_values(previous)
    message = str(caught.value)
    assert problem in message and "a run made by an older plug. Choose 'This form'" in message


@sibling
def test_this_form_is_compared_with_the_run(tmp_path: Path) -> None:
    previous = previous_studio_run(tmp_path, run_form())
    assert plan(previous, this_form(joint_sets_k_max=6))["redo"] == "03_facets"
    same = adapter.same_params(adapter.earlier_form_values(previous), redo_form(joint_sets_k_max=6))
    assert same["joint_sets_k_max"] == 8                                  # Same ignores the form's settings
    assert refused(previous, same).startswith("Nothing to do")


# --------------------------------------------------------------------------- #
# R3: lineage
# --------------------------------------------------------------------------- #


def _broken_chain(tmp_path: Path):
    """A: a full run. B: '--resume A --redo 03_facets --to 03_facets' - it holds
    only its own 03. Continuing B borrows 04-06 from A, built on A's 03."""
    first = previous_studio_run(tmp_path, run_form(), name="2026-11-20_10-00-00_a")
    second = previous_studio_run(tmp_path, run_form(), done=["03_facets"], name="2026-11-21_10-00-00_b",
                                 resume_from=first)
    return first, second


@sibling
def test_a_stage_built_on_another_upstream_lowers_the_floor(tmp_path: Path) -> None:
    first, second = _broken_chain(tmp_path)
    result = plan(second, redo_form())                                     # Same, Auto: no setting changed
    assert result["changes"] == []
    assert result["lineage"]["stage"] == "04_edges" and result["redo"] == "04_edges"
    reason = result["lineage"]["reason"]
    assert "04_edges (from 2026-11-20_10-00-00_a) was built on another 03_facets" in reason
    assert "(from 2026-11-21_10-00-00_b)" in reason and "done_hash" in reason
    assert result["reused"] == {"01_ingest": first, "02_orientation": first, "03_facets": second}
    message = refused(second, redo_form(redo="05_stereonet"))
    assert "too late" in message and "lineage:" in message and "(needs 04_edges)" in message


@sibling
def test_without_a_run_card_the_weak_form_decides(tmp_path: Path) -> None:
    first, second = _broken_chain(tmp_path)
    (first / "resolved_run.json").unlink()
    result = plan(second, redo_form())
    assert result["lineage"]["stage"] == "04_edges" and "no readable run card" in result["lineage"]["reason"]


@sibling
def test_a_consistent_chain_has_no_lineage_floor(tmp_path: Path) -> None:
    first = previous_studio_run(tmp_path, run_form(), name="2026-11-20_10-00-00_a")
    second = previous_studio_run(tmp_path, run_form(), done=STAGES[4:], name="2026-11-21_10-00-00_b",
                                 resume_from=first)
    assert refused(second, redo_form()).startswith("Nothing to do")


@sibling
def test_a_hole_in_the_chain_is_computed_from_the_hole_on(tmp_path: Path) -> None:
    previous = previous_studio_run(tmp_path, run_form(), done=[stage for stage in STAGES if stage != "03_facets"])
    result = plan(previous, redo_form())
    assert result["lineage"]["stage"] == "03_facets" and result["redo"] == "03_facets"
    assert "03_facets is not complete on the chain, but 04_edges" in result["lineage"]["reason"]


# --------------------------------------------------------------------------- #
# R5: a change only the edge-free stereonets read
# --------------------------------------------------------------------------- #


@sibling
def test_a_stereonets_only_change_is_refused_with_the_plain_route(tmp_path: Path) -> None:
    previous = previous_studio_run(tmp_path, run_form(joint_sets_fit_on="all"))
    message = refused(previous, this_form(joint_sets_fit_on="all", stereonets_color_scale="log"))
    assert message.startswith("Only edge-free stereonet settings changed, and no stage this run computes reads them")
    assert "stereonets.color_scale: \"linear\" -> \"log\"" in message
    assert "'Rebuild edge-free stereonets' on the run being continued rebuilds them, but with that run's own" in message
    assert "choose 'Redo from stage' 04_edges" in message
    assert plan(previous, this_form(joint_sets_fit_on="all", stereonets_color_scale="log",
                                    redo="04_edges"))["redo"] == "04_edges"     # 04 and S-1 computed again
    message = refused(previous, this_form(joint_sets_fit_on="all", stereonets_color_scale="log", redo="05_stereonet"))
    assert message.startswith("Only edge-free stereonet settings changed")


@sibling
def test_with_both_05_readers_off_the_stereonets_dpi_feeds_s1_only(tmp_path: Path) -> None:
    off = {"joint_sets_fit_on": "all", "kinematics_set_probability": False, "kinematics_direct_toppling": False}
    previous = previous_studio_run(tmp_path, run_form(**off))
    assert refused(previous, this_form(stereonets_dpi=300, **off)).startswith("Only edge-free stereonet settings")
    on = {**off, "kinematics_direct_toppling": True}
    previous = previous_studio_run(tmp_path / "on", run_form(**on))
    assert plan(previous, this_form(stereonets_dpi=300, **on))["redo"] == "05_stereonet"


@sibling
def test_a_stereonets_change_beside_a_05_change_is_said_not_applied(tmp_path: Path) -> None:
    previous = previous_studio_run(tmp_path, run_form(joint_sets_fit_on="all"))
    result = plan(previous, this_form(joint_sets_fit_on="all", stereonets_color_scale="log",
                                      kinematics_friction_deg=30.0))
    assert result["redo"] == "05_stereonet"
    lines = adapter.plan_lines(result, "this form")
    assert adapter.STEREONETS_NOT_APPLIED_NOTE.format(paths="stereonets.color_scale") in lines
    assert "'Rebuild edge-free stereonets' on this run applies them." in adapter.STEREONETS_NOT_APPLIED_NOTE


# --------------------------------------------------------------------------- #
# A6: the log; R2: the whole config
# --------------------------------------------------------------------------- #


@sibling
def test_the_log_names_each_reused_stage_its_run_and_each_change(tmp_path: Path) -> None:
    first = previous_studio_run(tmp_path, run_form(), name="2026-11-20_10-00-00_r0")
    second = previous_studio_run(tmp_path, run_form(), done=STAGES[4:], name="2026-11-21_10-00-00_r1",
                                 resume_from=first)
    result = plan(second, this_form(kinematics_friction_deg=30.0, to_stage="06_hazard"))
    lines = adapter.plan_lines(result, "this form")
    assert lines[0] == "continue / redo: the run being continued is {0}".format(second)
    assert lines[1] == "settings: this form"
    assert lines[2] == "reused, not computed again: 01_ingest, 02_orientation, 03_facets, 04_edges from {0}".format(first)
    assert "changed since the run being continued:" in lines
    assert any("kinematics.friction_deg: 34.0 -> 30.0 (needs 05_stereonet; the run that computed it: "
               "2026-11-21_10-00-00_r1)" in line for line in lines)
    assert "Auto: --redo 05_stereonet (the earliest stage the changes need); computed: 05_stereonet, 06_hazard" in lines
    assert adapter.STEREONETS_NOT_REBUILT_NOTE.format(run=first) in lines


def test_the_engines_not_reusing_decisions_are_echoed(tmp_path: Path) -> None:
    native = tmp_path / "native"
    native.mkdir()
    (native / "manifest.json").write_text(json.dumps({"decisions": [
        {"topic": "joint_set_review", "detail": {}},
        {"topic": "stage_not_reused", "detail": {"stage": "06_hazard", "source_dir": "C:/r0/06_hazard",
                                                  "reason": "resume signature differs"}},
    ]}), encoding="utf-8")
    assert adapter.not_reused_lines(native) == [
        "engine: did NOT reuse 06_hazard from C:/r0/06_hazard: resume signature differs - it was computed again"]
    assert adapter.not_reused_lines(tmp_path / "missing") == [] and adapter.not_reused_lines(None) == []


def _redo_main(tmp_path: Path, monkeypatch, previous: Path, form: dict):
    pin_interface(monkeypatch, tmp_path)
    engine = fake_engine(monkeypatch)
    params_file = tmp_path / "params.json"
    params_file.write_text(json.dumps(form), encoding="utf-8")
    run_dir = tmp_path / "job"
    run_dir.mkdir()
    code = adapter.main(["redo_stage", "--params", str(params_file), "--out", str(run_dir), "--cloud=",
                         "--previous=" + str(previous / "resolved_run.json")])
    return code, run_dir, engine


@sibling
def test_main_continues_with_resume_and_no_redo_and_records_the_form(tmp_path: Path, monkeypatch, capsys) -> None:
    earlier = run_form(to_stage="04_edges", batch_yes=True, adopt="selected_valid",
                       kinematics_all_sets_are_joints=True)
    previous = previous_studio_run(tmp_path, earlier, done=STAGES[:4])
    form = redo_form(batch_yes=True)                                       # Same, Auto, to 06
    code, run_dir, engine = _redo_main(tmp_path, monkeypatch, previous, form)
    assert code == 0, (run_dir / "adapter_error.txt").read_text(encoding="utf-8")
    argv = cli_of(engine.commands[0])
    assert argv[argv.index("--resume") + 1] == str(previous) and "--redo" not in argv
    assert argv[argv.index("--to") + 1] == "06_hazard"
    recorded = json.loads((run_dir / adapter.FORM_VALUES_NAME).read_text(encoding="utf-8"))
    assert recorded == adapter.same_params(earlier, form)
    out = capsys.readouterr().out
    assert "Auto: nothing to redo - continuing without --redo; computed: 05_stereonet, 06_hazard" in out
    assert "settings: same as the run being continued ({0})".format(previous.parent / "params.json") in out


@sibling
def test_main_sends_the_whole_config_rebuilt_from_form_values(tmp_path: Path, monkeypatch) -> None:
    """R2: never the old config_used.json - which holds assume_yes and every
    recorded key (EI config.notes[10]) - but the form's own sparse config."""
    earlier = run_form()
    used = adapter.settings_config(earlier)
    used["assume_yes"] = True
    used["hazard"]["friction_sweep_deg"] = [30.0]
    previous = previous_studio_run(tmp_path, earlier, config=used)
    form = this_form(kinematics_friction_deg=30.0)
    code, run_dir, engine = _redo_main(tmp_path, monkeypatch, previous, form)
    assert code == 0, (run_dir / "adapter_error.txt").read_text(encoding="utf-8")
    sent = json.loads((run_dir / "config_overrides.json").read_text(encoding="utf-8"))
    sent.pop("progress", None)
    assert sent == adapter.build_config_overrides({**form, "redo": "05_stereonet"}, stage03_reused=True)
    assert "assume_yes" not in sent and "friction_sweep_deg" not in sent.get("hazard", {})
    argv = cli_of(engine.commands[0])
    assert argv[argv.index("--redo") + 1] == "05_stereonet"


@sibling
def test_main_refuses_a_too_late_stage_before_launch(tmp_path: Path, monkeypatch) -> None:
    previous = previous_studio_run(tmp_path, run_form())
    code, run_dir, engine = _redo_main(tmp_path, monkeypatch, previous, this_form(joint_sets_k_max=6,
                                                                                 redo="05_stereonet"))
    assert code == 2 and engine.commands == []
    text = (run_dir / "adapter_error.txt").read_text(encoding="utf-8")
    assert "Redo from 05_stereonet is too late" in text and "joint_sets.k_max" in text
    assert not (run_dir / "config_overrides.json").exists()


# --------------------------------------------------------------------------- #
# V3 review round 1: the confirmed findings
# --------------------------------------------------------------------------- #


@sibling
def test_the_card_resolutions_are_the_engines() -> None:
    """R3 reads 'consumed' (a borrowed stage, pinned when first read) and
    'completed' (a stage the run computed); 'resolved_at_refresh' is only what
    a later re-walk found. The engine's run_manager writes exactly these."""
    source = (SIBLING_CONFIG.parent / "run_manager.py").read_text(encoding="utf-8")
    for resolution in adapter.PINNED_RESOLUTIONS + ("resolved_at_refresh",):
        assert '"resolution": "{0}"'.format(resolution) in source, resolution
    assert adapter.PINNED_RESOLUTIONS == ("consumed", "completed")


@sibling
def test_r3_reads_completed_entries_the_lineage_example_of_ga1(tmp_path: Path) -> None:
    """GA1 8.4 R3's own example, on the cards the engine writes: A, a full run
    (every entry 'completed'); B = --resume A --redo 03 --to 03 (01-02
    'consumed', 03 'completed', 04-06 'resolved_at_refresh'). Continuing B must
    not answer 'Nothing to do' nor accept a redo from 05."""
    first = previous_studio_run(tmp_path, run_form(), name="2026-11-20_10-00-00_a")
    card = json.loads((first / "resolved_run.json").read_text(encoding="utf-8"))
    assert {entry["resolution"] for entry in card["stages"].values()} == {"completed"}
    second = previous_studio_run(tmp_path, run_form(), done=["03_facets"], name="2026-11-21_10-00-00_b",
                                 resume_from=first, refreshed=STAGES[3:])
    card = json.loads((second / "resolved_run.json").read_text(encoding="utf-8"))
    assert [card["stages"][stage]["resolution"] for stage in STAGES] == [
        "consumed", "consumed", "completed", "resolved_at_refresh", "resolved_at_refresh", "resolved_at_refresh"]
    result = plan(second, redo_form())
    assert result["lineage"]["stage"] == "04_edges" and result["redo"] == "04_edges"
    assert "too late" in refused(second, redo_form(redo="05_stereonet"))


@sibling
def test_r3_falls_back_to_the_weak_form_for_a_pair_the_card_pins_nothing_for(tmp_path: Path) -> None:
    first, second = _broken_chain(tmp_path)
    card = json.loads((first / "resolved_run.json").read_text(encoding="utf-8"))
    del card["stages"]["03_facets"]["done_hash"]                           # an older card
    (first / "resolved_run.json").write_text(json.dumps(card), encoding="utf-8")
    result = plan(second, redo_form())
    assert result["lineage"]["stage"] == "04_edges"
    assert "its run card pins no done_hash of 03_facets" in result["lineage"]["reason"]


@sibling
def test_under_legacy_kinematics_the_three_stereonets_keys_feed_s1_only() -> None:
    """EI applies.switch kinematics.legacy_mode: a legacy 05 runs neither set
    probability nor direct toppling, so the 05 rows do not apply."""
    defaults = adapter.interface_defaults(interface())
    config = {"kinematics": {"legacy_mode": True, "set_probability": True, "direct_toppling": True}}
    for path in DIRECT_TOPPLING_FEEDS_05 + SET_PROBABILITY_FEEDS_05:
        assert adapter.floor_stage(path, config, defaults) == S1, path
    unless = [rule.get("unless") for rule in adapter.STAGE_RULES if rule["stage"] == "05_stereonet"]
    assert unless == [{"path": "kinematics.legacy_mode", "in": [True]}] * 2
    keys = {key["path"]: key for block in interface()["config"]["blocks"] for key in block["keys"]}
    for path in ("kinematics.set_probability", "kinematics.direct_toppling"):
        assert keys[path]["applies"] == {"mode": "default", "switch": "kinematics.legacy_mode"}


@sibling
def test_a_stereonets_dpi_change_under_the_legacy_preset_is_the_stereonets_only_refusal(tmp_path: Path) -> None:
    legacy = {"stereonets_enabled": True}
    previous = previous_studio_run(tmp_path, run_form("legacy_aug2026", **legacy))
    message = refused(previous, redo_form("legacy_aug2026", settings=adapter.SETTINGS_FORM, stereonets_dpi=300,
                                          **legacy))
    assert message.startswith("Only edge-free stereonet settings changed")


@sibling
def test_with_the_stereonets_off_a_stereonets_change_blocks_nothing(tmp_path: Path) -> None:
    previous = previous_studio_run(tmp_path, run_form(joint_sets_fit_on="all", to_stage="04_edges"), done=STAGES[:4])
    result = plan(previous, this_form(joint_sets_fit_on="all", stereonets_enabled=False))
    assert result["changes"] == [] and result["redo"] is None and not result["stereonets_on"]
    result = plan(previous, this_form(joint_sets_fit_on="all", stereonets_enabled=False, stereonets_color_scale="log"))
    assert result["changes"] == [] and result["redo"] is None
    lines = adapter.plan_lines(result, "this form")
    assert not any(line.startswith("note: 04_edges is reused") for line in lines)     # A6: only when on


@sibling
def test_the_log_lists_a_stereonets_change_when_04_is_computed(tmp_path: Path) -> None:
    previous = previous_studio_run(tmp_path, run_form(joint_sets_fit_on="all"))
    result = plan(previous, this_form(joint_sets_fit_on="all", stereonets_color_scale="log", redo="04_edges"))
    lines = adapter.plan_lines(result, "this form")
    assert "changed since the run being continued: no setting" not in lines
    assert any('stereonets.color_scale: "linear" -> "log" (read only by the edge-free stereonets' in line
               for line in lines)


@sibling
def test_the_stereonets_note_sends_the_operator_to_this_run(tmp_path: Path) -> None:
    """The engine's own notice after a reused 04 names the NEW run folder
    (edge_free_stereonets.notice_04_reused); the tool follows its borrowed
    stages and reads its own config_used.json - this run's settings."""
    note = adapter.STEREONETS_NOT_REBUILT_NOTE
    assert "'Rebuild edge-free stereonets' on this run (its run card)" in note
    assert "with this run's stereonet settings" in note and "on that run" not in note


# --------------------------------------------------------------------------- #
# V3 review round 2
# --------------------------------------------------------------------------- #


@sibling
def test_a_stereonets_value_is_measured_against_the_run_being_continued(tmp_path: Path) -> None:
    """A to 05; B = This form on A with the slope face Global and an S-1-only
    stereonets value (04 reused from A): allowed, with the note. 'Same' on B
    must then continue: B's own settings are no change."""
    first = previous_studio_run(tmp_path, run_form(to_stage="05_stereonet"), done=STAGES[:5],
                                name="2026-11-20_10-00-00_a")
    changed = {"slope_face": "global", "stereonets_min_points_per_set": 40}
    result = plan(first, this_form(to_stage="05_stereonet", **changed))
    assert result["redo"] == "05_stereonet"
    assert [change["path"] for change in result["changes"] if change["stage"] == S1] == [
        "stereonets.min_points_per_set"]
    second = previous_studio_run(tmp_path, run_form(to_stage="05_stereonet", **changed), done=["05_stereonet"],
                                 name="2026-11-21_10-00-00_b", resume_from=first)
    same = adapter.same_params(adapter.earlier_form_values(second), redo_form())          # to 06, Auto
    result = plan(second, same)
    assert result["changes"] == [] and result["redo"] is None and result["computes"] == ["06_hazard"]
    assert plan(second, {**same, "redo": "06_hazard"})["redo"] == "06_hazard"
    # the value set back to A's is a change from the run being continued - said as such (round 3)
    message = refused(second, this_form(to_stage="06_hazard", slope_face="global"))
    assert ("stereonets.min_points_per_set: 40 -> 30 (read only by the edge-free stereonets; the value of the run "
            "being continued, 2026-11-21_10-00-00_b)") in message
    assert "the run that computed it" not in message


@sibling
def test_an_empty_reference_left_by_a_redo_is_no_change_at_its_later_stages(tmp_path: Path) -> None:
    """A full run with the reference; B = This form on A, slope face Global,
    the reference left empty (a redo from 05 never reads it: left out, null in
    B's config_used.json). This form on B with the reference filled as in A:
    nothing changed - only 03 reads the reference, and A computed it."""
    first = previous_studio_run(tmp_path, run_form(), name="2026-11-20_10-00-00_a")
    empty = this_form(slope_face="global", reference_xyz=None)
    assert plan(first, empty)["redo"] == "05_stereonet"
    used = adapter.settings_config(empty)
    assert "reference" not in used.get("orientation", {})
    second = previous_studio_run(tmp_path, empty, done=STAGES[4:], name="2026-11-21_10-00-00_b",
                                 resume_from=first, config=used)
    filled = this_form(slope_face="global")
    assert refused(second, filled).startswith("Nothing to do")
    assert plan(second, {**filled, "redo": "06_hazard"})["redo"] == "06_hazard"
    assert plan(second, this_form(slope_face="global", reference_xyz=[607770.0, 5047840.0, -10.0]))["redo"] == "03_facets"


# --------------------------------------------------------------------------- #
# Session V6 follow-ups b and c (Mohammad, 2026-11-24)
# --------------------------------------------------------------------------- #

def after(choice: str, to: str) -> str:
    return "Redo from {0} comes after Run up to {1}: nothing would be redone. Choose Auto, or a stage up to {1}.".format(
        choice, to)


@sibling
def test_a_redo_stage_after_run_up_to_is_refused(tmp_path: Path) -> None:
    """Follow-up b: a --redo stage after --to changes nothing (EI cli.semantics[5])."""
    previous = previous_studio_run(tmp_path, run_form())
    for form in (redo_form, this_form):                                       # under both settings
        for to, choice in (("04_edges", "05_stereonet"), ("03_facets", "06_hazard"), ("02_orientation", "03_facets")):
            assert refused(previous, form(to_stage=to, redo=choice)) == after(choice, to)
        assert plan(previous, form(to_stage="05_stereonet", redo="05_stereonet"))["redo"] == "05_stereonet"
        assert refused(previous, form(to_stage="04_edges")).startswith("Nothing to do")   # Auto: unchanged


@sibling
def test_a_redo_from_01_ingest_is_refused_whatever_changed(tmp_path: Path) -> None:
    """Follow-up c: like a change that feeds 01_ingest (V3), even when nothing changed."""
    previous = previous_studio_run(tmp_path, run_form())
    assert refused(previous, redo_form(redo="01_ingest")) == adapter.REDO_FROM_INGEST_MESSAGE     # nothing changed
    assert refused(previous, this_form(redo="01_ingest", joint_sets_k_max=6)) == adapter.REDO_FROM_INGEST_MESSAGE
    assert refused(previous, this_form(redo="01_ingest", random_seed=7)) == adapter.REDO_FROM_INGEST_MESSAGE
    assert adapter.REDO_FROM_INGEST_MESSAGE.endswith("Start a new run with 'Run pipeline'.")
    assert "would still check the input against the run being continued" in adapter.REDO_FROM_INGEST_MESSAGE
    assert plan(previous, this_form(redo="02_orientation", joint_sets_k_max=6))["redo"] == "02_orientation"


@sibling
@pytest.mark.parametrize("case", ["after", "ingest"])
def test_main_refuses_both_before_launch(tmp_path: Path, monkeypatch, case: str) -> None:
    previous = previous_studio_run(tmp_path / "previous", run_form())
    form, text = {
        "after": (this_form(to_stage="04_edges", redo="06_hazard"), after("06_hazard", "04_edges")),
        "ingest": (redo_form(redo="01_ingest"), adapter.REDO_FROM_INGEST_MESSAGE),
    }[case]
    code, run_dir, engine = _redo_main(tmp_path, monkeypatch, previous, form)
    assert code == 2 and engine.commands == []
    assert (run_dir / "adapter_error.txt").read_text(encoding="utf-8") == "ERROR: " + text + "\n"
    assert not (run_dir / "config_overrides.json").exists()


def test_the_redo_help_names_both_refusals() -> None:
    redo = spec_for("redo_stage").field("redo").help
    assert "never later than 'Run up to stage' (refused: nothing would be redone)" in redo
    assert "01_ingest itself is not offered: start a new run with 'Run pipeline'" in redo   # V9 item 5b


@sibling
def test_a_redo_stage_after_run_up_to_is_refused_even_when_a_stage_is_still_missing(tmp_path: Path) -> None:
    """Review F1: the continued run stopped at 03_facets - the engine would still
    compute 04_edges, so only 'nothing would be redone' is true (Mohammad, 2026-11-24)."""
    previous = previous_studio_run(tmp_path, run_form(to_stage="03_facets"), done=STAGES[:3])
    for form in (redo_form, this_form):
        assert refused(previous, form(to_stage="04_edges", redo="05_stereonet")) == after("05_stereonet", "04_edges")
        result = plan(previous, form(to_stage="04_edges"))                       # what Auto would do instead
        assert result["redo"] is None and result["computes"] == ["04_edges"]
