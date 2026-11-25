"""Amendment A10 (2026-11-25): the ``number_tuple`` widget - boxes that may be
empty (line edits with a numeric validator, not spin boxes), their labels,
wrapping on a narrow panel, a partial tuple refused on Run, Browse on good
and bad files, and the round trips: values / set_values, a preset with
"(modified)", the remembered form file, the A13 marks and Run rule."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QRect, QSettings, QTimer
from PySide6.QtGui import QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QLabel

from conftest import write_manifest
from lithocloud.core import ActionState, FormStateStore, ParamsError, ParamSpec, load_manifest
from lithocloud.core.form_state import restore_values
from lithocloud.ui import palette, settings
from lithocloud.ui import number_tuple_widget as tuple_module
from lithocloud.ui.engine_panel import FILL_IT, EnginePanel
from lithocloud.ui.number_tuple_widget import BROWSE_LIMIT, BROWSE_TEXT, NumberTupleWidget, first_numbers
from lithocloud.ui.param_form import ParamForm

POINT = {"key": "ref", "label": "Reference point", "type": "number_tuple", "default": None, "count": 3,
         "labels": ["E", "N", "Z"], "browse": True, "help": "A point in front of the face."}
FACE = {"key": "face", "label": "Global face", "type": "number_tuple", "default": [70.0, 200.0], "count": 2,
        "labels": ["Dip", "Dip direction"], "min": 0, "max": [90, 360]}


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


def spec(*fields) -> ParamSpec:
    return ParamSpec.from_dict({"version": 2, "fields": list(fields) or [POINT, FACE]})


@pytest.fixture()
def form(qtbot) -> ParamForm:
    built = ParamForm(spec(), state_key="test/tuples")
    qtbot.addWidget(built)
    built.resize(620, 300)
    built.show()
    return built


def write(folder: Path, name: str, data: "bytes | str") -> Path:
    path = folder / name
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    return path


# -- the widget ---------------------------------------------------------------------- #


def test_one_box_per_number_with_its_label_and_browse_only_when_declared(form: ParamForm) -> None:
    point, face = form.widget("ref"), form.widget("face")
    assert isinstance(point, NumberTupleWidget) and len(point.boxes) == 3 and len(face.boxes) == 2
    labels = [label.text() for label in point.findChildren(QLabel) if label.buddy() in point.boxes]
    assert labels == ["E", "N", "Z"]
    assert point.browse_button is not None and point.browse_button.text() == BROWSE_TEXT
    assert face.browse_button is None
    assert [box.text() for box in face.boxes] == ["70.0", "200.0"] and point.value() is None


def test_a_box_takes_numbers_only_and_may_be_empty(qtbot, form: ParamForm) -> None:
    box = form.widget("ref").boxes[0]
    QTest.keyClicks(box, "a1x2.5")
    assert box.text() == "12.5"                                               # the validator drops the letters
    box.clear()
    assert form.widget("ref").value() is None
    QTest.keyClicks(box, "-")                                                 # a number still being typed
    assert form.widget("ref").value() == ["-", None, None]
    assert box.palette().color(QPalette.ColorRole.Text).name().upper() == palette.REQUIRED_LABEL
    assert box.toolTip() == "E: '-' is not a number yet"


def test_a_number_out_of_its_bounds_is_red_as_it_is_typed(form: ParamForm) -> None:
    dip = form.widget("face").boxes[0]
    dip.setText("95")
    assert dip.palette().color(QPalette.ColorRole.Text).name().upper() == palette.REQUIRED_LABEL
    assert dip.toolTip() == "Dip: 95.0 is above the maximum 90"
    dip.setText("85")
    assert dip.toolTip() == ""


def test_values_and_set_values_round_trip(form: ParamForm) -> None:
    form.set_values({"ref": [607760.0, 5047840.25, -10.0], "face": [45.0, 120.0]})
    assert [box.text() for box in form.widget("ref").boxes] == ["607760.0", "5047840.25", "-10.0"]
    assert form.values() == {"ref": [607760.0, 5047840.25, -10.0], "face": [45.0, 120.0]}
    form.set_values({"ref": None})
    assert [box.text() for box in form.widget("ref").boxes] == ["", "", ""] and form.values()["ref"] is None


def test_a_partial_tuple_is_refused_naming_the_field_and_the_empty_boxes(form: ParamForm) -> None:
    form.widget("ref").boxes[1].setText("5047840")
    with pytest.raises(ParamsError) as caught:
        form.values()
    assert str(caught.value) == "Reference point: fill all 3 boxes (E, N, Z) or none - E and Z are empty"
    assert form.problem_key() == "ref"
    assert form.reveal("ref") is form.widget("ref").boxes[0]                  # the first empty box
    form.widget("face").boxes[1].setText("")
    form.widget("ref").boxes[1].setText("")
    assert form.problem_key() == "face"


def test_an_edit_in_a_box_is_an_edit_of_the_field(form: ParamForm) -> None:
    edited: list = []
    form.value_edited.connect(edited.append)
    form.set_values({"ref": [1.0, 2.0, 3.0]})
    assert edited == []
    form.widget("ref").boxes[2].setText("4")
    assert edited and set(edited) == {"ref"}


def test_the_boxes_wrap_on_a_narrow_panel(form: ParamForm) -> None:
    point = form.widget("ref")
    pairs = [box.parentWidget() for box in point.boxes]
    wide = point._flow.lines(4000)
    assert len(wide) == 1 and wide[0] == pairs + [point.browse_button]       # one line when it fits
    narrow = point._flow.lines(pairs[0].sizeHint().width() + 4)
    assert narrow == [[pairs[0]], [pairs[1]], [pairs[2]], [point.browse_button]]
    assert point.minimumSizeHint().width() <= max(p.sizeHint().width() for p in pairs) + 4


# -- Browse ------------------------------------------------------------------------- #


@pytest.mark.parametrize("text, numbers", [
    ("607760.5 5047840.25 -10\n", [607760.5, 5047840.25, -10.0]),
    ("# scanner position\nX,Y,Z\n1.5,2.5,3.5,99\n4,5,6\n", [1.5, 2.5, 3.5]),         # header lines skipped
    ("  1;2;3\n", [1.0, 2.0, 3.0]),
    ("1\t2\t3\n", [1.0, 2.0, 3.0]),
    ("+1.0e3, -.5 ; 7\n", [1000.0, -0.5, 7.0]),
])
def test_browse_reads_the_first_numbers_of_the_first_numeric_line(text: str, numbers: list) -> None:
    assert first_numbers(text, 3) == (numbers, "")


def test_browse_fills_the_boxes_from_a_good_file(qtbot, form: ParamForm, tmp_path: Path) -> None:
    point = form.widget("ref")
    edited: list = []
    form.value_edited.connect(edited.append)
    good = write(tmp_path, "station.txt", b"\xef\xbb\xbf// station 3\n607760.5, 5047840.25, -10\n")
    assert point.fill_from_file(good) and point.message == ""
    assert form.values()["ref"] == [607760.5, 5047840.25, -10.0] and edited      # an edit of the field


@pytest.mark.parametrize("content, why", [
    ("1 2\n3 4 5\n", "station.txt: the first line that starts with a number holds 2 numbers, 3 are needed - nothing "
                     "was changed."),
    ("1, abc, 3\n", "station.txt: the first line that starts with a number holds 1 number, 3 are needed - nothing was "
                    "changed."),
    ("E N Z\nnone here\n", "station.txt: no line in its first 64 KB starts with a number - nothing was changed."),
    (b"\x00\x01\x02\xff\xfe" * 100, "station.txt: no line in its first 64 KB starts with a number - nothing was "
                                    "changed."),
    ("", "station.txt: no line in its first 64 KB starts with a number - nothing was changed."),
])
def test_browse_explains_a_bad_file_and_changes_nothing(form: ParamForm, tmp_path: Path, content, why: str) -> None:
    point = form.widget("ref")
    point.set_value([1.0, 2.0, 3.0])
    assert not point.fill_from_file(write(tmp_path, "station.txt", content))
    assert point.message == why and point._message.isVisible()
    assert point.value() == [1.0, 2.0, 3.0]


def test_browse_reads_no_further_than_64_kb(form: ParamForm, tmp_path: Path) -> None:
    late = write(tmp_path, "station.txt", "x" * (BROWSE_LIMIT + 10) + "\n1 2 3\n")
    assert not form.widget("ref").fill_from_file(late)
    assert "no line in its first 64 KB starts with a number" in form.widget("ref").message


def test_browse_explains_an_unreadable_file(form: ParamForm, tmp_path: Path) -> None:
    assert not form.widget("ref").fill_from_file(tmp_path / "gone.txt")
    assert form.widget("ref").message.startswith("Cannot read gone.txt: ")


def test_the_browse_button_asks_for_a_file(qtbot, form: ParamForm, tmp_path: Path, monkeypatch) -> None:
    good = write(tmp_path, "p.txt", "1 2 3\n")
    answers = iter([(str(good), ""), ("", "")])
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args, **kwargs: next(answers))
    form.widget("ref").browse_button.click()
    assert form.values()["ref"] == [1.0, 2.0, 3.0]
    form.widget("ref").browse_button.click()                                 # cancelled: nothing changes
    assert form.values()["ref"] == [1.0, 2.0, 3.0]
    assert tuple_module.BROWSE_LIMIT == 65536


def test_the_remembered_form_file_keeps_a_tuple(form: ParamForm, tmp_path: Path) -> None:
    form.set_values({"ref": [1.0, 2.0, 3.0], "face": [45.0, 120.0]})
    store = FormStateStore(tmp_path / "ws")
    store.put("demo/run", ActionState(values=form.raw_values()))
    store.save()
    values, dropped = restore_values(form.spec, FormStateStore(tmp_path / "ws").get("demo/run").values)
    assert (values, dropped) == ({"ref": [1.0, 2.0, 3.0], "face": [45.0, 120.0]}, 0)
    form.widget("ref").boxes[0].setText("")                                   # partial: kept as typed, dropped on restore
    assert restore_values(form.spec, form.raw_values()) == ({"ref": None, "face": [45.0, 120.0]}, 1)


# -- A13 ----------------------------------------------------------------------------- #


@pytest.mark.parametrize("required", [True, "confirm"])
def test_the_a13_border_goes_while_every_box_is_empty(qtbot, required) -> None:
    built = ParamForm(spec({**POINT, "required": required}), state_key="test/tuples")
    qtbot.addWidget(built)
    built.show()
    assert built.is_marked_empty("ref") and built.empty_marker("ref").parent() is built.widget("ref")
    assert built.label_widget("ref").text() == "Reference point *"
    built.widget("ref").boxes[0].setText("1")
    assert not built.is_marked_empty("ref")                                   # partial: not empty (Run refuses it)
    built.widget("ref").boxes[0].setText("")
    assert built.is_marked_empty("ref")


# -- through the engine panel -------------------------------------------------------- #

MANIFEST = """\
id: tup
name: Tuples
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
    "site": {"label": "Site", "values": {"ref": [607760.0, 5047840.0, -10.0], "face": [60.0, 210.0]}},
}}


def make_panel(qtbot, tmp_path: Path, point: dict) -> tuple[EnginePanel, list]:
    folder = tmp_path / "engines" / "tup"
    write_manifest(folder, MANIFEST)
    (folder / "params_run.json").write_text(json.dumps({"version": 2, "fields": [point, FACE]}), encoding="utf-8")
    (folder / "presets_run.json").write_text(json.dumps(PRESETS), encoding="utf-8")
    panel = EnginePanel()
    qtbot.addWidget(panel)
    panel.set_engines([load_manifest(folder)])
    panel.resize(620, 700)
    panel.show()
    sent: list = []
    panel.run_requested.connect(sent.append)
    return panel, sent


def test_a_preset_fills_the_boxes_and_an_edit_marks_it_modified(qtbot, tmp_path: Path) -> None:
    panel, _sent = make_panel(qtbot, tmp_path, POINT)
    panel.choose_preset("site")
    assert panel.form.values() == {"ref": [607760.0, 5047840.0, -10.0], "face": [60.0, 210.0]}
    panel.form.widget("face").boxes[0].setText("61")
    assert panel.current_preset() == ("site", True)


def test_run_refuses_a_partial_tuple_and_puts_the_focus_on_an_empty_box(qtbot, tmp_path: Path) -> None:
    panel, sent = make_panel(qtbot, tmp_path, POINT)
    point = panel.form.widget("ref")
    point.boxes[0].setText("607760")
    point.boxes[2].setText("-10")
    panel._run_button.click()
    assert sent == []
    assert panel._status.text() == "Reference point: fill all 3 boxes (E, N, Z) or none - N is empty"
    assert panel.focusWidget() is point.boxes[1]
    point.boxes[1].setText("5047840")
    panel._run_button.click()
    assert len(sent) == 1 and sent[0].params["ref"] == [607760.0, 5047840.0, -10.0]


def test_an_empty_required_tuple_stops_run_with_the_fill_first_line(qtbot, tmp_path: Path) -> None:
    panel, sent = make_panel(qtbot, tmp_path, {**POINT, "required": True})
    panel._run_button.click()
    assert sent == [] and panel.fill_line_text() == "Fill first: Reference point"
    assert panel.focusWidget() is panel.form.widget("ref").boxes[0]
    panel.choose_preset("site")
    panel._run_button.click()
    assert len(sent) == 1


def test_an_empty_confirm_tuple_is_asked_about(qtbot, tmp_path: Path) -> None:
    panel, sent = make_panel(qtbot, tmp_path, {**POINT, "required": "confirm",
                                               "required_note": "Needed to orient the normals."})
    seen: list = []

    def fill_it() -> None:
        box = QApplication.activeModalWidget()
        seen.append(box.text())
        next(b for b in box.buttons() if b.text() == FILL_IT).click()

    QTimer.singleShot(0, fill_it)
    panel._run_button.click()
    assert seen == ["Reference point is empty. Needed to orient the normals."] and sent == []


# -- review fixes -------------------------------------------------------------------- #


def test_a_pasted_number_with_spaces_or_a_line_break_is_taken(form: ParamForm) -> None:
    """Review W3: a spreadsheet cell copied to the clipboard ends in a line break."""
    box = form.widget("ref").boxes[0]
    box.insert("607760.5\r\n")
    assert box.text() == "607760.5"
    box.clear()
    box.insert("  -10 ")
    assert box.text() == "-10"


def test_a_thousands_separator_is_refused_as_it_is_typed(qtbot, form: ParamForm) -> None:
    box = form.widget("ref").boxes[1]
    QTest.keyClicks(box, "5,047,840.25")
    assert box.text() == "5047840.25" and form.widget("ref").box_problem(1) is None


def test_a_partial_tuple_survives_a_rebuild_within_the_session(qtbot, tmp_path: Path) -> None:
    """Review W1: the check refused it, so a job ending emptied the boxes."""
    panel, _sent = make_panel(qtbot, tmp_path, POINT)
    point = panel.form.widget("ref")
    point.boxes[0].setText("607760")
    point.boxes[2].setText("-")
    panel.set_artifacts([])
    point = panel.form.widget("ref")
    assert [box.text() for box in point.boxes] == ["607760", "", "-"] and panel.state_note == ""


def test_a_hidden_partial_tuple_blocks_run_and_says_where_it_is(qtbot, tmp_path: Path) -> None:
    """Review TD-1 (Mohammad, 2026-11-25)."""
    folder = tmp_path / "engines" / "hid"
    write_manifest(folder, MANIFEST.replace("id: tup", "id: hid").replace("    presets: presets_run.json\n", ""))
    params = {"version": 2, "fields": [
        {"key": "mode", "label": "Face", "type": "choice", "default": "fitted", "choices": ["fitted", "given"],
         "choice_labels": ["Fitted", "Given by hand"]},
        {**FACE, "default": None, "visible_when": {"field": "mode", "in": ["given"]}}]}
    (folder / "params_run.json").write_text(json.dumps(params), encoding="utf-8")
    panel = EnginePanel()
    qtbot.addWidget(panel)
    panel.set_engines([load_manifest(folder)])
    panel.resize(620, 700)
    panel.show()
    sent: list = []
    panel.run_requested.connect(sent.append)
    panel.form.widget("mode").setCurrentIndex(1)
    panel.form.widget("face").boxes[0].setText("45")
    panel.form.widget("mode").setCurrentIndex(0)                             # hides it: the value is kept
    panel._run_button.click()
    assert sent == [] and panel._status.text() == (
        "Global face: fill all 2 boxes (Dip, Dip direction) or none - Dip direction is empty - the field is "
        "hidden; it shows when Face is Given by hand")
    assert panel.focusWidget() not in panel.form.widget("face").boxes


def test_a_browse_explanation_goes_with_the_next_edit(form: ParamForm, tmp_path: Path) -> None:
    """Review W7."""
    point = form.widget("ref")
    assert not point.fill_from_file(tmp_path / "gone.txt") and point.message
    point.boxes[0].setText("1")
    assert point.message == "" and not point._message.isVisible()


@pytest.mark.parametrize("text, numbers", [
    ("3D point\n1st station\n607760.5 5047840.25 -10\n", [607760.5, 5047840.25, -10.0]),   # first word: not a number
    ("1e3 2 3\n", [1000.0, 2.0, 3.0]),
])
def test_a_line_counts_when_its_first_word_is_a_number(text: str, numbers: list) -> None:
    """Mohammad, 2026-11-25 (review TD-4)."""
    assert first_numbers(text, 3) == (numbers, "")


def test_browse_reads_a_utf16_file(form: ParamForm, tmp_path: Path) -> None:
    """Review W5 / TD-5: Windows PowerShell 5.1 and Excel's Unicode text write UTF-16 with a BOM."""
    path = write(tmp_path, "station.txt", "\ufeff1 2 3\r\n".encode("utf-16-le"))
    assert form.widget("ref").fill_from_file(path) and form.values()["ref"] == [1.0, 2.0, 3.0]


def test_browse_never_uses_a_line_cut_by_the_64_kb_limit(form: ParamForm, tmp_path: Path) -> None:
    """Review TD-2: a numeric line crossing byte 65536 was read cut short."""
    line = "607760.5 5047840.25 -10\n"
    before = "#" * (BROWSE_LIMIT - len(line) - 1) + "\n"
    assert form.widget("ref").fill_from_file(write(tmp_path, "fits.txt", before + line + "tail\n"))
    assert form.values()["ref"] == [607760.5, 5047840.25, -10.0]               # ends right at the limit: used
    crossing = "#" * (BROWSE_LIMIT - 10) + "\n" + line
    form.widget("ref").set_value(None)
    assert not form.widget("ref").fill_from_file(write(tmp_path, "cut.txt", crossing))
    assert form.values()["ref"] is None and "no line in its first 64 KB starts with a number" in form.widget("ref").message


def test_a_box_pair_shrinks_rather_than_run_past_the_edge(form: ParamForm) -> None:
    """Review W2: between a pair's minimum and its hint, the pair is narrowed."""
    face = form.widget("face")
    pair = face.boxes[1].parentWidget()
    width = (pair.minimumSizeHint().width() + pair.sizeHint().width()) // 2
    for item, rect in face._flow._place(QRect(0, 0, width, 0))[0]:
        assert rect.right() < width or rect.width() == item.minimumSize().width()


# -- fix-check round ------------------------------------------------------------------- #


def test_browse_reads_a_long_file_with_cr_line_ends(form: ParamForm, tmp_path: Path) -> None:
    """Fix-check N3: Excel's 'CSV (Macintosh)' ends its lines with CR only."""
    text = "X,Y,Z\r607760.5,5047840.25,-10\r" + "1,2,3\r" * 30_000
    assert form.widget("ref").fill_from_file(write(tmp_path, "cr.csv", text))
    assert form.values()["ref"] == [607760.5, 5047840.25, -10.0]


def test_browse_reads_one_line_longer_than_64_kb(form: ParamForm, tmp_path: Path) -> None:
    text = " ".join(str(n) for n in range(1, 30_000)) + "\n"
    assert len(text) > BROWSE_LIMIT
    assert form.widget("ref").fill_from_file(write(tmp_path, "one.txt", text))
    assert form.values()["ref"] == [1.0, 2.0, 3.0]


def test_browse_uses_the_last_line_of_a_file_of_exactly_64_kb(form: ParamForm, tmp_path: Path) -> None:
    line = "607760.5 5047840.25 -10"
    text = "#" * (BROWSE_LIMIT - len(line) - 1) + "\n" + line                # no final line break
    assert len(text.encode()) == BROWSE_LIMIT
    assert form.widget("ref").fill_from_file(write(tmp_path, "exact.txt", text))
    assert form.values()["ref"] == [607760.5, 5047840.25, -10.0]


@pytest.mark.parametrize("char", ["\u00e9", "\u20ac", "\U0001f600"])
def test_browse_reads_a_utf8_bom_file_cut_inside_a_character(form: ParamForm, tmp_path: Path, char: str) -> None:
    """Fix-check W5: Excel's 'CSV UTF-8' writes a BOM; the 64 KB limit may cut
    a character of several bytes."""
    head = b"\xef\xbb\xbf607760.5;5047840.25;-10\n"
    filler = char.encode("utf-8")
    body = head + b"#" * (BROWSE_LIMIT - len(head) - 1) + filler * 4
    assert form.widget("ref").fill_from_file(write(tmp_path, "bom.csv", body))
    assert form.values()["ref"] == [607760.5, 5047840.25, -10.0]


def test_a_tuple_shaped_differently_after_a_params_change_is_counted(qtbot, tmp_path: Path) -> None:
    """Fix-check N2 for the boxes: count 3 -> 2 within the session."""
    panel, _sent = make_panel(qtbot, tmp_path, POINT)
    panel.form.widget("ref").boxes[0].setText("1")                           # a partial point
    params_file = tmp_path / "engines" / "tup" / "params_run.json"
    two = {**POINT, "count": 2, "labels": ["E", "N"]}
    params_file.write_text(json.dumps({"version": 2, "fields": [two, FACE]}), encoding="utf-8")
    panel.set_artifacts([])
    assert panel.form.values()["ref"] is None
    assert panel.state_note == "1 saved setting was no longer valid and was reset."
