"""The two dialogs of the user presets (Amendment A12, 2026-11-27:
docs/specs/shell-user-presets.md section 2).

* :class:`SavePresetDialog` - **Save as preset…**: asks for a name and says
  each refusal of the rules (``core.user_presets.name_problem``) in the
  dialog, Save disabled meanwhile; an existing user preset's name asks
  "Replace it?" in the dialog itself and Save becomes Replace.
* :class:`DeletePresetDialog` - **Delete…**: lists the action's user presets,
  those that no longer fit included (grey, their reasons in the tooltip), and
  asks for confirmation before it accepts.

They only ask: the engine panel reads the answer and writes the file.
"""

from __future__ import annotations

from typing import Callable, Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from lithocloud.core import UserPreset

from . import palette

__all__ = [
    "DELETE_TITLE",
    "NOT_FITTING",
    "REPLACE",
    "REPLACE_IT",
    "SAVE",
    "SAVE_TITLE",
    "DeletePresetDialog",
    "SavePresetDialog",
    "not_fitting_tip",
]

SAVE_TITLE = "Save as preset"
DELETE_TITLE = "Delete a preset"
SAVE = "Save"
REPLACE = "Replace"
#: the question asked, in the dialog, for an existing user preset's name (spec 2)
REPLACE_IT = "Replace it?"
#: the first line of the tooltip of a user preset that no longer fits (spec 4)
NOT_FITTING = "This preset no longer fits the form:"
#: at most this many reasons in that tooltip, then "+ n more"
TIP_REASONS = 8


def not_fitting_tip(preset: UserPreset) -> str:
    """The tooltip of a user preset that no longer fits: its reasons, each
    naming the key."""
    lines = ["- " + reason for reason in preset.problems[:TIP_REASONS]]
    if len(preset.problems) > TIP_REASONS:
        lines.append("+ {0} more".format(len(preset.problems) - TIP_REASONS))
    return "\n".join([NOT_FITTING] + lines)


class SavePresetDialog(QDialog):
    """Asks for the name of a new user preset.

    *refusal* gives the rules' refusal of a typed name (``None``: allowed),
    *existing* the name of the user preset a save under it would replace
    (``None``: none). :meth:`name` is the trimmed name, :meth:`replacing`
    whether the operator agreed to replace one."""

    def __init__(
        self,
        *,
        refusal: Callable[[str], "str | None"],
        existing: Callable[[str], "str | None"],
        base_label: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(SAVE_TITLE)
        self._refusal = refusal
        self._existing = existing
        self._replacing = False

        intro = QLabel(
            "Keeps every field of the form as it is now, hidden ones included, as one of your "
            "presets - based on {0}.".format(base_label), self)
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.TextFormat.PlainText)
        self._edit = QLineEdit(self)
        self._edit.setObjectName("presetName")
        self._edit.setPlaceholderText("e.g. Francon bench 3")
        name_label = QLabel("&Name of your preset", self)
        name_label.setBuddy(self._edit)
        self._message = QLabel("", self)
        self._message.setObjectName("presetNameMessage")
        self._message.setWordWrap(True)
        self._message.setTextFormat(Qt.TextFormat.PlainText)
        self._buttons = QDialogButtonBox(self)
        self._save = self._buttons.addButton(SAVE, QDialogButtonBox.ButtonRole.AcceptRole)
        self._save.setObjectName("presetSaveButton")
        self._save.setDefault(True)
        self._buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        self._buttons.accepted.connect(self._on_accept)
        self._buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addSpacing(6)
        layout.addWidget(name_label)
        layout.addWidget(self._edit)
        layout.addWidget(self._message)
        layout.addStretch(1)
        layout.addWidget(self._buttons)
        self.setMinimumWidth(420)

        self._edit.textChanged.connect(self._update)
        self._update()

    # -- what the operator sees ------------------------------------------- #

    @property
    def line_edit(self) -> QLineEdit:
        return self._edit

    @property
    def save_button(self) -> QPushButton:
        return self._save

    def message(self) -> str:
        """The line under the name: a refusal, the replace question or ''."""
        return self._message.text()

    def set_name(self, text: str) -> None:
        self._edit.setText(text)

    def name(self) -> str:
        return self._edit.text().strip()

    def replacing(self) -> bool:
        """The name is an existing user preset's and Replace was pressed."""
        return self._replacing

    def _update(self, _text: str = "") -> None:
        text = self._edit.text()
        refused = self._refusal(text)
        existing = None if refused is not None else self._existing(text)
        if refused is not None:
            colour = palette.TAGLINE_GREY if not text.strip() else palette.REQUIRED_LABEL
            self._show(refused, colour)
        elif existing is not None:
            self._show("“{0}” is already one of your presets. {1}".format(existing, REPLACE_IT),
                       palette.INK)
        else:
            self._show("", palette.INK)
        self._save.setText(REPLACE if existing is not None else SAVE)
        self._save.setEnabled(refused is None)

    def _show(self, text: str, colour: str) -> None:
        self._message.setText(text)
        self._message.setStyleSheet("color: {0};".format(colour))
        self._message.setVisible(bool(text))

    def _on_accept(self) -> None:
        text = self._edit.text()
        if self._refusal(text) is not None:
            return                              # Enter with a refused name: nothing happens
        self._replacing = self._existing(text) is not None
        self.accept()


class DeletePresetDialog(QDialog):
    """Lists the action's user presets; Delete asks for confirmation, then
    accepts with :meth:`chosen` set."""

    def __init__(self, presets: Sequence[UserPreset], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(DELETE_TITLE)
        self._chosen: str | None = None
        intro = QLabel("Choose one of your presets to delete:", self)
        self._list = QListWidget(self)
        self._list.setObjectName("presetDeleteList")
        self._list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        for preset in presets:
            item = QListWidgetItem(preset.name)
            item.setData(Qt.ItemDataRole.UserRole, preset.name)
            if not preset.usable:
                item.setForeground(QBrush(QColor(palette.TAGLINE_GREY)))
                item.setToolTip(not_fitting_tip(preset))
            self._list.addItem(item)
        self._buttons = QDialogButtonBox(self)
        self._delete = self._buttons.addButton("Delete", QDialogButtonBox.ButtonRole.DestructiveRole)
        self._delete.setObjectName("presetDeleteButton")
        self._delete.setEnabled(False)
        self._buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        self._delete.clicked.connect(self._on_delete)
        self._buttons.rejected.connect(self.reject)
        self._list.currentItemChanged.connect(lambda *_: self._delete.setEnabled(self.selected() is not None))
        self._list.itemDoubleClicked.connect(lambda _item: self._on_delete())

        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addWidget(self._list, 1)
        layout.addWidget(self._buttons)
        self.setMinimumWidth(380)

    @property
    def list_widget(self) -> QListWidget:
        return self._list

    @property
    def delete_button(self) -> QPushButton:
        return self._delete

    def names(self) -> list[str]:
        return [self._list.item(row).data(Qt.ItemDataRole.UserRole) for row in range(self._list.count())]

    def select(self, name: str) -> None:
        for row in range(self._list.count()):
            if self._list.item(row).data(Qt.ItemDataRole.UserRole) == name:
                self._list.setCurrentRow(row)
                return
        raise ValueError("no preset {0!r} in the list".format(name))

    def selected(self) -> "str | None":
        item = self._list.currentItem()
        return None if item is None else item.data(Qt.ItemDataRole.UserRole)

    def chosen(self) -> "str | None":
        """The preset to delete, once confirmed (``None`` before)."""
        return self._chosen

    def confirm(self, name: str) -> bool:
        """Asks "Delete your preset “<name>”?"; Cancel is the default."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(DELETE_TITLE)
        box.setTextFormat(Qt.TextFormat.PlainText)      # the name is free text, never markup
        box.setText("Delete your preset “{0}”? This cannot be undone.".format(name))
        delete = box.addButton("Delete", QMessageBox.ButtonRole.DestructiveRole)
        keep = box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(keep)
        box.setEscapeButton(keep)
        box.exec()
        return box.clickedButton() is delete

    def _on_delete(self) -> None:
        name = self.selected()
        if name is None or not self.confirm(name):
            return
        self._chosen = name
        self.accept()
