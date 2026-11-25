"""Amendment A11 (2026-11-25): the per-action command templates ``preflight``
and ``import_config`` - loading, validation and rendering."""

from __future__ import annotations

from pathlib import Path

import pytest

from lithocloud.core.manifest import (
    COMMAND_KEYS,
    ManifestError,
    load_manifest,
    render_action_argv,
    render_argv,
    template_placeholders,
)

from conftest import write_manifest

#: two actions: 'run' has params and three inputs, 'other' neither params nor
#: the same inputs. EXTRA_RUN / EXTRA_OTHER are replaced by extra keys.
TEMPLATE = """
id: demo
name: Demo
version: "1.0"
actions:
  - id: run
    label: Run
    inputs:
      - {key: cloud, type: pointcloud}
      - {key: mask, type: table, optional: true}
      - {key: many, type: pointcloud, multiple: true}
    params: params_run.json
EXTRA_RUN
  - id: other
    label: Other
    inputs:
      - {key: scan, type: pointcloud}
EXTRA_OTHER
run:
  command: "{python} -m demo {action} --params {params_file} --out {run_dir}"
"""


def manifest(tmp_path: Path, run: str = "", other: str = "") -> Path:
    def block(text: str) -> str:
        return "\n".join("    " + line for line in text.splitlines())

    text = TEMPLATE.replace("EXTRA_RUN", block(run)).replace("EXTRA_OTHER", block(other))
    return write_manifest(tmp_path / "engines" / "demo", text)


def load(tmp_path: Path, run: str = "", other: str = ""):
    return load_manifest(manifest(tmp_path, run, other))


PREFLIGHT = 'preflight: "{python} check.py {action} --params {params_file} --out {run_dir} --in {input:cloud} --mask={input:mask}"'
IMPORT = 'import_config: "{python} check.py import --file {json_file} --out {run_dir}"'


# --------------------------------------------------------------------------- #
# Loading
# --------------------------------------------------------------------------- #


def test_both_keys_are_read_per_action(tmp_path: Path) -> None:
    engine = load(tmp_path, run=PREFLIGHT + "\n" + IMPORT)
    action = engine.action("run")
    assert action.preflight.startswith("{python} check.py {action}")
    assert action.import_config == "{python} check.py import --file {json_file} --out {run_dir}"
    other = engine.action("other")
    assert other.preflight is None and other.import_config is None


def test_each_key_is_optional_and_independent(tmp_path: Path) -> None:
    only_import = load(tmp_path, run=IMPORT).action("run")
    assert only_import.preflight is None and only_import.import_config is not None
    only_check = load(tmp_path, run=PREFLIGHT).action("run")
    assert only_check.preflight is not None and only_check.import_config is None


def test_a_manifest_without_the_keys_loads_as_before(engine_dir: Path) -> None:
    engine = load_manifest(engine_dir)
    assert all(a.preflight is None and a.import_config is None for a in engine.actions)


def test_an_action_without_params_may_have_a_preflight(tmp_path: Path) -> None:
    engine = load(tmp_path, other='preflight: "{python} check.py --in {input:scan} --out {run_dir}"')
    assert engine.action("other").preflight is not None


def test_the_command_keys() -> None:
    assert COMMAND_KEYS == ("preflight", "import_config")


# --------------------------------------------------------------------------- #
# Validation - every refusal names the file, the action and the key
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "run, fragment",
    [
        ('preflight: "{python} check.py {run_dir} {nope}"',
         "action 'run': preflight: unknown placeholder '{nope}' (allowed: {python}, {action}, "
         "{params_file}, {run_dir}, {input:<key>})"),
        ('preflight: "{python} check.py {run_dir} {python:x}"', "preflight: unknown placeholder '{python:x}'"),
        ('preflight: "{python} check.py {run_dir} --file {json_file}"',
         "action 'run': preflight: '{json_file}' is only allowed in import_config"),
        ('import_config: "{python} check.py {run_dir} --params {params_file}"',
         "action 'run': import_config: never uses {json_file}"),
        ('import_config: "{python} check.py {run_dir} {json_file} {bad}"',
         "import_config: unknown placeholder '{bad}' (allowed: {python}, {action}, {params_file}, "
         "{run_dir}, {json_file}, {input:<key>})"),
        ('preflight: "{python} check.py {run_dir} {input:scan}"',
         "action 'run': preflight: {input:scan} names no input of this action (its inputs: cloud, mask, many)"),
        ('preflight: "{python} check.py {run_dir} {input}"', "preflight: '{input}' needs a key"),
        ('preflight: "   "', "action 'run': preflight: the command template is blank"),
        ('preflight: "{python} check.py --params {params_file}"', "preflight: never uses {run_dir}"),
        ('import_config: "{python} check.py {json_file}"', "import_config: never uses {run_dir}"),
    ],
)
def test_a_bad_template_is_refused(tmp_path: Path, run: str, fragment: str) -> None:
    path = manifest(tmp_path, run=run)
    with pytest.raises(ManifestError) as info:
        load_manifest(path)
    assert fragment in str(info.value)
    assert str(path) in str(info.value)


@pytest.mark.parametrize(
    "other, fragment",
    [
        ('preflight: "{python} check.py {params_file} {run_dir}"',
         "action 'other': preflight: uses {params_file} but the action declares no params file"),
        ('import_config: "{python} check.py {json_file} {run_dir}"',
         "action 'other': import_config: the action declares no params file - an import fills the form"),
        ('preflight: "{python} check.py {run_dir} {input:cloud}"',
         "action 'other': preflight: {input:cloud} names no input of this action (its inputs: scan)"),
    ],
)
def test_the_rules_follow_the_action(tmp_path: Path, other: str, fragment: str) -> None:
    with pytest.raises(ManifestError) as info:
        load(tmp_path, other=other)
    assert fragment in str(info.value)


@pytest.mark.parametrize("value", ["3", "''", "[a, b]", "{a: 1}", "null"])
def test_a_template_must_be_a_non_empty_string(tmp_path: Path, value: str) -> None:
    with pytest.raises(ManifestError, match="at actions/0/preflight"):
        load(tmp_path, run="preflight: " + value)


def test_an_action_with_no_inputs_says_none(tmp_path: Path) -> None:
    text = (
        'id: demo\nname: D\nversion: "1"\nactions:\n'
        '  - {id: a, label: A, preflight: "{python} c.py {run_dir} {input:x}"}\n'
        "  - {id: b, label: B, inputs: [{key: x, type: table}]}\n"
        'run: {command: "{python} c.py {input:x}"}\n'
    )
    with pytest.raises(ManifestError, match=r"action 'a': preflight: \{input:x\} names no input of this "
                                            r"action \(its inputs: none\)"):
        load_manifest(write_manifest(tmp_path / "engines" / "demo", text))


def test_json_file_stays_unknown_in_run_command(tmp_path: Path) -> None:
    text = TEMPLATE.replace("EXTRA_RUN", "").replace("EXTRA_OTHER", "").replace(
        "--out {run_dir}\"", "--out {run_dir} --file {json_file}\""
    )
    with pytest.raises(ManifestError, match=r"run.command: unknown placeholder '\{json_file\}'"):
        load_manifest(write_manifest(tmp_path / "engines" / "demo", text))


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #


def test_the_preflight_renders_like_run_command(tmp_path: Path) -> None:
    engine = load(tmp_path, run=PREFLIGHT)
    argv = render_action_argv(
        engine, "run", "preflight",
        python="C:/Program Files/py/python.exe",
        run_dir="C:/my work/.lithocloud/checks/preflight-ab12",
        params_file="C:/my work/.lithocloud/checks/preflight-ab12/params.json",
        inputs={"cloud": "D:/scans/site 1.laz"},
    )
    assert argv == [
        "C:/Program Files/py/python.exe", "check.py", "run",
        "--params", "C:/my work/.lithocloud/checks/preflight-ab12/params.json",
        "--out", "C:/my work/.lithocloud/checks/preflight-ab12",
        "--in", "D:/scans/site 1.laz",
        "--mask=",                                      # an omitted optional, embedded style
    ]


def test_a_multiple_input_gives_one_argument_per_file(tmp_path: Path) -> None:
    engine = load(tmp_path, run='preflight: "{python} c.py {run_dir} {input:many}"')
    argv = render_action_argv(engine, "run", "preflight", python="py", run_dir="out",
                              inputs={"many": ["a b.laz", "c.laz"]})
    assert argv == ["py", "c.py", "out", "a b.laz", "c.laz"]


def test_an_omitted_optional_whole_token_is_dropped(tmp_path: Path) -> None:
    engine = load(tmp_path, run='preflight: "{python} c.py {run_dir} {input:mask}"')
    assert render_action_argv(engine, "run", "preflight", python="py", run_dir="out") == ["py", "c.py", "out"]


def test_a_missing_required_input_is_refused(tmp_path: Path) -> None:
    engine = load(tmp_path, run=PREFLIGHT)
    with pytest.raises(ManifestError, match="demo/run: missing input 'cloud'"):
        render_action_argv(engine, "run", "preflight", python="py", run_dir="out", params_file="p.json")


def test_a_params_file_not_given_names_the_template(tmp_path: Path) -> None:
    engine = load(tmp_path, run=PREFLIGHT)
    with pytest.raises(ManifestError, match=r"demo/run: preflight uses \{params_file\} but no params file"):
        render_action_argv(engine, "run", "preflight", python="py", run_dir="out", inputs={"cloud": "c"})


def test_import_config_gets_the_json_file(tmp_path: Path) -> None:
    engine = load(tmp_path, run=IMPORT)
    argv = render_action_argv(engine, engine.action("run"), "import_config", python="py",
                              run_dir="C:/w/import-1", json_file="C:/my configs/site 1.json")
    assert argv == ["py", "check.py", "import", "--file", "C:/my configs/site 1.json", "--out", "C:/w/import-1"]


def test_import_config_without_a_json_file_is_refused(tmp_path: Path) -> None:
    engine = load(tmp_path, run=IMPORT)
    with pytest.raises(ManifestError, match=r"import_config uses \{json_file\} but no file was given"):
        render_action_argv(engine, "run", "import_config", python="py", run_dir="out")


def test_an_undeclared_template_is_refused(tmp_path: Path) -> None:
    engine = load(tmp_path, run=PREFLIGHT)
    with pytest.raises(ManifestError, match="demo/run: the action declares no import_config"):
        render_action_argv(engine, "run", "import_config", python="py", run_dir="out", json_file="x")
    with pytest.raises(ValueError, match="key must be one of preflight, import_config"):
        render_action_argv(engine, "run", "command", python="py", run_dir="out")


def test_run_command_renders_exactly_as_before(tmp_path: Path) -> None:
    engine = load(tmp_path, run=PREFLIGHT + "\n" + IMPORT)
    argv = render_argv(engine, "run", python="py", run_dir="r d", params_file="p.json")
    assert argv == ["py", "-m", "demo", "run", "--params", "p.json", "--out", "r d"]
    with pytest.raises(ManifestError, match=r"demo/run: run.command uses \{params_file\} but no params file"):
        render_argv(engine, "run", python="py", run_dir="r")


def test_template_placeholders() -> None:
    assert template_placeholders("{python} x {input:cloud} --p={params_file} {run_dir}{json_file}") == {
        "python", "input:cloud", "params_file", "run_dir", "json_file"
    }
    assert template_placeholders("no placeholders here") == set()


def test_a_multiple_input_inside_a_larger_token_is_refused_at_load(tmp_path: Path) -> None:
    with pytest.raises(ManifestError, match=r"action 'run': preflight: \{input:many\} is a multiple input - "
                                            r"give it its own token, not '--in=\{input:many\}'"):
        load(tmp_path, run='preflight: "{python} c.py {run_dir} --in={input:many}"')
    # a single input embedded is fine, as in run.command
    assert load(tmp_path, run='preflight: "{python} c.py {run_dir} --in={input:cloud}"').action("run").preflight
