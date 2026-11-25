"""A layout that lines its items up left to right and wraps them onto the next
line when the width runs out (amendment A10, 2026-11-25). An item alone on a
line narrower than its size hint shrinks, down to its minimum size, rather
than run past the edge (review W2).

The A10 widgets use it for their buttons and their number boxes, so a form
row stays one line on a wide panel and wraps cleanly on a narrow one instead
of widening the form into a horizontal scrollbar (the A2 layout policy). It
answers height-for-width, which the form's rows honour; its minimum width is
its widest item's.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QLayout, QLayoutItem, QWidget

__all__ = ["FlowLayout"]


class FlowLayout(QLayout):
    """Items left to right at their size hints, wrapped onto further lines."""

    def __init__(self, parent: QWidget | None = None, *, spacing: int = 6) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._gap = spacing
        self.setContentsMargins(0, 0, 0, 0)

    # -- QLayout -------------------------------------------------------------- #

    def addItem(self, item: QLayoutItem) -> None:  # noqa: N802 - Qt override
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:  # noqa: N802 - Qt override
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int) -> QLayoutItem | None:  # noqa: N802 - Qt override
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self) -> Qt.Orientation:  # noqa: N802 - Qt override
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802 - Qt override
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802 - Qt override
        return self._place(QRect(0, 0, width, 0))[1]

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802 - Qt override
        super().setGeometry(rect)
        for item, item_rect in self._place(rect)[0]:
            item.setGeometry(item_rect)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt override
        """Everything on one line."""
        shown = [item for item in self._items if not item.isEmpty()]
        width = sum(item.sizeHint().width() for item in shown) + self._gap * max(0, len(shown) - 1)
        height = max((item.sizeHint().height() for item in shown), default=0)
        margins = self.contentsMargins()
        return QSize(width + margins.left() + margins.right(), height + margins.top() + margins.bottom())

    def minimumSize(self) -> QSize:  # noqa: N802 - Qt override
        """The widest single item: narrower than that, nothing can wrap."""
        size = QSize(0, 0)
        for item in self._items:
            if not item.isEmpty():
                size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        return size + QSize(margins.left() + margins.right(), margins.top() + margins.bottom())

    # -- the arrangement -------------------------------------------------------- #

    def lines(self, width: int) -> list[list[QWidget]]:
        """The widgets on each line at *width* (tests, screenshots)."""
        lines: dict[int, list[QWidget]] = {}
        for item, item_rect in self._place(QRect(0, 0, width, 0))[0]:
            lines.setdefault(item_rect.y(), []).append(item.widget())
        return [lines[top] for top in sorted(lines)]

    def _place(self, rect: QRect) -> "tuple[list[tuple[QLayoutItem, QRect]], int]":
        """[(item, its rectangle)] inside *rect*, and the height they need."""
        margins = self.contentsMargins()
        left, top = rect.x() + margins.left(), rect.y() + margins.top()
        right = rect.x() + rect.width() - margins.right()
        placed: list[tuple[QLayoutItem, QRect]] = []
        x, y, line_height = left, top, 0
        for item in self._items:
            if item.isEmpty():
                continue
            hint = item.sizeHint()
            if x > left and x + hint.width() > right:            # no room left on this line
                x, y, line_height = left, y + line_height + self._gap, 0
            width = max(min(hint.width(), right - x), item.minimumSize().width())
            placed.append((item, QRect(QPoint(x, y), QSize(width, hint.height()))))
            x += width + self._gap
            line_height = max(line_height, hint.height())
        height = (y + line_height - top) if placed else 0
        return placed, height + margins.top() + margins.bottom()
