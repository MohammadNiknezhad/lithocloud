# engine-geohazard v2 — specification for the engine at `53e43ff` (Step 2, for approval)

**Status: DRAFT for Mohammad's approval — no implementation before sign-off (Rule 2).**
Written 2026-11-22. It **replaces** the earlier text of this file (written 2026-11-08 for pipeline
`dd806ff`; git keeps it). It is built on two read-only analyses, which stay the reference for every
detail and citation and are not repeated here:

- **GA1** = `docs/specs/geohazard-gap-analysis-d338a77.md` (Step 1, 13 sections + appendix);
- **GA2** = `docs/specs/geohazard-gap-analysis-53e43ff-delta.md` (Step 1b: the delta to `53e43ff`, the
  Slope-face mapping verified by runs).

Baselines: lithocloud `main` = `203cdcf` (geohazard plug 1.3.2; shell with presets A4 and the
remembering form A5); `../geohazard-pipeline` `HEAD` = `53e43ff` (F-5a). Engine interface:
`docs/engine_interface.json`, schema `engine-interface-1` — below **EI** — 196 keys, 36 cross-field
rules, 29 stage rules, 23 prompts, 2 decision points, 144 outputs.

**Rule 1.** The adapter adapts to the pipeline. Nothing in `../geohazard-pipeline` is modified from
this project. **Rule 3 (new, from the briefing).** No key name, question, file name, default or range
is typed by hand in lithocloud: it is read from EI. What EI does not contain (labels, grouping, the
fixed wording) lives in one small hand-written overlay file, and a test proves every path in it
exists in EI.

---

## 0. Summary and decisions

### 0.1 What this builds, in one paragraph

The geohazard plug is **generated from the engine's own interface description**: the form (every
default-mode key, grouped as Mohammad asked), the two presets (his two example files, field for
field), the prompt handling and the result list all come from EI plus one overlay. The engine runs
as its own process (`python -u -m geohazard_pipeline.main`). First it keeps the console window; then
LithoCloud **drives the questions itself**: routine questions are answered from the form, the
data-dependent confirmations (column mapping, spacing, CRS, the global face) appear in a small
"input check" dialog, and the two human decisions — joint sets (stage 03) and set roles (stage 05) —
appear as **panels** with the evidence the engine wrote, never answered automatically. Progress is
read from the engine's `progress.json`. Results are shown inside LithoCloud (figures, tables,
records) with the fixed wording beside them. The shell gains only engine-neutral features; every
piece of geohazard knowledge stays in `engines/geohazard/`.

### 0.2 Decision ledger

"M" = decided by Mohammad (date). "B" = stated in his briefing of 2026-11-22. "R" = recommendation
of GA1 §13 / GA2 §F, adopted here unless Mohammad objects when approving.

| # | decision | outcome | source |
|---|---|---|---|
| 1 | Drive the engine's own questions over pipes (not a two-phase `--yes` design) | yes | B §5, M 2026-11-08 |
| 2 | Engine started as a subprocess from the pipeline root, `-u`, `PYTHONIOENCODING=utf-8`, config written ASCII | yes | B §4, R (GA1 13.2) |
| 3 | Interpreter: rockslope (no Anaconda base, no per-engine interpreter) | yes | R (GA1 13.16) |
| 4 | The form is generated from EI + `form_overlay.json`; the adapter refuses a missing EI or another schema; `commit` is never compared | yes | B §2, R (GA1 13.8, 13.9) |
| 5 | Audited preset = `configs/default_example.json` at `53e43ff`, field for field: gains `joint_sets.fit_on: clean` and `kinematics.overhang_tolerance_deg: 5` (both change results) and four keys at engine default | yes | B §0, §3, §10 |
| 6 | Legacy preset = `configs/legacy_reproduction.json`: gains `stereonets.enabled: false` | yes | R (GA1 13.1) |
| 7 | A third engine preset "Working set" (Audited + three methods + all sets are joints) until user presets exist | **to confirm** (default yes) | B §3 |
| 8 | `facets.verify_input_normals` is not shown and never sent | yes | M 2026-11-22 |
| 9 | "Input check" dialog for 01 mapping, 01 spacing, 02 CRS / local frame, instead of automatic answers | yes | B §5, R (GA1 13.4) |
| 10 | The global face (05) is shown for confirmation unless fixed in the form | yes | M 2026-11-22 |
| 11 | Slope face Local / Global: one form control, mapping in one place, Audited only, hides its three underlying fields under Global | yes | B §10, verified GA2 §E |
| 12 | Overhang tolerance: frequently used, Audited only, label "Overhang tolerance (deg)", the wanted sentence in the help | yes | B §10, R (GA2 N1) |
| 13 | The five legacy switches sit in the Legacy group, never in Advanced | yes | R (GA1 13.7) |
| 14 | Remove `engines/geohazard/progress.py` (G3d); progress comes from the engine's `progress.json` | yes | R (GA1 13.3) |
| 15 | Redo rule: the adapter computes the earliest stage a changed setting feeds and never lets a later `--redo` pass; whole config always sent; lineage check | yes | B §4, R (GA1 13.11) |
| 16 | Results registered per §1.10; only the 06 labeled cloud is registered (optional, off by default); no `.pdf`, no internal arrays | yes | R (GA1 13.12, GA2 E5) |
| 17 | Wording rules W1–W8 (§1.11) are shown beside the results: needs output captions in the shell | yes | B §9, R (GA1 13.13) |
| 18 | Pre-launch checks for the rules the loader or a stage would only report later (§1.12) | yes | R (GA1 13.10) |
| 19 | Memory note: the documented 40 GB wall figure + "about 1 M points: roughly an hour for six stages (operator's experience)"; warn only, with a one-click "Stop after 04_edges" | yes | M 2026-11-22, 2026-11-08 |
| 20 | pyproj added to `environment.yml` (LAS CRS test fixture) | yes | M 2026-11-22 |
| 21 | User presets ("Save the current form as a preset") stored in the project workspace, full snapshots | yes | B §3, R (GA1 13.19) |
| 22 | The form remembers its values | **done** (A5, session S1) | M 2026-11-22 |
| 23 | Empty reference allowed for a run that stops before 03 | yes | R (GA2 N6) |
| 24 | "Run unattended" (`--yes`) is offered only when the form already holds `joint_sets.adopt` and either all-sets-are-joints or the family declarations | yes | B §5 |
| 25 | Fixtures: Columns, wall75 (+ wall93 for the overhang status), multi-facet (+ its LAS twin), four-family; built at test time from the pipeline's own generators; no wall runs | yes | R (GA1 13.15, GA2 E.0) |
| 26 | Pipeline findings (§6) are sent to the pipeline project as a list; nothing is fixed here | yes | R (GA1 13.14, GA2 N7) |

### 0.3 Boundaries

| engine-neutral **shell** (`app/lithocloud/`) | **plug** (`engines/geohazard/`) |
|---|---|
| driven mode: pipes, unterminated-line prompt detection, answers, transcript, cancel, failure text | the prompts file generated from EI: anchors, which class each question is, the answer buttons, the evidence |
| the prompt panel (check layout and decision layout), figure / table viewers | the K table built from `per_k.csv` + `criteria.csv`; what a row click fills |
| progress display from a file the engine writes (manifest `progress:` block) | the mapping of `progress.json` fields (identity) |
| result views; output labels and captions shown beside results | which files form which result, their order, the fixed wording W1–W8 |
| presets (A4), user presets, the remembering form (A5), field types | the form, the presets' values, the controls that are not config keys |
| pre-flight hook, config view, export / import | every check; building the config; reading a config back |

The shell never reads a geohazard CSV for meaning, never knows what a valid K or a face status is,
and never chooses anything.

---

## 1. The plug — design

### 1.1 Files

```
engines/geohazard/
  engine.yaml              manifest (hand-written; outputs/prompts/progress blocks included)
  form_overlay.json        the ONLY hand-written field knowledge: label, place, order,
                           visible_when, widget, choice labels, controls, redo stage per key,
                           preset metadata, wording W1-W8, output keys and captions
  tools/gen_params.py      generator: EI + overlay -> the generated files below (byte-pinned)
  params_run.json          generated
  params_redo.json         generated
  presets_run.json         generated (from the two example configs + overlay)
  prompts_run.json         generated (from EI prompts + overlay)        [driven mode]
  adapter.py               run / redo_stage / stereonets / preflight / import_config / evidence
```

Generator rules (GA1 §3.3): it refuses a schema other than `engine-interface-1`, an overlay path EI
does not know, an EI key with no placement, a label over 28 characters, a `visible_when` whose
controller is not a field. Type, default, choices, range, unit and help text (`meaning`) come from
EI and are never retyped; open bounds use the inclusive ε convention of G1. The committed generated
files equal the generator's output byte for byte (existing test).

At run time the adapter reads `<pipeline>/docs/engine_interface.json` before anything else: missing
file or other schema → exit 2 with `adapter_error.txt` ("this plug speaks engine-interface-1; found
…"); every path it is about to write must exist in EI (drift guard). `commit` is recorded, never
compared.

### 1.2 The form (briefing §10; types, defaults and ranges from EI)

**Frequently used**, in this order (labels ≤ 28 characters; the long text is the help):

| field | EI path / meaning | notes |
|---|---|---|
| Run up to stage | `--to` | hint on 04: "stop here for big clouds; continue later" |
| Orientation reference, Reference point (E N Z) | `orientation.reference` (point or direction) | rule of §1.12 (S2 / S7g); 3-number field with Browse when the shell has it |
| Use the cloud's normals | `facets.use_input_normals` | always written (the engine's Enter needs the key given); `facets.input_normal_orientation` directly under it |
| Fit joint sets on | `joint_sets.fit_on` (all \| clean) | Audited only (X24); help says clean = edge-free facets and that 03 then runs 04's edge detection |
| Watson / Spherical K-means / GMM | `joint_sets.methods` | as today |
| K mode, Fixed K, Max K | `joint_sets.k_mode`, `.fixed_k`, `.k_max` | as today |
| the four criteria | `joint_sets.criteria` | bootstrap labelled "slow — doubles stage 03" |
| Min chain length (m) | `edges.min_chain_length_m` | |
| six wedge categories | `stereonet.wedge_edge_categories` | Audited only |
| Excluded sets | `stereonet.exclude_sets` | rows; empty = `[-1]`; an entry without id = an axial target |
| Friction angle (deg) | `kinematics.friction_deg` | preset 34; help names the engine's own 30 |
| All sets are joints | `kinematics.all_sets_are_joints` | Audited only; hides the face-surface family list (X20) |
| Slope face used in the tests | control `slope_face` (§1.3) | Audited only |
| Global face override | `stereonet.face_override_dip_dipdir` (two numbers) | shown next to the control; given → the 05 face question is not asked |
| Overhang tolerance (deg) | `kinematics.overhang_tolerance_deg` 0–20 | Audited only (X35); help = GA2 N1 text |
| Set probability | `kinematics.set_probability` | help carries W4 |
| Direct toppling | `kinematics.direct_toppling` | help carries W5 |
| Edge-free stereonets, Stereonet DPI | `stereonets.enabled`, `stereonets.dpi` | |
| Grid cell (m) | `hazard.grid_cell_m` | |

**Advanced** (collapsed): every other default-mode key, one group per EI block (ingest, orientation,
facets, joint_sets, edges, convexity, sectors, stereonet, kinematics, hazard, point_density,
stereonets, top level), generated from EI; labels from the overlay. `joint_sets.adopt` and the two
family lists stay here. `kinematics.face_side_margin_deg` keeps its field; its help gains "no effect
when the overhang tolerance is above 0".

**Legacy** (shown only under the Legacy preset): the 14 legacy-only keys and the five legacy
switches with their waivers; each waiver off unless the preset sets it, with its plain warning.

**Adapter-owned, never fields:** `progress.*` (left at engine defaults: file on, console auto),
`assume_yes` (never written; `--yes` is a command-line flag), `facets.verify_input_normals` (never
written), the deprecated aliases.

**Run options (not config):** Run unattended (`--yes`, §1.12 rule), Accept input proposals (driven
mode, §1.6), Tag.

Write rule: a hidden field is never written; an empty text field omits its key; every pre-answer
key of a question LithoCloud answers with Enter is written explicitly, even at its default (GA1
§4.1 note) — including `facets.use_input_normals` and `facets.flip_normals` under both presets.
Presence-sensitive keys follow EI's `presence_sensitive` list.

### 1.3 Controls that are not config keys — "Slope face used in the tests"

One overlay entry is the single place of the mapping (GA2 N2), verified on two fixtures at two
overhang settings (GA2 E1–E7):

```json
{"control": "slope_face", "label": "Slope face used in the tests",
 "choices": ["local", "global"], "default": "local", "place": "frequent", "presets": ["audited"],
 "writes": {"global": {"sectors.min_local_face_points": 1000000000,
                       "kinematics.local_face_fallback": "global"}},
 "hides":  {"global": ["sectors.local_face_radius_m", "sectors.min_local_face_points",
                       "kinematics.local_face_fallback"]},
 "earliest_stage": "05_stereonet"}
```

- Local (default): the three underlying fields keep the operator's values. Global: the adapter
  writes exactly the two values above; the three fields are hidden. A test pins both.
- Not shown under the Legacy preset and nothing written there (GA2 N2 option a).
- Help text (GA2 N3): "Local (the audited default) follows the wall as it turns and leans: each edge
  and facet is tested against the face around it. Global treats the whole wall as one flat face:
  overhanging parts and changes of direction are ignored. Use Global for short straight walls, or to
  compare with a single-slope analysis (for example Dips); 'Global face override' then sets that
  slope. If the whole wall leans out past the overhang tolerance, nothing is tested in either mode.
  The per-sector rows of the tables and the stage-06 cell faces are the same in both."
- One run = one choice. The other choice for an existing run = the redo action from 05 (a second run
  folder). Import reads a config back as Global only when both values match exactly.
- A results view of a Global run says "tested against the global face <dip>/<dipdir>" (from
  `face_source_counts_all` and `face_orientation.json`), not the engine's "fallback" wording.

### 1.4 Presets

Generated from the two example configs at the checked-out pipeline + overlay metadata:

- **Audited (default)** = `configs/default_example.json`: now includes `joint_sets.fit_on: clean`,
  `kinematics.overhang_tolerance_deg: 5`, and the four keys at engine default
  (`all_sets_are_joints false`, `set_probability true`, `direct_toppling true`,
  `stereonets.enabled true`). `orientation.reference` stays the operator's.
- **Legacy reproduction (Aug 2026)** = `configs/legacy_reproduction.json` (+ `stereonets.enabled:
  false`). Warning text gains the three legacy facts of GA1 §9b.2 (an undefined test counts as "not
  feasible" there; the published panel titles; no set probability or direct toppling).
- **Working set** (decision 7): Audited + the three methods + `all_sets_are_joints true`.

The two equivalence tests (every key the example file sets is sent with the same value; every extra
key equals the EI default) must pass again; they are the proof of decision 5 and 6.

### 1.5 Starting the engine

The adapter builds the config (ASCII JSON, `ensure_ascii=True`) into the studio run folder and
starts `[sys.executable, "-u", "-m", "geohazard_pipeline.main", <cloud>, "--config", <json>,
"--runs-dir", <studio run folder>, "--to", <stage>, "--tag", <preset or tag>
[, "--resume", <run>, "--redo", <stage>] [, "--yes"]]` with cwd = the pipeline root and
`PYTHONIOENCODING=utf-8`; stdin and stdout are inherited, stderr is captured and copied through. No
in-process run, no `_HHMMSS` tag suffix (each job has its own `--runs-dir`).

Exit mapping (EI `cli.exit`): 0 → DONE; 1 with no `Traceback` on stderr → the engine **refused**:
the message is shown **unchanged** (monospace; the loader lists every error line in one message) and
saved to `adapter_error.txt`; 1 with `Traceback` → crash (FAILED, the tail saved); 2 → usage error
(a plug bug). Operator stops are CANCELLED, not FAILED: `q` at the adoption confirmation, `q` at
the column mapping, "stop" at the 02 frame menu, and Cancel in the UI.

Actions: `run`; `redo_stage` ("Continue / redo a run"); **`stereonets`** — new, non-interactive:
`python -m geohazard_pipeline.tools.stereonets "<run>"` for a run whose 04 was reused, whose
diagnostic failed, or that predates S-1 (GA1 §8.5).

### 1.6 The 23 questions (generated `prompts_run.json`; classes per briefing §5)

Anchors, templates and conditions come from EI `prompts[*]`; a question is detected as an
**unterminated last line containing the anchor** (`anchor in line`, never `endswith`; GA1 §4.3).

| class | questions | what LithoCloud does |
|---|---|---|
| (a) from the form | 03 normal radius, 03 normals source, 03 invert, 05 friction, 06 density radius (both modes), the four legacy 04/05 questions | the adapter has written the pre-answer key; the driver sends Enter. Questions the form suppresses are never asked. |
| (b) input check | 01 mapping (+ index), 01 spacing (+ out-of-band confirmation), 02 CRS trust / projected, 02 local-frame menu (+ angle), **05 global face** | a small dialog shows the engine's proposal (its console lines) with the valid answers as buttons and typed fields; nothing is sent until the operator confirms. With "Accept input proposals" ticked for the run, the 01/02 questions are answered with the proposal automatically — **never** the 02 frame menu and **never** the 05 face. |
| (c) decision panel | 03 joint-set review + adoption confirmation; 05 set role + justification | §1.7; never answered automatically |
| (d) unknown | any unterminated line that matches no anchor | stop feeding stdin, show the console, let the operator type; never guess |

Every answer the UI sends is typed and validated first: six questions crash on a bad answer and two
stop on the first one (GA1 §12 Table 1, row "Answer validation"). The transcript adds the answer and
a newline (a pipe does not echo).

### 1.7 The two decision panels

**Joint sets (03).** Evidence is on disk before the question (measured, GA1 §5.1). The panel shows:
the edge-free comparison on top when `fit_on` is clean (`edge_free/stereonet_comparison.png` + the
counts from its manifest); one tab per method with its criteria plot and stereonet side by side;
`comparison.csv` when two or more methods ran; and **the K table** — per method: K | valid | stable
| suggested by (criterion names) | selected — built by the adapter from `per_k.csv` and
`criteria.csv` by the rules of GA1 §5.2 (columns copied, nothing recomputed). A row click fills
"Adopt <method> K"; nothing is pre-selected and Send is always needed. Buttons → grammar: Adopt
<method> K → `<method> K`; Accept the selected valid K → `accept`; Keep the model shown → Enter;
Refit with N → `k N`; Merge → `m i,j`; Undo → `u`. Then the confirmation: the adopted sets as the
engine printed them, with Save (`s`) / Back (`b`) / Quit (`q`).
The result view shows both records: the algorithm's verdict (`stats.joint_sets.status`) and who
chose (`adoption`: automatic / operator_adopted), read from `03_facets/_DONE.json` — never inferred
from the answers sent, and an operator-adopted model is never called "resolved by the algorithm".

**Set roles (05).** Asked only for face-parallel candidates and only when All sets are joints is
off. The panel shows the candidate (set, dip/dip direction, angle to the face, from the prompt line),
the engine's set table, `joint_sets.csv`, the stereonets, and the answers Joint family (`j`) / Face
surface (`f`) / Leave unresolved (`u`) / Exclude (`x`, only when offered), then one optional
justification line.

### 1.8 Progress

The manifest declares the engine's file (`*/progress.json`, schema `progress-1`); the shell shows
stage, task, method, K (k of n), a bar from `fraction` — an indeterminate bar with the `detail` text
when `fraction` is null (the adaptive restart loops) — and elapsed time. While a question waits the
display reads "waiting for your decision" (known from stdout; the file has no such state). A dead
run is detected from the pid. `engines/geohazard/progress.py` is removed.

### 1.9 Continue / redo (briefing §4; GA1 §8)

Stages 01–05 are reused whenever complete, whatever changed. The adapter therefore:

- **R1** computes the redo floor F = the earliest stage fed by any key whose value differs from the
  settings of the run being continued (per-key earliest stage in the overlay, from GA1 §8.1–8.2 and
  GA2 §D: e.g. under `fit_on` clean the edge-detection keys feed 03; `stereonet.dpi` feeds 03;
  `orientation.reference` feeds 03; the overhang tolerance and the slope face feed 05). The redo
  field offers **"auto (earliest stage my changes need)"** as default; an explicit stage later than F
  is refused before launch with the list of changed keys. F = 01 → "start a new run".
- **R2** always sends the whole config rebuilt from the form (never the old `config_used.json`),
  including the waivers and `adopt` a recomputed stage needs.
- **R3** checks the lineage of borrowed stages in the run card and lowers F when a later stage was
  built on another upstream.
- **R4/R5**: `hazard.dpi` / `save_pdf` changes need a 06 redo; a stereonets-only change runs the
  `stereonets` action instead.
- The log names every reused stage and echoes the engine's `NOT reusing` notices. The 05 labeled
  cloud of a redo run is never registered (stale 06 columns, GA2 E5).

### 1.10 Results — registration and views (briefing §9; GA1 §9, Table 2a)

Output keys (kinds from EI; each gets a label and, where a wording rule applies, a caption):

| key | files | shown first? |
|---|---|---|
| `joint_set_figures`, `joint_set_search` | per method: stereonet + criteria PNG; the CSV/JSON search files; `comparison.csv` (the `edge_free/` folder excluded) | yes (figures) |
| `joint_set_edge_free` | `03_facets/joint_sets/edge_free/` comparison + stereonets, `clean_facets.csv`, `fit_population.csv`, manifest | yes (comparison) |
| `joint_sets`, `facets` | `joint_sets.csv`, membership; `facets.csv` | yes (`joint_sets.csv`) |
| `edge_free_stereonets` | `analysis/stereonets/` comparison + stereonets, `fisher_points.csv`, `fisher_facets.csv`, manifest | yes (comparison, Fisher K table) |
| `dips_export` | `dips_points.csv`, `dips_facets.csv` | behind "Export for Dips" |
| `edges` | the four 04 CSVs | |
| `stereonet_figures` | `stereonet_panels.png`, `stereonet_planes.png`, the panel PNGs (not the two below) | yes (panels) |
| `kinematic_tables` | + `wedge_by_class_and_pair.csv`, `planar_toppling_by_set.csv`, `hinge_candidates.csv`, `sector_kinematics.csv` | yes (the two by-class tables) |
| `set_probability` | `set_probability.csv`, `.json`, `.png` | yes |
| `direct_toppling` | `direct_toppling_by_class_and_pair.csv`, `_chains.csv`, `.json`, `.png` | yes |
| `edge_clouds` | the `edges_*.txt` clouds | "Open in CloudCompare" |
| `kinematics` | the 05 records + `kinematic_tables.json` | |
| `hazard_maps`, `hazard_tables`, `layer_guide` | as today | yes (maps) |
| `labeled_cloud` | `06_hazard/labeled_cloud.las` (optional, off by default) | "Open in CloudCompare" |
| `run_card`, `run_manifest`, `config_used`, `stage_reports`, `ingest`, `orientation` | as today | records |

Never registered: `.pdf` twins, `point_attrs.npz`, the 01 arrays, the 03–05 labeled clouds,
`progress.json` (read live).

### 1.11 The fixed wording (method decisions, kept in the overlay as W1–W8)

| | text | shown with |
|---|---|---|
| W1 | convex edges = blocks in place: forward-hazard reading | by-class tables, convex panels and clouds |
| W2 | concave edges = blocks gone: back-analysis reading | by-class tables, concave panels and clouds |
| W3 | uncertain / no-class edges are reported separately, in neither reading | by-class tables, panels E / F |
| W4 | probability of kinematic instability (orientation only) — never "probability of failure" | `set_probability` |
| W5 | kinematic susceptibility, not stability | every kinematic result |
| W6 | layers are read side by side; there is no combined hazard index | `hazard_maps`, `hazard_tables` |
| W7 | undefined = not tested, never safe; the undefined counts stand beside every feasible count | every table with feasible counts |
| W8 | "face leaning out by up to the tolerance, tested as a vertical face" (`overhang_as_vertical`): planar sliding as on the true face (while the planar window is below 90°), wedge and flexural toppling a lower bound — cases can be missed, none is added; direct toppling unchanged; free fall and forward rotation not assessed — shown with the status and the **measured** face dip (columns per GA2 N4) | every result of a run with a tolerance above 0 |

Until the shell can show a caption per result (§2.4), the paragraph of GA1 §9b.2 goes into both
action descriptions of `engine.yaml`, and the engine name becomes "Geohazard (structure & hazard
layers)".

### 1.12 Pre-launch checks (in the adapter; later surfaced through the pre-flight hook)

- **Reference** (S2 / S7g, as built in S1) + decision 23.
- **Loader and stage rules the form can break** (GA1 §2.4, 13.10): X2, X3, X6, X12, X14; X13 under
  Legacy; the adopt-form rules X15–X18 and S3a (a Watson adopt form with a non-Watson source); X20
  (all sets are joints with a face-surface family); X25 / X34 (planar window below 90 while direct
  toppling is on); X35; S6a (one set id in both family lists). Each uses the loader's own message
  where one exists. The loader's message is always the final word.
- **Run unattended** (decision 24); the batch K-means check stays.
- **Warnings** (never refusals): reference point farther than 10× the cloud extent from its bounding
  box, or inside it, or a near-zero direction; `.laz` without a laspy backend; point count with the
  memory note of decision 19 and the one-click "Stop after 04_edges"; GMM on a big cloud; the Legacy
  preset.

---

## 2. The shell — engine-neutral additions

Each is an amendment to `docs/architecture.md`; each has its own session and tests; none contains a
geohazard word.

### 2.1 A6 — Driven mode (size L; GA1 §10.2 row 1, §4, §7)

Manifest: an action may declare `prompts: <file>`; with it the action runs in driven mode instead
of the console window. Third launch path: `QProcess`, separate channels, stdin open, child
environment `PYTHONIOENCODING=utf-8` and `PYTHONUNBUFFERED=1`. A reader keeps the unterminated tail
of stdout; a question = tail that contains an entry's anchor and has been quiet for `settle_ms`.
Entry modes: `auto` (send the constant answer), `check` and `decision` (open the prompt panel),
with an optional `auto_if_param` (a run option that turns a `check` into `auto`). An unterminated
tail that ends like a prompt and matches no entry opens the **unknown-question** view (console +
free text). stderr is logged as `[stderr]` and its text kept as the failure text, shown unchanged on
a non-zero exit. Cancel = tree kill, recorded CANCELLED. Every answer is appended to
`<run_dir>/prompt_log.jsonl`. Two entries with the same anchor are allowed only when identical.
Acceptance: a console run and a driven run with the same answers give the same stage fingerprints.

### 2.2 A7 — Prompt panel (size L; GA1 §10.2 rows 2–4)

One widget configured by the prompt entry, two layouts:

- **check**: the console lines since the previous question, the answers as buttons / typed fields,
  "will send: …", Send.
- **decision**: evidence tabs (figures and tables found by globs, resolved through the run card so
  reused stages are found), an optional `evidence_command` (the engine's adapter writes extra tables
  into `<run_dir>/_evidence/<prompt_id>/` when the panel opens or refreshes) and a `row_fill` map (a
  table row fills answer fields); the answer area; non-terminal answers keep the panel open and
  refresh it. It never pre-selects.

### 2.3 A8 — Progress display (size M; GA1 §10.3)

Manifest `progress:` block (file glob, schema, poll interval, field map, terminal states, stage
list). The job panel shows a bar and three text slots; never estimates time; a missing or partial
file keeps the last display; the exit code alone decides the result; a waiting question overrides
the display. Works with the console launch too.

### 2.4 A9 — Result views and captions (size M + S; GA1 §10.2 rows 7–9)

Double-click on a result opens it inside LithoCloud: PNG viewer (fit / 100 % / zoom / open
externally), CSV grid (sortable, read-only, "empty table" for a 0-byte file), JSON / text record
view, status badge. Manifest outputs gain optional `label`, `caption` and `first: true`; the caption
is shown above the view and in the result list tooltip; results marked `first` are listed at the
top of a finished run. Point clouds keep "Open in CloudCompare"; no cloud is loaded into the UI.

### 2.5 A10 — Field types (size M; GA1 §10.2 rows 10–11)

`record_list` (columns with per-column type and bounds, a column may be optional; Add / Remove /
Move; JSON round trip) and `number_tuple` (`count` 2 or 3, per-box labels, optional Browse that
reads the first numeric tuple of a small text file; empty boxes = null). Used by the family lists,
the excluded sets, the reference point and the global face override; until then those stay text
fields.

### 2.6 A11 — Pre-flight, config view, export / import (size M; GA1 §10.2 rows 12–13)

Manifest `preflight:` and `import_config:` command templates. Run → the engine's pre-flight writes
`preflight.json {ok, errors, warnings[{text, fix?}], config, notes}`; errors stop; warnings offer
*Run anyway* / *Cancel* and one-click fixes; the *Config* tab shows the exact JSON read-only;
*Export…* copies those bytes; *Import…* returns form values or the engine's own refusal text.

### 2.7 A12 — User presets (size M; GA1 §10.4)

Replaced by `docs/specs/shell-user-presets.md` (session V13, done 2026-11-27; architecture §28).

"Save as preset…" / "Delete" beside the Preset row; stored in
`<workspace>/presets/<engine>/<action>.json` as full snapshots with `based_on`; listed after the
engine's presets; a user preset that no longer validates is listed disabled with the reason and
never blocks Run; the run record gains `preset_origin` and `preset_based_on`.

---

## 3. Sessions (one module each; plug sessions touch no `app/` file, shell sessions no `engines/` file)

The first three make the whole new engine usable in the console window; the rest move it into the
UI.

| # | area | deliverable | needs |
|---|---|---|---|
| **V1** | plug | Generated form: `form_overlay.json`, the generator on EI, runtime gate; all new fields (`fit_on`, all sets are joints, overhang tolerance, slope-face control + face override, set probability, direct toppling, stereonets, every Advanced key); presets re-read (decisions 5–7); write rules of §1.2; both preset tests green again | — |
| **V2** | plug | Subprocess launch and exit mapping (§1.5); `progress.py` removed; `stereonets` action; registration of §1.10; wording paragraph and engine name (§1.11); pyproj in `environment.yml` | V1 |
| **V3** | plug | Redo rule R1–R5 (§1.9) and the pre-launch checks (§1.12) | V2 |
| **V4** | shell | A9 result views and captions | — |
| **V5** | shell | A8 progress display | — |
| **V6** | plug | Manifest `progress:` block, output labels / captions / `first` (W1–W8 beside results) | V4, V5 |
| **V7** | shell | A10 field types | — |
| **V8** | shell | A11 pre-flight, config view, export / import | — |
| **V9** | plug | Pre-flight and import commands; the new field types in the form | V7, V8 |
| **V10** | shell | A6 driven mode | — |
| **V11** | shell | A7 prompt panel (check + decision layouts) | V4, V10 |
| **V12** | plug | Generated `prompts_run.json`, the `evidence` command (K table), both actions switched to driven mode; smoke runs on the fixtures; console-vs-driven fingerprint equivalence | V10, V11 |
| **L1** | shell | A14 live results (`live_outputs:`; the running run's results listed and opened before they are registered; incomplete runs) - spec `shell-live-results-question-look.md` §1 | V4 |
| **L2** | shell | A15 the look of the question panel (cards, the send bar, `"role": "stop"`, the state colours) - same spec §2 | V11 |
| **L3** | plug | Live results and stop answers on geohazard (1.10.0): `live_outputs` on run and redo_stage, the adapter's live file (the method folders while 03 waits), `"role": "stop"` from EI through the overlay - same spec §3 | L1, L2, V12 |
| **V13** | shell | A12 user presets (Save as preset… / Delete… in the Preset row, kept in `<workspace>/presets/<engine>/<action>.json`; every engine side gets the base engine preset) - spec `shell-user-presets.md`; done 2026-11-27 | — |

Each session ends with the usual report, which Mohammad pastes into the design chat for review
before the next one starts.

---

## 4. Tests and fixtures

- **Drift tests (plug):** every path the adapter and the overlay use exists in EI; schema gate;
  EI's `examples.valid` / `invalid` as vectors for the list and record fields; the probe of every
  mirrored cross-field rule is refused before launch; generated files byte-identical to the
  generator's output.
- **Preset tests:** the two equivalence tests against the example files at the checked-out pipeline;
  the strict loader accepts every preset and the working set.
- **Slope face:** Global builds exactly the two values; on wall75 the Global run's verdicts equal
  the Local run's `_global` columns (the check of GA2 E2–E3, kept as a sibling-dependent test).
- **Driven mode (shell):** a fake engine printing EI's prompt templates (partial lines, the
  unguarded and single-shot questions, a refusal on stderr, a traceback) drives the reader, the
  three modes, the unknown-question view, cancel and the failure text.
- **Fixtures** (built at test time from the pipeline's own generators, read-only; GA1 §11.8, GA2
  E.0): Columns (widest output coverage, F-3 non-zero), wall75 (supplied normals, edges, the role
  question, Local ≠ Global), wall93 (the `overhang_as_vertical` status), multi-facet and its LAS
  twin (every 01 / 02 question), four-family (three methods, the joint-set review). No wall runs
  from this project.
- Sibling-dependent tests are skipped, never failed, when `../geohazard-pipeline` is absent.

---

## 5. What is not in this spec

Embedded 3D viewer and picking the reference point in 3D (architecture D3); a merged "hazard index"
of any kind (excluded by W6); changing any pipeline file; "both slope-face choices in one run" (the
engine has none; use the redo action).

## 6. Findings for the pipeline project (reported, not fixed here)

From GA1 §8.6, §9b.5, §13.14 and GA2 §A.3, N7: EI lists no face-status vocabulary; a Global-by-choice
run is recorded as a fallback of every item and the set-level toppling label does not say "global";
the set-probability and direct-toppling qualifiers (W4, W5) and the convex / concave readings (W1–W3)
are missing from EI and from the output records; the no-hazard-index and never-safe phrases (W6, W7)
are stated only in code, MANUAL or README; `random_seed` and `stereonet.dpi` meanings omit stages
that read them; three refusals are undocumented in `cli.refusals`; no computed stage checks that the
04 it reads was built on the 03 it resolves; the `ADOPTION_RULE` text disagrees with what Enter on an
automatic model records; psutil feeds only the 06 memory record; pyproj is not listed in
`environment`; `HOW_TO_RUN` documents Anaconda base only.

---

**Approval requested on:** the decision ledger (§0.2, in particular 5 and 7), the plug design (§1),
the shell additions (§2), and the session order (§3).
