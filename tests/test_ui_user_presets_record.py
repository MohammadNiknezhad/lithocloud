"""Amendment A12 (session V13): an engine never learns that user presets
exist. Under a user preset every engine-side value is the BASE engine
preset's - one test per channel: the run's params.json, the pre-flight (and
its fix), the import, the evidence command, the run folder's suffix and
visible_when. Then the record: the run manifest's keys, a run from an
engine preset recorded byte for byte as before, and the History tooltip.
Real subprocesses (tests/user_presets_support.py)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from lithocloud.core import PRESET_ORIGIN_USER, read_run_manifest
from lithocloud.core.manifest import render_prompt_command
from lithocloud.core.evidence import evidence_dir
from lithocloud.ui.evidence_command import EvidenceCommand
from lithocloud.ui.job_panel import JobPanel
from lithocloud.ui.job_runner import PARAMS_NAME, JobRunner

from user_presets_support import (  # noqa: F401 - fixtures
    EVIDENCE_TEMPLATE,
    Studio,
    full_values,
    isolated_settings,
    keep_studios,
    no_dialog_left_open,
    preset_entry,
    write_engine,
    write_user_presets,
)

TIMEOUT_MS = 30_000
#: a user preset on 'careful' whose values are none of careful's
BENCH = preset_entry("Bench 3", "careful", values=full_values(rows=42, mode="b", tag="bench", ratio=0.25,
                                                              careful_note="kept note", site="Bench site"))
BASE = "careful"
#: a run manifest's keys, in order, as every run from a preset has written
#: them since A4 (the A12 session must not change them)
TODAYS_PRESET_RUN_KEYS = [
    "version", "engine", "engine_version", "action", "params", "inputs", "started", "finished", "exit_code",
    "command", "cwd", "argv", "interactive", "preset", "preset_modified", "outputs",
]


@pytest.fixture()
def up(qtbot, tmp_path: Path) -> Studio:
    write_engine(tmp_path)
    write_user_presets(tmp_path / "ws", BENCH)
    studio = Studio(qtbot, tmp_path)
    studio.pick("Bench 3")
    assert studio.panel.current_preset() == (BASE, False) and studio.panel.current_user_preset() == "Bench 3"
    return studio


def run_job(qtbot, studio: Studio, request):
    runner = JobRunner(studio.workspace)
    runner.python = sys.executable
    finished: list = []
    runner.job_finished.connect(lambda job, code, ok: finished.append((job, code, ok)))
    runner.submit(request)
    qtbot.waitUntil(lambda: bool(finished), timeout=TIMEOUT_MS)
    job, code, ok = finished[0]
    assert ok and code == 0
    return job


def requested(studio: Studio):
    """Press Run: the pre-flight, then the request it lets through."""
    outcome = studio.run()
    assert outcome.kind == "preflight" and outcome.status == "done"
    assert len(studio.sent) == 1
    return studio.sent[0]


def expected_params(values: dict, preset: str) -> dict:
    return {**values, "preset": preset}


def seen_of(studio: Studio, kind: str) -> list[dict]:
    return [entry["params"] for entry in studio.seen() if entry["kind"] == kind]


# --------------------------------------------------------------------------- #
# Every engine-side value is the base engine preset's - one test per channel
# --------------------------------------------------------------------------- #


def test_channel_params_json_preset_is_the_base_and_nothing_else_is_added(qtbot, up: Studio) -> None:
    request = requested(up)
    assert request.preset == BASE and request.preset_user == "Bench 3"
    job = run_job(qtbot, up, request)
    payload = expected_params(BENCH["values"], BASE)
    # exactly the bytes a run from the base preset with these values writes
    written = (job.run_dir / PARAMS_NAME).read_bytes()
    assert written == (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    assert seen_of(up, "run") == [payload]                                   # what the engine read
    assert "preset_user" not in json.loads(written)


def test_channel_the_preflight_gets_the_base(up: Studio) -> None:
    requested(up)
    assert seen_of(up, "preflight") == [expected_params(BENCH["values"], BASE)]


def test_channel_the_preflight_after_a_fix_gets_the_base_and_the_request_keeps_the_user_preset(
        qtbot, up: Studio) -> None:
    up.form.widget("site").setText("fixme")                                  # the fake's warning with a fix
    up.run()
    dialog = up.panel.preflight_dialog
    assert list(dialog.fix_buttons) == [0]
    with qtbot.waitSignal(up.panel.command_finished, timeout=20000):
        dialog.fix_buttons[0].click()
    dialog.run_button.click()
    assert [params["preset"] for params in seen_of(up, "preflight")] == [BASE, BASE]
    assert [params["site"] for params in seen_of(up, "preflight")] == ["fixme", "fixed"]
    assert all("preset_user" not in params for params in seen_of(up, "preflight"))
    (request,) = up.sent
    assert (request.preset, request.preset_modified, request.preset_user) == (BASE, True, "Bench 3")


def test_channel_preview_config_runs_the_preflight_with_the_base(qtbot, up: Studio) -> None:
    with qtbot.waitSignal(up.panel.command_finished, timeout=20000) as blocker:
        up.panel._preview_button.click()
    assert blocker.args[0].kind == "preview" and blocker.args[0].status == "done"
    up.panel.config_view.reject()
    qtbot.waitUntil(lambda: up.panel.config_view is None, timeout=5000)
    assert seen_of(up, "preflight") == [expected_params(BENCH["values"], BASE)]


def test_channel_the_import_gets_the_base(qtbot, up: Studio, tmp_path: Path, monkeypatch) -> None:
    from lithocloud.ui import engine_panel as panel_module

    picked = tmp_path / "config.json"
    picked.write_text(json.dumps({"values": {"rows": 9}}), encoding="utf-8")
    monkeypatch.setattr(panel_module.QFileDialog, "getOpenFileName", lambda *a: (str(picked), ""))
    with qtbot.waitSignal(up.panel.command_finished, timeout=20000):
        up.panel._import_button.click()
    assert seen_of(up, "import") == [expected_params(BENCH["values"], BASE)]


def test_channel_the_evidence_command_gets_the_base(qtbot, up: Studio) -> None:
    """The evidence command of a driven job reads the run's params.json
    ({params_file}; main_window gives it run_dir / params.json): rendered
    and run as the evidence area does, it reads the base."""
    job = run_job(qtbot, up, requested(up))
    argv = render_prompt_command(
        up.engine, job.request.action, EVIDENCE_TEMPLATE, python=sys.executable, run_dir=job.run_dir,
        params_file=job.run_dir / PARAMS_NAME, inputs={}, prompt_id="review",
        evidence_dir=evidence_dir(job.run_dir, "review"),
    )
    command = EvidenceCommand(argv, up.engine.working_dir(), job.run_dir, "review")
    with qtbot.waitSignal(command.finished, timeout=20000) as blocker:
        command.start()
    outcome = blocker.args[0]
    assert outcome.status == "done", outcome.reason
    assert outcome.answer.notes == ("preset " + BASE,)
    assert seen_of(up, "evidence") == [expected_params(BENCH["values"], BASE)]


def test_channel_the_run_folder_ends_in_the_base(qtbot, up: Studio) -> None:
    job = run_job(qtbot, up, requested(up))
    assert job.run_dir.name.endswith("_upfake_checked_" + BASE)
    assert "Bench" not in job.run_dir.name


def test_channel_visible_when_sees_the_base(up: Studio) -> None:
    assert up.form.preset_name == BASE
    assert up.form.is_visible("careful_note")                                # careful's own row
    up.pick("Fast (default)")
    assert not up.form.is_visible("careful_note")


# --------------------------------------------------------------------------- #
# The record
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("edit", [False, True])
def test_the_manifest_records_the_base_the_user_preset_and_its_origin(qtbot, up: Studio, edit: bool) -> None:
    if edit:
        up.form.widget("rows").setValue(43)                                  # modified against Bench 3
    job = run_job(qtbot, up, requested(up))
    manifest = read_run_manifest(job.run_dir)
    assert manifest["preset"] == BASE and manifest["preset_modified"] is edit
    assert manifest["preset_user"] == "Bench 3" and manifest["preset_origin"] == PRESET_ORIGIN_USER == "user"
    assert list(manifest) == TODAYS_PRESET_RUN_KEYS[:-1] + ["preset_user", "preset_origin", "outputs"]
    assert "preset" not in manifest["params"]


def test_a_run_from_an_engine_preset_records_exactly_what_it_did_before(qtbot, tmp_path: Path) -> None:
    write_engine(tmp_path)
    write_user_presets(tmp_path / "ws", BENCH)                               # user presets exist, unused
    studio = Studio(qtbot, tmp_path)
    studio.panel.choose_preset(BASE)
    studio.form.widget("rows").setValue(77)
    request = requested(studio)
    assert (request.preset, request.preset_modified, request.preset_user) == (BASE, True, None)
    job = run_job(qtbot, studio, request)
    values = studio.form.values()
    assert (job.run_dir / PARAMS_NAME).read_bytes() == (
        json.dumps(expected_params(values, BASE), indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    manifest = read_run_manifest(job.run_dir)
    assert list(manifest) == TODAYS_PRESET_RUN_KEYS                          # no new key
    assert (manifest["preset"], manifest["preset_modified"]) == (BASE, True)
    assert manifest["params"] == values
    assert job.run_dir.name.endswith("_upfake_checked_" + BASE)
    assert seen_of(studio, "preflight") == [expected_params(values, BASE)]


def test_the_history_tooltip_says_the_user_preset(qtbot, up: Studio) -> None:
    run_job(qtbot, up, requested(up))
    up.panel.choose_preset("fast")
    up.sent.clear()
    run_job(qtbot, up, requested(up))
    panel = JobPanel()
    qtbot.addWidget(panel)
    panel.refresh_history(up.workspace)
    tree = panel._history
    rows = {tree.topLevelItem(i).text(0): tree.topLevelItem(i) for i in range(tree.topLevelItemCount())}
    user_row = next(item for name, item in rows.items() if name.endswith("_" + BASE))
    engine_row = next(item for name, item in rows.items() if name.endswith("_fast"))
    for column in range(user_row.columnCount()):
        assert user_row.toolTip(column) == "preset: Bench 3 (your preset, based on careful)"
    assert all(engine_row.toolTip(column) == "" for column in range(engine_row.columnCount()))
