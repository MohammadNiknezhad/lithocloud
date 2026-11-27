"""Live results (amendment A14, 2026-11-27): the results a running engine has
written so far, from a small file it keeps in its run folder.

Pure Python, no Qt: the manifest's ``live_outputs:`` block, the reader the
window polls while a job runs, and the scan that finds a run that did not
finish (failed, cancelled, interrupted) but left results behind::

    live_outputs:
      file: outputs.live.json   # a path inside the run folder: relative, no '..', no glob
      poll_ms: 3000             # whole number 1000..10000, default 3000

The file has the shape of ``outputs.json``: one object ``{output_key:
[files]}`` (a single path is a one-file list), paths relative to the run
folder. Reading is tolerant, as A8's: a missing, partial, unreadable, too
large (over 1 MB) file, or one that is not an object, keeps the last good
reading, and nothing ever raises. A key counts only when the action declares
that output (an indexed one by its ``<key><n>`` form); a path counts only
when it is a text, relative, inside the run folder once resolved and a
regular file. While a job runs a file is shown once its size and
modification time were the same in two readings in a row (a half-written
figure is never opened); a result is listed when one of its files is.

A live result is a VIEW of files that exist, never an artifact: nothing here
writes anything, registers anything or touches ``outputs.json``,
``_DONE.json`` or provenance (core/artifacts.py, core/runs.py). The texts the
window shows live in ``ui/live_results.py``.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import TYPE_CHECKING, Any, Iterable, Mapping, Sequence

from .runs import DONE_NAME, list_runs

if TYPE_CHECKING:  # core/manifest.py imports this module for the block's rules
    from .artifacts import Artifact
    from .manifest import Engine, IOSpec

__all__ = [
    "LIVE_POLL_MS_DEFAULT",
    "LIVE_POLL_MS_MAX",
    "LIVE_POLL_MS_MIN",
    "MAX_LIVE_BYTES",
    "LiveFile",
    "LiveOutputsError",
    "LiveOutputsReader",
    "LiveOutputsSpec",
    "LiveResult",
    "LiveRun",
    "incomplete_runs",
    "run_status_word",
]

LIVE_POLL_MS_MIN, LIVE_POLL_MS_MAX, LIVE_POLL_MS_DEFAULT = 1_000, 10_000, 3_000
#: a live file larger than this is never read (the last good reading stays)
MAX_LIVE_BYTES = 1_000_000
_KEYS = ("file", "poll_ms")
_PATTERN_CHARS = frozenset("*?[]")
#: the registration file: never a live file (it decides what a finished run registers)
_OUTPUTS_JSON = "outputs.json"


class LiveOutputsError(ValueError):
    """A ``live_outputs:`` block is invalid (the manifest names the action)."""


def _is_whole(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


@dataclass(frozen=True)
class LiveOutputsSpec:
    """A validated ``live_outputs:`` block."""

    file: str
    poll_ms: int = LIVE_POLL_MS_DEFAULT

    @classmethod
    def from_dict(cls, data: Any) -> "LiveOutputsSpec":
        if not isinstance(data, Mapping):
            raise LiveOutputsError("must be a mapping of file and poll_ms")
        unknown = sorted(str(key) for key in data if key not in _KEYS)
        if unknown:
            raise LiveOutputsError(
                "unknown key(s) {0} (allowed: {1})".format(", ".join(unknown), ", ".join(_KEYS))
            )
        if "file" not in data:
            raise LiveOutputsError("missing 'file'")
        text = data["file"]
        if not isinstance(text, str) or not text.strip():
            raise LiveOutputsError("'file' must be a path inside the run folder, e.g. \"outputs.live.json\"")
        text = text.strip()
        windows, posix = PureWindowsPath(text), PurePosixPath(text)
        rooted = windows.is_absolute() or bool(windows.drive) or text[:1] in ("/", "\\")
        if rooted or ".." in windows.parts or ".." in posix.parts:
            raise LiveOutputsError(
                "'file' {0!r} must be relative to the run folder, inside it (no absolute path, "
                "no '..')".format(text)
            )
        if _PATTERN_CHARS & set(text):
            raise LiveOutputsError("'file' {0!r} must name one file, not a pattern".format(text))
        pieces = text.replace("\\", "/").split("/")
        parts = [part for part in pieces if part not in ("", ".")]
        if not parts or pieces[-1] in ("", "."):                # 'sub/', '.', 'sub/.'
            raise LiveOutputsError("'file' {0!r} must end in a file name - it names a folder".format(text))
        # Windows drops a name's trailing dots and spaces: 'outputs.json.' opens outputs.json
        if [part.rstrip(". ").lower() for part in parts] == [_OUTPUTS_JSON]:
            raise LiveOutputsError(
                "'file' may not be {0} - that file is what a finished run registers; name the live "
                "file otherwise, e.g. \"outputs.live.json\"".format(_OUTPUTS_JSON)
            )
        poll_ms = data.get("poll_ms", LIVE_POLL_MS_DEFAULT)
        if not _is_whole(poll_ms) or not LIVE_POLL_MS_MIN <= poll_ms <= LIVE_POLL_MS_MAX:
            raise LiveOutputsError(
                "'poll_ms' must be a whole number from {0} to {1}, got {2!r}".format(
                    LIVE_POLL_MS_MIN, LIVE_POLL_MS_MAX, poll_ms
                )
            )
        return cls(file=text, poll_ms=poll_ms)

    def to_dict(self) -> dict[str, Any]:
        return {"file": self.file, "poll_ms": self.poll_ms}


# --------------------------------------------------------------------------- #
# What a reading holds
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class LiveFile:
    """One file of a live result: its name as the live file writes it, its
    path, whether it is stable now (unchanged since the previous reading) and
    the (size, modification time in ns) of its last stable reading - what a
    view compares to know it must show the file again."""

    name: str
    path: Path
    stable: bool
    version: tuple[int, int] | None


@dataclass(frozen=True)
class LiveResult:
    """One output of a running (or unfinished) run: its key, its manifest
    slot's type, its listed files in the live file's order, and when a change
    to it was last seen (``time.time()``; 0.0 for a run found by a scan)."""

    key: str
    type: str
    files: tuple[LiveFile, ...]
    changed: float = 0.0

    def same_content(self, other: "LiveResult | None") -> bool:
        """Equal apart from when it changed (what a redraw needs to know)."""
        return other is not None and (self.key, self.type, self.files) == (other.key, other.type, other.files)


@dataclass(frozen=True)
class LiveRun:
    """A run listed from its live file: the running job's
    (``status == "running"``) or one that did not finish
    (``"incomplete"``, with ``ending`` "failed", "cancelled" or
    "interrupted")."""

    run_dir: Path
    engine: str
    engine_version: str
    action: str
    started: str
    status: str
    ending: str | None = None
    results: tuple[LiveResult, ...] = ()
    params: Mapping[str, Any] = field(default_factory=dict)

    @property
    def run_name(self) -> str:
        return self.run_dir.name

    def result(self, key: str) -> LiveResult | None:
        return next((item for item in self.results if item.key == key), None)

    def artifact(self, result: LiveResult) -> Artifact:
        """*result* as an in-memory :class:`Artifact` - never written, never
        registered - so the list, the Results tab and the context menu treat
        it as any result: the id is the one registration would give it
        (``<run folder>__<key>``), the files its listed files."""
        from .artifacts import Artifact, artifact_id_for   # not at import: manifest -> here

        return Artifact(
            artifact_id=artifact_id_for(self.run_dir, result.key),
            type=result.type,
            files=tuple(item.name for item in result.files),
            engine=self.engine,
            engine_version=self.engine_version,
            action=self.action,
            params=dict(self.params),
            inputs=(),
            created=self.started,
            run_dir=self.run_dir,
        )

    def artifacts(self) -> list[Artifact]:
        return [self.artifact(item) for item in self.results]


# --------------------------------------------------------------------------- #
# Reading
# --------------------------------------------------------------------------- #


def _read_mapping(path: Path) -> dict | None:
    """The live file as an object, or None (missing, too large, partial,
    unreadable, not an object). Read whole and closed at once; never raises."""
    try:
        if path.stat().st_size > MAX_LIVE_BYTES:
            return None
        with open(path, "rb") as handle:
            raw = handle.read(MAX_LIVE_BYTES + 1)
        if len(raw) > MAX_LIVE_BYTES:
            return None
        data = json.loads(raw.decode("utf-8-sig"))
    except Exception:  # noqa: BLE001 - missing, locked, partial, too deep: keep the last
        return None
    return data if isinstance(data, dict) else None


def _names(value: Any) -> list:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return list(value)
    return []


def _inside(run_dir: Path, name: Any) -> Path | None:
    """The file *name* stands for, when it counts: a text, relative, inside
    the run folder once resolved, a regular file. Never raises."""
    if not isinstance(name, str) or not name.strip():
        return None
    try:
        windows = PureWindowsPath(name)
        if windows.is_absolute() or windows.drive or name[:1] in ("/", "\\"):
            return None
        root = run_dir.resolve()
        path = (root / name).resolve()
        path.relative_to(root)
        return path if path.is_file() else None
    except Exception:  # noqa: BLE001 - outside the folder, a bad name, a vanished file
        return None


def _stat(path: Path) -> tuple[int, int] | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return stat.st_size, stat.st_mtime_ns


class LiveOutputsReader:
    """Polled while a job runs: each :meth:`poll` reads the live file whole
    (keeping the last good reading), then looks at every file it lists that
    counts. :attr:`results` holds the listed results; :meth:`take_ignored`
    the keys the action does not declare, each once per reader (= per run)."""

    def __init__(self, run_dir: Path, spec: LiveOutputsSpec, outputs: Sequence[IOSpec]) -> None:
        self.run_dir = Path(run_dir)
        self.spec = spec
        self.outputs = tuple(outputs)
        self.results: tuple[LiveResult, ...] = ()
        self._mapping: dict = {}
        self._seen: dict[Path, tuple[int, int]] = {}      # the previous reading of each file
        self._versions: dict[Path, tuple[int, int]] = {}  # the last stable reading of each listed file
        self._ignored: list[str] = []
        self._ignored_told = 0

    @property
    def live_path(self) -> Path:
        return self.run_dir / self.spec.file

    def slot(self, key: str) -> IOSpec | None:
        return next((slot for slot in self.outputs if slot.matches(key)), None)

    def poll(self, *, final: bool = False) -> bool:
        """Read once; True when the listed results changed. *final* - the job
        has ended, nothing writes any more - takes every existing file as it
        is (no stability check). Never raises."""
        try:
            return self._poll(final)
        except Exception:  # noqa: BLE001 - a view of files never breaks the window
            return False

    def take_ignored(self) -> list[str]:
        """The undeclared keys met since the last call, each once per run."""
        new = self._ignored[self._ignored_told:]
        self._ignored_told = len(self._ignored)
        return new

    def _poll(self, final: bool) -> bool:
        mapping = _read_mapping(self.live_path)
        if mapping is not None:
            self._mapping = mapping
        now = time.time()
        previous = {item.key: item for item in self.results}
        seen_now: dict[Path, tuple[int, int]] = {}
        results: list[LiveResult] = []
        for key, value in self._mapping.items():
            slot = self.slot(str(key))
            if slot is None:
                if key not in self._ignored:
                    self._ignored.append(str(key))
                continue
            files: list[LiveFile] = []
            listed_paths: set[Path] = set()
            for name in _names(value):
                path = _inside(self.run_dir, name)
                if path is None or path in listed_paths:
                    continue
                state = _stat(path)
                if state is None:
                    continue
                seen_now[path] = state
                stable = final or self._seen.get(path) == state
                if stable:
                    self._versions[path] = state
                if path not in self._versions:
                    continue                    # never stable yet: not shown
                listed_paths.add(path)
                files.append(LiveFile(name=name, path=path, stable=stable, version=self._versions[path]))
            if not files:
                continue
            result = LiveResult(key=str(key), type=slot.type, files=tuple(files))
            old = previous.get(result.key)
            versions_same = old is not None and [(f.name, f.version) for f in old.files] == [
                (f.name, f.version) for f in result.files
            ]
            changed_at = old.changed if versions_same else now
            results.append(LiveResult(key=result.key, type=result.type, files=result.files, changed=changed_at))
        self._seen = seen_now
        new = tuple(results)
        changed = len(new) != len(self.results) or not all(
            a.same_content(b) for a, b in zip(new, self.results)
        )
        self.results = new
        return changed


# --------------------------------------------------------------------------- #
# Runs that did not finish
# --------------------------------------------------------------------------- #


def run_status_word(*, cancelled: bool, exit_code: Any) -> str:
    """The word of an unfinished run, from its run record (A14 1.6):
    cancelled -> "cancelled"; no exit code -> "interrupted" (not the running
    job: the caller leaves that one out); any other exit code -> "failed"."""
    if cancelled:
        return "cancelled"
    if exit_code is None:
        return "interrupted"
    return "failed"


def incomplete_runs(
    workspace: Path | str,
    engines: Iterable[Engine],
    *,
    running: Path | str | None = None,
) -> list[LiveRun]:
    """Every run folder without ``_DONE.json`` whose engine's manifest *as it
    is now* still declares ``live_outputs`` for the recorded action and whose
    live file lists at least one file that exists - a failed, cancelled or
    interrupted run that left results. No stability check (nothing writes any
    more). *running* (the running job's folder) is left out: the window lists
    it live. Reads only; never raises; a run that left no live file is not
    listed, as before A14."""
    engine_list = list(engines)
    skip = os.path.normcase(str(Path(running).resolve())) if running is not None else None
    found: list[LiveRun] = []
    try:
        records = list_runs(workspace)
    except Exception:  # noqa: BLE001 - the list must always open
        return found
    for record in records:
        try:
            if record.done or (record.path / DONE_NAME).is_file() or record.problem:
                continue
            if skip is not None and os.path.normcase(str(record.path.resolve())) == skip:
                continue
            engine = next((item for item in engine_list if item.id == record.engine), None)
            if engine is None:
                continue
            try:
                action = engine.action(record.action)
            except KeyError:
                continue
            spec = getattr(action, "live_outputs", None)
            if spec is None:
                continue
            reader = LiveOutputsReader(record.path, spec, action.outputs)
            reader.poll(final=True)
            if not reader.results:
                continue
            found.append(
                LiveRun(
                    run_dir=record.path,
                    engine=record.engine,
                    engine_version=record.engine_version,
                    action=record.action,
                    started=record.started,
                    status="incomplete",
                    ending=run_status_word(cancelled=record.cancelled, exit_code=record.exit_code),
                    results=reader.results,
                    params=dict(record.params) if isinstance(record.params, Mapping) else {},
                )
            )
        except Exception:  # noqa: BLE001 - one odd folder never hides the others
            continue
    return found
