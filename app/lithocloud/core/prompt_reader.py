"""The stream reader of a driven action (amendment A6, 2026-11-26).

Pure Python, no Qt and no clock of its own: the job feeds it the bytes of
the engine's stdout and the time (seconds, monotonic), so every rule can be
tested with fed bytes and a fake clock.

Rules:

* Bytes are decoded as UTF-8 incrementally - a character split across two
  chunks is joined, an invalid byte becomes U+FFFD; decoding never raises.
* A line ends at ``"\\n"``, at ``"\\r\\n"`` (one break, also when the two
  arrive in different chunks) and at a bare ``"\\r"``. Completed lines go to
  the log. The TAIL is the text after the last line end. A line longer than
  ``MAX_LINE`` characters goes to the log in pieces of at most that length,
  the tail keeping the newest half.
* A question is an unterminated tail that has been quiet: when the tail is
  not empty and nothing arrived for ``settle_ms``, the first entry whose
  anchor is inside the tail is the question. When no anchor matches and
  nothing arrived for ``unknown_ms``, it is an UNKNOWN question.
* A tail that follows a bare ``"\\r"`` is a line an engine redraws (a
  counter): an anchor still makes it a question, but it is an unknown one
  only when it ends like a prompt (``:``, ``?``, ``]`` or ``>`` and a
  space) - otherwise only after ten times ``unknown_ms``, so a counter that
  pauses does not look like a question and an engine waiting after one is
  still shown.
* A question is raised once per tail; any new byte resets the timers and
  withdraws a question that was raised but not answered (the engine went on
  without an answer).
* The text printed since the previous answer (or the start), ending with the
  question line, is the question's context; of a run of redrawn lines it
  keeps the last, as a console shows it.
* Answering finishes the question's line with the answer (a pipe does not
  echo it, a console would have) and clears the tail: the engine's next
  output starts a new line.
"""

from __future__ import annotations

import codecs
import re
from collections import deque
from dataclasses import dataclass

from .prompts import PromptEntry, PromptSpec

__all__ = [
    "CONTEXT_LINES",
    "MAX_LINE",
    "REDRAW_UNKNOWN_FACTOR",
    "UNKNOWN_TITLE",
    "LineSplitter",
    "PromptReader",
    "Question",
    "ends_like_prompt",
]

#: the heading of a question no entry of the prompts file knows
UNKNOWN_TITLE = "The engine asks something this version does not know"
#: how many completed lines a question's context keeps at most
CONTEXT_LINES = 5000
#: the longest line kept whole; a longer one goes to the log in pieces (a
#: single huge line would freeze the log view)
MAX_LINE = 16_384
#: a redrawn line that does not end like a prompt is an unknown question only
#: after this many times unknown_ms of quiet
REDRAW_UNKNOWN_FACTOR = 10

_BREAK = re.compile(r"\r\n|\r|\n")
_PROMPT_END = re.compile(r"[:?\]>][ \t]+\Z")


def ends_like_prompt(text: str) -> bool:
    """True when *text* ends like a question waiting for typing: ``:``,
    ``?``, ``]`` or ``>`` followed by at least one space."""
    return _PROMPT_END.search(text) is not None


class LineSplitter:
    """Incremental UTF-8 decoding and line splitting (see the module rules).

    ``feed`` returns the lines completed by a chunk; ``redrawn`` then tells,
    line by line, which of them ended with a bare carriage return (a console
    would draw the next line over them). ``tail`` is the text after the last
    line end; ``redraw`` tells whether that tail follows a bare carriage
    return. A bare ``"\\r"`` that ends an empty line completes nothing
    (``"\\rcount 2"`` is a redraw, not a blank line); ``"\\r\\n"`` always
    completes one line, an empty one included."""

    def __init__(self, *, max_line: int = MAX_LINE) -> None:
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self._max_line = max_line
        self._tail = ""
        self._redraw = False
        #: the previous chunk ended with "\r": a "\n" first in the next one
        #: belongs to it
        self._cr_open = False
        #: ...and that "\r" ended an empty line (completed nothing yet)
        self._cr_empty = False
        #: per line of the last feed: ended with a bare "\r"
        self.redrawn: list[bool] = []
        #: the last feed found that the previous feed's last line, reported as
        #: redrawn, ended with "\r\n" after all
        self.unredrawn_previous = False

    @property
    def tail(self) -> str:
        return self._tail

    @property
    def redraw(self) -> bool:
        return self._redraw

    def clear_tail(self) -> None:
        """Forget the tail (it was finished elsewhere, e.g. by an answer)."""
        self._tail = ""
        self._redraw = False
        self._cr_open = False
        self._cr_empty = False

    def feed(self, data: bytes) -> list[str]:
        return self._split(self._decoder.decode(bytes(data)))

    def finish(self) -> list[str]:
        """End of stream: flush the decoder; the unterminated tail, if any,
        is the last line."""
        lines = self._split(self._decoder.decode(b"", final=True))
        if self._cr_open:
            self._close_cr()
        if self._tail:
            lines.append(self._tail)
            self.redrawn.append(False)
        self.clear_tail()
        return lines

    # -- internals ----------------------------------------------------------- #

    def _close_cr(self) -> None:
        """The pending "\\r" turned out bare: the tail after it is a redraw."""
        self._cr_open = False
        self._cr_empty = False
        self._redraw = True

    def _emit(self, lines: list[str], line: str, redrawn: bool) -> None:
        lines.append(line)
        self.redrawn.append(redrawn)

    def _grow_tail(self, lines: list[str], text: str) -> None:
        self._tail += text
        if len(self._tail) > self._max_line:
            # to the log in pieces of at most max_line; the tail keeps its
            # newest half, so a question printed after a long run of text
            # stays whole (a cut at a fixed place could split its anchor)
            keep = self._max_line // 2
            head, self._tail = self._tail[:-keep], self._tail[-keep:]
            for start in range(0, len(head), self._max_line):
                self._emit(lines, head[start:start + self._max_line], False)

    def _split(self, text: str) -> list[str]:
        lines: list[str] = []
        self.redrawn = []
        self.unredrawn_previous = False
        if not text:
            return lines
        pos = 0
        if self._cr_open:
            if text[0] == "\n":            # the second half of a split "\r\n"
                if self._cr_empty:
                    self._emit(lines, "", False)
                else:
                    self.unredrawn_previous = True
                self._cr_open = self._cr_empty = False
                self._redraw = False
                pos = 1
            else:
                self._close_cr()
        for match in _BREAK.finditer(text, pos):
            self._grow_tail(lines, text[pos:match.start()])
            pos = match.end()
            brk = match.group()
            if brk == "\r" and pos == len(text):
                # maybe the first half of "\r\n": finish the line now (as a
                # redraw until the next chunk says otherwise)
                self._cr_open = True
                self._cr_empty = not self._tail
                if self._tail:
                    self._emit(lines, self._tail, True)
                self._tail = ""
                continue
            if brk == "\r":
                if self._tail:
                    self._emit(lines, self._tail, True)
                self._tail = ""
                self._redraw = True
                continue
            self._emit(lines, self._tail, False)
            self._tail = ""
            self._redraw = False
        self._grow_tail(lines, text[pos:])
        return lines


@dataclass(frozen=True)
class Question:
    """A question the engine waits on. ``entry`` is None for an unknown one."""

    entry: PromptEntry | None
    #: the unterminated line that holds the question, as printed
    line: str
    #: the lines printed since the previous answer (or the start), oldest
    #: first, NOT including ``line``
    context: tuple[str, ...]
    #: increases with every question the reader raises - its identity
    serial: int
    #: a remark of the studio's own, shown above the help (e.g. why a routine
    #: question came to the operator); '' for none
    note: str = ""

    @property
    def unknown(self) -> bool:
        return self.entry is None

    @property
    def id(self) -> str | None:
        return None if self.entry is None else self.entry.id

    @property
    def anchor(self) -> str | None:
        return None if self.entry is None else self.entry.anchor

    @property
    def mode(self) -> str:
        return "unknown" if self.entry is None else self.entry.mode

    @property
    def title(self) -> str:
        return UNKNOWN_TITLE if self.entry is None else self.entry.title

    @property
    def help(self) -> str:
        return "" if self.entry is None else self.entry.help

    @property
    def context_text(self) -> str:
        """The context and the question line, one text (the line last)."""
        return "\n".join(self.context + (self.line,))

    def same(self, other: "Question | None") -> bool:
        """The same raised question (a copy with a note included)."""
        return other is not None and other.serial == self.serial


class PromptReader:
    """Finds the engine's questions in its stdout (see the module rules)."""

    def __init__(self, spec: PromptSpec, *, context_lines: int = CONTEXT_LINES) -> None:
        self.spec = spec
        self._splitter = LineSplitter()
        self._context: deque[str] = deque(maxlen=context_lines)
        #: the last context line was redrawn: the next line takes its place
        self._context_redrawn = False
        self._last_output: float | None = None
        #: bumped by every chunk of output: "once per tail" means once per
        #: generation
        self._generation = 0
        self._raised_generation = -1
        self._serial = 0
        self._pending: Question | None = None
        #: questions withdrawn because output went on without an answer
        self.withdrawn = 0

    @property
    def tail(self) -> str:
        return self._splitter.tail

    @property
    def pending(self) -> Question | None:
        """The question raised and not yet answered or withdrawn."""
        return self._pending

    def feed(self, data: bytes, now: float) -> list[str]:
        """Take a chunk of stdout; return the lines it completed (for the
        log). Any byte resets the quiet timers and withdraws a pending
        question."""
        if not data:
            return []
        self._last_output = now
        self._generation += 1
        if self._pending is not None:
            self._pending = None
            self.withdrawn += 1
        lines = self._splitter.feed(data)
        self._add_context(lines, self._splitter.redrawn, self._splitter.unredrawn_previous)
        return lines

    def poll(self, now: float) -> Question | None:
        """A NEW question, or None. Call it regularly (the job does, every
        few tens of milliseconds)."""
        tail = self._splitter.tail
        if not tail or self._last_output is None:
            return None
        if self._raised_generation == self._generation:
            return None                    # raised once for this tail already
        quiet_ms = (now - self._last_output) * 1000.0
        if quiet_ms < self.spec.settle_ms:
            return None
        entry = self.spec.match(tail)
        if entry is None:
            wait_ms = self.spec.unknown_ms
            if self._splitter.redraw and not ends_like_prompt(tail):
                wait_ms *= REDRAW_UNKNOWN_FACTOR
            if quiet_ms < wait_ms:
                return None
        self._raised_generation = self._generation
        self._serial += 1
        self._pending = Question(
            entry=entry, line=tail, context=tuple(self._context), serial=self._serial
        )
        return self._pending

    def answered(self, question: Question, answer: str) -> str | None:
        """The *question* was answered with *answer*: return its line with
        the answer (what a console would show), clear the tail and start a
        new context. None - and nothing changes - when *question* is no
        longer the pending one (withdrawn, or answered already)."""
        if not question.same(self._pending):
            return None
        self._pending = None
        self._splitter.clear_tail()
        self._context.clear()
        self._context_redrawn = False
        return question.line + answer

    def finish(self) -> list[str]:
        """End of stream: the remaining text as lines (an unterminated tail
        included); a pending question is dropped."""
        self._pending = None
        lines = self._splitter.finish()
        self._add_context(lines, self._splitter.redrawn, self._splitter.unredrawn_previous)
        return lines

    def _add_context(self, lines: list[str], redrawn: list[bool], unredrawn_previous: bool) -> None:
        if unredrawn_previous:
            self._context_redrawn = False
        for line, was_redrawn in zip(lines, redrawn):
            if self._context_redrawn and self._context:
                # a console draws the next text over a redrawn line; an empty
                # one (the "\r\n" after a counter) leaves it as it stands
                if line:
                    self._context[-1] = line
            else:
                self._context.append(line)
            self._context_redrawn = was_redrawn
