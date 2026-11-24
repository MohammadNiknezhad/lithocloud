"""The palette holds BRAND.md's colours: this test reads the colour table of
branding/BRAND.md and fails if a value in ui/palette.py ever differs."""

from __future__ import annotations

import re
from pathlib import Path

from lithocloud.ui import palette

BRAND = Path(__file__).resolve().parents[1] / "branding" / "BRAND.md"
ROW = re.compile(r"^\|\s*(?P<role>[^|]+?)\s*\|\s*`(?P<hex>#[0-9A-Fa-f]{6})`\s*\|")


def brand_table() -> dict[str, str]:
    rows = {}
    for line in BRAND.read_text(encoding="utf-8").splitlines():
        match = ROW.match(line)
        if match:
            rows[match.group("role")] = match.group("hex").upper()
    return rows


def test_the_palette_equals_brand_md() -> None:
    table = brand_table()
    assert len(table) == 5, table
    assert {role: value.upper() for role, value in palette.BRAND_COLOURS.items()} == table


def test_the_required_marks_use_the_brand_reds() -> None:
    assert palette.REQUIRED_LABEL == palette.RED_SHADE == "#9C001E"
    assert palette.REQUIRED_BORDER == palette.ETS_RED == "#DE002B"
