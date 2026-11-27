"""Amendment A15 (session L2): the look of the question panel - the card
states (chosen, proposed, asks again, the stop group, the reason line of an
invalid field), the send bar pinned under the cards, the keyboard order top
to bottom, the V10 line's bar and label, and the fixed texts word for word.
Behaviour is A7's (tests/test_ui_prompt_panel.py); these tests read what is
shown."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit, QPushButton, QStyleFactory, QWidget

from lithocloud.core import load_manifest, load_params, parse_prompts
from lithocloud.core.prompt_reader import Question
from lithocloud.core.prompts import load_prompts
from lithocloud.ui import settings
from lithocloud.ui.prompt_panel import (
    ASKS_AGAIN_NOTE,
    CHOSEN_TAG,
    OTHER_ANSWER,
    PROPOSED_ENTER_TAG,
    PROPOSED_TAG,
    STOP_HEADING,
    WILL_SEND,
    AnswerPanel,
)
from lithocloud.ui.question_look import YOUR_ANSWER, DisclosureButton
from lithocloud.ui.question_view import LineAnswerArea, QuestionView

REPO = Path(__file__).resolve().parents[1]
REVIEW_LINE = "Model review (K = 3): action? [k N = refit / m i,j = merge / <method> N = adopt / accept]: "

SPEC = parse_prompts({"schema": 1, "prompts": [
    {"id": "review", "anchor": "Model review", "mode": "decision",
     "answers": [
         {"label": "Quit — nothing is saved", "template": "q", "terminal": True, "role": "stop"},
         {"label": "Refit with N", "template": "k {n}", "terminal": False,
          "fields": [{"key": "n", "label": "N", "type": "int", "min": 2, "max": 9}]},
         {"label": "Adopt", "template": "{method} {k}", "terminal": True,
          "fields": [{"key": "method", "label": "Method", "type": "choice", "choices": ["ward", "kmeans"]},
                     {"key": "k", "label": "K", "type": "int", "min": 2, "max": 9}]},
         {"label": "Accept", "template": "accept", "terminal": True, "proposal": True},
         {"label": "Abort & clean", "template": "a", "terminal": True, "role": "stop"}]},
    {"id": "spacing", "anchor": "proposed spacing", "mode": "check",
     "answers": [
         {"label": "Keep the proposal", "template": "", "terminal": True, "proposal": True},
         {"label": "Another value", "template": "{s}", "terminal": True,
          "fields": [{"key": "s", "label": "Spacing (m)", "type": "float", "min": 0.01, "max": 10}]}]},
    {"id": "radius", "anchor": "radius", "mode": "check",
     "answers": [
         {"label": "This radius", "template": "{r}", "terminal": True, "proposal": True,
          "fields": [{"key": "r", "label": "r (m)", "type": "float", "min": 0, "min_exclusive": True}]},
         {"label": "Skip", "template": "skip", "terminal": True}]},
    {"id": "plain", "anchor": "Plain", "mode": "decision",
     "answers": [{"label": "Yes", "template": "y", "terminal": True},
                 {"label": "No", "template": "n", "terminal": True}]},
    {"id": "face", "anchor": "Which set is the face?", "mode": "decision"},
]}, source="prompts_cards.json")
REVIEW, SPACING, RADIUS, PLAIN, FACE = SPEC.entries


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    ini = str(tmp_path / "lithocloud.ini")
    monkeypatch.setattr(settings, "_store", lambda: QSettings(ini, QSettings.Format.IniFormat))
    monkeypatch.setattr(settings, "_legacy_store", lambda: QSettings(ini + ".old", QSettings.Format.IniFormat))


def make(qtbot, entry, line: str = "", size=(900, 700)) -> AnswerPanel:
    """A panel in its own active window: the focus moves as the operator's
    does (Qt tells of a focus change only in the active window)."""
    panel = AnswerPanel(entry.panel, line or entry.anchor)
    qtbot.addWidget(panel)
    panel.resize(*size)
    panel.show()
    with qtbot.waitActive(panel, timeout=5000):
        panel.activateWindow()
    return panel


def collect(panel: AnswerPanel) -> list[str]:
    out: list[str] = []
    panel.submitted.connect(out.append)
    return out


def type_into(panel: AnswerPanel, label: str, key: str, text: str) -> None:
    editor = panel.editor(label, key)
    if isinstance(editor, QComboBox):
        editor.setCurrentIndex(editor.findText(text))
    else:
        editor.clear()
        QTest.keyClicks(editor, text)


def chosen_cards(panel: AnswerPanel) -> list[str]:
    return [row.answer.label for row in panel.rows if row.card.border_colour() == panel.colours().chosen]


# --------------------------------------------------------------------------- #
# the fixed texts
# --------------------------------------------------------------------------- #


def test_the_fixed_texts_are_the_spec_words(qtbot) -> None:
    assert CHOSEN_TAG == "chosen" and PROPOSED_TAG == "proposed"
    assert PROPOSED_ENTER_TAG == "proposed — Enter sends it"
    assert ASKS_AGAIN_NOTE == "the engine asks again after this answer"
    assert STOP_HEADING == "Stop the run" and YOUR_ANSWER == "Your answer"
    panel = make(qtbot, PLAIN)
    assert panel.send_bar.caption.text() == "Will send:" and WILL_SEND == "Will send: "


# --------------------------------------------------------------------------- #
# the cards
# --------------------------------------------------------------------------- #


def test_one_card_per_answer_with_its_title_line_and_its_fields(qtbot) -> None:
    panel = make(qtbot, REVIEW, REVIEW_LINE)
    assert panel.offered_labels() == ("Refit with N", "Adopt", "Accept", "Quit — nothing is saved", "Abort & clean")
    for row in panel.rows:
        assert row.card.isAncestorOf(row.button) and row.button.title.text() == row.answer.label
        assert row.button.title.font().bold() and not row.button.mark.is_filled()
        assert (row.field_area is not None) == bool(row.answer.fields)
    adopt = panel.row("Adopt")
    for key, editor in adopt.editors.items():                          # each label directly above its box
        label = adopt.labels[key]
        assert adopt.field_area.isAncestorOf(editor) and adopt.field_area.isAncestorOf(label)
        assert label.geometry().bottom() <= editor.geometry().top()
        assert abs(label.geometry().left() - editor.geometry().left()) <= 1
    assert panel.editor("Refit with N", "n").placeholderText() == "whole number at least 2, at most 9"
    assert panel.editor("Adopt", "method").placeholderText() == "choose..."
    assert panel.button("Abort & clean").text() == "Abort && clean"    # '&' shown, never a shortcut
    assert panel.row("Abort & clean").button.title.text() == "Abort & clean"


def test_chosen_is_one_card_at_most_with_its_mark_tag_and_border(qtbot) -> None:
    panel = make(qtbot, REVIEW, REVIEW_LINE)
    assert chosen_cards(panel) == [] and all(CHOSEN_TAG not in panel.tags(label) for label in panel.offered_labels())
    panel.button("Accept").click()
    accept = panel.row("Accept")
    assert chosen_cards(panel) == ["Accept"] and accept.button.mark.is_filled()
    assert panel.tags("Accept") == (CHOSEN_TAG, PROPOSED_TAG)          # a tag, not the colour alone
    assert accept.card.border_width() > panel.row("Adopt").card.border_width()
    type_into(panel, "Refit with N", "n", "4")
    panel.button("Refit with N").click()
    assert chosen_cards(panel) == ["Refit with N"] and not accept.button.mark.is_filled()
    assert panel.tags("Accept") == (PROPOSED_TAG,)
    assert panel.tags("Refit with N") == (CHOSEN_TAG, ASKS_AGAIN_NOTE)
    panel.other_toggle.click()
    QTest.keyClick(panel.other_edit, Qt.Key.Key_Return)               # the free line is chosen: no card is
    assert panel.chosen() == OTHER_ANSWER and chosen_cards(panel) == []
    assert not any(row.button.mark.is_filled() for row in panel.rows)


def test_the_proposal_is_tagged_proposed_in_both_layouts(qtbot) -> None:
    decision = make(qtbot, REVIEW, REVIEW_LINE)
    decision.focus()
    assert decision.tags("Accept") == (PROPOSED_TAG,)                  # a decision: Enter never sends it
    assert "(proposal)" not in decision.button("Accept").text()
    check = make(qtbot, SPACING)
    assert check.tags("Another value") == ()
    check.focus()
    assert check.tags("Keep the proposal") == (PROPOSED_ENTER_TAG,)


def test_proposed_reads_enter_sends_it_exactly_while_enter_would(qtbot) -> None:
    check = make(qtbot, SPACING)
    check.focus()
    assert check.enter_sends_proposal() and check.tags("Keep the proposal") == (PROPOSED_ENTER_TAG,)
    check.editor("Another value", "s").setFocus()                     # another answer's field
    assert not check.enter_sends_proposal() and check.tags("Keep the proposal") == (PROPOSED_TAG,)
    check.setFocus()                                                   # the panel itself
    assert check.tags("Keep the proposal") == (PROPOSED_ENTER_TAG,)
    check.other_toggle.setFocus()                                      # Enter there opens the free line
    assert check.tags("Keep the proposal") == (PROPOSED_TAG,)
    check.button("Keep the proposal").setFocus()
    type_into(check, "Another value", "s", "0.5")
    check.button("Another value").click()                              # something chosen: Enter sends that
    assert check.tags("Keep the proposal") == (PROPOSED_TAG,)
    check.reset()
    check.button("Keep the proposal").setFocus()
    check.set_waiting(True)
    assert check.tags("Keep the proposal") == (PROPOSED_TAG,)
    check.set_waiting(False)                                           # the disabled title lost the focus
    assert check.tags("Keep the proposal") == (
        PROPOSED_ENTER_TAG if check.enter_sends_proposal() else PROPOSED_TAG,)
    check.focus()
    assert check.tags("Keep the proposal") == (PROPOSED_ENTER_TAG,)
    radius = make(qtbot, RADIUS)                                       # a proposal with a field
    radius.editor("This radius", "r").setFocus()
    assert radius.tags("This radius") == (PROPOSED_TAG,)               # empty: Enter sends nothing
    type_into(radius, "This radius", "r", "0.4")
    assert radius.tags("This radius") == (PROPOSED_ENTER_TAG,)


@pytest.mark.parametrize("where", ["panel", "proposal title", "another title", "another field",
                                   "other answer toggle", "free line"])
def test_the_tag_says_what_enter_then_does(qtbot, where) -> None:
    """Wherever the focus is, "Enter sends it" is shown exactly when Enter
    then sends the proposal (spacing: the proposal has no field)."""
    panel = make(qtbot, SPACING)
    type_into(panel, "Another value", "s", "0.5")
    if where == "free line":
        panel.other_toggle.click()
    target: QWidget = {
        "panel": panel, "proposal title": panel.button("Keep the proposal"),
        "another title": panel.button("Another value"), "another field": panel.editor("Another value", "s"),
        "other answer toggle": panel.other_toggle, "free line": panel.other_edit,
    }[where]
    target.setFocus()
    says = panel.tags("Keep the proposal") == (PROPOSED_ENTER_TAG,)
    out = collect(panel)
    sent = panel.press_enter(None if target is panel else target)
    assert sent == says and (out == [""]) == says, (where, says, out)
    assert says == (where in ("panel", "proposal title"))


def test_asks_again_is_a_grey_note_on_the_title_line_of_non_terminal_answers(qtbot) -> None:
    panel = make(qtbot, REVIEW, REVIEW_LINE)
    for row in panel.rows:
        shown = ASKS_AGAIN_NOTE in panel.tags(row.answer.label)
        assert shown == (not row.answer.terminal), row.answer.label
        assert row.button.isAncestorOf(row.button.note)
    assert panel.row("Refit with N").button.note.colour() == panel.colours().note


def test_the_stop_answers_come_last_under_a_line_and_stop_the_run(qtbot) -> None:
    panel = make(qtbot, REVIEW, REVIEW_LINE)
    assert panel.stop_heading is not None and panel.stop_heading.text() == STOP_HEADING
    assert panel.stop_rule is not None and panel.stop_rule.height() == 1
    stops = [row for row in panel.rows if row.answer.stops]
    assert [row.answer.label for row in stops] == ["Quit — nothing is saved", "Abort & clean"]
    heading_y = panel.stop_heading.mapTo(panel, QPoint(0, 0)).y()
    for row in panel.rows:
        card_y = row.card.mapTo(panel, QPoint(0, 0)).y()
        assert (card_y > heading_y) == row.answer.stops, row.answer.label
    colours = panel.colours()
    assert all(row.button.title.colour() == colours.stop and row.card.border_colour() == colours.stop
               for row in stops)
    out = collect(panel)
    panel.button("Abort & clean").click()                              # chosen and sent like any answer
    assert panel.chosen() == "Abort & clean" and panel.will_send_text() == WILL_SEND + "a"
    panel.send_button.click()
    assert out == ["a"] and panel.answer_info() == {"label": "Abort & clean", "fields": {}, "terminal": True}


def test_without_a_stop_answer_there_is_no_stop_group(qtbot) -> None:
    panel = make(qtbot, PLAIN)
    assert panel.stop_heading is None and panel.stop_rule is None
    assert not any(label.text() == STOP_HEADING for label in panel.findChildren(type(panel.send_bar.caption)))


def test_an_invalid_field_keeps_its_mark_and_its_reason_is_written_under_the_fields(qtbot) -> None:
    panel = make(qtbot, REVIEW, REVIEW_LINE)
    assert panel.reason_text("Refit with N") == "" and panel.reason_text("Adopt") == ""
    type_into(panel, "Refit with N", "n", "1")
    editor = panel.editor("Refit with N", "n")
    assert editor.property("invalid") is True and editor.toolTip() == "at least 2"       # the A7 mark stays
    assert panel.reason_text("Refit with N") == "N: at least 2"
    reason = panel.row("Refit with N").reason_label
    assert reason.mapTo(panel, QPoint(0, 0)).y() > panel.row("Refit with N").field_area.mapTo(panel, QPoint(0, 0)).y()
    type_into(panel, "Adopt", "k", "x")                                 # the method still empty: no reason for it
    assert panel.reason_text("Adopt") == "K: a whole number"
    panel.fill("Adopt", {"method": "dbscan"})                           # a value a list does not have
    assert panel.reason_text("Adopt") == "Method: choose one of the offered values; K: a whole number"
    type_into(panel, "Refit with N", "n", "4")
    assert panel.reason_text("Refit with N") == "" and reason.isHidden()


# --------------------------------------------------------------------------- #
# the send bar
# --------------------------------------------------------------------------- #


def test_the_send_bar_stays_in_view_while_the_cards_scroll(qtbot) -> None:
    panel = make(qtbot, REVIEW, REVIEW_LINE, size=(700, 330))
    scroll = panel.cards_scroll.verticalScrollBar()
    qtbot.waitUntil(lambda: scroll.maximum() > 0)                       # the cards do not fit: they scroll
    bar = panel.send_bar
    assert not panel.cards_scroll.isAncestorOf(bar)

    def bar_in_view() -> bool:
        top_left = bar.mapTo(panel, QPoint(0, 0))
        return top_left.y() >= 0 and top_left.y() + bar.height() <= panel.height() and bar.isVisible()

    assert bar_in_view()
    scroll.setValue(scroll.maximum())
    assert bar_in_view()
    scroll.setValue(0)
    assert bar_in_view()
    assert panel.cards_scroll.sizeHint().height() <= panel.cards_scroll.cap()


def test_the_send_bar_shows_the_text_in_monospace_bold_and_send_filled_when_it_can_be_pressed(qtbot) -> None:
    panel = make(qtbot, REVIEW, REVIEW_LINE)
    value = panel.send_bar.value
    assert panel.will_send_text() == "" and not panel.send_button.isEnabled()
    type_into(panel, "Refit with N", "n", "4")
    panel.button("Refit with N").click()
    assert value.text() == "k 4" and value.font().bold()
    assert value.font().family() == panel.send_bar._mono.family()       # the system's fixed-width face
    assert panel.send_button.isEnabled() and panel.colours().send_fill in panel.send_button.styleSheet()
    assert panel.send_button.font().bold() and panel.send_button.minimumHeight() >= 36
    type_into(panel, "Refit with N", "n", "50")
    assert panel.will_send_text() == WILL_SEND + "(a field is not valid)" and not value.font().bold()
    panel.button("Accept").click()
    type_into(panel, "Refit with N", "n", "4")
    assert panel.will_send_text() == WILL_SEND + "accept"


def test_the_v10_line_gets_the_bar_and_your_answer_above_its_box(qtbot) -> None:
    view = QuestionView()
    qtbot.addWidget(view)
    view.resize(900, 600)
    view.show()
    view.show_question(Question(entry=FACE, line="Which set is the face? ", context=("engine: x",), serial=1))
    area = view.answer_area
    assert isinstance(area, LineAnswerArea) and area.label.text() == YOUR_ANSWER
    assert area.label.mapTo(area, QPoint(0, 0)).y() < area.edit.mapTo(area, QPoint(0, 0)).y()
    assert area.label.buddy() is area.edit
    assert area.send_bar.isAncestorOf(area.send_button) and area.send_button.isEnabled()
    assert area.will_send_text() == WILL_SEND + "(Enter)"
    QTest.keyClicks(area.edit, "2")
    assert area.will_send_text() == WILL_SEND + "2" and area.send_bar.value.font().bold()
    assert area.send_bar.colours().send_fill in area.send_button.styleSheet()
    sent: list = []
    view.answer_sent.connect(lambda _q, text: sent.append(text))
    QTest.keyClick(area.edit, Qt.Key.Key_Return)                       # Enter sends, as before
    assert sent == ["2"]


# --------------------------------------------------------------------------- #
# the keyboard
# --------------------------------------------------------------------------- #


def focusable(widget: QWidget) -> bool:
    return (widget.isEnabled() and widget.isVisible()
            and bool(widget.focusPolicy() & Qt.FocusPolicy.TabFocus))


def tab_chain(panel: AnswerPanel, first: QWidget) -> list[QWidget]:
    chain, widget = [first], first.nextInFocusChain()
    while widget is not first and len(chain) < 200:
        if (widget is panel or panel.isAncestorOf(widget)) and focusable(widget):
            chain.append(widget)
        widget = widget.nextInFocusChain()
    return chain


def test_the_keyboard_goes_from_top_to_bottom(qtbot) -> None:
    panel = make(qtbot, REVIEW, REVIEW_LINE, size=(900, 1100))
    type_into(panel, "Refit with N", "n", "4")
    panel.button("Accept").click()                                     # Send can be pressed: it is in the chain
    expected: list[QWidget] = []
    for row in panel.rows:
        expected.extend(widget for widget in row.widgets() if focusable(widget))
    expected += [panel.send_button, panel.other_toggle]
    chain = tab_chain(panel, expected[0])
    assert chain[:len(expected)] == expected
    tops = [widget.mapTo(panel, QPoint(0, 0)).y() for widget in expected]
    assert tops == sorted(tops)                                         # each next widget lower, or beside
    stops_first = next(i for i, widget in enumerate(expected) if widget is panel.button("Quit — nothing is saved"))
    assert all(not panel._row_of(widget) or not panel._row_of(widget).answer.stops
               for widget in expected[:stops_first])


def test_tab_moves_the_focus_in_that_order(qtbot) -> None:
    panel = make(qtbot, PLAIN)
    panel.button("Yes").setFocus()
    seen = [panel.window().focusWidget()]
    for _ in range(3):
        QTest.keyClick(panel.window().focusWidget(), Qt.Key.Key_Tab)
        seen.append(panel.window().focusWidget())
    assert seen[:3] == [panel.button("Yes"), panel.button("No"), panel.other_toggle]   # Send: not yet pressable


# --------------------------------------------------------------------------- #
# real prompts files
# --------------------------------------------------------------------------- #


def test_the_demo_shows_its_quit_under_stop_the_run(qtbot) -> None:
    engine = load_manifest(REPO / "engines" / "_demo")
    spec = load_prompts(engine.prompts_path("ask"), params=load_params(engine.params_path("ask")),
                        inputs={slot.key: slot.multiple for slot in engine.action("ask").inputs})
    confirm = next(entry for entry in spec.entries if entry.id == "confirm")
    panel = make(qtbot, confirm, "Save this model (ward, K = 3)? [s = save / b = back to the review / q = quit]: ")
    assert panel.offered_labels() == ("Save", "Back to the review", "Quit")
    assert panel.stop_heading is not None and panel.row("Quit").answer.stops


def test_the_geohazard_questions_build_and_look_right(qtbot) -> None:
    """Every geohazard question with answers builds; session L3 gave four of
    their answers "role": "stop" - each such question shows "Stop the run"
    with those answers last, no other question does."""
    engine = load_manifest(REPO / "engines" / "geohazard")
    action = engine.action("run")
    spec = load_prompts(engine.prompts_path("run"), params=load_params(engine.params_path("run")),
                        inputs={slot.key: slot.multiple for slot in action.inputs})
    built = 0
    for entry in spec.entries:
        if not entry.panel.has_panel:
            continue
        line = " ".join(answer.enabled_when for answer in entry.panel.answers if answer.enabled_when)
        panel = make(qtbot, entry, entry.anchor + " " + line)
        built += 1
        stops = [answer.label for answer in entry.panel.offered(panel.line) if answer.stops]
        assert (panel.stop_heading is not None) == bool(stops), entry.id
        assert list(panel.offered_labels()[len(panel.offered_labels()) - len(stops):]) == stops, entry.id
        assert panel.offered_labels() == tuple(answer.label for answer in entry.panel.offered(panel.line))
        for row in panel.rows:
            tags = panel.tags(row.answer.label)
            assert (PROPOSED_TAG in tags or PROPOSED_ENTER_TAG in tags) == row.answer.proposal, entry.id
            assert (ASKS_AGAIN_NOTE in tags) == (not row.answer.terminal), entry.id
            assert row.button.text().replace("&&", "&") == row.answer.label
        assert not any(button.isDefault() or button.autoDefault() for button in panel.findChildren(QPushButton))
        assert all(editor.text() == "" for row in panel.rows for editor in row.editors.values()
                   if isinstance(editor, QLineEdit))
    assert built >= 10


# --------------------------------------------------------------------------- #
# review round (session L2)
# --------------------------------------------------------------------------- #


def _saturated(image) -> int:
    """Pixels of a clearly coloured (not grey) shade in *image*."""
    count = 0
    for y in range(0, image.height(), 2):
        for x in range(0, image.width(), 2):
            colour = image.pixelColor(x, y)
            if colour.alpha() > 0 and colour.hsvSaturationF() > 0.35 and colour.valueF() > 0.2:
                count += 1
    return count


def test_other_answer_has_no_style_fill_open_or_closed(qtbot) -> None:
    panel = make(qtbot, REVIEW, REVIEW_LINE)
    toggle = panel.other_toggle
    assert isinstance(toggle, DisclosureButton) and toggle.colour() == panel.colours().note
    style = QStyleFactory.create("windows11") or QStyleFactory.create("Fusion")
    toggle.setStyle(style)                         # Windows 11 fills a checked tool button with its accent
    for checked in (False, True):
        toggle.setChecked(checked)
        assert _saturated(toggle.grab().toImage()) == 0, checked
    assert not panel.other_box.isHidden() and toggle.arrowType() == Qt.ArrowType.DownArrow


def test_focus_coming_from_outside_the_cards_brings_its_card_into_view(qtbot) -> None:
    panel = make(qtbot, REVIEW, REVIEW_LINE, size=(700, 330))
    scroll = panel.cards_scroll
    qtbot.waitUntil(lambda: scroll.verticalScrollBar().maximum() > 0)
    scroll.verticalScrollBar().setValue(0)
    panel.other_toggle.setFocus()                                      # outside the cards
    last = panel.row("Abort & clean")
    last.button.setFocus()                                             # e.g. Shift+Tab from the free line

    def shown(widget: QWidget) -> bool:
        top = widget.mapTo(scroll.viewport(), QPoint(0, 0)).y()
        return top >= 0 and top + widget.height() <= scroll.viewport().height()

    assert shown(last.card)
    scroll.verticalScrollBar().setValue(scroll.verticalScrollBar().maximum())
    first = panel.row("Refit with N")
    panel.other_toggle.setFocus()
    first.editors["n"].setFocus()
    assert shown(first.editors["n"])
    check = make(qtbot, SPACING, size=(700, 300))                      # focus() itself, the proposal scrolled away
    check.cards_scroll.verticalScrollBar().setValue(check.cards_scroll.verticalScrollBar().maximum())
    check.focus()
    proposal = check.row("Keep the proposal").button
    top = proposal.mapTo(check.cards_scroll.viewport(), QPoint(0, 0)).y()
    assert 0 <= top < check.cards_scroll.viewport().height()


LONG_PROPOSAL = "Use the measured spacing of the registered cloud"
CLICK_ENTRY = parse_prompts({"schema": 1, "prompts": [
    {"id": "s", "anchor": "spacing", "mode": "check",
     "answers": [
         {"label": LONG_PROPOSAL, "template": "", "terminal": True, "proposal": True},
         {"label": "Edit", "template": "e", "terminal": True},
         {"label": "Skip", "template": "k", "terminal": True}]}]}, source="p.json").entries[0]


def test_the_enter_tag_keeps_one_width_whatever_it_reads(qtbot) -> None:
    tag = make(qtbot, CLICK_ENTRY).row(LONG_PROPOSAL).button.proposed_tag
    tag.setText(PROPOSED_TAG)
    short = tag.sizeHint().width()
    tag.setText(PROPOSED_ENTER_TAG)
    assert tag.sizeHint().width() == short                             # the longer text's width, always
    assert tag.frame().width() < tag.width() + 1                        # the frame goes round the text shown


def settle() -> None:
    """Let every posted layout run - nested layouts post one level at a
    time (event processing, not a wait)."""
    for _ in range(6):
        QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
        QApplication.processEvents()


@pytest.mark.parametrize("width", list(range(300, 1101, 50)))
def test_the_enter_tag_never_moves_the_cards_under_a_click(qtbot, width) -> None:
    """Pressing another title moves the focus, so the proposal's tag goes
    from "proposed — Enter sends it" to "proposed": nothing may move before
    the release (a real click lets the layout run in between)."""
    panel = make(qtbot, CLICK_ENTRY, size=(width, 400))
    panel.focus()
    assert panel.tags(LONG_PROPOSAL) == (PROPOSED_ENTER_TAG,)
    edit_button = panel.button("Edit")
    settle()
    top = edit_button.mapTo(panel, QPoint(0, 0)).y()
    point = edit_button.mapToGlobal(edit_button.rect().center())
    edit_button.setFocus(Qt.FocusReason.MouseFocusReason)              # what a real press does first
    QApplication.sendEvent(edit_button, QMouseEvent(
        QEvent.Type.MouseButtonPress, QPointF(edit_button.mapFromGlobal(point)), QPointF(point),
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    qtbot.waitUntil(lambda: panel.tags(LONG_PROPOSAL) == (PROPOSED_TAG,))
    settle()                                                           # the layout runs, as in a real click
    assert edit_button.mapTo(panel, QPoint(0, 0)).y() == top
    QApplication.sendEvent(edit_button, QMouseEvent(
        QEvent.Type.MouseButtonRelease, QPointF(edit_button.mapFromGlobal(point)), QPointF(point),
        Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
    assert panel.chosen() == "Edit"


def test_a_wheel_over_an_unfocused_list_is_left_to_the_cards_once(qtbot) -> None:
    panel = make(qtbot, REVIEW, REVIEW_LINE, size=(700, 330))
    combo = panel.editor("Adopt", "method")
    bar = panel.cards_scroll.verticalScrollBar()
    qtbot.waitUntil(lambda: bar.maximum() > 0)
    before = bar.value()
    event = QWheelEvent(QPointF(5, 5), QPointF(combo.mapToGlobal(QPoint(5, 5))), QPoint(0, 0), QPoint(0, -120),
                        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(combo, event)
    # the list did not change and the guard did not scroll: the ignored event
    # goes on to the cards' scroll area, which scrolls once (a real wheel)
    assert combo.currentIndex() == -1 and bar.value() == before and not event.isAccepted()


def test_at_its_narrowest_every_card_border_stays_in_view(qtbot) -> None:
    """Three long-labelled fields make the cards the widest thing in the
    panel; at the panel's narrowest the scroll bar must not cover them."""
    long = "A long field label to make the card wide"
    entry = parse_prompts({"schema": 1, "prompts": [
        {"id": "w", "anchor": "wide", "mode": "decision",
         "answers": [{"label": "Set three values", "template": "{a} {b} {c}", "terminal": True,
                      "fields": [{"key": key, "label": long, "type": "int"} for key in "abc"]}]
                    + [{"label": "Answer {0}".format(i), "template": str(i), "terminal": True} for i in range(8)]}]},
        source="p.json").entries[0]
    panel = make(qtbot, entry, size=(1800, 330))
    scroll = panel.cards_scroll
    assert scroll.widget().minimumSizeHint().width() + scroll.verticalScrollBar().sizeHint().width() <= \
        panel.minimumSizeHint().width()                                 # the cards set the panel's narrowest
    panel.resize(panel.minimumSizeHint().width(), 330)
    qtbot.waitUntil(lambda: scroll.verticalScrollBar().maximum() > 0 and scroll.verticalScrollBar().isVisible())
    viewport = scroll.viewport()
    for row in panel.rows:
        right = row.card.mapTo(viewport, QPoint(row.card.width(), 0)).x()
        assert right <= viewport.width(), (row.answer.label, right, viewport.width())
