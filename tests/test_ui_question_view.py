"""Amendment A6 (session V10): the Question tab - the view itself for check,
decision and unknown questions, the failure box and the waiting text of the
job panel, and the whole flow through the real main window with a fake
engine run over pipes."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from PySide6.QtCore import QObject, QSettings, Qt, Signal
from PySide6.QtGui import QFontDatabase
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from driven_fake import FACE, MAPPING, NOTE, REFUSAL, defaults, write_driven_engine
from lithocloud.core import ProgressSpec, create_project, parse_prompts, read_run_manifest
from lithocloud.core.prompt_reader import UNKNOWN_TITLE, Question
from lithocloud.ui import main_window as main_window_module, settings
from lithocloud.ui.job_panel import JobPanel
from lithocloud.ui.job_runner import PROMPT_LOG_NAME, JobRequest
from lithocloud.ui.main_window import QUESTION_TAB, WAITING_PREFIX, MainWindow
from lithocloud.ui.progress_display import ProgressDisplay
from lithocloud.ui.question_view import CONTEXT_TAB, LineAnswerArea, QuestionView

TIMEOUT_MS = 30_000

SPEC = parse_prompts(
    {"schema": 1, "prompts": [
        {"id": "map", "anchor": "column mapping", "mode": "check", "title": "Column mapping",
         "help": "Check the proposed columns."},
        {"id": "face", "anchor": "Which set is the face?", "mode": "decision", "title": "Face set"},
    ]},
    source="prompts_test.json",
)
MAP_ENTRY, FACE_ENTRY = SPEC.entries


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ini = str(tmp_path / "lithocloud.ini")
    legacy = str(tmp_path / "legacy.ini")
    monkeypatch.setattr(settings, "_store", lambda: QSettings(ini, QSettings.Format.IniFormat))
    monkeypatch.setattr(settings, "_legacy_store", lambda: QSettings(legacy, QSettings.Format.IniFormat))


@pytest.fixture()
def view(qtbot) -> QuestionView:
    widget = QuestionView()
    qtbot.addWidget(widget)
    widget.resize(700, 500)
    widget.show()
    return widget


def question(entry, line: str, context=("demo: one", "demo: two"), serial: int = 1) -> Question:
    return Question(entry=entry, line=line, context=tuple(context), serial=serial)


def is_monospace(widget: QWidget) -> bool:
    """The system's fixed-pitch font (offscreen has no fonts to measure)."""
    return widget.font().family() == QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).family()


# --------------------------------------------------------------------------- #
# the view
# --------------------------------------------------------------------------- #


def test_a_check_question_shows_its_title_help_and_context(view: QuestionView) -> None:
    view.show_question(question(MAP_ENTRY, MAPPING))
    assert view.title_label.text() == "Column mapping"
    assert view.help_label.text() == "Check the proposed columns." and view.help_label.isVisibleTo(view)
    assert view.context_view.toPlainText() == "demo: one\ndemo: two\n" + MAPPING
    assert view.highlighted_text() == MAPPING                  # the question's own line
    assert view.evidence_tabs.tabText(0) == CONTEXT_TAB
    assert view.context_view.isReadOnly() and is_monospace(view.context_view)


def test_a_decision_question_without_help_hides_the_help_line(view: QuestionView) -> None:
    view.show_question(question(FACE_ENTRY, FACE, context=()))
    assert view.title_label.text() == "Face set"
    assert not view.help_label.isVisibleTo(view)
    assert view.context_view.toPlainText() == FACE and view.highlighted_text() == FACE


def test_an_unknown_question_says_so(view: QuestionView) -> None:
    view.show_question(question(None, NOTE))
    assert view.title_label.text() == UNKNOWN_TITLE == "The engine asks something this version does not know"
    assert not view.help_label.isVisibleTo(view)
    assert view.highlighted_text() == NOTE


def test_the_context_is_scrolled_to_the_end(view: QuestionView) -> None:
    lines = ["line {0}".format(i) for i in range(400)]
    view.show_question(question(FACE_ENTRY, FACE, context=lines))
    bar = view.context_view.verticalScrollBar()
    assert bar.maximum() > 0 and bar.value() == bar.maximum()


def test_enter_and_send_emit_the_answer_with_its_question(qtbot, view: QuestionView) -> None:
    asked = question(MAP_ENTRY, MAPPING)
    view.show_question(asked)
    area = view.answer_area
    assert isinstance(area, LineAnswerArea)
    with qtbot.waitSignal(view.answer_sent) as blocker:
        QTest.keyClicks(area.edit, "y")
        QTest.keyClick(area.edit, Qt.Key.Key_Return)
    assert blocker.args[0] is asked and blocker.args[1] == "y"
    with qtbot.waitSignal(view.answer_sent) as blocker:
        area.send_button.click()
    assert blocker.args[1] == "y"


def test_an_empty_answer_is_sent_as_is(qtbot, view: QuestionView) -> None:
    view.show_question(question(FACE_ENTRY, FACE))
    with qtbot.waitSignal(view.answer_sent) as blocker:
        QTest.keyClick(view.answer_area.edit, Qt.Key.Key_Return)
    assert blocker.args[1] == ""


def test_a_new_question_starts_with_an_empty_answer(view: QuestionView) -> None:
    view.show_question(question(MAP_ENTRY, MAPPING))
    view.answer_area.edit.setText("y")
    view.show_question(question(FACE_ENTRY, FACE, serial=2))
    assert view.answer_area.edit.text() == ""                   # never pre-filled


def test_a_note_of_the_studio_comes_before_the_help(view: QuestionView) -> None:
    asked = Question(entry=MAP_ENTRY, line=MAPPING, context=(), serial=4, note="Asked again.")
    view.show_question(asked)
    assert view.help_label.text() == "Asked again.\n\nCheck the proposed columns."


def test_what_was_typed_stays_for_the_same_question_coming_back(view: QuestionView) -> None:
    view.show_question(question(FACE_ENTRY, "Which set is the face?", serial=1))
    view.answer_area.edit.setText("2")
    view.clear()                                                # withdrawn: the engine went on
    view.show_question(question(FACE_ENTRY, FACE, serial=2))   # ...and asks it again
    assert view.answer_area.edit.text() == "2"
    view.answer_accepted()
    assert view.answer_area.edit.text() == ""
    view.answer_area.edit.setText("n")
    view.clear()
    view.show_question(question(MAP_ENTRY, MAPPING, serial=3))  # another question: empty
    assert view.answer_area.edit.text() == ""
    view.answer_area.edit.setText("x")
    view.discard_draft()
    assert view.answer_area.edit.text() == ""


def test_a_draft_never_reaches_a_different_question(view: QuestionView) -> None:
    view.show_question(question(None, "Name? ", serial=1))
    view.answer_area.edit.setText("Ada")
    view.clear()
    view.show_question(question(None, "Age? ", serial=2))           # another unknown question
    assert view.answer_area.edit.text() == ""
    view.show_question(question(FACE_ENTRY, "Which set is the face? [1/2] ", serial=3))
    view.answer_area.edit.setText("2")
    view.clear()
    view.show_question(question(FACE_ENTRY, "Which set is the face? [1/2/3] ", serial=4))
    assert view.answer_area.edit.text() == ""                      # same entry, another line


def test_a_long_question_line_does_not_scroll_the_context_sideways(view: QuestionView) -> None:
    lines = ["line {0}".format(i) for i in range(200)]
    view.show_question(question(FACE_ENTRY, "x" * 600 + " Which set is the face? ", context=lines))
    assert view.context_view.horizontalScrollBar().value() == 0
    bar = view.context_view.verticalScrollBar()
    assert bar.maximum() > 0 and bar.value() == bar.maximum()


def test_without_a_question_nothing_is_sent(view: QuestionView) -> None:
    sent: list = []
    view.answer_sent.connect(lambda *args: sent.append(args))
    view.answer_area.send_button.click()
    view.show_question(question(FACE_ENTRY, FACE))
    view.clear()
    view.answer_area.send_button.click()
    assert sent == [] and view.question() is None
    assert view.context_view.toPlainText() == "" and view.title_label.text() == ""


def test_cancel_run_asks_to_cancel(qtbot, view: QuestionView) -> None:
    with qtbot.waitSignal(view.cancel_requested):
        view.cancel_button.click()


class ButtonsArea(QWidget):
    """What a later session might put in place of the line edit."""

    submitted = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.resets = 0

    def reset(self) -> None:
        self.resets += 1


def test_the_answer_area_can_be_replaced(qtbot, view: QuestionView) -> None:
    old = view.answer_area
    area = ButtonsArea()
    view.set_answer_area(area)
    assert view.answer_area is area and area.parent() is view
    asked = question(FACE_ENTRY, FACE)
    view.show_question(asked)
    assert area.resets >= 1
    with qtbot.waitSignal(view.answer_sent) as blocker:
        area.submitted.emit("2")
    assert blocker.args == [asked, "2"]
    qtbot.waitUntil(lambda: not _alive(old), timeout=5_000)


def _alive(widget: QObject) -> bool:
    try:
        widget.objectName()
    except RuntimeError:
        return False
    return True


# --------------------------------------------------------------------------- #
# the job panel: the failure box and the waiting text
# --------------------------------------------------------------------------- #


def test_the_failure_box_shows_the_text_unchanged_and_monospace(qtbot) -> None:
    panel = JobPanel()
    qtbot.addWidget(panel)
    panel.show()
    assert panel.failure_text() is None and panel._failure.isHidden()
    panel.show_failure(REFUSAL + "\n", "2026-11-26_1200_fake_ask")
    assert panel.failure_text() == REFUSAL + "\n"
    assert panel._failure_label.text() == "The engine's message (unchanged) - run 2026-11-26_1200_fake_ask:"
    assert not panel._failure.isHidden() and panel._failure.isReadOnly()
    assert is_monospace(panel._failure)
    panel.job_started("next", 0)
    assert panel.failure_text() == REFUSAL + "\n"               # a queued job does not hide it
    panel.show_failure("")
    assert panel.failure_text() is None


def test_the_waiting_text_shows_without_a_progress_block(qtbot, tmp_path: Path) -> None:
    display = ProgressDisplay()
    qtbot.addWidget(display)
    assert not display.isVisibleTo(display.parentWidget() or display) or display.isHidden()
    display.set_waiting(WAITING_PREFIX + "Face set")
    assert not display.isHidden() and display.waiting_label.text() == "Waiting for your answer — Face set"
    # the waiting text alone: no empty rows of a reading around it
    assert all(label.isHidden() for label in (display.state_label, display.step_label, display.detail_label,
                                              display.elapsed_label, display.updated_label))
    assert display.waiting_text() == "Waiting for your answer — Face set"
    display.set_waiting(None)
    assert display.isHidden() and display.waiting_text() is None
    display.set_waiting("x")
    assert display.stop() == "" and display.isHidden() and display.waiting_text() is None
    # a later job with a progress block gets its rows back
    spec = ProgressSpec.from_dict({"file": "p.json", "schema": "s-1", "fields": {"state": "state"},
                                   "terminal": ["done"]})
    display.start(tmp_path, spec)
    assert not display.state_label.isHidden() and not display.elapsed_label.isHidden()
    display.stop()


# --------------------------------------------------------------------------- #
# the whole flow through the real main window
# --------------------------------------------------------------------------- #


@pytest.fixture()
def window(qtbot, tmp_path: Path):
    root = tmp_path / "root"
    write_driven_engine(root)
    project = create_project("Site", tmp_path / "project")
    win = MainWindow(project, engines_root=root)
    qtbot.addWidget(win)
    win.resize(1600, 900)
    yield win
    job = win.runner.current
    pid = job.pid() if job is not None and not job.done else None
    if pid:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def engine_of(win: MainWindow):
    return next(engine for engine in win.engines if engine.id == "fake")


def submit(win: MainWindow, action: str = "ask", **params) -> None:
    engine = engine_of(win)
    win.runner.submit(JobRequest(engine, engine.action(action), params=defaults(**params)))


def tab_titles(win: MainWindow) -> list[str]:
    return [win.center_tabs.tabText(i) for i in range(win.center_tabs.count())]


def log_text(win: MainWindow) -> str:
    return win.job_panel._log.toPlainText()


def test_the_action_list_marks_driven_and_console_actions(window: MainWindow) -> None:
    combo = window.engine_panel._action_combo
    assert window.engine_panel.current_engine().id == "fake"
    assert [combo.itemText(i) for i in range(combo.count())] == [
        "Ask (driven)  [questions]", "Plain console  [console]", "Background"]


def test_a_driven_run_through_the_main_window(qtbot, window: MainWindow, monkeypatch) -> None:
    alerts: list = []
    monkeypatch.setattr(main_window_module.QApplication, "alert", lambda *args: alerts.append(args))
    finished: list = []
    window.runner.job_finished.connect(lambda job, code, ok: finished.append((job, code, ok)))
    assert tab_titles(window) == ["Engine", "Results"]
    window.center_tabs.setCurrentWidget(window.results_view)       # the operator reads a result
    submit(window)

    # 1. the check question (the auto one before it was answered by itself)
    qtbot.waitUntil(lambda: window.question_view.question() is not None, timeout=TIMEOUT_MS)
    assert tab_titles(window) == ["Engine", "Results", QUESTION_TAB]
    assert window.center_tabs.currentWidget() is window.question_view      # shown and focused
    assert window.question_view.title_label.text() == "Column mapping"
    assert window.focusWidget() is window.question_view.answer_area.edit
    assert len(alerts) == 1 and alerts[0][0] is window
    display = window.job_panel.progress_display
    assert display.waiting_text() == WAITING_PREFIX + "Column mapping" and not display.isHidden()
    first = window.question_view.question()
    QTest.keyClicks(window.question_view.answer_area.edit, "n")
    QTest.keyClick(window.question_view.answer_area.edit, Qt.Key.Key_Return)
    # answered: at once no question waits - the bar text goes, so does the tab
    assert display.waiting_text() is None
    assert QUESTION_TAB not in tab_titles(window) or window.question_view.question() is not first

    # 2. the decision question
    qtbot.waitUntil(lambda: (window.question_view.question() or first).id == "face", timeout=TIMEOUT_MS)
    assert display.waiting_text() == WAITING_PREFIX + "Face set"
    window.question_view.answer_area.edit.setText("2")
    window.question_view.answer_area.send_button.click()

    # 3. the question no entry knows
    qtbot.waitUntil(lambda: window.question_view.question() is not None
                    and window.question_view.question().unknown, timeout=TIMEOUT_MS)
    assert window.question_view.title_label.text() == UNKNOWN_TITLE
    assert window.question_view.highlighted_text() == NOTE
    # (QTest.keyClicks crashes the process on a non-ASCII character: set it)
    window.question_view.answer_area.edit.setText("café")
    QTest.keyClick(window.question_view.answer_area.edit, Qt.Key.Key_Return)

    qtbot.waitUntil(lambda: bool(finished), timeout=TIMEOUT_MS)
    job, code, ok = finished[0]
    assert (code, ok) == (0, True)
    # no question waits: the tab went, the operator is back on Results, the bar text is gone
    assert tab_titles(window) == ["Engine", "Results"]
    assert window.center_tabs.currentWidget() is window.results_view
    assert display.waiting_text() is None and display.isHidden()
    assert window.question_view.question() is None
    text = log_text(window)
    assert MAPPING + "n   [operator]" in text and FACE + "2   [operator]" in text
    assert NOTE + "café   [operator]" in text and "[auto, Enter]" in text
    assert [r["by"] for r in map(json.loads, (job.run_dir / PROMPT_LOG_NAME).read_text(encoding="utf-8").splitlines())] \
        == ["auto", "operator", "operator", "operator"]
    assert window.job_panel.failure_text() is None
    assert len(alerts) == 3


def test_a_failed_driven_run_shows_its_message_under_the_log(qtbot, window: MainWindow) -> None:
    finished: list = []
    window.runner.job_finished.connect(lambda *args: finished.append(args))
    submit(window, case="refuse")
    submit(window, action="background", case="quiet")            # queued behind it
    qtbot.waitUntil(lambda: len(finished) == 2, timeout=TIMEOUT_MS)
    failed = finished[0][0]
    assert window.job_panel.failure_text() == REFUSAL + "\n"     # the queued run did not hide it
    assert window.job_panel._failure_label.text().endswith("- run {0}:".format(failed.run_dir.name))
    assert "[stderr] fake: refused - the run cannot start:" in log_text(window)
    assert tab_titles(window) == ["Engine", "Results"]           # no question was ever shown
    engine = engine_of(window)
    window._on_run_requested(JobRequest(engine, engine.action("ask"), params=defaults(case="quiet")))
    assert window.job_panel.failure_text() is None                # the operator moved on
    qtbot.waitUntil(lambda: len(finished) == 3, timeout=TIMEOUT_MS)


def test_cancel_run_in_the_question_tab(qtbot, window: MainWindow) -> None:
    finished: list = []
    window.runner.job_finished.connect(lambda *args: finished.append(args))
    submit(window, case="wait")
    qtbot.waitUntil(lambda: window.question_view.question() is not None, timeout=TIMEOUT_MS)
    window.question_view.cancel_button.click()
    assert tab_titles(window) == ["Engine", "Results"]            # closed at once
    qtbot.waitUntil(lambda: bool(finished), timeout=TIMEOUT_MS)
    job, _code, ok = finished[0]
    assert not ok and read_run_manifest(job.run_dir).get("cancelled") is True
    assert window.job_panel.progress_display.waiting_text() is None
    assert window.center_tabs.currentWidget() is window.engine_panel


def test_leaving_the_question_tab_keeps_the_operator_where_they_went(qtbot, window: MainWindow) -> None:
    finished: list = []
    window.runner.job_finished.connect(lambda *args: finished.append(args))
    submit(window, case="wait")
    qtbot.waitUntil(lambda: window.question_view.question() is not None, timeout=TIMEOUT_MS)
    window.center_tabs.setCurrentWidget(window.results_view)
    assert window.runner.answer(window.question_view.question(), "1")
    qtbot.waitUntil(lambda: bool(finished), timeout=TIMEOUT_MS)
    assert tab_titles(window) == ["Engine", "Results"]
    assert window.center_tabs.currentWidget() is window.results_view


def test_a_question_written_in_two_parts_keeps_the_typed_answer(qtbot, window: MainWindow) -> None:
    finished: list = []
    window.runner.job_finished.connect(lambda *args: finished.append(args))
    submit(window, case="split_prompt")
    qtbot.waitUntil(lambda: window.question_view.question() is not None, timeout=TIMEOUT_MS)
    first = window.question_view.question()
    assert first.id == "face" and first.line == "Which set is the face?"
    window.question_view.answer_area.edit.setText("3")
    (window.runner.current.run_dir / "go").write_text("", encoding="utf-8")   # the rest of the line
    qtbot.waitUntil(lambda: window.question_view.question() is not None
                    and window.question_view.question().serial > first.serial, timeout=TIMEOUT_MS)
    assert window.question_view.question().line == FACE
    assert window.question_view.answer_area.edit.text() == "3"          # still there
    QTest.keyClick(window.question_view.answer_area.edit, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: bool(finished), timeout=TIMEOUT_MS)
    assert "fake: got 3" in log_text(window)
    assert window.question_view.answer_area.edit.text() == ""


def test_a_two_line_answer_is_refused_with_a_reason(qtbot, window: MainWindow) -> None:
    finished: list = []
    window.runner.job_finished.connect(lambda *args: finished.append(args))
    submit(window, case="wait")
    qtbot.waitUntil(lambda: window.question_view.question() is not None, timeout=TIMEOUT_MS)
    window.question_view.answer_area.edit.setText("1\n2")             # a paste keeps the break
    window.question_view.answer_area.send_button.click()
    assert window.question_view.question() is not None                 # still waiting
    assert window.question_view.message_label.text().startswith("Not sent - an answer is one line")
    assert not window.question_view.message_label.isHidden()
    window.question_view.answer_area.edit.setText("1\r\n")           # a pasted cell: sent as '1'
    window.question_view.answer_area.send_button.click()
    qtbot.waitUntil(lambda: bool(finished), timeout=TIMEOUT_MS)
    assert "fake: got 1" in log_text(window)


def test_typing_ahead_after_an_answer_never_reaches_the_form(qtbot, window: MainWindow) -> None:
    """The answer field's focus goes to the tab bar, not down the focus chain
    into the Engine tab's form (review V10-UI-3)."""
    finished: list = []
    window.runner.job_finished.connect(lambda *args: finished.append(args))
    window.center_tabs.setCurrentWidget(window.engine_panel)
    before = window.engine_panel.form.values()
    submit(window)
    qtbot.waitUntil(lambda: window.question_view.question() is not None, timeout=TIMEOUT_MS)
    QTest.keyClicks(window.question_view.answer_area.edit, "n")
    QTest.keyClick(window.question_view.answer_area.edit, Qt.Key.Key_Return)
    focused = window.focusWidget()
    assert focused is window.center_tabs.tabBar()
    QTest.keyClicks(focused, "cr ")                                 # typed before the next question
    assert window.engine_panel.form.values() == before
    window.runner.cancel_current()
    qtbot.waitUntil(lambda: bool(finished), timeout=TIMEOUT_MS)


def test_a_draft_typed_in_a_run_that_ended_is_gone_in_the_next(qtbot, window: MainWindow) -> None:
    finished: list = []
    window.runner.job_finished.connect(lambda *args: finished.append(args))
    submit(window, case="wait")
    qtbot.waitUntil(lambda: window.question_view.question() is not None, timeout=TIMEOUT_MS)
    window.question_view.answer_area.edit.setText("9")             # typed, never sent
    window.runner.cancel_current()
    qtbot.waitUntil(lambda: bool(finished), timeout=TIMEOUT_MS)
    submit(window, case="wait")
    qtbot.waitUntil(lambda: window.question_view.question() is not None, timeout=TIMEOUT_MS)
    assert window.question_view.question().id == "face"
    assert window.question_view.answer_area.edit.text() == ""
    window.runner.cancel_current()
    qtbot.waitUntil(lambda: len(finished) == 2, timeout=TIMEOUT_MS)


def _running(pid: int) -> bool:
    out = subprocess.run(["tasklist", "/FI", "PID eq {0}".format(pid), "/NH"], capture_output=True, text=True,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    return str(pid) in out


def test_closing_the_window_stops_a_driven_run_and_records_it_cancelled(qtbot, window: MainWindow) -> None:
    submit(window, case="wait")
    qtbot.waitUntil(lambda: window.question_view.question() is not None, timeout=TIMEOUT_MS)
    job = window.runner.current
    pid = job.pid()
    assert pid and _running(pid)
    window.close()
    manifest = read_run_manifest(job.run_dir)
    assert manifest.get("cancelled") is True and manifest.get("exit_code") == -2
    qtbot.waitUntil(lambda: not _running(pid), timeout=TIMEOUT_MS)
    assert window.runner.current is None
