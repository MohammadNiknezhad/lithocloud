"""Third zone: live log, status + elapsed time, Cancel, and the job history.

Amendment A8 (2026-11-24): for a job whose action declares a ``progress:``
block, a progress display (``progress_display.py``) sits under the status
line while the job runs; when the job ends it goes away and its last state
stays readable in the history row's tooltip for the rest of the session.

Amendment A6 (2026-11-26): when a driven job fails, the engine's message -
``adapter_error.txt`` or the stderr it wrote - is shown unchanged, monospace,
in a box under the log, named by its run, until the operator starts another
run (a run waiting in the queue does not hide it).

Amendment A12 (2026-11-27): the history row of a run from one of the
operator's own presets says so in its tooltip - "preset: <name> (your
preset, based on <base>)", from the run's manifest.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QTimer, Signal
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from lithocloud.core import ProgressSpec, RunRecord, list_runs

from .progress_display import ProgressDisplay

_MAX_LOG_BLOCKS = 20_000  # keep memory bounded on chatty engines
#: the history tooltip's line for the last progress state (A8)
LAST_PROGRESS_PREFIX = "last progress: "
#: the history tooltip's line of a run from one of the operator's own presets (A12)
USER_PRESET_TIP = "preset: {name} (your preset, based on {base})"


def user_preset_tip(record: RunRecord) -> str:
    """A12: "preset: <name> (your preset, based on <base>)" for a run from a
    user preset, as its manifest records it; '' for any other run."""
    if not record.preset_user:
        return ""
    return USER_PRESET_TIP.format(name=record.preset_user, base=record.preset)


class JobPanel(QWidget):
    cancel_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._elapsed = QElapsedTimer()
        self._ticker = QTimer(self)
        self._ticker.setInterval(1000)
        self._ticker.timeout.connect(self._tick)

        # --- live tab ---
        self._log = QPlainTextEdit(self)
        self._log.setReadOnly(True)
        self._log.setMaximumBlockCount(_MAX_LOG_BLOCKS)

        self._status = QLabel("idle", self)
        self._cancel = QPushButton("Cancel", self)
        self._cancel.setEnabled(False)
        self._cancel.clicked.connect(self.cancel_requested)

        status_row = QHBoxLayout()
        status_row.addWidget(self._status, stretch=1)
        status_row.addWidget(self._cancel)

        # A8: shown only while a job with a progress block runs
        self._progress = ProgressDisplay(self)
        self._current_name: str | None = None
        #: run folder name -> its last progress state, this session only
        self._last_progress: dict[str, str] = {}

        # A6: a failed driven job's message, unchanged - hidden otherwise
        self._failure_label = QLabel("The engine's message (unchanged):", self)
        self._failure = QPlainTextEdit(self)
        self._failure.setReadOnly(True)
        self._failure.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self._failure.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self._failure_label.setVisible(False)
        self._failure.setVisible(False)

        live = QWidget(self)
        live_layout = QVBoxLayout(live)
        live_layout.setContentsMargins(0, 0, 0, 0)
        live_layout.addLayout(status_row)
        live_layout.addWidget(self._progress)
        live_layout.addWidget(self._log, 2)
        live_layout.addWidget(self._failure_label)
        live_layout.addWidget(self._failure, 1)

        # --- history tab ---
        self._history = QTreeWidget(self)
        self._history.setHeaderLabels(
            ["Run", "Engine", "Action", "Status", "Exit", "Started"]
        )
        self._history.setRootIsDecorated(False)

        tabs = QTabWidget(self)
        tabs.addTab(live, "Current job")
        tabs.addTab(self._history, "History")
        self._tabs = tabs

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(tabs)

    # -- live job ------------------------------------------------------------ #

    @property
    def progress_display(self) -> ProgressDisplay:
        """The A8 display (its ``set_waiting`` is the hook for a driven mode)."""
        return self._progress

    def job_started(
        self,
        name: str,
        queued: int,
        *,
        run_dir: Path | None = None,
        progress: ProgressSpec | None = None,
    ) -> None:
        self._elapsed.restart()
        self._ticker.start()
        self._cancel.setEnabled(True)
        self._set_status(name, queued)
        self._tabs.setCurrentIndex(0)
        self._current_name = name
        if progress is not None and run_dir is not None:
            self._progress.start(run_dir, progress)   # works for both launch paths

    def job_finished(self) -> None:
        self._ticker.stop()
        self._cancel.setEnabled(False)
        self._status.setText("idle")
        summary = self._progress.stop()
        if summary and self._current_name:
            self._last_progress[self._current_name] = summary
        self._current_name = None

    def last_progress(self, name: str) -> str | None:
        """The last progress state shown for run *name* this session."""
        return self._last_progress.get(name)

    def append_log(self, line: str) -> None:
        self._log.appendPlainText(line)

    def show_failure(self, text: str | None, run: str | None = None) -> None:
        """A6: show a failed driven job's message as written (plain text,
        monospace), naming its *run* folder; None or '' hides the box."""
        if text:
            self._failure.setPlainText(text)
            self._failure_label.setText(
                "The engine's message (unchanged){0}:".format(" - run " + run if run else "")
            )
        else:
            self._failure.clear()
        self._failure_label.setVisible(bool(text))
        self._failure.setVisible(bool(text))

    def failure_text(self) -> str | None:
        """A6: the message the box shows, or None when it is hidden."""
        return self._failure.toPlainText() if not self._failure.isHidden() else None

    def clear_log(self) -> None:
        self._log.clear()

    def _tick(self) -> None:
        # re-render the elapsed time; the rest of the status text is kept
        text = self._status.text()
        base = text.split("  |  ")[0]
        self._status.setText("{0}  |  {1}".format(base, self._format_elapsed()))

    def _set_status(self, name: str, queued: int) -> None:
        base = "running: {0}".format(name)
        if queued:
            base += "  (+{0} queued)".format(queued)
        self._status.setText("{0}  |  {1}".format(base, self._format_elapsed()))

    def _format_elapsed(self) -> str:
        seconds = self._elapsed.elapsed() // 1000
        return "{0:d}:{1:02d}".format(int(seconds // 60), int(seconds % 60))

    # -- history ------------------------------------------------------------- #

    def refresh_history(self, workspace: Path) -> None:
        self._history.clear()
        for record in reversed(list_runs(workspace)):  # newest first
            item = self._history_item(record)
            last = self._last_progress.get(record.name)
            lines = [line for line in (user_preset_tip(record), LAST_PROGRESS_PREFIX + last if last else "")
                     if line]
            if lines:
                if record.problem:
                    lines.insert(0, record.problem)
                tip = "\n".join(lines)
                for column in range(item.columnCount()):
                    item.setToolTip(column, tip)
            self._history.addTopLevelItem(item)
        for column in range(self._history.columnCount()):
            self._history.resizeColumnToContents(column)

    @staticmethod
    def _history_item(record: RunRecord) -> QTreeWidgetItem:
        if record.succeeded:
            status = "OK"
        elif record.cancelled:
            status = "CANCELLED"
        elif record.running:
            status = "running / interrupted"
        else:
            status = "FAILED"
        item = QTreeWidgetItem(
            [
                record.name,
                record.engine,
                record.action,
                status,
                "" if record.exit_code is None else str(record.exit_code),
                record.started,
            ]
        )
        if record.problem:
            item.setToolTip(0, record.problem)
        return item
