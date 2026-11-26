"""geohazard plug - the presets: the shell's loader, equivalence with the example configs, what each preset writes.

Split out of tests/test_geohazard_adapter.py in session V1 (2026-11-22); the shared
helpers live in tests/geohazard_support.py.

presets_run.json is generated (tools/gen_params.py) from the two example configs
of the checked-out pipeline plus the overlay's metadata: 'audited' =
configs/default_example.json, 'legacy_aug2026' = configs/legacy_reproduction.json,
'working_set' = audited + the three methods + all sets are joints. Facts about
the engine are read from its interface description (EI,
<pipeline>/docs/engine_interface.json) or from the generated table
(adapter.TABLE); a test that needs the sibling checkout carries the ``sibling``
mark and is skipped without it.
"""

from __future__ import annotations

import functools
import json
import re
import sys
from pathlib import Path

import pytest

from lithocloud.core import load_manifest, load_params, load_presets

from geohazard_support import *  # noqa: F401,F403  (the shared names; see its __all__)
from geohazard_support import adapter


@pytest.fixture()
def engine():
    return load_manifest(ENGINE_DIR)


ACTIONS = ("run", "redo_stage")
PRESET_NAMES = ("audited", "legacy_aug2026", "working_set")
AUDITED, LEGACY, WORKING_SET = PRESET_NAMES
#: the presets by mode, from the generated table
DEFAULT_MODE_PRESETS = tuple(name for name, mode in adapter.PRESET_MODES.items() if mode == "default")
LEGACY_MODE_PRESETS = tuple(name for name, mode in adapter.PRESET_MODES.items() if mode == "legacy")

#: the example config of the checked-out pipeline each preset is generated from
PRESET_EXAMPLES = {AUDITED: "default_example.json", LEGACY: "legacy_reproduction.json"}
#: what the Working set adds to Audited (the brief, item 5)
METHODS = "joint_sets.methods"
ALL_JOINTS = "kinematics.all_sets_are_joints"

#: orientation.reference as the operator gives it in these tests
OPERATOR_REFERENCE = {"reference_point": [float(part) for part in REFERENCE]}

#: the proposed text of GA1 section 9b.2, presets_run.json row (a test compares it with the document)
LEGACY_WARNING = (
    "Reproduces the August 2026 results; not for new analyses. In them an undefined test counts "
    "as 'not feasible' (undefined is not safe), the convex / concave panels keep the published "
    "titles 'forward hazard candidates' / 'failure scars' instead of the forward-hazard / "
    "back-analysis readings, and there is no set probability or direct-toppling screen. For the "
    "published walls also tick 'Use the cloud's normals'."
)
GA1 = REPO_ROOT / "docs" / "specs" / "geohazard-gap-analysis-d338a77.md"


# -- helpers -------------------------------------------------------------------- #


@functools.lru_cache(maxsize=None)
def _spec(action: str = "run"):
    return spec_for(action)


def _raw_presets() -> dict:
    """presets_run.json as written: {name: {"label", "warning"?, "values"}}."""
    return json.loads(PRESETS_FILE.read_text(encoding="utf-8"))["presets"]


def _example(preset: str) -> dict:
    """The example config of the checked-out pipeline behind *preset* (sibling only)."""
    return json.loads((PIPELINE_DIR / "configs" / PRESET_EXAMPLES[preset]).read_text(encoding="utf-8"))


def _flat(config: dict) -> dict:
    """{'section.key': value} of a nested config, a top-level key bare: the
    paths of the interface description."""
    flat: dict = {}
    for section, body in config.items():
        if isinstance(body, dict):
            flat.update({"{0}.{1}".format(section, key): value for key, value in body.items()})
        else:
            flat[section] = body
    return flat


def _same(left, right) -> bool:
    """Equal as JSON values: a tuple equals a list and 5 equals 5.0, but true /
    false never equal 1 / 0."""
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left == right
    if isinstance(left, (list, tuple)) and isinstance(right, (list, tuple)):
        return len(left) == len(right) and all(_same(a, b) for a, b in zip(left, right))
    if isinstance(left, dict) and isinstance(right, dict):
        return set(left) == set(right) and all(_same(left[key], right[key]) for key in left)
    if isinstance(left, (list, tuple, dict)) or isinstance(right, (list, tuple, dict)):
        return False
    return left == right


def _differences(left: dict, right: dict) -> dict:
    """{key: (left, right)} wherever two flat dicts differ (see _same)."""
    return {
        key: (left.get(key, "<absent>"), right.get(key, "<absent>"))
        for key in sorted(set(left) | set(right))
        if key not in left or key not in right or not _same(left[key], right[key])
    }


def _form(preset: str, action: str = "run", **overrides) -> dict:
    """What the shell sends for *preset*, with the reference point filled where
    the preset leaves it to the operator (the default-mode presets)."""
    if adapter.PRESET_MODES[preset] == "default":
        overrides = {"reference_xyz": REFERENCE, **overrides}
    return preset_params(preset, action, **overrides)


def _built(preset: str, action: str = "run", **overrides) -> dict:
    return adapter.build_config_overrides(_form(preset, action, **overrides))


def _config_module():
    """The sibling's config module, imported without writing bytecode into the
    read-only checkout."""
    before = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        return _pipeline_config_module()
    finally:
        sys.dont_write_bytecode = before


def _loaded(folder: Path, config: dict):
    """*config* through the pipeline's own strict loader (SystemExit on a refusal)."""
    path = Path(folder) / "config_overrides.json"
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    return _config_module().PipelineConfig.from_json(path)


def _held(cfg, path: str):
    """The value a loaded PipelineConfig holds for an interface path."""
    section, _dot, key = path.rpartition(".")
    return getattr(getattr(cfg, section), key) if section else getattr(cfg, key)


def _refused_paths(error: SystemExit) -> list:
    """The key each error line of a loader refusal starts with (the indented
    lines between the 'invalid configuration file' header and the closing note)."""
    lines = [line.strip() for line in str(error.code).splitlines() if line.startswith("  ")]
    return [line.split(":")[0].split(" ")[0] for line in lines]


def _cross_field_rule(rule_id: str) -> dict:
    (rule,) = [rule for rule in interface()["config"]["cross_field_rules"] if rule["id"] == rule_id]
    return rule


def _paths_of(field: str) -> set:
    """The config paths a form field writes (entries and controls of the generated table)."""
    paths = set()
    for entry in adapter.ENTRIES:
        fields = {entry["field"]} if "field" in entry else set()
        fields.update(name for name, _choice in entry.get("ticks", ()))
        fields.update(entry.get("fields", {}).values())
        if "ask" in entry:
            fields.add(entry["ask"]["field"])
        if field in fields:
            paths.add(entry["path"])
    for control in adapter.CONTROLS:
        if control["field"] == field:
            for values in control["writes"].values():
                paths.update(values)
    return paths


def _preset_scope(field: str):
    """The presets under which *field* can be shown, following its controller
    chain (adapter._GATES); None = under every preset."""
    seen = set()
    while field in adapter._GATES and field not in seen:
        seen.add(field)
        controller, _default, live = adapter._GATES[field]
        if controller == adapter.PRESET_KEY:
            return frozenset(live)
        field = controller
    return None


def _shown(field: str) -> dict:
    """Controller values that show *field* under a preset of its own mode (its
    controller chain below the preset)."""
    values: dict = {}
    while field in adapter._GATES:
        controller, _default, live = adapter._GATES[field]
        if controller == adapter.PRESET_KEY:
            break
        values[controller] = live[0]
        field = controller
    return values


def _other_text(field):
    """A valid, non-default value for a text, row or box field, by the widget of its entry
    (session V9: rows for a record list, numbers for a tuple)."""
    (entry,) = [entry for entry in adapter.ENTRIES if entry.get("field") == field.key]
    if entry["widget"] == "records":
        text = [{"id": 1, "dip": 45.0, "dip_direction": 90.0, "tolerance_deg": 10.0}]
    elif entry["widget"] == "number_tuple":
        text = [70.0, 135.0]
    elif entry["widget"] == "numbers":
        text = "10, 20"
    elif entry["widget"] == "optional_number":
        low, _low_closed, high, _high_closed = entry.get("bounds") or (None, True, None, True)
        if low is not None and high is not None:
            number = (low + high) / 2
        else:
            number = low + 1 if low is not None else (high - 1 if high is not None else 1)
        text = adapter.number_text(int(number) if entry.get("integer") else float(number))
    else:
        raise AssertionError("no test value for the {0} widget of {1}".format(entry["widget"], field.key))
    assert text != field.default, field.key
    return text


def _non_default(field):
    """A valid value for *field* that differs from its params default."""
    if field.type == "bool":
        return not field.default
    if field.type == "choice":
        return [choice for choice in field.choices if choice != field.default][-1]
    if field.type in ("str", "record_list", "number_tuple"):
        return _other_text(field)
    for value in (field.min, field.max, field.default + 1):
        if value is not None and value != field.default:
            return type(field.default)(value)
    raise AssertionError(field.key)


#: Audited-only fields: the gate is the preset controller with the default-mode
#: presets (adapter._GATES, adapter.PRESET_MODES) ...
AUDITED_ONLY_DIRECT = tuple(
    field for field, (controller, _default, live) in adapter._GATES.items()
    if controller == adapter.PRESET_KEY and set(live) == set(DEFAULT_MODE_PRESETS)
)
#: ... and the fields gated through one of them (hidden with their controller)
AUDITED_ONLY_BEHIND = tuple(
    field for field in adapter._GATES
    if field not in AUDITED_ONLY_DIRECT and _preset_scope(field) == frozenset(DEFAULT_MODE_PRESETS)
)
AUDITED_ONLY = AUDITED_ONLY_DIRECT + AUDITED_ONLY_BEHIND
#: the fields of the Legacy group: shown under the legacy-mode presets only
LEGACY_FIELDS = tuple(
    field for field in adapter._GATES if _preset_scope(field) == frozenset(LEGACY_MODE_PRESETS)
)

#: AUDITED_ONLY of plug 1.3.2 (adapter.py at 203cdcf): 'the existing ones' of the brief, item 3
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


# =========================================================================== #
# presets_run.json: the file, both actions
# =========================================================================== #


@pytest.mark.parametrize("action", ACTIONS)
def test_the_presets_file_passes_the_shells_own_loader(engine, action: str) -> None:
    declared = engine.action(action)
    assert declared.presets == "presets_run.json"
    presets = load_presets(engine.presets_path(declared), load_params(engine.params_path(declared)),
                           engine="geohazard", action=action)
    assert presets.names == ("audited", "legacy_aug2026", "working_set")
    assert presets.default == "audited"
    assert [(preset.label, preset.warning) for preset in presets] == [
        ("Audited (default)", ""),
        ("Legacy reproduction (Aug 2026)", LEGACY_WARNING),
        ("Working set", ""),
    ]


def test_the_adapter_knows_the_same_presets() -> None:
    """The generated table names the presets of presets_run.json, each with its mode."""
    assert adapter.PRESET_MODES == {"audited": "default", "legacy_aug2026": "legacy", "working_set": "default"}
    assert tuple(adapter.PRESET_MODES) == tuple(_raw_presets()) == PRESET_NAMES
    assert adapter.DEFAULT_PRESET == "audited"


def test_the_legacy_warning_is_the_text_ga1_proposes() -> None:
    """GA1 section 9b.2, the presets_run.json row: the warning is its 'proposed
    text' - the old warning plus the three legacy facts."""
    section = GA1.read_text(encoding="utf-8").split("#### 9b.2", 1)[1].split("#### 9b.3", 1)[0]
    (row,) = [line for line in section.splitlines() if line.startswith("| presets_run.json")]
    cells = [cell.strip() for cell in row.strip().strip("|").split("|")]
    assert len(cells) == 4                       # file:line | current text | conflicts with | proposed text
    current, proposed = cells[1], cells[3]
    assert current[0] == current[-1] == proposed[0] == proposed[-1] == '"'
    current, proposed = current[1:-1], proposed[1:-1]

    assert _raw_presets()[LEGACY]["warning"] == proposed == LEGACY_WARNING
    assert proposed != current
    for fact in ("an undefined test counts as 'not feasible'",
                 "the published titles 'forward hazard candidates' / 'failure scars'",
                 "no set probability or direct-toppling screen"):
        assert fact in proposed and fact not in current, fact


def test_engine_yaml_names_53e43ff_as_the_source_of_the_presets() -> None:
    lines = (ENGINE_DIR / "engine.yaml").read_text(encoding="utf-8").splitlines()
    start = next(index for index, line in enumerate(lines) if line.startswith("# source:"))
    comment = []
    for line in lines[start:]:
        if not line.startswith("#"):
            break
        comment.append(line.lstrip("#").strip())
    source = " ".join(comment)
    assert "configs/*.json" in source
    commits = [token for token in re.findall("[0-9a-f]{7,40}", source) if any(char.isdigit() for char in token)]
    assert commits == ["53e43ff"]                # one pin, and not the dd806ff of plug 1.3.2


@pytest.mark.parametrize("action", ACTIONS)
def test_every_preset_named_in_a_visible_when_exists(action: str) -> None:
    spec = _spec(action)
    names = load_presets(PRESETS_FILE, spec).names
    rules = {field.visible_when.values for field in spec
             if field.visible_when is not None and field.visible_when.field == "preset"}
    used = {value for values in rules for value in values}
    assert used == {"audited", "legacy_aug2026", "working_set"}
    assert used <= set(names)
    # a field belongs to the default-mode presets or to the legacy ones, never to a mix
    assert {frozenset(values) for values in rules} == {
        frozenset(DEFAULT_MODE_PRESETS), frozenset(LEGACY_MODE_PRESETS)}


# -- the form defaults are the audited preset ------------------------------------- #


@pytest.mark.parametrize("action", ACTIONS)
def test_the_audited_preset_is_the_form_defaults(action: str) -> None:
    """Choosing 'audited' changes nothing in a fresh form: its values ARE the defaults."""
    chosen = preset_params(AUDITED, action)
    assert chosen.pop("preset") == AUDITED
    assert _differences(chosen, defaults_for(action)) == {}
    # ... each value the file names is that field's own default in the params file
    spec = _spec(action)
    written = _raw_presets()[AUDITED]["values"]
    assert written
    assert _differences(written, {key: spec.field(key).default for key in written}) == {}


def _choose(spec, presets, name: str) -> dict:
    """The form after a preset is chosen (ParamForm.set_values of its values):
    the named fields take the preset's values, every other field its params
    default - whatever the form held before."""
    return spec.validate(dict(presets.get(name).values))


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("other", [LEGACY, WORKING_SET])
def test_choosing_audited_again_restores_every_default(action: str, other: str) -> None:
    spec = _spec(action)
    presets = load_presets(PRESETS_FILE, spec, engine="geohazard", action=action)
    defaults = spec.defaults()
    moved = _differences(_choose(spec, presets, other), defaults)
    assert moved                                              # the other preset does move the form ...
    assert set(moved) <= set(presets.get(other).values)       # ... through the values it names
    assert _differences(_choose(spec, presets, AUDITED), defaults) == {}


# -- what the presets hold ------------------------------------------------------ #


@pytest.mark.parametrize(("preset", "field", "value"), [
    ("audited", "joint_sets_fit_on", "clean"),
    ("audited", "kinematics_overhang_tolerance_deg", 5.0),
    ("audited", "kinematics_all_sets_are_joints", False),
    ("audited", "kinematics_set_probability", True),
    ("audited", "kinematics_direct_toppling", True),
    ("audited", "stereonets_enabled", True),
    ("legacy_aug2026", "stereonets_enabled", False),
])
def test_what_the_presets_set(preset: str, field: str, value) -> None:
    """The brief, item 5: Audited = the example with fit_on clean, the overhang
    tolerance 5 and the four keys at engine default; Legacy turns the
    edge-free stereonets off."""
    values = _raw_presets()[preset]["values"]
    assert field in values
    assert _same(values[field], value), (values[field], value)


@sibling
def test_the_four_other_new_audited_keys_are_at_the_engine_default() -> None:
    """The brief, item 5, against the interface description: fit_on clean and
    the overhang tolerance 5 are the example's own choices (not the engine
    default); all sets are joints, set probability, direct toppling and the
    edge-free stereonets are sent at the engine default."""
    sent = _flat(_built(AUDITED))
    for path in ("joint_sets.fit_on", "kinematics.overhang_tolerance_deg"):
        assert not _same(sent[path], ei_key(path)["default"]), path
    for path in (ALL_JOINTS, "kinematics.set_probability", "kinematics.direct_toppling", "stereonets.enabled"):
        assert _same(sent[path], ei_key(path)["default"]), path


def test_the_default_mode_presets_leave_the_reference_to_the_operator() -> None:
    """Spec 1.4: orientation.reference stays the operator's; only the Legacy
    preset sets it - the legacy_up token, no point."""
    fields = adapter._entry("orientation.reference")["fields"]
    presets = _raw_presets()
    for name in DEFAULT_MODE_PRESETS:
        assert not set(fields.values()) & set(presets[name]["values"]), name
    assert presets[LEGACY]["values"][fields["mode"]] == "legacy_up"
    assert fields["xyz"] not in presets[LEGACY]["values"]


def test_the_working_set_is_audited_plus_the_three_methods_and_all_sets_are_joints() -> None:
    presets = _raw_presets()
    ticks = adapter.tick_fields(METHODS)
    assert len(ticks) == 3
    added = {**{field: True for field in ticks}, field_of(ALL_JOINTS): True}
    assert _differences(presets[WORKING_SET]["values"], {**presets[AUDITED]["values"], **added}) == {}
    # nothing else differs in the form the shell sends either
    audited, working = preset_params(AUDITED), preset_params(WORKING_SET)
    moved = {key for key in audited if key != "preset" and not _same(audited[key], working[key])}
    assert moved == {key for key, value in added.items() if not _same(audited[key], value)}
    assert field_of(ALL_JOINTS) in moved and len(moved) == 3      # watson is ticked in both


def test_what_the_working_set_builds() -> None:
    config = _built(WORKING_SET)
    methods = list(adapter.tick_fields(METHODS).values())         # the table keeps the engine's order
    assert len(methods) == 3
    assert config["joint_sets"]["methods"] == methods
    assert config["joint_sets"]["downstream_source"] == "watson" == methods[0]
    assert config["kinematics"]["all_sets_are_joints"] is True
    assert "face_surface_families" not in config["kinematics"]
    # against Audited, these three keys and nothing else
    audited, working = _flat(_built(AUDITED)), _flat(config)
    assert set(_differences(audited, working)) == {
        METHODS, ALL_JOINTS, "kinematics.face_surface_families"}
    # rows left in the hidden family list are not sent (the engine refuses both together, rule X20)
    assert _built(WORKING_SET, kinematics_face_surface_families="3 70 200 15") == config


@sibling
def test_the_working_set_sends_the_engines_three_methods_in_its_order() -> None:
    choices = ei_key(METHODS)["choices"]
    assert len(choices) == 3
    config = _built(WORKING_SET)
    assert config["joint_sets"]["methods"] == choices
    assert config["joint_sets"]["downstream_source"] == choices[0] == "watson"


# -- equivalence with the two example configs (the decision: field for field) ---- #


@sibling
@pytest.mark.parametrize("preset", sorted(PRESET_EXAMPLES))
def test_each_preset_builds_its_example_config_field_for_field(preset: str) -> None:
    """Every key the example file sets is sent with the same value (Audited:
    orientation.reference is the operator's; a null in the file = not sent),
    and every EXTRA key the adapter writes is that key's default in the
    interface description - so the run is the example's, semantically."""
    example = _flat(_example(preset))
    sent = _flat(_built(preset))
    operators = {"orientation.reference"} if preset == AUDITED else set()

    for path, value in example.items():
        if path in operators:
            assert value is None                      # the file leaves it to the operator
            assert _same(sent[path], OPERATOR_REFERENCE)
        elif value is None:
            assert path not in sent, (path, sent.get(path))
        else:
            assert path in sent, path
            assert _same(sent[path], value), (path, sent[path], value)
    extra = sorted(set(sent) - set(example))
    assert extra                                      # the adapter writes its form explicitly
    for path in extra:
        default = ei_key(path)["default"]
        assert _same(sent[path], default), (path, sent[path], default)


def _translated(config: dict) -> dict:
    """The form values with which the adapter writes *config*: each key through
    adapter.to_form, as the generator builds a preset."""
    values: dict = {}
    for path, value in _flat(config).items():
        values.update(adapter.to_form(adapter._entry(path), value))
    return values


@sibling
@pytest.mark.parametrize("preset", PRESET_NAMES)
def test_the_generated_preset_values_are_the_example_file_through_to_form(preset: str) -> None:
    if preset == WORKING_SET:
        values = _translated(_example(AUDITED))
        values.update(adapter.to_form(adapter._entry(METHODS), ei_key(METHODS)["choices"]))
        values.update(adapter.to_form(adapter._entry(ALL_JOINTS), True))
    else:
        values = _translated(_example(preset))
    assert values
    assert _differences(_raw_presets()[preset]["values"], values) == {}


# -- the engine's own loader ----------------------------------------------------- #

#: case -> (preset, what the operator changes in the form, what that changes in the config)
LOADER_CASES = {
    "audited": (AUDITED, {}, {}),
    "legacy": (LEGACY, {}, {}),
    "legacy_input_normals": (LEGACY, {"facets_use_input_normals": True}, {"facets.use_input_normals": True}),
    "working_set": (WORKING_SET, {}, {}),
    "working_set_batch_adopt": (WORKING_SET, {"batch_yes": True, "adopt": "selected_valid"},
                                {"joint_sets.adopt": "selected_valid"}),
}


@sibling
@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("case", list(LOADER_CASES))
def test_the_strict_loader_accepts_the_preset_configs(tmp_path: Path, capsys, case: str, action: str) -> None:
    preset, changed, expected_changes = LOADER_CASES[case]
    config = _built(preset, action, **changed)
    assert "assume_yes" not in config                 # batch mode is the --yes flag, never a key
    cfg = _loaded(tmp_path, config)
    printed = capsys.readouterr()
    assert "WARNING" not in printed.out + printed.err
    assert "deprecated" not in (printed.out + printed.err).lower()

    # the loaded config holds what the preset's example file sets (and what the case changes)
    expected = _flat(_example(AUDITED if preset == WORKING_SET else preset))
    if preset == WORKING_SET:
        expected.update({METHODS: ei_key(METHODS)["choices"], ALL_JOINTS: True})
    if preset in DEFAULT_MODE_PRESETS:
        expected["orientation.reference"] = OPERATOR_REFERENCE
    expected.update(expected_changes)
    for path, value in expected.items():
        assert _same(_held(cfg, path), value), (path, _held(cfg, path), value)

    if preset in DEFAULT_MODE_PRESETS:
        assert cfg.orientation.reference == {"reference_point": [607760.0, 5047840.0, -10.0]}
        assert (cfg.joint_sets.em_mode, cfg.kinematics.legacy_mode) == ("multi_start", False)
        assert (cfg.joint_sets.fit_on, cfg.kinematics.overhang_tolerance_deg) == ("clean", 5.0)
    else:
        assert cfg.orientation.reference == "legacy_up"
        assert cfg.orientation.allow_legacy_up and cfg.orientation.allow_unverified_outward
        assert (cfg.facets.growth_order, cfg.joint_sets.em_mode) == ("legacy", "legacy_single_start")
        assert cfg.edges.legacy_mode and cfg.kinematics.legacy_mode and cfg.hazard.legacy_mode
        assert cfg.stereonet.min_chain_length_m == 0.4 and cfg.joint_sets.adopt == "selected_valid"
        assert cfg.facets.use_input_normals is (case == "legacy_input_normals")
        assert cfg.stereonets.enabled is False
    if preset == WORKING_SET:
        assert len(cfg.joint_sets.methods) == 3 and cfg.joint_sets.downstream_source == "watson"
        assert cfg.kinematics.all_sets_are_joints is True
        assert cfg.joint_sets.adopt == ("selected_valid" if case == "working_set_batch_adopt" else None)


@sibling
def test_the_loader_prints_a_warning_for_a_deprecated_alias(tmp_path: Path, capsys) -> None:
    """The control of the test above: the line a preset config must not cause is
    printed where that test looks for it."""
    aliases = [key for key in interface()["config"]["retired_keys"] if key["kind"] == "deprecated_alias"]
    assert aliases
    for alias in aliases:
        _loaded(tmp_path, alias["probe"])
        printed = capsys.readouterr()
        assert alias["message"] in printed.out + printed.err
        assert "WARNING" in alias["message"] and "deprecated" in alias["message"]


@sibling
def test_the_loader_refuses_the_working_set_with_the_legacy_switch(tmp_path: Path) -> None:
    """Why the Audited-only fields must be hidden and unwritten under Legacy:
    what the Working set sends, with kinematics.legacy_mode and its waiver
    switched on, is refused by the engine in four lines."""
    switch = ("kinematics.legacy_mode", "kinematics.allow_legacy_kinematics")
    config = _built(WORKING_SET)
    for path in switch:
        assert path in adapter.LEGACY_ONLY_KEYS and ei_key(path)["type"] == "bool"
        section, _dot, key = path.partition(".")
        assert key not in config[section]             # the Working set itself never sends it
        config[section][key] = True
    with pytest.raises(SystemExit) as info:
        _loaded(tmp_path, config)
    refused = _refused_paths(info.value)
    assert sorted(refused) == sorted([
        "kinematics.all_sets_are_joints", "joint_sets.fit_on",
        "stereonet.wedge_edge_categories", "kinematics.overhang_tolerance_deg",
    ])
    for rule_id in ("X21", "X24", "X27", "X35"):      # the engine's own rules behind the four lines
        assert _cross_field_rule(rule_id)["message"] in str(info.value.code), rule_id
    # ... and the Legacy preset sends none of the four, whatever their hidden fields hold
    lingering = {key: value for key, value in preset_params(WORKING_SET).items() if key in AUDITED_ONLY}
    legacy = _built(LEGACY, **lingering)
    assert not set(refused) & set(_flat(legacy))
    _loaded(tmp_path, legacy)                         # accepted


#: the forms the adopt help names, each with the method set-up the loader accepts it in
#: (EI cross-field rules X15 - the method is listed - and X16 - it is the downstream source)
ADOPT_FORMS = {
    "selected_valid": ({}, "selected_valid"),
    "K": ({}, '{"K": 3}'),
    "method_K-watson": ({}, '{"method": "watson", "K": 3}'),
    "method_criterion-watson": ({}, '{"method": "watson", "criterion": "silhouette_axial"}'),
    "method_K-kmeans": ({"joint_sets_method_spherical_kmeans": True,
                         "joint_sets_downstream_source": "spherical_kmeans"},
                        '{"method": "spherical_kmeans", "K": 4}'),
    "method_K-gmm": ({"joint_sets_method_gmm": True, "joint_sets_downstream_source": "gmm"},
                     '{"method": "gmm", "K": 3}'),
}


def test_the_adopt_help_names_its_four_forms() -> None:
    help_text = _spec().field(field_of("joint_sets.adopt")).help
    for form in ("'selected_valid'", '{"K": N}', '{"method": m, "K": N}', '{"method": m, "criterion": c}'):
        assert form in help_text, form


@sibling
@pytest.mark.parametrize("form", sorted(ADOPT_FORMS))
def test_each_adopt_help_form_is_accepted_where_the_loader_allows_it(tmp_path: Path, form: str) -> None:
    ticks, adopt = ADOPT_FORMS[form]
    cfg = _loaded(tmp_path, _built(AUDITED, adopt=adopt, **ticks))
    expected = json.loads(adopt) if adopt.startswith("{") else adopt
    assert cfg.joint_sets.adopt == expected


@sibling
def test_a_method_form_must_name_the_downstream_source(tmp_path: Path) -> None:
    """EI rule X16: {"method": m, ...} with m ticked but not the source is refused."""
    config = _built(AUDITED, adopt='{"method": "gmm", "K": 3}', joint_sets_method_gmm=True)
    with pytest.raises(SystemExit) as info:
        _loaded(tmp_path, config)
    assert _refused_paths(info.value) == ["joint_sets.adopt"]
    assert _cross_field_rule("X16")["message"] in str(info.value.code)


# -- what each preset writes -------------------------------------------------- #

LEGACY_UP_TEXT = ("legacy_up is reproduction-only. Choose the 'Legacy reproduction (Aug 2026)' preset, "
                  "or give a reference point / direction.")


@pytest.mark.parametrize("action", ACTIONS)
def test_legacy_up_is_refused_outside_a_legacy_preset(action: str) -> None:
    forms = [preset_params(name, action, reference_mode="legacy_up", reference_xyz=reference)
             for name in DEFAULT_MODE_PRESETS for reference in (None, REFERENCE)]
    forms.append(params_with_reference(action, reference_mode="legacy_up"))   # an old params.json: no preset
    assert len(forms) == 5
    for params in forms:
        with pytest.raises(adapter.AdapterError) as info:
            adapter.build_config_overrides(params)
        assert str(info.value) == LEGACY_UP_TEXT
    assert "'{0}'".format(_raw_presets()[LEGACY]["label"]) in LEGACY_UP_TEXT    # the preset it points to exists


def test_legacy_up_sends_the_token_and_its_waivers_without_a_reference_point() -> None:
    config = adapter.build_config_overrides(preset_params(LEGACY, reference_xyz=None))
    orientation = config["orientation"]
    assert orientation["reference"] == "legacy_up"
    assert orientation["allow_legacy_up"] is True and orientation["allow_unverified_outward"] is True
    # untick both waiver fields: legacy_up still carries them (the brief; the loader refuses
    # legacy_up without allow_legacy_up)
    config = adapter.build_config_overrides(preset_params(
        LEGACY, orientation_allow_legacy_up=False, orientation_allow_unverified_outward=False))
    assert config["orientation"]["allow_legacy_up"] is True
    assert config["orientation"]["allow_unverified_outward"] is True


def test_the_legacy_fields_are_the_legacy_block() -> None:
    """The fields shown under the Legacy preset only write exactly the keys the
    adapter keeps out of every default-mode config (adapter.LEGACY_ONLY_KEYS)."""
    assert LEGACY_FIELDS
    assert set().union(*(_paths_of(field) for field in LEGACY_FIELDS)) == set(adapter.LEGACY_ONLY_KEYS)


@sibling
def test_the_legacy_block_holds_the_engines_legacy_keys_and_switches() -> None:
    """EI: the 14 keys that apply in legacy mode only, the five legacy switches
    (the keys of rule X24 other than fit_on; orientation.reference is the
    legacy_up token, refused outside a legacy preset) and the one key rule X26
    accepts only with a legacy switch."""
    legacy_mode = {path for path, key in ei_keys().items() if key["applies"]["mode"] == "legacy"}
    switches = set(_cross_field_rule("X24")["keys"]) - {"joint_sets.fit_on", "orientation.reference"}
    assert len(legacy_mode) == 14 and len(switches) == 5
    tied_to_a_switch = set(_cross_field_rule("X26")["keys"]) - switches
    assert len(tied_to_a_switch) == 1
    assert set(adapter.LEGACY_ONLY_KEYS) == legacy_mode | switches | tied_to_a_switch


@pytest.mark.parametrize("preset", DEFAULT_MODE_PRESETS)
def test_the_legacy_block_is_never_written_under_audited_or_working_set(preset: str) -> None:
    plain = _built(preset)
    legacy_values = preset_params(LEGACY)
    spec = _spec()
    for lingering in (
        {key: legacy_values[key] for key in LEGACY_FIELDS},                 # as the Legacy preset leaves them
        {key: _non_default(spec.field(key)) for key in LEGACY_FIELDS},      # every one away from its default
    ):
        config = _built(preset, **lingering)
        keys = set(adapter.flat_config_keys(config))
        assert not keys & set(adapter.LEGACY_ONLY_KEYS)
        assert "stereonet.min_chain_length_m" not in keys            # the blocklist holds under Audited
        assert config == plain


def test_the_audited_only_fields_are_the_existing_ones_and_the_new_ones() -> None:
    """The brief, item 3: fit_on (X24), all sets are joints (X21), the overhang
    tolerance (X35), the slope-face control, set probability and direct
    toppling with their options, plus the existing ones."""
    assert set(DEFAULT_MODE_PRESETS) == {AUDITED, WORKING_SET} and LEGACY_MODE_PRESETS == (LEGACY,)
    direct, behind = set(AUDITED_ONLY_DIRECT), set(AUDITED_ONLY_BEHIND)
    for path in ("joint_sets.fit_on", ALL_JOINTS, "kinematics.overhang_tolerance_deg",
                 "kinematics.set_probability", "kinematics.direct_toppling"):
        assert field_of(path) in direct, path
    (slope_face,) = [control for control in adapter.CONTROLS if control["field"] == "slope_face"]
    assert slope_face["field"] in direct
    hidden_by_global = {field_of(path) for paths in slope_face["hides"].values() for path in paths}
    assert len(hidden_by_global) == 3 and hidden_by_global <= behind
    for path in ("kinematics.set_probability_min_facets", "kinematics.set_probability_n_theta",
                 "kinematics.set_probability_n_azimuth", "kinematics.direct_toppling_lateral_deg",
                 "kinematics.face_surface_families",
                 "joint_sets.stability_bootstraps", "joint_sets.bootstrap_restarts"):
        assert field_of(path) in behind, path
    assert not set(AUDITED_ONLY_1_3_2) - set(AUDITED_ONLY)


def test_audited_only_fields_are_not_written_under_legacy() -> None:
    lingering = dict(
        stereonet_cat_jj=False,
        stereonet_exclude_sets=[{"id": 0, "dip": 62.0, "dip_direction": 135.0, "tolerance_deg": 10.0}],
        stereonet_ask_exclusion=True,
        kinematics_declared_joint_families=[{"id": 1, "dip": 45.0, "dip_direction": 90.0, "tolerance_deg": 10.0}],
        kinematics_face_surface_families=[{"id": 3, "dip": 70.0, "dip_direction": 200.0, "tolerance_deg": 15.0}],
        joint_sets_method_watson=False,
        joint_sets_crit_silhouette=False, joint_sets_crit_elbow=False, joint_sets_crit_ch=False,
        joint_sets_downstream_source="gmm", hazard_set_spacing_min_facets=5,
        convexity_estimator="facet_centroid", joint_sets_em_min_starts=99,
        # V1: the new Audited-only fields
        joint_sets_fit_on="clean", kinematics_all_sets_are_joints=True,
        kinematics_overhang_tolerance_deg=5.0, slope_face="global",
        kinematics_set_probability=True, kinematics_set_probability_min_facets=20,
        kinematics_direct_toppling=True, kinematics_direct_toppling_lateral_deg="30",
    )
    params = preset_params(LEGACY, **lingering)
    config = adapter.build_config_overrides(params)
    keys = set(adapter.flat_config_keys(config))
    for dotted in ("stereonet.wedge_edge_categories", "kinematics.declared_joint_families",
                   "kinematics.face_surface_families", "joint_sets.methods", "joint_sets.criteria",
                   "joint_sets.downstream_source", "hazard.set_spacing_min_facets",
                   "convexity.estimator", "convexity.allow_unaudited_estimator",
                   "joint_sets.em_min_starts", "joint_sets.kappa_precision_deg",
                   "kinematics.interactive_role_tolerance_deg",
                   "joint_sets.fit_on", "kinematics.all_sets_are_joints",
                   "kinematics.overhang_tolerance_deg", "kinematics.set_probability",
                   "kinematics.set_probability_min_facets", "kinematics.set_probability_n_theta",
                   "kinematics.set_probability_n_azimuth", "kinematics.direct_toppling",
                   "kinematics.direct_toppling_lateral_deg", "sectors.local_face_radius_m",
                   "sectors.min_local_face_points", "kinematics.local_face_fallback"):
        assert dotted not in keys, dotted
    assert config["stereonet"]["exclude_sets"] == [-1]              # the legacy file's value
    # the legacy block is written: all of it but a key whose optional text field is empty
    empty_text = {entry["path"] for entry in adapter.ENTRIES
                  if entry["widget"] == "optional_number" and params[entry["field"]] == ""}
    assert set(adapter.LEGACY_ONLY_KEYS) - keys == set(adapter.LEGACY_ONLY_KEYS) & empty_text


@pytest.mark.parametrize("field", AUDITED_ONLY)
def test_a_hidden_audited_only_value_changes_nothing_under_legacy(field: str) -> None:
    """Each Audited-only field - gated on the preset, or behind a field that is -
    set away from its default under the Legacy preset: hidden by the shell,
    and the built config is the plain Legacy config."""
    spec = _spec()
    value = _non_default(spec.field(field))
    form = preset_params(LEGACY, **{field: value})
    assert not _same(form[field], preset_params(LEGACY)[field])
    assert not spec.is_visible(field, form)
    assert adapter.build_config_overrides(form) == _built(LEGACY)


@pytest.mark.parametrize("field", AUDITED_ONLY)
def test_the_same_value_is_read_when_its_field_is_shown(field: str) -> None:
    """The control of the test above: under Audited, with the field shown, the
    same value reaches the config - or the adapter refuses it."""
    spec = _spec()
    shown = _shown(field)
    form = _form(AUDITED, **shown, **{field: _non_default(spec.field(field))})
    assert spec.is_visible(field, form)
    try:
        config = adapter.build_config_overrides(form)
    except adapter.AdapterError:
        return                                        # read, and refused before launch
    assert config != _built(AUDITED, **shown)


def test_no_audited_only_field_is_written_under_legacy_at_any_value() -> None:
    """Every Audited-only field at once, each away from its default, stays out
    of a Legacy config - including the keys behind a hidden controller (the
    bootstrap keys, the slope-face fields, the set-probability and
    direct-toppling options, the face-surface families)."""
    spec = _spec()
    lingering = {key: _non_default(spec.field(key)) for key in AUDITED_ONLY}
    config = adapter.build_config_overrides(preset_params(LEGACY, **lingering))
    assert config == _built(LEGACY)
    keys = set(adapter.flat_config_keys(config))
    kept = {entry["path"]: entry["empty"] for entry in adapter.ENTRIES if entry.get("if_hidden") == "empty"}
    hidden = set().union(*(_paths_of(key) for key in AUDITED_ONLY)) - set(kept)
    assert len(hidden) >= len(AUDITED_ONLY) // 2      # the tick boxes share a key
    assert not keys & hidden, keys & hidden
    assert kept == {"stereonet.exclude_sets": [-1]}   # hidden, it is written as the legacy file has it
    assert config["stereonet"]["exclude_sets"] == [-1]


def test_downstream_auto_and_the_batch_check_skip_legacy_hidden_fields(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    hidden = {tick_field(METHODS, "watson"): False, tick_field(METHODS, "spherical_kmeans"): True}
    # the control: under a default-mode preset these values are the refused batch K-means run
    for preset in DEFAULT_MODE_PRESETS:
        with pytest.raises(adapter.AdapterError) as info:
            _built(preset, batch_yes=True, adopt="", **hidden, **{tick_field(METHODS, "gmm"): False})
        assert str(info.value) == adapter.BATCH_KMEANS_MESSAGE

    params = preset_params(LEGACY, batch_yes=True, adopt="", **hidden)
    config = adapter.build_config_overrides(params)             # no batch K-means refusal
    params = {**params, "adopt": "selected_valid"}              # V3 item B3: batch mode at 03 needs adopt
    assert "downstream_source" not in config["joint_sets"]
    assert "methods" not in config["joint_sets"]

    pin_interface(monkeypatch, tmp_path)
    monkeypatch.setattr(adapter, "run_engine", lambda command, merge_output=False: (1, [], False))
    monkeypatch.setattr(adapter, "pipeline_version",
                        lambda: {"engine": "geohazard", "pipeline_commit": "x", "dirty": False})
    params_file = tmp_path / "params.json"

    def main_prints(form: dict) -> str:
        params_file.write_text(json.dumps(form), encoding="utf-8")
        code = adapter.main(["run", "--params", str(params_file), "--out", str(tmp_path), "--cloud=" + CLOUD])
        assert code == 1                              # it got as far as the (faked) run
        return capsys.readouterr().out

    assert "downstream source:" not in main_prints(params)
    assert "downstream source: watson (auto: first ticked method)" in main_prints(_form(AUDITED))


@pytest.mark.parametrize("path", ["facets.use_input_normals", "facets.flip_normals"])
@pytest.mark.parametrize("ticked", [False, True], ids=["unticked", "ticked"])
@pytest.mark.parametrize("preset", PRESET_NAMES)
@pytest.mark.parametrize("action", ACTIONS)
def test_the_normals_keys_are_written_under_every_preset_ticked_or_not(
    action: str, preset: str, ticked: bool, path: str
) -> None:
    """The brief, item 3 (it replaces 'under Legacy only when ticked'): the
    engine's Enter at the two stage-03 questions takes the value only when the
    key is given, so both keys are always written."""
    assert adapter.TABLE["presence_sensitive"][path] == "always"
    section, _dot, key = path.partition(".")
    config = _built(preset, action, **{field_of(path): ticked})
    assert key in config[section]
    assert config[section][key] is ticked


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("name", PRESET_NAMES)
def test_every_preset_builds_for_both_actions(action: str, name: str) -> None:
    config = adapter.build_config_overrides(preset_params(name, action, reference_xyz=REFERENCE))
    assert config["kinematics"]["friction_deg"] == 34.0


# -- the run tag -------------------------------------------------------------- #

@pytest.mark.parametrize("action", ACTIONS)
def test_an_empty_tag_takes_the_preset_name(tmp_path: Path, action: str) -> None:
    """V2 item 1: as given - no _HHMMSS suffix any more (each job has its own --runs-dir)."""
    inputs = ({"cloud": CLOUD} if action == "run"
              else {"previous_run": str(_previous_run(tmp_path) / "resolved_run.json")})

    def tag_of(params: dict):
        if action == "redo_stage":                  # V3: 'Auto' is resolved by plan_redo before the command line
            params = {**params, adapter.option_field("redo"): adapter.STAGES[-2]}
        argv = adapter.build_cli_argv(action, params, inputs, tmp_path / "new_run")
        return argv[argv.index("--tag") + 1] if "--tag" in argv else None

    for name in PRESET_NAMES:
        assert tag_of(preset_params(name, action)) == name
    assert tag_of(preset_params("audited", action, tag="wall")) == "wall"           # the operator's tag wins
    assert tag_of(preset_params("audited", action, tag="  wall ")) == "wall"
    assert tag_of(defaults_for(action)) is None                                     # no preset: no --tag
