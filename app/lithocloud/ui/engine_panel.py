"""Center zone: engine list -> action picker -> auto-form -> input pickers -> Run.

Everything here is generated from manifests and params files - engine screens
are never hand-written (architecture section 5).

The form remembers (amendment A5, 2026-11-21; architecture section 18): a
rebuild of the action on screen - a finished run, an artifact refresh - shows
exactly what was there, and each action's last state is kept per project in
``<workspace>/.lithocloud/form_state.json`` (``core.form_state``), saved when
Run is pressed, when the action is left and when the project closes. Nothing
re-applies the default preset or the params defaults unless the operator asks
('Reset to preset' / 'Reset form', or a pick in the Preset combo).

The engine's own check before a run (amendment A11, 2026-11-25): for an
action that declares ``preflight``, Run - after the unchosen inputs, the
params check and the required rule of A13 - runs the engine's check
(``ui/engine_command.py``) without freezing the window: a busy line beside
Run with a Cancel, the panel locked meanwhile, a finished job's refresh of
the form held back until the check is over. Errors stop the run; warnings
are asked about, with the engine's one-click fixes; a clean check starts the
run at once; a check that could not run says why and offers Run anyway. The
run then starts exactly as before, with the values that were checked.
"Preview config" runs the same check and shows the config file it names,
read-only, with Export (``ui/config_view.py``). "Import..." hands a file to
the engine's ``import_config`` command and applies the values it returns as
a whole new form, like a preset - or shows its refusal, changing nothing.

User presets (amendment A12, 2026-11-27; docs/specs/shell-user-presets.md):
in the Preset row, "Save as preset…" keeps the whole form (every field,
hidden ones included) under a name the operator chooses, in
``<workspace>/presets/<engine>/<action>.json`` (``core.user_presets``);
the list shows the engine's presets, a separator, then the user presets by
name - one that no longer fits greyed, its reasons in the tooltip, never
chosen, never disabling Run; "Delete…" removes one. A chosen user preset
applies all its values; its base engine preset stays the one in effect:
:meth:`EnginePanel.current_preset` names it, so params.json, the
pre-flight, the import, the evidence command, the run folder and
visible_when get exactly what they get for that engine preset. Only the
run manifest and the form state name the user preset
(:meth:`EnginePanel.current_user_preset`).
"""

from __future__ import annotations

import dataclasses
import sys
from typing import Any, Callable

from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from lithocloud.core import (
    Action,
    ActionState,
    Artifact,
    CheckWarning,
    Engine,
    FormStateError,
    FormStateStore,
    IOSpec,
    ParamsError,
    PreflightResult,
    PresetSpec,
    PresetsError,
    UserPreset,
    UserPresetFile,
    UserPresetsError,
    action_key,
    artifact_entry,
    delete_user_preset,
    entry_target,
    file_entry,
    load_params,
    load_presets,
    name_problem,
    new_user_preset,
    preset_values,
    purge_stale_check_dirs,
    read_user_presets,
    restore_preset,
    restore_values,
    save_user_preset,
    usable_input_entries,
    user_preset_line,
    user_presets_path,
)

from .check_dialogs import BusyLine, PreflightDialog, TextsDialog
from .config_view import ConfigView
from .engine_cards import ENGINE_ROLE, ICON_PATH_ROLE, configure_card_view
from .engine_command import CommandOutcome, EngineCommand, used_inputs, uses_params_file
from .input_files import ExternalFile, dialog_filter, is_expected_extension
from .job_runner import JobRequest
from . import palette
from .elided_label import ElidedLabel
from .param_form import ParamForm
from .preset_dialogs import DeletePresetDialog, SavePresetDialog, not_fitting_tip

#: Amendment A12 (2026-11-27): the user presets' buttons in the Preset row
SAVE_AS_PRESET = "Save as preset…"
DELETE_PRESET = "Delete…"
#: the combo item role holding a user preset's name (an engine preset's item
#: holds its name as the item data, as since A4; a user preset's item none)
USER_PRESET_ROLE = int(Qt.ItemDataRole.UserRole) + 1
#: the tooltip of the two buttons without a project to keep presets in
NO_PROJECT_TIP = "Open a project: your presets are kept in it."

#: Amendment A13 (2026-11-24): the line beside Run when a required field is
#: empty - at most this many labels, then "+ n more"
FILL_FIRST = "Fill first: "
FILL_FIRST_LABELS = 3
FILL_IT = "Fill it"
RUN_ANYWAY = "Run anyway"

#: Amendment A11 (2026-11-25): the busy line beside Run while an engine
#: command runs, per kind of call
BUSY_TEXTS = {
    "preflight": "Checking before the run...",
    "preview": "Preparing the config preview...",
    "import": "Reading the config file...",
}
#: at most this many of a failed command's last output lines go to the log
LOG_OUTPUT_LINES = 40
PREVIEW_CONFIG = "Preview config"
IMPORT = "Import..."

_NONE_LABEL = "(none)"


class _InputPicker(QWidget):
    """One input slot: compatible artifacts + a Browse button (amendment A1).

    A file chosen from disk becomes an :class:`ExternalFile` entry alongside
    the artifacts, so the two can be mixed freely in a ``multiple`` slot. The
    raw file is never copied or modified - only its absolute path is used.
    """

    #: emitted when the chosen value changes, so the panel can re-check it
    changed = Signal()

    def __init__(
        self,
        slot: IOSpec,
        artifacts: list[Artifact],
        *,
        browse_dir_provider=None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.slot = slot
        self._compatible = [a for a in artifacts if a.type == slot.type]
        self._browse_dir_provider = browse_dir_provider

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self._combo: QComboBox | None = None
        self._list: QListWidget | None = None
        self._available: QComboBox | None = None

        if slot.multiple:
            # An ORDERED list of chosen inputs (2026-09-21): row numbers are
            # shown, rows can be moved up/down and removed, and the order is
            # the order values() returns - the ricp plug numbers align scans
            # 1..N from it. Artifacts are added from a combo; browsed files
            # are appended by Browse.
            column = QVBoxLayout()
            column.setContentsMargins(0, 0, 0, 0)
            pick = QHBoxLayout()
            available = QComboBox(self)
            for artifact in self._compatible:
                available.addItem(artifact.artifact_id, userData=artifact)
            available.setToolTip("compatible artifacts in this project")
            self._available = available
            add = QPushButton("Add", self)
            add.setToolTip("append the chosen artifact as the next row")
            add.clicked.connect(self._add_available)
            pick.addWidget(available, stretch=1)
            pick.addWidget(add)
            column.addLayout(pick)

            box = QListWidget(self)
            box.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
            box.setMaximumHeight(120)
            self._list = box
            row = QHBoxLayout()
            row.addWidget(box, stretch=1)
            buttons = QVBoxLayout()
            for text, handler, tip in (
                ("Up", self._move_up, "move the selected row one place earlier"),
                ("Down", self._move_down, "move the selected row one place later"),
                ("Remove", self._remove_current, "drop the selected row"),
            ):
                button = QPushButton(text, self)
                button.setToolTip(tip)
                button.clicked.connect(handler)
                buttons.addWidget(button)
            buttons.addStretch(1)
            row.addLayout(buttons)
            column.addLayout(row)
            layout.addLayout(column, stretch=1)
        else:
            combo = QComboBox(self)
            if slot.optional:
                combo.addItem(_NONE_LABEL, userData=None)
            for artifact in self._compatible:
                combo.addItem(artifact.artifact_id, userData=artifact)
                combo.setItemData(
                    combo.count() - 1, artifact.artifact_id, Qt.ItemDataRole.ToolTipRole
                )
            combo.currentIndexChanged.connect(self.changed)
            self._combo = combo
            layout.addWidget(combo, stretch=1)

        browse = QPushButton("Browse...", self)
        browse.setToolTip(
            "Choose {0} file(s) from disk. The file is used where it is - "
            "never copied or modified.".format(slot.type)
            if slot.multiple
            else "Choose a {0} file from disk. The file is used where it is - "
            "never copied or modified.".format(slot.type)
        )
        browse.clicked.connect(self._browse)
        layout.addWidget(browse)

    # ------------------------------------------------------------------ #

    @staticmethod
    def _artifact_item(artifact: Artifact) -> QListWidgetItem:
        item = QListWidgetItem(artifact.artifact_id)
        item.setData(Qt.ItemDataRole.UserRole, artifact)
        item.setToolTip(artifact.artifact_id)
        return item

    @staticmethod
    def _file_label(external: ExternalFile) -> str:
        return "[file] {0}".format(external.display_name)

    def _start_dir(self) -> str:
        if self._browse_dir_provider is not None:
            folder = self._browse_dir_provider()
            if folder:
                return str(folder)
        return ""

    def _browse(self) -> None:
        caption = "Choose {0} file{1} for '{2}'".format(
            self.slot.type, "s" if self.slot.multiple else "", self.slot.key
        )
        file_filter = dialog_filter(self.slot.type)

        if self.slot.multiple:
            paths, _ = QFileDialog.getOpenFileNames(
                self, caption, self._start_dir(), file_filter
            )
        else:
            path, _ = QFileDialog.getOpenFileName(
                self, caption, self._start_dir(), file_filter
            )
            paths = [path] if path else []

        chosen = [ExternalFile(Path(p)) for p in paths if p]
        if not chosen:
            return

        for external in chosen:
            self._add_external(external)
        self.browsed_dir = chosen[-1].path.parent
        self.changed.emit()

    # -- ordered multi-input rows ------------------------------------------- #

    def _add_row(self, value: "Artifact | ExternalFile") -> None:
        assert self._list is not None
        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, value)
        item.setToolTip(
            str(value.path) if isinstance(value, ExternalFile) else value.artifact_id
        )
        self._list.addItem(item)
        self._renumber()
        self._list.setCurrentItem(item)

    def _renumber(self) -> None:
        """Row text = '<n>. <name>' - the number IS the input's position."""
        assert self._list is not None
        for row in range(self._list.count()):
            item = self._list.item(row)
            data = item.data(Qt.ItemDataRole.UserRole)
            name = (
                self._file_label(data) if isinstance(data, ExternalFile) else data.artifact_id
            )
            item.setText("{0}.  {1}".format(row + 1, name))

    def rows(self) -> list:
        """The chosen inputs, in order (Artifact | ExternalFile each)."""
        if self._list is None:
            return []
        return [
            self._list.item(r).data(Qt.ItemDataRole.UserRole)
            for r in range(self._list.count())
        ]

    def row_labels(self) -> list[str]:
        return [self._list.item(r).text() for r in range(self._list.count())] if self._list else []

    def _add_available(self) -> None:
        if self._available is None or self._available.currentData() is None:
            return
        self._add_row(self._available.currentData())
        self.changed.emit()

    def _move(self, delta: int) -> None:
        assert self._list is not None
        row = self._list.currentRow()
        target = row + delta
        if row < 0 or not (0 <= target < self._list.count()):
            return
        item = self._list.takeItem(row)
        self._list.insertItem(target, item)
        self._renumber()
        self._list.setCurrentRow(target)
        self.changed.emit()

    def _move_up(self) -> None:
        self._move(-1)

    def _move_down(self) -> None:
        self._move(+1)

    def _remove_current(self) -> None:
        assert self._list is not None
        row = self._list.currentRow()
        if row < 0:
            return
        self._list.takeItem(row)
        self._renumber()
        self.changed.emit()

    def move_row(self, row: int, delta: int) -> None:
        """Programmatic reorder (tests, presets)."""
        assert self._list is not None
        self._list.setCurrentRow(row)
        self._move(delta)

    def _add_external(self, external: ExternalFile, *, select: bool = True) -> None:
        label = self._file_label(external)
        if self._list is not None:
            self._add_row(external)  # appended as the next numbered row
        else:
            assert self._combo is not None
            self._combo.addItem(label, userData=external)
            index = self._combo.count() - 1
            self._combo.setItemData(index, str(external.path), Qt.ItemDataRole.ToolTipRole)
            if select:
                self._combo.setCurrentIndex(index)

    # -- remembered state (amendment A5) --------------------------------------- #

    def artifact(self, artifact_id: str) -> "Artifact | None":
        """The compatible artifact with this id in the current project, if any."""
        for artifact in self._compatible:
            if artifact.artifact_id == artifact_id:
                return artifact
        return None

    def left_empty(self) -> bool:
        """True for a single slot that offers something but shows no choice:
        an optional slot at "(none)", or a required slot left without a
        selection. (A slot with nothing to offer is not 'left' empty.)"""
        return (
            self._combo is not None
            and self._combo.count() > 0
            and self._combo.currentData() is None
        )

    def set_state(
        self, offered: "list[ExternalFile]", value: Any, *, keep_empty: bool = False
    ) -> None:
        """Show exactly *value* (programmatic; the panel restores a slot with it).

        *offered* are browsed files to keep in a single slot's combo whether
        chosen or not. *value* is an Artifact, an ExternalFile, the ORDERED
        list of either for a ``multiple`` slot, or ``None`` / ``[]`` for
        nothing chosen.

        With nothing to show - no *value*, or a value that is not on offer -
        an optional single slot shows "(none)". A required one stays EMPTY
        when a choice was remembered for it (*keep_empty*, or a value that is
        not on offer): putting another artifact in its place would launch a
        run on an input the operator did not choose. Only a slot nothing was
        ever recorded for takes its first entry, as a fresh picker does.
        """
        if self._list is not None:
            rows = value if isinstance(value, list) else ([] if value is None else [value])
            self._list.clear()
            for row in rows:
                self._add_row(row)
            return

        assert self._combo is not None
        chosen = value[0] if isinstance(value, list) and value else value
        if isinstance(chosen, list):
            chosen = None
        have = {str(external.path) for external in self.externals()}
        wanted = list(offered) + ([chosen] if isinstance(chosen, ExternalFile) else [])
        for external in wanted:
            if str(external.path) not in have:
                self._add_external(external, select=False)
                have.add(str(external.path))
        target = _value_id(chosen)
        for index in range(self._combo.count()):
            if _value_id(self._combo.itemData(index)) == target:
                self._combo.setCurrentIndex(index)       # the choice, or "(none)" for no choice
                return
        if chosen is None and not keep_empty:
            if self._combo.count():
                self._combo.setCurrentIndex(0)           # a fresh required slot: its first entry
            return
        # nothing to show for a remembered choice: "(none)" in an optional
        # slot, no selection at all in a required one
        none_index = next(
            (i for i in range(self._combo.count()) if self._combo.itemData(i) is None), -1
        )
        self._combo.setCurrentIndex(none_index)

    # ------------------------------------------------------------------ #

    def externals(self) -> list[ExternalFile]:
        """Every browsed file currently offered by this row (selected or not)."""
        out: list[ExternalFile] = []
        if self._list is not None:
            for row in range(self._list.count()):
                data = self._list.item(row).data(Qt.ItemDataRole.UserRole)
                if isinstance(data, ExternalFile):
                    out.append(data)
        elif self._combo is not None:
            for index in range(self._combo.count()):
                data = self._combo.itemData(index)
                if isinstance(data, ExternalFile):
                    out.append(data)
        return out

    def set_value(self, value: Any) -> None:
        wanted = value if isinstance(value, list) else [value]
        wanted = [v for v in wanted if v is not None]
        if not wanted:
            return

        if self._list is not None:
            # rebuild the ordered rows exactly as given, resolving artifacts
            # against the current project by id so a refreshed artifact list
            # keeps the same choice
            by_id = {a.artifact_id: a for a in self._compatible}
            self._list.clear()
            for v in wanted:
                if isinstance(v, Artifact):
                    v = by_id.get(v.artifact_id, v)
                self._add_row(v)
        elif self._combo is not None:
            wanted_ids = {_value_id(v) for v in wanted}
            for index in range(self._combo.count()):
                if _value_id(self._combo.itemData(index)) in wanted_ids:
                    self._combo.setCurrentIndex(index)
                    return

    def value(self) -> Any:
        """Artifact | ExternalFile | ORDERED list of either | None."""
        if self._list is not None:
            return self.rows()
        assert self._combo is not None
        return self._combo.currentData()

    def is_satisfied(self) -> bool:
        value = self.value()
        if self.slot.optional:
            return True
        if self.slot.multiple:
            return bool(value)
        return value is not None

    def unexpected_extensions(self) -> list[str]:
        """Browsed files whose extension is unusual for this slot's type.

        A warning only: the All-files option exists on purpose (approved
        2026-08-27), so an odd-but-valid extension must never block a run.
        """
        value = self.value()
        chosen = value if isinstance(value, list) else [value]
        return [
            item.path.name
            for item in chosen
            if isinstance(item, ExternalFile)
            and not is_expected_extension(item.path, self.slot.type)
        ]


def _value_id(value: Any) -> str | None:
    if isinstance(value, Artifact):
        return value.artifact_id
    if isinstance(value, ExternalFile):
        return str(value.path)
    return None


#: a slot the form state has no record of (None is a slot recorded as empty)
_ABSENT = object()


def _exists(external: ExternalFile) -> bool:
    try:
        return external.path.is_file()
    except (OSError, ValueError):
        return False


def _refreshed(picker: "_InputPicker", value: Any) -> Any:
    """*value* (a picker's value before a rebuild) with each artifact replaced
    by the one of the same id in the refreshed project; an artifact that is no
    longer there keeps its old object, so an ordered list keeps its rows."""
    if isinstance(value, list):
        return [_refreshed(picker, item) for item in value]
    if isinstance(value, Artifact):
        return picker.artifact(value.artifact_id) or value
    return value


def _input_entry(value: Any) -> Any:
    """A picker's value as the form state stores it (``core.form_state``):
    ``{"artifact": id}`` / ``{"file": path}``, the ordered list of those for a
    ``multiple`` slot, ``None`` when nothing is chosen."""
    if isinstance(value, Artifact):
        return artifact_entry(value.artifact_id)
    if isinstance(value, ExternalFile):
        return file_entry(value.path)
    if isinstance(value, list):
        entries = [_input_entry(item) for item in value]
        entries = [entry for entry in entries if entry is not None]
        return entries or None
    return None


class EnginePanel(QWidget):
    """Engine list, action picker, generated form, input pickers, Run button."""

    run_requested = Signal(object)  # JobRequest

    #: emitted with the folder of the most recently browsed file, so the
    #: window can remember it per project (amendment A1).
    browsed_dir_changed = Signal(object)  # Path

    #: a line for the log: the form state could not be saved (amendment A5)
    form_state_message = Signal(str)

    #: A11: a line for the log - a pre-flight's notes, a failed command's output
    log_message = Signal(str)
    #: A11: an engine command started (its kind) / its outcome was handled
    command_started = Signal(str)
    command_finished = Signal(object)  # CommandOutcome

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._engines: list[Engine] = []
        #: A6: the safety switch, as the main window passes it (off here)
        self._console_for_prompts = lambda: False
        self._artifacts: list[Artifact] = []
        self._form: ParamForm | None = None
        self._pickers: dict[str, _InputPicker] = {}
        # -- the form remembers (amendment A5) --------------------------------
        #: where each action's last state is kept; memory only until the main
        #: window binds the project's store (set_form_state_store)
        self._store: FormStateStore = FormStateStore(None)
        #: "<engine>/<action>" and the Action of the detail on screen
        self._shown_key: str | None = None
        self._shown_action: Action | None = None
        #: slot key -> the stored entry of a slot whose artifact is not in the
        #: project (yet): kept until the operator changes that slot
        self._pending_inputs: dict[str, Any] = {}
        #: slot keys recorded as empty (or whose remembered file is gone): they
        #: stay empty - no other entry takes their place - until the operator
        #: changes the slot. Kept here because a combo with nothing to offer
        #: yet cannot show that it was left empty.
        self._empty_slots: set[str] = set()
        #: action key -> slot key -> the browsed files its combo offered, chosen
        #: or not. This session only: the file records what was chosen.
        self._offered: dict[str, dict[str, list[ExternalFile]]] = {}
        #: action key -> what was typed but not added in its list fields (the
        #: X / Y / Z and index boxes). This session only.
        self._entries: dict[str, dict[str, Any]] = {}
        #: True while a remembered state is being applied (not operator edits)
        self._restoring = False
        self._state_note: QLabel | None = None
        self._note_text = ""
        self._reset_button: QPushButton | None = None
        #: last folder a file dialog was used in; seeded by the main window
        self._last_browse_dir: Path | None = None
        #: the preset row (amendment A4) - only for an action that declares presets
        self._presets: PresetSpec | None = None
        self._presets_broken = False
        self._preset_combo: QComboBox | None = None
        self._preset_status: QLabel | None = None
        self._preset_warning: QLabel | None = None
        self._preset_modified = False
        # -- user presets (amendment A12) -------------------------------------
        #: the engine preset in effect: the chosen one, or the chosen user
        #: preset's base - what every engine side receives
        self._base_preset: str | None = None
        #: the chosen user preset (None while an engine preset is chosen)
        self._user_preset: UserPreset | None = None
        #: the action's user presets file as read (None without a project)
        self._user_file: UserPresetFile | None = None
        self._preset_engine: Engine | None = None
        self._user_note: QLabel | None = None
        self._save_preset_button: QPushButton | None = None
        self._delete_preset_button: QPushButton | None = None
        self._save_dialog: SavePresetDialog | None = None
        self._delete_dialog: DeletePresetDialog | None = None
        #: the problems of user presets files already logged (once each)
        self._logged_user_problems: set[str] = set()
        # -- the engine's own commands (amendment A11) -------------------------
        #: the project's workspace (scratch folders go in it) and the python a
        #: command runs with - both bound by the main window
        self._workspace: Path | None = None
        self._python: Callable[[], str] = lambda: sys.executable
        #: the one engine command running now
        self._command: EngineCommand | None = None
        #: a Run whose pre-flight is in progress: the request that was
        #: checked (re-built after a fix) and the notes on the inputs
        self._flow: dict[str, Any] | None = None
        self._preflight_dialog: PreflightDialog | None = None
        self._config_view: ConfigView | None = None
        #: the file being imported, and the dialog of an import's notes or refusal
        self._import_file: Path | None = None
        self._import_dialog: TextsDialog | None = None
        #: set_artifacts while a command or its dialog was open: the rebuild
        #: waits until the flow is over, so the form being checked stays put
        self._rebuild_pending = False

        self._engine_list = QListWidget(self)
        configure_card_view(self._engine_list)  # A3: rounded cards, same widget
        self._engine_list.currentRowChanged.connect(self._on_engine_changed)

        self._action_combo = QComboBox(self)
        self._action_combo.currentIndexChanged.connect(self._on_action_changed)

        self._detail_host = QWidget(self)
        self._detail_layout = QVBoxLayout(self._detail_host)
        self._detail_layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setWidget(self._detail_host)
        self._scroll = scroll

        self._status = QLabel("", self)
        self._status.setTextFormat(Qt.TextFormat.PlainText)    # A11: it may carry an engine's text
        self._status.setWordWrap(True)

        self._run_button = QPushButton("Run", self)
        self._run_button.clicked.connect(self._on_run)
        # A13: "Fill first: ..." beside Run, while a required field is empty
        self._fill_line = ElidedLabel("", self)
        self._fill_line.setStyleSheet("color: {0};".format(palette.REQUIRED_LABEL))
        self._fill_line.setVisible(False)
        # A11: "Checking before the run..." and its Cancel, while a command runs
        self._busy = BusyLine("", self)
        self._busy.setObjectName("commandBusy")
        self._busy.setVisible(False)
        self._busy_cancel = QPushButton("Cancel", self)
        self._busy_cancel.setObjectName("commandCancel")
        self._busy_cancel.setToolTip("Stop the engine's command; nothing starts.")
        self._busy_cancel.setVisible(False)
        self._busy_cancel.clicked.connect(self.cancel_command)
        # A11: the engine's own commands, above Run - shown for an action
        # that declares them
        self._preview_button = QPushButton(PREVIEW_CONFIG, self)
        self._preview_button.setObjectName("previewConfig")
        self._preview_button.setToolTip(
            "Run the engine's check and show the config a run would get, read-only."
        )
        self._preview_button.setVisible(False)
        self._preview_button.clicked.connect(self.preview_config)
        self._import_button = QPushButton(IMPORT, self)
        self._import_button.setObjectName("importConfig")
        self._import_button.setToolTip(
            "Read a config file with the engine and fill the form from it, like a preset."
        )
        self._import_button.setVisible(False)
        self._import_button.clicked.connect(self.import_config)
        tools_row = QHBoxLayout()
        tools_row.setContentsMargins(0, 0, 0, 0)
        tools_row.addStretch(1)
        tools_row.addWidget(self._import_button)
        tools_row.addWidget(self._preview_button)
        self._tools_row = tools_row
        run_row = QHBoxLayout()
        run_row.setContentsMargins(0, 0, 0, 0)
        run_row.addWidget(self._fill_line, 3)
        run_row.addWidget(self._busy, 3)
        run_row.addWidget(self._busy_cancel)
        run_row.addWidget(self._run_button, 2)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel("Engines"))
        layout.addWidget(self._engine_list, stretch=1)
        layout.addWidget(QLabel("Action"))
        layout.addWidget(self._action_combo)
        layout.addWidget(scroll, stretch=2)
        layout.addWidget(self._status)
        layout.addLayout(tools_row)
        layout.addLayout(run_row)

        self._refresh_run_enabled()

    # -- population --------------------------------------------------------- #

    def set_engines(self, engines: list[Engine]) -> None:
        self._engines = list(engines)
        self._engine_list.clear()
        for engine in engines:
            # the text stays for accessibility/search; the card paints itself
            item = QListWidgetItem("{0}  ({1})".format(engine.name, engine.version))
            item.setData(ENGINE_ROLE, engine)
            item.setData(ICON_PATH_ROLE, str(engine.icon_path) if engine.icon_path else "")
            if engine.description:
                item.setToolTip(engine.description)
            self._engine_list.addItem(item)
        if engines:
            self._engine_list.setCurrentRow(0)
        else:
            self._rebuild_detail()

    def set_artifacts(self, artifacts: list[Artifact]) -> None:
        """Refresh the pickers after the project's artifacts changed.

        The detail is rebuilt and shows exactly what it showed before
        (amendment A5): every field value, the preset and its "(modified)"
        status, and every input slot - a run finishing must not silently
        discard what the operator set for the next one.
        """
        self._artifacts = list(artifacts)
        if self._flow_active():
            # A11: the form a check is about stays as it is until the check
            # (or its dialog) is over - then it is rebuilt
            self._rebuild_pending = True
            return
        self._rebuild_detail()

    # -- the engine's own commands (amendment A11) ----------------------------- #

    def set_workspace(self, workspace: "Path | str | None") -> None:
        """The project's workspace: a command's scratch folder goes in its
        ``.lithocloud/checks``. Folders a crash left there are removed once
        they are a day old."""
        self._workspace = Path(workspace) if workspace else None
        if self._workspace is not None:
            purge_stale_check_dirs(self._workspace)

    def set_python(self, python: "Callable[[], str] | str") -> None:
        """The python a command runs with - the run's ``{python}``; a
        callable is asked at each call."""
        self._python = python if callable(python) else (lambda value=str(python): value)

    @property
    def command(self) -> "EngineCommand | None":
        """The engine command running now, or None."""
        return self._command

    @property
    def preflight_dialog(self) -> "PreflightDialog | None":
        return self._preflight_dialog

    @property
    def config_view(self) -> "ConfigView | None":
        """The config view on show, or None."""
        return self._config_view

    @property
    def import_dialog(self) -> "TextsDialog | None":
        """The dialog of an import's notes or refusal on show, or None."""
        return self._import_dialog

    def busy_text(self) -> str:
        """The busy line beside Run ('' when no command runs)."""
        return self._busy.text() if not self._busy.isHidden() else ""

    def cancel_command(self) -> None:
        """Cancel the command running now (the busy line's Cancel)."""
        if self._command is not None:
            self._command.cancel()

    def shutdown(self) -> None:
        """The window is closing: stop a running command (its process tree)
        and remove its folder; close the check's dialog. Nothing starts."""
        self._flow = None
        command, self._command = self._command, None
        if command is not None:
            command.abandon()
        dialog, self._preflight_dialog = self._preflight_dialog, None
        if dialog is not None:
            dialog.reject()
        view, self._config_view = self._config_view, None
        if view is not None:
            view.reject()
        notes, self._import_dialog = self._import_dialog, None
        if notes is not None:
            notes.reject()
        for preset_dialog in (self._save_dialog, self._delete_dialog):
            if preset_dialog is not None:
                preset_dialog.reject()           # A12: nothing is saved or deleted

    def _flow_active(self) -> bool:
        # A12: a user preset's dialog counts too - the form it is about
        # stays as it is until the dialog is over
        return (self._command is not None or self._preflight_dialog is not None
                or self._save_dialog is not None or self._delete_dialog is not None)

    def _end_flow(self) -> None:
        """A command or its dialog is over: a refresh held back runs now,
        keeping the line the outcome just wrote (review PANEL-2)."""
        if self._rebuild_pending and not self._flow_active():
            self._rebuild_pending = False
            status = self._status.text()
            self._rebuild_detail()
            if not self._status.text():
                self._status.setText(status)

    def _set_busy(self, kind: "str | None") -> None:
        busy = kind is not None
        self._busy.set_text(BUSY_TEXTS.get(kind or "", ""))
        self._busy.setVisible(busy)
        self._busy_cancel.setVisible(busy)
        # the containers, not their children: a widget rebuilt meanwhile
        # comes up locked too
        self._engine_list.setEnabled(not busy)
        self._action_combo.setEnabled(not busy)
        self._scroll.setEnabled(not busy)
        self._refresh_run_enabled()

    def _start_command(
        self,
        kind: str,
        engine: Engine,
        action: Action,
        *,
        params: "dict[str, Any] | None",
        preset: "str | None",
        inputs: "dict[str, Any]",
        json_file: "Path | str | None" = None,
    ) -> None:
        """Start one engine command; its outcome comes to _on_command_finished."""
        command = EngineCommand(
            engine,
            action,
            kind,
            workspace=self._workspace,
            python=self._python(),
            spec=self._form.spec if self._form is not None else None,
            params=params,
            preset=preset,
            inputs=JobRequest(engine=engine, action=action, inputs=inputs).input_paths(),
            json_file=json_file,
            parent=self,
        )
        command.finished.connect(lambda outcome, c=command: self._on_command_finished(c, outcome))
        self._command = command
        self._set_busy(kind)
        self.command_started.emit(kind)
        command.start()

    def _on_command_finished(self, command: EngineCommand, outcome: CommandOutcome) -> None:
        if command is not self._command:
            return                       # abandoned, or a cancelled call ending late
        self._command = None
        command.deleteLater()
        self._set_busy(None)
        if outcome.status == "failed":
            self._log_failure(outcome)
        try:
            if outcome.kind == "preflight":
                self._on_preflight_outcome(outcome)
            elif outcome.kind == "preview":
                self._on_preview_outcome(outcome)
            else:
                self._on_import_outcome(outcome)
        finally:
            self.command_finished.emit(outcome)
            self._end_flow()

    def _log_failure(self, outcome: CommandOutcome) -> None:
        what = {"preflight": "the check before the run", "preview": "the config preview",
                "import": "the import"}[outcome.kind]
        self.log_message.emit("{0} could not run: {1}".format(what, outcome.reason))
        for line in outcome.output.splitlines()[-LOG_OUTPUT_LINES:]:
            self.log_message.emit(line)

    def _command_values(self, action: Action, kind: str) -> "tuple[dict[str, Any] | None, dict[str, Any]] | None":
        """What a Preview or Import command needs, or None (said in the
        status line) - only what its template uses (Mohammad, 2026-11-25):
        an input it names, unless optional; the form's values when it writes
        {params_file}, so the form must pass its check. A13 never stops it."""
        names = used_inputs(action, kind)
        for key, picker in self._pickers.items():
            if key in names and not picker.is_satisfied():
                self._status.setText("Choose an artifact or a file for input {0!r} first.".format(key))
                return None
        inputs = {
            key: picker.value()
            for key, picker in self._pickers.items()
            if key in names and picker.value() not in (None, [])
        }
        params = None
        if uses_params_file(action, kind):
            params = self._params_or_report()
            if params is None:
                return None
        return params, inputs

    # -- the config view (A11) ------------------------------------------------- #

    def preview_config(self) -> None:
        """'Preview config': the engine's check, then its config read-only."""
        engine, action = self.current_engine(), self.current_action()
        if engine is None or action is None or not action.preflight or self._flow_active():
            return
        prepared = self._command_values(action, "preview")
        if prepared is None:
            return
        params, inputs = prepared
        preset = self.current_preset()
        self._status.setText("")
        self._start_command(
            "preview", engine, action, params=params,
            preset=preset[0] if preset else None, inputs=inputs,
        )

    def _on_preview_outcome(self, outcome: CommandOutcome) -> None:
        if outcome.status == "cancelled":
            self._status.setText("The config preview was cancelled.")
            return
        if outcome.status == "failed":
            self._status.setText("The config preview could not run: {0}".format(outcome.reason))
            return
        action = self.current_action()
        view = ConfigView(
            action.label if action is not None else "",
            self._fitted(outcome.result),         # as Run would offer the fixes
            outcome.config_bytes,
            outcome.config_note,
            start_dir=self._last_browse_dir,
            parent=self,
        )
        view.finished.connect(lambda _code, v=view: self._on_config_view_closed(v))
        self._config_view = view
        view.open()

    def _on_config_view_closed(self, view: ConfigView) -> None:
        if view is self._config_view:
            self._config_view = None
        view.deleteLater()

    # -- import (A11) ------------------------------------------------------------ #

    def import_config(self) -> None:
        """'Import...': pick a file, let the engine read it, apply what it
        returns as a whole new form (like choosing a preset) - or show the
        engine's refusal, changing nothing."""
        engine, action = self.current_engine(), self.current_action()
        if engine is None or action is None or not action.import_config or self._flow_active():
            return
        if self._form is None:
            return
        prepared = self._command_values(action, "import")
        if prepared is None:
            return
        start = str(self._last_browse_dir) if self._last_browse_dir else ""
        path, _ = QFileDialog.getOpenFileName(
            self, "Import a config into '{0}'".format(action.label), start, "JSON files (*.json);;All files (*)"
        )
        if not path:
            return
        params, inputs = prepared
        preset = self.current_preset()
        self._import_file = Path(path)
        self._status.setText("")
        self._start_command(
            "import", engine, action, params=params,
            preset=preset[0] if preset else None, inputs=inputs, json_file=self._import_file,
        )

    def _on_import_outcome(self, outcome: CommandOutcome) -> None:
        name = self._import_file.name if self._import_file is not None else "the file"
        action = self.current_action()
        label = action.label if action is not None else ""
        if outcome.status == "cancelled":
            self._status.setText("The import was cancelled - nothing changed.")
            return
        if outcome.status == "failed":
            self._status.setText("The import could not run: {0} - nothing changed.".format(outcome.reason))
            return
        result = outcome.result
        if result.error is not None:
            # the engine's own refusal, unchanged
            self._status.setText("The engine refused {0} - nothing changed.".format(name))
            self._show_import_dialog(
                "Import refused - {0}".format(label), "The engine refused {0}:".format(name), [result.error]
            )
            return
        # every bad key at once: those the params refuse and those the form
        # cannot hold exactly - never clamped or rounded (review VIEWS-3)
        checked = dict(result.values) if result.values is not None else dict(result.accepted)
        problems = list(result.problems) + (self._form.unfit(checked) if self._form is not None else [])
        if problems or self._form is None:
            self._status.setText("The engine's values for {0} were refused - nothing changed.".format(name))
            self._show_import_dialog(
                "Import refused - {0}".format(label),
                "The engine read {0}, but these values do not fit the form, so nothing was "
                "changed:".format(name),
                problems,
            )
            return
        # a full replacement, like choosing a preset; the preset row reads
        # "<name> (modified)" - a chosen user preset stays chosen (A12)
        self._form.set_values(dict(result.values))
        if self.current_preset() is not None:
            self._show_preset_status(True)
        self._set_note(0)
        self._status.setText("Imported {0}.".format(name))
        if result.notes:
            self._show_import_dialog(
                "Imported - {0}".format(label), "Imported {0}. The engine notes:".format(name), result.notes
            )

    def _show_import_dialog(self, title: str, headline: str, texts) -> None:
        dialog = TextsDialog(title, headline, list(texts), self)
        dialog.finished.connect(lambda _code, d=dialog: self._on_import_dialog_closed(d))
        self._import_dialog = dialog
        dialog.open()

    def _on_import_dialog_closed(self, dialog: TextsDialog) -> None:
        if dialog is self._import_dialog:
            self._import_dialog = None
        dialog.deleteLater()

    # -- the check before a run (A11) ---------------------------------------- #

    def _fitted(self, result: PreflightResult) -> PreflightResult:
        """*result* with each fix the form cannot hold exactly turned into
        "not offered" (Mohammad, 2026-11-25: never clamped or rounded)."""
        if self._form is None:
            return result
        warnings = []
        for warning in result.warnings:
            problems = self._form.unfit(dict(warning.fix.values)) if warning.fix is not None else []
            if problems:
                warning = CheckWarning(warning.text, fix_problem="fix {0!r} not offered - {1}".format(
                    warning.fix.label, problems[0]))
            warnings.append(warning)
        return dataclasses.replace(result, warnings=tuple(warnings))

    def _on_preflight_outcome(self, outcome: CommandOutcome) -> None:
        flow = self._flow
        if flow is None:
            return
        dialog = self._preflight_dialog
        if outcome.status == "cancelled":
            self._flow = None
            if dialog is not None:
                self._close_preflight_dialog()
                self._status.setText("The check was cancelled - nothing started; the fix stays in the form.")
            else:
                self._status.setText("The check before the run was cancelled - nothing started.")
            return
        if outcome.status == "failed":
            self._show_preflight_dialog(reason=outcome.reason)
            return
        result = self._fitted(outcome.result)
        if dialog is None and not result.errors and not result.warnings:
            self._flow = None
            self._launch(flow["request"], flow["notes"], result.notes)
            return
        self._show_preflight_dialog(result=result)

    def _show_preflight_dialog(self, *, result: "PreflightResult | None" = None, reason: str = "") -> None:
        dialog = self._preflight_dialog
        new = dialog is None
        if new:
            dialog = PreflightDialog(self._flow["request"].action.label, self)
            dialog.fix_chosen.connect(self._on_fix_chosen)
            dialog.finished.connect(lambda code, d=dialog: self._on_preflight_dialog_finished(d, code))
            self._preflight_dialog = dialog
        if result is not None:
            dialog.show_result(result)
        else:
            dialog.show_failed(reason)
        if new:
            dialog.open()

    def _close_preflight_dialog(self) -> None:
        """Close the dialog without running."""
        dialog, self._preflight_dialog = self._preflight_dialog, None
        if dialog is not None:
            dialog.reject()
            dialog.deleteLater()

    def _on_preflight_dialog_finished(self, dialog: PreflightDialog, code: int) -> None:
        if dialog is not self._preflight_dialog:
            return                       # closed by the panel itself
        self._preflight_dialog = None
        dialog.deleteLater()
        flow, self._flow = self._flow, None
        if self._command is not None:
            # closed while the check ran again after a fix: stop it
            self._command.cancel()
            self._status.setText("The check was cancelled - nothing started; the fix stays in the form.")
        elif flow is not None and code == QDialog.DialogCode.Accepted:
            notes = dialog.check_result.notes if dialog.check_result is not None else ()
            self._launch(flow["request"], flow["notes"], notes)
        elif flow is not None:
            if dialog.check_result is not None and dialog.check_result.errors:
                self._status.setText("The engine's check found errors - nothing started.")
            else:
                self._status.setText("The run was not started.")
        self._end_flow()

    def _on_fix_chosen(self, index: int) -> None:
        """A fix's button: its values over the current form, as an edit; the
        run's gate again (a fix must not get past A13); then the check again."""
        dialog, flow = self._preflight_dialog, self._flow
        if dialog is None or flow is None or dialog.check_result is None or self._form is None:
            return
        if self._command is not None:
            return
        fix = dialog.check_result.warnings[index].fix
        if fix is None:
            return
        asked = {field.key for field in self._form.empty_required(confirm=True)}
        try:
            self._form.apply_values(dict(fix.values))
            params = self._form.values()
            missing = self._form.empty_required()
        except ParamsError:
            params, missing = None, []
        if params is None or missing:
            # shown exactly as Run shows it, once the dialog has gone
            self._flow = None
            self._close_preflight_dialog()
            QTimer.singleShot(0, self, self._checked_params)
            self._end_flow()
            return
        # A13's question for a "confirm" field the fix emptied - asked once,
        # as Run asks it (review PANEL-1)
        emptied = [field for field in self._form.empty_required(confirm=True) if field.key not in asked]
        if emptied and not self._confirm_empty(emptied):
            self._flow = None
            self._close_preflight_dialog()
            self._end_flow()
            return
        old = flow["request"]
        preset = self.current_preset()
        flow["request"] = JobRequest(
            engine=old.engine,
            action=old.action,
            params=params,
            inputs=old.inputs,
            preset=preset[0] if preset else None,
            preset_modified=preset[1] if preset else False,
            preset_user=self.current_user_preset(),
        )
        dialog.set_busy(True)
        self._start_command(
            "preflight", old.engine, old.action, params=params,
            preset=preset[0] if preset else None, inputs=old.inputs,
        )

    # -- the form remembers (amendment A5) ----------------------------------- #

    def set_form_state_store(self, store: "FormStateStore | None") -> None:
        """Bind the project's form-state store (``None``: memory only).

        The main window calls this before :meth:`set_engines`. An action
        already on screen is shown again from the new store; what it held is
        not carried into that store.
        """
        self._store = store if store is not None else FormStateStore(None)
        self._offered = {}
        self._entries = {}
        self._shown_key = None
        self._shown_action = None
        self._rebuild_detail()

    def save_form_state(self) -> None:
        """Remember the action on screen and write the store. The main window
        calls this when the project closes; never raises."""
        self._remember_shown(persist=True)

    def reset_form(self) -> None:
        """'Reset to preset' / 'Reset form': the chosen preset's values - an
        engine preset's, or a user preset's (A12) - (the
        params defaults for an action without presets) again, "(modified)"
        cleared. Input slots are not touched."""
        if self._form is None:
            return
        if self._presets is not None and self._preset_combo is not None:
            if self._user_preset is not None:
                self._apply_user_preset(self._user_preset)     # A12: the chosen user preset
            else:
                self._apply_preset(self._chosen_engine_preset())
            self._select_current_preset()
        else:
            self._form.reset_to_defaults()
        self._set_note(0)

    @property
    def state_note(self) -> str:
        """The one-line note under the action description ("" when none)."""
        return self._note_text

    # -- current selection --------------------------------------------------- #

    def current_engine(self) -> Engine | None:
        row = self._engine_list.currentRow()
        if 0 <= row < len(self._engines):
            return self._engines[row]
        return None

    def current_action(self) -> Action | None:
        engine = self.current_engine()
        if engine is None:
            return None
        index = self._action_combo.currentIndex()
        if 0 <= index < len(engine.actions):
            return engine.actions[index]
        return None

    @property
    def form(self) -> ParamForm | None:
        return self._form

    def picker(self, key: str) -> _InputPicker | None:
        return self._pickers.get(key)

    # -- browsed-folder memory ----------------------------------------------- #

    def set_last_browse_dir(self, folder: "Path | str | None") -> None:
        self._last_browse_dir = Path(folder) if folder else None

    def _browse_dir(self) -> "Path | None":
        return self._last_browse_dir

    def _on_picker_changed(self, key: "str | None" = None) -> None:
        """A picker's value changed - remember any new folder, re-check Run."""
        if self._restoring:
            return  # a remembered state being applied, not the operator
        if key is not None:
            # the operator chose something else: the remembered artifact that
            # was not in the project is no longer what this slot means
            self._pending_inputs.pop(key, None)
            self._empty_slots.discard(key)
        for picker in self._pickers.values():
            folder = getattr(picker, "browsed_dir", None)
            if folder is not None and folder != self._last_browse_dir:
                self._last_browse_dir = folder
                self.browsed_dir_changed.emit(folder)
        self._status.setText("")
        self._refresh_run_enabled()

    # -- internals ----------------------------------------------------------- #

    def _on_engine_changed(self, _row: int) -> None:
        engine = self.current_engine()
        self._action_combo.blockSignals(True)
        self._action_combo.clear()
        if engine is not None:
            for action in engine.actions:
                self._action_combo.addItem(self._action_label(action))
        self._action_combo.blockSignals(False)
        self._action_combo.setCurrentIndex(0 if engine and engine.actions else -1)
        self._rebuild_detail()

    def set_console_for_prompts(self, check) -> None:
        """A6: *check()* is True while Settings runs interactive engines in a
        console window (the main window passes the setting)."""
        self._console_for_prompts = check
        self.refresh_action_labels()

    def refresh_action_labels(self) -> None:
        """A6: relabel the actions (the safety switch may have changed)."""
        engine = self.current_engine()
        if engine is None:
            return
        for index, action in enumerate(engine.actions):
            if index < self._action_combo.count():
                self._action_combo.setItemText(index, self._action_label(action))

    def _action_label(self, action) -> str:
        """The action's label in the list: an interactive action is marked
        '[console]' (its own console window), or '[questions]' when it runs
        driven - its questions answered in the studio (amendment A6; not
        while Settings runs interactive engines in a console window)."""
        if not action.interactive:
            return action.label
        driven = bool(action.prompts) and not self._console_for_prompts()
        return action.label + ("  [questions]" if driven else "  [console]")

    def _on_action_changed(self, _index: int) -> None:
        self._rebuild_detail()

    def _current_key(self) -> "str | None":
        engine, action = self.current_engine(), self.current_action()
        if engine is None or action is None:
            return None
        return action_key(engine.id, action.id)

    def _rebuild_detail(self) -> None:
        """Rebuild the action detail (amendment A5: the form remembers).

        The same action again (an artifact refresh, a finished run): what the
        detail shows is captured first and shown again afterwards. Another
        action: the one being left is remembered and saved, and the new one is
        shown from its remembered state - the default preset / the params
        defaults only when it has none.
        """
        self._set_fill_line([])
        new_key = self._current_key()
        same_key = new_key is not None and new_key == self._shown_key
        # a detail that cannot be remembered (a broken params or presets file)
        # has nothing live worth carrying: when it is rebuilt - the file may be
        # fixed by now - the action is shown from its record instead
        same = same_key and self._can_remember()
        live: "ActionState | None" = None
        live_inputs: dict[str, Any] = {}
        live_empty: frozenset[str] = frozenset()
        entry: dict[str, Any] = {}
        offered: dict[str, list[ExternalFile]] = {}
        note_before = self._note_text
        if same:
            live = self._capture_state()
            # in memory only: should the params file break before the next
            # rebuild, the record still holds what is on screen now
            self._store.put(self._shown_key, live)
            # the slots as objects: a rebuild of the same action shows them as
            # they are, whether or not a browsed file exists on disk right now
            live_inputs = {key: picker.value() for key, picker in self._pickers.items()}
            live_empty = frozenset(
                k for k, picker in self._pickers.items()
                if k in self._empty_slots or picker.left_empty()
            )
            offered = {key: picker.externals() for key, picker in self._pickers.items()}
            if self._form is not None:
                entry = self._form.entry_state()
        elif not same_key and self._shown_key is not None:
            self._remember_shown(persist=True)      # leaving an action

        while self._detail_layout.count():
            item = self._detail_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._form = None
        self._pickers = {}
        self._status.setText("")
        # the preset row is rebuilt with the detail
        self._presets = None
        self._presets_broken = False
        self._preset_combo = self._preset_status = self._preset_warning = None
        self._preset_modified = False
        self._base_preset = self._user_preset = self._user_file = self._preset_engine = None
        self._user_note = self._save_preset_button = self._delete_preset_button = None
        self._state_note = self._reset_button = None
        self._note_text = ""
        if not same:
            self._pending_inputs = {}
            self._empty_slots = set()

        action = self.current_action()
        engine = self.current_engine()
        self._shown_key, self._shown_action = new_key, action
        if action is None or engine is None:
            self._refresh_run_enabled()
            return

        if action.description:
            note = QLabel(action.description, self._detail_host)
            note.setWordWrap(True)
            self._detail_layout.addWidget(note)

        # one line when a remembered state could not be restored whole (A5)
        state_note = QLabel("", self._detail_host)
        state_note.setObjectName("formStateNote")
        state_note.setWordWrap(True)
        state_note.setStyleSheet("color: #9a6700;")   # amber, like a preset's warning
        state_note.setVisible(False)
        self._detail_layout.addWidget(state_note)
        self._state_note = state_note

        if action.inputs:
            inputs_form = QFormLayout()
            for slot in action.inputs:
                picker = _InputPicker(
                    slot,
                    self._artifacts,
                    browse_dir_provider=self._browse_dir,
                    parent=self._detail_host,
                )
                picker.changed.connect(lambda key=slot.key: self._on_picker_changed(key))
                self._pickers[slot.key] = picker
                label = "{0} ({1}{2})".format(
                    slot.key,
                    slot.type,
                    ", optional" if slot.optional else "",
                )
                inputs_form.addRow(label, picker)
            host = QWidget(self._detail_host)
            host.setLayout(inputs_form)
            self._detail_layout.addWidget(QLabel("Inputs", self._detail_host))
            self._detail_layout.addWidget(host)

        if action.params:
            params_path = engine.params_path(action)
            try:
                spec = load_params(params_path)
            except ParamsError as exc:
                warn = QLabel("Broken params file:\n{0}".format(exc), self._detail_host)
                warn.setWordWrap(True)
                self._detail_layout.addWidget(warn)
            else:
                self._form = ParamForm(
                    spec,
                    self._detail_host,
                    state_key="{0}/{1}".format(engine.id, action.id),
                )
                if action.presets:
                    self._add_preset_row(engine, action, spec)   # above the form (A4)
                    self._detail_layout.addWidget(QLabel("Parameters", self._detail_host))
                else:
                    # no presets: the reset button sits beside the title (A5)
                    title = QWidget(self._detail_host)
                    title_row = QHBoxLayout(title)
                    title_row.setContentsMargins(0, 0, 0, 0)
                    title_row.addWidget(QLabel("Parameters", title))
                    title_row.addStretch(1)
                    title_row.addWidget(self._make_reset_button("Reset form", title))
                    self._detail_layout.addWidget(title)
                self._detail_layout.addWidget(self._form)
                self._form.value_edited.connect(self._on_form_edited)
                self._form.marks_changed.connect(self._on_marks_changed)
                if self._presets is not None:
                    self._apply_preset(self._presets.default)   # the default, on load

        self._detail_layout.addStretch(1)

        # what this action showed last: the live state when the same action was
        # rebuilt, else its remembered state; with neither, the defaults above
        if same and live is not None:
            dropped = self._apply_state(live, offered, live_inputs, live_empty)
            if self._form is not None:
                # an A10 value still being typed comes back through its texts
                dropped -= len(self._form.restorable_keys(dict(live.values), entry))
                self._form.set_entry_state(entry)
            self._set_note(dropped, keep=note_before)
        elif not same:
            remembered = self._store.get(new_key) if new_key is not None else None
            if remembered is not None:
                # the files this action's combos offered earlier in the session,
                # those that still exist (a file dropped as missing stays out)
                offered = {
                    slot: [external for external in files if _exists(external)]
                    for slot, files in self._offered.get(new_key, {}).items()
                }
                dropped = self._apply_state(remembered, offered)
                if self._form is not None:
                    entries = self._entries.get(new_key)
                    dropped -= len(self._form.restorable_keys(dict(remembered.values), entries))
                    self._form.set_entry_state(entries)
                self._set_note(dropped)
        self._refresh_run_enabled()

    # -- remembering and restoring (amendment A5) ---------------------------- #

    def _make_reset_button(self, text: str, parent: QWidget) -> QPushButton:
        button = QPushButton(text, parent)
        button.setObjectName("formReset")
        button.setToolTip(
            "Set every field back to the chosen preset's values."
            if text == "Reset to preset"
            else "Set every field back to its default."
        )
        button.clicked.connect(self.reset_form)
        self._reset_button = button
        return button

    def _set_note(self, dropped: int, *, keep: str = "") -> None:
        """The one-line note of a restore that dropped something; *keep* is the
        note to show again when this restore dropped nothing (a rebuild of the
        same action must not wipe what the operator has not read yet)."""
        if dropped == 1:
            text = "1 saved setting was no longer valid and was reset."
        elif dropped > 1:
            text = "{0} saved settings were no longer valid and were reset.".format(dropped)
        else:
            text = keep
        self._note_text = text
        if self._state_note is not None:
            self._state_note.setText(text)
            self._state_note.setVisible(bool(text))

    def _can_remember(self) -> bool:
        """False when the detail on screen must not be recorded: nothing is
        shown, or its params / presets file is broken (recording it would
        replace a good record with an empty one), or it has nothing to record."""
        action = self._shown_action
        if action is None or self._shown_key is None:
            return False
        if action.params and self._form is None:
            return False
        if action.presets and self._presets is None:
            return False
        return self._form is not None or bool(self._pickers)

    def _capture_state(self) -> ActionState:
        """What the detail on screen shows."""
        preset = self.current_preset()
        inputs: dict[str, Any] = {}
        for key, picker in self._pickers.items():
            # a slot still waiting for its artifact keeps what was remembered
            if key in self._pending_inputs:
                inputs[key] = self._pending_inputs[key]
                continue
            entry = _input_entry(picker.value())
            if entry is not None:
                inputs[key] = entry
            elif key in self._empty_slots or picker.left_empty():
                inputs[key] = None              # left empty on purpose: stays empty
        return ActionState(
            preset=preset[0] if preset else None,
            preset_modified=preset[1] if preset else False,
            values=self._form.raw_values() if self._form is not None else {},
            inputs=inputs,
            preset_user=self.current_user_preset(),
        )

    def _remember_shown(self, *, persist: bool) -> None:
        """Record the detail on screen in the store; write the store when
        *persist*. Never raises: a failed write is one log line."""
        if self._can_remember():
            self._store.put(self._shown_key, self._capture_state())
            # this session only: what each combo offered, what is half-typed
            self._offered[self._shown_key] = {
                key: picker.externals() for key, picker in self._pickers.items()
            }
            if self._form is not None:
                self._entries[self._shown_key] = self._form.entry_state()
        if persist:
            try:
                self._store.save()
            except FormStateError as exc:
                self.form_state_message.emit("form state not saved: {0}".format(exc))

    def _apply_state(
        self,
        state: ActionState,
        offered: "dict[str, list[ExternalFile]]",
        live_inputs: "dict[str, Any] | None" = None,
        live_empty: "frozenset[str]" = frozenset(),
    ) -> int:
        """Show *state* in the detail just built; returns how many of its
        settings were dropped (see ``core.form_state``: an unknown field key,
        a value that fails its field's check, a preset that no longer exists,
        a browsed file that no longer exists).

        *live_inputs* (a rebuild of the same action) are the slots' values as
        objects, *live_empty* the slots that were left empty: they are shown
        again as they are. Only a slot still waiting for its remembered
        artifact goes through the stored entry."""
        dropped = 0
        self._restoring = True
        try:
            if self._form is not None:
                base = None
                name = None
                as_preset = None
                user: "UserPreset | None" = None
                user_lost = False
                if self._presets is not None and self._preset_combo is not None:
                    name, lost = restore_preset(
                        self._presets.names, self._presets.default, state.preset
                    )
                    dropped += lost
                    if state.preset_user is not None:
                        # A12: the chosen user preset - gone or no longer
                        # fitting, its base engine preset with the remembered
                        # values and "(modified)", counted in the note
                        found = self._user_file.get(state.preset_user) if self._user_file is not None else None
                        # its base must still be the remembered one: another
                        # studio may have replaced it on another engine preset,
                        # which must never switch the engine preset by itself
                        # (review V13-1)
                        if found is not None and found.usable and found.based_on == name:
                            user = found
                        else:
                            user_lost = True
                            dropped += 1
                    self._user_preset, self._base_preset = user, name
                    if user is not None:
                        base = preset_values(user, self._form.spec, self._presets)
                    else:
                        base = self._form.spec.validate(dict(self._presets.get(name).values))
                    self._select_current_preset()
                    self._form.set_preset_name(name)
                    # the preset as the widgets hold it (a spin box rounds), to
                    # tell below whether the restored form still is the preset
                    self._form.set_values(base)
                    as_preset = self._form.raw_values()
                values, lost = restore_values(self._form.spec, state.values, base)
                dropped += lost
                self._form.set_values(values)
                if name is not None:
                    # "(modified)" as the operator saw it - and also whenever the
                    # form is not the preset as it is defined NOW (the stored
                    # preset is gone, or the engine changed it or a default
                    # since): a run must never be recorded as an unmodified
                    # preset with other values
                    differs = self._form.raw_values() != as_preset
                    seen = (state.preset_modified and name == state.preset
                            and (user.name if user is not None else None) == state.preset_user)
                    self._show_preset_status(seen or differs or user_lost)
            for key, picker in self._pickers.items():
                if live_inputs is not None and key not in self._pending_inputs:
                    value = _refreshed(picker, live_inputs.get(key))
                    if (
                        not picker.slot.multiple
                        and isinstance(value, Artifact)
                        and picker.artifact(value.artifact_id) is None
                    ):
                        # the chosen artifact is not in the refreshed project: it
                        # stays on record and the slot waits for it, empty, exactly
                        # as it does after a restart - never another artifact
                        self._pending_inputs[key] = artifact_entry(value.artifact_id)
                        picker.set_state(offered.get(key, []), None, keep_empty=True)
                        continue
                    picker.set_state(offered.get(key, []), value, keep_empty=key in live_empty)
                    continue
                dropped += self._restore_input(
                    key, picker, state.inputs.get(key, _ABSENT), offered.get(key, [])
                )
        finally:
            self._restoring = False
        return dropped

    def _restore_input(
        self, key: str, picker: _InputPicker, stored: Any, offered: "list[ExternalFile]"
    ) -> int:
        """One slot from its stored entry.

        Never recorded (``_ABSENT``): shown as a fresh form shows it. Recorded:
        the slot shows what was chosen or stays empty - it never takes another
        entry by itself. A browsed file that no longer exists is dropped
        (counted). An artifact that is not in the project is left out of the
        display but stays remembered until the operator changes the slot - the
        artifact list may simply not be loaded yet."""
        self._pending_inputs.pop(key, None)
        self._empty_slots.discard(key)
        if stored is _ABSENT:
            picker.set_state(offered, None)
            return 0
        entries, dropped = usable_input_entries(stored)
        chosen: list[Any] = []
        waiting = False
        for entry in entries:
            kind, target = entry_target(entry)
            if kind == "file":
                chosen.append(ExternalFile(Path(target)))
                continue
            artifact = picker.artifact(target)
            if artifact is None:
                waiting = True
            else:
                chosen.append(artifact)
        if waiting:
            self._pending_inputs[key] = entries if isinstance(stored, list) else entries[0]
        elif not chosen and not picker.slot.multiple:
            self._empty_slots.add(key)          # recorded as empty, or its file is gone
        picker.set_state(
            offered,
            chosen if picker.slot.multiple else (chosen[0] if chosen else None),
            keep_empty=True,
        )
        return dropped

    def _refresh_run_enabled(self) -> None:
        action = self.current_action()
        ready = action is not None
        if action is not None and action.params and self._form is None:
            ready = False  # broken params file - refuse to run blind
        if action is not None and action.presets and self._presets is None:
            ready = False  # broken presets file - same rule
        if self._command is not None:
            ready = False  # A11: an engine command runs - one at a time
        self._run_button.setEnabled(bool(ready))
        # A11: Preview under Run's rule - a broken params or presets file
        # would give the check values no run is ever given
        self._preview_button.setVisible(bool(action is not None and action.preflight))
        self._preview_button.setEnabled(bool(ready))
        self._import_button.setVisible(bool(action is not None and action.import_config))
        self._import_button.setEnabled(bool(ready))

    # -- presets (amendment A4, 2026-11-09) ----------------------------------- #

    def _add_preset_row(self, engine: Engine, action: Action, spec) -> None:
        """The 'Preset' row above the form: a combo of the presets' labels, the
        status text to its right, and the chosen preset's warning as an amber
        line under the row (hidden when the preset has none)."""
        try:
            presets = load_presets(
                engine.presets_path(action), spec, engine=engine.id, action=action.id
            )
        except PresetsError as exc:
            warn = QLabel("Broken presets file:\n{0}".format(exc), self._detail_host)
            warn.setWordWrap(True)
            self._detail_layout.addWidget(warn)
            self._presets_broken = True
            return
        self._presets = presets
        self._preset_engine = engine
        self._base_preset = presets.default

        host = QWidget(self._detail_host)
        column = QVBoxLayout(host)
        column.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.addWidget(QLabel("Preset", host))
        combo = QComboBox(host)
        self._preset_combo = combo
        row.addWidget(combo, stretch=1)
        status = QLabel("", host)
        status.setObjectName("presetStatus")
        status.setTextFormat(Qt.TextFormat.PlainText)   # A12: a user preset's name is free text
        row.addWidget(status)
        column.addLayout(row)
        # A5: 'Reset to preset', right-aligned on its own line under the row -
        # in the row itself it would widen a narrow panel into a horizontal
        # scrollbar (the layout policy of 2026-11-09 forbids that). A12: the
        # user presets' two buttons on the same line, to its left
        tools = QHBoxLayout()
        save = QPushButton(SAVE_AS_PRESET, host)
        save.setObjectName("presetSave")
        save.clicked.connect(self.save_as_preset)
        delete = QPushButton(DELETE_PRESET, host)
        delete.setObjectName("presetDelete")
        delete.clicked.connect(self.delete_preset)
        tools.addWidget(save)
        tools.addWidget(delete)
        tools.addStretch(1)
        tools.addWidget(self._make_reset_button("Reset to preset", host))
        column.addLayout(tools)
        warning = QLabel("", host)
        warning.setObjectName("presetWarning")
        warning.setWordWrap(True)
        warning.setStyleSheet("color: #9a6700;")   # amber: a caution, not an error
        warning.setVisible(False)
        column.addWidget(warning)
        # A12: the grey line of a chosen user preset
        note = QLabel("", host)
        note.setObjectName("userPresetNote")
        note.setWordWrap(True)
        note.setTextFormat(Qt.TextFormat.PlainText)     # a name is free text
        note.setStyleSheet("color: {0};".format(palette.TAGLINE_GREY))
        note.setVisible(False)
        column.addWidget(note)
        self._detail_layout.addWidget(host)

        self._preset_status, self._preset_warning, self._user_note = status, warning, note
        self._save_preset_button, self._delete_preset_button = save, delete
        self._user_file = self._read_user_presets(engine, action, spec)
        self._fill_preset_combo()
        # 'activated' fires on every pick by the operator, the current entry
        # included - choosing a preset again re-applies it and clears "(modified)"
        combo.activated.connect(self._on_preset_chosen)

    def choose_preset(self, name: str) -> None:
        """Select and apply a preset by name - what a pick in the combo does."""
        if self._presets is None or self._preset_combo is None:
            raise ValueError("the current action has no presets")
        self._presets.names.index(name)              # an unknown name: ValueError, as before A12
        self._apply_preset(name)
        self._select_current_preset()

    def choose_user_preset(self, name: str) -> None:
        """Select and apply one of the operator's own presets by name (A12) -
        what a pick in the combo does. One that no longer fits cannot be
        chosen (ValueError)."""
        user = self._user_file.get(name) if self._user_file is not None else None
        if self._presets is None or self._preset_combo is None or user is None:
            raise ValueError("no user preset {0!r} for the current action".format(name))
        if not user.usable:
            raise ValueError("the user preset {0!r} no longer fits the form".format(name))
        self._apply_user_preset(user)
        self._select_current_preset()

    def _apply_preset(self, name: str) -> None:
        """Set the form from a preset: its values through set_values (hidden
        fields keep what they are given, every other field returns to the
        params default), the virtual 'preset' field, the status and warning."""
        assert self._form is not None and self._presets is not None
        preset = self._presets.get(name)
        self._user_preset, self._base_preset = None, name
        self._form.set_preset_name(name)
        self._form.set_values(dict(preset.values))
        self._show_preset_status(False)

    def _apply_user_preset(self, user: UserPreset) -> None:
        """A12: set the form from a user preset - all its values, a newer
        field the base preset's value or the params default - with the
        virtual 'preset' field holding its base engine preset."""
        assert self._form is not None and self._presets is not None
        self._user_preset, self._base_preset = user, user.based_on
        self._form.set_preset_name(user.based_on)
        self._form.set_values(preset_values(user, self._form.spec, self._presets))
        self._show_preset_status(False)

    def _show_preset_status(self, modified: bool) -> None:
        """The status text beside the combo, the base preset's warning line
        and - while a user preset is chosen - its grey line (A12)."""
        assert self._presets is not None
        self._preset_modified = modified
        base = self._chosen_engine_preset()
        name = self._user_preset.name if self._user_preset is not None else base
        self._preset_status.setText("{0} (modified)".format(name) if modified else name)
        warning = self._presets.get(base).warning
        self._preset_warning.setText(warning)
        self._preset_warning.setVisible(bool(warning))
        if self._user_note is not None:
            line = ""
            if self._user_preset is not None and self._preset_engine is not None:
                line = user_preset_line(
                    self._user_preset, base_label=self._presets.get(base).label,
                    engine_name=self._preset_engine.name, engine_version=self._preset_engine.version)
            self._user_note.setText(line)
            self._user_note.setVisible(bool(line))

    def _on_preset_chosen(self, index: int) -> None:
        if self._preset_combo is None or index < 0:
            return
        user_name = self._preset_combo.itemData(index, USER_PRESET_ROLE)
        if user_name is not None:
            user = self._user_file.get(str(user_name)) if self._user_file is not None else None
            if user is None or not user.usable:
                self._select_current_preset()          # never chosen: the row stays as it was
                return
            self._apply_user_preset(user)
        else:
            name = self._preset_combo.itemData(index)
            if name is None:
                return                                 # the separator
            self._apply_preset(str(name))
        self._set_note(0)

    # -- user presets (amendment A12, 2026-11-27) ------------------------------ #

    def _chosen_engine_preset(self) -> str:
        """The engine preset in effect (a chosen user preset's base)."""
        assert self._presets is not None
        return self._base_preset if self._base_preset is not None else self._presets.default

    def current_user_preset(self) -> "str | None":
        """The name of the chosen user preset (A12); None while an engine
        preset is chosen, or for an action without presets."""
        if self._presets is None or self._preset_combo is None or self._user_preset is None:
            return None
        return self._user_preset.name

    @property
    def user_presets(self) -> "UserPresetFile | None":
        """The action's user presets file as read (None without a project or
        for an action without presets)."""
        return self._user_file

    @property
    def save_dialog(self) -> "SavePresetDialog | None":
        return self._save_dialog

    @property
    def delete_dialog(self) -> "DeletePresetDialog | None":
        return self._delete_dialog

    def user_preset_note(self) -> str:
        """The grey line under the Preset row ('' when it is hidden)."""
        note = self._user_note
        return note.text() if note is not None and not note.isHidden() else ""

    def _read_user_presets(self, engine: Engine, action: Action, spec) -> "UserPresetFile | None":
        """The action's user presets, checked against today's form: what the
        rules refuse and what the form's widgets cannot hold exactly. A file
        that cannot be read is said once in the log; None without a project."""
        if self._workspace is None or self._presets is None:
            return None
        found = read_user_presets(user_presets_path(self._workspace, engine.id, action.id), spec, self._presets)
        if self._form is not None:
            found = found.replace(tuple(
                preset.with_problems(self._form.unfit(dict(preset.values))) if preset.usable else preset
                for preset in found))
        for problem in (found.problem, self._unnamed_text(found)):
            if problem and problem not in self._logged_user_problems:
                self._logged_user_problems.add(problem)
                self.log_message.emit("user presets: " + problem)
        return found

    @staticmethod
    def _unnamed_text(found: UserPresetFile) -> str:
        if not found.unnamed:
            return ""
        return "{0}: {1} entr{2} without a name, not listed (kept in the file)".format(
            found.path, found.unnamed, "y" if found.unnamed == 1 else "ies")

    def _fill_preset_combo(self) -> None:
        """The list: the engine's presets as since A4, then - when the action
        has user presets - a separator and the user presets by name, one that
        no longer fits greyed with its reasons as tooltip. Then the current
        entry and the two buttons follow."""
        combo, presets = self._preset_combo, self._presets
        assert combo is not None and presets is not None
        combo.clear()
        for preset in presets:
            combo.addItem(preset.label, userData=preset.name)
            combo.setItemData(combo.count() - 1, preset.name, Qt.ItemDataRole.ToolTipRole)
        users = tuple(self._user_file) if self._user_file is not None else ()
        if users:
            combo.insertSeparator(combo.count())
        model = combo.model()
        for user in users:
            combo.addItem(user.name)
            index = combo.count() - 1
            combo.setItemData(index, user.name, USER_PRESET_ROLE)
            if user.usable:
                tip = "Your preset, based on {0}".format(
                    presets.get(user.based_on).label)
            else:
                tip = not_fitting_tip(user)
                item = model.item(index) if hasattr(model, "item") else None
                if item is not None:
                    item.setEnabled(False)             # greyed: it cannot be chosen
            combo.setItemData(index, tip, Qt.ItemDataRole.ToolTipRole)
        self._select_current_preset()
        self._refresh_user_buttons()

    def _select_current_preset(self) -> None:
        """Show the chosen preset - user or engine - as the combo's entry."""
        combo = self._preset_combo
        if combo is None or self._presets is None:
            return
        if self._user_preset is not None:
            for index in range(combo.count()):
                if combo.itemData(index, USER_PRESET_ROLE) == self._user_preset.name:
                    combo.setCurrentIndex(index)
                    return
        combo.setCurrentIndex(self._presets.names.index(self._chosen_engine_preset()))

    def _refresh_user_buttons(self) -> None:
        save, delete = self._save_preset_button, self._delete_preset_button
        if save is None or delete is None:
            return
        found = self._user_file
        if found is None:
            for button in (save, delete):
                button.setEnabled(False)
                button.setToolTip(NO_PROJECT_TIP)
            return
        save.setEnabled(True)
        save.setToolTip("Keep every field of the form as one of your presets, in this project.")
        # a file that cannot be read: enabled, so its refusal is said
        delete.setEnabled(not found.readable or len(found) > 0)
        delete.setToolTip("Delete one of your presets of this action.")

    def _reload_user_presets(self) -> None:
        """Read the file again (after a save or a delete) and show it; a
        chosen user preset that is no longer there leaves its base engine
        preset chosen, the form as it is, "(modified)"."""
        engine, action = self._preset_engine, self.current_action()
        if engine is None or action is None or self._form is None:
            return
        self._user_file = self._read_user_presets(engine, action, self._form.spec)
        if self._user_preset is not None:
            fresh = self._user_file.get(self._user_preset.name) if self._user_file is not None else None
            changed = fresh != self._user_preset         # another studio replaced it meanwhile
            if fresh is None or not fresh.usable or fresh.based_on != self._user_preset.based_on:
                # gone, no longer fitting, or on another base now: its base
                # stays in effect, as after a delete (review V13-2)
                self._user_preset = None
                self._show_preset_status(True)
            else:
                # the form holds the values it had: "(modified)" if they may
                # no longer be the preset's
                self._user_preset = fresh
                self._show_preset_status(self._preset_modified or changed)
        self._fill_preset_combo()

    def save_as_preset(self) -> None:
        """'Save as preset…': the form's values - every field, hidden ones
        included - checked as Run checks them (an empty field is saved
        empty), then the name dialog. Refused, said in the status line, when
        the action's presets file cannot be read or a field cannot be read."""
        if self._presets is None or self._form is None or self._user_file is None or self._flow_active():
            return
        if not self._user_file.readable:
            self._status.setText("Not saved: {0}".format(self._user_file.problem))
            return
        try:
            values = self._form.values()
        except ParamsError as exc:
            key = self._form.problem_key()
            hidden = self._form.hidden_note(key) if key is not None else ""
            self._status.setText("Not saved as a preset: " + str(exc) + (" - " + hidden if hidden else ""))
            if key is not None and not hidden:
                self._reveal(key)
            return
        found, presets = self._user_file, self._presets

        def existing(text: str) -> "str | None":
            match = found.find(text)
            return match.name if match is not None else None

        dialog = SavePresetDialog(
            refusal=lambda text: name_problem(text, presets),
            existing=existing,
            base_label=presets.get(self._chosen_engine_preset()).label,
            parent=self,
        )
        if self._user_preset is not None:
            dialog.set_name(self._user_preset.name)     # saving it again asks "Replace it?"
            dialog.line_edit.selectAll()
        self._status.setText("")
        key = self._shown_key
        dialog.finished.connect(lambda code, d=dialog, v=values, k=key: self._on_save_dialog_finished(d, code, v, k))
        self._save_dialog = dialog
        dialog.open()

    def _on_save_dialog_finished(self, dialog: SavePresetDialog, code: int, values: dict, key) -> None:
        if dialog is self._save_dialog:
            self._save_dialog = None
        dialog.deleteLater()
        try:
            if (code != QDialog.DialogCode.Accepted or key != self._shown_key or self._presets is None
                    or self._user_file is None or self._preset_engine is None):
                return
            entry = new_user_preset(dialog.name(), self._chosen_engine_preset(), self._preset_engine.version, values)
            try:
                save_user_preset(self._user_file.path, entry, replace=dialog.replacing())
            except UserPresetsError as exc:
                self._status.setText("Not saved: {0}".format(exc))
                self._reload_user_presets()
                return
            self._reload_user_presets()
            saved = self._user_file.get(entry["name"]) if self._user_file is not None else None
            if saved is not None and saved.usable:
                self._user_preset = saved              # the chosen one now, not modified
                self._show_preset_status(False)
                self._select_current_preset()
            self._status.setText("Saved as your preset “{0}”.".format(entry["name"]))
        finally:
            self._end_flow()

    def delete_preset(self) -> None:
        """'Delete…': the list of the action's user presets, those that no
        longer fit included; the dialog asks for confirmation."""
        if self._presets is None or self._user_file is None or self._flow_active():
            return
        if not self._user_file.readable:
            self._status.setText("Nothing deleted: {0}".format(self._user_file.problem))
            return
        if not len(self._user_file):
            return
        dialog = DeletePresetDialog(tuple(self._user_file), self)
        self._status.setText("")
        key = self._shown_key
        dialog.finished.connect(lambda code, d=dialog, k=key: self._on_delete_dialog_finished(d, code, k))
        self._delete_dialog = dialog
        dialog.open()

    def _on_delete_dialog_finished(self, dialog: DeletePresetDialog, code: int, key) -> None:
        if dialog is self._delete_dialog:
            self._delete_dialog = None
        dialog.deleteLater()
        try:
            name = dialog.chosen()
            if (code != QDialog.DialogCode.Accepted or name is None or key != self._shown_key
                    or self._presets is None or self._user_file is None):
                return
            try:
                delete_user_preset(self._user_file.path, name)
            except UserPresetsError as exc:
                self._status.setText("Nothing deleted: {0}".format(exc))
                self._reload_user_presets()
                return
            if self._user_preset is not None and self._user_preset.name == name:
                # the base engine preset is chosen again; the form keeps its
                # values and reads "(modified)"
                self._user_preset = None
                self._show_preset_status(True)
            self._reload_user_presets()
            self._status.setText("Deleted your preset “{0}”.".format(name))
        finally:
            self._end_flow()

    def _on_marks_changed(self) -> None:
        """A13: the "Fill first" line follows every change of the form - an
        edit, a preset, Reset, a restore - so it never names a field that is
        filled or hidden (review REQUIRED-1)."""
        if self._fill_line.isVisible() and self._form is not None:
            self._set_fill_line(self._form.empty_required())

    def _on_form_edited(self, _key: str) -> None:
        """Any field edited by the operator after a preset was applied."""
        if self._presets is None or self._preset_modified or self._preset_combo is None:
            return
        self._show_preset_status(True)

    # -- required fields (amendment A13) ---------------------------------------- #

    def fill_line_text(self) -> str:
        """The "Fill first: ..." line beside Run ('' when it is not shown)."""
        return self._fill_line.text() if self._fill_line.isVisible() else ""

    def _set_fill_line(self, fields) -> None:
        if not fields:
            self._fill_line.setText("")
            self._fill_line.setVisible(False)
            return
        labels = [f.label for f in fields]
        text = FILL_FIRST + ", ".join(labels[:FILL_FIRST_LABELS])
        if len(labels) > FILL_FIRST_LABELS:
            text += " + {0} more".format(len(labels) - FILL_FIRST_LABELS)
        self._fill_line.setText(text)
        self._fill_line.setVisible(True)

    def _reveal(self, key: str) -> None:
        """Open the field's group if collapsed, scroll to it, focus it. A
        group just opened is laid out first, and the scroll is repeated once
        the event loop has settled the scroll range (review REQUIRED-2)."""
        if self._form is None:
            return
        target = self._form.reveal(key)
        self._detail_host.layout().activate()
        self._scroll_to(target)
        QTimer.singleShot(0, self, lambda: self._scroll_to(target))

    def _scroll_to(self, target: QWidget) -> None:
        try:
            self._scroll.ensureWidgetVisible(target)
        except RuntimeError:
            pass  # the form was rebuilt meanwhile (another action shown)

    def confirm_text(self, fields) -> str:
        """The confirm dialog's text: one "<label> is empty. <note>" per field."""
        lines = []
        for field in fields:
            line = "{0} is empty.".format(field.label)
            if field.required_note:
                line += " " + field.required_note
            lines.append(line)
        return "\n\n".join(lines)

    def _confirm_empty(self, fields) -> bool:
        """One dialog for every empty "confirm" field: [Fill it] (default)
        opens and focuses the first one and returns False; [Run anyway]
        returns True. Closing the dialog is Fill it."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Before running")
        box.setText(self.confirm_text(fields))
        fill = box.addButton(FILL_IT, QMessageBox.ButtonRole.RejectRole)
        run = box.addButton(RUN_ANYWAY, QMessageBox.ButtonRole.AcceptRole)
        box.setDefaultButton(fill)
        box.setEscapeButton(fill)
        box.exec()
        if box.clickedButton() is run:
            return True
        # after the dialog has closed: closing it gives the focus back to the
        # widget that had it (Run), which would undo an earlier focus
        key = fields[0].key
        QTimer.singleShot(0, self, lambda: self._reveal(key))
        return False

    def current_preset(self) -> "tuple[str, bool] | None":
        """``(name, modified)`` of the preset row; ``None`` when the action has
        no presets (or its presets file is broken). *name* is always an
        ENGINE preset: while a user preset is chosen (A12) it is that
        preset's base - what params.json, the pre-flight, the import, the
        evidence command, the run folder and visible_when get - and
        *modified* is against the user preset's values
        (:meth:`current_user_preset` names it)."""
        if self._presets is None or self._preset_combo is None:
            return None
        return self._chosen_engine_preset(), self._preset_modified

    def _checked_params(self) -> "dict[str, Any] | None":
        """The form's values for a run, or None when Run stops here: a params
        error (the status line names it, the field is shown - unless hidden)
        or an empty required field (A13: the "Fill first" line). No form:
        no values."""
        params = self._params_or_report()
        if params is None or self._form is None:
            return params

        # A13, after the checks above: an empty required field stops the
        # run here
        missing = self._form.empty_required()
        self._set_fill_line(missing)
        if missing:
            self._reveal(missing[0].key)
            return None
        return params

    def _params_or_report(self) -> "dict[str, Any] | None":
        """The form's values, or None when its check refuses them: the status
        line names the problem and the field is shown - unless hidden. No
        form: no values."""
        if self._form is None:
            return {}
        try:
            params = self._form.values()
        except ParamsError as exc:
            key = self._form.problem_key()          # A10: a cell typed in place
            hidden = self._form.hidden_note(key) if key is not None else ""
            # a hidden field still blocks Run, never sending what the
            # operator did not set; it is named, the focus stays (Mohammad,
            # 2026-11-25)
            self._status.setText(str(exc) + (" - " + hidden if hidden else ""))
            if key is not None and not hidden:
                self._reveal(key)
            return None
        return params

    def _on_run(self) -> None:
        engine, action = self.current_engine(), self.current_action()
        if engine is None or action is None:
            return
        if self._flow_active():
            return                        # A11: a command or its dialog is open

        for key, picker in self._pickers.items():
            if not picker.is_satisfied():
                self._status.setText(
                    "Choose an artifact or a file for input {0!r} first.".format(key)
                )
                return

        # Unusual extensions are a warning, never a block: the All-files option
        # in the dialog exists on purpose (approved 2026-08-27).
        notes: list[str] = []
        for key, picker in self._pickers.items():
            for name in picker.unexpected_extensions():
                notes.append(
                    "{0} is unusual for the {1} input {2!r}".format(
                        name, picker.slot.type, key
                    )
                )

        params = self._checked_params()
        if params is None:
            return
        if self._form is not None:
            # A13: an empty "confirm" field is asked about once
            should = self._form.empty_required(confirm=True)
            if should and not self._confirm_empty(should):
                return

        inputs = {
            key: picker.value()
            for key, picker in self._pickers.items()
            if picker.value() not in (None, [])
        }
        preset = self.current_preset()
        request = JobRequest(
            engine=engine,
            action=action,
            params=params,
            inputs=inputs,
            preset=preset[0] if preset else None,
            preset_modified=preset[1] if preset else False,
            preset_user=self.current_user_preset(),
        )
        if action.preflight:
            # A11: the engine's own check first; the run starts from its outcome
            self._status.setText("")
            self._flow = {"request": request, "notes": notes}
            self._start_command(
                "preflight", engine, action, params=params,
                preset=request.preset, inputs=inputs,
            )
            return
        self._launch(request, notes)

    def _launch(self, request: JobRequest, notes: "list[str]", check_notes=()) -> None:
        """Start the run - exactly as before A11: the request as built when
        Run was pressed (or after a pre-flight's fix); the check's notes go
        to the log."""
        self._status.setText("Note: " + "; ".join(notes) if notes else "")
        for note in check_notes:
            self.log_message.emit("pre-flight: " + note)
        # A5: remember what is launched - the slots as they are shown now
        self._pending_inputs = {}
        self._remember_shown(persist=True)
        self.run_requested.emit(request)
