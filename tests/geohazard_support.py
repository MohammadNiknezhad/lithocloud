"""Shared helpers of the geohazard plug's tests (not a test module).

Session V1 (2026-11-22) split tests/test_geohazard_adapter.py into topic files:
test_geohazard_form / _generator / _config / _presets / _reference / _adapter /
_progress. What several of them need lives here, once.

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
    "CLOUD", "ENGINE_DIR", "INTERFACE_FILE", "OUTPUT_KEYS", "PIPELINE_DIR", "PRESETS_FILE", "REFERENCE",
    "REPO_ROOT", "SIBLING_CONFIG", "adapter", "defaults_for", "ei_key", "ei_keys", "field_of", "generator",
    "interface", "mark_done", "params_with_reference", "pin_interface", "preset_params", "sibling",
    "spec_for", "tick_field", "write_fake_interface", "_pipeline_config_module", "_previous_run",
]

REPO_ROOT = Path(__file__).resolve().parents[1]
ENGINE_DIR = REPO_ROOT / "engines" / "geohazard"
PIPELINE_DIR = ENGINE_DIR.parents[2] / "geohazard-pipeline"
SIBLING_CONFIG = PIPELINE_DIR / "geohazard_pipeline" / "config.py"
INTERFACE_FILE = PIPELINE_DIR / "docs" / "engine_interface.json"
PRESETS_FILE = ENGINE_DIR / "presets_run.json"

#: a plausible UTM reference point (the form's placeholder in configs/README.md)
REFERENCE = "607760.0 5047840.0 -10.0"
CLOUD = r"D:\clouds\francon south face.txt"

#: the registered output keys (the registration itself is reworked in V2)
OUTPUT_KEYS = (
    "run_card", "run_manifest", "config_used", "stage_reports", "ingest", "orientation",
    "facets", "joint_sets", "joint_set_search", "joint_set_figures", "edges", "kinematics",
    "kinematic_tables", "stereonet_figures", "hazard_tables", "hazard_maps", "layer_guide",
)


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
    write (minus *drop*): lets main() run where the sibling is absent, and
    lets a test show the runtime gate refusing another schema or a lost key."""
    blocks: dict = {}
    top = []
    for path in adapter.writable_config_keys():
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
    repo = str(SIBLING_CONFIG.parents[1])
    sys.path.insert(0, repo)
    try:
        import geohazard_pipeline.config as config_module   # read-only import
    finally:
        sys.path.remove(repo)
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
