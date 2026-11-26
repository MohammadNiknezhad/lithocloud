"""Amendment A6 (session V10): the safety switch "Run interactive engines in
a console window" - stored with the other settings (temporary INI files
here, never the registry), shown in the Settings dialog, and when on an
action with prompts runs exactly as the console path did. Actions without
prompts never read it and are unchanged."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QDialogButtonBox

from driven_fake import PROMPTS, REFUSAL, defaults, write_driven_engine
from lithocloud.core import create_project, load_manifest, read_run_manifest
from lithocloud.ui import main_window as main_window_module, settings
from lithocloud.ui.job_runner import PROMPT_LOG_NAME, JobRequest, JobRunner
from lithocloud.ui.main_window import MainWindow
from lithocloud.ui.settings_dialog import SettingsDialog

TIMEOUT_MS = 30_000
#: the run manifest's extra keys before driven mode, for a run without a preset
TODAYS_EXTRA = {"argv", "interactive"}


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    ini = tmp_path / "lithocloud.ini"
    legacy = str(tmp_path / "legacy.ini")
    monkeypatch.setattr(settings, "_store", lambda: QSettings(str(ini), QSettings.Format.IniFormat))
    monkeypatch.setattr(settings, "_legacy_store", lambda: QSettings(legacy, QSettings.Format.IniFormat))
    return ini


def run_job(qtbot, runner: JobRunner, engine, action: str, **params):
    lines: list[str] = []
    results: list = []
    runner.job_log.connect(lines.append)
    runner.job_finished.connect(lambda job, code, ok: results.append((job, code, ok)))
    runner.submit(JobRequest(engine, engine.action(action), params=defaults(**params)))
    qtbot.waitUntil(lambda: bool(results) or any("could not start job" in line for line in lines),
                    timeout=TIMEOUT_MS)
    return lines, results


def extra_keys(job) -> set[str]:
    """The run manifest's keys beyond what every run records (core/runs.py)."""
    manifest = read_run_manifest(job.run_dir)
    base = {"version", "engine", "engine_version", "action", "params", "inputs", "started",
            "finished", "exit_code", "command", "cwd", "outputs", "cancelled"}
    return set(manifest) - base


# --------------------------------------------------------------------------- #
# the setting and its dialog
# --------------------------------------------------------------------------- #


def test_the_switch_is_off_by_default_and_remembered(isolated_settings: Path) -> None:
    assert settings.run_interactive_in_console() is False
    settings.set_run_interactive_in_console(True)
    assert settings.run_interactive_in_console() is True
    assert "interactive_in_console=true" in isolated_settings.read_text(encoding="utf-8")
    settings.set_run_interactive_in_console(False)
    assert settings.run_interactive_in_console() is False


def test_the_settings_dialog_shows_and_saves_the_switch(qtbot) -> None:
    dialog = SettingsDialog()
    qtbot.addWidget(dialog)
    assert dialog._console.text() == "Run interactive engines in a console window"
    assert dialog._console.isChecked() is False
    dialog._console.setChecked(True)
    dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok).click()
    assert settings.run_interactive_in_console() is True
    again = SettingsDialog()
    qtbot.addWidget(again)
    assert again._console.isChecked() is True
    again._console.setChecked(False)
    again.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Cancel).click()
    assert settings.run_interactive_in_console() is True          # Cancel saves nothing


# --------------------------------------------------------------------------- #
# the runner
# --------------------------------------------------------------------------- #


def test_with_the_switch_on_an_action_with_prompts_runs_in_a_console(qtbot, tmp_path: Path) -> None:
    """Exactly the console path (a console window may flash briefly) - the
    prompts file is not even read: a broken one stops nothing."""
    broken = dict(PROMPTS, prompts=[{"id": "x", "anchor": "x", "mode": "maybe"}])
    engine = load_manifest(write_driven_engine(tmp_path, prompts=broken))
    settings.set_run_interactive_in_console(True)
    runner = JobRunner(tmp_path / "workspace")
    lines, results = run_job(qtbot, runner, engine, "ask", case="quiet")
    job, code, ok = results[0]
    assert (code, ok) == (0, True) and not job.driven
    assert any("running in its own console window" in line for line in lines)
    assert not any(line.startswith("(driven") for line in lines)
    assert extra_keys(job) == TODAYS_EXTRA
    assert not (job.run_dir / PROMPT_LOG_NAME).exists()


def test_with_the_switch_off_the_same_action_runs_driven(qtbot, tmp_path: Path) -> None:
    engine = load_manifest(write_driven_engine(tmp_path))
    runner = JobRunner(tmp_path / "workspace")
    lines, results = run_job(qtbot, runner, engine, "ask", case="quiet")
    job, code, _ok = results[0]
    assert code == 0 and job.driven
    assert extra_keys(job) == TODAYS_EXTRA | {"driven", "prompts"}


def test_the_switch_is_read_at_each_start(qtbot, tmp_path: Path) -> None:
    engine = load_manifest(write_driven_engine(tmp_path))
    runner = JobRunner(tmp_path / "workspace")
    _lines, first = run_job(qtbot, runner, engine, "ask", case="quiet")
    settings.set_run_interactive_in_console(True)
    _lines, second = run_job(qtbot, runner, engine, "ask", case="quiet")
    assert first[0][0].driven and not second[-1][0].driven


def test_actions_without_prompts_never_read_the_switch_and_are_unchanged(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = load_manifest(write_driven_engine(tmp_path))
    runner = JobRunner(tmp_path / "workspace")
    asked: list = []
    runner.console_for_prompts = lambda: asked.append(1) or False

    def no_settings():
        raise AssertionError("settings read")

    monkeypatch.setattr(settings, "_store", no_settings)
    lines, results = run_job(qtbot, runner, engine, "background", case="refuse")
    job, code, _ok = results[-1]
    assert code == 1 and not job.driven
    assert extra_keys(job) == TODAYS_EXTRA
    # the background path as before: merged channels (stderr unmarked in the
    # log), no driven line, no failure text - only a driven job gets one
    assert REFUSAL.splitlines()[0] in lines and not any(line.startswith("[stderr]") for line in lines)
    assert job.failure_text is None
    assert not any(line.startswith("(driven") for line in lines)
    lines, results = run_job(qtbot, runner, engine, "plain", case="quiet")
    job, code, _ok = results[-1]
    assert code == 0 and not job.driven and extra_keys(job) == TODAYS_EXTRA
    assert any(line.startswith("(interactive - running in its own console window, pid ") for line in lines)
    assert asked == []


# --------------------------------------------------------------------------- #
# the action list follows the switch
# --------------------------------------------------------------------------- #


@pytest.fixture()
def window(qtbot, tmp_path: Path):
    root = tmp_path / "root"
    write_driven_engine(root)
    win = MainWindow(create_project("Site", tmp_path / "project"), engines_root=root)
    qtbot.addWidget(win)
    return win


def labels(win: MainWindow) -> list[str]:
    combo = win.engine_panel._action_combo
    return [combo.itemText(i) for i in range(combo.count())]


def test_the_action_list_follows_the_switch(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    assert labels(window) == ["Ask (driven)  [questions]", "Plain console  [console]", "Background"]

    class Accepting:
        def __init__(self, parent) -> None:
            self.parent = parent

        def exec(self) -> int:
            settings.set_run_interactive_in_console(True)
            return 1

    monkeypatch.setattr(main_window_module, "SettingsDialog", Accepting)
    window.open_settings()
    assert labels(window) == ["Ask (driven)  [console]", "Plain console  [console]", "Background"]

    class Declining(Accepting):
        def exec(self) -> int:
            settings.set_run_interactive_in_console(False)   # (a dialog would not save)
            return 0

    monkeypatch.setattr(main_window_module, "SettingsDialog", Declining)
    window.open_settings()
    assert labels(window)[0] == "Ask (driven)  [console]"            # not refreshed on Cancel
    window.engine_panel.refresh_action_labels()
    assert labels(window)[0] == "Ask (driven)  [questions]"
