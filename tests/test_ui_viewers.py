"""Result viewers (amendment A9, 2026-11-24): figure, table, record / text,
file card, and the dispatcher that picks one by extension.

Headless; every file is made in tmp_path. Nothing here reaches the registry:
the settings stores are bound to INI files for every test.
"""

from __future__ import annotations

import builtins
import json
import threading
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QColor, QImage, QWheelEvent
from PySide6.QtWidgets import QApplication

from lithocloud.ui import file_actions, settings
from lithocloud.ui.viewers import (
    TABLE_MAX_ROWS,
    TEXT_MAX_BYTES,
    TREE_MAX_CHILDREN,
    BackgroundRead,
    FigureViewer,
    FileViewer,
    ReadFailed,
    RecordViewer,
    TableViewer,
    TextViewer,
    file_kind,
    human_size,
)
from lithocloud.ui.viewers import _common
from lithocloud.ui.viewers.record import display_value, read_record
from lithocloud.ui.viewers.table import read_table, sniff_delimiter

TIMEOUT_MS = 15_000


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
def opened(monkeypatch) -> list[tuple[str, Path]]:
    """Record the hand-offs to Windows / CloudCompare instead of starting them."""
    calls: list[tuple[str, Path]] = []
    for name in ("open_externally", "show_in_explorer", "open_in_cloudcompare"):
        monkeypatch.setattr(
            file_actions, name, lambda path, _name=name: calls.append((_name, path)) or True
        )
    return calls


def make_png(path: Path, width: int = 40, height: int = 30, color: str = "steelblue") -> Path:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    assert image.save(str(path))
    return path


def shown(qtbot, widget, width: int = 640, height: int = 420):
    qtbot.addWidget(widget)
    widget.resize(width, height)
    widget.show()
    return widget


def load_and_wait(qtbot, viewer, path: Path, **kwargs) -> None:
    with qtbot.waitSignal(viewer.loaded, timeout=TIMEOUT_MS):
        viewer.load(path, **kwargs)


def show_and_wait(qtbot, viewer: FileViewer, path: Path, artifact_type: str | None = None) -> None:
    with qtbot.waitSignal(viewer.loaded, timeout=TIMEOUT_MS):
        viewer.show_file(path, artifact_type)


def is_one_line(text: str) -> bool:
    return bool(text) and "\n" not in text and "Traceback" not in text


# --------------------------------------------------------------------------- #
# Shared pieces
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("name, artifact_type, kind", [
    ("a.png", "figure", "figure"),
    ("a.JPG", None, "figure"),
    ("a.jpeg", "map", "figure"),
    ("a.csv", "table", "table"),
    ("a.tsv", None, "table"),
    ("a.txt", "table", "table_or_text"),
    ("a.json", "report", "record"),
    ("a.jsonl", "report", "record"),
    ("a.md", "report", "text"),
    ("a.log", None, "text"),
    ("a.las", "table", "pointcloud"),
    ("a.LAZ", None, "pointcloud"),
    ("edges.txt", "pointcloud", "pointcloud"),
    ("cloud.csv", "pointcloud", "pointcloud"),
    ("model.joblib", "model", "other"),
    ("figure.svg", "figure", "other"),
])
def test_the_kind_comes_from_the_extension_and_pointclouds_from_the_type(
    name: str, artifact_type: str | None, kind: str
) -> None:
    assert file_kind(name, artifact_type) == kind


def test_human_size() -> None:
    assert human_size(0) == "0 bytes"
    assert human_size(1023) == "1,023 bytes"
    assert human_size(5 * 1024 * 1024) == "5.0 MB"
    assert human_size(1536, exact=True) == "1.5 KB (1,536 bytes)"


def test_a_failing_read_becomes_a_one_line_reason(qtbot) -> None:
    reader = BackgroundRead()
    results: list = []
    reader.finished.connect(results.append)

    def boom(_cancelled):
        raise ValueError("first line\nsecond line")

    reader.start(boom)
    qtbot.waitUntil(lambda: bool(results), timeout=TIMEOUT_MS)
    assert results == [ReadFailed("first line")]
    assert not reader.busy


def test_a_newer_read_drops_the_older_result_and_asks_it_to_stop(qtbot) -> None:
    reader = BackgroundRead()
    results: list = []
    reader.finished.connect(results.append)
    release = threading.Event()
    saw_cancel: list[bool] = []

    def slow(cancelled):
        release.wait(5)
        saw_cancel.append(cancelled())
        return "old"

    reader.start(slow)
    reader.start(lambda _cancelled: "new")
    qtbot.waitUntil(lambda: bool(results), timeout=TIMEOUT_MS)
    release.set()
    qtbot.waitUntil(lambda: bool(saw_cancel), timeout=TIMEOUT_MS)
    qtbot.wait(4 * _common.READ_POLL_MS)
    assert results == ["new"]
    assert saw_cancel == [True]


# --------------------------------------------------------------------------- #
# Figure viewer
# --------------------------------------------------------------------------- #


def test_a_small_figure_is_shown_at_100_percent_in_fit_mode(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, FigureViewer())
    load_and_wait(qtbot, viewer, make_png(tmp_path / "small.png", 40, 30))
    assert viewer.state() == "ready"
    assert viewer.size_label.text() == "40 x 30 px"
    assert viewer.fit_button.isChecked() and viewer.view.fit_mode()
    assert viewer.view.scale_factor() == pytest.approx(1.0)  # fit never enlarges
    assert viewer.zoom_label.text() == "100 %"


def test_a_large_figure_is_fitted_then_100_percent_then_zoomed(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, FigureViewer())
    load_and_wait(qtbot, viewer, make_png(tmp_path / "large.png", 2400, 1200))
    area = viewer.view.viewport().size()
    expected = min(area.width() / 2400, area.height() / 1200)
    assert viewer.view.scale_factor() == pytest.approx(expected, rel=1e-6)
    assert viewer.view.scale_factor() < 0.5

    viewer.actual_button.click()
    assert viewer.view.scale_factor() == pytest.approx(1.0)
    assert not viewer.fit_button.isChecked()
    assert viewer.zoom_label.text() == "100 %"

    viewer.view.zoom_by(1)
    assert viewer.view.scale_factor() == pytest.approx(1.25)
    viewer.view.zoom_by(-2)
    assert viewer.view.scale_factor() == pytest.approx(0.8)

    viewer.fit_button.click()
    assert viewer.view.fit_mode()
    assert viewer.view.scale_factor() == pytest.approx(expected, rel=1e-6)


def test_the_wheel_zooms_and_leaves_fit_mode(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, FigureViewer())
    load_and_wait(qtbot, viewer, make_png(tmp_path / "large.png", 2400, 1200))
    before = viewer.view.scale_factor()
    centre = QPointF(viewer.view.viewport().rect().center())
    event = QWheelEvent(
        centre, viewer.view.viewport().mapToGlobal(centre), QPoint(0, 0), QPoint(0, 120),
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(viewer.view.viewport(), event)
    assert viewer.view.scale_factor() == pytest.approx(before * 1.25)
    assert not viewer.fit_button.isChecked()


def test_dragging_pans_the_figure(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, FigureViewer())
    load_and_wait(qtbot, viewer, make_png(tmp_path / "large.png", 2400, 1200))
    viewer.actual_button.click()
    assert viewer.view.dragMode() == viewer.view.DragMode.ScrollHandDrag
    assert viewer.view.horizontalScrollBar().maximum() > 0       # there is room to pan


def test_a_jpg_is_shown(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, FigureViewer())
    load_and_wait(qtbot, viewer, make_png(tmp_path / "photo.jpg", 64, 48))
    assert viewer.state() == "ready"
    assert viewer.size_label.text() == "64 x 48 px"


def test_an_unreadable_figure_shows_a_one_line_reason(qtbot, tmp_path: Path) -> None:
    bad = tmp_path / "broken.png"
    bad.write_bytes(b"\x89PNG\r\n\x1a\nthis is not a picture")
    viewer = shown(qtbot, FigureViewer())
    load_and_wait(qtbot, viewer, bad)
    assert viewer.state() == "failed"
    assert viewer.message_text().startswith("Cannot show broken.png: ")
    assert is_one_line(viewer.message_text())
    assert not viewer.fit_button.isEnabled()


def test_open_externally_hands_the_figure_to_windows(qtbot, tmp_path: Path, opened) -> None:
    viewer = shown(qtbot, FigureViewer())
    png = make_png(tmp_path / "f.png")
    load_and_wait(qtbot, viewer, png)
    viewer.open_button.click()
    assert opened == [("open_externally", png)]


# --------------------------------------------------------------------------- #
# Table viewer
# --------------------------------------------------------------------------- #


def write(path: Path, text: str, encoding: str = "utf-8") -> Path:
    path.write_bytes(text.encode(encoding))
    return path


def test_a_csv_is_shown_with_its_header_in_file_order(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, TableViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "t.csv", "set,dip,dir\n2,45.10,120\n1,9,300\n3,10,005\n"))
    assert viewer.state() == "ready"
    assert viewer.header_labels() == ["set", "dip", "dir"]
    assert viewer.shown_rows() == [["2", "45.10", "120"], ["1", "9", "300"], ["3", "10", "005"]]
    assert viewer.status_text().startswith("3 rows - comma-separated")
    assert viewer.view.editTriggers() == viewer.view.EditTrigger.NoEditTriggers


def test_sorting_orders_numbers_by_value_and_never_changes_a_cell(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, TableViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "t.csv", "k,v\na,10\nb,9\nc,1.50\nd,-2\n"))
    viewer.view.sortByColumn(1, Qt.SortOrder.AscendingOrder)
    assert [row[1] for row in viewer.shown_rows()] == ["-2", "1.50", "9", "10"]
    viewer.view.sortByColumn(0, Qt.SortOrder.DescendingOrder)
    assert [row[0] for row in viewer.shown_rows()] == ["d", "c", "b", "a"]
    # the row header keeps each row's place in the file
    model = viewer.view.model()
    assert model.headerData(0, Qt.Orientation.Vertical) == "4"


def test_numbers_sort_before_text_in_a_mixed_column(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, TableViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "t.csv", "v\nnone\n3\nNaN\n-1\n\n"))
    viewer.view.sortByColumn(0, Qt.SortOrder.AscendingOrder)
    assert [row[0] for row in viewer.shown_rows()] == ["-1", "3", "NaN", "none"]


@pytest.mark.parametrize("name, text, delimiter", [
    ("semi.csv", "a;b;c\n1;2;3\n4;5;6\n", ";"),
    ("tabs.tsv", "a\tb\n1\t2\n", "\t"),
    ("tabs.csv", "a\tb\n1\t2\n3\t4\n", "\t"),
    ("pipes.csv", "a|b\n1|2\n", "|"),
    ("commas.tsv", "a,b\n1,2\n", ","),
])
def test_the_delimiter_comes_from_the_file(
    qtbot, tmp_path: Path, name: str, text: str, delimiter: str
) -> None:
    viewer = shown(qtbot, TableViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / name, text))
    assert viewer.table_data().delimiter == delimiter
    assert viewer.header_labels()[:2] == ["a", "b"]


def test_quotes_are_respected_and_short_rows_padded(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, TableViewer())
    load_and_wait(
        qtbot, viewer,
        write(tmp_path / "q.csv", 'name,note\n"Smith, J","two\nlines"\nonly\nx,y,extra\n'),
    )
    assert viewer.header_labels() == ["name", "note", ""]
    assert viewer.shown_rows() == [
        ["Smith, J", "two\nlines", ""], ["only", "", ""], ["x", "y", "extra"],
    ]


def test_a_zero_byte_file_is_an_empty_table(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, TableViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "edges.csv", ""))
    assert viewer.state() == "ready"
    assert viewer.message_text() == "empty table"
    assert "Traceback" not in viewer.status_text()


def test_a_header_only_file_has_zero_rows(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, TableViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "h.csv", "a,b,c\n"))
    assert viewer.header_labels() == ["a", "b", "c"]
    assert viewer.shown_rows() == []
    assert viewer.status_text().startswith("0 rows")


def test_above_the_row_cap_the_first_rows_are_shown_and_all_counted(qtbot, tmp_path: Path) -> None:
    total = TABLE_MAX_ROWS + 1_234
    text = "i,sq\n" + "".join("{0},{1}\n".format(i, i * i) for i in range(total))
    viewer = shown(qtbot, TableViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "long.csv", text))
    assert TABLE_MAX_ROWS == 5_000
    assert len(viewer.shown_rows()) == 5_000
    assert viewer.shown_rows()[-1] == ["4999", str(4999 * 4999)]
    assert viewer.status_text().startswith("showing 5,000 of 6,234 rows")
    assert "Open externally" in viewer.status_text()
    assert viewer.open_button.isEnabled()


def test_the_byte_cap_stops_filling_the_grid_early(tmp_path: Path) -> None:
    path = write(tmp_path / "wide.csv", "a,b\n" + "x" * 100 + ",1\n" * 1 + ("y" * 100 + ",2\n") * 9)
    data = read_table(path, max_bytes=350)
    assert data.capped_by_bytes
    assert 0 < len(data.rows) < 10
    assert data.total_rows == 10


def test_a_locale_encoded_file_and_a_bom_read_cleanly(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, TableViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "cp.csv", "nom,lieu\nbéton,Montréal\n", "cp1252"))
    assert viewer.shown_rows() == [["béton", "Montréal"]]
    load_and_wait(qtbot, viewer, write(tmp_path / "bom.csv", "﻿x,y\n1,2\n"))
    assert viewer.header_labels() == ["x", "y"]


def test_an_unreadable_table_shows_a_one_line_reason(qtbot, tmp_path: Path) -> None:
    huge_field = "a\n" + '"' + "z" * 200_000 + '"\n'           # above csv's field limit
    viewer = shown(qtbot, TableViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "bad.csv", huge_field))
    assert viewer.state() == "failed"
    assert viewer.message_text().startswith("Cannot read bad.csv: ")
    assert is_one_line(viewer.message_text())


def test_a_vanished_table_shows_a_one_line_reason(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, TableViewer())
    load_and_wait(qtbot, viewer, tmp_path / "gone.csv")
    assert viewer.state() == "failed"
    assert viewer.message_text().startswith("Cannot read gone.csv: ")
    assert is_one_line(viewer.message_text())


def test_sniffing_needs_two_consistent_lines_for_a_txt() -> None:
    assert sniff_delimiter(["a,b", "1,2"]) == (",", True)
    assert sniff_delimiter(["a;b;c", "1;2;3", "4;5"], default=",") == (";", False)
    assert sniff_delimiter(["just one line, with a comma"]) == (",", False)
    assert sniff_delimiter(["plain words", "more words"]) == (",", False)


# --------------------------------------------------------------------------- #
# Record and text viewers
# --------------------------------------------------------------------------- #


def tree_rows(viewer: RecordViewer) -> list[tuple[str, str]]:
    root = viewer.tree.invisibleRootItem()
    return [(root.child(i).text(0), root.child(i).text(1)) for i in range(root.childCount())]


def test_json_shows_as_a_tree_with_values_as_written(qtbot, tmp_path: Path) -> None:
    text = '{"k_max": 8, "ratio": 1.10, "name": "wall 75", "ok": true, "none": null,\n' \
           ' "sets": [{"id": 1, "dip": 45.0}, {"id": 2}], "big": 1e400}\n'
    viewer = shown(qtbot, RecordViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "r.json", text))
    assert viewer.state() == "ready" and viewer.has_tree()
    assert tree_rows(viewer) == [
        ("k_max", "8"), ("ratio", "1.10"), ("name", '"wall 75"'), ("ok", "true"),
        ("none", "null"), ("sets", "[...] 2 items"), ("big", "1e400"),
    ]
    assert viewer.raw_text() == text
    assert viewer.tabs.currentIndex() == 0
    assert viewer.status_text().startswith("JSON - ")


def test_tree_nodes_are_built_when_expanded(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, RecordViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "r.json", '{"sets": [{"id": 1, "dip": 45.0}]}'))
    sets = viewer.tree.topLevelItem(0)
    assert sets.child(0).text(0) == "..."                       # not built yet
    sets.setExpanded(True)
    assert (sets.child(0).text(0), sets.child(0).text(1)) == ("[0]", "{...} 2 keys")
    first = sets.child(0)
    first.setExpanded(True)
    assert [(first.child(i).text(0), first.child(i).text(1)) for i in range(2)] == [
        ("id", "1"), ("dip", "45.0"),
    ]


def test_a_node_lists_at_most_the_child_limit(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, RecordViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "r.json", json.dumps(list(range(TREE_MAX_CHILDREN + 5)))))
    root = viewer.tree.invisibleRootItem()
    assert root.childCount() == TREE_MAX_CHILDREN + 1
    assert root.child(TREE_MAX_CHILDREN).text(0) == "... 5 more"


def test_json_lines_show_one_node_per_line_and_a_bad_line_says_why(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, RecordViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "log.jsonl", '{"a": 1}\n\nnot json\n[2, 3]\n'))
    rows = tree_rows(viewer)
    assert rows[0] == ("line 1", "{...} 1 key")
    assert rows[1][0] == "line 3" and rows[1][1].startswith("not valid JSON: ")
    assert rows[2] == ("line 4", "[...] 2 items")
    assert viewer.status_text().startswith("JSON lines - ")


def test_invalid_json_keeps_the_raw_text_and_says_why(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, RecordViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "bad.json", '{"a": 1,,}'))
    assert viewer.state() == "ready" and not viewer.has_tree()
    assert viewer.tree_message_text().startswith("Not valid JSON: ")
    assert is_one_line(viewer.tree_message_text())
    assert viewer.raw_text() == '{"a": 1,,}'


def test_an_oversize_json_shows_its_head_as_text(qtbot, tmp_path: Path) -> None:
    line = '  {"id": 123456, "values": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0]},\n'
    count = TEXT_MAX_BYTES // len(line) + 2_000
    path = write(tmp_path / "big.json", "[\n" + line * count + '  {"id": 0}\n]\n')
    assert path.stat().st_size > TEXT_MAX_BYTES
    viewer = shown(qtbot, RecordViewer())
    load_and_wait(qtbot, viewer, path)
    assert viewer.state() == "ready" and not viewer.has_tree()
    assert viewer.tree_message_text().startswith("Too large to show as a tree (")
    assert viewer.tabs.currentIndex() == 1                       # Raw shown
    assert len(viewer.raw_text()) == TEXT_MAX_BYTES
    assert viewer.status_text().startswith("JSON - showing the first 5.0 MB of ")
    assert viewer.open_button.isEnabled()


def test_an_empty_json_says_so(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, RecordViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "e.json", ""))
    assert viewer.tree_message_text() == "empty file"


def test_an_unreadable_record_shows_a_one_line_reason(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, RecordViewer())
    load_and_wait(qtbot, viewer, tmp_path / "missing.json")
    assert viewer.state() == "failed"
    assert viewer.message_text().startswith("Cannot read missing.json: ")
    assert is_one_line(viewer.message_text())


def test_display_value_never_reformats_a_number(tmp_path: Path) -> None:
    data = read_record(write(tmp_path / "n.json", "[1.50, 2E3, -0, NaN]"))
    assert [display_value(v) for v in data.value] == ["1.50", "2E3", "-0", "NaN"]


def test_plain_text_and_its_head(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, TextViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "notes.md", "# Title\n\nSome *text*.\n"))
    assert viewer.text() == "# Title\n\nSome *text*.\n"
    big = write(tmp_path / "run.log", "x" * 99 + "\n")
    big.write_bytes(b"line of a long log\n" * (TEXT_MAX_BYTES // 19 + 100))
    load_and_wait(qtbot, viewer, big)
    assert len(viewer.text()) == TEXT_MAX_BYTES
    assert viewer.status_text().startswith("showing the first 5.0 MB of ")


def test_an_empty_text_file_says_so(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, TextViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "e.log", ""))
    assert viewer.message_text() == "empty file"


# --------------------------------------------------------------------------- #
# The dispatcher and the file card
# --------------------------------------------------------------------------- #


def test_a_txt_table_goes_to_the_grid_and_other_txt_to_text(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, FileViewer())
    show_and_wait(qtbot, viewer, write(tmp_path / "t.txt", "x\ty\n1\t2\n3\t4\n"), "table")
    assert viewer.kind() == "table"
    assert viewer.current_viewer() is viewer.viewer("table")
    show_and_wait(qtbot, viewer, write(tmp_path / "note.txt", "A note.\nSecond line, with a comma.\n"), "report")
    assert viewer.kind() == "text"
    assert viewer.current_viewer() is viewer.viewer("text")
    assert viewer.viewer("text").text().startswith("A note.")


@pytest.mark.parametrize("name, kind", [("f.png", "figure"), ("t.csv", "table"), ("r.json", "record"), ("n.md", "text")])
def test_each_extension_reaches_its_viewer(qtbot, tmp_path: Path, name: str, kind: str) -> None:
    path = tmp_path / name
    if name.endswith(".png"):
        make_png(path)
    else:
        write(path, {"t.csv": "a,b\n1,2\n", "r.json": "{}", "n.md": "text"}[name])
    viewer = shown(qtbot, FileViewer())
    show_and_wait(qtbot, viewer, path)
    assert viewer.kind() == kind
    assert viewer.current_viewer() is viewer.viewer(kind)
    assert viewer.current_viewer().state() == "ready"


def test_a_pointcloud_artifact_is_never_read(qtbot, tmp_path: Path, monkeypatch) -> None:
    cloud = write(tmp_path / "edges_open.txt", "1 2 3\n4 5 6\n" * 1000)
    opened_paths: list[str] = []
    real_open = builtins.open

    def spy_open(file, *args, **kwargs):
        opened_paths.append(str(file))
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", spy_open)
    started: list = []
    monkeypatch.setattr(BackgroundRead, "start", lambda self, func: started.append(func))

    viewer = shown(qtbot, FileViewer())
    show_and_wait(qtbot, viewer, cloud, "pointcloud")
    info = viewer.viewer("info")
    assert viewer.kind() == "pointcloud" and viewer.current_viewer() is info
    assert info.is_pointcloud()
    assert info.name_label.text() == "edges_open.txt"
    assert info.size_text() == human_size(cloud.stat().st_size, exact=True)
    assert started == []
    assert str(cloud) not in opened_paths
    assert viewer.viewer("table") is None


def test_a_las_is_a_pointcloud_whatever_its_artifact_type(qtbot, tmp_path: Path) -> None:
    las = write(tmp_path / "labeled_cloud.las", "LASF")
    viewer = shown(qtbot, FileViewer())
    show_and_wait(qtbot, viewer, las, "table")
    assert viewer.kind() == "pointcloud"


def test_the_pointcloud_card_offers_cloudcompare_only_when_set(
    qtbot, tmp_path: Path, monkeypatch, opened
) -> None:
    las = write(tmp_path / "c.las", "LASF")
    viewer = shown(qtbot, FileViewer())
    show_and_wait(qtbot, viewer, las, "pointcloud")
    info = viewer.viewer("info")
    assert info.cloudcompare_button.isVisibleTo(info)
    assert not info.cloudcompare_button.isEnabled()               # no path in Settings
    assert "Settings" in info.cloudcompare_button.toolTip()

    monkeypatch.setattr(file_actions, "cloudcompare_available", lambda: True)
    show_and_wait(qtbot, viewer, las, "pointcloud")
    assert info.cloudcompare_button.isEnabled()
    info.cloudcompare_button.click()
    info.explorer_button.click()
    assert opened == [("open_in_cloudcompare", las), ("show_in_explorer", las)]


def test_another_file_gets_name_size_and_show_in_explorer(qtbot, tmp_path: Path, opened) -> None:
    model = write(tmp_path / "rf.joblib", "binary")
    viewer = shown(qtbot, FileViewer())
    show_and_wait(qtbot, viewer, model, "model")
    info = viewer.viewer("info")
    assert viewer.kind() == "other"
    assert not info.cloudcompare_button.isVisibleTo(info)
    assert info.size_text() == "6 bytes"
    info.explorer_button.click()
    assert opened == [("show_in_explorer", model)]


def test_a_missing_file_is_one_line(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, FileViewer())
    show_and_wait(qtbot, viewer, tmp_path / "nope.csv", "table")
    assert viewer.kind() == "missing"
    assert viewer.message_text() == "File not found: {0}".format(tmp_path / "nope.csv")


def test_a_newer_file_replaces_a_read_in_progress(qtbot, tmp_path: Path) -> None:
    long_csv = write(tmp_path / "long.csv", "i\n" + "1\n" * 300_000)
    png = make_png(tmp_path / "f.png")
    viewer = shown(qtbot, FileViewer())
    viewer.show_file(long_csv, "table")
    show_and_wait(qtbot, viewer, png, "figure")
    qtbot.wait(10 * _common.READ_POLL_MS)
    assert viewer.kind() == "figure"
    assert viewer.current_viewer() is viewer.viewer("figure")
    assert viewer.viewer("table").state() == "empty"
