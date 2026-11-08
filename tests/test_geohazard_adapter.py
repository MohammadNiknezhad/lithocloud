"""geohazard engine: manifest, params, command building, outputs collection.

No real pipeline run here - the acceptance smoke run happens with Mohammad
present. Command building is a pure function, string-compared against
hand-written correct commands.

G1 (2026-11-08): the plug speaks ../geohazard-pipeline at dd806ff
(docs/specs/engine-geohazard-v2.md section 2.1; docs/specs/geohazard-v2-gap-analysis.md
section 1). The sibling-dependent tests feed every built config to the
pipeline's own strict loader and are skipped when the sibling is absent.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

from lithocloud.core import discover_engines, load_manifest, load_params

REPO_ROOT = Path(__file__).resolve().parents[1]
ENGINE_DIR = REPO_ROOT / "engines" / "geohazard"
SIBLING_CONFIG = ENGINE_DIR.parents[2] / "geohazard-pipeline" / "geohazard_pipeline" / "config.py"

#: a plausible UTM reference point (the form's placeholder in configs/README.md)
REFERENCE = "607760.0 5047840.0 -10.0"


def _load_adapter():
    spec = importlib.util.spec_from_file_location(
        "geohazard_adapter", ENGINE_DIR / "adapter.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


adapter = _load_adapter()

sibling = pytest.mark.skipif(
    not SIBLING_CONFIG.is_file(), reason="../geohazard-pipeline is not checked out beside this repo"
)


@pytest.fixture()
def engine():
    return load_manifest(ENGINE_DIR)


def defaults_for(action: str) -> dict:
    engine = load_manifest(ENGINE_DIR)
    return load_params(engine.params_path(action)).defaults()


def params_with_reference(action: str = "run", **overrides) -> dict:
    return {**defaults_for(action), "reference_xyz": REFERENCE, **overrides}


# --------------------------------------------------------------------------- #
# Manifest + params
# --------------------------------------------------------------------------- #


def test_the_engine_is_discovered(engine) -> None:
    engines, problems = discover_engines(REPO_ROOT)
    assert problems == []
    assert "geohazard" in [e.id for e in engines]


def test_actions_are_interactive_console_runs(engine) -> None:
    assert engine.version == "1.1.0"                 # G1: the plug fix for dd806ff
    assert engine.action_ids == ("run", "redo_stage")
    assert all(a.interactive for a in engine.actions)  # prompts need a console
    assert "joint-set review" in engine.description
    assert "column mapping, north confirmation" not in engine.description


def test_every_params_file_loads(engine) -> None:
    for action in engine.actions:
        spec = load_params(engine.params_path(action))
        assert spec.validate(spec.defaults()) == spec.defaults()


def test_config_defaults_are_transcribed_faithfully() -> None:
    """Spot-check against config.py at dd806ff - transcription, not invention.
    The one preset value is the friction angle (decision 7: 34.0 from
    configs/default_example.json; the engine's own default is 30)."""
    p = defaults_for("run")
    assert p["random_seed"] == 42
    assert p["facets_normal_radius_mult"] == 5.0
    assert p["facets_rg_angle_deg"] == 12.0
    assert p["facets_rg_knn"] == 12
    assert p["facets_rg_min_facet_points"] == 30
    assert p["joint_sets_k_max"] == 8                 # joint_sets.k_max (was facets.joint_set_max_k)
    assert p["joint_sets_fixed_k"] == ""              # empty = search K automatically
    assert p["adopt"] == ""                           # empty = decide at the review
    assert p["reference_mode"] == "reference_point"
    assert p["reference_xyz"] == ""                   # must be filled by the operator
    assert p["edges_adjacency_tol_mult"] == 2.5
    assert p["edges_min_internormal_angle_deg"] == 12.0
    assert p["edges_min_edge_length_mult"] == 4.0
    assert p["edges_min_chain_length_m"] == 0.4       # owned by 04 (was stereonet.min_chain_length_m)
    assert p["sectors_mode"] == "auto"
    assert p["sectors_max_drift_deg"] == 15.0
    assert p["kinematics_friction_deg"] == 34.0       # preset value (decision 7)
    assert p["stereonet_length_weighted"] is True
    assert p["stereonet_dpi"] == 300
    assert p["hazard_grid_cell_m"] == 2.0
    assert p["point_density_enabled"] is True
    assert p["point_density_radius_m"] == ""         # None = propose at runtime
    assert p["to_stage"] == "06_hazard"              # CLI --to default
    assert p["batch_yes"] is False


RETIRED_PARAM_KEYS = (
    "stereonet_display_friction_deg",
    "stereonet_min_chain_length_m",
    "facets_joint_set_max_k",
    "facets_joint_set_fixed_k",
    "hazard_friction_sweep_deg",
    "hazard_toppling_phi_deg",
    "stereonet_exclude_sets",
)


@pytest.mark.parametrize("action", ["run", "redo_stage"])
def test_retired_fields_are_gone_and_the_new_ones_present(action: str) -> None:
    engine = load_manifest(ENGINE_DIR)
    spec = load_params(engine.params_path(action))
    assert not set(RETIRED_PARAM_KEYS) & set(spec.keys)
    for key in ("kinematics_friction_deg", "edges_min_chain_length_m", "joint_sets_k_max",
                "joint_sets_fixed_k", "reference_mode", "reference_xyz", "adopt"):
        assert key in spec.keys, key
    friction = spec.field("kinematics_friction_deg")
    # the loader wants strictly 0 < phi < 90; the shell's min/max are inclusive,
    # so the form uses 0.01 / 89.99 (reported in the G1 summary)
    assert (friction.min, friction.max) == (0.01, 89.99)
    assert spec.field("edges_min_chain_length_m").min == 0
    assert spec.field("joint_sets_k_max").min == 1
    assert spec.field("reference_mode").choices == ("reference_point", "direction")
    assert "STOPS" in spec.field("batch_yes").help


def test_run_and_redo_share_identical_fields() -> None:
    engine = load_manifest(ENGINE_DIR)
    run = load_params(engine.params_path("run"))
    redo = load_params(engine.params_path("redo_stage"))
    assert run.keys[0] == "in_file" and redo.keys[0] == "redo"
    assert run.keys[1:] == redo.keys[1:]
    for key in run.keys[1:]:
        a, b = run.field(key), redo.field(key)
        assert (a.type, a.default, a.min, a.max, a.choices, a.help, a.label) == (
            b.type, b.default, b.min, b.max, b.choices, b.help, b.label), key


def test_redo_params_add_the_redo_choice(engine) -> None:
    spec = load_params(engine.params_path("redo_stage"))
    assert spec.field("redo").choices == adapter.STAGES
    assert "in_file" not in spec.keys  # a redo never takes a raw file


# --------------------------------------------------------------------------- #
# Config overrides
# --------------------------------------------------------------------------- #


def test_config_overrides_nest_into_pipeline_sections() -> None:
    config = adapter.build_config_overrides(params_with_reference())

    assert config["random_seed"] == 42
    assert config["facets"]["normal_radius_mult"] == 5.0
    assert config["joint_sets"]["k_max"] == 8
    assert config["edges"]["adjacency_tol_mult"] == 2.5
    assert config["edges"]["min_chain_length_m"] == 0.4
    assert config["sectors"]["mode"] == "auto"
    assert config["kinematics"]["friction_deg"] == 34.0
    assert config["stereonet"]["exclude_sets"] == [-1]          # the constant: exclude nothing
    assert config["orientation"]["reference"] == {"reference_point": [607760.0, 5047840.0, -10.0]}
    assert config["point_density"]["radius_m"] is None
    assert "assume_yes" not in config


def _every_option(**extra) -> dict:
    return params_with_reference(
        joint_sets_fixed_k="4", adopt='{"K": 4}', reference_mode="direction",
        reference_xyz="0.3, -0.5, 0.8", batch_yes=True, point_density_radius_m="1.5", **extra
    )


@pytest.mark.parametrize("params", [params_with_reference(), _every_option()],
                         ids=["defaults", "every-option"])
def test_no_code_path_emits_a_retired_key(params: dict) -> None:
    config = adapter.build_config_overrides(params)
    keys = set(adapter.flat_config_keys(config))
    assert not keys & set(adapter.RETIRED_CONFIG_KEYS), keys & set(adapter.RETIRED_CONFIG_KEYS)
    assert "assume_yes" not in keys
    # the canonical keys are there instead
    assert {"kinematics.friction_deg", "edges.min_chain_length_m", "joint_sets.k_max",
            "stereonet.exclude_sets", "orientation.reference"} <= keys


def _adapter_code() -> str:
    """adapter.py without its comment lines and module docstring - the code
    paths, which is what the retired-key scans are about."""
    source = (ENGINE_DIR / "adapter.py").read_text(encoding="utf-8")
    body = re.sub(r'"""[\s\S]*?"""', '""', source)        # drop every docstring
    return "\n".join(line for line in body.splitlines() if not line.lstrip().startswith("#"))


def test_the_adapter_source_names_no_retired_key_outside_the_blocklist() -> None:
    """A retired dotted key may appear only inside RETIRED_CONFIG_KEYS."""
    code = _adapter_code()
    start = code.index("RETIRED_CONFIG_KEYS = (")
    end = code.index(")", start)
    outside = code[:start] + code[end:]
    for dotted in adapter.RETIRED_CONFIG_KEYS:
        section, _, field = dotted.partition(".")
        # the config is built from (section, field) tuples - check both spellings
        assert dotted not in outside, dotted
        if field:
            assert '"{0}", "{1}"'.format(section, field) not in outside, dotted


def test_fixed_k_sets_both_keys_or_neither() -> None:
    config = adapter.build_config_overrides(params_with_reference(joint_sets_fixed_k=""))
    assert "fixed_k" not in config["joint_sets"]
    assert "k_mode" not in config["joint_sets"]

    config = adapter.build_config_overrides(params_with_reference(joint_sets_fixed_k="4"))
    assert config["joint_sets"]["fixed_k"] == 4
    assert config["joint_sets"]["k_mode"] == "fixed"

    with pytest.raises(adapter.AdapterError, match="whole number"):
        adapter.build_config_overrides(params_with_reference(joint_sets_fixed_k="four"))
    with pytest.raises(adapter.AdapterError, match=">= 1"):
        adapter.build_config_overrides(params_with_reference(joint_sets_fixed_k="0"))


@pytest.mark.parametrize("text", ["1.5, 2, 3", "1.5 2 3", "1.5,2,3", " 1.5 ,2\t3 "])
@pytest.mark.parametrize("mode", ["reference_point", "direction"])
def test_reference_xyz_builds_the_right_dict(text: str, mode: str) -> None:
    config = adapter.build_config_overrides(
        params_with_reference(reference_mode=mode, reference_xyz=text)
    )
    assert config["orientation"]["reference"] == {mode: [1.5, 2.0, 3.0]}
    assert list(config["orientation"]["reference"]) == [mode]        # exactly one key


@pytest.mark.parametrize(
    ("text", "message"),
    [("a b c", "not a number"), ("1 2", "three numbers"), ("1 2 3 4", "three numbers"),
     ("1 nan 3", "finite"), ("", "Fill the reference point")],
)
def test_bad_reference_xyz_is_an_early_error(text: str, message: str) -> None:
    with pytest.raises(adapter.AdapterError, match=message):
        adapter.build_config_overrides(params_with_reference(reference_xyz=text))


def test_a_zero_direction_and_an_unknown_mode_are_refused() -> None:
    with pytest.raises(adapter.AdapterError, match="zero vector"):
        adapter.build_config_overrides(
            params_with_reference(reference_mode="direction", reference_xyz="0 0 0"))
    with pytest.raises(adapter.AdapterError, match="reference_mode"):
        adapter.build_config_overrides(params_with_reference(reference_mode="legacy_up"))


def test_adopt_is_omitted_a_string_or_a_json_object() -> None:
    assert "adopt" not in adapter.build_config_overrides(params_with_reference(adopt=""))["joint_sets"]
    assert adapter.build_config_overrides(
        params_with_reference(adopt="selected_valid"))["joint_sets"]["adopt"] == "selected_valid"
    assert adapter.build_config_overrides(
        params_with_reference(adopt='{"K": 3}'))["joint_sets"]["adopt"] == {"K": 3}
    assert adapter.build_config_overrides(
        params_with_reference(adopt='{"method": "watson", "K": 2}'))["joint_sets"]["adopt"] == {
            "method": "watson", "K": 2}
    for bad in ("selected", "[3]", "3", "{K: 3}"):
        with pytest.raises(adapter.AdapterError, match="adopt"):
            adapter.build_config_overrides(params_with_reference(adopt=bad))


def test_an_empty_reference_stops_before_the_pipeline_is_launched(tmp_path: Path, monkeypatch) -> None:
    """The early error goes to adapter_error.txt with exit 2; run_geohazard is never called
    and no config_overrides.json is written."""
    def never(_argv):
        raise AssertionError("the pipeline must not be launched")

    monkeypatch.setattr(adapter, "run_geohazard", never)
    params_file = tmp_path / "params.json"
    params_file.write_text(
        json.dumps({**defaults_for("run"), "in_file": r"D:\clouds\a.txt"}), encoding="utf-8"
    )
    run_dir = tmp_path / "run"
    run_dir.mkdir()

    rc = adapter.main(["run", "--params", str(params_file), "--out", str(run_dir)])

    assert rc == 2
    assert (run_dir / "adapter_error.txt").read_text(encoding="utf-8") == (
        "ERROR: " + adapter.EMPTY_REFERENCE_MESSAGE + "\n")
    assert not (run_dir / "config_overrides.json").exists()
    assert not (run_dir / "outputs.json").exists()


# --------------------------------------------------------------------------- #
# The pipeline's own strict loader (sibling-dependent): the proof the plug
# speaks dd806ff
# --------------------------------------------------------------------------- #


def _pipeline_config_class():
    repo = str(SIBLING_CONFIG.parents[1])
    sys.path.insert(0, repo)
    try:
        from geohazard_pipeline.config import PipelineConfig   # read-only import
    finally:
        sys.path.remove(repo)
    return PipelineConfig


STRICT_CASES = {
    "defaults": {},
    "fixed_k": {"joint_sets_fixed_k": "4"},
    "adopt_string": {"adopt": "selected_valid"},
    "adopt_object": {"adopt": '{"K": 3}'},
    "direction": {"reference_mode": "direction", "reference_xyz": "0.3 -0.5 0.8"},
}


@sibling
@pytest.mark.parametrize("case", sorted(STRICT_CASES))
def test_the_pipelines_strict_loader_accepts_every_built_config(
    tmp_path: Path, capsys, case: str
) -> None:
    PipelineConfig = _pipeline_config_class()
    config = adapter.build_config_overrides(params_with_reference(**STRICT_CASES[case]))
    path = tmp_path / "config_overrides.json"
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")

    cfg = PipelineConfig.from_json(path)            # a refusal is SystemExit -> the test fails
    printed = capsys.readouterr()
    text = printed.out + printed.err
    assert "WARNING" not in text, text
    assert "deprecated" not in text.lower(), text

    # the values landed on the canonical keys, nothing on the retired ones
    assert cfg.kinematics.friction_deg == 34.0
    assert cfg.stereonet.display_friction_deg is None
    assert cfg.edges.min_chain_length_m == 0.4
    assert cfg.stereonet.min_chain_length_m == 0.0
    assert cfg.joint_sets.k_max == 8
    assert cfg.stereonet.exclude_sets == (-1,)
    assert cfg.hazard.friction_sweep_deg == (25.0, 30.0, 35.0, 40.0)   # the engine default, untouched
    assert cfg.assume_yes is False
    assert "facets.joint_set_max_k" not in getattr(cfg, "deprecated_keys_used", ())
    given = set(getattr(cfg, "given_keys", ()))
    assert not given & set(adapter.RETIRED_CONFIG_KEYS)
    if case == "fixed_k":
        assert (cfg.joint_sets.fixed_k, cfg.joint_sets.k_mode) == (4, "fixed")
    else:
        assert (cfg.joint_sets.fixed_k, cfg.joint_sets.k_mode) == (None, "auto")
    if case == "adopt_string":
        assert cfg.joint_sets.adopt == "selected_valid"
    elif case == "adopt_object":
        assert cfg.joint_sets.adopt == {"K": 3}
    else:
        assert cfg.joint_sets.adopt is None
    if case == "direction":
        assert cfg.orientation.reference == {"direction": [0.3, -0.5, 0.8]}
    else:
        assert cfg.orientation.reference == {"reference_point": [607760.0, 5047840.0, -10.0]}


@sibling
def test_a_pipeline_stop_with_a_message_is_exit_1_and_persisted(tmp_path: Path, monkeypatch, capsys) -> None:
    """Every dd806ff stop is SystemExit('<text>') (gap analysis section 3.4). The
    adapter must not crash on it (the v1 `int(exc.code)` did, G1 smoke run): the
    text goes to stderr and adapter_error.txt, and the exit status is 1."""
    import types

    message = ("03_facets / orientation: component 0 (12075 valid points) is ambiguous against "
               "the orientation reference: mean alignment m = -0.0297604, |m| <= "
               "orientation.min_reference_margin = 0.1.")

    def fake_main(argv):
        raise SystemExit(message)

    package = types.ModuleType("geohazard_pipeline")
    package.__path__ = []
    main_module = types.ModuleType("geohazard_pipeline.main")
    main_module.main = fake_main
    monkeypatch.setitem(sys.modules, "geohazard_pipeline", package)
    monkeypatch.setitem(sys.modules, "geohazard_pipeline.main", main_module)

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    assert adapter.run_geohazard(["x.txt"], run_dir) == 1
    assert message in capsys.readouterr().err
    assert (run_dir / "adapter_error.txt").read_text(encoding="utf-8") == "ERROR: " + message + "\n"

    main_module.main = lambda argv: (_ for _ in ()).throw(SystemExit(2))
    assert adapter.run_geohazard(["x.txt"], run_dir) == 2       # an int code passes through
    main_module.main = lambda argv: None
    assert adapter.run_geohazard(["x.txt"], run_dir) == 0


@sibling
def test_the_strict_loader_still_refuses_what_the_old_plug_sent(tmp_path: Path) -> None:
    """Why G1 exists: the v1 keys are refused or warned on at dd806ff."""
    PipelineConfig = _pipeline_config_class()
    path = tmp_path / "old.json"
    path.write_text(json.dumps({"stereonet": {"exclude_sets": [2]}}), encoding="utf-8")
    with pytest.raises(SystemExit, match="bare set id"):
        PipelineConfig.from_json(path)


# --------------------------------------------------------------------------- #
# Command building (the two acceptance string-compares)
# --------------------------------------------------------------------------- #


def test_fresh_run_to_03_matches_a_hand_written_command(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(adapter, "_tag_suffix", lambda now=None: "101112")
    params = {
        **defaults_for("run"),
        "in_file": r"D:\clouds\francon south face.txt",
        "to_stage": "03_facets",
        "tag": "test",
    }
    argv = adapter.build_cli_argv("run", params, {}, tmp_path)

    hand_written = [
        r"D:\clouds\francon south face.txt",
        "--config", str(tmp_path / "config_overrides.json"),
        "--to", "03_facets",
        "--runs-dir", str(tmp_path),
        "--tag", "test_101112",
    ]
    assert argv == hand_written
    assert r"D:\clouds\francon south face.txt" in argv  # spaces intact


def test_the_tag_gets_the_launch_time_suffix(tmp_path: Path) -> None:
    params = {**defaults_for("run"), "in_file": "a.txt", "tag": "wall"}
    argv = adapter.build_cli_argv("run", params, {}, tmp_path)
    tag = argv[argv.index("--tag") + 1]
    assert re.fullmatch(r"wall_\d{6}", tag), tag
    assert adapter._tag_suffix(__import__("datetime").datetime(2026, 11, 8, 9, 5, 7)) == "090507"


def test_resume_redo_05_matches_a_hand_written_command(tmp_path: Path) -> None:
    # fabricate the previous run: studio run folder > native folder > stages
    old_native = tmp_path / "old_studio_run" / "2026-08-20_10-00-00"
    (old_native / "05_stereonet").mkdir(parents=True)
    (old_native / "manifest.json").write_text(
        json.dumps({"input_file": r"D:\clouds\cloud.las"}), encoding="utf-8"
    )
    report_artifact = old_native / "manifest.json"

    new_run = tmp_path / "new_studio_run"
    new_run.mkdir()
    params = {**defaults_for("redo_stage"), "redo": "05_stereonet", "batch_yes": True}
    argv = adapter.build_cli_argv(
        "redo_stage", params, {"previous": str(report_artifact)}, new_run
    )

    hand_written = [
        r"D:\clouds\cloud.las",
        "--config", str(new_run / "config_overrides.json"),
        "--to", "06_hazard",
        "--resume", str(old_native.resolve()),
        "--redo", "05_stereonet",
        "--runs-dir", str(new_run),
        "--yes",
    ]
    assert argv == hand_written


def test_run_requires_exactly_one_input(tmp_path: Path) -> None:
    with pytest.raises(adapter.AdapterError, match="exactly ONE input"):
        adapter.build_cli_argv("run", defaults_for("run"), {}, tmp_path)

    params = {**defaults_for("run"), "in_file": "a.txt"}
    with pytest.raises(adapter.AdapterError, match="exactly ONE input"):
        adapter.build_cli_argv("run", params, {"cloud": "b.laz"}, tmp_path)


def test_run_accepts_a_picked_artifact(tmp_path: Path) -> None:
    argv = adapter.build_cli_argv(
        "run", defaults_for("run"), {"cloud": r"D:\ws\runs\x\canonical.laz"}, tmp_path
    )
    assert argv[0] == r"D:\ws\runs\x\canonical.laz"
    assert "--tag" not in argv     # empty tag not passed
    assert "--yes" not in argv     # batch off by default
    assert "--resume" not in argv


def test_redo_walks_up_to_the_native_folder(tmp_path: Path) -> None:
    """The picked artifact may be deep inside a stage folder."""
    native = tmp_path / "studio_run" / "2026-08-20_10-00-00"
    (native / "03_facets").mkdir(parents=True)
    (native / "manifest.json").write_text(
        json.dumps({"input_file": "cloud.txt"}), encoding="utf-8"
    )
    # the studio run folder above it also has a manifest.json (the studio's own)
    (tmp_path / "studio_run" / "manifest.json").write_text("{}", encoding="utf-8")
    deep_artifact = native / "03_facets" / "facets.csv"
    deep_artifact.write_text("a,b\n", encoding="utf-8")

    assert adapter._native_run_dir_of(str(deep_artifact)) == native.resolve()


def test_redo_rejects_a_file_outside_any_run(tmp_path: Path) -> None:
    stray = tmp_path / "stray.csv"
    stray.write_text("x", encoding="utf-8")
    with pytest.raises(adapter.AdapterError, match="not inside a geohazard run"):
        adapter._native_run_dir_of(str(stray))


def test_redo_reports_a_manifest_without_input_file(tmp_path: Path) -> None:
    native = tmp_path / "2026-08-20_10-00-00"
    (native / "05_stereonet").mkdir(parents=True)
    (native / "manifest.json").write_text("{}", encoding="utf-8")

    params = {**defaults_for("redo_stage")}
    with pytest.raises(adapter.AdapterError, match="no input_file"):
        adapter.build_cli_argv(
            "redo_stage", params, {"previous": str(native / "manifest.json")}, tmp_path
        )


# --------------------------------------------------------------------------- #
# outputs.json collection - on the file list of a real dd806ff run
# (gap analysis section 7, run A: multi_facet.txt to 06)
# --------------------------------------------------------------------------- #

DD806FF_TREE = {
    1: ["01_ingest/_DONE.json", "01_ingest/columns.json", "01_ingest/extras.npz",
        "01_ingest/points_xyz.npy", "01_ingest/spacing.json"],
    2: ["02_orientation/_DONE.json", "02_orientation/orientation.json"],
    3: ["03_facets/_DONE.json", "03_facets/facets.csv", "03_facets/joint_sets.csv",
        "03_facets/joint_set_membership.csv", "03_facets/outward_orientation.json",
        "03_facets/point_attrs.npz", "03_facets/labeled_cloud.las", "03_facets/labeled_cloud.txt"],
    4: ["04_edges/_DONE.json", "04_edges/edges.csv", "04_edges/chains.csv",
        "04_edges/merge_candidates.csv", "04_edges/degenerate_contacts.csv",
        "04_edges/point_attrs.npz", "04_edges/labeled_cloud.las", "04_edges/labeled_cloud.txt"],
    5: ["05_stereonet/_DONE.json", "05_stereonet/kinematic_summary.json",
        "05_stereonet/kinematics_record.json", "05_stereonet/face_orientation.json",
        "05_stereonet/wedge_chains.csv", "05_stereonet/facet_kinematics.csv",
        "05_stereonet/lineations.csv", "05_stereonet/edges_wedge_feasible.csv",
        "05_stereonet/sectors.csv", "05_stereonet/centreline.csv",
        "05_stereonet/stereonet_panels.png", "05_stereonet/stereonet_panels.pdf",
        "05_stereonet/stereonet_planes.png", "05_stereonet/stereonet_planes.pdf",
        "05_stereonet/panel_A_convex.png", "05_stereonet/panel_B_concave.png",
        "05_stereonet/panel_E_uncertain.png", "05_stereonet/point_attrs.npz",
        "05_stereonet/labeled_cloud.las", "05_stereonet/labeled_cloud.txt"],
    6: ["06_hazard/_DONE.json", "06_hazard/LAYER_GUIDE.txt", "06_hazard/grid_cells_face.csv",
        "06_hazard/grid_cells_plan.csv", "06_hazard/nodes.csv", "06_hazard/edge_lengths.csv",
        "06_hazard/set_spacing.csv", "06_hazard/edge_length_distribution.png",
        "06_hazard/map_face_wedge_frac.png", "06_hazard/map_face_wedge_frac.pdf",
        "06_hazard/map_plan_wedge_frac.png", "06_hazard/map_plan_wedge_frac.pdf",
        "06_hazard/point_attrs.npz", "06_hazard/labeled_cloud.las", "06_hazard/labeled_cloud.txt"],
}


def make_native(run_dir: Path, *, to_stage: int = 6) -> Path:
    """Fabricate the native run folder of a dd806ff run up to the given stage."""
    native = run_dir / "2026-11-06_20-52-25_mf"
    native.mkdir(parents=True)
    for name in ("manifest.json", "resolved_run.json", "config_used.json"):
        (native / name).write_text("{}", encoding="utf-8")
    for stage, files in DD806FF_TREE.items():
        if stage > to_stage:
            continue
        for name in files:
            path = native / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x", encoding="utf-8")
    return native


def test_collect_outputs_full_run(tmp_path: Path) -> None:
    native = make_native(tmp_path)
    outputs = adapter.collect_outputs(tmp_path)
    stamp = native.name

    assert outputs["facets"] == [stamp + "/03_facets/facets.csv"]
    assert outputs["joint_sets"] == [stamp + "/03_facets/joint_sets.csv"]
    assert outputs["edges"] == [stamp + "/04_edges/edges.csv", stamp + "/04_edges/chains.csv"]
    assert outputs["stereonet_figures"] == sorted(
        stamp + "/05_stereonet/" + n for n in (
            "panel_A_convex.png", "panel_B_concave.png", "panel_E_uncertain.png",
            "stereonet_panels.png", "stereonet_planes.png"))
    assert outputs["kinematics"] == [stamp + "/05_stereonet/kinematic_summary.json"]
    assert outputs["hazard_maps"] == [stamp + "/06_hazard/map_face_wedge_frac.png",
                                      stamp + "/06_hazard/map_plan_wedge_frac.png"]
    assert outputs["hazard_tables"] == [stamp + "/06_hazard/grid_cells_face.csv",
                                        stamp + "/06_hazard/grid_cells_plan.csv",
                                        stamp + "/06_hazard/edge_lengths.csv"]
    assert outputs["report"] == [stamp + "/manifest.json", stamp + "/resolved_run.json",
                                 stamp + "/config_used.json"]
    assert "sector_kinematics" not in _adapter_code()   # the v1 lookup is gone from the code


def test_collect_outputs_partial_run_omits_later_stages(tmp_path: Path) -> None:
    make_native(tmp_path, to_stage=3)
    outputs = adapter.collect_outputs(tmp_path)

    assert "facets" in outputs
    assert "joint_sets" in outputs
    assert "report" in outputs
    assert "edges" not in outputs
    assert "stereonet_figures" not in outputs
    assert "kinematics" not in outputs
    assert "hazard_maps" not in outputs
    assert "hazard_tables" not in outputs


def test_a_run_without_the_identity_card_still_registers_the_manifest(tmp_path: Path) -> None:
    native = make_native(tmp_path, to_stage=1)
    (native / "resolved_run.json").unlink()
    (native / "config_used.json").unlink()
    assert adapter.collect_outputs(tmp_path)["report"] == [native.name + "/manifest.json"]


def test_collect_outputs_without_a_native_folder(tmp_path: Path) -> None:
    assert adapter.collect_outputs(tmp_path) == {}


def test_adapter_error_is_persisted_for_the_shell(tmp_path: Path) -> None:
    """An early failure exits 2 AND leaves adapter_error.txt in the run folder
    (approved 2026-08-27) - interactive consoles close, the file stays."""
    params_file = tmp_path / "params.json"
    params_file.write_text(json.dumps(params_with_reference()), encoding="utf-8")

    rc = adapter.main(
        ["run", "--params", str(params_file), "--out", str(tmp_path)]
    )

    assert rc == 2  # neither an artifact nor in_file given
    assert not (tmp_path / "outputs.json").exists()
    error_text = (tmp_path / "adapter_error.txt").read_text(encoding="utf-8")
    assert "exactly ONE input" in error_text


def test_declared_outputs_match_what_collect_can_produce(engine) -> None:
    """Every key collect_outputs may emit is declared in the manifest."""
    declared = {slot.key for slot in engine.action("run").outputs}
    collectable = {
        "facets",
        "joint_sets",
        "edges",
        "stereonet_figures",
        "kinematics",
        "hazard_maps",
        "hazard_tables",
        "report",
    }
    assert collectable == declared
