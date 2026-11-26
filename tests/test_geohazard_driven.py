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
    lines, asked, finished, evidence = [], [], [], {}

    def on_question(job, question):
        asked.append(question)
        if question.id == "03.joint_set_review" and "review" not in evidence:
            out = job.run_dir / "_evidence" / question.id
            out.mkdir(parents=True, exist_ok=True)
            code = adapter.main(["evidence", "--prompt", question.id, "--params", str(job.run_dir / "params.json"),
                                 "--out", str(out)])
            evidence["review"] = (code, out)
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
            time.sleep(0.02)
    assert finished, "the run did not end within {0} s".format(RUN_TIMEOUT_S)
    job, code, ok = finished[0]
    records = [json.loads(line) for line in (job.run_dir / "prompt_log.jsonl").read_text(encoding="utf-8").splitlines()]
    return {"job": job, "code": code, "ok": ok, "lines": lines, "asked": asked, "records": records,
            "evidence": evidence}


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
