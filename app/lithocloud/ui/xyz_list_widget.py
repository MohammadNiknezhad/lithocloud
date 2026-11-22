"""The ``xyz_list`` / ``indexed_xyz_list`` form widget: repeatable XYZ rows.

X, Y and Z entry boxes (plus a scan-index spin-box for the indexed variant),
Add / Remove-selected buttons on their own line (so the widget fits the
default engine panel), a table of the rows, a message line, and a hint label
that carries the params file's ``help`` text - the edge_list widget's shape. Values are typed by hand: nothing here ever derives a coordinate
from a point cloud.

Convenience: a whole ``x y z`` triple pasted into the X box (separated by
spaces, commas, semicolons or tabs, e.g. copied from CloudCompare's sensor
properties) is split across X, Y and Z when those two boxes are empty.

Rejected at Add, with a visible message: a non-number, a non-finite number,
and - indexed variant only - a second row for an index that already has one.
The adapter decides what the numbers mean (coordinate frame, index range).
"""

from __future__ import annotations

import math
import re
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

#: Widest index the spin-box offers; the adapter checks the real range.
MAX_INDEX = 999

_VALUE_ROLE = Qt.ItemDataRole.UserRole
_SPLIT = re.compile(r"[\s,;]+")


def _format(number: float) -> str:
    """Shortest text that reads back as exactly *number*."""
    return repr(float(number))


class XyzListWidget(QWidget):
    changed = Signal()

    def __init__(
        self,
        *,
        indexed: bool = False,
        hint: str = "",
        index_label: str = "scan",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._indexed = indexed

        entry = QHBoxLayout()
        self._index: QSpinBox | None = None
        if indexed:
            self._index = QSpinBox(self)
            self._index.setRange(0, MAX_INDEX)
            self._index.setToolTip("{0} index (0 = REF)".format(index_label))
            entry.addWidget(QLabel(index_label, self))
            entry.addWidget(self._index)
        self._x = self._coordinate_edit("X")
        self._y = self._coordinate_edit("Y")
        self._z = self._coordinate_edit("Z")
        for name, edit in (("X", self._x), ("Y", self._y), ("Z", self._z)):
            entry.addWidget(QLabel(name, self))
            entry.addWidget(edit, 1)

        # Add / Remove on their own line keeps the entry row narrow enough for
        # the default engine panel with readable coordinate boxes.
        self._add = QPushButton("Add", self)
        self._add.clicked.connect(self._on_add)
        self._remove = QPushButton("Remove selected", self)
        self._remove.clicked.connect(self._on_remove)
        buttons = QHBoxLayout()
        buttons.addWidget(self._add)
        buttons.addWidget(self._remove)
        buttons.addStretch(1)

        headers = ([index_label] if indexed else []) + ["X", "Y", "Z"]
        self._table = QTableWidget(0, len(headers), self)
        self._table.setHorizontalHeaderLabels(headers)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._table.verticalHeader().setVisible(False)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setMaximumHeight(120)

        self._message = QLabel("", self)
        self._message.setWordWrap(True)
        self._message.setObjectName("xyzListMessage")

        self._hint = QLabel(hint, self)
        self._hint.setWordWrap(True)
        self._hint.setEnabled(False)  # rendered as secondary text
        self._hint.setVisible(bool(hint))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(entry)
        layout.addLayout(buttons)
        layout.addWidget(self._table)
        layout.addWidget(self._message)
        layout.addWidget(self._hint)

    def _coordinate_edit(self, name: str) -> QLineEdit:
        edit = QLineEdit(self)
        edit.setPlaceholderText(name)
        edit.setToolTip(
            "{0}, typed by hand in this cloud's ORIGINAL coordinate system".format(name)
        )
        # wide enough to read a projected coordinate such as 5047900.387
        edit.setMinimumWidth(edit.fontMetrics().horizontalAdvance("-5047900.387") + 12)
        return edit

    # -- value ---------------------------------------------------------------- #

    @property
    def indexed(self) -> bool:
        return self._indexed

    def value(self) -> list[list[Any]]:
        rows: list[list[Any]] = []
        for row in range(self._table.rowCount()):
            rows.append(
                [
                    self._table.item(row, column).data(_VALUE_ROLE)
                    for column in range(self._table.columnCount())
                ]
            )
        return rows

    def set_value(self, rows) -> None:
        self._table.setRowCount(0)
        for row in rows:
            values = list(row)
            if self._indexed:
                self._append_row(values[1:], index=int(values[0]))
            else:
                self._append_row(values)
        self._message.setText("")
        self.changed.emit()

    def entry_state(self) -> dict[str, Any]:
        """What is typed but not added yet: the X / Y / Z boxes and the index
        box. Not part of :meth:`value`; the engine panel carries it across a
        rebuild of the form (amendment A5), so a run that ends while a row is
        being typed does not wipe it or send the index box back to 0."""
        state: dict[str, Any] = {"x": self._x.text(), "y": self._y.text(), "z": self._z.text()}
        if self._index is not None:
            state["index"] = self._index.value()
        return state

    def set_entry_state(self, state: Any) -> None:
        """Put back what :meth:`entry_state` returned; anything else is ignored."""
        if not isinstance(state, dict):
            return
        for key, edit in (("x", self._x), ("y", self._y), ("z", self._z)):
            if isinstance(state.get(key), str):
                edit.setText(state[key])
        index = state.get("index")
        if self._index is not None and isinstance(index, int) and not isinstance(index, bool):
            self._index.setValue(index)

    @property
    def message(self) -> str:
        """The last rejection message ('' when the last Add succeeded)."""
        return self._message.text()

    # -- editing -------------------------------------------------------------- #

    def add_position(self, x: float, y: float, z: float, index: "int | None" = None) -> bool:
        """Append a row; False (with a visible message) when rejected."""
        coordinates = []
        for name, number in (("X", x), ("Y", y), ("Z", z)):
            try:
                value = float(number)
            except (TypeError, ValueError):
                self._message.setText("Rejected: {0} must be a number.".format(name))
                return False
            if not math.isfinite(value):
                self._message.setText("Rejected: {0} must be a finite number.".format(name))
                return False
            coordinates.append(value)
        if self._indexed:
            if index is None or int(index) < 0:
                self._message.setText("Rejected: choose a scan index.")
                return False
            index = int(index)
            for existing in self.value():
                if existing[0] == index:
                    self._message.setText(
                        "Rejected: scan {0} already has a position - remove that row "
                        "first (one position per scan).".format(index)
                    )
                    return False
        self._append_row(coordinates, index=index if self._indexed else None)
        self._message.setText("")
        self.changed.emit()
        return True

    def add_from_text(self, x: str, y: str, z: str, index: "int | None" = None) -> bool:
        """Parse the three boxes (or one pasted triple in X) and add the row."""
        x, y, z = x.strip(), y.strip(), z.strip()
        if x and not y and not z:
            parts = [part for part in _SPLIT.split(x) if part]
            if len(parts) == 3:
                x, y, z = parts
        texts = (("X", x), ("Y", y), ("Z", z))
        for name, text in texts:
            if not text:
                self._message.setText(
                    "Rejected: {0} is empty - type X, Y and Z (or paste 'x y z' into X).".format(name)
                )
                return False
            try:
                float(text)
            except ValueError:
                self._message.setText(
                    "Rejected: {0} {1!r} is not a number (use '.' as the decimal "
                    "point).".format(name, text)
                )
                return False
        return self.add_position(float(x), float(y), float(z), index=index)

    def remove_current(self) -> bool:
        row = self._table.currentRow()
        if row < 0:
            self._message.setText("Select a row in the table to remove it.")
            return False
        self._table.removeRow(row)
        self._message.setText("")
        self.changed.emit()
        return True

    def _append_row(self, coordinates, *, index: "int | None" = None) -> None:
        row = self._table.rowCount()
        self._table.insertRow(row)
        cells: list[Any] = ([index] if self._indexed else []) + [float(c) for c in coordinates]
        for column, value in enumerate(cells):
            text = str(value) if isinstance(value, int) else _format(value)
            item = QTableWidgetItem(text)
            item.setToolTip(text)          # the full value when the cell elides it
            item.setData(_VALUE_ROLE, value)
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._table.setItem(row, column, item)

    def _on_add(self) -> None:
        index = self._index.value() if self._index is not None else None
        if self.add_from_text(self._x.text(), self._y.text(), self._z.text(), index=index):
            for edit in (self._x, self._y, self._z):
                edit.clear()
            if self._index is not None and self._index.value() < MAX_INDEX:
                self._index.setValue(self._index.value() + 1)

    def _on_remove(self) -> None:
        self.remove_current()
