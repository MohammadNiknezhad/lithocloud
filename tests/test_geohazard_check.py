"""geohazard plug - the pre-flight (session V9 items 3, 5c and 6; architecture section 23, A11).

``adapter.py preflight`` answers in preflight.json what the run would do: every
pre-launch refusal that applies, each in its own words (the very functions the
run uses - assess_job), the warnings with their one-click fixes, the redo plan
as notes, and config_overrides.json with exactly the bytes a run started in its
console window writes. Read here through the shell's own load_preflight. The
Windows path limit (item 5c) is a refusal of both. engine.yaml declares the
preflight and import_config commands the generator composed.
"""

from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from lithocloud.core import load_manifest, load_preflight, render_action_argv

from geohazard_support import *  # noqa: F401,F403  (the shared names; see its __all__)
from geohazard_support import (  # noqa: F401  (named again for the reader)
    CLOUD, ENGINE_DIR, INTERFACE_FILE, REFERENCE, RUN_ACTIONS, adapter, fake_engine, interface, pin_interface,
    preset_params, previous_studio_run, sibling, spec_for, tick_field,
)

STAGES = adapter.STAGES
TABLE = json.loads((ENGINE_DIR / "form_table.json").read_text(encoding="utf-8"))
METHODS = "joint_sets.methods"
GMM = tick_field(METHODS, "gmm")
WALL_LOW, WALL_HIGH = (607740.0, 5047810.0, -30.0), (607770.0, 5047822.0, -15.0)


def form(preset: str = "audited", action: str = "run", **values) -> dict:
    return preset_params(preset, action, **{"reference_xyz": REFERENCE, **values})


def write_las(path: Path, count: int) -> Path:
    """A LAS 1.2 public header (no points): the wall's bounds, *count* points."""
    head = bytearray(227)
    head[0:4] = b"LASF"
    head[24], head[25] = 1, 2
    struct.pack_into("<H", head, 94, 227)
    struct.pack_into("<I", head, 107, count)
    struct.pack_into("<6d", head, 179, WALL_HIGH[0], WALL_LOW[0], WALL_HIGH[1], WALL_LOW[1], WALL_HIGH[2], WALL_LOW[2])
    path.write_bytes(bytes(head))
    return path


def answer_folder(root: Path) -> Path:
    """Where the shell's pre-flight answers: <project>/.lithocloud/checks/preflight-<random>."""
    out = root / "project" / ".lithocloud" / "checks" / "preflight-ab12cd34"
    out.mkdir(parents=True, exist_ok=True)
    return out


def preflight(tmp_path: Path, monkeypatch, params: dict, *, action: str = "run", cloud: str = CLOUD,
              previous: str = "", laspy=("laspy", "lazrs"), long_paths: bool = True):
    """adapter.main(['preflight', ...]) as the shell renders it; returns (exit code, answer folder, the
    shell's PreflightResult)."""
    pin_interface(monkeypatch, tmp_path)
    monkeypatch.setattr(adapter, "_module_available", lambda name: name in laspy)
    monkeypatch.setattr(adapter, "long_paths_enabled", lambda: long_paths)
    out = answer_folder(tmp_path)
    (out / "params.json").write_text(json.dumps(params), encoding="utf-8")
    code = adapter.main(["preflight", "--action", action, "--params", str(out / "params.json"), "--out", str(out),
                         "--cloud=" + cloud, "--previous=" + previous])
    return code, out, load_preflight(out / adapter.PREFLIGHT_NAME, spec_for(action))


def run(tmp_path: Path, monkeypatch, params: dict, *, cloud: str = CLOUD, terminal: bool = False, name: str = "job"):
    """The run itself (adapter.main(['run', ...]), the engine replaced): (exit code, run folder)."""
    pin_interface(monkeypatch, tmp_path)
    fake_engine(monkeypatch)
    monkeypatch.setattr(adapter, "_stderr_is_terminal", lambda: terminal)
    run_dir = tmp_path / name
    run_dir.mkdir()
    (run_dir / "params.json").write_text(json.dumps(params), encoding="utf-8")
    code = adapter.main(["run", "--params", str(run_dir / "params.json"), "--out", str(run_dir), "--cloud=" + cloud])
    return code, run_dir


# -- the commands (item 6) ---------------------------------------------------------------- #


def test_engine_yaml_declares_the_commands_the_generator_composed() -> None:
    """Like the outputs and progress blocks: engine.yaml repeats what the
    generator composed into form_table.json 'commands' - and the shell's own
    manifest rules (A11) accept both templates."""
    engine = load_manifest(ENGINE_DIR)
    assert TABLE["commands"] == {action: {"preflight": engine.action(action).preflight,
                                          "import_config": engine.action(action).import_config}
                                 for action in RUN_ACTIONS}
    stereonets = engine.action("stereonets")
    assert stereonets.preflight is None and stereonets.import_config is None
    for action in RUN_ACTIONS:
        tokens = engine.action(action).preflight.split()
        assert tokens[:3] == ["{python}", "adapter.py", adapter.CHECK_COMMANDS["preflight"]]
        assert "{json_file}" in engine.action(action).import_config.split()
    assert adapter.CHECK_COMMANDS == {"preflight": "preflight", "import_config": "import"}


def test_the_shell_renders_the_preflight_and_its_answer_reads(tmp_path: Path) -> None:
    """The template rendered by the shell (render_action_argv) and run as the
    shell runs it - its own process, cwd the engine folder: exit 0 and a
    preflight.json the shell reads. With the sibling the clean form is ok;
    without it the answer is the refusal of the runtime gate (never a crash)."""
    engine = load_manifest(ENGINE_DIR)
    out = answer_folder(tmp_path)
    params = out / "params.json"
    params.write_text(json.dumps(form()), encoding="utf-8")
    argv = render_action_argv(engine, "run", "preflight", python=sys.executable, run_dir=out, params_file=params,
                              inputs={"cloud": str(tmp_path / "wall.txt")})
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run(argv, cwd=str(engine.working_dir()), env=env, capture_output=True, timeout=120)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    result = load_preflight(out / adapter.PREFLIGHT_NAME, spec_for("run"))
    if INTERFACE_FILE.is_file():
        # a deep temporary folder may reach the path limit on this machine: then that is the one error
        deep = adapter.path_refusal(adapter.predicted_job_dir(out, "run", "audited"), "audited", adapter.STAGES,
                                    adapter.build_config_overrides(form()), adapter.interface_defaults(interface()))
        assert result.errors == ((deep["text"],) if deep else ()), result.errors
        assert result.config_file == adapter.CONFIG_NAME
    else:
        assert not result.ok and result.errors[0].startswith("this plug speaks engine-interface-1; found ")


# -- the contract -------------------------------------------------------------------------- #


def test_a_clean_form_is_ok_with_its_notes_and_the_bytes_a_run_writes(tmp_path: Path, monkeypatch) -> None:
    code, out, result = preflight(tmp_path, monkeypatch, form())
    assert code == 0 and result.ok and result.errors == () and result.warnings == ()
    assert result.notes == ("downstream source: watson (auto: first ticked method)",)
    assert result.config_file == adapter.CONFIG_NAME and not result.malformed
    raw = json.loads((out / adapter.PREFLIGHT_NAME).read_text(encoding="utf-8"))
    assert set(raw) == {"ok", "errors", "warnings", "notes", "config_file"}             # section 23, nothing else
    assert not (out / adapter.ERROR_NAME).exists()
    # the config: the bytes a DRIVEN run writes - the shell's pipes, no console (V12 item 4)
    code, run_dir = run(tmp_path, monkeypatch, form(), terminal=False)
    assert code == 0
    sent = (run_dir / adapter.CONFIG_NAME).read_bytes()
    assert (out / adapter.CONFIG_NAME).read_bytes() == sent
    assert sent.decode("ascii")                                                       # ASCII JSON
    assert "progress" not in json.loads(sent)
    # with Settings' safety switch on the run is in a console window: only progress.console is added (last)
    code, console = run(tmp_path, monkeypatch, form(), terminal=True, name="console")
    config = json.loads((console / adapter.CONFIG_NAME).read_bytes())
    assert list(config)[-1] == "progress" and config.pop("progress") == {"console": "always"}
    assert config == json.loads(sent)


def test_every_refusal_that_applies_is_listed_in_its_own_words(tmp_path: Path, monkeypatch) -> None:
    """Item 3: all that apply, not only the first - the form's rules (B1), 'Run
    unattended' (B3), the tag, the LAZ backend (B4) - each as the run itself
    refuses it, and the run lists the same."""
    params = form(joint_sets_em_min_starts=20, joint_sets_em_max_starts=10, joint_sets_k_min=5, joint_sets_k_max=3,
                  batch_yes=True, tag="a/b")
    laz = str(tmp_path / "wall.laz")
    code, out, result = preflight(tmp_path, monkeypatch, params, cloud=laz, laspy=("laspy",))
    assert code == 0 and not result.ok
    assert len(result.errors) == 5, result.errors
    assert "(engine rule X6: " in result.errors[0] and "(engine rule X12: " in result.errors[1]
    assert result.errors[2].startswith("'Run unattended (--yes)' is refused")
    assert result.errors[3].startswith("tag: 'a/b' holds '/'")
    assert result.errors[4].startswith("The cloud wall.laz is a .laz file, but laspy has no LAZ backend")
    assert result.config_file == adapter.CONFIG_NAME           # built in full: Preview shows it beside the errors
    # the run refuses with exactly these lines (exit 2, adapter_error.txt)
    monkeypatch.setattr(adapter, "_module_available", lambda name: name == "laspy")
    code, run_dir = run(tmp_path, monkeypatch, params, cloud=laz)
    assert code == 2
    assert (run_dir / adapter.ERROR_NAME).read_text(encoding="utf-8") == "ERROR: " + "\n".join(result.errors) + "\n"


def test_a_refused_field_is_listed_and_no_rule_reads_its_key(tmp_path: Path, monkeypatch) -> None:
    """The reference rule (S2) and a field the adapter refuses are errors; a
    rule that would read the refused key is not checked (no follow-on error);
    the config is not shown when it could not be built in full."""
    params = form(reference_xyz=None, batch_yes=True, adopt="selected_vali",
                  kinematics_all_sets_are_joints=True)
    code, out, result = preflight(tmp_path, monkeypatch, params)
    assert code == 0 and not result.ok
    assert result.errors[0] == adapter.EMPTY_REFERENCE_MESSAGE                    # in the form's order
    assert result.errors[1].startswith("adopt: expected ")                         # the field's own words
    assert not any("'Adopt (unattended runs)' is empty" in text for text in result.errors)   # B3 does not read it
    assert result.config_file is None and not (out / adapter.CONFIG_NAME).exists()
    assert result.warnings == () and result.notes == ()


def test_the_interface_missing_is_an_error_not_a_crash(tmp_path: Path, monkeypatch) -> None:
    out = answer_folder(tmp_path)
    (out / "params.json").write_text(json.dumps(form()), encoding="utf-8")
    monkeypatch.setattr(adapter, "INTERFACE_FILE", tmp_path / "nowhere" / "engine_interface.json")
    code = adapter.main(["preflight", "--action", "run", "--params", str(out / "params.json"), "--out", str(out),
                         "--cloud=" + CLOUD])
    result = load_preflight(out / adapter.PREFLIGHT_NAME, spec_for("run"))
    assert code == 0 and not result.ok
    assert result.errors == ("this plug speaks engine-interface-1; found no interface description at {0}".format(
        tmp_path / "nowhere" / "engine_interface.json"),)


@pytest.mark.parametrize("command", ["preflight", "import"])
def test_preflight_and_import_need_their_action(command: str) -> None:
    with pytest.raises(SystemExit):
        adapter.main([command, "--params", "p.json", "--out", "x", "--json", "x.json"])


# -- the redo plan -------------------------------------------------------------------------- #


def test_a_redo_lists_the_plan_refusal_and_its_plan_as_notes(tmp_path: Path, monkeypatch) -> None:
    previous = previous_studio_run(tmp_path / "earlier", form())
    card = str(previous / "resolved_run.json")
    code, out, result = preflight(tmp_path, monkeypatch, form(action="redo_stage"), action="redo_stage",
                                  previous=card)
    assert code == 0 and result.errors == (adapter.NOTHING_TO_DO_MESSAGE.format(to="06_hazard"),)
    code, out, result = preflight(tmp_path, monkeypatch, form(action="redo_stage", redo="01_ingest"),
                                  action="redo_stage", previous=card)
    assert result.errors == (adapter.REDO_FROM_INGEST_MESSAGE,)
    # 'This form' with a new friction angle: the plan in plain words, the changes in one note
    changed = form(action="redo_stage", settings="form", kinematics_friction_deg=30.0)
    code, out, result = preflight(tmp_path, monkeypatch, changed, action="redo_stage", previous=card)
    assert result.ok, result.errors
    notes = result.notes
    assert notes[0] == "continue / redo: the run being continued is {0}".format(previous)
    assert notes[1] == "settings: this form"
    assert notes[2].startswith("reused, not computed again: 01_ingest, 02_orientation, 03_facets, 04_edges from ")
    change = next(note for note in notes if note.startswith("changed since the run being continued:"))
    assert "\n  - kinematics.friction_deg: 34.0 -> 30.0 (needs 05_stereonet; the run that computed it: " in change
    assert "Auto: --redo 05_stereonet (the earliest stage the changes need); computed: 05_stereonet, 06_hazard" in notes


def test_a_plan_refusal_still_lists_the_forms_own_errors(tmp_path: Path, monkeypatch) -> None:
    previous = previous_studio_run(tmp_path / "earlier", form())
    params = form(action="redo_stage", settings="form", redo="01_ingest", joint_sets_em_min_starts=20,
                  joint_sets_em_max_starts=10, tag="-x")
    code, out, result = preflight(tmp_path, monkeypatch, params, action="redo_stage",
                                  previous=str(previous / "resolved_run.json"))
    assert result.errors[0] == adapter.REDO_FROM_INGEST_MESSAGE
    assert "(engine rule X6: " in result.errors[1] and result.errors[2].startswith("tag: '-x' starts with '-'")


# -- the warnings and their fixes ----------------------------------------------------------- #


def _warning(result, start: str):
    return next(warning for warning in result.warnings if warning.text.startswith(start))


def test_the_memory_warning_offers_stop_after_04_and_the_fix_clears_it(tmp_path: Path, monkeypatch) -> None:
    cloud = str(write_las(tmp_path / "wall.las", 6000000))
    code, out, result = preflight(tmp_path, monkeypatch, form(), cloud=cloud)
    assert result.ok and len(result.warnings) == 1
    memory = _warning(result, "6,000,000 points. The pipeline documents")
    assert memory.fix is not None and not memory.fix_problem                 # the shell's rules accept it
    assert (memory.fix.label, dict(memory.fix.values)) == ("Stop after 04_edges", {"to_stage": "04_edges"})
    code, out, result = preflight(tmp_path, monkeypatch, {**form(), **memory.fix.values}, cloud=cloud)
    assert result.ok and result.warnings == ()                                 # the fix applied: clean


def test_the_gmm_warning_offers_untick_gmm_only_when_that_leaves_a_valid_form(tmp_path: Path, monkeypatch) -> None:
    cloud = str(write_las(tmp_path / "wall.las", 2000000))
    code, out, result = preflight(tmp_path, monkeypatch, form(**{GMM: True}), cloud=cloud)
    gmm = _warning(result, "'Gaussian mixture (GMM)' is ticked")
    assert (gmm.fix.label, dict(gmm.fix.values), gmm.fix_problem) == ("Untick GMM", {GMM: False}, "")
    code, out, result = preflight(tmp_path, monkeypatch, {**form(**{GMM: True}), **gmm.fix.values}, cloud=cloud)
    assert result.warnings == ()
    # (an adoption naming gmm needs gmm as the downstream source, rule X16 - the second case)
    for values in ({GMM: True, tick_field(METHODS, "watson"): False},                 # GMM alone: no method left
                   {GMM: True, "joint_sets_downstream_source": "gmm"},                # gmm by name: rule X8
                   {GMM: True, "joint_sets_downstream_source": "gmm", "adopt": '{"method": "gmm", "K": 3}'}):
        code, out, result = preflight(tmp_path, monkeypatch, form(**values), cloud=cloud)
        assert result.ok and _warning(result, "'Gaussian mixture (GMM)' is ticked").fix is None, values


def test_no_fix_for_the_reference_or_the_legacy_preset(tmp_path: Path, monkeypatch) -> None:
    cloud = str(write_las(tmp_path / "wall.las", 50000))
    code, out, result = preflight(tmp_path, monkeypatch, form(reference_xyz=[0.0, 0.0, 0.0]), cloud=cloud)
    (far,) = result.warnings
    assert far.text.startswith("Reference point (0, 0, 0) lies ") and far.fix is None
    code, out, result = preflight(tmp_path, monkeypatch, form("legacy_aug2026"), cloud=cloud)
    (legacy,) = result.warnings
    assert legacy.text.startswith("Preset 'Legacy reproduction (Aug 2026)': ") and legacy.fix is None


def test_a_redo_offers_stop_after_04_only_when_it_computes_04_or_earlier(tmp_path: Path, monkeypatch) -> None:
    cloud = str(write_las(tmp_path / "wall.las", 6000000))
    previous = previous_studio_run(tmp_path / "earlier", form(**{GMM: True}), cloud=cloud)
    card = str(previous / "resolved_run.json")
    late = form(action="redo_stage", redo="05_stereonet")
    code, out, result = preflight(tmp_path, monkeypatch, late, action="redo_stage", previous=card)
    assert result.ok and _warning(result, "6,000,000 points").fix is None        # stopping at 04 would redo nothing
    early = form(action="redo_stage", redo="03_facets")
    code, out, result = preflight(tmp_path, monkeypatch, early, action="redo_stage", previous=card)
    assert _warning(result, "6,000,000 points").fix.label == "Stop after 04_edges"
    # 'Same as the continued run': the methods are the earlier run's - no 'Untick GMM' to click
    assert _warning(result, "'Gaussian mixture (GMM)' is ticked").fix is None


# -- the Windows path limit (item 5c) ----------------------------------------------------- #

#: the longest relative path under each method (EI outputs, <method> expanded)
LONGEST = "03_facets/joint_sets/spherical_kmeans/stereonet_spherical_kmeans.png"


def _config(**values):
    params = form(**values)
    return params, adapter.build_config_overrides(params)


def _defaults() -> dict:
    return adapter.interface_defaults(interface()) if INTERFACE_FILE.is_file() else {}


def test_the_longest_path_follows_the_methods_and_the_stages(tmp_path: Path) -> None:
    defaults = _defaults()
    _params, all_methods = _config(joint_sets_method_spherical_kmeans=True, **{GMM: True})
    assert adapter.longest_output_path(STAGES, all_methods, defaults) == (len(LONGEST), LONGEST)
    _params, watson = _config()
    length, path = adapter.longest_output_path(STAGES, watson, defaults)
    assert length < len(LONGEST) and "spherical_kmeans" not in path
    length, path = adapter.longest_output_path(STAGES[:2], all_methods, defaults)
    assert path.split("/")[0] in ("01_ingest", "02_orientation") or "/" not in path      # stops at 02


@sibling
def test_the_longest_path_reads_the_files_requires(tmp_path: Path) -> None:
    """EI outputs.rules[3]: joint_sets/<method>/ needs em_mode multi_start - not
    under the Legacy preset, whose hidden method boxes are not counted."""
    defaults = _defaults()
    params = preset_params("legacy_aug2026", joint_sets_method_spherical_kmeans=True)
    config = adapter.build_config_overrides(params)
    assert adapter.longest_output_path(STAGES, config, defaults) == (43, "06_hazard/map_face_wedge_cvx_dens_phi25.png")
    # another legacy friction sweep: EI outputs.rules[17] writes phi<p0> instead - the phi25 name still counts
    # (path_limit.ignore_requires), the longest of either
    swept = adapter.build_config_overrides(preset_params("legacy_aug2026", hazard_friction_sweep_deg="30, 35, 40"))
    assert adapter.longest_output_path(STAGES, swept, defaults) == (43, "06_hazard/map_face_wedge_cvx_dens_phi25.png")


def test_a_job_folder_too_deep_for_windows_is_refused_with_the_number(tmp_path: Path, monkeypatch) -> None:
    defaults = _defaults()
    _params, config = _config(joint_sets_method_spherical_kmeans=True)
    tag = "audited"
    fixed = 1 + adapter.RUN_STAMP_LENGTH + 1 + len(tag) + 1 + len(LONGEST)      # after the job folder
    project = Path("C:/") / ("p" * 40)

    def job(total: int) -> Path:
        base = project / "runs"
        return base / ("j" * (total - fixed - len(str(base)) - 1))

    monkeypatch.setattr(adapter, "long_paths_enabled", lambda: False)
    assert adapter.path_refusal(job(249), tag, STAGES, config, defaults) is None
    refusal = adapter.path_refusal(job(250), tag, STAGES, config, defaults)
    assert refusal == {"kind": "path_length", "text": (
        "This project folder is too deep for Windows: the longest result file would be 250 characters (limit "
        "260). Move the project to a shorter path, for example D:\\Projects\\{0}.".format(project.name))}
    monkeypatch.setattr(adapter, "long_paths_enabled", lambda: True)            # long paths on: no limit
    assert adapter.path_refusal(job(400), tag, STAGES, config, defaults) is None
    # the run's own refusal and the pre-flight's are one function: assess_job lists it with the others
    monkeypatch.setattr(adapter, "long_paths_enabled", lambda: False)
    pin_interface(monkeypatch, tmp_path)
    job_dir = job(300)
    assessed = adapter.assess_job("run", form(joint_sets_method_spherical_kmeans=True), {"cloud": CLOUD}, tmp_path,
                                  json.loads(adapter.INTERFACE_FILE.read_text(encoding="utf-8")), job_dir=job_dir)
    assert assessed["errors"][-1].startswith("This project folder is too deep for Windows: the longest result file "
                                             "would be 300 characters")


def test_the_preflight_measures_the_job_folder_the_run_will_get(tmp_path: Path) -> None:
    import datetime
    from lithocloud.core import runs
    out = tmp_path / "project" / ".lithocloud" / "checks" / "preflight-ab12cd34"
    predicted = adapter.predicted_job_dir(out, "run", "working_set")
    assert predicted.parent == tmp_path / "project" / runs.RUNS_DIRNAME
    assert len(predicted.name) == len("2026-11-26_1432_geohazard_run_working_set") + 3   # + a same-minute suffix
    assert predicted.name[15:] == "_geohazard_run_working_set_99"
    # the shell's own name of that folder (lithocloud core/runs.py), the suffix room aside
    when = datetime.datetime.strptime(predicted.name[:15], adapter.JOB_STAMP_FORMAT)
    assert adapter.JOB_STAMP_FORMAT == runs._STAMP_FMT and load_manifest(ENGINE_DIR).id == adapter.ENGINE_ID
    assert predicted.name == runs.run_dir_name("geohazard", "run", when, preset="working_set") + "_99"
    assert adapter.predicted_job_dir(tmp_path / "elsewhere", "run", "audited") == tmp_path / "elsewhere"


def test_long_path_support_is_asked_of_this_process(monkeypatch) -> None:
    """ntdll's RtlAreLongPathsEnabled: the process-level answer (the system's
    LongPathsEnabled and the interpreter's longPathAware manifest); a probe
    that fails is 'not enabled'; outside Windows there is no such limit."""
    import ctypes
    if os.name == "nt":
        probe = ctypes.WinDLL("ntdll").RtlAreLongPathsEnabled
        probe.restype = ctypes.c_ubyte
        assert adapter.long_paths_enabled() is bool(probe())

        def broken(name):
            raise OSError("no ntdll")
        monkeypatch.setattr(ctypes, "WinDLL", broken)
        assert adapter.long_paths_enabled() is False
    monkeypatch.setattr(adapter.os, "name", "posix")
    assert adapter.long_paths_enabled() is True


def test_the_path_limit_and_the_files_come_from_the_table() -> None:
    limit = TABLE["preflight"]["path_limit"]
    assert (limit["limit"], limit["error_at"]) == (260, 250)
    paths = [path for path, _requires in limit["files"]]
    assert "03_facets/joint_sets/<method>/stereonet_<method>.png" in paths
    assert all("<name>" not in path and "<n>" not in path for path in paths)
    assert any(requires == {"joint_sets.em_mode": "multi_start"} for path, requires in limit["files"]
               if path.startswith("03_facets/joint_sets/<method>/"))


# -- the review of V9 --------------------------------------------------------------------- #


def test_the_path_limit_is_an_error_of_the_preflight_and_of_the_run(tmp_path: Path, monkeypatch) -> None:
    """Through ``adapter.py preflight`` (the predicted job folder) and the run
    (its own job folder), long paths off - each measured as path_refusal does."""
    project = tmp_path / ("p" * max(1, 125 - len(str(tmp_path)) - 1))
    params = form()
    config = adapter.build_config_overrides(params)
    defaults = adapter.interface_defaults(json.loads(adapter.INTERFACE_FILE.read_text(encoding="utf-8"))) \
        if INTERFACE_FILE.is_file() else {}
    pin_interface(monkeypatch, tmp_path)
    monkeypatch.setattr(adapter, "_module_available", lambda name: True)
    monkeypatch.setattr(adapter, "long_paths_enabled", lambda: False)
    out = project / ".lithocloud" / "checks" / "preflight-ab12cd34"
    out.mkdir(parents=True)
    (out / "params.json").write_text(json.dumps(params), encoding="utf-8")
    assert adapter.main(["preflight", "--action", "run", "--params", str(out / "params.json"), "--out", str(out),
                         "--cloud=" + CLOUD]) == 0
    result = load_preflight(out / adapter.PREFLIGHT_NAME, spec_for("run"))
    longest = adapter.longest_output_path(STAGES, config, adapter.interface_defaults(
        json.loads(adapter.INTERFACE_FILE.read_text(encoding="utf-8"))))[0]
    length = len(str(adapter.predicted_job_dir(out, "run", "audited"))) + 1 + adapter.RUN_STAMP_LENGTH + 1 + \
        len("audited") + 1 + longest
    assert length >= 250 and result.errors == (adapter.PATH_TOO_LONG_MESSAGE.format(
        length=length, limit=260, name=project.name),)
    # the run, from a job folder of about 170 characters: refused before launch with the same words
    run_dir = project / "runs" / ("j" * (170 - len(str(project)) - 6))
    run_dir.mkdir(parents=True)
    (run_dir / "params.json").write_text(json.dumps(params), encoding="utf-8")
    engine = fake_engine(monkeypatch)
    assert adapter.main(["run", "--params", str(run_dir / "params.json"), "--out", str(run_dir),
                         "--cloud=" + CLOUD]) == 2
    assert engine.commands == []
    text = (run_dir / adapter.ERROR_NAME).read_text(encoding="utf-8")
    assert text.startswith("ERROR: This project folder is too deep for Windows: the longest result file would be ")
    assert "Move the project to a shorter path, for example D:\\Projects\\{0}.".format(project.name) in text


def test_stop_after_04_is_not_offered_to_a_redo_from_a_later_stage(tmp_path: Path, monkeypatch) -> None:
    """Review of V9: the earlier run holds 01-03; a redo from 05_stereonet, chosen
    by hand, computes 04-06 - stopping at 04 would be refused ('Redo from
    05_stereonet comes after Run up to 04_edges'): no fix. Auto: the fix."""
    cloud = str(write_las(tmp_path / "wall.las", 6000000))
    previous = previous_studio_run(tmp_path / "earlier", form(), cloud=cloud, done=STAGES[:3])
    card = str(previous / "resolved_run.json")
    for redo, offered in (("05_stereonet", False), ("auto", True)):
        code, out, result = preflight(tmp_path, monkeypatch, form(action="redo_stage", redo=redo), action="redo_stage",
                                      previous=card)
        memory = _warning(result, "6,000,000 points")
        assert (memory.fix is not None) is offered, redo
        if offered:
            fixed = {**form(action="redo_stage", redo=redo), **memory.fix.values}
            code, out, again = preflight(tmp_path, monkeypatch, fixed, action="redo_stage", previous=card)
            assert again.ok, again.errors
