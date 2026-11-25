"""The ``record_list`` form widget (amendment A10, 2026-11-25): rows of named
numbers in a small table.

One row per record, the column labels as headers (each header's tooltip
says the column's bounds). Add row, Remove row, Move up and Move down sit on
one line that wraps on a narrow panel. Cells are edited in place: as one
types, a text the column cannot take turns the editor's text red and says
why on the message line; once entered, such a cell is tinted red with the
reason in its tooltip. An empty optional cell shows the placeholder "–". Tab
moves across the cells; Enter in the last row adds a row.

The value is what the rows hold, read with the column's own parser
(``RecordColumn.parse``): numbers as numbers, a text that is not one as the
text, an empty cell left out of its row. The form checks it with the field's
own check (``core.params``) - so a bad cell is named, with its row and
column, when Run is pressed; :meth:`show_problems` then also marks the empty
cells a row needs.
"""

from __future__ import annotations

import math
from typing import Any, Sequence

from PySide6.QtCore import QEvent, QModelIndex, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from lithocloud.core import RecordColumn

from . import palette
from .flow_layout import FlowLayout

__all__ = ["PLACEHOLDER", "RecordListWidget"]

#: what an empty optional cell shows (an en dash)
PLACEHOLDER = "–"
#: the tint of a cell the column cannot take
INVALID_TINT = QColor(palette.ETS_RED)
INVALID_TINT.setAlpha(56)


def _format(value: Any) -> str:
    """A number as text that reads back as exactly that number."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, int):
        return str(value)
    return repr(float(value)) if math.isfinite(value) else str(value)


class _CellDelegate(QStyledItemDelegate):
    """A line edit per cell: checks as one types; Enter in the last row adds
    a row; paints the placeholder of an empty optional cell."""

    def __init__(self, owner: "RecordListWidget") -> None:
        super().__init__(owner.table)
        self._owner = owner

    def createEditor(self, parent: QWidget, option: QStyleOptionViewItem, index: QModelIndex) -> QWidget:  # noqa: N802
        editor = QLineEdit(parent)
        editor.setFrame(False)
        editor.setProperty("record_row", index.row())
        editor.setProperty("record_column", index.column())
        column = index.column()
        editor.textEdited.connect(lambda text, e=editor, r=index.row(), c=column: self._owner._live(e, r, c, text))
        return editor

    def setEditorData(self, editor: QWidget, index: QModelIndex) -> None:  # noqa: N802
        editor.setText(index.data() or "")
        self._owner._live(editor, index.row(), index.column(), editor.text())    # red from the start (W6)

    def setModelData(self, editor: QWidget, model, index: QModelIndex) -> None:  # noqa: N802
        model.setData(index, editor.text().strip())

    def paint(self, painter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        super().paint(painter, option, index)
        if self._owner.shows_placeholder(index.row(), index.column()):
            painter.save()
            painter.setPen(option.palette.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text))
            painter.drawText(option.rect, Qt.AlignmentFlag.AlignCenter, PLACEHOLDER)
            painter.restore()

    def eventFilter(self, editor: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            row = editor.property("record_row")
            handled = super().eventFilter(editor, event)              # commits and closes the editor
            if row == self._owner.row_count() - 1:
                QTimer.singleShot(0, self._owner, self._owner.add_row_and_edit)
            return handled
        return super().eventFilter(editor, event)


class _Table(QTableWidget):
    """Enter on the last row, outside an editor, adds a row too."""

    def __init__(self, owner: "RecordListWidget", rows: int, columns: int) -> None:
        super().__init__(rows, columns, owner)
        self._owner = owner

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.state() != QAbstractItemView.State.EditingState \
                and (self.rowCount() == 0 or self.currentRow() == self.rowCount() - 1):
            self._owner.add_row_and_edit()
            return
        super().keyPressEvent(event)


class RecordListWidget(QWidget):
    """Rows of named numbers, declared by the field's columns."""

    changed = Signal()

    def __init__(self, columns: Sequence[RecordColumn], *, hint: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._columns = tuple(columns)
        self._updating = False
        #: after Run found a problem: the empty cells a row needs are marked too
        self._show_missing = False

        self._add = QPushButton("Add row", self)
        self._add.clicked.connect(self.add_row_and_edit)
        self._remove = QPushButton("Remove row", self)
        self._remove.clicked.connect(self.remove_current)
        self._up = QPushButton("Move up", self)
        self._up.clicked.connect(lambda: self.move_current(-1))
        self._down = QPushButton("Move down", self)
        self._down.clicked.connect(lambda: self.move_current(1))
        self._buttons = FlowLayout()
        for button in (self._add, self._remove, self._up, self._down):
            self._buttons.addWidget(button)

        self.table = _Table(self, 0, len(self._columns))
        self.table.setHorizontalHeaderLabels([column.label for column in self._columns])
        for index, column in enumerate(self._columns):
            self.table.horizontalHeaderItem(index).setToolTip("{0}: {1}".format(column.label, column.bounds_text()))
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(True)                  # the row numbers the messages name
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed
            | QAbstractItemView.EditTrigger.AnyKeyPressed | QAbstractItemView.EditTrigger.SelectedClicked
        )
        self.table.setTabKeyNavigation(True)
        delegate = _CellDelegate(self)
        self.table.setItemDelegate(delegate)
        # Escape too (W6); a bound method, so the connection ends with this
        # widget - a rebuild can close an editor after the table is gone (N1)
        delegate.closeEditor.connect(self._on_editor_closed)
        self.table.setMinimumHeight(110)
        self.table.setMaximumHeight(180)
        # never taller than it needs: the form's spare height is not spread
        # into gaps between the buttons, the table and the message
        self.table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.currentCellChanged.connect(lambda *_args: self._update_buttons())

        self._message = QLabel("", self)
        self._message.setWordWrap(True)
        self._message.setObjectName("recordListMessage")
        self._message.setStyleSheet("color: {0};".format(palette.REQUIRED_LABEL))
        self._message.setVisible(False)
        self._hint = QLabel(hint, self)
        self._hint.setWordWrap(True)
        self._hint.setEnabled(False)                                   # secondary text
        self._hint.setVisible(bool(hint))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(self._buttons)
        layout.addWidget(self.table)
        layout.addWidget(self._message)
        layout.addWidget(self._hint)
        self._update_buttons()

    # -- the value ------------------------------------------------------------------ #

    @property
    def columns(self) -> tuple[RecordColumn, ...]:
        return self._columns

    def row_count(self) -> int:
        return self.table.rowCount()

    def value(self) -> list[dict[str, Any]]:
        """One object per row: each filled cell read by its column's parser
        (a number, or the text when it is not one); an empty cell is left out."""
        rows: list[dict[str, Any]] = []
        for row in range(self.table.rowCount()):
            record: dict[str, Any] = {}
            for index, column in enumerate(self._columns):
                parsed = column.parse(self.cell_text(row, index))
                if parsed is not None:
                    record[column.key] = parsed
            rows.append(record)
        return rows

    def set_value(self, rows: Any) -> None:
        """Show *rows* (checked values: objects of numbers). Not an edit of a cell."""
        self._updating = True
        try:
            self.table.setRowCount(0)
            for record in rows or []:
                self._append_row({column.key: record.get(column.key) for column in self._columns
                                  if isinstance(record, dict)})
        finally:
            self._updating = False
        self._show_missing = False
        self._revalidate()
        self._update_buttons()
        self.changed.emit()

    def cell_text(self, row: int, column: int) -> str:
        item = self.table.item(row, column)
        return item.text() if item is not None else ""

    def set_cell_text(self, row: int, column: int, text: str) -> None:
        """Type *text* into a cell (as the editor does when it closes)."""
        self.table.item(row, column).setText(text.strip())

    def shows_placeholder(self, row: int, column: int) -> bool:
        """Whether a cell shows the placeholder: empty, and its column optional."""
        return self._columns[column].optional and not self.cell_text(row, column)

    @property
    def message(self) -> str:
        return self._message.text()

    def entry_state(self) -> dict[str, Any]:
        """Every cell's text as typed - a row still being filled, a text the
        column cannot take. The engine panel carries it across a rebuild of the
        form within a session (amendment A5), where the value itself would fall
        back to the preset because the field's check refuses it (review W1)."""
        cells = [[self.cell_text(row, column) for column in range(len(self._columns))]
                 for row in range(self.table.rowCount())]
        for editor in self.table.viewport().findChildren(QLineEdit):   # a cell still being typed (NEW-DOC-2)
            row, column = editor.property("record_row"), editor.property("record_column")
            if editor.isVisible() and isinstance(row, int) and isinstance(column, int) \
                    and 0 <= row < len(cells) and 0 <= column < len(self._columns):
                cells[row][column] = editor.text().strip()
        return {"cells": cells}

    def accepts_entry_state(self, state: Any) -> bool:
        """Whether :meth:`set_entry_state` would take *state*: rows as wide as
        this table (a params file changed within the session may not)."""
        cells = state.get("cells") if isinstance(state, dict) else None
        return isinstance(cells, list) and all(
            isinstance(row, list) and len(row) == len(self._columns) and all(isinstance(t, str) for t in row)
            for row in cells
        )

    def set_entry_state(self, state: Any) -> bool:
        """Put back what :meth:`entry_state` returned; anything else is ignored.
        True when the cells were put back."""
        if not self.accepts_entry_state(state):
            return False
        cells = state["cells"]
        self._updating = True
        try:
            self.table.setRowCount(0)
            for row in cells:
                self._append_row({})
                for index, text in enumerate(row):
                    self.table.item(self.table.rowCount() - 1, index).setText(text)
        finally:
            self._updating = False
        self._revalidate()
        self._update_buttons()
        self.changed.emit()
        return True

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        self._fit_columns()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().showEvent(event)
        self._fit_columns()

    def _fit_columns(self) -> None:
        """Columns share the width equally while every header label fits in
        an equal share; else each takes its label's width - the last one
        filling what is left - and the table scrolls sideways itself, so a
        label is never cut (review W9, NEW-DOC-1)."""
        header = self.table.horizontalHeader()
        hints = [header.sectionSizeHint(index) for index in range(len(self._columns))]
        room = self.table.viewport().width()
        equal = room >= max(hints) * len(hints)
        mode = QHeaderView.ResizeMode.Stretch if equal else QHeaderView.ResizeMode.ResizeToContents
        fill = not equal and room >= sum(hints)          # the last column takes what is left
        if header.sectionResizeMode(0) != mode or header.stretchLastSection() != fill:
            header.setSectionResizeMode(mode)
            header.setStretchLastSection(fill)

    def columns_fit(self) -> bool:
        """Whether the columns share the width (every label fits)."""
        return self.table.horizontalHeader().sectionResizeMode(0) == QHeaderView.ResizeMode.Stretch

    # -- problems ------------------------------------------------------------------- #

    def cell_problem(self, row: int, column: int, *, missing: bool = True) -> str | None:
        """Why a cell cannot stand as it is, or None; an empty cell a row needs
        counts only with *missing*."""
        spec = self._columns[column]
        value = spec.parse(self.cell_text(row, column))
        if value is None:
            return "missing - every row needs it" if missing and not spec.optional else None
        return spec.problem(value)

    def problems(self) -> list[tuple[int, int, str]]:
        """Every cell that cannot stand, empty needed cells included, row by row."""
        return [
            (row, column, problem)
            for row in range(self.table.rowCount())
            for column in range(len(self._columns))
            if (problem := self.cell_problem(row, column)) is not None
        ]

    def is_marked(self, row: int, column: int) -> bool:
        """Whether a cell is tinted as one its column cannot take."""
        item = self.table.item(row, column)
        return item is not None and item.background().color().alpha() > 0 and \
            item.background().color().rgb() == INVALID_TINT.rgb()

    def show_problems(self) -> "tuple[int, int] | None":
        """Run found a problem: mark the empty needed cells too, name the first
        problem on the message line and return its cell."""
        self._show_missing = True
        self._revalidate()
        found = self.problems()
        return found[0][:2] if found else None

    def focus_target(self) -> QWidget:
        """Focus the first problem cell, else the first cell, else Add row;
        returns the widget that has the focus (for the form to scroll to)."""
        cell = self.show_problems()
        if cell is None and self.table.rowCount():
            cell = (0, 0)
        if cell is None:
            self._add.setFocus(Qt.FocusReason.OtherFocusReason)
            return self._add
        self.table.setCurrentCell(*cell)
        self.table.setFocus(Qt.FocusReason.OtherFocusReason)
        return self.table

    # -- editing -------------------------------------------------------------------- #

    def add_row(self) -> int:
        """Append an empty row; returns its index."""
        self._append_row({})
        row = self.table.rowCount() - 1
        self.table.setCurrentCell(row, 0)
        self._revalidate()                       # the table's own problems stay named (W6)
        self._update_buttons()
        self.changed.emit()
        return row

    def add_row_and_edit(self) -> None:
        row = self.add_row()
        self.table.editItem(self.table.item(row, 0))

    def remove_current(self) -> bool:
        row = self.table.currentRow()
        if row < 0:
            self._say("Select a row in the table to remove it.")
            return False
        self.table.removeRow(row)
        self._revalidate()
        self._update_buttons()
        self.changed.emit()
        return True

    def move_current(self, step: int) -> bool:
        row, column = self.table.currentRow(), max(0, self.table.currentColumn())
        target = row + step
        if row < 0 or not 0 <= target < self.table.rowCount():
            return False
        self._updating = True
        try:
            for index in range(len(self._columns)):
                upper, lower = self.table.takeItem(row, index), self.table.takeItem(target, index)
                self.table.setItem(row, index, lower)
                self.table.setItem(target, index, upper)
        finally:
            self._updating = False
        self.table.setCurrentCell(target, column)
        self._revalidate()
        self._update_buttons()
        self.changed.emit()
        return True

    # -- internals ------------------------------------------------------------------ #

    def _append_row(self, values: dict[str, Any]) -> None:
        was = self._updating
        self._updating = True
        try:
            row = self.table.rowCount()
            self.table.insertRow(row)
            for index, column in enumerate(self._columns):
                value = values.get(column.key)
                item = QTableWidgetItem("" if value is None else _format(value))
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row, index, item)
        finally:
            self._updating = was

    def _live(self, editor: QLineEdit, row: int, column: int, text: str) -> None:
        """As one types: red text and the reason on the message line."""
        spec = self._columns[column]
        value = spec.parse(text)
        problem = None if value is None else spec.problem(value)
        colours = editor.palette()
        colours.setColor(QPalette.ColorRole.Text, QColor(palette.REQUIRED_LABEL) if problem else
                         self.palette().color(QPalette.ColorRole.Text))
        editor.setPalette(colours)
        editor.setToolTip(problem or "")
        if problem:
            self._say("Row {0}, {1}: {2}".format(row + 1, spec.label, problem))
        else:                                    # back to what the table itself holds (W6)
            self._say(self._first_problem_text(skip=(row, column)))

    def _on_item_changed(self, _item: QTableWidgetItem) -> None:
        if self._updating:
            return
        self._revalidate()
        self.changed.emit()

    def _revalidate(self) -> None:
        """Tint and explain every cell that cannot stand; name the first."""
        first = None
        self._updating, was = True, self._updating
        try:
            for row in range(self.table.rowCount()):
                for index, column in enumerate(self._columns):
                    item = self.table.item(row, index)
                    if item is None:
                        continue
                    problem = self.cell_problem(row, index, missing=self._show_missing)
                    item.setBackground(QBrush(INVALID_TINT) if problem else QBrush())
                    item.setToolTip(problem or column.bounds_text())
                    if problem and first is None:
                        first = "Row {0}, {1}: {2}".format(row + 1, column.label, problem)
        finally:
            self._updating = was
        self._say(first or "")

    def _on_editor_closed(self, *_args) -> None:
        try:
            self._revalidate()
        except RuntimeError:          # the table went with a rebuild of the form (N1)
            pass

    def _first_problem_text(self, *, skip: "tuple[int, int] | None" = None) -> str:
        """The message for the first cell the table marks now ('' for none)."""
        for row in range(self.table.rowCount()):
            for index, column in enumerate(self._columns):
                if (row, index) == skip:
                    continue
                problem = self.cell_problem(row, index, missing=self._show_missing)
                if problem:
                    return "Row {0}, {1}: {2}".format(row + 1, column.label, problem)
        return ""

    def _say(self, text: str) -> None:
        self._message.setText(text)
        self._message.setVisible(bool(text))

    def _update_buttons(self) -> None:
        row, count = self.table.currentRow(), self.table.rowCount()
        self._remove.setEnabled(count > 0)
        self._up.setEnabled(row > 0)
        self._down.setEnabled(0 <= row < count - 1)
