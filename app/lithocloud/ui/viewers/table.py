"""Table viewer: a read-only grid for .csv / .tsv / .txt tables (amendment A9).

The first row is the header. The delimiter is chosen from the file's first
lines. Values are shown exactly as written - no formatting, no units, no
meaning; sorting compares two cells as numbers only when both read as numbers,
and never changes what is shown. A 0-byte file shows "empty table"; above
TABLE_MAX_ROWS rows the grid holds the first ones and says how many there are.
"""

from __future__ import annotations

import csv
import math
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QStackedWidget,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from .. import file_actions
from ._common import (
    SNIFF_BYTES,
    SNIFF_LINES,
    TABLE_MAX_BYTES,
    TABLE_MAX_ROWS,
    BackgroundRead,
    ReadFailed,
    decode_head,
)

__all__ = ["DELIMITERS", "TableData", "TableViewer", "read_table", "sniff_delimiter"]

#: Candidate delimiters, in the order a tie is broken after the extension's.
DELIMITERS = (",", "\t", ";", "|")
_DELIMITER_NAMES = {",": "comma", "\t": "tab", ";": "semicolon", "|": "vertical bar"}
_COUNT_CHECK_EVERY = 10_000


@dataclass
class TableData:
    """What the worker read: the header, the rows shown, how many there are."""

    header: list[str] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)
    total_rows: int = 0
    delimiter: str = ","
    empty: bool = False          # a 0-byte file
    not_table: bool = False      # a .txt whose lines do not split consistently
    capped_by_bytes: bool = False
    cancelled: bool = False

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
        counts = [len(row) for row in csv.reader(lines, delimiter=delimiter)]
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


def read_table(
    path: Path,
    *,
    require_table: bool = False,
    max_rows: int = TABLE_MAX_ROWS,
    max_bytes: int = TABLE_MAX_BYTES,
    cancelled: Callable[[], bool] = lambda: False,
) -> TableData:
    """Read *path* for the grid (runs on the worker thread).

    *require_table* (a .txt) returns ``not_table`` when the first lines do not
    split consistently. Completely empty lines are skipped; a row shorter
    than the widest is padded only on screen. Raises OSError / csv.Error,
    which the background read turns into a one-line reason.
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

    data = TableData(delimiter=delimiter)
    used = 0
    extra = 0
    have_header = False
    with open(path, "r", encoding=encoding, errors="replace", newline="") as handle:
        reader = csv.reader(handle, delimiter=delimiter)
        for row in reader:
            if not row:
                continue
            if not have_header:
                data.header = row
                have_header = True
                used = sum(len(cell) for cell in row) + len(row)
                continue
            if len(data.rows) < max_rows and not data.capped_by_bytes:
                cost = sum(len(cell) for cell in row) + len(row)
                if used + cost <= max_bytes:
                    data.rows.append(row)
                    used += cost
                    continue
                data.capped_by_bytes = True
            extra += 1
            if extra % _COUNT_CHECK_EVERY == 0 and cancelled():
                data.cancelled = True
                break
    data.total_rows = len(data.rows) + extra
    return data


# --------------------------------------------------------------------------- #
# Model
# --------------------------------------------------------------------------- #


class _TableModel(QAbstractTableModel):
    def __init__(self, data: TableData, parent=None) -> None:
        super().__init__(parent)
        self._header = data.header
        self._rows = data.rows
        self._columns = data.columns

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else self._columns

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid() or role not in (
            Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole
        ):
            return None
        row = self._rows[index.row()]
        return row[index.column()] if index.column() < len(row) else ""

    def headerData(  # noqa: N802
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return self._header[section] if section < len(self._header) else ""
        return str(section + 1)  # the row's place in the file, kept when sorted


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


class _SortProxy(QSortFilterProxyModel):
    def lessThan(self, left: QModelIndex, right: QModelIndex) -> bool:  # noqa: N802
        source = self.sourceModel()
        return _sort_key(source.data(left)) < _sort_key(source.data(right))


# --------------------------------------------------------------------------- #
# Widget
# --------------------------------------------------------------------------- #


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
        self._proxy = _SortProxy(self)
        self._proxy.setSortRole(Qt.ItemDataRole.DisplayRole)
        self.view.setModel(self._proxy)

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

    def open_externally(self) -> bool:
        return self._path is not None and file_actions.open_externally(self._path)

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
            text = "showing {0:,} of {1:,} rows".format(len(data.rows), data.total_rows)
            if data.capped_by_bytes:
                text += " (the first {0} MB of cells)".format(TABLE_MAX_BYTES // (1024 * 1024))
            text += " - use Open externally for the whole file"
        else:
            text = "{0:,} row{1}".format(data.total_rows, "" if data.total_rows == 1 else "s")
        if data.cancelled:
            text += " (counting stopped)"
        name = _DELIMITER_NAMES.get(data.delimiter, repr(data.delimiter))
        return "{0} - {1}-separated, sorted by clicking a column".format(text, name)

    def _set_model(self, data: TableData | None) -> None:
        self.view.setSortingEnabled(False)
        old = self._proxy.sourceModel()
        model = _TableModel(data if data is not None else TableData(), self)
        self._proxy.setSourceModel(model)
        if old is not None:
            old.deleteLater()
        # file order first: no column is sorted until the operator clicks one
        self._proxy.sort(-1)
        self.view.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self.view.setSortingEnabled(True)
        if data is not None and data.rows and len(data.rows) <= 1_000:
            self.view.resizeColumnsToContents()

    def _show_message(self, text: str) -> None:
        self.message.setText(text)
        self._stack.setCurrentWidget(self.message)
