"""The answer panel of the Question tab (amendment A7, 2026-11-26).

For a question whose prompts entry declares ``answers`` the Question tab
shows this panel: one card per answer the question line offers - its title
line and its typed fields - then a send bar ("Will send: <text>" and
[Send]), and, unless the entry says ``"free_text": false``, a collapsed
"Other answer..." holding a free line.

* Fields start empty: nothing is ever filled in for the operator. A field
  that cannot be sent is marked (a tinted background, the reason as tooltip
  and, A15, in a small line under its answer's fields) and its answer's
  title stays disabled until every field of it is valid.
* Pressing an answer's title line CHOOSES it: "Will send: <text>" appears
  and Send is enabled. Nothing reaches the engine before Send, or Enter with
  an answer chosen. The free line is chosen the same way (its button, or
  Enter in it) and is sent exactly as typed - one line.
* The "check" layout is the one exception, for speed: its proposal answer is
  the default, and Enter with nothing chosen sends it - when its fields are
  valid and the focus is not in another answer's field or the free line.
* The "decision" layout has no default and chooses nothing, ever: Enter does
  nothing until the operator has chosen an answer.
* No button is a Qt default or auto-default button: one key handler decides
  what Enter does, so it never presses a button or opens a list by itself.
* After a non-terminal answer the window calls :meth:`set_waiting`: the
  controls are disabled as a whole and "Waiting for the engine..." shows
  until the same question comes back (a fresh panel) or another one arrives.

Amendment A15 (2026-11-27): the look - behaviour unchanged. Each answer is a
card (ui/question_look.py): a title line (a round mark, the label in bold,
its tags), the field area set apart (each label above its box) and the
reason line of an invalid field. The chosen card has a thicker border in the
chosen colour, a tint behind its title, its mark filled and the tag
"chosen"; the engine's proposal the tag "proposed" ("proposed — Enter sends
it" while Enter would send it, in a check); an answer after which the
engine asks again the note "the engine asks again after this answer"; the
stop answers (``"role": "stop"``) come last, under a thin line and "Stop the
run", their title in the stop colour. The cards scroll when they do not
fit; the send bar under them always stays in view. The colours come from
the window's own palette (ui/palette.py's state colours, every text at least
4.5 : 1), so a light and a dark theme both read.

The panel only emits ``submitted(text)``; :meth:`answer_info` tells the
window which answer it was (label, typed values, terminal) - None for the
free line - for the record and for the loop.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from lithocloud.core.prompt_panel import AnswerField, PanelSpec, PromptAnswer

from .job_runner import one_line_answer
from .question_look import (
    ASKS_AGAIN_NOTE,
    CHOSEN_TAG,
    PROPOSED_ENTER_TAG,
    PROPOSED_TAG,
    STOP_HEADING,
    WILL_SEND,
    Card,
    DisclosureButton,
    FieldArea,
    QuestionColours,
    Rule,
    SendBar,
    TitleButton,
    paint_hint,
    paint_text,
    question_colours,
)

__all__ = [
    "ASKS_AGAIN_NOTE",
    "AnswerPanel",
    "CHOSEN_TAG",
    "INVALID_PROPERTY",
    "OTHER_ANSWER",
    "PROPOSED_ENTER_TAG",
    "PROPOSED_TAG",
    "STOP_HEADING",
    "WAITING_TEXT",
    "WILL_SEND",
    "button_text",
]

#: the free line's section
OTHER_ANSWER = "Other answer..."
OTHER_NOTE = "Sent exactly as typed - not checked. For anything the buttons do not cover."
OTHER_CHOOSE = "Use this text"
WAITING_TEXT = "Waiting for the engine..."
#: the dynamic property tests read: True while a field holds text it cannot send
INVALID_PROPERTY = "invalid"
#: the free line as the chosen "answer"
_FREE = object()
#: fields side by side in a card's field area before a new line starts
_FIELDS_PER_LINE = 3


def shown_text(text: str) -> str:
    """How a text to be sent is shown: "(Enter)" for an empty one."""
    return text if text else "(Enter)"


def button_text(text: str) -> str:
    """An author's text on a button or a tab: '&' shown, never a shortcut."""
    return text.replace("&", "&&")


def _hint(item: AnswerField) -> str:
    def bounds() -> str:
        low = "" if item.min is None else ("more than {0}" if item.min_exclusive else "at least {0}").format(item.min)
        high = "" if item.max is None else ("less than {0}" if item.max_exclusive else "at most {0}").format(item.max)
        return " " + ", ".join(part for part in (low, high) if part) if low or high else ""

    if item.type == "int":
        return "whole number" + bounds()
    if item.type == "float":
        return "number" + bounds()
    if item.type == "int_list":
        sep = item.separator if item.separator.strip() else " "
        more = ", at least {0}".format(item.min_items) if item.min_items > 1 else ""
        return "whole numbers separated by {0!r}{1}".format(sep, more)
    return "text"


class _WheelGuard(QObject):
    """A list never changes under a passing mouse wheel: only when focused.
    The wheel event is ignored, so Qt hands it on to the list's parents - A15:
    the cards scroll, once."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt override
        if event.type() == QEvent.Type.Wheel and not watched.hasFocus():
            event.ignore()
            return True
        return False


class _CardScroll(QScrollArea):
    """The cards, scrolled when they do not fit: it asks for the height of
    all its cards - but for no more than a share of the window, so the
    evidence above keeps its room - and gives way down to about one card."""

    #: the most of the window's height the cards ask for, and its floor
    SHARE, FLOOR = 0.36, 200

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.viewport().setAutoFillBackground(False)
        self._watched: QWidget | None = None

    def cap(self) -> int:
        """The most height the cards ask for now."""
        return max(self.FLOOR, int(self.window().height() * self.SHARE))

    def showEvent(self, event) -> None:  # noqa: N802 - Qt override
        top = self.window()
        if top is not self._watched and top is not self:
            if self._watched is not None:
                self._watched.removeEventFilter(self)
            top.installEventFilter(self)        # the window's height sets the cap
            self._watched = top
        super().showEvent(event)

    def setWidget(self, widget: QWidget) -> None:  # noqa: N802 - Qt override
        super().setWidget(widget)
        widget.setAutoFillBackground(False)
        widget.installEventFilter(self)

    def _content_height(self) -> int:
        widget = self.widget()
        width = self.viewport().width()
        if width <= 0:
            width = widget.sizeHint().width()
        if widget.hasHeightForWidth():
            return widget.heightForWidth(width)
        return widget.sizeHint().height()

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt override
        widget = self.widget()
        if widget is None:
            return super().sizeHint()
        margins = self.contentsMargins()
        height = min(self._content_height(), self.cap())
        return QSize(widget.sizeHint().width() + self._bar() + margins.left() + margins.right(),
                     height + margins.top() + margins.bottom())

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt override
        widget = self.widget()
        if widget is None:
            return super().minimumSizeHint()
        margins = self.contentsMargins()
        return QSize(widget.minimumSizeHint().width() + self._bar() + margins.left() + margins.right(),
                     min(self.sizeHint().height(), 110))

    def _bar(self) -> int:
        """Room for the scroll bar, which takes it from the cards' width."""
        return self.verticalScrollBar().sizeHint().width()

    def show_widget(self, widget: QWidget) -> None:
        """A15: the focus came to *widget* (from anywhere - Tab from outside,
        the panel's own focus()): it is scrolled into view, its whole card
        when that fits."""
        card = widget
        while card is not None and not isinstance(card, Card):
            card = card.parentWidget()
        viewport = self.viewport().height()
        if card is not None and card.height() <= viewport and widget is not card:
            self.ensureWidgetVisible(card, 0, 0)
        self.ensureWidgetVisible(widget, 0, 4)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt override
        if watched is self.widget() and event.type() == QEvent.Type.LayoutRequest:
            self.updateGeometry()               # a card grew (a reason line, a tag): ask again
        elif watched is self._watched and event.type() == QEvent.Type.Resize:
            if event.size().height() != event.oldSize().height():
                self.updateGeometry()
        return super().eventFilter(watched, event)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.updateGeometry()               # another width wraps the titles otherwise


class _AnswerRow:
    """One answer: its card, its title line (the button) and its editors."""

    def __init__(self, owner: QWidget, answer: PromptAnswer, guard: _WheelGuard) -> None:
        self.answer = answer
        self.card = Card(owner)
        self.button = TitleButton(button_text(answer.label), answer.label, self.card)
        self.card.title = self.button
        self.button.proposed_tag.setVisible(answer.proposal)
        self.button.note.setVisible(not answer.terminal)
        self.editors: dict[str, QWidget] = {}
        self.labels: dict[str, QLabel] = {}
        self.palettes: dict[str, QPalette] = {}
        self.edited: set[str] = set()
        self.field_area: FieldArea | None = None
        if answer.fields:
            self.field_area = FieldArea(self.card)
            grid = QGridLayout(self.field_area)
            grid.setContentsMargins(10, 6, 10, 8)
            grid.setHorizontalSpacing(14)
            grid.setVerticalSpacing(2)
            for index, item in enumerate(answer.fields):
                caption = QLabel(item.label, self.field_area)
                caption.setTextFormat(Qt.TextFormat.PlainText)
                if item.type == "choice":
                    editor: QWidget = QComboBox(self.field_area)
                    editor.setPlaceholderText("choose...")    # before the items: nothing selected
                    editor.addItems(list(item.choices))
                    editor.setCurrentIndex(-1)
                    editor.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
                    editor.installEventFilter(guard)
                else:
                    editor = QLineEdit(self.field_area)
                    editor.setPlaceholderText(_hint(item))
                editor.setProperty(INVALID_PROPERTY, False)
                line, column = divmod(index, _FIELDS_PER_LINE)
                grid.addWidget(caption, 2 * line, column)         # the label directly above its box
                grid.addWidget(editor, 2 * line + 1, column)
                self.editors[item.key] = editor
                self.labels[item.key] = caption
            for column in range(_FIELDS_PER_LINE):
                grid.setColumnStretch(column, 1)
        #: A15: the reason of each field that cannot be sent - hidden when none
        self.reason_label = QLabel("", self.card)
        self.reason_label.setTextFormat(Qt.TextFormat.PlainText)
        self.reason_label.setWordWrap(True)
        small = QFont(self.reason_label.font())
        small.setPointSizeF(small.pointSizeF() * 0.92)
        self.reason_label.setFont(small)
        self.reason_label.setVisible(False)

        layout = QVBoxLayout(self.card)
        layout.setContentsMargins(6, 3, 6, 6)
        layout.setSpacing(3)
        layout.addWidget(self.button)
        if self.field_area is not None:
            inner = QHBoxLayout()
            inner.setContentsMargins(30, 0, 4, 0)               # under the label, past the mark
            inner.addWidget(self.field_area)
            layout.addLayout(inner)
        reason_row = QHBoxLayout()
        reason_row.setContentsMargins(32, 0, 4, 0)
        reason_row.addWidget(self.reason_label)
        layout.addLayout(reason_row)
        for key, editor in self.editors.items():
            self.palettes[key] = QPalette(editor.palette())

    def texts(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for key, editor in self.editors.items():
            if isinstance(editor, QComboBox):
                out[key] = editor.currentText() if editor.currentIndex() >= 0 else ""
            else:
                out[key] = editor.text()
        return out

    def widgets(self) -> list[QWidget]:
        return [self.button] + list(self.editors.values())

    def set_chosen(self, chosen: bool) -> None:
        self.button.setChecked(chosen)
        self.button.mark.set_filled(chosen)
        self.button.chosen_tag.setVisible(chosen)
        self.card.set_state(chosen=chosen, stop=self.answer.stops)

    def apply_colours(self, colours: QuestionColours) -> None:
        self.card.set_colours(colours)
        self.card.set_state(chosen=self.button.isChecked(), stop=self.answer.stops)
        self.button.set_colours(colours, stop=self.answer.stops)
        if self.field_area is not None:
            self.field_area.set_colours(colours)
        paint_text(self.reason_label, colours.reason)
        for key, editor in self.editors.items():
            editor.setPalette(QPalette())       # inherit the window's again ...
            paint_hint(editor, colours.hint)    # (its hint readable on its box)
            self.palettes[key] = QPalette(editor.palette())   # ... and keep it as the field's own


class AnswerPanel(QWidget):
    """The answers of one question (see the module docstring)."""

    #: the text to send (one line; "" = the engine's own Enter)
    submitted = Signal(str)
    #: the chosen answer's label, OTHER_ANSWER for the free line, "" for none
    chosen_changed = Signal(str)

    def __init__(self, panel: PanelSpec, line: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.spec = panel
        self.line = line
        self.layout_name = panel.layout or "decision"
        self._chosen: Any = None            # an _AnswerRow, _FREE or None
        self._info: dict[str, Any] | None = None
        self._waiting = False
        self._last_focus: QWidget | None = None
        self._guard = _WheelGuard(self)
        self._colours: QuestionColours | None = None
        self._colouring = False
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        #: everything the operator can touch - disabled as a whole while waiting
        self.controls = QWidget(self)
        self._cards = QWidget()
        cards = QVBoxLayout(self._cards)
        cards.setContentsMargins(1, 1, 1, 1)
        cards.setSpacing(8)
        self.rows: list[_AnswerRow] = []
        #: A15: the line and heading above the stop answers (None without one)
        self.stop_rule: Rule | None = None
        self.stop_heading: QLabel | None = None
        for answer in panel.offered(line):         # the stop answers come last
            if answer.stops and self.stop_heading is None:
                cards.addSpacing(6)
                self.stop_rule = Rule(self._cards)
                cards.addWidget(self.stop_rule)
                self.stop_heading = QLabel(STOP_HEADING, self._cards)
                self.stop_heading.setTextFormat(Qt.TextFormat.PlainText)
                heading_font = QFont(self.stop_heading.font())
                heading_font.setBold(True)
                self.stop_heading.setFont(heading_font)
                cards.addWidget(self.stop_heading)
            row = _AnswerRow(self._cards, answer, self._guard)
            self.rows.append(row)
            cards.addWidget(row.card)
            for item in answer.fields:
                editor = row.editors[item.key]
                if isinstance(editor, QComboBox):
                    editor.currentIndexChanged.connect(lambda _i, r=row, k=item.key: self._on_edit(r, k))
                else:
                    editor.textEdited.connect(lambda _t, r=row, k=item.key: self._on_edit(r, k))
                    editor.textChanged.connect(lambda _t, r=row: self._refresh(r))
            row.button.clicked.connect(lambda _c=False, r=row: self._choose(r))
            for widget in row.widgets():
                widget.installEventFilter(self)
        self.none_label: QLabel | None = None
        if not self.rows:
            self.none_label = QLabel("This question line offers none of the answers"
                                     + (" - use \"Other answer...\"." if panel.free_text else "."), self._cards)
            cards.addWidget(self.none_label)
        cards.addStretch(1)
        self.cards_scroll = _CardScroll(self.controls)
        self.cards_scroll.setWidget(self._cards)

        #: A15: the send bar - always in view under the cards
        self.send_bar = SendBar(self.controls)
        #: the text Send would send (A7's "Will send:" label; its caption apart)
        self.will_send = self.send_bar.value
        self.send_button = self.send_bar.send_button
        self.send_button.setEnabled(False)
        self.send_button.clicked.connect(self._send_chosen)
        self.send_button.installEventFilter(self)

        controls_layout = QVBoxLayout(self.controls)
        controls_layout.setContentsMargins(0, 0, 0, 0)
        controls_layout.setSpacing(8)
        controls_layout.addWidget(self.cards_scroll, 1)
        controls_layout.addWidget(self.send_bar)

        # the free line, collapsed (absent with "free_text": false)
        self.other_toggle: QToolButton | None = None
        self.other_box: QFrame | None = None
        self.other_edit: QLineEdit | None = None
        self.other_choose: QPushButton | None = None
        if panel.free_text:
            self.other_toggle = DisclosureButton(OTHER_ANSWER, self.controls)   # A15: lighter than the cards
            self.other_toggle.toggled.connect(self._on_other_toggled)
            self.other_toggle.installEventFilter(self)
            self.other_box = QFrame(self.controls)
            other_layout = QVBoxLayout(self.other_box)
            other_layout.setContentsMargins(16, 0, 0, 0)
            self.other_note = QLabel(OTHER_NOTE, self.other_box)
            self.other_note.setWordWrap(True)
            self.other_edit = QLineEdit(self.other_box)
            self.other_edit.setPlaceholderText("Your answer - an empty answer is the engine's own Enter")
            self.other_edit.textChanged.connect(lambda _t: self._show_preview())
            self.other_edit.installEventFilter(self)
            self.other_choose = QPushButton(OTHER_CHOOSE, self.other_box)
            self.other_choose.setAutoDefault(False)
            self.other_choose.setCheckable(True)
            self.other_choose.clicked.connect(lambda _c=False: self._set_chosen(_FREE))
            self.other_choose.installEventFilter(self)
            other_row = QHBoxLayout()
            other_row.addWidget(self.other_edit, 1)
            other_row.addWidget(self.other_choose)
            other_layout.addWidget(self.other_note)
            other_layout.addLayout(other_row)
            self.other_box.setVisible(False)
            controls_layout.addWidget(self.other_toggle, 0, Qt.AlignmentFlag.AlignLeft)
            controls_layout.addWidget(self.other_box)

        self.waiting_label = QLabel(WAITING_TEXT, self)
        self.waiting_label.setVisible(False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.controls)
        layout.addWidget(self.waiting_label)
        self._set_tab_order()
        self._apply_colours()
        for row in self.rows:
            self._refresh(row)
        self._show_preview()
        app = QApplication.instance()
        if app is not None:
            app.focusChanged.connect(self._on_focus_changed)

    # -- the contract of an answer area (question_view) ---------------------- #

    def reset(self) -> None:
        """Back to nothing chosen, every field empty, the free line closed."""
        for row in self.rows:
            for editor in row.editors.values():
                editor.blockSignals(True)
                if isinstance(editor, QComboBox):
                    editor.setCurrentIndex(-1)
                else:
                    editor.clear()
                editor.blockSignals(False)
            row.edited.clear()
            self._refresh(row)
        self._set_chosen(None)
        self._info = None
        if self.other_edit is not None:
            self.other_edit.clear()
            self.other_toggle.setChecked(False)

    def focus(self, restore: bool = False) -> None:
        """Check layout: the proposal's title takes the focus (Enter sends
        it). Decision layout: the panel itself - no button, field or row is
        selected for the operator. *restore* (the same question come back):
        the widget the operator last focused gets it back."""
        last = self._last_focus
        if restore and last is not None and last.isEnabled() and last.isVisibleTo(self):
            target: QWidget = last
        else:
            proposal = self._proposal_row()
            if self.layout_name == "check" and proposal is not None and proposal.button.isEnabled():
                target = proposal.button
            else:
                target = self
        target.setFocus(Qt.FocusReason.OtherFocusReason)
        if self.cards_scroll.isAncestorOf(target):
            self.cards_scroll.show_widget(target)            # A15: also while the window is inactive
        self._show_enter_hint()

    def answer_info(self) -> dict[str, Any] | None:
        """The answer last sent: {"label", "fields" (typed values),
        "terminal"}; None after a free-line answer."""
        return dict(self._info) if self._info is not None else None

    # -- public --------------------------------------------------------------- #

    def offered_labels(self) -> tuple[str, ...]:
        """The offered answers' labels as listed (A15: the stop answers last)."""
        return tuple(row.answer.label for row in self.rows)

    def chosen(self) -> str | None:
        """The chosen answer's label, OTHER_ANSWER for the free line, or None."""
        if self._chosen is _FREE:
            return OTHER_ANSWER
        return self._chosen.answer.label if self._chosen is not None else None

    def row(self, label: str) -> _AnswerRow:
        for row in self.rows:
            if row.answer.label == label:
                return row
        raise KeyError(label)

    def editor(self, label: str, key: str) -> QWidget:
        return self.row(label).editors[key]

    def button(self, label: str) -> QPushButton:
        """The answer's title line - the button that chooses it."""
        return self.row(label).button

    def card(self, label: str) -> Card:
        """A15: the answer's card."""
        return self.row(label).card

    def will_send_text(self) -> str:
        """"Will send: <text>" (A7's form), or "" when nothing is chosen."""
        value = self.will_send.text()
        return WILL_SEND + value if value else ""

    def tags(self, label: str) -> tuple[str, ...]:
        """A15: the tags and the note shown on the answer's title line."""
        title = self.row(label).button
        return tuple(item.text() for item in (title.chosen_tag, title.proposed_tag, title.note)
                     if not item.isHidden())

    def reason_text(self, label: str) -> str:
        """A15: the reason line under the answer's fields, '' when none."""
        reason = self.row(label).reason_label
        return reason.text() if not reason.isHidden() else ""

    def colours(self) -> QuestionColours:
        """A15: the colours the panel paints with now."""
        assert self._colours is not None
        return self._colours

    def set_waiting(self, waiting: bool) -> None:
        """After a non-terminal answer: the controls disabled as a whole,
        "Waiting for the engine..." shown (False brings them back)."""
        self._waiting = waiting
        self.waiting_label.setVisible(waiting)
        self.controls.setEnabled(not waiting)
        self._show_preview()
        self._show_enter_hint()

    def is_waiting(self) -> bool:
        return self._waiting

    def fill(self, label: str, texts: dict[str, str]) -> list[str]:
        """Put *texts* (field key -> text) into the fields of the answer
        *label* - a table row's values (row_fill). It chooses nothing and
        never sends. Returns the problems (an answer this line does not offer,
        a value a choice does not have)."""
        if self._waiting:
            return []
        try:
            row = self.row(label)
        except KeyError:
            return ["the answer {0!r} is not offered for this question".format(label)]
        problems: list[str] = []
        for key, text in texts.items():
            editor = row.editors.get(key)
            if editor is None:
                continue
            if isinstance(editor, QComboBox):
                index = editor.findText(text)
                if index < 0:
                    problems.append("{0!r} is not one of the choices of {1}".format(
                        text, row.answer.field(key).label))
                editor.setCurrentIndex(index)
            else:
                editor.setText(text)
            row.edited.add(key)
        self._refresh(row)
        return problems

    def press_enter(self, origin: QObject | None = None) -> bool:
        """What Enter does (see the module docstring); True when something
        was sent. *origin* is the widget that had the focus."""
        if self._waiting:
            return False
        if origin is not None and origin is self.other_toggle:
            self.other_toggle.setChecked(True)  # Enter on "Other answer..." opens it
            return False
        if origin is not None and origin in (self.other_edit, self.other_choose):
            if self._chosen is _FREE:
                return self._send_free()
            self._set_chosen(_FREE)          # the free line is chosen, not sent
            return False
        if self._chosen is not None:
            return self._send_chosen()
        if self.layout_name != "check":
            return False                      # decision: nothing until chosen
        proposal = self._proposal_row()
        if proposal is None:
            return False
        origin_row = self._row_of(origin)
        if origin_row is not None and origin_row is not proposal:
            return False                      # typing in another answer's field
        return self._send_row(proposal)

    def enter_sends_proposal(self) -> bool:
        """A15: Enter, pressed now where the focus is, would send the check's
        proposal - the same decision as :meth:`press_enter`, without
        sending. False when the focus is outside the panel (Enter does not
        reach it)."""
        proposal = self._proposal_row()
        if self.layout_name != "check" or proposal is None or self._waiting or self._chosen is not None:
            return False
        if self._current_text(proposal)[0] is None:
            return False                      # a field of it is not valid: nothing would be sent
        origin = self.window().focusWidget()  # the window's own, also while it is inactive
        if origin is None or not (origin is self or self.isAncestorOf(origin)):
            return False
        if origin is self.other_toggle or origin in (self.other_edit, self.other_choose):
            return False
        origin_row = self._row_of(origin)
        return origin_row is None or origin_row is proposal

    # -- internals ------------------------------------------------------------ #

    def _proposal_row(self) -> _AnswerRow | None:
        return next((row for row in self.rows if row.answer.proposal), None)

    def _set_tab_order(self) -> None:
        """A15: the keyboard goes from top to bottom - each card's title and
        fields, the stop answers last, then Send, then "Other answer..."."""
        chain: list[QWidget] = []
        for row in self.rows:
            chain.extend(row.widgets())
        chain.append(self.send_button)
        if self.other_toggle is not None:
            chain.extend([self.other_toggle, self.other_edit, self.other_choose])
        for first, second in zip(chain, chain[1:]):
            QWidget.setTabOrder(first, second)

    def _apply_colours(self) -> None:
        """The colours of this palette, on every card, title and label."""
        self._colouring = True
        try:
            colours = question_colours(self.palette())
            self._colours = colours
            for row in self.rows:
                row.apply_colours(colours)
            if self.stop_rule is not None:
                self.stop_rule.set_colour(colours.border)
                paint_text(self.stop_heading, colours.stop)
            if self.other_toggle is not None:
                paint_hint(self.other_edit, colours.hint)
                self.other_toggle.set_colour(colours.note)
        finally:
            self._colouring = False

    def changeEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.type() == QEvent.Type.PaletteChange and not self._colouring and self._colours is not None:
            self._apply_colours()               # a theme change: the tints follow the window
            for row in self.rows:
                self._refresh(row)
        super().changeEvent(event)

    def _on_focus_changed(self, _old, _new) -> None:
        try:
            self._show_enter_hint()
        except RuntimeError:                    # a panel already deleted (deleteLater) - nothing to show
            pass

    def _show_enter_hint(self) -> None:
        """A15: a check's proposal reads "proposed — Enter sends it" while
        Enter would send it, else "proposed"."""
        proposal = self._proposal_row()
        if proposal is None:
            return
        tag = proposal.button.proposed_tag
        text = PROPOSED_ENTER_TAG if self.enter_sends_proposal() else PROPOSED_TAG
        if tag.text() != text:
            tag.setText(text)

    def _on_edit(self, row: _AnswerRow, key: str) -> None:
        row.edited.add(key)
        self._last_focus = row.editors[key]       # where the operator was typing
        self._refresh(row)

    def _refresh(self, row: _AnswerRow) -> None:
        """Mark the row's fields and enable its title from their values; the
        reasons of the marked fields go in the line under them (A15)."""
        texts = row.texts()
        _values, problems = row.answer.values(texts)
        colours = self._colours
        reasons: list[str] = []
        for key, editor in row.editors.items():
            bad = key in problems and (texts.get(key, "") != "" or key in row.edited)
            editor.setProperty(INVALID_PROPERTY, bad)
            palette = QPalette(row.palettes[key])
            if bad and colours is not None:
                palette.setColor(QPalette.ColorRole.Base, QColor(colours.invalid_base))
                palette.setColor(QPalette.ColorRole.Text, QColor(colours.invalid_text))
            editor.setPalette(palette)
            editor.setToolTip(problems.get(key, "") if bad else "")
            if bad:
                reasons.append("{0}: {1}".format(row.answer.field(key).label, problems[key]))
        row.reason_label.setText("; ".join(reasons))
        row.reason_label.setVisible(bool(reasons))
        row.button.setEnabled(not problems)
        row.button.setToolTip(
            "" if not problems else "Fill in: " + ", ".join(row.answer.field(k).label for k in problems)
        )
        if row is self._chosen:
            self._show_preview()
        self._show_enter_hint()

    def _choose(self, row: _AnswerRow) -> None:
        if self._waiting:
            return
        _values, problems = row.answer.values(row.texts())
        if problems:
            row.set_chosen(row is self._chosen)
            return
        self._set_chosen(row)

    def _set_chosen(self, chosen: Any) -> None:
        self._chosen = chosen
        for row in self.rows:
            row.set_chosen(row is chosen)
        if self.other_choose is not None:
            self.other_choose.setChecked(chosen is _FREE)
        self._show_preview()
        self._show_enter_hint()
        self.chosen_changed.emit(self.chosen() or "")

    def _free_text(self) -> str | None:
        """The free line as it would be sent (one line), or None."""
        return one_line_answer(self.other_edit.text()) if self.other_edit is not None else None

    def _current_text(self, row: _AnswerRow) -> tuple[str | None, dict[str, Any]]:
        texts = row.texts()
        values, problems = row.answer.values(texts)
        if problems:
            return None, {}
        return row.answer.render(texts), values

    def _show_preview(self) -> None:
        if self._chosen is None or self._waiting:
            self.send_bar.set_value("")
            self.send_button.setEnabled(False)
            return
        if self._chosen is _FREE:
            text = self._free_text()
            problem = "(one line only)"
        else:
            text, _values = self._current_text(self._chosen)
            problem = "(a field is not valid)"
        if text is None:
            self.send_bar.set_value(problem, problem=True)
            self.send_button.setEnabled(False)
        else:
            self.send_bar.set_value(shown_text(text))
            self.send_button.setEnabled(True)

    def _send_row(self, row: _AnswerRow) -> bool:
        if self._waiting:
            return False
        text, values = self._current_text(row)
        if text is None:
            return False
        self._info = {"label": row.answer.label, "fields": values, "terminal": row.answer.terminal}
        self.submitted.emit(text)
        return True

    def _send_free(self) -> bool:
        text = self._free_text()
        if self._waiting or text is None:
            return False
        self._info = None
        self.submitted.emit(text)
        return True

    def _send_chosen(self) -> bool:
        if self._chosen is _FREE:
            return self._send_free()
        if self._chosen is not None:
            return self._send_row(self._chosen)
        return False

    def _on_other_toggled(self, shown: bool) -> None:
        self.other_box.setVisible(shown)
        if shown:
            self.other_edit.setFocus(Qt.FocusReason.OtherFocusReason)
        elif self._chosen is _FREE:
            self._set_chosen(None)

    def _row_of(self, widget: QObject | None) -> _AnswerRow | None:
        for row in self.rows:
            if widget in row.widgets():
                return row
        return None

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt override
        if event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.press_enter(watched)
            return True                       # never a button press, a list popup or a parent's Enter
        if event.type() == QEvent.Type.FocusIn and isinstance(watched, QWidget):
            self._last_focus = watched
            if self.cards_scroll.isAncestorOf(watched):
                self.cards_scroll.show_widget(watched)      # A15: never a card out of view
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.press_enter(None)
            event.accept()
            return
        super().keyPressEvent(event)
