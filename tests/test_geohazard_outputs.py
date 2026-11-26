"""geohazard plug - the results registration, outputs.json (session V2, item 5).

What V2 builds (docs/specs/engine-geohazard-v2.md section 1.10): the output
keys and their files come from the generated table (form_table.json
'outputs', every file a path of the interface description's outputs.folders),
expanded on the run folder by adapter.collect_outputs: <method> over the
methods that ran (03_facets/_DONE.json, never the edge_free/ folder), the other
placeholders by globbing. New keys: joint_set_edge_free, set_probability,
direct_toppling, edge_clouds, edge_free_stereonets, dips_export and the
optional labeled_cloud; kinematic_tables and kinematics gain the F-1 files;
stereonet_figures loses the two new figures. Never registered: the .pdf twins,
the arrays, the 03-05 labeled clouds, progress.json. Missing files are skipped
silently; a 0-byte CSV is a table.

Three levels:
* on a fake tree built from the table (no sibling needed);
* on a fake tree built from EI outputs.folders, compared with a key -> file
  map built HERE from the brief's own words (key_by_the_brief), not from the
  table;
* on a real six-stage run of the pipeline (FAM4 cloud, the Working-set preset,
  unattended, adopt selected_valid; about two minutes) - and the stereonets
  action on that run.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from lithocloud.core import load_manifest

from geohazard_support import *  # noqa: F401,F403  (the shared names; see its __all__)
from geohazard_support import adapter

METHODS = ("watson", "spherical_kmeans", "gmm")


def by_key(outputs: dict) -> dict:
    return {key: sorted(files) for key, files in outputs.items()}


def table_files(key: str) -> list:
    return next(spec["files"] for spec in adapter.OUTPUTS if spec["key"] == key)


# --------------------------------------------------------------------------- #
# On a fake tree built from the table (no sibling)
# --------------------------------------------------------------------------- #


def test_every_key_of_a_full_run_is_registered_in_the_manifests_order(tmp_path: Path) -> None:
    native = fake_native(tmp_path, methods=METHODS)
    outputs = adapter.collect_outputs(tmp_path, {"register_labeled_cloud": True})
    assert tuple(outputs) == OUTPUT_KEYS
    s = native.name + "/"
    assert outputs["joint_set_search"][:4] == [s + "03_facets/joint_sets/{0}/centres.csv".format(m) for m in METHODS] + [
        s + "03_facets/joint_sets/watson/assignments.csv"]          # file by file, the methods in the record's order
    assert outputs["joint_set_search"][-1] == s + "03_facets/joint_sets/comparison.csv"
    assert outputs["joint_set_figures"] == [s + "03_facets/joint_sets/{0}/stereonet_{0}.png".format(m) for m in METHODS] + [
        s + "03_facets/joint_sets/{0}/criteria_{0}.png".format(m) for m in METHODS]
    assert outputs["joint_set_edge_free"][0] == s + "03_facets/joint_sets/edge_free/stereonet_comparison.png"
    assert outputs["stereonet_figures"][0] == s + "05_stereonet/stereonet_panels.png"
    assert outputs["kinematic_tables"][:2] == [s + "05_stereonet/wedge_by_class_and_pair.csv",
                                               s + "05_stereonet/planar_toppling_by_set.csv"]
    assert outputs["labeled_cloud"] == [s + "06_hazard/labeled_cloud.las"]
    assert outputs["hazard_maps"] == [s + "06_hazard/map_face_wedge_frac.png", s + "06_hazard/edge_length_distribution.png"]


def test_the_edge_free_folder_is_never_a_method(tmp_path: Path) -> None:
    """V2 item 5 (GA1 Table 2a): the per-method loop no longer enters edge_free/."""
    native = fake_native(tmp_path, methods=("watson",))
    for name in ("manifest.json", "centres.csv", "stereonet_edge_free.png", "criteria_edge_free.png"):
        (native / "03_facets" / "joint_sets" / "edge_free" / name).write_text("x", encoding="utf-8")
    outputs = adapter.collect_outputs(tmp_path)
    for key in ("joint_set_search", "joint_set_figures"):
        assert not [name for name in outputs[key] if "/edge_free/" in name], key
    assert native.name + "/03_facets/joint_sets/edge_free/manifest.json" in outputs["joint_set_edge_free"]


def test_the_methods_are_read_from_the_stage_03_record(tmp_path: Path) -> None:
    native = fake_native(tmp_path, methods=("gmm", "watson"))
    (native / "03_facets" / "joint_sets" / "spherical_kmeans").mkdir()      # a folder that is not on the record
    (native / "03_facets" / "joint_sets" / "spherical_kmeans" / "centres.csv").write_text("x", encoding="utf-8")
    assert adapter.methods_run(native) == ["gmm", "watson"]
    search = adapter.collect_outputs(tmp_path)["joint_set_search"]
    assert not [name for name in search if "spherical_kmeans" in name]
    assert search.index(native.name + "/03_facets/joint_sets/gmm/centres.csv") < search.index(
        native.name + "/03_facets/joint_sets/watson/centres.csv")


@pytest.mark.parametrize("record", ["", "{ not json", "[]", '{"stats": {"joint_sets": {}}}',
                                    '{"stats": {"joint_sets": {"method_outputs": {"methods_run": "watson"}}}}',
                                    '{"stats": {"joint_sets": {"method_outputs": {"methods_run": ["..", "a/b", 3]}}}}'])
def test_an_unreadable_or_strange_method_record_registers_no_method_file(tmp_path: Path, record: str) -> None:
    native = fake_native(tmp_path, methods=("watson",))
    (native / "03_facets" / "_DONE.json").write_text(record, encoding="utf-8")
    assert adapter.methods_run(native) == []
    outputs = adapter.collect_outputs(tmp_path)
    assert "joint_set_figures" not in outputs
    assert outputs["joint_set_search"] == [native.name + "/03_facets/joint_sets/comparison.csv"]


def test_never_registered_files_stay_unregistered(tmp_path: Path) -> None:
    native = fake_native(tmp_path, methods=("watson",))
    never = ["progress.json", "01_ingest/points_xyz.npy", "01_ingest/extras.npz", "02_orientation/points_xyz.npy",
             "03_facets/point_attrs.npz", "03_facets/labeled_cloud.txt", "03_facets/labeled_cloud.las",
             "04_edges/labeled_cloud.txt", "05_stereonet/labeled_cloud.las", "05_stereonet/stereonet_panels.pdf",
             "05_stereonet/edges_wedge_feasible.las", "05_stereonet/set_probability.pdf",
             "06_hazard/labeled_cloud.txt", "06_hazard/map_face_wedge_frac.pdf", "06_hazard/point_attrs.npz",
             "03_facets/joint_sets/edge_free/fit_edge_class.npz", "03_facets/joint_sets/edge_free/stereonet_all.pdf",
             "analysis/stereonets/stereonet_all.pdf", "analysis/stereonets/FAILED.json"]
    for name in never:
        (native / name).parent.mkdir(parents=True, exist_ok=True)
        (native / name).write_text("x", encoding="utf-8")
    registered = {name for files in adapter.collect_outputs(tmp_path, {"register_labeled_cloud": True}).values()
                  for name in files}
    assert not {native.name + "/" + name for name in never} & registered


def test_the_two_new_05_figures_left_stereonet_figures(tmp_path: Path) -> None:
    native = fake_native(tmp_path)
    outputs = adapter.collect_outputs(tmp_path)
    s = native.name + "/05_stereonet/"
    assert s + "set_probability.png" in outputs["set_probability"]
    assert s + "direct_toppling.png" in outputs["direct_toppling"]
    assert not {s + "set_probability.png", s + "direct_toppling.png"} & set(outputs["stereonet_figures"])


@pytest.mark.parametrize("value", [False, None, "true", 1])
def test_the_labeled_cloud_only_when_its_box_is_ticked(tmp_path: Path, value) -> None:
    fake_native(tmp_path)
    assert "labeled_cloud" not in adapter.collect_outputs(tmp_path, {"register_labeled_cloud": value})
    assert "labeled_cloud" not in adapter.collect_outputs(tmp_path)
    assert "labeled_cloud" in adapter.collect_outputs(tmp_path, {"register_labeled_cloud": True})


def test_the_edge_clouds_of_a_redo_are_skipped_when_the_resumed_run_has_a_06(tmp_path: Path) -> None:
    """Mohammad, 2026-11-23: a redone 05 writes its clouds with the per-point
    columns of the resumed run's 06 (EI outputs.rules[11]; GA2 E5)."""
    fake_native(tmp_path / "new")
    resumed = tmp_path / "old" / "2026-11-20_10-00-00_audited"
    mark_done(resumed, "05_stereonet")
    assert "edge_clouds" in adapter.collect_outputs(tmp_path / "new", resumed=resumed)
    mark_done(resumed, "06_hazard")
    outputs = adapter.collect_outputs(tmp_path / "new", resumed=resumed)
    assert "edge_clouds" not in outputs and "stereonet_figures" in outputs
    assert "edge_clouds" in adapter.collect_outputs(tmp_path / "new")            # the run action


def test_the_resumed_runs_06_is_found_along_its_chain(tmp_path: Path) -> None:
    fake_native(tmp_path / "new")
    first = tmp_path / "first" / "2026-11-19_10-00-00_audited"
    mark_done(first, "06_hazard")
    resumed = tmp_path / "old" / "2026-11-20_10-00-00_audited"
    mark_done(resumed, "05_stereonet")
    (resumed / "manifest.json").write_text(json.dumps({"resume_from": str(first)}), encoding="utf-8")
    assert "edge_clouds" not in adapter.collect_outputs(tmp_path / "new", resumed=resumed)


def test_the_labeled_cloud_of_a_redo_is_skipped_when_the_resumed_run_has_a_06(tmp_path: Path) -> None:
    """Mohammad, 2026-11-23: as edge_clouds - a redone 06 can carry that run's 06 columns."""
    fake_native(tmp_path / "new")
    resumed = tmp_path / "old" / "2026-11-20_10-00-00_audited"
    mark_done(resumed, "05_stereonet")
    ticked = {"register_labeled_cloud": True}
    assert "labeled_cloud" in adapter.collect_outputs(tmp_path / "new", ticked, resumed=resumed)
    mark_done(resumed, "06_hazard")
    assert "labeled_cloud" not in adapter.collect_outputs(tmp_path / "new", ticked, resumed=resumed)
    assert "labeled_cloud" in adapter.collect_outputs(tmp_path / "new", ticked)


def test_a_failed_s1_diagnostic_registers_neither_of_its_keys(tmp_path: Path) -> None:
    """Mohammad, 2026-11-23: its partial files are not shown as results; the
    shell's 'declared output missing' warning then marks the gap."""
    native = fake_native(tmp_path)
    assert {"edge_free_stereonets", "dips_export"} <= set(adapter.collect_outputs(tmp_path))
    (native / "analysis" / "stereonets" / "FAILED.json").write_text("{}", encoding="utf-8")
    outputs = adapter.collect_outputs(tmp_path)
    assert "edge_free_stereonets" not in outputs and "dips_export" not in outputs
    assert "joint_set_edge_free" in outputs                    # stage 03's own edge-free evidence stays


def _redo_main(tmp_path: Path, monkeypatch, *, resumed_has_06: bool) -> dict:
    """main() of the redo action around a FakeEngine that leaves a full native folder."""
    pin_interface(monkeypatch, tmp_path)
    engine = fake_engine(monkeypatch)
    engine.leaves = fake_native
    earlier = preset_params("audited", reference_xyz=REFERENCE)
    stages = adapter.STAGES if resumed_has_06 else adapter.STAGES[:-1]
    previous = previous_studio_run(tmp_path, earlier, done=stages)          # V3: a run the redo plan can read
    params = preset_params("audited", "redo_stage", reference_xyz=REFERENCE, register_labeled_cloud=True,
                           redo="05_stereonet")
    (tmp_path / "params.json").write_text(json.dumps(params), encoding="utf-8")
    run_dir = tmp_path / "redo_run"
    run_dir.mkdir()
    code = adapter.main(["redo_stage", "--params", str(tmp_path / "params.json"), "--out", str(run_dir),
                         "--cloud=", "--previous=" + str(previous / "resolved_run.json")])
    assert code == 0
    return json.loads((run_dir / "outputs.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("resumed_has_06", [False, True], ids=["resumed run without 06", "resumed run with 06"])
def test_main_applies_the_redo_rule_to_the_two_clouds(tmp_path: Path, monkeypatch, resumed_has_06: bool) -> None:
    outputs = _redo_main(tmp_path, monkeypatch, resumed_has_06=resumed_has_06)
    for key in ("edge_clouds", "labeled_cloud"):
        assert (key in outputs) is not resumed_has_06, key
    assert "stereonet_figures" in outputs


def test_missing_files_are_skipped_and_an_empty_csv_is_a_table(tmp_path: Path) -> None:
    native = fake_native(tmp_path, stages=adapter.STAGES[:4])        # a --to 04_edges run
    (native / "04_edges" / "degenerate_contacts.csv").write_bytes(b"")
    outputs = adapter.collect_outputs(tmp_path)
    assert native.name + "/04_edges/degenerate_contacts.csv" in outputs["edges"]
    for key in ("kinematics", "kinematic_tables", "stereonet_figures", "set_probability", "direct_toppling",
                "edge_clouds", "hazard_tables", "hazard_maps", "layer_guide", "labeled_cloud"):
        assert key not in outputs, key
    assert len(outputs["stage_reports"]) == 4
    assert "edge_free_stereonets" in outputs                       # analysis/ comes with a computed 04


def test_engine_version_joins_the_run_manifest(tmp_path: Path) -> None:
    native = fake_native(tmp_path, stages=adapter.STAGES[:1])
    assert adapter.collect_outputs(tmp_path)["run_manifest"] == [native.name + "/manifest.json"]
    (tmp_path / "engine_version.json").write_text("{}", encoding="utf-8")
    assert adapter.collect_outputs(tmp_path)["run_manifest"] == [native.name + "/manifest.json", "engine_version.json"]


def test_no_native_folder_registers_nothing(tmp_path: Path) -> None:
    assert adapter.collect_outputs(tmp_path) == {}


def test_the_manifest_declares_every_key_with_the_tables_type() -> None:
    engine = load_manifest(ENGINE_DIR)
    table = [(spec["key"], spec["type"]) for spec in adapter.OUTPUTS]
    assert [key for key, _type in table] == list(OUTPUT_KEYS)
    for action in RUN_ACTIONS:
        assert [(slot.key, slot.type) for slot in engine.action(action).outputs] == table, action
    assert {slot.type for action in engine.actions for slot in action.outputs} <= {
        "pointcloud", "table", "figure", "map", "report"}


# --------------------------------------------------------------------------- #
# On a tree built from EI outputs.folders, against the brief's own words
# --------------------------------------------------------------------------- #

KINEMATICS = {"kinematic_summary.json", "kinematics_record.json", "face_orientation.json", "kinematic_tables.json"}
SET_PROBABILITY = {"set_probability.csv", "set_probability.json", "set_probability.png"}
DIRECT_TOPPLING = {"direct_toppling_by_class_and_pair.csv", "direct_toppling_chains.csv", "direct_toppling.json",
                   "direct_toppling.png"}
EDGE_FREE_03 = {"stereonet_comparison.png", "stereonet_all.png", "stereonet_clean.png", "stereonet_edge.png",
                "clean_facets.csv", "fit_population.csv", "manifest.json"}
EDGE_FREE_S1 = {"stereonet_comparison.png", "stereonet_all.png", "stereonet_clean.png", "stereonet_edge.png",
                "fisher_points.csv", "fisher_facets.csv", "manifest.json", "plot_data.json"}


def key_by_the_brief(relative: str, methods, *, ticked: bool, failed: bool = False) -> "str | None":
    """Session V2 item 5 (and the 1.4.0 keys it keeps), written out here: the
    output key of one file of the native run folder, or None. *failed*: the
    S-1 diagnostic left FAILED.json - then neither of its keys (Mohammad,
    2026-11-23)."""
    folder, _slash, name = relative.rpartition("/")
    if folder == "":
        return {"resolved_run.json": "run_card", "manifest.json": "run_manifest",
                "config_used.json": "config_used"}.get(name)
    if name == "_DONE.json" and folder in adapter.STAGES:
        return "stage_reports"
    if folder == "01_ingest":
        return "ingest" if name in ("columns.json", "spacing.json") else None
    if relative in ("02_orientation/orientation.json", "03_facets/outward_orientation.json"):
        return "orientation"
    if folder == "03_facets":
        return {"facets.csv": "facets", "joint_sets.csv": "joint_sets",
                "joint_set_membership.csv": "joint_sets"}.get(name)
    if folder == "03_facets/joint_sets":
        return "joint_set_search" if name == "comparison.csv" else None
    if folder == "03_facets/joint_sets/edge_free":
        return "joint_set_edge_free" if name in EDGE_FREE_03 else None
    if folder.startswith("03_facets/joint_sets/"):
        method = folder.rsplit("/", 1)[1]
        if method not in methods or name.endswith(".pdf"):
            return None
        return "joint_set_figures" if name in ("stereonet_{0}.png".format(method), "criteria_{0}.png".format(method)) \
            else "joint_set_search"
    if folder == "04_edges":
        return "edges" if name.endswith(".csv") else None
    if folder == "05_stereonet":
        if name in KINEMATICS:
            return "kinematics"
        if name in SET_PROBABILITY:
            return "set_probability"
        if name in DIRECT_TOPPLING:
            return "direct_toppling"
        if name.startswith("edges_") and name.endswith(".txt"):
            return "edge_clouds"
        if name.endswith(".png"):
            return "stereonet_figures"
        if name.endswith(".csv"):
            return "kinematic_tables"
        return None
    if folder == "06_hazard":
        if name == "labeled_cloud.las":
            return "labeled_cloud" if ticked else None
        if name.endswith(".csv"):
            return "hazard_tables"
        if name.endswith(".png"):
            return "hazard_maps"
        return "layer_guide" if name == "LAYER_GUIDE.txt" else None
    if folder == "analysis/stereonets":
        if failed:
            return None
        if name in ("dips_points.csv", "dips_facets.csv"):
            return "dips_export"
        return "edge_free_stereonets" if name in EDGE_FREE_S1 else None
    return None


def expected_outputs(native: Path, run_dir: Path, methods, *, ticked: bool) -> dict:
    """The key -> files map the brief asks for, over the files of *native*."""
    expected: dict = {}
    failed = (native / "analysis" / "stereonets" / "FAILED.json").is_file()
    for path in sorted(native.rglob("*")):
        if path.is_file():
            key = key_by_the_brief(path.relative_to(native).as_posix(), methods, ticked=ticked, failed=failed)
            if key is not None:
                expected.setdefault(key, []).append(path.relative_to(run_dir).as_posix())
    return by_key(expected)


def ei_tree(native: Path, methods) -> "list[str]":
    """Every path of EI outputs.folders under *native*: <method> over *methods*,
    <mode> face and plan, <name> the entry's names, <n> 0 and 1."""
    made = []
    for folder in interface()["outputs"]["folders"]:
        for item in folder["files"]:
            paths = [item["path"]]
            for placeholder, values in (("<method>", methods), ("<mode>", ("face", "plan")),
                                        ("<name>", item.get("names") or ("layer",)), ("<n>", ("0", "1"))):
                paths = [path.replace(placeholder, value) for path in paths for value in values] \
                    if any(placeholder in path for path in paths) else paths
            made.extend(paths)
    for relative in made:
        (native / relative).parent.mkdir(parents=True, exist_ok=True)
        (native / relative).write_text("x", encoding="utf-8")
    record = {"stats": {"joint_sets": {"method_outputs": {"methods_run": list(methods)}}}}
    (native / "03_facets" / "_DONE.json").write_text(json.dumps(record), encoding="utf-8")
    return sorted(set(made))


@sibling
@pytest.mark.parametrize("failed", [False, True], ids=["S-1 written", "S-1 failed"])
@pytest.mark.parametrize("ticked", [False, True], ids=["labeled cloud off", "labeled cloud ticked"])
def test_a_tree_of_every_interface_output_registers_as_the_brief_says(tmp_path: Path, ticked: bool, failed: bool) -> None:
    native = tmp_path / "2026-11-23_10-00-00_working_set"
    made = ei_tree(native, METHODS)
    assert len(made) > 150 and "analysis/stereonets/FAILED.json" in made
    if not failed:
        (native / "analysis" / "stereonets" / "FAILED.json").unlink()
    outputs = adapter.collect_outputs(tmp_path, {"register_labeled_cloud": ticked})
    expected = expected_outputs(native, tmp_path, METHODS, ticked=ticked)
    assert by_key(outputs) == expected
    missing = (set() if ticked else {"labeled_cloud"}) | ({"edge_free_stereonets", "dips_export"} if failed else set())
    assert set(expected) == set(OUTPUT_KEYS) - missing


# --------------------------------------------------------------------------- #
# On a real six-stage run (sibling; about two minutes)
# --------------------------------------------------------------------------- #

#: the four-family cloud of the pipeline's own tests (GA1 section 11.2, FAM4),
#: written by a child that imports the sibling's test module without bytecode
BUILD_FAM4 = (
    "import sys; sys.path.insert(0, sys.argv[1]); "
    "from tests.test_k2_model_selection import build, write_cloud; "
    "x, n, _labels, _specs = build({'A': 8, 'B': 8, 'C': 8, 'D': 8}); "
    "print(len(x), write_cloud(sys.argv[2], x, n))"
)
#: the V1 smoke run's settings (a direction away from the rock)
FAM4_REFERENCE = {"reference_mode": "direction", "reference_xyz": [0.3, -0.5, 0.8]}


@pytest.fixture(scope="module")
def real_run(tmp_path_factory):
    if not (SIBLING_CONFIG.is_file() and INTERFACE_FILE.is_file()):
        pytest.skip("../geohazard-pipeline is not checked out beside this repo")
    root = tmp_path_factory.mktemp("geohazard_real_run")
    cloud = root / "fam4.txt"
    subprocess.run([sys.executable, "-B", "-c", BUILD_FAM4, str(PIPELINE_DIR), str(cloud)],
                   cwd=str(root), check=True, capture_output=True, text=True)
    params = preset_params("working_set", batch_yes=True, adopt="selected_valid", register_labeled_cloud=True,
                           **FAM4_REFERENCE)
    (root / "params.json").write_text(json.dumps(params), encoding="utf-8")
    run_dir = root / "run"
    run_dir.mkdir()
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PYTHONDONTWRITEBYTECODE", "1")          # nothing written into the sibling, not even .pyc
        code = adapter.main(["run", "--params", str(root / "params.json"), "--out", str(run_dir),
                             "--cloud=" + str(cloud)])
    return {"code": code, "run_dir": run_dir, "root": root}


@sibling
def test_a_real_six_stage_run_registers_what_the_interface_and_the_brief_say(real_run) -> None:
    run_dir = real_run["run_dir"]
    assert real_run["code"] == 0, (run_dir / "adapter_error.txt").read_text(encoding="utf-8")
    native = adapter.find_native_run_dir(run_dir)
    assert native.name.endswith("_working_set")                   # the preset's tag, as given
    methods = adapter.methods_run(native)
    assert methods == list(METHODS)                               # the Working set's three methods
    outputs = json.loads((run_dir / "outputs.json").read_text(encoding="utf-8"))
    on_disk = expected_outputs(native, run_dir, methods, ticked=True)
    on_disk["run_manifest"] = sorted(on_disk["run_manifest"] + ["engine_version.json"])
    assert by_key(outputs) == on_disk
    # ... and from the interface's own list: every EI path, expanded on this disk
    from_ei = set()
    for folder in interface()["outputs"]["folders"]:
        for item in folder["files"]:
            for path in adapter._expand(native, item["path"], methods):
                from_ei.add(path.relative_to(native).as_posix())
    on_disk_files = {path.relative_to(native).as_posix() for path in native.rglob("*") if path.is_file()}
    assert on_disk_files <= from_ei                               # the interface names every file of the run
    registered = {name for files in outputs.values() for name in files if name != "engine_version.json"}
    assert registered <= {native.relative_to(run_dir).as_posix() + "/" + name for name in from_ei}
    for key in ("joint_set_edge_free", "set_probability", "direct_toppling", "edge_clouds",
                "edge_free_stereonets", "dips_export", "labeled_cloud"):
        assert outputs.get(key), key


@sibling
def test_the_stereonets_action_rebuilds_the_real_runs_stereonets(real_run, tmp_path: Path) -> None:
    assert real_run["code"] == 0
    native = adapter.find_native_run_dir(real_run["run_dir"])
    params_file = tmp_path / "params.json"
    params_file.write_text("{}", encoding="utf-8")
    job = tmp_path / "job"
    job.mkdir()
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PYTHONDONTWRITEBYTECODE", "1")
        code = adapter.main(["stereonets", "--params", str(params_file), "--out", str(job),
                             "--previous=" + str(native / "resolved_run.json")])
    assert code == 0, (job / "adapter_error.txt").read_text(encoding="utf-8")
    assert json.loads((job / "outputs.json").read_text(encoding="utf-8")) == {
        "stereonets_report": ["stereonets_report.json"]}
    report = json.loads((job / "stereonets_report.json").read_text(encoding="utf-8"))
    folder = native.resolve() / "analysis" / "stereonets"
    assert report["files"] == sorted(str(path) for path in folder.rglob("*") if path.is_file())
    assert {Path(name).name for name in report["files"]} >= {
        "stereonet_comparison.png", "fisher_points.csv", "fisher_facets.csv", "manifest.json", "plot_data.json"}
