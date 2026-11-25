"""Amendment A11 (2026-11-25): Run with the engine's pre-flight - the order
of the checks, errors, warnings and fixes, a check that could not run, the
busy line and its Cancel, the scratch folders. The pre-flight is a real
subprocess (tests/preflight_fake.py)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication, QMessageBox

from lithocloud.ui import engine_command
from lithocloud.ui.check_dialogs import CLOSE, COULD_NOT_RUN, RUN_ANYWAY
from lithocloud.ui.engine_panel import FILL_IT, RUN_ANYWAY as A13_RUN_ANYWAY

from preflight_fake import Fake, isolated_settings, no_dialog_left_open  # noqa: F401 - fixtures


@pytest.fixture()
def fake(qtbot, tmp_path: Path) -> Fake:
    return Fake(qtbot, tmp_path)


def started(fake: Fake) -> list[str]:
    kinds: list[str] = []
    fake.panel.command_started.connect(kinds.append)
    return kinds


# --------------------------------------------------------------------------- #
# No pre-flight: exactly as before
# --------------------------------------------------------------------------- #


def test_an_action_without_preflight_runs_at_once(qtbot, tmp_path: Path) -> None:
    fake = Fake(qtbot, tmp_path, action="plain")
    kinds = started(fake)
    fake.panel._run_button.click()
    assert len(fake.sent) == 1 and kinds == [] and fake.panel.command is None
    assert not (fake.workspace / ".lithocloud" / "checks").exists()
    assert fake.panel.busy_text() == ""


# --------------------------------------------------------------------------- #
# The order: inputs -> params check -> A13 -> pre-flight
# --------------------------------------------------------------------------- #


def test_an_unchosen_input_stops_before_the_check(qtbot, tmp_path: Path) -> None:
    fake = Fake(qtbot, tmp_path, action="needs_input")
    kinds = started(fake)
    fake.panel._run_button.click()
    assert kinds == [] and fake.sent == []
    assert fake.panel._status.text() == "Choose an artifact or a file for input 'scan' first."


def test_a_params_error_stops_before_the_check(fake: Fake) -> None:
    kinds = started(fake)
    fake.form.widget("point").boxes[0].setText("1")                     # a partial tuple
    fake.panel._run_button.click()
    assert kinds == [] and fake.sent == []
    assert "Point: fill all 2 boxes (E, N) or none" in fake.panel._status.text()


def test_an_empty_required_field_stops_before_the_check(fake: Fake) -> None:
    kinds = started(fake)
    fake.form.widget("site").setText("")
    fake.panel._run_button.click()
    assert kinds == [] and fake.sent == []
    assert fake.panel.fill_line_text() == "Fill first: Site"


@pytest.mark.parametrize("answer, checks", [(FILL_IT, 0), (A13_RUN_ANYWAY, 1)])
def test_a_confirm_field_is_asked_before_the_check(qtbot, fake: Fake, answer: str, checks: int) -> None:
    kinds = started(fake)
    fake.form.widget("tag").setText("")

    def reply() -> None:
        box = QApplication.activeModalWidget()
        assert isinstance(box, QMessageBox)
        next(b for b in box.buttons() if b.text() == answer).click()

    QTimer.singleShot(0, reply)
    if checks:
        with qtbot.waitSignal(fake.panel.command_finished, timeout=20000):
            fake.panel._run_button.click()
    else:
        fake.panel._run_button.click()
    assert len(kinds) == checks
    assert len(fake.sent) == checks                                      # clean: the run starts


# --------------------------------------------------------------------------- #
# Clean: the run starts at once
# --------------------------------------------------------------------------- #


def test_a_clean_check_starts_the_run_with_the_checked_values(fake: Fake) -> None:
    fake.form.widget("rows").setValue(42)
    outcome = fake.run()
    assert outcome.status == "done" and outcome.kind == "preflight"
    assert len(fake.sent) == 1
    request = fake.sent[0]
    assert request.params["rows"] == 42 and request.params == fake.form.values()
    assert request.preset == "basic" and request.preset_modified is True
    received = fake.seen()[0]["params"]
    assert received == {**fake.form.values(), "preset": "basic"}         # exactly as a run writes it
    assert "pre-flight: checked Francon" in fake.logs
    assert fake.checks() == []                                           # the folder went


def test_the_check_gets_its_own_folder_in_the_workspace(fake: Fake) -> None:
    fake.run()
    out = Path(fake.seen()[0]["out"])
    assert out.parent == fake.workspace / ".lithocloud" / "checks" and out.name.startswith("preflight-")
    assert not out.exists()


# --------------------------------------------------------------------------- #
# Errors
# --------------------------------------------------------------------------- #


def test_errors_block_the_run_and_are_shown_unchanged(fake: Fake) -> None:
    fake.set_case("error")
    fake.run()
    dialog = fake.panel.preflight_dialog
    assert dialog is not None and dialog.isVisible()
    assert dialog.headline.text() == "The engine's check found 2 errors. The run does not start."
    labels = dialog.items.labels()
    texts = [label.text() for label in labels]
    assert texts[:2] == ["Site is wrong.", "<b>tags</b> & more\n    indented line two"]
    assert all(label.textFormat() == Qt.TextFormat.PlainText for label in labels)
    fixed = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    assert labels[1].font() == fixed and labels[1].wordWrap() is False      # several lines: monospace
    assert labels[0].font() != fixed and labels[0].wordWrap() is True
    assert labels[0].property("monospace") is False and labels[1].property("monospace") is True
    assert "one note" in texts                                           # notes shown too
    assert not dialog.can_run and dialog.cancel_button.text() == CLOSE
    dialog.cancel_button.click()
    assert fake.sent == [] and fake.panel.preflight_dialog is None
    assert fake.panel._status.text() == "The engine's check found errors - nothing started."


def test_errors_win_over_a_malformed_rest(fake: Fake) -> None:
    fake.set_case("errors_win")
    fake.run()
    dialog = fake.panel.preflight_dialog
    assert not dialog.can_run
    assert dialog.texts()[0] == "Blocked."
    assert dialog.texts()[1].startswith("The rest of the engine's answer could not be read: preflight.json: "
                                        "'notes' must be a list of texts")
    dialog.reject()


# --------------------------------------------------------------------------- #
# Warnings, fixes
# --------------------------------------------------------------------------- #


def test_warnings_ask_with_cancel_as_the_default(fake: Fake) -> None:
    fake.set_case("warn")
    fake.run()
    dialog = fake.panel.preflight_dialog
    assert dialog.headline.text() == "The engine's check has 1 warning."
    assert dialog.texts()[0] == "Just a warning." and dialog.fix_buttons == {}
    assert dialog.can_run and dialog.run_button.text() == RUN_ANYWAY
    assert dialog.default_button() is dialog.cancel_button
    dialog.cancel_button.click()
    assert fake.sent == [] and fake.panel._status.text() == "The run was not started."


def test_run_anyway_runs_once_with_the_checked_values(fake: Fake) -> None:
    fake.set_case("warn")
    fake.form.widget("site").setText("Quarry 7")
    fake.run()
    fake.panel.preflight_dialog.run_button.click()
    assert len(fake.sent) == 1 and fake.sent[0].params["site"] == "Quarry 7"
    assert "pre-flight: n1" in fake.logs


def test_a_fix_changes_only_its_keys_and_checks_again(qtbot, fake: Fake) -> None:
    form = fake.form
    fake.panel.choose_preset("other")                                    # case warn_fix, rows 500
    assert fake.panel.current_preset() == ("other", False)
    before = form.values()
    fake.run()
    dialog = fake.panel.preflight_dialog
    assert list(dialog.fix_buttons) == [0]
    button = dialog.fix_buttons[0]
    assert button.text() == "Use 100 rows && go"                         # '&' shown, no shortcut
    with qtbot.waitSignal(fake.panel.command_finished, timeout=20000):
        button.click()
    after = form.values()
    assert after["rows"] == 100
    assert {k: v for k, v in after.items() if k != "rows"} == {k: v for k, v in before.items() if k != "rows"}
    assert fake.panel.current_preset() == ("other", True)                # as a manual edit
    assert [entry["params"]["rows"] for entry in fake.seen()] == [500, 100]
    assert fake.panel.preflight_dialog is dialog                         # the same dialog, new result
    assert dialog.headline.text() == "The engine's check passed: no warnings remain."
    assert dialog.default_button() is dialog.run_button
    dialog.run_button.click()
    assert len(fake.sent) == 1 and fake.sent[0].params["rows"] == 100
    assert fake.sent[0].preset_modified is True
    assert "pre-flight: rows fine" in fake.logs


def test_a_fix_keeps_what_is_typed_elsewhere(qtbot, fake: Fake) -> None:
    form = fake.form
    fake.set_case("warn_fix")
    form.widget("rows").setValue(500)
    form.widget("hidden_note").setText("typed while hidden")
    fake.run()
    with qtbot.waitSignal(fake.panel.command_finished, timeout=20000):
        fake.panel.preflight_dialog.fix_buttons[0].click()
    assert form.widget("hidden_note").text() == "typed while hidden"
    fake.panel.preflight_dialog.reject()


def test_a_warning_without_a_fix_has_no_button(fake: Fake) -> None:
    fake.set_case("warn_fix")
    fake.form.widget("rows").setValue(500)
    fake.run()
    dialog = fake.panel.preflight_dialog
    assert dialog.texts()[:2] == ["Too many rows.", "A warning without a fix."]
    assert list(dialog.fix_buttons) == [0]
    dialog.reject()


@pytest.mark.parametrize(
    "case, problem",
    [
        ("badfix", "fix 'Zero rows' not offered - key 'rows': rows: 0 is below the minimum 1"),
        ("hugefix", "fix 'Huge' not offered - key 'big': the form cannot hold 3000000000 - its box takes "
                    "-2e+09 to 2e+09"),
        ("roundfix", "fix 'Fine' not offered - key 'ratio': the form cannot hold 0.1234567 - its box shows 6 "
                     "decimals"),
    ],
)
def test_a_fix_the_form_refuses_or_cannot_hold_is_not_offered(fake: Fake, case: str, problem: str) -> None:
    fake.set_case(case)
    fake.run()
    dialog = fake.panel.preflight_dialog
    assert dialog.fix_buttons == {} and dialog.texts()[:2] == ["w", problem]
    dialog.reject()


def test_a_fix_that_empties_a_required_field_stops_like_run(qtbot, fake: Fake) -> None:
    fake.set_case("emptyfix")
    fake.run()
    dialog = fake.panel.preflight_dialog
    kinds = started(fake)
    dialog.fix_buttons[0].click()
    qtbot.waitUntil(lambda: fake.panel.fill_line_text() == "Fill first: Site", timeout=5000)
    assert kinds == [] and fake.sent == [] and fake.panel.preflight_dialog is None


def test_closing_the_dialog_while_it_checks_again_cancels(qtbot, fake: Fake) -> None:
    fake.set_case("warn_fix_slow")
    fake.form.widget("rows").setValue(500)
    fake.run()
    dialog = fake.panel.preflight_dialog
    dialog.fix_buttons[0].click()
    assert dialog.is_busy() and not dialog.run_button.isEnabled() and dialog.cancel_button.isEnabled()
    assert fake.panel.command is not None
    with qtbot.waitSignal(fake.panel.command_finished, timeout=20000) as blocker:
        dialog.cancel_button.click()
    assert blocker.args[0].status == "cancelled"
    assert fake.sent == [] and fake.form.values()["rows"] == 100        # the fix stays
    assert fake.panel._status.text() == "The check was cancelled - nothing started; the fix stays in the form."


# --------------------------------------------------------------------------- #
# The check could not run
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "case, reason",
    [
        ("exit3", "the command exited with code 3"),
        ("nofile", "the command wrote no preflight.json"),
        ("garbage", "preflight.json is not UTF-8 text"),
        ("mismatch", "preflight.json says ok is false but lists no error"),
        ("adapter", "the command exited with code 2 - Config refused: K must be 2-5."),
        ("ask", "the command exited with code 1"),
    ],
)
def test_a_check_that_could_not_run_says_why(fake: Fake, case: str, reason: str) -> None:
    fake.set_case(case)
    outcome = fake.run()
    assert outcome.status == "failed" and outcome.reason == reason
    dialog = fake.panel.preflight_dialog
    assert dialog.headline.text() == COULD_NOT_RUN.format(reason)
    assert dialog.can_run and dialog.default_button() is dialog.cancel_button
    assert "the check before the run could not run: " + reason in fake.logs
    dialog.cancel_button.click()
    assert fake.sent == [] and fake.checks() == []


def test_run_anyway_after_a_check_that_could_not_run(fake: Fake) -> None:
    fake.set_case("exit3")
    fake.run()
    fake.panel.preflight_dialog.run_button.click()
    assert len(fake.sent) == 1


def test_a_question_fails_at_once_and_its_output_is_logged(fake: Fake) -> None:
    fake.set_case("ask")
    outcome = fake.run(timeout=15000)
    assert "EOFError" in outcome.output and any("EOFError" in line for line in fake.logs)
    fake.panel.preflight_dialog.reject()


def test_the_adapters_error_file_goes_to_the_log(fake: Fake) -> None:
    fake.set_case("adapter")
    fake.run()
    assert "--- adapter_error.txt ---" in fake.logs and "second line" in fake.logs
    fake.panel.preflight_dialog.reject()


def test_a_check_slower_than_the_limit_times_out(fake: Fake, monkeypatch) -> None:
    monkeypatch.setattr(engine_command, "TIMEOUT_S", 1.0)
    fake.set_case("sleep")
    outcome = fake.run()
    assert outcome.status == "failed" and outcome.reason == "it did not finish within 1 s"
    fake.panel.preflight_dialog.reject()


def test_the_default_limit_is_60_s() -> None:
    assert engine_command.TIMEOUT_S == 60.0


def test_a_python_that_cannot_start(fake: Fake, tmp_path: Path) -> None:
    fake.panel.set_python(str(tmp_path / "nowhere" / "python.exe"))
    outcome = fake.run()
    assert outcome.status == "failed" and outcome.reason.startswith("the command could not start (python.exe)")
    fake.panel.preflight_dialog.reject()


def test_without_a_project_folder_the_check_cannot_run(qtbot, tmp_path: Path) -> None:
    fake = Fake(qtbot, tmp_path, workspace=False)
    outcome = fake.run()
    assert outcome.reason == "no project folder is open"
    fake.panel.preflight_dialog.reject()


def test_a_large_output_does_not_stall_the_check(fake: Fake) -> None:
    fake.set_case("big_output")
    outcome = fake.run()
    assert outcome.status == "done" and len(fake.sent) == 1
    assert len(outcome.output.encode()) <= engine_command.OUTPUT_LIMIT


# --------------------------------------------------------------------------- #
# The busy line, Cancel, a refresh meanwhile, closing the window
# --------------------------------------------------------------------------- #


def test_the_busy_line_and_its_cancel(qtbot, fake: Fake) -> None:
    fake.set_case("sleep")
    with qtbot.waitSignal(fake.panel.command_started, timeout=5000):
        fake.panel._run_button.click()
    panel = fake.panel
    assert panel.busy_text() == "Checking before the run..."
    assert panel._busy_cancel.isVisible() and not panel._run_button.isEnabled()
    assert not panel._scroll.isEnabled() and not panel._engine_list.isEnabled()
    assert not panel._action_combo.isEnabled() and panel.form.isEnabled() is False
    panel._run_button.click()                                            # ignored while busy
    with qtbot.waitSignal(panel.command_finished, timeout=20000) as blocker:
        panel._busy_cancel.click()
    assert blocker.args[0].status == "cancelled"
    assert panel.busy_text() == "" and not panel._busy_cancel.isVisible()
    assert panel._run_button.isEnabled() and panel._scroll.isEnabled() and panel._engine_list.isEnabled()
    assert fake.sent == [] and panel.preflight_dialog is None
    assert panel._status.text() == "The check before the run was cancelled - nothing started."
    qtbot.waitUntil(lambda: fake.checks() == [], timeout=5000)           # Windows may hold it a moment


def test_cancel_at_once_after_run(qtbot, fake: Fake) -> None:
    """On Windows the process exists when start() returns (review PROCESS-3:
    the name no longer claims 'no pid yet'; see test_ui_engine_command for
    a cancel before the process has started)."""
    fake.set_case("sleep")
    with qtbot.waitSignal(fake.panel.command_finished, timeout=20000) as blocker:
        fake.panel._run_button.click()
        fake.panel.cancel_command()
    assert blocker.args[0].status == "cancelled" and fake.sent == []


def test_a_refresh_during_the_check_waits_for_its_end(qtbot, fake: Fake) -> None:
    fake.set_case("slow_clean")
    fake.form.widget("rows").setValue(77)
    form = fake.form
    with qtbot.waitSignal(fake.panel.command_finished, timeout=20000):
        fake.panel._run_button.click()
        fake.panel.set_artifacts([])                                     # a job finished meanwhile
        assert fake.panel.form is form                                   # held back
    assert len(fake.sent) == 1 and fake.sent[0].params["rows"] == 77
    assert fake.panel.form is not form                                   # rebuilt once it was over
    assert fake.panel.form.values()["rows"] == 77                        # A5: as it was


def test_a_refresh_while_the_dialog_is_open_waits_too(qtbot, fake: Fake) -> None:
    fake.set_case("warn")
    fake.run()
    form = fake.form
    fake.panel.set_artifacts([])
    assert fake.panel.form is form
    fake.panel.preflight_dialog.cancel_button.click()
    assert fake.panel.form is not form


def test_shutdown_stops_a_running_check(qtbot, fake: Fake) -> None:
    fake.set_case("sleep")
    with qtbot.waitSignal(fake.panel.command_started, timeout=5000):
        fake.panel._run_button.click()
    command = fake.panel.command
    assert command is not None and command.running
    finished: list = []
    command.finished.connect(finished.append)
    fake.panel.shutdown()
    assert fake.panel.command is None and fake.checks() == []
    qtbot.wait(50)
    assert finished == [] and fake.sent == []


def test_python_follows_the_provider(qtbot, fake: Fake) -> None:
    asked: list[int] = []

    def provider() -> str:
        asked.append(1)
        return sys.executable

    fake.panel.set_python(provider)
    fake.run()
    assert asked == [1]


# -- review of V8 ---------------------------------------------------------------------- #


def test_errors_win_over_a_token_the_contract_refuses(fake: Fake) -> None:
    fake.set_case("errors_win_nan")
    outcome = fake.run()
    assert outcome.status == "done"
    dialog = fake.panel.preflight_dialog
    assert not dialog.can_run and dialog.texts()[0] == "Blocked."
    assert "NaN is not a JSON number" in dialog.texts()[1]
    dialog.reject()


def test_the_could_not_run_line_shows_the_engines_text_unchanged(fake: Fake) -> None:
    fake.set_case("adapter_markup")
    outcome = fake.run()
    reason = "the command exited with code 2 - Config refused: <b>K</b> must be 2-5."
    assert outcome.reason == reason
    dialog = fake.panel.preflight_dialog
    assert dialog.headline.textFormat() == Qt.TextFormat.PlainText
    assert dialog.headline.text() == COULD_NOT_RUN.format(reason)
    assert fake.panel._status.textFormat() == Qt.TextFormat.PlainText
    dialog.reject()


def test_the_log_shows_the_adapters_utf8_text_beside_locale_output(fake: Fake) -> None:
    fake.set_case("adapter_accent")
    outcome = fake.run()
    assert outcome.reason == "the command exited with code 2 - Temp\u00e9rature n\u00e9gative refus\u00e9e"
    assert "r\u00e9sum\u00e9 20\u00b0C" in outcome.output
    assert outcome.output.endswith("--- adapter_error.txt ---\nTemp\u00e9rature n\u00e9gative refus\u00e9e\n")
    assert "Temp\u00e9rature n\u00e9gative refus\u00e9e" in fake.logs
    fake.panel.preflight_dialog.reject()


def test_a_cut_output_starts_at_a_line(fake: Fake) -> None:
    fake.set_case("big_accent")
    outcome = fake.run()
    assert outcome.output == "fin: d\u00e9j\u00e0 vu!\n"
    assert fake.logs[-1] == "fin: d\u00e9j\u00e0 vu!"
    fake.panel.preflight_dialog.reject()


@pytest.mark.parametrize("answer", [FILL_IT, A13_RUN_ANYWAY])
def test_a_fix_that_empties_a_confirm_field_asks_as_run_does(qtbot, fake: Fake, answer: str) -> None:
    fake.set_case("confirmfix")
    fake.run()
    dialog = fake.panel.preflight_dialog
    asked: list[str] = []

    def reply() -> None:
        box = QApplication.activeModalWidget()
        assert isinstance(box, QMessageBox)
        asked.append(box.text())
        next(b for b in box.buttons() if b.text() == answer).click()

    QTimer.singleShot(0, reply)
    if answer == FILL_IT:
        dialog.fix_buttons[0].click()
        assert asked == ["Tag is empty. It names the run."]
        assert fake.panel.preflight_dialog is None and fake.panel.command is None and fake.sent == []
    else:
        with qtbot.waitSignal(fake.panel.command_finished, timeout=20000):
            dialog.fix_buttons[0].click()
        assert asked == ["Tag is empty. It names the run."]
        assert fake.panel.preflight_dialog is dialog and len(fake.seen()) == 2
        dialog.reject()
    assert fake.form.values()["tag"] == ""


def test_a_held_back_refresh_keeps_the_outcomes_line(qtbot, fake: Fake) -> None:
    fake.set_case("exit3")
    fake.panel.set_artifacts([])                                         # not held back: nothing runs
    fake.run()
    fake.panel.set_artifacts([])                                         # held back: the dialog is open
    fake.panel.preflight_dialog.cancel_button.click()
    assert fake.panel._status.text() == "The run was not started."


@pytest.mark.parametrize("case, last", [("cr_progress", "ERROR: tile 3999 has no points"), ("long_line", "x END")])
def test_a_cut_output_keeps_its_last_line(fake: Fake, case: str, last: str) -> None:
    """Fix-check FC-PROCESS-1: progress lines ending in \\r, or one line longer
    than the kept 64 KB, still leave the last line in the log."""
    fake.set_case(case)
    outcome = fake.run()
    assert outcome.output.splitlines()[-1].endswith(last)
    assert fake.logs[-1].endswith(last)
    fake.panel.preflight_dialog.reject()
