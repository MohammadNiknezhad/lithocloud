"""Form generation from a params JSON (session-2 acceptance criterion)."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QLineEdit,
    QScrollArea,
    QSpinBox,
)

from lithocloud.core import ParamsError, ParamSpec, load_params
from lithocloud.ui.param_form import ParamForm

FULL_SPEC = {
    "version": 1,
    "fields": [
        {
            "key": "voxel",
            "label": "Voxel size (m)",
            "type": "float",
            "default": 0.05,
            "min": 0.001,
            "max": 5.0,
            "help": "Edge length.",
        },
        {"key": "iters", "label": "Iterations", "type": "int", "default": 30, "min": 1, "max": 500},
        {"key": "tag", "label": "Tag", "type": "str", "default": "run"},
        {"key": "keep", "label": "Keep intensity", "type": "bool", "default": True},
        {
            "key": "method",
            "label": "Method",
            "type": "choice",
            "default": "centroid",
            "choices": ["centroid", "nearest"],
            "help": "Which point represents a voxel.",
        },
    ],
}


@pytest.fixture()
def form(qtbot) -> ParamForm:
    widget = ParamForm(ParamSpec.from_dict(FULL_SPEC))
    qtbot.addWidget(widget)
    return widget


def test_widget_types(form: ParamForm) -> None:
    assert isinstance(form.widget("voxel"), QDoubleSpinBox)
    assert isinstance(form.widget("iters"), QSpinBox)
    assert isinstance(form.widget("tag"), QLineEdit)
    assert isinstance(form.widget("keep"), QCheckBox)
    assert isinstance(form.widget("method"), QComboBox)


def test_defaults_appear_in_the_widgets(form: ParamForm) -> None:
    assert form.widget("voxel").value() == 0.05
    assert form.widget("iters").value() == 30
    assert form.widget("tag").text() == "run"
    assert form.widget("keep").isChecked() is True
    assert form.widget("method").currentText() == "centroid"


def test_min_max_reach_the_spinboxes(form: ParamForm) -> None:
    voxel = form.widget("voxel")
    assert voxel.minimum() == 0.001
    assert voxel.maximum() == 5.0

    iters = form.widget("iters")
    assert iters.minimum() == 1
    assert iters.maximum() == 500


def test_unbounded_numbers_get_wide_ranges(qtbot) -> None:
    spec = ParamSpec.from_dict(
        [{"key": "x", "type": "float", "default": 0.0}, {"key": "n", "type": "int", "default": 0}]
    )
    form = ParamForm(spec)
    qtbot.addWidget(form)

    assert form.widget("x").minimum() < -1e9
    assert form.widget("x").maximum() > 1e9
    assert form.widget("n").minimum() < -1e6


def test_help_becomes_a_tooltip(form: ParamForm) -> None:
    assert form.widget("voxel").toolTip() == "Edge length."
    assert form.widget("method").toolTip() == "Which point represents a voxel."
    assert form.widget("tag").toolTip() == ""  # no help given


def test_choice_offers_exactly_the_choices(form: ParamForm) -> None:
    combo = form.widget("method")
    assert [combo.itemText(i) for i in range(combo.count())] == ["centroid", "nearest"]


def test_values_returns_the_defaults_initially(form: ParamForm) -> None:
    assert form.values() == {
        "voxel": 0.05,
        "iters": 30,
        "tag": "run",
        "keep": True,
        "method": "centroid",
    }


def test_edited_widgets_round_trip(form: ParamForm) -> None:
    form.widget("voxel").setValue(0.25)
    form.widget("iters").setValue(99)
    form.widget("tag").setText("site-b")
    form.widget("keep").setChecked(False)
    form.widget("method").setCurrentIndex(1)

    assert form.values() == {
        "voxel": 0.25,
        "iters": 99,
        "tag": "site-b",
        "keep": False,
        "method": "nearest",
    }


def test_spinboxes_clamp_to_the_spec_bounds(form: ParamForm) -> None:
    """A user cannot type a value outside min/max - Qt clamps, spec agrees."""
    form.widget("voxel").setValue(999.0)
    assert form.widget("voxel").value() == 5.0
    form.values()  # validates without raising


def test_set_values_and_reset(form: ParamForm) -> None:
    form.set_values({"voxel": 1.5, "method": "nearest"})
    assert form.widget("voxel").value() == 1.5
    assert form.widget("method").currentText() == "nearest"

    form.reset_to_defaults()
    assert form.values() == form.spec.defaults()


def test_set_values_rejects_bad_input(form: ParamForm) -> None:
    with pytest.raises(ParamsError):
        form.set_values({"method": "bogus"})


def test_form_from_the_demo_engine_params(qtbot, repo_root: Path) -> None:
    """The real _demo params file produces a working form."""
    spec = load_params(repo_root / "engines" / "_demo" / "params_run.json")
    form = ParamForm(spec)
    qtbot.addWidget(form)

    values = form.values()
    assert values == spec.defaults()
    assert values["mode"] == "normal"


def test_form_from_the_reference_example(qtbot, examples_dir: Path) -> None:
    spec = load_params(examples_dir / "params_example.json")
    form = ParamForm(spec)
    qtbot.addWidget(form)
    assert form.values() == spec.defaults()


# --------------------------------------------------------------------------- #
# Layout policy (2026-11-09): a long label row wraps - never a horizontal
# scrollbar. Pinned at the studio's default engine-panel width.
# --------------------------------------------------------------------------- #

PANEL_WIDTH = 480
LONG_LABEL = ("Very long label text " * 10).strip()[:200]


def _in_panel(qtbot, spec: ParamSpec) -> tuple[ParamForm, QScrollArea]:
    """The form inside a scroll area the width of the engine panel, shown."""
    form = ParamForm(spec)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setWidget(form)
    qtbot.addWidget(scroll)
    scroll.resize(PANEL_WIDTH, 600)
    scroll.show()
    QApplication.processEvents()
    QApplication.processEvents()
    return form, scroll


def test_a_200_character_label_wraps_instead_of_a_horizontal_scrollbar(qtbot) -> None:
    assert len(LONG_LABEL) == 200
    spec = ParamSpec.from_dict(
        {
            "version": 1,
            "fields": [
                {"key": "long", "label": LONG_LABEL, "type": "float", "default": 1.0},
                {"key": "short", "label": "Short", "type": "int", "default": 1},
            ],
        }
    )
    form, scroll = _in_panel(qtbot, spec)

    assert scroll.horizontalScrollBar().maximum() == 0        # nothing to scroll sideways
    assert form.minimumSizeHint().width() <= PANEL_WIDTH
    label, field = form.label_widget("long"), form.widget("long")
    one_line = label.fontMetrics().height()
    assert label.height() > one_line                          # the label broke into lines
    assert field.geometry().top() >= label.geometry().bottom()  # and the field dropped under it
    # the short row of the same form is untouched: label beside its field
    assert form.widget("short").geometry().left() > form.label_widget("short").geometry().right()


def test_short_label_rows_stay_beside_their_fields(qtbot) -> None:
    form, scroll = _in_panel(qtbot, ParamSpec.from_dict(FULL_SPEC))
    assert scroll.horizontalScrollBar().maximum() == 0
    for key in form.spec.keys:
        label, field = form.label_widget(key), form.widget(key)
        assert field.geometry().left() > label.geometry().right(), key
        assert label.height() < 2 * label.fontMetrics().height(), key   # one line


def test_the_wrap_policy_is_set_on_every_section(qtbot) -> None:
    spec = ParamSpec.from_dict(
        {
            "version": 2,
            "fields": [
                {"key": "a", "label": "A", "type": "int", "default": 1},
                {"key": "b", "label": "B", "type": "int", "default": 2, "group": "More"},
            ],
        }
    )
    form = ParamForm(spec)
    qtbot.addWidget(form)
    for key in ("a", "b"):
        assert form._row_layout[key].rowWrapPolicy() == QFormLayout.RowWrapPolicy.WrapLongRows
        assert form.label_widget(key).wordWrap() is True
