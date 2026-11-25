"""One call of an action's pre-flight or import command (amendment A11,
2026-11-25).

The engine panel runs these itself - never through the job queue - and never
waits for one: :class:`EngineCommand` starts the command as a ``QProcess``
and reports once, through :attr:`EngineCommand.finished`, with a
:class:`CommandOutcome`, always from the event loop (never from inside
:meth:`EngineCommand.start`).

* **Folder**: every call gets a fresh scratch folder,
  ``<workspace>/.lithocloud/checks/<kind>-<random>`` (``core.engine_check``),
  which is the command's ``{run_dir}``. ``{params_file}`` - written only when
  the template uses it - is the form's values exactly as a run writes them
  (``job_runner.write_params_file``, with the ``"preset"`` key of A4); the
  inputs are passed as a run passes them; the cwd is the engine's. The folder
  is removed when the call ends, after the command's process has exited - a
  preview first reads the config file's bytes, which the config view shows
  and Export writes. A folder Windows still holds is tried again a second
  later, and any folder left behind is removed by a later call once it is a
  day old.
* **Timeout**: :data:`TIMEOUT_S` (60 s); the command's process tree is then
  killed and the call could not run.
* **Cancel**: kills the process tree the same way (``taskkill /T /F`` on
  Windows, as a run's Cancel); the outcome is "cancelled". Should the process
  not report its end within :data:`KILL_GRACE_S`, the outcome is given anyway
  and the process is left to end on its own - never waited for on the GUI
  thread; its folder goes when it ends.
* A command that cannot start, exits non-zero, times out, or writes no answer
  file or a malformed one could not run, with one line saying why
  (:attr:`CommandOutcome.reason`; an ``adapter_error.txt`` the command left
  in the folder gives its first line) - never an exception.
* stdin is closed at once: a command that asks a question fails at once
  instead of waiting for the timeout.
"""

from __future__ import annotations

import locale
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from PySide6.QtCore import QCoreApplication, QObject, QProcess, QTimer, Signal

from lithocloud.core import (
    Action,
    ContractError,
    Engine,
    ImportResult,
    ManifestError,
    ParamSpec,
    PreflightResult,
    load_import,
    load_preflight,
    make_check_dir,
    purge_stale_check_dirs,
    read_config_bytes,
    remove_check_dir,
    render_action_argv,
    template_placeholders,
)
from lithocloud.core.engine_check import IMPORT_NAME, PREFLIGHT_NAME

from .job_runner import ADAPTER_ERROR_NAME, write_params_file

#: Seconds a pre-flight or import command may take (brief V8 item 3).
#: Tests lower it.
TIMEOUT_S: float = 60.0
#: Seconds a killed command may take to report its end before the outcome
#: is given anyway.
KILL_GRACE_S: float = 5.0
#: The last bytes of what the command printed that are kept for the log.
OUTPUT_LIMIT = 64 * 1024

#: The three kinds of call: the check before a run, the same check for the
#: config view, and an import.
KINDS = ("preflight", "preview", "import")

#: Processes a kill could not end within KILL_GRACE_S: kept here, without a
#: parent, until they end - destroying a running QProcess would kill and wait
#: for it on the GUI thread (review PROCESS-2).
_DETACHED: set = set()
_RELEASE_ON_QUIT = [False]

_CONTINUATION = bytes(range(0x80, 0xC0))
_LINE_BREAK = re.compile(rb"[\r\n]")


def _let_go(proc: QProcess) -> None:
    """Destroying a QProcess whose process still runs kills it and waits up
    to 30 s on the GUI thread: tell it the process is over first (it was
    killed already; Windows ends it when it can)."""
    try:
        proc.setProcessState(QProcess.ProcessState.NotRunning)
    except (AttributeError, RuntimeError):
        pass


def release_detached() -> None:
    """The studio is quitting: let go of every process a kill could not end,
    so that leaving never waits for one (fix-check FC-PROCESS-2). Their
    folders are left to the purge of folders a day old."""
    for proc in list(_DETACHED):
        try:
            proc.finished.disconnect()
        except (RuntimeError, TypeError):
            pass
        _let_go(proc)
    _DETACHED.clear()


@dataclass
class CommandOutcome:
    """How one call ended."""

    kind: str
    #: "done" (the answer file was read: :attr:`result`), "failed" (the
    #: command could not run: :attr:`reason`) or "cancelled"
    status: str
    result: "PreflightResult | ImportResult | None" = None
    reason: str = ""
    #: what the command printed (stdout and stderr, its last OUTPUT_LIMIT
    #: bytes) and an adapter_error.txt it left, for the log
    output: str = ""
    #: a preview's config file, read before its folder went: the bytes as
    #: the engine wrote them, or None with :attr:`config_note` saying why
    config_bytes: bytes | None = None
    config_note: str = ""
    #: the config file's name, as the result gives it
    config_name: str = ""


def command_key(kind: str) -> str:
    """The manifest key whose template a kind of call runs."""
    return "import_config" if kind == "import" else "preflight"


def _template(action: Action, kind: str) -> str:
    return getattr(action, command_key(kind)) or ""


def uses_params_file(action: Action, kind: str) -> bool:
    """Whether the template of this call writes ``{params_file}`` - the form
    must then pass its check first (Mohammad, 2026-11-25)."""
    return "params_file" in template_placeholders(_template(action, kind))


def used_inputs(action: Action, kind: str) -> set[str]:
    """The input keys the template of this call names."""
    return {
        name[len("input:"):]
        for name in template_placeholders(_template(action, kind))
        if name.startswith("input:")
    }


def decode_output(data: bytes) -> str:
    """A command's printed bytes: UTF-8, else the locale's encoding (a
    Python child writes its piped output in the locale's code page)."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode(locale.getpreferredencoding(False) or "latin-1", errors="replace")


class EngineCommand(QObject):
    """One run of an action's ``preflight`` or ``import_config`` template."""

    #: a :class:`CommandOutcome`, exactly once per started call
    finished = Signal(object)

    def __init__(
        self,
        engine: Engine,
        action: Action,
        kind: str,
        *,
        workspace: "Path | None",
        python: str,
        spec: "ParamSpec | None" = None,
        params: "Mapping[str, Any] | None" = None,
        preset: str | None = None,
        inputs: "Mapping[str, Any] | None" = None,
        json_file: "Path | str | None" = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        if kind not in KINDS:
            raise ValueError("kind must be one of {0}, got {1!r}".format(", ".join(KINDS), kind))
        self.engine = engine
        self.action = action
        self.kind = kind
        self.workspace = Path(workspace) if workspace is not None else None
        self.python = python
        self.spec = spec
        self.params = dict(params) if params is not None else None
        self.preset = preset
        self.inputs = dict(inputs or {})
        self.json_file = json_file
        self.folder: Path | None = None
        self.argv: list[str] = []
        self._proc: QProcess | None = None
        self._timer: QTimer | None = None
        self._grace: QTimer | None = None
        self._output = bytearray()
        #: the output was cut to its last OUTPUT_LIMIT bytes
        self._trimmed = False
        #: an adapter_error.txt the command left, as text
        self._adapter_text = ""
        self._cancelled = False
        self._timed_out = False
        self._started = False
        self._done = False

    # -- public -------------------------------------------------------------- #

    @property
    def running(self) -> bool:
        """True from :meth:`start` until the outcome is known."""
        return self._started and not self._done

    def start(self) -> None:
        """Make the folder, write the params, start the command. Never
        raises; whatever happens, the outcome comes from the event loop."""
        if self._started:
            return
        self._started = True
        if self.workspace is None:
            self._finish("failed", reason="no project folder is open")
            return
        purge_stale_check_dirs(self.workspace)
        try:
            self.folder = make_check_dir(self.workspace, self.kind)
        except OSError as exc:
            self._finish("failed", reason="its scratch folder could not be made - {0}".format(exc))
            return
        try:
            params_file = None
            if uses_params_file(self.action, self.kind):
                if self.params is None:
                    raise ManifestError("the command uses {params_file} but the form gave no values")
                params_file = write_params_file(self.folder, self.params, self.preset)
            argv = render_action_argv(
                self.engine,
                self.action,
                command_key(self.kind),
                python=self.python,
                run_dir=self.folder,
                params_file=params_file,
                inputs=self.inputs,
                json_file=self.json_file,
            )
        except (ManifestError, OSError, ValueError) as exc:
            self._finish("failed", reason=str(exc))
            return
        if not argv:
            self._finish("failed", reason="the command template gives no command")
            return
        cwd = self.engine.working_dir()
        if not cwd.is_dir():
            self._finish("failed", reason="the engine's working folder {0} does not exist".format(cwd))
            return

        self.argv = argv
        proc = QProcess(self)
        proc.setProgram(argv[0])
        proc.setArguments(argv[1:])
        proc.setWorkingDirectory(str(cwd))
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        # method slots, not lambdas: they end with this object
        proc.readyReadStandardOutput.connect(self._drain)
        proc.started.connect(self._on_started)
        proc.finished.connect(self._on_finished)
        proc.errorOccurred.connect(self._on_error)
        self._proc = proc
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(self._on_timeout)
        self._timer = timer
        timer.start(int(TIMEOUT_S * 1000))
        proc.start()

    def cancel(self) -> None:
        """Stop the command (its whole process tree); the outcome is
        "cancelled", once the process has ended. Nothing happens after the
        outcome is known."""
        if not self.running or self._cancelled:
            return
        self._cancelled = True
        if self._proc is None or self._proc.state() == QProcess.ProcessState.NotRunning:
            self._finish("cancelled")
            return
        self._kill()

    def abandon(self) -> None:
        """The studio is closing: kill the process tree, remove the folder,
        report nothing."""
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
            if not self._proc.waitForFinished(2000):
                _let_go(self._proc)            # never a second, 30 s wait when it is destroyed
        remove_check_dir(self.folder)

    # -- internals ----------------------------------------------------------- #

    def _kill_tree(self) -> None:
        proc = self._proc
        if proc is None:
            return
        pid = int(proc.processId() or 0)
        if pid and sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        proc.kill()                     # the direct child, should taskkill have missed it

    def _kill(self) -> None:
        """Kill the tree and give its end KILL_GRACE_S to arrive."""
        self._kill_tree()
        if self._grace is None:
            grace = QTimer(self)
            grace.setSingleShot(True)
            grace.timeout.connect(self._on_grace)
            self._grace = grace
            grace.start(int(KILL_GRACE_S * 1000))

    def _on_started(self) -> None:
        if self._proc is not None:
            self._proc.closeWriteChannel()      # no question can be answered
        if self._cancelled or self._timed_out:  # asked before there was a pid
            self._kill_tree()

    def _on_timeout(self) -> None:
        if self._done or self._cancelled:
            return
        self._timed_out = True
        self._kill()

    def _on_grace(self) -> None:
        """The killed process never reported its end: give the outcome."""
        if self._done:
            return
        self._finish_after_end()

    def _drain(self) -> None:
        if self._proc is None:
            return
        self._output += bytes(self._proc.readAllStandardOutput())
        if len(self._output) > OUTPUT_LIMIT:
            del self._output[: len(self._output) - OUTPUT_LIMIT]
            self._trimmed = True

    def _on_error(self, error: QProcess.ProcessError) -> None:
        # FailedToStart comes without 'finished'; the others are followed by it
        if error != QProcess.ProcessError.FailedToStart or self._done:
            return
        if self._cancelled:
            self._finish("cancelled")
            return
        detail = self._proc.errorString() if self._proc is not None else ""
        program = Path(self.argv[0]).name if self.argv else "?"
        self._finish("failed", reason="the command could not start ({0}){1}".format(
            program, " - " + detail if detail else ""))

    def _on_finished(self, code: int, status: QProcess.ExitStatus) -> None:
        if self._done:
            return
        self._drain()
        self._finish_after_end(code, status)

    def _finish_after_end(self, code: int | None = None, status: Any = None) -> None:
        if self._cancelled:
            self._finish("cancelled")
        elif self._timed_out:
            self._finish("failed", reason="it did not finish within {0:g} s".format(TIMEOUT_S))
        elif code is None:
            self._finish("failed", reason="the command never reported its end")
        elif status == QProcess.ExitStatus.CrashExit:
            self._finish("failed", reason=self._with_adapter_error(
                "the command crashed (exit code {0})".format(code)))
        elif code != 0:
            self._finish("failed", reason=self._with_adapter_error(
                "the command exited with code {0}".format(code)))
        else:
            self._read_answer()

    def _adapter_error(self) -> str:
        """adapter_error.txt as a run reads it: UTF-8 (job_runner)."""
        if self.folder is None:
            return ""
        try:
            with open(self.folder / ADAPTER_ERROR_NAME, "rb") as handle:
                return handle.read(OUTPUT_LIMIT).decode("utf-8", errors="replace").strip()
        except OSError:
            return ""

    def _with_adapter_error(self, reason: str) -> str:
        text = self._adapter_error()
        if not text:
            return reason
        # kept as text, joined after the command's own bytes are decoded
        # (they may be in another encoding - review PROCESS-1)
        self._adapter_text = text
        return "{0} - {1}".format(reason, text.splitlines()[0])

    def _output_text(self) -> str:
        """What the command printed, then an adapter_error.txt it left."""
        data = bytes(self._output)
        if self._trimmed:
            # the cut may fall inside a character or a line: start at the
            # next line break (\r too: progress lines), unless nothing but the
            # break would be left - then keep the long last line's tail
            # (review PROCESS-1, fix-check FC-PROCESS-1)
            match = _LINE_BREAK.search(data)
            rest = data[match.end():] if match is not None else b""
            data = rest if rest.strip() else data.lstrip(_CONTINUATION)
        text = decode_output(data) if data else ""
        if self._adapter_text:
            if text and not text.endswith("\n"):
                text += "\n"
            text += "--- {0} ---\n{1}\n".format(ADAPTER_ERROR_NAME, self._adapter_text)
        return text

    def _read_answer(self) -> None:
        assert self.folder is not None
        name = IMPORT_NAME if self.kind == "import" else PREFLIGHT_NAME
        try:
            if self.kind == "import":
                result: Any = load_import(self.folder / name, self.spec)
            else:
                result = load_preflight(self.folder / name, self.spec)
        except ContractError as exc:
            self._finish("failed", reason=str(exc))
            return
        except Exception as exc:  # noqa: BLE001 - never an exception past the contract
            self._finish("failed", reason="its answer could not be read - {0!r}".format(exc))
            return
        self._finish("done", result=result)

    def _detach_process(self) -> bool:
        """A process still running when the outcome is given (the grace
        fallback): leave it to end on its own, then delete it and its folder.
        True when it was detached."""
        proc = self._proc
        if proc is None or proc.state() == QProcess.ProcessState.NotRunning:
            return False
        for signal, slot in (
            (proc.finished, self._on_finished),
            (proc.errorOccurred, self._on_error),
            (proc.readyReadStandardOutput, self._drain),
            (proc.started, self._on_started),
        ):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        proc.setParent(None)
        _DETACHED.add(proc)
        app = QCoreApplication.instance()
        if app is not None and not _RELEASE_ON_QUIT[0]:
            app.aboutToQuit.connect(release_detached)
            _RELEASE_ON_QUIT[0] = True
        folder = self.folder

        def ended(*_args) -> None:
            _DETACHED.discard(proc)
            proc.deleteLater()
            remove_check_dir(folder)

        proc.readyReadStandardOutput.connect(proc.readAllStandardOutput)   # never a full pipe
        proc.finished.connect(ended)
        self._proc = None
        return True

    def _finish(self, status: str, *, result: Any = None, reason: str = "") -> None:
        if self._done:
            return
        self._done = True
        for timer in (self._timer, self._grace):
            if timer is not None:
                timer.stop()
        try:
            outcome = CommandOutcome(
                kind=self.kind, status=status, result=result, reason=reason, output=self._output_text()
            )
            if self.kind == "preview" and status == "done" and self.folder is not None:
                outcome.config_name = result.config_file or ""
                outcome.config_bytes, outcome.config_note = read_config_bytes(result, self.folder)
        except Exception as exc:  # noqa: BLE001 - the panel must always hear the end (review CORE-1)
            outcome = CommandOutcome(
                kind=self.kind, status="failed", reason="its answer could not be read - {0!r}".format(exc)
            )
            try:
                outcome.output = self._output_text()
            except Exception:  # noqa: BLE001
                pass
        if self._detach_process():
            pass                               # its folder goes when it ends
        elif not remove_check_dir(self.folder):
            folder = self.folder               # Windows may still hold a killed command's file
            QTimer.singleShot(1000, lambda: remove_check_dir(folder))
        # always from the event loop - never from inside start()
        QTimer.singleShot(0, self, lambda: self.finished.emit(outcome))
