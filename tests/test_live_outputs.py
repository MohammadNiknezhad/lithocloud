"""Amendment A14 (session L1): live results - the core side.

The manifest's live_outputs block and its refusals, the reading rules one by
one (a bad live file, an undeclared key, a path outside the run folder, a
file listed only once stable, a file that changes after being listed), and
the scan that finds a run that did not finish. No Qt, no engine process: the
tests write the files the reader reads.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

import pytest

from conftest import write_manifest
from lithocloud.core import (
    IOSpec,
    LiveOutputsError,
    LiveOutputsReader,
    LiveOutputsSpec,
    ManifestError,
    incomplete_runs,
    load_manifest,
    run_status_word,
    scan_project,
)
from lithocloud.core.live_outputs import LIVE_POLL_MS_DEFAULT, MAX_LIVE_BYTES
from lithocloud.core.runs import finish_run, write_run_manifest

LIVE_MANIFEST = """
id: livey
name: Live engine
version: 1.0.0
actions:
  - id: go
    label: Go
    outputs:
      - {{key: figure, type: figure, label: A figure, first: true}}
      - {{key: table, type: table}}
      - {{key: scan, type: pointcloud, indexed: true}}
{block}
  - id: plain
    label: Plain
    outputs:
      - {{key: figure, type: figure}}
run:
  command: "{{python}} live.py {{action}} --out {{run_dir}}"
  cwd: .
"""
GOOD_BLOCK = "    live_outputs:\n      file: outputs.live.json\n      poll_ms: 1000"
OUTPUTS = (IOSpec(key="figure", type="figure"), IOSpec(key="table", type="table"),
           IOSpec(key="scan", type="pointcloud", indexed=True))


def engine_with(tmp_path: Path, block: str = GOOD_BLOCK, name: str = "livey"):
    folder = tmp_path / "engines" / name
    write_manifest(folder, LIVE_MANIFEST.format(block=block).replace("id: livey", "id: " + name))
    return load_manifest(folder)


# --------------------------------------------------------------------------- #
# The manifest
# --------------------------------------------------------------------------- #


def test_the_block_is_read_with_its_default_poll_interval(tmp_path: Path) -> None:
    engine = engine_with(tmp_path, "    live_outputs:\n      file: sub/live.json")
    spec = engine.action("go").live_outputs
    assert spec == LiveOutputsSpec(file="sub/live.json", poll_ms=LIVE_POLL_MS_DEFAULT)
    assert LIVE_POLL_MS_DEFAULT == 3000
    assert engine_with(tmp_path, name="other").action("go").live_outputs.poll_ms == 1000


@pytest.mark.parametrize("block, fragment", [
    ("    live_outputs:\n      file: x.json\n      every: 2", "unknown key(s) every"),
    ("    live_outputs:\n      poll_ms: 2000", "missing 'file'"),
    ("    live_outputs:\n      file: C:/runs/x.json", "must be relative to the run folder"),
    ("    live_outputs:\n      file: /x.json", "must be relative to the run folder"),
    ("    live_outputs:\n      file: ../x.json", "must be relative to the run folder"),
    ("    live_outputs:\n      file: sub/../../x.json", "must be relative to the run folder"),
    ("    live_outputs:\n      file: '*.json'", "must name one file, not a pattern"),
    ("    live_outputs:\n      file: 'live?.json'", "must name one file, not a pattern"),
    ("    live_outputs:\n      file: outputs.json", "may not be outputs.json"),
    ("    live_outputs:\n      file: ./OUTPUTS.JSON", "may not be outputs.json"),
    ("    live_outputs:\n      file: 'outputs.json.'", "may not be outputs.json"),       # Windows opens outputs.json
    ("    live_outputs:\n      file: 'Outputs.Json . '", "may not be outputs.json"),
    ("    live_outputs:\n      file: sub/", "names a folder"),
    ("    live_outputs:\n      file: sub/.", "names a folder"),
    ("    live_outputs:\n      file: '.'", "names a folder"),
    ("    live_outputs:\n      file: x.json\n      poll_ms: 999", "'poll_ms' must be a whole number from 1000 to 10000"),
    ("    live_outputs:\n      file: x.json\n      poll_ms: 10001", "from 1000 to 10000"),
    ("    live_outputs:\n      file: x.json\n      poll_ms: 1500.0", "from 1000 to 10000"),
    ("    live_outputs:\n      file: x.json\n      poll_ms: true", "from 1000 to 10000"),
])
def test_a_bad_block_is_refused_naming_the_manifest_the_action_and_the_key(tmp_path: Path, block, fragment) -> None:
    with pytest.raises(ManifestError) as caught:
        engine_with(tmp_path, block)
    message = str(caught.value)
    assert "engine.yaml" in message and "action 'go': live_outputs: " in message and fragment in message, message


def test_a_block_that_is_not_a_mapping_is_refused_naming_the_key(tmp_path: Path) -> None:
    with pytest.raises(ManifestError) as caught:
        engine_with(tmp_path, "    live_outputs: outputs.live.json")
    assert "engine.yaml" in str(caught.value) and "live_outputs" in str(caught.value)


def test_the_block_is_refused_on_an_action_without_outputs(tmp_path: Path) -> None:
    folder = tmp_path / "engines" / "bare"
    write_manifest(folder, """
id: bare
name: Bare
version: 1.0.0
actions:
  - id: go
    label: Go
    live_outputs: {file: outputs.live.json}
run:
  command: "{python} x.py --out {run_dir}"
""")
    with pytest.raises(ManifestError, match=r"action 'go': live_outputs: the action declares no outputs"):
        load_manifest(folder)


def test_an_action_without_the_block_is_unchanged(tmp_path: Path) -> None:
    with_block, without = engine_with(tmp_path), engine_with(tmp_path, "", name="noblock")
    assert without.action("go").live_outputs is None and with_block.action("plain").live_outputs is None
    for field in ("label", "interactive", "inputs", "outputs", "params", "presets", "progress", "prompts"):
        assert getattr(without.action("go"), field) == getattr(with_block.action("go"), field), field


def test_the_spec_alone_refuses_what_the_manifest_refuses() -> None:
    with pytest.raises(LiveOutputsError, match="must be a mapping"):
        LiveOutputsSpec.from_dict(["outputs.live.json"])
    assert LiveOutputsSpec.from_dict({"file": " live.json "}).to_dict() == {"file": "live.json", "poll_ms": 3000}


# --------------------------------------------------------------------------- #
# Reading
# --------------------------------------------------------------------------- #

SPEC = LiveOutputsSpec(file="outputs.live.json", poll_ms=1000)


def live(run_dir: Path, mapping, raw: bytes | None = None) -> None:
    path = run_dir / SPEC.file
    path.write_bytes(raw if raw is not None else json.dumps(mapping).encode("utf-8"))


def keys(reader: LiveOutputsReader) -> dict:
    return {result.key: [(item.name, item.stable) for item in result.files] for result in reader.results}


@pytest.fixture()
def run_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "runs" / "2026-11-27_1000_livey_go"
    folder.mkdir(parents=True)
    return folder


def test_a_file_is_listed_once_stable_in_two_readings_in_a_row(run_dir: Path) -> None:
    reader = LiveOutputsReader(run_dir, SPEC, OUTPUTS)
    assert reader.poll() is False and reader.results == ()                 # no live file yet: nothing, no error
    (run_dir / "a.png").write_bytes(b"one")
    live(run_dir, {"figure": "a.png"})                                     # a single path: a one-file list
    assert reader.poll() is False and reader.results == ()                 # seen once: not shown yet
    assert reader.poll() is True
    assert keys(reader) == {"figure": [("a.png", True)]}
    assert reader.results[0].type == "figure" and reader.results[0].changed > 0
    assert reader.poll() is False                                          # nothing changed, nothing to redraw


def test_a_zero_byte_file_that_is_stable_is_a_file(run_dir: Path) -> None:
    (run_dir / "empty.csv").write_bytes(b"")
    live(run_dir, {"table": ["empty.csv"]})
    reader = LiveOutputsReader(run_dir, SPEC, OUTPUTS)
    reader.poll()
    reader.poll()
    assert keys(reader) == {"table": [("empty.csv", True)]}


def test_a_result_lists_its_stable_files_in_the_files_order(run_dir: Path) -> None:
    for name in ("b.png", "a.png"):
        (run_dir / name).write_bytes(name.encode())
    live(run_dir, {"figure": ["b.png", "a.png", "b.png", "late.png"]})
    reader = LiveOutputsReader(run_dir, SPEC, OUTPUTS)
    reader.poll()
    (run_dir / "late.png").write_bytes(b"late")                            # appears after the first reading
    reader.poll()
    assert keys(reader) == {"figure": [("b.png", True), ("a.png", True)]}  # each once; 'late' not stable yet
    reader.poll()
    assert keys(reader) == {"figure": [("b.png", True), ("a.png", True), ("late.png", True)]}


def test_a_file_that_changes_after_being_listed(run_dir: Path) -> None:
    """Listed, then rewritten: it stays listed but is not stable until two
    readings agree again, and its version (what a view compares) moves only
    then."""
    path = run_dir / "a.png"
    path.write_bytes(b"first")
    live(run_dir, {"figure": ["a.png"]})
    reader = LiveOutputsReader(run_dir, SPEC, OUTPUTS)
    reader.poll()
    reader.poll()
    first = reader.results[0].files[0]
    assert first.stable and first.version == (5, os.stat(path).st_mtime_ns)
    changed_at = reader.results[0].changed
    path.write_bytes(b"second, longer")
    assert reader.poll() is True                                           # now changing: shown as such
    changing = reader.results[0].files[0]
    assert (changing.stable, changing.version) == (False, first.version)
    assert reader.results[0].changed == changed_at                         # no new content yet
    assert reader.poll() is True                                           # stable again: the new version
    again = reader.results[0].files[0]
    assert again.stable and again.version == (14, os.stat(path).st_mtime_ns)
    assert reader.results[0].changed >= changed_at


BAD_FILES = {
    "partial": b'{"figure": ["a.png"], "table": [',        # written while read
    "not an object": b'["a.png"]',
    "not text": b"\xff\xfe not text",
    # valid JSON that WOULD list the table too, were the size not checked
    "over 1 MB": b'{"figure": ["a.png"], "table": ["t.csv"]}' + b" " * MAX_LIVE_BYTES,
}


@pytest.mark.parametrize("name", list(BAD_FILES))
def test_a_bad_live_file_keeps_the_last_good_reading(run_dir: Path, name: str) -> None:
    raw = BAD_FILES[name]
    (run_dir / "a.png").write_bytes(b"x")
    (run_dir / "t.csv").write_bytes(b"a\n1\n")
    live(run_dir, {"figure": ["a.png"]})
    reader = LiveOutputsReader(run_dir, SPEC, OUTPUTS)
    reader.poll()
    reader.poll()
    before = reader.results
    live(run_dir, None, raw)
    assert reader.poll() is False and reader.poll() is False and reader.results == before   # 2: a file is stable
    (run_dir / SPEC.file).unlink()                                         # gone: the last reading stays too
    assert reader.poll() is False and reader.results == before


def test_an_undeclared_key_is_ignored_and_told_once_per_run(run_dir: Path) -> None:
    (run_dir / "a.png").write_bytes(b"x")
    (run_dir / "c.laz").write_bytes(b"x")
    live(run_dir, {"figure": ["a.png"], "notes": ["a.png"], "scan": ["c.laz"], "scan3": ["c.laz"]})
    reader = LiveOutputsReader(run_dir, SPEC, OUTPUTS)
    reader.poll()
    reader.poll()
    assert set(keys(reader)) == {"figure", "scan3"}                        # indexed: by its <key><n> form only
    assert reader.take_ignored() == ["notes", "scan"]
    reader.poll()
    assert reader.take_ignored() == []                                     # never told again for this run


def test_a_path_counts_only_inside_the_run_folder_as_a_regular_file(run_dir: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"x")
    (run_dir / "sub").mkdir()
    (run_dir / "sub" / "ok.png").write_bytes(b"x")
    live(run_dir, {"figure": [str(outside), "../outside.png", "sub/../../outside.png", "sub", 12, None, "",
                              "missing.png", "sub/ok.png"]})
    reader = LiveOutputsReader(run_dir, SPEC, OUTPUTS)
    reader.poll()
    reader.poll()
    assert keys(reader) == {"figure": [("sub/ok.png", True)]}
    live(run_dir, {"figure": {"a": "sub/ok.png"}, "table": 3})             # values that hold no path
    reader.poll()
    assert keys(reader) == {}


def test_a_result_with_no_stable_file_is_not_listed(run_dir: Path) -> None:
    (run_dir / "a.png").write_bytes(b"x")
    live(run_dir, {"figure": ["a.png"]})
    reader = LiveOutputsReader(run_dir, SPEC, OUTPUTS)
    reader.poll()
    assert reader.results == ()
    (run_dir / "a.png").write_bytes(b"xx")                                 # still changing at each reading
    reader.poll()
    assert reader.results == ()


def test_the_last_reading_of_an_ended_job_takes_every_file_as_it_is(run_dir: Path) -> None:
    (run_dir / "a.png").write_bytes(b"x")
    live(run_dir, {"figure": ["a.png"]})
    reader = LiveOutputsReader(run_dir, SPEC, OUTPUTS)
    assert reader.poll(final=True) is True
    assert keys(reader) == {"figure": [("a.png", True)]}


def test_the_reader_writes_nothing(run_dir: Path) -> None:
    (run_dir / "a.png").write_bytes(b"x")
    live(run_dir, {"figure": ["a.png"], "other": ["a.png"]})
    before = sorted((p.name, p.stat().st_mtime_ns) for p in run_dir.iterdir())
    reader = LiveOutputsReader(run_dir, SPEC, OUTPUTS)
    for _ in range(3):
        reader.poll()
    reader.poll(final=True)
    assert sorted((p.name, p.stat().st_mtime_ns) for p in run_dir.iterdir()) == before


# --------------------------------------------------------------------------- #
# Runs that did not finish
# --------------------------------------------------------------------------- #


def a_run(workspace: Path, name: str, *, engine="livey", action="go", files=("a.png",), mapping=None,
          exit_code=None, cancelled=False, done=False) -> Path:
    folder = workspace / "runs" / name
    folder.mkdir(parents=True)
    write_run_manifest(folder, engine=engine, engine_version="1.0.0", action=action, params={"k": 3},
                       started="2026-11-27T0{0}:00:00Z".format(len(name) % 10))
    for item in files:
        (folder / item).write_bytes(b"x")
    (folder / "outputs.live.json").write_text(json.dumps(mapping if mapping is not None else {"figure": list(files)}),
                                              encoding="utf-8")
    if exit_code is not None or cancelled or done:
        finish_run(folder, 0 if done else (exit_code if exit_code is not None else -2), cancelled=cancelled)
    return folder


def test_the_status_word_comes_from_the_run_record() -> None:
    assert run_status_word(cancelled=True, exit_code=0) == "cancelled"
    assert run_status_word(cancelled=False, exit_code=1) == "failed"
    assert run_status_word(cancelled=False, exit_code=-2) == "failed"
    assert run_status_word(cancelled=False, exit_code=None) == "interrupted"


def test_runs_that_did_not_finish_are_found_with_their_word(tmp_path: Path) -> None:
    engine = engine_with(tmp_path)
    workspace = tmp_path / "ws"
    a_run(workspace, "r1_failed", exit_code=1)
    a_run(workspace, "r2_cancelled", cancelled=True)
    a_run(workspace, "r3_interrupted")
    a_run(workspace, "r4_done", done=True)                                 # finished: never incomplete
    a_run(workspace, "r5_running")                                         # the running job: listed live instead
    a_run(workspace, "r6_plain", action="plain", exit_code=1)              # its action declares no block
    a_run(workspace, "r7_gone", engine="removed", exit_code=1)             # its engine is not installed
    a_run(workspace, "r8_nofile", files=(), mapping={"figure": ["a.png"]}, exit_code=1)   # nothing exists
    a_run(workspace, "r9_undeclared", mapping={"notes": ["a.png"]}, exit_code=1)
    found = incomplete_runs(workspace, [engine], running=workspace / "runs" / "r5_running")
    assert {run.run_name: run.ending for run in found} == {
        "r1_failed": "failed", "r2_cancelled": "cancelled", "r3_interrupted": "interrupted"}
    run = next(item for item in found if item.run_name == "r1_failed")
    assert run.status == "incomplete" and (run.engine, run.action, run.params) == ("livey", "go", {"k": 3})
    assert [(r.key, [f.name for f in r.files]) for r in run.results] == [("figure", ["a.png"])]
    artifact = run.artifact(run.results[0])
    assert artifact.artifact_id == "r1_failed__figure" and artifact.files == ("a.png",)
    assert artifact.provenance_path is None                                # never registered
    assert scan_project(workspace) == []                                   # the registered results: none


def test_the_scan_takes_the_manifest_as_it_is_now(tmp_path: Path) -> None:
    workspace = tmp_path / "ws"
    a_run(workspace, "r1_failed", exit_code=1)
    assert incomplete_runs(workspace, [engine_with(tmp_path, "", name="livey")]) == []   # block removed since
    assert incomplete_runs(workspace, []) == []


def test_the_scan_writes_nothing(tmp_path: Path) -> None:
    engine = engine_with(tmp_path)
    workspace = tmp_path / "ws"
    folder = a_run(workspace, "r1_failed", exit_code=1)
    before = sorted((p.name, p.stat().st_mtime_ns) for p in folder.iterdir())
    assert incomplete_runs(workspace, [engine])
    assert sorted((p.name, p.stat().st_mtime_ns) for p in folder.iterdir()) == before


# --------------------------------------------------------------------------- #
# The demo engine's writer (review: the studio's read makes a replace fail)
# --------------------------------------------------------------------------- #


def test_the_demo_live_write_retries_while_the_studio_reads_the_file(tmp_path: Path, monkeypatch) -> None:
    """On Windows the studio's read of the live file makes os.replace fail
    for a moment (no FILE_SHARE_DELETE): the demo retries instead of failing
    the run."""
    spec = importlib.util.spec_from_file_location(
        "demo_engine_l1", Path(__file__).resolve().parents[1] / "engines" / "_demo" / "demo_engine.py")
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)
    real_replace = os.replace
    calls: list = []

    def busy(source, target):
        calls.append(Path(target).name)
        if len(calls) < 3:
            raise PermissionError(13, "Access is denied: the studio is reading it")
        real_replace(source, target)

    monkeypatch.setattr(demo.os, "replace", busy)
    demo.write_live(tmp_path, {"figure": ["figure.png"]})
    assert calls == ["outputs.live.json"] * 3
    assert json.loads((tmp_path / "outputs.live.json").read_text(encoding="utf-8")) == {"figure": ["figure.png"]}
    assert not (tmp_path / "outputs.live.json.tmp").exists()
