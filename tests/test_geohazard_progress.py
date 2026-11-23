"""geohazard plug - G3d: the console progress lines around the in-process run (progress.py).

Split out of tests/test_geohazard_adapter.py in session V1 (2026-11-22); the shared
helpers live in tests/geohazard_support.py.
"""

from __future__ import annotations

import builtins
import dataclasses
import importlib.util
import io
import json
import re
import shutil
import sys
import threading
import time
import types
from pathlib import Path

import pytest

from lithocloud.core import discover_engines, load_manifest, load_params, load_presets

from geohazard_support import *  # noqa: F401,F403  (the shared names; see its __all__)
from geohazard_support import adapter


@pytest.fixture()
def engine():
    return load_manifest(ENGINE_DIR)


# --------------------------------------------------------------------------- #
# G3d (2026-11-10): progress lines - heartbeat and K counter (progress.py)
# --------------------------------------------------------------------------- #

progress = adapter.progress


class FakeClock:
    """time.monotonic / time.perf_counter stand-in: advances only when told,
    or by `step` on every reading."""

    def __init__(self, start: float = 1000.0, step: float = 0.0):
        self.now = start
        self.step = step

    def __call__(self) -> float:
        value = self.now
        self.now += self.step
        return value

    def advance(self, seconds: float) -> None:
        self.now += seconds


#: a stand-in for s2_facets with the dd806ff call pattern: the selectors look the
#: per-K fits up as module globals at call time, watson and gmm fit every K twice
#: (area-weighted + unweighted), gmm starts every K >= 2 from kmeans_fit_k, a
#: bootstrap-like caller re-fits outside the selector, and the K-means and GMM
#: selectors print their summary before they return. The K-means selector calls from
#: a list comprehension on purpose: its own frame on Python 3.11 (progress._caller_code)
FAKE_S2_SOURCE = '''
calls = []
plan_calls = []
FAIL_K = None
KMEANS_REPEAT = 1
FACETS_PER_SET = None      # the facet-count cap: K_max_effective = min(k_max, m // FACETS_PER_SET)
DIAGNOSE = False           # the selected K sits at that cap: watson fits K_max_effective + 1


def joint_set_k_plan(cfg, m):
    plan_calls.append(m)
    jc = cfg.joint_sets
    fixed = jc.k_max if jc.k_mode == "fixed" else None
    k_eff = jc.k_max if FACETS_PER_SET is None else min(jc.k_max, m // FACETS_PER_SET)
    return {"fixed_k": fixed, "K_max_effective": k_eff,
            "ks": [fixed] if fixed is not None else list(range(1, k_eff + 1))}


PLAN_RULE = joint_set_k_plan   # what the selector calls (a test may hide the public name)


def summary(text):
    pass


class FitError(RuntimeError):
    pass


def fit_k(A, w, K, params, base_seed, min_facets, kmodel=None, nested_axes=None, why=None):
    calls.append(("fit_k", A, w, K, params, base_seed, min_facets, kmodel, nested_axes, why))
    if K == FAIL_K:
        raise FitError("no converged start at K={0}".format(K))
    return {"K": K, "w": w}, ["mus", K]


def kmeans_fit_k(A, w, K, params, base_seed, min_facets, T=None, J1=None, seed_scope=()):
    calls.append(("kmeans_fit_k", A, w, K, params, T, J1))
    if K == FAIL_K:
        raise FitError("no K-means fit at K={0}".format(K))
    return {"K": K, "valid": True}, {"lab": [K] * K}


def gmm_fit_k(A, X, w, K, params, base_seed, min_facets, floor, init_lab=None, init_note=None,
              seed_scope=(), n_eff=None):
    calls.append(("gmm_fit_k", A, X, w, K, init_lab, n_eff))
    return {"K": K, "bic": -K}, None


def bootstrap(A):
    return [fit_k(A, "resample", 9, "p", 7, 2) for _ in range(2)]


def select_joint_sets(axes, areas, centroids, facet_ids, cfg):
    plan = PLAN_RULE(cfg, len(axes))
    out = []
    for K in plan["ks"]:
        out.append(fit_k(axes, "weighted", K, "p", 7, 2, "km", None, "why"))
        out.append(fit_k(axes, "unweighted", K, "p", 7, 2, "km", None, "why"))
    if DIAGNOSE and plan["fixed_k"] is None:
        out.append(fit_k(axes, "weighted", plan["K_max_effective"] + 1, "p", 7, 2, "km", None, "diagnostic"))
        summary("watson diagnostic recorded")
    out.append(bootstrap(axes))
    return out


def select_spherical_kmeans(table, cfg):
    out = [kmeans_fit_k(table, "w", K, "p", 7, 2, T="T", J1=1.5)
           for K in range(1, cfg.joint_sets.k_max + 1) for _ in range(KMEANS_REPEAT)]
    summary("spherical_kmeans summary")
    return out


def select_gmm(table, cfg):
    out = []
    for K in range(1, cfg.joint_sets.k_max + 1):
        init = None
        if K >= 2:
            init = kmeans_fit_k(table, "w", K, "kp", 7, 2, T="T", J1=1.5)[1]["lab"]
        out.append(gmm_fit_k(table, "X", "w", K, "p", 7, 2, 0.1, init, None, n_eff=3.0))
        out.append(gmm_fit_k(table, "X", "wu", K, "p", 7, 2, 0.1, init, None))
    summary("gmm summary")
    return out


def run_joint_set_methods(table, cfg):
    return {"watson": select_joint_sets(table, None, None, None, cfg),
            "spherical_kmeans": select_spherical_kmeans(table, cfg),
            "gmm": select_gmm(table, cfg)}
'''


def fake_s2(*missing: str) -> types.ModuleType:
    module = types.ModuleType("fake_s2_facets")
    exec(FAKE_S2_SOURCE, module.__dict__)
    for name in missing:
        delattr(module, name)
    return module


def fake_cfg(k_max: int = 3, k_mode: str = "auto"):
    return types.SimpleNamespace(joint_sets=types.SimpleNamespace(k_max=k_max, k_mode=k_mode))


def counted(module, clock=None):
    """A KCounter on `module` whose lines go to a list."""
    said = []
    counter = progress.KCounter(module, clock=clock or FakeClock(step=30.0), speak=said.append)
    return counter.install(), said


# -- K counter ---------------------------------------------------------------- #

def test_the_k_counter_prints_one_start_and_one_end_line_per_k() -> None:
    module = fake_s2()
    counter, said = counted(module)            # every clock reading is 30 s later
    module.summary = said.append               # the selectors' own lines, in the same stream
    module.run_joint_set_methods("table", fake_cfg(k_max=3))
    counter.restore()

    def k_lines(method, minutes):
        lines = []
        for K, m in zip((1, 2, 3), minutes):
            lines.append("[lithocloud] {0}: fitting K={1} (search up to K=3 at most; may stop earlier)"
                         .format(method, K))
            lines.append("[lithocloud] {0}: K={1} done in {2} min — larger K take longer".format(method, K, m))
        return lines

    # watson: start + two fits = 3 readings, 60 s; spherical_kmeans: one fit, 30 s;
    # gmm: K=1 two fits (60 s), K >= 2 its K-means start + two fits (90 s); the
    # bootstrap re-fits (K=9, outside the selector) and gmm's K-means start print nothing;
    # the last K's "done" line comes before the selector's own summary
    assert said == (k_lines("watson", ("1.0", "1.0", "1.0"))
                    + k_lines("spherical_kmeans", ("0.5", "0.5", "0.5")) + ["spherical_kmeans summary"]
                    + k_lines("gmm", ("1.0", "1.5", "1.5")) + ["gmm summary"])


def test_an_extra_call_for_a_finished_k_prints_nothing_more() -> None:
    module = fake_s2()
    module.KMEANS_REPEAT = 2                   # the pipeline fits each K twice now: no second start line
    counter, said = counted(module)
    module.select_spherical_kmeans("table", fake_cfg(k_max=2))
    counter.restore()
    assert said == ["[lithocloud] spherical_kmeans: fitting K=1 (search up to K=2 at most; may stop earlier)",
                    "[lithocloud] spherical_kmeans: K=1 done in 0.5 min — larger K take longer",
                    "[lithocloud] spherical_kmeans: fitting K=2 (search up to K=2 at most; may stop earlier)",
                    "[lithocloud] spherical_kmeans: K=2 done in 0.5 min — larger K take longer"]
    assert len(module.calls) == 4


def test_the_k_counter_is_pass_through() -> None:
    plain, wrapped = fake_s2(), fake_s2()
    counter, _ = counted(wrapped)
    expected = plain.run_joint_set_methods("table", fake_cfg())
    got = wrapped.run_joint_set_methods("table", fake_cfg())
    assert got == expected                                     # same return values
    assert wrapped.calls == plain.calls                         # same arguments, positional and keyword
    for name in ("fit_k", "kmeans_fit_k", "gmm_fit_k", "select_joint_sets", "select_spherical_kmeans",
                 "select_gmm"):
        wrapper, original = getattr(wrapped, name), counter.patched[name][0]
        assert wrapper is not original and wrapper.__wrapped__ is original
        assert wrapper.__name__ == name
    counter.restore()


def test_the_k_counter_lets_a_fit_exception_through_unchanged() -> None:
    module = fake_s2()
    module.FAIL_K = 2
    counter, said = counted(module)
    with pytest.raises(module.FitError, match="no converged start at K=2") as raised:
        module.select_joint_sets("A", None, None, None, fake_cfg())
    assert raised.traceback[-1].name == "fit_k"                # raised by the original, not re-raised
    assert said == ["[lithocloud] watson: fitting K=1 (search up to K=3 at most; may stop earlier)",
                    "[lithocloud] watson: K=1 done in 1.0 min — larger K take longer",
                    "[lithocloud] watson: fitting K=2 (search up to K=3 at most; may stop earlier)"]
    # no "done" line for the failed K
    module.FAIL_K = None
    del said[:]
    module.select_joint_sets("A", None, None, None, fake_cfg(k_max=1))      # the next call starts clean
    assert said == ["[lithocloud] watson: fitting K=1 (search up to K=1 at most; may stop earlier)",
                    "[lithocloud] watson: K=1 done in 1.0 min — larger K take longer"]
    module.FAIL_K = 2
    del said[:]
    with pytest.raises(module.FitError, match="no K-means fit at K=2"):
        module.select_spherical_kmeans("table", fake_cfg())
    assert said == ["[lithocloud] spherical_kmeans: fitting K=1 (search up to K=3 at most; may stop earlier)",
                    "[lithocloud] spherical_kmeans: K=1 done in 0.5 min — larger K take longer",
                    "[lithocloud] spherical_kmeans: fitting K=2 (search up to K=3 at most; may stop earlier)"]
    # one fit per K: the failed one gets no "done" line
    counter.restore()


def test_the_k_counter_restores_the_original_functions() -> None:
    module = fake_s2()
    originals = {name: getattr(module, name) for name in vars(module) if callable(getattr(module, name))}
    counter, said = counted(module)
    assert module.fit_k is not originals["fit_k"]
    counter.restore()
    assert all(getattr(module, name) is fn for name, fn in originals.items())
    module.run_joint_set_methods("table", fake_cfg())
    assert said == []                                           # restored: nothing reports any more


def test_a_fixed_k_says_so_instead_of_the_search_range() -> None:
    module = fake_s2()
    counter, said = counted(module)
    module.select_spherical_kmeans("table", fake_cfg(k_max=1, k_mode="fixed"))
    counter.restore()
    assert said[0] == "[lithocloud] spherical_kmeans: fitting K=1 (fixed K from the config)"


def test_watsons_diagnostic_fit_prints_its_own_pair() -> None:
    module = fake_s2()
    module.FACETS_PER_SET, module.DIAGNOSE = 4, True       # 12 facets: the search stops at K=3 of 5
    counter, said = counted(module)
    module.summary = said.append                           # the selector's own line after the diagnostic
    module.select_joint_sets("A" * 12, None, None, None, fake_cfg(k_max=5))
    counter.restore()
    search = "(search up to K=5 at most; may stop earlier)"
    assert said == ["[lithocloud] watson: fitting K=1 " + search,
                    "[lithocloud] watson: K=1 done in 1.0 min — larger K take longer",
                    "[lithocloud] watson: fitting K=2 " + search,
                    "[lithocloud] watson: K=2 done in 1.0 min — larger K take longer",
                    "[lithocloud] watson: fitting K=3 " + search,
                    "[lithocloud] watson: K=3 done in 1.0 min — larger K take longer",
                    "[lithocloud] watson: diagnostic K=4 (never adopted)",      # one fit: 30 s
                    "[lithocloud] watson: diagnostic K=4 done in 0.5 min",      # right after that fit,
                    "watson diagnostic recorded"]                               # not at the selector's end
    assert module.plan_calls == [12, 12]                   # the wrapper's reading, then the selector's own


def test_a_k_beyond_the_cap_is_a_diagnostic_only_in_an_auto_search() -> None:
    module = fake_s2()
    module.FACETS_PER_SET, module.DIAGNOSE = 4, True
    counter, said = counted(module)
    module.select_joint_sets("A" * 12, None, None, None, fake_cfg(k_max=5, k_mode="fixed"))
    assert said == ["[lithocloud] watson: fitting K=5 (fixed K from the config)",   # 5 > the cap of 3
                    "[lithocloud] watson: K=5 done in 1.0 min — larger K take longer"]
    del said[:]
    del module.joint_set_k_plan              # the rule is not where the wrapper reads it:
    module.select_joint_sets("A" * 12, None, None, None, fake_cfg(k_max=5))   # K=4 prints as any K
    counter.restore()
    assert said[-2:] == ["[lithocloud] watson: fitting K=4 (search up to K=5 at most; may stop earlier)",
                         "[lithocloud] watson: K=4 done in 0.5 min — larger K take longer"]


@pytest.mark.parametrize(("missing", "method"), [
    ("select_joint_sets", "watson"), ("fit_k", "watson"),
    ("select_spherical_kmeans", "spherical_kmeans"),
    ("select_gmm", "gmm"), ("gmm_fit_k", "gmm"),
])
def test_a_missing_function_prints_once_and_the_run_is_unaffected(missing: str, method: str) -> None:
    module, plain = fake_s2(missing), fake_s2(missing)
    counter, said = counted(module)
    assert said == ["[lithocloud] K counter unavailable for {0} (pipeline changed); "
                    "the run is unaffected".format(method)]
    selectors = {"watson": lambda m: m.select_joint_sets("A", None, None, None, fake_cfg()),
                 "spherical_kmeans": lambda m: m.select_spherical_kmeans("table", fake_cfg()),
                 "gmm": lambda m: m.select_gmm("table", fake_cfg())}
    for other, call in selectors.items():
        if other != method:
            assert call(module) == call(plain)                 # the other methods still run and report
            assert any(line.startswith("[lithocloud] {0}: fitting".format(other)) for line in said)
    assert module.calls == plain.calls
    assert not any(line.startswith("[lithocloud] {0}: fitting".format(method)) for line in said)
    counter.restore()


def test_without_s2_facets_all_three_methods_say_unavailable(capsys) -> None:
    lines = progress.start(None, None, adapter.STAGES)
    try:
        out = capsys.readouterr().out
    finally:
        lines.stop()
    assert out.splitlines() == ["[lithocloud] K counter unavailable for {0} (pipeline changed); the run "
                                "is unaffected".format(m) for m in ("watson", "spherical_kmeans", "gmm")]


# -- heartbeat ---------------------------------------------------------------- #

def heartbeat_on(stream, clock, stage_of=lambda: None):
    activity = progress.ActivityStdout(stream, clock)
    return activity, progress.Heartbeat(activity, stage_of, 6, clock=clock)


def test_the_heartbeat_speaks_once_after_a_silent_minute() -> None:
    clock, stream = FakeClock(), io.StringIO()
    activity, heartbeat = heartbeat_on(stream, clock)
    activity.write("stage 03: computing the facets\n")
    spoken = []
    for _ in range(5):                                          # checks at 15, 30, 45, 60 and 75 s
        clock.advance(15.0)
        spoken.append(heartbeat.tick())
    assert spoken == [None, None, None, "[lithocloud] still working — starting, 1 min elapsed", None]
    assert stream.getvalue() == ("stage 03: computing the facets\n"
                                 "[lithocloud] still working — starting, 1 min elapsed\n")


def test_the_heartbeat_stays_quiet_while_the_pipeline_prints() -> None:
    clock = FakeClock()
    activity, heartbeat = heartbeat_on(io.StringIO(), clock)
    for second in range(0, 600, 10):                            # a line every 10 s for 10 minutes
        clock.advance(10.0)
        activity.write("K=3 start {0}\n".format(second))
        if second % 15 == 0:
            assert heartbeat.tick() is None


def test_the_heartbeat_names_the_newest_stage_folder(tmp_path: Path) -> None:
    clock = FakeClock()
    native = tmp_path / "2026-11-10_12-00-00_audited_120000"
    activity, heartbeat = heartbeat_on(
        io.StringIO(), clock, lambda: progress.newest_stage(tmp_path, adapter.STAGES))
    (tmp_path / "config_overrides.json").write_text("{}", encoding="utf-8")   # files are ignored

    def after_a_silent_minute():
        clock.advance(61.0)
        return heartbeat.tick()

    assert after_a_silent_minute() == "[lithocloud] still working — starting, 1 min elapsed"
    (native / "01_ingest").mkdir(parents=True)
    (native / "notes").mkdir()                                  # not a stage folder
    assert after_a_silent_minute() == "[lithocloud] still working — stage 1 of 6 (01_ingest), 2 min elapsed"
    (native / "02_orientation").mkdir()
    (native / "03_facets").mkdir()
    assert after_a_silent_minute() == "[lithocloud] still working — stage 3 of 6 (03_facets), 3 min elapsed"


def test_the_heartbeat_waits_quietly_at_a_console_prompt(monkeypatch) -> None:
    clock, stream = FakeClock(), io.StringIO()
    activity, heartbeat = heartbeat_on(stream, clock)
    during = []

    def operator_thinks(prompt=""):                             # builtins.input, five minutes long
        for _ in range(20):
            clock.advance(15.0)
            during.append(heartbeat.tick())
        return "y"

    monkeypatch.setattr(builtins, "input", operator_thinks)
    original, watched = progress.watch_input(heartbeat)
    try:
        assert input("Adopt K=4? [y/N] ") == "y"                 # pass-through
    finally:
        builtins.input = original
    assert original is operator_thinks and watched.__wrapped__ is operator_thinks
    assert during == [None] * 20
    clock.advance(59.0)
    assert heartbeat.tick() is None                             # the answer restarts the silence
    clock.advance(1.0)
    assert heartbeat.tick() is not None


def test_the_heartbeat_starts_its_own_line_after_a_partial_one() -> None:
    clock, stream = FakeClock(), io.StringIO()
    activity, heartbeat = heartbeat_on(stream, clock)
    activity.write("bootstrap: ")
    clock.advance(60.0)
    heartbeat.tick()
    assert stream.getvalue() == "bootstrap: \n[lithocloud] still working — starting, 1 min elapsed\n"


def test_activity_stdout_forwards_everything_unchanged() -> None:
    class Console(io.StringIO):
        encoding = "utf-8"
        flushes = 0

        def flush(self):
            Console.flushes += 1
            return super().flush()

        def fileno(self):
            return 1

    console, clock = Console(), FakeClock()
    activity = progress.ActivityStdout(console, clock)
    clock.advance(5.0)
    assert activity.write("abc") == 3 and activity.at_line_start is False
    assert activity.last_write == clock.now
    activity.writelines(["d\n", "e\n"])
    print("f", file=activity)
    assert Console.flushes == 0                                 # no flush the pipeline did not ask for
    activity.flush()
    assert Console.flushes == 1
    assert console.getvalue() == "abcd\ne\nf\n" and activity.at_line_start is True
    assert (activity.encoding, activity.fileno(), activity.isatty()) == ("utf-8", 1, False)


def test_the_heartbeat_thread_speaks_and_stops() -> None:
    stream = io.StringIO()
    activity = progress.ActivityStdout(stream)
    heartbeat = progress.Heartbeat(activity, lambda: None, 6, check_s=0.01, silence_s=0.05).start()
    deadline = time.monotonic() + 10.0
    while "still working" not in stream.getvalue() and time.monotonic() < deadline:
        time.sleep(0.01)
    heartbeat.stop()
    assert "[lithocloud] still working — starting, 0 min elapsed\n" in stream.getvalue()
    assert not heartbeat._thread.is_alive()
    settled = stream.getvalue()
    time.sleep(0.1)
    assert stream.getvalue() == settled                         # nothing after stop()


def test_an_error_disables_the_heartbeat_silently() -> None:
    def broken_stage():
        raise OSError("the run folder went away")

    stream = io.StringIO()
    activity = progress.ActivityStdout(stream)
    heartbeat = progress.Heartbeat(activity, broken_stage, 6, check_s=0.01, silence_s=0.0).start()
    heartbeat._thread.join(timeout=10.0)
    assert not heartbeat._thread.is_alive()                     # the loop ended, nothing raised
    assert stream.getvalue() == ""
    heartbeat.stop()


# -- around the run ------------------------------------------------------------ #

def _fake_pipeline(monkeypatch, tmp_path: Path, s2, main):
    repo = tmp_path / "fake-geohazard-pipeline"                 # passes run_geohazard's presence check
    (repo / "geohazard_pipeline").mkdir(parents=True)
    (repo / "geohazard_pipeline" / "main.py").write_text("", encoding="utf-8")
    monkeypatch.setattr(adapter, "GEOHAZARD_REPO", repo)
    monkeypatch.setattr(sys, "path", list(sys.path))            # run_geohazard adds the repo: undone after
    package = types.ModuleType("geohazard_pipeline")
    package.__path__ = []
    main_module = types.ModuleType("geohazard_pipeline.main")
    main_module.main = main
    monkeypatch.setitem(sys.modules, "geohazard_pipeline", package)
    monkeypatch.setitem(sys.modules, "geohazard_pipeline.main", main_module)
    monkeypatch.setitem(sys.modules, "geohazard_pipeline.s2_facets", s2)


@pytest.mark.parametrize("outcome", ["success", "stop", "crash"])
def test_run_geohazard_installs_the_lines_and_always_removes_them(
        tmp_path: Path, monkeypatch, capsys, outcome: str) -> None:
    s2 = fake_s2()
    originals = {name: getattr(s2, name) for name in ("fit_k", "kmeans_fit_k", "gmm_fit_k", "select_gmm")}
    stdout, user_input = sys.stdout, builtins.input
    seen = {}

    def main(argv):
        seen["stdout"], seen["input"] = sys.stdout, builtins.input
        s2.run_joint_set_methods("table", fake_cfg(k_max=2))
        print("pipeline line")
        if outcome == "stop":
            raise SystemExit("03_facets: a decision is required")
        if outcome == "crash":
            raise RuntimeError("bug")

    _fake_pipeline(monkeypatch, tmp_path, s2, main)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    if outcome == "crash":
        with pytest.raises(RuntimeError, match="bug"):          # a pipeline exception still propagates
            adapter.run_geohazard(["x.txt"], run_dir)
    else:
        assert adapter.run_geohazard(["x.txt"], run_dir) == (0 if outcome == "success" else 1)
    out = capsys.readouterr().out
    assert isinstance(seen["stdout"], progress.ActivityStdout) and seen["input"] is not user_input
    assert "[lithocloud] gmm: K=2 done in" in out and "pipeline line\n" in out
    assert sys.stdout is stdout and builtins.input is user_input
    assert all(getattr(s2, name) is fn for name, fn in originals.items())


def test_progress_lines_off_installs_nothing(tmp_path: Path, monkeypatch, capsys) -> None:
    s2 = fake_s2()
    seen = {}

    def main(argv):
        seen["stdout"], seen["fit_k"] = sys.stdout, s2.fit_k
        s2.run_joint_set_methods("table", fake_cfg())

    _fake_pipeline(monkeypatch, tmp_path, s2, main)
    monkeypatch.setattr(adapter, "PROGRESS_LINES", False)
    original_fit = s2.fit_k
    assert adapter.run_geohazard(["x.txt"], tmp_path) == 0
    assert seen["fit_k"] is original_fit and not isinstance(seen["stdout"], progress.ActivityStdout)
    assert "[lithocloud]" not in capsys.readouterr().out


# -- equivalence: the real pipeline, lines on and off ---------------------------- #

#: the values that differ between ANY two runs, with the lines on or off (two
#: runs with the lines off differ in exactly these too): wall-clock values the
#: pipeline itself records. Every other byte under 03_facets must match.
CLOCK_FIELDS = {
    "_DONE.json": (("elapsed_s",),                              # stage wall time
                   ("finished",),                               # stage end, date and time
                   ("stats", "joint_sets", "adoption_details", "timestamp")),   # when 'adopt' applied
    "joint_sets/watson/manifest.json": (("timings_s",),),       # fit / criteria wall time (dispatcher)
    "joint_sets/spherical_kmeans/manifest.json": (("timings_s",),),
    "joint_sets/gmm/manifest.json": (("timings_s",),),
}
#: plus, in _DONE.json, the size and hash fingerprints of those three manifests
#: (their timings are inside them)


def _without_clock_fields(rel: str, data: bytes):
    doc = json.loads(data)
    for path in CLOCK_FIELDS[rel]:
        node = doc
        for key in path[:-1]:
            node = node[key]
        del node[path[-1]]                  # a KeyError means the pipeline changed: revisit the list
    if rel == "_DONE.json":
        fingerprinted = [entry for entry in doc["output_fingerprints"] if entry["path"] in CLOCK_FIELDS]
        assert len(fingerprinted) == 3
        for entry in fingerprinted:
            del entry["bytes"], entry["hash"]
    return doc


FAM4_BLAKE2B = "4e15d2b1422f54755093d665"      # the four-family cloud of the G2 smoke run


@sibling
def test_progress_lines_leave_every_03_facets_file_byte_identical(tmp_path: Path, monkeypatch, capsys) -> None:
    """FAM4 to 03_facets under the Audited preset, batch + adopt selected_valid,
    all three methods: once with the lines off, once on (about a minute)."""
    monkeypatch.setattr(sys, "dont_write_bytecode", True)      # nothing new in the sibling's __pycache__
    monkeypatch.syspath_prepend(str(adapter.GEOHAZARD_REPO))
    spec = importlib.util.spec_from_file_location(
        "geohazard_k2_fixture", adapter.GEOHAZARD_REPO / "tests" / "test_k2_model_selection.py")
    k2 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(k2)                                 # read-only: build + write_cloud only
    xyz, normals, _labels, _specs = k2.build({"A": 8, "B": 8, "C": 8, "D": 8})
    cloud = tmp_path / "r1_FAM4.txt"
    assert k2.write_cloud(str(cloud), xyz, normals) == FAM4_BLAKE2B

    params = preset_params("audited", reference_mode="direction", reference_xyz="0.3 -0.5 0.8",
                           adopt="selected_valid", batch_yes=True, to_stage="03_facets",
                           joint_sets_method_watson=True, joint_sets_method_spherical_kmeans=True,
                           joint_sets_method_gmm=True)
    console, facets = {}, {}
    for mode in ("off", "on"):
        monkeypatch.setattr(adapter, "PROGRESS_LINES", mode == "on")
        run_dir = tmp_path / mode
        run_dir.mkdir()
        (run_dir / "params.json").write_text(json.dumps(params, indent=2), encoding="utf-8")
        capsys.readouterr()
        rc = adapter.main(["run", "--params", str(run_dir / "params.json"), "--out", str(run_dir),
                           "--cloud", str(cloud)])
        console[mode] = capsys.readouterr().out
        assert rc == 0, console[mode][-2000:]
        facets[mode] = adapter.find_native_run_dir(run_dir) / "03_facets"

    files = {mode: sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
             for mode, root in facets.items()}
    assert files["on"] == files["off"] and len(files["on"]) > 20
    for rel in files["on"]:
        off, on = (facets["off"] / rel).read_bytes(), (facets["on"] / rel).read_bytes()
        if rel in CLOCK_FIELDS:
            assert _without_clock_fields(rel, on) == _without_clock_fields(rel, off), rel
        else:
            assert on == off, rel

    assert "[lithocloud]" not in console["off"]
    for method in ("watson", "spherical_kmeans", "gmm"):
        starts = re.findall(r"\[lithocloud\] {0}: fitting K=(\d+) \(search up to K=8 at most; may stop "
                            r"earlier\)\n".format(method), console["on"])
        ends = re.findall(r"\[lithocloud\] {0}: K=(\d+) done in \d+\.\d min — larger K take longer\n"
                          .format(method), console["on"])
        assert starts == ends and starts[:2] == ["1", "2"], method
    s2 = sys.modules["geohazard_pipeline.s2_facets"]
    assert not any(hasattr(getattr(s2, name), "__wrapped__") for name in
                   ("fit_k", "kmeans_fit_k", "gmm_fit_k", "select_joint_sets", "select_spherical_kmeans",
                    "select_gmm"))                              # the originals are back
