"""One file, shown by the viewer its extension calls for (amendment A9).

The figure, table, record and text viewers are created the first time they
are needed. A .txt is offered to the table viewer first and handed to the
text viewer when its lines do not split consistently. A point cloud - any
file of a ``pointcloud`` artifact, or a .las / .laz - is never read.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLabel, QStackedWidget, QVBoxLayout, QWidget

from ._common import file_kind
from .figure import FigureViewer
from .info import FileInfoView
from .record import RecordViewer, TextViewer
from .table import TableViewer

__all__ = ["FileViewer"]


class FileViewer(QWidget):
    """``show_file(path, artifact_type)``; ``loaded`` once the file is shown
    (at once for a point cloud, another file or a missing one)."""

    loaded = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._path: Path | None = None
        self._artifact_type: str | None = None
        self._kind = "none"
        self._viewers: dict[str, QWidget] = {}

        self.message = QLabel("", self)
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)
        self._stack = QStackedWidget(self)
        self._stack.addWidget(self.message)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._stack)

    # -- public ------------------------------------------------------------- #

    def show_file(self, path: Path, artifact_type: str | None = None) -> None:
        self._stop_reads()
        self._path = Path(path)
        self._artifact_type = artifact_type
        kind = file_kind(self._path, artifact_type)
        if not self._path.is_file():
            self._kind = "missing"
            self._show_message("File not found: {0}".format(self._path))
            self.loaded.emit()
            return
        self._kind = kind
        if kind in ("pointcloud", "other"):
            view = self._viewer("info")
            view.show_file(self._path, pointcloud=kind == "pointcloud")
            self._stack.setCurrentWidget(view)
            self.loaded.emit()
            return
        if kind == "table_or_text":
            view = self._viewer("table")
            view.load(self._path, require_table=True)
        else:
            view = self._viewer(kind)
            view.load(self._path)
        self._stack.setCurrentWidget(view)

    def reload(self) -> None:
        """A14: the file shown changed on disk - show it again, the viewer
        keeping its place where it can: a figure stays on screen while it is
        read again and, at the same size, keeps its zoom and position; any
        other file is shown again from the start."""
        if self._path is None:
            return
        view = self._viewers.get("figure")
        if self._kind == "figure" and view is not None and self._path.is_file():
            view.load(self._path, keep_view=True)
            self._stack.setCurrentWidget(view)
            return
        self.show_file(self._path, self._artifact_type)

    def clear(self) -> None:
        self._stop_reads()
        self._path = None
        self._kind = "none"
        self._show_message("")

    def kind(self) -> str:
        """What is shown: 'figure', 'table', 'record', 'text', 'pointcloud',
        'other', 'missing' or 'none' ('table_or_text' until a .txt is read)."""
        return self._kind

    def path(self) -> Path | None:
        return self._path

    def current_viewer(self) -> QWidget:
        return self._stack.currentWidget()

    def viewer(self, name: str) -> QWidget | None:
        """The 'figure', 'table', 'record', 'text' or 'info' widget, if made."""
        return self._viewers.get(name)

    def is_busy(self) -> bool:
        current = self._stack.currentWidget()
        return getattr(current, "state", lambda: "ready")() == "loading"

    def message_text(self) -> str:
        return self.message.text()

    # -- internals ---------------------------------------------------------- #

    def _viewer(self, name: str) -> QWidget:
        view = self._viewers.get(name)
        if view is None:
            view = {
                "figure": FigureViewer,
                "table": TableViewer,
                "record": RecordViewer,
                "text": TextViewer,
                "info": FileInfoView,
            }[name](self)
            if name == "table":
                view.not_a_table.connect(self._on_not_a_table)
            if hasattr(view, "loaded"):
                view.loaded.connect(self._on_viewer_loaded)
            self._viewers[name] = view
            self._stack.addWidget(view)
        return view

    def _on_viewer_loaded(self) -> None:
        # A .txt that is not a table has already moved on to the text viewer
        # (not_a_table comes before loaded), so the table's 'loaded' is stale.
        if self.sender() is not self._stack.currentWidget():
            return
        if self._kind == "table_or_text":
            self._kind = "table"
        self.loaded.emit()

    def _on_not_a_table(self, path: Path) -> None:
        if path != self._path:
            return
        self._kind = "text"
        view = self._viewer("text")
        view.load(path)
        self._stack.setCurrentWidget(view)

    def _stop_reads(self) -> None:
        for view in self._viewers.values():
            if hasattr(view, "clear"):
                view.clear()

    def _show_message(self, text: str) -> None:
        self.message.setText(text)
        self._stack.setCurrentWidget(self.message)
