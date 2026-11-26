"""Amendment A7 (session V11): the evidence of a prompt panel without Qt -
glob tabs (order, one tab per file, nothing under _evidence/, the limit),
evidence.json (the contract and each refusal), the command's folder, and the
evidence command's argument list."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import write_manifest
from lithocloud.core import load_manifest
from lithocloud.core.engine_check import ContractError
from lithocloud.core.evidence import (
    EVIDENCE_FILE,
    MAX_COMMAND_TABS,
    MAX_TAB_FILES,
    evidence_dir,
    glob_tabs,
    parse_evidence,
    prepare_evidence_dir,
)
from lithocloud.core.manifest import render_prompt_command
from lithocloud.core.prompt_panel import EvidenceSpec


def touch(path: Path, text: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture()
def run_dir(tmp_path: Path) -> Path:
    root = tmp_path / "run"
    for name in ("model/b.png", "model/a.png", "model/Summary.csv", "native/run1/model/deep.csv",
                 "report.json", "_evidence/review/k_table.csv", "_evidence/review/old.png"):
        touch(root / name)
    return root


# --------------------------------------------------------------------------- #
# glob tabs
# --------------------------------------------------------------------------- #


def test_one_tab_per_file_in_the_entrys_order(run_dir: Path) -> None:
    spec = EvidenceSpec(figures=("model/*.png",), tables=("**/*.csv",), records=("*.json",))
    tabs, dropped = glob_tabs(run_dir, spec)
    assert [(t.label, t.source) for t in tabs] == [
        ("model/a.png", "figures"), ("model/b.png", "figures"),
        ("model/Summary.csv", "tables"), ("model/deep.csv", "tables"),
        ("run/report.json", "records"),
    ]
    assert dropped == 0 and all(len(t.files) == 1 and t.files[0].is_absolute() for t in tabs)


def test_nothing_under_evidence_is_listed(run_dir: Path) -> None:
    tabs, _ = glob_tabs(run_dir, EvidenceSpec(tables=("**/*.csv",), figures=("**/*.png",)))
    assert tabs and not any(t.files[0].relative_to(run_dir).parts[0] == "_evidence" for t in tabs)


def test_a_file_is_shown_once_and_never_twice_with_the_commands(run_dir: Path) -> None:
    spec = EvidenceSpec(figures=("model/*.png", "**/a.png"))
    tabs, _ = glob_tabs(run_dir, spec, exclude=[run_dir / "model" / "b.png"])
    assert [t.label for t in tabs] == ["model/a.png"]


def test_the_limit_counts_what_is_not_shown(run_dir: Path) -> None:
    for index in range(5):
        touch(run_dir / "many" / "f{0}.csv".format(index))
    tabs, dropped = glob_tabs(run_dir, EvidenceSpec(tables=("many/*.csv",)), limit=3)
    assert [t.label for t in tabs] == ["many/f0.csv", "many/f1.csv", "many/f2.csv"] and dropped == 2


def test_no_spec_or_no_match_lists_nothing(run_dir: Path, tmp_path: Path) -> None:
    assert glob_tabs(run_dir, None) == ([], 0)
    assert glob_tabs(tmp_path / "absent", EvidenceSpec(tables=("*.csv",))) == ([], 0)


# --------------------------------------------------------------------------- #
# the command's folder and evidence.json
# --------------------------------------------------------------------------- #


def test_the_folder_is_made_and_only_its_old_answer_and_error_removed(tmp_path: Path) -> None:
    folder = evidence_dir(tmp_path, "review")
    assert folder == tmp_path / "_evidence" / "review"
    touch(folder / EVIDENCE_FILE)
    touch(folder / "adapter_error.txt")
    touch(folder / "k_table.csv")
    assert prepare_evidence_dir(tmp_path, "review") == folder
    assert sorted(p.name for p in folder.iterdir()) == ["k_table.csv"]
    assert prepare_evidence_dir(tmp_path, "new").is_dir()


def write_answer(folder: Path, data) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / EVIDENCE_FILE
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return path


def test_a_valid_answer(tmp_path: Path) -> None:
    folder = tmp_path / "_evidence" / "review"
    absolute = str(tmp_path / "model" / "a.png")
    answer = parse_evidence(write_answer(folder, {
        "tabs": [{"label": "Figures", "files": [absolute, "b.png"]}, {"label": "K table", "files": ["k.csv"]}],
        "notes": ["3 sets"]}))
    assert [t.label for t in answer.tabs] == ["Figures", "K table"]
    assert answer.tabs[0].files == (Path(absolute), folder / "b.png") and answer.tabs[0].source == "command"
    assert answer.notes == ("3 sets",)
    assert parse_evidence(write_answer(folder, {})).tabs == ()


@pytest.mark.parametrize(
    "data, expected",
    [
        ([], "evidence.json must hold a JSON object"),
        ({"tab": []}, "unknown key 'tab' (allowed: tabs, notes)"),
        ({"tabs": {}}, "'tabs' must be a list"),
        ({"tabs": ["x"]}, "tabs[0] must be an object"),
        ({"tabs": [{"label": "A", "files": ["a"], "kind": 1}]}, "tabs[0]: unknown key 'kind'"),
        ({"tabs": [{"label": " ", "files": ["a"]}]}, "tabs[0]: 'label' must be a non-blank text"),
        ({"tabs": [{"label": "A", "files": []}]}, "tabs[0] ('A'): 'files' must be a non-empty list"),
        ({"tabs": [{"label": "A", "files": ["a", 3]}]}, "every file is a non-blank path"),
        ({"tabs": [{"label": "A", "files": ["a"] * (MAX_TAB_FILES + 1)}]}, "files - at most {0}".format(MAX_TAB_FILES)),
        ({"tabs": [{"label": "A", "files": ["a"]}] * (MAX_COMMAND_TABS + 1)}, "tabs - at most {0}".format(MAX_COMMAND_TABS)),
        ({"notes": "x"}, "'notes' must be a list of texts"),
        ("{\"tabs\": [", "evidence.json is not valid JSON"),
    ],
)
def test_answer_refusals(tmp_path: Path, data, expected) -> None:
    with pytest.raises(ContractError) as info:
        parse_evidence(write_answer(tmp_path, data))
    assert expected in str(info.value)


def test_a_nul_in_a_path_is_refused_and_never_breaks_the_listing(tmp_path: Path, run_dir: Path) -> None:
    with pytest.raises(ContractError, match="a path holds a NUL character"):
        parse_evidence(write_answer(tmp_path, {"tabs": [{"label": "A", "files": ["a\x00b.png"]}]}))
    tabs, _ = glob_tabs(run_dir, EvidenceSpec(figures=("model/*.png",)), exclude=[Path("a\x00b.png")])
    assert [t.label for t in tabs] == ["model/a.png", "model/b.png"]


def test_no_answer_file(tmp_path: Path) -> None:
    with pytest.raises(ContractError, match="the command wrote no evidence.json"):
        parse_evidence(tmp_path / EVIDENCE_FILE)


# --------------------------------------------------------------------------- #
# the command's argument list
# --------------------------------------------------------------------------- #


def test_the_evidence_command_is_rendered_like_the_run_command(tmp_path: Path) -> None:
    folder = tmp_path / "lab"
    write_manifest(folder, (
        "id: lab\nname: Lab\nversion: \"1\"\nactions:\n"
        "  - id: ask\n    label: Ask\n    interactive: true\n"
        "    inputs:\n      - {key: cloud, type: pointcloud, optional: true}\n    params: p.json\n"
        "run:\n  command: \"{python} x.py --params {params_file} {run_dir}\"\n  cwd: .\n"))
    engine = load_manifest(folder)
    run = tmp_path / "runs" / "my run"
    argv = render_prompt_command(
        engine, engine.action("ask"),
        "{python} adapter.py evidence {prompt_id} --out {evidence_dir} --run {run_dir} "
        "--params {params_file} --cloud={input:cloud}",
        python="py.exe", run_dir=run, params_file=run / "params.json", inputs={"cloud": "C:/d/c.laz"},
        prompt_id="review", evidence_dir=evidence_dir(run, "review"))
    assert argv == ["py.exe", "adapter.py", "evidence", "review", "--out", str(run / "_evidence" / "review"),
                    "--run", str(run), "--params", str(run / "params.json"), "--cloud=C:/d/c.laz"]
    without = render_prompt_command(
        engine, engine.action("ask"), "{python} a.py {evidence_dir} {input:cloud}", python="py", run_dir=run,
        params_file=None, inputs={}, prompt_id="r", evidence_dir=evidence_dir(run, "r"))
    assert without == ["py", "a.py", str(run / "_evidence" / "r")]           # an omitted optional input
