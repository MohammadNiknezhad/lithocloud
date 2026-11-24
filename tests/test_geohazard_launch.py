"""geohazard plug - the engine as its own process (session V2, items 1-4).

What V2 builds (docs/specs/engine-geohazard-v2.md section 1.5): the adapter
starts ``python -u -m geohazard_pipeline.main <cloud> --config ... --runs-dir
... --to ... --tag ... [--resume ... --redo ...] [--yes]`` with cwd = the
pipeline root and PYTHONIOENCODING=utf-8; stdin and stdout are the console's,
stderr is piped, copied through at once and kept. The end is read as EI
cli.exit and cli.refusals say: 0 done; 1 without a traceback a refusal (the
message saved unchanged in adapter_error.txt); 1 with a traceback a crash; 2 a
usage error; the three operator stops (and Ctrl+C) cancel the run
(adapter_cancelled.txt). The engine's own '[progress] ' lines are copied but
never part of a failure text; in a console window the adapter writes
progress.console 'always'. The third action, ``stereonets``, runs the
pipeline's tool on an earlier run.

The tests start a small fake child (a Python script written into tmp_path) as
the engine wherever a real process matters, and the FakeEngine of
tests/geohazard_support.py elsewhere. The launch values come from the
generated table (form_table.json 'launch'); where the brief fixes a value
itself (the launch line, the first line of a crash) it is typed here as the
brief gives it.
"""

from __future__ import annotations

import ast
import io
import json
import os
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

from lithocloud.core import load_manifest, render_argv

from geohazard_support import *  # noqa: F401,F403  (the shared names; see its __all__)
from geohazard_support import adapter

#: the module the brief's launch line names, and its tool (V2 items 1 and 4)
ENGINE_MODULE = "geohazard_pipeline.main"
TOOL_MODULE = "geohazard_pipeline.tools.stereonets"
#: V2 item 3: the first line of adapter_error.txt after a crash
CRASH_LINE = "the engine crashed (not a refusal)"
#: a loader refusal of several lines (the shape of EI config.notes[0])
REFUSAL = ("invalid configuration file C:\\runs\\config_overrides.json:\n"
           "  kinematics.legacy_mode: true needs kinematics.allow_legacy_kinematics\n"
           "  joint_sets.k_min: 2 is a key of em_mode 'multi_start' only\n"
           "(no value from this file was applied)")
PROGRESS_LINE = "[progress] 03_facets started"


def stops() -> "list[dict]":
    return list(adapter.LAUNCH["operator_stops"])


def run_main(folder: Path, params: dict, *, action: str = "run", cloud: str = CLOUD,
             previous: str = "") -> "tuple[int, Path]":
    """adapter.main() with the argument list the shell renders from engine.yaml."""
    params_file = folder / "params.json"
    params_file.write_text(json.dumps(params), encoding="utf-8")
    run_dir = folder / "run"
    run_dir.mkdir(exist_ok=True)
    _python, script, *argv = render_argv(
        load_manifest(ENGINE_DIR), action, python="python", run_dir=run_dir, params_file=params_file,
        inputs={"cloud": cloud, "previous_run": previous})
    assert script == "adapter.py"
    return adapter.main(argv), run_dir


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- #
# The launch line (V2 item 1)
# --------------------------------------------------------------------------- #


def test_the_run_launch_line_is_the_one_of_the_brief(tmp_path: Path) -> None:
    params = preset_params("working_set", reference_xyz=REFERENCE, batch_yes=True)
    command = adapter.engine_command(adapter.build_cli_argv("run", params, {"cloud": CLOUD}, tmp_path))
    assert command == [
        sys.executable, "-u", "-m", ENGINE_MODULE, CLOUD,
        "--config", str(tmp_path / "config_overrides.json"),
        "--runs-dir", str(tmp_path),
        "--to", "06_hazard",
        "--tag", "working_set",                       # the operator's tag, else the preset; no _HHMMSS
        "--yes",
    ]


def test_the_redo_launch_line_is_the_one_of_the_brief(tmp_path: Path) -> None:
    native = _previous_run(tmp_path)
    new_run = tmp_path / "new"
    params = preset_params("audited", "redo_stage", reference_xyz=REFERENCE, tag="wall", redo="05_stereonet")
    command = adapter.engine_command(
        adapter.build_cli_argv("redo_stage", params, {"previous_run": str(native / "resolved_run.json")}, new_run))
    assert command == [
        sys.executable, "-u", "-m", ENGINE_MODULE, r"D:\clouds\cloud.las",
        "--config", str(new_run / "config_overrides.json"),
        "--runs-dir", str(new_run),
        "--to", "06_hazard",
        "--tag", "wall",
        "--resume", str(native.resolve()),
        "--redo", "05_stereonet",
    ]


def test_the_stereonets_command_is_the_one_of_ga1_8_5(tmp_path: Path) -> None:
    assert adapter.tool_command("stereonets", tmp_path / "run 1") == [
        sys.executable, "-u", "-m", TOOL_MODULE, str(tmp_path / "run 1")]


@sibling
def test_the_launch_values_are_the_interfaces() -> None:
    ei = interface()
    assert ei["cli"]["command"] == "python -m " + ENGINE_MODULE
    assert any("'python -u'" in note for note in ei["environment"]["notes"])
    assert any("PYTHONIOENCODING" in note for note in ei["environment"]["notes"])
    assert any("as the current directory" in note and "-m geohazard_pipeline.main" in note
               for note in ei["environment"]["notes"])          # cwd = the pipeline root
    assert any("python -m {0} ".format(TOOL_MODULE) in rule for rule in ei["outputs"]["rules"])


def test_the_in_process_run_is_gone() -> None:
    """V2 item 1: no import of geohazard_pipeline, no sys.path insertion, no progress.py."""
    tree = ast.parse(read(ENGINE_DIR / "adapter.py"))
    attributes = [(node.value.id, node.attr) for node in ast.walk(tree)
                  if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)]
    assert ("sys", "path") not in attributes and ("sys", "modules") not in attributes
    imported = [alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names]
    imported += [node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
    assert not [name for name in imported if name and name.startswith("geohazard_pipeline")], imported
    for name in ("run_geohazard", "_run_main", "_start_progress", "_load_progress", "_tag_suffix"):
        assert not hasattr(adapter, name), name
    assert not (ENGINE_DIR / "progress.py").exists()


# --------------------------------------------------------------------------- #
# run_engine: cwd, environment, the streams, the relay (V2 item 1)
# --------------------------------------------------------------------------- #


class SpyProcess:
    """Stands in for subprocess.Popen: records how it was called."""

    seen: dict = {}
    waits: list = []

    def __init__(self, command, **kwargs) -> None:
        SpyProcess.seen = {"command": list(command), **kwargs}
        data = "first line\r\n[progress] 03 joint sets | elapsed 00:10\r\nl\u00e9gende\r\n".encode("utf-8")
        self.stderr = io.BytesIO(data) if kwargs.get("stderr") is subprocess.PIPE else None
        self.stdout = io.BytesIO(data) if kwargs.get("stdout") is subprocess.PIPE else None

    def wait(self):
        outcome = SpyProcess.waits.pop(0) if SpyProcess.waits else 0
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


@pytest.fixture()
def spy(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(adapter.subprocess, "Popen", SpyProcess)
    (tmp_path / "pipeline").mkdir()
    monkeypatch.setattr(adapter, "GEOHAZARD_REPO", tmp_path / "pipeline")
    monkeypatch.delenv("PYTHONIOENCODING", raising=False)      # the adapter must add it itself
    monkeypatch.delenv("PYTHONDONTWRITEBYTECODE", raising=False)   # ... and this one (V3 item D1)
    SpyProcess.seen, SpyProcess.waits = {}, []
    return SpyProcess


def test_the_engine_keeps_the_console_and_its_stderr_is_piped(spy, tmp_path: Path, capsys) -> None:
    code, lines, interrupted = adapter.run_engine(["python", "-u", "-m", ENGINE_MODULE, "a.txt"])
    seen = spy.seen
    assert seen["command"] == ["python", "-u", "-m", ENGINE_MODULE, "a.txt"]
    assert "stdin" not in seen and "stdout" not in seen         # inherited: the questions stay in this console
    assert seen["stderr"] is subprocess.PIPE
    assert seen["cwd"] == str(tmp_path / "pipeline")            # the pipeline root
    assert seen["env"]["PYTHONIOENCODING"] == "utf-8"
    assert seen["env"]["PYTHONDONTWRITEBYTECODE"] == "1"           # V3 item D1
    added = ("PYTHONIOENCODING", "PYTHONDONTWRITEBYTECODE")
    assert {name: value for name, value in seen["env"].items() if name not in added} == {
        name: value for name, value in __import__("os").environ.items() if name not in added}
    assert (code, interrupted) == (0, False)
    assert lines == ["first line", "[progress] 03 joint sets | elapsed 00:10", "l\u00e9gende"]
    assert capsys.readouterr().err == "first line\r\n[progress] 03 joint sets | elapsed 00:10\r\nl\u00e9gende\r\n"


def test_the_stereonets_tool_gets_stdout_and_stderr_on_one_pipe(spy, capsys, tmp_path: Path) -> None:
    code, lines, _ = adapter.run_engine(["python", "-m", TOOL_MODULE, "run"], merge_output=True)
    assert spy.seen["stdout"] is subprocess.PIPE and spy.seen["stderr"] is subprocess.STDOUT
    assert "stdin" not in spy.seen
    assert spy.seen["cwd"] == str(tmp_path / "pipeline")       # the tool runs from the pipeline root too
    assert spy.seen["env"]["PYTHONIOENCODING"] == "utf-8"
    assert spy.seen["env"]["PYTHONDONTWRITEBYTECODE"] == "1"     # V3 item D1: the tool writes no bytecode either
    assert lines[0] == "first line"
    assert "first line" in capsys.readouterr().out               # into LithoCloud's log


def test_ctrl_c_in_the_console_waits_for_the_engine_and_says_so(spy) -> None:
    spy.waits[:] = [KeyboardInterrupt(), 7]
    code, _lines, interrupted = adapter.run_engine(["python"])
    assert (code, interrupted) == (7, True)                     # the engine's own end, waited for
    assert spy.waits == []


class Chunks:
    """A pipe that hands out the given chunks one read at a time; *clock*
    jumps to each chunk's time; *sink* is looked at before each read."""

    def __init__(self, chunks, sink=None) -> None:
        self.chunks, self.sink, self.now, self.seen = list(chunks), sink, 0.0, []

    def read1(self, size):
        if self.sink is not None:
            self.seen.append(self.sink.buffer.getvalue())
        if not self.chunks:
            return b""
        self.now, data = self.chunks.pop(0)
        return data

    def clock(self):
        return self.now

    def close(self):
        pass


QUESTION = "\nAccept mapping? [y = accept / e = edit / q = quit] "


def test_a_question_reaches_the_console_at_once_and_is_never_kept() -> None:
    """In a console window input() writes its question to stderr with no newline."""
    sink = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
    pipe = Chunks([(0.0, b"[progress] 01_ingest started\n"), (0.1, QUESTION.encode()),
                   (6.0, b"[progress] 01_ingest done in 00:01\ninvalid configuration file x:\n"),
                   (6.1, b"  a: bad\n(no value from this file was applied)\n")], sink)
    kept: list = []
    adapter._relay(pipe, sink, kept, adapter.LAUNCH["prompt_anchors"], clock=pipe.clock)
    assert pipe.seen[2].endswith(QUESTION.encode())       # on the console before the next read
    assert kept == ["[progress] 01_ingest started", "", "[progress] 01_ingest done in 00:01",
                    "invalid configuration file x:", "  a: bad", "(no value from this file was applied)"]
    assert adapter.engine_outcome(1, kept) == ("refused", "invalid configuration file x:\n  a: bad\n"
                                                          "(no value from this file was applied)")


@pytest.mark.parametrize("pause,anchors", [(0.01, True), (5.0, False)], ids=["quick", "no anchor"])
def test_an_unterminated_line_that_is_no_waiting_question_is_kept(pause: float, anchors: bool) -> None:
    """A message written in two pieces, or a line without a prompt anchor, stays."""
    first = b"choice: the frame menu stops here" if anchors else b"03_facets: refused"
    pipe = Chunks([(0.0, first), (pause, b" (no decision)\n")])
    kept: list = []
    adapter._relay(pipe, io.StringIO(), kept, adapter.LAUNCH["prompt_anchors"], clock=pipe.clock)
    assert kept == [first.decode() + " (no decision)"]


def test_a_character_split_across_two_reads_is_kept_whole() -> None:
    data = "l\u00e9gende\n".encode("utf-8")
    pipe = Chunks([(0.0, data[:2]), (0.0, data[2:])])
    kept: list = []
    adapter._relay(pipe, io.StringIO(), kept, (), clock=pipe.clock)
    assert kept == ["l\u00e9gende"]


def test_a_question_from_a_real_child_shows_before_the_answer(tmp_path: Path) -> None:
    """A real pipe: the child writes a question to stderr and waits; the relay
    must have shown it before the child goes on (the test only lets it go on
    then)."""
    marker = tmp_path / "answered"
    script = tmp_path / "asks.py"
    script.write_text(textwrap.dedent('''
        import os, sys, time
        sys.stderr.write("\\nAccept mapping? [y = accept / e = edit / q = quit] ")
        sys.stderr.flush()
        while not os.path.exists(sys.argv[1]):
            time.sleep(0.05)
        sys.stderr.write("[progress] 01_ingest done in 00:01\\nrefused here\\n")
        sys.exit(1)
    '''), encoding="utf-8")
    proc = subprocess.Popen([sys.executable, str(script), str(marker)], stderr=subprocess.PIPE)
    sink = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
    kept: list = []
    relay = threading.Thread(target=adapter._relay, args=(proc.stderr, sink, kept, adapter.LAUNCH["prompt_anchors"]),
                             daemon=True)
    relay.start()
    try:
        deadline = time.monotonic() + 30
        while b"Accept mapping?" not in sink.buffer.getvalue():
            assert time.monotonic() < deadline, "the question never reached the console"
            time.sleep(0.05)
        time.sleep(0.5)                                 # the operator thinks
    finally:
        marker.write_text("y", encoding="utf-8")        # the child ends whatever happened above
    assert proc.wait(timeout=30) == 1
    relay.join(timeout=30)
    assert kept == ["", "[progress] 01_ingest done in 00:01", "refused here"]


def test_megabytes_of_stderr_never_block_the_engine(tmp_path: Path, monkeypatch) -> None:
    script = tmp_path / "loud.py"
    script.write_text("import sys\nfor i in range(60000):\n    sys.stderr.write('x' * 99 + '\\n')\n",
                      encoding="utf-8")
    monkeypatch.setattr(adapter, "GEOHAZARD_REPO", tmp_path)
    monkeypatch.setattr(adapter.sys, "stderr", io.TextIOWrapper(io.BytesIO(), encoding="utf-8"))
    result: list = []
    worker = threading.Thread(target=lambda: result.append(adapter.run_engine([sys.executable, str(script)])),
                              daemon=True)
    worker.start()
    worker.join(timeout=120)
    assert not worker.is_alive(), "run_engine blocked on a full pipe"
    code, lines, interrupted = result[0]
    assert (code, interrupted, len(lines)) == (0, False, 60000)


def test_a_missing_pipeline_folder_is_an_adapter_error(tmp_path: Path, monkeypatch) -> None:
    """Checked where the engine is started (run_engine), so a test that fakes
    run_engine runs main() without the sibling, as before V2."""
    monkeypatch.setattr(adapter, "GEOHAZARD_REPO", tmp_path / "nowhere")
    with pytest.raises(OSError, match="the geohazard pipeline is not at"):
        adapter.run_engine(["python"])
    pin_interface(monkeypatch, tmp_path)
    monkeypatch.setattr(adapter, "pipeline_version",
                        lambda: {"engine": "geohazard", "pipeline_commit": "abc", "dirty": False})
    rc, run_dir = run_main(tmp_path, params_with_reference())
    assert rc == 2
    assert read(run_dir / "adapter_error.txt").startswith(
        "ERROR: could not start the engine - the geohazard pipeline is not at ")
    assert (run_dir / "engine_version.json").is_file() and not (run_dir / "outputs.json").exists()


def test_the_relay_copies_bytes_unchanged_and_keeps_every_line() -> None:
    data = "a\r\nb \u00e9\r\n[progress] x\r\nlast without newline".encode("utf-8")
    sink = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
    kept: list = []
    adapter._relay(io.BytesIO(data), sink, kept)
    sink.flush()
    assert sink.buffer.getvalue() == data
    assert kept == ["a", "b \u00e9", "[progress] x", "last without newline"]


def test_a_sink_that_cannot_be_written_does_not_stop_the_relay() -> None:
    class Closed(io.StringIO):
        def write(self, text):
            raise OSError("the console is gone")

    kept: list = []
    adapter._relay(io.BytesIO(b"one\ntwo\n"), Closed(), kept)
    assert kept == ["one", "two"]


# --------------------------------------------------------------------------- #
# The end of the engine (V2 item 3; EI cli.exit, cli.refusals, prompts)
# --------------------------------------------------------------------------- #


def test_a_success_is_done() -> None:
    assert adapter.engine_outcome(0, [PROGRESS_LINE, "anything"]) == ("done", "")


def test_a_refusal_is_saved_unchanged_every_line_without_the_progress_lines() -> None:
    lines = [PROGRESS_LINE] + REFUSAL.splitlines()[:2] + ["[progress] 03 done in 00:01"] + REFUSAL.splitlines()[2:]
    outcome, text = adapter.engine_outcome(1, lines)
    assert outcome == "refused"
    assert text == REFUSAL


def test_a_crash_keeps_the_last_lines_of_its_traceback() -> None:
    lines = ([PROGRESS_LINE, "Traceback (most recent call last):", '  File "a.py", line 1', "KeyError: 1",
              "", "During handling of the above exception, another exception occurred:", "",
              "Traceback (most recent call last):"] + ['  File "b.py", line {0}'.format(i) for i in range(60)]
             + ["ValueError: boom"])
    outcome, text = adapter.engine_outcome(1, lines)
    assert outcome == "crashed"
    kept = text.splitlines()
    assert kept[0] == CRASH_LINE
    assert kept[-1] == "ValueError: boom"
    assert len(kept) == 1 + adapter.TAIL_LINES
    assert "KeyError: 1" not in text and PROGRESS_LINE not in text


def test_a_usage_error_is_kept_with_its_usage_text() -> None:
    usage = ["usage: python -m geohazard_pipeline.main [-h] ...", "geohazard_pipeline: error: unrecognized arguments: --from"]
    assert adapter.engine_outcome(2, usage) == ("usage", "\n".join(usage))


@pytest.mark.parametrize("stop", [stop["prompt"] for stop in adapter.LAUNCH["operator_stops"]])
def test_each_operator_stop_cancels_the_run(stop: str) -> None:
    message = next(item["message"] for item in stops() if item["prompt"] == stop)
    text = message + ": the rest of the engine's sentence"
    assert adapter.engine_outcome(1, [PROGRESS_LINE, text]) == ("cancelled", text)
    # a traceback that happens to quote it is a crash all the same
    assert adapter.engine_outcome(1, ["Traceback (most recent call last):", text])[0] == "crashed"


def test_ctrl_c_cancels_and_an_unknown_end_fails() -> None:
    assert adapter.engine_outcome(1, ["KeyboardInterrupt"], interrupted=True) == (
        "cancelled", "stopped with Ctrl+C in the console window\nKeyboardInterrupt")
    assert adapter.engine_outcome(0, [], interrupted=True) == ("done", "")
    outcome, text = adapter.engine_outcome(3221225477, [PROGRESS_LINE, "fatal"])
    assert outcome == "failed" and text.splitlines() == ["the engine ended with exit code 3221225477 (not a refusal)",
                                                         "fatal"]


def test_a_progress_line_glued_to_a_quick_answer_is_cut_off() -> None:
    """A question answered faster than the pause stays glued to the next line:
    the progress part goes all the same; a question line alone is kept."""
    lines = ["Accept mapping? [y = accept / e = edit / q = quit] [progress] 01_ingest done in 00:01",
             "invalid configuration file x:", "  a: bad", "", ""]
    assert adapter.engine_outcome(1, lines) == (
        "refused", "Accept mapping? [y = accept / e = edit / q = quit] \ninvalid configuration file x:\n  a: bad")
    assert adapter.engine_outcome(1, ["", "", "x", ""]) == ("refused", "x")      # no blank edges


def test_a_silent_exit_1_still_says_something() -> None:
    assert adapter.engine_outcome(1, [PROGRESS_LINE]) == (
        "refused", "the engine stopped with exit code 1 and no message")


@pytest.mark.parametrize("outcome,name,code", [
    ("refused", "adapter_error.txt", 1), ("crashed", "adapter_error.txt", 1), ("usage", "adapter_error.txt", 2),
    ("failed", "adapter_error.txt", 1), ("cancelled", "adapter_cancelled.txt", 1)])
def test_each_outcome_leaves_its_file_and_exit_code(tmp_path: Path, outcome: str, name: str, code: int) -> None:
    assert adapter.write_outcome(tmp_path, outcome, "line 1\nline 2") == code
    assert read(tmp_path / name) == "line 1\nline 2\n"
    other = {"adapter_error.txt", "adapter_cancelled.txt"} - {name}
    assert not (tmp_path / other.pop()).exists()


def test_the_cancel_file_is_the_shells_contract() -> None:
    """app/lithocloud/ui/job_runner.py reads this name (read here, not imported)."""
    runner = read(REPO_ROOT / "app" / "lithocloud" / "ui" / "job_runner.py")
    assert 'ADAPTER_CANCELLED_NAME = "{0}"'.format(adapter.CANCELLED_NAME) in runner
    assert 'ADAPTER_ERROR_NAME = "{0}"'.format(adapter.ERROR_NAME) in runner


@sibling
def test_the_three_stops_are_the_interfaces_answers() -> None:
    """The entries used: prompts 01.mapping_accept (q), 02.local_frame_choice (3)
    and 03.adoption_confirmation (q); the last two are also cli.refusals entries."""
    prompts = {prompt["id"]: prompt for prompt in interface()["prompts"]}
    refusals = {refusal["message"]: refusal["family"] for refusal in interface()["cli"]["refusals"]}
    for stop in stops():
        effect = next(a["effect"] for a in prompts[stop["prompt"]]["answers"] if a["answer"] == stop["answer"])
        assert effect.startswith("stop: SystemExit '{0}'".format(stop["message"])), effect
        assert refusals.get(stop["message"]) == stop["refusal"]


# --------------------------------------------------------------------------- #
# main() with a fake engine process (a real child; V2 items 1-3, 8)
# --------------------------------------------------------------------------- #

CHILD = textwrap.dedent('''
    import json, os, sys
    behaviour, report = sys.argv[1], sys.argv[2]
    rest = sys.argv[3:]
    with open(os.path.join(report, "child.json"), "w") as handle:
        json.dump({"cwd": os.getcwd(), "encoding": os.environ.get("PYTHONIOENCODING"), "argv": rest}, handle)
    print("Accept mapping? [y = accept / e = edit / q = quit] ", flush=True)
    sys.stderr.write("[progress] 01_ingest started\\n")
    sys.stderr.flush()
    if behaviour == "success":
        runs = rest[rest.index("--runs-dir") + 1]
        native = os.path.join(runs, "2026-11-23_10-00-00_audited")
        os.makedirs(native)
        for name in ("manifest.json", "resolved_run.json", "config_used.json"):
            open(os.path.join(native, name), "w").write("{}")
        sys.exit(0)
    if behaviour == "refusal":
        raise SystemExit(open(os.path.join(report, "message.txt"), encoding="utf-8").read())
    if behaviour == "crash":
        raise ValueError("boom")
    if behaviour == "usage":
        sys.stderr.write("usage: python -m geohazard_pipeline.main [-h] input\\n"
                         "geohazard_pipeline: error: unrecognized arguments: --from\\n")
        sys.exit(2)
    if behaviour == "question":                    # what input() does in a console window
        sys.stderr.write("\\nAccept mapping? [y = accept / e = edit / q = quit] ")
        sys.stderr.flush()
        import time
        time.sleep(0.6)                            # the operator reads and answers
        sys.stderr.write("[progress] 01_ingest done in 00:01\\n")
        sys.stderr.flush()
        raise SystemExit(open(os.path.join(report, "message.txt"), encoding="utf-8").read())
    sys.exit(int(behaviour))
''')


@pytest.fixture()
def child(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("PYTHONIOENCODING", raising=False)      # the adapter must add it itself
    """The engine replaced by a real child process: main() runs run_engine for
    real, on [python, child.py, <behaviour>, <report folder>, *the pipeline's
    arguments], with cwd = a stand-in pipeline root."""
    pin_interface(monkeypatch, tmp_path)
    monkeypatch.setattr(adapter, "pipeline_version",
                        lambda: {"engine": "geohazard", "pipeline_commit": "abc", "dirty": False})
    root = tmp_path / "pipeline"
    (root / "geohazard_pipeline").mkdir(parents=True)
    (root / "geohazard_pipeline" / "main.py").write_text("", encoding="utf-8")
    monkeypatch.setattr(adapter, "GEOHAZARD_REPO", root)
    script = tmp_path / "child.py"
    script.write_text(CHILD, encoding="utf-8")
    report = tmp_path / "report"
    report.mkdir()
    state = {"behaviour": "success", "report": report}

    def command(cli_argv):
        return [sys.executable, str(script), state["behaviour"], str(report), *cli_argv]

    monkeypatch.setattr(adapter, "engine_command", command)
    return state


def test_main_starts_the_engine_and_registers_on_success(child, tmp_path: Path, capfd) -> None:
    rc, run_dir = run_main(tmp_path, params_with_reference())
    assert rc == 0
    seen = json.loads(read(child["report"] / "child.json"))
    assert seen["cwd"] == str(tmp_path / "pipeline")
    assert seen["encoding"] == "utf-8"
    assert seen["argv"] == adapter.build_cli_argv("run", params_with_reference(), {"cloud": CLOUD}, run_dir)
    printed = capfd.readouterr()
    assert "Accept mapping? [y = accept / e = edit / q = quit] " in printed.out    # stdout: the console's
    assert "[progress] 01_ingest started" in printed.err                            # stderr: copied through
    outputs = json.loads(read(run_dir / "outputs.json"))
    assert set(outputs) == {"run_card", "run_manifest", "config_used"}
    assert not (run_dir / "adapter_error.txt").exists() and not (run_dir / "adapter_cancelled.txt").exists()


def test_main_saves_a_refusal_unchanged(child, tmp_path: Path, capfd) -> None:
    (child["report"] / "message.txt").write_text(REFUSAL, encoding="utf-8")
    child["behaviour"] = "refusal"
    rc, run_dir = run_main(tmp_path, params_with_reference())
    assert rc == 1
    assert read(run_dir / "adapter_error.txt") == REFUSAL + "\n"
    assert REFUSAL.splitlines()[1] in capfd.readouterr().err      # the console saw it too
    assert not (run_dir / "outputs.json").exists() and not (run_dir / "adapter_cancelled.txt").exists()
    assert (run_dir / "engine_version.json").is_file()            # provenance, whatever the outcome


def test_main_reports_a_crash_as_a_crash(child, tmp_path: Path) -> None:
    child["behaviour"] = "crash"
    rc, run_dir = run_main(tmp_path, params_with_reference())
    assert rc == 1
    text = read(run_dir / "adapter_error.txt")
    assert text.startswith(CRASH_LINE + "\nTraceback (most recent call last):\n"), text
    assert text.endswith("ValueError: boom\n") and "[progress]" not in text


def test_main_reports_a_usage_error_with_exit_2(child, tmp_path: Path) -> None:
    child["behaviour"] = "usage"
    rc, run_dir = run_main(tmp_path, params_with_reference())
    assert rc == 2
    assert read(run_dir / "adapter_error.txt") == (
        "usage: python -m geohazard_pipeline.main [-h] input\n"
        "geohazard_pipeline: error: unrecognized arguments: --from\n")


def test_main_shows_a_question_and_keeps_it_out_of_the_refusal(child, tmp_path: Path, capfd) -> None:
    (child["report"] / "message.txt").write_text(REFUSAL, encoding="utf-8")
    child["behaviour"] = "question"
    rc, run_dir = run_main(tmp_path, params_with_reference())
    assert rc == 1
    assert "Accept mapping? [y = accept / e = edit / q = quit] " in capfd.readouterr().err   # shown
    assert read(run_dir / "adapter_error.txt") == REFUSAL + "\n"                          # not kept


def test_main_cancels_on_a_stop_after_a_question(child, tmp_path: Path) -> None:
    message = next(stop["message"] for stop in stops() if stop["prompt"] == "01.mapping_accept")
    (child["report"] / "message.txt").write_text(message, encoding="utf-8")
    child["behaviour"] = "question"
    rc, run_dir = run_main(tmp_path, params_with_reference())
    assert rc == 1 and read(run_dir / "adapter_cancelled.txt") == message + "\n"


def test_main_takes_relative_paths_against_its_own_folder(child, tmp_path: Path, monkeypatch) -> None:
    """The engine runs in the pipeline root: the adapter hands it absolute paths."""
    work = tmp_path / "work"
    (work / "job").mkdir(parents=True)
    (work / "params.json").write_text(json.dumps(params_with_reference()), encoding="utf-8")
    monkeypatch.chdir(work)
    rc = adapter.main(["run", "--params", "params.json", "--out", "job", "--cloud=cloud.txt", "--previous="])
    assert rc == 0
    argv = json.loads(read(child["report"] / "child.json"))["argv"]
    assert argv[0] == str(work / "cloud.txt")
    assert argv[argv.index("--config") + 1] == str(work / "job" / "config_overrides.json")
    assert argv[argv.index("--runs-dir") + 1] == str(work / "job")
    assert (work / "job" / "config_overrides.json").is_file()


@pytest.mark.parametrize("tag,says", [
    ("-v2", "starts with '-'"), ("--yes", "starts with '-'"), (" -north", "starts with '-'"),
    ("north/upper", "holds '/'"), ("a\\b", "holds '\\\\'"), ("v2:a", "holds ':'"), ("why?", "holds '?'"),
    ('say"', "holds '\"'"), ("a<b", "holds '<'"), ("a|b", "holds '|'"), ("a*", "holds '*'"), ("tab\tx", "holds '\\t'"),
])
def test_a_tag_the_engine_cannot_use_is_refused_before_launch(tmp_path: Path, monkeypatch, tag: str, says: str) -> None:
    """'-' first: argparse would read it as an option (exit 2). The others: the
    tag is part of the run folder's name - '/' and '\\' would nest it where
    nothing is registered, the rest are refused by the file system."""
    with pytest.raises(adapter.AdapterError) as refusal:
        adapter.build_cli_argv("run", {**defaults_for("run"), "tag": tag}, {"cloud": CLOUD}, tmp_path)
    assert says in str(refusal.value), str(refusal.value)
    pin_interface(monkeypatch, tmp_path)
    engine = fake_engine(monkeypatch)
    rc, run_dir = run_main(tmp_path, params_with_reference(tag=tag))
    assert rc == 2 and says in read(run_dir / "adapter_error.txt")
    assert engine.commands == []


def test_an_ordinary_tag_goes_out_unchanged(tmp_path: Path) -> None:
    for tag in ("v-2", "wall 3 (east)", "Qu\u00e9bec", "x_y.z"):
        argv = adapter.build_cli_argv("run", {**defaults_for("run"), "tag": tag}, {"cloud": CLOUD}, tmp_path)
        assert argv[argv.index("--tag") + 1] == tag


def test_the_adapters_own_lines_are_utf8_under_a_pipe(monkeypatch) -> None:
    """The shell decodes a non-interactive action's output as UTF-8 (QProcess)."""
    piped = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", newline="\n")
    monkeypatch.setattr(adapter.sys, "stdout", piped)
    monkeypatch.setattr(adapter.sys, "stderr", Terminal())
    adapter._utf8_output()
    print("Qu\u00e9bec \u2192 run", file=adapter.sys.stdout)
    piped.flush()
    assert piped.buffer.getvalue() == "Qu\u00e9bec \u2192 run\n".encode("utf-8")
    assert adapter.sys.stderr.getvalue() == ""               # a console is left alone


def test_main_writes_its_own_lines_in_utf8_under_a_pipe(tmp_path: Path, monkeypatch) -> None:
    """The stereonets action runs under the shell's QProcess (a cp1252 pipe):
    main() turns its own output to UTF-8 before the first print."""
    pin_interface(monkeypatch, tmp_path)
    tool = fake_engine(monkeypatch)
    native = tmp_path / "old_studio_run" / "2026-11-20_10-00-00_Qu\u00e9bec \u2192 N"
    (native / "01_ingest").mkdir(parents=True)
    (native / "manifest.json").write_text("{}", encoding="utf-8")
    for stage in ("03_facets", "04_edges"):
        mark_done(native, stage)
    piped = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", newline="\n")
    monkeypatch.setattr(adapter.sys, "stdout", piped)
    (tmp_path / "params.json").write_text("{}", encoding="utf-8")
    (tmp_path / "job").mkdir()
    rc = adapter.main(["stereonets", "--params", str(tmp_path / "params.json"), "--out", str(tmp_path / "job"),
                       "--previous=" + str(native / "manifest.json")])
    piped.flush()
    printed = piped.buffer.getvalue().decode("utf-8")           # would raise on cp1252 bytes
    assert rc == 0 and len(tool.commands) == 1
    assert "engine: " in printed and "Qu\u00e9bec \u2192 N" in printed


@pytest.mark.parametrize("prompt", [stop["prompt"] for stop in adapter.LAUNCH["operator_stops"]])
def test_main_cancels_on_each_operator_stop(child, tmp_path: Path, prompt: str) -> None:
    message = next(stop["message"] for stop in stops() if stop["prompt"] == prompt)
    (child["report"] / "message.txt").write_text(message, encoding="utf-8")
    child["behaviour"] = "refusal"
    rc, run_dir = run_main(tmp_path, params_with_reference())
    assert rc == 1                                                # non-zero: the shell then trusts the file
    assert read(run_dir / "adapter_cancelled.txt") == message + "\n"
    assert not (run_dir / "adapter_error.txt").exists() and not (run_dir / "outputs.json").exists()


def test_main_writes_the_config_as_ascii(child, tmp_path: Path, monkeypatch) -> None:
    """EI config.notes[12]: the loader opens it with the locale encoding."""
    real = adapter.build_config_overrides

    def with_a_non_ascii_value(params, **how):
        config = real(params, **how)
        config.setdefault("orientation", {})["candidate_crs"] = ["EPSG:2950 (Qu\u00e9bec)"]
        return config

    monkeypatch.setattr(adapter, "build_config_overrides", with_a_non_ascii_value)
    rc, run_dir = run_main(tmp_path, params_with_reference())
    assert rc == 0
    data = (run_dir / "config_overrides.json").read_bytes()
    data.decode("ascii")
    assert b"\\u00e9" in data
    assert json.loads(data)["orientation"]["candidate_crs"] == ["EPSG:2950 (Qu\u00e9bec)"]


# --------------------------------------------------------------------------- #
# progress.console 'always' only in a console window (V2 item 2)
# --------------------------------------------------------------------------- #


def test_console_progress_writes_always_only_for_a_terminal() -> None:
    config = adapter.build_config_overrides(params_with_reference())
    assert "progress" not in config
    console = adapter.console_progress(config, True)
    spec = adapter.LAUNCH["progress_console"]
    section, _dot, key = spec["path"].rpartition(".")
    assert console[section] == {key: "always"} and spec["value"] == "always"
    assert {name: value for name, value in console.items() if name != section} == config
    assert "progress" not in config                              # the config it was given is unchanged
    assert adapter.console_progress(config, False) is config


@pytest.mark.parametrize("terminal", [True, False])
def test_main_writes_progress_console_only_when_its_stderr_is_a_terminal(
        child, tmp_path: Path, monkeypatch, terminal: bool) -> None:
    monkeypatch.setattr(adapter, "_stderr_is_terminal", lambda: terminal)
    rc, run_dir = run_main(tmp_path, params_with_reference())
    assert rc == 0
    config = json.loads(read(run_dir / "config_overrides.json"))
    assert config.get("progress") == ({"console": "always"} if terminal else None)


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def test_stderr_is_terminal_never_raises(monkeypatch) -> None:
    monkeypatch.setattr(adapter.sys, "stderr", None)
    assert adapter._stderr_is_terminal() is False
    monkeypatch.setattr(adapter.sys, "stderr", io.StringIO())
    assert adapter._stderr_is_terminal() is False
    monkeypatch.setattr(adapter.sys, "stderr", Terminal())
    assert adapter._stderr_is_terminal() is True
    monkeypatch.setattr(adapter.sys, "stdout", Terminal())      # stdout's state does not count
    monkeypatch.setattr(adapter.sys, "stderr", io.StringIO())
    assert adapter._stderr_is_terminal() is False


@sibling
def test_progress_is_read_by_no_stage_and_moves_no_redo_floor() -> None:
    """The EI entries this rests on (cited in console_progress): 'auto' prints
    nothing on a piped stderr; progress.json is read by no resume rule; 01-05
    are reused without comparing settings and 06 compares its hazard keys only."""
    ei = interface()
    notes = ei["progress"]["notes"]
    assert "a UI that pipes stderr sees none" in notes[2]
    assert "no _DONE.json, output fingerprint, manifest or resume rule reads it" in notes[11]
    assert "without comparing their settings" in ei["cli"]["semantics"][7]
    assert "recorded hazard keys" in ei["cli"]["semantics"][8]
    assert ei["progress"]["config_keys"] == ["progress.heartbeat_s", "progress.console", "progress.file"]
    assert not any(entry["path"].startswith("progress.") for entry in adapter.ENTRIES)   # no field, no stage


# --------------------------------------------------------------------------- #
# The stereonets action (V2 item 4; GA1 section 8.5)
# --------------------------------------------------------------------------- #


def earlier_run(root: Path, *stages: str) -> Path:
    """An earlier run: studio folder > native folder with the given stages completed."""
    native = root / "old_studio_run" / "2026-11-20_10-00-00_audited"
    (native / "01_ingest").mkdir(parents=True)
    (native / "manifest.json").write_text(json.dumps({"input_file": "x.txt"}), encoding="utf-8")
    (native / "resolved_run.json").write_text("{}", encoding="utf-8")
    (root / "old_studio_run" / "manifest.json").write_text("{}", encoding="utf-8")
    for stage in stages:
        mark_done(native, stage)
    return native


@pytest.fixture()
def tool(monkeypatch, tmp_path: Path) -> FakeEngine:
    pin_interface(monkeypatch, tmp_path)
    return fake_engine(monkeypatch)


@pytest.mark.parametrize("stages,missing", [
    ((), "03_facets and 04_edges are"), (("03_facets",), "04_edges is"), (("04_edges",), "03_facets is")])
def test_stereonets_refuses_before_launch_without_03_and_04(tool, tmp_path: Path, stages, missing: str) -> None:
    native = earlier_run(tmp_path, *stages)
    rc, run_dir = run_main(tmp_path, {}, action="stereonets", previous=str(native / "resolved_run.json"))
    assert rc == 2
    text = read(run_dir / "adapter_error.txt")
    assert text.startswith("ERROR: stereonets: " + missing + " not completed for the run"), text
    assert tool.commands == []


def test_stereonets_follows_a_borrowed_stage_as_the_tool_does(tool, tmp_path: Path) -> None:
    """edge_free_stereonets.sources_from_run: <run>/<stage>/_DONE.json, else the
    source_run resolved_run.json records for that stage."""
    source = tmp_path / "source_run"
    mark_done(source, "03_facets")
    native = earlier_run(tmp_path, "04_edges")
    card = {"stages": {"03_facets": {"source_run": str(source)}}}
    (native / "resolved_run.json").write_text(json.dumps(card), encoding="utf-8")
    assert adapter.tool_stage_done(native, "03_facets") and adapter.tool_stage_done(native, "04_edges")
    rc, _run_dir = run_main(tmp_path, {}, action="stereonets", previous=str(native / "resolved_run.json"))
    assert rc == 0 and len(tool.commands) == 1
    card["stages"]["03_facets"]["source_run"] = str(tmp_path / "nowhere")
    (native / "resolved_run.json").write_text(json.dumps(card), encoding="utf-8")
    assert not adapter.tool_stage_done(native, "03_facets")
    for broken in ("[]", '{"stages": []}', '{"stages": {"03_facets": "x"}}', "{ not json"):
        (native / "resolved_run.json").write_text(broken, encoding="utf-8")
        assert not adapter.tool_stage_done(native, "03_facets"), broken


def test_stereonets_runs_the_tool_and_registers_a_report_of_the_files(tool, tmp_path: Path, capsys) -> None:
    native = earlier_run(tmp_path, "03_facets", "04_edges")
    folder = native / "analysis" / "stereonets"
    folder.mkdir(parents=True)
    for name in ("stereonet_comparison.png", "fisher_points.csv", "manifest.json"):
        (folder / name).write_text("x", encoding="utf-8")

    rc, run_dir = run_main(tmp_path, {}, action="stereonets", previous=str(native / "resolved_run.json"))

    assert rc == 0
    assert tool.commands == [adapter.tool_command("stereonets", native.resolve())]
    assert tool.merged == [True]                                  # its output streams into the log
    assert json.loads(read(run_dir / "outputs.json")) == {"stereonets_report": ["stereonets_report.json"]}
    report = json.loads(read(run_dir / "stereonets_report.json"))
    assert report["run_folder"] == str(native.resolve())
    assert report["files"] == sorted(str(path) for path in (native.resolve() / "analysis" / "stereonets").iterdir())
    assert report["command"] == tool.commands[0]
    assert report["pipeline_commit"] == "abc" and report["interface_schema"] == "engine-interface-1"
    assert "registers only files inside a job's own run folder" in report["about"]
    assert "engine: " in capsys.readouterr().out


def test_stereonets_shows_the_tools_own_refusal(tool, tmp_path: Path) -> None:
    native = earlier_run(tmp_path, "03_facets", "04_edges")
    tool.code, tool.lines = 1, ["S-1 stereonets: refused: 04_edges: facets_upstream does not match 03_facets"]
    rc, run_dir = run_main(tmp_path, {}, action="stereonets", previous=str(native / "resolved_run.json"))
    assert rc == 1
    assert read(run_dir / "adapter_error.txt") == tool.lines[0] + "\n"
    assert not (run_dir / "outputs.json").exists()


def test_stereonets_stops_at_the_gate_and_on_a_file_outside_any_run(tool, tmp_path: Path, monkeypatch) -> None:
    stray = tmp_path / "stray.csv"
    stray.write_text("x", encoding="utf-8")
    rc, run_dir = run_main(tmp_path, {}, action="stereonets", previous=str(stray))
    assert rc == 2 and "stereonets: " in read(run_dir / "adapter_error.txt")
    monkeypatch.setattr(adapter, "INTERFACE_FILE", tmp_path / "missing.json")
    native = earlier_run(tmp_path, "03_facets", "04_edges")
    rc, run_dir = run_main(tmp_path, {}, action="stereonets", previous=str(native / "resolved_run.json"))
    assert rc == 2 and read(run_dir / "adapter_error.txt").startswith(
        "ERROR: this plug speaks engine-interface-1; found ")
    assert tool.commands == []


def test_the_stereonets_action_in_the_manifest() -> None:
    action = load_manifest(ENGINE_DIR).action("stereonets")
    assert action.label == "Rebuild edge-free stereonets"
    assert not action.interactive
    assert [(slot.key, slot.type) for slot in action.inputs] == [("previous_run", "report")]
    assert [(slot.key, slot.type) for slot in action.outputs] == [(adapter.STEREONETS_REPORT_KEY, "report")]
    assert action.params == "params_stereonets.json" and action.presets is None
