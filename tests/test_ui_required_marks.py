"""Amendment A13 (2026-11-24): required fields visible at a glance in the
form - the label colour and mark, the empty border on and off, the tooltip
lead, the collapsed group's mark; hidden fields are never marked."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QImage

from lithocloud.core import ParamSpec
from lithocloud.ui import palette, settings
from lithocloud.ui.param_form import NEEDED_FOR_MOST_TEXT, NEEDED_TEXT, REQUIRED_MARK, ParamForm

NOTE = "It names the output files; leave it empty for a test run."


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch, tmp_path: Path):
    """Never the registry: a collapsed group's state is a setting."""
    new_ini, legacy_ini = str(tmp_path / "lithocloud.ini"), str(tmp_path / "legacy.ini")
    monkeypatch.setattr(settings, "_store", lambda: QSettings(new_ini, QSettings.Format.IniFormat))
    monkeypatch.setattr(settings, "_legacy_store", lambda: QSettings(legacy_ini, QSettings.Format.IniFormat))


SPEC = ParamSpec.from_dict({"version": 2, "fields": [
    {"key": "site", "label": "Site name", "type": "str", "default": "", "required": True,
     "help": "Where the cloud was taken."},
    {"key": "tag", "label": "Run tag", "type": "str", "default": "", "required": "confirm",
     "required_note": NOTE},
    {"key": "plain", "label": "Plain", "type": "str", "default": ""},
    {"key": "mode", "label": "Mode", "type": "choice", "default": "simple", "choices": ["simple", "expert"]},
    {"key": "expert_note", "label": "Expert note", "type": "str", "default": "", "required": True,
     "visible_when": {"field": "mode", "in": ["expert"]}},
    {"key": "operator", "label": "Operator", "type": "str", "default": "", "required": True,
     "group": "Details", "collapsed": True},
    {"key": "stations", "label": "Stations", "type": "xyz_list", "default": [], "required": True,
     "group": "Details", "help": "One row per scanner station."},
]})


@pytest.fixture()
def form(qtbot) -> ParamForm:
    widget = ParamForm(SPEC, state_key="test/marks")
    qtbot.addWidget(widget)
    widget.resize(500, 600)
    widget.show()
    return widget


def label_text(form: ParamForm, key: str) -> str:
    return form.label_widget(key).text()


def test_required_labels_end_with_the_mark_in_the_red_shade(form: ParamForm) -> None:
    for key, label in (("site", "Site name"), ("tag", "Run tag"), ("operator", "Operator"),
                       ("expert_note", "Expert note")):
        assert label_text(form, key) == label + REQUIRED_MARK
        assert palette.REQUIRED_LABEL in form.label_widget(key).styleSheet()
    assert label_text(form, "plain") == "Plain"
    assert form.label_widget("plain").styleSheet() == ""


def marker_shown(form: ParamForm, key: str) -> bool:
    marker = form.empty_marker(key)
    return marker is not None and not marker.isHidden()     # its own flag (a group may be closed)


def test_the_empty_border_comes_and_goes_with_the_value(form: ParamForm) -> None:
    editor = form.widget("site")
    assert form.is_marked_empty("site") and marker_shown(form, "site")
    marker = form.empty_marker("site")
    assert marker.parent() is editor and marker.geometry() == editor.rect()
    assert marker.color.name().upper() == palette.REQUIRED_BORDER
    editor.setText("Francon")
    assert not form.is_marked_empty("site") and not marker_shown(form, "site")
    editor.setText("   ")                                         # blank after trimming = empty
    assert form.is_marked_empty("site") and marker_shown(form, "site")


@pytest.mark.parametrize("scale", [1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0])
@pytest.mark.parametrize("size", [(40, 20), (37, 23)])
def test_all_four_lines_are_painted_inside_the_editor(form: ParamForm, scale: float, size) -> None:
    """Review REG-4 and TESTS-5(c): the border is really painted, and at a
    fractional display scale the right and bottom lines reach the edge too -
    corners included (the default bevel join cut them from 150 %)."""
    marker = form.empty_marker("site")
    marker.resize(*size)
    width, height = round(size[0] * scale), round(size[1] * scale)
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.setDevicePixelRatio(scale)
    image.fill(Qt.GlobalColor.transparent)
    marker.render(image)
    red = marker.color.rgb()
    edges = {
        "left": image.pixel(0, height // 2), "right": image.pixel(width - 1, height // 2),
        "top": image.pixel(width // 2, 0), "bottom": image.pixel(width // 2, height - 1),
        "top left": image.pixel(0, 0), "top right": image.pixel(width - 1, 0),
        "bottom left": image.pixel(0, height - 1), "bottom right": image.pixel(width - 1, height - 1),
    }
    assert {name: pixel == red for name, pixel in edges.items()} == dict.fromkeys(edges, True)
    assert image.pixel(width // 2, height // 2) != red                   # the middle stays clear


def test_the_border_keeps_the_editors_native_frame_and_size(form: ParamForm) -> None:
    """Review REQUIRED-3: a style-sheet border made an empty field shorter."""
    site, plain = form.widget("site"), form.widget("plain")
    assert site.styleSheet() == "" and plain.styleSheet() == ""
    assert site.sizeHint() == plain.sizeHint()
    before = site.sizeHint()
    site.setText("x")
    assert site.sizeHint() == before


def test_the_tooltip_leads_with_needed(form: ParamForm) -> None:
    assert form.widget("site").toolTip() == NEEDED_TEXT + "\n\nWhere the cloud was taken."
    assert form.widget("tag").toolTip() == NEEDED_FOR_MOST_TEXT + " " + NOTE
    form.widget("site").setText("Francon")
    form.widget("tag").setText("t1")
    assert form.widget("site").toolTip() == "Where the cloud was taken."
    assert form.widget("tag").toolTip() == ""


def test_a_list_field_marks_its_table(form: ParamForm) -> None:
    table = form.editor("stations")
    assert table is not form.widget("stations")
    assert table.metaObject().className() == "QTableWidget"
    assert form.is_marked_empty("stations") and form.empty_marker("stations").parent() is table
    assert marker_shown(form, "stations")
    form.widget("stations").set_value([[1.0, 2.0, 3.0]])
    assert not form.is_marked_empty("stations") and not marker_shown(form, "stations")


def test_a_collapsed_group_with_an_empty_required_field_shows_the_mark(form: ParamForm) -> None:
    box = form.section("Details")
    assert form.is_section_collapsed("Details")
    assert box.title() == "Details" + REQUIRED_MARK
    box.setChecked(True)                                          # expanded: the fields show it
    assert box.title() == "Details"
    box.setChecked(False)
    form.widget("operator").setText("M. N.")
    form.widget("stations").set_value([[0.0, 0.0, 0.0]])
    assert box.title() == "Details"                               # nothing empty inside


def test_a_hidden_field_is_never_required(form: ParamForm) -> None:
    assert not form.is_marked_empty("expert_note")
    assert "expert_note" not in [f.key for f in form.empty_required()]
    form.widget("mode").setCurrentIndex(1)                        # expert: shown
    assert form.is_marked_empty("expert_note")
    assert "expert_note" in [f.key for f in form.empty_required()]
    form.widget("mode").setCurrentIndex(0)
    assert not form.is_marked_empty("expert_note")


def test_empty_required_lists_both_kinds_in_form_order(form: ParamForm) -> None:
    assert [f.key for f in form.empty_required()] == ["site", "operator", "stations"]
    assert [f.key for f in form.empty_required(confirm=True)] == ["tag"]


def test_values_applied_by_a_preset_or_a_restore_update_the_marks(form: ParamForm) -> None:
    form.set_values({**SPEC.defaults(), "site": "Francon", "operator": "M. N."})   # set_values, as A4 / A5 do
    assert not form.is_marked_empty("site") and not form.is_marked_empty("operator")
    assert form.is_marked_empty("stations")
    form.set_values(SPEC.defaults())
    assert form.is_marked_empty("site")


def test_reveal_opens_the_group_and_focuses_the_editor(form: ParamForm, qtbot) -> None:
    form.activateWindow()
    target = form.reveal("stations")
    assert not form.is_section_collapsed("Details")
    assert target.metaObject().className() == "QLineEdit"           # the X box of the list
    assert target.parent() is form.widget("stations")
    qtbot.waitUntil(lambda: target.hasFocus(), timeout=2_000)


def test_a_form_without_required_fields_is_unchanged(qtbot) -> None:
    plain = ParamForm(ParamSpec.from_dict({"version": 2, "fields": [
        {"key": "a", "type": "str", "default": ""}]}))
    qtbot.addWidget(plain)
    assert plain.label_widget("a").text() == "a" and plain.widget("a").styleSheet() == ""
    assert plain.empty_required() == [] and plain.empty_marker("a") is None


def test_empty_required_follows_the_form_order_not_the_file_order(qtbot) -> None:
    """Review REQUIRED-4: sections show in first-appearance order."""
    spec = ParamSpec.from_dict({"version": 2, "fields": [
        {"key": "site", "label": "Site", "type": "str", "default": "", "required": True},
        {"key": "operator", "label": "Operator", "type": "str", "default": "", "required": True,
         "group": "Details", "collapsed": True},
        {"key": "tag", "label": "Tag", "type": "str", "default": "", "required": True},
    ]})
    interleaved = ParamForm(spec, state_key="test/order")
    qtbot.addWidget(interleaved)
    assert [f.key for f in interleaved.empty_required()] == ["site", "tag", "operator"]


def test_marks_changed_is_emitted_for_set_values_too(form: ParamForm) -> None:
    seen: list[bool] = []
    form.marks_changed.connect(lambda: seen.append(True))
    form.set_values({**SPEC.defaults(), "site": "Francon"})          # a preset or a restore
    assert seen
