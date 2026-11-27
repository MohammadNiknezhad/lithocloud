"""The Results view (amendment A9, 2026-11-24): one result opened from the
artifact list - its label, the run it belongs to, its caption, the list of
its files and the selected file in the viewer its extension calls for.

It lives in a tab beside the engine panel (main_window). The label and the
caption are the engine manifest's texts, shown as plain text; a result whose
output the manifest no longer declares opens under its key, without caption.

Amendment A14 (2026-11-27): a live result - of the running run, or of a run
that did not finish - opens here too. Under the run line it says "Run in
progress - this result can still change. Updated HH:MM:SS." (or that the run
did not finish and the result is not registered). When it gains a file the
file list grows and the file shown stays selected; a file shown is read again
once it is stable after a change (a figure of the same size keeps its zoom),
and while it is being written it is not read - a line says so. When the run
registers the result, the same result stays open (same id) and loses its
line.
"""

from __future__ import annotations

import os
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

from lithocloud.core import ArtifactError, LiveFile, LiveResult, LiveRun, ResultEntry
from lithocloud.core.results import run_name

from .live_results import BEING_WRITTEN_TEXT, in_progress_text, not_finished_text
from .viewers import FileViewer
from .viewers._common import plain_tooltip

__all__ = ["PLACEHOLDER_TEXT", "ResultsView"]

PLACEHOLDER_TEXT = "Double-click a result in the list on the left (or select it and press Enter) to open it here."
_PATH_ROLE = Qt.ItemDataRole.UserRole
#: the file list is sized to its names, within these bounds (pixels)
_LIST_MIN, _LIST_MAX = 110, 320


def _stat(path: Path) -> tuple[int, int] | None:
    try:
        stat = os.stat(path)
    except OSError:
        return None
    return stat.st_size, stat.st_mtime_ns


class ResultsView(QWidget):
    """``show_entry(entry)`` opens one result with its first file selected;
    A14: ``show_entry(entry, live=(run, result))`` a live one, and
    ``update_live(entry, run, result)`` its new reading."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._entry: ResultEntry | None = None
        #: A14: the live run and result shown, or None (a registered result)
        self._live: tuple[LiveRun, LiveResult] | None = None
        #: the (size, mtime ns) of the file in the viewer when it was read
        self._shown_stat: tuple[int, int] | None = None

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

        # A14: "Run in progress ..." / "This run did not finish ..."
        self.live_label = QLabel("", self)
        self.live_label.setTextFormat(Qt.TextFormat.PlainText)
        self.live_label.setWordWrap(True)
        self.live_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        font = self.live_label.font()
        font.setItalic(True)
        self.live_label.setFont(font)
        self.live_label.setVisible(False)

        self.caption_label = QLabel("", self)
        self.caption_label.setTextFormat(Qt.TextFormat.PlainText)
        self.caption_label.setWordWrap(True)
        self.caption_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.caption_label.setStyleSheet(
            "QLabel { border-left: 3px solid palette(mid); padding: 4px 8px; }"
        )

        # A14: the file shown is being written
        self.file_state_label = QLabel("", self)
        self.file_state_label.setTextFormat(Qt.TextFormat.PlainText)
        self.file_state_label.setWordWrap(True)
        self.file_state_label.setStyleSheet("color: gray;")
        self.file_state_label.setVisible(False)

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
        content_layout.addWidget(self.live_label)
        content_layout.addWidget(self.caption_label)
        content_layout.addWidget(self.file_state_label)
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

    def show_entry(
        self,
        entry: ResultEntry,
        *,
        live: tuple[LiveRun, LiveResult] | None = None,
        keep: bool = False,
    ) -> None:
        """Open *entry* with its first file selected. A14: *live* - the run
        and the live result it was built from; *keep* - the same result is
        already open (a live result its run has now registered, or a new
        reading): the file shown stays selected and is read again only when
        it changed on disk."""
        if keep and self._entry is not None and self._entry.artifact.artifact_id == entry.artifact.artifact_id:
            self._update(entry, live)
            return
        self._entry = entry
        self._live = live
        self._set_texts()
        self._fill_files(keep_path=None)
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
            self._show_current()
        else:
            self._shown_stat = None
            self.file_state_label.setVisible(False)
            self.file_viewer.clear()
            self.file_viewer.message.setText(
                "The result lists no file that can be found: {0}".format(entry.artifact.artifact_id)
            )

    def update_live(self, entry: ResultEntry, run: LiveRun, result: LiveResult) -> None:
        """A14: a new reading of the live result shown."""
        self.show_entry(entry, live=(run, result), keep=True)

    def clear(self) -> None:
        """Back to the placeholder; stops any read in progress."""
        self._entry = None
        self._live = None
        self._shown_stat = None
        self.file_viewer.clear()
        self.file_list.clear()
        self.live_label.setVisible(False)
        self.file_state_label.setVisible(False)
        self._stack.setCurrentWidget(self.placeholder)

    def entry(self) -> ResultEntry | None:
        return self._entry

    def live(self) -> tuple[LiveRun, LiveResult] | None:
        """A14: the live run and result shown, or None."""
        return self._live

    def title_text(self) -> str:
        return self.title_label.text()

    def run_text(self) -> str:
        return self.run_label.text()

    def live_text(self) -> str:
        """A14: the line under the run line, or '' when there is none."""
        return self.live_label.text() if not self.live_label.isHidden() else ""

    def file_state_text(self) -> str:
        """A14: 'being written ...' while the file shown changes, else ''."""
        return self.file_state_label.text() if not self.file_state_label.isHidden() else ""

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

    def _set_texts(self) -> None:
        entry = self._entry
        artifact = entry.artifact
        self.title_label.setText(entry.title)
        self.title_label.setToolTip("output key: {0}".format(entry.key))
        detail = "{0} {1}".format(artifact.engine or "?", artifact.engine_version).strip()
        self.run_label.setText(
            "Run {0} ({1}, action {2})".format(run_name(artifact), detail, artifact.action or "?")
        )
        if self._live is None:
            self.live_label.setText("")
            self.live_label.setVisible(False)
        else:
            run, result = self._live
            text = in_progress_text(result.changed) if run.status == "running" else not_finished_text(run.ending)
            self.live_label.setText(text)
            self.live_label.setVisible(True)
        caption = entry.caption
        self.caption_label.setText(caption or "")
        self.caption_label.setVisible(bool(caption))

    def _fill_files(self, keep_path: Path | None) -> bool:
        """List the result's files; with *keep_path*, keep that file selected.
        True when the selection had to move (the file kept is gone)."""
        artifact = self._entry.artifact
        self.file_list.blockSignals(True)
        self.file_list.clear()
        try:
            paths = artifact.paths
        except ArtifactError:
            paths = ()
        kept_row = -1
        for row, (name, path) in enumerate(zip(artifact.files, paths)):
            exists = path.is_file()
            item = QListWidgetItem(name if exists else "{0} (missing)".format(name))
            item.setData(_PATH_ROLE, str(path))
            item.setToolTip(plain_tooltip(str(path)))
            self.file_list.addItem(item)
            if keep_path is not None and path == keep_path:
                kept_row = row
        moved = False
        if keep_path is not None:
            if kept_row >= 0:
                self.file_list.setCurrentRow(kept_row)
            elif self.file_list.count():
                self.file_list.setCurrentRow(0)
                moved = True
        self.file_list.blockSignals(False)
        was_shown = not self.file_list.isHidden()
        self.file_list.setVisible(self.file_list.count() > 1)
        if not was_shown and self.file_list.count() > 1 and keep_path is not None:
            self._size_file_list()
        return moved

    def _update(self, entry: ResultEntry, live: tuple[LiveRun, LiveResult] | None) -> None:
        current = self.current_file()
        self._entry = entry
        self._live = live
        self._set_texts()
        moved = self._fill_files(keep_path=current)
        if current is None:
            if self.file_list.count():
                self.file_list.blockSignals(True)
                self.file_list.setCurrentRow(0)
                self.file_list.blockSignals(False)
                self._show_current()
            return
        if moved:
            self._show_current()
            return
        self._check_current()

    def _live_file(self, path: Path | None) -> LiveFile | None:
        if self._live is None or path is None:
            return None
        return next((item for item in self._live[1].files if item.path == path), None)

    def _show_current(self) -> None:
        """Show the file selected - not while it is being written (A14)."""
        path = self.current_file()
        if path is None or self._entry is None:
            return
        live_file = self._live_file(path)
        if live_file is not None and not live_file.stable:
            self._shown_stat = None
            self.file_viewer.clear()
            self.file_state_label.setText(BEING_WRITTEN_TEXT)
            self.file_state_label.setVisible(True)
            return
        self.file_state_label.setVisible(False)
        self._shown_stat = live_file.version if live_file is not None else _stat(path)
        self.file_viewer.show_file(path, self._entry.artifact.type)

    def _check_current(self) -> None:
        """A new reading of the result shown: the file selected is read again
        once it is stable after a change (the viewer keeps its place where it
        can); while it changes, a line says it is being written."""
        path = self.current_file()
        if path is None:
            return
        live_file = self._live_file(path)
        if live_file is not None and not live_file.stable:
            self.file_state_label.setText(BEING_WRITTEN_TEXT)
            self.file_state_label.setVisible(True)
            return
        self.file_state_label.setVisible(False)
        now = live_file.version if live_file is not None else _stat(path)
        if self._shown_stat is None:
            self._shown_stat = now
            self.file_viewer.show_file(path, self._entry.artifact.type)
        elif now != self._shown_stat:
            self._shown_stat = now
            self.file_viewer.reload()

    def _on_file_changed(self, current: QListWidgetItem | None, _previous) -> None:
        if current is None or self._entry is None:
            return
        self._show_current()
