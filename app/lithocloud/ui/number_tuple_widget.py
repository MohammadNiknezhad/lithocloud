"""The ``number_tuple`` form widget (amendment A10, 2026-11-25): two or three
numbers in boxes of their own, e.g. a point's E / N / Z.

Each box is a line edit with a numeric validator - not a spin box, so it can
be empty - and its label beside it; the pairs (and the Browse button) sit on
one line on a wide panel and wrap cleanly on a narrow one. A box whose text
is not yet a number, or lies outside its bounds, shows its text in red with
the reason in its tooltip.

The value is null while every box is empty, else one entry per box: the
number, None for an empty box, or the text when it is not a number - the
field's own check (``core.params``) refuses a partial tuple, naming the empty
boxes, when Run is pressed.

Browse (when the field declares it) reads at most the first 64 KB of a small
text file (UTF-8, UTF-16 with its BOM, or the locale's encoding; a line cut
by the 64 KB limit is not used), skips the lines whose first word is not a
number ('X,Y,Z', '3D point', '# station') and takes the first ``count``
numbers of the first line whose first word is one (separated by commas,
semicolons, tabs or spaces). A file that cannot be read, or a line with too
few numbers, gets one line of explanation and changes nothing.

A box takes a pasted number with spaces or a line break around it (a cell
copied from a spreadsheet) and refuses thousands separators (review W3).
"""

from __future__ import annotations

import locale
import math
import re
from pathlib import Path
from typing import Any

from PySide6.QtCore import QLocale, Qt, Signal
from PySide6.QtGui import QColor, QDoubleValidator, QPalette
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from lithocloud.core import ParamField

from . import palette
from .flow_layout import FlowLayout

__all__ = ["BROWSE_LIMIT", "BROWSE_TEXT", "NumberTupleWidget", "first_numbers"]

#: how much of a file Browse reads
BROWSE_LIMIT = 64 * 1024
BROWSE_TEXT = "Browse…"
_SEPARATORS = re.compile(r"[,;\t ]+")
_UTF16_BOMS = (b"\xff\xfe", b"\xfe\xff")


class _NumberValidator(QDoubleValidator):
    """A number in the C locale ('.' decimal point, no thousands separator,
    scientific notation allowed); spaces or a line break around a pasted
    number are dropped instead of refusing the whole paste."""

    def __init__(self, parent) -> None:
        super().__init__(parent)
        number_locale = QLocale.c()
        number_locale.setNumberOptions(QLocale.NumberOption.RejectGroupSeparator)
        self.setLocale(number_locale)
        self.setNotation(QDoubleValidator.Notation.ScientificNotation)

    def validate(self, text: str, pos: int):  # noqa: D401 - Qt override
        stripped = text.strip()
        if stripped != text and stripped:
            result = super().validate(stripped, min(pos, len(stripped)))
            state = result[0] if isinstance(result, tuple) else result
            return state, stripped, min(pos, len(stripped))
        return super().validate(text, pos)


def _read_text(data: bytes) -> str:
    """The text of a file's first bytes: UTF-16 by its BOM, UTF-8 (a character
    cut by the 64 KB limit is left out), else the locale's encoding."""
    if data.startswith(_UTF16_BOMS):
        return data.decode("utf-16", errors="replace")
    body = data[3:] if data.startswith(b"\xef\xbb\xbf") else data      # the BOM, then the text
    try:
        return body.decode("utf-8")
    except UnicodeDecodeError as exc:
        if len(data) >= BROWSE_LIMIT and exc.start >= len(body) - 3:       # a character cut by the limit
            try:
                return body[:exc.start].decode("utf-8")
            except UnicodeDecodeError:
                pass
        return data.decode(locale.getpreferredencoding(False) or "latin-1", errors="replace")


def _number(token: str) -> "float | None":
    try:
        number = float(token)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _format(number: float) -> str:
    """Shortest text that reads back as exactly *number*."""
    return repr(float(number))


def first_numbers(text: str, count: int) -> "tuple[list[float] | None, str]":
    """The first *count* numbers of the first line of *text* whose first word
    is a number (Mohammad, 2026-11-25), or (None, why not)."""
    for line in text.splitlines():
        tokens = [part for part in _SEPARATORS.split(line.strip()) if part]
        if not tokens or _number(tokens[0]) is None:
            continue
        numbers: list[float] = []
        for token in tokens:
            number = _number(token)
            if number is None:
                break
            numbers.append(number)
            if len(numbers) == count:
                return numbers, ""
        return None, "the first line that starts with a number holds {0} number{1}, {2} are needed".format(
            len(numbers), "" if len(numbers) == 1 else "s", count)
    return None, "no line in its first 64 KB starts with a number"


class NumberTupleWidget(QWidget):
    """Boxes for the numbers of one ``number_tuple`` field."""

    changed = Signal()

    def __init__(self, field: ParamField, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._labels = tuple(field.labels or ())
        count = len(self._labels)
        self._mins = field.min if isinstance(field.min, tuple) else (None,) * count
        self._maxs = field.max if isinstance(field.max, tuple) else (None,) * count
        self._name = field.label

        self._flow = FlowLayout()
        self.boxes: list[QLineEdit] = []
        for index, text in enumerate(self._labels):
            pair = QWidget(self)
            row = QHBoxLayout(pair)
            row.setContentsMargins(0, 0, 0, 0)
            label = QLabel(text, pair)
            box = QLineEdit(pair)
            box.setValidator(_NumberValidator(box))
            box.setPlaceholderText(text)
            # wide enough for most of a projected coordinate (5047900.38); a
            # longer text scrolls in the box. Narrow enough that a pair fits
            # the engine panel at its own minimum width (review W2)
            box.setMinimumWidth(box.fontMetrics().horizontalAdvance("5047900.38") + 8)
            box.textChanged.connect(lambda _text, i=index: self._on_text(i))
            label.setBuddy(box)
            row.addWidget(label)
            row.addWidget(box)
            self._flow.addWidget(pair)
            self.boxes.append(box)
        self._browse: QPushButton | None = None
        if field.browse:
            self._browse = QPushButton(BROWSE_TEXT, self)
            self._browse.setToolTip(
                "Fill the boxes from a small text file: the first {0} numbers of its first line that "
                "starts with a number.".format(count)
            )
            self._browse.clicked.connect(self._on_browse)
            self._flow.addWidget(self._browse)

        self._message = QLabel("", self)
        self._message.setWordWrap(True)
        self._message.setObjectName("numberTupleMessage")
        self._message.setStyleSheet("color: {0};".format(palette.REQUIRED_LABEL))
        self._message.setVisible(False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(self._flow)
        layout.addWidget(self._message)
        self._quiet = False

    # -- the value -------------------------------------------------------------------- #

    @property
    def browse_button(self) -> QPushButton | None:
        return self._browse

    @property
    def message(self) -> str:
        return self._message.text()

    def value(self) -> "list[Any] | None":
        """None while every box is empty; else per box the number, None for
        an empty box, or the text when it is not a number."""
        entries: list[Any] = []
        for box in self.boxes:
            text = box.text().strip()
            if not text:
                entries.append(None)
                continue
            try:
                number = float(text)
            except ValueError:
                entries.append(text)
                continue
            entries.append(number if math.isfinite(number) else text)
        return None if all(entry is None for entry in entries) else entries

    def set_value(self, value: "list[float] | None") -> None:
        """Show a checked value: null empties every box. Not an edit of a box."""
        self._quiet = True
        try:
            for index, box in enumerate(self.boxes):
                box.setText("" if value is None or value[index] is None else _format(value[index]))
        finally:
            self._quiet = False
        self._say("")
        self.changed.emit()

    def box_problem(self, index: int) -> str | None:
        """Why a box's text cannot stand, or None (an empty box is not a
        problem on its own - the field's check decides about a partial tuple)."""
        text = self.boxes[index].text().strip()
        if not text:
            return None
        try:
            number = float(text)
        except ValueError:
            return "{0!r} is not a number yet".format(text)
        if not math.isfinite(number):
            return "{0!r} is not a finite number".format(text)
        low, high = self._mins[index], self._maxs[index]
        if low is not None and number < low:
            return "{0} is below the minimum {1}".format(number, low)
        if high is not None and number > high:
            return "{0} is above the maximum {1}".format(number, high)
        return None

    def entry_state(self) -> dict[str, Any]:
        """Every box's text as typed. The engine panel carries it across a
        rebuild of the form within a session (amendment A5): a partial tuple
        would otherwise fall back, its field's check refusing it (review W1)."""
        return {"boxes": [box.text() for box in self.boxes]}

    def accepts_entry_state(self, state: Any) -> bool:
        """Whether :meth:`set_entry_state` would take *state*: as many texts as
        boxes (a params file changed within the session may not)."""
        texts = state.get("boxes") if isinstance(state, dict) else None
        return isinstance(texts, list) and len(texts) == len(self.boxes) and all(isinstance(t, str) for t in texts)

    def set_entry_state(self, state: Any) -> bool:
        """Put back what :meth:`entry_state` returned; anything else is ignored."""
        if not self.accepts_entry_state(state):
            return False
        texts = state["boxes"]
        self._quiet = True
        try:
            for box, text in zip(self.boxes, texts):
                box.setText(text)
        finally:
            self._quiet = False
        self.changed.emit()
        return True

    def focus_target(self) -> QWidget:
        """Focus the first box that cannot stand: a bad text, else an empty
        box of a partial tuple, else the first box; returns it."""
        value = self.value()
        target = next((box for index, box in enumerate(self.boxes) if self.box_problem(index)), None)
        if target is None and value is not None:
            target = next((box for box in self.boxes if not box.text().strip()), None)
        target = target or self.boxes[0]
        target.setFocus(Qt.FocusReason.OtherFocusReason)
        return target

    # -- Browse ------------------------------------------------------------------------ #

    def fill_from_file(self, path: "str | Path") -> bool:
        """Fill the boxes from *path* (see the module docstring); False, with
        one line of explanation and nothing changed, when it cannot."""
        path = Path(path)
        try:
            with open(path, "rb") as handle:
                data = handle.read(BROWSE_LIMIT + 1)       # one byte more: is the file longer?
        except OSError as exc:
            self._say("Cannot read {0}: {1}".format(path.name, exc.strerror or exc))
            return False
        cut = len(data) > BROWSE_LIMIT
        text = _read_text(data[:BROWSE_LIMIT])
        if cut:                                  # the last line may be cut: never use it (TD-2, N3)
            end = max(text.rfind("\n"), text.rfind("\r"))
            if end >= 0:
                text = text[: end + 1]
            else:                                # one line longer than the limit: drop its cut word
                text = _SEPARATORS.split(text)
                text = " ".join(text[:-1])
        numbers, why = first_numbers(text, len(self.boxes))
        if numbers is None:
            self._say("{0}: {1} - nothing was changed.".format(path.name, why))
            return False
        for box, number in zip(self.boxes, numbers):
            box.setText(_format(number))
        self._say("")
        self.changed.emit()
        return True

    def _on_browse(self) -> None:
        path, _filter = QFileDialog.getOpenFileName(
            self, "Read {0} from a file".format(self._name), "", "Text files (*.txt *.csv *.xyz);;All files (*)"
        )
        if path:
            self.fill_from_file(path)

    # -- internals --------------------------------------------------------------------- #

    def _on_text(self, index: int) -> None:
        box = self.boxes[index]
        problem = self.box_problem(index)
        colours = box.palette()
        colours.setColor(QPalette.ColorRole.Text, QColor(palette.REQUIRED_LABEL) if problem else
                         self.palette().color(QPalette.ColorRole.Text))
        box.setPalette(colours)
        box.setToolTip("{0}: {1}".format(self._labels[index], problem) if problem else "")
        if not self._quiet:
            self._say("")                        # a Browse explanation goes with the next edit (W7)
            self.changed.emit()

    def _say(self, text: str) -> None:
        self._message.setText(text)
        self._message.setVisible(bool(text))
