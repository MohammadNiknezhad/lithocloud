"""The dialogs of the engine's own check before a run and of an import
(amendment A11, 2026-11-25).

Every text an engine sends is shown unchanged - plain text, never markup -
and in a monospace font when it has several lines, so a message laid out
with line breaks and indents reads as the engine wrote it. The dialogs are
opened with ``open()`` (window-modal, not blocking): the engine panel follows
them through their signals.
"""

from __future__ import annotations

from typing import Iterable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from lithocloud.core import PreflightResult

RUN_ANYWAY = "Run anyway"
CANCEL = "Cancel"
CLOSE = "Close"
#: the line of a call that could not run, before its reason
COULD_NOT_RUN = "The check before the run could not run: {0}"
#: amber, like a preset's warning (A4)
MUTED_STYLE = "color: #9a6700;"
NOTE_STYLE = "color: palette(placeholder-text);"


def is_multiline(text: str) -> bool:
    return len(text.strip("\n").splitlines()) > 1


def text_label(text: str, parent: QWidget | None = None, *, style: str = "") -> QLabel:
    """*text* exactly as given: plain text, selectable; monospace and not
    wrapped when it has several lines, word-wrapped otherwise."""
    label = QLabel(parent)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setText(text)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    if is_multiline(text):
        label.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        label.setWordWrap(False)
        label.setProperty("monospace", True)
    else:
        label.setWordWrap(True)
        label.setProperty("monospace", False)
    if style:
        label.setStyleSheet(style)
    return label


class TextList(QScrollArea):
    """A scrolling column of headings, texts and buttons."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        host = QWidget(self)
        self._column = QVBoxLayout(host)
        self._column.setContentsMargins(0, 0, 0, 0)
        self._column.setSpacing(6)
        self._column.addStretch(1)
        self.setWidget(host)
        self._host = host

    def clear(self) -> None:
        while self._column.count() > 1:                 # keep the stretch
            item = self._column.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
            elif item.layout() is not None:
                _delete_layout(item.layout())

    def add_widget(self, widget: QWidget) -> QWidget:
        widget.setParent(self._host)
        self._column.insertWidget(self._column.count() - 1, widget)
        return widget

    def add_heading(self, text: str) -> QLabel:
        label = QLabel(self._host)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setText(text)
        font = label.font()
        font.setBold(True)
        label.setFont(font)
        label.setWordWrap(True)
        return self.add_widget(label)

    def add_text(self, text: str, *, style: str = "") -> QLabel:
        return self.add_widget(text_label(text, self._host, style=style))

    def labels(self) -> list[QLabel]:
        """The text labels on show, in order (headings included)."""
        out = []
        for index in range(self._column.count()):
            widget = self._column.itemAt(index).widget()
            if isinstance(widget, QLabel):
                out.append(widget)
        return out

    def texts(self) -> list[str]:
        return [label.text() for label in self.labels()]

    def add_texts(self, heading: str, texts: Iterable[str], *, style: str = "") -> list[QLabel]:
        texts = list(texts)
        if not texts:
            return []
        self.add_heading(heading)
        return [self.add_text(text, style=style) for text in texts]


def _delete_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget() is not None:
            item.widget().deleteLater()
        elif item.layout() is not None:
            _delete_layout(item.layout())


class BusyLine(QWidget):
    """An indeterminate bar and a line of text: a command is running."""

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.bar = QProgressBar(self)
        self.bar.setRange(0, 0)                         # busy: no known end
        self.bar.setTextVisible(False)
        self.bar.setMaximumWidth(80)
        self.bar.setMaximumHeight(12)
        self.label = QLabel(text, self)
        self.label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row.addWidget(self.bar)
        row.addWidget(self.label, 1)

    def set_text(self, text: str) -> None:
        self.label.setText(text)

    def text(self) -> str:
        return self.label.text()


class PreflightDialog(QDialog):
    """What the engine's check before a run found (brief V8 item 3).

    * errors: the texts and only **Close** - the run does not start;
    * warnings: each text and, for a warning with a fix, a button with the
      fix's label (:attr:`fix_chosen` with the warning's index); **Run
      anyway** and **Cancel** - Cancel is the default while a warning remains;
    * the check could not run: one line saying why, Run anyway and Cancel.

    Accepted = Run anyway; rejected = Cancel, Close or the window closed.
    While the check runs again after a fix (:meth:`set_busy`) only Cancel
    is enabled.
    """

    fix_chosen = Signal(int)

    def __init__(self, action_label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("preflightDialog")
        self.setWindowTitle("Before running - {0}".format(action_label))
        self.setModal(True)
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        self.headline = QLabel("", self)
        self.headline.setTextFormat(Qt.TextFormat.PlainText)    # it may carry the engine's text
        self.headline.setWordWrap(True)
        self.headline.setObjectName("preflightHeadline")
        layout.addWidget(self.headline)
        self.items = TextList(self)
        layout.addWidget(self.items, 1)
        self.busy = BusyLine("Checking again...", self)
        self.busy.setVisible(False)
        layout.addWidget(self.busy)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.run_button = QPushButton(RUN_ANYWAY, self)
        self.cancel_button = QPushButton(CANCEL, self)
        self.run_button.clicked.connect(self.accept)
        self.cancel_button.clicked.connect(self.reject)
        buttons.addWidget(self.run_button)
        buttons.addWidget(self.cancel_button)
        layout.addLayout(buttons)
        #: the fix buttons of the warnings on show, by warning index
        self.fix_buttons: dict[int, QPushButton] = {}
        #: the result on show (None after 'could not run')
        self.check_result: PreflightResult | None = None
        self.resize(600, 360)

    # -- what is shown -------------------------------------------------------- #

    @property
    def can_run(self) -> bool:
        """Whether Run anyway is offered (not after errors)."""
        return not self.run_button.isHidden()

    def show_result(self, result: PreflightResult) -> None:
        self.check_result = result
        self.items.clear()
        self.fix_buttons = {}
        if result.errors:
            count = len(result.errors)
            self.headline.setText(
                "The engine's check found {0} error{1}. The run does not start.".format(
                    count, "" if count == 1 else "s"
                )
            )
            for text in result.errors:
                self.items.add_text(text)
            if result.malformed:
                # errors win (Mohammad, 2026-11-25): the rest is named, not used
                self.items.add_text("The rest of the engine's answer could not be read: " + result.malformed,
                                    style=MUTED_STYLE)
            self._set_buttons(run=False)
        elif result.warnings:
            count = len(result.warnings)
            self.headline.setText(
                "The engine's check has {0} warning{1}.".format(count, "" if count == 1 else "s")
            )
            for index, warning in enumerate(result.warnings):
                self.items.add_text(warning.text)
                if warning.fix is not None:
                    row = QWidget()
                    line = QHBoxLayout(row)
                    line.setContentsMargins(0, 0, 0, 6)
                    button = QPushButton(warning.fix.label.replace("&", "&&"), row)   # '&' is no shortcut
                    button.setAutoDefault(False)
                    button.setObjectName("fixButton")
                    button.setToolTip("Set {0} in the form, then check again.".format(
                        ", ".join(warning.fix.values)))
                    button.clicked.connect(lambda _checked=False, i=index: self.fix_chosen.emit(i))
                    line.addWidget(button)
                    line.addStretch(1)
                    self.items.add_widget(row)
                    self.fix_buttons[index] = button
                elif warning.fix_problem:
                    self.items.add_text(warning.fix_problem, style=MUTED_STYLE)
            self._set_buttons(run=True, run_default=False)
        else:
            self.headline.setText("The engine's check passed: no warnings remain.")
            self._set_buttons(run=True, run_default=True)
        self.items.add_texts("Notes", result.notes, style=NOTE_STYLE)
        self.set_busy(False)

    def show_failed(self, reason: str) -> None:
        """The check could not run: one line, Run anyway and Cancel."""
        self.check_result = None
        self.items.clear()
        self.fix_buttons = {}
        self.headline.setText(COULD_NOT_RUN.format(reason))
        self._set_buttons(run=True, run_default=False)
        self.set_busy(False)

    def set_busy(self, busy: bool) -> None:
        self.busy.setVisible(busy)
        self.run_button.setEnabled(not busy)
        for button in self.fix_buttons.values():
            button.setEnabled(not busy)
        if busy:
            self.cancel_button.setDefault(True)

    def is_busy(self) -> bool:
        return not self.busy.isHidden()

    def _set_buttons(self, *, run: bool, run_default: bool = False) -> None:
        self.run_button.setVisible(run)
        self.cancel_button.setText(CANCEL if run else CLOSE)
        default = self.run_button if run and run_default else self.cancel_button
        self.run_button.setDefault(default is self.run_button)
        self.cancel_button.setDefault(default is self.cancel_button)
        self.run_button.setAutoDefault(False)
        self.cancel_button.setAutoDefault(False)

    # -- for tests and the report -------------------------------------------- #

    def texts(self) -> list[str]:
        """Every text shown in the list, in order (headings included)."""
        return self.items.texts()

    def default_button(self) -> QPushButton | None:
        for button in (self.run_button, self.cancel_button):
            if button.isDefault():
                return button
        return None


class TextsDialog(QDialog):
    """A small dialog: one line, then texts an engine sent - unchanged - and
    Close (an import's notes, its refusal)."""

    def __init__(self, title: str, headline: str, texts, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("textsDialog")
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        self.headline = QLabel(self)
        self.headline.setTextFormat(Qt.TextFormat.PlainText)
        self.headline.setText(headline)
        self.headline.setWordWrap(True)
        layout.addWidget(self.headline)
        self.items = TextList(self)
        for text in texts:
            self.items.add_text(text)
        layout.addWidget(self.items, 1)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.close_button = QPushButton(CLOSE, self)
        self.close_button.setDefault(True)
        self.close_button.clicked.connect(self.accept)
        buttons.addWidget(self.close_button)
        layout.addLayout(buttons)
        self.resize(520, 260 if texts else 140)

    def texts(self) -> list[str]:
        return self.items.texts()
