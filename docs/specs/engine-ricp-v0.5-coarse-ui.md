# ricp plug + shell — ricp-engine 0.5.0 coarse UI (2026-09-24)

**Status: reviewed and committed in session R5 (2026-11-09), in four
commits (see "Commit plan" below) — except the `QFormLayout.WrapLongRows`
line of D12, held back for Mohammad's decision (see "Open points").**
Request given in chat on 2026-09-24 (engine `../ricp/ricp` at `46d21df`:
ricp-engine 0.5.0, `ENGINE_API_VERSION` 0.5.0, `PROJECT_API_VERSION` 0.4.0).
This file records what was asked and every decision the implementation took,
so the older specs below are not silently contradicted.

## What was asked (summary)

1. Coarse selectors with display labels → engine values: Automatic —
   recommended (`auto`), Manual point picking (`gui`), None / clouds already
   approximately aligned (`none`); Coarse review: Always — recommended
   (`always`), Only when automatic result is poor (`if-poor`), Never
   (`never`). Production default `auto` + `always`. Projects: automatic
   coarse requires `always` — enforced in the UI.
2. Optional scanner-position guide (default off, display only, typed
   `RegistrationConfig` / `RegistrationProjectConfig` fields, manual entry,
   never inferred from the cloud; hidden values never sent or validated).
3. Coarse-review key list + the focused-bounds sentence in the UI.
4. Keep separate-process execution; never a Tk window from a worker thread;
   typed fields, not `extra_arguments`.
5. Visibility: method parameters per method, frequent ones in the main
   section, limits in Advanced, hidden values never affect another mode,
   `overlap_edges` used in multiway only.
6. / 7. Behaviours and tests as listed in the request.

## Decisions taken (please confirm or reverse)

| # | Decision | Why |
|---|---|---|
| D1 | `register` stays `interactive: false` (QProcess, live log). | The engine opens its Tk window itself, on the MAIN thread of the adapter process. Verified on this machine: a TkAgg window from a QProcess child maps, runs and closes cleanly. Making it interactive would lose the live log (v2 spec requirement). |
| D2 | Project `coarse_review` stays pinned to `always` for every mode, not a form field. | Keeps engine-ricp-project decision 1; enforcing "auto ⇒ always" by construction. The coarse-mode help says so. |
| D3 | Pair: the review selector is hidden for Manual; the adapter passes `always` there. | The engine ignores `coarse_review` in gui mode (its three-view fine-tune window is the review). Edge case: gui + a supplied coarse transform → the three-view window opens for that transform (logged before the run). |
| D4 | `accept_poor_coarse` shown/forwarded only with review `never` (pair). Project field kept, help now says it has no effect. | ricp.py reads it only when `coarse_review == "never"`. Removing the project field would be a params change — left for you. |
| D5 | Precision fields (reference/align precision, registration uncertainty, per-scan align precisions) are always visible. **Reverses A2 B1 gating.** | ricp.py uses them in every method's common evaluation and the sampling-stability margin, so a hidden value did change other methods' reports. Values sent are unchanged — no numeric change. |
| D6 | M3C2 normal radius, projection radius, scale mode → main section; max depth / max scale factor / max levels stay in Advanced. **Updates A2 B1 and project decision 7 layouts.** | Request item 5 ("scale parameters" in main, "limits" in Advanced). |
| D7 | New "Coarse registration" section (open) between the main section and Advanced. | Coarse selectors are frequently changed; the scanner guide belongs with them. |
| D8 | Studio default `coarse_review = "always"` while the engine's `RegistrationConfig` default stays `"never"`. | Requested production default; tests document it as the single deviation from the engine defaults. |
| D9 | Scanner guide on with no position at all → refused before the run ("manual entry required"). | "require manual entry"; positions are never estimated. |
| D10 | Negative coordinates that Python writes in exponent form (e.g. `-1.2e-05`) are refused, never rounded. | `RegistrationConfig.to_argv` writes `str(float)` and ricp.py's argparse reads `-1.2e-05` as an option flag → the whole run would fail (engine-side issue, reported here). |
| D11 | **Shell contract (committed 2026-11-09, R5):** `adapter_cancelled.txt` + a non-zero exit ⇒ the run is recorded CANCELLED (history + log), nothing registers, no `_DONE.json`; ignored after a zero exit. | "user cancellation from the coarse window is reported as cancellation rather than a generic engine crash". The ricp adapter writes it for an Esc in the coarse window (pair) and for a project cancelled at a pair's checkpoint. |
| D12 | New shell pieces: `choice_labels` (v2 params key, display only), field types `xyz_list` / `indexed_xyz_list` + `XyzListWidget`; `QFormLayout.WrapLongRows` in every form. | Needed for the labels and the repeatable XYZ rows; row wrapping keeps the default 480 px engine panel free of a horizontal scrollbar without cutting any choice label. **Correction (R5 review, 2026-11-09): the claim "other engines' forms unchanged at 480 px" was wrong** — measured with the real form in a 480 px scroll area, geohazard's run form goes from a horizontal scrollbar (min width 546) to no scrollbar with four rows wrapped field-under-label (min width 370). The one-line `setRowWrapPolicy` hunk is therefore NOT committed in R5 (no approved spec, no test); it waits in the working tree for Mohammad's yes/no. |

## Commit plan (as executed in R5, 2026-11-09)

Four commits by path, every intermediate state green: (1) the shell
`adapter_cancelled.txt` contract (`app/lithocloud/ui/job_runner.py`,
`app/lithocloud/core/runs.py`); (2) the shell field types `xyz_list` /
`indexed_xyz_list` and `choice_labels` (`app/lithocloud/core/params.py`,
`app/lithocloud/ui/param_form.py` minus the WrapLongRows hunk,
`app/lithocloud/ui/xyz_list_widget.py`, `docs/examples/params_example.json`,
`tests/test_examples.py`, `tests/test_ui_xyz_list.py` — that test file also
carries the three shell tests of commit 1, which is why 1 precedes 2); (3) the
ricp plug 0.5.0 (`engines/ricp/*`, `tests/test_ricp_*.py`); (4) this file plus
dated supersession notes in `engine-ricp-v2.md`, `amendment-a2-param-groups.md`
and `engine-ricp-project.md`. The field types and `choice_labels` could not be
split into two commits by path: `params.py`, `param_form.py` and the test file
each carry both.

## Open points for Mohammad

- `../ricp/ricp`: the editable install's metadata still says 0.4.1 (code is
  0.5.0) — re-run `pip install -e .` in the rockslope env when convenient.
- Engine: `to_argv` exponent formatting (D10); closing the three-view window
  with its title-bar X accepts (documented in the run-help).
- The project `accept_poor_coarse` field (D4): keep, or remove?
- `QFormLayout.WrapLongRows` (D12, corrected above): commit it for every
  engine's form (then with a test pinning the policy and a 480 px fit check for
  the ricp forms), or revert it and accept a horizontal scrollbar under the
  long ricp labels? Until decided, the three lines stay uncommitted in
  `app/lithocloud/ui/param_form.py` (`_build_section`).
- Follow-up tests noted by the R5 review (not added, "no new features"): the
  xyz hint-instead-of-tooltip path through `ParamForm`; `set_value` with
  non-empty rows for both xyz variants; the D3 corner case (Manual mode with a
  supplied coarse transform now opens the three-view window).
