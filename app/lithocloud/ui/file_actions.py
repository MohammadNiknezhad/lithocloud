"""Hand a file to the operating system or to CloudCompare.

Shared by the artifact list's context menu and the result viewers
(amendment A9, 2026-11-24). Each function returns whether it could start the
action; none raises - the caller decides what to tell the operator.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from . import settings

__all__ = [
    "CLOUDCOMPARE_FAILED_TEXT",
    "MISSING_FILE_TEXT",
    "OPEN_FAILED_TEXT",
    "cloudcompare_available",
    "open_externally",
    "open_in_cloudcompare",
    "show_in_explorer",
]


#: What the list and the viewers say when a hand-off did nothing - one text
#: per failure, wherever it happens.
MISSING_FILE_TEXT = "The file is not on disk any more."
CLOUDCOMPARE_FAILED_TEXT = (
    "CloudCompare could not be started - check its path in File > Settings."
)
OPEN_FAILED_TEXT = (
    "The file could not be opened: it is not on disk any more, or Windows has "
    "no program for this kind of file."
)


def show_in_explorer(path: Path) -> bool:
    """Open the file's folder with the file selected."""
    if not path.exists():
        return False
    try:
        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", str(path)])
        else:  # pragma: no cover
            subprocess.Popen(["xdg-open", str(path.parent)])
    except OSError:
        return False
    return True


def cloudcompare_available() -> bool:
    """Whether a CloudCompare.exe path is set in File > Settings."""
    return settings.cloudcompare_path() is not None


def open_in_cloudcompare(path: Path) -> bool:
    """Start CloudCompare on *path* (the studio never loads a cloud itself)."""
    exe = settings.cloudcompare_path()
    if exe is None or not path.exists():
        return False
    try:
        subprocess.Popen([str(exe), str(path)], cwd=str(path.parent))
    except OSError:
        return False
    return True


def open_externally(path: Path) -> bool:
    """Open *path* with the program Windows associates with its extension."""
    if not path.exists():
        return False
    return bool(QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))))
