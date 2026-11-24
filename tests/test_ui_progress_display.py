"""Amendment A8 (2026-11-24): the job panel's progress display.

Temp run folders and files; each reading is taken with poll_now() (what the
timer calls), so nothing waits on a clock - except the check that a stopped
timer reads nothing more, which lets four ticks pass.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lithocloud.core import PROGRESS_SLOTS, ProgressSpec, write_run_manifest
from lithocloud.ui import progress_display as progress_display_module
from lithocloud.ui.job_panel import LAST_PROGRESS_PREFIX, JobPanel
from lithocloud.ui.progress_display import BAR_STEPS, ProgressDisplay, as_written, format_elapsed

SPEC = ProgressSpec.from_dict({
    "file": "native/progress.json",
    "schema": "demo-1",
    "poll_ms": 250,
    "fields": {slot: {"step": "task", "sub": "method"}.get(slot, slot) for slot in PROGRESS_SLOTS},
    "terminal": ["finished", "failed"],
    "stages": ["prepare", "count", "search", "write"],
})


def write(run_dir: Path, **values) -> None:
    path = run_dir / "native" / "progress.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema": "demo-1", "state": "running", **values}), encoding="utf-8")


@pytest.fixture()
def display(qtbot) -> ProgressDisplay:
    widget = ProgressDisplay()
    qtbot.addWidget(widget)
    widget.resize(500, 160)
    widget.show()
    return widget


def test_every_slot_is_shown_as_written(display: ProgressDisplay, tmp_path: Path) -> None:
    write(tmp_path, stage="search", task="joint sets", method="watson", fraction=0.25, done=10,
          total=40, detail="start 10 of 40 | best basin found 3x", elapsed_s=62.9,
          updated="2026-11-24T10:00:00-05:00")
    display.start(tmp_path, SPEC)
    assert display.isVisible()
    assert display.state_label.text() == "running  ·  search (stage 3 of 4)"
    assert display.step_label.text() == "joint sets  ·  watson"
    assert display.detail_label.text() == "start 10 of 40 | best basin found 3x"
    assert (display.bar.minimum(), display.bar.maximum(), display.bar.value()) == (0, BAR_STEPS, 250)
    assert display.counts_label.text() == "10 / 40"
    assert display.elapsed_label.text() == "elapsed 1:02"
    assert display.updated_label.text() == "updated 2026-11-24T10:00:00-05:00"
    assert display.bar.isVisibleTo(display) and display.counts_label.isVisibleTo(display)


def test_a_null_fraction_gives_a_busy_bar_and_no_counts_without_a_total(display, tmp_path: Path) -> None:
    write(tmp_path, stage="search", task="restarts", fraction=None, done=140, total=None,
          detail="start 140 of max 200")
    display.start(tmp_path, SPEC)
    assert (display.bar.minimum(), display.bar.maximum()) == (0, 0)     # indeterminate
    assert display.counts_label.text() == ""
    assert display.detail_label.text() == "start 140 of max 200"


def test_a_stage_outside_the_list_is_shown_without_a_position(display, tmp_path: Path) -> None:
    write(tmp_path, stage="S-1", fraction=1)
    display.start(tmp_path, SPEC)
    assert display.state_label.text() == "running  ·  S-1"
    assert display.bar.value() == BAR_STEPS


def test_no_stage_shows_the_state_alone(display, tmp_path: Path) -> None:
    write(tmp_path)
    display.start(tmp_path, SPEC)
    assert display.state_label.text() == "running"
    assert not display.step_label.isVisibleTo(display) and not display.detail_label.isVisibleTo(display)


def test_before_any_file_nothing_is_shown(display, tmp_path: Path) -> None:
    display.start(tmp_path, SPEC)
    assert display.state_label.text() == ""
    assert not display.bar.isVisibleTo(display)
    write(tmp_path, stage="prepare", fraction=0)
    display.poll_now()
    assert display.state_label.text() == "running  ·  prepare (stage 1 of 4)"
    assert display.bar.isVisibleTo(display)


def test_polling_stops_at_a_terminal_state(qtbot, display, tmp_path: Path) -> None:
    write(tmp_path, stage="count", fraction=0.5)
    display.start(tmp_path, SPEC)
    assert display.is_polling()
    write(tmp_path, state="finished", stage="write", fraction=1)
    display.poll_now()
    assert not display.is_polling()
    assert display.state_label.text().startswith("finished")
    write(tmp_path, state="running", stage="count")                    # not read any more:
    qtbot.wait(4 * SPEC.poll_ms)                                       # four ticks pass unread
    assert display.state_label.text().startswith("finished")


def test_polling_stops_when_the_job_ends(display, tmp_path: Path) -> None:
    write(tmp_path, stage="count", task="rows", fraction=0.5, done=5, total=10)
    display.start(tmp_path, SPEC)
    write(tmp_path, stage="write", task="rows", fraction=1.0, done=10, total=10)   # written just before exit
    summary = display.stop()
    assert not display.is_polling() and not display.isVisible()
    assert summary == "running  ·  write (stage 4 of 4)  ·  rows  ·  10 / 10"


def test_a_bad_file_keeps_the_last_display(display, tmp_path: Path) -> None:
    write(tmp_path, stage="count", fraction=0.5)
    display.start(tmp_path, SPEC)
    (tmp_path / "native" / "progress.json").write_text('{"schema": "demo-1", "sta', encoding="utf-8")
    display.poll_now()
    assert display.state_label.text() == "running  ·  count (stage 2 of 4)"
    assert display.bar.value() == 500


def test_the_waiting_hook_replaces_the_bar(display, tmp_path: Path) -> None:
    write(tmp_path, stage="search", fraction=0.4, done=4, total=10)
    display.start(tmp_path, SPEC)
    display.set_waiting("waiting for your answer - Joint sets")
    assert display.waiting_label.isVisibleTo(display)
    assert display.waiting_label.text() == "waiting for your answer - Joint sets"
    assert not display.bar.isVisibleTo(display) and not display.counts_label.isVisibleTo(display)
    display.poll_now()                                                   # a reading keeps it
    assert display.waiting_label.isVisibleTo(display)
    display.set_waiting(None)
    assert display.bar.isVisibleTo(display) and not display.waiting_label.isVisibleTo(display)


def test_a_long_text_is_elided_with_the_whole_text_in_the_tooltip(display, tmp_path: Path) -> None:
    long_detail = "start 140 of max 200 | " + "best basin found 11x | " * 20
    write(tmp_path, stage="search", detail=long_detail)
    display.start(tmp_path, SPEC)
    label = display.detail_label
    assert label.text() == long_detail and label.toolTip() == long_detail
    assert label.shown_text().endswith("…") and len(label.shown_text()) < len(long_detail)


def test_odd_values_never_break_the_display_or_the_job_end(display, tmp_path: Path) -> None:
    """Review PROGRESS-2: Infinity is legal JSON for Python; it is shown as
    written, and stop() always stops polling."""
    (tmp_path / "native").mkdir()
    (tmp_path / "native" / "progress.json").write_text(
        '{"schema": "demo-1", "state": "running", "elapsed_s": Infinity, "done": 1e400, "total": 2}',
        encoding="utf-8",
    )
    display.start(tmp_path, SPEC)
    assert display.elapsed_label.text() == "elapsed Infinity"
    assert display.counts_label.text() == "Infinity / 2"
    summary = display.stop()
    assert not display.is_polling() and not display.isVisible()
    assert summary.startswith("running")


def test_poll_ms_reaches_the_timer_and_a_terminal_state_is_not_read_again(display, tmp_path: Path) -> None:
    write(tmp_path, state="finished", stage="write")
    display.start(tmp_path, SPEC)
    assert display._timer.interval() == SPEC.poll_ms == 250
    assert not display.is_polling()
    write(tmp_path, state="running", stage="count")                     # after the terminal state
    assert display.stop().startswith("finished")                       # stop() did not read it


def test_a_reading_that_fails_to_render_leaves_the_last_display_whole(
    display, tmp_path: Path, monkeypatch
) -> None:
    """Review REG-1: a failure part-way through mixed two readings in the
    labels, and the history summary was built from that mix."""
    write(tmp_path, stage="count", task="rows", fraction=0.5, done=5, total=10, elapsed_s=12)
    display.start(tmp_path, SPEC)
    before = display.summary_text()
    assert before == "running  ·  count (stage 2 of 4)  ·  rows  ·  5 / 10  ·  elapsed 0:12"

    def broken(_value) -> str:
        raise RuntimeError("cannot format")

    monkeypatch.setattr(progress_display_module, "format_elapsed", broken)
    write(tmp_path, stage="search", task="pairs", fraction=0.9, done=9, total=10, elapsed_s=20)
    display.poll_now()
    assert display.summary_text() == before
    assert display.bar.value() == BAR_STEPS // 2
    monkeypatch.undo()
    display.poll_now()
    assert display.summary_text().startswith("running  ·  search (stage 3 of 4)  ·  pairs")


def test_whole_numbers_too_large_for_a_float_are_shown(display, tmp_path: Path) -> None:
    """Review REG-1: math.isfinite raised OverflowError on them."""
    huge = 10 ** 400
    write(tmp_path, stage="count", fraction=huge, done=huge, total=huge, elapsed_s=huge)
    display.start(tmp_path, SPEC)
    assert display.state_label.text() == "running  ·  count (stage 2 of 4)"
    assert display.bar.maximum() == 0                                   # busy: not 0..1
    assert display.counts_label.text() == "{0} / {0}".format(huge)
    hours, rest = divmod(huge, 3600)
    assert display.elapsed_label.text() == "elapsed {0}:{1:02d}:{2:02d}".format(hours, *divmod(rest, 60))
    assert format_elapsed(-huge) == str(-huge)


def test_values_are_never_reworded() -> None:
    assert as_written("1.50") == "1.50" and as_written(1.5) == "1.5" and as_written(True) == "true"
    assert as_written([1, 2]) == "[1, 2]" and as_written(None) == "null"
    assert format_elapsed(5) == "0:05" and format_elapsed(3725) == "1:02:05"
    assert format_elapsed("about a minute") == "about a minute" and format_elapsed(-1) == "-1"


# --------------------------------------------------------------------------- #
# In the job panel
# --------------------------------------------------------------------------- #


@pytest.fixture()
def panel(qtbot) -> JobPanel:
    widget = JobPanel()
    qtbot.addWidget(widget)
    widget.resize(520, 400)
    widget.show()
    return widget


def test_a_job_without_a_block_shows_no_display(panel: JobPanel, tmp_path: Path) -> None:
    panel.job_started("run", 0, run_dir=tmp_path, progress=None)
    assert not panel.progress_display.isVisible()
    panel.job_finished()
    assert panel.last_progress("run") is None


def test_a_job_without_a_block_never_inherits_the_last_state(panel: JobPanel, tmp_path: Path) -> None:
    """Review PROGRESS-1: the labels of the previous progress job leaked."""
    first = tmp_path / "first"
    write(first, state="finished", stage="write", fraction=1, done=2, total=2)
    panel.job_started("first", 0, run_dir=first, progress=SPEC)
    panel.job_finished()
    assert panel.last_progress("first").startswith("finished")
    panel.job_started("second", 0, run_dir=tmp_path / "second", progress=None)
    panel.job_finished()
    assert panel.last_progress("second") is None
    panel.job_started("third", 0, run_dir=tmp_path / "third", progress=SPEC)   # a block, no file
    panel.job_finished()
    assert panel.last_progress("third") is None


def test_the_last_state_stays_in_the_history_tooltip(panel: JobPanel, tmp_path: Path) -> None:
    workspace = tmp_path / "ws"
    run_dir = workspace / "runs" / "2026-11-24_1000_demo_progress"
    run_dir.mkdir(parents=True)
    write_run_manifest(run_dir, engine="demo", engine_version="0.1", action="progress")
    write(run_dir, stage="count", task="rows", fraction=0.3, done=3, total=10)
    panel.job_started(run_dir.name, 0, run_dir=run_dir, progress=SPEC)
    assert panel.progress_display.isVisible()
    write(run_dir, state="finished", stage="write", fraction=1, done=10, total=10)
    panel.job_finished()
    assert not panel.progress_display.isVisible()
    panel.refresh_history(workspace)
    item = panel._history.topLevelItem(0)
    expected = LAST_PROGRESS_PREFIX + "finished  ·  write (stage 4 of 4)  ·  10 / 10"
    assert [item.toolTip(c) for c in range(item.columnCount())] == [expected] * item.columnCount()


def test_a_run_with_a_problem_keeps_both_lines_in_the_tooltip(panel: JobPanel, tmp_path: Path) -> None:
    """Review TESTS-5(d): a run folder whose manifest cannot be read."""
    workspace = tmp_path / "ws"
    run_dir = workspace / "runs" / "2026-11-24_1100_demo_progress"
    run_dir.mkdir(parents=True)                                          # no manifest.json
    write(run_dir, state="failed", stage="search", task="pairs")
    panel.job_started(run_dir.name, 0, run_dir=run_dir, progress=SPEC)
    panel.job_finished()
    panel.refresh_history(workspace)
    item = panel._history.topLevelItem(0)
    tips = [item.toolTip(c) for c in range(item.columnCount())]
    problem, last = tips[0].split("\n")
    assert problem and not problem.startswith(LAST_PROGRESS_PREFIX)
    assert last == LAST_PROGRESS_PREFIX + "failed  ·  search (stage 3 of 4)  ·  pairs"
    assert tips == [tips[0]] * item.columnCount()
