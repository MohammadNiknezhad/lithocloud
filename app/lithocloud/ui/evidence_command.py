"""One run of a prompts entry's ``evidence_command`` (amendment A7, 2026-11-26).

It follows the A11 runner's rules and uses its constants (ui/engine_command:
:data:`~lithocloud.ui.engine_command.TIMEOUT_S`, the kill grace, the set of
detached processes released when the studio quits): a ``QProcess`` with
merged channels and stdin closed at once, a timeout after which its process
tree is killed, the outcome always from the event loop and never an
exception. It is its own class because its folder is NOT its own: it runs
in the run folder of a driven job, so it never creates a scratch folder,
never writes params.json and never removes anything - it only makes
``<run_dir>/_evidence/<prompt_id>/`` and deletes a stale ``evidence.json``
there before it starts (core/evidence.prepare_evidence_dir), then reads that
file after an exit 0.
"""

from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QObject, QProcess, QTimer, Signal

from lithocloud.core.engine_check import ContractError
from lithocloud.core.evidence import EVIDENCE_FILE, EvidenceAnswer, parse_evidence, prepare_evidence_dir

from . import engine_command

__all__ = ["EvidenceCommand", "EvidenceOutcome"]

_OUTPUT_LIMIT = 64 * 1024


@dataclass
class EvidenceOutcome:
    """How one evidence command ended."""

    status: str                      # "done" | "failed" | "cancelled"
    answer: EvidenceAnswer | None = None
    reason: str = ""
    output: str = ""


class EvidenceCommand(QObject):
    """``EvidenceCommand(argv, cwd, run_dir, prompt_id).start()``; one
    ``finished(EvidenceOutcome)``, from the event loop."""

    finished = Signal(object)

    def __init__(
        self, argv: list[str], cwd: Path, run_dir: Path, prompt_id: str, parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self.argv = list(argv)
        self.cwd = Path(cwd)
        self.run_dir = Path(run_dir)
        self.prompt_id = prompt_id
        self.folder: Path | None = None
        self._proc: QProcess | None = None
        self._timer: QTimer | None = None
        self._grace: QTimer | None = None
        self._output = bytearray()
        self._started = False
        self._done = False
        self._cancelled = False
        self._timed_out = False

    @property
    def running(self) -> bool:
        return self._started and not self._done

    def start(self) -> None:
        """Never raises; the outcome always comes from the event loop."""
        if self._started:
            return
        self._started = True
        if not self.argv:
            self._finish("failed", reason="the evidence command gives no command")
            return
        if not self.cwd.is_dir():
            self._finish("failed", reason="the engine's working folder {0} does not exist".format(self.cwd))
            return
        try:
            self.folder = prepare_evidence_dir(self.run_dir, self.prompt_id)
        except OSError as exc:
            self._finish("failed", reason="its folder could not be prepared - {0}".format(exc))
            return
        proc = QProcess(self)
        proc.setProgram(self.argv[0])
        proc.setArguments(self.argv[1:])
        proc.setWorkingDirectory(str(self.cwd))
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.readyReadStandardOutput.connect(self._drain)
        proc.started.connect(self._on_started)
        proc.finished.connect(self._on_finished)
        proc.errorOccurred.connect(self._on_error)
        self._proc = proc
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(self._on_timeout)
        self._timer = timer
        timer.start(int(engine_command.TIMEOUT_S * 1000))
        proc.start()

    def cancel(self) -> None:
        """Stop it (the whole process tree); the outcome is "cancelled"."""
        if not self.running or self._cancelled:
            return
        self._cancelled = True
        if self._proc is None or self._proc.state() == QProcess.ProcessState.NotRunning:
            self._finish("cancelled")
            return
        self._kill()

    def abandon(self) -> None:
        """The question or the window is gone: kill the tree, report nothing,
        never wait on the GUI thread."""
        if not self._started or self._done:
            return
        self._done = True
        for timer in (self._timer, self._grace):
            if timer is not None:
                timer.stop()
        if self._proc is not None:
            for signal in (self._proc.finished, self._proc.errorOccurred, self._proc.readyReadStandardOutput,
                           self._proc.started):
                try:
                    signal.disconnect()
                except (RuntimeError, TypeError):
                    pass
            self._kill_tree()
            self._detach()

    # -- internals ----------------------------------------------------------- #

    def _kill_tree(self) -> None:
        proc = self._proc
        if proc is None:
            return
        pid = int(proc.processId() or 0)
        if pid and sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        proc.kill()

    def _kill(self) -> None:
        self._kill_tree()
        if self._grace is None:
            grace = QTimer(self)
            grace.setSingleShot(True)
            grace.timeout.connect(self._on_grace)
            self._grace = grace
            grace.start(int(engine_command.KILL_GRACE_S * 1000))

    def _on_started(self) -> None:
        if self._proc is not None:
            self._proc.closeWriteChannel()      # no question can be answered
        if self._cancelled or self._timed_out:
            self._kill_tree()

    def _on_timeout(self) -> None:
        if self._done or self._cancelled:
            return
        self._timed_out = True
        self._kill()

    def _on_grace(self) -> None:
        if not self._done:
            self._end(None)

    def _drain(self) -> None:
        if self._proc is None:
            return
        self._output += bytes(self._proc.readAllStandardOutput())
        if len(self._output) > _OUTPUT_LIMIT:
            del self._output[: len(self._output) - _OUTPUT_LIMIT]

    def _on_error(self, error: QProcess.ProcessError) -> None:
        if error != QProcess.ProcessError.FailedToStart or self._done:
            return
        if self._cancelled:
            self._finish("cancelled")
            return
        detail = self._proc.errorString() if self._proc is not None else ""
        program = Path(self.argv[0]).name if self.argv else "?"
        self._finish("failed", reason="the evidence command could not start ({0}){1}".format(
            program, " - " + detail if detail else ""))

    def _on_finished(self, code: int, status: QProcess.ExitStatus) -> None:
        if self._done:
            return
        self._drain()
        self._end(code, status)

    def _end(self, code: int | None, status=None) -> None:
        if self._cancelled:
            self._finish("cancelled")
        elif self._timed_out:
            self._finish("failed", reason="it did not finish within {0:g} s".format(engine_command.TIMEOUT_S))
        elif code is None:
            self._finish("failed", reason="the evidence command never reported its end")
        elif status == QProcess.ExitStatus.CrashExit or code != 0:
            what = "crashed (exit code {0})" if status == QProcess.ExitStatus.CrashExit else "exited with code {0}"
            self._finish("failed", reason=self._with_error_file("the evidence command " + what.format(code)))
        else:
            try:
                answer = parse_evidence(self.folder / EVIDENCE_FILE)
            except ContractError as exc:
                self._finish("failed", reason=str(exc))
                return
            self._finish("done", answer=answer)

    def _with_error_file(self, reason: str) -> str:
        """The first line of an adapter_error.txt the command left in ITS
        folder (never the run folder's, which belongs to the run)."""
        if self.folder is None:
            return reason
        try:
            with open(self.folder / "adapter_error.txt", "rb") as handle:
                text = handle.read(_OUTPUT_LIMIT).decode("utf-8", errors="replace").strip()
        except OSError:
            return reason
        return "{0} - {1}".format(reason, text.splitlines()[0]) if text else reason

    def _detach(self) -> None:
        """A process still running: leave it to end on its own (destroying a
        running QProcess would wait for it on the GUI thread)."""
        proc = self._proc
        if proc is None or proc.state() == QProcess.ProcessState.NotRunning:
            return
        proc.setParent(None)
        engine_command._DETACHED.add(proc)
        app = QCoreApplication.instance()
        if app is not None and not engine_command._RELEASE_ON_QUIT[0]:
            app.aboutToQuit.connect(engine_command.release_detached)
            engine_command._RELEASE_ON_QUIT[0] = True

        def ended(*_args) -> None:
            engine_command._DETACHED.discard(proc)
            proc.deleteLater()

        proc.readyReadStandardOutput.connect(proc.readAllStandardOutput)   # never a full pipe
        proc.finished.connect(ended)
        self._proc = None

    def _finish(self, status: str, *, answer: EvidenceAnswer | None = None, reason: str = "") -> None:
        if self._done:
            return
        self._done = True
        for timer in (self._timer, self._grace):
            if timer is not None:
                timer.stop()
        output = engine_command.decode_output(bytes(self._output)) if self._output else ""
        outcome = EvidenceOutcome(status=status, answer=answer, reason=reason, output=output)
        self._detach()
        QTimer.singleShot(0, self, lambda: self.finished.emit(outcome))
