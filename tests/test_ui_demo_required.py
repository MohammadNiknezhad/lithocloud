"""The _demo engine's required fields (amendment A13, 2026-11-24), on its
'progress' action: one required, one "confirm" with a note, one inside a
collapsed group, one hidden by visible_when."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication

from lithocloud.core import find_engines, load_params
from lithocloud.ui import settings
from lithocloud.ui.engine_panel import RUN_ANYWAY, EnginePanel
from lithocloud.ui.param_form import REQUIRED_MARK


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch, tmp_path: Path):
    """Never the registry: a collapsed group's state is a setting."""
    new_ini, legacy_ini = str(tmp_path / "lithocloud.ini"), str(tmp_path / "legacy.ini")
    monkeypatch.setattr(settings, "_store", lambda: QSettings(new_ini, QSettings.Format.IniFormat))
    monkeypatch.setattr(settings, "_legacy_store", lambda: QSettings(legacy_ini, QSettings.Format.IniFormat))


@pytest.fixture(autouse=True)
def no_dialog_left_open(qtbot):
    """A dialog nobody answers would hang the suite (review TESTS-2): any
    modal box open for more than 3 s is closed (= Fill it) and the test
    fails at its end."""
    stuck: list[str] = []
    first_seen: dict[int, float] = {}

    def check() -> None:
        box = QApplication.activeModalWidget()
        if box is None:
            return
        since = first_seen.setdefault(id(box), time.monotonic())
        if time.monotonic() - since > 3.0:
            stuck.append(getattr(box, "text", lambda: str(box))())
            box.reject()

    timer = QTimer()
    timer.setInterval(250)
    timer.timeout.connect(check)
    timer.start()
    yield
    timer.stop()
    assert stuck == [], "a dialog was left open: {0}".format(stuck)


@pytest.fixture()
def panel(qtbot, repo_root: Path) -> EnginePanel:
    widget = EnginePanel()
    qtbot.addWidget(widget)
    demo = [e for e in find_engines(repo_root, include_private=True) if e.id == "demo"]
    widget.set_engines(demo)
    widget._action_combo.setCurrentIndex([a.id for a in demo[0].actions].index("progress"))
    widget.resize(520, 700)
    widget.show()
    return widget


def test_the_demo_declares_the_four_cases(repo_root: Path) -> None:
    spec = load_params(repo_root / "engines" / "_demo" / "params_progress.json")
    kinds = {f.key: f.required for f in spec if f.required}
    assert kinds == {"site": True, "tag": "confirm", "expert_note": True, "operator": True}
    assert spec.field("tag").required_note
    assert spec.field("operator").group == "Details" and spec.is_collapsed("Details")
    assert spec.field("expert_note").visible_when.field == "mode"
    other = load_params(repo_root / "engines" / "_demo" / "params_run.json")
    assert not any(f.required for f in other)                     # the other actions: none


def test_the_demo_form_marks_them_and_run_waits(qtbot, panel: EnginePanel) -> None:
    form = panel.form
    assert form.label_widget("site").text() == "Site name" + REQUIRED_MARK
    assert form.is_marked_empty("site") and form.is_marked_empty("tag")
    assert not form.is_marked_empty("expert_note")                # hidden
    assert form.section("Details").title() == "Details" + REQUIRED_MARK
    sent: list = []
    panel.run_requested.connect(sent.append)
    panel._run_button.click()
    assert sent == [] and panel.fill_line_text() == "Fill first: Site name, Operator"
    form.widget("site").setText("Francon")
    form.widget("operator").setText("M. N.")
    clicked: list = []

    def run_anyway() -> None:
        box = QApplication.activeModalWidget()
        clicked.append(box.text())
        for button in box.buttons():
            if button.text() == RUN_ANYWAY:
                button.click()
                return
        box.reject()                                                # not found: never hang

    QTimer.singleShot(0, run_anyway)
    panel._run_button.click()
    assert clicked == ["Run tag is empty. It names this run's summary; leave it empty for a quick test."]
    assert len(sent) == 1
