"""Amendment A11 (2026-11-25): the pieces under the Run pre-flight -
EngineCommand on its own, the params file a check gets, and the form's
apply_values / unfit."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from lithocloud.core import ParamSpec, find_engines, load_params
from lithocloud.ui import engine_command
from lithocloud.ui.engine_command import EngineCommand, decode_output, used_inputs, uses_params_file
from lithocloud.ui.job_runner import PARAMS_NAME, write_params_file
from lithocloud.ui.param_form import ParamForm

from preflight_fake import isolated_settings, no_dialog_left_open, write_fake_engine  # noqa: F401 - fixtures


@pytest.fixture()
def engine(tmp_path: Path):
    write_fake_engine(tmp_path)
    return [e for e in find_engines(tmp_path) if e.id == "fake"][0]


def command(engine, tmp_path: Path, **kwargs) -> EngineCommand:
    action = engine.action(kwargs.pop("action", "checked"))
    spec = load_params(engine.params_path(action))
    kwargs.setdefault("params", spec.validate({}))
    kwargs.setdefault("workspace", tmp_path / "ws")
    return EngineCommand(engine, action, kwargs.pop("kind", "preflight"), python=sys.executable, spec=spec,
                         **kwargs)


def test_the_outcome_never_comes_from_inside_start(qtbot, engine, tmp_path: Path) -> None:
    call = command(engine, tmp_path, workspace=None)
    got: list = []
    call.finished.connect(got.append)
    call.start()
    assert got == [] and not call.running                                # known, not yet told
    qtbot.waitUntil(lambda: got != [], timeout=2000)
    assert got[0].status == "failed" and got[0].reason == "no project folder is open"


def test_a_clean_call_reads_the_answer_and_removes_the_folder(qtbot, engine, tmp_path: Path) -> None:
    call = command(engine, tmp_path)
    with qtbot.waitSignal(call.finished, timeout=20000) as blocker:
        call.start()
    outcome = blocker.args[0]
    assert outcome.status == "done" and outcome.result.ok and outcome.result.notes == ("checked Francon",)
    assert "fake: done clean" in outcome.output
    assert call.folder is not None and not call.folder.exists()
    assert call.argv[:2] == [sys.executable, "fake.py"] and call.argv[-1] == "--cloud="


def test_a_missing_required_input_is_a_failed_outcome(qtbot, engine, tmp_path: Path) -> None:
    call = command(engine, tmp_path, action="needs_input")
    with qtbot.waitSignal(call.finished, timeout=5000) as blocker:
        call.start()
    assert blocker.args[0].reason == "fake/needs_input: missing input 'scan'"
    assert not call.folder.exists()


def test_cancel_and_start_after_the_end_do_nothing(qtbot, engine, tmp_path: Path) -> None:
    call = command(engine, tmp_path)
    with qtbot.waitSignal(call.finished, timeout=20000):
        call.start()
    call.cancel()
    call.start()
    assert not call.running


def test_an_unknown_kind_is_refused(engine, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="kind must be one of preflight, preview, import"):
        command(engine, tmp_path, kind="run")


def test_what_a_template_uses(engine) -> None:
    checked, needs, plain = engine.action("checked"), engine.action("needs_input"), engine.action("plain")
    assert uses_params_file(checked, "preflight") and uses_params_file(checked, "preview")
    assert not uses_params_file(checked, "import") and not uses_params_file(plain, "preflight")
    assert used_inputs(checked, "preflight") == {"cloud"} and used_inputs(needs, "preflight") == {"scan"}
    assert used_inputs(checked, "import") == set()


def test_decode_output_is_utf8_else_the_locale() -> None:
    assert decode_output("Démo ✓".encode("utf-8")) == "Démo ✓"
    assert decode_output("Démo".encode("cp1252")) == "Démo"


def test_the_limits() -> None:
    assert engine_command.OUTPUT_LIMIT == 64 * 1024 and engine_command.KILL_GRACE_S == 5.0


# --------------------------------------------------------------------------- #
# params.json exactly as a run writes it
# --------------------------------------------------------------------------- #


def test_write_params_file_is_what_a_run_writes(tmp_path: Path) -> None:
    path = write_params_file(tmp_path, {"seconds": 3.0, "message": "Größe"}, "audited")
    assert path == tmp_path / PARAMS_NAME
    assert json.loads(path.read_text(encoding="utf-8")) == {"seconds": 3.0, "message": "Größe", "preset": "audited"}
    raw = path.read_bytes()
    assert raw.endswith(b"}\n") and b"\r\n" not in raw and "Größe".encode("utf-8") in raw
    other = write_params_file(tmp_path / "x", {"a": 1}, None)
    assert json.loads(other.read_text(encoding="utf-8")) == {"a": 1}


# --------------------------------------------------------------------------- #
# ParamForm.apply_values and unfit
# --------------------------------------------------------------------------- #

SPEC = ParamSpec.from_dict({
    "version": 2,
    "fields": [
        {"key": "mode", "label": "Mode", "type": "choice", "default": "a", "choices": ["a", "b"]},
        {"key": "rows", "label": "Rows", "type": "int", "default": 10, "min": 1, "max": 1000},
        {"key": "big", "label": "Big", "type": "int", "default": 5},
        {"key": "ratio", "label": "Ratio", "type": "float", "default": 0.5},
        {"key": "dip", "label": "Dip", "type": "float", "default": 10.0, "min": 0, "max": 90},
        {"key": "name", "label": "Name", "type": "str", "default": ""},
        {"key": "pts", "label": "Points", "type": "xyz_list", "default": []},
        {"key": "late", "label": "Late", "type": "str", "default": "x", "visible_when": {"field": "mode", "in": ["b"]}},
    ],
})


@pytest.fixture()
def form(qtbot) -> ParamForm:
    widget = ParamForm(SPEC)
    qtbot.addWidget(widget)
    return widget


def test_apply_values_sets_only_its_keys_as_an_edit(form: ParamForm) -> None:
    form.widget("name").setText("typed")
    form.widget("pts").set_value([[1.0, 2.0, 3.0]])
    edited: list[str] = []
    form.value_edited.connect(edited.append)
    changed = form.apply_values({"rows": 20, "ratio": 0.5, "mode": "b"})
    assert changed == ["rows", "mode"] and edited == ["rows", "mode"]     # ratio was already 0.5
    values = form.values()
    assert values["rows"] == 20 and values["mode"] == "b" and values["name"] == "typed"
    assert values["pts"] == [[1.0, 2.0, 3.0]]
    assert form.is_visible("late")                                       # the visibility follows


def test_apply_values_refuses_and_changes_nothing(form: ParamForm) -> None:
    from lithocloud.core import ParamsError
    with pytest.raises(ParamsError, match="unknown parameter"):
        form.apply_values({"rows": 20, "nope": 1})
    with pytest.raises(ParamsError, match="rows: 5000 is above the maximum 1000"):
        form.apply_values({"mode": "b", "rows": 5000})
    assert form.values()["rows"] == 10 and form.values()["mode"] == "a"


@pytest.mark.parametrize(
    "values, problem",
    [
        ({"big": 3_000_000_000}, "key 'big': the form cannot hold 3000000000 - its box takes -2e+09 to 2e+09"),
        ({"big": 2_100_000_000}, "key 'big': the form cannot hold 2100000000"),
        ({"ratio": 1e15}, "key 'ratio': the form cannot hold 1000000000000000.0 - its box takes -1e+12 to 1e+12"),
        ({"ratio": 1e-7}, "key 'ratio': the form cannot hold 1e-07 - its box shows 6 decimals"),
        ({"ratio": 34.12345678}, "key 'ratio': the form cannot hold 34.12345678 - its box shows 6 decimals"),
        ({"name": "x" * 40000}, "key 'name': the form cannot hold a text of 40000 characters - its box takes 32767"),
        ({"name": "\U0001f600" * 16384}, "key 'name': the form cannot hold a text of 16384 characters (32768 as "
                                         "the box counts them) - its box takes 32767"),
    ],
)
def test_unfit_names_what_a_widget_cannot_hold(form: ParamForm, values, problem: str) -> None:
    problems = form.unfit(values)
    assert len(problems) == 1 and problems[0].startswith(problem)


def test_unfit_accepts_what_fits(form: ParamForm) -> None:
    assert form.unfit({"rows": 1000, "big": 2_000_000_000, "ratio": 34.123456, "dip": 90.0, "name": "ok",
                       "pts": [[1e300, 0.1234567, 3.0]], "mode": "b"}) == []


# -- review of V8 ---------------------------------------------------------------------- #


def test_a_cancel_before_the_process_has_started(qtbot, engine, tmp_path: Path, monkeypatch) -> None:
    """The branches for a cancel before there is a process (review PROCESS-3):
    cancelled at once, and the process killed as soon as it starts."""
    from PySide6.QtCore import QProcess

    started: list = []

    class LateStart(QProcess):
        def start(self, *args):
            self.parent().cancel()                       # before the process exists
            started.append(self)
            super().start(*args)

    monkeypatch.setattr(engine_command, "QProcess", LateStart)
    monkeypatch.setattr(engine_command, "TIMEOUT_S", 30.0)
    kills: list[int] = []
    real_kill = EngineCommand._kill_tree

    def recorded(self) -> None:
        kills.append(int(self._proc.processId() or 0))
        real_kill(self)

    monkeypatch.setattr(EngineCommand, "_kill_tree", recorded)
    call = command(engine, tmp_path, params={**load_params(engine.params_path("checked")).validate({}),
                                             "case": "sleep"})
    with qtbot.waitSignal(call.finished, timeout=5000) as blocker:
        call.start()
    assert blocker.args[0].status == "cancelled"
    proc = started[0]
    assert len(kills) == 1 and kills[0] != 0         # killed as soon as it started (fix-check FC-PROCESS-3)
    qtbot.waitUntil(lambda: proc.state() == QProcess.ProcessState.NotRunning, timeout=10000)


def test_a_process_a_kill_cannot_end_is_left_to_end_on_its_own(qtbot, engine, tmp_path: Path, monkeypatch) -> None:
    """Review PROCESS-2: after the grace the outcome comes, and the process is
    not destroyed (and waited for) with the command."""
    monkeypatch.setattr(engine_command, "KILL_GRACE_S", 0.5)
    monkeypatch.setattr(EngineCommand, "_kill_tree", lambda self: None)       # a kill that does nothing
    call = command(engine, tmp_path, params={**load_params(engine.params_path("checked")).validate({}),
                                             "case": "sleep"})
    with qtbot.waitSignal(call.finished, timeout=20000) as blocker:
        call.start()
        call.cancel()
    assert blocker.args[0].status == "cancelled"
    assert len(engine_command._DETACHED) == 1
    proc = next(iter(engine_command._DETACHED))
    assert proc.parent() is None and proc.state() != proc.ProcessState.NotRunning
    folder = call.folder
    assert folder.exists()                                                   # held until it ends
    call.deleteLater()
    qtbot.wait(50)
    assert proc.state() != proc.ProcessState.NotRunning                      # not killed with the command
    proc.kill()                                                              # end it now
    qtbot.waitUntil(lambda: not engine_command._DETACHED and not folder.exists(), timeout=10000)


def _kill_pid(pid: int) -> None:
    import subprocess
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                   creationflags=subprocess.CREATE_NO_WINDOW)


def test_quitting_lets_go_of_a_process_a_kill_cannot_end(qtbot, engine, tmp_path: Path, monkeypatch) -> None:
    """Fix-check FC-PROCESS-2: leaving the studio never waits for it."""
    import time
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(engine_command, "KILL_GRACE_S", 0.5)
    monkeypatch.setattr(EngineCommand, "_kill_tree", lambda self: None)
    call = command(engine, tmp_path, params={**load_params(engine.params_path("checked")).validate({}),
                                             "case": "sleep"})
    with qtbot.waitSignal(call.finished, timeout=20000):
        call.start()
        call.cancel()
    proc = next(iter(engine_command._DETACHED))
    pid = int(proc.processId())
    assert engine_command._RELEASE_ON_QUIT[0] is True
    receivers = QApplication.instance().receivers("2aboutToQuit()")
    assert receivers >= 1
    try:
        engine_command.release_detached()
        assert not engine_command._DETACHED and proc.state() == proc.ProcessState.NotRunning
        began = time.monotonic()
        proc.deleteLater()
        qtbot.wait(50)
        assert time.monotonic() - began < 5                              # no 30 s wait
    finally:
        _kill_pid(pid)


def test_abandon_lets_go_of_a_process_a_kill_cannot_end(qtbot, engine, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(EngineCommand, "_kill_tree", lambda self: None)
    call = command(engine, tmp_path, params={**load_params(engine.params_path("checked")).validate({}),
                                             "case": "sleep"})
    call.start()
    proc = call._proc
    pid = int(proc.processId())
    try:
        call.abandon()                                                   # waits 2 s, then lets go
        assert proc.state() == proc.ProcessState.NotRunning                  # destroying it will not wait
        assert not call.folder.exists()
    finally:
        _kill_pid(pid)
