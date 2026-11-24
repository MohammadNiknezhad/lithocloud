"""The _demo engine's 'progress' action (amendment A8, 2026-11-24), end to
end: the real engine as a subprocess, its status file polled by a real job
panel wired the way the main window wires it."""

from __future__ import annotations

from pathlib import Path

import pytest

from lithocloud.core import load_manifest, load_params
from lithocloud.ui.job_panel import LAST_PROGRESS_PREFIX, JobPanel
from lithocloud.ui.job_runner import JobRequest, JobRunner

TIMEOUT_MS = 60_000


@pytest.fixture()
def demo(repo_root: Path):
    return load_manifest(repo_root / "engines" / "_demo")


def test_only_the_progress_action_declares_a_block(demo) -> None:
    assert demo.action("progress").progress is not None
    assert [a.id for a in demo.actions if a.progress is None] == ["run", "ask", "results"]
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
