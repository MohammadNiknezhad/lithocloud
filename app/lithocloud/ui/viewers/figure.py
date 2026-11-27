"""Figure viewer: one .png / .jpg, fitted to the window by default, 100 %,
zoom with the wheel, pan by dragging, Open externally (amendment A9)."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QImage, QImageReader, QPainter, QPixmap, QTransform
from PySide6.QtWidgets import (
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import file_actions
from ..elided_label import ElidedLabel
from ._common import IMAGE_ALLOCATION_MB, BackgroundRead, ReadFailed

__all__ = ["FigureViewer", "read_image"]


def read_image(
    path: Path, cancelled: Callable[[], bool] = lambda: False
) -> "QImage | ReadFailed":
    """Decode *path* (runs on the worker thread: QImage, never QPixmap). A
    read already replaced by a newer one is not decoded at all."""
    if cancelled():
        return ReadFailed("cancelled")
    if hasattr(QImageReader, "setAllocationLimit"):
        QImageReader.setAllocationLimit(IMAGE_ALLOCATION_MB)
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)  # a photo's EXIF orientation
    image = reader.read()
    if image.isNull():
        return ReadFailed(reader.errorString() or "not an image this viewer can read")
    return image


class _ZoomView(QGraphicsView):
    """The picture: wheel = zoom about the cursor, drag = pan."""

    zoom_changed = Signal()

    MIN_SCALE = 0.02
    MAX_SCALE = 32.0
    STEP = 1.25

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self._item = QGraphicsPixmapItem()
        self._item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self.scene().addItem(self._item)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._fit = True

    # -- state -------------------------------------------------------------- #

    def scale_factor(self) -> float:
        return self.transform().m11()

    def fit_mode(self) -> bool:
        return self._fit

    def has_image(self) -> bool:
        return not self._item.pixmap().isNull()

    def image_size(self):
        return self._item.pixmap().size()

    # -- actions ------------------------------------------------------------ #

    def set_image(self, pixmap: QPixmap) -> None:
        self._item.setPixmap(pixmap)
        self.scene().setSceneRect(self._item.boundingRect())
        self.set_fit(True)

    def clear_image(self) -> None:
        self._item.setPixmap(QPixmap())
        self.resetTransform()

    def replace_image(self, pixmap: QPixmap, *, fit: bool, transform: QTransform, scroll: tuple[int, int]) -> None:
        """A14: the same picture read again (same size): its fit, zoom and
        position stay as the operator left them."""
        self._item.setPixmap(pixmap)
        self.scene().setSceneRect(self._item.boundingRect())
        self._fit = fit
        if fit:
            self._apply_fit()
        else:
            self.setTransform(transform)
        self.horizontalScrollBar().setValue(scroll[0])
        self.verticalScrollBar().setValue(scroll[1])
        self.zoom_changed.emit()

    def set_fit(self, on: bool) -> None:
        """Fit the whole picture in the window - shrinking a large one, never
        enlarging one smaller than the window beyond 100 %."""
        self._fit = on
        if on:
            self._apply_fit()
        self.zoom_changed.emit()

    def actual_size(self) -> None:
        self._fit = False
        self.setTransform(QTransform.fromScale(1.0, 1.0))
        self.zoom_changed.emit()

    def zoom_by(self, steps: float) -> None:
        old = self.scale_factor()
        new = min(self.MAX_SCALE, max(self.MIN_SCALE, old * self.STEP ** steps))
        self._fit = False
        if old > 0 and new != old:
            self.scale(new / old, new / old)  # honours AnchorUnderMouse
        self.zoom_changed.emit()

    def _apply_fit(self) -> None:
        pixmap = self._item.pixmap()
        if pixmap.isNull() or pixmap.width() == 0 or pixmap.height() == 0:
            return
        area = self.viewport().size()
        factor = min(area.width() / pixmap.width(), area.height() / pixmap.height(), 1.0)
        factor = max(self.MIN_SCALE, factor)
        self.setTransform(QTransform.fromScale(factor, factor))

    # -- Qt overrides ------------------------------------------------------- #

    def wheelEvent(self, event) -> None:  # noqa: N802 - Qt override
        steps = event.angleDelta().y() / 120.0
        if steps and self.has_image():
            self.zoom_by(steps)
            event.accept()
            return
        super().wheelEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        if self._fit:
            self._apply_fit()
            self.zoom_changed.emit()


class FigureViewer(QWidget):
    """Shows one picture. ``load(path)`` reads it on a worker thread;
    ``loaded`` is emitted when the read has ended, shown or not."""

    loaded = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._path: Path | None = None
        self._state = "empty"
        #: A14: the view kept while the same picture is read again
        self._kept: tuple | None = None
        self._read = BackgroundRead(self)
        self._read.finished.connect(self._on_read)

        # tool buttons and a shrinkable size label keep the toolbar's minimum
        # width small, so a narrow middle zone still leaves room for the
        # Results view's file list
        self.fit_button = QToolButton(self)
        self.fit_button.setText("Fit")
        self.fit_button.setCheckable(True)
        self.fit_button.setChecked(True)
        self.fit_button.setToolTip("Fit the whole figure in the window")
        self.actual_button = QToolButton(self)
        self.actual_button.setText("100 %")
        self.actual_button.setToolTip("Show the figure at its own size")
        self.zoom_label = QLabel("", self)
        self.size_label = ElidedLabel("", self)  # may shrink, then ends in '...'
        self.size_label.setStyleSheet("color: gray;")
        self.open_button = QPushButton("Open externally", self)
        self.open_button.setToolTip("Open the file with the program Windows uses for it")

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.addWidget(self.fit_button)
        bar.addWidget(self.actual_button)
        bar.addWidget(self.zoom_label)
        bar.addSpacing(12)
        bar.addWidget(self.size_label)
        bar.addStretch(1)
        bar.addWidget(self.open_button)

        self.view = _ZoomView(self)
        self.message = QLabel("", self)
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)
        self._stack = QStackedWidget(self)
        self._stack.addWidget(self.message)
        self._stack.addWidget(self.view)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(bar)
        layout.addWidget(self._stack, 1)

        self.fit_button.toggled.connect(self._on_fit_toggled)
        self.actual_button.clicked.connect(self.view.actual_size)
        self.open_button.clicked.connect(self.open_externally)
        self.view.zoom_changed.connect(self._update_zoom)
        self._set_controls(False)

    # -- public ------------------------------------------------------------- #

    def load(self, path: Path, *, keep_view: bool = False) -> None:
        """Read *path*. *keep_view* (A14: the picture shown changed on
        disk): the old picture stays on screen while the new one is read, and
        one of the same size keeps the zoom and the position."""
        path = Path(path)
        keep = keep_view and self._state == "ready" and self._path == path and self.view.has_image()
        self._kept = (
            self.view.image_size(), self.view.fit_mode(), self.view.transform(),
            (self.view.horizontalScrollBar().value(), self.view.verticalScrollBar().value()),
        ) if keep else None
        self._path = path
        self._state = "loading"
        if not keep:
            self.view.clear_image()
            self.size_label.setText("")
            self._show_message("Reading {0}...".format(self._path.name))
        self.open_button.setEnabled(True)
        path_now = self._path
        self._read.start(lambda cancelled: read_image(path_now, cancelled))

    def clear(self) -> None:
        self._read.cancel()
        self._path = None
        self._kept = None
        self._state = "empty"
        self.view.clear_image()
        self.size_label.setText("")
        self._show_message("")
        self.open_button.setEnabled(False)

    def state(self) -> str:
        """'empty', 'loading', 'ready' or 'failed'."""
        return self._state

    def message_text(self) -> str:
        return self.message.text()

    def path(self) -> Path | None:
        return self._path

    def open_externally(self) -> bool:
        done = self._path is not None and file_actions.open_externally(self._path)
        if not done:
            QMessageBox.warning(self, "Open externally", file_actions.OPEN_FAILED_TEXT)
        return done

    # -- internals ---------------------------------------------------------- #

    def _on_read(self, result) -> None:
        if isinstance(result, ReadFailed):
            self._state = "failed"
            self._show_message("Cannot show {0}: {1}".format(self._path.name, result.reason))
        else:
            kept, self._kept = self._kept, None
            self._state = "ready"
            self.size_label.setText("{0} x {1} px".format(result.width(), result.height()))
            self._stack.setCurrentWidget(self.view)
            self._set_controls(True)
            if kept is not None and kept[0] == result.size():
                self.view.replace_image(QPixmap.fromImage(result), fit=kept[1], transform=kept[2], scroll=kept[3])
                self._update_zoom()
            else:
                self.view.set_image(QPixmap.fromImage(result))
                self.fit_button.setChecked(True)
        self.loaded.emit()

    def _show_message(self, text: str) -> None:
        self.message.setText(text)
        self._stack.setCurrentWidget(self.message)
        self._set_controls(False)

    def _set_controls(self, on: bool) -> None:
        for widget in (self.fit_button, self.actual_button):
            widget.setEnabled(on)
        self.zoom_label.setText("")
        if on:
            self._update_zoom()

    def _on_fit_toggled(self, checked: bool) -> None:
        if checked != self.view.fit_mode():
            self.view.set_fit(checked)

    def _update_zoom(self) -> None:
        if not self.view.has_image():
            return
        self.zoom_label.setText("{0:.0f} %".format(self.view.scale_factor() * 100))
        if self.fit_button.isChecked() != self.view.fit_mode():
            self.fit_button.blockSignals(True)
            self.fit_button.setChecked(self.view.fit_mode())
            self.fit_button.blockSignals(False)
