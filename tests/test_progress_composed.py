"""Amendment A8 extension (2026-11-25): composed text slots. ``step``, ``sub``
and ``detail`` may give a list of templates instead of one key; a template is
rendered only when every key it names is present and not null, the values
inserted as written, the rendered ones joined by one space. The single-key
form is unchanged."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import write_manifest
from lithocloud.core import ManifestError, ProgressReader, ProgressSpec, load_manifest
from lithocloud.core.progress import ProgressError, read_snapshot, render_templates, template_keys
from lithocloud.ui.progress_display import ProgressDisplay

SUB = ["{method}", "K={K}", "({k_index} of {k_total})"]


def block(**fields) -> dict:
    return {"file": "p.json", "schema": "s-1", "terminal": ["finished"],
            "fields": {"state": "state", "step": "task", **fields}}


def snapshot(tmp_path: Path, spec: ProgressSpec, **values):
    path = tmp_path / "p.json"
    path.write_text(json.dumps({"schema": "s-1", "state": "running", **values}), encoding="utf-8")
    return read_snapshot(path, spec)


# -- the block ------------------------------------------------------------------------- #


def test_a_list_of_templates_is_read_and_written_back() -> None:
    spec = ProgressSpec.from_dict(block(sub=SUB, detail=["start {done} of max {total}"]))
    assert spec.templates("sub") == tuple(SUB) and spec.key("sub") is None
    assert spec.key("step") == "task" and spec.templates("step") is None     # the single-key form
    assert spec.to_dict()["fields"] == {"state": "state", "step": "task", "sub": SUB,
                                        "detail": ["start {done} of max {total}"]}
    assert ProgressSpec.from_dict(spec.to_dict()) == spec


@pytest.mark.parametrize("slot, given, message", [
    ("state", ["{state}"], "'fields': slot 'state' must name one key of the file - only step, sub, detail may be a "
                           "list of templates"),
    ("stage", ["{stage}"], "'fields': slot 'stage' must name one key of the file"),
    ("fraction", ["{fraction}"], "slot 'fraction' must name one key of the file"),
    ("sub", [], "'fields': slot 'sub' must name a key of the file or give a non-empty list of templates"),
    ("sub", ["K="], "'fields': slot 'sub': template 'K=' names no key - put a key of the file in braces, "
                    "e.g. \"K={K}\""),
    ("sub", ["{K"], "'fields': slot 'sub': template '{K' has unbalanced braces"),
    ("sub", ["K}"], "template 'K}' has unbalanced braces"),
    ("sub", ["{{K}}"], "template '{{K}}' has unbalanced braces"),
    ("detail", ["{method}", "{}"], "'fields': slot 'detail': template '{}' has an empty key in braces"),
    ("detail", ["{ }"], "template '{ }' has an empty key in braces"),
    ("step", [3], "'fields': slot 'step': a template must be a non-empty text, got 3"),
    ("step", [""], "a template must be a non-empty text, got ''"),
])
def test_each_bad_template_is_a_manifest_error(tmp_path: Path, slot: str, given, message: str) -> None:
    with pytest.raises(ProgressError) as caught:
        ProgressSpec.from_dict(block(**{slot: given}))
    assert message in str(caught.value)
    folder = tmp_path / "engines" / "e"
    write_manifest(folder, "id: e\nname: E\nversion: '1'\nactions:\n  - id: a\n    label: A\n"
                           "    progress: " + json.dumps(block(**{slot: given})) + "\n"
                           "run: {command: \"{python} x.py\"}\n")
    with pytest.raises(ManifestError) as refused:
        load_manifest(folder)
    assert "engine.yaml: action 'a': progress: 'fields': slot {0!r}".format(slot) in str(refused.value)
    assert message in str(refused.value)


def test_template_keys() -> None:
    assert template_keys("({k_index} of {k_total})") == ("k_index", "k_total")
    assert template_keys("{ method }") == ("method",)                          # spaces around a key are dropped


# -- rendering -------------------------------------------------------------------------- #


def test_every_key_present_renders_every_template(tmp_path: Path) -> None:
    spec = ProgressSpec.from_dict(block(sub=SUB))
    reading = snapshot(tmp_path, spec, task="joint sets", method="watson", K=3, k_index=2, k_total=5)
    assert reading.get("sub") == "watson K=3 (2 of 5)"
    assert reading.get("step") == "joint sets"


def test_a_template_with_a_null_or_missing_key_is_left_out(tmp_path: Path) -> None:
    spec = ProgressSpec.from_dict(block(sub=SUB))
    assert snapshot(tmp_path, spec, method="watson", K=None, k_index=2, k_total=5).get("sub") == "watson (2 of 5)"
    assert snapshot(tmp_path, spec, method="watson", K=3, k_index=2).get("sub") == "watson K=3"   # k_total absent
    assert snapshot(tmp_path, spec, method=None, K=None).get("sub") is None   # nothing rendered: no text


def test_values_are_inserted_as_written() -> None:
    assert render_templates(["f={f}", "{flag}", "{list}", "{text}"],
                            {"f": 0.5, "flag": True, "list": [1, 2], "text": "a  b"}) == 'f=0.5 true [1, 2] a  b'
    assert render_templates(["{a}/{b}"], {"a": 1, "b": 0}) == "1/0"            # 0 is a value, not null


def test_the_single_key_form_keeps_its_value_as_it_is(tmp_path: Path) -> None:
    spec = ProgressSpec.from_dict(block(sub="method", detail="detail"))
    reading = snapshot(tmp_path, spec, method=None, detail=7)
    assert reading.get("sub") is None and reading.get("detail") == 7          # the raw value, as before


def test_the_display_shows_a_composed_sub_after_the_step(qtbot, tmp_path: Path) -> None:
    spec = ProgressSpec.from_dict({**block(sub=SUB, detail=["start {done} of max {total}"]),
                                   "file": "*/p.json"})
    run = tmp_path / "run" / "native"
    run.mkdir(parents=True)
    (run / "p.json").write_text(json.dumps({"schema": "s-1", "state": "running", "task": "joint sets",
                                            "method": "watson", "K": 3, "k_index": 2, "k_total": 5,
                                            "done": 140, "total": 200}), encoding="utf-8")
    display = ProgressDisplay()
    qtbot.addWidget(display)
    display.resize(600, 160)
    display.show()
    display.start(tmp_path / "run", spec)
    assert display.step_label.text() == "joint sets  ·  watson K=3 (2 of 5)"
    assert display.detail_label.text() == "start 140 of max 200"
    assert ProgressReader(tmp_path / "run", spec).poll().get("sub") == "watson K=3 (2 of 5)"
    display.stop()
