"""Amendment A6 (session V10): the demo engine's 'ask' action, driven and in
a console window - its prompts file, its four questions (auto, check with
auto_if, decision, unknown), its "\\r" counter, non-ASCII line, stderr line
and refusal, the whole flow through the main window, and EQUIVALENCE: the
same answers, driven or in a console, write the same output files."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtTest import QTest

from lithocloud.core import create_project, load_manifest, load_params, load_prompts, read_run_manifest
from lithocloud.ui import settings
from lithocloud.ui.job_runner import PROMPT_LOG_NAME, JobRequest, JobRunner
from lithocloud.ui.main_window import QUESTION_TAB, WAITING_PREFIX, MainWindow

TIMEOUT_MS = 30_000
REPO = Path(__file__).resolve().parents[1]
DEMO_DIR = REPO / "engines" / "_demo"


def _demo_module():
    spec = importlib.util.spec_from_file_location("demo_engine_v10", DEMO_DIR / "demo_engine.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


DEMO = _demo_module()
#: every runner a test made, so a failed test leaves no engine waiting
_RUNNERS: list = []


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ini = str(tmp_path / "lithocloud.ini")
    legacy = str(tmp_path / "legacy.ini")
    monkeypatch.setattr(settings, "_store", lambda: QSettings(ini, QSettings.Format.IniFormat))
    monkeypatch.setattr(settings, "_legacy_store", lambda: QSettings(legacy, QSettings.Format.IniFormat))


@pytest.fixture(autouse=True)
def no_engine_left_waiting():
    yield
    for runner in _RUNNERS:
        job = runner.current
        pid = job.pid() if job is not None and not job.done else None
        if pid:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    _RUNNERS.clear()


def demo_copy(tmp_path: Path) -> Path:
    """The demo engine under <tmp>/root/engines/_demo, its quiet times lowered."""
    root = tmp_path / "root"
    target = root / "engines" / "_demo"
    shutil.copytree(DEMO_DIR, target, ignore=shutil.ignore_patterns("__pycache__"))
    prompts = json.loads((target / "prompts_ask.json").read_text(encoding="utf-8"))
    prompts.update(settle_ms=60, unknown_ms=300)
    (target / "prompts_ask.json").write_text(json.dumps(prompts), encoding="utf-8")
    return root


def ask_params(**over) -> dict:
    spec = load_params(DEMO_DIR / "params_ask.json")
    return {**spec.defaults(), **over}


class FeedingConsole:
    """The console path with the operator's typing replaced by stdin: only a
    Popen with CREATE_NEW_CONSOLE is changed (taskkill and the rest pass
    through). With a pipe for stdin the child's stdout/stderr are no console,
    so PYTHONIOENCODING=utf-8 stands in for the console's own Unicode I/O.
    This proves the output files, not how the console window looks."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, answers: list[str]) -> None:
        self.answers = answers
        self.started: list[subprocess.Popen] = []
        self._real = subprocess.Popen
        monkeypatch.setattr(subprocess, "Popen", self)

    def __call__(self, args, *rest, **kwargs):
        if not kwargs.get("creationflags", 0) & getattr(subprocess, "CREATE_NEW_CONSOLE", 0):
            return self._real(args, *rest, **kwargs)
        kwargs["stdin"] = subprocess.PIPE
        kwargs["env"] = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        proc = self._real(args, *rest, **kwargs)
        proc.stdin.write("".join(answer + "\n" for answer in self.answers).encode("utf-8"))
        proc.stdin.close()
        self.started.append(proc)
        return proc

    def kill_leftovers(self) -> None:
        for proc in self.started:
            if proc.poll() is None:
                self._real(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).wait()


class Run:
    """The demo 'ask' through a JobRunner; operator answers by question id
    (None = the unknown question)."""

    def __init__(self, qtbot, root: Path, workspace: Path) -> None:
        self.qtbot = qtbot
        self.engine = load_manifest(root / "engines" / "_demo")
        self.runner = JobRunner(workspace)
        _RUNNERS.append(self.runner)
        self.lines: list[str] = []
        self.asked: list = []
        self.results: list = []
        self.answers: dict = {}
        self.runner.job_log.connect(self.lines.append)
        self.runner.question_asked.connect(self._on_asked)
        self.runner.job_finished.connect(lambda job, code, ok: self.results.append((job, code, ok)))

    def _on_asked(self, _job, question) -> None:
        self.asked.append(question)
        if question.id in self.answers:
            text = self.answers[question.id]
            QTimer.singleShot(0, lambda: self.runner.answer(question, text))

    def go(self, answers: dict | None = None, **params):
        self.answers = dict(answers or {})
        self.runner.submit(JobRequest(self.engine, self.engine.action("ask"), params=ask_params(**params)))
        self.qtbot.waitUntil(lambda: bool(self.results), timeout=TIMEOUT_MS)
        return self.results[-1]


def read(job, name: str) -> str:
    return (job.run_dir / name).read_text(encoding="utf-8")


# --------------------------------------------------------------------------- #
# the files
# --------------------------------------------------------------------------- #


def test_the_demo_ask_action_is_driven_by_a_valid_prompts_file() -> None:
    engine = load_manifest(DEMO_DIR)
    action = engine.action("ask")
    assert action.interactive and action.prompts == "prompts_ask.json" and action.params == "params_ask.json"
    assert [slot.key for slot in action.outputs] == ["note", "answers"]
    spec = load_prompts(engine.prompts_path(action), params=load_params(engine.params_path(action)))
    assert (spec.settle_ms, spec.unknown_ms) == (800, 3000)
    assert [(e.id, e.mode) for e in spec.entries] == [("grid", "auto"), ("mapping", "check"), ("face", "decision")]
    assert spec.entries[1].auto_if.param == "accept_mapping"
    # each question of the demo is found by its entry, the note by none
    assert [getattr(spec.match(q), "id", None) for q in (DEMO.ASK_GRID, DEMO.ASK_MAPPING, DEMO.ASK_FACE, DEMO.ASK_NOTE)] \
        == ["grid", "mapping", "face", None]


# --------------------------------------------------------------------------- #
# driven
# --------------------------------------------------------------------------- #


def test_the_demo_asks_its_four_questions_driven(qtbot, tmp_path: Path) -> None:
    run = Run(qtbot, demo_copy(tmp_path), tmp_path / "workspace")
    job, code, ok = run.go({"mapping": "n", "face": "2", None: "réponse — ok"})
    assert (code, ok) == (0, True), run.lines
    assert [(q.id, q.mode) for q in run.asked] == [("mapping", "check"), ("face", "decision"), (None, "unknown")]
    assert read(job, "note.txt") == "réponse — ok\n"
    assert read(job, "answers.txt") == "grid: \nmapping: n\nface: 2\nnote: réponse — ok\n"
    lines = run.lines
    assert "demo: café — a non-ASCII line (°, Δ)" in lines
    assert "[stderr] demo: a note on stderr - not an error" in lines
    assert [line for line in lines if "counting" in line] == ["  counting {0}/5".format(i) for i in range(1, 6)]
    assert DEMO.ASK_GRID + "   [auto, Enter]" in lines
    assert DEMO.ASK_MAPPING + "n   [operator]" in lines
    assert [r["by"] for r in map(json.loads, read(job, PROMPT_LOG_NAME).splitlines())] == [
        "auto", "operator", "operator", "operator"]
    assert any("finished OK, 2 artifact(s) registered" in line for line in lines)


def test_accept_input_proposals_answers_the_check_by_itself(qtbot, tmp_path: Path) -> None:
    run = Run(qtbot, demo_copy(tmp_path), tmp_path / "workspace")
    job, code, _ok = run.go({"face": "1", None: "x"}, accept_mapping=True)
    assert code == 0
    assert [q.id for q in run.asked] == ["face", None]
    assert "mapping: y\n" in read(job, "answers.txt")
    assert DEMO.ASK_MAPPING + "y   [auto]" in run.lines


def test_the_demo_refusal_is_the_failure_text_unchanged(qtbot, tmp_path: Path) -> None:
    run = Run(qtbot, demo_copy(tmp_path), tmp_path / "workspace")
    job, code, ok = run.go(mode="refuse")
    assert (code, ok) == (1, False) and run.asked == []
    assert job.failure_text == "demo: a note on stderr - not an error\n" + DEMO.ASK_REFUSAL + "\n"
    assert "    nothing is written and the run ends with exit code 1." in DEMO.ASK_REFUSAL
    for line in DEMO.ASK_REFUSAL.splitlines():
        assert "[stderr] " + line in run.lines
    assert "=== FAILED with exit code 1 ===" in run.lines
    assert not (job.run_dir / "note.txt").exists()


def test_the_demo_through_the_main_window(qtbot, tmp_path: Path) -> None:
    window = MainWindow(create_project("Site", tmp_path / "project"), engines_root=demo_copy(tmp_path), dev=True)
    qtbot.addWidget(window)
    finished: list = []
    window.runner.job_finished.connect(lambda *args: finished.append(args))
    engine = next(e for e in window.engines if e.id == "demo")
    combo = window.engine_panel._action_combo
    assert combo.itemText(engine.action_ids.index("ask")) == "Ask questions (interactive)  [questions]"
    window.runner.submit(JobRequest(engine, engine.action("ask"), params=ask_params()))
    view = window.question_view
    for expected_title, answer in (("Column mapping", "y"), ("Face set", "3"),
                                   ("The engine asks something this version does not know", "done")):
        qtbot.waitUntil(lambda: view.question() is not None and view.title_label.text() == expected_title,
                        timeout=TIMEOUT_MS)
        assert window.center_tabs.tabText(window.center_tabs.currentIndex()) == QUESTION_TAB
        assert window.job_panel.progress_display.waiting_text() == WAITING_PREFIX + expected_title
        view.answer_area.edit.setText(answer)
        QTest.keyClick(view.answer_area.edit, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: bool(finished), timeout=TIMEOUT_MS)
    job, code, ok = finished[0]
    assert (code, ok) == (0, True)
    assert read(job, "answers.txt") == "grid: \nmapping: y\nface: 3\nnote: done\n"
    assert QUESTION_TAB not in [window.center_tabs.tabText(i) for i in range(window.center_tabs.count())]


# --------------------------------------------------------------------------- #
# in a console window (the safety switch on) and EQUIVALENCE
# --------------------------------------------------------------------------- #


def test_with_the_switch_on_the_demo_asks_in_its_console_as_before(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings.set_run_interactive_in_console(True)
    console = FeedingConsole(monkeypatch, ["", "n", "2", "typed in the console"])
    try:
        run = Run(qtbot, demo_copy(tmp_path), tmp_path / "workspace")
        job, code, ok = run.go()
    finally:
        console.kill_leftovers()
    assert (code, ok) == (0, True) and len(console.started) == 1
    assert run.asked == [] and not job.driven
    assert any("running in its own console window" in line for line in run.lines)
    assert read(job, "answers.txt") == "grid: \nmapping: n\nface: 2\nnote: typed in the console\n"
    manifest = read_run_manifest(job.run_dir)
    assert "driven" not in manifest and "prompts" not in manifest


def test_equivalence_driven_and_console_write_the_same_files(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same answers (ASCII: the console run's stand-in stdin is the only
    channel whose encoding the test chooses) - the same output files. The
    run folders differ only by prompt_log.jsonl (the driven run's record of
    its answers); manifest.json and _DONE.json differ in content (times,
    'driven')."""
    root = demo_copy(tmp_path)
    answers = {"mapping": "y", "face": "2", None: "a short note"}
    driven = Run(qtbot, root, tmp_path / "ws_driven")
    job_d, code_d, _ok = driven.go(answers)
    assert code_d == 0 and job_d.driven

    settings.set_run_interactive_in_console(True)
    console = FeedingConsole(monkeypatch, ["", "y", "2", "a short note"])
    try:
        in_console = Run(qtbot, root, tmp_path / "ws_console")
        job_c, code_c, _ok = in_console.go()
    finally:
        console.kill_leftovers()
    assert code_c == 0 and not job_c.driven

    for name in ("note.txt", "answers.txt", "outputs.json", "params.json"):
        assert (job_d.run_dir / name).read_bytes() == (job_c.run_dir / name).read_bytes(), name
    names_d = {p.name for p in job_d.run_dir.iterdir()}
    names_c = {p.name for p in job_c.run_dir.iterdir()}
    assert names_d - names_c == {PROMPT_LOG_NAME} and names_c - names_d == set()
    assert read(job_d, "answers.txt") == "grid: \nmapping: y\nface: 2\nnote: a short note\n"
