"""Amendment A11 (2026-11-25): Preview config and Export - the config a run
would get, read-only, exactly as the engine's check wrote it; Export writes
its bytes unchanged. The check is a real subprocess (tests/preflight_fake.py)."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase

from lithocloud.core import PreflightResult
from lithocloud.ui import config_view
from lithocloud.ui.config_view import ConfigView, decode_config

from preflight_fake import CASES, Fake, isolated_settings, no_dialog_left_open  # noqa: F401 - fixtures

CONFIG_TEXT = '{\n  "site": "Francon",\n  "titre": "Démo – ünïcode ✓"\n}\n'


@pytest.fixture()
def fake(qtbot, tmp_path: Path) -> Fake:
    return Fake(qtbot, tmp_path)


def preview(fake: Fake):
    with fake.qtbot.waitSignal(fake.panel.command_finished, timeout=20000) as blocker:
        fake.panel._preview_button.click()
    return blocker.args[0]


def test_the_button_is_shown_only_for_an_action_with_a_preflight(qtbot, tmp_path: Path) -> None:
    fake = Fake(qtbot, tmp_path)
    button = fake.panel._preview_button
    assert button.isVisible() and button.isEnabled() and button.text() == "Preview config"
    fake.panel._action_combo.setCurrentIndex([a.id for a in fake.engine.actions].index("plain"))
    assert not button.isVisible()


def test_the_view_shows_the_config_exactly_and_the_findings(fake: Fake) -> None:
    fake.set_case("config")
    outcome = preview(fake)
    assert outcome.kind == "preview" and outcome.status == "done"
    assert outcome.config_bytes == CONFIG_TEXT.encode("utf-8") and outcome.config_name == "config used.json"
    view = fake.panel.config_view
    assert view is not None and view.isVisible()
    assert view.config_text == CONFIG_TEXT                              # as written, to the last line break
    assert view.text.isReadOnly() and view.text.font() == QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    assert view.caption.text().startswith("config used.json - the config a run would get")
    assert view.findings.texts() == ["Warnings", "Config warning.", "Fix offered on Run: L", "Notes", "config written"]
    assert view.export_button.isEnabled()
    assert fake.checks() == []                                           # the folder went at once
    assert fake.sent == []                                               # a preview never runs
    view.reject()
    assert fake.panel.config_view is None


def test_export_writes_the_bytes_unchanged(fake: Fake, tmp_path: Path, monkeypatch) -> None:
    fake.set_case("config")
    preview(fake)
    view = fake.panel.config_view
    target = tmp_path / "saved here" / "copy.json"
    target.parent.mkdir()
    asked: list = []

    def save(parent, caption, start, filters):
        asked.append((caption, start, filters))
        return str(target), filters.split(";;")[0]

    monkeypatch.setattr(config_view.QFileDialog, "getSaveFileName", save)
    view.export_button.click()
    assert target.read_bytes() == CONFIG_TEXT.encode("utf-8")
    assert view.exported == target and view.status.text() == "Exported to {0}".format(target)
    assert asked[0][0] == "Export the config" and asked[0][1].endswith("config used.json")
    view.reject()


def test_export_cancelled_or_failing_writes_nothing(fake: Fake, tmp_path: Path, monkeypatch) -> None:
    fake.set_case("config")
    preview(fake)
    view = fake.panel.config_view
    monkeypatch.setattr(config_view.QFileDialog, "getSaveFileName", lambda *a: ("", ""))
    view.export_button.click()
    assert view.exported is None and view.status.text() == ""
    missing = tmp_path / "no such folder" / "c.json"
    monkeypatch.setattr(config_view.QFileDialog, "getSaveFileName", lambda *a: (str(missing), ""))
    view.export_button.click()
    assert view.exported is None and view.status.text().startswith("Could not export - ")
    view.reject()


def test_without_a_config_file_the_view_says_so_and_export_is_off(fake: Fake) -> None:
    fake.set_case("warn")
    preview(fake)
    view = fake.panel.config_view
    assert view.caption.text() == "The check names no config file."
    assert not view.text.isVisibleTo(view) and not view.export_button.isEnabled()
    assert view.findings.texts() == ["Warnings", "Just a warning.", "Notes", "n1"]
    view.reject()


def test_errors_are_listed_and_nothing_runs(fake: Fake) -> None:
    fake.set_case("error")
    preview(fake)
    view = fake.panel.config_view
    texts = view.findings.texts()
    assert texts[:3] == ["Errors - a run would not start", "Site is wrong.",
                         "<b>tags</b> & more\n    indented line two"]
    assert all(label.textFormat() == Qt.TextFormat.PlainText for label in view.findings.labels())
    view.reject()
    assert fake.sent == []


def test_a_preview_that_could_not_run_is_one_line(fake: Fake) -> None:
    fake.set_case("exit3")
    outcome = preview(fake)
    assert outcome.status == "failed" and fake.panel.config_view is None
    assert fake.panel._status.text() == "The config preview could not run: the command exited with code 3"
    assert "the config preview could not run: the command exited with code 3" in fake.logs
    assert fake.checks() == []


def test_a_preview_can_be_cancelled(qtbot, fake: Fake) -> None:
    fake.set_case("sleep")
    with qtbot.waitSignal(fake.panel.command_started, timeout=5000):
        fake.panel._preview_button.click()
    assert fake.panel.busy_text() == "Preparing the config preview..."
    assert not fake.panel._preview_button.isEnabled() and not fake.panel._run_button.isEnabled()
    with qtbot.waitSignal(fake.panel.command_finished, timeout=20000):
        fake.panel._busy_cancel.click()
    assert fake.panel._status.text() == "The config preview was cancelled." and fake.panel.config_view is None


def test_a_required_field_does_not_stop_a_preview(fake: Fake) -> None:
    """Mohammad, 2026-11-25: A13 never blocks Preview or Import."""
    fake.set_case("config")
    fake.form.widget("site").setText("")
    outcome = preview(fake)
    assert outcome.status == "done" and fake.seen()[0]["params"]["site"] == ""
    fake.panel.config_view.reject()


def test_a_params_error_stops_a_preview_that_writes_the_params(fake: Fake) -> None:
    kinds: list[str] = []
    fake.panel.command_started.connect(kinds.append)
    fake.form.widget("point").boxes[0].setText("1")
    fake.panel._preview_button.click()
    assert kinds == [] and "Point: fill all 2 boxes" in fake.panel._status.text()


def test_a_preview_asks_for_an_input_its_template_names(qtbot, tmp_path: Path) -> None:
    fake = Fake(qtbot, tmp_path, action="needs_input")
    kinds: list[str] = []
    fake.panel.command_started.connect(kinds.append)
    fake.panel._preview_button.click()
    assert kinds == [] and fake.panel._status.text() == "Choose an artifact or a file for input 'scan' first."


def test_the_preview_gets_the_params_as_a_run_does(fake: Fake) -> None:
    fake.set_case("config")
    preview(fake)
    received = fake.seen()[0]
    assert received["params"] == {**fake.form.values(), "preset": "basic"}
    assert Path(received["out"]).name.startswith("preview-")
    fake.panel.config_view.reject()


# --------------------------------------------------------------------------- #
# The view on its own: decoding, the display limit
# --------------------------------------------------------------------------- #


def test_decode_config_is_utf8_without_the_bom_else_the_locale(monkeypatch) -> None:
    assert decode_config(b"\xef\xbb\xbf{\"a\": \"\xc3\xa9\"}") == '{"a": "é"}'
    monkeypatch.setattr(config_view, "locale_encoding", lambda: "cp1252")
    assert decode_config("{\"a\": \"é€\"}".encode("cp1252")) == '{"a": "é€"}'
    monkeypatch.setattr(config_view, "locale_encoding", lambda: "ascii")
    assert decode_config(b"{\"a\": \"\xe9\"}") == '{"a": "�"}'


def test_a_bom_is_not_shown_but_is_exported(qtbot, tmp_path: Path, monkeypatch) -> None:
    data = b"\xef\xbb\xbf{\"k\": 1}\r\n"
    view = ConfigView("A", PreflightResult(ok=True, config_file="c.json"), data, "", start_dir=tmp_path)
    qtbot.addWidget(view)
    assert view.config_text == '{"k": 1}\n'                            # no BOM; CRLF shown as a line break
    target = tmp_path / "out.json"
    monkeypatch.setattr(config_view.QFileDialog, "getSaveFileName", lambda *a: (str(target), ""))
    view.export()
    assert target.read_bytes() == data
    assert view.default_export_path() == str(tmp_path / "c.json")


def test_a_long_config_shows_its_start_and_exports_whole(qtbot, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(config_view, "DISPLAY_LIMIT", 10)
    data = ("é" * 25).encode("utf-8")
    view = ConfigView("A", PreflightResult(ok=True, config_file="sub/c.json"), data, "")
    qtbot.addWidget(view)
    assert view.config_text == "é" * 10
    assert view.status.text() == "Showing the first 10 characters of 25; Export saves the whole file."
    assert view.default_export_path() == "c.json"


def test_the_display_limit() -> None:
    assert config_view.DISPLAY_LIMIT == 2 * 1024 * 1024


# -- review of V8 ---------------------------------------------------------------------- #


def test_a_control_character_in_config_file_is_one_line_not_a_locked_panel(fake: Fake) -> None:
    fake.set_case("nulconfig")
    outcome = preview(fake)
    assert outcome.status == "failed" and "holds a control character" in outcome.reason
    assert fake.panel.command is None and fake.panel._preview_button.isEnabled() and fake.panel.busy_text() == ""
    assert fake.panel._status.text().startswith("The config preview could not run: preflight.json: 'config_file' ")
    assert fake.checks() == []


def test_the_panel_hears_the_end_even_if_reading_the_config_fails(fake: Fake, monkeypatch) -> None:
    from lithocloud.ui import engine_command

    def broken(result, folder):
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(engine_command, "read_config_bytes", broken)
    fake.set_case("config")
    outcome = preview(fake)
    assert outcome.status == "failed" and outcome.reason == "its answer could not be read - RuntimeError('disk on fire')"
    assert fake.panel.command is None and fake.checks() == []


def test_the_view_says_not_offered_for_a_fix_the_form_cannot_hold(fake: Fake) -> None:
    fake.set_case("roundfix")
    preview(fake)
    texts = fake.panel.config_view.findings.texts()
    assert texts == ["Warnings", "w", "fix 'Fine' not offered - key 'ratio': the form cannot hold 0.1234567 - its box "
                     "shows 6 decimals"]
    fake.panel.config_view.reject()
