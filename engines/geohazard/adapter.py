"""geohazard adapter - the thin wrapper the studio actually runs.

    python adapter.py <action> --params <params.json> --out <run_dir>
                      [--cloud=F] [--previous=F]

What it does, in order:

1. translate the studio's validated params JSON into a geohazard CLI argument
   list (pure function, unit-tested):
   - the form's fields are nested back into PipelineConfig sections and
     written to ``<run_dir>/config_overrides.json``, passed via --config;
   - ``--runs-dir`` is THE STUDIO RUN FOLDER (decided 2026-08-27), so
     geohazard's native ``<stamp>/`` folder - its own manifest.json, stage
     subfolders, _DONE.json checkpoints - is created nested inside it;
   - for ``redo_stage`` the picked run_card artifact (``resolved_run.json``)
     leads to the previous native folder (--resume) and the original cloud
     path is re-read from that run's manifest ``input_file`` entry;
2. invoke the pipeline **in-process** (``geohazard_pipeline.main.main``) with
   the sibling repo on sys.path - no pip install, zero changes inside
   ../geohazard-pipeline. The pipeline asks its questions in the console
   window the studio launches this adapter in (mapping, spacing, radius,
   normals, joint-set review, set roles, friction);
3. record the pipeline's git commit in ``<run_dir>/engine_version.json``
   (never fatal), then find the native run folder and write
   ``<run_dir>/outputs.json`` = ``{output_key: [files relative to run_dir]}``
   by scanning the stage subfolders - registration is read-only bookkeeping,
   files are not moved.

G1 (2026-11-08, ../geohazard-pipeline at dd806ff; docs/specs/engine-geohazard-v2.md
section 2.1): the config keys the pipeline renamed, retired or now requires -
see ``RETIRED_CONFIG_KEYS``. G2 (2026-11-08, spec sections 2.3, 2.4, 2.8): the
complete audited form - every scalar in ``_CONFIG_MAP``, the tick-box lists
(methods, criteria, wedge categories, grid modes), the record lists (exclusions
and the two family lists), the hidden-field gates (``_GATES``) and the full
artifact registration. The console path is unchanged.

G3d (2026-11-10): light progress lines around the in-process run (progress.py,
loaded by path): a heartbeat after 60 s without console output, and a K counter
on the per-K fits of the three joint-set methods. Console only - the results
are byte-identical with and without them.

S1 (2026-11-21, ../geohazard-pipeline at 53e43ff): the reference rule mirrors
the engine's stage rules S2 and S7g (``reference_decision``). The reference is
required when the engine decides the normal signs; with the cloud's own
normals kept ('preserve') it may be left empty for a run that stops at
04_edges or carries the 'Allow unverified outward' waiver, and a redo from
04_edges or later never needs it. An omitted reference is the engine's null.

Stdlib only.
"""

from __future__ import annotations

import argparse
import datetime
import importlib.util
import json
import math
import re
import subprocess
import sys
from pathlib import Path

#: engines/geohazard/adapter.py -> Projects/geohazard-pipeline (read-only)
GEOHAZARD_REPO = Path(__file__).resolve().parents[3] / "geohazard-pipeline"

OUTPUTS_NAME = "outputs.json"
CONFIG_NAME = "config_overrides.json"
ERROR_NAME = "adapter_error.txt"
VERSION_NAME = "engine_version.json"

STAGES = (
    "01_ingest",
    "02_orientation",
    "03_facets",
    "04_edges",
    "05_stereonet",
    "06_hazard",
)

ACTIONS = ("run", "redo_stage")


class AdapterError(ValueError):
    """Bad parameter combination - reported before the pipeline is invoked."""


def _write_error_file(run_dir: "str | Path", error: "Exception | str") -> None:
    """Persist an early failure so it stays readable after a console closes.

    Best-effort: writing must never mask the original error.
    """
    try:
        Path(run_dir).mkdir(parents=True, exist_ok=True)
        (Path(run_dir) / ERROR_NAME).write_text(
            "ERROR: {0}\n".format(error), encoding="utf-8"
        )
    except OSError:
        pass


# --------------------------------------------------------------------------- #
# config.py constants at dd806ff (transcribed; the sibling-dependent test
# compares every tuple with the pipeline's own)
# --------------------------------------------------------------------------- #

JOINT_SET_METHODS = ("watson", "spherical_kmeans", "gmm")
JOINT_SET_CRITERIA = (
    "silhouette_axial",
    "elbow_kneedle",
    "calinski_harabasz_axial",
    "bootstrap_stability",
)
WEDGE_EDGE_CATEGORIES = (
    "joint-joint",
    "joint-face",
    "face-face",
    "joint-unresolved",
    "face-unresolved",
    "unresolved-unresolved",
)
GRID_MODES = ("face", "plan")
#: the entry form of exclusions and family declarations (config.py FAMILY_ENTRY_KEYS)
RECORD_KEYS = ("id", "dip", "dip_direction", "tolerance_deg")

#: tick boxes -> list entries, in the pipeline's own order (its consumers
#: iterate in that order whatever the list says)
METHOD_FIELDS = {
    "joint_sets_method_watson": "watson",
    "joint_sets_method_spherical_kmeans": "spherical_kmeans",
    "joint_sets_method_gmm": "gmm",
}
CRITERION_FIELDS = {
    "joint_sets_crit_silhouette": "silhouette_axial",
    "joint_sets_crit_elbow": "elbow_kneedle",
    "joint_sets_crit_ch": "calinski_harabasz_axial",
    "joint_sets_crit_bootstrap": "bootstrap_stability",
}
CATEGORY_FIELDS = {
    "stereonet_cat_jj": "joint-joint",
    "stereonet_cat_jf": "joint-face",
    "stereonet_cat_ff": "face-face",
    "stereonet_cat_ju": "joint-unresolved",
    "stereonet_cat_fu": "face-unresolved",
    "stereonet_cat_uu": "unresolved-unresolved",
}
GRID_MODE_FIELDS = {
    "hazard_grid_mode_face": "face",
    "hazard_grid_mode_plan": "plan",
}


# --------------------------------------------------------------------------- #
# Config overrides
# --------------------------------------------------------------------------- #

#: params key -> (config section, field). Values pass through unchanged unless
#: a parser is named in _CONFIG_PARSERS (a parser returning None omits the
#: key: "empty = engine default"). A key named in _GATES is written only while
#: its controller makes it live.
_CONFIG_MAP = {
    # ingest
    "ingest_allow_prefix_matching": ("ingest", "allow_prefix_matching"),
    "ingest_allow_legacy_resume": ("ingest", "allow_legacy_resume"),
    "ingest_allow_unverified_fingerprint": ("ingest", "allow_unverified_fingerprint"),
    "ingest_allow_damaged_source_provenance": ("ingest", "allow_damaged_source_provenance"),
    # orientation (reference is built separately)
    "orientation_rotation_angle_deg": ("orientation", "rotation"),
    "orientation_min_reference_margin": ("orientation", "min_reference_margin"),
    "orientation_allow_unverified_outward": ("orientation", "allow_unverified_outward"),
    # facets
    "facets_normal_radius_mult": ("facets", "normal_radius_mult"),
    "facets_use_input_normals": ("facets", "use_input_normals"),
    "facets_input_normal_orientation": ("facets", "input_normal_orientation"),
    "facets_invalid_input_normal_policy": ("facets", "invalid_input_normal_policy"),
    "facets_allow_input_sign_conflict": ("facets", "allow_input_sign_conflict"),
    "facets_multiscale_radii_mult": ("facets", "multiscale_radii_mult"),
    "facets_rg_angle_deg": ("facets", "rg_angle_deg"),
    "facets_rg_knn": ("facets", "rg_knn"),
    "facets_rg_min_facet_points": ("facets", "rg_min_facet_points"),
    "facets_max_neighbors": ("facets", "max_neighbors"),
    "facets_residual_mad_mult": ("facets", "residual_mad_mult"),
    "facets_joint_set_min_facets": ("facets", "joint_set_min_facets"),
    "facets_sliver_planarity_rel": ("facets", "sliver_planarity_rel"),
    "facets_flip_normals": ("facets", "flip_normals"),
    "facets_max_undefined_pca_normal_fraction": ("facets", "max_undefined_pca_normal_fraction"),
    "facets_allow_legacy_normal_validity": ("facets", "allow_legacy_normal_validity"),
    # joint_sets (methods, criteria, adopt are built separately)
    "joint_sets_em_min_starts": ("joint_sets", "em_min_starts"),
    "joint_sets_em_max_starts": ("joint_sets", "em_max_starts"),
    "joint_sets_em_min_recoveries": ("joint_sets", "em_min_recoveries"),
    "joint_sets_em_final_window": ("joint_sets", "em_final_window"),
    "joint_sets_competitive_margin": ("joint_sets", "competitive_margin"),
    "joint_sets_kappa_precision_deg": ("joint_sets", "kappa_precision_deg"),
    "joint_sets_downstream_source": ("joint_sets", "downstream_source"),
    "joint_sets_k_mode": ("joint_sets", "k_mode"),
    "joint_sets_fixed_k": ("joint_sets", "fixed_k"),
    "joint_sets_k_min": ("joint_sets", "k_min"),
    "joint_sets_k_max": ("joint_sets", "k_max"),
    "joint_sets_kmeans_n_init_min": ("joint_sets", "kmeans_n_init_min"),
    "joint_sets_kmeans_n_init_max": ("joint_sets", "kmeans_n_init_max"),
    "joint_sets_kmeans_tol": ("joint_sets", "kmeans_tol"),
    "joint_sets_stability_bootstraps": ("joint_sets", "stability_bootstraps"),
    "joint_sets_criteria_subsample": ("joint_sets", "criteria_subsample"),
    "joint_sets_bootstrap_restarts": ("joint_sets", "bootstrap_restarts"),
    # edges
    "edges_adjacency_tol_mult": ("edges", "adjacency_tol_mult"),
    "edges_min_internormal_angle_deg": ("edges", "min_internormal_angle_deg"),
    "edges_nms_enabled": ("edges", "nms_enabled"),
    "edges_min_edge_length_mult": ("edges", "min_edge_length_mult"),
    "edges_min_chain_length_m": ("edges", "min_chain_length_m"),
    # convexity
    "convexity_allow_unaudited_estimator": ("convexity", "allow_unaudited_estimator"),
    # sectors
    "sectors_mode": ("sectors", "mode"),
    "sectors_max_drift_deg": ("sectors", "max_drift_deg"),
    "sectors_local_face_radius_m": ("sectors", "local_face_radius_m"),
    # stereonet (exclude_sets, wedge_edge_categories are built separately)
    "stereonet_length_weighted": ("stereonet", "length_weighted"),
    "stereonet_face_override_dip_dipdir": ("stereonet", "face_override_dip_dipdir"),
    "stereonet_toppling_strike_window_deg": ("stereonet", "toppling_strike_window_deg"),
    "stereonet_planar_dipdir_window_deg": ("stereonet", "planar_dipdir_window_deg"),
    "stereonet_hinge_max_plunge_deg": ("stereonet", "hinge_max_plunge_deg"),
    "stereonet_hinge_strike_window_deg": ("stereonet", "hinge_strike_window_deg"),
    "stereonet_dpi": ("stereonet", "dpi"),
    "stereonet_save_pdf": ("stereonet", "save_pdf"),
    # kinematics (the two family lists are built separately)
    "kinematics_face_side_margin_deg": ("kinematics", "face_side_margin_deg"),
    "kinematics_face_parallel_candidate_deg": ("kinematics", "face_parallel_candidate_deg"),
    "kinematics_friction_deg": ("kinematics", "friction_deg"),
    "kinematics_wedge_min_dihedral_deg": ("kinematics", "wedge_min_dihedral_deg"),
    "kinematics_wedge_intersection_tolerance_deg": ("kinematics", "wedge_intersection_tolerance_deg"),
    "kinematics_local_face_fallback": ("kinematics", "local_face_fallback"),
    "kinematics_vertical_ambiguity_margin_deg": ("kinematics", "vertical_ambiguity_margin_deg"),
    "kinematics_interactive_role_tolerance_deg": ("kinematics", "interactive_role_tolerance_deg"),
    # point_density
    "point_density_enabled": ("point_density", "enabled"),
    "point_density_radius_m": ("point_density", "radius_m"),
    "point_density_radius_mult_spacing": ("point_density", "radius_mult_spacing"),
    "point_density_kernel": ("point_density", "kernel"),
    "point_density_max_query_nodes": ("point_density", "max_query_nodes"),
    # hazard (grid_modes is built separately)
    "hazard_grid_cell_m": ("hazard", "grid_cell_m"),
    "hazard_min_cell_points": ("hazard", "min_cell_points"),
    "hazard_min_cell_resultant": ("hazard", "min_cell_resultant"),
    "hazard_set_spacing_gap_floor_m": ("hazard", "set_spacing_gap_floor_m"),
    "hazard_set_spacing_min_facets": ("hazard", "set_spacing_min_facets"),
    "hazard_dpi": ("hazard", "dpi"),
    "hazard_save_pdf": ("hazard", "save_pdf"),
    # convexity estimator (G3b), next to its waiver
    "convexity_estimator": ("convexity", "estimator"),
}

#: G3b: the legacy block - live (and written) only under the 'legacy_aug2026'
#: preset (see _GATES). stereonet.min_chain_length_m is on the blocklist
#: everywhere else: a default 05 accepts only 0 or the stage-04 value.
_LEGACY_CONFIG_MAP = {
    "orientation_allow_legacy_up": ("orientation", "allow_legacy_up"),
    "facets_growth_order": ("facets", "growth_order"),
    "facets_allow_legacy_growth_order": ("facets", "allow_legacy_growth_order"),
    "joint_sets_em_mode": ("joint_sets", "em_mode"),
    "joint_sets_allow_legacy_single_start": ("joint_sets", "allow_legacy_single_start"),
    "edges_legacy_mode": ("edges", "legacy_mode"),
    "edges_allow_legacy_edges": ("edges", "allow_legacy_edges"),
    "stereonet_min_chain_length_m": ("stereonet", "min_chain_length_m"),
    "kinematics_legacy_mode": ("kinematics", "legacy_mode"),
    "kinematics_allow_legacy_kinematics": ("kinematics", "allow_legacy_kinematics"),
    "hazard_legacy_mode": ("hazard", "legacy_mode"),
    "hazard_allow_legacy_hazard": ("hazard", "allow_legacy_hazard"),
}

#: (section, field) pairs built outside _CONFIG_MAP (lists, records, dicts)
_BUILT_KEYS = (
    ("orientation", "reference"),
    ("orientation", "allow_legacy_up"),
    ("orientation", "allow_unverified_outward"),
    ("joint_sets", "methods"),
    ("joint_sets", "criteria"),
    ("joint_sets", "adopt"),
    ("stereonet", "exclude_sets"),
    ("stereonet", "wedge_edge_categories"),
    ("kinematics", "declared_joint_families"),
    ("kinematics", "face_surface_families"),
    ("hazard", "grid_modes"),
)


def writable_config_keys() -> tuple[tuple[str, str], ...]:
    """Every (section, field) this adapter can write - the sibling-dependent
    test checks each one against the dataclass fields of config.py."""
    return tuple(sorted(
        set(_CONFIG_MAP.values()) | set(_LEGACY_CONFIG_MAP.values()) | set(_BUILT_KEYS)
    ))


#: Keys this plug may NEVER write (gap analysis section 1.1): the legacy
#: alias, the key 04 now owns, the two deprecated facet aliases, the
#: legacy-only keys a default stage 06 refuses when given, the retired
#: waiver, and the batch switch (--yes stays a CLI flag). A test scans every
#: built config for them.
RETIRED_CONFIG_KEYS = (
    "stereonet.display_friction_deg",
    "stereonet.min_chain_length_m",
    "facets.joint_set_max_k",
    "facets.joint_set_fixed_k",
    "hazard.friction_sweep_deg",
    "hazard.toppling_phi_deg",
    "point_density.area_mode",
    "joint_sets.allow_provisional_sets",
    "assume_yes",
)
#: G3b: retired keys the Legacy preset writes on purpose (legacy_reproduction.json)
LEGACY_ALLOWED_KEYS = ("stereonet.min_chain_length_m",)

#: G3b: the presets (presets_run.json, amendment A4). The shell writes the
#: chosen preset's name into params.json as "preset"; a params.json without
#: it (written before presets existed) behaves as the Audited preset.
PRESET_KEY = "preset"
AUDITED = "audited"
LEGACY = "legacy_aug2026"
LEGACY_UP = "legacy_up"             # config.py ORIENTATION_REFERENCE_TOKENS
LEGACY_UP_MESSAGE = (
    "legacy_up is reproduction-only. Choose the 'Legacy reproduction (Aug 2026)' preset, or "
    "give a reference point / direction."
)
#: Fields hidden under the Legacy preset: refused or ignored in legacy mode
#: (the config.py / s2_facets.py lines are in the G3b report). Not written then.
AUDITED_ONLY = (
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

#: Hidden-field gates: params key -> (controller key, the controller's
#: default, the controller values under which the field is LIVE). They mirror
#: the visible_when rules of params_run.json (a test compares them). The shell
#: keeps the value of a hidden field (A2), so the adapter gates on the
#: controller, never on emptiness: a field that is not live is not written and
#: not applied. Liveness is transitive, as the shell's visibility is: a field
#: whose controller is itself hidden is hidden too.
_GATES = {
    "reference_xyz": ("reference_mode", "reference_point", ("reference_point", "direction")),
    "joint_sets_fixed_k": ("joint_sets_k_mode", "auto", ("fixed",)),
    "joint_sets_k_min": ("joint_sets_k_mode", "auto", ("auto",)),
    "joint_sets_k_max": ("joint_sets_k_mode", "auto", ("auto",)),
    "joint_sets_stability_bootstraps": ("joint_sets_crit_bootstrap", False, (True,)),
    "joint_sets_bootstrap_restarts": ("joint_sets_crit_bootstrap", False, (True,)),
    "facets_input_normal_orientation": ("facets_use_input_normals", False, (True,)),
    "facets_invalid_input_normal_policy": ("facets_use_input_normals", False, (True,)),
    **{key: (PRESET_KEY, AUDITED, (AUDITED,)) for key in AUDITED_ONLY},
    **{key: (PRESET_KEY, AUDITED, (LEGACY,)) for key in _LEGACY_CONFIG_MAP},
}


def preset_of(params: dict) -> str:
    """The preset the form was set from ("audited" for an old params.json)."""
    return str(params.get(PRESET_KEY) or AUDITED)


def is_live(key: str, params: dict) -> bool:
    """Whether *key* is shown by the form for these values (see _GATES)."""
    gate = _GATES.get(key)
    if gate is None:
        return True
    controller, default, live_values = gate
    if controller == PRESET_KEY:
        return preset_of(params) in live_values
    return params.get(controller, default) in live_values and is_live(controller, params)


#: orientation.reference forms the plug builds (config.py ORIENTATION_REFERENCE_KEYS)
REFERENCE_MODES = ("reference_point", "direction")

#: S1 (2026-11-21): the reference rule mirrors the engine. Sources, in
#: ../geohazard-pipeline at 53e43ff (docs/engine_interface.json):
#:   stage rule S2  (config.stage_rules[1]): "orientation.reference null stops
#:     03 when the pipeline decides the normal signs (computed normals, or
#:     facets.input_normal_orientation 'pipeline')";
#:   stage rule S7g (config.stage_rules[19]): "When 03 could not verify the
#:     outward orientation of the normals, 05 stops unless
#:     orientation.allow_unverified_outward is true";
#:   configs/README.md:13: "With null the run stops at stage 03 when the
#:     pipeline computes the normals; supplied normals under
#:     facets.input_normal_orientation: preserve keep their signs, recorded as
#:     unverified, and stage 05 stops."
#: The early error for an empty reference when the engine decides the signs
#: (rule S2; written to adapter_error.txt).
EMPTY_REFERENCE_MESSAGE = (
    "Fill the reference point (E N Z of the scanner or UAV position, on the "
    "free side of the face). The engine cannot orient computed normals "
    "without it."
)
#: The early error for an empty reference with the cloud's own normals kept
#: ('preserve') when the run goes past 04_edges without the waiver (rule S7g).
UNVERIFIED_REFERENCE_MESSAGE = (
    "Without a reference point the engine keeps your normals but records them "
    "as unverified, and stage 05 stops (engine rule S7g). Give a reference "
    "point or direction, or stop at 04_edges, or tick 'Allow unverified "
    "outward' (convex / concave classification is then not available)."
)
#: The log line when the reference is left out on purpose (the engine's null).
UNVERIFIED_REFERENCE_NOTE = (
    "reference: none given - the engine keeps the cloud's own normals and "
    "records their outward orientation as unverified (engine rule S2: nothing "
    "to orient; S7g: stage 05 needs a reference or 'Allow unverified outward')"
)
#: reference_decision() outcomes
REFERENCE_GIVEN = "given"            # orientation.reference is written
REFERENCE_REUSED = "reused"          # a redo from 04 or later: stage 03 is reused, key omitted
REFERENCE_UNVERIFIED = "unverified"  # the cloud's normals kept as they are, key omitted

ADOPT_HELP = (
    "'selected_valid' or a JSON object such as {\"K\": 3} or "
    "{\"method\": \"watson\", \"K\": 3}"
)

RECORD_ROW_HELP = "'id dip dipdir tolerance' (four numbers; rows separated by ';')"


def _split_numbers(text: str) -> list[str]:
    return [part for part in re.split(r"[\s,]+", text.strip()) if part]


def _finite(token: str, *, what: str) -> float:
    try:
        value = float(token)
    except ValueError:
        raise AdapterError("{0}: {1!r} is not a number".format(what, token)) from None
    if not math.isfinite(value):
        raise AdapterError("{0}: {1!r} is not a finite number".format(what, token))
    return value


def _whole(token: str, *, what: str) -> int:
    if not re.fullmatch(r"[+-]?\d+", str(token).strip()):
        raise AdapterError("{0}: {1!r} is not a whole number".format(what, token))
    return int(token)


def _int_or_none(text, *, what: str):
    if text is None or str(text).strip() == "":
        return None
    if isinstance(text, bool):
        raise AdapterError("{0}: expected a whole number, got {1!r}".format(what, text))
    if isinstance(text, int):
        return text
    if isinstance(text, float) and text.is_integer():
        return int(text)
    return _whole(str(text), what=what)


def _float_or_none(text, *, what: str):
    if text is None or str(text).strip() == "":
        return None
    return _finite(str(text).strip(), what=what)


def parse_reference_xyz(text) -> list[float]:
    """'E N Z' / 'dx dy dz' (spaces or commas) -> three finite floats.

    Empty raises the EMPTY_REFERENCE_MESSAGE so main() writes it to
    adapter_error.txt and exits 2 before the pipeline is launched.
    """
    raw = str(text).strip()
    if not raw:
        raise AdapterError(EMPTY_REFERENCE_MESSAGE)
    parts = [part for part in re.split(r"[\s,;]+", raw) if part]
    if len(parts) != 3:
        raise AdapterError(
            "reference_xyz: expected three numbers 'E N Z' (or 'dx dy dz'), "
            "separated by spaces or commas, got {0!r}".format(raw)
        )
    values: list[float] = []
    for part in parts:
        try:
            value = float(part)
        except ValueError:
            raise AdapterError(
                "reference_xyz: {0!r} is not a number (in {1!r})".format(part, raw)
            ) from None
        if not math.isfinite(value):
            raise AdapterError("reference_xyz: {0!r} is not a finite number".format(part))
        values.append(value)
    return values


def orientation_reference(params: dict) -> dict:
    """The orientation.reference dict: {"reference_point": [E, N, Z]} or
    {"direction": [dx, dy, dz]} (config.py O1 form, exactly one key)."""
    mode = str(params.get("reference_mode", "reference_point")).strip()
    if mode not in REFERENCE_MODES:
        raise AdapterError(
            "reference_mode: expected one of {0}, got {1!r}".format(
                " / ".join(REFERENCE_MODES), mode
            )
        )
    xyz = parse_reference_xyz(params.get("reference_xyz", ""))
    if mode == "direction" and all(value == 0.0 for value in xyz):
        raise AdapterError("reference_xyz: a direction cannot be the zero vector")
    return {mode: xyz}


def stage_completed(native: "str | Path", stage: str) -> bool:
    """Whether a completed copy of *stage* is on the resume chain that starts
    at the native run folder *native*: ``<stage>/_DONE.json`` in that folder,
    else along each manifest.json ``resume_from``, nearest first. This is the
    engine's own rule for reusing a stage instead of computing it
    (../geohazard-pipeline docs/engine_interface.json cli.semantics[2], [3];
    main.py: "reused when a completed copy exists, else computed in this
    run"). A folder or manifest that cannot be read ends the walk: not found."""
    seen: set[str] = set()
    node = Path(native)
    while True:
        key = str(node).lower()
        if key in seen or not node.is_dir():
            return False
        seen.add(key)
        if (node / stage / "_DONE.json").is_file():
            return True
        try:
            with open(node / "manifest.json", "r", encoding="utf-8") as handle:
                manifest = json.load(handle)
        except (OSError, ValueError):
            return False
        following = manifest.get("resume_from") if isinstance(manifest, dict) else None
        if not following:
            return False
        node = Path(str(following))


def reference_decision(params: dict, *, stage03_reused: bool = True) -> "tuple[str, dict | None]":
    """What becomes of orientation.reference for a reference_point / direction
    form (S1, 2026-11-21; the 'legacy_up' mode is handled by the caller).

    *stage03_reused* is whether the run being redone has a completed 03_facets
    on its resume chain (``stage_completed``; main() passes it). Without one
    the engine computes stage 03 itself, whatever --redo says, and the rule of
    a fresh run applies.

    Returns ``(REFERENCE_GIVEN, {mode: [x, y, z]})`` when the field is filled
    (as before), or the key is OMITTED - the engine's default null - with:

    * ``REFERENCE_REUSED``: a redo that starts at 04_edges or later, with a
      completed stage 03 to reuse. That stage's record decides; nothing in
      this invocation reads the reference.
    * ``REFERENCE_UNVERIFIED``: the cloud's own normals are used and kept as
      they are (facets.input_normal_orientation 'preserve'), and either the run
      stops at 04_edges or earlier, or 'Allow unverified outward' is ticked.
      The engine records the outward orientation as unverified.

    Raises AdapterError before launch otherwise: EMPTY_REFERENCE_MESSAGE when
    the engine decides the signs (computed normals, or the policy 'pipeline':
    engine rule S2) and under the Legacy preset (unchanged);
    UNVERIFIED_REFERENCE_MESSAGE when the normals are kept but the run goes on
    to stage 05 without the waiver (engine rule S7g).
    """
    mode = str(params.get("reference_mode", "reference_point")).strip()
    if mode not in REFERENCE_MODES:
        raise AdapterError(
            "reference_mode: expected one of {0}, got {1!r}".format(
                " / ".join(REFERENCE_MODES), mode
            )
        )
    if str(params.get("reference_xyz", "")).strip():
        return REFERENCE_GIVEN, orientation_reference(params)

    edges = STAGES.index("04_edges")
    redo = params.get("redo")
    if redo in STAGES and STAGES.index(redo) >= edges and stage03_reused:
        return REFERENCE_REUSED, None
    if preset_of(params) == LEGACY:
        raise AdapterError(EMPTY_REFERENCE_MESSAGE)
    own_normals = params.get("facets_use_input_normals", False) is True
    policy = str(params.get("facets_input_normal_orientation", "preserve")).strip()
    if not own_normals or policy == "pipeline":
        raise AdapterError(EMPTY_REFERENCE_MESSAGE)
    to_stage = params.get("to_stage", STAGES[-1])
    stops_by_04 = to_stage in STAGES and STAGES.index(to_stage) <= edges
    if stops_by_04 or params.get("orientation_allow_unverified_outward", False) is True:
        return REFERENCE_UNVERIFIED, None
    raise AdapterError(UNVERIFIED_REFERENCE_MESSAGE)


def parse_adopt(text):
    """'' -> None (key omitted); 'selected_valid' -> that string; otherwise a
    JSON object ({"K": N} / {"method": m, "K": N} / {"method": m, "criterion": c}).
    The pipeline's loader validates the object itself."""
    raw = str(text).strip()
    if not raw:
        return None
    if raw == "selected_valid":
        return raw
    try:
        value = json.loads(raw)
    except ValueError:
        raise AdapterError("adopt: expected {0}, got {1!r}".format(ADOPT_HELP, raw)) from None
    if not isinstance(value, dict):
        raise AdapterError("adopt: expected {0}, got {1!r}".format(ADOPT_HELP, raw))
    return value


def parse_records(text, *, what: str) -> list[dict]:
    """Rows 'id dip dipdir tolerance' separated by ';' -> config.py entries
    ``{"id", "dip", "dip_direction", "tolerance_deg"}`` with the loader's own
    bounds: id a whole number >= 0, dip in [0, 90], dip_direction in [0, 360),
    tolerance_deg in (0, 90]. Empty -> []."""
    raw = str(text).strip()
    if not raw:
        return []
    entries: list[dict] = []
    for row in (part.strip() for part in raw.split(";")):
        if not row:
            continue
        tokens = _split_numbers(row)
        if len(tokens) != 4:
            raise AdapterError(
                "{0}: row {1!r} must be {2}".format(what, row, RECORD_ROW_HELP)
            )
        where = "{0}: row {1!r}".format(what, row)
        set_id = _whole(tokens[0], what=where + ": id")
        if set_id < 0:
            raise AdapterError(where + ": id must be a whole number >= 0")
        dip = _finite(tokens[1], what=where + ": dip")
        if not 0.0 <= dip <= 90.0:
            raise AdapterError(where + ": dip must lie in [0, 90]")
        dip_direction = _finite(tokens[2], what=where + ": dipdir")
        if not 0.0 <= dip_direction < 360.0:
            raise AdapterError(where + ": dip_direction must lie in [0, 360)")
        tolerance = _finite(tokens[3], what=where + ": tolerance")
        if not 0.0 < tolerance <= 90.0:
            raise AdapterError(where + ": tolerance_deg must lie in (0, 90]")
        entries.append(
            {"id": set_id, "dip": dip, "dip_direction": dip_direction, "tolerance_deg": tolerance}
        )
    return entries


def ticked(fields: dict, params: dict, *, what: str) -> list[str]:
    """The config names of the ticked boxes, in the order of *fields* (= the
    pipeline's own order). None ticked is an early error."""
    names = [name for key, name in fields.items() if params.get(key, False) is True]
    if not names:
        raise AdapterError("{0}: tick at least one of {1}".format(what, ", ".join(fields.values())))
    return names


#: G3c: the form's downstream-source choice that defers to the ticked methods
DOWNSTREAM_AUTO = "auto"


def resolve_downstream_source(params: dict) -> tuple[str, bool]:
    """``(method, was_auto)`` for ``joint_sets.downstream_source``.

    "auto" (the form default) is the first ticked method in the pipeline's own
    order (JOINT_SET_METHODS: watson, spherical_kmeans, gmm). An explicit
    method must be ticked: the pipeline refuses a downstream_source outside
    joint_sets.methods (config.py:1363, rule L2), and "auto" itself is not a
    value it accepts (config.py:1231, the mode set). Both are caught here,
    before launch, with a message that names the form's fields.
    """
    methods = ticked(METHOD_FIELDS, params, what="joint_sets.methods")
    chosen = str(params.get("joint_sets_downstream_source", DOWNSTREAM_AUTO)).strip()
    if chosen == DOWNSTREAM_AUTO:
        return methods[0], True
    if chosen not in JOINT_SET_METHODS:
        raise AdapterError(
            "joint_sets_downstream_source: expected auto or one of {0}, got {1!r}".format(
                ", ".join(JOINT_SET_METHODS), chosen
            )
        )
    if chosen not in methods:
        raise AdapterError(
            "Downstream source is '{0}' (Advanced) but {0} is not ticked. Tick it, or set "
            "Downstream source to Auto.".format(chosen)
        )
    return chosen, False


def _stage03_runs(params: dict) -> bool:
    """Whether this invocation runs stage 03: --to reaches 03_facets and, for a
    redo (params carry 'redo'), the redo starts at or before 03 (a later redo
    reuses the previous run's 03 and its adopted model)."""
    facets = STAGES.index("03_facets")
    to_stage = params.get("to_stage", STAGES[-1])
    if to_stage in STAGES and STAGES.index(to_stage) < facets:
        return False
    redo = params.get("redo")
    return not (redo in STAGES and STAGES.index(redo) > facets)


#: G3c (B3): the one batch combination the adapter refuses up front - the
#: pipeline's own reason is s2_facets.py:5650-5661 (spherical K-means has no
#: likelihood, so nothing selects its K automatically).
BATCH_KMEANS_MESSAGE = (
    "Batch mode with spherical K-means as the downstream source needs 'adopt' "
    "(e.g. {\"method\": \"spherical_kmeans\", \"K\": 4}); otherwise the run would "
    "stop after stage 03."
)


# -- parsers for the text fields of _CONFIG_MAP (None = key omitted) -------- #


def _parse_max_neighbors(value):
    raw = str(value).strip()
    if raw in ("auto", "fixed_radius"):
        return raw
    if not re.fullmatch(r"\d+", raw):
        raise AdapterError(
            "facets_max_neighbors: expected 'auto', 'fixed_radius' or a whole number >= 1, "
            "got {0!r}".format(raw)
        )
    cap = int(raw)
    if cap < 1:
        raise AdapterError("facets_max_neighbors: {0} is not a positive whole number".format(cap))
    return cap


def _parse_multiscale(value):
    raw = str(value).strip()
    if not raw:
        return None
    return [_finite(tok, what="facets_multiscale_radii_mult") for tok in _split_numbers(raw)]


def _parse_rotation(value):
    angle = _float_or_none(value, what="orientation_rotation_angle_deg")
    if angle is None:
        return None
    return {"angle_deg": angle, "pivot": "centroid"}


def _parse_face_override(value):
    raw = str(value).strip()
    if not raw:
        return None
    tokens = _split_numbers(raw)
    if len(tokens) != 2:
        raise AdapterError(
            "stereonet_face_override_dip_dipdir: expected 'dip, dipdir' (two numbers), "
            "got {0!r}".format(raw)
        )
    return [_finite(tok, what="stereonet_face_override_dip_dipdir") for tok in tokens]


def _parse_radius_m(value):
    radius = _float_or_none(value, what="point_density_radius_m")
    if radius is not None and radius <= 0.0:
        raise AdapterError("point_density_radius_m: {0} must be > 0 (metres)".format(radius))
    return radius


def _parse_k_mode(value):
    mode = str(value).strip()
    if mode not in ("auto", "fixed"):
        raise AdapterError("joint_sets_k_mode: expected 'auto' or 'fixed', got {0!r}".format(mode))
    return mode


def _parse_fixed_k(value):
    fixed_k = _int_or_none(value, what="joint_sets_fixed_k")
    if fixed_k is None:
        raise AdapterError("joint_sets_fixed_k: K mode 'fixed' needs a whole number >= 1")
    if fixed_k < 1:
        raise AdapterError(
            "joint_sets_fixed_k: must be a whole number >= 1, got {0}".format(fixed_k)
        )
    return fixed_k


_CONFIG_PARSERS = {
    "facets_max_neighbors": _parse_max_neighbors,
    "facets_multiscale_radii_mult": _parse_multiscale,
    "orientation_rotation_angle_deg": _parse_rotation,
    "stereonet_face_override_dip_dipdir": _parse_face_override,
    "point_density_radius_m": _parse_radius_m,
    "joint_sets_k_mode": _parse_k_mode,
    "joint_sets_fixed_k": _parse_fixed_k,
}


def build_config_overrides(params: dict, *, stage03_reused: bool = True) -> dict:
    """Nest the form's flat params back into PipelineConfig sections.

    Every live field is written explicitly (defaults included) so a run's
    config_overrides.json is a complete record of what the form sent;
    unexposed fields stay at pipeline defaults (PipelineConfig.from_json
    merges over them). Rules (G1 + G2, dd806ff):

    * a field hidden by the form (``_GATES``) is not written: ``fixed_k`` only
      under k_mode 'fixed', ``k_min`` / ``k_max`` only under 'auto', the two
      bootstrap keys only with the bootstrap criterion, the two input-normal
      keys only with input normals, the presets' own fields under their preset;
    * ``ask_exclusion`` is ignored in batch mode ([] would stop a --yes run) -
      an adapter rule since G3b, when its form gate became the preset;
    * text fields: empty = key omitted (rotation, multiscale radii, face
      override, density radius); the record lists send ``[]`` when empty;
    * tick boxes -> ``joint_sets.methods``, ``joint_sets.criteria``,
      ``stereonet.wedge_edge_categories``, ``hazard.grid_modes`` in the
      pipeline's order; none ticked is an error; ``downstream_source`` "auto"
      becomes the first ticked method, an explicit one must be ticked
      (:func:`resolve_downstream_source`);
    * batch mode (--yes) without ``adopt`` while spherical K-means is the
      downstream source under K mode "auto" is refused before launch
      (:data:`BATCH_KMEANS_MESSAGE`): the pipeline would stop after 03. Under
      K mode "fixed" a resolved K-means fit is adopted automatically
      (s2_facets.py:5517), so the pipeline decides there - as for watson and
      gmm;
    * ``orientation.reference`` is built from ``reference_mode`` +
      ``reference_xyz`` and is REQUIRED (empty -> AdapterError before launch);
    * ``stereonet.exclude_sets``: the rows as entries; empty -> ``[-1]``
      (exclude nothing, recorded), or ``[]`` when ``ask_exclusion`` is ticked
      in an interactive run;
    * ``joint_sets.adopt`` only when ``adopt`` is non-empty;
    * the top-level ``assume_yes`` is never written: --yes is a CLI flag.

    Presets (G3b): ``params["preset"]`` is a controller like any other. Under
    "legacy_aug2026" the legacy block is written, the Audited-only fields are
    not (methods, criteria, downstream source, categories, exclusion entries,
    family lists, ...: refused or ignored in legacy mode), exclude_sets is the
    file's [-1], use_input_normals is written only when ticked, and
    reference_mode "legacy_up" sends the token with its two waivers. Under
    "audited" (or no preset) the legacy block is never written and
    "legacy_up" is refused.
    """
    p = dict(params)
    legacy = preset_of(p) == LEGACY
    config: dict = {"random_seed": p.get("random_seed", 42)}

    def put(section: str, field: str, value) -> None:
        config.setdefault(section, {})[field] = value

    for mapping in (_CONFIG_MAP, _LEGACY_CONFIG_MAP):
        for key, (section, field) in mapping.items():
            if key not in p or not is_live(key, p):
                continue
            value = p[key]
            if key in _CONFIG_PARSERS:
                value = _CONFIG_PARSERS[key](value)
                if value is None:
                    continue
            if legacy and key == "facets_use_input_normals" and value is not True:
                continue      # the legacy file leaves it out (dataclass default false)
            put(section, field, value)

    joint_sets = config.setdefault("joint_sets", {})
    source = None
    if is_live("joint_sets_method_watson", p):           # the Audited joint-set fields
        joint_sets["methods"] = ticked(METHOD_FIELDS, p, what="joint_sets.methods")
        joint_sets["criteria"] = ticked(CRITERION_FIELDS, p, what="joint_sets.criteria")
        source, _auto = resolve_downstream_source(p)
        joint_sets["downstream_source"] = source      # never "auto": the pipeline refuses it
    k_mode = joint_sets.setdefault("k_mode", "auto")
    if k_mode == "fixed" and "fixed_k" not in joint_sets:
        raise AdapterError("joint_sets_fixed_k: K mode 'fixed' needs a whole number >= 1")
    if (
        p.get("batch_yes", False) is True
        and parse_adopt(p.get("adopt", "")) is None
        and source == "spherical_kmeans"
        and k_mode == "auto"
        and _stage03_runs(p)
    ):
        raise AdapterError(BATCH_KMEANS_MESSAGE)

    orientation = config.setdefault("orientation", {})
    if str(p.get("reference_mode", "reference_point")).strip() == LEGACY_UP:
        if not legacy:
            raise AdapterError(LEGACY_UP_MESSAGE)
        orientation["reference"] = LEGACY_UP
        orientation["allow_legacy_up"] = True          # config.py refuses legacy_up without it
        orientation["allow_unverified_outward"] = True
    else:
        # S1: an empty reference is refused or left out as the engine's own
        # rules S2 / S7g say (reference_decision); left out = the default null
        _outcome, reference = reference_decision(p, stage03_reused=stage03_reused)
        if reference is not None:
            orientation["reference"] = reference

    stereonet = config.setdefault("stereonet", {})
    if is_live("stereonet_cat_jj", p):
        stereonet["wedge_edge_categories"] = ticked(
            CATEGORY_FIELDS, p, what="stereonet.wedge_edge_categories"
        )
    exclusions = []
    if is_live("stereonet_exclude_sets", p):
        exclusions = parse_records(p.get("stereonet_exclude_sets", ""), what="stereonet_exclude_sets")
    if exclusions:
        stereonet["exclude_sets"] = exclusions
    elif (
        is_live("stereonet_ask_exclusion", p)
        and p.get("stereonet_ask_exclusion", False) is True
        and p.get("batch_yes", False) is not True  # [] would stop a --yes run
    ):
        stereonet["exclude_sets"] = []            # no decision: the role question offers 'x'
    else:
        stereonet["exclude_sets"] = [-1]          # exclude nothing, recorded (both example files)

    kinematics = config.setdefault("kinematics", {})
    for key, field in (("kinematics_declared_joint_families", "declared_joint_families"),
                       ("kinematics_face_surface_families", "face_surface_families")):
        if is_live(key, p):
            kinematics[field] = parse_records(p.get(key, ""), what=key)

    config.setdefault("hazard", {})["grid_modes"] = ticked(
        GRID_MODE_FIELDS, p, what="hazard.grid_modes"
    )

    adopt = parse_adopt(p.get("adopt", ""))
    if adopt is not None:
        joint_sets["adopt"] = adopt

    # self-checks: nothing on the blocklist (the batch switch included) is
    # sent - the Legacy preset's own retired key excepted - and nothing
    # outside the declared writable keys
    blocked = set(RETIRED_CONFIG_KEYS) - (set(LEGACY_ALLOWED_KEYS) if legacy else set())
    assert not set(flat_config_keys(config)) & blocked
    written = {
        (section, field)
        for section, value in config.items()
        if isinstance(value, dict)
        for field in value
    }
    assert written <= set(writable_config_keys()), written - set(writable_config_keys())
    return config


def flat_config_keys(config: dict) -> list[str]:
    """'section.key' for every entry of a built config (top-level scalars bare)."""
    keys: list[str] = []
    for section, value in config.items():
        if isinstance(value, dict):
            keys.extend("{0}.{1}".format(section, key) for key in value)
        else:
            keys.append(section)
    return keys


# --------------------------------------------------------------------------- #
# CLI argv
# --------------------------------------------------------------------------- #


def _native_run_dir_of(artifact_file: str) -> Path:
    """Walk up from a picked artifact file (normally the run_card,
    resolved_run.json) to geohazard's native run folder - the directory
    holding manifest.json next to stage subfolders."""
    if not artifact_file:
        raise AdapterError("redo_stage: pick the previous run's run_card artifact (resolved_run.json)")
    node = Path(artifact_file).resolve()
    for parent in [node] + list(node.parents):
        if parent.is_dir() and (parent / "manifest.json").is_file():
            if any((parent / stage).is_dir() for stage in STAGES):
                return parent
            # the studio run folder also has a manifest.json - keep walking
    raise AdapterError(
        "redo_stage: {0} is not inside a geohazard run folder "
        "(no manifest.json with stage subfolders found above it)".format(artifact_file)
    )


def _input_file_from(native_dir: Path) -> str:
    try:
        with open(native_dir / "manifest.json", "r", encoding="utf-8") as handle:
            manifest = json.load(handle)
    except (OSError, ValueError) as exc:
        raise AdapterError(
            "redo_stage: cannot read {0}/manifest.json - {1}".format(native_dir, exc)
        ) from None
    input_file = manifest.get("input_file")
    if not input_file:
        raise AdapterError(
            "redo_stage: {0}/manifest.json records no input_file".format(native_dir)
        )
    return str(input_file)


def _tag_suffix(now: "datetime.datetime | None" = None) -> str:
    """HHMMSS of the launch, appended to the operator's --tag (G1 2c): the
    pipeline's run folder is <stamp>[_tag] with exist_ok=False, so a tag
    repeated within one second would raise there."""
    return (now or datetime.datetime.now()).strftime("%H%M%S")


def build_cli_argv(action: str, params: dict, inputs: dict, run_dir: "str | Path") -> list[str]:
    """The geohazard_pipeline.main argv for one run (positional input first)."""
    run_dir = Path(run_dir)
    p = dict(params)

    if action == "run":
        input_path = str(inputs.get("cloud", "") or "").strip()
        if not input_path:
            raise AdapterError(
                "run: pick the point cloud - the 'cloud' input (an artifact, or Browse to a file)"
            )
        resume: str | None = None
        redo: str | None = None

    elif action == "redo_stage":
        native = _native_run_dir_of(inputs.get("previous_run", ""))
        input_path = _input_file_from(native)
        resume = str(native)
        redo = p["redo"]

    else:
        raise AdapterError("unknown action {0!r}".format(action))

    argv = [input_path, "--config", str(run_dir / CONFIG_NAME)]
    argv.extend(["--to", p["to_stage"]])
    if resume:
        argv.extend(["--resume", resume])
    if redo:
        argv.extend(["--redo", redo])
    argv.extend(["--runs-dir", str(run_dir)])
    # G3b: an empty tag takes the preset's name; an old params.json without a
    # preset keeps the empty tag (no --tag), as before
    tag = str(p.get("tag", "")).strip() or str(p.get(PRESET_KEY) or "").strip()
    if tag:
        argv.extend(["--tag", "{0}_{1}".format(tag, _tag_suffix())])
    if p.get("batch_yes", False):
        argv.append("--yes")
    return argv


# --------------------------------------------------------------------------- #
# outputs.json (spec section 2.8)
# --------------------------------------------------------------------------- #


def find_native_run_dir(run_dir: Path) -> "Path | None":
    """The geohazard folder the pipeline just created inside the studio run."""
    candidates = [
        child
        for child in sorted(run_dir.iterdir())
        if child.is_dir() and (child / "manifest.json").is_file()
    ]
    return candidates[-1] if candidates else None


#: per joint-set method folder (03_facets/joint_sets/<method>/), in this order
JOINT_SET_SEARCH_FILES = (
    "centres.csv",
    "assignments.csv",
    "per_k.csv",
    "criteria.csv",
    "manifest.json",
    "criteria_plot_data.json",
)


def collect_outputs(run_dir: Path) -> dict:
    """``{output_key: [files relative to run_dir]}`` from the native folder,
    with the keys of spec section 2.8. Missing files are skipped silently
    (a --to 04_edges run has no 05/06); a key with no file is absent. Never
    registered: the labeled clouds, the .pdf twins, point_attrs.npz.
    """
    run_dir = Path(run_dir)
    native = find_native_run_dir(run_dir)
    if native is None:
        return {}

    def rel(path: Path) -> str:
        return path.relative_to(run_dir).as_posix()

    def existing(*names: str) -> list[str]:
        return [rel(p) for name in names for p in [native / name] if p.is_file()]

    def globbed(pattern: str) -> list[str]:
        return sorted(rel(p) for p in native.glob(pattern) if p.is_file())

    outputs: dict[str, list[str]] = {}

    def put(key: str, files: list[str]) -> None:
        if files:
            outputs[key] = files

    # the run's records
    put("run_card", existing("resolved_run.json"))
    run_manifest = existing("manifest.json")
    version_file = run_dir / VERSION_NAME
    if run_manifest and version_file.is_file():
        run_manifest.append(rel(version_file))
    put("run_manifest", run_manifest)
    put("config_used", existing("config_used.json"))
    put("stage_reports", existing(*["{0}/_DONE.json".format(stage) for stage in STAGES]))
    # 01 / 02 / 03
    put("ingest", existing("01_ingest/columns.json", "01_ingest/spacing.json"))
    put("orientation", existing("02_orientation/orientation.json", "03_facets/outward_orientation.json"))
    put("facets", existing("03_facets/facets.csv"))
    put("joint_sets", existing("03_facets/joint_sets.csv", "03_facets/joint_set_membership.csv"))
    search: list[str] = []
    for folder in sorted(native.glob("03_facets/joint_sets/*")):
        if folder.is_dir():
            search.extend(
                existing(*["03_facets/joint_sets/{0}/{1}".format(folder.name, name)
                           for name in JOINT_SET_SEARCH_FILES])
            )
    search.extend(existing("03_facets/joint_sets/comparison.csv"))
    put("joint_set_search", search)
    put(
        "joint_set_figures",
        globbed("03_facets/joint_sets/*/stereonet_*.png") + globbed("03_facets/joint_sets/*/criteria_*.png"),
    )
    # 04
    put(
        "edges",
        existing("04_edges/edges.csv", "04_edges/chains.csv", "04_edges/merge_candidates.csv",
                 "04_edges/degenerate_contacts.csv"),
    )
    # 05
    put(
        "kinematics",
        existing("05_stereonet/kinematic_summary.json", "05_stereonet/kinematics_record.json",
                 "05_stereonet/face_orientation.json"),
    )
    put(
        "kinematic_tables",
        existing("05_stereonet/wedge_chains.csv", "05_stereonet/facet_kinematics.csv",
                 "05_stereonet/lineations.csv", "05_stereonet/edges_wedge_feasible.csv",
                 "05_stereonet/sectors.csv", "05_stereonet/centreline.csv"),
    )
    put("stereonet_figures", globbed("05_stereonet/*.png"))
    # 06
    put(
        "hazard_tables",
        existing("06_hazard/grid_cells_face.csv", "06_hazard/grid_cells_plan.csv",
                 "06_hazard/nodes.csv", "06_hazard/edge_lengths.csv", "06_hazard/set_spacing.csv"),
    )
    put("hazard_maps", globbed("06_hazard/map_*.png") + existing("06_hazard/edge_length_distribution.png"))
    put("layer_guide", existing("06_hazard/LAYER_GUIDE.txt"))
    return outputs


# --------------------------------------------------------------------------- #
# Provenance: the pipeline's git commit
# --------------------------------------------------------------------------- #


def pipeline_version() -> dict:
    """``{"engine": "geohazard", "pipeline_commit": <HEAD or None>, "dirty":
    <tracked changes, or None>}`` read with git in the sibling repo. Never
    raises: without git (or outside a checkout) the two values are null and
    ``git_error`` says why."""
    info: dict = {"engine": "geohazard", "pipeline_commit": None, "dirty": None}
    try:
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=str(GEOHAZARD_REPO),
            capture_output=True, text=True, timeout=30,
        )
        if head.returncode != 0:
            info["git_error"] = head.stderr.strip() or "git rev-parse failed"
            return info
        info["pipeline_commit"] = head.stdout.strip()
        status = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"], cwd=str(GEOHAZARD_REPO),
            capture_output=True, text=True, timeout=30,
        )
        if status.returncode == 0:
            info["dirty"] = bool(status.stdout.strip())
        else:
            info["git_error"] = status.stderr.strip() or "git status failed"
    except (OSError, subprocess.SubprocessError) as exc:
        info["git_error"] = str(exc)
    return info


def write_engine_version(run_dir: "str | Path") -> "Path | None":
    """Write ``<run_dir>/engine_version.json`` (registered under run_manifest).
    Best-effort: a failure here never fails the run."""
    try:
        path = Path(run_dir) / VERSION_NAME
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(pipeline_version(), handle, indent=2)
        return path
    except OSError:
        return None


# --------------------------------------------------------------------------- #
# Running
# --------------------------------------------------------------------------- #


def _load_progress():
    """engines/geohazard/progress.py, loaded by path: the adapter runs as a
    script and tests load it by path, so there is no package to import from
    and nothing is added to sys.path. None when it cannot load (no lines)."""
    try:
        spec = importlib.util.spec_from_file_location(
            "geohazard_progress", Path(__file__).resolve().with_name("progress.py")
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception:
        return None


progress = _load_progress()

#: G3d: the heartbeat and the K counter around the run (console only); the
#: equivalence test turns them off to compare
PROGRESS_LINES = True


def _start_progress(run_dir: "str | Path | None"):
    """progress.start() for this run - the pipeline's main.py has imported
    s2_facets by now - or None. Never raises."""
    if progress is None or not PROGRESS_LINES:
        return None
    try:
        s2_facets = sys.modules.get("geohazard_pipeline.s2_facets")
        return progress.start(s2_facets, run_dir, STAGES)
    except Exception:
        return None


def run_geohazard(cli_argv: list[str], run_dir: "str | Path | None" = None) -> int:
    """Invoke the pipeline in-process. Its prompts use this console."""
    if not (GEOHAZARD_REPO / "geohazard_pipeline" / "main.py").is_file():
        print(
            "ERROR: geohazard-pipeline repo not found at {0}".format(GEOHAZARD_REPO),
            file=sys.stderr,
        )
        return 2
    if str(GEOHAZARD_REPO) not in sys.path:
        sys.path.insert(0, str(GEOHAZARD_REPO))

    from geohazard_pipeline.main import main as geohazard_main

    lines = _start_progress(run_dir)
    try:
        return _run_main(geohazard_main, cli_argv, run_dir)
    finally:
        if lines is not None:
            lines.stop()


def _run_main(geohazard_main, cli_argv: list[str], run_dir: "str | Path | None") -> int:
    # main() returns None on success; SystemExit propagates its code.
    try:
        geohazard_main(cli_argv)
    except SystemExit as exc:  # argparse errors, explicit exits
        code = exc.code
        if code is None:
            return 0
        if isinstance(code, int):
            return code
        # dd806ff stops with SystemExit("<message>") wherever a decision is
        # required or a config / upstream check fails (gap analysis section
        # 3.4). Python itself would print the text and exit 1; do the same and
        # keep the text readable after the console window closes (G1 smoke run).
        print(str(code), file=sys.stderr, flush=True)
        if run_dir is not None:
            _write_error_file(run_dir, str(code))
        return 1
    return 0


def main(argv: "list[str] | None" = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=ACTIONS)
    parser.add_argument("--params", required=True)
    parser.add_argument("--out", required=True, help="the studio run folder")
    parser.add_argument("--cloud", default="")
    parser.add_argument("--previous", default="", help="the run_card artifact of the previous run")
    args = parser.parse_args(argv)

    run_dir = Path(args.out)
    with open(args.params, "r", encoding="utf-8") as handle:
        params = json.load(handle)
    inputs = {"cloud": args.cloud, "previous_run": args.previous}

    # S1: a redo reuses stage 03 only when the run being redone has a completed
    # one on its chain - otherwise the engine computes 03 and needs the reference
    stage03_reused = True
    if args.action == "redo_stage" and args.previous:
        try:
            stage03_reused = stage_completed(_native_run_dir_of(args.previous), "03_facets")
        except AdapterError:
            pass                # build_cli_argv names the unusable previous run below

    try:
        config = build_config_overrides(params, stage03_reused=stage03_reused)
        cli_argv = build_cli_argv(args.action, params, inputs, run_dir)
    except AdapterError as exc:
        print("ERROR: {0}".format(exc), file=sys.stderr)
        _write_error_file(run_dir, exc)
        return 2

    with open(run_dir / CONFIG_NAME, "w", encoding="utf-8") as handle:
        json.dump(config, handle, indent=2)

    if is_live("joint_sets_downstream_source", params):     # hidden under the Legacy preset
        source, was_auto = resolve_downstream_source(params)
        if was_auto:
            print("downstream source: {0} (auto: first ticked method)".format(source), flush=True)
    if (
        str(params.get("reference_mode", "reference_point")).strip() != LEGACY_UP
        and reference_decision(params, stage03_reused=stage03_reused)[0] == REFERENCE_UNVERIFIED
    ):
        print(UNVERIFIED_REFERENCE_NOTE, flush=True)        # S1: left out on purpose
    print("geohazard_pipeline.main " + " ".join(cli_argv), flush=True)
    code = run_geohazard(cli_argv, run_dir)
    write_engine_version(run_dir)          # provenance, whatever the outcome
    if code != 0:
        return code

    outputs = collect_outputs(run_dir)
    with open(run_dir / OUTPUTS_NAME, "w", encoding="utf-8") as handle:
        json.dump(outputs, handle, indent=2)
    print("adapter: outputs.json -> {0}".format(sorted(outputs)), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
