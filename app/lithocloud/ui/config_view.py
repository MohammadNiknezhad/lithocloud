"""The config view (amendment A11, 2026-11-25).

"Preview config" runs the action's pre-flight and shows, read-only, the
config file it names (``config_file``) - the exact config a run would get -
above that check's errors, warnings and notes. The text is shown as written:
monospace, not re-formatted, decoded as UTF-8 (a byte-order mark is not
shown) or else in the locale's encoding with replacement characters.
**Export...** writes the file's bytes unchanged where the operator chooses -
never re-serialised: the bytes were read once, when the check ended, and its
scratch folder was removed then. With no config file the view says why and
Export is off.
"""

from __future__ import annotations

import locale
from pathlib import Path, PureWindowsPath

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from lithocloud.core import PreflightResult

from .check_dialogs import MUTED_STYLE, NOTE_STYLE, TextList

#: At most this many characters of the config are shown (Export always
#: writes the whole file).
DISPLAY_LIMIT = 2 * 1024 * 1024
EXPORT = "Export..."


def locale_encoding() -> str:
    """The locale's encoding (Python 3.11's getencoding is not changed by
    UTF-8 mode)."""
    getencoding = getattr(locale, "getencoding", None)
    name = getencoding() if getencoding is not None else locale.getpreferredencoding(False)
    return name or "latin-1"


def decode_config(data: bytes) -> str:
    """The config's text as written: UTF-8 (a byte-order mark is not shown),
    else the locale's encoding with replacement characters."""
    body = data[3:] if data.startswith(b"\xef\xbb\xbf") else data
    try:
        return body.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode(locale_encoding(), errors="replace")


class ConfigView(QDialog):
    """The config a run would get, read-only, and the check's findings."""

    def __init__(
        self,
        action_label: str,
        result: PreflightResult,
        config_bytes: "bytes | None",
        config_note: str,
        *,
        start_dir: "Path | None" = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("configView")
        self.setWindowTitle("Config preview - {0}".format(action_label))
        self.setModal(True)
        self._bytes = config_bytes
        self._name = result.config_file or ""
        self._start_dir = start_dir
        #: where the last Export wrote (tests, the report)
        self.exported: Path | None = None

        layout = QVBoxLayout(self)
        self.caption = QLabel(self)
        self.caption.setTextFormat(Qt.TextFormat.PlainText)
        self.caption.setWordWrap(True)
        layout.addWidget(self.caption)

        self.text = QPlainTextEdit(self)
        self.text.setObjectName("configText")
        self.text.setReadOnly(True)
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.text.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        layout.addWidget(self.text, 3)

        self.findings = TextList(self)
        self.findings.setObjectName("configFindings")
        layout.addWidget(self.findings, 2)

        self.status = QLabel("", self)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.export_button = QPushButton(EXPORT, self)
        self.export_button.setAutoDefault(False)
        self.export_button.clicked.connect(self.export)
        self.close_button = QPushButton("Close", self)
        self.close_button.setDefault(True)
        self.close_button.clicked.connect(self.accept)
        buttons.addWidget(self.export_button)
        buttons.addWidget(self.close_button)
        layout.addLayout(buttons)

        if config_bytes is not None:
            text = decode_config(config_bytes)
            shown = text[:DISPLAY_LIMIT]
            self.text.setPlainText(shown)
            self.caption.setText("{0} - the config a run would get, exactly as the engine's check wrote it "
                                 "(read-only):".format(self._name))
            if len(text) > DISPLAY_LIMIT:
                self.status.setText("Showing the first {0} characters of {1}; Export saves the whole "
                                    "file.".format(DISPLAY_LIMIT, len(text)))
            self.export_button.setToolTip("Save a copy of {0}, byte for byte.".format(self._name))
        else:
            self.text.setVisible(False)
            self.caption.setText(config_note or "The check names no config file.")
            self.export_button.setEnabled(False)
            self.export_button.setToolTip("There is no config file to export.")
        self._show_findings(result)
        self.resize(720, 560)

    def _show_findings(self, result: PreflightResult) -> None:
        findings = self.findings
        if result.errors:
            findings.add_texts("Errors - a run would not start", result.errors)
            if result.malformed:
                findings.add_text("The rest of the engine's answer could not be read: " + result.malformed,
                                  style=MUTED_STYLE)
        if result.warnings:
            findings.add_heading("Warnings")
            for warning in result.warnings:
                findings.add_text(warning.text)
                if warning.fix is not None:
                    findings.add_text("Fix offered on Run: {0}".format(warning.fix.label), style=NOTE_STYLE)
                elif warning.fix_problem:
                    findings.add_text(warning.fix_problem, style=MUTED_STYLE)
        findings.add_texts("Notes", result.notes, style=NOTE_STYLE)
        if not (result.errors or result.warnings or result.notes):
            findings.add_text("The check found nothing to report.", style=NOTE_STYLE)

    # -- export ----------------------------------------------------------------- #

    @property
    def config_text(self) -> str:
        return self.text.toPlainText()

    def default_export_path(self) -> str:
        name = PureWindowsPath(self._name).name or "config.json"
        return str(self._start_dir / name) if self._start_dir is not None else name

    def export(self) -> None:
        """Save the config file's bytes, unchanged, where the operator chooses."""
        if self._bytes is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export the config", self.default_export_path(), "JSON files (*.json);;All files (*)"
        )
        if not path:
            return
        try:
            with open(path, "wb") as handle:
                handle.write(self._bytes)
        except OSError as exc:
            self.status.setText("Could not export - {0}".format(exc))
            return
        self.exported = Path(path)
        self.status.setText("Exported to {0}".format(path))
