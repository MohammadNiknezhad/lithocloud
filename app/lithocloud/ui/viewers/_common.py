"""What the result viewers share: the limits, the file kinds, the background
read, sizes and one-line reasons (amendment A9, 2026-11-24).

Every limit a viewer applies is defined here, so the report and the docs can
point at one place.
"""

from __future__ import annotations

import html
import locale
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QObject, QTimer, Signal

__all__ = [
    "FIGURE_SUFFIXES",
    "IMAGE_ALLOCATION_MB",
    "LINE_MAX_CHARS",
    "POINTCLOUD_SUFFIXES",
    "READ_POLL_MS",
    "RECORD_SUFFIXES",
    "SNIFF_BYTES",
    "SNIFF_LINES",
    "TABLE_MAX_CHARS",
    "TABLE_MAX_ROWS",
    "TABLE_SIZED_ROWS",
    "TABLE_SUFFIXES",
    "TEXT_HEAD_BYTES",
    "TEXT_MAX_BYTES",
    "TEXT_SUFFIXES",
    "TREE_MAX_CHILDREN",
    "VALUE_MAX_CHARS",
    "BackgroundRead",
    "ReadFailed",
    "cell_text",
    "cut_long_lines",
    "decode_head",
    "file_kind",
    "human_size",
    "one_line",
    "plain_tooltip",
    "text_encoding",
]

# --------------------------------------------------------------------------- #
# Limits
# --------------------------------------------------------------------------- #

#: A table shows at most this many data rows (the header row not counted);
#: the rest of the file is only counted, for "showing 5,000 of N rows".
TABLE_MAX_ROWS = 5_000
#: ... and stops filling the grid earlier when the cells shown reach this
#: many characters (a file of a few very wide rows must not fill the memory).
#: Also the longest single cell the reader accepts.
TABLE_MAX_CHARS = 16_000_000
#: Column widths come from the header and this many first rows, measured on
#: the worker thread (sizing columns from the model on the GUI thread froze
#: the window - review VIEWERS-1).
TABLE_SIZED_ROWS = 200
#: A JSON file is parsed into a tree, and a text file shown whole, only up to
#: this size ...
TEXT_MAX_BYTES = 5 * 1024 * 1024
#: ... above it only its first TEXT_HEAD_BYTES are shown, as text (filling a
#: text box with megabytes blocks the window - review VIEWERS-2).
TEXT_HEAD_BYTES = 1024 * 1024
#: A tree node lists at most this many children; Open externally shows the rest.
TREE_MAX_CHILDREN = 1_000
#: A tree or grid cell shows at most this many characters of a value, then
#: says how long it is (Qt measures a cell's whole text on every paint).
VALUE_MAX_CHARS = 1_000
#: A line of a text file or of a Raw tab longer than this is cut on screen
#: and says how long it is: a text box repaints a multi-megabyte line in
#: seconds (measured: lines of 10,000 characters repaint in under 0.1 s).
LINE_MAX_CHARS = 10_000
#: The head read to choose a table's delimiter and encoding.
SNIFF_BYTES = 64 * 1024
SNIFF_LINES = 50
#: Qt refuses to decode an image needing more memory than this (Qt 6's own
#: default, set explicitly so it does not change under us): 256 MB is about
#: 67 million pixels at 32 bits.
IMAGE_ALLOCATION_MB = 256
#: How often a viewer looks whether its background read has finished.
READ_POLL_MS = 30

# --------------------------------------------------------------------------- #
# File kinds - chosen by extension; the artifact type is consulted only to
# keep point clouds out of every viewer.
# --------------------------------------------------------------------------- #

FIGURE_SUFFIXES = (".png", ".jpg", ".jpeg")
TABLE_SUFFIXES = (".csv", ".tsv")
RECORD_SUFFIXES = (".json", ".jsonl")
TEXT_SUFFIXES = (".md", ".log")
POINTCLOUD_SUFFIXES = (".las", ".laz")


def file_kind(path: Path | str, artifact_type: str | None = None) -> str:
    """Which viewer shows *path*: ``pointcloud`` (never loaded), ``figure``,
    ``table``, ``table_or_text`` (a .txt: a table when its lines split
    consistently, else text), ``record`` (JSON / JSON lines), ``text`` or
    ``other`` (name and size only)."""
    suffix = Path(path).suffix.lower()
    if artifact_type == "pointcloud" or suffix in POINTCLOUD_SUFFIXES:
        return "pointcloud"
    if suffix in FIGURE_SUFFIXES:
        return "figure"
    if suffix in TABLE_SUFFIXES:
        return "table"
    if suffix == ".txt":
        return "table_or_text"
    if suffix in RECORD_SUFFIXES:
        return "record"
    if suffix in TEXT_SUFFIXES:
        return "text"
    return "other"


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #


def human_size(size: int, *, exact: bool = False) -> str:
    """'4.2 MB'; with *exact*, '4.2 MB (4,404,019 bytes)'."""
    value = float(size)
    for unit in ("bytes", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            break
        value /= 1024
    short = "{0:,} bytes".format(size) if unit == "bytes" else "{0:.1f} {1}".format(value, unit)
    if exact and unit != "bytes":
        return "{0} ({1:,} bytes)".format(short, size)
    return short


def one_line(exc: BaseException) -> str:
    """A reason the operator can read in one line - never a traceback."""
    if isinstance(exc, OSError) and exc.strerror:
        return exc.strerror
    text = str(exc).strip()
    first = text.splitlines()[0] if text else ""
    return first or type(exc).__name__


def text_encoding(head: bytes, *, complete: bool) -> str:
    """UTF-8 (a BOM dropped) when *head* decodes as UTF-8, else the locale's
    encoding - the one Python and the engines write with by default on
    Windows. *complete* says *head* is the whole file; otherwise a character
    cut at the end of the head does not count against UTF-8. A BOM decides
    by itself: the file is UTF-8 (review REG3-5)."""
    if head.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    try:
        head.decode("utf-8")
    except UnicodeDecodeError as exc:
        if complete or exc.start < len(head) - 3:
            return locale.getpreferredencoding(False)
    return "utf-8-sig"


def decode_head(head: bytes, *, complete: bool) -> tuple[str, str]:
    """``(text, encoding)`` for the first bytes of a file; undecodable bytes
    become U+FFFD instead of failing."""
    encoding = text_encoding(head, complete=complete)
    return head.decode(encoding, errors="replace"), encoding


def cell_text(text: str, limit: int = VALUE_MAX_CHARS) -> str:
    """A cell's text on screen: at most *limit* characters, then how long the
    whole value is. The value itself is never changed (sorting, Raw and Open
    externally see all of it)."""
    if len(text) <= limit:
        return text
    return "{0}... ({1:,} characters; the whole value is in the file)".format(
        text[:limit], len(text)
    )


#: what a text box starts a new line at: CR LF, CR, LF and U+2029
_LINE_BREAK = re.compile("(\r\n|\r|\n|\u2029)")


def cut_long_lines(text: str, limit: int = LINE_MAX_CHARS) -> tuple[str, int]:
    """``(text on screen, lines cut)``: every line longer than *limit* is cut
    there and marked with its length; every other line, and every line
    break, is left exactly. Lines are counted the way the text box draws
    them - CR-only files included (review REG3-7)."""
    if len(text) <= limit:
        return text, 0
    parts = _LINE_BREAK.split(text)  # lines at even places, breaks at odd ones
    cut = 0
    for index in range(0, len(parts), 2):
        line = parts[index]
        if len(line) > limit:
            parts[index] = "{0} ... [line cut on screen: {1:,} characters]".format(
                line[:limit], len(line)
            )
            cut += 1
    return ("".join(parts), cut) if cut else (text, 0)


def plain_tooltip(text: str) -> str:
    """A tooltip shown as written. Qt renders a tooltip as rich text when it
    looks like markup - a tag, or an entity such as '&lt;' - so text holding
    '<' or '&' is escaped into a paragraph that keeps its line breaks."""
    if "<" not in text and "&" not in text:
        return text
    lines = text.replace("\r\n", "\n").replace("\r", "\n")  # one break each (review REG3-10)
    return "<p style='white-space:pre-wrap'>{0}</p>".format(
        html.escape(lines).replace("\n", "<br>")
    )


@dataclass(frozen=True)
class ReadFailed:
    """A read that did not work, with the one-line reason to show."""

    reason: str


# --------------------------------------------------------------------------- #
# Background read
# --------------------------------------------------------------------------- #


class _Pending:
    __slots__ = ("cancelled", "done", "result")

    def __init__(self) -> None:
        self.cancelled = False
        self.done = False
        self.result: Any = None


def _run(func: Callable[[Callable[[], bool]], Any], pending: _Pending) -> None:
    try:
        pending.result = func(lambda: pending.cancelled)
    except BaseException as exc:  # noqa: BLE001 - a read never raises to the user
        pending.result = ReadFailed(one_line(exc))
    finally:
        pending.done = True  # whatever happened, the reader moves on


class BackgroundRead(QObject):
    """Reads a file on a worker thread so a long file never blocks the window.

    ``start(func)`` runs ``func(cancelled)`` on a daemon thread; *cancelled*
    is a callable a long loop checks. The result reaches the GUI thread
    through ``finished`` - polled with a timer, so no Qt object is touched
    from the worker and a viewer closed mid-read leaves nothing dangling. An
    exception becomes a :class:`ReadFailed` result.

    At most one worker thread runs per reader (review VIEWERS-5: switching
    files quickly must not pile up decodes). A ``start`` while a read runs
    asks that read to stop, drops its result and runs the newest request when
    it has ended; requests in between are never run. ``cancel`` drops both.
    Daemon threads never delay closing the studio.
    """

    finished = Signal(object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._running: _Pending | None = None
        self._next: Callable[[Callable[[], bool]], Any] | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(READ_POLL_MS)
        self._timer.timeout.connect(self._poll)

    @property
    def busy(self) -> bool:
        """A read whose result will still arrive (running or waiting)."""
        running = self._running is not None and not self._running.cancelled
        return running or self._next is not None

    @property
    def threads(self) -> int:
        """Worker threads this reader has running now: 0 or 1."""
        return 0 if self._running is None else 1

    def start(self, func: Callable[[Callable[[], bool]], Any]) -> None:
        self._next = func
        if self._running is not None:
            self._running.cancelled = True  # its result is dropped
        else:
            self._launch()
        self._timer.start()

    def cancel(self) -> None:
        self._next = None
        if self._running is not None:
            self._running.cancelled = True  # polled until it ends
        else:
            self._timer.stop()

    def _launch(self) -> None:
        func, self._next = self._next, None
        pending = _Pending()
        self._running = pending
        threading.Thread(
            target=_run, args=(func, pending), name="lithocloud-viewer-read", daemon=True
        ).start()

    def _poll(self) -> None:
        pending = self._running
        if pending is not None and not pending.done:
            return
        self._running = None
        if pending is not None and not pending.cancelled:
            self.finished.emit(pending.result)
        # a slot of 'finished' may have started a read already: never launch
        # a second thread beside it
        if self._running is None:
            if self._next is not None:
                self._launch()
            else:
                self._timer.stop()
