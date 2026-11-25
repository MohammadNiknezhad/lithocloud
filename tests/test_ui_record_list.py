"""Amendment A10 (2026-11-25): the ``record_list`` widget - a table edited in
place; Add / Remove / Move; a cell checked as it is typed and named when Run
is pressed; the placeholder of an empty optional cell; Tab and Enter; and the
round trips: values / set_values, a preset with "(modified)", the remembered
form file, the A13 marks and Run rule."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit

from conftest import write_manifest
from lithocloud.core import ActionState, FormStateStore, ParamsError, ParamSpec, load_manifest
from lithocloud.core.form_state import restore_values
from lithocloud.ui import palette, settings
from lithocloud.ui.engine_panel import FILL_IT, EnginePanel
from lithocloud.ui.param_form import ParamForm
from lithocloud.ui.record_list_widget import PLACEHOLDER, RecordListWidget

COLUMNS = [
    {"key": "id", "label": "Set", "type": "int", "min": 0, "optional": True},
    {"key": "dip", "label": "Dip", "type": "float", "min": 0, "max": 90},
    {"key": "dipdir", "label": "Dip direction", "type": "float", "min": 0, "max": 360, "max_exclusive": True},
]
FIELD = {"key": "sets", "label": "Excluded sets", "type": "record_list", "default": [], "columns": COLUMNS,
         "help": "One row per set to leave out."}
ROWS = [{"id": 3, "dip": 62.0, "dipdir": 135.0}, {"dip": 10.5, "dipdir": 0.0}]


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch, tmp_path: Path):
    """Never the registry: a collapsed group's state is a setting."""
    new_ini, legacy_ini = str(tmp_path / "lithocloud.ini"), str(tmp_path / "legacy.ini")
    monkeypatch.setattr(settings, "_store", lambda: QSettings(new_ini, QSettings.Format.IniFormat))
    monkeypatch.setattr(settings, "_legacy_store", lambda: QSettings(legacy_ini, QSettings.Format.IniFormat))


@pytest.fixture(autouse=True)
def no_dialog_left_open(qtbot):
    """A dialog nobody answers would hang the suite: closed after 3 s, and
    the test fails at its end."""
    stuck: list = []
    first_seen: dict = {}

    def check() -> None:
        box = QApplication.activeModalWidget()
        if box is None:
            return
        if time.monotonic() - first_seen.setdefault(id(box), time.monotonic()) > 3.0:
            stuck.append(getattr(box, "text", lambda: str(box))())
            box.reject()

    timer = QTimer()
    timer.setInterval(250)
    timer.timeout.connect(check)
    timer.start()
    yield
    timer.stop()
    assert stuck == [], stuck


def field_spec(**extra) -> ParamSpec:
    return ParamSpec.from_dict({"version": 2, "fields": [{**FIELD, **extra}]})


@pytest.fixture()
def widget(qtbot) -> RecordListWidget:
    records = RecordListWidget(field_spec().field("sets").columns, hint="hint text")
    qtbot.addWidget(records)
    records.resize(520, 300)
    records.show()
    return records


@pytest.fixture()
def form(qtbot) -> ParamForm:
    built = ParamForm(field_spec(), state_key="test/records")
    qtbot.addWidget(built)
    built.resize(560, 420)
    built.show()
    return built


# -- the widget -------------------------------------------------------------------- #


def test_one_column_per_declared_column_with_its_label_and_bounds(widget: RecordListWidget) -> None:
    table = widget.table
    assert [table.horizontalHeaderItem(i).text() for i in range(table.columnCount())] == ["Set", "Dip", "Dip direction"]
    assert table.horizontalHeaderItem(2).toolTip() == "Dip direction: a number at least 0 and below 360"
    assert table.horizontalHeaderItem(0).toolTip() == "Set: a whole number at least 0; may stay empty"
    assert widget.value() == [] and widget.row_count() == 0


def test_rows_are_added_typed_moved_and_removed(widget: RecordListWidget) -> None:
    edits: list = []
    widget.changed.connect(lambda: edits.append(1))
    first = widget.add_row()
    widget.set_cell_text(first, 1, "62")
    widget.set_cell_text(first, 2, "135")
    second = widget.add_row()
    widget.set_cell_text(second, 0, "7")
    widget.set_cell_text(second, 1, "10.5")
    widget.set_cell_text(second, 2, " 0 ")
    assert widget.value() == [{"dip": 62.0, "dipdir": 135.0}, {"id": 7, "dip": 10.5, "dipdir": 0.0}]
    assert len(edits) >= 7                                                   # every step is an edit
    widget.table.setCurrentCell(1, 1)
    assert widget.move_current(-1) and widget.table.currentRow() == 0
    assert [row.get("id") for row in widget.value()] == [7, None]
    assert not widget.move_current(-1)                                       # already at the top
    assert widget.move_current(1) and [row.get("id") for row in widget.value()] == [None, 7]
    widget.table.setCurrentCell(0, 0)
    assert widget.remove_current() and widget.value() == [{"id": 7, "dip": 10.5, "dipdir": 0.0}]
    widget.table.setCurrentCell(-1, -1)
    assert not widget.remove_current() and widget.message == "Select a row in the table to remove it."


def test_the_buttons_follow_the_selection(widget: RecordListWidget) -> None:
    assert not widget._remove.isEnabled() and not widget._up.isEnabled() and not widget._down.isEnabled()
    widget.set_value(ROWS)
    widget.table.setCurrentCell(0, 0)
    assert widget._remove.isEnabled() and not widget._up.isEnabled() and widget._down.isEnabled()
    widget.table.setCurrentCell(1, 0)
    assert widget._up.isEnabled() and not widget._down.isEnabled()


def test_set_value_shows_the_rows_and_an_empty_optional_cell_shows_the_placeholder(widget: RecordListWidget) -> None:
    widget.set_value(ROWS)
    assert [[widget.cell_text(r, c) for c in range(3)] for r in range(2)] == [["3", "62.0", "135.0"], ["", "10.5", "0.0"]]
    assert widget.shows_placeholder(1, 0) and not widget.shows_placeholder(0, 0)
    assert not widget.shows_placeholder(1, 1)                                # only an optional column has one
    assert PLACEHOLDER == "–"
    assert widget.value() == ROWS


def test_the_placeholder_is_painted(widget: RecordListWidget) -> None:
    widget.set_value([{"dip": 1.0, "dipdir": 2.0}])
    widget.table.clearSelection()
    image = widget.table.viewport().grab().toImage()
    rect = widget.table.visualRect(widget.table.model().index(0, 0))
    inked = [image.pixelColor(x, y) for x in range(rect.left(), rect.right()) for y in range(rect.top(), rect.bottom())]
    background = image.pixelColor(rect.left() + 1, rect.top() + 1)
    assert any(colour != background for colour in inked)                     # the dash is drawn
    widget.set_cell_text(0, 1, "")                                            # an empty needed cell: no dash
    image = widget.table.viewport().grab().toImage()
    rect = widget.table.visualRect(widget.table.model().index(0, 1))
    background = image.pixelColor(rect.left() + 1, rect.top() + 1)
    assert all(image.pixelColor(x, y) == background
               for x in range(rect.left() + 1, rect.right() - 1) for y in range(rect.top() + 1, rect.bottom() - 1))


def test_a_cell_is_checked_as_it_is_entered(widget: RecordListWidget) -> None:
    widget.add_row()
    widget.set_cell_text(0, 1, "95")
    assert widget.is_marked(0, 1) and widget.table.item(0, 1).toolTip() == "95.0 is above the maximum 90"
    assert widget.message == "Row 1, Dip: 95.0 is above the maximum 90"
    assert not widget.is_marked(0, 2)                                         # empty: not marked before Run
    widget.set_cell_text(0, 1, "abc")
    assert widget.message == "Row 1, Dip: expected a number, got 'abc'"
    widget.set_cell_text(0, 0, "1.5")
    assert widget.is_marked(0, 0)
    widget.set_cell_text(0, 1, "45")
    widget.set_cell_text(0, 0, "2")
    assert not widget.is_marked(0, 1) and not widget.is_marked(0, 0) and widget.message == ""


def test_the_editor_turns_red_as_one_types(qtbot, widget: RecordListWidget) -> None:
    widget.add_row()
    widget.table.setCurrentCell(0, 1)
    widget.table.editItem(widget.table.item(0, 1))
    editor = widget.table.findChild(QLineEdit)
    assert editor is not None
    QTest.keyClicks(editor, "95")
    red = editor.palette().color(QPalette.ColorRole.Text).name().upper()
    assert red == palette.REQUIRED_LABEL and editor.toolTip() == "95.0 is above the maximum 90"
    assert widget.message == "Row 1, Dip: 95.0 is above the maximum 90"
    QTest.keyClick(editor, Qt.Key.Key_Backspace)                              # "9" is fine
    assert editor.palette().color(QPalette.ColorRole.Text).name().upper() != palette.REQUIRED_LABEL
    assert widget.message == ""


def test_tab_moves_across_the_cells(qtbot, widget: RecordListWidget) -> None:
    widget.set_value(ROWS)
    widget.table.setFocus()
    widget.table.setCurrentCell(0, 0)
    QTest.keyClick(widget.table, Qt.Key.Key_Tab)
    assert (widget.table.currentRow(), widget.table.currentColumn()) == (0, 1)
    QTest.keyClick(widget.table, Qt.Key.Key_Tab)
    QTest.keyClick(widget.table, Qt.Key.Key_Tab)
    assert (widget.table.currentRow(), widget.table.currentColumn()) == (1, 0)


def test_enter_on_the_last_row_adds_a_row(qtbot, widget: RecordListWidget) -> None:
    widget.set_value(ROWS)
    widget.table.setFocus()
    widget.table.setCurrentCell(0, 1)
    QTest.keyClick(widget.table, Qt.Key.Key_Return)                           # not the last row
    assert widget.row_count() == 2
    widget.table.setCurrentCell(1, 2)
    QTest.keyClick(widget.table, Qt.Key.Key_Return)
    assert widget.row_count() == 3 and widget.table.currentRow() == 2


def test_enter_in_an_editor_of_the_last_row_commits_it_and_adds_a_row(qtbot, widget: RecordListWidget) -> None:
    widget.add_row()
    widget.table.editItem(widget.table.item(0, 1))
    editor = widget.table.findChild(QLineEdit)
    QTest.keyClicks(editor, "30")
    QTest.keyClick(editor, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: widget.row_count() == 2, timeout=2_000)
    assert widget.cell_text(0, 1) == "30"


def test_the_buttons_wrap_on_a_narrow_panel(widget: RecordListWidget) -> None:
    two = widget._add.sizeHint().width() + 6 + widget._remove.sizeHint().width()
    lines = widget._buttons.lines(two)
    assert len(lines) >= 2 and lines[0] == [widget._add, widget._remove]   # the first two, then the rest
    assert len(widget._buttons.lines(2000)) == 1
    assert widget.minimumSizeHint().width() <= 260                          # never forces a wide form


# -- in the form ------------------------------------------------------------------- #


def test_the_form_checks_the_rows_and_names_a_bad_cell(form: ParamForm) -> None:
    records = form.widget("sets")
    assert isinstance(records, RecordListWidget) and form.values() == {"sets": []}
    form.set_values({"sets": ROWS})
    assert form.values() == {"sets": ROWS}
    records.set_cell_text(1, 1, "95")
    with pytest.raises(ParamsError, match=r"^Excluded sets: row 2, Dip: 95.0 is above the maximum 90$"):
        form.values()
    assert form.problem_key() == "sets"
    records.set_cell_text(1, 1, "")
    with pytest.raises(ParamsError, match=r"row 2, Dip: missing - every row needs it"):
        form.values()
    records.set_cell_text(1, 1, "9")
    assert form.problem_key() is None
    assert form.editor("sets") is records.table                             # the A13 border goes on the table


def test_an_edit_in_a_cell_is_an_edit_of_the_field(form: ParamForm) -> None:
    edited: list = []
    form.value_edited.connect(edited.append)
    form.set_values({"sets": ROWS})                                         # programmatic: not an edit
    assert edited == []
    form.widget("sets").set_cell_text(0, 1, "61")
    assert edited and set(edited) == {"sets"}


def test_the_rows_survive_the_remembered_form_file(form: ParamForm, tmp_path: Path) -> None:
    form.set_values({"sets": ROWS})
    store = FormStateStore(tmp_path / "ws")
    store.put("demo/run", ActionState(values=form.raw_values()))
    assert store.save() is not None
    again = FormStateStore(tmp_path / "ws").get("demo/run")
    values, dropped = restore_values(form.spec, again.values)
    assert (values, dropped) == ({"sets": ROWS}, 0)
    form.reset_to_defaults()
    form.set_values(values)
    assert form.values() == {"sets": ROWS}
    form.widget("sets").set_cell_text(0, 1, "x")                            # a bad cell is remembered as typed ...
    assert restore_values(form.spec, form.raw_values()) == ({"sets": []}, 1)  # ... and dropped on restore


@pytest.mark.parametrize("required", [True, "confirm"])
def test_the_a13_border_goes_while_the_list_is_empty(qtbot, required) -> None:
    built = ParamForm(field_spec(required=required), state_key="test/records")
    qtbot.addWidget(built)
    built.show()
    assert built.is_marked_empty("sets") and built.empty_marker("sets").parent() is built.widget("sets").table
    built.set_values({"sets": ROWS})
    assert not built.is_marked_empty("sets")
    built.widget("sets").table.setCurrentCell(0, 0)
    built.widget("sets").remove_current()
    built.widget("sets").table.setCurrentCell(0, 0)
    built.widget("sets").remove_current()
    assert built.is_marked_empty("sets")
    assert built.label_widget("sets").text() == "Excluded sets *"


# -- through the engine panel -------------------------------------------------------- #

MANIFEST = """\
id: rec
name: Records
version: "1.0"
actions:
  - id: run
    label: Run
    params: params_run.json
    presets: presets_run.json
run:
  command: "{python} x.py {action} {params_file}"
"""
PRESETS = {"schema": 1, "default": "none", "presets": {
    "none": {"label": "None", "values": {}},
    "two": {"label": "Two sets", "values": {"sets": ROWS}},
}}


def make_panel(qtbot, tmp_path: Path, **extra) -> tuple[EnginePanel, list]:
    folder = tmp_path / "engines" / "rec"
    write_manifest(folder, MANIFEST)
    (folder / "params_run.json").write_text(json.dumps({"version": 2, "fields": [{**FIELD, **extra}]}),
                                            encoding="utf-8")
    (folder / "presets_run.json").write_text(json.dumps(PRESETS), encoding="utf-8")
    panel = EnginePanel()
    qtbot.addWidget(panel)
    panel.set_engines([load_manifest(folder)])
    panel.resize(560, 700)
    panel.show()
    sent: list = []
    panel.run_requested.connect(sent.append)
    return panel, sent


def test_a_preset_fills_the_rows_and_an_edit_marks_it_modified(qtbot, tmp_path: Path) -> None:
    panel, _sent = make_panel(qtbot, tmp_path)
    panel.choose_preset("two")
    assert panel.form.values() == {"sets": ROWS} and panel.current_preset() == ("two", False)
    panel.form.widget("sets").set_cell_text(0, 1, "61")
    assert panel.current_preset() == ("two", True)
    panel.choose_preset("two")
    assert panel.current_preset() == ("two", False) and panel.form.values() == {"sets": ROWS}


def test_run_names_the_bad_cell_and_puts_the_focus_on_it(qtbot, tmp_path: Path) -> None:
    panel, sent = make_panel(qtbot, tmp_path)
    panel.choose_preset("two")
    records = panel.form.widget("sets")
    records.add_row()
    records.set_cell_text(2, 1, "45")                                       # Dip direction left empty
    records.set_cell_text(0, 2, "360")
    panel._run_button.click()
    assert sent == []
    assert panel._status.text() == "Excluded sets: row 1, Dip direction: 360.0 is not below the maximum 360 (exclusive)"
    assert (records.table.currentRow(), records.table.currentColumn()) == (0, 2)
    assert records.is_marked(0, 2) and records.is_marked(2, 2)               # the missing cell is marked now
    assert panel.focusWidget() is records.table
    records.set_cell_text(0, 2, "359")
    records.set_cell_text(2, 2, "1")
    panel._run_button.click()
    assert len(sent) == 1 and sent[0].params["sets"][2] == {"dip": 45.0, "dipdir": 1.0}


def test_an_empty_required_list_stops_run_with_the_fill_first_line(qtbot, tmp_path: Path) -> None:
    panel, sent = make_panel(qtbot, tmp_path, required=True)
    panel._run_button.click()
    assert sent == [] and panel.fill_line_text() == "Fill first: Excluded sets"
    assert panel.focusWidget() is panel.form.widget("sets")._add             # nothing to edit yet: Add row
    panel.choose_preset("two")
    panel._run_button.click()
    assert len(sent) == 1


def test_an_empty_confirm_list_is_asked_about(qtbot, tmp_path: Path) -> None:
    panel, sent = make_panel(qtbot, tmp_path, required="confirm", required_note="Leave it empty to keep every set.")
    seen: list = []

    def fill_it() -> None:
        box = QApplication.activeModalWidget()
        seen.append(box.text())
        next(b for b in box.buttons() if b.text() == FILL_IT).click()

    QTimer.singleShot(0, fill_it)
    panel._run_button.click()
    assert seen == ["Excluded sets is empty. Leave it empty to keep every set."] and sent == []


# -- review fixes -------------------------------------------------------------------- #


def test_a_half_typed_table_survives_a_rebuild_within_the_session(qtbot, tmp_path: Path) -> None:
    """Review W1 / CORE-1: a job ending (set_artifacts) or a switch to another
    action and back rebuilt the form, and the field's check threw every row away."""
    panel, _sent = make_panel(qtbot, tmp_path)
    panel.choose_preset("two")
    records = panel.form.widget("sets")
    records.add_row()
    records.set_cell_text(2, 1, "45")                                       # dip direction still to come
    records.set_cell_text(0, 1, "abc")                                      # and a bad cell
    typed = records.entry_state()
    panel.set_artifacts([])
    records = panel.form.widget("sets")
    assert records.entry_state() == typed and panel.state_note == ""
    assert records.is_marked(0, 1) and panel.current_preset() == ("two", True)


def test_the_entry_state_round_trip(widget: RecordListWidget) -> None:
    widget.set_value(ROWS)
    widget.add_row()
    widget.set_cell_text(2, 2, "x")
    state = widget.entry_state()
    assert state == {"cells": [["3", "62.0", "135.0"], ["", "10.5", "0.0"], ["", "", "x"]]}
    widget.set_value([])
    assert widget.set_entry_state(state) and widget.entry_state() == state and widget.is_marked(2, 2)
    assert not widget.set_entry_state({"cells": [["only", "two"]]}) and widget.entry_state() == state


def test_a_hidden_table_with_a_bad_cell_blocks_run_and_says_where_it_is(qtbot, tmp_path: Path) -> None:
    """Review TD-1 (Mohammad, 2026-11-25): Run stays refused, the status says the
    field is hidden and what shows it, and the focus does not move."""
    folder = tmp_path / "engines" / "hid"
    write_manifest(folder, MANIFEST.replace("id: rec", "id: hid").replace("    presets: presets_run.json\n", ""))
    params = {"version": 2, "fields": [
        {"key": "use", "label": "Use sets", "type": "bool", "default": True},
        {**FIELD, "visible_when": {"field": "use", "in": [True]}}]}
    (folder / "params_run.json").write_text(json.dumps(params), encoding="utf-8")
    panel = EnginePanel()
    qtbot.addWidget(panel)
    panel.set_engines([load_manifest(folder)])
    panel.resize(560, 700)
    panel.show()
    sent: list = []
    panel.run_requested.connect(sent.append)
    panel.form.widget("sets").add_row()                                     # an empty row by accident
    panel.form.widget("use").setChecked(False)
    panel.form.widget("use").setFocus()
    panel._run_button.click()
    assert sent == []
    assert panel._status.text() == "Excluded sets: row 1, Dip: missing - every row needs it - the field is hidden; " \
                                   "it shows when Use sets is ticked"
    assert not panel.form.widget("sets").isVisible() and panel.focusWidget() is not panel.form.widget("sets").table


def test_the_message_follows_the_table(qtbot, widget: RecordListWidget) -> None:
    """Review W6: Escape, another row's editor, an editor opened on a bad cell."""
    widget.set_value(ROWS)
    widget.set_cell_text(0, 1, "abc")
    assert widget.message == "Row 1, Dip: expected a number, got 'abc'"
    widget.table.editItem(widget.table.item(1, 1))
    editor = widget.table.findChild(QLineEdit)
    QTest.keyClicks(editor, "5")                                             # a fine text in another row
    assert widget.message == "Row 1, Dip: expected a number, got 'abc'"      # row 1 is still bad
    QTest.keyClick(editor, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: widget.table.findChild(QLineEdit) is None or not widget.table.findChild(QLineEdit).isVisible(),
                    timeout=2_000)
    assert widget.message == "Row 1, Dip: expected a number, got 'abc'"
    widget.table.editItem(widget.table.item(0, 1))
    editor = [e for e in widget.table.findChildren(QLineEdit) if e.isVisible()][0]
    assert editor.palette().color(QPalette.ColorRole.Text).name().upper() == palette.REQUIRED_LABEL


def test_the_columns_take_their_labels_width_on_a_narrow_panel(qtbot, widget: RecordListWidget) -> None:
    """Review W9: a header label is never cut; the table scrolls sideways itself."""
    widget.resize(900, 300)
    qtbot.waitUntil(widget.columns_fit, timeout=2_000)
    widget.resize(150, 300)
    qtbot.waitUntil(lambda: not widget.columns_fit(), timeout=2_000)
    header = widget.table.horizontalHeader()
    assert all(header.sectionSize(i) >= header.sectionSizeHint(i) for i in range(3))


def test_spare_height_is_not_spread_into_gaps(qtbot) -> None:
    built = ParamForm(field_spec(), state_key="test/records")
    qtbot.addWidget(built)
    built.resize(560, 900)                                                   # far taller than the rows need
    built.show()
    records = built.widget("sets")
    qtbot.waitUntil(lambda: records.table.height() > 0, timeout=2_000)
    buttons_bottom = max(b.y() + b.height() for b in (records._add, records._remove, records._up, records._down))
    assert records.table.y() - buttons_bottom <= 12                          # the buttons may wrap: their last line
    assert not records._message.isVisible()                                  # an empty message takes no room


# -- fix-check round ------------------------------------------------------------------- #


def test_a_rebuild_while_a_cell_is_being_typed_keeps_the_text_and_raises_nothing(qtbot, tmp_path: Path) -> None:
    """Fix-check N1 (a slot raised after the table was gone) and NEW-DOC-2 (the
    open editor's text was lost): a job ends while the operator types a cell."""
    panel, _sent = make_panel(qtbot, tmp_path)
    records = panel.form.widget("sets")
    records.add_row()
    records.table.editItem(records.table.item(0, 1))
    editor = [e for e in records.table.viewport().findChildren(QLineEdit) if e.isVisible()][0]
    editor.setFocus()
    QTest.keyClicks(editor, "45")
    panel.set_artifacts([])                                                  # pytest-qt fails on a raising slot
    qtbot.wait(50)
    records = panel.form.widget("sets")
    assert records.cell_text(0, 1) == "45" and panel.state_note == ""


def test_a_params_file_changed_within_the_session_still_counts_as_a_drop(qtbot, tmp_path: Path) -> None:
    """Fix-check N2: the typed texts no longer fit the field, so they cannot
    bring it back - the note says the setting was reset."""
    panel, _sent = make_panel(qtbot, tmp_path)
    records = panel.form.widget("sets")
    records.add_row()
    records.set_cell_text(0, 1, "45")                                        # dip direction still to come
    params_file = tmp_path / "engines" / "rec" / "params_run.json"
    fewer = {**FIELD, "columns": COLUMNS[1:]}                                # a column removed meanwhile
    params_file.write_text(json.dumps({"version": 2, "fields": [fewer]}), encoding="utf-8")
    panel.set_artifacts([])
    assert panel.form.widget("sets").row_count() == 0
    assert panel.state_note == "1 saved setting was no longer valid and was reset."


@pytest.mark.parametrize("width", range(150, 951, 50))
def test_no_header_label_is_cut_at_any_width(qtbot, widget: RecordListWidget, width: int) -> None:
    """Fix-check NEW-DOC-1: an equal share must hold the widest label."""
    widget.resize(width, 300)
    qtbot.wait(10)
    header = widget.table.horizontalHeader()
    assert all(header.sectionSize(i) >= header.sectionSizeHint(i) for i in range(3)), width
