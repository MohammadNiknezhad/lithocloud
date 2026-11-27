"""Amendment A15 (session L2): the colours of the question panel - the three
state colours named once in ui/palette.py, apart from the brand's; tints
mixed from the window's own background; every text on its background at
least 4.5 : 1 on a light and on a dark palette; and the panel's widgets
painting with exactly those colours."""

from __future__ import annotations

import pytest
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QVBoxLayout, QWidget

from lithocloud.core import parse_prompts
from lithocloud.ui import palette
from lithocloud.ui.prompt_panel import AnswerPanel
from lithocloud.ui.question_look import question_colours
from lithocloud.ui.question_view import LineAnswerArea

GROUPS = (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive, QPalette.ColorGroup.Disabled)

#: the window, text and box colours of the themes the panel must read on
THEMES = {
    "light (Windows 11)": {"Window": "#F3F3F3", "WindowText": "#000000", "Base": "#FFFFFF", "Text": "#000000"},
    "dark (Windows 11)": {"Window": "#202020", "WindowText": "#FFFFFF", "Base": "#2D2D2D", "Text": "#FFFFFF"},
    "light (Fusion)": {"Window": "#EFEFEF", "WindowText": "#000000", "Base": "#FFFFFF", "Text": "#000000"},
    "dark (black)": {"Window": "#000000", "WindowText": "#FFFFFF", "Base": "#121212", "Text": "#FFFFFF"},
    "dark (grey)": {"Window": "#3C3C3C", "WindowText": "#F0F0F0", "Base": "#2A2A2A", "Text": "#F0F0F0"},
    "light (white)": {"Window": "#FFFFFF", "WindowText": "#1B2430", "Base": "#FFFFFF", "Text": "#1B2430"},
}


def make_palette(theme: dict) -> QPalette:
    pal = QPalette()
    for group in GROUPS:
        for role, value in theme.items():
            pal.setColor(group, getattr(QPalette.ColorRole, role), QColor(value))
        pal.setColor(group, QPalette.ColorRole.Button, QColor(theme["Base"]))
        pal.setColor(group, QPalette.ColorRole.ButtonText, QColor(theme["Text"]))
    return pal


PANEL = parse_prompts({"schema": 1, "prompts": [
    {"id": "review", "anchor": "Model review", "mode": "check", "layout": "check",
     "answers": [
         {"label": "Refit with N", "template": "k {n}", "terminal": False,
          "fields": [{"key": "n", "label": "N", "type": "int", "min": 2, "max": 9}]},
         {"label": "Accept", "template": "accept", "terminal": True, "proposal": True},
         {"label": "Quit — nothing is saved", "template": "q", "terminal": True, "role": "stop"}]}]},
    source="p.json").entries[0].panel


# --------------------------------------------------------------------------- #
# ui/palette.py
# --------------------------------------------------------------------------- #


def test_the_state_colours_are_named_once_apart_from_the_brand() -> None:
    assert palette.STATE_COLOURS == {"chosen": "#1F5FA8", "proposed": "#2E7D32", "stop": palette.RED_SHADE}
    assert palette.CHOSEN == "#1F5FA8" and palette.PROPOSED == "#2E7D32" and palette.STOP == "#9C001E"
    assert set(palette.BRAND_COLOURS.values()).isdisjoint({palette.CHOSEN, palette.PROPOSED})
    assert palette.MIN_CONTRAST == 4.5


def test_contrast_and_mix() -> None:
    assert palette.contrast("#000000", "#FFFFFF") == pytest.approx(21.0)
    assert palette.contrast("#777777", "#777777") == pytest.approx(1.0)
    assert palette.contrast("#1F5FA8", "#FFFFFF") == pytest.approx(palette.contrast("#FFFFFF", "#1F5FA8"))
    assert palette.mix("#000000", "#FFFFFF", 0.5) == "#808080"
    assert palette.mix("#102030", "#FFFFFF", 0.0) == "#102030" and palette.mix("#102030", "#FFFFFF", 1.0) == "#FFFFFF"


@pytest.mark.parametrize("background", ["#FFFFFF", "#F3F3F3", "#202020", "#000000", "#777777", "#3C3C3C", "#DDE8F5"])
@pytest.mark.parametrize("colour", ["#1F5FA8", "#2E7D32", "#9C001E", "#888888", "#FFFFFF", "#000000"])
def test_readable_always_reaches_the_minimum(colour, background) -> None:
    out = palette.readable(colour, background)
    assert palette.contrast(out, background) >= palette.MIN_CONTRAST
    if palette.contrast(colour, background) >= palette.MIN_CONTRAST:
        assert out == colour.upper() or out == colour                  # kept as it is when it already reads


# --------------------------------------------------------------------------- #
# the panel's colours, per theme
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("theme", list(THEMES))
def test_every_text_reaches_4_5_to_1_on_its_background(qtbot, theme) -> None:
    colours = question_colours(make_palette(THEMES[theme]))
    pairs = colours.text_pairs()
    assert len(pairs) >= 20
    low = [(what, text, ground, round(palette.contrast(text, ground), 2)) for what, text, ground in pairs
           if palette.contrast(text, ground) < palette.MIN_CONTRAST]
    assert low == [], low


@pytest.mark.parametrize("theme", list(THEMES))
def test_tints_are_mixed_from_the_window_background(qtbot, theme) -> None:
    window = THEMES[theme]["Window"]
    colours = question_colours(make_palette(THEMES[theme]))
    dark_theme = palette.luminance(window) < 0.2
    # the chosen tint is the card's colour with a little of the chosen colour:
    # dark on a dark theme, light on a light one - never a fixed light colour
    assert (palette.luminance(colours.tint) < 0.2) == dark_theme
    assert (palette.luminance(colours.field_bg) < 0.2) == dark_theme
    assert colours.tint != colours.card and colours.field_bg != colours.card
    assert colours.window == window.upper()


def test_a_light_and_a_dark_theme_give_other_colours(qtbot) -> None:
    light = question_colours(make_palette(THEMES["light (Windows 11)"]))
    dark = question_colours(make_palette(THEMES["dark (Windows 11)"]))
    assert light.tint != dark.tint and light.text != dark.text
    assert light.chosen == palette.CHOSEN                               # the start value reads on light
    assert palette.luminance(dark.chosen) > palette.luminance(palette.CHOSEN)   # lightened to read on dark
    assert dark.send_fill == light.send_fill == palette.CHOSEN          # Send is filled in the chosen colour


# --------------------------------------------------------------------------- #
# the widgets paint with those colours
# --------------------------------------------------------------------------- #


def themed(qtbot, theme: str) -> QWidget:
    host = QWidget()
    host.setPalette(make_palette(THEMES[theme]))
    QVBoxLayout(host)
    qtbot.addWidget(host)
    host.resize(900, 700)
    return host


@pytest.mark.parametrize("theme", ["light (Windows 11)", "dark (Windows 11)"])
def test_the_panel_paints_with_its_colours(qtbot, theme) -> None:
    host = themed(qtbot, theme)
    panel = AnswerPanel(PANEL, "Model review", host)
    host.layout().addWidget(panel)
    host.show()
    colours = panel.colours()
    assert colours == question_colours(make_palette(THEMES[theme]))
    refit, accept, quit_row = panel.row("Refit with N"), panel.row("Accept"), panel.row("Quit — nothing is saved")
    assert refit.button.title.colour() == colours.text and quit_row.button.title.colour() == colours.stop
    assert accept.button.proposed_tag.colour() == colours.proposed and refit.button.note.colour() == colours.note
    assert refit.field_area.background() == colours.field_bg
    for group in GROUPS:
        assert refit.labels["n"].palette().color(group, QPalette.ColorRole.WindowText).name().upper() == \
            colours.field_text
    assert refit.card.border_colour() == colours.border and quit_row.card.border_colour() == colours.stop
    accept.button.click()
    assert accept.card.border_colour() == colours.chosen and accept.button.chosen_tag.colour() == colours.chosen
    assert accept.card.border_width() > refit.card.border_width()
    for group in GROUPS:
        assert panel.stop_heading.palette().color(group, QPalette.ColorRole.WindowText).name().upper() == colours.stop
    bar = panel.send_bar
    assert bar.colours() == colours and colours.send_fill in panel.send_button.styleSheet()
    for editor in (panel.editor("Refit with N", "n"), panel.other_edit):   # the boxes' hints read too
        for group in GROUPS:
            assert editor.palette().color(group, QPalette.ColorRole.PlaceholderText).name().upper() == colours.hint


@pytest.mark.parametrize("theme", ["light (Windows 11)", "dark (Windows 11)"])
def test_the_v10_line_paints_its_label_and_hint(qtbot, theme) -> None:
    host = themed(qtbot, theme)
    line = LineAnswerArea(host)
    host.layout().addWidget(line)
    host.show()
    colours = question_colours(make_palette(THEMES[theme]))
    assert line.label.palette().color(QPalette.ColorRole.WindowText).name().upper() == colours.text
    assert line.edit.palette().color(QPalette.ColorRole.PlaceholderText).name().upper() == colours.hint
    assert line.send_bar.colours() == colours


@pytest.mark.parametrize("theme", ["light (Windows 11)", "dark (Windows 11)"])
def test_an_invalid_field_reads_on_both_themes(qtbot, theme) -> None:
    host = themed(qtbot, theme)
    panel = AnswerPanel(PANEL, "Model review", host)
    host.layout().addWidget(panel)
    host.show()
    editor = panel.editor("Refit with N", "n")
    editor.setText("1")
    panel.row("Refit with N").edited.add("n")
    panel._refresh(panel.row("Refit with N"))
    colours = panel.colours()
    base = editor.palette().color(QPalette.ColorRole.Base).name().upper()
    text = editor.palette().color(QPalette.ColorRole.Text).name().upper()
    assert base == colours.invalid_base and text == colours.invalid_text
    assert palette.contrast(text, base) >= palette.MIN_CONTRAST
    assert panel.row("Refit with N").reason_label.palette().color(QPalette.ColorRole.WindowText).name().upper() == \
        colours.reason


def test_a_theme_change_reaches_the_panel_and_the_line(qtbot) -> None:
    host = themed(qtbot, "light (Windows 11)")
    panel = AnswerPanel(PANEL, "Model review", host)
    line = LineAnswerArea(host)
    host.layout().addWidget(panel)
    host.layout().addWidget(line)
    host.show()
    assert panel.colours().window == "#F3F3F3"
    host.setPalette(make_palette(THEMES["dark (Windows 11)"]))
    dark = question_colours(make_palette(THEMES["dark (Windows 11)"]))
    assert panel.colours() == dark
    assert panel.row("Accept").button.title.colour() == dark.text
    assert line.send_bar.colours() == dark
    assert line.label.palette().color(QPalette.ColorRole.WindowText).name().upper() == dark.text
