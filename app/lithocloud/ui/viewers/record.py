"""Record viewer (.json / .jsonl: a collapsible tree plus a Raw tab) and text
viewer (.txt that is not a table, .md, .log: plain text) - amendment A9.

Nothing is interpreted: a number is shown exactly as the file writes it, a
string in quotes so "1" and 1 stay apart. Above TEXT_MAX_BYTES only the first
TEXT_MAX_BYTES are shown, as text, with Open externally for the rest.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import file_actions
from ._common import (
    TEXT_MAX_BYTES,
    TREE_MAX_CHILDREN,
    BackgroundRead,
    ReadFailed,
    decode_head,
    human_size,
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

_LIMIT_TEXT = human_size(TEXT_MAX_BYTES)


class _RawNumber(str):
    """A JSON number kept as the text the file wrote (1.10 stays 1.10)."""


# --------------------------------------------------------------------------- #
# Reading (worker thread)
# --------------------------------------------------------------------------- #


@dataclass
class TextData:
    text: str = ""
    size: int = 0
    truncated: bool = False
    encoding: str = "utf-8-sig"


@dataclass
class RecordData:
    text: str = ""
    size: int = 0
    truncated: bool = False
    jsonl: bool = False
    #: the parsed document (.json), when there is a tree to show
    value: Any = None
    #: (line number, value) or (line number, ReadFailed) per non-empty line (.jsonl)
    lines: list[tuple[int, Any]] = field(default_factory=list)
    #: why there is no tree (empty, too large, not valid JSON), or None
    problem: str | None = None


def read_text(path: Path, *, max_bytes: int = TEXT_MAX_BYTES) -> TextData:
    path = Path(path)
    size = path.stat().st_size
    with open(path, "rb") as handle:
        head = handle.read(max_bytes)
    complete = len(head) >= size
    text, encoding = decode_head(head, complete=complete)
    return TextData(text=text, size=size, truncated=not complete, encoding=encoding)


def _loads(text: str) -> Any:
    return json.loads(
        text, parse_float=_RawNumber, parse_int=_RawNumber, parse_constant=_RawNumber
    )


def _json_reason(exc: json.JSONDecodeError) -> str:
    return "{0} (line {1}, column {2})".format(exc.msg, exc.lineno, exc.colno)


def read_record(path: Path, *, max_bytes: int = TEXT_MAX_BYTES) -> RecordData:
    path = Path(path)
    raw = read_text(path, max_bytes=max_bytes)
    data = RecordData(
        text=raw.text, size=raw.size, truncated=raw.truncated,
        jsonl=path.suffix.lower() == ".jsonl",
    )
    if raw.size == 0:
        data.problem = "empty file"
        return data
    if raw.truncated:
        data.problem = (
            "Too large to show as a tree ({0}; the limit is {1}). The first {1} "
            "are under Raw; Open externally shows the whole file.".format(
                human_size(raw.size), _LIMIT_TEXT
            )
        )
        return data
    if data.jsonl:
        for number, line in enumerate(raw.text.splitlines(), start=1):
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
        data.value = _loads(raw.text)
    except json.JSONDecodeError as exc:
        data.problem = "Not valid JSON: {0}. The text is under Raw.".format(_json_reason(exc))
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


def _children(value: Any) -> list[tuple[str, Any]]:
    if isinstance(value, dict):
        return [(str(key), item) for key, item in value.items()]
    if isinstance(value, list):
        return [("[{0}]".format(index), item) for index, item in enumerate(value)]
    return []


def _toolbar(owner: QWidget) -> tuple[QHBoxLayout, QLabel, QPushButton]:
    status = QLabel("", owner)
    status.setStyleSheet("color: gray;")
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


def _head_note(size: int, truncated: bool) -> str:
    if truncated:
        return "showing the first {0} of {1} - use Open externally for the whole file".format(
            _LIMIT_TEXT, human_size(size)
        )
    return human_size(size)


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
        return self._path is not None and file_actions.open_externally(self._path)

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
            self.status_label.setText(_head_note(result.size, result.truncated))
        self.loaded.emit()

    def _show_message(self, text: str) -> None:
        self.message.setText(text)
        self._stack.setCurrentWidget(self.message)


# --------------------------------------------------------------------------- #
# Record viewer
# --------------------------------------------------------------------------- #


class RecordViewer(QWidget):
    """A JSON / JSON-lines file as a collapsible tree, with the text under
    Raw. Children are built when their node is first expanded, at most
    TREE_MAX_CHILDREN per node."""

    loaded = Signal()

    _NODE_ROLE = Qt.ItemDataRole.UserRole
    _PLACEHOLDER = "..."

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._path: Path | None = None
        self._state = "empty"
        self._nodes: dict[int, Any] = {}
        self._next_node = 0
        self._read = BackgroundRead(self)
        self._read.finished.connect(self._on_read)

        bar, self.status_label, self.open_button = _toolbar(self)
        self.open_button.clicked.connect(self.open_externally)

        self.tree = QTreeWidget(self)
        self.tree.setHeaderLabels(["Key", "Value"])
        self.tree.setColumnWidth(0, 220)
        self.tree.setUniformRowHeights(True)
        self.tree.itemExpanded.connect(self._on_expanded)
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
        self.raw.clear()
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
        self.raw.clear()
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
        return self.raw.toPlainText()

    def path(self) -> Path | None:
        return self._path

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
        self._state = "ready"
        self.raw.setPlainText(result.text)
        self._stack.setCurrentWidget(self.tabs)
        kind = "JSON lines" if result.jsonl else "JSON"
        self.status_label.setText("{0} - {1}".format(kind, _head_note(result.size, result.truncated)))
        if result.problem:
            self.tree_message.setText(result.problem)
            self._tree_stack.setCurrentWidget(self.tree_message)
            self.tabs.setCurrentIndex(1 if result.truncated else 0)
        else:
            if result.jsonl:
                entries = [("line {0}".format(n), value) for n, value in result.lines]
            elif isinstance(result.value, (dict, list)):
                entries = _children(result.value)
            else:
                entries = [("(value)", result.value)]
            self._add_children(self.tree.invisibleRootItem(), entries)
            self._tree_stack.setCurrentWidget(self.tree)
            self.tabs.setCurrentIndex(0)
        self.loaded.emit()

    def _reset_tree(self) -> None:
        self.tree.clear()
        self._nodes.clear()
        self.tree_message.setText("")
        self._tree_stack.setCurrentWidget(self.tree_message)

    def _add_children(self, parent: QTreeWidgetItem, entries: list[tuple[str, Any]]) -> None:
        shown = entries[:TREE_MAX_CHILDREN]
        items = []
        for key, value in shown:
            item = QTreeWidgetItem([key, display_value(value)])
            text = display_value(value)
            if len(text) > 80:
                item.setToolTip(1, text[:2000])
            if isinstance(value, ReadFailed):
                item.setForeground(1, Qt.GlobalColor.darkRed)
            if _children(value):
                self._next_node += 1
                node = self._next_node
                self._nodes[node] = value
                item.setData(0, self._NODE_ROLE, node)
                item.addChild(QTreeWidgetItem([self._PLACEHOLDER, ""]))
            items.append(item)
        if len(entries) > TREE_MAX_CHILDREN:
            more = QTreeWidgetItem([
                "... {0:,} more".format(len(entries) - TREE_MAX_CHILDREN),
                "see Raw, or Open externally",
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
            self._add_children(item, _children(self._nodes.pop(node)))

    def _show_message(self, text: str) -> None:
        self.message.setText(text)
        self._stack.setCurrentWidget(self.message)
