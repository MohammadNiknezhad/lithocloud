"""Amendment A7 (session V11): the prompt panel in the real main window with
a fake engine run as a real subprocess - a non-terminal answer keeps the
panel waiting until the question comes back fresh (context, header, offered
answers, evidence refreshed), back from a confirmation, the records with
label and fields, a withdrawal while sending, the job ending while waiting,
focus after an answer, the width rule, and the evidence command stopped
when the window closes."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from PySide6.QtCore import QByteArray, QItemSelectionModel, QSettings, Qt
from PySide6.QtTest import QTest

from driven_fake import PANEL_PROMPTS, PROMPTS, defaults, write_driven_engine
from lithocloud.core import create_project, read_run_manifest
from lithocloud.ui import settings
from lithocloud.ui.evidence_area import RUNNING_TEXT
from lithocloud.ui.job_runner import PROMPT_LOG_NAME, JobRequest
from lithocloud.ui.main_window import QUESTION_TAB, MainWindow
from lithocloud.ui.prompt_panel import WAITING_TEXT

TIMEOUT_MS = 30_000


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ini = str(tmp_path / "lithocloud.ini")
    monkeypatch.setattr(settings, "_store", lambda: QSettings(ini, QSettings.Format.IniFormat))
    monkeypatch.setattr(settings, "_legacy_store", lambda: QSettings(ini + ".old", QSettings.Format.IniFormat))


def make_window(qtbot, tmp_path: Path, prompts: dict) -> MainWindow:
    root = tmp_path / "root"
    write_driven_engine(root, prompts=prompts)
    win = MainWindow(create_project("Site", tmp_path / "project"), engines_root=root)
    qtbot.addWidget(win)
    win.resize(1600, 900)
    return win


@pytest.fixture()
def window(qtbot, tmp_path: Path):
    win = make_window(qtbot, tmp_path, PANEL_PROMPTS)
    yield win
    kill_leftover(win)


def kill_leftover(win: MainWindow) -> None:
    job = win.runner.current
    pid = job.pid() if job is not None and not job.done else None
    if pid:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def submit(win: MainWindow, **params) -> None:
    engine = next(e for e in win.engines if e.id == "fake")
    win.runner.submit(JobRequest(engine, engine.action("ask"), params=defaults(**params)))


def tabs(win: MainWindow) -> list[str]:
    return [win.center_tabs.tabText(i) for i in range(win.center_tabs.count())]


def wait_question(qtbot, win: MainWindow, entry_id: str, after: int = 0):
    view = win.question_view
    qtbot.waitUntil(lambda: view.question() is not None and view.question().id == entry_id
                    and view.question().serial > after, timeout=TIMEOUT_MS)
    return view.question()


def wait_evidence(qtbot, win: MainWindow) -> None:
    """Wait until the evidence round of the question shown has ENDED - no command running AND
    its outcome handled (the 'Running the evidence command...' line replaced). command_running()
    alone is not enough: the command reports its end on the next event-loop turn
    (EvidenceCommand._finish, QTimer.singleShot 0), so for that turn it is already False while
    the round's tabs are missing (proven in the V12 follow-up; the 20 ms wait only hid it)."""
    area = win.question_view.evidence

    def ended() -> bool:
        return not area.command_running() and RUNNING_TEXT not in area.status_lines()

    try:
        qtbot.waitUntil(ended, timeout=TIMEOUT_MS)
    except qtbot.TimeoutError:
        raise AssertionError("the evidence round did not end within {0} ms (running: {1}, status: {2!r}, "
                             "tabs: {3})".format(TIMEOUT_MS, area.command_running(), area.status_lines(),
                                                 area.tab_labels())) from None


def records(job) -> list[dict]:
    path = job.run_dir / PROMPT_LOG_NAME
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def choose_and_send(panel, label: str, **texts) -> None:
    for key, text in texts.items():
        editor = panel.editor(label, key)
        if hasattr(editor, "findText"):
            editor.setCurrentIndex(editor.findText(text))
        else:
            editor.setText(text)
    panel.button(label).click()
    panel.send_button.click()


@pytest.fixture()
def finished(window: MainWindow) -> list:
    out: list = []
    window.runner.job_finished.connect(lambda *args: out.append(args))
    return out


# --------------------------------------------------------------------------- #
# the non-terminal loop
# --------------------------------------------------------------------------- #


def test_a_non_terminal_answer_waits_and_the_question_comes_back_fresh(qtbot, window: MainWindow, finished) -> None:
    closes: list = []
    original = window._close_question_tab
    window._close_question_tab = lambda: (closes.append(1), original())[1]
    submit(window, case="review_loop")
    first = wait_question(qtbot, window, "review")
    view = window.question_view
    panel = view.panel
    assert tabs(window)[-1] == QUESTION_TAB and view.header_label.text() == "K is now 3"
    assert "Undo" not in panel.offered_labels()
    wait_evidence(qtbot, window)
    assert view.evidence.tab_labels()[:2] == ["K table", "State"] and "state 1,3" in view.evidence_status.text()

    choose_and_send(panel, "Refit with N", n="4")
    # sent, non-terminal: the tab stays, the panel waits
    assert tabs(window)[-1] == QUESTION_TAB and closes == []
    assert view.question() is None and panel.is_waiting() and not panel.controls.isEnabled()
    assert not panel.waiting_label.isHidden() and panel.waiting_label.text() == WAITING_TEXT
    assert window.job_panel.progress_display.waiting_text() is None
    assert window.focusWidget() is window.center_tabs.tabBar()

    second = wait_question(qtbot, window, "review", after=first.serial)
    fresh = view.panel
    assert fresh is not panel and fresh.chosen() is None and not fresh.is_waiting()
    assert fresh.editor("Refit with N", "n").text() == ""
    assert view.header_label.text() == "K is now 4" and "Undo" in fresh.offered_labels()
    assert "fake: refit with K = 4" in view.context_view.toPlainText()
    assert second.line in view.highlighted_text()
    wait_evidence(qtbot, window)
    assert "state 2,4" in view.evidence_status.text()                    # the command ran again
    assert closes == [] and tabs(window).count(QUESTION_TAB) == 1
    job = window.runner.current
    assert records(job)[-1] == {**records(job)[-1], "id": "review", "by": "operator", "answer": "k 4",
                                "label": "Refit with N", "fields": {"n": 4}}
    window.runner.cancel_current()
    qtbot.waitUntil(lambda: bool(finished), timeout=TIMEOUT_MS)


def test_back_from_the_confirmation_returns_to_the_review(qtbot, window: MainWindow, finished) -> None:
    submit(window, case="review_loop")
    review = wait_question(qtbot, window, "review")
    choose_and_send(window.question_view.panel, "Adopt", method="kmeans", k="5")
    confirm = wait_question(qtbot, window, "confirm")
    panel = window.question_view.panel
    assert panel.offered_labels() == ("Save", "Back to the review", "Quit") and panel.layout_name == "decision"
    choose_and_send(panel, "Back to the review")
    again = wait_question(qtbot, window, "review", after=confirm.serial)
    assert again.serial > review.serial and "fake: back to the review" in window.question_view.context_view.toPlainText()
    choose_and_send(window.question_view.panel, "Accept")
    wait_question(qtbot, window, "confirm", after=again.serial)
    choose_and_send(window.question_view.panel, "Save")
    qtbot.waitUntil(lambda: bool(finished), timeout=TIMEOUT_MS)
    job, code, ok = finished[0]
    assert (code, ok) == (0, True)
    assert json.loads((job.run_dir / "answers.json").read_text(encoding="utf-8"))["k"] == 5
    assert [(r["id"], r.get("label"), r.get("fields")) for r in records(job) if r["by"] == "operator"] == [
        ("review", "Adopt", {"method": "kmeans", "k": 5}), ("confirm", "Back to the review", {}),
        ("review", "Accept", {}), ("confirm", "Save", {})]
    assert QUESTION_TAB not in tabs(window)


def test_quit_at_the_confirmation_is_a_cancel(qtbot, window: MainWindow, finished) -> None:
    submit(window, case="review_loop")
    wait_question(qtbot, window, "review")
    choose_and_send(window.question_view.panel, "Accept")
    wait_question(qtbot, window, "confirm")
    choose_and_send(window.question_view.panel, "Quit")
    qtbot.waitUntil(lambda: bool(finished), timeout=TIMEOUT_MS)
    job, code, ok = finished[0]
    assert not ok and job.engine_cancelled and QUESTION_TAB not in tabs(window)


def test_a_row_of_the_commands_table_fills_adopt(qtbot, window: MainWindow) -> None:
    submit(window, case="review_loop")
    wait_question(qtbot, window, "review")
    wait_evidence(qtbot, window)
    view = window.question_view
    widget = next(w for w in view.evidence.evidence_widgets() if w.tab.label == "K table")
    view.evidence_tabs.setCurrentWidget(widget)
    qtbot.waitUntil(lambda: widget.table_viewer() is not None and widget.table_viewer().state() == "ready",
                    timeout=TIMEOUT_MS)
    table = widget.table_viewer()
    table.view.selectionModel().select(
        table.view.model().index(1, 0),
        QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows)
    panel = view.panel
    assert panel.editor("Adopt", "method").currentText() == "kmeans" and panel.editor("Adopt", "k").text() == "4"
    assert panel.chosen() is None and records(window.runner.current) == []         # nothing was sent
    window.runner.cancel_current()


# --------------------------------------------------------------------------- #
# withdrawal, the job ending, focus
# --------------------------------------------------------------------------- #


def test_a_question_withdrawn_while_sending_closes_as_before(qtbot, window: MainWindow) -> None:
    submit(window, case="review_loop")
    wait_question(qtbot, window, "review")
    job = window.runner.current
    job._timer.stop()                                        # no poll in between
    proc = job._proc
    real_read = proc.readAllStandardOutput
    waiting = [b"fake: still thinking\r\n"]
    proc.readAllStandardOutput = lambda: QByteArray(waiting.pop() if waiting else bytes(real_read()))
    proc.waitForReadyRead = lambda *_: False
    count = len(records(job))
    choose_and_send(window.question_view.panel, "Refit with N", n="4")
    assert QUESTION_TAB not in tabs(window)                  # V10: withdrawn, the tab goes
    assert window.question_view.panel is None or not window.question_view.panel.is_waiting()
    assert len(records(job)) == count                        # nothing was sent
    window.runner.cancel_current()


def test_the_job_ending_while_waiting_removes_the_tab(qtbot, window: MainWindow, finished) -> None:
    submit(window, case="review_loop")
    wait_question(qtbot, window, "review")
    choose_and_send(window.question_view.panel, "Refit with N", n="4")
    assert window.question_view.panel.is_waiting()
    window.runner.cancel_current()
    qtbot.waitUntil(lambda: bool(finished), timeout=TIMEOUT_MS)
    assert QUESTION_TAB not in tabs(window) and window.question_view.question() is None
    assert not window.question_view.evidence.command_running() and window.question_view.evidence.tab_labels() == []


def test_typing_ahead_after_a_non_terminal_answer_never_reaches_the_form(qtbot, window: MainWindow) -> None:
    window.center_tabs.setCurrentWidget(window.engine_panel)
    before = window.engine_panel.form.values()
    submit(window, case="review_loop")
    wait_question(qtbot, window, "review")
    panel = window.question_view.panel
    panel.editor("Refit with N", "n").setText("4")
    panel.button("Refit with N").click()
    QTest.keyClick(panel.editor("Refit with N", "n"), Qt.Key.Key_Return)      # Enter sends the chosen answer
    assert panel.is_waiting()
    focused = window.focusWidget()
    assert focused is window.center_tabs.tabBar()
    QTest.keyClicks(focused, "cr 5")
    assert window.engine_panel.form.values() == before
    window.runner.cancel_current()


# --------------------------------------------------------------------------- #
# the width rule, the window closing
# --------------------------------------------------------------------------- #


def shown_window(qtbot, tmp_path: Path, prompts: dict) -> MainWindow:
    win = make_window(qtbot, tmp_path, prompts)
    win.resize(1800, 800)
    win.show()
    qtbot.waitUntil(lambda: sum(win.splitter.sizes()) > 1000, timeout=5_000)
    return win


def test_a_panel_question_gets_two_thirds_of_the_width(qtbot, tmp_path: Path) -> None:
    win = shown_window(qtbot, tmp_path, PANEL_PROMPTS)
    try:
        submit(win, case="review_loop")
        before = win.splitter.sizes()
        wait_question(qtbot, win, "review")
        tree, middle, jobs = win.splitter.sizes()
        # two thirds - unless a pane's minimum width stops it (offscreen, the
        # running job's status line makes the jobs pane wide): then it is as
        # wide as the minimums allow
        jobs_min = win.job_panel.minimumSizeHint().width()
        assert middle > before[1]
        assert abs(middle - (tree + middle + jobs) * 2 / 3) <= 30 or jobs <= jobs_min + 5
    finally:
        kill_leftover(win)


def test_a_v10_question_keeps_the_width_as_before(qtbot, tmp_path: Path) -> None:
    win = shown_window(qtbot, tmp_path, PROMPTS)
    try:
        before = win.splitter.sizes()
        submit(win, case="wait")
        wait_question(qtbot, win, "face")
        assert win.splitter.sizes() == before
    finally:
        kill_leftover(win)


def test_closing_the_window_stops_the_evidence_command(qtbot, tmp_path: Path) -> None:
    win = make_window(qtbot, tmp_path, PANEL_PROMPTS)
    submit(win, case="review_loop")
    first = wait_question(qtbot, win, "review")
    wait_evidence(qtbot, win)
    job = win.runner.current
    (job.run_dir / "evidence_mode.txt").write_text("slow", encoding="utf-8")
    choose_and_send(win.question_view.panel, "Refit with N", n="4")    # back: the command runs again, slowly
    wait_question(qtbot, win, "review", after=first.serial)
    qtbot.waitUntil(lambda: win.question_view.evidence.command_running(), timeout=TIMEOUT_MS)
    pid = int(win.question_view.evidence._command._proc.processId())
    assert pid and _running(pid)
    win.close()
    assert not win.question_view.evidence.command_running()
    qtbot.waitUntil(lambda: not _running(pid), timeout=TIMEOUT_MS)       # the process itself is gone
    assert read_run_manifest(job.run_dir).get("cancelled") is True



def _running(pid: int) -> bool:
    out = subprocess.run(["tasklist", "/FI", "PID eq {0}".format(pid), "/NH"], capture_output=True, text=True,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    return str(pid) in out


def test_a_panel_and_a_v10_question_keep_their_own_room_while_the_tab_stays(qtbot, tmp_path: Path) -> None:
    """Review V11: the kind of question changes while the Question tab stays
    current - each kind gets its own sizes back."""
    from lithocloud.core import load_prompts
    from lithocloud.core.prompt_reader import Question

    win = shown_window(qtbot, tmp_path, PANEL_PROMPTS)
    engine = next(e for e in win.engines if e.id == "fake")
    spec = load_prompts(engine.prompts_path("ask"))
    review, plain = spec.entries[1], spec.entries[0]

    class Request:
        def __init__(self) -> None:
            self.engine, self.action = engine, engine.action("ask")

        def input_paths(self) -> dict:
            return {}

    class Job:
        run_dir = tmp_path / "run"
        request = Request()

    Job.run_dir.mkdir()
    win._on_question_asked(Job(), Question(entry=review, line="Model review (K = 3): action? ", context=(), serial=1))
    panel_sizes = win.splitter.sizes()
    win._on_question_asked(Job(), Question(entry=None, line="Note: ", context=(), serial=2))
    win.splitter.setSizes([400, 700, 692])                                # dragged for the V10-style question
    qtbot.wait(10)
    v10_sizes = win.splitter.sizes()
    win._on_question_asked(Job(), Question(entry=review, line="Model review (K = 4): action? ", context=(), serial=3))
    assert win.splitter.sizes() == panel_sizes
    win._on_question_asked(Job(), Question(entry=plain, line="Proceed with the default grid? ", context=(), serial=4))
    assert win.splitter.sizes() == v10_sizes
