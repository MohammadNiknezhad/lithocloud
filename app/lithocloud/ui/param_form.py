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
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from lithocloud.core import PRESET_FIELD_KEY, ParamField, ParamSpec

from . import settings
from .edge_list_widget import EdgeListWidget
from .xyz_list_widget import XyzListWidget

#: Types whose help text is a hint label inside the widget, not a tooltip.
_HINTED_TYPES = ("edge_list", "xyz_list", "indexed_xyz_list")
#: Types whose widget speaks value() / set_value(list).
_LIST_TYPES = ("edge_list", "xyz_list", "indexed_xyz_list")

# QDoubleSpinBox needs finite bounds; the spec's min/max win when present.
_FLOAT_MIN, _FLOAT_MAX = -1e12, 1e12
_INT_MIN, _INT_MAX = -2_000_000_000, 2_000_000_000
_FLOAT_DECIMALS = 6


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


class ParamForm(QWidget):
    """A form widget generated from a :class:`ParamSpec`."""

    #: A field's value changed by the operator (not by set_values): its key.
    #: The engine panel marks the current preset "(modified)" on it (A4).
    value_edited = Signal(str)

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

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        for group in spec.groups():
            outer.addWidget(self._build_section(group))

        for key in spec.controllers():
            self._change_signal(self._widgets[key]).connect(self._refresh_visibility)
        for key, widget in self._widgets.items():
            self._edit_signal(widget).connect(lambda *_args, k=key: self._on_edited(k))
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
            label = _FormLabel(field.label, contents)
            label.setWordWrap(True)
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

    # -- values -------------------------------------------------------------- #

    def raw_values(self) -> dict[str, Any]:
        """What every widget holds right now - EVERY field, hidden ones
        included - without the spec's check. The engine panel remembers the
        form with this (amendment A5): a value the operator left half-typed is
        kept as it is, and is checked when it is restored."""
        return self._raw_values()

    def entry_state(self) -> dict[str, Any]:
        """Per list field, what is typed in its entry boxes but not added yet
        (see the list widgets). Not a value: the engine panel carries it across
        a rebuild within a session; it is never written to a file."""
        return {
            key: widget.entry_state()
            for key, widget in self._widgets.items()
            if hasattr(widget, "entry_state")
        }

    def set_entry_state(self, state: Any) -> None:
        """Put back what :meth:`entry_state` returned. Not an edit."""
        if not isinstance(state, dict):
            return
        for key, entry in state.items():
            widget = self._widgets.get(key)
            if widget is not None and hasattr(widget, "set_entry_state"):
                widget.set_entry_state(entry)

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
                widget = self._widgets[field.key]
                value = checked[field.key]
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
        finally:
            self._applying = False
        self._refresh_visibility()

    def reset_to_defaults(self) -> None:
        self.set_values(self._spec.defaults())
