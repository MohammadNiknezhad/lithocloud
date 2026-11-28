"""The wording fix of the A12 session (spec docs/specs/shell-user-presets.md
section 5): a DRIVEN job the operator ended by a quit answer reads
"cancelled by your answer to the engine's question" - there is no window of
its own; a job in its own console window keeps "cancelled in the engine's
own window". Both launch paths, real subprocesses."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, QTimer

from driven_fake import defaults, write_driven_engine
from lithocloud.core import load_manifest, read_run_manifest
from lithocloud.ui import settings
from lithocloud.ui.job_runner import DRIVEN_QUIT_LINE, JobRequest, JobRunner

TIMEOUT_MS = 30_000
CONSOLE_LINE = "=== cancelled in the engine's own window (exit code 1) - nothing registered ==="


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Never the registry: the safety switch is read from a temporary INI."""
    ini, legacy = str(tmp_path / "lithocloud.ini"), str(tmp_path / "legacy.ini")
    monkeypatch.setattr(settings, "_store", lambda: QSettings(ini, QSettings.Format.IniFormat))
    monkeypatch.setattr(settings, "_legacy_store", lambda: QSettings(legacy, QSettings.Format.IniFormat))


def run(qtbot, runner: JobRunner, request: JobRequest, answers: dict | None = None):
    lines: list[str] = []
    finished: list = []
    runner.job_log.connect(lines.append)
    runner.job_finished.connect(lambda job, code, ok: finished.append((job, code, ok)))
    if answers:
        runner.question_asked.connect(
            lambda _job, question: QTimer.singleShot(0, lambda: runner.answer(question, answers[question.id])))
    runner.submit(request)
    try:
        qtbot.waitUntil(lambda: bool(finished), timeout=TIMEOUT_MS)
    finally:
        job = runner.current
        pid = job.pid() if job is not None and not job.done else None
        if pid:                                     # never leave an engine waiting on input
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return finished[0], lines


def test_a_driven_job_ended_by_a_quit_answer_says_so(qtbot, tmp_path: Path) -> None:
    engine = load_manifest(write_driven_engine(tmp_path))
    runner = JobRunner(tmp_path / "workspace")
    runner.console_for_prompts = lambda: False       # driven
    request = JobRequest(engine, engine.action("ask"), params=defaults(case="engine_cancel"))
    (job, code, ok), lines = run(qtbot, runner, request, answers={"face": "q"})
    assert job.driven and job.engine_cancelled and not job.cancelled and (code, ok) == (1, False)
    assert DRIVEN_QUIT_LINE.format(1) in lines
    assert "=== cancelled by your answer to the engine's question (exit code 1) - nothing registered ===" in lines
    assert not any("own window" in line for line in lines)
    assert "--- adapter_cancelled.txt ---" in lines and "Stopped by the operator (q)." in lines
    assert read_run_manifest(job.run_dir)["cancelled"] is True and not (job.run_dir / "_DONE.json").exists()


def test_a_console_window_job_keeps_todays_line(qtbot, tmp_path: Path) -> None:
    folder = tmp_path / "engines" / "stub"
    folder.mkdir(parents=True)
    (folder / "adapter.py").write_text(
        "import pathlib, sys\nrun_dir = pathlib.Path(sys.argv[1])\n"
        "run_dir.joinpath('adapter_cancelled.txt').write_text('Esc in the review window', encoding='utf-8')\n"
        "sys.exit(1)\n", encoding="utf-8")
    (folder / "engine.yaml").write_text(
        'id: stub\nname: Stub\nversion: "0.0"\n'
        "actions: [{id: a, label: A, interactive: true, outputs: [{key: out, type: report}]}]\n"
        'run: {command: "{python} adapter.py {run_dir}", cwd: .}\n', encoding="utf-8")
    engine = load_manifest(folder)
    runner = JobRunner(tmp_path / "workspace")
    (job, code, ok), lines = run(qtbot, runner, JobRequest(engine=engine, action=engine.action("a")))
    assert not job.driven and job.engine_cancelled and (code, ok) == (1, False)
    assert CONSOLE_LINE in lines                                       # its own console window: as before
    assert any(line.startswith("(interactive - running in its own console window") for line in lines)
    assert not any("your answer" in line for line in lines)
    assert json.loads((job.run_dir / "manifest.json").read_text(encoding="utf-8"))["cancelled"] is True
