# geohazard gap analysis, delta `d338a77` → `53e43ff` (STEP 1b, read-only)

This adds to `docs/specs/geohazard-gap-analysis-d338a77.md` (STEP 1), which is left as it is. It records only what
differs: the engine moved to `53e43ff` (F-5a, `kinematics.overhang_tolerance_deg`), and lithocloud gained session S1.
Nothing in either repo was changed to write it. Every run below went into a scratch folder outside both repos, from an
activated `rockslope` prompt, with `PYTHONDONTWRITEBYTECODE=1`; the folder is deleted at the end.

## 0. Baselines and method

| item | value | how verified |
|---|---|---|
| lithocloud | `main` = `203cdcf` (geohazard plug 1.3.2; S1 = nine commits `2b72893` … `203cdcf`); working tree: only the untracked STEP 1 analysis | `git rev-parse`, `git status --short` |
| ../geohazard-pipeline | `HEAD` = `53e43ff` (F-5a), parent `d338a77` (UI-1) | `git rev-parse HEAD`, `git log --oneline -3` |
| pipeline working tree | local edits in `run_pipeline.py`, `tests/data/f_5a/SESSION_STATUS.md` and untracked files (not mine); `git diff --stat HEAD -- geohazard_pipeline docs configs tests/*.py` is empty, so every run executed the committed `53e43ff` package and every citation is committed text | `git status --short`, `git diff --stat` |
| interface JSON | `docs/engine_interface.json`, `"schema": "engine-interface-1"`, 395,622 bytes (393,729 at `d338a77`); **196 keys** (13 blocks + 2 top-level; kinematics 23), **36 cross-field rules**, 29 stage rules, 6 retired keys, 23 prompts, 2 decision points, 144 output entries in 11 folders | counted from the committed file |
| regenerated vs committed | `python -m geohazard_pipeline.tools.interface --json <scratch> --markdown <scratch>`: the regenerated files differ from the committed ones **only in the two commit fields** (`commit`, `versions.commit`: committed `d338a776612b330c3c0bd05be73a2f757182f0ee` = the parent, regenerated `53e43ffd4c611707c8a05aeb030067edfa98005f`); two lines of the JSON and two of `ENGINE_INTERFACE.md` (its lines 3 and 965) | byte comparison |
| environment | conda env `rockslope` (Python 3.11), as in STEP 1 | - |

Conventions, as in STEP 1. A JSON path such as `config.blocks[kinematics].keys[3]` names the 4th entry of that block's
`keys` list in the committed JSON at `53e43ff`. Pipeline `file:line` is the committed text at `53e43ff`
(`git show 53e43ff:<file>`). lithocloud `file:line` is `203cdcf`. "Measured" means a run of this session; everything
else is read. "Pipeline finding" marks a place where the JSON, a document and the code disagree; those are reported, not
fixed.

## A. What changed in the interface

### A.1 Every difference between the committed JSON at `d338a77` and at `53e43ff`

Structural comparison of `git show d338a77:docs/engine_interface.json` with the committed file (list items matched by
`path` / `id`). **Five differences, no more:**

| # | JSON path | change |
|---|---|---|
| 1 | `commit` | `f8696002…` → `d338a776…` (the file always names its parent) |
| 2 | `versions.commit` | the same change |
| 3 | `config.blocks[kinematics].keys[2].meaning` (`kinematics.face_side_margin_deg`) | old: "A face whose directed dip is within this of 90 deg is face_side_ambiguous, one steeper than 90 + this an overhang; its tests are undefined." new: "A face whose directed dip is within this of 90 deg is face_side_ambiguous, one steeper than 90 + this an overhang (face_overhang_undefined); its tests are undefined. No effect when kinematics.overhang_tolerance_deg > 0 (statuses ok / overhang_as_vertical / face_overhang_undefined)." |
| 4 | `config.blocks[kinematics].keys[3]` | **added**, the new key (full entry below) |
| 5 | `config.cross_field_rules[34]` | **added**, rule X35 (full entry below) |

The new key, complete:

```json
{"path": "kinematics.overhang_tolerance_deg", "block": "kinematics", "key": "overhang_tolerance_deg",
 "check": "float", "type": "float", "nullable": false, "default": 0.0, "choices": null, "choice_with": null,
 "range": {"lo": 0.0, "lo_closed": true, "hi": 20.0, "hi_closed": true, "integer": false, "applies_to": "value"},
 "elements": null, "examples": null, "rule_source": "from_json", "unit": "deg",
 "meaning": "T > 0: a face whose directed dip lies in (90, 90 + T] is overhang_as_vertical and is tested as a vertical face (dip 90.0, its own dip direction; planar identical to the true face below a 90 deg window, wedge and flexural toppling a lower bound, direct toppling with psi_f = 90 (the same zones), free fall and forward rotation not assessed); beyond 90 + T it is face_overhang_undefined; the margin has no effect. 0 = the earlier rule.",
 "introduced": "F-5a", "applies": {"mode": "default", "switch": "kinematics.legacy_mode"},
 "recorded_at_default": false, "presence_sensitive": null}
```

The 36th cross-field rule, complete:

```json
{"id": "X35", "rule": "kinematics.overhang_tolerance_deg above 0 is refused under kinematics.legacy_mode (F-5a).",
 "keys": ["kinematics.overhang_tolerance_deg", "kinematics.legacy_mode"], "kind": "refusal",
 "message": "> 0 is refused under kinematics.legacy_mode (the legacy 05 folds an overhanging face; F-5a)",
 "effect": null,
 "probe": {"kinematics": {"overhang_tolerance_deg": 5.0, "legacy_mode": true, "allow_legacy_kinematics": true}},
 "more_probes": []}
```

In the code: default 0.0 at config.py:633; the range and X35 at config.py:1260-1265; `config_used.json` leaves the key
out when it is numerically 0 (config.py:833-836), which is what `recorded_at_default: false` says.

**No difference** anywhere else: `config.stage_rules` (29), `config.retired_keys` (6), `config.top_level`, `prompts` (23,
every template and condition), `decision_points` (2), `outputs` (rules, 144 entries, every column list), `cli`,
`progress`, `environment`, `versions.contracts` (kinematics stays 2) and `versions.record_schemas`.

Index shifts that follow (they matter for every citation of STEP 1):

- `config.blocks[kinematics].keys[n]` for n ≥ 3 is now `keys[n + 1]` (19 keys; for example `friction_deg` 4 → 5,
  `local_face_fallback` 10 → 11, `all_sets_are_joints` 15 → 16).
- `config.cross_field_rules[34]` is now X35; the rule that was there (`A1`) is at `[35]`.
- `ENGINE_INTERFACE.md`: the new key row is line 197 and X35 is line 315, so lines 197-313 of the `d338a77` file are one
  lower-numbered than now and lines from 314 on two. Its lines 9 and 190 changed their counts ("196 keys … 36
  cross-field rules", "kinematics (23 keys)").
- `engine_interface.json`: 31 lines inserted after line 4509 and 19 after line 6994 of the `d338a77` file.

### A.2 "No new file, no new column": confirmed, with one precision

- JSON: no difference under `outputs` (A.1).
- Decision note: "No new column and no new file. KINEMATICS_CONTRACT_VERSION stays 2."
  (docs/DECISION_F5A_2026-11-19.md:39).
- Measured (section E runs, the same cloud and mode at T = 0 and T = 5): the 75° wall writes 142 files either way and
  the 93° wall 138, with no file only on one side; every CSV header is equal (31 and 30 CSV files). On the 75° wall,
  where no face is past vertical, every CSV is byte-identical between T = 0 and T = 5.

The precision: **JSON records gain keys when T > 0** (records, not table columns). Measured on the 75° wall, keys present
only at T = 5:

| record | keys that appear at T > 0 |
|---|---|
| `config_used.json` | `kinematics.overhang_tolerance_deg` |
| `05_stereonet/face_orientation.json` | `overhang_tolerance_deg`, `overhang_rule`, `adopted_face.test_dip_deg`, `outward_face.test_dip_deg` |
| `05_stereonet/kinematic_summary.json` and `05_stereonet/_DONE.json` `stats` | `overhang_tolerance_deg`, `thresholds["kinematics.overhang_tolerance_deg"]`, `face_status_counts.<test>.overhang_as_vertical`, `adopted_face.test_dip_deg`, and the same inside `kinematics_record`; in the `_DONE.json` stats (and `resolved_run.json`) `resolved_scales.face_side_margin.inputs` also gains the key |
| `05_stereonet/kinematics_record.json` | `overhang_tolerance_deg`, `overhang_rule`, `thresholds[…]`, the four `face_status_counts` entries |
| `05_stereonet/set_probability.json` | `scopes[].test_face_dip` |
| `05_stereonet/direct_toppling.json` | `base_planes_by_scope[].test_face_dip` |
| `06_hazard/_DONE.json` `stats.kinematics_upstream` | `overhang_tolerance_deg`, `overhang_rule` |
| `manifest.json`, `resolved_run.json` | the `face_orientation` decision gains `overhang_tolerance_deg`, `overhang_rule` and the two `test_dip_deg` |
| `06_hazard/LAYER_GUIDE.txt` | 159 → 163 lines: the status list names the T statuses and one F-5a paragraph follows |

A reader must therefore treat an absent `overhang_tolerance_deg` as 0 (that is the engine's own rule for 06,
s5_hazard.py:1450-1466).

### A.3 Where the status `overhang_as_vertical` appears

The token is `sectors.STAND_IN_STATUS` (sectors.py:50); the statuses of a T > 0 run are `sectors.FACE_SIDE_STATUSES_T`
(sectors.py:52); the rule is in one place, `sectors.face_from_normal` (sectors.py:79-110). Measured on the 93° wall at
T = 5 (every face there is the stand-in), by scanning the run folder and the console for the token.

**CSV columns whose value is the token** (all existed at `d338a77`):

| file | column(s) | rows with the token in that run |
|---|---|---|
| `05_stereonet/sectors.csv` | `face_side_status` | 1 of 1 |
| `05_stereonet/lineations.csv` (and its subsets `edges_wedge_feasible.csv`, `hinge_candidates.csv`: the same columns, `outputs.folders[05_stereonet].files[3..5]`) | `local_face_status`, `wedge_face_status` | 23 of 23 |
| `05_stereonet/wedge_chains.csv` | `local_face_status` | 23 of 23 |
| `05_stereonet/facet_kinematics.csv` | `face_side_status` | 24 of 24 |
| `05_stereonet/set_probability.csv` | `face_status` | 16 of 16 |
| `05_stereonet/direct_toppling_chains.csv` | `face_status` | 23 of 23 |
| `06_hazard/grid_cells_face.csv`, `grid_cells_plan.csv` | `local_face_status` (06's own descriptive cell face) | 48 of 48, 19 of 19 |

**JSON records:**

- as a value of a status field: `face_orientation.json` `adopted_face.face_side_status`, `outward_face.face_side_status`;
  `kinematic_summary.json` and the 05 `_DONE.json` stats (`adopted_face`, `exclusion.target_face`, `toppling_sets[]`,
  `planar_facets.global_face_side_status`, `toppling_facets.global_face_side_status`,
  `resolved_scales.face_side_margin.inputs.adopted_face_status`); `kinematics_record.json` (`face.adopted`,
  `exclusion.target_face`); `set_probability.json` (`scopes[].face_status`, `rows[].face_status`);
  `direct_toppling.json` (`chains[].face_status`, `base_planes_by_scope[].face_status`); the `face_orientation`
  decision in `manifest.json` and `resolved_run.json`;
- as a key: `face_status_counts.<wedge category | planar_facets | toppling_facets | toppling_sets>.overhang_as_vertical`
  (s4_stereonet.py:2805-2826);
- inside a sentence: `face_side_rule` / `overhang_rule` (the full rule, `sectors.face_side_rule`, sectors.py:66-76),
  `wedge_vertical_note` (kinematics.py:249-262), `resolved_scales.face_side_margin.formula`, definition 7 of
  `set_probability.json` (set_probability.py:91-96), the 06 `fixed_constants.FACE_FROM_NORMAL_RIGHT_ANGLE_DEG.role`.

**Text file:** `06_hazard/LAYER_GUIDE.txt` (s5_hazard.py:1426, 1439-1441).

**Console lines** (five kinds carry the token; at T = 0 the first three and the last carry the T = 0 status or count
instead, and the fourth is absent):

```
  [1] outward facet normals (RECOMMENDED): dip 93.0 / dipdir 199.1   (resultant R=0.94; n_z -0.0523; overhang_as_vertical, tested as 90)
  adopted: dip 93.0 / dipdir 199.1  [outward facet normals (auto-accepted)]  face_side_status overhang_as_vertical, tested as 90 (n_z -0.0523; overhang tolerance 5 deg)
     sector 0: s 0-25 m   face 93/199   R=0.94   overhang_as_vertical, tested as 90
     overhang_as_vertical (F-5a, overhang tolerance 5 deg): tested as a vertical face (dip 90.0, its own dip direction); planar sliding identical to the true face (lateral window 30 deg, below 90), wedge sliding and flexural toppling a lower bound, direct toppling at psi_f = 90; free fall and forward rotation of overhanging blocks are not assessed
  48 occupied cells (46 with a local face; 0 overhanging, 0 ambiguous, 48 overhang_as_vertical (05 tests such a face as 90))
```

(s4_stereonet.py:278-282 `_status_text`, :1444-1453 the explanatory line, s5_hazard.py:2329-2333 the 06 count line.)

**Not in the JSON.** The interface has no list of face-status values at either commit. The token is named only inside
the two key meanings of A.1; the columns above are listed by name only. A UI that must translate the status has to take
the vocabulary from `sectors.py:42, 50-52`, not from the JSON. (Interface gap, for the list sent to the pipeline project.)

### A.4 Intent (docs/DECISION_F5A_2026-11-19.md)

- **The rule** (:11-24). T = `kinematics.overhang_tolerance_deg`, 0 ≤ T ≤ 20, loader default 0. d = the directed face
  dip (0..180, never folded). T = 0: the earlier rule, "unchanged in every byte". T > 0: no ambiguous band, the margin
  has no effect; d ≤ 90 is `ok` (tested with the measured dip); 90 < d ≤ 90 + T is `overhang_as_vertical` (tested at dip
  90.0, the face's own dip direction); d > 90 + T is `face_overhang_undefined` (every test undefined, as before).
- **What the stand-in means** (:70-80): planar sliding identical to the true overhanging face while the lateral window
  is below 90° (default 30), a lower bound at 90° or more; wedge sliding and flexural toppling a LOWER BOUND ("It never
  adds a case"); direct toppling evaluated with psi_f = 90 (the same zones as at the measured dip); free fall and
  forward rotation of overhanging blocks not assessed. Measured miss shares at friction 34°: wedge 1.0 % at 90.5°,
  4.6 % at 92.3°, 9.5 % at 95° (:82-92).
- **Records** (:34-65): a face record keeps `dip_deg` (measured) and gains `test_dip_deg` at T > 0; `local_face_dip` /
  `face_dip` stay measured; `test_face_dip` is the dip the tests used.
- **Stage 06** takes T from 05's records, never from the config (:67-68).
- **Legacy**: T > 0 is refused under `kinematics.legacy_mode` (X35); `configs/legacy_reproduction.json` is unchanged
  (:264-265).
- **Figures** (F5A-4, :124-129): envelopes are drawn at the test dip, great circles and titles at the measured dip; the
  direct-toppling caption adds "(tested as 90)". Not checked on a figure in this session.

## B. Configs and presets

### B.1 `git diff d338a77 53e43ff -- configs/`: every changed line

Two added lines, nothing removed; `configs/legacy_reproduction.json` is unchanged.

`configs/default_example.json`, in `kinematics`, after `"all_sets_are_joints": false,`:

```diff
+    "overhang_tolerance_deg": 5.0,
```

`configs/README.md`, one table row after the `kinematics.all_sets_are_joints` row (one line in the file):

```diff
+| `kinematics.overhang_tolerance_deg` | `5.0` | F-5a: a face whose directed dip lies in (90, 95] (90 + this value) is `overhang_as_vertical` and is tested as a vertical face (dip 90.0, its own dip direction); beyond 95 it stays `face_overhang_undefined`; with a value above 0 `kinematics.face_side_margin_deg` has no effect (no ambiguous band). The vertical stand-in gives the same planar-sliding verdicts as the true overhanging face (lateral window below 90) and a lower bound for wedge sliding and flexural toppling; direct toppling is evaluated with psi_f = 90 (the same zones as at the measured dip); free fall and forward rotation of overhanging blocks are not assessed. 0 (the loader default) reproduces the earlier behaviour; a value above 0 is refused with `kinematics.legacy_mode`. |
```

### B.2 Effect on the two preset-equivalence tests

Both still fail, each at the same first assertion as before (section C). The test compares **every** key the example
file sets with what the preset sends (tests/test_geohazard_adapter.py:1581-1596), and stops at the first mismatch. The
complete list, computed with the test's own loop without stopping:

| preset vs example | at `d338a77` | at `53e43ff` |
|---|---|---|
| `audited` vs `default_example.json` | 5 keys | **6 keys** |
| `legacy_aug2026` vs `legacy_reproduction.json` | 1 key | 1 key |

| key | example | preset sends | engine default | same run? |
|---|---|---|---|---|
| `joint_sets.fit_on` | `"clean"` | nothing | `"all"` | **no** |
| `kinematics.all_sets_are_joints` | `false` | nothing | `false` | yes |
| `kinematics.overhang_tolerance_deg` (new) | `5.0` | nothing | `0.0` | **no** |
| `kinematics.set_probability` | `true` | nothing | `true` | yes |
| `kinematics.direct_toppling` | `true` | nothing | `true` | yes |
| `stereonets.enabled` (Audited) | `true` | nothing | `true` | yes |
| `stereonets.enabled` (Legacy) | `false` | nothing | `true` in the dataclass; the effective value under a legacy mode without the key is `false` (`outputs.rules[3]`) | yes |

So at `53e43ff` the Audited example differs from what the Audited preset runs in **two** keys that change the result
(`fit_on`, and now the overhang tolerance). For the test to pass as written, the preset must also send the four keys
that equal the engine default. This corrects STEP 1 section 2.6, which named only `fit_on` and `stereonets.enabled`
(section D).

### B.3 Mohammad's working set, through the strict loader

Built as in STEP 1 section 2.7: the plug's adapter (`build_config_overrides`) on the Audited preset values with a
reference point and the three method ticks. Friction 34 and minimum chain length 0.4 are the preset's own values and
the six categories its default. The adapter wrote none of `joint_sets.fit_on`, `kinematics.all_sets_are_joints`,
`kinematics.overhang_tolerance_deg` (no field); they were added by hand. Loader:
`geohazard_pipeline.config.PipelineConfig.from_json`.

- The adapter-built config alone: **accepted**.
- With `fit_on` clean, `all_sets_are_joints` true and `overhang_tolerance_deg` 5: **accepted**. Loaded values, verbatim:

  ```
  fit_on='clean' methods=('watson', 'spherical_kmeans', 'gmm') all_sets_are_joints=True categories=('joint-joint', 'joint-face', 'face-face', 'joint-unresolved', 'face-unresolved', 'unresolved-unresolved') friction=34.0 min_chain=0.4 overhang_tolerance_deg=5 downstream='watson' adopt=None
  ```

  (The integer 5 is kept as given; 5.0 is accepted too.)
- With 25 instead of 5: **refused**:

  ```
  kinematics.overhang_tolerance_deg: 25 must be a number in [0, 20] degrees (F-5a).
  (no value from this file was applied)
  ```

- With `kinematics.legacy_mode` and its waiver added: **refused**, now four lines in the one `SystemExit`:

  ```
  kinematics.all_sets_are_joints is a default-mode key: kinematics.legacy_mode keeps the published set exclusion and has no roles.
  joint_sets.fit_on: 'clean' is refused under a legacy mode (kinematics.legacy_mode): a legacy mode reproduces the published method; remove the legacy keys or use fit_on 'all'.
  stereonet.wedge_edge_categories: ['joint-unresolved', 'face-unresolved', 'unresolved-unresolved'] are default-mode (U6 M6b role) categories; kinematics.legacy_mode has only joint-joint, joint-face, face-face.
  kinematics.overhang_tolerance_deg: 5 > 0 is refused under kinematics.legacy_mode (the legacy 05 folds an overhanging face; F-5a).
  (no value from this file was applied)
  ```

The form can express four of the seven working-set items; it has no field for `fit_on`, `all_sets_are_joints` or the
overhang tolerance.

## C. The lithocloud suite against `53e43ff`

One run, `python -m pytest -p no:cacheprovider -o addopts= -q -rfE` from the repo root:

```
FAILED tests/test_geohazard_adapter.py::test_each_preset_builds_its_example_config_field_for_field[audited]
FAILED tests/test_geohazard_adapter.py::test_each_preset_builds_its_example_config_field_for_field[legacy_aug2026]
2 failed, 1125 passed in 188.44s (0:03:08)
```

The counts are those S1 measured. The two assertions, verbatim:
`AssertionError: ('joint_sets', 'fit_on', None, 'clean')` and `AssertionError: ('stereonets', 'enabled', None, False)`.
No other failure and no error.

## D. Which statements of the STEP 1 analysis change

Cause (i) = the engine at `53e43ff`; cause (ii) = session S1 in lithocloud (plug 1.3.2, amendment A5).

| STEP 1 section | cause | what changes |
|---|---|---|
| 0 Baselines | i, ii | pipeline `HEAD` = `53e43ff`; lithocloud `main` = `203cdcf`, plug 1.3.2; the JSON has 196 keys, 36 cross-field rules, 395,622 bytes, and names `d338a776…`. Pipeline `file:line` citations of STEP 1 are `d338a77` lines: F-5a changed config.py, direct_toppling.py, kinematics.py, s4_stereonet.py, s5_hazard.py, sectors.py and set_probability.py (392 insertions, 103 deletions with `tools/interface_data.py`), so line numbers in those files moved; the statements they support stand unless a row below says otherwise. lithocloud citations of STEP 1 are `7e5b4ca` lines; S1 changed 148 lines of `engines/geohazard/adapter.py` and 543 of `ui/engine_panel.py` (`git diff --stat 7e5b4ca 203cdcf`), so line numbers in those two files moved as well. |
| 1 Does the plug still work | ii | plug 1.3.1 → 1.3.2; suite 1125 passed, 2 failed (was 978 / 2; S1 added tests); the same two failures. The smoke run was not repeated. |
| 2.1 Summary | i | 195 → 196 keys; kinematics 22 → 23; `applies.mode` default 46 → 47; `introduced` gains "F-5a 1"; keys with no form field 95 → 96 (default 16 → 17); new keys since `dd806ff` 20 → 21. |
| 2.2 Defaults and bounds | i | citation only: `kinematics.friction_deg` is now `config.blocks[kinematics].keys[5]`. |
| 2.3 Key table | i | one new row: `kinematics.overhang_tolerance_deg` \| config.blocks[kinematics].keys[3] \| float; 0.0; [0.0, 20.0]; deg \| default \| F-5a \| no \| - \| - \| Frequently used (placement: F, N1). The 19 kinematics rows after `face_side_margin_deg` cite an index one too low. The `face_side_margin_deg` row keeps its index; its meaning gained "No effect when kinematics.overhang_tolerance_deg > 0". |
| 2.4 Cross-field rules | i | 35 → 36. New row: X35 (`overhang_tolerance_deg` > 0 under `kinematics.legacy_mode`) \| kinematics \| n/a today (no field) \| yes: the field is shown under the Audited preset only, and the adapter never writes it under Legacy. `config.cross_field_rules[34]` is X35; A1 moved to `[35]`. |
| 2.4 Stage rules, the reference | ii | "S2 (reference null stops 03): mirrored by `EMPTY_REFERENCE_MESSAGE`" is now a rule that follows the engine: S2 (`config.stage_rules[1]`) and S7g (`config.stage_rules[19]`). A filled reference is written as before. Empty, with normals whose signs the engine decides, or under the Legacy preset: refused before launch (S2). Empty, with the cloud's own normals kept ("preserve"): allowed when the run stops at 04_edges or "Allow unverified outward" is ticked (the key is omitted, one log line), otherwise refused (S7g). A redo from 04 or later with a completed 03 on the resume chain omits the key (`stage_completed` and `reference_decision`, engines/geohazard/adapter.py:514 and :542). Left as it was and still open: an empty reference with computed normals is refused even for a run that stops at 01 or 02. |
| 2.6 Example configs and the preset tests | i | `default_example.json` also adds `kinematics.overhang_tolerance_deg: 5.0`. **Correction**: the Audited test needs six keys sent, not one (B.2); two of them change the run (`fit_on`, the overhang tolerance). The Legacy statement stands. |
| 2.7 Working set | i | the set gains the overhang tolerance 5: accepted; the form expresses four of seven items; the legacy refusal lists four lines (B.3). |
| 3 Generating the form | i | method unchanged; one more key to place; one new need: a control that is not a config key (F, N2). |
| 8.1 Block → earliest stage | i | the kinematics row stands. `kinematics.overhang_tolerance_deg` is **first read by 05** (s4_stereonet.py:779), and by the two modules 05 calls (set_probability.py:604, direct_toppling.py:659). Line numbers of the s4 / s5 citations moved. |
| 8.2 "Not cross-stage, although they look it" | i | add: **06 does not read the key.** It takes T from 05's records (`face_orientation.json` `overhang_tolerance_deg`, else the 05 thresholds; absent = 0; "Never the config"; a malformed value or two disagreeing records stop 06: s5_hazard.py:1450-1466). The redo floor of the key is 05; a redone 05 changes its `_DONE.json`, so the 06 gate does not reuse the old 06 (`cli.semantics[8]`; DECISION_F5A:232-234). A T changed without `--redo 05_stereonet` silently reuses the old 05 and 06, like every kinematics key (STEP 1 rule R1 covers it). |
| 8.1 / 8.4, the slope-face keys | i | confirmed, no change: `sectors.local_face_radius_m` and `sectors.min_local_face_points` are read only by 05 (s4_stereonet.py:1470-1471), `kinematics.local_face_fallback` only by 05 (s4_stereonet.py:1665, 2214, 2253); the redo route was measured (E5). |
| 9.1 Outputs | i | no entry changes (144). The 05 labeled cloud of a redo run carries the resumed run's 06 columns (`outputs.rules[11]`, measured in E5), which supports STEP 1's recommendation to register only the 06 labeled cloud. |
| 9b Wording | i | new rule **R8** (F, N4): `overhang_as_vertical` = a face leaning out by up to the tolerance, tested as a vertical face; shown with the measured dip. 9b.2: the proposed help of `kinematics.face_side_margin_deg` must add "no effect when the overhang tolerance is above 0"; the help of `kinematics.local_face_fallback` belongs to the Slope face control under Global. 9b.3 M7: the list of missing fields gains `kinematics.overhang_tolerance_deg`. 9b.5: one more interface gap (no face-status vocabulary in the JSON, A.3). |
| 9b.4 Checked, no conflict | ii | `EMPTY_REFERENCE_MESSAGE` was reworded and two messages were added (`UNVERIFIED_REFERENCE_MESSAGE`, `UNVERIFIED_REFERENCE_NOTE`, adapter.py:399-417). They word no kinematic result; one says "convex / concave classification is then not available", which agrees with R3. |
| 10.2 Shell gaps | ii | the row "The form keeps its values after a run" is **done** (amendment A5, docs/architecture.md section 18; `core/form_state.py`, `<workspace>/.lithocloud/form_state.json`, never QSettings). Every other row stands. |
| 10.4 User presets | ii | still open; note that a per-project form record now exists beside it. A control value such as the slope face is remembered with the form like any field. |
| 10.5 Open points | ii | the run-time claim is decided (F.0). |
| 11 Fixtures | i | fact 5 ("stage code at `d338a77` is the same as `f869600`") no longer describes HEAD: F-5a changed seven stage files; the note says T = 0 is unchanged in every byte (DECISION_F5A:14), not re-measured here. wall75 measured at `53e43ff`: 55,242 points, 24 facets, 23 chains, 01→06 in 62 s alone (STEP 1 said "about 2 min"). New variant for the status `overhang_as_vertical`: the same builder at 93° (section E). 11.7: pyproj is decided (F.0). |
| 12 Spec mapping | i, ii | Table 1 row 2.3 ("add two fields"): three fields now (`fit_on`, `all_sets_are_joints`, the overhang tolerance) plus the Slope face control. Table 2: plug 1.3.2, the reference rule as in the 2.4 row above. |
| 13 Open decisions | i, ii | decision 1 grows (the Audited preset also takes the overhang tolerance 5.0: F, N5); decisions 5, 6, 15 (pyproj) and 17 are decided (F.0); the form-state gap is closed; new points N1-N7 (F). |
| Appendix A | i | gains the F-5a digest (A.4 here). |

Sections that do not change: 4 (the 23 prompts), 5 (the two decision points), 6 (progress), 7 (starting the engine),
8.3, 8.5 and 8.6 (reuse gates, tools.stereonets, pipeline findings), 9.2 (result views), 10.1 and 10.3.

## E. The slope-face control: the mapping, verified by runs

Proposed mapping: **Local** = `sectors.local_face_radius_m` and `sectors.min_local_face_points` at the form's values;
**Global** = `sectors.min_local_face_points` = 1000000000 and `kinematics.local_face_fallback` = "global".

**Result: E2 and E3 hold on both fixtures, at both overhang settings. No mismatch.** F is therefore written.

### E.0 Fixtures and runs

**Main fixture: wall75** (STEP 1 section 11.2 and 11.8 #2; `tests/test_u6_q1_faces.py:231-253`
`wall_cloud(outward(75.0))` written with `tests/test_k2_model_selection.py:263` `write_cloud`; 55,242 points,
blake2b-96 `fbe99b1fbc366461816cbc47`; extent 28.2 × 11.3 × 4.1 m). Why this one:

- **Defined wedge tests on every chain:** 23 chains, all tested under Local (`kinematic_status` tested 23), 3 feasible
  and 20 not; 24 facets, all tested for planar sliding and flexural toppling.
- **Local faces supported:** every chain and facet has `face_source` local; the support is 11,612 to 18,283 points
  (the minimum is 30), because the wall is 28 m long against a 5 m radius. The local dip direction runs from 194.45 to
  206.19 against a global 199.81, so local and global faces really differ.
- **It discriminates:** under Local 3 chains are wedge-feasible while the global diagnostic says 0, and planar sliding
  differs on 2 facets. A Global run that merely repeated the Local verdicts would be caught.
- Supplied normals, so 03 is quick: 01→06 in about a minute.

One fixture cannot give a face past vertical. **Second fixture: wall93**, the same builder at 93° with the F-5a suite's
panel angles (`tests/f5a_overhang.py:102-108`: `wall_cloud(outward(93.0), angles=(0.0, 26.0, -24.0))`; 50,625 points,
blake2b-96 `a0e7eaef33bb5e6418583316`). It is not a named fixture of STEP 1 section 11; it is wall75's generator with
another dip. At T = 0 every face there is `face_overhang_undefined`; at T = 5 every face is `overhang_as_vertical`.

Config of every run (the suite's `WALL_CFG`, tests/u8_fixtures.py:51, plus two working-set keys so that every chain is
primary-eligible):

```json
{"facets": {"use_input_normals": true, "input_normal_orientation": "preserve"},
 "orientation": {"reference": {"direction": [-0.34202014332566866, -0.9396926207859084, 0.0]}},
 "stereonet": {"exclude_sets": [-1]},
 "kinematics": {"all_sets_are_joints": true, "friction_deg": 34.0}}
```

Global adds `"sectors": {"min_local_face_points": 1000000000}` and `"kinematics": {"local_face_fallback": "global"}`,
nothing else. The T = 5 runs add `"kinematics": {"overhang_tolerance_deg": 5.0}`; the T = 0 runs do not give the key
(the engine default). No `joint_sets.adopt` in any run: 03 printed "joint sets: resolved; adopted model: automatic".
Batch mode: the adopted face is the engine's estimate [1] (75.00007730466756 / 199.81169532853056 on wall75;
92.99963550045491 / 199.1062428019962 on wall93), the same in the Local and the Global run of a pair.

Command: `python -u -m geohazard_pipeline.main <cloud> --config <file> --runs-dir <scratch> --to 06_hazard --tag <tag> --yes`,
current directory = the pipeline root, `PYTHONIOENCODING=utf-8`.

| run | cloud | mode | T | exit | note |
|---|---|---|---|---|---|
| 1, 2 | wall75 | Local, Global | default (0) | 0, 0 | fresh 01→06; 62 s alone, 70-78 s with two runs side by side |
| 3, 4 | wall75 | Local, Global | 5 | 0, 0 | fresh 01→06 |
| 5, 6 | wall93 | Local, Global | default (0) | 0, 0 | fresh 01→06 |
| 7, 8 | wall93 | Local, Global | 5 | 0, 0 | fresh 01→06 |
| 9 | wall75 | Global | default | 0 | `--resume <run 1> --redo 05_stereonet`, to 06 (E5) |
| 10-12 | wall75 | Global and Local with a face override; Global without, asked | default | 0 | redo of 05 on run 1 (E6) |
| 13-16 | wall75 | legacy 05 | - | 0 | redo of 05 on run 1 (E7) |

### E1. The strict loader accepts the Global values

**Accepted.** The working set of B.3 plus the two values loads as
`sectors.min_local_face_points=1000000000 kinematics.local_face_fallback='global' sectors.local_face_radius_m=5.0 sectors.use_local_face_for_tests=True`.

- `sectors.min_local_face_points` (`config.blocks[sectors].keys[7]`): int, default 30,
  `range` = `{"lo": 1, "lo_closed": true, "hi": null, "integer": true}`, that is every integer from 1 up, no upper bound
  (the check is config.py:1210-1213).
- `kinematics.local_face_fallback` (`config.blocks[kinematics].keys[11]`): `choices` = `["none", "global"]`, default
  `"none"`, `applies.mode` default. Meaning: "Item with too little local-face support: none (undefined,
  local_face_unavailable) or global (the global face)."

### E2. In the Global run every item is tested against the global face

**Holds in all four pairs.** Value counts (identical in the four pairs):

| file, column | Local run | Global run |
|---|---|---|
| `wedge_chains.csv` `face_source` | local 23 | global_fallback 23 |
| `lineations.csv` `face_source` | local 23 | global_fallback 23 |
| `facet_kinematics.csv` `test_face_source` | local 24 | global_fallback 24 |
| `facet_kinematics.csv` `face_source` | local 24 | global_fallback 24 |

In the Global run the test face of every chain (`wedge_chains.csv` `test_face_dip` / `test_face_dipdir`) and of every
facet (`facet_kinematics.csv`, the same two columns) is one value, the adopted global face: 75.00007730466756 /
199.81169532853056 on wall75; on wall93 at T = 5 it is 90.0 / 199.1062428019962 (the stand-in).

**Where the fallback count is recorded:** `05_stereonet/_DONE.json` `stats.face_source_counts_all` and
`stats.face_source_counts_eligible` (s4_stereonet.py:2922-2923), copied into `kinematic_summary.json` and
`kinematics_record.json` (s4_stereonet.py:3226-3228). Global run of wall75, verbatim:

```
face_source_counts_all = {"wedge_candidates": {"local": 0, "global_fallback": 23, "none": 0}, "facets": {"local": 0, "global_fallback": 24, "none": 0}, "toppling_sets": {"set_support_mean": 3, "global_fallback": 0, "none": 0}}
```

The same records hold `stats.local_face_fallback` = "global" (s4_stereonet.py:2030) and
`stats.thresholds["sectors.min_local_face_points"]` = 1000000000 (s4_stereonet.py:2072).

Two things a results view must know about a Global run:

- **The set-level toppling test** keeps `face_source` "set_support_mean" (3 of 3) with `support_facets` 0. Its face is
  the global one (75.00007730466756 / 199.81169532853053; the mean of the global normal over the fallback facets,
  s4_stereonet.py:2242-2256), but the label does not say so.
- **The console** says `kinematic tests use the LOCAL face (0/23 chains had local support; the rest fall back to the
  global face)` (s4_stereonet.py:1719-1723). The engine has no notion of "global by choice" in the default mode; it
  records the choice as a fallback of every item.

### E3. The Global run's verdicts equal the Local run's global diagnostics

**Holds: no mismatch in any pair.** Columns as they are in the files: `wedge_feasible_global` is a column of
`lineations.csv` (default-mode variant, `outputs.folders[05_stereonet].files[3]`); `wedge_chains.csv` has no `_global`
column. The facet columns are in `facet_kinematics.csv` (`…files[32]`), the scope rows in `set_probability.csv`
(`…files[37]`). "Compared" = defined in both runs; no item was defined in one run only.

| pair | chains: Global `wedge_feasible` vs Local `wedge_feasible_global` | facets: `planar_feasible` vs `planar_feasible_global` | facets: `toppling_feasible` vs `toppling_feasible_global` | `set_probability.csv`, scope "global" rows |
|---|---|---|---|---|
| wall75, T default | compared 23, equal 23 | 24, 24 | 24, 24 | 8 rows, 216 cells, 0 differ |
| wall75, T = 5 | 23, 23 | 24, 24 | 24, 24 | 8 rows, 216 cells, 0 differ |
| wall93, T default | 0 compared: all 23 undefined in both runs (`face_overhang_undefined`) | 0 (24 undefined in both) | 0 (24 undefined in both) | 8 rows, 216 cells, 0 differ |
| wall93, T = 5 | 23, 23 | 24, 24 | 24, 24 | 8 rows, 216 cells, 0 differ |

Also equal in every pair: `daylights` vs `daylights_global` and `above_friction` vs `above_friction_global`
(`lineations.csv`), and `planar_status` / `toppling_status` of the Global run vs `planar_global_status` /
`toppling_global_status` of the Local run (24 of 24, the undefined pair included).

The values behind the counts:

- wall75: the Global run has 0 wedge-feasible chains, 1 planar-feasible facet and 0 toppling-feasible facets, exactly
  the Local run's `_global` columns. The Local run's own verdicts differ from them on chains 14, 19 and 21 (feasible
  locally) and on facets 0 and 2, so the comparison is not trivially true.
- wall93 at T = 5: 0 wedge-feasible chains, 0 planar, 24 toppling-feasible facets, in both runs and both columns.

Limits of this check:

- `set_probability.csv` cannot discriminate: the whole file is byte-identical in Local and Global, because the set
  probability is computed per scope (the global face and the sector faces) and never uses the local faces (E4).
- The Global verdict and the `_global` diagnostic reach the predicate by two routes (the fallback record,
  s4_stereonet.py:1665-1670 and :1684; the adopted pair, :1687). The decision note says the two dips can differ in their
  last bits in general
  (F5A-15). In these runs both printed the same 17 digits and no verdict differed; an item lying within such a
  last-bit distance of a limit could in principle differ.

### E4. What else differs between a Local and a Global run

wall75, T default (the T = 5 pair is the same; wall93 below).

**01 to 04: nothing that is data.** Every data file is byte-identical (01: 4 files, 02: 1, 03: 14, 04: 7,
`analysis/stereonets`: 9). What differs is clock-derived only: `elapsed_s` / `finished` in each `_DONE.json`;
`03_facets/joint_sets/watson/manifest.json` `timings_s.fit`, hence that file's fingerprint in the 03 `_DONE.json`, hence
the 03 done-hash recorded by 04 and by `analysis/stereonets/manifest.json`. (So two fresh runs of the same cloud and
config never share a 03 done-hash.)

**Run root:** `config_used.json` differs in exactly the two keys; `manifest.json` and `resolved_run.json` follow the
stages; `progress.json` differs in clock fields.

**05_stereonet** (37 files in the Global run):

- changed tables: `lineations.csv`, `wedge_chains.csv`, `facet_kinematics.csv`, `wedge_by_class_and_pair.csv`,
  `direct_toppling_chains.csv` (the test face and the base evidence under it; no direct-toppling verdict changed here);
- changed clouds: `labeled_cloud.txt` / `.las`, `point_attrs.npz`, `edges_feasible_convex.txt`,
  `edges_feasible_concave.txt`, `edges_wedge_feasible.txt` (header only in Global: no feasible chain);
- only in the Local run: `edges_wedge_feasible.csv` and the three `.las` of those subsets (written only when the subset
  is not empty);
- changed records and figures: `_DONE.json`, `kinematic_summary.json`, `kinematics_record.json`, `kinematic_tables.json`,
  `direct_toppling.json`, `stereonet_planes.png` / `.pdf`; the other four PDFs differ only in `/CreationDate`;
- **not changed** (byte-identical): `sectors.csv`, `centreline.csv`, `face_orientation.json`, `set_probability.csv` /
  `.json` / `.png`, `planar_toppling_by_set.csv`, `direct_toppling_by_class_and_pair.csv`, `direct_toppling.png`, the
  panel PNGs, `edges_direct_toppling_*.txt`.

**06_hazard** (56 files):

- changed: `grid_cells_face.csv`, `grid_cells_plan.csv` and `nodes.csv` in the columns `planar_frac`, `wedge_frac`,
  `wedge_frac_all_edge`, `wedge_cvx_dens`, `wedge_cvx_dens_all_edge` and their `_num` companions only;
  `edge_lengths.csv` in its four wedge columns; `labeled_cloud.txt` / `.las`, `point_attrs.npz`; the ten maps of those
  five layers (PNG and PDF); `_DONE.json`;
- **not changed:** `LAYER_GUIDE.txt`, `set_spacing.csv`, `edge_length_distribution.png` and the twelve other map PNGs
  (their PDFs differ only in `/CreationDate`). The 06 cell-face columns (`local_dip`, `local_dipdir`, `local_src`,
  `local_face_status`) do **not** change: 06 builds its own descriptive cell faces and reads neither key ("no 06 test
  uses them", `face_orientation.json` `downstream_note`).

wall93 at T = 5: no verdict differs between Local and Global there, so fewer files change (05: 16 of 37, 06: `_DONE.json`,
the labeled cloud and PDF dates). The differences are the face columns (`face_source`, `local_face_*`,
`test_face_dipdir`, `test_face_source`) and the per-point `local_face_dipdir` of the labeled cloud.

Consequence for the wording of the control: under Global the per-sector rows of `set_probability.csv`, the sector faces
(`sectors.csv`) and the 06 cell faces stay what they are under Local. Global changes the face of the chain and facet
tests, not those.

### E5. The redo route

`--resume <Local run> --redo 05_stereonet` with the Global config, to 06: exit 0.

- **A second run folder**, holding only `05_stereonet`, `06_hazard`, `config_used.json`, `manifest.json`,
  `progress.json`, `resolved_run.json`. The console prints `[01_ingest] reusing completed outputs: <Local run>\01_ingest`
  and the same for 02, 03, 04; then 05 (17.7 s) and 06 (36.3 s) are computed.
- **05 against the fresh Global run:** 22 of 37 files byte-identical, among them every CSV, every PNG and
  `point_attrs.npz`. The other 15:
  - five PDFs: equal apart from `/CreationDate`;
  - `_DONE.json`, `kinematic_summary.json`, `kinematics_record.json`: clock fields, `joint_sets_upstream.source_run`
    (the run 03 came from) and the fingerprints of the clouds in the next item;
  - `labeled_cloud.txt` / `.las` and the five `edges_*.txt`: **100 columns instead of 39.** The 39 common columns are
    equal in every value. The 61 extra columns are the per-point columns of the resumed run's 06, as
    `outputs.rules[11]` documents ("On --resume R --redo S the labeled clouds of the redone stages also carry the
    per-point columns of R's later stages"). They hold the **Local** run's values: 10 of them (`cell_planar_frac`,
    `cell_wedge_frac`, `cell_wedge_frac_all_edge`, `cell_wedge_cvx_dens`, `cell_wedge_cvx_dens_all_edge` and the five
    `pt_` twins) differ from this redo run's own 06.
- **06 against the fresh Global run:** 32 of 56 files byte-identical: every CSV, every PNG, the labeled cloud (all 100
  columns), `point_attrs.npz`, `LAYER_GUIDE.txt`. The other 24 are 23 PDFs (creation date only) and `_DONE.json`
  (clock, the upstream done-hashes and provenance paths).

So: yes, the redo route gives the fresh Global run's 05 and 06 apart from clock and provenance fields, with one
documented exception a viewer must respect: the **05** labeled cloud of a redo run carries stale 06 columns; the 06
labeled cloud of the same run is right.

### E6. `stereonet.face_override_dip_dipdir`

`config.blocks[stereonet].keys[10]`: "Global face [dip, dip direction]; given, the 05 face prompt is skipped."
`prompts[14]` (`05.face_adopt`) `condition`: "stereonet.face_override_dip_dipdir null and not --yes; …"; its `suppress`
lists the key. Measured with the override `[75.0, 215.0]` (15° off the measured face), redo of 05 on run 1:

- **It suppresses `05.face_adopt`.** Run without `--yes` (answers from a file of empty lines): with the override the
  console goes from the estimate line straight to
  `adopted: dip 75.0 / dipdir 215.0  [config override]  face_side_status ok (n_z +0.2588; margin 1 deg)`; no question.
  The control run without the override prints
  `Adopt [1] 75.0/199.8? [enter = yes | 2 = PCA | 3 = axial | f = flip 180 deg | 'dip,dipdir' = manual]:` and Enter
  adopts [1] (`source` "outward facet normals (confirmed)"). `05.friction` is asked in both.
- **It fixes the face Global uses.** `face_orientation.json`: `adopted_dip` 75.0, `adopted_dipdir` 215.0, `source`
  "config override"; the `face_orientation` decision in `manifest.json` says the same. Under Global every chain and
  every facet has test face 75.0 / 215.0 (23 and 24 of them), the `set_probability.csv` global rows too, and the
  planar result changes with it (0 feasible facets instead of 1).
- **Under Local** the override changes only the global diagnostics (`*_global` columns, the global scope rows); the
  23 chains and 24 facets keep their measured local faces and verdicts.

### E7. Under the Legacy preset

- **The loader accepts** the two Global values under legacy, both on `configs/legacy_reproduction.json` and on the
  config the plug builds for its Legacy preset (`min_local_face_points=1000000000`, `local_face_fallback='global'`,
  `legacy_mode=True`). It refuses an overhang tolerance above 0 there (X35).
- **The legacy switch** is `sectors.use_local_face_for_tests` (`config.blocks[sectors].keys[6]`: "Use the local face
  (true) or the global face (false) in the 05 tests; false only with kinematics.legacy_mode"). `false` is accepted under
  legacy and refused in the default mode (X26, `config.cross_field_rules[25]`), verbatim:

  ```
  sectors.use_local_face_for_tests: false is valid only together with kinematics.legacy_mode: true (U6 Q2: in the default mode every kinematic test uses the face at the tested feature's support; the global face is kept as a diagnostic).
  ```

  Stage 05 repeats the rule (s4_stereonet.py:766-769).
- **The stage** (legacy 05 redone on run 1, four configs): with the two values all 23 chains fall back to the global
  face (`local_face_used` 0 of 23; console "0/23 chains had local support; the rest fall back to the global face").
  `kinematics.local_face_fallback` has no effect in legacy (a legacy 05 always falls back): the two values and
  `min_local_face_points` alone give 14 of 14 identical data files. Both are identical, 14 of 14, to the run with
  the switch `use_local_face_for_tests: false`. The legacy 05 writes no `face_source` and no `_global` column
  (`lineations.csv` has its 19-column legacy variant) and no `wedge_chains.csv` or `facet_kinematics.csv`.

So under Legacy the two values work, but the engine's own name for the same thing is the switch, and the reproduction
config sets neither: it runs with the switch at its default `true` (the local face in the legacy wedge test).

## F. Decisions

### F.0 Already decided by Mohammad on 2026-11-22 (recorded, not reopened)

1. `facets.verify_input_normals` is not shown in the form (STEP 1 decision 6).
2. `05.face_adopt` is shown for his confirmation unless `stereonet.face_override_dip_dipdir` is given (STEP 1
   decision 5). E6 confirms the override removes the question.
3. The memory note may say "about 1 M points: roughly an hour for six stages (operator's experience)" beside the
   documented 40 GB wall figure (STEP 1 decision 17, section 10.5).
4. pyproj is added to `environment.yml` for the LAS CRS fixture (STEP 1 decision 15). Not done here: this session is
   read-only.
5. The form remembers its last values: done in S1 (amendment A5).

### F.1 New open points, each with a recommendation

**N1. Where `kinematics.overhang_tolerance_deg` sits, and its label.**
Recommendation:

- **Frequently used**, directly under the Slope face control (both say which face the tests use). Shown under the
  Audited preset only (`visible_when` preset = audited), because X35 refuses a value above 0 under legacy.
- Bounds 0 to 20 from `config.blocks[kinematics].keys[3].range`; form default 5.0 if the Audited preset takes the
  example's value (N5), with the help naming the engine default 0.
- **Label: "Overhang tolerance (deg)"** (24 characters; the rule is at most 28, `gen_params.py:464`). It matches the key
  and the console ("overhang tolerance 5 deg").
- **Help** (the wanted text goes here): "Test faces leaning out up to this many degrees past vertical. Such a face is
  tested as a vertical face (status overhang_as_vertical): planar sliding as on the true face; wedge and flexural
  toppling a lower bound - cases can be missed, none is added; direct toppling unchanged; free fall and forward rotation
  of overhanging blocks are not assessed. A face leaning out further is not tested (undefined, never safe). 0 = none:
  then faces within the face-side margin of vertical and every overhang are not tested. Engine default 0; the audited
  example uses 5."
- The field `kinematics.face_side_margin_deg` (in the form today) has no effect once the tolerance is above 0. The
  shell's `visible_when` takes a choice or bool controller only (`core/params.py`), so the margin field cannot be hidden
  by a number. Recommendation: keep it visible and add to its help "No effect when the overhang tolerance is above 0";
  the adapter keeps writing it (the engine ignores it then).

**N2. A control that is not a config key: how it is represented and kept in one place.**
Recommendation:

- **Form:** one `choice` field, key `slope_face`, choices `local` (default) and `global`, label "Slope face used in
  the tests" (exactly 28 characters), Frequently used. Like `to_stage`, `tag` and `batch_yes` it has no config path of
  its own; it is the first field that expands into config keys.
- **One place:** one entry in the generator's overlay (`form_overlay.json` of STEP 1 section 3.3), for example

  ```json
  {"control": "slope_face", "choices": ["local", "global"], "default": "local",
   "writes": {"global": {"sectors.min_local_face_points": 1000000000, "kinematics.local_face_fallback": "global"}},
   "hides": {"global": ["sectors.local_face_radius_m", "sectors.min_local_face_points", "kinematics.local_face_fallback"]},
   "earliest_stage": "05_stereonet"}
  ```

  From it the generator emits (a) the field, (b) `visible_when {"field": "slope_face", "in": ["local"]}` on the hidden
  fields, and (c) the adapter's table: the same three fields in its hidden-field gates and the two written values. No
  second copy of the numbers anywhere; a test pins that Global builds exactly those two values.
- **Three fields, not two.** The control owns `kinematics.local_face_fallback` as well (it forces it to "global"), so
  that field is hidden under Global too. `sectors.min_local_face_points` has **no field today** (STEP 1 section 2.3);
  it gets one in Advanced: sectors when the form is generated. Under Local the three fields are the operator's.
- **No shell change needed:** the shell allows one `visible_when` per field and applies it transitively
  (`core/params.py` `is_visible`: a row shows only if its controller is itself visible).
- **Legacy preset:** two ways.
  - (a) **Recommended:** the control is shown under Audited only and writes nothing under Legacy. Side effect of the
    transitive rule: `sectors.local_face_radius_m`, visible under Legacy today, is then hidden there and stays at the
    engine default 5.0, which is what the reproduction config uses.
  - (b) The control is shown under both presets and, under Legacy, Global writes
    `sectors.use_local_face_for_tests: false` (the engine's own switch; E7 measured identical data files).
- **Records:** `params.json` holds `slope_face`; `config_overrides.json` and `config_used.json` hold the two keys. The
  engine's records then show the number 1000000000 and "fallback" wording (E2); a config view should show "Slope face:
  Global" instead of the number.
- **Reading a config back** (the Import row of STEP 1 section 10.2): Global when both values match exactly, else Local
  with the values shown. The rule sits in the same overlay entry.
- **Redo:** both keys are 05 keys; changing the control needs a redo from 05_stereonet (E5). The redo form gets the
  same control from the same entry.

**N3. The text beside the control.**
The proposed text is right for the tests. Three additions from the measurements:

- Under Global the per-sector rows of the set-probability and direct-toppling tables and the 06 cell faces do not
  change (E4).
- "Overhanging parts … are ignored" holds when the global face itself is tested. If the whole wall leans out past the
  tolerance, nothing is tested in either mode (wall93 at T = 0: 23 of 23 chains and 24 of 24 facets undefined in both).
- The global face can be set by the operator (E6), which is what a comparison with a single-slope analysis needs.

Recommended help: "Local (the audited default) follows the wall as it turns and leans: each edge and facet is tested
against the face around it. Global treats the whole wall as one flat face: overhanging parts and changes of direction
are ignored. Use Global for short straight walls, or to compare with a single-slope analysis (for example Dips); 'Global
face override' then sets that slope. If the whole wall leans out past the overhang tolerance, nothing is tested in
either mode. The per-sector rows of the tables and the stage-06 cell faces are the same in both."

A results view of a Global run should say "tested against the global face <dip>/<dipdir>" (from
`face_source_counts_all` with local 0, and `face_orientation.json`), not repeat the console's "LOCAL face (0/23 …)" or
the label `set_support_mean`.

**N4. The wording for `overhang_as_vertical`, and where the measured dip is.**
Recommendation: show the status as **"face leaning out by up to the tolerance, tested as a vertical face"**, with:

- planar sliding: as on the true face. This is true while the lateral window `stereonet.planar_dipdir_window_deg` is
  below 90°. Every run the plug can launch today has it below 90: direct toppling is on (the plug never writes
  `kinematics.direct_toppling`) and then the loader requires it (X34, `config.cross_field_rules[33]`). The form field
  allows up to 180, and the JSON range allows that only with direct toppling off. If a direct-toppling switch is added,
  the wording must become "a lower bound when the planar window is 90° or more".
- wedge and flexural toppling: a lower bound; cases can be missed, none is added.
- direct toppling: unchanged (the same zones). The wanted wording does not mention it; the engine does.
- free fall and forward rotation of overhanging blocks: not assessed.

Where the measured face dip is found (measured on wall93 at T = 5; the test dip is 90.0 throughout):

| result | status column | measured dip | dip the test used |
|---|---|---|---|
| chains, `wedge_chains.csv` | `local_face_status` | `local_face_dip`, `local_face_dipdir` (2 decimals) | `test_face_dip`, `test_face_dipdir` |
| chains, `lineations.csv` | `local_face_status`, `wedge_face_status` | `local_face_dip`, `local_face_dipdir` | not in the file (join `wedge_chains.csv` on `chain_id`) |
| facets, `facet_kinematics.csv` | `face_side_status` | `local_face_dip`, `local_face_dipdir` | `test_face_dip`, `test_face_dipdir`, `test_face_nx/ny/nz` |
| set probability, `set_probability.csv` | `face_status` | `face_dip`, `face_dipdir` | not in the CSV: `set_probability.json` `scopes[].test_face_dip` |
| direct toppling, `direct_toppling_chains.csv` | `face_status` | **not in the file** (join `wedge_chains.csv` on `chain_id` for `local_face_dip`; per scope: `direct_toppling.json` `base_planes_by_scope[].face_dip`) | `test_face_dip`, `test_face_dipdir` |
| sectors, `sectors.csv` | `face_side_status` | `dip_deg`, `dipdir_deg` | none in the file (90.0 by the rule) |
| the global face, `face_orientation.json` | `adopted_face.face_side_status` | `adopted_face.dip_deg` (= `adopted_dip`) | `adopted_face.test_dip_deg` |
| set-level toppling, 05 `_DONE.json` `stats.toppling_sets[]` | `face_side_status` | `face_dip` | `test_face_dip` |
| 06 cells, `grid_cells_<mode>.csv` | `local_face_status` | `local_dip`, `local_dipdir` | none: descriptive, no 06 test uses it |

The tolerance and the full rule sentence are in `kinematic_summary.json` (`overhang_tolerance_deg`, `face_side_rule`)
and `face_orientation.json`; absent means 0. The count per test is `face_status_counts.<test>.overhang_as_vertical`.

**N5. The Audited preset** (extends STEP 1 decision 1).
The briefing says 5 in the Audited preset. Recommendation: the Audited preset takes
`kinematics.overhang_tolerance_deg: 5.0` together with `joint_sets.fit_on: "clean"`, in the plug re-baseline session,
with your explicit yes at that point: it changes Audited results for faces between 89° and 95° (CLAUDE.md rule 2). For
the preset test to pass as written the form must also send the example's four other keys (B.2); the generated form does
that once `all_sets_are_joints`, `set_probability`, `direct_toppling` and `stereonets.enabled` have fields. Your working
set differs from the preset in `all_sets_are_joints` (true); it lives in the remembered form or a user preset.

**N6. Carried over from S1.** An empty reference with computed normals is refused before launch even when the run stops
at 01_ingest or 02_orientation, where the engine would not need it. Recommendation: allow it for runs that stop before
03_facets; it needs your yes.

**N7. For the list sent to the pipeline project** (nothing is fixed here):

- the JSON lists no face-status values; `overhang_as_vertical` and `face_overhang_undefined` are named only inside key
  meanings (A.3);
- a default-mode run whose every item uses the global face is recorded as a fallback (console "LOCAL face (0/23 …)",
  `face_source` "set_support_mean" with `support_facets` 0 for the set-level toppling test). If Global becomes a
  regular choice, a key of its own in the engine would make the records say so. That is a pipeline decision.
