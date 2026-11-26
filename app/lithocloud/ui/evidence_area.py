"""The evidence beside a question (amendment A7, 2026-11-26).

The Question tab's ``evidence_tabs`` start with V10's *Context*; this area
adds, after it, the evidence the prompts entry declares: first the tabs its
``evidence_command`` writes (when the command has ended), then one tab per
file its ``evidence`` globs match (at once). Each tab uses the A9 viewers:

* a tab of one file: one FileViewer;
* a tab of exactly two figures: both side by side when the tab is wide
  enough (each at least 320 px and the viewers' own minimum), otherwise a
  list and the figure chosen in it - both viewers are kept, nothing is read
  twice;
* any other tab: a list of its files and one FileViewer.

A tab reads its files only when it is first shown; a table or text file
above :data:`MAX_TABLE_BYTES` is never read (file information instead), nor
is a point cloud. Tables sort as in A9 and their rows are selectable, one at
a time; the operator's row selection (a click, or the arrow keys) is what
``row_fill`` uses - a focus-in selects nothing, so no row is ever chosen for
the operator. The area emits ``row_selected(answer label, field texts)``;
the Question tab puts them into the panel (never choosing, never sending).

The command runs when a question is shown and again each time the question
comes back after an answer; one at a time (a newer request waits for the
older one's end); its failure or a timeout is one line, and the panel stays
usable. The tab the operator was on is kept across a refresh - a command
tab is selected again when the command's tabs arrive, unless the operator
picked another tab meanwhile.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QLabel,
    QListWidget,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from lithocloud.core import Action, Engine
from lithocloud.core.evidence import EvidenceTab, evidence_dir, glob_tabs
from lithocloud.core.manifest import ManifestError, render_prompt_command
from lithocloud.core.prompt_panel import PanelSpec

from .evidence_command import EvidenceCommand, EvidenceOutcome
from .prompt_panel import button_text
from .viewers import FileViewer
from .viewers._common import file_kind
from .viewers.figure import FigureViewer
from .viewers.info import FileInfoView

__all__ = ["EvidenceArea", "EvidenceContext", "MAX_TABLE_BYTES", "RUNNING_TEXT"]

#: a table or text file larger than this is never read in a tab
MAX_TABLE_BYTES = 50 * 1024 * 1024
RUNNING_TEXT = "Running the evidence command..."
_TABLE_SUFFIXES = (".csv", ".tsv", ".txt")
#: each figure of a pair gets at least this many pixels side by side
PAIR_MIN_EACH = 320
_PAIR_HYSTERESIS = 24


@dataclass
class EvidenceContext:
    """What the evidence command of a driven job is rendered with."""

    run_dir: Path
    engine: Engine
    action: Action
    python: str
    params_file: Path | None = None
    inputs: Mapping[str, Any] = field(default_factory=dict)


def _too_large(path: Path) -> bool:
    try:
        return path.suffix.lower() in _TABLE_SUFFIXES and path.stat().st_size > MAX_TABLE_BYTES
    except OSError:
        return False


class _FileShow(QWidget):
    """One file, read only when :meth:`load` is first called."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.viewer = FileViewer(self)
        self.info = FileInfoView(self)
        self.big_note = QLabel("", self)
        self.big_note.setWordWrap(True)
        self._stack = QStackedWidget(self)
        self._stack.addWidget(self.viewer)
        page = QWidget(self)
        page_layout = QVBoxLayout(page)
        page_layout.addWidget(self.big_note)
        page_layout.addWidget(self.info, 1)
        self._stack.addWidget(page)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._stack)
        self.path: Path | None = None

    def load(self, path: Path) -> None:
        self.path = Path(path)
        if _too_large(self.path):
            self.big_note.setText(
                "This file is larger than {0} MB: it is not read here - open it externally.".format(
                    MAX_TABLE_BYTES // (1024 * 1024)))
            self.info.show_file(self.path, pointcloud=False)
            self._stack.setCurrentIndex(1)
            return
        self._stack.setCurrentIndex(0)
        self.viewer.show_file(self.path)

    def release(self) -> None:
        self.viewer.clear()
        self.info.clear()


class EvidenceTabWidget(QWidget):
    """One evidence tab (see the module docstring); reads when first shown."""

    #: (file name, header labels, whole values of the selected row)
    row_selected = Signal(str, object, object)

    def __init__(self, tab: EvidenceTab, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.tab = tab
        self.key = (tab.source, tuple(str(path) for path in tab.files))
        self._loaded = False
        self.pair = len(tab.files) == 2 and all(file_kind(path) == "figure" for path in tab.files)
        self.shows: list[_FileShow] = []
        self.figures: list[FigureViewer] = []
        self.file_list: QListWidget | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        if self.pair:
            self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
            self.splitter.setChildrenCollapsible(False)
            self.file_list = QListWidget(self.splitter)
            for path in tab.files:
                self.file_list.addItem(path.name)
                viewer = FigureViewer(self.splitter)
                self.figures.append(viewer)
            self.file_list.currentRowChanged.connect(lambda _row: self._apply_pair_mode())
            layout.addWidget(self.splitter)
            self.side_by_side = True
        elif len(tab.files) == 1:
            show = _FileShow(self)
            self.shows.append(show)
            layout.addWidget(show)
        else:
            splitter = QSplitter(Qt.Orientation.Horizontal, self)
            splitter.setChildrenCollapsible(False)
            self.file_list = QListWidget(splitter)
            for path in tab.files:
                self.file_list.addItem(path.name)
            show = _FileShow(splitter)
            self.shows.append(show)
            splitter.setStretchFactor(1, 1)
            self.file_list.currentRowChanged.connect(self._on_file_row)
            layout.addWidget(splitter)
        for show in self.shows:
            show.viewer.loaded.connect(lambda s=show: self._on_loaded(s))

    # -- loading ---------------------------------------------------------------- #

    def ensure_loaded(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        if self.pair:
            for path, viewer in zip(self.tab.files, self.figures):
                viewer.load(path)
            self.file_list.setCurrentRow(0)
            self._apply_pair_mode()
        elif self.file_list is not None:
            self.file_list.setCurrentRow(0)
        else:
            self.shows[0].load(self.tab.files[0])

    def is_loaded(self) -> bool:
        return self._loaded

    def release(self) -> None:
        """Stop every read before the tab goes."""
        for show in self.shows:
            show.release()
        for viewer in self.figures:
            viewer.clear()

    def _on_file_row(self, row: int) -> None:
        if 0 <= row < len(self.tab.files):
            self.shows[0].load(self.tab.files[row])

    # -- a pair of figures -------------------------------------------------------- #

    def pair_threshold(self) -> int:
        need = max(PAIR_MIN_EACH, max((v.minimumSizeHint().width() for v in self.figures), default=0))
        return max(2 * PAIR_MIN_EACH, 2 * need + self.splitter.handleWidth() + 8)

    def _apply_pair_mode(self, width: int | None = None) -> None:
        """Side by side, or a list and one figure, for this width (the
        tab's own by default)."""
        if not self.pair:
            return
        width = self.width() if width is None else width
        threshold = self.pair_threshold()
        if self.side_by_side and width < threshold - _PAIR_HYSTERESIS:
            self.side_by_side = False
        elif not self.side_by_side and width >= threshold + _PAIR_HYSTERESIS:
            self.side_by_side = True
        self.file_list.setVisible(not self.side_by_side)
        chosen = max(0, self.file_list.currentRow())
        for index, viewer in enumerate(self.figures):
            viewer.setVisible(self.side_by_side or index == chosen)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        self._apply_pair_mode()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().showEvent(event)
        self._apply_pair_mode()

    # -- tables and row_fill ------------------------------------------------------ #

    def table_viewer(self):
        """The table viewer shown, if the file shown is a table."""
        if not self.shows:
            return None
        viewer = self.shows[0].viewer
        if viewer.kind() != "table":
            return None
        return viewer.viewer("table")

    def _on_loaded(self, show: _FileShow) -> None:
        table = show.viewer.viewer("table") if show.viewer.kind() == "table" else None
        if table is None:
            return
        view = table.view
        view.setSelectionBehavior(view.SelectionBehavior.SelectRows)
        view.setSelectionMode(view.SelectionMode.SingleSelection)
        view.clearSelection()
        # each load replaces the selection model: connect again
        view.selectionModel().selectionChanged.connect(
            lambda _sel, _desel, t=table: self._on_selection(t))

    def _on_selection(self, table) -> None:
        rows = {index.row() for index in table.view.selectionModel().selectedRows()}
        if len(rows) != 1:
            return
        (row,) = rows
        model = table.view.model()
        header = [model.headerData(column, Qt.Orientation.Horizontal) for column in range(model.columnCount())]
        data = table.table_data()
        raw_header = list(data.header) if data is not None else header
        values = [model.full_cell(row, column) for column in range(model.columnCount())]
        path = table.path()
        self.row_selected.emit(path.name if path is not None else "", raw_header, values)


class EvidenceArea(QObject):
    """Builds and refreshes the evidence tabs of one QuestionView."""

    #: (answer label, {field key: text}) - a row filled fields; never sends
    row_selected = Signal(str, object)

    def __init__(self, tabs: QTabWidget, status: QLabel, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.tabs = tabs
        self.status = status
        self.spec: PanelSpec | None = None
        self.context: EvidenceContext | None = None
        self.prompt_id: str | None = None
        self._command: EvidenceCommand | None = None
        self._pending: tuple | None = None     # (generation) waiting for the running command's end
        self._generation = 0
        self._rebuilding = False
        self._wanted: tuple | None = None       # a command tab to select when it arrives
        self._lines: dict[str, str] = {}
        tabs.currentChanged.connect(self._on_current_changed)

    # -- public ---------------------------------------------------------------- #

    def evidence_widgets(self) -> list[EvidenceTabWidget]:
        return [self.tabs.widget(i) for i in range(self.tabs.count())
                if isinstance(self.tabs.widget(i), EvidenceTabWidget)]

    def tab_labels(self) -> list[str]:
        return [self.tabs.tabText(i).replace("&&", "&") for i in range(self.tabs.count())
                if isinstance(self.tabs.widget(i), EvidenceTabWidget)]

    def command_running(self) -> bool:
        return self._command is not None and self._command.running

    def show(
        self,
        spec: PanelSpec | None,
        prompt_id: str | None,
        context: EvidenceContext | None,
        *,
        keep_tab: bool = False,
    ) -> None:
        """A question of an entry is shown: list its glob tabs now and run
        its command. *keep_tab* - the same entry come back after an answer -
        keeps the tab the operator was on; a new question opens on Context."""
        current = self.tabs.currentWidget()
        keep = current.key if keep_tab and isinstance(current, EvidenceTabWidget) else None
        if not keep_tab:
            self.tabs.setCurrentIndex(0)
        self.spec, self.prompt_id, self.context = spec, prompt_id, context
        self._generation += 1
        self._lines = {}
        self._rebuild(command_tabs=[], keep=keep)
        self._wanted = keep if keep is not None and keep[0] == "command" else None
        if spec is not None and spec.evidence_command and context is not None and prompt_id:
            self._request_command()
        else:
            self.cancel_command()               # another entry's command: not wanted now
        self._show_status()

    def clear(self) -> None:
        """No question waits: the evidence tabs go, a running command is
        stopped."""
        self.spec = None
        self._generation += 1
        self._wanted = None
        self._pending = None
        if self._command is not None:
            self._command.abandon()
            self._command = None
        self._rebuild(command_tabs=[], keep=None)
        self._lines = {}
        self._show_status()

    def cancel_command(self) -> None:
        """An answer was sent: a command still running is stopped (its result
        would describe the question before the answer)."""
        self._pending = None
        if self._command is not None and self._command.running:
            self._command.cancel()

    def shutdown(self) -> None:
        """The window closes: stop everything, report nothing."""
        self._pending = None
        if self._command is not None:
            self._command.abandon()
            self._command = None
        for widget in self.evidence_widgets():
            widget.release()

    # -- the command ------------------------------------------------------------ #

    def _request_command(self) -> None:
        if self._command is not None and self._command.running:
            self._pending = (self._generation,)
            self._command.cancel()              # the next one starts after its end
            self._set_line("command", RUNNING_TEXT)
            return
        self._start_command()

    def _start_command(self) -> None:
        context, spec = self.context, self.spec
        if context is None or spec is None or not spec.evidence_command or not self.prompt_id:
            return
        try:
            argv = render_prompt_command(
                context.engine, context.action, spec.evidence_command,
                python=context.python, run_dir=context.run_dir, params_file=context.params_file,
                inputs=dict(context.inputs), prompt_id=self.prompt_id,
                evidence_dir=evidence_dir(context.run_dir, self.prompt_id),
            )
        except (ManifestError, ValueError) as exc:
            self._set_line("command", "The evidence command could not run: {0}".format(exc))
            return
        command = EvidenceCommand(argv, context.engine.working_dir(), context.run_dir, self.prompt_id, self)
        generation = self._generation
        command.finished.connect(lambda outcome, c=command, g=generation: self._on_command_finished(c, g, outcome))
        self._command = command
        self._set_line("command", RUNNING_TEXT)
        command.start()

    def _on_command_finished(self, command: EvidenceCommand, generation: int, outcome: EvidenceOutcome) -> None:
        if command is not self._command:
            return
        self._command = None
        command.deleteLater()
        if self._pending is not None:
            self._pending = None
            self._start_command()                 # the newer request, now that the older one ended
            return
        if generation != self._generation:
            return                                # a stale result (another question)
        if outcome.status == "cancelled":
            self._set_line("command", "")
            return
        if outcome.status != "done" or outcome.answer is None:
            self._set_line("command", "The evidence command could not run: {0}".format(outcome.reason))
            return
        self._set_line("command", "")
        self._lines["notes"] = "\n".join(outcome.answer.notes)
        self._insert_command_tabs(list(outcome.answer.tabs))
        if self._wanted is not None:
            self._select(self._wanted)
        self._wanted = None
        self._show_status()

    # -- tabs ------------------------------------------------------------------- #

    def _rebuild(self, *, command_tabs: list[EvidenceTab], keep: tuple | None) -> None:
        self._rebuilding = True
        try:
            current_index = self.tabs.currentIndex()
            for widget in self.evidence_widgets():
                index = self.tabs.indexOf(widget)
                widget.release()
                self.tabs.removeTab(index)
                widget.deleteLater()
            if current_index > 0:
                self.tabs.setCurrentIndex(0)
            tabs: list[EvidenceTab] = list(command_tabs)
            if self.spec is not None and self.context is not None and self.spec.evidence is not None:
                shown = [path for tab in command_tabs for path in tab.files]
                globbed, dropped = glob_tabs(self.context.run_dir, self.spec.evidence, exclude=shown)
                tabs.extend(globbed)
                self._lines["dropped"] = (
                    "{0} more matching file{1} not shown".format(dropped, "s are" if dropped != 1 else " is")
                    if dropped else "")
            for tab in tabs:
                widget = EvidenceTabWidget(tab)
                widget.row_selected.connect(self._on_row_selected)
                self.tabs.addTab(widget, button_text(tab.label))
        finally:
            self._rebuilding = False
        if keep is not None and not self._select(keep):
            self.tabs.setCurrentIndex(0)

    def _insert_command_tabs(self, command_tabs: list[EvidenceTab]) -> None:
        """The command's tabs go first; a glob tab showing one of their files
        goes; every other tab stays as it is (its sort, selection, zoom)."""
        from lithocloud.core.evidence import _key
        shown = {_key(path) for tab in command_tabs for path in tab.files}
        current = self.tabs.currentWidget()
        self._rebuilding = True
        try:
            for widget in self.evidence_widgets():
                if widget.tab.source != "command" and any(_key(path) in shown for path in widget.tab.files):
                    widget.release()
                    self.tabs.removeTab(self.tabs.indexOf(widget))
                    widget.deleteLater()
            for offset, tab in enumerate(command_tabs, start=1):
                widget = EvidenceTabWidget(tab)
                widget.row_selected.connect(self._on_row_selected)
                self.tabs.insertTab(offset, widget, button_text(tab.label))
        finally:
            self._rebuilding = False
        if current is not None and self.tabs.indexOf(current) < 0:
            self.tabs.setCurrentIndex(0)           # its file is a command tab's now

    def _select(self, key: tuple) -> bool:
        for widget in self.evidence_widgets():
            if widget.key == key:
                self.tabs.setCurrentWidget(widget)
                widget.ensure_loaded()
                return True
        return False

    def _on_current_changed(self, index: int) -> None:
        if self._rebuilding:
            return
        widget = self.tabs.widget(index)
        if isinstance(widget, EvidenceTabWidget):
            widget.ensure_loaded()
        self._wanted = None                       # the operator chose a tab

    def _on_row_selected(self, file_name: str, header: list, values: list) -> None:
        if self.spec is None:
            return
        problems: list[str] = []
        for fill in self.spec.row_fill:
            if fill.file != file_name:
                continue
            texts: dict[str, str] = {}
            missing = []
            for column, key in fill.map:
                if column in header:
                    texts[key] = values[header.index(column)]
                else:
                    missing.append(column)
            if missing:
                problems.append("row_fill: column {0} not in {1}".format(
                    ", ".join(repr(m) for m in missing), file_name))
            if texts:
                self.row_selected.emit(fill.answer, texts)
        self._set_line("fill", "; ".join(problems))

    # -- status ----------------------------------------------------------------- #

    def _set_line(self, key: str, text: str) -> None:
        self._lines[key] = text
        self._show_status()

    def status_lines(self) -> list[str]:
        order = ("command", "fill", "notes", "dropped", "panel")
        return [self._lines[key] for key in order if self._lines.get(key)]

    def set_panel_line(self, text: str) -> None:
        self._set_line("panel", text)

    def _show_status(self) -> None:
        lines = self.status_lines()
        self.status.setText("\n".join(lines))
        self.status.setVisible(bool(lines))
