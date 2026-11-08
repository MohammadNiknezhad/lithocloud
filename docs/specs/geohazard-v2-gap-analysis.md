# geohazard v2 — gap analysis (Step 1, read-only)

**Written 2026-11-06 against `../geohazard-pipeline` at `dd806ff`** (`main` = `unit1-fixes` =
`dd806ff` "docs(J-2): ratifications, report addendum, over-splitting wording restricted to measured
cases, J-3 ruling (operator chooses K)"). The four commits since the audit baseline `7775c32`, all
verified in the sibling repo's history: `0d9936b` (R-1, operator-adopted joint sets, interactive
roles, selected-K stability, example configs, launcher), `5753f03` (J-1, joint-set methods
dispatcher, frozen facet table, spherical K-means++, K-criteria table, review/adoption by method),
`04d997c` (J-2, criteria plots, adoption confirmation, weighted GMM, bootstrap defaults),
`dd806ff` (J-2 docs, J-3 ruling). The sibling working tree carries one local edit, `run_pipeline.py`
lines 56/58/60/70 (CLOUD, CONFIG, RUNS_DIR, TAG set to Mohammad's `E:\...\Test_Classroom` paths) and
untracked test-data folders; everything below cites the committed `dd806ff` text (`git show
dd806ff:run_pipeline.py` for the launcher). Nothing in either repo was modified by this analysis;
the only runs were the pipeline's own fixtures, into a scratch folder outside both repos.

Authoritative sources, in the order they were read: `geohazard_pipeline/config.py` (strict loader,
1814 lines), `configs/default_example.json`, `configs/legacy_reproduction.json`, `configs/README.md`,
`docs/HOW_TO_RUN.md`, `README.md` (contracts and resume sections, review grammar, roles),
`MANUAL.md`, `docs/DECISION_R1_2026-10-19.md`, `DECISION_J1_2026-10-25.md`,
`DECISION_J2_2026-10-27.md`, `tests/data/js_1/INTERFACE_J1.md`, `tests/data/js_2/INTERFACE_J2.md`,
`tests/data/r1/INTERFACE_R1.md` (the role grammar lives there, not in J1/J2), `run_pipeline.py`,
`geohazard_pipeline/main.py`, and the stage modules for every prompt and writer cited.
`file:line` references are to those files; `adapter.py` / `params_run.json` refer to
`engines/geohazard/` in this repo at `b15f094` (the committed plug; the uncommitted ricp 0.5.0 work in
the working tree does not touch `engines/geohazard/`).

Shell state this analysis assumes: LithoCloud `b15f094` plus the uncommitted ricp 0.5.0 shell
changes (field types `xyz_list` / `indexed_xyz_list`, `choice_labels`, `adapter_cancelled.txt`),
which are pending Mohammad's review and are referenced below where they matter.

---

## 1. Mismatch table — what `engines/geohazard/` sends today vs `main.py` / `config.py` at `dd806ff`

### 1.1 Config keys written to `config_overrides.json` (`adapter.py:80-104 _CONFIG_MAP`, `:158-178 build_config_overrides`)

Every exposed field is written explicitly, defaults included (`adapter.py:163-166`), so a key the
pipeline now refuses or warns on is sent on EVERY run.

| plug key (params_run.json) → config key (adapter.py) | pipeline at dd806ff | verdict |
|---|---|---|
| `random_seed` (params_run.json:34) → top-level `random_seed` (adapter.py:168) | `PipelineConfig.random_seed: int = 42` (config.py:743); int check (config.py:1632-1637) | OK |
| `facets_normal_radius_mult` (:41) → `facets.normal_radius_mult` | config.py:167, float 5.0 | OK |
| `facets_rg_angle_deg`, `facets_rg_knn`, `facets_rg_min_facet_points` (:48-69) → `facets.rg_angle_deg/rg_knn/rg_min_facet_points` | config.py:221-223 (12.0 / 12 / 30) | OK |
| `facets_joint_set_max_k` (:71) → `facets.joint_set_max_k` (adapter.py:85) | **deprecated alias** of `joint_sets.k_max` (config.py:55-61 `MOVED_FACET_FIELDS`, `DEPRECATED_ALIASES`); accepted with `WARNING: configuration key facets.joint_set_max_k is deprecated; use joint_sets.k_max. Its value (8) was applied to joint_sets.k_max.` (config.py:1200-1201); refused if `joint_sets.k_max` is also given (config.py:796-802); `FacetConfig.__setattr__` refuses the old name as a field (config.py:311-316) | RENAME → `joint_sets.k_max` |
| `facets_joint_set_fixed_k` (:79, str "" → `None` via adapter.py:151) → `facets.joint_set_fixed_k` | deprecated alias of `joint_sets.fixed_k` (config.py:57-61); a non-null value ALSO sets `joint_sets.k_mode = "fixed"` (config.py:955-956, 1197-1199); the plug sends `null` when empty, which still triggers the WARNING line with value `null` | RENAME → `joint_sets.k_mode` + `joint_sets.fixed_k` (a null must be omitted, not sent) |
| `facets_use_input_normals` (:86), `facets_flip_normals` (:93) → `facets.use_input_normals/flip_normals` | config.py:172, 287 | OK; a given `flip_normals: false` makes the invert prompt show `enter = n` (s2_facets.py:6578-6580) |
| `edges_adjacency_tol_mult`, `edges_min_internormal_angle_deg`, `edges_min_edge_length_mult` (:100-119) → `edges.*` | config.py:402, 406, 443 | OK |
| `sectors_mode`, `sectors_max_drift_deg` (:121-134) → `sectors.*` | config.py:519-521; mode set `_MODE_SETS` (config.py:1226) | OK |
| `stereonet_display_friction_deg` (:136, default 30.0) → `stereonet.display_friction_deg` (adapter.py:94) | **legacy alias** of `kinematics.friction_deg`: "honoured only when kinematics.friction_deg is absent (null), with a WARNING and friction_source = legacy_alias; both keys present is a loader error" (config.py:558-561, 1086-1095); it was never display-only — it is the angle of EVERY 05 kinematic test | RENAME → `kinematics.friction_deg` (0 < φ < 90) |
| `stereonet_min_chain_length_m` (:143, 0.0) → `stereonet.min_chain_length_m` | ownership moved to **`edges.min_chain_length_m`** (config.py:449-453, 0.4 m, "owned by 04"); in the default mode `stereonet.min_chain_length_m` must be 0 or equal to 04's value or 05 stops (HOW_TO_RUN.md:82-83; s4_stereonet.py:1425 "owned by 04_edges; 05 has no threshold of its own"); it is read as a prompt default only by the legacy 05 (s4:1400-1404) | MOVE → `edges.min_chain_length_m`; drop the 05 key |
| `stereonet_exclude_sets` (:150, space-separated ints; empty → key omitted, adapter.py:175-176) → `stereonet.exclude_sets` | default mode: `[-1]` alone = exclude nothing (config.py:1042-1044); every other entry must be `{"id", "dip", "dip_direction", "tolerance_deg"}` or an axial target `{"dip", "dip_direction", "tolerance_deg"}`; **a bare id other than -1 is refused**: `stereonet.exclude_sets: entry 2 is a bare set id. Set ids are run-local, so an exclusion must carry the orientation it names ...` (config.py:1071-1078); bare ids only with `kinematics.legacy_mode` | RESHAPE → entry records; `[]` ≠ `[-1]` (see §3 P05b) |
| `stereonet_length_weighted`, `stereonet_dpi` (:157-170) → `stereonet.*` | config.py:551, 596 | OK |
| `hazard_grid_cell_m` (:172) → `hazard.grid_cell_m` | config.py:692; range (0, inf) `HAZARD_RANGES` (config.py:1489) | OK |
| `hazard_friction_sweep_deg` (:179, "25 30 35 40") → `hazard.friction_sweep_deg` | **legacy-only key: a default 06 REFUSES it when given** (config.py:720-725 "In the default mode friction_sweep_deg, toppling_phi_deg, toppling_strike_window_deg and min_chain_length_m are legacy keys: a default 06 refuses them when given"; s5_hazard.py:897 `RETIRED_HAZARD_KEYS`, :1699-1707 `hazard.<key> is a key of the legacy 06 only (hazard.legacy_mode) ... Remove the key, or set hazard.legacy_mode: true`; README.md:633-635) | **BREAKS every default-mode run at 06** → send only under the Legacy preset |
| `hazard_toppling_phi_deg` (:186, 30.0) → `hazard.toppling_phi_deg` | same as above (legacy-only, refused by a default 06) | **BREAKS every default-mode run at 06** |
| `point_density_enabled`, `point_density_radius_m` (:193-205) → `point_density.*` | config.py:676-679; `radius_m` null = unset, `0` refused in the default mode (config.py:1560-1564), range (0, inf) | OK |
| (not sent) `point_density.area_mode` | config.py:682 still a field (`"surface" \| "disc"`, config.py:1225) but **legacy-only**: a default 06 refuses it when given (README.md:633-635; s5_hazard.py:897) | must stay unexposed outside the Legacy preset |
| (not sent) `stereonet.wedge_edge_categories` | only the six full names are accepted, `joint-joint, joint-face, face-face, joint-unresolved, face-unresolved, unresolved-unresolved` (config.py:583-584, 1241-1243, 1752-1762 `element 'x' is not one of [...]`); **short names are refused**; the three `*-unresolved` names are refused under `kinematics.legacy_mode` (config.py:1034-1039) | the v2 form's six checkboxes must emit the full names, three of them only under the audited preset |
| (not sent) `joint_sets.allow_provisional_sets` | **retired, refused**: `joint_sets.allow_provisional_sets is no longer a key: R-1 retired the provisional joint sets ... give joint_sets.adopt: "selected_valid" ... or {"K": N} ...; joint_sets.adopt null (the default) stops instead.` (config.py:819-827) | never send |
| (not sent) `orientation.reference` | **required whenever the pipeline computes normals or re-orients supplied ones** (config.py:126-139; s2_facets.py:694-702 `03_facets: orientation.reference is not set, but computed normals require(s) a sign convention...`, fail-fast under `--yes` at s2:6036-6037, interactively at s2:6555) | **the plug cannot run a cloud without Nx/Ny/Nz at all** (interactive or batch) |
| (not sent) `joint_sets.adopt` | null by default; under `--yes` an unresolved fit stops 03 before any facet file (s2:5618-5625); for a 03 with no model `"selected_valid"` is the only way 04-06 can run (run_manager.py:1477-1485) | the `batch_yes` checkbox (params_run.json:27) is unusable without it |
| (not sent) `kinematics.declared_joint_families`, `kinematics.face_surface_families` | config.py:655, 660; the only way to pre-answer the 05 role question | needed for `--yes` runs and for the roles panel |
| (not sent) `assume_yes` | a declared top-level scalar the strict loader accepts (`config.py:845-854`, applied at :1189) and `main.py` never resets — a config file can switch batch mode on silently | the adapter must never write it; `--yes` only via the CLI flag |

### 1.2 CLI flags (`adapter.py:219-256 build_cli_argv`)

| plug | dd806ff `main.py:23-38` | verdict |
|---|---|---|
| positional input (adapter.py:245) | `input` (main.py:25) | OK |
| `--config <run_dir>/config_overrides.json` (adapter.py:245) | `--config` (main.py:26) | OK; the file is strict JSON (an unknown key stops before anything runs, config.py:757-765, 1165-1169) |
| `--to <stage>` (adapter.py:246) | `--to`, default `06_hazard`, choices STAGES (main.py:27-28) | OK |
| `--resume <native run>` / `--redo <stage>` (adapter.py:247-250) | `--resume`, `--redo` (main.py:29-33) | OK; **there is no `--from`** (searched main.py, run_manager.py, docs) |
| `--runs-dir <studio run folder>` (adapter.py:251) | `--runs-dir`, default `runs`, relative to the cwd (main.py:34; run_manager.py:238) | OK — the studio passes an absolute path |
| `--tag` (adapter.py:252-253) | main.py:35; folder `<stamp>[_tag]`, `exist_ok=False` (run_manager.py:236-239): two launches in the same second collide | OK; v2 should always pass a unique tag |
| `--yes` (adapter.py:254-255) | `cfg.assume_yes = True` (main.py:64-65) | OK as a flag; its help in params_run.json:31 ("Still HARD-STOPS if north cannot be verified") is incomplete — see §3.4 |

### 1.3 Prompt handling

The plug runs the pipeline **in-process** in a console window (`adapter.py:327-345
run_geohazard`, `engine.yaml` `interactive: true`), so every prompt reaches the console. It was
designed for two prompts ("column mapping, north confirmation", adapter.py:17-21, engine.yaml:22-24).
At dd806ff there are **22 prompt sites** (§3), including the stage-03 joint-set review loop
(s2_facets.py:5314), the adoption confirmation (s2:7126) and the stage-05 role question
(s4_stereonet.py:1175) — the two human decisions — which the studio neither detects nor supports
with evidence. The in-process import also means the pipeline runs under the studio's interpreter
(§8).

### 1.4 Artifact registration (`adapter.py:274-319 collect_outputs`)

| plug key | files looked for | at dd806ff |
|---|---|---|
| `facets` | `03_facets/facets.csv` | exists (fixture run §7); gains `joint_set_automatic` (R-1) |
| `joint_sets` | `03_facets/joint_sets.csv` | exists; **misses** `03_facets/joint_sets/<method>/*` (8 files per method) and `joint_sets/comparison.csv` (J-1/J-2) |
| `edges` | `04_edges/edges.csv`, `chains.csv` | exist; misses `merge_candidates.csv`, `degenerate_contacts.csv` |
| `stereonet_figures` | `05_stereonet/*.png` | OK (5 PNGs; PDFs not registered) |
| `kinematics` | `kinematic_summary.json` (primary), `sector_kinematics.csv`, `edge_lengths.csv` | `kinematic_summary.json` exists; **`sector_kinematics.csv` NOT FOUND** in a dd806ff run (05 writes `sectors.csv`); `edge_lengths.csv` is now in `06_hazard/`; **misses** `05_stereonet/wedge_chains.csv`, `facet_kinematics.csv`, `kinematics_record.json`, `face_orientation.json`, `lineations.csv` |
| `hazard_maps` | `06_hazard/map_*.png` | OK (44 maps); PDFs and `edge_length_distribution.png` not registered |
| `hazard_tables` | `06_hazard/grid_cells_*.csv` | OK; misses `nodes.csv`, `set_spacing.csv`, `edge_lengths.csv`, `LAYER_GUIDE.txt` |
| `report` | native `manifest.json` | OK; misses `resolved_run.json`, `config_used.json`, every `<stage>/_DONE.json`, the labeled clouds, the 06 peak-memory record (`06_hazard/_DONE.json` top-level `resources`) |

### 1.5 Redo / resume logic (`adapter.py:186-216, 236-240`)

`_native_run_dir_of` walks up from a picked artifact to the folder holding `manifest.json` plus a
stage subfolder — still correct (a dd806ff run folder is `<runs-dir>/<stamp>[_tag]/{manifest.json,
config_used.json, resolved_run.json, 01_ingest/ ... 06_hazard/}`). `_input_file_from` reads
`manifest.json` `input_file` — still written (run_manager.py:556-566). What is missing:
(a) stages before `--redo` are reused **on the presence of `_DONE.json` alone**, with no
configuration comparison (README.md:566-583 "THE GAP"; main.py:81-98), so the plug's habit of
re-sending the full config lets a changed 03/04 key be silently ignored; (b) a redo that reuses a 03
with no joint-set model needs `joint_sets.adopt: "selected_valid"` in THIS invocation's config
(run_manager.py:642-665, 1459); (c) nothing is copied on reuse (run_manager.py:9-12), so
`collect_outputs` scanning only the new native folder registers nothing for reused stages (today's
behaviour; acceptable but should be stated in the run log); (d) the 06 gate (§6) may redo 06 even
when `--redo 05_stereonet` was not asked, printing a NOTICE the studio should surface.

### 1.6 Confirmations asked for, from `config.py` itself

- `display_friction_deg → kinematics.friction_deg`: config.py:558-561 (alias), 1086-1095 (both set → error; range strictly (0, 90)).
- `min_chain_length_m` ownership: `edges.min_chain_length_m` config.py:449-453 (04 owns it); `stereonet.min_chain_length_m` config.py:553 (legacy prompt default); `hazard.min_chain_length_m` config.py:709-711 is legacy-only (`HAZARD_RANGES` recorded=False, config.py:1512-1513).
- `hazard.friction_sweep_deg` / `hazard.toppling_phi_deg`: config.py:712-716 fields, :720-725 "legacy keys: a default 06 refuses them when given", ranges config.py:1506-1511 (recorded=False).
- `point_density.area_mode`: config.py:682, `_MODE_SETS` :1225; legacy-only per README.md:633-635 (checked by s5_hazard.py:897, 1699-1707).
- short category names: `_MODE_LIST_SETS["stereonet.wedge_edge_categories"]` config.py:1241-1243 — six full names only.
- `allow_provisional_sets`: retired, config.py:819-827.

---

## 2. Complete key table of `dd806ff` (`config.py` dataclasses 69-745; checks 1210-1814)

Kind: **D** = scientific declaration (an operator statement about the data), **T** = tuning,
**W** = recorded waiver, **L** = legacy mode / legacy-only key, **A** = deprecated alias,
**R** = run control / record policy. Range = what the loader enforces (type checks config.py:1626-1811;
cross-field rules :855-1164). "Default" is the dataclass default. **Preset marks**: `[A]` = set in
`configs/default_example.json`, `[L]` = set in `configs/legacy_reproduction.json`; the union of the
two marked sets is the difference that IS the Legacy preset (§10).

### 2.1 `ingest` (config.py:69-108)

| key | type | default | range | meaning | kind |
|---|---|---|---|---|---|
| spacing_sample_size | int | 200000 | int | points sampled for the spacing estimate | T |
| sniff_lines | int | 50 | int | rows sniffed for delimiter/header | T |
| comment_prefixes | list[str] | ["#"] | strings | comment prefixes | T |
| chunk_rows | int | 2000000 | int | text read chunk | T |
| allow_prefix_matching | bool | false | — | opt-in: a role may claim a column that only STARTS with a synonym (lossy); under --yes a required role matched by prefix still stops | W (opt-in) |
| allow_legacy_resume | bool | false | — | resume a pre-A7 chain without `input_fingerprint`; recorded | W |
| allow_unverified_fingerprint | bool | false | — | resume when the input identity cannot be compared; recorded | W |
| allow_damaged_source_provenance | bool | false | — | consume a borrowed stage whose `resolved_run.json` is damaged; recorded | W |
| max_bad_rows / max_bad_fraction / max_consecutive_bad_rows | int / float / int | 100 / 1e-5 / 10 | — | the malformed-row gate (all three must hold or 01 stops `failed_quality_gate`) | T |

### 2.2 `orientation` (config.py:111-160)

| key | type | default | range / form | meaning | kind |
|---|---|---|---|---|---|
| candidate_crs | list of [name, [emin,emax], [nmin,nmax]] | MTM 8 / UTM 18N / generic UTM | `crs` tuple rule (config.py:1794-1804) | magnitude windows for the projected-CRS check | T |
| reject_geographic | bool | true | — | lat/lon input stops the run | T |
| **reference** `[A][L]` | null \| `{"reference_point": [x,y,z]}` \| `{"direction": [dx,dy,dz]}` \| `"legacy_up"` | null | exactly one key; 3 finite numbers; zero direction refused; `legacy_up` needs `allow_legacy_up` (config.py:1679-1698, 887-896) | the sign convention of pipeline-oriented normals: the scanner/viewpoint on the free side, or a direction; **null stops 03 whenever the pipeline decides signs** | **D** |
| allow_legacy_up `[L]` | bool | false | — | waiver for `"legacy_up"` (pre-O1 rule: keep a component iff mean n_z >= 0, no gate) | W/L |
| min_reference_margin | float | 0.10 | 0 < v < 1 (config.py:897-901) | \|mean alignment\| <= this fails the component (ambiguity) | T |
| allow_unverified_outward `[L]` | bool | false | — | lets 05 run (and 04 record) on an unverified outward orientation; alias `kinematics.allow_unverified_outward` | W |
| rotation | null \| `{"angle_deg": f, "pivot": [x,y,z] \| "centroid"}` | null | config.py:1699-1714 | config-driven 02 rotation (replaces the local-frame prompt; honoured under --yes) | D |

### 2.3 `facets` (config.py:163-316)

| key | type | default | range | meaning | kind |
|---|---|---|---|---|---|
| normal_radius_mult | float | 5.0 | number | PCA radius = mult × spacing (03 prompt proposes it) | T |
| **use_input_normals** `[A]` | bool | false | — | use the cloud's Nx/Ny/Nz; stops if absent | D |
| verify_input_normals | bool | true | any non-default value refused at run time | DEPRECATED (orientation check always runs) | A |
| input_normal_orientation | "preserve" \| "pipeline" | preserve | mode | preserve = keep supplied signs, gate on agreement; pipeline = re-orient (needs `orientation.reference`) | D |
| min_component_points_for_warning / min_component_sign_agreement | int / float | 1000 / 0.5 | — | QC warning thresholds | T |
| allow_input_sign_conflict | bool | false | — | continue across a sign seam (agreement <= 0.5); recorded | W |
| invalid_input_normal_policy | "fail" \| "replace_with_computed" | fail | mode | invalid supplied normals | D |
| input_pca_axial_tolerance_deg / replacement_min_votes / replacement_min_consensus / max_invalid_input_direction_fraction | float / int / float / float | 25.0 / 3 / 0.8 / 1e-3 | — | replacement and QA policy | T |
| multiscale_radii_mult | list[float] | [] | numbers | optional multi-scale radii | T |
| rg_angle_deg / rg_knn / rg_min_facet_points | float / int / int | 12.0 / 12 / 30 | — | region growing | T |
| growth_order `[L]` | "canonical" \| "legacy" | canonical | `legacy` needs `allow_legacy_growth_order` (config.py:876-886) | traversal order of region growing | L |
| allow_legacy_growth_order `[L]` | bool | false | — | waiver | W/L |
| max_neighbors | "auto" \| "fixed_radius" \| int | auto | int >= rg_knn+1 and <= max_neighbors_ceiling (config.py:855-875) | PCA support cap policy | T |
| support_memory_budget_mb / fixed_radius_max_support_guard / max_neighbors_ceiling | int | 2048 / 4096 / 4096 | — | memory policy of the PCA support | T |
| residual_mad_mult | float | 4.0 | — | plane-fit residual threshold | T |
| joint_set_min_facets | int | 5 | — | J5 validity minimum per set; 2× = the clustering minimum (10) | T |
| sliver_planarity_rel | float | 0.75 | — | sliver filter | T |
| flip_normals | bool | false | — | invert ALL normals after orientation (makes the orientation `unverified` → 05 needs `allow_unverified_outward`) | D |
| export_neighbour_diagnostics | bool | false | — | extra per-point diagnostics | R |
| max_undefined_pca_normal_fraction | float | 1e-3 | — | N11 QC gate | T |
| validity_cell_mult | float | 20.0 | — | diagnostic cell size | T |
| allow_legacy_normal_validity | bool | false | — | consume a pre-N11 `point_attrs.npz`; recorded | W |
| ~~joint_set_max_k~~, ~~joint_set_fixed_k~~ | — | — | deprecated aliases of `joint_sets.k_max` / `fixed_k` (config.py:57-61) | — | A |

### 2.4 `joint_sets` (config.py:319-396; rules L1-L22 config.py:1344-1437)

| key | type | default | range | meaning | kind |
|---|---|---|---|---|---|
| **adopt** `[A][L]` | null \| `"selected_valid"` \| `{"K": N}` \| `{"method": m, "K": N}` \| `{"method": m, "criterion": c}` | null | exactly those forms (config.py:1715-1751); N int >= 1; m ∈ methods (L18) and = downstream_source (L19); c ∈ criteria (L20); criterion form refused under k_mode fixed (L21) | the model adopted WITHOUT an operator decision (--yes) on an unresolved fit; the model the review starts from; `"selected_valid"` and `{"K": N}` name the Watson search | **D** |
| em_min_starts / em_max_starts / em_min_recoveries / em_final_window | int | 50 / 200 / 3 / 25 | each >= 1; max >= min (config.py:902-915) | Watson (and gmm) EM start rule | T |
| competitive_margin | float | 10.0 | >= 0 (config.py:916-921) | selected-K stability rule (R-1 P3) | T |
| em_mode `[L]` | "multi_start" \| "legacy_single_start" | multi_start | legacy needs `allow_legacy_single_start` (config.py:922-928); legacy only with methods ["watson"] (L3) and k_min 1 (L10) | the pre-U5 selection | L |
| allow_legacy_single_start `[L]` | bool | false | — | waiver | W/L |
| kappa_precision_deg | float | 0.5 | > 0, kappa_max in (0.07, 1e12] (config.py:929-945) | declared orientation precision (kappa ceiling; gmm covariance floor) | T |
| methods | list of "watson" \| "spherical_kmeans" \| "gmm" | ["watson"] | non-empty, no repeats (L1) | the methods fitted on the same frozen facet table | D |
| downstream_source | one of the three | "watson" | must be listed (L2) | whose adopted model gives the set ids 04-06 read | D |
| k_mode | "auto" \| "fixed" | auto | — | auto: K = k_min..min(k_max, m // joint_set_min_facets); fixed: fixed_k only | D |
| fixed_k | null \| int | null | >= 1 (L4); required under fixed (L5); refused under auto (L6) | the one K | D |
| k_min / k_max | int | 1 / 8 | >= 1 (L7, L8); k_min <= k_max (L9) | the K search range (k_max = the K ceiling) | T |
| kmeans_n_init_min / kmeans_n_init_max / kmeans_tol | int / int / float | 50 / 200 / 1e-6 | >= 1; max >= min; 0 < tol < 1 (L11-L14) | spherical K-means++ restarts and tolerance (also gmm's start) | T |
| criteria | list of "silhouette_axial" \| "elbow_kneedle" \| "calinski_harabasz_axial" \| "bootstrap_stability" | the first three | non-empty, no repeats (L15) | the K-criteria table; `bootstrap_stability` only when listed (slow) | T |
| stability_bootstraps | int | 10 | [5, 100] (L16) | bootstrap resamples | T |
| criteria_subsample | int | 5000 | >= 1000 (L17) | subsample for silhouette / CH above this many facets | T |
| bootstrap_restarts | int | 10 | [3, 200] (L22) | restarts per bootstrap refit | T |
| ~~em_restarts~~, ~~allow_provisional_sets~~, nested ~~kmeans~~ / ~~gmm~~ blocks | — | — | refused with their own lines (config.py:811-836) | — | — |

Exact forms of `adopt` (config.py:1312-1327 `adopt_parts`): `null` → nothing; `"selected_valid"` → the Watson selected valid K; `{"K": N}` → the Watson search fit at K = N; `{"method": m, "K": N}` → m's search fit at N (N must be a valid K of m's search, else 03 refuses `adopt_k_not_valid`); `{"method": m, "criterion": c}` → the K that criterion c suggests for m (none → `adopt_criterion_no_k`). Malformed value texts: config.py:1719-1722, 1730-1732, 1746-1751.

### 2.5 `edges` (config.py:399-482)

| key | type | default | range | meaning | kind |
|---|---|---|---|---|---|
| adjacency_tol_mult / adjacency_radius_mult | float | 2.5 / 1.5 | — | τ | T |
| min_internormal_angle_deg | float | 12.0 | — | reject near-parallel pairs | T |
| search_band_radius_mult / edge_band_mult / label_band_mult / annulus_inner_mult | float | 1.5 / 4.0 / 2.5 / 2.0 | — | bands | T |
| chain_max_angle_deg / chain_gap_tau_mult / chain_offset_tau_mult | float | 12.0 / 1.5 / 1.0 | — | chain merging | T |
| chain_split_on_sign / chain_split_min_len_mult | bool / float | true / 6.0 | — | legacy split rule / min run | L (first) / T |
| nms_enabled / nms_angle_deg / nms_dist_tau_mult / nms_overlap_frac | bool / float / float / float | true / 10.0 / 1.0 / 0.5 | — | duplicate suppression | T |
| legacy_normal_radius_m | null \| float | null | — | escape hatch for an old 03 without `normal_radius_m` | R |
| clip_percentiles | [lo, hi] | [1.0, 99.0] | pair2 | segment trimming | T |
| min_edge_length_mult / support_sample_mult | float | 4.0 / 1.0 | — | — | T |
| legacy_mode `[L]` | bool | false | needs `allow_legacy_edges` (config.py:970-979) | the published 04 | L |
| allow_legacy_edges `[L]` | bool | false | — | waiver | W/L |
| **min_chain_length_m** `[A][L]` | float | 0.4 | >= 0 (config.py:990-994) | THE one minimum chain length, owned by 04 (`passes_min_chain_length` flag) | D/T |
| contact_distance_spacings / trace_min_length_spacings / trace_min_elongation | float | 2.0 / 6.0 / 3.0 | > 0 / >= 0 / >= 1 (config.py:995-1000) | diagnostics only | T |
| boundary_knn / min_near_edge_points / chain_trim_fraction / label_probe_max | int / int / float / int | 8 / 3 / 0.02 / 200 | 2..64 / >= 1 / >= 0 / >= 1 (config.py:1001-1005) | typed literals | T |

### 2.6 `convexity` (config.py:485-509)

| key | type | default | range | meaning | kind |
|---|---|---|---|---|---|
| uncertain_sin_thr / min_pair_contacts | float / int | 0.15 / 3 | — | class thresholds | T |
| min_annulus_points | int | 3 | >= 1 (config.py:1008-1012) | validity domain of the side score | T |
| estimator | "validity_domain" \| "facet_centroid" | validity_domain | `facet_centroid` needs `allow_unaudited_estimator` (config.py:1013-1021) | B failed its gate | T / W |
| allow_unaudited_estimator | bool | false | — | waiver (research only) | W |

### 2.7 `sectors` (config.py:512-539)

| key | type | default | range | kind |
|---|---|---|---|---|
| mode | "auto" \| "manual" \| "off" | auto | mode | T |
| manual_breaks_m | list[float] | [] | numbers | T |
| max_drift_deg / min_sector_len_m / centreline_window_m / local_face_radius_m | float | 15 / 10 / 5 / 5 | — | T |
| use_local_face_for_tests | bool | true | `false` only with `kinematics.legacy_mode` (config.py:1022-1029) | L |
| min_local_face_points / min_sector_face_points / min_window_points / swing_min_windows / centreline_points_per_bin | int | 30 / 20 / 30 / 3 / 5 | >= 1 (config.py:1105-1110) | T |
| centreline_smoothing_passes | int | 2 | >= 0 | T |
| swing_min_dip_deg | float | 15.0 | [0, 90) | T |

### 2.8 `stereonet` (config.py:542-602)

| key | type | default | range | meaning | kind |
|---|---|---|---|---|---|
| density_kappa / density_grid / n_contours | float / int / int | 60 / 220 / 8 | — | contouring | T |
| length_weighted / exclude_duplicates | bool | true / true | — | — | T |
| min_chain_length_m `[L]` | float | 0.0 | default mode: 0 or = 04's value (else 05 stops) | legacy 05 prompt default | L |
| min_length_spacing_mult | float | 3.5 | — | legacy suggestion | L |
| display_friction_deg | null \| float | null | (0, 90); both keys set → error (config.py:1086-1095) | LEGACY ALIAS of `kinematics.friction_deg` | A |
| **exclude_sets** `[A][L]` | `[]` \| `[-1]` \| entries `{id, dip, dip_direction, tolerance_deg}` \| axial `{dip, dip_direction, tolerance_deg}` | [] | config.py:1040-1078 (bare ids only in legacy mode; dip [0,90], dip_direction [0,360), tolerance (0,90], id >= 0) | sets kept out of the kinematic tests; `[]` = no decision, `[-1]` = exclude nothing (recorded) | **D** |
| **wedge_edge_categories** `[A]` | list of the six names | all six | `_MODE_LIST_SETS`; the three `*-unresolved` refused in legacy mode (config.py:1034-1039) | which categories enter the all-edge wedge index (the ONLY selector; `population_scope` is the RECORD 05 writes from it, not a key) | D |
| face_override_dip_dipdir | null \| [dip, dipdir] | null | opt_pair | skips the 05 global-face prompt | D |
| toppling_strike_window_deg / planar_dipdir_window_deg / hinge_strike_window_deg | float | 30 / 30 / 30 | (0, 180] (config.py:1097-1101) | lateral windows | T |
| hinge_max_plunge_deg | float | 20.0 | [0, 90] | — | T |
| dpi / save_pdf / per_sector_figures / save_individual_panels | int / bool / bool / bool | 300 / true / true / true | — | figures | R |

### 2.9 `kinematics` (config.py:605-665)

| key | type | default | range | meaning | kind |
|---|---|---|---|---|---|
| legacy_mode `[L]` | bool | false | needs `allow_legacy_kinematics` (config.py:959-969) | the published 05 | L |
| allow_legacy_kinematics `[L]` | bool | false | — | waiver | W/L |
| face_side_margin_deg | float | 1.0 | [0, 90) | face-side ambiguity | T |
| face_parallel_candidate_deg | float | 20.0 | [0, 90) (config.py:1079-1083) | a set within this axial angle of the face is a CANDIDATE (neutral) | T |
| **friction_deg** `[A][L]` | null \| float | null (→ 30.0 = `DEFAULT_FRICTION_DEG`, config.py:49) | strictly (0, 90) | the friction angle of EVERY 05 kinematic test | **D** |
| slenderness_gap_floor_m / slenderness_min_facets | float / int | 0.05 / 3 | >= 0 / >= 2 | toppling proxy | T |
| back_analysis_alpha | float | 0.05 | (0, 1) | — | T |
| wedge_min_dihedral_deg / wedge_intersection_tolerance_deg | float | 20.0 / 10.0 | [0, 90] / (0, 90] | primary wedge population | T |
| local_face_fallback | "none" \| "global" | none | mode | — | T |
| vertical_ambiguity_margin_deg | float | 1.0 | [0, 90) | — | T |
| **declared_joint_families** `[A]` | list of `{"id": int>=0, "dip": [0,90], "dip_direction": [0,360), "tolerance_deg": (0,90]}` | [] | exactly the four keys (config.py:1271-1293 `family_entry_errors`); refused in legacy mode (:1145-1147) | candidates declared joint families (role j) | **D** |
| **face_surface_families** `[A]` | same entry form | [] | same | sets declared face surfaces (role f); may name a non-candidate | **D** |
| interactive_role_tolerance_deg | float | 10.0 | (0, 90) (config.py:1136-1139) | the tolerance written into an interactive j/f declaration | T |

### 2.10 `point_density` (config.py:668-683) and `hazard` (config.py:686-727) — every stage-06 threshold

| key | type | default | range (`HAZARD_RANGES`, config.py:1487-1514) | meaning | kind |
|---|---|---|---|---|---|
| point_density.enabled | bool | true | — | per-point fields on/off (false = no radius prompt) | T |
| point_density.radius_m | null \| float | null | (0, inf); 0 refused in default mode | the radius (null → proposed) | T |
| point_density.radius_mult_spacing | float | 30.0 | (0, inf) | proposal multiplier | T |
| point_density.kernel | "tophat" \| "gaussian" | tophat | mode | — | T |
| point_density.area_mode | "surface" \| "disc" | surface | mode; **legacy-only: a default 06 refuses it when given** | — | L |
| point_density.max_query_nodes | int | 120000 | [1, inf) | node cap | T |
| hazard.grid_cell_m | float | 2.0 | (0, inf) | cell size (m) | T |
| hazard.grid_modes | list of "face" \| "plan" | both | non-empty, no repeats | — | T |
| hazard.min_cell_points | int | 25 | [1, inf) | cell orientation trust | T |
| hazard.min_cell_resultant | float | 0.2 | (0, 1] | — | T |
| hazard.set_spacing_gap_floor_m | float | 0.05 | [0, inf); legacy keeps 0.05 | — | T |
| hazard.set_spacing_min_facets | int | 3 | [2, inf); legacy keeps 3 | — | T |
| hazard.min_chain_length_m | null \| float | null | [0, inf); **legacy-only** | — | L |
| hazard.friction_sweep_deg | list[float] | [25, 30, 35, 40] | (0, 90) each, non-empty; **legacy-only** | — | L |
| hazard.toppling_strike_window_deg | float | 30.0 | (0, 180]; **legacy-only** | — | L |
| hazard.toppling_phi_deg | float | 30.0 | (0, 90); **legacy-only** | — | L |
| hazard.dpi / hazard.save_pdf | int / bool | 300 / true | dpi >= 1 (checked, not recorded) | figures | R |
| hazard.legacy_mode `[L]` | bool | false | needs `allow_legacy_hazard` (config.py:980-989); needs a legacy 05 | the published 06 | L |
| hazard.allow_legacy_hazard `[L]` | bool | false | — | waiver | W/L |

### 2.11 Top level

| key | type | default | kind |
|---|---|---|---|
| random_seed | int | 42 | T |
| assume_yes | bool | false | R — set by `--yes`; also accepted from a config file (config.py:845-854); the adapter must never write it |

### 2.12 Every `allow_*` waiver, by exact name (all "recorded in the run card")

`ingest.allow_prefix_matching` (opt-in, not a waiver), `ingest.allow_legacy_resume`,
`ingest.allow_unverified_fingerprint`, `ingest.allow_damaged_source_provenance`,
`orientation.allow_legacy_up`, `orientation.allow_unverified_outward` (alias
`kinematics.allow_unverified_outward`), `facets.allow_input_sign_conflict`,
`facets.allow_legacy_growth_order`, `facets.allow_legacy_normal_validity`,
`joint_sets.allow_legacy_single_start`, `edges.allow_legacy_edges`,
`convexity.allow_unaudited_estimator`, `kinematics.allow_legacy_kinematics`,
`hazard.allow_legacy_hazard`.

### 2.13 The two example configs, side by side (this difference is the Legacy preset)

| key | default_example.json | legacy_reproduction.json |
|---|---|---|
| orientation.reference | `null` (fill in!) | `"legacy_up"` + `allow_legacy_up: true` + `allow_unverified_outward: true` |
| facets.use_input_normals | `false` | not set (README: add `true` for the published walls) |
| facets.growth_order | — | `"legacy"` + `allow_legacy_growth_order: true` |
| joint_sets.em_mode | — | `"legacy_single_start"` + `allow_legacy_single_start: true` |
| joint_sets.adopt | `null` | `"selected_valid"` |
| edges.legacy_mode | — | `true` + `allow_legacy_edges: true` |
| edges.min_chain_length_m | `0.4` | `0.4` |
| stereonet.min_chain_length_m | — | `0.4` |
| stereonet.wedge_edge_categories | all six | — (legacy has three; the six would be refused) |
| stereonet.exclude_sets | `[-1]` | `[-1]` |
| kinematics.legacy_mode | — | `true` + `allow_legacy_kinematics: true` |
| kinematics.friction_deg | `34.0` | `34.0` |
| kinematics.face_surface_families / declared_joint_families | `[]` / `[]` | — (refused in legacy mode when non-empty) |
| hazard.legacy_mode | — | `true` + `allow_legacy_hazard: true` |

Docs-vs-code notes: `configs/README.md:15` documents `adopt` with the R-1 forms only (the method
forms are missing there); `DECISION_J1` still says the criteria default is all four and
`stability_bootstraps` 20 (superseded by J-2 D1: three and 10, config.py:41, 393-394);
`README.md:75-76` "Requirements: numpy, scipy (laspy optional)" omits matplotlib, which is a hard
module-level import (s4_stereonet.py:38-41, s5_hazard.py:51-53).

---

## 3. Prompts — every console prompt per stage (verbatim), grammar, Enter default, `--yes`

Plumbing (run_manager.py:1610-1680): three helpers `ask_yes_no`, `ask_choice`, `ask_float`, each a
plain `builtins.input(prompt)`, `PROMPT_ATTEMPTS = 3`, then `SystemExit("3 unusable answers in a row
to the prompt '...'; stopping rather than guessing.")`. Every other prompt is a direct `input()`.
`grep` over the package for `sys.stdin`, `msvcrt`, `readline`, `tkinter`, `isatty`, `plt.show`:
**none**. `matplotlib.use("Agg")` is forced at import (s4_stereonet.py:38-40, s5_hazard.py:51-53;
03's PNGs go through s4 lazily). No `flush=True` anywhere: CPython's `input()` flushes the prompt even
when stdout is a pipe (measured), but progress lines between prompts stay in the block buffer unless
the process is started with `python -u`. Every stop is `raise SystemExit("<text>")` → text on stderr,
exit status 1; a few prompts parse with bare `float()` and give a traceback (also status 1) on
garbage. `--yes` = `cfg.assume_yes = True` (main.py:64-65), one bool consulted at every site.

### 3.1 Inventory

| stage | prompt text (as printed) | grammar | Enter | `--yes` | source |
|---|---|---|---|---|---|
| 01 | `\nAccept mapping? [y = accept / e = edit / q = quit] ` | y \| e \| q (ask_choice) | unusable | auto-accepts (`(--yes) mapping accepted.`), or STOPS: `--yes: required role(s) {bad} were matched by PREFIX only, not by an exact column name. Refusing to guess which columns hold the coordinates. Rename the columns, disable ingest.allow_prefix_matching, or drop --yes and confirm the mapping interactively.` / `--yes: required role(s) {missing} could not be resolved automatically[; ambiguous candidates: {amb}]. Rename the columns, or drop --yes and map them interactively.` | s0_ingest.py:621-622; 597-616 |
| 01 (after `e`) | `  index for {role}{hint} (enter=keep {cur}, '-'=none): ` per role | '' keep, '-' none, int 0..n-1 | keep | unreachable | s0:640-661 |
| 01 | `Use s = {median:.4f} m for all spacing-relative parameters? [enter = yes / type value in metres]: ` | '' or a float (0.1-10× median; out of band → confirmation) | measured median | skipped (median used); **no config key** | s0:894-952 |
| 01 (out of band) | `  Confirm this out-of-band spacing? [retype the value or YES = accept / enter = choose again]: ` | `YES` (uppercase) or the same number | not confirmed | unreachable | s0:916-918 |
| 02 | `Trust this CRS (grid north = +Y)? [y/n] ` (LAS with CRS) | y/yes/n/no | unusable | auto-trust | s1_orientation.py:172 |
| 02 | `Confirm the cloud is projected (grid north = +Y)? [y/n] ` (magnitude match) | y/n | unusable | auto-confirm | s1:191-192 |
| 02 (unresolved) | menu `[1] +Y IS north (I am sure)` / `[2] supply rotation: angle of true north measured clockwise from +Y` / `[3] stop`, then `choice: ` | 1 \| 2 \| 3 | unusable; 3 → `stopped: orientation unresolved (correct behavior).` | STOPS before the menu: `orientation unresolved and --yes set: stopping (by design).` (+ `02_orientation/_BLOCKED.json`); pre-answer `orientation.rotation` | s1:222-249 |
| 02 (choice 2) | `angle (deg, clockwise from +Y to north): ` | float (bare `float()`; garbage = traceback) | traceback | unreachable | s1:234 |
| 03 | `Use this radius? [enter = yes / type value in metres]: ` | '' or float (ask_float) | `facets.normal_radius_mult × s` | skipped | s2_facets.py:6046-6047 |
| 03 (cloud has Nx/Ny/Nz) | `     Which normals? [u / use_input / c / computed]: ` or, when the config GIVES `facets.use_input_normals`: `     Which normals? [u / use_input / c / computed \| enter = u (config facets.use_input_normals = true)]: ` | u \| use_input \| c \| computed | config value only when given, else unusable | config value | s2:6182-6209 |
| 03 | `  Invert ALL normals? Only say yes if a previous export showed inward-pointing normals. [y / n]: ` (+ ` \| enter = n (config facets.flip_normals = false)` when the config gives the key) | y/n | n when given, else unusable | `facets.flip_normals` (true → no prompt, `  flip_normals=True: ALL normals inverted (config).`) | s2:6569-6598 |
| **03 review** | `  [enter = accept \| k N = refit with N sets \| m i,j,... = merge listed sets \| u = undo]: ` (methods == ["watson"]) or `  [enter = accept \| k N = refit with N sets \| m i,j,... = merge listed sets \| u = undo \| <method> K = adopt that method's search fit at K \| accept = adopt the selected valid K]: ` | §3.2 | adopt the model shown | loop returns at once (s2:5312-5313): the automatic model, or `joint_sets.adopt`, or a refusal (§3.4) | s2:5229-5236, 5314 |
| **03 confirmation** | `  [s = save and continue \| b = back to the review \| q = quit]: ` | s \| b \| q (ask_choice, NO default) | unusable | never asked (s2:7025) | s2:5239, 7126 |
| 04 (old 03 only) | `  normal radius used by 03_facets, in metres (enter = stop): ` | float > 0; '' stops | stop | no prompt; `edges.legacy_normal_radius_m` or stop | s3_edges.py:107-118 |
| 05 | `  Adopt [1] {dip:.1f}/{dipdir:.1f}? [enter = yes \| 2 = PCA \| 3 = axial \| f = flip 180 deg \| 'dip,dipdir' = manual]: ` | '' \| 2 \| 3 \| f \| `dip,dipdir` (anything else → `float()` traceback) | [1] | auto-accepts [1]; pre-answer `stereonet.face_override_dip_dipdir` (removes it in both modes) | s4_stereonet.py:907-926 |
| **05 roles** (default mode) | `     Face-parallel candidate set {sid} ({dip:.1f}/{dipdir:.1f}, {a:.1f} deg from the face): role? [j = joint family / f = face surface / u = leave unresolved, Enter = u{ / x = exclude}]: ` — one per undecided candidate, in set-id order; ` / x = exclude` only when `stereonet.exclude_sets` is `[]` | j \| f \| u \| '' \| x; unusable → `     unusable answer {raw!r} for candidate set {sid}: the answers are j, f, u[, x] or Enter (= u)`; 3 → `05_stereonet: 3 unusable answers in a row to the role question for face-parallel candidate set {sid} (...). Nothing was written.` | u (role_unresolved) | never asked: with `[-1]` or entries an undeclared candidate stays `role_unresolved` + WARNING; with `[]` and an undecided candidate 05 STOPS (§3.4) | s4:1161-1182 |
| 05 (after j/f) | `     Justification for set {sid} as a {joint family \| face surface} (one line; Enter = none): ` | free text | null | unreachable | s4:1206 |
| 05 | `  Friction angle phi for all kinematic tests [enter = {phi:g} deg / type value]: ` | '' or a number in (0, 90) (invalid → SystemExit, no re-prompt) | `kinematics.friction_deg` (else the alias, else 30) | value used | s4:1296-1305 |
| 05 (legacy only) | `     Exclude which sets from the kinematic tests? [enter = {d} / 'none' / e.g. 0,2]: `; `  Use this minimum length? [enter = {x:.2f} m / 0 = keep all / type value]: `; `     Categories for the kinematic analysis? [enter = joint-joint \| 2 = + joint-face \| 3 = all]: ` | ints / float / 2 \| 3 | suggestion / suggestion / joint-joint | suggestion / suggestion / joint-joint | s4:1068, 1403, 1677 |
| 06 | `  Radius? [enter = {R:.2f} m / 0 = skip / value in m]: ` (both modes) | '' or float (0 = skip; garbage = traceback) | `point_density.radius_m` else `radius_mult_spacing × s` | value used; `point_density.enabled: false` removes the block | s5_hazard.py:2343 (default), 543 (legacy) |

Unique detection anchors (one per prompt): `Accept mapping?`, `  index for `, `Use s = `, `Confirm
this out-of-band spacing?`, `Trust this CRS`, `Confirm the cloud is projected`, `choice: `, `angle
(deg, clockwise`, `Use this radius?`, `Which normals?`, `Invert ALL normals?`, `[enter = accept | k
N`, `[s = save and continue`, `normal radius used by 03_facets`, `Adopt [1] `, `): role? [`,
`Justification for set `, `Exclude which sets`, `Friction angle phi`, `Use this minimum length?`,
`Categories for the kinematic analysis?`, `  Radius? [`. Prompts end in `: ` or `] ` with no newline,
so a driver must match partial lines.

### 3.2 Stage-03 review grammar (INTERFACE_J1.md §6.6.4 lines 3518-3574; code s2_facets.py:5262-5466)

Before the prompt the stage prints (interactive only, s2:7031-7050): the header line, the method
table `  joint-set models by method and K (a score compares within its method only; * = the K that
criterion suggests; (selected) = the method's selected valid K):` with one row per fitted K
`    {m} | K={K} | {score} | valid|INVALID | restarts stable|UNSTABLE|n/a | {criterion} {value:.4f}[*] ...`,
the per-method summary `    {m}: selected valid K {K|none}; suggested K: {criterion} {K|none}, ...`,
`  stereonet ({m}): <abs path>` and `  criteria plot ({m}): <abs path>` per method, the commands
line, and the set table (`  set dip/dipdir kappa n_facets area-proxy m2`). Answers are
`input(prompt).strip().lower()` (J1-97). Parse precedence (INTERFACE_J1 3548-3559):

| answer | effect |
|---|---|
| `<method> K` (e.g. `watson 3`, `spherical_kmeans 4`, `gmm 4`) | TERMINAL: adopt that listed method's search fit at K (a fitted, J5-valid K) and end the review; prints `  adopted at the review: the {method} search fit at K = {K}`; problems: `give one integer K after the method, e.g. '{m} {ex}'`, `method 'gmm' did not run in this 03_facets (joint_sets.methods [...])`, `K = {K} is not a valid K of {m} (valid K [...]; the rows marked valid in the table above)` |
| `accept` | TERMINAL: adopt the CURRENT method's (`downstream_source`) selected valid K; refused for spherical_kmeans (no automatic K) |
| Enter | TERMINAL: adopt the model SHOWN (start model, or the edited model); on an unresolved fit this is an operator decision |
| `k N` | refit the current method with N sets (1..n_facets); the refitted model becomes the model shown (undoable); criteria are not recomputed |
| `m i,j,...` | merge the listed CURRENT set ids (>= 2) into the lowest, renumber by descending facet count |
| `u` | undo the last refit/merge (`  undone.` / `  nothing to undo.`) |
| other | `unknown command` → `  unusable answer {ans!r}: {problem}. {tail}`; 3 in a row → `3 unusable answers in a row to the joint-set review prompt (last ...); stopping rather than guessing.` |

With a spherical_kmeans source and no model shown, only `<method> K` (and `u`) are usable (J1-79).
After every terminal answer (J-2 B1) the stage prints the confirmation block and asks
`s | b | q`: `s` saves (then facets.csv, joint_sets.csv, joint_set_membership.csv, point_attrs.npz,
labeled clouds, `_DONE.json`); `b` prints `  back to the joint-set review: nothing was saved; the
review continues from the model shown and the edits as they were before the choice` and re-enters
the loop with its state; `q` → `SystemExit("03_facets: quit at the joint-set adoption confirmation
(q): the adopted model was not saved and 03_facets is incomplete (no facets.csv, no _DONE.json).
Nothing was written except outward_orientation.json and the method searches under
03_facets/joint_sets/; rerun 03_facets to review again.")`. Nothing is written back into the config:
the adoption lives in `03_facets/_DONE.json` `stats.joint_sets.{adoption, adoption_details,
adoption_confirmation}` and manifest decisions `joint_sets_final / joint_sets_refit /
joint_sets_merge / joint_sets_operator_override`. A later `--yes` rerun still needs
`joint_sets.adopt`.

### 3.3 Stage-05 roles grammar (INTERFACE_R1.md §4.2.3-4.2.5 lines 1133-1204; DECISION_R1 79-88; code s4:1161-1211)

After the table `4.1d joint sets and their angle to the face` (`     set dip/dipdir kappa area m2
angle to face`, rows with `  <-- close to the face` for candidates, and the three-line note that such
a set "is usually the excavated surface"), one question per candidate that neither declared list
covers, **whatever `stereonet.exclude_sets` says**: `j` = joint family (role j), `f` = face surface
(role f), `u` or Enter = `role_unresolved`, `x` (only when `exclude_sets` is `[]`) = excluded +
unresolved. A `j`/`f` answer becomes a declaration entry `{"id": sid, "dip": round(dip, 2),
"dip_direction": round(dipdir, 2) % 360, "tolerance_deg": kinematics.interactive_role_tolerance_deg}`
(kinematics.py:761-768), validated like a config entry, confirmed on the console `     set {sid}:
joint family (interactive), recorded as a kinematics.declared_joint_families entry {dip:g}/{dd:g}
(tolerance {tol:g} deg)`, followed by the justification prompt. A `j` on a config-excluded set stops
the stage (kinematics.py:525-529). Records: manifest decision `excluded_sets` (s4:1241-1270; keys
`set_roles`, `interactive_roles`, `role_question {asked, not_asked_reason, options}`, `requested
{exclude_sets, entries, interactive_answer}`), `stats.declared_joint_families /
face_surface_families {source, entries, declared}` in `kinematic_summary.json`,
`kinematics_record.json` and `_DONE.json`. Nothing is written back to the config; the printed entry
line is what an operator pastes into the config for a later `--yes` run.

### 3.4 Fail-closed under `--yes` (SystemExit text, status 1, and the key that unblocks)

| stage | condition | message (start) | unblocked by |
|---|---|---|---|
| 01 | required role matched by prefix / unresolved | `--yes: required role(s) ...` (s0:600-614) | rename columns; no config key maps X/Y/Z |
| 01 (both modes) | malformed-row gate | `01_ingest: failed_quality_gate -- ...` (s0:856-867) | `ingest.max_bad_*` |
| 02 (both) | geographic coordinates | `Coordinates appear to be geographic (lat/lon)...` (s1:178-181) | reproject |
| 02 | CRS unverified | `orientation unresolved and --yes set: stopping (by design).` (s1:229) | `orientation.rotation` |
| 03 | computed normals, `orientation.reference` null (fail-fast at s2:6036) | `03_facets: orientation.reference is not set, but computed normals require(s) a sign convention. Set orientation.reference to {"reference_point": [x, y, z]} ..., {"direction": [dx, dy, dz]} ..., or "legacy_up" together with the waiver ...` (s2:694-702) | `orientation.reference` |
| 03 (both) | `use_input_normals` without Nx/Ny/Nz | `facets.use_input_normals is set, but the input file did not provide Nx, Ny and Nz...` (s2:6174-6180) | `facets.use_input_normals: false` |
| 03 | unresolved Watson fit, `adopt` null | `03_facets: the joint sets are unresolved -- joint_set_status {status!r} (selected valid K = {k}; valid K {valid}) -- and this run has no operator decision (--yes): no model would be adopted. Give joint_sets.adopt in the config: "selected_valid" ... or {"K": N} ...; or run 03_facets without --yes and decide at the joint-set review. Nothing was written except outward_orientation.json.` (s2:5618-5625; manifest `joint_sets_refusal` reason `no_operator_decision`) | `joint_sets.adopt` |
| 03 | spherical_kmeans / gmm source, `adopt` null | `03_facets: spherical_kmeans (joint_sets.downstream_source) has no automatic selected K ...` (s2:5650-5661) / `03_facets: the gmm joint sets ... are unresolved ...` (s2:5701-5711) | `joint_sets.adopt {"method": m, ...}` |
| 03 (both) | `adopt` names an invalid K / a dict adopt with no fit | `03_facets: joint_sets.adopt ... names K = N, which is not a valid K ...` (s2:5603-5608) / `... needs a fit at K = N, but this run has no model to adopt ...` (s2:5483-5497) | a valid K / `"selected_valid"` or null |
| 04/05/06 (both) | a 03 with no model and `adopt` null | `{stage}: 03_facets has no adopted joint-set model -- ... To proceed with set 0 = the axial summary of every facet, give joint_sets.adopt: "selected_valid" in this invocation's config ... Nothing was written.` (run_manager.py:1477-1485) | `joint_sets.adopt: "selected_valid"` |
| 04 (both) | stale / substituted 03 | s3_edges.py:198-251 (`... a stale or substituted 03_facets on the resume chain ...`) | `--redo 03_facets` |
| 05 | undecided candidate with `exclude_sets` `[]` | `05_stereonet: face-parallel candidate set(s) without a decision: set {sid} at {a:.1f} deg, ... Nothing is decided automatically. Decide in the config: stereonet.exclude_sets ([-1] = exclude nothing, the candidates stay role_unresolved; or entries naming each set to exclude), kinematics.face_surface_families or kinematics.declared_joint_families (entries {id, dip, dip_direction, tolerance_deg}). ... Nothing was written.` (s4:1145-1155; manifest `exclusion_refusal` lists every candidate with its angle) | `[-1]`, entries, or the two family lists |
| 05 (both) | unverified outward orientation (flipped normals, preserve without reference, waived sign conflict) | 05 stops before any file (config.py:144-153) | `orientation.allow_unverified_outward` |
| 05 (both) | friction invalid / both friction keys | s4:1282-1284, 1301-1305 | `kinematics.friction_deg` in (0, 90); drop the alias |
| 06 (both) | legacy-only key given to a default 06 | `hazard.<key> is a key of the legacy 06 only (hazard.legacy_mode) ... Remove the key, or set hazard.legacy_mode: true ...` (s5:1699-1707) | remove the key |
| resume | input fingerprint mismatch / missing / unverifiable | `--resume: the input file does not match the resumed run chain. ...` (run_manager.py:627-638) / `... has no 'input_fingerprint' key ...` (:607-614) / `... input identity cannot be verified ...` (:666-673) | none / `ingest.allow_legacy_resume` / `ingest.allow_unverified_fingerprint` |

### 3.5 Which routine prompts a config can pre-answer

Removed entirely in both modes: the 02 local-frame menu (`orientation.rotation`), the 05 global face
(`stereonet.face_override_dip_dipdir`), the 05 role question per declared set (the two family
lists), the 04 legacy-radius prompt (`edges.legacy_normal_radius_m`, never on a dd806ff 03), the 06
radius block (`point_density.enabled: false`). Given a default by the config but still ASKED
interactively: normals choice (`facets.use_input_normals` given), invert (`facets.flip_normals`
given; `true` removes it), friction (`kinematics.friction_deg`), 06 radius (`point_density.radius_m`).
No key at all: the 01 mapping (auto-resolved under `--yes` by exact header synonyms or the positional
fallback) and the 01 spacing override. **There is no "ask only the two decisions" mode**: `assume_yes`
is one bool, so an interactive run always shows mapping, spacing, CRS, radius, (normals), invert,
friction and 06 radius as well — each answerable with Enter / `y` / `n` (Enter takes the config value
or the computed proposal). That is the mechanical part a driver answers; the two decisions are the
rest.

---

## 4. Option A versus Option B, from the code

**Option A — the studio drives the pipeline's own prompts over piped stdin/stdout.** Supported by the
code as it is: (1) every prompt is `builtins.input()` (s0:621/640/896/916; s1:172/191/230/234;
s2:6046/6197/6578/5314/7126; s3:107; s4:913/1068/1175/1206/1296/1403/1677; s5:543/2343) — no TTY
test, no `msvcrt`, no readline module, no Tk, no `sys.stdin` reads; (2) matplotlib is Agg from process
start (main.py:20 imports s4/s5) and nothing calls `plt.show`; (3) `input()` flushes the prompt even
on a pipe (measured in rockslope: with stdout piped and no `-u`, nothing arrived for 2.2 s of
printing and everything arrived at the `input()` call; with `python -u` every line arrived at once)
→ **launch with `python -u -m geohazard_pipeline.main ...`** (or `PYTHONUNBUFFERED=1`) so progress
is live and the prompt is not the first thing seen; (4) every prompt text is a module constant or a
fixed f-string skeleton, unique in the package (§3.1 anchors), and the two decision prompts are pinned
by the J-1/J-2/R-1 suites (INTERFACE_J1.md:3236, INTERFACE_J2.md:3410); (5) the routine prompts can
be answered mechanically (§3.5); `--yes` must NOT be passed, because it also suppresses the review
and the confirmation (s2:5312-5313, 7025). Constraints the driver must respect: validate answers
before sending (3 unusable → SystemExit at every prompt); the confirmation has no Enter default; `q`
leaves 03 incomplete; refusal texts arrive on stderr with status 1; the review wait equals the fit
time (the K table, PNGs and CSVs exist only after `write_method_outputs`, s2:6996).

**Option B — two-phase with `--yes`.** Stage 03: under `--yes` with `adopt` null and an unresolved
fit, 03 **fails closed before any facet file and before `write_method_outputs`** (`designate_start`
s2:6988 precedes s2:6996), leaving only `outward_orientation.json` — no `joint_sets/<method>/`
evidence, no per-K assignments. With a set-id status (`resolved` / `boundary_limited`) it completes
automatically without consulting `adopt`. 03 has **one checkpoint** (`rm.done("03_facets")`,
s2:7664, the only `rm.done` in the stage); reuse is decided on `_DONE.json` presence alone
(main.py:81-98, run_manager.py:344-351); there is no `--from`, no sub-stage token, and no config
digest for 03 (README.md:566-583; DECISION_J2:235-236). The frozen-table digest (J-1) is recorded
only (s2:2580-2584, 4477, 6015) and re-checked only inside the running stage (s2:4254-4264). So a
later run can apply an adoption **only by `--resume <run> --redo 03_facets --yes` with
`joint_sets.adopt` set = recomputing normals, region growing and every fit**. Making B work would
need (a) a provisional checkpoint inside 03 after s2:6996 holding `facet_rows`, the per-point arrays,
the stage records and the fits, (b) a resume path in `s2_facets.run` that skips 6029-6996 when the
03 configuration and the table digest match, and (c) a CLI/config switch — a restructuring of the
sibling repo, which a LithoCloud session may not edit (CLAUDE.md rule 5). **B is out for stage 03.**
Stage 05 is different: roles CAN be applied on a resume without redoing 03/04 — `--resume <run>
--redo 05_stereonet --to 06_hazard --yes` reuses 01-04 and recomputes 05 and 06 (main.py:82;
run_pipeline.py:35-38 calls this "the fast loop for a new friction angle, face or role decision"),
and a `--yes` run with `stereonet.exclude_sets: []` leaves a machine-readable `exclusion_refusal`
record with every candidate, angle, threshold and target face (s4:996-1009) that a roles panel can
read before writing the two family lists. Both phases run in seconds on the fixtures.

**Recommendation: Option A**, one driver for both decisions (the 03 decision has no other route),
with the B-style `--redo 05_stereonet` loop kept as the documented fallback for roles if the stdin
driver proves fragile. Prerequisites on the shell side are listed in §11.

---

## 5. Evidence files for the panels

All written by `write_method_outputs` (s2_facets.py:4750-4826, called at :6996) **before** the review
prompt, on every fit-path run of the default em_mode (`--yes` too), never below the clustering
minimum (fewer than 2 × `facets.joint_set_min_facets` = 10 facets) and never in the legacy em_mode.
Folder `<run>/03_facets/joint_sets/<method>/`, eight files, `manifest.json` written last ("a manifest
marks a complete folder"). CSV cells: no quoting; `None` → empty, lists `;`-joined (s2:4398-4420).

| file | columns, in order | what the adoption panel reads |
|---|---|---|
| `centres.csv` (s2:2470-2471, 4766-4777) | `K, set_id, dip_deg, dipdir_deg, axis_x, axis_y, axis_z, weight, n_facets, total_area_m2, dispersion_stat, dispersion[, mean_axial_angle_deg (gmm)]` — one row per (fitted K, set) | the per-set rows at a chosen K: `set_id, dip_deg, dipdir_deg, n_facets, total_area_m2` (+ dispersion: kappa / mean axial angle / angular spread) |
| `assignments.csv` (s2:2472, 4778-4783) | watson: `K, facet_id, set_id, axial_angle_deg, posterior`; spherical_kmeans: `K, facet_id, set_id, axial_angle_deg`; gmm: `... posterior, entropy` | every facet's set per candidate K (for a map or a facet-count check) |
| `per_k.csv` (s2:2474-2475, 4784-4805) | `K, fitted, score, valid, component_counts, restart_verdict, stop_reason, starts_used, n_in_best_basin, n_basins, n_competing, unseen_basin_mass, objective[, log_likelihood, n_params, bic_n_eff, icl, weighted_entropy, n_non_converged, selected (gmm)]` | **the K-candidate table**: `valid` = the J5 VALID flag; `restart_verdict` (`stable` / `unstable` / '') = the STABLE flag; `score` (watson pseudo-BIC, lower is better; gmm BIC; empty for K-means) |
| `criteria.csv` (joint_set_criteria.py:32-33, 456-469) | `criterion, K, value, suggested_K, suggestion_rule, eligible, rule_statistic, n_facets_evaluated, replicates_ok, note` — one row per (criterion, K) | **selected-by-criterion flag** = `K == suggested_K` on that criterion's rows (`suggested_K` repeats on every row of the criterion; '' = none); `eligible` 1/0 |
| `manifest.json` (s2:2477-2479, 4732-4748) | `schema "j1-method-manifest-1", method, input_digest, n_facets, candidate_Ks, fitted_Ks, params, seeds, score {name, formula, sense, comparability}, criteria {... suggested_K {criterion: K\|null} ...}, candidates, files, columns, timings_s, rule` | the method's selected K is NOT in per_k.csv for watson/spherical_kmeans — read `criteria_plot_data.json` `selected_K` (below) |
| `stereonet_<method>.png` (s2:4476-4527) | one equal-area lower-hemisphere panel per fitted K, poles coloured by set, legend `set {sid}: {dip}/{dd} (n=...)` | the figure |
| `criteria_<method>.png` (s2:4686-4729) | 2 × 3 grid, one panel per listed criterion + the method's score; filled diamond = suggested, dashed line = selected (watson/gmm), shaded band = invalid (J5), open circle = unstable | the figure |
| `criteria_plot_data.json` (s2:4614-4683) | `schema "j2-criteria-plot-1", method, n_facets, criteria, candidate_Ks, fitted_Ks, x, selected_K, selected_rule, panels[{name, kind, title, x, series[{name, y, suggested_K, suggested_point, unstable_points}], selected_K, invalid_Ks, unstable_Ks}], sources, rule` | **the one compact file for a K-candidate panel**: selected / invalid / unstable / suggested per K, values equal to the two CSVs |
| `03_facets/joint_sets/comparison.csv` (s2:5048-5051; >= 2 methods) | `method_a, method_b, K, set_a, set_b, matched, axial_angle_deg, n_facets_both, area_m2_both, n_facets_a, n_facets_b, dip_a, dipdir_a, dip_b, dipdir_b, ari` | the method comparison table |

The confirmation printout (s2:5891-5915) is exactly: `  adoption confirmation -- the model to save:
method {method}, K = {K}, joint_set_status {status}`, `    set | dip/dipdir | n_facets | area-proxy
m2 | {kappa | mean axial angle deg | angular spread deg}`, then one row per set
`    {set_id} | {dip_deg:.1f}/{dipdir_deg:.1f} | {n_facets} | {total_area_m2:.1f} | {dispersion}`;
its rows come from `summarize_sets` = the `joint_sets.csv` fields `set_id, dip_deg, dipdir_deg,
kappa, n_facets, total_area_m2, kappa_censored` (s2:209-210, 1541-1565). Not written: `review.log`,
`adoption.json` (NOT FOUND). A `--yes` refusal (§4) leaves NONE of these files.

**Stage-05 candidate-set table** (s4:1024-1045, printed before the role question): rows from
`03_facets/joint_sets.csv` (`set_id, dip_deg, dipdir_deg, kappa, total_area_m2, kappa_censored`) plus
the axial angle of each set's mean plane to the adopted global face (`angle_between_planes`,
s4:981-984); candidate ⇔ angle < `kinematics.face_parallel_candidate_deg` (20). The same data are in
the `excluded_sets` decision (`angles`, `candidates [{set_id, angle_deg, dip, dipdir}]`,
`undecided_candidates`, `target_face`) and, on a `--yes` stop, in manifest `exclusion_refusal`.

---

## 6. Resume / contract behaviour (`main.py:60-107`, `run_manager.py`, README.md:408-600)

- **Contract versions** (int-only reads): `joint_set_contract_version` = 1, written by every 03
  (`JOINT_SET_CONTRACT_VERSION`, run_manager.py:1247; s2:7655), required by a default 04/05/06 in
  `load_joint_sets` (run_manager.py:1395-1402; a pre-R-1 03 is refused: `Rerun 03_facets (--redo
  03_facets)`); `edge_chain_contract_version` = 2 (chains.py:791; s3:1472), required by a default 05
  and 06; `kinematics_contract_version` = 2 (kinematics.py:43; s4:1899), required by a default 06 (plus
  05's `populations.wedge_all_edge.population_scope` record); `hazard_output_contract_version` = 1
  (s5:902), read only by the 06 reuse gate. The legacy chain carries no versions.
- **Reuse rule**: `--resume <run>` builds the chain (that run, then each `resume_from`, nearest
  first; a missing/unreadable manifest is fatal, run_manager.py:243-265); `check_input` compares the
  input's fingerprint (size + blake2b of head/tail 4 MB) with the chain's (run_manager.py:547-640).
  For every stage before `--redo`, the candidate is this run's own `<stage>/_DONE.json`, else the
  first chain run holding one (`peek_completed`, run_manager.py:344-351); **01-05 are reused on
  presence alone — nothing of the configuration, mode, version or upstream is compared** (README.md
  table :510-516, "THE GAP" :566-583, DECISION_R1:123-124, DECISION_J2:235-236). Nothing is copied:
  borrowed stages stay in the old folder; the card records `source_run` and `done_hash`.
- **The 06 gate** (`s5_hazard.default_06_reuse_refusal`, s5:1474-1591; the only entry of
  `REUSE_GATES`, main.py:57): terms in order — readable marker; mode; version int 1;
  `stats.resume_signature` over the 11 recorded `HAZARD_RANGES` keys (`hazard.grid_cell_m,
  min_cell_points, min_cell_resultant, grid_modes, set_spacing_gap_floor_m, set_spacing_min_facets,
  point_density.enabled, radius_m, radius_mult_spacing, kernel, max_query_nodes`); the 04 and 05 the
  chain resolves (their `done_hash` and versions); the adopted radius. Any failure prints `[06_hazard]
  NOTICE: NOT reusing <dir>: <reason> -- the stage is redone`, records the decision `stage_not_reused`
  and recomputes 06 (observed: `hazard.grid_cell_m` 2.0 → 3.0 redid 06 with 01-05 reused). So **06 is
  recomputed automatically after any change of a 06 key or of 04/05 markers; nothing upstream ever
  is.**
- **`--to` / `--redo` / `--resume`**: the loop visits `STAGES[:index(--to)+1]`; `--redo X`
  recomputes X and every later stage up to `--to` (main.py:78-82); `--to` before an existing stage
  simply stops earlier (the card still lists later stages `resolved_at_refresh`); `--redo` without
  `--resume` is a no-op. **There is no `--from`.** A stale-03 consumption check runs only when a
  default 04 runs (s3:159-258; done_hash + output fingerprints, not config keys).
- **Records**: `manifest.json` (run_manager.py:278-294 + writers: `resume_from`, `resume_chain`,
  `code {commit, dirty, dirty_hash}`, `stages`, `decisions`, `input_file`, `input_fingerprint`,
  `redo_from`, waivers, `joint_sets_refusal`, `joint_set_adoption`, `exclusion_refusal`, `outward_orientation`);
  `resolved_run.json` (`status in_progress | completed | stopped_at_<stage>`, `stages_requested`,
  `wall_s`, `config_hash`, `stages.<st>.{source_run, done_hash, resolution}`, waivers, decisions;
  run_manager.py:896-975); `config_used.json` = the full resolved config, written once at start
  (main.py:68) and never rewritten; `<stage>/_DONE.json` = `{stage, finished, elapsed_s, stats,
  output_fingerprints[, resources]}` (run_manager.py:374-450); the peak-memory record is the top-level
  `resources` of `06_hazard/_DONE.json` only (`watch_resources` is called by 06 alone, s5:1666;
  psutil polling thread, run_manager.py:179-229; without psutil `method: "unavailable"`, zeros).
- **What our redo action must change**: (1) always pass `--redo <first stage whose setting
  changed>` and let the operator choose it, with the stage list ordered; (2) before launching, diff
  the new config against the chain's `config_used.json` and WARN for every changed key that belongs to
  a stage before the redo point (it would be silently ignored); (3) carry `joint_sets.adopt` (for a
  no-model 03) and the role declarations in the redo invocation's own config, because waivers and
  `adopt` are read from THIS run's `config_used.json` (run_manager.py:642-665); (4) pass a unique
  `--tag` (same-second collisions, `exist_ok=False`); (5) surface the `NOTICE: NOT reusing` line and
  the `stage_not_reused` decision; (6) register from the new run folder only and say in the log which
  stages were borrowed (the card's `stages.<st>.source_run`); (7) re-read `input_file` from the
  manifest as today, and expect the fingerprint SystemExit on a moved/edited cloud.

---

## 7. Outputs — the tree of a real run folder

Fixture runs were made at `dd806ff` into the scratch folder
`C:\Users\AT35300\AppData\Local\Temp\claude\29030371835aa481\2312bf61-6a5d-4fdf-b27e-a46a55cb43ad\scratchpad\gh\`
(the repo's own `runs/2026-10-20_12-04-12_V2` is a dead card from R-1 time: `status in_progress`,
no stage folder, code `0d9936b` dirty — not representative). Run (A): `tests/data/multi_facet.txt`
(12,075 points, 7 facets → the K1 path, no joint-set model), config `{"orientation": {"reference":
"legacy_up", "allow_legacy_up": true}, "joint_sets": {"adopt": "selected_valid"}, "stereonet":
{"exclude_sets": [-1]}}` (the suites' `MF_DEF` chain, tests/test_u6_q1_faces.py:165-169), command
`python -m geohazard_pipeline.main tests\data\multi_facet.txt --config ... --runs-dir ... --to
06_hazard --yes --tag mf` from the repo root in Anaconda base: exit 0, 48 s, 110 files, 28.7 MB.
Tree (bytes):

```
<runs-dir>/2026-11-06_20-52-25_mf/
  config_used.json 6946 | manifest.json 342067 | resolved_run.json 89076
  01_ingest/      _DONE.json 3754 | columns.json 794 | extras.npz 74162 | points_xyz.npy 289928 | spacing.json 658
  02_orientation/ _DONE.json 1769 | orientation.json 289            (points_xyz.npy only when rotated)
  03_facets/      _DONE.json 42166 | facets.csv 2331 | joint_sets.csv 101 | joint_set_membership.csv 140
                  outward_orientation.json 959 | point_attrs.npz 349556 | labeled_cloud.las 1234575 | labeled_cloud.txt 1325055
                  (no joint_sets/ folder: below the clustering minimum)
  04_edges/       _DONE.json 60679 | edges.csv 2795 | chains.csv 1782 | merge_candidates.csv 91 | degenerate_contacts.csv 0
                  point_attrs.npz 10941 | labeled_cloud.las 1670619 | labeled_cloud.txt 1570319
  05_stereonet/   _DONE.json 115563 | kinematic_summary.json 93752 | kinematics_record.json 36835 | face_orientation.json 1502
                  wedge_chains.csv 2016 | facet_kinematics.csv 2716 | lineations.csv 1052 | edges_wedge_feasible.csv 819
                  sectors.csv 180 | centreline.csv 344 | stereonet_panels.png 603747 (+pdf) | stereonet_planes.png 238795 (+pdf)
                  panel_A_convex.png 172773 | panel_B_concave.png 168119 | panel_E_uncertain.png 162589 (+pdf each)
                  edges_wedge_feasible.{txt,las} | edges_feasible_convex.{txt,las} | edges_feasible_concave.txt
                  point_attrs.npz 4963 | labeled_cloud.las 2155347 | labeled_cloud.txt 1882626
  06_hazard/      _DONE.json 68774 (top-level "resources" = peak memory) | LAYER_GUIDE.txt 13363
                  grid_cells_face.csv 13212 | grid_cells_plan.csv 8294 | nodes.csv 229100 | edge_lengths.csv 446 | set_spacing.csv 45
                  edge_length_distribution.png 219590 (+pdf) | 44 maps map_{face,plan}_<field>.{png,pdf}
                  point_attrs.npz 615393 | labeled_cloud.las 6562359 | labeled_cloud.txt 4262354
```

The 11 fields of the 06 maps and grid columns: `wedge_frac, wedge_frac_all_edge, toppling_frac,
planar_frac, convex_density, concave_density, p21_intensity, wedge_cvx_dens, wedge_cvx_dens_all_edge,
block_proxy_m, mean_edge_len_m` (with `_status / _support_* / _coverage / _num / _den` companions in
the CSVs). Run (B), the four-family synthetic cloud (40,537 points, 32 patches on a 7 m grid, built
by `tests.test_k2_model_selection.build(FAM4)`; §12): the same layout plus
`03_facets/joint_sets/watson/` {`assignments.csv` 6447, `centres.csv` 3565, `criteria.csv` 1778,
`criteria_plot_data.json` 7986, `criteria_watson.png` 388638, `manifest.json` 443637, `per_k.csv`
771, `stereonet_watson.png` 501920}; with all three methods also `spherical_kmeans/`, `gmm/` (eight
files each; the gmm manifest 795733 B) and `joint_sets/comparison.csv` 8389. Peak-memory record in
base: `{peak_rss_mb 530.6, peak_private_mb 526.7, start_rss_mb 300.1, elapsed_s 27.5, n_samples
108, interval_s 0.25, method "psutil polling thread ..."}`.

**Records to register (proposed keys; type vocabulary = `app/lithocloud/core/manifest.py`)**

| key | files | type |
|---|---|---|
| `run_card` | `resolved_run.json` | report (the anchor for `redo_stage`) |
| `run_manifest` | `manifest.json` | report |
| `config_used` | `config_used.json` (the generated/resolved config = the record Mohammad reads) | report |
| `stage_reports` | the six `<stage>/_DONE.json` | report (06's carries `resources`) |
| `ingest` | `01_ingest/columns.json`, `spacing.json` | report |
| `orientation` | `02_orientation/orientation.json`, `03_facets/outward_orientation.json` | report |
| `facets` | `03_facets/facets.csv` | table |
| `joint_sets` | `03_facets/joint_sets.csv`, `joint_set_membership.csv` | table |
| `joint_sets_<method>` (indexed by method name, or one key with the three folders) | `03_facets/joint_sets/<method>/{centres,assignments,per_k,criteria}.csv` + `manifest.json` + `criteria_plot_data.json` | table / report |
| `joint_set_figures` | `03_facets/joint_sets/<method>/stereonet_<method>.png`, `criteria_<method>.png` | figure |
| `joint_sets_comparison` | `03_facets/joint_sets/comparison.csv` | table |
| `edges` | `04_edges/edges.csv`, `chains.csv`, `merge_candidates.csv`, `degenerate_contacts.csv` | table |
| `kinematics` | `05_stereonet/kinematic_summary.json`, `kinematics_record.json`, `face_orientation.json` | report |
| `kinematic_tables` | `05_stereonet/wedge_chains.csv`, `facet_kinematics.csv`, `lineations.csv`, `edges_wedge_feasible.csv`, `sectors.csv`, `centreline.csv` | table |
| `stereonet_figures` | `05_stereonet/*.png` (and `.pdf`) | figure |
| `hazard_tables` | `06_hazard/grid_cells_face.csv`, `grid_cells_plan.csv`, `nodes.csv`, `edge_lengths.csv`, `set_spacing.csv` | table |
| `hazard_maps` | `06_hazard/map_*.png` (and `.pdf`), `edge_length_distribution.png` | map / figure |
| `layer_guide` | `06_hazard/LAYER_GUIDE.txt` | report |
| `labeled_clouds` (optional, large: ~2 KB per point per full run) | `0[3-6]_*/labeled_cloud.las` | pointcloud |

---

## 8. Environment

- **Imports** (module level, dd806ff): `numpy` (hard), `scipy` (hard: `spatial.cKDTree`, `sparse`,
  `csgraph`, `special.hyp1f1/dawsn`, `optimize.brentq`, `stats`), `matplotlib` (hard, Agg;
  s4:38-41, s5:51-53). Optional/guarded: `laspy` (`try/except` at s0_ingest.py:39-43 and
  export.py:22-26; needed to READ .las/.laz and to WRITE the `labeled_cloud.las` / `edges_*.las`
  files; without it "laspy not installed: LAS export skipped, ASCII file written"), `psutil` (lazy,
  run_manager.py:191-197; without it the 06 memory record is `"unavailable"`), the `git` binary (the
  code record, never fatal). **scikit-learn is NOT imported** by the package ("a test oracle only",
  DECISION_J1:53, DECISION_J2:66); K-means and the GMM are plain numpy. No requirements/pyproject/
  environment file exists in the repo (`git ls-tree -r dd806ff`: NOT FOUND); README.md:75-76 lists
  "numpy, scipy (laspy optional)" and omits matplotlib.
- **Anaconda base** (`C:\ProgramData\anaconda3\python.exe`, Python 3.13.9): numpy 2.3.5, scipy
  1.16.3, matplotlib 3.10.6, laspy 2.7.0, psutil 7.0.0 — the audited environment (HOW_TO_RUN.md:106-108).
- **rockslope** (`C:\Users\AT35300\.conda\envs\rockslope\python.exe`, Python 3.11.16): numpy 2.4.6,
  scipy 1.17.1, matplotlib 3.11.1, laspy 2.7.0, scikit-learn 1.9.0; **psutil MISSING**.
  `import geohazard_pipeline.main` succeeds with the repo on `sys.path`; the full multi_facet chain
  ran to 06 under rockslope (exit 0, 38 s, same facet/edge/chain counts as base: 7 facets, 8 edges,
  2 chains) with the memory record empty.
- **Answer**: rockslope runs the pipeline **as-is**; the only gap is `psutil` (adding it to
  `environment.yml` needs Mohammad's OK, CLAUDE.md rule 7). Two caveats: (i) the rockslope versions
  differ from the audited base, so byte-identity with the audit baseline is not established (the
  01/02 `done_hash` values differ between the two envs, but markers embed versions and timestamps,
  so that alone proves nothing about the data bytes); (ii) the BLAS crash rule applies — the
  interpreter must run from an activated env, never by path.
- **How `{python}` is resolved**: `render_argv` substitutes the token `{python}` with the `python`
  argument (manifest.py:621-659, `FIXED_PLACEHOLDERS` :68), and the job runner passes
  `self.python = sys.executable` (job_runner.py:264, "the rockslope env (decision D2)"). So every
  engine, geohazard included, runs under rockslope; the current adapter then imports the pipeline
  in-process (adapter.py:335-342). For Option A the adapter must instead spawn
  `[sys.executable, "-u", "-m", "geohazard_pipeline.main", ...]` with `cwd = ../geohazard-pipeline`
  and pipes — still the rockslope interpreter, which the studio already activated; nothing else is
  needed. Launching `C:\ProgramData\anaconda3\python.exe` instead (to reproduce the audited env and
  get the memory record without adding psutil) is possible — the fixture runs above used base
  through `activate.bat`; whether base's `python.exe` by path avoids the BLAS crash seen with
  rockslope is untested — but it would make the interpreter a per-engine setting the shell does not
  have today (§11, item 6). Recommendation: stay on rockslope, add psutil.
- **Memory**: the pipeline holds the whole cloud in RAM in 03 (`np.load(...).astype(float64)`,
  s2:6038) and writes four full labelled clouds (03-06, .txt and .las). The docs' own numbers
  (HOW_TO_RUN.md:435-440): the audited stage 05 exceeded 40.2 GB on the full AL wall (9.6 M points),
  stage 04 needed 26.6 GB on REF (11.7 M points), the machine's commit limit reads 28.2 GB; the
  advice is `--to 04_edges`, then resume to 06. The docs make no statement about 200 M points; by
  their own proportionality a 200 M cloud is ~20× those walls — far beyond the LithoCloud machine's
  16 GB — so wall-size clouds need decimation/tiling upstream (a studio guard, §11 item 8).

---

## 9. Proposed form (Amendment A2 style)

Inputs are slots, not params: **input cloud** = the `cloud` pointcloud slot with the A1 `Browse...`
button (the `in_file` text field goes away); **workspace** = the studio run folder (`--runs-dir`), not
a field. Both actions (`run`, `redo_stage`) share the parameter file; `redo_stage` adds `redo` first.
Values are the engine's own defaults unless marked *preset*, where the Audited preset
(`configs/default_example.json`) supplies them. The adoption and roles decisions are panels (§11),
not fields. `choice_labels` (pending ricp 0.5.0 shell change) is used wherever a label is friendlier
than the token.

### 9.1 Frequently used (untitled section)

| key | config key | widget | default | visible_when / notes |
|---|---|---|---|---|
| `preset` | — (selects the preset file, §10) | choice `audited` / `legacy_aug2026`, labels "Audited (default)" / "Legacy reproduction (Aug 2026)" | `audited` | selecting legacy shows the one-line warning "reproduces the August 2026 results; not for new analyses" |
| `from_stage` (redo only) | `--redo` | choice of the six stages | `05_stereonet` | redo action only |
| `to_stage` | `--to` | choice of the six stages, labels with the hint "04_edges = stop here for a wall, resume to 06 later" | `06_hazard` | — |
| `reference_mode` | `orientation.reference` form | choice `reference_point` / `direction` / `legacy_up` | `reference_point` | `legacy_up` only when `preset = legacy_aug2026` |
| `reference_xyz` | `orientation.reference.{reference_point \| direction}` | **new `xyz_point`**: three numbers (global UTM) + Browse (reads the first XYZ triple of a small text file) + the sanity check (§9.3) | empty = refuse to run ("fill the reference point") | `reference_mode in [reference_point, direction]` |
| `use_input_normals` | `facets.use_input_normals` | bool, label "Use the cloud's own normals (Nx, Ny, Nz) — signs are verified" | `false` *preset* | help: stops if the cloud has none; with them, `input_normal_orientation` (Advanced) gates on sign agreement |
| `method_watson` / `method_spherical_kmeans` / `method_gmm` | `joint_sets.methods` (the ticked names, in `JOINT_SET_METHODS` order) | three bools | true / false / false | at least one; gmm help: "fits every K twice; 1-4 h estimated on a wall (not measured)" |
| `k_mode` | `joint_sets.k_mode` | choice `auto` / `fixed`, labels "Search K = k_min..k_max" / "Fixed K" | `auto` | — |
| `fixed_k` | `joint_sets.fixed_k` | int, min 1 | 3 (sent only under fixed; omitted under auto) | `k_mode in [fixed]` |
| `crit_silhouette` / `crit_elbow` / `crit_ch` / `crit_bootstrap` | `joint_sets.criteria` (ticked names) | four bools; the fourth labelled "Bootstrap stability — slow, doubles stage 03" | true / true / true / false | at least one |
| `min_chain_length_m` | `edges.min_chain_length_m` | float, min 0 | 0.4 *preset* (engine 0.4) | — |
| `cat_jj` / `cat_jf` / `cat_ff` / `cat_ju` / `cat_fu` / `cat_uu` | `stereonet.wedge_edge_categories` (full names) | six bools | all true *preset* | the three `*-unresolved` boxes `preset in [audited]` (legacy refuses them) |
| `exclude_sets` | `stereonet.exclude_sets` | **new `record_list`** rows `{id, dip, dip_direction, tolerance_deg}` | `[]` → sent as `[-1]` (exclude nothing) *preset*; non-empty → the entries | open decision 3 on `[]` vs `[-1]` |
| `friction_deg` | `kinematics.friction_deg` | float, (0, 90) | 34.0 *preset* (engine 30.0) | open decision 7 |

### 9.2 Advanced (collapsed)

| key | config key | widget | default | visible_when / notes |
|---|---|---|---|---|
| `normal_radius_mult` | `facets.normal_radius_mult` | float | 5.0 | — |
| `max_neighbors` | `facets.max_neighbors` | str (`auto` / `fixed_radius` / int) | `auto` | — |
| `multiscale_radii_mult` | `facets.multiscale_radii_mult` | str (comma list) | "" | — |
| `residual_mad_mult`, `rg_angle_deg`, `rg_knn`, `rg_min_facet_points`, `sliver_planarity_rel`, `joint_set_min_facets`, `max_undefined_pca_normal_fraction` | `facets.*` | float / float / int / int / float / int / float | engine defaults | — |
| `input_normal_orientation` | `facets.input_normal_orientation` | choice `preserve` / `pipeline` | `preserve` | `use_input_normals in [true]` |
| `invalid_input_normal_policy` | `facets.invalid_input_normal_policy` | choice | `fail` | `use_input_normals in [true]` |
| `flip_normals` | `facets.flip_normals` | bool | false | help: makes the orientation unverified → 05 needs the waiver below |
| `rotation_angle_deg` | `orientation.rotation` (`{"angle_deg": v, "pivot": "centroid"}`) | str (empty = none) | "" | pre-answers the 02 local-frame menu |
| `min_reference_margin` | `orientation.min_reference_margin` | float (0, 1) | 0.10 | — |
| `downstream_source` | `joint_sets.downstream_source` | choice of the three | `watson` | must be a ticked method (adapter check) |
| `k_min`, `k_max` | `joint_sets.k_min`, `k_max` | int, int | 1, 8 | `k_mode in [auto]` (k_max = the K ceiling) |
| `competitive_margin` | `joint_sets.competitive_margin` | float >= 0 | 10.0 | — |
| `stability_bootstraps`, `bootstrap_restarts` | `joint_sets.*` | int [5,100], int [3,200] | 10, 10 | `crit_bootstrap in [true]` |
| `criteria_subsample` | `joint_sets.criteria_subsample` | int >= 1000 | 5000 | — |
| `kmeans_n_init_min`, `kmeans_n_init_max`, `kmeans_tol` | `joint_sets.*` | int, int, float | 50, 200, 1e-6 | `method_spherical_kmeans` or `method_gmm` true (chained visibility needs one controller: use a derived bool or show always) |
| `em_min_starts`, `em_max_starts`, `em_min_recoveries`, `em_final_window`, `kappa_precision_deg` | `joint_sets.*` | ints, float | 50, 200, 3, 25, 0.5 | — |
| `adopt` | `joint_sets.adopt` | str (JSON or `selected_valid`; empty = null) | "" | `batch_yes in [true]`; help: required for a `--yes` run on an unresolved fit |
| `declared_joint_families`, `face_surface_families` | `kinematics.*` | **`record_list`** rows `{id, dip, dip_direction, tolerance_deg}` | `[]` | `batch_yes in [true]` (an interactive run answers the roles panel instead) |
| `interactive_role_tolerance_deg` | `kinematics.interactive_role_tolerance_deg` | float (0, 90) | 10.0 | — |
| `face_parallel_candidate_deg` | `kinematics.face_parallel_candidate_deg` | float [0, 90) | 20.0 | — |
| `face_override` | `stereonet.face_override_dip_dipdir` | str "dip,dipdir" (empty = ask) | "" | — |
| `planar_dipdir_window_deg`, `toppling_strike_window_deg`, `hinge_strike_window_deg`, `hinge_max_plunge_deg` | `stereonet.*` | floats | 30, 30, 30, 20 | lateral limits |
| `face_side_margin_deg` | `kinematics.face_side_margin_deg` | float | 1.0 | face margin |
| `wedge_min_dihedral_deg`, `wedge_intersection_tolerance_deg` | `kinematics.*` | floats | 20, 10 | dihedral / intersection tolerance |
| `vertical_ambiguity_margin_deg`, `local_face_fallback` | `kinematics.*` | float, choice | 1.0, `none` | — |
| (no key) `population_scope` | — | read-only note | — | it is the RECORD 05 writes from the six category boxes (`populations.wedge_all_edge.population_scope`), not a setting |
| `sectors_mode`, `sectors_max_drift_deg`, `local_face_radius_m` | `sectors.*` | choice, float, float | auto, 15, 5 | — |
| `edges_adjacency_tol_mult`, `edges_min_internormal_angle_deg`, `edges_min_edge_length_mult`, `nms_enabled` | `edges.*` | floats, bool | 2.5, 12, 4, true | — |
| `grid_cell_m`, `grid_modes`, `min_cell_points`, `min_cell_resultant`, `set_spacing_gap_floor_m`, `set_spacing_min_facets` | `hazard.*` | float, two bools (face/plan), int, float, float, int | 2.0, both, 25, 0.2, 0.05, 3 | stage-06 grid |
| `point_density_enabled`, `point_density_radius_m`, `radius_mult_spacing`, `kernel`, `max_query_nodes` | `point_density.*` | bool, str (empty = propose), float, choice, int | true, "", 30, tophat, 120000 | density |
| `stereonet_dpi`, `hazard_dpi`, `save_pdf` | `stereonet.dpi`, `hazard.dpi`, `*.save_pdf` | int, int, bool | 300, 300, true | — |
| `random_seed` | `random_seed` | int | 42 | — |
| **waivers**, each off, each with a plain-language warning in its help: `allow_unverified_outward` ("05 will classify nothing as convex/concave"), `allow_input_sign_conflict`, `allow_prefix_matching`, `allow_legacy_resume`, `allow_unverified_fingerprint`, `allow_damaged_source_provenance`, `allow_legacy_normal_validity`, `allow_unaudited_estimator` | the `allow_*` keys | bools | false | — |
| **legacy modes** (reproduction-only, read-only in the form): `facets.growth_order`, `joint_sets.em_mode`, `edges.legacy_mode`, `kinematics.legacy_mode`, `hazard.legacy_mode`, `orientation.reference: legacy_up`, their five waivers, `stereonet.min_chain_length_m`, `hazard.friction_sweep_deg`, `hazard.toppling_phi_deg`, `hazard.toppling_strike_window_deg`, `hazard.min_chain_length_m`, `point_density.area_mode`, `stereonet.display_friction_deg` | — | shown as the preset's values, labelled "reproduction-only" | from `legacy_reproduction.json` | `preset in [legacy_aug2026]` only; never sent under the Audited preset |
| `batch_yes` | `--yes` | bool | false | help: "No questions. Requires `adopt` and the two family lists; stops where a decision is required (unverified north, unresolved joint sets without `adopt`, undecided candidate with an empty exclusion list)" |

### 9.3 Reference-point sanity check (UI level)

Before Run: read the LAS/LAZ header bounds (`laspy.open(path).header.mins/maxs`; for a text cloud
sample the first N rows) and warn — not refuse — when the typed point lies farther than 10× the
cloud's extent (max of the three ranges) from the bounding box, with the message the pipeline's own
docs give for the classic mistake: "[0, 0, 0] is right for a cloud in its scanner frame and wrong for
a UTM cloud, where it acts like a direction pointing south and silently flips every north-facing
patch inward" (configs/README.md:13). Also warn when `reference_mode = direction` and the vector is
near zero, and when the point lies inside the box (a scanner position is on the free side).

---

## 10. Presets

Two presets, from Mohammad's own example files: **"Audited (default)"** = `configs/default_example.json`
(with `orientation.reference` left to the form) and **"Legacy reproduction (Aug 2026)"** =
`configs/legacy_reproduction.json`, labelled "reproduces the August 2026 results; not for new
analyses", with that one-line warning shown on selection. Both run into the same studio workspace;
the run tag = the preset name (`--tag audited` / `--tag legacy_aug2026` plus a uniqueness suffix).
The Legacy preset must NOT send the six categories, the two family lists or `use_input_normals: true`
unless the operator sets them (§2.13).

What the **shell** must gain: a per-action `presets.json` next to the params file (`{name: {label,
warning, values}}`), a preset selector in the engine panel that applies a preset's values with
`set_values` (hidden values preserved), and the preset name in the run manifest and provenance. What
the **plug** supplies: the two preset files transcribed from the pipeline's examples (verbatim
values, with their source commit), the adapter that builds the JSON from the form, writes it into the
run folder as `config_overrides.json` (the record), shows it read-only, and offers Export (copy the
JSON out) / Import (load a JSON into the form through `set_values`, refusing unknown keys with the
loader's own wording). Mohammad never edits JSON by hand.

---

## 11. Shell gaps (sized S / M / L)

1. **Driven interactive mode (L).** `job_runner.py` has two launch paths: `QProcess` with merged
   stdout for background actions (no stdin writes) and `subprocess.Popen` + `CREATE_NEW_CONSOLE` for
   interactive ones (job_runner.py:161-181; no pipes). Option A needs a third: `QProcess` with
   stdin open, launched with `-u`, a line/partial-line reader that matches the §3.1 anchors, a
   mechanical responder for the routine prompts (Enter / y / n), a hand-off to the two decision
   panels, answer validation before writing (3 unusable → SystemExit), cancel = close stdin + the
   existing tree-kill, and the stderr text captured into the log (the fail-closed messages).
2. **Two decision panels with an embedded PNG + CSV viewer (L).** Adoption: render
   `criteria_<method>.png` and `stereonet_<method>.png`, the K-candidate table from
   `criteria_plot_data.json` / `per_k.csv` / `criteria.csv` (valid, stable, suggested-by-criterion
   per K), the per-set rows from `centres.csv` at the chosen K, the console's own method table; emit
   `watson 4` / `accept` / `k N` / `m i,j` / `u` / Enter, then show the confirmation block and emit
   `s` / `b` / `q`. Roles: the candidate table (from the console or `joint_sets.csv` + the printed
   angles), one `j / f / u (/x)` choice per candidate with the justification line, the printed
   declaration entry offered as "save into the form for a batch rerun". Per DECISION_J2 addendum
   (2026-11-06) the panel may show the criteria's suggestions but must never auto-select K.
3. **Presets (M).** §10: `presets.json` per action, selector, manifest/provenance field.
4. **`record_list` field type (M).** Rows of named numeric fields with per-column bounds
   (`{id: int >= 0, dip: [0, 90], dip_direction: [0, 360), tolerance_deg: (0, 90]}`), add/remove,
   JSON round trip — the generalisation of the pending `indexed_xyz_list`; used by `exclude_sets`,
   `declared_joint_families`, `face_surface_families`.
5. **`xyz_point` field type + Browse + the reference-point check (S-M).** Three spin boxes, a
   Browse that reads the first triple of a small XYZ file, and the §9.3 header-bounds warning (laspy
   is in rockslope).
6. **Interpreter selection (S, only if §8 is decided otherwise).** The shell passes
   `sys.executable` for every engine; a per-engine interpreter would be a `run.python` key in
   `engine.yaml` plus the activation rule. Not needed if psutil is added to rockslope.
7. **Surfacing fail-closed engine messages (S).** `adapter_error.txt` is echoed today; in the driven
   mode the adapter must copy the SystemExit text from stderr into it, and the pending
   `adapter_cancelled.txt` contract covers `q` at the confirmation and `3` at the 02 menu
   (operator stops, not failures).
8. **Memory guard for wall-size clouds (M).** Read the point count from the LAS/LAZ header (or the
   text file size) before launch and, above a threshold Mohammad sets (the docs' walls: 9.6-11.7 M
   points needed 26-40 GB), refuse or warn and force `--to 04_edges`; also watch the pipeline's own
   06 `resources` record after the run. The shell has no such guard for any engine today.
9. **Stage-aware redo warning (S).** Diff the new config against the chain's `config_used.json` and
   warn on changed keys of stages before the redo point (§6).

---

## 12. Smoke-test fixtures

| fixture | where | what it exercises | expected prompts (interactive, Audited preset) | expected outcome |
|---|---|---|---|---|
| `tests/data/multi_facet.txt` | shipped in the sibling repo (12,075 points, `//X,Y,Z,R,G,B,Intensity` header, MTM zone 8; three facets of a blocky corner with one convex and one concave edge) | 01-06 end to end, the K1 path (7 facets < 10: **no joint-set review**, `joint sets: unresolved_insufficient_facets; adopted model: none`), 04 edges/chains, 05/06 with real convexity classes | mapping `y`, spacing Enter, projected `y`, radius Enter, (no normals prompt), invert `n`, face Enter, role question for candidate set 0 (`u` or `j`), friction Enter, 06 radius Enter | needs an `orientation.reference` (the suites use `legacy_up` + its waiver because no single point is on the free side of all three corner facets; whether a `direction` passes the 0.10 margin on this corner is untested) and `joint_sets.adopt: "selected_valid"` so 04-06 read set 0; 8 edges, 2 chains, 44 maps, ~40-50 s, 110 files, 28.7 MB |
| four-family synthetic cloud | **not shipped**: built by `tests.test_k2_model_selection.build(FAM4)` (`TRUTH` A 60/45, B 30/300, C 85/180, D 50/120; `FAM4 = {A:8, B:8, C:8, D:8}` → 32 patches on a 7 m grid, ~40,500 points, `//X,Y,Z,Nx,Ny,Nz` header, MTM zone 8), as `tests/r1_fixtures.fixture_cloud` writes it to `%TEMP%` | the 03 review and the adoption confirmation (Watson `resolved`, K = 4, the four sets recovered to 0.1°), the per-method folders, `comparison.csv` with three methods, the roles panel (every set is a candidate relative to the global face; no edges, so 05/06 kinematics are empty — J-3 still needs a fixture with edges) | as above, plus normals prompt (`c` = computed, or `u` with `use_input_normals`), the review (Enter → confirmation `s`), roles per set | 03 ≈ 32 s (watson) / 45 s (three methods); 0 edges by design; a direction reference such as `[0.3, -0.5, 0.8]` works with computed normals (`[0, 0, 1]` fails the margin on family C) |

No wall runs from this project. Recommendation: ship a generated copy of the four-family cloud under
`data_samples/` (Mohammad's decision — it is synthetic test data from his own repo, ~2 MB).

---

## 13. Open decisions for Mohammad

1. **Option A or B.** Recommendation: A (the studio drives the pipeline's own prompts over pipes,
   launched with `python -u`); B is impossible for stage 03 without a pipeline change, and the
   `--redo 05_stereonet --yes` loop stays as the fallback for roles.
2. **Interpreter.** Recommendation: keep rockslope (the pipeline runs as-is) and add `psutil` to
   `environment.yml` so the 06 memory record works; do not add a per-engine interpreter setting.
   Alternative: launch Anaconda base for audit-identical versions.
3. **`exclude_sets` empty vs `[-1]`.** `[]` means "no decision" (the role question offers `x`;
   `--yes` stops on an undecided candidate); `[-1]` means "exclude nothing, recorded" (no `x`;
   `--yes` leaves candidates unresolved with a WARNING). Recommendation: the form's empty list sends
   `[-1]` (the Audited preset's value) and the roles panel handles exclusion through `f`/`j`; offer
   `x` only through an explicit "ask about exclusion too" tick that sends `[]`.
4. **Presets as a shell feature** (per-action `presets.json`, selector, manifest field) vs a plug-only
   choice field that the adapter expands. Recommendation: shell feature, because provenance should
   record the preset name and the viewers will want it.
5. **Keep `--yes` in the v2 form?** Recommendation: yes, in Advanced, for batch reruns with `adopt`
   and the family lists filled from a previous interactive run; the driven mode is the default.
6. **Ship the four-family cloud in `data_samples/`.** Recommendation: yes (synthetic, ~2 MB, the only
   fixture that reaches the review).
7. **Friction default 34.0 (your `default_example.json`) vs 30.0 (the engine's `DEFAULT_FRICTION_DEG`).**
   Recommendation: the preset's 34.0, recorded as a preset value, so the Audited preset equals your
   example file field for field.
8. **Reference point entry.** Recommendation: the `xyz_point` field with Browse now; true picking
   waits for the v2 viewer; the 10× extent warning is a warning, never a refusal.
9. **The redo action.** Recommendation: one `redo_stage` action with the stage-aware warning
   (§6, §11 item 9) rather than hiding upstream fields per stage.
10. **Wall memory guard threshold and action.** Recommendation: warn above 5 M points and refuse
    above 15 M on this 16 GB machine unless `to_stage = 04_edges`; the numbers are yours to set.
11. **Legacy preset and `use_input_normals`.** The published walls carried normals; the legacy file
    leaves the key out. Recommendation: the preset leaves it to the form (default false) and the
    warning text says "set it for the published walls".
12. **Config record: Export/Import in the shell** (the adapter writes `config_overrides.json`; the
    shell shows it read-only and offers Export/Import). Recommendation: yes, as part of the presets
    work.
13. **Register the labelled clouds** (four per run, ~2 KB per point each). Recommendation: register
    only the 06 cloud, optional, off by default.
14. **Fixing the current plug now** (the two legacy-only hazard keys break every default-mode run at
    06; `display_friction_deg` and the two `facets.joint_set_*` aliases warn on every run;
    `orientation.reference` and `joint_sets.adopt` are absent). Recommendation: do it as the first
    v2 commit (plug only), before the shell work, so the engine can at least run under the console
    path again.
