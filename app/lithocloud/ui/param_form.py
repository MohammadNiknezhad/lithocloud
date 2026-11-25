"""Auto-generated parameter form (architecture section 5, "Auto-forms").

One :class:`ParamForm` is built from one ``core.params.ParamSpec``. Engine
screens are never hand-written: this widget IS the engine screen.

Widget per field type:

================ =====================================================
float            QDoubleSpinBox
int              QSpinBox
str              QLineEdit
bool             QCheckBox
choice           QComboBox (``choice_labels`` = the text shown per choice)
edge_list        EdgeListWidget (two spin-boxes + table)
xyz_list         XyzListWidget (X/Y/Z boxes + table)
indexed_xyz_list XyzListWidget with a scan-index spin-box
record_list      RecordListWidget (a table edited in place; A10)
number_tuple     NumberTupleWidget (2 or 3 boxes that may be empty; A10)
================ =====================================================

Defaults, min/max and help tooltips all come from the params JSON (the list
widgets show their help as a hint under the table instead). The values
are validated again by ``spec.validate`` on the way out, so the form can never
hand an engine something the spec rejects.

Schema v2 (amendment A2, 2026-09-19) adds layout on top:

* one section per ``group`` - a titled section is a ``QGroupBox``; one that
  declares ``collapsed`` is checkable, unchecked = contents hidden, and its
  state is remembered per engine+action (``state_key``) in QSettings;
* ``visible_when`` rows are shown or hidden live as their controlling widget
  changes. **A hidden row keeps its value** - nothing is reset or re-defaulted
  because it became hidden, and :meth:`values` keeps returning every field, so
  a saved run configuration stays complete.

Layout policy (2026-11-09): a row whose label is too long for the panel wraps
- the label breaks into lines and the field drops under it - instead of
widening the form into a horizontal scrollbar. Pinned by
``tests/test_ui_param_form.py``.

Presets (amendment A4, 2026-11-09): the engine panel applies a preset through
:meth:`set_values` and tells the form its name with :meth:`set_preset_name`;
the name feeds ``visible_when`` rules on the virtual field ``preset`` (no
widget, never in :meth:`values`). :attr:`value_edited` reports an operator's
edit so the panel can show "(modified)".

Required fields (amendment A13, 2026-11-24): the label of a field marked
``required`` (true or "confirm") is drawn in the brand's red shade and ends
with " *"; while the field is empty its editor has a 1 px border in the
brand red and its tooltip starts with "Needed." (true) or "Needed for most
runs." (confirm) and the engine's note; the border goes as soon as it is
filled. A collapsed group that holds an empty required field shows " *"
after its title. A hidden field is never required. Colours: ``palette.py``.

Record rows and number tuples (amendment A10, 2026-11-25): a ``record_list``
widget may hold a cell its column cannot take, a ``number_tuple`` some boxes
filled and others empty - marked as they are typed. :meth:`values` then
raises the field's own ParamsError (field, row, column; field and boxes),
and :meth:`problem_key` names the field, which the engine panel reveals so
the first such cell or box gets the focus.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEvent, QObject, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QSpinBox,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from lithocloud.core import PRESET_FIELD_KEY, ParamField, ParamsError, ParamSpec

from . import palette, settings
from .edge_list_widget import EdgeListWidget
from .number_tuple_widget import NumberTupleWidget
from .record_list_widget import RecordListWidget
from .xyz_list_widget import XyzListWidget

#: Types whose help text is a hint label inside the widget, not a tooltip.
_HINTED_TYPES = ("edge_list", "xyz_list", "indexed_xyz_list", "record_list")
#: Types whose widget speaks value() / set_value(list).
_LIST_TYPES = ("edge_list", "xyz_list", "indexed_xyz_list", "record_list", "number_tuple")
#: A10 types whose widget may hold what its field refuses (checked on Run)
_TYPED_IN_PLACE = ("record_list", "number_tuple")

# QDoubleSpinBox needs finite bounds; the spec's min/max win when present.
_FLOAT_MIN, _FLOAT_MAX = -1e12, 1e12
_INT_MIN, _INT_MAX = -2_000_000_000, 2_000_000_000
_FLOAT_DECIMALS = 6

#: A13: what a required field's label ends with, and the tooltip's lead while
#: the field is empty
REQUIRED_MARK = " *"
NEEDED_TEXT = "Needed."
NEEDED_FOR_MOST_TEXT = "Needed for most runs."


class _FormLabel(QLabel):
    """A word-wrapped row label whose height is the height it needs.

    QFormLayout sizes a row from ``label.heightForWidth(<label column
    width>)`` but draws the label only ``min(<column width>,
    label.sizeHint().width())`` wide - and a word-wrapped QLabel's size hint
    is a deliberately narrow width (Qt wraps it at about 20-80 average
    characters). The row then came out one line tall while the narrower label
    needed two or three, and its last line(s) were cut off (G3c, seen on
    Windows with Segoe UI; the offscreen test font never wrapped that way).
    Answering ``heightForWidth`` for the width the label is actually drawn at
    makes every row tall enough. For any wider placement the answer is a
    little generous (spare space under the text), never short.
    """

    def heightForWidth(self, width: int) -> int:  # noqa: N802 - Qt override
        return super().heightForWidth(min(width, self.sizeHint().width()))


class _EmptyMarker(QWidget):
    """A13: the 1 px brand-red border drawn OVER an empty required editor.

    A transparent child that only paints the border and lets every mouse
    event through, so the editor keeps its native frame, size and padding -
    a style-sheet border replaced the native frame and made an empty field
    6 px shorter than the others (review REQUIRED-3)."""

    def __init__(self, editor: QWidget) -> None:
        super().__init__(editor)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.color = QColor(palette.REQUIRED_BORDER)
        editor.installEventFilter(self)
        self.setGeometry(editor.rect())
        self.hide()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt override
        if watched is self.parent() and event.type() == QEvent.Type.Resize:
            self.setGeometry(self.parentWidget().rect())
        return False

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        pen = QPen(self.color, 1)
        pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)   # square corners at any scale
        painter.setPen(pen)
        # the stroke is centred on the path: half a pixel in keeps all four
        # lines inside the widget at any display scale (review REG-4)
        painter.drawRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5))


class ParamForm(QWidget):
    """A form widget generated from a :class:`ParamSpec`."""

    #: A field's value changed by the operator (not by set_values): its key.
    #: The engine panel marks the current preset "(modified)" on it (A4).
    value_edited = Signal(str)
    #: A13: the required marks were brought up to date - after any change,
    #: an operator's edit or set_values (presets, reset, a restore) alike
    marks_changed = Signal()

    def __init__(
        self,
        spec: ParamSpec,
        parent: QWidget | None = None,
        *,
        state_key: str | None = None,
    ) -> None:
        super().__init__(parent)
        self._spec = spec
        #: "engine/action" - namespaces the remembered collapsed state.
        self._state_key = state_key
        self._widgets: dict[str, QWidget] = {}
        self._row_layout: dict[str, QFormLayout] = {}
        self._sections: dict[str | None, QGroupBox | None] = {}
        self._contents: dict[str | None, QWidget] = {}
        #: the current preset's name: the virtual 'preset' visible_when field (A4)
        self._preset_name: str | None = None
        #: True while set_values runs - programmatic changes are not edits
        self._applying = False
        #: A13: the required fields, their editors' own tooltips, and which
        #: of them are marked empty now
        self._required_keys = [f.key for f in spec if f.required]
        self._base_tips: dict[str, str] = {}
        self._marked_empty: dict[str, bool] = {}
        self._markers: dict[str, _EmptyMarker] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        for group in spec.groups():
            outer.addWidget(self._build_section(group))

        for key in spec.controllers():
            self._change_signal(self._widgets[key]).connect(self._refresh_visibility)
        for key, widget in self._widgets.items():
            self._edit_signal(widget).connect(lambda *_args, k=key: self._on_edited(k))
        for key in self._required_keys:
            self._base_tips[key] = self._widgets[key].toolTip()
            self._edit_signal(self._widgets[key]).connect(self._refresh_required)
        self._refresh_visibility()

    # ------------------------------------------------------------------ #

    @property
    def spec(self) -> ParamSpec:
        return self._spec

    @property
    def state_key(self) -> str | None:
        return self._state_key

    def widget(self, key: str) -> QWidget:
        return self._widgets[key]

    def label_widget(self, key: str) -> QWidget | None:
        """The QLabel paired with *key*'s widget (None for an unlabelled row)."""
        return self._row_layout[key].labelForField(self._widgets[key])

    def section(self, group: str | None) -> QGroupBox | None:
        """The group box of a titled section; ``None`` for the untitled one."""
        return self._sections[group]

    def is_section_collapsed(self, group: str) -> bool:
        box = self._sections[group]
        return bool(box is not None and box.isCheckable() and not box.isChecked())

    def is_visible(self, key: str) -> bool:
        """Whether *key*'s row is currently shown (spec rule, not Qt state)."""
        return self._spec.is_visible(key, self._visibility_values())

    # -- the virtual 'preset' field (amendment A4) --------------------------- #

    @property
    def preset_name(self) -> str | None:
        return self._preset_name

    def set_preset_name(self, name: str | None) -> None:
        """Tell the form which preset is current. It is never a widget: it only
        feeds ``visible_when`` rules that name the virtual field ``preset``."""
        self._preset_name = name
        self._refresh_visibility()

    # -- building ---------------------------------------------------------- #

    def _build_section(self, group: str | None) -> QWidget:
        contents = QWidget(self)
        form = QFormLayout(contents)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        # Layout policy (A2 follow-up, 2026-11-09): a row too wide for the
        # panel wraps instead of widening the form into a horizontal
        # scrollbar - the label breaks into lines (word wrap, below) and the
        # field drops under it (WrapLongRows). Short rows are unaffected.
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        if group is not None:
            form.setContentsMargins(0, 0, 0, 0)
        for field in self._spec.fields_in(group):
            widget = self._make_widget(field)
            if field.help and field.type not in _HINTED_TYPES:
                widget.setToolTip(field.help)
            self._widgets[field.key] = widget
            self._row_layout[field.key] = form
            text = field.label + (REQUIRED_MARK if field.required else "")
            label = _FormLabel(text, contents)
            label.setWordWrap(True)
            if field.required:
                label.setStyleSheet("color: {0};".format(palette.REQUIRED_LABEL))
            label.setBuddy(widget)              # what addRow(str, widget) did: accessible name, mnemonics
            form.addRow(label, widget)
        self._contents[group] = contents

        if group is None:
            self._sections[group] = None
            return contents

        box = QGroupBox(group, self)
        inner = QVBoxLayout(box)
        inner.addWidget(contents)
        if self._spec.is_collapsed(group):
            # Checkable: the tick is the expand/collapse control. Qt only
            # DISABLES children when unchecked, so hide the contents ourselves.
            box.setCheckable(True)
            remembered = settings.section_collapsed(self._state_key, group)
            collapsed = True if remembered is None else remembered
            box.setChecked(not collapsed)
            contents.setVisible(not collapsed)
            box.toggled.connect(lambda expanded, g=group: self._on_section_toggled(g, expanded))
        self._sections[group] = box
        return box

    def _on_section_toggled(self, group: str, expanded: bool) -> None:
        self._contents[group].setVisible(expanded)
        settings.set_section_collapsed(self._state_key, group, not expanded)
        self._refresh_required()

    def _make_widget(self, field: ParamField) -> QWidget:
        if field.type == "float":
            box = QDoubleSpinBox(self)
            box.setDecimals(_FLOAT_DECIMALS)
            box.setRange(
                field.min if field.min is not None else _FLOAT_MIN,
                field.max if field.max is not None else _FLOAT_MAX,
            )
            box.setValue(float(field.default))
            return box

        if field.type == "int":
            box = QSpinBox(self)
            box.setRange(
                int(field.min) if field.min is not None else _INT_MIN,
                int(field.max) if field.max is not None else _INT_MAX,
            )
            box.setValue(int(field.default))
            return box

        if field.type == "bool":
            check = QCheckBox(self)
            check.setChecked(bool(field.default))
            return check

        if field.type == "choice":
            # keeps its natural width (the longest label, never cut off); a
            # row too wide for the panel wraps under its label instead
            combo = QComboBox(self)
            assert field.choices is not None
            for choice in field.choices:
                # the label is display only - currentData() is the saved value
                combo.addItem(field.label_for(choice), userData=choice)
            combo.setCurrentIndex(field.choices.index(field.default))
            return combo

        if field.type == "edge_list":
            # the help text is the hint label under the table, not a tooltip
            edges = EdgeListWidget(hint=field.help, parent=self)
            edges.set_value(field.default)
            return edges

        if field.type in ("xyz_list", "indexed_xyz_list"):
            rows = XyzListWidget(
                indexed=field.type == "indexed_xyz_list", hint=field.help, parent=self
            )
            rows.set_value(field.default)
            return rows

        if field.type == "record_list":
            assert field.columns is not None  # guaranteed by ParamField.from_dict
            records = RecordListWidget(field.columns, hint=field.help, parent=self)
            records.set_value(field.default)
            return records

        if field.type == "number_tuple":
            boxes = NumberTupleWidget(field, parent=self)
            boxes.set_value(field.default)
            return boxes

        # str
        edit = QLineEdit(self)
        edit.setText(str(field.default))
        return edit

    @staticmethod
    def _change_signal(widget: QWidget):
        """The signal that fires when a controller's value changes."""
        if isinstance(widget, QComboBox):
            return widget.currentIndexChanged
        if isinstance(widget, QCheckBox):
            return widget.toggled
        raise TypeError("only choice and bool fields can control visibility")

    @staticmethod
    def _edit_signal(widget: QWidget):
        """The signal that fires when a field's value changes, for every type."""
        if isinstance(widget, (QDoubleSpinBox, QSpinBox)):
            return widget.valueChanged
        if isinstance(widget, QCheckBox):
            return widget.toggled
        if isinstance(widget, QComboBox):
            return widget.currentIndexChanged
        if isinstance(widget, QLineEdit):
            return widget.textChanged
        return widget.changed          # the list widgets

    def _on_edited(self, key: str) -> None:
        if not self._applying:
            self.value_edited.emit(key)

    # -- visibility --------------------------------------------------------- #

    def _raw_values(self) -> dict[str, Any]:
        raw: dict[str, Any] = {}
        for field in self._spec:
            widget = self._widgets[field.key]
            if field.type in ("float", "int"):
                raw[field.key] = widget.value()
            elif field.type == "bool":
                raw[field.key] = widget.isChecked()
            elif field.type == "choice":
                raw[field.key] = widget.currentData()
            elif field.type in _LIST_TYPES:
                raw[field.key] = widget.value()
            else:
                raw[field.key] = widget.text()
        return raw

    def _visibility_values(self) -> dict[str, Any]:
        """The raw values plus the virtual ``preset`` field (A4), unless the
        file declares a real field by that name."""
        values = self._raw_values()
        if PRESET_FIELD_KEY not in self._spec:
            values[PRESET_FIELD_KEY] = self._preset_name
        return values

    def _refresh_visibility(self) -> None:
        """Show/hide every conditional row for the current controller values.

        Only the label and widget are toggled - values are never touched.
        """
        raw = self._visibility_values()
        for field in self._spec:
            if field.visible_when is None:
                continue
            shown = self._spec.is_visible(field.key, raw)
            widget = self._widgets[field.key]
            widget.setVisible(shown)
            label = self._row_layout[field.key].labelForField(widget)
            if label is not None:
                label.setVisible(shown)
        self._refresh_required()

    # -- required fields (amendment A13) ----------------------------------------- #

    def empty_required(self, *, confirm: bool = False) -> list[ParamField]:
        """The shown fields that must be filled (``required: true``; with
        *confirm*, those that should be: "confirm") and are empty now, in the
        order the form shows them (sections by first appearance - review
        REQUIRED-4). A hidden field is never among them."""
        found = {f.key: f for f in self._spec.empty_required(self._visibility_values(), confirm=confirm)}
        return [
            found[f.key]
            for group in self._spec.groups()
            for f in self._spec.fields_in(group)
            if f.key in found
        ]

    def empty_marker(self, key: str) -> "_EmptyMarker | None":
        """The border drawn over *key*'s editor (None before it was needed)."""
        return self._markers.get(key)

    def is_marked_empty(self, key: str) -> bool:
        """Whether *key*'s editor carries the empty-required border now."""
        return self._marked_empty.get(key, False)

    def editor(self, key: str) -> QWidget:
        """The part of *key*'s widget that is the editor: the table of a list
        field, the widget itself otherwise."""
        widget = self._widgets[key]
        table = widget.findChild(QTableWidget) if self._spec.field(key).type in _LIST_TYPES else None
        return table if table is not None else widget

    def group_of(self, key: str) -> str | None:
        return self._spec.field(key).group

    def reveal(self, key: str) -> QWidget:
        """Open *key*'s group if it is collapsed and give its editor the
        focus (a list field: its first entry box). Returns the focused widget,
        for the caller to scroll to."""
        group = self._spec.field(key).group
        box = self._sections.get(group)
        if box is not None and box.isCheckable() and not box.isChecked():
            box.setChecked(True)
        widget = self._widgets[key]
        target = widget
        if isinstance(widget, (RecordListWidget, NumberTupleWidget)):
            target = widget.focus_target()           # the first problem cell or box, else the first
            return target
        if self._spec.field(key).type in _LIST_TYPES:
            entries = [
                child for child in widget.findChildren(QWidget)
                if isinstance(child, (QAbstractSpinBox, QLineEdit))
            ]
            target = entries[0] if entries else widget
        target.setFocus(Qt.FocusReason.OtherFocusReason)
        return target

    def problem_key(self) -> str | None:
        """The first field, in file order as :meth:`values` checks them, whose
        widget holds what the field refuses (an A10 widget typed in place);
        None when there is none."""
        raw = self._raw_values()
        for field in self._spec:
            if field.type not in _TYPED_IN_PLACE:
                continue
            try:
                field.check(raw[field.key])
            except Exception:  # noqa: BLE001 - ParamsError, or anything a typed cell can cause
                return field.key
        return None

    def _refresh_required(self, *_args) -> None:
        """Border, tooltip and group marks for the values shown now."""
        if not self._required_keys:
            return
        values = self._visibility_values()
        empty = {f.key for f in self._spec.empty_required(values)}
        empty |= {f.key for f in self._spec.empty_required(values, confirm=True)}
        for key in self._required_keys:
            field = self._spec.field(key)
            marked = key in empty
            marker = self._markers.get(key)
            if marked and marker is None:
                marker = self._markers[key] = _EmptyMarker(self.editor(key))
            if marker is not None:
                marker.setVisible(marked)
                if marked:
                    marker.raise_()
            tip = self._base_tips.get(key, "")
            if marked:
                lead = NEEDED_TEXT if field.must_fill else NEEDED_FOR_MOST_TEXT
                if field.required_note:
                    lead += " " + field.required_note
                tip = lead + ("\n\n" + tip if tip else "")
            self._widgets[key].setToolTip(tip)
            self._marked_empty[key] = marked
        for group, box in self._sections.items():
            if box is None:
                continue
            collapsed = box.isCheckable() and not box.isChecked()
            hides_one = collapsed and any(f.key in empty for f in self._spec.fields_in(group))
            box.setTitle(group + (REQUIRED_MARK if hides_one else ""))
        self.marks_changed.emit()

    # -- values -------------------------------------------------------------- #

    def raw_values(self) -> dict[str, Any]:
        """What every widget holds right now - EVERY field, hidden ones
        included - without the spec's check. The engine panel remembers the
        form with this (amendment A5): a value the operator left half-typed is
        kept as it is, and is checked when it is restored."""
        return self._raw_values()

    def entry_state(self) -> dict[str, Any]:
        """Per list field, what is typed in its entry boxes but not added yet
        (see the list widgets) - and, per A10 field, every cell's or box's
        text as typed. Not a value: the engine panel carries it across a
        rebuild within a session; it is never written to a file."""
        return {
            key: widget.entry_state()
            for key, widget in self._widgets.items()
            if hasattr(widget, "entry_state")
        }

    def set_entry_state(self, state: Any) -> None:
        """Put back what :meth:`entry_state` returned. Not an edit."""
        if not isinstance(state, dict):
            return
        self._applying = True
        try:
            for key, entry in state.items():
                widget = self._widgets.get(key)
                if widget is not None and hasattr(widget, "set_entry_state"):
                    widget.set_entry_state(entry)
        finally:
            self._applying = False
        self._refresh_visibility()

    def restorable_keys(self, values: Any, state: Any) -> set[str]:
        """The A10 fields whose stored value in *values* their check refuses
        (a row still being filled, a partial tuple) but whose typed texts
        *state* (an :meth:`entry_state`) puts back: a rebuild within a session
        shows them again, so they are not "no longer valid" (review W1)."""
        if not isinstance(values, dict) or not isinstance(state, dict):
            return set()
        kept = set()
        for field in self._spec:
            if field.type not in _TYPED_IN_PLACE or field.key not in values or field.key not in state:
                continue
            widget = self._widgets[field.key]
            if not widget.accepts_entry_state(state[field.key]):
                continue                         # the params file changed: a real drop (review N2)
            try:
                field.check(values[field.key])
            except Exception:  # noqa: BLE001 - refused: the typed texts bring it back
                kept.add(field.key)
        return kept

    def hidden_note(self, key: str) -> str:
        """Where a hidden field is shown: "the field is hidden; it shows when
        <controller> is <value>" ('' for a field that is shown)."""
        if self.is_visible(key):
            return ""
        rule = self._spec.field(key).visible_when
        hidden_by = []
        while rule is not None:
            if self._spec.is_virtual(rule.field):
                hidden_by.append("under the preset {0}".format(" or ".join(map(str, rule.values))))
                break
            controller = self._spec.field(rule.field)
            if controller.type == "bool":
                wanted = "ticked" if rule.values == (True,) else "not ticked" if rule.values == (False,) else \
                    "ticked or not"
                hidden_by.append("when {0} is {1}".format(controller.label, wanted))
            else:
                hidden_by.append("when {0} is {1}".format(
                    controller.label, " or ".join(controller.label_for(value) for value in rule.values)))
            rule = controller.visible_when if not self._spec.is_visible(controller.key, self._visibility_values()) \
                else None
        return "the field is hidden; it shows " + " and ".join(hidden_by)

    def values(self) -> dict[str, Any]:
        """Current form values - EVERY field, hidden ones included - validated
        and coerced by the spec."""
        return self._spec.validate(self._raw_values())

    def set_values(self, values: dict[str, Any]) -> None:
        """Programmatically fill the form (tests, presets). Missing keys take
        the params defaults (validate fills them in), so a partial preset
        leaves a complete, defined form. Not an edit: ``value_edited`` stays
        silent."""
        checked = self._spec.validate(values)
        self._applying = True
        try:
            for field in self._spec:
                self._set_widget(field, checked[field.key])
        finally:
            self._applying = False
        self._refresh_visibility()

    def _set_widget(self, field: ParamField, value: Any) -> None:
        """Show one checked value in its field's widget."""
        widget = self._widgets[field.key]
        if field.type in ("float", "int"):
            widget.setValue(value)
        elif field.type == "bool":
            widget.setChecked(value)
        elif field.type == "choice":
            assert field.choices is not None
            widget.setCurrentIndex(field.choices.index(value))
        elif field.type in _LIST_TYPES:
            widget.set_value(value)
        else:
            widget.setText(value)

    def apply_values(self, values: dict[str, Any]) -> list[str]:
        """Set *values* - some fields only - as the operator would (A11: a
        pre-flight's fix, applied over the CURRENT values). Only the named
        fields' widgets change; every other field keeps what it holds, typed
        texts included. ``value_edited`` fires for each field whose value
        changed (a preset then reads "(modified)"); the visibility and the
        required marks follow. Returns the keys that changed. Raises
        ParamsError, changing nothing, for a key or value the spec refuses."""
        unknown = [key for key in values if key not in self._spec]
        if unknown:
            raise ParamsError("unknown parameter(s): {0}".format(", ".join(sorted(unknown))))
        checked = {key: self._spec.field(key).check(value) for key, value in values.items()}
        before = self._raw_values()
        self._applying = True
        try:
            for key, value in checked.items():
                self._set_widget(self._spec.field(key), value)
        finally:
            self._applying = False
        self._refresh_visibility()
        after = self._raw_values()
        changed = [key for key in checked if before[key] != after[key]]
        for key in changed:
            self.value_edited.emit(key)
        return changed

    def unfit(self, values: dict[str, Any]) -> list[str]:
        """The values the form's widgets cannot hold exactly, one line per
        key ('' list when all fit): a number outside its spin box's range, a
        number with more decimals than the box shows, a text longer than the
        box takes. An import or a fix is checked with this before anything
        is applied - nothing is clamped or rounded silently (Mohammad,
        2026-11-25). *values* must already pass the fields' checks."""
        problems = []
        for key, value in values.items():
            if key not in self._spec:
                continue
            field = self._spec.field(key)
            widget = self._widgets[key]
            if field.type in ("float", "int") and isinstance(value, (int, float)) and not isinstance(value, bool):
                low, high = widget.minimum(), widget.maximum()
                if not low <= value <= high:
                    problems.append("key {0!r}: the form cannot hold {1!r} - its box takes {2:g} to {3:g}".format(
                        key, value, low, high))
                elif field.type == "float" and round(value, widget.decimals()) != value:
                    problems.append("key {0!r}: the form cannot hold {1!r} - its box shows {2} decimals".format(
                        key, value, widget.decimals()))
            elif field.type == "str" and isinstance(value, str):
                length = len(value.encode("utf-16-le", errors="surrogatepass")) // 2   # as the box counts
                if length > widget.maxLength():
                    counted = "" if length == len(value) else " ({0} as the box counts them)".format(length)
                    problems.append("key {0!r}: the form cannot hold a text of {1} characters{2} - its box "
                                    "takes {3}".format(key, len(value), counted, widget.maxLength()))
        return problems

    def reset_to_defaults(self) -> None:
        self.set_values(self._spec.defaults())
