"""Amendment A7 (session V11): the evidence area of the Question tab - glob
tabs read only when shown, the evidence command (done, failed, timed out,
one at a time, a stale answer never reused), two figures side by side,
row_fill from the operator's row selection (never a pre-selected row), and
the size guard. A real subprocess runs the evidence command."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QItemSelectionModel, QSettings, Qt
from PySide6.QtGui import QColor, QImage

from conftest import write_manifest
from lithocloud.core import load_manifest, parse_prompts
from lithocloud.core.prompt_reader import Question
from lithocloud.ui import engine_command, evidence_area, settings
from lithocloud.ui.evidence_area import RUNNING_TEXT, EvidenceContext, EvidenceTabWidget
from lithocloud.ui.question_view import QuestionView

TIMEOUT_MS = 30_000
LINE = "Model review (K = 3): action? [k N = refit / <method> N = adopt / accept]: "

SCRIPT = r'''
import json, sys, time
from pathlib import Path
args = sys.argv[1:]
prompt_id, out, run = args[0], Path(args[2]), Path(args[4])
mode = (run / "mode.txt").read_text(encoding="utf-8").strip() if (run / "mode.txt").exists() else "ok"
with open(run / "calls.log", "a", encoding="utf-8") as log:
    log.write("start %s\n" % mode)
if mode == "slow":
    time.sleep(30)
if mode == "fail_with_error":
    (out / "adapter_error.txt").write_text("Adapter: per_k.csv is missing.\nsecond line", encoding="utf-8")
    sys.exit(1)
if mode == "fail_plain":
    sys.exit(2)
if mode == "bad_json":
    (out / "evidence.json").write_text("{", encoding="utf-8")
    sys.exit(0)
round_no = len((run / "calls.log").read_text(encoding="utf-8").splitlines())
(out / "k_table.csv").write_text("method,K,score\nward,3,0.5\nkmeans,4,0.2\nward,5,0.9\n", encoding="utf-8")
answer = {"tabs": [{"label": "Model figures", "files": [str(run / "model" / "criteria.png"), str(run / "model" / "stereonet.png")]},
                   {"label": "K table", "files": ["k_table.csv"]},
                   {"label": "R&D / round %d" % round_no, "files": ["k_table.csv", str(run / "model" / "summary.csv")]}],
          "notes": ["round %d" % round_no]}
(out / "evidence.json").write_text(json.dumps(answer), encoding="utf-8")
with open(run / "calls.log", "a", encoding="utf-8") as log:
    log.write("end\n")
'''

MANIFEST = (
    "id: lab\nname: Lab\nversion: \"1\"\nactions:\n"
    "  - id: ask\n    label: Ask\n    interactive: true\n    params: p.json\n"
    "run:\n  command: \"{python} x.py --params {params_file} {run_dir}\"\n  cwd: .\n"
)


def entry(**over):
    raw = {"id": "review", "anchor": "Model review", "mode": "decision", "title": "Model review",
           "answers": [
               {"label": "Adopt", "template": "{method} {k}", "terminal": True,
                "fields": [{"key": "method", "label": "Method", "type": "choice", "choices": ["ward", "kmeans"]},
                           {"key": "k", "label": "K", "type": "int", "min": 2, "max": 9}]},
               {"label": "Accept", "template": "accept", "terminal": True}],
           "evidence": {"figures": ["model/*.png"], "tables": ["model/*.csv", "**/*.csv"]},
           "evidence_command": "{python} evidence.py {prompt_id} --out {evidence_dir} --run {run_dir}",
           "row_fill": [{"file": "k_table.csv", "answer": "Adopt", "map": {"method": "method", "K": "k"}}]}
    raw.update(over)
    raw = {key: value for key, value in raw.items() if value is not ...}
    return parse_prompts({"schema": 1, "prompts": [raw]}, source="p.json").entries[0]


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ini = str(tmp_path / "lithocloud.ini")
    monkeypatch.setattr(settings, "_store", lambda: QSettings(ini, QSettings.Format.IniFormat))
    monkeypatch.setattr(settings, "_legacy_store", lambda: QSettings(ini + ".old", QSettings.Format.IniFormat))


def png(path: Path, color: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    image = QImage(60, 40, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    assert image.save(str(path))
    return path


@pytest.fixture()
def lab(tmp_path: Path):
    folder = tmp_path / "engines" / "lab"
    write_manifest(folder, MANIFEST)
    (folder / "evidence.py").write_text(SCRIPT, encoding="utf-8")
    engine = load_manifest(folder)
    run = tmp_path / "runs" / "run 1"
    png(run / "model" / "criteria.png", "red")
    png(run / "model" / "stereonet.png", "blue")
    (run / "model" / "summary.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    context = EvidenceContext(run_dir=run, engine=engine, action=engine.action("ask"), python=sys.executable)
    return run, context


@pytest.fixture()
def view(qtbot, lab):
    widget = QuestionView()
    qtbot.addWidget(widget)
    widget.resize(1600, 900)
    widget.show()
    widget.set_evidence_context(lab[1])
    yield widget
    widget.shutdown()


def q(item, serial: int = 1, line: str = LINE) -> Question:
    return Question(entry=item, line=line, context=("engine: one",), serial=serial)


def labels(view: QuestionView) -> list[str]:
    return view.evidence.tab_labels()


def wait_command(qtbot, view: QuestionView) -> None:
    """Wait until the evidence round of the question shown has ENDED - no command running AND
    its outcome handled (the 'Running the evidence command...' line replaced: cleared with the
    command's tabs inserted, or a failure line). command_running() alone is not enough: the
    command reports its end on the next event-loop turn (EvidenceCommand._finish,
    QTimer.singleShot 0), so for that turn it is already False while the round still shows as
    running and its tabs are missing (proven in the V12 follow-up)."""
    area = view.evidence

    def ended() -> bool:
        return not area.command_running() and RUNNING_TEXT not in area.status_lines()

    try:
        qtbot.waitUntil(ended, timeout=TIMEOUT_MS)
    except qtbot.TimeoutError:
        raise AssertionError("the evidence round did not end within {0} ms (running: {1}, status: {2!r}, "
                             "tabs: {3})".format(TIMEOUT_MS, area.command_running(), area.status_lines(),
                                                 area.tab_labels())) from None
    qtbot.wait(20)


def calls(run: Path) -> list[str]:
    path = run / "calls.log"
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def tab(view: QuestionView, label: str) -> EvidenceTabWidget:
    return next(w for w in view.evidence.evidence_widgets() if w.tab.label == label)


# --------------------------------------------------------------------------- #
# glob tabs and the command's tabs
# --------------------------------------------------------------------------- #


def test_glob_tabs_show_at_once_and_read_only_when_shown(qtbot, view: QuestionView, lab) -> None:
    run, _ = lab
    view.show_question(q(entry(evidence_command=..., row_fill=...)))
    assert labels(view) == ["model/criteria.png", "model/stereonet.png", "model/summary.csv"]
    assert view.evidence_tabs.currentIndex() == 0                        # Context first
    assert not any(w.is_loaded() for w in view.evidence.evidence_widgets())
    view.evidence_tabs.setCurrentWidget(tab(view, "model/summary.csv"))
    assert tab(view, "model/summary.csv").is_loaded()
    assert not tab(view, "model/criteria.png").is_loaded()


def test_the_command_tabs_come_first_with_its_notes(qtbot, view: QuestionView, lab) -> None:
    run, _ = lab
    view.show_question(q(entry()))
    assert RUNNING_TEXT in view.evidence_status.text()
    wait_command(qtbot, view)
    # the glob tabs would show the same three files, and k_table.csv lies under
    # _evidence/: no file is shown twice, nothing from _evidence/ by a glob
    assert labels(view) == ["Model figures", "K table", "R&D / round 1"]
    assert view.evidence_status.text() == "round 1"
    index = labels(view).index("R&D / round 1") + 1
    assert view.evidence_tabs.tabText(index) == "R&&D / round 1"         # '&' shown, no shortcut
    assert (run / "_evidence" / "review" / "evidence.json").is_file()


def test_a_failed_command_is_one_line_and_its_old_reason_is_never_reused(qtbot, view: QuestionView, lab) -> None:
    run, _ = lab
    (run / "mode.txt").write_text("fail_with_error", encoding="utf-8")
    view.show_question(q(entry()))
    wait_command(qtbot, view)
    status = view.evidence_status.text()
    assert status.startswith("The evidence command could not run: the evidence command exited with code 1")
    assert status.endswith("- Adapter: per_k.csv is missing.") and "second line" not in status
    assert labels(view) == ["model/criteria.png", "model/stereonet.png", "model/summary.csv"]   # still usable
    assert not (run / "adapter_error.txt").exists()                      # never the run's own file
    (run / "mode.txt").write_text("fail_plain", encoding="utf-8")
    view.show_waiting_for_engine()
    view.show_question(q(entry(), serial=2))                              # back after an answer
    wait_command(qtbot, view)
    assert view.evidence_status.text() == "The evidence command could not run: the evidence command exited with code 2"


def test_a_malformed_answer_is_one_line(qtbot, view: QuestionView, lab) -> None:
    run, _ = lab
    (run / "mode.txt").write_text("bad_json", encoding="utf-8")
    view.show_question(q(entry()))
    wait_command(qtbot, view)
    assert view.evidence_status.text().startswith("The evidence command could not run: evidence.json is not valid JSON")


def test_a_late_command_times_out(qtbot, view: QuestionView, lab, monkeypatch: pytest.MonkeyPatch) -> None:
    run, _ = lab
    monkeypatch.setattr(engine_command, "TIMEOUT_S", 1.0)
    (run / "mode.txt").write_text("slow", encoding="utf-8")
    view.show_question(q(entry()))
    wait_command(qtbot, view)
    assert view.evidence_status.text() == "The evidence command could not run: it did not finish within 1 s"
    assert view.panel is not None and view.panel.isEnabled()


def test_a_newer_request_waits_for_the_older_command(qtbot, view: QuestionView, lab) -> None:
    run, _ = lab
    (run / "mode.txt").write_text("slow", encoding="utf-8")
    view.show_question(q(entry()))
    qtbot.waitUntil(lambda: calls(run) == ["start slow"], timeout=TIMEOUT_MS)
    (run / "mode.txt").write_text("ok", encoding="utf-8")
    view.show_waiting_for_engine()                                       # cancels the running command
    view.show_question(q(entry(), serial=2))
    qtbot.waitUntil(lambda: "end" in calls(run), timeout=TIMEOUT_MS)
    assert calls(run) == ["start slow", "start ok", "end"]               # the second only after the first
    wait_command(qtbot, view)
    assert labels(view)[0] == "Model figures"


def test_an_answer_that_cannot_be_cleared_stops_the_command(qtbot, view: QuestionView, lab) -> None:
    run, _ = lab
    held = run / "_evidence" / "review" / "evidence.json"
    held.parent.mkdir(parents=True)
    held.write_text("{}", encoding="utf-8")
    handle = open(held, "r", encoding="utf-8")                           # Windows: it cannot be deleted
    try:
        view.show_question(q(entry()))
        wait_command(qtbot, view)
        assert view.evidence_status.text().startswith(
            "The evidence command could not run: its folder could not be prepared")
        assert calls(run) == [] and labels(view)[0] == "model/criteria.png"
    finally:
        handle.close()


def test_the_command_tab_stays_current_across_a_refresh(qtbot, view: QuestionView, lab) -> None:
    view.show_question(q(entry()))
    wait_command(qtbot, view)
    view.evidence_tabs.setCurrentWidget(tab(view, "K table"))
    view.show_waiting_for_engine()
    view.show_question(q(entry(), serial=2))                              # back after an answer
    assert view.evidence_tabs.currentIndex() == 0                         # the command's tab is not there yet
    wait_command(qtbot, view)
    assert view.evidence_tabs.currentWidget().tab.label == "K table"


def test_a_new_question_opens_on_the_context(qtbot, view: QuestionView, lab) -> None:
    view.show_question(q(entry(evidence_command=..., row_fill=...)))
    view.evidence_tabs.setCurrentIndex(2)
    view.show_question(q(entry(id="other", evidence_command=..., row_fill=...), serial=2))
    assert view.evidence_tabs.currentIndex() == 0


def test_the_jobs_end_removes_the_tabs_and_stops_the_command(qtbot, view: QuestionView, lab) -> None:
    run, _ = lab
    (run / "mode.txt").write_text("slow", encoding="utf-8")
    view.show_question(q(entry()))
    qtbot.waitUntil(lambda: view.evidence.command_running(), timeout=TIMEOUT_MS)
    view.clear()
    view.discard_draft()                                                  # the job ended
    assert labels(view) == [] and not view.evidence.command_running()
    assert view.evidence_status.isHidden()


def test_a_question_withdrawn_and_back_keeps_its_evidence(qtbot, view: QuestionView, lab) -> None:
    run, _ = lab
    view.show_question(q(entry(), line="Model review (K = 3): action?"))
    wait_command(qtbot, view)
    before = labels(view)
    view.clear()                                                          # withdrawn: the engine went on
    view.show_question(q(entry(), serial=2))                             # the rest of the line
    assert labels(view) == before and calls(run) == ["start ok", "end"]    # same tabs, no rerun
    assert view.panel is not None


def test_the_command_tabs_never_rebuild_the_tab_the_operator_is_on(qtbot, view: QuestionView, lab) -> None:
    run, _ = lab
    (run / "extra.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    item = entry(evidence={"tables": ["*.csv", "model/*.csv"]})
    view.show_question(q(item))
    glob_tab = tab(view, "run 1/extra.csv")
    view.evidence_tabs.setCurrentWidget(glob_tab)
    wait_command(qtbot, view)
    assert tab(view, "run 1/extra.csv") is glob_tab and view.evidence_tabs.currentWidget() is glob_tab
    assert labels(view)[:3] == ["Model figures", "K table", "R&D / round 1"]


def test_a_new_question_stays_on_context_when_the_command_ends(qtbot, view: QuestionView, lab) -> None:
    view.show_question(q(entry()))
    wait_command(qtbot, view)
    view.evidence_tabs.setCurrentWidget(tab(view, "K table"))
    view.show_waiting_for_engine()
    view.show_question(q(entry(id="other"), serial=2))                   # another entry
    wait_command(qtbot, view)
    assert view.evidence_tabs.currentIndex() == 0


def test_every_row_fill_problem_is_shown(qtbot, view: QuestionView) -> None:
    item = entry(row_fill=[{"file": "k_table.csv", "answer": "Adopt", "map": {"Kmax": "k"}},
                           {"file": "k_table.csv", "answer": "Adopt", "map": {"method": "method"}}])
    view.show_question(q(item))
    wait_command(qtbot, view)
    table = k_table(qtbot, view)
    select_row(table, 0)
    assert "row_fill: column 'Kmax' not in k_table.csv" in view.evidence_status.text()
    assert view.panel.editor("Adopt", "method").currentText() == "ward"


# --------------------------------------------------------------------------- #
# two figures, the size guard
# --------------------------------------------------------------------------- #


def test_two_figures_side_by_side_when_wide_enough(qtbot, view: QuestionView) -> None:
    view.show_question(q(entry()))
    wait_command(qtbot, view)
    pair = tab(view, "Model figures")
    assert pair.pair
    view.evidence_tabs.setCurrentWidget(pair)
    qtbot.waitUntil(lambda: all(v.state() == "ready" for v in pair.figures), timeout=TIMEOUT_MS)
    threshold = pair.pair_threshold()
    pair._apply_pair_mode(threshold + 100)
    assert pair.side_by_side and pair.file_list.isHidden()
    assert all(not v.isHidden() for v in pair.figures)
    pair._apply_pair_mode(threshold - 100)
    assert not pair.side_by_side and not pair.file_list.isHidden()
    assert [v.isHidden() for v in pair.figures] == [False, True]
    pair.file_list.blockSignals(True)          # (its own handler re-reads the real, wide width)
    pair.file_list.setCurrentRow(1)
    pair.file_list.blockSignals(False)
    pair._apply_pair_mode(threshold - 100)
    assert [v.isHidden() for v in pair.figures] == [True, False]
    assert all(v.state() == "ready" for v in pair.figures)                # nothing read again
    pair._apply_pair_mode(threshold)                                       # within the hysteresis: no flip
    assert not pair.side_by_side


def test_a_table_too_large_is_never_read(qtbot, view: QuestionView, lab, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(evidence_area, "MAX_TABLE_BYTES", 4)
    view.show_question(q(entry(evidence_command=..., row_fill=...)))
    big = tab(view, "model/summary.csv")
    view.evidence_tabs.setCurrentWidget(big)
    show = big.shows[0]
    assert "is not read here" in show.big_note.text() and show.viewer.viewer("table") is None


# --------------------------------------------------------------------------- #
# row_fill
# --------------------------------------------------------------------------- #


def select_row(table, row: int) -> None:
    model = table.view.model()
    table.view.selectionModel().select(
        model.index(row, 0), QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows)


def k_table(qtbot, view: QuestionView):
    widget = tab(view, "K table")
    view.evidence_tabs.setCurrentWidget(widget)
    qtbot.waitUntil(lambda: widget.table_viewer() is not None and widget.table_viewer().state() == "ready",
                    timeout=TIMEOUT_MS)
    return widget.table_viewer()


def test_a_selected_row_fills_the_answer_and_never_chooses_or_sends(qtbot, view: QuestionView) -> None:
    sent: list = []
    view.answer_sent.connect(lambda *args: sent.append(args))
    view.show_question(q(entry()))
    wait_command(qtbot, view)
    table = k_table(qtbot, view)
    panel = view.panel
    assert not table.view.selectionModel().hasSelection()                # nothing pre-selected
    table.view.setFocus(Qt.FocusReason.TabFocusReason)                   # a focus-in selects nothing
    assert panel.editor("Adopt", "k").text() == "" and panel.editor("Adopt", "method").currentIndex() == -1
    select_row(table, 1)
    assert panel.editor("Adopt", "method").currentText() == "kmeans" and panel.editor("Adopt", "k").text() == "4"
    assert panel.chosen() is None and sent == []
    select_row(table, 2)                                                  # the arrow keys move the selection
    assert panel.editor("Adopt", "method").currentText() == "ward" and panel.editor("Adopt", "k").text() == "5"


def test_a_sorted_table_fills_the_row_shown(qtbot, view: QuestionView) -> None:
    view.show_question(q(entry()))
    wait_command(qtbot, view)
    table = k_table(qtbot, view)
    table.view.sortByColumn(2, Qt.SortOrder.DescendingOrder)            # score: 0.9, 0.5, 0.2
    select_row(table, 0)
    assert view.panel.editor("Adopt", "k").text() == "5"


def test_a_missing_column_is_one_line(qtbot, view: QuestionView) -> None:
    item = entry(row_fill=[{"file": "k_table.csv", "answer": "Adopt", "map": {"method": "method", "Kmax": "k"}}])
    view.show_question(q(item))
    wait_command(qtbot, view)
    table = k_table(qtbot, view)
    select_row(table, 0)
    assert "row_fill: column 'Kmax' not in k_table.csv" in view.evidence_status.text()
    assert view.panel.editor("Adopt", "method").currentText() == "ward"


def test_a_value_the_list_does_not_have_is_reported(qtbot, view: QuestionView, lab) -> None:
    run, _ = lab
    view.show_question(q(entry(evidence_command=..., evidence={"tables": ["model/*.csv"]},
                               row_fill=[{"file": "summary.csv", "answer": "Adopt", "map": {"a": "method", "b": "k"}}])))
    widget = tab(view, "model/summary.csv")
    view.evidence_tabs.setCurrentWidget(widget)
    qtbot.waitUntil(lambda: widget.table_viewer() is not None and widget.table_viewer().state() == "ready",
                    timeout=TIMEOUT_MS)
    select_row(widget.table_viewer(), 0)
    assert "'1' is not one of the choices of Method" in view.evidence_status.text()
    assert view.panel.editor("Adopt", "k").text() == "2"
