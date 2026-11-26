"""Per-user settings - QSettings, never a file in the repo.

On Windows this lands in the registry under
``HKCU\\Software\\MohammadNiknezhad\\LithoCloud``.
Stored here: the recent-projects list, the last browsed folder per project
(amendment A1), the CloudCompare.exe path, and whether interactive engines
run in a console window (amendment A6's safety switch).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from PySide6.QtCore import QSettings

_ORG = "MohammadNiknezhad"
_APP = "LithoCloud"
#: The store used before the 2026-08-27 rename. Read once, to migrate.
_LEGACY_APP = "rockslope-studio"

_RECENT_KEY = "projects/recent"
_CLOUDCOMPARE_KEY = "tools/cloudcompare_path"
_BROWSE_DIR_KEY = "projects/browse_dir"
_INTERACTIVE_IN_CONSOLE_KEY = "jobs/interactive_in_console"

MAX_RECENT = 8


def _store() -> QSettings:
    return QSettings(_ORG, _APP)


def _legacy_store() -> QSettings:
    return QSettings(_ORG, _LEGACY_APP)


# --------------------------------------------------------------------------- #
# Migration from the pre-rename store (2026-08-27)
# --------------------------------------------------------------------------- #

#: Keys carried across. Everything here is a convenience, never data - a failed
#: migration costs a recent-projects list, never a project.
_MIGRATED_PREFIXES = (_RECENT_KEY, _BROWSE_DIR_KEY, _CLOUDCOMPARE_KEY)


def migrate_legacy_settings() -> list[str]:
    """Copy the old rockslope-studio settings across, once.

    Runs only when the new store is empty and the old one exists, so it can
    never overwrite settings made under the new name. Returns the keys copied
    (empty when there was nothing to do).
    """
    store = _store()
    if store.allKeys():
        return []  # already used under the new name - never clobber it

    legacy = _legacy_store()
    keys = [
        key
        for key in legacy.allKeys()
        if any(key.startswith(prefix) for prefix in _MIGRATED_PREFIXES)
    ]
    if not keys:
        return []

    for key in keys:
        store.setValue(key, legacy.value(key))
    store.sync()
    return keys


# --------------------------------------------------------------------------- #
# Recent projects
# --------------------------------------------------------------------------- #


def recent_projects() -> list[Path]:
    """Most recent first. Entries whose project.json vanished are dropped."""
    raw = _store().value(_RECENT_KEY, [])
    if isinstance(raw, str):  # QSettings collapses a 1-item list to a string
        raw = [raw]
    paths = []
    for item in raw or []:
        path = Path(str(item))
        if path.is_file():
            paths.append(path)
    return paths


def remember_project(project_file: Path) -> None:
    project_file = Path(project_file).resolve()
    entries = [str(project_file)]
    for existing in recent_projects():
        if existing != project_file and len(entries) < MAX_RECENT:
            entries.append(str(existing))
    _store().setValue(_RECENT_KEY, entries)


# --------------------------------------------------------------------------- #
# Last browsed folder, per project (amendment A1)
# --------------------------------------------------------------------------- #


def _project_key(workspace: str | Path) -> str:
    """A QSettings-safe key for one project's workspace path.

    '/' would create nested groups and a bare Windows path contains both
    separators and a colon, so the path is hashed. Collisions are irrelevant
    here - the worst case is that a file dialog opens in the wrong folder.
    """
    resolved = str(Path(workspace).resolve()).lower()
    return hashlib.sha1(resolved.encode("utf-8")).hexdigest()[:16]


def last_browse_dir(workspace: str | Path) -> Path | None:
    """The folder this project's last file dialog was used in, if it still exists."""
    raw = _store().value("{0}/{1}".format(_BROWSE_DIR_KEY, _project_key(workspace)), "")
    if raw and Path(str(raw)).is_dir():
        return Path(str(raw))
    return None


def set_last_browse_dir(workspace: str | Path, folder: str | Path) -> None:
    _store().setValue(
        "{0}/{1}".format(_BROWSE_DIR_KEY, _project_key(workspace)), str(folder)
    )


# --------------------------------------------------------------------------- #
# Collapsed form sections, per engine+action (amendment A2)
# --------------------------------------------------------------------------- #

_FORM_SECTIONS_KEY = "forms/collapsed"


def _section_key(state_key: str, group: str) -> str:
    # group titles carry spaces and may carry '/', which QSettings would nest
    raw = "{0}|{1}".format(state_key, group)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def section_collapsed(state_key: str | None, group: str) -> bool | None:
    """Remembered collapsed state of one titled section; None = never toggled."""
    if not state_key:
        return None
    raw = _store().value("{0}/{1}".format(_FORM_SECTIONS_KEY, _section_key(state_key, group)))
    if raw is None:
        return None
    return str(raw).lower() in ("true", "1")


def set_section_collapsed(state_key: str | None, group: str, collapsed: bool) -> None:
    if not state_key:
        return  # an anonymous form (tests, previews) remembers nothing
    _store().setValue(
        "{0}/{1}".format(_FORM_SECTIONS_KEY, _section_key(state_key, group)), bool(collapsed)
    )


# --------------------------------------------------------------------------- #
# CloudCompare
# --------------------------------------------------------------------------- #


def cloudcompare_path() -> Path | None:
    raw = _store().value(_CLOUDCOMPARE_KEY, "")
    if raw and Path(str(raw)).is_file():
        return Path(str(raw))
    return None


def set_cloudcompare_path(path: str | Path | None) -> None:
    if path:
        _store().setValue(_CLOUDCOMPARE_KEY, str(path))
    else:
        _store().remove(_CLOUDCOMPARE_KEY)


# --------------------------------------------------------------------------- #
# Driven mode's safety switch (amendment A6, 2026-11-26)
# --------------------------------------------------------------------------- #


def run_interactive_in_console() -> bool:
    """True: an action that declares ``prompts`` runs in its own console
    window, exactly as before driven mode. False (the default): it runs
    driven - its questions answered in the studio."""
    raw = _store().value(_INTERACTIVE_IN_CONSOLE_KEY)
    if raw is None:
        return False
    return str(raw).lower() in ("true", "1")


def set_run_interactive_in_console(on: bool) -> None:
    _store().setValue(_INTERACTIVE_IN_CONSOLE_KEY, bool(on))
