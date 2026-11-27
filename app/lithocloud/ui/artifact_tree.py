"""Left zone: the project's results, one row per run, with lineage tooltips.

Amendment A9 (2026-11-24, Mohammad's choice): grouped by run, newest run
first, instead of by type. Under a run, the results its engine marks
``first`` come under a "Key results" heading and the others under "Other
results", each in manifest order; a run with no key result lists its results
directly. A result shows its manifest ``label`` instead of its key, and its
``caption`` heads the tooltip. Double-click or Enter opens a result
(``artifact_activated``); the context menu keeps Show in Explorer and, for a
point cloud, Open in CloudCompare.

Amendment A14 (2026-11-27): live results. The running job's run is the first
row from the moment it starts - ``<run folder>  ·  running``, "no result yet"
until its live file lists a stable file - and a run that did not finish but
left results is ``<run folder>  ·  incomplete`` (its results in the list's
"missing" grey), placed among the others by its start time. Their results are
grouped as every run's; each carries an in-memory Artifact built from the
live file (never registered, never an input: the engine panel gets only the
registered ones). A live update touches only its run's row: it never opens or
closes a run, never moves the selection, never scrolls the list, and nothing
is redrawn when nothing changed.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QMenu,
    QMessageBox,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from lithocloud.core import Artifact, Engine, LiveRun, ResultEntry, RunGroup, group_by_run

from . import file_actions
from .live_results import INCOMPLETE_SUFFIX, NO_RESULT_YET, RUNNING_SUFFIX, status_text
from .viewers._common import plain_tooltip

KEY_RESULTS = "Key results"
OTHER_RESULTS = "Other results"
MISSING_FILE = file_actions.MISSING_FILE_TEXT
CLOUDCOMPARE_FAILED = file_actions.CLOUDCOMPARE_FAILED_TEXT
EXPLORER_FAILED = "Explorer could not be started."
_ROLE = Qt.ItemDataRole.UserRole
#: A14: a run row's folder name (its text may carry '  ·  running'), a live
#: result's run name, and a live run row's layout (what a redraw compares)
_RUN_ROLE = Qt.ItemDataRole.UserRole + 1
_LIVE_ROLE = Qt.ItemDataRole.UserRole + 2
_LAYOUT_ROLE = Qt.ItemDataRole.UserRole + 3
# plain_tooltip (viewers/_common.py): a caption is the engine's text, shown as
# written, never as markup (reviews RESULTSVIEW-4, REG-CORRECTNESS-10)


def _params_summary(artifact: Artifact, limit: int = 4) -> str:
    items = list(artifact.params.items())
    shown = ", ".join("{0}={1}".format(k, v) for k, v in items[:limit])
    if len(items) > limit:
        shown += ", ..."
    return shown or "(none)"


def lineage_tooltip(artifact: Artifact) -> str:
    """Engine, action, params summary, inputs - the spec's tooltip content."""
    lines = [
        artifact.artifact_id,
        "type: {0}".format(artifact.type),
        "engine: {0} {1}".format(artifact.engine or "?", artifact.engine_version),
        "action: {0}".format(artifact.action or "?"),
        "params: {0}".format(_params_summary(artifact)),
    ]
    if artifact.inputs:
        lines.append("inputs:")
        lines.extend("  - {0}".format(input_id) for input_id in artifact.inputs)
    else:
        lines.append("inputs: (none)")
    if artifact.created:
        lines.append("created: {0}".format(artifact.created))
    if not artifact.exists:
        lines.append("!! file(s) missing on disk")
    return "\n".join(lines)


def result_tooltip(entry: ResultEntry) -> str:
    """The caption first (A9), then the output key and the lineage."""
    lines: list[str] = []
    if entry.caption:
        lines.extend(entry.caption.splitlines())
        lines.append("")
    lines.append("output: {0}".format(entry.key))
    lines.append(lineage_tooltip(entry.artifact))
    return "\n".join(lines)


def live_result_tooltip(entry: ResultEntry, run: LiveRun) -> str:
    """A14: a live result's tooltip - its first line says it is not
    registered (running) or that the run did not finish (incomplete), then
    the caption and the output key."""
    lines = [status_text(run), ""]
    if entry.caption:
        lines.extend(entry.caption.splitlines())
        lines.append("")
    lines.append("output: {0}".format(entry.key))
    lines.append("run: {0}".format(run.run_name))
    lines.append("engine: {0} {1}".format(run.engine or "?", run.engine_version))
    lines.append("action: {0}".format(run.action or "?"))
    lines.append("files: {0}".format(len(entry.artifact.files)))
    return "\n".join(lines)


def live_run_tooltip(run: LiveRun) -> str:
    lines = [
        status_text(run),
        "",
        run.run_name,
        "engine: {0} {1}".format(run.engine or "?", run.engine_version),
        "action: {0}".format(run.action or "?"),
        "results: {0}".format(len(run.results)),
    ]
    if run.started:
        lines.append("started: {0}".format(run.started))
    return "\n".join(lines)


def run_tooltip(group: RunGroup) -> str:
    lines = [
        group.run_name,
        "engine: {0} {1}".format(group.engine or "?", group.engine_version),
        "action: {0}".format(group.action or "?"),
        "results: {0}".format(len(group.entries)),
    ]
    if group.newest:
        lines.append("registered: {0}".format(group.newest))
    return "\n".join(lines)


class ArtifactTree(QWidget):
    """Runs and their results + a refresh button."""

    refresh_requested = Signal()
    artifact_activated = Signal(object)  # Artifact (double-click or Enter)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._artifacts: list[Artifact] = []
        #: A14: the running run (status "running") and the runs that did not finish
        self._live_runs: list[LiveRun] = []
        self._engines: list[Engine] = []
        self._expanded_runs: set[str] = set()
        #: runs seen by an earlier fill; None before the first one
        self._known_runs: set[str] | None = None
        self._rebuilding = False

        self._tree = QTreeWidget(self)
        self._tree.setHeaderLabels(["Results by run"])
        self._tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._tree.customContextMenuRequested.connect(self._context_menu)
        # itemActivated = double-click and Enter (A9: both open the result)
        self._tree.itemActivated.connect(self._on_activated)
        self._tree.itemExpanded.connect(lambda item: self._remember(item, True))
        self._tree.itemCollapsed.connect(lambda item: self._remember(item, False))

        refresh = QPushButton("Refresh", self)
        refresh.clicked.connect(self.refresh_requested)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._tree)
        layout.addWidget(refresh)

    # ------------------------------------------------------------------ #

    def set_engines(self, engines: list[Engine]) -> None:
        """The manifests that give labels, captions and the key results."""
        self._engines = list(engines)
        self._rebuild()

    def set_artifacts(self, artifacts: list[Artifact], live_runs: list[LiveRun] | None = None) -> None:
        """The registered results - and (A14), when given, the live runs:
        the running one and those that did not finish."""
        self._artifacts = list(artifacts)
        if live_runs is not None:
            self._live_runs = list(live_runs)
        self._rebuild()

    def artifacts(self) -> list[Artifact]:
        """The registered results (A14: never a live one)."""
        return list(self._artifacts)

    def live_runs(self) -> list[LiveRun]:
        return list(self._live_runs)

    def update_live_run(self, run: LiveRun) -> None:
        """A14: one live run's new reading. Only its row changes - in place
        when its results are the same ones, else its children are laid out
        again (a heading the operator closed stays closed; the current row
        and the place in the list are kept); a run not listed yet is put in
        as the first row, every other row untouched (the first reading of a
        job)."""
        known = [index for index, item in enumerate(self._live_runs) if item.run_name == run.run_name]
        if known:
            self._live_runs[known[0]] = run
        else:
            self._live_runs.insert(0, run)
        item = self.run_item(run.run_name)
        if item is not None and item.data(0, _LIVE_ROLE) is None:
            self._rebuild(keep_scroll=True)     # a registered run of that name - never a running job's
            return
        self._rebuilding = True
        try:
            if item is None:
                self._insert_live_row(run)
                return
            item.setText(0, self._live_title(run))
            item.setToolTip(0, plain_tooltip(live_run_tooltip(run)))
            entries = self._live_entries(run)
            if item.data(0, _LAYOUT_ROLE) == self._layout(entries):
                self._refresh_live_items(item, run, {e.artifact.artifact_id: e for e in entries})
            else:
                current = self._tree.currentItem()
                current_key = self._item_key(current) if current is not None and self._inside(current, item) else None
                closed = {item.child(index).text(0) for index in range(item.childCount())
                          if item.child(index).childCount() and not item.child(index).isExpanded()}
                scroll = self._scroll_position()
                while item.childCount():
                    item.removeChild(item.child(0))
                self._fill_live(item, run, entries)
                for index in range(item.childCount()):
                    if item.child(index).text(0) in closed:
                        item.child(index).setExpanded(False)
                if current_key is not None:
                    found = self._item_by_key(current_key)
                    self._tree.setCurrentItem(found if found is not None and self._shown(found) else item)
                self._restore_scroll(scroll)
        finally:
            self._rebuilding = False

    def run_item(self, run_name: str) -> QTreeWidgetItem | None:
        """The row of one run (by its folder name)."""
        for index in range(self._tree.topLevelItemCount()):
            item = self._tree.topLevelItem(index)
            if item.data(0, _RUN_ROLE) == run_name:
                return item
        return None

    def is_live(self, artifact_id: str) -> bool:
        """A14: whether the row of *artifact_id* is a live result."""
        item = self.item_for(artifact_id)
        return item is not None and item.data(0, _LIVE_ROLE) is not None

    def selected_artifact(self) -> Artifact | None:
        item = self._tree.currentItem()
        if item is None:
            return None
        data = item.data(0, _ROLE)
        return data if isinstance(data, Artifact) else None

    def tree_widget(self) -> QTreeWidget:
        return self._tree

    def item_for(self, artifact_id: str) -> QTreeWidgetItem | None:
        """The row of one result, wherever it sits."""
        for run in range(self._tree.topLevelItemCount()):
            found = self._find(self._tree.topLevelItem(run), artifact_id)
            if found is not None:
                return found
        return None

    def context_menu_for(self, artifact: Artifact) -> QMenu:
        """The context menu of a result (built, not shown)."""
        menu = QMenu(self)
        show = menu.addAction("Show in Explorer")
        show.triggered.connect(lambda: self._show_in_explorer(artifact))
        if artifact.type == "pointcloud":
            open_cc = menu.addAction("Open in CloudCompare")
            available = file_actions.cloudcompare_available()
            open_cc.setEnabled(available)
            if not available:
                open_cc.setToolTip("Set the CloudCompare path in File > Settings first")
            open_cc.triggered.connect(lambda: self._open_in_cloudcompare(artifact))
        return menu

    # ------------------------------------------------------------------ #

    def _rows(self) -> list:
        """Every run row in list order: the running run first (A14), then
        the registered runs and the runs that did not finish, newest first -
        a registered run by its latest registration, an unfinished one by its
        start time (A14 1.6)."""
        groups = group_by_run(self._artifacts, self._engines)
        live_names = {run.run_name for run in self._live_runs}
        running = [run for run in self._live_runs if run.status == "running"]
        others: list = [(group.newest, group.run_name, group) for group in groups
                        if group.run_name not in live_names]
        others += [(run.started, run.run_name, run) for run in self._live_runs if run.status != "running"]
        others.sort(key=lambda row: (row[0], row[1]), reverse=True)
        return running + [row[2] for row in others]

    def _rebuild(self, *, keep_scroll: bool = False) -> None:
        """Fill the list again. *keep_scroll* (A14: a live update - the
        running run's first row) keeps the operator's place in the list; a
        scan (start, Refresh, after a job) fills it as before A14."""
        selected = self.selected_artifact()
        rows = self._rows()
        known = self._known_runs if self._known_runs is not None else set()
        scroll = self._scroll_position() if keep_scroll else None
        self._rebuilding = True
        try:
            self._tree.clear()
            for index, row in enumerate(rows):
                if isinstance(row, LiveRun):
                    name = row.run_name
                    run_item = self._new_live_row(row)
                else:
                    name = row.run_name
                    run_item = QTreeWidgetItem([name])
                    run_item.setToolTip(0, plain_tooltip(run_tooltip(row)))
                run_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
                run_item.setData(0, _RUN_ROLE, name)
                self._tree.addTopLevelItem(run_item)
                if isinstance(row, LiveRun):
                    self._fill_live(run_item, row, self._live_entries(row))
                elif row.key_results:
                    self._add_heading(run_item, KEY_RESULTS, row.key_results)
                    if row.other_results:
                        self._add_heading(run_item, OTHER_RESULTS, row.other_results)
                else:
                    for entry in row.other_results:
                        run_item.addChild(self._result_item(entry))
                # a run expanded before stays so; a new run is opened when it
                # is the newest (the first fill opens the newest run)
                fresh = name not in known and index == 0
                run_item.setExpanded(name in self._expanded_runs or fresh)
                if fresh:
                    self._expanded_runs.add(name)
            # the selection comes back only where it can be seen: restoring a
            # result inside a closed run would open the run (Qt scrolls to
            # the current item) - review BOUNDARIES-1
            if selected is not None:
                item = self.item_for(selected.artifact_id)
                if item is not None and self._shown(item):
                    self._tree.setCurrentItem(item)
            if scroll is not None:
                self._restore_scroll(scroll)
        finally:
            self._rebuilding = False
        self._known_runs = known | {row.run_name for row in rows}

    # -- A14: live runs ---------------------------------------------------------- #

    @staticmethod
    def _live_title(run: LiveRun) -> str:
        return run.run_name + (RUNNING_SUFFIX if run.status == "running" else INCOMPLETE_SUFFIX)

    def _new_live_row(self, run: LiveRun) -> QTreeWidgetItem:
        run_item = QTreeWidgetItem([self._live_title(run)])
        run_item.setToolTip(0, plain_tooltip(live_run_tooltip(run)))
        run_item.setData(0, _LIVE_ROLE, run.run_name)
        run_item.setData(0, _RUN_ROLE, run.run_name)
        run_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
        return run_item

    def _insert_live_row(self, run: LiveRun) -> None:
        """The running run's first row, put in at the top: nothing else in
        the list is touched - its headings, its current row, the operator's
        place. Opened as a new newest run is (A9), unless closed before."""
        scroll = self._scroll_position()
        name = run.run_name
        run_item = self._new_live_row(run)
        self._tree.insertTopLevelItem(0, run_item)
        self._fill_live(run_item, run, self._live_entries(run))
        known = self._known_runs if self._known_runs is not None else set()
        fresh = name not in known
        run_item.setExpanded(name in self._expanded_runs or fresh)
        if fresh:
            self._expanded_runs.add(name)
        self._known_runs = known | {name}
        self._restore_scroll(scroll)

    def _live_entries(self, run: LiveRun) -> list[ResultEntry]:
        """The run's results as entries, grouped and ordered as A9's."""
        groups = group_by_run(run.artifacts(), self._engines)
        return list(groups[0].entries) if groups else []

    @staticmethod
    def _layout(entries: list[ResultEntry]) -> tuple:
        """What the children of a live run look like: the results in order
        and whether each is a key result (a new result changes it)."""
        return tuple((entry.artifact.artifact_id, entry.first, entry.title) for entry in entries)

    def _fill_live(self, run_item: QTreeWidgetItem, run: LiveRun, entries: list[ResultEntry]) -> None:
        run_item.setData(0, _LAYOUT_ROLE, self._layout(entries))
        if not entries:
            empty = QTreeWidgetItem([NO_RESULT_YET])
            empty.setFlags(Qt.ItemFlag.ItemIsEnabled)            # not selectable: a note
            empty.setForeground(0, self._grey())
            run_item.addChild(empty)
            return
        key = [entry for entry in entries if entry.first]
        other = [entry for entry in entries if not entry.first]
        if key:
            self._add_heading(run_item, KEY_RESULTS, key, run=run)
            if other:
                self._add_heading(run_item, OTHER_RESULTS, other, run=run)
        else:
            for entry in other:
                run_item.addChild(self._live_item(entry, run))

    def _live_item(self, entry: ResultEntry, run: LiveRun) -> QTreeWidgetItem:
        item = QTreeWidgetItem([entry.title])
        self._set_live_data(item, entry, run)
        return item

    def _set_live_data(self, item: QTreeWidgetItem, entry: ResultEntry, run: LiveRun) -> None:
        item.setToolTip(0, plain_tooltip(live_result_tooltip(entry, run)))
        item.setData(0, _ROLE, entry.artifact)
        item.setData(0, _LIVE_ROLE, run.run_name)
        if run.status != "running":
            item.setForeground(0, self._grey())          # incomplete: the list's 'missing' grey
        else:
            item.setData(0, Qt.ItemDataRole.ForegroundRole, None)

    def _refresh_live_items(self, run_item: QTreeWidgetItem, run: LiveRun, entries: dict) -> None:
        """The same results with new files or a new status: update each row
        in place (nothing is removed, so nothing moves)."""
        stack = [run_item.child(index) for index in range(run_item.childCount())]
        while stack:
            item = stack.pop()
            stack.extend(item.child(index) for index in range(item.childCount()))
            data = item.data(0, _ROLE)
            if isinstance(data, Artifact) and data.artifact_id in entries:
                self._set_live_data(item, entries[data.artifact_id], run)

    def _grey(self) -> QBrush:
        return QBrush(self.palette().color(QPalette.ColorRole.PlaceholderText))

    def _scroll_position(self) -> tuple:
        """The operator's place in the list: the row at the top of the view
        (its key and how far its top sits above the view's edge; none when the
        list is at its top) and the two scroll bars."""
        bar = self._tree.verticalScrollBar()
        top = self._tree.itemAt(0, 0) if bar.value() > bar.minimum() else None
        anchor = (self._item_key(top), self._tree.visualItemRect(top).top()) if top is not None else None
        return anchor, bar.value(), self._tree.horizontalScrollBar().value()

    def _restore_scroll(self, position: tuple) -> None:
        """A14: an update never scrolls the list - the row that was at the top
        of the view is there again, whatever was added or removed above it
        (the running run's rows); a list at its top stays at its top. The
        layout is brought up to date first, so nothing is clamped to a stale
        range."""
        anchor, value, horizontal = position
        self._tree.doItemsLayout()
        bar = self._tree.verticalScrollBar()
        item = self._item_by_key(anchor[0]) if anchor is not None else None
        if item is not None and self._shown(item):
            self._tree.scrollToItem(item, QAbstractItemView.ScrollHint.PositionAtTop)
            if self._tree.verticalScrollMode() == QAbstractItemView.ScrollMode.ScrollPerPixel:
                bar.setValue(bar.value() - anchor[1])
        else:
            bar.setValue(value)
        self._tree.horizontalScrollBar().setValue(horizontal)

    @staticmethod
    def _item_key(item: QTreeWidgetItem) -> tuple:
        """What finds a row again after its run's rows were laid out anew: a
        result by its id, any other row by its run's folder and its texts."""
        data = item.data(0, _ROLE)
        if isinstance(data, Artifact):
            return ("result", data.artifact_id)
        path: list[str] = []
        while item.parent() is not None:
            path.append(item.text(0))
            item = item.parent()
        path.append(item.data(0, _RUN_ROLE) or item.text(0))
        return ("row",) + tuple(reversed(path))

    def _item_by_key(self, key: tuple) -> QTreeWidgetItem | None:
        if key[0] == "result":
            return self.item_for(key[1])
        item = self.run_item(key[1])
        for text in key[2:]:
            if item is None:
                return None
            item = next((item.child(index) for index in range(item.childCount())
                         if item.child(index).text(0) == text), None)
        return item

    def _add_heading(self, run_item: QTreeWidgetItem, text: str, entries, run: LiveRun | None = None) -> None:
        heading = QTreeWidgetItem([text])
        heading.setFlags(Qt.ItemFlag.ItemIsEnabled)
        font = heading.font(0)
        font.setBold(True)
        heading.setFont(0, font)
        run_item.addChild(heading)
        for entry in entries:
            heading.addChild(self._result_item(entry) if run is None else self._live_item(entry, run))
        heading.setExpanded(True)

    def _result_item(self, entry: ResultEntry) -> QTreeWidgetItem:
        item = QTreeWidgetItem([entry.title])
        item.setToolTip(0, plain_tooltip(result_tooltip(entry)))
        item.setData(0, _ROLE, entry.artifact)
        if not entry.artifact.exists:
            item.setForeground(0, QBrush(self.palette().color(QPalette.ColorRole.PlaceholderText)))
        return item

    def _find(self, item: QTreeWidgetItem, artifact_id: str) -> QTreeWidgetItem | None:
        data = item.data(0, _ROLE)
        if isinstance(data, Artifact) and data.artifact_id == artifact_id:
            return item
        for child in range(item.childCount()):
            found = self._find(item.child(child), artifact_id)
            if found is not None:
                return found
        return None

    @staticmethod
    def _run_of(item: QTreeWidgetItem) -> QTreeWidgetItem:
        while item.parent() is not None:
            item = item.parent()
        return item

    @staticmethod
    def _shown(item: QTreeWidgetItem) -> bool:
        parent = item.parent()
        while parent is not None:
            if not parent.isExpanded():
                return False
            parent = parent.parent()
        return True

    @staticmethod
    def _inside(item: QTreeWidgetItem, ancestor: QTreeWidgetItem) -> bool:
        parent = item.parent()
        while parent is not None:
            if parent is ancestor:
                return True
            parent = parent.parent()
        return False

    def _remember(self, item: QTreeWidgetItem, expanded: bool) -> None:
        if self._rebuilding:
            return  # only the operator's own clicks
        if not expanded:
            # a closed run or heading takes the selection of a result inside
            # it, so Enter cannot open a hidden result and a refresh does not
            # reopen the run (reviews BOUNDARIES-1, REG-CORRECTNESS-9)
            current = self._tree.currentItem()
            if current is not None and self._inside(current, item):
                self._tree.setCurrentItem(item)
        if item.parent() is not None:
            return  # only a run's state is kept across refreshes
        name = item.data(0, _RUN_ROLE) or item.text(0)       # A14: the text may carry '  ·  running'
        if expanded:
            self._expanded_runs.add(name)
        else:
            self._expanded_runs.discard(name)

    def _on_activated(self, item: QTreeWidgetItem, _column: int) -> None:
        data = item.data(0, _ROLE)
        if isinstance(data, Artifact):
            self.artifact_activated.emit(data)

    def _context_menu(self, pos) -> None:
        item = self._tree.itemAt(pos)
        data = item.data(0, _ROLE) if item is not None else None
        if not isinstance(data, Artifact):
            return
        self.context_menu_for(data).exec(self._tree.viewport().mapToGlobal(pos))

    def _first_path(self, artifact: Artifact):
        try:
            paths = artifact.paths
        except Exception:  # noqa: BLE001 - a corrupt artifact must not crash the tree
            return None
        return paths[0] if paths else None

    def _show_in_explorer(self, artifact: Artifact) -> None:
        path = self._first_path(artifact)
        if path is None or not path.exists():
            QMessageBox.warning(self, "Missing file", MISSING_FILE)
        elif not file_actions.show_in_explorer(path):
            QMessageBox.warning(self, "Explorer", EXPLORER_FAILED)

    def _open_in_cloudcompare(self, artifact: Artifact) -> None:
        """Never silent (review RESULTSVIEW-2): a missing file or a start
        that fails is said in a message."""
        path = self._first_path(artifact)
        if path is None or not path.exists():
            QMessageBox.warning(self, "Missing file", MISSING_FILE)
        elif not file_actions.open_in_cloudcompare(path):
            QMessageBox.warning(self, "CloudCompare", CLOUDCOMPARE_FAILED)
