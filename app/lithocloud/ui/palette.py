"""The brand's colours, named once (branding/BRAND.md, "Colour").

Every colour the studio draws with that comes from the brand is taken from
here, never typed at its use. The values are BRAND.md's: one hue - the ÉTS
red - with its tint and shade, plus the ink and the tagline grey.
``tests/test_palette.py`` reads BRAND.md's colour table and fails if a value
here ever differs from it, so the studio does not depend on the branding
folder at run time.
"""

from __future__ import annotations

__all__ = [
    "BRAND_COLOURS",
    "ETS_RED",
    "INK",
    "RED_SHADE",
    "RED_TINT",
    "REQUIRED_BORDER",
    "REQUIRED_LABEL",
    "TAGLINE_GREY",
]

ETS_RED = "#DE002B"
RED_TINT = "#FF4B66"
RED_SHADE = "#9C001E"
INK = "#1B2430"
TAGLINE_GREY = "#5A6470"

#: BRAND.md's role name -> value, as its colour table lists them.
BRAND_COLOURS: dict[str, str] = {
    "ÉTS red": ETS_RED,
    "Red tint": RED_TINT,
    "Red shade": RED_SHADE,
    "Ink": INK,
    "Tagline grey": TAGLINE_GREY,
}

#: Amendment A13 (2026-11-24): the label of a required field ...
REQUIRED_LABEL = RED_SHADE
#: ... and the 1 px border of its editor while it is empty.
REQUIRED_BORDER = ETS_RED
