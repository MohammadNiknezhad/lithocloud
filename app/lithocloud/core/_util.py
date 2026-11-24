"""Small shared helpers for the core library. Private — no public API."""

from __future__ import annotations

import datetime as _dt
import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any

__all__ = [
    "REPLACE_RETRY_WAITS",
    "atomic_write_json",
    "read_json",
    "safe_token",
    "utc_now_iso",
]

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")

#: On Windows ``os.replace`` can fail with PermissionError for a moment while
#: another process holds the target (an antivirus scan, the search indexer,
#: a reader; seen once in the V4 suite). It is tried again after each of these
#: pauses - 5 retries, 1.55 s at most - and then the first error is raised.
#: Any other error is raised at once.
REPLACE_RETRY_WAITS: tuple[float, ...] = (0.05, 0.1, 0.2, 0.4, 0.8)


def _replace_with_retry(source: str, target: Path, waits: tuple[float, ...]) -> None:
    first: PermissionError | None = None
    for wait in (*waits, None):
        try:
            os.replace(source, target)
            return
        except PermissionError as exc:
            if first is None:
                first = exc
            if wait is None:
                raise first
            time.sleep(wait)


def utc_now_iso() -> str:
    """Current UTC time as ``2026-08-26T14:32:07Z`` — sortable, unambiguous."""
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def safe_token(text: str, *, fallback: str = "unknown") -> str:
    """Reduce *text* to characters that are safe in a Windows folder name."""
    token = _UNSAFE.sub("-", str(text)).strip("-._")
    return token or fallback


def read_json(path: Path) -> Any:
    """Read UTF-8 JSON. Raises ``FileNotFoundError`` / ``ValueError``."""
    with open(path, "r", encoding="utf-8") as handle:
        try:
            return json.load(handle)
        except json.JSONDecodeError as exc:  # noqa: PERF203 - context matters
            raise ValueError(f"{path}: invalid JSON — {exc}") from exc


def atomic_write_json(path: Path, payload: Any, *, retry: bool = True) -> Path:
    """Write JSON via a temp file + replace, so a crash never truncates *path*.

    Run manifests are written repeatedly while a job is alive; a half-written
    ``manifest.json`` would make the run unreadable forever. A momentary
    PermissionError from the replace is retried (``REPLACE_RETRY_WAITS``)
    unless *retry* is false - a caller that merged *payload* with what it read
    from *path* just before must not write it over a newer file a little later
    (form_state). The temporary file is removed whatever happens.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=path.name + ".", suffix=".tmp"
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(payload, stream, indent=2, ensure_ascii=False, sort_keys=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        _replace_with_retry(tmp_name, path, REPLACE_RETRY_WAITS if retry else ())
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return path
