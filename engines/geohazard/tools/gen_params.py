"""Generate the geohazard plug's forms, presets and adapter table.

Two inputs, and nothing typed here:
    <pipeline>/docs/engine_interface.json   EI, schema "engine-interface-1": every key's
                                            type, default, choices, range, unit and meaning
    engines/geohazard/form_overlay.json     the ONLY hand-written plug knowledge: labels,
                                            placement, order, visibility, widgets, controls,
                                            run options, preset metadata, earliest stages,
                                            the launch and the outputs
plus the example configs the overlay's presets name (<pipeline>/configs/*.json) and the
two pipeline documents its preflight warnings cite (docs/HOW_TO_RUN.md, configs/README.md).

Writes, next to engine.yaml (engines/geohazard/):
    params_run.json         the 'run' form                                 (LF)
    params_redo.json        the same fields with 'Settings' and 'Redo
                            from stage' first                              (CRLF)
    params_stereonets.json  the 'stereonets' form: no field                (LF)
    presets_run.json        the presets, run and redo actions              (LF)
    form_table.json         what each field writes, how the engine is
                            started and which files each output registers
                            - read by adapter.py - and what engine.yaml
                            declares for each output (label, caption,
                            first, optional) and in its progress blocks
                            (a test compares engine.yaml with it)          (LF)
    prompts_run.json        the questions of the run and redo actions for
                            the shell's driven mode (A6, A7): one entry per
                            EI prompt                                       (LF)
All six are UTF-8 without BOM. The two params files can only differ by the
leading fields of the redo action ('settings', 'redo') and by the required
marks (A13), which only the run form carries: the redo form's fields are
ignored under 'Same as the continued run'.

Results (session V6): each output's caption is composed from the overlay's
outputs.wording - W1-W7 as sentences, then the plug's own sentences, then W8
as 'When the overhang tolerance is above 0: ...' with the result's own
measured-dip columns - so every rule is typed once. 'optional' is derived per
action, never typed: an output is required only when one of its files is
written whenever its folder is (EI when: no requires, no data condition, not
partial, not LAS - or entries that differ only by both values of one boolean
key, as 06's default and legacy _DONE.json) and that folder is written by
every run of the action (the run root, a stage of
outputs.computed_by_every_run, or every stage); a skip or only_when makes it
optional.

How to run (from the repo root, in the activated rockslope environment; stdlib only):
    python engines/geohazard/tools/gen_params.py
It reads the interface description and the example configs from the sibling
checkout ../geohazard-pipeline AT GENERATION TIME. Options:
    --pipeline DIR   another checkout of the pipeline
    --overlay FILE   another overlay
    --out DIR        write the six files there instead of engines/geohazard
    --report FILE    also write the form by group and every place the overlay
                     overrides the interface description

RULE: edit form_overlay.json, never the six generated files. Then run the
generator, run the geohazard tests, and commit the overlay together with the
regenerated files - a test checks that the committed files are exactly what
this script writes.

The generator REFUSES (GeneratorError, nothing written):
  * an interface description whose schema is not "engine-interface-1";
  * an overlay path the interface description does not know;
  * an interface key with no placement (frequent / advanced / legacy / adapter / hidden);
  * a label over 28 characters;
  * a visible_when whose controller is not a field of the form (a choice or a tick box);
  * an overlay entry without an attribute it needs, and an empty tick label;
and anything else that would make the form disagree with the interface
description (a tick list that is not the pipeline's, a control that writes a
value the interface refuses, a preset whose example config the form cannot
send, that its own preset hides or that does not come back from the form as
given, a preset the adapter's own writers refuse or send differently, a
visible_when cycle, a field named like the redo field or 'preset', a
presence-sensitive key with no declared treatment), or the launch and the
results (a launch value the interface's cli, environment, prompts or progress
do not give; an operator stop whose answer is not a SystemExit; an output path
the interface does not list, registered twice, never registered by nature
(.pdf, arrays, progress.json) or both registered and not; an interface output
neither registered nor listed as not registered; a point cloud under another
type; a placeholder the interface's output rules do not expand; an output
without a label, or one that is not one line of at most 40 characters; a
caption naming a wording id the overlay lacks, rules out of order, W8 without
its dip columns or the columns without W8, a wording entry no caption uses),
the progress block (a slot the shell lacks, a key or a state EI's progress
does not have, a file that is not EI's progress file one folder down, the
engine's progress.file off or written by the plug), a required mark (A13) on
a field whose widget always holds a value or a note without "confirm", or the redo
floor and the pre-launch checks (a stage rule on a value its key cannot take, a
block with no stage, a preflight rule id the interface does not have or that is
both checked and called unreachable, a memory figure the pipeline's HOW_TO_RUN
does not give, a far_doc without the quoted sentence, a plug environment
variable without a value and a reason, or one EI already sets).

Shell min/max are inclusive: an open bound of the interface description is
shifted by 0.01 (degrees) or 0.001 (everything else) - the G1 convention; a
default nearer to the open bound than that shrinks the step tenfold until it
fits (joint_sets.kmeans_tol: 1e-06).

Session V9 (2026-11-26): the three record keys (stereonet.exclude_sets and the two
family lists) are record_list fields - the column keys, and which one may stay
empty, read from EI's valid examples; each column's type (checked against those
examples), label and bounds from the overlay's record_columns, written once and
cited to the pipeline's loader (EI gives no bounds; a test runs the loader on
both sides of every bound) - and the reference and the global face override are
number_tuple fields (the count from EI's valid examples, the box labels from the
overlay). The progress slots step / sub / detail may be a list of templates (A8,
V7), each naming EI progress keys. A run option may leave choices out
('not_offered', with its reason). form_table.json also carries the pre-flight and
import commands of both run actions (overlay 'commands'; engine.yaml declares
them, a test compares), the legacy switches an import reads (EI rule X24 and its
probes), and the Windows path limit of the pre-flight with EI's output files.

Session V12 (2026-11-26): prompts_run.json, the questions of 'run' and 'redo_stage'
for the shell's driven mode with the prompt panel (A6, A7). Each EI prompt is one
entry (06.legacy_point_radius rides on 06.point_radius: one anchor, one template,
the same answers); its id and anchor are EI's, its class (auto / check / decision),
title, help and buttons the overlay's 'prompts' section. Every button names the EI
answers it sends ('ei'; a plain EI answer gives the template, a pattern needs one
with fields) and every EI answer is a button's or 'left' with its reason; free_text
is false exactly where EI's bad_answers crash or stop at the first bad answer
(unguarded, single_shot); an auto entry is refused unless, under every preset that
can ask it, a value the preset writes suppresses the question or a pre-answer key
Enter uses is written (and a key Enter needs 'when the config file gives' it is
written); auto_if takes a tick box of the plug and sends the entry's proposal. The
evidence plan (form_table.json prompts.evidence, read by adapter.py's evidence
command) names only EI decision_points[*].evidence_before files, checks the K
table's source columns against EI's outputs and the adopted method's record
against the decision point that records it.

Session L3 (2026-11-27): form_table.json 'live' - the manifest live_outputs block
of the run actions (A14) and how often the adapter rewrites the live file, from
the overlay's live_block (a file name in the job folder that is not
outputs.json, a poll_ms in the shell's range, a rewrite at least once per poll;
engine.yaml declares the block, a test compares) - and the stop answers of the
questions (A15): an answer carries "role": "stop" exactly when every EI answer it
sends ends the run - its effect (or, for Enter, the prompt's enter) is "stop:
SystemExit '...'" - and the overlay must say so (a role the interface does not
back, or a stop answer without it, is refused).
"""
import argparse
import importlib.util
import json
import math
import os
import re
import sys
from pathlib import Path

#: engines/geohazard/tools/gen_params.py -> engines/geohazard (next to engine.yaml)
ENGINE_DIR = Path(__file__).resolve().parents[1]
#: the sibling checkout the interface description is read from
PIPELINE_DIR = ENGINE_DIR.parents[2] / "geohazard-pipeline"
OVERLAY_FILE = ENGINE_DIR / "form_overlay.json"

INTERFACE_SCHEMA = "engine-interface-1"
OVERLAY_SCHEMA = "geohazard-form-overlay-1"
INTERFACE_RELATIVE = "docs/engine_interface.json"
MAX_LABEL = 28
PLACES = ("frequent", "advanced", "legacy", "adapter", "hidden")
#: earliest_stage values besides the pipeline's stages
STAGE_MARKS = ("S-1", "none")
PRESET_FIELD = "preset"                     # the shell's virtual visible_when controller (A4)
GENERATED = ("params_run.json", "params_redo.json", "params_stereonets.json", "presets_run.json",
             "form_table.json", "prompts_run.json")
#: the shell's closed list of artifact types an output may use (V2 item 5)
OUTPUT_TYPES = ("pointcloud", "table", "figure", "map", "report")
#: what an output key may carry besides its type and files
OUTPUT_ATTRS = {"type", "files", "label", "first", "caption", "only_when", "skip_on_redo_when_resumed_has",
                "skip_when_present", "reason"}
#: what an output the adapter writes itself carries (outputs.adapter_keys)
ADAPTER_OUTPUT_ATTRS = {"type", "action", "label", "first", "caption", "reason"}
#: an output label in the shell's result list: one line of at most this many characters (A9)
MAX_OUTPUT_LABEL = 40
#: what a caption is composed of
CAPTION_ATTRS = {"use", "w8_dip"}
#: the fixed wording of spec 1.11, in its order (outputs.wording)
WORDING_RULES = ("W1", "W2", "W3", "W4", "W5", "W6", "W7", "W8")
#: the actions that start the engine: the overlay's outputs.keys are theirs
RUN_ACTIONS = ("run", "redo_stage")
#: the shell's display slots of a progress block (A8; lithocloud.core.PROGRESS_SLOTS - a test compares)
PROGRESS_SLOTS = ("state", "stage", "step", "sub", "fraction", "done", "total", "detail", "elapsed_s", "updated")
#: what the overlay's progress_block may carry
PROGRESS_ATTRS = {"source", "actions", "file", "file_reason", "fields", "terminal", "terminal_reason"}
#: the shell's field types that can be empty, the only ones a 'required' mark may go on
#: (A13, A10; lithocloud.core.REQUIRABLE_TYPES - a test compares: the same list)
REQUIRABLE_TYPES = ("str", "edge_list", "xyz_list", "indexed_xyz_list", "record_list", "number_tuple")
REQUIRED_CONFIRM = "confirm"
#: the progress slots that may be a list of templates (A8 composed slots, session V7;
#: lithocloud.core.progress.COMPOSABLE_SLOTS - a test compares)
COMPOSABLE_SLOTS = ("step", "sub", "detail")
#: a number_tuple's number of boxes (A10; lithocloud.core.params.TUPLE_COUNTS - a test compares)
TUPLE_COUNTS = (2, 3)
#: what a record_list column of the overlay's record_columns may carry (A10 RecordColumn; 'optional' is
#: read from EI, never typed) and its types
COLUMN_ATTRS = {"key", "label", "type", "min", "max", "min_exclusive", "max_exclusive"}
COLUMN_TYPES = ("int", "float")
#: the attributes a sub-field of an overlay entry (keys.<path>.fields.<name>) may carry
FIELD_ATTRS = {"field", "label", "help", "required", "required_note", "labels", "browse"}
#: never an artifact, whatever the overlay says (spec 1.10)
NEVER_REGISTERED_SUFFIXES = (".pdf", ".npz", ".npy")
NEVER_REGISTERED_PATHS = ("progress.json",)
#: the shell's live file (A14, session L3): the registration file it may never be, the range of its
#: poll_ms (lithocloud.core.live_outputs LIVE_POLL_MS_MIN / LIVE_POLL_MS_MAX - a test compares) and what
#: the overlay's live_block may carry
REGISTRATION_FILE = "outputs.json"
LIVE_POLL_MS = (1000, 10000)
LIVE_ATTRS = {"source", "actions", "file", "file_reason", "poll_ms", "every_s", "every_reason"}
#: an EI answer - or a prompt's Enter - whose meaning is to end the run: its effect (its enter) starts
#: so - "stop: SystemExit '...'" in answers[*].effect, "stops: SystemExit '...'" in enter
STOP_EFFECT = re.compile(r"stops?: SystemExit '")
#: A15: the one value of an answer's 'role' (lithocloud.core.prompt_panel.ROLES - a test compares)
STOP_ROLE = "stop"
#: the questions file of the run actions (session V12) and the shell's prompts-file schema
#: (lithocloud.core.prompts.PROMPTS_SCHEMA_VERSION - a test compares)
PROMPTS_FILE = "prompts_run.json"
PROMPTS_SCHEMA = 1
#: the question classes of spec 1.6 - the shell's entry modes (lithocloud.core.prompts.PROMPT_MODES)
PROMPT_CLASSES = ("auto", "check", "decision")
#: the K table the adapter's evidence command writes into the shell's evidence folder (brief V12 item 3)
K_TABLE_FILE = "k_table.csv"
K_TABLE_COLUMNS = ("method", "K", "valid", "stable", "suggested by", "selected")
#: EI bad_answers of a question that crashes (unguarded) or stops at the first bad answer
#: (single_shot): no 'Other answer...' line (GA1 12 Table 1, 'Answer validation')
NO_FREE_TEXT = ("unguarded", "single_shot")
#: how an EI 'enter' starts when Enter is no answer the shell may send by itself
UNUSABLE_ENTER = ("unusable", "unguarded", "stops", "not confirmed")
#: what an overlay prompts entry, one of its answers and one of their fields may carry
PROMPT_ENTRY_ATTRS = {"class", "title", "help", "also", "auto_if", "layout", "header", "header_regex", "evidence",
                      "row_fill", "answers", "left"}
ANSWER_ATTRS = {"label", "ei", "template", "fields", "terminal", "proposal", "enabled_when", "role"}
PANEL_FIELD_ATTRS = {"key", "label", "type", "min", "max", "min_exclusive", "max_exclusive", "choices_from",
                     "min_items", "separator"}

#: interface 'check' -> the widget a key gets when the overlay names none
DEFAULT_WIDGET = {
    "float": "scalar", "int": "scalar", "bool": "scalar", "mode": "scalar", "str": "scalar",
    "opt_float": "optional_number", "opt_int": "optional_number",
    "mode_list": "ticks", "tuple": "json", "opt_pair": "pair",
    "orientation_reference": "reference", "rotation_spec": "rotation_angle",
    "int_or_mode": "int_or_choice", "joint_set_adopt": "adopt",
}
#: widget -> the interface checks it can carry
WIDGET_CHECKS = {
    "scalar": ("float", "int", "bool", "mode", "str"),
    "number": ("opt_float", "opt_int"),
    "optional_number": ("opt_float", "opt_int"),
    "ticks": ("mode_list",),
    "json": ("tuple",),
    "numbers": ("tuple",),
    "pair": ("tuple", "opt_pair"),
    "records": ("tuple",),
    "number_tuple": ("opt_pair",),
    "reference": ("orientation_reference",),
    "rotation_angle": ("rotation_spec",),
    "int_or_choice": ("int_or_mode",),
    "adopt": ("joint_set_adopt",),
    "auto_choice": ("mode",),
}
#: the attributes an overlay entry may carry (a typo is refused, not ignored)
KEY_ATTRS = {
    "label", "place", "order", "field", "widget", "visible_when", "choice_labels", "help", "bounds",
    "earliest_stage", "reason", "presence", "ticks", "auto", "fields", "modes", "pivot",
    "empty", "if_hidden", "ask", "written_under", "labels", "browse",
}
OVERLAY_SECTIONS = {
    "schema", "interface_schema", "about", "defaults", "groups", "stage_of_block", "stage_rules",
    "presets", "run_options", "controls", "keys", "launch", "outputs", "preflight", "progress_block",
    "live_block", "record_columns", "commands", "import_config", "prompts",
}
#: the attributes an overlay entry cannot do without (a missing one is a named refusal)
REQUIRED = {
    "groups": ("advanced", "top_level", "legacy"),
    "presets": ("default", "list"),
    "presets.list.*": ("label", "mode", "config"),
    "run_options.*": ("label",),
    "controls.*": ("label", "choices", "default", "place", "earliest_stage"),
    "stage_rules[*]": ("when", "stage", "paths"),
    "stage_rules[*].when": ("path", "in"),
    "keys.*.fields.*": ("field", "label"),
    "keys.*.ask": ("field", "label", "writes"),
    "keys.*.auto": ("value", "of"),
    "launch": ("python_flags", "environment", "plug_environment", "exit", "operator_stops",
               "progress_console", "tools"),
    "launch.plug_environment.*": ("value", "reason"),
    "launch.exit": ("success", "engine_stop", "usage"),
    "launch.operator_stops[*]": ("prompt", "answer"),
    "launch.progress_console": ("path", "value"),
    "launch.tools.*": ("module", "folder", "needs"),
    "outputs": ("wording", "computed_by_every_run", "keys", "adapter_keys", "not_registered"),
    "outputs.keys.*": ("type", "files", "label"),
    "outputs.adapter_keys.*": ("type", "action", "label", "reason"),
    "progress_block": ("actions", "file", "file_reason", "fields", "terminal", "terminal_reason"),
    "live_block": ("actions", "file", "file_reason", "poll_ms", "every_s", "every_reason"),
    "preflight": ("refusals", "unreachable", "warnings", "path_limit"),
    "preflight.path_limit": ("limit", "error_at", "reason"),
    "record_columns": ("source", "columns"),
    "record_columns.columns[*]": ("key", "label", "type"),
    "commands": ("source", "actions"),
    "commands.actions.*": ("preflight", "import_config"),
    "import_config": ("source", "legacy_switches", "unattended_key"),
    "import_config.legacy_switches": ("rule", "subject"),
    "prompts": ("source", "actions", "entries", "evidence"),
    "prompts.entries.*": ("class", "title", "help"),
    "prompts.entries.*.answers[*]": ("label", "ei", "terminal"),
    "prompts.evidence": ("source", "command", "method_choices", "points"),
    "prompts.evidence.points.*": ("tabs",),
    "preflight.warnings": ("far_factor", "text_rows", "near_zero_direction", "memory_points", "memory_after",
                           "memory_text", "memory_figures", "memory_doc", "gmm_points", "far_doc",
                           "far_sentence_with"),
}
#: label derivation: unit -> (the trailing word of the key name, the label suffix)
UNIT_LABELS = {"deg": ("deg", "(deg)"), "m": ("m", "(m)"), "MB": ("mb", "(MB)"), "s": ("s", "(s)")}

#: what the plug's own text syntaxes are (the widgets), said once per help
HINT_OPTIONAL = "Empty = not written (the engine's own value applies)."
HINT_NUMBERS = "Numbers separated by commas or spaces. Empty = not written (the engine default applies)."
HINT_PAIR = "Two numbers separated by a comma or a space. Empty = not written (the engine default applies)."
HINT_JSON = "JSON text: {0}. Empty = not written (the engine default applies)."
HINT_AXIAL = "A row without a set id is an axial target: every set within its tolerance of that orientation."
HINT_EMPTY_WRITES = "No row = {0} is written."
HINT_TUPLE = "Every box empty = not written (the engine default applies)."
HINT_TICKS = "At least one box of this list must be ticked; the list is written in the pipeline's own order."
HINT_ROTATION = "Degrees; written as {{\"angle_deg\": value, \"pivot\": \"{0}\"}}. Empty = none (not written)."
HINT_INT_OR_CHOICE = "Type {0} or a whole number."


class GeneratorError(ValueError):
    """The interface description and the overlay cannot make one form."""


def _load_adapter():
    """adapter.py, loaded by path: the text syntaxes of the form live there,
    in one place and in both directions (``to_form`` is used here)."""
    spec = importlib.util.spec_from_file_location("geohazard_adapter_for_generator", ENGINE_DIR / "adapter.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_json(path, what):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        raise GeneratorError("{0}: no such file: {1}".format(what, path)) from None
    except (OSError, ValueError) as exc:
        raise GeneratorError("{0}: cannot read {1} ({2})".format(what, path, exc)) from None


def load_interface(path):
    """The interface description, refused unless it is engine-interface-1."""
    interface = read_json(path, "engine interface")
    schema = interface.get("schema") if isinstance(interface, dict) else None
    if schema != INTERFACE_SCHEMA:
        raise GeneratorError(
            "this generator speaks {0}; found schema {1!r} in {2}".format(INTERFACE_SCHEMA, schema, path))
    return interface


def interface_keys(interface):
    """Every config key of the interface description, in its own order."""
    keys = [key for block in interface["config"]["blocks"] for key in block["keys"]]
    keys.extend(interface["config"]["top_level"])
    return keys


def derive_label(key):
    """A label from the key's own name: 'chain_max_angle_deg' -> 'Chain max angle (deg)'."""
    words = key["key"].split("_")
    suffix = ""
    unit = key.get("unit")
    if len(words) > 1 and unit in UNIT_LABELS and words[-1] == UNIT_LABELS[unit][0]:
        words.pop()
        suffix = " " + UNIT_LABELS[unit][1]
    elif len(words) > 1 and unit == "x spacing" and words[-1] in ("mult", "spacings"):
        words.pop()
        suffix = " (x s)"
    text = " ".join(words)
    return text[:1].upper() + text[1:] + suffix


def inclusive_bounds(key, default):
    """(min, max) for the shell from the interface range of a number key.

    A closed bound is kept; an open one is shifted by the G1 epsilon (0.01 for
    degrees, 0.001 otherwise), a whole-number one by 1. When *default* lies
    nearer to an open bound than the epsilon, the epsilon shrinks tenfold
    until the default fits."""
    rng = key.get("range")
    if not rng or rng.get("applies_to") != "value":
        return None, None
    low, high = rng.get("lo"), rng.get("hi")
    low_open = low is not None and rng.get("lo_closed") is False
    high_open = high is not None and rng.get("hi_closed") is False
    if rng.get("integer"):
        low = None if low is None else int(low) + (1 if low_open else 0)
        high = None if high is None else int(high) - (1 if high_open else 0)
        return low, high
    exponent = 2 if key.get("unit") == "deg" else 3
    while exponent < 12:
        epsilon = float("1e-{0}".format(exponent))
        too_low = low_open and default is not None and default < low + epsilon
        too_high = high_open and default is not None and default > high - epsilon
        if not (too_low or too_high):
            break
        exponent += 1
    epsilon = float("1e-{0}".format(exponent))
    if low_open:
        low = round(low + epsilon, 12)
    if high_open:
        high = round(high - epsilon, 12)
    return low, high


def _number_fits(value, integer, rng):
    """A finite number (a whole one when *integer*) inside the interface range
    *rng* (None = no range)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if (integer and not isinstance(value, int)) or not math.isfinite(value):
        return False
    if rng:
        low, high = rng.get("lo"), rng.get("hi")
        if low is not None and (value < low or (value == low and rng.get("lo_closed") is False)):
            return False
        if high is not None and (value > high or (value == high and rng.get("hi_closed") is False)):
            return False
    return True


def _same_value(first, second):
    """JSON equality that keeps true apart from 1 (and false from 0)."""
    if isinstance(first, bool) or isinstance(second, bool):
        return first is second
    if isinstance(first, dict) and isinstance(second, dict):
        return first.keys() == second.keys() and all(_same_value(first[k], second[k]) for k in first)
    if isinstance(first, (list, tuple)) and isinstance(second, (list, tuple)):
        return len(first) == len(second) and all(_same_value(a, b) for a, b in zip(first, second))
    return first == second


def _config_has(config, path):
    """Whether the nested config dict holds the dotted path."""
    node = config
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return False
        node = node[part]
    return True


def _config_get(config, path):
    node = config
    for part in path.split("."):
        node = node[part]
    return node


def value_fits(key, value):
    """Whether the interface description accepts *value* for *key* - used for
    what a control or a reference mode writes: null only for a nullable key,
    then type, choices, list shape and range (a range that applies to the
    elements is checked on each element); a value the interface lists among
    its invalid examples never fits. The three structured checks
    (orientation_reference, rotation_spec, joint_set_adopt) are the engine
    loader's own and are not repeated here."""
    check = key["check"]
    if value is None:
        return bool(key.get("nullable"))
    for example in (key.get("examples") or {}).get("invalid") or ():
        if "with" not in example and _same_value(example["value"], value):
            return False
    rng = key.get("range") or {}
    value_range = rng if rng.get("applies_to") == "value" else None
    element_range = rng if rng.get("applies_to") == "elements" else None
    if check == "bool":
        return isinstance(value, bool)
    if check in ("mode", "str"):
        return isinstance(value, str) and (not key.get("choices") or value in key["choices"])
    if check in ("int", "float", "opt_int", "opt_float"):
        return _number_fits(value, check in ("int", "opt_int"), value_range)
    if check == "int_or_mode":
        if isinstance(value, str):
            return value in (key.get("choices") or ())
        return _number_fits(value, True, value_range)
    if check == "mode_list":
        return isinstance(value, (list, tuple)) and bool(value) and all(
            isinstance(item, str) and item in (key.get("choices") or ()) for item in value) and \
            len(set(value)) == len(value)
    if check == "opt_pair":
        return isinstance(value, (list, tuple)) and len(value) == 2 and all(
            _number_fits(item, False, None) for item in value)
    if check == "tuple":
        if not isinstance(value, (list, tuple)):
            return False
        elements = str(key.get("elements") or "")
        if elements.startswith("a pair of numbers"):
            return len(value) == 2 and all(_number_fits(item, False, element_range) for item in value)
        if elements.startswith("a list of finite numbers"):
            return all(_number_fits(item, False, element_range) for item in value)
        if elements.startswith("a list of strings"):
            return all(isinstance(item, str) for item in value)
        return True                     # record entries, the CRS list: the loader's own structure
    return True


def _table_bounds(key, applies_to):
    """The interface range of *key* as the adapter checks it,
    [lo, lo_closed, hi, hi_closed], when it applies to *applies_to* ('value'
    or 'elements'); else None."""
    rng = key.get("range")
    if not rng or rng.get("applies_to") != applies_to:
        return None
    return [rng.get("lo"), rng.get("lo_closed") is not False, rng.get("hi"), rng.get("hi_closed") is not False]


def _sentence(text):
    text = str(text).strip()
    return text if not text or text[-1] in ".!?)" else text + "."


class Builder:
    """One pass from (interface description, overlay, example configs) to the
    six generated files."""

    def __init__(self, interface, overlay, configs, adapter=None):
        self.ei = interface
        self.overlay = overlay
        self.configs = configs
        self.adapter = adapter if adapter is not None else _load_adapter()
        self.fields = []          # internal field records, creation order
        self.entries = {}         # EI path -> table entry
        self.controls = []        # table controls
        self.not_fields = {}      # EI path -> (place, reason)
        self.report = {"defaults": [], "bounds": [], "derived_labels": [], "widgets": []}
        self._check_inputs()
        self.keys = interface_keys(interface)
        self.by_path = {key["path"]: key for key in self.keys}
        self.stages = list(interface["cli"]["stages"])
        self.cli = {arg["name"]: arg for arg in interface["cli"]["arguments"]}
        self.blocks = [block["name"] for block in interface["config"]["blocks"]] + ["top_level"]
        self.preset_specs = overlay["presets"]["list"]
        self.preset_names = {"default": [], "legacy": []}
        for name, spec in self.preset_specs.items():
            if spec.get("mode") not in self.preset_names:
                raise GeneratorError("preset {0}: 'mode' must be default or legacy".format(name))
            self.preset_names[spec["mode"]].append(name)
        if overlay["presets"].get("default") not in self.preset_specs:
            raise GeneratorError("presets.default must name one of the presets")
        self._check_overlay_paths()

    # -- inputs ----------------------------------------------------------------- #

    def _check_inputs(self):
        schema = self.ei.get("schema") if isinstance(self.ei, dict) else None
        if schema != INTERFACE_SCHEMA:
            raise GeneratorError(
                "this generator speaks {0}; found schema {1!r}".format(INTERFACE_SCHEMA, schema))
        overlay = self.overlay
        if not isinstance(overlay, dict) or overlay.get("schema") != OVERLAY_SCHEMA:
            raise GeneratorError("form_overlay.json: 'schema' must be {0!r}".format(OVERLAY_SCHEMA))
        if overlay.get("interface_schema") != INTERFACE_SCHEMA:
            raise GeneratorError(
                "form_overlay.json was written for interface {0!r}, not {1}".format(
                    overlay.get("interface_schema"), INTERFACE_SCHEMA))
        unknown = set(overlay) - OVERLAY_SECTIONS
        missing = OVERLAY_SECTIONS - {"about"} - set(overlay)
        if unknown or missing:
            raise GeneratorError(
                "form_overlay.json: unknown section(s) {0}; missing section(s) {1}".format(
                    sorted(unknown), sorted(missing)))
        for path, entry in overlay["keys"].items():
            if not isinstance(entry, dict) or set(entry) - KEY_ATTRS:
                raise GeneratorError(
                    "form_overlay.json: keys.{0} has unknown attribute(s) {1}".format(
                        path, sorted(set(entry) - KEY_ATTRS) if isinstance(entry, dict) else entry))
        self._check_required()

    def _check_required(self):
        """Every attribute an overlay entry cannot do without is there (REQUIRED):
        a missing one is refused by name, never met later as a KeyError."""
        overlay = self.overlay

        def need(node, where, pattern):
            if not isinstance(node, dict):
                raise GeneratorError("form_overlay.json: {0} must be an object".format(where))
            for attr in REQUIRED[pattern]:
                if attr not in node:
                    raise GeneratorError("form_overlay.json: {0} needs {1!r}".format(where, attr))

        def each(node, where):
            if not isinstance(node, dict):
                raise GeneratorError("form_overlay.json: {0} must be an object".format(where))
            return node.items()

        need(overlay["groups"], "groups", "groups")
        need(overlay["presets"], "presets", "presets")
        for name, spec in each(overlay["presets"]["list"], "presets.list"):
            need(spec, "presets.list.{0}".format(name), "presets.list.*")
        for name, option in each(overlay["run_options"], "run_options"):
            need(option, "run_options.{0}".format(name), "run_options.*")
        for name, control in each(overlay["controls"], "controls"):
            need(control, "controls.{0}".format(name), "controls.*")
        if not isinstance(overlay["stage_rules"], list):
            raise GeneratorError("form_overlay.json: stage_rules must be a list")
        for index, rule in enumerate(overlay["stage_rules"]):
            need(rule, "stage_rules[{0}]".format(index), "stage_rules[*]")
            need(rule["when"], "stage_rules[{0}].when".format(index), "stage_rules[*].when")
        for path, entry in overlay["keys"].items():
            for name, field in each(entry.get("fields", {}), "keys.{0}.fields".format(path)):
                need(field, "keys.{0}.fields.{1}".format(path, name), "keys.*.fields.*")
                if set(field) - FIELD_ATTRS:
                    raise GeneratorError(
                        "form_overlay.json: keys.{0}.fields.{1} has unknown attribute(s) {2}".format(
                            path, name, sorted(set(field) - FIELD_ATTRS)))
            if "ask" in entry:
                need(entry["ask"], "keys.{0}.ask".format(path), "keys.*.ask")
            if "auto" in entry:
                need(entry["auto"], "keys.{0}.auto".format(path), "keys.*.auto")
            if "bounds" in entry and not isinstance(entry["bounds"], dict):
                raise GeneratorError("form_overlay.json: keys.{0}.bounds must be an object".format(path))
            for choice, tick in each(entry.get("ticks", {}), "keys.{0}.ticks".format(path)):
                where = "keys.{0}.ticks.{1}".format(path, choice)
                if not isinstance(tick, dict):
                    raise GeneratorError("form_overlay.json: {0} must be an object".format(where))
                if "label" in tick and (not isinstance(tick["label"], str) or not tick["label"].strip()):
                    raise GeneratorError(
                        "form_overlay.json: {0}: an empty tick label is refused (leave 'label' out to "
                        "derive it from the choice)".format(where))
        launch = overlay["launch"]
        need(launch, "launch", "launch")
        need(launch["exit"], "launch.exit", "launch.exit")
        need(launch["progress_console"], "launch.progress_console", "launch.progress_console")
        if not isinstance(launch["operator_stops"], list):
            raise GeneratorError("form_overlay.json: launch.operator_stops must be a list")
        for index, stop in enumerate(launch["operator_stops"]):
            need(stop, "launch.operator_stops[{0}]".format(index), "launch.operator_stops[*]")
        for name, tool in each(launch["tools"], "launch.tools"):
            need(tool, "launch.tools.{0}".format(name), "launch.tools.*")
        for name, variable in each(launch["plug_environment"], "launch.plug_environment"):
            need(variable, "launch.plug_environment.{0}".format(name), "launch.plug_environment.*")
        need(overlay["preflight"], "preflight", "preflight")
        need(overlay["preflight"]["warnings"], "preflight.warnings", "preflight.warnings")
        need(overlay["preflight"]["path_limit"], "preflight.path_limit", "preflight.path_limit")
        need(overlay["record_columns"], "record_columns", "record_columns")
        prompts = overlay["prompts"]
        need(prompts, "prompts", "prompts")
        for pid, entry in each(prompts["entries"], "prompts.entries"):
            need(entry, "prompts.entries.{0}".format(pid), "prompts.entries.*")
        need(prompts["evidence"], "prompts.evidence", "prompts.evidence")
        for name, plan in each(prompts["evidence"]["points"], "prompts.evidence.points"):
            need(plan, "prompts.evidence.points.{0}".format(name), "prompts.evidence.points.*")
        if not isinstance(overlay["record_columns"]["columns"], list) or not overlay["record_columns"]["columns"]:
            raise GeneratorError("form_overlay.json: record_columns.columns must be a non-empty list")
        for index, column in enumerate(overlay["record_columns"]["columns"]):
            need(column, "record_columns.columns[{0}]".format(index), "record_columns.columns[*]")
        need(overlay["commands"], "commands", "commands")
        for name, commands in each(overlay["commands"]["actions"], "commands.actions"):
            need(commands, "commands.actions.{0}".format(name), "commands.actions.*")
        need(overlay["import_config"], "import_config", "import_config")
        need(overlay["import_config"]["legacy_switches"], "import_config.legacy_switches",
             "import_config.legacy_switches")
        each(overlay["preflight"]["unreachable"], "preflight.unreachable")
        need(overlay["outputs"], "outputs", "outputs")
        for key, output in each(overlay["outputs"]["keys"], "outputs.keys"):
            need(output, "outputs.keys.{0}".format(key), "outputs.keys.*")
        for key, output in each(overlay["outputs"]["adapter_keys"], "outputs.adapter_keys"):
            need(output, "outputs.adapter_keys.{0}".format(key), "outputs.adapter_keys.*")
        each(overlay["outputs"]["wording"], "outputs.wording")
        each(overlay["outputs"]["computed_by_every_run"], "outputs.computed_by_every_run")
        each(overlay["outputs"]["not_registered"], "outputs.not_registered")
        need(overlay["progress_block"], "progress_block", "progress_block")
        need(overlay["live_block"], "live_block", "live_block")

    def _know(self, path, where):
        if not isinstance(path, str):
            raise GeneratorError("form_overlay.json ({0}): {1!r} is not a path (text)".format(where, path))
        if path not in self.by_path:
            raise GeneratorError(
                "form_overlay.json ({0}) names {1!r}, which the engine interface does not know".format(
                    where, path))
        return self.by_path[path]

    def _check_overlay_paths(self):
        """Every path the overlay names, anywhere, exists in the interface description."""
        overlay = self.overlay
        for path, entry in overlay["keys"].items():
            self._know(path, "keys")
            self._check_rule_paths(entry.get("visible_when"), "keys.{0}.visible_when".format(path))
            for mode in entry.get("modes", {}).values():
                for also in mode.get("also_writes", {}):
                    self._know(also, "keys.{0}.modes.also_writes".format(path))
            if "auto" in entry:
                self._know(entry["auto"]["of"], "keys.{0}.auto.of".format(path))
            if "ask" in entry:
                self._check_rule_paths(entry["ask"].get("visible_when"), "keys.{0}.ask".format(path))
        for name, control in overlay["controls"].items():
            where = "controls.{0}".format(name)
            self._check_rule_paths(control.get("visible_when"), where)
            for values in control.get("writes", {}).values():
                for path in values:
                    self._know(path, where + ".writes")
            for paths in control.get("hides", {}).values():
                for path in paths:
                    self._know(path, where + ".hides")
        for index, rule in enumerate(overlay["stage_rules"]):
            where = "stage_rules[{0}]".format(index)
            self._check_rule_paths(rule.get("when"), where)
            for path in rule["paths"]:
                self._know(path, where)
        for name, spec in self.preset_specs.items():
            for path in spec.get("set", {}):
                self._know(path, "presets.{0}.set".format(name))
        self._know(overlay["launch"]["progress_console"]["path"], "launch.progress_console")
        self._know(overlay["import_config"]["legacy_switches"]["subject"], "import_config.legacy_switches.subject")
        self._know(overlay["import_config"]["unattended_key"], "import_config.unattended_key")
        for block in overlay["stage_of_block"]:
            if block not in self.blocks:
                raise GeneratorError(
                    "form_overlay.json (stage_of_block) names block {0!r}, which the engine interface "
                    "does not know".format(block))

    def _check_rule_paths(self, rule, where):
        if isinstance(rule, dict) and "path" in rule:
            self._know(rule["path"], where)

    # -- small helpers ------------------------------------------------------------ #

    def _stage(self, value, where):
        if value not in self.stages and value not in STAGE_MARKS:
            raise GeneratorError(
                "{0}: earliest_stage {1!r} is not a stage, 'S-1' or 'none'".format(where, value))
        return value

    def _label(self, label, where):
        if not isinstance(label, str) or not label.strip():
            raise GeneratorError("{0}: a label must be a non-empty text".format(where))
        if len(label) > MAX_LABEL:
            raise GeneratorError(
                "{0}: label {1!r} has {2} characters; the limit is {3}".format(
                    where, label, len(label), MAX_LABEL))
        if ": " in label:
            raise GeneratorError("{0}: label {1!r} carries a 'Section:' prefix".format(where, label))
        return label

    def _help(self, *parts):
        return " ".join(_sentence(part) for part in parts if part and str(part).strip())

    def _add_field(self, key, label, ftype, default, help_text, *, where, place, block, order, index,
                   rule=None, sub=0, choices=None, choice_labels=None, low=None, high=None, path=None):
        record = {
            "key": key, "label": self._label(label, where), "type": ftype, "default": default,
            "choices": choices, "choice_labels": choice_labels, "min": low, "max": high,
            "help": help_text, "place": place, "block": block, "order": order, "index": index,
            "sub": sub, "rule": rule, "path": path, "where": where,
        }
        self.fields.append(record)
        return record

    @staticmethod
    def _required_mark(record, given, where):
        """A13: the overlay's 'required' (true | "confirm") and 'required_note' of a
        sub-field, checked as the shell checks them (lithocloud.core.params); only
        the run form carries them (files())."""
        if "required" not in given and "required_note" not in given:
            return
        required = given.get("required", False)
        if required is not True and required is not False and required != REQUIRED_CONFIRM:
            raise GeneratorError(
                "{0}: 'required' must be true, false or \"confirm\", got {1!r}".format(where, required))
        if required is not False and record["type"] not in REQUIRABLE_TYPES:
            raise GeneratorError(
                "{0}: 'required' is not allowed on a {1} field - its widget always holds a value; it applies "
                "to {2}".format(where, record["type"], ", ".join(REQUIRABLE_TYPES)))
        note = given.get("required_note")
        if note is not None:
            if required != REQUIRED_CONFIRM:
                raise GeneratorError("{0}: 'required_note' goes with \"required\": \"confirm\" only".format(where))
            if not isinstance(note, str) or not note.strip():
                raise GeneratorError("{0}: 'required_note' must be a non-empty sentence".format(where))
        if required is not False:
            record["required"] = required
            if note is not None:
                record["required_note"] = note.strip()

    def _choice_labels(self, choices, labels, where):
        if labels is None:
            return None
        unknown = set(labels) - set(choices)
        if unknown:
            raise GeneratorError(
                "{0}: choice_labels names {1}, not among the choices {2}".format(
                    where, sorted(map(str, unknown)), list(choices)))
        return [labels.get(choice, str(choice)) for choice in choices]

    def tick_specs(self, path):
        """[(field, choice, label, help prefix)] for a list key, in the
        interface's own order; refused when the overlay's ticks are not that list."""
        key = self.by_path[path]
        given = self.overlay["keys"].get(path, {}).get("ticks", {})
        unknown = set(given) - set(key["choices"])
        if unknown:
            raise GeneratorError(
                "form_overlay.json: keys.{0}.ticks names {1}, which the engine interface does not "
                "list ({2})".format(path, sorted(unknown), key["choices"]))
        base = self.overlay["keys"].get(path, {}).get("field", path.replace(".", "_"))
        specs = []
        for choice in key["choices"]:
            spec = given.get(choice, {})
            slug = "".join(ch if ch.isalnum() else "_" for ch in str(choice))
            label = spec.get("label") or str(choice).replace("_", " ").capitalize()
            specs.append((spec.get("field", "{0}_{1}".format(base, slug)), choice, label, spec.get("help")))
        return specs

    # -- the config keys ------------------------------------------------------------ #

    def place_keys(self):
        defaults = self.overlay["defaults"]
        groups = self.overlay["groups"]
        for index, key in enumerate(self.keys):
            path = key["path"]
            where = "keys.{0}".format(path)
            given = self.overlay["keys"].get(path, {})
            place = given.get("place", defaults.get("place"))
            if place not in PLACES:
                raise GeneratorError(
                    "engine interface key {0} has no placement: give it a 'place' in form_overlay.json "
                    "(one of {1}) or restore defaults.place".format(path, ", ".join(PLACES)))
            if place in ("adapter", "hidden"):
                if not str(given.get("reason", "")).strip():
                    raise GeneratorError("{0}: place {1!r} needs its 'reason'".format(where, place))
                self.not_fields[path] = (place, given["reason"])
                continue
            check = key["check"]
            widget = given.get("widget") or DEFAULT_WIDGET.get(check)
            if widget is None:
                raise GeneratorError(
                    "engine interface key {0} has check {1!r}, which no widget of this generator "
                    "carries: name a widget in form_overlay.json".format(path, check))
            if widget not in WIDGET_CHECKS or check not in WIDGET_CHECKS[widget]:
                raise GeneratorError(
                    "{0}: widget {1!r} cannot carry a key whose check is {2!r}".format(where, widget, check))
            if ({"labels", "browse"} & set(given)) and widget != "number_tuple":
                raise GeneratorError("{0}: 'labels' and 'browse' belong to a number_tuple widget".format(where))
            block = key["block"] or "top_level"
            if block not in self.overlay["stage_of_block"]:
                raise GeneratorError(
                    "engine interface block {0!r} (key {1}) has no stage in form_overlay.json "
                    "stage_of_block".format(block, path))
            stage = self._stage(given.get("earliest_stage", self.overlay["stage_of_block"][block]), where)
            rule = given.get("visible_when")
            if rule is None and place == "legacy":
                rule = {"preset": "legacy"}
            if "label" in given or widget in ("ticks", "reference"):
                label = given.get("label")
            else:
                label = derive_label(key)
                self.report["derived_labels"].append((path, label))
            common = {
                "where": where, "place": place, "block": block, "order": given.get("order"),
                "index": index, "rule": rule, "path": path,
            }
            prefix = given.get("help")
            legacy_help = groups.get("legacy_help") if place == "legacy" else None
            meaning = "{0}: {1}".format(path, key["meaning"])
            field_key = given.get("field", path.replace(".", "_"))
            entry = {"path": path, "widget": widget, "stage": stage}
            if "written_under" in given:
                if not isinstance(given["written_under"], str) or given["written_under"] not in self.preset_names:
                    raise GeneratorError("{0}: written_under must be a preset mode (default or legacy)".format(where))
                entry["written_under"] = given["written_under"]
            if widget not in ("scalar", "number"):
                self.report["widgets"].append((path, widget))
            getattr(self, "_w_" + widget)(key, given, entry, common, label, field_key,
                                          lambda *more: self._help(legacy_help, prefix, meaning, *more))
            self.entries[path] = entry

    def _number_bounds(self, key, given, where, default, integer):
        low, high = inclusive_bounds(key, default)
        note = None
        override = given.get("bounds")
        if override is not None:
            reason = str(override.get("reason", "")).strip()
            if not reason or set(override) - {"min", "max", "reason"}:
                raise GeneratorError("{0}: a bounds override is {{min, max, reason}} and needs its reason".format(where))
            before = (low, high)
            low = override.get("min", low)
            high = override.get("max", high)
            note = "Form limit: " + reason
            self.report["bounds"].append((key["path"], before, (low, high), reason))
        if integer:
            low = None if low is None else int(low)
            high = None if high is None else int(high)
        return low, high, note

    def _w_scalar(self, key, given, entry, common, label, field_key, helper):
        check = key["check"]
        choices = key.get("choices")
        if check == "bool":
            ftype = "bool"
        elif check in ("mode", "str") and choices:
            ftype = "choice"
        elif check == "str":
            ftype = "str"
        else:
            ftype = "int" if check == "int" else "float"
        default = key["default"]
        low = high = note = None
        if ftype in ("int", "float"):
            low, high, note = self._number_bounds(key, given, common["where"], default, ftype == "int")
            if ftype == "float" and isinstance(default, int) and not isinstance(default, bool):
                default = float(default)
        labels = self._choice_labels(choices, given.get("choice_labels"), common["where"]) if ftype == "choice" else None
        self._add_field(field_key, label, ftype, default, helper(note), low=low, high=high,
                        choices=list(choices) if ftype == "choice" else None, choice_labels=labels, **common)
        entry["widget"] = "scalar"
        entry["field"] = field_key

    def _w_number(self, key, given, entry, common, label, field_key, helper):
        """A nullable number shown as a number: its default comes from the
        default preset's example config, else from the value the interface
        pairs with a choice (choice_with), never from here."""
        integer = key["check"] == "opt_int"
        default = None
        for other in self.keys:
            for needs in (other.get("choice_with") or {}).values():
                if needs.get(key["path"]) is not None:
                    default = needs[key["path"]]
        low, high, note = self._number_bounds(key, given, common["where"], default, integer)
        self._add_field(field_key, label, "int" if integer else "float", default, helper(note),
                        low=low, high=high, **common)
        entry["widget"] = "scalar"
        entry["field"] = field_key
        entry["nullable_number"] = True
        entry["integer"] = integer
        bounds = _table_bounds(key, "value")
        if bounds is not None:
            entry["bounds"] = bounds

    def _w_optional_number(self, key, given, entry, common, label, field_key, helper):
        default = "" if key["default"] is None else self.adapter.number_text(key["default"])
        self._add_field(field_key, label, "str", default, helper(HINT_OPTIONAL), **common)
        entry["field"] = field_key
        entry["integer"] = key["check"] == "opt_int"
        bounds = _table_bounds(key, "value")
        if bounds is not None:
            entry["bounds"] = bounds

    def _w_numbers(self, key, given, entry, common, label, field_key, helper, count=None):
        default = "" if not key["default"] else self.adapter.numbers_text(key["default"])
        self._add_field(field_key, label, "str", default, helper(HINT_PAIR if count == 2 else HINT_NUMBERS),
                        **common)
        entry["widget"] = "numbers"
        entry["field"] = field_key
        if count is not None:
            entry["count"] = count
        entry["blank"] = key["default"]          # what a blank field leaves to the engine
        bounds = _table_bounds(key, "elements")
        if bounds is not None:
            entry["element_bounds"] = bounds

    def _w_pair(self, key, given, entry, common, label, field_key, helper):
        self._w_numbers(key, given, entry, common, label, field_key, helper, count=2)

    def _w_json(self, key, given, entry, common, label, field_key, helper):
        default = "" if key["default"] is None else json.dumps(key["default"])
        self._add_field(field_key, label, "str", default,
                        helper(HINT_JSON.format(key.get("elements") or "a JSON value")), **common)
        entry["field"] = field_key

    def _w_int_or_choice(self, key, given, entry, common, label, field_key, helper):
        choices = list(key["choices"])
        self._add_field(field_key, label, "str", str(key["default"]),
                        helper(HINT_INT_OR_CHOICE.format(" / ".join("'{0}'".format(c) for c in choices))),
                        **common)
        entry["field"] = field_key
        entry["choices"] = choices
        rng = key.get("range") or {}
        if rng.get("lo") is not None:
            entry["minimum"] = int(rng["lo"])

    def _w_adopt(self, key, given, entry, common, label, field_key, helper):
        valid = [example["value"] for example in (key.get("examples") or {}).get("valid", [])]
        self._add_field(field_key, label, "str", "", helper(), **common)
        entry["field"] = field_key
        entry["tokens"] = [value for value in valid if isinstance(value, str)]

    def _w_rotation_angle(self, key, given, entry, common, label, field_key, helper):
        pivot = given.get("pivot")
        valid = [example["value"] for example in (key.get("examples") or {}).get("valid", [])]
        if not any(isinstance(value, dict) and value.get("pivot") == pivot for value in valid):
            raise GeneratorError(
                "{0}: pivot {1!r} is not a pivot of the engine interface's valid examples".format(
                    common["where"], pivot))
        self._add_field(field_key, label, "str", "", helper(HINT_ROTATION.format(pivot)), **common)
        entry["field"] = field_key
        entry["pivot"] = pivot

    def _w_ticks(self, key, given, entry, common, label, field_key, helper):
        where = common["where"]
        ticks = []
        for sub, (field, choice, tick_label, tick_help) in enumerate(self.tick_specs(key["path"])):
            help_text = self._help(
                self.overlay["groups"].get("legacy_help") if common["place"] == "legacy" else None,
                given.get("help"), tick_help,
                "{0} [{1}]: {2}".format(key["path"], choice, key["meaning"]), HINT_TICKS)
            self._add_field(field, tick_label, "bool", choice in key["default"], help_text, sub=sub,
                            **{**common, "where": "{0}.ticks.{1}".format(where, choice)})
            ticks.append([field, choice])
        entry["ticks"] = ticks

    def _w_auto_choice(self, key, given, entry, common, label, field_key, helper):
        auto = given.get("auto") or {}
        where = common["where"]
        source = auto.get("of")
        if not source or self.by_path[source]["check"] != "mode_list":
            raise GeneratorError("{0}: auto.of must name a tick-box list".format(where))
        if list(self.by_path[source]["choices"]) != list(key["choices"]):
            raise GeneratorError(
                "{0}: the choices of {1} are not those of {2}".format(where, key["path"], source))
        value = auto.get("value")
        if not value or value in key["choices"]:
            raise GeneratorError("{0}: auto.value must be a word the engine does not use".format(where))
        tick_labels = [tick_label for _f, _c, tick_label, _h in self.tick_specs(source)]
        self._add_field(field_key, label, "choice", value, helper(),
                        choices=[value] + list(key["choices"]),
                        choice_labels=[auto.get("label", value)] + tick_labels, **common)
        entry["field"] = field_key
        entry["auto"] = value
        entry["of"] = source
        self.report["defaults"].append(
            (key["path"], field_key, value, key["default"],
             "the form's own choice: the adapter resolves it and never sends it"))

    def _record_columns(self, key, where):
        """The record_list columns of a 'records' key (A10, session V9): the keys, and which may stay empty,
        from EI - the longest {...} list of its elements text, in that order, which the object entries of
        its valid examples without a 'with' must hold (an entry without a key = that column is optional, e.g.
        the axial target of stereonet.exclude_sets, which has no id) -, each
        column's type (checked against those examples), label and bounds from the overlay's record_columns
        (the pipeline loader's bounds: EI gives none). The columns come in the shell's RecordColumn order."""
        spec = self.overlay["record_columns"]
        valid = [example["value"] for example in (key.get("examples") or {}).get("valid", []) if "with" not in example]
        entries = [item for value in valid if isinstance(value, list) for item in value if isinstance(item, dict)]
        given = [column["key"] for column in spec["columns"]]
        lists = [[part.strip() for part in group.split(",")] for group in
                 re.findall(r"\{([^{}]*)\}", str(key.get("elements") or ""))]
        named = max(lists, key=len) if lists else []
        seen = {name for item in entries for name in item}
        if not entries or named != given or seen != set(given):
            raise GeneratorError(
                "{0}: the engine interface's elements text names the entry keys {1} (its valid entries hold {2}), "
                "record_columns names {3} - they must be the same, in the same order".format(
                    where, named, sorted(seen), given))
        columns = []
        for column in spec["columns"]:
            at = "record_columns.columns.{0}".format(column["key"])
            if set(column) - COLUMN_ATTRS:
                raise GeneratorError("form_overlay.json: {0} has unknown attribute(s) {1} (a column has {2})".format(
                    at, sorted(set(column) - COLUMN_ATTRS), sorted(COLUMN_ATTRS)))
            if column["type"] not in COLUMN_TYPES:
                raise GeneratorError("{0}: type {1!r} is not a column type ({2})".format(
                    at, column["type"], " or ".join(COLUMN_TYPES)))
            examples = [item[column["key"]] for item in entries if column["key"] in item]
            numbers = all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in examples)
            whole = all(isinstance(value, int) and not isinstance(value, bool) for value in examples)
            if not examples or not numbers or (column["type"] == "int" and not whole):
                raise GeneratorError("{0}: type {1!r} does not fit the engine interface's examples {2} for {3}".format(
                    at, column["type"], examples, key["path"]))
            out = {"key": column["key"], "label": self._label(column["label"], at), "type": column["type"]}
            for name in ("min", "max"):
                bound = column.get(name)
                if bound is None:
                    continue
                if isinstance(bound, bool) or not isinstance(bound, (int, float)) or not math.isfinite(bound):
                    raise GeneratorError("{0}: {1!r} must be a finite number, got {2!r}".format(at, name, bound))
                out[name] = bound
            for name in ("min_exclusive", "max_exclusive"):
                flag = column.get(name, False)
                if not isinstance(flag, bool) or (flag and name[:3] not in out):
                    raise GeneratorError("{0}: {1!r} must be true or false, and true only with its bound".format(at, name))
                if flag:
                    out[name] = True
            if "min" in out and "max" in out and (out["min"] > out["max"] or (
                    out["min"] == out["max"] and (out.get("min_exclusive") or out.get("max_exclusive")))):
                raise GeneratorError("{0}: min and max leave no number".format(at))
            if any(column["key"] not in item for item in entries):
                out["optional"] = True
            columns.append(out)
        return columns

    def _w_records(self, key, given, entry, common, label, field_key, helper):
        where = common["where"]
        valid = [example["value"] for example in (key.get("examples") or {}).get("valid", [])]
        acceptable = valid + [key["default"]]
        columns = self._record_columns(key, where)
        hints = []
        entry["field"] = field_key
        entry["columns"] = columns
        if any(column["key"] == "id" and column.get("optional") for column in columns):
            hints.append(HINT_AXIAL)
        if "empty" in given:
            if given["empty"] not in acceptable:
                raise GeneratorError(
                    "{0}: 'empty' {1!r} is neither the default nor a valid example of the engine "
                    "interface".format(where, given["empty"]))
            entry["empty"] = given["empty"]
        hints.append(HINT_EMPTY_WRITES.format(json.dumps(given.get("empty", []))))
        if "if_hidden" in given:
            if given["if_hidden"] != "empty" or "empty" not in given:
                raise GeneratorError("{0}: if_hidden can only be 'empty', with 'empty' given".format(where))
            entry["if_hidden"] = "empty"
        record = self._add_field(field_key, label, "record_list", [], helper(*hints), **common)
        record["columns"] = columns
        ask = given.get("ask")
        if ask is not None:
            if ask.get("writes") not in acceptable:
                raise GeneratorError(
                    "{0}: ask.writes {1!r} is neither the default nor a valid example of the engine "
                    "interface".format(where, ask.get("writes")))
            entry["ask"] = {"field": ask["field"], "writes": ask["writes"]}
            if ask.get("not_in_batch"):
                entry["ask"]["not_in_batch"] = True
            self._add_field(
                ask["field"], ask["label"], "bool", False, self._help(ask.get("help")), sub=1,
                **{**common, "where": where + ".ask", "place": ask.get("place", common["place"]),
                   "order": ask.get("order"), "rule": ask.get("visible_when", common["rule"])})

    def _tuple_count(self, key, where, vectors):
        """A number_tuple's count: the one length of the vectors of EI's valid examples (A10: 2 or 3)."""
        lengths = {len(vector) for vector in vectors if isinstance(vector, list)}
        if len(lengths) != 1 or next(iter(lengths)) not in TUPLE_COUNTS:
            raise GeneratorError(
                "{0}: the engine interface's valid examples give the lengths {1}; a number_tuple needs one length "
                "of {2}".format(where, sorted(lengths), " or ".join(map(str, TUPLE_COUNTS))))
        return next(iter(lengths))

    @staticmethod
    def _tuple_shape(given, count, where):
        """A number_tuple's box labels (one non-empty text per box) and its Browse flag, from the overlay."""
        labels = given.get("labels")
        if not isinstance(labels, list) or len(labels) != count or any(
                not isinstance(text, str) or not text.strip() for text in labels):
            raise GeneratorError(
                "{0}: a number_tuple needs 'labels', {1} non-empty texts (one per box), got {2!r}".format(
                    where, count, labels))
        browse = given.get("browse", False)
        if not isinstance(browse, bool):
            raise GeneratorError("{0}: 'browse' must be true or false".format(where))
        return list(labels), browse

    def _w_number_tuple(self, key, given, entry, common, label, field_key, helper):
        """A pair (or triple) of numbers that may be left out (session V9): boxes; null = every box empty =
        the key is not written (the engine default null)."""
        where = common["where"]
        if key["default"] is not None or not key.get("nullable"):
            raise GeneratorError("{0}: a number_tuple writes nothing when its boxes are empty, so the engine "
                                 "interface's default must be null".format(where))
        valid = [example["value"] for example in (key.get("examples") or {}).get("valid", [])]
        count = self._tuple_count(key, where, valid)
        labels, browse = self._tuple_shape(given, count, where)
        record = self._add_field(field_key, label, "number_tuple", None, helper(HINT_TUPLE), **common)
        record.update(count=count, labels=labels, browse=browse)
        entry["field"] = field_key
        entry["count"] = count
        entry["blank"] = None

    def _w_reference(self, key, given, entry, common, label, field_key, helper):
        where = common["where"]
        kinds = {}
        for example in (key.get("examples") or {}).get("valid", []):
            value = example["value"]
            if isinstance(value, dict):
                kinds.update({name: "vector" for name in value})
            elif isinstance(value, str):
                kinds[value] = "token"
        modes = given.get("modes") or {}
        fields = given.get("fields") or {}
        if not modes or set(fields) != {"mode", "xyz"}:
            raise GeneratorError("{0}: the reference widget needs 'modes' and fields {{mode, xyz}}".format(where))
        if {"labels", "browse"} & set(fields["mode"]):
            raise GeneratorError("{0}.fields.mode: 'labels' and 'browse' belong to the boxes (fields.xyz)".format(where))
        table_modes = {}
        for name, spec in modes.items():
            if name not in kinds:
                raise GeneratorError(
                    "{0}: mode {1!r} is not a form of the engine interface's valid examples ({2})".format(
                        where, name, sorted(kinds)))
            table_modes[name] = {"kind": kinds[name]}
            if spec.get("presets") is not None:
                if spec["presets"] not in self.preset_names:
                    raise GeneratorError("{0}: mode {1}: presets must be default or legacy".format(where, name))
                table_modes[name]["presets"] = spec["presets"]
            for path, value in spec.get("also_writes", {}).items():
                if not value_fits(self.by_path[path], value):
                    raise GeneratorError(
                        "{0}: mode {1} writes {2} = {3!r}, which the engine interface refuses".format(
                            where, name, path, value))
            with_choice = (key.get("choice_with") or {}).get(name, {})
            missing = {p: v for p, v in with_choice.items() if spec.get("also_writes", {}).get(p) != v}
            if missing:
                raise GeneratorError(
                    "{0}: the engine interface pairs {1!r} with {2}; the mode must write it".format(
                        where, name, missing))
            if spec.get("also_writes"):
                table_modes[name]["also_writes"] = dict(spec["also_writes"])
        names = list(modes)
        vectors = [name for name in names if kinds[name] == "vector"]
        count = self._tuple_count(key, where + ".fields.xyz", [
            vector for example in (key.get("examples") or {}).get("valid", []) if isinstance(example["value"], dict)
            for vector in example["value"].values()])
        labels, browse = self._tuple_shape(fields["xyz"], count, where + ".fields.xyz")
        mode_field, xyz_field = fields["mode"]["field"], fields["xyz"]["field"]
        mode_record = self._add_field(
            mode_field, fields["mode"]["label"], "choice", names[0],
            self._help(fields["mode"].get("help"), "{0}: {1}".format(key["path"], key["meaning"])),
            choices=names, choice_labels=[modes[name].get("label", name) for name in names],
            **{**common, "where": where + ".fields.mode"})
        xyz_record = self._add_field(
            xyz_field, fields["xyz"]["label"], "number_tuple", None, self._help(fields["xyz"].get("help")), sub=1,
            **{**common, "where": where + ".fields.xyz", "rule": {"field": mode_field, "in": vectors}})
        xyz_record.update(count=count, labels=labels, browse=browse)
        self._required_mark(mode_record, fields["mode"], where + ".fields.mode")
        self._required_mark(xyz_record, fields["xyz"], where + ".fields.xyz")
        entry["fields"] = {"mode": mode_field, "xyz": xyz_field}
        entry["count"] = count
        entry["modes"] = table_modes

    # -- run options and controls --------------------------------------------------- #

    def place_run_options(self):
        self.run_options = {}
        self.plug_options = []
        self.action_fields = []       # fields of the redo action's form only, first in it (overlay order)
        for name, option in self.overlay["run_options"].items():
            where = "run_options.{0}".format(name)
            if "cli" not in option and option.get("action"):     # a choice of that action's form only
                self._action_choice(name, option, where)
                continue
            if "cli" not in option:                      # a tick box of the plug itself
                if option.get("type") != "bool" or option.get("action"):
                    raise GeneratorError(
                        "{0}: a run option without 'cli' is a tick box of the plug: \"type\": \"bool\", "
                        "no action".format(where))
                place = option.get("place")
                if place not in ("frequent", "advanced"):
                    raise GeneratorError("{0}: place must be frequent or advanced".format(where))
                self._add_field(name, option["label"], "bool", False, self._help(option.get("help")),
                                where=where, place=place, block="top_level", order=option.get("order"),
                                index=len(self.keys))
                self.plug_options.append(name)
                continue
            argument = self.cli.get(option.get("cli"))
            if argument is None:
                raise GeneratorError(
                    "form_overlay.json ({0}) names CLI argument {1!r}, which the engine interface "
                    "does not know".format(where, option.get("cli")))
            flag = argument["flags"][0]
            help_text = self._help(option.get("help"), "{0}: {1}".format(flag, argument["help"]))
            choices = argument.get("choices")
            auto = option.get("auto")
            if auto is not None and not (
                    isinstance(auto, dict) and isinstance(auto.get("value"), str) and auto["value"].strip()
                    and isinstance(auto.get("label"), str) and auto["label"].strip() and choices
                    and auto["value"] not in choices and option.get("action")):
                raise GeneratorError(
                    "{0}: 'auto' needs a text 'value' (not one of the engine's choices) and a 'label', on an "
                    "option of an action's own form whose argument has choices".format(where))
            if option.get("not_offered") is not None or option.get("not_offered_reason") is not None:
                left_out = option.get("not_offered")
                if not choices or not option.get("action") or not isinstance(left_out, list) or not left_out \
                        or any(choice not in choices for choice in left_out) \
                        or not self.has_text(option.get("not_offered_reason")):
                    raise GeneratorError(
                        "{0}: 'not_offered' lists choices of the engine interface that an action's own form leaves "
                        "out, with its 'not_offered_reason'".format(where))
                choices = [choice for choice in choices if choice not in left_out]
                if not choices:
                    raise GeneratorError("{0}: 'not_offered' leaves no choice".format(where))
            if choices:
                ftype, default = "choice", option.get("default", argument.get("default"))
                if auto is not None:
                    choices = [auto["value"]] + list(choices)
                if default not in choices:
                    raise GeneratorError(
                        "{0}: default {1!r} is not one of the engine interface's choices {2}".format(
                            where, default, choices))
            elif argument.get("type") == "flag":
                ftype, default = "bool", bool(argument.get("default"))
            else:
                ftype, default = "str", ""
            self.run_options[option["cli"]] = {"field": name, "flag": flag}
            if auto is not None:
                self.run_options[option["cli"]]["auto"] = auto["value"]
            if option.get("action"):                     # a field of that action's form only
                self._check_action(option, where)
                self.action_fields.append({
                    "key": name, "label": self._label(option["label"], where), "type": ftype,
                    "default": default, "choices": list(choices) if choices else None,
                    "choice_labels": self._choice_labels(choices, {auto["value"]: auto["label"]}, where)
                    if auto is not None else None,
                    "help": help_text, "action": option["action"],
                })
                continue
            place = option.get("place")
            if place not in ("frequent", "advanced"):
                raise GeneratorError("{0}: place must be frequent or advanced".format(where))
            self._add_field(name, option["label"], ftype, default, help_text, where=where, place=place,
                            block="top_level", order=option.get("order"), index=len(self.keys),
                            choices=list(choices) if choices else None)
        redo = self.run_options.get("redo", {}).get("field")
        if redo not in [field["key"] for field in self.action_fields]:
            raise GeneratorError("run_options: one option must carry \"action\": \"redo_stage\" (the redo option)")

    def _check_action(self, option, where):
        if option["action"] != "redo_stage":
            raise GeneratorError(
                "{0}: only the redo_stage action has fields of its own, not {1!r}".format(where, option["action"]))

    def _action_choice(self, name, option, where):
        """A choice of the plug on the redo action's form only (e.g. 'Settings'):
        not an engine argument, resolved by the adapter."""
        self._check_action(option, where)
        choices = option.get("choices")
        if option.get("type") != "choice" or not isinstance(choices, list) or not choices or not all(
                isinstance(choice, str) and choice.strip() for choice in choices) or len(set(choices)) != len(choices):
            raise GeneratorError(
                "{0}: a run option with 'action' and no 'cli' is a choice of the plug: \"type\": \"choice\" "
                "and 'choices', a list of distinct texts".format(where))
        default = option.get("default")
        if default not in choices:
            raise GeneratorError("{0}: default {1!r} is not one of its choices {2}".format(where, default, choices))
        self.run_options[name] = {"field": name, "choices": list(choices), "default": default}
        self.action_fields.append({
            "key": name, "label": self._label(option["label"], where), "type": "choice", "default": default,
            "choices": list(choices), "choice_labels": self._choice_labels(choices, option.get("choice_labels"), where),
            "help": self._help(option.get("help")), "action": option["action"],
        })

    def place_controls(self):
        for name, control in self.overlay["controls"].items():
            where = "controls.{0}".format(name)
            choices = list(control.get("choices") or [])
            default = control.get("default")
            if not choices or default not in choices:
                raise GeneratorError("{0}: needs 'choices' and a 'default' among them".format(where))
            writes = control.get("writes", {})
            hides = control.get("hides", {})
            if set(writes) - set(choices) or set(hides) - set(choices):
                raise GeneratorError("{0}: writes / hides name a choice that is not offered".format(where))
            for choice, values in writes.items():
                for path, value in values.items():
                    if not value_fits(self.by_path[path], value):
                        raise GeneratorError(
                            "{0}: {1} writes {2} = {3!r}, which the engine interface refuses".format(
                                where, choice, path, value))
                    if path not in hides.get(choice, []):
                        raise GeneratorError(
                            "{0}: {1} writes {2} but does not hide its field: two things would write "
                            "one key".format(where, choice, path))
            place = control.get("place")
            if place not in ("frequent", "advanced"):
                raise GeneratorError("{0}: place must be frequent or advanced".format(where))
            self._add_field(
                name, control["label"], "choice", default, self._help(control.get("help")), where=where,
                place=place, block="top_level", order=control.get("order"), index=len(self.keys),
                rule=control.get("visible_when"), choices=choices,
                choice_labels=self._choice_labels(choices, control.get("choice_labels"), where))
            hidden_paths = sorted({path for paths in hides.values() for path in paths})
            for path in hidden_paths:
                if path not in self.entries:
                    raise GeneratorError("{0}: hides {1}, which is not a field of the form".format(where, path))
                live = [choice for choice in choices if path not in hides.get(choice, [])]
                for record in self.fields:
                    if record["path"] != path:
                        continue
                    if record["rule"] is not None:
                        raise GeneratorError(
                            "{0}: {1} already has a visible_when; a field has ONE controller".format(
                                where, record["key"]))
                    record["rule"] = {"field": name, "in": live}
            self.controls.append({
                "field": name, "default": default, "stage": self._stage(control["earliest_stage"], where),
                "writes": {choice: dict(values) for choice, values in writes.items()},
                "hides": {choice: list(paths) for choice, paths in hides.items()},
            })

    # -- the launch and the results (V2) ------------------------------------------------- #

    def place_launch(self):
        """form_table.json 'launch': how the adapter starts the engine and
        reads its end. Every value comes from, or is checked against, the
        interface description (cli, environment, prompts, progress, outputs)."""
        spec = self.overlay["launch"]
        ei = self.ei
        command = str(ei["cli"].get("command", "")).split()
        if len(command) != 3 or command[:2] != ["python", "-m"]:
            raise GeneratorError(
                "the engine interface's cli.command {0!r} is not 'python -m <module>'".format(ei["cli"].get("command")))
        notes = " ".join(str(note) for note in ei.get("environment", {}).get("notes", []))
        flags = spec["python_flags"]
        if not isinstance(flags, list):
            raise GeneratorError("launch.python_flags must be a list")
        for flag in flags:
            if "python {0}".format(flag) not in notes:
                raise GeneratorError(
                    "launch.python_flags: the engine interface's environment.notes never ask for "
                    "'python {0}'".format(flag))
        environment = spec["environment"]
        for name, value in (environment.items() if isinstance(environment, dict) else [(environment, None)]):
            if not isinstance(value, str) or not value or str(name) not in notes:
                raise GeneratorError(
                    "launch.environment: {0} is not a variable the engine interface's environment.notes "
                    "name, with a text value".format(name))
        merged = dict(environment)
        for name, variable in spec["plug_environment"].items():
            where = "launch.plug_environment.{0}".format(name)
            if set(variable) != {"value", "reason"} or not isinstance(variable["value"], str) \
                    or not variable["value"] or not isinstance(variable["reason"], str) or not variable["reason"].strip():
                raise GeneratorError("{0}: needs exactly a text 'value' and a 'reason'".format(where))
            if name in merged:
                raise GeneratorError("{0}: launch.environment already sets it".format(where))
            merged[name] = variable["value"]
        exits = [str(text) for text in ei["cli"]["exit"]]
        for meaning, code in spec["exit"].items():
            if isinstance(code, bool) or not isinstance(code, int) or not any(
                    text.startswith("{0}:".format(code)) for text in exits):
                raise GeneratorError(
                    "launch.exit.{0}: {1!r} is not an exit code of the engine interface's cli.exit".format(meaning, code))
        refusals = ei["cli"]["refusals"]
        crash = re.search(r"a crash contains '([^']+)'", " ".join(exits))
        if crash is None or crash.group(1) not in [refusal.get("message") for refusal in refusals]:
            raise GeneratorError(
                "the engine interface's cli.exit names no crash marker ('a crash contains ...') that "
                "cli.refusals lists")
        formats = [str(text) for text in ei["progress"]["line_formats"]]
        prefix = os.path.commonprefix(formats).split("<")[0] if formats else ""
        if not prefix.strip():
            raise GeneratorError("the engine interface's progress.line_formats share no prefix")
        prompts = {prompt.get("id"): prompt for prompt in ei["prompts"]}
        anchors = []
        for prompt in ei["prompts"]:
            anchor = prompt.get("anchor")
            if not isinstance(anchor, str) or not anchor.strip():
                raise GeneratorError("the engine interface's prompt {0!r} has no anchor".format(prompt.get("id")))
            if anchor not in anchors:
                anchors.append(anchor)
        stops = []
        for index, stop in enumerate(spec["operator_stops"]):
            where = "launch.operator_stops[{0}]".format(index)
            if not isinstance(stop["prompt"], str) or not isinstance(stop["answer"], str):
                raise GeneratorError("{0}: prompt and answer must be texts (a prompt id, an answer)".format(where))
            prompt = prompts.get(stop["prompt"])
            if prompt is None:
                raise GeneratorError("{0}: {1!r} is not a prompt of the engine interface".format(where, stop["prompt"]))
            answer = next((item for item in prompt.get("answers", []) if item.get("answer") == stop["answer"]), None)
            if answer is None:
                raise GeneratorError("{0}: {1!r} is not an answer of {2}".format(where, stop["answer"], stop["prompt"]))
            found = re.search(r"SystemExit '(.+?)'(?=\s|;|,|$)", str(answer.get("effect", "")))
            if found is None:
                raise GeneratorError(
                    "{0}: the answer {1!r} of {2} does not stop with a SystemExit message ({3!r})".format(
                        where, stop["answer"], stop["prompt"], answer.get("effect")))
            message = found.group(1)
            family = next((refusal["family"] for refusal in refusals
                           if refusal.get("message") and refusal["message"] in message), None)
            stops.append({"prompt": stop["prompt"], "answer": stop["answer"], "message": message,
                          "refusal": family})
        console = spec["progress_console"]
        if console["path"] not in ei["progress"].get("config_keys", []) \
                or not value_fits(self.by_path[console["path"]], console["value"]):
            raise GeneratorError(
                "launch.progress_console: {0} = {1!r} is not a progress key and value of the engine "
                "interface".format(console["path"], console["value"]))
        rules = " ".join(str(rule) for rule in ei["outputs"]["rules"])
        folders = [folder["folder"] for folder in ei["outputs"]["folders"]]
        tools = {}
        for name, tool in spec["tools"].items():
            rule = next((str(item) for item in ei["outputs"]["rules"]
                         if "python -m {0} ".format(tool["module"]) in str(item)), None)
            if rule is None:
                raise GeneratorError(
                    "launch.tools.{0}: the engine interface's outputs.rules never name 'python -m {1}'".format(
                        name, tool["module"]))
            if tool["folder"] not in folders or tool["folder"] not in rule:
                raise GeneratorError(
                    "launch.tools.{0}: {1!r} is not the outputs folder the engine interface says "
                    "'python -m {2}' writes".format(name, tool["folder"], tool["module"]))
            needs = list(tool["needs"])
            if not needs or any(stage not in self.stages for stage in needs):
                raise GeneratorError("launch.tools.{0}: needs must list stages of the engine".format(name))
            tools[name] = {"module": tool["module"], "folder": tool["folder"], "needs": needs}
        method = re.search(r"<method> expands over (\S+) ([\w.]+):", rules)
        if method is None:
            raise GeneratorError("the engine interface's outputs.rules do not say what <method> expands over")
        self.launch = {
            "module": command[2],
            "python_flags": list(flags),
            "environment": merged,
            "flags": {name: self.cli[name]["flags"][0] for name in ("config", "runs_dir", "resume")},
            "exit": dict(spec["exit"]),
            "crash_marker": crash.group(1),
            "progress_prefix": prefix,
            "progress_console": {"path": console["path"], "value": console["value"]},
            "operator_stops": stops,
            "prompt_anchors": anchors,
            "tools": tools,
            "method_source": {"file": method.group(1), "path": method.group(2).split(".")},
        }

    def build_outputs(self):
        """form_table.json 'outputs': which files each output key registers,
        all of them paths of the interface's outputs.folders; every interface
        output is registered by one key or listed as never registered."""
        spec = self.overlay["outputs"]
        kinds = {}
        self.ei_files = {}
        for folder in self.ei["outputs"]["folders"]:
            for item in folder["files"]:
                kinds.setdefault(item["path"], set()).add(item["kind"])
                self.ei_files.setdefault(item["path"], []).append((folder["folder"], item))
        computed = self._computed_by_every_run()
        captions = set()
        rules = " ".join(str(rule) for rule in self.ei["outputs"]["rules"])
        claimed = {}
        outputs = []
        for key, output in spec["keys"].items():
            where = "outputs.keys.{0}".format(key)
            if set(output) - OUTPUT_ATTRS:
                raise GeneratorError("{0} has unknown attribute(s) {1}".format(where, sorted(set(output) - OUTPUT_ATTRS)))
            if output["type"] not in OUTPUT_TYPES:
                raise GeneratorError("{0}: type {1!r} is not one of the shell's {2}".format(where, output["type"], OUTPUT_TYPES))
            files = output["files"]
            if not isinstance(files, list) or not files:
                raise GeneratorError("{0}: files must be a non-empty list".format(where))
            for path in files:
                if not isinstance(path, str):
                    raise GeneratorError("{0}: {1!r} is not an output path (text)".format(where, path))
                if path not in kinds:
                    raise GeneratorError(
                        "{0} names {1!r}, which the engine interface does not know (not a path of its "
                        "outputs.folders)".format(where, path))
                if path in claimed:
                    raise GeneratorError("{0} and outputs.keys.{1} both register {2}".format(where, claimed[path], path))
                if path.endswith(NEVER_REGISTERED_SUFFIXES) or path in NEVER_REGISTERED_PATHS:
                    raise GeneratorError("{0}: {1} is never registered (spec 1.10)".format(where, path))
                if ("point_cloud" in kinds[path]) != (output["type"] == "pointcloud"):
                    raise GeneratorError(
                        "{0}: {1} is a {2} of the engine interface, which a {3} output cannot carry".format(
                            where, path, "/".join(sorted(kinds[path])), output["type"]))
                for placeholder in re.findall(r"<[^>]+>", path):
                    if placeholder not in rules:
                        raise GeneratorError(
                            "{0}: {1} has the placeholder {2}, which the engine interface's outputs.rules do "
                            "not expand".format(where, path, placeholder))
                claimed[path] = key
            entry = {"key": key, "type": output["type"], "files": list(files)}
            if "only_when" in output:
                if output["only_when"] not in self.plug_options:
                    raise GeneratorError(
                        "{0}: only_when must name a run option of the plug itself (a tick box without "
                        "'cli')".format(where))
                entry["only_when"] = output["only_when"]
            if "skip_on_redo_when_resumed_has" in output:
                stage = output["skip_on_redo_when_resumed_has"]
                if stage not in self.stages or not str(output.get("reason", "")).strip():
                    raise GeneratorError(
                        "{0}: skip_on_redo_when_resumed_has must be a stage, with its reason".format(where))
                entry["skip_on_redo_when_resumed_has"] = stage
            if "skip_when_present" in output:
                marker = output["skip_when_present"]
                if not isinstance(marker, str) or marker not in kinds or marker not in spec["not_registered"] \
                        or not str(output.get("reason", "")).strip():
                    raise GeneratorError(
                        "{0}: skip_when_present must name an output the engine interface lists and the overlay "
                        "never registers, with its reason".format(where))
                entry["skip_when_present"] = marker
            entry.update(self._result_texts(output, where, captions))
            entry["optional"] = self._optional(output, computed)
            outputs.append(entry)
        for path, reason in spec["not_registered"].items():
            where = "outputs.not_registered"
            if path not in kinds:
                raise GeneratorError(
                    "{0} names {1!r}, which the engine interface does not know (not a path of its "
                    "outputs.folders)".format(where, path))
            if path in claimed:
                raise GeneratorError("{0} names {1}, which outputs.keys.{2} registers".format(where, path, claimed[path]))
            if not str(reason).strip():
                raise GeneratorError("{0}: {1} needs its reason".format(where, path))
        missing = [path for path in kinds if path not in claimed and path not in spec["not_registered"]]
        if missing:
            raise GeneratorError(
                "the engine interface output(s) {0} are neither registered by an output key nor listed "
                "under outputs.not_registered".format(", ".join(missing)))
        asked = {entry.get("auto_if") for entry in self.overlay["prompts"]["entries"].values()
                 if isinstance(entry, dict)}
        unused = [name for name in self.plug_options
                  if name not in asked and not any(entry.get("only_when") == name for entry in outputs)]
        if unused:
            raise GeneratorError("run option(s) {0} without 'cli' are named by no output's only_when and by no "
                                 "prompts entry's auto_if".format(unused))
        self.outputs = outputs
        self.adapter_outputs = self._adapter_outputs(captions)
        unused = sorted(set(self._wording()) - captions)
        if unused:
            raise GeneratorError("outputs.wording: {0} is used by no output's caption".format(", ".join(unused)))

    def _wording(self):
        """outputs.wording without its source: W1-W8, W8_when and the plug's own sentences."""
        wording = {name: text for name, text in self.overlay["outputs"]["wording"].items()
                   if name not in ("source", "W8_when")}
        for name in WORDING_RULES + ("W8_when",):
            text = self.overlay["outputs"]["wording"].get(name)
            if not isinstance(text, str) or not text.strip() or text != text.strip():
                raise GeneratorError("outputs.wording.{0} must be a text without surrounding spaces".format(name))
        for name, text in wording.items():
            if name not in WORDING_RULES and (not isinstance(text, str) or not text.strip().endswith(".")):
                raise GeneratorError("outputs.wording.{0}: a caption sentence of the plug ends with '.'".format(name))
        return wording

    @staticmethod
    def has_text(value):
        """A reason, a note: a text with something in it (never null or a number)."""
        return isinstance(value, str) and bool(value.strip())

    @staticmethod
    def rule_sentence(text):
        """A wording rule as a caption sentence: its words as given, the first
        letter upper case, a full stop at the end."""
        return text[:1].upper() + text[1:] + ("" if text.endswith(".") else ".")

    def compose_caption(self, caption, where, used):
        """The caption text of caption {use, w8_dip}: W1-W7 as sentences, the plug's
        own sentences, then W8 after outputs.wording.W8_when, with the result's
        measured-dip columns."""
        if not isinstance(caption, dict) or set(caption) - CAPTION_ATTRS or "use" not in caption:
            raise GeneratorError("{0}.caption must be {{use[, w8_dip]}}".format(where))
        use = caption["use"]
        wording = self._wording()
        if not isinstance(use, list) or not use or any(not isinstance(name, str) for name in use) \
                or len(set(use)) != len(use):
            raise GeneratorError("{0}.caption.use must list wording ids, each once".format(where))
        unknown = [name for name in use if name not in wording]
        if unknown:
            raise GeneratorError("{0}.caption.use names {1}, which outputs.wording does not have".format(where, unknown))
        rules = [name for name in use if name in WORDING_RULES]
        if use[:len(rules)] != sorted(rules, key=WORDING_RULES.index):
            raise GeneratorError("{0}.caption.use: the rules come first, in the order W1-W8".format(where))
        dip = caption.get("w8_dip")
        if ("W8" in use) != (dip is not None):
            raise GeneratorError("{0}.caption: W8 goes with w8_dip (the measured face dip columns), and only with it".format(where))
        if dip is not None and (not isinstance(dip, str) or not dip.strip()):
            raise GeneratorError("{0}.caption.w8_dip must name the columns".format(where))
        sentences = [self.rule_sentence(wording[name]) if name in WORDING_RULES else wording[name].strip()
                     for name in use if name != "W8"]
        if dip is not None:
            sentences.append("{0}: {1} ({2}).".format(
                self.rule_sentence(self.overlay["outputs"]["wording"]["W8_when"])[:-1], wording["W8"], dip.strip()))
        used.update(use)
        return " ".join(sentences)

    def _result_texts(self, output, where, used):
        """{label[, first][, caption]} of an output: how the shell names, places and
        explains it (A9)."""
        label = output.get("label")
        if not isinstance(label, str) or not label.strip() or label != label.strip() \
                or len(label.splitlines()) != 1 or len(label) > MAX_OUTPUT_LABEL:
            raise GeneratorError(
                "{0}: label must be one line of at most {1} characters, without surrounding spaces "
                "(A9), got {2!r}".format(where, MAX_OUTPUT_LABEL, label))
        texts = {"label": label}
        if "first" in output:
            if not isinstance(output["first"], bool):
                raise GeneratorError("{0}: first must be true or false".format(where))
            texts["first"] = output["first"]
        else:
            texts["first"] = False
        if "caption" in output:
            texts["caption"] = self.compose_caption(output["caption"], where, used)
        return texts

    def _computed_by_every_run(self):
        """{action: the stages every run of it computes} (outputs.computed_by_every_run)."""
        spec = self.overlay["outputs"]["computed_by_every_run"]
        where = "outputs.computed_by_every_run"
        if set(spec) != set(RUN_ACTIONS) | {"reason"} or not self.has_text(spec.get("reason")):
            raise GeneratorError("{0} must give the stages of {1}, with its reason".format(where, " and ".join(RUN_ACTIONS)))
        computed = {}
        for action in RUN_ACTIONS:
            stages = spec[action]
            if not isinstance(stages, list) or any(stage not in self.stages for stage in stages):
                raise GeneratorError("{0}.{1} must list stages of the engine interface".format(where, action))
            computed[action] = set(stages)
        return computed

    def _always_written(self, path):
        """True when the interface writes *path* whenever its folder is written: an
        entry with no requires, no data condition, not partial and not LAS, or entries
        that differ only by both values of one boolean key (06 default / legacy)."""
        whens = [item.get("when") or {} for _folder, item in self.ei_files[path]]
        plain = [when for when in whens if when.get("data") is None and not when.get("partial") and not when.get("las")]
        if len(plain) != len(whens):
            return False
        if any(not when.get("requires") for when in plain):
            return True
        names = {tuple(sorted(when["requires"])) for when in plain}
        if len(names) != 1 or len(next(iter(names))) != 1:
            return False
        (name,) = next(iter(names))
        return {when["requires"][name] for when in plain} == {True, False}

    def _folder_stage(self, path):
        """'.' for the run root, the stage a stage folder belongs to, else None
        (analysis/: written only after a computed 04 with stereonets on)."""
        folder = self.ei_files[path][0][0]
        if folder == ".":
            return "."
        head = folder.split("/")[0]
        return head if head in self.stages else None

    def _optional(self, output, computed):
        """{action: optional} for the shell (A9): see the module docstring."""
        conditional = any(name in output for name in ("only_when", "skip_on_redo_when_resumed_has", "skip_when_present"))
        folders = {self._folder_stage(path) for path in output["files"] if self._always_written(path)}
        optional = {}
        for action in RUN_ACTIONS:
            sure = "." in folders or bool(folders & computed[action]) or set(self.stages) <= folders
            optional[action] = conditional or not sure
        return optional

    def _adapter_outputs(self, used):
        """outputs.adapter_keys: outputs the adapter writes itself on every success
        (never optional), each named by a constant of adapter.py."""
        named = {value for value in vars(self.adapter).values() if isinstance(value, str)}
        entries = []
        for key, spec in self.overlay["outputs"]["adapter_keys"].items():
            where = "outputs.adapter_keys.{0}".format(key)
            if set(spec) - ADAPTER_OUTPUT_ATTRS:
                raise GeneratorError("{0} has unknown attribute(s) {1}".format(where, sorted(set(spec) - ADAPTER_OUTPUT_ATTRS)))
            if spec["type"] not in OUTPUT_TYPES:
                raise GeneratorError("{0}: type {1!r} is not one of the shell's {2}".format(where, spec["type"], OUTPUT_TYPES))
            if key in self.overlay["outputs"]["keys"] or key not in named:
                raise GeneratorError("{0}: not a key adapter.py writes itself (no constant of adapter.py names it), "
                                     "or one outputs.keys registers".format(where))
            if not isinstance(spec["action"], str) or spec["action"] in RUN_ACTIONS or not spec["action"].strip():
                raise GeneratorError("{0}: action must name the action that writes it (not {1})".format(where, RUN_ACTIONS))
            if not self.has_text(spec["reason"]):
                raise GeneratorError("{0} needs its reason".format(where))
            entry = {"key": key, "type": spec["type"], "action": spec["action"]}
            entry.update(self._result_texts(spec, where, used))
            entry["optional"] = False
            entries.append(entry)
        return entries

    def build_progress(self):
        """form_table.json 'progress': the manifest progress block (A8) and the
        actions that declare it - the overlay's file, slot map and terminal states,
        checked against EI progress; schema and stages read from EI."""
        spec = self.overlay["progress_block"]
        where = "progress_block"
        ei = self.ei["progress"]
        if set(spec) - PROGRESS_ATTRS:
            raise GeneratorError("{0} has unknown attribute(s) {1}".format(where, sorted(set(spec) - PROGRESS_ATTRS)))
        actions = spec["actions"]
        if not isinstance(actions, list) or not actions or any(not isinstance(a, str) for a in actions) \
                or len(set(actions)) != len(actions) \
                or any(action not in RUN_ACTIONS for action in actions):
            raise GeneratorError("{0}.actions must list actions of {1}, each once".format(where, RUN_ACTIONS))
        pattern = spec["file"]
        parts = pattern.split("/") if isinstance(pattern, str) else []
        if len(parts) != 2 or parts[0] != "*" or parts[1] != ei["file"] or not self.has_text(spec["file_reason"]):
            raise GeneratorError(
                "{0}.file must be \"*/{1}\" - the engine's progress file (EI progress.file) at the root of the native "
                "run folder, one folder below the job's - with its file_reason".format(where, ei["file"]))
        switch = self.by_path.get("progress.file")
        if switch is None or switch.get("default") is not True \
                or self.overlay["keys"].get("progress.file", {}).get("place") != "adapter":
            raise GeneratorError(
                "{0}: the engine writes {1} only with progress.file true - its interface default must be true "
                "and the plug must never write it (keys.progress.file place 'adapter')".format(where, ei["file"]))
        names = [key["name"] for key in ei["keys"]]
        fields = spec["fields"]
        if not isinstance(fields, dict) or "state" not in fields:
            raise GeneratorError("{0}.fields must map the slot 'state'".format(where))
        unknown = [slot for slot in fields if slot not in PROGRESS_SLOTS]
        if unknown:
            raise GeneratorError("{0}.fields: {1} is not a display slot of the shell {2}".format(where, unknown, PROGRESS_SLOTS))
        read = {}                                   # slot -> the progress keys it shows
        for slot, value in fields.items():
            if isinstance(value, list):
                if slot not in COMPOSABLE_SLOTS or not value:
                    raise GeneratorError(
                        "{0}.fields.{1}: only {2} may give a list of templates, and not an empty one".format(
                            where, slot, ", ".join(COMPOSABLE_SLOTS)))
                read[slot] = [name for template in value
                              for name in self._template_keys(template, "{0}.fields.{1}".format(where, slot))]
            else:
                read[slot] = [value]
        foreign = [value for keys in read.values() for value in keys if not isinstance(value, str) or value not in names]
        if foreign:
            raise GeneratorError("{0}.fields: {1} is not a key of the engine's progress file (EI progress.keys)".format(
                where, foreign))
        shown = [name for keys in read.values() for name in dict.fromkeys(keys)]
        if len(set(shown)) != len(shown):
            raise GeneratorError("{0}.fields: a key of the progress file is mapped twice".format(where))
        terminal = spec["terminal"]
        if not isinstance(terminal, list) or not terminal or any(not isinstance(s, str) for s in terminal) \
                or len(set(terminal)) != len(terminal) or any(state not in ei["states"] for state in terminal) \
                or not self.has_text(spec["terminal_reason"]):
            raise GeneratorError("{0}.terminal must list states of EI progress.states {1}, each once, with its "
                                 "terminal_reason".format(where, ei["states"]))
        block = {"file": pattern, "schema": ei["schema"],
                 "fields": {slot: list(fields[slot]) if isinstance(fields[slot], list) else fields[slot]
                            for slot in PROGRESS_SLOTS if slot in fields},
                 "terminal": list(terminal), "stages": list(self.stages)}
        self.progress = {"actions": list(actions), "block": block}

    def build_live(self):
        """form_table.json 'live': the manifest live_outputs block (A14) of the
        actions that declare it and how often the adapter rewrites the file
        (session L3) - the overlay's live_block checked against the shell's
        rules: a file name in the job's run folder that is not outputs.json, a
        poll_ms in the shell's range, a rewrite at least once per poll."""
        spec = self.overlay["live_block"]
        where = "live_block"
        if set(spec) - LIVE_ATTRS:
            raise GeneratorError("{0} has unknown attribute(s) {1}".format(where, sorted(set(spec) - LIVE_ATTRS)))
        actions = spec["actions"]
        if not isinstance(actions, list) or not actions or any(not isinstance(a, str) for a in actions) \
                or len(set(actions)) != len(actions) or any(action not in RUN_ACTIONS for action in actions):
            raise GeneratorError("{0}.actions must list actions of {1}, each once".format(where, RUN_ACTIONS))
        name = spec["file"]
        if not isinstance(name, str) or not name.strip() or name != name.strip() or name in (".", "..") \
                or any(char in name for char in "/\\*?[]") or name.rstrip(". ").lower() == REGISTRATION_FILE \
                or not self.has_text(spec["file_reason"]):
            raise GeneratorError(
                "{0}.file must be the name of a file in the job's run folder - not {1}, no folder, no pattern - "
                "with its file_reason".format(where, REGISTRATION_FILE))
        poll = spec["poll_ms"]
        if isinstance(poll, bool) or not isinstance(poll, int) or not LIVE_POLL_MS[0] <= poll <= LIVE_POLL_MS[1]:
            raise GeneratorError("{0}.poll_ms must be a whole number from {1} to {2} (the shell's range)".format(
                where, *LIVE_POLL_MS))
        every = spec["every_s"]
        if isinstance(every, bool) or not isinstance(every, (int, float)) or not math.isfinite(every) \
                or every <= 0 or every * 1000 > poll or not self.has_text(spec["every_reason"]):
            raise GeneratorError(
                "{0}.every_s must be a number of seconds above 0 and at most poll_ms ({1} ms) - a rewrite at least "
                "once per poll - with its every_reason".format(where, poll))
        self.live = {"actions": list(actions), "block": {"file": name, "poll_ms": poll}, "every_s": every}

    @staticmethod
    def _template_keys(template, where):
        """The progress keys a composed template names in braces - the shell's rule (lithocloud.core.progress
        template_keys): a non-empty text, balanced braces, no empty key, at least one key."""
        if not isinstance(template, str) or not template.strip():
            raise GeneratorError("{0}: a template must be a non-empty text, got {1!r}".format(where, template))
        keys = [match.strip() for match in re.findall(r"\{([^{}]*)\}", template)]
        rest = re.sub(r"\{[^{}]*\}", "", template)
        if "{" in rest or "}" in rest:
            raise GeneratorError("{0}: template {1!r} has unbalanced braces".format(where, template))
        if any(not key for key in keys):
            raise GeneratorError("{0}: template {1!r} has an empty key in braces".format(where, template))
        if not keys:
            raise GeneratorError("{0}: template {1!r} names no key of the progress file".format(where, template))
        return keys

    def build_commands(self):
        """form_table.json 'commands' (session V9 item 6, A11): the pre-flight and import command templates of
        both run actions, as engine.yaml declares them (a test compares). Each runs this plug's adapter with
        its own command word (adapter.CHECK_COMMANDS), names the action, writes its answer into {run_dir} and
        reads the form ({params_file}); only the import reads the operator's file ({json_file})."""
        spec = self.overlay["commands"]
        where = "commands.actions"
        actions = spec["actions"]
        if set(actions) != set(RUN_ACTIONS):
            raise GeneratorError("{0} must give both run actions {1}, no other".format(where, list(RUN_ACTIONS)))
        words = dict(getattr(self.adapter, "CHECK_COMMANDS", {}))
        commands = {}
        for action in RUN_ACTIONS:
            given = actions[action]
            if set(given) != {"preflight", "import_config"}:
                raise GeneratorError("{0}.{1} must give preflight and import_config, nothing else".format(where, action))
            commands[action] = {}
            for name in ("preflight", "import_config"):
                template = given[name]
                at = "{0}.{1}.{2}".format(where, action, name)
                tokens = template.split() if isinstance(template, str) else []
                if tokens[:3] != ["{python}", "adapter.py", words.get(name)]:
                    raise GeneratorError("{0} must start with '{{python}} adapter.py {1}'".format(at, words.get(name)))
                for needed in ("{action}", "{params_file}", "{run_dir}"):
                    if needed not in tokens:
                        raise GeneratorError("{0} must pass {1} as an argument of its own".format(at, needed))
                if ("{json_file}" in template) != (name == "import_config"):
                    raise GeneratorError("{0}: {{json_file}} goes in import_config only, and it must be there".format(at))
                commands[action][name] = template
        self.commands = commands

    def build_import(self):
        """form_table.json 'import' (session V9 item 4): the legacy switches an imported config is read for -
        the keys of EI's rule that refuses its subject under any legacy switch (X24: joint_sets.fit_on 'clean'),
        besides the subject, each with the value that turns it on, taken from that rule's own probes."""
        spec = self.overlay["import_config"]["legacy_switches"]
        config = self.ei["config"]
        rule = next((item for item in config["cross_field_rules"] + config["stage_rules"]
                     if item.get("id") == spec["rule"]), None)
        where = "import_config.legacy_switches"
        if rule is None:
            raise GeneratorError("{0}: {1!r} is not a rule of the engine interface".format(where, spec["rule"]))
        keys = list(rule.get("keys") or [])
        if spec["subject"] not in keys:
            raise GeneratorError("{0}: rule {1} does not name the subject {2!r}".format(where, spec["rule"], spec["subject"]))
        keys = [path for path in keys if path != spec["subject"]]
        switches = {}
        for probe in [rule.get("probe")] + list(rule.get("more_probes") or []):
            for path, value in self._config_paths(probe or {}, where):
                if path in keys:
                    if path in switches and not _same_value(switches[path], value):
                        raise GeneratorError("{0}: rule {1}'s probes turn {2} on with two values".format(
                            where, spec["rule"], path))
                    switches[path] = value
        missing = [path for path in keys if path not in switches or path not in self.entries]
        if not keys or missing:
            raise GeneratorError("{0}: no probe of rule {1} turns on {2}, or the form has no field for it".format(
                where, spec["rule"], missing))
        self.legacy_switches = {path: switches[path] for path in keys}
        unattended = self.overlay["import_config"]["unattended_key"]
        top = {key["path"]: key for key in self.ei["config"]["top_level"]}
        if unattended not in top or top[unattended].get("check") != "bool":
            raise GeneratorError(
                "import_config.unattended_key {0!r} must be a top-level bool key of the engine interface (the one "
                "--yes sets)".format(unattended))
        self.unattended_key = unattended

    # -- visibility -------------------------------------------------------------------- #

    def resolve_rules(self):
        by_key = {}
        for record in self.fields:
            if record["key"] in by_key:
                raise GeneratorError("two fields share the key {0!r}".format(record["key"]))
            if record["key"] == PRESET_FIELD:
                raise GeneratorError("a field cannot be called 'preset' (the shell's virtual field)")
            by_key[record["key"]] = record
        for own in self.action_fields:
            if own["key"] in by_key or [field["key"] for field in self.action_fields].count(own["key"]) > 1:
                raise GeneratorError("two fields share the key {0!r} (the {1} action's own field)".format(
                    own["key"], own["action"]))
            if own["key"] == PRESET_FIELD:
                raise GeneratorError("a field cannot be called 'preset' (the shell's virtual field; here the {0} "
                                     "action's own field)".format(own["action"]))
        self.by_key = by_key
        for record in self.fields:
            rule = record["rule"]
            if rule is None:
                record["visible_when"] = None
                continue
            where = record["where"] + ".visible_when"
            shapes = ({"preset"}, {"field"}, {"control"}, {"path"}, {"path", "tick"})
            if not isinstance(rule, dict) or set(rule) - {"in"} not in shapes:
                raise GeneratorError(
                    "{0}: {1} names no controller: a visible_when is {{path, in}}, {{path, tick, in}}, "
                    "{{control, in}} or {{preset}}".format(where, json.dumps(rule)))
            if "preset" in rule:
                names = self.preset_names.get(rule["preset"])
                if not names or set(rule) != {"preset"}:
                    raise GeneratorError("{0}: 'preset' must be default or legacy".format(where))
                record["visible_when"] = {"field": PRESET_FIELD, "in": list(names)}
                continue
            if "field" in rule:
                controller = rule["field"]
            elif "control" in rule:
                controller = rule["control"]
                if controller not in self.overlay["controls"]:
                    controller = None
            else:
                controller = self._controller_of(rule)
            target = by_key.get(controller) if controller else None
            if target is None or target["type"] not in ("choice", "bool"):
                raise GeneratorError(
                    "{0}: the controller {1} is not a field of the form (a visible_when needs a "
                    "choice or a tick box)".format(where, rule.get("path") or rule.get("control") or controller))
            values = list(rule.get("in") or [])
            allowed = target["choices"] if target["type"] == "choice" else [True, False]
            if not values or any(value not in allowed or isinstance(value, bool) != (target["type"] == "bool")
                                 for value in values):
                raise GeneratorError(
                    "{0}: {1!r} is not a list of values of {2} ({3})".format(where, values, controller, allowed))
            if controller == record["key"]:
                raise GeneratorError("{0}: a field cannot control itself".format(where))
            record["visible_when"] = {"field": controller, "in": values}
        for record in self.fields:
            self.preset_scope(record["key"])        # a cycle is refused here, before anything follows it

    def _controller_of(self, rule):
        entry = self.entries.get(rule.get("path"))
        if entry is None:
            return None
        if "tick" in rule:
            for field, choice in entry.get("ticks", []):
                if choice == rule["tick"]:
                    return field
            return None
        if entry["widget"] == "reference":
            return entry["fields"]["mode"]
        return entry.get("field") if entry["widget"] in ("scalar", "auto_choice") else None

    def preset_scope(self, key, seen=()):
        """The preset names under which *key* can be visible, following the
        controller chain; None = every preset."""
        rule = self.by_key[key]["visible_when"]
        if rule is None:
            return None
        if rule["field"] == PRESET_FIELD:
            return set(rule["in"])
        if rule["field"] in seen:
            raise GeneratorError("visible_when forms a cycle at {0}".format(key))
        return self.preset_scope(rule["field"], seen + (key,))

    # -- presets and defaults ------------------------------------------------------------ #

    def _config_paths(self, config, name):
        block_names = set(self.blocks) - {"top_level"}
        for section, body in config.items():
            if section in block_names:
                if not isinstance(body, dict):
                    raise GeneratorError("preset {0}: section {1} of its example config is not an object".format(name, section))
                for key, value in body.items():
                    yield "{0}.{1}".format(section, key), value
            else:
                yield section, body

    def build_presets(self):
        order = {record["key"]: position for position, record in enumerate(self.fields)}
        presets = {}
        self.preset_sets = []          # (preset, path, value, the fields that express it)
        for name, spec in self.preset_specs.items():
            where = "presets.{0}".format(name)
            config = self.configs.get(spec.get("config"))
            if config is None:
                raise GeneratorError("{0}: example config {1!r} was not read".format(where, spec.get("config")))
            values = {}
            wanted = list(self._config_paths(config, name))
            for path, value in spec.get("set", {}).items():
                if value == "all" and self.by_path[path]["check"] == "mode_list":
                    value = list(self.by_path[path]["choices"])
                wanted.append((path, value))
            for path, value in wanted:
                entry = self.entries.get(path)
                if entry is None:
                    raise GeneratorError(
                        "{0}: its example config sets {1}, which the form does not write".format(where, path))
                try:
                    expressed = self.adapter.to_form(entry, value)
                    values.update(expressed)
                    self.preset_sets.append((name, path, value, [
                        key for key in expressed if key != (entry.get("ask") or {}).get("field")]))
                except ValueError as exc:
                    raise GeneratorError("{0}: {1} = {2!r} cannot be set in the form ({3})".format(
                        where, path, value, exc)) from None
            unknown = set(values) - set(order)
            if unknown:
                raise GeneratorError("{0}: values for unknown field(s) {1}".format(where, sorted(unknown)))
            body = {"label": spec["label"]}
            if spec.get("warning"):
                body["warning"] = spec["warning"]
            body["values"] = {key: values[key] for key in sorted(values, key=order.get)}
            presets[name] = body
        self.presets = {"schema": 1, "default": self.overlay["presets"]["default"], "presets": presets}

    def apply_default_preset(self):
        """The default preset IS the form's defaults: choosing it changes
        nothing in a fresh form (the shell resets every other field to its
        params default when a preset is applied)."""
        default_name = self.presets["default"]
        source = self.preset_specs[default_name]["config"]
        for key, value in self.presets["presets"][default_name]["values"].items():
            record = self.by_key[key]
            if record["default"] != value or type(record["default"]) is not type(value):
                if record["path"] is not None and record["default"] is not None and record["default"] != value:
                    self.report["defaults"].append(
                        (record["path"], key, value, self.by_path[record["path"]]["default"],
                         "the {0} preset's example config ({1})".format(default_name, source)))
                elif record["path"] is not None and record["default"] is None:
                    self.report["defaults"].append(
                        (record["path"], key, value, self.by_path[record["path"]]["default"],
                         "a nullable key shown as a number: the {0} preset's example config ({1})".format(
                             default_name, source)))
                record["default"] = value
        for record in self.fields:
            if record["default"] is None and record["type"] != "number_tuple":     # null = its boxes empty
                raise GeneratorError(
                    "{0}: the field needs a number, and neither the default preset's example config "
                    "nor the engine interface (choice_with) gives one".format(record["where"]))
            if record["type"] in ("int", "float") and record["path"] in self.entries and \
                    self.entries[record["path"]].get("nullable_number") and \
                    not any(item[1] == record["key"] for item in self.report["defaults"]):
                self.report["defaults"].append(
                    (record["path"], record["key"], record["default"],
                     self.by_path[record["path"]]["default"],
                     "a nullable key shown as a number: the value the engine interface pairs with its "
                     "controlling choice (choice_with)"))
        for name, body in self.presets["presets"].items():
            for key, value in body["values"].items():
                self._check_field_value(self.by_key[key], value, "presets.{0}.values.{1}".format(name, key))
        for record in self.fields:
            self._check_field_value(record, record["default"], record["where"] + " (default)")

    def _visible(self, key, values, preset):
        """Whether the field *key* is shown for these form values under *preset*
        (the shell's transitive rule)."""
        rule = self.by_key[key]["visible_when"]
        if rule is None:
            return True
        if rule["field"] == PRESET_FIELD:
            return preset in rule["in"]
        return values.get(rule["field"]) in rule["in"] and self._visible(rule["field"], values, preset)

    @staticmethod
    def _entry_fields(entry):
        """The fields that show *entry* (its reference mode, its tick boxes,
        or its one field)."""
        if entry["widget"] == "reference":
            return [entry["fields"]["mode"]]
        if entry["widget"] == "ticks":
            return [field for field, _choice in entry["ticks"]]
        return [entry["field"]]

    def check_presets_send_their_configs(self):
        """Every key a preset's example config (or its 'set') gives must be sent
        by that preset, unchanged. A shown field must give the value back
        (adapter.from_form over the preset's whole form: the value typed, or
        the field's default when the form cannot type it - a null shown as a
        number, say); a field hidden under the preset is never written, so it
        may carry only the value its absence means anyway (the engine default,
        or what the widget writes when hidden)."""
        defaults = {record["key"]: record["default"] for record in self.fields}
        last = {(name, path): (name, path, value, fields) for name, path, value, fields in self.preset_sets}
        for name, path, value, fields in last.values():        # a 'set' overrides the example config
            values = {**defaults, **self.presets["presets"][name]["values"]}
            entry = self.entries[path]
            hidden = [key for key in fields or self._entry_fields(entry) if not self._visible(key, values, name)]
            if not hidden:
                self._check_round_trip(name, path, value, entry, values)
                continue
            if value == self.by_path[path]["default"]:
                continue                                   # omitted = the engine default: the same run
            if entry.get("if_hidden") == "empty" and value == entry.get("empty"):
                continue                                   # the widget writes exactly this when hidden
            raise GeneratorError(
                "presets.{0}: its example config sets {1} = {2!r}, but the field {3} is hidden under "
                "that preset, and a hidden field is never written: the preset could not send it".format(
                    name, path, value, ", ".join(hidden)))

    def _check_round_trip(self, name, path, value, entry, values):
        typed = {key: values.get(key) for key in self._entry_fields(entry)}
        try:
            back = self.adapter.from_form(entry, values)
        except ValueError as exc:
            raise GeneratorError(
                "presets.{0}: {1} = {2!r} is typed as {3} and the adapter refuses it ({4})".format(
                    name, path, value, json.dumps(typed), exc)) from None
        if back is self.adapter.OMIT:
            back = self.by_path[path]["default"]           # omitted = the engine default
        if not _same_value(back, value):
            raise GeneratorError(
                "presets.{0}: {1} = {2!r} does not come back from the form ({3} writes {4!r}): the "
                "preset could not send it".format(name, path, value, json.dumps(typed), back))

    def _check_field_value(self, record, value, where):
        ftype = record["type"]
        if ftype in ("record_list", "number_tuple"):
            # the adapter's own checks of rows and boxes (one copy of the shell's A10 rules)
            try:
                if ftype == "record_list":
                    self.adapter.check_rows(record["columns"], value, what=record["key"])
                else:
                    self.adapter.check_tuple(record["count"], value, what=record["key"])
                good = True
            except ValueError:
                good = False
        else:
            good = {
                "bool": isinstance(value, bool),
                "str": isinstance(value, str),
                "choice": record["choices"] is not None and value in record["choices"],
                "int": isinstance(value, int) and not isinstance(value, bool),
                "float": isinstance(value, (int, float)) and not isinstance(value, bool),
            }[ftype]
        if good and ftype in ("int", "float"):
            good = (record["min"] is None or value >= record["min"]) and \
                   (record["max"] is None or value <= record["max"])
        if not good:
            raise GeneratorError(
                "{0}: {1!r} is not a value the field {2} accepts (type {3}, min {4}, max {5})".format(
                    where, value, record["key"], ftype, record["min"], record["max"]))

    # -- layout and output ------------------------------------------------------------------ #

    def layout(self):
        groups = self.overlay["groups"]
        ordered = []

        def take(records, title):
            for position, record in enumerate(records):
                record["group"] = title
                record["collapsed"] = bool(title) and position == 0
                ordered.append(record)

        frequent = [r for r in self.fields if r["place"] == "frequent"]
        for record in frequent:
            if record["order"] is None:
                raise GeneratorError("{0}: a frequently used field needs its 'order'".format(record["where"]))
        take(sorted(frequent, key=lambda r: (r["order"], r["index"], r["sub"])), None)
        for block in self.blocks:
            members = [r for r in self.fields if r["place"] == "advanced" and r["block"] == block]
            members.sort(key=lambda r: (r["index"] if r["order"] is None else r["order"], r["index"], r["sub"]))
            name = groups["top_level"] if block == "top_level" else block.replace("_", " ")
            take(members, groups["advanced"].format(block=name))
        legacy = [r for r in self.fields if r["place"] == "legacy"]
        legacy.sort(key=lambda r: (10 ** 6 + r["index"] if r["order"] is None else r["order"], r["index"], r["sub"]))
        take(legacy, groups["legacy"])
        if len(ordered) != len(self.fields):
            raise GeneratorError("a field has no group")       # cannot happen: every place is laid out
        self.ordered = ordered

    @staticmethod
    def _public(record, marks=True):
        """The field as the shell's params schema v2 reads it; *marks* = with its
        required mark (A13), which only the run form carries."""
        row = {"key": record["key"], "label": record["label"], "type": record["type"],
               "default": record["default"]}
        if record["type"] == "record_list":
            row["columns"] = [dict(column) for column in record["columns"]]
        if record["type"] == "number_tuple":
            row["count"] = record["count"]
            row["labels"] = list(record["labels"])
            if record.get("browse"):
                row["browse"] = True
        if record["type"] == "choice":
            row["choices"] = list(record["choices"])
            if record.get("choice_labels"):
                row["choice_labels"] = list(record["choice_labels"])
        for name in ("min", "max"):
            if record.get(name) is not None:
                row[name] = record[name]
        if record.get("visible_when") is not None:
            row["visible_when"] = record["visible_when"]
        row["help"] = record["help"]
        if marks and record.get("required"):
            row["required"] = record["required"]
            if record.get("required_note"):
                row["required_note"] = record["required_note"]
        if record.get("group"):
            row["group"] = record["group"]
        if record.get("collapsed"):
            row["collapsed"] = True
        return row

    def build_table(self):
        gates = {}
        for record in self.ordered:
            rule = record["visible_when"]
            if rule is None:
                continue
            controller = rule["field"]
            default = self.presets["default"] if controller == PRESET_FIELD else self.by_key[controller]["default"]
            gates[record["key"]] = [controller, default, list(rule["in"])]
        legacy_names = set(self.preset_names["legacy"])
        legacy_paths = []
        for path, entry in self.entries.items():
            scopes = [self.preset_scope(record["key"]) for record in self.fields if record["path"] == path
                      and record["key"] != (entry.get("ask") or {}).get("field")]
            if scopes and all(scope is not None and scope <= legacy_names for scope in scopes):
                legacy_paths.append(path)
        presence = {}
        for key in self.keys:
            if not key.get("presence_sensitive"):
                continue
            path = key["path"]
            treatment = self.overlay["keys"].get(path, {}).get("presence")
            if path in self.not_fields:
                presence[path] = "never"
                continue
            gated = any(record["visible_when"] is not None for record in self.fields if record["path"] == path)
            if treatment == "always" and not gated:
                presence[path] = "always"
            elif treatment == "when_shown" and gated:
                presence[path] = "when_shown"
            else:
                raise GeneratorError(
                    "keys.{0}: the engine interface calls this key presence-sensitive; give it "
                    "\"presence\": \"always\" (written under every preset: the field can have no "
                    "visible_when) or \"when_shown\" (written only while its field is shown: it needs "
                    "a visible_when)".format(path))
        stage_rules = []
        for index, rule in enumerate(self.overlay["stage_rules"]):
            where = "stage_rules[{0}]".format(index)
            controller = self._controller_of(rule["when"])
            if controller is None:
                raise GeneratorError("{0}: 'when' does not name a field of the form".format(where))
            values = rule["when"]["in"]
            if not isinstance(values, list) or not values or not all(
                    value_fits(self.by_path[rule["when"]["path"]], value) for value in values):
                raise GeneratorError(
                    "{0}: 'in' must list values {1} can take".format(where, rule["when"]["path"]))
            built = {"field": controller, "path": rule["when"]["path"], "in": list(values),
                     "stage": self._stage(rule["stage"], where), "paths": list(rule["paths"])}
            # a controller EI scopes to the default mode by a boolean switch (applies.switch, e.g.
            # kinematics.set_probability under kinematics.legacy_mode) does nothing while the switch is on
            applies = self.by_path[rule["when"]["path"]].get("applies") or {}
            switch = self.by_path.get(applies.get("switch") or "")
            if applies.get("mode") == "default" and switch is not None and switch["check"] == "bool":
                built["unless"] = {"path": switch["path"], "in": [True]}
            stage_rules.append(built)
        never = [retired["path"] for retired in self.ei["config"].get("retired_keys", [])]
        written_by_the_launch = self.launch["progress_console"]["path"]
        never.extend(path for path in self.not_fields if path not in never and path != written_by_the_launch)
        self.table = {
            "about": "GENERATED by tools/gen_params.py from the engine interface description and "
                     "form_overlay.json - never edit by hand. What each form field writes.",
            "interface_schema": INTERFACE_SCHEMA,
            "stages": self.stages,
            "run_options": self.run_options,
            "presets": {"default": self.presets["default"],
                        "modes": {name: spec["mode"] for name, spec in self.preset_specs.items()}},
            "never_written": never,
            "legacy_paths": legacy_paths,
            "presence_sensitive": presence,
            "stage_rules": stage_rules,
            "floor": self.floor_stages(),
            "controls": self.controls,
            "gates": gates,
            "entries": [self.entries[key["path"]] for key in self.keys if key["path"] in self.entries],
            "launch": self.launch,
            "outputs": self.outputs,
            "adapter_outputs": self.adapter_outputs,
            "progress": self.progress,
            "live": self.live,
            "preflight": self.build_preflight(),
            "commands": self.commands,
            "import": {"legacy_switches": self.legacy_switches, "unattended_key": self.unattended_key},
        }

    def floor_stages(self):
        """{EI path: the stage it feeds first} for every interface key but the
        retired ones - the redo floor of session V3 (rule R1; GA1 8.1-8.2, GA2 D):
        keys.<path>.earliest_stage, else its block's stage_of_block; 'none' =
        never moves the floor, 'S-1' = read by the edge-free stereonets only.
        The stage rules (table 'stage_rules') lower it under their condition."""
        retired = {item["path"] for item in self.ei["config"].get("retired_keys", [])}
        floor = {}
        for key in self.keys:
            path = key["path"]
            if path in retired:
                continue
            block = key["block"] or "top_level"
            if block not in self.overlay["stage_of_block"]:
                raise GeneratorError(
                    "engine interface block {0!r} (key {1}) has no stage in form_overlay.json "
                    "stage_of_block".format(block, path))
            given = self.overlay["keys"].get(path, {})
            floor[path] = self._stage(given.get("earliest_stage", self.overlay["stage_of_block"][block]),
                                      "keys.{0}".format(path))
        return floor

    def _labels_of(self, path):
        """How the form names the key *path*: its field's label, the tick labels
        of a list, or the path itself when no field writes it."""
        labels = [record["label"] for record in self.fields if record["path"] == path]
        return " / ".join(labels) if labels else path

    def build_preflight(self):
        """form_table.json 'preflight' (session V3 items B and C): the EI rules
        the adapter checks before launch, with EI's own texts and the form's
        labels; the rules it cannot meet; the warnings' thresholds, the memory
        note with the HOW_TO_RUN lines of its figures, and the far-reference
        sentence of the pipeline's configs/README.md."""
        spec = self.overlay["preflight"]
        config = self.ei["config"]
        rules = {rule.get("id"): rule for rule in config["cross_field_rules"] + config["stage_rules"]}
        stage_rule_ids = {rule.get("id") for rule in config["stage_rules"]}
        refusals = {}
        if not isinstance(spec["refusals"], list):
            raise GeneratorError("preflight.refusals must be a list of rule ids")
        for rule_id in spec["refusals"]:
            rule = rules.get(rule_id)
            if rule is None:
                raise GeneratorError(
                    "preflight.refusals names {0!r}, which is not a cross-field or stage rule of the engine "
                    "interface".format(rule_id))
            if rule_id in spec["unreachable"]:
                raise GeneratorError("preflight: {0} is both checked and called unreachable".format(rule_id))
            keys = list(rule.get("keys") or [])
            refusals[rule_id] = {
                "rule": rule["rule"], "message": rule.get("message"), "keys": keys,
                "stage": rule.get("stage") if rule_id in stage_rule_ids else None,
                "labels": {path: self._labels_of(path) for path in keys},
            }
        unreachable = {}
        for rule_id, reason in spec["unreachable"].items():
            if rule_id not in rules:
                raise GeneratorError(
                    "preflight.unreachable names {0!r}, which is not a rule of the engine interface".format(rule_id))
            if not isinstance(reason, str) or not reason.strip():
                raise GeneratorError("preflight.unreachable.{0}: give the reason".format(rule_id))
            unreachable[rule_id] = reason
        warnings = dict(spec["warnings"])
        for name in ("far_factor", "text_rows", "near_zero_direction", "memory_points", "gmm_points"):
            value = warnings[name]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not value > 0:
                raise GeneratorError("preflight.warnings.{0} must be a positive number".format(name))
        if warnings["memory_after"] not in self.stages:
            raise GeneratorError("preflight.warnings.memory_after must be a stage of the engine")
        if "{points}" not in str(warnings["memory_text"]):
            raise GeneratorError("preflight.warnings.memory_text needs the {points} slot")
        doc = self.configs.get(warnings["memory_doc"])
        if not isinstance(doc, str):
            raise GeneratorError("preflight.warnings.memory_doc {0!r} was not read".format(warnings["memory_doc"]))
        lines = []
        for figure in warnings["memory_figures"]:
            found = [number for number, line in enumerate(doc.splitlines(), 1) if figure in line]
            if not found or figure not in warnings["memory_text"]:
                raise GeneratorError(
                    "preflight.warnings: the memory figure {0!r} is not in both {1} and memory_text".format(
                        figure, warnings["memory_doc"]))
            lines.append(found[0])
        warnings["memory_source"] = "{0}:{1}-{2}".format(warnings["memory_doc"], min(lines), max(lines)) \
            if min(lines) != max(lines) else "{0}:{1}".format(warnings["memory_doc"], lines[0])
        readme = self.configs.get(warnings["far_doc"])
        if not isinstance(readme, str):
            raise GeneratorError("preflight.warnings.far_doc {0!r} was not read".format(warnings["far_doc"]))
        wanted = warnings["far_sentence_with"]
        sentence, where = None, None
        for number, line in enumerate(readme.splitlines(), 1):
            for part in re.split(r"(?<=\.)\s+", line.replace("`", "")):
                if wanted in part:
                    sentence, where = part.strip(" |"), number
                    break
            if sentence:
                break
        if not sentence:
            raise GeneratorError(
                "preflight.warnings: {0} has no sentence with {1!r}".format(warnings["far_doc"], wanted))
        warnings["far_sentence"] = sentence
        warnings["far_source"] = "{0}:{1}".format(warnings["far_doc"], where)
        presets = {name: spec_["warning"] for name, spec_ in self.preset_specs.items() if spec_.get("warning")}
        limit = spec["path_limit"]
        if any(isinstance(limit[name], bool) or not isinstance(limit[name], int) or limit[name] <= 0
               for name in ("limit", "error_at")) or limit["error_at"] > limit["limit"] \
                or not self.has_text(limit["reason"]):
            raise GeneratorError("preflight.path_limit: limit and error_at are whole numbers, error_at at most the "
                                 "limit, with the reason")
        return {"refusals": refusals, "unreachable": unreachable, "warnings": warnings,
                "path_limit": {"limit": limit["limit"], "error_at": limit["error_at"], "files": self._output_files()},
                "preset_warnings": presets, "preset_labels": {
                    name: spec_["label"] for name, spec_ in self.preset_specs.items()}}

    def _output_files(self):
        """[[path, requires]] of every output file of EI (outputs.folders[*].files[*]) for the path-length check
        of the pre-flight (session V9 item 5c): <name> expanded over the entry's names, <n> (a sector index, data)
        as "0"; <method> and <mode> are left for the adapter, which expands them over the run's own methods and
        grid modes and evaluates 'requires' on the config it sends (EI outputs.rules[3], [4]) - but for the keys
        of path_limit.ignore_requires, which change a file's name, not whether it is written."""
        ignored = self.overlay["preflight"]["path_limit"].get("ignore_requires") or {}
        if not isinstance(ignored, dict):
            raise GeneratorError("preflight.path_limit.ignore_requires must be an object {EI path: reason}")
        for path, reason in ignored.items():
            self._know(path, "preflight.path_limit.ignore_requires")
            if not self.has_text(reason):
                raise GeneratorError("preflight.path_limit.ignore_requires.{0}: give the reason".format(path))
        files = []
        for folder in self.ei["outputs"]["folders"]:
            for item in folder["files"]:
                requires = {name: value for name, value in ((item.get("when") or {}).get("requires") or {}).items()
                            if name not in ignored}
                for name in item.get("names") or [None]:
                    path = item["path"] if name is None else item["path"].replace("<name>", name)
                    path = path.replace("<n>", "0")
                    left = set(re.findall(r"<[^<>]+>", path)) - {"<method>", "<mode>"}
                    if left:
                        raise GeneratorError(
                            "the engine interface's output {0} holds the placeholder(s) {1}, which the path check "
                            "does not expand".format(item["path"], sorted(left)))
                    if [path, requires] not in files:
                        files.append([path, requires])
        return files

    def check_presets_with_the_writers(self):
        """The last word on the presets: each one built by the adapter's own
        writers over its whole form (adapter.with_table: a copy of the adapter
        that reads the table just built), with a placeholder reference point
        where the preset leaves that operator's field empty. That run (the
        run action, every other field at its default, not unattended) may not
        be refused before launch, and every key the preset's example config or
        'set' gives is sent with that value - or left out where leaving it out
        is the engine default (never for a presence-sensitive key, whose
        absence is not its default, unless the value is a null that counts as
        absent). orientation.reference is not compared while the placeholder
        stands in: what it writes then is the operator's point, not the
        preset's. 'Run unattended' and the reference stay the operator's choices,
        with their own refusals. This also covers what the earlier checks
        cannot see: a hidden field that is written all the same, a control's
        or a reference mode's writes, the gates of the 'ask' box and of a
        reproduction-only mode."""
        writer = self.adapter.with_table(self.table)
        self.preset_configs = {}
        defaults = {record["key"]: record["default"] for record in self.fields}
        given = {}
        for name, path, value, _fields in self.preset_sets:
            given.setdefault(name, {})[path] = value       # a 'set' overrides the example config
        reference = next((entry for entry in self.entries.values() if entry["widget"] == "reference"), None)
        for name, body in self.presets["presets"].items():
            params = {**defaults, **body["values"], PRESET_FIELD: name}
            operators = set()
            if reference is not None:
                mode, xyz = reference["fields"]["mode"], reference["fields"]["xyz"]
                if reference["modes"].get(params.get(mode), {}).get("kind") == "vector" and \
                        self.adapter.tuple_empty(params.get(xyz)):
                    params[xyz] = [0.0, 0.0, 1.0]          # the operator's own field: any valid point
                    operators.add(reference["path"])       # ... so what it writes is not the preset's
            try:
                config = writer.build_config_overrides(params, stage03_reused=False)
            except (ValueError, AssertionError) as exc:
                raise GeneratorError(
                    "presets.{0}: the adapter refuses every run of this preset before launch ({1})".format(
                        name, exc)) from None
            self.preset_configs[name] = config
            for path, value in given.get(name, {}).items():
                if path in operators:
                    continue
                section, _dot, key = path.rpartition(".")
                node = config.get(section, {}) if section else config
                if key in node:
                    if _same_value(node[key], value):
                        continue
                    sent = "sends {0!r}".format(node[key])
                else:
                    info = self.by_path[path]
                    if _same_value(value, info["default"]) and (value is None or not info.get("presence_sensitive")):
                        continue                           # omitted = the engine default: the same run
                    sent = "leaves the key out"
                raise GeneratorError("presets.{0}: its example config sets {1} = {2!r}, but the preset {3}".format(
                    name, path, value, sent))

    # -- the prompts file (session V12) ------------------------------------------------------- #

    def build_prompts(self):
        """prompts_run.json and form_table.json 'prompts': one entry per EI
        prompt (a shared anchor, one entry with 'also'), in EI order; id and
        anchor from EI, the class and the texts from the overlay; every answer
        linked to the EI answers it sends and every EI answer offered by a
        button or left (with its reason); free_text derived from EI's
        bad_answers; an auto entry only where Enter is the form's answer under
        every preset that can ask it; the evidence plan from EI's
        decision_points[*].evidence_before."""
        spec = self.overlay["prompts"]
        ei_prompts = self.ei.get("prompts")
        if not isinstance(ei_prompts, list) or not ei_prompts:
            raise GeneratorError("the engine interface lists no prompts")
        by_id = {}
        for prompt in ei_prompts:
            if not isinstance(prompt, dict) or not self.has_text(prompt.get("id")):
                raise GeneratorError("the engine interface lists a prompt without an id")
            by_id[prompt["id"]] = prompt
        if spec["actions"] != list(RUN_ACTIONS):
            raise GeneratorError("prompts.actions must be the actions that start the engine: {0}".format(
                list(RUN_ACTIONS)))
        entries = spec["entries"]
        if not isinstance(entries, dict) or not entries:
            raise GeneratorError("prompts.entries must be an object {EI prompt id: entry}")
        covered = {}
        for pid, entry in entries.items():
            where = "prompts.entries.{0}".format(pid)
            if pid not in by_id:
                raise GeneratorError("{0}: {1!r} is not a prompt of the engine interface".format(where, pid))
            if not isinstance(entry, dict):
                raise GeneratorError("form_overlay.json: {0} must be an object".format(where))
            covered.setdefault(pid, pid)
            also = entry.get("also", [])
            if not isinstance(also, list):
                raise GeneratorError("{0}.also must be a list of EI prompt ids".format(where))
            for other in also:
                if other not in by_id or other in entries or other in covered:
                    raise GeneratorError(
                        "{0}.also: {1!r} is not an EI prompt that no other entry covers".format(where, other))
                if by_id[other].get("anchor") != by_id[pid].get("anchor") \
                        or by_id[other].get("template") != by_id[pid].get("template") \
                        or [a.get("answer") for a in by_id[other].get("answers", [])] != \
                        [a.get("answer") for a in by_id[pid].get("answers", [])]:
                    raise GeneratorError(
                        "{0}.also: {1} does not share the anchor, the template and the answers of {2}".format(
                            where, other, pid))
                covered[other] = pid
        missing = [prompt["id"] for prompt in ei_prompts if prompt["id"] not in covered]
        if missing:
            raise GeneratorError("prompts.entries: the engine interface prompt(s) {0} have no entry".format(
                ", ".join(missing)))
        evidence = self._evidence_plan(spec["evidence"], entries)
        options = []
        built = []
        self.prompt_rows = []
        self.auto_facts = {}
        for prompt in ei_prompts:
            pid = prompt["id"]
            if covered[pid] != pid:
                continue
            item = self._prompt_entry(pid, entries[pid], prompt, evidence)
            built.append(item)
            option = entries[pid].get("auto_if")
            if option is not None and option not in options:
                options.append(option)
        for prompt in ei_prompts:
            item = next(entry for entry in built if entry["id"] == covered[prompt["id"]])
            self.prompt_rows.append((prompt["id"], item))
            if item["id"] != prompt["id"]:            # an 'also' prompt: Enter must be the form's answer too
                self._check_auto(prompt["id"], prompt, "prompts.entries.{0}.also".format(item["id"]))
        self.prompts = {"schema": PROMPTS_SCHEMA, "prompts": built}
        self.table["prompts"] = {"file": PROMPTS_FILE, "actions": list(RUN_ACTIONS), "options": sorted(options),
                                 "evidence": evidence}

    def _prompt_entry(self, pid, entry, prompt, evidence):
        where = "prompts.entries.{0}".format(pid)
        unknown = set(entry) - PROMPT_ENTRY_ATTRS
        if unknown:
            raise GeneratorError(
                "{0} has unknown attribute(s) {1} (id, anchor, mode, answer and free_text are derived, never "
                "typed)".format(where, sorted(unknown)))
        cls = entry["class"]
        if cls not in PROMPT_CLASSES:
            raise GeneratorError("{0}.class must be one of {1}".format(where, list(PROMPT_CLASSES)))
        for name in ("title", "help"):
            if not self.has_text(entry[name]) or "\n" in entry[name]:
                raise GeneratorError("{0}.{1} must be one line of text".format(where, name))
        anchor = prompt.get("anchor")
        if not isinstance(anchor, str) or not anchor.strip():
            raise GeneratorError("the engine interface's prompt {0!r} has no anchor".format(pid))
        item = {"id": pid, "anchor": anchor, "mode": cls}
        if cls == "auto":
            panel = sorted(set(entry) & (PROMPT_ENTRY_ATTRS - {"class", "title", "help", "also"}))
            if panel:
                raise GeneratorError("{0}: an auto entry is answered with Enter - {1} applies to check and "
                                     "decision entries only".format(where, panel))
            self._check_auto(pid, prompt, where)
            item["answer"] = ""
            item.update(title=entry["title"], help=entry["help"])
            return item
        if entry.get("also"):
            raise GeneratorError("{0}.also: only an auto entry may carry other prompts".format(where))
        answers, used = self._prompt_answers(pid, entry, prompt, where)
        free_text = prompt.get("bad_answers") not in NO_FREE_TEXT
        left = entry.get("left", {})
        if not isinstance(left, dict):
            raise GeneratorError("{0}.left must be an object {{EI answer: why no button offers it}}".format(where))
        ei_answers = [answer.get("answer") for answer in prompt.get("answers", [])]
        for text, reason in left.items():
            if text not in ei_answers:
                raise GeneratorError("{0}.left: {1!r} is not an answer of {2} in the engine interface".format(
                    where, text, pid))
            if text in used:
                raise GeneratorError("{0}.left: {1!r} is already sent by '{2}'".format(where, text, used[text]))
            if not self.has_text(reason):
                raise GeneratorError("{0}.left.{1}: give the reason".format(where, text))
        if left and not free_text:
            raise GeneratorError(
                "{0}.left: {1} has no 'Other answer...' line (the engine interface marks its bad answers {2}), so "
                "an answer left to it could never be sent".format(where, pid, prompt.get("bad_answers")))
        unoffered = [text for text in ei_answers if text not in used and text not in left]
        if unoffered:
            raise GeneratorError(
                "{0}: the engine interface answer(s) {1} of {2} are sent by no button and not in 'left'".format(
                    where, unoffered, pid))
        option = entry.get("auto_if")
        if option is not None:
            proposal = next((answer for answer in answers if answer.get("proposal")), None)
            if cls != "check" or option not in self.plug_options or proposal is None:
                raise GeneratorError(
                    "{0}.auto_if: only a check entry with a proposal may be answered by itself, and only through a "
                    "tick box of the plug (run_options without 'cli'): {1!r}".format(where, option))
            item["auto_if"] = {"param": option, "answer": proposal["template"]}
        item.update(title=entry["title"], help=entry["help"])
        if ("header" in entry) != ("header_regex" in entry):
            raise GeneratorError("{0}: header and header_regex go together".format(where))
        if "header" in entry:
            self._check_header(entry["header"], entry["header_regex"], prompt, where)
            item.update(header=entry["header"], header_regex=entry["header_regex"])
        if "layout" in entry:
            if entry["layout"] not in ("check", "decision"):
                raise GeneratorError("{0}.layout must be check or decision".format(where))
            item["layout"] = entry["layout"]
        item["answers"] = answers
        point = entry.get("evidence")
        if point is not None:
            if point not in evidence["points"] or evidence["prompts"].get(pid) != point:
                raise GeneratorError("{0}.evidence: {1!r} is not a decision point of the engine interface that "
                                     "lists {2}".format(where, point, pid))
            item["evidence_command"] = evidence["command"]
        fill = entry.get("row_fill")
        if fill is not None:
            plan = evidence["points"].get(point) if point else None
            target = next((answer for answer in answers if answer["label"] == (fill or {}).get("answer")), None)
            mapping = (fill or {}).get("map") if isinstance(fill, dict) else None
            if plan is None or not any("k_table" in tab for tab in plan["tabs"]) or target is None \
                    or not isinstance(mapping, dict) or not mapping \
                    or any(column not in K_TABLE_COLUMNS for column in mapping) \
                    or any(key not in [field["key"] for field in target.get("fields", [])] for key in mapping.values()):
                raise GeneratorError(
                    "{0}.row_fill: needs an evidence point with a K table, an answer label of this entry and a map "
                    "{{K table column ({1}): a field key of that answer}}".format(where, ", ".join(K_TABLE_COLUMNS)))
            item["row_fill"] = [{"file": K_TABLE_FILE, "answer": target["label"], "map": dict(mapping)}]
        if not free_text:
            item["free_text"] = False
        return item

    def _check_auto(self, pid, prompt, where):
        """An auto entry: Enter is the form's answer under every preset that can
        ask the question - EI 'enter' is usable, a key Enter needs in the config
        file is written by the adapter under every preset, and each such preset
        either writes a value that suppresses the question or writes a
        pre-answer key Enter uses (brief V12 item 2a)."""
        enter = str(prompt.get("enter", ""))
        if not enter.strip() or enter.startswith(UNUSABLE_ENTER):
            raise GeneratorError(
                "{0}: an auto entry is answered with Enter, but the engine interface says of {1}'s Enter: "
                "{2!r}".format(where, pid, enter))
        given = re.findall(r"when the config file gives ([a-z_]+\.[a-z_]+)", enter)
        keys = [key for key in prompt.get("pre_answer_keys", []) if isinstance(key, str)]
        facts = {}
        for name, config in self.preset_configs.items():
            mode = self.preset_specs[name]["mode"]
            if prompt.get("mode") not in ("both", mode):
                facts[name] = "not asked ({0} mode only)".format(prompt.get("mode"))
                continue
            for key in given:
                if not _config_has(config, key):
                    raise GeneratorError(
                        "{0}: Enter at {1} takes {2} only when the config file gives it, and the preset {3} does "
                        "not write it".format(where, pid, key, name))
            suppressed = [item for item in prompt.get("suppress", [])
                          if _config_has(config, item["path"])
                          and _same_value(_config_get(config, item["path"]), item["value"])]
            if suppressed:
                facts[name] = "not asked: {0} = {1}".format(
                    suppressed[0]["path"], json.dumps(suppressed[0]["value"]))
                continue
            written = [key for key in keys if _config_has(config, key)]
            if not written:
                raise GeneratorError(
                    "{0}: under the preset {1} nothing suppresses {2} and none of its pre-answer keys {3} is "
                    "written, so Enter would not be the form's answer".format(where, name, pid, keys))
            facts[name] = "Enter ({0} written): {1}".format(", ".join(written), enter)
        self.auto_facts[pid] = facts

    def _prompt_answers(self, pid, entry, prompt, where):
        answers = entry.get("answers")
        if not isinstance(answers, list) or not answers:
            raise GeneratorError("{0}: a {1} entry needs answers".format(where, entry["class"]))
        ei_answers = [answer.get("answer") for answer in prompt.get("answers", [])]
        enter = str(prompt.get("enter", ""))
        used, labels, built = {}, set(), []
        for index, answer in enumerate(answers):
            here = "{0}.answers[{1}]".format(where, index)
            if not isinstance(answer, dict):
                raise GeneratorError("form_overlay.json: {0} must be an object".format(here))
            unknown = set(answer) - ANSWER_ATTRS
            if unknown:
                raise GeneratorError("{0} has unknown attribute(s) {1}".format(here, sorted(unknown)))
            for attr in REQUIRED["prompts.entries.*.answers[*]"]:
                if attr not in answer:
                    raise GeneratorError("form_overlay.json: {0} needs {1!r}".format(here, attr))
            label = self._panel_label(answer["label"], here)
            if label in labels:
                raise GeneratorError("{0}: label {1!r} twice".format(here, label))
            labels.add(label)
            links = answer["ei"] if isinstance(answer["ei"], list) else [answer["ei"]]
            if not links or not all(isinstance(link, str) for link in links):
                raise GeneratorError("{0}.ei: an EI answer (text) or a list of them".format(here))
            for link in links:
                if link == "" and "" not in ei_answers:
                    if enter.startswith(("unusable", "unguarded")) or not enter.strip():
                        raise GeneratorError("{0}.ei: Enter is no answer of {1} ({2!r})".format(here, pid, enter))
                elif link != "" and link not in ei_answers:
                    raise GeneratorError("{0}.ei: {1!r} is not an answer of {2} in the engine interface".format(
                        here, link, pid))
                if link in used:
                    raise GeneratorError("{0}.ei: {1!r} is already sent by '{2}'".format(here, link, used[link]))
                used[link] = label
            item = {"label": label}
            if "template" not in answer:
                if len(links) != 1 or "fields" in answer:
                    raise GeneratorError("{0}: give a template (with fields) for a pattern or several EI "
                                         "answers".format(here))
                item["template"] = self._literal_answer(links[0], here)
            else:
                item["template"], item["fields"] = self._pattern_answer(answer, links, here)
            if not isinstance(answer["terminal"], bool):
                raise GeneratorError("{0}.terminal must be true or false".format(here))
            item["terminal"] = answer["terminal"]
            if "proposal" in answer:
                if answer["proposal"] is not True or any(other.get("proposal") for other in built):
                    raise GeneratorError("{0}.proposal: true on at most one answer".format(here))
                item["proposal"] = True
            stops = [self._ends_run(prompt, link) for link in links]
            role = answer.get("role")
            if role is not None and role != STOP_ROLE:
                raise GeneratorError("{0}.role must be {1!r}".format(here, STOP_ROLE))
            if any(stops) and not all(stops):
                raise GeneratorError("{0}.ei: {1!r} mixes EI answers that end the run with others".format(here, links))
            if all(stops) and role != STOP_ROLE:
                raise GeneratorError(
                    "{0}: the engine interface says {1} ends the run ({2!r}) - give the answer \"role\": \"{3}\"".format(
                        here, links, self._effect(prompt, links[0]), STOP_ROLE))
            if role == STOP_ROLE and not all(stops):
                raise GeneratorError(
                    "{0}.role: the engine interface does not say {1} ends the run ({2!r})".format(
                        here, links, self._effect(prompt, links[0])))
            if "enabled_when" in answer:
                text = answer["enabled_when"]
                if not self.has_text(text) or "\n" in text or not (
                        text in str(prompt.get("template", "")) or text in str(prompt.get("condition", ""))):
                    raise GeneratorError(
                        "{0}.enabled_when {1!r} is not text of {2}'s question line (EI template or the expansions "
                        "its condition quotes)".format(here, text, pid))
                item["enabled_when"] = text
            if role == STOP_ROLE:
                item["role"] = STOP_ROLE
            built.append(item)
        return built, used

    @staticmethod
    def _effect(prompt, link):
        """What an EI answer does: its effect, or - Enter that is no EI answer
        of its own - the prompt's enter."""
        answer = next((item for item in prompt.get("answers", []) if item.get("answer") == link), None)
        if answer is not None:
            return str(answer.get("effect", ""))
        return str(prompt.get("enter", "")) if link == "" else ""

    def _ends_run(self, prompt, link):
        """The EI answer *link* ends the run: its effect starts 'stop(s): SystemExit'."""
        return STOP_EFFECT.match(self._effect(prompt, link)) is not None

    def _panel_label(self, label, where):
        if not isinstance(label, str) or not label.strip() or "\n" in label or label != label.strip():
            raise GeneratorError("{0}: a label is one line of text".format(where))
        if len(label) > MAX_LABEL:
            raise GeneratorError("{0}: label {1!r} has {2} characters; the limit is {3}".format(
                where, label, len(label), MAX_LABEL))
        return label

    @staticmethod
    def _literal_answer(text, where):
        """The template of a button that sends one literal EI answer: "" (Enter),
        a plain token, or the first of 'a / b' alternatives - never a pattern."""
        choices = [part.strip() for part in text.split(" / ")] if text else [""]
        if not all(part == "" or re.fullmatch(r"[A-Za-z0-9-]+", part) for part in choices) or \
                (len(choices) > 1 and "" in choices):
            raise GeneratorError(
                "{0}: the engine interface answer {1!r} is a pattern - give a template with fields".format(
                    where, text))
        return choices[0]

    def _pattern_answer(self, answer, links, where):
        template = answer["template"]
        if not isinstance(template, str) or "\n" in template or not template:
            raise GeneratorError("{0}.template must be one line of text".format(where))
        keys = re.findall(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", template)
        chunks = [part for part in re.split(r"\{[A-Za-z_][A-Za-z0-9_]*\}", template)]
        if any("{" in part or "}" in part for part in chunks) or len(set(keys)) != len(keys) or not keys:
            raise GeneratorError("{0}.template {1!r}: plain {{field}} placeholders, each once".format(
                where, template))
        for link in links:
            if link.startswith("<") and link.endswith(">"):
                if template != "{" + keys[0] + "}" or len(keys) != 1:
                    raise GeneratorError("{0}.template {1!r}: the engine interface answer {2!r} is one typed "
                                         "value - the template is one placeholder".format(where, template, link))
            elif not all(part in link for part in chunks if part):
                raise GeneratorError("{0}.template {1!r} does not have the shape of the engine interface answer "
                                     "{2!r}".format(where, template, link))
        fields = answer.get("fields")
        if not isinstance(fields, list) or not fields:
            raise GeneratorError("{0}.fields: a template with placeholders needs its fields".format(where))
        built = [self._panel_field(field, "{0}.fields[{1}]".format(where, index))
                 for index, field in enumerate(fields)]
        if sorted(field["key"] for field in built) != sorted(keys):
            raise GeneratorError("{0}: every placeholder of the template is one field and every field is "
                                 "used".format(where))
        return template, built

    def _panel_field(self, field, where):
        if not isinstance(field, dict):
            raise GeneratorError("form_overlay.json: {0} must be an object".format(where))
        unknown = set(field) - PANEL_FIELD_ATTRS
        if unknown:
            raise GeneratorError("{0} has unknown attribute(s) {1}".format(where, sorted(unknown)))
        for attr in ("key", "label", "type"):
            if attr not in field:
                raise GeneratorError("form_overlay.json: {0} needs {1!r}".format(where, attr))
        if not isinstance(field["key"], str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", field["key"]):
            raise GeneratorError("{0}.key must be a name".format(where))
        item = {"key": field["key"], "label": self._panel_label(field["label"], where), "type": field["type"]}
        kind = field["type"]
        if kind not in ("int", "float", "choice", "text", "int_list"):
            raise GeneratorError("{0}.type must be int, float, choice, text or int_list".format(where))
        if kind == "choice":
            path = field.get("choices_from")
            self._know(path, where + ".choices_from")
            choices = self.by_path[path].get("choices")
            if not isinstance(choices, list) or not choices:
                raise GeneratorError("{0}.choices_from: {1} has no choices in the engine interface".format(
                    where, path))
            item["choices"] = list(choices)
        elif "choices_from" in field:
            raise GeneratorError("{0}.choices_from belongs to a choice field".format(where))
        for name in ("min", "min_exclusive", "max", "max_exclusive", "min_items", "separator"):
            if name in field:
                item[name] = field[name]
        return item

    @staticmethod
    def _sample_line(template):
        """The last line of an EI prompt template with sample values: a formatted
        placeholder ({x:.1f}, {x:g}) as 12.5 in its format, a bare one as 7."""
        def sample(found):
            spec = found.group(2)
            return format(12.5, spec) if spec else "7"
        return re.sub(r"\{(\w+)(?::([^{}]*))?\}", sample, str(template).split("\n")[-1])

    def _check_header(self, header, pattern, prompt, where):
        try:
            compiled = re.compile(pattern)
        except (re.error, TypeError) as exc:
            raise GeneratorError("{0}.header_regex does not compile: {1}".format(where, exc)) from None
        names = re.findall(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", header) if isinstance(header, str) else None
        if not self.has_text(header) or "\n" in header or not names \
                or any(name not in compiled.groupindex for name in names):
            raise GeneratorError("{0}.header: one line whose every {{name}} is a named group of "
                                 "header_regex".format(where))
        line = self._sample_line(prompt.get("template", ""))
        if compiled.search(line) is None:
            raise GeneratorError("{0}.header_regex does not match {1}'s question line {2!r}".format(
                where, prompt["id"], line))

    def _evidence_plan(self, spec, entries):
        """form_table.json prompts.evidence: the evidence command and, per EI
        decision point, its tabs - every file one of the point's EI
        evidence_before paths - and its K table, notes and adopted-method
        source, read by adapter.py's evidence command."""
        where = "prompts.evidence"
        command = spec["command"]
        tokens = command.split() if isinstance(command, str) else []
        word = getattr(self.adapter, "EVIDENCE_COMMAND", None)
        if len(tokens) < 3 or tokens[:2] != ["{python}", "adapter.py"] or (word and tokens[2] != word) \
                or "{prompt_id}" not in tokens or "{evidence_dir}" not in command or "{input:" in command:
            raise GeneratorError(
                "{0}.command: '{{python}} adapter.py <evidence word> ...' with {{prompt_id}} and {{evidence_dir}} "
                "and no {{input:...}} (the file serves both run actions)".format(where))
        self._know(spec["method_choices"], where + ".method_choices")
        methods = self.by_path[spec["method_choices"]].get("choices")
        if not isinstance(methods, list) or not methods:
            raise GeneratorError("{0}.method_choices: no choices in the engine interface".format(where))
        points_ei = {point.get("id"): point for point in self.ei.get("decision_points", [])}
        prompts = {}
        for pid, entry in entries.items():
            point = entry.get("evidence") if isinstance(entry, dict) else None
            if point is None:
                continue
            listed = points_ei.get(point, {}).get("prompts", [])
            if pid not in listed:
                raise GeneratorError("prompts.entries.{0}.evidence: {1!r} is not a decision point of the engine "
                                     "interface that lists {0}".format(pid, point))
            prompts[pid] = point
        points = {}
        if not isinstance(spec["points"], dict):
            raise GeneratorError("{0}.points must be an object {{EI decision point: plan}}".format(where))
        for name, plan in spec["points"].items():
            here = "{0}.points.{1}".format(where, name)
            point = points_ei.get(name)
            if point is None:
                raise GeneratorError("{0}: {1!r} is not a decision point of the engine interface".format(here, name))
            if not isinstance(plan, dict) or set(plan) - {"tabs", "notes", "adopted"}:
                raise GeneratorError("{0}: tabs, notes and adopted only".format(here))
            paths = [item.get("path") for item in point.get("evidence_before", [])]
            adopted = self._adopted_source(plan.get("adopted"), here) if "adopted" in plan else None
            tabs = []
            if not isinstance(plan["tabs"], list) or not plan["tabs"]:
                raise GeneratorError("{0}.tabs must be a list of tabs".format(here))
            for index, tab in enumerate(plan["tabs"]):
                tabs.append(self._evidence_tab(tab, paths, adopted, "{0}.tabs[{1}]".format(here, index)))
            notes = [self._evidence_note(note, paths, adopted, "{0}.notes[{1}]".format(here, index))
                     for index, note in enumerate(plan.get("notes", []))]
            stage = point.get("stage")
            if stage not in self.stages:
                raise GeneratorError("{0}: the engine interface gives the point no stage".format(here))
            body = {"stage": stage, "tabs": tabs, "notes": notes}
            if adopted is not None:
                body["adopted"] = adopted
            points[name] = body
        unused = sorted(set(prompts.values()) - set(points))
        if unused:
            raise GeneratorError("{0}.points: no plan for {1}".format(where, unused))
        return {"command": command, "k_table_file": K_TABLE_FILE, "k_table_columns": list(K_TABLE_COLUMNS),
                "methods": list(methods), "prompts": prompts, "points": points}

    def _adopted_source(self, spec, where):
        """Where the method feeding the later stages is recorded: a file and its
        key path, checked against the EI decision point that records it."""
        here = where + ".adopted"
        if not isinstance(spec, dict) or set(spec) != {"file", "path", "recorded_in", "reason"} \
                or not isinstance(spec["path"], list) or len(spec["path"]) < 2 \
                or not all(self.has_text(key) for key in spec["path"]) or not self.has_text(spec["reason"]):
            raise GeneratorError("{0}: file, path (keys), recorded_in (an EI decision point) and reason".format(here))
        recorded = " ".join(str(text) for text in next(
            (point.get("recorded", []) for point in self.ei.get("decision_points", [])
             if point.get("id") == spec["recorded_in"]), []))
        if spec["file"] not in recorded or not all(key in recorded for key in spec["path"][1:-1]):
            raise GeneratorError(
                "{0}: the engine interface's decision point {1!r} does not record {2} {3}".format(
                    here, spec["recorded_in"], spec["file"], ".".join(spec["path"][:-1])))
        return {"file": spec["file"], "path": list(spec["path"])}

    def _evidence_tab(self, tab, paths, adopted, where):
        if not isinstance(tab, dict) or not self.has_text(tab.get("label")) or "\n" in tab["label"]:
            raise GeneratorError("{0}: a tab has a one-line label".format(where))
        label = tab["label"]
        if "k_table" in tab:
            if set(tab) != {"label", "k_table"}:
                raise GeneratorError("{0}: a K table tab has a label and k_table only".format(where))
            return {"label": label, "k_table": self._k_table(tab["k_table"], paths, where + ".k_table")}
        if set(tab) - {"label", "files", "method"} or not isinstance(tab.get("files"), list) or not tab["files"]:
            raise GeneratorError("{0}: label, files and (for the role stereonet) method".format(where))
        for path in tab["files"]:
            if path not in paths:
                raise GeneratorError("{0}: {1!r} is not in the decision point's evidence_before".format(where, path))
        per_method = any("<method>" in path for path in tab["files"])
        if per_method != ("{method}" in label):
            raise GeneratorError("{0}: a tab of <method> files carries {{method}} in its label (and only "
                                 "such a tab)".format(where))
        body = {"label": label, "files": list(tab["files"])}
        if "method" in tab:
            if tab["method"] != "adopted" or adopted is None or not per_method:
                raise GeneratorError("{0}.method: 'adopted' on a <method> tab of a point with its adopted "
                                     "source".format(where))
            body["method"] = "adopted"
        return body

    def _k_table(self, spec, paths, where):
        if not isinstance(spec, dict) or set(spec) != {"per_k", "per_k_columns", "criteria", "criteria_columns",
                                                       "selected", "selected_key", "selected_reason"}:
            raise GeneratorError("{0}: per_k, per_k_columns, criteria, criteria_columns, selected, selected_key and "
                                 "selected_reason".format(where))
        wanted = {"per_k_columns": ("K", "valid", "stable"), "criteria_columns": ("criterion", "K", "suggested_K")}
        for name in ("per_k", "criteria", "selected"):
            if spec[name] not in paths:
                raise GeneratorError("{0}.{1}: {2!r} is not in the decision point's evidence_before".format(
                    where, name, spec[name]))
        files = {item["path"]: item for folder in self.ei["outputs"]["folders"] for item in folder["files"]}
        for name, source in (("per_k_columns", "per_k"), ("criteria_columns", "criteria")):
            columns = spec[name]
            if not isinstance(columns, dict) or set(columns) != set(wanted[name]):
                raise GeneratorError("{0}.{1} maps {2} to the file's columns".format(where, name, list(wanted[name])))
            item = files.get(spec[source], {})
            variants = [variant.get("columns") or [] for variant in (item.get("column_variants") or [])] \
                or [item.get("columns") or []]
            for column in columns.values():
                if not all(column in variant for variant in variants):
                    raise GeneratorError("{0}.{1}: {2!r} is not a column of {3} in the engine interface".format(
                        where, name, column, spec[source]))
        if not self.has_text(spec["selected_key"]) or not self.has_text(spec["selected_reason"]):
            raise GeneratorError("{0}: selected_key with its reason".format(where))
        return {"per_k": spec["per_k"], "per_k_columns": dict(spec["per_k_columns"]), "criteria": spec["criteria"],
                "criteria_columns": dict(spec["criteria_columns"]), "selected": spec["selected"],
                "selected_key": spec["selected_key"]}

    def _evidence_note(self, note, paths, adopted, where):
        if not isinstance(note, dict) or set(note) != {"file", "text", "values", "reason"} \
                or not self.has_text(note["text"]) or not isinstance(note["values"], dict) \
                or not self.has_text(note["reason"]):
            raise GeneratorError("{0}: file, text, values and reason".format(where))
        if note["file"] not in paths and not (adopted and note["file"] == adopted["file"]):
            raise GeneratorError("{0}: {1!r} is neither in the decision point's evidence_before nor its adopted "
                                 "source".format(where, note["file"]))
        names = re.findall(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", note["text"])
        if not names or set(names) != set(note["values"]) or not all(
                isinstance(keys, list) and keys and all(self.has_text(key) for key in keys)
                for keys in note["values"].values()):
            raise GeneratorError("{0}: every {{name}} of the text is one value (a key path) and every value is "
                                 "used".format(where))
        return {"file": note["file"], "text": note["text"],
                "values": {name: list(keys) for name, keys in note["values"].items()}}

    def prompts_report(self):
        lines = ["", "## Questions (prompts_run.json)", "",
                 "| EI prompt | class | answers offered | auto_if | free_text |", "|---|---|---|---|---|"]
        for pid, item in self.prompt_rows:
            shared = "" if item["id"] == pid else " (entry {0})".format(item["id"])
            offered = "; ".join("{0} = {1}".format(answer["label"], json.dumps(answer["template"]))
                                for answer in item.get("answers", [])) or "Enter"
            auto_if = "{0} -> {1}".format(item["auto_if"]["param"], json.dumps(item["auto_if"]["answer"])) \
                if "auto_if" in item else ""
            free = "" if item["mode"] == "auto" else ("no" if item.get("free_text") is False else "yes")
            lines.append("| {0}{1} | {2} | {3} | {4} | {5} |".format(
                pid, shared, item["mode"], offered.replace("|", "\\|"), auto_if, free))
        lines += ["", "## Auto questions: why Enter is the form's answer, per preset", ""]
        for pid, facts in self.auto_facts.items():
            lines.append("- {0}: ".format(pid) + "; ".join("{0}: {1}".format(name, fact) for name, fact in facts.items()))
        return lines

    def run(self):
        self.place_keys()
        self.place_run_options()
        self.place_controls()
        self.place_launch()
        self.resolve_rules()
        self.build_presets()
        self.apply_default_preset()
        self.check_presets_send_their_configs()
        self.layout()
        self.build_outputs()
        self.build_progress()
        self.build_live()
        self.build_commands()
        self.build_import()
        self.build_table()
        self.check_presets_with_the_writers()
        self.build_prompts()
        return self

    # -- the files ---------------------------------------------------------------------------- #

    def files(self):
        run = [self._public(record) for record in self.ordered]
        redo_run = [self._public(record, marks=False) for record in self.ordered]
        own = []
        for field in self.action_fields:
            given = {key: value for key, value in field.items() if key != "action" and value is not None}
            own.append({name: given[name] for name in ("key", "label", "type", "default", "choices",
                                                       "choice_labels", "help") if name in given})
        return {
            "params_run.json": dump_fields(run).encode("utf-8"),
            "params_redo.json": dump_fields(own + redo_run).replace("\n", "\r\n").encode("utf-8"),
            "params_stereonets.json": dump_fields([]).encode("utf-8"),
            "presets_run.json": (json.dumps(self.presets, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
            "form_table.json": dump_table(self.table).encode("utf-8"),
            PROMPTS_FILE: (json.dumps(self.prompts, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
        }

    def report_text(self):
        lines = ["# geohazard form, generated from the engine interface + form_overlay.json", ""]
        current = object()
        for record in self.ordered:
            if record["group"] != current:
                current = record["group"]
                lines += ["", "## " + (current or "Frequently used"), "",
                          "| field | EI path | label | type | default | min | max | visible when |",
                          "|---|---|---|---|---|---|---|---|"]
            rule = record["visible_when"]
            lines.append("| {0} | {1} | {2} | {3} | {4} | {5} | {6} | {7} |".format(
                record["key"], record["path"] or "-", record["label"], record["type"],
                json.dumps(record["default"]), "" if record["min"] is None else record["min"],
                "" if record["max"] is None else record["max"],
                "" if rule is None else "{0} in {1}".format(rule["field"], json.dumps(rule["in"]))))
        lines += ["", "## Not fields (never written)", ""]
        lines += ["- {0} ({1}): {2}".format(path, place, reason) for path, (place, reason) in self.not_fields.items()]
        lines += ["", "## Form default differs from the engine interface default", ""]
        lines += ["- {0} ({1}): form {2}, engine {3} - {4}".format(path, key, json.dumps(form), json.dumps(engine), why)
                  for path, key, form, engine, why in self.report["defaults"]]
        lines += ["", "## Bound overrides", ""]
        lines += ["- {0}: interface {1} -> form {2}: {3}".format(path, before, after, reason)
                  for path, before, after, reason in self.report["bounds"]]
        lines += ["", "## Widgets (keys that are not one plain field)", ""]
        lines += ["- {0}: {1}".format(path, widget) for path, widget in self.report["widgets"]]
        lines += ["", "## Labels derived from the key name ({0})".format(len(self.report["derived_labels"])), ""]
        lines += ["- {0}: {1}".format(path, label) for path, label in self.report["derived_labels"]]
        lines += ["", "## Results (label, Key results, optional per action, caption)", "",
                  "| output | label | first | optional run | optional redo | caption |", "|---|---|---|---|---|---|"]
        for entry in self.outputs:
            lines.append("| {0} | {1} | {2} | {3} | {4} | {5} |".format(
                entry["key"], entry["label"], "yes" if entry["first"] else "", entry["optional"]["run"],
                entry["optional"]["redo_stage"], entry.get("caption", "")))
        for entry in self.adapter_outputs:
            lines.append("| {0} ({1}) | {2} | {3} | {4} | {4} | {5} |".format(
                entry["key"], entry["action"], entry["label"], "yes" if entry["first"] else "", entry["optional"],
                entry.get("caption", "")))
        lines += self.prompts_report()
        return "\n".join(lines) + "\n"


def dump_fields(fields):
    return json.dumps({"version": 2, "fields": fields}, indent=2, ensure_ascii=False) + "\n"


def dump_table(table):
    """form_table.json: one entry, control or gate per line (a readable diff)."""
    def line(value):
        return json.dumps(value, ensure_ascii=False)

    names = list(table)
    out = ["{"]
    for name in names:
        value = table[name]
        comma = "" if name == names[-1] else ","
        if name in ("entries", "controls", "stage_rules", "outputs", "adapter_outputs") and value:
            out.append(" {0}: [".format(line(name)))
            out.extend("  {0}{1}".format(line(item), "" if item is value[-1] else ",") for item in value)
            out.append(" ]" + comma)
        elif name == "gates" and value:
            out.append(" {0}: {{".format(line(name)))
            keys = list(value)
            out.extend("  {0}: {1}{2}".format(line(key), line(value[key]), "" if key == keys[-1] else ",")
                       for key in keys)
            out.append(" }" + comma)
        else:
            out.append(" {0}: {1}{2}".format(line(name), line(value), comma))
    out.append("}")
    return "\n".join(out) + "\n"


def read_inputs(pipeline_dir=None, overlay_path=None):
    """(interface description, overlay, {pipeline file: its JSON (an example
    config a preset names) or its text (a document the preflight warnings
    cite)}) from disk."""
    pipeline_dir = Path(pipeline_dir) if pipeline_dir else PIPELINE_DIR
    interface = load_interface(pipeline_dir / INTERFACE_RELATIVE)
    overlay = read_json(overlay_path or OVERLAY_FILE, "form overlay")
    configs = {}
    for spec in overlay.get("presets", {}).get("list", {}).values():
        name = spec.get("config")
        if name and name not in configs:
            configs[name] = read_json(pipeline_dir / name, "preset example config")
    warnings = overlay.get("preflight", {}).get("warnings", {}) if isinstance(overlay.get("preflight"), dict) else {}
    for name in (warnings.get("memory_doc"), warnings.get("far_doc")):
        if isinstance(name, str) and name and name not in configs:
            try:
                configs[name] = (pipeline_dir / name).read_text(encoding="utf-8")
            except OSError as exc:
                raise GeneratorError("cannot read the pipeline document {0}: {1}".format(name, exc)) from None
    return interface, overlay, configs


def build(interface, overlay, configs, adapter=None):
    """The Builder after a full pass; raises GeneratorError on any refusal."""
    return Builder(interface, overlay, configs, adapter).run()


def generate(pipeline_dir=None, overlay_path=None):
    """{file name: bytes} of the five generated files, nothing written."""
    return build(*read_inputs(pipeline_dir, overlay_path)).files()


def main(out_dir=None, pipeline_dir=None, overlay_path=None, report=None):
    """Write the five files into out_dir (default: engines/geohazard)."""
    out_dir = Path(out_dir) if out_dir else ENGINE_DIR
    builder = build(*read_inputs(pipeline_dir, overlay_path))
    for name, data in builder.files().items():
        (out_dir / name).write_bytes(data)
    if report:
        Path(report).write_text(builder.report_text(), encoding="utf-8")
    counts = {}
    for record in builder.ordered:
        counts[record["place"]] = counts.get(record["place"], 0) + 1
    print("interface keys:", len(builder.keys), "| fields:", len(builder.ordered),
          "| frequently used:", counts.get("frequent", 0), "| advanced:", counts.get("advanced", 0),
          "| legacy:", counts.get("legacy", 0), "| not fields:", len(builder.not_fields),
          "| presets:", ", ".join(builder.presets["presets"]))
    return builder


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--pipeline", help="the pipeline checkout (default: ../geohazard-pipeline)")
    parser.add_argument("--overlay", help="the overlay file (default: engines/geohazard/form_overlay.json)")
    parser.add_argument("--out", help="write the generated files into this folder")
    parser.add_argument("--report", help="also write the form report (markdown) to this file")
    arguments = parser.parse_args()
    try:
        main(arguments.out, arguments.pipeline, arguments.overlay, arguments.report)
    except GeneratorError as exc:
        sys.exit("gen_params: REFUSED - {0}".format(exc))
