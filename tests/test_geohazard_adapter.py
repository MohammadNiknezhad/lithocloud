"""geohazard engine: manifest, params, command building, outputs collection.

No real pipeline run here - the acceptance smoke run happens with Mohammad
present. Command building is a pure function, string-compared against
hand-written correct commands.

G1 (2026-11-08): the plug speaks ../geohazard-pipeline at dd806ff
(docs/specs/engine-geohazard-v2.md section 2.1; docs/specs/geohazard-v2-gap-analysis.md
section 1). G2 (2026-11-08): the complete audited form (spec sections 2.3, 2.4;
params schema v2, two groups) and the full artifact registration (section 2.8).
The sibling-dependent tests feed every built config to the pipeline's own
strict loader, check every writable key against its dataclasses, and are
skipped when the sibling is absent.
"""

from __future__ import annotations

import builtins
import dataclasses
import importlib.util
import io
import json
import re
import shutil
import sys
import threading
import time
import types
from pathlib import Path

import pytest

from lithocloud.core import discover_engines, load_manifest, load_params, load_presets

REPO_ROOT = Path(__file__).resolve().parents[1]
ENGINE_DIR = REPO_ROOT / "engines" / "geohazard"
SIBLING_CONFIG = ENGINE_DIR.parents[2] / "geohazard-pipeline" / "geohazard_pipeline" / "config.py"

#: a plausible UTM reference point (the form's placeholder in configs/README.md)
REFERENCE = "607760.0 5047840.0 -10.0"
CLOUD = r"D:\clouds\francon south face.txt"


def _load_adapter():
    spec = importlib.util.spec_from_file_location(
        "geohazard_adapter", ENGINE_DIR / "adapter.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


adapter = _load_adapter()

sibling = pytest.mark.skipif(
    not SIBLING_CONFIG.is_file(), reason="../geohazard-pipeline is not checked out beside this repo"
)


@pytest.fixture()
def engine():
    return load_manifest(ENGINE_DIR)


def spec_for(action: str):
    engine = load_manifest(ENGINE_DIR)
    return load_params(engine.params_path(action))


def defaults_for(action: str) -> dict:
    return spec_for(action).defaults()


def params_with_reference(action: str = "run", **overrides) -> dict:
    return {**defaults_for(action), "reference_xyz": REFERENCE, **overrides}


#: the "Frequently used" section, in the order Mohammad gave for G2
FREQUENT_ORDER = (
    "to_stage",
    "reference_mode",
    "reference_xyz",
    "facets_use_input_normals",
    "joint_sets_method_watson",
    "joint_sets_method_spherical_kmeans",
    "joint_sets_method_gmm",
    "joint_sets_k_mode",
    "joint_sets_fixed_k",
    "joint_sets_crit_silhouette",
    "joint_sets_crit_elbow",
    "joint_sets_crit_ch",
    "joint_sets_crit_bootstrap",
    "edges_min_chain_length_m",
    "stereonet_cat_jj",
    "stereonet_cat_jf",
    "stereonet_cat_ff",
    "stereonet_cat_ju",
    "stereonet_cat_fu",
    "stereonet_cat_uu",
    "stereonet_exclude_sets",
    "stereonet_ask_exclusion",
    "kinematics_friction_deg",
)

#: the eight waivers of gap analysis sections 2.12 / 9.2 (the legacy-mode
#: waivers are deliberately absent: Audited mode only in G2)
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

#: the registered keys of spec section 2.8 (prompt_log and the stand-alone
#: engine_version key arrive with the driven mode; engine_version.json is
#: registered under run_manifest in G2)
OUTPUT_KEYS = (
    "run_card", "run_manifest", "config_used", "stage_reports", "ingest", "orientation",
    "facets", "joint_sets", "joint_set_search", "joint_set_figures", "edges", "kinematics",
    "kinematic_tables", "stereonet_figures", "hazard_tables", "hazard_maps", "layer_guide",
)


# --------------------------------------------------------------------------- #
# Manifest + params
# --------------------------------------------------------------------------- #


def test_the_engine_is_discovered(engine) -> None:
    engines, problems = discover_engines(REPO_ROOT)
    assert problems == []
    assert "geohazard" in [e.id for e in engines]


def test_actions_are_interactive_console_runs(engine) -> None:
    assert engine.version == "1.3.2"                 # S1: the reference rule (G3d: 1.3.1, G3b: 1.3.0)
    assert engine.action_ids == ("run", "redo_stage")
    assert all(a.interactive for a in engine.actions)  # prompts need a console
    assert "joint-set review" in engine.description
    assert "column mapping, north confirmation" not in engine.description
    assert "STOPS where a human decision is required" in engine.action("run").description
    assert "RUN CARD" in engine.action("redo_stage").description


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


@pytest.mark.parametrize("action", ["run", "redo_stage"])
def test_the_form_has_two_groups_and_a_collapsed_advanced_section(action: str) -> None:
    spec = spec_for(action)
    assert spec.groups() == (None, "Advanced")
    assert spec.is_collapsed("Advanced")
    frequent = tuple(f.key for f in spec.fields_in(None))
    expected = FREQUENT_ORDER if action == "run" else ("redo",) + FREQUENT_ORDER
    assert frequent == expected
    assert len(spec.fields_in("Advanced")) == 93         # G3b: + estimator + the 12-field legacy block
    for field in spec:
        assert field.help.strip(), field.key                      # every field has help


def test_config_defaults_are_transcribed_faithfully() -> None:
    """Spot-check against config.py at dd806ff - transcription, not invention.
    The one preset value is the friction angle (decision 7: 34.0 from
    configs/default_example.json; the engine's own default is 30)."""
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
    assert p["joint_sets_fixed_k"] == 3                 # spec 2.3: shown under 'fixed' only
    assert (p["joint_sets_method_watson"], p["joint_sets_method_spherical_kmeans"],
            p["joint_sets_method_gmm"]) == (True, False, False)
    assert (p["joint_sets_crit_silhouette"], p["joint_sets_crit_elbow"], p["joint_sets_crit_ch"],
            p["joint_sets_crit_bootstrap"]) == (True, True, True, False)
    assert p["joint_sets_downstream_source"] == "auto"     # G3c: the first ticked method
    assert p["joint_sets_stability_bootstraps"] == 10
    assert p["joint_sets_bootstrap_restarts"] == 10
    assert p["joint_sets_kmeans_tol"] == 1e-6
    assert p["adopt"] == ""                           # empty = decide at the review
    assert p["reference_mode"] == "reference_point"
    assert p["reference_xyz"] == ""                   # must be filled by the operator
    assert p["edges_min_chain_length_m"] == 0.4       # owned by 04 (was stereonet.min_chain_length_m)
    assert all(p[k] is True for k in adapter.CATEGORY_FIELDS)
    assert p["stereonet_exclude_sets"] == ""
    assert p["stereonet_ask_exclusion"] is False
    assert p["kinematics_friction_deg"] == 34.0       # preset value (decision 7)
    assert p["kinematics_declared_joint_families"] == ""
    assert p["kinematics_face_surface_families"] == ""
    assert (p["hazard_grid_mode_face"], p["hazard_grid_mode_plan"]) == (True, True)
    assert p["point_density_radius_m"] == ""         # empty = propose at runtime
    assert all(p[k] is False for k in WAIVER_KEYS)
    assert p["to_stage"] == "06_hazard"              # CLI --to default
    assert p["batch_yes"] is False
    assert p["tag"] == ""


#: shell bounds mirroring config.py (inclusive min/max; an open bound of the
#: loader is shifted by 0.01 for degrees, 0.001 for lengths and ratios)
BOUNDS = {
    "kinematics_friction_deg": (0.01, 89.99),                 # strictly (0, 90)
    "orientation_min_reference_margin": (0.001, 0.999),       # strictly (0, 1)
    "joint_sets_fixed_k": (1, None),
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
    "joint_sets_kappa_precision_deg": (0.001, None),          # > 0
    "kinematics_interactive_role_tolerance_deg": (0.01, 89.99),
    "kinematics_face_parallel_candidate_deg": (0, 89.99),     # [0, 90)
    "kinematics_face_side_margin_deg": (0, 89.99),
    "kinematics_vertical_ambiguity_margin_deg": (0, 89.99),
    "kinematics_wedge_min_dihedral_deg": (0, 90),
    "kinematics_wedge_intersection_tolerance_deg": (0.01, 90),  # (0, 90]
    "stereonet_planar_dipdir_window_deg": (0.01, 180),        # (0, 180]
    "stereonet_toppling_strike_window_deg": (0.01, 180),
    "stereonet_hinge_strike_window_deg": (0.01, 180),
    "stereonet_hinge_max_plunge_deg": (0, 90),
    "edges_min_chain_length_m": (0, None),
    "hazard_grid_cell_m": (0.001, None),                      # (0, inf)
    "hazard_min_cell_points": (1, None),
    "hazard_min_cell_resultant": (0.001, 1),                  # (0, 1]
    "hazard_set_spacing_gap_floor_m": (0, None),
    "hazard_set_spacing_min_facets": (2, None),
    "hazard_dpi": (1, None),
    "point_density_radius_mult_spacing": (0.001, None),
    "point_density_max_query_nodes": (1, None),
}


def test_bounds_mirror_config_py() -> None:
    spec = spec_for("run")
    for key, (low, high) in BOUNDS.items():
        field = spec.field(key)
        assert (field.min, field.max) == (low, high), key


#: Mohammad's short labels for the frequently used fields (G3c, B1)
SHORT_LABELS = {
    "to_stage": "Run up to stage",
    "reference_mode": "Orientation reference",
    "reference_xyz": "Reference point (E N Z)",        # no-break spaces (G3b)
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
}


@pytest.mark.parametrize("action", ["run", "redo_stage"])
def test_every_label_is_short_and_plain(action: str) -> None:
    """G3c (B1): every label <= 28 characters, no "Section:" prefix."""
    for field in spec_for(action):
        assert len(field.label) <= 28, (field.key, field.label)
        assert ": " not in field.label, (field.key, field.label)


def test_the_dictated_labels_and_help_texts() -> None:
    spec = spec_for("run")
    assert {key: spec.field(key).label for key in SHORT_LABELS} == SHORT_LABELS
    # a renamed field keeps its old label's detail in front of its help, and every old sentence
    assert spec.field("facets_use_input_normals").help.startswith(
        "Use the cloud's own normals (Nx, Ny, Nz) \u2014 signs are verified. facets.use_input_normals.")
    assert spec.field("joint_sets_crit_bootstrap").help.startswith(
        "Bootstrap stability \u2014 slow, doubles stage 03. joint_sets.criteria: bootstrap_stability")
    assert spec.field("stereonet_ask_exclusion").help.startswith(
        "Also ask about exclusion at the set-role question (adds x = exclude). When ticked")
    assert spec.field("reference_xyz").help.startswith("Reference E N Z (or dx dy dz). Three numbers")
    assert spec.field("facets_normal_radius_mult").label == "Normal radius (x s)"
    assert spec.field("facets_normal_radius_mult").help.startswith(
        "Facets: normal radius (x s). facets.normal_radius_mult:")
    assert spec.field("stereonet_exclude_sets").help == (          # label unchanged: help unchanged
        "Rows 'id dip dipdir tolerance' separated by ';', e.g. '0 62 135 10; 2 80 300 10'. "
        "Empty = exclude nothing.")
    assert "fits every K twice; hours on a wall" in spec.field("joint_sets_method_gmm").help
    assert "stop here for a wall; resume to 06 later" in spec.field("to_stage").help
    assert "STOPS" in spec.field("batch_yes").help
    assert spec.field("reference_mode").choices == ("reference_point", "direction", "legacy_up")
    assert spec.field("reference_mode").label_for("legacy_up") == "Legacy up (reproduction)"
    assert spec.field("joint_sets_k_mode").choices == ("auto", "fixed")
    source = spec.field("joint_sets_downstream_source")
    assert source.label == "Downstream source"
    assert source.choices == ("auto",) + adapter.JOINT_SET_METHODS
    assert source.default == "auto"
    assert source.label_for("auto") == "Auto (first ticked method)"
    assert [source.label_for(m) for m in adapter.JOINT_SET_METHODS] == [
        spec.field(key).label for key in adapter.METHOD_FIELDS]    # same words as the tick boxes
    for key in WAIVER_KEYS:
        field = spec.field(key)
        assert field.group == "Advanced" and field.type == "bool" and field.default is False, key
        assert "WARNING" in field.help, key


def test_visibility_rules_match_the_adapters_gates() -> None:
    """The adapter writes a field only while the form shows it, so its gate
    table must be the file's visible_when rules, controller defaults included."""
    spec = spec_for("run")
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
    assert tuple(adapter._LEGACY_CONFIG_MAP) == tuple(
        k for k, gate in rules.items() if gate == ("preset", "audited", ("legacy_aug2026",)))


def test_run_and_redo_share_identical_fields() -> None:
    run = spec_for("run")
    redo = spec_for("redo_stage")
    assert run.keys[0] == "to_stage" and redo.keys[0] == "redo"
    assert run.keys == redo.keys[1:]
    for key in run.keys:
        a, b = run.field(key), redo.field(key)
        assert a == b, key                   # type, default, bounds, help, label, group, visibility


def test_redo_params_add_the_redo_choice(engine) -> None:
    spec = load_params(engine.params_path("redo_stage"))
    assert spec.field("redo").choices == adapter.STAGES
    assert spec.field("redo").group is None


RETIRED_PARAM_KEYS = (
    "in_file",                              # A1: the cloud is the artifact slot with Browse
    "stereonet_display_friction_deg",
    "facets_joint_set_max_k",
    "facets_joint_set_fixed_k",
    "hazard_friction_sweep_deg",
    "hazard_toppling_phi_deg",
    "hazard_toppling_strike_window_deg",
    "hazard_min_chain_length_m",
    "point_density_area_mode",
    "assume_yes",
)


@pytest.mark.parametrize("action", ["run", "redo_stage"])
def test_legacy_fields_show_only_under_the_legacy_preset(action: str) -> None:
    """G3b: the legacy-mode switches and waivers exist, but only under the
    'legacy_aug2026' preset (each help says so); retired keys stay absent."""
    spec = spec_for(action)
    keys = spec.keys
    assert not set(RETIRED_PARAM_KEYS) & set(keys)
    legacy = [k for k in keys if any(fragment in k for fragment in (
        "legacy_mode", "em_mode", "growth_order", "allow_legacy_growth", "allow_legacy_single",
        "allow_legacy_edges", "allow_legacy_kinematics", "allow_legacy_hazard", "allow_legacy_up",
        "stereonet_min_chain_length_m"))]
    assert legacy == list(adapter._LEGACY_CONFIG_MAP)
    for key in legacy:
        field = spec.field(key)
        assert (field.visible_when.field, field.visible_when.values) == ("preset", ("legacy_aug2026",)), key
        assert field.help.startswith("Reproduction only. "), key
        assert field.group == "Advanced", key
    assert "stereonet_toppling_strike_window_deg" in keys       # the stage-05 window stays


# --------------------------------------------------------------------------- #
# Config overrides
# --------------------------------------------------------------------------- #


def test_config_overrides_nest_into_pipeline_sections() -> None:
    config = adapter.build_config_overrides(params_with_reference())

    assert config["random_seed"] == 42
    assert config["facets"]["normal_radius_mult"] == 5.0
    assert config["facets"]["max_neighbors"] == "auto"
    assert config["joint_sets"]["methods"] == ["watson"]
    assert config["joint_sets"]["criteria"] == [
        "silhouette_axial", "elbow_kneedle", "calinski_harabasz_axial"]
    assert config["joint_sets"]["downstream_source"] == "watson"
    assert config["joint_sets"]["k_mode"] == "auto"
    assert "fixed_k" not in config["joint_sets"]                 # hidden under auto
    assert (config["joint_sets"]["k_min"], config["joint_sets"]["k_max"]) == (1, 8)
    assert "stability_bootstraps" not in config["joint_sets"]    # hidden without the criterion
    assert "adopt" not in config["joint_sets"]
    assert config["edges"]["adjacency_tol_mult"] == 2.5
    assert config["edges"]["min_chain_length_m"] == 0.4
    assert config["sectors"]["mode"] == "auto"
    assert config["kinematics"]["friction_deg"] == 34.0
    assert config["kinematics"]["declared_joint_families"] == []
    assert config["kinematics"]["face_surface_families"] == []
    assert config["stereonet"]["exclude_sets"] == [-1]          # the constant: exclude nothing
    assert config["stereonet"]["wedge_edge_categories"] == list(adapter.WEDGE_EDGE_CATEGORIES)
    assert config["hazard"]["grid_modes"] == ["face", "plan"]
    assert config["orientation"]["reference"] == {"reference_point": [607760.0, 5047840.0, -10.0]}
    assert "rotation" not in config["orientation"]              # empty text = key omitted
    assert "multiscale_radii_mult" not in config["facets"]
    assert "face_override_dip_dipdir" not in config["stereonet"]
    assert "radius_m" not in config["point_density"]
    assert "input_normal_orientation" not in config["facets"]   # hidden without input normals
    assert "assume_yes" not in config
    assert all(config[s][f] is False for s, f in (
        ("ingest", "allow_prefix_matching"), ("orientation", "allow_unverified_outward"),
        ("convexity", "allow_unaudited_estimator")))


def _every_option(**extra) -> dict:
    return params_with_reference(
        joint_sets_method_spherical_kmeans=True, joint_sets_method_gmm=True,
        joint_sets_k_mode="fixed", joint_sets_fixed_k=4, joint_sets_crit_bootstrap=True,
        facets_use_input_normals=True, facets_input_normal_orientation="pipeline",
        facets_multiscale_radii_mult="3, 5, 8", facets_max_neighbors="64",
        orientation_rotation_angle_deg="12.5", stereonet_face_override_dip_dipdir="70, 135",
        stereonet_exclude_sets="0 62 135 10; 2 80 300 10",
        kinematics_declared_joint_families="1 45 90 10", kinematics_face_surface_families="3 70 200 15",
        adopt='{"K": 4}', reference_mode="direction", reference_xyz="0.3, -0.5, 0.8",
        batch_yes=True, point_density_radius_m="1.5", **{k: True for k in WAIVER_KEYS}, **extra
    )


@pytest.mark.parametrize("params", [params_with_reference(), _every_option()],
                         ids=["defaults", "every-option"])
def test_no_code_path_emits_a_retired_or_undeclared_key(params: dict) -> None:
    config = adapter.build_config_overrides(params)
    keys = set(adapter.flat_config_keys(config))
    assert not keys & set(adapter.RETIRED_CONFIG_KEYS), keys & set(adapter.RETIRED_CONFIG_KEYS)
    assert "assume_yes" not in keys
    # the canonical keys are there instead
    assert {"kinematics.friction_deg", "edges.min_chain_length_m", "joint_sets.methods",
            "joint_sets.criteria", "joint_sets.k_mode", "stereonet.exclude_sets",
            "stereonet.wedge_edge_categories", "orientation.reference"} <= keys
    written = {tuple(k.split(".", 1)) for k in keys if "." in k}
    assert written <= set(adapter.writable_config_keys())


def _adapter_code() -> str:
    """adapter.py without its comment lines and module docstring - the code
    paths, which is what the retired-key scans are about."""
    source = (ENGINE_DIR / "adapter.py").read_text(encoding="utf-8")
    body = re.sub(r'"""[\s\S]*?"""', '""', source)        # drop every docstring
    return "\n".join(line for line in body.splitlines() if not line.lstrip().startswith("#"))


def _without_block(code: str, opener: str, closer: str) -> str:
    start = code.index(opener)
    end = code.index(closer, start + len(opener))
    return code[:start] + code[end:]


def test_the_adapter_source_names_no_retired_key_outside_the_blocklist() -> None:
    """A retired dotted key may appear only inside RETIRED_CONFIG_KEYS - and,
    for the Legacy preset's own key (G3b), inside LEGACY_ALLOWED_KEYS and the
    legacy block map."""
    code = _adapter_code()
    outside = _without_block(code, "RETIRED_CONFIG_KEYS = (", ")")
    outside = _without_block(outside, "LEGACY_ALLOWED_KEYS = (", ")")
    outside = _without_block(outside, "_LEGACY_CONFIG_MAP = {", "}")
    assert adapter.LEGACY_ALLOWED_KEYS == ("stereonet.min_chain_length_m",)
    legacy_written = {"{0}.{1}".format(*v) for v in adapter._LEGACY_CONFIG_MAP.values()}
    assert legacy_written & set(adapter.RETIRED_CONFIG_KEYS) == set(adapter.LEGACY_ALLOWED_KEYS)
    for dotted in adapter.RETIRED_CONFIG_KEYS:
        section, _, field = dotted.partition(".")
        # the config is built from (section, field) tuples - check both spellings
        assert dotted not in outside, dotted
        if field:
            assert '"{0}", "{1}"'.format(section, field) not in outside, dotted
    assert "sector_kinematics" not in code         # the v1 lookup is gone
    assert "in_file" not in code                   # A1: the cloud is an input slot


# -- record parser ----------------------------------------------------------- #


@pytest.mark.parametrize("text", [
    "0 62 135 10; 2 80 300 10",
    "0, 62, 135, 10 ; 2, 80, 300, 10",
    " 0 62 135 10 ;\n2\t80 300 10 ;",
])
def test_record_rows_become_config_entries(text: str) -> None:
    assert adapter.parse_records(text, what="x") == [
        {"id": 0, "dip": 62.0, "dip_direction": 135.0, "tolerance_deg": 10.0},
        {"id": 2, "dip": 80.0, "dip_direction": 300.0, "tolerance_deg": 10.0},
    ]
    assert adapter.parse_records("", what="x") == []
    assert adapter.parse_records("   ", what="x") == []
    # the loader's boundary values pass: dip 0 and 90, dipdir 0, tolerance 90
    assert adapter.parse_records("5 0 0 90; 6 90 359.9 0.5", what="x") == [
        {"id": 5, "dip": 0.0, "dip_direction": 0.0, "tolerance_deg": 90.0},
        {"id": 6, "dip": 90.0, "dip_direction": 359.9, "tolerance_deg": 0.5},
    ]


@pytest.mark.parametrize(("text", "message"), [
    ("0 62 135", "four numbers"),
    ("0 62 135 10 4", "four numbers"),
    ("-1 62 135 10", "id must be a whole number >= 0"),
    ("1.5 62 135 10", "not a whole number"),
    ("a 62 135 10", "not a whole number"),
    ("0 91 135 10", r"dip must lie in \[0, 90\]"),
    ("0 -1 135 10", r"dip must lie in \[0, 90\]"),
    ("0 62 360 10", r"dip_direction must lie in \[0, 360\)"),
    ("0 62 -5 10", r"dip_direction must lie in \[0, 360\)"),
    ("0 62 135 0", r"tolerance_deg must lie in \(0, 90\]"),
    ("0 62 135 91", r"tolerance_deg must lie in \(0, 90\]"),
    ("0 62 nan 10", "not a finite number"),
    ("0 x 135 10", "not a number"),
])
def test_record_bounds_are_the_loaders_own(text: str, message: str) -> None:
    with pytest.raises(adapter.AdapterError, match="exclusions: .*" + message):
        adapter.parse_records(text, what="exclusions")


def test_exclude_sets_empty_minus_one_or_entries() -> None:
    build = adapter.build_config_overrides
    assert build(params_with_reference())["stereonet"]["exclude_sets"] == [-1]
    assert build(params_with_reference(stereonet_ask_exclusion=True))["stereonet"]["exclude_sets"] == []
    # ask_exclusion is ignored in batch mode (an adapter rule since G3b; its form gate is the preset)
    assert build(params_with_reference(stereonet_ask_exclusion=True, batch_yes=True)
                 )["stereonet"]["exclude_sets"] == [-1]
    assert build(params_with_reference(stereonet_exclude_sets="0 62 135 10; 2 80 300 10",
                                       stereonet_ask_exclusion=True))["stereonet"]["exclude_sets"] == [
        {"id": 0, "dip": 62.0, "dip_direction": 135.0, "tolerance_deg": 10.0},
        {"id": 2, "dip": 80.0, "dip_direction": 300.0, "tolerance_deg": 10.0},
    ]
    with pytest.raises(adapter.AdapterError, match="stereonet_exclude_sets: row '0 62'"):
        build(params_with_reference(stereonet_exclude_sets="0 62"))


def test_the_family_lists_use_the_same_parser() -> None:
    config = adapter.build_config_overrides(params_with_reference(
        kinematics_declared_joint_families="1 45 90 10", kinematics_face_surface_families=""))
    assert config["kinematics"]["declared_joint_families"] == [
        {"id": 1, "dip": 45.0, "dip_direction": 90.0, "tolerance_deg": 10.0}]
    assert config["kinematics"]["face_surface_families"] == []
    with pytest.raises(adapter.AdapterError, match="kinematics_face_surface_families: row"):
        adapter.build_config_overrides(params_with_reference(kinematics_face_surface_families="3 70 200"))


# -- methods / criteria / categories / grid modes ---------------------------- #


def test_methods_criteria_categories_follow_the_pipelines_order() -> None:
    config = adapter.build_config_overrides(params_with_reference(
        joint_sets_method_watson=False, joint_sets_method_gmm=True,
        joint_sets_method_spherical_kmeans=True, joint_sets_downstream_source="gmm",
        joint_sets_crit_silhouette=False, joint_sets_crit_bootstrap=True,
        stereonet_cat_jj=False, stereonet_cat_uu=False, hazard_grid_mode_face=False))
    assert config["joint_sets"]["methods"] == ["spherical_kmeans", "gmm"]
    assert config["joint_sets"]["criteria"] == ["elbow_kneedle", "calinski_harabasz_axial",
                                                "bootstrap_stability"]
    assert config["stereonet"]["wedge_edge_categories"] == [
        "joint-face", "face-face", "joint-unresolved", "face-unresolved"]
    assert config["hazard"]["grid_modes"] == ["plan"]
    assert (config["joint_sets"]["stability_bootstraps"], config["joint_sets"]["bootstrap_restarts"]) == (10, 10)


def test_none_ticked_is_an_early_error() -> None:
    none_m = {k: False for k in adapter.METHOD_FIELDS}
    with pytest.raises(adapter.AdapterError, match="joint_sets.methods: tick at least one"):
        adapter.build_config_overrides(params_with_reference(**none_m))
    none_c = {k: False for k in adapter.CRITERION_FIELDS}
    with pytest.raises(adapter.AdapterError, match="joint_sets.criteria: tick at least one"):
        adapter.build_config_overrides(params_with_reference(**none_c))
    none_cat = {k: False for k in adapter.CATEGORY_FIELDS}
    with pytest.raises(adapter.AdapterError, match="wedge_edge_categories: tick at least one"):
        adapter.build_config_overrides(params_with_reference(**none_cat))
    none_g = {k: False for k in adapter.GRID_MODE_FIELDS}
    with pytest.raises(adapter.AdapterError, match="hazard.grid_modes: tick at least one"):
        adapter.build_config_overrides(params_with_reference(**none_g))


def test_downstream_source_must_be_a_ticked_method() -> None:
    config = adapter.build_config_overrides(params_with_reference(
        joint_sets_downstream_source="gmm", joint_sets_method_gmm=True))
    assert config["joint_sets"]["downstream_source"] == "gmm"     # explicit and ticked: passed on


# -- downstream source (G3c, B2) --------------------------------------------- #

METHOD_KEYS = tuple(adapter.METHOD_FIELDS)          # watson, spherical_kmeans, gmm tick boxes
TICK_COMBOS = [
    combo for size in (1, 2, 3) for combo in __import__("itertools").combinations(METHOD_KEYS, size)
]


@pytest.mark.parametrize("combo", TICK_COMBOS, ids=lambda c: "+".join(k.split("_method_")[1] for k in c))
def test_auto_is_the_first_ticked_method_in_the_pipelines_order(combo: tuple) -> None:
    ticks = {key: key in combo for key in METHOD_KEYS}
    params = params_with_reference(joint_sets_downstream_source="auto", **ticks)
    expected = adapter.METHOD_FIELDS[combo[0]]           # combinations keep the pipeline order
    assert adapter.resolve_downstream_source(params) == (expected, True)
    config = adapter.build_config_overrides(params)
    assert config["joint_sets"]["downstream_source"] == expected
    assert config["joint_sets"]["methods"] == [adapter.METHOD_FIELDS[k] for k in combo]
    assert "auto" not in json.dumps(config["joint_sets"]["downstream_source"])


@pytest.mark.parametrize("method", adapter.JOINT_SET_METHODS)
def test_an_explicit_unticked_source_names_the_fix(method: str) -> None:
    ticks = {key: adapter.METHOD_FIELDS[key] != method for key in METHOD_KEYS}
    params = params_with_reference(joint_sets_downstream_source=method, **ticks)
    message = ("Downstream source is '{0}' (Advanced) but {0} is not ticked. Tick it, or set "
               "Downstream source to Auto.".format(method))
    with pytest.raises(adapter.AdapterError) as info:
        adapter.build_config_overrides(params)
    assert str(info.value) == message


def test_main_logs_an_auto_resolution_and_only_then(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(adapter, "run_geohazard", lambda argv, run_dir=None: 1)
    monkeypatch.setattr(adapter, "pipeline_version",
                        lambda: {"engine": "geohazard", "pipeline_commit": "x", "dirty": False})
    for source, expected in (("auto", "downstream source: watson (auto: first ticked method)"),
                             ("watson", None)):
        run_dir = tmp_path / source
        run_dir.mkdir()
        params_file = run_dir / "params.json"
        params_file.write_text(json.dumps(params_with_reference(joint_sets_downstream_source=source)),
                               encoding="utf-8")
        adapter.main(["run", "--params", str(params_file), "--out", str(run_dir), "--cloud=" + CLOUD])
        lines = capsys.readouterr().out.splitlines()
        logged = [line for line in lines if line.startswith("downstream source:")]
        assert logged == ([expected] if expected else []), lines


# -- the early batch check (G3c, B3) ----------------------------------------- #

KMEANS_ONLY = {"joint_sets_method_watson": False, "joint_sets_method_spherical_kmeans": True}


@pytest.mark.parametrize("params", [
    dict(batch_yes=True, **KMEANS_ONLY),                                        # auto -> K-means
    dict(batch_yes=True, joint_sets_method_spherical_kmeans=True,
         joint_sets_downstream_source="spherical_kmeans"),                       # explicit K-means
], ids=["auto-kmeans", "explicit-kmeans"])
def test_batch_kmeans_without_adopt_is_refused_before_launch(params: dict) -> None:
    with pytest.raises(adapter.AdapterError) as info:
        adapter.build_config_overrides(params_with_reference(**params))
    assert str(info.value) == (
        "Batch mode with spherical K-means as the downstream source needs 'adopt' "
        "(e.g. {\"method\": \"spherical_kmeans\", \"K\": 4}); otherwise the run would stop "
        "after stage 03.")


@pytest.mark.parametrize("params", [
    dict(batch_yes=False, **KMEANS_ONLY),                                       # interactive: the review decides
    dict(batch_yes=True, adopt='{"method": "spherical_kmeans", "K": 4}', **KMEANS_ONLY),
    dict(batch_yes=True, joint_sets_k_mode="fixed", joint_sets_fixed_k=4, **KMEANS_ONLY),
    dict(batch_yes=True),                                                       # watson: the pipeline decides
    dict(batch_yes=True, joint_sets_method_watson=False, joint_sets_method_gmm=True),       # gmm
    dict(batch_yes=True, joint_sets_method_spherical_kmeans=True),              # K-means ticked, watson first
    dict(batch_yes=True, to_stage="02_orientation", **KMEANS_ONLY),             # 03 never runs
], ids=["interactive", "adopt-given", "fixed-k", "watson", "gmm", "kmeans-not-source", "stops-before-03"])
def test_the_batch_check_fires_only_in_its_case(params: dict) -> None:
    config = adapter.build_config_overrides(params_with_reference(**params))
    assert config["joint_sets"]["downstream_source"] in adapter.JOINT_SET_METHODS


@pytest.mark.parametrize(("redo", "refused"), [
    ("01_ingest", True), ("03_facets", True), ("04_edges", False), ("06_hazard", False)])
def test_a_batch_redo_is_checked_only_when_it_reruns_stage_03(redo: str, refused: bool) -> None:
    params = params_with_reference("redo_stage", redo=redo, batch_yes=True, **KMEANS_ONLY)
    if refused:
        with pytest.raises(adapter.AdapterError, match="Batch mode with spherical K-means"):
            adapter.build_config_overrides(params)
    else:
        assert adapter.build_config_overrides(params)["joint_sets"]["downstream_source"] == "spherical_kmeans"


# -- hidden fields are gated on their controller, never on emptiness -------- #


def test_fixed_k_is_written_only_under_k_mode_fixed() -> None:
    build = adapter.build_config_overrides
    hidden = build(params_with_reference(joint_sets_k_mode="auto", joint_sets_fixed_k=4))["joint_sets"]
    assert "fixed_k" not in hidden and hidden["k_mode"] == "auto"
    assert (hidden["k_min"], hidden["k_max"]) == (1, 8)

    shown = build(params_with_reference(joint_sets_k_mode="fixed", joint_sets_fixed_k=4))["joint_sets"]
    assert (shown["fixed_k"], shown["k_mode"]) == (4, "fixed")
    assert "k_min" not in shown and "k_max" not in shown       # hidden under fixed

    with pytest.raises(adapter.AdapterError, match="needs a whole number >= 1"):
        build(params_with_reference(joint_sets_k_mode="fixed", joint_sets_fixed_k=""))
    with pytest.raises(adapter.AdapterError, match=">= 1"):
        build(params_with_reference(joint_sets_k_mode="fixed", joint_sets_fixed_k=0))
    with pytest.raises(adapter.AdapterError, match="whole number"):
        build(params_with_reference(joint_sets_k_mode="fixed", joint_sets_fixed_k="four"))
    with pytest.raises(adapter.AdapterError, match="joint_sets_k_mode"):
        build(params_with_reference(joint_sets_k_mode="legacy"))


def test_bootstrap_and_input_normal_keys_follow_their_controllers() -> None:
    build = adapter.build_config_overrides
    off = build(params_with_reference(joint_sets_stability_bootstraps=50))
    assert "stability_bootstraps" not in off["joint_sets"]
    assert "bootstrap_restarts" not in off["joint_sets"]
    on = build(params_with_reference(joint_sets_crit_bootstrap=True, joint_sets_stability_bootstraps=50))
    assert on["joint_sets"]["stability_bootstraps"] == 50
    assert "bootstrap_stability" in on["joint_sets"]["criteria"]

    off = build(params_with_reference(facets_input_normal_orientation="pipeline"))
    assert "input_normal_orientation" not in off["facets"]
    assert "invalid_input_normal_policy" not in off["facets"]
    on = build(params_with_reference(facets_use_input_normals=True,
                                     facets_input_normal_orientation="pipeline"))
    assert on["facets"]["use_input_normals"] is True
    assert on["facets"]["input_normal_orientation"] == "pipeline"
    assert on["facets"]["invalid_input_normal_policy"] == "fail"


# -- text fields: empty = key omitted ---------------------------------------- #


def test_text_fields_parse_or_are_omitted() -> None:
    config = adapter.build_config_overrides(_every_option())
    assert config["facets"]["multiscale_radii_mult"] == [3.0, 5.0, 8.0]
    assert config["facets"]["max_neighbors"] == 64
    assert config["orientation"]["rotation"] == {"angle_deg": 12.5, "pivot": "centroid"}
    assert config["stereonet"]["face_override_dip_dipdir"] == [70.0, 135.0]
    assert config["point_density"]["radius_m"] == 1.5
    for mode in ("auto", "fixed_radius"):
        assert adapter.build_config_overrides(
            params_with_reference(facets_max_neighbors=mode))["facets"]["max_neighbors"] == mode


@pytest.mark.parametrize(("key", "value", "message"), [
    ("facets_max_neighbors", "0", "positive whole number"),
    ("facets_max_neighbors", "big", "facets_max_neighbors"),
    ("facets_max_neighbors", "", "facets_max_neighbors"),
    ("facets_multiscale_radii_mult", "3, x", "not a number"),
    ("orientation_rotation_angle_deg", "north", "not a number"),
    ("stereonet_face_override_dip_dipdir", "70", "two numbers"),
    ("stereonet_face_override_dip_dipdir", "70 135 2", "two numbers"),
    ("point_density_radius_m", "0", "must be > 0"),
    ("point_density_radius_m", "-1", "must be > 0"),
    ("point_density_radius_m", "wide", "not a number"),
])
def test_bad_text_fields_are_early_errors(key: str, value: str, message: str) -> None:
    with pytest.raises(adapter.AdapterError, match=message):
        adapter.build_config_overrides(params_with_reference(**{key: value}))


# -- reference / adopt (G1) -------------------------------------------------- #


@pytest.mark.parametrize("text", ["1.5, 2, 3", "1.5 2 3", "1.5,2,3", " 1.5 ,2\t3 "])
@pytest.mark.parametrize("mode", ["reference_point", "direction"])
def test_reference_xyz_builds_the_right_dict(text: str, mode: str) -> None:
    config = adapter.build_config_overrides(
        params_with_reference(reference_mode=mode, reference_xyz=text)
    )
    assert config["orientation"]["reference"] == {mode: [1.5, 2.0, 3.0]}
    assert list(config["orientation"]["reference"]) == [mode]        # exactly one key


@pytest.mark.parametrize(
    ("text", "message"),
    [("a b c", "not a number"), ("1 2", "three numbers"), ("1 2 3 4", "three numbers"),
     ("1 nan 3", "finite"), ("", "Fill the reference point")],
)
def test_bad_reference_xyz_is_an_early_error(text: str, message: str) -> None:
    with pytest.raises(adapter.AdapterError, match=message):
        adapter.build_config_overrides(params_with_reference(reference_xyz=text))


def test_a_zero_direction_and_an_unknown_mode_are_refused() -> None:
    with pytest.raises(adapter.AdapterError, match="zero vector"):
        adapter.build_config_overrides(
            params_with_reference(reference_mode="direction", reference_xyz="0 0 0"))
    with pytest.raises(adapter.AdapterError, match="reference_mode"):
        adapter.build_config_overrides(params_with_reference(reference_mode="upward"))
    # 'legacy_up' is a known token since G3b, refused outside the Legacy preset (tests below)


def test_adopt_is_omitted_a_string_or_a_json_object() -> None:
    assert "adopt" not in adapter.build_config_overrides(params_with_reference(adopt=""))["joint_sets"]
    assert adapter.build_config_overrides(
        params_with_reference(adopt="selected_valid"))["joint_sets"]["adopt"] == "selected_valid"
    assert adapter.build_config_overrides(
        params_with_reference(adopt='{"K": 3}'))["joint_sets"]["adopt"] == {"K": 3}
    assert adapter.build_config_overrides(
        params_with_reference(adopt='{"method": "watson", "K": 2}'))["joint_sets"]["adopt"] == {
            "method": "watson", "K": 2}
    for bad in ("selected", "[3]", "3", "{K: 3}"):
        with pytest.raises(adapter.AdapterError, match="adopt"):
            adapter.build_config_overrides(params_with_reference(adopt=bad))


def test_an_empty_reference_stops_before_the_pipeline_is_launched(tmp_path: Path, monkeypatch) -> None:
    """The early error goes to adapter_error.txt with exit 2; run_geohazard is never called
    and no config_overrides.json is written."""
    def never(_argv, _run_dir=None):
        raise AssertionError("the pipeline must not be launched")

    monkeypatch.setattr(adapter, "run_geohazard", never)
    params_file = tmp_path / "params.json"
    params_file.write_text(json.dumps(defaults_for("run")), encoding="utf-8")
    run_dir = tmp_path / "run"
    run_dir.mkdir()

    rc = adapter.main(["run", "--params", str(params_file), "--out", str(run_dir),
                       "--cloud=" + CLOUD])

    assert rc == 2
    assert (run_dir / "adapter_error.txt").read_text(encoding="utf-8") == (
        "ERROR: " + adapter.EMPTY_REFERENCE_MESSAGE + "\n")
    assert not (run_dir / "config_overrides.json").exists()
    assert not (run_dir / "outputs.json").exists()
    assert not (run_dir / "engine_version.json").exists()


# --------------------------------------------------------------------------- #
# The pipeline's own config module (sibling-dependent): the proof the plug
# speaks dd806ff
# --------------------------------------------------------------------------- #


def _pipeline_config_module():
    repo = str(SIBLING_CONFIG.parents[1])
    sys.path.insert(0, repo)
    try:
        import geohazard_pipeline.config as config_module   # read-only import
    finally:
        sys.path.remove(repo)
    return config_module


@sibling
def test_every_writable_key_exists_in_config_py_at_dd806ff() -> None:
    """KEY-EXISTENCE: every (section, field) the adapter can write is a dataclass
    field of the pipeline's config; every list name is in config.py's own tuples."""
    cfg_mod = _pipeline_config_module()
    base = cfg_mod.PipelineConfig()
    for section, field in adapter.writable_config_keys():
        sub = getattr(base, section)
        assert dataclasses.is_dataclass(sub), section
        assert field in {f.name for f in dataclasses.fields(sub)}, (section, field)
    assert adapter.JOINT_SET_METHODS == cfg_mod.JOINT_SET_METHODS
    assert adapter.JOINT_SET_CRITERIA == cfg_mod.JOINT_SET_CRITERIA
    assert adapter.WEDGE_EDGE_CATEGORIES == cfg_mod._MODE_LIST_SETS["stereonet.wedge_edge_categories"][0]
    assert adapter.GRID_MODES == cfg_mod._MODE_LIST_SETS["hazard.grid_modes"][0]
    assert adapter.RECORD_KEYS == cfg_mod.FAMILY_ENTRY_KEYS
    assert tuple(adapter.METHOD_FIELDS.values()) == cfg_mod.JOINT_SET_METHODS        # the order too
    assert tuple(adapter.CRITERION_FIELDS.values()) == cfg_mod.JOINT_SET_CRITERIA
    assert tuple(adapter.CATEGORY_FIELDS.values()) == adapter.WEDGE_EDGE_CATEGORIES
    assert tuple(adapter.GRID_MODE_FIELDS.values()) == adapter.GRID_MODES
    assert adapter.REFERENCE_MODES == cfg_mod.ORIENTATION_REFERENCE_KEYS
    assert set(spec_for("run").field("joint_sets_k_mode").choices) == set(cfg_mod.JOINT_SET_K_MODES)
    assert set(spec_for("run").field("kinematics_local_face_fallback").choices) == set(
        cfg_mod.LOCAL_FACE_FALLBACK_MODES)
    assert set(spec_for("run").field("facets_input_normal_orientation").choices) == set(
        cfg_mod.INPUT_NORMAL_ORIENTATION_MODES)
    assert set(spec_for("run").field("facets_invalid_input_normal_policy").choices) == set(
        cfg_mod.INVALID_INPUT_NORMAL_POLICIES)
    assert set(spec_for("run").field("point_density_kernel").choices) == set(
        cfg_mod._MODE_SETS["point_density.kernel"])
    assert set(spec_for("run").field("sectors_mode").choices) == set(cfg_mod._MODE_SETS["sectors.mode"])
    # G3b: the reference tokens, the legacy-mode choices and the convexity estimator
    assert spec_for("run").field("reference_mode").choices == (
        cfg_mod.ORIENTATION_REFERENCE_KEYS + cfg_mod.ORIENTATION_REFERENCE_TOKENS)
    assert spec_for("run").field("facets_growth_order").choices == cfg_mod.GROWTH_ORDER_MODES
    assert spec_for("run").field("joint_sets_em_mode").choices == cfg_mod.EM_MODES
    # config.py has no tuple for the estimator: its loader check names the two (config.py:1013-1014)
    assert spec_for("run").field("convexity_estimator").choices == ("validity_domain", "facet_centroid")
    # downstream source: every real choice is one the loader accepts; "auto" never reaches it
    choices = spec_for("run").field("joint_sets_downstream_source").choices
    assert choices[0] == adapter.DOWNSTREAM_AUTO
    assert tuple(choices[1:]) == cfg_mod._MODE_SETS["joint_sets.downstream_source"] == cfg_mod.JOINT_SET_METHODS


#: form defaults that are NOT the dataclass default, each with its reason
TRANSCRIPTION_EXCEPTIONS = {
    "kinematics_friction_deg": "audited preset 34.0 (decision 7); the engine's None means 30",
    "joint_sets_fixed_k": "spec 2.3: 3 shown under K mode 'fixed'; the engine's None = unset",
    "joint_sets_downstream_source": "G3c: 'auto' = the first ticked method; with the default "
                                    "tick (watson only) it sends watson, the engine default",
}


@sibling
def test_every_scalar_default_is_the_dataclass_default() -> None:
    """Transcription, not invention: every scalar field's default equals the
    config.py default at dd806ff, except the two documented ones; an empty text
    field stands for the engine's own None / empty tuple."""
    cfg_mod = _pipeline_config_module()
    base = cfg_mod.PipelineConfig()
    spec = spec_for("run")
    for key, (section, field) in {**adapter._CONFIG_MAP, **adapter._LEGACY_CONFIG_MAP}.items():
        form_default = spec.field(key).default
        engine_default = getattr(getattr(base, section), field)
        if key in TRANSCRIPTION_EXCEPTIONS:
            assert form_default != engine_default, key
            continue
        if spec.field(key).type == "str" and form_default == "":
            assert engine_default in (None, ()), (key, engine_default)
            continue
        assert form_default == engine_default, (key, form_default, engine_default)
    config = adapter.build_config_overrides(params_with_reference())
    assert tuple(config["joint_sets"]["criteria"]) == cfg_mod.JOINT_SET_DEFAULT_CRITERIA
    assert tuple(config["joint_sets"]["methods"]) == base.joint_sets.methods
    assert tuple(config["stereonet"]["wedge_edge_categories"]) == base.stereonet.wedge_edge_categories
    assert tuple(config["hazard"]["grid_modes"]) == base.hazard.grid_modes
    assert config["random_seed"] == base.random_seed
    assert config["joint_sets"]["downstream_source"] == base.joint_sets.downstream_source


STRICT_CASES = {
    "defaults": {},
    "all_methods": {"joint_sets_method_spherical_kmeans": True, "joint_sets_method_gmm": True},
    # G3c: one method only, downstream source auto -> that method
    "kmeans_only": {"joint_sets_method_watson": False, "joint_sets_method_spherical_kmeans": True},
    "gmm_only": {"joint_sets_method_watson": False, "joint_sets_method_gmm": True},
    "fixed_k": {"joint_sets_k_mode": "fixed", "joint_sets_fixed_k": 4},
    "bootstrap": {"joint_sets_crit_bootstrap": True},
    "families_exclusions": {"stereonet_exclude_sets": "0 62 135 10; 2 80 300 10",
                            "kinematics_declared_joint_families": "1 45 90 10",
                            "kinematics_face_surface_families": "3 70 200 15"},
    "ask_exclusion": {"stereonet_ask_exclusion": True},
    "all_waivers": {k: True for k in WAIVER_KEYS},
    "text_fields": {"facets_multiscale_radii_mult": "3, 5, 8", "orientation_rotation_angle_deg": "12.5",
                    "stereonet_face_override_dip_dipdir": "70, 135", "facets_max_neighbors": "64",
                    "point_density_radius_m": "1.5"},
    "input_normals": {"facets_use_input_normals": True, "facets_input_normal_orientation": "pipeline",
                      "facets_invalid_input_normal_policy": "replace_with_computed"},
    "adopt_string": {"adopt": "selected_valid"},
    "adopt_object": {"adopt": '{"K": 3}'},
    "direction": {"reference_mode": "direction", "reference_xyz": "0.3 -0.5 0.8"},
}


@sibling
@pytest.mark.parametrize("case", sorted(STRICT_CASES))
def test_the_pipelines_strict_loader_accepts_every_built_config(
    tmp_path: Path, capsys, case: str
) -> None:
    PipelineConfig = _pipeline_config_module().PipelineConfig
    config = adapter.build_config_overrides(params_with_reference(**STRICT_CASES[case]))
    path = tmp_path / "config_overrides.json"
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")

    cfg = PipelineConfig.from_json(path)            # a refusal is SystemExit -> the test fails
    printed = capsys.readouterr()
    text = printed.out + printed.err
    assert "WARNING" not in text, text
    assert "deprecated" not in text.lower(), text

    # the values landed on the canonical keys, nothing on the retired ones
    assert cfg.kinematics.friction_deg == 34.0
    assert cfg.stereonet.display_friction_deg is None
    assert cfg.edges.min_chain_length_m == 0.4
    assert cfg.stereonet.min_chain_length_m == 0.0
    assert cfg.hazard.friction_sweep_deg == (25.0, 30.0, 35.0, 40.0)   # the engine default, untouched
    assert cfg.assume_yes is False
    assert not getattr(cfg, "deprecated_keys_used", ())
    given = set(getattr(cfg, "given_keys", ()))
    assert not given & set(adapter.RETIRED_CONFIG_KEYS)
    assert cfg.stereonet.wedge_edge_categories == adapter.WEDGE_EDGE_CATEGORIES
    assert cfg.hazard.grid_modes == ("face", "plan")

    overrides = STRICT_CASES[case]
    expected_methods = {
        "all_methods": ("watson", "spherical_kmeans", "gmm"),
        "kmeans_only": ("spherical_kmeans",),
        "gmm_only": ("gmm",),
    }.get(case, ("watson",))
    assert cfg.joint_sets.methods == expected_methods
    assert cfg.joint_sets.downstream_source == expected_methods[0]      # auto: the first ticked
    if case == "fixed_k":
        assert (cfg.joint_sets.fixed_k, cfg.joint_sets.k_mode) == (4, "fixed")
        assert "joint_sets.k_min" not in given and "joint_sets.k_max" not in given
    else:
        assert (cfg.joint_sets.fixed_k, cfg.joint_sets.k_mode) == (None, "auto")
        assert (cfg.joint_sets.k_min, cfg.joint_sets.k_max) == (1, 8)
    if case == "bootstrap":
        assert cfg.joint_sets.criteria == adapter.JOINT_SET_CRITERIA
        assert "joint_sets.stability_bootstraps" in given
    else:
        assert cfg.joint_sets.criteria == ("silhouette_axial", "elbow_kneedle", "calinski_harabasz_axial")
        assert "joint_sets.stability_bootstraps" not in given
    if case == "families_exclusions":
        assert cfg.stereonet.exclude_sets == (
            {"id": 0, "dip": 62.0, "dip_direction": 135.0, "tolerance_deg": 10.0},
            {"id": 2, "dip": 80.0, "dip_direction": 300.0, "tolerance_deg": 10.0})
        assert cfg.kinematics.declared_joint_families == (
            {"id": 1, "dip": 45.0, "dip_direction": 90.0, "tolerance_deg": 10.0},)
        assert cfg.kinematics.face_surface_families == (
            {"id": 3, "dip": 70.0, "dip_direction": 200.0, "tolerance_deg": 15.0},)
    elif case == "ask_exclusion":
        assert cfg.stereonet.exclude_sets == ()
    else:
        assert cfg.stereonet.exclude_sets == (-1,)
        assert cfg.kinematics.declared_joint_families == ()
        assert cfg.kinematics.face_surface_families == ()
    if case == "all_waivers":
        for key in WAIVER_KEYS:
            section, field = adapter._CONFIG_MAP[key]
            assert getattr(getattr(cfg, section), field) is True, key
    else:
        assert cfg.orientation.allow_unverified_outward is False
        assert cfg.ingest.allow_prefix_matching is False
    if case == "text_fields":
        assert cfg.facets.multiscale_radii_mult == (3.0, 5.0, 8.0)
        assert cfg.facets.max_neighbors == 64
        assert cfg.orientation.rotation == {"angle_deg": 12.5, "pivot": "centroid"}
        assert cfg.stereonet.face_override_dip_dipdir == (70.0, 135.0)
        assert cfg.point_density.radius_m == 1.5
    else:
        assert cfg.facets.multiscale_radii_mult == ()
        assert cfg.facets.max_neighbors == "auto"
        assert cfg.orientation.rotation is None
        assert cfg.stereonet.face_override_dip_dipdir is None
        assert cfg.point_density.radius_m is None
    if case == "input_normals":
        assert cfg.facets.use_input_normals is True
        assert cfg.facets.input_normal_orientation == "pipeline"
        assert cfg.facets.invalid_input_normal_policy == "replace_with_computed"
    else:
        assert cfg.facets.use_input_normals is False
        assert "facets.input_normal_orientation" not in given
    if case == "adopt_string":
        assert cfg.joint_sets.adopt == "selected_valid"
    elif case == "adopt_object":
        assert cfg.joint_sets.adopt == {"K": 3}
    else:
        assert cfg.joint_sets.adopt is None
    if case == "direction":
        assert cfg.orientation.reference == {"direction": [0.3, -0.5, 0.8]}
    else:
        assert cfg.orientation.reference == {"reference_point": [607760.0, 5047840.0, -10.0]}
    assert set(overrides) <= set(spec_for("run").keys)        # every case is a real form key


@sibling
def test_a_pipeline_stop_with_a_message_is_exit_1_and_persisted(tmp_path: Path, monkeypatch, capsys) -> None:
    """Every dd806ff stop is SystemExit('<text>') (gap analysis section 3.4). The
    adapter must not crash on it (the v1 `int(exc.code)` did, G1 smoke run): the
    text goes to stderr and adapter_error.txt, and the exit status is 1."""
    import types

    message = ("03_facets / orientation: component 0 (12075 valid points) is ambiguous against "
               "the orientation reference: mean alignment m = -0.0297604, |m| <= "
               "orientation.min_reference_margin = 0.1.")

    def fake_main(argv):
        raise SystemExit(message)

    package = types.ModuleType("geohazard_pipeline")
    package.__path__ = []
    main_module = types.ModuleType("geohazard_pipeline.main")
    main_module.main = fake_main
    monkeypatch.setitem(sys.modules, "geohazard_pipeline", package)
    monkeypatch.setitem(sys.modules, "geohazard_pipeline.main", main_module)

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    assert adapter.run_geohazard(["x.txt"], run_dir) == 1
    assert message in capsys.readouterr().err
    assert (run_dir / "adapter_error.txt").read_text(encoding="utf-8") == "ERROR: " + message + "\n"

    main_module.main = lambda argv: (_ for _ in ()).throw(SystemExit(2))
    assert adapter.run_geohazard(["x.txt"], run_dir) == 2       # an int code passes through
    main_module.main = lambda argv: None
    assert adapter.run_geohazard(["x.txt"], run_dir) == 0


@sibling
def test_the_strict_loader_still_refuses_what_the_old_plug_sent(tmp_path: Path) -> None:
    """Why G1 exists: the v1 keys are refused or warned on at dd806ff."""
    PipelineConfig = _pipeline_config_module().PipelineConfig
    path = tmp_path / "old.json"
    path.write_text(json.dumps({"stereonet": {"exclude_sets": [2]}}), encoding="utf-8")
    with pytest.raises(SystemExit, match="bare set id"):
        PipelineConfig.from_json(path)


@sibling
@pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")
def test_pipeline_version_reads_the_siblings_head() -> None:
    info = adapter.pipeline_version()
    assert info["engine"] == "geohazard"
    assert re.fullmatch(r"[0-9a-f]{40}", info["pipeline_commit"]), info
    assert isinstance(info["dirty"], bool)
    assert "git_error" not in info


# --------------------------------------------------------------------------- #
# Command building (the acceptance string-compares)
# --------------------------------------------------------------------------- #


def test_fresh_run_to_03_matches_a_hand_written_command(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(adapter, "_tag_suffix", lambda now=None: "101112")
    params = {**defaults_for("run"), "to_stage": "03_facets", "tag": "test"}
    argv = adapter.build_cli_argv("run", params, {"cloud": CLOUD}, tmp_path)

    hand_written = [
        CLOUD,
        "--config", str(tmp_path / "config_overrides.json"),
        "--to", "03_facets",
        "--runs-dir", str(tmp_path),
        "--tag", "test_101112",
    ]
    assert argv == hand_written
    assert CLOUD in argv  # spaces intact


def test_the_tag_gets_the_launch_time_suffix(tmp_path: Path) -> None:
    params = {**defaults_for("run"), "tag": "wall"}
    argv = adapter.build_cli_argv("run", params, {"cloud": "a.txt"}, tmp_path)
    tag = argv[argv.index("--tag") + 1]
    assert re.fullmatch(r"wall_\d{6}", tag), tag
    assert adapter._tag_suffix(__import__("datetime").datetime(2026, 11, 8, 9, 5, 7)) == "090507"


def _previous_run(root: Path) -> Path:
    """A previous studio run: studio run folder > native folder > stages; the
    run_card (resolved_run.json) is the picked artifact."""
    native = root / "old_studio_run" / "2026-08-20_10-00-00"
    (native / "05_stereonet").mkdir(parents=True)
    (native / "manifest.json").write_text(
        json.dumps({"input_file": r"D:\clouds\cloud.las"}), encoding="utf-8")
    (native / "resolved_run.json").write_text("{}", encoding="utf-8")
    (root / "old_studio_run" / "manifest.json").write_text("{}", encoding="utf-8")   # the studio's own
    return native


def test_resume_redo_05_matches_a_hand_written_command(tmp_path: Path) -> None:
    old_native = _previous_run(tmp_path)
    run_card = old_native / "resolved_run.json"

    new_run = tmp_path / "new_studio_run"
    new_run.mkdir()
    params = {**defaults_for("redo_stage"), "redo": "05_stereonet", "batch_yes": True}
    argv = adapter.build_cli_argv(
        "redo_stage", params, {"previous_run": str(run_card)}, new_run
    )

    hand_written = [
        r"D:\clouds\cloud.las",
        "--config", str(new_run / "config_overrides.json"),
        "--to", "06_hazard",
        "--resume", str(old_native.resolve()),
        "--redo", "05_stereonet",
        "--runs-dir", str(new_run),
        "--yes",
    ]
    assert argv == hand_written


def test_run_requires_the_cloud_input(tmp_path: Path) -> None:
    with pytest.raises(adapter.AdapterError, match="pick the point cloud"):
        adapter.build_cli_argv("run", defaults_for("run"), {}, tmp_path)
    with pytest.raises(adapter.AdapterError, match="pick the point cloud"):
        adapter.build_cli_argv("run", defaults_for("run"), {"cloud": "  "}, tmp_path)


def test_run_accepts_a_picked_artifact(tmp_path: Path) -> None:
    argv = adapter.build_cli_argv(
        "run", defaults_for("run"), {"cloud": r"D:\ws\runs\x\canonical.laz"}, tmp_path
    )
    assert argv[0] == r"D:\ws\runs\x\canonical.laz"
    assert "--tag" not in argv     # empty tag not passed
    assert "--yes" not in argv     # batch off by default
    assert "--resume" not in argv


def test_redo_walks_up_from_the_run_card_or_any_deeper_artifact(tmp_path: Path) -> None:
    native = _previous_run(tmp_path)
    assert adapter._native_run_dir_of(str(native / "resolved_run.json")) == native.resolve()
    deep_artifact = native / "05_stereonet" / "wedge_chains.csv"
    deep_artifact.write_text("a,b\n", encoding="utf-8")
    assert adapter._native_run_dir_of(str(deep_artifact)) == native.resolve()


def test_redo_rejects_a_file_outside_any_run(tmp_path: Path) -> None:
    stray = tmp_path / "stray.csv"
    stray.write_text("x", encoding="utf-8")
    with pytest.raises(adapter.AdapterError, match="not inside a geohazard run"):
        adapter._native_run_dir_of(str(stray))
    with pytest.raises(adapter.AdapterError, match="run_card"):
        adapter._native_run_dir_of("")


def test_redo_reports_a_manifest_without_input_file(tmp_path: Path) -> None:
    native = tmp_path / "2026-08-20_10-00-00"
    (native / "05_stereonet").mkdir(parents=True)
    (native / "manifest.json").write_text("{}", encoding="utf-8")
    (native / "resolved_run.json").write_text("{}", encoding="utf-8")

    params = {**defaults_for("redo_stage")}
    with pytest.raises(adapter.AdapterError, match="no input_file"):
        adapter.build_cli_argv(
            "redo_stage", params, {"previous_run": str(native / "resolved_run.json")}, tmp_path
        )


# --------------------------------------------------------------------------- #
# outputs.json collection - on the file list of a real dd806ff run
# (gap analysis section 7: run A multi_facet.txt to 06, plus run B's
# 03_facets/joint_sets/<method>/ folders and comparison.csv)
# --------------------------------------------------------------------------- #

DD806FF_TREE = {
    1: ["01_ingest/_DONE.json", "01_ingest/columns.json", "01_ingest/extras.npz",
        "01_ingest/points_xyz.npy", "01_ingest/spacing.json"],
    2: ["02_orientation/_DONE.json", "02_orientation/orientation.json"],
    3: ["03_facets/_DONE.json", "03_facets/facets.csv", "03_facets/joint_sets.csv",
        "03_facets/joint_set_membership.csv", "03_facets/outward_orientation.json",
        "03_facets/point_attrs.npz", "03_facets/labeled_cloud.las", "03_facets/labeled_cloud.txt",
        "03_facets/joint_sets/comparison.csv"],
    4: ["04_edges/_DONE.json", "04_edges/edges.csv", "04_edges/chains.csv",
        "04_edges/merge_candidates.csv", "04_edges/degenerate_contacts.csv",
        "04_edges/point_attrs.npz", "04_edges/labeled_cloud.las", "04_edges/labeled_cloud.txt"],
    5: ["05_stereonet/_DONE.json", "05_stereonet/kinematic_summary.json",
        "05_stereonet/kinematics_record.json", "05_stereonet/face_orientation.json",
        "05_stereonet/wedge_chains.csv", "05_stereonet/facet_kinematics.csv",
        "05_stereonet/lineations.csv", "05_stereonet/edges_wedge_feasible.csv",
        "05_stereonet/sectors.csv", "05_stereonet/centreline.csv",
        "05_stereonet/stereonet_panels.png", "05_stereonet/stereonet_panels.pdf",
        "05_stereonet/stereonet_planes.png", "05_stereonet/stereonet_planes.pdf",
        "05_stereonet/panel_A_convex.png", "05_stereonet/panel_B_concave.png",
        "05_stereonet/panel_E_uncertain.png", "05_stereonet/point_attrs.npz",
        "05_stereonet/edges_wedge_feasible.txt", "05_stereonet/edges_wedge_feasible.las",
        "05_stereonet/labeled_cloud.las", "05_stereonet/labeled_cloud.txt"],
    6: ["06_hazard/_DONE.json", "06_hazard/LAYER_GUIDE.txt", "06_hazard/grid_cells_face.csv",
        "06_hazard/grid_cells_plan.csv", "06_hazard/nodes.csv", "06_hazard/edge_lengths.csv",
        "06_hazard/set_spacing.csv", "06_hazard/edge_length_distribution.png",
        "06_hazard/edge_length_distribution.pdf",
        "06_hazard/map_face_wedge_frac.png", "06_hazard/map_face_wedge_frac.pdf",
        "06_hazard/map_plan_wedge_frac.png", "06_hazard/map_plan_wedge_frac.pdf",
        "06_hazard/point_attrs.npz", "06_hazard/labeled_cloud.las", "06_hazard/labeled_cloud.txt"],
}

#: the eight files of every 03_facets/joint_sets/<method>/ folder (gap section 7, run B)
METHOD_FOLDER_FILES = ("assignments.csv", "centres.csv", "criteria.csv", "criteria_plot_data.json",
                       "criteria_{m}.png", "manifest.json", "per_k.csv", "stereonet_{m}.png")


def make_native(run_dir: Path, *, to_stage: int = 6,
                methods=("watson", "spherical_kmeans", "gmm")) -> Path:
    """Fabricate the native run folder of a dd806ff run up to the given stage."""
    native = run_dir / "2026-11-06_20-52-25_mf"
    native.mkdir(parents=True)
    for name in ("manifest.json", "resolved_run.json", "config_used.json"):
        (native / name).write_text("{}", encoding="utf-8")
    names = []
    for stage, files in DD806FF_TREE.items():
        if stage <= to_stage:
            names.extend(files)
    if to_stage >= 3:
        for method in methods:
            names.extend("03_facets/joint_sets/{0}/{1}".format(method, f.format(m=method))
                         for f in METHOD_FOLDER_FILES)
    for name in names:
        path = native / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")
    return native


def _no_excluded_files(outputs: dict) -> None:
    for files in outputs.values():
        for name in files:
            assert "labeled_cloud" not in name, name
            assert not name.endswith((".pdf", ".npz", ".npy")), name


def test_collect_outputs_full_run(tmp_path: Path) -> None:
    native = make_native(tmp_path)
    outputs = adapter.collect_outputs(tmp_path)
    s = native.name + "/"

    assert tuple(outputs) == OUTPUT_KEYS                     # every section-2.8 key, in order
    assert outputs["run_card"] == [s + "resolved_run.json"]
    assert outputs["run_manifest"] == [s + "manifest.json"]  # no engine_version.json written here
    assert outputs["config_used"] == [s + "config_used.json"]
    assert outputs["stage_reports"] == [s + st + "/_DONE.json" for st in adapter.STAGES]
    assert outputs["ingest"] == [s + "01_ingest/columns.json", s + "01_ingest/spacing.json"]
    assert outputs["orientation"] == [s + "02_orientation/orientation.json",
                                      s + "03_facets/outward_orientation.json"]
    assert outputs["facets"] == [s + "03_facets/facets.csv"]
    assert outputs["joint_sets"] == [s + "03_facets/joint_sets.csv",
                                     s + "03_facets/joint_set_membership.csv"]
    expected_search = []
    for method in ("gmm", "spherical_kmeans", "watson"):           # folder order (sorted)
        expected_search += [s + "03_facets/joint_sets/{0}/{1}".format(method, n)
                            for n in adapter.JOINT_SET_SEARCH_FILES]
    expected_search.append(s + "03_facets/joint_sets/comparison.csv")
    assert outputs["joint_set_search"] == expected_search
    assert outputs["joint_set_figures"] == (
        [s + "03_facets/joint_sets/{0}/stereonet_{0}.png".format(m) for m in ("gmm", "spherical_kmeans", "watson")]
        + [s + "03_facets/joint_sets/{0}/criteria_{0}.png".format(m) for m in ("gmm", "spherical_kmeans", "watson")])
    assert outputs["edges"] == [s + "04_edges/" + n for n in (
        "edges.csv", "chains.csv", "merge_candidates.csv", "degenerate_contacts.csv")]
    assert outputs["kinematics"] == [s + "05_stereonet/" + n for n in (
        "kinematic_summary.json", "kinematics_record.json", "face_orientation.json")]
    assert outputs["kinematic_tables"] == [s + "05_stereonet/" + n for n in (
        "wedge_chains.csv", "facet_kinematics.csv", "lineations.csv", "edges_wedge_feasible.csv",
        "sectors.csv", "centreline.csv")]
    assert outputs["stereonet_figures"] == sorted(
        s + "05_stereonet/" + n for n in (
            "panel_A_convex.png", "panel_B_concave.png", "panel_E_uncertain.png",
            "stereonet_panels.png", "stereonet_planes.png"))
    assert outputs["hazard_tables"] == [s + "06_hazard/" + n for n in (
        "grid_cells_face.csv", "grid_cells_plan.csv", "nodes.csv", "edge_lengths.csv", "set_spacing.csv")]
    assert outputs["hazard_maps"] == [s + "06_hazard/map_face_wedge_frac.png",
                                      s + "06_hazard/map_plan_wedge_frac.png",
                                      s + "06_hazard/edge_length_distribution.png"]
    assert outputs["layer_guide"] == [s + "06_hazard/LAYER_GUIDE.txt"]
    _no_excluded_files(outputs)


def test_collect_outputs_registers_engine_version_under_run_manifest(tmp_path: Path) -> None:
    native = make_native(tmp_path, to_stage=1)
    (tmp_path / "engine_version.json").write_text("{}", encoding="utf-8")
    outputs = adapter.collect_outputs(tmp_path)
    assert outputs["run_manifest"] == [native.name + "/manifest.json", "engine_version.json"]


def test_collect_outputs_partial_run_omits_later_stages(tmp_path: Path) -> None:
    make_native(tmp_path, to_stage=3, methods=("watson",))
    outputs = adapter.collect_outputs(tmp_path)

    assert set(outputs) == {"run_card", "run_manifest", "config_used", "stage_reports", "ingest",
                            "orientation", "facets", "joint_sets", "joint_set_search",
                            "joint_set_figures"}
    assert len(outputs["stage_reports"]) == 3
    assert len(outputs["joint_set_search"]) == len(adapter.JOINT_SET_SEARCH_FILES) + 1  # + comparison
    _no_excluded_files(outputs)


def test_a_k1_run_has_no_joint_set_search(tmp_path: Path) -> None:
    """multi_facet.txt (7 facets): no joint_sets/ folder at all - the keys are absent."""
    native = make_native(tmp_path, to_stage=4, methods=())
    shutil.rmtree(native / "03_facets" / "joint_sets")
    outputs = adapter.collect_outputs(tmp_path)
    assert "joint_set_search" not in outputs
    assert "joint_set_figures" not in outputs
    assert "edges" in outputs


def test_a_run_without_the_identity_card_still_registers_the_manifest(tmp_path: Path) -> None:
    native = make_native(tmp_path, to_stage=1)
    (native / "resolved_run.json").unlink()
    (native / "config_used.json").unlink()
    outputs = adapter.collect_outputs(tmp_path)
    assert outputs["run_manifest"] == [native.name + "/manifest.json"]
    assert "run_card" not in outputs and "config_used" not in outputs


def test_collect_outputs_without_a_native_folder(tmp_path: Path) -> None:
    assert adapter.collect_outputs(tmp_path) == {}


def test_declared_outputs_match_what_collect_can_produce(engine) -> None:
    """Every key collect_outputs may emit is declared in the manifest, with the
    section-2.8 types, for both actions."""
    for action in engine.actions:
        declared = {slot.key: slot.type for slot in action.outputs}
        assert tuple(declared) == OUTPUT_KEYS, action.id
        assert declared == {
            "run_card": "report", "run_manifest": "report", "config_used": "report",
            "stage_reports": "report", "ingest": "report", "orientation": "report",
            "facets": "table", "joint_sets": "table", "joint_set_search": "table",
            "joint_set_figures": "figure", "edges": "table", "kinematics": "report",
            "kinematic_tables": "table", "stereonet_figures": "figure", "hazard_tables": "table",
            "hazard_maps": "map", "layer_guide": "report",
        }


# --------------------------------------------------------------------------- #
# engine_version.json
# --------------------------------------------------------------------------- #


class _Completed:
    def __init__(self, returncode: int, stdout: str = "", stderr: str = "") -> None:
        self.returncode, self.stdout, self.stderr = returncode, stdout, stderr


def test_engine_version_records_the_siblings_commit_and_dirtiness(tmp_path: Path, monkeypatch) -> None:
    calls = []

    def fake_run(argv, **kwargs):
        calls.append((tuple(argv), kwargs.get("cwd")))
        if argv[:2] == ["git", "rev-parse"]:
            return _Completed(0, "dd806ffc19e3f7131409827b492d1db473c60a63\n")
        return _Completed(0, " M run_pipeline.py\n")

    monkeypatch.setattr(adapter.subprocess, "run", fake_run)
    path = adapter.write_engine_version(tmp_path)
    assert path == tmp_path / "engine_version.json"
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "engine": "geohazard", "pipeline_commit": "dd806ffc19e3f7131409827b492d1db473c60a63", "dirty": True}
    assert all(cwd == str(adapter.GEOHAZARD_REPO) for _, cwd in calls)   # asked in the sibling
    assert calls[1][0] == ("git", "status", "--porcelain", "--untracked-files=no")


def test_engine_version_is_never_fatal_without_git(tmp_path: Path, monkeypatch) -> None:
    def no_git(argv, **kwargs):
        raise FileNotFoundError("git")

    monkeypatch.setattr(adapter.subprocess, "run", no_git)
    path = adapter.write_engine_version(tmp_path)
    info = json.loads(path.read_text(encoding="utf-8"))
    assert (info["engine"], info["pipeline_commit"], info["dirty"]) == ("geohazard", None, None)
    assert "git" in info["git_error"]

    monkeypatch.setattr(adapter.subprocess, "run",
                        lambda argv, **kw: _Completed(128, "", "fatal: not a git repository"))
    info = json.loads(adapter.write_engine_version(tmp_path).read_text(encoding="utf-8"))
    assert info["pipeline_commit"] is None and "not a git repository" in info["git_error"]


# --------------------------------------------------------------------------- #
# main(): end to end around a fake pipeline
# --------------------------------------------------------------------------- #


def test_main_registers_everything_after_a_successful_run(tmp_path: Path, monkeypatch) -> None:
    params_file = tmp_path / "params.json"
    params_file.write_text(json.dumps(params_with_reference(adopt="selected_valid")), encoding="utf-8")
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    launched = []

    def fake_pipeline(argv, run_dir_arg=None):
        launched.append(argv)
        make_native(run_dir)
        return 0

    monkeypatch.setattr(adapter, "run_geohazard", fake_pipeline)
    monkeypatch.setattr(adapter, "pipeline_version",
                        lambda: {"engine": "geohazard", "pipeline_commit": "abc", "dirty": False})

    rc = adapter.main(["run", "--params", str(params_file), "--out", str(run_dir), "--cloud=" + CLOUD])

    assert rc == 0
    assert launched[0][0] == CLOUD
    config = json.loads((run_dir / "config_overrides.json").read_text(encoding="utf-8"))
    assert config["joint_sets"]["adopt"] == "selected_valid"
    assert json.loads((run_dir / "engine_version.json").read_text(encoding="utf-8"))["pipeline_commit"] == "abc"
    outputs = json.loads((run_dir / "outputs.json").read_text(encoding="utf-8"))
    assert tuple(outputs) == OUTPUT_KEYS
    assert outputs["run_manifest"][1] == "engine_version.json"
    assert not (run_dir / "adapter_error.txt").exists()


def test_main_keeps_the_pipelines_exit_code_and_still_records_the_version(tmp_path: Path, monkeypatch) -> None:
    params_file = tmp_path / "params.json"
    params_file.write_text(json.dumps(params_with_reference()), encoding="utf-8")
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    monkeypatch.setattr(adapter, "run_geohazard", lambda argv, run_dir_arg=None: 1)
    monkeypatch.setattr(adapter, "pipeline_version",
                        lambda: {"engine": "geohazard", "pipeline_commit": "abc", "dirty": False})

    rc = adapter.main(["run", "--params", str(params_file), "--out", str(run_dir), "--cloud=" + CLOUD])

    assert rc == 1
    assert (run_dir / "engine_version.json").exists()
    assert not (run_dir / "outputs.json").exists()


def test_adapter_error_is_persisted_for_the_shell(tmp_path: Path) -> None:
    """An early failure exits 2 AND leaves adapter_error.txt in the run folder
    (approved 2026-08-27) - interactive consoles close, the file stays."""
    params_file = tmp_path / "params.json"
    params_file.write_text(json.dumps(params_with_reference()), encoding="utf-8")

    rc = adapter.main(["run", "--params", str(params_file), "--out", str(tmp_path)])

    assert rc == 2  # no cloud given
    assert not (tmp_path / "outputs.json").exists()
    error_text = (tmp_path / "adapter_error.txt").read_text(encoding="utf-8")
    assert "pick the point cloud" in error_text


# =========================================================================== #
# G3b (2026-11-10): the two presets - presets_run.json, both actions
# =========================================================================== #

PRESETS_FILE = ENGINE_DIR / "presets_run.json"
LEGACY_WARNING = ("Reproduces the August 2026 results; not for new analyses. For the published walls "
                  "also tick 'Use the cloud's normals'.")


def preset_params(name: str, action: str = "run", **overrides) -> dict:
    """What the shell sends for a preset: its values over the params defaults
    (set_values), plus the preset's name in params.json (A4)."""
    spec = spec_for(action)
    presets = load_presets(PRESETS_FILE, spec, engine="geohazard", action=action)
    return {**spec.validate(dict(presets.get(name).values)), "preset": name, **overrides}


@pytest.mark.parametrize("action", ["run", "redo_stage"])
def test_the_presets_file_passes_the_shells_own_loader(engine, action: str) -> None:
    declared = engine.action(action)
    assert declared.presets == "presets_run.json"
    presets = load_presets(engine.presets_path(declared), load_params(engine.params_path(declared)),
                           engine="geohazard", action=action)
    assert presets.names == ("audited", "legacy_aug2026")
    assert presets.default == "audited"
    assert (presets.get("audited").label, presets.get("audited").warning) == ("Audited (default)", "")
    legacy = presets.get("legacy_aug2026")
    assert (legacy.label, legacy.warning) == ("Legacy reproduction (Aug 2026)", LEGACY_WARNING)
    assert "presets transcribed from configs/*.json at dd806ff" in (
        ENGINE_DIR / "engine.yaml").read_text(encoding="utf-8")


@pytest.mark.parametrize("action", ["run", "redo_stage"])
def test_every_preset_named_in_a_visible_when_exists(action: str) -> None:
    spec = spec_for(action)
    names = load_presets(PRESETS_FILE, spec).names
    used = {value for field in spec if field.visible_when is not None
            and field.visible_when.field == "preset" for value in field.visible_when.values}
    assert used == {"audited", "legacy_aug2026"}
    assert used <= set(names)


def test_the_audited_preset_is_the_form_defaults() -> None:
    """Choosing 'audited' changes nothing in a fresh form: its values ARE the defaults."""
    assert {k: v for k, v in preset_params("audited").items() if k != "preset"} == defaults_for("run")


# -- equivalence with the two example configs (the decision: field for field) - #

PRESET_EXAMPLES = {"audited": "default_example.json", "legacy_aug2026": "legacy_reproduction.json"}


def _plain(value):
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    return value


@sibling
@pytest.mark.parametrize("preset", sorted(PRESET_EXAMPLES))
def test_each_preset_builds_its_example_config_field_for_field(preset: str) -> None:
    """Every key the example file sets is sent with the same value (Audited:
    orientation.reference is the operator's; a null in the file = not sent),
    and every EXTRA key the adapter writes is the config.py dataclass default -
    so the run is the example's, semantically."""
    defaults = dataclasses.asdict(_pipeline_config_module().PipelineConfig())
    example = json.loads((SIBLING_CONFIG.parents[1] / "configs" / PRESET_EXAMPLES[preset]).read_text(
        encoding="utf-8"))
    config = adapter.build_config_overrides(preset_params(preset, reference_xyz=REFERENCE))

    for section, values in example.items():
        for key, value in values.items():
            if preset == "audited" and (section, key) == ("orientation", "reference"):
                continue
            sent = config.get(section, {}).get(key, None)
            assert _plain(sent) == _plain(value), (section, key, sent, value)
    extra = []
    for section, values in config.items():
        if not isinstance(values, dict):
            assert values == defaults[section], section
            continue
        for key, value in values.items():
            if key in example.get(section, {}):
                continue
            if preset == "audited" and (section, key) == ("orientation", "reference"):
                continue
            extra.append("{0}.{1}".format(section, key))
            assert _plain(value) == _plain(defaults[section][key]), (section, key, value)
    assert extra                                    # the adapter writes its form explicitly


@sibling
@pytest.mark.parametrize(("case", "preset", "overrides"), [
    ("audited", "audited", {}),
    ("legacy", "legacy_aug2026", {}),
    ("legacy_input_normals", "legacy_aug2026", {"facets_use_input_normals": True}),
], ids=["audited", "legacy", "legacy_input_normals"])
def test_the_strict_loader_accepts_the_preset_configs(
    tmp_path: Path, capsys, case: str, preset: str, overrides: dict
) -> None:
    config = adapter.build_config_overrides(preset_params(preset, reference_xyz=REFERENCE, **overrides))
    path = tmp_path / "config_overrides.json"
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    cfg = _pipeline_config_module().PipelineConfig.from_json(path)
    printed = capsys.readouterr()
    assert "WARNING" not in printed.out + printed.err
    assert "deprecated" not in (printed.out + printed.err).lower()
    if preset == "audited":
        assert cfg.orientation.reference == {"reference_point": [607760.0, 5047840.0, -10.0]}
        assert (cfg.joint_sets.em_mode, cfg.kinematics.legacy_mode) == ("multi_start", False)
    else:
        assert cfg.orientation.reference == "legacy_up"
        assert cfg.orientation.allow_legacy_up and cfg.orientation.allow_unverified_outward
        assert (cfg.facets.growth_order, cfg.joint_sets.em_mode) == ("legacy", "legacy_single_start")
        assert cfg.edges.legacy_mode and cfg.kinematics.legacy_mode and cfg.hazard.legacy_mode
        assert cfg.stereonet.min_chain_length_m == 0.4 and cfg.joint_sets.adopt == "selected_valid"
        assert cfg.facets.use_input_normals is (case == "legacy_input_normals")


#: the adopt help's forms, each with the method set-up config.py accepts it in
#: (config.py:1312-1316 adopt_parts; L18 config.py:1420, L19 config.py:1424)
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


@sibling
@pytest.mark.parametrize("form", sorted(ADOPT_FORMS))
def test_each_adopt_help_form_is_accepted_where_config_py_allows_it(tmp_path: Path, form: str) -> None:
    ticks, adopt = ADOPT_FORMS[form]
    config = adapter.build_config_overrides(
        preset_params("audited", reference_xyz=REFERENCE, adopt=adopt, **ticks))
    path = tmp_path / "config_overrides.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    cfg = _pipeline_config_module().PipelineConfig.from_json(path)
    expected = json.loads(adopt) if adopt.startswith("{") else adopt
    assert cfg.joint_sets.adopt == expected


@sibling
def test_a_method_form_must_name_the_downstream_source(tmp_path: Path) -> None:
    """L19 (config.py:1424): {"method": m, ...} with m ticked but not the source is refused."""
    config = adapter.build_config_overrides(preset_params(
        "audited", reference_xyz=REFERENCE, adopt='{"method": "gmm", "K": 3}', joint_sets_method_gmm=True))
    path = tmp_path / "config_overrides.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    with pytest.raises(SystemExit, match="joint_sets.adopt"):
        _pipeline_config_module().PipelineConfig.from_json(path)


# -- what each preset writes -------------------------------------------------- #

LEGACY_KEYS = {"{0}.{1}".format(*v) for v in adapter._LEGACY_CONFIG_MAP.values()}
LEGACY_UP_TEXT = ("legacy_up is reproduction-only. Choose the 'Legacy reproduction (Aug 2026)' preset, "
                  "or give a reference point / direction.")


@pytest.mark.parametrize("action", ["run", "redo_stage"])
def test_legacy_up_is_refused_outside_the_legacy_preset(action: str) -> None:
    for params in (preset_params("audited", action, reference_mode="legacy_up"),
                   params_with_reference(action, reference_mode="legacy_up")):   # an old params.json
        with pytest.raises(adapter.AdapterError) as info:
            adapter.build_config_overrides(params)
        assert str(info.value) == LEGACY_UP_TEXT


def test_legacy_up_sends_the_token_and_its_waivers_without_a_reference_point() -> None:
    config = adapter.build_config_overrides(preset_params("legacy_aug2026", reference_xyz=""))
    orientation = config["orientation"]
    assert orientation["reference"] == "legacy_up"
    assert orientation["allow_legacy_up"] is True and orientation["allow_unverified_outward"] is True
    # untick both waiver fields: legacy_up still carries them (the brief; the loader refuses
    # legacy_up without allow_legacy_up)
    config = adapter.build_config_overrides(preset_params(
        "legacy_aug2026", orientation_allow_legacy_up=False, orientation_allow_unverified_outward=False))
    assert config["orientation"]["allow_legacy_up"] is True
    assert config["orientation"]["allow_unverified_outward"] is True


def test_the_legacy_block_is_never_written_under_audited() -> None:
    legacy_values = preset_params("legacy_aug2026")
    lingering = {key: legacy_values[key] for key in adapter._LEGACY_CONFIG_MAP}
    config = adapter.build_config_overrides(preset_params("audited", reference_xyz=REFERENCE, **lingering))
    keys = set(adapter.flat_config_keys(config))
    assert not keys & LEGACY_KEYS
    assert "stereonet.min_chain_length_m" not in keys            # the blocklist holds under Audited


def test_audited_only_fields_are_not_written_under_legacy() -> None:
    lingering = dict(
        stereonet_cat_jj=False, stereonet_exclude_sets="0 62 135 10",
        stereonet_ask_exclusion=True, kinematics_declared_joint_families="1 45 90 10",
        kinematics_face_surface_families="3 70 200 15", joint_sets_method_watson=False,
        joint_sets_crit_silhouette=False, joint_sets_crit_elbow=False, joint_sets_crit_ch=False,
        joint_sets_downstream_source="gmm", hazard_set_spacing_min_facets=5,
        convexity_estimator="facet_centroid", joint_sets_em_min_starts=99,
    )
    config = adapter.build_config_overrides(preset_params("legacy_aug2026", **lingering))
    keys = set(adapter.flat_config_keys(config))
    for dotted in ("stereonet.wedge_edge_categories", "kinematics.declared_joint_families",
                   "kinematics.face_surface_families", "joint_sets.methods", "joint_sets.criteria",
                   "joint_sets.downstream_source", "hazard.set_spacing_min_facets",
                   "convexity.estimator", "convexity.allow_unaudited_estimator",
                   "joint_sets.em_min_starts", "joint_sets.kappa_precision_deg",
                   "kinematics.interactive_role_tolerance_deg"):
        assert dotted not in keys, dotted
    assert config["stereonet"]["exclude_sets"] == [-1]              # the legacy file's value
    assert LEGACY_KEYS <= keys


def _non_default(field):
    """A valid value for *field* that differs from its default."""
    if field.type == "bool":
        return not field.default
    if field.type == "choice":
        return next(choice for choice in field.choices if choice != field.default)
    if field.type == "str":
        return "1 45 90 10"                          # a valid record row for the three list fields
    for value in (field.min, field.max, field.default + 1):
        if value is not None and value != field.default:
            return type(field.default)(value)
    raise AssertionError(field.key)


def test_no_audited_only_field_is_written_under_legacy_at_any_value() -> None:
    """Every Audited-only field, set away from its default, stays out of a
    Legacy config - including the bootstrap keys behind the hidden criterion."""
    spec = spec_for("run")
    lingering = {key: _non_default(spec.field(key)) for key in adapter.AUDITED_ONLY}
    lingering.update(joint_sets_stability_bootstraps=50, joint_sets_bootstrap_restarts=50)
    config = adapter.build_config_overrides(preset_params("legacy_aug2026", **lingering))
    keys = set(adapter.flat_config_keys(config))
    hidden = {"{0}.{1}".format(*adapter._CONFIG_MAP[k]) for k in adapter.AUDITED_ONLY if k in adapter._CONFIG_MAP}
    hidden |= {"joint_sets.methods", "joint_sets.criteria", "stereonet.wedge_edge_categories",
               "kinematics.declared_joint_families", "kinematics.face_surface_families",
               "joint_sets.stability_bootstraps", "joint_sets.bootstrap_restarts"}
    assert not keys & hidden, keys & hidden
    assert config["stereonet"]["exclude_sets"] == [-1]


def test_downstream_auto_and_the_batch_check_skip_legacy_hidden_fields(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    params = preset_params("legacy_aug2026", batch_yes=True, adopt="",
                           joint_sets_method_watson=False, joint_sets_method_spherical_kmeans=True)
    config = adapter.build_config_overrides(params)             # no batch K-means refusal
    assert "downstream_source" not in config["joint_sets"]
    monkeypatch.setattr(adapter, "run_geohazard", lambda argv, run_dir=None: 1)
    monkeypatch.setattr(adapter, "pipeline_version",
                        lambda: {"engine": "geohazard", "pipeline_commit": "x", "dirty": False})
    params_file = tmp_path / "params.json"
    params_file.write_text(json.dumps(params), encoding="utf-8")
    adapter.main(["run", "--params", str(params_file), "--out", str(tmp_path), "--cloud=" + CLOUD])
    assert "downstream source:" not in capsys.readouterr().out


def test_use_input_normals_under_legacy_is_written_only_when_ticked() -> None:
    assert "use_input_normals" not in adapter.build_config_overrides(
        preset_params("legacy_aug2026"))["facets"]
    assert adapter.build_config_overrides(preset_params(
        "legacy_aug2026", facets_use_input_normals=True))["facets"]["use_input_normals"] is True
    assert adapter.build_config_overrides(preset_params(
        "audited", reference_xyz=REFERENCE))["facets"]["use_input_normals"] is False


@pytest.mark.parametrize("action", ["run", "redo_stage"])
def test_both_presets_build_for_both_actions(action: str) -> None:
    for name in ("audited", "legacy_aug2026"):
        config = adapter.build_config_overrides(preset_params(name, action, reference_xyz=REFERENCE))
        assert config["kinematics"]["friction_deg"] == 34.0


# -- the run tag -------------------------------------------------------------- #

@pytest.mark.parametrize("action", ["run", "redo_stage"])
def test_an_empty_tag_takes_the_preset_name(tmp_path: Path, monkeypatch, action: str) -> None:
    monkeypatch.setattr(adapter, "_tag_suffix", lambda now=None: "101112")
    inputs = ({"cloud": CLOUD} if action == "run"
              else {"previous_run": str(_previous_run(tmp_path) / "resolved_run.json")})

    def tag_of(params: dict):
        argv = adapter.build_cli_argv(action, params, inputs, tmp_path / "new_run")
        return argv[argv.index("--tag") + 1] if "--tag" in argv else None

    assert tag_of(preset_params("legacy_aug2026", action)) == "legacy_aug2026_101112"
    assert tag_of(preset_params("audited", action)) == "audited_101112"
    assert tag_of(preset_params("audited", action, tag="wall")) == "wall_101112"   # the operator's tag wins
    assert tag_of(defaults_for(action)) is None                                     # no preset: no --tag


# --------------------------------------------------------------------------- #
# G3d (2026-11-10): the params generator is committed under tools/
# --------------------------------------------------------------------------- #

GENERATED_FILES = ("params_run.json", "params_redo.json", "presets_run.json")


def _load_generator():
    spec = importlib.util.spec_from_file_location(
        "geohazard_gen_params", ENGINE_DIR / "tools" / "gen_params.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_generator_reproduces_the_committed_files_byte_for_byte(tmp_path: Path) -> None:
    gen = _load_generator()
    assert gen.ENGINE_DIR == ENGINE_DIR            # run without arguments, it writes next to engine.yaml
    gen.main(tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(GENERATED_FILES)
    for name in GENERATED_FILES:                   # same bytes: content, LF / CRLF, no BOM
        assert (tmp_path / name).read_bytes() == (ENGINE_DIR / name).read_bytes(), name


def test_engine_yaml_states_the_generator_rule() -> None:
    head = (ENGINE_DIR / "engine.yaml").read_text(encoding="utf-8").split("\nid:")[0]
    assert "python engines/geohazard/tools/gen_params.py" in head
    assert "never the three JSON files by hand" in head


@pytest.mark.parametrize("action", ["run", "redo_stage"])
def test_the_reference_help_says_when_it_is_not_required(action: str) -> None:
    """S1 (2026-11-21, engine rules S2 / S7g): the field's help carries the
    rule; the label and its 28-character limit are unchanged."""
    field = spec_for(action).field("reference_xyz")
    # G3b: no-break spaces keep "(E N Z)" on one line
    assert field.label.replace(" ", " ") == "Reference point (E N Z)" and len(field.label) <= 28
    assert ("Not required when you use the cloud's own normals and stop at 04_edges; "
            "needed for stage 05.") in field.help
    assert field.help.startswith("Reference E N Z (or dx dy dz). ")   # G3c: the old label first


# --------------------------------------------------------------------------- #
# G3d (2026-11-10): progress lines - heartbeat and K counter (progress.py)
# --------------------------------------------------------------------------- #

progress = adapter.progress


class FakeClock:
    """time.monotonic / time.perf_counter stand-in: advances only when told,
    or by `step` on every reading."""

    def __init__(self, start: float = 1000.0, step: float = 0.0):
        self.now = start
        self.step = step

    def __call__(self) -> float:
        value = self.now
        self.now += self.step
        return value

    def advance(self, seconds: float) -> None:
        self.now += seconds


#: a stand-in for s2_facets with the dd806ff call pattern: the selectors look the
#: per-K fits up as module globals at call time, watson and gmm fit every K twice
#: (area-weighted + unweighted), gmm starts every K >= 2 from kmeans_fit_k, a
#: bootstrap-like caller re-fits outside the selector, and the K-means and GMM
#: selectors print their summary before they return. The K-means selector calls from
#: a list comprehension on purpose: its own frame on Python 3.11 (progress._caller_code)
FAKE_S2_SOURCE = '''
calls = []
plan_calls = []
FAIL_K = None
KMEANS_REPEAT = 1
FACETS_PER_SET = None      # the facet-count cap: K_max_effective = min(k_max, m // FACETS_PER_SET)
DIAGNOSE = False           # the selected K sits at that cap: watson fits K_max_effective + 1


def joint_set_k_plan(cfg, m):
    plan_calls.append(m)
    jc = cfg.joint_sets
    fixed = jc.k_max if jc.k_mode == "fixed" else None
    k_eff = jc.k_max if FACETS_PER_SET is None else min(jc.k_max, m // FACETS_PER_SET)
    return {"fixed_k": fixed, "K_max_effective": k_eff,
            "ks": [fixed] if fixed is not None else list(range(1, k_eff + 1))}


PLAN_RULE = joint_set_k_plan   # what the selector calls (a test may hide the public name)


def summary(text):
    pass


class FitError(RuntimeError):
    pass


def fit_k(A, w, K, params, base_seed, min_facets, kmodel=None, nested_axes=None, why=None):
    calls.append(("fit_k", A, w, K, params, base_seed, min_facets, kmodel, nested_axes, why))
    if K == FAIL_K:
        raise FitError("no converged start at K={0}".format(K))
    return {"K": K, "w": w}, ["mus", K]


def kmeans_fit_k(A, w, K, params, base_seed, min_facets, T=None, J1=None, seed_scope=()):
    calls.append(("kmeans_fit_k", A, w, K, params, T, J1))
    if K == FAIL_K:
        raise FitError("no K-means fit at K={0}".format(K))
    return {"K": K, "valid": True}, {"lab": [K] * K}


def gmm_fit_k(A, X, w, K, params, base_seed, min_facets, floor, init_lab=None, init_note=None,
              seed_scope=(), n_eff=None):
    calls.append(("gmm_fit_k", A, X, w, K, init_lab, n_eff))
    return {"K": K, "bic": -K}, None


def bootstrap(A):
    return [fit_k(A, "resample", 9, "p", 7, 2) for _ in range(2)]


def select_joint_sets(axes, areas, centroids, facet_ids, cfg):
    plan = PLAN_RULE(cfg, len(axes))
    out = []
    for K in plan["ks"]:
        out.append(fit_k(axes, "weighted", K, "p", 7, 2, "km", None, "why"))
        out.append(fit_k(axes, "unweighted", K, "p", 7, 2, "km", None, "why"))
    if DIAGNOSE and plan["fixed_k"] is None:
        out.append(fit_k(axes, "weighted", plan["K_max_effective"] + 1, "p", 7, 2, "km", None, "diagnostic"))
        summary("watson diagnostic recorded")
    out.append(bootstrap(axes))
    return out


def select_spherical_kmeans(table, cfg):
    out = [kmeans_fit_k(table, "w", K, "p", 7, 2, T="T", J1=1.5)
           for K in range(1, cfg.joint_sets.k_max + 1) for _ in range(KMEANS_REPEAT)]
    summary("spherical_kmeans summary")
    return out


def select_gmm(table, cfg):
    out = []
    for K in range(1, cfg.joint_sets.k_max + 1):
        init = None
        if K >= 2:
            init = kmeans_fit_k(table, "w", K, "kp", 7, 2, T="T", J1=1.5)[1]["lab"]
        out.append(gmm_fit_k(table, "X", "w", K, "p", 7, 2, 0.1, init, None, n_eff=3.0))
        out.append(gmm_fit_k(table, "X", "wu", K, "p", 7, 2, 0.1, init, None))
    summary("gmm summary")
    return out


def run_joint_set_methods(table, cfg):
    return {"watson": select_joint_sets(table, None, None, None, cfg),
            "spherical_kmeans": select_spherical_kmeans(table, cfg),
            "gmm": select_gmm(table, cfg)}
'''


def fake_s2(*missing: str) -> types.ModuleType:
    module = types.ModuleType("fake_s2_facets")
    exec(FAKE_S2_SOURCE, module.__dict__)
    for name in missing:
        delattr(module, name)
    return module


def fake_cfg(k_max: int = 3, k_mode: str = "auto"):
    return types.SimpleNamespace(joint_sets=types.SimpleNamespace(k_max=k_max, k_mode=k_mode))


def counted(module, clock=None):
    """A KCounter on `module` whose lines go to a list."""
    said = []
    counter = progress.KCounter(module, clock=clock or FakeClock(step=30.0), speak=said.append)
    return counter.install(), said


# -- K counter ---------------------------------------------------------------- #

def test_the_k_counter_prints_one_start_and_one_end_line_per_k() -> None:
    module = fake_s2()
    counter, said = counted(module)            # every clock reading is 30 s later
    module.summary = said.append               # the selectors' own lines, in the same stream
    module.run_joint_set_methods("table", fake_cfg(k_max=3))
    counter.restore()

    def k_lines(method, minutes):
        lines = []
        for K, m in zip((1, 2, 3), minutes):
            lines.append("[lithocloud] {0}: fitting K={1} (search up to K=3 at most; may stop earlier)"
                         .format(method, K))
            lines.append("[lithocloud] {0}: K={1} done in {2} min — larger K take longer".format(method, K, m))
        return lines

    # watson: start + two fits = 3 readings, 60 s; spherical_kmeans: one fit, 30 s;
    # gmm: K=1 two fits (60 s), K >= 2 its K-means start + two fits (90 s); the
    # bootstrap re-fits (K=9, outside the selector) and gmm's K-means start print nothing;
    # the last K's "done" line comes before the selector's own summary
    assert said == (k_lines("watson", ("1.0", "1.0", "1.0"))
                    + k_lines("spherical_kmeans", ("0.5", "0.5", "0.5")) + ["spherical_kmeans summary"]
                    + k_lines("gmm", ("1.0", "1.5", "1.5")) + ["gmm summary"])


def test_an_extra_call_for_a_finished_k_prints_nothing_more() -> None:
    module = fake_s2()
    module.KMEANS_REPEAT = 2                   # the pipeline fits each K twice now: no second start line
    counter, said = counted(module)
    module.select_spherical_kmeans("table", fake_cfg(k_max=2))
    counter.restore()
    assert said == ["[lithocloud] spherical_kmeans: fitting K=1 (search up to K=2 at most; may stop earlier)",
                    "[lithocloud] spherical_kmeans: K=1 done in 0.5 min — larger K take longer",
                    "[lithocloud] spherical_kmeans: fitting K=2 (search up to K=2 at most; may stop earlier)",
                    "[lithocloud] spherical_kmeans: K=2 done in 0.5 min — larger K take longer"]
    assert len(module.calls) == 4


def test_the_k_counter_is_pass_through() -> None:
    plain, wrapped = fake_s2(), fake_s2()
    counter, _ = counted(wrapped)
    expected = plain.run_joint_set_methods("table", fake_cfg())
    got = wrapped.run_joint_set_methods("table", fake_cfg())
    assert got == expected                                     # same return values
    assert wrapped.calls == plain.calls                         # same arguments, positional and keyword
    for name in ("fit_k", "kmeans_fit_k", "gmm_fit_k", "select_joint_sets", "select_spherical_kmeans",
                 "select_gmm"):
        wrapper, original = getattr(wrapped, name), counter.patched[name][0]
        assert wrapper is not original and wrapper.__wrapped__ is original
        assert wrapper.__name__ == name
    counter.restore()


def test_the_k_counter_lets_a_fit_exception_through_unchanged() -> None:
    module = fake_s2()
    module.FAIL_K = 2
    counter, said = counted(module)
    with pytest.raises(module.FitError, match="no converged start at K=2") as raised:
        module.select_joint_sets("A", None, None, None, fake_cfg())
    assert raised.traceback[-1].name == "fit_k"                # raised by the original, not re-raised
    assert said == ["[lithocloud] watson: fitting K=1 (search up to K=3 at most; may stop earlier)",
                    "[lithocloud] watson: K=1 done in 1.0 min — larger K take longer",
                    "[lithocloud] watson: fitting K=2 (search up to K=3 at most; may stop earlier)"]
    # no "done" line for the failed K
    module.FAIL_K = None
    del said[:]
    module.select_joint_sets("A", None, None, None, fake_cfg(k_max=1))      # the next call starts clean
    assert said == ["[lithocloud] watson: fitting K=1 (search up to K=1 at most; may stop earlier)",
                    "[lithocloud] watson: K=1 done in 1.0 min — larger K take longer"]
    module.FAIL_K = 2
    del said[:]
    with pytest.raises(module.FitError, match="no K-means fit at K=2"):
        module.select_spherical_kmeans("table", fake_cfg())
    assert said == ["[lithocloud] spherical_kmeans: fitting K=1 (search up to K=3 at most; may stop earlier)",
                    "[lithocloud] spherical_kmeans: K=1 done in 0.5 min — larger K take longer",
                    "[lithocloud] spherical_kmeans: fitting K=2 (search up to K=3 at most; may stop earlier)"]
    # one fit per K: the failed one gets no "done" line
    counter.restore()


def test_the_k_counter_restores_the_original_functions() -> None:
    module = fake_s2()
    originals = {name: getattr(module, name) for name in vars(module) if callable(getattr(module, name))}
    counter, said = counted(module)
    assert module.fit_k is not originals["fit_k"]
    counter.restore()
    assert all(getattr(module, name) is fn for name, fn in originals.items())
    module.run_joint_set_methods("table", fake_cfg())
    assert said == []                                           # restored: nothing reports any more


def test_a_fixed_k_says_so_instead_of_the_search_range() -> None:
    module = fake_s2()
    counter, said = counted(module)
    module.select_spherical_kmeans("table", fake_cfg(k_max=1, k_mode="fixed"))
    counter.restore()
    assert said[0] == "[lithocloud] spherical_kmeans: fitting K=1 (fixed K from the config)"


def test_watsons_diagnostic_fit_prints_its_own_pair() -> None:
    module = fake_s2()
    module.FACETS_PER_SET, module.DIAGNOSE = 4, True       # 12 facets: the search stops at K=3 of 5
    counter, said = counted(module)
    module.summary = said.append                           # the selector's own line after the diagnostic
    module.select_joint_sets("A" * 12, None, None, None, fake_cfg(k_max=5))
    counter.restore()
    search = "(search up to K=5 at most; may stop earlier)"
    assert said == ["[lithocloud] watson: fitting K=1 " + search,
                    "[lithocloud] watson: K=1 done in 1.0 min — larger K take longer",
                    "[lithocloud] watson: fitting K=2 " + search,
                    "[lithocloud] watson: K=2 done in 1.0 min — larger K take longer",
                    "[lithocloud] watson: fitting K=3 " + search,
                    "[lithocloud] watson: K=3 done in 1.0 min — larger K take longer",
                    "[lithocloud] watson: diagnostic K=4 (never adopted)",      # one fit: 30 s
                    "[lithocloud] watson: diagnostic K=4 done in 0.5 min",      # right after that fit,
                    "watson diagnostic recorded"]                               # not at the selector's end
    assert module.plan_calls == [12, 12]                   # the wrapper's reading, then the selector's own


def test_a_k_beyond_the_cap_is_a_diagnostic_only_in_an_auto_search() -> None:
    module = fake_s2()
    module.FACETS_PER_SET, module.DIAGNOSE = 4, True
    counter, said = counted(module)
    module.select_joint_sets("A" * 12, None, None, None, fake_cfg(k_max=5, k_mode="fixed"))
    assert said == ["[lithocloud] watson: fitting K=5 (fixed K from the config)",   # 5 > the cap of 3
                    "[lithocloud] watson: K=5 done in 1.0 min — larger K take longer"]
    del said[:]
    del module.joint_set_k_plan              # the rule is not where the wrapper reads it:
    module.select_joint_sets("A" * 12, None, None, None, fake_cfg(k_max=5))   # K=4 prints as any K
    counter.restore()
    assert said[-2:] == ["[lithocloud] watson: fitting K=4 (search up to K=5 at most; may stop earlier)",
                         "[lithocloud] watson: K=4 done in 0.5 min — larger K take longer"]


@pytest.mark.parametrize(("missing", "method"), [
    ("select_joint_sets", "watson"), ("fit_k", "watson"),
    ("select_spherical_kmeans", "spherical_kmeans"),
    ("select_gmm", "gmm"), ("gmm_fit_k", "gmm"),
])
def test_a_missing_function_prints_once_and_the_run_is_unaffected(missing: str, method: str) -> None:
    module, plain = fake_s2(missing), fake_s2(missing)
    counter, said = counted(module)
    assert said == ["[lithocloud] K counter unavailable for {0} (pipeline changed); "
                    "the run is unaffected".format(method)]
    selectors = {"watson": lambda m: m.select_joint_sets("A", None, None, None, fake_cfg()),
                 "spherical_kmeans": lambda m: m.select_spherical_kmeans("table", fake_cfg()),
                 "gmm": lambda m: m.select_gmm("table", fake_cfg())}
    for other, call in selectors.items():
        if other != method:
            assert call(module) == call(plain)                 # the other methods still run and report
            assert any(line.startswith("[lithocloud] {0}: fitting".format(other)) for line in said)
    assert module.calls == plain.calls
    assert not any(line.startswith("[lithocloud] {0}: fitting".format(method)) for line in said)
    counter.restore()


def test_without_s2_facets_all_three_methods_say_unavailable(capsys) -> None:
    lines = progress.start(None, None, adapter.STAGES)
    try:
        out = capsys.readouterr().out
    finally:
        lines.stop()
    assert out.splitlines() == ["[lithocloud] K counter unavailable for {0} (pipeline changed); the run "
                                "is unaffected".format(m) for m in ("watson", "spherical_kmeans", "gmm")]


# -- heartbeat ---------------------------------------------------------------- #

def heartbeat_on(stream, clock, stage_of=lambda: None):
    activity = progress.ActivityStdout(stream, clock)
    return activity, progress.Heartbeat(activity, stage_of, 6, clock=clock)


def test_the_heartbeat_speaks_once_after_a_silent_minute() -> None:
    clock, stream = FakeClock(), io.StringIO()
    activity, heartbeat = heartbeat_on(stream, clock)
    activity.write("stage 03: computing the facets\n")
    spoken = []
    for _ in range(5):                                          # checks at 15, 30, 45, 60 and 75 s
        clock.advance(15.0)
        spoken.append(heartbeat.tick())
    assert spoken == [None, None, None, "[lithocloud] still working — starting, 1 min elapsed", None]
    assert stream.getvalue() == ("stage 03: computing the facets\n"
                                 "[lithocloud] still working — starting, 1 min elapsed\n")


def test_the_heartbeat_stays_quiet_while_the_pipeline_prints() -> None:
    clock = FakeClock()
    activity, heartbeat = heartbeat_on(io.StringIO(), clock)
    for second in range(0, 600, 10):                            # a line every 10 s for 10 minutes
        clock.advance(10.0)
        activity.write("K=3 start {0}\n".format(second))
        if second % 15 == 0:
            assert heartbeat.tick() is None


def test_the_heartbeat_names_the_newest_stage_folder(tmp_path: Path) -> None:
    clock = FakeClock()
    native = tmp_path / "2026-11-10_12-00-00_audited_120000"
    activity, heartbeat = heartbeat_on(
        io.StringIO(), clock, lambda: progress.newest_stage(tmp_path, adapter.STAGES))
    (tmp_path / "config_overrides.json").write_text("{}", encoding="utf-8")   # files are ignored

    def after_a_silent_minute():
        clock.advance(61.0)
        return heartbeat.tick()

    assert after_a_silent_minute() == "[lithocloud] still working — starting, 1 min elapsed"
    (native / "01_ingest").mkdir(parents=True)
    (native / "notes").mkdir()                                  # not a stage folder
    assert after_a_silent_minute() == "[lithocloud] still working — stage 1 of 6 (01_ingest), 2 min elapsed"
    (native / "02_orientation").mkdir()
    (native / "03_facets").mkdir()
    assert after_a_silent_minute() == "[lithocloud] still working — stage 3 of 6 (03_facets), 3 min elapsed"


def test_the_heartbeat_waits_quietly_at_a_console_prompt(monkeypatch) -> None:
    clock, stream = FakeClock(), io.StringIO()
    activity, heartbeat = heartbeat_on(stream, clock)
    during = []

    def operator_thinks(prompt=""):                             # builtins.input, five minutes long
        for _ in range(20):
            clock.advance(15.0)
            during.append(heartbeat.tick())
        return "y"

    monkeypatch.setattr(builtins, "input", operator_thinks)
    original, watched = progress.watch_input(heartbeat)
    try:
        assert input("Adopt K=4? [y/N] ") == "y"                 # pass-through
    finally:
        builtins.input = original
    assert original is operator_thinks and watched.__wrapped__ is operator_thinks
    assert during == [None] * 20
    clock.advance(59.0)
    assert heartbeat.tick() is None                             # the answer restarts the silence
    clock.advance(1.0)
    assert heartbeat.tick() is not None


def test_the_heartbeat_starts_its_own_line_after_a_partial_one() -> None:
    clock, stream = FakeClock(), io.StringIO()
    activity, heartbeat = heartbeat_on(stream, clock)
    activity.write("bootstrap: ")
    clock.advance(60.0)
    heartbeat.tick()
    assert stream.getvalue() == "bootstrap: \n[lithocloud] still working — starting, 1 min elapsed\n"


def test_activity_stdout_forwards_everything_unchanged() -> None:
    class Console(io.StringIO):
        encoding = "utf-8"
        flushes = 0

        def flush(self):
            Console.flushes += 1
            return super().flush()

        def fileno(self):
            return 1

    console, clock = Console(), FakeClock()
    activity = progress.ActivityStdout(console, clock)
    clock.advance(5.0)
    assert activity.write("abc") == 3 and activity.at_line_start is False
    assert activity.last_write == clock.now
    activity.writelines(["d\n", "e\n"])
    print("f", file=activity)
    assert Console.flushes == 0                                 # no flush the pipeline did not ask for
    activity.flush()
    assert Console.flushes == 1
    assert console.getvalue() == "abcd\ne\nf\n" and activity.at_line_start is True
    assert (activity.encoding, activity.fileno(), activity.isatty()) == ("utf-8", 1, False)


def test_the_heartbeat_thread_speaks_and_stops() -> None:
    stream = io.StringIO()
    activity = progress.ActivityStdout(stream)
    heartbeat = progress.Heartbeat(activity, lambda: None, 6, check_s=0.01, silence_s=0.05).start()
    deadline = time.monotonic() + 10.0
    while "still working" not in stream.getvalue() and time.monotonic() < deadline:
        time.sleep(0.01)
    heartbeat.stop()
    assert "[lithocloud] still working — starting, 0 min elapsed\n" in stream.getvalue()
    assert not heartbeat._thread.is_alive()
    settled = stream.getvalue()
    time.sleep(0.1)
    assert stream.getvalue() == settled                         # nothing after stop()


def test_an_error_disables_the_heartbeat_silently() -> None:
    def broken_stage():
        raise OSError("the run folder went away")

    stream = io.StringIO()
    activity = progress.ActivityStdout(stream)
    heartbeat = progress.Heartbeat(activity, broken_stage, 6, check_s=0.01, silence_s=0.0).start()
    heartbeat._thread.join(timeout=10.0)
    assert not heartbeat._thread.is_alive()                     # the loop ended, nothing raised
    assert stream.getvalue() == ""
    heartbeat.stop()


# -- around the run ------------------------------------------------------------ #

def _fake_pipeline(monkeypatch, tmp_path: Path, s2, main):
    repo = tmp_path / "fake-geohazard-pipeline"                 # passes run_geohazard's presence check
    (repo / "geohazard_pipeline").mkdir(parents=True)
    (repo / "geohazard_pipeline" / "main.py").write_text("", encoding="utf-8")
    monkeypatch.setattr(adapter, "GEOHAZARD_REPO", repo)
    monkeypatch.setattr(sys, "path", list(sys.path))            # run_geohazard adds the repo: undone after
    package = types.ModuleType("geohazard_pipeline")
    package.__path__ = []
    main_module = types.ModuleType("geohazard_pipeline.main")
    main_module.main = main
    monkeypatch.setitem(sys.modules, "geohazard_pipeline", package)
    monkeypatch.setitem(sys.modules, "geohazard_pipeline.main", main_module)
    monkeypatch.setitem(sys.modules, "geohazard_pipeline.s2_facets", s2)


@pytest.mark.parametrize("outcome", ["success", "stop", "crash"])
def test_run_geohazard_installs_the_lines_and_always_removes_them(
        tmp_path: Path, monkeypatch, capsys, outcome: str) -> None:
    s2 = fake_s2()
    originals = {name: getattr(s2, name) for name in ("fit_k", "kmeans_fit_k", "gmm_fit_k", "select_gmm")}
    stdout, user_input = sys.stdout, builtins.input
    seen = {}

    def main(argv):
        seen["stdout"], seen["input"] = sys.stdout, builtins.input
        s2.run_joint_set_methods("table", fake_cfg(k_max=2))
        print("pipeline line")
        if outcome == "stop":
            raise SystemExit("03_facets: a decision is required")
        if outcome == "crash":
            raise RuntimeError("bug")

    _fake_pipeline(monkeypatch, tmp_path, s2, main)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    if outcome == "crash":
        with pytest.raises(RuntimeError, match="bug"):          # a pipeline exception still propagates
            adapter.run_geohazard(["x.txt"], run_dir)
    else:
        assert adapter.run_geohazard(["x.txt"], run_dir) == (0 if outcome == "success" else 1)
    out = capsys.readouterr().out
    assert isinstance(seen["stdout"], progress.ActivityStdout) and seen["input"] is not user_input
    assert "[lithocloud] gmm: K=2 done in" in out and "pipeline line\n" in out
    assert sys.stdout is stdout and builtins.input is user_input
    assert all(getattr(s2, name) is fn for name, fn in originals.items())


def test_progress_lines_off_installs_nothing(tmp_path: Path, monkeypatch, capsys) -> None:
    s2 = fake_s2()
    seen = {}

    def main(argv):
        seen["stdout"], seen["fit_k"] = sys.stdout, s2.fit_k
        s2.run_joint_set_methods("table", fake_cfg())

    _fake_pipeline(monkeypatch, tmp_path, s2, main)
    monkeypatch.setattr(adapter, "PROGRESS_LINES", False)
    original_fit = s2.fit_k
    assert adapter.run_geohazard(["x.txt"], tmp_path) == 0
    assert seen["fit_k"] is original_fit and not isinstance(seen["stdout"], progress.ActivityStdout)
    assert "[lithocloud]" not in capsys.readouterr().out


# -- equivalence: the real pipeline, lines on and off ---------------------------- #

#: the values that differ between ANY two runs, with the lines on or off (two
#: runs with the lines off differ in exactly these too): wall-clock values the
#: pipeline itself records. Every other byte under 03_facets must match.
CLOCK_FIELDS = {
    "_DONE.json": (("elapsed_s",),                              # stage wall time
                   ("finished",),                               # stage end, date and time
                   ("stats", "joint_sets", "adoption_details", "timestamp")),   # when 'adopt' applied
    "joint_sets/watson/manifest.json": (("timings_s",),),       # fit / criteria wall time (dispatcher)
    "joint_sets/spherical_kmeans/manifest.json": (("timings_s",),),
    "joint_sets/gmm/manifest.json": (("timings_s",),),
}
#: plus, in _DONE.json, the size and hash fingerprints of those three manifests
#: (their timings are inside them)


def _without_clock_fields(rel: str, data: bytes):
    doc = json.loads(data)
    for path in CLOCK_FIELDS[rel]:
        node = doc
        for key in path[:-1]:
            node = node[key]
        del node[path[-1]]                  # a KeyError means the pipeline changed: revisit the list
    if rel == "_DONE.json":
        fingerprinted = [entry for entry in doc["output_fingerprints"] if entry["path"] in CLOCK_FIELDS]
        assert len(fingerprinted) == 3
        for entry in fingerprinted:
            del entry["bytes"], entry["hash"]
    return doc


FAM4_BLAKE2B = "4e15d2b1422f54755093d665"      # the four-family cloud of the G2 smoke run


@sibling
def test_progress_lines_leave_every_03_facets_file_byte_identical(tmp_path: Path, monkeypatch, capsys) -> None:
    """FAM4 to 03_facets under the Audited preset, batch + adopt selected_valid,
    all three methods: once with the lines off, once on (about a minute)."""
    monkeypatch.setattr(sys, "dont_write_bytecode", True)      # nothing new in the sibling's __pycache__
    monkeypatch.syspath_prepend(str(adapter.GEOHAZARD_REPO))
    spec = importlib.util.spec_from_file_location(
        "geohazard_k2_fixture", adapter.GEOHAZARD_REPO / "tests" / "test_k2_model_selection.py")
    k2 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(k2)                                 # read-only: build + write_cloud only
    xyz, normals, _labels, _specs = k2.build({"A": 8, "B": 8, "C": 8, "D": 8})
    cloud = tmp_path / "r1_FAM4.txt"
    assert k2.write_cloud(str(cloud), xyz, normals) == FAM4_BLAKE2B

    params = preset_params("audited", reference_mode="direction", reference_xyz="0.3 -0.5 0.8",
                           adopt="selected_valid", batch_yes=True, to_stage="03_facets",
                           joint_sets_method_watson=True, joint_sets_method_spherical_kmeans=True,
                           joint_sets_method_gmm=True)
    console, facets = {}, {}
    for mode in ("off", "on"):
        monkeypatch.setattr(adapter, "PROGRESS_LINES", mode == "on")
        run_dir = tmp_path / mode
        run_dir.mkdir()
        (run_dir / "params.json").write_text(json.dumps(params, indent=2), encoding="utf-8")
        capsys.readouterr()
        rc = adapter.main(["run", "--params", str(run_dir / "params.json"), "--out", str(run_dir),
                           "--cloud", str(cloud)])
        console[mode] = capsys.readouterr().out
        assert rc == 0, console[mode][-2000:]
        facets[mode] = adapter.find_native_run_dir(run_dir) / "03_facets"

    files = {mode: sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
             for mode, root in facets.items()}
    assert files["on"] == files["off"] and len(files["on"]) > 20
    for rel in files["on"]:
        off, on = (facets["off"] / rel).read_bytes(), (facets["on"] / rel).read_bytes()
        if rel in CLOCK_FIELDS:
            assert _without_clock_fields(rel, on) == _without_clock_fields(rel, off), rel
        else:
            assert on == off, rel

    assert "[lithocloud]" not in console["off"]
    for method in ("watson", "spherical_kmeans", "gmm"):
        starts = re.findall(r"\[lithocloud\] {0}: fitting K=(\d+) \(search up to K=8 at most; may stop "
                            r"earlier\)\n".format(method), console["on"])
        ends = re.findall(r"\[lithocloud\] {0}: K=(\d+) done in \d+\.\d min — larger K take longer\n"
                          .format(method), console["on"])
        assert starts == ends and starts[:2] == ["1", "2"], method
    s2 = sys.modules["geohazard_pipeline.s2_facets"]
    assert not any(hasattr(getattr(s2, name), "__wrapped__") for name in
                   ("fit_k", "kmeans_fit_k", "gmm_fit_k", "select_joint_sets", "select_spherical_kmeans",
                    "select_gmm"))                              # the originals are back


# --------------------------------------------------------------------------- #
# S1 (2026-11-21): the reference rule mirrors the engine (stage rules S2, S7g)
# --------------------------------------------------------------------------- #
#
# ../geohazard-pipeline at 53e43ff, docs/engine_interface.json:
#   config.stage_rules[1]  S2:  orientation.reference null stops 03 when the
#       pipeline decides the normal signs (computed normals, or
#       facets.input_normal_orientation 'pipeline');
#   config.stage_rules[19] S7g: when 03 could not verify the outward orientation
#       of the normals, 05 stops unless orientation.allow_unverified_outward is true;
#   configs/README.md:13: supplied normals under 'preserve' keep their signs,
#       recorded as unverified, and stage 05 stops.

S2_MESSAGE = ("Fill the reference point (E N Z of the scanner or UAV position, on the free side of the "
              "face). The engine cannot orient computed normals without it.")
S7G_MESSAGE = ("Without a reference point the engine keeps your normals but records them as unverified, "
               "and stage 05 stops (engine rule S7g). Give a reference point or direction, or stop at "
               "04_edges, or tick 'Allow unverified outward' (convex / concave classification is then "
               "not available).")
#: the cloud's own normals, kept as they are
OWN_NORMALS = {"facets_use_input_normals": True, "facets_input_normal_orientation": "preserve"}
STAGES_TO_04 = ("01_ingest", "02_orientation", "03_facets", "04_edges")
STAGES_PAST_04 = ("05_stereonet", "06_hazard")


def reference_of(params: dict):
    """The orientation.reference the adapter writes, or the string 'omitted'."""
    return adapter.build_config_overrides(params)["orientation"].get("reference", "omitted")


def refusal(params: dict) -> str:
    with pytest.raises(adapter.AdapterError) as raised:
        adapter.build_config_overrides(params)
    return str(raised.value)


def test_the_two_reference_messages_are_the_briefs_words() -> None:
    assert adapter.EMPTY_REFERENCE_MESSAGE == S2_MESSAGE
    assert adapter.UNVERIFIED_REFERENCE_MESSAGE == S7G_MESSAGE


# -- B1: the run action, Audited preset ---------------------------------------- #

@pytest.mark.parametrize("mode", ["reference_point", "direction"])
def test_a_filled_reference_is_written_as_before(mode: str) -> None:
    for normals in ({}, OWN_NORMALS):
        params = preset_params("audited", reference_mode=mode, reference_xyz="0.3 -0.5 0.8", **normals)
        assert reference_of(params) == {mode: [0.3, -0.5, 0.8]}
        assert adapter.reference_decision(params) == (adapter.REFERENCE_GIVEN, {mode: [0.3, -0.5, 0.8]})


@pytest.mark.parametrize("to_stage", STAGES_TO_04 + STAGES_PAST_04)
@pytest.mark.parametrize("waiver", [False, True])
def test_an_empty_reference_is_refused_when_the_engine_computes_the_normals(to_stage: str, waiver: bool) -> None:
    """Engine rule S2. Neither stopping early nor the outward waiver helps: the
    engine has nothing to orient the computed normals with."""
    params = preset_params("audited", to_stage=to_stage, orientation_allow_unverified_outward=waiver)
    assert params["reference_xyz"] == "" and params["facets_use_input_normals"] is False
    assert refusal(params) == S2_MESSAGE


@pytest.mark.parametrize("to_stage", STAGES_TO_04 + STAGES_PAST_04)
def test_an_empty_reference_is_refused_when_the_engine_reorients_the_clouds_normals(to_stage: str) -> None:
    """Engine rule S2, second case: facets.input_normal_orientation 'pipeline'."""
    params = preset_params("audited", to_stage=to_stage, facets_use_input_normals=True,
                           facets_input_normal_orientation="pipeline",
                           orientation_allow_unverified_outward=True)
    assert refusal(params) == S2_MESSAGE


@pytest.mark.parametrize("to_stage", STAGES_TO_04)
@pytest.mark.parametrize("mode", ["reference_point", "direction"])
def test_an_empty_reference_is_allowed_with_the_clouds_normals_up_to_04(to_stage: str, mode: str) -> None:
    params = preset_params("audited", to_stage=to_stage, reference_mode=mode, **OWN_NORMALS)
    config = adapter.build_config_overrides(params)
    assert "reference" not in config["orientation"]             # omitted: the engine's default null
    assert config["facets"]["use_input_normals"] is True
    assert config["facets"]["input_normal_orientation"] == "preserve"
    assert config["orientation"]["allow_unverified_outward"] is False     # no waiver needed up to 04
    assert adapter.reference_decision(params) == (adapter.REFERENCE_UNVERIFIED, None)


@pytest.mark.parametrize("to_stage", STAGES_PAST_04)
def test_past_04_the_clouds_normals_need_a_reference_or_the_waiver(to_stage: str) -> None:
    """Engine rule S7g: 05 stops on an unverified outward orientation."""
    params = preset_params("audited", to_stage=to_stage, **OWN_NORMALS)
    assert refusal(params) == S7G_MESSAGE

    waived = preset_params("audited", to_stage=to_stage, orientation_allow_unverified_outward=True,
                           **OWN_NORMALS)
    config = adapter.build_config_overrides(waived)
    assert "reference" not in config["orientation"]
    assert config["orientation"]["allow_unverified_outward"] is True
    assert adapter.reference_decision(waived) == (adapter.REFERENCE_UNVERIFIED, None)

    given = preset_params("audited", to_stage=to_stage, reference_xyz=REFERENCE, **OWN_NORMALS)
    assert reference_of(given) == {"reference_point": [607760.0, 5047840.0, -10.0]}


def test_the_legacy_preset_is_unchanged() -> None:
    """legacy_up needs no reference (G3b); a Legacy run with a point or
    direction form still needs it, whatever the normals."""
    legacy_up = preset_params("legacy_aug2026", reference_xyz="")
    assert reference_of(legacy_up) == "legacy_up"
    for normals in ({}, OWN_NORMALS):
        point = preset_params("legacy_aug2026", reference_mode="reference_point", reference_xyz="",
                              to_stage="04_edges", **normals)
        assert refusal(point) == S2_MESSAGE


def test_a_malformed_reference_is_still_refused() -> None:
    assert "expected three numbers" in refusal(preset_params("audited", reference_xyz="1 2", **OWN_NORMALS))
    assert "zero vector" in refusal(preset_params(
        "audited", reference_mode="direction", reference_xyz="0 0 0", **OWN_NORMALS))
    assert "reference_mode: expected one of" in refusal(preset_params(
        "audited", reference_mode="upward", **OWN_NORMALS))


# -- B2: redo_stage -------------------------------------------------------------- #

@pytest.mark.parametrize("redo", ["04_edges", "05_stereonet", "06_hazard"])
@pytest.mark.parametrize("preset", ["audited", "legacy_aug2026"])
def test_a_redo_from_04_or_later_never_needs_the_reference(redo: str, preset: str) -> None:
    """Stage 03 is reused and its record decides: an empty reference is left
    out, whoever orients the normals and wherever the run stops."""
    mode = {"reference_mode": "reference_point"}                # (Legacy defaults to legacy_up)
    for normals in ({}, OWN_NORMALS, {"facets_use_input_normals": True,
                                      "facets_input_normal_orientation": "pipeline"}):
        params = preset_params(preset, "redo_stage", redo=redo, to_stage="06_hazard", **mode, **normals)
        assert params["reference_xyz"] == ""
        assert reference_of(params) == "omitted"
        assert adapter.reference_decision(params) == (adapter.REFERENCE_REUSED, None)
    filled = preset_params(preset, "redo_stage", redo=redo, reference_xyz=REFERENCE, **mode)
    assert reference_of(filled) == {"reference_point": [607760.0, 5047840.0, -10.0]}   # given: still sent


@pytest.mark.parametrize("redo", ["01_ingest", "02_orientation", "03_facets"])
def test_a_redo_from_03_or_earlier_follows_the_run_rule(redo: str) -> None:
    def redo_params(**overrides) -> dict:
        return preset_params("audited", "redo_stage", redo=redo, **overrides)

    assert refusal(redo_params(to_stage="06_hazard")) == S2_MESSAGE                    # computed normals
    assert refusal(redo_params(to_stage="04_edges")) == S2_MESSAGE
    assert reference_of(redo_params(to_stage="04_edges", **OWN_NORMALS)) == "omitted"  # kept normals, stops at 04
    assert refusal(redo_params(to_stage="06_hazard", **OWN_NORMALS)) == S7G_MESSAGE    # ... but not past it
    assert reference_of(redo_params(to_stage="06_hazard", orientation_allow_unverified_outward=True,
                                    **OWN_NORMALS)) == "omitted"                       # ... unless waived
    assert reference_of(redo_params(to_stage="06_hazard", reference_xyz=REFERENCE)) == {
        "reference_point": [607760.0, 5047840.0, -10.0]}


def test_the_legacy_up_redo_is_unchanged() -> None:
    params = preset_params("legacy_aug2026", "redo_stage", redo="05_stereonet", reference_xyz="")
    orientation = adapter.build_config_overrides(params)["orientation"]
    assert orientation["reference"] == "legacy_up"
    assert orientation["allow_legacy_up"] is True and orientation["allow_unverified_outward"] is True


# -- the launch: the log line, the error file, the strict loader ------------------ #

def _launch(tmp_path: Path, monkeypatch, action: str, params: dict, capsys, *, previous: "Path | None" = None):
    """adapter.main() with the pipeline replaced; returns (exit code, stdout,
    run_dir, the argv lists the pipeline was started with). A redo is launched
    on *previous* (a native run folder); by default a previous run that
    completed stage 03."""
    launched = []
    monkeypatch.setattr(adapter, "run_geohazard", lambda argv, run_dir=None: launched.append(argv) or 1)
    monkeypatch.setattr(adapter, "pipeline_version",
                        lambda: {"engine": "geohazard", "pipeline_commit": "abc", "dirty": False})
    params_file = tmp_path / "params.json"
    params_file.write_text(json.dumps(params), encoding="utf-8")
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    argv = [action, "--params", str(params_file), "--out", str(run_dir)]
    if action == "run":
        argv.append("--cloud=" + CLOUD)
    else:
        if previous is None:
            previous = _previous_run(tmp_path)
            _mark_done(previous, "03_facets")
        argv.append("--previous=" + str(previous / "resolved_run.json"))
    capsys.readouterr()
    code = adapter.main(argv)
    return code, capsys.readouterr().out, run_dir, launched


def test_an_omitted_reference_is_said_once_in_the_log(tmp_path: Path, monkeypatch, capsys) -> None:
    params = preset_params("audited", to_stage="04_edges", **OWN_NORMALS)
    code, out, run_dir, launched = _launch(tmp_path, monkeypatch, "run", params, capsys)
    assert len(launched) == 1                                   # the pipeline was started
    assert out.count(adapter.UNVERIFIED_REFERENCE_NOTE) == 1
    assert "unverified" in adapter.UNVERIFIED_REFERENCE_NOTE
    config = json.loads((run_dir / "config_overrides.json").read_text(encoding="utf-8"))
    assert "reference" not in config["orientation"]
    assert out.index(adapter.UNVERIFIED_REFERENCE_NOTE) < out.index("geohazard_pipeline.main ")


@pytest.mark.parametrize("case", ["given", "redo_from_05"])
def test_no_note_when_the_reference_is_given_or_stage_03_is_reused(
        tmp_path: Path, monkeypatch, capsys, case: str) -> None:
    if case == "given":
        action, params = "run", preset_params("audited", reference_xyz=REFERENCE, **OWN_NORMALS)
    else:
        action, params = "redo_stage", preset_params("audited", "redo_stage", redo="05_stereonet")
    code, out, run_dir, launched = _launch(tmp_path, monkeypatch, action, params, capsys)
    assert len(launched) == 1
    assert adapter.UNVERIFIED_REFERENCE_NOTE not in out


def test_the_s7g_refusal_stops_before_launch_and_is_kept_for_the_shell(tmp_path: Path, monkeypatch, capsys) -> None:
    params = preset_params("audited", to_stage="06_hazard", **OWN_NORMALS)
    code, out, run_dir, launched = _launch(tmp_path, monkeypatch, "run", params, capsys)
    assert code == 2 and launched == []
    assert (run_dir / "adapter_error.txt").read_text(encoding="utf-8") == "ERROR: " + S7G_MESSAGE + "\n"
    assert not (run_dir / "config_overrides.json").exists()


@sibling
@pytest.mark.parametrize(("case", "overrides"), [
    ("stops_at_04", {"to_stage": "04_edges"}),
    ("waived_to_06", {"to_stage": "06_hazard", "orientation_allow_unverified_outward": True}),
])
def test_the_strict_loader_accepts_a_config_without_the_reference(
        tmp_path: Path, capsys, case: str, overrides: dict) -> None:
    """The cloud's own normals, kept: no orientation.reference in the file, and
    the loader reads the engine's default null."""
    PipelineConfig = _pipeline_config_module().PipelineConfig
    config = adapter.build_config_overrides(preset_params("audited", **OWN_NORMALS, **overrides))
    assert "reference" not in config["orientation"]
    path = tmp_path / "config_overrides.json"
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")

    cfg = PipelineConfig.from_json(path)                         # a refusal is SystemExit -> the test fails
    printed = capsys.readouterr()
    assert "WARNING" not in printed.out + printed.err
    assert cfg.orientation.reference is None
    assert cfg.facets.use_input_normals is True
    assert cfg.facets.input_normal_orientation == "preserve"
    assert cfg.orientation.allow_unverified_outward is (case == "waived_to_06")


# -- B2, completed: the redo reuses stage 03 only when there is one to reuse ------- #

def _mark_done(native: Path, stage: str) -> None:
    (native / stage).mkdir(parents=True, exist_ok=True)
    (native / stage / "_DONE.json").write_text("{}", encoding="utf-8")


def test_a_stage_is_completed_when_its_done_marker_is_on_the_resume_chain(tmp_path: Path) -> None:
    """The engine's own reuse rule (engine_interface.json cli.semantics[2], [3]):
    <stage>/_DONE.json in the run folder, else along manifest.json resume_from."""
    oldest = tmp_path / "a" / "2026-08-01_10-00-00"
    middle = tmp_path / "b" / "2026-08-02_10-00-00"
    newest = tmp_path / "c" / "2026-08-03_10-00-00"
    for native, resume in ((oldest, None), (middle, oldest), (newest, middle)):
        native.mkdir(parents=True)
        (native / "manifest.json").write_text(
            json.dumps({"input_file": "x.las", "resume_from": None if resume is None else str(resume)}),
            encoding="utf-8")
    assert not adapter.stage_completed(newest, "03_facets")
    (oldest / "03_facets").mkdir()                              # the folder alone is not a completed stage
    assert not adapter.stage_completed(newest, "03_facets")
    _mark_done(oldest, "03_facets")                             # completed two runs back
    assert adapter.stage_completed(newest, "03_facets")
    assert adapter.stage_completed(oldest, "03_facets") and not adapter.stage_completed(oldest, "04_edges")

    (oldest / "manifest.json").write_text(json.dumps({"resume_from": str(newest)}), encoding="utf-8")
    assert not adapter.stage_completed(newest, "05_stereonet")  # a chain that loops ends the walk
    (middle / "manifest.json").write_text("{not json", encoding="utf-8")
    assert not adapter.stage_completed(newest, "03_facets")     # an unreadable manifest: not found
    assert not adapter.stage_completed(tmp_path / "no such run", "03_facets")


@pytest.mark.parametrize("redo", ["04_edges", "05_stereonet", "06_hazard"])
def test_a_redo_without_a_completed_03_follows_the_run_rule(redo: str) -> None:
    """The run being redone stopped before 03 (e.g. at 02_orientation): the
    engine computes 03 in this invocation, so its rule S2 applies after all."""
    def decide(**overrides):
        params = preset_params("audited", "redo_stage", redo=redo, **overrides)
        return adapter.reference_decision(params, stage03_reused=False)

    with pytest.raises(adapter.AdapterError) as refused:
        decide(to_stage="06_hazard")
    assert str(refused.value) == S2_MESSAGE
    with pytest.raises(adapter.AdapterError) as refused:
        decide(to_stage="06_hazard", **OWN_NORMALS)
    assert str(refused.value) == S7G_MESSAGE
    assert decide(to_stage="06_hazard", orientation_allow_unverified_outward=True,
                  **OWN_NORMALS) == (adapter.REFERENCE_UNVERIFIED, None)
    assert decide(reference_xyz=REFERENCE)[0] == adapter.REFERENCE_GIVEN
    # with a completed 03 (the default): reused, as before
    assert adapter.reference_decision(preset_params("audited", "redo_stage", redo=redo)) == (
        adapter.REFERENCE_REUSED, None)


def test_main_refuses_a_redo_from_05_on_a_run_that_never_completed_03(tmp_path: Path, monkeypatch, capsys) -> None:
    previous = _previous_run(tmp_path)                          # stage folders, no 03_facets/_DONE.json
    params = preset_params("audited", "redo_stage", redo="05_stereonet")
    code, out, run_dir, launched = _launch(tmp_path, monkeypatch, "redo_stage", params, capsys, previous=previous)
    assert code == 2 and launched == []                         # stopped before launch, not after the 03 prompts
    assert (run_dir / "adapter_error.txt").read_text(encoding="utf-8") == "ERROR: " + S2_MESSAGE + "\n"


def test_main_reads_the_resume_chain_of_the_run_being_redone(tmp_path: Path, monkeypatch, capsys) -> None:
    """The picked run is itself a redo run: it holds only the stages it
    recomputed, and its completed 03 is one run back on the chain."""
    older = tmp_path / "older_studio_run" / "2026-08-19_09-00-00"
    older.mkdir(parents=True)
    (older / "manifest.json").write_text(json.dumps({"input_file": "x.las"}), encoding="utf-8")
    _mark_done(older, "03_facets")
    previous = _previous_run(tmp_path)
    (previous / "manifest.json").write_text(
        json.dumps({"input_file": r"D:\clouds\cloud.las", "resume_from": str(older)}), encoding="utf-8")

    params = preset_params("audited", "redo_stage", redo="05_stereonet")
    code, out, run_dir, launched = _launch(tmp_path, monkeypatch, "redo_stage", params, capsys, previous=previous)
    assert len(launched) == 1                                   # 03 is reused from the chain: no reference needed
    config = json.loads((run_dir / "config_overrides.json").read_text(encoding="utf-8"))
    assert "reference" not in config["orientation"]
    assert adapter.UNVERIFIED_REFERENCE_NOTE not in out
