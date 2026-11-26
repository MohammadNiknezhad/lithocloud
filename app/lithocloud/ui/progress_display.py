"""The job panel's view of a running job's progress file (amendment A8,
2026-11-24).

For an action whose manifest declares a ``progress:`` block it shows, from the
engine's file and as written: the state and "stage i of n" with the stage
text; the step text (and sub); the detail; a bar from ``fraction`` - busy
when the fraction is null, absent or not a finite number from 0 to 1 - with
done / total beside it when both are numbers; the elapsed time from the file. It never estimates time
remaining, never rewords a value, and never decides a run's result (the exit
code does). Polling starts with the job and stops at a terminal state or when
the job ends, whichever comes first.

:meth:`ProgressDisplay.set_waiting` replaces the bar with a text - the hook a
driven mode will call while a question waits.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QProgressBar, QVBoxLayout, QWidget

from lithocloud.core import ProgressReader, ProgressSnapshot, ProgressSpec
from lithocloud.core.progress import as_written

from .elided_label import ElidedLabel

__all__ = ["BAR_STEPS", "ProgressDisplay", "as_written", "format_elapsed"]

#: the determinate bar's resolution (a fraction 0..1 maps onto 0..BAR_STEPS)
BAR_STEPS = 1_000
_SEP = "  ·  "


# as_written - a value of the file as text, unchanged - lives in core.progress
# since 2026-11-25: the composed text slots render with it there.


def format_elapsed(value: Any) -> str:
    """Seconds as m:ss (h:mm:ss from an hour); a value that is not a finite,
    non-negative number is shown as written (review PROGRESS-2). Never
    raises - a whole number too large for a float included (review REG-1)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return as_written(value)
    if (isinstance(value, float) and not math.isfinite(value)) or value < 0:
        return as_written(value)
    try:
        seconds = int(value)
        hours, rest = divmod(seconds, 3600)
        minutes, secs = divmod(rest, 60)
        if hours:
            return "{0:d}:{1:02d}:{2:02d}".format(hours, minutes, secs)
        return "{0:d}:{1:02d}".format(minutes, secs)
    except Exception:  # noqa: BLE001 - e.g. too many digits to print
        return as_written(value)


class ProgressDisplay(QWidget):
    """Hidden until a job with a progress block starts."""

    #: emitted after each reading is shown (tests, and a future status bar)
    updated = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._reader: ProgressReader | None = None
        self._spec: ProgressSpec | None = None
        self._waiting: str | None = None
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.poll_now)

        self.state_label = ElidedLabel("", self)
        font = self.state_label.font()
        font.setBold(True)
        self.state_label.setFont(font)
        self.step_label = ElidedLabel("", self)
        self.detail_label = ElidedLabel("", self)
        self.detail_label.setStyleSheet("color: gray;")
        self.bar = QProgressBar(self)
        self.bar.setTextVisible(False)
        # every text of the file may be long: all elide (review PROGRESS-6)
        self.counts_label = ElidedLabel("", self)
        self.waiting_label = ElidedLabel("", self)
        self.elapsed_label = ElidedLabel("", self)
        self.updated_label = ElidedLabel("", self)
        for label in (self.elapsed_label, self.updated_label):
            label.setStyleSheet("color: gray;")

        bar_row = QHBoxLayout()
        bar_row.setContentsMargins(0, 0, 0, 0)
        bar_row.addWidget(self.bar, 1)
        bar_row.addWidget(self.waiting_label, 1)
        bar_row.addWidget(self.counts_label)
        time_row = QHBoxLayout()
        time_row.setContentsMargins(0, 0, 0, 0)
        time_row.addWidget(self.elapsed_label)
        time_row.addWidget(self.updated_label, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.addWidget(self.state_label)
        layout.addWidget(self.step_label)
        layout.addLayout(bar_row)
        layout.addWidget(self.detail_label)
        layout.addLayout(time_row)
        self._clear()
        self.setVisible(False)

    # -- public ------------------------------------------------------------- #

    def start(self, run_dir: Path, spec: ProgressSpec) -> None:
        """A job with a progress block started: show and poll every poll_ms."""
        self._timer.stop()
        self._spec = spec
        self._reader = ProgressReader(Path(run_dir), spec)
        self._waiting = None
        self._clear()
        for label in (self.state_label, self.elapsed_label, self.updated_label):
            label.setVisible(True)          # A6: hidden by a waiting text alone
        self.setVisible(True)
        self._timer.setInterval(spec.poll_ms)
        self._timer.start()
        self.poll_now()

    def stop(self) -> str:
        """The job ended: stop polling, read once more unless a terminal state
        was already shown, hide, clear; return the last state as one line -
        '' for a job that never started the display or whose file was never
        read (review PROGRESS-1: a job without a block must not inherit the
        previous job's state). Never raises."""
        self._timer.stop()
        if self._reader is None:
            self._waiting = None            # A6: a waiting text ends with the job
            self._clear()
            self.setVisible(False)
            return ""
        if not self._reader.finished:
            self._reader.poll()
            self._safe_render(self._reader.last)
        summary = self.summary_text() if self._reader.last is not None else ""
        self._reader = None
        self._spec = None
        self._waiting = None
        self._clear()
        self.setVisible(False)
        return summary

    def poll_now(self) -> None:
        """Read the file once and show it (the timer calls this). Never
        raises: should a reading fail to render, the last display stays
        whole."""
        if self._reader is None:
            return
        snapshot = self._reader.poll()
        self._safe_render(snapshot)
        if self._reader.finished:
            self._timer.stop()
        self.updated.emit()

    def is_polling(self) -> bool:
        return self._timer.isActive()

    def snapshot(self) -> ProgressSnapshot | None:
        return self._reader.last if self._reader is not None else None

    def set_waiting(self, text: str | None) -> None:
        """While *text* is set, it replaces the bar (a waiting question);
        None brings the bar back. A job without a progress block (the display
        not started) shows the waiting text alone, and nothing after None
        (amendment A6)."""
        self._waiting = text or None
        if self._spec is None:
            # no progress block: the waiting text alone, without the empty
            # rows of a reading around it (start() shows them again)
            for label in self._reading_labels():
                label.setVisible(False)
            self.setVisible(self._waiting is not None)
        self._safe_render(self.snapshot())

    def _reading_labels(self) -> tuple:
        return (self.state_label, self.step_label, self.detail_label,
                self.elapsed_label, self.updated_label)

    def waiting_text(self) -> str | None:
        return self._waiting

    def summary_text(self) -> str:
        """The lines shown now, joined - the history row's tooltip keeps it."""
        parts = [
            label.text()
            for label in (self.state_label, self.step_label, self.counts_label, self.detail_label)
            if label.text()
        ]
        if self.elapsed_label.text():
            parts.append(self.elapsed_label.text())
        return _SEP.join(parts)

    # -- internals ---------------------------------------------------------- #

    def _clear(self) -> None:
        for label in (
            self.state_label, self.step_label, self.detail_label, self.counts_label,
            self.waiting_label, self.elapsed_label, self.updated_label,
        ):
            label.setText("")
        self.bar.setVisible(False)
        self.waiting_label.setVisible(False)

    def _safe_render(self, snapshot: ProgressSnapshot | None) -> None:
        try:
            self._render(snapshot)
        except Exception:  # noqa: BLE001 - keep the last display, never break job end
            pass

    def _render(self, snapshot: ProgressSnapshot | None) -> None:
        if snapshot is None or self._spec is None:
            # no reading yet (or none at all, e.g. a refusal before the run
            # folder existed): nothing is shown - only a waiting text
            self._clear()
            self._show_waiting()
            return
        # every text first, the labels after (review REG-1): a value that
        # fails here leaves the last display whole, never half of two readings
        texts = self._texts(snapshot, self._spec)
        self.state_label.setText(texts["state"])
        self.step_label.setText(texts["step"])
        self.step_label.setVisible(bool(texts["step"]))
        self.detail_label.setText(texts["detail"] or "")
        self.detail_label.setVisible(texts["detail"] is not None)
        if texts["bar"] is None:
            self.bar.setRange(0, 0)               # busy: the engine gives no fraction
        else:
            self.bar.setRange(0, BAR_STEPS)
            self.bar.setValue(texts["bar"])
        self.counts_label.setText(texts["counts"])
        self.elapsed_label.setText(texts["elapsed"])
        self.updated_label.setText(texts["updated"])
        self._show_waiting()

    @staticmethod
    def _texts(snapshot: ProgressSnapshot, spec: ProgressSpec) -> dict[str, Any]:
        """One reading as the labels show it; ``bar`` is None for busy."""
        line = as_written(snapshot.state)
        stage = snapshot.get("stage")
        if stage is not None:
            line += _SEP + as_written(stage)
            position = snapshot.stage_position(spec)
            if position is not None:
                line += " (stage {0} of {1})".format(*position)

        step, sub = snapshot.get("step"), snapshot.get("sub")
        step_text = as_written(step) if step is not None else ""
        if sub is not None:
            step_text = (step_text + _SEP if step_text else "") + as_written(sub)

        detail = snapshot.get("detail")
        fraction = snapshot.fraction()
        counts = snapshot.counts()
        elapsed = snapshot.get("elapsed_s")
        updated = snapshot.get("updated")
        return {
            "state": line,
            "step": step_text,
            "detail": as_written(detail) if detail is not None else None,
            "bar": None if fraction is None else round(fraction * BAR_STEPS),
            "counts": (
                "{0} / {1}".format(as_written(counts[0]), as_written(counts[1])) if counts else ""
            ),
            "elapsed": "elapsed " + format_elapsed(elapsed) if elapsed is not None else "",
            "updated": "updated " + as_written(updated) if updated is not None else "",
        }

    def _show_waiting(self) -> None:
        waiting = self._waiting is not None
        self.waiting_label.setText(self._waiting or "")
        self.waiting_label.setVisible(waiting)
        has_reading = self.snapshot() is not None
        self.bar.setVisible(has_reading and not waiting)
        self.counts_label.setVisible(bool(self.counts_label.text()) and not waiting)
