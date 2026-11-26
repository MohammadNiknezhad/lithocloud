"""The answer panel of the Question tab (amendment A7, 2026-11-26).

For a question whose prompts entry declares ``answers`` the Question tab
shows this panel: one row per answer the question line offers - its button
and its typed fields - then "Will send: <text>" beside [Send], and, unless
the entry says ``"free_text": false``, a collapsed "Other answer..." holding
a free line.

* Fields start empty: nothing is ever filled in for the operator. A field
  that cannot be sent is marked (a tinted background, the reason as tooltip)
  and its answer's button stays disabled until every field of it is valid.
* Pressing an answer's button CHOOSES it: "Will send: <text>" appears and
  Send is enabled. Nothing reaches the engine before Send, or Enter with an
  answer chosen. The free line is chosen the same way (its button, or Enter
  in it) and is sent exactly as typed - one line.
* The "check" layout is the one exception, for speed: its proposal answer is
  the default (shown bold), and Enter with nothing chosen sends it - when its
  fields are valid and the focus is not in another answer's field or the
  free line.
* The "decision" layout has no default and chooses nothing, ever: Enter does
  nothing until the operator has chosen an answer.
* No button is a Qt default or auto-default button: one key handler decides
  what Enter does, so it never presses a button or opens a list by itself.
* After a non-terminal answer the window calls :meth:`set_waiting`: the
  controls are disabled as a whole and "Waiting for the engine..." shows
  until the same question comes back (a fresh panel) or another one arrives.

The panel only emits ``submitted(text)``; :meth:`answer_info` tells the
window which answer it was (label, typed values, terminal) - None for the
free line - for the record and for the loop.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from lithocloud.core.prompt_panel import AnswerField, PanelSpec, PromptAnswer

from .job_runner import one_line_answer

__all__ = ["AnswerPanel", "INVALID_PROPERTY", "OTHER_ANSWER", "WAITING_TEXT", "WILL_SEND", "button_text"]

WILL_SEND = "Will send: "
#: the free line's section
OTHER_ANSWER = "Other answer..."
OTHER_NOTE = "Sent exactly as typed - not checked. For anything the buttons do not cover."
OTHER_CHOOSE = "Use this text"
WAITING_TEXT = "Waiting for the engine..."
PROPOSAL_MARK = "  (proposal)"
#: the dynamic property tests read: True while a field holds text it cannot send
INVALID_PROPERTY = "invalid"
_INVALID_BASE = QColor(248, 215, 218)
#: the free line as the chosen "answer"
_FREE = object()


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
    """A list never changes under a passing mouse wheel: only when focused."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt override
        if event.type() == QEvent.Type.Wheel and not watched.hasFocus():
            event.ignore()
            return True
        return False


class _AnswerRow:
    """One answer's button and editors."""

    def __init__(self, owner: QWidget, answer: PromptAnswer, check_layout: bool, guard: _WheelGuard) -> None:
        self.answer = answer
        self.button = QPushButton(button_text(answer.label + (PROPOSAL_MARK if answer.proposal else "")), owner)
        self.button.setAutoDefault(False)
        self.button.setDefault(False)
        self.button.setCheckable(True)
        if answer.proposal and check_layout:
            font = QFont(self.button.font())
            font.setBold(True)
            self.button.setFont(font)
        self.editors: dict[str, QWidget] = {}
        self.labels: dict[str, QLabel] = {}
        self.palettes: dict[str, QPalette] = {}
        self.edited: set[str] = set()
        for item in answer.fields:
            caption = QLabel(item.label, owner)
            caption.setTextFormat(Qt.TextFormat.PlainText)
            if item.type == "choice":
                editor: QWidget = QComboBox(owner)
                editor.setPlaceholderText("choose...")    # before the items: nothing selected
                editor.addItems(list(item.choices))
                editor.setCurrentIndex(-1)
                editor.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
                editor.installEventFilter(guard)
            else:
                editor = QLineEdit(owner)
                editor.setPlaceholderText(_hint(item))
            editor.setProperty(INVALID_PROPERTY, False)
            self.editors[item.key] = editor
            self.labels[item.key] = caption
            self.palettes[item.key] = QPalette(editor.palette())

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
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        #: everything the operator can touch - disabled as a whole while waiting
        self.controls = QWidget(self)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        self.rows: list[_AnswerRow] = []
        for row_index, answer in enumerate(panel.offered(line)):
            row = _AnswerRow(self.controls, answer, self.layout_name == "check", self._guard)
            self.rows.append(row)
            grid.addWidget(row.button, row_index, 0)
            fields_box = QHBoxLayout()
            fields_box.setContentsMargins(0, 0, 0, 0)
            for item in answer.fields:
                fields_box.addWidget(row.labels[item.key])
                fields_box.addWidget(row.editors[item.key], 1)
                editor = row.editors[item.key]
                if isinstance(editor, QComboBox):
                    editor.currentIndexChanged.connect(lambda _i, r=row, k=item.key: self._on_edit(r, k))
                else:
                    editor.textEdited.connect(lambda _t, r=row, k=item.key: self._on_edit(r, k))
                    editor.textChanged.connect(lambda _t, r=row: self._refresh(r))
            fields_box.addStretch(1)
            grid.addLayout(fields_box, row_index, 1)
            row.button.clicked.connect(lambda _c=False, r=row: self._choose(r))
            for widget in row.widgets():
                widget.installEventFilter(self)
        grid.setColumnStretch(1, 1)
        if not self.rows:
            none = QLabel("This question line offers none of the answers"
                          + (" - use \"Other answer...\"." if panel.free_text else "."), self.controls)
            grid.addWidget(none, 0, 0, 1, 2)

        self.will_send = QLabel("", self.controls)
        self.will_send.setTextFormat(Qt.TextFormat.PlainText)
        self.will_send.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self.will_send.setMinimumWidth(1)
        self.send_button = QPushButton("Send", self.controls)
        self.send_button.setAutoDefault(False)
        self.send_button.setEnabled(False)
        self.send_button.clicked.connect(self._send_chosen)
        self.send_button.installEventFilter(self)
        send_row = QHBoxLayout()
        send_row.addWidget(self.will_send, 1)
        send_row.addWidget(self.send_button)

        controls_layout = QVBoxLayout(self.controls)
        controls_layout.setContentsMargins(0, 0, 0, 0)
        controls_layout.addLayout(grid)
        controls_layout.addLayout(send_row)

        # the free line, collapsed (absent with "free_text": false)
        self.other_toggle: QToolButton | None = None
        self.other_box: QFrame | None = None
        self.other_edit: QLineEdit | None = None
        self.other_choose: QPushButton | None = None
        if panel.free_text:
            self.other_toggle = QToolButton(self.controls)
            self.other_toggle.setText(OTHER_ANSWER)
            self.other_toggle.setCheckable(True)
            self.other_toggle.setArrowType(Qt.ArrowType.RightArrow)
            self.other_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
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
        for row in self.rows:
            self._refresh(row)
        self._show_preview()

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
        """Check layout: the proposal's button takes the focus (Enter sends
        it). Decision layout: the panel itself - no button, field or row is
        selected for the operator. *restore* (the same question come back):
        the widget the operator last focused gets it back."""
        last = self._last_focus
        if restore and last is not None and last.isEnabled() and last.isVisibleTo(self):
            last.setFocus(Qt.FocusReason.OtherFocusReason)
            return
        proposal = self._proposal_row()
        if self.layout_name == "check" and proposal is not None and proposal.button.isEnabled():
            proposal.button.setFocus(Qt.FocusReason.OtherFocusReason)
        else:
            self.setFocus(Qt.FocusReason.OtherFocusReason)

    def answer_info(self) -> dict[str, Any] | None:
        """The answer last sent: {"label", "fields" (typed values),
        "terminal"}; None after a free-line answer."""
        return dict(self._info) if self._info is not None else None

    # -- public --------------------------------------------------------------- #

    def offered_labels(self) -> tuple[str, ...]:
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
        return self.row(label).button

    def will_send_text(self) -> str:
        return self.will_send.text()

    def set_waiting(self, waiting: bool) -> None:
        """After a non-terminal answer: the controls disabled as a whole,
        "Waiting for the engine..." shown (False brings them back)."""
        self._waiting = waiting
        self.waiting_label.setVisible(waiting)
        self.controls.setEnabled(not waiting)
        self._show_preview()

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

    # -- internals ------------------------------------------------------------ #

    def _proposal_row(self) -> _AnswerRow | None:
        return next((row for row in self.rows if row.answer.proposal), None)

    def _on_edit(self, row: _AnswerRow, key: str) -> None:
        row.edited.add(key)
        self._last_focus = row.editors[key]       # where the operator was typing
        self._refresh(row)

    def _refresh(self, row: _AnswerRow) -> None:
        """Mark the row's fields and enable its button from their values."""
        texts = row.texts()
        _values, problems = row.answer.values(texts)
        for key, editor in row.editors.items():
            bad = key in problems and (texts.get(key, "") != "" or key in row.edited)
            editor.setProperty(INVALID_PROPERTY, bad)
            palette = QPalette(row.palettes[key])
            if bad:
                palette.setColor(QPalette.ColorRole.Base, _INVALID_BASE)
            editor.setPalette(palette)
            editor.setToolTip(problems.get(key, "") if bad else "")
        row.button.setEnabled(not problems)
        row.button.setToolTip(
            "" if not problems else "Fill in: " + ", ".join(row.answer.field(k).label for k in problems)
        )
        if row is self._chosen:
            self._show_preview()

    def _choose(self, row: _AnswerRow) -> None:
        if self._waiting:
            return
        _values, problems = row.answer.values(row.texts())
        if problems:
            row.button.setChecked(False)
            return
        self._set_chosen(row)

    def _set_chosen(self, chosen: Any) -> None:
        self._chosen = chosen
        for row in self.rows:
            row.button.setChecked(row is chosen)
        if self.other_choose is not None:
            self.other_choose.setChecked(chosen is _FREE)
        self._show_preview()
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
            self.will_send.setText("")
            self.send_button.setEnabled(False)
            return
        if self._chosen is _FREE:
            text = self._free_text()
            problem = "(one line only)"
        else:
            text, _values = self._current_text(self._chosen)
            problem = "(a field is not valid)"
        if text is None:
            self.will_send.setText(WILL_SEND + problem)
            self.send_button.setEnabled(False)
        else:
            self.will_send.setText(WILL_SEND + shown_text(text))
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
        self.other_toggle.setArrowType(Qt.ArrowType.DownArrow if shown else Qt.ArrowType.RightArrow)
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
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.press_enter(None)
            event.accept()
            return
        super().keyPressEvent(event)
