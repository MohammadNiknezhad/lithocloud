# User presets (Amendment A12) — session V13

Spec for one shell session. Written 2026-11-27 (GitHub = laptop at
`7dcce1d`, suite 4478 passed). It replaces the short paragraph in
`docs/specs/engine-geohazard-v2.md` §2.7 and follows the comparison table in
`docs/specs/geohazard-gap-analysis-d338a77.md` §10.4, with two changes that
keep every engine plug untouched (section 3, "What a run records").

**Why.** An engine ships a few presets (geohazard: Audited, Legacy
reproduction, Working set). Mohammad's own settings for a site — the ones he
found after several runs — can only be kept by leaving the form as it is
(A5). He cannot name them, keep two of them, or come back to one after
trying something else.

**What.** In the Preset row of an action: **Save as preset…** keeps the
whole form under a name he chooses; his presets are listed after the
engine's; **Delete…** removes one. They are stored in the project, so they
travel with it.

## 0. Boundaries

* Shell only: `app/`, `tests/`, `docs/`, and the dev-only `engines/_demo`
  if a demo needs it. No file of `engines/geohazard`, `engines/ricp`,
  `engines/tlsphoto`; nothing in the sibling repos.
* An engine never learns that user presets exist. Everything an engine side
  receives today (the `preset` value in `params.json`, the pre-flight, the
  import, the evidence command, the run folder's name) stays exactly what it
  would be for the engine preset the user preset is based on.
* Only an action that declares engine presets (A4) gets user presets. An
  action without a Preset row is unchanged.
* The engine's presets, their file and their rules (A4) are unchanged.

## 1. Where they are kept

`<workspace>/presets/<engine>/<action>.json`, one file per action:

```json
{
  "schema": 1,
  "presets": [
    {
      "name": "Francon bench 3",
      "based_on": "audited",
      "engine_version": "1.10.0",
      "created": "2026-11-27T18:04:11Z",
      "values": {"kinematics_friction_deg": 34.0}
    }
  ]
}
```

* `values` is a **full snapshot**: every field of the form, hidden ones
  included, as the form holds them when saved. A later change of an engine
  default therefore cannot change a saved preset.
* `based_on` is the name of the engine preset in effect when it was saved
  (the chosen engine preset, or the base of the chosen user preset).
* `name`: one line, 1 to 40 characters after trimming, free text. Unique
  among this action's user presets, compared without regard to case, and
  never equal to an engine preset's name or label.
* Written whole and replaced in one step. A save rewrites only the preset it
  concerns over the file as it is on disk (two studios on one project keep
  each other's presets), as A5 does.
* Never QSettings: these are site records and belong to the project.

## 2. The Preset row

* The list: the engine's presets as today, a separator, then the user
  presets by name. An engine preset stays the default; a user preset is
  never applied by itself.
* **Choosing a user preset** applies all its values. The virtual field
  `preset` (A4's `visible_when`) holds its `based_on`, so the rows of that
  engine preset stay visible. Under the row: the base preset's `warning`
  line if it has one, and one grey line: "Your preset — based on <base
  label>, saved <local date> with <engine name> <version>." When the
  engine's version differs from the saved one the line ends "… the engine is
  now <version>."
* "(modified)" works as for an engine preset: shown after any edit, cleared
  by choosing the preset again or by **Reset to preset**, which re-applies
  the chosen user preset.
* **Save as preset…** asks for a name (the rules of section 1, each refusal
  said in the dialog). An existing user preset's name asks "Replace it?".
  After saving, the new preset is the chosen one, not modified. A field
  whose text cannot be read as its type refuses the save and names the
  field; an empty field, required or not, is saved empty.
* **Delete…** lists this action's user presets, the broken ones included,
  asks for confirmation, and removes one. If it was the chosen one, the row
  goes back to its base engine preset; the form keeps its values and reads
  "(modified)". Disabled when there is none.
* **A field newer than the preset** (the engine added it since): it takes
  the base preset's value, else the params default, and the grey line adds
  "<n> newer setting(s) take the base preset's values."

## 3. What a run records

* `params.json` is **byte for byte** what a run from the base engine preset
  writes: `"preset"` is the base engine preset's name and no key is added.
  (Corrected 2026-11-27 during V13, Mohammad's decision: the first version
  of this spec added `"preset_user"` there, wrongly assuming adapters ignore
  unknown keys. Geohazard copies params.json into its record of the form
  and "Same as the continued run" refuses a key it does not know.)
* Run `manifest.json`: `preset` (the base name), `preset_modified` (against
  the user preset's values), plus `preset_user` and `preset_origin:
  "user"` — the only place that names the user preset. A run from an engine
  preset records exactly what it does today — no new key.
* The run folder's name ends in `_<base engine preset>`, as today. (GA1
  §10.4 proposed the user's name as the suffix and the `[a-z0-9_]+` rule for
  it. Both are dropped: an engine side predicts the folder's name from the
  base preset — geohazard's path-length check does — and a free name reads
  better in the list.)
* The run's tooltip in the History tab adds "preset: <name> (your preset,
  based on <base>)".

## 4. When something is wrong

* **A user preset that no longer fits** — a key the form no longer has, a
  value its field now refuses, or a `based_on` the engine no longer ships —
  is listed greyed and cannot be chosen; its tooltip gives the reason, naming
  the key. It never disables Run and never affects another preset. It can be
  deleted.
* **A file that cannot be read** (corrupt, or written by a newer schema) is
  ignored with one log line naming it, never fatal, never disables Run. It
  is left untouched: Save as preset… and Delete… are then refused with a
  message naming the file, so nothing is lost by overwriting it.
* **The form remembers (A5).** `form_state.json` gains the chosen user
  preset's name for the action. On restore, a user preset that is gone or
  broken falls back to its base engine preset with the remembered values and
  "(modified)", and counts in the panel's one-line note.

## 5. A wording fix in the same session

When the operator ends a **driven** run by a quit answer in the Question
tab, the log says "cancelled in the engine's own window". There is no such
window in driven mode. For a driven job the line reads: "=== cancelled by
your answer to the engine's question (exit code N) - nothing registered
===". A console-window job keeps today's line.

## 6. Tests, docs, pictures

* Tests (new files; a wait is always on a condition): the file rules one by
  one (names, duplicates, engine names, full snapshot, merge on save,
  corrupt file, newer schema); a broken preset greyed with its reason and
  Run still enabled; choose / modify / reset / replace / delete; the virtual
  `preset` field under a user preset; every engine-side value (params.json
  `preset`, the pre-flight's, the import's, the evidence command's, the
  folder suffix) equal to the base engine preset's — one test per channel;
  the record keys, and no new key for an engine-preset run (byte for byte);
  the remembered form and its fallback; the History tooltip; the wording fix
  on both launch paths.
* Docs: `docs/architecture.md`, next free section, "Amendment A12
  (2026-11-27) — user presets", in the style of sections 17 and 18.
* Pictures under `docs/specs/screens/`: the Preset row with a user preset
  chosen; the list open with the engine presets, the separator, the user
  presets and one greyed; the Save dialog refusing a name.
