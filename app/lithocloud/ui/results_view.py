"""The Results view (amendment A9, 2026-11-24): one result opened from the
artifact list - its label, the run it belongs to, its caption, the list of
its files and the selected file in the viewer its extension calls for.

It lives in a tab beside the engine panel (main_window). The label and the
caption are the engine manifest's texts, shown as plain text; a result whose
output the manifest no longer declares opens under its key, without caption.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QLabel,
    QListWidget,
    QListWidgetItem,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from lithocloud.core import ArtifactError, ResultEntry
from lithocloud.core.results import run_name

from .viewers import FileViewer
from .viewers._common import plain_tooltip

__all__ = ["PLACEHOLDER_TEXT", "ResultsView"]

PLACEHOLDER_TEXT = "Double-click a result in the list on the left (or select it and press Enter) to open it here."
_PATH_ROLE = Qt.ItemDataRole.UserRole
#: the file list is sized to its names, within these bounds (pixels)
_LIST_MIN, _LIST_MAX = 110, 320


class ResultsView(QWidget):
    """``show_entry(entry)`` opens one result with its first file selected."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._entry: ResultEntry | None = None

        self.title_label = QLabel("", self)
        title_font = self.title_label.font()
        title_font.setBold(True)
        title_font.setPointSizeF(title_font.pointSizeF() * 1.3)
        self.title_label.setFont(title_font)
        self.title_label.setTextFormat(Qt.TextFormat.PlainText)
        self.title_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.title_label.setWordWrap(True)

        self.run_label = QLabel("", self)
        self.run_label.setTextFormat(Qt.TextFormat.PlainText)
        self.run_label.setStyleSheet("color: gray;")
        self.run_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.run_label.setWordWrap(True)
        # a long run folder name must not widen the window's middle zone
        self.run_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

        self.caption_label = QLabel("", self)
        self.caption_label.setTextFormat(Qt.TextFormat.PlainText)
        self.caption_label.setWordWrap(True)
        self.caption_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.caption_label.setStyleSheet(
            "QLabel { border-left: 3px solid palette(mid); padding: 4px 8px; }"
        )

        self.file_list = QListWidget(self)
        self.file_list.currentItemChanged.connect(self._on_file_changed)
        self.file_viewer = FileViewer(self)

        self._body = QSplitter(Qt.Orientation.Horizontal, self)
        self._body.addWidget(self.file_list)
        self._body.addWidget(self.file_viewer)
        self._body.setStretchFactor(0, 0)
        self._body.setStretchFactor(1, 1)
        self._body.setSizes([180, 620])
        self._body.setCollapsible(0, False)  # a drag never hides the list ...
        self._body.setCollapsible(1, False)  # ... nor the viewer
        # the operator's own drag of the file list wins over the automatic
        # width for the rest of the session (review NEW-LIST-2)
        self._list_dragged = False
        self._body.splitterMoved.connect(self._on_splitter_moved)

        content = QWidget(self)
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(4, 4, 4, 4)
        content_layout.addWidget(self.title_label)
        content_layout.addWidget(self.run_label)
        content_layout.addWidget(self.caption_label)
        content_layout.addWidget(self._body, 1)

        self.placeholder = QLabel(PLACEHOLDER_TEXT, self)
        self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.placeholder.setWordWrap(True)
        self.placeholder.setStyleSheet("color: gray;")

        self._stack = QStackedWidget(self)
        self._stack.addWidget(self.placeholder)
        self._stack.addWidget(content)
        self._content = content
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._stack)

    # -- public ------------------------------------------------------------- #

    def show_entry(self, entry: ResultEntry) -> None:
        artifact = entry.artifact
        self._entry = entry
        self.title_label.setText(entry.title)
        self.title_label.setToolTip("output key: {0}".format(entry.key))
        detail = "{0} {1}".format(artifact.engine or "?", artifact.engine_version).strip()
        self.run_label.setText(
            "Run {0} ({1}, action {2})".format(run_name(artifact), detail, artifact.action or "?")
        )
        caption = entry.caption
        self.caption_label.setText(caption or "")
        self.caption_label.setVisible(bool(caption))

        self.file_list.blockSignals(True)
        self.file_list.clear()
        try:
            paths = artifact.paths
        except ArtifactError:
            paths = ()
        for name, path in zip(artifact.files, paths):
            exists = path.is_file()
            item = QListWidgetItem(name if exists else "{0} (missing)".format(name))
            item.setData(_PATH_ROLE, str(path))
            item.setToolTip(plain_tooltip(str(path)))
            self.file_list.addItem(item)
        self.file_list.blockSignals(False)
        self.file_list.setVisible(self.file_list.count() > 1)
        self._stack.setCurrentWidget(self._content)
        if self.file_list.count() > 1:
            self._size_file_list()
            # the caller usually switches to this tab right after (main
            # window): size again once the page is shown and laid out
            QTimer.singleShot(0, self._size_file_list)

        if self.file_list.count():
            # select the first file and show it - directly, so it is shown
            # even when the list already had row 0 current
            self.file_list.blockSignals(True)
            self.file_list.setCurrentRow(0)
            self.file_list.blockSignals(False)
            self._on_file_changed(self.file_list.item(0), None)
        else:
            self.file_viewer.clear()
            self.file_viewer.message.setText(
                "The result lists no file that can be found: {0}".format(artifact.artifact_id)
            )

    def clear(self) -> None:
        """Back to the placeholder; stops any read in progress."""
        self._entry = None
        self.file_viewer.clear()
        self.file_list.clear()
        self._stack.setCurrentWidget(self.placeholder)

    def entry(self) -> ResultEntry | None:
        return self._entry

    def title_text(self) -> str:
        return self.title_label.text()

    def run_text(self) -> str:
        return self.run_label.text()

    def caption_text(self) -> str:
        """The caption shown, or '' when there is none."""
        return self.caption_label.text() if not self.caption_label.isHidden() else ""

    def file_names(self) -> list[str]:
        return [self.file_list.item(i).text() for i in range(self.file_list.count())]

    def file_list_shown(self) -> bool:
        return not self.file_list.isHidden()

    def current_file(self) -> Path | None:
        item = self.file_list.currentItem()
        return Path(item.data(_PATH_ROLE)) if item is not None else None

    def select_file(self, row: int) -> None:
        self.file_list.setCurrentRow(row)

    def _on_splitter_moved(self, *_args) -> None:
        self._list_dragged = True

    def _size_file_list(self) -> None:
        """Wide enough for the file names, within bounds; the viewer keeps
        the rest of the width. Never against the operator's own drag."""
        if self._list_dragged or self.file_list.isHidden() or not self.isVisible():
            return
        wanted = self.file_list.sizeHintForColumn(0) + 2 * self.file_list.frameWidth() + 12
        wanted = max(_LIST_MIN, min(_LIST_MAX, wanted))
        self._content.layout().activate()
        total = sum(self._body.sizes()) or self._body.width()
        if total > wanted:
            self._body.setSizes([wanted, total - wanted])

    # -- internals ---------------------------------------------------------- #

    def _on_file_changed(self, current: QListWidgetItem | None, _previous) -> None:
        if current is None or self._entry is None:
            return
        self.file_viewer.show_file(Path(current.data(_PATH_ROLE)), self._entry.artifact.type)
