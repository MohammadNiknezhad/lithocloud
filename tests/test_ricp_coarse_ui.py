"""ricp-engine 0.5.0 UI (2026-09-24): coarse selectors, the optional scanner
guide, conditional visibility, typed engine fields, and cancellation.

Mapping is tested three ways: through the REAL form built from the params
files (what the operator clicks), through the adapter (params -> kwargs), and
- where installed - through the REAL ricp_engine / ricp_project config
classes (construction and ``to_argv`` only, never a registration).
"""

from __future__ import annotations

import importlib.util
import json
import sys
import threading
import types
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from lithocloud.core import load_manifest, load_params
from lithocloud.ui.param_form import ParamForm

REPO_ROOT = Path(__file__).resolve().parents[1]
ENGINE_DIR = REPO_ROOT / "engines" / "ricp"
PAIR = ENGINE_DIR / "params_register.json"
PROJECT = ENGINE_DIR / "params_project.json"


def _load_adapter():
    spec = importlib.util.spec_from_file_location("ricp_adapter_coarse", ENGINE_DIR / "adapter.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


adapter = _load_adapter()

real_engine = pytest.mark.skipif(
    importlib.util.find_spec("ricp_engine") is None, reason="ricp_engine not installed"
)
real_project = pytest.mark.skipif(
    importlib.util.find_spec("ricp_project") is None, reason="ricp_project not installed"
)

MODE_LABELS = (
    "Automatic — recommended",
    "Manual point picking",
    "None / clouds already approximately aligned",
)
REVIEW_LABELS = (
    "Always — recommended",
    "Only when automatic result is poor",
    "Never",
)


def pair_defaults() -> dict:
    return load_params(PAIR).defaults()


def project_defaults() -> dict:
    return load_params(PROJECT).defaults()


@pytest.fixture()
def pair_form(qtbot) -> ParamForm:
    form = ParamForm(load_params(PAIR))
    qtbot.addWidget(form)
    form.show()
    return form


@pytest.fixture()
def project_form(qtbot) -> ParamForm:
    form = ParamForm(load_params(PROJECT))
    qtbot.addWidget(form)
    form.show()
    return form


def choose(form: ParamForm, key: str, label: str) -> None:
    combo = form.widget(key)
    index = combo.findText(label)
    assert index >= 0, (key, label)
    combo.setCurrentIndex(index)


def pair_kwargs(values: dict, tmp_path: Path, **extra) -> dict:
    return adapter.build_config_kwargs(values, "r.las", "a.las", tmp_path, **extra)


# --------------------------------------------------------------------------- #
# 1. Coarse selectors
# --------------------------------------------------------------------------- #


def test_the_selectors_show_the_requested_labels(pair_form: ParamForm, project_form: ParamForm) -> None:
    for form in (pair_form, project_form):
        mode = form.widget("coarse_mode")
        assert tuple(mode.itemText(i) for i in range(mode.count())) == MODE_LABELS
        assert mode.currentText() == MODE_LABELS[0]
    review = pair_form.widget("coarse_review")
    assert tuple(review.itemText(i) for i in range(review.count())) == REVIEW_LABELS
    assert review.currentText() == REVIEW_LABELS[0]
    assert pair_form.label_widget("coarse_mode").text() == "Coarse registration mode"
    assert pair_form.label_widget("coarse_review").text() == "Coarse review"


@pytest.mark.parametrize(
    ("label", "engine_value"),
    [(MODE_LABELS[0], "auto"), (MODE_LABELS[1], "gui"), (MODE_LABELS[2], "none")],
)
def test_each_mode_label_maps_to_its_engine_value(
    pair_form: ParamForm, project_form: ParamForm, tmp_path: Path, label: str, engine_value: str
) -> None:
    choose(pair_form, "coarse_mode", label)
    values = pair_form.values()
    assert values["coarse_mode"] == engine_value          # params.json keeps the engine value
    assert pair_kwargs(values, tmp_path)["coarse_mode"] == engine_value

    choose(project_form, "coarse_mode", label)
    kwargs, _ = adapter.build_project_kwargs(project_form.values(), "r.las", ["a.las"], tmp_path)
    assert kwargs["coarse_mode"] == engine_value


@pytest.mark.parametrize(
    ("label", "engine_value"),
    [(REVIEW_LABELS[0], "always"), (REVIEW_LABELS[1], "if-poor"), (REVIEW_LABELS[2], "never")],
)
def test_each_review_label_maps_to_its_engine_value(
    pair_form: ParamForm, tmp_path: Path, label: str, engine_value: str
) -> None:
    choose(pair_form, "coarse_review", label)
    assert pair_kwargs(pair_form.values(), tmp_path)["coarse_review"] == engine_value


def test_automatic_pair_mode_defaults_to_review_always(pair_form: ParamForm, tmp_path: Path) -> None:
    values = pair_form.values()
    assert (values["coarse_mode"], values["coarse_review"]) == ("auto", "always")
    kwargs = pair_kwargs(values, tmp_path)
    assert (kwargs["coarse_mode"], kwargs["coarse_review"]) == ("auto", "always")


@real_engine
def test_automatic_always_reaches_the_real_engine_as_typed_options(tmp_path: Path) -> None:
    import ricp_engine

    ref, ali = tmp_path / "ref.las", tmp_path / "ali.las"
    ref.write_bytes(b"x")
    ali.write_bytes(b"x")
    config = ricp_engine.RegistrationConfig(
        **adapter.build_config_kwargs(pair_defaults(), str(ref), str(ali), tmp_path / "run")
    )
    argv = config.to_argv()
    assert argv[argv.index("--coarse-mode") + 1] == "auto"
    assert argv[argv.index("--coarse-review") + 1] == "always"
    assert config.extra_arguments == ()


def test_manual_mode_hides_review_and_always_passes_always(pair_form: ParamForm, tmp_path: Path) -> None:
    """Manual picking's own three-view window IS the review; the hidden
    selector's value - even 'Never' - never reaches the engine."""
    choose(pair_form, "coarse_review", REVIEW_LABELS[2])
    choose(pair_form, "coarse_mode", MODE_LABELS[1])
    assert not pair_form.is_visible("coarse_review")
    assert pair_form.values()["coarse_review"] == "never"        # kept, hidden
    kwargs = pair_kwargs(pair_form.values(), tmp_path)
    assert (kwargs["coarse_mode"], kwargs["coarse_review"]) == ("gui", "always")


def test_review_is_shown_for_automatic_and_none(pair_form: ParamForm) -> None:
    for label in (MODE_LABELS[0], MODE_LABELS[2]):
        choose(pair_form, "coarse_mode", label)
        assert pair_form.is_visible("coarse_review"), label


def test_accept_poor_coarse_only_with_never(pair_form: ParamForm, tmp_path: Path) -> None:
    pair_form.widget("accept_poor_coarse").setChecked(True)
    for label, visible, forwarded in (
        (REVIEW_LABELS[0], False, False),
        (REVIEW_LABELS[1], False, False),
        (REVIEW_LABELS[2], True, True),
    ):
        choose(pair_form, "coarse_review", label)
        assert pair_form.is_visible("accept_poor_coarse") is visible, label
        assert pair_kwargs(pair_form.values(), tmp_path)["accept_poor_coarse"] is forwarded, label
    choose(pair_form, "coarse_mode", MODE_LABELS[1])           # manual: review hidden too
    assert not pair_form.is_visible("accept_poor_coarse")
    assert pair_kwargs(pair_form.values(), tmp_path)["accept_poor_coarse"] is False


# --------------------------------------------------------------------------- #
# Projects: automatic coarse needs review "always" - enforced, not offered
# --------------------------------------------------------------------------- #


def test_the_project_form_cannot_express_another_review(project_form: ParamForm) -> None:
    assert "coarse_review" not in project_form.spec.keys
    assert "coarse_review" not in project_form.values()
    help_text = project_form.spec.field("coarse_mode").help
    assert "always 'Always' for projects" in help_text and "enforced" in help_text


@pytest.mark.parametrize("injected", ["never", "if-poor", "", None, "always"])
@pytest.mark.parametrize("mode", ["auto", "gui", "none"])
def test_automatic_project_mode_cannot_run_without_review_always(
    tmp_path: Path, mode: str, injected
) -> None:
    """Even a stale or hand-edited params.json cannot build auto + not-always."""
    params = {**project_defaults(), "coarse_mode": mode, "coarse_review": injected}
    kwargs, _ = adapter.build_project_kwargs(params, "r.las", ["a.las", "b.las"], tmp_path)
    assert kwargs["coarse_review"] == "always"


@real_project
def test_the_real_project_config_accepts_every_mode_as_built(tmp_path: Path) -> None:
    import ricp_project

    ref, a1 = tmp_path / "REF.las", tmp_path / "s1.las"
    ref.write_bytes(b"x")
    a1.write_bytes(b"x")
    for mode in ("auto", "gui", "none"):
        kwargs, _ = adapter.build_project_kwargs(
            {**project_defaults(), "coarse_mode": mode}, str(ref), [str(a1)], tmp_path / "run")
        config = ricp_project.RegistrationProjectConfig(**kwargs)
        config.validate()
        assert config.coarse_review == "always"


# --------------------------------------------------------------------------- #
# 2. Scanner-position guide
# --------------------------------------------------------------------------- #


def test_the_guide_is_off_by_default_and_its_rows_hidden(pair_form: ParamForm, project_form: ParamForm) -> None:
    assert pair_form.values()["show_scanner_positions"] is False
    for key in ("reference_scanner_positions", "align_scanner_positions"):
        assert not pair_form.is_visible(key)
    assert not project_form.is_visible("scanner_positions")
    help_text = pair_form.spec.field("show_scanner_positions").help
    assert help_text.startswith(
        "Optional display guide for stationary TLS scans. Scanner positions are never used "
        "as registration constraints. Leave disabled for ALS, mobile mapping, or datasets "
        "without a meaningful fixed scanner position."
    )
    pair_form.widget("show_scanner_positions").setChecked(True)
    for key in ("reference_scanner_positions", "align_scanner_positions"):
        assert pair_form.is_visible(key)


def test_disabled_guide_passes_empty_scanner_values(tmp_path: Path) -> None:
    kwargs = pair_kwargs(pair_defaults(), tmp_path)
    assert kwargs["reference_scanner_positions"] == ()
    assert kwargs["align_scanner_positions"] == ()
    project, _ = adapter.build_project_kwargs(project_defaults(), "r.las", ["a.las"], tmp_path)
    assert project["scanner_positions"] is None                 # not passed = engine default


@pytest.mark.parametrize(
    "junk",
    [
        [[1.0, 2.0, 3.0]],                        # valid but stale
        [["x", "y"]],                             # hand-edited nonsense
        "not even a list",
        [[float("nan"), 0, 0]],
    ],
)
def test_hidden_stale_scanner_values_do_not_block_a_run(tmp_path: Path, junk) -> None:
    pair = {**pair_defaults(), "show_scanner_positions": False,
            "reference_scanner_positions": junk, "align_scanner_positions": junk}
    kwargs = pair_kwargs(pair, tmp_path)
    assert kwargs["reference_scanner_positions"] == () == kwargs["align_scanner_positions"]
    project = {**project_defaults(), "show_scanner_positions": False, "scanner_positions": junk}
    kwargs, _ = adapter.build_project_kwargs(project, "r.las", ["a.las"], tmp_path)
    assert kwargs["scanner_positions"] is None


def test_hidden_rows_entered_in_the_form_are_kept_but_not_sent(pair_form: ParamForm, tmp_path: Path) -> None:
    pair_form.widget("show_scanner_positions").setChecked(True)
    pair_form.widget("reference_scanner_positions").add_position(10.2, 5.4, 1.7)
    pair_form.widget("show_scanner_positions").setChecked(False)
    values = pair_form.values()
    assert values["reference_scanner_positions"] == [[10.2, 5.4, 1.7]]     # saved to params.json
    assert pair_kwargs(values, tmp_path)["reference_scanner_positions"] == ()


def test_enabled_pair_scanner_values_map_to_the_typed_fields(pair_form: ParamForm, tmp_path: Path) -> None:
    pair_form.widget("show_scanner_positions").setChecked(True)
    pair_form.widget("reference_scanner_positions").add_position(607700.2, 5047900.4, 122.1)
    pair_form.widget("reference_scanner_positions").add_position(607710.0, 5047910.0, 122.5)
    pair_form.widget("align_scanner_positions").add_position(607706.8, 5047893.0, 121.8)
    kwargs = pair_kwargs(pair_form.values(), tmp_path)
    assert kwargs["reference_scanner_positions"] == (
        (607700.2, 5047900.4, 122.1), (607710.0, 5047910.0, 122.5))
    assert kwargs["align_scanner_positions"] == ((607706.8, 5047893.0, 121.8),)
    assert kwargs["extra_arguments"] == ()                     # typed, never extra args


@real_engine
def test_enabled_scanner_values_reach_the_real_engine_as_separate_tokens(tmp_path: Path) -> None:
    import ricp_engine

    ref, ali = tmp_path / "ref.las", tmp_path / "ali.las"
    ref.write_bytes(b"x")
    ali.write_bytes(b"x")
    params = {**pair_defaults(), "show_scanner_positions": True,
              "reference_scanner_positions": [[10.2, 5.4, 1.7]],
              "align_scanner_positions": [[-2.0, 8.1, 1.6], [3.0, 4.0, 1.5]]}
    config = ricp_engine.RegistrationConfig(
        **adapter.build_config_kwargs(params, str(ref), str(ali), tmp_path / "run"))
    config.validate()
    argv = config.to_argv()
    i = argv.index("--reference-scanner-position")
    assert argv[i:i + 4] == ["--reference-scanner-position", "10.2", "5.4", "1.7"]
    j = argv.index("--align-scanner-position")
    assert argv[j:j + 8] == ["--align-scanner-position", "-2.0", "8.1", "1.6",
                             "--align-scanner-position", "3.0", "4.0", "1.5"]
    assert config.extra_arguments == ()


def test_the_guide_on_with_no_position_asks_for_manual_entry(tmp_path: Path) -> None:
    with pytest.raises(adapter.AdapterError, match="never estimated from the point cloud"):
        pair_kwargs({**pair_defaults(), "show_scanner_positions": True}, tmp_path)
    with pytest.raises(adapter.AdapterError, match="Type each station's X Y Z by hand"):
        adapter.build_project_kwargs({**project_defaults(), "show_scanner_positions": True},
                                     "r.las", ["a.las"], tmp_path)


def test_only_one_side_may_have_positions(tmp_path: Path) -> None:
    kwargs = pair_kwargs({**pair_defaults(), "show_scanner_positions": True,
                          "align_scanner_positions": [[1, 2, 3]]}, tmp_path)
    assert kwargs["reference_scanner_positions"] == ()
    assert kwargs["align_scanner_positions"] == ((1.0, 2.0, 3.0),)


@pytest.mark.parametrize(
    ("rows", "message"),
    [([[1, 2]], r"\[x, y, z\]"), ([[1, "x", 3]], "not a number"),
     ([[1, float("inf"), 3]], "not a finite number"), ([[True, 2, 3]], "not a number")],
)
def test_enabled_bad_pair_rows_are_refused_before_the_engine(tmp_path: Path, rows, message) -> None:
    with pytest.raises(adapter.AdapterError, match=message):
        pair_kwargs({**pair_defaults(), "show_scanner_positions": True,
                     "reference_scanner_positions": rows}, tmp_path)


def test_project_scanner_values_map_in_scan_order_with_none(project_form: ParamForm, tmp_path: Path) -> None:
    project_form.widget("show_scanner_positions").setChecked(True)
    rows = project_form.widget("scanner_positions")
    rows.add_position(3.1, 8.0, 1.6, index=1)          # entered out of order
    rows.add_position(10.2, 5.4, 1.7, index=0)
    rows.add_position(14.8, 9.2, 1.7, index=3)
    kwargs, _ = adapter.build_project_kwargs(
        project_form.values(), "ref.las", ["a1.las", "a2.las", "a3.las"], tmp_path)
    assert kwargs["scanner_positions"] == [
        (10.2, 5.4, 1.7),      # REF, scan 0
        (3.1, 8.0, 1.6),       # align 1
        None,                  # align 2: e.g. ALS - no station
        (14.8, 9.2, 1.7),      # align 3
    ]


@pytest.mark.parametrize(
    ("rows", "message"),
    [([[3, 1, 2, 3]], "scan 3 is outside 0..2"), ([[1, 1, 2, 3], [1, 4, 5, 6]], "more than one"),
     ([[-1, 1, 2, 3]], "whole number >= 0"), ([[1, 2, 3]], r"\[scan, x, y, z\]")],
)
def test_bad_project_rows_are_refused_before_the_engine(tmp_path: Path, rows, message) -> None:
    with pytest.raises(adapter.AdapterError, match=message):
        adapter.build_project_kwargs({**project_defaults(), "show_scanner_positions": True,
                                      "scanner_positions": rows}, "r.las", ["a.las", "b.las"], tmp_path)


@real_project
def test_project_scanner_values_reach_each_pair_of_the_real_engine(tmp_path: Path) -> None:
    import ricp_project

    ref, a1, a2 = tmp_path / "REF.las", tmp_path / "s1.las", tmp_path / "s2.las"
    for p in (ref, a1, a2):
        p.write_bytes(b"x")
    params = {**project_defaults(), "show_scanner_positions": True,
              "scanner_positions": [[0, 10.2, 5.4, 1.7], [2, 14.8, 9.2, 1.7]]}
    kwargs, _ = adapter.build_project_kwargs(params, str(ref), [str(a1), str(a2)], tmp_path / "run")
    config = ricp_project.RegistrationProjectConfig(**kwargs)
    config.validate()
    first = config.pair_config(ref, a1, tmp_path / "p1", fixed_index=0, moving_index=1)
    second = config.pair_config(ref, a2, tmp_path / "p2", fixed_index=0, moving_index=2)
    assert first.reference_scanner_positions == ((10.2, 5.4, 1.7),)
    assert first.align_scanner_positions == ()                          # scan 1: None
    assert second.align_scanner_positions == ((14.8, 9.2, 1.7),)
    assert first.extra_arguments == ()


# --------------------------------------------------------------------------- #
# 5. Conditional visibility and hidden values
# --------------------------------------------------------------------------- #


def test_only_the_selected_methods_parameters_are_shown(pair_form: ParamForm) -> None:
    plane, m3c2 = ("plane_radius",), ("m3c2_core_points", "m3c2_normal_radius",
                                      "m3c2_projection_radius", "m3c2_scale_mode")
    for method, shown, hidden in (("paper-c2c", (), plane + m3c2),
                                  ("local-plane", plane, m3c2),
                                  ("m3c2", m3c2, plane),
                                  ("all", plane + m3c2, ())):
        pair_form.set_values({**pair_form.values(), "fine_method": method})
        for key in shown:
            assert pair_form.is_visible(key), (method, key)
        for key in hidden:
            assert not pair_form.is_visible(key), (method, key)


def test_frequent_parameters_are_in_the_main_section_limits_in_advanced() -> None:
    for path in (PAIR, PROJECT):
        spec = load_params(path)
        main = [f.key for f in spec.fields_in(None)]
        for key in ("plane_radius", "m3c2_core_points", "m3c2_normal_radius",
                    "m3c2_projection_radius", "m3c2_scale_mode"):
            assert key in main, (path.name, key)
        advanced = [f.key for f in spec.fields_in("Advanced")]
        for key in ("m3c2_max_depth", "m3c2_max_scale_factor", "m3c2_max_levels",
                    "target_points", "max_registration_points", "max_evaluation_points",
                    "dense_report_points"):
            assert key in advanced, (path.name, key)


def test_switching_methods_keeps_values_but_hidden_ones_never_reach_the_engine(
    pair_form: ParamForm, tmp_path: Path
) -> None:
    pair_form.set_values({**pair_form.values(), "fine_method": "local-plane",
                          "plane_radius": "0.35"})
    pair_form.set_values({**pair_form.values(), "fine_method": "m3c2", "m3c2_core_points": "8000"})
    values = pair_form.values()
    assert values["plane_radius"] == "0.35"                       # preserved
    assert pair_kwargs(values, tmp_path)["extra_arguments"] == ("--m3c2-core-points", "8000")
    pair_form.set_values({**values, "fine_method": "local-plane"})
    values = pair_form.values()
    assert values["m3c2_core_points"] == "8000"                   # preserved
    assert pair_kwargs(values, tmp_path)["extra_arguments"] == ("--plane-radius", "0.35")


def test_switching_from_multiway_to_independent_ignores_hidden_edges(
    project_form: ParamForm, tmp_path: Path
) -> None:
    choose_value = project_form.widget("mode")
    choose_value.setCurrentIndex(choose_value.findData("multiway"))
    assert project_form.is_visible("overlap_edges")
    edges = project_form.widget("overlap_edges")
    assert edges.add_edge(0, 1) and edges.add_edge(1, 2) and edges.add_edge(2, 0)
    multi, _ = adapter.build_project_kwargs(project_form.values(), "r.las", ["a.las", "b.las"], tmp_path)
    assert multi["overlap_edges"] == [(0, 1), (1, 2), (2, 0)]

    choose_value.setCurrentIndex(choose_value.findData("independent"))
    assert not project_form.is_visible("overlap_edges")
    values = project_form.values()
    assert values["overlap_edges"] == [[0, 1], [1, 2], [2, 0]]     # kept in params.json
    kwargs, notes = adapter.build_project_kwargs(values, "r.las", ["a.las", "b.las"], tmp_path)
    assert kwargs["mode"] == "independent" and kwargs["overlap_edges"] == []
    assert any("were not used" in note for note in notes)


def test_a_broken_hidden_edge_list_does_not_block_independent_mode(tmp_path: Path) -> None:
    params = {**project_defaults(), "mode": "independent", "overlap_edges": [[0, 0], [5, 9]]}
    kwargs, _ = adapter.build_project_kwargs(params, "r.las", ["a.las"], tmp_path)
    assert kwargs["overlap_edges"] == []


# --------------------------------------------------------------------------- #
# 4. extra_arguments stays clean
# --------------------------------------------------------------------------- #


def test_extra_arguments_hold_no_quotes_commas_or_scanner_values(tmp_path: Path) -> None:
    params = {**pair_defaults(), "fine_method": "all", "plane_radius": "0.35",
              "m3c2_core_points": "8000", "m3c2_normal_radius": "0.9",
              "m3c2_projection_radius": "0.6", "m3c2_scale_mode": "fixed",
              "show_scanner_positions": True,
              "reference_scanner_positions": [[607700.2, 5047900.4, 122.1]],
              "align_scanner_positions": [[607706.8, 5047893.0, 121.8]]}
    extras = pair_kwargs(params, tmp_path)["extra_arguments"]
    assert extras                                                 # method flags present
    for token in extras:
        assert isinstance(token, str)
        for bad in ('"', "'", ",", " "):
            assert bad not in token, (token, bad)
    joined = " ".join(extras)
    assert "scanner" not in joined and "coarse" not in joined and "607700" not in joined

    project = {**project_defaults(), "fine_method": "m3c2", "m3c2_core_points": "8000",
               "show_scanner_positions": True, "scanner_positions": [[0, 1.5, 2.5, 3.5]]}
    kwargs, _ = adapter.build_project_kwargs(project, "r.las", ["a.las"], tmp_path)
    for token in kwargs["extra_arguments"]:
        for bad in ('"', "'", ",", " "):
            assert bad not in token, (token, bad)
    assert "scanner" not in " ".join(kwargs["extra_arguments"])


# --------------------------------------------------------------------------- #
# 4 + 6. Execution: separate process, main thread, cancellation
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class _Config:
    reference: str
    align: str
    output_directory: str
    fine_method: str = "all"
    stability_seeds: tuple = (0, 1, 2)
    seed: int = 0
    reference_precision_mm: float = 0.0
    align_precision_mm: float = 0.0
    registration_uncertainty_mm: object = None
    coarse_mode: str = "auto"
    coarse_review: str = "never"
    accept_poor_coarse: bool = False
    coarse_matrix: object = None
    coarse_parameters: object = None
    reference_scanner_positions: tuple = ()
    align_scanner_positions: tuple = ()
    fit_tilt: bool = True
    target_points: object = "auto"
    max_registration_points: int = 1_500_000
    max_evaluation_points: int = 500_000
    dense_report_points: object = "auto"
    overlap: object = "auto"
    report_thresholds_mm: str = "auto"
    comparison_equivalence_mm: object = "auto"
    extra_arguments: tuple = ()

    def validate(self) -> None:
        pass


@dataclass(frozen=True)
class _Result:
    status: str
    exit_code: int
    run_directory: object = None
    methods: dict = field(default_factory=dict)
    recommended_method: object = None
    comparison_outcome: object = None
    artifacts: dict = field(default_factory=dict)
    log: str = ""
    error_message: object = None

    @property
    def succeeded(self) -> bool:
        return self.status == "completed" and self.exit_code == 0

    def as_dict(self) -> dict:
        return {"status": self.status, "exit_code": self.exit_code}


@pytest.fixture()
def stub_engine(monkeypatch):
    stub = types.ModuleType("ricp_engine")
    stub.ENGINE_API_VERSION = "0.5.0"
    stub.RegistrationConfig = _Config
    stub.RICPConfigurationError = ValueError
    stub.calls = []
    stub.result = None

    def run_registration(config, on_progress=None):
        stub.calls.append((config, threading.current_thread() is threading.main_thread()))
        return stub.result

    stub.run_registration = run_registration
    monkeypatch.setitem(sys.modules, "ricp_engine", stub)
    return stub


def run_pair(tmp_path: Path, stub, result, **params) -> tuple[int, Path]:
    run_dir = tmp_path / "run"
    run_dir.mkdir(exist_ok=True)
    ref, ali = tmp_path / "ref.las", tmp_path / "ali.las"
    ref.write_bytes(b"x")
    ali.write_bytes(b"x")
    params_file = tmp_path / "params.json"
    params_file.write_text(json.dumps({**pair_defaults(), **params}), encoding="utf-8")
    stub.result = result
    rc = adapter.main(["register", "--params", str(params_file), "--out", str(run_dir),
                       "--reference=" + str(ref), "--align=" + str(ali), "--coarse-artifact="])
    return rc, run_dir


def test_the_engine_runs_on_the_adapter_process_main_thread(tmp_path: Path, stub_engine) -> None:
    run_pair(tmp_path, stub_engine, _Result(status="failed", exit_code=2))
    ((config, on_main_thread),) = stub_engine.calls
    assert on_main_thread                          # Tk needs it: never a worker thread
    assert (config.coarse_mode, config.coarse_review) == ("auto", "always")
    source = (ENGINE_DIR / "adapter.py").read_text(encoding="utf-8")
    for forbidden in ("import threading", "Thread(", "concurrent.futures", "QThread"):
        assert forbidden not in source, forbidden


def test_the_pair_action_stays_a_separate_background_process() -> None:
    """Live log + the engine's own window from the QProcess child (verified
    on this machine 2026-09-24); projects keep their own console."""
    engine = load_manifest(ENGINE_DIR)
    assert engine.action("register").interactive is False
    assert engine.action("register_project").interactive is True
    assert engine.run.command.startswith("{python} adapter.py")


def test_a_coarse_window_cancel_is_reported_as_cancellation(tmp_path: Path, stub_engine, capsys) -> None:
    native = tmp_path / "run" / "run_x"
    native.mkdir(parents=True)
    overlay = native / "coarse_overlay_isometric.png"
    overlay.write_bytes(b"png")
    rc, run_dir = run_pair(tmp_path, stub_engine, _Result(
        status="cancelled", exit_code=1, run_directory=native,
        artifacts={"coarse_overlay_isometric": overlay}))
    assert rc == 1                                  # non-zero: nothing registers
    assert not (run_dir / "adapter_error.txt").exists()
    assert not (run_dir / "outputs.json").exists()
    text = (run_dir / "adapter_cancelled.txt").read_text(encoding="utf-8")
    assert text.startswith("CANCELLED by the operator in the coarse window")
    assert "fine registration was not run" in text
    assert str(overlay) in text
    out = capsys.readouterr().out
    assert "CANCELLED by the operator" in out and "ERROR" not in out


def test_a_real_failure_is_still_a_failure(tmp_path: Path, stub_engine) -> None:
    rc, run_dir = run_pair(tmp_path, stub_engine, _Result(status="failed", exit_code=2,
                                                          error_message="boom"))
    assert rc == 2
    assert "boom" in (run_dir / "adapter_error.txt").read_text(encoding="utf-8")
    assert not (run_dir / "adapter_cancelled.txt").exists()


def test_the_log_says_where_the_coarse_window_opens(tmp_path: Path, stub_engine, capsys) -> None:
    run_pair(tmp_path, stub_engine, _Result(status="failed", exit_code=2))
    out = capsys.readouterr().out
    assert "three-view coarse confirmation window opens as a separate window" in out


def test_notes_per_coarse_setting() -> None:
    notes = adapter.pair_notes({"coarse_mode": "gui", "coarse_review": "always"})
    assert "point-picking window, then the three-view window" in notes[0]
    assert "only if the automatic result is poor" not in " ".join(notes)
    notes = adapter.pair_notes({"coarse_mode": "auto", "coarse_review": "if-poor"})
    assert "if the automatic result is poor" in notes[0]
    assert adapter.pair_notes({"coarse_mode": "none", "coarse_review": "if-poor"}) == []
    notes = adapter.pair_notes({"coarse_mode": "auto", "coarse_review": "never",
                                "reference_scanner_positions": ((1.0, 2.0, 3.0),)})
    assert len(notes) == 1 and "no coarse window will open" in notes[0]


@pytest.mark.parametrize("value", [-0.000012, -1e-05, -1e16, -2.5e-07])
def test_a_negative_exponent_coordinate_is_refused_before_the_engine(tmp_path: Path, value) -> None:
    """ricp.py's argparse reads '-1.2e-05' as an option flag, so the whole run
    would fail with exit 2; the adapter refuses it up front (never rounds it)."""
    with pytest.raises(adapter.AdapterError, match="exponent form"):
        pair_kwargs({**pair_defaults(), "show_scanner_positions": True,
                     "reference_scanner_positions": [[value, 0.0, 1.5]]}, tmp_path)
    with pytest.raises(adapter.AdapterError, match="exponent form"):
        adapter.build_project_kwargs({**project_defaults(), "show_scanner_positions": True,
                                      "scanner_positions": [[1, 1.0, value, 2.0]]},
                                     "r.las", ["a.las"], tmp_path)


@pytest.mark.parametrize("value", [-0.0001, -0.0, 1e-05, 1e16, -5.5, 0.0, -607700.25])
def test_coordinates_the_engine_can_read_pass_unchanged(tmp_path: Path, value) -> None:
    kwargs = pair_kwargs({**pair_defaults(), "show_scanner_positions": True,
                          "align_scanner_positions": [[value, 1.0, 2.0]]}, tmp_path)
    assert kwargs["align_scanner_positions"] == ((value, 1.0, 2.0),)


@real_engine
def test_every_accepted_coordinate_survives_the_real_engine_argument_parser(tmp_path: Path) -> None:
    """End-to-end proof for the guard: to_argv -> ricp.py's own parser."""
    import ricp
    import ricp_engine

    ref, ali = tmp_path / "ref.las", tmp_path / "ali.las"
    ref.write_bytes(b"x")
    ali.write_bytes(b"x")
    rows = [[-0.0001, -0.0, 1e-05], [1e16, -5.5, -607700.25]]
    params = {**pair_defaults(), "show_scanner_positions": True,
              "reference_scanner_positions": rows}
    argv = ricp_engine.RegistrationConfig(
        **adapter.build_config_kwargs(params, str(ref), str(ali), tmp_path / "run")).to_argv()
    captured = {}
    original = ricp.argparse.ArgumentParser.parse_args

    def spy(self, args=None, namespace=None):
        captured["ns"] = original(self, args, namespace)
        raise SystemExit(99)                     # stop before any work

    ricp.argparse.ArgumentParser.parse_args = spy
    try:
        with pytest.raises(SystemExit) as stop:
            ricp.main(argv)
    finally:
        ricp.argparse.ArgumentParser.parse_args = original
    assert stop.value.code == 99
    # dest of ricp.py's '--reference-scanner-position' (action="append")
    assert captured["ns"].reference_scanner_position == rows


def test_an_older_project_api_is_refused_with_a_clear_message(tmp_path: Path, monkeypatch) -> None:
    old = types.ModuleType("ricp_project")
    old.PROJECT_API_VERSION = "0.3.0"
    monkeypatch.setitem(sys.modules, "ricp_project", old)
    args = types.SimpleNamespace(reference="r.las", aligns=["a.las"])
    with pytest.raises(adapter.AdapterError, match="project API 0.3.0; this plug needs 0.4.0"):
        adapter.run_project(args, project_defaults(), tmp_path, print)


def test_an_older_engine_api_is_refused_with_a_clear_message(monkeypatch) -> None:
    old = types.ModuleType("ricp_engine")
    old.ENGINE_API_VERSION = "0.4.0"
    monkeypatch.setitem(sys.modules, "ricp_engine", old)
    with pytest.raises(adapter.AdapterError, match="engine API 0.4.0; this plug needs 0.5.0"):
        adapter._engine()


@real_engine
def test_the_installed_engine_api_is_pinned() -> None:
    import ricp_engine

    assert ricp_engine.ENGINE_API_VERSION == adapter.ENGINE_API_VERSION_EXPECTED == "0.5.0"


# --------------------------------------------------------------------------- #
# 3. Coarse-review instructions in the run-help panel
# --------------------------------------------------------------------------- #


KEY_LINES = (
    "- Arrow keys: move ALIGN in X/Y",
    "- q/e: rotate around Z",
    "- r/f: move in Z",
    "- +/-: change movement step",
    "- 0: reset manual adjustment",
    "- b: toggle focused/full display bounds",
    "- i: reset the isometric camera",
    "- v: show/hide scanner guide",
    "- Enter: accept",
    "- Esc: cancel",
)
FOCUSED_BOUNDS = (
    "Focused bounds only improve visualization by preventing a few extreme\n"
    "outliers from compressing the useful geometry. They do not modify\n"
    "registration data or point density."
)


def test_the_run_help_explains_modes_keys_and_focused_bounds() -> None:
    text = load_manifest(ENGINE_DIR).action("register").description
    for phrase in (
        "Automatic + Always (recommended)",
        "then opens the three-view confirmation\n  window directly - no point-picking window",
        "Manual point picking: the operator selects corresponding REF and ALIGN",
        "None: coarse calculation is skipped because the clouds are already",
        "Three-view coarse-review controls:",
        *KEY_LINES,
        FOCUSED_BOUNDS,
    ):
        assert phrase in text, phrase


def test_the_project_run_help_has_the_same_keys_and_focused_bounds_text() -> None:
    project = load_manifest(ENGINE_DIR).action("register_project").description
    for phrase in ("pinned to 'always'", "Three-view coarse-review controls (per pair):",
                   *KEY_LINES, "the remaining pairs are not run; the run is CANCELLED",
                   FOCUSED_BOUNDS):
        assert phrase in project, phrase
    # the project checkbox that cannot act while review is pinned says so
    help_text = load_params(PROJECT).field("accept_poor_coarse").help
    assert help_text.startswith("No effect in projects")
