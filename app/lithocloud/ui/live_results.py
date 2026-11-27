"""Live results (amendment A14, 2026-11-27): the window's side - the fixed
texts and the poller of a running job's live file.

The poller starts when a job whose action declares ``live_outputs`` starts -
whatever its launch path (console window, background process, driven) - reads
the live file every ``poll_ms`` through ``core.live_outputs.LiveOutputsReader``
and says when the listed results changed (``changed``, a ``LiveRun`` whose
status is "running"); an undeclared key of the file is one log line per run
(``note``). It stops when the job ends, after one last reading, and when the
window closes. It writes nothing: a live result is a view of files that
exist, never an artifact.
"""

from __future__ import annotations

import datetime as _dt

from PySide6.QtCore import QObject, QTimer, Signal

from lithocloud.core import LiveOutputsReader, LiveRun, read_run_manifest

__all__ = [
    "BEING_WRITTEN_TEXT",
    "IGNORED_KEY_TEXT",
    "INCOMPLETE_SUFFIX",
    "IN_PROGRESS_TEXT",
    "LivePoller",
    "NOT_FINISHED_TEXT",
    "NOT_REGISTERED_YET",
    "NO_RESULT_YET",
    "RUNNING_SUFFIX",
    "in_progress_text",
    "not_finished_text",
    "status_text",
]

# -- the fixed texts of A14 (spec 1.9), word for word -------------------------- #
RUNNING_SUFFIX = "  ·  running"
INCOMPLETE_SUFFIX = "  ·  incomplete"
NO_RESULT_YET = "no result yet"
NOT_REGISTERED_YET = "run in progress — not registered yet"
IN_PROGRESS_TEXT = "Run in progress — this result can still change. Updated {0}."
BEING_WRITTEN_TEXT = "being written — it opens when the engine has finished writing it"
NOT_FINISHED_TEXT = (
    "This run did not finish ({0}). The result is incomplete and is not registered: it cannot be used as an input."
)
#: one log line per undeclared key per run (not one of the spec's fixed texts)
IGNORED_KEY_TEXT = "live results: {0} names {1!r}, which the action does not declare - ignored"


def in_progress_text(changed: float) -> str:
    """The Results tab's line of a running result: the local time of the last
    change seen, HH:MM:SS."""
    stamp = _dt.datetime.fromtimestamp(changed) if changed else _dt.datetime.now()
    return IN_PROGRESS_TEXT.format(stamp.strftime("%H:%M:%S"))


def not_finished_text(ending: str | None) -> str:
    return NOT_FINISHED_TEXT.format(ending or "interrupted")


def status_text(run: LiveRun) -> str:
    """The first line of a live run's (and its results') tooltip."""
    return NOT_REGISTERED_YET if run.status == "running" else not_finished_text(run.ending)


class LivePoller(QObject):
    """Polls the running job's live file; ``changed(LiveRun)`` when its listed
    results changed (and once at the start, with none), ``note(str)`` for a
    log line."""

    changed = Signal(object)
    note = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._reader: LiveOutputsReader | None = None
        self._job = None
        self._started = ""
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.poll_now)

    # -- public ------------------------------------------------------------- #

    @property
    def active(self) -> bool:
        return self._reader is not None

    @property
    def interval(self) -> int:
        return self._timer.interval()

    def start(self, job) -> bool:
        """A job started: poll its live file when its action declares one.
        False (and nothing started) for an action without the block."""
        self.shutdown()
        spec = getattr(job.request.action, "live_outputs", None)
        if spec is None:
            return False
        self._job = job
        self._reader = LiveOutputsReader(job.run_dir, spec, job.request.action.outputs)
        try:
            self._started = str(read_run_manifest(job.run_dir).get("started") or "")
        except Exception:  # noqa: BLE001 - the started time only orders the list
            self._started = ""
        self._timer.setInterval(spec.poll_ms)
        self._timer.start()
        self.changed.emit(self.live_run())          # the row, from the moment the job starts
        self.poll_now()
        return True

    def poll_now(self) -> None:
        """Read once; ``changed`` when the listed results changed."""
        if self._reader is None:
            return
        changed = self._reader.poll()
        self._tell_ignored()
        if changed:
            self.changed.emit(self.live_run())

    def finish(self) -> LiveRun | None:
        """The job ended: stop polling after one last reading - every file
        that exists taken as it is, nothing writes any more - and return the
        run as last read (None when no poll ran)."""
        self._timer.stop()
        if self._reader is None:
            return None
        self._reader.poll(final=True)
        self._tell_ignored()
        run = self.live_run()
        self._reader = None
        self._job = None
        return run

    def shutdown(self) -> None:
        """The window closes (or another job starts): stop, read nothing."""
        self._timer.stop()
        self._reader = None
        self._job = None

    def live_run(self) -> LiveRun | None:
        if self._reader is None or self._job is None:
            return None
        request = self._job.request
        return LiveRun(
            run_dir=self._job.run_dir,
            engine=request.engine.id,
            engine_version=request.engine.version,
            action=request.action.id,
            started=self._started,
            status="running",
            results=self._reader.results,
            params=dict(request.params),
        )

    # -- internals ---------------------------------------------------------- #

    def _tell_ignored(self) -> None:
        if self._reader is None:
            return
        for key in self._reader.take_ignored():
            self.note.emit(IGNORED_KEY_TEXT.format(self._reader.spec.file, key))
