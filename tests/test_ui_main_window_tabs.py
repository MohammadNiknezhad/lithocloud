"""Fix B (session V5, 2026-11-24): the Results tab gets room. Showing it
gives the middle zone two thirds of the splitter width; the Engine tab gets
its sizes back; a size dragged by hand is kept per tab for the session."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QSettings

from conftest import write_manifest
from lithocloud.core import create_project
from lithocloud.ui import settings
from lithocloud.ui.main_window import MainWindow

MANIFEST = 'id: lab\nname: Lab\nversion: "1.0"\nactions: [{id: a, label: A}]\nrun: {command: x}\n'


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch, tmp_path: Path):
    """Never the registry: both settings stores are throwaway INI files."""
    new_ini, legacy_ini = str(tmp_path / "lithocloud.ini"), str(tmp_path / "legacy.ini")
    monkeypatch.setattr(settings, "_store", lambda: QSettings(new_ini, QSettings.Format.IniFormat))
    monkeypatch.setattr(settings, "_legacy_store", lambda: QSettings(legacy_ini, QSettings.Format.IniFormat))


@pytest.fixture()
def window(qtbot, tmp_path: Path) -> MainWindow:
    write_manifest(tmp_path / "root" / "engines" / "lab", MANIFEST)
    win = MainWindow(create_project("Site", tmp_path / "project"), engines_root=tmp_path / "root")
    qtbot.addWidget(win)
    win.resize(1800, 800)
    win.show()
    qtbot.waitUntil(lambda: sum(win.splitter.sizes()) > 1000, timeout=5_000)
    return win


def test_the_results_tab_gets_two_thirds_and_the_engine_tab_its_sizes_back(window: MainWindow) -> None:
    engine_sizes = window.splitter.sizes()
    total = sum(engine_sizes)
    window.center_tabs.setCurrentWidget(window.results_view)
    tree, middle, jobs = window.splitter.sizes()
    assert abs(middle - total * 2 / 3) <= 30                         # roughly two thirds
    assert tree > 0 and jobs > 0
    assert abs(tree / (tree + jobs) - engine_sizes[0] / (engine_sizes[0] + engine_sizes[2])) < 0.1
    window.center_tabs.setCurrentWidget(window.engine_panel)
    assert window.splitter.sizes() == engine_sizes


def test_a_dragged_size_is_kept_per_tab(window: MainWindow) -> None:
    window.center_tabs.setCurrentWidget(window.results_view)
    total = sum(window.splitter.sizes())
    dragged_results = [300, total - 700, 400]
    window.splitter.setSizes(dragged_results)                        # what a drag leaves behind
    dragged_results = window.splitter.sizes()
    window.center_tabs.setCurrentWidget(window.engine_panel)
    dragged_engine = [500, 600, total - 1100]
    window.splitter.setSizes(dragged_engine)
    dragged_engine = window.splitter.sizes()
    window.center_tabs.setCurrentWidget(window.results_view)
    assert window.splitter.sizes() == dragged_results
    window.center_tabs.setCurrentWidget(window.engine_panel)
    assert window.splitter.sizes() == dragged_engine


def test_a_middle_already_wider_is_left_alone(window: MainWindow) -> None:
    """Review FIXES_DOCS-2: 'more width' never means less."""
    total = sum(window.splitter.sizes())
    window.splitter.setSizes([100, total - 300, 200])
    wide = window.splitter.sizes()
    window.center_tabs.setCurrentWidget(window.results_view)
    assert window.splitter.sizes() == wide


def test_collapsed_side_panes_stay_collapsed(window: MainWindow) -> None:
    total = sum(window.splitter.sizes())
    window.splitter.setSizes([0, total, 0])
    collapsed = window.splitter.sizes()
    window.center_tabs.setCurrentWidget(window.results_view)
    assert window.splitter.sizes() == collapsed


def test_opening_a_result_switches_with_the_room(window: MainWindow, monkeypatch) -> None:
    from lithocloud.ui import main_window

    total = sum(window.splitter.sizes())
    monkeypatch.setattr(main_window, "result_entry", lambda artifact, engines: None)
    monkeypatch.setattr(window.results_view, "show_entry", lambda entry: None)
    window.open_result(object())                                     # what a double-click calls
    assert window.center_tabs.currentWidget() is window.results_view
    assert abs(window.splitter.sizes()[1] - total * 2 / 3) <= 30
