"""form_state.json: the per-project record of what each action's form showed
(amendment A5, architecture section 18). Core only - no Qt, no registry."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lithocloud.core import ParamSpec
from lithocloud.core import _util as core_util
from lithocloud.core.form_state import (
    FORM_STATE_SCHEMA,
    ActionState,
    FormStateError,
    FormStateStore,
    action_key,
    artifact_entry,
    entry_target,
    file_entry,
    form_state_path,
    restore_preset,
    restore_values,
    usable_input_entries,
)

#: one field of every type the shell knows (core.params.FIELD_TYPES)
EVERY_TYPE = {
    "version": 2,
    "fields": [
        {"key": "voxel", "label": "Voxel", "type": "float", "default": 0.05, "min": 0.0, "max": 1.0},
        {"key": "iters", "label": "Iterations", "type": "int", "default": 5, "min": 1, "max": 50},
        {"key": "tag", "label": "Tag", "type": "str", "default": ""},
        {"key": "robust", "label": "Robust", "type": "bool", "default": False},
        {"key": "mode", "label": "Mode", "type": "choice", "default": "fast", "choices": ["fast", "careful"]},
        {"key": "edges", "label": "Edges", "type": "edge_list", "default": []},
        {"key": "points", "label": "Points", "type": "xyz_list", "default": []},
        {"key": "ties", "label": "Ties", "type": "indexed_xyz_list", "default": []},
        {"key": "sets", "label": "Sets", "type": "record_list", "default": [], "columns": [
            {"key": "id", "label": "Set", "type": "int", "min": 0, "optional": True},
            {"key": "dip", "label": "Dip", "type": "float", "min": 0, "max": 90}]},
        {"key": "point", "label": "Point", "type": "number_tuple", "default": None, "count": 3,
         "labels": ["E", "N", "Z"]},
    ],
}
#: a non-default value for each of them, as a form would hold it
EDITED = {
    "voxel": 0.25,
    "iters": 12,
    "tag": "north wall / Élévation 3",
    "robust": True,
    "mode": "careful",
    "edges": [[0, 1], [1, 2]],
    "points": [[1.0, 2.0, 3.0], [607760.5, 5047840.25, -10.0]],
    "ties": [[2, 0.5, 0.25, 0.125], [0, 1.0, 1.0, 1.0]],
    "sets": [{"id": 2, "dip": 62.0}, {"dip": 10.5}],
    "point": [607760.5, 5047840.25, -10.0],
}


def every_type_spec() -> ParamSpec:
    return ParamSpec.from_dict(EVERY_TYPE)


def state(**overrides) -> ActionState:
    base = {"preset": "fast", "preset_modified": True, "values": dict(EDITED),
            "inputs": {"cloud": artifact_entry("20261121_ricp_run__aligned")}}
    return ActionState(**{**base, **overrides})


# -- the file ------------------------------------------------------------------ #

def test_the_file_lives_in_the_workspace(tmp_path: Path) -> None:
    assert form_state_path(tmp_path) == tmp_path / ".lithocloud" / "form_state.json"
    assert action_key("geohazard", "run") == "geohazard/run"


def test_a_project_without_the_file_starts_empty_and_nothing_is_created(tmp_path: Path) -> None:
    store = FormStateStore(tmp_path)
    assert store.keys() == () and store.problem is None and store.writable
    assert store.get("demo/run") is None
    assert not (tmp_path / ".lithocloud").exists()             # reading never creates anything


def test_save_writes_the_documented_schema(tmp_path: Path) -> None:
    store = FormStateStore(tmp_path)
    store.put("demo/run", state())
    path = store.save()
    assert path == form_state_path(tmp_path)
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "schema": 1,
        "actions": {"demo/run": {
            "preset": "fast",
            "preset_modified": True,
            "values": EDITED,
            "inputs": {"cloud": {"artifact": "20261121_ricp_run__aligned"}},
        }},
    }
    assert FORM_STATE_SCHEMA == 1
    assert sorted(p.name for p in path.parent.iterdir()) == ["form_state.json"]   # no temp file left


def test_every_field_type_and_every_input_form_round_trips_through_the_file(tmp_path: Path) -> None:
    browsed = tmp_path / "raw" / "scan 1 (north).las"
    browsed.parent.mkdir()
    browsed.write_bytes(b"")
    inputs = {
        "cloud": file_entry(browsed),                                  # a browsed file
        "previous": artifact_entry("a__stats"),                        # an artifact
        "many": [artifact_entry("s2"), file_entry(browsed), artifact_entry("s1")],   # ordered, mixed
    }
    store = FormStateStore(tmp_path)
    store.put("demo/run", state(inputs=inputs))
    store.put("demo/plain", ActionState(values={"voxel": 0.5}))        # no presets, no inputs
    store.save()

    again = FormStateStore(tmp_path)
    assert again.problem is None
    assert again.get("demo/run") == state(inputs=inputs)
    assert again.get("demo/plain") == ActionState(preset=None, preset_modified=False,
                                                  values={"voxel": 0.5}, inputs={})
    values, dropped = restore_values(every_type_spec(), again.get("demo/run").values)
    assert (values, dropped) == (EDITED, 0)                            # every type, value for value
    assert usable_input_entries(again.get("demo/run").inputs["many"]) == (inputs["many"], 0)   # order kept


def test_a_failed_write_keeps_the_old_file(tmp_path: Path, monkeypatch) -> None:
    store = FormStateStore(tmp_path)
    store.put("demo/run", state())
    path = store.save()
    before = path.read_bytes()

    def no_replace(src, dst):
        raise PermissionError("the file is open elsewhere")

    monkeypatch.setattr(core_util.os, "replace", no_replace)
    store.put("demo/run", state(preset="careful"))
    with pytest.raises(FormStateError, match="cannot write .*form_state.json"):
        store.save()
    assert path.read_bytes() == before                                  # atomic: untouched
    assert sorted(p.name for p in path.parent.iterdir()) == ["form_state.json"]


def test_a_memory_only_store_never_writes(tmp_path: Path) -> None:
    store = FormStateStore(None)
    store.put("demo/run", state())
    assert store.get("demo/run") == state()
    assert store.path is None and not store.writable and store.save() is None


# -- separation ----------------------------------------------------------------- #

def test_two_actions_and_two_projects_do_not_share_state(tmp_path: Path) -> None:
    site_a, site_b = tmp_path / "Francon", tmp_path / "Camillien-Houde"
    a = FormStateStore(site_a)
    a.put("geohazard/run", state(preset="audited"))
    a.put("geohazard/redo_stage", state(preset="legacy_aug2026", preset_modified=False))
    a.save()
    b = FormStateStore(site_b)
    b.put("geohazard/run", state(preset="legacy_aug2026"))
    b.save()

    a, b = FormStateStore(site_a), FormStateStore(site_b)
    assert a.get("geohazard/run").preset == "audited"
    assert a.get("geohazard/redo_stage").preset == "legacy_aug2026"
    assert b.get("geohazard/run").preset == "legacy_aug2026"
    assert b.get("geohazard/redo_stage") is None
    assert form_state_path(site_a) != form_state_path(site_b)


def test_states_of_actions_not_shown_in_this_session_are_kept(tmp_path: Path) -> None:
    first = FormStateStore(tmp_path)
    first.put("ricp/align", state())
    first.put("demo/run", state(preset="fast"))
    first.save()

    second = FormStateStore(tmp_path)                 # ricp is not installed today: never read, never put
    second.put("demo/run", state(preset="careful"))
    second.save()

    third = FormStateStore(tmp_path)
    assert third.get("ricp/align") == state()
    assert third.get("demo/run").preset == "careful"
    third.forget("ricp/align")
    assert "ricp/align" not in third and "demo/run" in third


# -- a file that cannot be used is ignored, never fatal -------------------------- #

@pytest.mark.parametrize(("text", "why"), [
    ("{not json", "unreadable"),
    ("[1, 2, 3]", "not a JSON object"),
    ('{"schema": 0, "actions": {}}', "schema 0 is not 1"),
    ('{"schema": "1", "actions": {}}', "schema '1' is not 1"),
    ('{"actions": {}}', "schema None is not 1"),
    ('{"schema": 1, "actions": []}', "'actions' is not an object"),
])
def test_a_corrupt_file_is_ignored_reported_and_replaced_by_the_next_save(
        tmp_path: Path, text: str, why: str) -> None:
    path = form_state_path(tmp_path)
    path.parent.mkdir()
    path.write_text(text, encoding="utf-8")

    store = FormStateStore(tmp_path)
    assert store.keys() == ()
    assert why in store.problem and str(path) in store.problem and "ignored" in store.problem
    store.put("demo/run", state())
    assert store.save() == path
    assert FormStateStore(tmp_path).get("demo/run") == state()


def test_a_file_that_is_not_utf8_is_ignored(tmp_path: Path) -> None:
    path = form_state_path(tmp_path)
    path.parent.mkdir()
    path.write_bytes(b"\xff\xfe\x00 not text")
    store = FormStateStore(tmp_path)
    assert store.keys() == () and "unreadable" in store.problem


def test_a_file_of_a_newer_schema_is_ignored_and_left_as_it_is(tmp_path: Path) -> None:
    path = form_state_path(tmp_path)
    path.parent.mkdir()
    newer = '{"schema": 2, "actions": {"demo/run": {"layout": "something newer"}}}'
    path.write_text(newer, encoding="utf-8")

    store = FormStateStore(tmp_path)
    assert store.keys() == () and "schema 2 is not 1" in store.problem
    assert "not saved in this session" in store.problem
    store.put("demo/run", state())                    # remembered in memory for this session
    assert store.get("demo/run") == state()
    assert not store.writable and store.save() is None
    assert path.read_text(encoding="utf-8") == newer   # a newer LithoCloud's file is never overwritten


def test_a_malformed_action_entry_is_skipped_and_the_others_are_read(tmp_path: Path) -> None:
    path = form_state_path(tmp_path)
    path.parent.mkdir()
    path.write_text(json.dumps({"schema": 1, "actions": {
        "demo/run": state().to_dict(), "demo/broken": "not an object", "demo/other": ["x"]}}),
        encoding="utf-8")
    store = FormStateStore(tmp_path)
    assert store.keys() == ("demo/run",) and store.get("demo/run") == state()
    assert "2 malformed action entries ignored" in store.problem


@pytest.mark.parametrize(("data", "expected"), [
    ("text", ActionState()),
    ({}, ActionState()),
    ({"preset": 3, "preset_modified": "yes", "values": [], "inputs": "x"}, ActionState()),
    ({"preset": "", "preset_modified": 1}, ActionState()),
    ({"preset": "fast", "preset_modified": True, "values": {"a": 1}, "inputs": {"s": {"artifact": "x"}}},
     ActionState("fast", True, {"a": 1}, {"s": {"artifact": "x"}})),
])
def test_an_action_state_of_the_wrong_shape_reads_as_empty(data, expected: ActionState) -> None:
    assert ActionState.from_dict(data) == expected


# -- tolerant restore: values ------------------------------------------------------ #

def test_an_unknown_field_key_is_ignored_and_counted() -> None:
    values, dropped = restore_values(every_type_spec(), {**EDITED, "removed_field": 7, "another": "x"})
    assert values == EDITED and dropped == 2
    assert "removed_field" not in values


@pytest.mark.parametrize(("key", "bad"), [
    ("voxel", 5.0),                      # above the field's max
    ("voxel", "0.2"),                    # not a number
    ("iters", 0),                        # below the min
    ("iters", 2.5),                      # not whole
    ("robust", "true"),                  # not a bool
    ("mode", "turbo"),                   # not one of the choices
    ("edges", [[0, -1]]),                # a negative scan index
    ("points", [[1.0, 2.0]]),            # not three numbers
    ("ties", [[0, 1.0, 1.0, 1.0], [0, 2.0, 2.0, 2.0]]),   # one index twice
])
def test_a_value_that_no_longer_passes_its_check_falls_back_to_the_default(key: str, bad) -> None:
    spec = every_type_spec()
    values, dropped = restore_values(spec, {**EDITED, key: bad})
    assert dropped == 1
    assert values[key] == spec.defaults()[key]                   # this field: its default
    assert {k: v for k, v in values.items() if k != key} == {k: v for k, v in EDITED.items() if k != key}


def test_the_base_is_what_the_form_shows_before_restoring() -> None:
    """Under a preset the base is the preset over the params defaults: a field
    the stored state does not have (new since) takes the preset's value, and so
    does one whose stored value no longer passes."""
    spec = every_type_spec()
    preset = {"voxel": 0.5, "iters": 20, "mode": "careful"}
    values, dropped = restore_values(spec, {"iters": 999, "tag": "kept"}, base=preset)
    assert dropped == 1
    assert values == {**spec.defaults(), "voxel": 0.5, "iters": 20, "mode": "careful", "tag": "kept"}
    assert restore_values(spec, {}) == (spec.defaults(), 0)
    assert restore_values(spec, "not a mapping") == (spec.defaults(), 0)


# -- tolerant restore: preset and inputs -------------------------------------------- #

def test_a_stored_preset_that_no_longer_exists_falls_back_to_the_default() -> None:
    names = ("audited", "legacy_aug2026")
    assert restore_preset(names, "audited", "legacy_aug2026") == ("legacy_aug2026", 0)
    assert restore_preset(names, "audited", "retired_preset") == ("audited", 1)
    assert restore_preset(names, "audited", None) == ("audited", 0)      # nothing stored: not a drop


def test_a_browsed_file_that_no_longer_exists_is_left_out(tmp_path: Path) -> None:
    here = tmp_path / "scan.las"
    here.write_bytes(b"")
    gone = tmp_path / "deleted.las"
    assert usable_input_entries(file_entry(here)) == ([{"file": str(here)}], 0)
    assert usable_input_entries(file_entry(gone)) == ([], 1)
    assert usable_input_entries(file_entry(tmp_path)) == ([], 1)          # a folder is not a file
    # an artifact entry is kept: whether it still exists is the project's question
    assert usable_input_entries(artifact_entry("any__id")) == ([{"artifact": "any__id"}], 0)
    mixed = [artifact_entry("s2"), file_entry(gone), file_entry(here), {"neither": "x"}, "text"]
    assert usable_input_entries(mixed) == ([{"artifact": "s2"}, {"file": str(here)}], 3)


@pytest.mark.parametrize("entry", [None, "x", {}, {"artifact": ""}, {"artifact": 3}, {"file": None},
                                   {"artifact": "a", "file": "b"}, {"path": "x"}, ["artifact", "a"]])
def test_a_malformed_entry_has_no_target(entry) -> None:
    assert entry_target(entry) is None
    assert entry_target({"artifact": "a__b"}) == ("artifact", "a__b")
    assert entry_target({"file": r"D:\clouds\x.las"}) == ("file", r"D:\clouds\x.las")


# -- review follow-ups (2026-11-21) -------------------------------------------- #

def test_a_slot_recorded_as_null_is_an_empty_slot_not_a_dropped_one() -> None:
    assert usable_input_entries(None) == ([], 0)
    assert usable_input_entries([]) == ([], 0)


def test_a_path_that_cannot_be_examined_counts_as_gone(tmp_path: Path, monkeypatch) -> None:
    here = tmp_path / "scan.las"
    here.write_bytes(b"")

    def denied(self):
        raise PermissionError(13, "Access is denied", str(self))

    monkeypatch.setattr(Path, "is_file", denied)
    assert usable_input_entries(file_entry(here)) == ([], 1)          # never raises
    assert usable_input_entries([artifact_entry("a"), file_entry(here)]) == ([{"artifact": "a"}], 1)


def test_two_studios_open_on_one_project_keep_each_others_records(tmp_path: Path) -> None:
    first = FormStateStore(tmp_path)
    first.put("geohazard/run", state(preset="audited"))
    first.put("ricp/align", state(preset="fast"))
    first.save()

    studio_a, studio_b = FormStateStore(tmp_path), FormStateStore(tmp_path)   # both open now
    studio_a.put("geohazard/run", state(preset="legacy_aug2026"))             # A: Run pressed
    studio_a.save()
    studio_b.put("demo/run", state(preset="quick"))                           # B: another action, later
    studio_b.save()

    after = FormStateStore(tmp_path)
    assert after.get("geohazard/run").preset == "legacy_aug2026"      # B's stale copy did not undo A
    assert after.get("demo/run").preset == "quick"
    assert after.get("ricp/align").preset == "fast"
    assert studio_b.get("geohazard/run").preset == "legacy_aug2026"   # and B now sees A's record

    studio_a.forget("ricp/align")
    studio_a.save()                                                    # a forget is written too,
    assert FormStateStore(tmp_path).keys() == ("geohazard/run", "demo/run")   # and keeps B's demo/run


def test_a_save_writes_only_what_changed_since_the_last_save(tmp_path: Path) -> None:
    mine = FormStateStore(tmp_path)
    mine.put("demo/run", state(preset="quick"))
    mine.save()
    other = FormStateStore(tmp_path)
    other.put("demo/run", state(preset="slow_crash"))                 # the other studio changes the same action
    other.save()
    mine.put("demo/ask", state(preset=None))                          # this studio saves something else
    mine.save()
    assert FormStateStore(tmp_path).get("demo/run").preset == "slow_crash"


def test_a_newer_schema_that_appears_after_opening_is_not_overwritten(tmp_path: Path) -> None:
    store = FormStateStore(tmp_path)
    store.put("demo/run", state())
    store.save()
    path = form_state_path(tmp_path)
    newer = '{"schema": 2, "actions": {}}'
    path.write_text(newer, encoding="utf-8")                          # a newer LithoCloud saved meanwhile
    store.put("demo/run", state(preset="careful"))
    assert store.save() is None and not store.writable
    assert path.read_text(encoding="utf-8") == newer


def test_a_file_corrupted_after_opening_is_replaced_by_what_the_store_holds(tmp_path: Path) -> None:
    store = FormStateStore(tmp_path)
    store.put("demo/run", state())
    store.put("demo/ask", state(preset=None))
    store.save()
    form_state_path(tmp_path).write_text("{half written", encoding="utf-8")
    store.put("demo/run", state(preset="careful"))
    store.save()
    after = FormStateStore(tmp_path)
    assert after.problem is None
    assert after.get("demo/run").preset == "careful" and after.get("demo/ask") == state(preset=None)


def test_putting_an_unchanged_state_does_not_overwrite_another_studios_record(tmp_path: Path) -> None:
    """Both studios show the same action. One edits and saves; the other only
    shows it and re-puts what it read at start-up when it closes."""
    first = FormStateStore(tmp_path)
    first.put("geohazard/run", state(preset="audited"))
    first.save()

    idle, busy = FormStateStore(tmp_path), FormStateStore(tmp_path)
    busy.put("geohazard/run", state(preset="legacy_aug2026"))     # Run pressed in the busy studio
    busy.save()
    idle.put("geohazard/run", state(preset="audited"))            # the idle studio closes: nothing changed
    idle.save()
    assert FormStateStore(tmp_path).get("geohazard/run").preset == "legacy_aug2026"

    idle.put("geohazard/run", state(preset="audited", preset_modified=False))   # a real change is written
    idle.save()
    assert FormStateStore(tmp_path).get("geohazard/run").preset_modified is False
