# LithoCloud — Architecture Design (v1.0 — approved)

*The project was called **rockslope-studio** until 2026-08-27, when it was renamed to LithoCloud (package `rockslope_studio` → `lithocloud`). Nothing in this design changed with the name; run folders, provenance and manifests written before the rename remain valid and untouched.*

*Approved by Mohammad on 2026-08-26. Implementation follows the session plan in §13. Rule 2 stands permanently: any logic change to existing pipelines requires his separate explicit confirmation, every time.*

---

## 1. Purpose

One light desktop application that hosts all of your point-cloud methods as independent **engines**. You can change, split, or completely rewrite any engine without touching the UI or the other engines. The app runs on your Dell Precision (Windows 11, 16 GB RAM), and all code lives on GitHub.

## 2. Your rules (locked into this design)

1. **No code is generated before your permission.** Design documents first, approval, then implementation.
2. **No logic change without your explicit confirmation** — ever, in any session.
3. **Every restructuring must prove equivalence**: old code and new code run on the same sample data and must produce identical outputs before the old code is retired.
4. **Small sessions, one module each**: every Claude Code session works on exactly one package and never edits files outside it.

## 3. The big picture

Three concepts, strictly separated:

| Concept | What it is | What it must never do |
|---|---|---|
| **Shell** (the app) | PySide6 window: project browser, engine forms, job runner, viewers | Contains **zero** science logic |
| **Engine** | One of your pipelines, wrapped behind a small manifest | Never imports the UI, never calls another engine directly |
| **Artifact** | A result file (+ provenance record) in the project workspace | — |

Engines communicate **only through artifacts**. The shell communicates with engines **only through the manifest and subprocess calls**. This is why swapping an engine can never break anything else.

### Approved dataflow

```mermaid
flowchart LR
    TLS[/"TLS scan (FARO)"/] --> ING
    UAV[/"UAV photogrammetry (Mavic 3T)"/] --> ING
    LID[/"UAV LiDAR (L1)"/] --> ING
    ING(["INGEST"]) --> CAN["canonical .laz + manifest.json"]
    CAN --> REG(["REGISTRATION<br/>R-ICP or tlsphoto ICP"])
    REG --> RC["registered cloud + transform"]
    RC --> FUS(["FUSION<br/>tlsphoto"])
    CAN --> FUS
    FUS --> FC["fused cloud"]
    CAN --> PRE(["PREPROCESS<br/>vegetation filter, subsample, crop"])
    FC --> PRE
    PRE --> CL["cleaned cloud"]
    CL --> CON(["CONDITION<br/>intensity correction, RF + GMM"])
    CON --> LAB["labelled cloud + report"]
    CL --> GEO(["STRUCTURE & HAZARD<br/>geohazard stages"])
    GEO --> OUT["joint sets, stereonets, hazard maps"]
```

Chains are **not** hard-wired: any engine can take any *compatible* artifact as input (e.g., geohazard can run directly on a raw ingested cloud).

## 4. Project workspace (your conventions, promoted)

A *project* is one site (e.g., Francon, Camillien-Houde). Its folder:

```
<project>/
├── raw/                          original files — the app never modifies them
├── runs/
│   └── 2026-08-26_1432_ricp/     one folder per engine run (never overwritten)
│       ├── ...output files
│       ├── manifest.json         engine, version, all parameters, decisions
│       └── _DONE.json            completion marker
└── project.json                  site name, CRS, list of artifacts
```

This is exactly the `runs/<timestamp>/` + `manifest.json` + checkpoint pattern that **geohazard-pipeline and ricp already use today** — generalized to all engines. Every output file the app knows about is an **artifact** with recorded lineage: which engine, which version, which parameters, which input artifacts. The app can therefore always show the true flowchart of how any result was produced (reproducibility for your papers).

**Artifact types (v1):** `pointcloud` (.las/.laz) · `transform` (4×4, .json) · `table` (.csv) · `figure` (.png/.svg) · `map` (.tif/.png) · `report` (.md/.json) · `model` (.joblib — RF/GMM).

## 5. The engine contract

Each engine is described by one `engine.yaml` manifest. Example (illustrative):

```yaml
id: ricp
name: R-ICP Registration
version: 1.0.0
actions:
  - id: register
    label: Register two clouds (R-ICP)
    inputs:
      - {key: reference, type: pointcloud}
      - {key: align,     type: pointcloud}
    outputs:
      - {key: registered, type: pointcloud}
      - {key: transform,  type: transform}
    params: params_register.json     # names, defaults, ranges, help text
run:
  command: "{python} -m ricp {action} ..."
```

How the shell uses it:

1. **Discovery** — at startup the shell scans for manifests. Adding an engine = adding a folder. Removing = removing it. No UI code changes.
2. **Auto-forms** — the parameter form is *generated* from `params_*.json` (defaults, ranges, tooltips). Engine screens are never hand-written. Layout policy (amendment A2 follow-up, 2026-11-09): a row whose label is too long for the panel wraps — the label breaks into lines and the field drops under it — instead of widening the form into a horizontal scrollbar.
3. **Input pickers** — filled automatically with compatible artifacts from the project.
4. **Execution** — the engine runs as a **subprocess**. Benefits on 16 GB RAM: a crashing engine cannot crash the app; memory is fully released after each run; an engine could get its own environment if dependencies ever conflict.
5. **Progress** — the engine prints simple progress lines; the shell shows them. Your pipelines already print structured progress, so v1 can simply display their output live.

**Actions:** one engine may declare several actions (like geohazard's stages). This directly supports your wish to later split R-ICP into smaller actions (coarse-align → overlap-crop → recursive-filter → polish): that is only a manifest change plus your approved refactor — the UI adapts automatically.

## 6. Mapping your five engines

| Engine | Source | State today | Wrap plan (v1) |
|---|---|---|---|
| **tlsphoto** | `Projects/tlsphoto` (own GitHub repo) | Mature package, tests, CLI, SPEC v0.5 | Manifest only — actions: `ingest`, `register`, `fuse`, `compare`, `topview`. **No restructuring.** |
| **ricp** | `Projects/ricp/ricp` (own GitHub repo) | One 2,916-line file + frozen spec + tests | First wrap **as-is** (manifest around `ricp.py`). Package split later, per `PHASE1_FROZEN_SPEC.md`, with the equivalence gate. |
| **geohazard** | `Projects/geohazard-pipeline` (own GitHub repo) | Staged package with run manager | Manifest only — its 6 stages become 6 actions; `--resume`/`--redo` mapped to buttons. **No restructuring.** |
| **condition** | `Projects/condition_classification` (2 scripts, no repo yet) | `Intensity_correction_l1_v6.py`, `Gmm_interactive_v8.3.py` | New engine package with actions `intensity_correction` and `gmm_clustering`; scripts moved in **unchanged**, split into a package only after equivalence testing. |
| **preprocess** | Not yet coded (vegetation filter GLI+roughness, subsample, crop, convert) | Ideas + chat work | New engine, specified fresh — the only engine written from scratch. |

Note: the flowchart's **INGEST** box is tlsphoto's `ingest` action (it already produces the canonical self-describing LAZ). Other engines keep their own readers for now — no forced rewrites; convergence on the canonical format can happen gradually, engine by engine, with your approval.

## 7. Interactive steps (important)

Several of your pipelines are interactive by design: column mapping and north confirmation (geohazard), SCENE-style point picking (ricp), boundary editor and expert mapping (GMM v8.3).

**v1 strategy: keep them exactly as they are.** The shell launches the engine in a console window (or attached terminal panel), and the engine's own dialogs / matplotlib windows appear as they do today. Zero logic change, zero risk.

**Later (optional, per engine, with your approval):** migrate specific prompts into Qt dialogs through a small question/answer protocol. The design leaves room for this but does not require it.

**Amendment A6 (2026-11-26, §24) is that step:** an engine that ships a prompts file runs over pipes and its questions are answered in the studio; without one it keeps its console window.

## 8. The shell (PySide6)

Layout (single window, three zones):

```
┌────────────┬──────────────────────────────┬────────────────┐
│ PROJECT    │  ENGINE PANEL                │ RESULTS        │
│ artifacts  │  engine ▸ action ▸ auto-form │ 3D viewer      │
│ (lineage   │  [Run]  progress / log       │ figures/tables │
│  tree)     │  job history                 │ report view    │
└────────────┴──────────────────────────────┴────────────────┘
```

Viewers, in priority order:

1. **Figures & tables** (v1): stereonets, histograms, reports, CSVs — cheap and covers most daily checking.
2. **3D viewer** (v1 or v2 — Decision D3): PyVista embedded in Qt. It always renders a **decimated display copy** (~2–5 M points max, built once per artifact); full clouds (your TLS sets reach ~200 M points) are never loaded into the viewer. "Open in CloudCompare" button as the escape hatch for deep inspection.

Jobs: one engine run at a time by default (16 GB RAM), queued if you start more.

## 9. Repository strategy — Decision D1

You chose "one repo, many packages". The inventory then showed that tlsphoto, ricp and geohazard already have their **own GitHub repos**. Two honest options:

**Option A — recommended: monorepo + sibling repos.**
`LithoCloud` (new repo) contains the shell, the manifests/adapters for the three existing pipelines, and the two new engines. tlsphoto, ricp and geohazard **stay in their own repos**, side by side in `Projects/`, found by local path:

```
Projects/
├── lithocloud/            ← NEW repo (github.com/MohammadNiknezhad/lithocloud)
│   ├── CLAUDE.md                ← rules for every Claude Code session
│   ├── app/                     ← the shell (lithocloud package)
│   ├── engines/
│   │   ├── tlsphoto/            ← engine.yaml + thin adapter only (code stays in ../../tlsphoto)
│   │   ├── ricp/                ← engine.yaml + adapter (code stays in ../../ricp/ricp)
│   │   ├── geohazard/           ← engine.yaml + adapter (code stays in ../../geohazard-pipeline)
│   │   ├── condition/           ← FULL engine package (new home for the 2 scripts)
│   │   └── preprocess/          ← FULL engine package (new)
│   ├── docs/                    ← this document + one spec per engine
│   └── data_samples/            ← small test clouds for equivalence checks
├── tlsphoto/                    ← unchanged, own repo, own versions
├── ricp/                        ← unchanged, own repo, own versions
├── geohazard-pipeline/          ← unchanged, own repo, own versions
└── condition_classification/    ← retired after the scripts move into the monorepo
```

Why A: your mature repos keep their history, versions, and independence (citable in papers); a Claude Code session on one pipeline works inside that repo only — the smallest possible session; the studio pins which version of each pipeline it uses.

**Option B — everything moves into the monorepo.** One single repo to manage; the three existing repos become archives. Simpler bookkeeping, but uproots working repos and makes their history second-class.

## 10. Environments — Decision D2

All five engines use the same scientific stack (numpy, scipy, pandas, matplotlib, laspy[lazrs], scikit-learn; pyproj optional). **Recommendation: one conda env (`rockslope`) for everything, defined in one `environment.yml`.** The subprocess design means a per-engine env can be added later in minutes if a conflict ever appears — nothing needs redesign.

## 11. The no-logic-change protocol (how rule 2 and 3 are enforced)

For every restructuring (e.g., splitting `ricp.py`, packaging the condition scripts):

1. Freeze small sample inputs in `data_samples/` (you choose them — real but small).
2. Run the **old** code on the samples; store outputs as the golden reference.
3. Restructure with **zero** algorithm edits (imports and file moves only). Fixed random seeds where randomness exists.
4. Run the **new** package on the same samples; outputs must match (bit-identical, or documented numeric tolerance where floating-point order changes).
5. Only then is the old entry point retired — and the old file stays in git history forever.
6. Any *intentional* logic change is a separate step, proposed to you in writing first, approved by you, then implemented and re-verified.

## 12. CLAUDE.md (draft content — the rules every Claude Code session reads)

- You work ONLY inside the one package named in your task. Never edit files outside it.
- NEVER change algorithm logic, parameter defaults, or numeric behaviour without Mohammad's explicit confirmation in this session.
- Restructuring must pass the equivalence protocol (docs/architecture.md §11) before the old path is removed.
- Engines never import the shell or other engines; the shell never imports engine internals. Communication is only: manifest → subprocess → artifacts.
- Read `docs/specs/<your-module>.md` before writing anything. If the spec is unclear, ask — do not guess.
- Small commits with clear messages; never force-push; never touch `main` of the three external pipeline repos without being asked.

## 13. Implementation plan — small Claude Code sessions, one module each

| # | Session | Produces |
|---|---|---|
| 1 | Scaffold | `LithoCloud` repo, CLAUDE.md, folder structure, environment.yml, tiny artifact/provenance library |
| 2 | Shell core | Project open/create, engine discovery, auto-forms, subprocess job runner, log panel — first working window |
| 3 | Wrap tlsphoto | engine.yaml + adapter, actions ingest/register/fuse — first real engine visible in the UI |
| 4 | Wrap geohazard | 6 stage-actions with resume/redo |
| 5 | Wrap ricp (as-is) | Manifest around ricp.py, interactive picking untouched |
| 6 | Condition engine | Two scripts moved in unchanged + manifest (equivalence-checked) |
| 7 | Preprocess engine | New: vegetation filter (GLI + roughness), subsample, crop, convert — from a spec we write together |
| 8 | Results viewers | Figures/tables/report panels (+ 3D viewer if D3 = v1) |
| 9 | ricp package split | The 2,916-line file becomes a package per PHASE1_FROZEN_SPEC.md + equivalence gate |

Each session: starts from its spec in `docs/specs/`, ends with tests green and your review. Order of 3–9 is flexible.

## 14. Decisions (resolved 2026-08-26)

- **D1** — Option A: tlsphoto, ricp and geohazard keep their own repos beside `LithoCloud`; the monorepo holds the shell, the adapters, and the condition + preprocess engines.
- **D2** — One shared conda env (`rockslope`) from one `environment.yml`; per-engine envs only if a conflict ever appears.
- **D3** — Embedded 3D viewer deferred to v2. v1 ships figures/stereonets/tables/reports + an "Open in CloudCompare" button.
- **D4** — The app **asks the user** where each project workspace lives: chosen in the project-creation dialog, stored in `project.json`, remembered per project. No hard-coded location.

## 15. What "approval" means

When you approve this document (with any changes you want):

- I write the per-engine spec documents (still design, no code).
- Session 1 (scaffold) becomes ready for you to run in Claude Code.
- Code is then written **only** inside those sessions, one module at a time, under the CLAUDE.md rules above.
- Any change to the logic of your existing pipelines will still be proposed to you explicitly, every single time.

## 16. Amendment A1 (2026-08-27) — input slots accept files from disk

**Problem found in use.** Input pickers offered only artifacts already in the
project, so the first run of a new project had nothing to pick: with an empty
project the reference/align combos of ricp are empty and Run reports "Choose an
artifact for input 'reference' first" — a dead end either way (corrected
2026-08-27: the button is enabled, the message appears on click).
The geohazard `in_file` parameter was a per-engine workaround; typing full
paths into a text box is not the interface Mohammad wants.

**Decision (Mohammad, 2026-08-27).** Every input slot gets a file chooser.
The picker offers, in one control: the project's compatible artifacts **and**
a "Browse..." button opening a normal Windows file dialog. A browsed file is
used by absolute path, exactly like an artifact's file.

**Rules.**

* The file dialog filters by the slot's artifact type (pointcloud →
  `*.las *.laz *.txt *.xyz *.csv *.pts *.asc`, transform → `*.json *.txt`,
  table → `*.csv`, ...) with an "All files" fallback; the last folder used is
  remembered per project.
* Raw files are **never copied or modified**. The run manifest and the output
  artifacts' provenance record an external input as its absolute path (an
  input id that resolves to no artifact — `artifacts.parents_of` already
  returns such ids as unresolved, by design), so lineage still shows where a
  result came from.
* Engine manifests and adapters are unaffected: they receive a file path per
  input key, whatever its origin. Per-engine raw-path parameters (geohazard's
  `in_file`) stay valid but stop being the normal route.

## 17. Amendment A4 (2026-11-09) — presets for an action

**Problem found in use.** An engine such as geohazard has two defensible
configurations — the audited one and the August 2026 legacy reproduction —
that differ in a dozen fields. Typing them each time is error-prone, and a
run's record did not say which configuration it started from.

**Decision (Mohammad, 2026-11-09; spec `docs/specs/engine-geohazard-v2.md`
§1.3).** An action may declare named presets. The shell shows a *Preset* row
above the form, applies the default preset when the action is opened,
records the choice with every run, and lets a params file show rows only
under some presets. Engines without presets are untouched.

**Schema.** `engine.yaml`: `actions[].presets: <file>`, a path relative to the
engine folder like `params` (and requiring `params`). The file, beside the
params file:

```json
{
  "schema": 1,
  "default": "audited",
  "presets": {
    "audited": {"label": "Audited (default)", "values": {"kinematics_friction_deg": 34.0}},
    "legacy_aug2026": {"label": "Legacy reproduction (Aug 2026)",
                       "warning": "Reproduces the August 2026 results; not for new analyses.",
                       "values": {"kinematics_friction_deg": 34.0}}
  }
}
```

**Rules.**

* `schema` is 1; at least one preset; `default` names one of them; a name is
  `[a-z0-9_]+`; every key of `values` is a field of the action's params file
  and its value passes that field's own check (type, bounds, choices); the
  params file of an action with presets may not declare a field named
  `preset`. Each refusal names the engine, the action, the preset and the
  key. A broken presets file disables Run for that action, like a broken
  params file.
* Choosing a preset applies its `values` through the form's `set_values`:
  the named fields take the preset's values, every other field returns to the
  params default, and a hidden field keeps what it is given (A2). The row
  shows the preset's `warning`, if any, as an amber line. After the operator
  edits any field the status reads `<name> (modified)`; choosing a preset
  again clears it; switching action resets the row (superseded 2026-11-21 by
  A5, §18: the action comes back as it was left).
* A params file may gate rows on the preset:
  `{"visible_when": {"field": "preset", "in": ["legacy_aug2026"]}}`. `preset`
  is a virtual field — no widget, never a value — holding the current preset's
  name, `None` for an action without presets (such rows then stay hidden).
* **Record.** `params.json` gains `"preset": "<name>"` (adapters ignore
  unknown keys); the run `manifest.json` gains `preset` and
  `preset_modified`; the run folder name ends in `_<preset>`
  (`…_geohazard_run_audited`). Nothing is added for actions without presets.

## 18. Amendment A5 (2026-11-21) — the form remembers

**Problem found in use, and decision (Mohammad, 2026-11-21).** Every finished
run refreshed the artifact list, which rebuilt the action's form and
re-applied the default preset: the operator's values were gone after each
run, and after every restart. The form now keeps and remembers its state.
*Within a session*, any rebuild of the action on screen — a run ending
(done, failed or cancelled), an artifact refresh — shows exactly what was
there: every field value (hidden ones included), the chosen preset, its
`(modified)` status and every input slot (artifact choice or browsed file).
Nothing re-applies the default preset or the params defaults unless the
operator asks: a pick in the Preset combo, or the new **Reset to preset**
button under the Preset row (**Reset form** beside the Parameters title for
an action without presets). *Across sessions*, the last state of each action
is kept per project in one file inside the workspace,
`<workspace>/.lithocloud/form_state.json` — never QSettings — written
atomically: `{"schema": 1, "actions": {"<engine>/<action>": {"preset":
name|null, "preset_modified": bool, "values": {…}, "inputs": {"<slot>":
entry}}}}`, an input entry being `{"artifact": "<id>"}` or `{"file":
"<absolute path>"}` (the ordered list of entries for a `multiple` slot), or
`null` for a slot left empty. It is saved when Run is pressed (the values
that were launched), when the operator leaves the action and when the project
closes, and restored when the action is shown again; a save writes only the
actions that changed, over the file as it is on disk, so two studios open on
one project keep each other's records. Restoring is tolerant: an unknown
field key is ignored; a value that no longer passes its field's own check
falls back to what the form shows otherwise (the chosen preset's value, else
the params default); a preset that no longer exists falls back to the default
preset; a browsed file that no longer exists leaves the slot empty; and the
panel then says in one line how many saved settings were reset. A slot on
record never takes another entry by itself: a required slot whose file is
gone, or that was left empty, stays empty and Run asks for it. An artifact
that is not in the project is not shown and stays on record until the
operator changes the slot. The status reads `(modified)` as the operator saw
it, and also whenever the restored form is not the preset as it is defined
now (the engine changed the preset or a default since), so a run is never
recorded as an unmodified preset with other values. A corrupt or unreadable
state file is ignored and reported in the log, never fatal; a file written
by a newer schema is ignored and left as it is. Within a session the panel
also keeps what is not part of the record: browsed files a slot offered but
did not choose, and what is typed but not yet added in a list field. Code:
`core/form_state.py`, `ui/engine_panel.py`. This replaces A4's "switching
action resets the row".

## 19. Amendment A9 (2026-11-24) — result views and captions

**Problem found in use.** A double-click on a result did nothing: the
artifact list emitted `artifact_activated` and nothing received it, so every
figure, table and record had to be found in Explorer and opened elsewhere.
The list showed artifact ids (`<run folder>__<key>`) grouped by type, so one
run's results were spread over several groups and nothing said which ones
matter or how to read them. And an output an engine writes only sometimes (a
figure behind a tick box) could not be declared: `optional` was refused on
outputs, so it either went undeclared or warned "declared output missing"
after every run that did not ask for it.

**Decision (Mohammad, 2026-11-24; spec `docs/specs/engine-geohazard-v2.md`
§2.4, session V4).** Results open inside LithoCloud, in a *Results* tab
beside the engine panel. An engine names and explains its outputs in its
manifest; the shell shows those texts as they are and never interprets them
or the files. The list groups results by run (chosen over keeping the type
groups). Spec §2.4's "status badge" is not part of A9: the version in the gap
analysis reads engine files, and a registered result's run is always
finished; a later amendment may define one in engine-neutral terms.

**Schema.** An output slot may carry four optional keys:

```yaml
outputs:
  - key: stereonet_figures
    type: figure
    label: Stereonet panels        # shown instead of the key: one line, at most 40 characters
    caption: >                      # how to read it: a sentence or a short paragraph
      Lower-hemisphere equal-area projection; one panel per joint set.
    first: true                     # listed under its run's "Key results"
  - key: labeled_cloud
    type: pointcloud
    optional: true                  # the engine may not write it: no missing-output warning
```

**Rules.**

* `label` and `caption` are non-empty strings (surrounding whitespace is
  dropped, so a YAML folded block is fine); `label` is one line (no line
  break of any kind, U+2028 included) of at most 40 characters; `first` and
  `optional` are booleans. `label`, `caption` and `first` are refused on
  inputs. A refusal names the manifest, the action and the output. Manifests
  without these keys are unchanged.
* **`optional` on an output** (refused before A9) means the engine may not
  write it: a run without it gets no "declared output missing" warning (an
  indexed output: no "has no `<key><n>` entry" warning), and an action whose
  outputs are all optional may write no `outputs.json` at all. A required
  output warns exactly as before. Registration is otherwise unchanged, except
  that nothing in `outputs.json` can hold the job queue any more: a value
  that is not a path or a list of paths is a warning naming the output
  (before, a non-zero number, `true` or a list holding something other than
  a path stopped the run's recording and left every queued job waiting; an
  object registered its keys as file names); an indexed output's key must
  end in at most 18 ASCII digits (`scan²` is an undeclared key); a file that
  cannot be read, or anything else failing while the outputs are
  registered, is a warning too.
* **The list** (left zone) has one row per run, newest first (by the latest
  registration time of its results). The newest run is open when the list is
  first shown and when a new run arrives; a run the operator opened or closed
  stays so across refreshes, and so does the selected result. A run or a
  heading closed around the selected result takes the selection, so a
  refresh never reopens it and Enter never opens a hidden result. Under a
  run,
  the results marked `first` come under a *Key results* heading and the
  others under *Other results*, each group in manifest order (an indexed
  output by its number); a run with no key result lists its results
  directly. A result shows its `label` - an indexed output's label followed
  by its number (`Transform 3`) - else its output key. Its tooltip starts
  with the caption, then `output: <key>` and the lineage as before, all shown
  as written (a tooltip holding `<` or `&` is escaped, never rendered as
  markup; so are the viewers' cell tooltips). A
  result whose output the engine's current manifest no longer declares, or
  whose engine is not installed, is listed after the others under its key.
  The context menu is unchanged: Show in Explorer, and Open in CloudCompare
  for a point cloud; both say why when the file is gone or CloudCompare
  cannot start. This replaces session 2's grouping by type.
* **Opening a result** (double-click, or Enter) switches the middle zone to
  the *Results* tab. It shows the label; `Run <run folder> (<engine>
  <version>, action <id>)`; the caption, only while the engine's manifest
  still declares that output (otherwise none, never an error); a file list
  when the result holds more than one file, with the first selected; and the
  selected file in the viewer its extension calls for:
  * `.png` / `.jpg` / `.jpeg` — figure viewer: fitted to the window by
    default (a small figure is never enlarged beyond 100 %), *100 %*, zoom
    with the wheel, pan by dragging, *Open externally*;
  * `.csv` / `.tsv`, and a `.txt` whose first lines split consistently into
    two or more fields — read-only grid, first row as the header, the
    delimiter chosen from the first lines (comma, tab, semicolon or vertical
    bar), columns sortable (two cells compare as numbers only when both read
    as numbers; no cell is ever changed; a cell longer than 1,000 characters
    is cut on screen and says how long it is; Ctrl+C copies the selected
    cells' whole values, several cells as tab-separated rows), "empty table"
    for a 0-byte file, at most 5,000 rows
    with "showing 5,000 of N rows" and *Open externally*; read as UTF-8 when
    the file starts with a BOM (a stray bad byte then shows as U+FFFD) or
    when its first 64 KB decode as UTF-8 and hold non-ASCII text (a stray
    bad byte after them shows as U+FFFD); first 64 KB that do not decode as
    UTF-8 mean the locale's encoding; first 64 KB of plain ASCII are read as
    UTF-8 and read again whole in the locale's encoding if a byte that is
    not UTF-8 turns up later;
  * `.json` / `.jsonl` — a collapsible tree (numbers exactly as the file
    writes them, strings in quotes; a cell longer than 1,000 characters is cut
    and says how long the value is; Ctrl+C copies the row's whole value; the
    width the operator gives the Key column is kept) and a *Raw* tab, filled
    when it is shown;
    `.md`, `.log` and a `.txt` that is not a table — plain text; a file up
    to 5 MB is shown whole, a larger one by its
    first 1 MB, as text, with *Open externally*; in plain text and under Raw a
    line longer than 10,000 characters is cut on screen and says how long it
    is (a text box repaints a multi-megabyte line in seconds; copying from
    the text copies what is shown);
  * point clouds — every file of a `pointcloud` result, and any `.las` /
    `.laz` — are never read: name, size, *Open in CloudCompare*, *Show in
    Explorer*;
  * anything else — name, size, *Show in Explorer*.
* Every file is read on a worker thread, so a long file never blocks the
  window, and an unreadable file shows one line saying why. Each viewer runs
  at most one worker thread: a newer file waits for the running read, which
  is asked to stop and whose result is dropped. *Open externally*, *Show in
  Explorer* and *Open in CloudCompare* say why when they did nothing. The
  limits live in
  `app/lithocloud/ui/viewers/_common.py`: 5,000 table rows and 16,000,000
  characters of table cells (also the longest single cell read), column
  widths measured from the header and the first 200 rows; text or JSON shown
  whole up to 5 MB, above it the first 1 MB; 10,000 characters per line of
  text; 1,000 children per tree node; 1,000 characters per grid or tree cell;
  Qt's own 256 MB image allocation limit (about 67 million pixels).
* The viewers are reusable widgets (`ui/viewers/`) so that the prompt panel
  (A7) can show evidence with them.
* Room for the view (session V5, 2026-11-24): showing the *Results* tab gives
  the middle zone two thirds of the window's width, the list and the jobs
  zone sharing the rest as they did - unless the middle is already wider or
  both side zones are collapsed, which are left as they are; showing
  *Engine* again brings its sizes back. Each tab keeps the sizes it had when it was left, so a size dragged by
  hand comes back with its tab for the rest of the session.

Code: `core/manifest.py` (schema and checks), `core/results.py` (output slot,
label, grouping), `ui/job_runner.py` (the warning), `ui/artifact_tree.py`,
`ui/results_view.py`, `ui/viewers/`, `ui/file_actions.py`,
`ui/main_window.py`. The `_demo` engine's `results` action exercises every
path above without a real engine.

## 20. Amendment A8 (2026-11-24) — progress from a file the engine writes

**Problem found in use.** A running job showed only its log and an elapsed
clock. An engine that knows where it is - which stage, which step, how far -
had no way to say so except log lines, and an engine run in its own console
window shows the studio nothing at all.

**Decision (Mohammad, 2026-11-24; spec `docs/specs/engine-geohazard-v2.md`
§2.3, contract `docs/specs/geohazard-gap-analysis-d338a77.md` §10.3, session
V5).** An engine may write a small status file into its run folder; the
manifest says where it is and which of its keys fill the shell's display
slots. The shell shows the values as written and never decides anything
from them.

**Schema.** Per action, beside `params` and `presets`:

```yaml
progress:
  file: "*/status.json"       # glob relative to the run folder ('**/' allowed);
                              # the newest matching file wins
  schema: status-1            # the file's "schema" value must equal this
  poll_ms: 1000               # 250..5000, default 1000
  fields:                     # display slot -> key in the file
    state: state              # the only required slot
    stage: phase
    step: activity
    sub: variant              # shown after the step text
    fraction: fraction        # a number 0..1; null or absent -> busy bar
    done: done
    total: total
    detail: note
    elapsed_s: seconds
    updated: written_at
  terminal: [done, error]     # state values after which polling stops
  stages: [prepare, compute, write]   # optional: "stage i of n"
```

**Rules.**

* `file` is a non-empty glob inside the run folder that ends in a file name
  or a file-name pattern (no absolute path, no `..`, not a folder such as
  `sub/` or `**`; `**` only as a whole folder level, as in `**/status.json`);
  `schema` a non-empty text or a whole number; `poll_ms` a whole number
  from 250 to 5000; `fields` maps known slots to non-empty keys and must map
  `state`; `terminal` a list of texts (may be empty); `stages`, when given, a
  non-empty list of distinct texts. A refusal names the manifest, the action
  and the key. An action without the block behaves as before.
* **Reading** (`core/progress.py`, no Qt): on each tick the newest matching
  file is read whole and closed at once. A missing, partial, unreadable, too
  large (over 1 MB) or wrong-schema file, or one without a state, keeps the
  last good reading; nothing ever raises. Values are shown as written, never
  reworded (an `Infinity` elapsed time reads "elapsed Infinity"); a fraction
  that is not a finite number from 0 to 1 gives the busy bar, and done /
  total appear only when both are numbers.
  Before any good reading nothing is shown. The file never decides a
  result: the exit code alone still decides DONE / FAILED / CANCELLED.
* **Polling** starts when the job starts and stops at a terminal state or
  when the job ends, whichever comes first (one last reading is taken at the
  end). It works for both launch paths, the console window and the
  background process.
* **The display** (job panel, under the status line): the state and, with
  the stage text as written, "stage i of n" when the stage is one of
  `stages`; the step text and `sub`; the detail; a bar from `fraction` - a
  busy bar when it is null, absent, or not a number from 0 to 1 - with
  "done / total" beside it when both are numbers; "elapsed m:ss" from
  `elapsed_s` and the `updated` text. Remaining time is never estimated and
  no value is reworded; a long text ends in "..." with the whole text in its
  tooltip. When the job ends the display goes away, and its last state stays
  readable in the history row's tooltip ("last progress: ...") for the rest
  of the session - for that run only: a job without a block, or whose file
  was never read, has no such line.
* `set_waiting(text | None)` on the display replaces the bar with a text -
  the hook for a later driven mode while a question waits (used by A6,
  §24, which also shows it for an action without a progress block).
* **Composed text slots (session V7, 2026-11-25).** `step`, `sub` and
  `detail` may name one key, as above, or give a list of templates:

  ```yaml
      sub: ["{method}", "K={K}", "({k_index} of {k_total})"]
  ```

  Each template names one or more keys of the file in braces. It is
  rendered only when every key it names is present and not null; the values
  are inserted as written; the rendered templates are joined by one space,
  and nothing rendered means no text (`{"method": "watson", "K": 3,
  "k_index": 2, "k_total": 5}` reads "watson K=3 (2 of 5)"; with `K` null,
  "watson (2 of 5)"). A template that is not a text, names no key, has
  unbalanced braces or an empty key is a manifest error naming the slot; a
  list on any other slot is refused. The single-key form is unchanged and
  keeps the value as the file has it.

Code: `core/progress.py`, `core/manifest.py`, `ui/progress_display.py`,
`ui/job_panel.py`, `ui/main_window.py`. The `_demo` engine's `progress`
action writes such a file through four stages.

## 21. Amendment A13 (2026-11-24) — required fields

**Problem found in use, and decision (Mohammad, 2026-11-24).** Some fields
must hold something before a run makes sense, and an operator could not see
which until the engine failed. Required fields are now visible at a glance,
and Run checks them first.

**Schema.** Params schema v2, additive (a v1 file cannot use the keys):

```json
{"key": "site", "label": "Site name", "type": "str", "default": "", "required": true}
{"key": "tag", "label": "Run tag", "type": "str", "default": "", "required": "confirm",
 "required_note": "It names this run's summary; leave it empty for a quick test."}
```

**Rules.**

* `required` is `true` (must be filled: Run does not start while it is
  empty), `"confirm"` (should be filled: Run asks once) or `false`.
  `required_note` goes with `"confirm"` only: one non-empty sentence saying
  why the field is needed and when it may stay empty.
* `required` is allowed on the types whose value can be empty: `str` (empty
  = blank after trimming), the list types `edge_list`, `xyz_list`,
  `indexed_xyz_list` (empty = no row) and, since A10 (2026-11-25),
  `record_list` (no row) and `number_tuple` (every box empty: null). It is refused on `bool`, `choice`,
  `float` and `int`, whose widgets always hold a value. Every refusal names
  the field. A hidden field - `visible_when` false, or inside a hidden chain
  - is never required. Input slots keep their own rule.
* **The form.** A required field's label (both kinds) is drawn in the brand's
  red shade `#9C001E` and ends with " *". While the field is empty its editor
  (a list field's table) has a 1 px border in the brand red `#DE002B` - drawn
  over the editor, which keeps its own frame and size - and its
  tooltip starts with "Needed." (true) or "Needed for most runs."
  (confirm) and the note; both go as soon as the field is filled. A
  collapsed group holding an empty required field shows " *" after its
  title. The colours come from `ui/palette.py`, which holds BRAND.md's
  values (a test fails if they ever differ). The label wrapping of A2 is
  unchanged.
* **Run**, after the existing checks (an unchosen input, a params error):
  an empty `true` field stops the run - one line beside the Run button reads
  "Fill first: <label>" (several labels joined by commas, at most three,
  then "+ n more", in the order the form shows them), the first such field's
  group opens, the form scrolls to it and it gets the focus; the line follows
  every later change of the form; otherwise an empty `"confirm"` field opens one dialog listing all
  of them, "<label> is empty. <required_note>", with **Fill it** (the
  default, and what closing does: no run, the first field opened and
  focused) and **Run anyway** (the run starts; the engine's own checks still
  apply). It is asked once per press of Run, never during the run.
* It works with presets (A4) and the remembered form (A5) - a restored empty
  required field is marked like any other - and nothing about it is written
  into `params.json` or the run record.

Code: `core/params.py`, `ui/param_form.py`, `ui/engine_panel.py`,
`ui/palette.py`. The `_demo` engine's `progress` action shows all four cases.

## 22. Amendment A10 (2026-11-25) — record rows and number tuples

**Problem.** Two kinds of value had no field of their own: rows of named
numbers (a set's id, dip and dip direction; families with a tolerance) and a
point of two or three numbers (a reference point, a face's dip and dip
direction). Engines typed them as text, which nothing checked before the
engine ran, and a spin box cannot be empty, so "no point given" could not be
told from "0, 0, 0".

**Decision (spec `docs/specs/engine-geohazard-v2.md` §2.5, session V7).** Two
field types, engine-neutral, params schema v2 (additive: a v1 file cannot
use them; every existing params file loads and behaves as before).

**Schema.**

```json
{"key": "sets", "label": "Excluded sets", "type": "record_list", "default": [],
 "columns": [
   {"key": "id", "label": "Set", "type": "int", "min": 0, "optional": true},
   {"key": "dip", "label": "Dip (deg)", "type": "float", "min": 0, "max": 90},
   {"key": "dip_direction", "label": "Dip direction (deg)", "type": "float",
    "min": 0, "max": 360, "max_exclusive": true}]}
{"key": "point", "label": "Reference point", "type": "number_tuple", "default": null,
 "count": 3, "labels": ["E", "N", "Z"], "browse": true}
{"key": "face", "label": "Face", "type": "number_tuple", "default": null,
 "count": 2, "labels": ["Dip", "Dip direction"], "min": 0, "max": [90, 360]}
```

**`record_list`.**

* `columns`: at least one, keys unique; each column has a `key`, a `label`
  and a `type` (`int` or `float`), and may have `min` / `max` (inclusive,
  finite numbers), `min_exclusive` / `max_exclusive` (flags that make that
  bound exclusive - each needs its bound; Mohammad, 2026-11-25) and
  `optional: true`. A refusal names the field and the column (an unknown
  column type, a duplicate key, a missing label, a bound that is not a
  number, bounds that leave no number, a flag without its bound).
* The value is a list of objects, one per row, holding the columns' numbers;
  an optional column left empty is absent from that row's object. The empty
  list is a value, and the field's "empty" for A13.
* The check (core, no Qt): a list of objects; every non-optional column
  present; no unknown key; each number of its column's type (an int column
  refuses 1.5 and 2.0; a float column accepts 1, as 1.0), finite and inside
  its bounds (an integer too large for a float is refused too). A message
  names the field (its label), the row counted from 1 and the column's
  label: "Excluded sets: row 2, Dip (deg): 95.0 is above the maximum 90" (a
  typed cell shows its number as a float; a preset's 95 reads "95 is above
  ..."). The `default`, a preset's values and the remembered form go
  through the same check.
* **The widget**: a small table, one row per record, the column labels as
  headers (their tooltips give the label and the bounds); the columns share
  the width equally while every label fits in an equal share, else each
  takes its label's width - the last one filling what is left - and the
  table scrolls sideways itself when even that does not fit, so a label is
  never cut. Add row, Remove row, Move up, Move
  down. Cells are edited in place: as one types, a text the column cannot
  take turns the editor's text red and the message line under the table
  says why; once entered, such a cell is tinted red with the reason in its
  tooltip, and the message line names the table's first such cell. An empty
  optional cell shows the placeholder "–". Tab moves across the cells; Enter
  in the last row adds a row. The `help` text is a hint under the table.

**`number_tuple`.**

* `count` (2 or 3), `labels` (one per box), optional `min` / `max` (one
  number for every box, or a list with one per box; inclusive) and
  `browse: true`. A refusal names the field (a count other than 2 or 3,
  labels of the wrong length, a bound that is not a number, min above max
  for a box).
* The value is a list of `count` numbers, or null when every box is empty -
  null is its "empty" for A13. Some boxes filled and others empty is refused,
  naming the field and the empty boxes: "Reference point: fill all 3 boxes
  (E, N, Z) or none - N is empty"; a bad number names the box: "Face: Dip:
  95.0 is above the maximum 90".
* `count` must be a whole number (2.0 is refused).
* **The widget**: one line edit per box with a numeric validator (the C
  locale, so the decimal point is always '.' and no thousands separator is
  taken; a box can be empty - no spin boxes; a pasted number with spaces or
  a line break around it is taken), its label beside it. A box whose text is
  not a number yet, or lies outside its bounds, shows its text in red with
  the reason in its tooltip. **Browse** (when declared) picks a file, reads
  at most its first 64 KB (UTF-8 with or without its BOM, UTF-16 with its
  BOM, else the locale's encoding; a line cut by the 64 KB limit is never
  used - lines end at LF or CR - and in a single line longer than that only
  the cut word is left out), skips the lines
  whose first word is not a number ('X,Y,Z', '3D point', '# station';
  Mohammad, 2026-11-25) and takes the first `count` numbers of the first
  line whose first word is one (separators: commas, semicolons, tabs,
  spaces); a file that cannot be read, or that line holding too few
  numbers, gets one line of explanation and changes nothing; the
  explanation goes with the next edit. Like every field, its `help` is the
  tooltip.

**Both types.**

* **Run**: a bad or missing cell, or a partial tuple, is a params error, as
  for any field: the status line names the field (row and column, or the
  boxes), the field's group opens, the form scrolls to it and the first such
  cell or box gets the focus; in a table the empty cells a row needs are then
  marked too. The order of the checks is unchanged: inputs, the params
  check, then A13.
* `visible_when` and groups work as for any field (neither type can control
  visibility); a hidden value is kept. These are the first fields whose
  hidden value can be refused (a partial tuple left behind when its row
  was hidden): Run stays refused - never sending what the operator did not
  set - and the status line adds where the field is ("... - the field is
  hidden; it shows when Face is Given by hand"); the focus is not moved
  (Mohammad, 2026-11-25).
* **Within a session** a rebuild of the form (a job ending, another action
  and back) shows every cell and box exactly as typed - a row still being
  filled, a cell whose editor is still open, a partial tuple, a bad cell -
  like the half-typed entries of the other list fields (A5), and does not
  count them as settings that were no longer valid; if the params file
  changed meanwhile so that they no longer fit (a column or a box less),
  the field falls back and the note counts it. Across a restart the
  remembered value goes through the field's check (below). Presets (A4), "(modified)", the
  remembered form (A5: what the widgets hold is remembered; a value that no
  longer passes falls back on restore) and A13 (`required` true or
  "confirm": the red label with " *", the 1 px border - over a table, or
  around the boxes - and the Run rule) apply to both.
* **Layout**: the buttons and the boxes sit on one line on a wide panel and
  wrap onto further lines on a narrow one (`ui/flow_layout.py`), so the A2
  policy holds - no clipped label, no form scrolling sideways (the label
  probe checks it at the three scale factors and four widths).

Code: `core/params.py` (`RecordColumn`, the checks), `ui/record_list_widget.py`,
`ui/number_tuple_widget.py`, `ui/flow_layout.py`, `ui/param_form.py`,
`ui/engine_panel.py`. The `_demo` engine's `fields` action shows both types,
one of them required, with a preset that sets them.

## 23. Amendment A11 (2026-11-25) — pre-flight, config view, export / import

**Problem.** An engine knows what will make a run fail long before it fails -
a reference point far from the cloud, settings its loader refuses together,
a cloud too large for the memory - but the shell started the run blind, and
the operator learnt it minutes later from the log. Nor could the config an
engine builds from the form be seen before a run, saved, or read back.

**Decision (spec `docs/specs/engine-geohazard-v2.md` §2.6; gap analysis
§10.2; session V8).** The engine checks, builds and reads its own config;
the shell runs two commands the action declares and shows what they answer.
It learns no engine word. An action that declares neither behaves exactly as
before.

**Manifest** (per action, both optional and independent):

```yaml
    preflight: "{python} adapter.py check --params {params_file} --out {run_dir}"
    import_config: "{python} adapter.py import --file {json_file} --out {run_dir}"
```

Rendered like `run.command` - the same placeholders `{python}`, `{action}`,
`{params_file}`, `{run_dir}`, `{input:<slot>}`, the template split on
whitespace first so a path with spaces stays one argument - plus
`{json_file}`, in `import_config` only. Refused when the manifest loads,
naming the action and the key: an unknown placeholder; `{json_file}` in
`preflight`, or missing from `import_config`; a template without
`{run_dir}` (the command answers in that folder); `{params_file}` in an
action without params; `import_config` in an action without params (an
import fills the form); an `{input:<k>}` that is not an input of this action
(the template belongs to one action, unlike the shared `run.command`); a
`multiple` input inside a larger token; a blank template.

**The call.** Each call gets a fresh scratch folder,
`<workspace>/.lithocloud/checks/<kind>-<random>` (kind `preflight`,
`preview` or `import`): that is `{run_dir}`. `{params_file}` - written only
when the template uses it - is the form's values exactly as a run writes
them, the `"preset"` key of A4 included; the inputs are passed as for a run;
the cwd is the engine's. The command runs without freezing the window (a
`QProcess`; its stdin is closed, so a command that asks a question fails at
once). It may take 60 s; then its process tree is killed and the call could
not run. Cancel kills the process tree, as a run's Cancel does. The folder
is removed when the call ends, once the process has exited (a preview first
reads the config file's bytes); a folder Windows still holds is tried again
a second later, and one left behind (the studio was killed) is removed by a
later call, or when the project opens, once it is a day old - never a second
studio's live folder.

**The contract** - one UTF-8 JSON file the command writes into `{run_dir}`
before it exits 0:

```json
preflight.json  {"ok": true, "errors": [], "notes": ["..."],
                 "warnings": [{"text": "...", "fix": {"label": "...", "set": {"rows": 1000}}}],
                 "config_file": "config.json"}
import.json     {"values": {"rows": 1000}, "notes": ["..."]}     or     {"error": "..."}
```

* Unknown keys are ignored; `null` is the same as a key left out; texts are
  non-empty; a fix's label is one line. `ok` must agree with `errors`: false
  with at least one error, true with none (Mohammad, 2026-11-25).
  `config_file` is a path inside the folder (no absolute path, no `..`, no
  `:`, no control character).
* A missing or malformed file - not UTF-8, larger than 4 MB, not JSON, NaN,
  a number too large for a float (a decimal or a whole number), a key given
  twice, a lone surrogate, a wrong shape - a non-zero exit (an `adapter_error.txt` the command left
  gives its first line), a timeout, or a command that cannot start: "the
  check could not run", with one line saying why - never an exception.
  **Errors win** (Mohammad, 2026-11-25): when `ok` is false and `errors` is
  a good list, the errors stand even if the rest of the file is malformed -
  a wrong shape or a refused token alike (the file is then read once more,
  leniently, for `ok` and `errors` only; not when the top-level `ok` or
  `errors` is given twice) -
  the run stays blocked and the malformed part is named.
* A fix's `set` and an import's `values` are checked against the action's
  params like a preset's values, and against the form's widgets: a number a
  spin box cannot hold (outside its range, or with more decimals than it
  shows) or a text longer than its box takes (32767, counted as the box
  counts: a character beyond the Basic Multilingual Plane, an emoji, counts
  twice) is refused too - nothing is
  ever clamped or rounded silently (Mohammad, 2026-11-25). A fix that fails
  is not offered and its warning says why; an import that fails is refused
  whole, every bad key named (Mohammad, 2026-11-25). An import's `"preset"` -
  the shell's own record key in a run's params.json - is dropped (Mohammad,
  2026-11-25).

**Run** (an action with `preflight`): unchosen inputs → the params check →
A13 (with its "confirm" question) → the pre-flight → the run. While the
check runs, a busy line beside Run reads "Checking before the run..." with a
Cancel; the engine list, the action and the form are locked, and a finished
job's refresh of the form waits until the check is over. Then:

* **errors**: one dialog listing them - plain text, unchanged, monospace when
  a text has several lines - with only Close; the run does not start;
* **warnings**: one dialog listing them, a button with the fix's label under
  each warning that has one; Run anyway and Cancel (Cancel the default while
  a warning remains). A fix applies its values over the current form as an
  edit - the other fields keep what they hold; "(modified)" and A5 as for a
  manual edit - then Run's gate again (a fix that empties a required field
  closes the dialog with "Fill first", as Run would; one that empties a
  "confirm" field asks A13's question - Fill it closes the dialog, Run anyway
  goes on), then the check again
  by itself, and the dialog shows the new result (clean: "no warnings
  remain", Run anyway the default). Closing the dialog while it checks again
  cancels that check; the fix stays in the form;
* **neither**: the run starts at once; the notes go to the log;
* **could not run**: one line saying why, with Run anyway and Cancel (Cancel
  the default) - the engine's own checks still apply; the command's last
  output lines go to the log.

The run then starts exactly as before, with the values that were checked;
nothing from the check is passed to it. Closing the window stops a running
check. A process that a kill cannot end within 5 s gets its outcome anyway
and is left to end on its own (never waited for on the GUI thread); its
folder goes when it ends. When the studio quits it lets go of such a process
without waiting; its folder is then left to the purge of folders a day old. A refresh held back during a call does not wipe the
status line the outcome wrote.

**Config view.** An action with `preflight` gets **Preview config**: the
same check, into a `preview-` folder, then a window showing, read-only, the
file `config_file` names - monospace, as written (UTF-8 without its BOM,
else the locale's encoding with replacement characters; the first 2 M
characters) - above the check's errors, warnings (a fix's label as text) and
notes. **Export...** writes that file's bytes, unchanged, where the operator
chooses - never re-serialised: the bytes were read once, when the check
ended (a file over 16 MB is neither shown nor exported). With no config
file, or one the check names but did not write, the view says so and Export
is off. A preview that could not run, or was cancelled, is one status line.

**Import.** An action with `import_config` gets **Import...**: the operator
picks a file and the command runs with `{json_file}`. `values` are applied
with `set_values` - a full replacement, like choosing a preset: a field they
do not name takes its params default - the preset row reads "<name>
(modified)", and the engine's notes come in a small dialog. `error` is shown
unchanged and nothing changes. Values the params or the form refuse: one
dialog naming each, and nothing changes. Could not run or cancelled: one
status line, nothing changed.

Preview and Import need only what their template uses (Mohammad,
2026-11-25): an input it names must be chosen (unless optional), and the
form must pass its check only when the template writes `{params_file}`; A13
never stops them. Both are enabled when Run would be, never while a command
runs.

Code: `core/manifest.py` (the keys, their rules, `render_action_argv`),
`core/engine_check.py` (scratch folders, the files, both contracts),
`ui/engine_command.py`, `ui/check_dialogs.py`, `ui/config_view.py`,
`ui/engine_panel.py`, `ui/param_form.py` (`apply_values`, `unfit`),
`ui/job_runner.py` (`write_params_file`). The `_demo` engine's `check`
action shows every case.
## 24. Amendment A6 (2026-11-26) — driven mode

**Problem.** An interactive engine asks its questions with `input()` in its
own console window (§7). The operator answers routine questions there that
the form already decided, the window can hide behind the studio, nothing in
the studio says the run waits, and a refusal or crash vanishes with the
window unless the adapter saved `adapter_error.txt`.

**Decision (spec `docs/specs/engine-geohazard-v2.md` §2.1; gap analysis
§4.3-4.4, §6.4, §7.2, §10.2; session V10).** This is §7's "later" step. The
shell runs an interactive engine over pipes, finds its questions in what it
prints, answers the routine ones and lets the operator answer the others.
It learns no engine word: every text comes from a file the engine ships. An
action that does not declare `prompts` behaves exactly as before - console
window or background, the same log, the same run manifest.

**Manifest** (per action, interactive actions only):

```yaml
    interactive: true
    prompts: prompts_ask.json     # relative to the engine folder
```

Refused when the manifest loads, naming the action and the key: `prompts` on
a non-interactive action; a path that is absolute or leaves the engine
folder.

**The prompts file** (`core/prompts.py`), schema 1, read when the action
starts driven - a broken file stops the start ("could not start job",
naming the file and the entry) before any run folder exists:

```json
{"schema": 1, "settle_ms": 800, "unknown_ms": 3000,
 "prompts": [
   {"id": "grid", "anchor": "default grid", "mode": "auto", "answer": "",
    "title": "Default grid", "help": "..."},
   {"id": "mapping", "anchor": "column mapping", "mode": "check",
    "auto_if": {"param": "accept_mapping", "answer": "y"}, "title": "...", "help": "..."},
   {"id": "face", "anchor": "Which set is the face?", "mode": "decision", "title": "..."}]}
```

* `settle_ms` / `unknown_ms` optional (800 / 3000), whole milliseconds 1 to
  600000, `unknown_ms` not shorter than `settle_ms`.
* An entry: `id` unique; `anchor` one line of non-blank text, searched INSIDE
  the question's line; `mode` `auto` | `check` | `decision`; `answer` on
  `auto` entries only and required there ("" = the engine's own Enter), one
  line; `auto_if` on `check` entries only - `param` a bool field of the
  action's params file (refused when the action has none), `answer` one
  line; `title` (default the id) and `help` optional.
* Two entries may share an anchor only when they are otherwise identical
  (ids aside). The first entry in file order whose anchor is in the line
  answers it, so an entry whose anchor holds an earlier entry's anchor
  could never match and is refused.
* `answers`, `evidence`, `evidence_command`, `row_fill`, `header_regex`,
  `layout` were reserved for the next session: accepted at the top level and
  on an entry, kept uninterpreted. Any other unknown key is refused. (Since
  A7, §25, they - and `header`, `free_text` - have their meaning on an entry
  and are refused at the top level.)

**The launch** (`ui/job_runner.py`, the third path). `QProcess` with separate
channels and stdin kept open; command and cwd as for every run; the child's
environment gains `PYTHONIOENCODING=utf-8` (a piped Python otherwise writes
the locale's code page and misreads a UTF-8 answer - measured) and
`PYTHONUNBUFFERED=1`. Measured with the demo: under pipes `input()` writes
its question to stdout, unterminated and flushed; lines end `\r\n`; the pipe
does not echo the answer. stdout goes to the reader; stderr to the log, each
line marked `[stderr] `, and kept (the newest 1 MB). The run manifest gains
`"driven": true` and `"prompts": "<file>"`. Exit code and status rules are
those of every run; `adapter_cancelled.txt` still turns FAILED into
CANCELLED.

**The reader** (`core/prompt_reader.py`, no Qt; fed bytes and a clock):

* UTF-8 decoded incrementally (a character split across chunks is joined,
  an invalid byte becomes U+FFFD, never an error). A line ends at `\n`,
  `\r\n` (one break, also split across chunks) and a bare `\r`; completed
  lines go to the log (a line over 16 384 characters in pieces, the tail
  keeping its newest half). The TAIL is the text after the last line end.
* Tail not empty and quiet for `settle_ms`: the first entry whose anchor is
  in it is the question. No anchor and quiet for `unknown_ms`: an UNKNOWN
  question.
* A tail after a bare `\r` is a redrawn line (a counter): an anchor still
  makes it a question, but it is an unknown one only when it ends like a
  prompt (`:`, `?`, `]` or `>` and a space), otherwise only after ten times
  `unknown_ms` - a counter that pauses up to that long does not pop a
  question, an engine waiting after one is still shown (a choice of
  session V10, listed in its report: the brief's "never" would have hidden
  such a wait for good).
* A question is raised once per tail; any new byte resets the timers and
  withdraws a question not yet answered (the engine went on).
* Its context is what was printed since the previous answer, the question
  line last; of a redrawn line it keeps the last state, as a console shows.

**Answering.**

* `auto`, or a `check` whose `auto_if` run option is exactly true in the
  run's params: the shell sends the answer at once. The same question (same
  entry, same line) answered by itself three times in a row and asked again
  goes to the operator with a note - nothing is fed to an engine that keeps
  rejecting it.
* `check`, `decision` and unknown questions go to the operator: never
  guessed, never answered by themselves.
* Before an answer is written, what the pipe already holds is read: output
  waiting means the engine went on, and nothing is sent. An answer is one
  line (one trailing line break, as a pasted cell brings, is dropped; any
  other is refused - it would answer the next question too), written as
  UTF-8 + `\n`.
* The log shows the question's line completed with the answer and who gave
  it - `[auto]` / `[operator]`, `, Enter` added for an empty answer - and
  the engine's next output starts a new line. `<run_dir>/prompt_log.jsonl`
  gets one record per answer: `{time, id, anchor, mode, by, answer}` (`id`
  and `anchor` null, `mode` "unknown" for an unknown question; A7 adds
  `label` and `fields` for an answer sent from a panel answer).

**The Question tab** (`ui/question_view.py`). While an operator question
waits, the middle zone gains a third tab, *Question*, shown and focused (the
window asks for attention): the entry's title and help (unknown: "The engine
asks something this version does not know"), the context in a *Context* tab
(monospace, scrolled to the end, the question line highlighted), one line
for the answer with [Send] (Enter sends; empty is the engine's Enter; never
pre-filled - what the operator typed stays only if the same question comes
back after the engine went on: the same entry, or both unknown, its line the
same or continued), and [Cancel run]. The progress display
reads "Waiting for your answer — <title>" through A8's `set_waiting` (shown
also for an action without a progress block) and goes back when answered.
The window is never blocked. The tab goes when no question waits - answered,
withdrawn, the job ended or Cancel - and the tab shown before comes back if
the operator was still on it; the answer field's focus goes to the tab bar,
never down the focus chain into the Engine tab's form. The answer area is replaceable
(`set_answer_area`) and `evidence_tabs` takes more tabs. (A7's panel, §25,
needed the runner changed in two places only, as its brief allowed: the
record's label and fields, the action's input keys for the prompts file.)
The action list marks
a driven action `[questions]` instead of `[console]`.

**Failure and stop.** On a non-zero exit (not a cancel) the job's failure
text is `adapter_error.txt` when the engine wrote one, otherwise the kept
stderr (each line UTF-8, else the locale's code page for that line) -
shown unchanged, plain text, monospace, in a box under the log named by its
run, until the operator starts another run (a run waiting in the queue does
not hide it); the log keeps the `[stderr]` lines and the `adapter_error.txt`
echo as before. Cancel is the existing tree kill,
recorded CANCELLED, and closes a waiting question at once; stdin is never
closed to stop an engine. Closing the window during a driven run kills its
tree and records it CANCELLED at once - nothing could answer it.

**Safety switch.** Settings, "Run interactive engines in a console window",
off by default (`jobs/interactive_in_console`). On: an action with `prompts`
runs exactly as the console path did - its prompts file not even read - and
the action list says `[console]`.

**Equivalence** (architecture §11). The demo `ask` run driven and run in a
console with the same answers writes the same output files (`note.txt`,
`answers.txt`, `outputs.json`, `params.json` byte for byte); the run folders
hold the same files apart from `prompt_log.jsonl` (`manifest.json` and
`_DONE.json` differ in their times and the driven run's `driven` / `prompts`).

Not done here, on purpose: a question written to stderr is not seen (the
HOWTO says to ask on stdout); a partial line left on stdout while the
engine works is shown as an unknown question after `unknown_ms` (the
brief's rule; spec §2.1 would limit unknowns to lines that end like a
prompt - Mohammad to decide).

Code: `core/manifest.py` (the key, its rules, `Engine.prompts_path`),
`core/prompts.py`, `core/prompt_reader.py`, `ui/job_runner.py`,
`ui/question_view.py`, `ui/main_window.py`, `ui/job_panel.py` (the failure
box), `ui/progress_display.py` (`set_waiting`), `ui/engine_panel.py` (the
label), `ui/settings.py`, `ui/settings_dialog.py`. The `_demo` engine's
`ask` action shows every case.
## 25. Amendment A7 (2026-11-26) — the prompt panel

**Problem.** After A6 every question the studio does not answer by itself is
one free line: the operator types the engine's answer grammar by heart, a
typo can crash an engine whose question is unguarded, and the evidence for a
decision (figures, tables) is somewhere in the run folder - or in an earlier
run's, for a stage reused by a redo.

**Decision (spec `docs/specs/engine-geohazard-v2.md` §2.2; gap analysis
§10.2 rows "Generic prompt panel", "K table ... prepared by the adapter",
"Input check dialog"; session V11).** The keys A6 reserved get their meaning:
a prompts entry can give its question typed answers, a header, a layout,
evidence and a row fill. The shell learns no engine word: every text, every
answer and every file comes from the engine's prompts file and its own
evidence command. A prompts file without the new keys behaves exactly as
after A6.

**The keys** (on a `check` or `decision` entry; refused on an `auto` entry and
at the top level - "belongs on an entry"), each refusal naming the file, the
entry and the key (`core/prompt_panel.py`):

```json
{"id": "review", "anchor": "Model review", "mode": "decision",
 "answers": [
   {"label": "Refit with N", "template": "k {n}", "terminal": false,
    "fields": [{"key": "n", "label": "N", "type": "int", "min": 2, "max": 9}]},
   {"label": "Undo", "template": "u", "terminal": false, "enabled_when": "u = undo"},
   {"label": "Adopt", "template": "{method} {k}", "terminal": true,
    "fields": [{"key": "method", "label": "Method", "type": "choice", "choices": ["ward", "kmeans"]},
               {"key": "k", "label": "K", "type": "int", "min": 2, "max": 9}]},
   {"label": "Accept the model shown", "template": "accept", "terminal": true}],
 "header": "The model shown has K = {k}", "header_regex": "Model review \\(K = (?P<k>\\d+)\\)",
 "layout": "decision",
 "evidence": {"figures": ["model/*.png"], "tables": ["model/*.csv"], "records": ["model/*.json"]},
 "evidence_command": "{python} adapter.py evidence --prompt {prompt_id} --out {evidence_dir}",
 "row_fill": [{"file": "k_table.csv", "answer": "Adopt", "map": {"method": "method", "K": "k"}}],
 "free_text": true}
```

* `answers`: label (unique), template (one line; `{key}` placeholders, each
  a field and each field used; `{{` `}}` for braces; "" = the engine's
  Enter), fields, `terminal` (required: false = the same question comes
  back), `enabled_when` (offered only when the question line contains it),
  `proposal` (at most one: the engine's own proposal).
* Fields: `int` and `float` (inclusive `min` / `max`; a float may make a bound
  exclusive with `min_exclusive` / `max_exclusive`), `choice` (`choices`),
  `text` (one non-blank line), `int_list` (distinct integers split by
  `separator`, default ","; `min_items`). No field has a default. An int is
  `[+-]digits`, a float a decimal or scientific literal and finite; int,
  float and text are sent as typed, an int_list as its items joined by the
  separator; the record keeps typed values.
* `header` + `header_regex` (named groups) - re.search on the question line;
  no match, no header (never an error).
* `layout` `check` | `decision`, by default the mode.
* `evidence` globs relative to the run folder with the A8 rules.
* `evidence_command` - the A11 placeholders (`{python}`, `{action}`,
  `{run_dir}`, `{params_file}`, `{input:<key>}`) plus `{prompt_id}` and
  `{evidence_dir}` (`<run_dir>/_evidence/<prompt_id>`); it uses
  `{evidence_dir}` or `{run_dir}`; the entry's id must be a safe folder
  name.
* `row_fill` - a table file name, an answer label, column -> field key.
* `free_text` (default true): false removes "Other answer..." - for a
  question whose bad text would crash the engine; refused without answers.

**The panel** (`ui/prompt_panel.py`; the Question tab keeps A6's answer area
for every other question - an entry without answers, an unknown question -
and shows the panel in its own slot):

* the header (from the question line), then one row per answer the line
  offers: its button and its fields inline, empty at first, validated as the
  operator types (an invalid field is tinted with the reason as tooltip; the
  button stays disabled until every field of it is valid);
* pressing a button CHOOSES the answer: "Will send: <text>" ("(Enter)" for
  an empty text) beside [Send]; nothing reaches the engine before Send, or
  Enter with an answer chosen;
* the `check` layout is the one exception: its proposal (bold) is sent by
  Enter when nothing is chosen - unless the focus is in another answer's
  field or the free line;
* the `decision` layout has no default and **pre-selects nothing**, by
  construction: no field has a default (lists open with no item, a passing
  mouse wheel changes nothing), no Qt default or auto-default button exists
  anywhere (one key handler decides Enter), nothing is chosen on show or
  refresh, the focus goes to the panel itself, and a table row is never
  selected for the operator (only the operator's own selection fills
  fields);
* "Other answer..." (collapsed): the free line, chosen like an answer, one
  line, sent exactly as typed, recorded as in A6;
* author texts are shown as written (plain text; "&" never a shortcut).

**Evidence** (`core/evidence.py`, `ui/evidence_area.py`), as tabs after
*Context*: first the tabs the command writes, then one tab per file the
globs match (figures, then tables, then records, each glob's files sorted;
a file shown once; nothing under `_evidence/`; at most 30). A tab reads its files only
when first shown, with the A9 viewers: one file - one viewer; exactly two
figures - side by side when the tab is wide enough (each at least 320 px and
the viewers' own minimum), otherwise a list and one figure, both kept;
other tabs - a list and one viewer. Tables sort and select one row; a table
or text file over 50 MB is never read, nor is a point cloud. The command's
notes, a failure, a timeout or a row_fill problem show as lines under the
tabs.

**The evidence command** (`ui/evidence_command.py`) runs when a question of
its entry is shown and again each time it comes back after an answer, with
the A11 rules and constants (60 s, the tree killed, stdin closed, never
blocking) but in its own class: its folder is the run's, so it never creates
a scratch folder, writes params or removes anything. Before each start the
shell makes `<run_dir>/_evidence/<prompt_id>/` and deletes only the
`evidence.json` and `adapter_error.txt` an earlier round left there (a file
that cannot be deleted: one line, no start). The contract:

```json
{"tabs": [{"label": "Model figures", "files": ["C:/.../model/criteria.png", "stereonet.png"]},
          {"label": "K table", "files": ["k_table.csv"]}],
 "notes": ["Round 1: the model shown is ward, K = 3."]}
```

both keys optional; a path absolute or relative to that folder (this is how
an earlier, reused run's files are shown); 1 to 20 files per tab, at most 30
tabs; read strictly (UTF-8, 4 MB, strict JSON); a failure's first line is
taken from an `adapter_error.txt` in `{evidence_dir}`. The command writes
nothing into `{run_dir}` itself: `adapter_error.txt`, `adapter_cancelled.txt`
and `outputs.json` there belong to the run. One command at a time: a newer
request waits for the older one's end; an answer sent cancels a running
command; the job ending or the window closing stops it. A question withdrawn
(the engine went on) that comes back as the same question keeps its panel,
its evidence tabs and their command's result - nothing is run again.

**Row fill.** The operator's row selection in a table whose file name a
`row_fill` names (a click or the arrow keys - a focus-in selects nothing)
puts the row's whole values, by column name, into the fields of that answer:
it never chooses the answer and never sends. A missing column or a value a
list does not have is one line.

**The loop.** The window decides what follows an answer once the send has
returned. A panel answer that is not terminal keeps the Question tab: the
focus moves to the tab bar, the panel is disabled with "Waiting for the
engine...", the progress display goes back to normal - until the question
comes back as a fresh panel (choice and fields cleared, header and offered
answers from the new line, context replaced, evidence re-listed, the command
run again; the tab the operator was on is kept) or another question
arrives. A terminal answer closes as in A6, and so does a question withdrawn
while sending (nothing was sent). The job ending or Cancel while waiting
removes the tab. `terminal: false` is safe only when the engine always asks
the same entry again, asks another known question or stops.

**Records.** `prompt_log.jsonl` gains, for an answer sent from a panel
answer, its `"label"` and typed `"fields"`; free text and automatic answers
are recorded as in A6. (`JobRunner.answer` gained a `record` argument and
the prompts file is loaded with the action's input keys - the runner changes
this amendment needed.)

**Width.** A question of an entry that uses the panel's keys gets the
Results tab's room the first time (two thirds of the width; its sizes kept
apart from a V10-style question's, which keeps the sizes as before).

**Not checked by the panel:** an answer whose validity depends on the data
(a K that is not valid, a set id that does not exist, an option the context
offers) - `enabled_when` sees the question line only and bounds are static;
the engine's own re-ask guards those, and a `row_fill` from the engine's own
table gives valid pairs.

Code: `core/prompt_panel.py`, `core/prompts.py`, `core/evidence.py`,
`core/manifest.py` (`render_prompt_command`), `core/progress.py` (the glob
rules), `ui/prompt_panel.py`, `ui/evidence_area.py`,
`ui/evidence_command.py`, `ui/question_view.py`, `ui/main_window.py`,
`ui/job_runner.py`. The `_demo` engine's `ask` action shows every key.

## 26. Amendment A14 (2026-11-27) — live results

**Problem found in use.** A run's results were listed only after it had
ended with exit code 0. During a long run - and above all while the engine
waits for an answer, such as the number of sets K - the files it had
already written could only be found in Explorer (Mohammad's first real
driven run, 2026-11-27: "when the pipeline run and some result generated we
can see it in left panel ... live").

**Decision (Mohammad, 2026-11-27; spec
`docs/specs/shell-live-results-question-look.md` §1, session L1).** An
engine side may keep a small file in its run folder that lists the results
written so far. The shell lists them under the running run in *Results by
run*, and they open in the *Results* tab like any result. It reads that file
and shows the files as they are: it never looks inside a result to decide
anything and never names an engine. A live result is a view of files that
exist, never an artifact: `outputs.json`, `_DONE.json`, provenance,
`finish_run`, `scan_project` and the exit-code rule are exactly as before,
and an action without the block behaves as before.

**Schema.** Per action, beside `progress`:

```yaml
live_outputs:
  file: outputs.live.json   # a path inside the run folder: relative, no '..', no glob
  poll_ms: 3000             # whole number 1000..10000, default 3000
```

**Rules.**

* A refusal names the manifest, the action and the key: any other key; a
  `file` that is not a text, is absolute (a drive or a leading separator
  included), holds `..`, is a pattern (`*`, `?`, `[`, `]`), names a folder
  (ends in `/` or `.`), or is `outputs.json` (in any case, `./` or not, with
  or without the trailing dots and spaces Windows drops); a `poll_ms` that is
  not a whole number from 1000 to 10000; the block on an action without
  outputs.
* **The file** has the shape of `outputs.json`: one object, `{output_key:
  [files]}` (a single path is a one-file list), paths relative to the run
  folder. The engine side rewrites it whenever it likes; it should write it
  whole and replace it in one step, but the shell does not rely on that. On
  Windows the shell's read makes that replace fail for a moment
  (`PermissionError`): the engine side retries a few times, as the `_demo`
  engine does for its status and live files - never failing the run for it.
* **Reading** (`core/live_outputs.py`, no Qt): on each tick the file is read
  whole and closed at once. A missing, partial, unreadable or too large (over
  1 MB) file, or one that is not an object, keeps the last good reading;
  nothing ever raises. A key counts only when the action declares that
  output (an indexed output by its `<key><n>` form); any other key is
  ignored, one log line per key per run ("live results: <file> names <key>,
  which the action does not declare - ignored"). A path counts only when it
  is a text, relative, still inside the run folder once resolved, and a
  regular file. **Stable files only:** a file is shown once its size and
  modification time were the same in two readings in a row (a half-written
  figure is never opened; a 0-byte file that is stable is a file); once
  shown it stays listed, and while it changes again it is "being written". A
  result is listed when at least one of its files is shown; it lists them in
  the live file's order.
* **Polling** (`ui/live_results.py`) starts when the job starts - on every
  launch path: console window, background process, driven - and stops when
  the job ends, after one last reading in which every listed file that
  exists is taken as it is (the process has ended, nothing writes any more).
  It stops when the window closes. A job whose action has no block starts
  nothing.
* **The list.** The running run is the first row from the moment its job
  starts: `<run folder>  ·  running`, with one grey line "no result yet"
  until a result is shown. Its results are grouped as every run's (A9: *Key
  results*, *Other results*, manifest order, the manifest's labels); each
  carries an in-memory artifact built from the live file - the id
  registration would give it (`<run folder>__<key>`), never written. Their
  tooltips start "run in progress — not registered yet", then the caption.
  A new result simply appears. An update touches only its run's row - its
  first reading puts the row in at the top, every other row untouched; then
  in place when the results are the same ones, else its children laid out
  again with a heading the operator closed kept closed and the current row
  kept; it never opens or closes a run, never moves the
  selection and never scrolls the list - the row at the top of the view stays
  there whatever comes in above it (a list at its top stays at its top);
  nothing is redrawn when nothing changed. A scan (start, Refresh, after a
  job) fills the list as before. The context menu is the usual one. **Never
  an input:** the engine panel is given the registered results only.
* **The Results tab.** Under the run line: "Run in progress — this result
  can still change. Updated HH:MM:SS." (the local time of the last change
  seen). When the result gains a file the file list grows and the file shown
  stays selected. A file shown that changes on disk is read again once it is
  stable; meanwhile a line reads "being written — it opens when the engine
  has finished writing it" and the old content stays (a file chosen while it
  is being written is not read until it is stable). A figure read again at
  the same size keeps its zoom and position (`FileViewer.reload`); any other
  viewer shows the file again from the start.
* **When the job ends.** Exit code 0: registration runs as before; the row
  loses "· running" and lists the registered results; a result that was open
  stays open (same id), loses its line, and its file is read again only if
  it changed on disk. Failed or cancelled: the row becomes `<run folder>  ·
  incomplete` with its results in the list's "missing" grey; its tooltip,
  its results' tooltips and the Results tab say "This run did not finish
  (failed | cancelled | interrupted). The result is incomplete and is not
  registered: it cannot be used as an input." This row comes from the scan
  below, run right after the job as after a restart.
* **After a restart.** At each scan (start, Refresh, after a job) a run
  folder without `_DONE.json` is listed as incomplete when the manifest *as
  it is now* still declares `live_outputs` for its recorded engine and action
  and its live file lists at least one file that exists (no stability check).
  The word comes from the run record: cancelled -> "cancelled"; any other
  exit code -> "failed"; no exit code -> "interrupted" (the running job's
  folder is left out: it is listed live). The shell writes nothing for this;
  a run that left no live file is not listed, as before. An incomplete run
  takes its place among the others by its start time (a registered run by
  its latest registration, as in A9).

Decided in session L1 where the spec is silent: the background launch path
is polled too (the spec names the console and driven paths); the last
reading of an ended job takes the files as they are; after a failure the
incomplete row is the scan's, so it is the same row a restart would show; a
result open when its run ends with exit code 0 but that the run did not
register gives way to the placeholder; a file once shown stays listed while
it changes again (1.5's "being written"), so "its stable files" of 1.3 are
the files that were stable once; the place in the list is kept by the row at
the top of the view; a run found by a scan logs no ignored key (the line was
given while it ran); an exit code 0 without `_DONE.json` that was not
cancelled reads "failed".

Code: `core/live_outputs.py`, `core/manifest.py`, `ui/live_results.py`,
`ui/artifact_tree.py`, `ui/results_view.py`, `ui/viewers/figure.py`,
`ui/viewers/file_viewer.py`, `ui/main_window.py`. The `_demo` engine's
`live` action writes a figure, a table and the figure again, with pauses,
keeping its live file up to date; "How it ends" = Failure leaves an
incomplete run.

## 27. Amendment A15 (2026-11-27) — the look of the question panel

**Problem found in use.** In the panel (A7, §25) every answer was one grid
row: a button, then its field labels and boxes on the same line. The title
of a choice and the boxes to type in read as one strip; nothing showed at a
glance which answer was chosen, which one the engine proposed, or which one
ended the run.

**Decision (Mohammad, 2026-11-27; spec
`docs/specs/shell-live-results-question-look.md` §2, session L2).** Each
answer is a card, and the panel ends with a send bar that stays in view.
Behaviour is A6's and A7's, unchanged: fields start empty; nothing is chosen
for the operator in a decision; in a check the proposal is the default and
Enter sends it under the same conditions; an answer can be chosen only when
all its fields are valid; nothing reaches the engine before Send (or Enter
with an answer chosen); the free line, the waiting state, `row_fill`,
`prompt_log.jsonl` and the text sent are as they were; the public names on
`AnswerPanel` stay.

**Schema: one new optional answer key** (the prompts schema stays `1`):

```json
{"label": "Quit — nothing is saved", "template": "q", "terminal": true, "role": "stop"}
```

`role` may only be `"stop"`; any other value is refused, naming the file,
the entry and the answer (`answers[i] ('<label>'): 'role' must be "stop",
not ...`). A stop answer is chosen and sent like any answer. A file without
the key looks and loads as before.

**Rules.**

* **The card** (one per offered answer, one under the other, a visible
  border, a little space between). **Title line:** a round mark (empty /
  filled), the answer's label in bold, then its tags; clicking anywhere on
  the line chooses the answer, as the button did - it is that button
  (`button(label)`, a flat checkable push button whose text is the label).
  **Field area** (an answer with fields): a block with its own background,
  set apart under the title, each field's label directly above its box; the
  box keeps its border and its hint ("whole number at least 1",
  "choose..."). A field holding a value it cannot send keeps A7's mark (its
  tint, the reason as tooltip) and the reasons are also written in one small
  line under the field area: "<field label>: <reason>", "; " between two.
* **States**, never by colour alone. *Chosen*: a thicker border in the
  chosen colour, a light tint of it behind the title line, the mark filled,
  the tag "chosen" - one card at most. *Proposed* (`"proposal": true`): the
  tag "proposed" in the proposed colour, in place of A7's "(proposal)" and
  bold button; in a check it reads "proposed — Enter sends it" exactly while
  Enter would send it (the same decision as `press_enter`, from where the
  focus is: nothing chosen, its fields valid, the focus in the panel and not
  in another answer, on "Other answer..." or in the free line); the tag
  keeps the width of its longer text, so the change never moves the cards
  under a click on another title. *Asks again*
  (`"terminal": false`): a small grey note on the title line, "the engine
  asks again after this answer". *Stop* (`"role": "stop"`): listed last
  (`PanelSpec.offered`: the file's order, the stop answers after the
  others), under a thin line and the heading "Stop the run", the title and
  the card's border in the stop colour.
* **The send bar**: a framed bar under the cards - "Will send:", then the
  text in a monospace bold face ("(Enter)" for an empty one, as before; "(a
  field is not valid)" and "(one line only)" in a plain grey face), and a
  large Send button, filled in the chosen colour while it can be pressed.
  The cards scroll when they do not fit; the bar does not. "Other answer..."
  stays under the bar, lighter than the cards: an arrow and grey text drawn
  by the button itself, never on a style's fill (Windows 11 fills a checked
  tool button with its accent colour).
  The plain answer line of a question without `answers` (A6) gets the same
  bar - with what is typed - and the label "Your answer" above its box.
* **Colours** (`ui/palette.py`, apart from the brand's five, which BRAND.md
  still lists alone): `CHOSEN` `#1F5FA8`, `PROPOSED` `#2E7D32`, `STOP` = the
  brand's `RED_SHADE`. Every colour the panel paints comes from the window's
  own palette (`ui/question_look.question_colours`): a card is the window
  mixed with the box colour, the chosen tint is the card with 14 % of the
  chosen colour, the field area and the bar a few percent of the text
  colour - so they are light on a light theme and dark on a dark one. Each
  text colour is the start value mixed toward white or black until it
  reaches 4.5 : 1 on everything it is drawn on (`palette.readable`): on a
  light theme the start values themselves, on a dark one lighter tones.
  Send keeps `#1F5FA8` with white text (6 : 1) on both. An invalid field's
  box is its own background with 18 % of the brand red (A7 had a fixed light
  pink, unreadable on a dark theme). A box's hint ("whole number at least
  2", "choose...") is made readable on its box, on an invalid box, on the
  field area and on the see-through fill Windows 11 draws a box with (Qt
  draws a hint half transparent - about 4 : 1). A theme change while a
  question shows repaints the panel. `QuestionColours.text_pairs()` lists
  every text and its background; a test computes each pair on six light and
  dark palettes.
* **Keyboard**: from top to bottom - each card's title and fields, the stop
  answers last, then Send, then "Other answer..." and the free line. A
  widget of a card that takes the focus - by Tab from outside the cards, by
  the panel's own focus - is scrolled into view, its whole card when it
  fits; the scroll area leaves room for its bar, so no card's border goes
  under it.

Decided in session L2 where the spec is silent: a title (and its tags and
note) keeps its colour while its answer cannot be chosen yet - the style
would grey a disabled label below 4.5 : 1 - and its round mark is dimmed
instead; the cards ask for at most 36 % of the window's height (at least
200 px) and scroll beyond it, so the evidence above keeps its room; up to
three fields stand side by side, each a third of the card; the reason line
lists only the fields A7 marks (one holding text, or edited once); a passing
mouse wheel over a list that does not have the focus scrolls the cards (the
list still never changes); "Other answer..." keeps A7's text; the V10 line
shows "(one line only)" for a pasted line break while its Send stays
pressable (the runner refuses it, as before); the Context is now scrolled
exactly to its end - `ensureCursorVisible` stopped one line short when the
last line was cut by the edge, which the taller answer area made visible.
The decision pictures use the demo's model review with spec 2.3's own
example stop answer added (the demo's one stop answer, "Quit", belongs to a
question without fields).

Code: `core/prompt_panel.py` (`role`, `ROLES`, `PromptAnswer.stops`,
`PanelSpec.offered`), `ui/palette.py`, `ui/question_look.py` (new: the
colours, `Card`, `TitleButton`, `Text`, `Tag`, `FieldArea`, `Rule`,
`SendBar`), `ui/prompt_panel.py`, `ui/question_view.py`. The `_demo`
engine's `confirm` question lists its "Quit" under "Stop the run".

## 28. Amendment A12 (2026-11-27) — user presets

**Problem found in use.** An engine ships a few presets (geohazard: Audited,
Legacy reproduction, Working set). The operator's own settings for a site -
the ones found after several runs - could only be kept by leaving the form
as it is (A5, §18): they could not be named, kept two at a time, or come
back to after trying something else.

**Decision (Mohammad, 2026-11-27; spec `docs/specs/shell-user-presets.md`,
which replaces the paragraph of `docs/specs/engine-geohazard-v2.md` §2.7).**
In the Preset row of an action with engine presets (A4, §17), **Save as
preset…** keeps the whole form under a name the operator chooses; the user
presets are listed after the engine's; **Delete…** removes one. They are
kept in the project, so they travel with it. User presets sit on top of A4
and A5 and change neither: an engine never learns that they exist, the
engine presets, their files and their rules are unchanged, and an action
without a Preset row is unchanged.

**File.** `<workspace>/presets/<engine>/<action>.json`, one per action -
never QSettings: they are site records and belong to the project.

```json
{"schema": 1,
 "presets": [{"name": "Francon bench 3", "based_on": "audited", "engine_version": "1.10.0",
              "created": "2026-11-27T18:04:11Z", "values": {"kinematics_friction_deg": 34.0}}]}
```

**Rules.**

* `values` is a full snapshot - every field of the form, hidden ones
  included, as the form held them - so a later change of an engine default
  never changes a saved preset. `based_on` is the engine preset in effect
  when it was saved (the chosen engine preset, or the base of the chosen
  user preset). `name` is one line, 1 to 40 characters after trimming, free
  text; unique among the action's user presets without regard to case;
  never an engine preset's name or label. The file is written whole and
  replaced in one step; a save or a delete rewrites only the preset it
  concerns over the file as it is on disk (two studios on one project keep
  each other's presets, as A5), and an entry the studio cannot read is kept
  as it is.
* The list: the engine's presets as before, a separator, then the user
  presets by name. An engine preset stays the default; a user preset is
  never applied by itself. Choosing one applies all its values; the virtual
  field `preset` holds its `based_on`, so that engine preset's rows stay
  visible. Under the row: the base preset's `warning`, if any, and one grey
  line, "Your preset — based on <base label>, saved <local date> with
  <engine name> <version>." - "; the engine is now <version>." when the
  engine's version differs, and "<n> newer setting(s) take the base
  preset's values." for fields the engine added since, which take the base
  preset's value, else the params default. "(modified)" and **Reset to
  preset** work as for an engine preset.
* **Save as preset…** first checks the form as Run does: a field whose text
  cannot be read refuses the save and is named; an empty field, required or
  not, is saved empty. The name dialog says each refusal of the rules; an
  existing user preset's name asks "Replace it?" in the dialog, and Save
  becomes Replace. After saving, the new preset is the chosen one, not
  modified. **Delete…** lists the action's user presets, those that no
  longer fit included, asks for confirmation and removes one; when it was
  the chosen one, the row goes back to its base engine preset, the form
  keeps its values and reads "(modified)". Delete is disabled when there is
  none.
* A user preset that no longer fits - a key the form no longer has, a value
  its field now refuses, a `based_on` the engine no longer ships - is listed
  greyed and cannot be chosen; its tooltip gives the reasons, each naming
  the key. It never disables Run, never affects another preset, and can be
  deleted. A file that cannot be read (corrupt, or another schema - a newer
  one included) is ignored with one log line naming it, never fatal, and
  left untouched: Save as preset… and Delete… are then refused with a
  message naming the file.
* The form remembers (A5): `form_state.json` gains `"preset_user":
  "<name>"` for the action while a user preset is chosen (`preset` is then
  its base); an action showing an engine preset is recorded as before. On
  restore, a user preset that is gone or no longer fits falls back to its
  base engine preset with the remembered values and "(modified)", counted
  in the panel's one-line note.

**Record.** Every engine side receives exactly what it receives for the base
engine preset: `params.json`'s `preset`, the pre-flight's and the import's
params (§23), the evidence command (§25: it reads the run's params.json),
the run folder's suffix `_<base>` (an engine side predicts the folder's name
from it - geohazard's path-length check does) and `visible_when`. Only the
run `manifest.json` names the user preset: beside `preset` (the base) and
`preset_modified` (against the user preset's values) it gains `preset_user`
and `preset_origin: "user"`. A run from an engine preset records exactly
what it did before - no new key. The run's tooltip in the History tab adds
"preset: <name> (your preset, based on <base>)".

**In the same session** (spec §5): a driven job (§24) the operator ended by
a quit answer in the Question tab no longer logs "cancelled in the engine's
own window" - it has no window of its own - but "=== cancelled by your
answer to the engine's question (exit code N) - nothing registered ===". A
job in its own console window keeps its line.

Decided in session V13 where the spec conflicts or is silent:

* the spec's `"preset_user"` in `params.json` ("adapters ignore unknown
  keys") is dropped - Mohammad, 2026-11-27: the geohazard plug copies
  params.json into `form_values.json`, and its "Same as the continued run"
  refuses every key it does not know, so a later redo of a run made from a
  user preset would have been refused. params.json stays byte for byte that
  of a run from the base engine preset;
* an engine preset's name or label is compared without regard to case, as
  the user presets' names are; refusals are said in the dialog's line, Save
  disabled meanwhile (Enter does nothing);
* the grey line's date is the local `YYYY-MM-DD` (unreadable: "(date
  unknown)"), and the version clause is joined with "; ";
* a value its field accepts but the form's box cannot hold exactly also
  makes a preset no longer fit (A11's rule: nothing is clamped or rounded
  silently);
* a name a hand-edited file holds twice: the later entry no longer fits;
  Replace puts the new preset in place of the first and drops the other;
  Delete removes the entries of exactly that name. An entry without a name
  is not listed, kept in the file and said once in the log;
* a name another studio saved meanwhile is not replaced without asking:
  nothing is saved and the status line says so;
* the chosen user preset replaced by another studio (review round): a
  rebuild or a restore keeps it only while its `based_on` is still the
  remembered base - otherwise the base stays in effect with the form's
  values, "(modified)", counted in the note, so the engine preset never
  changes by itself; when the panel reads the file again after a save or a
  delete, the same holds, and a replaced preset on the same base stays
  chosen, "(modified)";
* a user preset's name is plain text wherever it is shown (never markup);
* saving while a user preset is chosen offers its name in the dialog (which
  then asks "Replace it?"); without a project both buttons are disabled
  ("Open a project: your presets are kept in it."); Delete stays enabled for
  a file that cannot be read, so that its refusal is said; the refusals and
  outcomes of Save and Delete are said in the panel's status line;
* a dialog of a user preset holds back a rebuild of the form, as an engine
  command does (§23);
* the History tooltip names the base by its name: the manifest records no
  label.

Code: `core/user_presets.py` (new), `core/form_state.py` (`preset_user`),
`core/runs.py` (`RunRecord.preset`, `RunRecord.preset_user`),
`ui/preset_dialogs.py` (new), `ui/engine_panel.py` (the Preset row,
`current_user_preset`), `ui/job_runner.py` (`JobRequest.preset_user`, the
manifest keys, `DRIVEN_QUIT_LINE`), `ui/job_panel.py` (the tooltip).
