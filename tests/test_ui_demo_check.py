"""The _demo engine's 'check' action (amendment A11, 2026-11-25): its
pre-flight gives, depending on the form, an error (one line and several),
a warning with a fix, a warning whose fix the form refuses, a warning
without one, notes and a config file; its import reads an exported config
back, refuses a bad file with a message and gives notes. The other demo
actions declare neither."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from lithocloud.core import find_engines, load_manifest
from lithocloud.ui import config_view
from lithocloud.ui import engine_panel as panel_module
from lithocloud.ui.engine_panel import EnginePanel

from preflight_fake import isolated_settings, no_dialog_left_open  # noqa: F401 - fixtures


@pytest.fixture()
def demo(repo_root: Path):
    return [e for e in find_engines(repo_root, include_private=True) if e.id == "demo"][0]


@pytest.fixture()
def panel(qtbot, tmp_path: Path, demo):
    widget = EnginePanel()
    qtbot.addWidget(widget)
    widget.set_workspace(tmp_path / "ws")
    widget.set_python(sys.executable)
    widget.set_engines([demo])
    widget._action_combo.setCurrentIndex([a.id for a in demo.actions].index("check"))
    widget.sent = []
    widget.logs = []
    widget.run_requested.connect(widget.sent.append)
    widget.log_message.connect(widget.logs.append)
    widget.resize(520, 760)
    widget.show()
    return widget


def wait(qtbot, panel, button):
    with qtbot.waitSignal(panel.command_finished, timeout=30000) as blocker:
        button.click()
    return blocker.args[0]


def test_only_the_check_action_declares_the_commands(repo_root: Path) -> None:
    demo = load_manifest(repo_root / "engines" / "_demo")
    declared = [a.id for a in demo.actions if a.preflight or a.import_config]
    assert declared == ["check"]
    check = demo.action("check")
    assert check.params == "params_run.json" and check.presets == "presets_run.json"
    assert "{params_file}" in check.preflight and "{json_file}" in check.import_config


def test_a_clean_check_runs_at_once(qtbot, panel) -> None:
    outcome = wait(qtbot, panel, panel._run_button)
    assert outcome.status == "done" and len(panel.sent) == 1
    assert panel.sent[0].action.id == "check" and panel.sent[0].preset == "quick"
    assert "pre-flight: Would write 10 rows in 1 s, 3 progress lines." in panel.logs


def test_an_empty_message_is_an_error(qtbot, panel) -> None:
    panel.form.widget("message").setText("  ")
    wait(qtbot, panel, panel._run_button)
    dialog = panel.preflight_dialog
    assert dialog.texts()[0] == "Message is empty - the first line of stats.csv needs it."
    assert not dialog.can_run
    dialog.reject()
    assert panel.sent == []


def test_the_crash_preset_is_a_three_line_error(qtbot, panel) -> None:
    panel.choose_preset("slow_crash")
    wait(qtbot, panel, panel._run_button)
    dialog = panel.preflight_dialog
    label = dialog.items.labels()[0]
    assert label.text() == ("Mode 'crash' stops the run halfway on purpose:\n"
                            "    no outputs.json is written and nothing registers.\n"
                            "    Choose another preset to run this action.")
    assert label.property("monospace") is True
    dialog.reject()


def test_too_many_rows_is_a_warning_with_a_fix(qtbot, panel) -> None:
    panel.form.widget("rows").setValue(5000)
    panel.form.widget("steps").setValue(500)
    panel.form.widget("seconds").setValue(60.0)
    wait(qtbot, panel, panel._run_button)
    dialog = panel.preflight_dialog
    assert dialog.headline.text() == "The engine's check has 3 warnings."
    texts = dialog.texts()
    assert texts[0] == "stats.csv would have 5000 rows; the grid shows the first ones."
    assert "500 progress lines would flood the log." in texts
    assert any(t.startswith("fix 'Print none' not offered - key 'steps': steps: 0 is below the minimum 1")
               for t in texts)
    assert "The run would sleep 60 s; the demo usually takes 3 s." in texts
    assert list(dialog.fix_buttons) == [0] and dialog.fix_buttons[0].text() == "Use 1000 rows"
    with qtbot.waitSignal(panel.command_finished, timeout=30000):
        dialog.fix_buttons[0].click()
    assert panel.form.values()["rows"] == 1000
    assert dialog.headline.text() == "The engine's check has 2 warnings."
    assert panel.current_preset() == ("quick", True)
    dialog.run_button.click()
    assert len(panel.sent) == 1 and panel.sent[0].params["rows"] == 1000


def test_preview_export_and_import_round_trip(qtbot, panel, tmp_path: Path, monkeypatch) -> None:
    form = panel.form
    form.widget("message").setText("Grüße aus Francon")
    form.widget("rows").setValue(42)
    form.widget("seconds").setValue(1.5)
    wanted = {k: form.values()[k] for k in ("message", "rows", "steps", "seconds")}
    wait(qtbot, panel, panel._preview_button)
    view = panel.config_view
    assert '"message": "Grüße aus Francon"' in view.config_text
    assert "Démo – ünïcode ✓" in view.config_text
    assert view.findings.texts() == ["Notes", "Would write 42 rows in 1.5 s, 3 progress lines."]
    target = tmp_path / "exported config.json"
    monkeypatch.setattr(config_view.QFileDialog, "getSaveFileName", lambda *a: (str(target), ""))
    view.export_button.click()
    raw = target.read_bytes()
    assert "Grüße".encode("utf-8") in raw and b"\\u00fc" not in raw     # as written, UTF-8
    view.reject()

    panel.choose_preset("quick")                                         # back to the preset's values
    assert form.values()["rows"] != 42
    monkeypatch.setattr(panel_module.QFileDialog, "getOpenFileName", lambda *a: (str(target), ""))
    outcome = wait(qtbot, panel, panel._import_button)
    assert outcome.status == "done"
    assert {k: form.values()[k] for k in wanted} == wanted
    assert panel.current_preset() == ("quick", True)
    dialog = panel.import_dialog
    assert dialog.texts() == ["Read 4 values from exported config.json.",
                              "'mode' is not read from a config file; it keeps its default."]
    dialog.reject()


@pytest.mark.parametrize(
    "content, start",
    [
        (b"not json at all", "bad.json is not a JSON file the demo can read:\n    "),
        (json.dumps({"rows": 3}).encode(), 'bad.json is not a demo config - it has no "demo_config": 1.\n'
                                           "Export one with Preview config first."),
    ],
)
def test_the_import_refuses_a_bad_file_with_a_message(qtbot, panel, tmp_path: Path, monkeypatch,
                                                      content: bytes, start: str) -> None:
    bad = tmp_path / "bad.json"
    bad.write_bytes(content)
    before = panel.form.raw_values()
    monkeypatch.setattr(panel_module.QFileDialog, "getOpenFileName", lambda *a: (str(bad), ""))
    wait(qtbot, panel, panel._import_button)
    assert panel.form.raw_values() == before
    assert panel.import_dialog.texts()[0].startswith(start)
    panel.import_dialog.reject()


def test_the_other_demo_actions_run_at_once(qtbot, panel, demo) -> None:
    panel._action_combo.setCurrentIndex([a.id for a in demo.actions].index("run"))
    assert not panel._preview_button.isVisible() and not panel._import_button.isVisible()
    panel._run_button.click()
    assert len(panel.sent) == 1 and panel.command is None
