"""Subprocess job runner (architecture section 5, spec section 3).

One job at a time (16 GB RAM); further requests queue. Every run:

1. ``core.create_run_dir`` - fresh folder, never overwritten;
2. the validated params are written to ``<run_dir>/params.json``;
3. ``core.render_argv`` builds the ARGUMENT LIST - never a joined string, so
   paths with spaces survive on Windows;
4. ``core.write_run_manifest`` records everything before the process starts;
5. non-interactive: ``QProcess`` with merged channels, stdout streamed to the
   log panel. Interactive: ``subprocess.Popen`` with ``CREATE_NEW_CONSOLE`` so
   ``input()`` prompts and matplotlib windows behave exactly as today;
6. on exit: ``core.finish_run`` (``_DONE.json`` only for exit code 0), then -
   only on success - artifacts are registered from the engine's
   ``outputs.json`` (contract decided 2026-08-27: ``{output_key: [files]}``,
   paths relative to the run folder; a declared key missing from it is a
   warning, not a failure - and not even a warning for an output the manifest
   marks ``optional``, amendment A9, 2026-11-24);
7. Cancel kills the whole process tree (``taskkill /T /F`` on Windows).
8. An operator can also cancel INSIDE an engine's own window (e.g. Esc in
   ricp's coarse-review window). The adapter then exits non-zero and writes
   ``adapter_cancelled.txt`` (ricp 0.5.0 UI, 2026-09-24; committed in session
   R5, 2026-11-09): the run is recorded as
   CANCELLED, not FAILED, the file is echoed to the log, and - as for every
   non-zero exit - nothing registers and no ``_DONE.json`` is written. The
   file is ignored after a zero exit. A driven job (10.) has no window of its
   own: the operator ended it with a quit answer in the Question tab, and the
   log says so ("cancelled by your answer to the engine's question").
9. Presets (amendment A4, 2026-11-09): when the request carries a preset
   name, ``params.json`` gains ``"preset": "<name>"`` (adapters ignore unknown
   keys), ``manifest.json`` gains ``preset`` and ``preset_modified``, and the
   run folder name ends in ``_<preset>``. An action without presets gets none
   of it. A run from one of the operator's own presets (amendment A12,
   2026-11-27) carries its BASE engine preset as ``preset`` everywhere - the
   params.json an engine reads is exactly that of a run from the base - and
   only ``manifest.json`` gains ``preset_user`` and ``preset_origin: "user"``
   (``preset_modified`` is then against the user preset's values).
10. Driven mode (amendment A6, 2026-11-26): an interactive action that
   declares ``prompts:`` runs over pipes instead of a console window (unless
   Settings asks for the console): ``QProcess`` with separate channels and
   stdin kept open, the child environment gaining ``PYTHONIOENCODING=utf-8``
   and ``PYTHONUNBUFFERED=1``. stdout goes through the stream reader
   (``core/prompt_reader.py``): its completed lines to the log, its questions
   answered at once (mode ``auto``, or a ``check`` whose ``auto_if`` run
   option is true) or handed to the operator (``question_asked``; never
   guessed). stderr goes to the log, each line marked ``[stderr] ``, and is
   kept: on a non-zero exit the job's ``failure_text`` is
   ``adapter_error.txt`` when the engine wrote one, otherwise the kept stderr,
   unchanged. Every answer is appended to ``<run_dir>/prompt_log.jsonl``.
   Cancel is the same tree kill (stdin is never closed to stop an engine).
   Exit code and status rules are those of every run.

A crashing engine can never crash the shell: every failure path ends in a
recorded run folder without ``_DONE.json`` and an error line in the log.
"""

from __future__ import annotations

import dataclasses
import datetime as _dt
import json
import locale
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal

from lithocloud.core import (
    PRESET_ORIGIN_USER,
    Action,
    Artifact,
    Engine,
    ManifestError,
    PromptSpec,
    artifacts as core_artifacts,
    finish_run,
    load_params,
    load_prompts,
    render_argv,
    render_command,
    write_run_manifest,
)
from lithocloud.core.prompt_reader import LineSplitter, PromptReader, Question
from lithocloud.core.runs import create_run_dir
from lithocloud.core._util import atomic_write_json

from . import settings
from .input_files import ExternalFile

OUTPUTS_NAME = "outputs.json"
PARAMS_NAME = "params.json"
#: Adapters write their early-failure message here (approved 2026-08-27), so
#: an error from an interactive console stays readable after the window closes.
ADAPTER_ERROR_NAME = "adapter_error.txt"
#: Written by an adapter when the operator cancelled inside the engine's own
#: window; with a non-zero exit it turns FAILED into CANCELLED (ricp 0.5.0 UI,
#: 2026-09-24; committed 2026-11-09).
ADAPTER_CANCELLED_NAME = "adapter_cancelled.txt"

_POLL_MS = 300  # how often an interactive (console) process is checked

# -- driven mode (amendment A6) ------------------------------------------------ #

#: one JSON record per answer, appended in the run folder
PROMPT_LOG_NAME = "prompt_log.jsonl"
#: what the child of a driven run gains in its environment: UTF-8 both ways
#: (a piped Python otherwise writes the locale's code page) and no buffering
#: (a question must reach the pipe before the engine waits on it)
DRIVEN_ENV: dict[str, str] = {"PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
#: the mark of a stderr line in the log
STDERR_MARK = "[stderr] "
#: how much stderr a driven job keeps for its failure text (the newest part)
STDERR_KEEP_BYTES = 1_000_000
_PROMPT_POLL_MS = 50  # how often a driven job asks its reader for a question
#: how many times in a row the same question (same entry, same line) is
#: answered by itself; asked once more, it goes to the operator
AUTO_REPEAT_LIMIT = 3
#: the log line of a driven job the operator ended by a quit answer (the
#: engine wrote adapter_cancelled.txt and exited non-zero); a console-window
#: job keeps "cancelled in the engine's own window"
DRIVEN_QUIT_LINE = (
    "=== cancelled by your answer to the engine's question (exit code {0}) - nothing registered ==="
)


def answered_line(line: str, answer: str, by: str) -> str:
    """The log line of an answered question: the question's line completed
    with the answer (a pipe does not echo it), then who answered -
    ``[auto]`` or ``[operator]``, ``, Enter`` added for an empty answer."""
    mark = by if answer else by + ", Enter"
    return "{0}{1}   [{2}]".format(line, answer, mark)


def repeated_note(answer: str, times: int) -> str:
    """The Question view's note on a routine question the engine asked
    again after *times* automatic answers."""
    shown = '"{0}"'.format(answer) if answer else "Enter"
    return (
        "LithoCloud answered this question by itself {0} times in a row ({1}) and the "
        "engine asked again - answer it yourself.".format(times, shown)
    )


def decode_output(data: bytes) -> str:
    """Bytes a driven engine wrote: UTF-8, else the locale's code page (as
    ``engine_command.decode_output``, which imports this module)."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode(locale.getpreferredencoding(False) or "latin-1", errors="replace")


def one_line_answer(text: str) -> str | None:
    """An operator's answer as it is sent: one trailing line break
    (``\\r\\n``, ``\\n`` or ``\\r``, as a pasted cell brings) dropped; None
    when a line break is still left - the engine would read the rest as the
    answer to its next question."""
    for end in ("\r\n", "\n", "\r"):
        if text.endswith(end):
            text = text[: -len(end)]
            break
    if "\n" in text or "\r" in text:
        return None
    return text


def write_params_file(folder: Path, params: Mapping[str, Any], preset: str | None) -> Path:
    """Write ``<folder>/params.json`` exactly as a run does: the form's values
    and, when the form was set from a preset (A4), ``"preset": "<name>"``.
    A run's folder gets it, and so does the scratch folder of a pre-flight or
    an import (amendment A11), so the engine checks what it would run."""
    params_file = Path(folder) / PARAMS_NAME
    payload = dict(params)
    if preset is not None:
        payload["preset"] = preset       # A4: for the adapter's record
    atomic_write_json(params_file, payload)
    return params_file


def _input_id(value: "Artifact | ExternalFile") -> str:
    """The lineage id of one chosen input."""
    if isinstance(value, Artifact):
        return value.artifact_id
    return str(value.path)  # absolute path (amendment A1)


def _input_path(value: "Artifact | ExternalFile") -> str:
    """The absolute file the engine should read."""
    if isinstance(value, Artifact):
        return str(value.paths[0])
    return str(value.path)


@dataclass
class JobRequest:
    """Everything needed to start one run. Built by the engine panel."""

    engine: Engine
    action: Action
    params: dict[str, Any] = field(default_factory=dict)
    #: input key -> Artifact | ExternalFile, or a list of either for a
    #: ``multiple`` input (the two may be mixed).
    inputs: dict[str, Any] = field(default_factory=dict)
    #: amendment A4: the preset the form was set from (None for an action
    #: without presets) and whether a field was edited after applying it.
    preset: str | None = None
    preset_modified: bool = False
    #: amendment A12: the name of the operator's own preset the form was set
    #: from (``preset`` is then its BASE engine preset, and preset_modified is
    #: against the user preset's values); None for an engine preset
    preset_user: str | None = None

    def input_ids(self) -> dict[str, Any]:
        """Input ids per key, as recorded in the run manifest.

        An artifact contributes its artifact_id; a file browsed from disk
        (amendment A1) contributes its absolute path, which resolves to no
        artifact and so shows up as an unresolved - but visible - lineage
        source.
        """
        out: dict[str, Any] = {}
        for key, value in self.inputs.items():
            if isinstance(value, (Artifact, ExternalFile)):
                out[key] = _input_id(value)
            elif value:
                out[key] = [_input_id(item) for item in value]
        return out

    def input_paths(self) -> dict[str, Any]:
        """Absolute file path per input key, for the engine command."""
        out: dict[str, Any] = {}
        for key, value in self.inputs.items():
            if isinstance(value, (Artifact, ExternalFile)):
                out[key] = _input_path(value)
            elif value:
                out[key] = [_input_path(item) for item in value]
        return out


class Job(QObject):
    """One run in flight. Owns the process and the run folder."""

    log_line = Signal(str)
    finished = Signal(int)  # exit code (nonzero for crash or cancel)
    #: A6: a question the operator must answer (a core.prompt_reader.Question)
    question_asked = Signal(object)
    #: A6: the operator's question no longer waits (answered, withdrawn,
    #: cancelled or the job ended)
    question_closed = Signal()

    def __init__(
        self,
        request: JobRequest,
        run_dir: Path,
        argv: list[str],
        cwd: Path,
        *,
        prompts: PromptSpec | None = None,
    ) -> None:
        super().__init__()
        self.request = request
        self.run_dir = run_dir
        self.argv = argv
        self.cwd = cwd
        self.cancelled = False
        #: set at the end: the operator cancelled inside the engine's window
        self.engine_cancelled = False
        self._done = False
        self._proc: QProcess | None = None
        self._popen: subprocess.Popen | None = None
        self._timer: QTimer | None = None
        # -- A6: driven mode ------------------------------------------------ #
        #: the action's prompts file: set = this job runs DRIVEN over pipes
        self.prompts = prompts
        #: set at the end of a driven job that failed (not a cancel): the
        #: engine's message, unchanged - adapter_error.txt or the kept stderr
        self.failure_text: str | None = None
        self._reader = PromptReader(prompts) if prompts is not None else None
        self._stderr_lines = LineSplitter()
        self._stderr_kept = bytearray()
        self._stderr_trimmed = False
        self._operator_question: Question | None = None
        #: the last question answered by itself (entry id, line) and how many
        #: times in a row
        self._auto_key: tuple[str | None, str] | None = None
        self._auto_repeats = 0

    @property
    def driven(self) -> bool:
        """A6: the job runs over pipes and its questions are answered here."""
        return self.prompts is not None

    @property
    def done(self) -> bool:
        """The process has ended (``finished`` was emitted)."""
        return self._done

    @property
    def waiting_question(self) -> Question | None:
        """A6: the question waiting for the operator, or None."""
        return self._operator_question

    def stderr_text(self) -> str:
        """A6: the stderr a driven job kept (the newest STDERR_KEEP_BYTES,
        cut at a line break), decoded line by line - UTF-8, else the
        locale's code page for that line only (a tool that does not honour
        PYTHONIOENCODING must not garble the engine's own lines); line ends
        normalised to ``\\n``."""
        data = bytes(self._stderr_kept)
        if self._stderr_trimmed:
            cut = data.find(b"\n")
            data = data[cut + 1:] if cut >= 0 else data
        if not data:
            return ""
        return "\n".join(
            decode_output(line[:-1] if line.endswith(b"\r") else line) for line in data.split(b"\n")
        )

    def _emit_finished(self, code: int) -> None:
        """Exactly once - QProcess can report both errorOccurred and finished."""
        if self._done:
            return
        self._done = True
        if self.driven:
            self._end_driven()
        self.finished.emit(int(code))

    # -- lifecycle --------------------------------------------------------- #

    def start(self) -> None:
        if self.driven:
            self._start_driven()
        elif self.request.action.interactive:
            self._start_console()
        else:
            self._start_qprocess()

    def _start_qprocess(self) -> None:
        proc = QProcess(self)
        proc.setProgram(self.argv[0])
        proc.setArguments(self.argv[1:])
        proc.setWorkingDirectory(str(self.cwd))
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        # Method slots (not lambdas): Qt auto-disconnects them when this Job is
        # deleted, so a late QProcess signal can never hit a dead receiver.
        proc.readyReadStandardOutput.connect(self._drain)
        proc.finished.connect(self._on_proc_finished)
        proc.errorOccurred.connect(self._on_qprocess_error)
        self._proc = proc
        proc.start()

    def _start_console(self) -> None:
        """Interactive engines get their own console window (spec section 3)."""
        flags = 0
        if sys.platform == "win32":
            flags = subprocess.CREATE_NEW_CONSOLE
        try:
            self._popen = subprocess.Popen(self.argv, cwd=str(self.cwd), creationflags=flags)
        except OSError as exc:
            self.log_line.emit("ERROR: could not launch console process - {0}".format(exc))
            self._emit_finished(-1)
            return
        self.log_line.emit(
            "(interactive - running in its own console window, pid {0})".format(
                self._popen.pid
            )
        )
        timer = QTimer(self)
        timer.setInterval(_POLL_MS)
        timer.timeout.connect(self._poll_console)
        self._timer = timer
        timer.start()

    def _on_proc_finished(self, code: int, _status) -> None:
        self._emit_finished(code)

    def _poll_console(self) -> None:
        assert self._popen is not None
        code = self._popen.poll()
        if code is not None:
            if self._timer is not None:
                self._timer.stop()
            self._emit_finished(code)

    def _drain(self) -> None:
        assert self._proc is not None
        data = bytes(self._proc.readAllStandardOutput())
        text = data.decode("utf-8", errors="replace")
        for line in text.splitlines():
            self.log_line.emit(line)

    def _on_qprocess_error(self, error: QProcess.ProcessError) -> None:
        # FailedToStart does not reliably emit finished; report it ourselves.
        # (_emit_finished de-duplicates if Qt later emits finished anyway.)
        if error == QProcess.ProcessError.FailedToStart:
            self.log_line.emit(
                "ERROR: process failed to start ({0})".format(self.argv[0])
            )
            self._emit_finished(-1)

    # -- A6: driven mode ---------------------------------------------------- #

    def _start_driven(self) -> None:
        """Pipes instead of a console window: stdout through the reader,
        stderr to the log, stdin kept open for the answers."""
        proc = QProcess(self)
        proc.setProgram(self.argv[0])
        proc.setArguments(self.argv[1:])
        proc.setWorkingDirectory(str(self.cwd))
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
        env = QProcessEnvironment.systemEnvironment()
        for name, value in DRIVEN_ENV.items():
            env.insert(name, value)
        proc.setProcessEnvironment(env)
        # method slots, as for the background path
        proc.readyReadStandardOutput.connect(self._drain_stdout)
        proc.readyReadStandardError.connect(self._drain_stderr)
        proc.finished.connect(self._on_proc_finished)
        proc.errorOccurred.connect(self._on_qprocess_error)
        self._proc = proc
        timer = QTimer(self)
        timer.setInterval(_PROMPT_POLL_MS)
        timer.timeout.connect(self._poll_prompts)
        self._timer = timer
        self.log_line.emit(
            "(driven - the engine's questions are answered here, not in a console window)"
        )
        # the timer first: a program that cannot start ends the job inside
        # start() (FailedToStart), and the end stops it
        timer.start()
        proc.start()

    def _drain_stdout(self) -> None:
        if self._proc is None or self._reader is None:
            return
        data = bytes(self._proc.readAllStandardOutput())
        if not data:
            return
        for line in self._reader.feed(data, time.monotonic()):
            self.log_line.emit(line)
        if self._operator_question is not None and self._reader.pending is None:
            # the engine went on without an answer: the question no longer waits
            self._close_question()

    def _drain_stderr(self) -> None:
        if self._proc is None:
            return
        data = bytes(self._proc.readAllStandardError())
        if not data:
            return
        self._stderr_kept += data
        if len(self._stderr_kept) > STDERR_KEEP_BYTES:
            del self._stderr_kept[: len(self._stderr_kept) - STDERR_KEEP_BYTES]
            self._stderr_trimmed = True
        for line in self._stderr_lines.feed(data):
            self.log_line.emit(STDERR_MARK + line)

    def _sync_stdout(self) -> None:
        """Read what the pipe already holds before deciding anything about a
        question: output that is waiting withdraws it (the engine went on)."""
        if self._proc is None or self._done:
            return
        if self._proc.state() == QProcess.ProcessState.Running:
            self._proc.waitForReadyRead(0)     # completed reads reach the buffer
        self._drain_stdout()

    def _poll_prompts(self) -> None:
        if self._done or self.cancelled or self._reader is None or self.prompts is None:
            return
        self._sync_stdout()
        if self._done or self.cancelled:
            return
        question = self._reader.poll(time.monotonic())
        if question is None:
            return
        answer = self.prompts.auto_answer(question.entry, self.request.params)
        if answer is not None:
            key = (question.id, question.line)
            if key != self._auto_key or self._auto_repeats < AUTO_REPEAT_LIMIT:
                if self._send(question, answer, "auto"):
                    self._auto_repeats = self._auto_repeats + 1 if key == self._auto_key else 1
                    self._auto_key = key
                return
            # the engine asked again what was answered by itself: never send
            # it a fourth time - the operator answers (nothing is guessed)
            question = dataclasses.replace(question, note=repeated_note(answer, self._auto_repeats))
        self._auto_key, self._auto_repeats = None, 0
        self._operator_question = question
        self.question_asked.emit(question)

    def answer(self, question: Question, text: str, *, record: Mapping[str, Any] | None = None) -> bool:
        """The operator answers *question* with *text* - one line (empty =
        the engine's own Enter); one line break at its end, as a pasted cell
        brings, is dropped. False - and nothing is sent - when that question
        no longer waits or the text still holds a line break (it would answer
        the next question too)."""
        text = one_line_answer(text)
        if (
            text is None
            or self._done
            or self.cancelled
            or not question.same(self._operator_question)
        ):
            return False
        return self._send(question, text, "operator", record)

    def _send(
        self, question: Question, text: str, by: str, record: Mapping[str, Any] | None = None
    ) -> bool:
        assert self._reader is not None
        self._sync_stdout()                    # output waiting? then it no longer asks
        if self._done or self._proc is None or not question.same(self._reader.pending):
            return False
        # write() reports success even to a child that has just exited
        if self._proc.state() != QProcess.ProcessState.Running:
            return False
        if self._proc.write((text + "\n").encode("utf-8")) < 0:
            self.log_line.emit(
                "WARNING: the answer could not be sent - the engine's input is closed"
            )
            return False
        line = self._reader.answered(question, text)
        if line is None:                  # cannot happen: pending was checked
            return False
        self.log_line.emit(answered_line(question.line, text, by))
        self._log_prompt(question, text, by, record)
        if question.same(self._operator_question):
            self._close_question()
        return True

    def _log_prompt(
        self, question: Question, text: str, by: str, extra: Mapping[str, Any] | None = None
    ) -> None:
        """One record per answer; A7: an answer sent from a panel answer adds
        its "label" and its typed "fields" (*extra*)."""
        record = {
            "time": _dt.datetime.now().isoformat(timespec="milliseconds"),
            "id": question.id,
            "anchor": question.anchor,
            "mode": question.mode,
            "by": by,
            "answer": text,
        }
        if extra:
            record.update({key: extra[key] for key in ("label", "fields") if key in extra})
        try:
            with open(self.run_dir / PROMPT_LOG_NAME, "a", encoding="utf-8", newline="\n") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError as exc:
            self.log_line.emit("WARNING: could not write {0} - {1}".format(PROMPT_LOG_NAME, exc))

    def _close_question(self) -> None:
        if self._operator_question is not None:
            self._operator_question = None
            self.question_closed.emit()

    def _end_driven(self) -> None:
        """The process ended (or never started): read what is left, log the
        unterminated last lines, close a waiting question."""
        if self._timer is not None:
            self._timer.stop()
        if self._proc is not None:
            self._drain_stdout()
            self._drain_stderr()
        if self._reader is not None:
            for line in self._reader.finish():
                self.log_line.emit(line)
        for line in self._stderr_lines.finish():
            self.log_line.emit(STDERR_MARK + line)
        self._close_question()

    # -- cancel ------------------------------------------------------------ #

    def pid(self) -> int | None:
        if self._proc is not None and self._proc.processId():
            return int(self._proc.processId())
        if self._popen is not None:
            return self._popen.pid
        return None

    def cancel(self) -> None:
        """Terminate the whole process tree (spec: Cancel = tree kill)."""
        self.cancelled = True
        self._close_question()          # A6: a waiting question closes at once
        pid = self.pid()
        if pid is None:
            return
        self.log_line.emit("Cancelling (killing process tree, pid {0})...".format(pid))
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        else:  # pragma: no cover - dev convenience only, the studio targets Windows
            if self._proc is not None:
                self._proc.kill()
            if self._popen is not None:
                self._popen.kill()


class JobRunner(QObject):
    """The queue: one job at a time, in submission order."""

    job_started = Signal(object)  # Job
    job_log = Signal(str)
    #: (Job, exit_code, ok) - after finish_run and artifact registration.
    job_finished = Signal(object, int, bool)
    queue_changed = Signal(int)  # jobs waiting
    #: A6: (Job, Question) - a driven job's question waits for the operator
    question_asked = Signal(object, object)
    #: A6: (Job) - that question no longer waits
    question_closed = Signal(object)

    def __init__(self, workspace: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.workspace = Path(workspace)
        self.python = sys.executable  # the rockslope env (decision D2)
        #: A6: asked at each start of an action with prompts (only then) -
        #: True runs it in a console window, as before driven mode (the
        #: Settings safety switch)
        self.console_for_prompts: Callable[[], bool] = settings.run_interactive_in_console
        self._queue: list[JobRequest] = []
        self._current: Job | None = None

    # -- public ------------------------------------------------------------ #

    @property
    def current(self) -> Job | None:
        return self._current

    @property
    def queued(self) -> int:
        return len(self._queue)

    def submit(self, request: JobRequest) -> None:
        self._queue.append(request)
        self.queue_changed.emit(len(self._queue))
        # Deferred: even a job that fails instantly (unlaunchable command) must
        # not run its whole lifecycle inside submit(), or callers could miss
        # its signals. The guard in _start_next keeps repeated shots harmless.
        QTimer.singleShot(0, self._start_next)

    def cancel_current(self) -> None:
        if self._current is not None:
            self._current.cancel()

    def answer(self, question: Question, text: str, *, record: Mapping[str, Any] | None = None) -> bool:
        """A6: the operator's answer to the current job's waiting *question*;
        False when it no longer waits (see :meth:`Job.answer`). A7: *record*
        - {"label", "fields"} of a panel answer - goes into prompt_log.jsonl."""
        if self._current is None:
            return False
        return self._current.answer(question, text, record=record)

    def shutdown(self) -> None:
        """A6: the window closes. A driven job cannot go on without the
        window that answers it, and must not be ended by its input closing:
        its process tree is killed and the run recorded CANCELLED at once -
        nothing waits for the process on the GUI thread. Other jobs are left
        as before."""
        job = self._current
        if job is None or not job.driven or job.done:
            return
        try:
            job.finished.disconnect()
        except (RuntimeError, TypeError):  # pragma: no cover - nothing connected
            pass
        job.cancel()
        try:
            finish_run(job.run_dir, -2, outputs=[], cancelled=True)
        except Exception:  # noqa: BLE001 - closing must never fail
            pass
        self._current = None

    # -- internals ---------------------------------------------------------- #

    def _start_next(self) -> None:
        if self._current is not None or not self._queue:
            return
        request = self._queue.pop(0)
        self.queue_changed.emit(len(self._queue))
        try:
            job = self._prepare(request)
        except Exception as exc:  # noqa: BLE001 - any setup failure is a job failure
            self.job_log.emit("ERROR: could not start job - {0}".format(exc))
            self._start_next()
            return
        self._current = job
        job.log_line.connect(self.job_log)
        job.finished.connect(lambda code: self._on_finished(job, code))
        job.question_asked.connect(lambda question: self.question_asked.emit(job, question))
        job.question_closed.connect(lambda: self.question_closed.emit(job))
        self.job_started.emit(job)
        self.job_log.emit("=== {0} ===".format(job.run_dir.name))
        job.start()

    def _prepare(self, request: JobRequest) -> Job:
        engine, action = request.engine, request.action

        # A6: an action with prompts runs driven unless Settings asks for the
        # console; its prompts file is read before anything is created, so a
        # broken one leaves no run folder
        prompts: PromptSpec | None = None
        if action.interactive and action.prompts and not self.console_for_prompts():
            params_path = engine.params_path(action)
            prompts = load_prompts(
                engine.prompts_path(action),
                params=load_params(params_path) if params_path is not None else None,
                no_params=params_path is None,
                # A7: an evidence command's {input:<key>} (a multiple one alone)
                inputs={slot.key: slot.multiple for slot in action.inputs},
            )

        run_dir = create_run_dir(self.workspace, engine.id, action.id, preset=request.preset)

        params_file: Path | None = None
        if action.params:
            params_file = write_params_file(run_dir, request.params, request.preset)

        argv = render_argv(
            engine,
            action,
            python=self.python,
            run_dir=run_dir,
            params_file=params_file,
            inputs=request.input_paths(),
        )
        cwd = engine.working_dir()
        if not cwd.is_dir():
            raise ManifestError(
                "engine {0}: working directory {1} does not exist".format(engine.id, cwd)
            )

        display = render_command(
            engine,
            action,
            python=self.python,
            run_dir=run_dir,
            params_file=params_file,
            inputs=request.input_paths(),
        )
        extra: dict[str, Any] = {"argv": argv, "interactive": action.interactive}
        if request.preset is not None:
            extra["preset"] = request.preset
            extra["preset_modified"] = bool(request.preset_modified)
            if request.preset_user:                 # A12: the shell's record only, never params.json
                extra["preset_user"] = request.preset_user
                extra["preset_origin"] = PRESET_ORIGIN_USER
        if prompts is not None:                     # A6: driven runs only
            extra["driven"] = True
            extra["prompts"] = action.prompts
        write_run_manifest(
            run_dir,
            engine=engine.id,
            engine_version=engine.version,
            action=action.id,
            params=request.params,
            inputs=request.input_ids(),
            command=display,
            cwd=cwd,
            extra=extra,
        )
        return Job(request, run_dir, argv, cwd, prompts=prompts)

    def _on_finished(self, job: Job, exit_code: int) -> None:
        if job.cancelled and exit_code == 0:
            # taskkill reports 1 on Windows, but be safe on every path:
            exit_code = -2
        ok = exit_code == 0
        # Cancelled by the operator inside the engine's own window: only
        # trusted with a non-zero exit, so it can never un-succeed a run.
        job.engine_cancelled = (
            not job.cancelled
            and not ok
            and (job.run_dir / ADAPTER_CANCELLED_NAME).is_file()
        )

        outputs_summary: list[str] = []
        registered: list[Artifact] = []
        if ok:
            try:
                registered, problems = self._register_outputs(job)
            except Exception as exc:  # noqa: BLE001 - never leave the queue stuck
                registered, problems = [], [
                    "the outputs could not be registered - {0!r}".format(exc)
                ]
            outputs_summary = [a.artifact_id for a in registered]
            for line in problems:
                self.job_log.emit("WARNING: " + line)

        try:
            finish_run(
                job.run_dir,
                exit_code,
                outputs=outputs_summary,
                cancelled=job.cancelled or job.engine_cancelled,
            )
        except Exception as exc:  # noqa: BLE001
            self.job_log.emit("ERROR: could not record run end - {0}".format(exc))
            ok = False

        if not ok:
            self._show_adapter_error(job)
        if job.driven and exit_code != 0 and not job.cancelled and not job.engine_cancelled:
            job.failure_text = self._failure_text(job)

        if job.cancelled:
            self.job_log.emit("=== cancelled (exit code {0}) ===".format(exit_code))
        elif job.engine_cancelled and job.driven:
            # A12 session's wording fix: a driven job has no window of its own
            # - the operator ended it with a quit answer in the Question tab
            self.job_log.emit(DRIVEN_QUIT_LINE.format(exit_code))
        elif job.engine_cancelled:
            self.job_log.emit(
                "=== cancelled in the engine's own window (exit code {0}) - nothing "
                "registered ===".format(exit_code)
            )
        elif ok:
            self.job_log.emit(
                "=== finished OK, {0} artifact(s) registered ===".format(len(registered))
            )
        else:
            self.job_log.emit("=== FAILED with exit code {0} ===".format(exit_code))

        self._current = None
        self.job_finished.emit(job, exit_code, ok)
        self._start_next()

    def _show_adapter_error(self, job: Job) -> None:
        """Echo the adapter's persisted error message into the log panel.

        Interactive engines run in their own console window, which closes with
        the process - without this the reason for an early failure is gone.
        ``adapter_cancelled.txt`` (an operator cancel inside the engine's own
        window) is echoed the same way.
        """
        for name in (ADAPTER_ERROR_NAME, ADAPTER_CANCELLED_NAME):
            path = job.run_dir / name
            try:
                text = path.read_text(encoding="utf-8").strip()
            except OSError:
                continue
            if text:
                self.job_log.emit("--- {0} ---".format(name))
                for line in text.splitlines():
                    self.job_log.emit(line)

    @staticmethod
    def _failure_text(job: Job) -> str:
        """A6: a failed driven job's message, unchanged: ``adapter_error.txt``
        when the engine wrote one (not blank), otherwise the stderr it kept
        ('' when the engine wrote neither)."""
        try:
            text = (job.run_dir / ADAPTER_ERROR_NAME).read_bytes().decode("utf-8", errors="replace")
        except OSError:
            text = ""
        if text.strip():
            return text.replace("\r\n", "\n")
        return job.stderr_text()

    def _register_outputs(self, job: Job) -> tuple[list[Artifact], list[str]]:
        """Apply the outputs.json contract. Never raises: problems come back
        as warning lines - a bad outputs.json must not un-succeed the run."""
        request = job.request
        outputs_path = job.run_dir / OUTPUTS_NAME
        problems: list[str] = []

        mapping: Mapping[str, Any] = {}
        if not request.action.outputs:
            return [], problems
        if not outputs_path.is_file():
            # A9: an action whose outputs are all optional may write nothing
            if not all(slot.optional for slot in request.action.outputs):
                problems.append(
                    "engine wrote no {0}; declared outputs were not registered".format(
                        OUTPUTS_NAME
                    )
                )
            return [], problems
        try:
            with open(outputs_path, "r", encoding="utf-8") as handle:
                mapping = json.load(handle)
            if not isinstance(mapping, dict):
                raise ValueError("must be an object of {output_key: [files]}")
        except (OSError, ValueError, RecursionError) as exc:
            problems.append("unreadable {0} - {1}".format(OUTPUTS_NAME, exc))
            return [], problems

        registered: list[Artifact] = []
        input_ids: list[str] = []
        for value in request.input_ids().values():
            input_ids.extend(value if isinstance(value, list) else [value])

        def register(slot, key: str, files) -> None:
            if isinstance(files, str):
                files = [files]
            # anything but a path or a list of paths is a warning: it used to
            # raise past this method and leave the queue stuck (review
            # MANIFEST-1, there before A9)
            if not isinstance(files, list) or not all(
                isinstance(name, str) and name for name in files
            ):
                problems.append(
                    "output {0!r}: {1} must give a path or a list of paths, not "
                    "{2}".format(key, OUTPUTS_NAME, json.dumps(files)[:80])
                )
                return
            try:
                registered.append(
                    core_artifacts.write_provenance(
                        job.run_dir,
                        key=key,
                        type=slot.type,
                        files=files,
                        engine=request.engine.id,
                        engine_version=request.engine.version,
                        action=request.action.id,
                        params=request.params,
                        inputs=input_ids,
                    )
                )
            except (core_artifacts.ArtifactError, OSError, ValueError) as exc:
                problems.append("output {0!r}: {1}".format(key, exc))

        for slot in request.action.outputs:
            if slot.indexed:
                # '<key><n>' keys, in numeric order - one artifact per index
                # (2026-09-21: a project's per-scan clouds and transforms)
                matched = sorted(
                    (k for k in mapping if slot.matches(k) and mapping[k]),
                    key=lambda k: int(k[len(slot.key):]),
                )
                if not matched and not slot.optional:
                    problems.append(
                        "declared output {0!r} (indexed) has no {0}<n> entry in {1}".format(
                            slot.key, OUTPUTS_NAME
                        )
                    )
                for key in matched:
                    register(slot, key, mapping[key])
                continue
            files = mapping.get(slot.key)
            if not files:
                if not slot.optional:  # A9: an optional output may be absent
                    problems.append(
                        "declared output {0!r} missing from {1}".format(
                            slot.key, OUTPUTS_NAME
                        )
                    )
                continue
            register(slot, slot.key, files)

        for key in mapping:
            if not any(slot.matches(key) for slot in request.action.outputs):
                problems.append(
                    "{0} names {1!r}, which the manifest does not declare".format(
                        OUTPUTS_NAME, key
                    )
                )
        return registered, problems
