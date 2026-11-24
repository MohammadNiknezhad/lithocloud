"""Amendment A9 (2026-11-24): the "declared output missing" warning respects
an output's ``optional``.

Each case runs a real subprocess - a stub engine whose script writes only some
of its declared outputs - through the JobRunner, as the shell does.
"""

from __future__ import annotations

from pathlib import Path

from lithocloud.core import is_done, load_manifest, scan_project
from lithocloud.ui.job_runner import JobRequest, JobRunner

TIMEOUT_MS = 30_000

STUB_YAML = """\
id: stub
name: Stub
version: "0.0"
actions:
  - id: some
    label: Writes one of three outputs
    outputs:
      - {key: kept, type: table}
      - {key: extra, type: table, optional: true}
      - {key: gone, type: table}
  - id: none_optional
    label: Writes nothing; every output optional
    outputs:
      - {key: extra, type: table, optional: true}
      - {key: scans, type: table, indexed: true, optional: true}
  - id: none_mixed
    label: Writes nothing; one output required
    outputs:
      - {key: extra, type: table, optional: true}
      - {key: needed, type: table}
  - id: indexed
    label: Writes kept only; two indexed outputs
    outputs:
      - {key: kept, type: table}
      - {key: maybe, type: table, indexed: true, optional: true}
      - {key: scan, type: table, indexed: true}
  - id: empty_list
    label: Lists an optional output with no files
    outputs:
      - {key: kept, type: table}
      - {key: extra, type: table, optional: true}
  - id: odd_keys
    label: Writes an indexed key with a superscript digit
    outputs:
      - {key: kept, type: table}
      - {key: scan, type: table, indexed: true, optional: true}
  - id: deep
    label: Writes an outputs.json nested too deep to read
    outputs:
      - {key: kept, type: table}
  - id: bad_values
    label: Gives outputs that are not paths
    outputs:
      - {key: kept, type: table}
      - {key: extra, type: table, optional: true}
      - {key: weird, type: table}
      - {key: scan, type: table, indexed: true, optional: true}
run:
  command: "{python} stub.py {action} {run_dir}"
  cwd: .
"""

STUB_SCRIPT = """\
import json, sys
from pathlib import Path
action, run_dir = sys.argv[1], Path(sys.argv[2])
if action == "deep":
    (run_dir / "outputs.json").write_text("[" * 100000 + "]" * 100000, encoding="utf-8")
elif action in ("some", "indexed", "empty_list", "bad_values", "odd_keys"):
    (run_dir / "kept.csv").write_text("a,b\\n1,2\\n", encoding="utf-8")
    mapping = {"kept": ["kept.csv"]}
    if action == "empty_list":
        mapping["extra"] = []
    if action == "bad_values":
        mapping.update({"extra": 1, "weird": [None], "scan1": {"file": "kept.csv"}})
    if action == "odd_keys":
        mapping["scan\\u00b2"] = ["kept.csv"]
    (run_dir / "outputs.json").write_text(json.dumps(mapping), encoding="utf-8")
"""


def run_stub(qtbot, tmp_path: Path, action: str) -> tuple[bool, list[str], Path]:
    folder = tmp_path / "engines" / "stub"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "engine.yaml").write_text(STUB_YAML, encoding="utf-8")
    (folder / "stub.py").write_text(STUB_SCRIPT, encoding="utf-8")
    engine = load_manifest(folder)

    workspace = tmp_path / "ws"
    runner = JobRunner(workspace)
    lines: list[str] = []
    finished: list[tuple] = []
    runner.job_log.connect(lines.append)
    runner.job_finished.connect(lambda job, code, ok: finished.append((job, ok)))
    runner.submit(JobRequest(engine=engine, action=engine.action(action)))
    qtbot.waitUntil(lambda: bool(finished), timeout=TIMEOUT_MS)
    job, ok = finished[0]
    return ok, lines, workspace


def warnings(lines: list[str]) -> list[str]:
    return [line for line in lines if line.startswith("WARNING: ")]


def test_an_optional_output_left_out_is_not_a_warning(qtbot, tmp_path: Path) -> None:
    ok, lines, workspace = run_stub(qtbot, tmp_path, "some")
    assert ok
    assert warnings(lines) == ["WARNING: declared output 'gone' missing from outputs.json"]
    assert [a.artifact_id.split("__")[1] for a in scan_project(workspace)] == ["kept"]


def test_no_outputs_json_is_silent_when_every_output_is_optional(qtbot, tmp_path: Path) -> None:
    ok, lines, workspace = run_stub(qtbot, tmp_path, "none_optional")
    assert ok
    assert warnings(lines) == []
    assert scan_project(workspace) == []
    assert any("finished OK, 0 artifact(s) registered" in line for line in lines)


def test_no_outputs_json_still_warns_when_one_output_is_required(qtbot, tmp_path: Path) -> None:
    ok, lines, _workspace = run_stub(qtbot, tmp_path, "none_mixed")
    assert ok
    assert warnings(lines) == [
        "WARNING: engine wrote no outputs.json; declared outputs were not registered"
    ]


def test_an_indexed_output_warns_only_when_it_is_required(qtbot, tmp_path: Path) -> None:
    ok, lines, _workspace = run_stub(qtbot, tmp_path, "indexed")
    assert ok
    assert warnings(lines) == [
        "WARNING: declared output 'scan' (indexed) has no scan<n> entry in outputs.json"
    ]


def test_an_optional_output_listed_with_no_files_is_not_a_warning(qtbot, tmp_path: Path) -> None:
    ok, lines, workspace = run_stub(qtbot, tmp_path, "empty_list")
    assert ok
    assert warnings(lines) == []
    assert len(scan_project(workspace)) == 1


def test_outputs_that_are_not_paths_are_warnings_and_the_queue_goes_on(qtbot, tmp_path: Path) -> None:
    """Review MANIFEST-1 (there before A9): a value that is not a path or a
    list of paths raised past the job runner, so no _DONE.json was written,
    job_finished never came and every queued job waited for ever."""
    ok, lines, workspace = run_stub(qtbot, tmp_path, "bad_values")
    assert ok
    assert warnings(lines) == [
        "WARNING: output 'extra': outputs.json must give a path or a list of paths, not 1",
        "WARNING: output 'weird': outputs.json must give a path or a list of paths, not [null]",
        "WARNING: output 'scan1': outputs.json must give a path or a list of paths, not "
        '{"file": "kept.csv"}',
    ]
    (run_dir,) = (workspace / "runs").iterdir()
    assert is_done(run_dir)
    assert [a.artifact_id.split("__")[1] for a in scan_project(workspace)] == ["kept"]


def test_an_indexed_key_with_a_superscript_digit_is_not_the_slots(qtbot, tmp_path: Path) -> None:
    """Review REG-CORRECTNESS-8 (there before A9): 'scan\u00b2' passed
    str.isdigit(), then int() raised and the queue stalled."""
    ok, lines, workspace = run_stub(qtbot, tmp_path, "odd_keys")
    assert ok
    assert warnings(lines) == [
        "WARNING: outputs.json names 'scan\u00b2', which the manifest does not declare"
    ]
    (run_dir,) = (workspace / "runs").iterdir()
    assert is_done(run_dir)


def test_an_outputs_json_too_deep_to_read_is_a_warning(qtbot, tmp_path: Path) -> None:
    ok, lines, workspace = run_stub(qtbot, tmp_path, "deep")
    assert ok
    (line,) = warnings(lines)
    assert line.startswith("WARNING: unreadable outputs.json - ")
    (run_dir,) = (workspace / "runs").iterdir()
    assert is_done(run_dir)


def test_any_failure_while_registering_is_a_warning_and_the_queue_goes_on(
    qtbot, tmp_path: Path, monkeypatch
) -> None:
    """Review REG3-9: the catch-all around the registration itself."""
    from lithocloud.ui import job_runner

    def boom(*_args, **_kwargs):
        raise RuntimeError("unforeseen")

    monkeypatch.setattr(job_runner.core_artifacts, "write_provenance", boom)
    folder = tmp_path / "engines" / "stub"
    folder.mkdir(parents=True)
    (folder / "engine.yaml").write_text(STUB_YAML, encoding="utf-8")
    (folder / "stub.py").write_text(STUB_SCRIPT, encoding="utf-8")
    engine = load_manifest(folder)
    runner = JobRunner(tmp_path / "ws")
    lines: list[str] = []
    finished: list[bool] = []
    runner.job_log.connect(lines.append)
    runner.job_finished.connect(lambda job, code, ok: finished.append(ok))
    runner.submit(JobRequest(engine=engine, action=engine.action("some")))
    runner.submit(JobRequest(engine=engine, action=engine.action("none_optional")))
    qtbot.waitUntil(lambda: len(finished) == 2, timeout=TIMEOUT_MS)
    assert finished == [True, True]                              # the second job ran
    assert "WARNING: the outputs could not be registered - RuntimeError('unforeseen')" in lines


def test_the_run_still_completes(qtbot, tmp_path: Path) -> None:
    ok, _lines, workspace = run_stub(qtbot, tmp_path, "none_optional")
    (run_dir,) = (workspace / "runs").iterdir()
    assert ok and is_done(run_dir)
