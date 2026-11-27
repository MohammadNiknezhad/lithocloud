"""The brand's colours, named once (branding/BRAND.md, "Colour").

Every colour the studio draws with that comes from the brand is taken from
here, never typed at its use. The values are BRAND.md's: one hue - the ÉTS
red - with its tint and shade, plus the ink and the tagline grey.
``tests/test_palette.py`` reads BRAND.md's colour table and fails if a value
here ever differs from it, so the studio does not depend on the branding
folder at run time.

Amendment A15 (2026-11-27): the question panel's three STATE colours -
chosen, proposed, stop - named once here, apart from the brand's (they are
not BRAND.md's, except stop, which is the brand's red shade), with the
colour arithmetic the panel needs: WCAG contrast, a mix of two colours, and
a text colour made readable (at least 4.5 : 1) on a given background. A
tint is always mixed from the window's own background, so the panel reads
on a light and on a dark theme. Plain "#RRGGBB" texts, no Qt.
"""

from __future__ import annotations

from typing import Iterable

__all__ = [
    "BRAND_COLOURS",
    "CHOSEN",
    "ETS_RED",
    "INK",
    "MIN_CONTRAST",
    "PROPOSED",
    "RED_SHADE",
    "RED_TINT",
    "REQUIRED_BORDER",
    "REQUIRED_LABEL",
    "STATE_COLOURS",
    "STOP",
    "TAGLINE_GREY",
    "contrast",
    "luminance",
    "mix",
    "readable",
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

# -- A15: the question panel's state colours (not brand colours) -------------- #

#: the chosen answer: its border, its tint, its tag and the Send button
CHOSEN = "#1F5FA8"
#: the "proposed" tag of the engine's own proposal
PROPOSED = "#2E7D32"
#: a stop answer: its title and its card's border - the brand's red shade
STOP = RED_SHADE
#: name -> start value (a text drawn in one is made readable on its background)
STATE_COLOURS: dict[str, str] = {"chosen": CHOSEN, "proposed": PROPOSED, "stop": STOP}
#: every text on its background, light theme and dark (WCAG AA, normal text)
MIN_CONTRAST = 4.5


def _rgb(colour: str) -> tuple[int, int, int]:
    text = colour.strip().lstrip("#")
    if len(text) != 6:
        raise ValueError("not a #RRGGBB colour: {0!r}".format(colour))
    return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)


def _hex(rgb: Iterable[float]) -> str:
    return "#" + "".join("{0:02X}".format(max(0, min(255, int(round(value))))) for value in rgb)


def mix(colour: str, other: str, amount: float) -> str:
    """*colour* with *amount* (0..1) of *other* mixed in."""
    amount = max(0.0, min(1.0, amount))
    return _hex(a + (b - a) * amount for a, b in zip(_rgb(colour), _rgb(other)))


def luminance(colour: str) -> float:
    """WCAG 2 relative luminance of *colour*."""
    def channel(value: int) -> float:
        c = value / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(value) for value in _rgb(colour))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(colour: str, background: str) -> float:
    """WCAG 2 contrast ratio of two colours (1 to 21)."""
    high, low = sorted((luminance(colour), luminance(background)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def readable(colour: str, backgrounds: "str | Iterable[str]", minimum: float = MIN_CONTRAST) -> str:
    """*colour* as it is when it reaches *minimum* on every background in
    *backgrounds*; else mixed step by step toward white (dark backgrounds)
    or black (light ones) until it does. Pure white or black reaches more
    than 4.5 : 1 on any colour, so a text colour always comes out."""
    grounds = [backgrounds] if isinstance(backgrounds, str) else list(backgrounds)
    darkest = min(grounds, key=luminance)
    lightest = max(grounds, key=luminance)
    # toward the pole that is furthest from every background
    toward_white = contrast("#FFFFFF", lightest) >= contrast("#000000", darkest)
    pole = "#FFFFFF" if toward_white else "#000000"
    for step in range(21):
        candidate = mix(colour, pole, step / 20.0)
        if all(contrast(candidate, ground) >= minimum for ground in grounds):
            return candidate
    return pole
