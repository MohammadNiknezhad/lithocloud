"""geohazard plug - tools/gen_params.py and form_overlay.json.

The generator makes the four generated files from the engine's interface
description (EI: <pipeline>/docs/engine_interface.json, schema
"engine-interface-1") and the one hand-written file, form_overlay.json. Here:
the committed files are its output byte for byte; each refusal; the overlay
names nothing EI does not know and types nothing EI gives; determinism,
encodings and line endings.

Split out of tests/test_geohazard_adapter.py in session V1 (2026-11-22); the
shared helpers live in tests/geohazard_support.py. A refusal is shown on a
doctored deep copy of what the generator reads, never on the files.
"""

from __future__ import annotations

import copy
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from lithocloud.core import load_manifest

from geohazard_support import *  # noqa: F401,F403  (the shared names; see its __all__)
from geohazard_support import (  # noqa: F401  (named again for the reader)
    ENGINE_DIR, INTERFACE_FILE, PIPELINE_DIR, PRESETS_FILE, adapter, ei_key, ei_keys, field_of, generator,
    interface, sibling, spec_for, tick_field,
)

OVERLAY_FILE = ENGINE_DIR / "form_overlay.json"
GENERATOR_FILE = ENGINE_DIR / "tools" / "gen_params.py"


def overlay_on_disk() -> dict:
    return json.loads(OVERLAY_FILE.read_text(encoding="utf-8"))


#: the committed overlay, read once. It is this repo's own file, so the cases
#: below are listed from it without the sibling. Never changed: a test doctors
#: a copy (``Inputs().overlay`` or ``overlay_on_disk()``).
OVERLAY = overlay_on_disk()
#: the keys the overlay keeps out of the form (place adapter / hidden)
NOT_FIELDS = sorted(path for path, entry in OVERLAY["keys"].items() if entry.get("place") in ("adapter", "hidden"))
BOUND_OVERRIDES = sorted(path for path, entry in OVERLAY["keys"].items() if "bounds" in entry)
TICK_LISTS = sorted(path for path, entry in OVERLAY["keys"].items() if "ticks" in entry)

#: a path the interface description does not have
UNKNOWN = "facets.no_such_key"
#: a plain Advanced number field with no rule of its own: the subject of the doctored cases
SUBJECT = "ingest.sniff_lines"
TOO_LONG = "x" * (generator.MAX_LABEL + 1)
NOT_A_FIELD = "is not a field of the form"
#: text of the shape section.key
PATH_LIKE = re.compile(r"[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*")
MISSING = object()

_READ: list = []


class Inputs:
    """Deep copies of what the generator reads from disk - the interface
    description, the overlay, the example configs - to doctor and build."""

    def __init__(self) -> None:
        if not _READ:
            _READ.append(generator.read_inputs())
        self.interface, self.overlay, self.configs = copy.deepcopy(_READ[0])

    @property
    def keys(self) -> dict:
        return self.overlay["keys"]

    def ei(self, path: str) -> dict:
        """This copy's interface entry of *path*."""
        config = self.interface["config"]
        for key in [key for block in config["blocks"] for key in block["keys"]] + config["top_level"]:
            if key["path"] == path:
                return key
        raise KeyError(path)

    def build(self):
        # the adapter module the tests already hold: the generator would load the same file again
        return generator.build(self.interface, self.overlay, self.configs, adapter)

    def refused(self, *fragments: str) -> str:
        """The generator refuses these inputs, and its message says each fragment."""
        with pytest.raises(generator.GeneratorError) as caught:
            self.build()
        message = str(caught.value)
        for fragment in fragments:
            assert fragment in message, message
        return message


@pytest.fixture()
def inputs() -> Inputs:
    return Inputs()


@pytest.fixture()
def engine():
    return load_manifest(ENGINE_DIR)


def record_of(builder, path: str) -> dict:
    """The (first) field the generator made for the interface key *path*."""
    return next(record for record in builder.ordered if record["path"] == path)


def field_named(builder, key: str) -> dict:
    return next(record for record in builder.ordered if record["key"] == key)


def leaves(node, trail: tuple = ()):
    """(trail, value) for every leaf of a JSON document."""
    if isinstance(node, dict):
        for name, value in node.items():
            yield from leaves(value, trail + (name,))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from leaves(value, trail + (index,))
    else:
        yield trail, node


def names(node, trail: tuple = ()):
    """(trail, name) for every dict key of a JSON document."""
    if isinstance(node, dict):
        for name, value in node.items():
            yield trail + (name,), name
            yield from names(value, trail + (name,))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from names(value, trail + (index,))


def config_value(config: dict, path: str):
    """What an example config sets for *path* (MISSING when it does not)."""
    section, _dot, name = path.rpartition(".")
    return (config.get(section, {}) if section else config).get(name, MISSING)


def new_key(inputs: Inputs, block: str, name: str, **changes) -> dict:
    """A brand-new key at the end of *block*, in this copy of the interface
    description: the block's first plain float key under another name."""
    keys = next(item["keys"] for item in inputs.interface["config"]["blocks"] if item["name"] == block)
    template = next(key for key in keys if key["check"] == "float" and not key["presence_sensitive"])
    key = {**copy.deepcopy(template), "path": "{0}.{1}".format(block, name), "block": block, "key": name,
           "meaning": "A key no overlay has heard of.", **changes}
    keys.append(key)
    return key


def gate(inputs: Inputs, rule) -> None:
    """Give the plain field SUBJECT this visible_when."""
    assert "visible_when" not in inputs.keys[SUBJECT]
    inputs.keys[SUBJECT]["visible_when"] = rule


# --------------------------------------------------------------------------- #
# The generated files (G3d 2026-11-10; four files since V1)
# --------------------------------------------------------------------------- #


@sibling
def test_the_generator_reproduces_the_committed_files_byte_for_byte(tmp_path: Path) -> None:
    assert generator.ENGINE_DIR == ENGINE_DIR            # run without arguments, it writes next to engine.yaml
    generated = generator.generate()
    assert sorted(generated) == sorted(generator.GENERATED)
    for name in generator.GENERATED:                     # same bytes: content, LF / CRLF, no BOM
        assert generated[name] == (ENGINE_DIR / name).read_bytes(), name
    out = tmp_path / "out"
    out.mkdir()
    generator.main(out, report=tmp_path / "report.md")   # what the command line does, into another folder
    assert sorted(p.name for p in out.iterdir()) == sorted(generator.GENERATED)
    for name in generator.GENERATED:
        assert (out / name).read_bytes() == (ENGINE_DIR / name).read_bytes(), name
    assert (tmp_path / "report.md").read_text(encoding="utf-8").startswith("# geohazard form")


def test_the_six_generated_files_are_the_ones_the_shell_and_the_adapter_read(engine) -> None:
    read = {engine.params_path("run").name, engine.params_path("redo_stage").name,
            engine.params_path("stereonets").name, PRESETS_FILE.name, adapter.TABLE_NAME,
            engine.prompts_path("run").name}                             # V12: the questions of both run actions
    assert engine.prompts_path("redo_stage") == engine.prompts_path("run")
    assert len(generator.GENERATED) == 6 and set(generator.GENERATED) == read
    assert OVERLAY_FILE.name not in generator.GENERATED          # the overlay is an input, never an output
    assert generator.OVERLAY_FILE == OVERLAY_FILE
    assert generator.PIPELINE_DIR == PIPELINE_DIR                # the sibling checkout, beside this repo


def test_engine_yaml_states_the_generator_rule(engine) -> None:
    text = (ENGINE_DIR / "engine.yaml").read_text(encoding="utf-8")
    head = " ".join(line.lstrip("#").strip() for line in text.split("\nid:")[0].splitlines())
    assert "python engines/geohazard/tools/gen_params.py" in head            # how the generator is invoked
    assert "edit the overlay (form_overlay.json), never the generated JSON" in head
    assert all(name in head for name in generator.GENERATED)
    assert "engine_interface.json" in head and generator.INTERFACE_SCHEMA in head
    assert engine.version == "1.10.0"
    source = [line for line in text.splitlines() if line.startswith("# source:")]
    assert len(source) == 1 and "../geohazard-pipeline at 53e43ff" in source[0]
    assert "dd806ff" not in text                                              # the pin of plug 1.3.2 is gone


def test_the_docstring_says_how_the_generator_is_invoked() -> None:
    doc = " ".join(generator.__doc__.split())
    assert "python engines/geohazard/tools/gen_params.py" in doc
    assert "from the repo root" in doc and "rockslope" in doc
    assert "from the sibling checkout ../geohazard-pipeline AT GENERATION TIME" in doc
    assert "docs/engine_interface.json" in doc and generator.INTERFACE_SCHEMA in doc
    assert all(option in doc for option in ("--pipeline", "--overlay", "--out", "--report"))
    assert all(name in doc for name in generator.GENERATED)
    assert "edit form_overlay.json, never the six generated files" in doc
    for refusal in ('whose schema is not "engine-interface-1"',                # the five refusals of the brief
                    "an overlay path the interface description does not know",
                    "an interface key with no placement",
                    "a label over 28 characters",
                    "a visible_when whose controller is not a field"):
        assert refusal in doc, refusal


def _run_generator(*arguments: str) -> subprocess.CompletedProcess:
    """The generator as the docstring says to run it: the script, by path."""
    return subprocess.run(
        [sys.executable, str(GENERATOR_FILE), *arguments], capture_output=True, text=True, timeout=120,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "COLUMNS": "200"})


def _fake_pipeline(folder: Path, interface_content) -> Path:
    """A folder with docs/engine_interface.json holding *interface_content*."""
    (folder / "docs").mkdir(parents=True)
    text = interface_content if isinstance(interface_content, str) else json.dumps(interface_content)
    (folder / "docs" / "engine_interface.json").write_text(text, encoding="utf-8")
    return folder


def test_help_names_the_options_and_the_sibling() -> None:
    done = _run_generator("--help")
    assert done.returncode == 0, done.stderr
    assert all(option in done.stdout for option in ("--pipeline", "--overlay", "--out", "--report"))
    assert "../geohazard-pipeline" in done.stdout and "form_overlay.json" in done.stdout


def test_the_command_line_refuses_another_schema_and_writes_nothing(tmp_path: Path) -> None:
    pipeline = _fake_pipeline(tmp_path / "pipeline", {"schema": "engine-interface-2", "config": {}})
    out = tmp_path / "out"
    out.mkdir()
    done = _run_generator("--pipeline", str(pipeline), "--out", str(out))
    assert done.returncode == 1
    assert "gen_params: REFUSED - this generator speaks engine-interface-1" in done.stderr
    assert "'engine-interface-2'" in done.stderr and "Traceback" not in done.stderr
    assert list(out.iterdir()) == []


@sibling
def test_a_refusal_found_in_the_last_step_writes_nothing(tmp_path: Path, inputs: Inputs) -> None:
    del inputs.keys["stereonets.enabled"]["presence"]            # refused while the table is built, the last step
    overlay_file = tmp_path / "overlay.json"
    overlay_file.write_text(json.dumps(inputs.overlay), encoding="utf-8")
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(generator.GeneratorError, match="presence-sensitive"):
        generator.main(out, overlay_path=overlay_file)
    assert list(out.iterdir()) == []


@sibling
def test_the_interface_and_the_named_example_configs_are_all_it_reads_from_the_pipeline(tmp_path: Path) -> None:
    """--pipeline DIR: docs/engine_interface.json, the example configs the
    overlay's presets name and (V3) the two documents its preflight warnings
    cite, read when the generator runs."""
    pipeline = tmp_path / "pipeline"
    (pipeline / "docs").mkdir(parents=True)
    shutil.copyfile(INTERFACE_FILE, pipeline / "docs" / "engine_interface.json")
    configs = sorted({spec["config"] for spec in OVERLAY["presets"]["list"].values()})
    docs = [OVERLAY["preflight"]["warnings"][name] for name in ("memory_doc", "far_doc")]
    assert docs == ["docs/HOW_TO_RUN.md", "configs/README.md"]
    for name in configs + docs:
        assert (PIPELINE_DIR / name).is_file(), name
        (pipeline / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(PIPELINE_DIR / name, pipeline / name)
    assert generator.generate(pipeline_dir=pipeline) == generator.generate()
    for name in docs:
        (pipeline / name).unlink()
        with pytest.raises(generator.GeneratorError, match="cannot read the pipeline document " + name):
            generator.generate(pipeline_dir=pipeline)
        shutil.copyfile(PIPELINE_DIR / name, pipeline / name)
    (pipeline / configs[-1]).unlink()
    with pytest.raises(generator.GeneratorError, match="no such file"):
        generator.generate(pipeline_dir=pipeline)


@sibling
def test_two_builds_give_identical_bytes() -> None:
    one = Inputs()
    before = copy.deepcopy((one.interface, one.overlay, one.configs))
    first = one.build().files()
    assert (one.interface, one.overlay, one.configs) == before        # a build leaves its inputs as they were
    assert one.build().files() == first == Inputs().build().files() == generator.generate()


@sibling
def test_the_order_of_the_overlay_entries_does_not_change_the_files(inputs: Inputs) -> None:
    """The form's order is the interface's order plus 'order', never the
    order the entries happen to be written in."""
    inputs.overlay["keys"] = dict(reversed(list(inputs.keys.items())))
    assert list(inputs.keys) != list(OVERLAY["keys"])
    assert inputs.build().files() == Inputs().build().files()


def test_the_redo_form_is_the_run_form_plus_its_own_leading_fields() -> None:
    """V3 item A1: 'Settings' first, then 'Redo from stage', then the run form."""
    run_text = (ENGINE_DIR / "params_run.json").read_bytes().decode("utf-8")
    redo_text = (ENGINE_DIR / "params_redo.json").read_bytes().decode("utf-8").replace("\r\n", "\n")
    run, redo = json.loads(run_text), json.loads(redo_text)
    own = [name for name, option in OVERLAY["run_options"].items() if option.get("action") == "redo_stage"]
    assert own == [adapter.option_field("settings"), adapter.option_field("redo")] == ["settings", "redo"]
    # V6: the required marks (A13) are the run form's alone - the redo form's
    # fields are ignored under 'Same as the continued run'
    assert [field["key"] for field in run["fields"] if "required" in field] == ["reference_xyz"]
    unmarked = [{name: value for name, value in field.items() if name not in ("required", "required_note")}
                for field in run["fields"]]
    assert redo["fields"][len(own):] == unmarked
    assert {name: value for name, value in redo.items() if name != "fields"} == {"version": run["version"]}
    assert [field["key"] for field in redo["fields"][:len(own)]] == own
    assert all(field["key"] not in own for field in run["fields"])
    # the same text but for those fields and the marks (CRLF aside)
    assert json.dumps({**redo, "fields": redo["fields"][len(own):]}, indent=2, ensure_ascii=False) + "\n" == \
        json.dumps({**run, "fields": unmarked}, indent=2, ensure_ascii=False) + "\n"
    assert json.dumps(redo, indent=2, ensure_ascii=False) + "\n" == redo_text


@sibling
def test_the_run_options_follow_the_command_line_of_the_interface() -> None:
    """to_stage, redo, batch_yes and tag: choices, defaults and flags are the
    interface's cli.arguments; the overlay gives the label and the place."""
    builder = Inputs().build()
    arguments = {argument["name"]: argument for argument in interface()["cli"]["arguments"]}
    redo_form = {field["key"]: field for field in json.loads(builder.files()["params_redo.json"])["fields"]}
    plug_options = [name for name, option in OVERLAY["run_options"].items()
                    if "cli" not in option and not option.get("action")]
    assert plug_options == ["accept_input_proposals", "register_labeled_cloud"]   # V2 item 5, V12 item 2b
    own_choices = [name for name, option in OVERLAY["run_options"].items() if "cli" not in option and option.get("action")]
    assert own_choices == ["settings"]                              # V3 item A1: a choice of the redo form only
    for name in own_choices:
        option, field = OVERLAY["run_options"][name], redo_form[name]
        assert (field["type"], field["choices"], field["default"]) == ("choice", option["choices"], option["default"])
        assert field["choice_labels"] == [option["choice_labels"][choice] for choice in option["choices"]]
        assert builder.table["run_options"][name] == {
            "field": name, "choices": option["choices"], "default": option["default"]}
        assert name not in {record["key"] for record in builder.ordered}     # not a field of the run form
    for name in plug_options:
        field = field_named(builder, name)
        assert (field["type"], field["default"]) == ("bool", False), name
        assert name not in {entry["field"] for entry in builder.table["run_options"].values()}
        named = [spec["key"] for spec in builder.table["outputs"] if spec.get("only_when") == name]
        asked = [entry["id"] for entry in builder.prompts["prompts"] if entry.get("auto_if", {}).get("param") == name]
        assert (named, asked) == {"register_labeled_cloud": (["labeled_cloud"], []), "accept_input_proposals": (
            [], ["01.mapping_accept", "01.spacing", "02.crs_las_trust", "02.crs_magnitude_confirm"])}[name]
    for name, option in OVERLAY["run_options"].items():
        if "cli" not in option:
            continue
        argument = arguments[option["cli"]]
        field = redo_form[name] if option.get("action") else field_named(builder, name)
        assert field["label"] == option["label"], name
        assert "{0}: {1}".format(argument["flags"][0], argument["help"]) in field["help"], name
        auto = [option["auto"]["value"]] if "auto" in option else []
        assert builder.table["run_options"][option["cli"]] == dict(
            {"field": name, "flag": argument["flags"][0]}, **({"auto": auto[0]} if auto else {}))
        if argument["choices"]:
            offered = [choice for choice in argument["choices"] if choice not in option.get("not_offered", ())]
            assert (field["type"], field["choices"]) == ("choice", auto + offered), name
            assert field["default"] == option.get("default", argument["default"]), name
        elif argument["type"] == "flag":
            assert (field["type"], field["default"]) == ("bool", argument["default"]), name
        else:
            assert (field["type"], field["default"]) == ("str", ""), name
    redo = redo_form[adapter.option_field("redo")]
    # V9 item 5b: 01_ingest is not offered (its refusal stays in the adapter for a hand-written params file)
    assert OVERLAY["run_options"]["redo"]["not_offered"] == ["01_ingest"]
    assert OVERLAY["run_options"]["redo"]["not_offered_reason"].strip()
    assert redo["choices"][1:] == interface()["cli"]["stages"][1:] == builder.table["stages"][1:]
    assert redo["choices"][0] == redo["default"] == adapter.REDO_AUTO            # V3: Auto, the default
    assert redo["choice_labels"][0] == OVERLAY["run_options"]["redo"]["auto"]["label"] == "Auto (what my changes need)"


@pytest.mark.parametrize("name", generator.GENERATED)
def test_a_generated_file_is_utf8_without_bom_with_its_line_ending(name: str) -> None:
    """LF, except params_redo.json (CRLF, as it has always been committed)."""
    data = (ENGINE_DIR / name).read_bytes()
    assert not data.startswith(b"\xef\xbb\xbf")
    json.loads(data.decode("utf-8"))                     # strict: anything that is not UTF-8 raises
    assert b"\\u00" not in data                          # a non-ASCII character is written as itself
    if name == "params_redo.json":
        rest = data.replace(b"\r\n", b"")
        assert data.count(b"\r\n") > 1 and b"\r" not in rest and b"\n" not in rest
        assert data.endswith(b"}\r\n")
    else:
        assert b"\r" not in data and data.endswith(b"}\n")


def test_the_no_break_spaces_of_a_label_reach_the_form_as_utf8() -> None:
    """G3b: "(E N Z)" stays on one line. The overlay types the two no-break
    spaces; both params files carry them as UTF-8, not as an escape."""
    label = OVERLAY["keys"]["orientation.reference"]["fields"]["xyz"]["label"]
    assert label.count(" ") == 2
    for name in ("params_run.json", "params_redo.json"):
        assert json.dumps(label, ensure_ascii=False).encode("utf-8") in (ENGINE_DIR / name).read_bytes(), name


#: V3: a continuation without --redo that reuses 03, and decision 23 (a run that stops before 03)
NEW_REFERENCE_SENTENCE = ("A continued run that reuses stage 03 (a redo from 04_edges o"
                          "n, or continuing past a completed 03) never reads it, nor does a run that stops before 03_facets.")


@pytest.mark.parametrize("action", ["run", "redo_stage"])
def test_the_reference_help_says_when_it_is_not_required(action: str) -> None:
    """S1 (2026-11-21, engine rules S2 / S7g): the field's help carries the
    rule; the label and its 28-character limit are unchanged. The help is the
    overlay's text (V1): the old label's detail, E N Z or dx dy dz, is in it."""
    xyz = OVERLAY["keys"]["orientation.reference"]["fields"]["xyz"]
    field = spec_for(action).field(xyz["field"])
    assert field.key == "reference_xyz"
    # G3b: no-break spaces keep "(E N Z)" on one line
    assert field.label.replace(" ", " ") == "Reference point (E N Z)" and len(field.label) <= 28
    # V1: the rule as the adapter applies it (reference_decision), in its order;
    # the S1 sentence "Not required when you use the cloud's own normals and stop
    # at 04_edges; needed for stage 05." contradicted it for 'pipeline' and Legacy
    assert ("with the cloud's own normals kept ('preserve') it may stay empty up to 04_edges, and "
            "past 04_edges only with 'Allow unverified outward' ticked.") in field.help
    # V2 item 0b: the V1 rewrite keeps its place behind the decided lead sentence
    assert field.help.startswith("Three numbers: E N Z of a point in the open air in front of the face (or dx "
                                 "dy dz for a direction), in the cloud's own coordinates. Browse reads them "
                                 "from a text file (the first three numbers of its first line that starts with a "
                                 "number). " + NEW_REFERENCE_SENTENCE)
    assert (field.label, field.help) == (xyz["label"], xyz["help"])


# --------------------------------------------------------------------------- #
# Refusal: an interface description that is not engine-interface-1
# --------------------------------------------------------------------------- #

OTHER_SCHEMAS = ["engine-interface-2", "engine-interface-0", "engine-interface-10", "Engine-Interface-1", "", None, 1]


def test_the_schema_the_generator_speaks() -> None:
    assert generator.INTERFACE_SCHEMA == adapter.INTERFACE_SCHEMA == "engine-interface-1"
    assert OVERLAY["interface_schema"] == generator.INTERFACE_SCHEMA
    assert OVERLAY["schema"] == generator.OVERLAY_SCHEMA == "geohazard-form-overlay-1"


@sibling
def test_the_sibling_s_interface_is_the_schema_the_generator_speaks() -> None:
    assert interface()["schema"] == generator.INTERFACE_SCHEMA
    assert generator.load_interface(INTERFACE_FILE) == interface()


@sibling
@pytest.mark.parametrize("schema", OTHER_SCHEMAS, ids=repr)
def test_build_refuses_another_interface_schema(schema, inputs: Inputs) -> None:
    inputs.interface["schema"] = schema
    inputs.refused("this generator speaks engine-interface-1", "found schema {0!r}".format(schema))


@sibling
def test_build_refuses_an_interface_without_schema(inputs: Inputs) -> None:
    del inputs.interface["schema"]
    inputs.refused("this generator speaks engine-interface-1", "found schema None")
    with pytest.raises(generator.GeneratorError, match="this generator speaks engine-interface-1"):
        generator.build([inputs.interface], inputs.overlay, inputs.configs)     # not even an object


def test_build_refuses_another_schema_before_it_reads_anything_else() -> None:
    """No sibling needed: the schema is the first thing looked at."""
    with pytest.raises(generator.GeneratorError, match="found schema 'engine-interface-2'"):
        generator.build({"schema": "engine-interface-2"}, overlay_on_disk(), {})


@pytest.mark.parametrize("schema", OTHER_SCHEMAS, ids=repr)
def test_load_interface_refuses_another_schema(schema, tmp_path: Path) -> None:
    pipeline = _fake_pipeline(tmp_path, {"schema": schema, "config": {"blocks": [], "top_level": []}})
    path = pipeline / "docs" / "engine_interface.json"
    with pytest.raises(generator.GeneratorError) as caught:
        generator.load_interface(path)
    message = str(caught.value)
    assert "this generator speaks engine-interface-1" in message
    assert "found schema {0!r}".format(schema) in message and str(path) in message
    with pytest.raises(generator.GeneratorError, match="this generator speaks engine-interface-1"):
        generator.generate(pipeline_dir=pipeline)        # the same gate, through the --pipeline folder


def test_load_interface_accepts_engine_interface_1_only(tmp_path: Path) -> None:
    good = _fake_pipeline(tmp_path / "good", {"schema": "engine-interface-1", "commit": "0" * 40, "config": {}})
    assert generator.load_interface(good / "docs" / "engine_interface.json")["commit"] == "0" * 40
    for name, content in (("no_schema", {"config": {}}), ("a_list", [{"schema": "engine-interface-1"}])):
        path = _fake_pipeline(tmp_path / name, content) / "docs" / "engine_interface.json"
        with pytest.raises(generator.GeneratorError, match="found schema None"):
            generator.load_interface(path)


def test_a_missing_or_unreadable_interface_is_refused(tmp_path: Path) -> None:
    with pytest.raises(generator.GeneratorError, match="no such file"):
        generator.load_interface(tmp_path / "docs" / "engine_interface.json")
    with pytest.raises(generator.GeneratorError, match="no such file"):
        generator.generate(pipeline_dir=tmp_path)        # a folder that is not a pipeline checkout
    broken = _fake_pipeline(tmp_path / "broken", '{"schema": "engine-interface-1", ')
    with pytest.raises(generator.GeneratorError, match="cannot read"):
        generator.load_interface(broken / "docs" / "engine_interface.json")


@sibling
def test_another_overlay_schema_is_refused(inputs: Inputs) -> None:
    inputs.overlay["schema"] = "geohazard-form-overlay-2"
    inputs.refused("'schema' must be 'geohazard-form-overlay-1'")
    missing = Inputs()
    del missing.overlay["schema"]
    missing.refused("'schema' must be 'geohazard-form-overlay-1'")


@sibling
def test_an_overlay_written_for_another_interface_is_refused(inputs: Inputs) -> None:
    inputs.overlay["interface_schema"] = "engine-interface-2"
    inputs.refused("was written for interface 'engine-interface-2'", "engine-interface-1")


# --------------------------------------------------------------------------- #
# Refusal: an overlay path the interface description does not know
# --------------------------------------------------------------------------- #

#: one case per place a path can be named: (what to do to the overlay, the place the message names)
UNKNOWN_PATH_PLACES = {
    "a key entry": (
        lambda o: o["keys"].update({UNKNOWN: {"label": "No such key"}}), "(keys)"),
    "a key's visible_when": (
        lambda o: o["keys"][SUBJECT].update(visible_when={"path": UNKNOWN, "in": [True]}),
        "keys.{0}.visible_when".format(SUBJECT)),
    "the visible_when of an 'ask' box": (
        lambda o: o["keys"]["stereonet.exclude_sets"]["ask"].update(visible_when={"path": UNKNOWN, "in": [True]}),
        "keys.stereonet.exclude_sets.ask"),
    "a reference mode's also_writes": (
        lambda o: o["keys"]["orientation.reference"]["modes"]["legacy_up"]["also_writes"].update({UNKNOWN: True}),
        "keys.orientation.reference.modes.also_writes"),
    "auto.of": (
        lambda o: o["keys"]["joint_sets.downstream_source"]["auto"].update(of=UNKNOWN),
        "keys.joint_sets.downstream_source.auto.of"),
    "a control's visible_when": (
        lambda o: o["controls"]["slope_face"].update(visible_when={"path": UNKNOWN, "in": [True]}),
        "controls.slope_face"),
    "controls.writes": (
        lambda o: o["controls"]["slope_face"]["writes"]["global"].update({UNKNOWN: 1}),
        "controls.slope_face.writes"),
    "controls.hides": (
        lambda o: o["controls"]["slope_face"]["hides"]["global"].append(UNKNOWN), "controls.slope_face.hides"),
    "a stage rule's 'when'": (
        lambda o: o["stage_rules"][0]["when"].update(path=UNKNOWN), "stage_rules[0]"),
    "a stage rule's paths": (
        lambda o: o["stage_rules"][0]["paths"].append(UNKNOWN), "stage_rules[0]"),
    "presets.set": (
        lambda o: o["presets"]["list"]["working_set"]["set"].update({UNKNOWN: True}), "presets.working_set.set"),
}


@sibling
@pytest.mark.parametrize("place", UNKNOWN_PATH_PLACES)
def test_an_overlay_path_the_interface_does_not_know_is_refused(place: str, inputs: Inputs) -> None:
    assert UNKNOWN not in ei_keys()
    doctor, where = UNKNOWN_PATH_PLACES[place]
    doctor(inputs.overlay)
    inputs.refused(where, "names {0!r}".format(UNKNOWN), "which the engine interface does not know")


#: overlay sections that hold no config path: 'outputs' names output files of
#: the run folder (some of the shape name.ext), checked by their own tests
NO_CONFIG_PATHS = ("about", "outputs")


def _named_spots(overlay: dict) -> list:
    """Every occurrence of a config path in the overlay: ('name' | 'leaf', trail)."""
    spots = [("name", trail) for trail, name in names(overlay)
             if trail[0] not in NO_CONFIG_PATHS and (PATH_LIKE.fullmatch(name) or (trail[0] == "keys" and len(trail) == 2))]
    spots += [("leaf", trail) for trail, value in leaves(overlay)
              if trail[0] not in NO_CONFIG_PATHS and isinstance(value, str) and PATH_LIKE.fullmatch(value)]
    return spots


@sibling
def test_an_unknown_path_is_refused_at_every_place_the_overlay_names_one() -> None:
    """Every occurrence, not one per kind: each config path the overlay names
    (as an entry, a written key, a list item, a controller) is replaced in turn."""
    base = Inputs()
    spots = _named_spots(OVERLAY)
    assert len(spots) > len(OVERLAY["keys"]) + 40
    for kind, trail in spots:
        doctored = copy.deepcopy(OVERLAY)
        parent = doctored
        for step in trail[:-1]:
            parent = parent[step]
        if kind == "leaf":
            parent[trail[-1]] = UNKNOWN
        else:                                            # rename the key where it stands
            renamed = [(UNKNOWN if name == trail[-1] else name, value) for name, value in parent.items()]
            parent.clear()
            parent.update(renamed)
        with pytest.raises(generator.GeneratorError, match="which the engine interface does not know"):
            generator.build(base.interface, doctored, base.configs, adapter)
            pytest.fail("not refused: {0}".format(trail))


@sibling
def test_a_key_the_interface_has_retired_is_not_an_overlay_path() -> None:
    retired = [item["path"] for item in interface()["config"]["retired_keys"] if item["path"] not in ei_keys()]
    assert retired
    for path in retired:
        doctored = Inputs()
        doctored.keys[path] = {"label": "Retired"}
        doctored.refused("(keys)", "names {0!r}".format(path), "does not know")


@sibling
def test_a_block_the_interface_does_not_know_is_refused(inputs: Inputs) -> None:
    inputs.overlay["stage_of_block"]["no_such_block"] = "01_ingest"
    inputs.refused("stage_of_block", "'no_such_block'", "does not know")


@sibling
def test_a_command_line_argument_the_interface_does_not_know_is_refused(inputs: Inputs) -> None:
    inputs.overlay["run_options"]["tag"]["cli"] = "label"
    inputs.refused("run_options.tag", "'label'", "does not know")
    drifted = Inputs()                                   # ... and when the interface loses the argument
    arguments = drifted.interface["cli"]["arguments"]
    arguments[:] = [argument for argument in arguments if argument["name"] != "tag"]
    drifted.refused("run_options.tag", "'tag'", "does not know")


@sibling
def test_the_redo_option_needs_a_stage_of_the_interface(inputs: Inputs) -> None:
    assert "07_report" not in interface()["cli"]["stages"]
    inputs.overlay["run_options"]["redo"]["default"] = "07_report"
    inputs.refused("run_options.redo", "'07_report'")
    without = Inputs()
    del without.overlay["run_options"]["redo"]
    without.refused("redo_stage")


# --------------------------------------------------------------------------- #
# Refusal: an interface key with no placement; what 'defaults' does for a new key
# --------------------------------------------------------------------------- #


def test_the_five_places() -> None:
    assert generator.PLACES == ("frequent", "advanced", "legacy", "adapter", "hidden")
    assert OVERLAY["defaults"] == {"place": "advanced", "label": "from_key"}


@sibling
@pytest.mark.parametrize("default_place", [None, "somewhere"], ids=["no defaults.place", "defaults.place unknown"])
def test_an_interface_key_with_no_placement_is_refused(default_place, inputs: Inputs) -> None:
    """The first key the overlay does not place itself is named."""
    if default_place is None:
        del inputs.overlay["defaults"]["place"]
    else:
        inputs.overlay["defaults"]["place"] = default_place
    unplaced = [path for path in ei_keys() if "place" not in inputs.keys.get(path, {})]
    assert len(unplaced) > 2
    inputs.refused("engine interface key {0} has no placement".format(unplaced[0]))
    for path in unplaced[:2]:                            # a key with its own place is not blamed
        inputs.keys.setdefault(path, {})["place"] = "advanced"
    inputs.refused("engine interface key {0} has no placement".format(unplaced[2]))


@sibling
def test_a_place_that_is_not_one_of_the_five_is_refused(inputs: Inputs) -> None:
    inputs.keys[SUBJECT]["place"] = "expert"
    inputs.refused("engine interface key {0} has no placement".format(SUBJECT))


@sibling
def test_a_new_interface_key_is_placed_in_advanced_under_its_block(inputs: Inputs) -> None:
    """'defaults': Advanced, the group of its block, the interface's order, a
    label derived from the key name - an unplaced new key is impossible."""
    key = new_key(inputs, "edges", "brand_new_angle_deg", unit="deg")
    assert key["path"] not in inputs.keys
    builder = inputs.build()
    record = record_of(builder, key["path"])
    assert record["place"] == inputs.overlay["defaults"]["place"] == "advanced"
    assert record["group"] == inputs.overlay["groups"]["advanced"].format(block="edges") == "Advanced: edges"
    assert [r for r in builder.ordered if r["group"] == record["group"]][-1] is record     # last of its block
    assert record["label"] == generator.derive_label(key) == "Brand new angle (deg)"
    assert (key["path"], record["label"]) in builder.report["derived_labels"]
    assert (record["key"], record["type"], record["default"]) == ("edges_brand_new_angle_deg", "float",
                                                                  key["default"])
    assert "{0}: {1}".format(key["path"], key["meaning"]) in record["help"]
    assert builder.entries[key["path"]] == {
        "path": key["path"], "widget": "scalar", "stage": inputs.overlay["stage_of_block"]["edges"],
        "field": record["key"]}
    files = builder.files()
    shown = [field for field in json.loads(files["params_run.json"])["fields"] if field["key"] == record["key"]]
    assert len(shown) == 1 and shown[0]["group"] == "Advanced: edges"
    assert key["path"] in [entry["path"] for entry in json.loads(files["form_table.json"])["entries"]]


@sibling
def test_a_new_key_whose_derived_label_is_too_long_is_refused(inputs: Inputs) -> None:
    key = new_key(inputs, "edges", "a_brand_new_key_with_a_long_name")
    label = generator.derive_label(key)
    assert len(label) > generator.MAX_LABEL
    inputs.refused("keys." + key["path"], repr(label), "the limit is 28")
    inputs.keys[key["path"]] = {"label": "A shorter label"}      # the overlay then gives it one
    assert record_of(inputs.build(), key["path"])["label"] == "A shorter label"


@sibling
def test_a_new_interface_block_needs_its_stage(inputs: Inputs) -> None:
    key = new_key(inputs, "edges", "weathering_grade")
    key.update(path="weathering.grade", block="weathering", key="grade")
    edges = next(block for block in inputs.interface["config"]["blocks"] if block["name"] == "edges")
    edges["keys"].remove(key)
    inputs.interface["config"]["blocks"].append({**edges, "name": "weathering", "keys": [key]})
    inputs.refused("block 'weathering'", "weathering.grade", "stage_of_block")
    inputs.overlay["stage_of_block"]["weathering"] = "06_hazard"
    builder = inputs.build()
    assert record_of(builder, "weathering.grade")["group"] == "Advanced: weathering"
    assert builder.entries["weathering.grade"]["stage"] == "06_hazard"


@sibling
def test_a_new_key_no_widget_can_carry_is_refused(inputs: Inputs) -> None:
    key = new_key(inputs, "edges", "brand_new_matrix", check="matrix")
    inputs.refused(key["path"], "check 'matrix'", "no widget")


@sibling
def test_a_new_presence_sensitive_key_is_refused_until_the_overlay_treats_it(inputs: Inputs) -> None:
    key = new_key(inputs, "edges", "brand_new_switch", presence_sensitive="Given at all, it changes the run.")
    inputs.refused("keys." + key["path"], "presence-sensitive")
    inputs.keys[key["path"]] = {"presence": "always"}
    assert inputs.build().table["presence_sensitive"][key["path"]] == "always"


# --------------------------------------------------------------------------- #
# Refusal: a label over 28 characters
# --------------------------------------------------------------------------- #

#: one case per kind of label the overlay gives a field
LABEL_PLACES = {
    "a key": lambda o: o["keys"][SUBJECT],
    "a tick box": lambda o: o["keys"]["joint_sets.methods"]["ticks"]["watson"],
    "the reference mode field": lambda o: o["keys"]["orientation.reference"]["fields"]["mode"],
    "the reference point field": lambda o: o["keys"]["orientation.reference"]["fields"]["xyz"],
    "the 'ask' box of a list": lambda o: o["keys"]["stereonet.exclude_sets"]["ask"],
    "a control": lambda o: o["controls"]["slope_face"],
    "a run option": lambda o: o["run_options"]["tag"],
    "the redo option": lambda o: o["run_options"]["redo"],
}


def test_the_label_limit_is_28() -> None:
    assert generator.MAX_LABEL == 28


@sibling
@pytest.mark.parametrize("place", LABEL_PLACES)
def test_a_label_over_28_characters_is_refused(place: str, inputs: Inputs) -> None:
    LABEL_PLACES[place](inputs.overlay)["label"] = TOO_LONG
    inputs.refused("label {0!r} has 29 characters; the limit is 28".format(TOO_LONG))


@sibling
@pytest.mark.parametrize("place", LABEL_PLACES)
def test_a_label_of_28_characters_is_accepted(place: str, inputs: Inputs) -> None:
    label = "x" * generator.MAX_LABEL
    LABEL_PLACES[place](inputs.overlay)["label"] = label
    redo = json.loads(inputs.build().files()["params_redo.json"])["fields"]
    assert label in [field["label"] for field in redo]


@sibling
@pytest.mark.parametrize("label, why", [("", "non-empty"), ("   ", "non-empty"), (None, "non-empty"),
                                        ("Facets: radius", "'Section:' prefix")], ids=repr)
def test_an_empty_or_prefixed_label_is_refused(label, why: str, inputs: Inputs) -> None:
    """G3c (B1): a label is plain - no "Section:" prefix."""
    inputs.keys[SUBJECT]["label"] = label
    inputs.refused("keys." + SUBJECT, why)


@sibling
def test_a_new_tick_choice_whose_derived_label_is_too_long_is_refused(inputs: Inputs) -> None:
    inputs.ei("joint_sets.criteria")["choices"].append("a_criterion_with_a_very_long_name")
    inputs.refused("keys.joint_sets.criteria.ticks.a_criterion_with_a_very_long_name", "the limit is 28")


# --------------------------------------------------------------------------- #
# Refusal: a visible_when whose controller is not a field
# --------------------------------------------------------------------------- #


@sibling
@pytest.mark.parametrize("path", NOT_FIELDS)
def test_a_key_placed_adapter_or_hidden_cannot_control_a_field(path: str, inputs: Inputs) -> None:
    key = ei_key(path)
    values = [True] if key["check"] == "bool" else list(key["choices"] or [key["default"]])
    gate(inputs, {"path": path, "in": values})
    inputs.refused("keys.{0}.visible_when".format(SUBJECT), "the controller " + path, NOT_A_FIELD)


@sibling
def test_the_same_key_placed_as_a_field_can_control(inputs: Inputs) -> None:
    """It is the placement that is refused, not the key."""
    assert OVERLAY["keys"]["assume_yes"]["place"] == "adapter" and ei_key("assume_yes")["check"] == "bool"
    inputs.keys["assume_yes"] = {"label": "Assume yes"}
    gate(inputs, {"path": "assume_yes", "in": [True]})
    builder = inputs.build()
    assert record_of(builder, SUBJECT)["visible_when"] == {"field": record_of(builder, "assume_yes")["key"],
                                                           "in": [True]}


@sibling
@pytest.mark.parametrize("rule", [
    pytest.param({"path": "joint_sets.k_max", "in": [5]}, id="a whole-number field"),
    pytest.param({"path": "kinematics.friction_deg", "in": [34.0]}, id="a nullable number field"),
    pytest.param({"path": "joint_sets.adopt", "in": [""]}, id="a text field"),
    pytest.param({"path": "stereonet.exclude_sets", "in": [""]}, id="a rows field"),
    pytest.param({"path": "joint_sets.criteria", "in": [True]}, id="a tick list without 'tick'"),
    pytest.param({"path": "joint_sets.criteria", "tick": "no_such_criterion", "in": [True]},
                 id="a tick the list does not have"),
    pytest.param({"control": "no_such_control", "in": ["local"]}, id="an unknown control"),
    pytest.param({"field": "no_such_field", "in": [True]}, id="an unknown field"),
    pytest.param({"path": SUBJECT, "in": [1]}, id="itself, a number"),
])
def test_a_visible_when_whose_controller_is_not_a_choice_or_a_tick_box_is_refused(rule: dict,
                                                                                   inputs: Inputs) -> None:
    gate(inputs, rule)
    inputs.refused("keys.{0}.visible_when".format(SUBJECT), NOT_A_FIELD)


@sibling
@pytest.mark.parametrize("rule", [
    pytest.param({"paht": "joint_sets.k_mode", "in": ["fixed"]}, id="a typo in 'path'"),
    pytest.param({"in": [True]}, id="values only"),
    pytest.param({}, id="empty"),
    pytest.param("joint_sets.k_mode", id="a path, not an object"),
    pytest.param({"path": "joint_sets.k_mode", "control": "slope_face", "in": ["fixed"]}, id="two controllers"),
])
def test_a_visible_when_that_names_no_controller_is_refused(rule, inputs: Inputs) -> None:
    """No controller at all, or not ONE, is a controller that is not a field:
    a refusal that names the entry, as for every other rule - not a KeyError."""
    gate(inputs, rule)
    inputs.refused("keys.{0}.visible_when".format(SUBJECT), "names no controller")


@sibling
@pytest.mark.parametrize("rule", [
    pytest.param({"path": "joint_sets.k_mode", "in": ["sometimes"]}, id="a choice the controller does not offer"),
    pytest.param({"path": "joint_sets.k_mode", "in": ["fixed", "sometimes"]}, id="one good value, one not"),
    pytest.param({"path": "joint_sets.k_mode", "in": []}, id="no value"),
    pytest.param({"path": "joint_sets.k_mode"}, id="no 'in'"),
    pytest.param({"path": "joint_sets.k_mode", "in": [True]}, id="true for a choice"),
    pytest.param({"path": "facets.use_input_normals", "in": ["yes"]}, id="a word for a tick box"),
    pytest.param({"path": "facets.use_input_normals", "in": [1]}, id="1 for a tick box"),
    pytest.param({"path": "joint_sets.criteria", "tick": "bootstrap_stability", "in": ["bootstrap_stability"]},
                 id="the choice's name for its tick box"),
    pytest.param({"control": "slope_face", "in": ["everywhere"]}, id="a choice the control does not offer"),
    pytest.param({"path": "orientation.reference", "in": ["up"]}, id="a reference mode that is not offered"),
])
def test_a_visible_when_value_the_controller_does_not_offer_is_refused(rule: dict, inputs: Inputs) -> None:
    gate(inputs, rule)
    inputs.refused("keys.{0}.visible_when".format(SUBJECT), "is not a list of values of")


@sibling
def test_a_choice_a_tick_box_a_control_and_the_reference_mode_can_control() -> None:
    mode_field = OVERLAY["keys"]["orientation.reference"]["fields"]["mode"]["field"]
    cases = [
        ({"path": "joint_sets.k_mode", "in": ["fixed"]}, field_of("joint_sets.k_mode")),
        ({"path": "facets.use_input_normals", "in": [False]}, field_of("facets.use_input_normals")),
        ({"path": "joint_sets.criteria", "tick": "bootstrap_stability", "in": [True]},
         tick_field("joint_sets.criteria", "bootstrap_stability")),
        ({"control": "slope_face", "in": ["global"]}, "slope_face"),
        ({"path": "orientation.reference", "in": ["direction"]}, mode_field),
    ]
    for rule, controller in cases:
        doctored = Inputs()
        gate(doctored, rule)
        assert record_of(doctored.build(), SUBJECT)["visible_when"] == {"field": controller, "in": rule["in"]}, rule


@sibling
def test_a_preset_rule_names_a_mode_not_a_preset(inputs: Inputs) -> None:
    by_mode: dict = {}
    for name, spec in OVERLAY["presets"]["list"].items():
        by_mode.setdefault(spec["mode"], []).append(name)
    assert set(by_mode) == {"default", "legacy"}
    for mode, presets in by_mode.items():
        doctored = Inputs()
        gate(doctored, {"preset": mode})
        assert record_of(doctored.build(), SUBJECT)["visible_when"] == {"field": "preset", "in": presets}
    gate(inputs, {"preset": OVERLAY["presets"]["default"]})      # 'audited' is a preset, not a mode
    inputs.refused("keys.{0}.visible_when".format(SUBJECT), "'preset' must be default or legacy")


@sibling
def test_a_field_cannot_control_itself_and_rules_cannot_form_a_cycle(inputs: Inputs) -> None:
    first, second = "ingest.allow_prefix_matching", "ingest.allow_legacy_resume"
    inputs.keys[first]["visible_when"] = {"path": first, "in": [True]}
    inputs.refused("keys.{0}.visible_when".format(first), "cannot control itself")
    cycle = Inputs()
    cycle.keys[first]["visible_when"] = {"path": second, "in": [True]}
    cycle.keys[second]["visible_when"] = {"path": first, "in": [True]}
    cycle.refused("visible_when forms a cycle")


@sibling
def test_a_cycle_is_refused_even_when_its_fields_show_each_other(inputs: Inputs) -> None:
    """The same refusal when the two fields hold values that satisfy each
    other's rule - here both ticked, as the default preset's example config
    sets them - and a preset sets them: a refusal naming the cycle, not a
    RecursionError."""
    first, second = "kinematics.set_probability", "kinematics.direct_toppling"
    example = inputs.configs[OVERLAY["presets"]["list"][OVERLAY["presets"]["default"]]["config"]]
    assert config_value(example, first) is True and config_value(example, second) is True
    inputs.keys[first]["visible_when"] = {"path": second, "in": [True]}
    inputs.keys[second]["visible_when"] = {"path": first, "in": [True]}
    inputs.refused("visible_when forms a cycle")


# --------------------------------------------------------------------------- #
# Further refusals: the overlay's own shape
# --------------------------------------------------------------------------- #


@sibling
@pytest.mark.parametrize("attribute", ["lable", "default", "choices", "min", "max", "type", "unit", "range",
                                       "meaning"])
def test_an_unknown_overlay_attribute_is_refused(attribute: str, inputs: Inputs) -> None:
    """A typo is refused, not ignored - and so is an attempt to type what the
    interface description gives."""
    inputs.keys[SUBJECT][attribute] = 1
    inputs.refused("keys." + SUBJECT, "unknown attribute(s) [{0!r}]".format(attribute))


@sibling
def test_an_overlay_entry_that_is_not_an_object_is_refused(inputs: Inputs) -> None:
    inputs.keys[SUBJECT] = "Header sniff lines"
    inputs.refused("keys." + SUBJECT)


@sibling
def test_an_unknown_or_missing_overlay_section_is_refused(inputs: Inputs) -> None:
    required = generator.OVERLAY_SECTIONS - {"schema", "interface_schema", "about"}
    assert required == {"defaults", "groups", "stage_of_block", "stage_rules", "presets", "run_options", "controls",
                        "keys", "launch", "outputs", "preflight", "progress_block", "live_block",
                        "record_columns", "commands", "import_config", "prompts"}          # V9, V12, L3
    assert set(OVERLAY) == generator.OVERLAY_SECTIONS
    inputs.overlay["extras"] = {}
    inputs.refused("unknown section(s) ['extras']")
    for section in sorted(required):
        doctored = Inputs()
        del doctored.overlay[section]
        doctored.refused("missing section(s) ['{0}']".format(section))
    free_text = Inputs()
    del free_text.overlay["about"]                       # 'about' is for the reader
    assert free_text.build().files() == Inputs().build().files()


@sibling
@pytest.mark.parametrize("path", NOT_FIELDS)
def test_a_key_placed_adapter_or_hidden_needs_its_reason(path: str, inputs: Inputs) -> None:
    place = inputs.keys[path]["place"]
    del inputs.keys[path]["reason"]
    inputs.refused("keys." + path, "place {0!r} needs its 'reason'".format(place))
    blank = Inputs()
    blank.keys[path]["reason"] = "   "
    blank.refused("keys." + path, "needs its 'reason'")


@sibling
def test_adapter_and_hidden_keys_are_never_fields_and_never_written() -> None:
    builder = Inputs().build()
    assert sorted(builder.not_fields) == NOT_FIELDS
    for path in NOT_FIELDS:
        assert builder.not_fields[path] == (OVERLAY["keys"][path]["place"], OVERLAY["keys"][path]["reason"])
        assert path not in builder.entries and all(record["path"] != path for record in builder.ordered)
    retired = [item["path"] for item in interface()["config"]["retired_keys"]]
    assert retired
    console = builder.launch["progress_console"]["path"]            # V2: written by the launch in a console window
    assert console in builder.not_fields and console not in builder.table["never_written"]
    assert builder.table["never_written"] == retired + [path for path in builder.not_fields
                                                       if path not in retired and path != console]
    assert not set(builder.table["never_written"]) & set(builder.entries)


@sibling
@pytest.mark.parametrize("path", BOUND_OVERRIDES)
def test_a_bounds_override_needs_its_reason(path: str, inputs: Inputs) -> None:
    del inputs.keys[path]["bounds"]["reason"]
    inputs.refused("keys." + path, "needs its reason")
    blank = Inputs()
    blank.keys[path]["bounds"]["reason"] = "  "
    blank.refused("keys." + path, "needs its reason")
    other = Inputs()
    other.keys[path]["bounds"]["minimum"] = 0            # {min, max, reason} and nothing else
    other.refused("keys." + path, "{min, max, reason}")


@sibling
@pytest.mark.parametrize("path", TICK_LISTS)
def test_ticks_naming_a_choice_the_interface_does_not_list_are_refused(path: str, inputs: Inputs) -> None:
    assert "no_such_choice" not in ei_key(path)["choices"]
    inputs.keys[path]["ticks"]["no_such_choice"] = {"label": "No such choice"}
    inputs.refused("keys.{0}.ticks".format(path), "'no_such_choice'", "does not list")
    drifted = Inputs()                                   # ... and when the interface drops a choice the overlay labels
    dropped = drifted.ei(path)["choices"].pop()
    assert dropped in OVERLAY["keys"][path]["ticks"]
    drifted.refused("keys.{0}.ticks".format(path), repr(dropped), "does not list")


@sibling
def test_choice_labels_naming_a_choice_the_interface_does_not_list_are_refused(inputs: Inputs) -> None:
    path = "joint_sets.fit_on"
    assert "sometimes" not in ei_key(path)["choices"] and "choice_labels" in OVERLAY["keys"][path]
    inputs.keys[path]["choice_labels"]["sometimes"] = "Sometimes"
    inputs.refused("keys." + path, "choice_labels", "sometimes")


@sibling
def test_a_widget_that_cannot_carry_the_key_is_refused(inputs: Inputs) -> None:
    assert ei_key(SUBJECT)["check"] == "int"
    inputs.keys[SUBJECT]["widget"] = "records"           # a whole number is not a list of rows
    inputs.refused("keys." + SUBJECT, "widget 'records' cannot carry", "'int'")
    unknown = Inputs()
    unknown.keys[SUBJECT]["widget"] = "slider"
    unknown.refused("keys." + SUBJECT, "widget 'slider'")


@sibling
def test_two_fields_cannot_share_a_key_and_none_is_called_preset(inputs: Inputs) -> None:
    taken = field_of("ingest.chunk_rows")
    inputs.keys[SUBJECT]["field"] = taken
    inputs.refused("two fields share the key {0!r}".format(taken))
    virtual = Inputs()
    virtual.keys[SUBJECT]["field"] = "preset"            # the shell's virtual controller (A4)
    virtual.refused("cannot be called 'preset'")
    renamed = Inputs()
    renamed.keys[SUBJECT]["field"] = "header_sniff_lines"
    builder = renamed.build()
    assert record_of(builder, SUBJECT)["key"] == builder.entries[SUBJECT]["field"] == "header_sniff_lines"


@sibling
def test_an_earliest_stage_that_is_not_a_stage_is_refused(inputs: Inputs) -> None:
    stages = interface()["cli"]["stages"]
    assert "07_report" not in stages
    inputs.keys[SUBJECT]["earliest_stage"] = "07_report"
    inputs.refused("keys." + SUBJECT, "'07_report'", "is not a stage")
    block = Inputs()
    block.overlay["stage_of_block"]["ingest"] = "07_report"
    block.refused("'07_report'", "is not a stage")
    control = Inputs()
    control.overlay["controls"]["slope_face"]["earliest_stage"] = "07_report"
    control.refused("controls.slope_face", "'07_report'", "is not a stage")
    for mark in list(stages) + list(generator.STAGE_MARKS):
        good = Inputs()
        good.keys[SUBJECT]["earliest_stage"] = mark
        assert good.build().entries[SUBJECT]["stage"] == mark


@sibling
def test_a_frequently_used_field_needs_its_order() -> None:
    frequent = [(section, name) for section in ("keys", "controls", "run_options")
                for name, entry in OVERLAY[section].items() if entry.get("place") == "frequent"]
    assert {section for section, _name in frequent} == {"keys", "controls", "run_options"}
    for section, name in frequent:
        doctored = Inputs()
        del doctored.overlay[section][name]["order"]
        doctored.refused("{0}.{1}".format(section, name), "needs its 'order'")


# --------------------------------------------------------------------------- #
# Further refusals: controls (the slope face), the reference modes, the exclusion widget
# --------------------------------------------------------------------------- #


@sibling
def test_a_control_writing_a_value_the_interface_refuses_is_refused() -> None:
    fallback, points = ei_key("kinematics.local_face_fallback"), ei_key("sectors.min_local_face_points")
    assert "everywhere" not in fallback["choices"]
    assert points["check"] == "int" and points["range"]["lo"] > 0     # so 0 is below the interface's range
    cases = [(fallback["path"], "everywhere"), (fallback["path"], True),
             (points["path"], 0), (points["path"], 2.5), (points["path"], "many"), (points["path"], True)]
    for path, value in cases:
        doctored = Inputs()
        doctored.overlay["controls"]["slope_face"]["writes"]["global"][path] = value
        doctored.refused("controls.slope_face", "global writes {0} = {1!r}".format(path, value),
                         "which the engine interface refuses")


@sibling
def test_a_control_writing_an_optional_number_the_interface_refuses_is_refused() -> None:
    """The same for an optional number (interface check opt_int / opt_float):
    a value outside its range, or not a number of its kind, is refused. Two
    keys no example config sets and no rule of the overlay gates, so the
    control's own check is the only thing tested; legal values pass."""
    count, radius = ei_key("stereonets.min_clean_points_per_facet"), ei_key("point_density.radius_m")
    assert count["check"] == "opt_int" and count["range"]["integer"] and count["range"]["lo_closed"] is True
    assert radius["check"] == "opt_float" and radius["range"]["lo_closed"] is False
    for key in (count, radius):
        assert key["nullable"] and "visible_when" not in OVERLAY["keys"].get(key["path"], {})
        assert all(config_value(config, key["path"]) is MISSING
                   for config in Inputs().configs.values() if isinstance(config, dict))

    def doctored(path, value) -> Inputs:
        inputs = Inputs()
        control = inputs.overlay["controls"]["slope_face"]
        control["writes"]["global"][path] = value
        control["hides"]["global"].append(path)
        return inputs

    for path, value in ((count["path"], count["range"]["lo"]), (count["path"], None),
                        (radius["path"], radius["range"]["lo"] + 0.5)):
        assert doctored(path, value).build().table["controls"][0]["writes"]["global"][path] == value
    low = count["range"]["lo"]
    for path, value in ((count["path"], low - 1), (count["path"], low + 0.5), (count["path"], "many"),
                        (count["path"], True), (radius["path"], radius["range"]["lo"]), (radius["path"], "wide")):
        doctored(path, value).refused("controls.slope_face", "global writes {0} = {1!r}".format(path, value),
                                      "which the engine interface refuses")


@sibling
def test_a_control_must_hide_the_field_of_every_key_it_writes() -> None:
    written = [(name, choice, path) for name, control in OVERLAY["controls"].items()
               for choice, values in control["writes"].items() for path in values]
    assert written
    for name, choice, path in written:
        doctored = Inputs()
        doctored.overlay["controls"][name]["hides"][choice].remove(path)
        doctored.refused("controls." + name, "writes {0} but does not hide its field".format(path))


@sibling
def test_a_field_a_control_hides_can_have_no_second_controller() -> None:
    hidden = [(name, path) for name, control in OVERLAY["controls"].items()
              for path in sorted({path for paths in control["hides"].values() for path in paths})]
    assert hidden
    for name, path in hidden:
        doctored = Inputs()
        doctored.keys.setdefault(path, {})["visible_when"] = {"preset": "default"}
        doctored.refused("controls." + name, field_of(path), "ONE controller")


@sibling
def test_a_control_needs_its_choices_and_real_fields_to_hide(inputs: Inputs) -> None:
    control = inputs.overlay["controls"]["slope_face"]
    control["default"] = "sideways"
    inputs.refused("controls.slope_face", "'default' among them")
    other = Inputs()
    other.overlay["controls"]["slope_face"]["hides"]["sideways"] = ["sectors.local_face_radius_m"]
    other.refused("controls.slope_face", "a choice that is not offered")
    not_a_field = Inputs()
    not_a_field.overlay["controls"]["slope_face"]["hides"]["global"].append(NOT_FIELDS[0])
    not_a_field.refused("controls.slope_face", NOT_FIELDS[0], NOT_A_FIELD)


@sibling
def test_a_reference_mode_the_interface_examples_do_not_know_is_refused(inputs: Inputs) -> None:
    inputs.keys["orientation.reference"]["modes"]["scanner_position"] = {}
    inputs.refused("keys.orientation.reference", "mode 'scanner_position'", "valid examples")
    drifted = Inputs()                                   # ... and when the interface loses a form the overlay offers
    examples = drifted.ei("orientation.reference")["examples"]
    assert any(example["value"] == "legacy_up" for example in examples["valid"])
    examples["valid"] = [example for example in examples["valid"] if example["value"] != "legacy_up"]
    drifted.refused("keys.orientation.reference", "mode 'legacy_up'", "valid examples")


@sibling
def test_a_reference_mode_must_write_what_the_interface_pairs_with_it() -> None:
    pairs = ei_key("orientation.reference")["choice_with"]
    assert pairs
    for mode, needs in pairs.items():
        for path in needs:
            doctored = Inputs()
            del doctored.keys["orientation.reference"]["modes"][mode]["also_writes"][path]
            doctored.refused("keys.orientation.reference", "pairs {0!r}".format(mode), "the mode must write it")
            wrong = Inputs()
            wrong.keys["orientation.reference"]["modes"][mode]["also_writes"][path] = "yes"
            wrong.refused("mode {0} writes {1} = 'yes'".format(mode, path), "which the engine interface refuses")


@sibling
def test_what_the_exclusion_widget_writes_must_be_a_value_of_the_interface(inputs: Inputs) -> None:
    path = "stereonet.exclude_sets"
    key, entry = ei_key(path), OVERLAY["keys"][path]
    accepted = [example["value"] for example in key["examples"]["valid"]] + [key["default"]]
    assert entry["empty"] in accepted and entry["ask"]["writes"] in accepted
    refused = next(example["value"] for example in key["examples"]["invalid"] if example["value"] not in accepted)
    inputs.keys[path]["empty"] = refused
    inputs.refused("keys." + path, "'empty'", "neither the default nor a valid example")
    asked = Inputs()
    asked.keys[path]["ask"]["writes"] = refused
    asked.refused("keys." + path, "ask.writes", "neither the default nor a valid example")


@sibling
def test_a_rotation_pivot_the_interface_examples_do_not_know_is_refused(inputs: Inputs) -> None:
    path = "orientation.rotation"
    valid = [example["value"] for example in ei_key(path)["examples"]["valid"] if isinstance(example["value"], dict)]
    assert OVERLAY["keys"][path]["pivot"] in [value["pivot"] for value in valid]
    inputs.keys[path]["pivot"] = "origin"
    assert "origin" not in [value["pivot"] for value in valid]
    inputs.refused("keys." + path, "pivot 'origin'", "valid examples")


# --------------------------------------------------------------------------- #
# Further refusals: presence-sensitive keys
# --------------------------------------------------------------------------- #


@sibling
def test_a_presence_sensitive_key_needs_its_presence() -> None:
    """EI's presence_sensitive list: for each key the overlay says 'always'
    or 'when_shown' - no silent third way."""
    sensitive = [path for path, key in ei_keys().items() if key["presence_sensitive"]]
    assert sensitive and not set(sensitive) & set(NOT_FIELDS)
    table = Inputs().build().table["presence_sensitive"]
    assert sorted(table) == sorted(sensitive)
    for path in sensitive:
        assert table[path] == OVERLAY["keys"][path]["presence"]
        without = Inputs()
        del without.keys[path]["presence"]
        without.refused("keys." + path, "presence-sensitive")
        swapped = Inputs()                               # 'always' needs an ungated field, 'when_shown' a gated one
        swapped.keys[path]["presence"] = "when_shown" if table[path] == "always" else "always"
        swapped.refused("keys." + path, "presence-sensitive")
        unknown = Inputs()
        unknown.keys[path]["presence"] = "sometimes"
        unknown.refused("keys." + path, "presence-sensitive")


# --------------------------------------------------------------------------- #
# Further refusals: presets
# --------------------------------------------------------------------------- #


def _set_in_config(config: dict, path: str, value) -> None:
    section, _dot, name = path.rpartition(".")
    if section:
        config.setdefault(section, {})[name] = value
    else:
        config[name] = value


@sibling
def test_a_preset_whose_example_config_sets_a_key_the_form_does_not_write_is_refused() -> None:
    """A key kept out of the form (adapter / hidden), a retired key, a key the
    interface does not have: the form could not send that config."""
    default = OVERLAY["presets"]["default"]
    config = OVERLAY["presets"]["list"][default]["config"]
    retired = interface()["config"]["retired_keys"][0]["path"]
    known = ei_keys()
    for path in NOT_FIELDS + [retired, "edges.no_such_key"]:
        doctored = Inputs()
        _set_in_config(doctored.configs[config], path, known[path]["default"] if path in known else 1)
        doctored.refused("presets." + default, "its example config sets {0},".format(path),
                         "which the form does not write")
    section = Inputs()
    section.configs[config]["no_such_section"] = {"key": 1}
    section.refused("presets." + default, "its example config sets no_such_section,")
    by_hand = Inputs()                                   # the same for what the overlay adds to a config
    by_hand.overlay["presets"]["list"]["working_set"]["set"][NOT_FIELDS[0]] = known[NOT_FIELDS[0]]["default"]
    by_hand.refused("presets.working_set", "sets {0},".format(NOT_FIELDS[0]), "which the form does not write")


@sibling
def test_a_preset_value_the_form_cannot_hold_is_refused() -> None:
    default = OVERLAY["presets"]["default"]
    config = OVERLAY["presets"]["list"][default]["config"]
    friction = ei_key("kinematics.friction_deg")["range"]
    assert friction["hi"] is not None and friction["hi_closed"] is False
    rotation = next(example["value"] for example in ei_key("orientation.rotation")["examples"]["valid"]
                    if isinstance(example["value"], dict) and isinstance(example["value"]["pivot"], list))
    cases = [
        ("kinematics.friction_deg", friction["hi"], "is not a value the field"),       # the open bound itself
        ("joint_sets.k_mode", "sometimes", "is not a value the field"),
        ("joint_sets.methods", ["watson", "dbscan"], "cannot be set in the form"),
        ("orientation.rotation", rotation, "cannot be set in the form"),       # valid for the engine, not in the form
        ("orientation.reference", "up", "cannot be set in the form"),
    ]
    for path, value, why in cases:
        doctored = Inputs()
        _set_in_config(doctored.configs[config], path, value)
        doctored.refused("presets." + default, why)


@sibling
def test_a_preset_whose_example_config_sets_a_key_its_own_preset_hides_is_refused() -> None:
    """A key the form shows under the Audited presets only, set in the Legacy
    example (joint_sets.kappa_precision_deg applies to both modes, so the
    engine takes it there); a Legacy switch set in the Audited example. The
    key's field is hidden under that preset and a hidden field is never
    written: the preset would silently run without a value its example config
    sets. That is a preset whose example config the form cannot send."""
    for preset, path in (("legacy_aug2026", "joint_sets.kappa_precision_deg"), ("audited", "hazard.legacy_mode")):
        doctored = Inputs()
        key = ei_key(path)
        controller, _default, shown_under = doctored.build().table["gates"][field_of(path)]
        assert controller == "preset" and preset not in shown_under
        value = (not key["default"]) if key["check"] == "bool" else key["default"] * 2
        assert value != key["default"] and generator.value_fits(key, value)
        config = OVERLAY["presets"]["list"][preset]["config"]
        assert config_value(doctored.configs[config], path) is MISSING
        _set_in_config(doctored.configs[config], path, value)
        doctored.refused("presets." + preset, "its example config sets {0} = {1!r}".format(path, value),
                         "the field {0} is hidden under that preset".format(field_of(path)))
    # the value its absence means anyway (the engine default) is no departure: accepted
    same = Inputs()
    _set_in_config(same.configs[OVERLAY["presets"]["list"]["audited"]["config"]], "hazard.legacy_mode",
                   ei_key("hazard.legacy_mode")["default"])
    same.build()


@sibling
def test_a_preset_value_that_does_not_come_back_from_the_form_is_refused() -> None:
    """Every value a preset's example config or 'set' gives must come back
    from the form as given (adapter.from_form over the preset's whole form).
    A null on a key the form shows as a number would silently send the
    field's default instead; a text the adapter refuses would stop every run
    of that preset before launch; a list the widget cannot hold is refused
    where it is typed. A legal value passes."""
    friction = ei_key("kinematics.friction_deg")
    lateral = ei_key("kinematics.direct_toppling_lateral_deg")
    assert friction["nullable"] and friction["default"] is None
    assert lateral["range"]["hi"] == 90.0 and lateral["range"]["hi_closed"] is False
    cases = [
        ("kinematics.friction_deg", None, "does not come back from the form"),     # the form shows a number
        ("kinematics.direct_toppling_lateral_deg", 120.0, "the adapter refuses it"),  # outside (0, 90)
        ("edges.clip_percentiles", [1.0, 2.0, 3.0], "cannot be set in the form"),  # not a pair
        ("joint_sets.methods", ["watson", "watson"], "cannot be set in the form"),  # a tick box holds a name once
    ]
    for path, value, why in cases:
        doctored = Inputs()
        doctored.overlay["presets"]["list"]["working_set"]["set"][path] = value
        doctored.refused("presets.working_set", "{0} = {1!r}".format(path, value), why)
    legal = Inputs()
    legal.overlay["presets"]["list"]["working_set"]["set"]["kinematics.direct_toppling_lateral_deg"] = 45.0
    assert legal.build().presets["presets"]["working_set"]["values"][
        field_of("kinematics.direct_toppling_lateral_deg")] == "45"


@sibling
def test_a_field_named_like_the_redo_field_is_refused(inputs: Inputs) -> None:
    """The redo form is the run form plus its own leading field: a key field of
    that name would give the redo form two fields of one name, which the shell
    refuses to load."""
    redo = next(name for name, option in inputs.overlay["run_options"].items() if option.get("action"))
    inputs.keys[SUBJECT]["field"] = redo
    inputs.refused("two fields share the key {0!r}".format(redo))


@sibling
def test_a_redo_field_called_preset_is_refused(inputs: Inputs) -> None:
    """'preset' is the shell's virtual field: the shell refuses an action with
    presets that declares a field of that name, the redo action included."""
    redo = next(name for name, option in inputs.overlay["run_options"].items() if option.get("action"))
    inputs.overlay["run_options"]["preset"] = inputs.overlay["run_options"].pop(redo)
    inputs.refused("a field cannot be called 'preset'")


@sibling
def test_a_preset_the_adapters_own_writers_refuse_or_send_differently_is_refused() -> None:
    """The last check builds every preset with the adapter's real writers
    (adapter.with_table over the table just built). It catches what the
    form-level checks cannot see: a hidden field that is written all the
    same, a reference mode's forced writes, and the rules that look at other
    fields - each of which would otherwise fail or change every run of the
    preset."""
    legacy = OVERLAY["presets"]["list"]["legacy_aug2026"]["config"]
    # the hidden exclusion rows write [-1] under Legacy, not the EI default []
    hidden = Inputs()
    _set_in_config(hidden.configs[legacy], "stereonet.exclude_sets", [])
    hidden.refused("presets.legacy_aug2026", "sets stereonet.exclude_sets = []", "but the preset sends [-1]")
    # legacy_up forces the waiver true
    forced = Inputs()
    _set_in_config(forced.configs[legacy], "orientation.allow_unverified_outward", False)
    forced.refused("presets.legacy_aug2026", "sets orientation.allow_unverified_outward = False",
                   "but the preset sends True")
    # a presence-sensitive key left out is not its default: given at all (even
    # at the default) it stops a default 06, so a preset that drops it changes
    # the run; a null that counts as absent, and a hidden ordinary key at its
    # default, are the same run
    audited = OVERLAY["presets"]["list"]["audited"]["config"]
    window = "hazard.toppling_strike_window_deg"
    assert ei_key(window)["presence_sensitive"] and ei_key(window)["default"] == 30.0
    dropped = Inputs()
    _set_in_config(dropped.configs[audited], window, ei_key(window)["default"])
    dropped.refused("presets.audited", "sets {0} = 30.0".format(window), "but the preset leaves the key out")
    absent = Inputs()
    assert ei_key("hazard.min_chain_length_m")["presence_sensitive"]
    _set_in_config(absent.configs[audited], "hazard.min_chain_length_m", None)
    _set_in_config(absent.configs[audited], "hazard.legacy_mode", False)
    absent.build()
    # rules across fields: every run of the preset would stop before launch
    for path, value, extra in (
            ("orientation.reference", "legacy_up", {}),                 # reproduction only
            ("orientation.reference", {"direction": [0.0, 0.0, 0.0]}, {}),  # the zero vector
            ("joint_sets.downstream_source", "gmm", {"joint_sets.methods": ["watson"]}),  # not ticked
    ):
        doctored = Inputs()
        working = doctored.overlay["presets"]["list"]["working_set"]["set"]
        working.update(extra)
        working[path] = value
        doctored.refused("presets.working_set", "the adapter refuses every run of this preset before launch")
    # the operator's own reference point is not the preset's: a placeholder stands in
    # and it never reaches the presets: the field stays empty in every one
    xyz = adapter._entry("orientation.reference")["fields"]["xyz"]
    assert all(body["values"].get(xyz, "") == "" for body in Inputs().build().presets["presets"].values())


@sibling
def test_the_interface_range_of_a_number_reaches_the_table() -> None:
    """A nullable key shown as a number carries whole-number-ness and its
    interface range (the adapter checks them before launch, as plug 1.3.2 did
    for Fixed K); a number list carries the value a blank field leaves to the
    engine and the range of each element (hazard.friction_sweep_deg)."""
    table = generator.build(*generator.read_inputs()).table
    entries = {entry["path"]: entry for entry in table["entries"]}
    for path, entry in entries.items():
        key = ei_key(path)
        rng = key.get("range") or {}
        expected = [rng.get("lo"), rng.get("lo_closed") is not False, rng.get("hi"), rng.get("hi_closed") is not False]
        if entry.get("nullable_number"):
            assert entry["integer"] is (key["check"] == "opt_int"), path
            assert entry.get("bounds") == (expected if rng.get("applies_to") == "value" else None), path
        if entry["widget"] == "numbers":
            assert entry["blank"] == key["default"], path
            assert entry.get("element_bounds") == (expected if rng.get("applies_to") == "elements" else None), path
    assert entries["joint_sets.fixed_k"]["bounds"][:2] == [1, True]
    assert entries["hazard.friction_sweep_deg"]["element_bounds"] == [0, False, 90, False]


@sibling
def test_the_presets_section_must_hold_together(inputs: Inputs) -> None:
    inputs.overlay["presets"]["default"] = "no_such_preset"
    inputs.refused("presets.default must name one of the presets")
    mode = Inputs()
    mode.overlay["presets"]["list"]["working_set"]["mode"] = "audited"
    mode.refused("preset working_set", "'mode' must be default or legacy")
    config = Inputs()
    config.overlay["presets"]["list"]["working_set"]["config"] = "configs/no_such_example.json"
    config.refused("presets.working_set", "'configs/no_such_example.json' was not read")


# --------------------------------------------------------------------------- #
# Nothing the interface description gives is typed in the overlay
# --------------------------------------------------------------------------- #

GIVEN_BY_THE_INTERFACE = {"default", "choices", "min", "max", "type", "unit"}


def test_no_overlay_entry_types_what_the_interface_gives() -> None:
    """Brief rule 3: no default, choice, range, type or unit by hand - not on
    an entry, and not deeper inside one (a tick box, a sub-field, a mode, the
    'ask' box). The one 'min' / 'max' allowed is a bounds override, which
    carries its reason."""
    assert not GIVEN_BY_THE_INTERFACE & generator.KEY_ATTRS
    for path, entry in OVERLAY["keys"].items():
        assert not GIVEN_BY_THE_INTERFACE & set(entry), path
        assert set(entry) <= generator.KEY_ATTRS, path
        for trail, name in names(entry):
            if len(trail) > 1 and trail[-2] in ("choice_labels", "ticks", "also_writes"):
                continue                                 # names of the interface's choices / keys, not attributes
            if trail[:-1] == ("bounds",) and name in ("min", "max"):
                assert entry["bounds"]["reason"].strip(), path
                continue
            assert name not in GIVEN_BY_THE_INTERFACE, (path, trail)


@sibling
def test_no_overlay_attribute_has_the_name_of_an_interface_attribute() -> None:
    of_the_interface = set().union(*(set(key) for key in ei_keys().values()))
    assert GIVEN_BY_THE_INTERFACE - {"min", "max"} | {"range", "meaning"} <= of_the_interface
    assert not generator.KEY_ATTRS & of_the_interface


def test_the_only_numbers_typed_in_the_overlay() -> None:
    """Orders, the bound overrides (each with its reason), what the
    slope-face control and the exclusion widget write, the three exit codes
    of the launch (each one checked against EI cli.exit) and the five
    thresholds of the pre-flight warnings (V3 item C); session V9: the record
    columns' bounds (the loader's - EI gives none; Mohammad, 2026-11-26: typed
    once, tests/test_geohazard_fields.py runs the loader on both sides of each)
    and the path limit of the pre-flight (the brief's 260 / 250); session L3:
    the live block's poll_ms and rewrite interval (the generator checks both
    against the shell's range, each with its reason)."""
    stray = []
    for trail, value in leaves(OVERLAY):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        if trail[-1] == "order":
            continue
        if trail[0] == "keys" and trail[2:] in (("bounds", "min"), ("bounds", "max")):
            assert OVERLAY["keys"][trail[1]]["bounds"]["reason"].strip(), trail
            continue
        if trail[:3] == ("controls", "slope_face", "writes"):
            continue
        if trail[:2] == ("keys", "stereonet.exclude_sets") and (trail[2] == "empty" or trail[2:4] == ("ask", "writes")):
            continue
        if trail[:2] == ("launch", "exit"):              # V2: checked against EI cli.exit by the generator
            continue
        if trail[:2] == ("preflight", "warnings") and trail[2] in (
                "far_factor", "text_rows", "near_zero_direction", "memory_points", "gmm_points"):
            continue                                     # V3 item C: the brief's thresholds (positive, checked)
        if trail[:2] == ("record_columns", "columns") and trail[3] in ("min", "max"):
            continue                                     # V9: the loader's bounds (decision 1)
        if trail[:2] == ("preflight", "path_limit") and trail[2] in ("limit", "error_at"):
            continue                                     # V9 item 5c: the brief's numbers
        if trail[:2] == ("prompts", "entries") and trail[3] == "answers" and trail[5] == "fields" \
                and trail[7] in ("min", "max", "min_items"):
            continue                                     # V12: a typed field's static bounds (EI: 'two or more ids')
        if trail == ("live_block", "poll_ms") or trail == ("live_block", "every_s"):
            continue                                     # L3: the shell's poll and the rewrite (checked, with reasons)
        stray.append((trail, value))
    assert stray == []


@sibling
def test_type_default_and_choices_of_every_plain_field_are_the_interface_s() -> None:
    """A form default differs from the interface default only where the
    default preset's example config sets the key (choosing the default preset
    then changes nothing in a fresh form)."""
    inputs = Inputs()
    builder = inputs.build()
    example = inputs.configs[OVERLAY["presets"]["list"][OVERLAY["presets"]["default"]]["config"]]
    kinds = {"bool": "bool", "int": "int", "float": "float", "str": "str"}
    plain = [path for path, entry in builder.entries.items()
             if entry["widget"] == "scalar" and not entry.get("nullable_number")]
    assert len(plain) > len(builder.entries) // 2
    for path in plain:
        key, record = ei_key(path), record_of(builder, path)
        assert record["type"] == ("choice" if key["choices"] else kinds[key["check"]]), path
        assert record["choices"] == key["choices"], path
        given = config_value(example, path)
        assert record["default"] == (key["default"] if given is MISSING else given), path
        assert "{0}: {1}".format(path, key["meaning"]).rstrip(".") in record["help"], path


@sibling
def test_every_number_field_has_the_interface_range_or_a_reasoned_override() -> None:
    """G1: the shell's min / max are inclusive. A closed bound is the
    interface's own; an open one sits just inside it (1 for a whole number,
    at most 0.01 for degrees and 0.001 otherwise); no bound where the
    interface has none - unless the overlay overrides it, with its reason."""
    builder = Inputs().build()
    numbers = [record for record in builder.ordered if record["type"] in ("int", "float") and record["path"]]
    assert len(numbers) > 100
    for record in numbers:
        path = record["path"]
        key = ei_key(path)
        rng = key["range"] if key["range"] and key["range"]["applies_to"] == "value" else None
        override = OVERLAY["keys"].get(path, {}).get("bounds", {})
        for name, bound, closed, inside in (("min", "lo", "lo_closed", 1), ("max", "hi", "hi_closed", -1)):
            got, limit = record[name], rng[bound] if rng else None
            if name in override:
                assert got == override[name], (path, name)
            elif limit is None:
                assert got is None, (path, name)
            elif rng[closed]:
                assert got == limit, (path, name)
            else:
                step = (got - limit) * inside
                largest = 1 if rng["integer"] else 0.01 if key["unit"] == "deg" else 0.001
                assert 0 < step <= largest + 1e-12, (path, name, got, limit)
                assert not rng["integer"] or step == 1, (path, name)
        assert record["min"] is None or record["default"] >= record["min"], path
        assert record["max"] is None or record["default"] <= record["max"], path
        if record["type"] == "int":
            assert all(value is None or type(value) is int for value in (record["min"], record["max"])), path


@sibling
def test_every_bounds_override_is_applied_reported_and_explained() -> None:
    builder = Inputs().build()
    assert sorted(item[0] for item in builder.report["bounds"]) == BOUND_OVERRIDES
    for path, before, after, reason in builder.report["bounds"]:
        override, key, record = OVERLAY["keys"][path]["bounds"], ei_key(path), record_of(builder, path)
        assert reason == override["reason"]
        assert before == generator.inclusive_bounds(key, key["default"])      # what the interface alone gives
        assert after == (override.get("min", before[0]), override.get("max", before[1])) != before
        assert (record["min"], record["max"]) == after
        assert "Form limit: " + reason in record["help"], path
        assert reason in builder.report_text()


@sibling
def test_the_form_follows_the_interface_description() -> None:
    """Nothing is typed: change a key in a copy of the interface description
    and its field changes with it."""
    inputs = Inputs()
    example = inputs.configs[OVERLAY["presets"]["list"][OVERLAY["presets"]["default"]]["config"]]
    count, kernel, flag, angle = (inputs.ei(path) for path in (
        "ingest.sniff_lines", "point_density.kernel", "stereonet.save_pdf", "edges.nms_angle_deg"))
    for key in (count, kernel, flag, angle):             # plain keys: no override, not set by the default preset
        assert key["path"] not in BOUND_OVERRIDES and config_value(example, key["path"]) is MISSING
    count.update(default=count["default"] + 1, meaning="A changed sentence",
                 range={"lo": 1, "lo_closed": True, "hi": 1000, "hi_closed": False, "integer": True,
                        "applies_to": "value"})
    kernel["choices"].append("brand_new_kernel")
    kernel["default"] = "brand_new_kernel"
    flag["default"] = not flag["default"]
    angle.update(unit="deg", range={"lo": 0.0, "lo_closed": False, "hi": 90.0, "hi_closed": False,
                                    "integer": False, "applies_to": "value"})
    criteria = inputs.ei("joint_sets.criteria")
    criteria["choices"].insert(1, "new_criterion")
    builder = inputs.build()

    record = record_of(builder, count["path"])
    assert (record["default"], record["min"], record["max"]) == (count["default"], 1, 999)
    assert "ingest.sniff_lines: A changed sentence." in record["help"]
    record = record_of(builder, kernel["path"])
    assert (record["type"], record["choices"], record["default"]) == ("choice", kernel["choices"],
                                                                      "brand_new_kernel")
    assert record_of(builder, flag["path"])["default"] is flag["default"]
    record = record_of(builder, angle["path"])
    assert (record["min"], record["max"]) == (0.01, 89.99)
    ticks = builder.entries["joint_sets.criteria"]["ticks"]
    assert [choice for _field, choice in ticks] == criteria["choices"]        # the pipeline's order
    new = field_named(builder, ticks[1][0])
    assert (new["label"], new["type"], new["default"]) == ("New criterion", "bool", False)


@sibling
def test_every_tick_list_is_the_interface_s_list_in_its_order() -> None:
    builder = Inputs().build()
    lists = [path for path, key in ei_keys().items() if key["check"] == "mode_list"]
    assert sorted(lists) == TICK_LISTS                   # each has its overlay entry (the labels)
    for path in lists:
        key, ticks = ei_key(path), builder.entries[path]["ticks"]
        assert [choice for _field, choice in ticks] == key["choices"], path
        positions = [builder.ordered.index(field_named(builder, field)) for field, _choice in ticks]
        assert positions == list(range(positions[0], positions[0] + len(ticks))), path     # side by side, in order


@sibling
def test_the_report_lists_every_place_the_form_departs_from_the_interface() -> None:
    """--report: the keys that are not fields, with why; every form default
    that is not the interface default, with where it comes from."""
    builder = Inputs().build()
    text = builder.report_text()
    for path in NOT_FIELDS:
        assert "- {0} ({1}): {2}".format(path, *builder.not_fields[path]) in text
    reported = {item[0] for item in builder.report["defaults"]}
    departs = set()
    for path, entry in builder.entries.items():
        key = ei_key(path)
        if entry["widget"] == "scalar":
            if record_of(builder, path)["default"] != key["default"]:
                departs.add(path)
        elif entry["widget"] == "ticks":
            if any(field_named(builder, field)["default"] != (choice in key["default"])
                   for field, choice in entry["ticks"]):
                departs.add(path)
    assert departs and departs <= reported
    for path, field, form, engine, why in builder.report["defaults"]:
        assert engine == ei_key(path)["default"] and why.strip(), path
        assert "- {0} ({1}): form {2}, engine {3} - {4}".format(
            path, field, json.dumps(form), json.dumps(engine), why) in text


# --------------------------------------------------------------------------- #
# Overlay sanity, read independently of the generator's own checks
# --------------------------------------------------------------------------- #


def _rules(overlay: dict) -> list:
    """Every visible_when / when of the overlay, wherever it sits: (trail, rule)."""
    found = []

    def look(node, trail):
        if isinstance(node, dict):
            for name, value in node.items():
                if name in ("visible_when", "when"):
                    found.append((trail + (name,), value))
                look(value, trail + (name,))
        elif isinstance(node, list):
            for index, value in enumerate(node):
                look(value, trail + (index,))

    look(overlay, ())
    return found


def _named_paths(overlay: dict) -> list:
    """(where, path) for every place the overlay names a config key - listed
    here by hand, section by section."""
    found = [("keys", path) for path in overlay["keys"]]
    found += [(".".join(map(str, trail)), rule["path"]) for trail, rule in _rules(overlay) if "path" in rule]
    for path, entry in overlay["keys"].items():
        for mode, spec in entry.get("modes", {}).items():
            found += [("keys.{0}.modes.{1}.also_writes".format(path, mode), also)
                      for also in spec.get("also_writes", {})]
        if "auto" in entry:
            found.append(("keys.{0}.auto.of".format(path), entry["auto"]["of"]))
    for name, control in overlay["controls"].items():
        for choice, values in control.get("writes", {}).items():
            found += [("controls.{0}.writes.{1}".format(name, choice), path) for path in values]
        for choice, paths in control.get("hides", {}).items():
            found += [("controls.{0}.hides.{1}".format(name, choice), path) for path in paths]
    for index, rule in enumerate(overlay["stage_rules"]):
        found += [("stage_rules[{0}].paths".format(index), path) for path in rule["paths"]]
    for name, spec in overlay["presets"]["list"].items():
        found += [("presets.{0}.set".format(name), path) for path in spec.get("set", {})]
    found.append(("launch.progress_console.path", overlay["launch"]["progress_console"]["path"]))
    return found


@sibling
def test_every_path_the_overlay_names_exists_in_the_interface() -> None:
    known = set(ei_keys())
    named = _named_paths(OVERLAY)
    assert len(named) > len(OVERLAY["keys"]) + 40
    assert [(where, path) for where, path in named if path not in known] == []
    # the net: any text of the shape section.key, as a name or as a value, wherever it sits
    body = {section: value for section, value in OVERLAY.items() if section not in NO_CONFIG_PATHS}
    dotted = {name for _trail, name in names(body) if PATH_LIKE.fullmatch(name)}
    dotted |= {value for _trail, value in leaves(body) if isinstance(value, str) and PATH_LIKE.fullmatch(value)}
    assert sorted(dotted - known) == []
    assert dotted <= {path for _where, path in named}    # ... and in no place this test does not list


@sibling
def test_everything_else_the_overlay_names_exists_in_the_interface() -> None:
    """Blocks, stages, command-line arguments, choices, reference forms, the
    presets' example configs."""
    description = interface()
    stages = description["cli"]["stages"]
    blocks = [block["name"] for block in description["config"]["blocks"]]
    arguments = {argument["name"]: argument for argument in description["cli"]["arguments"]}
    keys = ei_keys()

    assert set(OVERLAY["stage_of_block"]) - {"top_level"} <= set(blocks)
    placed = {key["block"] or "top_level" for path, key in keys.items() if path not in NOT_FIELDS}
    assert placed <= set(OVERLAY["stage_of_block"])      # every block that holds a field has its stage

    named_stages = list(OVERLAY["stage_of_block"].values())
    named_stages += [value for trail, value in leaves(OVERLAY) if trail[-1] in ("earliest_stage", "stage")
                     and trail[:2] != ("progress_block", "fields")]          # there 'stage' is a display slot
    assert len(named_stages) > len(OVERLAY["stage_of_block"])
    assert set(named_stages) <= set(stages) | set(generator.STAGE_MARKS)

    for name, option in OVERLAY["run_options"].items():
        if "cli" not in option:                          # V2: the plug's own tick box; V3: 'Settings'
            continue
        assert option["cli"] in arguments, name
        auto = [option["auto"]["value"]] if "auto" in option else []      # V3: the redo option's Auto
        assert "default" not in option or option["default"] in auto + arguments[option["cli"]]["choices"], name

    for path, entry in OVERLAY["keys"].items():
        choices = keys[path]["choices"] or []
        assert set(entry.get("ticks", {})) <= set(choices), path
        assert set(entry.get("choice_labels", {})) <= set(choices), path

    rules = [(trail, rule) for trail, rule in _rules(OVERLAY) if "path" in rule]
    assert rules
    for trail, rule in rules:                            # a rule's values are values of its controller
        key = keys[rule["path"]]
        if "tick" in rule:
            assert rule["tick"] in key["choices"] and rule["in"] == [True], trail
        elif key["check"] == "bool":
            assert rule["in"] and all(type(value) is bool for value in rule["in"]), trail
        else:
            assert rule["in"] and set(rule["in"]) <= set(key["choices"]), trail

    forms = set()
    for example in keys["orientation.reference"]["examples"]["valid"]:
        value = example["value"]
        forms |= set(value) if isinstance(value, dict) else {value} if isinstance(value, str) else set()
    assert set(OVERLAY["keys"]["orientation.reference"]["modes"]) <= forms

    for name, spec in OVERLAY["presets"]["list"].items():
        assert (PIPELINE_DIR / spec["config"]).is_file(), name
        for path, value in spec.get("set", {}).items():
            assert value == "all" and keys[path]["check"] == "mode_list" or generator.value_fits(keys[path], value)


def test_every_field_label_in_the_overlay_has_at_most_28_characters() -> None:
    """Every label of a key, a tick box, a control or a run option (and the
    labels of their choices). The only other 'label' texts of the overlay are
    the presets' names - the shell's preset list, not a field of the form -
    and the 'defaults' rule."""
    labels = [(trail, value) for trail, value in leaves(OVERLAY) if trail[-1] == "label"]
    of_fields = [(trail, value) for trail, value in labels
                 if trail[0] in ("keys", "controls", "run_options", "record_columns")      # V9: the column labels
                 or trail[:2] == ("prompts", "entries")]       # V12: the questions' buttons and their fields
    assert len(of_fields) > len(OVERLAY["keys"]) // 2
    of_choices = [(trail, value) for trail, value in leaves(OVERLAY) if len(trail) > 1 and trail[-2] == "choice_labels"]
    assert {trail[:2] for trail, _value in of_choices} >= {("controls", "slope_face"), ("keys", "joint_sets.fit_on")}
    of_fields += of_choices
    for trail, label in of_fields:
        assert isinstance(label, str) and label.strip() == label and label, trail
        assert len(label) <= generator.MAX_LABEL, (trail, label, len(label))
        assert ": " not in label, (trail, label)         # G3c: no "Section:" prefix
    others = {trail for trail, _value in labels} - {trail for trail, _value in of_fields}
    assert others == {("defaults", "label")} | {("presets", "list", name, "label")
                                                 for name in OVERLAY["presets"]["list"]} \
        | {("outputs", "keys", key, "label") for key in OVERLAY["outputs"]["keys"]} \
        | {("outputs", "adapter_keys", key, "label") for key in OVERLAY["outputs"]["adapter_keys"]} \
        | {("prompts", "evidence", "points", name, "tabs", index, "label")      # V12: evidence tab names
           for name, plan in OVERLAY["prompts"]["evidence"]["points"].items() for index in range(len(plan["tabs"]))}
    # the outputs' labels name results in the shell's list, not fields (40 characters, A9):
    # tests/test_geohazard_results.py


@sibling
def test_every_label_the_generator_derives_fits() -> None:
    builder = Inputs().build()
    derived = builder.report["derived_labels"]
    unlabelled = [path for path in ei_keys()
                  if path in builder.entries and "label" not in OVERLAY["keys"].get(path, {})
                  and builder.entries[path]["widget"] not in ("ticks", "reference")]
    assert derived and [path for path, _label in derived] == unlabelled
    for path, label in derived:
        assert label == generator.derive_label(ei_key(path)) == record_of(builder, path)["label"], path
        assert 0 < len(label) <= generator.MAX_LABEL, (path, label)
    labels = [record["label"] for record in builder.ordered]
    labels.append(json.loads(builder.files()["params_redo.json"])["fields"][0]["label"])
    assert len(labels) == len(builder.ordered) + 1
    assert all(0 < len(label) <= generator.MAX_LABEL and ": " not in label for label in labels)


# --------------------------------------------------------------------------- #
# The slope-face control: ONE overlay entry, no second copy of its values
# --------------------------------------------------------------------------- #


def test_the_slope_face_control_is_one_overlay_entry() -> None:
    """Brief item 4 / spec 1.3: the entry, as approved."""
    control = OVERLAY["controls"]["slope_face"]
    assert list(OVERLAY["controls"]) == ["slope_face"]
    assert (control["label"], control["choices"], control["default"]) == (
        "Slope face used in the tests", ["local", "global"], "local")
    assert control["writes"] == {"global": {"sectors.min_local_face_points": 1000000000,
                                            "kinematics.local_face_fallback": "global"}}
    assert control["hides"] == {"global": ["sectors.local_face_radius_m", "sectors.min_local_face_points",
                                           "kinematics.local_face_fallback"]}
    assert control["visible_when"] == {"preset": "default"}      # Audited only: nothing under Legacy
    assert control["place"] == "frequent" and control["earliest_stage"] == "05_stereonet"


def test_the_slope_face_values_are_typed_nowhere_else() -> None:
    """1000000000 and 'global' stand in that one entry: not a second time in
    the overlay, and in no source file (the adapter takes them from the table)."""
    overlay = overlay_on_disk()
    control = overlay["controls"].pop("slope_face")
    written = [value for values in control["writes"].values() for value in values.values()]
    assert sorted(map(str, written)) == ["1000000000", "global"]
    elsewhere = [trail for trail, value in list(leaves(overlay)) + list(names(overlay))
                 if any(type(value) is type(item) and value == item for item in written)]
    assert elsewhere == []
    assert OVERLAY_FILE.read_text(encoding="utf-8").count("1000000000") == 1
    sources = sorted(path for path in ENGINE_DIR.rglob("*.py") if "__pycache__" not in path.parts)
    assert {path.name for path in sources} == {"adapter.py", "gen_params.py"}     # V2: progress.py is gone
    for source in sources:
        text = source.read_text(encoding="utf-8")
        assert not re.search(r"1_?000_?000_?000|\b1e\+?0?9\b|10\s*\*\*\s*9", text, flags=re.I), source.name
        assert not re.search(r"""["']global["']""", text), source.name


def test_the_generated_files_carry_the_slope_face_values_once() -> None:
    control = OVERLAY["controls"]["slope_face"]
    table_text = (ENGINE_DIR / "form_table.json").read_text(encoding="utf-8")
    assert table_text.count("1000000000") == 1
    assert json.loads(table_text)["controls"] == [{
        "field": "slope_face", "default": control["default"], "stage": control["earliest_stage"],
        "writes": control["writes"], "hides": control["hides"]}]
    for name in ("params_run.json", "params_redo.json", "presets_run.json"):
        assert "1000000000" not in (ENGINE_DIR / name).read_text(encoding="utf-8"), name


@sibling
def test_the_slope_face_field_gates_and_table_come_from_the_one_entry() -> None:
    control = OVERLAY["controls"]["slope_face"]
    hidden = sorted({path for paths in control["hides"].values() for path in paths})
    base = Inputs().build()
    field = field_named(base, "slope_face")
    assert (field["label"], field["type"], field["choices"], field["default"]) == (
        control["label"], "choice", control["choices"], control["default"])
    assert field["choice_labels"] == [control["choice_labels"][choice] for choice in control["choices"]]
    for path in hidden:                                  # each hidden field is shown under the other choices only
        live = [choice for choice in control["choices"] if path not in control["hides"].get(choice, [])]
        assert record_of(base, path)["visible_when"] == {"field": "slope_face", "in": live}, path

    changed = Inputs()                                   # another number in the entry: the table follows, alone
    writes = changed.overlay["controls"]["slope_face"]["writes"]["global"]
    writes["sectors.min_local_face_points"] -= 1
    files, before = changed.build().files(), base.files()
    assert {name for name in files if files[name] != before[name]} == {"form_table.json"}
    assert json.loads(files["form_table.json"])["controls"][0]["writes"]["global"] == writes

    without = Inputs()                                   # no entry: no field, no gate, no table line
    without.overlay["controls"] = {}
    builder = without.build()
    assert all(record["key"] != "slope_face" for record in builder.ordered)
    assert all(record_of(builder, path)["visible_when"] is None for path in hidden)
    assert builder.table["controls"] == []
    assert all(gate_[0] != "slope_face" for gate_ in builder.table["gates"].values())


@sibling
def test_the_slope_face_values_are_values_the_interface_accepts() -> None:
    for values in OVERLAY["controls"]["slope_face"]["writes"].values():
        for path, value in values.items():
            key = ei_key(path)
            assert generator.value_fits(key, value), path
            if key["choices"]:
                assert value in key["choices"], path
            else:
                assert type(value) is int and value >= key["range"]["lo"] and key["range"]["hi"] is None, path


# --------------------------------------------------------------------------- #
# derive_label, inclusive_bounds, value_fits
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("name, unit, label", [
    ("chain_max_angle_deg", "deg", "Chain max angle (deg)"),
    ("min_sector_len_m", "m", "Min sector len (m)"),
    ("support_memory_budget_mb", "MB", "Support memory budget (MB)"),
    ("heartbeat_s", "s", "Heartbeat (s)"),
    ("edge_band_mult", "x spacing", "Edge band (x s)"),
    ("contact_distance_spacings", "x spacing", "Contact distance (x s)"),
    ("max_bad_rows", "count", "Max bad rows"),
    ("spacing_sample_size", "-", "Spacing sample size"),
    ("angle_degrees", "deg", "Angle degrees"),           # the unit is not the last word: nothing is dropped
    ("deg_margin", "deg", "Deg margin"),
    ("deg", "deg", "Deg"),                               # a one-word name keeps its word
    ("radius_m", None, "Radius m"),                      # no unit given: none guessed
    ("band_mult", "ratio", "Band mult"),
])
def test_derive_label(name: str, unit, label: str) -> None:
    assert generator.derive_label({"key": name, "unit": unit}) == label


def _range(lo, hi, *, lo_closed=True, hi_closed=True, integer=False, applies_to="value") -> dict:
    return {"lo": lo, "lo_closed": lo_closed, "hi": hi, "hi_closed": hi_closed, "integer": integer,
            "applies_to": applies_to}


OPEN_RATIO = {"unit": "ratio", "range": _range(0.0, 1.0, lo_closed=False, hi_closed=False)}


@pytest.mark.parametrize("key, default, expected", [
    pytest.param(OPEN_RATIO, 0.5, (0.001, 0.999), id="open bounds: 0.001 inside"),
    pytest.param({"unit": "deg", "range": _range(0.0, 90.0, lo_closed=False, hi_closed=False)}, 30.0,
                 (0.01, 89.99), id="open bounds in degrees: 0.01 inside"),
    pytest.param(OPEN_RATIO, 1e-06, (1e-06, 0.999999), id="kmeans_tol: the step shrinks until the default fits"),
    pytest.param(OPEN_RATIO, 0.9995, (0.0001, 0.9999), id="a default near the upper open bound"),
    pytest.param(OPEN_RATIO, None, (0.001, 0.999), id="no default: the plain step"),
    pytest.param({"unit": "deg", "range": _range(0.0, 180.0)}, 30.0, (0.0, 180.0), id="closed bounds untouched"),
    pytest.param({"unit": "deg", "range": _range(0.0, 180.0, lo_closed=False)}, 30.0, (0.01, 180.0),
                 id="one open, one closed"),
    pytest.param({"unit": "m", "range": _range(0.0, None, hi_closed=False)}, 1.0, (0.0, None), id="hi null"),
    pytest.param({"unit": "m", "range": _range(0.0, None, lo_closed=False, hi_closed=None)}, 1.0, (0.001, None),
                 id="hi null, lo open"),
    pytest.param({"unit": "ratio", "range": _range(None, 1.0, hi_closed=False)}, 0.5, (None, 0.999), id="lo null"),
    pytest.param({"unit": "count", "range": _range(1, None, hi_closed=False, integer=True)}, 30, (1, None),
                 id="whole number, closed, hi null"),
    pytest.param({"unit": "count", "range": _range(0, 10, lo_closed=False, hi_closed=False, integer=True)}, 5,
                 (1, 9), id="whole number, open bounds: 1 inside"),
    pytest.param({"unit": "count", "range": _range(1.0, 10.0, integer=True)}, 5, (1, 10),
                 id="whole number, closed bounds"),
    pytest.param({"unit": "m", "range": None}, 1.0, (None, None), id="no range"),
    pytest.param({"unit": "m"}, 1.0, (None, None), id="no range attribute"),
    pytest.param({"unit": "deg", "range": _range(0.0, 90.0, applies_to="elements")}, None, (None, None),
                 id="a range of the elements, not of the value"),
])
def test_inclusive_bounds(key: dict, default, expected: tuple) -> None:
    bounds = generator.inclusive_bounds(key, default)
    assert bounds == expected
    if (key.get("range") or {}).get("integer"):
        assert all(bound is None or type(bound) is int for bound in bounds)


@sibling
def test_the_bounds_of_kmeans_tol() -> None:
    """Its default 1e-06 lies nearer to the open bound 0 than the G1 step:
    the step shrinks until the default fits."""
    key = ei_key("joint_sets.kmeans_tol")
    assert key["default"] < 0.001 and key["range"]["lo"] == 0 and key["range"]["lo_closed"] is False
    low, high = generator.inclusive_bounds(key, key["default"])
    assert (low, high) == (1e-06, 0.999999)
    assert key["range"]["lo"] < low <= key["default"] <= high < key["range"]["hi"]
    field = spec_for("run").field(field_of(key["path"]))
    assert (field.min, field.max, field.default) == (low, high, key["default"])


@pytest.mark.parametrize("key, value, fits", [
    ({"check": "bool"}, True, True),
    ({"check": "bool"}, 1, False),
    ({"check": "mode", "choices": ["none", "global"]}, "global", True),
    ({"check": "mode", "choices": ["none", "global"]}, "everywhere", False),
    ({"check": "int", "range": _range(1, None, hi_closed=False, integer=True)}, 1000000000, True),
    ({"check": "int", "range": _range(1, None, hi_closed=False, integer=True)}, 1, True),
    ({"check": "int", "range": _range(1, None, hi_closed=False, integer=True)}, 0, False),
    ({"check": "int", "range": None}, 2.5, False),
    ({"check": "int", "range": None}, True, False),
    ({"check": "float", "range": _range(0.0, 1.0, lo_closed=False)}, 0.0, False),
    ({"check": "float", "range": _range(0.0, 1.0, lo_closed=False)}, 1.0, True),
    ({"check": "float", "range": _range(0.0, 1.0, hi_closed=False)}, 1.0, False),
    ({"check": "float", "range": _range(0.0, 1.0)}, 2, False),
    ({"check": "float", "range": None}, 3, True),
    ({"check": "float", "range": None}, "3", False),
    # an optional number: null (the key is nullable), or a number of its kind within its range
    ({"check": "opt_int", "nullable": True, "range": _range(3, None, hi_closed=False, integer=True)}, None, True),
    ({"check": "opt_int", "nullable": True, "range": _range(3, None, hi_closed=False, integer=True)}, 3, True),
    ({"check": "opt_int", "nullable": True, "range": _range(3, None, hi_closed=False, integer=True)}, 2, False),
    ({"check": "opt_float", "nullable": True, "range": _range(0.0, None, lo_closed=False, hi_closed=None)}, 0.5, True),
    ({"check": "opt_float", "nullable": True, "range": _range(0.0, None, lo_closed=False, hi_closed=None)}, "wide",
     False),
], ids=repr)
def test_value_fits(key: dict, value, fits: bool) -> None:
    assert generator.value_fits(key, value) is fits


# --------------------------------------------------------------------------- #
# V2 (2026-11-23): item 0d, written_under, the launch and the outputs
# --------------------------------------------------------------------------- #

#: one committed overlay entry per REQUIRED pattern, to delete an attribute from
REQUIRED_EXAMPLES = {
    "groups": lambda o: o["groups"],
    "presets": lambda o: o["presets"],
    "presets.list.*": lambda o: o["presets"]["list"]["audited"],
    "run_options.*": lambda o: o["run_options"]["tag"],
    "controls.*": lambda o: o["controls"]["slope_face"],
    "stage_rules[*]": lambda o: o["stage_rules"][0],
    "stage_rules[*].when": lambda o: o["stage_rules"][0]["when"],
    "keys.*.fields.*": lambda o: o["keys"]["orientation.reference"]["fields"]["xyz"],
    "keys.*.ask": lambda o: o["keys"]["stereonet.exclude_sets"]["ask"],
    "keys.*.auto": lambda o: o["keys"]["joint_sets.downstream_source"]["auto"],
    "launch": lambda o: o["launch"],
    "launch.exit": lambda o: o["launch"]["exit"],
    "launch.operator_stops[*]": lambda o: o["launch"]["operator_stops"][0],
    "launch.progress_console": lambda o: o["launch"]["progress_console"],
    "launch.tools.*": lambda o: o["launch"]["tools"]["stereonets"],
    "launch.plug_environment.*": lambda o: o["launch"]["plug_environment"]["PYTHONDONTWRITEBYTECODE"],
    "outputs": lambda o: o["outputs"],
    "outputs.keys.*": lambda o: o["outputs"]["keys"]["facets"],
    "outputs.adapter_keys.*": lambda o: o["outputs"]["adapter_keys"]["stereonets_report"],
    "progress_block": lambda o: o["progress_block"],
    "preflight": lambda o: o["preflight"],
    "preflight.warnings": lambda o: o["preflight"]["warnings"],
    # session V9
    "preflight.path_limit": lambda o: o["preflight"]["path_limit"],
    "record_columns": lambda o: o["record_columns"],
    "record_columns.columns[*]": lambda o: o["record_columns"]["columns"][0],
    "commands": lambda o: o["commands"],
    "commands.actions.*": lambda o: o["commands"]["actions"]["run"],
    "import_config": lambda o: o["import_config"],
    "import_config.legacy_switches": lambda o: o["import_config"]["legacy_switches"],
    # session V12
    "prompts": lambda o: o["prompts"],
    "prompts.entries.*": lambda o: o["prompts"]["entries"]["01.mapping_accept"],
    "prompts.entries.*.answers[*]": lambda o: o["prompts"]["entries"]["01.mapping_accept"]["answers"][0],
    "prompts.evidence": lambda o: o["prompts"]["evidence"],
    "prompts.evidence.points.*": lambda o: o["prompts"]["evidence"]["points"]["joint_set_review"],
    # session L3
    "live_block": lambda o: o["live_block"],
}
REQUIRED_CASES = [(pattern, attribute) for pattern, attributes in generator.REQUIRED.items()
                  for attribute in attributes]


def test_every_required_pattern_has_an_example_entry() -> None:
    assert set(REQUIRED_EXAMPLES) == set(generator.REQUIRED)
    for pattern, reach in REQUIRED_EXAMPLES.items():
        assert set(generator.REQUIRED[pattern]) <= set(reach(OVERLAY)), pattern


@sibling
@pytest.mark.parametrize("pattern,attribute", REQUIRED_CASES, ids=["{0}:{1}".format(*case) for case in REQUIRED_CASES])
def test_a_missing_required_overlay_attribute_is_a_named_refusal(pattern: str, attribute: str, inputs: Inputs) -> None:
    """V2 item 0d: never a KeyError - the refusal names the entry and the attribute."""
    del REQUIRED_EXAMPLES[pattern](inputs.overlay)[attribute]
    message = inputs.refused("needs {0!r}".format(attribute))
    assert message.startswith("form_overlay.json: "), message


@sibling
@pytest.mark.parametrize("entry", ["presets.list.audited", "run_options.tag", "controls.slope_face",
                                   "outputs.keys.facets", "launch.exit"])
def test_an_overlay_entry_that_must_be_an_object_and_is_not_is_refused(entry: str, inputs: Inputs) -> None:
    section, *rest = entry.split(".")
    parent = inputs.overlay[section]
    for step in rest[:-1]:
        parent = parent[step]
    parent[rest[-1]] = "text"
    inputs.refused("form_overlay.json: {0} must be an object".format(entry))


@sibling
@pytest.mark.parametrize("label", ["", "   ", None, 3], ids=repr)
def test_an_empty_tick_label_is_refused(label, inputs: Inputs) -> None:
    """V2 item 0d: it was silently replaced by a label derived from the choice."""
    inputs.keys["joint_sets.methods"]["ticks"]["watson"]["label"] = label
    inputs.refused("keys.joint_sets.methods.ticks.watson", "an empty tick label is refused")


@sibling
def test_a_tick_without_a_label_still_gets_one_from_its_choice(inputs: Inputs) -> None:
    del inputs.keys["joint_sets.methods"]["ticks"]["gmm"]["label"]
    assert field_named(inputs.build(), tick_field("joint_sets.methods", "gmm"))["label"] == "Gmm"


def test_min_k_is_the_one_key_written_under_one_preset_mode() -> None:
    """V2 item 0a: never written under the Legacy preset (rule X13), its field
    keeps its K-mode rule (the shell gives a field one controller)."""
    assert [(entry["path"], entry["written_under"]) for entry in adapter.ENTRIES if "written_under" in entry] == [
        ("joint_sets.k_min", "default")]
    assert OVERLAY["keys"]["joint_sets.k_min"]["visible_when"] == {"path": "joint_sets.k_mode", "in": ["auto"]}


@sibling
@pytest.mark.parametrize("value", ["legacy_aug2026", "Legacy", "", None, True, ["default"], {"mode": "default"}],
                         ids=repr)
def test_written_under_must_be_a_preset_mode(value, inputs: Inputs) -> None:
    inputs.keys["joint_sets.k_min"]["written_under"] = value
    inputs.refused("keys.joint_sets.k_min", "written_under must be a preset mode")


@sibling
def test_the_launch_comes_from_the_interface() -> None:
    """V2 items 1-3: the module, the flags, -u and PYTHONIOENCODING, the exit
    codes, the crash marker, the progress prefix, the three operator stops,
    the console key, the stereonets tool and what <method> expands over."""
    launch, ei = adapter.LAUNCH, interface()
    arguments = {argument["name"]: argument for argument in ei["cli"]["arguments"]}
    notes = " ".join(ei["environment"]["notes"])
    assert "python -m " + launch["module"] == ei["cli"]["command"]
    assert launch["flags"] == {name: arguments[name]["flags"][0] for name in ("config", "runs_dir", "resume")}
    assert launch["python_flags"] == ["-u"] and "'python -u'" in notes
    assert launch["environment"] == {"PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
    assert "PYTHONIOENCODING" in notes and "PYTHONDONTWRITEBYTECODE" not in notes    # V3 item D1: the plug's own
    assert set(OVERLAY["launch"]["plug_environment"]) == {"PYTHONDONTWRITEBYTECODE"}
    assert launch["exit"] == {"success": 0, "engine_stop": 1, "usage": 2}
    for code in launch["exit"].values():
        assert any(text.startswith("{0}:".format(code)) for text in ei["cli"]["exit"]), code
    assert "a crash contains '{0}'".format(launch["crash_marker"]) in " ".join(ei["cli"]["exit"])
    assert launch["crash_marker"] in [refusal["message"] for refusal in ei["cli"]["refusals"]]
    assert launch["progress_prefix"] == "[progress] "
    assert all(line.startswith(launch["progress_prefix"]) for line in ei["progress"]["line_formats"])
    prompts = {prompt["id"]: prompt for prompt in ei["prompts"]}
    for stop in launch["operator_stops"]:
        effect = next(answer["effect"] for answer in prompts[stop["prompt"]]["answers"]
                      if answer["answer"] == stop["answer"])
        assert "SystemExit '{0}'".format(stop["message"]) in effect, stop
        families = [refusal["family"] for refusal in ei["cli"]["refusals"] if refusal["message"] in stop["message"]]
        assert stop["refusal"] == (families[0] if families else None), stop
    anchors = []
    for prompt in ei["prompts"]:                               # what the relay recognises a question by
        if prompt["anchor"] not in anchors:
            anchors.append(prompt["anchor"])
    assert launch["prompt_anchors"] == anchors and len(anchors) >= 20
    assert [(stop["prompt"], stop["answer"], stop["refusal"]) for stop in launch["operator_stops"]] == [
        ("01.mapping_accept", "q", None), ("02.local_frame_choice", "3", "02_blocked"),
        ("03.adoption_confirmation", "q", "03_joint_sets")]
    console = launch["progress_console"]
    assert console["path"] in ei["progress"]["config_keys"] and console["value"] in ei_key(console["path"])["choices"]
    tool = launch["tools"]["stereonets"]
    rule = next(rule for rule in ei["outputs"]["rules"] if "python -m {0} ".format(tool["module"]) in rule)
    assert tool["folder"] in rule and tool["folder"] in [folder["folder"] for folder in ei["outputs"]["folders"]]
    assert tool["needs"] == ["03_facets", "04_edges"]
    source = launch["method_source"]
    assert "<method> expands over {0} {1}:".format(source["file"], ".".join(source["path"])) in " ".join(
        ei["outputs"]["rules"])


LAUNCH_DOCTORS = {
    "a python flag the notes never ask for": (lambda o: o["launch"]["python_flags"].append("-O"), "launch.python_flags"),
    "a variable the notes never name": (lambda o: o["launch"]["environment"].update(PYTHONUTF8="1"), "launch.environment"),
    "an exit code cli.exit does not have": (lambda o: o["launch"]["exit"].update(usage=3), "launch.exit.usage"),
    "a bool for an exit code": (lambda o: o["launch"]["exit"].update(success=False), "launch.exit.success"),
    "an unknown prompt": (lambda o: o["launch"]["operator_stops"][0].update(prompt="01.no_such"), "launch.operator_stops[0]"),
    "an unknown answer": (lambda o: o["launch"]["operator_stops"][0].update(answer="z"), "launch.operator_stops[0]"),
    "an answer that stops nothing": (lambda o: o["launch"]["operator_stops"][0].update(answer="y"),
                                     "does not stop with a SystemExit"),
    "a console value the key refuses": (lambda o: o["launch"]["progress_console"].update(value="loud"),
                                        "launch.progress_console"),
    "a config key that is not a progress key": (lambda o: o["launch"]["progress_console"].update(path=SUBJECT),
                                                "launch.progress_console"),
    "a tool the rules never name": (lambda o: o["launch"]["tools"]["stereonets"].update(
        module="geohazard_pipeline.tools.nets"), "launch.tools.stereonets"),
    "a folder the tool does not write": (lambda o: o["launch"]["tools"]["stereonets"].update(folder="06_hazard"),
                                         "launch.tools.stereonets"),
    "a need that is no stage": (lambda o: o["launch"]["tools"]["stereonets"].update(needs=["S-1"]),
                                "launch.tools.stereonets"),
    "a list for a stop's prompt": (lambda o: o["launch"]["operator_stops"][0].update(prompt=["01.mapping_accept"]),
                                   "prompt and answer must be texts"),
    "a list for the console path": (lambda o: o["launch"]["progress_console"].update(path=["progress.console"]),
                                    "is not a path (text)"),
}


@sibling
@pytest.mark.parametrize("case", LAUNCH_DOCTORS)
def test_a_launch_value_the_interface_does_not_give_is_refused(case: str, inputs: Inputs) -> None:
    doctor, fragment = LAUNCH_DOCTORS[case]
    doctor(inputs.overlay)
    inputs.refused(fragment)


EI_LAUNCH_DOCTORS = {
    "cli.command is not python -m": (lambda ei: ei["cli"].update(command="geohazard-run"), "cli.command"),
    "cli.exit names no crash marker": (lambda ei: ei["cli"].update(
        exit=[text.replace("a crash contains", "a crash holds") for text in ei["cli"]["exit"]]), "crash marker"),
    "the progress lines share no prefix": (lambda ei: ei["progress"].update(line_formats=["<a> b", "<c> d"]),
                                           "share no prefix"),
    "a prompt without its anchor": (lambda ei: ei["prompts"][3].update(anchor=""), "has no anchor"),
    "the rules do not expand <method>": (lambda ei: ei["outputs"].update(
        rules=[rule.replace("<method> expands over", "<method> is read from") for rule in ei["outputs"]["rules"]]),
        "<method>"),
}


@sibling
@pytest.mark.parametrize("case", EI_LAUNCH_DOCTORS)
def test_an_interface_without_what_the_launch_needs_is_refused(case: str, inputs: Inputs) -> None:
    doctor, fragment = EI_LAUNCH_DOCTORS[case]
    doctor(inputs.interface)
    inputs.refused(fragment)


def _ei_output_paths() -> "dict[str, set]":
    kinds: dict = {}
    for folder in interface()["outputs"]["folders"]:
        for item in folder["files"]:
            kinds.setdefault(item["path"], set()).add(item["kind"])
    return kinds


@sibling
def test_every_interface_output_is_registered_once_or_listed_as_not_registered() -> None:
    kinds = _ei_output_paths()
    registered = [path for spec in adapter.OUTPUTS for path in spec["files"]]
    not_registered = OVERLAY["outputs"]["not_registered"]
    assert len(registered) == len(set(registered))
    assert not set(registered) & set(not_registered)
    assert set(registered) | set(not_registered) == set(kinds)
    assert all(str(reason).strip() for reason in not_registered.values())
    for path in registered:                                   # spec 1.10: never a pdf, an array or progress.json
        assert not path.endswith((".pdf", ".npz", ".npy")) and path != "progress.json", path
    for spec in adapter.OUTPUTS:                              # a point cloud key holds point clouds only
        for path in spec["files"]:
            assert ("point_cloud" in kinds[path]) == (spec["type"] == "pointcloud"), path


def test_the_tables_outputs_are_the_overlays() -> None:
    keys = OVERLAY["outputs"]["keys"]
    assert [spec["key"] for spec in adapter.OUTPUTS] == list(keys)
    for spec in adapter.OUTPUTS:
        given = keys[spec["key"]]
        assert (spec["type"], spec["files"]) == (given["type"], given["files"]), spec["key"]
        assert spec.get("only_when") == given.get("only_when"), spec["key"]
        assert spec.get("skip_on_redo_when_resumed_has") == given.get("skip_on_redo_when_resumed_has"), spec["key"]
        assert spec.get("skip_when_present") == given.get("skip_when_present"), spec["key"]
    assert {spec["type"] for spec in adapter.OUTPUTS} <= set(generator.OUTPUT_TYPES)
    assert generator.OUTPUT_TYPES == ("pointcloud", "table", "figure", "map", "report")   # V2 item 5: as it is


S5 = "05_stereonet/"
OUTPUT_DOCTORS = {
    "an unknown output path": (lambda o: o["outputs"]["keys"]["facets"]["files"].append("03_facets/no_such.csv"),
                               ["outputs.keys.facets", "which the engine interface does not know"]),
    "a path registered twice": (lambda o: o["outputs"]["keys"]["facets"]["files"].append("03_facets/joint_sets.csv"),
                                ["both register 03_facets/joint_sets.csv"]),
    "a .pdf twin": (lambda o: (o["outputs"]["not_registered"].pop(S5 + "stereonet_panels.pdf"),
                               o["outputs"]["keys"]["stereonet_figures"]["files"].append(S5 + "stereonet_panels.pdf")),
                    ["is never registered"]),
    "an internal array": (lambda o: (o["outputs"]["not_registered"].pop("01_ingest/extras.npz"),
                                     o["outputs"]["keys"]["ingest"]["files"].append("01_ingest/extras.npz")),
                          ["is never registered"]),
    "progress.json": (lambda o: (o["outputs"]["not_registered"].pop("progress.json"),
                                 o["outputs"]["keys"]["run_card"]["files"].append("progress.json")),
                      ["is never registered"]),
    "registered and not registered": (lambda o: o["outputs"]["not_registered"].update({"03_facets/facets.csv": "x"}),
                                      ["outputs.not_registered names 03_facets/facets.csv, which outputs.keys.facets"]),
    "an output with no place": (lambda o: o["outputs"]["not_registered"].pop("01_ingest/points_xyz.npy"),
                                ["01_ingest/points_xyz.npy", "neither registered"]),
    "a not-registered entry without its reason": (lambda o: o["outputs"]["not_registered"].update(
        {"progress.json": "  "}), ["progress.json needs its reason"]),
    "an unknown not-registered path": (lambda o: o["outputs"]["not_registered"].update({"03_facets/x.pdf": "y"}),
                                       ["outputs.not_registered", "which the engine interface does not know"]),
    "a cloud under a table": (lambda o: (o["outputs"]["keys"]["edge_clouds"]["files"].remove(S5 + "edges_wedge_feasible.txt"),
                                         o["outputs"]["keys"]["kinematic_tables"]["files"].append(S5 + "edges_wedge_feasible.txt")),
                              ["outputs.keys.kinematic_tables", "point_cloud"]),
    "a table under a cloud": (lambda o: (o["outputs"]["keys"]["hazard_tables"]["files"].remove("06_hazard/nodes.csv"),
                                         o["outputs"]["keys"]["labeled_cloud"]["files"].append("06_hazard/nodes.csv")),
                              ["outputs.keys.labeled_cloud", "a table of the engine interface"]),
    "a type the shell does not have": (lambda o: o["outputs"]["keys"]["facets"].update(type="csv"),
                                       ["outputs.keys.facets", "type 'csv'"]),
    "an unknown output attribute": (lambda o: o["outputs"]["keys"]["facets"].update(tooltip="W5"),
                                    ["outputs.keys.facets", "unknown attribute(s) ['tooltip']"]),
    "an empty file list": (lambda o: o["outputs"]["keys"]["facets"].update(files=[]),
                           ["outputs.keys.facets", "files must be a non-empty list"]),
    "only_when on a CLI option": (lambda o: o["outputs"]["keys"]["labeled_cloud"].update(only_when="batch_yes"),
                                  ["outputs.keys.labeled_cloud", "only_when"]),
    "a skip stage that is no stage": (lambda o: o["outputs"]["keys"]["edge_clouds"].update(
        skip_on_redo_when_resumed_has="07_report"), ["outputs.keys.edge_clouds", "skip_on_redo_when_resumed_has"]),
    "a skip without its reason": (lambda o: o["outputs"]["keys"]["edge_clouds"].pop("reason"),
                                  ["outputs.keys.edge_clouds", "with its reason"]),
    "a skip marker the interface does not list": (lambda o: o["outputs"]["keys"]["dips_export"].update(
        skip_when_present="analysis/stereonets/GONE.json"), ["outputs.keys.dips_export", "skip_when_present"]),
    "a skip marker that is a registered file": (lambda o: o["outputs"]["keys"]["dips_export"].update(
        skip_when_present="03_facets/facets.csv"), ["outputs.keys.dips_export", "skip_when_present"]),
    "a skip marker without its reason": (lambda o: o["outputs"]["keys"]["dips_export"].pop("reason"),
                                         ["outputs.keys.dips_export", "skip_when_present"]),
    "a list among the files": (lambda o: o["outputs"]["keys"]["facets"]["files"].append(["03_facets/facets.csv"]),
                               ["outputs.keys.facets", "is not an output path (text)"]),
    "a list for the skip marker": (lambda o: o["outputs"]["keys"]["dips_export"].update(
        skip_when_present=["analysis/stereonets/FAILED.json"]), ["outputs.keys.dips_export", "skip_when_present"]),
    "a plug option no output names": (lambda o: o["outputs"]["keys"]["labeled_cloud"].pop("only_when"),
                                      ["register_labeled_cloud", "named by no output's only_when"]),
    "a plug option that is no tick box": (lambda o: o["run_options"]["register_labeled_cloud"].update(type="str"),
                                          ["run_options.register_labeled_cloud", "tick box of the plug"]),
}


@sibling
@pytest.mark.parametrize("case", OUTPUT_DOCTORS)
def test_an_output_the_interface_or_the_shell_cannot_carry_is_refused(case: str, inputs: Inputs) -> None:
    doctor, fragments = OUTPUT_DOCTORS[case]
    doctor(inputs.overlay)
    inputs.refused(*fragments)


@sibling
def test_an_interface_output_with_a_placeholder_the_rules_do_not_expand_is_refused(inputs: Inputs) -> None:
    inputs.interface["outputs"]["rules"] = [rule.replace("<mode>", "<grid>")
                                            for rule in inputs.interface["outputs"]["rules"]]
    inputs.refused("06_hazard/map_<mode>_<name>.png", "the placeholder <mode>")   # the first in the outputs' order


def test_the_stereonets_form_has_no_field() -> None:
    assert json.loads((ENGINE_DIR / "params_stereonets.json").read_text(encoding="utf-8")) == {"version": 2, "fields": []}
    assert spec_for("stereonets").keys == ()


# --------------------------------------------------------------------------- #
# Session V6: labels, captions, 'optional', the progress block, the required mark
# --------------------------------------------------------------------------- #

def _keys(o):
    return o["outputs"]["keys"]


def _wording(o):
    return o["outputs"]["wording"]


V6_DOCTORS = {
    "an output without a label": (lambda o: _keys(o)["facets"].pop("label"), ["outputs.keys.facets needs 'label'"]),
    "a label over 40 characters": (lambda o: _keys(o)["facets"].update(label="F" * 41),
                                   ["outputs.keys.facets", "at most 40 characters"]),
    "a label of two lines": (lambda o: _keys(o)["facets"].update(label="Facets\nper set"),
                             ["outputs.keys.facets", "one line"]),
    "a label with spaces around it": (lambda o: _keys(o)["facets"].update(label=" Facets"),
                                      ["outputs.keys.facets", "without surrounding spaces"]),
    "a first that is not a boolean": (lambda o: _keys(o)["facets"].update(first="yes"),
                                      ["outputs.keys.facets", "first must be true or false"]),
    "a typed optional": (lambda o: _keys(o)["run_card"].update(optional=True),
                         ["outputs.keys.run_card", "unknown attribute(s) ['optional']"]),
    "a caption id the wording lacks": (lambda o: _keys(o)["facets"].update(caption={"use": ["W9"]}),
                                       ["outputs.keys.facets.caption.use names ['W9']"]),
    "a caption that is a text": (lambda o: _keys(o)["facets"].update(caption="W5"),
                                 ["outputs.keys.facets.caption must be {use[, w8_dip]}"]),
    "a caption with another attribute": (lambda o: _keys(o)["facets"].update(caption={"use": ["W5"], "text": "x"}),
                                         ["outputs.keys.facets.caption must be {use[, w8_dip]}"]),
    "a rule named twice": (lambda o: _keys(o)["edge_clouds"].update(caption={"use": ["W1", "W1"]}),
                           ["outputs.keys.edge_clouds.caption.use must list wording ids, each once"]),
    "rules out of order": (lambda o: _keys(o)["stereonet_figures"]["caption"].update(use=["W2", "W1", "W3", "W5"]),
                           ["outputs.keys.stereonet_figures.caption.use: the rules come first, in the order W1-W8"]),
    "a sentence before a rule": (lambda o: _keys(o)["joint_sets"]["caption"].update(use=["joint_set_model", "W5"]),
                                 ["outputs.keys.joint_sets.caption.use: the rules come first"]),
    "W8 without its columns": (lambda o: _keys(o)["set_probability"]["caption"].pop("w8_dip"),
                               ["outputs.keys.set_probability.caption: W8 goes with w8_dip"]),
    "columns without W8": (lambda o: _keys(o)["stereonet_figures"]["caption"].update(w8_dip="dip_deg in sectors.csv"),
                           ["outputs.keys.stereonet_figures.caption: W8 goes with w8_dip"]),
    "empty columns": (lambda o: _keys(o)["set_probability"]["caption"].update(w8_dip=" "),
                      ["outputs.keys.set_probability.caption.w8_dip must name the columns"]),
    "a missing rule": (lambda o: _wording(o).pop("W4"), ["outputs.wording.W4 must be a text"]),
    "a rule with spaces around it": (lambda o: _wording(o).update(W5=" kinematic susceptibility, not stability"),
                                     ["outputs.wording.W5 must be a text without surrounding spaces"]),
    "no words to put W8 after": (lambda o: _wording(o).pop("W8_when"), ["outputs.wording.W8_when must be a text"]),
    "a plug sentence without its full stop": (lambda o: _wording(o).update(not_reusable="Not a reusable config file"),
                                              ["outputs.wording.not_reusable", "ends with '.'"]),
    "a wording entry no caption uses": (lambda o: _wording(o).update(spare="An extra sentence."),
                                        ["outputs.wording: spare is used by no output's caption"]),
    "a rule no caption uses": (lambda o: _keys(o)["set_probability"]["caption"].update(use=["W5", "W7", "W8"]),
                               ["outputs.wording: W4 is used by no output's caption"]),
    "an action left out of computed_by_every_run": (lambda o: o["outputs"]["computed_by_every_run"].pop("redo_stage"),
                                                    ["outputs.computed_by_every_run must give the stages of run and "
                                                     "redo_stage"]),
    "computed_by_every_run without its reason": (lambda o: o["outputs"]["computed_by_every_run"].update(reason=""),
                                                 ["outputs.computed_by_every_run", "with its reason"]),
    "computed_by_every_run naming no stage": (lambda o: o["outputs"]["computed_by_every_run"].update(run=["07_report"]),
                                              ["outputs.computed_by_every_run.run must list stages"]),
    "an adapter key the adapter does not write": (lambda o: o["outputs"]["adapter_keys"].update(
        stereonets_record=o["outputs"]["adapter_keys"].pop("stereonets_report")),
        ["outputs.adapter_keys.stereonets_record", "no constant of adapter.py names it"]),
    "an adapter key that outputs.keys registers": (lambda o: o["outputs"]["adapter_keys"].update(
        facets=dict(o["outputs"]["adapter_keys"]["stereonets_report"])), ["outputs.adapter_keys.facets", "outputs.keys"]),
    "an adapter key of a run action": (lambda o: o["outputs"]["adapter_keys"]["stereonets_report"].update(action="run"),
                                       ["outputs.adapter_keys.stereonets_report", "action must name the action"]),
    "an adapter key with a typed optional": (lambda o: o["outputs"]["adapter_keys"]["stereonets_report"].update(
        optional=True), ["outputs.adapter_keys.stereonets_report has unknown attribute(s) ['optional']"]),
    "an adapter key without its label": (lambda o: o["outputs"]["adapter_keys"]["stereonets_report"].pop("label"),
                                         ["outputs.adapter_keys.stereonets_report needs 'label'"]),
}


@sibling
@pytest.mark.parametrize("case", V6_DOCTORS)
def test_a_result_text_the_shell_cannot_show_is_refused(case: str, inputs: Inputs) -> None:
    doctor, fragments = V6_DOCTORS[case]
    doctor(inputs.overlay)
    inputs.refused(*fragments)


@sibling
def test_optional_is_derived_from_the_interface(inputs: Inputs) -> None:
    """A file written whenever its folder is (EI when) makes its output required
    for an action whose every run writes that folder; anything conditional makes
    it optional."""
    def optional(builder, key):
        return next(entry["optional"] for entry in builder.table["outputs"] if entry["key"] == key)

    built = inputs.build()
    assert optional(built, "ingest") == {"run": False, "redo_stage": True}
    assert optional(built, "stage_reports") == {"run": False, "redo_stage": False}   # one of the six always runs
    assert optional(built, "orientation") == {"run": True, "redo_stage": True}
    doctored = Inputs()
    doctored.overlay["outputs"]["computed_by_every_run"]["run"] = []
    assert optional(doctored.build(), "ingest") == {"run": True, "redo_stage": True}
    doctored = Inputs()
    doctored.overlay["outputs"]["computed_by_every_run"]["redo_stage"] = ["04_edges"]
    assert optional(doctored.build(), "edges") == {"run": True, "redo_stage": False}
    doctored = Inputs()
    for folder in doctored.interface["outputs"]["folders"]:
        for item in folder["files"]:
            if item["path"] == "config_used.json":
                item["when"] = {**(item.get("when") or {}), "requires": {"stereonets.enabled": True}}
    assert optional(doctored.build(), "config_used") == {"run": True, "redo_stage": True}
    doctored = Inputs()
    doctored.overlay["outputs"]["keys"]["run_card"].update(skip_when_present="analysis/stereonets/FAILED.json",
                                                           reason="a test")
    assert optional(doctored.build(), "run_card") == {"run": True, "redo_stage": True}


@sibling
def test_a_caption_is_composed_from_the_wording(inputs: Inputs) -> None:
    built = inputs.build()
    caption = next(entry["caption"] for entry in built.table["outputs"] if entry["key"] == "set_probability")
    wording = inputs.overlay["outputs"]["wording"]
    assert caption == " ".join([
        generator.Builder.rule_sentence(wording["W4"]), generator.Builder.rule_sentence(wording["W5"]),
        generator.Builder.rule_sentence(wording["W7"]),
        "When the overhang tolerance is above 0: " + wording["W8"] + " (face_dip and face_dipdir in set_probability.csv)."])
    inputs.overlay["outputs"]["wording"]["W5"] = "kinematic susceptibility only"      # typed once: every caption follows
    rebuilt = inputs.build()
    assert all("Kinematic susceptibility only." in entry["caption"] for entry in rebuilt.table["outputs"]
               if "W5" in inputs.overlay["outputs"]["keys"][entry["key"]].get("caption", {}).get("use", []))


PROGRESS_DOCTORS = {
    "a slot the shell lacks": (lambda o: o["progress_block"]["fields"].update(percent="fraction"),
                               ["progress_block.fields: ['percent'] is not a display slot of the shell"]),
    "a key the progress file lacks": (lambda o: o["progress_block"]["fields"].update(step="activity"),
                                      ["progress_block.fields: ['activity'] is not a key of the engine's progress file"]),
    "a key mapped twice": (lambda o: o["progress_block"]["fields"].update(detail="task"),
                           ["progress_block.fields: a key of the progress file is mapped twice"]),
    "no state slot": (lambda o: o["progress_block"]["fields"].pop("state"),
                      ["progress_block.fields must map the slot 'state'"]),
    "a state the engine never writes": (lambda o: o["progress_block"].update(terminal=["finished", "done"]),
                                        ["progress_block.terminal must list states of EI progress.states"]),
    "no terminal state": (lambda o: o["progress_block"].update(terminal=[]),
                          ["progress_block.terminal must list states"]),
    "a file two folders down": (lambda o: o["progress_block"].update(file="*/*/progress.json"),
                                ["progress_block.file must be \"*/progress.json\""]),
    "a file in the job folder": (lambda o: o["progress_block"].update(file="progress.json"),
                                 ["progress_block.file must be \"*/progress.json\""]),
    "another file": (lambda o: o["progress_block"].update(file="*/status.json"),
                     ["progress_block.file must be \"*/progress.json\""]),
    "a poll interval (the shell's default stays)": (lambda o: o["progress_block"].update(poll_ms=500),
                                                    ["progress_block has unknown attribute(s) ['poll_ms']"]),
    "the stereonets action": (lambda o: o["progress_block"].update(actions=["run", "stereonets"]),
                              ["progress_block.actions must list actions of"]),
    "progress.file written by the plug": (lambda o: o["keys"]["progress.file"].update(
        place="hidden", reason="a test"), ["progress_block", "the plug must never write it"]),
}


@sibling
@pytest.mark.parametrize("case", PROGRESS_DOCTORS)
def test_a_progress_block_the_engine_does_not_write_is_refused(case: str, inputs: Inputs) -> None:
    doctor, fragments = PROGRESS_DOCTORS[case]
    doctor(inputs.overlay)
    inputs.refused(*fragments)


@sibling
def test_the_progress_block_follows_the_interface(inputs: Inputs) -> None:
    block = inputs.build().table["progress"]["block"]
    assert (block["schema"], block["stages"]) == (inputs.interface["progress"]["schema"],
                                                  inputs.interface["cli"]["stages"])
    inputs.interface["progress"]["keys"] = [key for key in inputs.interface["progress"]["keys"]
                                            if key["name"] != "method"]
    inputs.refused("progress_block.fields: ['method'] is not a key of the engine's progress file")
    renamed = Inputs()
    renamed.interface["progress"]["file"] = "status.json"
    renamed.refused("progress_block.file must be \"*/status.json\"")
    off = Inputs()
    off.ei("progress.file")["default"] = False
    off.refused("its interface default must be true")


REQUIRED_DOCTORS = {
    "a mark on a choice": (lambda o: o["keys"]["orientation.reference"]["fields"]["mode"].update(required=True),
                           ["fields.mode: 'required' is not allowed on a choice field"]),
    "a note without confirm": (lambda o: o["keys"]["orientation.reference"]["fields"]["xyz"].update(required=True),
                               ["fields.xyz: 'required_note' goes with \"required\": \"confirm\" only"]),
    "another value": (lambda o: o["keys"]["orientation.reference"]["fields"]["xyz"].update(required="yes"),
                      ["fields.xyz: 'required' must be true, false or \"confirm\", got 'yes'"]),
    "an empty note": (lambda o: o["keys"]["orientation.reference"]["fields"]["xyz"].update(required_note=" "),
                      ["fields.xyz: 'required_note' must be a non-empty sentence"]),
    "an unknown sub-field attribute": (lambda o: o["keys"]["orientation.reference"]["fields"]["xyz"].update(
        tooltip="x"), ["keys.orientation.reference.fields.xyz has unknown attribute(s) ['tooltip']"]),
}


@sibling
@pytest.mark.parametrize("case", REQUIRED_DOCTORS)
def test_a_required_mark_the_shell_refuses_is_refused(case: str, inputs: Inputs) -> None:
    doctor, fragments = REQUIRED_DOCTORS[case]
    doctor(inputs.overlay)
    inputs.refused(*fragments)


@sibling
def test_the_required_mark_reaches_the_run_form_only(inputs: Inputs) -> None:
    xyz = inputs.overlay["keys"]["orientation.reference"]["fields"]["xyz"]
    xyz.update(required=True)
    xyz.pop("required_note")
    files = inputs.build().files()
    run = json.loads(files["params_run.json"])["fields"]
    redo = json.loads(files["params_redo.json"].decode("utf-8"))["fields"]
    assert [(f["key"], f["required"], "required_note" in f) for f in run if "required" in f] == \
        [("reference_xyz", True, False)]
    assert not [f for f in redo if "required" in f]


V6_REVIEW_DOCTORS = {
    "a caption id that is a list": (lambda o: _keys(o)["facets"].update(caption={"use": [["W1"]]}),
                                    ["outputs.keys.facets.caption.use must list wording ids"]),
    "an action that is a list": (lambda o: o["progress_block"].update(actions=[["run"]]),
                                 ["progress_block.actions must list actions"]),
    "a state that is a list": (lambda o: o["progress_block"].update(terminal=[["finished"]]),
                               ["progress_block.terminal must list states"]),
    "a state that is an object": (lambda o: o["progress_block"].update(terminal=[{"s": 1}]),
                                  ["progress_block.terminal must list states"]),
    "a null terminal_reason": (lambda o: o["progress_block"].update(terminal_reason=None),
                               ["progress_block.terminal must list states", "terminal_reason"]),
    "a null file_reason": (lambda o: o["progress_block"].update(file_reason=None),
                           ["progress_block.file must be", "file_reason"]),
    "a null computed_by_every_run reason": (lambda o: o["outputs"]["computed_by_every_run"].update(reason=None),
                                            ["outputs.computed_by_every_run", "with its reason"]),
    "a null adapter key reason": (lambda o: o["outputs"]["adapter_keys"]["stereonets_report"].update(reason=None),
                                  ["outputs.adapter_keys.stereonets_report needs its reason"]),
}


@sibling
@pytest.mark.parametrize("case", V6_REVIEW_DOCTORS)
def test_a_malformed_v6_entry_is_a_named_refusal(case: str, inputs: Inputs) -> None:
    """Review G1 / G3: never a TypeError, never a null that passes for a reason."""
    doctor, fragments = V6_REVIEW_DOCTORS[case]
    doctor(inputs.overlay)
    inputs.refused(*fragments)


# -- session V9: the generator's new refusals ------------------------------------------------ #

def _column(o, key):
    return next(column for column in o["record_columns"]["columns"] if column["key"] == key)


V9_DOCTORS = {
    "a list on a slot that is not composed": (lambda o: o["progress_block"]["fields"].update(stage=["{stage}"]),
                                              ["fields.stage: only step, sub, detail may give a list of templates"]),
    "an empty list of templates": (lambda o: o["progress_block"]["fields"].update(sub=[]),
                                   ["fields.sub: only step, sub, detail may give a list of templates, and not an empty"]),
    "unbalanced braces": (lambda o: o["progress_block"]["fields"].update(sub=["{method", "K={K}"]),
                          ["template '{method' has unbalanced braces"]),
    "an empty key": (lambda o: o["progress_block"]["fields"].update(sub=["{ }"]), ["has an empty key in braces"]),
    "a template naming no key": (lambda o: o["progress_block"]["fields"].update(sub=["K="]),
                                 ["template 'K=' names no key of the progress file"]),
    "a foreign key in a template": (lambda o: o["progress_block"]["fields"].update(sub=["{method}", "{kappa}"]),
                                    ["['kappa'] is not a key of the engine's progress file"]),
    "a key in two slots": (lambda o: o["progress_block"]["fields"].update(sub=["{method}", "{task}"]),
                           ["a key of the progress file is mapped twice"]),
    "a command of another script": (lambda o: o["commands"]["actions"]["run"].update(
        preflight="{python} other.py preflight --action {action} --params {params_file} --out {run_dir}"),
        ["commands.actions.run.preflight must start with '{python} adapter.py preflight'"]),
    "a command without the form": (lambda o: o["commands"]["actions"]["run"].update(
        preflight="{python} adapter.py preflight --action {action} --out {run_dir}"),
        ["must pass {params_file} as an argument of its own"]),
    "the operator's file in the pre-flight": (lambda o: o["commands"]["actions"]["run"].update(
        preflight="{python} adapter.py preflight --action {action} --params {params_file} --out {run_dir} "
                  "--json {json_file}"), ["{json_file} goes in import_config only"]),
    "one run action without commands": (lambda o: o["commands"]["actions"].pop("redo_stage"),
                                        ["commands.actions must give both run actions"]),
    "a rule the interface lacks": (lambda o: o["import_config"]["legacy_switches"].update(rule="X99"),
                                   ["'X99' is not a rule of the engine interface"]),
    "a subject the rule does not name": (lambda o: o["import_config"]["legacy_switches"].update(
        subject="joint_sets.k_max"), ["rule X24 does not name the subject 'joint_sets.k_max'"]),
    "an unattended key that is no flag": (lambda o: o["import_config"].update(unattended_key="random_seed"),
                                          ["import_config.unattended_key 'random_seed' must be a top-level bool key"]),
    "an error past the limit": (lambda o: o["preflight"]["path_limit"].update(error_at=270),
                                ["preflight.path_limit: limit and error_at are whole numbers"]),
    "ignored requirements that are no object": (lambda o: o["preflight"]["path_limit"].update(
        ignore_requires=["hazard.friction_sweep_deg"]), ["ignore_requires must be an object {EI path: reason}"]),
    "an ignored requirement without its reason": (lambda o: o["preflight"]["path_limit"].update(
        ignore_requires={"hazard.friction_sweep_deg": " "}), ["ignore_requires.hazard.friction_sweep_deg: give the reason"]),
    "a column type the examples refute": (lambda o: _column(o, "dip").update(type="int"),
                                          ["type 'int' does not fit the engine interface's examples"]),
    "a bound that is not a number": (lambda o: _column(o, "dip").update(max="90"), ["'max' must be a finite number"]),
    "an exclusive flag without its bound": (lambda o: _column(o, "id").update(max_exclusive=True),
                                            ["'max_exclusive' must be true or false, and true only with its bound"]),
    "bounds that leave no number": (lambda o: _column(o, "dip").update(min=90, min_exclusive=True),
                                    ["min and max leave no number"]),
    "an optional flag typed (EI decides it)": (lambda o: _column(o, "id").update(optional=True),
                                               ["has unknown attribute(s) ['optional']"]),
    "a column the interface does not name": (lambda o: _column(o, "tolerance_deg").update(key="tolerance"),
                                             ["elements text names the entry keys"]),
    "every redo stage left out": (lambda o: o["run_options"]["redo"].update(
        not_offered=["01_ingest", "02_orientation", "03_facets", "04_edges", "05_stereonet", "06_hazard"]),
        ["'not_offered' leaves no choice"]),
    "not_offered on an option without choices": (lambda o: o["run_options"]["tag"].update(
        not_offered=["x"], not_offered_reason="a test"), ["run_options.tag: 'not_offered' lists choices"]),
    "a stage left out without its reason": (lambda o: o["run_options"]["redo"].pop("not_offered_reason"),
                                            ["'not_offered' lists choices"]),
    "box labels on a scalar": (lambda o: o["keys"]["edges.min_chain_length_m"].update(labels=["m"]),
                               ["'labels' and 'browse' belong to a number_tuple widget"]),
    "box labels on the reference mode": (lambda o: o["keys"]["orientation.reference"]["fields"]["mode"].update(
        browse=True), ["fields.mode: 'labels' and 'browse' belong to the boxes"]),
    "one label for two boxes": (lambda o: o["keys"]["stereonet.face_override_dip_dipdir"].update(labels=["Dip"]),
                                ["a number_tuple needs 'labels', 2 non-empty texts"]),
}


@sibling
@pytest.mark.parametrize("case", V9_DOCTORS)
def test_each_v9_refusal_of_the_generator(case: str, inputs: Inputs) -> None:
    doctor, fragments = V9_DOCTORS[case]
    doctor(inputs.overlay)
    inputs.refused(*fragments)


@sibling
def test_the_interface_decides_the_columns_and_the_boxes(inputs: Inputs) -> None:
    """A float column takes whole-number examples (R10: int only whole numbers,
    float numbers); a vector example of another length is refused."""
    for example in inputs.ei("stereonet.exclude_sets")["examples"]["valid"]:
        for item in example["value"]:
            if isinstance(item, dict) and "tolerance_deg" in item:
                item["tolerance_deg"] = int(item["tolerance_deg"])
    inputs.build()
    tuples = Inputs()
    tuples.ei("stereonet.face_override_dip_dipdir")["examples"]["valid"].append({"value": [65.0, 120.0, 1.0]})
    tuples.refused("valid examples give the lengths [2, 3]; a number_tuple needs one length of 2 or 3")


# --------------------------------------------------------------------------- #
# session L3: the live block (A14) and the stop answers (A15)
# --------------------------------------------------------------------------- #


@sibling
def test_the_live_block_reaches_the_table_as_given(inputs: Inputs) -> None:
    table = inputs.build().table["live"]
    spec = OVERLAY["live_block"]
    assert table == {"actions": spec["actions"], "block": {"file": spec["file"], "poll_ms": spec["poll_ms"]},
                     "every_s": spec["every_s"]}


@sibling
@pytest.mark.parametrize("attribute,value,fragment", [
    ("file", "outputs.json", "not outputs.json"),
    ("file", "OUTPUTS.JSON.", "not outputs.json"),
    ("file", "sub/live.json", "no folder"),
    ("file", "live*.json", "no pattern"),
    ("file", "", "must be the name of a file"),
    ("poll_ms", 999, "from 1000 to 10000"),
    ("poll_ms", 10001, "from 1000 to 10000"),
    ("poll_ms", True, "from 1000 to 10000"),
    ("poll_ms", 2500.0, "from 1000 to 10000"),
    ("every_s", 0, "above 0 and at most poll_ms"),
    ("every_s", 4, "above 0 and at most poll_ms"),
    ("every_s", "2", "above 0 and at most poll_ms"),
    ("every_reason", "  ", "with its every_reason"),
    ("file_reason", "", "with its file_reason"),
    ("actions", ["run", "stereonets"], "must list actions of"),
    ("actions", ["run", "run"], "must list actions of"),
    ("actions", [], "must list actions of"),
], ids=lambda value: repr(value))
def test_a_live_block_the_shell_cannot_use_is_refused(attribute, value, fragment, inputs: Inputs) -> None:
    inputs.overlay["live_block"][attribute] = value
    inputs.refused("live_block", fragment)


@sibling
def test_a_live_block_attribute_the_generator_does_not_know_is_refused(inputs: Inputs) -> None:
    inputs.overlay["live_block"]["poll"] = 1
    inputs.refused("live_block has unknown attribute(s) ['poll']")


def _answer(inputs: Inputs, pid: str, link: str) -> dict:
    return next(item for item in inputs.overlay["prompts"]["entries"][pid]["answers"]
                if link in (item["ei"] if isinstance(item["ei"], list) else [item["ei"]]))


@sibling
@pytest.mark.parametrize("pid,link", [("01.mapping_accept", "q"), ("02.local_frame_choice", "3"),
                                      ("03.adoption_confirmation", "q"), ("04.legacy_normal_radius", "")])
def test_an_answer_that_ends_the_run_without_its_role_is_refused(pid: str, link: str, inputs: Inputs) -> None:
    del _answer(inputs, pid, link)["role"]
    inputs.refused("prompts.entries.{0}.answers".format(pid), "ends the run", "give the answer \"role\": \"stop\"")


@sibling
@pytest.mark.parametrize("pid,link", [("01.mapping_accept", "y"), ("02.crs_las_trust", "n / no"),
                                      ("02.crs_magnitude_confirm", "n / no"), ("05.face_adopt", "dip,dipdir")])
def test_a_role_the_engine_interface_does_not_back_is_refused(pid: str, link: str, inputs: Inputs) -> None:
    _answer(inputs, pid, link)["role"] = "stop"
    inputs.refused("prompts.entries.{0}.answers".format(pid), ".role: the engine interface does not say")


@sibling
def test_a_role_other_than_stop_is_refused(inputs: Inputs) -> None:
    _answer(inputs, "01.mapping_accept", "q")["role"] = "quit"
    inputs.refused("prompts.entries.01.mapping_accept.answers[2].role must be 'stop'")


@sibling
def test_a_button_mixing_a_stop_with_an_answer_that_goes_on_is_refused(inputs: Inputs) -> None:
    """The legacy 04 radius button also sending Enter - which stops the run."""
    answers = inputs.overlay["prompts"]["entries"]["04.legacy_normal_radius"]["answers"]
    answers.remove(_answer(inputs, "04.legacy_normal_radius", ""))
    radius = answers[0]
    radius["ei"] = [radius["ei"] if isinstance(radius["ei"], str) else radius["ei"][0], ""]
    inputs.refused("prompts.entries.04.legacy_normal_radius.answers[0].ei",
                   "mixes EI answers that end the run with others")


@sibling
def test_the_generated_stop_answers_are_the_overlays(inputs: Inputs) -> None:
    built = inputs.build().prompts
    roles = {(entry["id"], answer["label"]) for entry in built["prompts"] for answer in entry.get("answers", [])
             if answer.get("role") == "stop"}
    assert roles == {(pid, item["label"]) for pid, entry in OVERLAY["prompts"]["entries"].items()
                     for item in entry.get("answers", []) if item.get("role") == "stop"}
    assert len(roles) == 4
