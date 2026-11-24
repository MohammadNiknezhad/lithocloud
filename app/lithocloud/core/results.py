"""Results as the shell lists and shows them (amendment A9, 2026-11-24).

Pure helpers, no Qt: which output slot of which engine manifest an artifact
came from, the name it is shown under, and how a project's artifacts group
into runs with their key results first.

The texts come from the engine's manifest **as it is now**. An artifact whose
engine, action or output the manifest no longer declares is still listed and
opened - under its output key, without a caption, never as an error. Nothing
here reads a result file or interprets a value.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .artifacts import Artifact, artifact_id_for
from .manifest import Engine, IOSpec

__all__ = [
    "ResultEntry",
    "RunGroup",
    "group_by_run",
    "output_key",
    "output_spec",
    "result_entry",
    "run_name",
]


def run_name(artifact: Artifact) -> str:
    """The run folder that produced *artifact*."""
    if artifact.run_dir is not None:
        return artifact.run_dir.name
    return artifact.artifact_id.rsplit("__", 1)[0]


def output_key(artifact: Artifact) -> str:
    """The output key the artifact was registered under: its id is
    ``<run folder>__<key>`` (artifacts.artifact_id_for)."""
    prefix = run_name(artifact) + "__"
    if artifact.artifact_id.startswith(prefix):
        return artifact.artifact_id[len(prefix):]
    return artifact.artifact_id.rsplit("__", 1)[-1]


def _slot_and_order(
    artifact: Artifact, engines: Iterable[Engine]
) -> tuple[IOSpec | None, tuple[int, int]]:
    """The manifest slot for *artifact* and its place in the action's
    outputs (``(position, index)``; an indexed slot's number as index)."""
    engine = next((e for e in engines if e.id == artifact.engine), None)
    if engine is None:
        return None, (0, 0)
    try:
        action = engine.action(artifact.action)
    except KeyError:
        return None, (0, 0)
    key = output_key(artifact)
    for position, slot in enumerate(action.outputs):
        if slot.matches(key):
            index = int(key[len(slot.key):]) if slot.indexed else 0
            return slot, (position, index)
    # a key that the id sanitised ('a.b' registers as 'a-b')
    name = run_name(artifact)
    for position, slot in enumerate(action.outputs):
        if not slot.indexed and artifact_id_for(name, slot.key) == artifact.artifact_id:
            return slot, (position, 0)
    return None, (0, 0)


def output_spec(artifact: Artifact, engines: Iterable[Engine]) -> IOSpec | None:
    """The output slot of the engine's current manifest that *artifact* was
    registered from, or None when the manifest no longer declares it."""
    return _slot_and_order(artifact, list(engines))[0]


@dataclass(frozen=True)
class ResultEntry:
    """One artifact as a result: its key and its manifest slot (or None)."""

    artifact: Artifact
    key: str
    spec: IOSpec | None = None
    #: place in the action's outputs - the manifest order of a run's list
    order: tuple[int, int] = (0, 0)

    @property
    def title(self) -> str:
        """The label when the manifest gives one, else the output key. An
        indexed output's label is followed by its number ('Transform 3'), so
        its results stay apart (review RESULTSVIEW-1)."""
        if self.spec is not None and self.spec.label:
            if self.spec.indexed:
                return "{0} {1}".format(self.spec.label, self.order[1])
            return self.spec.label
        return self.key

    @property
    def caption(self) -> str | None:
        return self.spec.caption if self.spec is not None else None

    @property
    def first(self) -> bool:
        return bool(self.spec is not None and self.spec.first)


def result_entry(artifact: Artifact, engines: Iterable[Engine]) -> ResultEntry:
    spec, order = _slot_and_order(artifact, list(engines))
    return ResultEntry(artifact=artifact, key=output_key(artifact), spec=spec, order=order)


@dataclass(frozen=True)
class RunGroup:
    """One run's results: those marked ``first`` (key results), then the rest,
    each in manifest order."""

    run_name: str
    run_dir: Path | None
    key_results: tuple[ResultEntry, ...]
    other_results: tuple[ResultEntry, ...]

    @property
    def entries(self) -> tuple[ResultEntry, ...]:
        return self.key_results + self.other_results

    @property
    def newest(self) -> str:
        return max((e.artifact.created for e in self.entries), default="")

    @property
    def engine(self) -> str:
        return self.entries[0].artifact.engine if self.entries else ""

    @property
    def engine_version(self) -> str:
        return self.entries[0].artifact.engine_version if self.entries else ""

    @property
    def action(self) -> str:
        return self.entries[0].artifact.action if self.entries else ""


def _entry_sort_key(entry: ResultEntry) -> tuple:
    # declared outputs in manifest order, then outputs the manifest no longer
    # declares, by key
    if entry.spec is None:
        return (1, 0, 0, entry.key)
    return (0, entry.order[0], entry.order[1], entry.key)


def group_by_run(artifacts: Iterable[Artifact], engines: Iterable[Engine]) -> list[RunGroup]:
    """The project's artifacts as runs, newest run first (by the latest
    ``created`` of its artifacts, then by folder name)."""
    engine_list = list(engines)
    by_run: dict[str, list[ResultEntry]] = {}
    run_dirs: dict[str, Path | None] = {}
    for artifact in artifacts:
        name = run_name(artifact)
        by_run.setdefault(name, []).append(result_entry(artifact, engine_list))
        run_dirs.setdefault(name, artifact.run_dir)

    groups = []
    for name, entries in by_run.items():
        entries.sort(key=_entry_sort_key)
        groups.append(
            RunGroup(
                run_name=name,
                run_dir=run_dirs[name],
                key_results=tuple(e for e in entries if e.first),
                other_results=tuple(e for e in entries if not e.first),
            )
        )
    groups.sort(key=lambda g: (g.newest, g.run_name), reverse=True)
    return groups
