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
  not report its end within :data:`KILL_GRACE_S`, the outcome is given anyway.
* A command that cannot start, exits non-zero, times out, or writes no answer
  file or a malformed one could not run, with one line saying why
  (:attr:`CommandOutcome.reason`; an ``adapter_error.txt`` the command left
  in the folder gives its first line) - never an exception.
* stdin is closed at once: a command that asks a question fails at once
  instead of waiting for the timeout.
"""

from __future__ import annotations

import locale
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from lithocloud.core import (
    Action,
    ContractError,
    Engine,
    ImportResult,
    ManifestError,
    ParamSpec,
    PreflightResult,
    make_check_dir,
    parse_import,
    parse_preflight,
    purge_stale_check_dirs,
    read_config_bytes,
    read_contract_file,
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
            self._proc.waitForFinished(2000)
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
        if self.folder is None:
            return ""
        try:
            with open(self.folder / ADAPTER_ERROR_NAME, "rb") as handle:
                return decode_output(handle.read(OUTPUT_LIMIT)).strip()
        except OSError:
            return ""

    def _with_adapter_error(self, reason: str) -> str:
        text = self._adapter_error()
        if not text:
            return reason
        if not self._output.endswith(b"\n") and self._output:
            self._output += b"\n"
        self._output += "--- {0} ---\n{1}\n".format(ADAPTER_ERROR_NAME, text).encode("utf-8")
        return "{0} - {1}".format(reason, text.splitlines()[0])

    def _read_answer(self) -> None:
        assert self.folder is not None
        name = IMPORT_NAME if self.kind == "import" else PREFLIGHT_NAME
        try:
            data = read_contract_file(self.folder / name)
            if self.kind == "import":
                result: Any = parse_import(data, self.spec)
            else:
                result = parse_preflight(data, self.spec)
        except ContractError as exc:
            self._finish("failed", reason=str(exc))
            return
        self._finish("done", result=result)

    def _finish(self, status: str, *, result: Any = None, reason: str = "") -> None:
        if self._done:
            return
        self._done = True
        for timer in (self._timer, self._grace):
            if timer is not None:
                timer.stop()
        outcome = CommandOutcome(
            kind=self.kind,
            status=status,
            result=result,
            reason=reason,
            output=decode_output(bytes(self._output)) if self._output else "",
        )
        if self.kind == "preview" and status == "done" and self.folder is not None:
            outcome.config_name = result.config_file or ""
            outcome.config_bytes, outcome.config_note = read_config_bytes(result, self.folder)
        if not remove_check_dir(self.folder):
            folder = self.folder               # Windows may still hold a killed command's file
            QTimer.singleShot(1000, lambda: remove_check_dir(folder))
        # always from the event loop - never from inside start()
        QTimer.singleShot(0, self, lambda: self.finished.emit(outcome))
