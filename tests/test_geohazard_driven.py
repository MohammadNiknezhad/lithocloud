"""Session V12: one real geohazard run driven by the shell (architecture
sections 24 and 25) - wall75 under the Audited preset with the cloud's normals
and 'Accept input proposals' ticked, through the shell's own JobRunner over
pipes, every operator question answered by its prompts entry id.

What it proves on the engine's real output: every question is a known entry of
prompts_run.json (none unknown); the 01 / 02 input checks and the auto questions
are answered by themselves, nothing else is; an auto entry's anchor is printed
only in its own question line (the log shows each such line once, answered);
the adapter's evidence command finds the joint-set evidence on disk while the
review waits; the run ends OK with the driven manifest and a config without
progress.console. Skipped, never failed, without ../geohazard-pipeline.

Session L3: while the review waits, the adapter's live file (A14) lists the
per-method results from their folders - 03_facets/_DONE.json is not written
yet - and after exit code 0 its last write equals outputs.json.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from geohazard_support import ENGINE_DIR, INTERFACE_FILE, PIPELINE_DIR, SIBLING_CONFIG, adapter, preset_params
from lithocloud.core import load_manifest
from lithocloud.core.evidence import parse_evidence

BUILD_WALL75 = (
    "import sys; sys.path.insert(0, sys.argv[1]); "
    "from tests.test_u6_q1_faces import wall_cloud, outward; "
    "from tests.test_k2_model_selection import write_cloud; "
    "xyz, normals = wall_cloud(outward(75.0)); write_cloud(sys.argv[2], xyz, normals)"
)
WALL75 = {"reference_mode": "direction", "reference_xyz": [-0.342020, -0.939693, 0.0],
          "facets_use_input_normals": True, "facets_input_normal_orientation": "preserve"}
#: the operator's answers, by prompts entry id (the input checks are answered by themselves)
ANSWERS = {"03.joint_set_review": "", "03.adoption_confirmation": "s", "05.face_adopt": "",
           "05.candidate_role": "u"}
RUN_TIMEOUT_S = 900
PROMPTS = json.loads((ENGINE_DIR / "prompts_run.json").read_text(encoding="utf-8"))
#: session L3: the live file (form_table.json 'live') and the outputs that expand over the methods
LIVE_NAME = adapter.LIVE["block"]["file"]
METHOD_KEYS = {spec["key"] for spec in adapter.OUTPUTS if any("<method>" in pattern for pattern in spec["files"])}
#: how long the review may wait for the live file's next write (it is rewritten every LIVE['every_s'] s)
LIVE_WAIT_S = 60
AUTO = {entry["id"]: entry["anchor"] for entry in PROMPTS["prompts"] if entry["mode"] == "auto"}
AUTO_IF = {entry["id"] for entry in PROMPTS["prompts"] if "auto_if" in entry}


@pytest.fixture(scope="module")
def driven(qapp, tmp_path_factory):
    if not (SIBLING_CONFIG.is_file() and INTERFACE_FILE.is_file()):
        pytest.skip("../geohazard-pipeline (with docs/engine_interface.json) is not checked out beside this repo")
    from PySide6.QtCore import QEventLoop, QTimer

    from lithocloud.ui.input_files import ExternalFile
    from lithocloud.ui.job_runner import JobRequest, JobRunner

    root = tmp_path_factory.mktemp("v12")          # short: the engine's deepest file stays under Windows' 260
    cloud = root / "wall75.txt"
    subprocess.run([sys.executable, "-B", "-c", BUILD_WALL75, str(PIPELINE_DIR), str(cloud)], cwd=str(root),
                   check=True, capture_output=True, text=True)
    engine = load_manifest(ENGINE_DIR)
    runner = JobRunner(root / "ws")
    runner.python = sys.executable
    runner.console_for_prompts = lambda: False      # the safety switch off (driven), never the registry
    lines, asked, finished, evidence, live = [], [], [], {}, {}

    def on_question(job, question):
        asked.append(question)
        if question.id == "03.joint_set_review" and "review" not in evidence:
            out = job.run_dir / "_evidence" / question.id
            out.mkdir(parents=True, exist_ok=True)
            code = adapter.main(["evidence", "--prompt", question.id, "--params", str(job.run_dir / "params.json"),
                                 "--out", str(out)])
            evidence["review"] = (code, out)
            live["pending"] = (job, question, time.monotonic())      # L3: answered once the live file is read
            return
        if question.id in ANSWERS:
            QTimer.singleShot(0, lambda: runner.answer(question, ANSWERS[question.id]))
        else:
            QTimer.singleShot(0, runner.cancel_current)  # an unexpected question: the test fails on 'asked'

    runner.job_log.connect(lines.append)
    runner.question_asked.connect(on_question)
    runner.job_finished.connect(lambda job, code, ok: finished.append((job, code, ok)))
    params = preset_params("audited", accept_input_proposals=True, **WALL75)
    params.pop("preset")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PYTHONDONTWRITEBYTECODE", "1")
        runner.submit(JobRequest(engine=engine, action=engine.action("run"), params=params,
                                 inputs={"cloud": ExternalFile(cloud)}, preset="audited"))
        started = time.monotonic()
        while not finished and time.monotonic() - started < RUN_TIMEOUT_S:
            qapp.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 100)
            pending = live.pop("pending", None)
            if pending is not None:                  # L3: the review waits - what does the live file list?
                job, question, since = pending
                try:
                    listed = json.loads((job.run_dir / LIVE_NAME).read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    listed = None
                if (listed is not None and METHOD_KEYS <= set(listed)) or time.monotonic() - since > LIVE_WAIT_S:
                    native = adapter.find_native_run_dir(job.run_dir)
                    live["review"] = {"listed": listed, "run_dir": job.run_dir,
                                      "report": native is not None
                                      and (native / adapter.LAUNCH["method_source"]["file"]).exists()}
                    runner.answer(question, ANSWERS[question.id])
                else:
                    live["pending"] = pending
            time.sleep(0.02)
    assert finished, "the run did not end within {0} s".format(RUN_TIMEOUT_S)
    job, code, ok = finished[0]
    records = [json.loads(line) for line in (job.run_dir / "prompt_log.jsonl").read_text(encoding="utf-8").splitlines()]
    return {"job": job, "code": code, "ok": ok, "lines": lines, "asked": asked, "records": records,
            "evidence": evidence, "live": live}


def test_the_driven_run_ends_ok_with_only_known_questions(driven) -> None:
    assert driven["ok"] and driven["code"] == 0, driven["lines"][-40:]
    known = {entry["id"] for entry in PROMPTS["prompts"]}
    assert all(record["id"] in known and record["mode"] != "unknown" for record in driven["records"])
    assert [question.id for question in driven["asked"]] == ["03.joint_set_review", "03.adoption_confirmation",
                                                             "05.face_adopt", "05.candidate_role"]
    manifest = json.loads((driven["job"].run_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["driven"] is True and manifest["prompts"] == "prompts_run.json"
    config = json.loads((driven["job"].run_dir / adapter.CONFIG_NAME).read_text(encoding="utf-8"))
    assert "progress" not in config                         # no console: no [progress] lines to mix in


def test_who_answered_what(driven) -> None:
    """The input checks (Accept input proposals) and the auto questions by themselves, with
    their proposal or Enter; the four decisions and the face check by the operator."""
    by = {}
    for record in driven["records"]:
        by.setdefault(record["id"], set()).add((record["by"], record["answer"]))
    for pid in ("01.mapping_accept", "02.crs_magnitude_confirm"):
        assert by[pid] == {("auto", "y")}, pid
    assert by["01.spacing"] == {("auto", "")}
    for pid in ("03.normal_radius", "03.normals_source", "03.flip_normals", "05.friction", "06.point_radius"):
        assert by[pid] == {("auto", "")}, pid
    for pid, answer in ANSWERS.items():
        assert by[pid] == {("operator", answer)}, pid
    assert set(by) <= set(AUTO) | AUTO_IF | set(ANSWERS)


def test_an_auto_anchor_is_printed_only_in_its_question_line(driven) -> None:
    """Item 1: on the run's full output each auto entry's anchor occurs only in its own
    question line - as many times as the question was answered, each time on the answered
    line the log shows."""
    counts = {}
    for record in driven["records"]:
        counts[record["id"]] = counts.get(record["id"], 0) + 1
    for pid, anchor in AUTO.items():
        shown = [line for line in driven["lines"] if anchor in line]
        assert len(shown) == counts.get(pid, 0), (pid, shown)
        assert all(line.endswith("   [auto, Enter]") for line in shown), (pid, shown)


def test_the_evidence_command_on_the_real_review(driven) -> None:
    """Item 3 on real data: while the review waits, the edge-free comparison, the Watson
    tab (criteria plot and stereonet) and the K table are on disk."""
    code, out = driven["evidence"]["review"]
    assert code == 0
    answer = parse_evidence(out / "evidence.json")
    assert [tab.label for tab in answer.tabs] == ["Edge-free", "watson", "K table"]
    assert all(Path(path).is_file() for tab in answer.tabs for path in tab.files)
    rows = (out / "k_table.csv").read_text(encoding="utf-8").splitlines()
    assert rows[0] == "method,K,valid,stable,suggested by,selected"
    assert len(rows) > 2 and all(row.startswith("watson,") for row in rows[1:])
    assert sum(row.endswith(",True") for row in rows[1:]) == 1         # Watson's selected valid K, copied
    assert answer.notes and answer.notes[0].startswith("Edge-free fit: CLEAN ")


def test_the_live_file_lists_the_per_method_results_while_the_review_waits(driven) -> None:
    """Session L3 on real data: the criteria plot, the stereonet and the search
    tables of each method that ran are listed - from their folders, the stage
    report not written yet - so the shell can open them while the question waits."""
    review = driven["live"]["review"]
    listed = review["listed"]
    assert listed is not None and METHOD_KEYS <= set(listed), listed
    assert review["report"] is False                                    # 03_facets/_DONE.json: not yet
    methods = adapter.PROMPTS_TABLE["evidence"]["methods"]
    named = {method for key in METHOD_KEYS for path in listed[key] for method in methods
             if "/{0}/".format(method) in path}
    assert named == {"watson"}                                          # Audited: Watson only
    assert not any("/edge_free/" in path for key in METHOD_KEYS for path in listed[key])   # never a method
    assert all((review["run_dir"] / path).is_file() for files in listed.values() for path in files)


def test_after_exit_0_the_live_file_equals_outputs_json(driven) -> None:
    run_dir = driven["job"].run_dir
    outputs = json.loads((run_dir / "outputs.json").read_text(encoding="utf-8"))
    assert json.loads((run_dir / LIVE_NAME).read_text(encoding="utf-8")) == outputs
    assert METHOD_KEYS <= set(outputs)


# --------------------------------------------------------------------------- #
# V12 follow-up: a K-table row adopts another Watson K under Audited (Watson only)
# --------------------------------------------------------------------------- #

ADOPT = "Adopt a method's fit at K"


@pytest.fixture(scope="module")
def adopted_at_k(qapp, tmp_path_factory):
    """wall75 under Audited (Watson only) driven in LithoCloud's own window: at the review a
    K-table row of another valid Watson K is selected, 'Adopt a method's fit at K' sent, then
    Save; the face and the role by their buttons, the input checks by themselves. Settings in
    a temporary INI, never the registry."""
    if not (SIBLING_CONFIG.is_file() and INTERFACE_FILE.is_file()):
        pytest.skip("../geohazard-pipeline (with docs/engine_interface.json) is not checked out beside this repo")
    from PySide6.QtCore import QEventLoop, QItemSelectionModel, QSettings, Qt

    from lithocloud.core import create_project
    from lithocloud.ui import settings
    from lithocloud.ui.input_files import ExternalFile
    from lithocloud.ui.job_runner import JobRequest
    from lithocloud.ui.evidence_area import RUNNING_TEXT
    from lithocloud.ui.main_window import MainWindow

    root = tmp_path_factory.mktemp("v12k")          # short: the engine's deepest file stays under Windows' 260
    cloud = root / "wall75.txt"
    subprocess.run([sys.executable, "-B", "-c", BUILD_WALL75, str(PIPELINE_DIR), str(cloud)], cwd=str(root),
                   check=True, capture_output=True, text=True)

    def pump_until(condition, timeout, what):
        started = time.monotonic()
        while not condition():
            assert time.monotonic() - started < timeout, "waited {0} s for {1}".format(timeout, what)
            qapp.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
            time.sleep(0.02)

    found = {"asked": []}
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PYTHONDONTWRITEBYTECODE", "1")
        ini = str(root / "lithocloud.ini")
        patch.setattr(settings, "_store", lambda: QSettings(ini, QSettings.Format.IniFormat))
        patch.setattr(settings, "_legacy_store", lambda: QSettings(ini + ".old", QSettings.Format.IniFormat))
        window = MainWindow(create_project("Site", root / "project"), engines_root=ENGINE_DIR.parents[1])
        window.resize(1600, 900)
        window.show()
        window.runner.python = sys.executable
        engine = next(item for item in window.engines if item.id == "geohazard")
        finished = []
        window.runner.job_finished.connect(lambda job, code, ok: finished.append((job, code, ok)))
        params = preset_params("audited", accept_input_proposals=True, **WALL75)
        params.pop("preset")
        window.runner.submit(JobRequest(engine=engine, action=engine.action("run"), params=params,
                                        inputs={"cloud": ExternalFile(cloud)}, preset="audited"))
        view = window.question_view
        serial = 0
        try:
            while True:
                pump_until(lambda: finished or (view.question() is not None and view.question().serial > serial),
                           RUN_TIMEOUT_S, "a question")
                question = view.question()
                if question is None or question.serial <= serial:
                    break
                serial = question.serial
                found["asked"].append(question.id)
                panel = view.panel
                if question.id == "03.joint_set_review":
                    # the evidence round of THIS review ended (its outcome handled, not only the command
                    # stopped - the end is reported on the next event-loop turn) and its K table is there
                    pump_until(lambda: not view.evidence.command_running()
                               and RUNNING_TEXT not in view.evidence.status_lines()
                               and "K table" in view.evidence.tab_labels(), 120, "the review's evidence round")
                    found["offered"] = panel.offered_labels()
                    widget = next(item for item in view.evidence.evidence_widgets() if item.tab.label == "K table")
                    view.evidence_tabs.setCurrentWidget(widget)
                    pump_until(lambda: widget.table_viewer() is not None and widget.table_viewer().state() == "ready",
                               60, "the K table")
                    table = widget.table_viewer()
                    model = table.view.model()
                    header = [model.headerData(column, Qt.Orientation.Horizontal) for column in range(model.columnCount())]
                    rows = [{header[column]: model.index(row, column).data() for column in range(model.columnCount())}
                            for row in range(model.rowCount())]
                    others = [index for index, row in enumerate(rows) if row["valid"] == "True" and row["selected"] == "False"]
                    pick = next((index for index in others if rows[index]["K"] != "1"), others[0])
                    table.view.selectionModel().select(model.index(pick, 0),
                                                       QItemSelectionModel.SelectionFlag.ClearAndSelect
                                                       | QItemSelectionModel.SelectionFlag.Rows)
                    pump_until(lambda: panel.editor(ADOPT, "K").text() != "", 10, "the row fill")
                    found["row"] = rows[pick]
                    found["selected"] = next(row["K"] for row in rows if row["selected"] == "True")
                    found["filled"] = (panel.editor(ADOPT, "method").currentText(), panel.editor(ADOPT, "K").text(),
                                       panel.chosen())
                    panel.button(ADOPT).click()
                    panel.send_button.click()
                elif question.id in ("03.adoption_confirmation", "05.face_adopt", "05.candidate_role"):
                    label = {"03.adoption_confirmation": "Save and continue", "05.face_adopt": "Adopt the proposed face",
                             "05.candidate_role": "Leave unresolved"}[question.id]
                    panel.button(label).click()
                    panel.send_button.click()
                else:
                    window.runner.cancel_current()              # an unexpected question: the test fails on 'asked'
                    break
            pump_until(lambda: bool(finished), RUN_TIMEOUT_S, "the end of the run")
        finally:
            job = window.runner.current
            if job is not None and not job.done and job.pid():
                subprocess.run(["taskkill", "/PID", str(job.pid()), "/T", "/F"], capture_output=True,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            window.close()
    job, code, ok = finished[0]
    native = [path for path in sorted(job.run_dir.iterdir()) if path.is_dir() and (path / "manifest.json").is_file()][-1]
    found["record"] = json.loads((native / "03_facets" / "_DONE.json").read_text(encoding="utf-8"))["stats"]["joint_sets"]
    found["log"] = [json.loads(line) for line in (job.run_dir / "prompt_log.jsonl").read_text(encoding="utf-8").splitlines()]
    found.update(ok=ok, code=code)
    return found


def test_a_k_table_row_adopts_another_watson_k_under_audited(adopted_at_k) -> None:
    """V12 follow-up: in a Watson-only review (Audited) the panel offers 'Adopt a method's fit
    at K' and 'Accept the selected valid K'; selecting a K-table row of another valid K fills
    method and K without choosing or sending; sent and saved, the stage-03 record says
    operator_adopted with that K."""
    found = adopted_at_k
    assert found["ok"] and found["code"] == 0
    assert found["asked"] == ["03.joint_set_review", "03.adoption_confirmation", "05.face_adopt", "05.candidate_role"]
    assert {ADOPT, "Accept the selected valid K"} <= set(found["offered"])
    row = found["row"]
    assert row["method"] == "watson" and row["valid"] == "True" and row["K"] != found["selected"]
    assert found["filled"] == ("watson", row["K"], None)                  # filled, nothing chosen, nothing sent
    review = next(record for record in found["log"] if record["id"] == "03.joint_set_review")
    assert (review["by"], review["label"], review["answer"]) == ("operator", ADOPT, "watson " + row["K"])
    assert review["fields"] == {"method": "watson", "K": int(row["K"])}
    record = found["record"]
    assert record["adoption"] == "operator_adopted"
    assert record["adoption_details"]["method"] == "watson"
    assert record["adoption_details"]["K"] == int(row["K"])
    assert record["adoption_confirmation"]["answer"] == "s"
