"""Amendments A6 and A7 (sessions V10, V11): the demo engine's 'ask' action,
driven and in a console window - its prompts file, its questions (auto,
check with auto_if, a check panel with a header and a proposal, a question
only a typed number can answer, the V10 decision, a review that comes back
after its non-terminal answers with evidence and row_fill, a confirmation
with back, an unknown one), its "\\r" counter, non-ASCII line, stderr line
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
from PySide6.QtCore import QItemSelectionModel, QSettings, Qt, QTimer
from PySide6.QtTest import QTest

from lithocloud.core import create_project, load_manifest, load_params, load_prompts, read_run_manifest
from lithocloud.ui import settings
from lithocloud.ui.evidence_area import RUNNING_TEXT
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
            value = self.answers[question.id]
            text = value.pop(0) if isinstance(value, list) else value
            QTimer.singleShot(0, lambda: self.runner.answer(question, text))

    def go(self, answers: dict | None = None, **params):
        self.answers = {key: list(value) if isinstance(value, list) else value for key, value in (answers or {}).items()}
        self.runner.submit(JobRequest(self.engine, self.engine.action("ask"), params=ask_params(**params)))
        self.qtbot.waitUntil(lambda: bool(self.results), timeout=TIMEOUT_MS)
        return self.results[-1]


def read(job, name: str) -> str:
    return (job.run_dir / name).read_text(encoding="utf-8")


# --------------------------------------------------------------------------- #
# the files
# --------------------------------------------------------------------------- #

#: every operator answer of the demo's whole flow, in the order asked
#: (grid is answered by itself): mapping, spacing (Enter = the proposal),
#: radius, face, the review (refit, undo, adopt) and its confirmation (back),
#: the review again (accept) and the confirmation (save), the note
CONSOLE_ANSWERS = ["", "y", "", "0.5", "2", "k 4", "u", "kmeans 3", "b", "accept", "s", "a short note"]
DRIVEN_ANSWERS = {"mapping": "y", "spacing": "", "radius": "0.5", "face": "2",
                  "review": ["k 4", "u", "kmeans 3", "accept"], "confirm": ["b", "s"], None: "a short note"}
ANSWERS_TXT = ("grid: \nmapping: y\nspacing: \nradius: 0.5\nface: 2\nreview: k 4 | u | kmeans 3 | b | accept | s\n"
               "model: kmeans 3\nnote: a short note\n")


def test_the_demo_ask_action_is_driven_by_a_valid_prompts_file() -> None:
    engine = load_manifest(DEMO_DIR)
    action = engine.action("ask")
    assert action.interactive and action.prompts == "prompts_ask.json" and action.params == "params_ask.json"
    assert [slot.key for slot in action.outputs] == ["note", "answers"]
    spec = load_prompts(engine.prompts_path(action), params=load_params(engine.params_path(action)),
                        inputs=[slot.key for slot in action.inputs])
    assert (spec.settle_ms, spec.unknown_ms) == (800, 3000)
    assert [(e.id, e.mode) for e in spec.entries] == [
        ("grid", "auto"), ("mapping", "check"), ("spacing", "check"), ("radius", "check"), ("face", "decision"),
        ("review", "decision"), ("confirm", "decision")]
    assert spec.entries[1].auto_if.param == "accept_mapping"
    # the V10-style entries keep their V10 line; the others use the panel
    assert [e.id for e in spec.entries if e.panel.has_panel] == ["spacing", "radius", "review", "confirm"]
    assert spec.entries[3].panel.free_text is False
    assert spec.entries[3].panel.layout == "decision" and spec.entries[3].mode == "check"   # layout used
    review = spec.entries[5].panel
    assert review.evidence.tables == ("model/*.csv",) and review.row_fill[0].file == "k_table.csv"
    # each question of the demo is found by its entry, the note by none
    lines = (DEMO.ASK_GRID, DEMO.ASK_MAPPING, DEMO.ASK_SPACING, DEMO.ASK_RADIUS, DEMO.ASK_FACE,
             DEMO.ASK_REVIEW.format(k=3, undo=""), DEMO.ASK_CONFIRM.format(method="ward", k=3), DEMO.ASK_NOTE)
    assert [getattr(spec.match(line), "id", None) for line in lines] == [
        "grid", "mapping", "spacing", "radius", "face", "review", "confirm", None]


# --------------------------------------------------------------------------- #
# driven
# --------------------------------------------------------------------------- #


def test_the_demo_asks_its_questions_driven(qtbot, tmp_path: Path) -> None:
    run = Run(qtbot, demo_copy(tmp_path), tmp_path / "workspace")
    answers = dict(DRIVEN_ANSWERS)
    answers["mapping"], answers[None] = "n", "réponse — ok"
    job, code, ok = run.go(answers)
    assert (code, ok) == (0, True), run.lines
    assert [(q.id, q.mode) for q in run.asked] == [
        ("mapping", "check"), ("spacing", "check"), ("radius", "check"), ("face", "decision"),
        ("review", "decision"), ("review", "decision"), ("review", "decision"), ("confirm", "decision"),
        ("review", "decision"), ("confirm", "decision"), (None, "unknown")]
    assert read(job, "note.txt") == "réponse — ok\n"
    assert read(job, "answers.txt") == ANSWERS_TXT.replace("mapping: y", "mapping: n").replace(
        "note: a short note", "note: réponse — ok")
    lines = run.lines
    assert "demo: café — a non-ASCII line (°, Δ)" in lines
    assert "[stderr] demo: a note on stderr - not an error" in lines
    assert [line for line in lines if "counting" in line] == ["  counting {0}/5".format(i) for i in range(1, 6)]
    assert DEMO.ASK_GRID + "   [auto, Enter]" in lines
    assert DEMO.ASK_MAPPING + "n   [operator]" in lines
    assert "demo: refit with K = 4" in lines and "demo: back to the review" in lines
    assert any("finished OK, 2 artifact(s) registered" in line for line in lines)
    assert (job.run_dir / "_evidence" / "review" / "evidence.json").is_file() is False   # (no window: no panel)


def test_accept_input_proposals_answers_the_check_by_itself(qtbot, tmp_path: Path) -> None:
    run = Run(qtbot, demo_copy(tmp_path), tmp_path / "workspace")
    answers = {key: value for key, value in DRIVEN_ANSWERS.items() if key != "mapping"}
    job, code, _ok = run.go(answers, accept_mapping=True)
    assert code == 0
    assert "mapping" not in [q.id for q in run.asked]
    assert "mapping: y\n" in read(job, "answers.txt")
    assert DEMO.ASK_MAPPING + "y   [auto]" in run.lines


def test_a_bad_radius_crashes_the_engine_when_sent_past_the_panel(qtbot, tmp_path: Path) -> None:
    """Why the radius question has typed fields only: sent as text, past the
    panel, 'abc' ends the run with a traceback."""
    run = Run(qtbot, demo_copy(tmp_path), tmp_path / "workspace")
    job, code, ok = run.go({"mapping": "y", "spacing": "", "radius": "abc"})
    assert (code, ok) == (1, False)
    assert "ValueError: could not convert string to float: 'abc'" in job.failure_text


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


def wait_title(qtbot, window: MainWindow, title: str, after: int = 0):
    view = window.question_view
    qtbot.waitUntil(lambda: view.question() is not None and view.title_label.text() == title
                    and view.question().serial > after, timeout=TIMEOUT_MS)
    assert window.center_tabs.tabText(window.center_tabs.currentIndex()) == QUESTION_TAB
    assert window.job_panel.progress_display.waiting_text() == WAITING_PREFIX + title
    return view.question()


def wait_evidence_round(qtbot, window: MainWindow, tab: str) -> None:
    """Wait until the evidence round of the question shown has ENDED - no command running
    AND its outcome handled - and its command tab *tab* is there. command_running() alone is
    not enough: the evidence command reports its end on the next event-loop turn
    (EvidenceCommand._finish, QTimer.singleShot 0), so for that turn it is already False while
    the 'Running the evidence command...' line and the missing tabs still describe the round
    in progress (proven in the V12 follow-up: the flaky StopIteration). A question's show
    removes the previous round's command tabs, so *tab* is this round's."""
    area = window.question_view.evidence

    def ended() -> bool:
        return not area.command_running() and RUNNING_TEXT not in area.status_lines() and tab in area.tab_labels()

    try:
        qtbot.waitUntil(ended, timeout=TIMEOUT_MS)
    except qtbot.TimeoutError:
        raise AssertionError("the evidence round did not end with its {0!r} tab within {1} ms (running: {2}, "
                             "status: {3!r}, tabs: {4})".format(tab, TIMEOUT_MS, area.command_running(),
                                                                area.status_lines(), area.tab_labels())) from None


def send(panel, label: str, **texts) -> None:
    for key, text in texts.items():
        editor = panel.editor(label, key)
        if hasattr(editor, "findText"):
            editor.setCurrentIndex(editor.findText(text))
        else:
            editor.setText(text)
    panel.button(label).click()
    panel.send_button.click()


def test_the_demo_through_the_main_window(qtbot, tmp_path: Path) -> None:
    window = MainWindow(create_project("Site", tmp_path / "project"), engines_root=demo_copy(tmp_path), dev=True)
    qtbot.addWidget(window)
    window.resize(1700, 950)
    finished: list = []
    window.runner.job_finished.connect(lambda *args: finished.append(args))
    engine = next(e for e in window.engines if e.id == "demo")
    combo = window.engine_panel._action_combo
    assert combo.itemText(engine.action_ids.index("ask")) == "Ask questions (interactive)  [questions]"
    window.runner.submit(JobRequest(engine, engine.action("ask"), params=ask_params()))
    view = window.question_view

    wait_title(qtbot, window, "Column mapping")                        # a V10-style check: the line
    assert view.panel is None
    view.answer_area.edit.setText("y")
    QTest.keyClick(view.answer_area.edit, Qt.Key.Key_Return)

    wait_title(qtbot, window, "Spacing")                               # check: Enter sends the proposal
    assert view.header_label.text() == "Set 2: the engine proposes 0.25 m"
    QTest.keyClick(view.panel.button("Use the proposal"), Qt.Key.Key_Return)

    wait_title(qtbot, window, "Point radius")                          # only a typed number can be sent
    panel = view.panel
    assert panel.other_toggle is None
    for bad in ("abc", "0", "-1", "101"):
        panel.editor("Use this radius", "r").setText(bad)
        assert not panel.button("Use this radius").isEnabled(), bad
    send(panel, "Use this radius", r="0.5")

    wait_title(qtbot, window, "Face set")                              # a V10-style decision: the line
    view.answer_area.edit.setText("2")
    QTest.keyClick(view.answer_area.edit, Qt.Key.Key_Return)

    first = wait_title(qtbot, window, "Model review")
    assert view.header_label.text() == "The model shown has K = 3" and "Undo" not in view.panel.offered_labels()
    wait_evidence_round(qtbot, window, "K table")
    assert view.evidence.tab_labels() == ["Model figures", "K table", "model/summary.csv"]
    send(view.panel, "Refit with N", n="4")                            # non-terminal: the panel waits
    assert view.panel.is_waiting() and QUESTION_TAB in [window.center_tabs.tabText(i) for i in range(3)]
    second = wait_title(qtbot, window, "Model review", after=first.serial)
    assert view.header_label.text() == "The model shown has K = 4" and "Undo" in view.panel.offered_labels()
    send(view.panel, "Undo")
    third = wait_title(qtbot, window, "Model review", after=second.serial)
    wait_evidence_round(qtbot, window, "K table")
    widget = next(w for w in view.evidence.evidence_widgets() if w.tab.label == "K table")
    view.evidence_tabs.setCurrentWidget(widget)
    qtbot.waitUntil(lambda: widget.table_viewer() is not None and widget.table_viewer().state() == "ready",
                    timeout=TIMEOUT_MS)
    table = widget.table_viewer()
    table.view.selectionModel().select(
        table.view.model().index(1, 0),
        QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows)
    panel = view.panel
    assert panel.editor("Adopt", "method").currentText() == "kmeans" and panel.editor("Adopt", "k").text() == "3"
    assert panel.chosen() is None
    panel.button("Adopt").click()
    panel.send_button.click()

    confirm = wait_title(qtbot, window, "Save the model")
    send(view.panel, "Back to the review")
    again = wait_title(qtbot, window, "Model review", after=confirm.serial)
    assert again.serial > third.serial
    send(view.panel, "Accept the model shown")
    wait_title(qtbot, window, "Save the model", after=again.serial)
    send(view.panel, "Save")

    wait_title(qtbot, window, "The engine asks something this version does not know")
    view.answer_area.edit.setText("done")
    QTest.keyClick(view.answer_area.edit, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: bool(finished), timeout=TIMEOUT_MS)
    job, code, ok = finished[0]
    assert (code, ok) == (0, True)
    assert read(job, "answers.txt") == ANSWERS_TXT.replace("note: a short note", "note: done")
    assert QUESTION_TAB not in [window.center_tabs.tabText(i) for i in range(window.center_tabs.count())]
    records = [json.loads(line) for line in read(job, PROMPT_LOG_NAME).splitlines()]
    assert [(r["id"], r.get("label")) for r in records if r["id"] in ("review", "confirm")] == [
        ("review", "Refit with N"), ("review", "Undo"), ("review", "Adopt"), ("confirm", "Back to the review"),
        ("review", "Accept the model shown"), ("confirm", "Save")]
    assert next(r for r in records if r.get("label") == "Adopt")["fields"] == {"method": "kmeans", "k": 3}


# --------------------------------------------------------------------------- #
# in a console window (the safety switch on) and EQUIVALENCE
# --------------------------------------------------------------------------- #


def test_with_the_switch_on_the_demo_asks_in_its_console_as_before(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings.set_run_interactive_in_console(True)
    console = FeedingConsole(monkeypatch, CONSOLE_ANSWERS[:-1] + ["typed in the console"])
    try:
        run = Run(qtbot, demo_copy(tmp_path), tmp_path / "workspace")
        job, code, ok = run.go()
    finally:
        console.kill_leftovers()
    assert (code, ok) == (0, True) and len(console.started) == 1
    assert run.asked == [] and not job.driven
    assert any("running in its own console window" in line for line in run.lines)
    assert read(job, "answers.txt") == ANSWERS_TXT.replace("note: a short note", "note: typed in the console")
    manifest = read_run_manifest(job.run_dir)
    assert "driven" not in manifest and "prompts" not in manifest
    assert not (job.run_dir / "_evidence").exists()


def test_equivalence_driven_and_console_write_the_same_files(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same answers (ASCII: the console run's stand-in stdin is the only
    channel whose encoding the test chooses) - the same output files, the
    model's figures and tables included. The run folders hold the same files
    apart from what the driven run adds: prompt_log.jsonl (its record of the
    answers) and, when a panel showed the review, _evidence/ (the evidence
    command's own folder); manifest.json and _DONE.json differ in their times
    and the driven run's 'driven' / 'prompts'."""
    root = demo_copy(tmp_path)
    driven = Run(qtbot, root, tmp_path / "ws_driven")
    job_d, code_d, _ok = driven.go(DRIVEN_ANSWERS)
    assert code_d == 0 and job_d.driven

    settings.set_run_interactive_in_console(True)
    console = FeedingConsole(monkeypatch, CONSOLE_ANSWERS)
    try:
        in_console = Run(qtbot, root, tmp_path / "ws_console")
        job_c, code_c, _ok = in_console.go()
    finally:
        console.kill_leftovers()
    assert code_c == 0 and not job_c.driven

    for name in ("note.txt", "answers.txt", "outputs.json", "params.json", "model/criteria.png",
                 "model/stereonet.png", "model/summary.csv", "model/state.json"):
        assert (job_d.run_dir / name).read_bytes() == (job_c.run_dir / name).read_bytes(), name
    names_d = {p.relative_to(job_d.run_dir).as_posix() for p in job_d.run_dir.rglob("*")}
    names_c = {p.relative_to(job_c.run_dir).as_posix() for p in job_c.run_dir.rglob("*")}
    extra = {name for name in names_d - names_c if not name.startswith("_evidence")}
    assert extra == {PROMPT_LOG_NAME} and names_c - names_d == set()
    assert read(job_d, "answers.txt") == ANSWERS_TXT
