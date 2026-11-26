"""The Question tab of a driven run (amendment A6, 2026-11-26).

While a driven engine waits on a question the operator must answer (mode
``check`` or ``decision``, or one the prompts file does not know), the main
window shows this view as a third tab in the middle zone, *Question*:

* the entry's title and help (an unknown question: "The engine asks
  something this version does not know"), and the studio's note when it
  has one (a routine question the engine asked again);
* the text the engine printed since the previous answer, monospace, scrolled
  to the end, the question's own line highlighted - in the tab *Context* of
  ``evidence_tabs``, where a later session adds evidence tabs;
* the answer area - here one line and [Send] (Enter sends; an empty answer
  is the engine's own Enter; never pre-filled) - which a later session can
  replace with :meth:`QuestionView.set_answer_area`;
* [Cancel run].

What the operator typed stays when the same question comes back after the
engine went on without an answer - the same entry (or both unknown), its
line the same or continued; it is their own text, never a guess. It is
cleared once an answer is sent, for any other question, and when the job
ends.

The view only shows and emits: ``answer_sent(question, text)`` and
``cancel_requested``. The reader and the runner decide everything else.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QPalette,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
)
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from lithocloud.core.prompt_reader import Question

__all__ = ["CONTEXT_TAB", "LineAnswerArea", "QuestionView"]

#: the first tab of ``evidence_tabs``
CONTEXT_TAB = "Context"


class LineAnswerArea(QWidget):
    """The answer area of this session: one line edit and [Send].

    Any widget with a ``submitted = Signal(str)`` can take its place
    (:meth:`QuestionView.set_answer_area`); ``reset()`` and ``focus()`` are
    called when present."""

    submitted = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.edit = QLineEdit(self)
        self.edit.setPlaceholderText("Your answer - an empty answer is the engine's own Enter")
        self.send_button = QPushButton("Send", self)
        self.send_button.setDefault(True)
        self.edit.returnPressed.connect(self._submit)
        self.send_button.clicked.connect(self._submit)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.edit, 1)
        layout.addWidget(self.send_button)

    def reset(self) -> None:
        """A new question: an empty line - never a guess."""
        self.edit.clear()

    def focus(self) -> None:
        self.edit.setFocus()

    def _submit(self) -> None:
        self.submitted.emit(self.edit.text())


class QuestionView(QWidget):
    """Shows one waiting question and sends the operator's answer."""

    #: (core.prompt_reader.Question, the answer text)
    answer_sent = Signal(object, str)
    cancel_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._question: Question | None = None
        #: the question the answer field's text was typed for (entry id, its
        #: line); None - nothing typed for any question yet
        self._draft_key: tuple[str | None, str] | None = None

        self.title_label = QLabel(self)
        title_font = QFont(self.title_label.font())
        title_font.setBold(True)
        title_font.setPointSizeF(title_font.pointSizeF() * 1.15)
        self.title_label.setFont(title_font)
        self.title_label.setWordWrap(True)

        self.help_label = QLabel(self)
        self.help_label.setWordWrap(True)

        #: why an answer was not sent (e.g. two lines) - hidden otherwise
        self.message_label = QLabel(self)
        self.message_label.setWordWrap(True)
        self.message_label.setVisible(False)

        self.context_view = QPlainTextEdit(self)
        self.context_view.setReadOnly(True)
        self.context_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.context_view.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))

        #: the context first; a later session adds evidence tabs here
        self.evidence_tabs = QTabWidget(self)
        self.evidence_tabs.addTab(self.context_view, CONTEXT_TAB)

        self._answer_row = QVBoxLayout()
        self._answer_row.setContentsMargins(0, 0, 0, 0)
        self._answer_area: QWidget | None = None
        self.set_answer_area(LineAnswerArea(self))

        self.cancel_button = QPushButton("Cancel run", self)
        self.cancel_button.clicked.connect(self.cancel_requested)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(self.cancel_button)

        layout = QVBoxLayout(self)
        layout.addWidget(self.title_label)
        layout.addWidget(self.help_label)
        layout.addWidget(self.evidence_tabs, 1)
        layout.addLayout(self._answer_row)
        layout.addWidget(self.message_label)
        layout.addLayout(bottom)
        self.clear()

    # -- public ------------------------------------------------------------- #

    @property
    def answer_area(self) -> QWidget:
        assert self._answer_area is not None
        return self._answer_area

    def set_answer_area(self, area: QWidget) -> None:
        """Put *area* in place of the current answer area. It must have a
        ``submitted = Signal(str)``; its ``reset()`` / ``focus()`` are called
        when a question arrives, if it has them."""
        if self._answer_area is not None:
            self._answer_row.removeWidget(self._answer_area)
            self._answer_area.deleteLater()
        area.setParent(self)
        area.submitted.connect(self._on_submitted)
        self._answer_row.addWidget(area)
        self._answer_area = area
        self._draft_key = None

    def question(self) -> Question | None:
        """The question shown, or None."""
        return self._question

    def show_question(self, question: Question) -> None:
        self._question = question
        self.title_label.setText(question.title)
        help_text = "\n\n".join(text for text in (question.note, question.help) if text)
        self.help_label.setText(help_text)
        self.help_label.setVisible(bool(help_text))
        self.show_message(None)
        self.context_view.setPlainText(question.context_text)
        self._highlight_last_line()
        self.evidence_tabs.setCurrentIndex(0)
        if not self._same_question(question):
            self._reset_answer()
        self._draft_key = (question.id, question.line)

    def _same_question(self, question: Question) -> bool:
        """The question whose answer was being typed, come back: the same
        entry (or both unknown) and its line the same or continued (the
        engine wrote the rest of it)."""
        if self._draft_key is None:
            return False
        entry_id, line = self._draft_key
        return question.id == entry_id and question.line.startswith(line)

    def answer_accepted(self) -> None:
        """The answer was sent: the next question starts empty."""
        self._reset_answer()
        self._draft_key = None

    def discard_draft(self) -> None:
        """The job ended: forget what was typed."""
        self._reset_answer()
        self._draft_key = None

    def show_message(self, text: str | None) -> None:
        """A line under the answer (why it was not sent); None hides it."""
        self.message_label.setText(text or "")
        self.message_label.setVisible(bool(text))

    def focus_answer(self) -> None:
        focus = getattr(self._answer_area, "focus", None)
        if callable(focus):
            focus()

    def clear(self) -> None:
        """No question waits: empty texts (the window removes the tab). What
        was typed stays for the same question coming back."""
        self._question = None
        self.title_label.setText("")
        self.help_label.setText("")
        self.help_label.setVisible(False)
        self.show_message(None)
        self.context_view.clear()
        self.context_view.setExtraSelections([])

    def _reset_answer(self) -> None:
        reset = getattr(self._answer_area, "reset", None)
        if callable(reset):
            reset()

    def highlighted_text(self) -> str:
        """The text of the highlighted line (the question's own line)."""
        selections = self.context_view.extraSelections()
        if not selections:
            return ""
        return selections[0].cursor.block().text()

    # -- internals ---------------------------------------------------------- #

    def _highlight_last_line(self) -> None:
        document = self.context_view.document()
        cursor = QTextCursor(document.lastBlock())
        colour = QColor(self.palette().color(QPalette.ColorRole.Highlight))
        colour.setAlpha(70)
        fmt = QTextCharFormat()
        fmt.setBackground(colour)
        fmt.setFontWeight(QFont.Weight.Bold)
        fmt.setProperty(QTextFormat.Property.FullWidthSelection, True)
        selection = QTextEdit.ExtraSelection()
        selection.format = fmt
        selection.cursor = cursor
        self.context_view.setExtraSelections([selection])
        # scrolled to the end, at the left: the question is what the operator
        # reads first, from its start (a long line must not scroll the view
        # sideways to its end)
        self.context_view.setTextCursor(QTextCursor(document.lastBlock()))
        self.context_view.ensureCursorVisible()
        self.context_view.horizontalScrollBar().setValue(0)

    def _on_submitted(self, text: str) -> None:
        if self._question is not None:
            self.answer_sent.emit(self._question, text)
