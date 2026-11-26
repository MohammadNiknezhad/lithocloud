"""geohazard plug - S1: the orientation reference rule (engine stage rules S2 and S7g).

Split out of tests/test_geohazard_adapter.py in session V1 (2026-11-22); the shared
helpers live in tests/geohazard_support.py.

The rule itself is unchanged in V1. What changed is where the names come from:
the form fields are read through the generated table (form_table.json), the
stages are the table's copy of the engine's own list, and the form has three
presets - 'working_set' is a default-mode preset and must behave as 'audited'.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from geohazard_support import *  # noqa: F401,F403  (the shared names; see its __all__)
from geohazard_support import adapter


# --------------------------------------------------------------------------- #
# S1 (2026-11-21): the reference rule mirrors the engine (stage rules S2, S7g)
# --------------------------------------------------------------------------- #
#
# ../geohazard-pipeline at 53e43ff, docs/engine_interface.json (the @sibling
# tests at the end of this file read the texts from the file itself):
#   config.stage_rules, id S2:  orientation.reference null stops 03 when the
#       pipeline decides the normal signs (computed normals, or
#       facets.input_normal_orientation 'pipeline');
#   config.stage_rules, id S7g: when 03 could not verify the outward orientation
#       of the normals, 05 stops unless orientation.allow_unverified_outward is true;
#   configs/README.md: supplied normals under 'preserve' keep their signs,
#       recorded as unverified, and stage 05 stops.

S2_MESSAGE = ("Fill the reference point (E N Z of the scanner or UAV position, on the free side of the "
              "face). The engine cannot orient computed normals without it.")
S7G_MESSAGE = ("Without a reference point the engine keeps your normals but records them as unverified, "
               "and stage 05 stops (engine rule S7g). Give a reference point or direction, or stop at "
               "04_edges, or tick 'Allow unverified outward' (convex / concave classification is then "
               "not available).")

#: the engine keys the rule reads
P_REFERENCE = "orientation.reference"
P_WAIVER = "orientation.allow_unverified_outward"
P_OWN_NORMALS = "facets.use_input_normals"
P_POLICY = "facets.input_normal_orientation"

#: this file's name for a setting -> its form field, through the generated table
FIELDS = {
    "mode": adapter._entry(P_REFERENCE)["fields"]["mode"],
    "xyz": adapter._entry(P_REFERENCE)["fields"]["xyz"],
    "own_normals": field_of(P_OWN_NORMALS),
    "policy": field_of(P_POLICY),
    "waiver": field_of(P_WAIVER),
    "to": adapter.option_field("to"),
    "redo": adapter.option_field("redo"),
}

#: the cloud's own normals: kept as they are / handed to the engine to re-orient
OWN_NORMALS = {"own_normals": True, "policy": "preserve"}
REORIENTED = {"own_normals": True, "policy": "pipeline"}

#: the engine's stages (the table's copy of its list), split where rule S7g bites
STAGES = adapter.STAGES
STAGES_TO_04 = STAGES[: STAGES.index("04_edges") + 1]
STAGES_PAST_04 = STAGES[STAGES.index("04_edges") + 1:]
#: V3, decision 23: a run that stops before 03 reads no reference / from 03 on
STAGES_BEFORE_03 = STAGES[: STAGES.index("03_facets")]
STAGES_03_TO_04 = STAGES[STAGES.index("03_facets"): STAGES.index("04_edges") + 1]
#: a redo from one of these computes stage 03 again / reuses the previous run's
REDO_TO_03 = STAGES[: STAGES.index("03_facets") + 1]
REDO_FROM_04 = STAGES[STAGES.index("04_edges"):]

#: the form's presets. S1 knew two; V1 added 'working_set', a default-mode
#: preset: the rule treats it exactly as 'audited'.
DEFAULT_MODE_PRESETS = ("audited", "working_set")
LEGACY_PRESET = "legacy_aug2026"
PRESETS = DEFAULT_MODE_PRESETS + (LEGACY_PRESET,)
default_mode_presets = pytest.mark.parametrize("preset", DEFAULT_MODE_PRESETS)


def form(preset: str, action: str = "run", **settings) -> dict:
    """What the shell sends for *preset* with *settings* changed. The settings
    carry this file's names (FIELDS)."""
    return preset_params(preset, action, **{FIELDS[name]: value for name, value in settings.items()})


def written(config: dict, path: str):
    """The value a built config holds at 'section.key', or the string 'omitted'."""
    section, _dot, key = path.rpartition(".")
    return config.get(section, {}).get(key, "omitted")


def reference_of(params: dict):
    """The orientation.reference the adapter writes, or the string 'omitted'."""
    return written(adapter.build_config_overrides(params), P_REFERENCE)


def refusal(params: dict) -> str:
    with pytest.raises(adapter.AdapterError) as raised:
        adapter.build_config_overrides(params)
    return str(raised.value)


# -- the names this file relies on ------------------------------------------------ #

def test_every_preset_of_the_form_is_checked_here() -> None:
    assert adapter.PRESET_MODES == {**dict.fromkeys(DEFAULT_MODE_PRESETS, "default"), LEGACY_PRESET: "legacy"}
    assert set(json.loads(PRESETS_FILE.read_text(encoding="utf-8"))["presets"]) == set(PRESETS)


@pytest.mark.parametrize("action", ["run", "redo_stage"])
def test_working_set_starts_as_audited(action: str) -> None:
    """Every setting the rule reads has the same value under both default-mode presets."""
    audited, working = form("audited", action), form("working_set", action)
    for name, field in FIELDS.items():
        assert working.get(field) == audited.get(field), name
    assert audited[FIELDS["xyz"]] is None and audited[FIELDS["own_normals"]] is False
    assert audited[FIELDS["waiver"]] is False and audited[FIELDS["to"]] == STAGES[-1]


@pytest.mark.parametrize("action", ["run", "redo_stage"])
def test_the_reference_is_a_point_a_direction_or_legacy_up(action: str) -> None:
    assert adapter.REFERENCE_MODES == ("reference_point", "direction")
    assert adapter.REFERENCE_TOKENS == ("legacy_up",) and adapter.LEGACY_UP == "legacy_up"
    spec = spec_for(action)
    mode, xyz = spec.field(FIELDS["mode"]), spec.field(FIELDS["xyz"])
    assert mode.choices == adapter.REFERENCE_MODES + adapter.REFERENCE_TOKENS
    assert mode.default == "reference_point"
    assert xyz.default is None                                  # must be filled by the operator
    assert (xyz.type, xyz.labels, xyz.browse) == ("number_tuple", ("E / dx", "N / dy", "Z / dz"), True)   # V9
    # the three numbers are asked for a point or a direction only
    assert (xyz.visible_when.field, xyz.visible_when.values) == (mode.key, adapter.REFERENCE_MODES)


def test_the_two_reference_messages_are_the_briefs_words() -> None:
    assert adapter.EMPTY_REFERENCE_MESSAGE == S2_MESSAGE
    assert adapter.UNVERIFIED_REFERENCE_MESSAGE == S7G_MESSAGE


@pytest.mark.parametrize("action", ["run", "redo_stage"])
def test_the_s7g_message_names_a_box_and_a_stage_of_the_form(action: str) -> None:
    spec = spec_for(action)
    waiver = spec.field(FIELDS["waiver"])
    assert "tick '{0}'".format(waiver.label) in S7G_MESSAGE
    assert "'{0}'".format(waiver.label) in adapter.UNVERIFIED_REFERENCE_NOTE
    assert waiver.type == "bool" and waiver.visible_when is None        # shown under every preset
    assert "stop at " + STAGES_TO_04[-1] in S7G_MESSAGE
    assert STAGES_TO_04[-1] in spec.field(FIELDS["to"]).choices


@pytest.mark.parametrize("action", ["run", "redo_stage"])
def test_the_reference_help_says_when_it_is_not_required(action: str) -> None:
    """S1 (engine rules S2 / S7g): the field's help carries the rule. The label
    keeps its no-break spaces ("(E N Z)" stays on one line, G3b) and the
    28-character limit."""
    spec = spec_for(action)
    field = spec.field(FIELDS["xyz"])
    assert field.label == "Reference point (E\u00a0N\u00a0Z)" and len(field.label) <= 28
    # V1: one clause per branch of reference_decision, in its order, each tested
    # below by behaviour: a redo from 04 on reuses stage 03 (first, under every
    # preset); then Legacy refuses an empty reference whatever the normals; then
    # S2 (computed normals / 'pipeline') refuses it; 'preserve' passes up to 04
    # and past it only with the waiver (S7g). The S1 wording ("Not required when
    # you use the cloud's own normals and stop at 04_edges; needed for stage
    # 05.") and the older "Required unless the cloud has verified normals."
    # contradicted the 'pipeline' and Legacy branches.
    clauses = [
        # V3: a continuation that reuses 03 (with or without --redo), then decision 23
        "A continued run that reuses stage 03 (a redo from 04_edges on, or continuing past a completed 03) "
        "never reads it, nor does a run that stops before 03_facets.",
        "Otherwise it is always required under the Legacy preset.",
        "Under the other presets it is required when the engine orients the normals (computed normals, "
        "or the cloud's normals with orientation 'pipeline');",
        "with the cloud's own normals kept ('preserve') it may stay empty up to 04_edges, and past "
        "04_edges only with '{0}' ticked.".format(spec.field(FIELDS["waiver"]).label),
    ]
    # V2 item 0b: behind the decided lead sentence
    clauses.insert(0, "Three numbers: E N Z of a point in the open air in front of the face (or dx dy dz for a "
                      "direction), in the cloud's own coordinates.")
    positions = [field.help.find(clause) for clause in clauses]
    assert -1 not in positions and positions == sorted(positions), positions
    assert positions[0] == 0
    assert "verified normals" not in field.help
    assert {"preserve", "pipeline"} == set(spec.field(FIELDS["policy"]).choices)
    assert "04_edges" in STAGES


# -- B1: the run action, the default-mode presets ---------------------------------- #

@pytest.mark.parametrize("preset", PRESETS)
@pytest.mark.parametrize("mode", adapter.REFERENCE_MODES)
def test_a_filled_reference_is_written_as_before(preset: str, mode: str) -> None:
    """Under every preset, whoever orients the normals."""
    for normals in ({}, OWN_NORMALS):
        params = form(preset, mode=mode, xyz=[0.3, -0.5, 0.8], **normals)
        assert reference_of(params) == {mode: [0.3, -0.5, 0.8]}
        assert adapter.reference_decision(params) == (adapter.REFERENCE_GIVEN, {mode: [0.3, -0.5, 0.8]})


@default_mode_presets
@pytest.mark.parametrize("to_stage", STAGES_03_TO_04 + STAGES_PAST_04)
@pytest.mark.parametrize("waiver", [False, True])
def test_an_empty_reference_is_refused_when_the_engine_computes_the_normals(
        preset: str, to_stage: str, waiver: bool) -> None:
    """Engine rule S2. Neither stopping at 03 or 04 nor the outward waiver
    helps: the engine has nothing to orient the computed normals with."""
    params = form(preset, to=to_stage, waiver=waiver)
    assert params[FIELDS["xyz"]] is None and params[FIELDS["own_normals"]] is False
    assert refusal(params) == S2_MESSAGE


@default_mode_presets
@pytest.mark.parametrize("to_stage", STAGES_03_TO_04 + STAGES_PAST_04)
def test_an_empty_reference_is_refused_when_the_engine_reorients_the_clouds_normals(
        preset: str, to_stage: str) -> None:
    """Engine rule S2, second case: facets.input_normal_orientation 'pipeline'."""
    params = form(preset, to=to_stage, waiver=True, **REORIENTED)
    assert refusal(params) == S2_MESSAGE


@pytest.mark.parametrize("preset", PRESETS)
@pytest.mark.parametrize("to_stage", STAGES_BEFORE_03)
@pytest.mark.parametrize("mode", adapter.REFERENCE_MODES)
def test_decision_23_a_run_that_stops_before_03_needs_no_reference(preset: str, to_stage: str, mode: str) -> None:
    """V3 item B2: no stage before 03 reads the reference - under every preset,
    whoever orients the normals, waiver or not; it is left out (the engine's
    null) and said once in the log."""
    for normals in ({}, OWN_NORMALS, REORIENTED):
        for waiver in (False, True):
            params = form(preset, to=to_stage, mode=mode, waiver=waiver, **normals)
            assert params[FIELDS["xyz"]] is None
            assert reference_of(params) == "omitted"
            assert adapter.reference_decision(params) == (adapter.REFERENCE_NOT_READ, None)
    assert "decision 23" in adapter.REFERENCE_NOT_READ_NOTE and "03_facets" in adapter.REFERENCE_NOT_READ_NOTE


@default_mode_presets
@pytest.mark.parametrize("to_stage", STAGES_03_TO_04)
@pytest.mark.parametrize("mode", adapter.REFERENCE_MODES)
def test_an_empty_reference_is_allowed_with_the_clouds_normals_up_to_04(
        preset: str, to_stage: str, mode: str) -> None:
    params = form(preset, to=to_stage, mode=mode, **OWN_NORMALS)
    config = adapter.build_config_overrides(params)
    assert written(config, P_REFERENCE) == "omitted"            # omitted: the engine's default null
    assert written(config, P_OWN_NORMALS) is True
    assert written(config, P_POLICY) == "preserve"
    assert written(config, P_WAIVER) is False                   # no waiver needed up to 04
    assert adapter.reference_decision(params) == (adapter.REFERENCE_UNVERIFIED, None)


@default_mode_presets
@pytest.mark.parametrize("to_stage", STAGES_PAST_04)
def test_past_04_the_clouds_normals_need_a_reference_or_the_waiver(preset: str, to_stage: str) -> None:
    """Engine rule S7g: 05 stops on an unverified outward orientation."""
    params = form(preset, to=to_stage, **OWN_NORMALS)
    assert refusal(params) == S7G_MESSAGE

    waived = form(preset, to=to_stage, waiver=True, **OWN_NORMALS)
    config = adapter.build_config_overrides(waived)
    assert written(config, P_REFERENCE) == "omitted"
    assert written(config, P_WAIVER) is True
    assert adapter.reference_decision(waived) == (adapter.REFERENCE_UNVERIFIED, None)

    given = form(preset, to=to_stage, xyz=REFERENCE, **OWN_NORMALS)
    assert reference_of(given) == {"reference_point": [607760.0, 5047840.0, -10.0]}


def test_the_legacy_preset_is_unchanged() -> None:
    """legacy_up needs no reference (G3b); a Legacy run with a point or
    direction form still needs it, whatever the normals."""
    legacy_up = form(LEGACY_PRESET, xyz=None)
    assert legacy_up[FIELDS["mode"]] == "legacy_up"             # the preset's own choice
    assert reference_of(legacy_up) == "legacy_up"
    for mode in adapter.REFERENCE_MODES:
        for normals in ({}, OWN_NORMALS):
            empty = form(LEGACY_PRESET, mode=mode, xyz=None, to="04_edges", **normals)
            assert refusal(empty) == S2_MESSAGE


@default_mode_presets
def test_a_malformed_reference_is_still_refused(preset: str) -> None:
    assert "expected 3 numbers or null" in refusal(form(preset, xyz=[1.0, 2.0], **OWN_NORMALS))
    assert "fill all 3 boxes or none" in refusal(form(preset, xyz=[1.0, None, 2.0], **OWN_NORMALS))
    assert "zero vector" in refusal(form(preset, mode="direction", xyz=[0, 0, 0], **OWN_NORMALS))
    assert FIELDS["mode"] + ": expected one of" in refusal(form(preset, mode="upward", **OWN_NORMALS))


# -- B2: redo_stage -------------------------------------------------------------- #

@pytest.mark.parametrize("redo", REDO_FROM_04)
@pytest.mark.parametrize("preset", PRESETS)
def test_a_redo_from_04_or_later_never_needs_the_reference(redo: str, preset: str) -> None:
    """Stage 03 is reused and its record decides: an empty reference is left
    out, whoever orients the normals and wherever the run stops."""
    mode = {"mode": "reference_point"}                          # (Legacy defaults to legacy_up)
    for normals in ({}, OWN_NORMALS, REORIENTED):
        params = form(preset, "redo_stage", redo=redo, to="06_hazard", **mode, **normals)
        assert params[FIELDS["xyz"]] is None
        assert reference_of(params) == "omitted"
        assert adapter.reference_decision(params) == (adapter.REFERENCE_REUSED, None)
    filled = form(preset, "redo_stage", redo=redo, xyz=REFERENCE, **mode)
    assert reference_of(filled) == {"reference_point": [607760.0, 5047840.0, -10.0]}   # given: still sent


@default_mode_presets
@pytest.mark.parametrize("redo", REDO_TO_03)
def test_a_redo_from_03_or_earlier_follows_the_run_rule(preset: str, redo: str) -> None:
    def redo_form(**settings) -> dict:
        return form(preset, "redo_stage", redo=redo, **settings)

    assert refusal(redo_form(to="06_hazard")) == S2_MESSAGE                            # computed normals
    assert refusal(redo_form(to="04_edges")) == S2_MESSAGE
    assert reference_of(redo_form(to="04_edges", **OWN_NORMALS)) == "omitted"          # kept normals, stops at 04
    assert refusal(redo_form(to="06_hazard", **OWN_NORMALS)) == S7G_MESSAGE            # ... but not past it
    assert reference_of(redo_form(to="06_hazard", waiver=True, **OWN_NORMALS)) == "omitted"   # ... unless waived
    assert reference_of(redo_form(to="06_hazard", xyz=REFERENCE)) == {
        "reference_point": [607760.0, 5047840.0, -10.0]}


def test_the_legacy_up_redo_is_unchanged() -> None:
    params = form(LEGACY_PRESET, "redo_stage", redo="05_stereonet", xyz=None)
    config = adapter.build_config_overrides(params)
    assert written(config, P_REFERENCE) == "legacy_up"
    assert written(config, "orientation.allow_legacy_up") is True and written(config, P_WAIVER) is True


# -- the launch: the log line, the error file, the strict loader ------------------ #

def _launch(tmp_path: Path, monkeypatch, action: str, params: dict, capsys, *, previous: "Path | None" = None):
    """adapter.main() with the pipeline replaced; returns (exit code, stdout,
    run_dir, the commands the engine was started with). A redo is launched
    on *previous* (a native run folder); by default a previous run that
    completed stage 03. main() reads the interface description first: it is
    pinned (the sibling's own, else a stand-in in tmp_path)."""
    pin_interface(monkeypatch, tmp_path)
    launched = []
    monkeypatch.setattr(adapter, "run_engine",
                        lambda command, merge_output=False: launched.append(command) or (1, [], False))
    monkeypatch.setattr(adapter, "pipeline_version",
                        lambda: {"engine": "geohazard", "pipeline_commit": "abc", "dirty": False})
    params_file = tmp_path / "params.json"
    params_file.write_text(json.dumps(params), encoding="utf-8")
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    argv = [action, "--params", str(params_file), "--out", str(run_dir)]
    if action == "run":
        argv.append("--cloud=" + CLOUD)
    else:
        if previous is None:                                    # V3: a complete run, its form recorded
            previous = previous_studio_run(tmp_path, {**params, "preset": params.get("preset")})
        argv.append("--previous=" + str(previous / "resolved_run.json"))
    capsys.readouterr()
    code = adapter.main(argv)
    return code, capsys.readouterr().out, run_dir, launched


@default_mode_presets
def test_an_omitted_reference_is_said_once_in_the_log(tmp_path: Path, monkeypatch, capsys, preset: str) -> None:
    params = form(preset, to="04_edges", **OWN_NORMALS)
    code, out, run_dir, launched = _launch(tmp_path, monkeypatch, "run", params, capsys)
    assert len(launched) == 1                                   # the pipeline was started
    assert out.count(adapter.UNVERIFIED_REFERENCE_NOTE) == 1
    assert "unverified" in adapter.UNVERIFIED_REFERENCE_NOTE
    config = json.loads((run_dir / "config_overrides.json").read_text(encoding="utf-8"))
    assert written(config, P_REFERENCE) == "omitted"
    assert out.index(adapter.UNVERIFIED_REFERENCE_NOTE) < out.index("geohazard_pipeline.main ")


@default_mode_presets
@pytest.mark.parametrize("case", ["given", "redo_from_05"])
def test_no_note_when_the_reference_is_given_or_stage_03_is_reused(
        tmp_path: Path, monkeypatch, capsys, preset: str, case: str) -> None:
    if case == "given":
        action, params = "run", form(preset, xyz=REFERENCE, **OWN_NORMALS)
    else:
        action, params = "redo_stage", form(preset, "redo_stage", redo="05_stereonet")
    previous = previous_studio_run(tmp_path, form(preset)) if action == "redo_stage" else None
    code, out, run_dir, launched = _launch(tmp_path, monkeypatch, action, params, capsys, previous=previous)
    assert len(launched) == 1
    assert adapter.UNVERIFIED_REFERENCE_NOTE not in out


@default_mode_presets
def test_the_s7g_refusal_stops_before_launch_and_is_kept_for_the_shell(
        tmp_path: Path, monkeypatch, capsys, preset: str) -> None:
    params = form(preset, to="06_hazard", **OWN_NORMALS)
    code, out, run_dir, launched = _launch(tmp_path, monkeypatch, "run", params, capsys)
    assert code == 2 and launched == []
    assert (run_dir / "adapter_error.txt").read_text(encoding="utf-8") == "ERROR: " + S7G_MESSAGE + "\n"
    assert not (run_dir / "config_overrides.json").exists()


@sibling
@default_mode_presets
@pytest.mark.parametrize(("case", "settings"), [
    ("stops_at_04", {"to": "04_edges"}),
    ("waived_to_06", {"to": "06_hazard", "waiver": True}),
])
def test_the_strict_loader_accepts_a_config_without_the_reference(
        tmp_path: Path, capsys, preset: str, case: str, settings: dict) -> None:
    """The cloud's own normals, kept: no orientation.reference in the file, and
    the loader reads the engine's default null."""
    PipelineConfig = _pipeline_config_module().PipelineConfig
    config = adapter.build_config_overrides(form(preset, **OWN_NORMALS, **settings))
    assert written(config, P_REFERENCE) == "omitted"
    path = tmp_path / "config_overrides.json"
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")

    cfg = PipelineConfig.from_json(path)                         # a refusal is SystemExit -> the test fails
    printed = capsys.readouterr()
    assert "WARNING" not in printed.out + printed.err
    assert cfg.orientation.reference is None
    assert cfg.facets.use_input_normals is True
    assert cfg.facets.input_normal_orientation == "preserve"
    assert cfg.orientation.allow_unverified_outward is (case == "waived_to_06")


# -- B2, completed: the redo reuses stage 03 only when there is one to reuse ------- #

def test_a_stage_is_completed_when_its_done_marker_is_on_the_resume_chain(tmp_path: Path) -> None:
    """The engine's own reuse rule (engine_interface.json cli.semantics):
    <stage>/_DONE.json in the run folder, else along manifest.json resume_from."""
    oldest = tmp_path / "a" / "2026-08-01_10-00-00"
    middle = tmp_path / "b" / "2026-08-02_10-00-00"
    newest = tmp_path / "c" / "2026-08-03_10-00-00"
    for native, resume in ((oldest, None), (middle, oldest), (newest, middle)):
        native.mkdir(parents=True)
        (native / "manifest.json").write_text(
            json.dumps({"input_file": "x.las", "resume_from": None if resume is None else str(resume)}),
            encoding="utf-8")
    assert not adapter.stage_completed(newest, "03_facets")
    (oldest / "03_facets").mkdir()                              # the folder alone is not a completed stage
    assert not adapter.stage_completed(newest, "03_facets")
    mark_done(oldest, "03_facets")                              # completed two runs back
    assert adapter.stage_completed(newest, "03_facets")
    assert adapter.stage_completed(oldest, "03_facets") and not adapter.stage_completed(oldest, "04_edges")

    (oldest / "manifest.json").write_text(json.dumps({"resume_from": str(newest)}), encoding="utf-8")
    assert not adapter.stage_completed(newest, "05_stereonet")  # a chain that loops ends the walk
    (middle / "manifest.json").write_text("{not json", encoding="utf-8")
    assert not adapter.stage_completed(newest, "03_facets")     # an unreadable manifest: not found
    assert not adapter.stage_completed(tmp_path / "no such run", "03_facets")


@default_mode_presets
@pytest.mark.parametrize("redo", REDO_FROM_04)
def test_a_redo_without_a_completed_03_follows_the_run_rule(preset: str, redo: str) -> None:
    """The run being redone stopped before 03 (e.g. at 02_orientation): the
    engine computes 03 in this invocation, so its rule S2 applies after all."""
    def decide(**settings):
        params = form(preset, "redo_stage", redo=redo, **settings)
        return adapter.reference_decision(params, stage03_reused=False)

    with pytest.raises(adapter.AdapterError) as refused:
        decide(to="06_hazard")
    assert str(refused.value) == S2_MESSAGE
    with pytest.raises(adapter.AdapterError) as refused:
        decide(to="06_hazard", **OWN_NORMALS)
    assert str(refused.value) == S7G_MESSAGE
    assert decide(to="06_hazard", waiver=True, **OWN_NORMALS) == (adapter.REFERENCE_UNVERIFIED, None)
    assert decide(xyz=REFERENCE)[0] == adapter.REFERENCE_GIVEN
    # with a completed 03 (the default): reused, as before
    assert adapter.reference_decision(form(preset, "redo_stage", redo=redo)) == (
        adapter.REFERENCE_REUSED, None)


@default_mode_presets
def test_main_refuses_a_redo_from_05_on_a_run_that_never_completed_03(
        tmp_path: Path, monkeypatch, capsys, preset: str) -> None:
    previous = previous_studio_run(tmp_path, form(preset, to="02_orientation"),     # stopped at 02 (V3)
                                   done=STAGES[: STAGES.index("02_orientation") + 1])
    params = form(preset, "redo_stage", redo="05_stereonet")
    code, out, run_dir, launched = _launch(tmp_path, monkeypatch, "redo_stage", params, capsys, previous=previous)
    assert code == 2 and launched == []                         # stopped before launch, not after the 03 prompts
    # V3: the form came from the run being continued ('Same'), so the refusal says how to change it
    assert (run_dir / "adapter_error.txt").read_text(encoding="utf-8") == (
        "ERROR: " + S2_MESSAGE + adapter.SAME_HINT + "\n")


@default_mode_presets
def test_main_reads_the_resume_chain_of_the_run_being_redone(
        tmp_path: Path, monkeypatch, capsys, preset: str) -> None:
    """The picked run is itself a redo run: it holds only the stages it
    recomputed, and its completed 03 is one run back on the chain."""
    older = previous_studio_run(tmp_path, form(preset), done=STAGES[: STAGES.index("04_edges") + 1],
                                name="2026-08-19_09-00-00")
    previous = previous_studio_run(tmp_path, form(preset), done=STAGES[STAGES.index("05_stereonet"):],
                                   name="2026-08-20_10-00-00", resume_from=older)

    params = form(preset, "redo_stage", redo="05_stereonet")
    code, out, run_dir, launched = _launch(tmp_path, monkeypatch, "redo_stage", params, capsys, previous=previous)
    assert len(launched) == 1                                   # 03 is reused from the chain: no reference needed
    config = json.loads((run_dir / "config_overrides.json").read_text(encoding="utf-8"))
    assert written(config, P_REFERENCE) == "omitted"
    assert adapter.UNVERIFIED_REFERENCE_NOTE not in out


# -- V1: the rule's sources are still what the engine's interface description says -- #

def _stage_rule(rule_id: str) -> dict:
    """The one config.stage_rules entry with this id."""
    (rule,) = [rule for rule in interface()["config"]["stage_rules"] if rule["id"] == rule_id]
    return rule


def _adapter_comments() -> str:
    """The adapter's '#:' comment lines, joined into one line of text."""
    source = (ENGINE_DIR / "adapter.py").read_text(encoding="utf-8")
    return " ".join(line[2:].strip() for line in source.splitlines() if line.startswith("#:"))


@sibling
@pytest.mark.parametrize(("rule_id", "stage", "mentions", "keys"), [
    ("S2", "03_facets", P_REFERENCE, {P_REFERENCE, P_OWN_NORMALS, P_POLICY}),
    ("S7g", "05_stereonet", P_WAIVER, {P_WAIVER, P_REFERENCE}),
])
def test_the_cited_stage_rule_is_still_the_engines(
        rule_id: str, stage: str, mentions: str, keys: set) -> None:
    rule = _stage_rule(rule_id)
    cited = re.search(r'stage rule {0}\s+\(config\.stage_rules\[\d+\]\): "([^"]+)"'.format(rule_id),
                      _adapter_comments())
    assert cited is not None, "adapter.py no longer quotes stage rule " + rule_id
    assert cited.group(1) in rule["rule"]                       # the quoted words are the engine's
    assert mentions in rule["rule"]
    assert set(rule["keys"]) == keys                            # ... and it reads the keys the adapter reads
    assert rule["stage"] == stage


@sibling
def test_s2_stops_03_and_s7g_stops_05() -> None:
    """S2 stops 03 and S7g stops 05: an unverified orientation may reach 04_edges, no further."""
    assert STAGES == tuple(interface()["cli"]["stages"])
    assert _stage_rule("S2")["stage"] in STAGES_TO_04
    assert _stage_rule("S7g")["stage"] == STAGES_PAST_04[0]
    assert REDO_TO_03[-1] == _stage_rule("S2")["stage"]         # a redo up to here computes 03 again


@sibling
def test_the_keys_the_rule_reads_keep_their_defaults() -> None:
    reference, policy = ei_key(P_REFERENCE), ei_key(P_POLICY)
    assert reference["nullable"] is True and reference["default"] is None    # omitted = the engine's null
    assert ei_key(P_OWN_NORMALS)["default"] is False                         # computed normals unless ticked
    assert policy["default"] == "preserve" and set(policy["choices"]) == {"preserve", "pipeline"}
    assert set(adapter.NAMED_CHOICES[P_POLICY]) == set(policy["choices"])
    assert ei_key(P_WAIVER)["type"] == "bool" and ei_key(P_WAIVER)["default"] is False
    assert "unverified" in ei_key(P_WAIVER)["meaning"]


@sibling
def test_the_cited_readme_sentence_is_still_there() -> None:
    """Supplied normals under 'preserve' keep their signs, recorded as unverified."""
    cited = re.search(r'configs/README\.md:\d+: "([^"]+)"', _adapter_comments())
    assert cited is not None, "adapter.py no longer quotes configs/README.md"
    readme = (PIPELINE_DIR / "configs" / "README.md").read_text(encoding="utf-8")
    assert cited.group(1) in " ".join(readme.replace("`", "").split())


@sibling
def test_the_reuse_rule_is_still_the_engines() -> None:
    semantics = " ".join(interface()["cli"]["semantics"])
    assert "it is reused when a completed copy exists, else computed in this run" in semantics
    assert ("A completed copy is <stage>/_DONE.json found first in this run folder, then along the "
            "resume chain") in semantics
    assert "each manifest.json resume_from, nearest first" in semantics


# -- V1: the reference widget's modes come from the interface's examples ------------ #

def _reference_examples(kind: str) -> list:
    return ei_key(P_REFERENCE)["examples"][kind]


@sibling
def test_the_reference_modes_are_the_engines_valid_forms() -> None:
    values = [example["value"] for example in _reference_examples("valid")]
    vectors = {name for value in values if isinstance(value, dict) for name in value}
    tokens = {value for value in values if isinstance(value, str)}
    overlay = json.loads((ENGINE_DIR / "form_overlay.json").read_text(encoding="utf-8"))
    order = list(overlay["keys"][P_REFERENCE]["modes"])

    assert set(order) == vectors | tokens                       # every form the engine takes, and no other
    assert adapter.REFERENCE_MODES == tuple(name for name in order if name in vectors)
    assert adapter.REFERENCE_TOKENS == tuple(name for name in order if name in tokens)
    assert None in values                                       # null: the empty field, where the rule allows it


@sibling
def test_each_valid_reference_of_the_engine_is_written_as_given() -> None:
    entry = adapter._entry(P_REFERENCE)
    for example in _reference_examples("valid"):
        value, needs = example["value"], example.get("with", {})
        fields = adapter.to_form(entry, value)
        if value is None:
            assert fields == {}                                 # nothing to fill in: the field stays empty
            assert reference_of(form("audited", to="04_edges", **OWN_NORMALS)) == "omitted"
            continue
        preset = LEGACY_PRESET if isinstance(value, str) else "audited"
        config = adapter.build_config_overrides(preset_params(preset, **fields))
        assert written(config, P_REFERENCE) == value
        assert {path: written(config, path) for path in needs} == needs      # the waiver the token needs


@sibling
def test_no_invalid_reference_of_the_engine_can_be_sent() -> None:
    """EI examples.invalid: the token without its waiver, an unknown token, a
    zero direction, a point of two numbers."""
    entry = adapter._entry(P_REFERENCE)
    paired = ei_key(P_REFERENCE)["choice_with"]                 # {token: {waiver: true}}
    examples = _reference_examples("invalid")
    assert examples
    for example in examples:
        value = example["value"]
        try:
            fields = adapter.to_form(entry, value)
        except ValueError:
            continue                                            # the form has no way to say it
        for preset in PRESETS:
            try:
                config = adapter.build_config_overrides(preset_params(preset, **fields))
            except adapter.AdapterError:
                continue                                        # refused before launch
            # sent after all: only the token, and then with the waiver whose absence made it invalid
            assert isinstance(value, str) and value in paired, (preset, value)
            assert {path: written(config, path) for path in paired[value]} == paired[value], preset
