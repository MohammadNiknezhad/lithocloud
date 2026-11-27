"""Session L3: the geohazard plug's live file (amendment A14, architecture
section 26) - the live_outputs block of run and redo_stage, what the file
lists (collect_outputs with one switch: the methods from their folders while
03_facets has no _DONE.json yet), the adapter rewriting it while the engine
runs (a real child process stands in for the engine, gated step by step by
the test), its last write equal to outputs.json after exit code 0, the file
left in place after a failure and a cancel, and a write that fails never
changing the outcome. Every wait is on a condition."""

from __future__ import annotations

import json
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

from geohazard_support import (
    CLOUD,
    ENGINE_DIR,
    REFERENCE,
    RUN_ACTIONS,
    adapter,
    fake_engine,
    fake_native,
    params_with_reference,
    pin_interface,
    preset_params,
    previous_studio_run,
)
from lithocloud.core import LiveOutputsSpec, load_manifest, render_argv
from lithocloud.core.live_outputs import LIVE_POLL_MS_MAX, LIVE_POLL_MS_MIN
from lithocloud.core.prompt_panel import ROLES

TABLE = json.loads((ENGINE_DIR / "form_table.json").read_text(encoding="utf-8"))
LIVE_NAME = TABLE["live"]["block"]["file"]
NATIVE = "2026-11-27_10-00-00_audited"
METHOD_KEYS = {spec["key"] for spec in adapter.OUTPUTS if any("<method>" in pattern for pattern in spec["files"])}
ORDER = TABLE["prompts"]["evidence"]["methods"]


def _load_generator():
    import importlib.util
    spec = importlib.util.spec_from_file_location("gen_params_l3", ENGINE_DIR / "tools" / "gen_params.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def wait_for(condition, timeout: float = 30.0) -> None:
    """Poll *condition* until it holds (a condition, never a fixed wait)."""
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError("timed out waiting for {0}".format(getattr(condition, "__name__", condition)))
        time.sleep(0.01)


def method_files(native: Path, methods) -> None:
    """The per-method files of stage 03 for *methods*, without 03_facets/_DONE.json."""
    for spec in adapter.OUTPUTS:
        for pattern in spec["files"]:
            if "<method>" in pattern:
                for method in methods:
                    path = native / pattern.replace("<method>", method)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("x", encoding="utf-8")


def read_live(run_dir: Path):
    path = run_dir / LIVE_NAME
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# --------------------------------------------------------------------------- #
# the manifest block
# --------------------------------------------------------------------------- #


def test_run_and_redo_declare_the_live_block_and_stereonets_does_not() -> None:
    engine = load_manifest(ENGINE_DIR)
    assert TABLE["live"]["actions"] == list(RUN_ACTIONS)
    for action in RUN_ACTIONS:
        block = engine.action(action).live_outputs
        assert block == LiveOutputsSpec(**TABLE["live"]["block"]), action      # engine.yaml = the generator's
        assert block == LiveOutputsSpec(file="outputs.live.json", poll_ms=3000)  # the brief's values
    assert engine.action("stereonets").live_outputs is None
    assert adapter.LIVE == TABLE["live"] and 0 < TABLE["live"]["every_s"] * 1000 <= TABLE["live"]["block"]["poll_ms"]


def test_the_generators_rules_are_the_shells() -> None:
    generator = _load_generator()
    assert generator.LIVE_POLL_MS == (LIVE_POLL_MS_MIN, LIVE_POLL_MS_MAX)
    assert generator.REGISTRATION_FILE == adapter.OUTPUTS_NAME == "outputs.json"
    assert generator.STOP_ROLE in ROLES


# --------------------------------------------------------------------------- #
# what the file lists: collect_outputs with one switch
# --------------------------------------------------------------------------- #


def test_before_03_is_done_the_methods_are_their_folders(tmp_path: Path) -> None:
    run_dir = tmp_path / "job"
    native = fake_native(run_dir, stages=("01_ingest", "02_orientation"), name=NATIVE)
    method_files(native, ["gmm", "watson"])
    assert not (native / adapter.LAUNCH["method_source"]["file"]).exists()
    live = adapter.collect_outputs(run_dir, {}, live=True)
    final = adapter.collect_outputs(run_dir, {})
    assert METHOD_KEYS <= set(live) and not METHOD_KEYS & set(final)    # outputs.json would not list them yet
    figures = live["joint_set_figures"]
    assert [path for path in figures if "/watson/" in path] and [path for path in figures if "/gmm/" in path]
    assert figures.index(next(p for p in figures if "/watson/" in p)) < \
        figures.index(next(p for p in figures if "/gmm/" in p))          # the interface's method order
    assert {key: value for key, value in live.items() if key not in METHOD_KEYS} == final


def test_once_03_is_done_its_report_names_the_methods(tmp_path: Path) -> None:
    run_dir = tmp_path / "job"
    native = fake_native(run_dir, stages=("01_ingest", "02_orientation", "03_facets"), methods=("watson",),
                         name=NATIVE)
    method_files(native, ["gmm"])                                      # a folder the report does not name
    live = adapter.collect_outputs(run_dir, {}, live=True)
    assert live == adapter.collect_outputs(run_dir, {})               # the report wins: the same as outputs.json
    assert not any("/gmm/" in path for files in live.values() for path in files)


@pytest.mark.parametrize("text", ["", '{"stats": {"joint_sets": {"method_outputs": {"methods_run": ["wat'])
def test_a_report_the_engine_is_still_writing_keeps_the_folders(tmp_path: Path, text: str) -> None:
    """03_facets/_DONE.json exists but is not whole yet: the per-method
    results must not drop out of the file for that moment."""
    run_dir = tmp_path / "job"
    native = fake_native(run_dir, stages=("01_ingest", "02_orientation"), name=NATIVE)
    method_files(native, ["watson"])
    report = native / adapter.LAUNCH["method_source"]["file"]
    report.write_text(text, encoding="utf-8")
    assert METHOD_KEYS <= set(adapter.collect_outputs(run_dir, {}, live=True))
    report.write_text("{}", encoding="utf-8")                         # whole, and naming no method (K1 path)
    assert adapter.collect_outputs(run_dir, {}, live=True) == adapter.collect_outputs(run_dir, {})


def edge_free_files(native: Path) -> None:
    """The edge-free evidence of stage 03 (written before the joint-set review under fit_on clean)."""
    spec = next(spec for spec in adapter.OUTPUTS if spec["key"] == "joint_set_edge_free")
    for pattern in spec["files"]:
        path = native / pattern
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")


def test_the_edge_free_folder_is_never_a_method(tmp_path: Path) -> None:
    """Review L3: edge_free/ holds a manifest.json like a method folder - the
    evidence command never counts it, nor does the live file (EI outputs.rules[5])."""
    run_dir = tmp_path / "job"
    native = fake_native(run_dir, stages=("01_ingest", "02_orientation"), name=NATIVE)
    edge_free_files(native)
    method_files(native, ["watson"])
    live = adapter.collect_outputs(run_dir, {}, live=True)
    assert "joint_set_edge_free" in live and METHOD_KEYS <= set(live)
    assert not any("/edge_free/" in path for key in METHOD_KEYS for path in live[key]), live
    k1 = tmp_path / "k1"                                               # no method folder at all
    edge_free_files(fake_native(k1, stages=("01_ingest", "02_orientation"), name=NATIVE))
    assert not METHOD_KEYS & set(adapter.collect_outputs(k1, {}, live=True))


@pytest.mark.parametrize("text,methods", [(None, None), ("", None), ('{"stats": {"joint', None), ("{}", []),
                                          ('{"stats": {"joint_sets": {"method_outputs": {"methods_run": ["watson"]}}}}',
                                           ["watson"])], ids=["absent", "empty", "half", "no record", "record"])
def test_one_reading_of_the_stage_report_decides(tmp_path: Path, text, methods) -> None:
    """Review L3: the report is read once - whether it is whole and what it
    names cannot disagree (a replace between two reads dropped the methods)."""
    native = tmp_path / NATIVE
    report = native / adapter.LAUNCH["method_source"]["file"]
    report.parent.mkdir(parents=True)
    if text is not None:
        report.write_text(text, encoding="utf-8")
    assert adapter._reported_methods(native) == methods
    assert adapter.methods_run(native) == (methods or [])


def test_the_evidence_command_and_the_live_file_find_the_same_methods(tmp_path: Path) -> None:
    run_dir = tmp_path / "job"
    native = fake_native(run_dir, stages=("01_ingest", "02_orientation"), name=NATIVE)
    method_files(native, ["spherical_kmeans", "watson"])
    plan = TABLE["prompts"]["evidence"]
    point = plan["points"]["joint_set_review"]

    def resolve(path: str, method: str = "") -> Path:
        return native / (path.replace("<method>", method) if method else path)

    found = adapter._evidence_methods(point, plan, resolve)
    listed = [method for method in ORDER
              if any("/{0}/".format(method) in path for path in adapter.collect_outputs(run_dir, {}, live=True)
                     ["joint_set_search"])]
    assert found == listed == ["watson", "spherical_kmeans"]


@pytest.mark.parametrize("rule", ["only_when", "skip_when_present", "skip_on_redo_when_resumed_has"])
def test_the_live_file_keeps_only_when_and_the_skip_rules(tmp_path: Path, rule: str) -> None:
    run_dir = tmp_path / "job"
    native = fake_native(run_dir, name=NATIVE)                         # every stage, every file
    specs = [spec for spec in adapter.OUTPUTS if rule in spec]
    assert specs, rule
    params, resumed = {}, None
    if rule == "only_when":
        params = {spec["only_when"]: False for spec in specs}
    elif rule == "skip_when_present":
        for spec in specs:
            (native / spec["skip_when_present"]).parent.mkdir(parents=True, exist_ok=True)
            (native / spec["skip_when_present"]).write_text("{}", encoding="utf-8")
    else:
        resumed = tmp_path / "old_run"
        for spec in specs:
            (resumed / spec[rule]).mkdir(parents=True, exist_ok=True)
            (resumed / spec[rule] / "_DONE.json").write_text("{}", encoding="utf-8")
    live = adapter.collect_outputs(run_dir, params, resumed=resumed, live=True)
    assert live == adapter.collect_outputs(run_dir, params, resumed=resumed)
    assert not {spec["key"] for spec in specs} & set(live), rule
    if rule == "only_when":                                            # ticked: listed
        ticked = adapter.collect_outputs(run_dir, {spec["only_when"]: True for spec in specs}, live=True)
        assert {spec["key"] for spec in specs} <= set(ticked)


# --------------------------------------------------------------------------- #
# the file itself
# --------------------------------------------------------------------------- #


def test_the_file_is_written_whole_and_only_when_its_content_changed(tmp_path: Path) -> None:
    run_dir = tmp_path / "job"
    fake_native(run_dir, stages=("01_ingest",), name=NATIVE)
    live = adapter.LiveOutputs(run_dir, {}, None, every=60)
    assert live.write() is True and read_live(run_dir) == adapter.collect_outputs(run_dir, {}, live=True)
    stamp = (run_dir / LIVE_NAME).stat().st_mtime_ns
    assert live.write() is False and (run_dir / LIVE_NAME).stat().st_mtime_ns == stamp
    assert not (run_dir / (LIVE_NAME + ".tmp")).exists()


def test_a_held_replace_is_tried_again(tmp_path: Path, monkeypatch) -> None:
    real = adapter.os.replace
    calls: list = []

    def held(source, target):
        calls.append(target)
        if len(calls) < 3:
            raise PermissionError(13, "the shell is reading it")
        real(source, target)

    monkeypatch.setattr(adapter.os, "replace", held)
    assert adapter.write_live_file(tmp_path / LIVE_NAME, {"a": ["b"]}) is True
    assert len(calls) == 3 and json.loads((tmp_path / LIVE_NAME).read_text(encoding="utf-8")) == {"a": ["b"]}


def test_a_replace_held_for_good_writes_nothing_and_leaves_no_temporary_file(tmp_path: Path, monkeypatch) -> None:
    def held(source, target):
        raise PermissionError(13, "held")

    monkeypatch.setattr(adapter.os, "replace", held)
    assert adapter.write_live_file(tmp_path / LIVE_NAME, {"a": ["b"]}) is False
    assert not (tmp_path / LIVE_NAME).exists() and not (tmp_path / (LIVE_NAME + ".tmp")).exists()


# --------------------------------------------------------------------------- #
# while the engine runs: a real child, gated step by step
# --------------------------------------------------------------------------- #

STEPPING = textwrap.dedent('''
    import json, os, sys, time
    report, rest = sys.argv[1], sys.argv[2:]
    with open(os.path.join(report, "plan.json"), encoding="utf-8") as handle:
        plan = json.load(handle)
    native = os.path.join(rest[rest.index("--runs-dir") + 1], plan["native"])
    for index, step in enumerate(plan["steps"]):
        for relative, text in step:
            path = os.path.join(native, relative)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text)
        open(os.path.join(report, "wrote%d" % index), "w").close()
        deadline = time.time() + 60
        while not os.path.exists(os.path.join(report, "go%d" % index)) and time.time() < deadline:
            time.sleep(0.01)
    if plan.get("message"):
        raise SystemExit(plan["message"])
    sys.exit(plan.get("code", 0))
''')


def _files(stages, methods=("watson",), with_report: bool = True) -> list:
    """[relative path, text] of every table file of *stages* (the run root with the first)."""
    out = []
    wanted = set(stages)
    for spec in adapter.OUTPUTS:
        for pattern in spec["files"]:
            head = pattern.split("/")[0]
            first = head not in adapter.STAGES and head != "analysis"
            if (head in wanted) or (head == "analysis" and "04_edges" in wanted) or (first and "01_ingest" in wanted):
                for method in (methods if "<method>" in pattern else [None]):
                    relative = pattern.replace("<method>", method) if method else pattern
                    for placeholder, value in {"<mode>": "face", "<name>": "wedge_frac", "<n>": "0"}.items():
                        relative = relative.replace(placeholder, value)
                    out.append([relative, "x"])
    if with_report and adapter.LAUNCH["method_source"]["file"].split("/")[0] in wanted:
        record: object = list(methods)
        for part in reversed(adapter.LAUNCH["method_source"]["path"]):
            record = {part: record}
        out.append([adapter.LAUNCH["method_source"]["file"], json.dumps(record)])
    return out


@pytest.fixture()
def stepping(tmp_path: Path, monkeypatch):
    """main() for real, with the engine a child that writes the plan's steps
    into its native folder and waits for the test's go after each."""
    pin_interface(monkeypatch, tmp_path)
    monkeypatch.setattr(adapter, "pipeline_version",
                        lambda: {"engine": "geohazard", "pipeline_commit": "abc", "dirty": False})
    root = tmp_path / "pipeline"
    (root / "geohazard_pipeline").mkdir(parents=True)
    (root / "geohazard_pipeline" / "main.py").write_text("", encoding="utf-8")
    monkeypatch.setattr(adapter, "GEOHAZARD_REPO", root)
    script = tmp_path / "stepping.py"
    script.write_text(STEPPING, encoding="utf-8")
    report = tmp_path / "report"
    report.mkdir()
    monkeypatch.setattr(adapter, "engine_command",
                        lambda cli_argv: [sys.executable, str(script), str(report), *cli_argv])
    monkeypatch.setattr(adapter, "LIVE", dict(adapter.LIVE, every_s=0.05))      # quick ticks for the test
    return report


def run_in_thread(folder: Path, params: dict):
    """adapter.main() as the shell starts it, in a thread: (result, thread, run_dir)."""
    params_file = folder / "params.json"
    params_file.write_text(json.dumps(params), encoding="utf-8")
    run_dir = folder / "run"
    run_dir.mkdir(exist_ok=True)
    _python, _script, *argv = render_argv(
        load_manifest(ENGINE_DIR), "run", python="python", run_dir=run_dir, params_file=params_file,
        inputs={"cloud": CLOUD, "previous_run": ""})
    result: dict = {}
    thread = threading.Thread(target=lambda: result.update(rc=adapter.main(argv)), daemon=True)
    thread.start()
    return result, thread, run_dir


def drive(report: Path, plan: dict, checks, folder: Path, params: "dict | None" = None):
    """Run the plan; after step i is on disk, wait until checks[i](live) holds, then let the child go on."""
    (report / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    result, thread, run_dir = run_in_thread(folder, params or params_with_reference())
    seen = []
    try:
        _steps(report, run_dir, checks, seen)
    finally:                                                           # a failed wait still lets the child end
        for index in range(len(plan["steps"])):
            (report / "go{0}".format(index)).write_text("", encoding="utf-8")
        thread.join(timeout=60)
    assert not thread.is_alive()
    return result["rc"], run_dir, seen


def _steps(report: Path, run_dir: Path, checks, seen: list) -> None:
    for index, check in enumerate(checks):
        wait_for(lambda: (report / "wrote{0}".format(index)).exists())
        box: dict = {}

        def holds() -> bool:
            live = read_live(run_dir)                                  # one reading (a replace can cut one short)
            if live is not None and check(live):
                box["live"] = live
                return True
            return False

        wait_for(holds)
        seen.append(box["live"])
        (report / "go{0}".format(index)).write_text("", encoding="utf-8")


def test_the_live_file_grows_as_the_engine_writes_and_ends_equal_to_outputs_json(stepping, tmp_path: Path) -> None:
    root_and_01 = _files(["01_ingest"])
    to_02 = _files(["02_orientation"])
    methods_only = [item for item in _files(["03_facets"], methods=("watson", "gmm"), with_report=False)
                    if "/watson/" in item[0] or "/gmm/" in item[0]]
    the_rest = _files(["03_facets", "04_edges", "05_stereonet", "06_hazard"], methods=("watson", "gmm"))
    plan = {"native": NATIVE, "steps": [root_and_01, to_02, methods_only, the_rest], "code": 0}
    code, run_dir, seen = drive(stepping, plan, [
        lambda live: "run_card" in live and "orientation" not in live,
        lambda live: "orientation" in live and not METHOD_KEYS & set(live),
        lambda live: METHOD_KEYS <= set(live),                         # before 03_facets/_DONE.json
        lambda live: "hazard_maps" in live,
    ], tmp_path)
    assert code == 0
    assert all(set(before) <= set(after) for before, after in zip(seen, seen[1:]))   # it only grows
    assert any("/gmm/" in path for path in seen[2]["joint_set_figures"])
    outputs = json.loads((run_dir / "outputs.json").read_text(encoding="utf-8"))
    assert read_live(run_dir) == outputs                               # the last write = outputs.json
    assert set(read_live(run_dir)) == set(outputs)


def test_after_a_refusal_the_live_file_stays_with_what_was_written(stepping, tmp_path: Path) -> None:
    plan = {"native": NATIVE, "steps": [_files(["01_ingest", "02_orientation"])],
            "message": "01_ingest: the cloud has no X column"}
    code, run_dir, seen = drive(stepping, plan, [lambda live: "orientation" in live], tmp_path)
    assert code == 1 and (run_dir / adapter.ERROR_NAME).is_file()
    assert not (run_dir / "outputs.json").exists() and not (run_dir / adapter.CANCELLED_NAME).exists()
    last = read_live(run_dir)                                          # written once more after the end:
    assert last == adapter.collect_outputs(run_dir, params_with_reference(), live=True)
    assert set(seen[-1]) <= set(last) and adapter.VERSION_NAME in last["run_manifest"]   # + engine_version.json


def test_after_an_operator_stop_the_live_file_stays(stepping, tmp_path: Path) -> None:
    stop = adapter.LAUNCH["operator_stops"][-1]                        # the quit at the adoption confirmation
    plan = {"native": NATIVE, "steps": [_files(["01_ingest", "02_orientation"]),
                                        [item for item in _files(["03_facets"], with_report=False)
                                         if "/watson/" in item[0]]],
            "message": stop["message"]}
    code, run_dir, seen = drive(stepping, plan, [lambda live: "orientation" in live,
                                                 lambda live: METHOD_KEYS <= set(live)], tmp_path)
    assert code == 1 and (run_dir / adapter.CANCELLED_NAME).read_text(encoding="utf-8") == stop["message"] + "\n"
    assert not (run_dir / "outputs.json").exists()
    assert METHOD_KEYS <= set(read_live(run_dir))                      # what the shell lists as incomplete


def test_ctrl_c_writes_the_live_file_once_more_and_cancels(tmp_path: Path, monkeypatch) -> None:
    pin_interface(monkeypatch, tmp_path)
    fake = fake_engine(monkeypatch)
    fake.leaves = lambda run_dir: fake_native(run_dir, stages=("01_ingest", "02_orientation"), name=NATIVE)
    fake.code, fake.interrupted = 1, True
    result, thread, run_dir = run_in_thread(tmp_path, params_with_reference())
    thread.join(timeout=60)
    assert result["rc"] == 1 and (run_dir / adapter.CANCELLED_NAME).is_file()
    assert "orientation" in read_live(run_dir)                         # the last write, after the engine ended


@pytest.mark.parametrize("ending", ["done", "refused", "cancelled"])
def test_a_live_file_that_cannot_be_written_never_changes_the_outcome(tmp_path: Path, monkeypatch, ending) -> None:
    def outcome(break_it: bool):
        folder = tmp_path / ("broken" if break_it else "fine")
        folder.mkdir()
        with pytest.MonkeyPatch.context() as patch:
            pin_interface(patch, folder)
            fake = fake_engine(patch)
            fake.leaves = lambda run_dir: fake_native(run_dir, name=NATIVE)
            if ending == "refused":
                fake.code, fake.lines = 1, ["01_ingest: the cloud has no X column"]
            elif ending == "cancelled":
                fake.code, fake.interrupted = 1, True
            if break_it:
                def broken(path, outputs):
                    raise RuntimeError("disk gone")
                patch.setattr(adapter, "write_live_file", broken)
            result, thread, run_dir = run_in_thread(folder, params_with_reference())
            thread.join(timeout=60)
        files = {name: (run_dir / name).read_text(encoding="utf-8")
                 for name in ("outputs.json", adapter.ERROR_NAME, adapter.CANCELLED_NAME) if (run_dir / name).exists()}
        return result["rc"], files, (run_dir / LIVE_NAME).exists()

    fine, broken = outcome(False), outcome(True)
    assert fine[:2] == broken[:2]                                      # exit code and outcome files the same
    assert fine[2] is True and broken[2] is False


# --------------------------------------------------------------------------- #
# review round: the redo action through main
# --------------------------------------------------------------------------- #


def test_a_redo_hands_its_params_and_resumed_run_to_the_live_file(tmp_path: Path, monkeypatch) -> None:
    """main() of redo_stage: the live file gets the job's params (the labeled
    cloud ticked) and its resumed run (with 06: no edge clouds, no labeled
    cloud) - its last write equals outputs.json."""
    pin_interface(monkeypatch, tmp_path)
    fake = fake_engine(monkeypatch)
    fake.leaves = lambda run_dir: fake_native(run_dir, name=NATIVE)
    previous = previous_studio_run(tmp_path, preset_params("audited", reference_xyz=REFERENCE), done=adapter.STAGES)
    params = preset_params("audited", "redo_stage", reference_xyz=REFERENCE, register_labeled_cloud=True,
                           redo="05_stereonet")
    (tmp_path / "params.json").write_text(json.dumps(params), encoding="utf-8")
    run_dir = tmp_path / "redo_run"
    run_dir.mkdir()
    code = adapter.main(["redo_stage", "--params", str(tmp_path / "params.json"), "--out", str(run_dir),
                         "--cloud=", "--previous=" + str(previous / "resolved_run.json")])
    assert code == 0
    outputs = json.loads((run_dir / "outputs.json").read_text(encoding="utf-8"))
    assert read_live(run_dir) == outputs
    assert "edge_clouds" not in outputs and "labeled_cloud" not in outputs and "stereonet_figures" in outputs
