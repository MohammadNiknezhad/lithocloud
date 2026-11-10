"""No form label is ever clipped, and no form scrolls sideways (G3c).

Mohammad saw wrapped labels lose their second line on Windows (geohazard run
form: "Method: Watson / mixture", "Reference E N Z (or dx / dy dz)"). The first
wrap test (2974740) passed because the offscreen platform's fallback font is a
fixed 12 px box font that never wraps labels the way Segoe UI does.

So the check runs in a helper process per QT_SCALE_FACTOR
(tests/form_label_probe.py): still headless (offscreen), but with the real
Windows fonts and Segoe UI 9. It builds the real engine panel for every action
with a params file of the four engines at 380, 480, 640 and 900 px. A control
run with plain word-wrapped labels (the pre-G3c behaviour) proves the check
still catches the bug.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtWidgets import QLabel

from lithocloud.core import discover_engines
from lithocloud.ui.param_form import _FormLabel

REPO_ROOT = Path(__file__).resolve().parents[1]
HELPER = Path(__file__).with_name("form_label_probe.py")
SEGOE = Path(r"C:\Windows\Fonts\segoeui.ttf")
SCALES = ("1.0", "1.25", "1.5")
WIDTHS = 4                                          # 380, 480, 640, 900 px in the helper
ENGINES = ("geohazard", "ricp", "tlsphoto", "demo")

needs_segoe = pytest.mark.skipif(
    not SEGOE.is_file(), reason="needs the Windows fonts (Segoe UI) to reproduce the wrapping"
)


def run_probe(scale: str, work: Path, *, control: bool = False) -> dict:
    """One helper process; its own QT_SCALE_FACTOR, never this process's."""
    env = dict(os.environ)
    env.pop("QT_SCALE_FACTOR", None)
    env["QT_QPA_PLATFORM"] = "offscreen"
    argv = [sys.executable, str(HELPER), scale, str(work)] + (["--control"] if control else [])
    done = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=600)
    assert done.returncode == 0, done.stderr[-3000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


def expected_forms() -> int:
    """Every action with a params file of the four engines, plus the helper's
    frozen long-label form, at each width."""
    engines = {e.id: e for e in discover_engines(REPO_ROOT, include_private=True)[0]}
    return WIDTHS * (1 + sum(1 for e in ENGINES for a in engines[e].actions if a.params))


@needs_segoe
@pytest.mark.parametrize("scale", SCALES)
def test_no_form_label_is_clipped_and_no_form_scrolls_sideways(tmp_path: Path, scale: str) -> None:
    result = run_probe(scale, tmp_path)

    assert result["font_family"] == "Segoe UI"            # the real font, not the box font
    assert len(result["forms"]) == expected_forms()
    assert result["multi_line"] > 100                     # labels really wrap: the risky case is present
    assert result["clipped"] == [], result["clipped"][:5]
    assert result["scrollbars"] == []


@needs_segoe
def test_the_check_catches_clipping_with_plain_labels(tmp_path: Path) -> None:
    """Control: the pre-G3c plain word-wrapped label is clipped under the same
    conditions - so the test above can fail, unlike 2974740's."""
    result = run_probe("1.25", tmp_path, control=True)
    assert result["clipped"], "the control run must detect clipped labels"
    clipped_where = {c["where"].split("@")[0] for c in result["clipped"]}
    assert "long-labels" in clipped_where                  # the frozen fixture always clips
    texts = {c["text"] for c in result["clipped"]}
    assert "Method: Watson mixture" in texts                # the label Mohammad reported


def test_every_row_label_is_its_fields_buddy(qtbot) -> None:
    """The QLabel row label keeps the field as its buddy (accessible name,
    mnemonics), as addRow(str, widget) did before G3c."""
    from lithocloud.core import ParamSpec
    from lithocloud.ui.param_form import ParamForm

    spec = ParamSpec.from_dict({"version": 1, "fields": [
        {"key": "a", "label": "A float", "type": "float", "default": 1.0},
        {"key": "b", "label": "A flag", "type": "bool", "default": False},
    ]})
    form = ParamForm(spec)
    qtbot.addWidget(form)
    for key in spec.keys:
        assert form.label_widget(key).buddy() is form.widget(key), key


def test_a_form_label_answers_for_the_width_it_is_drawn_at(qtbot) -> None:
    """QFormLayout draws a row label min(column width, sizeHint width) wide: the
    label's heightForWidth answers for that width, never for a wider one."""
    label = _FormLabel("Method: Watson mixture, the axial mixture of the facet poles")
    label.setWordWrap(True)
    qtbot.addWidget(label)
    hint = label.sizeHint().width()
    assert label.heightForWidth(hint * 4) == QLabel.heightForWidth(label, hint)   # wider column
    for width in (hint, hint - 10, hint // 2):                                     # narrower ones
        assert label.heightForWidth(width) == QLabel.heightForWidth(label, width)
