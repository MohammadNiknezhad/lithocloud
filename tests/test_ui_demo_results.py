"""The _demo engine's 'results' action (amendment A9, 2026-11-24): the real
engine, run as a subprocess the way the shell runs it, writes one of every
kind of file the Results view handles, plus an optional output it never
writes. Every viewer path is then exercised on its files.
"""

from __future__ import annotations

import builtins
import io
import os
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtGui import QImage

from lithocloud.core import load_manifest, load_params, result_entry, scan_project
from lithocloud.ui import settings
from lithocloud.ui.artifact_tree import KEY_RESULTS, OTHER_RESULTS, ArtifactTree
from lithocloud.ui.job_runner import JobRequest, JobRunner
from lithocloud.ui.results_view import ResultsView

TIMEOUT_MS = 30_000


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch, tmp_path: Path):
    """Never the registry: both settings stores are throwaway INI files."""
    new_ini = str(tmp_path / "lithocloud.ini")
    legacy_ini = str(tmp_path / "legacy.ini")
    monkeypatch.setattr(settings, "_store", lambda: QSettings(new_ini, QSettings.Format.IniFormat))
    monkeypatch.setattr(
        settings, "_legacy_store", lambda: QSettings(legacy_ini, QSettings.Format.IniFormat)
    )


@pytest.fixture()
def demo(repo_root: Path):
    return load_manifest(repo_root / "engines" / "_demo")


@pytest.fixture()
def finished(qtbot, tmp_path: Path, demo, repo_root: Path):
    """One finished run of the demo's 'results' action: (workspace, log lines)."""
    params = load_params(repo_root / "engines" / "_demo" / "params_run.json").defaults()
    workspace = tmp_path / "ws"
    runner = JobRunner(workspace)
    lines: list[str] = []
    done: list[bool] = []
    runner.job_log.connect(lines.append)
    runner.job_finished.connect(lambda job, code, ok: done.append(ok))
    runner.submit(JobRequest(engine=demo, action=demo.action("results"), params=params))
    qtbot.waitUntil(lambda: bool(done), timeout=TIMEOUT_MS)
    assert done == [True], "\n".join(lines)
    return workspace, lines


def artifact(workspace: Path, key: str):
    return next(a for a in scan_project(workspace) if a.artifact_id.endswith("__" + key))


def test_the_manifest_names_and_explains_the_results(demo) -> None:
    action = demo.action("results")
    assert [o.key for o in action.outputs] == ["figures", "table", "record", "cloud", "model", "extra"]
    assert [o.key for o in action.outputs if o.first] == ["figures", "table"]
    assert all(o.caption for o in action.outputs[:4])
    assert action.output("model").label is None and action.output("model").caption is None
    assert action.output("extra").optional
    assert demo.action("run").output("stats").label == "Statistics table"
    assert [a.id for a in demo.actions][:3] == ["run", "ask", "results"]   # 'progress' follows (A8)


def test_the_run_registers_five_results_and_no_warning(finished) -> None:
    workspace, lines = finished
    keys = sorted(a.artifact_id.rsplit("__", 1)[1] for a in scan_project(workspace))
    assert keys == ["cloud", "figures", "model", "record", "table"]
    assert [line for line in lines if line.startswith("WARNING")] == []    # 'extra' is optional
    assert any("finished OK, 5 artifact(s) registered" in line for line in lines)


def test_the_figures_are_real_pngs(finished) -> None:
    workspace, _lines = finished
    sizes = [(QImage(str(p)).width(), QImage(str(p)).height()) for p in artifact(workspace, "figures").paths]
    assert sizes == [(480, 320), (320, 200)]


def test_the_list_shows_labels_and_key_results(qtbot, finished, demo) -> None:
    workspace, _lines = finished
    tree = ArtifactTree()
    qtbot.addWidget(tree)
    tree.set_engines([demo])
    tree.set_artifacts(scan_project(workspace))
    run = tree.tree_widget().topLevelItem(0)
    texts = lambda item: [item.child(i).text(0) for i in range(item.childCount())]  # noqa: E731
    assert texts(run) == [KEY_RESULTS, OTHER_RESULTS]
    assert texts(run.child(0)) == ["Sample figures", "Sample tables"]
    assert texts(run.child(1)) == ["Sample record", "Sample cloud", "model"]


@pytest.fixture()
def view(qtbot) -> ResultsView:
    widget = ResultsView()
    qtbot.addWidget(widget)
    widget.resize(900, 600)
    widget.show()
    return widget


def open_entry(qtbot, view: ResultsView, demo, workspace: Path, key: str) -> None:
    with qtbot.waitSignal(view.file_viewer.loaded, timeout=TIMEOUT_MS):
        view.show_entry(result_entry(artifact(workspace, key), [demo]))


def select(qtbot, view: ResultsView, row: int) -> None:
    with qtbot.waitSignal(view.file_viewer.loaded, timeout=TIMEOUT_MS):
        view.select_file(row)


def test_every_viewer_path_on_the_demo_files(qtbot, finished, demo, view: ResultsView) -> None:
    workspace, _lines = finished

    open_entry(qtbot, view, demo, workspace, "figures")
    assert view.title_text() == "Sample figures" and view.caption_text()
    assert view.file_names() == ["figures/bars.png", "figures/gradient.png"]
    assert view.file_viewer.kind() == "figure"

    open_entry(qtbot, view, demo, workspace, "table")
    table = view.file_viewer.viewer("table")
    assert table.header_labels() == ["row", "value", "label"]
    assert table.shown_rows()[3] == ["3", "9", "bar 3, odd"]
    select(qtbot, view, 1)
    assert table.status_text().startswith("showing 5,000 of 6,000 rows")
    assert table.table_data().delimiter == "\t"
    select(qtbot, view, 2)
    assert table.message_text() == "empty table"

    open_entry(qtbot, view, demo, workspace, "record")
    record = view.file_viewer.viewer("record")
    root = record.tree.invisibleRootItem()
    rows = {root.child(i).text(0): root.child(i).text(1) for i in range(root.childCount())}
    assert rows["ratio"] == "1.10" and rows["ok"] == "true" and rows["missing"] == "null"
    select(qtbot, view, 1)
    lines = [record.tree.topLevelItem(i).text(1) for i in range(record.tree.topLevelItemCount())]
    assert lines[2].startswith("not valid JSON: ")
    select(qtbot, view, 2)
    assert view.file_viewer.kind() == "text"

    opened: list[str] = []

    def spy(real):
        def wrapper(*args, **kwargs):
            opened.append(str(args[0]))
            return real(*args, **kwargs)
        return wrapper

    with pytest.MonkeyPatch.context() as patcher:   # the usual ways of reading a file
        import numpy
        for owner, name in ((builtins, "open"), (io, "open"), (os, "open"),
                            (Path, "open"), (Path, "read_bytes"), (Path, "read_text"),
                            (numpy, "loadtxt"), (numpy, "genfromtxt"), (numpy, "fromfile"),
                            (numpy, "load"), (numpy, "memmap")):
            patcher.setattr(owner, name, spy(getattr(owner, name)))
        open_entry(qtbot, view, demo, workspace, "cloud")
    assert not [p for p in opened if p.endswith("points.xyz")], opened
    assert view.file_viewer.kind() == "pointcloud"
    assert view.caption_text() == "Never loaded into the studio; open it in CloudCompare."

    open_entry(qtbot, view, demo, workspace, "model")
    assert view.file_viewer.kind() == "other"
    assert view.title_text() == "model" and view.caption_text() == ""
