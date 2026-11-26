"""Shared helpers of the geohazard plug's tests (not a test module).

Session V1 (2026-11-22) split tests/test_geohazard_adapter.py into topic files:
test_geohazard_form / _generator / _config / _presets / _reference / _adapter /
_progress. Session V2 (2026-11-23) removed _progress (progress.py is gone) and
added _launch (the engine as its own process, the exit mapping, the
stereonets action) and _outputs (the registration). What several of them need
lives here, once. Session V3 (2026-11-23) added previous_studio_run (a
previous job as the redo plan reads it) and _redo / _preflight test files.

The engine's interface description (EI) is read from the sibling checkout
../geohazard-pipeline (docs/engine_interface.json, schema "engine-interface-1").
Tests that need it carry the ``sibling`` mark and are skipped, never failed,
when the sibling is absent.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from lithocloud.core import load_manifest, load_params, load_presets

__all__ = [
    "CLOUD", "ENGINE_DIR", "FakeEngine", "INTERFACE_FILE", "OUTPUT_KEYS", "PIPELINE_DIR", "PRESETS_FILE",
    "REFERENCE", "REPO_ROOT", "RUN_ACTIONS", "SIBLING_CONFIG", "adapter", "cli_of", "defaults_for", "ei_key",
    "ei_keys", "fake_engine", "fake_native", "field_of", "generator", "interface", "mark_done",
    "params_with_reference", "pin_interface", "preset_params", "previous_studio_run", "sibling", "spec_for",
    "tick_field", "write_fake_interface", "_pipeline_config_module", "_previous_run",
]

REPO_ROOT = Path(__file__).resolve().parents[1]
ENGINE_DIR = REPO_ROOT / "engines" / "geohazard"
PIPELINE_DIR = ENGINE_DIR.parents[2] / "geohazard-pipeline"
SIBLING_CONFIG = PIPELINE_DIR / "geohazard_pipeline" / "config.py"
INTERFACE_FILE = PIPELINE_DIR / "docs" / "engine_interface.json"
PRESETS_FILE = ENGINE_DIR / "presets_run.json"

#: a plausible UTM reference point (the form's placeholder in configs/README.md) - the
#: reference field's value since session V9: a number_tuple, three numbers (null = empty)
REFERENCE = [607760.0, 5047840.0, -10.0]
CLOUD = r"D:\clouds\francon south face.txt"

#: the registered output keys of the run and redo actions, in engine.yaml's order: the
#: briefing's order of GA1 9.2, the records last (session V2 item 5, session V6 item 2;
#: labeled_cloud only when 'Register the labeled cloud' is ticked)
OUTPUT_KEYS = (
    "joint_set_figures", "joint_set_search", "joint_set_edge_free", "joint_sets", "facets",
    "edge_free_stereonets", "dips_export", "edges", "stereonet_figures", "kinematic_tables",
    "set_probability", "direct_toppling", "kinematics", "edge_clouds", "hazard_maps", "hazard_tables",
    "layer_guide", "labeled_cloud", "run_card", "run_manifest", "config_used", "stage_reports", "ingest",
    "orientation",
)
#: the two actions that start the pipeline (and have the form and the presets)
RUN_ACTIONS = ("run", "redo_stage")


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


#: engines/geohazard/adapter.py, loaded by path (it is a script, not a package)
adapter = _load("geohazard_adapter", ENGINE_DIR / "adapter.py")
#: engines/geohazard/tools/gen_params.py, loaded by path
generator = _load("geohazard_gen_params", ENGINE_DIR / "tools" / "gen_params.py")

sibling = pytest.mark.skipif(
    not (SIBLING_CONFIG.is_file() and INTERFACE_FILE.is_file()),
    reason="../geohazard-pipeline (with docs/engine_interface.json) is not checked out beside this repo",
)

_INTERFACE: dict = {}


def interface() -> dict:
    """The sibling's interface description (only inside ``@sibling`` tests)."""
    if not _INTERFACE:
        _INTERFACE.update(json.loads(INTERFACE_FILE.read_text(encoding="utf-8")))
    return _INTERFACE


def ei_keys() -> dict:
    """{path: the interface description's entry} for every config key."""
    config = interface()["config"]
    keys = [key for block in config["blocks"] for key in block["keys"]] + list(config["top_level"])
    return {key["path"]: key for key in keys}


def ei_key(path: str) -> dict:
    return ei_keys()[path]


# -- the form ------------------------------------------------------------------- #


def spec_for(action: str):
    engine = load_manifest(ENGINE_DIR)
    return load_params(engine.params_path(action))


def defaults_for(action: str) -> dict:
    return spec_for(action).defaults()


def params_with_reference(action: str = "run", **overrides) -> dict:
    """The form's defaults with the reference point filled (no preset name:
    the adapter then behaves as under the default preset)."""
    return {**defaults_for(action), "reference_xyz": REFERENCE, **overrides}


def preset_params(name: str, action: str = "run", **overrides) -> dict:
    """What the shell sends for a preset: its values over the params defaults
    (set_values), plus the preset's name in params.json (A4)."""
    spec = spec_for(action)
    presets = load_presets(PRESETS_FILE, spec, engine="geohazard", action=action)
    return {**spec.validate(dict(presets.get(name).values)), "preset": name, **overrides}


def field_of(path: str) -> str:
    """The form field of a one-field config key (from the generated table)."""
    return adapter.field_of(path)


def tick_field(path: str, choice: str) -> str:
    """The tick box that puts *choice* into the list key *path*."""
    for field, name in adapter.tick_fields(path).items():
        if name == choice:
            return field
    raise KeyError((path, choice))


# -- the interface description for adapter.main() ----------------------------------- #


def write_fake_interface(folder: Path, *, schema: str = "engine-interface-1", drop=()) -> Path:
    """A minimal interface description that knows every path the adapter can
    write (minus *drop*) - the form's keys and the console key of the launch -:
    lets main() run where the sibling is absent, and lets a test show the
    runtime gate refusing another schema or a lost key."""
    blocks: dict = {}
    top = []
    for path in (*adapter.writable_config_keys(), adapter.LAUNCH["progress_console"]["path"]):
        if path in drop:
            continue
        section, _dot, key = path.rpartition(".")
        if section:
            blocks.setdefault(section, []).append({"path": path, "block": section, "key": key})
        else:
            top.append({"path": path, "block": None, "key": key})
    data = {
        "schema": schema,
        "commit": "0" * 40,
        "config": {"blocks": [{"name": name, "keys": keys} for name, keys in blocks.items()],
                   "top_level": top},
    }
    path = Path(folder) / "engine_interface.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def pin_interface(monkeypatch, folder: Path) -> Path:
    """Point the adapter's runtime gate at an interface description that is
    always there: the sibling's own file when checked out, else a fake one
    written into *folder*. Call it in any test that runs adapter.main()."""
    path = INTERFACE_FILE if INTERFACE_FILE.is_file() else write_fake_interface(folder)
    monkeypatch.setattr(adapter, "INTERFACE_FILE", path)
    return path


# -- the sibling's own loader, fabricated previous runs ---------------------------- #


def _pipeline_config_module():
    """The sibling's config module, imported without writing bytecode into the
    read-only checkout (V3 review: whatever the runner's environment)."""
    repo = str(SIBLING_CONFIG.parents[1])
    sys.path.insert(0, repo)
    keep = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        import geohazard_pipeline.config as config_module   # read-only import
    finally:
        sys.path.remove(repo)
        sys.dont_write_bytecode = keep
    return config_module


def _previous_run(root: Path) -> Path:
    """A previous studio run: studio run folder > native folder > stages; the
    run_card (resolved_run.json) is the picked artifact."""
    native = root / "old_studio_run" / "2026-08-20_10-00-00"
    (native / "05_stereonet").mkdir(parents=True)
    (native / "manifest.json").write_text(
        json.dumps({"input_file": r"D:\clouds\cloud.las"}), encoding="utf-8")
    (native / "resolved_run.json").write_text("{}", encoding="utf-8")
    (root / "old_studio_run" / "manifest.json").write_text("{}", encoding="utf-8")   # the studio's own
    return native


def mark_done(native: Path, stage: str) -> None:
    """Give a fabricated native run a completed *stage* (its _DONE.json)."""
    (native / stage).mkdir(parents=True, exist_ok=True)
    (native / stage / "_DONE.json").write_text("{}", encoding="utf-8")


def previous_studio_run(root: Path, params: "dict | None", *, done=None, name: str = "2026-11-20_10-00-00_audited",
                        resume_from: "Path | None" = None, config: "dict | None" = None,
                        record: str = "params.json", cloud: str = CLOUD, refreshed=()) -> Path:
    """A previous job as the V3 redo plan reads it; returns its native folder.

    <root>/studio_<name>/ holds the form the job ran with (*record*:
    'params.json' as the shell writes it, 'form_values.json' as V3 writes it,
    or None for none) and the native run folder <name>/: manifest.json
    (input_file, resume_from), config_used.json (*config*, else what the
    adapter builds from *params* - adapter.settings_config), a distinct
    _DONE.json per stage of *done* (default: all six) and resolved_run.json,
    whose stages pin, like the engine's card, the source run and done_hash of
    every stage found on the resume chain (this folder first), with the
    engine's resolution: 'completed' for a stage of this folder, 'consumed'
    for a borrowed one, 'resolved_at_refresh' for those in *refreshed*
    (run_manager.done / find_completed / _refresh_resolved_run)."""
    studio = Path(root) / ("studio_" + name)
    native = studio / name
    native.mkdir(parents=True)
    (native / "manifest.json").write_text(json.dumps(
        {"input_file": cloud, "resume_from": str(resume_from) if resume_from else None}), encoding="utf-8")
    used = config if config is not None else adapter.settings_config(params)
    (native / "config_used.json").write_text(json.dumps(used), encoding="utf-8")
    for stage in (adapter.STAGES if done is None else done):
        (native / stage).mkdir(parents=True, exist_ok=True)
        (native / stage / "_DONE.json").write_text(json.dumps({"stage": stage, "run": name}), encoding="utf-8")
    stages = {}
    chain = adapter.resume_chain(native)
    for stage in adapter.STAGES:
        source = next((node for node in chain if (node / stage / "_DONE.json").is_file()), None)
        if source is not None:
            resolution = "resolved_at_refresh" if stage in refreshed else \
                "completed" if source == native else "consumed"
            stages[stage] = {"source_run": str(source), "resolution": resolution,
                             "done_hash": adapter._done_hash(source / stage / "_DONE.json")}
    (native / "resolved_run.json").write_text(json.dumps({"stages": stages}), encoding="utf-8")
    if record is not None and params is not None:
        (studio / record).write_text(json.dumps(params), encoding="utf-8")
    return native


# -- the engine as its own process (V2) ---------------------------------------------- #


class FakeEngine:
    """Stands in for adapter.run_engine - the engine as its own process (V2):
    records each command and whether its output was merged, leaves a native
    run folder behind when asked (*leaves*: a function of the studio run
    folder, called when the command carries --runs-dir) and ends with the
    exit code, piped lines and Ctrl+C flag it is given."""

    def __init__(self) -> None:
        self.commands: list = []
        self.merged: list = []
        self.code = 0
        self.lines: list = []
        self.interrupted = False
        self.leaves = None

    @property
    def launches(self) -> list:
        return self.commands

    def __call__(self, command, *, merge_output: bool = False):
        self.commands.append(list(command))
        self.merged.append(merge_output)
        flag = adapter.LAUNCH["flags"]["runs_dir"]
        if self.leaves is not None and flag in command:
            self.leaves(Path(command[command.index(flag) + 1]))
        return self.code, list(self.lines), self.interrupted


def fake_engine(monkeypatch) -> FakeEngine:
    """No test launches the real pipeline through this (or asks the sibling's git)."""
    fake = FakeEngine()
    monkeypatch.setattr(adapter, "run_engine", fake)
    monkeypatch.setattr(adapter, "pipeline_version",
                        lambda: {"engine": "geohazard", "pipeline_commit": "abc", "dirty": False})
    return fake


def cli_of(command) -> list:
    """The pipeline's own arguments in a command handed to adapter.run_engine."""
    module = adapter.LAUNCH["module"]
    return list(command[command.index(module) + 1:])


#: what fake_native() puts for the placeholders other than <method>
PLACEHOLDER_VALUES = {"<mode>": "face", "<name>": "wedge_frac", "<n>": "0"}


def fake_native(run_dir: Path, *, methods=("watson",), stages=None,
                name: str = "2026-11-23_10-00-00_audited") -> Path:
    """A native run folder inside *run_dir* holding every file the table's
    outputs name (<method> over *methods*, the other placeholders from
    PLACEHOLDER_VALUES), for the stages given (default: all six; analysis/
    with 04_edges), and 03_facets/_DONE.json naming the methods that ran."""
    native = Path(run_dir) / name
    native.mkdir(parents=True)
    wanted = set(adapter.STAGES if stages is None else stages)
    for spec in adapter.OUTPUTS:
        for pattern in spec["files"]:
            head = pattern.split("/")[0]
            if head in adapter.STAGES and head not in wanted:
                continue
            if head == "analysis" and "04_edges" not in wanted:
                continue
            for method in (methods if "<method>" in pattern else [None]):
                relative = pattern.replace("<method>", method) if method else pattern
                for placeholder, value in PLACEHOLDER_VALUES.items():
                    relative = relative.replace(placeholder, value)
                path = native / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("x", encoding="utf-8")
    source = adapter.LAUNCH["method_source"]
    if source["file"].split("/")[0] in wanted:
        record: object = list(methods)
        for part in reversed(source["path"]):
            record = {part: record}
        (native / source["file"]).parent.mkdir(parents=True, exist_ok=True)
        (native / source["file"]).write_text(json.dumps(record), encoding="utf-8")
    return native
