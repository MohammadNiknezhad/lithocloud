"""core.results (amendment A9, 2026-11-24): an artifact's output slot, the
name and caption it is shown with, and runs with their key results first."""

from __future__ import annotations

from pathlib import Path

import pytest

from conftest import write_manifest
from lithocloud.core import (
    Artifact,
    group_by_run,
    load_manifest,
    output_key,
    output_spec,
    result_entry,
)

LAB_YAML = """\
id: lab
name: Lab
version: "1.0"
actions:
  - id: survey
    label: Survey
    outputs:
      - {key: record, type: report, label: Survey record}
      - {key: figures, type: figure, label: Stereonets, caption: "Lower hemisphere.\\nOne panel per set.", first: true}
      - {key: table, type: table, label: Joint sets, caption: One row per set., first: true}
      - {key: cloud, type: pointcloud, label: Labelled cloud}
      - {key: plain, type: table}
      - {key: scan, type: table, indexed: true, label: Per scan}
      - {key: extra, type: table, optional: true}
run:
  command: "{python} x.py {action} {run_dir}"
"""


@pytest.fixture()
def engines(tmp_path: Path):
    return [load_manifest(write_manifest(tmp_path / "engines" / "lab", LAB_YAML))]


def art(run: str, key: str, created: str = "2026-11-24T10:00:00Z", *, engine: str = "lab",
        action: str = "survey", run_dir: bool = True) -> Artifact:
    return Artifact(
        artifact_id="{0}__{1}".format(run, key),
        type="table",
        files=("x.csv",),
        engine=engine,
        engine_version="1.0",
        action=action,
        created=created,
        run_dir=Path("/ws/runs") / run if run_dir else None,
    )


def test_the_output_key_comes_from_the_id() -> None:
    assert output_key(art("2026-11-24_0910_lab_survey", "table")) == "table"
    assert output_key(art("2026-11-24_0910_lab_survey", "scan12")) == "scan12"
    assert output_key(art("2026-11-24_0910_lab_survey", "table", run_dir=False)) == "table"


def test_the_spec_is_the_manifest_slot(engines) -> None:
    spec = output_spec(art("r1", "table"), engines)
    assert (spec.key, spec.label, spec.caption, spec.first) == ("table", "Joint sets", "One row per set.", True)
    assert output_spec(art("r1", "scan3"), engines).key == "scan"


@pytest.mark.parametrize("artifact", [
    art("r1", "retired"),                          # the output was removed
    art("r1", "table", action="gone"),             # the action was removed
    art("r1", "table", engine="uninstalled"),      # the engine is not installed
])
def test_no_spec_when_the_manifest_no_longer_declares_it(engines, artifact) -> None:
    assert output_spec(artifact, engines) is None
    entry = result_entry(artifact, engines)
    assert entry.title == output_key(artifact)
    assert entry.caption is None and entry.first is False


def test_the_title_is_the_label_or_the_key(engines) -> None:
    assert result_entry(art("r1", "table"), engines).title == "Joint sets"
    assert result_entry(art("r1", "plain"), engines).title == "plain"


def test_an_indexed_label_carries_the_number(engines) -> None:
    """Review RESULTSVIEW-1: 'Per scan' three times could not be told apart."""
    titles = [result_entry(art("r1", key), engines).title for key in ("scan1", "scan2", "scan10")]
    assert titles == ["Per scan 1", "Per scan 2", "Per scan 10"]


def test_key_results_keep_the_manifest_order_not_the_key_order(tmp_path: Path) -> None:
    """Review TESTS-4: in the other fixtures manifest order is also key order."""
    text = (
        'id: lab\nname: Lab\nversion: "1.0"\n'
        "actions:\n  - id: survey\n    label: Survey\n    outputs:\n"
        "      - {key: zeta, type: table, first: true}\n"
        "      - {key: mid, type: table}\n"
        "      - {key: alpha, type: table, first: true}\n"
        "      - {key: beta, type: table}\n"
        'run:\n  command: "{python} x.py {action} {run_dir}"\n'
    )
    engines = [load_manifest(write_manifest(tmp_path / "engines" / "lab", text))]
    (group,) = group_by_run([art("r1", k) for k in ("alpha", "beta", "mid", "zeta")], engines)
    assert [e.key for e in group.key_results] == ["zeta", "alpha"]
    assert [e.key for e in group.other_results] == ["mid", "beta"]


def test_runs_come_newest_first(engines) -> None:
    groups = group_by_run(
        [
            art("2026-11-20_0800_lab_survey", "table", "2026-11-20T08:05:00Z"),
            art("2026-11-24_0910_lab_survey", "table", "2026-11-24T09:15:00Z"),
            art("2026-11-22_1200_lab_survey", "plain", "2026-11-22T12:01:00Z"),
        ],
        engines,
    )
    assert [g.run_name for g in groups] == [
        "2026-11-24_0910_lab_survey", "2026-11-22_1200_lab_survey", "2026-11-20_0800_lab_survey",
    ]


def test_key_results_first_then_the_rest_each_in_manifest_order(engines) -> None:
    run = "2026-11-24_0910_lab_survey"
    keys = ["zzz", "plain", "scan10", "table", "record", "aaa", "scan2", "cloud", "figures"]
    (group,) = group_by_run([art(run, key) for key in keys], engines)
    assert [e.key for e in group.key_results] == ["figures", "table"]
    assert [e.key for e in group.other_results] == [
        "record", "cloud", "plain", "scan2", "scan10", "aaa", "zzz",
    ]
    assert [e.title for e in group.entries][:4] == ["Stereonets", "Joint sets", "Survey record", "Labelled cloud"]
    assert (group.engine, group.engine_version, group.action) == ("lab", "1.0", "survey")


def test_a_run_of_an_engine_not_installed_lists_everything_by_key(engines) -> None:
    run = "2026-11-24_0910_old_survey"
    (group,) = group_by_run([art(run, k, engine="old") for k in ("b", "a")], engines)
    assert group.key_results == ()
    assert [e.key for e in group.other_results] == ["a", "b"]
