# Findings for the geohazard pipeline project

Collected while building the LithoCloud plug for `geohazard-pipeline` at
`53e43ff` (sessions V1–V13 and L1–L4, November 2026). **Nothing here was
changed in the pipeline** — LithoCloud treats that repo as read-only. Each
item is something only the pipeline project can fix. None of them blocks a
run today: the plug works around each one, as noted.

Where to find the detail: GA1 = `docs/specs/geohazard-gap-analysis-d338a77.md`,
GA2 = `docs/specs/geohazard-gap-analysis-53e43ff-delta.md`, both in the
lithocloud repo. EI = the pipeline's `docs/engine_interface.json`.

## A. New in the last sessions

1. **One stop shares its message with a failure (session L4).**
   At the question `04.legacy_normal_radius`, pressing Enter stops the run
   with "04_edges: cannot recover the S2 normal radius." An unattended
   (`--yes`) run that cannot read the radius ends with the same text, and so
   does a fallback radius of 0 or less (`s3_edges.py`, `read_normal_radius`,
   lines 105–113, called at 786). A caller cannot tell "the operator chose
   to stop" from "the engine could not go on".
   *Suggested:* give the operator's stop its own message (for example
   "04_edges: stopped at the normal-radius question") and list it in EI
   under that prompt's `answers`, as the other three stops are.
   *Today:* LithoCloud records this stop as failed, and the question's help
   says so.

2. **`edges.legacy_normal_radius_m` has no bounds.**
   The loader accepts 0 or a negative number; stage 04 then fails with the
   message of item 1.
   *Suggested:* refuse a value that is not greater than 0 when the config is
   loaded, and state the bound in EI.

3. **Very long output paths (session V9).**
   On Windows without long paths enabled, stage 03's deepest output files can
   pass the 260-character limit when the project folder is deep.
   *Suggested:* shorter folder or file names for the per-method outputs, or a
   clear refusal at start.
   *Today:* the plug measures the longest path before launch and refuses the
   run with an explanation.

4. **Questions are written to stderr in a console (session V2).**
   Python's `input()` writes its prompt to stderr when run in a real
   console. A caller that reads only stdout never sees the question.
   *Suggested:* print the question to stdout and call `input()` with no
   prompt, or document the behaviour in EI.
   *Today:* the plug relays stderr as it arrives.

## B. From the gap analyses (GA1 §8.6, §9b.5, §13.14; GA2 §A.3, N7)

5. **No vocabulary for the slope-face status in EI.** The values the records
   use for local / global / fallback face are not listed.
6. **A run that uses the global face by choice is recorded as a fallback.**
   Every item reads as if the local face had failed, and the set-level
   toppling label does not say "global".
7. **Method wording is missing from EI and from the output records.** The
   qualifiers of set probability and direct toppling, and the convex /
   concave readings (forward hazard / back-analysis), exist only in the
   plug's captions.
8. **"No hazard index" and "undefined is not safe" are stated only in code,
   the manual or the README**, not in EI or in the records a reader opens.
9. **`random_seed` and `stereonet.dpi`:** their EI descriptions leave out
   stages that read them.
10. **Three refusals are not listed in EI `cli.refusals`.** (GA1 names them.)
11. **A reused stage 04 is not checked against the stage 03 in use.**
    A default-mode 04 does verify the 03 it reads when it is built, and
    records it (`stats.facets_upstream`; `FACETS_UPSTREAM_RULE`,
    `s3_edges.py`). Two gaps remain: a legacy-mode 04 checks and records
    nothing; and later stages (05, 06) that reuse a 04 from an older run
    never compare that record with the 03 they resolve — only the edge-free
    stereonets tool does (`edge_free_stereonets.py`, 614–623). So after a
    `--redo 03`, a continued run can pair the new 03 with an old 04 without
    a refusal (GA1 §8.4, §8.6 item 5).
    *Today:* the plug checks the run card's hashes before a redo.
12. **`ADOPTION_RULE` text disagrees with what Enter records** on an
    automatic model.
13. **`psutil`** feeds only the stage 06 memory record; **`pyproj`** is used
    but not listed in EI `environment`.
14. **`HOW_TO_RUN` documents the Anaconda base environment only.**

## C. Why it matters for LithoCloud

The plug generates its form, questions and result captions from EI. Every
item above that says "missing from EI" is knowledge the plug had to type by
hand in `engines/geohazard/form_overlay.json`. When the pipeline adds it to
EI, the hand-written copy can be removed and the two cannot drift apart.
