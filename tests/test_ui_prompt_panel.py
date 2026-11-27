"""Amendment A7 (session V11): the answer panel - typed fields validated as
the operator types, "Will send" and Send, the check layout's default answer
and Enter, the decision layout that pre-selects nothing, "Other answer...",
the waiting state, a row's values filled in; and the Question tab choosing
the panel or the V10 line per question."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit, QPushButton

from lithocloud.core import parse_prompts
from lithocloud.core.prompt_reader import Question
from lithocloud.ui import settings
from lithocloud.ui.prompt_panel import (
    INVALID_PROPERTY,
    OTHER_ANSWER,
    WAITING_TEXT,
    WILL_SEND,
    AnswerPanel,
    button_text,
)
from lithocloud.ui.question_view import LineAnswerArea, QuestionView

REVIEW_LINE = "Model review (K = 3): action? [k N = refit / m i,j = merge / u = undo / <method> N = adopt / accept]: "
NO_UNDO_LINE = "Model review (K = 3): action? [k N = refit / m i,j = merge / <method> N = adopt / accept]: "
SPACING_LINE = "Set 2: use the proposed spacing 0.25 m? [Enter = yes / or a value in m]: "

SPEC = parse_prompts(
    {"schema": 1, "prompts": [
        {"id": "spacing", "anchor": "proposed spacing", "mode": "check", "title": "Spacing",
         "header": "Set {set}: the engine proposes {value} m",
         "header_regex": r"Set (?P<set>\d+): use the proposed spacing (?P<value>[0-9.]+) m",
         "answers": [
             {"label": "Use the proposal", "template": "", "terminal": True, "proposal": True},
             {"label": "Another value", "template": "{spacing}", "terminal": True,
              "fields": [{"key": "spacing", "label": "Spacing (m)", "type": "float", "min": 0.01, "max": 10}]}]},
        {"id": "review", "anchor": "Model review", "mode": "decision", "title": "Model review",
         "answers": [
             {"label": "Refit with N", "template": "k {n}", "terminal": False,
              "fields": [{"key": "n", "label": "N", "type": "int", "min": 2, "max": 9}]},
             {"label": "Merge sets", "template": "m {sets}", "terminal": False,
              "fields": [{"key": "sets", "label": "Sets", "type": "int_list", "min": 1, "min_items": 2}]},
             {"label": "Undo", "template": "u", "terminal": False, "enabled_when": "u = undo"},
             {"label": "Adopt", "template": "{method} {k}", "terminal": True,
              "fields": [{"key": "method", "label": "Method", "type": "choice", "choices": ["ward", "kmeans"]},
                         {"key": "k", "label": "K", "type": "int", "min": 2, "max": 9}]},
             {"label": "Accept", "template": "accept", "terminal": True, "proposal": True},
             {"label": "Note", "template": "note {text}", "terminal": False,
              "fields": [{"key": "text", "label": "Text", "type": "text"}]}]},
        {"id": "face", "anchor": "Which set is the face?", "mode": "decision", "title": "Face set"},
    ]},
    source="prompts_test.json",
)
SPACING, REVIEW, FACE = SPEC.entries


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    ini = str(tmp_path / "lithocloud.ini")
    monkeypatch.setattr(settings, "_store", lambda: QSettings(ini, QSettings.Format.IniFormat))
    monkeypatch.setattr(settings, "_legacy_store", lambda: QSettings(ini + ".old", QSettings.Format.IniFormat))


def make(qtbot, entry, line: str) -> AnswerPanel:
    panel = AnswerPanel(entry.panel, line)
    qtbot.addWidget(panel)
    panel.resize(900, 400)
    panel.show()
    return panel


@pytest.fixture()
def sent(qtbot):
    return []


def collect(panel: AnswerPanel) -> list[str]:
    out: list[str] = []
    panel.submitted.connect(out.append)
    return out


def edit(panel: AnswerPanel, label: str, key: str, text: str) -> None:
    editor = panel.editor(label, key)
    if isinstance(editor, QComboBox):
        editor.setCurrentIndex(editor.findText(text))
    else:
        editor.clear()
        QTest.keyClicks(editor, text)             # ASCII only: keyClicks crashes on other text


def enter(widget) -> None:
    QTest.keyClick(widget, Qt.Key.Key_Return)


# --------------------------------------------------------------------------- #
# the rows
# --------------------------------------------------------------------------- #


def test_one_row_per_offered_answer_and_enabled_when(qtbot) -> None:
    panel = make(qtbot, REVIEW, REVIEW_LINE)
    assert panel.offered_labels() == ("Refit with N", "Merge sets", "Undo", "Adopt", "Accept", "Note")
    other = make(qtbot, REVIEW, NO_UNDO_LINE)
    assert "Undo" not in other.offered_labels()
    # A15 (spec 2.2): the tag "proposed" replaces the text "(proposal)"
    assert panel.button("Accept").text() == "Accept" and panel.tags("Accept") == ("proposed",)


def test_fields_start_empty_and_buttons_with_fields_disabled(qtbot) -> None:
    panel = make(qtbot, REVIEW, REVIEW_LINE)
    method = panel.editor("Adopt", "method")
    assert isinstance(method, QComboBox) and method.currentIndex() == -1 and method.currentText() == ""
    assert all(isinstance(panel.editor(label, key), QLineEdit) and panel.editor(label, key).text() == ""
               for label, key in (("Refit with N", "n"), ("Merge sets", "sets"), ("Adopt", "k"), ("Note", "text")))
    assert not panel.button("Refit with N").isEnabled() and not panel.button("Adopt").isEnabled()
    assert panel.button("Undo").isEnabled() and panel.button("Accept").isEnabled()     # no fields
    assert panel.chosen() is None and panel.will_send_text() == "" and not panel.send_button.isEnabled()


@pytest.mark.parametrize(
    "label, key, bad, good",
    [("Refit with N", "n", "1", "4"), ("Refit with N", "n", "4.5", "9"),
     ("Merge sets", "sets", "1", "1,2"), ("Merge sets", "sets", "1,,2", "2, 3"),
     ("Note", "text", "   ", "a note")],
)
def test_a_field_is_validated_as_typed(qtbot, label, key, bad, good) -> None:
    panel = make(qtbot, REVIEW, REVIEW_LINE)
    editor = panel.editor(label, key)
    edit(panel, label, key, bad)
    assert editor.property(INVALID_PROPERTY) is True and editor.toolTip()
    assert not panel.button(label).isEnabled()
    edit(panel, label, key, good)
    assert editor.property(INVALID_PROPERTY) is False and editor.toolTip() == ""
    assert panel.button(label).isEnabled()


def test_float_and_choice_fields(qtbot) -> None:
    check = make(qtbot, SPACING, SPACING_LINE)
    edit(check, "Another value", "spacing", "2,5")                      # a decimal comma is not a number
    assert check.editor("Another value", "spacing").property(INVALID_PROPERTY) is True
    edit(check, "Another value", "spacing", "0.5")
    assert check.button("Another value").isEnabled()
    panel = make(qtbot, REVIEW, REVIEW_LINE)
    edit(panel, "Adopt", "k", "3")
    assert not panel.button("Adopt").isEnabled()                         # the method is still empty
    edit(panel, "Adopt", "method", "kmeans")
    assert panel.button("Adopt").isEnabled()


# --------------------------------------------------------------------------- #
# Will send and Send
# --------------------------------------------------------------------------- #


def test_a_button_chooses_and_send_sends(qtbot) -> None:
    panel = make(qtbot, REVIEW, REVIEW_LINE)
    out = collect(panel)
    edit(panel, "Refit with N", "n", "4")
    panel.button("Refit with N").click()
    assert out == [] and panel.chosen() == "Refit with N"               # nothing sent yet
    assert panel.will_send_text() == WILL_SEND + "k 4" and panel.send_button.isEnabled()
    edit(panel, "Refit with N", "n", "5")                                 # the preview follows
    assert panel.will_send_text() == WILL_SEND + "k 5"
    edit(panel, "Refit with N", "n", "50")
    assert panel.will_send_text() == WILL_SEND + "(a field is not valid)" and not panel.send_button.isEnabled()
    edit(panel, "Refit with N", "n", "6")
    panel.send_button.click()
    assert out == ["k 6"]
    assert panel.answer_info() == {"label": "Refit with N", "fields": {"n": 6}, "terminal": False}


def test_list_and_choice_answers_render_and_record_typed_values(qtbot) -> None:
    panel = make(qtbot, REVIEW, REVIEW_LINE)
    out = collect(panel)
    edit(panel, "Merge sets", "sets", " 1 , 3 ")
    panel.button("Merge sets").click()
    panel.send_button.click()
    edit(panel, "Adopt", "method", "ward")
    edit(panel, "Adopt", "k", "4")
    panel.button("Adopt").click()
    assert panel.will_send_text() == WILL_SEND + "ward 4"
    panel.send_button.click()
    assert out == ["m 1,3", "ward 4"]
    assert panel.answer_info() == {"label": "Adopt", "fields": {"method": "ward", "k": 4}, "terminal": True}


def test_an_empty_template_shows_enter(qtbot) -> None:
    panel = make(qtbot, SPACING, SPACING_LINE)
    out = collect(panel)
    panel.button("Use the proposal").click()
    assert panel.will_send_text() == WILL_SEND + "(Enter)"
    panel.send_button.click()
    assert out == [""]


def test_a_disabled_button_chooses_nothing(qtbot) -> None:
    panel = make(qtbot, REVIEW, REVIEW_LINE)
    panel.button("Adopt").click()                     # disabled: no effect
    assert panel.chosen() is None


# --------------------------------------------------------------------------- #
# Enter: the check default, the decision layout
# --------------------------------------------------------------------------- #


def test_check_layout_enter_sends_the_proposal_once(qtbot) -> None:
    panel = make(qtbot, SPACING, SPACING_LINE)
    out = collect(panel)
    proposal = panel.button("Use the proposal")
    assert proposal.font().bold() and not any(b.isDefault() or b.autoDefault()
                                              for b in panel.findChildren(QPushButton))
    panel.focus()
    assert QApplication.focusWidget() is proposal or panel.focusWidget() is proposal
    enter(proposal)                                      # the focused proposal button
    assert out == [""]                                   # exactly one send
    assert panel.answer_info() == {"label": "Use the proposal", "fields": {}, "terminal": True}
    enter(panel)                                         # the panel itself: the proposal again
    assert out == ["", ""]


def test_check_layout_enter_in_another_answers_field_does_not_send_the_proposal(qtbot) -> None:
    panel = make(qtbot, SPACING, SPACING_LINE)
    out = collect(panel)
    edit(panel, "Another value", "spacing", "0.5")
    enter(panel.editor("Another value", "spacing"))
    assert out == []
    panel.button("Another value").click()
    enter(panel.editor("Another value", "spacing"))                     # chosen now: Enter sends it
    assert out == ["0.5"]


def test_decision_layout_has_no_default_and_enter_does_nothing_until_chosen(qtbot) -> None:
    panel = make(qtbot, REVIEW, REVIEW_LINE)
    out = collect(panel)
    assert not any(button.isDefault() or button.autoDefault() or button.isChecked()
                   for button in panel.findChildren(QPushButton))
    panel.focus()
    assert panel.hasFocus() or QApplication.focusWidget() in (None, panel)
    enter(panel)
    enter(panel.editor("Adopt", "method"))                               # a list: no popup, nothing sent
    enter(panel.button("Accept"))                                        # Enter on a button presses nothing
    edit(panel, "Refit with N", "n", "4")
    enter(panel.editor("Refit with N", "n"))
    assert out == [] and panel.chosen() is None
    panel.button("Accept").click()
    enter(panel)
    assert out == ["accept"]


def test_reset_clears_every_field_and_the_choice(qtbot) -> None:
    panel = make(qtbot, REVIEW, REVIEW_LINE)
    edit(panel, "Adopt", "method", "ward")
    edit(panel, "Adopt", "k", "4")
    panel.button("Adopt").click()
    panel.reset()
    assert panel.chosen() is None and panel.editor("Adopt", "method").currentIndex() == -1
    assert panel.editor("Adopt", "k").text() == "" and panel.will_send_text() == ""


# --------------------------------------------------------------------------- #
# Other answer..., waiting, a row's values
# --------------------------------------------------------------------------- #


def test_other_answer_is_collapsed_and_chosen_before_it_is_sent(qtbot) -> None:
    panel = make(qtbot, REVIEW, REVIEW_LINE)
    out = collect(panel)
    assert panel.other_toggle.text() == OTHER_ANSWER and panel.other_box.isHidden()
    panel.other_toggle.click()
    assert not panel.other_box.isHidden() and "not checked" in panel.other_note.text()
    enter(panel.other_edit)                                              # empty line, decision layout
    assert out == [] and panel.chosen() == OTHER_ANSWER
    assert panel.will_send_text() == WILL_SEND + "(Enter)"
    panel.other_edit.setText("z 9")
    assert panel.will_send_text() == WILL_SEND + "z 9"
    enter(panel.other_edit)                                              # chosen: now it is sent
    assert out == ["z 9"] and panel.answer_info() is None
    panel.other_toggle.click()
    assert panel.other_box.isHidden() and panel.chosen() is None


def test_a_two_line_free_answer_is_never_sent_and_never_sends_the_proposal(qtbot) -> None:
    panel = make(qtbot, SPACING, SPACING_LINE)                           # check layout
    out = collect(panel)
    panel.other_toggle.click()
    panel.other_edit.setText("1\n2")                                     # a paste keeps the break
    enter(panel.other_edit)
    assert panel.will_send_text() == WILL_SEND + "(one line only)" and not panel.send_button.isEnabled()
    enter(panel.other_edit)
    panel.send_button.click()
    assert out == []                                                     # neither the text nor the proposal


def test_free_text_false_has_no_free_line(qtbot) -> None:
    entry = parse_prompts({"schema": 1, "prompts": [
        {"id": "radius", "anchor": "Radius", "mode": "check", "free_text": False,
         "answers": [{"label": "Radius", "template": "{r}", "terminal": True,
                      "fields": [{"key": "r", "label": "r (m)", "type": "float", "min": 0, "min_exclusive": True}]}]},
    ]}, source="p.json").entries[0]
    panel = make(qtbot, entry, "Radius in m: ")
    out = collect(panel)
    assert panel.other_toggle is None and panel.other_edit is None
    for bad in ("abc", "0", "-1", ""):
        edit(panel, "Radius", "r", bad)
        assert not panel.button("Radius").isEnabled(), bad
    enter(panel)
    assert out == []


def test_waiting_disables_everything(qtbot) -> None:
    panel = make(qtbot, REVIEW, REVIEW_LINE)
    out = collect(panel)
    panel.button("Accept").click()
    panel.set_waiting(True)
    assert panel.is_waiting() and not panel.waiting_label.isHidden()
    assert panel.waiting_label.text() == WAITING_TEXT
    assert not panel.controls.isEnabled() and not panel.send_button.isEnabled()
    assert not panel.button("Undo").isEnabledTo(panel) or not panel.controls.isEnabled()
    panel.send_button.click()
    enter(panel)
    assert out == []


def test_fill_puts_a_rows_values_in_and_never_chooses_or_sends(qtbot) -> None:
    panel = make(qtbot, REVIEW, REVIEW_LINE)
    out = collect(panel)
    assert panel.fill("Adopt", {"method": "kmeans", "k": "5"}) == []
    assert panel.editor("Adopt", "method").currentText() == "kmeans" and panel.editor("Adopt", "k").text() == "5"
    assert panel.button("Adopt").isEnabled() and panel.chosen() is None and out == []
    assert panel.fill("Adopt", {"method": "dbscan", "k": "1"}) == ["'dbscan' is not one of the choices of Method"]
    assert panel.editor("Adopt", "k").property(INVALID_PROPERTY) is True and not panel.button("Adopt").isEnabled()
    assert panel.fill("Undo", {}) == [] and panel.fill("Gone", {}) == ["the answer 'Gone' is not offered for this question"]


# --------------------------------------------------------------------------- #
# the Question tab picks the panel or the V10 line
# --------------------------------------------------------------------------- #


@pytest.fixture()
def view(qtbot) -> QuestionView:
    widget = QuestionView()
    qtbot.addWidget(widget)
    widget.resize(900, 600)
    widget.show()
    return widget


def q(entry, line: str, serial: int) -> Question:
    return Question(entry=entry, line=line, context=("engine: line",), serial=serial)


def test_the_question_tab_uses_the_panel_for_an_entry_with_answers(view: QuestionView) -> None:
    line_area = view.answer_area
    view.show_question(q(SPACING, SPACING_LINE, 1))
    assert isinstance(view.panel, AnswerPanel) and view.panel.layout_name == "check"
    assert view.answer_area is line_area and line_area.isHidden()        # the V10 area kept, hidden
    assert view.header_label.text() == "Set 2: the engine proposes 0.25 m" and not view.header_label.isHidden()
    view.show_question(q(FACE, "Which set is the face? [1/2/3] ", 2))
    assert view.panel is None and view.answer_area is line_area and not line_area.isHidden()
    assert isinstance(line_area, LineAnswerArea) and view.header_label.isHidden()
    view.show_question(q(None, "Type a note: ", 3))
    assert view.panel is None and view.answer_area is line_area
    view.show_question(q(REVIEW, REVIEW_LINE, 4))
    assert view.panel.layout_name == "decision" and view.panel.offered_labels()[2] == "Undo"
    view.show_question(q(REVIEW, NO_UNDO_LINE, 5))                       # enabled_when follows the line
    assert "Undo" not in view.panel.offered_labels()


def test_a_header_whose_regex_does_not_match_is_not_shown(view: QuestionView) -> None:
    view.show_question(q(SPACING, "Use the proposed spacing? [Enter = yes]: ", 1))
    assert view.header_label.isHidden() and view.header_label.text() == ""


def test_the_panel_answer_reaches_answer_sent_and_answer_info(qtbot, view: QuestionView) -> None:
    asked = q(SPACING, SPACING_LINE, 1)
    view.show_question(asked)
    panel = view.panel
    panel.button("Use the proposal").click()
    with qtbot.waitSignal(view.answer_sent) as blocker:
        panel.send_button.click()
    assert blocker.args == [asked, ""]
    assert view.answer_info() == {"label": "Use the proposal", "fields": {}, "terminal": True}


def test_a_new_question_of_the_same_entry_gets_a_fresh_panel(view: QuestionView) -> None:
    view.show_question(q(REVIEW, REVIEW_LINE, 1))
    first = view.panel
    edit(first, "Refit with N", "n", "4")
    first.button("Refit with N").click()
    view.show_waiting_for_engine()               # sent (non-terminal): the next one starts empty
    view.show_question(q(REVIEW, REVIEW_LINE, 2))
    second = view.panel
    assert second is not first and second.chosen() is None and not second.is_waiting()
    assert second.editor("Refit with N", "n").text() == ""


def test_the_same_question_coming_back_keeps_its_panel(view: QuestionView) -> None:
    view.show_question(q(REVIEW, "Model review (K = 3): action?", 1))
    first = view.panel
    edit(first, "Refit with N", "n", "4")
    first.button("Refit with N").click()
    view.clear()                                 # withdrawn: the engine wrote the rest of the line
    view.show_question(q(REVIEW, "Model review (K = 3): action? [k N = refit]", 2))
    assert view.panel is first and first.editor("Refit with N", "n").text() == "4"
    assert first.chosen() == "Refit with N"


def test_waiting_for_the_engine_blocks_sending(qtbot, view: QuestionView) -> None:
    view.show_question(q(REVIEW, REVIEW_LINE, 1))
    sent: list = []
    view.answer_sent.connect(lambda *args: sent.append(args))
    view.show_waiting_for_engine()
    assert view.question() is None and view.panel.is_waiting()
    view.panel.other_edit.setText("x")
    assert view.panel.press_enter(view.panel.other_edit) is False
    view.panel.send_button.click()
    assert sent == []


def test_a_row_fill_reaches_the_panel_through_the_view(view: QuestionView) -> None:
    view.show_question(q(REVIEW, REVIEW_LINE, 1))
    assert view.fill_from_row("Adopt", {"method": "ward", "k": "3"}) == []
    assert view.panel.editor("Adopt", "k").text() == "3" and view.panel.chosen() is None
    view.show_question(q(FACE, "Which set is the face? ", 2))
    assert view.fill_from_row("Adopt", {}) == ["no answer panel is shown"]


# --------------------------------------------------------------------------- #
# Qt details: lists, labels, marks
# --------------------------------------------------------------------------- #


def test_a_passing_mouse_wheel_never_picks_a_choice(qtbot) -> None:
    panel = make(qtbot, REVIEW, REVIEW_LINE)
    combo = panel.editor("Adopt", "method")
    assert not combo.hasFocus()
    event = QWheelEvent(QPointF(5, 5), QPointF(combo.mapToGlobal(QPoint(5, 5))), QPoint(0, 0), QPoint(0, -120),
                        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(combo, event)
    assert combo.currentIndex() == -1 and not panel.button("Adopt").isEnabled()


def test_author_texts_are_shown_as_written(qtbot) -> None:
    assert button_text("Save & quit") == "Save && quit"
    entry = parse_prompts({"schema": 1, "prompts": [
        {"id": "c", "anchor": "confirm", "mode": "decision",
         "answers": [{"label": "Save & quit", "template": "s", "terminal": True},
                     {"label": "Note", "template": "note {text}", "terminal": True,
                      "fields": [{"key": "text", "label": "Text <b>", "type": "text"}]}]}]}, source="p.json").entries[0]
    panel = make(qtbot, entry, "confirm? ")
    assert panel.button("Save & quit").text() == "Save && quit"       # shown "Save & quit", no Alt shortcut
    edit(panel, "Note", "text", "a<b>c")
    panel.button("Note").click()
    assert panel.will_send.textFormat() == Qt.TextFormat.PlainText
    assert panel.will_send_text() == WILL_SEND + "note a<b>c"
    assert panel.row("Note").labels["text"].textFormat() == Qt.TextFormat.PlainText


def test_an_invalid_field_is_marked_without_a_stylesheet(qtbot) -> None:
    panel = make(qtbot, REVIEW, REVIEW_LINE)
    editor = panel.editor("Refit with N", "n")
    base = editor.palette().color(editor.backgroundRole())
    edit(panel, "Refit with N", "n", "x")
    assert editor.property(INVALID_PROPERTY) is True and editor.styleSheet() == ""
    assert editor.palette().color(editor.backgroundRole()) != base
    edit(panel, "Refit with N", "n", "3")
    assert editor.palette().color(editor.backgroundRole()) == base


def test_enter_on_the_other_answer_toggle_opens_it_and_sends_nothing(qtbot) -> None:
    panel = make(qtbot, SPACING, SPACING_LINE)                           # check layout
    out = collect(panel)
    enter(panel.other_toggle)
    assert out == [] and not panel.other_box.isHidden()


def test_a_kept_panel_gives_the_focus_back_where_the_operator_typed(qtbot) -> None:
    view = QuestionView()
    qtbot.addWidget(view)
    view.resize(900, 600)
    view.show()
    qtbot.waitExposed(view)
    view.show_question(q(SPACING, "Set 2: use the proposed spacing 0.25 m?", 1))
    panel = view.panel
    editor = panel.editor("Another value", "spacing")
    editor.setFocus(Qt.FocusReason.MouseFocusReason)
    QTest.keyClicks(editor, "0.4")                                       # the operator types
    view.clear()                                                         # withdrawn: the engine went on
    view.cancel_button.setFocus(Qt.FocusReason.OtherFocusReason)          # (the window moves it out of the panel)
    view.show_question(q(SPACING, SPACING_LINE, 2))
    view.focus_answer()
    assert view.panel is panel and view.window().focusWidget() is editor
    out = collect(panel)
    enter(editor)                                                         # not the proposal
    assert out == []
