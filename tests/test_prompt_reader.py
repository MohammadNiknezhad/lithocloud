"""Amendment A6 (session V10): the stream reader of a driven action, driven
by fed bytes and a fake clock (seconds) - no process, no Qt, no sleeping."""

from __future__ import annotations

import pytest

from lithocloud.core import parse_prompts
from lithocloud.core.prompt_reader import (
    MAX_LINE,
    REDRAW_UNKNOWN_FACTOR,
    UNKNOWN_TITLE,
    LineSplitter,
    PromptReader,
    Question,
    ends_like_prompt,
)

SPEC = parse_prompts(
    {
        "schema": 1,
        "settle_ms": 800,
        "unknown_ms": 3000,
        "prompts": [
            {"id": "grid", "anchor": "default grid", "mode": "auto", "answer": "",
             "title": "Default grid"},
            {"id": "map", "anchor": "column mapping", "mode": "check",
             "auto_if": {"param": "accept", "answer": "y"}, "title": "Column mapping",
             "help": "Check the proposed columns."},
            {"id": "face", "anchor": "Which set is the face?", "mode": "decision",
             "title": "Face set"},
        ],
    },
    source="prompts_test.json",
)

GRID = "Proceed with the default grid (2.0 m)? [Y/n] "
MAPPING = "Accept the proposed column mapping x, y, z -> E, N, Z? [y/n] "
FACE = "Which set is the face? [1/2/3] "
NOTE = "Type a short note and press Enter: "


def reader(**over) -> PromptReader:
    return PromptReader(SPEC, **over)


def ask(rd: PromptReader, text: str, at: float) -> list[str]:
    return rd.feed(text.encode("utf-8"), at)


# --------------------------------------------------------------------------- #
# decoding and lines
# --------------------------------------------------------------------------- #


def test_a_utf8_character_split_across_chunks_is_joined() -> None:
    rd = reader()
    assert rd.feed(b"caf\xc3", 0.0) == []
    assert rd.feed(b"\xa9 \xe2", 0.1) == []
    assert rd.feed(b"\x80", 0.2) == []
    assert rd.feed(b"\x94 \xce\x94\r\n", 0.3) == ["café — Δ"]


def test_invalid_bytes_become_replacement_characters_and_never_raise() -> None:
    rd = reader()
    assert rd.feed(b"bad \xff\xfe byte\n", 0.0) == ["bad �� byte"]
    assert rd.feed(b"cut \xe2\x80", 0.1) == []
    assert rd.finish() == ["cut �"]           # a sequence cut by the end of the stream


def test_crlf_is_one_line_end_even_split_across_chunks() -> None:
    rd = reader()
    assert rd.feed(b"one\r\ntwo\n", 0.0) == ["one", "two"]
    assert rd.feed(b"three\r", 0.1) == ["three"]       # finished at once...
    assert rd.feed(b"\nfour\r", 0.2) == ["four"]       # ...and the "\n" adds no blank line
    assert rd.feed(b"\n", 0.3) == []
    assert rd.tail == ""


def test_blank_lines_survive_in_both_line_endings() -> None:
    rd = reader()
    assert rd.feed(b"a\n\nb\r\n\r\nc\r\n", 0.0) == ["a", "", "b", "", "c"]
    assert rd.feed(b"\r", 0.1) == []                   # an empty line's "\r"...
    assert rd.feed(b"\n", 0.2) == [""]                 # ...completed by its "\n"


def test_nul_bytes_are_just_text() -> None:
    rd = reader()
    assert rd.feed(b"a\x00b\n", 0.0) == ["a\x00b"]


def test_a_very_long_line_goes_to_the_log_in_pieces() -> None:
    rd = reader()
    long = "x" * 200_000
    lines = rd.feed((long + "\n").encode(), 0.0)
    assert MAX_LINE == 16_384 and all(len(line) <= MAX_LINE for line in lines)
    assert "".join(lines) == long


@pytest.mark.parametrize("size", [MAX_LINE - 5, 3 * MAX_LINE + 7, 1_000_003])
def test_a_long_run_without_a_line_break_keeps_the_question_findable(size: int) -> None:
    """Wherever the cut falls - even just before the question - the question
    line stays whole in the tail."""
    rd = reader()
    filler = b"y" * size
    pieces: list[str] = []
    for start in range(0, size, 4093):
        pieces += rd.feed(filler[start:start + 4093], 0.0)
    pieces += ask(rd, GRID, 0.0)
    assert len(rd.tail) <= MAX_LINE and rd.tail.endswith(GRID)
    assert all(len(piece) <= MAX_LINE for piece in pieces)
    assert "".join(pieces) + rd.tail == filler.decode() + GRID       # nothing lost
    question = rd.poll(0.8)
    assert question is not None and question.id == "grid"


# --------------------------------------------------------------------------- #
# carriage-return counters never look like a question
# --------------------------------------------------------------------------- #


def test_a_counter_redrawn_with_cr_does_not_look_like_a_question() -> None:
    rd = reader()
    assert ask(rd, "\rcounting 1/5", 0.0) == []        # a bare "\r" on an empty line: no blank line
    assert ask(rd, "\rcounting 2/5", 0.1) == ["counting 1/5"]
    assert rd.tail == "counting 2/5"
    assert rd.poll(0.1 + 3.0) is None                  # quiet for unknown_ms: a counter, not a question
    assert rd.poll(0.1 + 29.9) is None
    assert ask(rd, "\rcounting 3/5\r", 20.0) == ["counting 2/5", "counting 3/5"]
    assert rd.tail == "" and rd.poll(200.0) is None
    assert ask(rd, "\n", 201.0) == []                  # the "\r\n" split: no extra blank line


def test_a_redrawn_line_quiet_ten_times_unknown_ms_is_shown_after_all() -> None:
    """An engine stuck after a counter is never hidden for good."""
    rd = reader()
    ask(rd, "\rcounting 2/5", 0.0)
    assert REDRAW_UNKNOWN_FACTOR == 10
    assert rd.poll(29.999) is None
    question = rd.poll(30.0)
    assert question is not None and question.unknown and question.line == "counting 2/5"


def test_a_counter_ending_in_a_bracket_without_a_space_stays_silent() -> None:
    rd = reader()
    ask(rd, "\r 45%|####      | 9/20 [00:02<00:03, 3.6it/s]", 0.0)
    assert rd.poll(3.0) is None and rd.poll(29.0) is None


@pytest.mark.parametrize("text, expected", [
    (NOTE, True), (FACE, True), ("Pick one [a/b]: ", True), ("name> ", True), ("Sure?  ", True),
    ("counting 2/5", False), ("Pick one [a/b]:", False), ("3.6it/s]", False), ("done: \n", False),
])
def test_ends_like_prompt(text, expected) -> None:
    assert ends_like_prompt(text) is expected


def test_a_counter_with_the_cr_at_the_end_leaves_no_tail() -> None:
    rd = reader()
    assert ask(rd, "step 1\rstep 2\rstep 3\r", 0.0) == ["step 1", "step 2", "step 3"]
    assert rd.tail == "" and rd.poll(100.0) is None
    assert rd.feed(b"x", 0.1) == [] and rd.tail == "x"
    assert rd.poll(10.0) is None                       # a redrawn line, not like a prompt


def test_a_question_nobody_knows_after_a_suffix_counter_is_shown() -> None:
    """The chunks a real engine's ``print(..., end="\\r")`` counter sends, then
    a question no entry knows, on the same line."""
    rd = reader()
    for chunk in (b"  normals 1/3", b"\r", b"  normals 2/3", b"\r", b"  normals 3/3", b"\r"):
        rd.feed(chunk, 0.0)
    ask(rd, NOTE, 0.0)
    assert rd.poll(2.999) is None
    question = rd.poll(3.0)
    assert question is not None and question.unknown and question.line == NOTE


def test_a_question_on_a_redrawn_line_is_still_found_by_its_anchor() -> None:
    rd = reader()
    ask(rd, "\rcounting 5/5" + GRID, 0.0)
    question = rd.poll(0.8)
    assert question is not None and question.id == "grid"
    assert question.line == "counting 5/5" + GRID


def test_after_a_line_feed_the_redraw_rule_no_longer_applies() -> None:
    rd = reader()
    ask(rd, "\rcounting 5/5\r\n" + NOTE, 0.0)
    assert rd.poll(3.0).unknown


# --------------------------------------------------------------------------- #
# questions
# --------------------------------------------------------------------------- #


def test_a_question_is_a_quiet_unterminated_tail_holding_an_anchor() -> None:
    rd = reader()
    assert ask(rd, "demo: starting\n" + GRID, 0.0) == ["demo: starting"]
    assert rd.poll(0.0) is None
    assert rd.poll(0.799) is None                      # not quiet long enough
    question = rd.poll(0.8)
    assert isinstance(question, Question)
    assert (question.id, question.mode, question.anchor, question.title) == (
        "grid", "auto", "default grid", "Default grid")
    assert question.line == GRID and question.context == ("demo: starting",)
    assert rd.pending is question


def test_a_question_split_across_chunks_settles_from_its_last_byte() -> None:
    rd = reader()
    ask(rd, "Proceed with the def", 0.0)
    assert rd.poll(0.5) is None
    ask(rd, "ault grid (2.0 m)? [Y/n] ", 0.6)
    assert rd.poll(1.3) is None                        # 0.7 s after the last byte
    question = rd.poll(1.41)
    assert question is not None and question.line == GRID


def test_the_anchor_is_found_inside_the_line_not_only_at_its_end() -> None:
    rd = reader()
    ask(rd, MAPPING, 0.0)
    question = rd.poll(1.0)
    assert question.id == "map" and question.help == "Check the proposed columns."
    assert not MAPPING.rstrip().endswith("column mapping")


def test_an_anchor_in_a_completed_line_is_not_a_question() -> None:
    rd = reader()
    ask(rd, "the default grid is 2.0 m\n", 0.0)
    assert rd.poll(100.0) is None


def test_output_resuming_before_settle_ms_resets_the_timer() -> None:
    rd = reader()
    ask(rd, "Proceed with the default grid", 0.0)
    assert rd.poll(0.7) is None
    ask(rd, " (2.0 m)? [Y/n] ", 0.75)                  # more of the same line
    assert rd.poll(1.5) is None
    assert rd.poll(1.56).line == GRID
    rd2 = reader()
    ask(rd2, GRID, 0.0)
    ask(rd2, "\nit went on\n", 0.5)                    # a line end: no tail, no question
    assert rd2.poll(100.0) is None


def test_an_unmatched_tail_is_an_unknown_question_after_unknown_ms() -> None:
    rd = reader()
    ask(rd, "demo: note please\n" + NOTE, 0.0)
    assert rd.poll(0.9) is None                        # settled, but no entry knows it
    assert rd.poll(2.999) is None
    question = rd.poll(3.0)
    assert question.unknown and question.entry is None
    assert (question.id, question.anchor, question.mode) == (None, None, "unknown")
    assert question.title == UNKNOWN_TITLE == "The engine asks something this version does not know"
    assert question.help == "" and question.line == NOTE
    assert question.context_text == "demo: note please\n" + NOTE


def test_a_question_is_raised_once_per_tail() -> None:
    rd = reader()
    ask(rd, FACE, 0.0)
    first = rd.poll(1.0)
    assert first is not None and first.serial == 1
    assert rd.poll(2.0) is None and rd.poll(50.0) is None
    assert rd.pending is first


def test_new_output_withdraws_a_question_that_was_not_answered() -> None:
    rd = reader()
    ask(rd, "Working... ", 0.0)
    first = rd.poll(3.0)
    assert first.unknown and rd.pending is first
    assert ask(rd, "done\n", 4.0) == ["Working... done"]
    assert rd.pending is None and rd.withdrawn == 1
    assert rd.answered(first, "late") is None          # a withdrawn question takes no answer
    ask(rd, FACE, 5.0)
    second = rd.poll(6.0)
    assert second.id == "face" and second.serial == 2
    # a withdrawn question does not start a new context
    assert second.context == ("Working... done",)


def test_the_same_tail_extended_is_raised_again() -> None:
    rd = reader()
    ask(rd, "Which set is the face?", 0.0)
    assert rd.poll(1.0).line == "Which set is the face?"
    ask(rd, " [1/2/3] ", 1.5)                           # the engine went on on the same line
    again = rd.poll(2.5)
    assert again is not None and again.line == FACE and again.serial == 2


def test_two_questions_in_a_row_each_with_its_own_context() -> None:
    rd = reader()
    ask(rd, "demo: one\ndemo: two\n" + GRID, 0.0)
    first = rd.poll(1.0)
    assert first.context == ("demo: one", "demo: two")
    assert rd.answered(first, "") == GRID              # the line as a console shows it
    assert rd.tail == "" and rd.pending is None
    # the engine's next output starts a new line, as after a console's echo
    assert ask(rd, "demo: grid accepted\r\n" + MAPPING, 1.1) == ["demo: grid accepted"]
    second = rd.poll(2.0)
    assert second.id == "map" and second.serial == 2
    assert second.context == ("demo: grid accepted",)
    assert rd.answered(second, "y") == MAPPING + "y"
    ask(rd, FACE, 2.1)                                  # straight after, nothing printed between
    third = rd.poll(3.0)
    assert third.id == "face" and third.context == ()


def test_answering_twice_or_a_stale_question_changes_nothing() -> None:
    rd = reader()
    ask(rd, FACE, 0.0)
    question = rd.poll(1.0)
    assert rd.answered(question, "2") == FACE + "2"
    assert rd.answered(question, "3") is None
    other = Question(entry=None, line="x", context=(), serial=99)
    assert rd.answered(other, "y") is None


def test_the_context_keeps_the_last_state_of_a_redrawn_line() -> None:
    rd = reader()
    ask(rd, "proposal: x, y, z -> E, N, Z\r\n", 0.0)
    for i in range(1, 6001):
        rd.feed("  normals {0}/6000".format(i).encode(), 0.0)
        rd.feed(b"\r", 0.0)
    ask(rd, "\r\ndemo: normals done\r\n" + FACE, 0.0)
    question = rd.poll(1.0)
    assert question.context == ("proposal: x, y, z -> E, N, Z", "  normals 6000/6000", "demo: normals done")


def test_the_context_is_capped() -> None:
    rd = reader(context_lines=3)
    ask(rd, "1\n2\n3\n4\n5\n" + FACE, 0.0)
    assert rd.poll(1.0).context == ("3", "4", "5")


def test_no_output_or_an_empty_tail_is_never_a_question() -> None:
    rd = reader()
    assert rd.poll(100.0) is None
    ask(rd, "all done\n", 0.0)
    assert rd.poll(100.0) is None
    assert rd.feed(b"", 1.0) == []


def test_an_empty_chunk_does_not_reset_the_timer() -> None:
    rd = reader()
    ask(rd, GRID, 0.0)
    rd.feed(b"", 0.7)
    assert rd.poll(0.8) is not None


def test_a_chunk_of_half_a_character_resets_the_timer() -> None:
    rd = reader()
    ask(rd, GRID, 0.0)
    rd.feed(b"\xc3", 0.7)                              # bytes arrived, no character yet
    assert rd.poll(0.8) is None
    assert rd.poll(1.6) is not None


def test_finish_returns_the_unterminated_tail_and_drops_a_pending_question() -> None:
    rd = reader()
    ask(rd, "last words\n" + NOTE, 0.0)
    assert rd.poll(3.0) is not None
    assert rd.finish() == [NOTE]
    assert rd.pending is None and rd.tail == ""


@pytest.mark.parametrize(
    "chunks, lines, tail",
    [
        ([b"a\rb"], ["a"], "b"),
        ([b"a\r", b"b"], ["a"], "b"),
        ([b"a\r", b"\r\n"], ["a", ""], ""),
        ([b"\r\r\n"], [""], ""),
        ([b"x\r\n\ry"], ["x"], "y"),
    ],
)
def test_line_splitter_cases(chunks, lines, tail) -> None:
    splitter = LineSplitter()
    got: list[str] = []
    for chunk in chunks:
        got += splitter.feed(chunk)
    assert got == lines and splitter.tail == tail


def test_line_splitter_reports_redrawn_lines() -> None:
    splitter = LineSplitter()
    assert splitter.feed(b"a\rb\r\nc\n") == ["a", "b", "c"]
    assert splitter.redrawn == [True, False, False]
    assert splitter.feed(b"d\r") == ["d"] and splitter.redrawn == [True]   # maybe half a CRLF
    assert splitter.feed(b"\ne") == [] and splitter.unredrawn_previous     # it was
    assert splitter.feed(b"\r") == ["e"] and splitter.redrawn == [True]
    assert splitter.feed(b"f") == [] and not splitter.unredrawn_previous and splitter.redraw
