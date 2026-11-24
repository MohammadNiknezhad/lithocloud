"""What the result viewers share: the limits, the file kinds, the background
read, sizes and one-line reasons (amendment A9, 2026-11-24).

Every limit a viewer applies is defined here, so the report and the docs can
point at one place.
"""

from __future__ import annotations

import locale
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QObject, QTimer, Signal

__all__ = [
    "FIGURE_SUFFIXES",
    "IMAGE_ALLOCATION_MB",
    "POINTCLOUD_SUFFIXES",
    "READ_POLL_MS",
    "RECORD_SUFFIXES",
    "SNIFF_BYTES",
    "SNIFF_LINES",
    "TABLE_MAX_BYTES",
    "TABLE_MAX_ROWS",
    "TABLE_SUFFIXES",
    "TEXT_MAX_BYTES",
    "TEXT_SUFFIXES",
    "TREE_MAX_CHILDREN",
    "BackgroundRead",
    "ReadFailed",
    "decode_head",
    "file_kind",
    "human_size",
    "one_line",
    "text_encoding",
]

# --------------------------------------------------------------------------- #
# Limits
# --------------------------------------------------------------------------- #

#: A table shows at most this many data rows (the header row not counted);
#: the rest of the file is only counted, for "showing 5,000 of N rows".
TABLE_MAX_ROWS = 5_000
#: ... and stops filling the grid earlier when the rows shown reach this many
#: characters (a file of a few very wide rows must not fill the memory).
TABLE_MAX_BYTES = 16 * 1024 * 1024
#: A JSON file is parsed into a tree, and a text file shown, only up to this
#: size; above it the first TEXT_MAX_BYTES are shown as text.
TEXT_MAX_BYTES = 5 * 1024 * 1024
#: A tree node lists at most this many children; the rest are under Raw.
TREE_MAX_CHILDREN = 1_000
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
    cut at the end of the head does not count against UTF-8."""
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
    pending.done = True


class BackgroundRead(QObject):
    """Reads a file on a worker thread so a long file never blocks the window.

    ``start(func)`` runs ``func(cancelled)`` on a daemon thread; *cancelled*
    is a callable a long loop checks. The result reaches the GUI thread
    through ``finished`` - polled with a timer, so no Qt object is touched
    from the worker and a viewer closed mid-read leaves nothing dangling. An
    exception becomes a :class:`ReadFailed` result. A newer ``start`` (or
    ``cancel``) asks the older read to stop and drops its result. Daemon
    threads never delay closing the studio.
    """

    finished = Signal(object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._pending: _Pending | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(READ_POLL_MS)
        self._timer.timeout.connect(self._poll)

    @property
    def busy(self) -> bool:
        return self._pending is not None

    def start(self, func: Callable[[Callable[[], bool]], Any]) -> None:
        self.cancel()
        pending = _Pending()
        self._pending = pending
        threading.Thread(
            target=_run, args=(func, pending), name="lithocloud-viewer-read", daemon=True
        ).start()
        self._timer.start()

    def cancel(self) -> None:
        if self._pending is not None:
            self._pending.cancelled = True
        self._pending = None
        self._timer.stop()

    def _poll(self) -> None:
        pending = self._pending
        if pending is None or not pending.done:
            return
        self._pending = None
        self._timer.stop()
        self.finished.emit(pending.result)
