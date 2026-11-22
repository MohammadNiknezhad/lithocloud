# geohazard gap analysis at `d338a77` (STEP 1, read-only)

This replaces `docs/specs/geohazard-v2-gap-analysis.md` (written for `dd806ff`). Nothing in either repo
was changed to write it. Every run below went into a scratch folder outside both repos, from an
activated `rockslope` prompt, with `PYTHONDONTWRITEBYTECODE=1`; the folder is deleted at the end.

## 0. Baselines and method

| item | value | how verified |
|---|---|---|
| lithocloud | `main` = `7e5b4ca` (geohazard plug 1.3.1: G1..G3d) | `git log -1` |
| ../geohazard-pipeline | `HEAD` = `d338a77` (UI-1), after `dd806ff`: S-1 `271cbb9`, S-1b `42e2591`, S-2 `dee8949`, F-1 `c89866c`, F-2 `51f5e04`, F-3 `f869600`, UI-1 `d338a77` | `git log --oneline -9` |
| pipeline working tree | local edits in `run_pipeline.py`, `tests/data/ui_1/SESSION_STATUS.md` and untracked folders (not mine); `git diff --stat d338a77 -- geohazard_pipeline docs configs tests/*.py` is empty, so every run below executed the committed `d338a77` package | `git diff` |
| interface JSON | `docs/engine_interface.json`, `"schema": "engine-interface-1"`, 393,729 bytes; 13 config blocks + 2 top-level keys = **195 keys**, 35 cross-field rules, 29 stage rules, 6 retired keys, **23 prompts**, 2 decision points, **144 output entries in 11 folders** | `python -m geohazard_pipeline.tools.interface --json <scratch> --markdown <scratch>` |
| regenerated vs committed | **not byte-identical, and only by design**: the two `commit` fields differ (`commit` and `versions.commit`: committed `f8696002…` = F-3, regenerated `d338a776…`). Every other byte of both files (JSON and `ENGINE_INTERFACE.md`, which carries the commit on its lines 3 and 963) is identical. The tool stamps the checkout it runs in, so the committed file always names its parent commit. | `diff` of the two files |
| consequence | an adapter must gate on `schema == "engine-interface-1"`, never on `commit` | - |

Conventions. A JSON path like `config.blocks[joint_sets].keys[13]` names the 14th entry of that block's
`keys` list (0-based, block by name). Pipeline `file:line` refers to the committed text at `d338a77`
(identical to the working tree for `geohazard_pipeline/`, `docs/`, `configs/`). lithocloud `file:line`
refers to `7e5b4ca`. "Pipeline finding" marks a place where the JSON, a document and the code disagree;
those are reported, not fixed.

Fixture used by every run: the four-family cloud of G2, built read-only with
`tests/test_k2_model_selection.py` `build({"A": 8, "B": 8, "C": 8, "D": 8})` + `write_cloud` (40,537 points,
blake2b `4e15d2b1422f54755093d665`, unchanged since `dd806ff`), written into the scratch folder.

## 1. Does plug 1.3.1 still work at `d338a77`?

**Mostly yes.** It still launches, completes all six stages and registers 17 keys. It fails the two
preset-equivalence tests and is blind to everything new since `dd806ff`.

### 1.1 The lithocloud suite against `d338a77` — the first gap list

`python -m pytest -p no:cacheprovider -o addopts= -q -rfE` (whole suite, sibling tests included):
**978 passed, 2 failed** in 215 s. Both failures verbatim:

```
FAILED tests/test_geohazard_adapter.py::test_each_preset_builds_its_example_config_field_for_field[audited]
E               AssertionError: ('joint_sets', 'fit_on', None, 'clean')
E               assert None == 'clean'
E                +  where None = _plain(None)
E                +  and   'clean' = _plain('clean')
tests\test_geohazard_adapter.py:1596: AssertionError

FAILED tests/test_geohazard_adapter.py::test_each_preset_builds_its_example_config_field_for_field[legacy_aug2026]
E               AssertionError: ('stereonets', 'enabled', None, False)
E               assert None == False
E                +  where None = _plain(None)
E                +  and   False = _plain(False)
tests\test_geohazard_adapter.py:1596: AssertionError
```

The test stops at the first mismatch. Every mismatch, from the same loop run to completion in the scratch folder:

| preset | the example file sets (`git diff dd806ff d338a77 -- configs/`) | plug 1.3.1 sends | dataclass default | effect |
|---|---|---|---|---|
| Audited | `joint_sets.fit_on: "clean"` (default_example.json, added by S-2) | nothing | `"all"` | **different run**: the Audited preset fits on all facets, the example on edge-free facets |
| Audited | `kinematics.all_sets_are_joints: false` | nothing | `false` | same value |
| Audited | `kinematics.set_probability: true` | nothing | `true` | same value |
| Audited | `kinematics.direct_toppling: true` | nothing | `true` | same value |
| Audited | `stereonets.enabled: true` | nothing | `true` | same value |
| Legacy | `stereonets.enabled: false` (legacy_reproduction.json, added by S-1) | nothing | `true`, but the **effective** value under a legacy mode without the key is `false` (`outputs.rules[3]`; `configs/README.md` row "stereonets.enabled false") | no stage output changes (S-1 writes only under `analysis/`); the test fails on the literal key |

The other sibling-dependent tests pass: the strict loader still accepts every config the plug builds; every writable key still
exists in `config.py`; the scalar defaults still equal the dataclass defaults; the G3d equivalence test still passes (all three
methods; K-counter lines for all three).

### 1.2 Smoke run of the plug as it is

The adapter's `main()` in-process, as the studio runs it: Audited preset, `batch_yes` (`--yes`), `adopt` = `selected_valid`,
reference direction `0.3 -0.5 0.8`, `to_stage` = `06_hazard`, the four-family cloud. The preset ticks Watson only.

| question | result |
|---|---|
| exit code | **0**; all six stages computed; `progress.json` ended `state: finished`, `elapsed_s: 91.5` |
| new console blocks (headings absent from the G2 `dd806ff` log) | `[S-1] edge-free stereonets: on (audited mode; stereonets.enabled not given) -> …`; `[S-1] Fisher K per joint set (points; EDGE includes 0 points with convexity not available (edge_class -2))`; `4.6c wedge screen by edge class (primary population)`; `4.6d probability of kinematic instability by joint set (edge-free facets; global face 27.9/131.3; phi 34)`; `4.6e direct toppling on edges (Hudson & Harrison 1997; primary population; lateral limit 30 deg (planar window); phi 34)`; the 4.5 toppling heading now reads `direct toppling: separate screen (direct_toppling.json, console 4.6e)`; `analysis: S-1 stereonets written -- <run>/analysis/stereonets` just before `Run folder:` |
| files on disk vs registered | 136 files in the native folder; **70 registered, 66 not** (table below) |
| G3d `progress.py` | its wrapped functions were found: 12 `[lithocloud] watson: …` K lines (K = 1..6). The suite's G3d equivalence test also hit all three methods at `d338a77`. |
| pipeline `[progress]` lines | **none**, on stdout or stderr: stderr was not a terminal, and `progress.console` "auto" prints only to a terminal (`progress.notes[2]`) |
| `progress.json` | written at the run root, `schema: progress-1`, final state `finished` |

The 66 unregistered files, by cause:

| cause | files | registered by plug 1.3.1? |
|---|---|---|
| excluded on purpose since G2 (labeled clouds, `.pdf` twins, `point_attrs.npz`, 01 arrays) | `0{3,4,5,6}_*/labeled_cloud.{las,txt}` (8); 5 `.pdf` in 05 and 23 in 06; `point_attrs.npz` ×4; `01_ingest/extras.npz`, `points_xyz.npy` | no, by design (`collect_outputs` docstring) |
| **new since `dd806ff`, not registered** | `analysis/stereonets/` (10: four stereonets, `fisher_{points,facets}.csv`, `dips_{points,facets}.csv`, `manifest.json`, `plot_data.json`); `05_stereonet/set_probability.{csv,json}`, `direct_toppling.json`, `direct_toppling_chains.csv`, `direct_toppling_by_class_and_pair.csv`, `wedge_by_class_and_pair.csv`, `planar_toppling_by_set.csv`, `kinematic_tables.json`, `edges_direct_toppling_{convex,concave}.txt`; `progress.json` | **no** |
| point clouds of 05 that the plug never registered | `edges_feasible_{convex,concave}.txt`, `edges_wedge_feasible.txt` | no |

Registered **by accident**, under an old key: `05_stereonet/set_probability.png` and `direct_toppling.png`. Both match the
`05_stereonet/*.png` glob of `stereonet_figures` (`engines/geohazard/adapter.py` `collect_outputs`), so they reach the UI
without the wording F-2 and F-3 prescribe. In a `joint_sets.fit_on` "clean" run the same globs also register the four
`03_facets/joint_sets/edge_free/stereonet_*.png` as `joint_set_figures`, and `edge_free/manifest.json` as `joint_set_search`
(the per-method folder loop treats `edge_free/` as a method folder). The section-9 table counts all of them.

## 2. Config: the 195 keys against the form

### 2.1 Summary

| count | what |
|---|---|
| 195 | keys in `config.top_level` (2) and `config.blocks[*].keys` (13 blocks: ingest 11, orientation 7, facets 30, joint_sets 23, edges 30, convexity 5, sectors 14, stereonet 19, kinematics 22, hazard 14, point_density 6, stereonets 9, progress 3) |
| 135 / 46 / 14 | `applies.mode` both / default / legacy |
| 159 / 12 / 9 / 4 / 4 / 3 / 2 / 1 / 1 | `introduced` audit / J-1 / S-1 / F-1 / F-2 / R-1 / F-3 / S-2 / J-2 |
| **100** | keys the plug-1.3.1 form writes today (through `_CONFIG_MAP`, `_LEGACY_CONFIG_MAP`, the built keys and `random_seed`) |
| **95** | keys with no form field: 72 mode both, 16 default, 7 legacy; 75 of them existed at `dd806ff` and were left out on purpose in G2, and **20 are new since `dd806ff`** (below) |
| 3 | defaults that differ from the JSON (2.2) |
| 3 | bounds that differ from the JSON (2.2) |
| 0 | paths the adapter writes that the JSON does not know; 0 briefing paths missing from the JSON |

The 20 new keys, none in the form: S-2 `joint_sets.fit_on`; F-1 `kinematics.all_sets_are_joints`, `progress.heartbeat_s`,
`progress.console`, `progress.file`; F-2 `kinematics.set_probability`, `set_probability_min_facets`, `set_probability_n_theta`,
`set_probability_n_azimuth`; F-3 `kinematics.direct_toppling`, `direct_toppling_lateral_deg`; S-1 the nine `stereonets.*` keys.

Form fields with no config path: `to_stage`, `tag`, `batch_yes` (command line), plus the shell's `preset`.

### 2.2 Defaults and bounds that differ

| JSON path | JSON | form (params_run.json) | verdict |
|---|---|---|---|
| `joint_sets.downstream_source` (`config.blocks[joint_sets].keys[11]`) | default `"watson"` | default `"auto"` | by design (G3c): the adapter resolves "auto" to the first ticked method and never sends "auto" |
| `joint_sets.fixed_k` (`…keys[13]`) | default `null`, range `[1, ∞)` | default `3` | by design: written only under `k_mode` "fixed" (gate), so the JSON default applies otherwise |
| `kinematics.friction_deg` (`config.blocks[kinematics].keys[4]`) | default `null` ("null = 30 unless stereonet.display_friction_deg is given"), range `(0, 90)` | default `34.0`, `[0.01, 89.99]` | the form follows `configs/default_example.json` (34.0) and Mohammad's working set; keep 34, but the label should say the engine's own default is 30 |
| `facets.max_neighbors` (`config.blocks[facets].keys[18]`) | `Union[str, int]`, `"auto"` / `"fixed_radius"` or an int ≥ 1 | a text field + `_parse_max_neighbors` (positive int) | the form cannot carry the int bound; X2/X3 (below) are not checked before launch |
| `joint_sets.kappa_precision_deg` (`…keys[8]`) | range `[4.0514e-05, 153.129)` deg (derived) | `min 0.001`, no max | form narrower on the low side, open above 153.13: a value above it is refused by the loader, not the form |
| `point_density.radius_m` (`config.blocks[point_density].keys[1]`) | `Optional[float]`, `(0, ∞)` m | a text field + `_parse_radius_m` (> 0) | equivalent; X32 (0 only under legacy) is enforced as "> 0 always" |

### 2.3 The full table

Columns: the JSON path and entry, type / default / choices or range / unit (all from the JSON), `applies.mode`, `introduced`,
the form field(s) that write it today, whether the form default and bounds equal the JSON, and the proposed place per the
briefing's section 10. Proposed-place rules: the 19 briefing paths are **Frequently used**, except
`facets.verify_input_normals` (see the note after the table); `progress.*` and `assume_yes` are **adapter-owned**;
the 14 mode-legacy keys go to **Legacy**; the five legacy switches (`facets.growth_order`, `joint_sets.em_mode`,
`edges.legacy_mode`, `kinematics.legacy_mode`, `hazard.legacy_mode`) are marked mode "both" in the JSON but belong in the
**Legacy** group too (an Audited form must not offer them); aliases are **not exposed**; every other key is **Advanced**,
one collapsed group per block.

| JSON path | entry | type; default; choices / range; unit | mode | introduced | in the form today | default equal? | bounds equal? | proposed place |
|---|---|---|---|---|---|---|---|---|
| `random_seed` | config.top_level[0] | int; 42; -; - | both | audit | random_seed | yes | - | Advanced: top level |
| `assume_yes` | config.top_level[1] | bool; false; -; - | both | audit | no | - | - | adapter-owned |
| `ingest.spacing_sample_size` | config.blocks[ingest].keys[0] | int; 200000; -; count | both | audit | no | - | - | Advanced: ingest |
| `ingest.sniff_lines` | config.blocks[ingest].keys[1] | int; 50; -; count | both | audit | no | - | - | Advanced: ingest |
| `ingest.comment_prefixes` | config.blocks[ingest].keys[2] | tuple; ["#"]; elements: a list of strings; - | both | audit | no | - | - | Advanced: ingest |
| `ingest.chunk_rows` | config.blocks[ingest].keys[3] | int; 2000000; -; count | both | audit | no | - | - | Advanced: ingest |
| `ingest.allow_prefix_matching` | config.blocks[ingest].keys[4] | bool; false; -; - | both | audit | ingest_allow_prefix_matching | yes | - | Advanced: ingest |
| `ingest.allow_legacy_resume` | config.blocks[ingest].keys[5] | bool; false; -; - | both | audit | ingest_allow_legacy_resume | yes | - | Advanced: ingest |
| `ingest.allow_unverified_fingerprint` | config.blocks[ingest].keys[6] | bool; false; -; - | both | audit | ingest_allow_unverified_fingerprint | yes | - | Advanced: ingest |
| `ingest.allow_damaged_source_provenance` | config.blocks[ingest].keys[7] | bool; false; -; - | both | audit | ingest_allow_damaged_source_provenance | yes | - | Advanced: ingest |
| `ingest.max_bad_rows` | config.blocks[ingest].keys[8] | int; 100; -; count | both | audit | no | - | - | Advanced: ingest |
| `ingest.max_bad_fraction` | config.blocks[ingest].keys[9] | float; 1e-05; -; fraction | both | audit | no | - | - | Advanced: ingest |
| `ingest.max_consecutive_bad_rows` | config.blocks[ingest].keys[10] | int; 10; -; count | both | audit | no | - | - | Advanced: ingest |
| `orientation.candidate_crs` | config.blocks[orientation].keys[0] | tuple; [["MTM zone 8 / NAD83 (EPSG:2950, Mon...; elements: a list of [name, [e_min, e_max], [n_min,...; m | both | audit | no | - | - | Advanced: orientation |
| `orientation.reject_geographic` | config.blocks[orientation].keys[1] | bool; true; -; - | both | audit | no | - | - | Advanced: orientation |
| `orientation.reference` | config.blocks[orientation].keys[2] | Optional[Any]; null; -; - | both | audit | reference_mode, reference_xyz | yes (empty = null) | - | Frequently used |
| `orientation.allow_legacy_up` | config.blocks[orientation].keys[3] | bool; false; -; - | legacy | audit | orientation_allow_legacy_up, reference_mode (legacy_up) | yes | - | Legacy |
| `orientation.min_reference_margin` | config.blocks[orientation].keys[4] | float; 0.1; (0.0, 1.0); ratio | default | audit | orientation_min_reference_margin | yes | yes | Advanced: orientation |
| `orientation.allow_unverified_outward` | config.blocks[orientation].keys[5] | bool; false; -; - | both | audit | orientation_allow_unverified_outward, reference_mode (legacy_up) | yes | - | Advanced: orientation |
| `orientation.rotation` | config.blocks[orientation].keys[6] | Optional[Any]; null; -; deg | both | audit | orientation_rotation_angle_deg | yes | - | Advanced: orientation |
| `facets.normal_radius_mult` | config.blocks[facets].keys[0] | float; 5.0; -; x spacing | both | audit | facets_normal_radius_mult | yes | - | Advanced: facets |
| `facets.use_input_normals` | config.blocks[facets].keys[1] | bool; false; -; - | both | audit | facets_use_input_normals | yes | - | Frequently used |
| `facets.verify_input_normals` | config.blocks[facets].keys[2] | bool; true; -; - | both | audit | no | - | - | not exposed (S1: deprecated, not read; the briefing lists it under Frequently used) |
| `facets.input_normal_orientation` | config.blocks[facets].keys[3] | str; "preserve"; choices ["preserve", "pipeline"]; - | both | audit | facets_input_normal_orientation | yes | - | Advanced: facets |
| `facets.min_component_points_for_warning` | config.blocks[facets].keys[4] | int; 1000; -; count | both | audit | no | - | - | Advanced: facets |
| `facets.min_component_sign_agreement` | config.blocks[facets].keys[5] | float; 0.5; -; fraction | both | audit | no | - | - | Advanced: facets |
| `facets.allow_input_sign_conflict` | config.blocks[facets].keys[6] | bool; false; -; - | both | audit | facets_allow_input_sign_conflict | yes | - | Advanced: facets |
| `facets.invalid_input_normal_policy` | config.blocks[facets].keys[7] | str; "fail"; choices ["fail", "replace_with_computed"]; - | both | audit | facets_invalid_input_normal_policy | yes | - | Advanced: facets |
| `facets.input_pca_axial_tolerance_deg` | config.blocks[facets].keys[8] | float; 25.0; -; deg | both | audit | no | - | - | Advanced: facets |
| `facets.replacement_min_votes` | config.blocks[facets].keys[9] | int; 3; -; count | both | audit | no | - | - | Advanced: facets |
| `facets.replacement_min_consensus` | config.blocks[facets].keys[10] | float; 0.8; -; fraction | both | audit | no | - | - | Advanced: facets |
| `facets.max_invalid_input_direction_fraction` | config.blocks[facets].keys[11] | float; 0.001; -; fraction | both | audit | no | - | - | Advanced: facets |
| `facets.multiscale_radii_mult` | config.blocks[facets].keys[12] | tuple; []; elements: a list of finite numbers; x spacing | both | audit | facets_multiscale_radii_mult | yes (empty = engine default) | - | Advanced: facets |
| `facets.rg_angle_deg` | config.blocks[facets].keys[13] | float; 12.0; -; deg | both | audit | facets_rg_angle_deg | yes | - | Advanced: facets |
| `facets.rg_knn` | config.blocks[facets].keys[14] | int; 12; -; count | both | audit | facets_rg_knn | yes | form only [1, None] | Advanced: facets |
| `facets.rg_min_facet_points` | config.blocks[facets].keys[15] | int; 30; -; count | both | audit | facets_rg_min_facet_points | yes | form only [1, None] | Advanced: facets |
| `facets.growth_order` | config.blocks[facets].keys[16] | str; "canonical"; choices ["canonical", "legacy"]; - | both | audit | facets_growth_order | yes | - | Legacy (switch, mode both) |
| `facets.allow_legacy_growth_order` | config.blocks[facets].keys[17] | bool; false; -; - | legacy | audit | facets_allow_legacy_growth_order | yes | - | Legacy |
| `facets.max_neighbors` | config.blocks[facets].keys[18] | Union[str, int]; "auto"; choices ["auto", "fixed_radius"]; count | both | audit | facets_max_neighbors | yes | NO: lo: missing in form | Advanced: facets |
| `facets.support_memory_budget_mb` | config.blocks[facets].keys[19] | int; 2048; -; MB | both | audit | no | - | - | Advanced: facets |
| `facets.fixed_radius_max_support_guard` | config.blocks[facets].keys[20] | int; 4096; -; count | both | audit | no | - | - | Advanced: facets |
| `facets.max_neighbors_ceiling` | config.blocks[facets].keys[21] | int; 4096; -; count | both | audit | no | - | - | Advanced: facets |
| `facets.residual_mad_mult` | config.blocks[facets].keys[22] | float; 4.0; -; ratio | both | audit | facets_residual_mad_mult | yes | - | Advanced: facets |
| `facets.joint_set_min_facets` | config.blocks[facets].keys[23] | int; 5; -; count | both | audit | facets_joint_set_min_facets | yes | form only [1, None] | Advanced: facets |
| `facets.sliver_planarity_rel` | config.blocks[facets].keys[24] | float; 0.75; -; ratio | both | audit | facets_sliver_planarity_rel | yes | - | Advanced: facets |
| `facets.flip_normals` | config.blocks[facets].keys[25] | bool; false; -; - | both | audit | facets_flip_normals | yes | - | Advanced: facets |
| `facets.export_neighbour_diagnostics` | config.blocks[facets].keys[26] | bool; false; -; - | both | audit | no | - | - | Advanced: facets |
| `facets.max_undefined_pca_normal_fraction` | config.blocks[facets].keys[27] | float; 0.001; -; fraction | both | audit | facets_max_undefined_pca_normal_fraction | yes | form only [0, 1] | Advanced: facets |
| `facets.validity_cell_mult` | config.blocks[facets].keys[28] | float; 20.0; -; ratio | both | audit | no | - | - | Advanced: facets |
| `facets.allow_legacy_normal_validity` | config.blocks[facets].keys[29] | bool; false; -; - | both | audit | facets_allow_legacy_normal_validity | yes | - | Advanced: facets |
| `joint_sets.adopt` | config.blocks[joint_sets].keys[0] | Optional[Any]; null; -; - | both | R-1 | adopt | yes | - | Advanced: joint_sets |
| `joint_sets.em_min_starts` | config.blocks[joint_sets].keys[1] | int; 50; [1, inf); count | default | audit | joint_sets_em_min_starts | yes | yes | Advanced: joint_sets |
| `joint_sets.em_max_starts` | config.blocks[joint_sets].keys[2] | int; 200; [1, inf); count | default | audit | joint_sets_em_max_starts | yes | yes | Advanced: joint_sets |
| `joint_sets.em_min_recoveries` | config.blocks[joint_sets].keys[3] | int; 3; [1, inf); count | default | audit | joint_sets_em_min_recoveries | yes | yes | Advanced: joint_sets |
| `joint_sets.em_final_window` | config.blocks[joint_sets].keys[4] | int; 25; [1, inf); count | default | audit | joint_sets_em_final_window | yes | yes | Advanced: joint_sets |
| `joint_sets.competitive_margin` | config.blocks[joint_sets].keys[5] | float; 10.0; [0.0, inf); - | default | R-1 | joint_sets_competitive_margin | yes | yes | Advanced: joint_sets |
| `joint_sets.em_mode` | config.blocks[joint_sets].keys[6] | str; "multi_start"; choices ["multi_start", "legacy_single_start"]; - | both | audit | joint_sets_em_mode | yes | - | Legacy (switch, mode both) |
| `joint_sets.allow_legacy_single_start` | config.blocks[joint_sets].keys[7] | bool; false; -; - | legacy | audit | joint_sets_allow_legacy_single_start | yes | - | Legacy |
| `joint_sets.kappa_precision_deg` | config.blocks[joint_sets].keys[8] | float; 0.5; [4.051423422706978e-05, 153.12941189006824); deg | both | audit | joint_sets_kappa_precision_deg | yes | NO: lo: form 0.001 vs JSON 4.051423422706978e-05; hi: missing in form | Advanced: joint_sets |
| `joint_sets.fit_on` | config.blocks[joint_sets].keys[9] | str; "all"; choices ["all", "clean"]; - | default | S-2 | no | - | - | Frequently used |
| `joint_sets.methods` | config.blocks[joint_sets].keys[10] | tuple; ["watson"]; choices ["watson", "spherical_kmeans", "gmm"]; - | default | J-1 | joint_sets_method_watson, joint_sets_method_spherical_kmeans, joint_sets_method_gmm | yes | - | Frequently used |
| `joint_sets.downstream_source` | config.blocks[joint_sets].keys[11] | str; "watson"; choices ["watson", "spherical_kmeans", "gmm"]; - | default | J-1 | joint_sets_downstream_source | NO: form "auto" | - | Advanced: joint_sets |
| `joint_sets.k_mode` | config.blocks[joint_sets].keys[12] | str; "auto"; choices ["auto", "fixed"]; - | both | J-1 | joint_sets_k_mode | yes | - | Frequently used |
| `joint_sets.fixed_k` | config.blocks[joint_sets].keys[13] | Optional[int]; null; [1, inf); count | both | J-1 | joint_sets_fixed_k | NO: form 3 | yes | Frequently used |
| `joint_sets.k_min` | config.blocks[joint_sets].keys[14] | int; 1; [1, inf); count | default | J-1 | joint_sets_k_min | yes | yes | Advanced: joint_sets |
| `joint_sets.k_max` | config.blocks[joint_sets].keys[15] | int; 8; [1, inf); count | both | J-1 | joint_sets_k_max | yes | yes | Frequently used |
| `joint_sets.kmeans_n_init_min` | config.blocks[joint_sets].keys[16] | int; 50; [1, inf); count | default | J-1 | joint_sets_kmeans_n_init_min | yes | yes | Advanced: joint_sets |
| `joint_sets.kmeans_n_init_max` | config.blocks[joint_sets].keys[17] | int; 200; [1, inf); count | default | J-1 | joint_sets_kmeans_n_init_max | yes | yes | Advanced: joint_sets |
| `joint_sets.kmeans_tol` | config.blocks[joint_sets].keys[18] | float; 1e-06; (0.0, 1.0); ratio | default | J-1 | joint_sets_kmeans_tol | yes | yes | Advanced: joint_sets |
| `joint_sets.criteria` | config.blocks[joint_sets].keys[19] | tuple; ["silhouette_axial", "elbow_kneedle",...; choices ["silhouette_axial", "elbow_kneedle",...; - | default | J-1 | joint_sets_crit_silhouette, joint_sets_crit_elbow, joint_sets_crit_ch, joint_sets_crit_bootstrap | yes | - | Frequently used |
| `joint_sets.stability_bootstraps` | config.blocks[joint_sets].keys[20] | int; 10; [5, 100]; count | default | J-1 | joint_sets_stability_bootstraps | yes | yes | Advanced: joint_sets |
| `joint_sets.criteria_subsample` | config.blocks[joint_sets].keys[21] | int; 5000; [1000, inf); count | default | J-1 | joint_sets_criteria_subsample | yes | yes | Advanced: joint_sets |
| `joint_sets.bootstrap_restarts` | config.blocks[joint_sets].keys[22] | int; 10; [3, 200]; count | default | J-2 | joint_sets_bootstrap_restarts | yes | yes | Advanced: joint_sets |
| `edges.adjacency_tol_mult` | config.blocks[edges].keys[0] | float; 2.5; -; x spacing | both | audit | edges_adjacency_tol_mult | yes | - | Advanced: edges |
| `edges.adjacency_radius_mult` | config.blocks[edges].keys[1] | float; 1.5; -; ratio | both | audit | no | - | - | Advanced: edges |
| `edges.min_internormal_angle_deg` | config.blocks[edges].keys[2] | float; 12.0; -; deg | both | audit | edges_min_internormal_angle_deg | yes | - | Advanced: edges |
| `edges.search_band_radius_mult` | config.blocks[edges].keys[3] | float; 1.5; -; ratio | both | audit | no | - | - | Advanced: edges |
| `edges.edge_band_mult` | config.blocks[edges].keys[4] | float; 4.0; -; x spacing | both | audit | no | - | - | Advanced: edges |
| `edges.label_band_mult` | config.blocks[edges].keys[5] | float; 2.5; -; x spacing | both | audit | no | - | - | Advanced: edges |
| `edges.annulus_inner_mult` | config.blocks[edges].keys[6] | float; 2.0; -; x spacing | both | audit | no | - | - | Advanced: edges |
| `edges.chain_max_angle_deg` | config.blocks[edges].keys[7] | float; 12.0; -; deg | both | audit | no | - | - | Advanced: edges |
| `edges.chain_gap_tau_mult` | config.blocks[edges].keys[8] | float; 1.5; -; ratio | both | audit | no | - | - | Advanced: edges |
| `edges.chain_offset_tau_mult` | config.blocks[edges].keys[9] | float; 1.0; -; ratio | both | audit | no | - | - | Advanced: edges |
| `edges.chain_split_on_sign` | config.blocks[edges].keys[10] | bool; true; -; - | legacy | audit | no | - | - | Legacy |
| `edges.chain_split_min_len_mult` | config.blocks[edges].keys[11] | float; 6.0; -; x spacing | both | audit | no | - | - | Advanced: edges |
| `edges.nms_enabled` | config.blocks[edges].keys[12] | bool; true; -; - | both | audit | edges_nms_enabled | yes | - | Advanced: edges |
| `edges.nms_angle_deg` | config.blocks[edges].keys[13] | float; 10.0; -; deg | both | audit | no | - | - | Advanced: edges |
| `edges.nms_dist_tau_mult` | config.blocks[edges].keys[14] | float; 1.0; -; ratio | both | audit | no | - | - | Advanced: edges |
| `edges.nms_overlap_frac` | config.blocks[edges].keys[15] | float; 0.5; -; fraction | both | audit | no | - | - | Advanced: edges |
| `edges.legacy_normal_radius_m` | config.blocks[edges].keys[16] | Optional[float]; null; -; m | both | audit | no | - | - | Advanced: edges |
| `edges.clip_percentiles` | config.blocks[edges].keys[17] | tuple; [1.0, 99.0]; elements: a pair of numbers [low, high]; - | both | audit | no | - | - | Advanced: edges |
| `edges.min_edge_length_mult` | config.blocks[edges].keys[18] | float; 4.0; -; x spacing | both | audit | edges_min_edge_length_mult | yes | - | Advanced: edges |
| `edges.support_sample_mult` | config.blocks[edges].keys[19] | float; 1.0; -; x spacing | both | audit | no | - | - | Advanced: edges |
| `edges.legacy_mode` | config.blocks[edges].keys[20] | bool; false; -; - | both | audit | edges_legacy_mode | yes | - | Legacy (switch, mode both) |
| `edges.allow_legacy_edges` | config.blocks[edges].keys[21] | bool; false; -; - | legacy | audit | edges_allow_legacy_edges | yes | - | Legacy |
| `edges.min_chain_length_m` | config.blocks[edges].keys[22] | float; 0.4; [0.0, inf); m | default | audit | edges_min_chain_length_m | yes | yes | Frequently used |
| `edges.contact_distance_spacings` | config.blocks[edges].keys[23] | float; 2.0; (0.0, inf); x spacing | default | audit | no | - | - | Advanced: edges |
| `edges.trace_min_length_spacings` | config.blocks[edges].keys[24] | float; 6.0; [0.0, inf); x spacing | default | audit | no | - | - | Advanced: edges |
| `edges.trace_min_elongation` | config.blocks[edges].keys[25] | float; 3.0; [1.0, inf); ratio | default | audit | no | - | - | Advanced: edges |
| `edges.boundary_knn` | config.blocks[edges].keys[26] | int; 8; [2, 64]; count | default | audit | no | - | - | Advanced: edges |
| `edges.min_near_edge_points` | config.blocks[edges].keys[27] | int; 3; [1, inf); count | default | audit | no | - | - | Advanced: edges |
| `edges.chain_trim_fraction` | config.blocks[edges].keys[28] | float; 0.02; [0.0, inf); fraction | default | audit | no | - | - | Advanced: edges |
| `edges.label_probe_max` | config.blocks[edges].keys[29] | int; 200; [1, inf); count | default | audit | no | - | - | Advanced: edges |
| `convexity.uncertain_sin_thr` | config.blocks[convexity].keys[0] | float; 0.15; -; ratio | both | audit | no | - | - | Advanced: convexity |
| `convexity.min_pair_contacts` | config.blocks[convexity].keys[1] | int; 3; -; count | both | audit | no | - | - | Advanced: convexity |
| `convexity.min_annulus_points` | config.blocks[convexity].keys[2] | int; 3; [1, inf); count | default | audit | no | - | - | Advanced: convexity |
| `convexity.estimator` | config.blocks[convexity].keys[3] | str; "validity_domain"; choices ["validity_domain", "facet_centroid"]; - | default | audit | convexity_estimator | yes | - | Advanced: convexity |
| `convexity.allow_unaudited_estimator` | config.blocks[convexity].keys[4] | bool; false; -; - | default | audit | convexity_allow_unaudited_estimator | yes | - | Advanced: convexity |
| `sectors.mode` | config.blocks[sectors].keys[0] | str; "auto"; choices ["auto", "manual", "off"]; - | both | audit | sectors_mode | yes | - | Advanced: sectors |
| `sectors.manual_breaks_m` | config.blocks[sectors].keys[1] | tuple; []; elements: a list of finite numbers; m | both | audit | no | - | - | Advanced: sectors |
| `sectors.max_drift_deg` | config.blocks[sectors].keys[2] | float; 15.0; -; deg | both | audit | sectors_max_drift_deg | yes | - | Advanced: sectors |
| `sectors.min_sector_len_m` | config.blocks[sectors].keys[3] | float; 10.0; -; m | both | audit | no | - | - | Advanced: sectors |
| `sectors.centreline_window_m` | config.blocks[sectors].keys[4] | float; 5.0; -; m | both | audit | no | - | - | Advanced: sectors |
| `sectors.local_face_radius_m` | config.blocks[sectors].keys[5] | float; 5.0; -; m | both | audit | sectors_local_face_radius_m | yes | - | Advanced: sectors |
| `sectors.use_local_face_for_tests` | config.blocks[sectors].keys[6] | bool; true; -; - | both | audit | no | - | - | Advanced: sectors |
| `sectors.min_local_face_points` | config.blocks[sectors].keys[7] | int; 30; [1, inf); count | both | audit | no | - | - | Advanced: sectors |
| `sectors.min_sector_face_points` | config.blocks[sectors].keys[8] | int; 20; [1, inf); count | both | audit | no | - | - | Advanced: sectors |
| `sectors.min_window_points` | config.blocks[sectors].keys[9] | int; 30; [1, inf); count | both | audit | no | - | - | Advanced: sectors |
| `sectors.swing_min_dip_deg` | config.blocks[sectors].keys[10] | float; 15.0; [0.0, 90.0); deg | both | audit | no | - | - | Advanced: sectors |
| `sectors.swing_min_windows` | config.blocks[sectors].keys[11] | int; 3; [1, inf); count | both | audit | no | - | - | Advanced: sectors |
| `sectors.centreline_points_per_bin` | config.blocks[sectors].keys[12] | int; 5; [1, inf); count | both | audit | no | - | - | Advanced: sectors |
| `sectors.centreline_smoothing_passes` | config.blocks[sectors].keys[13] | int; 2; [0, inf); count | both | audit | no | - | - | Advanced: sectors |
| `stereonet.density_kappa` | config.blocks[stereonet].keys[0] | float; 60.0; -; - | both | audit | no | - | - | Advanced: stereonet |
| `stereonet.density_grid` | config.blocks[stereonet].keys[1] | int; 220; -; count | both | audit | no | - | - | Advanced: stereonet |
| `stereonet.n_contours` | config.blocks[stereonet].keys[2] | int; 8; -; count | both | audit | no | - | - | Advanced: stereonet |
| `stereonet.length_weighted` | config.blocks[stereonet].keys[3] | bool; true; -; - | both | audit | stereonet_length_weighted | yes | - | Advanced: stereonet |
| `stereonet.exclude_duplicates` | config.blocks[stereonet].keys[4] | bool; true; -; - | both | audit | no | - | - | Advanced: stereonet |
| `stereonet.min_chain_length_m` | config.blocks[stereonet].keys[5] | float; 0.0; -; m | legacy | audit | stereonet_min_chain_length_m | yes | form only [0, None] | Legacy |
| `stereonet.min_length_spacing_mult` | config.blocks[stereonet].keys[6] | float; 3.5; -; x spacing | legacy | audit | no | - | - | Legacy |
| `stereonet.display_friction_deg` | config.blocks[stereonet].keys[7] | Optional[float]; null; (0.0, 90.0); deg | both | audit | no | - | - | not exposed (alias) |
| `stereonet.exclude_sets` | config.blocks[stereonet].keys[8] | tuple; []; elements: [-1] (exclude nothing) or entries {id, d...; deg | both | audit | stereonet_exclude_sets, stereonet_ask_exclusion | yes (empty = []) | - | Frequently used |
| `stereonet.wedge_edge_categories` | config.blocks[stereonet].keys[9] | tuple; ["joint-joint", "joint-face", "face-f...; choices ["joint-joint", "joint-face", "face-f...; - | both | audit | stereonet_cat_jj, stereonet_cat_jf, stereonet_cat_ff, stereonet_cat_ju, stereonet_cat_fu, stereonet_cat_uu | yes | - | Frequently used |
| `stereonet.face_override_dip_dipdir` | config.blocks[stereonet].keys[10] | Optional[tuple]; null; -; deg | both | audit | stereonet_face_override_dip_dipdir | yes | - | Advanced: stereonet |
| `stereonet.toppling_strike_window_deg` | config.blocks[stereonet].keys[11] | float; 30.0; (0.0, 180.0]; deg | both | audit | stereonet_toppling_strike_window_deg | yes | yes | Advanced: stereonet |
| `stereonet.planar_dipdir_window_deg` | config.blocks[stereonet].keys[12] | float; 30.0; (0.0, 180.0]; deg | both | audit | stereonet_planar_dipdir_window_deg | yes | yes | Advanced: stereonet |
| `stereonet.hinge_max_plunge_deg` | config.blocks[stereonet].keys[13] | float; 20.0; [0.0, 90.0]; deg | both | audit | stereonet_hinge_max_plunge_deg | yes | yes | Advanced: stereonet |
| `stereonet.hinge_strike_window_deg` | config.blocks[stereonet].keys[14] | float; 30.0; (0.0, 180.0]; deg | both | audit | stereonet_hinge_strike_window_deg | yes | yes | Advanced: stereonet |
| `stereonet.dpi` | config.blocks[stereonet].keys[15] | int; 300; -; count | both | audit | stereonet_dpi | yes | form only [50, None] | Advanced: stereonet |
| `stereonet.save_pdf` | config.blocks[stereonet].keys[16] | bool; true; -; - | both | audit | stereonet_save_pdf | yes | - | Advanced: stereonet |
| `stereonet.per_sector_figures` | config.blocks[stereonet].keys[17] | bool; true; -; - | both | audit | no | - | - | Advanced: stereonet |
| `stereonet.save_individual_panels` | config.blocks[stereonet].keys[18] | bool; true; -; - | both | audit | no | - | - | Advanced: stereonet |
| `kinematics.legacy_mode` | config.blocks[kinematics].keys[0] | bool; false; -; - | both | audit | kinematics_legacy_mode | yes | - | Legacy (switch, mode both) |
| `kinematics.allow_legacy_kinematics` | config.blocks[kinematics].keys[1] | bool; false; -; - | legacy | audit | kinematics_allow_legacy_kinematics | yes | - | Legacy |
| `kinematics.face_side_margin_deg` | config.blocks[kinematics].keys[2] | float; 1.0; [0.0, 90.0); deg | default | audit | kinematics_face_side_margin_deg | yes | yes | Advanced: kinematics |
| `kinematics.face_parallel_candidate_deg` | config.blocks[kinematics].keys[3] | float; 20.0; [0.0, 90.0); deg | default | audit | kinematics_face_parallel_candidate_deg | yes | yes | Advanced: kinematics |
| `kinematics.friction_deg` | config.blocks[kinematics].keys[4] | Optional[float]; null; (0.0, 90.0); deg | both | audit | kinematics_friction_deg | NO: form 34.0 | yes | Frequently used |
| `kinematics.slenderness_gap_floor_m` | config.blocks[kinematics].keys[5] | float; 0.05; [0.0, inf); m | both | audit | no | - | - | Advanced: kinematics |
| `kinematics.slenderness_min_facets` | config.blocks[kinematics].keys[6] | int; 3; [2, inf); count | both | audit | no | - | - | Advanced: kinematics |
| `kinematics.back_analysis_alpha` | config.blocks[kinematics].keys[7] | float; 0.05; (0.0, 1.0); ratio | both | audit | no | - | - | Advanced: kinematics |
| `kinematics.wedge_min_dihedral_deg` | config.blocks[kinematics].keys[8] | float; 20.0; [0.0, 90.0]; deg | default | audit | kinematics_wedge_min_dihedral_deg | yes | yes | Advanced: kinematics |
| `kinematics.wedge_intersection_tolerance_deg` | config.blocks[kinematics].keys[9] | float; 10.0; (0.0, 90.0]; deg | default | audit | kinematics_wedge_intersection_tolerance_deg | yes | yes | Advanced: kinematics |
| `kinematics.local_face_fallback` | config.blocks[kinematics].keys[10] | str; "none"; choices ["none", "global"]; - | default | audit | kinematics_local_face_fallback | yes | - | Advanced: kinematics |
| `kinematics.vertical_ambiguity_margin_deg` | config.blocks[kinematics].keys[11] | float; 1.0; [0.0, 90.0); deg | default | audit | kinematics_vertical_ambiguity_margin_deg | yes | yes | Advanced: kinematics |
| `kinematics.declared_joint_families` | config.blocks[kinematics].keys[12] | tuple; []; elements: a list of entries {id, dip, dip_directio...; deg | default | audit | kinematics_declared_joint_families | yes (empty = []) | - | Advanced: kinematics |
| `kinematics.face_surface_families` | config.blocks[kinematics].keys[13] | tuple; []; elements: a list of entries {id, dip, dip_directio...; deg | default | audit | kinematics_face_surface_families | yes (empty = []) | - | Advanced: kinematics |
| `kinematics.interactive_role_tolerance_deg` | config.blocks[kinematics].keys[14] | float; 10.0; (0.0, 90.0); deg | default | R-1 | kinematics_interactive_role_tolerance_deg | yes | yes | Advanced: kinematics |
| `kinematics.all_sets_are_joints` | config.blocks[kinematics].keys[15] | bool; false; -; - | default | F-1 | no | - | - | Frequently used |
| `kinematics.set_probability` | config.blocks[kinematics].keys[16] | bool; true; -; - | default | F-2 | no | - | - | Frequently used |
| `kinematics.set_probability_min_facets` | config.blocks[kinematics].keys[17] | int; 10; [3, inf); count | default | F-2 | no | - | - | Advanced: kinematics |
| `kinematics.set_probability_n_theta` | config.blocks[kinematics].keys[18] | int; 400; [50, 2000]; count | default | F-2 | no | - | - | Advanced: kinematics |
| `kinematics.set_probability_n_azimuth` | config.blocks[kinematics].keys[19] | int; 360; [36, 3600]; count | default | F-2 | no | - | - | Advanced: kinematics |
| `kinematics.direct_toppling` | config.blocks[kinematics].keys[20] | bool; true; -; - | default | F-3 | no | - | - | Frequently used |
| `kinematics.direct_toppling_lateral_deg` | config.blocks[kinematics].keys[21] | Optional[float]; null; (0.0, 90.0); deg | default | F-3 | no | - | - | Advanced: kinematics |
| `hazard.grid_cell_m` | config.blocks[hazard].keys[0] | float; 2.0; (0, inf); m | both | audit | hazard_grid_cell_m | yes | yes | Frequently used |
| `hazard.grid_modes` | config.blocks[hazard].keys[1] | tuple; ["face", "plan"]; choices ["face", "plan"]; - | both | audit | hazard_grid_mode_face, hazard_grid_mode_plan | yes | - | Advanced: hazard |
| `hazard.min_cell_points` | config.blocks[hazard].keys[2] | int; 25; [1, inf); count | both | audit | hazard_min_cell_points | yes | yes | Advanced: hazard |
| `hazard.min_cell_resultant` | config.blocks[hazard].keys[3] | float; 0.2; (0, 1]; ratio | both | audit | hazard_min_cell_resultant | yes | yes | Advanced: hazard |
| `hazard.set_spacing_gap_floor_m` | config.blocks[hazard].keys[4] | float; 0.05; [0, inf); m | default | audit | hazard_set_spacing_gap_floor_m | yes | yes | Advanced: hazard |
| `hazard.set_spacing_min_facets` | config.blocks[hazard].keys[5] | int; 3; [2, inf); count | default | audit | hazard_set_spacing_min_facets | yes | yes | Advanced: hazard |
| `hazard.min_chain_length_m` | config.blocks[hazard].keys[6] | Optional[float]; null; [0, inf); m | legacy | audit | no | - | - | Legacy |
| `hazard.friction_sweep_deg` | config.blocks[hazard].keys[7] | tuple; [25.0, 30.0, 35.0, 40.0]; (0, 90); deg | legacy | audit | no | - | - | Legacy |
| `hazard.toppling_strike_window_deg` | config.blocks[hazard].keys[8] | float; 30.0; (0, 180]; deg | legacy | audit | no | - | - | Legacy |
| `hazard.toppling_phi_deg` | config.blocks[hazard].keys[9] | float; 30.0; (0, 90); deg | legacy | audit | no | - | - | Legacy |
| `hazard.dpi` | config.blocks[hazard].keys[10] | int; 300; [1, inf); count | both | audit | hazard_dpi | yes | yes | Advanced: hazard |
| `hazard.save_pdf` | config.blocks[hazard].keys[11] | bool; true; -; - | both | audit | hazard_save_pdf | yes | - | Advanced: hazard |
| `hazard.legacy_mode` | config.blocks[hazard].keys[12] | bool; false; -; - | both | audit | hazard_legacy_mode | yes | - | Legacy (switch, mode both) |
| `hazard.allow_legacy_hazard` | config.blocks[hazard].keys[13] | bool; false; -; - | legacy | audit | hazard_allow_legacy_hazard | yes | - | Legacy |
| `point_density.enabled` | config.blocks[point_density].keys[0] | bool; true; -; - | both | audit | point_density_enabled | yes | - | Advanced: point_density |
| `point_density.radius_m` | config.blocks[point_density].keys[1] | Optional[float]; null; (0, inf); m | both | audit | point_density_radius_m | yes | NO: lo: missing in form | Advanced: point_density |
| `point_density.radius_mult_spacing` | config.blocks[point_density].keys[2] | float; 30.0; (0, inf); x spacing | both | audit | point_density_radius_mult_spacing | yes | yes | Advanced: point_density |
| `point_density.kernel` | config.blocks[point_density].keys[3] | str; "tophat"; choices ["tophat", "gaussian"]; - | both | audit | point_density_kernel | yes | - | Advanced: point_density |
| `point_density.area_mode` | config.blocks[point_density].keys[4] | str; "surface"; choices ["surface", "disc"]; - | legacy | audit | no | - | - | Legacy |
| `point_density.max_query_nodes` | config.blocks[point_density].keys[5] | int; 120000; [1, inf); count | both | audit | point_density_max_query_nodes | yes | yes | Advanced: point_density |
| `stereonets.enabled` | config.blocks[stereonets].keys[0] | bool; true; -; - | both | S-1 | no | - | - | Frequently used |
| `stereonets.dpi` | config.blocks[stereonets].keys[1] | int; 600; [72, 1200]; count | both | S-1 | no | - | - | Frequently used |
| `stereonets.vector` | config.blocks[stereonets].keys[2] | bool; false; -; - | both | S-1 | no | - | - | Advanced: stereonets |
| `stereonets.color_scale` | config.blocks[stereonets].keys[3] | str; "linear"; choices ["linear", "log"]; - | both | S-1 | no | - | - | Advanced: stereonets |
| `stereonets.counting_area_pct` | config.blocks[stereonets].keys[4] | float; 1.0; [0.1, 5.0]; - | both | S-1 | no | - | - | Advanced: stereonets |
| `stereonets.min_points_per_set` | config.blocks[stereonets].keys[5] | int; 30; [3, inf); count | both | S-1 | no | - | - | Advanced: stereonets |
| `stereonets.min_clean_points_per_facet` | config.blocks[stereonets].keys[6] | Optional[int]; null; [3, inf); count | both | S-1 | no | - | - | Advanced: stereonets |
| `stereonets.dips_export` | config.blocks[stereonets].keys[7] | bool; true; -; - | both | S-1 | no | - | - | Advanced: stereonets |
| `stereonets.dips_max_points` | config.blocks[stereonets].keys[8] | int; 100000; [0, inf); count | both | S-1 | no | - | - | Advanced: stereonets |
| `progress.heartbeat_s` | config.blocks[progress].keys[0] | float; 10.0; [0.0, inf); s | both | F-1 | no | - | - | adapter-owned |
| `progress.console` | config.blocks[progress].keys[1] | str; "auto"; choices ["auto", "always", "never"]; - | both | F-1 | no | - | - | adapter-owned |
| `progress.file` | config.blocks[progress].keys[2] | bool; true; -; - | both | F-1 | no | - | - | adapter-owned |

**`facets.verify_input_normals` (`config.blocks[facets].keys[2]`).** Its meaning is "Deprecated and not read; any value
other than true stops 03_facets", and stage rule S1 (`config.stage_rules[0]`) says the same. A frequently-used checkbox for
it has exactly one effect when unticked: it stops stage 03 with "facets.verify_input_normals is deprecated; use …". It
should not be shown. Showing it read-only buys nothing. The briefing line should become `facets.use_input_normals` alone,
plus `facets.input_normal_orientation` (pipeline / preserve) when "Use the cloud's normals" is ticked; the form already gates
that field on it.

### 2.4 The 35 cross-field rules against the adapter's gates and the form's `visible_when`

The adapter enforces rules three ways: `_GATES` (a field that is not live is not written; it mirrors `visible_when`), its
own checks (`AdapterError`), and the preset values. "Missing" means the strict loader is the only check, so the user sees
its message after launch, before any run folder exists (`config.notes[16]`).

| rule (`config.cross_field_rules[i]`) | keys | plug 1.3.1 | form can express it? |
|---|---|---|---|
| X1 alias + canonical both given | 3 alias pairs | mirrored by construction: no alias is ever written (`RETIRED_CONFIG_KEYS`) | n/a |
| X2, X3 integer `max_neighbors` vs `rg_knn` + 1 / `max_neighbors_ceiling` | facets | **missing** (`_parse_max_neighbors` checks > 0 only) | no: a comparison between two fields; needs an adapter check |
| X4, X7, X19, X22, X23 a legacy value needs its waiver | legacy pairs | mirrored by the Legacy preset values only; both fields are editable under Legacy, so unticking the waiver is caught by the loader | partly: the adapter can write the waiver whenever the switch is on (as it already does for `legacy_up`) |
| X5 `legacy_up` needs `allow_legacy_up` | orientation | **mirrored**: the adapter writes the waiver with `legacy_up` | - |
| X6 `em_max_starts` ≥ `em_min_starts`; X14 `kmeans_n_init_max` ≥ `min`; X12 `k_min` ≤ `k_max` | joint_sets | **missing** | no (two-field comparison); adapter check |
| X8 `downstream_source` ∈ `methods` | joint_sets | **mirrored**: `resolve_downstream_source` (auto = first ticked; explicit unticked → message) | - |
| X9 legacy single start ⇒ methods only watson; X13 ⇒ `k_min` 1 | joint_sets | X9 mirrored (methods hidden under Legacy → default `["watson"]`); **X13 missing** (`k_min` stays editable under Legacy) | X13: yes, gate `k_min` on the preset too |
| X10, X11 `k_mode` fixed ↔ `fixed_k` | joint_sets | **mirrored** (`_GATES` + `_parse_fixed_k`) | - |
| X15-X18 the `adopt` forms vs methods / downstream / criteria / k_mode | joint_sets | **missing**: `parse_adopt` checks the syntax only | no (value-dependent across fields); adapter check |
| X20 `all_sets_are_joints` + non-empty `face_surface_families` | kinematics | n/a today (no field) | **yes**: `face_surface_families` `visible_when all_sets_are_joints = false` |
| X21 `all_sets_are_joints` under `kinematics.legacy_mode`; X24 `fit_on` clean under any legacy switch | kinematics, joint_sets | n/a today | **yes**: both Audited-only (`visible_when preset = audited`) |
| X25 `convexity.estimator` facet_centroid needs its waiver | convexity | **missing** | partly: write the waiver with the estimator, or show it only when the estimator is facet_centroid (`visible_when` on a choice value) |
| X26 `sectors.use_local_face_for_tests` false only under kinematics legacy | sectors | not in the form | yes: Legacy-only field |
| X27, X28, X31 categories / exclusions / families under kinematics legacy | stereonet, kinematics | **mirrored**: those fields are Audited-only | - |
| X29 an integer exclusion other than -1 outside legacy | stereonet | **mirrored**: `parse_records` requires `id dip dipdir tolerance`; `[-1]` comes from "ask about exclusions" | - |
| X30 `friction_deg` + `display_friction_deg` | kinematics | **mirrored**: the alias is never written | - |
| X32 `point_density.radius_m` 0 only under hazard legacy | point_density | mirrored, more strictly (`> 0` always) | - |
| X33 hazard spacing keys under hazard legacy | hazard | **mirrored**: those fields are Audited-only | - |
| X34 with `kinematics.direct_toppling` true (the default; no field), `legacy_mode` false and `direct_toppling_lateral_deg` null, `stereonet.planar_dipdir_window_deg` must be below 90 | kinematics, stereonet | **new gap**: the form allows `stereonet_planar_dipdir_window_deg` up to 180 (`params_run.json`, min 0.01, max 180), so 90..180 now passes the form and is refused by the loader | yes, while `direct_toppling` has no field: lower the form max below 90; once `direct_toppling` and `lateral_deg` are fields, an adapter check (three fields) |
| A1 (application) `facets.joint_set_fixed_k` alias sets `k_mode` | facets, joint_sets | n/a (alias never written) | - |

Stage rules (`config.stage_rules`, 29), in groups:

- **S1** (deprecated `verify_input_normals`): see the note after 2.3.
- **S2** (reference null stops 03): mirrored by `EMPTY_REFERENCE_MESSAGE`.
- **S3a** (a Watson adopt form, `selected_valid` or `{"K": N}`, with a downstream source other than watson, stops 03):
  **missing**. The loader accepts it and the run stops at 03; the adapter does not check it.
- **S3b, S3c** (adopt K / criterion that this run does not produce): data-dependent, not checkable before the run.
- **S3d** (`--yes` + `adopt` null + unresolved): the adapter checks only the spherical-K-means case (`BATCH_KMEANS_MESSAGE`).
  For Watson and GMM the run stops after stage 03.
- **S4, S4b, S5** (legacy-only hazard / point-density / stereonet keys present under a default stage): mirrored. Those keys
  are in `RETIRED_CONFIG_KEYS`, or not in the form.
- **S6a** (one set id in both family lists): checkable before launch, **missing**. S6b-S6d are data-dependent.
- **S7a-S7m**: the waivers are re-read from this run's own `config_used.json`. They are satisfied because the adapter writes
  the waiver and its switch in the same file. S7g-S7j are data-dependent.
- **S8a-S8c**: reachable only with a config built in code. Not applicable.

### 2.5 The six retired keys against `RETIRED_CONFIG_KEYS`

| JSON (`config.retired_keys[i]`) | kind | in `RETIRED_CONFIG_KEYS`? | effect |
|---|---|---|---|
| `joint_sets.em_restarts` | refused | **no** | never written (no field), but the test that scans every built config would not catch it |
| `joint_sets.allow_provisional_sets` | refused | yes | - |
| `joint_sets.kmeans` | refused | **no** | as `em_restarts` |
| `kinematics.allow_unverified_outward` | deprecated alias of `orientation.allow_unverified_outward` | **no** | the adapter writes the canonical key; add the alias to the blocklist |
| `facets.joint_set_max_k` | deprecated alias of `joint_sets.k_max` | yes | - |
| `facets.joint_set_fixed_k` | deprecated alias of `joint_sets.fixed_k` | yes | - |

`RETIRED_CONFIG_KEYS` also lists keys the JSON does not call retired but which must still never be written by a default
form: `stereonet.display_friction_deg` (alias, X30), `stereonet.min_chain_length_m` (S5, allowed under Legacy),
`hazard.friction_sweep_deg`, `hazard.toppling_phi_deg`, `point_density.area_mode` (S4, S4b) and `assume_yes`. Keep them.
Add `hazard.toppling_strike_window_deg` and a non-null `hazard.min_chain_length_m`: S4 lists both, and neither has a field
today.

### 2.6 The example configs and the two preset tests

Both example files changed since `dd806ff` (`git diff dd806ff d338a77 -- configs/`):

- `default_example.json` adds `joint_sets.fit_on: "clean"`, `kinematics.all_sets_are_joints: false`,
  `set_probability: true`, `direct_toppling: true` and `stereonets.enabled: true`.
- `legacy_reproduction.json` adds `stereonets.enabled: false`.
- `configs/README.md` documents each one.

The two preset-equivalence tests fail (1.1). Only `fit_on` changes the run. The Audited preset must gain
`joint_sets.fit_on: clean`, and the Legacy preset must gain `stereonets.enabled: false`, before those tests can pass.
`presets_run.json` is generated by `gen_params.py`, so the change belongs in its table.

### 2.7 Mohammad's working set, through the strict loader

The set: `joint_sets.fit_on` clean, the three methods, `kinematics.all_sets_are_joints` true, the six edge categories,
`kinematics.friction_deg` 34, `edges.min_chain_length_m` 0.4.

- The form can express four of the six: the three method ticks, the six category ticks (the default), friction 34 and
  min chain length 0.4. It has **no field** for `fit_on` or `all_sets_are_joints`.
- The adapter-built config (reference point, `adopt` selected_valid) is **accepted** by `PipelineConfig.from_json`.
- With the two missing keys added by hand it is **accepted**. The loaded values: `fit_on=clean`,
  `methods=('watson','spherical_kmeans','gmm')`, `all_sets_are_joints=True`, all six categories, `friction=34.0`,
  `min_chain=0.4`, `downstream=watson`, `adopt=selected_valid`.
- Adding one `face_surface_families` entry is **refused** (X20):

  ```
  kinematics.all_sets_are_joints: true cannot be combined with a non-empty kinematics.face_surface_families (the rule gives every face-parallel candidate the role j; a declared face surface contradicts it).
  (no value from this file was applied)
  ```

- Adding `kinematics.legacy_mode` + its waiver is **refused** with three lines in one `SystemExit`, which shows the loader
  lists every error:

  ```
  kinematics.all_sets_are_joints is a default-mode key: kinematics.legacy_mode keeps the published set exclusion and has no roles.
  joint_sets.fit_on: 'clean' is refused under a legacy mode (kinematics.legacy_mode): a legacy mode reproduces the published method; remove the legacy keys or use fit_on 'all'.
  stereonet.wedge_edge_categories: ['joint-unresolved', 'face-unresolved', 'unresolved-unresolved'] are default-mode (U6 M6b role) categories; kinematics.legacy_mode has only joint-joint, joint-face, face-face.
  ```

## 3. Generating the form from the JSON

### 3.1 What the JSON already gives, per key (`config.blocks[*].keys[*]`)

| need of a form field | JSON field | enough? |
|---|---|---|
| config path, block | `path`, `block`, `key` | yes |
| type, nullability | `type` (`int`, `float`, `bool`, `str`, `tuple`, `Optional[...]`, `Union[str, int]`), `nullable` | yes, once mapped to the shell's types |
| default | `default` | yes |
| choices | `choices`, plus `choice_with` (a choice that needs another key, e.g. `legacy_up` needs `orientation.allow_legacy_up`) | yes |
| bounds | `range` {`lo`, `lo_closed`, `hi`, `hi_closed`, `integer`, `applies_to`} | yes; open bounds need the inclusive-min rule (G1 ε convention) |
| list / record element syntax | `elements` (text), `examples.valid` / `examples.invalid` | the syntax yes, a widget no |
| unit | `unit` (`deg`, `m`, `count`, `-`, …) | yes |
| help text | `meaning` (one sentence) | yes, as help; too long for a label |
| mode | `applies.mode` (both / default / legacy), `applies.switch` (the controlling key) | yes for the Legacy group; not a `visible_when` by itself |
| provenance | `introduced`, `rule_source`, `recorded_at_default`, `presence_sensitive` | yes (presence-sensitive keys must not be written at their default: S4, S4b) |
| cross-field rules | `config.cross_field_rules[*]` with `probe` / `more_probes` | as test vectors, yes; as form logic, no |

### 3.2 What it lacks

- **labels** of at most 28 characters: `meaning` is a sentence. G3c's 116 short labels are hand-made.
- **placement**: Frequently used / Advanced group / Legacy / adapter-owned / hidden. There is no "frequently used" notion.
- **order** within a group.
- **`visible_when`**: the single-controller rules of schema v2, e.g. `fixed_k` only under `k_mode` fixed, the input-normal
  options only when "use the cloud's normals" is ticked, `face_surface_families` hidden under `all_sets_are_joints`.
  `applies.switch` names the legacy switch, not a form controller.
- **widgets** for tuple and record keys: tick boxes in the pipeline's order (`joint_sets.methods`, `criteria`,
  `stereonet.wedge_edge_categories`, `hazard.grid_modes`); record rows (`stereonet.exclude_sets`, both family lists);
  the point-or-direction widget (`orientation.reference`); `orientation.rotation`; `stereonet.face_override_dip_dipdir`.
- **choice labels** and the form's own virtual choices (`downstream_source` "auto", the preset).
- **presets**: they live in `configs/default_example.json` and `configs/legacy_reproduction.json`, not in the JSON.
- **the redo field** and the command-line fields (`to_stage`, `tag`, `batch_yes`).

### 3.3 Proposed generator

`engines/geohazard/tools/gen_params.py` keeps its role and its tests. Its hand-written field table, about 600 lines today,
is replaced by two inputs:

1. **the JSON**: `<pipeline>/docs/engine_interface.json`, read at generation time from the checked-out pipeline.
   Type, default, choices, bounds, unit, help and mode come from it, and are never retyped.
2. **an overlay**: `engines/geohazard/form_overlay.json`, hand-written and small. One entry per path that needs anything
   the JSON lacks: `label`, `place` (frequent / advanced / legacy / adapter / hidden), `order`, `visible_when`, `widget`,
   `choice_labels`, an optional help prefix, and an optional bound override with its reason. A short `defaults` section
   sets the rules for keys without an entry: Advanced, block group, label derived from the key and checked against the
   28-character limit, so an unplaced new key is impossible.

The generator **refuses**:

- a schema other than `engine-interface-1`;
- an overlay path the JSON does not know;
- a JSON key with no placement after the defaults;
- a label over 28 characters;
- a `visible_when` controller that is not a field.

Presets are built from the two example files plus the overlay's preset metadata: label, description, warning.
`params_run.json`, `params_redo.json` and `presets_run.json` stay committed outputs, byte-identical to the generator's
output (the G3d test).

Tests:

- **every field path the adapter uses exists in the JSON**: `_CONFIG_MAP`, `_LEGACY_CONFIG_MAP`, the built keys and the
  gate controllers. This replaces the `config.py` dataclass test.
- **`schema == "engine-interface-1"` or refuse**, in the generator and in the adapter.
- **the JSON's own examples as vectors**: each `examples.valid` value, typed into its widget's text form, parses back to
  the same JSON value. Each `examples.invalid` value is refused by the adapter or by the loader.
- **the rules' probes**: for every cross-field rule the adapter claims to mirror (2.4), its `probe` is refused before launch.
- the existing byte-for-byte generator test.

### 3.4 At run time

Recommendation: the adapter reads the checked-out pipeline's committed `docs/engine_interface.json`. It does not call
`python -m geohazard_pipeline.tools.interface`.

- **Why not call the tool:** it imports the whole package, takes seconds, and stamps the checkout's commit. The pipeline's
  UI-1 no-drift suite already keeps the committed JSON equal to the code (commit message of `d338a77`).
- **What the adapter does with it, before launch:** it checks `schema`, refuses any path it would write that is not in
  `config` (a drift guard), and takes the prompt anchors and decision points for driven mode (section 4).
- **File missing, or schema unknown:** the adapter stops with exit 2 and `adapter_error.txt` naming the pipeline commit
  and what it found, e.g. "../geohazard-pipeline at <commit> has no docs/engine_interface.json (or schema <x>); this
  plug speaks engine-interface-1". No fallback: the form and the prompt policy would be guesses.
- **`commit` and `versions.commit`** are recorded in the run record for provenance only, never compared. They name the
  parent commit (section 0).

## 4. The 23 prompts

### 4.1 Table (from `prompts[*]`)

The policy classes:

- **(a) from the form.** The prompt has a pre-answer key. The adapter writes that key **explicitly**, even at its default,
  and the driver answers Enter.
- **(b) input check.** A data-dependent confirmation without a key: a small dialog shows the engine's proposal.
- **(c) decision panel.** Never answered automatically.
- **(d) unknown.** The driver stops feeding stdin, shows the console and lets the user type.

| id | entry | stage | anchor | accepted answers | Enter | pre-answer keys | suppressing values | under --yes | policy class |
|---|---|---|---|---|---|---|---|---|---|
| `01.mapping_accept` | prompts[0] | 01_ingest | `Accept mapping? [y = accept / e = edit / q = quit] ` | 'y', 'e', 'q' | unusable (no default) | - | - | default_or_fail_closed: --yes: required role(s)  | (b) input check |
| `01.mapping_index` | prompts[1] | 01_ingest | `'-'=none): ` | '', '-', '<int 0..n_columns-1>' | keeps the current index | - | - | not_reached | (b) input check |
| `01.spacing` | prompts[2] | 01_ingest | `spacing-relative parameters? [enter = yes / type value in...` | '', '<number, ratio to the measured median in [0.5, 2]>',... | uses the measured median spacing | - | - | default | (b) input check |
| `01.spacing_confirm` | prompts[3] | 01_ingest | `Confirm this out-of-band spacing? ` | 'YES', '<the same number retyped>', '<anything else>' | not confirmed: 01.spacing is asked again (one o... | - | - | not_reached | (b) input check |
| `02.crs_las_trust` | prompts[4] | 02_orientation | `Trust this CRS (grid north = +Y)? [y/n] ` | 'y / yes', 'n / no' | unusable (no default) | - | - | default | (b) input check |
| `02.crs_magnitude_confirm` | prompts[5] | 02_orientation | `Confirm the cloud is projected (grid north = +Y)? [y/n] ` | 'y / yes', 'n / no' | unusable (no default) | - | {"path": "orientation.candidate_crs", "value": []} | default | (b) input check |
| `02.local_frame_choice` | prompts[6] | 02_orientation | `choice: ` | '1', '2', '3' | unusable (no default) | orientation.rotation | {"path": "orientation.rotation", "value": {"angle_deg": 0.0, "pivot": "centro... | fail_closed: orientation unresolved and --yes set: stopping (by design). | (a) from the form |
| `02.rotation_angle` | prompts[7] | 02_orientation | `angle (deg, clockwise from +Y to north): ` | '<number in degrees>' | unguarded: float('') raises ValueError (no defa... | orientation.rotation | {"path": "orientation.rotation", "value": {"angle_deg": 0.0, "pivot": "centro... | not_reached | (a) from the form |
| `03.normal_radius` | prompts[8] | 03_facets | `Use this radius? [enter = yes / type value in metres]: ` | '', '<number in metres>' | uses the proposed radius facets.normal_radius_m... | facets.normal_radius_mult | - | default | (a) from the form |
| `03.normals_source` | prompts[9] | 03_facets | `Which normals? [u / use_input / c / computed` | 'u / use_input', 'c / computed' | the config value (u for true, c for false) when... | facets.use_input_normals | - | default | (a) from the form |
| `03.flip_normals` | prompts[10] | 03_facets | `Invert ALL normals? Only say yes if a previous export sho...` | 'y / yes', 'n / no' | n when the config file gives facets.flip_normal... | facets.flip_normals | {"path": "facets.flip_normals", "value": true} | default | (a) from the form |
| `03.joint_set_review` | prompts[11] | 03_facets | `[enter = accept \| k N = refit with N sets \| ` | '', 'k N', 'm i,j,...', 'u', '<method> K', 'accept' | accepts the model shown; unusable when no model... | joint_sets.adopt, joint_sets.downstream_source | - | default_or_fail_closed: no operator decision (--yes): no model would be adopted. | (c) decision panel: joint_set_review |
| `03.adoption_confirmation` | prompts[12] | 03_facets | `[s = save and continue \| b = back to the review \| q = qui...` | 's', 'b', 'q' | unusable (no default) | - | {"path": "joint_sets.em_mode", "value": "legacy_single_start"}; {"path": "joi... | not_reached | (c) decision panel: joint_set_review |
| `04.legacy_normal_radius` | prompts[13] | 04_edges | `normal radius used by 03_facets, in metres ` | '<number in metres, finite and > 0>' | stops: SystemExit '04_edges: cannot recover the... | edges.legacy_normal_radius_m | {"path": "edges.legacy_normal_radius_m", "value": 0.05} | fail_closed: 04_edges: cannot recover the S2 normal radius. | (a) from the form |
| `05.face_adopt` | prompts[14] | 05_stereonet | `f = flip 180 deg \| 'dip,dipdir' = manual]: ` | '', '2', '3', 'f', 'dip,dipdir' | adopts [1] | stereonet.face_override_dip_dipdir | {"path": "stereonet.face_override_dip_dipdir", "value": [75.0, 200.0]} | default | (a) from the form |
| `05.candidate_role` | prompts[15] | 05_stereonet | `deg from the face): role? [j = joint family / ` | 'j', 'f', 'u', '', 'x' | same as u (role_unresolved) | kinematics.declared_joint_families, kinematics.face_surface_families, stereonet.exclude_sets, kinematics.all_sets_are_joints | {"path": "kinematics.all_sets_are_joints", "value": true} | default_or_fail_closed: 05_stereonet: face-parallel candidate set(s) without a de... | (c) decision panel: role_question |
| `05.role_justification` | prompts[16] | 05_stereonet | `(one line; Enter = none): ` | '<free text, one line>' | records justification null | - | {"path": "kinematics.all_sets_are_joints", "value": true} | not_reached | (c) decision panel: role_question |
| `05.legacy_exclusion` | prompts[17] | 05_stereonet | `Exclude which sets from the kinematic tests? ` | '', 'none / -1', '<comma list of set ids>' | excludes the proposed sets | stereonet.exclude_sets | {"path": "stereonet.exclude_sets", "value": [-1]} | default | (a) from the form |
| `05.friction` | prompts[18] | 05_stereonet | `Friction angle phi for all kinematic tests ` | '', '<number strictly between 0 and 90>' | uses kinematics.friction_deg, else stereonet.di... | kinematics.friction_deg, stereonet.display_friction_deg | - | default | (a) from the form |
| `05.legacy_min_chain_length` | prompts[19] | 05_stereonet | `Use this minimum length? ` | '', '0', '<number in metres>' | uses the suggested minimum stereonet.min_length... | stereonet.min_chain_length_m, stereonet.min_length_spacing_mult | {"path": "stereonet.min_chain_length_m", "value": 0.4} | default | (a) from the form |
| `05.legacy_edge_categories` | prompts[20] | 05_stereonet | `Categories for the kinematic analysis? ` | '2', '3', '<anything else>' | joint-joint only | - | {"path": "stereonet.exclude_sets", "value": [-1]} | default | (a) kept from being asked by a form value |
| `06.point_radius` | prompts[21] | 06_hazard | `m / 0 = skip / ` | '', '<number <= 0>', '<number > 0 in metres>' | uses point_density.radius_m, else point_density... | point_density.radius_m, point_density.radius_mult_spacing | {"path": "point_density.enabled", "value": false} | default | (a) from the form |
| `06.legacy_point_radius` | prompts[22] | 06_hazard | `m / 0 = skip / ` | '', '<number <= 0>', '<number > 0 in metres>' | uses point_density.radius_m, else point_density... | point_density.radius_m, point_density.radius_mult_spacing | {"path": "point_density.enabled", "value": false} | default | (a) from the form |

Counts: (a) 13, of which `05.legacy_edge_categories` has no pre-answer key but is suppressed by `stereonet.exclude_sets` `[-1]`;
(b) 6 entries forming three dialogs (01 mapping with its index follow-up, 01 spacing with its confirmation, 02 CRS with the
LAS-trust and magnitude questions); (c) 4 entries forming two panels; (d) **none at `d338a77`**. (d) stays as the fallback for
any unterminated line that matches no anchor of the JSON the adapter read.

Notes that change the policy:

- **Enter is usable only when the config file gives the key**, for `03.normals_source` and `03.flip_normals` ("the config
  value … when the config file gives facets.use_input_normals; otherwise unusable", `prompts[9].enter`, `prompts[10].enter`).
  The measured run showed `enter = c (config facets.use_input_normals = false)` because the driver's config gave the key.
  The adapter must therefore write every pre-answer key of an (a) prompt, never leave it to the dataclass default. This
  replaces spec 2.6's per-run `prompts_resolved.json`: the engine applies the config value itself on Enter.
- **`02.local_frame_choice` / `02.rotation_angle`** have the pre-answer key `orientation.rotation`. When the form gives
  it, the question is not asked (suppressed). When it does not, Enter is unusable and the answer is a north decision.
  It belongs in the 02 input check as its third screen: "[1] +Y IS north (I am sure) / [2] supply rotation … / [3] stop",
  printed before `choice: ` in the measured run. Typing `2` leads to `02.rotation_angle`, where an empty answer is a
  traceback (`prompts[7].enter`: "unguarded: float('') raises ValueError"), so the dialog must send a number.
- **`05.face_adopt`**: Enter adopts [1], the engine's outward-facet estimate (measured: `Adopt [1] 27.9/131.3?`). It is
  class (a) only in that the engine has a proposal. Whether to show the adopted face is open decision 4.
- **Under `--yes`** (`prompts[*].yes.kind`): 13 take the default, 5 are not reached, 3 take the default or stop
  (`default_or_fail_closed`: 01 mapping, 03 review, 05 role), and 2 stop (`fail_closed`: 02 local frame, 04 legacy radius).

### 4.2 Compared with the old analysis (22) and spec table 2.6

- **22 → 23.** The old inventory had one 06 radius prompt for both modes. The JSON splits it into `06.point_radius` (default
  06) and `06.legacy_point_radius` (legacy 06), with identical text. S-1..F-3 added **no question**.
- **Conditions changed.** `05.candidate_role` is now suppressed by `kinematics.all_sets_are_joints` true (F-1;
  `prompts[15].suppress`). Its `x` answer is offered only when `stereonet.exclude_sets` is `[]`.
- **Anchors.** The JSON's anchors replace the hand-picked ones of gap §3.1 and spec 2.6 (e.g. `Accept mapping? [y = accept /
  e = edit / q = quit] ` instead of `Accept mapping?`).
- **Policy.** Spec 2.6 answered the data-dependent questions automatically (mapping `y`, spacing Enter, CRS `y`,
  projected `y`) and made the frame menu a panel. The briefing's classes make all four a (b) input check, and the frame menu
  part of it. The spec's normals constant and `prompts_resolved.json` are obsolete (first note above). The legacy 04
  radius stays fail-closed under `--yes` and becomes (a) through `edges.legacy_normal_radius_m`.

### 4.3 Anchor uniqueness and matching

- **One shared anchor.** `06.point_radius` and `06.legacy_point_radius` share `m / 0 = skip / `, and their templates are
  identical (`  Radius? [enter = {radius_m:.2f} m / 0 = skip / value in m]: `). A driver tells them apart by the mode it
  launched: `hazard.legacy_mode` in the config it wrote (`prompts[21].mode` "default", `prompts[22].mode` "legacy"). It
  never needs to, because both take the same answer.
- **No suffix collision.** No anchor of one prompt ends the template of another.
- **12 anchors sit inside their template, not at its end** (01 spacing confirm, 03 normals source, 03 flip, 03 review,
  04 legacy radius, 05 role, 05 legacy exclusion, 05 friction, 05 legacy min length, 05 legacy categories, both 06 radius).
  Text with placeholders follows them. A driver must match `anchor in last_line`, never `last_line.endswith(anchor)`.
  13 templates carry placeholders.

### 4.4 Measured on a real piped run

Setup:

- `python -u -m geohazard_pipeline.main <FAM4> --config <ascii json> --runs-dir <scratch> --to 06_hazard --tag drive_utf8`,
  started as bare `python` from the activated environment, cwd = the pipeline root, stdin / stdout / stderr pipes.
- Config: your working set without `all_sets_are_joints`, plus `kinematics.face_parallel_candidate_deg` 60 so the role
  question is asked.
- No `--yes`. The driver detected a question as an unterminated last line with no new byte for 0.8 s that contains a JSON
  anchor, then answered.

Results:

| measurement | result |
|---|---|
| exit | 0, 158 s, `Run folder: <path>` as the last stdout line, `progress.json` `finished` |
| questions | 15 asked and answered (14 ids): 01.mapping_accept, 01.spacing, 02.crs_magnitude_confirm, 02.local_frame_choice, 03.normal_radius, 03.normals_source, 03.flip_normals, 03.joint_set_review, 03.adoption_confirmation, 05.face_adopt, 05.candidate_role ×2, 05.role_justification, 05.friction, 06.point_radius |
| unterminated last line | **every one**: the stdout buffer did not end in `\n` while the question waited, e.g. last bytes `b'| accept = adopt the selected valid K]: '`, `b'e | b = back to the review | q = quit]: '` (`environment.notes[1]`) |
| echo | the answer is not echoed on a pipe: the next output starts on the prompt's line (`choice: === [02_orientation] done in 1.9s ===`), so the UI's transcript must add the answer and a newline itself |
| non-ASCII, `PYTHONIOENCODING=utf-8` | stdout decodes as UTF-8; it carried `°` (U+00B0) and `Δ` (U+0394), in the `[S-1] Fisher K per joint set` table (`ΔK`) |
| non-ASCII, without `PYTHONIOENCODING` (locale cp1252) | the run also completed (exit 0), but the same table printed `dK` and `deg`. That is only because `edge_free_stereonets.py:833-837` catches `UnicodeEncodeError` for its own lines ("a narrow console encoding (C-24)"). No other print has that fallback: a path or an input column header with a character outside cp1252 raises `UnicodeEncodeError` (traceback, exit 1), and a character inside cp1252 (`é`, `°`) arrives as a cp1252 byte that a UTF-8 reader cannot decode (`environment.notes[6]`). |
| stderr | 608 bytes: two matplotlib `UserWarning`s ("No artists with labels found to put in legend") from `s5_hazard.py:2485` and `:2491`; no `[progress]` line (`progress.console` "auto", stderr not a terminal). Refusals (message alone) and crashes (`Traceback`) also go to stderr (`cli.exit[1]`, `[3]`). |

Note on the measurement environment: the shell this session runs in carries `PYTHONIOENCODING=utf-8:surrogateescape`. It is
not set by conda or by the user or machine environment (checked). A plain Anaconda Prompt therefore has no
`PYTHONIOENCODING`, and the cp1252 row is what a UI gets unless it sets the variable. The driver set it explicitly for the
first run and removed it for the second.

## 5. The two decision points

`decision_points[0]` = `joint_set_review` (03, prompts `03.joint_set_review` + `03.adoption_confirmation`);
`decision_points[1]` = `role_question` (05, prompts `05.candidate_role` + `05.role_justification`).

### 5.1 Proof that the evidence is on disk while the question waits

In the piped run of 4.4 the driver did three things at the first occurrence of each decision prompt:

1. It listed the native run folder.
2. It checked every `evidence_before` path, expanded over `<method>`, against the config plus the JSON defaults.
3. It waited 2 s and listed the folder again.

| decision point | expected evidence (from `evidence_before`) | present while the question waited | folder at that moment | after a 2 s pause | progress.json then |
|---|---|---|---|---|---|
| joint_set_review | 34: `manifest.json`, `03_facets/outward_orientation.json`, the 8 per-method files × 3 methods (`centres.csv`, `assignments.csv`, `per_k.csv`, `criteria.csv`, `manifest.json`, `stereonet_<m>.png`, `criteria_<m>.png`, `criteria_plot_data.json`), `comparison.csv` (two or more methods), and under `fit_on` clean `edge_free/stereonet_{all,clean,edge,comparison}.png`, `fit_edge_class.npz`, `clean_facets.csv`, `manifest.json` (the 4 `.pdf` need `stereonets.vector` true: not expected) | **34 of 34** | 44 files | unchanged | `state: running`, `stage: 03_facets`, `task: "joint sets"` (the last task, still shown while the question waits) |
| role_question | 16: `manifest.json`, `03_facets/joint_sets.csv`, `facets.csv`, `outward_orientation.json`, `stereonet_<m>.png` and `centres.csv` × 3, `edge_free/stereonet_comparison.png`, `edge_free/clean_facets.csv`, `04_edges/edges.csv`, `chains.csv`, `analysis/stereonets/stereonet_comparison.png`, `fisher_facets.csv` (both need `stereonets.enabled` and a 04 computed in this invocation) | **16 of 16** | 70 files | unchanged | `state: running`, `stage: 05_stereonet`, `task: null` |

### 5.2 The joint-set panel

**Evidence files and their conditions** are listed above (`decision_points[0].evidence_before`, 22 entries).

`printed_before` lists 11 console blocks with their anchors. Among them: `edge-free fit (joint_sets.fit_on clean):`, the
review header `  joint-set review (`, the method table `  joint-set models by method and K (`, each method's stereonet and
criteria paths, and the commands line. The measured header was:

```
  joint-set review (resolved): Enter keeps the automatic model (K = 4); an applied refit or merge is adopted as the operator's model
```

**Headers from the JSON:**

- `per_k.csv` (`outputs.folders[03_facets/joint_sets/<method>].files[2]`, one variant per method):
  `K, fitted, score, valid, component_counts, restart_verdict, stop_reason, starts_used, n_in_best_basin, n_basins,
  n_competing, unseen_basin_mass, objective`. GMM adds `log_likelihood, n_params, bic_n_eff, icl, weighted_entropy,
  n_non_converged, selected`.
- `criteria.csv` (`…files[3]`): `criterion, K, value, suggested_K, suggestion_rule, eligible, rule_statistic,
  n_facets_evaluated, replicates_ok, note`. It is long format: one row per criterion and K, and `suggested_K` is repeated
  on every row of its criterion.

**The "K | valid | stable | suggested by" table, per method**, from those two files:

| column | from | rule |
|---|---|---|
| K | `per_k.K` | one row per candidate K |
| valid | `per_k.valid` | `True` / `False` (every component holds at least `facets.joint_set_min_facets` facets) |
| stable | `per_k.restart_verdict` | `stable` or `unstable` (both seen in the measured run; spherical K-means was stable at every K) |
| suggested by | `criteria.csv` | the criterion names whose `suggested_K` equals this K. Measured: silhouette, elbow and CH all suggested 4 for watson and spherical K-means; for GMM, elbow suggested 3 and the others 4. |
| selected | per method | watson: the valid K with the lowest `per_k.score` (pseudo-BIC; `select_joint_sets`); gmm: `per_k.selected` = True; spherical K-means: none in auto mode ("no automatic selected K" is printed). The downstream method's choice is also `03_facets/_DONE.json` `stats.joint_sets.selected_valid_K`. |

The adapter can build this table from the CSVs while the question waits, instead of parsing the console table.

**Edge-free evidence under `joint_sets.fit_on` "clean"**: `03_facets/joint_sets/edge_free/stereonet_comparison.png` ("The
ALL, CLEAN and EDGE density stereonets side by side", `outputs.folders[…/edge_free].files[3]`). Beside it is
`edge_free/manifest.json` (schema `s2-edge-free-manifest-1`, keys `schema, fit_on, counts, facets, clean_points,
frozen_table, settings, levels, vmax, edge_convexity, files, rule`), which holds the CLEAN / EDGE counts and the facets
in and out of the fit.

**Grammar** (`decision_points[0].grammar`):

- At `03.joint_set_review`:
  - Enter: accept the model shown.
  - `k N`: refit the current method with N sets.
  - `m i,j,...`: merge sets.
  - `u`: undo.
  - `<method> K`: adopt that method's search fit at K. Terminal.
  - `accept`: adopt the current method's selected valid K. Terminal.
  - Anything else is unusable, and 3 in a row stop 03.
- Measured prompt: `  [enter = accept | k N = refit with N sets | m i,j,... = merge listed sets | u = undo | <method> K = adopt that method's search fit at K | accept = adopt the selected valid K]: `.
- After each terminal answer, the engine prints `  adoption confirmation -- the model to save: method watson, K = 4,
  joint_set_status resolved` and one row per set, then asks
  `  [s = save and continue | b = back to the review | q = quit]: `:
  - `s` saves and continues 03.
  - `b` goes back to the review with the edits as they were; nothing is saved, and there is no limit on rounds.
  - `q` quits: SystemExit, 03 stays incomplete (no `facets.csv`, no `_DONE.json`).

**Where the choice is recorded** (`decision_points[0].recorded`, measured in `03_facets/_DONE.json`):

- `stats.joint_sets.status` holds the algorithm's verdict (`resolved`).
- Beside it, `stats.joint_sets.adoption` (`automatic` / `operator_adopted` / `none`, `run_manager.py:1254`) records who
  chose. `adoption_details` holds `K`, `actions` (e.g. `[{"action": "accept"}]`), `source`, `start_K`, `config_adopt`,
  `method`, `criterion`, `user`, `timestamp` and `input_digest`. `adoption_confirmation` holds `{answer: "s", n_back: 0,
  rounds: [...]}`.
- Downstream stages carry the record as `stats.joint_sets_upstream.joint_set_adoption` (`run_manager.py:1257`, `:1316`).
- The manifest records `decisions: joint_sets_final` (one per terminal answer), `joint_sets_refit`, `joint_sets_merge`
  and `joint_sets_operator_override`.
- The UI can show "algorithm: resolved, K = 4 / adopted: automatic (Enter on the automatic model)" from these alone.

**Pipeline finding (wording).** `ADOPTION_RULE` (`s2_facets.py:1790-1797`) lists "Enter on the model shown" under
`operator_adopted`. The code records Enter on an **unedited automatic start** as `automatic` (`s2_facets.py:6045-6052`),
and the review header says so ("Enter keeps the automatic model"). The measured run recorded `adoption: "automatic"`
after Enter. A UI must read `adoption`, never infer it from the answers it sent.

### 5.3 The roles panel

**When it is asked** (`prompts[15].condition`):

- a default 05 (`kinematics.legacy_mode` false), not `--yes`, and `kinematics.all_sets_are_joints` false;
- once per face-parallel candidate, that is a set within `kinematics.face_parallel_candidate_deg` (default 20) of the
  adopted face, that no `declared_joint_families` or `face_surface_families` entry decides.
- Measured with 60: two candidates. The prompt read:
  `     Face-parallel candidate set 2 (30.7/300.3, 58.3 deg from the face): role? [j = joint family / f = face surface / u = leave unresolved, Enter = u / x = exclude]: `.

**Answers** (`decision_points[1].grammar`):

- `j`: joint family (records a `declared_joint_families` entry with `interactive_role_tolerance_deg`).
- `f`: face surface.
- `u` or Enter: leave the set unresolved.
- `x`: unresolved and excluded; offered only when `stereonet.exclude_sets` is `[]`.
- After `j` or `f` the engine asks `     Justification for set 2 as a joint family (one line; Enter = none): `.
- 3 unusable answers stop 05 ("Nothing was written.").

**Effect of `kinematics.all_sets_are_joints` true** (`decision_points[1].config_forms[2]`): every undecided candidate that
`stereonet.exclude_sets` does not exclude gets `j`, with justification `kinematics.all_sets_are_joints`. Nothing is asked,
interactive or `--yes` (`prompts[15].suppress`). The records carry the declared assumption.

**Loader rules** that forbid combining it (verbatim, measured in 2.7):

- with `face_surface_families` (X20): `kinematics.all_sets_are_joints: true cannot be combined with a non-empty
  kinematics.face_surface_families (the rule gives every face-parallel candidate the role j; a declared face surface
  contradicts it).`
- with `kinematics.legacy_mode` (X21): `kinematics.all_sets_are_joints is a default-mode key: kinematics.legacy_mode keeps
  the published set exclusion and has no roles.`

**Recorded**: manifest `decisions: excluded_sets` (`role_question {asked, not_asked_reason, options}`, `interactive_roles`,
`set_roles`, …); `05_stereonet/_DONE.json` and `kinematic_summary.json` stats (`declared_joint_families`,
`face_surface_families` with source and justification, `set_roles`); `05_stereonet/kinematics_record.json` exclusion.

## 6. Progress

### 6.1 `progress.json` (`progress`, schema `progress-1`)

- **Keys** (`progress.keys`, 16): `schema`, `run_id` (the run folder name), `pid`, `state`, `stage`, `task`, `method`,
  `K`, `k_index`, `k_total`, `done`, `total`, `fraction`, `detail`, `elapsed_s`, `updated` (local ISO-8601 with UTC offset).
- **States** (`progress.states`): `running`, `stage_done`, `finished`, `failed`. Event list (`progress.events`):
  - **activate**, once the run folder, `manifest.json` and `resolved_run.json` exist: `running`, `stage: null`.
  - **stage start** and **stage end** (`stage_done`).
  - **task start**: `done: 0` and the task's total.
  - **heartbeat inside a task**: when the loop reports and at least `progress.heartbeat_s` seconds (default 10.0) have
    passed. The joint-set K loops force one heartbeat at each K start.
  - **task end**.
  - **finish**, after `Run folder:` is printed.
  - **fail**, on any exception or SystemExit after activation, Ctrl+C included.

  Each write replaces the whole file (`progress.json.tmp` + `os.replace`). Reused stages write nothing.
- **When first written**: at activation, before any stage. No `progress.json` exists after a config refusal or a
  RunManager refusal (`progress.notes[9]`). Measured in a `--yes` run sampled every 0.5 s: first seen 7.1 s after launch,
  at `running / 01_ingest`.
- **How often**: 24 distinct writes in a 62 s run to 05 (sampled):

  ```
   9.2 running 03_facets region growing          done=0   total=40537 frac=0.0  | 0 % of points assigned
   9.7 running 03_facets joint sets  watson K=1 1/6 done=0   total=None frac=None | start 0
  33.6 running 03_facets joint sets  watson K=6 6/6 done=140 total=None frac=None | start 140 of max 200 | best basin found 11x | unweighted fit
  59.5 running 05_stereonet set probability      done=0   total=6     frac=0.0  | scopes 0 of 6
  ```

- **`fraction` null**: when `total` is null, for an adaptive task whose maximum is not a total (`progress.keys[11]`), e.g.
  the multi-start K loops: "start 140 of max 200". Also when `total` is 0 (e.g. `chains 0 of 0`). The UI shows an
  indeterminate bar plus `detail` then. `detail` joins the counter (`start <done>`, `start <done> of <total>`,
  `start <done> of max <total>`, `<floor(100·done/total)> % of points assigned`, `<unit> <done> of <total>`), then
  `best basin found <n>x`, then the task's own detail (`progress.notes[7]`).
- **Finding the run folder during the run**: `Run folder:` is printed only at the end (`cli.semantics[16]`). Look under
  `--runs-dir` for the folder whose `progress.json` `run_id`, or `manifest.json` `run_dir`, matches. With a unique `--tag`
  the folder name is `<stamp>_<tag>`, and the newest folder with that suffix is the run.
- **Detecting a dead run**: `state` still `running` or `stage_done`, and `pid` no longer exists. `updated` alone proves
  nothing. There is no write while a question waits, none outside a task between heartbeats (33.6 s → 35.1 s above),
  and no `finished` write if the process is killed. So the UI must check the pid, through psutil, which is in rockslope.
- **During S-1**, after 04, the file stays at `stage_done`, stage `04_edges` (`progress.notes[8]`).

### 6.2 The `[progress]` console lines

Formats (`progress.line_formats`): `[progress] <stage> started`, `[progress] <stage> done in <MM:SS>`,
`[progress] <stage[:2]> <task>[ | <method>[ K=<K>][ (<k_index> of <k_total>)]][ | <detail>] | elapsed <MM:SS>`.
They go to **stderr only** (`progress.notes[3]`).

| `progress.console` | stderr a terminal (the studio's console window today) | stderr a pipe (driven mode) |
|---|---|---|
| `auto` (default) | printed | **not printed** (`progress.notes[2]`); measured in the smoke run and the piped run: zero lines |
| `always` | printed | printed; measured: 31 lines in the sampled run, e.g. `[progress] 03 joint sets \| watson K=6 (6 of 6) \| start 140 of max 200 \| best basin found 11x \| unweighted fit \| elapsed 00:10` |
| `progress.heartbeat_s` 0 | no `[progress]` line at all, not even the stage lines | same |

### 6.3 Consequence for `engines/geohazard/progress.py` (G3d)

- **Its wrapped functions are still present and still hit at `d338a77`.** The smoke run printed the K lines, and the G3d
  equivalence test passes for all three methods.
- **It now duplicates the pipeline:**
  - *K counter.* In the studio's console window stderr is a terminal, so the pipeline prints a `[progress] 03 joint sets |
    <method> K=<K> (<k> of <n>)` line at every K start and every 10 s inside a K. That is the same information, with the
    start counter added. progress.json carries `method`, `K`, `k_index` and `k_total`.
  - *Heartbeat.* G3d watches stdout silence only, and the pipeline's lines go to stderr. So "[lithocloud] still
    working — stage …" would appear even while `[progress]` lines are flowing.
- **It reaches into engine internals.** It swaps module globals of `s2_facets` in-process. That is acceptable only
  because the adapter runs the pipeline in its own process today, and it breaks as soon as the engine runs as a
  subprocess (section 7).
- **Recommendation: remove it** (both the heartbeat and the K counter) together with the switch to the pipeline's own
  progress. The equivalence lesson (console-only changes keep results byte-identical) stays in the tests. If the console
  window stays as a fallback, the pipeline's own `[progress]` lines cover it.

### 6.4 Knowing the engine waits for input

progress.json has no awaiting-input state (`progress.notes[0]`): "while a question waits for an answer the file keeps
its last write and nothing marks the wait; a prompt is seen only on stdout".

- **Measured:** at the joint-set review the file still said `task: "joint sets"`.
- **How the UI knows:** from the stdout reader. An unterminated last line that contains a known anchor, with no new byte
  for about 0.8 s, means "waiting for an answer". The prompt id then names the question.
- **What the UI does while waiting:** it shows the prompt panel, keeps the dead-run check on the pid only, and does not
  treat the stale `updated` as a hang.

## 7. Starting the engine

### 7.1 Today and what the pipeline requires

**Today** (plug 1.3.1):

- The shell starts `python adapter.py run --params … --out <run_dir> --cloud …` in a **new console window**
  (`interactive: true`).
- The adapter writes `config_overrides.json` with `json.dump(..., indent=2)`; `ensure_ascii` defaults to True, so the file
  is ASCII.
- It calls `geohazard_pipeline.main.main(argv)` **in its own process** (`run_geohazard`), with the sibling on `sys.path`.
- The console is stdin, stdout and stderr: the prompts appear there and the user types.

**Required by the pipeline** (`cli.command`, `environment.notes`):

- `python -u -m geohazard_pipeline.main <cloud> --config <json> --runs-dir <dir> [--to S] [--resume RUN [--redo S]] [--tag T] [--yes]`.
- The pipeline root is the cwd or on `sys.path` (`environment.notes[7]`; `python geohazard_pipeline/main.py` fails on the
  relative imports).
- `-u` or `PYTHONUNBUFFERED=1`, because on a pipe the output is block-buffered (`notes[0]`).
- `PYTHONIOENCODING=utf-8` (`notes[6]`; measured in 4.4).
- Config written with `ensure_ascii=True`: the loader opens it with the locale encoding (`config.notes[12]`, `notes[5]`).

Arguments (`cli.arguments`):

| name | flags | type | default | choices / help |
|---|---|---|---|---|
| input | `input` | positional | - | point cloud (.txt/.csv/.las/.laz) |
| config | `--config` | option | - | JSON config overriding defaults |
| to | `--to` | option | `06_hazard` | the six stages; "run up to and including this stage" |
| resume | `--resume` | option | - | previous run folder to reuse checkpoints from |
| redo | `--redo` | option | - | the six stages; recompute this stage and everything after it |
| runs_dir | `--runs-dir` | option | `runs` (relative to the cwd) | - |
| tag | `--tag` | option | - | suffix for the run folder name |
| yes | `--yes` | flag (store_true) | false | accept proposed defaults (non-interactive where safe) |

Semantics that bind the adapter (`cli.semantics`):

- `[13]`, `[15]`: the folder is `<runs-dir>/<YYYY-MM-DD_HH-MM-SS>[_<tag>]`, second resolution, `exist_ok=False`. Two
  runs in the same second with the same tag raise `FileExistsError` (traceback, exit 1).
  - The plug passes **the studio run folder** as `--runs-dir`, and that folder is new for every job, so two pipeline runs
    never share a parent and cannot collide.
  - The `_HHMMSS` tag suffix of G1 is therefore unnecessary, and inside one second it would not help anyway (section 12,
    Table 2).
  - A direct command-line user who reuses one `--runs-dir` still needs a unique tag.
- `[16]`: `Run folder: <path>` is printed only when every requested stage succeeded, as the last stdout line. During
  the run, use `progress.json` `run_id` (6.1).
- `[18]`: the config is loaded before the run folder exists: a refused config leaves nothing on disk.
- `[21]`-`[23]`: `--yes` and `assume_yes`. `config_used.json` records `assume_yes` true, so it must never be passed back
  as `--config`. `config.notes[10]` adds that it counts the presence-sensitive keys as given.
- `[24]`, `[25]`: there is no `--from`; prefixes of long options are accepted, and `--re` is ambiguous (exit 2).
- `[26]`: `main.main(argv)` is the in-process entry. It returns None after success and raises SystemExit or the
  exception otherwise.

### 7.2 Refusals and exit codes

| exit | meaning (`cli.exit`) | how the UI tells |
|---|---|---|
| 0 | every requested stage completed or was reused; last stdout line `Run folder: <path>`; progress.json `finished` | exit code |
| 1, refusal | SystemExit with a message: **the message alone on stderr, no traceback** | exit 1 and stderr has no `Traceback (most recent call last):` (`cli.exit[3]`) |
| 1, crash | any other exception: a traceback on stderr | exit 1 and stderr contains `Traceback` |
| 2 | argparse usage error: usage line + `geohazard_pipeline: error: …`; nothing created | exit code |

The disk state after exit 1 depends on where the run stopped (`cli.exit[4]`, `[5]`):

- a config refusal leaves nothing;
- a RunManager refusal leaves an empty run folder;
- later failures leave `progress.json` `failed` and `resolved_run.json` `in_progress`;
- a stage that refused keeps its partial folder (02 `_BLOCKED.json`; 03 `outward_orientation.json` and the method
  searches).

There are 32 refusals in 12 families (`cli.refusals`): config_loader, config_file, resume, stage_refusal, 02_blocked,
03_joint_sets, joint_sets_downstream, upstream, prompt_exhaustion, record_integrity, python_exception, usage_error.

**The loader's single SystemExit** (`config.notes[0]`): "invalid configuration file <path>:", one indented line per
problem, then "(no value from this file was applied)". It lists **every** error at once (measured in 2.7: three lines in one
exit). It happens before the run folder exists. The UI shows it **unchanged**, in a monospace error panel, from the
captured stderr. It must not be re-worded or truncated, because each line names its key. The plug already copies such a
message into `adapter_error.txt` (G1) for the shell; that stays.

### 7.3 The environment route

| item | `environment` in the JSON | rockslope (measured) |
|---|---|---|
| Python | `python.min` 3.10 (PEP 604 annotations in export.py) | 3.11.16 |
| required | numpy, scipy, matplotlib | numpy 2.4.6, scipy 1.17.1, matplotlib 3.11.1 |
| optional laspy | guarded import; .las/.laz input and the .las copies of clouds | 2.7.0 |
| LAZ backend | "lazrs or laszip; the package never imports or checks one" (`notes[3]`) | lazrs present (`LazrsParallel`, `Lazrs`); laszip absent, not needed |
| optional psutil | the per-stage memory record | 7.2.2 |
| version bounds | none declared (`notes[11]`); each run records python, numpy, scipy, platform in manifest.json | - |
| matplotlib backend | switched to Agg on import of s4/s5; no window opens (`notes[8]`) | measured: no window in any run |

**Is Anaconda base needed?** No.

- `HOW_TO_RUN.md` section 2 says "conda activate base", and records that the suites ran in base (Python 3.13.9, numpy
  2.3.5, scipy 1.16.3) (`environment.activated_environment`).
- The same JSON entry says "The code checks no environment".
- The smoke run, two piped runs and the sampled run all completed in rockslope.
- The route is: the shell's own rockslope interpreter (`{python}` in engine.yaml), started from the activated environment,
  cwd = the pipeline root.
- A pre-flight check for a `.laz` input: `laspy.LazBackend.detect_available()` non-empty (section 10).

### 7.4 In-process or subprocess

Both work with pipes: the adapter can keep calling `main.main()` in its own process, with its stdin and stdout piped by the
shell. A subprocess launched by the adapter is cleaner on four counts:

- the exit code and stderr tell a refusal from a crash exactly as `cli.exit` describes;
- a stage-05 memory blow-up (about 40 GB on a 9.6 M-point wall, see section 10) kills the pipeline, not the adapter, which
  can still record the outcome;
- `PYTHONIOENCODING` and `-u` apply to the pipeline alone;
- it removes the in-process patching that G3d needed (section 6).

The cost is one more process and the relay of stdin and stdout. This is open decision 2.

## 8. Resume and `--redo` (from the code at `d338a77`)

How the loop works (main.py:83-111). Every stage before `--redo` is a reuse candidate, or every stage up to `--to` when there is no `--redo`. `rm.peek_completed` looks for `<stage>/_DONE.json`, first in the new run folder and then along the resume chain, nearest run first (run_manager.py:305-312, 344-351). If a completed copy is found and the stage has no gate (01-05), or its gate returns `None` (06), the stage is reused in place and nothing is copied (main.py:90-98). Otherwise (no copy found, or the 06 gate refuses) the stage is computed (main.py:99-109). A reused stage asks no question and writes no progress event (`cli.semantics[6]`, `progress.notes[1]`). The config is read only from `--config` (main.py:65). Nothing is inherited from the resumed run's `config_used.json`.

Note on the files: the JSON records `"commit": "f8696002…"` (engine_interface.json:4). That is the parent of d338a77. d338a77 changes no file in `geohazard_pipeline/` other than `tools/interface*.py` (`git show --stat d338a77`), so the JSON describes the same stage code.

### 8.1 Block → earliest stage (a)

| block | earliest stage (verdict) | first read file:line | other stages that read it |
|---|---|---|---|
| ingest | 01 (confirmed) | s0_ingest.py:687 (`sniff_lines`, `comment_prefixes`) | No stage. The three waivers are read outside any stage, from this run's `config_used.json`: `allow_legacy_resume` (run_manager.py:596) and `allow_unverified_fingerprint` (:675) in `check_input`, which runs before the loop (main.py:81); `allow_damaged_source_provenance` (:856) when any borrowed stage is first resolved (`find_completed` :338-339). |
| orientation | 02 for `candidate_crs`, `reject_geographic`, `rotation`; **corrected per key** | s1_orientation.py:177, 186, 200 | 03: `reference` (s2_facets.py:702, 6694, 6836, 6972), `min_reference_margin` (:716, 7948), `allow_legacy_up` (:720, config_flag). 04: `allow_unverified_outward` (s3_edges.py:726). 05: the same key (s4_stereonet.py:755). Before any stage: `reference` (main.py:73 → edge_free_stereonets.py:392). |
| facets | 03 (confirmed) | s2_facets.py:6407 (`use_input_normals`) | S-1: `rg_min_facet_points`, `residual_mad_mult` (edge_free_stereonets.py:433-434). 05: the same two keys through F-2 (set_probability.py:569 → edge_free_stereonets.py:433-434), and `allow_legacy_normal_validity` (s4_stereonet.py:1381 → run_manager.py:1191). 06: `allow_legacy_normal_validity` (s5_hazard.py:194 legacy / 1851 default → run_manager.py:1191). Before any stage: `growth_order` (edge_free_stereonets.py:394). |
| joint_sets | 03 (confirmed) | s2_facets.py:7263-7264 | 04, 05 and 06 read `adopt`, only when 03 adopted no model (s3_edges.py:714, s4_stereonet.py:848, s5_hazard.py:204/1859 → run_manager.py:1459). S-1 and 05 read `kappa_precision_deg` (edge_free_stereonets.py:432; set_probability.py:565-566). Before any stage: `em_mode` (edge_free_stereonets.py:396). |
| edges | 04, **corrected: 03 when `joint_sets.fit_on` = "clean"** | s3_edges.py:684. With clean: s2_facets.py:7272 → 6120 → s3_edges.py:285-297 | 03 (clean) reads the 16 detection keys listed under this table. `legacy_mode` is read at 03 under clean, where it is refused (s2_facets.py:6258 → edge_free_stereonets.py:399), and before any stage. |
| convexity | 04, **corrected: 03 when fit_on = "clean"** | s3_edges.py:734. With clean: s3_edges.py:289-290, 395, 405 via s2_facets.py:6120-6121 | 05: `allow_unaudited_estimator` (s4_stereonet.py:836, 2913). |
| sectors | 05 (confirmed) | s4_stereonet.py:740 | none |
| stereonet | 05, **corrected: `dpi` is read at 03** | s4_stereonet.py:829 (default mode). `dpi`: s2_facets.py:4572, 4728 | 03 (`dpi`, for the method stereonet and criteria plots) |
| kinematics | 05 (confirmed for outputs) | s4_stereonet.py:727-731 | `legacy_mode` is read at 03 under clean, where it is refused (s2_facets.py:6258), and before any stage (edge_free_stereonets.py:399) |
| hazard | 06 (confirmed) | s5_hazard.py:1668-1669 | The 06 reuse gate reads `legacy_mode` and the signature keys before 06 decides (main.py:92 → s5_hazard.py:1513, 1539). `legacy_mode` is also read at 03 under clean and before any stage. |
| point_density | 06 (confirmed) | s5_hazard.py:1698 (default), 530 (legacy) | The 06 reuse gate reads it at resume time (s5_hazard.py:1464, 1577-1580) |
| stereonets (S-1, analysis/stereonets) | S-1 runs right after a 04 computed in this invocation (main.py:110-111). If 04 is reused, only a notice is printed (main.py:96-97). **Also read at 03 (clean) and at 05.** | Before any stage: `enabled` (main.py:73 → edge_free_stereonets.py:406-407, 422). 03 clean: s2_facets.py:6263, 6291-6294 → edge_free_stereonets.py:430-431. S-1: edge_free_stereonets.py:1046 → 430 | 05 F-2/F-3, on by default (`kinematics.set_probability` and `direct_toppling` default true): `min_clean_points_per_facet`, `dpi`, `vector` (set_probability.py:569, 577, 590; direct_toppling.py:675-676) |
| progress | no stage (run level) | main.py:70 → progress.py:48-57 | none. `progress.notes[11]`: no `_DONE.json`, manifest or resume rule reads progress.json. |
| random_seed | 01 | s0_ingest.py:868 (spacing sample) | 03: joint-set fits and bootstraps (s2_facets.py:3054, 3129, 3720, 3896, 3899, 3918, 4057, 4227, 4909, 4921, 5063). S-1: edge_free_stereonets.py:432 → 967 (dips_points subsample). 05: face PCA sample (s4_stereonet.py:887 → 442-444). |
| assume_yes | every stage (behaviour only) | set at main.py:66-67. First read s0_ingest.py:705 | 02 s1_orientation.py:172, 191, 228; 03 s2_facets.py:6407 and others; 04 s3_edges.py:786; 05 s4_stereonet.py:935 and others; 06 s5_hazard.py:543, 2347 |

The adapter should use these per-key earliest stages instead of the block row:

- **Waivers that are never read by their own block's stage:**
  - `facets.allow_legacy_normal_validity` is read at 05 and 06.
  - `orientation.allow_unverified_outward` is read at 04 and 05.
  - `convexity.allow_unaudited_estimator` is read at 04 (s3_edges.py:766) and 05.
- **Under `joint_sets.fit_on` = "clean", these keys feed 03:**
  - 16 edges keys: `min_internormal_angle_deg`, `boundary_knn`, `min_near_edge_points`, `label_probe_max`, `adjacency_tol_mult`, `adjacency_radius_mult`, `edge_band_mult`, `search_band_radius_mult`, `label_band_mult`, `min_edge_length_mult`, `contact_distance_spacings`, `trace_min_length_spacings`, `trace_min_elongation`, `clip_percentiles`, `support_sample_mult`, `annulus_inner_mult`.
  - 4 convexity keys: `min_pair_contacts`, `uncertain_sin_thr`, `min_annulus_points`, `estimator`.
  - 5 stereonets keys: `min_clean_points_per_facet`, `counting_area_pct`, `color_scale`, `dpi`, `vector`.
  - Under fit_on "all", the edges and convexity keys feed 04 first.
  - The edges keys for chains, NMS, splits, `min_chain_length_m` and `legacy_normal_radius_m` are never read at 03.
- **`stereonet.dpi` feeds 03** (figures only).
- **`random_seed` feeds 01.**
- **`orientation.reference` and `min_reference_margin` feed 03.**

### 8.2 Config keys read by more than one stage (b)

| key | stages | reads (file:line) |
|---|---|---|
| `random_seed` | 01, 03, S-1, 05 | s0_ingest.py:868; s2_facets.py:3054 … 5063 (11 reads); edge_free_stereonets.py:432 → 967; s4_stereonet.py:887. F-2 passes it through (set_probability.py:569) but draws no random number (set_probability.py:559). |
| `assume_yes` | 01-06 | listed in 8.1 |
| `orientation.allow_unverified_outward` | 04, 05 | s3_edges.py:726; s4_stereonet.py:755 (both config_flag) |
| `facets.allow_legacy_normal_validity` | 05, 06 | s4_stereonet.py:1381, s5_hazard.py:194/1851 → run_manager.py:1190-1191. S-1 calls `load_valid_normals` without `rm` (edge_free_stereonets.py:912), so the waiver never applies there. |
| `facets.rg_min_facet_points` | 03, S-1, 05 | s2_facets.py:7078; edge_free_stereonets.py:433 → 522 (used when `stereonets.min_clean_points_per_facet` is null); set_probability.py:569 → the same lines; also 03 clean through s2_facets.py:6263 |
| `facets.residual_mad_mult` | 03, S-1, 05 | s2_facets.py:7201, 7967, 6265; edge_free_stereonets.py:434 → 538. S-1 and 05 use it only when 03's record lacks `resolved_scales.residual_threshold.inputs` (edge_free_stereonets.py:534-539). |
| `joint_sets.adopt` | 03, 04, 05, 06 | s2_facets.py:7264, 5592, 5606 and others; then s3_edges.py:714, s4_stereonet.py:848, s5_hazard.py:204/1859 → run_manager.py:1459 (no-model branch only, from this run's `config_used.json`) |
| `joint_sets.kappa_precision_deg` | 03, S-1, 05 | s2_facets.py:3721, 4055, 4911, 5065, 6234; edge_free_stereonets.py:432 → 530-531; set_probability.py:565-566 |
| the 16 edges detection keys above | 03 (clean), 04 | s2_facets.py:6120-6121 → s3_edges.py:285-297, 440, 466/470/598, 481; s3_edges.py:746-756, 789-798, 814, 820 |
| `convexity.min_pair_contacts`, `uncertain_sin_thr`, `min_annulus_points`, `estimator` | 03 (clean), 04 | s3_edges.py:289-290, 395, 405 via s2_facets.py:6120-6121; s3_edges.py:734, 763, 820 |
| `convexity.allow_unaudited_estimator` | 04, 05 | s3_edges.py:766 (cfg); s4_stereonet.py:836, 2913 (config_flag) |
| `edges.legacy_mode` | 03 (clean, refused there), 04 | s2_facets.py:6258 → edge_free_stereonets.py:399; s3_edges.py:684 |
| `kinematics.legacy_mode` | 03 (clean, refused there), 05 | the same line at 03; s4_stereonet.py:730-731 |
| `hazard.legacy_mode` | 03 (clean, refused there), 06 | the same line at 03; s5_hazard.py:1669, plus the gate at 1513 |
| `stereonet.dpi` | 03, 05 | s2_facets.py:4572, 4728; s4_stereonet.py:2422, 2589, 2611, 2676, 2726 |
| `stereonets.min_clean_points_per_facet` | 03 (clean), S-1, 05 | s2_facets.py:6263-6264 → edge_free_stereonets.py:521-527; edge_free_stereonets.py:906; set_probability.py:569, 577 |
| `stereonets.dpi`, `stereonets.vector` | 03 (clean), S-1, 05 | s2_facets.py:6293-6294 → edge_free_stereonets.py:716-719; edge_free_stereonets.py:955, 969-971; set_probability.py:590; direct_toppling.py:675-676 |
| `stereonets.counting_area_pct`, `stereonets.color_scale` | 03 (clean), S-1 | s2_facets.py:6291, 6293 → edge_free_stereonets.py:686, 709; edge_free_stereonets.py:935, 955 |

Reads by one stage plus a read before any stage: `stereonets.enabled` (main.py:73 and the S-1 hook). The six legacy switches `orientation.reference`, `facets.growth_order`, `joint_sets.em_mode` and `edges`/`kinematics`/`hazard.legacy_mode` are read at main.py:73 → edge_free_stereonets.py:409 → 389-401, only when the file does not give `stereonets.enabled` (406-408 return first), to decide the effective `stereonets.enabled` that `config_used.json` records (`outputs.rules[3]`).

Not cross-stage, although they look it:
- 05 takes 04's chain minimum from 04's record, not from `cfg.edges` (s4_stereonet.py:555, 1476-1493).
- 04 takes 03's normal radius and `fit_on` from 03's record (s3_edges.py:69-154, 654).
- 06 takes 05's friction angle and face margin from 05's records (s5_hazard.py:1803-1804 kinematic_summary.json; 1809-1811 face_orientation.json, else 05's thresholds).

### 8.3 Reuse gates on `--resume` (c)

| stage | reuse gate | compares | on mismatch |
|---|---|---|---|
| 01_ingest … 05_stereonet | **none.** `REUSE_GATES` holds only 06 (main.py:59); main.py:91-98 reuses whenever `_DONE.json` exists (`cli.semantics[7]`) | nothing about settings | silent reuse |
| run level, before any stage | input identity, `check_input` (main.py:81 → run_manager.py:547-640) | file size plus blake2b of the first and last 4 MB, against the first run of the resume chain (the --resume run). A missing `input_fingerprint` key or a null fingerprint there stops the run or is waived; the walk never moves on to a farther run (:578-639) | stop (SystemExit): `cli.refusals[4]`. A missing fingerprint or an unverifiable input also stops unless the waiver is set: `cli.refusals[5]`, `[6]`; `config.stage_rules[S7k]`, `[S7l]`; `cli.semantics[11]` |
| run level, chain walk | manifest of every chain run (run_manager.py:246-265) | the manifest exists and parses | stop: `cli.refusals[2]`, `[3]` |
| every borrowed stage | source provenance (`find_completed` :338-339 → `_capture_source_provenance` :815-877) | the source run's `resolved_run.json` parses and has `schema_version` | Damaged card: stop unless `ingest.allow_damaged_source_provenance` (`config.stage_rules[S7m]`; no `cli.refusals` entry). Absent card: WARNING, `incomplete_legacy`. |
| 06_hazard | `s5_hazard.default_06_reuse_refusal` (s5_hazard.py:1475-1592; rule text `RESUME_RULE` :929-942) | In order, the first failing term wins: (0) `_DONE.json` reads (:1497-1505); (1) the requested `hazard.legacy_mode` matches `stats.hazard_mode` (:1513-1522); (2) `hazard_output_contract_version` is the int 1 (:903, 1524-1530); (3) `stats.resume_signature` keys == `SIG_KEYS` and the hash == sha256 of this config's values (:1532-1549; `RESUME_SIGNATURE_ALGORITHM` :927, `versions.record_schemas.resume_signature_algorithm`); (4) the 04/05 the chain resolves exist and their `_DONE.json` hashes and contract versions (2, 2) equal the recorded ones (:1551-1573); (5) the adopted radius equals the requested one within `RESUME_RADIUS_REL_TOL` 1e-9 (:928, 1575-1592) | **Recompute, never stop.** main.py:99-101 prints `[06_hazard] NOTICE: NOT reusing <dir>: <reason> -- the stage is redone`. `rm.refuse_reuse` records the decision `stage_not_reused` with `found_state` and hides the directory from `_resume_stage_dir` (run_manager.py:275, 305-307, 353-359). `cli.semantics[8]`, `[10]`. |
| 06_hazard, legacy request | term 1 returns `None` for a 06 without `hazard_mode` "default" (s5_hazard.py:1516-1517) | nothing | silent reuse (`cli.semantics[9]`) |

`SIG_KEYS` are the 11 rows of `config.HAZARD_RANGES` with `recorded` true (s5_hazard.py:926; config.py:1682-1696): `hazard.grid_cell_m`, `min_cell_points`, `min_cell_resultant`, `grid_modes`, `set_spacing_gap_floor_m`, `set_spacing_min_facets`, and `point_density.enabled`, `radius_m`, `radius_mult_spacing`, `kernel`, `max_query_nodes`. Not covered: `hazard.dpi` (`recorded=False`, config.py:1698), `hazard.save_pdf` (not in the table), the legacy-only keys, and `hazard.allow_legacy_hazard`. A radius typed at prompt `06.point_radius` is recorded with source operator (`prompts[06.point_radius].records`), so term 5 refuses it every time unless it equals the config radius.

Checks that run when a stage is **computed**. These are not reuse gates, and a fully reused chain runs none of them (`cli.semantics[12]`):

- 04: stale or substituted 03 against the chain card's `done_hash` and `output_fingerprints` (s3_edges.py:708 → 173-257). Under fit_on clean, 04's point classes must equal 03's `fit_edge_class.npz` (s3_edges.py:824 → 647-677). Both stop with "Nothing was written."
- 05: 04 chain contract (s4_stereonet.py:788-798), point count against the cloud (:881-886), edge set ids known in 03 (:1674-1681).
- 06: 05 and 04 belong together, through 05's card (s5_hazard.py:1739-1755), plus the 04/05 contracts (:1716-1738).
- S-1: 04's `facets_upstream.done_hash.resolved` must equal the 03 marker's hash (edge_free_stereonets.py:614-621).

Never compared on resume:
- Resolved scales. They are checked for completeness only when a stage writes `_DONE.json` (run_manager.py:377-391), and copied into the card for reused stages (:921-931).
- `config_hash`. It is recorded and pinned per borrowed stage (run_manager.py:800-813, 851, 946) and nothing reads it back.

### 8.4 The rule the adapter must enforce (d)

**R1 — redo floor.** On a continued run (`--resume R`), the adapter computes F = the earliest stage that one of these sets:

- **(a) changed settings.** Any key whose effective value differs from the `config_used.json` of the run that computed the stage being reused. That run is `stages.<st>.source_run` in R's `resolved_run.json`, pinned by `source_provenance.config_hash` (run_manager.py:851). Each such key contributes its earliest stage from 8.1, with the per-key exceptions. Absent keys count at their JSON `default`: `config_used.json` omits some keys at their defaults (`outputs.rules[3]`, `progress.notes[12]`), and its `stereonets.enabled` is the effective value (main.py:73).
- **(b) lineage**, see R3.
- **(c) changed answers.** A changed interactive answer moves F to the stage that asked (`cli.semantics[6]`).

The adapter then passes `--redo F`, or an earlier stage, never a later one. When F is 01, start a new run instead: `--resume R --redo 01_ingest` still runs R's chain walk and input check, and the labeled clouds it writes carry R's later-stage per-point columns (outputs.rules[11]; export.py:75-85). Keys that never move F: `progress.*` (no stage reads it), `assume_yes`, and the `allow_*` waivers (stages read them, but they only let a stage proceed or record the waiver). `ingest.allow_prefix_matching` is not a waiver: it changes 01's column mapping (s0_ingest.py:695-696) and moves F to 01.

**R2 — send the whole config.** main.py:65 loads only `--config`. Any operator setting left out falls back to the dataclass default in every recomputed stage, and also in the 06 signature. The adapter therefore rebuilds the sparse config from the studio's own record of R's settings plus the change. It must not pass R's `config_used.json` (`config.notes[10]`). Waivers that a computed stage needs must be repeated: they are read only from this run's `config_used.json` (run_manager.py:642-665; `config.stage_rules[S7a]`-`[S7m]`). The same holds for `joint_sets.adopt` "selected_valid" on a no-model 03 (run_manager.py:1459).

**R3 — lineage floor.** Walk STAGES up to `--to` over R's `resolved_run.json`. A stage borrowed from a run that sits farther along R's resume chain than the source of an earlier stage was built on a different upstream. F is at most that stage. Stronger form: compare that source run's card `stages.<earlier>.done_hash` with blake2b-16 of the `_DONE.json` the new run will resolve (`_hash_file`, run_manager.py:1069-1077).

**R4.** The 06 gate covers only the terms in 8.3. Changing `hazard.dpi`, `hazard.save_pdf`, or anything under `hazard.legacy_mode` needs `--redo 06`.

**R5.** A change that touches only stereonets and feeds neither 03 (fit_on "all") nor 05 needs `tools.stereonets` (8.5), not a pipeline run.

Plug 1.3.1 today: actions `run` and `redo_stage` (lithocloud engines/geohazard/adapter.py:74). It passes the operator's `--redo` unchecked (adapter.py:887-901).

Where the pipeline already refuses (safe):
- A different input file (run_manager.py:627-638).
- A broken chain manifest (:251-264).
- A damaged source card (:856-864).
- Under fit_on clean, an edges or convexity change with `--redo 04` that alters point classes (s3_edges.py:674-677: "rerun 03_facets with the same settings").
- A substituted 03 under a computed 04 (s3_edges.py:229-252).
- A 05 not built on the resolved 04 under a computed 06 (s5_hazard.py:1752-1755).
- Upstream contract versions: the 03 joint-set contract (`cli.refusals[16]`), the 04 chain contract at 05 (s4_stereonet.py:788-798) and the 04/05 contracts at 06 (s5_hazard.py:1716-1738). The last two are covered only by the generic `cli.refusals[7]`.
- The 06 gate, which redoes the stage rather than refusing.

Where it silently reuses (dangerous):

1. Any 01-05 setting changed with `--redo` later than its earliest stage, including 01 and 02 keys (main.py:89-98). Downstream stages then mix settings. Example: `joint_sets.kappa_precision_deg` changed with `--redo 05` keeps 03's sets fitted with the old σ while F-2 uses the new k_max (set_probability.py:565).
2. **Lineage break.** Example: R = `--redo 03 --to 03`, or a `--redo 03` run that crashed in 04. Continuing R borrows 04-06 from the older run (run_manager.py:308-311), built on the old 03.
   - The 06 gate passes, because its upstream terms compare only 04/05 against its own record.
   - A computed 05 does not check 03↔04 (finding 5).
   - Only a computed 04 or S-1 would notice.
3. 06 gate blind spots (R4). Also, the refusals for presence-sensitive keys (S4, S4b) run only when 06 is computed (s5_hazard.py:1701-1711), never on reuse.
4. A reused 04 runs no S-1: analysis/stereonets stays empty in the new run (`outputs.rules[2]`).
5. The labeled clouds of a redone stage carry R's later-stage per-point columns (`outputs.rules[11]`; export.py:75-85).
6. Reused stages keep their earlier interactive answers (`cli.semantics[6]`).

### 8.5 `python -m geohazard_pipeline.tools.stereonets "<run>"` (e)

- **Entry.** tools/stereonets.py:16-23 → `edge_free_stereonets.standalone` (:1081-1097). It runs the same `run_stereonets` as the hook after 04 (tools/stereonets.py:5).
- **Reads:**
  - `<run>/manifest.json`, existence only (:1085).
  - `<run>/resolved_run.json`, for the `source_run` of 01-04 when they are borrowed (:561-589).
  - 01 `_DONE.json` (spacing; :545-546, 905).
  - 03 `_DONE.json`, `point_attrs.npz`, `facets.csv`, `joint_sets.csv` and the Watson kappa (:904, 912-916, 922, 949).
  - 04 `point_attrs.npz` `edge_class` and `_DONE.json` (:917-921).
  - The cloud: 02's `points_xyz.npy`, else 01's (:583-587).
- **Refuses (exit 1, `S-1 stereonets: refused: …`):**
  - 03 or 04 is not completed (:579-581).
  - Invalid settings (:438-496).
  - The checks of :597-649 fail: stage markers, 04's `facets_upstream` against 03, `READ_FILES` (:78) against their fingerprints, equal point counts.
- **Writes** only `<run>/analysis/stereonets/` (:40, 900-902). It first clears the earlier outputs (:890-894). Then it writes 4 PNGs, `fisher_points.csv`, `fisher_facets.csv`, `plot_data.json`, `manifest.json`, `dips_*.csv` if `dips_export`, and PDFs if `vector` (:953-988). On failure it writes `FAILED.json` and exits 1 (:1000-1031). Exit 0 only when every output was written (tools/stereonets.py:8).
- **Stage outputs: untouched.** No stage file, record, completion hash or resume signature changes (edge_free_stereonets.py:12-13). No RunManager runs, so no run folder, manifest, card or progress.json is touched (:562). Stage fingerprints cover only stage folders (`outputs.rules[7]`).
- **Config:**
  - Without `--config`: the run's `config_used.json`, i.e. the invocation that created the run folder, even when 03 and 04 are borrowed. It reads the `stereonets` block (absent → defaults) plus `joint_sets.kappa_precision_deg`, `facets.rg_min_facet_points`, `facets.residual_mad_mult` and `random_seed` (:438-481).
  - With `--config`: the file is loaded strictly, and missing keys take dataclass defaults, not the run's values (:484-496).
  - `residual_mad_mult` and the MAD floor come from 03's record when it has them (:534-544).
  - `stereonets.enabled` is never read on this path (:897-997).
- **When the UI offers it:**
  - After a run where 04 was reused and S-1 is on. The pipeline itself prints this exact command (:1067-1068) and the summary line `analysis: S-1 stereonets not run (04 reused)` (:1076-1077).
  - After `FAILED.json`; the hook never stops the run (`cli.semantics[20]`).
  - After a stereonets-only change (R5).
  - On runs made before S-1 (tools/stereonets.py:6-7; HOW_TO_RUN.md:462-466 for the command). Without an adopted 03 model there are no set rows (HOW_TO_RUN.md:468-470).
  - Only when 03 and 04 are completed, and never while a pipeline run is writing the same folder.

### 8.6 Pipeline findings

1. `config.top_level[random_seed].meaning` lists "01 spacing sample, 03 joint-set fits and bootstraps, S-1". 05 also draws with it: s4_stereonet.py:887 → 442-444.
2. `config.blocks[stereonet].keys[dpi].meaning` says "the 05 stereonet figures", but 03 reads it too (s2_facets.py:4572, 4728). The meanings of `stereonets.dpi` and `vector` say 'the edge-free stereonets' without naming a stage, so they do not say that 03 also draws such figures under fit_on clean (s2_facets.py:6293-6294).
3. `cli.semantics[7]` and HOW_TO_RUN.md:66-67 warn only about 03, 04 and 05 settings. 01 and 02 keys are reused just as silently (main.py:89-98).
4. `cli.semantics[12]` and `cli.refusals` do not document three refusals; only the generic `cli.refusals[7]` covers them:
   - 04's stale-03 check (s3_edges.py:173-257);
   - 04's fit-edge-class check (s3_edges.py:647-677);
   - 06's 05↔04 pairing (s5_hazard.py:1739-1755).
   The damaged-source refusal has no `cli.refusals` entry either; it appears only as `config.stage_rules[S7m]`.
5. No computed stage checks that the 04 it reads was built on the 03 it resolves. 04 records `stats.facets_upstream` (s3_edges.py:1580), but only S-1 compares it (edge_free_stereonets.py:614-621). This enables the lineage break in 8.4.
6. The JSON does not give the tools.stereonets command line, its config source, its exit codes or its refusals. Only `outputs.rules[16]` mentions the tool.

## 9. Outputs and result views

### 9.1 The 144 entries against the 17 keys registered today

Method:

- One row per `outputs.folders[*].files[*]` entry.
- "registered today" comes from running plug 1.3.1's own `collect_outputs` on two runs and matching each entry's
  expanded paths. The runs are the smoke run (Audited, Watson, `fit_on` all) and the driven run (your working set, three
  methods, `fit_on` clean).
- "in smoke / driven run" says whether a file of the entry exists there.
- The proposed keys:
  - keep the 17;
  - move the accidental edge-free registrations to `edge_free_evidence`;
  - add `point_stereonets`, `fisher_tables`, `dips_export`, `point_stereonets_record`, `set_probability`,
    `direct_toppling`, `kinematic_tables_by_class`, `edge_clouds` and `labeled_cloud`;
  - never register `.pdf` twins or internal arrays;
  - read `progress.json` live rather than registering it.

| count | |
|---|---|
| 144 | entries (figure 46, table 38, point cloud 30, record 20, status 10) |
| 62 | registered today by one of the 17 keys, 5 of them by accident (edge-free under `joint_set_figures` / `joint_set_search`) |
| 82 | not registered today |
| 0 | files on disk in either run that no entry names (the JSON's list was complete for both runs) |

| folder | file | kind | condition | registered today | proposed key | in smoke run | in driven run | CSV header (JSON) |
|---|---|---|---|---|---|---|---|---|
| . | `config_used.json` | record | always | config_used | keep `config_used` | yes | yes | - |
| . | `manifest.json` | record | always | run_manifest | keep `run_manifest` | yes | yes | - |
| . | `resolved_run.json` | record | always | run_card | keep `run_card` | yes | yes | - |
| . | `progress.json` | status | progress.file=true | no | status: read live (not an artifact) | yes | yes | - |
| 01_ingest | `points_xyz.npy` | point_cloud | always | no | not registered (internal array) | yes | yes | - |
| 01_ingest | `extras.npz` | point_cloud | always | no | not registered (internal array) | yes | yes | - |
| 01_ingest | `columns.json` | record | always | ingest | keep `ingest` | yes | yes | - |
| 01_ingest | `spacing.json` | record | always | ingest | keep `ingest` | yes | yes | - |
| 01_ingest | `_DONE.json` | status | always | stage_reports | keep `stage_reports` | yes | yes | - |
| 02_orientation | `orientation.json` | record | always | orientation | keep `orientation` | yes | yes | - |
| 02_orientation | `points_xyz.npy` | point_cloud | data: a rotation was applied: orientation.rotation is set, or the operator chose [2] at the local-frame prompt | no | not registered (internal array) | no | no | - |
| 02_orientation | `extras_rotated.npz` | point_cloud | data: a rotation was applied and the ingest extras hold the vector group Nx, Ny, Nz | no | not registered (internal array) | no | no | - |
| 02_orientation | `_BLOCKED.json` | status | data: 02 stopped with a SystemExit (e.g. orientation unresolved under --yes); partial state | no | ? | no | no | - |
| 02_orientation | `_DONE.json` | status | always | stage_reports | keep `stage_reports` | yes | yes | - |
| 03_facets | `facets.csv` | table | always | facets | keep `facets` | yes | yes | 3 variants; e.g. facet_id, n_points, nx, ny, nz, d, cx, cy, cz, rms_m, area_m2, cov_xx, cov_yy, cov_zz, cov_xy, cov_xz, cov_yz, joint_set |
| 03_facets | `joint_sets.csv` | table | always | joint_sets | keep `joint_sets` | yes | yes | set_id, dip_deg, dipdir_deg, kappa, n_facets, total_area_m2, kappa_censored |
| 03_facets | `joint_set_membership.csv` | table | always | joint_sets | keep `joint_sets` | yes | yes | facet_id, set_id, max_posterior, second_posterior, posterior_gap, entropy |
| 03_facets | `outward_orientation.json` | record | always | orientation | keep `orientation` | yes | yes | - |
| 03_facets | `labeled_cloud.txt` | point_cloud | always | no | labeled_cloud (06 only; 03/04/05 copies not registered) | yes | yes | - |
| 03_facets | `labeled_cloud.las` | point_cloud | laspy present | no | labeled_cloud (06 only; 03/04/05 copies not registered) | yes | yes | - |
| 03_facets | `point_attrs.npz` | point_cloud | always | no | not registered (internal array) | yes | yes | - |
| 03_facets | `_DONE.json` | status | always | stage_reports | keep `stage_reports` | yes | yes | - |
| 03_facets/joint_sets/<method> | `centres.csv` | table | joint_sets.em_mode="multi_start" | joint_set_search | keep `joint_set_search` | yes | yes | 3 variants; e.g. K, set_id, dip_deg, dipdir_deg, axis_x, axis_y, axis_z, weight, n_facets, total_area_m2, dispersion_stat, dispersion, mean_axial_angle_deg |
| 03_facets/joint_sets/<method> | `assignments.csv` | table | joint_sets.em_mode="multi_start" | joint_set_search | keep `joint_set_search` | yes | yes | 3 variants; e.g. K, facet_id, set_id, axial_angle_deg, posterior, entropy |
| 03_facets/joint_sets/<method> | `per_k.csv` | table | joint_sets.em_mode="multi_start" | joint_set_search | keep `joint_set_search` | yes | yes | 3 variants; e.g. K, fitted, score, valid, component_counts, restart_verdict, stop_reason, starts_used, n_in_best_basin, n_basins, n_competing, unseen_basin_m... |
| 03_facets/joint_sets/<method> | `criteria.csv` | table | joint_sets.em_mode="multi_start" | joint_set_search | keep `joint_set_search` | yes | yes | criterion, K, value, suggested_K, suggestion_rule, eligible, rule_statistic, n_facets_evaluated, replicates_ok, note |
| 03_facets/joint_sets/<method> | `stereonet_<method>.png` | figure | joint_sets.em_mode="multi_start" | joint_set_figures | keep `joint_set_figures` | yes | yes | - |
| 03_facets/joint_sets/<method> | `criteria_plot_data.json` | record | joint_sets.em_mode="multi_start" | joint_set_search | keep `joint_set_search` | yes | yes | - |
| 03_facets/joint_sets/<method> | `criteria_<method>.png` | figure | joint_sets.em_mode="multi_start" | joint_set_figures | keep `joint_set_figures` | yes | yes | - |
| 03_facets/joint_sets/<method> | `manifest.json` | record | joint_sets.em_mode="multi_start" | joint_set_search | keep `joint_set_search` | yes | yes | - |
| 03_facets/joint_sets | `comparison.csv` | table | joint_sets.em_mode="multi_start"; data: two or more methods ran (03 _DONE.json stats.joint_sets.method_outp... | joint_set_search | keep `joint_set_search` | no | yes | method_a, method_b, K, set_a, set_b, matched, axial_angle_deg, n_facets_both, area_m2_both, n_facets_a, n_facets_b, dip_a, dipdir_a, dip_b, dipdir_b, ari |
| 03_facets/joint_sets/edge_free | `stereonet_all.png` | figure | joint_sets.fit_on="clean" | joint_set_figures | edge_free_evidence (today: joint_set_figures) | no | yes | - |
| 03_facets/joint_sets/edge_free | `stereonet_clean.png` | figure | joint_sets.fit_on="clean" | joint_set_figures | edge_free_evidence (today: joint_set_figures) | no | yes | - |
| 03_facets/joint_sets/edge_free | `stereonet_edge.png` | figure | joint_sets.fit_on="clean" | joint_set_figures | edge_free_evidence (today: joint_set_figures) | no | yes | - |
| 03_facets/joint_sets/edge_free | `stereonet_comparison.png` | figure | joint_sets.fit_on="clean" | joint_set_figures | edge_free_evidence (today: joint_set_figures) | no | yes | - |
| 03_facets/joint_sets/edge_free | `stereonet_all.pdf` | figure | joint_sets.fit_on="clean", stereonets.vector=true | no | not registered (pdf twin of a png) | no | no | - |
| 03_facets/joint_sets/edge_free | `stereonet_clean.pdf` | figure | joint_sets.fit_on="clean", stereonets.vector=true | no | not registered (pdf twin of a png) | no | no | - |
| 03_facets/joint_sets/edge_free | `stereonet_edge.pdf` | figure | joint_sets.fit_on="clean", stereonets.vector=true | no | not registered (pdf twin of a png) | no | no | - |
| 03_facets/joint_sets/edge_free | `stereonet_comparison.pdf` | figure | joint_sets.fit_on="clean", stereonets.vector=true | no | not registered (pdf twin of a png) | no | no | - |
| 03_facets/joint_sets/edge_free | `fit_edge_class.npz` | point_cloud | joint_sets.fit_on="clean" | no | not registered (internal array) | no | yes | - |
| 03_facets/joint_sets/edge_free | `clean_facets.csv` | table | joint_sets.fit_on="clean" | no | edge_free_evidence | no | yes | facet_id, n_points, nx, ny, nz, d, cx, cy, cz, rms_m, area_m2, cov_xx, cov_yy, cov_zz, cov_xy, cov_xz, cov_yz |
| 03_facets/joint_sets/edge_free | `manifest.json` | record | joint_sets.fit_on="clean" | joint_set_search | edge_free_evidence (today: joint_set_search) | no | yes | - |
| 03_facets/joint_sets/edge_free | `fit_population.csv` | table | joint_sets.fit_on="clean" | no | edge_free_evidence | no | yes | facet_id, n_points, n_clean, in_fit, assigned_by, set_id |
| 04_edges | `edges.csv` | table | always | edges | keep `edges` | yes | yes | 2 variants; e.g. edge_id, f1, f2, set1, set2, vx, vy, vz, trend_deg, plunge_deg, sigma_deg, length_m, x0, y0, z0, x1, y1, z1, internormal_deg, support_frac, ... |
| 04_edges | `chains.csv` | table | always | edges | keep `edges` | yes | yes | 2 variants; e.g. chain_id, n_edges, total_length_m, span_m, trend_deg, plunge_deg, sigma_deg, score, score_disp, convexity, class_num, is_duplicate, duplicat... |
| 04_edges | `degenerate_contacts.csv` | table | always | edges | keep `edges` | yes | yes | 2 variants; e.g. f1, f2, contacts, reason, overlap_m |
| 04_edges | `merge_candidates.csv` | table | always | edges | keep `edges` | yes | yes | f1, f2, contacts, internormal_deg |
| 04_edges | `labeled_cloud.txt` | point_cloud | always | no | labeled_cloud (06 only; 03/04/05 copies not registered) | yes | yes | - |
| 04_edges | `labeled_cloud.las` | point_cloud | laspy present | no | labeled_cloud (06 only; 03/04/05 copies not registered) | yes | yes | - |
| 04_edges | `point_attrs.npz` | point_cloud | always | no | not registered (internal array) | yes | yes | - |
| 04_edges | `_DONE.json` | status | always | stage_reports | keep `stage_reports` | yes | yes | - |
| 05_stereonet | `centreline.csv` | table | always | kinematic_tables | keep `kinematic_tables` | yes | yes | s_m, x, y, local_dip, local_dipdir, resultant |
| 05_stereonet | `sectors.csv` | table | always | kinematic_tables | keep `kinematic_tables` | yes | yes | 2 variants; e.g. sector_id, s_start_m, s_end_m, length_m, n_points, dip_deg, dipdir_deg, resultant |
| 05_stereonet | `sector_kinematics.csv` | table | data: more than one sector holds a defined chain (05 _DONE.json stats.sectors has more than one row) | no | ? | no | no | sector_id, s_start_m, s_end_m, face_dip, face_dipdir, n_chains, length_m, wedge_feasible_frac_length, convex_feasible_frac, concave_feasible_frac |
| 05_stereonet | `lineations.csv` | table | data: at least one chain enters the lineation analysis | no | ? | no | no | 2 variants; e.g. chain_id, trend, plunge, length_m, convexity, sigma_deg, score, score_disp, daylights, above_friction, wedge_feasible, local_face_dip, local... |
| 05_stereonet | `edges_wedge_feasible.csv` | table | data: some chain is wedge-feasible (05 _DONE.json stats.n_feasible_chains > 0) | no | ? | no | no | 2 variants; e.g. chain_id, trend, plunge, length_m, convexity, sigma_deg, score, score_disp, daylights, above_friction, wedge_feasible, local_face_dip, local... |
| 05_stereonet | `hinge_candidates.csv` | table | data: some chain has hinge_candidate 1 (05 _DONE.json stats.toppling_edges.n_hinge_candidates > 0) | no | ? | no | no | 2 variants; e.g. chain_id, trend, plunge, length_m, convexity, sigma_deg, score, score_disp, daylights, above_friction, wedge_feasible, local_face_dip, local... |
| 05_stereonet | `face_orientation.json` | record | always | kinematics | keep `kinematics` | yes | yes | - |
| 05_stereonet | `kinematics_record.json` | record | always | kinematics | keep `kinematics` | yes | yes | - |
| 05_stereonet | `kinematic_summary.json` | record | always | kinematics | keep `kinematics` | yes | yes | - |
| 05_stereonet | `stereonet_panels.png` | figure | always | stereonet_figures | keep `stereonet_figures` | yes | yes | - |
| 05_stereonet | `stereonet_panels.pdf` | figure | stereonet.save_pdf=true | no | not registered (pdf twin of a png) | yes | yes | - |
| 05_stereonet | `panel_A_convex.png` | figure | stereonet.save_individual_panels=true | stereonet_figures | keep `stereonet_figures` | yes | yes | - |
| 05_stereonet | `panel_A_convex.pdf` | figure | stereonet.save_individual_panels=true, stereonet.save_pdf=true | no | not registered (pdf twin of a png) | yes | yes | - |
| 05_stereonet | `panel_B_concave.png` | figure | stereonet.save_individual_panels=true | stereonet_figures | keep `stereonet_figures` | yes | yes | - |
| 05_stereonet | `panel_B_concave.pdf` | figure | stereonet.save_individual_panels=true, stereonet.save_pdf=true | no | not registered (pdf twin of a png) | yes | yes | - |
| 05_stereonet | `panel_E_uncertain.png` | figure | stereonet.save_individual_panels=true | stereonet_figures | keep `stereonet_figures` | yes | yes | - |
| 05_stereonet | `panel_E_uncertain.pdf` | figure | stereonet.save_individual_panels=true, stereonet.save_pdf=true | no | not registered (pdf twin of a png) | yes | yes | - |
| 05_stereonet | `panel_F_convexity_NA.png` | figure | stereonet.save_individual_panels=true; data: some analysed chain has convexity NA (default kinematics mode) | no | ? | no | no | - |
| 05_stereonet | `panel_F_convexity_NA.pdf` | figure | stereonet.save_individual_panels=true, stereonet.save_pdf=true; data: some analysed chain has convexity NA ... | no | not registered (pdf twin of a png) | no | no | - |
| 05_stereonet | `stereonet_planes.png` | figure | data: 03 facets.csv has at least one row | stereonet_figures | keep `stereonet_figures` | yes | yes | - |
| 05_stereonet | `stereonet_planes.pdf` | figure | stereonet.save_pdf=true; data: 03 facets.csv has at least one row | no | not registered (pdf twin of a png) | yes | yes | - |
| 05_stereonet | `stereonet_panels_sector<n>.png` | figure | stereonet.per_sector_figures=true; data: two or more sectors, and sector n has a defined face and at least ... | no | ? | no | no | - |
| 05_stereonet | `stereonet_planes_sector<n>.png` | figure | stereonet.per_sector_figures=true; data: as stereonet_panels_sector<n>.png, and at least 10 facets lie in s... | no | ? | no | no | - |
| 05_stereonet | `labeled_cloud.txt` | point_cloud | always | no | labeled_cloud (06 only; 03/04/05 copies not registered) | yes | yes | - |
| 05_stereonet | `labeled_cloud.las` | point_cloud | laspy present | no | labeled_cloud (06 only; 03/04/05 copies not registered) | yes | yes | - |
| 05_stereonet | `point_attrs.npz` | point_cloud | always | no | not registered (internal array) | yes | yes | - |
| 05_stereonet | `edges_wedge_feasible.txt` | point_cloud | always | no | edge_clouds | yes | yes | - |
| 05_stereonet | `edges_wedge_feasible.las` | point_cloud | data: the subset holds at least one point; laspy present | no | edge_clouds | no | no | - |
| 05_stereonet | `edges_feasible_convex.txt` | point_cloud | always | no | edge_clouds | yes | yes | - |
| 05_stereonet | `edges_feasible_convex.las` | point_cloud | data: the subset holds at least one point; laspy present | no | edge_clouds | no | no | - |
| 05_stereonet | `edges_feasible_concave.txt` | point_cloud | always | no | edge_clouds | yes | yes | - |
| 05_stereonet | `edges_feasible_concave.las` | point_cloud | data: the subset holds at least one point; laspy present | no | edge_clouds | no | no | - |
| 05_stereonet | `facet_kinematics.csv` | table | kinematics.legacy_mode=false; data: 03 facets.csv has at least one row | kinematic_tables | keep `kinematic_tables` | yes | yes | facet_id, joint_set, area_m2, sector_id, excluded, face_source, local_face_support, local_face_dip, local_face_dipdir, local_face_nz, face_side_status, prima... |
| 05_stereonet | `wedge_chains.csv` | table | kinematics.legacy_mode=false; data: at least one chain enters the lineation analysis | no | ? | no | no | chain_id, length_m, length_sum_legacy_m, convexity, edge_category, category_purity, parent_sets, set_pair, set_pair_purity, facet_pair, facet_pair_purity, di... |
| 05_stereonet | `wedge_by_class_and_pair.csv` | table | kinematics.legacy_mode=false | no | kinematic_tables_by_class | yes | yes | population, convexity, set_pair, n_candidates, n_eligible, n_tested, n_undefined, n_feasible, length_tested_m, length_feasible_m, feasible_frac_count, feasib... |
| 05_stereonet | `planar_toppling_by_set.csv` | table | kinematics.legacy_mode=false | no | kinematic_tables_by_class | yes | yes | mode, set_id, role, n_facets, n_tested, n_undefined, n_feasible, area_tested_m2, area_feasible_m2, feasible_frac_count, feasible_frac_area |
| 05_stereonet | `kinematic_tables.json` | record | kinematics.legacy_mode=false | no | kinematic_tables_by_class | yes | yes | - |
| 05_stereonet | `set_probability.csv` | table | kinematics.legacy_mode=false, kinematics.set_probability=true | no | set_probability | yes | yes | scope, sector_id, face_dip, face_dipdir, face_status, mode, set_id, role, set_to_face_angle_deg, face_parallel_candidate, n_clean_facets, n_eff, mean_dip, me... |
| 05_stereonet | `set_probability.json` | record | kinematics.legacy_mode=false, kinematics.set_probability=true | no | set_probability | yes | yes | - |
| 05_stereonet | `set_probability.png` | figure | kinematics.legacy_mode=false, kinematics.set_probability=true | stereonet_figures | set_probability (today: stereonet_figures) | yes | yes | - |
| 05_stereonet | `set_probability.pdf` | figure | kinematics.legacy_mode=false, kinematics.set_probability=true, stereonets.vector=true | no | not registered (pdf twin of a png) | no | no | - |
| 05_stereonet | `direct_toppling_chains.csv` | table | kinematics.legacy_mode=false, kinematics.direct_toppling=true | no | direct_toppling | yes | yes | chain_id, convexity, set_pair, length_m, trend, plunge, test_face_dip, test_face_dipdir, face_status, chain_undefined_reason, n_parent_facets, n_adjacent_fac... |
| 05_stereonet | `direct_toppling_by_class_and_pair.csv` | table | kinematics.legacy_mode=false, kinematics.direct_toppling=true | no | direct_toppling | yes | yes | population, convexity, set_pair, n_candidates, n_eligible, n_tested, n_undefined, n_zone1, n_zone2, n_zone3, n_feasible_direct, n_feasible_direct_observed_ba... |
| 05_stereonet | `direct_toppling.json` | record | kinematics.legacy_mode=false, kinematics.direct_toppling=true | no | direct_toppling | yes | yes | - |
| 05_stereonet | `direct_toppling.png` | figure | kinematics.legacy_mode=false, kinematics.direct_toppling=true | stereonet_figures | direct_toppling (today: stereonet_figures) | yes | yes | - |
| 05_stereonet | `direct_toppling.pdf` | figure | kinematics.legacy_mode=false, kinematics.direct_toppling=true, stereonets.vector=true | no | not registered (pdf twin of a png) | no | no | - |
| 05_stereonet | `edges_direct_toppling_convex.txt` | point_cloud | kinematics.legacy_mode=false, kinematics.direct_toppling=true | no | direct_toppling | yes | yes | - |
| 05_stereonet | `edges_direct_toppling_convex.las` | point_cloud | kinematics.legacy_mode=false, kinematics.direct_toppling=true; data: the subset holds at least one point; l... | no | direct_toppling | no | no | - |
| 05_stereonet | `edges_direct_toppling_concave.txt` | point_cloud | kinematics.legacy_mode=false, kinematics.direct_toppling=true | no | direct_toppling | yes | yes | - |
| 05_stereonet | `edges_direct_toppling_concave.las` | point_cloud | kinematics.legacy_mode=false, kinematics.direct_toppling=true; data: the subset holds at least one point; l... | no | direct_toppling | no | no | - |
| 05_stereonet | `_DONE.json` | status | always | stage_reports | keep `stage_reports` | yes | yes | - |
| 06_hazard | `grid_cells_<mode>.csv` | table | hazard.legacy_mode=false | hazard_tables | keep `hazard_tables` | yes | yes | 2 variants; e.g. cell_id, iu, iv, u_center, v_center, n_points, n_rock_points, n_edge_points, edge_length_m, n_chains, n_facets, local_dip, local_dipdir, loc... |
| 06_hazard | `map_<mode>_<name>.png` | figure | hazard.legacy_mode=false | hazard_maps | keep `hazard_maps` | yes | yes | - |
| 06_hazard | `map_<mode>_<name>.pdf` | figure | hazard.legacy_mode=false, hazard.save_pdf=true | no | not registered (pdf twin of a png) | yes | yes | - |
| 06_hazard | `nodes.csv` | table | hazard.legacy_mode=false, point_density.enabled=true; data: the per-point radius is above 0 (an answer 0 at... | hazard_tables | keep `hazard_tables` | yes | yes | node_id, x, y, z, n_points_voxel, rock_area_m2, wedge_frac, wedge_frac_status, wedge_frac_support_total, wedge_frac_support_defined, wedge_frac_support_undef... |
| 06_hazard | `labeled_cloud.txt` | point_cloud | hazard.legacy_mode=false | no | labeled_cloud (06 only; 03/04/05 copies not registered) | yes | yes | - |
| 06_hazard | `labeled_cloud.las` | point_cloud | hazard.legacy_mode=false; laspy present | no | labeled_cloud (06 only; 03/04/05 copies not registered) | yes | yes | - |
| 06_hazard | `point_attrs.npz` | point_cloud | hazard.legacy_mode=false; data: 06 has per-point columns to write: hazard.grid_modes holds face, or the per... | no | not registered (internal array) | yes | yes | - |
| 06_hazard | `edge_lengths.csv` | table | hazard.legacy_mode=false | hazard_tables | keep `hazard_tables` | yes | yes | chain_id, convexity, length_union_m, length_sum_legacy_m, trend_deg, plunge_deg, set_pair, primary_eligible, wedge_primary_status, wedge_primary_feasible, al... |
| 06_hazard | `edge_length_distribution.png` | figure | hazard.legacy_mode=false | hazard_maps | keep `hazard_maps` | yes | yes | - |
| 06_hazard | `edge_length_distribution.pdf` | figure | hazard.legacy_mode=false, hazard.save_pdf=true | no | not registered (pdf twin of a png) | yes | yes | - |
| 06_hazard | `set_spacing.csv` | table | hazard.legacy_mode=false | hazard_tables | keep `hazard_tables` | yes | yes | set_id, n_facets, median_spacing_m |
| 06_hazard | `LAYER_GUIDE.txt` | record | hazard.legacy_mode=false | layer_guide | keep `layer_guide` | yes | yes | - |
| 06_hazard | `_DONE.json` | status | hazard.legacy_mode=false | stage_reports | keep `stage_reports` | yes | yes | - |
| 06_hazard | `grid_cells_<mode>.csv` | table | hazard.legacy_mode=true | hazard_tables | keep `hazard_tables` | yes | yes | 1 variants; e.g. cell_id, iu, iv, u_center, v_center, n_points, local_dip, local_dipdir, local_src, toppling_frac, convex_density, concave_density, p21_inten... |
| 06_hazard | `map_<mode>_<name>.png` | figure | hazard.legacy_mode=true | hazard_maps | keep `hazard_maps` | yes | yes | - |
| 06_hazard | `map_<mode>_<name>.pdf` | figure | hazard.legacy_mode=true, hazard.save_pdf=true | no | not registered (pdf twin of a png) | yes | yes | - |
| 06_hazard | `map_<mode>_<name>.png` | figure | hazard.legacy_mode=true, hazard.friction_sweep_deg=[25.0, 30.0, 35.0, 40.0] | hazard_maps | keep `hazard_maps` | yes | yes | - |
| 06_hazard | `map_<mode>_<name>.pdf` | figure | hazard.legacy_mode=true, hazard.friction_sweep_deg=[25.0, 30.0, 35.0, 40.0], hazard.save_pdf=true | no | not registered (pdf twin of a png) | yes | yes | - |
| 06_hazard | `labeled_cloud.txt` | point_cloud | hazard.legacy_mode=true | no | labeled_cloud (06 only; 03/04/05 copies not registered) | yes | yes | - |
| 06_hazard | `labeled_cloud.las` | point_cloud | hazard.legacy_mode=true; laspy present | no | labeled_cloud (06 only; 03/04/05 copies not registered) | yes | yes | - |
| 06_hazard | `point_attrs.npz` | point_cloud | hazard.legacy_mode=true; data: 06 has per-point columns to write: hazard.grid_modes holds face, or the per-... | no | not registered (internal array) | yes | yes | - |
| 06_hazard | `edge_lengths.csv` | table | hazard.legacy_mode=true | hazard_tables | keep `hazard_tables` | yes | yes | chain_id, convexity, total_length_m, trend_deg, plunge_deg |
| 06_hazard | `edge_length_distribution.png` | figure | hazard.legacy_mode=true | hazard_maps | keep `hazard_maps` | yes | yes | - |
| 06_hazard | `edge_length_distribution.pdf` | figure | hazard.legacy_mode=true, hazard.save_pdf=true | no | not registered (pdf twin of a png) | yes | yes | - |
| 06_hazard | `set_spacing.csv` | table | hazard.legacy_mode=true | hazard_tables | keep `hazard_tables` | yes | yes | set_id, n_facets, median_spacing_m |
| 06_hazard | `LAYER_GUIDE.txt` | record | hazard.legacy_mode=true | layer_guide | keep `layer_guide` | yes | yes | - |
| 06_hazard | `_DONE.json` | status | hazard.legacy_mode=true | stage_reports | keep `stage_reports` | yes | yes | - |
| analysis/stereonets | `stereonet_all.png` | figure | stereonets.enabled=true | no | point_stereonets | yes | yes | - |
| analysis/stereonets | `stereonet_clean.png` | figure | stereonets.enabled=true | no | point_stereonets | yes | yes | - |
| analysis/stereonets | `stereonet_edge.png` | figure | stereonets.enabled=true | no | point_stereonets | yes | yes | - |
| analysis/stereonets | `stereonet_comparison.png` | figure | stereonets.enabled=true | no | point_stereonets | yes | yes | - |
| analysis/stereonets | `stereonet_all.pdf` | figure | stereonets.enabled=true, stereonets.vector=true | no | not registered (pdf twin of a png) | no | no | - |
| analysis/stereonets | `stereonet_clean.pdf` | figure | stereonets.enabled=true, stereonets.vector=true | no | not registered (pdf twin of a png) | no | no | - |
| analysis/stereonets | `stereonet_edge.pdf` | figure | stereonets.enabled=true, stereonets.vector=true | no | not registered (pdf twin of a png) | no | no | - |
| analysis/stereonets | `stereonet_comparison.pdf` | figure | stereonets.enabled=true, stereonets.vector=true | no | not registered (pdf twin of a png) | no | no | - |
| analysis/stereonets | `fisher_points.csv` | table | stereonets.enabled=true | no | fisher_tables | yes | yes | set_id, population, n, mean_dip, mean_dip_direction, fisher_k, k_status, theta63_fisher, theta95_fisher, theta63_empirical, theta95_empirical, mean_shift_vs_... |
| analysis/stereonets | `fisher_facets.csv` | table | stereonets.enabled=true | no | fisher_tables | yes | yes | set_id, population, n, mean_dip, mean_dip_direction, fisher_k, k_status, theta63_fisher, theta95_fisher, theta63_empirical, theta95_empirical, mean_shift_vs_... |
| analysis/stereonets | `plot_data.json` | record | stereonets.enabled=true | no | point_stereonets_record | yes | yes | - |
| analysis/stereonets | `dips_facets.csv` | table | stereonets.enabled=true, stereonets.dips_export=true | no | dips_export | yes | yes | facet_id, dip, dip_direction, set_id, area_m2 |
| analysis/stereonets | `dips_points.csv` | table | stereonets.enabled=true, stereonets.dips_export=true | no | dips_export | yes | yes | dip, dip_direction, set_id, population |
| analysis/stereonets | `manifest.json` | record | stereonets.enabled=true | no | point_stereonets_record | yes | yes | - |
| analysis/stereonets | `FAILED.json` | status | stereonets.enabled=true; data: S-1 raised an exception or SystemExit; partial state | no | point_stereonets_record | no | no | - |

### 9.2 Result views, in the order the briefing wants them surfaced

Presence counts the files of the entry in the smoke run and in the driven run. A 0 in the smoke run is expected for
`edge_free/` (`fit_on` all) and for the single-method smoke run.

| view | file | JSON entry, kind | meaning (JSON) | files in smoke / driven run | CSV header (JSON) |
|---|---|---|---|---|---|
| 03 | `03_facets/joint_sets/<method>/stereonet_<method>.png` | `outputs.folders[03_facets/joint_sets/<method>].files[4]`, figure | The stereonet of this method's sets. | 1 / 7 | - |
| 03 | `03_facets/joint_sets/<method>/criteria_<method>.png` | `outputs.folders[03_facets/joint_sets/<method>].files[6]`, figure | The K-criteria figure of this method, drawn from criteria_plot_data.json. | 1 / 3 | - |
| 03 | `03_facets/joint_sets/edge_free/stereonet_comparison.png` | `outputs.folders[03_facets/joint_sets/edge_free].files[3]`, figure | The ALL, CLEAN and EDGE density stereonets side by side. | 0 / 1 | - |
| 03 | `03_facets/joint_sets.csv` | `outputs.folders[03_facets].files[1]`, table | One row per adopted joint set (dip, dip direction, kappa, facets, area, kappa_censored); a single set_id -1 row (axial summary) when no set is resolve | 1 / 1 | set_id, dip_deg, dipdir_deg, kappa, n_facets, total_area_m2, kappa_censored |
| analysis/stereonets | `analysis/stereonets/stereonet_comparison.png` | `outputs.folders[analysis/stereonets].files[3]`, figure | The ALL, CLEAN and EDGE density stereonets side by side. | 1 / 1 | - |
| analysis/stereonets | `analysis/stereonets/fisher_points.csv` | `outputs.folders[analysis/stereonets].files[8]`, table | Per set and point population (ALL, CLEAN, EDGE): count, Fisher mean, k and cones, empirical cones and the mean's shift against ALL. | 1 / 1 | set_id, population, n, mean_dip, mean_dip_direction, fisher_k, k_status, theta63_fisher, theta95_fisher, theta63_empirical, theta95_empirical, mean_shift_vs_all_deg |
| analysis/stereonets | `analysis/stereonets/dips_points.csv` | `outputs.folders[analysis/stereonets].files[12]`, table | Point normals for Dips per population (each cut to a seeded subsample of stereonets.dips_max_points when above 0): dip, dip direction, set id, populat | 1 / 1 | dip, dip_direction, set_id, population |
| analysis/stereonets | `analysis/stereonets/dips_facets.csv` | `outputs.folders[analysis/stereonets].files[11]`, table | Facet poles for Dips: facet id, dip, dip direction, set id, area. | 1 / 1 | facet_id, dip, dip_direction, set_id, area_m2 |
| 05 | `05_stereonet/stereonet_panels.png` | `outputs.folders[05_stereonet].files[9]`, figure | The multi-panel stereonet of the edge lineations with the kinematic screening envelopes. | 1 / 1 | - |
| 05 | `05_stereonet/wedge_by_class_and_pair.csv` | `outputs.folders[05_stereonet].files[34]`, table | Counts, lengths and feasible fractions of both wedge populations by convexity class and set pair (from wedge_chains.csv). | 1 / 1 | population, convexity, set_pair, n_candidates, n_eligible, n_tested, n_undefined, n_feasible, length_tested_m, length_feasible_m, feasible_frac_count, feasible_frac_length |
| 05 | `05_stereonet/set_probability.csv` | `outputs.folders[05_stereonet].files[37]`, table | Per scope (global face, sectors), mode and set: the Fisher and empirical probability of kinematic instability (orientation only) with its support and  | 1 / 1 | scope, sector_id, face_dip, face_dipdir, face_status, mode, set_id, role, set_to_face_angle_deg, face_parallel_candidate, n_clean_facets, n_eff, mean_dip, mean_dipdir, fisher_k_area, fisher_k_count, k_status, p_fisher_area, p_fisher_count, p_empirical_area, p_empirical_count, critical_dip_p50_fisher, critical_dip_p50_facets, n_facets_in_scope, zone_fraction_uniform, status, reason |
| 05 | `05_stereonet/set_probability.png` | `outputs.folders[05_stereonet].files[39]`, figure | One equal-area panel per set computed for the global scope (a note frame when there is none) with its planar and toppling probabilities. | 1 / 1 | - |
| 05 | `05_stereonet/direct_toppling_by_class_and_pair.csv` | `outputs.folders[05_stereonet].files[42]`, table | Counts, lengths and feasible fractions of direct toppling per population, convexity class and set pair. | 1 / 1 | population, convexity, set_pair, n_candidates, n_eligible, n_tested, n_undefined, n_zone1, n_zone2, n_zone3, n_feasible_direct, n_feasible_direct_observed_base, n_feasible_oblique, length_tested_m, length_zone1_m, length_zone2_m, length_zone3_m, length_feasible_direct_m, length_feasible_direct_observed_base_m, length_feasible_oblique_m, feasible_direct_frac_count, feasible_direct_frac_length, feas |
| 05 | `05_stereonet/direct_toppling.png` | `outputs.folders[05_stereonet].files[44]`, figure | The global-face net with zones 1-3, the friction cone, the face great circle, the primary-tested chains (feasible ones ringed) and the base-plane pole | 1 / 1 | - |
| 05 | `05_stereonet/planar_toppling_by_set.csv` | `outputs.folders[05_stereonet].files[35]`, table | Counts, areas and feasible fractions of planar sliding and flexural toppling per joint set (from facet_kinematics.csv). | 1 / 1 | mode, set_id, role, n_facets, n_tested, n_undefined, n_feasible, area_tested_m2, area_feasible_m2, feasible_frac_count, feasible_frac_area |
| 05 | `05_stereonet/edges_<name>.txt` | `outputs.folders[05_stereonet].files[26]`, point_cloud | The labeled cloud restricted to the on-edge points of wedge-feasible chains (header only when empty). | 5 / 5 | - |
| 06 | `06_hazard/map_<mode>_<name>.png` | `outputs.folders[06_hazard].files[1]`, figure | The <name> layer mapped on the <mode> grid. names: convex_density, concave_density, p21_intensity, block_proxy_m, mean_edge_len_m, toppling_frac, planar_frac, wedge_frac, wedge_frac_all_edge, wedge_cvx_dens, wedge_cvx_dens_all_edge | 22 / 22 | - |
| 06 | `06_hazard/grid_cells_<mode>.csv` | `outputs.folders[06_hazard].files[0]`, table | One row per occupied cell of the <mode> grid: geometry, counts, the local face, every H4 field with status, supports, coverage, numerator and denomina | 2 / 2 | 2 variants; last: cell_id, iu, iv, u_center, v_center, n_points, n_rock_points, n_edge_points, edge_length_m, n_chains, n_facets, local_dip, local_dipdir, local_src, local_face_nz, local_face_status, local_face_legacy_fold_would_fire, local_face_support, rock_area_m2, edge_length_nonrock_m, wedge_frac, wedge_frac_status, wedge_frac_support_total, wedge_frac_support_defined, wedge_frac_support_unde |
| 06 | `06_hazard/labeled_cloud.txt` | `outputs.folders[06_hazard].files[4]`, point_cloud | The labeled cloud in ASCII with the per-point attributes up to 06 (cell_* of the face grid, pt_* fields). | 1 / 1 | - |
| records | `resolved_run.json` | `outputs.folders[.].files[2]`, record | The run's identity card: where each stage was resolved from, the config hash and the status (in_progress, completed or stopped_at_<stage>). | 1 / 1 | - |
| records | `config_used.json` | `outputs.folders[.].files[0]`, record | The configuration this invocation used, written before any stage (keys at default left out by the save rule; stereonets.enabled effective); not a reus | 1 / 1 | - |
| records | `<stage>/_DONE.json` | `outputs.folders[01_ingest].files[4]`, status | The completion marker: finish time, elapsed seconds, the stage's stats and output_fingerprints of every other file in the folder (*.tmp excluded). | 6 / 6 | - |

Notes:

- **Figures** carry no header. **Point clouds** (`edges_*.txt`, labeled clouds) start with `//X,Y,Z` and the extras
  (`outputs.rules[10]`); "Open in CloudCompare" applies to them (section 10).
- **`set_probability.png` and `direct_toppling.png`** are registered today, but under `stereonet_figures` and without
  their caveats (9b).
- **"Export for Dips"** = `analysis/stereonets/dips_points.csv` + `dips_facets.csv` (S-1; `stereonets.dips_export`
  default true). `dips_points.csv` is cut to a seeded subsample of `stereonets.dips_max_points` (default 100,000).
- **`analysis/stereonets/` is cleared and rewritten** by `python -m geohazard_pipeline.tools.stereonets <run>`
  (`outputs.rules[16]`). It exists only when 04 was computed in the invocation (`outputs.rules[2]`).

### 9b. Wording conflicts in what the lithocloud UI shows today for geohazard

**What was scanned.** I read these files in full: `engines/geohazard/engine.yaml`, `params_run.json`, `params_redo.json`, `presets_run.json`, `adapter.py` and `progress.py`. `params_run.json` has 116 fields. `params_redo.json` has 117: it is the run file with the `redo` field in front, so every later line number is 15 higher. In `adapter.py` I checked every `*_MESSAGE`, every `*_HELP`, every `AdapterError` text and every `print`; in `progress.py`, every printed line. In `app/lithocloud` I ran a case-insensitive grep for geohazard, hazard, kinematic, convex, concave, probability, stability, safe and undefined.

**Where the UI shows this text:**
- the engine card shows the name, with the description as its tooltip (`app/lithocloud/ui/engine_panel.py:431-436`);
- the action description is shown as a label (`engine_panel.py:542-545`);
- each param's help is a tooltip (`ui/param_form.py:195`);
- the preset warning is shown on the form (`engine_panel.py:666-667`);
- an artifact is listed only by its id, with a lineage tooltip of type, engine, action, params and inputs (`ui/artifact_tree.py:43-60, 106-108`).

Interactive runs print to their own console window, which closes when the process ends. The studio keeps only `adapter_error.txt` and `adapter_cancelled.txt` (`ui/job_runner.py:10-12, 184-198, 427-429`).

**Baseline.** The plug's text was written against pipeline dd806ff (`engine.yaml:20-22`). That is the base of S-1 (`DECISION_S1_2026-11-11.md:10`), so the text predates S-1, S-1b, S-2, F-1, F-2, F-3 and UI-1 (pipeline git log dd806ff..d338a77). Nothing in the plug uses "convex/concave reading", "probability", "susceptibility" or "index" in the sense of a result. Almost every finding below is therefore something missing, not a sentence that contradicts a rule.

**Rule IDs used below:**
- **R1:** convex edges = blocks in place: forward-hazard reading.
- **R2:** concave edges = blocks gone: back-analysis reading.
- **R3:** uncertain / no class is reported separately, in neither reading.
- **R4:** a set probability is the "probability of kinematic instability (orientation only)", never "probability of failure".
- **R5:** a kinematic result is kinematic susceptibility, not stability.
- **R6:** hazard layers are read side by side; there is never one hazard index.
- **R7:** undefined means not tested, never safe; undefined counts sit beside feasible counts.

#### 9b.1 Where the pipeline states each prescribed phrase (d338a77)

| rule | in DECISION_F1/F2/F3/S1 or ENGINE_INTERFACE | elsewhere in the pipeline | verdict |
|---|---|---|---|
| R1 | `DECISION_F1_2026-11-16.md:88-89` says only "convex: the forward-hazard reading". "Blocks in place" is in none of the four decisions and not in ENGINE_INTERFACE.md or engine_interface.json. | README.md:1994, 2056; MANUAL.md:1373 ("blocks still in place"), 1449; docs/HOW_TO_RUN.md:518-519, 560. Console literal "convex (blocks in place: forward-hazard reading)" in `kinematic_tables.py:151` (block 4.6c) and `direct_toppling.py:591` (block 4.6e). | Found. The "blocks in place" part comes from README, MANUAL, HOW_TO_RUN and the console, not from a decision. |
| R2 | DECISION_F1:88-89 says only "concave: the back-analysis reading". | README.md:1994-1995, 2056-2057; MANUAL.md:1374 ("where blocks have gone"), 1450; HOW_TO_RUN.md:519, 560; `kinematic_tables.py:153`; `direct_toppling.py:592`. | Same as R1. |
| R3 | DECISION_F1:88-89: "uncertain / no class: reported, in neither reading". DECISION_S1:67-69 defines "no class" at point level: edge_class -2 = convexity not available. | README.md:2057 ("reported separately, in neither reading (the 4.6c convention)"); MANUAL.md:1375-1376; `kinematic_tables.py:158`; `direct_toppling.py:593`. | Found. |
| R4 | `DECISION_F2_2026-11-17.md:7-8` and :79-80. ENGINE_INTERFACE.md:692 = `outputs.folders[05_stereonet].files[05_stereonet/set_probability.csv].meaning` (engine_interface.json:11617). | `set_probability.py:27` `STATEMENT`, written into set_probability.json (`set_probability.py:412`); README.md:2007; MANUAL.md:1386-1388; HOW_TO_RUN.md:526-527. | Found. See pipeline findings P1 and P2. |
| R5 | `DECISION_F3_2026-11-18.md:58-59`, definition 7, for direct toppling only. Not in ENGINE_INTERFACE.md; "susceptib" does not occur in engine_interface.json. | `direct_toppling.py:38` `STATEMENT`; README.md:2036; MANUAL.md:1420-1421; HOW_TO_RUN.md:547-548. For planar sliding only as a population name: `kinematics.py:21` "facet-scale planar-sliding kinematic susceptibility" (README.md:2363). | Stated only for direct toppling and in the planar name. No pipeline doc states it as a rule for every kinematic result. |
| R6 | Not in the four decisions. Not in ENGINE_INTERFACE.md: its LAYER_GUIDE.txt row at :722 (json:12551) reads "The plain-text guide to the 06 layers and files." | In code, and in one doc, AUDIT_ERRATA.md:6 ("06 writes density and fraction fields and no composite"): `config.py:717-718` ("no composite index -- layers are reported independently"); `s5_hazard.py:4-6`; `s5_hazard.py:1285-1286`, which is written into 06_hazard/LAYER_GUIDE.txt at `s5_hazard.py:2525-2526`. | The substance is in code and in LAYER_GUIDE.txt. No pipeline doc applies "side by side" to the 06 layers (it is used for the primary and all-edge fields, README.md:137 and PUBLICATION_RERUN_LIST.md:64), and "never one hazard index" is in none. |
| R7 | Not stated as "never safe" in the four decisions; DECISION_F2:51-52 has only "never a number", for NA probabilities. ENGINE_INTERFACE.md:196, 204 and 205 say only "undefined". The "beside" half is structural: `n_undefined` sits next to `n_feasible` in ENGINE_INTERFACE.md:689 and 690, and in the same row as `n_feasible_direct` (after `n_zone1`-`n_zone3`) in :697 (`outputs.folders[05_stereonet].files[...].columns`). | MANUAL.md:1082-1083 ("no answer ..., never "safe""), 1324-1327, 1338-1339; README.md:180-181 ("never a numerator, never "not feasible", never a silent zero"); docs/AUDIT_FINAL_ROLLUP.md:27. | Found in MANUAL, README and AUDIT_FINAL_ROLLUP, not in the named decisions. |

#### 9b.2 Current text that conflicts or falls short

The params and presets JSON files are generated: edit `engines/geohazard/tools/gen_params.py`, never the JSON (`engine.yaml:1-5`). `engine.yaml` itself is edited by hand.

| file:line | current text (trimmed) | conflicts with | proposed text |
|---|---|---|---|
| engine.yaml:19 | `name: Geohazard (structure & hazard)` | R6 (weak). A bare "hazard" on the engine card reads like one hazard result; the pipeline delivers separate layers (`s5_hazard.py:2-6`). | `name: Geohazard (structure & hazard layers)` |
| engine.yaml:24-26 | "Staged rock-slope pipeline: ingest, orientation, facets and joint sets, edges, stereonet and kinematics, hazard layers." | R5 and R6 are not stated. This text is the engine card tooltip. | "Staged rock-slope pipeline: ingest, orientation, facets and joint sets, edges, stereonet and kinematic screens (kinematic susceptibility, not stability), hazard layers (read side by side; no combined hazard index)." |
| engine.yaml:34-45 (run) and :72-77 (redo) | Describes the inputs, the form and the console; says nothing about how to read the results. | R1-R7 are all absent. Of the plug texts the UI shows (engine tooltip, action label, param tooltips, preset warning), this is the only always-visible one not tied to a single field or preset, so the only one that can carry all of them together today (see M1). | Add to both descriptions: "Reading the results: every kinematic result is kinematic susceptibility, not stability. Convex edges = blocks in place (forward-hazard reading); concave edges = blocks gone (back-analysis reading); uncertain / no-class edges are reported separately, in neither reading. Set probabilities are the probability of kinematic instability (orientation only), not a probability of failure. Undefined means not tested, never safe: read the undefined counts beside the feasible counts. The 06 maps are separate layers, read side by side; there is no combined hazard index." |
| params_run.json:798 (params_redo.json:813; gen_params.py:281-283) | "a face within this of dip 90 is face_side_ambiguous (its tests are undefined, never false)" | Half of R7: it says "never false" but not "not tested, never safe". It also leaves out the overhang case that the interface names (ENGINE_INTERFACE.md:196 = `config.blocks[kinematics].keys[kinematics.face_side_margin_deg].meaning`). | "kinematics.face_side_margin_deg: a face whose directed dip is within this of 90 is face_side_ambiguous, one steeper than 90 + this an overhang; their tests are undefined: not tested, never 'not feasible', never safe (counted beside the feasible items). >= 0 and below 90." |
| params_run.json:828 (redo :843; gen_params.py:291-294) | "a facet or set verdict that depends on the dip direction is undefined when 90 - dip <= max(this, sigma)" | R7 is not stated. | "... is undefined (not tested, never safe; counted beside the feasible items) when 90 - dip <= max(this, sigma). >= 0 and below 90." |
| params_run.json:840 (redo :855; gen_params.py:295-297) | "an item whose local face has too little support - none: undefined; global: the global face (counted)." | R7 is not stated. | "... none: undefined (local_face_unavailable, ENGINE_INTERFACE.md:204) - not tested, never safe; global: the global face (counted)." |
| params_run.json:983 (redo :998; gen_params.py:333-334) | "per-point (moving-neighbourhood) hazard fields" | R6. "Hazard fields" can read as one hazard value per point. The interface says "the 06 per-point moving-neighbourhood fields" (ENGINE_INTERFACE.md:240), which are the layer fields one by one (nodes.csv, :714). | "point_density.enabled: the 06 layers per point (moving neighbourhood), one field per layer, read side by side - no combined hazard index; off = no radius prompt." |
| params_run.json:1079 (redo :1094; gen_params.py:358-363) | "05 then classifies nothing as convex or concave - every convexity is NA." | R1-R3. It does not say what this means for the readings. | "... every convexity is NA, so the run has no forward-hazard (convex) and no back-analysis (concave) reading; the NA edges are reported separately, in neither reading. ..." |
| params_run.json:1139 (redo :1154; gen_params.py:388-393) | "a side with too few annulus points is undefined and the edge NA" | R3 is not stated. | "... is undefined and the edge NA (no class: reported separately, in neither reading)." |
| params_run.json:1288 (redo :1303; gen_params.py:432-435) | "the published 05 (faces folded to the upper hemisphere, the global face for every planar / toppling test, the old set exclusion); records kinematics_status legacy_unassessed" | R7: the published 05 read NaN as "not feasible" (AUDIT_FINAL_ROLLUP.md:36), and the legacy modes are byte-identical to the published outputs (:25); the default mode alone codes an undefined chain -2 rather than 0 (`s4_stereonet.py:3260-3261`). R1-R4: the legacy 05 keeps the published panel titles, prints no block 4.6c and writes no set-probability or direct-toppling file (DECISION_F1:78, 92; DECISION_F2:10; DECISION_F3:111, 132). | "... records kinematics_status legacy_unassessed. Reproduces the published reading, in which an undefined test counts as 'not feasible' (undefined is not safe); the published convex / concave panel titles ('forward hazard candidates', 'failure scars') instead of the forward-hazard / back-analysis readings; no set probability or direct toppling. Needs 'Allow legacy kinematics'." |
| params_run.json:1316 (redo :1331; gen_params.py:439-442) | "the published 06 layers (its own Markland and Goodman-Bray tests against a folded cell face, the summed chain length)" | R7: the published 06 read undefined as infeasible (AUDIT_FINAL_ROLLUP.md:38). | "... the summed chain length; an undefined test is read as infeasible there, so a zero is not 'safe'); needs a legacy 05 and 'Allow legacy hazard'." |
| presets_run.json:27 (gen_params.py:633-634) | "Reproduces the August 2026 results; not for new analyses. For the published walls also tick 'Use the cloud's normals'." | R7 and R1-R4, from the same sources as the two legacy rows above. | "Reproduces the August 2026 results; not for new analyses. In them an undefined test counts as 'not feasible' (undefined is not safe), the convex / concave panels keep the published titles 'forward hazard candidates' / 'failure scars' instead of the forward-hazard / back-analysis readings, and there is no set probability or direct-toppling screen. For the published walls also tick 'Use the cloud's normals'." |

#### 9b.3 Missing texts (the UI shows results with no prescribed caveat)

| # | where | what the UI shows today | missing | proposal |
|---|---|---|---|---|
| M1 | engine.yaml:49-66, 81-98 (the outputs) | Output keys only; the file has no output comments. The schema forbids any other field on an output (`app/lithocloud/core/manifest.py:88-101`, `additionalProperties: False`), and the artifact tree shows only the id and the lineage tooltip. | No output can carry R1-R7. | For now, the paragraph proposed for engine.yaml:34-45 and :72-77 in 9b.2. Captions per output need a change to the shell schema, which is outside `engines/geohazard` (CLAUDE.md rule 1): Mohammad's decision. |
| M2 | stereonet_figures = `05_stereonet/*.png` (adapter.py:1010) | At d338a77 this glob also picks up, when they are written: panel_A_convex.png and panel_B_concave.png (ENGINE_INTERFACE.md:666, 668, with the neutral titles "A  Convex edges (n=…)" / "B  Concave edges (n=…)", DECISION_F1:91-92), panel_E_uncertain.png and panel_F_convexity_NA.png (:670, :672), set_probability.png (:694) and direct_toppling.png (:699). The last two appear because kinematics.set_probability and kinematics.direct_toppling default to true (ENGINE_INTERFACE.md:210, 214) and the plug writes neither key (adapter.py:154-245). | R1 and R2 (panels A and B, direct_toppling.png). R3 (panels E and F). R4: set_probability.png prints "planar P = … / toppling P = …" with no qualifier (`set_probability.py:497-500`). R5: the direct_toppling.png caption (`direct_toppling.py:533-538`). | The engine.yaml:34-45 paragraph now; a caption per M1 later. |
| M3 | kinematic_tables (adapter.py:1004-1009) | It registers edges_wedge_feasible.csv, "The lineations.csv rows whose wedge_feasible is true" (ENGINE_INTERFACE.md:659): feasible rows with no undefined count beside them. It does not register the files that carry the prescribed wording: wedge_by_class_and_pair.csv and planar_toppling_by_set.csv (:689-690, `n_undefined` beside `n_feasible`); set_probability.csv and set_probability.json (:692-693, R4 statement); the direct_toppling_* files (:696-698; the json holds the R5 statement, `direct_toppling.py:463`). | R7 (feasible without undefined); and the files that carry R4, R5 and R7 are not shown. | Registration, not wording: hand it to the registration section. Until then, the engine.yaml:34-45 paragraph. |
| M4 | hazard_maps (adapter.py:1017; engine.yaml:65) | One artifact named "hazard_maps" holding up to 11 layer maps per grid (`outputs.folders[06_hazard].files[06_hazard/map_<mode>_<name>.png].names`, engine_interface.json:12234) plus edge_length_distribution.png. | R6. The "no composite index" sentence reaches the UI only inside the separate layer_guide artifact (adapter.py:1018; `s5_hazard.py:1285-1286`). | The engine.yaml:34-45 paragraph now; later a caption: "one map per layer, read side by side; no combined hazard index". |
| M5 | hazard_tables (adapter.py:1012-1016) | grid_cells_<mode>.csv and nodes.csv carry, for each field, `<f>_status` and `<f>_support_total / _defined / _undefined` (README.md:154-160; ENGINE_INTERFACE.md:711, 714). | The R7 caveat (undefined support beside every field) is not shown. | The engine.yaml:34-45 paragraph now; a caption per M1 later. |
| M6 | Console blocks 4.6c and 4.6e | The only place the operator sees R1-R3 (`kinematic_tables.py:151-158`; `direct_toppling.py:591-593`). The console window closes with the run (job_runner.py:427-429), and no output in ENGINE_INTERFACE.md section 4 keeps console text. | R1-R3 are gone once the run ends. | The engine.yaml:34-45 paragraph; see also P4. |
| M7 | Params form | No field for kinematics.all_sets_are_joints, set_probability, set_probability_min_facets, set_probability_n_theta, set_probability_n_azimuth, direct_toppling or direct_toppling_lateral_deg (ENGINE_INTERFACE.md:209-215; none of them is in adapter.py:154-245). | No label or help anywhere names set probability or direct toppling, so there is nowhere to put R4 or R5 next to the switch. | When these fields are added (a form change outside this section), their help should carry "probability of kinematic instability (orientation only), not a probability of failure" (DECISION_F2:7-8) and "kinematic susceptibility, not stability" (DECISION_F3:58-59). |

#### 9b.4 Checked, no conflict

- **adapter.py messages:** LEGACY_UP_MESSAGE (315-318), EMPTY_REFERENCE_MESSAGE (380-384), ADOPT_HELP (386-389), RECORD_ROW_HELP (391), BATCH_KMEANS_MESSAGE (587-591), every AdapterError text (402-894) and every print (1109-1111, 1141, 1166, 1176, 1177, 1186). None of them words a result.
- **progress.py:** UNAVAILABLE (92), the heartbeat lines (181-185) and the K-counter lines (403, 408-410, 429-433) report run progress only (the heartbeat: stage and elapsed minutes of any stage; the K counter and UNAVAILABLE: joint-set fitting).
- **app/lithocloud:** the grep hits are code comments and docstrings only (manifest.py:200, 460; presets.py:2; runs.py:3, 9, 75; input_files.py:31). The "safe" hits mean something else: the words at _util.py:29, job_runner.py:373 and settings.py:104, and identifiers (safe_token, _UNSAFE, _ID_UNSAFE, yaml.safe_load in _util.py, runs.py, artifacts.py and manifest.py:335). core/presets.py:18 quotes the legacy warning inside a docstring, which the UI never shows. The shell has no geohazard result wording.
- **Labels and helps:** "Bootstrap (slow)", with help "Bootstrap stability" (params_run.json:162, 165), refers to the joint-set criterion `bootstrap_stability`, not slope stability. Optional, to keep "stability" unambiguous next to R5: "Bootstrap (cluster stability, slow)". "All-edge wedge index" (params_run.json:186) is the pipeline's own name for a population (README.md:140; the map title "Wedge-feasible fraction, all-edge index (05)", `s5_hazard.py:1272`), not a hazard index.

#### 9b.5 Pipeline findings (the JSON, docs or code disagree with the prescribed wording)

- **P1.** ENGINE_INTERFACE.md:210 = `config.blocks[kinematics].keys[kinematics.set_probability].meaning` (json:5035) reads "Compute the probability of planar sliding and flexural toppling per joint set". It drops the qualifier "of kinematic instability (orientation only)" (DECISION_F2:7-8). The row for set_probability.csv in the same interface keeps it (:692; json:11617).
- **P2.** ENGINE_INTERFACE.md:694 = `outputs.folders[05_stereonet].files[05_stereonet/set_probability.png].meaning` (json:11683) reads "...with its planar and toppling probabilities", with no qualifier. The figure itself prints only "planar P / toppling P" (`set_probability.py:497-500`). Among the outputs the full qualifier exists only in set_probability.json `statement` (`set_probability.py:27, 412`); the console block 4.6d opens with "probability of kinematic instability by joint set", without "(orientation only)" (`set_probability.py:518`).
- **P3.** "Kinematic susceptibility, not stability" (DECISION_F3:58-59) is not in ENGINE_INTERFACE.md:214 (`...keys[kinematics.direct_toppling].meaning`, json:5152) or :696-699 (json:11722, 11804, 11850, 11869), and not in the direct_toppling.png caption (`direct_toppling.py:533-538`). It exists only in direct_toppling.json (`direct_toppling.py:38, 463`).
- **P4.** No output record holds R1-R3. kinematic_tables.json carries only `RULE` (`kinematic_tables.py:24-28, 131`). The readings live only in console literals (`kinematic_tables.py:151, 153, 158`; `direct_toppling.py:591-593`) and in README, MANUAL and HOW_TO_RUN. ENGINE_INTERFACE.md:666, 668, 689 and 697 (json:11025, 11062, 11537, 11804) describe the convex and concave outputs without them. A UI built from the interface alone cannot get the readings from the pipeline.
- **P5.** R6 is recorded in code, in LAYER_GUIDE.txt and in AUDIT_ERRATA.md:6 ("no composite") (`config.py:717-718`; `s5_hazard.py:4-6, 1285-1286, 2525-2526`), not in the decisions, README, MANUAL or ENGINE_INTERFACE.md. The pipeline docs never say the 06 layers are read "side by side" (the phrase is used only for the primary and all-edge fields, README.md:137) and never say "never one hazard index".
- **P6.** The 05 per-point attribute `hazard_code` (ENGINE_INTERFACE.md:680) is one code combining wedge feasibility and convexity. Its code comment reads "combined hazard code: ... 1 feasible convex (forward candidate), 2 feasible concave (past failure)" (`s4_stereonet.py:3251-3252`), while the recorded legend is neutral (`s4_stereonet.py:97-99`). The comment's "past failure" departs from R2's wording, and the name can read as one hazard index (R6). The plug does not register it (adapter.py:942-943), but a viewer that reads point_attrs.npz would show it.
- **P7.** No pipeline doc states R5 as a general rule (see the R5 row of 9b.1). The proposed engine.yaml:34-45 paragraph extends it to every kinematic result because this brief says so, not because a pipeline source does.
- **P8.** R7's "never safe" is stated in MANUAL.md:1082-1083 and 1338-1339 only. The interface rows for the three keys that produce undefined tests (ENGINE_INTERFACE.md:196, 204, 205) say "undefined" without it.

## 10. Shell gaps against Part 1 of `engine-geohazard-v2.md`, sized S / M / L

**How to read the citations.** A plain path is in lithocloud at `7e5b4ca`. A path starting `gp:` is in geohazard-pipeline at `d338a77`. A bare JSON path such as `progress.keys` is in `gp:docs/engine_interface.json`. `spec` means `docs/specs/engine-geohazard-v2.md`, cited by line number.

**Sizes.** S = part of one shell session, no new subsystem. M = about one shell session with its own tests. L = one full session or more: a new subsystem with its own test harness.

### 10.1 What the shell has today

| feature | where | what it does today |
|---|---|---|
| Presets (A4) | `core/manifest.py:133-135` (schema key), `:209-210`, `:292-299`, `:414-419`; `core/presets.py:1-41` (rules), `:263-287` (loader); `ui/engine_panel.py:605-686`; `ui/param_form.py:167-177` (the virtual `preset` field); `core/params.py:83-92` | Each action can have one read-only presets file. The *Preset* combo sits above the form, and the default preset is applied when the action opens (`engine_panel.py:588-589`). A preset's warning shows as an amber line (`:636-641`, `:666-667`). Editing any field shows "(modified)" (`:674-679`). A broken presets file disables Run (`:599-600`). Spec §1.3 (lines 162-175) is therefore **done**. |
| Where the preset is recorded | `ui/job_runner.py:322` → `core/runs.py:81-82` (folder name ends `_<preset>`); `job_runner.py:326-330` (`params.json` gains `"preset"`); `:354-357` (run `manifest.json` gains `preset`, `preset_modified`) | Not in artifact provenance: `job_runner.py:479-489` passes `request.params`, which has no preset. Not in the job history: `RunRecord` (`core/runs.py:276-292`) has no preset field, and the history columns are Run / Engine / Action / Status / Exit / Started (`ui/job_panel.py:57-59`). |
| Label policy | Plug side: `engines/geohazard/tools/gen_params.py:459-463` (`MAX_LABEL = 28`), pinned by `tests/test_geohazard_adapter.py:294-297`. Shell side: `ui/param_form.py:185-189` (`WrapLongRows`), `:81-97` (`_FormLabel` height fix), `:198-201`; `docs/architecture.md:100`; `docs/specs/amendment-a2-param-groups.md:88-93`; `tests/test_ui_param_form.py:193` | The 28-character limit is a **plug** rule. The shell's only rule is that a long row wraps. `core/params.py` sets no length limit. |
| Field types | `core/params.py:60-79` (`FIELD_TYPES`: float, int, str, bool, choice, edge_list, xyz_list, indexed_xyz_list); `:423-470` (shape check for xyz rows); `ui/param_form.py:8-17`, `:263-274`; `ui/xyz_list_widget.py` | There is no `record_list` and no `xyz_point`. The plug therefore uses `str` for `reference_xyz` (`engines/geohazard/params_run.json:37-40`) and for `stereonet_exclude_sets` (`:260-264`). |
| `adapter_error.txt` / `adapter_cancelled.txt` | `job_runner.py:63-71`, `:19-25`, `:376-382`, `:392-398`, `:403-404`, `:424-441`; `core/runs.py:215-263` | A non-zero exit with `adapter_cancelled.txt` present is recorded as CANCELLED (`"cancelled": true`, no `_DONE.json`). After any non-OK end, both files are echoed to the log. Both are ignored after exit 0. The geohazard plug writes only `adapter_error.txt` (`engines/geohazard/adapter.py:62`, `:80-92`, `:1137-1145`). |
| Launch paths | `job_runner.py:163-167`. Interactive: `:183-203`, `subprocess.Popen(..., CREATE_NEW_CONSOLE)` with **no pipes**, polled every 300 ms (`:73`). Non-interactive: `:169-181`, `QProcess` with merged channels (`:174`); stdout goes to the log via `:216-221`, decoded as UTF-8 (`:219`). `engine_panel.py:511-512` adds the "[console]" suffix to interactive actions. | For an interactive run the log panel receives a single line, "(interactive - running in its own console window, pid N)" (`:194-198`). All stdout stays in the console window and closes with it, so `adapter_error.txt` is the only failure text that survives (`:65-67`). |
| Registration and job history | `job_runner.py:384-390` (registers only on exit 0); `:443-526` (contract `outputs.json` = `{key: [files]}`; `indexed` keys; a missing or undeclared key is a WARNING, never a failure); `core/artifacts.py:327-361` (the scan skips runs without `_DONE.json`, `:346-347`); `job_panel.py:109-138`; `core/runs.py:304-344` | A failed or cancelled run registers nothing. The history is rebuilt from each run's `manifest.json`. |
| Result viewing | `ui/artifact_tree.py:130-146` (Show in Explorer; Open in CloudCompare for `pointcloud`); `:68`, `:125-128` (`artifact_activated` is emitted) | Nothing connects `artifact_activated` (`ui/main_window.py:55-66`). There is no viewer: architecture §8 (lines 140-143) plans one for session 8 (line 212), and D3 defers the 3D viewer (line 221). |

### 10.2 Gaps

| gap | today (file:line or "absent") | needed | size | notes |
|---|---|---|---|---|
| **Driven mode over pipes**: stdin/stdout to a running engine that asks the pipeline's 23 prompts | **Absent.** Interactive runs use `Popen` with no pipes (`job_runner.py:183-203`). The QProcess path never writes stdin (`:169-181`). `_drain` runs `splitlines()` on each chunk and keeps no unterminated tail (`:216-221`): a partial last line is emitted at once as a log line, a line split across two chunks becomes two log lines, and nothing inspects the text, so prompt detection on the unterminated line needs a new reader. The action schema is closed (`additionalProperties: False`, `core/manifest.py:124`), so there is no `prompts` key. | Spec §1.1 (lines 70-136): a `prompts:` manifest key, validated against `prompts_<action>.json` schema 1. A third launch path: QProcess with separate channels and stdin kept open. A matcher on the unterminated last line. Auto answers, hand-off to a panel, and an unexpected-prompt fallback after `settle_ms`. stderr written to the log as `[stderr]` lines, with its last block kept as the failure text. `prompt_log.jsonl` registered as a report. Cancel = close stdin, then the existing tree kill (`job_runner.py:241-258`). Also set `PYTHONIOENCODING=utf-8` in the child environment. | **L**: a new subsystem (stream parser, protocol file, third launch path, fake-engine test harness). | **Prompt facts.** There are 23 prompt sites (`gp:docs/ENGINE_INTERFACE.md:383`; `prompts[0..22]`). Every `prompts[].template` ends in `': '` or `'] '` with no newline (`environment.notes[1]`), so the spec's `prompt_tail` holds. Each of the 22 spec §2.6 anchors (20 table rows; row 357 lists three legacy anchors) is a substring of a current template. The spec's `density_radius` anchor `  Radius? [` matches both `06.point_radius` and `06.legacy_point_radius`, whose templates are identical (the JSON gives both the same `prompts[].anchor`, `m / 0 = skip / `; their `mode` is default vs legacy). One prompts-file entry covers both, so the spec's "anchors unique" rule (line 75) still passes.<br>**Encoding and buffering.** The child needs `-u` (`environment.notes[0]`). On a pipe the pipeline uses the locale encoding (`environment.notes[6]`), but the shell decodes UTF-8 (`job_runner.py:219`).<br>**Unguarded prompts.** Six prompts have `bad_answers: unguarded`: `02.rotation_angle`, `05.face_adopt`, `05.legacy_exclusion`, `05.legacy_min_chain_length`, `06.point_radius`, `06.legacy_point_radius`. A bad answer there ends in a traceback and exit 1, not a re-ask. So the spec's typed validation before writing (lines 129-132) is required, not optional.<br>**Closing stdin.** The next question then raises `EOFError` (`environment.notes[2]`). A pipeline that is computing never reaches a question, so the tree kill is still needed.<br>**Exit 1.** It covers both a refusal (message only) and a crash; a crash's stderr contains `Traceback` (`cli.exit[1]`, `cli.exit[3]`).<br>**Plug prerequisite.** The adapter still runs the pipeline in-process (`engines/geohazard/adapter.py:18`, `:1106-1124`). Spec §2.2/§2.7 moves it to a subprocess in session G8.<br>**Equivalence (architecture §11, lines 181-190).** Driven mode changes only how the answers arrive. Acceptance: a console run and a driven run with the same answers give the same per-stage `_DONE.json` `output_fingerprints` (`outputs.rules[7]`). Any file that differs must be explained. |
| **Generic prompt panel** | **Absent.** Under `app/lithocloud` the only mention of prompts is the docstring at `job_runner.py:12`. | Spec §1.2 (lines 138-160): one widget, configured entirely by the prompt entry. It has a console pane (stdout since the previous prompt); evidence tabs built from the `figures` / `tables` globs, resolved with `**` under the studio run folder; an answer area with typed fields and a "will send:" preview; `header_regex`; `enabled_when`; `terminal: false` (the panel stays open and re-globs). It never pre-selects an answer. | **L**: a new widget plus answer composition and refresh logic; it needs the figure/table viewers (row 7). | **Review evidence** = `decision_points[joint_set_review].evidence_before`: the run's `manifest.json` and `03_facets/outward_orientation.json`; per method (em_mode multi_start) `centres.csv`, `assignments.csv`, `per_k.csv`, `criteria.csv`, `manifest.json`, `stereonet_<method>.png`, `criteria_<method>.png`, `criteria_plot_data.json`; `comparison.csv` when two or more methods ran; and under `joint_sets.fit_on` clean the `joint_sets/edge_free/` files (four stereonet PNGs, their PDFs with `stereonets.vector`, `fit_edge_class.npz`, `clean_facets.csv`, `manifest.json`).<br>**Console content** = `decision_points[joint_set_review].printed_before`: the method table, the plot paths and the set table.<br>**Roles panel evidence** = `decision_points[role_question].evidence_before`.<br>The native run folder is nested inside the studio run folder (`engines/geohazard/engine.yaml:13-17`), hence the `**` globs. |
| **K table for the joint-set review**, prepared by the adapter | **Absent.** The shell must never parse `per_k.csv` (spec line 62). | **Shell:** (a) an optional `evidence_command` on a panel prompt, run when the panel opens or refreshes, e.g. `{python} adapter.py evidence <prompt_id> {run_dir}` → `<run_dir>/_evidence/<prompt_id>/*.csv`, with a timeout; (b) a `row_fill` map on a table tab, e.g. `{method: method, K: K}` for the template `{method} {K}`, so a row click fills the answer fields and Send is still required. **Plug:** one method × K table built from each `03_facets/joint_sets/<method>/per_k.csv` (and `criteria.csv`), columns copied verbatim. | **M**: a small shell hook (command plus row fill) and a plug table builder. | **Columns** come from `outputs.folders[03_facets/joint_sets/<method>].files[per_k.csv].column_variants`. For Watson: K, fitted, score, valid, component_counts, restart_verdict, stop_reason, starts_used, n_in_best_basin, n_basins, n_competing, unseen_basin_mass, objective. The same rows are printed as the method table every round (`decision_points[joint_set_review].printed_before[4]`).<br>**Finding the methods.** `<method>` normally expands over `03_facets/_DONE.json` methods_run (`outputs.rules[5]`), but that file does not exist yet while stage 03 waits at the review. The builder must list the `joint_sets/*/` folders instead.<br>A row click fills the fields; it never selects K automatically (spec lines 154-156).<br>Why a separate command: while the pipeline runs, the adapter is only a pass-through parent process (spec §2.2), so it cannot also build the table. |
| **"Input check" dialog**: the engine's proposal for the 01 mapping, the 01 spacing and the 02 CRS | **Absent.** Spec §2.6 auto-answers `mapping` y, `spacing` Enter, `crs_trust` y and `projected` y (lines 339-344). | A compact layout for a panel prompt (`"layout": "check"`). It shows the engine's proposal (console lines since the previous prompt, plus the `header_regex` capture from the prompt line), offers the prompt's answers as two or three buttons, and previews what will be sent. A per-run tick "Accept the engine's input proposals" turns these back into auto answers. | **S** once the panel exists: one layout variant and one tick. | **The proposal is on stdout only when the question is asked.** `columns.json` and `spacing.json` are written after both questions (`gp:geohazard_pipeline/s0_ingest.py:621` and `:896`, against `:1018` and `:1025`).<br>Mapping: `prompts[01.mapping_accept].condition` says it is asked after the proposed column mapping is printed, and only for text input.<br>Spacing: the value is in the prompt line itself (`prompts[01.spacing].template`, "Use s = {spacing_median_m:.4f} m ...").<br>CRS: `prompts[02.crs_las_trust].condition` (LAS header CRS, `columns.json las_crs_wkt`) and `prompts[02.crs_magnitude_confirm].condition` (`orientation.candidate_crs` match).<br>These come at up to three separate moments in a run, so a single pre-run dialog is not possible. Depends on rows 1-2. Changes an approved spec choice (see 10.5). |
| **Progress display fed by a file the engine writes** | Log lines only (architecture §5, line 103). The job panel shows a status text and an elapsed clock (`job_panel.py:73-105`). No file polling; no `progress` key in the manifest (`core/manifest.py:118-136`). | The manifest `progress:` block (10.3); a QTimer reader that reads and closes at once and tolerates bad reads; a bar plus three text slots in the job panel; polling stops at a terminal state. | **M**: one manifest key, one reader, one job-panel widget. | **Geohazard's file.** `progress.file` = progress.json, `progress.schema` = progress-1, 16 keys (`progress.keys`), states running / stage_done / finished / failed (`progress.states`). It is written at the root of the native run folder (`progress.notes[11]`; the folder itself: `cli.semantics[13]`), nested inside the studio run folder.<br>**In driven mode the file is the only progress source.** `[progress]` lines go to stderr only (`progress.notes[3]`), and with `progress.console` = auto (the default, `config.blocks[progress].keys[console].default`) they appear only when stderr is a terminal (`progress.notes[2]`). Do not set `always`: those lines would mix into the stderr failure text (spec lines 123-124).<br>**No waiting state.** The file has no awaiting-input state (`progress.notes[0]`), so the driven-mode prompt state overrides the display.<br>Works under today's console launch too; it does not depend on rows 1-2.<br>**Pin.** progress-1 does not exist at `dd806ff`, the commit the plug's version line names (`engines/geohazard/engine.yaml:20`); `git cat-file` reports `geohazard_pipeline/progress.py` absent there. A plug gap check is needed.<br>It replaces the plug's own heartbeat and K counter (`engines/geohazard/progress.py:1-60`). Those wrap in-process functions and cannot survive the switch to a subprocess. |
| **"Save the current form as a preset"** | **Absent.** Presets are read-only engine files (`core/presets.py:263-287`; `engine_panel.py:605-647`). The engine's presets file is generated and pinned by a test (`engines/geohazard/engine.yaml:1-5`). QSettings is a per-user registry store (`ui/settings.py:1-7`). | "Save as preset…" and "Delete" beside the combo. User presets stored in the project workspace (10.4), validated by the same `parse_presets` against the current params file, listed after the engine presets, and their origin recorded in the run manifest. | **M**: storage, validation, UI and record. | **Save every field.** A user preset must be a full snapshot from `ParamForm.values()`, hidden fields included (`param_form.py:351-354`). Applying a preset resets every unnamed field to its params default (`param_form.py:356-361`; architecture lines 302-305), and plug defaults can change later.<br>**Keep the base preset.** It must also carry `based_on`, the name of an engine preset, so rows gated with `visible_when` on `preset` (architecture lines 308-311) stay visible. The virtual field then holds the base name.<br>**After a plug update.** A user preset that no longer validates is listed disabled, with the refusal text. It never disables Run, unlike a broken engine file (`engine_panel.py:599-600`). |
| **Result view: figure and table** | **Absent.** Double-click emits `artifact_activated` (`artifact_tree.py:68`, `:125-128`), which nothing receives (`main_window.py:55-66`). | A results zone (architecture §8, lines 132-143): a PNG viewer (fit / 100 % / zoom / open externally) and a CSV grid (sortable, read-only, no interpretation). An artifact can hold several files, so the view needs a file picker inside the artifact. | **M**: two viewers and the zone. | `outputs.folders[].files[].kind` counts figure 46, table 38.<br>CSV line endings differ by writer (`outputs.rules[14]`).<br>A 04_edges CSV with no rows is a 0-byte file with no header (`outputs.rules[12]`); show "empty table", not an error.<br>The prompt panel reuses both viewers. |
| **Result view: record and status** | **Absent.** The artifact types are a closed list with no record or status type (`core/manifest.py:59-67`); geohazard registers JSON records as `report` (spec §2.8, lines 398-419). | A record view (collapsible JSON tree plus raw text) for `.json`, `.jsonl` and `.txt` reports. A status view: a badge read from `_DONE.json` / `_BLOCKED.json` / `FAILED.json` / `progress.json`, plus the run's exit and cancel state. | **S**: chosen by file extension inside `report`; no schema change. | `kind` counts record 20, status 10. The status entries are `progress.json`, each stage's `_DONE.json`, `02_orientation/_BLOCKED.json` and `analysis/stereonets/FAILED.json` (`outputs.folders[].files[]`). |
| **Result view: point cloud** | "Open in CloudCompare" for `pointcloud` artifacts, once the path is set in Settings (`artifact_tree.py:136-146`). The embedded viewer is deferred (D3, architecture line 221). | Nothing new for v2 beyond this. Optional: Open in CloudCompare for a `.las` / `.txt` file inside a run folder. | **S** (an embedded viewer would be L and is deferred) | Geohazard registers no cloud (spec decision 13, line 49).<br>The `point_cloud` kind has 30 entries, including `.npy` / `.npz` arrays such as `01_ingest/points_xyz.npy` that CloudCompare cannot open.<br>Never load a full cloud into the UI (architecture line 143; CLAUDE.md). |
| **Record rows** (`record_list`) | **Absent** from `FIELD_TYPES` (`core/params.py:70-79`). The closest type is `indexed_xyz_list` (`:423-470`; `param_form.py:269-274`; `ui/xyz_list_widget.py`). | Spec §1.5 (lines 198-201): `columns: [{key, label, type int\|float, min, max, max_exclusive?}]`; a table with Add / Remove / Move; value = a list of dicts; per-cell bounds; JSON round trip through `set_values`; preset values checked the same way. | **M**: a new type, check, widget and round trip. | `config.blocks[stereonet].keys[exclude_sets].elements` allows "[-1] (exclude nothing) or entries {id, dip, dip_direction, tolerance_deg} or axial targets {dip, dip_direction, tolerance_deg}". Axial targets have no `id`, so the type needs an optional column, which spec §1.5 does not define (10.5).<br>The two family lists use the same type (spec line 305). |
| **3-number point field** (`xyz_point`) | **Absent.** `reference_xyz` is a `str` holding "E N Z" (`engines/geohazard/params_run.json:37-40`). | Spec §1.5 (lines 202-205): E / N / Z boxes; Browse… reads the first numeric triple from the first 64 KB of a file; value = `[x, y, z]`, or `null` when any box is empty. | **S** | The pipeline takes `{"reference_point": [x,y,z]}` or `{"direction": [dx,dy,dz]}` (`config.blocks[orientation].keys[reference].examples.valid`). `[1.0, 2.0]` and a zero direction are invalid (`.examples.invalid`).<br>A `QDoubleSpinBox` (`param_form.py:228-236`) has no empty state, so "null when any box is empty" needs line edits with a validator, or a special value shown as empty (10.5). |
| **Pre-flight checks** | **Absent.** Run builds the `JobRequest` directly (`engine_panel.py:688-735`). Today Run refuses an unchosen input (`:693-698`), stops on a `ParamsError` from `values()` (`:711-717`), and only notes unusual file extensions without blocking (`:700-709`). | Spec §1.4 (lines 177-192): a manifest `preflight:` command template, run synchronously (60 s, spinner), which writes `preflight.json {ok, warnings, errors, config, notes}`. Errors → no run. Warnings → *Run anyway* / *Cancel*. Addition proposed here: a warning may carry a one-click fix, `{"label": "Stop after 04_edges", "set": {"to_stage": "04_edges"}}`, applied as `set_values({**values(), **set})` because `set_values` resets unnamed fields (`param_form.py:356-361`). | **M**: the hook, the dialog and the fix buttons. The checks themselves are plug work. | All checks are plug logic (spec line 59).<br>(1) **Reference point more than 10× the cloud extent from its bounding box.** The pipeline has no such rule: its loader accepts any three finite numbers, and `[0, 0, 0]` on a UTM cloud "acts like a direction pointing south" (`gp:configs/README.md:13`).<br>(2) **LAZ without a backend.** "The package never imports or checks one, and the error text comes from laspy" (`environment.notes[3]`); laspy itself is a guarded import (`environment.optional[0]`). rockslope ships `laspy[lazrs]` (`environment.yml:30`).<br>(3) **Memory.** Stage 05 exceeded 40.2 GB on AL (9.6 M points) and stage 04 needed 26.6 GB on REF (11.7 M). 1.1 M points "should need a few GB", which the docs call "an estimate, not a measurement". The remedy is `--to 04_edges`, then resume (`gp:docs/HOW_TO_RUN.md:438-442`). Warn only (spec decision 10, line 46).<br>**"About 1 M points runs all six stages in roughly an hour": not determinable from the files.** `HOW_TO_RUN.md:437-445` gives no run time, and `gp:MANUAL.md:868-881` gives only joint-set timings. |
| **Export / Import and a read-only config view** | **Absent.** | Spec §1.4 (lines 186-191): a read-only *Config* tab showing `preflight.json` `config`; *Preview config* (pre-flight into a temp folder); *Export…*; *Import…* through the `import_config` template, which returns `{"values"}` (applied by `set_values`) or `{"error"}` (shown verbatim), plus `notes`. Needs a `{json_file}` placeholder, which `FIXED_PLACEHOLDERS` (`core/manifest.py:70`) does not have. | **S** on top of the pre-flight command runner. | **Export copies the adapter's bytes verbatim and never re-serialises.** The pipeline opens the config with the locale encoding and needs ASCII JSON (`environment.notes[5]`).<br>**`assume_yes` on import.** A `config_used.json` from a `--yes` run carries `assume_yes: true`. That makes the next run non-interactive, and the command line cannot set it back to false (`cli.semantics[22]`, `[23]`). The import notes must say so (plug side); the shell shows the notes.<br>After an import, the preset status reads "<name> (modified)". |
| **The form keeps its values after a run** | Every finished job runs `_on_job_finished` → `refresh_artifacts` → `EnginePanel.set_artifacts` → `_rebuild_detail` (`main_window.py:112-115`, `:96-99`; `engine_panel.py:443-458`, `:521-592`). That builds a new `ParamForm` from the params defaults (`:578-582`) and re-applies the default preset (`:588-589`). Only the input pickers are carried over (`:450-458`). The Refresh button does the same (`main_window.py:56`). | When the engine and action are unchanged, carry `form.values()` plus the preset name and the modified flag across the rebuild. Restore them with `set_values`, which emits no edit signal (`param_form.py:356-380`), and re-show "(modified)". Optional: "Load settings from this run" in History. | **S** | Switching action still resets the preset row, as A4 requires (architecture line 307), and with it the form (`engine_panel.py:578-589`).<br>For "Load settings from this run", drop `"preset"` from `params.json` (`job_runner.py:326-330`) or use the manifest's `params`. `validate` refuses unknown keys (`core/params.py:588-592`). |

### 10.3 Proposed engine-neutral progress contract

The manifest declares it per action, like `presets`. If it is absent, the shell behaves as today.

```yaml
actions:
  - id: run
    progress:
      file: "*/progress.json"        # glob relative to {run_dir} ('**' allowed); newest mtime wins
      schema: progress-1             # the file's "schema" key must equal this, otherwise nothing is shown
      poll_ms: 1000                  # 250..5000
      fields:                        # display slot -> key in the file; only 'state' is required
        state: state
        stage: stage
        step: task
        sub: method                  # appended to the step text
        fraction: fraction           # number 0..1, or null -> busy bar
        done: done
        total: total
        detail: detail
        elapsed_s: elapsed_s
        updated: updated
      terminal: [finished, failed]   # state values after which polling stops
      stages: [01_ingest, 02_orientation, 03_facets, 04_edges, 05_stereonet, 06_hazard]   # optional: "stage i of n"
```

How the shell treats the file (no engine knowledge involved):
- **Reading.** Read the whole file and close it on each tick. The geohazard writer replaces the file with `os.replace` and skips a write it cannot finish within 0.25 s (2.0 s for the finished and failed writes) (`progress.events[8]`; `gp:geohazard_pipeline/progress.py:274-300`). A missing, partial or invalid file keeps the last display.
- **Display.** Show a bar (from `fraction`, busy when null), the mapped strings as written, and elapsed / updated time. Never estimate time remaining and never interpret a value.
- **The file never decides the result.** The exit code still decides OK / FAILED / CANCELLED. The file is a status record that no completion rule reads (`progress.notes[11]`), and it is not registered as an artifact.
- **Driven mode overrides it.** While a question waits, the display reads "waiting for your answer — <panel title>", because the file has no awaiting-input state (`progress.notes[0]`).
- **Empty or absent file.** A run whose stages were all reused still writes the file at activation (state running) and at finish (state finished), with `stage` null throughout (`progress.notes[1]`, `progress.events[0]`, `[6]`): show the state with an empty stage. A refusal before the run folder exists leaves no file (`progress.notes[10]`): the display then shows nothing, not an error.
- **Geohazard mapping.** The geohazard mapping is the identity on `progress.keys`, using `progress.states` and `cli.stages`. The engine needs nothing set: `config.blocks[progress].keys[file].default` is true and `.keys[console].default` is "auto".

### 10.4 User presets compared with the engine's presets

| | engine presets (A4) | user presets (proposed) |
|---|---|---|
| file | the file the action's `presets:` key names (geohazard: one `presets_run.json` for both actions, `engines/geohazard/engine.yaml:21-22`, `:68`, `:100`), generated by geohazard's `tools/gen_params.py` and pinned by a test (`engines/geohazard/engine.yaml:1-5`) | `<workspace>/presets/<engine>/<action>.json`, same schema 1 plus `origin: "user"`, `based_on`, `engine_version`, `created` |
| written by | a plug session | the shell (*Save as preset…*) |
| values | may be partial; unnamed fields fall back to the params default (`core/presets.py:37-41`) | a full snapshot of `values()`, hidden fields included, so later plug default changes cannot alter it |
| `warning`, default, `visible_when` on `preset` | yes, yes, yes (architecture lines 293-311) | no warning of its own and never the default; `visible_when` evaluates against `based_on` |
| validation failure | disables Run for the action (architecture lines 300-301) | that one preset is listed disabled with the refusal text; the engine presets are unaffected |
| name | `[a-z0-9_]+` (`core/presets.py:27-29`) | same rule; must not reuse an engine preset name; becomes the `_<name>` run-folder suffix |
| record | `preset`, `preset_modified`, folder suffix (`job_runner.py:322-357`) | the same, plus `preset_origin: "user"` and `preset_based_on` |
| why stored there | ships with the plug | a reproducibility record for one site, so it travels with the project. QSettings is the per-user registry (`ui/settings.py:1-7`) and is invisible to backups. |

### 10.5 Conflicts and open points for Mohammad (CLAUDE.md rule 6)

- **Pipeline pin.**
  - The spec cites `dd806ff` throughout (lines 4-13).
  - The interface JSON describes `f869600`: its top-level `commit` and `versions.commit` say so. It was committed in `d338a77`, which adds only tools (`geohazard_pipeline/tools/interface*.py`), docs, a test suite (`tests/ui1_engine_interface.py`) and test data (`git show --stat d338a77`).
  - `progress-1` does not exist at `dd806ff`.
  - Every row above that cites the JSON, and the §2.6 prompts file, therefore needs the plug re-pinned through a new gap check (spec lines 10-13).
- **Spec §1.1 re-ask assumption.** Lines 125-126 assume a bad answer is re-asked. Six prompts are `unguarded` and fail with a traceback instead (row 1). If `05.face_adopt` ever becomes a panel, its manual `'dip,dipdir'` answer needs a typed field pair.
- **Spec §1.5 `record_list`.** It has no optional column, but `stereonet.exclude_sets` accepts axial targets without an `id`. The same section says `xyz_point` uses "spin boxes" that can be empty, which a Qt spin box cannot be.
- **Input-check dialog.** It replaces four auto answers that spec §2.6 already decided (lines 339-344). This needs your explicit yes.
- **Run-time claim.** "About 1 M points runs all six stages in roughly an hour" is not determinable from the files. Only the memory figures in `gp:docs/HOW_TO_RUN.md:438-442` are documented.
- **No pipeline finding (no JSON-vs-code disagreement) in what this section relies on.** Spot checks against the code:
  - `gp:geohazard_pipeline/progress.py:15-20` (SCHEMA, FILE_NAME, STATES, KEYS) against `progress.schema` / `.file` / `.states` / `.keys`;
  - `progress.py:185-187` (auto means `stderr.isatty()`) against `progress.notes[2]`;
  - `progress.py:197-198` (stderr only) against `progress.notes[3]`;
  - `progress.py:274-300` (`os.replace` with retry) against `progress.events[8]`;
  - `gp:geohazard_pipeline/s0_ingest.py:621`, `:896`, `:1018`, `:1025` (questions asked before the files are written), which the input-check row relies on.

## 11. Fixtures for smoke tests (no wall runs from this project)

### 11.0 Ground facts

1. **No point cloud is committed at d338a77.** `.gitignore:186` ignores `tests/data/*` and re-includes only `n17/` and the `u3_*` to `u8_*` folders (`.gitignore:188-208`). `git ls-files tests/data` lists only reports, logs, pins and scripts. The suites build every cloud except MF at run time into a `%TEMP%` "var" folder (MF is read from the gitignored `tests/data/multi_facet.txt`, `r1_fixtures.py:148`) (for example `tests/s2_edge_free.py:162-167`, `tests/r1_fixtures.py:413-421`). The `.txt` clouds in the working tree (`tests/data/multi_facet.txt`, `bad_*.txt`, `fold_sweep/` and so on) are gitignored local outputs (`git status --ignored`). They are not part of d338a77.
2. **Three committed files under `tests/data` build clouds:** `s_2/gen_blocks_with_edges.py` and `f_3/gen_toppling_columns.py` (standalone generators), plus `u7_v3/TEST_V3_third.py` (`contact_cloud` :252, `lattice_cloud` :308; a unit-scope V3 test). Every other cloud comes from a function in `tests/*.py` (11.1).
3. **Every synthetic cloud sits at MTM-8 coordinate magnitudes.** The origins are about 305-306 km E and 5042-5043 km N (`tests/make_regression_clouds.py:43`, `tests/test_k2_model_selection.py:126`, `gen_blocks_with_edges.py:28`, `gen_toppling_columns.py:33`). That falls inside the first default entry of `config.blocks[orientation].keys[candidate_crs].default` (engine_interface.json:321-331). So every text fixture raises `02.crs_magnitude_confirm` when run interactively, and passes 02 under `--yes`.
4. **XYZ-only fixtures need `orientation.reference`.** `config.stage_rules[S2]` stops 03 when the pipeline computes the normals and the reference is null (engine_interface.json:7028-7037; ENGINE_INTERFACE.md:321). Every suite config for those fixtures sets `orientation.reference`: either a `direction` (MF_DIR, BW_CFG, TC_CFG; 11.3) or `"legacy_up"` with `allow_legacy_up` (MFC / MF3 / MF3_LEG, `r1_fixtures.py:169`, `js2_fixtures.py:509-511`; used by P03L / P04I).
5. **Stage code at d338a77 is the same as f869600.** `git diff --stat f869600 d338a77 -- geohazard_pipeline` adds only `tools/interface.py` and `tools/interface_data.py`. So the counts and stage times in the F-3 STEP 3 logs cited below still apply.
6. **"wall75" is synthetic.** It is the corrugated wall of `tests/u8_fixtures.py:7-10`, not a published wall. Nothing below needs a wall run.
7. **How to build read-only.** Run every builder with `python -B`, so no `__pycache__` is written into the pipeline tree. Use a current directory and output folder `<FX>` outside both repos (for example `%TEMP%\lc_fixtures`). `<PIPE>` is the pipeline root. Do not put these clouds in `lithocloud:data_samples/`: that folder holds frozen real data that Mohammad chooses (`data_samples/README.md:3,17-19`).

### 11.1 Committed `tests/data` folders: which generate, which reuse

| folder | generator | clouds used (evidence) |
|---|---|---|
| `s_2` | **yes**, `gen_blocks_with_edges.py` | MF with MF3_SV, legacy_up (`s_2/STEP3_tool_s2.py:5,264`), BWE (`:62`) |
| `f_3` | **yes**, `gen_toppling_columns.py` | MF with MF_DIR (`f_3/STEP3_tool_f3.py:5,190`), BWE and columns (`:63,66`) |
| `f_1` | no | BWE (`f_1/STEP3_tool_f1.py:63`), MF (`tests/f1_progress_tables.py:7`) |
| `f_2` | no | BWE (`f_2/STEP3_tool_f2.py:59`), MF (`tests/f2_set_probability.py:9-16`); `synth()` at `f2_set_probability.py:190` builds poles for unit cases, not a cloud |
| `s_1` | no | MF; FAM4 through `js2_fixtures.j2_fixture` (`s_1/STEP3_tool_s1.py:6,53-58`) |
| `js_1`, `js_2` | no | MF, F1 and FAM4, built once with `k2.build` (`js_1/STEP3_J1.md:54`) |
| `r1` | no | MF, k2 F1-F4 (`tests/r1_fixtures.py:413-421`), wall (`r1_fixtures.py:132-133`) |
| `ui_1` | no | MF, its LAS twin, F1, BWE, wall75, columns (`tests/ui1_engine_interface.py:1116-1198`) |
| `closing` | no | MF, wall75 (`closing/INTERFACE_CLOSING.md:894`) |
| `js_0`, `n17`, `u3_1` to `u8_3` | no (except `u7_v3/TEST_V3_third.py`, which builds unit-scope clouds) | records, pins and tools; NOT all read-only: `u8_2/patches/apply_u82_*.py` patch files under `geohazard_pipeline/` (never run them) |

### 11.2 Candidate fixtures: location, build, size, run time

| fixture | build function | read-only build (writes only into `<FX>`) | format | size | recorded run time |
|---|---|---|---|---|---|
| **MF** (multi_facet) | `tests/make_regression_clouds.py:158` `make_multi_facet`; written by `main()` at `:332-336` | `main()` writes into `tests/data` (`OUT_DIR`, `:98`, `:306`), so it is forbidden. Use the scratch script below. Check its md5 against `a40ee6d2003826eba988614d4dabbd0e`, the md5 recorded for the repo copy (`r1/STEP3_compare_tool.py:11`, `js_1/STEP3_RUNS_J1.log:9`). Whether the current `main()` reproduces that copy is not determinable from the files. | `.txt`, `//X,Y,Z,R,G,B,Intensity` (`:302`); **no normals** | 12,075 points (`:426`), 7 facets (`f_3/step3_logs/log_f3s3_a_mf_after.txt:26,46`) | 01→06 stages: 0.2 / 0.0 / 5.6 / 0.5 / 9.6 / 36.5 s, about 52 s in total (`log_f3s3_a_mf_after.txt:28,35,63,82,164,182`); "about 1 min" (`closing/INTERFACE_CLOSING.md:896`) |
| **MF-LAS** (CRS twin) | `tests/ui1_engine_interface.py:1053-1068` `las_cloud` | `las_cloud` reads the gitignored repo copy (`r1_fixtures.py:148`), so repeat its body on `<FX>\multi_facet.txt` (script below). Needs laspy and pyproj. | `.las` 1.2, point format 0, EPSG:2950 CRS; **no normals** | 12,075 points (same xyz, `:1060-1066`) | not recorded |
| **F1** (k2) | `tests/test_k2_model_selection.py:239` `build`, `:263` `write_cloud` | `python -B -c "import sys; sys.path.insert(0, r'<PIPE>'); from tests.test_k2_model_selection import build, write_cloud; x, N, _, _ = build({'A': 8, 'B': 8, 'C': 8}); print(len(x), write_cloud(r'<FX>\f1.txt', x, N))"` | `.txt`, `//X,Y,Z,Nx,Ny,Nz` (`:265`); **normals** (2 of the C patches carry flipped normals, `:25`, `:248`) | 31,042 points, 24 patches, blake2b-96 `f2d951419de48a6279538ae2` (`js_1/STEP3_J1.md:54`) | 01→03 with the legacy single-start mode: 9-12 s (`js_1/STEP3_RUNS_J1.log:18,33`); multi_start not recorded |
| **FAM4** (k2) | same functions, counts `{"A":8,"B":8,"C":8,"D":8}` (`tests/js1_fixtures.py:518`) | as F1, with the four-family counts | `.txt` with **normals** | 40,537 points, 32 facets, blake2b-96 `4e15d2b1422f54755093d665` (`js_1/STEP3_J1.md:54`; `js_1/REPORT_J1.md:704`) | 01→05: 65-75 s at 0d9936b / 5753f03 (`js_1/STEP3_RUNS_J1.log:20,35`; `js_2/STEP3_RUNS_J2.log:14,31`) |
| **BWE** (blocks with edges) | `tests/data/s_2/gen_blocks_with_edges.py:70` `build`, `:101` `write_cloud` | `python -B "<PIPE>\tests\data\s_2\gen_blocks_with_edges.py" "<FX>\bwe.txt"` (`:19`, `:109-114`); expected blake2b-96 `86ab4e98…` (`s_2/SESSION_STATUS.md:14`) | `.txt`, `//X,Y,Z` (`:103`); no normals | 40,779 points, 24 faces (`s_2/SESSION_STATUS.md:13-15`), 48 facets (`log_f3s3_a_bw_after.txt:46`) | 01→06 stages: 0.4 / 0.0 / 103.4 / 1.7 / 15.2 / 44.0 s, about 2.7 min (`log_f3s3_a_bw_after.txt:28,35,72,90,184,202`) |
| **Columns** (toppling columns) | `tests/data/f_3/gen_toppling_columns.py:85` `build(variant)`, `:119` `write_cloud` | `python -B "<PIPE>\tests\data\f_3\gen_toppling_columns.py" "<FX>\cols.txt" base` (`:24`, `:127-131`); expected blake2b-96 base `67472fbd…`, gap `153399c0…` (`f_3/SESSION_STATUS.md:41`) | `.txt`, `//X,Y,Z` (`:121`); no normals | base: 44,639 points, 24 faces, 56 facets (`log_f3s3_t_col150.txt:26,46`); gap: not recorded | 01→05 stages: 0.4 / 0.0 / 114.6 / 2.0 / 12.3 s, about 2.2 min (`log_f3s3_t_col150.txt:28,35,72,90,185`). D3 (01→06, every switch on) about 3 min 51 s and DC about 3 min 52 s. These two are inferred from consecutive run-folder start stamps (`ui_1/AFTER_UI1.log:44,46,48`); a folder name is its run's start second (ENGINE_INTERFACE.md:541). |
| **wall75** (corrugated wall at 75°) | `tests/test_u6_q1_faces.py:231-253` `wall_cloud(outward(75.0))` (`:226`); the same call as `u8_fixtures.py:109-110,136-140` | `python -B -c "import sys; sys.path.insert(0, r'<PIPE>'); from tests.test_u6_q1_faces import wall_cloud, outward; from tests.test_k2_model_selection import write_cloud; x, n = wall_cloud(outward(75.0)); print(len(x), write_cloud(r'<FX>\wall75.txt', x, n))"` | `.txt`, `//X,Y,Z,Nx,Ny,Nz`; supplied outward **normals** | 55,242 points (`u8_3/INTERFACE_U8_3.md:34`; `closing/AFTER_CLOSING_streamC.log:86`), inside the grid estimate of about 54,400-56,400 (81 rows at `:240` × 84-87 columns per repeat at `:243-245` × 8 repeats). 24 facets, 3 sets, 23 chains (`test_u6_q1_faces.py:70-71`). | 01→06 about 2 min, an estimate from suite rates (`closing/INTERFACE_CLOSING.md:894-895`) |

MF scratch script. It consumes the random generator in the same order as `main()` (`make_regression_clouds.py:307-336`):

```python
import sys, numpy as np
sys.path.insert(0, r"<PIPE>")
import tests.make_regression_clouds as M
rng = np.random.default_rng(M.SEED)
M.make_attributes(M.make_face(rng), rng)                 # main() :308-309
m, _, _ = M.make_multi_facet(rng)                        # :332
r, g, b, i, _, _ = M.make_attributes(m, rng)             # :333
M._write(r"<FX>\multi_facet.txt", M.ZONEC_HEADER,         # :334-336 (formats :312)
         [m[:, 0], m[:, 1], m[:, 2], r, g, b, i], ["%.3f"] * 3 + ["%d"] * 4)
```

MF-LAS script, the body of `ui1_engine_interface.py:1060-1067`:

```python
import numpy as np, laspy, pyproj
xyz = np.loadtxt(r"<FX>\multi_facet.txt", delimiter=",", skiprows=1, usecols=(0, 1, 2))
hdr = laspy.LasHeader(point_format=0, version="1.2"); hdr.scales = np.array([0.001] * 3)
hdr.offsets = np.floor(xyz.min(axis=0)); hdr.add_crs(pyproj.CRS.from_epsg(2950))
las = laspy.LasData(hdr); las.x, las.y, las.z = xyz[:, 0], xyz[:, 1], xyz[:, 2]; las.write(r"<FX>\mf_crs.las")
```

### 11.3 What each fixture exercises

Six prompts are asked on every interactive run that reaches their stage:
- `01.spacing`
- `01.mapping_accept` (text input only)
- `03.normal_radius`
- `03.flip_normals` (default `false`)
- `05.face_adopt` (face override null)
- `05.friction`

`06.point_radius` is also asked in the default 06 (`hazard.legacy_mode` false) whenever `point_density.enabled` is true, which is the default (engine_interface.json:5699). The conditions are in `prompts[<id>].condition`. `02.crs_magnitude_confirm` is asked for every text fixture (fact 3). Answering "n" to it leads to `02.local_frame_choice` when `orientation.rotation` is null, and answer 2 there leads to `02.rotation_angle` (`prompts[02.local_frame_choice].condition`, `prompts[02.rotation_angle].condition`).

| fixture | `--yes` config that completes (suite) | extra prompts | `joint_set_review` | role question | edges / chains | F-1 / F-2 / F-3 / S-1 / S-2 |
|---|---|---|---|---|---|---|
| **MF** | `MF_DIR` = MIN3 + adopt `"selected_valid"` + reference direction [-0.876, -0.475, 0.079] + `exclude_sets [-1]` (`s2_edge_free.py:117-118`), 01→06 | `01.mapping_index` and `01.spacing_confirm` (answers e and 0.2, `ui1:1013-1014`); `04.legacy_normal_radius` (legacy 04 resumed from a 03 copy with `stats.normal_radius_m` deleted, `ui1:1156-1168`) | Only with `joint_set_min_facets` ≤ 3. At the default 5, 7 facets is below 10, so 03 takes the K1 path: no review, nothing under `joint_sets/<method>/` (engine_interface.json:1367-1371; ENGINE_INTERFACE.md:546). With MIN3 the status is `unresolved_support_limited` and K=1 is adopted (`log_f3s3_a_mf_after.txt:55,61`). | **yes**: set 0 is 15.8° from the face, under the default 20° (`log :98`; engine_interface.json:4517). With `exclude_sets []` the x option is offered and `--yes` stops 05 (`f1_progress_tables.py:8,40`; ENGINE_INTERFACE.md:526). | 8 edges: convex 4 / concave 2 / uncertain 0, plus 2 NA (`side_score_undefined`). Primary chains: convex 1 / concave 1 (`log :73-77`). With `flip_normals` true every fit edge point is NA (`s2_edge_free.py:17,61-62`). | F-1 tables yes. F-2: set 0 is `role_unresolved`, so "not computed" (`log :146`). F-3: files written, 0 tested (`log :149-152`). S-1: yes, EDGE includes 158 NA points (`log :84-86`). S-2: C-mf to 04 (`s2_edge_free.py:16`). The all-edge wedge subset has 356 points (`log :159-160`). |
| **MF-LAS** | none needed for 02; Y03 to 02 exits 0 (`ui1:1140-1141`; `AFTER_UI1.log:23`) | **`02.crs_las_trust`** (only this fixture), `02.local_frame_choice`, `02.rotation_angle` `02.crs_magnitude_confirm` (answers n, n, 2, 10 to las_trust, magnitude_confirm, local_frame_choice, rotation_angle; `ui1:1015-1016,1132-1133`). No `01.mapping_*`, which is text-only (`prompts[01.mapping_accept].condition`). | not run past 02 in any suite: not determinable | not determinable | not determinable | not determinable |
| **F1** | `CFG_18A` = PRESERVE + `flip_normals` false (`r1_usability.py:182`), to 03 (Y03F, `AFTER_UI1.log:27-31`) | **`03.normals_source`** (Nx, Ny, Nz supplied) | **yes**, plus `03.adoption_confirmation` (P03: 20 files on disk at the prompt, `AFTER_UI1.log:54`); predicted status resolved, K 3 (`k2:26`) | no 05 run in the recipes | **none**: patches are 7 m apart (`k2:21-22,255`) | no 04+ evidence |
| **FAM4** | `fam4_w` = PRESERVE + direction [0,0,1] + `exclude_sets [-1]` + adopt `{"K":4}` (`js_1/STEP3_RUNS_J1.log:10`), to 05 | `03.normals_source` | yes: Watson resolved K 4, automatic, at 0d9936b (`js_1/STEP3_RUNS_J1.log:6,48`); a three-method review in fam4_all3 (`js_2/STEP3_RUNS_J2.log:38`) | not determinable | **0 edges, 0 chains** (`js_1/STEP3_fam4_table_j1.py:614-618`; `js_2/INTERFACE_J2.md:4580`) | S-1 run to 04 (`s_1/STEP3_tool_s1.py:6`); 06 accepts a chainless 04 (`js_2/INTERFACE_J2.md:5399`) |
| **BWE** | `BW_CFG` = direction [0,0,1] (`s2_edge_free.py:116`), 01→06 | none beyond the common set | **yes**: resolved, K 3 (`log_f3s3_a_bw_after.txt:62`). Clean fit with 3 methods: 44 files at the prompt (P03M, `AFTER_UI1.log:55`). | No candidate at the default (sets 46.4 / 43.9 / 62.3° from the face, `log :110-116`). With `face_parallel_candidate_deg` 70 all three sets are candidates (B70, `f1_progress_tables.py:9-10,16-17`). | 59 edges: convex 28 / concave 31. 24 chains: convex 12 / concave 12 (`log :82-85`). | F-1 yes. F-2: written, but Fisher n/a and 0 % under BW_CFG (`log :161-165`; reason at `f2:12-14`); non-zero with PBW (face override 80/090, friction 10, `set_probability_min_facets` 8; `f2:84-85`): 41.0 % / 61.5 % (`f_2/step3_logs/log_f2s3_p_bw150.txt:161-165`). F-3: 0 feasible (`log :167-174`). S-1: K_clean > K_all (`log :93-96`). S-2 with C_BW: 24 facets in the fit, 24 left out (`s2_edge_free.py:120`; `s_2/SESSION_STATUS.md:59-60`). |
| **Columns** | `TC_CFG` = direction [0, -0.966, 0.259] + adopt `{"K":3}` (`ui1:54`). `D3_CFG` adds every switch (`:55-60`); `DC_CFG` adds `fit_on "clean"` (`:61`). | none beyond the common set | **yes**: status `unresolved_model_selection_sensitive`, selected valid K 3 (`log_f3s3_t_col150.txt:62`). Without adopt, `--yes` stops at 03 (ENGINE_INTERFACE.md:398,797). | none (sets 51.5 / 52.0 / 61.0°, `log :110-116`) | 67 edges: convex 36 / concave 31. 24 chains: 12 / 12 (`log :82-85`). The gap variant has no J1-J3 or J2-J3 edge (`gen :21-22`) and 8 chains (`f_3/SESSION_STATUS.md:31`). | F-1 yes. F-2: computed (K 131.8 / 141.1 / 3949.4), values ≤ 0.1 % (`log :162-166`). **F-3: 8 feasible in zone 2 (4 convex, 4 concave), each with an adjacent base plane** (`log :168-177`); exports of 907 / 998 points (`log :183-184`). S-1 yes (`log :91-96`). S-2: DC writes 175 files against D3's 163 (`AFTER_UI1.log:45,47`). |
| **wall75** | `WALL_CFG` = PRESERVE + horizontal REF_DIR + `exclude_sets [-1]` (`u8_fixtures.py:51`), 01→06 (`closing/AFTER_CLOSING_streamC.log:79`; U3 `AFTER_UI1.log:33`) | **`03.normals_source`**, and all four legacy 05/06 prompts on a 05 redo (U4: `ui1:1173,1191-1192`) | Expected: 24 facets is at least 2×5. U0 scripts the review and confirmation answers (`ui1:1174-1175`), but no committed log records the review being shown on wall75. | **yes, a natural candidate**: set W, the flat strips (`u8_fixtures.py:7-10`). U0 answers j plus a justification; 45 files on disk at the prompt (`ui1:1175`; `AFTER_UI1.log:56`). With `exclude_sets []`, `--yes` exits 1 (U2, `AFTER_UI1.log:34`). | 23 chains in use: 15 with a W parent, 8 joint-joint (`u8_2c_all_edge.py:104`). Convexity counts are not recorded in any committed log. The geometry (flat, then +40° rise, then -35° fall, 8 times; `test_u6_q1_faces.py:231-252`) makes the 8 rise-fall junctions ridges (convex) and the other 15 valleys (concave). Confirm on the first build. | default 05/06 and legacy 05/06 complete (`AFTER_UI1.log:33-41`); F-2 / F-3 values not recorded |

### 11.4 Prompt → fixture map

These are the UI-1 recipes; every prompt was seen, suppressed and run under `--yes` as listed in `ui_1/AFTER_UI1.log:19-41`. The classes are this section's own grouping by stage and `prompts[*].mode`; the JSON has no class field.

| class | prompt ids (mode) | fixture, run (`tests/ui1_engine_interface.py`) | trigger |
|---|---|---|---|
| ingest | `01.mapping_accept`, `01.mapping_index`, `01.spacing`, `01.spacing_confirm` (both) | MF, P01A `:1130-1131` | text input; answers e, 6 for Intensity, spacing 0.2, YES (`:1013-1014`) |
| orientation | `02.crs_magnitude_confirm` (both) | MF, P01A | MTM magnitudes; suppressed by `candidate_crs []` |
| orientation | `02.crs_las_trust`, `02.local_frame_choice`, `02.rotation_angle` (both) | MF-LAS, P02L `:1132-1133` | CRS in the LAS header; answers n (las_trust), n (02.crs_magnitude_confirm, also asked here), 2, 10 |
| facets | `03.normal_radius`, `03.normals_source`, `03.flip_normals` (both) | F1, P03 `:1142-1144` | `normals_source` needs supplied Nx, Ny, Nz |
| decision 03 | `03.joint_set_review` (both), `03.adoption_confirmation` (default) | F1, P03; evidence check also on BWE, P03M `:1149-1152` | fit path (`prompts[03.joint_set_review].condition`); multi_start |
| legacy 04 | `04.legacy_normal_radius` (both) | MF, P04I `:1156-1168` | a constructed state: a 03 marker without `normal_radius_m` |
| default 05 and decision 05 | `05.face_adopt`, `05.friction` (both); `05.candidate_role`, `05.role_justification` (default) | wall75, U0 `:1177-1178` | W is a face-parallel candidate; answers j and a text line |
| hazard | `06.point_radius` (default) | wall75, U0 | `point_density.enabled` true |
| legacy 05/06 | `05.legacy_exclusion`, `05.legacy_min_chain_length`, `05.legacy_edge_categories`, `06.legacy_point_radius` (legacy) | wall75, U4 `:1191-1192` | `kinematics` and `hazard` in legacy mode; the W proposal makes the exclusion non-empty, which `05.legacy_edge_categories` requires (`u6_q3/REPORT_Q3.md:47`) |

### 11.5 Other committed generators (unit scope, not smoke fixtures)

| generator | where | what it is for |
|---|---|---|
| `make_face` family: `headered_zonec`, `headerless`, `ambiguous`, `trap` | `make_regression_clouds.py:122`, written at `:315-329` | ingest mapping cases, including the AMBIGUOUS hint of `01.mapping_index` (`:11-13`); about 30,000 points (`:21-22`). `main()` writes into the repo, so wrap it as for MF. |
| `make_fold` / fold sweep | `:218`, `:338-358`; `sweep_orientation_boundary.py:78` writes into `tests/data/orientation_sweep` (`:64-67`) | The only committed source of an **uncertain** class: below about 62° the edge is reported uncertain (`make_regression_clouds.py:89-96`). |
| `make_b4_family` | `:481` | malformed-row refusals, 50,000-1,100,000 rows (`:405-428`) |
| k2 F2 / F3 / F4 | `k2:136-137` | joint-set status cases |
| `ovh`, `runs`, `strip` | `u8_fixtures.py:87,99,104` | overhang faces, one NA chain, duplicate-group conflict (`:11-14`) |
| `flat60` | `u8_3_fixtures.py:430-460` | 38,400 points (`:415`), no edges |
| WEDGE / line / fold clouds | `test_u7_v2_convexity.py:334,465` | WEDGE gives wedge-feasible points (hazard_code 1 or 2) (`:194-197`) |

### 11.6 Not usable

- **Untracked, not usable:** `tests/data/u3_0`, `u4_0`, `u4_1`, `u4_2`, `u5_0`, `u5_1`, `u5_3`, `u5_5`, `u6_0`, `u6_1`, `u6_2`, `u7_0`, `u8_0` (including `u8_0/u8_0_synth.py` `build()`); `tests/data/u7_1/u71_04only*`; `tests/test_n9_*.py`; and the `tests/u3_0…u7_*` experiment scripts (`git status`).
- **Gitignored outputs, not committed:** `tests/data/*.txt` (multi_facet, headered_zonec, headerless, ambiguous, trap, gentle_fold, `bad_*`), `b4_manifest.json`, `fold_sweep/`, `orientation_sweep/`, `n9_0` to `n9_2/`, `n11_0/` (`git status --ignored`). Regenerate them in `<FX>` from the generators above.

### 11.7 Findings and notes

- **Pipeline finding: none.** No JSON-versus-code disagreement turned up for the facts used here. The UI-1 suite checked the prompt ids, call sites and conditions against the source (`AFTER_UI1.log:15-16,19-41`).
- **Stale test answers (test side):** `BASE_ANSWERS` (`tests/r1_fixtures.py:163-165`) scripts "Keep the supplied" and "Use the supplied". Neither matches any anchor in the JSON or any string in `geohazard_pipeline/*.py`. They are stale but harmless, since unused answers are ignored.
- **pyproj (test side):** the LAS twin needs pyproj (`ui1:1057,1064`). The JSON environment lists only laspy and psutil as optional (engine_interface.json:13709-13720) and does not mention pyproj.
- **Generators that write into the pipeline tree:** `make_regression_clouds.main()` (`:98`), `make_regression_clouds.make_b4_family()` (`:431`, `:469`), `sweep_orientation_boundary` (`:64-67`), and the `tests/data/u8_2/patches/apply_u82_*.py` scripts (they edit `geohazard_pipeline/`). Never call them from LithoCloud; use the scratch scripts. `las_cloud` and every `MF` helper read the gitignored `tests/data/multi_facet.txt` (`r1_fixtures.py:148`).
- **Gaps in the set below:**
  - No uncertain chain (MF, BWE and columns all report uncertain 0); use `make_fold` below 62° if needed.
  - No primary wedge-feasible chain (BWE and columns: 0 feasible; MF: 0 primary eligible); use WEDGE if needed.
  - D3, DC and LR produce none of these outputs (`ui1:1033-1045`): the sector files (one sector), `hinge_candidates.csv`, `panel_F_convexity_NA`, `edges_feasible_concave.las`, `02_orientation/points_xyz.npy`, `02_orientation/extras_rotated.npz`, `_BLOCKED.json`, `FAILED.json`.

### 11.8 Recommended minimal set

| # | fixture | runs | covers | why this one |
|---|---|---|---|---|
| 1 | **Columns (base)** | `D3_CFG --yes` 01→06; `DC_CFG --yes` 01→06; one interactive 01→03 with `TC_CFG` | F-1, F-2 (computed), **F-3 (the only non-zero fixture)**, S-1, S-2 (`edge_free/`, `fit_population.csv` under `fit_on "clean"`, engine_interface.json:10168); convex 12 + concave 12 chains; `joint_set_review` + `adoption_confirmation` on an unresolved status; the common ingest, orientation and 03 prompts (the interactive run stops at 03, so no 05 or 06 prompt is exercised). Dropping `adopt` gives the fail-closed `--yes` branch. | Widest output coverage of any committed fixture (163 / 175 files). The three F/S output families' `requires` all hold at the defaults (`set_probability` and `direct_toppling` true, engine_interface.json:5027,5144; `stereonets.enabled` true, :5875). About 4 min per run. |
| 2 | **wall75** | interactive 01→06 like U0 (`w0` = PRESERVE + REF_DIR); a legacy 05 redo like U4; `WALL_CFG --yes` | `03.normals_source`; the role question with a natural candidate (j, f, u, x); `05.face_adopt`, `05.friction`, `06.point_radius`; all four legacy 05/06 prompts; `joint_set_review` (expected, fact in 11.3); edges (23 chains) | The only committed fixture with supplied normals, a face-parallel set and edges together. It replaces F1 for the 03 prompts by their conditions; UI-1 verified those prompts on F1 (`AFTER_UI1.log:27-31`), so the first LithoCloud run should confirm them on wall75. About 2 min. |
| 3 | **MF + MF-LAS** | MF interactive 01→02 like P01A; MF-LAS interactive 01→02 like P02L; `MF_DIR --yes` 01→06; a legacy 04 on a doctored 03 copy like P04I | every 01 prompt; every 02 prompt (the only route to `02.crs_las_trust`); `04.legacy_normal_radius`; the K1 path at default `joint_set_min_facets` only if a run without MIN3 is added (e.g. `MF_DEF`, `test_u6_q1_faces.py:169`, --yes to 03; the listed MF_DIR and P03L/P04I configs both set `joint_set_min_facets` 3); NA edges; convex 1 + concave 1 chains; the role question with the x option only if an interactive MF run to 05 with `exclude_sets []` (MFE, `f1_progress_tables.py:8`) is added; none of the runs listed asks it | Fastest fixture (about 52 s to 06). The twin is the only `.las` fixture that carries a CRS. |
| 4 (optional) | **BWE** | `BW_CFG`, `PBW`, `C_BW`, `B70` | non-zero `set_probability` (41.0 / 61.5 %); the S-2 reference split (24 facets in the fit, 24 left out); the role question on all three sets | Take it only if F-2 must show non-zero values, or if the S-2 reference run is wanted. Otherwise set 1 already covers the F-2 files. |

Coverage of the three-fixture set:
- **Prompt classes:** ingest (3, or any text fixture), orientation (3), facets (1 and 2), decision 03 (1 and 2), legacy 04 (3), default 05 and decision 05 (2), hazard (2), legacy 05/06 (2).
- **Both decision points:** `joint_set_review` (1 and 2) and the role question (2; 3 only with an added interactive MFE run to 05).
- **Convex and concave edges:** 1 and 3 (recorded); 2 (expected from the geometry).
- **Outputs:** F-1, F-2, F-3, S-1 and S-2 all come from 1. S-1 also comes from 2 and 3.

### 11.9 Measured in this analysis (four-family cloud, rockslope, `d338a77`)

| run | settings | result |
|---|---|---|
| smoke (1.2) | plug 1.3.1 Audited, Watson, `--yes`, 01→06 | exit 0, `elapsed_s` 91.5 |
| driven, UTF-8 (4.4) | working set without `all_sets_are_joints`, three methods, `fit_on` clean, `face_parallel_candidate_deg` 60, interactive over pipes, 01→06 | exit 0, 158 s (including the driver's 2 s pauses) |
| driven, locale (4.4) | same, without `PYTHONIOENCODING` | exit 0, 134 s |
| sampled (6.1) | three methods, `fit_on` clean, `all_sets_are_joints` true, `--yes`, 01→05 | exit 0, about 62 s |

The role question on this cloud:

- the adopted face is 27.9/131.3;
- at the default `kinematics.face_parallel_candidate_deg` 20 no set is a candidate (the nearest, set 3, is 22.5° from the
  face);
- at 60, sets 2 (58.3°) and 3 become candidates and the question is asked twice.

The cloud has 0 chains, as recorded, so it exercises no edge class.

## 12. The existing spec against `d338a77`

**What was compared.** The spec `docs/specs/engine-geohazard-v2.md` was written against pipeline dd806ff. The lithocloud plug is at 7e5b4ca. Both were re-read against geohazard-pipeline d338a77, which is dd806ff plus S-1, S-1b, S-2, F-1, F-2, F-3 and UI-1 (`git log dd806ff..d338a77`). The interface file's own `commit` field reads f869600, the parent of d338a77; this is by design (DECISION_UI1_2026-11-19.md:54-56). Nothing was executed. "Fails" below means "fails by reading the code".

**Citation keys**
- **EI** = `docs/engine_interface.json` in the pipeline repo, cited by JSON path. List indices are 0-based.
- **pl** = a pipeline file:line at d338a77.
- **lc** = a lithocloud file:line at 7e5b4ca.
- **PF** = pipeline finding: the JSON, or a pipeline docstring, disagrees with the code.

### Table 1 — engine-geohazard-v2.md, section by section

| § | Title (the spec's own) | Verdict | How / why | Driven by |
|---|---|---|---|---|
| (head) | Status; "Rule 1 (restated)" (cites dd806ff; "a later pipeline change goes through ... a new gap check here") | changes | Re-base every dd806ff `config.py` line citation onto EI paths. This section is the "new gap check" the head calls for. | EI `commit`; `git log dd806ff..d338a77` |
| 0.1 | What v2 does, in one paragraph | changes | Option A and the two decision panels still hold. EI has exactly two decision points. Its 23 prompt sites are the 22 of gap §3.1, with the 06 radius prompt split by mode. Three things change: (1) the panels' evidence now depends on `joint_sets.fit_on` and on the S-1 diagnostic; (2) progress comes from `progress.json`, not from stdout; (3) both presets must be re-read from the example files at d338a77. | EI `decision_points[*].id`; EI `prompts[06.point_radius]`, `prompts[06.legacy_point_radius]`; EI `progress.notes[2]`; pl `configs/default_example.json:10` |
| 0.2 #1 | Option A or B | stays | The pipeline now documents the pipe contract itself: start with `python -u`, and detect a prompt on the unterminated last line. B is still impossible for 03, because an adoption refusal leaves only `outward_orientation.json`. The `--redo 05_stereonet --yes` fallback for roles still works through the two family lists. | EI `environment.notes[0]`, `[1]`; EI `cli.refusals` (family `03_joint_sets`, "Nothing was written except outward_orientation.json."); EI `decision_points[role_question].config_forms` |
| 0.2 #2 | Interpreter | stays | rockslope (Python 3.11) is above the documented minimum of 3.10. numpy, scipy and matplotlib are required; psutil is optional. **PF:** EI says psutil feeds "the per-stage memory record", but only stage 06 starts the memory watch. | EI `environment.python.min`, `.required`, `.optional[psutil].used_for`; pl `geohazard_pipeline/s5_hazard.py:1667` (the only caller of `run_manager.py:368 watch_resources`) |
| 0.2 #3 | `exclude_sets` empty | changes | Both existing paths stay: `[-1]` is still in the example file, and `[]` still offers `x`. Add a third path from F-1: `kinematics.all_sets_are_joints: true`. It gives role j to every undecided candidate, asks nothing, and never stops a `--yes` run. The loader refuses it with a non-empty `face_surface_families` or under kinematics legacy mode. | pl `configs/default_example.json:17`; EI `decision_points[role_question].config_forms`; EI `config.cross_field_rules` X20, X21; EI `prompts[05.candidate_role].suppress` |
| 0.2 #4 | Presets | stays | Built as a shell feature in G3a (f1209ab, 311d30e, 8ea5bf2). Nothing in EI affects the shell side. | lc `app/lithocloud/ui/job_runner.py:357` |
| 0.2 #5 | Keep `--yes` | stays | There are still four fail-closed stops. `config_used.json` records the effective `assume_yes`, so importing a `config_used.json` would switch batch mode on (see #12). **PF:** the main.py docstring names only one of the four stops ("still HARD-STOPS if north cannot be verified"). | EI `cli.arguments[yes]`; EI `cli.semantics[21]`, `[23]`; pl `geohazard_pipeline/main.py:11` |
| 0.2 #6 | Ship the four-family cloud | stays | Shipping it was declined; the cloud is built at test time. `build()` is at pl `tests/test_k2_model_selection.py:239`. `FAM4` is not in that module; it is at pl `tests/js1_fixtures.py:518`. | pl files cited |
| 0.2 #7 | Friction default | changes | 34.0 stays (pl `configs/default_example.json:20`). The claim "the Audited preset equals `default_example.json` field for field" no longer holds. The file now sets `joint_sets.fit_on: "clean"`, while the engine default is `"all"`. It also adds four keys at their default values. Whether Audited should take `fit_on: "clean"` is Mohammad's decision (CLAUDE.md rule 2). | pl `configs/default_example.json:10, 23-25, 28`; EI `config.blocks[joint_sets].keys[fit_on].default` |
| 0.2 #8 | Reference point entry | stays | The reference forms are unchanged. A null reference stops 03 whenever the pipeline decides the normal signs. The README still carries the `[0, 0, 0]` warning. | EI `config.blocks[orientation].keys[reference]`; EI `config.stage_rules` S2; pl `configs/README.md:13` |
| 0.2 #9 | Redo | stays | Stages 01-05 are still reused on presence alone, and there is still no `--from`. | EI `cli.semantics[5]`, `[7]`, `[24]` |
| 0.2 #10 | Memory guard | stays | EI has no memory figures; the numbers are still in pl `docs/HOW_TO_RUN.md:438-439`. After a run, a memory record exists for 06 only (see the PF under #2). | EI `environment` (no memory entry) |
| 0.2 #11 | Legacy preset and `use_input_normals` | stays | The legacy file still omits the key. Enter at the normals prompt has a default only when the key is given. | pl `configs/legacy_reproduction.json:7-10`; EI `config.blocks[facets].keys[use_input_normals].presence_sensitive` |
| 0.2 #12 | Config record Export / Import | changes | Keep both. Import must refuse or strip a `config_used.json`: EI says it "is not a reusable --config", because it holds the legacy hazard keys as given (a default 06 then stops) and it holds `assume_yes`. Export must write ASCII JSON, because the loader reads the file in the locale encoding. | EI `config.notes[10]`, `[12]`; EI `cli.semantics[23]` |
| 0.2 #13 | Register the labelled clouds | stays | The new point outputs are also `kind: point_cloud`: the 05 `edges_direct_toppling_*` clouds and 03 `edge_free/fit_edge_class.npz`. | EI `outputs.folders[05_stereonet]`, `[03_facets/joint_sets/edge_free]` |
| 0.2 #14 | Fix the current plug first | obsolete | Done in G1 (6954d41, plug 1.1.0). | lc git history |
| 0.3 | Boundaries | stays | The split holds. One new boundary point: `progress.json` (schema `progress-1`) is engine-specific. Either the plug translates it, or the manifest declares a progress file in an engine-agnostic form. | EI `progress.file`, `progress.schema`, `progress.keys` |
| 1.1 | Driven interactive mode — **Manifest** | changes | The "anchors unique" validation must be relaxed. `06.point_radius` (default mode) and `06.legacy_point_radius` (legacy mode) share one anchor, and both take the same Enter answer. | EI `prompts[06.point_radius].anchor`, `prompts[06.legacy_point_radius].anchor`, `.mode` |
| 1.1 | **`prompts_<action>.json` schema v1** / field semantics | changes | Take the anchors from EI instead of copying them by hand. EI anchors are fixed substrings of each prompt, pinned by the UI-1 suite. They are not always the terminal suffix: 12 of the 23 stop before a placeholder or a fixed tail (section 4.3), so match with `anchor in last_line`. The spec's `prompt_tail` already covers EI's endings (`: `, `] `, `? [y/n] `). Add a per-entry `mode` filter (default / legacy). The unexpected-prompt fallback stays. | EI `prompts[*].anchor`, `.template`, `.mode`; EI `environment.notes[1]`; pl `docs/DECISION_UI1_2026-11-19.md:73-75` |
| 1.1 | **Process plumbing** | changes | (a) Set `PYTHONIOENCODING` (or `-X utf8`): the pipeline sets no stream encoding on a pipe. (b) Under `progress.console: "auto"`, no `[progress]` line reaches a piped stderr. Read `<native run>/progress.json` instead; note it has no awaiting-input state. Do not use `"always"`: it would mix `[progress]` lines into the stderr block the spec keeps as failure text. (c) A refusal prints the message alone; a crash prints `Traceback (most recent call last):`. (d) Cancelling by closing stdin makes the pending `input()` raise `EOFError` with a traceback; that must be mapped to CANCELLED, not FAILED. | EI `environment.notes[2]`, `[6]`; EI `progress.notes[0]`, `[2]`, `[3]`; EI `cli.exit[1]`, `[3]`; EI `cli.refusals` (family `python_exception`, `EOFError`) |
| 1.1 | **Answer validation before writing** | changes | The "3 unusable answers → SystemExit" rationale covers only the `bounded` prompts. Typed fields are mandatory, not just a convenience, for the rest. Six prompts are `unguarded` (a bad answer gives a traceback): `02.rotation_angle`, `05.face_adopt`, `05.legacy_exclusion`, `05.legacy_min_chain_length`, `06.point_radius`, `06.legacy_point_radius`. Two are `single_shot` (the first bad answer stops the run): `04.legacy_normal_radius`, `05.friction`. | EI `prompts[*].bad_answers` |
| 1.1 | **Record** | stays | `prompt_log.jsonl` stays as the UI-side trace. EI lists what the pipeline itself records for each prompt and each decision. | EI `prompts[*].records`; EI `decision_points[*].recorded` |
| 1.2 | Generic prompt panel | changes | Evidence should be EI's `evidence_before` lists, with their `when` conditions:<br>• Review: with `fit_on: clean`, add `03_facets/joint_sets/edge_free/stereonet_*.png`.<br>• Role question: add `04_edges/edges.csv`, `chains.csv`, `analysis/stereonets/stereonet_comparison.png` and `fisher_facets.csv`.<br>The console pane can be cut at the `printed_before` anchors. Resolving globs "under the studio run folder" fails on `redo_stage`, because reused stages stay in the earlier run; resolve them through `resolved_run.json` `stages.<st>.source_run`. The no-pre-selection rule stays. | EI `decision_points[joint_set_review].evidence_before`, `[role_question].evidence_before`, `[*].printed_before`; EI `outputs.rules[1]`; EI `cli.semantics[3]` |
| 1.3 | Presets | stays | Built in G3a. The preset values are covered under §2.5. | lc `app/lithocloud/ui/job_runner.py:357` |
| 1.4 | Pre-flight, preview, export, import | changes | The hook stays. Pre-flight can now read the loader's rules X1-X34 and A1 directly from EI. It can also warn on the stage rules that the loader accepts but a stage refuses (S3a, S4, S4b, S5, S6a). Import changes as in 0.2 #12. | EI `config.cross_field_rules`; EI `config.stage_rules` |
| 1.5 | Field types | changes | `record_list` stays for the two family lists. For `exclude_sets`, the `id` column becomes optional: an entry without `id` is an axial target. `xyz_point` stays. | EI `config.blocks[stereonet].keys[exclude_sets].elements`; EI `config.blocks[kinematics].keys[declared_joint_families]` |
| 1.6 | Out of scope for the shell in v2 | stays | "Save roles into the form" is now partly covered by `all_sets_are_joints`. | EI `decision_points[role_question].config_forms` |
| 2.1 | Commit 1 — fix the current plug | obsolete | Delivered in G1. One claim was wrong at dd806ff and is still wrong: `sector_kinematics.csv` never vanished. It is written only when more than one sector holds a defined chain (dd806ff: `s4_stereonet.py:2077`). | EI `outputs.folders[05_stereonet].files[sector_kinematics.csv].when`; pl `geohazard_pipeline/s4_stereonet.py:2125-2138` |
| 2.2 | `engine.yaml` v2 | changes | Not built: the manifest is 1.3.1 and has no `prompts`, `preflight` or `import_config` keys. The spawn line still matches EI: `-u -m geohazard_pipeline.main`, with the repo root as cwd. Drop the `_<HHMMSS>` tag suffix (see Table 2). `engine_version.json` duplicates the manifest's `code` record, but keep it: it is the only record when the config is refused before a run folder exists. Re-pin the comment to d338a77. | lc `engines/geohazard/engine.yaml:20`; EI `environment.notes[0]`, `[7]`, `[9]`; EI `cli.semantics[13]`, `[15]`, `[18]` |
| 2.3 | Form — frequently used | changes | Add two fields: `joint_sets.fit_on` (all / clean; engine default `"all"`; `clean` refused under any of the six legacy switches (X24); applies in default mode only) and `kinematics.all_sets_are_joints` (bool, default false). Every existing key, default and choice is still valid against EI. | EI `config.blocks[joint_sets].keys[fit_on]`; EI `config.blocks[kinematics].keys[all_sets_are_joints]`; X24, X20, X21 |
| 2.4 | Form — Advanced (collapsed) | changes | Add the F-2 keys (`kinematics.set_probability`, `_min_facets`, `_n_theta`, `_n_azimuth`), the F-3 keys (`kinematics.direct_toppling`, `direct_toppling_lateral_deg`) and the nine S-1 `stereonets.*` keys. `progress.*` should be adapter constants, not form fields. New bound: `stereonet.planar_dipdir_window_deg` must be below 90 while `direct_toppling` is true and its lateral limit is null. The write rule should follow EI's `presence_sensitive` list, not field emptiness; in particular, never write `stereonets.enabled` under Legacy unless the operator asks. | EI `config.blocks[kinematics]`, `[stereonets]`, `[progress]`; X34; EI `config.blocks[stereonet].keys[planar_dipdir_window_deg].range.with`; EI `config.blocks[*].keys[*].presence_sensitive` |
| 2.5 | Presets (`presets_run.json`) | changes | Re-transcribe at d338a77. Audited gains `joint_sets.fit_on: "clean"`, pending Mohammad's decision; its four other new keys are at their defaults. Legacy gains `stereonets.enabled: false`, which is already the effective value under a legacy switch. | pl `configs/default_example.json:10, 23-25, 28`; pl `configs/legacy_reproduction.json:34-36`; EI `config.blocks[stereonets].keys[enabled].meaning` |
| 2.6 | Prompts (`prompts_run.json`) | changes | Generate id, anchor, mode and suppress from EI. No prompt site was added since dd806ff. Specific corrections:<br>• `normals`: the per-run `prompts_resolved.json` is unnecessary. When `facets.use_input_normals` is given, Enter takes the config value. The Audited form always writes it; the Legacy preset omits it when the box is unticked.<br>• Under Legacy, the preset's `[-1]` and 0.4 suppress `legacy_exclude`, `legacy_minlen` and `legacy_cats`. The confirmation is never asked, and the review accepts only Enter, `k N`, `m` and `u`.<br>• `role` and `justification` are suppressed by `all_sets_are_joints`.<br>• Treat `q` at the 01 mapping prompt as an operator stop. | EI `prompts[*]`; EI `prompts[03.normals_source].enter`; lc `engines/geohazard/adapter.py:735-736`; EI `prompts[05.legacy_exclusion]`, `[05.legacy_min_chain_length]`, `[05.legacy_edge_categories]`, `[03.adoption_confirmation]`, `[05.candidate_role]` (`.suppress`); EI `decision_points[joint_set_review].config_forms` (the `em_mode` entry) |
| 2.7 | Adapter behaviour — **`preflight run`** | changes | Keep the existing checks. Add X34 and S3a: a Watson adopt form with a non-Watson source passes the loader but stops 03 after the fits. The point-count figures are not determinable from EI. | EI `config.stage_rules` S3a; X34 |
| 2.7 | **`preflight redo_stage`** | changes | The key→stage map stays in the adapter, because EI keys carry `block` and `applies` but no stage. Under `fit_on: clean`, `edges.*` and `stereonets.min_clean_points_per_facet` must map to 03, since 03 then runs 04's edge detection. The diff must compare against dataclass defaults for keys that `config_used.json` omits (`progress.*`, `all_sets_are_joints`, `set_probability*`, `direct_toppling*`). Carrying `adopt` and the waivers into this invocation stays. | EI `outputs.folders[03_facets/joint_sets/edge_free].files[fit_edge_class.npz].meaning`; EI `config.blocks[stereonets].keys[min_clean_points_per_facet].meaning`; EI `outputs.rules[3]`; EI `cli.semantics[11]`; S7a-S7f |
| 2.7 | **`run` / `redo_stage`** | changes | Exit mapping: add `aborted by user at column mapping` to the two operator stops. Tell a refusal from a crash by the traceback text. Echoing the `NOTICE: NOT reusing` lines stays. | EI `prompts[01.mapping_accept].answers`; EI `cli.refusals` (families `02_blocked`, `03_joint_sets`); EI `cli.exit[3]`; EI `cli.semantics[10]` |
| 2.7 | **`import_config`** | changes | As in 0.2 #12. | EI `config.notes[10]` |
| 2.7 | "No in-process pipeline run anywhere" | stays | Correct for driven mode, which needs a child process for the pipes. It is a design choice, not a pipeline requirement: EI documents `main.main(argv)` as the in-process entry. | EI `cli.semantics[26]`; EI `cli.exit[6]` |
| 2.8 | Artifacts registered (`outputs.json`) | changes | Details in Table 2a:<br>• new keys for S-1, S-2, F-2 and F-3;<br>• F-1's two tables plus `sector_kinematics.csv` added to existing keys;<br>• method globs restricted to the method folders.<br>`prompt_log` was never built, and `engine_version` is folded into `run_manifest`. EI names each stage's `_DONE.json` `output_fingerprints` as the definitive file list. | EI `outputs.folders`; EI `outputs.rules[7]`; lc `engines/geohazard/adapter.py:967-971` |
| 2.9 | Tests — **shell unit tests** | changes | The fake engine should print EI's prompt templates, including the unguarded and single-shot behaviours. | EI `prompts[*].template`, `.bad_answers` |
| 2.9 | Tests — **plug tests** | changes | The strict-loader acceptance test stays. The field-for-field preset test fails for both presets against the d338a77 example files (by reading, not run). Add a drift test of params, presets and outputs against EI. | lc `tests/test_geohazard_adapter.py:1581-1596` |
| 2.9 | **Smoke 1** (multi_facet) | changes | `tests/data/multi_facet.txt` is git-ignored in the pipeline: it exists on this machine but is not part of d338a77. Whether `fit_on: clean` changes the expected K1 path is not determinable from the files. | pl `.gitignore:186`; pl `tests/data/closing/STEP3_compare_tool.py:9` |
| 2.9 | **Smoke 2** (four-family) | stays | The builder exists (see 0.2 #6). The fixture has 0 edges by design. Its behaviour under `fit_on: clean` is not determinable from the files. | pl `tests/data/js_1/STEP3_FAM4_J1.md:329` |
| Part 3 | Implementation plan | changes | G1, G2 and G3a-d are done. G3d (progress lines) was not in the plan and is now obsolete (see Table 2). Insert a plug re-baseline session at d338a77 before G4: generate params, presets and outputs from EI, and retire `progress.py`. In G8, generate the prompts file from EI. G4-G7 are unchanged. | lc git history; EI |
| Part 4 | Risks and open points | changes | • Anchor drift is mitigated: EI anchors are written by hand in `geohazard_pipeline/tools/interface_data.py`, emitted by the generator, and checked against the source by UI-1 case 4a, so a reworded prompt shows up as an EI diff first.<br>• "rockslope ≠ base" stays: EI declares no version bounds.<br>• The memory risk stays.<br>• The `legacy_up` smoke risk stays (not determinable from the files). | pl `docs/DECISION_UI1_2026-11-19.md:73-75`; EI `environment.notes[11]`, `.activated_environment` |

### Table 2 — the G1..G3d deliverables in lithocloud

| Deliverable (lc at 7e5b4ca) | Verdict | How / why | Driven by |
|---|---|---|---|
| `engines/geohazard/tools/gen_params.py` — the hand-written field table | changes | No default has drifted: apart from three deliberate plug choices, every transcribed default equals the EI default. The three are friction 34.0, downstream source `auto`, and the fixed-K field's 3 (EI `joint_sets.fixed_k` default null; written only under K mode fixed, where X10 requires a value). Changes needed:<br>• Add the 20 keys introduced in S-1..F-3: `fit_on`; `all_sets_are_joints`; 4× `set_probability*`; 2× `direct_toppling*`; 9× `stereonets.*`; 3× `progress.*` (the last three as adapter constants, not fields).<br>• Planar window `max=180` (:269-271) must stay below 90 under the default direct toppling (X34).<br>• `kappa_precision_deg` (:242-245) lacks EI's upper bound of 153.13.<br>• The multiscale help (:159-161) says "the best planarity wins"; EI says the key is "validated by the loader but read by no stage". The code agrees with EI: pl `config.py:221` and `:1359` are its only uses.<br>• `BATCH_HELP` (:33-35) lists an undecided face-parallel set as a stop, but with the plug's `[-1]` those candidates stay role_unresolved under `--yes`.<br>• Re-pin the docstring (:20-22) to d338a77.<br>Better still: generate defaults, bounds and choices from EI, and write only labels, help and grouping by hand. | EI `config.blocks[*].keys[*]` (`introduced` S-1/S-2/F-1/F-2/F-3); X34; EI `config.blocks[joint_sets].keys[kappa_precision_deg].range`; EI `config.blocks[facets].keys[multiscale_radii_mult].meaning`; EI `decision_points[role_question].config_forms` |
| `params_run.json` / `params_redo.json` | changes | Regenerate them only through the generator (gen_params rule, :15-18). The structure stays: the `to_stage` and `redo` choices equal EI's, and the `to_stage` default is `06_hazard`. | EI `cli.arguments[to].choices`, `.default`; EI `cli.arguments[redo].choices` |
| `presets_run.json` (Audited / Legacy, from configs at dd806ff) | changes | Audited: add `joint_sets_fit_on: "clean"` if Mohammad agrees. The Audited preset is also the form default (lc `tests/test_geohazard_adapter.py:1560-1562`), so that default moves with it. The values `all_sets_are_joints false`, `set_probability true`, `direct_toppling true` and `stereonets.enabled true` are engine defaults; add them only if the field-for-field rule is kept. Legacy: `stereonets.enabled false` is already effective, since S-1 is off under a legacy switch when the key is absent. Re-pin the source note to d338a77 (lc `engine.yaml:21-22`). | pl `configs/default_example.json:10, 23-25, 28`; pl `configs/legacy_reproduction.json:34-36`; EI `config.blocks[stereonets].keys[enabled].meaning` |
| `adapter.py` `_CONFIG_MAP` (:154-245, 78 entries) | changes | Every target still exists in EI, and none is retired or deprecated. Add mappings for the new fields. | EI `config.blocks`; EI `config.retired_keys` |
| `_LEGACY_CONFIG_MAP` (:250-263, 12 entries) | stays | Unchanged: the switch/waiver pairs of X4, X7, X19, X22 and X23, the X5 waiver `orientation.allow_legacy_up` alone (the `legacy_up` reference is built outside the map), plus the legacy-only `stereonet.min_chain_length_m` (S5). Do not add `stereonets.enabled`: absence already means off under legacy, and its presence would decide the matter. | EI X4, X5, X7, X19, X22, X23; EI `config.blocks[stereonet].keys[min_chain_length_m].applies`; S5; EI `config.blocks[stereonets].keys[enabled].presence_sensitive` |
| `_GATES` (:345-356) | changes | New gates:<br>• `fit_on`, `all_sets_are_joints`, `set_probability*` and `direct_toppling*` → preset `audited` (X24, X21; the F-2 and F-3 keys apply in default mode only).<br>• `direct_toppling_lateral_deg` → `direct_toppling` true.<br>• `set_probability_*` → `set_probability` true.<br>• `stereonets.*` → `stereonets.enabled` true, except `min_clean_points_per_facet`, which also serves the `fit_on: clean` fit and set probability, so it stays ungated.<br>The existing transitive liveness check (:364-372) already handles the chains. | EI `config.blocks[kinematics].keys[set_probability].applies`, `[direct_toppling].applies`; EI `config.blocks[stereonets].keys[min_clean_points_per_facet].meaning`; X21, X24 |
| `RETIRED_CONFIG_KEYS` (:294-304) | changes | All nine entries stay blocked; their EI grounds are X30, S5, the deprecated aliases in `retired_keys`, S4, S4b, the refused `retired_keys`, and the top-level `assume_yes`. Extend the safety net with `hazard.toppling_strike_window_deg` and a non-null `hazard.min_chain_length_m` (S4), `joint_sets.em_restarts` and `joint_sets.kmeans` (refused), and `kinematics.allow_unverified_outward` (deprecated alias). The plug writes none of these today. | EI `config.retired_keys`; EI `config.stage_rules` S4, S4b, S5; X30 |
| `AUDITED_ONLY` (:321-336; `gen_params.py:589-604`) | changes | Add the new default-mode fields: `fit_on`, `all_sets_are_joints`, 4× `set_probability*`, 2× `direct_toppling*`. One existing entry does not match EI: `joint_sets_kappa_precision_deg` applies in both em_modes. Hiding it under Legacy is harmless (unwritten means 0.5, as in the legacy file), but G3b's reason, "refused or ignored in legacy mode", does not hold for it. | EI `config.blocks[joint_sets].keys[kappa_precision_deg].applies` |
| `engines/geohazard/progress.py` (G3d heartbeat + K counter around `fit_k` / `kmeans_fit_k` / `gmm_fit_k`) | obsolete | F-1 moved both features into the pipeline:<br>• a "joint sets" task per method and K, with `k_index` / `k_total`;<br>• a separate "joint sets diagnostic" task;<br>• a heartbeat every `progress.heartbeat_s` (10 s), plus `progress.json`.<br>In the console window stderr is the console (lc `app/lithocloud/ui/job_runner.py:183-189`). So under `progress.console: "auto"` the pipeline already prints its own `[progress]` lines there, and the plug's K lines duplicate them. The plug's 60 s heartbeat watches stdout only (:134-160), while `[progress]` goes to stderr, so it fires even while the pipeline is reporting. The wrapped functions still exist (pl `s2_facets.py:2287, 2861, 3531, 3042, 3708, 4014, 3999`), so nothing breaks today; removing the module is cleanup, not a fix. | EI `progress.task_names`, `.line_formats`, `.events[4]`, `.notes[2]`, `.notes[3]`; EI `config.blocks[progress].keys[heartbeat_s].default`; pl `geohazard_pipeline/s2_facets.py:4063-4069, 4113-4117` |
| The 17 output keys of `collect_outputs` (:939-1019; `engine.yaml` outputs :49-66, :81-98) | changes | 12 keys stay and 5 change; 4 new keys are proposed. Details in Table 2a. | EI `outputs.folders` |
| In-process run (`run_geohazard` calling `geohazard_pipeline.main.main` in the adapter, in a console window, `interactive: true`; :1106-1145, `engine.yaml:46, 78`) | stays | EI documents the in-process entry and its contract: it returns None on success and otherwise raises SystemExit (with the message as code) or the exception. `_run_main` follows this. Until driven mode replaces it, also catch non-SystemExit exceptions: today `FileExistsError`, `EOFError` and `MemoryError` escape without an `adapter_error.txt`, because :1129-1145 catches SystemExit only. | EI `cli.semantics[26]`; EI `cli.exit[6]`; EI `cli.refusals` (family `python_exception`) |
| Tag suffix `_HHMMSS` (`_tag_suffix` :866-870; :903-907) | obsolete | The suffix cannot do what G1 claims. The run folder is already `<YYYY-MM-DD_HH-MM-SS>[_<tag>]`, so two launches in the same second get the same suffix and still collide. And every job passes its own studio run folder as `--runs-dir` (:902; `engine.yaml:13-17`), so no two pipeline runs share a parent folder anyway. Keep `--tag <preset>` (or the operator's tag) without the suffix. | EI `cli.semantics[13]`, `[15]` |
| `resolve_downstream_source` (:544-569) | stays | Mapping `auto` to the first ticked method is still needed: EI's choices have no `auto`, and X8 requires a listed method. Refresh the dd806ff citations in the docstring (`config.py:1363`, `:1231`). Add one pre-launch check: with `auto` and Watson unticked, a Watson adopt form (`selected_valid`, `{"K": N}`) passes the loader but stops 03 (S3a). | EI `config.blocks[joint_sets].keys[downstream_source].choices`; X8; S3a |
| Batch K-means check (`BATCH_KMEANS_MESSAGE` :587-591; check :749-756) | stays | The pipeline behaviour is unchanged. Under `k_mode: auto` the K-means status is `unresolved_model_selection_sensitive` (or `sets_unresolved` when no K is valid), never automatic, so `--yes` without `adopt` stops 03 (S3d); `fixed` plus a resolved status is adopted automatically. Refresh the citations: dd806ff `s2_facets.py:5650-5661` and `:5517` are now `:5703-5714` and `:5570`. | EI `config.stage_rules` S3d; pl `geohazard_pipeline/s2_facets.py:3026-3039, 5562-5575, 5700-5714` |

### Table 2a — the 17 output keys, plus the proposed new keys

| Key | Files today (lc `adapter.py`) | Verdict | How | Driven by |
|---|---|---|---|---|
| `run_card` | `resolved_run.json` (:966) | stays | — | EI `outputs.folders[.].files[resolved_run.json]` |
| `run_manifest` | `manifest.json` + `engine_version.json` (:967-971) | stays | — | EI `outputs.folders[.].files[manifest.json]` |
| `config_used` | `config_used.json` (:972) | stays | Label it "not a reusable --config" wherever import is offered. | EI `outputs.folders[.].files[config_used.json].meaning`; EI `config.notes[10]` |
| `stage_reports` | `<stage>/_DONE.json` (:973) | stays | — | EI `outputs.rules[7]` |
| `ingest` | `01_ingest/{columns,spacing}.json` (:975) | stays | — | EI `outputs.folders[01_ingest]` |
| `orientation` | `02_orientation/orientation.json`, `03_facets/outward_orientation.json` (:976) | stays | — | EI `outputs.folders[02_orientation]`, `[03_facets]` |
| `facets` | `03_facets/facets.csv` (:977) | stays | — | EI `outputs.folders[03_facets].files[facets.csv]` |
| `joint_sets` | `joint_sets.csv`, `joint_set_membership.csv` (:978) | stays | — | EI `outputs.folders[03_facets]` |
| `joint_set_search` | per-method CSV / JSON files + `comparison.csv` (:979-987) | changes | The `03_facets/joint_sets/*` loop now also enters S-2's `edge_free/` folder and registers its `manifest.json` (that name is in the per-method file list, :934). Iterate `stats.joint_sets.method_outputs.methods_run` instead, or skip `edge_free`. | EI `outputs.rules[5]`; EI `outputs.folders[03_facets/joint_sets/edge_free]` |
| `joint_set_figures` | `03_facets/joint_sets/*/{stereonet,criteria}_*.png` (:988-991) | changes | The pattern `*/stereonet_*.png` now also matches `edge_free/stereonet_{all,clean,edge,comparison}.png`. Move those four to the new edge-free key. | EI `outputs.folders[03_facets/joint_sets/edge_free]` |
| `edges` | four CSVs (:993-997) | stays | `degenerate_contacts.csv` may be a 0-byte file. | EI `outputs.rules[12]` |
| `kinematics` | `kinematic_summary.json`, `kinematics_record.json`, `face_orientation.json` (:999-1003) | changes | Add `kinematic_tables.json` (F-1). | EI `outputs.folders[05_stereonet].files[kinematic_tables.json]` |
| `kinematic_tables` | six CSVs (:1004-1009) | changes | Add `wedge_by_class_and_pair.csv` and `planar_toppling_by_set.csv` (F-1), plus `hinge_candidates.csv` and `sector_kinematics.csv` (both written only when the data has them). | EI `outputs.folders[05_stereonet]` |
| `stereonet_figures` | `05_stereonet/*.png` (:1010) | changes | The glob now also picks up `set_probability.png` and `direct_toppling.png`. Move them to their own keys. | EI `outputs.folders[05_stereonet].files[set_probability.png]`, `[direct_toppling.png]` |
| `hazard_tables` | five CSVs (:1012-1016) | stays | — | EI `outputs.folders[06_hazard]` |
| `hazard_maps` | `map_*.png`, `edge_length_distribution.png` (:1017) | stays | — | EI `outputs.folders[06_hazard]` |
| `layer_guide` | `LAYER_GUIDE.txt` (:1018) | stays | — | EI `outputs.folders[06_hazard]` |
| *new* `edge_free_stereonets` (S-1) | `analysis/stereonets/{stereonet_*.png, fisher_points.csv, fisher_facets.csv, dips_facets.csv, dips_points.csv, plot_data.json, manifest.json}` | new | Lives outside every stage folder and exists only when 04 ran in this invocation. A `FAILED.json` there marks a failed diagnostic. | EI `outputs.folders[analysis/stereonets]`; EI `outputs.rules[2]` |
| *new* `joint_set_edge_free` (S-2) | `03_facets/joint_sets/edge_free/{clean_facets.csv, fit_population.csv, manifest.json, stereonet_*.png}` | new | Only with `fit_on: clean`. | EI `outputs.folders[03_facets/joint_sets/edge_free]` |
| *new* `set_probability` (F-2) | `05_stereonet/set_probability.{csv,json,png}` | new | Default mode with `kinematics.set_probability` true. | EI `outputs.folders[05_stereonet].files[set_probability.csv]` |
| *new* `direct_toppling` (F-3) | `05_stereonet/direct_toppling_chains.csv`, `direct_toppling_by_class_and_pair.csv`, `direct_toppling.{json,png}` | new | Default mode with `kinematics.direct_toppling` true. | EI `outputs.folders[05_stereonet].files[direct_toppling_chains.csv]` |

## 13. Open decisions for Mohammad

Each decision gives my recommendation and its reason. Nothing below is implemented; each one needs your yes (CLAUDE.md
rules 2 and 6).

1. **Audited preset gains `joint_sets.fit_on: "clean"`; Legacy gains `stereonets.enabled: false`.**
   Recommendation: yes to both, and keep "all" selectable.
   - `configs/default_example.json` now sets clean, and `configs/README.md` calls it "the recommended workflow" (S-2).
   - The two preset tests fail until the presets follow the files (1.1).
   - Clean changes the Audited result against plug 1.3.1, and S-2 was checked on fixtures only. The first wall run should
     watch memory, because 03 then runs 04's edge detection.
2. **How the engine is started in driven mode.** Recommendation: the adapter starts `python -u -m geohazard_pipeline.main`
   as a subprocess from the pipeline root. Its stdin and stdout are inherited from the adapter, which the shell pipes,
   so there is no relay. The adapter captures stderr and copies it through, and sets `PYTHONIOENCODING=utf-8`.
   - The exit code plus the stderr text then separate refusal, crash and success exactly as `cli.exit` says.
   - A memory blow-up kills only the pipeline.
   - The in-process patching of G3d is no longer possible, and no longer needed.
3. **Remove `engines/geohazard/progress.py`** (the G3d heartbeat and K counter). Recommendation: yes, in the plug
   re-baseline session.
   - The pipeline now prints the same K information and a heartbeat on stderr, and writes progress.json (6.3).
   - It patches engine internals and cannot survive decision 2.
4. **The "input check" dialog replaces spec 2.6's automatic answers** for 01 mapping, 01 spacing and the 02 CRS / local
   frame. Recommendation: yes. The dialog shows the engine's proposal and has one tick, "accept the engine's input
   proposals for this cloud", which is off for a new cloud.
   - These answers decide every downstream trend (north) and every spacing-relative scale.
   - The proposal is on stdout only, at the moment of the question (10, row "input check").
5. **`05.face_adopt` (the adopted global face).** Recommendation: show it as a fourth input-check screen, not an
   automatic Enter. The face enters every kinematic test. Enter adopts the engine's estimate (measured: 27.9/131.3), and
   a wrong face silently changes every result.
6. **`facets.verify_input_normals` in the frequently-used group.** Recommendation: do not expose it.
   - It is "Deprecated and not read; any value other than true stops 03_facets" (S1).
   - Show `facets.use_input_normals`, with `facets.input_normal_orientation` beneath it, instead.
7. **The five legacy switches** are marked mode "both" in the JSON. Recommendation: place them in the Legacy group with
   the 14 legacy-only keys, not in Advanced. An Audited form that offers `kinematics.legacy_mode` would let a user leave
   the audited method by accident.
8. **Form generation from the JSON.** Recommendation: yes, in a plug re-baseline session before G4. The JSON plus
   `form_overlay.json` replace `gen_params.py`'s field table. The generator refuses an unknown schema, an unplaced key or
   a label over 28 characters, and the committed params files stay byte-identical to its output (section 3). This ends
   the hand transcription that produced the planar-window and kappa bound drifts (2.2, 2.4).
9. **Runtime gate.** Recommendation: the adapter reads the pipeline's committed `docs/engine_interface.json` before
   launch. It refuses a missing file or a schema other than `engine-interface-1` (exit 2, `adapter_error.txt`), and never
   compares `commit`.
10. **Pre-launch checks the loader leaves to itself or to a stage.** Recommendation: add adapter checks for:
    - the two-field rules X2, X3, X6, X12, X14;
    - X13 under Legacy;
    - the adopt-form rules X15-X18;
    - X25, X34 (planar window below 90 while direct toppling is on: a form bound today);
    - S3a and S6a.

    They are cheap, and today the user meets them only as a loader message or a stop after 03.
11. **The redo rule (section 8).** Recommendation: implement R1 (redo floor from a per-key earliest-stage map, kept in
    the overlay) and R2 (always send the whole config) with driven mode, and R3 (the lineage check) next.
    - Stages 01-05 are reused silently whatever changed.
    - The lineage break is not caught by any computed stage: pipeline finding 5 in section 8.
12. **Registration.** Recommendation: add the keys proposed in 9.1, move the five accidental edge-free registrations,
    and register only the 06 labeled cloud. Today 66 of 136 files of a six-stage run are unregistered, including every
    F-2, F-3 and S-1 table.
13. **Wording.** Recommendation:
    - Put the reading paragraph of 9b into both action descriptions of engine.yaml now (plug-only).
    - Decide separately whether the shell schema gets per-output captions. That is a shell change outside
      `engines/geohazard`, and today the one place R1-R7 could appear next to a result.
14. **Pipeline findings.** Recommendation: send them to the pipeline project as a list; nothing is fixed here.
    - the `ADOPTION_RULE` wording (5.2);
    - the set-probability and direct-toppling qualifiers missing from the JSON, and the convex / concave readings in no
      record (9b P1-P4);
    - the hazard-index and undefined phrases found only in code, MANUAL or README (9b P5-P8);
    - `random_seed` and `stereonet.dpi` meanings, `cli.semantics[7]`, the undocumented refusals, and the missing 03↔04
      lineage check (8.6);
    - psutil feeding only the 06 memory record (12, 0.2 #2);
    - pyproj not listed in `environment` (11.7).
15. **Fixtures.** Recommendation: adopt the minimal set of 11.8 (Columns, wall75, multi-facet), plus the four-family
    cloud for the equivalence test. The LAS twin needs **pyproj, which rockslope does not have**; adding it is a
    dependency decision (CLAUDE.md rule 7). Without it, `02.crs_las_trust` stays untested.
16. **Interpreter.** Recommendation: run the engine in rockslope, not Anaconda base.
    - The pipeline checks no environment.
    - rockslope meets every requirement in the JSON.
    - Four runs in this analysis completed in it.

    `HOW_TO_RUN.md` documents base only; that is a pipeline doc gap, not a reason to switch.
17. **Pre-flight memory note.** The briefing's "about 1 M points runs all six stages in roughly an hour" is **not in any
    pipeline file**. `HOW_TO_RUN.md` has only the 40.2 GB / 26.6 GB wall figures, and calls the 1.1 M-point figure an
    estimate. Recommendation: you confirm the sentence from your own runs, or it ships as "a few GB, an estimate (not
    measured)".
18. **Plug fixes that do not wait for driven mode.** Recommendation: in the re-baseline session, also catch
    non-SystemExit exceptions into `adapter_error.txt`; `FileExistsError`, `EOFError` and `MemoryError` escape today (12,
    Table 2). Also drop the `_HHMMSS` tag suffix (section 7).
19. **User presets.** Recommendation: store them in the project workspace (`<workspace>/presets/<engine>/<action>.json`)
    as full snapshots with `based_on`, never in QSettings (10.4). They are site records that must travel with the project.

## Appendix A. Intent digest: decisions S-1 to UI-1 and HOW_TO_RUN

**Citation key.** Pipeline repo `geohazard-pipeline` at d338a77 unless a citation is marked **LC** (lithocloud at 7e5b4ca). `S1` = `docs/DECISION_S1_2026-11-11.md`, `S2` = `docs/DECISION_S2_2026-11-12.md`, `F1` = `docs/DECISION_F1_2026-11-16.md`, `F2` = `docs/DECISION_F2_2026-11-17.md`, `F3` = `docs/DECISION_F3_2026-11-18.md`, `UI1` = `docs/DECISION_UI1_2026-11-19.md`, `HTR` = `docs/HOW_TO_RUN.md`, `EI.md` = `docs/ENGINE_INTERFACE.md`, `EI.json` = `docs/engine_interface.json` (cited by JSON path), `CR` = `configs/README.md`, `DE` = `configs/default_example.json`. Code files are under `geohazard_pipeline/`.

### S-1: edge-free point stereonets (2026-11-11; amended by S-1b on 2026-11-12)

- **Diagnostic only.** S-1 makes point stereonets with and without the edge points, plus Fisher K per set. It changes no stage output, stage logic or joint-set fit (S1:3-5, S1:16). A UI shows it as evidence, not as a stage result.
- **Outputs** go to `<run>/analysis/stereonets/`, outside every stage folder (S1:14):
  - `stereonet_all|clean|edge|comparison.png`, plus PDFs when `vector` is set;
  - `fisher_points.csv`, `fisher_facets.csv`, `plot_data.json`, `dips_facets.csv`, `dips_points.csv`, `manifest.json`;
  - `FAILED.json` on any exception.
- **Populations** (fixed by the S-1b ruling): ALL = {-2, -1, 0, 1, 2}, CLEAN = {-1}, EDGE = {-2, 0, 1, 2} (S1:21-23, S1:67-74). The console header reads "EDGE includes N points with convexity not available (edge_class -2)" (S1:75).
- **Switch.** `stereonets.enabled` defaults to true (`config.blocks[stereonets].keys[enabled].default`). When the key is absent, S-1 is on in the audited mode and off under any of the six legacy modes (HTR:458-460, S1:85-90). DE:27-29 ships `"enabled": true`.
- **When it runs.** Only right after a 04 that was computed in the same invocation.
  - After a reused 04 it does not run. The console prints a notice with the standalone command, and the summary line says "not run (04 reused)" (S1:82-84).
  - So a UI that resumes past 04 must offer `python -m geohazard_pipeline.tools.stereonets "<run dir>" [--config <json>]` (S1:62, HTR:462-466).
  - While S-1 runs, progress.json stays at `stage_done` / `04_edges` (EI.md:930).
- **Failure never ends the run.** S-1 writes `FAILED.json` and a WARNING, and the pipeline continues. The standalone command exits 1 (S1:141-144).
- **K rules** (S1:42-44, S1:100-101, S1:118):
  - K is NA when N < `stereonets.min_points_per_set`.
  - K is censored at K_max = 1/sigma², with sigma from `joint_sets.kappa_precision_deg`, and flagged `censored_at_precision`. K_max is 13,131.2 at 0.5 deg.
  - A censored K carries a trailing `*` in the figure label.
- **No adopted joint-set model in 03.** The stereonets are still drawn, with no set rows, and a note is printed (S1:157-159, HTR:468-470).
- **Narrow console.** Δ and ° fall back to "d" and "deg" when the console cannot encode them, for example cp1252 through a pipe (S1:155-156).
- **Parsing anchor.** The S-1 run-summary line comes before "Run folder:" (S1:145).
- **Memory.** S-1 runs inside the pipeline process before 05, and on a wall it briefly holds the normals, the KD-tree and the cloud. Watch free memory on the first wall run, or run with `stereonets.enabled` false and use the standalone command afterwards (S1:180-185).

### S-2: joint sets fitted on edge-free facets (2026-11-12)

- **The key.** `joint_sets.fit_on` takes {"all", "clean"}.
  - The code default is "all" (`config.blocks[joint_sets].keys[fit_on].default` = "all"; S2:24).
  - "clean" is described as "the recommended workflow" (CR:16), and the shipped DE:10 sets it.
  - **A UI must write `"fit_on": "clean"` explicitly.** An absent key means "all".
- "clean" is refused under any of the six R-1 legacy modes, inside the loader's one collected SystemExit (S2:24-25, HTR:496).
- **What 03 does under "clean"** (S2:3-7, HTR:480-486):
  1. computes the point edge classes with 04's own code;
  2. rebuilds each facet from its CLEAN points (edge_class -1);
  3. fits the joint-set methods on those clean facets;
  4. shows the edge-free stereonets and the method plots before the review.
- **The operator decides at the existing 03 review:** method and K (S2:9, HTR:488-490). "The review and the confirmation are unchanged. Under --yes, `joint_sets.adopt` behaves as today." (S2:52-53).
- **Evidence on disk before the review:**
  - `03_facets/joint_sets/edge_free/`: four stereonets, `fit_edge_class.npz`, `manifest.json`, `clean_facets.csv`;
  - one folder per method, built from the clean table (S2:46-51, EI.md:428-438).
  - The console block's anchor is `edge-free fit (joint_sets.fit_on clean):` (EI.md:444, `decision_points[joint_set_review].printed_before`).
- **Left-out facets.**
  - A facet is left out of the fit when it has fewer CLEAN points than `stereonets.min_clean_points_per_facet`. Null means `facets.rg_min_facet_points`, and the minimum is 3 (S2:34-35, HTR:492-493).
  - After the adoption, a left-out facet gets its set from the adopted model's own rule. Every facet is listed in `edge_free/fit_population.csv` (S2:41-45).
- **Set ids are final.** The ids shown at the review are final, with no re-canonicalisation afterwards (S2:76). A UI may label sets with those ids.
- **04 fails closed,** before writing any file, if its edge classes differ from 03's `fit_edge_class.npz`. The check is triggered by 03's record, not by this invocation's config (S2:54-55, S2:93-94).
- **Zero facets in the fit** stops 03 right after the clean rebuild with SystemExit: "Nothing was written except outward_orientation.json." (S2:101-102).
- `config_used.json` records `joint_sets.fit_on` in every run, "all" included (S2:60-62).
- Before/after: fit_on "all" was compared on multi_facet and blocks_with_edges, fit_on "clean" only on blocks_with_edges (S2:144-149). No wall run with "clean" is recorded.

### F-1: heartbeat, progress.json, all_sets_are_joints, tables (2026-11-16)

- F-1 has three parts, and none of them changes a number (F1:3-10).
- **Heartbeat lines** (F1:34-37, F1:120-122; formats at EI.md:890-892):
  - at most one `[progress]` line per `progress.heartbeat_s` (default 10 s), on stderr;
  - one `<stage> started` / `done in mm:ss` pair per stage;
  - every joint-set K is announced.
- **progress.json:**
  - schema "progress-1" with keys run_id, pid, state, stage, task, method, K, k_index, k_total, done, total, fraction, detail, elapsed_s, updated (F1:39-40);
  - states: running, stage_done, finished, failed (EI.md:861, HTR:507-508);
  - written atomically: a tmp file, then `os.replace` (F1:41-42);
  - main() writes `failed` and re-raises the original exception (F1:43);
  - read by no `_DONE.json`, fingerprint, manifest, card, resume signature or contract (F1:44). In HTR's words, "a status file only" (HTR:508).
- **Config block `progress`:** `heartbeat_s` (>= 0), `console` ("auto" | "always" | "never"), `file` (bool). Defaults are 10.0, "auto" and true (F1:45-46, HTR:503-505, `config.blocks[progress].keys[*].default`).
- **A UI reading a pipe sees no heartbeat lines by default.** `console` "auto" tests `isatty` on stderr at each print (F1:99-100; progress.py:181-187). A UI must read progress.json or set `"console": "always"` (EI.md:923, HTR:504).
- **Edge cases:**
  - `heartbeat_s` 0 prints no line at all, but progress.json keeps its boundary writes (F1:101-102).
  - Adaptive restart loops have `total` null; the console says "of max N" (F1:103-104).
  - progress.json has no awaiting-input state (EI.md:921).
  - Reused stages emit nothing (EI.md:922).
  - A config refusal leaves no progress.json (EI.md:931).
- **`kinematics.all_sets_are_joints`** is an operator decision (HTR:510-511).
  - Bool, default false. It is refused together with a non-empty `kinematics.face_surface_families` or with `kinematics.legacy_mode` (F1:57-59). DE:23 ships false.
  - Under the rule, every undecided candidate gets the role j: no input() is called and the --yes stop is skipped (F1:67-69).
  - `stereonet.exclude_sets` still excludes (F1:106-107, HTR:512).
- **Records under the rule:** the role question is recorded as not asked, with reason "all_sets_are_joints", and an `all_sets_are_joints` record carries the declared assumption (F1:71-76, F1:108-110).
- **Part C tables:** `wedge_by_class_and_pair.csv`, `planar_toppling_by_set.csv`, `kinematic_tables.json` and console block 4.6c (F1:80-89). How to read them: convex = blocks in place, concave = blocks gone, uncertain / no class = in neither reading (HTR:517-520; kinematic_tables.py:151, 153, 158).
- **Panel titles:** default-mode panels A and B read "A  Convex edges (n=…)" / "B  Concave edges (n=…)" (F1:91-92; s4_stereonet.py:127).
- `config_used.json` leaves out the progress block at its defaults, and leaves out `all_sets_are_joints` when it is false (F1:96-98).

### F-2: probability of kinematic instability per joint set (2026-11-17)

- Planar sliding and flexural toppling are assessed per joint set, as the share of the set's orientation distribution that lies in the critical zone (F2:3-5).
- **Wording.** It is the probability of kinematic instability, from orientation only. It is not a probability of failure: no strength beyond the one friction angle, no water, no persistence (F2:7-8).
- **Outputs** in `05_stereonet`: `set_probability.csv` (27 columns), `.json` and `.png` (+ `.pdf`), and console block 4.6d (F2:73-88). Nothing is added to any existing file (F2:89).
- **Config keys:**
  - `kinematics.set_probability`, default true;
  - `set_probability_min_facets`, default 10, minimum 3;
  - `set_probability_n_theta`, default 400;
  - `set_probability_n_azimuth`, default 360.

  Sources: F2:93-96, `config.blocks[kinematics].keys[set_probability].default`. Nothing runs under legacy mode (F2:10).
- **The role decisions at 05 decide which sets get a number** (F2:53-55):
  - role j and not excluded: computed;
  - role f: NA with reason `face_surface_role`;
  - role u: NA with reason `role_unresolved`;
  - excluded: NA with reason `excluded_set`.
- **Undefined face.** When the face is not "ok" by 05's face-side rule, every probability in that scope is NA, with reason `face_side_ambiguous` or `face_overhang_undefined`, never a number (F2:51-52).
- **Insufficient support.** Fewer than `set_probability_min_facets` clean facets, or n_eff < 6, gives `insufficient_support`. The Fisher columns are then empty; the empirical columns and `zone_fraction_uniform` remain (F2:41-42, F2:112-114, HTR:536-537).
- **Columns.** The Fisher columns are `p_fisher_area` / `p_fisher_count`, the facet columns are `p_empirical_area` / `p_empirical_count`, and `zone_fraction_uniform` is the baseline (HTR:529-531).
- **Scopes.** One global scope plus one per sector; the Fisher fit always uses the whole wall (F2:49-52, HTR:532-533).
- **Data.** The edge-free facets come from `clean_facet_poles`, called in 05 on the resolved cloud, 03's labels and normals, and 04's edge_class (F2:28-30). This does not depend on `fit_on`.
- `config_used.json` leaves out the four keys at their defaults (F2:98-100, F2:104).

### F-3: direct toppling on edges (2026-11-18)

- Direct (block) toppling is screened on 04's chains as a separate 05 screen (F3:9-12). The source is Hudson & Harrison (1997), as documented in Dips (F3:16-19).
- **Zones 1, 2 and 3** are defined at F3:35-38 and HTR:550-552. **Base-plane classes** are `release`, `release_oblique`, `release_sliding`, `release_into_slope` (recorded, not counted) and `none` (F3:39-42, HTR:553-557).
- **Verdicts:** `direct_toppling_feasible`, `oblique_toppling_feasible`, `direct_toppling_observed_base` (F3:55-57).
- **Not assessed:** slenderness, persistence behind the face, strength beyond phi. The decision's sentence is "Kinematic susceptibility, not stability." (F3:58-59; direct_toppling.py:38).
- **Keys:**
  - `kinematics.direct_toppling`, default true (F3:85, `config.blocks[kinematics].keys[direct_toppling].default`);
  - `kinematics.direct_toppling_lateral_deg`, default null, meaning it inherits `stereonet.planar_dipdir_window_deg` (F3:85, `...keys[direct_toppling_lateral_deg].default`).
  - The effective L must lie in (0, 90). An explicit value outside is refused in every mode; an inherited window >= 90 is refused when the screen is on and the run is not legacy (F3:43-46, HTR:558-559).
  - **Consequence for a UI:** an edit of the planar window to 90 or more breaks a default config at load.
- **Outputs:** `direct_toppling_chains.csv`, `direct_toppling_by_class_and_pair.csv`, `direct_toppling.json`, `direct_toppling.png`, the clouds `edges_direct_toppling_convex` / `_concave`, and console block 4.6e (F3:122-130). The exports use the primary population with `direct_toppling_feasible == 1` (F3:97; R4 at F3:78).
- **The three R3 statements change** with the switch: `direct_toppling_implemented` true or false, and the toppling-name clause (F3:105-111).
- The heartbeat task is "direct toppling", with unit chains (F3:131). Legacy mode runs nothing (F3:132).
- How to read the results: convex = blocks in place, concave = blocks gone (HTR:560; direct_toppling.py:591-592).

### UI-1: the generated engine interface, and how a UI drives the pipeline (2026-11-19)

- **Generated files.** `docs/engine_interface.json` and `docs/ENGINE_INTERFACE.md` are written by `tools/interface.py` only (UI1:9-13), with the note "never edit it by hand" (EI.md:3).
  - Regenerate with `python -m geohazard_pipeline.tools.interface --json docs/engine_interface.json --markdown docs/ENGINE_INTERFACE.md` (UI1:20-22, HTR:87).
  - UI-1 changed no pipeline module, config, default or output. The tool imports only `config` and `progress` (UI1:17-18, UI1:48-49).
- **Gate compatibility on the schema, not on the commit.**
  - The `commit` field is HEAD at generation time. The committed documents carry f869600, the parent of the UI-1 commit, because a file cannot hold its own commit's hash (UI1:54-56).
  - `EI.json` `commit` = f8696002…, while the repo HEAD is d338a77.
  - So gate on the top-level `schema` = "engine-interface-1" (also `versions.interface_schema`), on `versions.contracts` and on `versions.record_schemas`, never on `commit` equality.
  - No file states this rule in these words: it is derived from UI1-5.
- **Line endings.** The documents are stored with LF (UI1:57-58).
- **Prompts.** There are 23 prompt sites (EI.md:383). Each `prompts[*]` entry has `anchor`, `template`, `answers`, `enter`, `suppress` and `yes`.
  - input() writes the question to stdout with no trailing newline. Detect a prompt from the unterminated last line, not by reading whole lines (EI.md:949, `environment.notes[1]`).
- **Decision anchors** (text printed before a decision prompt):
  - `decision_points[joint_set_review].printed_before` (EI.md:442-452);
  - `decision_points[role_question].printed_before` (EI.md:504-509);
  - the files on disk at each prompt: `decision_points[*].evidence_before` (EI.md:415-438, EI.md:487-500).
- **Buffering and stdin.** Start the pipeline with `python -u` or `PYTHONUNBUFFERED=1` (EI.md:948, `environment.notes[0]`). With stdin closed, the first question raises EOFError: exit 1 and progress.json `failed` (EI.md:950).
- **Encoding.**
  - The config file is opened with the locale encoding: write ASCII JSON with `ensure_ascii=True` (EI.md:375, EI.md:953; config.py:845 confirms `open(path)` with no encoding argument).
  - The pipeline sets no stream encoding: set `PYTHONIOENCODING` or `-X utf8` (EI.md:954).
- **Config files.** Write a sparse file holding only the keys the operator set. `config_used.json` is not a reusable `--config`: it holds every recorded key, and `assume_yes` (EI.md:373).
- **--yes behaviour:**
  - It sets `assume_yes` after the config is loaded. No question is asked, and the run stops at four decision points: unresolved north at 02, a null `orientation.reference` with computed normals at 03, unresolved joint sets without `joint_sets.adopt` at 03, and undecided face-parallel candidates at 05 (EI.md:797).
  - A config file with `"assume_yes": true` cannot be set back to false from the command line (EI.md:798).
  - `config_used.json` records the effective value (EI.md:799).
  - With `stereonet.exclude_sets [-1]`, as in the shipped DE:17, the 05 candidates stay `role_unresolved` under --yes, without a stop (EI.md:527; s4_stereonet.py:1131-1132, 1170). With `[]`, 05 stops (EI.md:526).
- **Exit codes and the run folder.**
  - Exit 0 = every requested stage done, 1 = refusal or crash, 2 = usage error. On exit 1, a crash is told from a refusal by "Traceback (most recent call last):" on stderr (EI.md:844-847).
  - "Run folder: <path>" is printed only when the run succeeds. During a run, find the folder through progress.json `run_id` (EI.md:792).
- **What the code cannot give** (reported by UI-1, not guessed): library error texts, the files left after a mid-stage failure, the labeled-cloud columns that depend on the input, the 04 header variants that depend on the data, stage-time refusals, which unit introduced each key, and the activated-environment rule (UI1:96-105).

### HOW_TO_RUN: commands and environment

- **The launcher.** There is one, `run_pipeline.py`: edit its SETTINGS block and press F5. It builds argv, calls `main.main(args)` in the same process, and sets no config key (HTR:43-46, settings table HTR:48-58). At d338a77, `BATCH = False` becomes `--yes` when set true (`git show d338a77:run_pipeline.py` lines 72 and 126). Editing it edits a tracked file (HTR:295).
- **The command line.** `python -m geohazard_pipeline.main INPUT [options]`, from the repo root, always with `-m` (HTR:91-93). The arguments are listed at HTR:95-104, and `--yes` "still stops where a decision is required" (HTR:104). The stages are listed at HTR:106.
- **Activation.**
  - The documented lines for a fresh Anaconda Prompt are `conda activate base`, then `cd /d <repo>`, then the `python -m` command (HTR:115-121).
  - The suites ran in Anaconda **base**, `C:\ProgramData\anaconda3`: Python 3.13.9, numpy 2.3.5, scipy 1.16.3, laspy installed (HTR:108-110). The Spyder setup also uses the base interpreter (HTR:279-282).
  - The studio's env differs: `rockslope`, Python 3.11 (LC environment.yml:8, 12; LC CLAUDE.md:54). The pipeline needs Python 3.10 or later (`environment.python.min`). No pipeline doc records a run or a test pass in rockslope; the only mention is an observed idle "rockslope adapter.py" process in tests/data/f_1/SESSION_STATUS.md:77, which gives no result. Whether the pipeline passes in rockslope: not determinable from the files.
- **LAZ backend and psutil.** HTR mentions neither; it says only "laspy installed" (HTR:110).
  - Reading .laz needs the lazrs or laszip backend, and the pipeline never checks for one (EI.md:951).
  - psutil is optional; without it the memory record says "unavailable" (EI.md:944).
  - rockslope has `laspy[lazrs]` and `psutil` (LC environment.yml:30, 21). Whether base has lazrs: not determinable from the files.
- **Input reader.** The reader is chosen by the file extension. An ASCII file named `.las` stops with laspy's "Invalid file signature" (HTR:28-34).
- **`orientation.reference`** must be set before the first run; null stops 03 when the pipeline computes the normals; with supplied normals under `facets.input_normal_orientation: preserve` the signs are kept as unverified and 05 stops instead (HTR:112-113, CR:13, EI.md:817). How to choose it, an operator decision: HTR:199-212.
- **The config file.**
  - The loader is strict: an unknown key stops the run, `"_comment"` included (HTR:140-142).
  - Start from `configs/default_example.json` (HTR:144).
  - Only two levels, section.key (HTR:216-217).
  - Every run writes `config_used.json` (HTR:148).
- **MODE "continue" is unsafe after changing a 03, 04 or 05 setting:** those stages are reused without a check of their settings (HTR:66-67, EI.md:783).
- **Questions and stops.** The questions in order, with first-run answers: HTR:299-315. Every answer is recorded in `manifest.json` (HTR:355). The possible stops: HTR:328-353.
- **The first files to open:** HTR:427-435.
- **Old copies.** The script copies under `E:\Mohammad\DataProcessing` run old code (HTR:69-74).
- **Status of the document.** "this tag is an audited baseline, not a publication setup" (HTR:443-444). HTR's title still names 7775c32 / audit-closed (HTR:1), although the document carries sections up to F-3 (HTR:446-560).

### Memory and runtime for big clouds

- **Measured on walls:** the audited stage 05 exceeded 40.2 GB on the full AL wall (9.6 M points). Stage 04 needed 26.6 GB on REF (11.7 M points). The machine's commit limit "now reads 28.2 GB" (HTR:438-439).
- **A 1.1 M-point cloud** "should need a few GB": an estimate, not a measurement (HTR:440-441).
- **If memory runs short:** run with `--to 04_edges`, then resume to 06 (HTR:442, commands at HTR:124-131).
- **Time:**
  - J-1's default `bootstrap_stability` was estimated at 11-20 h on a REF-size wall. It is now off by default (HTR:403-406).
  - The GMM search on REF was estimated at 1-4 h, not measured (HTR:413-416).
- **S-1:** on multi_facet, 283.5 MB against 287.1 MB at the start of 06. On a wall it holds the normals, the KD-tree and the cloud (S1:180-185).
- **Not measured on walls:** F-1 states "walls are not run" (F1:112). S-2, F-2 and F-3 were checked on fixtures only (S2:144-149, F2:169-171, F3:146-149).
  - Under `fit_on` "clean", 03 runs 04's edge-detection code (S2:28-30). The files give no 03 memory figure for that case; the nearest documented reference is 04's 26.6 GB on REF. This is an inference.
  - F-2 adds `clean_facet_poles` on the resolved cloud in 05 (F2:28-30), the stage that exceeded 40.2 GB on the AL wall (a lower bound, not a measured peak; HTR:438). Its memory effect on a wall is not determinable from the files.
- **The studio target** is 16 GB RAM and clouds up to about 200 M points (LC CLAUDE.md:54-55). The files document no run above 11.7 M points.

### Statements a UI must not contradict

1. "probability of kinematic instability (orientation only); not a probability of failure" (F2:79-80; set_probability.py:27).
2. "It is not a probability of failure: no strength beyond the one friction angle, no water, no persistence." (F2:7-8).
3. "Kinematic susceptibility, not stability." (F3:58-59; the code constant at direct_toppling.py:38 is the lower-case "kinematic susceptibility, not stability").
4. "declared assumption: every exposed facet is treated as a discontinuity surface; conservative for the wedge and toppling screens" (F1:75-76; s4_stereonet.py:122-123).
5. "Read convex as blocks in place (the forward-hazard reading), concave as blocks gone (the back-analysis reading), and uncertain / no class as reported, in neither reading." (HTR:518-520; console labels at kinematic_tables.py:151, 153, 158).
6. "A  Convex edges (n=…)" / "B  Concave edges (n=…)" (F1:91-92, F1:115).
7. "direct toppling: separate screen (direct_toppling.json, console 4.6e); block shape not assessed" / "direct toppling not run (kinematics.direct_toppling false)" (F3:108; kinematics.py:26-27).
8. "There is no point-based confidence cone: the points are spatially dependent, so such a cone would be falsely tiny." (S1:41).
9. "equal-area, lower hemisphere" (S1:59; edge_free_stereonets.py:59).
10. "EDGE includes N points with convexity not available (edge_class -2)" (S1:75).
11. "The ids the operator was shown are final; there is no re-canonicalisation after prediction." (S2:76).
12. "`joint_set_status` is the algorithm's verdict … Adoption never changes it." (HTR:360-361).
13. progress.json: "It is a status file only." (HTR:508).

### Ratified decisions that constrain the UI

1. **C-1 ruling, 2026-11-12:** edge_class -2 counts as EDGE, and no class is excluded (S1:17, S1:67-74).
2. **S-1 C-3:** S-1 runs only after a 04 computed in the same invocation. The run never exits silently without figures (S1:82-84).
3. **S-1 C-18:** a failure writes `FAILED.json` and the pipeline continues (S1:141-144).
4. **S-2 order:** `fit_on` takes {"all", "clean"} with default "all". "clean" is refused under legacy modes, and the shipped example sets "clean" (S2:24-26).
5. **S-2:** the operator chooses from the edge-free result at the unchanged review and confirmation. Under --yes, `joint_sets.adopt` behaves as before (S2:9, S2:52-53).
6. **S-2:** 04's edge-class consistency check fails closed (S2:54-55).
7. **F-1 Part A:** `[progress]` lines go to stderr only. progress.json uses schema progress-1 and is outside every record (F1:33-44).
8. **F-1 Part B:** `all_sets_are_joints` defaults to false. It is refused with `face_surface_families` or `legacy_mode`, and under it no input() and no --yes stop happen (F1:57-69).
9. **F-1 Part C:** the tables, block 4.6c and the neutral panel titles (F1:78-92).
10. **Save rule:** `config_used.json` leaves out the F-1, F-2 and F-3 keys at their defaults (F1:96-98, F2:104, F3:85).
11. **F-2,** ratified by the owner and his supervisor (F2:14): only role-j sets get a number, and an undefined face gives NA, never a number (F2:51-55).
12. **F-3 rulings R1-R4** (F3:72-80), including R2: an effective L outside (0, 90) is refused at config load.
13. **F-3 R3:** the `direct_toppling_implemented` and toppling-name statements (F3:103-111).
14. **UI-1:** the interface documents are generated by the tool only, no stage logic changed, and the `commit` field is HEAD at generation time (UI1:9-22, UI1:54-56).

### Pipeline findings from this digest

- **No disagreement found between the JSON/docs and the code** in these spot checks:
  - progress.py:181-187 against F1:99-100 and EI.md:923;
  - config.py:845 against EI.md:375;
  - s4_stereonet.py:1131-1180 against EI.md:526-527 and F1:67-69;
  - the wording constants (set_probability.py:27, direct_toppling.py:38, kinematics.py:26-27, s4_stereonet.py:122-127) against the decisions.
- **Clarification of EI.md:797.** "Undecided face-parallel candidate sets" does not include `exclude_sets [-1]`: the [-1] test comes first (s4_stereonet.py:1131), so the --yes stop at s4_stereonet.py:1170 is never reached; the candidates stay in the code's `undecided` list, the recorded exclusion source stays "none" ("configured" is set only for entry lists, s4_stereonet.py:1169), and an interactive run still asks the role question (s4_stereonet.py:1224). So `--yes` plus DE gives `role_unresolved` candidates with no stop. They stay outside every primary test (s4_stereonet.py:1178-1179), and F-2 gives them NA (F2:53-54). A UI should surface this before launching a `--yes` run.
- **Recommended value differs from the code default.** `fit_on` is "all" in code (`config.blocks[joint_sets].keys[fit_on].default`) but "clean" is recommended (CR:16, DE:10).
- **Environment gap.** HTR documents only Anaconda base and Python 3.13.9 (HTR:108-110), and says nothing about a LAZ backend or psutil. That information exists only in EI.md:944-951.
