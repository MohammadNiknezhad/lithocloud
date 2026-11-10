"""Light progress lines for the geohazard plug (G3d): a heartbeat and a K counter.

Console only. Nothing here touches a file the pipeline writes, an argument it
receives or a value it returns, so the results are byte-identical with and
without these lines (tests/test_geohazard_adapter.py, the equivalence test).
Every piece fails quietly: an error inside it disables that piece, never the
run. adapter.run_geohazard() calls start() just before the pipeline's main()
and stop() in a finally.

Heartbeat
    sys.stdout is replaced by ActivityStdout, a thin writer that forwards every
    call unchanged (no extra flush) and records the time of the last write. A
    daemon thread checks every CHECK_S seconds; after SILENCE_S seconds without
    output it prints one full line (no carriage return)

        [lithocloud] still working — stage <i> of 6 (<stage>), <m> min elapsed

    <stage> is the newest stage folder of the native run folder; before the
    first one the line reads "[lithocloud] still working — starting, <m> min
    elapsed". The line counts as output, so a long silence gives one line per
    SILENCE_S. While the pipeline waits at a console prompt (input(), wrapped
    pass-through) the heartbeat stays quiet: the console is waiting for the
    operator, not working.

K counter
    Pass-through wrappers (same arguments, same return value, same exceptions)
    around the per-K fit functions of the three joint-set methods, set as
    module globals of geohazard_pipeline.s2_facets - where the selectors look
    them up at call time - and restored when the run ends. At dd806ff:

        watson            fit_k          called by select_joint_sets
        spherical_kmeans  kmeans_fit_k   called by select_spherical_kmeans
        gmm               gmm_fit_k      called by select_gmm, which first
                          kmeans_fit_k   computes its K-means start at that K

    A wrapper reports only the calls made directly by its method's selector
    (the caller's code object), so bootstrap resamples, refits, criteria loops
    and the legacy single-start selector stay silent. The three selectors are
    wrapped too (pass-through), to read joint_sets.k_max from the config they
    receive and to close a K left open. One start and one end line per K,
    whether the method fits a K once (spherical_kmeans) or twice (area-weighted
    and unweighted, watson and gmm); the end line follows the K's last fit (or,
    if the pipeline's count changed, the next K's start or the selector's end):

        [lithocloud] watson: fitting K=3 (search up to K=10 at most; may stop earlier)
        [lithocloud] watson: K=3 done in 0.4 min — larger K take longer

    k_max is the config's joint_sets.k_max; the search itself may end sooner
    (the facet-count cap, K_max_effective). Under joint_sets.k_mode 'fixed' the
    start line ends "(fixed K from the config)". Watson's diagnostic fit at
    K_max_effective + 1 (fitted when the facet-count cap binds on the selected
    K; recorded, never adopted) prints its own pair instead - the cap is read
    from the pure s2_facets.joint_set_k_plan(cfg, len(axes)) when the selector
    starts:

        [lithocloud] watson: diagnostic K=7 (never adopted)
        [lithocloud] watson: diagnostic K=7 done in 0.3 min

    A function missing from s2_facets prints, once per method,
        [lithocloud] K counter unavailable for <method> (pipeline changed); the run is unaffected

Stdlib only; adapter.py loads this file by path.
"""

from __future__ import annotations

import builtins
import functools
import inspect
import sys
import threading
import time
from pathlib import Path

PREFIX = "[lithocloud]"
DASH = "—"

#: the heartbeat checks every CHECK_S seconds and speaks after SILENCE_S of silence
CHECK_S = 15.0
SILENCE_S = 60.0

#: method -> (selector, the per-K fit function, how many times the selector calls
#: it per K, fit functions it may also call at the same K); names and counts of
#: geohazard_pipeline.s2_facets at dd806ff. The "done" line is printed when the
#: count is reached - else when the next K starts or the selector returns.
K_COUNTER_TARGETS = {
    "watson": ("select_joint_sets", "fit_k", 2, ()),                  # area-weighted + unweighted
    "spherical_kmeans": ("select_spherical_kmeans", "kmeans_fit_k", 1, ()),
    "gmm": ("select_gmm", "gmm_fit_k", 2, ("kmeans_fit_k",)),          # + its K-means start
}

UNAVAILABLE = PREFIX + " K counter unavailable for {0} (pipeline changed); the run is unaffected"

#: Watson's diagnostic fit at K_max_effective + 1 (select_joint_sets, only when
#: the facet-count cap binds on the selected K): the cap comes from the pure
#: s2_facets.joint_set_k_plan(cfg, len(axes)) - the selector's own K rule
DIAGNOSTIC_METHOD = "watson"
DIAGNOSTIC_PLAN = "joint_set_k_plan"

#: frames a call can sit in inside its function on Python 3.11 (comprehensions
#: have their own frame until 3.12): the caller is the function around them
_INLINE_FRAMES = ("<listcomp>", "<genexpr>", "<dictcomp>", "<setcomp>", "<lambda>")


def _caller_code(frame):
    """The code object of the function that made the call from `frame`."""
    while frame is not None and frame.f_code.co_name in _INLINE_FRAMES:
        frame = frame.f_back
    return None if frame is None else frame.f_code


def say(line: str, stream=None) -> None:
    """Write one full line and flush; never raises. Starts on a fresh line when
    the stream knows the cursor is not at the start of one."""
    try:
        stream = sys.stdout if stream is None else stream
        text = line + "\n"
        if not getattr(stream, "at_line_start", True):
            text = "\n" + text
        try:
            stream.write(text)
        except UnicodeEncodeError:            # a console code page without the dash
            stream.write(text.replace(DASH, "-"))
        stream.flush()
    except Exception:
        pass


# --------------------------------------------------------------------------- #
# Heartbeat
# --------------------------------------------------------------------------- #


class ActivityStdout:
    """sys.stdout, forwarded unchanged, plus the time of the last write."""

    def __init__(self, stream, clock=time.monotonic):
        self._stream = stream
        self._clock = clock
        self.last_write = clock()
        self.at_line_start = True

    def write(self, text):
        count = self._stream.write(text)
        if text:
            self.last_write = self._clock()
            self.at_line_start = text.endswith("\n")
        return count

    def writelines(self, lines):
        for line in lines:
            self.write(line)

    def flush(self):
        return self._stream.flush()

    def __getattr__(self, name):              # encoding, errors, fileno, isatty, buffer, ...
        if name == "_stream":
            raise AttributeError(name)
        return getattr(self._stream, name)


def newest_stage(run_dir, stages) -> "tuple[int, str] | None":
    """(index, name) of the newest stage folder of the native run folder inside
    the studio run folder, None before the first. The pipeline creates its
    stage folders in order and a resumed run copies nothing into its new folder
    (run_manager), so the newest folder is the highest-numbered one."""
    if run_dir is None:
        return None
    best = None
    for child in Path(run_dir).iterdir():
        if not child.is_dir():
            continue
        for index, name in enumerate(stages):
            if (best is None or index > best[0]) and (child / name).is_dir():
                best = (index, name)
    return best


def heartbeat_line(stage, minutes: int, n_stages: int) -> str:
    if stage is None:
        return "{0} still working {1} starting, {2} min elapsed".format(PREFIX, DASH, minutes)
    index, name = stage
    return "{0} still working {1} stage {2} of {3} ({4}), {5} min elapsed".format(
        PREFIX, DASH, index + 1, n_stages, name, minutes)


class Heartbeat:
    """One line after SILENCE_S without output; tick() is one check."""

    def __init__(self, activity: ActivityStdout, stage_of, n_stages: int, *,
                 clock=time.monotonic, check_s: float = CHECK_S, silence_s: float = SILENCE_S):
        self.activity = activity
        self.stage_of = stage_of
        self.n_stages = n_stages
        self.clock = clock
        self.check_s = check_s
        self.silence_s = silence_s
        self.started = clock()
        self.waiting_for_input = 0
        self._stop = threading.Event()
        self._thread = None

    def tick(self) -> "str | None":
        """Print the line when the console has been silent long enough; returns it."""
        now = self.clock()
        if self.waiting_for_input or now - self.activity.last_write < self.silence_s:
            return None
        line = heartbeat_line(self.stage_of(), int((now - self.started) // 60), self.n_stages)
        say(line, self.activity)
        return line

    def prompt_answered(self) -> None:
        """The operator just answered a prompt: that is console activity."""
        self.activity.last_write = self.clock()
        self.activity.at_line_start = True

    def _run(self) -> None:
        try:
            while not self._stop.wait(self.check_s):
                self.tick()
        except Exception:
            pass                              # any error disables the heartbeat, never the run

    def start(self) -> "Heartbeat":
        self._thread = threading.Thread(target=self._run, name="lithocloud-heartbeat", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5.0)


def watch_input(heartbeat: Heartbeat):
    """builtins.input, pass-through, with the heartbeat quiet while it waits.
    Returns (original, wrapper) for the restore."""
    original = builtins.input

    @functools.wraps(original)
    def watched_input(*args, **kwargs):
        heartbeat.waiting_for_input += 1
        try:
            return original(*args, **kwargs)
        finally:
            heartbeat.waiting_for_input -= 1
            heartbeat.prompt_answered()

    builtins.input = watched_input
    return original, watched_input


# --------------------------------------------------------------------------- #
# K counter
# --------------------------------------------------------------------------- #


class KCounter:
    """The per-K wrappers on one module (s2_facets, or a stand-in in tests)."""

    def __init__(self, module, *, clock=time.perf_counter, speak=say):
        self.module = module
        self.clock = clock
        self.speak = speak
        self.patched = {}                     # name -> (original, wrapper)
        self._callers = {}                    # the selector's code object -> method
        self._fits_of = {}                    # method -> fit names it reports
        self._state = {}                      # method -> the open K

    # -- install / restore --------------------------------------------------- #

    def install(self) -> "KCounter":
        available = {}
        for method, (selector, fit, per_k, also) in K_COUNTER_TARGETS.items():
            sel_fn = getattr(self.module, selector, None)
            fit_fn = getattr(self.module, fit, None)
            code = getattr(inspect.unwrap(sel_fn), "__code__", None) if callable(sel_fn) else None
            if code is None or not callable(fit_fn):
                self.speak(UNAVAILABLE.format(method))
                continue
            available[method] = selector
            self._callers[code] = method
            self._fits_of[method] = {fit} | {n for n in also if callable(getattr(self.module, n, None))}
            self._state[method] = {"fit": fit, "per_k": per_k}
            self._reset(method)
        try:
            for method, selector in available.items():
                self._patch(selector, self._wrap_selector(getattr(self.module, selector), method))
            for name in sorted(set().union(*self._fits_of.values())):
                original = getattr(self.module, name)
                self._patch(name, self._wrap_fit(original, name, inspect.signature(original)))
        except Exception:
            self.restore()                    # all or nothing
            raise
        return self

    def _patch(self, name: str, wrapper) -> None:
        self.patched[name] = (getattr(self.module, name), wrapper)
        setattr(self.module, name, wrapper)

    def restore(self) -> None:
        for name, (original, wrapper) in self.patched.items():
            if getattr(self.module, name, None) is wrapper:
                setattr(self.module, name, original)
        self.patched = {}

    # -- wrappers ------------------------------------------------------------ #

    def _wrap_selector(self, original, method: str):
        counter = self

        @functools.wraps(original)
        def selector(*args, **kwargs):
            try:
                counter._enter(method, args, kwargs)
            except Exception:
                pass
            ok = False
            try:
                result = original(*args, **kwargs)
                ok = True
                return result
            finally:
                try:
                    counter._leave(method, ok)
                except Exception:
                    pass

        return selector

    def _wrap_fit(self, original, name: str, signature):
        counter = self

        @functools.wraps(original)
        def fit(*args, **kwargs):
            token = None
            try:
                token = counter._before(name, signature, _caller_code(sys._getframe(1)), args, kwargs)
            except Exception:
                token = None
            ok = False
            try:
                result = original(*args, **kwargs)
                ok = True
                return result
            finally:
                if token is not None:
                    counter._after(*token, ok)

        return fit

    # -- the per-K lines ----------------------------------------------------- #

    def _reset(self, method: str) -> None:
        """No K open; `done_K` is the K whose "done" line was printed last."""
        self._state[method].update(K=None, t0=None, t_end=None, calls=0, done_K=None, diagnostic=False)

    def _enter(self, method: str, args, kwargs) -> None:
        state = self._state[method]
        self._reset(method)
        state.update(k_max=None, fixed=False, k_eff=None)
        cfg = kwargs["cfg"] if "cfg" in kwargs else args[-1]
        jc = cfg.joint_sets
        state["fixed"] = getattr(jc, "k_mode", None) == "fixed"
        state["k_max"] = int(jc.k_max)
        if method == DIAGNOSTIC_METHOD:
            state["k_eff"] = self._search_cap(args, kwargs, cfg)

    def _search_cap(self, args, kwargs, cfg) -> "int | None":
        """K_max_effective of an auto search, by the selector's own rule
        (joint_set_k_plan(cfg, len(axes)), pure); None under a fixed K or when
        the rule is not there - then a K beyond the search prints as any K."""
        try:
            plan_of = getattr(self.module, DIAGNOSTIC_PLAN, None)
            if not callable(plan_of):
                return None
            axes = kwargs["axes"] if "axes" in kwargs else args[0]
            plan = plan_of(cfg, len(axes))
            return None if plan["fixed_k"] is not None else int(plan["K_max_effective"])
        except Exception:
            return None

    def _leave(self, method: str, ok: bool) -> None:
        if ok:
            self._close(method)
        self._reset(method)                   # the selector raised: no "done" line

    def _before(self, name: str, signature, caller, args, kwargs) -> "tuple[str, bool] | None":
        method = self._callers.get(caller)
        if method is None or name not in self._fits_of[method]:
            return None                       # bootstrap, refit, another method's call
        K = int(signature.bind_partial(*args, **kwargs).arguments["K"])
        state = self._state[method]
        if K == state["done_K"] and state["K"] is None:
            return None                       # an extra call for a K already reported done
        if state["K"] != K:
            self._close(method)
            k_eff = state.get("k_eff")
            diagnostic = k_eff is not None and K > k_eff          # Watson's K_max_effective + 1 fit
            state.update(K=K, t0=self.clock(), t_end=None, calls=0, diagnostic=diagnostic)
            if diagnostic:
                self.speak("{0} {1}: diagnostic K={2} (never adopted)".format(PREFIX, method, K))
            else:
                if state.get("fixed"):
                    scope = "fixed K from the config"
                else:
                    scope = "search up to K={0} at most; may stop earlier".format(
                        "?" if state.get("k_max") is None else state["k_max"])
                self.speak("{0} {1}: fitting K={2} ({3})".format(PREFIX, method, K, scope))
        return method, name == state["fit"]

    def _after(self, method: str, counts: bool, ok: bool) -> None:
        try:
            state = self._state[method]
            state["t_end"] = self.clock()
            if counts and ok:                 # a fit that raised is not a finished fit
                state["calls"] += 1
                if state["calls"] >= (1 if state["diagnostic"] else state["per_k"]):
                    self._close(method)       # every fit of this K is done: say so now
        except Exception:
            pass

    def _close(self, method: str) -> None:
        state = self._state[method]
        if state["K"] is not None and state["t_end"] is not None:
            minutes = (state["t_end"] - state["t0"]) / 60.0
            if state["diagnostic"]:
                self.speak("{0} {1}: diagnostic K={2} done in {3:.1f} min".format(
                    PREFIX, method, state["K"], minutes))
            else:
                self.speak("{0} {1}: K={2} done in {3:.1f} min {4} larger K take longer".format(
                    PREFIX, method, state["K"], minutes, DASH))
            state["done_K"] = state["K"]
        state.update(K=None, t0=None, t_end=None, calls=0, diagnostic=False)


# --------------------------------------------------------------------------- #
# Both, around one run
# --------------------------------------------------------------------------- #


class ProgressLines:
    """What start() installed; stop() undoes it, in reverse, and never raises."""

    def __init__(self):
        self.stdout = None                    # the stream ActivityStdout wraps
        self.activity = None
        self.heartbeat = None
        self.input = None                     # (original, wrapper)
        self.kcounter = None

    def stop(self) -> None:
        for step in (self._stop_heartbeat, self._restore_input, self._restore_k, self._restore_stdout):
            try:
                step()
            except Exception:
                pass

    def _stop_heartbeat(self) -> None:
        if self.heartbeat is not None:
            self.heartbeat.stop()

    def _restore_input(self) -> None:
        if self.input is not None and builtins.input is self.input[1]:
            builtins.input = self.input[0]

    def _restore_k(self) -> None:
        if self.kcounter is not None:
            self.kcounter.restore()

    def _restore_stdout(self) -> None:
        if self.activity is not None and sys.stdout is self.activity:
            sys.stdout = self.stdout


def start(s2_facets, run_dir, stages, *, clock=time.monotonic,
          check_s: float = CHECK_S, silence_s: float = SILENCE_S) -> ProgressLines:
    """Install the heartbeat and the K counter for one run; never raises."""
    lines = ProgressLines()
    try:
        lines.stdout = sys.stdout
        lines.activity = ActivityStdout(sys.stdout, clock)
        sys.stdout = lines.activity
        lines.heartbeat = Heartbeat(lines.activity, lambda: newest_stage(run_dir, stages), len(stages),
                                    clock=clock, check_s=check_s, silence_s=silence_s)
        lines.input = watch_input(lines.heartbeat)
        lines.heartbeat.start()
    except Exception:
        lines.stop()
        lines = ProgressLines()
    try:
        if s2_facets is None:
            for method in K_COUNTER_TARGETS:
                say(UNAVAILABLE.format(method))
        else:
            lines.kcounter = KCounter(s2_facets).install()
    except Exception:
        lines.kcounter = None
    return lines
