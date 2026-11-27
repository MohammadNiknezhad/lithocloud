"""Amendment A14 (session L1): live results in the window.

The list (the running run first from the start, its results as they become
stable, an update that never moves expansion, selection or scroll, no live
result among the inputs), the Results tab (opens, the file list grows, a
changed file is read again once stable, a figure keeps its zoom), the two
endings (registered after exit code 0; incomplete after a failure or a
cancel), the incomplete run found again by a fresh window, an action without
the block unchanged, and polling on the console and driven launch paths.

Real jobs run the demo engine's 'live' action (background path) or a small
engine written here (console and driven paths, gated by a file the test
writes). Every wait is on a condition (qtbot.waitUntil), never a fixed sleep.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QItemSelectionModel, QSettings, Qt
from PySide6.QtGui import QColor, QImage, QPalette

from lithocloud.core import create_project, load_params, write_provenance
from lithocloud.core.runs import finish_run, write_run_manifest
from lithocloud.ui import settings
from lithocloud.ui.job_runner import JobRequest
from lithocloud.ui.live_results import (
    BEING_WRITTEN_TEXT,
    INCOMPLETE_SUFFIX,
    NOT_FINISHED_TEXT,
    NOT_REGISTERED_YET,
    NO_RESULT_YET,
    RUNNING_SUFFIX,
    in_progress_text,
    not_finished_text,
)
from lithocloud.ui.main_window import MainWindow

TIMEOUT_MS = 60_000
REPO_ROOT = Path(__file__).resolve().parents[1]
_ROLE = Qt.ItemDataRole.UserRole


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Never the registry: the window's settings in a temporary INI."""
    ini = str(tmp_path / "lithocloud.ini")
    monkeypatch.setattr(settings, "_store", lambda: QSettings(ini, QSettings.Format.IniFormat))
    monkeypatch.setattr(settings, "_legacy_store", lambda: QSettings(ini + ".old", QSettings.Format.IniFormat))


def kill_leftover(window: MainWindow) -> None:
    job = window.runner.current
    pid = job.pid() if job is not None and not job.done else None
    if pid:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def make_window(qtbot, tmp_path: Path, *, engines_root: Path = REPO_ROOT, before=None) -> MainWindow:
    workspace = tmp_path / "project"
    project = create_project("Site", workspace)
    if before is not None:
        before(workspace)
    window = MainWindow(project, engines_root=engines_root, dev=True)
    qtbot.addWidget(window)
    window.resize(1280, 800)
    return window


@pytest.fixture()
def window(qtbot, tmp_path: Path):
    win = make_window(qtbot, tmp_path)
    yield win
    kill_leftover(win)


def demo(window: MainWindow):
    return next(engine for engine in window.engines if engine.id == "demo")


def registered_run(workspace: Path, name: str, created: str, *, key: str = "stats") -> Path:
    folder = workspace / "runs" / name
    folder.mkdir(parents=True)
    write_run_manifest(folder, engine="demo", engine_version="0.1.0", action="run", started=created)
    (folder / "stats.csv").write_text("n,square\n1,1\n", encoding="utf-8")
    write_provenance(folder, key=key, type="table", files=["stats.csv"], engine="demo", engine_version="0.1.0",
                     action="run", created=created)
    finish_run(folder, 0)
    return folder


def png(path: Path, color: str, size=(64, 40)) -> None:
    image = QImage(size[0], size[1], QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    assert image.save(str(path), "PNG")


def rows(window: MainWindow) -> list[str]:
    tree = window.tree.tree_widget()
    return [tree.topLevelItem(index).text(0) for index in range(tree.topLevelItemCount())]


def children(item) -> list[str]:
    out = []
    for index in range(item.childCount()):
        child = item.child(index)
        out.append(child.text(0))
        out.extend("  " + text for text in children(child))
    return out


def live_job(window: MainWindow, name: str = "2026-11-27_1200_demo_live"):
    """A run folder of the demo's 'live' action with no process: the test
    writes the engine's files and drives the poller's readings itself."""
    folder = window.project.workspace_path / "runs" / name
    folder.mkdir(parents=True)
    write_run_manifest(folder, engine="demo", engine_version="0.1.0", action="live",
                       started="2026-11-27T17:00:00Z")
    engine = demo(window)
    return SimpleNamespace(run_dir=folder, request=SimpleNamespace(engine=engine, action=engine.action("live"),
                                                                   params={}))


def publish(folder: Path, mapping: dict) -> None:
    (folder / "outputs.live.json").write_text(json.dumps(mapping), encoding="utf-8")


def submit_live(window: MainWindow, **over) -> None:
    engine = demo(window)
    params = {**load_params(REPO_ROOT / "engines" / "_demo" / "params_live.json").defaults(), **over}
    window.runner.submit(JobRequest(engine, engine.action("live"), params=params))


def inputs_spy(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> list:
    """Every artifact id the engine panel is ever offered as an input."""
    offered: list = []
    real = window.engine_panel.set_artifacts

    def spy(artifacts):
        offered.extend(artifact.artifact_id for artifact in artifacts)
        return real(artifacts)

    monkeypatch.setattr(window.engine_panel, "set_artifacts", spy)
    return offered


# --------------------------------------------------------------------------- #
# The list
# --------------------------------------------------------------------------- #


def test_the_running_run_is_the_first_row_and_its_results_appear(qtbot, tmp_path, monkeypatch) -> None:
    win = make_window(qtbot, tmp_path, before=lambda ws: registered_run(ws, "2026-11-27_0900_demo_run",
                                                                       "2026-11-20T14:00:00Z"))
    offered = inputs_spy(win, monkeypatch)
    finished: list = []
    win.runner.job_finished.connect(lambda *args: finished.append(args))
    first_seen: dict = {}

    def running_first() -> bool:
        if rows(win) and rows(win)[0].endswith(RUNNING_SUFFIX) and "children" not in first_seen:
            first_seen.update(rows=rows(win), children=children(win.tree.tree_widget().topLevelItem(0)))
        return "children" in first_seen

    try:
        submit_live(win, pause_s=1.5)
        qtbot.waitUntil(running_first, timeout=TIMEOUT_MS)
        name = first_seen["rows"][0][: -len(RUNNING_SUFFIX)]
        assert first_seen["rows"] == [name + RUNNING_SUFFIX, "2026-11-27_0900_demo_run"]
        assert first_seen["children"] == [NO_RESULT_YET]                 # from the moment the job starts
        top = win.tree.tree_widget().topLevelItem(0)
        qtbot.waitUntil(lambda: "  Live figure" in children(top), timeout=TIMEOUT_MS)
        assert children(top)[:2] == ["Key results", "  Live figure"]
        figure = win.tree.item_for(name + "__figure")
        assert figure.toolTip(0).splitlines()[0] == NOT_REGISTERED_YET
        win.tree.refresh_requested.emit()                                # Refresh while it runs: still live
        assert rows(win)[0] == name + RUNNING_SUFFIX
        qtbot.waitUntil(lambda: "  Live table" in children(win.tree.tree_widget().topLevelItem(0)),
                        timeout=TIMEOUT_MS)
        assert children(win.tree.tree_widget().topLevelItem(0)) == [
            "Key results", "  Live figure", "Other results", "  Live table"]
        assert not any(item.startswith(name) for item in offered)        # never an input while it runs
        qtbot.waitUntil(lambda: bool(finished), timeout=TIMEOUT_MS)
        assert finished[0][2] is True
        assert rows(win)[0] == name                                      # '· running' gone
        assert {a.artifact_id for a in win.tree.artifacts()} >= {name + "__figure", name + "__table"}
        assert win.tree.live_runs() == [] and not win.live.active
    finally:
        kill_leftover(win)


def test_an_update_keeps_expansion_selection_and_scroll(qtbot, tmp_path) -> None:
    def many(workspace: Path) -> None:
        for index in range(80):
            registered_run(workspace, "2026-11-2{0}_08{1:02d}_demo_run".format(index // 60, index % 60),
                           "2026-11-2{0}T13:{1:02d}:00Z".format(index // 60, index % 60))

    win = make_window(qtbot, tmp_path, before=many)
    win.show()
    qtbot.waitUntil(lambda: win.tree.tree_widget().isVisible(), timeout=TIMEOUT_MS)
    tree = win.tree.tree_widget()
    # the operator opens a run far down, selects its result, scrolls - then
    # the job starts: its rows come in ABOVE what the operator is looking at
    target = win.tree.run_item("2026-11-20_0820_demo_run")
    target.setExpanded(True)
    result = win.tree.item_for("2026-11-20_0820_demo_run__stats")
    tree.setCurrentItem(result)
    assert tree.verticalScrollBar().maximum() > 4
    tree.verticalScrollBar().setValue(tree.verticalScrollBar().maximum() // 2)
    assert tree.verticalScrollBar().value() > 0

    def top_row() -> tuple:
        """The row at the top of the view and where its top edge sits."""
        item = tree.itemAt(0, 0)
        run = item
        while run.parent() is not None:
            run = run.parent()
        return run.data(0, _ROLE + 1), item.text(0), tree.visualItemRect(item).top()

    seen = top_row()
    job = live_job(win)
    win.live.start(job)
    name = job.run_dir.name
    assert rows(win)[0] == name + RUNNING_SUFFIX
    expanded = {tree.topLevelItem(i).data(0, _ROLE + 1): tree.topLevelItem(i).isExpanded()
                for i in range(tree.topLevelItemCount())}

    def unchanged() -> None:
        assert tree.currentItem() is not None and tree.currentItem().data(0, _ROLE).artifact_id == \
            "2026-11-20_0820_demo_run__stats"
        assert top_row() == seen                                         # the content did not move
        assert {tree.topLevelItem(i).data(0, _ROLE + 1): tree.topLevelItem(i).isExpanded()
                for i in range(tree.topLevelItemCount())} == expanded

    unchanged()                                                          # the running run came in above
    png(job.run_dir / "figure.png", "red")
    publish(job.run_dir, {"figure": ["figure.png"]})
    win.live.poll_now()
    win.live.poll_now()                                                  # a new result appears
    assert children(win.tree.run_item(name)) == ["Key results", "  Live figure"]
    unchanged()
    (job.run_dir / "table.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    publish(job.run_dir, {"figure": ["figure.png"], "table": ["table.csv"]})
    win.live.poll_now()
    win.live.poll_now()
    assert children(win.tree.run_item(name)) == ["Key results", "  Live figure", "Other results", "  Live table"]
    unchanged()
    # nothing is redrawn when nothing changed: a row keeps a mark set on it
    figure_item = win.tree.item_for(name + "__figure")
    figure_item.setData(0, _ROLE + 9, "mark")
    win.live.poll_now()
    assert win.tree.item_for(name + "__figure").data(0, _ROLE + 9) == "mark"
    # the same results with a changed file: updated in place, the mark stays
    png(job.run_dir / "figure.png", "blue", size=(64, 41))
    win.live.poll_now()
    win.live.poll_now()
    assert win.tree.item_for(name + "__figure").data(0, _ROLE + 9) == "mark"
    unchanged()
    win.live.shutdown()


def test_a_selected_live_result_stays_selected_when_another_appears(qtbot, window) -> None:
    job = live_job(window)
    name = job.run_dir.name
    window.live.start(job)
    png(job.run_dir / "figure.png", "red")
    publish(job.run_dir, {"figure": ["figure.png"]})
    window.live.poll_now()
    window.live.poll_now()
    tree = window.tree.tree_widget()
    tree.setCurrentItem(window.tree.item_for(name + "__figure"))
    (job.run_dir / "table.csv").write_text("a\n1\n", encoding="utf-8")
    publish(job.run_dir, {"figure": ["figure.png"], "table": ["table.csv"]})
    window.live.poll_now()
    window.live.poll_now()                                               # the run's rows are laid out again
    assert children(window.tree.run_item(name)) == ["Key results", "  Live figure", "Other results", "  Live table"]
    assert tree.currentItem().data(0, _ROLE).artifact_id == name + "__figure"
    window.live.shutdown()


def test_a_closed_running_run_stays_closed(qtbot, window) -> None:
    job = live_job(window)
    window.live.start(job)
    item = window.tree.run_item(job.run_dir.name)
    assert item.isExpanded()                                             # opened when it first appears
    item.setExpanded(False)
    png(job.run_dir / "figure.png", "red")
    publish(job.run_dir, {"figure": ["figure.png"]})
    window.live.poll_now()
    window.live.poll_now()
    assert not window.tree.run_item(job.run_dir.name).isExpanded()       # an update never opens it
    window.live.shutdown()


def test_the_first_reading_leaves_every_other_row_alone(qtbot, tmp_path) -> None:
    win = make_window(qtbot, tmp_path, before=lambda workspace: registered_run(
        workspace, "2026-11-20_0800_demo_run", "2026-11-20T08:00:00Z"))
    tree = win.tree.tree_widget()
    heading = win.tree.run_item("2026-11-20_0800_demo_run").child(0)
    assert heading.text(0) == "Key results" and heading.isExpanded()
    heading.setExpanded(False)                                           # the operator closes a heading
    tree.setCurrentItem(heading)
    job = live_job(win)
    win.live.start(job)                                                  # the running run comes in on top
    assert rows(win) == [job.run_dir.name + RUNNING_SUFFIX, "2026-11-20_0800_demo_run"]
    assert win.tree.run_item("2026-11-20_0800_demo_run").child(0) is heading    # the same row, untouched
    assert not heading.isExpanded() and tree.currentItem() is heading
    win.live.shutdown()


def test_a_heading_closed_in_the_running_run_stays_closed(qtbot, window) -> None:
    job = live_job(window)
    name = job.run_dir.name
    window.live.start(job)
    png(job.run_dir / "figure.png", "red")
    publish(job.run_dir, {"figure": ["figure.png"]})
    window.live.poll_now()
    window.live.poll_now()
    key_heading = window.tree.run_item(name).child(0)
    assert key_heading.text(0) == "Key results"
    key_heading.setExpanded(False)
    window.tree.tree_widget().setCurrentItem(key_heading)
    (job.run_dir / "table.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    publish(job.run_dir, {"figure": ["figure.png"], "table": ["table.csv"]})
    window.live.poll_now()
    window.live.poll_now()                                               # a new result: its rows laid out again
    run = window.tree.run_item(name)
    assert [run.child(i).text(0) for i in range(run.childCount())] == ["Key results", "Other results"]
    assert not run.child(0).isExpanded() and run.child(1).isExpanded()
    current = window.tree.tree_widget().currentItem()
    assert current is not None and current.text(0) == "Key results" and current.parent() is run
    window.live.shutdown()


def test_the_fixed_texts_are_the_spec_words() -> None:
    """Spec 1.9, word for word (the other tests use the constants)."""
    assert RUNNING_SUFFIX == "  ·  running" and INCOMPLETE_SUFFIX == "  ·  incomplete"
    assert NO_RESULT_YET == "no result yet"
    assert NOT_REGISTERED_YET == "run in progress — not registered yet"
    assert re.fullmatch(r"Run in progress — this result can still change\. Updated \d\d:\d\d:\d\d\.",
                        in_progress_text(1_800_000_000.0))
    assert BEING_WRITTEN_TEXT == "being written — it opens when the engine has finished writing it"
    for ending in ("failed", "cancelled", "interrupted"):
        assert not_finished_text(ending) == (
            "This run did not finish ({0}). The result is incomplete and is not registered: "
            "it cannot be used as an input.".format(ending))


# --------------------------------------------------------------------------- #
# The Results tab
# --------------------------------------------------------------------------- #


def test_the_results_tab_opens_a_live_result_and_follows_it(qtbot, window) -> None:
    job = live_job(window)
    name = job.run_dir.name
    window.live.start(job)
    png(job.run_dir / "figure.png", "red")
    publish(job.run_dir, {"figure": ["figure.png"]})
    window.live.poll_now()
    window.live.poll_now()
    window.tree.artifact_activated.emit(window.tree.item_for(name + "__figure").data(0, _ROLE))
    view = window.results_view
    assert window.center_tabs.currentWidget() is view
    assert view.title_text() == "Live figure"
    assert re.fullmatch(r"Run in progress — this result can still change\. Updated \d\d:\d\d:\d\d\.",
                        view.live_text()), view.live_text()
    figure = view.file_viewer
    qtbot.waitUntil(lambda: figure.kind() == "figure" and figure.viewer("figure").state() == "ready",
                    timeout=TIMEOUT_MS)
    # the result gains a file: the list grows, the file shown stays selected
    png(job.run_dir / "second.png", "green")
    publish(job.run_dir, {"figure": ["figure.png", "second.png"]})
    window.live.poll_now()
    window.live.poll_now()
    assert view.file_names() == ["figure.png", "second.png"]
    assert view.current_file() == (job.run_dir / "figure.png").resolve()
    # zoom in, then the engine draws the figure again at the same size
    viewer = figure.viewer("figure")
    viewer.view.zoom_by(2)
    zoom = viewer.view.scale_factor()
    png(job.run_dir / "figure.png", "blue")
    window.live.poll_now()                                               # changing: not read
    assert view.file_state_text() == BEING_WRITTEN_TEXT
    window.live.poll_now()                                               # stable again: read again
    assert view.file_state_text() == ""
    qtbot.waitUntil(lambda: viewer.state() == "ready"
                    and viewer.view.scene().items()[0].pixmap().toImage().pixelColor(0, 0) == QColor("blue"),
                    timeout=TIMEOUT_MS)
    assert viewer.view.scale_factor() == pytest.approx(zoom) and not viewer.view.fit_mode()
    window.live.shutdown()


def test_the_file_shown_stays_selected_when_files_come_in_before_it(qtbot, window) -> None:
    job = live_job(window)
    name = job.run_dir.name
    window.live.start(job)
    png(job.run_dir / "a.png", "red")
    png(job.run_dir / "b.png", "green")
    publish(job.run_dir, {"figure": ["a.png", "b.png"]})
    window.live.poll_now()
    window.live.poll_now()
    window.tree.artifact_activated.emit(window.tree.item_for(name + "__figure").data(0, _ROLE))
    view = window.results_view
    view.select_file(1)                                                  # the operator looks at b.png
    assert view.current_file() == (job.run_dir / "b.png").resolve()
    png(job.run_dir / "new.png", "blue")
    publish(job.run_dir, {"figure": ["new.png", "a.png", "b.png"]})
    window.live.poll_now()
    window.live.poll_now()
    assert view.file_names() == ["new.png", "a.png", "b.png"]
    assert view.current_file() == (job.run_dir / "b.png").resolve()     # by the file, not by its row
    qtbot.waitUntil(lambda: not view.file_viewer.is_busy(), timeout=TIMEOUT_MS)
    window.live.shutdown()


def test_a_file_selected_while_it_is_written_opens_once_stable(qtbot, window) -> None:
    job = live_job(window)
    window.live.start(job)
    for name in ("one.png", "two.png"):
        png(job.run_dir / name, "red")
    publish(job.run_dir, {"figure": ["one.png", "two.png"]})
    window.live.poll_now()
    window.live.poll_now()
    window.open_result(window.tree.item_for(job.run_dir.name + "__figure").data(0, _ROLE))
    view = window.results_view
    png(job.run_dir / "two.png", "blue", size=(80, 40))
    window.live.poll_now()                                               # two.png is being written
    view.select_file(1)
    assert view.file_state_text() == BEING_WRITTEN_TEXT and view.file_viewer.kind() == "none"
    window.live.poll_now()
    qtbot.waitUntil(lambda: view.file_viewer.kind() == "figure"
                    and view.file_viewer.viewer("figure").state() == "ready", timeout=TIMEOUT_MS)
    assert view.file_state_text() == ""
    window.live.shutdown()


# --------------------------------------------------------------------------- #
# The two endings
# --------------------------------------------------------------------------- #


def run_until_figure(qtbot, win: MainWindow, **over) -> tuple[str, list]:
    finished: list = []
    win.runner.job_finished.connect(lambda *args: finished.append(args))
    submit_live(win, **over)
    qtbot.waitUntil(lambda: bool(win.tree.live_runs()) and win.tree.live_runs()[0].result("figure") is not None,
                    timeout=TIMEOUT_MS)
    name = win.tree.live_runs()[0].run_name
    win.open_result(win.tree.item_for(name + "__figure").data(0, _ROLE))
    assert win.results_view.live_text().startswith("Run in progress")
    return name, finished


def test_exit_code_zero_registers_and_the_open_result_stays_open(qtbot, window) -> None:
    name, finished = run_until_figure(qtbot, window, pause_s=1.5)
    qtbot.waitUntil(lambda: bool(finished), timeout=TIMEOUT_MS)
    assert finished[0][2] is True
    view = window.results_view
    entry = view.entry()
    assert entry.artifact.artifact_id == name + "__figure"              # the same id, now registered
    assert entry.artifact.provenance_path is not None and view.live() is None
    assert view.live_text() == ""
    assert rows(window)[0] == name


@pytest.mark.parametrize("ending", ["failed", "cancelled"])
def test_a_run_that_does_not_finish_is_listed_incomplete_and_never_an_input(qtbot, window, monkeypatch,
                                                                            ending) -> None:
    offered = inputs_spy(window, monkeypatch)
    name, finished = run_until_figure(qtbot, window, pause_s=1.5, end="fail" if ending == "failed" else "ok")
    if ending == "cancelled":
        window.runner.cancel_current()
    qtbot.waitUntil(lambda: bool(finished), timeout=TIMEOUT_MS)
    assert finished[0][2] is False
    text = NOT_FINISHED_TEXT.format(ending)
    row = window.tree.run_item(name)
    assert row.text(0) == name + INCOMPLETE_SUFFIX
    assert row.toolTip(0).splitlines()[0] == text
    figure = window.tree.item_for(name + "__figure")
    assert figure.toolTip(0).splitlines()[0] == text
    grey = window.tree.palette().color(QPalette.ColorRole.PlaceholderText)
    assert figure.foreground(0).color() == grey                          # the list's 'missing' grey
    assert window.results_view.live_text() == text                       # the open result says so
    assert not any(item.startswith(name) for item in offered)
    assert not any(a.artifact_id.startswith(name) for a in window.tree.artifacts())


def test_a_fresh_window_finds_the_incomplete_runs_again(qtbot, tmp_path) -> None:
    def runs(workspace: Path) -> None:
        registered_run(workspace, "2026-11-27_0900_demo_run", "2026-11-27T14:00:00Z")
        registered_run(workspace, "2026-11-27_1100_demo_run", "2026-11-27T16:00:00Z")
        for name, started, cancelled in (("2026-11-27_1000_demo_live", "2026-11-27T15:00:00Z", False),
                                         ("2026-11-27_1030_demo_live", "2026-11-27T15:30:00Z", True)):
            folder = workspace / "runs" / name
            folder.mkdir(parents=True)
            write_run_manifest(folder, engine="demo", engine_version="0.1.0", action="live", started=started)
            png(folder / "figure.png", "red")
            publish(folder, {"figure": ["figure.png"]})
            if cancelled:
                finish_run(folder, -2, cancelled=True)

    win = make_window(qtbot, tmp_path, before=runs)
    assert rows(win) == ["2026-11-27_1100_demo_run",                     # by time among the others
                         "2026-11-27_1030_demo_live" + INCOMPLETE_SUFFIX,
                         "2026-11-27_1000_demo_live" + INCOMPLETE_SUFFIX,
                         "2026-11-27_0900_demo_run"]
    assert win.tree.run_item("2026-11-27_1000_demo_live").toolTip(0).splitlines()[0] == \
        NOT_FINISHED_TEXT.format("interrupted")
    assert win.tree.run_item("2026-11-27_1030_demo_live").toolTip(0).splitlines()[0] == \
        NOT_FINISHED_TEXT.format("cancelled")
    win.open_result(win.tree.item_for("2026-11-27_1000_demo_live__figure").data(0, _ROLE))
    assert win.results_view.live_text() == NOT_FINISHED_TEXT.format("interrupted")
    assert not (tmp_path / "project" / "runs" / "2026-11-27_1000_demo_live" / "_DONE.json").exists()


# --------------------------------------------------------------------------- #
# An action without the block; the launch paths
# --------------------------------------------------------------------------- #


def test_an_action_without_the_block_starts_nothing(qtbot, window) -> None:
    engine = demo(window)
    params = {**load_params(REPO_ROOT / "engines" / "_demo" / "params_run.json").defaults(),
              "seconds": 0.5, "steps": 2}
    finished: list = []
    seen: list = []
    window.runner.job_finished.connect(lambda *args: finished.append(args))
    window.runner.job_started.connect(lambda job: seen.append(window.live.active))
    window.runner.submit(JobRequest(engine, engine.action("run"), params=params))
    qtbot.waitUntil(lambda: bool(seen), timeout=TIMEOUT_MS)
    assert seen == [False] and not any(row.endswith(RUNNING_SUFFIX) for row in rows(window))
    qtbot.waitUntil(lambda: bool(finished), timeout=TIMEOUT_MS)
    assert finished[0][2] is True and window.tree.live_runs() == []
    assert rows(window) == [window.tree.artifacts()[0].run_dir.name]


FAKE_ENGINE = """
id: livefake
name: Live fake
version: 1.0.0
actions:
  - id: console
    label: Console
    interactive: true
    outputs:
      - {key: figure, type: figure}
    live_outputs: {file: outputs.live.json, poll_ms: 1000}
  - id: driven
    label: Driven
    interactive: true
    prompts: prompts.json
    outputs:
      - {key: figure, type: figure}
    live_outputs: {file: outputs.live.json, poll_ms: 1000}
run:
  command: "{python} live_fake.py {action} --out {run_dir}"
  cwd: .
"""
FAKE_SCRIPT = """
import json, os, sys, time
from pathlib import Path
out = Path(sys.argv[sys.argv.index("--out") + 1])
(out / "figure.png").write_bytes(b"not read here")
(out / "outputs.live.json.tmp").write_text(json.dumps({"figure": ["figure.png"]}), encoding="utf-8")
os.replace(out / "outputs.live.json.tmp", out / "outputs.live.json")
deadline = time.time() + 60
while not (out / "go.txt").exists() and time.time() < deadline:
    time.sleep(0.05)
(out / "outputs.json").write_text(json.dumps({"figure": ["figure.png"]}), encoding="utf-8")
"""


@pytest.mark.parametrize("path", ["console", "driven"])
def test_polling_runs_on_the_console_and_the_driven_paths(qtbot, tmp_path, monkeypatch, path) -> None:
    root = tmp_path / "root"
    folder = root / "engines" / "livefake"
    folder.mkdir(parents=True)
    (folder / "engine.yaml").write_text(FAKE_ENGINE, encoding="utf-8")
    (folder / "live_fake.py").write_text(FAKE_SCRIPT, encoding="utf-8")
    (folder / "prompts.json").write_text(json.dumps({"schema": 1, "prompts": []}), encoding="utf-8")
    real_popen = subprocess.Popen

    def hidden(args, *rest, **kwargs):                                   # the console path, without a window
        if kwargs.get("creationflags", 0) & getattr(subprocess, "CREATE_NEW_CONSOLE", 0):
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        return real_popen(args, *rest, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", hidden)
    win = make_window(qtbot, tmp_path, engines_root=root)
    engine = next(item for item in win.engines if item.id == "livefake")
    finished: list = []
    win.runner.job_finished.connect(lambda *args: finished.append(args))
    try:
        win.runner.submit(JobRequest(engine, engine.action(path)))
        qtbot.waitUntil(lambda: win.runner.current is not None and win.live.active, timeout=TIMEOUT_MS)
        job = win.runner.current
        assert job.driven is (path == "driven")
        assert win.live.interval == 1000
        name = job.run_dir.name
        qtbot.waitUntil(lambda: win.tree.item_for(name + "__figure") is not None, timeout=TIMEOUT_MS)
        assert rows(win)[0] == name + RUNNING_SUFFIX
        (job.run_dir / "go.txt").write_text("go", encoding="utf-8")
        qtbot.waitUntil(lambda: bool(finished), timeout=TIMEOUT_MS)
        assert finished[0][2] is True and not win.live.active
        assert rows(win) == [name] and win.tree.artifacts()[0].artifact_id == name + "__figure"
    finally:
        kill_leftover(win)
