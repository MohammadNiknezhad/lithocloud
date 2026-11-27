"""The _demo engine's 'progress' action (amendment A8, 2026-11-24), end to
end: the real engine as a subprocess, its status file polled by a real job
panel wired the way the main window wires it."""

from __future__ import annotations

import dataclasses
import shutil
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings

from lithocloud.core import create_project, load_manifest, load_params
from lithocloud.ui import settings
from lithocloud.ui.job_panel import LAST_PROGRESS_PREFIX, JobPanel
from lithocloud.ui.job_runner import JobRequest, JobRunner
from lithocloud.ui.main_window import MainWindow

TIMEOUT_MS = 60_000


@pytest.fixture()
def demo(repo_root: Path):
    return load_manifest(repo_root / "engines" / "_demo")


def test_only_the_progress_action_declares_a_block(demo) -> None:
    assert demo.action("progress").progress is not None
    assert [a.id for a in demo.actions if a.progress is None] == [
        "run", "ask", "results", "fields", "check", "live"]           # V7: 'fields', V8: 'check', L1: 'live'
    spec = demo.action("progress").progress
    assert spec.stages == ("prepare", "count", "search", "write")
    assert spec.terminal == ("finished", "failed")


def test_the_panel_follows_the_run_and_keeps_the_last_state(qtbot, tmp_path: Path, demo, repo_root) -> None:
    params = load_params(repo_root / "engines" / "_demo" / "params_progress.json").defaults()
    params["seconds"] = 2.5
    workspace = tmp_path / "ws"
    runner = JobRunner(workspace)
    panel = JobPanel()
    qtbot.addWidget(panel)
    panel.show()
    runner.job_started.connect(
        lambda job: panel.job_started(job.run_dir.name, runner.queued, run_dir=job.run_dir,
                                      progress=job.request.action.progress)
    )
    seen: list[tuple[str, int, int]] = []
    display = panel.progress_display
    display.updated.connect(
        lambda: seen.append((display.state_label.text(), display.bar.maximum(), display.bar.value()))
    )
    finished: list[tuple] = []
    runner.job_finished.connect(lambda job, code, ok: finished.append((job, ok)))
    runner.job_finished.connect(lambda *_args: panel.job_finished())

    runner.submit(JobRequest(engine=demo, action=demo.action("progress"), params=params))
    qtbot.waitUntil(lambda: bool(finished), timeout=TIMEOUT_MS)
    job, ok = finished[0]
    assert ok                                               # the exit code decided
    states = [state for state, _maximum, _value in seen if state]
    assert any("count (stage 2 of 4)" in state for state in states), states
    assert any(maximum == 0 for state, maximum, _ in seen if "search" in state), seen   # busy bar
    assert not display.isVisible() and not display.is_polling()
    last = panel.last_progress(job.run_dir.name)
    assert last.startswith("finished  ·  write (stage 4 of 4)")
    panel.refresh_history(workspace)
    assert panel._history.topLevelItem(0).toolTip(0).startswith(LAST_PROGRESS_PREFIX + "finished")


# --------------------------------------------------------------------------- #
# Through the real main window, on both launch paths (review TESTS-1)
# --------------------------------------------------------------------------- #


@pytest.fixture()
def demo_window(qtbot, tmp_path: Path, repo_root: Path, monkeypatch) -> MainWindow:
    new_ini, legacy_ini = str(tmp_path / "lithocloud.ini"), str(tmp_path / "legacy.ini")
    monkeypatch.setattr(settings, "_store", lambda: QSettings(new_ini, QSettings.Format.IniFormat))
    monkeypatch.setattr(settings, "_legacy_store", lambda: QSettings(legacy_ini, QSettings.Format.IniFormat))
    shutil.copytree(repo_root / "engines" / "_demo", tmp_path / "root" / "engines" / "_demo")
    window = MainWindow(create_project("Site", tmp_path / "project"), engines_root=tmp_path / "root", dev=True)
    qtbot.addWidget(window)
    window.show()
    return window


@pytest.mark.parametrize("console", [False, True], ids=["background", "console window"])
def test_the_main_window_wires_the_display_for_both_launch_paths(qtbot, demo_window: MainWindow, console: bool) -> None:
    demo = next(e for e in demo_window.engines if e.id == "demo")
    action = demo.action("progress")
    if console:
        action = dataclasses.replace(action, interactive=True)        # Popen in its own console
    params = {**load_params(demo.params_path("progress")).defaults(), "seconds": 2.5}
    display = demo_window.job_panel.progress_display
    readings: list[str] = []
    display.updated.connect(lambda: readings.append(display.state_label.text()))
    finished: list[tuple] = []
    demo_window.runner.job_finished.connect(lambda job, code, ok: finished.append((job, ok)))
    demo_window.runner.submit(JobRequest(engine=demo, action=action, params=params))
    qtbot.waitUntil(lambda: bool(finished), timeout=TIMEOUT_MS)
    job, ok = finished[0]
    assert ok
    assert any(text.startswith("running") for text in readings), readings     # polled while it ran
    assert demo_window.job_panel.last_progress(job.run_dir.name).startswith("finished")
    assert not display.is_polling() and not display.isVisible()
