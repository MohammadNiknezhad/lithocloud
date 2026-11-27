"""The look of the question panel (amendment A15, 2026-11-27).

The prompt panel (ui/prompt_panel.py) shows each offered answer as a card and
ends with a send bar; the plain answer line of a question without answers
(ui/question_view.LineAnswerArea) gets the same bar. This module only draws
them - choosing, Enter and sending stay the panel's (A6 / A7 unchanged).

* :func:`question_colours` - every colour the panel paints, from the
  window's own palette and the three state colours of ui/palette.py: tints
  are mixed from the window's background, never fixed light colours, and
  each text colour is made readable (at least 4.5 : 1) on what it is drawn
  on, so the panel reads on a light and on a dark Windows theme.
  :meth:`QuestionColours.text_pairs` lists every (text, background) pair it
  draws; a test checks each in both themes.
* :class:`Card` - one answer's frame: a visible border (chosen: thicker, in
  the chosen colour; a stop answer: the stop colour) and, when chosen, a
  light tint of the chosen colour behind its title line.
* :class:`TitleButton` - the title line: a round mark (empty / filled), the
  answer's label in bold, its tags ("chosen", "proposed") and the grey note
  of an answer after which the engine asks again. It is a flat, checkable
  QPushButton (the panel's ``button(label)``, its text the label): a click
  anywhere on the line presses it, as the A7 button did.
* :class:`FieldArea` - the block of an answer's fields, its own background.
* :class:`SendBar` - "Will send:", the text in a monospace bold face, and a
  large Send button filled in the chosen colour while it can be pressed.

State is never shown by colour alone: a mark, a tag or a heading says it.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QEvent, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPainterPath, QPalette, QPen
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QWidget,
)

from . import palette as brand

__all__ = [
    "ASKS_AGAIN_NOTE",
    "CHOSEN_TAG",
    "Card",
    "DisclosureButton",
    "FieldArea",
    "Mark",
    "PROPOSED_ENTER_TAG",
    "PROPOSED_TAG",
    "QuestionColours",
    "Rule",
    "STOP_HEADING",
    "SendBar",
    "Tag",
    "Text",
    "TitleButton",
    "WILL_SEND",
    "YOUR_ANSWER",
    "paint_hint",
    "paint_text",
    "question_colours",
]

# -- the fixed texts of A15 (spec 2.2 - 2.4), word for word ------------------- #
CHOSEN_TAG = "chosen"
PROPOSED_TAG = "proposed"
#: a check's proposal while Enter would send it
PROPOSED_ENTER_TAG = "proposed — Enter sends it"
ASKS_AGAIN_NOTE = "the engine asks again after this answer"
STOP_HEADING = "Stop the run"
#: the send bar's caption is "Will send:"; the panel's will_send_text() keeps
#: A7's "Will send: <text>"
WILL_SEND = "Will send: "
#: above the box of the plain answer line (a question without answers)
YOUR_ANSWER = "Your answer"

_GROUPS = (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive, QPalette.ColorGroup.Disabled)


# --------------------------------------------------------------------------- #
# the colours
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class QuestionColours:
    """Every colour the question panel paints ("#RRGGBB")."""

    window: str          # the panel's background
    base: str            # a box's background (the palette's)
    card: str            # a card's background
    text: str            # titles, field labels, the send bar's text, "Your answer"
    border: str          # a card's border, the send bar's frame, the stop line
    chosen: str          # the chosen card's border, its mark and its tag
    tint: str            # behind the chosen card's title line
    proposed: str        # the "proposed" tag
    stop: str            # a stop answer's title and border, "Stop the run"
    note: str            # "asks again", "Other answer...", a problem in the bar
    hover: str           # behind a title line under the mouse
    field_bg: str        # the field area
    field_text: str      # a field's label
    reason: str          # the reason line of an invalid field
    bar_bg: str          # the send bar
    send_fill: str       # Send while it can be pressed ...
    send_text: str
    send_hover: str
    send_off_bg: str     # ... and while it cannot
    send_off_text: str
    invalid_base: str    # an invalid field's box
    invalid_text: str
    hint: str            # a box's hint ("whole number at least 2", "choose...")
    box_fill: str        # the most a style's see-through box fill moves the field area

    def text_pairs(self) -> list[tuple[str, str, str]]:
        """(what, text colour, background) for every text the panel draws."""
        return [
            ("answer title", self.text, self.card),
            ("answer title, chosen", self.text, self.tint),
            ("answer title under the mouse", self.text, self.hover),
            ("tag 'chosen'", self.chosen, self.tint),
            ("tag 'proposed'", self.proposed, self.card),
            ("tag 'proposed', chosen", self.proposed, self.tint),
            ("tag 'proposed' under the mouse", self.proposed, self.hover),
            ("stop answer title", self.stop, self.card),
            ("stop answer title, chosen", self.stop, self.tint),
            ("stop answer title under the mouse", self.stop, self.hover),
            ("heading 'Stop the run'", self.stop, self.window),
            ("note 'asks again'", self.note, self.card),
            ("note 'asks again', chosen", self.note, self.tint),
            ("note 'asks again' under the mouse", self.note, self.hover),
            ("field label", self.field_text, self.field_bg),
            ("reason line", self.reason, self.card),
            ("'Will send:' and the text", self.text, self.bar_bg),
            ("a problem in the send bar", self.note, self.bar_bg),
            ("Send", self.send_text, self.send_fill),
            ("Send under the mouse", self.send_text, self.send_hover),
            ("Send, cannot be pressed", self.send_off_text, self.send_off_bg),
            ("'Other answer...'", self.note, self.window),
            ("'Your answer' and the panel's lines", self.text, self.window),
            ("an invalid field", self.invalid_text, self.invalid_base),
            ("a box's hint", self.hint, self.base),
            ("a box's hint, invalid", self.hint, self.invalid_base),
            ("a box's hint on the field area", self.hint, self.field_bg),
            ("a box's hint on a see-through box fill", self.hint, self.box_fill),
        ]


def _name(colour: QColor) -> str:
    return colour.name(QColor.NameFormat.HexRgb).upper()


def question_colours(pal: QPalette) -> QuestionColours:
    """The panel's colours for this palette (light or dark theme)."""
    def role(name: QPalette.ColorRole) -> str:
        return _name(pal.color(QPalette.ColorGroup.Active, name))

    window = role(QPalette.ColorRole.Window)
    ink = role(QPalette.ColorRole.WindowText)
    base = role(QPalette.ColorRole.Base)
    base_ink = role(QPalette.ColorRole.Text)
    card = brand.mix(window, base, 0.55)                 # a little apart from the window
    tint = brand.mix(card, brand.CHOSEN, 0.14)           # light on light, dark on dark
    hover = brand.mix(card, ink, 0.05)
    field_bg = brand.mix(card, ink, 0.06)
    bar_bg = brand.mix(window, ink, 0.035)
    send_off_bg = brand.mix(window, ink, 0.09)
    box_fill = brand.mix(field_bg, ink, 0.12)
    on_cards = [card, tint, hover]
    send_fill = brand.CHOSEN
    send_text = brand.readable("#FFFFFF", send_fill)
    invalid_base = brand.mix(base, brand.ETS_RED, 0.18)
    return QuestionColours(
        window=window,
        base=base,
        card=card,
        text=brand.readable(ink, on_cards + [window, bar_bg]),
        border=brand.mix(window, ink, 0.32),
        chosen=brand.readable(brand.CHOSEN, [tint, card]),
        tint=tint,
        proposed=brand.readable(brand.PROPOSED, on_cards),
        stop=brand.readable(brand.STOP, on_cards + [window]),
        note=brand.readable(brand.mix(ink, window, 0.42), on_cards + [window, bar_bg]),
        hover=hover,
        field_bg=field_bg,
        field_text=brand.readable(ink, field_bg),
        reason=brand.readable(brand.RED_SHADE, card),
        bar_bg=bar_bg,
        send_fill=send_fill,
        send_text=send_text,
        send_hover=brand.mix(send_fill, "#000000", 0.15),
        send_off_bg=send_off_bg,
        send_off_text=brand.readable(brand.mix(ink, window, 0.45), send_off_bg),
        invalid_base=invalid_base,
        invalid_text=brand.readable(base_ink, invalid_base),
        # Qt draws a hint in the text colour half transparent - about 4 : 1;
        # Windows 11 draws a box as a see-through fill over the field area,
        # a few percent of the text colour (up to 8 % under the mouse)
        hint=brand.readable(brand.mix(base_ink, base, 0.42), [base, invalid_base, field_bg, box_fill]),
        box_fill=box_fill,
    )


def paint_hint(widget: QWidget, colour: str) -> None:
    """*widget*'s hint colour (PlaceholderText) in every colour group."""
    pal = widget.palette()
    for group in _GROUPS:
        pal.setColor(group, QPalette.ColorRole.PlaceholderText, QColor(colour))
    widget.setPalette(pal)


def paint_text(widget: QWidget, colour: str) -> None:
    """*widget*'s text colour (WindowText) in every colour group - a label
    keeps its contrast while its answer cannot be chosen or the panel waits."""
    pal = widget.palette()
    for group in _GROUPS:
        pal.setColor(group, QPalette.ColorRole.WindowText, QColor(colour))
    widget.setPalette(pal)


def _transparent(widget: QWidget) -> None:
    widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)


# --------------------------------------------------------------------------- #
# the pieces
# --------------------------------------------------------------------------- #


class Mark(QWidget):
    """The round mark of a title line: empty, or filled when chosen."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        _transparent(self)
        self.setFixedSize(16, 16)
        self._filled = False
        self._ring = "#000000"
        self._dim = "#808080"
        self._fill = brand.CHOSEN

    def set_colours(self, ring: str, dim: str, fill: str) -> None:
        self._ring, self._dim, self._fill = ring, dim, fill
        self.update()

    def set_filled(self, filled: bool) -> None:
        if filled != self._filled:
            self._filled = filled
            self.update()

    def is_filled(self) -> bool:
        return self._filled

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        outer = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        ring = self._fill if self._filled else (self._ring if self.isEnabled() else self._dim)
        painter.setPen(QPen(QColor(ring), 1.6))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(outer)
        if self._filled:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(self._fill))
            painter.drawEllipse(outer.adjusted(3.2, 3.2, -3.2, -3.2))


class Text(QWidget):
    """A plain text drawn in its own colour whatever the enabled state: a
    title keeps its contrast while its answer cannot be chosen yet (a
    disabled label would be greyed by the style) or the panel waits. It asks
    for one line and wraps only when it is given less."""

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        _transparent(self)
        self._text = text
        self._colour = "#000000"
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def text(self) -> str:
        return self._text

    def setText(self, text: str) -> None:  # noqa: N802 - the QLabel name
        if text != self._text:
            self._text = text
            self.updateGeometry()
            self.update()

    def colour(self) -> str:
        return self._colour

    def set_colour(self, colour: str) -> None:
        self._colour = colour
        self.update()

    def changeEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.type() == QEvent.Type.FontChange:
            self.updateGeometry()
        super().changeEvent(event)

    def _extra(self) -> tuple[int, int]:
        margins = self.contentsMargins()
        return margins.left() + margins.right(), margins.top() + margins.bottom()

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt override
        across, down = self._extra()
        metrics = self.fontMetrics()
        return QSize(metrics.horizontalAdvance(self._text) + across + 1, metrics.height() + down)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt override
        across, down = self._extra()
        metrics = self.fontMetrics()
        longest = max((metrics.horizontalAdvance(word) for word in self._text.split()), default=0)
        return QSize(longest + across + 1, metrics.height() + down)

    def hasHeightForWidth(self) -> bool:  # noqa: N802 - Qt override
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802 - Qt override
        across, down = self._extra()
        inner = max(1, width - across)
        rect = self.fontMetrics().boundingRect(0, 0, inner, 100000, int(Qt.TextFlag.TextWordWrap), self._text)
        return rect.height() + down

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setPen(QColor(self._colour))
        painter.setFont(self.font())
        flags = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap
        painter.drawText(self.contentsRect(), int(flags), self._text)


class Tag(Text):
    """A small framed word of a title line ("chosen", "proposed"); it never
    wraps."""

    def __init__(self, text: str, parent: QWidget | None = None, *, also: tuple[str, ...] = ()) -> None:
        super().__init__(text, parent)
        font = QFont(self.font())
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 0.9)
        self.setFont(font)
        self.setContentsMargins(6, 1, 6, 1)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        #: the other texts it may show: its width is the longest's, so a
        #: text swapped on a focus change never moves the line (and the
        #: cards below it) between a press and its release
        self._also = also

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt override
        across, down = self._extra()
        metrics = self.fontMetrics()
        widest = max(metrics.horizontalAdvance(text) for text in (self.text(),) + self._also)
        return QSize(widest + across + 1, metrics.height() + down)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt override
        return self.sizeHint()

    def hasHeightForWidth(self) -> bool:  # noqa: N802 - Qt override
        return False

    def frame(self) -> QRectF:
        """The frame drawn: around the text shown, from the left."""
        across, _down = self._extra()
        width = min(self.width(), self.fontMetrics().horizontalAdvance(self.text()) + across + 1)
        return QRectF(0, 0, width, self.height()).adjusted(0.5, 0.5, -0.5, -0.5)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(QPen(QColor(self.colour()), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(self.frame(), 4, 4)
        painter.end()
        super().paintEvent(event)


class TitleButton(QPushButton):
    """A card's title line (see the module docstring). Its own text is the
    label as a button shows it (``&&`` for '&'); the label is drawn by a
    child label, as written."""

    def __init__(self, text: str, label: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setCheckable(True)
        self.setFlat(True)
        self.setAutoDefault(False)
        self.setDefault(False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        bold = QFont(self.font())
        bold.setBold(True)
        self.setFont(bold)                       # the button's own font: bold, as A7's proposal was
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.setAccessibleName(label)
        self._colours: QuestionColours | None = None

        self.mark = Mark(self)
        self.title = Text(label, self)
        self.title.setFont(bold)
        self.chosen_tag = Tag(CHOSEN_TAG, self)
        self.chosen_tag.setVisible(False)
        self.proposed_tag = Tag(PROPOSED_TAG, self, also=(PROPOSED_ENTER_TAG,))
        self.proposed_tag.setVisible(False)
        self.note = Text(ASKS_AGAIN_NOTE, self)
        small = QFont(self.font())
        small.setBold(False)
        small.setPointSizeF(small.pointSizeF() * 0.9)
        self.note.setFont(small)
        self.note.setVisible(False)

        row = QHBoxLayout(self)
        row.setContentsMargins(8, 5, 8, 5)
        row.setSpacing(8)
        row.addWidget(self.mark, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.title, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.chosen_tag, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.proposed_tag, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.note, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch(1)

    # -- size: the line's layout, its labels wrapped when narrow ------------ #

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt override
        return self.layout().sizeHint()

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt override
        return self.layout().minimumSize()

    def hasHeightForWidth(self) -> bool:  # noqa: N802 - Qt override
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802 - Qt override
        return self.layout().totalHeightForWidth(width)

    # -- state ---------------------------------------------------------------- #

    def set_colours(self, colours: QuestionColours, *, stop: bool) -> None:
        self._colours = colours
        self.title.set_colour(colours.stop if stop else colours.text)
        self.mark.set_colours(colours.stop if stop else colours.text, colours.border, colours.chosen)
        self.chosen_tag.set_colour(colours.chosen)
        self.proposed_tag.set_colour(colours.proposed)
        self.note.set_colour(colours.note)
        self.update()

    def changeEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.type() == QEvent.Type.EnabledChange:
            self.mark.update()                   # the ring is dimmed while it cannot be chosen
            self.setCursor(Qt.CursorShape.PointingHandCursor if self.isEnabled() else Qt.CursorShape.ArrowCursor)
        super().changeEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        """No native button: the hover tint and the focus ring only (the
        card paints the chosen tint; the child labels draw the rest)."""
        colours = self._colours
        if colours is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        if self.isEnabled() and self.underMouse() and not self.isChecked():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(colours.hover))
            painter.drawRoundedRect(rect, 5, 5)
        if self.hasFocus():
            painter.setPen(QPen(QColor(colours.text), 1.2, Qt.PenStyle.DotLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect, 5, 5)


class DisclosureButton(QToolButton):
    """ "Other answer...": a checkable tool button drawn by itself - an arrow
    (right closed, down open) and its text, in the note colour, on nothing:
    lighter than the cards, and no style fill (Windows 11 fills a checked
    tool button with the accent colour) ever sits behind the grey text."""

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setText(text)
        self.setCheckable(True)
        self.setAutoRaise(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._colour = "#606060"
        self.toggled.connect(lambda _on: self.setArrowType(
            Qt.ArrowType.DownArrow if self.isChecked() else Qt.ArrowType.RightArrow))
        self.setArrowType(Qt.ArrowType.RightArrow)

    def colour(self) -> str:
        return self._colour

    def set_colour(self, colour: str) -> None:
        self._colour = colour
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt override
        metrics = self.fontMetrics()
        return QSize(4 + 10 + 6 + metrics.horizontalAdvance(self.text()) + 6, metrics.height() + 8)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt override
        return self.sizeHint()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        colour = QColor(self._colour)
        mid = self.height() / 2.0
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colour)
        path = QPainterPath()
        if self.isChecked():                     # open: pointing down
            path.moveTo(4, mid - 2.5)
            path.lineTo(13, mid - 2.5)
            path.lineTo(8.5, mid + 3)
        else:                                    # closed: pointing right
            path.moveTo(6, mid - 4.5)
            path.lineTo(11.5, mid)
            path.lineTo(6, mid + 4.5)
        path.closeSubpath()
        painter.drawPath(path)
        font = QFont(self.font())
        font.setUnderline(self.isEnabled() and self.underMouse())
        painter.setFont(font)
        painter.setPen(colour)
        text_rect = self.rect().adjusted(20, 0, 0, 0)
        painter.drawText(text_rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self.text())
        if self.hasFocus():
            painter.setPen(QPen(colour, 1.0, Qt.PenStyle.DotLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 3, 3)


class Card(QFrame):
    """One answer's card: its border and, when chosen, the tint behind its
    title line (the title button is ``title``)."""

    RADIUS = 7.0

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self._chosen = False
        self._stop = False
        self._colours: QuestionColours | None = None
        self.title: QWidget | None = None

    def set_colours(self, colours: QuestionColours) -> None:
        self._colours = colours
        self.update()

    def set_state(self, *, chosen: bool, stop: bool) -> None:
        if (chosen, stop) != (self._chosen, self._stop):
            self._chosen, self._stop = chosen, stop
            self.update()

    def border_colour(self) -> str | None:
        """The border drawn now (None before the colours are known)."""
        colours = self._colours
        if colours is None:
            return None
        return colours.chosen if self._chosen else (colours.stop if self._stop else colours.border)

    def border_width(self) -> float:
        return 2.5 if self._chosen else 1.0

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        colours = self._colours
        if colours is None:
            return
        width = self.border_width()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(width / 2, width / 2, -width / 2, -width / 2)
        path = QPainterPath()
        path.addRoundedRect(rect, self.RADIUS, self.RADIUS)
        painter.fillPath(path, QColor(colours.card))
        if self._chosen and self.title is not None:
            band = QRectF(rect.left(), rect.top(), rect.width(), self.title.geometry().bottom() + 4 - rect.top())
            painter.save()
            painter.setClipPath(path)
            painter.fillRect(band, QColor(colours.tint))
            painter.restore()
        painter.setPen(QPen(QColor(self.border_colour()), width))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)


class FieldArea(QWidget):
    """The block of an answer's fields: its own background, set apart from
    the title line; each field's label above its box."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._colour = "#EEEEEE"

    def set_colours(self, colours: QuestionColours) -> None:
        self._colour = colours.field_bg
        for label in self.findChildren(QLabel):
            paint_text(label, colours.field_text)
        self.update()

    def background(self) -> str:
        return self._colour

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self._colour))
        painter.drawRoundedRect(QRectF(self.rect()), 5, 5)


class Rule(QWidget):
    """The thin line above "Stop the run"."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(1)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._colour = "#C0C0C0"

    def set_colour(self, colour: str) -> None:
        self._colour = colour
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        QPainter(self).fillRect(self.rect(), QColor(self._colour))


class SendBar(QFrame):
    """The framed bar under the answers: "Will send:", the text (monospace,
    bold; "(Enter)" for an empty one) and a large Send button, filled in the
    chosen colour while it can be pressed. Always in view: the cards above it
    scroll, the bar does not. It takes its colours from its own palette."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self._colours: QuestionColours | None = None
        self._problem = False
        self._styling = False

        self.caption = QLabel(WILL_SEND.rstrip(), self)
        self.caption.setTextFormat(Qt.TextFormat.PlainText)
        self.value = QLabel("", self)
        self.value.setTextFormat(Qt.TextFormat.PlainText)
        # a long text must not widen the window: it is cut, never wrapped
        self.value.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.value.setMinimumWidth(1)
        mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        mono.setBold(True)
        mono.setPointSizeF(max(self.caption.font().pointSizeF(), mono.pointSizeF()) * 1.05)
        self._mono = mono
        self._plain = QFont(self.caption.font())
        self._plain.setItalic(True)
        self.value.setFont(mono)
        self.send_button = QPushButton("Send", self)
        self.send_button.setAutoDefault(False)
        big = QFont(self.send_button.font())
        big.setBold(True)
        big.setPointSizeF(big.pointSizeF() * 1.12)
        self.send_button.setFont(big)
        self.send_button.setMinimumSize(120, 36)

        row = QHBoxLayout(self)
        row.setContentsMargins(12, 8, 8, 8)
        row.setSpacing(10)
        row.addWidget(self.caption, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.value, 1, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.send_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self._restyle()

    def set_value(self, text: str, *, problem: bool = False) -> None:
        """The text that Send would send ("" - nothing chosen), or a short
        reason it cannot be sent (*problem*: a plain, grey face)."""
        self.value.setText(text)
        if problem != self._problem:
            self._problem = problem
            self.value.setFont(self._plain if problem else self._mono)
            self._colour_value()

    def colours(self) -> QuestionColours:
        if self._colours is None:
            self._restyle()
        return self._colours

    def changeEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.type() == QEvent.Type.PaletteChange and not self._styling:
            self._restyle()
        super().changeEvent(event)

    def _colour_value(self) -> None:
        colours = self._colours
        if colours is not None:
            paint_text(self.value, colours.note if self._problem else colours.text)

    def _restyle(self) -> None:
        self._styling = True
        try:
            colours = question_colours(self.palette())
            self._colours = colours
            paint_text(self.caption, colours.text)
            self._colour_value()
            self.send_button.setStyleSheet(
                "QPushButton {{ background-color: {fill}; color: {text}; border: 1px solid {fill};"
                " border-radius: 5px; padding: 6px 22px; }}"
                " QPushButton:hover {{ background-color: {hover}; border-color: {hover}; }}"
                " QPushButton:focus {{ border: 2px solid {ring}; }}"
                " QPushButton:disabled {{ background-color: {off_bg}; color: {off_text};"
                " border: 1px solid {border}; }}".format(
                    fill=colours.send_fill, text=colours.send_text, hover=colours.send_hover,
                    ring=colours.text, off_bg=colours.send_off_bg, off_text=colours.send_off_text,
                    border=colours.border,
                )
            )
        finally:
            self._styling = False
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        colours = self.colours()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(QPen(QColor(colours.border), 1.0))
        painter.setBrush(QColor(colours.bar_bg))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)
