"""Record viewer (.json / .jsonl: a collapsible tree plus a Raw tab) and text
viewer (.txt that is not a table, .md, .log: plain text) - amendment A9.

Nothing is interpreted: a number is shown exactly as the file writes it, a
string in quotes so "1" and 1 stay apart. Above TEXT_MAX_BYTES only the first
TEXT_HEAD_BYTES are shown, as text, with Open externally for the rest. A tree
cell shows at most VALUE_MAX_CHARS characters and a text line at most
LINE_MAX_CHARS, each then saying how long it is (Qt repaints a multi-megabyte
cell or line in seconds); the Raw tab is filled only when it is shown. The
JSON itself is always parsed whole - only what is drawn is cut.
"""

from __future__ import annotations

import itertools
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtGui import QFontDatabase, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import file_actions
from ._common import (
    LINE_MAX_CHARS,
    TEXT_HEAD_BYTES,
    TEXT_MAX_BYTES,
    TREE_MAX_CHILDREN,
    BackgroundRead,
    ReadFailed,
    cell_text,
    cut_long_lines,
    decode_head,
    human_size,
    plain_tooltip,
)

__all__ = [
    "RecordData",
    "RecordViewer",
    "TextData",
    "TextViewer",
    "display_value",
    "read_record",
    "read_text",
]

_HEAD_TEXT = human_size(TEXT_HEAD_BYTES)


class _RawNumber(str):
    """A JSON number kept as the text the file wrote (1.10 stays 1.10)."""


# --------------------------------------------------------------------------- #
# Reading (worker thread)
# --------------------------------------------------------------------------- #


@dataclass
class TextData:
    #: the text as drawn: lines over LINE_MAX_CHARS cut and marked
    text: str = ""
    size: int = 0
    truncated: bool = False
    encoding: str = "utf-8-sig"
    #: how many lines were cut on screen
    cut_lines: int = 0
    #: the text as read (the head when truncated), never cut
    source: str = ""


@dataclass
class RecordData:
    #: the Raw tab's text: lines over LINE_MAX_CHARS cut and marked
    text: str = ""
    size: int = 0
    truncated: bool = False
    cut_lines: int = 0
    jsonl: bool = False
    #: the parsed document (.json), when there is a tree to show
    value: Any = None
    #: (line number, value) or (line number, ReadFailed) per non-empty line (.jsonl)
    lines: list[tuple[int, Any]] = field(default_factory=list)
    #: why there is no tree (empty, too large, not valid JSON), or None
    problem: str | None = None


def read_text(
    path: Path, *, max_bytes: int = TEXT_MAX_BYTES, head_bytes: int = TEXT_HEAD_BYTES
) -> TextData:
    """The whole file up to *max_bytes*; above it, its first *head_bytes*."""
    path = Path(path)
    size = path.stat().st_size
    with open(path, "rb") as handle:
        head = handle.read(size if size <= max_bytes else head_bytes)
    complete = size <= max_bytes and len(head) >= size
    source, encoding = decode_head(head, complete=complete)
    text, cut = cut_long_lines(source)
    return TextData(
        text=text, size=size, truncated=not complete, encoding=encoding,
        cut_lines=cut, source=source,
    )


def _loads(text: str) -> Any:
    return json.loads(
        text, parse_float=_RawNumber, parse_int=_RawNumber, parse_constant=_RawNumber
    )


def _json_reason(exc: json.JSONDecodeError) -> str:
    return "{0} (line {1}, column {2})".format(exc.msg, exc.lineno, exc.colno)


def read_record(
    path: Path, *, max_bytes: int = TEXT_MAX_BYTES, head_bytes: int = TEXT_HEAD_BYTES
) -> RecordData:
    path = Path(path)
    raw = read_text(path, max_bytes=max_bytes, head_bytes=head_bytes)
    data = RecordData(
        text=raw.text, size=raw.size, truncated=raw.truncated, cut_lines=raw.cut_lines,
        jsonl=path.suffix.lower() == ".jsonl",
    )
    if raw.size == 0:
        data.problem = "empty file"
        return data
    if raw.truncated:
        data.problem = (
            "Too large to show as a tree ({0}; the limit is {1}). The first {2} "
            "is under Raw, long lines cut; Open externally shows the whole "
            "file.".format(
                human_size(raw.size), human_size(max_bytes), human_size(head_bytes)
            )
        )
        return data
    if data.jsonl:
        # JSON lines end in \n (or \r\n) only: str.splitlines() would also
        # split inside a string at U+2028 and its kind (review VIEWERS-6)
        for number, line in enumerate(raw.source.split("\n"), start=1):
            line = line.rstrip("\r")
            if not line.strip():
                continue
            try:
                data.lines.append((number, _loads(line)))
            except json.JSONDecodeError as exc:
                data.lines.append(
                    (number, ReadFailed("not valid JSON: {0}".format(exc.msg)))
                )
        if not data.lines:
            data.problem = "no JSON lines in the file"
        return data
    try:
        data.value = _loads(raw.source)
    except json.JSONDecodeError as exc:
        data.problem = (
            "Not valid JSON: {0}. The text is under Raw, long lines cut; Open "
            "externally shows the whole file.".format(_json_reason(exc))
        )
    return data


# --------------------------------------------------------------------------- #
# Showing values
# --------------------------------------------------------------------------- #


def display_value(value: Any) -> str:
    """How one JSON value reads in the tree's Value column."""
    if isinstance(value, dict):
        return "{{...}} {0} key{1}".format(len(value), "" if len(value) == 1 else "s")
    if isinstance(value, list):
        return "[...] {0} item{1}".format(len(value), "" if len(value) == 1 else "s")
    if isinstance(value, _RawNumber):
        return str(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if value is True:
        return "true"
    if value is False:
        return "false"
    if value is None:
        return "null"
    if isinstance(value, ReadFailed):
        return value.reason
    return str(value)


def _has_children(value: Any) -> bool:
    return isinstance(value, (dict, list)) and bool(value)


def _children(value: Any, limit: int = TREE_MAX_CHILDREN) -> tuple[list[tuple[str, Any]], int]:
    """The first *limit* children of a JSON object / array and how many it
    has - only those are built (review VIEWERS-2)."""
    if isinstance(value, dict):
        items = itertools.islice(value.items(), limit)
        return [(str(key), item) for key, item in items], len(value)
    if isinstance(value, list):
        return [("[{0}]".format(i), item) for i, item in enumerate(value[:limit])], len(value)
    return [], 0


def _toolbar(owner: QWidget) -> tuple[QHBoxLayout, QLabel, QPushButton]:
    status = QLabel("", owner)
    status.setStyleSheet("color: gray;")
    status.setWordWrap(True)
    # a long status must wrap, never widen the window's middle zone
    status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    button = QPushButton("Open externally", owner)
    button.setToolTip("Open the file with the program Windows uses for it")
    bar = QHBoxLayout()
    bar.setContentsMargins(0, 0, 0, 0)
    bar.addWidget(status, 1)
    bar.addWidget(button)
    return bar, status, button


def _plain_text(owner: QWidget) -> QPlainTextEdit:
    edit = QPlainTextEdit(owner)
    edit.setReadOnly(True)
    edit.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
    edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
    return edit


_SEPARATOR = "  \u00b7  "


def _head_note(size: int, truncated: bool, cut_lines: int = 0) -> str:
    parts = []
    if truncated:
        parts.append("showing the first {0} of {1}".format(_HEAD_TEXT, human_size(size)))
        parts.append("Open externally shows the whole file")
    else:
        parts.append(human_size(size))
    if cut_lines:
        parts.append("{0:,} line{1} longer than {2:,} characters cut on screen".format(
            cut_lines, "" if cut_lines == 1 else "s", LINE_MAX_CHARS
        ))
    return _SEPARATOR.join(parts)


def _open_or_say(owner: QWidget, path: Path | None) -> bool:
    done = path is not None and file_actions.open_externally(path)
    if not done:
        QMessageBox.warning(owner, "Open externally", file_actions.OPEN_FAILED_TEXT)
    return done


# --------------------------------------------------------------------------- #
# Text viewer
# --------------------------------------------------------------------------- #


class TextViewer(QWidget):
    """Plain text, read-only. ``load(path)`` reads on a worker thread."""

    loaded = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._path: Path | None = None
        self._state = "empty"
        self._read = BackgroundRead(self)
        self._read.finished.connect(self._on_read)

        bar, self.status_label, self.open_button = _toolbar(self)
        self.open_button.clicked.connect(self.open_externally)
        self.edit = _plain_text(self)
        self.message = QLabel("", self)
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)
        self._stack = QStackedWidget(self)
        self._stack.addWidget(self.message)
        self._stack.addWidget(self.edit)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(bar)
        layout.addWidget(self._stack, 1)
        self.open_button.setEnabled(False)

    def load(self, path: Path) -> None:
        self._path = Path(path)
        self._state = "loading"
        self.edit.clear()
        self.status_label.setText("")
        self._show_message("Reading {0}...".format(self._path.name))
        self.open_button.setEnabled(True)
        path_now = self._path
        self._read.start(lambda _cancelled: read_text(path_now))

    def clear(self) -> None:
        self._read.cancel()
        self._path = None
        self._state = "empty"
        self.edit.clear()
        self.status_label.setText("")
        self._show_message("")
        self.open_button.setEnabled(False)

    def state(self) -> str:
        return self._state

    def text(self) -> str:
        return self.edit.toPlainText()

    def message_text(self) -> str:
        return self.message.text()

    def status_text(self) -> str:
        return self.status_label.text()

    def path(self) -> Path | None:
        return self._path

    def open_externally(self) -> bool:
        return _open_or_say(self, self._path)

    def _on_read(self, result) -> None:
        name = self._path.name if self._path else ""
        if isinstance(result, ReadFailed):
            self._state = "failed"
            self._show_message("Cannot read {0}: {1}".format(name, result.reason))
        elif result.size == 0:
            self._state = "ready"
            self._show_message("empty file")
            self.status_label.setText("0 bytes")
        else:
            self._state = "ready"
            self.edit.setPlainText(result.text)
            self._stack.setCurrentWidget(self.edit)
            self.status_label.setText(_head_note(result.size, result.truncated, result.cut_lines))
        self.loaded.emit()

    def _show_message(self, text: str) -> None:
        self.message.setText(text)
        self._stack.setCurrentWidget(self.message)


# --------------------------------------------------------------------------- #
# Record viewer
# --------------------------------------------------------------------------- #


class _CopyTreeValue(QObject):
    def __init__(self, viewer: "RecordViewer") -> None:
        super().__init__(viewer)
        self._viewer = viewer

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt override
        if event.type() == QEvent.Type.KeyPress and event.matches(QKeySequence.StandardKey.Copy):
            self._viewer.copy_value()
            return True
        return False


class RecordViewer(QWidget):
    """A JSON / JSON-lines file as a collapsible tree, with the text under
    Raw. Children are built when their node is first expanded, at most
    TREE_MAX_CHILDREN per node."""

    loaded = Signal()

    _NODE_ROLE = Qt.ItemDataRole.UserRole
    #: a value cut in its cell keeps its whole text here, for Ctrl+C
    _FULL_ROLE = Qt.ItemDataRole.UserRole + 1
    _PLACEHOLDER = "..."

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._path: Path | None = None
        self._state = "empty"
        self._nodes: dict[int, Any] = {}
        self._next_node = 0
        self._raw_text = ""
        self._raw_filled = True
        # the operator's own width of the Key column wins over the automatic
        # one for the rest of the session (review REG3-8)
        self._key_dragged = False
        self._sizing_keys = False
        self._read = BackgroundRead(self)
        self._read.finished.connect(self._on_read)

        bar, self.status_label, self.open_button = _toolbar(self)
        self.open_button.clicked.connect(self.open_externally)

        self.tree = QTreeWidget(self)
        self.tree.setHeaderLabels(["Key", "Value"])
        self.tree.setColumnWidth(0, 220)
        self.tree.setUniformRowHeights(True)
        self.tree.itemExpanded.connect(self._on_expanded)
        self.tree.setMinimumWidth(0)
        self.tree.header().sectionResized.connect(self._on_key_column_resized)
        # Ctrl+C copies the current row's whole value, never the cut text
        self._copy_filter = _CopyTreeValue(self)
        self.tree.installEventFilter(self._copy_filter)
        self.tree_message = QLabel("", self)
        self.tree_message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.tree_message.setWordWrap(True)
        self._tree_stack = QStackedWidget(self)
        self._tree_stack.addWidget(self.tree_message)
        self._tree_stack.addWidget(self.tree)

        self.raw = _plain_text(self)
        self.tabs = QTabWidget(self)
        self.tabs.addTab(self._tree_stack, "Tree")
        self.tabs.addTab(self.raw, "Raw")
        self.tabs.currentChanged.connect(self._fill_raw_if_shown)

        self.message = QLabel("", self)
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)
        self._stack = QStackedWidget(self)
        self._stack.addWidget(self.message)
        self._stack.addWidget(self.tabs)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(bar)
        layout.addWidget(self._stack, 1)
        self.open_button.setEnabled(False)

    # -- public ------------------------------------------------------------- #

    def load(self, path: Path) -> None:
        self._path = Path(path)
        self._state = "loading"
        self._reset_tree()
        self._set_raw("")
        self.status_label.setText("")
        self._show_message("Reading {0}...".format(self._path.name))
        self.open_button.setEnabled(True)
        path_now = self._path
        self._read.start(lambda _cancelled: read_record(path_now))

    def clear(self) -> None:
        self._read.cancel()
        self._path = None
        self._state = "empty"
        self._reset_tree()
        self._set_raw("")
        self.status_label.setText("")
        self._show_message("")
        self.open_button.setEnabled(False)

    def state(self) -> str:
        return self._state

    def has_tree(self) -> bool:
        return self._tree_stack.currentWidget() is self.tree

    def tree_message_text(self) -> str:
        return self.tree_message.text()

    def message_text(self) -> str:
        return self.message.text()

    def status_text(self) -> str:
        return self.status_label.text()

    def raw_text(self) -> str:
        """The text the Raw tab holds (filled into it when it is shown)."""
        return self._raw_text

    def raw_filled(self) -> bool:
        return self._raw_filled

    def copy_value(self) -> str | None:
        """Put the current row's whole value on the clipboard and return it."""
        item = self.tree.currentItem()
        if item is None:
            return None
        text = item.data(1, self._FULL_ROLE) or item.text(1)
        QGuiApplication.clipboard().setText(text)
        return text

    def path(self) -> Path | None:
        return self._path

    def open_externally(self) -> bool:
        return _open_or_say(self, self._path)

    # -- internals ---------------------------------------------------------- #

    def _on_read(self, result) -> None:
        name = self._path.name if self._path else ""
        if isinstance(result, ReadFailed):
            self._state = "failed"
            self._show_message("Cannot read {0}: {1}".format(name, result.reason))
            self.loaded.emit()
            return
        self._state = "ready"
        # the text is only stored here; it goes into the Raw box once the tab
        # for this file is chosen and is Raw (review REG-CORRECTNESS-3)
        self._set_raw(result.text, fill=False)
        self._stack.setCurrentWidget(self.tabs)
        kind = "JSON lines" if result.jsonl else "JSON"
        self.status_label.setText(
            kind + _SEPARATOR + _head_note(result.size, result.truncated, result.cut_lines)
        )
        if result.problem:
            self.tree_message.setText(result.problem)
            self._tree_stack.setCurrentWidget(self.tree_message)
            self.tabs.setCurrentIndex(1 if result.truncated else 0)
        else:
            if result.jsonl:
                lines = result.lines
                entries = [("line {0}".format(n), v) for n, v in lines[:TREE_MAX_CHILDREN]]
                total = len(lines)
            elif isinstance(result.value, (dict, list)):
                entries, total = _children(result.value)
            else:
                entries, total = [("(value)", result.value)], 1
            self._add_children(self.tree.invisibleRootItem(), entries, total)
            self._tree_stack.setCurrentWidget(self.tree)
            self.tabs.setCurrentIndex(0)
            self._size_key_column()
        self._fill_raw_if_shown()
        self.loaded.emit()

    def _set_raw(self, text: str, *, fill: bool = True) -> None:
        self._raw_text = text
        self._raw_filled = False
        self.raw.clear()
        if fill:
            self._fill_raw_if_shown()

    def _fill_raw_if_shown(self, *_args) -> None:
        if not self._raw_filled and self.tabs.currentWidget() is self.raw:
            self.raw.setPlainText(self._raw_text)
            self._raw_filled = True

    def _on_key_column_resized(self, column: int, _old: int, _new: int) -> None:
        if column == 0 and not self._sizing_keys:
            self._key_dragged = True

    def _size_key_column(self) -> None:
        """Wide enough for the keys shown (deeper ones included once
        expanded), at least 160 px, at most half the tree - unless the
        operator has set the width."""
        if self._key_dragged:
            return
        self._sizing_keys = True
        try:
            self.tree.resizeColumnToContents(0)
            cap = max(160, self.tree.viewport().width() // 2)
            self.tree.setColumnWidth(0, max(160, min(self.tree.columnWidth(0), cap)))
        finally:
            self._sizing_keys = False

    def _reset_tree(self) -> None:
        self.tree.clear()
        self._nodes.clear()
        self.tree_message.setText("")
        self._tree_stack.setCurrentWidget(self.tree_message)

    def _add_children(
        self, parent: QTreeWidgetItem, entries: list[tuple[str, Any]], total: int
    ) -> None:
        items = []
        for key, value in entries:
            text = display_value(value)
            item = QTreeWidgetItem([cell_text(key), cell_text(text)])
            if item.text(1) != text:
                item.setData(1, self._FULL_ROLE, text)
            if len(text) > 80:
                item.setToolTip(1, plain_tooltip(text[:2000]))
            if isinstance(value, ReadFailed):
                item.setForeground(1, Qt.GlobalColor.darkRed)
            if _has_children(value):
                self._next_node += 1
                node = self._next_node
                self._nodes[node] = value
                item.setData(0, self._NODE_ROLE, node)
                item.addChild(QTreeWidgetItem([self._PLACEHOLDER, ""]))
            items.append(item)
        if total > len(entries):
            more = QTreeWidgetItem([
                "... {0:,} more".format(total - len(entries)),
                "Open externally shows them all",
            ])
            more.setFlags(Qt.ItemFlag.ItemIsEnabled)
            items.append(more)
        parent.addChildren(items)

    def _on_expanded(self, item: QTreeWidgetItem) -> None:
        node = item.data(0, self._NODE_ROLE)
        if node is None or node not in self._nodes:
            return
        if item.childCount() == 1 and item.child(0).text(0) == self._PLACEHOLDER:
            item.takeChild(0)
            entries, total = _children(self._nodes.pop(node))
            self._add_children(item, entries, total)
            self._size_key_column()

    def _show_message(self, text: str) -> None:
        self.message.setText(text)
        self._stack.setCurrentWidget(self.message)
