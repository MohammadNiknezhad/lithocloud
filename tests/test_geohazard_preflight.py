"""geohazard plug - the checks before the engine starts (session V3 items B, C, D; spec 1.12).

B: the engine's cross-field and stage rules the form can break (EI ids, EI's
own rule text, the probe of each expressed through the form), the rules it
cannot reach (shown unreachable), 'Run unattended' (decision 24, scope decided
2026-11-23) and a LAS/LAZ cloud laspy cannot read - each refused before launch.
C: the warnings (a reference point far from or inside the cloud's bounding
box, a near-zero direction, a big cloud past 04_edges, GMM on a big cloud, the
Legacy preset): a block at the top of the console and preflight_warnings.txt.
Session V9 removed the one console question of the far reference point (the
studio's pre-flight dialog asks before the job starts) and gave the memory and
GMM warnings their one-click fixes. D1: the engine and the tool write no
bytecode into the pipeline folder; D2: warnings stay in a failure text.
"""

from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from geohazard_support import *  # noqa: F401,F403  (the shared names; see its __all__)
from geohazard_support import (  # noqa: F401  (named again for the reader)
    CLOUD, PIPELINE_DIR, REFERENCE, adapter, fake_engine, interface, pin_interface, preset_params,
    previous_studio_run, sibling, spec_for, tick_field, _pipeline_config_module,
)

STAGES = adapter.STAGES
METHODS = "joint_sets.methods"

#: session V3 item B1: the rules the brief names
B1_RULES = {"X2", "X3", "X6", "X12", "X13", "X14", "X15", "X16", "X17", "X18", "S3a", "X20", "X25", "X34",
            "X35", "S6a"}

#: the EI probe of each rule the form can reach, in the form's words (Audited preset)
PROBES = {
    "X2": {"facets_max_neighbors": "12"},                          # rg_knn 12 -> the floor is 13
    "X3": {"facets_max_neighbors": "5000"},                        # the ceiling 4096
    "X6": {"joint_sets_em_min_starts": 20, "joint_sets_em_max_starts": 10},
    "X12": {"joint_sets_k_min": 5, "joint_sets_k_max": 3},
    "X14": {"joint_sets_kmeans_n_init_min": 20, "joint_sets_kmeans_n_init_max": 10},
    "X15": {"adopt": '{"method": "gmm", "K": 2}'},                 # gmm not ticked
    "X16": {"adopt": '{"method": "gmm", "K": 2}', tick_field(METHODS, "gmm"): True},
    "X17": {"adopt": '{"method": "watson", "criterion": "bootstrap_stability"}'},
    "X18": {"adopt": '{"method": "watson", "criterion": "silhouette_axial"}', "joint_sets_k_mode": "fixed",
            "joint_sets_fixed_k": 2},
    "X25": {"convexity_estimator": "facet_centroid"},
    "S3a": {"adopt": "selected_valid", tick_field(METHODS, "gmm"): True, "joint_sets_downstream_source": "gmm"},
    "S6a": {"kinematics_declared_joint_families": [{"id": 0, "dip": 75.0, "dip_direction": 180.0, "tolerance_deg": 10.0}], "kinematics_face_surface_families": [{"id": 0, "dip": 80.0, "dip_direction": 10.0, "tolerance_deg": 10.0}]},
}


def form(preset: str = "audited", **values) -> dict:
    return preset_params(preset, "run", **{"reference_xyz": REFERENCE, **values})


def run_main(tmp_path: Path, monkeypatch, params: dict, *, cloud: str = CLOUD):
    pin_interface(monkeypatch, tmp_path)
    engine = fake_engine(monkeypatch)
    params_file = tmp_path / "params.json"
    params_file.write_text(json.dumps(params), encoding="utf-8")
    run_dir = tmp_path / "job"
    run_dir.mkdir(exist_ok=True)
    code = adapter.main(["run", "--params", str(params_file), "--out", str(run_dir), "--cloud=" + cloud])
    return code, run_dir, engine


def error_text(run_dir: Path) -> str:
    return (run_dir / "adapter_error.txt").read_text(encoding="utf-8")


def ei_rules() -> dict:
    config = interface()["config"]
    return {rule["id"]: rule for rule in config["cross_field_rules"] + config["stage_rules"]}


def write_las(path: Path, low, high, count: int, version=(1, 2)) -> Path:
    """A LAS public header (no points): the bounds at byte 179, the count at
    107 - or at 247 (uint64) from LAS 1.4."""
    size = 375 if version >= (1, 4) else 227
    head = bytearray(size)
    head[0:4] = b"LASF"
    head[24], head[25] = version
    struct.pack_into("<H", head, 94, size)
    struct.pack_into("<I", head, 107, 0 if version >= (1, 4) else count)
    struct.pack_into("<6d", head, 179, high[0], low[0], high[1], low[1], high[2], low[2])
    if version >= (1, 4):
        struct.pack_into("<Q", head, 247, count)
    path.write_bytes(bytes(head))
    return path


#: a wall 30 x 12 x 15 m just behind the tests' reference point (REFERENCE = 607760 5047840 -10: outside the
#: box, 18.7 m from it, far less than 10 times its 35.6 m diagonal - no warning)
WALL_LOW, WALL_HIGH = (607740.0, 5047810.0, -30.0), (607770.0, 5047822.0, -15.0)
INSIDE = [607755.0, 5047815.0, -20.0]


# --------------------------------------------------------------------------- #
# B1: the rules the form can break - and those it cannot
# --------------------------------------------------------------------------- #


def test_every_rule_of_b1_is_checked_or_shown_unreachable() -> None:
    refusals, unreachable = adapter.PREFLIGHT["refusals"], adapter.PREFLIGHT["unreachable"]
    assert set(refusals) | set(unreachable) == B1_RULES
    assert not set(refusals) & set(unreachable)
    assert set(unreachable) == {"X13", "X20", "X34", "X35"}
    assert set(adapter.CHECK_PATHS) == set(refusals) == set(PROBES)
    assert all(reason.strip() for reason in unreachable.values())


@sibling
def test_the_refusals_carry_the_interfaces_own_rule_texts_and_the_forms_labels() -> None:
    rules = ei_rules()
    stage_ids = {rule["id"] for rule in interface()["config"]["stage_rules"]}
    for rule_id, rule in adapter.PREFLIGHT["refusals"].items():
        assert rule["rule"] == rules[rule_id]["rule"], rule_id
        assert rule["message"] == rules[rule_id]["message"] and rule["keys"] == rules[rule_id]["keys"], rule_id
        assert set(adapter.CHECK_PATHS[rule_id]) <= set(rule["keys"]), rule_id
        assert rule["stage"] == (rules[rule_id]["stage"] if rule_id in stage_ids else None), rule_id
        for path, label in rule["labels"].items():
            assert label == adapter.form_label(path), (rule_id, path)
    assert adapter.PREFLIGHT["refusals"]["S3a"]["stage"] == "03_facets"
    assert adapter.PREFLIGHT["refusals"]["S6a"]["stage"] == "05_stereonet"
    for rule_id in adapter.PREFLIGHT["unreachable"]:
        assert rule_id in rules


@sibling
def test_the_watson_adopt_form_is_the_interfaces() -> None:
    assert "'selected_valid'" in ei_rules()["S3a"]["rule"] and adapter.WATSON_ADOPT == "selected_valid"
    assert adapter.UNAUDITED_ESTIMATOR in ei_rules()["X25"]["rule"]


@sibling
@pytest.mark.parametrize("rule_id", sorted(PROBES))
def test_each_rule_the_form_can_break_is_refused_before_launch(tmp_path: Path, monkeypatch, rule_id: str) -> None:
    code, run_dir, engine = run_main(tmp_path, monkeypatch, form(**PROBES[rule_id]))
    assert code == 2 and engine.commands == []
    text = error_text(run_dir)
    assert "(engine rule {0}: {1})".format(rule_id, ei_rules()[rule_id]["rule"]) in text
    assert text.count("(engine rule ") == 1, text                        # that rule alone
    assert not (run_dir / "config_overrides.json").exists()


@sibling
@pytest.mark.parametrize("rule_id", sorted(rule for rule in PROBES if rule.startswith("X")))
def test_the_strict_loader_refuses_each_loader_rule_the_adapter_mirrors(tmp_path: Path, capsys, rule_id: str) -> None:
    """The adapter's refusal is the loader's: the same form values, built
    without the pre-launch check, are refused by PipelineConfig.from_json with
    EI's message."""
    config = adapter.build_config_overrides(form(**PROBES[rule_id]))
    assert [item["kind"] for item in adapter.config_refusals(config, adapter.interface_defaults(interface()))] == [rule_id]
    path = tmp_path / "config_overrides.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    with pytest.raises(SystemExit) as refused:
        _pipeline_config_module().PipelineConfig.from_json(str(path))
    assert ei_rules()[rule_id]["message"] in str(refused.value)


@sibling
@pytest.mark.parametrize("rule_id,before", [("S3a", "02_orientation"), ("S6a", "04_edges")])
def test_a_stage_rule_is_refused_only_when_its_stage_runs(tmp_path: Path, rule_id: str, before: str) -> None:
    """The loader accepts both (EI: 'the loader accepts it'); the stage stops."""
    defaults = adapter.interface_defaults(interface())
    config = adapter.build_config_overrides(form(**PROBES[rule_id]))
    stage = ei_rules()[rule_id]["stage"]
    assert [item["kind"] for item in adapter.config_refusals(config, defaults, computes=STAGES)] == [rule_id]
    computes = STAGES[:STAGES.index(before) + 1]
    assert stage not in computes and adapter.config_refusals(config, defaults, computes=computes) == []
    path = tmp_path / "config_overrides.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    _pipeline_config_module().PipelineConfig.from_json(str(path))       # accepted: no SystemExit


@pytest.mark.parametrize("preset", sorted(adapter.PRESET_MODES))
def test_x13_is_unreachable_min_k_and_the_legacy_em_mode_are_never_written_together(preset: str) -> None:
    config = adapter.build_config_overrides(form(preset, joint_sets_k_mode="auto", joint_sets_k_min=2))
    joint_sets = config.get("joint_sets", {})
    if adapter.PRESET_MODES[preset] == "legacy":
        assert "k_min" not in joint_sets                                 # written_under default
    else:
        assert "em_mode" not in joint_sets                               # a Legacy-group field


@pytest.mark.parametrize("preset", [name for name, mode in adapter.PRESET_MODES.items() if mode == "default"])
def test_x20_is_unreachable_face_families_are_not_written_with_all_sets_are_joints(preset: str) -> None:
    config = adapter.build_config_overrides(form(preset, kinematics_all_sets_are_joints=True,
                                                 kinematics_face_surface_families="0 80 10 10"))
    assert config["kinematics"]["all_sets_are_joints"] is True
    assert not config["kinematics"].get("face_surface_families")


@pytest.mark.parametrize("action", ["run", "redo_stage"])
def test_x34_is_unreachable_the_planar_window_stops_below_90(action: str) -> None:
    field = spec_for(action).field("stereonet_planar_dipdir_window_deg")
    assert field.max is not None and field.max < 90


@pytest.mark.parametrize("preset", sorted(adapter.PRESET_MODES))
def test_x35_is_unreachable_the_overhang_and_legacy_kinematics_never_meet(preset: str) -> None:
    config = adapter.build_config_overrides(form(preset, kinematics_overhang_tolerance_deg=5.0))
    kinematics = config.get("kinematics", {})
    assert not ("overhang_tolerance_deg" in kinematics and kinematics.get("legacy_mode") is True)
    if adapter.PRESET_MODES[preset] == "legacy":
        assert "overhang_tolerance_deg" not in kinematics
    else:
        assert "legacy_mode" not in kinematics


# --------------------------------------------------------------------------- #
# B3: 'Run unattended' (decision 24; scope: the decisions the run reaches)
# --------------------------------------------------------------------------- #

def unattended(params: dict, computes=STAGES):
    config = adapter.build_config_overrides(params)
    defaults = adapter.interface_defaults(interface())
    return adapter.unattended_refusal(params, config, defaults, computes=computes)


@sibling
def test_unattended_without_adopt_and_roles_is_refused_with_both_reasons() -> None:
    refusal = unattended(form(batch_yes=True))
    assert refusal["kind"] == "unattended"
    text = refusal["text"]
    assert text.startswith("'Run unattended (--yes)' is refused: the form does not hold what the questions would "
                           "decide")
    assert "'Adopt (unattended runs)' is empty: this run computes stage 03" in text and "(engine rule S3d)" in text
    assert ("'All sets are joints' is not ticked and no 'Declared joint families' or 'Face-surface families' row "
            "is given: this run computes stage 05") in text
    assert text.endswith("Fill them in, or untick 'Run unattended (--yes)' and answer the questions as the engine "
                         "asks them (in LithoCloud's Question tab, or in a console window when Settings runs "
                         "interactive engines there).")                                # V12


@sibling
@pytest.mark.parametrize("values", [
    {"kinematics_all_sets_are_joints": True},
    {"kinematics_declared_joint_families": [{"id": 0, "dip": 75.0, "dip_direction": 180.0, "tolerance_deg": 10.0}]},
    {"kinematics_face_surface_families": [{"id": 0, "dip": 80.0, "dip_direction": 10.0, "tolerance_deg": 10.0}]},
], ids=["all sets are joints", "a joint family", "a face family"])
def test_unattended_passes_with_adopt_and_a_role_decision(values: dict) -> None:
    assert unattended(form(batch_yes=True, adopt="selected_valid", **values)) is None
    refusal = unattended(form(batch_yes=True, **values))                  # the adoption alone is missing
    assert "'Adopt (unattended runs)' is empty" in refusal["text"] and "row is given" not in refusal["text"]


@sibling
def test_unattended_asks_only_for_the_decisions_the_run_reaches() -> None:
    params = form(batch_yes=True)
    assert unattended(params, computes=STAGES[:2]) is None                 # stops at 02: no 03, no 05
    only_03 = unattended(params, computes=STAGES[:4])["text"]              # stops at 04: no roles needed
    assert "Adopt" in only_03 and "row is given" not in only_03
    only_05 = unattended(params, computes=STAGES[4:])["text"]              # 03 reused: no adoption needed
    assert "Adopt" not in only_05 and "row is given" in only_05
    assert unattended(form("legacy_aug2026", batch_yes=True, adopt="selected_valid")) is None   # no role question
    assert unattended(form()) is None                                      # not unattended


@sibling
def test_main_refuses_unattended_before_launch_and_keeps_the_batch_kmeans_check(tmp_path: Path, monkeypatch) -> None:
    code, run_dir, engine = run_main(tmp_path, monkeypatch, form(batch_yes=True))
    assert code == 2 and engine.commands == [] and "Adopt (unattended runs)" in error_text(run_dir)
    kmeans = {tick_field(METHODS, "watson"): False, tick_field(METHODS, "spherical_kmeans"): True}
    with pytest.raises(adapter.AdapterError) as caught:
        adapter.build_config_overrides(form(batch_yes=True, **kmeans))
    assert str(caught.value) == adapter.BATCH_KMEANS_MESSAGE


# --------------------------------------------------------------------------- #
# B4: a LAS / LAZ cloud laspy cannot read
# --------------------------------------------------------------------------- #

def modules(monkeypatch, *present):
    monkeypatch.setattr(adapter, "_module_available", lambda name: name in present)


@sibling
def test_a_las_cloud_without_laspy_is_refused_with_the_engines_words(monkeypatch) -> None:
    modules(monkeypatch)
    for cloud in ("wall.laz", "wall.las", "WALL.LAZ"):
        (refusal,) = adapter.input_refusals(cloud, interface())
        assert refusal["kind"] == "laspy"
        assert "'laspy is not installed; cannot read LAS/LAZ.'" in refusal["text"]
        assert refusal["text"].startswith("The cloud {0} is a LAS/LAZ file".format(cloud))
    assert adapter.input_refusals("wall.txt", interface()) == []


def test_a_laz_cloud_without_a_backend_is_refused(monkeypatch) -> None:
    modules(monkeypatch, "laspy")
    for cloud in ("wall.laz", "D:/clouds/WALL.LaZ"):
        (refusal,) = adapter.input_refusals(cloud, {})
        assert refusal == {"kind": "laz_backend", "text": adapter.LAZ_BACKEND_MESSAGE.format(
            name=Path(cloud).name, other=adapter.LAZ_OTHER)}
        assert refusal["text"].endswith("or laszip, or convert the cloud to .las.")
        (redo,) = adapter.input_refusals(cloud, {}, fresh=False)                  # a redo re-reads its cloud
        assert redo["text"].endswith("or laszip.")
    assert adapter.input_refusals("wall.las", {}) == []
    for backend in adapter.LAZ_BACKENDS:
        modules(monkeypatch, "laspy", backend)
        assert adapter.input_refusals("wall.laz", {}) == []
    assert "neither lazrs nor laszip" in adapter.LAZ_BACKEND_MESSAGE


def test_main_refuses_the_laz_cloud_before_launch(tmp_path: Path, monkeypatch) -> None:
    modules(monkeypatch, "laspy")
    code, run_dir, engine = run_main(tmp_path, monkeypatch, form(), cloud=str(tmp_path / "wall.laz"))
    assert code == 2 and engine.commands == [] and "has no LAZ backend" in error_text(run_dir)


# --------------------------------------------------------------------------- #
# C: the warnings
# --------------------------------------------------------------------------- #

def warnings_for(params: dict, summary, computes=STAGES) -> list:
    config = adapter.build_config_overrides(params)
    return adapter.preflight_warnings(params, config, summary, computes=computes)


def kinds(warnings) -> list:
    return [item["kind"] for item in warnings]


def test_the_las_header_gives_the_bounds_and_the_count(tmp_path: Path) -> None:
    for version in ((1, 2), (1, 4)):
        path = write_las(tmp_path / "wall_{0}{1}.las".format(*version), WALL_LOW, WALL_HIGH, 123456, version)
        summary = adapter.cloud_summary(str(path))
        assert summary == {"low": list(WALL_LOW), "high": list(WALL_HIGH), "points": 123456, "estimated": False,
                           "source": "the LAS header"}
    assert adapter.cloud_summary(str(tmp_path / "missing.las")) is None
    (tmp_path / "bad.laz").write_bytes(b"not a las file")
    assert adapter.cloud_summary(str(tmp_path / "bad.laz")) is None


def test_a_text_cloud_gives_the_bounds_of_its_first_rows_and_an_estimated_count(tmp_path: Path) -> None:
    rows = ["# exported by a scanner", "//Nx,Ny,Nz,X,Y,Z"]
    rows += ["0,0,1,{0:.3f},{1:.3f},{2:.3f}".format(607000 + i % 30, 5047800 + i % 12, -20 + i % 15)
             for i in range(10000)]
    rows += ["0,0,1,1.000,2.000,3.000"] * 2000                            # past the first 10,000 rows
    path = tmp_path / "wall.txt"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    summary = adapter.cloud_summary(str(path))
    assert summary["low"] == [607000.0, 5047800.0, -20.0] and summary["high"] == [607029.0, 5047811.0, -6.0]
    assert summary["estimated"] is True and summary["source"] == "the first 10,000 rows"
    assert abs(summary["points"] - 12000) < 1200          # from the mean size of the rows read: an estimate
    short = tmp_path / "short.txt"
    short.write_text("1 2 3\n4 5 6\n", encoding="utf-8")
    assert adapter.cloud_summary(str(short)) == {"low": [1.0, 2.0, 3.0], "high": [4.0, 5.0, 6.0], "points": 2,
                                                 "estimated": False, "source": "every row"}


def test_c1_a_reference_point_far_from_the_cloud(tmp_path: Path) -> None:
    summary = adapter.cloud_summary(str(write_las(tmp_path / "w.las", WALL_LOW, WALL_HIGH, 50000)))
    (warning,) = warnings_for(form(reference_xyz=[0.0, 0.0, 0.0]), summary)
    assert warning["kind"] == "reference_far"
    text = warning["text"]
    assert text.startswith("Reference point (0, 0, 0) lies ") and "m from the cloud's bounding box (the LAS header), " \
        "more than 10 times the cloud's extent (" in text
    spec = adapter.PREFLIGHT["warnings"]
    assert spec["far_source"] == "configs/README.md:13"
    assert text.endswith('The pipeline\'s configs/README.md:13: "{0}"'.format(spec["far_sentence"]))
    assert spec["far_sentence"].startswith("[0, 0, 0] is the right point for a cloud in its scanner's own frame")
    assert warnings_for(form(), summary) == []                            # near, outside: no warning


def test_c1_a_reference_point_inside_the_box_and_a_near_zero_direction(tmp_path: Path) -> None:
    summary = adapter.cloud_summary(str(write_las(tmp_path / "w.las", WALL_LOW, WALL_HIGH, 50000)))
    (inside,) = warnings_for(form(reference_xyz=INSIDE), summary)
    assert inside == {"kind": "reference_inside", "text": adapter.INSIDE_WARNING.format(
        point="(607755, 5047815, -20)", source="the LAS header")}
    (tiny,) = warnings_for(form(reference_mode="direction", reference_xyz=[1e-9, 0.0, 0.0]), summary)
    assert tiny["kind"] == "direction_near_zero" and "almost the zero vector (length 1e-09)" in tiny["text"]
    assert warnings_for(form(reference_mode="direction", reference_xyz=[0.0, -1.0, 0.3]), summary) == []
    assert warnings_for(form(reference_mode="direction", reference_xyz=[1e-9, 0.0, 0.0]), None)[0]["kind"] == \
        "direction_near_zero"                                             # no cloud needed for a direction


def test_c2_a_big_cloud_past_04_gets_the_memory_note(tmp_path: Path) -> None:
    summary = adapter.cloud_summary(str(write_las(tmp_path / "w.las", WALL_LOW, WALL_HIGH, 6000000)))
    (memory,) = warnings_for(form(), summary)
    assert memory["fix"] == {"label": "Stop after 04_edges", "set": {"to_stage": "04_edges"}}     # V9
    assert memory["text"] == (
        "6,000,000 points. The pipeline documents 40.2 GB at stage 05 for a 9.6 M-point wall and 26.6 GB at "
        "stage 04 for 11.7 M points. About 1 M points: roughly an hour for six stages (operator's experience). "
        "Consider 'Run up to stage' = 04_edges and continuing afterwards.")
    assert warnings_for(form(to_stage="04_edges"), summary, computes=STAGES[:4]) == []
    assert kinds(warnings_for(form(), summary, computes=STAGES[5:])) == ["memory"]     # a redo of 06 on it
    small = adapter.cloud_summary(str(write_las(tmp_path / "s.las", WALL_LOW, WALL_HIGH, 5000000)))
    assert warnings_for(form(), small) == []                              # above 5,000,000 only
    estimated = dict(summary, estimated=True)
    assert warnings_for(form(), estimated)[0]["text"].startswith(
        "About 6,000,000 points (estimated from the file size). The pipeline documents")


def test_c2_the_memory_figures_are_the_pipelines(tmp_path: Path) -> None:
    spec = adapter.PREFLIGHT["warnings"]
    assert spec["memory_source"] == "docs/HOW_TO_RUN.md:440-441"
    assert spec["memory_figures"] == ["40.2 GB", "9.6 M", "26.6 GB", "11.7 M"]
    assert (spec["memory_points"], spec["gmm_points"], spec["far_factor"], spec["text_rows"]) == (
        5000000, 1000000, 10, 10000)


def test_c3_gmm_on_a_big_cloud_and_the_legacy_preset(tmp_path: Path) -> None:
    summary = adapter.cloud_summary(str(write_las(tmp_path / "w.las", WALL_LOW, WALL_HIGH, 2000000)))
    gmm = {tick_field(METHODS, "gmm"): True}
    (warning,) = warnings_for(form(**gmm), summary)
    assert warning == {"kind": "gmm", "text": "'Gaussian mixture (GMM)' is ticked and the cloud has 2,000,000 points: "
                       "GMM fits every K twice, hours on a wall. Consider leaving it out for this cloud.",
                       "fix": {"label": "Untick GMM", "set": {tick_field(METHODS, "gmm"): False}}}     # V9
    assert warnings_for(form(**gmm), summary, computes=STAGES[4:]) == []  # 03 reused: GMM does not run
    assert warnings_for(form(), summary) == []
    small = dict(summary, points=1000000)
    assert warnings_for(form(**gmm), small) == []
    (legacy,) = warnings_for(form("legacy_aug2026"), None)
    assert legacy["kind"] == "legacy_preset"
    assert legacy["text"].startswith("Preset 'Legacy reproduction (Aug 2026)': Reproduces the August 2026 results; "
                                     "not for new analyses.")


def test_the_warnings_are_a_block_before_the_engine_line_and_a_file(tmp_path: Path, monkeypatch, capsys) -> None:
    cloud = write_las(tmp_path / "w.las", WALL_LOW, WALL_HIGH, 6000000)
    modules(monkeypatch, "laspy", "lazrs")
    code, run_dir, engine = run_main(tmp_path, monkeypatch, form(reference_xyz=INSIDE), cloud=str(cloud))
    assert code == 0 and len(engine.commands) == 1
    out = capsys.readouterr().out
    saved = (run_dir / adapter.PREFLIGHT_WARNINGS_NAME).read_text(encoding="utf-8").splitlines()
    assert saved[0] == adapter.WARNINGS_HEADER and saved[-1] == adapter.WARNINGS_FOOTER
    assert [line[:2] for line in saved[1:-1]] == ["* ", "* "]
    assert "lies inside the cloud's bounding box" in saved[1] and saved[2].startswith("* 6,000,000 points.")
    assert out.index(adapter.WARNINGS_HEADER) < out.index("engine: ")
    quiet = tmp_path / "quiet"
    quiet.mkdir()
    code, run_dir, engine = run_main(quiet, monkeypatch, form(), cloud=str(write_las(quiet / "q.las", WALL_LOW,
                                                                                       WALL_HIGH, 1000)))
    assert code == 0 and not (run_dir / adapter.PREFLIGHT_WARNINGS_NAME).exists()


def _far(tmp_path: Path, monkeypatch, *, batch=False):
    """A run whose reference point lies far from its cloud, its stdin a console
    that fails the test if anything asks."""
    cloud = write_las(tmp_path / "w.las", WALL_LOW, WALL_HIGH, 50000)
    modules(monkeypatch, "laspy", "lazrs")
    monkeypatch.setattr("builtins.input", lambda prompt: pytest.fail("asked: " + prompt))
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    values = {"batch_yes": True, "adopt": "selected_valid", "kinematics_all_sets_are_joints": True} if batch else {}
    return run_main(tmp_path, monkeypatch, form(reference_xyz=[0.0, 0.0, 0.0], **values), cloud=str(cloud))


@pytest.mark.parametrize("batch", [False, True], ids=["interactive", "unattended"])
def test_the_far_reference_no_longer_asks_on_the_console(tmp_path: Path, monkeypatch, capsys, batch: bool) -> None:
    """Session V9 item 3: the console question 'Continue anyway? [y/N]' is
    gone - the studio's pre-flight dialog asks before the job starts; the
    warning is still printed as a block and kept in preflight_warnings.txt."""
    code, run_dir, engine = _far(tmp_path, monkeypatch, batch=batch)
    assert code == 0 and len(engine.commands) == 1
    saved = (run_dir / adapter.PREFLIGHT_WARNINGS_NAME).read_text(encoding="utf-8")
    assert "Reference point (0, 0, 0) lies " in saved
    out = capsys.readouterr().out
    assert out.index(adapter.WARNINGS_HEADER) < out.index("engine: ") and "Continue anyway" not in out
    assert not (run_dir / adapter.CANCELLED_NAME).exists()
    for name in ("FAR_QUESTION", "FAR_CANCELLED", "ask_continue", "_stdin_is_terminal"):
        assert not hasattr(adapter, name), name
    assert "Continue anyway" not in (ENGINE_DIR / "adapter.py").read_text(encoding="utf-8")
    from lithocloud.core import load_manifest
    assert all("Continue anyway" not in action.description for action in load_manifest(ENGINE_DIR).actions)


def test_no_other_warning_asks(tmp_path: Path, monkeypatch) -> None:
    cloud = write_las(tmp_path / "w.las", WALL_LOW, WALL_HIGH, 6000000)
    modules(monkeypatch, "laspy", "lazrs")
    monkeypatch.setattr("builtins.input", lambda prompt: pytest.fail("asked: " + prompt))
    params = form("legacy_aug2026", reference_mode="reference_point", reference_xyz=INSIDE)
    code, run_dir, engine = run_main(tmp_path, monkeypatch, params, cloud=str(cloud))
    saved = (run_dir / adapter.PREFLIGHT_WARNINGS_NAME).read_text(encoding="utf-8")
    assert "inside the cloud's bounding box" in saved and "6,000,000 points" in saved and "Preset 'Legacy" in saved
    assert code == 0 and len(engine.commands) == 1


# --------------------------------------------------------------------------- #
# D1: no bytecode in the pipeline folder; D2: warnings stay in a failure text
# --------------------------------------------------------------------------- #

def test_the_engine_writes_no_bytecode_into_the_pipeline_folder(tmp_path: Path, monkeypatch) -> None:
    """A real child, started as the engine is (run_engine, cwd = the pipeline
    root), imports a module of a package there: no __pycache__ appears."""
    pipeline = tmp_path / "pipeline"
    (pipeline / "pkg").mkdir(parents=True)
    (pipeline / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (pipeline / "pkg" / "helper.py").write_text("VALUE = 1\n", encoding="utf-8")
    (pipeline / "pkg" / "main.py").write_text("from pkg import helper\nprint(helper.VALUE)\n", encoding="utf-8")
    monkeypatch.setattr(adapter, "GEOHAZARD_REPO", pipeline)
    monkeypatch.delenv("PYTHONDONTWRITEBYTECODE", raising=False)
    assert adapter.LAUNCH["environment"]["PYTHONDONTWRITEBYTECODE"] == "1"
    code, lines, interrupted = adapter.run_engine([sys.executable, "-m", "pkg.main"], merge_output=True)
    assert code == 0 and lines == ["1"]
    assert list(pipeline.rglob("__pycache__")) == [] and list(pipeline.rglob("*.pyc")) == []


def test_a_warning_line_before_a_refusal_stays_in_the_failure_text() -> None:
    """Decision of 2026-11-23: no filtering of warnings - every non-progress
    stderr line is kept."""
    outcome, text = adapter.engine_outcome(1, [
        "C:\\x.py:3: UserWarning: something", "[progress] 03 | elapsed 00:01", "the engine refused: reason"])
    assert outcome == "refused"
    assert text == "C:\\x.py:3: UserWarning: something\nthe engine refused: reason"


def test_min_k_stays_never_written_under_legacy() -> None:
    config = adapter.build_config_overrides(form("legacy_aug2026", joint_sets_k_min=3))
    assert "k_min" not in config.get("joint_sets", {})


# --------------------------------------------------------------------------- #
# V3 review round 1: the confirmed findings
# --------------------------------------------------------------------------- #


@sibling
def test_b4_asks_only_when_the_engine_reads_the_cloud(tmp_path: Path, monkeypatch) -> None:
    """Only 01_ingest reads the cloud with laspy (EI environment.notes[4]): a
    continuation that reuses 01 is not refused; one that computes 01 is - since
    V6 (follow-up c) only a continuation of a run whose 01 never completed: an
    explicit 'Redo from' 01_ingest is refused before, as a new run."""
    modules(monkeypatch, "laspy")
    earlier = form(to_stage="04_edges")
    previous = previous_studio_run(tmp_path / "earlier", earlier, done=STAGES[:4], cloud=r"D:\clouds\wall.laz")
    unfinished = previous_studio_run(tmp_path / "unfinished", earlier, done=(), cloud=r"D:\clouds\wall.laz")
    (unfinished / "01_ingest").mkdir()               # a failed 01 leaves its folder without _DONE.json (EI outputs.rules[15])
    pin_interface(monkeypatch, tmp_path)
    engine = fake_engine(monkeypatch)

    def redo(name: str, continued: Path, **values):
        params = preset_params("audited", "redo_stage", **{"reference_xyz": REFERENCE, **values})
        (tmp_path / "params.json").write_text(json.dumps(params), encoding="utf-8")
        run_dir = tmp_path / name
        run_dir.mkdir()
        code = adapter.main(["redo_stage", "--params", str(tmp_path / "params.json"), "--out", str(run_dir),
                             "--cloud=", "--previous=" + str(continued / "resolved_run.json")])
        return code, run_dir

    code, run_dir = redo("continue", previous)                              # Same, Auto: 05-06 only
    assert code == 0 and len(engine.commands) == 1
    code, run_dir = redo("from_01", previous, redo="01_ingest")
    assert code == 2 and len(engine.commands) == 1
    assert error_text(run_dir) == "ERROR: " + adapter.REDO_FROM_INGEST_MESSAGE + "\n"
    code, run_dir = redo("computes_01", unfinished)                         # Auto: 01 is still to compute
    assert code == 2 and len(engine.commands) == 1
    assert error_text(run_dir).startswith("ERROR: The cloud wall.laz is a .laz file") and \
        error_text(run_dir).rstrip().endswith("or laszip.")


@sibling
@pytest.mark.parametrize("adopt,values", [
    ('{"method": "gmm", "k": 2}', {}),                                      # a typo: the loader's shape error
    ('{"K": 3, "criterion": "silhouette_axial"}', {"joint_sets_k_mode": "fixed", "joint_sets_fixed_k": 2}),
    ('{"K": 3, "note": 1}', {tick_field(METHODS, "gmm"): True, "joint_sets_downstream_source": "gmm"}),
    ('{"method": "watson", "K": 0}', {}),
], ids=["method-k typo", "K with criterion", "K with an extra key", "K zero"])
def test_an_adopt_shape_the_loader_refuses_cites_no_adopt_rule(adopt: str, values: dict) -> None:
    config = adapter.build_config_overrides(form(adopt=adopt, **values))
    assert adapter.adopt_form(config["joint_sets"]["adopt"]) is None
    assert adapter.config_refusals(config, adapter.interface_defaults(interface()), computes=STAGES) == []


def test_the_adopt_forms_are_the_loaders() -> None:
    assert adapter.adopt_form("selected_valid") == adapter.adopt_form({"K": 3}) == "watson"
    assert adapter.adopt_form({"method": "gmm", "K": 2}) == "method_k"
    assert adapter.adopt_form({"method": "watson", "criterion": "silhouette_axial"}) == "method_criterion"
    for shape in ({"K": True}, {"K": 2.0}, {"method": "nope", "K": 2}, {"method": "gmm", "criterion": "nope"},
                  {"method": "gmm", "K": 2, "criterion": "silhouette_axial"}, "other", None, []):
        assert adapter.adopt_form(shape) is None, shape


def test_a_text_header_without_x_y_z_gives_no_bounds_but_the_count(tmp_path: Path) -> None:
    """The engine maps easting / northing / elevation through its synonym
    list, which EI does not give: no bounds, no reference warning, a count."""
    rows = ["time easting northing elevation"] + [
        "{0} {1} {2} {3}".format(300000 + i, 607740 + i % 30, 5047810 + i % 12, -30 + i % 15) for i in range(500)]
    path = tmp_path / "wall.txt"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    summary = adapter.cloud_summary(str(path))
    assert summary["low"] is None and summary["high"] is None and summary["points"] == 500
    assert warnings_for(form(reference_xyz=[0.0, 0.0, 0.0]), summary) == []
    labelled = tmp_path / "labelled.txt"
    labelled.write_text("Point,Easting,Northing,Elevation\n" + "".join(
        "P{0},607740.0,5047810.0,-30.0\n".format(i) for i in range(300)), encoding="utf-8")
    assert adapter.cloud_summary(str(labelled))["points"] == 300                # counted, not parsed


def test_a_cloudcompare_header_is_never_a_comment_and_lone_cr_ends_a_line(tmp_path: Path) -> None:
    rows = ["//Nx,Ny,Nz,X,Y,Z"] + ["0,0,1,{0},{1},{2}".format(607740 + i % 30, 5047810, -20) for i in range(50)]
    path = tmp_path / "cc.txt"
    path.write_bytes(("\r".join(rows) + "\r").encode("utf-8"))              # CR-only line ends
    summary = adapter.cloud_summary(str(path), ["#", "//"])                 # '//' among the comment prefixes
    assert summary["points"] == 50 and summary["low"] == [607740.0, 5047810.0, -20.0]
    assert summary["high"] == [607769.0, 5047810.0, -20.0] and summary["estimated"] is False


def test_rows_that_never_parse_stop_the_reading(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(adapter, "TEXT_EXTRA_LINES", 100)
    path = tmp_path / "odd.txt"
    path.write_text("1 2 3\n" + "x y z\n" * 5000, encoding="utf-8")         # one row, then lines that never parse
    summary = adapter.cloud_summary(str(path))
    assert summary["points"] >= 1 and summary["estimated"] is True
    assert adapter.cloud_summary(str(tmp_path / "nothing.txt")) is None


# --------------------------------------------------------------------------- #
# V3 review round 2: one delimiter per file, as the engine splits
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("header,separator", [
    ("Point ID;X;Y;Z;Intensity", ";"), ("GPS Time,X,Y,Z,Scan Angle", ","), ("Point Source ID\tX\tY\tZ\tR", "\t"),
], ids=["semicolon", "comma", "tab"])
def test_a_column_name_with_a_space_keeps_the_engines_columns(tmp_path: Path, header: str, separator: str) -> None:
    rows = [header] + [separator.join(["{0}".format(i), "{0:.2f}".format(607740 + i % 30), "5047810.00", "-30.00", "55"])
                       for i in range(400)]
    path = tmp_path / "wall.txt"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    summary = adapter.cloud_summary(str(path))
    assert summary["low"] == [607740.0, 5047810.0, -30.0] and summary["high"] == [607769.0, 5047810.0, -30.0]
    assert summary["points"] == 400


def test_a_name_holding_a_lone_x_word_does_not_hide_the_coordinates(tmp_path: Path) -> None:
    path = tmp_path / "wall.txt"
    path.write_text("X,Y,Z,Normal x,Normal y,Normal z\n" + "".join(
        "{0},5047810,-30,0,0,1\n".format(607740 + i) for i in range(10)), encoding="utf-8")
    summary = adapter.cloud_summary(str(path))
    assert summary["low"] == [607740.0, 5047810.0, -30.0] and summary["high"] == [607749.0, 5047810.0, -30.0]


# --------------------------------------------------------------------------- #
# V3 review round 3: split before stripping; the delimiter from the data
# --------------------------------------------------------------------------- #


def _bounds(tmp_path: Path, text: str):
    path = tmp_path / "wall.txt"
    path.write_text(text, encoding="utf-8")
    summary = adapter.cloud_summary(str(path))
    return None if summary is None else (summary["low"], summary["high"], summary["points"])


def test_a_leading_empty_tab_field_keeps_its_column(tmp_path: Path) -> None:
    """pandas to_csv(sep='\t') with its index: header '\tX\tY\tZ'."""
    rows = "\tX\tY\tZ\n" + "".join("{0}\t{1}.000\t5047810.000\t-30.000\n".format(i, 607740 + i % 30) for i in range(60))
    assert _bounds(tmp_path, rows) == ([607740.0, 5047810.0, -30.0], [607769.0, 5047810.0, -30.0], 60)
    labelled = "Label\tX\tY\tZ\tI\n" + "".join("\t{0}.0\t8.0\t7.0\t5\n".format(9 + i) for i in range(5))
    assert _bounds(tmp_path, labelled) == ([9.0, 8.0, 7.0], [13.0, 8.0, 7.0], 5)


@pytest.mark.parametrize("header,row", [
    ("//X Y Z Dip,_deg", "{0} 5047810 -30 12"),          # a comma inside a name, space-delimited data
    ("X\tY\tZ\tDip, deg", "{0}\t5047810\t-30\t12"),
    ("X;Y;Z;Dip, deg", "{0};5047810;-30;12"),
    ("X\tY\tZ", "{0} 5047810 -30"),                       # a tab header over space-delimited rows
    ("X, Y, Z", "{0} 5047810 -30"),
], ids=["space+comma name", "tab+comma name", "semicolon+comma name", "tab header", "comma header"])
def test_the_delimiter_is_chosen_on_the_data_as_the_engine_does(tmp_path: Path, header: str, row: str) -> None:
    text = header + "\n" + "".join(row.format(607740 + i) + "\n" for i in range(20))
    assert _bounds(tmp_path, text) == ([607740.0, 5047810.0, -30.0], [607759.0, 5047810.0, -30.0], 20)


# --------------------------------------------------------------------------- #
# V3 review round 4: the engine's sniff on the first lines
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("text", [
    "//X;Y;Z;R\n20\n" + "".join("{0};5047810;-30;0\n".format(607740 + i) for i in range(20)),   # CloudCompare count line
    "//X Y Z R\n20\n" + "".join("{0} 5047810 -30 0\n".format(607740 + i) for i in range(20)),
    "X,Y,Z,R\nunits: metres\n" + "".join("{0},5047810,-30,0\n".format(607740 + i) for i in range(20)),
], ids=["semicolon count line", "space count line", "a description line"])
def test_one_odd_line_after_the_header_does_not_decide_the_delimiter(tmp_path: Path, text: str) -> None:
    low, high, points = _bounds(tmp_path, text)
    assert low == [607740.0, 5047810.0, -30.0] and high == [607759.0, 5047810.0, -30.0]


def test_a_headerless_first_row_with_an_empty_field_is_data(tmp_path: Path) -> None:
    text = "607000.5,,-31\n" + "".join("{0},5047810,-30\n".format(607740 + i) for i in range(20))
    low, high, points = _bounds(tmp_path, text)
    assert low == [607740.0, 5047810.0, -30.0] and points == 20         # the row with no Y is not a point


def test_a_comment_prefix_ending_in_a_blank_is_read_as_the_engine_reads_it(tmp_path: Path) -> None:
    path = tmp_path / "wall.txt"
    path.write_text("# \nX Y Z\n" + "".join("{0} 5047810 -30\n".format(607740 + i) for i in range(20)),
                    encoding="utf-8")
    summary = adapter.cloud_summary(str(path), ["# "])
    assert summary["low"] == [607740.0, 5047810.0, -30.0] and summary["points"] == 20


@sibling
@pytest.mark.parametrize("text", [
    "//X;Y;Z;R\n20\n" + "".join("{0};5047810;-30;0\n".format(607740 + i) for i in range(30)),
    "\tX\tY\tZ\n" + "".join("{0}\t{1}\t5047810\t-30\n".format(i, 607740 + i) for i in range(30)),
    "X,Y,Z,Normal x\n" + "".join("{0},5047810,-30,0\n".format(607740 + i) for i in range(30)),
    "607000.5,,-31\n" + "".join("{0},5047810,-30\n".format(607740 + i) for i in range(30)),
    "Point ID;X;Y;Z\n" + "".join("{0};{1};5047810;-30\n".format(i, 607740 + i) for i in range(30)),
], ids=["count line", "pandas tab index", "normal x", "empty first field", "point id"])
def test_the_delimiter_and_the_header_are_the_engines_own(tmp_path: Path, text: str) -> None:
    """The engine's sniff_text on the same file (imported read-only, no bytecode)."""
    path = tmp_path / "wall.txt"
    path.write_text(text, encoding="utf-8")
    config_module = _pipeline_config_module()               # puts nothing in the sibling (bytecode guarded)
    import importlib
    keep = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(PIPELINE_DIR))
    try:
        ingest = importlib.import_module("geohazard_pipeline.s0_ingest")
    finally:
        sys.path.remove(str(PIPELINE_DIR))
        sys.dont_write_bytecode = keep
    assert config_module is not None
    delimiter, has_header, _headers, _skip = ingest.sniff_text(str(path), 50, ("#",))
    lines = [line for line in text.splitlines() if line.strip()][:50]
    assert adapter._sniff(lines) == (delimiter, has_header)


# --------------------------------------------------------------------------- #
# V3 review round 5: the engine's row width, '#' cut and decoding
# --------------------------------------------------------------------------- #


def test_a_row_of_another_width_is_left_out_as_the_engine_drops_it(tmp_path: Path) -> None:
    text = "X Y Z Intensity\n0 0 0\n" + "".join("{0} 5047810 -30 0\n".format(607740 + i) for i in range(20))
    low, high, points = _bounds(tmp_path, text)
    assert low == [607740.0, 5047810.0, -30.0] and high == [607759.0, 5047810.0, -30.0] and points == 20
    text = "X,Y,Z\n" + "".join("{0},5047810,-30\n".format(607740 + i) for i in range(20)) + "1e7,1e7,1e7,1,2\n"
    assert _bounds(tmp_path, text)[1] == [607759.0, 5047810.0, -30.0]


def test_values_are_cut_at_a_hash_as_the_engine_reads_them(tmp_path: Path) -> None:
    text = "X\tY\tZ\n" + "".join("{0}\t5047810\t-30#{1}\n".format(607740 + i, i) for i in range(20))
    assert _bounds(tmp_path, text) == ([607740.0, 5047810.0, -30.0], [607759.0, 5047810.0, -30.0], 20)


def test_the_cloud_is_decoded_as_the_engine_decodes_it(tmp_path: Path, monkeypatch) -> None:
    """open() without an encoding: the locale's (cp1252 in the studio's
    Windows environment), where byte 0xA0 is a no-break space - whitespace."""
    monkeypatch.setattr(adapter.locale, "getpreferredencoding", lambda do_setlocale=True: "cp1252")
    path = tmp_path / "wall.txt"
    path.write_bytes(b"X\xa0Y\xa0Z\n" + b"".join("{0}\xa05047810\xa0-30\n".format(607740 + i).encode("cp1252")
                                                 for i in range(20)))
    summary = adapter.cloud_summary(str(path))
    assert summary["low"] == [607740.0, 5047810.0, -30.0] and summary["points"] == 20
