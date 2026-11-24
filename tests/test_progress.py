"""Amendment A8 (2026-11-24): the manifest's progress block and the reader of
the file the engine writes. Pure Python - temp files and set modification
times, no sleeping loops."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from conftest import write_manifest
from lithocloud.core import (
    PROGRESS_SLOTS,
    ManifestError,
    ProgressReader,
    ProgressSnapshot,
    ProgressSpec,
    discover_engines,
    find_progress_file,
    load_manifest,
    read_snapshot,
)
from lithocloud.core.progress import MAX_PROGRESS_BYTES, ProgressError

FULL_BLOCK = """\
    progress:
      file: "*/progress.json"
      schema: progress-1
      poll_ms: 500
      fields:
        state: state
        stage: stage
        step: task
        sub: method
        fraction: fraction
        done: done
        total: total
        detail: detail
        elapsed_s: elapsed_s
        updated: updated
      terminal: [finished, failed]
      stages: [ingest, facets, edges]
"""


def manifest_with(block: str) -> str:
    return (
        'id: d\nname: N\nversion: "1.0"\n'
        "actions:\n"
        "  - id: a\n"
        "    label: A\n" + block +
        "  - id: b\n"
        "    label: B\n"
        "run: {command: x}\n"
    )


def load(tmp_path: Path, block: str):
    return load_manifest(write_manifest(tmp_path / "e", manifest_with(block)))


def refused(tmp_path: Path, block: str) -> str:
    with pytest.raises(ManifestError) as caught:
        load(tmp_path, block)
    return str(caught.value)


SPEC = ProgressSpec.from_dict({
    "file": "*/progress.json",
    "schema": "progress-1",
    "fields": {slot: slot if slot != "step" else "task" for slot in PROGRESS_SLOTS if slot != "sub"}
    | {"sub": "method"},
    "terminal": ["finished", "failed"],
    "stages": ["ingest", "facets", "edges"],
})


def write_progress(run_dir: Path, data, *, name: str = "native/progress.json", mtime: float | None = None) -> Path:
    path = run_dir / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def record(**values):
    base = {"schema": "progress-1", "state": "running"}
    base.update(values)
    return base


# --------------------------------------------------------------------------- #
# The block in engine.yaml
# --------------------------------------------------------------------------- #


def test_a_full_block_is_read(tmp_path: Path) -> None:
    action = load(tmp_path, FULL_BLOCK).action("a")
    spec = action.progress
    assert spec.file == "*/progress.json" and spec.schema == "progress-1" and spec.poll_ms == 500
    assert spec.key("step") == "task" and spec.key("sub") == "method"
    assert [slot for slot, _key in spec.fields] == list(PROGRESS_SLOTS)
    assert spec.terminal == ("finished", "failed")
    assert spec.stages == ("ingest", "facets", "edges")
    assert ProgressSpec.from_dict(spec.to_dict()) == spec


def test_without_a_block_an_action_has_no_progress(tmp_path: Path) -> None:
    engine = load(tmp_path, FULL_BLOCK)
    assert engine.action("b").progress is None


def test_the_minimal_block_takes_the_defaults(tmp_path: Path) -> None:
    spec = load(tmp_path, "    progress: {file: p.json, schema: s, fields: {state: st}, terminal: []}\n").action("a").progress
    assert (spec.poll_ms, spec.stages, spec.terminal, spec.fields) == (1000, None, (), (("state", "st"),))
    assert spec.key("fraction") is None


def test_every_engine_in_the_repo_still_loads(repo_root: Path) -> None:
    engines, problems = discover_engines(repo_root, include_private=True)
    assert problems == []


@pytest.mark.parametrize("block, expected", [
    ("    progress: [a]\n", "is not of type 'object'"),
    ("    progress: {schema: s, fields: {state: st}, terminal: []}\n", "missing 'file'"),
    ("    progress: {file: p.json, fields: {state: st}, terminal: []}\n", "missing 'schema'"),
    ("    progress: {file: p.json, schema: s, terminal: []}\n", "missing 'fields'"),
    ("    progress: {file: p.json, schema: s, fields: {state: st}}\n", "missing 'terminal'"),
    ("    progress: {file: p.json, schema: s, fields: {state: st}, terminal: [], colour: red}\n",
     "unknown key(s) colour"),
    ("    progress: {file: '', schema: s, fields: {state: st}, terminal: []}\n", "'file' must be a non-empty glob"),
    ("    progress: {file: /abs/p.json, schema: s, fields: {state: st}, terminal: []}\n",
     "must be relative to the run folder"),
    ("    progress: {file: 'C:/p.json', schema: s, fields: {state: st}, terminal: []}\n",
     "must be relative to the run folder"),
    ("    progress: {file: '../p.json', schema: s, fields: {state: st}, terminal: []}\n",
     "must be relative to the run folder"),
    ("    progress: {file: p.json, schema: '', fields: {state: st}, terminal: []}\n", "'schema' must be"),
    ("    progress: {file: p.json, schema: true, fields: {state: st}, terminal: []}\n", "'schema' must be"),
    ("    progress: {file: p.json, schema: s, poll_ms: 100, fields: {state: st}, terminal: []}\n",
     "'poll_ms' must be a whole number from 250 to 5000, got 100"),
    ("    progress: {file: p.json, schema: s, poll_ms: 6000, fields: {state: st}, terminal: []}\n",
     "got 6000"),
    ("    progress: {file: p.json, schema: s, poll_ms: 1.5, fields: {state: st}, terminal: []}\n",
     "'poll_ms' must be a whole number"),
    ("    progress: {file: p.json, schema: s, fields: {}, terminal: []}\n", "'fields' must map"),
    ("    progress: {file: p.json, schema: s, fields: {stage: st}, terminal: []}\n",
     "must map the slot 'state'"),
    ("    progress: {file: p.json, schema: s, fields: {state: st, eta: x}, terminal: []}\n",
     "unknown display slot 'eta'"),
    ("    progress: {file: p.json, schema: s, fields: {state: ''}, terminal: []}\n",
     "slot 'state' must name a key"),
    ("    progress: {file: p.json, schema: s, fields: {state: st}, terminal: done}\n",
     "'terminal' must be a list"),
    ("    progress: {file: p.json, schema: s, fields: {state: st}, terminal: [a, a]}\n",
     "'terminal' lists a value twice"),
    ("    progress: {file: p.json, schema: s, fields: {state: st}, terminal: [], stages: []}\n",
     "'stages' must not be empty"),
    ("    progress: {file: p.json, schema: s, fields: {state: st}, terminal: [], stages: [x, '']}\n",
     "'stages' must hold non-empty texts"),
])
def test_a_bad_block_is_refused_naming_the_action(tmp_path: Path, block: str, expected: str) -> None:
    message = refused(tmp_path, block)
    assert expected in message
    if "not of type" not in expected:
        assert "action 'a': progress: " in message


def test_a_whole_number_schema_is_accepted(tmp_path: Path) -> None:
    spec = load(tmp_path, "    progress: {file: p.json, schema: 2, fields: {state: st}, terminal: []}\n").action("a").progress
    assert spec.schema == 2


# --------------------------------------------------------------------------- #
# Finding and reading the file
# --------------------------------------------------------------------------- #


def test_no_file_means_no_reading(tmp_path: Path) -> None:
    reader = ProgressReader(tmp_path, SPEC)
    assert reader.poll() is None and not reader.finished


def test_a_good_file_maps_every_slot(tmp_path: Path) -> None:
    write_progress(tmp_path, record(
        stage="facets", task="joint sets", method="watson", fraction=0.25, done=10, total=40,
        detail="start 10 of 40", elapsed_s=62.5, updated="2026-11-24T10:00:00-05:00", pid=1234,
    ))
    snapshot = ProgressReader(tmp_path, SPEC).poll()
    assert dict(snapshot.values) == {
        "state": "running", "stage": "facets", "step": "joint sets", "sub": "watson",
        "fraction": 0.25, "done": 10, "total": 40, "detail": "start 10 of 40",
        "elapsed_s": 62.5, "updated": "2026-11-24T10:00:00-05:00",
    }
    assert snapshot.fraction() == 0.25
    assert snapshot.counts() == (10, 40)
    assert snapshot.stage_position(SPEC) == (2, 3)
    assert not snapshot.is_terminal(SPEC)


def test_absent_keys_read_as_none(tmp_path: Path) -> None:
    write_progress(tmp_path, record())
    snapshot = ProgressReader(tmp_path, SPEC).poll()
    assert snapshot.state == "running"
    assert snapshot.get("stage") is None and snapshot.fraction() is None and snapshot.counts() is None
    assert snapshot.stage_position(SPEC) is None


@pytest.mark.parametrize("fraction", [None, "half", True, -0.1, 1.5, float("nan")])
def test_a_fraction_that_is_not_0_to_1_gives_a_busy_bar(fraction) -> None:
    assert ProgressSnapshot(values={"state": "running", "fraction": fraction}).fraction() is None


def test_a_stage_outside_the_list_has_no_position() -> None:
    snapshot = ProgressSnapshot(values={"state": "running", "stage": "S-1"})
    assert snapshot.stage_position(SPEC) is None


@pytest.mark.parametrize("content", [
    '{"schema": "progress-1", "state": "run',      # partial: cut mid-write
    "not json at all",
    "[1, 2, 3]",
    json.dumps({"schema": "progress-2", "state": "running"}),   # another schema
    json.dumps({"state": "running"}),                          # no schema
    json.dumps({"schema": "progress-1", "state": None}),       # no state
    json.dumps({"schema": "progress-1"}),
])
def test_a_bad_file_keeps_the_last_good_reading(tmp_path: Path, content: str) -> None:
    path = write_progress(tmp_path, record(stage="ingest"), mtime=1_000.0)
    reader = ProgressReader(tmp_path, SPEC)
    good = reader.poll()
    assert good.get("stage") == "ingest"
    write_progress(tmp_path, content, mtime=1_001.0)
    assert reader.poll() is good
    assert read_snapshot(path, SPEC) is None


def test_a_wrong_schema_file_alone_shows_nothing(tmp_path: Path) -> None:
    write_progress(tmp_path, {"schema": "other", "state": "running"})
    assert ProgressReader(tmp_path, SPEC).poll() is None


def test_a_vanished_file_keeps_the_last_good_reading(tmp_path: Path) -> None:
    path = write_progress(tmp_path, record(stage="edges"))
    reader = ProgressReader(tmp_path, SPEC)
    good = reader.poll()
    path.unlink()
    assert reader.poll() is good


def test_a_file_too_large_is_not_read(tmp_path: Path) -> None:
    path = write_progress(tmp_path, record(detail="x" * (MAX_PROGRESS_BYTES + 10)))
    assert read_snapshot(path, SPEC) is None


def test_a_changing_file_is_followed(tmp_path: Path) -> None:
    reader = ProgressReader(tmp_path, SPEC)
    write_progress(tmp_path, record(stage="ingest", fraction=0.1), mtime=1_000.0)
    assert reader.poll().get("stage") == "ingest"
    write_progress(tmp_path, record(stage="facets", fraction=None, detail="start 3 of max 50"), mtime=1_002.0)
    snapshot = reader.poll()
    assert (snapshot.get("stage"), snapshot.fraction(), snapshot.get("detail")) == ("facets", None, "start 3 of max 50")
    write_progress(tmp_path, record(state="finished", stage="edges"), mtime=1_004.0)
    assert reader.poll().state == "finished"
    assert reader.finished


def test_a_terminal_state_finishes_the_reader(tmp_path: Path) -> None:
    write_progress(tmp_path, record(state="failed"))
    reader = ProgressReader(tmp_path, SPEC)
    reader.poll()
    assert reader.finished


def test_the_newest_matching_file_wins(tmp_path: Path) -> None:
    old = write_progress(tmp_path, record(stage="ingest"), name="first/progress.json", mtime=1_000.0)
    new = write_progress(tmp_path, record(stage="edges"), name="second/progress.json", mtime=2_000.0)
    write_progress(tmp_path, record(stage="facets"), name="progress.json", mtime=3_000.0)  # not '*/...'
    assert find_progress_file(tmp_path, "*/progress.json") == new
    assert ProgressReader(tmp_path, SPEC).poll().get("stage") == "edges"
    os.utime(old, (4_000.0, 4_000.0))
    assert find_progress_file(tmp_path, "*/progress.json") == old


def test_a_double_star_glob_searches_every_level(tmp_path: Path) -> None:
    deep = write_progress(tmp_path, record(), name="a/b/c/progress.json")
    assert find_progress_file(tmp_path, "**/progress.json") == deep


def test_a_folder_named_like_the_file_is_ignored(tmp_path: Path) -> None:
    (tmp_path / "x" / "progress.json").mkdir(parents=True)
    assert find_progress_file(tmp_path, "*/progress.json") is None


def test_a_missing_run_folder_reads_nothing(tmp_path: Path) -> None:
    assert ProgressReader(tmp_path / "gone", SPEC).poll() is None


def test_a_bool_is_never_a_schema_number(tmp_path: Path) -> None:
    spec = ProgressSpec.from_dict({"file": "p.json", "schema": 1, "fields": {"state": "s"}, "terminal": []})
    path = tmp_path / "p.json"
    path.write_text(json.dumps({"schema": True, "s": "running"}), encoding="utf-8")
    assert read_snapshot(path, spec) is None
    path.write_text(json.dumps({"schema": 1, "s": "running"}), encoding="utf-8")
    assert read_snapshot(path, spec).state == "running"


@pytest.mark.parametrize("pattern", [".", "**", "sub/", "**/", "native\\\\"])
def test_a_glob_that_names_a_folder_is_refused(pattern: str) -> None:
    """Review PROGRESS-4: such a glob never names a file ('.' even raised)."""
    with pytest.raises(ProgressError, match="must end in a file name"):
        ProgressSpec.from_dict({"file": pattern, "schema": "s", "fields": {"state": "s"}, "terminal": []})


@pytest.mark.parametrize("pattern", ["**.json", "a**/s.json", "x/***/s.json", "run**\\s.json"])
def test_a_double_star_inside_a_name_is_refused(pattern: str) -> None:
    """Review REG-2: Path.glob raises on it at every poll, and the error was
    swallowed - the file was never found."""
    with pytest.raises(ProgressError, match="'\\*\\*' must stand alone between slashes"):
        ProgressSpec.from_dict({"file": pattern, "schema": "s", "fields": {"state": "s"}, "terminal": []})


@pytest.mark.parametrize("pattern", ["**/s.json", "a/**/s.json", "*/s*.json", "s.json"])
def test_a_double_star_as_a_whole_level_is_allowed(pattern: str) -> None:
    spec = ProgressSpec.from_dict({"file": pattern, "schema": "s", "fields": {"state": "s"}, "terminal": []})
    assert spec.file == pattern


@pytest.mark.parametrize("extra, shown", [("1: x", "1"), ("yes: y", "True")])
def test_a_key_that_is_not_text_is_a_clear_error(tmp_path: Path, extra: str, shown: str) -> None:
    """Review PROGRESS-5: YAML reads 1: or yes: as a number / a bool."""
    message = refused(tmp_path, "    progress: {file: p.json, schema: s, fields: {state: st}, terminal: [], " + extra + "}\n")
    assert "action 'a': progress: unknown key(s) " + shown + " (allowed:" in message


def test_an_unreadable_file_keeps_the_last_reading(tmp_path: Path, monkeypatch) -> None:
    """Brief item 2 (review TESTS-4): an OSError while reading never raises."""
    from lithocloud.core import progress

    write_progress(tmp_path, record(stage="ingest"))
    reader = ProgressReader(tmp_path, SPEC)
    good = reader.poll()

    def locked(*_args, **_kwargs):
        raise PermissionError(13, "being used by another process")

    monkeypatch.setattr(progress, "open", locked, raising=False)
    assert reader.poll() is good


def test_the_size_limit_itself_refuses_a_large_file(tmp_path: Path) -> None:
    """Valid JSON followed by padding: only the size check refuses it."""
    path = tmp_path / "p.json"
    path.write_text(json.dumps(record()) + " " * (MAX_PROGRESS_BYTES + 10), encoding="utf-8")
    assert read_snapshot(path, SPEC) is None
    path.write_text(json.dumps(record()) + " " * 100, encoding="utf-8")
    assert read_snapshot(path, SPEC).state == "running"


def test_too_deep_a_file_is_unreadable_and_never_raises(tmp_path: Path) -> None:
    write_progress(tmp_path, '{"schema": "progress-1", "state": "running", "detail": '
                             + "[" * 2000 + "]" * 2000 + "}")
    assert ProgressReader(tmp_path, SPEC).poll() is None


def test_infinity_and_nan_are_read_without_raising(tmp_path: Path) -> None:
    """Review REG-6: the values themselves are reached (the old test stopped
    at the nesting)."""
    write_progress(tmp_path, '{"schema": "progress-1", "state": "running", "elapsed_s": Infinity, '
                             '"fraction": NaN, "done": -Infinity, "total": 4}')
    snapshot = ProgressReader(tmp_path, SPEC).poll()
    assert snapshot is not None and snapshot.state == "running"
    assert snapshot.fraction() is None                                    # busy bar
    assert snapshot.counts() == (float("-inf"), 4)                        # shown as written
    assert snapshot.get("elapsed_s") == float("inf")


@pytest.mark.parametrize("value", [10 ** 400, -(10 ** 400), 2, -1, 1.5, float("inf"), float("nan")])
def test_a_fraction_outside_0_to_1_is_busy_however_large(value) -> None:
    """Review REG-1: a whole number too large for a float raised OverflowError."""
    assert ProgressSnapshot({"state": "running", "fraction": value}).fraction() is None


@pytest.mark.parametrize("value, expected", [(0, 0.0), (1, 1.0), (0.25, 0.25)])
def test_a_fraction_from_0_to_1_is_used(value, expected: float) -> None:
    fraction = ProgressSnapshot({"state": "running", "fraction": value}).fraction()
    assert fraction == expected and isinstance(fraction, float)


def test_from_dict_refuses_a_non_mapping() -> None:
    with pytest.raises(ProgressError, match="must be a mapping"):
        ProgressSpec.from_dict("p.json")
