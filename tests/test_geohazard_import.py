"""geohazard plug - the import (session V9 item 4; architecture section 23, A11).

``adapter.py import`` reads a pipeline config file (one written for --config,
or one Preview config exported) back into form values: the pipeline's own
strict loader decides first, in its own process (its refusal unchanged); a
config with legacy switches imports only under the Legacy preset and one
without only under the others; every key is read back with the generated
table (to_form, the writers' inverse); the notes name what is not read or not
sent and count what the file does not give. Read here through the shell's own
load_import. The tests that need the real loader carry the sibling mark; the
mapping itself is tested with the loader stood in.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from lithocloud.core import load_import, load_preflight, load_presets

from geohazard_support import *  # noqa: F401,F403  (the shared names; see its __all__)
from geohazard_support import (  # noqa: F401  (named again for the reader)
    CLOUD, ENGINE_DIR, PIPELINE_DIR, PRESETS_FILE, REFERENCE, adapter, pin_interface, preset_params,
    sibling, spec_for, tick_field, _pipeline_config_module,
)

PRESETS = ("audited", "working_set", "legacy_aug2026")
ASSUME_YES_NOTE = ("This file was written by an unattended run (or is a config_used.json); 'Run unattended' was not "
                   "changed — tick it yourself if you want it.")


def form(preset: str = "audited", action: str = "run", **values) -> dict:
    extra = {} if preset == "legacy_aug2026" else {"reference_xyz": REFERENCE}
    return preset_params(preset, action, **{**extra, **values})


def accepted(_path) -> dict:
    """The loader stood in: the file is accepted (the mapping is what is tested)."""
    return {"ok": True}


def do_import(tmp_path: Path, monkeypatch, params: dict, config, *, action: str = "run", loader=accepted):
    """adapter.main(['import', ...]) as the shell renders it: (exit code, answer folder, the shell's ImportResult)."""
    pin_interface(monkeypatch, tmp_path)
    if loader is not None:
        monkeypatch.setattr(adapter, "run_strict_loader", loader)
    out = tmp_path / "project" / ".lithocloud" / "checks" / "import-ab12cd34"
    out.mkdir(parents=True, exist_ok=True)
    (out / "params.json").write_text(json.dumps(params), encoding="utf-8")
    if isinstance(config, Path):
        source = config
    else:
        source = tmp_path / "picked.json"
        source.write_text(config if isinstance(config, str) else json.dumps(config, ensure_ascii=True),
                          encoding="utf-8")
    code = adapter.main(["import", "--action", action, "--params", str(out / "params.json"), "--json", str(source),
                         "--out", str(out)])
    result = load_import(out / adapter.IMPORT_NAME, spec_for(action)) if (out / adapter.IMPORT_NAME).is_file() else None
    return code, out, result


def applied(result, action: str = "run") -> dict:
    """What the shell's set_values gives the form: the values over the params defaults."""
    return spec_for(action).validate(dict(result.values))


def preset_values(name: str, action: str = "run") -> dict:
    spec = spec_for(action)
    return spec.validate(dict(load_presets(PRESETS_FILE, spec, engine="geohazard", action=action).get(name).values))


# -- the pipeline's strict loader decides first ---------------------------------------------- #


@sibling
def test_a_file_the_loader_refuses_gives_the_loaders_text_unchanged(tmp_path: Path, monkeypatch) -> None:
    bad = {"joint_sets": {"no_such_key": 1}, "kinematics": {"friction_deg": "steep"}}
    code, out, result = do_import(tmp_path, monkeypatch, form(), bad, loader=None)
    assert code == 0 and result.error is not None and result.values is None
    try:
        _pipeline_config_module().PipelineConfig.from_json(str(tmp_path / "picked.json"))
    except SystemExit as exc:
        expected = exc.code
    else:
        pytest.fail("the loader accepted the bad file")
    assert result.error == expected                                          # unchanged, every line
    assert result.error.startswith("invalid configuration file ") and "(no value from this file was applied)" in \
        result.error


@sibling
@pytest.mark.parametrize("text,kind", [("{not json", "JSONDecodeError"), ("[1, 2]", "AttributeError")])
def test_a_file_the_loader_cannot_read_is_said_plainly(tmp_path: Path, monkeypatch, text: str, kind: str) -> None:
    code, out, result = do_import(tmp_path, monkeypatch, form(), text, loader=None)
    assert code == 0 and result.error.startswith("The pipeline's loader cannot read picked.json: " + kind)


def test_the_loader_runs_read_only_in_its_own_process(monkeypatch, tmp_path: Path) -> None:
    """Its own process (no sys.path change in the adapter), cwd the pipeline
    root, no bytecode written (-B and PYTHONDONTWRITEBYTECODE)."""
    seen = {}

    def spy(command, **kwargs):
        seen.update(command=command, **kwargs)
        return subprocess.CompletedProcess(command, 0, (adapter.LOADER_MARK + '{"ok": true}\n').encode(), b"")

    monkeypatch.setattr(adapter.subprocess, "run", spy)
    assert adapter.run_strict_loader(tmp_path / "c.json") == {"ok": True}
    assert seen["command"][1:3] == ["-B", "-c"] and seen["command"][-2:] == [str(adapter.GEOHAZARD_REPO),
                                                                            str(tmp_path / "c.json")]
    assert seen["cwd"] == str(adapter.GEOHAZARD_REPO) and seen["env"]["PYTHONDONTWRITEBYTECODE"] == "1"
    assert "PipelineConfig.from_json(sys.argv[2])" in adapter.LOADER_SNIPPET


def test_a_loader_that_cannot_run_is_the_shells_could_not_run(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(adapter, "GEOHAZARD_REPO", tmp_path / "no_pipeline")
    code, out, result = do_import(tmp_path, monkeypatch, form(), {"edges": {"min_chain_length_m": 0.5}}, loader=None)
    assert code == 2 and result is None
    assert (out / adapter.ERROR_NAME).read_text(encoding="utf-8").startswith(
        "ERROR: could not run the pipeline's loader (at {0})".format(tmp_path / "no_pipeline"))


# -- the mode: legacy switches only under the Legacy preset ------------------------------------ #


def test_a_legacy_file_needs_the_legacy_preset_and_the_reverse(tmp_path: Path, monkeypatch) -> None:
    legacy = {"edges": {"legacy_mode": True, "allow_legacy_edges": True}}
    code, out, result = do_import(tmp_path, monkeypatch, form(), legacy)
    assert code == 0 and result.error == (
        "picked.json turns on the legacy switch(es) edges.legacy_mode, but the form's preset is 'Audited (default)': "
        "choose the Legacy preset, then import.")
    code, out, result = do_import(tmp_path, monkeypatch, form("legacy_aug2026"), {"edges": {"min_chain_length_m": 0.5}})
    assert result.error.startswith("picked.json turns on none of the legacy switches (orientation.reference, ")
    assert result.error.endswith("but the form's preset is 'Legacy reproduction (Aug 2026)': choose the Audited "
                                 "(default) or Working set preset, then import.")
    switches = json.loads((ENGINE_DIR / "form_table.json").read_text(encoding="utf-8"))["import"]["legacy_switches"]
    assert switches == {"orientation.reference": "legacy_up", "facets.growth_order": "legacy",
                        "joint_sets.em_mode": "legacy_single_start", "edges.legacy_mode": True,
                        "kinematics.legacy_mode": True, "hazard.legacy_mode": True}      # EI rule X24's probes


# -- the mapping ------------------------------------------------------------------------- #


def test_the_slope_face_reads_global_only_when_both_values_match(tmp_path: Path, monkeypatch) -> None:
    writes = adapter.CONTROLS[0]["writes"]["global"]
    config = {"sectors": {"min_local_face_points": writes["sectors.min_local_face_points"]},
              "kinematics": {"local_face_fallback": writes["kinematics.local_face_fallback"]}}
    code, out, result = do_import(tmp_path, monkeypatch, form(), config)
    values = applied(result)
    assert values["slope_face"] == "global"
    assert values["sectors_min_local_face_points"] == spec_for("run").field("sectors_min_local_face_points").default
    config["sectors"]["min_local_face_points"] = 5000                         # one value off: Local, both fields
    code, out, result = do_import(tmp_path, monkeypatch, form(), config)
    values = applied(result)
    assert values["slope_face"] == "local" and values["sectors_min_local_face_points"] == 5000
    assert values["kinematics_local_face_fallback"] == "global"


def test_the_exclusions_and_the_families_read_back_as_rows(tmp_path: Path, monkeypatch) -> None:
    entries = [{"id": 0, "dip": 62, "dip_direction": 135.0, "tolerance_deg": 10.0},
               {"dip": 75.0, "dip_direction": 120.0, "tolerance_deg": 10.0}]
    for exclude, rows, asked in (([-1], [], False), ([], [], True), (entries, entries, False)):
        code, out, result = do_import(tmp_path, monkeypatch, form(), {"stereonet": {"exclude_sets": exclude}})
        values = applied(result)
        assert values["stereonet_exclude_sets"] == spec_for("run").field("stereonet_exclude_sets").check(rows)
        assert values["stereonet_ask_exclusion"] is asked, exclude
    families = {"kinematics": {"declared_joint_families": [entries[0]], "face_surface_families": []}}
    code, out, result = do_import(tmp_path, monkeypatch, form(), families)
    assert applied(result)["kinematics_declared_joint_families"] == [
        {"id": 0, "dip": 62.0, "dip_direction": 135.0, "tolerance_deg": 10.0}]


def test_the_reference_and_the_face_override_read_back_as_boxes(tmp_path: Path, monkeypatch) -> None:
    config = {"orientation": {"reference": {"direction": [0.0, -0.966, 0.259]}},
              "stereonet": {"face_override_dip_dipdir": [65, 120]}}
    code, out, result = do_import(tmp_path, monkeypatch, form(), config)
    values = applied(result)
    assert (values["reference_mode"], values["reference_xyz"]) == ("direction", [0.0, -0.966, 0.259])
    assert values["stereonet_face_override_dip_dipdir"] == [65.0, 120.0]
    code, out, result = do_import(tmp_path, monkeypatch, form(), {"orientation": {"reference": None}})
    assert applied(result)["reference_xyz"] is None                         # null: the boxes empty


def test_a_downstream_source_equal_to_the_first_ticked_method_reads_as_auto(tmp_path: Path, monkeypatch) -> None:
    auto = adapter._entry(adapter.P_DOWNSTREAM_SOURCE)["auto"]
    for methods, source, expected in ((["watson", "gmm"], "watson", auto), (["watson", "gmm"], "gmm", "gmm"),
                                      (["spherical_kmeans"], "spherical_kmeans", auto)):
        config = {"joint_sets": {"methods": methods, "downstream_source": source}}
        code, out, result = do_import(tmp_path, monkeypatch, form(), config)
        assert applied(result)["joint_sets_downstream_source"] == expected, (methods, source)


def test_a_value_the_form_cannot_hold_refuses_the_whole_import(tmp_path: Path, monkeypatch) -> None:
    """Mohammad, 2026-11-26: every such key named, nothing imported."""
    config = {"orientation": {"rotation": {"angle_deg": 12.5, "pivot": [1.0, 2.0, 3.0]}},
              "edges": {"clip_percentiles": [], "min_chain_length_m": 0.5},
              "stereonet": {"exclude_sets": [2, 3]}}
    code, out, result = do_import(tmp_path, monkeypatch, form(), config)
    assert code == 0 and result.error is not None and result.values is None
    lines = result.error.splitlines()
    assert lines[0] == "The form cannot hold every value of picked.json exactly, so nothing was imported:"
    assert [line.split(" = ")[0] for line in lines[1:]] == [
        "  - orientation.rotation", "  - edges.clip_percentiles", "  - stereonet.exclude_sets"]


# -- the notes --------------------------------------------------------------------------- #


def test_assume_yes_is_a_note_and_run_unattended_is_not_changed(tmp_path: Path, monkeypatch) -> None:
    for unattended in (False, True):
        params = form(batch_yes=unattended, adopt="selected_valid", kinematics_all_sets_are_joints=True)
        code, out, result = do_import(tmp_path, monkeypatch, params, {"assume_yes": True})
        assert ASSUME_YES_NOTE in result.notes
        assert applied(result)["batch_yes"] is unattended                    # the form's own, as it was
        code, out, result = do_import(tmp_path, monkeypatch, params, {"assume_yes": False})
        assert ASSUME_YES_NOTE in result.notes                                # present: a config_used.json


def test_keys_without_a_field_are_named_and_the_rest_is_counted(tmp_path: Path, monkeypatch) -> None:
    config = {"progress": {"console": "always", "heartbeat_s": 5.0}, "facets": {"verify_input_normals": False,
              "joint_set_max_k": 6}, "edges": {"min_chain_length_m": 0.5}}
    code, out, result = do_import(tmp_path, monkeypatch, form(), config)
    assert result.notes[0] == ("Not read - no field of this form, or a key this plug never writes: "
                               "facets.joint_set_max_k, facets.verify_input_normals, progress.console, "
                               "progress.heartbeat_s.")
    counted = result.notes[-1]
    assert counted.endswith(" setting(s) the file does not give were left at the form's defaults.")
    assert int(counted.split()[0]) > 100
    assert applied(result)["edges_min_chain_length_m"] == 0.5


def test_a_key_this_form_would_not_send_as_given_is_named(tmp_path: Path, monkeypatch) -> None:
    """A Legacy-only key of stage 06 (a config_used.json holds it) under the
    Audited preset: its field is hidden, so the form would not send it."""
    config = {"hazard": {"friction_sweep_deg": [25.0, 30.0, 35.0, 40.0]}, "edges": {"min_chain_length_m": 0.5}}
    code, out, result = do_import(tmp_path, monkeypatch, form(), config)
    assert ("Imported, but not sent as given by this form as it is now set: hazard.friction_sweep_deg (a field hidden "
            "under these settings, or a key the preset's mode never writes).") in result.notes


def test_the_run_options_stay_the_forms_and_a_same_redo_is_told(tmp_path: Path, monkeypatch) -> None:
    params = form(to_stage="04_edges", tag="wall", register_labeled_cloud=True)
    code, out, result = do_import(tmp_path, monkeypatch, params, {"edges": {"min_chain_length_m": 0.5}})
    values = applied(result)
    assert (values["to_stage"], values["tag"], values["register_labeled_cloud"]) == ("04_edges", "wall", True)
    assert "redo" not in result.values and "settings" not in result.values      # not fields of the run form
    same = form(action="redo_stage", redo="05_stereonet")
    code, out, result = do_import(tmp_path, monkeypatch, same, {"edges": {"min_chain_length_m": 0.5}},
                                  action="redo_stage")
    assert result.values["redo"] == "05_stereonet" and result.values["settings"] == "same"
    assert result.notes[-1] == ("Settings is 'Same as the continued run': the run takes its settings from the run "
                                "being continued, not from these values; choose 'This form' to use them.")
    this = form(action="redo_stage", settings="form")
    code, out, result = do_import(tmp_path, monkeypatch, this, {"edges": {"min_chain_length_m": 0.5}},
                                  action="redo_stage")
    assert not any("Same as the continued run" in note for note in result.notes)


# -- the round trips (item 4) ------------------------------------------------------------ #


def _preview(tmp_path: Path, monkeypatch, params: dict) -> Path:
    """Preview config: the pre-flight's config file, exported as it is."""
    pin_interface(monkeypatch, tmp_path)
    monkeypatch.setattr(adapter, "long_paths_enabled", lambda: True)
    out = tmp_path / "project" / ".lithocloud" / "checks" / "preview-ab12cd34"
    out.mkdir(parents=True, exist_ok=True)
    (out / "params.json").write_text(json.dumps(params), encoding="utf-8")
    assert adapter.main(["preflight", "--action", "run", "--params", str(out / "params.json"), "--out", str(out),
                         "--cloud=" + CLOUD]) == 0
    result = load_preflight(out / adapter.PREFLIGHT_NAME, spec_for("run"))
    assert result.config_file == adapter.CONFIG_NAME, result.errors
    exported = tmp_path / "exported.json"
    exported.write_bytes((out / result.config_file).read_bytes())
    return exported


@sibling
@pytest.mark.parametrize("preset", PRESETS)
def test_preview_export_import_gives_the_same_form_back(tmp_path: Path, monkeypatch, preset: str) -> None:
    params = form(preset)
    exported = _preview(tmp_path, monkeypatch, params)
    code, out, result = do_import(tmp_path, monkeypatch, params, exported, loader=None)
    assert code == 0 and result.error is None and not result.refused, (result.error, result.problems)
    expected = spec_for("run").validate({key: value for key, value in params.items() if key != "preset"})
    assert applied(result) == expected
    # V12 item 4: the preview's config is a driven run's - no progress.console, so nothing about it to name
    assert not any("progress.console" in note for note in result.notes)


@sibling
@pytest.mark.parametrize("preset,name", [("audited", "default_example.json"),
                                         ("legacy_aug2026", "legacy_reproduction.json")])
def test_the_pipelines_example_configs_give_the_preset_values(tmp_path: Path, monkeypatch, preset: str,
                                                              name: str) -> None:
    """Item 4: the two example configs read back as the Audited and Legacy
    presets (the reference excepted: the operator's field)."""
    params = form(preset, reference_xyz=None)
    code, out, result = do_import(tmp_path, monkeypatch, params, PIPELINE_DIR / "configs" / name, loader=None)
    assert code == 0 and result.error is None and not result.refused, (result.error, result.problems)
    got, want = applied(result), preset_values(preset)
    differing = {key for key in want if got[key] != want[key]} - {"reference_mode", "reference_xyz"}
    assert differing == set(), {key: (want[key], got[key]) for key in differing}
    assert len(result.notes) == 1 and result.notes[0].endswith("were left at the form's defaults.")


# -- the review of V9 --------------------------------------------------------------------- #


def test_a_null_the_form_shows_refuses_the_import_and_a_hidden_one_does_not(tmp_path: Path, monkeypatch) -> None:
    """kinematics.friction_deg null (30 deg at the 05 prompt) has no form value:
    the field would send its 34 - refused, named. A null in a field hidden for
    these values (Fixed K under K mode auto) is never sent: taken."""
    code, out, result = do_import(tmp_path, monkeypatch, form(), {"kinematics": {"friction_deg": None}})
    assert result.error.splitlines()[1:] == ["  - kinematics.friction_deg = null: the form cannot leave this field empty"]
    code, out, result = do_import(tmp_path, monkeypatch, form(), {"joint_sets": {"k_mode": "auto", "fixed_k": None}})
    assert result.error is None and applied(result)["joint_sets_k_mode"] == "auto"


def test_a_number_no_field_can_hold_refuses_the_import(tmp_path: Path, monkeypatch) -> None:
    code, out, result = do_import(tmp_path, monkeypatch, form(), {"facets": {"rg_knn": 10 ** 400},
                                                                  "edges": {"min_chain_length_m": 0.5}})
    assert code == 0 and result.error.startswith("The form cannot hold every value of picked.json exactly")
    assert result.error.splitlines()[1].startswith("  - facets.rg_knn = ") and \
        result.error.endswith(": a number too large for any field")


def test_the_slope_face_keys_under_the_legacy_preset_are_named_when_not_sent(tmp_path: Path, monkeypatch) -> None:
    """The control is hidden under Legacy: its two keys are the fields', and
    the Legacy form does not send them - the note names them."""
    legacy = json.loads((PIPELINE_DIR / "configs" / "legacy_reproduction.json").read_text(encoding="utf-8")) \
        if (PIPELINE_DIR / "configs" / "legacy_reproduction.json").is_file() else {
            "edges": {"legacy_mode": True, "allow_legacy_edges": True}}
    legacy.setdefault("sectors", {})["min_local_face_points"] = 1000000000
    legacy.setdefault("kinematics", {})["local_face_fallback"] = "global"
    code, out, result = do_import(tmp_path, monkeypatch, form("legacy_aug2026"), legacy)
    assert result.error is None, result.error
    note = next(note for note in result.notes if note.startswith("Imported, but not sent as given"))
    assert "sectors.min_local_face_points" in note and "kinematics.local_face_fallback" in note
