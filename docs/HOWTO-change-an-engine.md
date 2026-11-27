# How to change an engine (or add one)

The everyday answer to "I want to change something — where do I go?".

## Three boxes

1. **The science** — the algorithms, in their own folders:
   `../tlsphoto`, `../ricp/ricp`, `../geohazard-pipeline` (each its own GitHub
   repo), and `engines/condition`, `engines/preprocess` inside this repo.
2. **The plug** — `engines/<name>/`: `engine.yaml` (actions, inputs, outputs),
   `params_*.json` (what the form shows), `adapter.py` (builds the command,
   writes `outputs.json`). No science here.
3. **The app** — `app/lithocloud/`: window, artifact tree, job runner. No
   science here either.

Changing box 1 leaves boxes 2 and 3 alone, as long as the engine still takes
the same kind of input and produces the same kind of output. That is the whole
point of the design.

## Where does my change belong?

| I want to... | Folder to open Claude Code in | Also needed? |
|---|---|---|
| change how an algorithm works | that engine's own repo | nothing, if inputs/outputs/CLI flags are unchanged |
| add a new option (new CLI flag) | that engine's own repo | then a short session here: add the field to `params_*.json`, pass it in `adapter.py` |
| show/hide/rename a form field | this repo, `engines/<name>/` | no — the science is untouched |
| add a new action (e.g. split one action into four) | usually both repos | one session each, never mixed |
| add a whole new engine | new `engines/<name>/` here (+ its own repo if large) | none — discovery finds it at startup |
| change the app (viewers, tree, buttons) | this repo, `app/` | no engine is touched |

## The recipe

1. **Decide first** — discuss in the Cowork chat; a spec goes in `docs/specs/`.
2. **Open Claude Code in the folder that owns the change** (one folder per
   session — never let a session reach into a sibling repo).
3. **State permission explicitly** for anything that alters behaviour:
   *"I approve this logic change: ... Keep everything else identical. Run the
   current code on sample data first and save the outputs, then show me the
   difference."*
4. **Test in the app** — `lithocloud.bat`, run that engine on a small cloud.
   Old runs stay on disk, so old and new results can be compared.
5. **Commit and push in that repo** — each repo has its own history.
6. **Report back** in the Cowork chat; the decision gets recorded.

## Rules that keep this safe

- No algorithm, default, seed or tolerance changes without the explicit
  permission sentence in that session (CLAUDE.md rule 2).
- Every behaviour change gets a before/after comparison on the same data.
- One folder per session; boxes never reach into each other.

## Giving an action presets (amendment A4, 2026-11-09)

A preset is a named set of values for an action's params file — "Audited",
"Legacy reproduction" — that the operator picks from a *Preset* row above the
form. It lives in box 2 (the plug), next to the params file:

1. Write `engines/<name>/presets_<action>.json`:

   ```json
   {
     "schema": 1,
     "default": "audited",
     "presets": {
       "audited": {"label": "Audited (default)",
                   "values": {"kinematics_friction_deg": 34.0}},
       "legacy_aug2026": {"label": "Legacy reproduction (Aug 2026)",
                          "warning": "Reproduces the August 2026 results; not for new analyses.",
                          "values": {"kinematics_friction_deg": 34.0}}
     }
   }
   ```

   Names are `[a-z0-9_]+` (they end up in the run folder name). Every key of
   `values` must be a field of the action's params file, and its value must
   pass that field's own type / bounds / choices check; `warning` is optional
   and is shown as an amber line under the row. `values` may be partial: the
   fields it names take its values, every other field returns to the params
   default when the preset is applied.
2. Declare it in `engine.yaml`, under the action, beside `params`:
   `presets: presets_<action>.json`.
3. **Reserved field name.** The params file of an action with presets must
   not declare a field called `preset`: the shell exposes the current preset's
   name under that name to `visible_when`, so a params file may show a row
   only under some presets with
   `"visible_when": {"field": "preset", "in": ["legacy_aug2026"]}`.
4. What the engine sees: `params.json` carries an extra `"preset": "<name>"`
   key (adapters ignore unknown keys), the run `manifest.json` carries
   `preset` and `preset_modified`, and the run folder name ends in
   `_<preset>`. An action without presets gets none of this.

The shell's own `_demo` engine has a two-preset example
(`engines/_demo/presets_run.json`); the loader's rules are in
`app/lithocloud/core/presets.py`.

## Naming and explaining your results (amendment A9, 2026-11-24)

Double-clicking a result opens it in the studio's *Results* tab (figures,
tables, JSON records and text; a point cloud is never loaded - it gets a card
with its size, *Open in CloudCompare* and *Show in Explorer*). Four
optional keys on an output in `engine.yaml` decide how it is listed and what
the operator reads beside it. They live in box 2 (the plug); the shell shows
them as written and never reads meaning into them.

```yaml
    outputs:
      - key: joint_sets
        type: table
        label: Joint sets                # instead of the key "joint_sets"
        caption: >
          One row per joint set: mean dip / dip direction, Fisher K and the
          number of facets. Sets are numbered by size.
        first: true                      # listed under "Key results"
      - key: labeled_cloud
        type: pointcloud
        label: Labelled cloud
        optional: true                   # written only when the operator asks
```

- **`label`** — the result's name in the list and at the top of the view.
  One line, at most 40 characters. Without it the output key is shown. An
  `indexed` output's label is followed by each result's number
  (`Transform 1`, `Transform 2`).
- **`caption`** — how to read the result: a sentence or a short paragraph.
  It is shown above the result and as the first lines of its tooltip. A YAML
  folded block (`>`) is fine.
- **`first: true`** — the result is listed under its run's *Key results*,
  above the others. Both groups keep the order of `outputs` in the manifest,
  so put the outputs in the order the operator should look at them.
- **`optional: true`** — the engine may not write this output (a figure
  behind a tick box, a cloud written on request). The run then gets no
  "declared output missing" warning for it. Leave it off for an output that
  must always be there: its absence is worth a warning.

The texts are read from the manifest as it is **now**, so improving a
caption also improves it for old runs. Renaming or removing an output key
leaves old runs listed under the old key, without a caption — never an
error. An output's files are shown by extension: `.png`/`.jpg`, `.csv`/`.tsv`
(and `.txt` tables), `.json`/`.jsonl`, `.md`/`.log`/`.txt`; any other file
gets its name, size and *Show in Explorer*. Every file of a `pointcloud`
output is left to CloudCompare. Register several files under one output when
they belong together (a figure's panels, a table and its notes): the view
lists them, first file selected.

The shell's own `_demo` engine shows every case (`engines/_demo/engine.yaml`,
action `results`); the rules are in `app/lithocloud/core/manifest.py`.

## Showing progress (amendment A8, 2026-11-24)

An engine that knows how far it is can say so: it rewrites a small JSON file
in its run folder, and the job panel shows it while the job runs - a bar,
"stage i of n", the step and its detail, the elapsed time. Declare the file
under the action in `engine.yaml`:

```yaml
    progress:
      file: "*/status.json"        # glob relative to the run folder; newest wins
      schema: status-1             # the file's "schema" must equal this
      poll_ms: 1000                # 250..5000
      fields: {state: state, stage: phase, step: activity, fraction: fraction,
               done: done, total: total, detail: note, elapsed_s: seconds}
      terminal: [done, error]
      stages: [prepare, compute, write]
```

and have the engine replace the whole file at each change (write a
temporary file, then `os.replace`), for example:

```json
{"schema": "status-1", "state": "running", "phase": "compute",
 "activity": "fitting planes", "fraction": 0.42, "done": 420, "total": 1000,
 "note": "patch 420 of 1000", "seconds": 61.8}
```

Only `state` is required; a key the block does not map is never read. A
`fraction` of `null` gives a busy bar (an adaptive loop with no total). The
file never decides the result - the exit code does - and a missing or
half-written file just keeps the last display. On Windows `os.replace` can
fail for a moment while the studio reads the file: retry briefly or skip
that write. The `_demo` engine's `progress` action is a working example.

A text slot can also be **composed** from several keys (`step`, `sub` and
`detail` only): give a list of templates instead of one key. A template is
shown only when every key it names in braces is present and not null, and
the shown ones are joined by one space:

```yaml
      fields: {state: state, step: task,
               sub: ["{method}", "K={K}", "({k_index} of {k_total})"]}
```

`{"task": "joint sets", "method": "watson", "K": 3, "k_index": 2, "k_total":
5}` then reads "joint sets  ·  watson K=3 (2 of 5)"; with only `K`,
`k_index` and `k_total` null it reads "joint sets  ·  watson", and with
`method` null too only the task shows.

## Marking a field as required (amendment A13, 2026-11-24)

In the params file (version 2), a field the run cannot do without gets
`"required": true`: its label turns red with " *", an empty field gets a red
border, and Run does not start while it is empty ("Fill first: ..."). A field
that most runs need but some may leave empty gets `"required": "confirm"`
and, ideally, a `"required_note"` - one sentence on why it is needed and when
it may stay empty; Run then asks once ("<label> is empty. <note>", Fill it /
Run anyway).

```json
{"key": "site", "label": "Site name", "type": "str", "default": "", "required": true},
{"key": "tag", "label": "Run tag", "type": "str", "default": "", "required": "confirm",
 "required_note": "It names this run's summary; leave it empty for a quick test."}
```

Only fields that can be empty may be required: `str`, the list types
(`edge_list`, `xyz_list`, `indexed_xyz_list`) and the A10 types
(`record_list`, `number_tuple`); a number, a tick box or a choice always
holds a value and is refused. A field hidden by
`visible_when` is never required. The engine's own checks still run - the
shell only stops the obvious omissions.

## Rows of numbers and number tuples (amendment A10, 2026-11-25)

Two field types for values that are not one number or one text (params file
version 2). **Rows of named numbers** - a table the operator fills in place:

```json
{"key": "sets", "label": "Excluded sets", "type": "record_list", "default": [],
 "columns": [
   {"key": "id", "label": "Set", "type": "int", "min": 0, "optional": true},
   {"key": "dip", "label": "Dip (deg)", "type": "float", "min": 0, "max": 90},
   {"key": "dip_direction", "label": "Dip direction (deg)", "type": "float",
    "min": 0, "max": 360, "max_exclusive": true}]}
```

The engine receives a list of objects, e.g. `[{"id": 3, "dip": 62.0,
"dip_direction": 135.0}, {"dip": 10.5, "dip_direction": 300.0}]` - an
optional cell left empty is simply absent from its row. `min_exclusive` /
`max_exclusive` make a bound exclusive.

**Two or three numbers** in boxes of their own, which may all stay empty:

```json
{"key": "point", "label": "Reference point", "type": "number_tuple", "default": null,
 "count": 3, "labels": ["E", "N", "Z"], "browse": true}
```

The engine receives `[607760.5, 5047840.25, -10.0]`, or `null` when every
box is empty; some boxes filled and others empty never reaches it (Run names
the empty boxes). `min` / `max` are one number for every box or a list with
one per box; `browse: true` adds Browse..., which reads the first numbers of
the first line of a small text file whose first word is a number. Both types
check presets and defaults the same way, and both can be `required`.

## Checking before a run and showing the config (amendment A11, 2026-11-25)

An engine can check the form before a run starts, show the config a run
would get, and read a config file back into the form. Declare a command for
each under the action in `engine.yaml` - both are optional:

```yaml
    preflight: "{python} adapter.py check --params {params_file} --out {run_dir}"
    import_config: "{python} adapter.py import --file {json_file} --out {run_dir}"
```

The studio runs the command in a fresh folder (`{run_dir}`), with the form's
values in `{params_file}` - exactly the params.json a run gets - and reads
the one file the command writes there. Exit 0 once that file is written and
say any problem inside it: a non-zero exit, a missing or malformed file, or
more than 60 s means "the check could not run" (the operator may still run).
A first line in `adapter_error.txt` is shown as the reason.

`preflight.json`:

```json
{"ok": false,
 "errors": ["The reference point is 40 km from the cloud."],
 "warnings": [{"text": "9.6 M points may need 40 GB at stage 05.",
               "fix": {"label": "Stop after 04_edges", "set": {"to_stage": "04_edges"}}}],
 "notes": ["Checked 12 settings."],
 "config_file": "config.json"}
```

`ok` is false exactly when there are errors. Errors stop the run; warnings
are asked about (Run anyway / Cancel), and a fix's button sets its values in
the form and runs the check again; notes go to the log. `config_file` names
the config a run would get, in the folder: *Preview config* shows it and
*Export...* saves it byte for byte. Every key but `ok` may be left out.
`import.json`:

```json
{"values": {"to_stage": "04_edges", "seed": 42}, "notes": ["assume_yes was not read."]}
```

or `{"error": "Not a config file: ..."}`, which is shown as it is. The
values must be keys of the action's params file and pass its checks (a run's
`"preset"` key is ignored), or the whole import is refused; they replace the
form like a preset. Fix and import values must also fit the form exactly -
at most 6 decimals, a float within its box (+-1e12 when unbounded), an int
within its box (+-2e9 when unbounded), a text of at most 32767 characters
(an emoji or another character beyond the Basic Multilingual Plane counts
twice) - or the fix is not offered and the import refused: nothing is rounded
or clamped. A ten-line check, stdlib only:

```python
import json, sys
from pathlib import Path

_, _, _, params_file, _, folder = sys.argv          # adapter.py check --params <file> --out <folder>
params, out = json.loads(Path(params_file).read_text(encoding="utf-8")), Path(folder)
errors = [] if params["message"].strip() else ["Message is empty."]
warnings = [] if params["rows"] <= 1000 else [
    {"text": "Many rows.", "fix": {"label": "Use 1000 rows", "set": {"rows": 1000}}}]
(out / "config.json").write_text(json.dumps(params, indent=2), encoding="utf-8")
answer = {"ok": not errors, "errors": errors, "warnings": warnings, "config_file": "config.json"}
(out / "preflight.json").write_text(json.dumps(answer), encoding="utf-8")
```

The `_demo` engine's `check` action is a working example of both commands
(`engines/_demo/demo_engine.py`, `preflight` and `import`).

## Letting LithoCloud answer your engine's questions (amendment A6, 2026-11-26)

An interactive engine asks its questions with `input()` in its own console
window. Give the action a prompts file and LithoCloud runs it inside the
studio instead: it answers the routine questions itself, shows the others
in its *Question* tab, and never guesses. Your engine's code does not change.

```yaml
  - id: run
    interactive: true
    prompts: prompts_run.json     # next to engine.yaml
```

`prompts_run.json` names each question by a piece of text from its line -
the anchor - and says who answers it:

```json
{"schema": 1, "settle_ms": 800, "unknown_ms": 3000,
 "prompts": [
   {"id": "grid", "anchor": "default grid", "mode": "auto", "answer": "",
    "title": "Default grid", "help": "Answered with Enter."},
   {"id": "mapping", "anchor": "column mapping", "mode": "check",
    "auto_if": {"param": "accept_mapping", "answer": "y"},
    "title": "Column mapping", "help": "Check the proposed columns."},
   {"id": "face", "anchor": "Which set is the face?", "mode": "decision",
    "title": "Face set", "help": "Type the number of the face set."}]}
```

The three modes:

- **`auto`** - LithoCloud sends `answer` at once ("" is the engine's own
  Enter). For questions the form already decided. If your engine rejects
  it and asks the very same line again three times in a row, the fourth
  time goes to the operator - nothing is fed to it endlessly.
- **`check`** - the operator confirms in the Question tab. With `auto_if`, a
  bool field of the action's params file (a run option such as "Accept
  input proposals"): when it is ticked for the run, `answer` is sent by
  itself.
- **`decision`** - always the operator; never answered by itself.

A question no entry knows is shown to the operator too ("The engine asks
something this version does not know"), with what your engine printed since
the previous answer. Every answer lands in the log, marked `[auto]` or
`[operator]`, and in `<run_dir>/prompt_log.jsonl`.

The anchor is searched inside the question's line - it does not have to end
it, so a line with numbers in it (`Radius? [enter = 2.00 m / 0 = skip]: `)
can be matched by its fixed part. Choose text that appears only in the
question, never in a line your engine prints: a printed line can sit
unfinished in the pipe for a moment, and an `auto` anchor in it would be
answered. Two entries may share an anchor only if they are identical apart
from their id; an anchor that contains an earlier entry's anchor is refused
(the earlier one would always win). `settle_ms` is how long the line must be
quiet before it counts as a question; `unknown_ms` how long before a line no
entry knows is shown.

What your engine must do - plain Python already does all of it:

1. **Ask on stdout, as the last unfinished line, and flush.**
   `input("...: ")` does all three. LithoCloud recognises a question only
   as the unfinished last line of stdout: `print(question)` followed by a
   bare `input()` leaves nothing unfinished and is never seen (the run just
   waits), and a question written to stderr is never seen either.
2. **Read one line per question.** The answer arrives as one line of UTF-8
   text and a line break (LithoCloud sets `PYTHONIOENCODING=utf-8` and
   `PYTHONUNBUFFERED=1` for the run).
3. **Write errors to stderr and exit non-zero.** On a failed run the operator
   sees `adapter_error.txt` if you wrote one, otherwise what you wrote on
   stderr (its last megabyte) - unchanged, monospace. Exit 0 only when the
   run succeeded.
4. **Finish every other line.** A line left unfinished while the engine
   works (`print("Computing...", end="")`) looks like a question after
   `unknown_ms`. A counter redrawn with `"\r"` is shown as a question only
   after ten times `unknown_ms` of quiet (sooner if its text ends like a
   prompt, in `: `, `? `, `] ` or `> `); end it with a newline before the
   next question.

Cancel kills the run's process tree, as always; closing the studio during a
driven run does the same. Settings has a switch, "Run interactive engines in
a console window", that puts every interactive engine back in its own
console window, exactly as before.

The `_demo` engine's `ask` action is a working example: its
`prompts_ask.json` answers one question itself, a second when "Accept input
proposals" is ticked, shows a decision and a question no entry knows, and
its mode `refuse` shows the failure text.

## Giving a question buttons and evidence (amendment A7, 2026-11-26)

A question the operator answers (mode `check` or `decision`) can offer its
answers as buttons with typed fields, show which item it is about, and show
the figures and tables the operator needs - all from keys on its entry in
the prompts file. The operator never has to know your answer grammar, and a
value your engine cannot read cannot be sent.

**`answers`** - one button per answer; `{key}` in the template is a field:

```json
"answers": [
  {"label": "Refit with N", "template": "k {n}", "terminal": false,
   "fields": [{"key": "n", "label": "N", "type": "int", "min": 2, "max": 9}]},
  {"label": "Adopt", "template": "{method} {k}", "terminal": true,
   "fields": [{"key": "method", "label": "Method", "type": "choice", "choices": ["ward", "kmeans"]},
              {"key": "k", "label": "K", "type": "int", "min": 2, "max": 9}]},
  {"label": "Undo", "template": "u", "terminal": false, "enabled_when": "u = undo"},
  {"label": "Keep the proposal", "template": "", "terminal": true, "proposal": true}]
```

Field types: `int`, `float` (`min` / `max`, inclusive; `"min_exclusive":
true` / `"max_exclusive": true` for "strictly"), `choice` (`choices`),
`text`, `int_list` (`"separator": ","`, `"min_items": 2`; each value once).
Pressing a button shows "Will send: ..." and only Send sends - except in the
`check` layout, where Enter sends the proposal at once. `terminal: false`
means your engine will ask the same question again (the panel waits for it,
then shows a fresh copy): use it only when the engine always asks again,
asks another known question, or stops. `enabled_when` offers the answer
only when the question line contains that text.

**`role`** (amendment A15) - `"role": "stop"` on an answer that ends the run
(a quit, an abort): the panel lists it last, under a thin line and the
heading "Stop the run", its title in red. It is chosen and sent like any
other answer. `"stop"` is the only value; a file without the key looks and
loads as before.

```json
{"label": "Quit — nothing is saved", "template": "q", "terminal": true, "role": "stop"}
```

**`header` / `header_regex`** - which item the question is about, from the
question line:

```json
"header": "Set {set}: the engine proposes {value} m",
"header_regex": "Set (?P<set>\\d+): use the proposed spacing (?P<value>[0-9.]+) m"
```

**`layout`** - `"check"` (compact; Enter sends the proposal) or `"decision"`
(nothing pre-selected, ever); by default the entry's mode.

**`free_text`** - `false` removes the "Other answer..." free line. Use it on a
question your engine reads without a guard (`float(input())`): then only a
valid typed value can be sent.

**`evidence`** - files in the run folder, one tab each (`**` allowed, as for
progress files):

```json
"evidence": {"figures": ["**/stereonet_*.png"], "tables": ["model/*.csv"], "records": ["model/*.json"]}
```

**`evidence_command`** - your own command builds evidence while the question
waits (a table computed from your CSVs, files of an earlier run reused by a
redo):

```json
"evidence_command": "{python} adapter.py evidence --prompt {prompt_id} --out {evidence_dir}"
```

It runs when the question is shown and each time it comes back, and writes
`evidence.json` into `{evidence_dir}` (made for it):

```json
{"tabs": [{"label": "Model figures", "files": ["C:/runs/r1/model/criteria.png", "stereonet.png"]},
          {"label": "K table", "files": ["k_table.csv"]}],
 "notes": ["Round 1: the model shown is ward, K = 3."]}
```

A path is absolute or relative to `{evidence_dir}`; a tab of exactly two
figures shows them side by side. Exit 0 once evidence.json is written; on a
problem exit non-zero and say why in `adapter_error.txt` in
`{evidence_dir}` - never in `{run_dir}` itself, whose `adapter_error.txt`,
`adapter_cancelled.txt` and `outputs.json` decide the run's result. It may
take 60 s.

**`row_fill`** - selecting a row in one of those tables fills an answer's
fields (it never sends):

```json
"row_fill": [{"file": "k_table.csv", "answer": "Adopt", "map": {"method": "method", "K": "k"}}]
```

What the panel cannot check: a value whose validity depends on your data (a
K that is not valid, a set that does not exist). Your engine's own re-ask
guards those - and a `row_fill` from your own table gives the operator valid
pairs. Every answer sent from a button is recorded in
`<run_dir>/prompt_log.jsonl` with its label and field values.

The `_demo` engine's `ask` action uses every key: `engines/_demo/prompts_ask.json`
and the `evidence` command in `demo_engine.py`.
