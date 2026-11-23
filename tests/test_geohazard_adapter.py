"""geohazard plug - the command line, the outputs registration, provenance, main() and the runtime gate.

Split out of tests/test_geohazard_adapter.py in session V1 (2026-11-22); the shared
helpers live in tests/geohazard_support.py.

What V1 changed here (brief items 6 and 8; spec section 1.1): main() reads the
engine's interface description (EI: <pipeline>/docs/engine_interface.json, schema
"engine-interface-1") before it builds anything; every path it is about to
write must be one EI declares (drift guard); EI's "commit" is recorded in
engine_version.json and never compared; and the lists the adapter works from
are the generated form_table.json, not a second copy typed into the module.
The command line, the outputs registration and the pipeline's commit record are
as they were in plug 1.3.2.

Facts about the engine are read from EI (``interface()``, in tests marked
``sibling``) or from the generated table - they are not retyped here.
"""

from __future__ import annotations

import ast
import datetime
import importlib.util
import json
import re
import shutil
from pathlib import Path

import pytest

from lithocloud.core import load_manifest, render_argv

from geohazard_support import *  # noqa: F401,F403  (the shared names; see its __all__)
from geohazard_support import adapter

#: the brief's words (item 6): how every refusal of the runtime gate starts
SPEAKS = "this plug speaks engine-interface-1; found "
TABLE_FILE = ENGINE_DIR / "form_table.json"
#: what the fake pipeline's git says (no main() test asks the sibling's git)
PIPELINE_VERSION = {"engine": "geohazard", "pipeline_commit": "abc", "dirty": False}
#: a key the Audited form writes and the Legacy form does not (brief item 3: X35)
LOST_KEY = "kinematics.overhang_tolerance_deg"
#: brief item 1: the run options and their form fields
OPTION_FIELDS = {"to": "to_stage", "redo": "redo", "tag": "tag", "yes": "batch_yes"}


@pytest.fixture()
def engine():
    return load_manifest(ENGINE_DIR)


def table() -> dict:
    """form_table.json as it is on disk - read here, not through the adapter."""
    return json.loads(TABLE_FILE.read_text(encoding="utf-8"))


def cli_argument(name: str) -> dict:
    """EI cli.arguments[name] (only inside ``@sibling`` tests)."""
    return {argument["name"]: argument for argument in interface()["cli"]["arguments"]}[name]


def fake_interface(root: Path, name: str, *, commit: "str | None" = None, **how) -> Path:
    """write_fake_interface() in a folder of its own, *root*/*name*, so one test
    can hold several descriptions; *commit* replaces the fake's commit."""
    folder = root / name
    folder.mkdir()
    path = write_fake_interface(folder, **how)
    if commit is not None:
        data = json.loads(path.read_text(encoding="utf-8"))
        data["commit"] = commit
        path.write_text(json.dumps(data), encoding="utf-8")
    return path


def run_main(folder: Path, params: dict, *, action: str = "run", cloud: str = CLOUD,
             previous: str = "") -> "tuple[int, Path]":
    """adapter.main() with the argument list the shell renders from
    engine.yaml's command: (exit code, the run folder *folder*/run)."""
    params_file = folder / "params.json"
    params_file.write_text(json.dumps(params), encoding="utf-8")
    run_dir = folder / "run"
    run_dir.mkdir(exist_ok=True)
    _python, script, *argv = render_argv(
        load_manifest(ENGINE_DIR), action, python="python", run_dir=run_dir, params_file=params_file,
        inputs={"cloud": cloud, "previous_run": previous})
    assert script == "adapter.py"
    return adapter.main(argv), run_dir


def error_text(run_dir: Path) -> str:
    return (run_dir / "adapter_error.txt").read_text(encoding="utf-8")


# --------------------------------------------------------------------------- #
# Command building (the acceptance string-compares)
# --------------------------------------------------------------------------- #


def test_fresh_run_to_03_matches_a_hand_written_command(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(adapter, "_tag_suffix", lambda now=None: "101112")
    params = {**defaults_for("run"), "to_stage": "03_facets", "tag": "test"}
    argv = adapter.build_cli_argv("run", params, {"cloud": CLOUD}, tmp_path)

    hand_written = [
        CLOUD,
        "--config", str(tmp_path / "config_overrides.json"),
        "--to", "03_facets",
        "--runs-dir", str(tmp_path),
        "--tag", "test_101112",
    ]
    assert argv == hand_written
    assert CLOUD in argv  # spaces intact


def test_the_tag_gets_the_launch_time_suffix(tmp_path: Path) -> None:
    params = {**defaults_for("run"), "tag": "wall"}
    argv = adapter.build_cli_argv("run", params, {"cloud": "a.txt"}, tmp_path)
    tag = argv[argv.index("--tag") + 1]
    assert re.fullmatch(r"wall_\d{6}", tag), tag
    assert adapter._tag_suffix(datetime.datetime(2026, 11, 8, 9, 5, 7)) == "090507"


def test_resume_redo_05_matches_a_hand_written_command(tmp_path: Path) -> None:
    old_native = _previous_run(tmp_path)
    run_card = old_native / "resolved_run.json"

    new_run = tmp_path / "new_studio_run"
    new_run.mkdir()
    params = {**defaults_for("redo_stage"), "redo": "05_stereonet", "batch_yes": True}
    argv = adapter.build_cli_argv(
        "redo_stage", params, {"previous_run": str(run_card)}, new_run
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


def test_run_requires_the_cloud_input(tmp_path: Path) -> None:
    with pytest.raises(adapter.AdapterError, match="pick the point cloud"):
        adapter.build_cli_argv("run", defaults_for("run"), {}, tmp_path)
    with pytest.raises(adapter.AdapterError, match="pick the point cloud"):
        adapter.build_cli_argv("run", defaults_for("run"), {"cloud": "  "}, tmp_path)


def test_run_accepts_a_picked_artifact(tmp_path: Path) -> None:
    argv = adapter.build_cli_argv(
        "run", defaults_for("run"), {"cloud": r"D:\ws\runs\x\canonical.laz"}, tmp_path
    )
    assert argv[0] == r"D:\ws\runs\x\canonical.laz"
    assert "--tag" not in argv     # empty tag not passed
    assert "--yes" not in argv     # batch off by default
    assert "--resume" not in argv


def test_an_unknown_action_is_refused(tmp_path: Path) -> None:
    with pytest.raises(adapter.AdapterError, match="unknown action"):
        adapter.build_cli_argv("stereonets", defaults_for("run"), {"cloud": CLOUD}, tmp_path)


def test_redo_walks_up_from_the_run_card_or_any_deeper_artifact(tmp_path: Path) -> None:
    native = _previous_run(tmp_path)
    assert adapter._native_run_dir_of(str(native / "resolved_run.json")) == native.resolve()
    deep_artifact = native / "05_stereonet" / "wedge_chains.csv"
    deep_artifact.write_text("a,b\n", encoding="utf-8")
    assert adapter._native_run_dir_of(str(deep_artifact)) == native.resolve()


def test_redo_rejects_a_file_outside_any_run(tmp_path: Path) -> None:
    stray = tmp_path / "stray.csv"
    stray.write_text("x", encoding="utf-8")
    with pytest.raises(adapter.AdapterError, match="not inside a geohazard run"):
        adapter._native_run_dir_of(str(stray))
    with pytest.raises(adapter.AdapterError, match="run_card"):
        adapter._native_run_dir_of("")


def test_redo_reports_a_manifest_without_input_file(tmp_path: Path) -> None:
    native = tmp_path / "2026-08-20_10-00-00"
    (native / "05_stereonet").mkdir(parents=True)
    (native / "manifest.json").write_text("{}", encoding="utf-8")
    (native / "resolved_run.json").write_text("{}", encoding="utf-8")

    params = {**defaults_for("redo_stage")}
    with pytest.raises(adapter.AdapterError, match="no input_file"):
        adapter.build_cli_argv(
            "redo_stage", params, {"previous_run": str(native / "resolved_run.json")}, tmp_path
        )


def test_redo_reports_a_manifest_it_cannot_read(tmp_path: Path) -> None:
    native = _previous_run(tmp_path)
    (native / "manifest.json").write_text("{ not json", encoding="utf-8")
    with pytest.raises(adapter.AdapterError, match="cannot read"):
        adapter.build_cli_argv(
            "redo_stage", defaults_for("redo_stage"), {"previous_run": str(native / "resolved_run.json")}, tmp_path
        )


# --------------------------------------------------------------------------- #
# V1: the run options come from the table (form_table.json run_options), their
# choices from the engine (EI cli.arguments, cli.stages)
# --------------------------------------------------------------------------- #


def test_the_run_options_name_their_form_fields() -> None:
    assert {option: adapter.option_field(option) for option in OPTION_FIELDS} == OPTION_FIELDS
    assert {option: entry["field"] for option, entry in table()["run_options"].items()} == OPTION_FIELDS
    run, redo = spec_for("run"), spec_for("redo_stage")
    for option, field in OPTION_FIELDS.items():
        assert field in redo, field
        assert (field in run) == (option != "redo"), field    # 'Redo from stage': the redo form only


def test_each_run_option_goes_out_under_its_flag_of_the_table(tmp_path: Path) -> None:
    options = table()["run_options"]
    native = _previous_run(tmp_path)
    to_stage, redo = adapter.STAGES[-2], adapter.STAGES[-3]
    params = {
        **defaults_for("redo_stage"),
        options["to"]["field"]: to_stage, options["redo"]["field"]: redo,
        options["tag"]["field"]: "wall", options["yes"]["field"]: True,
    }
    argv = adapter.build_cli_argv(
        "redo_stage", params, {"previous_run": str(native / "resolved_run.json")}, tmp_path)

    def value_of(option: str) -> str:
        return argv[argv.index(options[option]["flag"]) + 1]

    assert value_of("to") == to_stage
    assert value_of("redo") == redo
    assert re.fullmatch(r"wall_\d{6}", value_of("tag")), value_of("tag")
    assert options["yes"]["flag"] in argv


@pytest.mark.parametrize("stage", adapter.STAGES)
def test_every_stage_can_be_the_one_to_stop_at(tmp_path: Path, stage: str) -> None:
    params = {**defaults_for("run"), adapter.option_field("to"): stage}
    argv = adapter.build_cli_argv("run", params, {"cloud": CLOUD}, tmp_path)
    assert argv[argv.index("--to") + 1] == stage


@sibling
def test_the_stage_choices_and_the_to_default_are_the_engines() -> None:
    """EI cli.stages; cli.arguments[to].choices / .default; cli.arguments[redo].choices."""
    to, redo = cli_argument("to"), cli_argument("redo")
    assert adapter.STAGES == tuple(interface()["cli"]["stages"])
    for action in adapter.ACTIONS:
        field = spec_for(action).field(adapter.option_field("to"))
        assert field.choices == tuple(to["choices"]), action
        assert field.default == to["default"], action
    redo_field = spec_for("redo_stage").field(adapter.option_field("redo"))
    assert redo_field.choices == tuple(redo["choices"])
    assert redo_field.default in redo["choices"]
    yes_field = spec_for("run").field(adapter.option_field("yes"))
    assert (yes_field.type, yes_field.default) == ("bool", cli_argument("yes")["default"])


@sibling
def test_the_command_line_is_one_the_engine_declares(tmp_path: Path) -> None:
    """EI cli.arguments: the one positional (the cloud) first, then declared
    flags only - an option with one value (one of its choices where it has
    some), a flag with none, each at most once."""
    arguments = interface()["cli"]["arguments"]
    assert [argument["name"] for argument in arguments if argument["type"] == "positional"] == ["input"]
    by_flag = {flag: argument for argument in arguments if argument["type"] != "positional"
               for flag in argument["flags"]}
    native = _previous_run(tmp_path)
    filled = {adapter.option_field("tag"): "wall", adapter.option_field("yes"): True}
    lines = [
        adapter.build_cli_argv("run", {**defaults_for("run"), **filled}, {"cloud": CLOUD}, tmp_path),
        adapter.build_cli_argv("redo_stage", {**defaults_for("redo_stage"), **filled},
                               {"previous_run": str(native / "resolved_run.json")}, tmp_path),
    ]
    for argv in lines:
        rest, used = argv[1:], []
        while rest:
            flag = rest.pop(0)
            assert flag in by_flag, flag
            used.append(flag)
            if by_flag[flag]["type"] == "option":
                value, choices = rest.pop(0), by_flag[flag]["choices"]
                assert choices is None or value in choices, (flag, value)
            else:
                assert by_flag[flag]["type"] == "flag", flag
        assert len(used) == len(set(used)), used
    for option, entry in table()["run_options"].items():
        assert entry["flag"] in cli_argument(option)["flags"], option


# --------------------------------------------------------------------------- #
# outputs.json collection - on the file list of a real dd806ff run
# (gap analysis section 7: run A multi_facet.txt to 06, plus run B's
# 03_facets/joint_sets/<method>/ folders and comparison.csv)
# --------------------------------------------------------------------------- #

DD806FF_TREE = {
    1: ["01_ingest/_DONE.json", "01_ingest/columns.json", "01_ingest/extras.npz",
        "01_ingest/points_xyz.npy", "01_ingest/spacing.json"],
    2: ["02_orientation/_DONE.json", "02_orientation/orientation.json"],
    3: ["03_facets/_DONE.json", "03_facets/facets.csv", "03_facets/joint_sets.csv",
        "03_facets/joint_set_membership.csv", "03_facets/outward_orientation.json",
        "03_facets/point_attrs.npz", "03_facets/labeled_cloud.las", "03_facets/labeled_cloud.txt",
        "03_facets/joint_sets/comparison.csv"],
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
        "05_stereonet/edges_wedge_feasible.txt", "05_stereonet/edges_wedge_feasible.las",
        "05_stereonet/labeled_cloud.las", "05_stereonet/labeled_cloud.txt"],
    6: ["06_hazard/_DONE.json", "06_hazard/LAYER_GUIDE.txt", "06_hazard/grid_cells_face.csv",
        "06_hazard/grid_cells_plan.csv", "06_hazard/nodes.csv", "06_hazard/edge_lengths.csv",
        "06_hazard/set_spacing.csv", "06_hazard/edge_length_distribution.png",
        "06_hazard/edge_length_distribution.pdf",
        "06_hazard/map_face_wedge_frac.png", "06_hazard/map_face_wedge_frac.pdf",
        "06_hazard/map_plan_wedge_frac.png", "06_hazard/map_plan_wedge_frac.pdf",
        "06_hazard/point_attrs.npz", "06_hazard/labeled_cloud.las", "06_hazard/labeled_cloud.txt"],
}

#: the eight files of every 03_facets/joint_sets/<method>/ folder (gap section 7, run B)
METHOD_FOLDER_FILES = ("assignments.csv", "centres.csv", "criteria.csv", "criteria_plot_data.json",
                       "criteria_{m}.png", "manifest.json", "per_k.csv", "stereonet_{m}.png")


def make_native(run_dir: Path, *, to_stage: int = 6,
                methods=("watson", "spherical_kmeans", "gmm")) -> Path:
    """Fabricate the native run folder of a dd806ff run up to the given stage."""
    native = run_dir / "2026-11-06_20-52-25_mf"
    native.mkdir(parents=True)
    for name in ("manifest.json", "resolved_run.json", "config_used.json"):
        (native / name).write_text("{}", encoding="utf-8")
    names = []
    for stage, files in DD806FF_TREE.items():
        if stage <= to_stage:
            names.extend(files)
    if to_stage >= 3:
        for method in methods:
            names.extend("03_facets/joint_sets/{0}/{1}".format(method, f.format(m=method))
                         for f in METHOD_FOLDER_FILES)
    for name in names:
        path = native / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")
    return native


def _no_excluded_files(outputs: dict) -> None:
    for files in outputs.values():
        for name in files:
            assert "labeled_cloud" not in name, name
            assert not name.endswith((".pdf", ".npz", ".npy")), name


def test_collect_outputs_full_run(tmp_path: Path) -> None:
    native = make_native(tmp_path)
    outputs = adapter.collect_outputs(tmp_path)
    s = native.name + "/"

    assert tuple(outputs) == OUTPUT_KEYS                     # every section-2.8 key, in order
    assert outputs["run_card"] == [s + "resolved_run.json"]
    assert outputs["run_manifest"] == [s + "manifest.json"]  # no engine_version.json written here
    assert outputs["config_used"] == [s + "config_used.json"]
    assert outputs["stage_reports"] == [s + st + "/_DONE.json" for st in adapter.STAGES]
    assert outputs["ingest"] == [s + "01_ingest/columns.json", s + "01_ingest/spacing.json"]
    assert outputs["orientation"] == [s + "02_orientation/orientation.json",
                                      s + "03_facets/outward_orientation.json"]
    assert outputs["facets"] == [s + "03_facets/facets.csv"]
    assert outputs["joint_sets"] == [s + "03_facets/joint_sets.csv",
                                     s + "03_facets/joint_set_membership.csv"]
    expected_search = []
    for method in ("gmm", "spherical_kmeans", "watson"):           # folder order (sorted)
        expected_search += [s + "03_facets/joint_sets/{0}/{1}".format(method, n)
                            for n in adapter.JOINT_SET_SEARCH_FILES]
    expected_search.append(s + "03_facets/joint_sets/comparison.csv")
    assert outputs["joint_set_search"] == expected_search
    assert outputs["joint_set_figures"] == (
        [s + "03_facets/joint_sets/{0}/stereonet_{0}.png".format(m) for m in ("gmm", "spherical_kmeans", "watson")]
        + [s + "03_facets/joint_sets/{0}/criteria_{0}.png".format(m) for m in ("gmm", "spherical_kmeans", "watson")])
    assert outputs["edges"] == [s + "04_edges/" + n for n in (
        "edges.csv", "chains.csv", "merge_candidates.csv", "degenerate_contacts.csv")]
    assert outputs["kinematics"] == [s + "05_stereonet/" + n for n in (
        "kinematic_summary.json", "kinematics_record.json", "face_orientation.json")]
    assert outputs["kinematic_tables"] == [s + "05_stereonet/" + n for n in (
        "wedge_chains.csv", "facet_kinematics.csv", "lineations.csv", "edges_wedge_feasible.csv",
        "sectors.csv", "centreline.csv")]
    assert outputs["stereonet_figures"] == sorted(
        s + "05_stereonet/" + n for n in (
            "panel_A_convex.png", "panel_B_concave.png", "panel_E_uncertain.png",
            "stereonet_panels.png", "stereonet_planes.png"))
    assert outputs["hazard_tables"] == [s + "06_hazard/" + n for n in (
        "grid_cells_face.csv", "grid_cells_plan.csv", "nodes.csv", "edge_lengths.csv", "set_spacing.csv")]
    assert outputs["hazard_maps"] == [s + "06_hazard/map_face_wedge_frac.png",
                                      s + "06_hazard/map_plan_wedge_frac.png",
                                      s + "06_hazard/edge_length_distribution.png"]
    assert outputs["layer_guide"] == [s + "06_hazard/LAYER_GUIDE.txt"]
    _no_excluded_files(outputs)


def test_collect_outputs_registers_engine_version_under_run_manifest(tmp_path: Path) -> None:
    native = make_native(tmp_path, to_stage=1)
    (tmp_path / "engine_version.json").write_text("{}", encoding="utf-8")
    outputs = adapter.collect_outputs(tmp_path)
    assert outputs["run_manifest"] == [native.name + "/manifest.json", "engine_version.json"]


def test_collect_outputs_partial_run_omits_later_stages(tmp_path: Path) -> None:
    make_native(tmp_path, to_stage=3, methods=("watson",))
    outputs = adapter.collect_outputs(tmp_path)

    assert set(outputs) == {"run_card", "run_manifest", "config_used", "stage_reports", "ingest",
                            "orientation", "facets", "joint_sets", "joint_set_search",
                            "joint_set_figures"}
    assert len(outputs["stage_reports"]) == 3
    assert len(outputs["joint_set_search"]) == len(adapter.JOINT_SET_SEARCH_FILES) + 1  # + comparison
    _no_excluded_files(outputs)


def test_a_k1_run_has_no_joint_set_search(tmp_path: Path) -> None:
    """multi_facet.txt (7 facets): no joint_sets/ folder at all - the keys are absent."""
    native = make_native(tmp_path, to_stage=4, methods=())
    shutil.rmtree(native / "03_facets" / "joint_sets")
    outputs = adapter.collect_outputs(tmp_path)
    assert "joint_set_search" not in outputs
    assert "joint_set_figures" not in outputs
    assert "edges" in outputs


def test_a_run_without_the_identity_card_still_registers_the_manifest(tmp_path: Path) -> None:
    native = make_native(tmp_path, to_stage=1)
    (native / "resolved_run.json").unlink()
    (native / "config_used.json").unlink()
    outputs = adapter.collect_outputs(tmp_path)
    assert outputs["run_manifest"] == [native.name + "/manifest.json"]
    assert "run_card" not in outputs and "config_used" not in outputs


def test_collect_outputs_without_a_native_folder(tmp_path: Path) -> None:
    assert adapter.collect_outputs(tmp_path) == {}


def test_declared_outputs_match_what_collect_can_produce(engine) -> None:
    """Every key collect_outputs may emit is declared in the manifest, with the
    section-2.8 types, for both actions."""
    for action in engine.actions:
        declared = {slot.key: slot.type for slot in action.outputs}
        assert tuple(declared) == OUTPUT_KEYS, action.id
        assert declared == {
            "run_card": "report", "run_manifest": "report", "config_used": "report",
            "stage_reports": "report", "ingest": "report", "orientation": "report",
            "facets": "table", "joint_sets": "table", "joint_set_search": "table",
            "joint_set_figures": "figure", "edges": "table", "kinematics": "report",
            "kinematic_tables": "table", "stereonet_figures": "figure", "hazard_tables": "table",
            "hazard_maps": "map", "layer_guide": "report",
        }


# --------------------------------------------------------------------------- #
# engine_version.json
# --------------------------------------------------------------------------- #


class _Completed:
    def __init__(self, returncode: int, stdout: str = "", stderr: str = "") -> None:
        self.returncode, self.stdout, self.stderr = returncode, stdout, stderr


def test_engine_version_records_the_siblings_commit_and_dirtiness(tmp_path: Path, monkeypatch) -> None:
    """Without an interface description: the three keys of plug 1.3.2, no more."""
    calls = []

    def fake_run(argv, **kwargs):
        calls.append((tuple(argv), kwargs.get("cwd")))
        if argv[:2] == ["git", "rev-parse"]:
            return _Completed(0, "dd806ffc19e3f7131409827b492d1db473c60a63\n")
        return _Completed(0, " M run_pipeline.py\n")

    monkeypatch.setattr(adapter.subprocess, "run", fake_run)
    path = adapter.write_engine_version(tmp_path)
    assert path == tmp_path / "engine_version.json"
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "engine": "geohazard", "pipeline_commit": "dd806ffc19e3f7131409827b492d1db473c60a63", "dirty": True}
    assert all(cwd == str(adapter.GEOHAZARD_REPO) for _, cwd in calls)   # asked in the sibling
    assert calls[1][0] == ("git", "status", "--porcelain", "--untracked-files=no")


def test_engine_version_adds_the_interface_schema_and_commit(tmp_path: Path, monkeypatch) -> None:
    """V1: the description's schema and commit beside the pipeline's commit."""
    monkeypatch.setattr(adapter, "pipeline_version", lambda: dict(PIPELINE_VERSION))
    described = adapter.load_interface(fake_interface(tmp_path, "ei", commit="d" * 40))
    recorded = {"interface_schema": "engine-interface-1", "interface_commit": "d" * 40}

    assert adapter.interface_version(described) == recorded
    path = adapter.write_engine_version(tmp_path, described)
    assert json.loads(path.read_text(encoding="utf-8")) == {**PIPELINE_VERSION, **recorded}
    path = adapter.write_engine_version(tmp_path)                # no description: as before
    assert json.loads(path.read_text(encoding="utf-8")) == PIPELINE_VERSION


def test_engine_version_is_never_fatal_without_git(tmp_path: Path, monkeypatch) -> None:
    def no_git(argv, **kwargs):
        raise FileNotFoundError("git")

    monkeypatch.setattr(adapter.subprocess, "run", no_git)
    path = adapter.write_engine_version(tmp_path)
    info = json.loads(path.read_text(encoding="utf-8"))
    assert (info["engine"], info["pipeline_commit"], info["dirty"]) == ("geohazard", None, None)
    assert "git" in info["git_error"]

    monkeypatch.setattr(adapter.subprocess, "run",
                        lambda argv, **kw: _Completed(128, "", "fatal: not a git repository"))
    info = json.loads(adapter.write_engine_version(tmp_path).read_text(encoding="utf-8"))
    assert info["pipeline_commit"] is None and "not a git repository" in info["git_error"]

    # V1: the interface description is still recorded when git is not there
    described = adapter.load_interface(fake_interface(tmp_path, "ei", commit="d" * 40))
    info = json.loads(adapter.write_engine_version(tmp_path, described).read_text(encoding="utf-8"))
    assert (info["pipeline_commit"], info["interface_commit"]) == (None, "d" * 40)
    assert "not a git repository" in info["git_error"]


def test_engine_version_is_never_fatal_without_a_folder_to_write_in(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(adapter, "pipeline_version", lambda: dict(PIPELINE_VERSION))
    described = adapter.load_interface(fake_interface(tmp_path, "ei"))
    assert adapter.write_engine_version(tmp_path / "gone") is None
    assert adapter.write_engine_version(tmp_path / "gone", described) is None
    assert not (tmp_path / "gone").exists()


# --------------------------------------------------------------------------- #
# main(): end to end around a fake pipeline
# --------------------------------------------------------------------------- #


class FakePipeline:
    """Stands in for the in-process run (adapter.run_geohazard): records each
    launch, leaves a native run folder behind when asked, returns its code."""

    def __init__(self) -> None:
        self.launches: list = []
        self.code = 0
        self.leaves_stages = 0          # 1..6: fabricate the native run folder up to that stage

    def __call__(self, argv, run_dir=None) -> int:
        self.launches.append(list(argv))
        if self.leaves_stages:
            make_native(Path(run_dir), to_stage=self.leaves_stages)
        return self.code


@pytest.fixture()
def pipeline(monkeypatch) -> FakePipeline:
    """No main() test launches the real pipeline or asks the sibling's git."""
    fake = FakePipeline()
    monkeypatch.setattr(adapter, "run_geohazard", fake)
    monkeypatch.setattr(adapter, "pipeline_version", lambda: dict(PIPELINE_VERSION))
    return fake


def test_main_registers_everything_after_a_successful_run(tmp_path: Path, monkeypatch, pipeline) -> None:
    described = json.loads(pin_interface(monkeypatch, tmp_path).read_text(encoding="utf-8"))
    params = params_with_reference(**{field_of(adapter.P_ADOPT): "selected_valid"})
    pipeline.leaves_stages = 6

    rc, run_dir = run_main(tmp_path, params)

    assert rc == 0
    assert pipeline.launches == [adapter.build_cli_argv("run", params, {"cloud": CLOUD}, run_dir)]
    assert pipeline.launches[0][0] == CLOUD
    config = json.loads((run_dir / "config_overrides.json").read_text(encoding="utf-8"))
    assert config == json.loads(json.dumps(adapter.build_config_overrides(params)))
    assert config["joint_sets"]["adopt"] == "selected_valid"
    assert json.loads((run_dir / "engine_version.json").read_text(encoding="utf-8")) == {
        **PIPELINE_VERSION, "interface_schema": described["schema"], "interface_commit": described["commit"]}
    outputs = json.loads((run_dir / "outputs.json").read_text(encoding="utf-8"))
    assert tuple(outputs) == OUTPUT_KEYS
    assert outputs["run_manifest"][1] == "engine_version.json"
    assert not (run_dir / "adapter_error.txt").exists()


def test_main_keeps_the_pipelines_exit_code_and_still_records_the_version(
        tmp_path: Path, monkeypatch, pipeline) -> None:
    described = json.loads(pin_interface(monkeypatch, tmp_path).read_text(encoding="utf-8"))
    pipeline.code = 1

    rc, run_dir = run_main(tmp_path, params_with_reference())

    assert rc == 1
    assert len(pipeline.launches) == 1
    version = json.loads((run_dir / "engine_version.json").read_text(encoding="utf-8"))
    assert version["pipeline_commit"] == PIPELINE_VERSION["pipeline_commit"]
    assert version["interface_commit"] == described["commit"]
    assert not (run_dir / "outputs.json").exists()


def test_adapter_error_is_persisted_for_the_shell(tmp_path: Path, monkeypatch, pipeline) -> None:
    """An early failure exits 2 AND leaves adapter_error.txt in the run folder
    (approved 2026-08-27) - interactive consoles close, the file stays."""
    pin_interface(monkeypatch, tmp_path)

    rc, run_dir = run_main(tmp_path, params_with_reference(), cloud="")

    assert rc == 2  # no cloud given
    assert pipeline.launches == []
    assert not (run_dir / "outputs.json").exists()
    text = error_text(run_dir)
    assert text.startswith("ERROR: ") and text.endswith("\n")
    assert "pick the point cloud" in text


def test_main_takes_the_actions_the_manifest_declares(engine) -> None:
    assert adapter.ACTIONS == tuple(action.id for action in engine.actions)


# --------------------------------------------------------------------------- #
# V1: the runtime gate - the engine's interface description is read first
# (brief item 6; spec section 1.1)
# --------------------------------------------------------------------------- #


@sibling
def test_the_siblings_interface_description_loads() -> None:
    assert adapter.INTERFACE_FILE == INTERFACE_FILE          # <pipeline>/docs/engine_interface.json
    described = adapter.load_interface()
    assert described["schema"] == "engine-interface-1"
    assert described == interface()
    assert adapter.load_interface(str(INTERFACE_FILE)) == described
    assert adapter.interface_paths(described) == set(ei_keys())


def test_load_interface_returns_the_description_it_read(tmp_path: Path, monkeypatch) -> None:
    path = fake_interface(tmp_path, "ei", commit="c" * 40)
    on_disk = json.loads(path.read_text(encoding="utf-8"))
    assert adapter.INTERFACE_SCHEMA == "engine-interface-1" == on_disk["schema"]
    assert adapter.load_interface(path) == on_disk
    assert adapter.load_interface(str(path)) == on_disk
    monkeypatch.setattr(adapter, "INTERFACE_FILE", path)
    assert adapter.load_interface() == on_disk               # the module's file, read at call time


#: what lies at the path -> (its bytes - None = nothing, "folder" = a folder -,
#: what the refusal says besides the path; "" = only that no such schema was found)
NOT_A_DESCRIPTION = {
    "a missing file": (None, "no interface description"),
    "a folder": ("folder", "unreadable"),
    "an empty file": (b"", "unreadable"),
    "text that is not JSON": (b"schema: engine-interface-1\n", "unreadable"),
    "bytes that are not UTF-8": (b"\xff\xfe{}", "unreadable"),
    "a JSON array": (b'[{"schema": "engine-interface-1"}]', ""),
    "a JSON string": (b'"engine-interface-1"', ""),
    "an object without a schema": (b'{"config": {"blocks": [], "top_level": []}}', ""),
}


def _put(folder: Path, kind: str) -> Path:
    content = NOT_A_DESCRIPTION[kind][0]
    path = folder / "found" / "engine_interface.json"
    path.parent.mkdir()
    if content == "folder":
        path.mkdir()
    elif content is not None:
        path.write_bytes(content)
    return path


@pytest.mark.parametrize("kind", NOT_A_DESCRIPTION)
def test_load_interface_refuses_what_is_not_a_description(tmp_path: Path, kind: str) -> None:
    path = _put(tmp_path, kind)
    with pytest.raises(adapter.AdapterError) as refusal:
        adapter.load_interface(path)
    text = str(refusal.value)
    assert text.startswith(SPEAKS), text
    found = text[len(SPEAKS):]
    assert str(path) in found, text                          # ... and where it looked
    says = NOT_A_DESCRIPTION[kind][1]
    if says:
        assert says in found, text
    else:
        assert "engine-interface-1" not in found, text       # it found no such schema, and does not say it did


@pytest.mark.parametrize("schema", [
    "engine-interface-2", "engine-interface-10", "engine-interface-1.1", "ENGINE-INTERFACE-1",
    "engine-interface-1 ", "", None, 1, ["engine-interface-1"],
], ids=repr)
def test_load_interface_refuses_every_other_schema(tmp_path: Path, schema) -> None:
    path = fake_interface(tmp_path, "ei", schema=schema)
    with pytest.raises(adapter.AdapterError) as refusal:
        adapter.load_interface(path)
    text = str(refusal.value)
    assert text.startswith(SPEAKS), text
    found = text[len(SPEAKS):]
    assert str(path) in found, text
    if isinstance(schema, str) and schema.strip():
        assert schema.strip() in found, text                 # the schema it found is named


#: descriptions main() must stop at: nothing there, another schema, not JSON
GATE_STOPS = ("a missing file", "another schema", "text that is not JSON")


def _stopping_interface(folder: Path, kind: str) -> Path:
    if kind == "another schema":
        return fake_interface(folder, "found", schema="engine-interface-2")
    return _put(folder, kind)


@pytest.mark.parametrize("kind", GATE_STOPS)
def test_main_stops_at_the_gate_before_anything_is_built(
        tmp_path: Path, monkeypatch, pipeline, capsys, kind: str) -> None:
    monkeypatch.setattr(adapter, "INTERFACE_FILE", _stopping_interface(tmp_path, kind))
    with pytest.raises(adapter.AdapterError) as refusal:
        adapter.load_interface()
    assert str(refusal.value).startswith(SPEAKS)

    rc, run_dir = run_main(tmp_path, params_with_reference())

    assert rc == 2
    text = error_text(run_dir)
    assert text.startswith("ERROR: " + SPEAKS) and text.endswith("\n"), text
    assert str(adapter.INTERFACE_FILE) in text, text         # where it looked ...
    if kind == "another schema":
        assert "engine-interface-2" in text, text            # ... and the schema it found there
    assert text == "ERROR: {0}\n".format(refusal.value)
    assert "ERROR: {0}".format(refusal.value) in capsys.readouterr().err
    assert pipeline.launches == []                           # the pipeline is not launched
    assert not (run_dir / "config_overrides.json").exists()  # nothing was built
    assert not (run_dir / "outputs.json").exists()


@pytest.mark.parametrize("kind", GATE_STOPS)
@pytest.mark.parametrize("case", ["an empty reference", "no cloud", "a redo of nothing"])
def test_the_gate_comes_before_every_other_check(
        tmp_path: Path, monkeypatch, pipeline, case: str, kind: str) -> None:
    """Each of these is refused in its own words while the interface
    description is there, and in the gate's words once it is not."""
    stray = tmp_path / "stray.csv"
    stray.write_text("x", encoding="utf-8")
    action, params, inputs, words = {
        "an empty reference": ("run", defaults_for("run"), {}, adapter.EMPTY_REFERENCE_MESSAGE),
        "no cloud": ("run", params_with_reference(), {"cloud": ""}, "pick the point cloud"),
        "a redo of nothing": ("redo_stage", params_with_reference("redo_stage"), {"previous": str(stray)},
                              "not inside a geohazard run"),
    }[case]

    pin_interface(monkeypatch, tmp_path)
    rc, run_dir = run_main(tmp_path, params, action=action, **inputs)
    assert rc == 2 and words in error_text(run_dir)

    monkeypatch.setattr(adapter, "INTERFACE_FILE", _stopping_interface(tmp_path, kind))
    rc, run_dir = run_main(tmp_path, params, action=action, **inputs)
    assert rc == 2
    text = error_text(run_dir)
    assert text.startswith("ERROR: " + SPEAKS), text
    assert words not in text
    assert pipeline.launches == []
    assert not (run_dir / "config_overrides.json").exists()


# --------------------------------------------------------------------------- #
# V1: the drift guard - every path about to be written exists in EI
# --------------------------------------------------------------------------- #


def test_the_drift_guard_names_every_path_the_engine_does_not_know(tmp_path: Path) -> None:
    config = adapter.build_config_overrides(params_with_reference())
    written = adapter.flat_config_keys(config)
    bare = [path for path in written if "." not in path]     # a top-level key is written bare
    assert LOST_KEY in written and bare
    lost = (LOST_KEY, bare[0])

    whole = adapter.load_interface(fake_interface(tmp_path, "whole"))
    assert adapter.check_config_against_interface(config, whole) is None
    less = adapter.load_interface(fake_interface(tmp_path, "less", drop=lost))
    with pytest.raises(adapter.AdapterError) as refusal:
        adapter.check_config_against_interface(config, less)
    text = str(refusal.value)
    assert all(path in text for path in lost), text
    assert not [path for path in written if "." in path and path != LOST_KEY and path in text], text
    assert "regenerate" in text.lower(), text


def test_main_stops_before_launch_when_the_engine_lost_a_key_the_form_writes(
        tmp_path: Path, monkeypatch, pipeline) -> None:
    params = params_with_reference()
    assert LOST_KEY in adapter.flat_config_keys(adapter.build_config_overrides(params))
    monkeypatch.setattr(adapter, "INTERFACE_FILE", fake_interface(tmp_path, "less", drop=(LOST_KEY,)))

    rc, run_dir = run_main(tmp_path, params)

    assert rc == 2
    text = error_text(run_dir)
    assert text.startswith("ERROR: ") and LOST_KEY in text, text
    assert "regenerate" in text.lower(), text
    assert pipeline.launches == []
    assert not (run_dir / "config_overrides.json").exists()


def test_a_lost_key_stops_only_the_runs_that_would_write_it(tmp_path: Path, monkeypatch, pipeline) -> None:
    """The guard reads the config about to be written, not the whole table:
    a legacy-mode preset never writes the overhang tolerance (brief item 3, X35)."""
    legacy = [name for name, mode in adapter.PRESET_MODES.items() if mode == "legacy"][0]
    params = preset_params(legacy)
    assert LOST_KEY not in adapter.flat_config_keys(adapter.build_config_overrides(params))
    monkeypatch.setattr(adapter, "INTERFACE_FILE", fake_interface(tmp_path, "less", drop=(LOST_KEY,)))

    rc, run_dir = run_main(tmp_path, params)

    assert rc == 0
    assert len(pipeline.launches) == 1
    assert (run_dir / "config_overrides.json").is_file()
    assert not (run_dir / "adapter_error.txt").exists()


@sibling
@pytest.mark.parametrize("action", adapter.ACTIONS)
@pytest.mark.parametrize("preset", sorted(adapter.PRESET_MODES))
def test_each_preset_passes_the_drift_guard_on_the_real_interface(preset: str, action: str) -> None:
    config = adapter.build_config_overrides(preset_params(preset, action, reference_xyz=REFERENCE))
    assert config
    assert adapter.check_config_against_interface(config, adapter.load_interface()) is None
    assert set(adapter.flat_config_keys(config)) <= set(ei_keys())


@sibling
def test_all_the_adapter_can_write_or_names_is_in_the_interface() -> None:
    known = adapter.interface_paths(adapter.load_interface())
    assert set(adapter.writable_config_keys()) <= known
    assert set(adapter.NAMED_PATHS) <= known
    for path, values in adapter.NAMED_CHOICES.items():
        assert set(values) <= set(ei_key(path)["choices"]), path


# --------------------------------------------------------------------------- #
# V1: "commit" is recorded, never compared
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("commit", ["0" * 40, "f" * 40, PIPELINE_VERSION["pipeline_commit"], "not a commit"])
def test_main_runs_whatever_the_interface_commit_is_and_records_it(
        tmp_path: Path, monkeypatch, pipeline, commit: str) -> None:
    """The description's commit may differ from the pipeline's HEAD or equal
    it: the run goes on either way, and the value is kept for the record."""
    monkeypatch.setattr(adapter, "INTERFACE_FILE", fake_interface(tmp_path, "ei", commit=commit))

    rc, run_dir = run_main(tmp_path, params_with_reference())

    assert rc == 0
    assert len(pipeline.launches) == 1
    assert not (run_dir / "adapter_error.txt").exists()
    assert json.loads((run_dir / "engine_version.json").read_text(encoding="utf-8")) == {
        **PIPELINE_VERSION, "interface_schema": "engine-interface-1", "interface_commit": commit}


# --------------------------------------------------------------------------- #
# V1: the adapter holds no second hand-written list - form_table.json is it
# --------------------------------------------------------------------------- #


def test_the_adapters_lists_are_the_generated_table() -> None:
    held = table()
    assert adapter.TABLE == held
    for name, key in (("ENTRIES", "entries"), ("CONTROLS", "controls"), ("STAGES", "stages"),
                      ("RETIRED_CONFIG_KEYS", "never_written"), ("LEGACY_ONLY_KEYS", "legacy_paths")):
        assert held[key], key                                             # the comparison is not of nothing
        assert list(getattr(adapter, name)) == held[key], name
    assert held["gates"]
    assert adapter._GATES == {field: (gate[0], gate[1], tuple(gate[2])) for field, gate in held["gates"].items()}
    assert adapter.PRESET_MODES == held["presets"]["modes"]
    assert adapter.DEFAULT_PRESET == held["presets"]["default"]
    assert held["interface_schema"] == adapter.INTERFACE_SCHEMA            # generated for the schema it speaks


def test_the_tables_presets_are_those_of_the_presets_file() -> None:
    presets = json.loads(PRESETS_FILE.read_text(encoding="utf-8"))
    assert set(adapter.PRESET_MODES) == set(presets["presets"])
    assert adapter.DEFAULT_PRESET == presets["default"]


@pytest.mark.parametrize("name", ["params_run.json", "params_redo.json"])
def test_the_gates_are_the_visible_when_rules_of_the_form(name: str) -> None:
    fields = json.loads((ENGINE_DIR / name).read_text(encoding="utf-8"))["fields"]
    default_of = {field["key"]: field["default"] for field in fields}
    assert adapter.PRESET_KEY not in default_of                           # the shell's own controller, not a field
    default_of[adapter.PRESET_KEY] = json.loads(PRESETS_FILE.read_text(encoding="utf-8"))["default"]
    rules = {
        field["key"]: (rule["field"], default_of[rule["field"]], tuple(rule["in"]))
        for field in fields for rule in [field.get("visible_when")] if rule
    }
    assert rules
    assert adapter._GATES == rules


def _code_strings(path: Path) -> "list[str]":
    """Every string a module's code holds; docstrings are left out (and
    comments are not code)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                    and isinstance(first.value.value, str)):
                docstrings.add(id(first.value))
    return [node.value for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings]


def test_the_adapters_code_types_no_config_path_but_those_of_its_named_rules() -> None:
    """The only config paths typed in adapter.py are NAMED_PATHS (the rules it
    states itself); every other path reaches it through the table."""
    held = table()
    paths = ({entry["path"] for entry in held["entries"]} | set(held["never_written"])
             | set(held["legacy_paths"]) | set(adapter.writable_config_keys()))
    strings = _code_strings(ENGINE_DIR / "adapter.py")
    assert {text for text in strings if text in paths} == set(adapter.NAMED_PATHS)
    dotted = [path for path in paths if "." in path]
    mentions = [text for text in strings if text not in paths and any(path in text for path in dotted)]
    assert mentions == [], "a config path typed inside a text of adapter.py"


def test_a_missing_table_reads_as_an_empty_one(tmp_path: Path) -> None:
    assert adapter._read_table(tmp_path / "form_table.json") == {}
    assert adapter._read_table(TABLE_FILE) == table()
    assert adapter._read_table() == table()                               # the default: beside adapter.py


@pytest.fixture()
def bare_adapter(tmp_path: Path):
    """A copy of adapter.py with no form_table.json beside it, loaded by path -
    what the generator has when it writes the table for the first time."""
    folder = tmp_path / "lithocloud" / "engines" / "geohazard"
    folder.mkdir(parents=True)
    shutil.copyfile(ENGINE_DIR / "adapter.py", folder / "adapter.py")
    spec = importlib.util.spec_from_file_location("geohazard_adapter_without_table", folder / "adapter.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_adapter_imports_without_its_table(bare_adapter) -> None:
    assert bare_adapter.TABLE == {}
    assert (bare_adapter.ENTRIES, bare_adapter.CONTROLS, bare_adapter.STAGES) == ((), (), ())
    assert (bare_adapter.RETIRED_CONFIG_KEYS, bare_adapter.LEGACY_ONLY_KEYS) == ((), ())
    assert bare_adapter._GATES == {} and bare_adapter.PRESET_MODES == {}
    assert bare_adapter.writable_config_keys() == ()
    # what the generator borrows from the module is there all the same
    source = (ENGINE_DIR / "tools" / "gen_params.py").read_text(encoding="utf-8")
    borrowed = set(re.findall(r"self\.adapter\.(\w+)", source))
    assert borrowed
    for name in borrowed:                 # functions, and the writers' "not written" sentinel
        assert callable(getattr(bare_adapter, name)) or name == "OMIT", name
    assert bare_adapter.OMIT is not None


def test_with_table_gives_a_copy_that_reads_the_table_it_is_handed(bare_adapter) -> None:
    """The generator's last check: a private copy of the module that reads a
    table it has not written yet - the committed one here, so the copy builds
    exactly what the module builds; neither the module nor the file changes."""
    table = json.loads((ENGINE_DIR / "form_table.json").read_text(encoding="utf-8"))
    before = (ENGINE_DIR / "form_table.json").read_bytes()
    copy = bare_adapter.with_table(table)
    assert copy is not bare_adapter and bare_adapter.TABLE == {}
    assert copy.TABLE == table and copy.ENTRIES == adapter.ENTRIES and copy._GATES == adapter._GATES
    params = params_with_reference()
    assert copy.build_config_overrides(params) == adapter.build_config_overrides(params)
    assert (ENGINE_DIR / "form_table.json").read_bytes() == before


@sibling
def test_the_generator_writes_the_same_files_from_an_adapter_without_its_table(bare_adapter) -> None:
    inputs = generator.read_inputs()
    files = generator.build(*inputs, adapter=bare_adapter).files()
    assert set(files) == set(generator.GENERATED)
    assert files == generator.build(*inputs).files()
