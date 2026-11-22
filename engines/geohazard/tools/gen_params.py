"""Generate the geohazard plug's forms and presets from ONE field table.

Writes, next to engine.yaml (engines/geohazard/):
    params_run.json    the 'run' form                                 (LF)
    params_redo.json   the same fields with 'Redo from stage' first   (CRLF)
    presets_run.json   the Audited and Legacy presets, both actions   (LF)
All three are UTF-8 without BOM. The two params files can only differ by the
leading 'redo' field.

How to run (from the repo root; stdlib only):
    python engines/geohazard/tools/gen_params.py
Optional arguments: an output folder instead of engines/geohazard, then a
TSV file that receives the short-label table (key, old label, new label).

RULE: edit the tables in this file, never the three JSON files by hand. Then
run the generator, run tests/test_geohazard_adapter.py, and commit this file
together with the regenerated JSON files - a test checks that the committed
files are exactly what this script writes.

Defaults, bounds and config keys transcribed from ../geohazard-pipeline
geohazard_pipeline/config.py at dd806ff (the authority) and the gap analysis
section 2 / 9 (G2); short labels G3c; presets G3b (configs/*.json at dd806ff).
Shell min/max are inclusive: an open bound of config.py is shifted by 0.01
(degrees) or 0.001 (ratios, lengths, multipliers) - the same convention as
G1's friction angle (0.01 / 89.99).
"""
import json
import sys
from pathlib import Path

STAGES = ["01_ingest", "02_orientation", "03_facets", "04_edges", "05_stereonet", "06_hazard"]

BATCH_HELP = ("Answer every prompt automatically. The run STOPS (exit 1) where a human decision is "
              "required: unverified north, unresolved joint sets without 'adopt', or an undecided "
              "face-parallel set. Prefer running without it.")

ROWS_HELP = "Rows 'id dip dipdir tolerance' separated by ';'"


def f(key, label, type_, default, help_, **extra):
    row = {"key": key, "label": label, "type": type_, "default": default}
    if type_ == "choice":
        row["choices"] = extra.pop("choices")
        if "choice_labels" in extra:
            row["choice_labels"] = extra.pop("choice_labels")
    for name in ("min", "max"):
        if name in extra:
            row[name] = extra.pop(name)
    if "visible_when" in extra:
        row["visible_when"] = extra.pop("visible_when")
    row["help"] = help_
    if "group" in extra:
        row["group"] = extra.pop("group")
    if "collapsed" in extra:
        row["collapsed"] = extra.pop("collapsed")
    assert not extra, extra
    return row


def when(field, *values):
    return {"field": field, "in": list(values)}


# --------------------------------------------------------------------------- #
# Frequently used (untitled, open) - the order Mohammad gave for G2
# --------------------------------------------------------------------------- #
FREQUENT = [
    f("to_stage", "Run up to stage", "choice", "06_hazard",
      "Run up to and including this stage (CLI --to; default: the last stage). 04_edges: stop here "
      "for a wall; resume to 06 later with 'Redo a stage of a previous run'.",
      choices=STAGES),
    f("reference_mode", "Orientation reference", "choice", "reference_point",
      "How outward normals are oriented. reference_point = a position on the free side of the face "
      "(scanner or UAV, same coordinates as the cloud). direction = a vector pointing away from the rock. "
      "Legacy up (reproduction) = orientation.reference 'legacy_up' with its waivers, the pre-O1 rule "
      "(keep a component iff its mean n_z >= 0, no ambiguity gate); only under the 'Legacy "
      "reproduction (Aug 2026)' preset.",
      choices=["reference_point", "direction", "legacy_up"],
      choice_labels=["reference_point", "direction", "Legacy up (reproduction)"]),
    f("reference_xyz", "Reference E N Z (or dx dy dz)", "str", "",
      "Three numbers E N Z (or dx dy dz), separated by spaces or commas. Required unless the cloud has "
      "verified normals. Not required when you use the cloud's own normals and stop at 04_edges; needed "
      "for stage 05. [0, 0, 0] is wrong for a UTM cloud.",
      visible_when=when("reference_mode", "reference_point", "direction")),
    f("facets_use_input_normals", "Use the cloud's own normals (Nx, Ny, Nz) — signs are verified", "bool",
      False,
      "facets.use_input_normals. The run stops if the cloud has no Nx, Ny, Nz columns. With them, the "
      "pipeline checks the supplied signs against its own orientation (Advanced: input normal "
      "orientation, invalid input normals)."),
    f("joint_sets_method_watson", "Method: Watson mixture", "bool", True,
      "joint_sets.methods: the Watson axial mixture - the pipeline's K search; 'selected_valid' and "
      "{\"K\": N} adoptions name it. At least one method must be ticked."),
    f("joint_sets_method_spherical_kmeans", "Method: spherical K-means", "bool", False,
      "joint_sets.methods: spherical K-means++ on the facet normals. No likelihood and no automatic "
      "selected K: as the downstream source it needs adopt {\"method\": \"spherical_kmeans\", \"K\": N} "
      "in a batch run."),
    f("joint_sets_method_gmm", "Method: Gaussian mixture (gmm)", "bool", False,
      "joint_sets.methods: the weighted Gaussian mixture in the orientation-tensor embedding; "
      "fits every K twice; hours on a wall."),
    f("joint_sets_k_mode", "Joint sets: K mode", "choice", "auto",
      "joint_sets.k_mode. auto: search K = min K .. max K (the facet count caps it further). fixed: "
      "every method fits the fixed K only.",
      choices=["auto", "fixed"]),
    f("joint_sets_fixed_k", "Joint sets: fixed K", "int", 3,
      "joint_sets.fixed_k, written only under K mode 'fixed': the one number of joint sets every "
      "method fits (>= 1). Use when the set count is known from field mapping.",
      min=1, visible_when=when("joint_sets_k_mode", "fixed")),
    f("joint_sets_crit_silhouette", "Criterion: axial silhouette", "bool", True,
      "joint_sets.criteria: silhouette_axial. At least one criterion must be ticked; the table is "
      "computed in the pipeline's own order."),
    f("joint_sets_crit_elbow", "Criterion: elbow (kneedle)", "bool", True,
      "joint_sets.criteria: elbow_kneedle."),
    f("joint_sets_crit_ch", "Criterion: Calinski-Harabasz (axial)", "bool", True,
      "joint_sets.criteria: calinski_harabasz_axial."),
    f("joint_sets_crit_bootstrap", "Bootstrap stability — slow, doubles stage 03", "bool", False,
      "joint_sets.criteria: bootstrap_stability, computed only when ticked (Advanced: bootstrap "
      "resamples and restarts per refit)."),
    f("edges_min_chain_length_m", "Edges: min chain length (m)", "float", 0.4,
      "Minimum chain length in metres, owned by stage 04 (edges).", min=0),
    f("stereonet_cat_jj", "Wedge category: joint-joint", "bool", True,
      "stereonet.wedge_edge_categories: chains whose two parent sets both have role j enter the "
      "all-edge wedge index. At least one category must be ticked; the primary wedge population "
      "takes joint-joint chains only, whatever is ticked."),
    f("stereonet_cat_jf", "Wedge category: joint-face", "bool", True,
      "stereonet.wedge_edge_categories: joint-face."),
    f("stereonet_cat_ff", "Wedge category: face-face", "bool", True,
      "stereonet.wedge_edge_categories: face-face."),
    f("stereonet_cat_ju", "Wedge category: joint-unresolved", "bool", True,
      "stereonet.wedge_edge_categories: joint-unresolved (u = a candidate set with no role decision)."),
    f("stereonet_cat_fu", "Wedge category: face-unresolved", "bool", True,
      "stereonet.wedge_edge_categories: face-unresolved."),
    f("stereonet_cat_uu", "Wedge category: unresolved-unresolved", "bool", True,
      "stereonet.wedge_edge_categories: unresolved-unresolved."),
    f("stereonet_exclude_sets", "Excluded sets", "str", "",
      ROWS_HELP + ", e.g. '0 62 135 10; 2 80 300 10'. Empty = exclude nothing."),
    f("stereonet_ask_exclusion", "Also ask about exclusion at the set-role question (adds x = exclude)",
      "bool", False,
      "When ticked and the excluded-sets list is empty, stereonet.exclude_sets is sent as [] (no "
      "decision recorded) instead of [-1], so the stage-05 role question of an interactive run offers "
      "'x = exclude' for every undecided candidate set. Ignored in batch mode ([] would stop a "
      "--yes run).",
      visible_when=when("preset", "audited")),
    f("kinematics_friction_deg", "Kinematics: friction angle (deg)", "float", 34.0,
      "Friction angle for every stage-05 kinematic test (engine default 30; the audited example "
      "config uses 34).",
      min=0.01, max=89.99),
]

# --------------------------------------------------------------------------- #
# Advanced (collapsed) - gap analysis section 9.2, row by row
# --------------------------------------------------------------------------- #
A = {"group": "Advanced"}
ADVANCED = [
    f("facets_normal_radius_mult", "Facets: normal radius (x s)", "float", 5.0,
      "facets.normal_radius_mult: normal-estimation neighbourhood radius in multiples of spacing s "
      "(the stage-03 prompt proposes it).", group="Advanced", collapsed=True),
    f("facets_max_neighbors", "Facets: PCA neighbour cap", "str", "auto",
      "facets.max_neighbors: 'auto' (k from the radius, clipped to 16..96), 'fixed_radius' (every "
      "point within the radius, no cap) or a whole number >= rg_knn + 1 and <= 4096 (the ceiling).", **A),
    f("facets_multiscale_radii_mult", "Facets: multi-scale radii (x s)", "str", "",
      "facets.multiscale_radii_mult: comma-separated multiples of s, e.g. '3, 5, 8'; the best "
      "planarity wins. Empty = single scale (key omitted).", **A),
    f("facets_residual_mad_mult", "Facets: residual MAD multiple", "float", 4.0,
      "facets.residual_mad_mult: plane-fit residual threshold = this x MAD of the pilot residuals.", **A),
    f("facets_rg_angle_deg", "Facets: region-growing angle (deg)", "float", 12.0,
      "facets.rg_angle_deg: max angle between neighbour normals.", **A),
    f("facets_rg_knn", "Facets: kNN graph size", "int", 12,
      "facets.rg_knn: neighbour graph size for region growing.", min=1, **A),
    f("facets_rg_min_facet_points", "Facets: min facet points", "int", 30,
      "facets.rg_min_facet_points: discard smaller facets.", min=1, **A),
    f("facets_sliver_planarity_rel", "Facets: sliver planarity (relative)", "float", 0.75,
      "facets.sliver_planarity_rel: facets whose mean planarity is below this fraction of the median "
      "planarity of large facets are discarded as junction slivers.", **A),
    f("facets_joint_set_min_facets", "Facets: min facets per joint set", "int", 5,
      "facets.joint_set_min_facets: the validity minimum per set; twice it is the clustering minimum "
      "and the facet count divided by it caps the K search.", min=1, **A),
    f("facets_max_undefined_pca_normal_fraction", "Facets: max undefined-normal fraction", "float", 0.001,
      "facets.max_undefined_pca_normal_fraction: QC gate - stage 03 stops when more than this fraction "
      "of PCA normals is undefined (equality passes).", min=0, max=1, **A),
    f("facets_input_normal_orientation", "Facets: input normal orientation", "choice", "preserve",
      "facets.input_normal_orientation. preserve: keep the supplied signs and gate on their agreement "
      "with the pipeline's oriented copy (<= 0.5 stops; waiver below). pipeline: treat them as axes "
      "and let the orientation reference decide the signs.",
      choices=["preserve", "pipeline"], visible_when=when("facets_use_input_normals", True), **A),
    f("facets_invalid_input_normal_policy", "Facets: invalid input normals", "choice", "fail",
      "facets.invalid_input_normal_policy. fail: a non-finite or zero supplied normal stops the run. "
      "replace_with_computed: such rows take the PCA normal where it is defined.",
      choices=["fail", "replace_with_computed"], visible_when=when("facets_use_input_normals", True), **A),
    f("facets_flip_normals", "Facets: flip normals", "bool", False,
      "facets.flip_normals: force-invert all normals after automatic orientation. Sign is CRITICAL "
      "for convex/concave classification in stage 05; flipping makes the orientation 'unverified', so "
      "05 then needs the waiver 'allow unverified outward' below.", **A),
    f("orientation_rotation_angle_deg", "Orientation: rotation to north (deg)", "str", "",
      "orientation.rotation = {\"angle_deg\": v, \"pivot\": \"centroid\"}: a clockwise rotation from +Y "
      "to true north about the cloud centroid, applied in stage 02 (replaces the local-frame menu; "
      "honoured under --yes). Empty = none (key omitted).", **A),
    f("orientation_min_reference_margin", "Orientation: min reference margin", "float", 0.1,
      "orientation.min_reference_margin: a component whose |mean alignment| with the reference is <= "
      "this is ambiguous and stage 03 stops. Strictly between 0 and 1.", min=0.001, max=0.999, **A),
    f("joint_sets_downstream_source", "Joint sets: downstream source", "choice", "auto",
      "joint_sets.downstream_source: the method whose adopted model gives the set ids stages 04-06 "
      "read. Must be one of the ticked methods. Auto (the default) takes the first ticked method in "
      "the pipeline's order (watson, spherical_kmeans, gmm); the engine's own default is watson.",
      choices=["auto", "watson", "spherical_kmeans", "gmm"],
      choice_labels=["Auto (first ticked method)", "Watson method", "Spherical K-means",
                     "Gaussian mixture (GMM)"], **A),
    f("joint_sets_k_min", "Joint sets: min K", "int", 1,
      "joint_sets.k_min: smallest K of the search (K mode auto; >= 1).",
      min=1, visible_when=when("joint_sets_k_mode", "auto"), **A),
    f("joint_sets_k_max", "Joint sets: max K", "int", 8,
      "Largest K of the joint-set search (joint_sets.k_max); the facet count caps it further.",
      min=1, visible_when=when("joint_sets_k_mode", "auto"), **A),
    f("joint_sets_competitive_margin", "Joint sets: competitive margin", "float", 10.0,
      "joint_sets.competitive_margin: a valid K whose primary pseudo-BIC is within this of the "
      "selected K's is competitive and can raise optimization_unstable (>= 0).", min=0, **A),
    f("joint_sets_stability_bootstraps", "Joint sets: bootstrap resamples", "int", 10,
      "joint_sets.stability_bootstraps: resamples of the bootstrap_stability criterion [5, 100].",
      min=5, max=100, visible_when=when("joint_sets_crit_bootstrap", True), **A),
    f("joint_sets_bootstrap_restarts", "Joint sets: restarts per bootstrap refit", "int", 10,
      "joint_sets.bootstrap_restarts: restarts of every method's refit on a resample [3, 200].",
      min=3, max=200, visible_when=when("joint_sets_crit_bootstrap", True), **A),
    f("joint_sets_criteria_subsample", "Joint sets: criteria subsample", "int", 5000,
      "joint_sets.criteria_subsample: above this many facets, silhouette and Calinski-Harabasz run on "
      "a seeded subsample of this size (>= 1000).", min=1000, **A),
    f("joint_sets_kmeans_n_init_min", "Joint sets: K-means++ min restarts", "int", 50,
      "joint_sets.kmeans_n_init_min: fewest k-means++ restarts per K (spherical K-means; also gmm's "
      "start). Inert without those methods.", min=1, **A),
    f("joint_sets_kmeans_n_init_max", "Joint sets: K-means++ max restarts", "int", 200,
      "joint_sets.kmeans_n_init_max: ceiling of k-means++ restarts per K (>= the minimum).", min=1, **A),
    f("joint_sets_kmeans_tol", "Joint sets: K-means tolerance", "float", 0.000001,
      "joint_sets.kmeans_tol: relative tolerance on the K-means objective, strictly between 0 and 1.",
      min=0.000001, max=0.999999, **A),
    f("joint_sets_em_min_starts", "Joint sets: EM min starts", "int", 50,
      "joint_sets.em_min_starts: fewest EM starts per candidate K (the Watson and gmm start rule).",
      min=1, **A),
    f("joint_sets_em_max_starts", "Joint sets: EM max starts", "int", 200,
      "joint_sets.em_max_starts: ceiling of EM starts per K (>= the minimum); reaching it without the "
      "stop rule marks the fit unstable.", min=1, **A),
    f("joint_sets_em_min_recoveries", "Joint sets: EM min recoveries", "int", 3,
      "joint_sets.em_min_recoveries: converged starts that must reach the best basin.", min=1, **A),
    f("joint_sets_em_final_window", "Joint sets: EM final window", "int", 25,
      "joint_sets.em_final_window: none of the last this-many starts may improve the best.", min=1, **A),
    f("joint_sets_kappa_precision_deg", "Joint sets: declared precision (deg)", "float", 0.5,
      "joint_sets.kappa_precision_deg: declared orientation precision; the Watson kappa ceiling is "
      "1 / (2 sigma^2) (0.5 deg -> 6565.6) and gmm's covariance floor derives from it. > 0.",
      min=0.001, **A),
    f("adopt", "Joint sets: adopt (batch runs)", "str", "",
      "Joint-set adoption for a run without the review prompt (--yes). 'selected_valid' (the Watson "
      "selected valid model) or {\"K\": N} (the Watson search fit at K = N): Watson forms, only with "
      "watson as the downstream source - refused with spherical K-means or GMM. "
      "{\"method\": m, \"K\": N} or {\"method\": m, \"criterion\": c}: m must be the downstream source "
      "(a ticked method), N a valid K of its search, c a ticked criterion. Leave empty to decide at "
      "the review.", **A),
    f("kinematics_declared_joint_families", "Kinematics: declared joint families", "str", "",
      "kinematics.declared_joint_families: " + ROWS_HELP + " - face-parallel candidate sets declared "
      "joint families (role j) without the stage-05 role question. Empty = none.", **A),
    f("kinematics_face_surface_families", "Kinematics: face-surface families", "str", "",
      "kinematics.face_surface_families: " + ROWS_HELP + " - sets declared face surfaces (role f); any "
      "set may be named. A set in both lists stops the stage. Empty = none.", **A),
    f("kinematics_interactive_role_tolerance_deg", "Kinematics: role tolerance (deg)", "float", 10.0,
      "kinematics.interactive_role_tolerance_deg: the tolerance_deg written into an interactive j / f "
      "declaration. Strictly between 0 and 90.", min=0.01, max=89.99, **A),
    f("kinematics_face_parallel_candidate_deg", "Kinematics: face-parallel candidate (deg)", "float", 20.0,
      "kinematics.face_parallel_candidate_deg: a set within this axial angle of the global face is a "
      "face-parallel candidate (neutral until a role is given). 0 = none; below 90.",
      min=0, max=89.99, **A),
    f("stereonet_face_override_dip_dipdir", "Stereonet: global face override", "str", "",
      "stereonet.face_override_dip_dipdir: 'dip, dipdir' in degrees; skips the stage-05 global-face "
      "prompt. Empty = ask (key omitted).", **A),
    f("stereonet_planar_dipdir_window_deg", "Stereonet: planar dip-direction window (deg)", "float", 30.0,
      "stereonet.planar_dipdir_window_deg: lateral window of facet dip direction around the face dip "
      "direction (0, 180].", min=0.01, max=180, **A),
    f("stereonet_toppling_strike_window_deg", "Stereonet: toppling strike window (deg)", "float", 30.0,
      "stereonet.toppling_strike_window_deg: Goodman & Bray strike window (0, 180].",
      min=0.01, max=180, **A),
    f("stereonet_hinge_strike_window_deg", "Stereonet: hinge strike window (deg)", "float", 30.0,
      "stereonet.hinge_strike_window_deg: strike window of hinge-candidate edges (0, 180].",
      min=0.01, max=180, **A),
    f("stereonet_hinge_max_plunge_deg", "Stereonet: hinge max plunge (deg)", "float", 20.0,
      "stereonet.hinge_max_plunge_deg: hinge-candidate edges plunge at most this [0, 90].",
      min=0, max=90, **A),
    f("kinematics_face_side_margin_deg", "Kinematics: face-side margin (deg)", "float", 1.0,
      "kinematics.face_side_margin_deg: a face within this of dip 90 is face_side_ambiguous (its tests "
      "are undefined, never false). >= 0 and below 90.", min=0, max=89.99, **A),
    f("kinematics_wedge_min_dihedral_deg", "Kinematics: wedge min dihedral (deg)", "float", 20.0,
      "kinematics.wedge_min_dihedral_deg: minimum dihedral angle between the two sides of a chain for "
      "the primary wedge population [0, 90].", min=0, max=90, **A),
    f("kinematics_wedge_intersection_tolerance_deg", "Kinematics: wedge intersection tolerance (deg)",
      "float", 10.0,
      "kinematics.wedge_intersection_tolerance_deg: largest axial angle between the measured chain "
      "direction and the intersection of its two planes (0, 90].", min=0.01, max=90, **A),
    f("kinematics_vertical_ambiguity_margin_deg", "Kinematics: vertical ambiguity margin (deg)", "float", 1.0,
      "kinematics.vertical_ambiguity_margin_deg: a facet or set verdict that depends on the dip "
      "direction is undefined when 90 - dip <= max(this, sigma). >= 0 and below 90.",
      min=0, max=89.99, **A),
    f("kinematics_local_face_fallback", "Kinematics: local face fallback", "choice", "none",
      "kinematics.local_face_fallback: an item whose local face has too little support - none: "
      "undefined; global: the global face (counted).", choices=["none", "global"], **A),
    f("sectors_mode", "Sectors: mode", "choice", "auto",
      "sectors.mode. auto: breaks where the face orientation drifts; manual: breaks from config; off: "
      "a single sector.", choices=["auto", "manual", "off"], **A),
    f("sectors_max_drift_deg", "Sectors: max drift (deg)", "float", 15.0,
      "sectors.max_drift_deg: a new sector when the face drifts this far.", **A),
    f("sectors_local_face_radius_m", "Sectors: local face radius (m)", "float", 5.0,
      "sectors.local_face_radius_m: radius of an edge's local face.", **A),
    f("edges_adjacency_tol_mult", "Edges: adjacency tolerance (x s)", "float", 2.5,
      "edges.adjacency_tol_mult: tau, in multiples of s.", **A),
    f("edges_min_internormal_angle_deg", "Edges: min inter-normal angle (deg)", "float", 12.0,
      "edges.min_internormal_angle_deg: reject near-parallel facet pairs.", **A),
    f("edges_min_edge_length_mult", "Edges: min edge length (x s)", "float", 4.0,
      "edges.min_edge_length_mult: shorter contacts are degenerate.", **A),
    f("edges_nms_enabled", "Edges: suppress duplicate chains (NMS)", "bool", True,
      "edges.nms_enabled: near-parallel, near-coincident chains from different facet pairs are one "
      "physical break - the longest is kept, the rest marked duplicates.", **A),
    f("hazard_grid_cell_m", "Hazard: grid cell (m)", "float", 2.0,
      "hazard.grid_cell_m: grid cell size in metres (physical - hazard concerns real block scales). > 0.",
      min=0.001, **A),
    f("hazard_grid_mode_face", "Hazard: face grid", "bool", True,
      "hazard.grid_modes 'face': u along the strike of the global face, v = elevation. At least one "
      "grid must be ticked.", **A),
    f("hazard_grid_mode_plan", "Hazard: plan grid", "bool", True,
      "hazard.grid_modes 'plan': u = easting, v = northing (map view).", **A),
    f("hazard_min_cell_points", "Hazard: min cell points", "int", 25,
      "hazard.min_cell_points: fewest rock points for a cell's local orientation to be trusted (else "
      "the global face). >= 1.", min=1, **A),
    f("hazard_min_cell_resultant", "Hazard: min cell resultant", "float", 0.2,
      "hazard.min_cell_resultant: resultant length below which a cell takes the global face (0, 1].",
      min=0.001, max=1, **A),
    f("hazard_set_spacing_gap_floor_m", "Hazard: set-spacing gap floor (m)", "float", 0.05,
      "hazard.set_spacing_gap_floor_m: centroid gaps along the set normal at or below this are "
      "discarded before the median spacing. >= 0.", min=0, **A),
    f("hazard_set_spacing_min_facets", "Hazard: set-spacing min facets", "int", 3,
      "hazard.set_spacing_min_facets: a set with fewer facets has no median spacing. >= 2.", min=2, **A),
    f("point_density_enabled", "Point density: enabled", "bool", True,
      "point_density.enabled: per-point (moving-neighbourhood) hazard fields; off = no radius prompt.", **A),
    f("point_density_radius_m", "Point density: radius (m)", "str", "",
      "point_density.radius_m: the neighbourhood radius in metres (> 0). Empty = radius multiple x "
      "measured spacing, proposed to the operator for confirmation (key omitted).", **A),
    f("point_density_radius_mult_spacing", "Point density: radius multiple (x s)", "float", 30.0,
      "point_density.radius_mult_spacing: the proposed radius = this x measured spacing when the "
      "radius is empty. > 0.", min=0.001, **A),
    f("point_density_kernel", "Point density: kernel", "choice", "tophat",
      "point_density.kernel: the neighbourhood weighting.", choices=["tophat", "gaussian"], **A),
    f("point_density_max_query_nodes", "Point density: max query nodes", "int", 120000,
      "point_density.max_query_nodes: node cap of the per-point fields. >= 1.", min=1, **A),
    f("stereonet_length_weighted", "Stereonet: length-weighted", "bool", True,
      "stereonet.length_weighted: weight each lineation by chain length (recommended).", **A),
    f("stereonet_dpi", "Stereonet: figure DPI", "int", 300,
      "stereonet.dpi: stage-05 figure resolution.", min=50, **A),
    f("hazard_dpi", "Hazard: figure DPI", "int", 300,
      "hazard.dpi: stage-06 figure resolution. >= 1.", min=1, **A),
    f("stereonet_save_pdf", "Stereonet: also save PDF", "bool", True,
      "stereonet.save_pdf: write the .pdf twin of every stage-05 figure (not registered as an artifact).",
      **A),
    f("hazard_save_pdf", "Hazard: also save PDF", "bool", True,
      "hazard.save_pdf: write the .pdf twin of every stage-06 figure (not registered as an artifact).", **A),
    f("random_seed", "Random seed", "int", 42, "PipelineConfig.random_seed.", **A),
    # the eight waivers (gap analysis sections 2.12 and 9.2), each with its warning
    f("orientation_allow_unverified_outward", "Waiver: allow an unverified outward orientation", "bool", False,
      "orientation.allow_unverified_outward. WARNING: lets stage 05 run on normals whose outward sign "
      "was not verified (flipped normals, supplied normals kept without a reference, a waived sign "
      "conflict). 05 then classifies nothing as convex or concave - every convexity is NA. Recorded "
      "in the run card. With Orientation reference Legacy up (Legacy preset) the adapter writes it as "
      "true.", **A),
    f("facets_allow_input_sign_conflict", "Waiver: allow an input sign conflict", "bool", False,
      "facets.allow_input_sign_conflict. WARNING: continues when the supplied normals agree with the "
      "pipeline's orientation on 50 % or less of the points (a sign seam, or a tie with no dominant "
      "convention); the orientation becomes unverified. Recorded in the run card.", **A),
    f("ingest_allow_prefix_matching", "Opt-in: column prefix matching", "bool", False,
      "ingest.allow_prefix_matching. WARNING: a role may claim a column whose name only STARTS with a "
      "synonym ('range' and 'rms' both look like R) - lossy. Under --yes a required role matched by "
      "prefix still stops. Recorded.", **A),
    f("ingest_allow_legacy_resume", "Waiver: resume a chain without an input fingerprint", "bool", False,
      "ingest.allow_legacy_resume. WARNING: resumes a run chain whose manifest predates input "
      "fingerprints, so the pipeline cannot verify that the reused stages come from this cloud. "
      "Recorded in the new run's manifest.", **A),
    f("ingest_allow_unverified_fingerprint", "Waiver: resume with an unverifiable input", "bool", False,
      "ingest.allow_unverified_fingerprint. WARNING: resumes when the input identity cannot be "
      "compared (the chain recorded no fingerprint, or this input cannot be fingerprinted now). "
      "Recorded as fingerprint_unverified.", **A),
    f("ingest_allow_damaged_source_provenance", "Waiver: accept a damaged source run card", "bool", False,
      "ingest.allow_damaged_source_provenance. WARNING: consumes a borrowed stage whose "
      "resolved_run.json is present but unreadable or schema-invalid - that stage's provenance is "
      "then unknown. Recorded.", **A),
    f("facets_allow_legacy_normal_validity", "Waiver: accept pre-N11 point attributes", "bool", False,
      "facets.allow_legacy_normal_validity. WARNING: consumes a point_attrs.npz without the "
      "final_direction_valid mask (a finite-vector mask is used instead), so the undefined-normal QC "
      "gate was never applied to that stage 03. Recorded.", **A),
    f("convexity_estimator", "Convexity estimator", "choice", "validity_domain",
      "convexity.estimator: the edge convexity estimator of the default mode. validity_domain (audited "
      "default): a side with too few annulus points is undefined and the edge NA. facet_centroid "
      "(estimator B) failed its synthetic gate and is not audited convexity evidence; the pipeline "
      "refuses it unless 'Allow unaudited estimator' is ticked. The legacy stage reads neither key.",
      choices=["validity_domain", "facet_centroid"], **A),
    f("convexity_allow_unaudited_estimator", "Waiver: allow the unaudited convexity estimator", "bool", False,
      "convexity.allow_unaudited_estimator. WARNING: permits convexity.estimator 'facet_centroid', "
      "which failed its synthetic gate and is not audited convexity evidence. Pair it with Convexity "
      "estimator 'facet_centroid'. Recorded.", **A),
    # -- the legacy block (G3b): only under the 'legacy_aug2026' preset; defaults =
    #    the pipeline's audited defaults (inert), the preset sets the file's values
    f("orientation_allow_legacy_up", "Allow legacy up", "bool", False,
      "Reproduction only. orientation.allow_legacy_up: the waiver for orientation.reference "
      "'legacy_up' (the pre-O1 rule: keep a component iff its mean n_z >= 0, no ambiguity gate). The "
      "adapter writes it as true whenever Orientation reference is Legacy up.", **A),
    f("facets_growth_order", "Growth order", "choice", "canonical",
      "Reproduction only. facets.growth_order: 'legacy' visits the region-growing graph in KD-tree row "
      "order with an unstable seed sort (the fa564dc behaviour, whose facet map depends on the "
      "neighbour visiting order); needs 'Allow legacy growth order'. 'canonical' is the audited order.",
      choices=["canonical", "legacy"], **A),
    f("facets_allow_legacy_growth_order", "Allow legacy growth order", "bool", False,
      "Reproduction only. facets.allow_legacy_growth_order: the waiver for Growth order 'legacy'. "
      "Recorded in the run card.", **A),
    f("joint_sets_em_mode", "EM mode", "choice", "multi_start",
      "Reproduction only. joint_sets.em_mode: 'legacy_single_start' is the pre-U5 joint-set selection "
      "(one random EM start per K in the facet-table order, the best BIC over every K, no "
      "minimum-support rule); watson only, K from 1 to max K; needs 'Allow legacy single start'. "
      "'multi_start' is the audited selection.",
      choices=["multi_start", "legacy_single_start"], **A),
    f("joint_sets_allow_legacy_single_start", "Allow legacy single start", "bool", False,
      "Reproduction only. joint_sets.allow_legacy_single_start: the waiver for EM mode "
      "'legacy_single_start'. Recorded in the run card.", **A),
    f("edges_legacy_mode", "Legacy edges", "bool", False,
      "Reproduction only. edges.legacy_mode: the published 04 chains - unsplit (a chain may mix set "
      "pairs), the chain length the sum of its members' lengths, no chain minimum in 04; needs "
      "'Allow legacy edges'.", **A),
    f("edges_allow_legacy_edges", "Allow legacy edges", "bool", False,
      "Reproduction only. edges.allow_legacy_edges: the waiver for Legacy edges. Recorded in the run "
      "card.", **A),
    f("stereonet_min_chain_length_m", "Legacy 05 min chain (m)", "float", 0.0,
      "Reproduction only. stereonet.min_chain_length_m: the published 05's own minimum chain length "
      "in metres (0.4 in the August 2026 runs). A default 05 accepts only 0 or the stage-04 value, so "
      "the adapter writes it under this preset only.", min=0, **A),
    f("kinematics_legacy_mode", "Legacy kinematics", "bool", False,
      "Reproduction only. kinematics.legacy_mode: the published 05 (faces folded to the upper "
      "hemisphere, the global face for every planar / toppling test, the old set exclusion); records "
      "kinematics_status legacy_unassessed; needs 'Allow legacy kinematics'.", **A),
    f("kinematics_allow_legacy_kinematics", "Allow legacy kinematics", "bool", False,
      "Reproduction only. kinematics.allow_legacy_kinematics: the waiver for Legacy kinematics. "
      "Recorded in the run card.", **A),
    f("hazard_legacy_mode", "Legacy hazard", "bool", False,
      "Reproduction only. hazard.legacy_mode: the published 06 layers (its own Markland and "
      "Goodman-Bray tests against a folded cell face, the summed chain length); needs a legacy 05 and "
      "'Allow legacy hazard'.", **A),
    f("hazard_allow_legacy_hazard", "Allow legacy hazard", "bool", False,
      "Reproduction only. hazard.allow_legacy_hazard: the waiver for Legacy hazard. Recorded in the "
      "run card.", **A),
    f("batch_yes", "Batch mode (--yes)", "bool", False, BATCH_HELP, **A),
    f("tag", "Run tag", "str", "",
      "Suffix for geohazard's native run folder name (CLI --tag); the launch time _HHMMSS is appended. "
      "Empty = the preset's name (e.g. audited_HHMMSS).", **A),
]

REDO = f("redo", "Redo from stage", "choice", "05_stereonet",
         "Recompute this stage and everything after it (CLI --redo); earlier stages are reused from "
         "the previous run's checkpoints. Default shows the spec's example (retry a new friction angle).",
         choices=STAGES)


# --------------------------------------------------------------------------- #
# G3c (2026-11-09): short labels - every label <= 28 characters, plain words, no
# "Section:" prefix. A renamed field's old label goes in front of its help, so
# no detail and no help sentence is lost.
# --------------------------------------------------------------------------- #
MAX_LABEL = 28
LABELS = {
    # Frequently used (Mohammad's targets); G3b: no-break spaces keep "(E N Z)" whole
    "reference_xyz": "Reference point (E N Z)",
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
    "stereonet_ask_exclusion": "Ask about exclusion",
    "kinematics_friction_deg": "Friction angle (deg)",
    # Advanced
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
    "adopt": "Adopt (batch runs)",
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
    "orientation_allow_unverified_outward": "Allow unverified outward",
    "facets_allow_input_sign_conflict": "Allow input sign conflict",
    "ingest_allow_prefix_matching": "Column prefix matching",
    "ingest_allow_legacy_resume": "Resume without fingerprint",
    "ingest_allow_unverified_fingerprint": "Resume unverifiable input",
    "ingest_allow_damaged_source_provenance": "Accept damaged run card",
    "facets_allow_legacy_normal_validity": "Accept pre-N11 attributes",
    "convexity_allow_unaudited_estimator": "Allow unaudited estimator",
}


def shorten(rows, table_out):
    """Apply LABELS: the old label goes in front of the help (kept whole)."""
    for row in rows:
        new = LABELS.get(row["key"])
        if new is not None and new != row["label"]:
            old, old_help = row["label"], row["help"]
            row["label"] = new
            row["help"] = "{0}. {1}".format(old, old_help)
            assert row["help"].endswith(old_help)            # every existing sentence kept
            table_out.append((row["key"], old, new))
        assert len(row["label"]) <= MAX_LABEL, (row["key"], row["label"])
        assert ": " not in row["label"], (row["key"], row["label"])   # no "Section:" prefix
    return rows


# --------------------------------------------------------------------------- #
# G3b (2026-11-10): the two presets. Fields shown only under one preset (the
# virtual 'preset' visible_when field, amendment A4); one controller per field.
# --------------------------------------------------------------------------- #
AUDITED, LEGACY = "audited", "legacy_aug2026"
#: hidden under Legacy: refused or ignored in legacy mode (config.py / s2_facets.py
#: lines in the G3b report); a hidden field is never written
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
LEGACY_ONLY = (
    "orientation_allow_legacy_up", "facets_growth_order", "facets_allow_legacy_growth_order",
    "joint_sets_em_mode", "joint_sets_allow_legacy_single_start", "edges_legacy_mode",
    "edges_allow_legacy_edges", "stereonet_min_chain_length_m", "kinematics_legacy_mode",
    "kinematics_allow_legacy_kinematics", "hazard_legacy_mode", "hazard_allow_legacy_hazard",
)
PRESETS = {
    "schema": 1,
    "default": AUDITED,
    "presets": {
        AUDITED: {
            "label": "Audited (default)",
            "values": {
                "reference_mode": "reference_point",
                "facets_use_input_normals": False,
                "edges_min_chain_length_m": 0.4,
                "stereonet_cat_jj": True, "stereonet_cat_jf": True, "stereonet_cat_ff": True,
                "stereonet_cat_ju": True, "stereonet_cat_fu": True, "stereonet_cat_uu": True,
                "stereonet_exclude_sets": "",
                "kinematics_friction_deg": 34.0,
                "kinematics_declared_joint_families": "",
                "kinematics_face_surface_families": "",
                "adopt": "",
                "joint_sets_downstream_source": "auto",
            },
        },
        LEGACY: {
            "label": "Legacy reproduction (Aug 2026)",
            "warning": "Reproduces the August 2026 results; not for new analyses. For the published "
                       "walls also tick 'Use the cloud's normals'.",
            "values": {
                "reference_mode": "legacy_up",
                "orientation_allow_legacy_up": True,
                "orientation_allow_unverified_outward": True,
                "facets_growth_order": "legacy",
                "facets_allow_legacy_growth_order": True,
                "joint_sets_em_mode": "legacy_single_start",
                "joint_sets_allow_legacy_single_start": True,
                "adopt": "selected_valid",
                "edges_legacy_mode": True,
                "edges_allow_legacy_edges": True,
                "edges_min_chain_length_m": 0.4,
                "stereonet_min_chain_length_m": 0.4,
                "kinematics_legacy_mode": True,
                "kinematics_allow_legacy_kinematics": True,
                "kinematics_friction_deg": 34.0,
                "hazard_legacy_mode": True,
                "hazard_allow_legacy_hazard": True,
            },
        },
    },
}


def gate_presets(rows):
    """visible_when on the virtual 'preset' field; a field keeps at most one controller."""
    keys = {r["key"] for r in rows}
    assert set(AUDITED_ONLY) <= keys and set(LEGACY_ONLY) <= keys
    for row in rows:
        gate = AUDITED if row["key"] in AUDITED_ONLY else LEGACY if row["key"] in LEGACY_ONLY else None
        if gate is None:
            continue
        current = row.get("visible_when")
        assert current in (None, when("preset", gate)), (row["key"], current)
        row["visible_when"] = when("preset", gate)
        if gate == LEGACY:
            assert row["help"].startswith("Reproduction only. "), row["key"]
    for preset in PRESETS["presets"].values():
        assert set(preset["values"]) <= keys, set(preset["values"]) - keys
    return rows


def dump(fields):
    return json.dumps({"version": 2, "fields": fields}, indent=2, ensure_ascii=False) + "\n"


#: engines/geohazard/tools/gen_params.py -> engines/geohazard (next to engine.yaml)
ENGINE_DIR = Path(__file__).resolve().parents[1]

USAGE = "usage: python engines/geohazard/tools/gen_params.py [OUT_DIR [LABEL_TABLE.tsv]]"


def main(engine_dir=None, label_table=None):
    """Write the three files into engine_dir (default: engines/geohazard)."""
    engine_dir = Path(engine_dir) if engine_dir else ENGINE_DIR
    table = []
    shorten(FREQUENT + ADVANCED + [REDO], table)
    unknown = set(LABELS) - {r["key"] for r in FREQUENT + ADVANCED}
    assert not unknown, unknown
    if label_table:
        Path(label_table).write_text(
            "\n".join("{0}\t{1}\t{2}".format(*t) for t in table) + "\n", encoding="utf-8")
    run = gate_presets(FREQUENT + ADVANCED)
    keys = [r["key"] for r in run]
    assert len(keys) == len(set(keys)), "duplicate key"
    (engine_dir / "params_run.json").write_bytes(dump(run).encode("utf-8"))
    redo_text = dump([REDO] + run).replace("\r\n", "\n").replace("\n", "\r\n")
    (engine_dir / "params_redo.json").write_bytes(redo_text.encode("utf-8"))
    (engine_dir / "presets_run.json").write_bytes(
        (json.dumps(PRESETS, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    print("fields:", len(run), "| frequently used:", len(FREQUENT), "| advanced:", len(ADVANCED),
          "| audited-only:", len(AUDITED_ONLY), "| legacy-only:", len(LEGACY_ONLY))


if __name__ == "__main__":
    if len(sys.argv) > 3:
        sys.exit(USAGE)
    main(*sys.argv[1:])
