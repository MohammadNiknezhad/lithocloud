"""The evidence of a prompt panel (amendment A7, 2026-11-26).

Pure Python, no Qt: what the panel shows beside a question, from two
sources the prompts entry declares.

* ``evidence`` globs, relative to the run folder (the A8 rules): one tab per
  matching file, in the entry's order (figures, then tables, then records;
  each glob's matches sorted by their path in the run folder), a file shown
  once however many globs match it, at most :data:`MAX_GLOB_TABS` tabs.
  Nothing under ``<run_dir>/_evidence/`` is listed: a command's files show
  through its evidence.json only (never a previous round's).
* ``evidence_command``: the engine's own command writes
  ``<run_dir>/_evidence/<prompt_id>/evidence.json``::

      {"tabs": [{"label": "Model figures", "files": ["C:/.../criteria.png", "stereonet.png"]}],
       "notes": ["Counts from the manifest: 3 sets."]}

  Both keys optional; a path is absolute or relative to that folder (this is
  how the files of an earlier, reused run are shown); at most
  :data:`MAX_COMMAND_TABS` tabs of 1 to :data:`MAX_TAB_FILES` files. The file
  is read strictly (core.engine_check.read_contract_file: UTF-8, 4 MB, strict
  JSON); anything else is one line saying why.

The command writes only under its own folder: never ``adapter_error.txt``,
``adapter_cancelled.txt`` or ``outputs.json`` in the run folder, which
decide the run's result.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Union

from .engine_check import ContractError, read_contract_file
from .prompt_panel import EvidenceSpec

__all__ = [
    "EVIDENCE_DIRNAME",
    "EVIDENCE_FILE",
    "MAX_COMMAND_TABS",
    "MAX_GLOB_TABS",
    "MAX_TAB_FILES",
    "EvidenceAnswer",
    "EvidenceTab",
    "evidence_dir",
    "glob_tabs",
    "parse_evidence",
    "prepare_evidence_dir",
]

PathLike = Union[str, Path]

EVIDENCE_DIRNAME = "_evidence"
EVIDENCE_FILE = "evidence.json"
MAX_GLOB_TABS = 30
MAX_COMMAND_TABS = 30
MAX_TAB_FILES = 20


@dataclass(frozen=True)
class EvidenceTab:
    """One tab of evidence: a label and its files (absolute paths)."""

    label: str
    files: tuple[Path, ...]
    #: "command", or the glob's kind: "figures", "tables", "records"
    source: str


@dataclass(frozen=True)
class EvidenceAnswer:
    """What an evidence command wrote."""

    tabs: tuple[EvidenceTab, ...] = ()
    notes: tuple[str, ...] = ()


def evidence_dir(run_dir: PathLike, prompt_id: str) -> Path:
    """``<run_dir>/_evidence/<prompt_id>`` - the command's own folder."""
    return Path(run_dir) / EVIDENCE_DIRNAME / prompt_id


def prepare_evidence_dir(run_dir: PathLike, prompt_id: str) -> Path:
    """Make the command's folder and remove the evidence.json and
    adapter_error.txt an earlier round left (only those files), so a
    command that writes nothing is not taken for one that did, nor its
    failure explained by an old reason. Raises OSError."""
    folder = evidence_dir(run_dir, prompt_id)
    folder.mkdir(parents=True, exist_ok=True)
    for name in (EVIDENCE_FILE, "adapter_error.txt"):
        stale = folder / name
        if stale.exists():
            stale.unlink()
    return folder


def _key(path: Path) -> str:
    try:
        return str(path.resolve()).casefold()
    except (OSError, ValueError):     # e.g. a NUL in the path
        return str(path).casefold()


def tab_label(path: Path) -> str:
    """A glob tab's label: its parent folder's name and its file name."""
    return "{0}/{1}".format(path.parent.name, path.name) if path.parent.name else path.name


def glob_tabs(
    run_dir: PathLike,
    spec: EvidenceSpec | None,
    *,
    exclude: Iterable[Path] = (),
    limit: int = MAX_GLOB_TABS,
) -> tuple[list[EvidenceTab], int]:
    """The glob tabs of *spec* under *run_dir*: ``(tabs, not_shown)`` -
    *not_shown* counts the matching files past *limit*. A file in *exclude*
    (already shown by the command) or matched twice is shown once. Never
    raises: an unreadable folder matches nothing."""
    tabs: list[EvidenceTab] = []
    if spec is None:
        return tabs, 0
    root = Path(run_dir)
    seen = {_key(Path(item)) for item in exclude}
    commands = _key(root / EVIDENCE_DIRNAME) + "\\"
    dropped = 0
    for kind, pattern in spec.globs():
        try:
            matches = [path for path in root.glob(pattern) if path.is_file()]
        except (OSError, ValueError):
            continue
        matches.sort(key=lambda path: str(path.relative_to(root)).replace("\\", "/").casefold())
        for path in matches:
            key = _key(path)
            if key in seen or key.startswith(commands):
                continue                     # the commands' folders show through evidence.json
            seen.add(key)
            if len(tabs) >= limit:
                dropped += 1
                continue
            tabs.append(EvidenceTab(label=tab_label(path), files=(path,), source=kind))
    return tabs, dropped


def parse_evidence(path: PathLike) -> EvidenceAnswer:
    """Read ``evidence.json``; relative file paths are taken against its
    folder. Raises :class:`ContractError` with one line saying why."""
    path = Path(path)
    data = read_contract_file(path)
    name = path.name
    if not isinstance(data, dict):
        raise ContractError("{0} must hold a JSON object, not {1}".format(name, type(data).__name__))
    unknown = sorted(set(data) - {"tabs", "notes"})
    if unknown:
        raise ContractError("{0}: unknown key {1!r} (allowed: tabs, notes)".format(name, unknown[0]))
    raw_tabs = data.get("tabs", [])
    if not isinstance(raw_tabs, list):
        raise ContractError("{0}: 'tabs' must be a list".format(name))
    if len(raw_tabs) > MAX_COMMAND_TABS:
        raise ContractError("{0}: {1} tabs - at most {2}".format(name, len(raw_tabs), MAX_COMMAND_TABS))
    base = path.parent
    tabs: list[EvidenceTab] = []
    for index, raw in enumerate(raw_tabs):
        where = "{0}: tabs[{1}]".format(name, index)
        if not isinstance(raw, dict):
            raise ContractError("{0} must be an object".format(where))
        extra = sorted(set(raw) - {"label", "files"})
        if extra:
            raise ContractError("{0}: unknown key {1!r} (allowed: label, files)".format(where, extra[0]))
        label = raw.get("label")
        if not isinstance(label, str) or not label.strip():
            raise ContractError("{0}: 'label' must be a non-blank text".format(where))
        files = raw.get("files")
        if not isinstance(files, list) or not files:
            raise ContractError("{0} ({1!r}): 'files' must be a non-empty list".format(where, label))
        if len(files) > MAX_TAB_FILES:
            raise ContractError("{0} ({1!r}): {2} files - at most {3}".format(where, label, len(files), MAX_TAB_FILES))
        paths: list[Path] = []
        for item in files:
            if not isinstance(item, str) or not item.strip():
                raise ContractError("{0} ({1!r}): every file is a non-blank path, not {2!r}".format(where, label, item))
            if "\x00" in item:
                raise ContractError("{0} ({1!r}): a path holds a NUL character".format(where, label))
            candidate = Path(item)
            paths.append(candidate if candidate.is_absolute() else base / candidate)
        tabs.append(EvidenceTab(label=label, files=tuple(paths), source="command"))
    raw_notes = data.get("notes", [])
    if not isinstance(raw_notes, list) or not all(isinstance(note, str) for note in raw_notes):
        raise ContractError("{0}: 'notes' must be a list of texts".format(name))
    return EvidenceAnswer(tabs=tuple(tabs), notes=tuple(raw_notes))
