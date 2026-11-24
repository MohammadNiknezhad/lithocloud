"""Result viewers (amendment A9, 2026-11-24): figure, table, record / text,
file card, and the dispatcher that picks one by extension.

Headless; every file is made in tmp_path. Nothing here reaches the registry:
the settings stores are bound to INI files for every test.
"""

from __future__ import annotations

import builtins
import csv
import io
import json
import locale
import os
import sys
import threading
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from lithocloud.ui import file_actions, settings
from lithocloud.ui.viewers import (
    TABLE_MAX_CHARS,
    TABLE_MAX_ROWS,
    TEXT_HEAD_BYTES,
    TEXT_MAX_BYTES,
    TREE_MAX_CHILDREN,
    VALUE_MAX_CHARS,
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
from lithocloud.ui.viewers._common import LINE_MAX_CHARS
from lithocloud.ui.viewers.info import CLOUDCOMPARE_FAILED, EXPLORER_START_FAILED
from lithocloud.ui.viewers._common import cut_long_lines, plain_tooltip
from lithocloud.ui.viewers.record import _children, display_value, read_record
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


def spy_on_reads(monkeypatch) -> list[str]:
    """Record the usual ways of reading a file - builtins.open, io.open,
    os.open, Path.open / read_bytes / read_text and numpy's loadtxt /
    genfromtxt / fromfile / load / memmap - so a test can prove a file was
    never read (a point cloud may reach 200 M points). Qt's own file classes
    are not watched; no viewer uses them for a point cloud."""
    opened: list[str] = []

    def spy(real, path_of):
        def wrapper(*args, **kwargs):
            opened.append(str(path_of(args)))
            return real(*args, **kwargs)
        return wrapper

    first = lambda args: args[0]  # noqa: E731
    monkeypatch.setattr(builtins, "open", spy(builtins.open, first))
    monkeypatch.setattr(io, "open", spy(io.open, first))
    monkeypatch.setattr(os, "open", spy(os.open, first))
    for name in ("open", "read_bytes", "read_text"):
        monkeypatch.setattr(Path, name, spy(getattr(Path, name), first))
    import numpy
    for name in ("loadtxt", "genfromtxt", "fromfile", "load", "memmap"):
        monkeypatch.setattr(numpy, name, spy(getattr(numpy, name), first))
    return opened


def test_explorer_that_cannot_start_says_so(qtbot, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(file_actions, "show_in_explorer", lambda path: False)
    viewer = shown(qtbot, FileViewer())
    show_and_wait(qtbot, viewer, write(tmp_path / "m.joblib", "x"), "model")
    viewer.viewer("info").explorer_button.click()
    assert viewer.viewer("info").problem_text() == EXPLORER_START_FAILED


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
    assert reader.busy and reader.threads == 1          # 'new' waits for 'slow' to end
    release.set()
    qtbot.waitUntil(lambda: bool(results), timeout=TIMEOUT_MS)
    qtbot.wait(4 * _common.READ_POLL_MS)
    assert results == ["new"]
    assert saw_cancel == [True]
    assert not reader.busy and reader.threads == 0


def test_one_reader_never_runs_more_than_one_thread(qtbot) -> None:
    """Review VIEWERS-5: switching files quickly must not pile up decodes."""
    reader = BackgroundRead()
    results: list = []
    reader.finished.connect(results.append)
    running: list[int] = []
    peak: list[int] = [0]
    lock = threading.Lock()

    def make(name):
        def work(_cancelled):
            with lock:
                running.append(1)
                peak[0] = max(peak[0], len(running))
            time.sleep(0.05)
            with lock:
                running.pop()
            return name
        return work

    for index in range(12):
        reader.start(make(index))
        assert reader.threads <= 1
    qtbot.waitUntil(lambda: bool(results), timeout=TIMEOUT_MS)
    qtbot.wait(6 * _common.READ_POLL_MS)
    assert results == [11]                              # only the newest request is shown
    assert peak[0] == 1


def test_a_slot_that_starts_the_reader_twice_still_gets_one_thread(qtbot) -> None:
    """Review REG-CORRECTNESS-6: two starts from a 'finished' slot launched a
    second thread beside the first."""
    reader = BackgroundRead()
    results: list = []
    peak = [0]
    alive = [0]
    lock = threading.Lock()

    def work(name):
        def run(_cancelled):
            with lock:
                alive[0] += 1
                peak[0] = max(peak[0], alive[0])
            time.sleep(0.05)
            with lock:
                alive[0] -= 1
            return name
        return run

    def again(result):
        results.append(result)
        if result == "first":
            reader.start(work("second"))
            reader.start(work("third"))

    reader.finished.connect(again)
    reader.start(work("first"))
    qtbot.waitUntil(lambda: results[-1:] == ["third"], timeout=TIMEOUT_MS)
    qtbot.wait(6 * _common.READ_POLL_MS)
    assert results == ["first", "third"]
    assert peak[0] == 1


def test_cancel_drops_a_waiting_request_too(qtbot) -> None:
    reader = BackgroundRead()
    results: list = []
    reader.finished.connect(results.append)
    release = threading.Event()
    reader.start(lambda _c: release.wait(5) and "first")
    reader.start(lambda _c: "second")
    reader.cancel()
    release.set()
    qtbot.waitUntil(lambda: reader.threads == 0, timeout=TIMEOUT_MS)
    qtbot.wait(4 * _common.READ_POLL_MS)
    assert results == []
    assert not reader.busy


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
    bar = viewer.view.horizontalScrollBar()
    assert bar.maximum() > 0                                     # there is room to pan
    before = bar.value()
    port = viewer.view.viewport()
    start, end = QPointF(300, 150), QPointF(100, 150)
    left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    keys = Qt.KeyboardModifier.NoModifier
    QApplication.sendEvent(port, QMouseEvent(QEvent.Type.MouseButtonPress, start, port.mapToGlobal(start), left, left, keys))
    for x in (250, 200, 150, 100):
        point = QPointF(x, 150)
        QApplication.sendEvent(port, QMouseEvent(QEvent.Type.MouseMove, point, port.mapToGlobal(point), none, left, keys))
    QApplication.sendEvent(port, QMouseEvent(QEvent.Type.MouseButtonRelease, end, port.mapToGlobal(end), left, none, keys))
    assert bar.value() == before + 200                           # dragged 200 px to the left


def test_the_figure_is_fitted_again_when_the_window_is_resized(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, FigureViewer(), 900, 600)
    load_and_wait(qtbot, viewer, make_png(tmp_path / "large.png", 2400, 1200))
    first = viewer.view.scale_factor()
    viewer.resize(500, 400)
    qtbot.waitUntil(lambda: viewer.view.scale_factor() < first * 0.8, timeout=TIMEOUT_MS)
    area = viewer.view.viewport().size()
    assert viewer.view.scale_factor() == pytest.approx(min(area.width() / 2400, area.height() / 1200), rel=1e-6)
    viewer.actual_button.click()                                 # out of fit mode: kept as is
    viewer.resize(700, 500)
    qtbot.wait(50)
    assert viewer.view.scale_factor() == pytest.approx(1.0)


def test_the_pixel_size_is_drawn_beside_the_buttons(qtbot, tmp_path: Path) -> None:
    """Review REG3-1: an 'Ignored' size label got no width at all. Round 4:
    when it is squeezed it ends in '...', never in a cut number."""
    viewer = shown(qtbot, FigureViewer(), 900, 500)
    load_and_wait(qtbot, viewer, make_png(tmp_path / "f.png", 1920, 1080))
    assert viewer.size_label.text() == "1920 x 1080 px"
    assert viewer.size_label.width() >= viewer.size_label.sizeHint().width()
    assert viewer.size_label.shown_text() == "1920 x 1080 px"
    viewer.size_label.resize(viewer.size_label.sizeHint().width() // 2, viewer.size_label.height())
    squeezed = viewer.size_label.shown_text()
    assert squeezed.endswith("\u2026") and squeezed != "1920 x 1080 px"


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
    assert viewer.status_text().startswith("3 rows")
    assert "comma-separated" in viewer.status_text()
    assert "click a column header to sort" in viewer.status_text()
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
    assert "Open externally shows the whole file" in viewer.status_text()
    assert viewer.open_button.isEnabled()


def test_the_character_cap_stops_filling_the_grid_early(tmp_path: Path) -> None:
    path = write(tmp_path / "wide.csv", "a,b\n" + "x" * 100 + ",1\n" * 1 + ("y" * 100 + ",2\n") * 9)
    data = read_table(path, max_chars=350)
    assert data.capped_by_chars
    assert len(data.rows) == 3                    # header 4 + 3 rows of 103 characters
    assert data.total_rows == 10
    assert TABLE_MAX_CHARS == 16_000_000


def test_sorting_is_stable_and_keeps_rows_together(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, TableViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "t.csv", "g,id\nb,1\na,2\nb,3\na,4\n"))
    viewer.view.sortByColumn(0, Qt.SortOrder.AscendingOrder)
    assert viewer.shown_rows() == [["a", "2"], ["a", "4"], ["b", "1"], ["b", "3"]]
    viewer.view.sortByColumn(0, Qt.SortOrder.DescendingOrder)
    assert viewer.shown_rows() == [["b", "1"], ["b", "3"], ["a", "2"], ["a", "4"]]


def test_a_wide_table_does_not_block_the_window(qtbot, tmp_path: Path) -> None:
    """Review VIEWERS-1: sizing the columns from the model on the GUI thread
    took seconds for 1,000 rows x 100 columns; widths now come from the worker."""
    header = ",".join("column_{0}".format(c) for c in range(100))
    body = "".join(",".join(str(r * c) for c in range(100)) + "\n" for r in range(1_000))
    path = write(tmp_path / "wide.csv", header + "\n" + body)
    viewer = shown(qtbot, TableViewer())
    spent: list[float] = []
    original = viewer._on_read

    def timed(result):
        started = time.perf_counter()
        original(result)
        spent.append(time.perf_counter() - started)

    viewer._read.finished.disconnect()
    viewer._read.finished.connect(timed)
    load_and_wait(qtbot, viewer, path)
    assert viewer.state() == "ready" and len(viewer.shown_rows()) == 1_000
    assert spent[0] < 1.0, spent
    widths = viewer.table_data().widths
    assert len(widths) == 100 and widths[0] == len("column_0")
    assert widths[99] == len("column_99")
    assert viewer.view.columnWidth(99) > viewer.view.columnWidth(0) > 20  # sized from the text


def test_a_cell_longer_than_the_csv_default_limit_reads(qtbot, tmp_path: Path) -> None:
    """Review VIEWERS-4: csv's default limit is 131,072 characters per cell.
    Review REG-CORRECTNESS-1: such a cell is cut on screen - Qt measures a
    cell's whole text on every paint."""
    viewer = shown(qtbot, TableViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "long_cell.csv", "id,wkt\n1," + "9" * 200_000 + "\n"))
    assert viewer.state() == "ready"
    model = viewer.view.model()
    assert model.full_cell(0, 1) == "9" * 200_000                # the value, never changed
    shown_text = viewer.shown_rows()[0][1]
    assert shown_text == "9" * VALUE_MAX_CHARS + "... (200,000 characters; the whole value is in the file)"
    assert len(model.data(model.index(0, 1), Qt.ItemDataRole.ToolTipRole)) == 2_000
    assert viewer.table_data().widths[1] == 50          # sized to the cap, not 200,000
    started = time.perf_counter()
    viewer.view.viewport().repaint()
    assert time.perf_counter() - started < 0.5


def test_ctrl_c_copies_whole_values_not_the_cut_text(qtbot, tmp_path: Path) -> None:
    """Review REG3-2: a long WKT cell must paste whole."""
    wkt = "POLYGON((" + ", ".join("{0} {0}".format(i) for i in range(1_000)) + "))"
    viewer = shown(qtbot, TableViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "wkt.csv", 'id,wkt\n7,"' + wkt + '"\n'))
    assert viewer.shown_rows()[0][1].endswith("characters; the whole value is in the file)")
    view = viewer.view
    view.setCurrentIndex(view.model().index(0, 1))
    view.setFocus()
    QTest.keyClick(view, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    assert QApplication.clipboard().text() == wkt
    view.selectAll()
    assert viewer.copy_selection() == "7\t" + wkt


def test_a_multi_cell_copy_pastes_into_a_spreadsheet(qtbot, tmp_path: Path) -> None:
    """Round 4: values with tabs or line breaks are quoted; cells left out
    of a rectangle stay empty; an empty cell is copied as empty."""
    viewer = shown(qtbot, TableViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "c.csv", 'a,b\n"x\ty","line1\nline2"\nz,\n'))
    model, selection = viewer.view.model(), viewer.view.selectionModel()
    flags = selection.SelectionFlag.Select
    for row, column in ((0, 0), (0, 1), (1, 0)):
        selection.select(model.index(row, column), flags)
    assert viewer.copy_selection() == '"x\ty"\t"line1\nline2"\nz\t'
    selection.clearSelection()
    QApplication.clipboard().setText("old")
    viewer.view.setCurrentIndex(model.index(1, 1))
    selection.clearSelection()
    assert viewer.copy_selection() == ""
    assert QApplication.clipboard().text() == ""


def test_ctrl_c_in_the_json_tree_copies_the_whole_value(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, RecordViewer())
    blob = "B" * 3_000
    load_and_wait(qtbot, viewer, write(tmp_path / "b.json", json.dumps({"blob": blob})))
    viewer.tree.setCurrentItem(viewer.tree.topLevelItem(0))
    viewer.tree.setFocus()
    QTest.keyClick(viewer.tree, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    assert QApplication.clipboard().text() == json.dumps(blob)


def test_a_short_cell_has_its_tooltip_too(qtbot, tmp_path: Path) -> None:
    """Review REG3-3: a short cell in a narrow column is elided as well."""
    viewer = shown(qtbot, TableViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "s.csv", "a,b\nok,1\n"))
    model = viewer.view.model()
    assert model.data(model.index(0, 0), Qt.ItemDataRole.ToolTipRole) == "ok"


def test_a_cell_tooltip_is_shown_as_written(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, TableViewer())
    cell = "<b>bold?</b> and &lt; and a long enough text to get a tooltip"
    load_and_wait(qtbot, viewer, write(tmp_path / "markup.csv", 'note,n\n"' + cell + '",1\n'))
    model = viewer.view.model()
    tip = model.data(model.index(0, 0), Qt.ItemDataRole.ToolTipRole)
    assert "&lt;b&gt;bold?&lt;/b&gt; and &amp;lt; and" in tip
    assert viewer.shown_rows()[0][0] == cell                     # the cell itself as written


def test_a_file_that_shows_itself_as_utf8_stays_utf8(qtbot, tmp_path: Path) -> None:
    """Review REG-CORRECTNESS-7: a BOM (or UTF-8 text in the head) is never
    thrown away for the locale's encoding because of one stray byte later."""
    rows = "".join("{0},Montr\u00e9al {1}\n".format(i, "p" * 30) for i in range(2_000))
    body = ("\ufeffn,place\n" + rows).encode("utf-8") + b"2000,caf\xe9\n"
    path = tmp_path / "bom.csv"
    path.write_bytes(body)
    viewer = shown(qtbot, TableViewer())
    load_and_wait(qtbot, viewer, path)
    assert viewer.header_labels() == ["n", "place"]
    assert viewer.shown_rows()[0][1].startswith("Montr\u00e9al")
    assert viewer.shown_rows()[-1] == ["2000", "caf\ufffd"]


def test_a_bom_decides_even_with_a_bad_byte_in_the_head(qtbot, tmp_path: Path) -> None:
    """Review REG3-5: a small 'CSV UTF-8' export with one stray byte."""
    path = tmp_path / "small_bom.csv"
    path.write_bytes(b"\xef\xbb\xbfnom,ville\n" + "Montr\u00e9al,Qu\u00e9bec\n".encode("utf-8") + b"caf\xe9,x\n")
    viewer = shown(qtbot, TableViewer())
    load_and_wait(qtbot, viewer, path)
    assert viewer.header_labels() == ["nom", "ville"]
    assert viewer.shown_rows() == [["Montr\u00e9al", "Qu\u00e9bec"], ["caf\ufffd", "x"]]


def test_a_non_ascii_byte_cut_at_the_head_edge_is_no_evidence_of_utf8(qtbot, tmp_path: Path) -> None:
    """Review REG3-4: a cp1252 byte in the head's last 3 bytes."""
    encoding = locale.getpreferredencoding(False)
    if encoding.replace("-", "").lower() in ("utf8", "utf8sig"):
        pytest.skip("the locale encoding is UTF-8 here")
    ascii_rows = "n,v\n" + "".join("{0},{1}\n".format(i, "a" * 20) for i in range(5_000))
    head = ascii_rows.encode("ascii")[: _common.SNIFF_BYTES - 6]
    head = head[: head.rfind(b"\n") + 1]
    pad = b"x" * (_common.SNIFF_BYTES - 8 - len(head)) + b"\n"
    body = head + pad + "1,caf\u00e9\n2,Montr\u00e9al\n".encode(encoding)
    assert body.index(b"\xe9") == _common.SNIFF_BYTES - 2              # in the head's last 3 bytes
    path = tmp_path / "edge.csv"
    path.write_bytes(body)
    viewer = shown(qtbot, TableViewer())
    load_and_wait(qtbot, viewer, path)
    assert viewer.table_data().encoding == encoding
    assert viewer.shown_rows()[-1] == ["2", "Montr\u00e9al"]


def test_a_late_non_utf8_byte_switches_the_whole_table_to_the_locale(qtbot, tmp_path: Path) -> None:
    """Review VIEWERS-7: the encoding is not chosen from the first 64 KB only."""
    encoding = locale.getpreferredencoding(False)
    if encoding.replace("-", "").lower() in ("utf8", "utf8sig"):
        pytest.skip("the locale encoding is UTF-8 here")
    rows = "".join("{0},{1}\n".format(i, "p" * 40) for i in range(2_000))  # 90 KB of ASCII
    path = tmp_path / "late.csv"
    path.write_bytes(("n,place\n" + rows + "2000,Montr\u00e9al\n").encode(encoding))
    viewer = shown(qtbot, TableViewer())
    load_and_wait(qtbot, viewer, path)
    assert viewer.table_data().encoding == encoding
    assert viewer.shown_rows()[-1] == ["2000", "Montr\u00e9al"]


def test_a_locale_encoded_file_and_a_bom_read_cleanly(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, TableViewer())
    encoding = locale.getpreferredencoding(False)   # what the engines write with by default
    load_and_wait(qtbot, viewer, write(tmp_path / "cp.csv", "nom,lieu\nb\u00e9ton,Montr\u00e9al\n", encoding))
    assert viewer.shown_rows() == [["b\u00e9ton", "Montr\u00e9al"]]
    load_and_wait(qtbot, viewer, write(tmp_path / "bom.csv", "﻿x,y\n1,2\n"))
    assert viewer.header_labels() == ["x", "y"]


@pytest.fixture()
def small_field_limit():
    """csv's field limit is process-wide: lower it for one test, then restore."""
    previous = csv.field_size_limit()
    csv.field_size_limit(1_000)
    yield 1_000
    csv.field_size_limit(previous)


def test_an_unreadable_table_shows_a_one_line_reason(qtbot, tmp_path: Path, small_field_limit) -> None:
    huge_field = "a\n" + '"' + "z" * 2_000 + '"\n'             # above the (lowered) limit
    viewer = shown(qtbot, TableViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "bad.csv", huge_field))
    assert viewer.state() == "failed"
    assert viewer.message_text().startswith("Cannot read bad.csv: ")
    assert is_one_line(viewer.message_text())


@pytest.mark.skipif(sys.platform != "win32", reason="a sharing lock is a Windows feature")
def test_a_table_locked_by_another_program_shows_a_one_line_reason(qtbot, tmp_path: Path) -> None:
    import ctypes
    from ctypes import wintypes

    path = write(tmp_path / "locked.csv", "a,b\n1,2\n")
    create = ctypes.windll.kernel32.CreateFileW
    create.restype = wintypes.HANDLE
    handle = create(str(path), 0x80000000, 0, None, 3, 0x80, None)   # GENERIC_READ, no sharing
    assert handle not in (None, wintypes.HANDLE(-1).value)
    try:
        viewer = shown(qtbot, TableViewer())
        load_and_wait(qtbot, viewer, path)
        assert viewer.state() == "failed"
        assert viewer.message_text().startswith("Cannot read locked.csv: ")
        assert is_one_line(viewer.message_text())
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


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
    assert viewer.status_text().startswith("JSON  \u00b7  ")
    assert not viewer.raw_filled() and viewer.raw.toPlainText() == ""   # filled when shown
    viewer.tabs.setCurrentIndex(1)
    assert viewer.raw_filled() and viewer.raw.toPlainText() == text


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
    assert viewer.status_text().startswith("JSON lines  \u00b7  ")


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
    assert TEXT_HEAD_BYTES == 1024 * 1024
    assert len(viewer.raw.toPlainText()) == TEXT_HEAD_BYTES      # only the head
    assert viewer.status_text().startswith("JSON  \u00b7  showing the first 1.0 MB of ")
    assert viewer.open_button.isEnabled()


def test_a_long_value_is_cut_in_its_cell_but_not_changed(qtbot, tmp_path: Path) -> None:
    """Review VIEWERS-3: Qt measures a cell's whole text on every paint."""
    blob = "A" * 50_000
    viewer = shown(qtbot, RecordViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "blob.json", json.dumps({"blob": blob, "k": 1})))
    item = viewer.tree.topLevelItem(0)
    assert item.text(1).startswith('"' + "A" * (VALUE_MAX_CHARS - 1))
    assert item.text(1).endswith("... (50,002 characters; the whole value is in the file)")
    assert len(item.text(1)) < VALUE_MAX_CHARS + 80
    assert len(item.toolTip(1)) == 2_000
    line = json.dumps({"blob": blob, "k": 1})
    assert viewer.raw_text() == line[:LINE_MAX_CHARS] + " ... [line cut on screen: {0:,} characters]".format(len(line))
    assert "1 line longer than 10,000 characters cut on screen" in viewer.status_text()


def test_the_more_row_does_not_send_the_operator_to_raw(qtbot, tmp_path: Path) -> None:
    """Review REG3-6: Raw cuts long lines, so it cannot show 'the rest'."""
    viewer = shown(qtbot, RecordViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "many.json", json.dumps(list(range(1_200)))))
    more = viewer.tree.invisibleRootItem().child(TREE_MAX_CHILDREN)
    assert (more.text(0), more.text(1)) == ("... 200 more", "Open externally shows them all")


def test_lines_are_counted_the_way_the_text_box_draws_them() -> None:
    """Review REG3-7: CR-only files and CRLF line lengths."""
    cr_only = "\r".join("line {0}".format(i) for i in range(3_000))
    assert cut_long_lines(cr_only) == (cr_only, 0)
    crlf = "y" * LINE_MAX_CHARS + "\r\nshort\r\n"
    assert cut_long_lines(crlf) == (crlf, 0)                     # exactly the limit: not cut
    long_crlf = "z" * (LINE_MAX_CHARS + 5) + "\r\nnext"
    shown_text, cut = cut_long_lines(long_crlf)
    assert cut == 1
    assert shown_text == "z" * LINE_MAX_CHARS + " ... [line cut on screen: 10,005 characters]\r\nnext"


def test_an_escaped_tooltip_keeps_one_break_per_line_break() -> None:
    """Review REG3-10: CRLF used to give double line spacing."""
    tip = plain_tooltip("first\r\nR&D second\rthird\nfourth")
    assert "\r" not in tip
    assert tip.count("<br>") == 3


def test_the_operators_key_column_width_is_kept(qtbot, tmp_path: Path) -> None:
    """Review REG3-8: expanding a node snapped the dragged column back."""
    viewer = shown(qtbot, RecordViewer(), 900, 500)
    data = {"set_{0}".format(i): {"inner_key_{0}".format(j): j for j in range(3)} for i in range(3)}
    load_and_wait(qtbot, viewer, write(tmp_path / "sets.json", json.dumps(data)))
    viewer.tree.header().resizeSection(0, 420)                    # the operator drags it
    viewer.tree.topLevelItem(0).setExpanded(True)
    assert viewer.tree.columnWidth(0) == 420


def test_only_the_children_shown_are_built() -> None:
    """Review REG-CONFORMANCE-9: the viewer test alone did not prove it."""
    entries, total = _children(list(range(300_000)))
    assert len(entries) == TREE_MAX_CHILDREN and total == 300_000
    entries, total = _children({str(i): i for i in range(5_000)})
    assert len(entries) == TREE_MAX_CHILDREN and total == 5_000


def test_raw_stays_empty_when_the_next_file_opens_on_the_tree(qtbot, tmp_path: Path) -> None:
    """Review REG-CORRECTNESS-3: Raw left current by one file was filled with
    the next file's text before the Tree was shown."""
    viewer = shown(qtbot, RecordViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "a.json", '{"a": 1}'))
    viewer.tabs.setCurrentIndex(1)                               # the operator looks at Raw
    load_and_wait(qtbot, viewer, write(tmp_path / "b.json", '{"b": 2}'))
    assert viewer.tabs.currentIndex() == 0
    assert not viewer.raw_filled() and viewer.raw.toPlainText() == ""


def test_a_long_line_of_text_is_cut_on_screen_and_the_window_stays_free(qtbot, tmp_path: Path) -> None:
    """Review REG-CORRECTNESS-2: a text box repaints a multi-megabyte line in
    seconds; lines over LINE_MAX_CHARS are cut and say how long they are."""
    path = write(tmp_path / "one_line.log", "x" * 3_000_000 + "\nsecond line\n")
    viewer = shown(qtbot, TextViewer())
    load_and_wait(qtbot, viewer, path)
    first, second = viewer.text().split("\n")[:2]
    assert first == "x" * LINE_MAX_CHARS + " ... [line cut on screen: 3,000,000 characters]"
    assert second == "second line"
    assert "1 line longer than 10,000 characters cut on screen" in viewer.status_text()
    started = time.perf_counter()
    viewer.edit.viewport().repaint()
    assert time.perf_counter() - started < 0.5


def test_open_externally_says_when_it_did_nothing(qtbot, tmp_path: Path, monkeypatch) -> None:
    told: list[str] = []
    from lithocloud.ui.viewers import figure, record, table

    for module in (figure, record, table):
        monkeypatch.setattr(module.QMessageBox, "warning", lambda parent, title, text: told.append(text))
    monkeypatch.setattr(file_actions, "open_externally", lambda path: False)
    png = make_png(tmp_path / "gone.png")
    for viewer, path in ((FigureViewer(), png), (TableViewer(), write(tmp_path / "t.csv", "a,b\n1,2\n")),
                         (TextViewer(), write(tmp_path / "n.md", "note"))):
        shown(qtbot, viewer)
        load_and_wait(qtbot, viewer, path)
        viewer.open_button.click()
    assert told == [file_actions.OPEN_FAILED_TEXT] * 3


def test_the_key_column_grows_for_deeper_keys(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, RecordViewer(), 900, 500)
    deep = {"a": {"a_rather_long_inner_key_name": 1}}
    load_and_wait(qtbot, viewer, write(tmp_path / "deep.json", json.dumps(deep)))
    before = viewer.tree.columnWidth(0)
    assert before >= 160
    viewer.tree.topLevelItem(0).setExpanded(True)
    assert viewer.tree.columnWidth(0) >= before
    assert viewer.tree.columnWidth(0) >= viewer.tree.fontMetrics().horizontalAdvance("a_rather_long_inner_key_name")


def test_a_huge_top_level_array_builds_only_the_shown_children(qtbot, tmp_path: Path) -> None:
    viewer = shown(qtbot, RecordViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "many.json", json.dumps(list(range(300_000)))))
    root = viewer.tree.invisibleRootItem()
    assert root.childCount() == TREE_MAX_CHILDREN + 1
    assert root.child(TREE_MAX_CHILDREN).text(0) == "... 299,000 more"


def test_a_json_line_with_a_unicode_line_separator_stays_one_line(qtbot, tmp_path: Path) -> None:
    """Review VIEWERS-6: JSON lines end in \\n only."""
    lines = json.dumps({"note": "first\u2028second", "n": 1}, ensure_ascii=False) + "\n" + '{"n": 2}\r\n'
    viewer = shown(qtbot, RecordViewer())
    load_and_wait(qtbot, viewer, write(tmp_path / "sep.jsonl", lines))
    assert tree_rows(viewer) == [("line 1", "{...} 2 keys"), ("line 2", "{...} 1 key")]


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
    assert len(viewer.text()) == TEXT_HEAD_BYTES
    assert viewer.status_text().startswith("showing the first 1.0 MB of ")
    exact = write(tmp_path / "exact.log", "")
    exact.write_bytes((b"z" * 127 + b"\n") * (TEXT_MAX_BYTES // 128))   # exactly the limit
    load_and_wait(qtbot, viewer, exact)
    assert len(viewer.text()) == TEXT_MAX_BYTES                          # shown whole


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


def test_a_txt_that_breaks_as_a_table_falls_back_to_text(qtbot, tmp_path: Path, small_field_limit) -> None:
    """Review VIEWERS-4: the first 50 lines look like a table, a later quote
    runs past the field limit - the file is shown as text, not as an error."""
    text = "a,b\n" * 60 + '"' + "q" * 3_000 + "\n"
    viewer = shown(qtbot, FileViewer())
    show_and_wait(qtbot, viewer, write(tmp_path / "stray.txt", text), "report")
    assert viewer.kind() == "text"
    assert viewer.viewer("text").text() == text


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
    opened_paths = spy_on_reads(monkeypatch)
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


def test_a_cloudcompare_start_that_fails_says_so(qtbot, tmp_path: Path, monkeypatch) -> None:
    las = write(tmp_path / "c.las", "LASF")
    monkeypatch.setattr(file_actions, "cloudcompare_available", lambda: True)
    monkeypatch.setattr(file_actions, "open_in_cloudcompare", lambda path: False)
    viewer = shown(qtbot, FileViewer())
    show_and_wait(qtbot, viewer, las, "pointcloud")
    info = viewer.viewer("info")
    info.cloudcompare_button.click()
    assert info.problem_text() == CLOUDCOMPARE_FAILED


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
