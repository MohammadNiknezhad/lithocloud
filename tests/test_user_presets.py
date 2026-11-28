"""Amendment A12 (session V13): the user presets file and its rules, one by
one - names, duplicates, engine names, the full snapshot, the merge on save
and delete, a corrupt file, a newer schema, a preset that no longer fits,
the newer fields, the grey line; and the record parts in core (form_state,
run records). Pure Python, no Qt."""

from __future__ import annotations

import calendar
import json
import time
from pathlib import Path

import pytest

from lithocloud.core import (
    ActionState,
    FormStateStore,
    ParamSpec,
    UserPresetsError,
    action_key,
    delete_user_preset,
    list_runs,
    name_problem,
    new_user_preset,
    parse_presets,
    preset_values,
    read_user_presets,
    save_user_preset,
    user_preset_line,
    user_presets_path,
    write_run_manifest,
)
from lithocloud.core.runs import create_run_dir
from lithocloud.core.user_presets import USER_PRESET_NAME_MAX, local_date

SPEC = ParamSpec.from_dict({
    "version": 2,
    "fields": [
        {"key": "rows", "label": "Rows", "type": "int", "default": 10, "min": 1, "max": 1000},
        {"key": "mode", "label": "Mode", "type": "choice", "default": "a", "choices": ["a", "b"]},
        {"key": "note", "label": "Note", "type": "str", "default": "",
         "visible_when": {"field": "preset", "in": ["careful"]}},
    ],
})
ENGINE_PRESETS = parse_presets({
    "schema": 1, "default": "fast",
    "presets": {"fast": {"label": "Fast (default)", "values": {"rows": 5}},
                "careful": {"label": "Careful", "values": {"rows": 100, "mode": "b", "note": "c"}}},
}, SPEC)


def entry(name: str, based_on: str = "fast", **values) -> dict:
    full = {"rows": 5, "mode": "a", "note": ""}
    full.update(values)
    return new_user_preset(name, based_on, "2.1", full, created="2026-11-27T18:04:11Z")


def write(path: Path, *entries, raw: str | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(raw if raw is not None else json.dumps({"schema": 1, "presets": list(entries)}),
                    encoding="utf-8")
    return path


@pytest.fixture()
def path(tmp_path: Path) -> Path:
    return user_presets_path(tmp_path, "upfake", "checked")


def read(path: Path):
    return read_user_presets(path, SPEC, ENGINE_PRESETS)


# --------------------------------------------------------------------------- #
# Where they are kept
# --------------------------------------------------------------------------- #


def test_the_file_is_in_the_project_one_per_action(tmp_path: Path) -> None:
    assert user_presets_path(tmp_path, "geohazard", "run") == tmp_path / "presets" / "geohazard" / "run.json"


def test_a_missing_file_is_no_user_presets_and_readable(path: Path) -> None:
    found = read(path)
    assert found.readable and len(found) == 0 and found.problem is None
    assert not path.exists()                                   # reading never creates it


# --------------------------------------------------------------------------- #
# Names
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("name, refusal", [
    ("", "Type a name, 1 to 40 characters."),
    ("   ", "Type a name, 1 to 40 characters."),
    ("two\nlines", "The name must be one line."),
    ("two\rlines", "The name must be one line."),
    ("x" * 41, "The name is 41 characters long; at most 40."),
])
def test_a_name_is_one_line_of_1_to_40_characters_after_trimming(name: str, refusal: str) -> None:
    assert name_problem(name, ENGINE_PRESETS) == refusal


@pytest.mark.parametrize("name", ["x", "x" * 40, "  " + "x" * 40 + "  ", "Francon bench 3", "Bänk – 3 ✓", "a/b:c"])
def test_free_text_names_of_1_to_40_characters_are_allowed(name: str) -> None:
    assert USER_PRESET_NAME_MAX == 40
    assert name_problem(name, ENGINE_PRESETS) is None


@pytest.mark.parametrize("name", ["fast", "FAST", "Fast (default)", "fast (DEFAULT)", " careful ", "Careful"])
def test_an_engine_presets_name_or_label_is_refused_without_regard_to_case(name: str) -> None:
    refusal = name_problem(name, ENGINE_PRESETS)
    assert refusal is not None and "one of the engine's presets" in refusal


# --------------------------------------------------------------------------- #
# Saving: the full snapshot, the merge, duplicates
# --------------------------------------------------------------------------- #


def test_a_saved_preset_is_a_full_snapshot_with_its_base_version_and_time(path: Path) -> None:
    values = {"rows": 7, "mode": "b", "note": "hidden but kept"}
    made = new_user_preset("  Francon bench 3 ", "careful", "2.1", values)
    save_user_preset(path, made)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["schema"] == 1
    (stored,) = data["presets"]
    assert list(stored) == ["name", "based_on", "engine_version", "created", "values"]
    assert stored["name"] == "Francon bench 3"                 # trimmed
    assert stored["based_on"] == "careful" and stored["engine_version"] == "2.1"
    assert stored["values"] == values                          # every field, the hidden one included
    assert len(stored["created"]) == 20 and stored["created"].endswith("Z")
    assert local_date(stored["created"]) != ""


def test_a_save_rewrites_only_its_preset_over_the_file_as_on_disk(path: Path) -> None:
    unknown = {"no": "name"}                                   # an entry this studio cannot read
    write(path, entry("Mine"), unknown)
    path.write_text(json.dumps({"schema": 1, "presets": [entry("Mine"), unknown], "later": {"x": 1}}),
                    encoding="utf-8")
    # another studio adds its own preset after this one read the file
    data = json.loads(path.read_text(encoding="utf-8"))
    data["presets"].append(entry("Theirs", rows=9))
    path.write_text(json.dumps(data), encoding="utf-8")
    save_user_preset(path, entry("New", rows=3))
    after = json.loads(path.read_text(encoding="utf-8"))
    assert [item.get("name") for item in after["presets"]] == ["Mine", None, "Theirs", "New"]
    assert after["presets"][1] == unknown and after["later"] == {"x": 1}   # kept as they are
    assert list(after)[:2] == ["schema", "presets"]


def test_replace_puts_the_new_preset_in_place_of_the_same_name_without_regard_to_case(path: Path) -> None:
    write(path, entry("Bench 3", rows=1), entry("Other"), entry("bench 3", rows=2))
    save_user_preset(path, entry("BENCH 3", rows=8), replace=True)
    after = json.loads(path.read_text(encoding="utf-8"))["presets"]
    assert [(item["name"], item["values"]["rows"]) for item in after] == [("BENCH 3", 8), ("Other", 5)]


def test_a_name_saved_meanwhile_is_not_replaced_without_asking(path: Path) -> None:
    write(path, entry("Bench 3"))
    before = path.read_bytes()
    with pytest.raises(UserPresetsError, match="already one of your presets"):
        save_user_preset(path, entry("bench 3", rows=9))
    assert path.read_bytes() == before


def test_names_are_unique_without_regard_to_case_a_second_one_no_longer_fits(path: Path) -> None:
    write(path, entry("Bench"), entry("BENCH"))
    found = read(path)
    assert {p.name: p.usable for p in found} == {"Bench": True, "BENCH": False}
    assert found.get("BENCH").problems == ("another of your presets earlier in the file has this name",)
    assert found.find("bench").name == "Bench"


def test_presets_are_listed_by_name_without_regard_to_case(path: Path) -> None:
    write(path, entry("beta"), entry("Zeta"), entry("alpha"))
    assert read(path).names == ("alpha", "beta", "Zeta")        # by code point it would be Zeta first


def test_delete_removes_one_preset_over_the_file_as_on_disk(path: Path) -> None:
    write(path, entry("A"), {"no": "name"}, entry("B"), entry("a"))
    assert delete_user_preset(path, "A") == path
    after = json.loads(path.read_text(encoding="utf-8"))["presets"]
    assert [item.get("name") for item in after] == [None, "B", "a"]      # exactly that name; the rest kept
    before = path.read_bytes()
    assert delete_user_preset(path, "gone") is None                      # nothing to delete: nothing written
    assert path.read_bytes() == before


# --------------------------------------------------------------------------- #
# A file that cannot be read
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("raw, said", [
    ("{broken", "cannot be read"),
    ("[1, 2]", "not a JSON object"),
    ('{"schema": 1, "presets": {"a": 1}}', "'presets' is not a list"),
    ('{"schema": 0, "presets": []}', "schema 0 is not 1"),
    ('{"presets": []}', "schema None is not 1"),
    ('{"schema": true, "presets": []}', "schema True is not 1"),
    ('{"schema": 2, "presets": []}', "written by a newer LithoCloud (schema 2)"),
])
def test_a_corrupt_or_newer_file_is_ignored_left_untouched_and_save_and_delete_are_refused(
        path: Path, raw: str, said: str) -> None:
    write(path, raw=raw)
    before = path.read_bytes()
    found = read(path)
    assert not found.readable and len(found) == 0
    assert found.problem.startswith(str(path) + ": ") and said in found.problem, found.problem
    assert "left as it is" in found.problem
    for attempt in (lambda: save_user_preset(path, entry("New")), lambda: delete_user_preset(path, "New")):
        with pytest.raises(UserPresetsError) as info:
            attempt()
        assert str(path) in str(info.value)                     # the message names the file
    assert path.read_bytes() == before                          # nothing lost by overwriting it


def test_an_entry_without_a_name_is_not_listed_and_kept(path: Path) -> None:
    write(path, entry("Good"), {"values": {}}, {"name": "  "}, 7)
    found = read(path)
    assert found.names == ("Good",) and found.unnamed == 3 and found.readable


# --------------------------------------------------------------------------- #
# A preset that no longer fits; a field newer than the preset
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("change, reason", [
    (lambda e: e["values"].update(gone=1), "key 'gone' is no longer a field of the form"),
    (lambda e: e["values"].update(rows=5000), "key 'rows': rows: 5000 is above the maximum 1000"),
    (lambda e: e["values"].update(mode="c"), "key 'mode': mode: 'c' is not one of 'a', 'b'"),
    (lambda e: e.update(based_on="legacy"), "based on 'legacy', which the engine no longer ships"),
    (lambda e: e.pop("based_on"), "it has no 'based_on' (the engine preset it was saved from)"),
    (lambda e: e.update(values=[1]), "its 'values' is not an object of field values"),
    (lambda e: e.update(name="Fast (default)"), "its name: "),
    (lambda e: e.update(name="y" * 41), "its name: The name is 41 characters long"),
])
def test_a_preset_that_no_longer_fits_says_why_naming_the_key_and_leaves_the_others(
        path: Path, change, reason: str) -> None:
    broken = entry("Broken")
    change(broken)
    write(path, broken, entry("Fine"))
    found = read(path)
    bad = next(p for p in found if p.name != "Fine")
    assert not bad.usable
    assert any(problem.startswith(reason) for problem in bad.problems), bad.problems
    assert found.get("Fine").usable and found.get("Fine").problems == ()


def test_a_newer_field_takes_the_base_presets_value_else_the_default(path: Path) -> None:
    old = entry("Old", based_on="careful")
    del old["values"]["note"], old["values"]["rows"]             # saved before the engine had them
    write(path, old)
    preset = read(path).get("Old")
    assert preset.usable and preset.newer == ("rows", "note")
    values = preset_values(preset, SPEC, ENGINE_PRESETS)
    assert values == {"rows": 100, "mode": "a", "note": "c"}    # the base 'careful' sets both
    plain = entry("Plain")
    del plain["values"]["mode"]
    write(path, plain)
    assert preset_values(read(path).get("Plain"), SPEC, ENGINE_PRESETS)["mode"] == "a"   # the params default


def test_the_full_snapshot_wins_over_a_changed_engine_default(path: Path) -> None:
    write(path, entry("Mine", rows=7))
    changed = parse_presets({"schema": 1, "default": "fast",
                             "presets": {"fast": {"label": "Fast (default)", "values": {"rows": 50}}}}, SPEC)
    preset = read_user_presets(path, SPEC, changed).get("Mine")
    assert preset_values(preset, SPEC, changed)["rows"] == 7


# --------------------------------------------------------------------------- #
# The grey line
# --------------------------------------------------------------------------- #


def test_the_grey_line_names_the_base_the_date_and_the_engine(path: Path) -> None:
    write(path, entry("M"))
    preset = read(path).get("M")
    date = local_date("2026-11-27T18:04:11Z")
    assert date.startswith("2026-11-2")
    line = user_preset_line(preset, base_label="Fast (default)", engine_name="Fake", engine_version="2.1")
    assert line == "Your preset — based on Fast (default), saved {0} with Fake 2.1.".format(date)
    line = user_preset_line(preset, base_label="Fast (default)", engine_name="Fake", engine_version="2.2")
    assert line == ("Your preset — based on Fast (default), saved {0} with Fake 2.1; the engine is "
                    "now 2.2.".format(date))


def test_the_grey_line_counts_the_newer_settings(path: Path) -> None:
    old = entry("Old")
    del old["values"]["note"]
    write(path, old)
    line = user_preset_line(read(path).get("Old"), base_label="Fast", engine_name="Fake", engine_version="2.1")
    assert line.endswith("with Fake 2.1. 1 newer setting(s) take the base preset's values.")


@pytest.mark.parametrize("created", ["", "yesterday", "2026-11-27 18:04:11", None])
def test_an_unreadable_date_is_said_as_unknown(created, path: Path) -> None:
    assert local_date(created) == ""
    write(path, dict(entry("U"), created=created))
    line = user_preset_line(read(path).get("U"), base_label="Fast", engine_name="Fake", engine_version="2.1")
    assert line == "Your preset — based on Fast, saved (date unknown) with Fake 2.1."


def test_the_date_is_the_local_one() -> None:
    stamp = calendar.timegm((2026, 11, 28, 2, 0, 0))             # 02:00 UTC: the 27th west of Greenwich
    assert local_date("2026-11-28T02:00:00Z") == time.strftime("%Y-%m-%d", time.localtime(stamp))


# --------------------------------------------------------------------------- #
# The record in core: the form state and the run list
# --------------------------------------------------------------------------- #


def test_the_form_state_keeps_the_user_presets_name_only_when_one_is_chosen(tmp_path: Path) -> None:
    key = action_key("upfake", "checked")
    store = FormStateStore(tmp_path)
    store.put(key, ActionState(preset="fast", preset_modified=True, values={"rows": 7}, preset_user="Bench"))
    store.put(action_key("upfake", "plain"), ActionState(preset="fast", values={"rows": 7}))
    store.save()
    data = json.loads((tmp_path / ".lithocloud" / "form_state.json").read_text(encoding="utf-8"))
    assert data["actions"][key] == {"preset": "fast", "preset_modified": True, "values": {"rows": 7},
                                    "inputs": {}, "preset_user": "Bench"}
    # an engine preset's record is exactly as before A12: the same four keys, in order
    assert list(data["actions"]["upfake/plain"]) == ["preset", "preset_modified", "values", "inputs"]
    assert FormStateStore(tmp_path).get(key).preset_user == "Bench"
    assert FormStateStore(tmp_path).get("upfake/plain").preset_user is None


@pytest.mark.parametrize("stored", [None, "", "   ", 7, ["x"]])
def test_a_malformed_user_preset_name_in_the_form_state_reads_as_none(stored) -> None:
    assert ActionState.from_dict({"preset": "fast", "preset_user": stored}).preset_user is None


def test_the_run_list_reads_the_preset_and_the_user_preset(tmp_path: Path) -> None:
    user = create_run_dir(tmp_path, "upfake", "checked", preset="fast")
    write_run_manifest(user, engine="upfake", engine_version="2.1", action="checked",
                       extra={"preset": "fast", "preset_modified": False, "preset_user": "Bench",
                              "preset_origin": "user"})
    plain = create_run_dir(tmp_path, "upfake", "plain")
    write_run_manifest(plain, engine="upfake", engine_version="2.1", action="plain")
    records = {record.action: record for record in list_runs(tmp_path)}
    assert (records["checked"].preset, records["checked"].preset_user) == ("fast", "Bench")
    assert (records["plain"].preset, records["plain"].preset_user) == ("", "")
