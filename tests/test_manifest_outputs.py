"""Amendment A9 (2026-11-24): an output slot's label, caption, first and optional.

The shell shows the texts beside a result and never interprets them; these
tests pin how engine.yaml declares them and how a bad value is refused.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from conftest import write_manifest
from lithocloud.core import ManifestError, discover_engines, load_manifest
from lithocloud.core.manifest import MAX_OUTPUT_LABEL, IOSpec


def manifest(outputs: str, inputs: str = "") -> str:
    inputs_part = ", inputs: [{0}]".format(inputs) if inputs else ""
    return (
        'id: d\nname: N\nversion: "1.0"\n'
        "actions: [{id: a, label: A" + inputs_part + ", outputs: [" + outputs + "]}]\n"
        "run: {command: x}\n"
    )


def load(tmp_path: Path, outputs: str, inputs: str = ""):
    return load_manifest(write_manifest(tmp_path / "e", manifest(outputs, inputs)))


def refused(tmp_path: Path, outputs: str, inputs: str = "") -> str:
    with pytest.raises(ManifestError) as caught:
        load(tmp_path, outputs, inputs)
    return str(caught.value)


# --------------------------------------------------------------------------- #
# Accepted
# --------------------------------------------------------------------------- #


def test_the_four_keys_are_read_into_the_output_slot(tmp_path: Path) -> None:
    engine = load(
        tmp_path,
        "{key: r, type: table, label: Joint sets, caption: 'One row per set.', "
        "first: true, optional: true}",
    )
    slot = engine.action("a").output("r")
    assert (slot.label, slot.caption, slot.first, slot.optional) == (
        "Joint sets", "One row per set.", True, True,
    )


def test_without_the_keys_an_output_is_as_before(tmp_path: Path) -> None:
    slot = load(tmp_path, "{key: r, type: table}").action("a").output("r")
    assert (slot.label, slot.caption, slot.first, slot.optional) == (None, None, False, False)
    assert slot.to_dict() == {"key": "r", "type": "table"}


def test_to_dict_round_trips_the_keys(tmp_path: Path) -> None:
    slot = load(
        tmp_path, "{key: r, type: figure, label: L, caption: C, first: true, optional: true}"
    ).action("a").output("r")
    assert slot.to_dict() == {
        "key": "r", "type": "figure", "optional": True, "label": "L", "caption": "C",
        "first": True,
    }
    assert IOSpec.from_dict(slot.to_dict()) == slot


def test_a_folded_caption_loses_its_trailing_newline(tmp_path: Path) -> None:
    text = (
        'id: d\nname: N\nversion: "1.0"\n'
        "actions:\n"
        "  - id: a\n"
        "    label: A\n"
        "    outputs:\n"
        "      - key: r\n"
        "        type: table\n"
        "        label: '  Padded label  '\n"
        "        caption: >\n"
        "          How to read it,\n"
        "          over two lines.\n"
        "run: {command: x}\n"
    )
    slot = load_manifest(write_manifest(tmp_path / "e", text)).action("a").output("r")
    assert slot.label == "Padded label"
    assert slot.caption == "How to read it, over two lines."


def test_a_caption_may_be_a_short_paragraph(tmp_path: Path) -> None:
    slot = load(tmp_path, '{key: r, type: table, caption: "First line.\\nSecond line."}')
    assert slot.action("a").output("r").caption == "First line.\nSecond line."


def test_a_label_of_exactly_the_limit_is_accepted(tmp_path: Path) -> None:
    label = "x" * MAX_OUTPUT_LABEL
    slot = load(tmp_path, "{key: r, type: table, label: " + label + "}").action("a").output("r")
    assert MAX_OUTPUT_LABEL == 40
    assert slot.label == label


def test_an_output_may_be_optional(tmp_path: Path) -> None:
    """Until A9 'optional' on an output was refused at load ('may not be
    'multiple' or 'optional''); now it says the engine may not write it."""
    slot = load(tmp_path, "{key: r, type: table, optional: true}").action("a").output("r")
    assert slot.optional is True


def test_an_indexed_output_may_be_optional(tmp_path: Path) -> None:
    slot = load(tmp_path, "{key: r, type: table, indexed: true, optional: true}")
    assert slot.action("a").output("r").optional is True


def test_every_engine_in_the_repo_still_loads(repo_root: Path) -> None:
    """Additive: the manifests of the real engines and of the demo are valid."""
    engines, problems = discover_engines(repo_root, include_private=True)
    assert problems == []
    assert {"demo", "geohazard"} <= {engine.id for engine in engines}


# --------------------------------------------------------------------------- #
# Refused, with a message naming the action and the output
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("value", ["''", "'   '"])
def test_an_empty_label_is_refused(tmp_path: Path, value: str) -> None:
    message = refused(tmp_path, "{key: r, type: table, label: " + value + "}")
    assert "action 'a': output 'r': label must be a non-empty string" in message


@pytest.mark.parametrize("value", ["''", "'  '"])
def test_an_empty_caption_is_refused(tmp_path: Path, value: str) -> None:
    message = refused(tmp_path, "{key: r, type: table, caption: " + value + "}")
    assert "action 'a': output 'r': caption must be a non-empty string" in message


def test_a_label_over_the_limit_is_refused(tmp_path: Path) -> None:
    message = refused(tmp_path, "{key: r, type: table, label: " + "x" * 41 + "}")
    assert "action 'a': output 'r': label is 41 characters long; at most 40" in message
    assert "caption" in message                        # where the explanation goes


@pytest.mark.parametrize("escape", ["\\n", "\\r", "\\L", "\\P", "\\N"])
def test_a_label_on_two_lines_is_refused(tmp_path: Path, escape: str) -> None:
    """\\L is U+2028 in YAML, \\P U+2029, \\N U+0085. \\n, \\r and U+2028
    break a Qt row; the others are refused with them so a label is one line
    by every reading (review MANIFEST-3)."""
    message = refused(tmp_path, '{key: r, type: table, label: "Two' + escape + 'lines"}')
    assert "action 'a': output 'r': label must be one line" in message


@pytest.mark.parametrize("key, value, expected", [
    ("label", "5", "5 is not of type 'string'"),
    ("caption", "[a, b]", "is not of type 'string'"),
    ("first", "'yes'", "'yes' is not of type 'boolean'"),
    ("optional", "'no'", "'no' is not of type 'boolean'"),
    ("first", "1", "1 is not of type 'boolean'"),
])
def test_a_value_of_the_wrong_type_is_refused(
    tmp_path: Path, key: str, value: str, expected: str
) -> None:
    message = refused(tmp_path, "{key: r, type: table, " + key + ": " + value + "}")
    assert "at actions/0/outputs/0/" + key in message
    assert expected in message
    assert "(action 'a', output 'r')" in message        # no counting of positions


def test_the_slot_hint_names_an_input_too(tmp_path: Path) -> None:
    message = refused(tmp_path, "{key: r, type: table}", inputs="{key: c, type: nonsense}")
    assert "(action 'a', input 'c')" in message


@pytest.mark.parametrize("entry", ["label: L", "caption: C", "first: true"])
def test_the_texts_and_first_apply_to_outputs_only(tmp_path: Path, entry: str) -> None:
    message = refused(tmp_path, "{key: r, type: table}", inputs="{key: c, type: table, " + entry + "}")
    name = entry.split(":")[0]
    assert "action 'a': input 'c': '{0}' applies to outputs only".format(name) in message


@pytest.mark.parametrize("key, matches", [
    ("scan1", True), ("scan0042", True), ("scan", False), ("scan\u00b2", False),
    ("scan\u0661", False), ("scan" + "9" * 19, False), ("scanx1", False),
])
def test_an_indexed_slot_takes_ascii_numbers_only(key: str, matches: bool) -> None:
    """Review REG-CORRECTNESS-8: '\u00b2' passed str.isdigit() and broke int()."""
    assert IOSpec(key="scan", type="table", indexed=True).matches(key) is matches


def test_indexed_on_an_input_keeps_its_message(tmp_path: Path) -> None:
    message = refused(tmp_path, "{key: r, type: table}", inputs="{key: c, type: table, indexed: true}")
    assert "input 'c': 'indexed' applies to outputs only" in message
