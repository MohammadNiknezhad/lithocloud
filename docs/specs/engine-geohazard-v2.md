# engine-geohazard v2 — specification (Step 2, for approval)

**Status: DRAFT for Mohammad's approval — no implementation before sign-off (Rule 2).**
Written 2026-11-08 from the Step 1 gap analysis (`docs/specs/geohazard-v2-gap-analysis.md`, read-only,
against `../geohazard-pipeline` at `dd806ff`) and Mohammad's answers to its §13 open decisions
(ledger in §0.2). Supersedes `docs/specs/engine-geohazard.md` (v1, written for the pre-audit
pipeline `ab18f61`). Follows `docs/architecture.md` v1.0 + A1/A2 and the conventions of
`engine-ricp-v2.md` / `engine-ricp-project.md`.

Rule 1 (restated): **the adapter adapts to the pipeline.** Nothing in `../geohazard-pipeline` is
modified from this project. Everything below cites that repo at `dd806ff`; a later pipeline change goes
through its own audit protocol and then through a new gap check here.

---

## 0. Summary and decisions

### 0.1 What v2 does, in one paragraph

LithoCloud runs the audited geohazard pipeline as a subprocess (`python -u -m geohazard_pipeline.main`)
over pipes and **drives the pipeline's own console prompts** (Option A): routine prompts (column
mapping, spacing, CRS, radius, normals, invert, friction, density radius) are answered mechanically
with the engine's own proposal; the two human decisions — stage-03 joint-set adoption and stage-05
set roles — are shown as **decision panels** that display the evidence the pipeline already writes
(criteria plots, stereonets, the K table, the candidate-set table) and translate clicks into the
pipeline's prompt grammar. The settings panel **is** the config: the adapter builds the strict JSON
from the form (never by hand), records it in the run folder, and the shell can show, export and
import it. Two presets, "Audited (default)" and "Legacy reproduction (Aug 2026)", come from
Mohammad's own example files and are recorded in provenance. The shell gains only engine-agnostic
features (driven interactive mode, a generic prompt panel, presets, two field types, pre-flight
warnings); all geohazard knowledge stays in `engines/geohazard/`.

### 0.2 Decision ledger (gap analysis §13 → Mohammad, 2026-11-08)

| # | decision | outcome |
|---|---|---|
| 1 | Option A or B | **A** — drive the pipeline's prompts over pipes, `python -u`. B is impossible for stage 03 (fails closed before the evidence is written). The `--resume --redo 05_stereonet --yes` loop stays as the fallback for roles (Advanced). |
| 2 | Interpreter | **stay on rockslope; add `psutil` to `environment.yml`** (approved per CLAUDE.md rule 7). No per-engine interpreter. |
| 3 | `exclude_sets` empty | **send `[-1]`** (exclude nothing, recorded). A separate tick *Also ask about exclusion* sends `[]` so the roles panel offers `x`. |
| 4 | Presets | **shell feature** (per-action `presets.json`, selector, preset name in the run manifest). |
| 5 | Keep `--yes` | **yes, in Advanced** (`batch_yes`), for batch reruns with `adopt` and the family lists filled. Driven mode is the default. |
| 6 | Ship the four-family synthetic cloud in `data_samples/` | **declined.** The smoke test builds it at test time from the sibling repo's own test module (§2.9). |
| 7 | Friction default | **34.0°**, as a *preset* value — the Audited preset equals `configs/default_example.json` field for field. |
| 8 | Reference point entry | **`xyz_point` field (three numbers + Browse) now**; true picking waits for the v2 viewer; the 10× extent check **warns, never refuses**. |
| 9 | Redo | **one `redo_stage` action** with a stage-aware pre-flight warning (§2.7). |
| 10 | Memory guard | **warn only, never refuse.** Pre-flight shows the point count and the docs' own numbers; the operator decides (and may choose `to_stage = 04_edges`). |
| 11 | Legacy preset and `use_input_normals` | preset leaves it to the form (default `false`); the preset warning says "set *Use the cloud's own normals* for the published walls". |
| 12 | Config record Export / Import | **yes** (Preview / Export / Import buttons, §1.4). |
| 13 | Register the labelled clouds | **declined — none registered.** They stay in the run folder on disk; the run log prints their paths. |
| 14 | Fix the current plug first | **yes — v2 commit 1, plug only** (§2.1), so the engine runs again under the console path before any shell work. |

### 0.3 Boundaries

| lives in the **shell** (`app/lithocloud/`) | lives in the **plug** (`engines/geohazard/`) |
|---|---|
| driven interactive mode: pipes, `-u`, anchor matching, auto answers, generic prompt panel, unexpected-prompt fallback, cancel, stderr capture | the prompt list (`prompts_run.json`): anchors, which are auto-answered and with what, which open a panel, the panel's evidence globs and answer buttons |
| presets: `presets.json` loader, selector, manifest field | the two preset files' values (transcribed from the pipeline's examples) |
| field types `record_list`, `xyz_point` | which params use them and their bounds |
| pre-flight hook: runs the engine's declared pre-flight command, shows warnings in a dialog (Run anyway / Cancel), shows/exports the returned config, imports a JSON through the engine's import command | pre-flight logic: build the config, reference-point check, point-count warning, redo diff against the chain's `config_used.json`; import logic: JSON → form values with the strict loader's own refusals |
| artifact registration from `outputs.json` (unchanged) | which files are registered under which key (§2.8) |

Science stays out of the shell: the shell never parses `per_k.csv`, never knows what "valid K" means,
and never chooses anything. It displays what the pipeline printed and wrote and sends what the
operator clicked.

---

## Part 1 — Shell changes (engine-agnostic)

### 1.1 Driven interactive mode (gap §11.1, size L)

**Manifest (additive, schema v1 kept).** An action may declare `prompts: <file>` (a JSON file beside
`engine.yaml`). When present, `interactive` must be `true` and the shell runs the action in *driven*
mode instead of the detached console. Actions without `prompts` behave exactly as today (console
window or background `QProcess`). `manifest.py` validates: file exists, schema 1, anchors unique and
non-empty.

**`prompts_<action>.json` schema v1**

```json
{
  "schema": 1,
  "prompt_tail": [": ", "] "],
  "settle_ms": 1500,
  "prompts": [
    {"id": "mapping", "anchor": "Accept mapping?", "mode": "auto", "answer": "y"},
    {"id": "review", "anchor": "[enter = accept | k N", "mode": "panel",
     "title": "Joint-set adoption (stage 03)",
     "header_regex": null,
     "evidence": {"figures": ["**/03_facets/joint_sets/*/criteria_*.png",
                              "**/03_facets/joint_sets/*/stereonet_*.png"],
                  "tables":  ["**/03_facets/joint_sets/*/per_k.csv", "..."]},
     "answers": [
       {"label": "Adopt a method's fit at K", "template": "{method} {K}",
        "fields": [{"key": "method", "type": "choice", "choices": ["watson", "spherical_kmeans", "gmm"]},
                   {"key": "K", "type": "int", "min": 1}]},
       {"label": "Keep the model shown", "template": ""},
       {"label": "Accept the selected valid K", "template": "accept"},
       {"label": "Refit with N sets", "template": "k {N}", "fields": [{"key": "N", "type": "int", "min": 1}]},
       {"label": "Merge sets", "template": "m {ids}", "fields": [{"key": "ids", "type": "int_list", "min_items": 2}]},
       {"label": "Undo", "template": "u", "terminal": false}
     ]}
  ]
}
```

Field semantics: `anchor` = a substring matched against the **current partial line** (prompts end in
`: ` or `] ` without a newline; the reader keeps the unterminated tail of stdout and tests it on every
chunk). `mode: auto` → the shell writes `answer + "\n"` at once and logs `[auto] <anchor> → <answer>`.
`mode: panel` → the shell opens the generic prompt panel (§1.2) and writes the composed answer when the
operator confirms. `header_regex` (optional, named groups) is applied to the prompt line to fill the
panel header (e.g. the candidate set id and its angle). `answers[].enabled_when` (optional substring)
greys an answer unless the prompt text contains it (used for `x = exclude`). `terminal: false` marks
answers after which the same prompt will return (undo/refit/merge); the panel stays open and refreshes
its console pane. `settle_ms`: if the unterminated tail ends with a `prompt_tail` and no anchor matched
for `settle_ms`, the shell opens the **unexpected-prompt panel** — the tail text, the last 40 console
lines, a free-text answer and Cancel — so a prompt added to the pipeline later can never hang a run
silently.

**Process plumbing (`job_runner.py`, third launch path).** `QProcess`, `SeparateChannels`, stdin kept
open; the rendered command with `-u` comes from the manifest as today (`{python}` = `sys.executable`,
decision D2). stdout feeds the console pane and the anchor matcher; stderr is appended to the log
tagged `[stderr]` and its last block is kept as the **failure text**. On a non-zero exit the job panel
shows that text (the pipeline's `SystemExit` messages are its fail-closed explanations) in addition to
`adapter_error.txt` when present. The pipeline's own `unusable answer ...` lines are shown in the
panel's console pane; the re-asked prompt matches the same anchor and the panel simply stays open.
Cancel = close stdin, then the existing tree-kill; status CANCELLED as today.

**Answer validation before writing.** Panel fields are typed (`int`, `float`, `choice`, `int_list`,
`text`) with bounds; the shell writes only a fully filled template. Auto answers are constants from
the prompts file. This keeps the pipeline's "3 unusable answers → SystemExit" rule from ever being
reached by the UI.

**Record.** The shell appends every answer to `<run_dir>/prompt_log.jsonl` (`{t, prompt_id, anchor,
mode, answer}`) and registers it as a `report` artifact (`prompt_log`). The pipeline records the
decisions themselves in its own manifest; this log is the UI-side trace.

### 1.2 Generic prompt panel (gap §11.2, size L)

One widget class, configured entirely by the prompt entry; no engine import.

- **Console pane**: the stdout text printed since the previous prompt (the pipeline prints its method
  table, the per-method summary, the figure paths and the set table right before the review prompt;
  the candidate-set table before each role question). Monospace, read-only, auto-scrolled to the
  prompt line.
- **Evidence tabs**: one tab per file matched by the `figures` globs (PNG viewer: fit / 100% / zoom,
  Open externally) and one per `tables` glob match (CSV grid, sortable, no interpretation). Globs are
  resolved under the **studio run folder** with `**` (the native run is nested there). Tabs are
  labelled by the file's parent folder + name (`watson / criteria_watson.png`). Files that do not
  exist yet are simply absent; the panel re-globs when it refreshes after a non-terminal answer.
- **Answer area**: one button per `answers[]` entry with its fields inline; the composed answer is
  shown verbatim ("will send: `watson 4`") before *Send*. `enabled_when` and `terminal` as in §1.1.
- **Header**: `title` and the `header_regex` groups, if any.
- The panel never pre-selects anything (DECISION_J2 addendum 2026-11-06: the UI may show the
  criteria's suggestions, never auto-select K). The pipeline's `*` / `(selected)` marks are visible in
  the console pane as printed.

Three panels in the geohazard prompts file use this one class: adoption (review), adoption
confirmation (`s`/`b`/`q`), roles (`j`/`f`/`u`[/`x`]) and the role justification (free text, Enter =
none). The free-text `text` field type also serves the justification prompt.

### 1.3 Presets (gap §10, §11.3, size M)

- `presets_<action>.json` beside the params file, declared in the manifest as `presets: <file>`:
  `{"schema": 1, "default": "<name>", "presets": {"<name>": {"label", "warning" (optional),
  "values": {param_key: value}}}}`. Values must be keys of the action's params file; the loader
  refuses unknown keys.
- Engine panel: a *Preset* combo above the form; choosing one applies `values` through the existing
  `set_values` (hidden fields keep values, A2) and shows `warning` as a one-line amber note under the
  combo. Editing any field after that leaves the combo on the preset name but shows "(modified)".
- Provenance: `preset` (name) and `preset_modified` (bool) are written into the run `manifest.json`
  and appended to the run tag (`<engine>_<action>` folders become `..._geohazard_run_audited`).
- A param may carry `"visible_when": {"field": "preset", "in": [...]}` because `preset` is exposed
  to the form as a virtual read-only field; this is how the legacy-only block appears only under the
  Legacy preset.

### 1.4 Pre-flight, preview, export, import (gap §9.3, §11.7-9, §10; size S-M)

Engine-agnostic hook; all logic in the adapter.

- Manifest, per action (optional): `preflight: <command template>` and `import_config: <command
  template>`, rendered like `run.command` (same placeholders plus `{json_file}` for import).
- **Run** with `preflight` declared: the shell writes `params.json`, runs the pre-flight command
  synchronously (timeout 60 s, spinner), and reads `<run_dir>/preflight.json`:
  `{"ok": bool, "warnings": [str], "errors": [str], "config": {...}, "notes": [str]}`. Errors →
  a dialog, no run. Warnings → a dialog listing them with *Run anyway* / *Cancel*. `config` → shown
  read-only in a *Config* tab of the engine panel (the exact JSON the run will receive).
- **Preview config** button = pre-flight without launching (into a temporary folder); **Export…**
  saves that JSON where the operator chooses. **Import…** picks a JSON file, runs `import_config`,
  and applies the returned `{"values": {...}}` through `set_values`; a returned `{"error": str}` is
  shown verbatim (the adapter passes the strict loader's own wording through).
- Nothing here is geohazard-specific; ricp and tlsphoto may adopt the hook later.

### 1.5 Field types (gap §11.4-5, size M)

Params schema stays v2; two new `type` values, both with JSON round trip through `set_values`:

- `record_list`: `"columns": [{"key", "label", "type": int|float, "min", "max", "max_exclusive"?}]`;
  a small table with Add / Remove / Move; value = list of dicts; empty list allowed. Per-cell bounds
  validated like scalar fields. (Generalises the pending `indexed_xyz_list` of the ricp 0.5.0 shell
  work; that work is not blocked by this.)
- `xyz_point`: three float spin boxes (`E`, `N`, `Z`, 3 decimals, unbounded) + *Browse…* that reads the
  first numeric triple of a small text file (first 64 KB; `,`/`;`/whitespace separated; header lines
  skipped). Value = `[x, y, z]` or `null` when any box is empty. A `required_when` is not added: the
  adapter's pre-flight refuses an empty point with its own message.

### 1.6 Out of scope for the shell in v2

Embedded 3D picking of the reference point (viewer, D3 → v2 viewer); parsing panel answers back into
form values ("save roles into the form") — the pipeline prints the declaration entry line, the
operator can copy it, and an *Import roles from a run* button is backlog; per-engine interpreter
(decision 2).

---

## Part 2 — The geohazard plug (`engines/geohazard/`)

### 2.1 Commit 1 — fix the current plug (decision 14; plug only, console path kept)

Minimal change so the engine runs again at `dd806ff` with the existing shell:

- `_CONFIG_MAP`: `stereonet.display_friction_deg` → `kinematics.friction_deg`;
  `stereonet.min_chain_length_m` → `edges.min_chain_length_m`; `facets.joint_set_max_k` →
  `joint_sets.k_max`; `facets.joint_set_fixed_k` → `joint_sets.fixed_k` **+ `joint_sets.k_mode =
  "fixed"`, omitted entirely when empty**; drop `hazard.friction_sweep_deg`,
  `hazard.toppling_phi_deg` (legacy-only; break every default 06).
- `stereonet.exclude_sets`: the old space-separated-ints field is removed; a hidden constant `[-1]`
  is sent (records a decision the pipeline requires; `[]` would make `--yes` stop).
- New fields: `reference_mode` (choice `reference_point` / `direction`), `reference_xyz` (plain
  `str` "E N Z" in commit 1 — `xyz_point` arrives with §1.5), `adopt` (str, Advanced; empty = omitted).
- Never write `assume_yes`. `--yes` only from the `batch_yes` checkbox (its help corrected per gap §3.4).
- `collect_outputs`: drop the vanished `sector_kinematics.csv`; add `resolved_run.json`,
  `config_used.json` (report). Full registration waits for §2.8.
- Tests: config-building unit tests; a sibling-dependent test (skipped when `../geohazard-pipeline`
  is absent) that feeds every built config to the pipeline's own strict loader
  (`geohazard_pipeline.config` imported read-only) and asserts it is accepted without WARNING lines.
- Equivalence protocol (CLAUDE.md): not applicable — the engine changed, not the shell; the report
  lists each removed/renamed key with its gap-analysis citation.

### 2.2 `engine.yaml` v2

```yaml
id: geohazard
name: Geohazard (facets · joint sets · edges · kinematics · hazard)
version: 2.0.0            # pipeline: ../geohazard-pipeline @ dd806ff (recorded in the run manifest)
actions:
  - id: run
    label: Run the pipeline
    interactive: true
    prompts: prompts_run.json
    presets: presets_run.json
    preflight: "{python} {adapter} preflight run {params_file} {run_dir} {input:cloud}"
    import_config: "{python} {adapter} import_config {json_file} {run_dir}"
    inputs:  [{key: cloud, type: pointcloud}]
    outputs: (§2.8)
    params: params_run.json
  - id: redo_stage
    label: Redo from a stage (resume an earlier run)
    interactive: true
    prompts: prompts_run.json
    presets: presets_run.json
    preflight: "{python} {adapter} preflight redo_stage {params_file} {run_dir} {input:previous_run}"
    import_config: "{python} {adapter} import_config {json_file} {run_dir}"
    inputs:  [{key: previous_run, type: report}]   # the run_card artifact of an earlier run
    outputs: (§2.8)
    params: params_redo.json                        # = params_run.json + from_stage first
run:
  command: "{python} {adapter} {action} {params_file} {run_dir} {input:cloud} {input:previous_run}"
  cwd: engines/geohazard
```

(`{adapter}` is written as the existing relative path form used by the other engines; the exact
placeholder spelling follows `manifest.py` as it is.) The adapter spawns the pipeline as
`[sys.executable, "-u", "-m", "geohazard_pipeline.main", <cloud>, "--config", <run_dir>/config_overrides.json,
"--runs-dir", <run_dir>, "--to", <to_stage>, "--tag", <preset>_<HHMMSS>[, "--resume", <native>, "--redo", <stage>][, "--yes"]]`
with `cwd = Path(__file__).resolve().parents[3] / "geohazard-pipeline"`, inheriting stdin/stdout/stderr
from the shell's pipes (the adapter is a thin pass-through; it does not read the pipes itself). The
pipeline's git commit is read with `git rev-parse HEAD` in that cwd (never fatal) and written to
`<run_dir>/engine_version.json` (`{"engine": "geohazard", "pipeline_commit", "dirty"}`), registered
as a report — the same backlog item as ricp's.

### 2.3 Form (`params_run.json`, A2 grouping) — frequently used

Exactly gap-analysis §9.1 with the decisions applied. *preset* = value supplied by the Audited preset.

| key | type | default | config | notes |
|---|---|---|---|---|
| `to_stage` | choice of the six stages | `06_hazard` | `--to` | label hint on 04: "stop here for a wall; resume to 06 later" |
| `reference_mode` | choice `reference_point` / `direction` / `legacy_up` | `reference_point` | `orientation.reference` | `legacy_up` visible only under the Legacy preset (sends `"legacy_up"` + `allow_legacy_up` + `allow_unverified_outward`, which the Legacy preset carries) |
| `reference_xyz` | `xyz_point` + Browse | empty | `{"reference_point": [E,N,Z]}` or `{"direction": [dx,dy,dz]}` | pre-flight refuses empty: "Fill the reference point (a scanner or UAV position on the free side of the face)"; 10× extent, inside-the-box and near-zero-direction **warnings** (gap §9.3) |
| `use_input_normals` | bool | `false` *preset* | `facets.use_input_normals` | label "Use the cloud's own normals (Nx, Ny, Nz) — signs are verified" |
| `method_watson`, `method_spherical_kmeans`, `method_gmm` | bool ×3 | true / false / false | `joint_sets.methods` (ticked, in `JOINT_SET_METHODS` order) | pre-flight error if none ticked; gmm help "fits every K twice; hours on a wall" |
| `k_mode` | choice `auto` / `fixed` | `auto` | `joint_sets.k_mode` | |
| `fixed_k` | int ≥ 1 | 3 | `joint_sets.fixed_k` | `visible_when k_mode in [fixed]`; omitted under auto |
| `crit_silhouette`, `crit_elbow`, `crit_ch`, `crit_bootstrap` | bool ×4 | true/true/true/false | `joint_sets.criteria` | bootstrap label "slow — doubles stage 03"; at least one |
| `min_chain_length_m` | float ≥ 0 | 0.4 *preset* | `edges.min_chain_length_m` | |
| `cat_jj … cat_uu` | bool ×6 | all true *preset* | `stereonet.wedge_edge_categories` (full names) | the three `*-unresolved` boxes hidden under Legacy (refused there) |
| `exclude_sets` | `record_list` {id ≥ 0, dip [0,90], dip_direction [0,360), tolerance_deg (0,90]} | `[]` | `stereonet.exclude_sets` | **empty → `[-1]`** (decision 3); non-empty → the entries |
| `ask_exclusion` | bool | false | sends `[]` instead of `[-1]` when `exclude_sets` is empty | label "Also ask about exclusion at the roles panel (adds x = exclude)"; `visible_when batch_yes in [false]` |
| `friction_deg` | float (0, 90) | **34.0 *preset*** | `kinematics.friction_deg` | decision 7; engine default 30 shown in help |

### 2.4 Form — Advanced (collapsed)

Gap-analysis §9.2 verbatim, with: `declared_joint_families` / `face_surface_families` as
`record_list` (same columns as `exclude_sets`), `adopt` as `str` (help: `selected_valid`, `{"K": N}`
or `{"method": m, "K": N}`; empty = omitted), `batch_yes` with the corrected help (gap §3.4), the
eight waivers each with its plain-language warning, and the **legacy-only block** shown read-only
under the Legacy preset only (its values come from the preset; never sent under Audited). Two
corrections to §9.2 for implementability: `kmeans_*` fields are shown always (no chained visibility;
A2 has one controller per field); `downstream_source` is validated at pre-flight ("must be one of
the ticked methods") rather than by visibility.

Params file version 2; every field has `help`; the adapter writes **only** keys whose field is
non-empty or whose preset value exists — an empty field means "engine default" (A2), except the
decision-carrying keys that are always written: `orientation.reference`, `stereonet.exclude_sets`,
`stereonet.wedge_edge_categories` (Audited only), `joint_sets.methods`, `joint_sets.k_mode`.

### 2.5 Presets (`presets_run.json`)

Transcribed from `configs/default_example.json` and `configs/legacy_reproduction.json` at `dd806ff`
(gap §2.13), source commit noted in the file:

- `audited` — label "Audited (default)"; values: `use_input_normals false`, `min_chain_length_m 0.4`,
  the six categories true, `exclude_sets []` (→ `[-1]`), `friction_deg 34.0`, families `[]`,
  `adopt ""`. `orientation.reference` is left to the form.
- `legacy_aug2026` — label "Legacy reproduction (Aug 2026)"; warning "Reproduces the August 2026
  results; not for new analyses. For the published walls also tick *Use the cloud's own normals*."
  Values: `reference_mode legacy_up`, `adopt selected_valid`, `friction_deg 34.0`,
  `min_chain_length_m 0.4`, `exclude_sets []` (→ `[-1]`), the legacy block (`facets.growth_order
  legacy`, `joint_sets.em_mode legacy_single_start`, `edges.legacy_mode`, `kinematics.legacy_mode`,
  `hazard.legacy_mode`, `stereonet.min_chain_length_m 0.4`) with their five waivers +
  `allow_legacy_up` + `allow_unverified_outward`. The Legacy preset never sends the six categories or
  the family lists (refused in legacy mode).

### 2.6 Prompts (`prompts_run.json`) — every anchor from gap §3.1

| id | anchor | mode | answer / panel |
|---|---|---|---|
| mapping | `Accept mapping?` | auto | `y` (pre-flight already checked the header; a wrong mapping is visible in the console pane) |
| mapping_edit | `  index for ` | auto | `` (keep) — unreachable after `y`; listed for completeness |
| spacing | `Use s = ` | auto | `` (median) |
| spacing_confirm | `Confirm this out-of-band spacing?` | auto | `` (unreachable) |
| crs_trust | `Trust this CRS` | auto | `y` |
| projected | `Confirm the cloud is projected` | auto | `y` |
| frame_menu | `choice: ` | **panel** | title "Grid north could not be verified (stage 02)"; answers: `1` "+Y IS north (I am sure)", `3` "Stop" (and `2` + angle field → the next anchor). Not auto: this is an orientation decision. |
| frame_angle | `angle (deg, clockwise` | panel | one `float` field |
| radius | `Use this radius?` | auto | `` |
| normals | `Which normals?` | auto | `u` when `use_input_normals` is ticked, else `c` (the adapter writes the prompts file per run with the right constant — see note) |
| invert | `Invert ALL normals?` | auto | `n` |
| review | `[enter = accept \| k N` | panel | §1.1 example (adoption); evidence globs for the three method folders + `comparison.csv` |
| confirm | `[s = save and continue` | panel | "Save and continue" `s` / "Back to the review" `b` / "Quit — nothing saved" `q` |
| legacy_radius | `normal radius used by 03_facets` | panel | float field or Stop (never on a dd806ff 03) |
| face | `Adopt [1] ` | auto | `` (accept the proposal) |
| role | `): role? [` | panel | title "Set role (stage 05)"; `header_regex` captures `sid`, `dip`, `dipdir`, `angle`; answers `j` "Joint family", `f` "Face surface", `u` "Leave unresolved", `x` "Exclude" (`enabled_when: "x = exclude"`); evidence tables `**/03_facets/joint_sets.csv`, figures `**/03_facets/joint_sets/*/stereonet_*.png` |
| justification | `Justification for set ` | panel | one `text` field, Enter = none |
| friction | `Friction angle phi` | auto | `` (the config value) |
| legacy_exclude / legacy_minlen / legacy_cats | `Exclude which sets`, `Use this minimum length?`, `Categories for the kinematic analysis?` | auto | `` (suggestion) — legacy preset only |
| density_radius | `  Radius? [` | auto | `` |

Note on the `normals` answer: auto answers are constants in the prompts file, so the adapter writes a
per-run copy `<run_dir>/prompts_resolved.json` with `u`/`c` filled from the form, and the shell is
told to read the per-run copy when it exists (manifest key unchanged; the shell checks
`<run_dir>/prompts_resolved.json` first). This is the only prompt whose mechanical answer depends on a
form value.

### 2.7 Adapter behaviour

- **`preflight run`**: builds the config (§2.3-2.5), validates with the plug's own rules (methods
  non-empty, `downstream_source` ticked, reference filled, criteria non-empty) and returns
  `preflight.json` with: the config; **warnings** — reference point farther than 10× the cloud extent
  from the LAS/LAZ header bbox (text clouds: first 10 000 rows) with the pipeline docs' sentence about
  `[0, 0, 0]`; point inside the bbox; near-zero direction; **point count** above 5 M: "N points. The
  pipeline docs report 26-40 GB for 9.6-11.7 M points at stages 04-05 (this machine: X GB). Consider
  *Stop at 04_edges* and resume later." (warn only, decision 10); `gmm` ticked on > 1 M points
  ("hours"); `batch_yes` without `adopt`/families ("the run will stop at the first decision"); legacy
  preset chosen ("not for new analyses").
- **`preflight redo_stage`**: resolves the native run from the picked `run_card` artifact
  (`resolved_run.json` → its folder), reads `manifest.json` `input_file` and the chain's
  `config_used.json`, builds the new config, and warns for every changed key belonging to a stage
  **before** `from_stage` ("`facets.rg_angle_deg` changed but stage 03 is reused — the change is
  ignored unless you redo from 03_facets"; key→stage map kept in the adapter, gap §2). Warns when the
  chain's 03 has no adopted model and `adopt` is empty (the pipeline will stop with its own message —
  the adapter never invents an adoption). Carries `adopt` and the family lists from the form into the
  redo config (they are read from THIS invocation's `config_used.json`, gap §6).
- **`run` / `redo_stage`**: writes `config_overrides.json` and `prompts_resolved.json`, spawns the
  pipeline (§2.2) with a unique tag, waits, then `collect_outputs`. Exit mapping: pipeline exit 0 →
  DONE; `SystemExit` texts for `q` at the confirmation (`quit at the joint-set adoption
  confirmation`) and `stopped: orientation unresolved` → `adapter_cancelled.txt` (CANCELLED, operator
  stop); any other non-zero → `adapter_error.txt` = the last stderr block (FAILED). The adapter
  echoes the pipeline's `NOTICE: NOT reusing` lines and lists borrowed stages (`stages.<st>.source_run`
  from `resolved_run.json`) at the end of the log.
- **`import_config`**: loads the JSON, feeds it to the pipeline's strict loader
  (`geohazard_pipeline.config`, imported read-only from the sibling) and returns `{"error": <its
  message>}` on refusal; on success maps known keys back to form values and lists unmapped keys as
  `notes` ("`convexity.*` has no form field; kept out"). Never modifies the file.
- No in-process pipeline run anywhere (today's `run_geohazard` import path is removed).

### 2.8 Artifacts registered (`outputs.json`), from gap §7

| key | files | type |
|---|---|---|
| `run_card` | `resolved_run.json` (anchor for `redo_stage`) | report |
| `run_manifest`, `config_used`, `engine_version`, `prompt_log` | `manifest.json`, `config_used.json`, `engine_version.json`, `prompt_log.jsonl` | report |
| `stage_reports` | the `<stage>/_DONE.json` present | report |
| `ingest`, `orientation` | `01_ingest/{columns,spacing}.json`; `02_orientation/orientation.json`, `03_facets/outward_orientation.json` | report |
| `facets`, `joint_sets` | `03_facets/facets.csv`; `joint_sets.csv`, `joint_set_membership.csv` | table |
| `joint_set_search` | `03_facets/joint_sets/*/{centres,assignments,per_k,criteria}.csv`, `manifest.json`, `criteria_plot_data.json`, `joint_sets/comparison.csv` | table |
| `joint_set_figures` | `03_facets/joint_sets/*/{stereonet,criteria}_*.png` | figure |
| `edges` | `04_edges/{edges,chains,merge_candidates,degenerate_contacts}.csv` | table |
| `kinematics` | `05_stereonet/{kinematic_summary,kinematics_record,face_orientation}.json` | report |
| `kinematic_tables` | `05_stereonet/{wedge_chains,facet_kinematics,lineations,edges_wedge_feasible,sectors,centreline}.csv` | table |
| `stereonet_figures` | `05_stereonet/*.png` | figure |
| `hazard_tables` | `06_hazard/{grid_cells_face,grid_cells_plan,nodes,edge_lengths,set_spacing}.csv` | table |
| `hazard_maps` | `06_hazard/map_*.png`, `edge_length_distribution.png` | map / figure |
| `layer_guide` | `06_hazard/LAYER_GUIDE.txt` | report |

Not registered (decision 13): the four `labeled_cloud.{las,txt}`, the `.pdf` twins, `point_attrs.npz`.
Missing files are skipped silently (a `--to 04_edges` run has no 05/06); borrowed stages on a redo
register nothing (their files live in the old run) and the log says so.

### 2.9 Tests and smoke runs

- Shell unit tests: a fake engine script that prints the verbatim prompts of gap §3.1 (including
  partial lines without newline, `unusable answer` re-asks and a stderr `SystemExit`) drives the
  anchor matcher, the auto answers, the panel hand-off (headless: scripted answers), the
  unexpected-prompt fallback, cancel and the failure-text capture. Presets, `record_list`,
  `xyz_point` and the pre-flight dialog each get their own tests; existing suites must stay green.
- Plug tests: config building for both presets and both `exclude_sets` paths; the strict-loader
  acceptance test (§2.1); redo diff warnings; `import_config` round trip; output collection on the
  §7 fixture tree. Sibling-dependent tests are skipped, not failed, when the sibling is absent.
- Smoke 1: `tests/data/multi_facet.txt` (sibling repo) to 06, Audited preset, `legacy_up` is **not**
  used — a `direction` reference is tried first and the run documents whether the 0.10 margin passes
  on that corner; expected auto answers mapping/spacing/projected/radius/invert/face/friction/radius,
  one roles panel (set 0) answered `u`; ~50 s.
- Smoke 2: the four-family cloud **generated at test time** into `%TEMP%` by importing
  `tests.test_k2_model_selection.build(FAM4)` from the sibling (read-only; decision 6), computed
  normals with a direction reference; exercises the adoption panel (Watson K = 4), the confirmation
  `s`, the roles panel for every set, and three methods when ticked.
- No wall runs from this project.

---

## Part 3 — Implementation plan (one module per session, Rule 2 + CLAUDE.md)

| session | repo area | deliverable | depends on |
|---|---|---|---|
| G1 | plug | §2.1 fix — engine runs again at `dd806ff` under the console path; `environment.yml` + `psutil` | — |
| G2 | shell | field types `record_list`, `xyz_point` (+ tests) | — |
| G3 | shell | presets loader/selector/manifest field; pre-flight & import hooks; stderr failure text | — |
| G4 | shell | driven mode: third launch path, anchor matcher, auto answers, unexpected-prompt panel, `prompt_log.jsonl`, cancel | — |
| G5 | shell | generic prompt panel (console pane, evidence tabs, answer composer) | G4 |
| G6 | plug | engine.yaml v2, params v2 (both actions), presets file, prompts file, adapter (preflight / import / run / redo / outputs) | G1-G5 |
| G7 | both | smoke 1 + 2, `docs/HOWTO-change-an-engine.md` section on prompts/presets/pre-flight, architecture §17 amendment (driven mode), end-of-project report | G6 |

Each session ends with the usual report; Mohammad pastes it here for review before the next one.
Sessions G2-G5 touch no `engines/*` file; G1 and G6 touch no `app/*` file.

---

## Part 4 — Risks and open points (non-blocking)

- Anchor drift: a future pipeline commit that rewords a prompt turns it into an "unexpected prompt"
  (safe: the run pauses and shows it); the prompts file is then updated through a new gap check.
- rockslope ≠ Anaconda base versions (gap §8): byte-identity with the audit baseline is not claimed;
  `engine_version.json` + `config_used.json` make every run reproducible on its own terms.
- Memory: warn-only means a 10 M-point run to 06 can still exhaust the 16 GB laptop; the warning text
  carries the docs' numbers and the `04_edges` advice.
- `legacy_up` on the multi_facet fixture: smoke 1 may need it if no single direction clears the
  margin on the three-facet corner; the report will say which.

**Approval requested on: §0.2 ledger, §1 shell scope (five items), §2 plug design, §3 session order.**
