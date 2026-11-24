"""Table viewer: a read-only grid for .csv / .tsv / .txt tables (amendment A9).

The first row is the header. The delimiter is chosen from the file's first
lines. Values are shown exactly as written - no formatting, no units, no
meaning; sorting compares two cells as numbers only when both read as numbers,
and never changes what is shown. A 0-byte file shows "empty table"; above
TABLE_MAX_ROWS rows the grid holds the first ones and says how many there are.

Everything that touches every row - parsing, counting, measuring the column
widths - runs on the worker thread; the GUI thread only hands the rows to the
model (review VIEWERS-1). A cell longer than VALUE_MAX_CHARS is cut on screen
and says how long it is (sorting still compares the whole value).
"""

from __future__ import annotations

import csv
import locale
import math
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QAbstractTableModel, QEvent, QModelIndex, QObject, Qt, Signal
from PySide6.QtGui import QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from .. import file_actions
from ._common import (
    SNIFF_BYTES,
    SNIFF_LINES,
    TABLE_MAX_CHARS,
    TABLE_MAX_ROWS,
    TABLE_SIZED_ROWS,
    BackgroundRead,
    ReadFailed,
    cell_text,
    decode_head,
    plain_tooltip,
)

__all__ = ["DELIMITERS", "TableData", "TableViewer", "read_table", "sniff_delimiter"]

#: Candidate delimiters, in the order a tie is broken after the extension's.
DELIMITERS = (",", "\t", ";", "|")
_DELIMITER_NAMES = {",": "comma", "\t": "tab", ";": "semicolon", "|": "vertical bar"}
#: how often (rows) a long read looks whether a newer file replaced it
_CANCEL_CHECK_EVERY = 1_000
#: a column is never sized wider than this many characters (the operator can
#: drag it wider), and at most this many columns are sized
_WIDTH_CHARS = 50
_SIZED_COLUMNS = 1_000

# One cell may be as long as the grid's whole character budget (review
# VIEWERS-4: the csv module's default limit, 131,072, made files with one long
# cell "unreadable"). The limit is process-wide; it is only ever raised.
if csv.field_size_limit() < TABLE_MAX_CHARS:
    csv.field_size_limit(TABLE_MAX_CHARS)


@dataclass
class TableData:
    """What the worker read: the header, the rows shown, how many there are."""

    header: list[str] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)
    total_rows: int = 0
    delimiter: str = ","
    empty: bool = False          # a 0-byte file
    not_table: bool = False      # a .txt whose lines do not split as a table
    capped_by_chars: bool = False
    cancelled: bool = False
    encoding: str = "utf-8-sig"
    #: per column, the widest of the header and the first TABLE_SIZED_ROWS
    #: rows, in characters (at most _WIDTH_CHARS)
    widths: list[int] = field(default_factory=list)

    @property
    def columns(self) -> int:
        widest = max((len(row) for row in self.rows), default=0)
        return max(len(self.header), widest)

    @property
    def capped(self) -> bool:
        return len(self.rows) < self.total_rows


def sniff_delimiter(lines: list[str], default: str = ",") -> tuple[str, bool]:
    """``(delimiter, consistent)`` from a file's first non-empty lines.

    Each candidate splits the lines (quotes respected); its score is how many
    lines give its most common field count, counted only when that count is
    at least 2. The best score wins; a tie goes to *default*, then to the
    order of DELIMITERS. *consistent* is true when at least two lines were
    seen and every one splits into the same number (2 or more) of fields -
    what makes a .txt a table. No candidate splitting anything: *default*,
    not consistent.
    """
    best: tuple[int, int, int] | None = None
    best_delimiter, consistent = default, False
    order = [default] + [d for d in DELIMITERS if d != default]
    for rank, delimiter in enumerate(order):
        try:
            counts = [len(row) for row in csv.reader(lines, delimiter=delimiter)]
        except csv.Error:
            continue
        if not counts:
            continue
        modal, agree = Counter(counts).most_common(1)[0]
        if modal < 2:
            continue
        score = (agree, modal, -rank)
        if best is None or score > best:
            best = score
            best_delimiter = delimiter
            consistent = len(counts) >= 2 and agree == len(counts)
    return best_delimiter, consistent


def _sample_lines(text: str, *, complete: bool) -> list[str]:
    lines = text.splitlines()
    if not complete and lines:
        lines = lines[:-1]  # cut mid-line by the head size
    return [line for line in lines if line.strip()][:SNIFF_LINES]


def _parse(
    path: Path,
    *,
    encoding: str,
    errors: str,
    delimiter: str,
    max_rows: int,
    max_chars: int,
    cancelled: Callable[[], bool],
) -> TableData:
    data = TableData(delimiter=delimiter, encoding=encoding)
    used = 0
    extra = 0
    have_header = False
    seen = 0
    with open(path, "r", encoding=encoding, errors=errors, newline="") as handle:
        for row in csv.reader(handle, delimiter=delimiter):
            seen += 1
            if seen % _CANCEL_CHECK_EVERY == 0 and cancelled():
                data.cancelled = True
                break
            if not row:
                continue  # a completely empty line
            if not have_header:
                data.header = row
                have_header = True
                used = sum(len(cell) for cell in row) + len(row)
                continue
            if len(data.rows) < max_rows and not data.capped_by_chars:
                cost = sum(len(cell) for cell in row) + len(row)
                if used + cost <= max_chars:
                    data.rows.append(row)
                    used += cost
                    continue
                data.capped_by_chars = True
            extra += 1
    data.total_rows = len(data.rows) + extra
    return data


def _widths(data: TableData) -> list[int]:
    widths = [len(cell) for cell in data.header]
    for row in data.rows[:TABLE_SIZED_ROWS]:
        for column, cell in enumerate(row):
            if column >= len(widths):
                widths.append(len(cell))
            elif len(cell) > widths[column]:
                widths[column] = len(cell)
    columns = data.columns
    widths.extend([0] * (columns - len(widths)))
    return [min(width, _WIDTH_CHARS) for width in widths[:_SIZED_COLUMNS]]


def read_table(
    path: Path,
    *,
    require_table: bool = False,
    max_rows: int = TABLE_MAX_ROWS,
    max_chars: int = TABLE_MAX_CHARS,
    cancelled: Callable[[], bool] = lambda: False,
) -> TableData:
    """Read *path* for the grid (runs on the worker thread).

    *require_table* (a .txt) returns ``not_table`` when the first lines do not
    split consistently, or when the file does not parse as a table at all.
    Completely empty lines are skipped; a row shorter than the widest is
    padded only on screen. Encoding: a file that shows itself as UTF-8 in its
    first 64 KB (a BOM, or non-ASCII text that decodes as UTF-8) is read as
    UTF-8, a stray bad byte becoming U+FFFD; a file whose first 64 KB are
    plain ASCII is read as strict UTF-8 and, at the first byte that is not,
    again in the locale's encoding (reviews VIEWERS-7, REG-CORRECTNESS-7). A
    head that is not UTF-8 is read in the locale's encoding. Raises OSError /
    csv.Error, which the background read turns into a one-line reason.
    """
    path = Path(path)
    size = path.stat().st_size
    if size == 0:
        return TableData(empty=True)
    with open(path, "rb") as handle:
        head = handle.read(SNIFF_BYTES)
    complete = len(head) >= size
    text, encoding = decode_head(head, complete=complete)
    default = "\t" if path.suffix.lower() == ".tsv" else ","
    delimiter, consistent = sniff_delimiter(_sample_lines(text, complete=complete), default)
    if require_table and not consistent:
        return TableData(not_table=True, delimiter=delimiter)

    options = dict(delimiter=delimiter, max_rows=max_rows, max_chars=max_chars, cancelled=cancelled)
    # a character cut at the end of the head is no evidence (review REG3-4)
    evidence = head if complete else head[:-3]
    shows_utf8 = head.startswith(b"\xef\xbb\xbf") or any(byte >= 0x80 for byte in evidence)
    try:
        if encoding == "utf-8-sig" and not shows_utf8:
            try:
                data = _parse(path, encoding=encoding, errors="strict", **options)
            except UnicodeDecodeError:
                data = _parse(
                    path, encoding=locale.getpreferredencoding(False), errors="replace", **options
                )
        else:
            data = _parse(path, encoding=encoding, errors="replace", **options)
    except csv.Error:
        if require_table:  # a .txt that only looked like a table
            return TableData(not_table=True, delimiter=delimiter)
        raise
    data.widths = _widths(data)
    return data


# --------------------------------------------------------------------------- #
# Model
# --------------------------------------------------------------------------- #


def _sort_key(text: str) -> tuple[int, Any]:
    """Numbers before text; a number compares by value, text by its letters.
    Used for ordering only - the cell still shows exactly its text."""
    try:
        number = float(text)
    except (TypeError, ValueError):
        return (1, str(text).casefold())
    if math.isfinite(number):
        return (0, number)
    return (1, str(text).casefold())


class _TableModel(QAbstractTableModel):
    """The rows read, in file order until a column is sorted. Sorting reorders
    an index list in one Python sort (review VIEWERS-1: a QSortFilterProxyModel
    with a Python lessThan cost a Python call per comparison)."""

    def __init__(self, data: TableData, parent=None) -> None:
        super().__init__(parent)
        self._header = data.header
        self._rows = data.rows
        self._columns = data.columns
        self._order = list(range(len(self._rows)))

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else self._columns

    def _cell(self, source_row: int, column: int) -> str:
        row = self._rows[source_row]
        return row[column] if column < len(row) else ""

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            return cell_text(self._cell(self._order[index.row()], index.column()))
        if role == Qt.ItemDataRole.ToolTipRole:
            text = self._cell(self._order[index.row()], index.column())
            return plain_tooltip(text[:2_000]) if text else None
        return None

    def full_cell(self, row: int, column: int) -> str:
        """The whole value of the cell shown at *row*, never cut."""
        return self._cell(self._order[row], column)

    def headerData(  # noqa: N802
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return cell_text(self._header[section]) if section < len(self._header) else ""
        if 0 <= section < len(self._order):
            return str(self._order[section] + 1)  # the row's place in the file
        return None

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        self.layoutAboutToBeChanged.emit()
        persistent = self.persistentIndexList()
        sources = [(self._order[index.row()], index.column()) for index in persistent]
        if column < 0 or column >= self._columns:
            self._order = list(range(len(self._rows)))
        else:
            keys = [_sort_key(self._cell(row, column)) for row in range(len(self._rows))]
            self._order = sorted(
                range(len(self._rows)),
                key=keys.__getitem__,
                reverse=order == Qt.SortOrder.DescendingOrder,  # stable either way
            )
        place = {source: position for position, source in enumerate(self._order)}
        self.changePersistentIndexList(
            persistent, [self.index(place[source], column_) for source, column_ in sources]
        )
        self.layoutChanged.emit()


# --------------------------------------------------------------------------- #
# Widget
# --------------------------------------------------------------------------- #


def _tsv_field(value: str) -> str:
    if any(ch in value for ch in "\t\n\r\""):
        return '"' + value.replace('"', '""') + '"'
    return value


class _CopyWholeValues(QObject):
    """Ctrl+C on the grid copies the cells' whole values."""

    def __init__(self, viewer: "TableViewer") -> None:
        super().__init__(viewer)
        self._viewer = viewer

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt override
        if event.type() == QEvent.Type.KeyPress and event.matches(QKeySequence.StandardKey.Copy):
            self._viewer.copy_selection()
            return True
        return False


class TableViewer(QWidget):
    """Shows one table. ``load(path)`` reads on a worker thread; ``loaded`` is
    emitted when the read has ended. With ``require_table`` (a .txt) a file
    that is not a table emits ``not_a_table`` instead, for the caller to show
    it as text."""

    loaded = Signal()
    not_a_table = Signal(object)  # Path

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._path: Path | None = None
        self._state = "empty"
        self._data: TableData | None = None
        self._read = BackgroundRead(self)
        self._read.finished.connect(self._on_read)

        self.status_label = QLabel("", self)
        self.status_label.setWordWrap(True)
        # a long status must wrap, never widen the window's middle zone
        self.status_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.open_button = QPushButton("Open externally", self)
        self.open_button.setToolTip("Open the file with the program Windows uses for it")
        self.open_button.clicked.connect(self.open_externally)
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.addWidget(self.status_label, 1)
        bar.addWidget(self.open_button)

        self.view = QTableView(self)
        self.view.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        self.view.setAlternatingRowColors(True)
        self.view.setWordWrap(False)
        self.view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.view.horizontalHeader().setSortIndicatorShown(True)
        # Ctrl+C copies the whole values, never the cut text on screen
        # (review REG3-2: a long WKT cell must paste whole)
        self._copy_filter = _CopyWholeValues(self)
        self.view.installEventFilter(self._copy_filter)
        self._model = _TableModel(TableData(), self)
        self.view.setModel(self._model)

        self.message = QLabel("", self)
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)
        self._stack = QStackedWidget(self)
        self._stack.addWidget(self.message)
        self._stack.addWidget(self.view)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(bar)
        layout.addWidget(self._stack, 1)
        self.open_button.setEnabled(False)

    # -- public ------------------------------------------------------------- #

    def load(self, path: Path, *, require_table: bool = False) -> None:
        self._path = Path(path)
        self._state = "loading"
        self._data = None
        self._set_model(None)
        self.status_label.setText("")
        self._show_message("Reading {0}...".format(self._path.name))
        self.open_button.setEnabled(True)
        path_now = self._path
        self._read.start(
            lambda cancelled: read_table(path_now, require_table=require_table, cancelled=cancelled)
        )

    def clear(self) -> None:
        self._read.cancel()
        self._path = None
        self._state = "empty"
        self._data = None
        self._set_model(None)
        self.status_label.setText("")
        self._show_message("")
        self.open_button.setEnabled(False)

    def state(self) -> str:
        """'empty', 'loading', 'ready', 'failed' or 'not_table'."""
        return self._state

    def table_data(self) -> TableData | None:
        return self._data

    def message_text(self) -> str:
        return self.message.text()

    def status_text(self) -> str:
        return self.status_label.text()

    def path(self) -> Path | None:
        return self._path

    def shown_rows(self) -> list[list[str]]:
        """The rows as the grid shows them now (sorted or not), padded."""
        model = self.view.model()
        return [
            [model.data(model.index(r, c)) for c in range(model.columnCount())]
            for r in range(model.rowCount())
        ]

    def header_labels(self) -> list[str]:
        model = self.view.model()
        return [model.headerData(c, Qt.Orientation.Horizontal) for c in range(model.columnCount())]

    def copy_selection(self) -> str | None:
        """Put the selected cells' whole values on the clipboard and return
        the text: one cell as it is; several as tab-separated rows over their
        bounding rectangle (cells left out are empty), a value holding a tab,
        a line break or a quote quoted, as spreadsheets paste it."""
        indexes = self.view.selectedIndexes()
        if not indexes:
            current = self.view.currentIndex()
            indexes = [current] if current.isValid() else []
        if not indexes:
            return None
        if len(indexes) == 1:
            text = self._model.full_cell(indexes[0].row(), indexes[0].column())
        else:
            cells = {(i.row(), i.column()) for i in indexes}
            rows = range(min(r for r, _c in cells), max(r for r, _c in cells) + 1)
            columns = range(min(c for _r, c in cells), max(c for _r, c in cells) + 1)
            text = "\n".join(
                "\t".join(
                    _tsv_field(self._model.full_cell(r, c)) if (r, c) in cells else ""
                    for c in columns
                )
                for r in rows
            )
        QGuiApplication.clipboard().setText(text)
        return text

    def open_externally(self) -> bool:
        done = self._path is not None and file_actions.open_externally(self._path)
        if not done:
            QMessageBox.warning(self, "Open externally", file_actions.OPEN_FAILED_TEXT)
        return done

    # -- internals ---------------------------------------------------------- #

    def _on_read(self, result) -> None:
        name = self._path.name if self._path else ""
        if isinstance(result, ReadFailed):
            self._state = "failed"
            self._show_message("Cannot read {0}: {1}".format(name, result.reason))
            self.loaded.emit()
            return
        self._data = result
        if result.not_table:
            self._state = "not_table"
            self.not_a_table.emit(self._path)
            self.loaded.emit()
            return
        if result.empty:
            self._state = "ready"
            self._show_message("empty table")
            self.status_label.setText("empty table (0 bytes)")
            self.loaded.emit()
            return
        self._state = "ready"
        self._set_model(result)
        self._stack.setCurrentWidget(self.view)
        self.status_label.setText(self._status(result))
        self.loaded.emit()

    @staticmethod
    def _status(data: TableData) -> str:
        if data.capped:
            parts = ["showing {0:,} of {1:,} rows".format(len(data.rows), data.total_rows)]
            if data.capped_by_chars:
                parts[0] += " (the grid holds at most {0:,} characters)".format(TABLE_MAX_CHARS)
            parts.append("Open externally shows the whole file")
        else:
            parts = ["{0:,} row{1}".format(data.total_rows, "" if data.total_rows == 1 else "s")]
        if data.cancelled:
            parts.append("counting stopped")
        parts.append("{0}-separated".format(_DELIMITER_NAMES.get(data.delimiter, repr(data.delimiter))))
        parts.append("click a column header to sort")
        return "  ·  ".join(parts)

    def _set_model(self, data: TableData | None) -> None:
        self.view.setSortingEnabled(False)
        old, old_selection = self._model, self.view.selectionModel()
        self._model = _TableModel(data if data is not None else TableData(), self)
        self.view.setModel(self._model)
        old.deleteLater()
        if old_selection is not None:
            old_selection.deleteLater()  # setModel leaves the old one behind
        # file order first: no column is sorted until the operator clicks one
        self.view.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self.view.setSortingEnabled(True)
        if data is not None and data.widths:
            metrics = self.view.fontMetrics()
            char = max(metrics.averageCharWidth(), metrics.horizontalAdvance("0"))
            for column, width in enumerate(data.widths):
                self.view.setColumnWidth(column, max(width, 3) * char + 16)

    def _show_message(self, text: str) -> None:
        self.message.setText(text)
        self._stack.setCurrentWidget(self.message)
