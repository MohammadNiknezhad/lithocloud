"""The result list grouped by run, the Results view, and the main window's
double-click (amendment A9, 2026-11-24).

Runs are written into a tmp workspace with the core library, exactly as the
job runner registers them. Nothing reaches the registry: both settings stores
are INI files for every test.
"""

from __future__ import annotations

import builtins
import io
import json
import os
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPointF, QSettings, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest

from conftest import write_manifest
from lithocloud.core import (
    create_project,
    finish_run,
    load_manifest,
    result_entry,
    scan_project,
    write_provenance,
    write_run_manifest,
)
from lithocloud.ui import artifact_tree, file_actions, settings
from lithocloud.ui.artifact_tree import (
    CLOUDCOMPARE_FAILED,
    KEY_RESULTS,
    MISSING_FILE,
    OTHER_RESULTS,
    ArtifactTree,
)
from lithocloud.ui.main_window import MainWindow
from lithocloud.ui.results_view import PLACEHOLDER_TEXT, ResultsView

TIMEOUT_MS = 15_000

LAB_YAML = """\
id: lab
name: Lab
version: "1.0"
actions:
  - id: survey
    label: Survey
    outputs:
      - {key: record, type: report, label: Survey record}
      - {key: figures, type: figure, label: Stereonets, caption: "Lower hemisphere, equal area.\\nOne panel per set.", first: true}
      - {key: table, type: table, label: Joint sets, caption: One row per set., first: true}
      - {key: cloud, type: pointcloud, label: Labelled cloud}
      - {key: plain, type: table}
  - id: tidy
    label: Tidy
    outputs:
      - {key: log, type: report}
      - {key: summary, type: table, label: Summary}
run:
  command: "{python} x.py {action} {run_dir}"
"""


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
def root(tmp_path: Path) -> Path:
    write_manifest(tmp_path / "root" / "engines" / "lab", LAB_YAML)
    return tmp_path / "root"


@pytest.fixture()
def engines(root: Path):
    return [load_manifest(root / "engines" / "lab")]


def png(path: Path, color: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image = QImage(60, 40, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    assert image.save(str(path))


def text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def make_run(workspace: Path, name: str, created: str, action: str = "survey",
             keys: tuple[str, ...] = ("record", "figures", "table", "cloud", "plain")) -> Path:
    """A finished run of the lab engine with the given outputs registered."""
    run_dir = workspace / "runs" / name
    run_dir.mkdir(parents=True)
    write_run_manifest(run_dir, engine="lab", engine_version="1.0", action=action)
    files = {
        "record": ("report", ["record.json"]),
        "figures": ("figure", ["figures/panels.png", "figures/planes.png"]),
        "table": ("table", ["sets.csv"]),
        "cloud": ("pointcloud", ["cloud.xyz"]),
        "plain": ("table", ["plain.csv"]),
        "log": ("report", ["log.txt"]),
        "summary": ("table", ["summary.csv"]),
        "retired": ("table", ["retired.csv"]),
    }
    for key in keys:
        kind, names = files[key]
        for rel in names:
            target = run_dir / rel
            if rel.endswith(".png"):
                png(target, "darkred" if "panels" in rel else "navy")
            elif rel.endswith(".json"):
                text(target, json.dumps({"run": name, "ok": True}))
            elif rel.endswith(".xyz"):
                text(target, "1 2 3\n")
            else:
                text(target, "a,b\n1,2\n")
        write_provenance(run_dir, key=key, type=kind, files=names, engine="lab",
                         engine_version="1.0", action=action, created=created)
    finish_run(run_dir, 0)
    return run_dir


def double_click(widget, item) -> None:
    """Double-click a row by sending the mouse events themselves: the first
    QTest.mouseDClick of a process only presses (Qt detects a double click
    from an earlier press), and PySide6 ignores its pos= keyword."""
    viewport = widget.viewport()
    point = QPointF(widget.visualItemRect(item).center())
    left, none, keys = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier
    for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease,
                 QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick,
                 QEvent.Type.MouseButtonRelease):
        buttons = none if kind == QEvent.Type.MouseButtonRelease else left
        QApplication.sendEvent(viewport, QMouseEvent(kind, point, viewport.mapToGlobal(point), left, buttons, keys))


def spy_on_reads(monkeypatch) -> list[str]:
    """Record the usual ways of reading a file (see test_ui_viewers)."""
    opened: list[str] = []

    def spy(real):
        def wrapper(*args, **kwargs):
            opened.append(str(args[0]))
            return real(*args, **kwargs)
        return wrapper

    monkeypatch.setattr(builtins, "open", spy(builtins.open))
    monkeypatch.setattr(io, "open", spy(io.open))
    monkeypatch.setattr(os, "open", spy(os.open))
    for name in ("open", "read_bytes", "read_text"):
        monkeypatch.setattr(Path, name, spy(getattr(Path, name)))
    import numpy
    for name in ("loadtxt", "genfromtxt", "fromfile", "load", "memmap"):
        monkeypatch.setattr(numpy, name, spy(getattr(numpy, name)))
    return opened


def run_item(tree: ArtifactTree, index: int):
    return tree.tree_widget().topLevelItem(index)


def child_texts(item) -> list[str]:
    return [item.child(i).text(0) for i in range(item.childCount())]


@pytest.fixture()
def workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    make_run(ws, "2026-11-20_0800_lab_survey", "2026-11-20T08:05:00Z")
    make_run(ws, "2026-11-24_0910_lab_survey", "2026-11-24T09:15:00Z")
    make_run(ws, "2026-11-22_1200_lab_tidy", "2026-11-22T12:01:00Z", action="tidy",
             keys=("log", "summary"))
    return ws


@pytest.fixture()
def tree(qtbot, engines, workspace: Path) -> ArtifactTree:
    widget = ArtifactTree()
    qtbot.addWidget(widget)
    widget.resize(320, 600)
    widget.set_engines(engines)
    widget.set_artifacts(scan_project(workspace))
    widget.show()
    return widget


# --------------------------------------------------------------------------- #
# The list
# --------------------------------------------------------------------------- #


def test_results_are_grouped_by_run_newest_first_with_the_newest_open(tree: ArtifactTree) -> None:
    widget = tree.tree_widget()
    assert [widget.topLevelItem(i).text(0) for i in range(widget.topLevelItemCount())] == [
        "2026-11-24_0910_lab_survey", "2026-11-22_1200_lab_tidy", "2026-11-20_0800_lab_survey",
    ]
    assert [widget.topLevelItem(i).isExpanded() for i in range(3)] == [True, False, False]


def test_key_results_come_first_under_a_heading_in_manifest_order(tree: ArtifactTree) -> None:
    newest = run_item(tree, 0)
    assert child_texts(newest) == [KEY_RESULTS, OTHER_RESULTS]
    key, other = newest.child(0), newest.child(1)
    assert child_texts(key) == ["Stereonets", "Joint sets"]
    assert child_texts(other) == ["Survey record", "Labelled cloud", "plain"]
    assert key.isExpanded() and other.isExpanded()
    assert not key.flags() & Qt.ItemFlag.ItemIsSelectable


def test_a_run_without_key_results_lists_its_results_directly(tree: ArtifactTree) -> None:
    assert child_texts(run_item(tree, 1)) == ["log", "Summary"]


def test_the_label_replaces_the_key_and_the_caption_heads_the_tooltip(tree: ArtifactTree) -> None:
    item = run_item(tree, 0).child(0).child(0)
    tip = item.toolTip(0).splitlines()
    assert item.text(0) == "Stereonets"
    assert tip[:3] == ["Lower hemisphere, equal area.", "One panel per set.", ""]
    assert "output: figures" in tip
    assert "2026-11-24_0910_lab_survey__figures" in tip
    assert "type: figure" in tip
    plain = run_item(tree, 0).child(1).child(2)
    assert plain.toolTip(0).splitlines()[0] == "output: plain"   # no caption, key still there


def test_labels_follow_the_engines_given_after_the_artifacts(qtbot, engines, workspace) -> None:
    widget = ArtifactTree()
    qtbot.addWidget(widget)
    widget.set_artifacts(scan_project(workspace))
    assert child_texts(run_item(widget, 0)) == ["cloud", "figures", "plain", "record", "table"]
    widget.set_engines(engines)
    assert child_texts(run_item(widget, 0)) == [KEY_RESULTS, OTHER_RESULTS]


def test_open_runs_and_the_selection_survive_a_refresh(tree: ArtifactTree, workspace: Path) -> None:
    widget = tree.tree_widget()
    run_item(tree, 0).setExpanded(False)                 # the operator closes the newest
    run_item(tree, 2).setExpanded(True)                  # and opens the oldest
    target = tree.item_for("2026-11-20_0800_lab_survey__table")
    widget.setCurrentItem(target)

    make_run(workspace, "2026-11-25_0700_lab_survey", "2026-11-25T07:10:00Z")   # a run finished
    tree.set_artifacts(scan_project(workspace))

    names = [widget.topLevelItem(i).text(0) for i in range(4)]
    assert names[0] == "2026-11-25_0700_lab_survey"
    assert [widget.topLevelItem(i).isExpanded() for i in range(4)] == [True, False, False, True]
    assert tree.selected_artifact().artifact_id == "2026-11-20_0800_lab_survey__table"


def test_a_run_closed_around_the_selection_stays_closed(qtbot, tree: ArtifactTree, workspace: Path) -> None:
    """Review BOUNDARIES-1: restoring the selection used to reopen the run."""
    widget = tree.tree_widget()
    newest = run_item(tree, 0)
    widget.setCurrentItem(tree.item_for("2026-11-24_0910_lab_survey__table"))
    newest.setExpanded(False)                            # the operator closes it
    assert widget.currentItem() is newest                # the run takes the selection
    assert tree.selected_artifact() is None
    opened: list = []
    tree.artifact_activated.connect(opened.append)
    widget.setFocus()
    QTest.keyClick(widget, Qt.Key.Key_Return)
    assert opened == []                                  # Enter opens no hidden result

    tree.set_artifacts(scan_project(workspace))          # a refresh, or a finished job
    assert not run_item(tree, 0).isExpanded()
    make_run(workspace, "2026-11-26_0700_lab_survey", "2026-11-26T07:10:00Z")
    tree.set_artifacts(scan_project(workspace))
    assert [run_item(tree, i).isExpanded() for i in range(2)] == [True, False]


def test_a_closed_heading_takes_the_selection_too(qtbot, tree: ArtifactTree) -> None:
    """Review REG-CORRECTNESS-9: closing 'Key results' left a hidden result
    current, and Enter opened it."""
    widget = tree.tree_widget()
    heading = run_item(tree, 0).child(0)
    widget.setCurrentItem(tree.item_for("2026-11-24_0910_lab_survey__table"))
    heading.setExpanded(False)
    assert widget.currentItem() is heading
    opened: list = []
    tree.artifact_activated.connect(opened.append)
    QTest.keyClick(widget, Qt.Key.Key_Return)
    assert opened == []


def test_a_selection_hidden_by_a_closed_run_is_not_restored(qtbot, tree: ArtifactTree, workspace) -> None:
    """The rebuild's own guard: a run left closed keeps its result hidden,
    even when the selection is still on record (review REG-CONFORMANCE-9)."""
    widget = tree.tree_widget()
    widget.setCurrentItem(tree.item_for("2026-11-24_0910_lab_survey__table"))
    tree._expanded_runs.discard("2026-11-24_0910_lab_survey")   # closed without a click
    tree.set_artifacts(scan_project(workspace))
    assert not run_item(tree, 0).isExpanded()
    assert tree.selected_artifact() is None


def test_double_click_and_enter_open_a_result(qtbot, tree: ArtifactTree) -> None:
    widget = tree.tree_widget()
    item = tree.item_for("2026-11-24_0910_lab_survey__table")
    widget.scrollToItem(item)
    opened: list = []
    tree.artifact_activated.connect(opened.append)

    double_click(widget, item)
    assert [a.artifact_id for a in opened] == ["2026-11-24_0910_lab_survey__table"]

    record = tree.item_for("2026-11-24_0910_lab_survey__record")
    widget.setCurrentItem(record)
    widget.setFocus()
    QTest.keyClick(widget, Qt.Key.Key_Return)
    assert [a.artifact_id for a in opened][-1] == "2026-11-24_0910_lab_survey__record"

    heading = run_item(tree, 0).child(0)
    double_click(widget, heading)
    assert len(opened) == 2                              # a heading opens nothing


def test_open_in_cloudcompare_says_why_it_did_nothing(qtbot, tree: ArtifactTree, monkeypatch, workspace) -> None:
    warnings: list[str] = []
    monkeypatch.setattr(artifact_tree.QMessageBox, "warning",
                        lambda parent, title, text: warnings.append(text))
    monkeypatch.setattr(file_actions, "open_in_cloudcompare", lambda path: False)
    cloud = tree.item_for("2026-11-24_0910_lab_survey__cloud").data(0, Qt.ItemDataRole.UserRole)
    tree._open_in_cloudcompare(cloud)
    (workspace / "runs" / "2026-11-24_0910_lab_survey" / "cloud.xyz").unlink()
    tree._open_in_cloudcompare(cloud)
    assert warnings == [CLOUDCOMPARE_FAILED, MISSING_FILE]
    warnings.clear()
    monkeypatch.setattr(file_actions, "show_in_explorer", lambda path: False)
    table = tree.item_for("2026-11-24_0910_lab_survey__table").data(0, Qt.ItemDataRole.UserRole)
    tree._show_in_explorer(table)
    assert warnings == [artifact_tree.EXPLORER_FAILED]


def test_a_caption_with_markup_is_shown_as_written_in_the_tooltip(qtbot, tmp_path: Path) -> None:
    """Review RESULTSVIEW-4: Qt renders a tooltip that looks like HTML."""
    text = LAB_YAML.replace("caption: One row per set.", 'caption: "<b>F</b> < 1 is unstable."')
    engines = [load_manifest(write_manifest(tmp_path / "markup" / "engines" / "lab", text))]
    ws = tmp_path / "ws_markup"
    make_run(ws, "2026-11-24_0910_lab_survey", "2026-11-24T09:15:00Z", keys=("table", "plain"))
    widget = ArtifactTree()
    qtbot.addWidget(widget)
    widget.set_engines(engines)
    widget.set_artifacts(scan_project(ws))
    tip = widget.item_for("2026-11-24_0910_lab_survey__table").toolTip(0)
    assert "&lt;b&gt;F&lt;/b&gt; &lt; 1 is unstable." in tip and "<b>F</b>" not in tip
    assert "<br>output: table<br>" in tip
    plain = widget.item_for("2026-11-24_0910_lab_survey__plain").toolTip(0)
    assert plain.startswith("output: plain\n")              # no markup: left as plain text


def test_a_caption_with_an_entity_is_shown_as_written_too(qtbot, tmp_path: Path) -> None:
    """Review REG-CORRECTNESS-10: Qt also renders '&lt;' as markup."""
    text = LAB_YAML.replace("caption: One row per set.", 'caption: "F &lt; 1 is unstable."')
    engines = [load_manifest(write_manifest(tmp_path / "entity" / "engines" / "lab", text))]
    ws = tmp_path / "ws_entity"
    make_run(ws, "2026-11-24_0910_lab_survey", "2026-11-24T09:15:00Z", keys=("table",))
    widget = ArtifactTree()
    qtbot.addWidget(widget)
    widget.set_engines(engines)
    widget.set_artifacts(scan_project(ws))
    tip = widget.item_for("2026-11-24_0910_lab_survey__table").toolTip(0)
    assert "F &amp;lt; 1 is unstable." in tip


def test_key_results_in_the_list_keep_the_manifest_order(qtbot, tmp_path: Path) -> None:
    """Review TESTS-4 at the list level: 'table' is declared before 'figures'."""
    text = LAB_YAML.replace(
        "      - {key: figures, type: figure, label: Stereonets, caption: \"Lower hemisphere, equal area.\\nOne panel per set.\", first: true}\n"
        "      - {key: table, type: table, label: Joint sets, caption: One row per set., first: true}\n",
        "      - {key: table, type: table, label: Joint sets, caption: One row per set., first: true}\n"
        "      - {key: figures, type: figure, label: Stereonets, first: true}\n",
    )
    assert text != LAB_YAML
    engines = [load_manifest(write_manifest(tmp_path / "order" / "engines" / "lab", text))]
    ws = tmp_path / "ws_order"
    make_run(ws, "2026-11-24_0910_lab_survey", "2026-11-24T09:15:00Z")
    widget = ArtifactTree()
    qtbot.addWidget(widget)
    widget.set_engines(engines)
    widget.set_artifacts(scan_project(ws))
    assert child_texts(widget.tree_widget().topLevelItem(0).child(0)) == ["Joint sets", "Stereonets"]


def test_the_context_menu_keeps_its_actions(qtbot, tree: ArtifactTree, monkeypatch) -> None:
    table = tree.item_for("2026-11-24_0910_lab_survey__table").data(0, Qt.ItemDataRole.UserRole)
    cloud = tree.item_for("2026-11-24_0910_lab_survey__cloud").data(0, Qt.ItemDataRole.UserRole)
    assert [a.text() for a in tree.context_menu_for(table).actions()] == ["Show in Explorer"]
    actions = tree.context_menu_for(cloud).actions()
    assert [a.text() for a in actions] == ["Show in Explorer", "Open in CloudCompare"]
    assert not actions[1].isEnabled()                    # no CloudCompare path set
    monkeypatch.setattr(file_actions, "cloudcompare_available", lambda: True)
    assert tree.context_menu_for(cloud).actions()[1].isEnabled()


# --------------------------------------------------------------------------- #
# The Results view
# --------------------------------------------------------------------------- #


def entry_for(engines, workspace: Path, artifact_id: str):
    artifact = next(a for a in scan_project(workspace) if a.artifact_id == artifact_id)
    return result_entry(artifact, engines)


@pytest.fixture()
def view(qtbot) -> ResultsView:
    widget = ResultsView()
    qtbot.addWidget(widget)
    widget.resize(800, 560)
    widget.show()
    return widget


def open_and_wait(qtbot, view: ResultsView, entry) -> None:
    with qtbot.waitSignal(view.file_viewer.loaded, timeout=TIMEOUT_MS):
        view.show_entry(entry)


def test_a_result_opens_with_label_run_caption_and_its_first_file(qtbot, view, engines, workspace) -> None:
    assert view.placeholder.text() == PLACEHOLDER_TEXT
    entry = entry_for(engines, workspace, "2026-11-24_0910_lab_survey__figures")
    open_and_wait(qtbot, view, entry)
    assert view.title_text() == "Stereonets"
    assert view.run_text() == "Run 2026-11-24_0910_lab_survey (lab 1.0, action survey)"
    assert view.caption_text() == "Lower hemisphere, equal area.\nOne panel per set."
    assert view.file_list_shown()
    assert view.file_names() == ["figures/panels.png", "figures/planes.png"]
    assert view.file_list.currentRow() == 0
    run_dir = workspace / "runs" / "2026-11-24_0910_lab_survey"
    assert view.current_file() == (run_dir / "figures" / "panels.png").resolve()
    assert view.file_viewer.kind() == "figure"
    assert view.file_viewer.current_viewer().state() == "ready"


def test_another_file_of_the_result_is_shown_when_selected(qtbot, view, engines, workspace) -> None:
    open_and_wait(qtbot, view, entry_for(engines, workspace, "2026-11-24_0910_lab_survey__figures"))
    with qtbot.waitSignal(view.file_viewer.loaded, timeout=TIMEOUT_MS):
        view.select_file(1)
    assert view.file_viewer.path().name == "planes.png"


def test_a_one_file_result_has_no_file_list(qtbot, view, engines, workspace) -> None:
    open_and_wait(qtbot, view, entry_for(engines, workspace, "2026-11-24_0910_lab_survey__table"))
    assert not view.file_list_shown()
    assert view.file_viewer.kind() == "table"
    assert view.caption_text() == "One row per set."


def test_a_result_without_label_or_caption_shows_its_key(qtbot, view, engines, workspace) -> None:
    open_and_wait(qtbot, view, entry_for(engines, workspace, "2026-11-24_0910_lab_survey__plain"))
    assert view.title_text() == "plain"
    assert view.caption_text() == ""


def test_a_pointcloud_result_is_not_loaded(qtbot, view, engines, workspace, monkeypatch) -> None:
    entry = entry_for(engines, workspace, "2026-11-24_0910_lab_survey__cloud")
    opened = spy_on_reads(monkeypatch)
    open_and_wait(qtbot, view, entry)
    assert view.file_viewer.kind() == "pointcloud"
    assert view.file_viewer.viewer("table") is None
    cloud = str(workspace / "runs" / "2026-11-24_0910_lab_survey" / "cloud.xyz")
    assert not [p for p in opened if p.endswith("cloud.xyz")], opened
    assert cloud not in opened


def test_the_file_list_is_sized_to_its_names(qtbot, view, engines, workspace) -> None:
    open_and_wait(qtbot, view, entry_for(engines, workspace, "2026-11-24_0910_lab_survey__figures"))
    width = view.file_list.width()
    assert width >= view.file_list.sizeHintForColumn(0) or width == 320


def test_a_missing_file_is_marked_and_explained_in_one_line(qtbot, view, engines, workspace) -> None:
    run_dir = workspace / "runs" / "2026-11-24_0910_lab_survey"
    (run_dir / "figures" / "panels.png").unlink()
    open_and_wait(qtbot, view, entry_for(engines, workspace, "2026-11-24_0910_lab_survey__figures"))
    assert view.file_names() == ["figures/panels.png (missing)", "figures/planes.png"]
    assert view.file_viewer.kind() == "missing"
    assert view.file_viewer.message_text().startswith("File not found: ")


def test_clear_returns_to_the_placeholder(qtbot, view, engines, workspace) -> None:
    open_and_wait(qtbot, view, entry_for(engines, workspace, "2026-11-24_0910_lab_survey__table"))
    view.clear()
    assert view.entry() is None
    assert view._stack.currentWidget() is view.placeholder


# --------------------------------------------------------------------------- #
# The main window
# --------------------------------------------------------------------------- #


@pytest.fixture()
def window(qtbot, root: Path, tmp_path: Path) -> MainWindow:
    project = create_project("Test site", tmp_path / "project")
    make_run(project.workspace_path, "2026-11-24_0910_lab_survey", "2026-11-24T09:15:00Z")
    make_run(project.workspace_path, "2026-11-23_0900_lab_survey", "2026-11-23T09:05:00Z",
             keys=("table", "retired"))
    win = MainWindow(project, engines_root=root)
    qtbot.addWidget(win)
    win.show()
    return win


def test_the_window_has_engine_and_results_tabs(window: MainWindow) -> None:
    tabs = window.center_tabs
    assert [tabs.tabText(i) for i in range(tabs.count())] == ["Engine", "Results"]
    assert tabs.currentWidget() is window.engine_panel


def test_double_click_opens_the_results_tab_with_the_first_file_selected(qtbot, window: MainWindow) -> None:
    # wide enough that the figure toolbar's minimum width (larger under the
    # offscreen test platform, which has no real fonts) leaves the list room
    window.resize(1800, 900)
    widget = window.tree.tree_widget()
    item = window.tree.item_for("2026-11-24_0910_lab_survey__figures")
    widget.scrollToItem(item)
    with qtbot.waitSignal(window.results_view.file_viewer.loaded, timeout=TIMEOUT_MS):
        double_click(widget, item)
    assert window.center_tabs.currentWidget() is window.results_view
    assert window.results_view.title_text() == "Stereonets"
    assert window.results_view.file_list.currentRow() == 0
    assert window.results_view.current_file().name == "panels.png"
    assert window.results_view.file_viewer.current_viewer().state() == "ready"
    view = window.results_view                           # review REG-CONFORMANCE-8
    wanted = min(view.file_list.sizeHintForColumn(0) + 2 * view.file_list.frameWidth() + 12, 320)
    qtbot.waitUntil(lambda: view.file_list.width() >= min(wanted, 320) - 2, timeout=TIMEOUT_MS)


def test_a_drag_never_hides_the_file_list_or_the_viewer(qtbot, view) -> None:
    assert not view._body.isCollapsible(0) and not view._body.isCollapsible(1)


def test_the_operators_drag_of_the_file_list_is_kept(qtbot, view, engines, workspace) -> None:
    """Review NEW-LIST-2: opening the next result snapped the list back."""
    view.resize(1400, 560)                               # room for 400 px of list (see above)
    entry = entry_for(engines, workspace, "2026-11-24_0910_lab_survey__figures")
    open_and_wait(qtbot, view, entry)
    view._body.splitterMoved.emit(400, 1)                # what a drag of the handle emits
    view._body.setSizes([400, 400])
    open_and_wait(qtbot, view, entry)
    qtbot.wait(20)
    assert view._body.sizes()[0] == 400


def test_a_result_whose_output_is_no_longer_declared_opens_without_caption(qtbot, window: MainWindow) -> None:
    older = window.tree.tree_widget().topLevelItem(1)
    older.setExpanded(True)
    item = window.tree.item_for("2026-11-23_0900_lab_survey__retired")
    assert item.text(0) == "retired"                     # listed under its key, after the declared ones
    assert child_texts(older) == [KEY_RESULTS, OTHER_RESULTS]
    assert child_texts(older.child(0)) == ["Joint sets"]
    assert child_texts(older.child(1)) == ["retired"]
    with qtbot.waitSignal(window.results_view.file_viewer.loaded, timeout=TIMEOUT_MS):
        window.open_result(item.data(0, Qt.ItemDataRole.UserRole))
    assert window.center_tabs.currentWidget() is window.results_view
    assert window.results_view.title_text() == "retired"
    assert window.results_view.caption_text() == ""
    assert window.results_view.file_viewer.kind() == "table"
