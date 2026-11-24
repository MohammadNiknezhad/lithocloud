"""File card: name, size and what can be done with a file the studio does not
show - a point cloud (never loaded: Open in CloudCompare, Show in Explorer)
or anything without a viewer (Show in Explorer). Amendment A9."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .. import file_actions
from ._common import human_size

__all__ = ["FileInfoView"]

POINTCLOUD_NOTE = (
    "Point clouds are never loaded into LithoCloud. Open the file in "
    "CloudCompare, or find it in Explorer."
)
OTHER_NOTE = "LithoCloud has no viewer for this kind of file."
NO_CLOUDCOMPARE_TIP = "Set the CloudCompare path in File > Settings first"
CLOUDCOMPARE_FAILED = file_actions.CLOUDCOMPARE_FAILED_TEXT
EXPLORER_FAILED = file_actions.MISSING_FILE_TEXT
EXPLORER_START_FAILED = "Explorer could not be started."


class FileInfoView(QWidget):
    """``show_file(path, pointcloud=...)`` - reads only the file's size."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._path: Path | None = None
        self._pointcloud = False

        self.name_label = QLabel("", self)
        font = self.name_label.font()
        font.setBold(True)
        self.name_label.setFont(font)
        self.name_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.size_label = QLabel("", self)
        self.folder_label = QLabel("", self)
        self.folder_label.setWordWrap(True)
        self.folder_label.setStyleSheet("color: gray;")
        self.folder_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.note_label = QLabel("", self)
        self.note_label.setWordWrap(True)
        self.problem_label = QLabel("", self)
        self.problem_label.setWordWrap(True)
        self.problem_label.setStyleSheet("color: #b00020;")

        self.cloudcompare_button = QPushButton("Open in CloudCompare", self)
        self.cloudcompare_button.clicked.connect(self.open_in_cloudcompare)
        self.explorer_button = QPushButton("Show in Explorer", self)
        self.explorer_button.clicked.connect(self.show_in_explorer)
        buttons = QHBoxLayout()
        buttons.addWidget(self.cloudcompare_button)
        buttons.addWidget(self.explorer_button)
        buttons.addStretch(1)

        layout = QVBoxLayout(self)
        layout.addWidget(self.name_label)
        layout.addWidget(self.size_label)
        layout.addWidget(self.folder_label)
        layout.addSpacing(8)
        layout.addWidget(self.note_label)
        layout.addLayout(buttons)
        layout.addWidget(self.problem_label)
        layout.addStretch(1)
        self.clear()

    def show_file(self, path: Path, *, pointcloud: bool) -> None:
        self._path = Path(path)
        self._pointcloud = pointcloud
        self.name_label.setText(self._path.name)
        self.folder_label.setText(str(self._path.parent))
        try:
            size = self._path.stat().st_size
        except OSError as exc:
            self.size_label.setText("size unknown: {0}".format(exc.strerror or exc))
        else:
            self.size_label.setText(human_size(size, exact=True))
        self.note_label.setText(POINTCLOUD_NOTE if pointcloud else OTHER_NOTE)
        self.problem_label.setText("")
        self.cloudcompare_button.setVisible(pointcloud)
        available = file_actions.cloudcompare_available()
        self.cloudcompare_button.setEnabled(pointcloud and available)
        self.cloudcompare_button.setToolTip("" if available else NO_CLOUDCOMPARE_TIP)
        self.explorer_button.setEnabled(True)

    def clear(self) -> None:
        self._path = None
        self._pointcloud = False
        for label in (
            self.name_label, self.size_label, self.folder_label, self.note_label, self.problem_label
        ):
            label.setText("")
        self.cloudcompare_button.setVisible(False)
        self.explorer_button.setEnabled(False)

    def path(self) -> Path | None:
        return self._path

    def is_pointcloud(self) -> bool:
        return self._pointcloud

    def size_text(self) -> str:
        return self.size_label.text()

    def problem_text(self) -> str:
        return self.problem_label.text()

    def show_in_explorer(self) -> bool:
        if self._path is None or not self._path.exists():
            self.problem_label.setText(EXPLORER_FAILED)
            return False
        done = file_actions.show_in_explorer(self._path)
        self.problem_label.setText("" if done else EXPLORER_START_FAILED)
        return done

    def open_in_cloudcompare(self) -> bool:
        """Never silent: a start that fails says so under the buttons."""
        if self._path is None or not self._path.exists():
            self.problem_label.setText(EXPLORER_FAILED)
            return False
        done = self._pointcloud and file_actions.open_in_cloudcompare(self._path)
        self.problem_label.setText("" if done else CLOUDCOMPARE_FAILED)
        return done
