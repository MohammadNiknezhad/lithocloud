"""geohazard plug - the generated form as the shell reads it (params_run.json / params_redo.json).

Manifest and inputs; groups and placement; what comes from the engine
interface (types, defaults, choices, ranges, help); labels and dictated help
texts; visibility by preset.

Session V1 (2026-11-22): the form is generated from the engine's interface
description (EI: ../geohazard-pipeline/docs/engine_interface.json) and
engines/geohazard/form_overlay.json. Facts about the engine are read from EI
in the tests marked ``sibling`` (skipped, never failed, without the sibling
checkout); what Mohammad dictated is read from docs/specs/ or pinned here.
Split out of tests/test_geohazard_adapter.py; the shared helpers live in
tests/geohazard_support.py.
"""

from __future__ import annotations

import dataclasses
import functools
import json
import re
from pathlib import Path

import pytest

from lithocloud.core import discover_engines, load_manifest, load_params

from geohazard_support import *  # noqa: F401,F403  (the shared names; see its __all__)
from geohazard_support import adapter, generator

ACTIONS = ("run", "redo_stage")
OVERLAY_FILE = ENGINE_DIR / "form_overlay.json"
SPEC = REPO_ROOT / "docs" / "specs" / "engine-geohazard-v2.md"
GA2 = REPO_ROOT / "docs" / "specs" / "geohazard-gap-analysis-53e43ff-delta.md"

LEGACY_GROUP = "Legacy (Legacy preset only)"
#: spec section 1.2: the untitled group, one collapsed group per pipeline block, the legacy group
GROUPS = (
    None,
    "Advanced: ingest", "Advanced: orientation", "Advanced: facets", "Advanced: joint sets",
    "Advanced: edges", "Advanced: convexity", "Advanced: sectors", "Advanced: stereonet",
    "Advanced: kinematics", "Advanced: hazard", "Advanced: point density", "Advanced: stereonets",
    "Advanced: top level",
    LEGACY_GROUP,
)


@pytest.fixture()
def engine():
    return load_manifest(ENGINE_DIR)


@functools.lru_cache(maxsize=None)
def form(action: str = "run"):
    """The action's params file as the shell loads it (read once per action;
    a ParamSpec cannot be changed)."""
    return spec_for(action)


def overlay() -> dict:
    return json.loads(OVERLAY_FILE.read_text(encoding="utf-8"))


def bound_overrides() -> dict:
    """{EI path: {min, max, reason}} - the overlay entries that carry 'bounds'."""
    return {path: entry["bounds"] for path, entry in overlay()["keys"].items() if "bounds" in entry}


def scalar_entries() -> list:
    """The table's entries shown as one plain number, tick box or choice."""
    return [entry for entry in adapter.ENTRIES if entry["widget"] == "scalar"]


def paths_by_field() -> dict:
    """{form field: the EI path it writes}, from the generated table: an
    entry's own field, every tick box of a list, both fields of the reference
    widget, the 'ask' box of a record list."""
    out: dict = {}
    for entry in adapter.ENTRIES:
        fields = [entry["field"]] if "field" in entry else []
        fields += [field for field, _choice in entry.get("ticks", ())]
        fields += list(entry.get("fields", {}).values())
        if "ask" in entry:
            fields.append(entry["ask"]["field"])
        for field in fields:
            assert field not in out, field           # one field, one key
            out[field] = entry["path"]
    return out


def companion_fields() -> dict:
    """{second field of a two-field widget: its main field}."""
    out = {}
    for entry in adapter.ENTRIES:
        if "fields" in entry:
            out[entry["fields"]["xyz"]] = entry["fields"]["mode"]
        if "ask" in entry:
            out[entry["ask"]["field"]] = entry["field"]
    return out


def other_fields(action: str = "run") -> set:
    """The fields that are not config keys: the run options (the CLI ones and
    the plug's own tick boxes an output names in only_when or a question's
    auto_if names) and the controls."""
    options = ("to", "tag", "yes") + (("settings", "redo") if action == "redo_stage" else ())
    plug_options = {spec["only_when"] for spec in adapter.OUTPUTS if "only_when" in spec} \
        | set(adapter.PROMPTS_TABLE["options"])
    return ({adapter.option_field(name) for name in options} | plug_options
            | {control["field"] for control in adapter.CONTROLS})


def advanced_title(block: "str | None") -> str:
    """The group of the Advanced fields of an EI block (an underscore is
    shown as a space; None = a top-level key)."""
    return "Advanced: " + (block.replace("_", " ") if block else "top level")


def quoted_paragraph(document: Path, marker: str) -> str:
    """The double-quoted paragraph that follows *marker* in a spec document,
    its wrapped lines joined by single spaces."""
    quote = chr(34)
    text = document.read_text(encoding="utf-8")
    assert text.count(marker) == 1, marker
    start = text.index(marker) + len(marker)
    assert text[start] == quote, marker
    return " ".join(text[start + 1:text.index(quote, start + 1)].split())


def preset_scope(spec, key: str) -> "set | None":
    """The presets under which *key* can show at all, following its
    controllers up to the virtual preset field; None = every preset."""
    rule = spec.field(key).visible_when
    while rule is not None:
        if spec.is_virtual(rule.field):
            return set(rule.values)
        rule = spec.field(rule.field).visible_when
    return None


def shown_with(spec, key: str) -> dict:
    """Values of the real controllers above *key* under which the form shows
    it (the first listed value of each rule, up the chain). The virtual
    preset controller is left to the caller."""
    values = {}
    rule = spec.field(key).visible_when
    while rule is not None and not spec.is_virtual(rule.field):
        values[rule.field] = rule.values[0]
        rule = spec.field(rule.field).visible_when
    return values


# --------------------------------------------------------------------------- #
# Manifest + params files
# --------------------------------------------------------------------------- #


def test_the_engine_is_discovered(engine) -> None:
    engines, problems = discover_engines(REPO_ROOT)
    assert problems == []
    assert "geohazard" in [e.id for e in engines]


def test_actions_are_interactive_console_runs(engine) -> None:
    assert engine.version == "1.9.0"                 # V9: rows and boxes, pre-flight, import (V6: 1.7.0)
    assert engine.name == "Geohazard (structure & hazard layers)"                       # spec 1.11
    assert engine.action_ids == ("run", "redo_stage", "stereonets")
    assert engine.action("run").interactive and engine.action("redo_stage").interactive  # prompts need a console
    assert not engine.action("stereonets").interactive          # V2 item 4: no question; the log shows it
    assert "joint-set review" in engine.description
    assert "column mapping, north confirmation" not in engine.description
    assert "STOPS where a human decision is required" in engine.action("run").description
    # V12 item 5: the questions appear in the Question tab (driven mode); no console-window sentence is left
    for text in (engine.description, engine.action("run").description, engine.action("redo_stage").description):
        assert "appear in LithoCloud's Question tab" in " ".join(text.split())
        assert "console" not in text
    assert engine.action("run").prompts == engine.action("redo_stage").prompts == "prompts_run.json"
    assert "RUN CARD" in engine.action("redo_stage").description
    assert engine.action("redo_stage").label == "Continue / redo a run"          # V3 item A7
    for words in ("'Same as the continued run'", "'This form'", "Auto (the default) does what the changes need",
                  "'Nothing to do'", "never later", "needs a new run"):
        assert words in engine.action("redo_stage").description, words
    assert "RUN CARD" in engine.action("stereonets").description


#: session V6 item 2e: the reading paragraph V2 put into both run actions is
#: two lines pointing to the captions (the full wording sits beside each result)
READING_POINTER = (
    "Reading the results: each result's caption (above the result and in the result list's tooltip) "
    "gives the rules for reading it."
)
#: words of the V2 paragraph (W1-W4, W7, W8) that only the captions say now
PARAGRAPH_WORDS = ("blocks in place", "blocks gone", "no-class", "probability of kinematic instability",
                   "never safe", "overhang_as_vertical", "lower bound")


def test_the_descriptions_point_to_the_captions_and_the_card_keeps_w5_and_w6(engine) -> None:
    for action in RUN_ACTIONS:
        flat = " ".join(engine.action(action).description.split())
        assert flat.endswith(READING_POINTER), action
        assert not [words for words in PARAGRAPH_WORDS if words in flat], action
    card = " ".join(engine.description.split())
    assert "(kinematic susceptibility, not stability), hazard layers (read side by side; no combined hazard " \
           "index)" in card                                                     # W5 and W6 stay on the card
    assert "Reading the results" not in card and not [words for words in PARAGRAPH_WORDS if words in card]
    assert "Reading the results" not in engine.action("stereonets").description   # no kinematic result there


def test_the_cloud_input_is_required_and_the_redo_input_is_the_run_card(engine) -> None:
    (cloud,) = engine.action("run").inputs
    assert (cloud.key, cloud.type, cloud.optional) == ("cloud", "pointcloud", False)
    (previous,) = engine.action("redo_stage").inputs
    assert (previous.key, previous.type) == ("previous_run", "report")
    assert "{input:previous_run}" in engine.run.command
    assert "{input:cloud}" in engine.run.command


def test_every_params_file_loads(engine) -> None:
    for action in engine.actions:
        spec = load_params(engine.params_path(action))
        assert spec.validate(spec.defaults()) == spec.defaults()


@pytest.mark.parametrize("action", ACTIONS)
def test_every_field_has_help(action: str) -> None:
    for field in form(action):
        assert field.help.strip(), field.key


def test_run_and_redo_share_identical_fields() -> None:
    run = form("run")
    redo = form("redo_stage")
    assert run.keys[0] == "to_stage" and redo.keys[:2] == ("settings", "redo")     # V3 item A1
    assert run.keys == redo.keys[2:]
    for key in run.keys:
        a, b = run.field(key), redo.field(key)
        if key == "reference_xyz":           # V6: the run form alone asks about it before Run (A13)
            assert (a.required, b.required, b.required_note) == ("confirm", False, None) and a.required_note
            a = dataclasses.replace(a, required=False, required_note=None)
        assert a == b, key                   # type, default, bounds, help, label, group, visibility


def test_redo_adds_the_settings_and_the_redo_choice_first() -> None:
    """V3 items A1 and A2: 'Settings' (Same as the continued run / This form),
    then 'Redo from stage' with Auto first and as the default."""
    spec = form("redo_stage")
    assert spec.keys[:2] == (adapter.option_field("settings"), adapter.option_field("redo")) == ("settings", "redo")
    settings, redo = spec.field("settings"), spec.field("redo")
    assert settings.choices == (adapter.SETTINGS_SAME, adapter.SETTINGS_FORM) and settings.default == adapter.SETTINGS_SAME
    assert settings.choice_labels == ("Same as the continued run", "This form")
    assert "same as the run being continued" in settings.help
    # V9 item 5b: 01_ingest is not offered (a redo from it is always refused - the refusal stays)
    assert redo.choices == (adapter.REDO_AUTO,) + adapter.STAGES[1:] and redo.default == adapter.REDO_AUTO
    assert redo.choice_labels[0] == "Auto (what my changes need)"
    assert settings.group is None and redo.group is None


# --------------------------------------------------------------------------- #
# Groups and placement (brief item 3; spec section 1.2)
# --------------------------------------------------------------------------- #


def frequent_keys() -> tuple:
    """Spec section 1.2, "Frequently used, in this order" - typed from the
    spec table; the tick boxes of a list come from the table, in the
    pipeline's order."""
    methods = tuple(adapter.tick_fields("joint_sets.methods"))
    criteria = tuple(adapter.tick_fields("joint_sets.criteria"))
    categories = tuple(adapter.tick_fields("stereonet.wedge_edge_categories"))
    assert (len(methods), len(criteria), len(categories)) == (3, 4, 6)
    return (
        "to_stage",
        "reference_mode", "reference_xyz",
        "facets_use_input_normals", "facets_input_normal_orientation",
        "joint_sets_fit_on",
        *methods,
        "joint_sets_k_mode", "joint_sets_fixed_k", "joint_sets_k_max",
        *criteria,
        "edges_min_chain_length_m",
        *categories,
        "stereonet_exclude_sets",
        "kinematics_friction_deg",
        "kinematics_all_sets_are_joints",
        "slope_face", "stereonet_face_override_dip_dipdir",
        "kinematics_overhang_tolerance_deg",
        "kinematics_set_probability",
        "kinematics_direct_toppling",
        "stereonets_enabled", "stereonets_dpi",
        "hazard_grid_cell_m",
    )


@pytest.mark.parametrize("action", ACTIONS)
def test_groups_are_frequently_used_then_advanced_per_block_then_legacy(action: str) -> None:
    spec = form(action)
    assert spec.groups() == GROUPS
    assert not spec.is_collapsed(None)
    for title in GROUPS[1:]:
        assert spec.is_collapsed(title), title       # every titled group opens collapsed


@pytest.mark.parametrize("action", ACTIONS)
def test_frequently_used_holds_exactly_the_spec_fields_in_order(action: str) -> None:
    frequent = tuple(field.key for field in form(action).fields_in(None))
    expected = frequent_keys() if action == "run" else ("settings", "redo") + frequent_keys()
    assert frequent == expected
    assert len(frequent_keys()) == 34


@pytest.mark.parametrize("action", ACTIONS)
def test_every_field_is_a_config_key_a_run_option_or_a_control(action: str) -> None:
    spec = form(action)
    config = set(paths_by_field())
    others = other_fields(action)
    assert others == ({"to_stage", "tag", "batch_yes", "register_labeled_cloud", "slope_face",
                       "accept_input_proposals"}                                      # V12 item 2b
                      | ({"settings", "redo"} if action == "redo_stage" else set()))
    assert not config & others
    assert set(spec.keys) == config | others
    assert len(spec.keys) == len(set(spec.keys))
    assert spec.field("batch_yes").group == spec.field("tag").group == "Advanced: top level"
    labeled = spec.field("register_labeled_cloud")             # V2 item 5: off by default
    assert (labeled.group, labeled.type, labeled.default) == ("Advanced: top level", "bool", False)
    proposals = spec.field("accept_input_proposals")           # V12 item 2b: off by default
    assert (proposals.group, proposals.type, proposals.default) == ("Advanced: top level", "bool", False)


def test_adopt_and_the_two_family_lists_stay_in_advanced() -> None:
    """Spec section 1.2."""
    spec = form()
    assert spec.field(field_of("joint_sets.adopt")).group == "Advanced: joint sets"
    for path in ("kinematics.declared_joint_families", "kinematics.face_surface_families"):
        assert spec.field(field_of(path)).group == "Advanced: kinematics", path


#: A1: the cloud is the artifact slot with Browse, never a form field
NEVER_A_FIELD = ("in_file",)


@pytest.mark.parametrize("action", ACTIONS)
def test_no_field_stands_for_a_key_that_is_never_written(action: str) -> None:
    keys = set(form(action).keys)
    assert not set(NEVER_A_FIELD) & keys
    assert adapter.RETIRED_CONFIG_KEYS
    for path in adapter.RETIRED_CONFIG_KEYS:
        assert path.replace(".", "_") not in keys, path
        assert path not in paths_by_field().values(), path
    # the aliases and the batch switch plug 1.3.2 already kept out
    for name in ("stereonet_display_friction_deg", "facets_joint_set_max_k", "facets_joint_set_fixed_k",
                 "assume_yes"):
        assert name not in keys, name
    assert "stereonet_toppling_strike_window_deg" in keys       # the stage-05 window stays


#: brief item 3 / spec 1.2 "Adapter-owned, never fields", and the deprecated alias
NOT_FIELDS = (
    "progress.heartbeat_s", "progress.console", "progress.file", "assume_yes",
    "facets.verify_input_normals", "stereonet.display_friction_deg",
)
#: V2 item 0c (Mohammad's reviewer, 2026-11-23): this one sits in the Legacy group too
LOCAL_FACE_SWITCH = "sectors.use_local_face_for_tests"
#: decision 13: the five legacy switches sit in the Legacy group
LEGACY_SWITCHES = (
    "facets.growth_order", "joint_sets.em_mode", "edges.legacy_mode", "kinematics.legacy_mode",
    "hazard.legacy_mode",
)


@sibling
def test_every_ei_key_is_a_field_or_is_never_written() -> None:
    keys = ei_keys()
    entries = [entry["path"] for entry in adapter.ENTRIES]
    assert len(entries) == len(set(entries))
    assert set(entries) <= set(keys)
    assert set(keys) - set(entries) == set(NOT_FIELDS)
    console = adapter.LAUNCH["progress_console"]["path"]        # V2: written by the launch, not a field
    assert set(NOT_FIELDS) - {console} <= set(adapter.RETIRED_CONFIG_KEYS)
    assert console not in adapter.RETIRED_CONFIG_KEYS
    assert not set(entries) & set(adapter.RETIRED_CONFIG_KEYS)
    retired = {key["path"] for key in interface()["config"]["retired_keys"]}
    assert retired <= set(adapter.RETIRED_CONFIG_KEYS)           # GA1 2.5: the refused keys and the aliases
    assert set(paths_by_field()) <= set(form().keys)             # every entry's fields are in the form


@sibling
def test_advanced_groups_follow_the_ei_block_order() -> None:
    spec, keys, paths = form(), ei_keys(), paths_by_field()
    advanced = {paths[field.key] for field in spec
                if field.group not in (None, LEGACY_GROUP) and field.key in paths}
    blocks = [block["name"] for block in interface()["config"]["blocks"]]
    with_fields = [name for name in blocks if any(keys[path]["block"] == name for path in advanced)]
    assert set(blocks) - set(with_fields) == {"progress"}        # adapter-owned: not one field
    assert spec.groups() == (None, *[advanced_title(name) for name in with_fields],
                             advanced_title(None), LEGACY_GROUP)


@sibling
def test_the_legacy_group_holds_the_legacy_only_keys_and_the_five_switches() -> None:
    spec, keys, paths = form(), ei_keys(), paths_by_field()
    legacy_only = {path for path, key in keys.items() if key["applies"]["mode"] == "legacy"}
    assert len(legacy_only) == 14
    # in EI the legacy-only keys apply under six switches: the five, and the
    # orientation reference (Frequently used; legacy_up is one of its modes)
    switches = {keys[path]["applies"]["switch"] for path in legacy_only}
    assert switches == set(LEGACY_SWITCHES) | {"orientation.reference"}
    group = spec.fields_in(LEGACY_GROUP)
    # V2 item 0c: and the engine's own legacy switch of the 05 tests (false only with legacy kinematics)
    assert {paths[field.key] for field in group} == legacy_only | set(LEGACY_SWITCHES) | {LOCAL_FACE_SWITCH}
    assert keys[LOCAL_FACE_SWITCH]["applies"]["mode"] != "legacy"     # EI: not a legacy-only key ...
    assert len(group) == 14 + 5 + 1                             # one field per key
    # the legacy-only keys EI calls presence-sensitive are the "when_shown" keys of the table
    sensitive = {path for path in legacy_only if keys[path]["presence_sensitive"]}
    shown = {path for path, how in adapter.TABLE["presence_sensitive"].items() if how == "when_shown"}
    assert sensitive == shown and len(shown) == 5


@sibling
def test_every_other_config_field_sits_in_the_advanced_group_of_its_ei_block() -> None:
    spec, keys = form(), ei_keys()
    elsewhere = {field.key for field in spec.fields_in(None)} | {field.key for field in spec.fields_in(LEGACY_GROUP)}
    for field, path in paths_by_field().items():
        if field not in elsewhere:
            assert spec.field(field).group == advanced_title(keys[path]["block"]), field


@pytest.mark.parametrize("action", ACTIONS)
def test_legacy_fields_say_reproduction_only_and_their_waivers_are_off(action: str) -> None:
    """Decision 13: the 14 legacy-only keys and the five switches, and since V2
    the local-face switch; each waiver is off unless the preset sets it."""
    legacy = form(action).fields_in(LEGACY_GROUP)
    assert len(legacy) == 14 + 5 + 1
    assert field_of(LOCAL_FACE_SWITCH) in {field.key for field in legacy}
    for field in legacy:
        assert field.help.startswith("Reproduction only. "), field.key
    waivers = [field for field in legacy if "_allow_legacy_" in field.key]
    assert len(waivers) == 6                         # the waivers of the five switches, and "Allow legacy up"
    assert all(field.type == "bool" and field.default is False for field in waivers)


# --------------------------------------------------------------------------- #
# Types, defaults, choices, ranges and help come from EI (brief item 2, rule 3)
# --------------------------------------------------------------------------- #

#: EI "check" of a one-field key -> the field type of the shell
FIELD_TYPE = {
    "float": "float", "int": "int", "bool": "bool", "mode": "choice", "str": "choice",
    "opt_float": "float", "opt_int": "int",          # a nullable key shown as a number
}
#: the only one-field defaults that are not the EI default: three values of
#: <pipeline>/configs/default_example.json (the Audited preset IS the defaults
#: of the form) and the K that EI pairs with joint_sets.k_mode "fixed"
DOCUMENTED_DEFAULTS = {
    "joint_sets_fit_on": "clean",
    "kinematics_overhang_tolerance_deg": 5.0,
    "kinematics_friction_deg": 34.0,
    "joint_sets_fixed_k": 3,
}


@sibling
def test_scalar_field_types_and_choices_are_those_of_ei() -> None:
    spec, keys = form(), ei_keys()
    assert scalar_entries()
    for entry in scalar_entries():
        key, field = keys[entry["path"]], spec.field(entry["field"])
        assert field.type == FIELD_TYPE[key["check"]], entry["path"]
        if field.type == "choice":
            assert key["choices"] and field.choices == tuple(key["choices"]), entry["path"]
        else:
            assert not key["choices"] and field.choices is None, entry["path"]
        assert bool(entry.get("nullable_number")) == key["check"].startswith("opt_"), entry["path"]


@sibling
def test_scalar_defaults_are_those_of_ei_except_the_four_documented_ones() -> None:
    spec, keys = form(), ei_keys()
    differs = {}
    for entry in scalar_entries():
        key, field = keys[entry["path"]], spec.field(entry["field"])
        assert isinstance(field.default, bool) == (field.type == "bool"), entry["path"]
        if field.default != key["default"] or isinstance(key["default"], bool) != isinstance(field.default, bool):
            differs[field.key] = field.default
    assert differs == DOCUMENTED_DEFAULTS
    # ... and each of the four comes from where the brief says
    example = json.loads((PIPELINE_DIR / "configs" / "default_example.json").read_text(encoding="utf-8"))
    sources = {
        field_of("joint_sets.fit_on"): example["joint_sets"]["fit_on"],
        field_of("kinematics.overhang_tolerance_deg"): example["kinematics"]["overhang_tolerance_deg"],
        field_of("kinematics.friction_deg"): example["kinematics"]["friction_deg"],
        field_of("joint_sets.fixed_k"): keys["joint_sets.k_mode"]["choice_with"]["fixed"]["joint_sets.fixed_k"],
    }
    assert sources == DOCUMENTED_DEFAULTS


@sibling
def test_tick_boxes_are_the_ei_lists_in_ei_order() -> None:
    spec, keys = form(), ei_keys()
    lists = [entry for entry in adapter.ENTRIES if entry["widget"] == "ticks"]
    assert {entry["path"] for entry in lists} >= {
        "joint_sets.methods", "joint_sets.criteria", "stereonet.wedge_edge_categories"}
    for entry in lists:
        key = keys[entry["path"]]
        assert key["check"] == "mode_list", entry["path"]
        ticks = adapter.tick_fields(entry["path"])
        assert tuple(ticks.values()) == tuple(key["choices"]), entry["path"]
        for field, choice in ticks.items():
            assert spec.field(field).type == "bool", field
            assert spec.field(field).default is (choice in key["default"]), field


@sibling
def test_text_field_defaults_are_the_ei_defaults_in_the_syntax_of_the_form() -> None:
    """A key shown as text (optional number, number list, JSON), rows or boxes
    (session V9: record_list, number_tuple): the default of the field is the
    EI default written the way the form writes it. The one exception is the
    downstream source: "auto" is the form's own choice (the adapter resolves
    it and never sends it)."""
    spec, keys = form(), ei_keys()
    kinds = {"auto_choice": "choice", "records": "record_list", "number_tuple": "number_tuple"}
    differs = {}
    for entry in adapter.ENTRIES:
        if entry["widget"] == "scalar" or "field" not in entry:
            continue
        field = spec.field(entry["field"])
        assert field.type == kinds.get(entry["widget"], "str"), entry["path"]
        written = adapter.to_form(entry, keys[entry["path"]]["default"])[entry["field"]]
        if field.default != written:
            differs[entry["field"]] = field.default
    assert differs == {"joint_sets_downstream_source": "auto"}


@sibling
def test_run_options_come_from_the_ei_command_line() -> None:
    cli = {argument["name"]: argument for argument in interface()["cli"]["arguments"]}
    stages = tuple(interface()["cli"]["stages"])
    run, redo_form = form("run"), form("redo_stage")
    to = run.field(adapter.option_field("to"))
    assert to.type == "choice" and to.choices == tuple(cli["to"]["choices"]) == stages
    assert to.default == cli["to"]["default"]
    redo = redo_form.field(adapter.option_field("redo"))
    assert redo.type == "choice" and redo.choices[1:] == tuple(cli["redo"]["choices"])[1:] == stages[1:]   # V9 5b
    assert redo.choices[0] == adapter.REDO_AUTO                    # V3: resolved by the adapter, never sent
    batch = run.field(adapter.option_field("yes"))
    assert cli["yes"]["type"] == "flag"
    assert batch.type == "bool" and batch.default is bool(cli["yes"]["default"])
    tag = run.field(adapter.option_field("tag"))
    assert (tag.type, tag.default) == ("str", "")
    for name, field in (("to", to), ("redo", redo), ("yes", batch), ("tag", tag)):
        assert cli[name]["help"] in field.help, name             # the words of the engine, verbatim


def _is_the_inclusive_bound(form_value, bound, closed, *, inward: int, step: float, whole: bool) -> bool:
    """Whether *form_value* is the inclusive bound of the form for the EI
    bound (*bound*, *closed*): the bound itself when closed; when open,
    strictly inside it by at most *step* (a whole-number key: by exactly 1).
    *inward* is +1 for a lower bound, -1 for an upper one."""
    if bound is None:
        return form_value is None
    if form_value is None:
        return False
    if closed:
        return form_value == bound
    distance = (form_value - bound) * inward
    if whole:
        return distance == 1
    return 0 < distance <= step + 1e-9               # 1e-9: the generator rounds to 12 decimals


@sibling
def test_bounds_are_the_ei_ranges_and_the_overlay_overrides_nothing_else() -> None:
    """A closed EI bound is the form bound; an open one gives a form bound
    strictly inside it by at most 0.01 (degrees) or 0.001 (everything else) -
    the G1 convention. The sides that differ are exactly the bound overrides
    of the overlay."""
    spec, keys = form(), ei_keys()
    differs = {}
    for entry in scalar_entries():
        path = entry["path"]
        key, field = keys[path], spec.field(entry["field"])
        rng = key["range"]
        if field.type not in ("int", "float"):
            assert rng is None and field.min is None and field.max is None, path
            continue
        low = high = closed_low = closed_high = None
        whole = field.type == "int"
        if rng is not None:
            assert rng["applies_to"] == "value", path
            assert bool(rng["integer"]) == whole, path
            low, high, closed_low, closed_high = rng["lo"], rng["hi"], rng["lo_closed"], rng["hi_closed"]
            assert low is None or isinstance(closed_low, bool), path
            assert high is None or isinstance(closed_high, bool), path
        step = 0.01 if key["unit"] == "deg" else 0.001
        sides = set()
        if not _is_the_inclusive_bound(field.min, low, closed_low, inward=1, step=step, whole=whole):
            sides.add("min")
        if not _is_the_inclusive_bound(field.max, high, closed_high, inward=-1, step=step, whole=whole):
            sides.add("max")
        if sides:
            differs[path] = sides
    assert differs == {path: set(bounds) - {"reason"} for path, bounds in bound_overrides().items()}


@sibling
def test_an_open_bound_steps_inside_until_the_default_fits() -> None:
    """generator.inclusive_bounds: 0.01 for degrees, 0.001 otherwise, tenfold
    smaller while the EI default lies nearer to the open bound than that."""
    tolerance = ei_key("joint_sets.kmeans_tol")
    assert generator.inclusive_bounds(tolerance, tolerance["default"]) == (1e-06, 0.999999)
    friction = ei_key("kinematics.friction_deg")
    assert friction["default"] is None
    assert generator.inclusive_bounds(friction, friction["default"]) == (0.01, 89.99)
    assert generator.inclusive_bounds(friction, 34.0) == (0.01, 89.99)
    spec = form()
    for path, bounds in (("joint_sets.kmeans_tol", (1e-06, 0.999999)), ("kinematics.friction_deg", (0.01, 89.99))):
        field = spec.field(field_of(path))
        assert (field.min, field.max) == bounds, path


PLANAR_WINDOW = "stereonet.planar_dipdir_window_deg"

#: every bound of the 1.3.2 form (git show 203cdcf:engines/geohazard/params_run.json): (min, max)
BOUNDS_1_3_2 = {
    "joint_sets_fixed_k": (1, None),
    "edges_min_chain_length_m": (0, None),
    "kinematics_friction_deg": (0.01, 89.99),                 # strictly (0, 90)
    "facets_rg_knn": (1, None),
    "facets_rg_min_facet_points": (1, None),
    "facets_joint_set_min_facets": (1, None),
    "facets_max_undefined_pca_normal_fraction": (0, 1),
    "orientation_min_reference_margin": (0.001, 0.999),       # strictly (0, 1)
    "joint_sets_k_min": (1, None),
    "joint_sets_k_max": (1, None),
    "joint_sets_competitive_margin": (0, None),
    "joint_sets_stability_bootstraps": (5, 100),
    "joint_sets_bootstrap_restarts": (3, 200),
    "joint_sets_criteria_subsample": (1000, None),
    "joint_sets_kmeans_n_init_min": (1, None),
    "joint_sets_kmeans_n_init_max": (1, None),
    "joint_sets_kmeans_tol": (0.000001, 0.999999),            # strictly (0, 1)
    "joint_sets_em_min_starts": (1, None),
    "joint_sets_em_max_starts": (1, None),
    "joint_sets_em_min_recoveries": (1, None),
    "joint_sets_em_final_window": (1, None),
    "joint_sets_kappa_precision_deg": (0.001, None),          # corrected in V1
    "kinematics_interactive_role_tolerance_deg": (0.01, 89.99),
    "kinematics_face_parallel_candidate_deg": (0, 89.99),     # [0, 90)
    "stereonet_planar_dipdir_window_deg": (0.01, 180),        # corrected in V1
    "stereonet_toppling_strike_window_deg": (0.01, 180),      # (0, 180]
    "stereonet_hinge_strike_window_deg": (0.01, 180),
    "stereonet_hinge_max_plunge_deg": (0, 90),
    "kinematics_face_side_margin_deg": (0, 89.99),
    "kinematics_wedge_min_dihedral_deg": (0, 90),
    "kinematics_wedge_intersection_tolerance_deg": (0.01, 90),  # (0, 90]
    "kinematics_vertical_ambiguity_margin_deg": (0, 89.99),
    "hazard_grid_cell_m": (0.001, None),                      # (0, inf)
    "hazard_min_cell_points": (1, None),
    "hazard_min_cell_resultant": (0.001, 1),                  # (0, 1]
    "hazard_set_spacing_gap_floor_m": (0, None),
    "hazard_set_spacing_min_facets": (2, None),
    "point_density_radius_mult_spacing": (0.001, None),
    "point_density_max_query_nodes": (1, None),
    "stereonet_dpi": (50, None),
    "hazard_dpi": (1, None),
    "stereonet_min_chain_length_m": (0, None),
}


def test_bounds_of_plug_1_3_2_are_kept_except_the_two_corrections() -> None:
    """GA1 section 12 Table 2: the planar window must stay below 90 under the
    default direct toppling (rule X34), and the declared precision lacked the
    upper bound of the engine, 153.13."""
    spec = form()
    changed = {key: (spec.field(key).min, spec.field(key).max) for key, bounds in BOUNDS_1_3_2.items()
               if (spec.field(key).min, spec.field(key).max) != bounds}
    assert set(changed) == {"stereonet_planar_dipdir_window_deg", "joint_sets_kappa_precision_deg"}
    assert changed["stereonet_planar_dipdir_window_deg"] == (0.01, 89.99)
    low, high = changed["joint_sets_kappa_precision_deg"]
    assert 0 < low < 0.001 and high < 153.13         # the range of the engine: wider below, bounded above


def test_bound_overrides_are_the_planar_window_and_six_guards_each_with_its_reason() -> None:
    spec = form()
    overrides = bound_overrides()
    planar = overrides[PLANAR_WINDOW]
    assert {name: value for name, value in planar.items() if name != "reason"} == {"max": 89.99}
    assert "X34" in planar["reason"]
    guards = {path: bounds for path, bounds in overrides.items() if path != PLANAR_WINDOW}
    assert len(guards) == 6
    for path, bounds in overrides.items():
        reason = str(bounds.get("reason", "")).strip()
        assert reason, path
        assert set(bounds) <= {"min", "max", "reason"} and set(bounds) & {"min", "max"}, path
        field = spec.field(field_of(path))
        for name in ("min", "max"):
            if name in bounds:
                assert getattr(field, name) == bounds[name], path
        assert "Form limit: " + reason in field.help, path       # the operator is told why
    for path, bounds in guards.items():                          # kept from plug 1.3.2, and said so
        assert (bounds.get("min"), bounds.get("max")) == BOUNDS_1_3_2[field_of(path)], path
        assert "1.3.2" in bounds["reason"], path


@sibling
def test_the_six_guards_stand_only_where_ei_gives_no_range() -> None:
    for path in bound_overrides():
        if path != PLANAR_WINDOW:
            assert ei_key(path)["range"] is None, path
    # the planar window: the range of EI reaches 180, rule X34 keeps it below 90
    rng = ei_key(PLANAR_WINDOW)["range"]
    assert (rng["hi"], rng["hi_closed"]) == (180.0, True)
    (rule,) = [rule for rule in interface()["config"]["cross_field_rules"] if rule["id"] == "X34"]
    assert PLANAR_WINDOW in rule["keys"] and "must be below 90" in rule["rule"]


@sibling
def test_help_carries_the_ei_meaning_verbatim() -> None:
    """The meaning of every key stands, word for word, in the help of its
    field - each tick box of a list included. Only the second field of a
    two-field widget (the reference point, the "ask" box of the excluded
    sets) leaves it to the main field of the widget."""
    spec, keys, paths = form(), ei_keys(), paths_by_field()
    for path in paths.values():
        assert keys[path]["meaning"].strip(), path
    without = sorted(field for field, path in paths.items() if keys[path]["meaning"] not in spec.field(field).help)
    companions = companion_fields()
    assert companions == {"reference_xyz": "reference_mode", "stereonet_ask_exclusion": "stereonet_exclude_sets"}
    assert without == sorted(companions)
    for companion, main in companions.items():
        assert paths[companion] == paths[main]
        assert keys[paths[main]]["meaning"] in spec.field(main).help, main
    assert "read by no stage" in keys["facets.multiscale_radii_mult"]["meaning"]


def test_help_names_the_key_the_field_writes() -> None:
    """Every field of a config key says which key it is ("section.key: ..."),
    a tick box also which entry of the list; the second field of a two-field
    widget leaves that to its main field."""
    spec = form()
    companions = companion_fields()
    ticks = {field: choice for entry in adapter.ENTRIES for field, choice in entry.get("ticks", ())}
    for field, path in paths_by_field().items():
        if field in companions:
            continue
        named = "{0} [{1}]: ".format(path, ticks[field]) if field in ticks else path + ": "
        assert named in spec.field(field).help, field


#: the eight waivers of the default-mode form (GA1 sections 2.12 / 9.2)
WAIVER_KEYS = (
    "orientation_allow_unverified_outward",
    "facets_allow_input_sign_conflict",
    "ingest_allow_prefix_matching",
    "ingest_allow_legacy_resume",
    "ingest_allow_unverified_fingerprint",
    "ingest_allow_damaged_source_provenance",
    "facets_allow_legacy_normal_validity",
    "convexity_allow_unaudited_estimator",
)


def test_spot_checked_defaults() -> None:
    """A hand-typed spot check that needs no sibling. The values that are not
    the defaults of the engine are those of the Audited preset
    (configs/default_example.json: friction 34, fit on clean, overhang
    tolerance 5) and the choices of the plug (fixed K 3, downstream source
    auto)."""
    p = defaults_for("run")
    assert p["random_seed"] == 42
    assert p["facets_normal_radius_mult"] == 5.0
    assert p["facets_rg_angle_deg"] == 12.0
    assert p["facets_rg_knn"] == 12
    assert p["facets_rg_min_facet_points"] == 30
    assert p["facets_max_neighbors"] == "auto"
    assert p["joint_sets_k_mode"] == "auto"
    assert p["joint_sets_k_min"] == 1
    assert p["joint_sets_k_max"] == 8
    assert p["joint_sets_fixed_k"] == 3                 # shown under K mode fixed only
    assert (p["joint_sets_method_watson"], p["joint_sets_method_spherical_kmeans"],
            p["joint_sets_method_gmm"]) == (True, False, False)
    assert (p["joint_sets_crit_silhouette"], p["joint_sets_crit_elbow"], p["joint_sets_crit_ch"],
            p["joint_sets_crit_bootstrap"]) == (True, True, True, False)
    assert p["joint_sets_downstream_source"] == "auto"     # the first ticked method
    assert p["joint_sets_stability_bootstraps"] == 10
    assert p["joint_sets_bootstrap_restarts"] == 10
    assert p["joint_sets_kmeans_tol"] == 1e-6
    assert p["adopt"] == ""                           # empty = decide at the review
    assert p["reference_mode"] == "reference_point"
    assert p["reference_xyz"] is None                 # must be filled by the operator (V9: boxes, null = empty)
    assert p["edges_min_chain_length_m"] == 0.4
    assert all(p[k] is True for k in adapter.tick_fields("stereonet.wedge_edge_categories"))
    assert p["stereonet_exclude_sets"] == []
    assert p["stereonet_ask_exclusion"] is False
    assert p["kinematics_friction_deg"] == 34.0       # preset value; the engine itself defaults to 30
    assert p["kinematics_declared_joint_families"] == []
    assert p["kinematics_face_surface_families"] == []
    assert p["stereonet_face_override_dip_dipdir"] is None
    assert (p["hazard_grid_mode_face"], p["hazard_grid_mode_plan"]) == (True, True)
    assert p["point_density_radius_m"] == ""         # empty = propose at runtime
    assert all(p[k] is False for k in WAIVER_KEYS)
    assert p["to_stage"] == "06_hazard"              # CLI --to default
    assert p["batch_yes"] is False
    assert p["tag"] == ""
    # V1: the Audited preset is configs/default_example.json at 53e43ff (decision 5)
    assert p["joint_sets_fit_on"] == "clean"
    assert p["kinematics_overhang_tolerance_deg"] == 5.0
    assert p["kinematics_all_sets_are_joints"] is False
    assert p["kinematics_set_probability"] is True
    assert p["kinematics_direct_toppling"] is True
    assert p["stereonets_enabled"] is True
    assert p["slope_face"] == "local"


# --------------------------------------------------------------------------- #
# Labels and help
# --------------------------------------------------------------------------- #

#: {key: label} of every field of the 1.3.2 form
#: (git show 203cdcf:engines/geohazard/params_run.json; \u00a0 = no-break space, G3b)
LABELS_1_3_2 = {
    "to_stage": "Run up to stage",
    "reference_mode": "Orientation reference",
    "reference_xyz": "Reference point (E\u00a0N\u00a0Z)",
    "facets_use_input_normals": "Use the cloud's normals",
    "joint_sets_method_watson": "Watson method",
    "joint_sets_method_spherical_kmeans": "Spherical K-means",
    "joint_sets_method_gmm": "Gaussian mixture (GMM)",
    "joint_sets_k_mode": "K mode",
    "joint_sets_fixed_k": "Fixed K",
    "joint_sets_crit_silhouette": "Silhouette criterion",
    "joint_sets_crit_elbow": "Elbow criterion",
    "joint_sets_crit_ch": "Calinski-Harabasz criterion",
    "joint_sets_crit_bootstrap": "Bootstrap (slow)",
    "edges_min_chain_length_m": "Min chain length (m)",
    "stereonet_cat_jj": "Joint-joint wedges",
    "stereonet_cat_jf": "Joint-face wedges",
    "stereonet_cat_ff": "Face-face wedges",
    "stereonet_cat_ju": "Joint-unresolved",
    "stereonet_cat_fu": "Face-unresolved",
    "stereonet_cat_uu": "Unresolved-unresolved",
    "stereonet_exclude_sets": "Excluded sets",
    "stereonet_ask_exclusion": "Ask about exclusion",
    "kinematics_friction_deg": "Friction angle (deg)",
    "facets_normal_radius_mult": "Normal radius (x s)",
    "facets_max_neighbors": "PCA neighbour cap",
    "facets_multiscale_radii_mult": "Multi-scale radii (x s)",
    "facets_residual_mad_mult": "Residual MAD multiple",
    "facets_rg_angle_deg": "Region-growing angle (deg)",
    "facets_rg_knn": "kNN graph size",
    "facets_rg_min_facet_points": "Min facet points",
    "facets_sliver_planarity_rel": "Sliver planarity (relative)",
    "facets_joint_set_min_facets": "Min facets per joint set",
    "facets_max_undefined_pca_normal_fraction": "Undefined-normal fraction",
    "facets_input_normal_orientation": "Input normal orientation",
    "facets_invalid_input_normal_policy": "Invalid input normals",
    "facets_flip_normals": "Flip normals",
    "orientation_rotation_angle_deg": "Rotation to north (deg)",
    "orientation_min_reference_margin": "Min reference margin",
    "joint_sets_downstream_source": "Downstream source",
    "joint_sets_k_min": "Min K",
    "joint_sets_k_max": "Max K",
    "joint_sets_competitive_margin": "Competitive margin",
    "joint_sets_stability_bootstraps": "Bootstrap resamples",
    "joint_sets_bootstrap_restarts": "Restarts per bootstrap",
    "joint_sets_criteria_subsample": "Criteria subsample",
    "joint_sets_kmeans_n_init_min": "K-means++ min restarts",
    "joint_sets_kmeans_n_init_max": "K-means++ max restarts",
    "joint_sets_kmeans_tol": "K-means tolerance",
    "joint_sets_em_min_starts": "EM min starts",
    "joint_sets_em_max_starts": "EM max starts",
    "joint_sets_em_min_recoveries": "EM min recoveries",
    "joint_sets_em_final_window": "EM final window",
    "joint_sets_kappa_precision_deg": "Declared precision (deg)",
    "adopt": "Adopt (unattended runs)",             # V6, after the review (Mohammad, 2026-11-24)
    "kinematics_declared_joint_families": "Declared joint families",
    "kinematics_face_surface_families": "Face-surface families",
    "kinematics_interactive_role_tolerance_deg": "Role tolerance (deg)",
    "kinematics_face_parallel_candidate_deg": "Face-parallel angle (deg)",
    "stereonet_face_override_dip_dipdir": "Global face override",
    "stereonet_planar_dipdir_window_deg": "Planar window (deg)",
    "stereonet_toppling_strike_window_deg": "Toppling window (deg)",
    "stereonet_hinge_strike_window_deg": "Hinge strike window (deg)",
    "stereonet_hinge_max_plunge_deg": "Hinge max plunge (deg)",
    "kinematics_face_side_margin_deg": "Face-side margin (deg)",
    "kinematics_wedge_min_dihedral_deg": "Wedge min dihedral (deg)",
    "kinematics_wedge_intersection_tolerance_deg": "Wedge line tolerance (deg)",
    "kinematics_vertical_ambiguity_margin_deg": "Vertical margin (deg)",
    "kinematics_local_face_fallback": "Local face fallback",
    "sectors_mode": "Sector mode",
    "sectors_max_drift_deg": "Sector max drift (deg)",
    "sectors_local_face_radius_m": "Local face radius (m)",
    "edges_adjacency_tol_mult": "Adjacency tolerance (x s)",
    "edges_min_internormal_angle_deg": "Min inter-normal angle (deg)",
    "edges_min_edge_length_mult": "Min edge length (x s)",
    "edges_nms_enabled": "Suppress duplicate chains",
    "hazard_grid_cell_m": "Grid cell (m)",
    "hazard_grid_mode_face": "Face grid",
    "hazard_grid_mode_plan": "Plan grid",
    "hazard_min_cell_points": "Min cell points",
    "hazard_min_cell_resultant": "Min cell resultant",
    "hazard_set_spacing_gap_floor_m": "Spacing gap floor (m)",
    "hazard_set_spacing_min_facets": "Spacing min facets",
    "point_density_enabled": "Point density fields",
    "point_density_radius_m": "Density radius (m)",
    "point_density_radius_mult_spacing": "Density radius (x s)",
    "point_density_kernel": "Density kernel",
    "point_density_max_query_nodes": "Max query nodes",
    "stereonet_length_weighted": "Length-weighted stereonet",
    "stereonet_dpi": "Stereonet DPI",
    "hazard_dpi": "Hazard map DPI",
    "stereonet_save_pdf": "Stereonet PDFs",
    "hazard_save_pdf": "Hazard map PDFs",
    "random_seed": "Random seed",
    "orientation_allow_unverified_outward": "Allow unverified outward",
    "facets_allow_input_sign_conflict": "Allow input sign conflict",
    "ingest_allow_prefix_matching": "Column prefix matching",
    "ingest_allow_legacy_resume": "Resume without fingerprint",
    "ingest_allow_unverified_fingerprint": "Resume unverifiable input",
    "ingest_allow_damaged_source_provenance": "Accept damaged run card",
    "facets_allow_legacy_normal_validity": "Accept pre-N11 attributes",
    "convexity_estimator": "Convexity estimator",
    "convexity_allow_unaudited_estimator": "Allow unaudited estimator",
    "orientation_allow_legacy_up": "Allow legacy up",
    "facets_growth_order": "Growth order",
    "facets_allow_legacy_growth_order": "Allow legacy growth order",
    "joint_sets_em_mode": "EM mode",
    "joint_sets_allow_legacy_single_start": "Allow legacy single start",
    "edges_legacy_mode": "Legacy edges",
    "edges_allow_legacy_edges": "Allow legacy edges",
    "stereonet_min_chain_length_m": "Legacy 05 min chain (m)",
    "kinematics_legacy_mode": "Legacy kinematics",
    "kinematics_allow_legacy_kinematics": "Allow legacy kinematics",
    "hazard_legacy_mode": "Legacy hazard",
    "hazard_allow_legacy_hazard": "Allow legacy hazard",
    "batch_yes": "Run unattended (--yes)",          # V6 follow-up a (Mohammad, 2026-11-24)
    "tag": "Run tag",
}


@pytest.mark.parametrize("action", ACTIONS)
def test_every_label_is_short_and_plain(action: str) -> None:
    """G3c (B1): every label <= 28 characters, no "Section:" prefix."""
    for field in form(action):
        assert len(field.label) <= 28, (field.key, field.label)
        assert ": " not in field.label, (field.key, field.label)


def test_labels_of_plug_1_3_2_are_kept() -> None:
    spec = form()
    assert len(LABELS_1_3_2) == 116
    assert [key for key in LABELS_1_3_2 if key not in spec] == []           # every 1.3.2 field still exists
    assert {key: spec.field(key).label for key in LABELS_1_3_2} == LABELS_1_3_2


#: spec section 1.2, the "Frequently used" table: the names of the fields V1 adds there.
#: The other rows are fields of plug 1.3.2 or have a test of their own below; the
#: row "Stereonet DPI" (stereonets.dpi) is left out: that is the kept 1.3.2 label
#: of stereonet.dpi, and the form calls the new field "Edge-free stereonet DPI".
SPEC_NAMES = {
    "joint_sets_fit_on": "Fit joint sets on",
    "kinematics_all_sets_are_joints": "All sets are joints",
    "kinematics_set_probability": "Set probability",
    "kinematics_direct_toppling": "Direct toppling",
    "stereonets_enabled": "Edge-free stereonets",
}


def test_new_frequently_used_fields_carry_the_names_of_the_spec_table() -> None:
    spec = form()
    assert {key: spec.field(key).label for key in SPEC_NAMES} == SPEC_NAMES


def test_the_overhang_tolerance_carries_the_label_and_help_of_ga2_n1() -> None:
    field = form().field("kinematics_overhang_tolerance_deg")
    assert field.label == "Overhang tolerance (deg)"
    wanted = quoted_paragraph(GA2, "- **Help** (the wanted text goes here): ")
    assert wanted.startswith("Test faces leaning out up to this many degrees past vertical.")
    assert wanted.endswith("Engine default 0; the audited example uses 5.")
    assert field.help.startswith(wanted)


def test_the_slope_face_control_is_the_one_of_spec_1_3() -> None:
    field = form().field("slope_face")
    assert field.label == "Slope face used in the tests"
    assert field.type == "choice"
    assert field.choices == ("local", "global")
    assert field.default == "local"
    assert (field.label_for("local"), field.label_for("global")) == ("Local", "Global")   # the words of the help
    wanted = quoted_paragraph(SPEC, "- Help text (GA2 N3): ")
    assert wanted.startswith("Local (the audited default) follows the wall")
    assert wanted.endswith("are the same in both.")
    assert field.help == wanted


def test_the_face_side_margin_help_says_when_it_has_no_effect() -> None:
    assert "No effect when the overhang tolerance is above 0" in form().field("kinematics_face_side_margin_deg").help


def test_set_probability_and_direct_toppling_help_carry_the_fixed_wording() -> None:
    spec = form()
    assert ("robability of kinematic instability (orientation only), not a probability of failure"
            in spec.field("kinematics_set_probability").help)
    assert "inematic susceptibility, not stability" in spec.field("kinematics_direct_toppling").help


def test_the_friction_help_names_the_default_of_the_engine() -> None:
    field = form().field("kinematics_friction_deg")
    assert field.default == 34.0                         # the value of the presets
    assert "own default is 30;" in field.help


@sibling
def test_the_default_the_friction_help_names_is_the_one_of_ei() -> None:
    """EI's default of kinematics.friction_deg is null; its meaning says what
    null stands for. The number in the help is that one."""
    key = ei_key("kinematics.friction_deg")
    assert key["default"] is None
    (engine_default,) = re.findall(r"null = (\d+)", key["meaning"])
    (named,) = re.findall(r"own default is (\d+)", form().field(field_of("kinematics.friction_deg")).help)
    assert named == engine_default


def test_the_declared_precision_stops_below_the_upper_bound_of_the_engine() -> None:
    field = form().field("joint_sets_kappa_precision_deg")
    assert field.max is not None and field.max < 153.13


def test_the_multiscale_help_says_no_stage_reads_the_key() -> None:
    help_text = form().field("facets_multiscale_radii_mult").help
    assert "read by no stage" in help_text
    assert "the best planarity wins" not in help_text      # what plug 1.3.2 said


def test_batch_help_no_longer_lists_a_face_parallel_set_as_a_stop() -> None:
    help_text = form().field("batch_yes").help
    (stops,) = [sentence for sentence in help_text.split(". ") if "STOPS" in sentence]
    assert "face-parallel" not in stops
    assert "or an undecided face-parallel set." not in help_text      # the 1.3.2 wording


def test_the_fit_on_help_says_stage_03_then_runs_the_edge_detection() -> None:
    """Spec section 1.2: clean = edge-free facets; 03 then runs the edge
    detection of 04."""
    field = form().field("joint_sets_fit_on")
    assert "edge-free" in field.label_for("clean")
    assert "stage 03 then runs stage 04's edge detection" in field.help


def test_choices_and_help_kept_from_plug_1_3_2() -> None:
    spec = form()
    mode = spec.field("reference_mode")
    assert mode.choices == ("reference_point", "direction", "legacy_up")
    assert mode.label_for("legacy_up") == "Legacy up (reproduction)"
    assert spec.field("reference_xyz").help.startswith(       # V2 item 0b: the decided lead sentence
        "Three numbers: E N Z of a point in the open air in front of the face (or dx dy dz for a "
        "direction), in the cloud's own coordinates. ")
    assert spec.field("joint_sets_k_mode").choices == ("auto", "fixed")
    methods = adapter.tick_fields("joint_sets.methods")
    source = spec.field("joint_sets_downstream_source")
    assert source.choices == ("auto",) + tuple(methods.values())
    assert source.default == "auto"
    assert source.label_for("auto") == "Auto (first ticked method)"
    assert [source.label_for(choice) for choice in methods.values()] == [
        spec.field(field).label for field in methods]            # same words as the tick boxes
    for key in WAIVER_KEYS:
        field = spec.field(key)
        assert field.group.startswith("Advanced: ") and field.type == "bool" and field.default is False, key
        assert "WARNING" in field.help, key
    assert "its every K twice; hours on a wall" in spec.field("joint_sets_method_gmm").help
    assert "doubles stage 03" in spec.field("joint_sets_crit_bootstrap").help
    assert "stop here for big clouds; continue later" in spec.field("to_stage").help      # spec 1.2
    assert "STOPS" in spec.field("batch_yes").help
    assert spec.field("stereonet_ask_exclusion").help.startswith(
        "Also ask about exclusion at the set-role question (adds x = exclude). When ticked")
    excluded = spec.field("stereonet_exclude_sets").help
    for words in ("e.g. a row 0, 62, 135, 10 excludes set 0", "A row without a set id is an axial target",
                  "No row = [-1] is written"):
        assert words in excluded, words


# --------------------------------------------------------------------------- #
# Visibility
# --------------------------------------------------------------------------- #

#: the fields plug 1.3.2 hid under the Legacy preset
#: (AUDITED_ONLY in git show 203cdcf:engines/geohazard/adapter.py)
AUDITED_ONLY_1_3_2 = (
    "joint_sets_method_watson", "joint_sets_method_spherical_kmeans", "joint_sets_method_gmm",
    "joint_sets_crit_silhouette", "joint_sets_crit_elbow", "joint_sets_crit_ch",
    "joint_sets_crit_bootstrap",
    "stereonet_cat_jj", "stereonet_cat_jf", "stereonet_cat_ff", "stereonet_cat_ju",
    "stereonet_cat_fu", "stereonet_cat_uu",
    "stereonet_exclude_sets", "stereonet_ask_exclusion",
    "kinematics_declared_joint_families", "kinematics_face_surface_families",
    "kinematics_interactive_role_tolerance_deg",
    "joint_sets_downstream_source", "joint_sets_competitive_margin", "joint_sets_criteria_subsample",
    "joint_sets_kmeans_n_init_min", "joint_sets_kmeans_n_init_max", "joint_sets_kmeans_tol",
    "joint_sets_em_min_starts", "joint_sets_em_max_starts", "joint_sets_em_min_recoveries",
    "joint_sets_em_final_window", "joint_sets_kappa_precision_deg",
    "hazard_set_spacing_gap_floor_m", "hazard_set_spacing_min_facets",
    "convexity_estimator", "convexity_allow_unaudited_estimator",
)
#: ... and the ones V1 adds (brief item 3): fit_on (X24), all sets are joints
#: (X21), the overhang tolerance (X35), the slope-face control and its three
#: fields, set probability and direct toppling with their options
AUDITED_ONLY_V1 = (
    "joint_sets_fit_on",
    "kinematics_all_sets_are_joints",
    "kinematics_overhang_tolerance_deg",
    "slope_face",
    "kinematics_set_probability", "kinematics_set_probability_min_facets",
    "kinematics_set_probability_n_theta", "kinematics_set_probability_n_azimuth",
    "kinematics_direct_toppling", "kinematics_direct_toppling_lateral_deg",
    "sectors_local_face_radius_m", "sectors_min_local_face_points", "kinematics_local_face_fallback",
)
AUDITED_ONLY = AUDITED_ONLY_V1 + AUDITED_ONLY_1_3_2
SLOPE_FACE_FIELDS = ("sectors_local_face_radius_m", "sectors_min_local_face_points", "kinematics_local_face_fallback")


@pytest.mark.parametrize("action", ACTIONS)
def test_visibility_rules_are_the_gates_of_the_adapter(action: str) -> None:
    """The adapter writes a field only while the form shows it, so its gate
    table must be the visible_when rules of the file, controller defaults
    included."""
    spec = form(action)
    rules = {}
    for field in spec:
        if field.visible_when is None:
            continue
        if field.visible_when.field == "preset":     # the virtual field (A4): an old params.json = audited
            rules[field.key] = ("preset", "audited", tuple(field.visible_when.values))
            continue
        controller = spec.field(field.visible_when.field)
        rules[field.key] = (controller.key, controller.default, tuple(field.visible_when.values))
    assert rules == adapter._GATES


def test_the_legacy_group_shows_under_the_legacy_preset_only() -> None:
    """The five presence-sensitive legacy keys (a default stage 06 stops when
    one is given) show only while "Legacy hazard" is ticked as well."""
    spec = form()
    switch = field_of("hazard.legacy_mode")
    behind_the_switch = {field_of(path) for path, how in adapter.TABLE["presence_sensitive"].items()
                         if how == "when_shown"}
    legacy = [field.key for field in spec.fields_in(LEGACY_GROUP)]
    assert len(behind_the_switch) == 5 and behind_the_switch <= set(legacy)
    assert spec.field(switch).default is False
    for key in legacy:
        ticked = {switch: True} if key in behind_the_switch else {}
        assert spec.is_visible(key, {"preset": "legacy_aug2026", **ticked}), key
        assert not spec.is_visible(key, {"preset": "audited", **ticked}), key
        assert not spec.is_visible(key, {"preset": "working_set", **ticked}), key
        if key in behind_the_switch:
            assert not spec.is_visible(key, {"preset": "legacy_aug2026"}), key
            assert not spec.is_visible(key, {"preset": "legacy_aug2026", switch: False}), key
        else:
            assert spec.is_visible(key, {"preset": "legacy_aug2026", switch: False}), key


def test_audited_only_fields_hide_under_legacy_and_show_under_audited_and_working_set() -> None:
    spec = form()
    assert len(set(AUDITED_ONLY)) == len(AUDITED_ONLY) == 13 + 33
    for key in AUDITED_ONLY:
        shown = shown_with(spec, key)                # e.g. set probability ticked for its three options
        assert spec.is_visible(key, {"preset": "audited", **shown}), key
        assert spec.is_visible(key, {"preset": "working_set", **shown}), key
        assert not spec.is_visible(key, {"preset": "legacy_aug2026", **shown}), key


def test_no_other_field_depends_on_the_preset() -> None:
    spec, paths = form(), paths_by_field()
    scopes = {field.key: preset_scope(spec, field.key) for field in spec}
    audited = {key for key, scope in scopes.items() if scope == {"audited", "working_set"}}
    legacy = {key for key, scope in scopes.items() if scope == {"legacy_aug2026"}}
    assert all(scope is None for key, scope in scopes.items() if key not in audited | legacy)
    # the two options of the bootstrap criterion hide with their tick box, as in 1.3.2
    assert audited == set(AUDITED_ONLY) | {"joint_sets_stability_bootstraps", "joint_sets_bootstrap_restarts"}
    # the Legacy group, where the local-face switch of the engine sits since V2 item 0c
    # (false is refused outside legacy kinematics; the Audited form has the slope-face control)
    assert legacy == {field.key for field in spec.fields_in(LEGACY_GROUP)}
    assert "sectors_use_local_face_for_tests" in legacy
    assert {paths[key] for key in legacy} == set(adapter.LEGACY_ONLY_KEYS)


def test_all_sets_are_joints_hides_the_face_surface_family_list() -> None:
    """Rule X20: the engine refuses both together."""
    spec = form()
    for preset in ("audited", "working_set"):
        assert spec.is_visible("kinematics_face_surface_families",
                               {"preset": preset, "kinematics_all_sets_are_joints": False})
        assert not spec.is_visible("kinematics_face_surface_families",
                                   {"preset": preset, "kinematics_all_sets_are_joints": True})


def test_slope_face_global_hides_its_three_fields() -> None:
    spec = form()
    for preset in ("audited", "working_set"):
        for key in SLOPE_FACE_FIELDS:
            assert spec.is_visible(key, {"preset": preset, "slope_face": "local"}), key
            assert spec.is_visible(key, {"preset": preset}), key                 # Local is the default
            assert not spec.is_visible(key, {"preset": preset, "slope_face": "global"}), key
    for key in SLOPE_FACE_FIELDS + ("slope_face",):                             # nothing of it under Legacy
        assert not spec.is_visible(key, {"preset": "legacy_aug2026", "slope_face": "local"}), key


def test_each_preset_shows_its_own_fields() -> None:
    """With the values of a preset in the form, as the shell shows it after
    the preset is chosen."""
    spec = form()
    legacy_group = [field.key for field in spec.fields_in(LEGACY_GROUP)]
    legacy = preset_params("legacy_aug2026")
    assert all(spec.is_visible(key, legacy) for key in legacy_group)         # the preset ticks "Legacy hazard"
    assert not any(spec.is_visible(key, legacy) for key in AUDITED_ONLY)
    for name in ("audited", "working_set"):
        values = preset_params(name)
        assert not any(spec.is_visible(key, values) for key in legacy_group), name
    face_list = "kinematics_face_surface_families"
    assert spec.is_visible(face_list, preset_params("audited"))
    assert not spec.is_visible(face_list, preset_params("working_set"))      # it ticks "All sets are joints"
