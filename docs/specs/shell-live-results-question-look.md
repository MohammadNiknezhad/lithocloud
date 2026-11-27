# Live results and a clearer question panel

Spec for three sessions: **L1** (shell — live results), **L2** (shell — the
look of the question panel), **L3** (geohazard plug — uses both).

Written 2026-11-27 after Mohammad's first real run through driven mode
(GitHub = laptop at `d697103`, suite 4220 passed). His two requests:

1. *"when the pipeline run and some result generated we can see it in left
   panel (result by run) live and user can check it, it is very use full for
   example when user want choose number of K"* — the more important one.
2. *"when in the process code ask the question the choices should be more
   obvious in terms of visualization … other color would help, also the tilte
   of choices and the box for put the answer should be easy distinguished"*.

He approved the design below on 2026-11-27 (a sketch of the panel and the
behaviour of live results). Nothing here changes what an engine computes,
what a run registers, or what is sent to an engine.

## 0. Boundaries

* The shell stays engine-neutral: it reads a file an engine side writes and
  shows it. It never looks inside a result file to decide anything and never
  names geohazard.
* `../geohazard-pipeline`, `../ricp`, `../tlsphoto` are read-only.
* L1 and L2 touch `app/`, `tests/`, `docs/` and the dev-only `engines/_demo`
  — no other engine. L3 touches `engines/geohazard`, its tests and docs —
  no `app/` file.
* Registration is untouched: `outputs.json`, `_DONE.json`, provenance and
  the exit-code rule stay exactly as they are. A live result is a *view* of
  files that exist; it is never an artifact.

## 1. Amendment A14 — live results (session L1)

**Problem.** A run's results are listed only after it has ended with exit
code 0. During a long run — and above all while the engine waits for an
answer, such as the number of sets K — the files already written can only
be found in Explorer.

**Decision.** An engine side may keep a small file in the run folder that
lists the results written so far. The shell lists them under the running
run in *Results by run*, and they open in the *Results* tab like any result.

### 1.1 Manifest

Per action, beside `progress`:

```yaml
live_outputs:
  file: outputs.live.json   # a path inside the run folder: relative, no '..', no glob
  poll_ms: 3000             # whole number 1000..10000, default 3000
```

Refused (naming the manifest, the action and the key): any other key; a
`file` that is absolute, leaves the run folder, is a pattern, or is
`outputs.json`; a `poll_ms` outside the range; the block on an action
without outputs. An action without the block behaves exactly as today.

### 1.2 The file

The same shape as `outputs.json`: one object, `{output_key: [files]}` (a
single path is accepted as a one-file list), paths relative to the run
folder. The engine side rewrites it whenever it likes while it runs; it
should write it whole and replace it in one step, but the shell does not
rely on that.

### 1.3 Reading (`core/`, no Qt)

On each tick the file is read whole and closed at once.

* A missing, partial, unreadable or too large (over 1 MB) file, or one that
  is not an object, keeps the last good reading. Nothing ever raises.
* A key counts only when the action declares that output (an indexed output
  by its `<key><n>` form). Any other key is ignored — one log line per key
  per run, never a failure.
* A path counts only when it is a text, relative, still inside the run
  folder once resolved, and a regular file on disk.
* **Stable files only.** A file is shown once its size and modification
  time were the same in two readings in a row. This is how a half-written
  figure is never opened. A 0-byte file that is stable is a file.
* A result is listed when at least one of its files is stable; it lists its
  stable files, in the file's order.

### 1.4 The list (*Results by run*)

* The running run is the first row from the moment the job starts:
  `<run folder>  ·  running`. Before its first result: one grey line,
  "no result yet".
* Its results are grouped as every run's are (A9): *Key results*, *Other
  results*, manifest order, the manifest's labels; captions in the tooltip,
  whose first line reads "run in progress — not registered yet".
* A new result simply appears. An update never opens or closes a run, never
  moves the selection and never scrolls the list. Nothing is redrawn when
  nothing changed.
* The context menu is the usual one (Show in Explorer; Open in CloudCompare
  for a point cloud).
* **Never an input.** A live result is not offered in any input list of the
  engine panel. Only registered results are.

### 1.5 The Results tab

* Under the run line: "Run in progress — this result can still change.
  Updated HH:MM:SS." (local time of the last change seen).
* When the result gains a file, the file list grows; the file being shown
  stays selected.
* When the file being shown changes on disk, it is shown again once it is
  stable — the viewer keeps its place where it can (a figure of the same
  size keeps its zoom). While it is changing: "being written — it opens
  when the engine has finished writing it".

### 1.6 When the job ends

* **Exit code 0.** Registration runs as today. The run's row loses
  "· running" and now lists the registered results. A result that was open
  stays open (same id `<run folder>__<key>`) and loses its "in progress"
  line.
* **Failed or cancelled.** The row becomes `<run folder>  ·  incomplete`,
  with the results as last read, shown in the list's "missing" grey. Its
  tooltip and the Results tab say: "This run did not finish (failed |
  cancelled | interrupted). The result is incomplete and is not registered:
  it cannot be used as an input."
* **After a restart.** At each scan (start, Refresh, after a job) a run
  folder without `_DONE.json` is listed as incomplete when the manifest *as
  it is now* still declares `live_outputs` for its recorded engine and
  action and its live file lists at least one file that exists. The status
  word comes from the run record: cancelled → "cancelled"; a non-zero exit
  code → "failed"; no exit code and not the running job → "interrupted".
  No stability check (nothing writes any more). The shell writes nothing
  for this. A run that left no live file is not listed — as today.
* An incomplete run takes its place among the others by its start time.

### 1.7 Polling

Starts when the job starts (both launch paths: console window and driven),
stops when the job ends, after one last reading. Stops when the window
closes. A job whose action has no block starts nothing.

### 1.8 Demo and tests

* `engines/_demo`: one new action that writes a figure, then a table, then
  rewrites the figure, with pauses, keeping its live file up to date; one
  setting makes it end with a failure, so the incomplete case can be tried.
* Tests (new files; a wait is always on a condition, never a fixed sleep):
  the reading rules one by one (bad file, undeclared key, path outside the
  run folder, unstable then stable, a file that changes after being
  listed); manifest refusals; the list (appears at start, grows, keeps
  expansion / selection / scroll, no live result among the inputs); the
  Results tab (opens, file list grows, reloads on change); the two endings;
  the incomplete run found again by a fresh window; an action without the
  block unchanged.

### 1.9 Fixed texts

`·  running` · `·  incomplete` · "no result yet" · "run in progress — not
registered yet" · "Run in progress — this result can still change. Updated
HH:MM:SS." · "being written — it opens when the engine has finished writing
it" · "This run did not finish (…). The result is incomplete and is not
registered: it cannot be used as an input."

## 2. Amendment A15 — the look of the question panel (session L2)

**Problem.** In the panel (A7) every answer is one grid row: a button, then
its field labels and boxes on the same line. The title of a choice and the
boxes to type in read as one strip; nothing shows at a glance which answer
is chosen, which one the engine proposes, or which one ends the run.

**Decision.** Each answer is a card. Behaviour is unchanged.

### 2.1 What does not change

Everything A6 and A7 say about behaviour: fields start empty; nothing is
chosen for the operator in a decision; in a check the proposal is the
default and Enter sends it under the same conditions; an answer can be
chosen only when all its fields are valid; nothing reaches the engine
before Send (or Enter with an answer chosen); the free line; the waiting
state; `row_fill`; `prompt_log.jsonl`; the text that is sent. The public
names tests use on `AnswerPanel` stay.

### 2.2 The card

* One card per offered answer, one under the other, each with a visible
  border and a little space between cards.
* **Title line:** a round mark (empty / filled), the answer's label in
  bold, then its tags. Clicking the title line chooses the answer, as the
  button did.
* **Field area** (only for an answer with fields): a block inside the card
  with its own background, clearly set apart from the title. Each field has
  its label directly above its box; the box has a visible border and keeps
  its hint ("whole number at least 1", "choose…").
* A field holding a value it cannot send keeps its mark, and its reason —
  today only a tooltip — is also written in one small line under the field
  area.
* **Chosen:** a thicker border in the *chosen* colour, a light tint of it
  behind the title, the round mark filled, the tag "chosen". Exactly one
  card at most.
* **Proposed** (`"proposal": true`): the tag "proposed" in the *proposed*
  colour (it replaces the text "(proposal)"); in a check it reads
  "proposed — Enter sends it" while Enter would send it.
* **Asks again** (`"terminal": false`): a small grey note on the title
  line, "the engine asks again after this answer".
* **Stop answers:** see 2.3.
* State is never shown by colour alone: there is always a tag or a mark.

### 2.3 One new optional answer key: `role`

```json
{"label": "Quit — nothing is saved", "template": "q", "terminal": true, "role": "stop"}
```

`role` may only be `"stop"`. Answers with it are listed last, under a thin
line and the heading "Stop the run", their title in the *stop* colour.
Nothing else differs — they are chosen and sent like any answer. A prompts
file without the key looks and loads as before (the prompts schema stays
`1`); any other value is refused, naming the file, the entry and the answer.

### 2.4 The send bar

A framed bar under the cards, always in view (the cards scroll when they
do not fit, the bar does not): "Will send:" then the text in a monospace
bold face — "(Enter)" for an empty one, as today — and a large **Send**
button, filled in the *chosen* colour when it can be pressed.
"Other answer…" stays under the bar, lighter than the cards. The plain
answer line of a question without `answers` (A6) gets the same bar and the
label "Your answer" above its box.

### 2.5 Colours

Named once in `ui/palette.py`, apart from the brand colours (the brand has
one hue, the ÉTS red, already used for required and invalid fields):

| Name | Use | Start value |
|---|---|---|
| chosen | border, tint, tag and Send button of the chosen answer | `#1F5FA8` |
| proposed | the "proposed" tag | `#2E7D32` |
| stop | title of a stop answer, border of its card | brand `RED_SHADE` |

Tints are mixed from the window's own background, not fixed light colours,
so the panel reads on a light and on a dark Windows theme. Every text on
its background reaches a contrast of at least 4.5 : 1 in both; a test
computes it.

### 2.6 Tests and pictures

* Tests: the A7 behaviour suite passes untouched in meaning; new tests for
  the card states (chosen / proposed / asks again / stop group / invalid
  reason line), the `role` key (accepted, refused, absent), the pinned send
  bar, the contrast rule in both themes, keyboard order top to bottom.
* Pictures for review, rendered off screen and committed under
  `docs/specs/screens/`: a decision with nothing chosen, the same with an
  answer chosen and a stop group, a check with its proposal — light theme —
  and the first one in a dark theme. L1 adds two: the list with a running
  run, and a live result open.

## 3. Session L3 — the geohazard plug (1.9.1 → 1.10.0)

* `live_outputs:` on `run` and `redo_stage` (not on `stereonets`).
* While the engine runs, the adapter — already the engine's parent process
  — rewrites `outputs.live.json` in the job folder every few seconds and
  once more when the engine ends, however it ends. Written whole, replaced
  in one step.
* Its content is what `collect_outputs` would return at that moment — the
  same table, the same `only_when` and skip rules — with one difference:
  while stage 03 is not finished, the methods are found from the method
  folders that exist (as the evidence command already does), not from
  `03_facets/_DONE.json`, which is not written yet. This is what makes the
  criteria plots, the stereonets and the K tables openable while the
  joint-set question waits.
* After exit code 0 the last live file and `outputs.json` list the same
  files (a test).
* `"role": "stop"` on the answers whose engine meaning is to quit — taken
  from the interface description through the overlay and the generator,
  never typed into `prompts_run.json` by hand.
* No change to what is launched, to any config key, to the answers sent, or
  to the pipeline.

## 4. Order and what Mohammad sees after each

| Session | Module | After it |
|---|---|---|
| L1 | shell | live results work on the demo engine; pictures to review |
| L2 | shell | the new question panel on every engine with questions |
| L3 | geohazard plug | live results and the "Stop the run" group on real geohazard runs |
| V13 | shell | user presets (already specified; baseline to be the commit after L3) |

Each session ends with the full suite green and a report; Cowork checks the
report against the files before the next one starts.
