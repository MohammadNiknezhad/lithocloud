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

Amendment A7 (2026-11-26): for an entry that declares ``answers`` the answer
area is the prompt panel (ui/prompt_panel.py) - its typed answers, "Will
send", the check and decision layouts and the free line under "Other
answer..."; the entry's ``header`` (from the question line) shows above it.
Any other question - an entry without answers, an unknown one - keeps the
V10 line. After a non-terminal answer the window shows
:meth:`QuestionView.show_waiting_for_engine` until the question comes back.

Amendment A15 (2026-11-27): the look. The panel shows its answers as cards
with a send bar (ui/question_look.py); the V10 line gets the same bar -
"Will send:" with what is typed ("(Enter)" for an empty line) and a large
Send - and the label "Your answer" above its box. Behaviour unchanged.

The view only shows and emits: ``answer_sent(question, text)`` and
``cancel_requested``. The reader and the runner decide everything else.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, Signal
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

from .evidence_area import EvidenceArea, EvidenceContext
from .job_runner import one_line_answer
from .prompt_panel import AnswerPanel, shown_text
from .question_look import YOUR_ANSWER, SendBar, paint_hint, paint_text, question_colours

__all__ = ["CONTEXT_TAB", "LineAnswerArea", "QuestionView"]

#: the first tab of ``evidence_tabs``
CONTEXT_TAB = "Context"


class LineAnswerArea(QWidget):
    """The answer area of this session: one line edit and [Send].

    A15: "Your answer" above the box, then the panel's send bar ("Will
    send:" with what is typed, "(Enter)" for an empty line; a large Send).

    Any widget with a ``submitted = Signal(str)`` can take its place
    (:meth:`QuestionView.set_answer_area`); ``reset()`` and ``focus()`` are
    called when present."""

    submitted = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.label = QLabel(YOUR_ANSWER, self)
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.edit = QLineEdit(self)
        self.edit.setPlaceholderText("Your answer - an empty answer is the engine's own Enter")
        self.label.setBuddy(self.edit)
        self.send_bar = SendBar(self)
        self.send_button = self.send_bar.send_button
        self.send_button.setDefault(True)
        self.edit.returnPressed.connect(self._submit)
        self.edit.textChanged.connect(lambda _t: self._show_preview())
        self.send_button.clicked.connect(self._submit)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self.label)
        layout.addWidget(self.edit)
        layout.addSpacing(4)
        layout.addWidget(self.send_bar)
        self._show_preview()

    def reset(self) -> None:
        """A new question: an empty line - never a guess."""
        self.edit.clear()

    def focus(self) -> None:
        self.edit.setFocus()

    def will_send_text(self) -> str:
        """A15: "Will send: <text>" as the bar shows it."""
        return self.send_bar.caption.text() + " " + self.send_bar.value.text()

    def changeEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.type() == QEvent.Type.PaletteChange:
            self._colour()
        super().changeEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt override
        self._colour()
        super().showEvent(event)

    def _colour(self) -> None:
        # its own palette: the bar, a child, hears of a change after it
        colours = question_colours(self.palette())
        paint_text(self.label, colours.text)
        paint_hint(self.edit, colours.hint)

    def _show_preview(self) -> None:
        """What Send sends - the line as typed; a line that holds a break
        (a paste) is shown so, the runner refuses it as before."""
        text = self.edit.text()
        one = one_line_answer(text)
        if one is None:
            self.send_bar.set_value("(one line only)", problem=True)
        else:
            self.send_bar.set_value(shown_text(one))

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

        #: A7: the entry's header, from the question line - hidden when none
        self.header_label = QLabel(self)
        self.header_label.setWordWrap(True)
        self.header_label.setTextFormat(Qt.TextFormat.PlainText)
        header_font = QFont(self.header_label.font())
        header_font.setBold(True)
        self.header_label.setFont(header_font)
        self.header_label.setVisible(False)

        #: why an answer was not sent (e.g. two lines) - hidden otherwise
        self.message_label = QLabel(self)
        self.message_label.setWordWrap(True)
        self.message_label.setVisible(False)

        self.context_view = QPlainTextEdit(self)
        self.context_view.setReadOnly(True)
        self.context_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.context_view.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))

        #: the context first; A7's evidence tabs after it
        self.evidence_tabs = QTabWidget(self)
        self.evidence_tabs.addTab(self.context_view, CONTEXT_TAB)
        #: A7: the evidence's one-line notes (the command running, its
        #: failure, its notes, a row_fill problem) - hidden when none
        self.evidence_status = QLabel(self)
        self.evidence_status.setWordWrap(True)
        self.evidence_status.setTextFormat(Qt.TextFormat.PlainText)
        self.evidence_status.setVisible(False)
        self.evidence = EvidenceArea(self.evidence_tabs, self.evidence_status, self)
        self.evidence.row_selected.connect(self._on_row_selected)
        self._evidence_context: EvidenceContext | None = None
        #: the entry of the question shown last (its evidence is kept when it
        #: comes back after an answer)
        self._shown_entry: str | None = None

        self._answer_row = QVBoxLayout()
        self._answer_row.setContentsMargins(0, 0, 0, 0)
        self._answer_area: QWidget | None = None
        self.set_answer_area(LineAnswerArea(self))
        #: A7: the prompt panel of the question shown, in its own slot (the
        #: V10 area above is kept - hidden - while a panel shows)
        self._panel_row = QVBoxLayout()
        self._panel_row.setContentsMargins(0, 0, 0, 0)
        self._panel: AnswerPanel | None = None
        self._panel_kept = False

        self.cancel_button = QPushButton("Cancel run", self)
        self.cancel_button.clicked.connect(self.cancel_requested)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(self.cancel_button)

        layout = QVBoxLayout(self)
        layout.addWidget(self.title_label)
        layout.addWidget(self.help_label)
        layout.addWidget(self.evidence_tabs, 1)
        layout.addWidget(self.evidence_status)
        layout.addWidget(self.header_label)
        layout.addLayout(self._answer_row)
        layout.addLayout(self._panel_row)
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
        same = self._same_question(question)
        self._install_area(question, keep=same)
        self._question = question
        self.title_label.setText(question.title)
        help_text = "\n\n".join(text for text in (question.note, question.help) if text)
        self.help_label.setText(help_text)
        self.help_label.setVisible(bool(help_text))
        self.show_message(None)
        self.context_view.setPlainText(question.context_text)
        self._highlight_last_line()
        if not same:
            spec = question.entry.panel if question.entry is not None else None
            back = question.id is not None and question.id == self._shown_entry
            self.evidence.show(spec, question.id, self._evidence_context, keep_tab=back)
        self._shown_entry = question.id
        header = question.entry.panel.header_text(question.line) if question.entry is not None else None
        self.header_label.setText(header or "")
        self.header_label.setVisible(bool(header))
        if not same:
            self._reset_answer()
        self._draft_key = (question.id, question.line)

    def _install_area(self, question: Question, *, keep: bool) -> None:
        """A7: the prompt panel for an entry with answers, in its own slot;
        any other question shows the V10 area (never rebuilt here). The same
        question come back after the engine went on (*keep*) keeps its panel
        - what was typed and chosen - while it offers the same answers."""
        spec = question.entry.panel if question.entry is not None else None
        if spec is not None and spec.has_panel:
            offered = tuple(item.label for item in spec.offered(question.line))
            current = self._panel
            self._panel_kept = bool(
                keep and current is not None and current.spec is spec and current.offered_labels() == offered
            )
            if not self._panel_kept:
                self._drop_panel()
                current = AnswerPanel(spec, question.line, self)
                current.submitted.connect(self._on_submitted)
                self._panel_row.addWidget(current)
                self._panel = current
            current.line = question.line
            if self._answer_area is not None:
                self._answer_area.setVisible(False)
        else:
            self._panel_kept = False
            self._drop_panel()
            if self._answer_area is not None:
                self._answer_area.setVisible(True)

    def _drop_panel(self) -> None:
        if self._panel is not None:
            self._panel_row.removeWidget(self._panel)
            self._panel.setVisible(False)
            self._panel.deleteLater()
            self._panel = None

    @property
    def panel(self) -> AnswerPanel | None:
        """A7: the prompt panel shown, or None (the V10 area shows)."""
        return self._panel

    def set_evidence_context(self, context: EvidenceContext | None) -> None:
        """A7: the driven job the questions come from (its run folder, engine,
        action...) - what an evidence command is rendered with."""
        self._evidence_context = context

    def shutdown(self) -> None:
        """The window closes: a running evidence command is stopped."""
        self.evidence.shutdown()

    def _on_row_selected(self, label: str, texts: dict) -> None:
        problems = self.fill_from_row(label, texts)
        self.evidence.set_panel_line("; ".join(problems))

    def fill_from_row(self, label: str, texts: dict) -> list[str]:
        """A7 row_fill: put a table row's values into the fields of the
        panel's answer *label*; never chooses, never sends."""
        if self._panel is None:
            return ["no answer panel is shown"]
        return self._panel.fill(label, texts)

    def answer_info(self) -> dict | None:
        """A7: which panel answer the last text came from - {"label",
        "fields", "terminal"} - or None (the free line, the V10 line)."""
        if self._panel is not None:
            return self._panel.answer_info()
        info = getattr(self._answer_area, "answer_info", None)
        return info() if callable(info) else None

    def show_waiting_for_engine(self) -> None:
        """A7: a non-terminal answer was sent; the panel stays, disabled, with
        "Waiting for the engine..." until the question comes back. Nothing can
        be sent meanwhile."""
        self._question = None
        self._draft_key = None             # what returns is a new question
        self.evidence.cancel_command()     # its result would describe the question before the answer
        if self._panel is not None:
            self._panel.set_waiting(True)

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
        self.evidence.cancel_command()     # A7: its result would describe the question before the answer

    def discard_draft(self) -> None:
        """The job ended: forget what was typed; the evidence goes (A7)."""
        self._reset_answer()
        self._draft_key = None
        self.evidence.clear()
        self._shown_entry = None

    def show_message(self, text: str | None) -> None:
        """A line under the answer (why it was not sent); None hides it."""
        self.message_label.setText(text or "")
        self.message_label.setVisible(bool(text))

    def focus_answer(self) -> None:
        if self._panel is not None:
            # A7: a panel kept for the same question come back gives the focus
            # back to where the operator was typing
            self._panel.focus(restore=self._panel_kept)
            return
        focus = getattr(self._answer_area, "focus", None)
        if callable(focus):
            focus()

    def clear(self) -> None:
        """No question waits: empty texts (the window removes the tab). What
        was typed - and A7's evidence - stays for the same question coming
        back (the next question, or the job's end, decides)."""
        self._question = None
        self.title_label.setText("")
        self.help_label.setText("")
        self.help_label.setVisible(False)
        self.header_label.setText("")
        self.header_label.setVisible(False)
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
        # A15: ensureCursorVisible counts a last line cut by the bottom edge
        # as visible - the end, exactly, so the question line shows whole
        bar = self.context_view.verticalScrollBar()
        bar.setValue(bar.maximum())
        self.context_view.horizontalScrollBar().setValue(0)

    def _on_submitted(self, text: str) -> None:
        if self._question is not None:
            self.answer_sent.emit(self._question, text)
