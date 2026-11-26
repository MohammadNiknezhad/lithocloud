"""Amendment A6 (session V10): the driven launch path - a fake engine run as
a real subprocess over pipes: its questions found, the routine ones answered
at once, the others handed to the operator; the log, prompt_log.jsonl, the
failure text, cancel, and actions without prompts unchanged."""

from __future__ import annotations

import json
import locale
import subprocess
from pathlib import Path

import pytest
from PySide6.QtCore import QByteArray, QSettings, QTimer

from driven_fake import (
    ADAPTER_ERROR,
    FACE,
    GRID,
    MAPPING,
    NOTE,
    PROMPTS,
    REFUSAL,
    defaults,
    write_driven_engine,
)
from lithocloud.core import load_manifest, read_run_manifest
from lithocloud.ui import settings
from lithocloud.ui.job_runner import (
    AUTO_REPEAT_LIMIT,
    DRIVEN_ENV,
    PROMPT_LOG_NAME,
    STDERR_MARK,
    JobRequest,
    JobRunner,
    answered_line,
    one_line_answer,
)

TIMEOUT_MS = 30_000


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Never the registry: the safety switch is read from a temporary INI."""
    ini = str(tmp_path / "lithocloud.ini")
    legacy = str(tmp_path / "legacy.ini")
    monkeypatch.setattr(settings, "_store", lambda: QSettings(ini, QSettings.Format.IniFormat))
    monkeypatch.setattr(settings, "_legacy_store", lambda: QSettings(legacy, QSettings.Format.IniFormat))


class Harness:
    """A JobRunner over the fake engine; answers operator questions from a
    script of answers keyed by question id (``None`` = an unknown one)."""

    def __init__(self, qtbot, root: Path, prompts: dict | None = None) -> None:
        self.qtbot = qtbot
        self.folder = write_driven_engine(root, prompts=prompts)
        self.engine = load_manifest(self.folder)
        self.runner = JobRunner(root / "workspace")
        self.lines: list[str] = []
        self.asked: list = []
        self.closed = 0
        self.results: list = []
        self.answers: dict = {}
        self.runner.job_log.connect(self.lines.append)
        self.runner.question_asked.connect(self._on_asked)
        self.runner.question_closed.connect(self._on_closed)
        self.runner.job_finished.connect(lambda job, code, ok: self.results.append((job, code, ok)))

    def _on_asked(self, job, question) -> None:
        self.asked.append(question)
        if question.id in self.answers:
            text = self.answers[question.id]
            # as the window would: later, from the event loop
            QTimer.singleShot(0, lambda: self.runner.answer(question, text))

    def _on_closed(self, _job) -> None:
        self.closed += 1

    def submit(self, action: str = "ask", **params) -> None:
        self.runner.submit(JobRequest(self.engine, self.engine.action(action), params=defaults(**params)))

    def run(self, action: str = "ask", answers: dict | None = None, **params):
        self.answers = dict(answers or {})
        self.submit(action, **params)
        self.qtbot.waitUntil(lambda: bool(self.results), timeout=TIMEOUT_MS)
        return self.results[-1]

    def wait_question(self, count: int = 1) -> None:
        self.qtbot.waitUntil(lambda: len(self.asked) >= count, timeout=TIMEOUT_MS)

    def kill_leftover(self) -> None:
        """A test that failed half-way must not leave an engine waiting on input."""
        job = self.runner.current
        pid = job.pid() if job is not None and not job.done else None
        if pid:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


@pytest.fixture()
def harness(qtbot, tmp_path: Path):
    made = Harness(qtbot, tmp_path)
    yield made
    made.kill_leftover()


def prompt_log(job) -> list[dict]:
    path = job.run_dir / PROMPT_LOG_NAME
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def answers_of(job) -> dict:
    return json.loads((job.run_dir / "answers.json").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# the whole conversation
# --------------------------------------------------------------------------- #


def test_routine_questions_are_answered_and_the_others_go_to_the_operator(harness: Harness) -> None:
    job, code, ok = harness.run(answers={"map": "n", "face": "2", None: "my note éè — ok"})
    assert (code, ok) == (0, True), harness.lines
    assert answers_of(job) == {
        "grid": "", "mapping": "n", "face": "2", "note": "my note éè — ok",
        "env": [DRIVEN_ENV["PYTHONIOENCODING"], DRIVEN_ENV["PYTHONUNBUFFERED"]],
    }
    # the auto question never reached the operator; check, decision and the
    # unknown one did, in order, each closed when answered
    assert [(q.id, q.mode) for q in harness.asked] == [("map", "check"), ("face", "decision"), (None, "unknown")]
    assert harness.closed == 3
    assert job.driven and job.waiting_question is None and job.failure_text is None
    assert any("finished OK, 1 artifact(s) registered" in line for line in harness.lines)


def test_the_log_shows_each_question_completed_with_its_answer_and_who_gave_it(harness: Harness) -> None:
    job, _code, _ok = harness.run(answers={"map": "n", "face": "2", None: "note"})
    lines = harness.lines
    assert answered_line(GRID, "", "auto") == GRID + "   [auto, Enter]"
    for expected in (GRID + "   [auto, Enter]", MAPPING + "n   [operator]", FACE + "2   [operator]",
                     NOTE + "note   [operator]"):
        assert expected in lines, (expected, lines)
    # what the engine printed is in the log as lines, the non-ASCII one intact,
    # the "\r" counter as its redraws, stderr marked
    assert "fake: café — Δ °" in lines
    assert ["count 1/3", "count 2/3", "count 3/3"] == [line for line in lines if line.startswith("count ")]
    assert STDERR_MARK + "fake: a note on stderr" == "[stderr] fake: a note on stderr"
    assert "[stderr] fake: a note on stderr" in lines
    assert "fake: done" in lines
    # after an answer the engine's next output starts its own line
    assert lines.index(FACE + "2   [operator]") < lines.index(NOTE + "note   [operator]")
    assert any(line.startswith("(driven - ") for line in lines)


def test_prompt_log_has_one_record_per_answer(harness: Harness) -> None:
    job, _code, _ok = harness.run(answers={"map": "n", "face": "3", None: "café"})
    records = prompt_log(job)
    assert [(r["id"], r["anchor"], r["mode"], r["by"], r["answer"]) for r in records] == [
        ("grid", "default grid", "auto", "auto", ""),
        ("map", "column mapping", "check", "operator", "n"),
        ("face", "Which set is the face?", "decision", "operator", "3"),
        (None, None, "unknown", "operator", "café"),
    ]
    assert all(set(r) == {"time", "id", "anchor", "mode", "by", "answer"} for r in records)
    assert all(r["time"][:4].isdigit() and "T" in r["time"] for r in records)
    raw = (job.run_dir / PROMPT_LOG_NAME).read_bytes()
    assert "café".encode("utf-8") in raw and b"\r\n" not in raw


def test_a_check_question_answers_itself_when_its_run_option_is_on(harness: Harness) -> None:
    job, code, _ok = harness.run(answers={"face": "1", None: "x"}, accept=True)
    assert code == 0
    assert [q.id for q in harness.asked] == ["face", None]          # 'map' never asked
    assert answers_of(job)["mapping"] == "y"
    assert MAPPING + "y   [auto]" in harness.lines
    assert prompt_log(job)[1] == {**prompt_log(job)[1], "id": "map", "mode": "check", "by": "auto", "answer": "y"}


def test_with_the_run_option_off_the_check_question_waits(harness: Harness) -> None:
    harness.submit(accept=False)
    harness.wait_question()
    question = harness.asked[0]
    assert (question.id, question.title, question.help) == ("map", "Column mapping", "Check the proposed columns.")
    assert question.line == MAPPING
    job = harness.runner.current
    assert job.waiting_question is question
    # its context: what was printed since the previous answer - the auto
    # answer to the grid question came just before, nothing was printed since
    assert question.context == ()
    assert question.context_text == MAPPING
    harness.runner.cancel_current()
    harness.qtbot.waitUntil(lambda: bool(harness.results), timeout=TIMEOUT_MS)


def test_a_question_split_across_writes_is_one_question(harness: Harness) -> None:
    job, code, _ok = harness.run(case="chunks")
    assert code == 0 and harness.asked == []
    assert answers_of(job) == {"grid": ""}
    assert GRID + "   [auto, Enter]" in harness.lines


def test_output_that_goes_on_withdraws_an_unknown_question(harness: Harness) -> None:
    job, code, ok = harness.run(case="goes_on")
    assert (code, ok) == (0, True)
    assert [q.mode for q in harness.asked] == ["unknown"]
    assert harness.asked[0].line == "Working... "
    assert harness.closed == 1                       # closed without an answer
    assert "Working... done" in harness.lines
    assert not (job.run_dir / PROMPT_LOG_NAME).exists()


def test_one_line_answer() -> None:
    assert one_line_answer("value\r\n") == "value"          # a pasted cell
    assert one_line_answer("value\n") == "value"
    assert one_line_answer("value\r") == "value"
    assert one_line_answer("") == "" and one_line_answer("\n") == ""
    assert one_line_answer(" spaced ") == " spaced "        # sent as typed
    for bad in ("a\nb", "a\rb", "a\n\n", "a\r\n\r\n", "\na"):
        assert one_line_answer(bad) is None, bad


def test_a_stale_or_multi_line_answer_is_refused(harness: Harness) -> None:
    harness.submit(case="wait")
    harness.wait_question()
    question = harness.asked[0]
    assert harness.runner.answer(question, "1\n2") is False
    assert harness.runner.answer(question, "1\r2") is False
    assert harness.runner.answer(question, "2\r\n") is True     # one trailing break dropped
    assert harness.runner.answer(question, "3") is False           # answered already
    harness.qtbot.waitUntil(lambda: bool(harness.results), timeout=TIMEOUT_MS)
    job, code, _ok = harness.results[-1]
    assert code == 0 and "fake: got 2" in harness.lines
    assert [r["answer"] for r in prompt_log(job)] == ["2"]
    assert FACE + "2   [operator]" in harness.lines


def test_a_routine_question_asked_again_and_again_goes_to_the_operator(harness: Harness) -> None:
    """An engine that rejects the automatic answer is never fed it a fourth
    time: the operator answers."""
    job, code, _ok = harness.run(case="reask", answers={"grid": "y"})
    assert code == 0 and "fake: got y" in harness.lines
    assert AUTO_REPEAT_LIMIT == 3
    assert [(r["id"], r["by"], r["answer"]) for r in prompt_log(job)] == [
        ("grid", "auto", ""), ("grid", "auto", ""), ("grid", "auto", ""), ("grid", "operator", "y")]
    (asked,) = harness.asked
    assert asked.id == "grid" and asked.mode == "auto"
    assert asked.note == ("LithoCloud answered this question by itself 3 times in a row (Enter) and the "
                          "engine asked again - answer it yourself.")
    assert harness.lines.count(GRID + "   [auto, Enter]") == 3


def test_an_answer_is_not_sent_while_unread_output_waits(harness: Harness) -> None:
    """Output already in the pipe means the engine went on: the answer would
    land on a later question. (The pipe is stubbed: no timing involved.)"""
    harness.submit(case="wait")
    harness.wait_question()
    job = harness.runner.current
    question = harness.asked[0]
    job._timer.stop()                                    # no poll in between
    proc = job._proc
    real_read, real_write = proc.readAllStandardOutput, proc.write
    waiting = [b" (still thinking)\r\n"]
    proc.readAllStandardOutput = lambda: QByteArray(waiting.pop() if waiting else bytes(real_read()))
    proc.waitForReadyRead = lambda *_: False
    written: list = []
    proc.write = lambda data: written.append(bytes(data)) or len(bytes(data))
    assert job.answer(question, "1") is False
    assert written == [] and harness.closed == 1 and job.waiting_question is None
    assert FACE + " (still thinking)" in harness.lines
    assert not (job.run_dir / PROMPT_LOG_NAME).exists()
    proc.write = real_write
    harness.runner.cancel_current()
    harness.qtbot.waitUntil(lambda: bool(harness.results), timeout=TIMEOUT_MS)


# --------------------------------------------------------------------------- #
# the job ends, or is cancelled, while a question waits
# --------------------------------------------------------------------------- #


def test_the_job_ending_closes_a_waiting_question(harness: Harness) -> None:
    closed_before_finish: list[int] = []
    harness.runner.job_finished.connect(lambda *_: closed_before_finish.append(harness.closed))
    harness.submit(case="ask_then_exit")
    harness.wait_question()
    assert harness.closed == 0
    (harness.runner.current.run_dir / "go").write_text("", encoding="utf-8")   # the engine ends by itself
    harness.qtbot.waitUntil(lambda: bool(harness.results), timeout=TIMEOUT_MS)
    job, code, ok = harness.results[-1]
    assert (code, ok) == (0, True)
    assert [q.id for q in harness.asked] == ["face"]
    assert closed_before_finish == [1]               # closed once, before job_finished
    assert harness.closed == 1
    assert job.waiting_question is None
    assert FACE in harness.lines                     # the unanswered question line is logged


def test_cancel_closes_the_question_and_records_cancelled(harness: Harness) -> None:
    harness.submit(case="wait")
    harness.wait_question()
    assert harness.closed == 0
    harness.runner.cancel_current()
    assert harness.closed == 1                       # at once, not when the process is gone
    harness.qtbot.waitUntil(lambda: bool(harness.results), timeout=TIMEOUT_MS)
    job, code, ok = harness.results[-1]
    assert not ok and code != 0 and job.cancelled
    assert read_run_manifest(job.run_dir).get("cancelled") is True
    assert job.failure_text is None
    assert any(line.startswith("=== cancelled") for line in harness.lines)
    assert harness.runner.answer(harness.asked[0], "1") is False


def test_an_operator_stop_inside_the_engine_is_cancelled_not_failed(harness: Harness) -> None:
    job, code, ok = harness.run(case="engine_cancel", answers={"face": "q"})
    assert code == 1 and not ok and job.engine_cancelled
    assert job.failure_text is None
    assert "--- adapter_cancelled.txt ---" in harness.lines
    assert "Stopped by the operator (q)." in harness.lines


# --------------------------------------------------------------------------- #
# stderr and the failure text
# --------------------------------------------------------------------------- #


def test_stderr_is_marked_in_the_log_and_kept_as_the_failure_text(harness: Harness) -> None:
    job, code, ok = harness.run(case="refuse")
    assert (code, ok) == (1, False)
    for line in REFUSAL.splitlines():
        assert STDERR_MARK + line in harness.lines
    assert job.failure_text == REFUSAL + "\n"            # unchanged: indentation, every line
    assert "=== FAILED with exit code 1 ===" in harness.lines


def test_adapter_error_txt_wins_over_stderr(harness: Harness) -> None:
    job, code, _ok = harness.run(case="adapter_error")
    assert code == 1
    assert job.failure_text == ADAPTER_ERROR
    assert "[stderr] fake: see adapter_error.txt" in harness.lines
    assert "--- adapter_error.txt ---" in harness.lines          # echoed as before


def test_a_crash_keeps_its_traceback_as_the_failure_text(harness: Harness) -> None:
    job, code, _ok = harness.run(case="crash")
    assert code == 1
    assert job.failure_text.startswith("Traceback (most recent call last):")
    assert "RuntimeError: fake: injected crash" in job.failure_text
    assert any(line.startswith("[stderr] Traceback") for line in harness.lines)


def test_the_failure_text_decodes_each_line_on_its_own(harness: Harness) -> None:
    """A tool's cp1252 line must not garble the engine's UTF-8 line."""
    job, code, _ok = harness.run(case="mixed_stderr")
    assert code == 1
    tool = "tool: Datei Gr\u00f6\u00dfe ung\u00fcltig".encode("cp1252").decode(
        locale.getpreferredencoding(False) or "latin-1", errors="replace")
    assert job.failure_text == "engine: cannot read C:/donn\u00e9es/scan \u2014 2.0 \u00b0\n" + tool + "\n"


def test_a_program_that_cannot_start_ends_the_job_and_its_timer(harness: Harness) -> None:
    text = (harness.folder / "engine.yaml").read_text(encoding="utf-8")
    (harness.folder / "engine.yaml").write_text(
        text.replace("{python} fake.py", "no-such-program-v10 fake.py"), encoding="utf-8")
    harness.engine = load_manifest(harness.folder)
    job, code, ok = harness.run(case="quiet")
    assert (code, ok) == (-1, False) and job.driven and job.done
    assert any("process failed to start" in line for line in harness.lines)
    harness.qtbot.wait(150)
    assert not job._timer.isActive()                    # nothing keeps polling


def test_a_successful_run_has_no_failure_text(harness: Harness) -> None:
    job, code, _ok = harness.run(case="quiet")
    assert code == 0 and job.failure_text is None
    assert job.stderr_text() == ""


# --------------------------------------------------------------------------- #
# setup, the run manifest, and actions without prompts
# --------------------------------------------------------------------------- #


def test_a_driven_run_is_recorded_as_such(harness: Harness) -> None:
    job, _code, _ok = harness.run(case="quiet")
    extra = read_run_manifest(job.run_dir)
    assert extra.get("driven") is True and extra.get("prompts") == "prompts_ask.json"
    assert extra.get("interactive") is True


def test_a_broken_prompts_file_stops_the_job_before_any_run_folder(qtbot, tmp_path: Path) -> None:
    bad = dict(PROMPTS, prompts=[{"id": "x", "anchor": "x", "mode": "maybe"}])
    harness = Harness(qtbot, tmp_path, prompts=bad)
    harness.submit(case="quiet")
    qtbot.waitUntil(lambda: any("could not start job" in line for line in harness.lines), timeout=TIMEOUT_MS)
    message = next(line for line in harness.lines if "could not start job" in line)
    assert "prompts_ask.json: prompts[0] (id 'x'): 'mode' 'maybe'" in message
    assert not (tmp_path / "workspace" / "runs").exists() or not any((tmp_path / "workspace" / "runs").iterdir())
    assert harness.results == []


def test_an_auto_if_on_a_missing_run_option_is_refused_at_start(qtbot, tmp_path: Path) -> None:
    bad = json.loads(json.dumps(PROMPTS))
    bad["prompts"][1]["auto_if"]["param"] = "acept"
    harness = Harness(qtbot, tmp_path, prompts=bad)
    harness.submit(case="quiet")
    qtbot.waitUntil(lambda: any("could not start job" in line for line in harness.lines), timeout=TIMEOUT_MS)
    assert any("'acept' is not a field of the action's params file" in line for line in harness.lines)


def test_a_background_action_is_unchanged(harness: Harness) -> None:
    job, code, _ok = harness.run(action="background", case="quiet")
    assert code == 0 and not job.driven
    extra = read_run_manifest(job.run_dir)
    assert "driven" not in extra and "prompts" not in extra
    assert "fake: start background (quiet)" in harness.lines
    assert not any(line.startswith("(driven") for line in harness.lines)
    assert not (job.run_dir / PROMPT_LOG_NAME).exists()


def test_an_interactive_action_without_prompts_still_opens_its_console(harness: Harness) -> None:
    """The console path as before (a console window may flash briefly)."""
    job, code, _ok = harness.run(action="plain", case="quiet")
    assert code == 0 and not job.driven
    assert any("running in its own console window" in line for line in harness.lines)
    extra = read_run_manifest(job.run_dir)
    assert "driven" not in extra and "prompts" not in extra
