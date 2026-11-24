"""Result viewers - reusable widgets that show one file (amendment A9,
2026-11-24). The Results view uses them today; the prompt panel (A7) will.

========================  =================================================
``FigureViewer``          .png / .jpg - fit (default), 100 %, wheel zoom,
                          drag to pan, Open externally
``TableViewer``           .csv / .tsv / .txt tables - read-only, sortable,
                          delimiter from the file, "empty table", row cap
``RecordViewer``          .json / .jsonl - collapsible tree + Raw tab
``TextViewer``            .txt that is not a table, .md, .log
``FileInfoView``          point clouds (never loaded) and anything else:
                          name, size, Open in CloudCompare / Show in Explorer
``FileViewer``            picks one of the above by extension
========================  =================================================

Each viewer reads on a worker thread (``BackgroundRead``, one thread per
viewer), shows a one-line reason instead of raising, and never interprets a
value. The limits live in ``_common``.
"""

from ._common import (
    IMAGE_ALLOCATION_MB,
    SNIFF_BYTES,
    TABLE_MAX_CHARS,
    TABLE_MAX_ROWS,
    TABLE_SIZED_ROWS,
    TEXT_HEAD_BYTES,
    TEXT_MAX_BYTES,
    TREE_MAX_CHILDREN,
    VALUE_MAX_CHARS,
    BackgroundRead,
    ReadFailed,
    file_kind,
    human_size,
)
from .figure import FigureViewer
from .file_viewer import FileViewer
from .info import FileInfoView
from .record import RecordViewer, TextViewer
from .table import TableViewer

__all__ = [
    "IMAGE_ALLOCATION_MB",
    "SNIFF_BYTES",
    "TABLE_MAX_CHARS",
    "TABLE_MAX_ROWS",
    "TABLE_SIZED_ROWS",
    "TEXT_HEAD_BYTES",
    "TEXT_MAX_BYTES",
    "TREE_MAX_CHILDREN",
    "VALUE_MAX_CHARS",
    "BackgroundRead",
    "FigureViewer",
    "FileInfoView",
    "FileViewer",
    "ReadFailed",
    "RecordViewer",
    "TableViewer",
    "TextViewer",
    "file_kind",
    "human_size",
]
