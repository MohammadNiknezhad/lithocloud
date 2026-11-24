"""Left zone: the project's results, one row per run, with lineage tooltips.

Amendment A9 (2026-11-24, Mohammad's choice): grouped by run, newest run
first, instead of by type. Under a run, the results its engine marks
``first`` come under a "Key results" heading and the others under "Other
results", each in manifest order; a run with no key result lists its results
directly. A result shows its manifest ``label`` instead of its key, and its
``caption`` heads the tooltip. Double-click or Enter opens a result
(``artifact_activated``); the context menu keeps Show in Explorer and, for a
point cloud, Open in CloudCompare.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QPalette
from PySide6.QtWidgets import (
    QMenu,
    QMessageBox,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from lithocloud.core import Artifact, Engine, ResultEntry, RunGroup, group_by_run

from . import file_actions
from .viewers._common import plain_tooltip

KEY_RESULTS = "Key results"
OTHER_RESULTS = "Other results"
MISSING_FILE = file_actions.MISSING_FILE_TEXT
CLOUDCOMPARE_FAILED = file_actions.CLOUDCOMPARE_FAILED_TEXT
EXPLORER_FAILED = "Explorer could not be started."
_ROLE = Qt.ItemDataRole.UserRole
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

    def set_artifacts(self, artifacts: list[Artifact]) -> None:
        self._artifacts = list(artifacts)
        self._rebuild()

    def artifacts(self) -> list[Artifact]:
        return list(self._artifacts)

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

    def _rebuild(self) -> None:
        selected = self.selected_artifact()
        groups = group_by_run(self._artifacts, self._engines)
        known = self._known_runs if self._known_runs is not None else set()
        self._rebuilding = True
        try:
            self._tree.clear()
            for index, group in enumerate(groups):
                run_item = QTreeWidgetItem([group.run_name])
                run_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
                run_item.setToolTip(0, plain_tooltip(run_tooltip(group)))
                self._tree.addTopLevelItem(run_item)
                if group.key_results:
                    self._add_heading(run_item, KEY_RESULTS, group.key_results)
                    if group.other_results:
                        self._add_heading(run_item, OTHER_RESULTS, group.other_results)
                else:
                    for entry in group.other_results:
                        run_item.addChild(self._result_item(entry))
                # a run expanded before stays so; a new run is opened when it
                # is the newest (the first fill opens the newest run)
                fresh = group.run_name not in known and index == 0
                run_item.setExpanded(group.run_name in self._expanded_runs or fresh)
                if fresh:
                    self._expanded_runs.add(group.run_name)
            # the selection comes back only where it can be seen: restoring a
            # result inside a closed run would open the run (Qt scrolls to
            # the current item) - review BOUNDARIES-1
            if selected is not None:
                item = self.item_for(selected.artifact_id)
                if item is not None and self._shown(item):
                    self._tree.setCurrentItem(item)
        finally:
            self._rebuilding = False
        self._known_runs = known | {group.run_name for group in groups}

    def _add_heading(self, run_item: QTreeWidgetItem, text: str, entries) -> None:
        heading = QTreeWidgetItem([text])
        heading.setFlags(Qt.ItemFlag.ItemIsEnabled)
        font = heading.font(0)
        font.setBold(True)
        heading.setFont(0, font)
        run_item.addChild(heading)
        for entry in entries:
            heading.addChild(self._result_item(entry))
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
        if expanded:
            self._expanded_runs.add(item.text(0))
        else:
            self._expanded_runs.discard(item.text(0))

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
