"""The single main window: three zones (architecture section 8).

PROJECT (results by run) | ENGINE PANEL (form + run) / RESULTS (tabs) | JOBS (log + history)

Amendment A9 (2026-11-24): the middle zone holds two tabs, *Engine* and
*Results*; double-clicking a result (or Enter) opens it in *Results*.

Amendment A6 (2026-11-26): while a driven run waits on a question for the
operator, a third tab, *Question*, is shown and focused (the window asks for
attention) and the progress display reads "Waiting for your answer — <title>";
the tab goes away when no question waits. A failed driven run's message is
shown unchanged under the log.

Amendment A7 (2026-11-26): after a non-terminal panel answer the Question
tab stays, its panel waiting for the engine, until the question comes back
(a fresh panel, the context and evidence refreshed) or another arrives; the
job ending removes it. A question of an entry that uses the panel's keys
gets the Results tab's room (two thirds of the width) the first time.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QMessageBox,
    QSplitter,
    QTabWidget,
    QWidget,
)

from lithocloud.core import (
    Artifact,
    FormStateStore,
    Project,
    discover_engines,
    result_entry,
    scan_project,
)

from . import settings
from .about_dialog import AboutDialog
from .artifact_tree import ArtifactTree
from .engine_panel import EnginePanel
from .job_panel import JobPanel
from .evidence_area import EvidenceContext
from .job_runner import PARAMS_NAME, JobRequest, JobRunner
from .question_view import QuestionView
from .results_view import ResultsView
from .settings_dialog import SettingsDialog

#: The repo root (…/LithoCloud), where engines/ lives.
REPO_ROOT = Path(__file__).resolve().parents[3]
#: A6: the middle zone's tab of a waiting question
QUESTION_TAB = "Question"
#: A6: what the progress display reads while a question waits (+ its title)
WAITING_PREFIX = "Waiting for your answer — "


class MainWindow(QMainWindow):
    def __init__(
        self,
        project: Project,
        *,
        engines_root: Path | None = None,
        dev: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.project = project
        self.setWindowTitle("LithoCloud - {0}".format(project.name))
        self.resize(1280, 800)

        self.tree = ArtifactTree(self)
        self.engine_panel = EnginePanel(self)
        self.results_view = ResultsView(self)
        self.job_panel = JobPanel(self)
        self.runner = JobRunner(project.workspace_path, self)
        self.engines: list = []

        # A9: the engine panel and the Results view share the middle zone
        self.center_tabs = QTabWidget(self)
        self.center_tabs.addTab(self.engine_panel, "Engine")
        self.center_tabs.addTab(self.results_view, "Results")
        # A6: added as a third tab only while a question waits
        self.question_view = QuestionView(self)
        self.question_view.setVisible(False)
        self._tab_before_question: QWidget | None = None
        #: A7: an answer is being sent (question_closed then only noted)
        self._answering = False
        self._closed_during_answer = False
        #: A7: the question shown uses the panel's keys (its room: fix B)
        self._question_new_style = False

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.addWidget(self.tree)
        splitter.addWidget(self.center_tabs)
        splitter.addWidget(self.job_panel)
        splitter.setSizes([280, 480, 520])
        self.setCentralWidget(splitter)
        self.splitter = splitter
        # Fix B (session V5): each middle tab keeps its own splitter sizes for
        # the session; the Results tab first gets two thirds of the width
        self._tab_sizes: dict[object, list[int]] = {}
        self._shown_tab = self.center_tabs.currentIndex()
        self._shown_key: object = self._shown_tab
        self.center_tabs.currentChanged.connect(self._on_center_tab_changed)

        self._build_menu()

        # wiring
        self.tree.refresh_requested.connect(self.refresh_artifacts)
        self.tree.artifact_activated.connect(self.open_result)
        self.engine_panel.run_requested.connect(self._on_run_requested)
        # amendment A1: the file dialog reopens where it was last used, per project
        self.engine_panel.set_last_browse_dir(
            settings.last_browse_dir(project.workspace_path)
        )
        self.engine_panel.browsed_dir_changed.connect(self._on_browsed_dir_changed)
        self.job_panel.cancel_requested.connect(self.runner.cancel_current)
        self.runner.job_log.connect(self.job_panel.append_log)
        self.runner.job_started.connect(self._on_job_started)
        self.runner.job_finished.connect(self._on_job_finished)
        # A6: a driven run's questions
        self.runner.question_asked.connect(self._on_question_asked)
        self.runner.question_closed.connect(self._on_question_closed)
        self.question_view.answer_sent.connect(self._on_answer_sent)
        self.question_view.cancel_requested.connect(self.runner.cancel_current)

        # amendment A5: the form remembers - one state file inside the
        # workspace, bound before the engines are shown so the first action
        # opens as it was left. An unusable file is one log line, never fatal.
        self.form_state = FormStateStore(project.workspace_path)
        self.engine_panel.form_state_message.connect(self.job_panel.append_log)
        # amendment A11: the engine's own commands - their scratch folders go
        # in the workspace, they run with the run's python, their notes and a
        # failure's output go to the log
        self.engine_panel.set_workspace(project.workspace_path)
        self.engine_panel.set_python(lambda: self.runner.python)
        self.engine_panel.log_message.connect(self.job_panel.append_log)
        if self.form_state.problem:
            self.job_panel.append_log("form state: {0}".format(self.form_state.problem))
        self.engine_panel.set_form_state_store(self.form_state)

        # initial content
        engines, problems = discover_engines(
            engines_root or REPO_ROOT, include_private=dev
        )
        self.engines = engines
        self.tree.set_engines(engines)  # A9: labels, captions, key results
        # A6: the action list says '[questions]' or '[console]' as Settings has it
        self.engine_panel.set_console_for_prompts(settings.run_interactive_in_console)
        self.engine_panel.set_engines(engines)
        if problems:
            QMessageBox.warning(
                self,
                "Broken engine manifests",
                "Skipped:\n\n" + "\n\n".join(str(p) for p in problems),
            )
        self.refresh_artifacts()
        self.job_panel.refresh_history(project.workspace_path)

    # ------------------------------------------------------------------ #

    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        settings_action = file_menu.addAction("&Settings...")
        settings_action.triggered.connect(self.open_settings)
        file_menu.addSeparator()
        exit_action = file_menu.addAction("E&xit")
        exit_action.triggered.connect(self.close)

        help_menu = self.menuBar().addMenu("&Help")
        about_action = help_menu.addAction("&About LithoCloud")
        about_action.triggered.connect(lambda: AboutDialog(self).exec())

    def open_settings(self) -> None:
        """File > Settings...; after OK the action list follows the safety
        switch (amendment A6)."""
        if SettingsDialog(self).exec():
            self.engine_panel.refresh_action_labels()

    def refresh_artifacts(self) -> None:
        artifacts = scan_project(self.project.workspace_path)
        self.tree.set_artifacts(artifacts)
        self.engine_panel.set_artifacts(artifacts)

    #: the Results tab's first share of the splitter width (fix B)
    RESULTS_SHARE = 2 / 3

    def _on_center_tab_changed(self, index: int) -> None:
        """Fix B: the tab being left keeps its splitter sizes (whatever the
        operator dragged); the tab being shown gets its own back - or, for
        the Results tab shown for the first time, two thirds of the width,
        the list and the jobs zone sharing the rest as they did."""
        self._tab_sizes[self._shown_key] = self.splitter.sizes()
        self._shown_tab = index
        self._shown_key = self._size_key(index)
        saved = self._tab_sizes.get(self._shown_key)
        if saved is not None:
            self.splitter.setSizes(saved)
            return
        widget = self.center_tabs.widget(index)
        # A7: a question that uses the panel's keys gets the Results tab's
        # room; a V10-style question keeps the sizes as before
        if widget is not self.results_view and self._shown_key != "question-panel":
            return
        tree, middle, jobs = self.splitter.sizes()
        total = tree + middle + jobs
        wanted = round(total * self.RESULTS_SHARE)
        # never less room than it has, never a collapsed pane reopened
        # (review FIXES_DOCS-2)
        if total <= 0 or middle >= wanted or tree + jobs == 0:
            return
        rest = total - wanted
        left = round(rest * tree / (tree + jobs))
        self.splitter.setSizes([left, wanted, rest - left])

    def _size_key(self, index: int) -> object:
        """Fix B's key for the sizes of a tab: its index - a panel question's
        tab has its own (A7)."""
        if self.center_tabs.widget(index) is self.question_view and self._question_new_style:
            return "question-panel"
        return index

    def open_result(self, artifact: Artifact) -> None:
        """Show one result in the Results tab (A9), with the label and caption
        of the engine's manifest as it is now - none when it no longer
        declares that output."""
        self.results_view.show_entry(result_entry(artifact, self.engines))
        self.center_tabs.setCurrentWidget(self.results_view)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        """Closing the window closes the project: save the form on screen so
        unsaved edits are not lost (amendment A5), stop an engine command
        still running (A11) and a result file still being read. A driven run
        is stopped and recorded CANCELLED (A6): nothing could answer it."""
        self.runner.shutdown()
        self.question_view.shutdown()       # A7: an evidence command
        self.engine_panel.shutdown()
        self.engine_panel.save_form_state()
        self.results_view.clear()
        super().closeEvent(event)

    # ------------------------------------------------------------------ #

    def _on_browsed_dir_changed(self, folder) -> None:
        settings.set_last_browse_dir(self.project.workspace_path, folder)

    def _on_run_requested(self, request: JobRequest) -> None:
        self.job_panel.show_failure(None)       # A6: the operator moves on
        self.runner.submit(request)

    def _on_job_started(self, job) -> None:
        # A8: the action's progress block, if any, starts the progress display
        self.job_panel.job_started(
            job.run_dir.name,
            self.runner.queued,
            run_dir=job.run_dir,
            progress=job.request.action.progress,
        )

    def _on_job_finished(self, job, _exit_code: int, _ok: bool) -> None:
        self.job_panel.job_finished()
        if self.center_tabs.indexOf(self.question_view) >= 0:
            self._close_question_tab()              # A7: a panel waiting for the engine
        self.question_view.discard_draft()          # A6
        # A6: a failed driven run's message, unchanged (None for every other job)
        failure = getattr(job, "failure_text", None)
        if failure:
            self.job_panel.show_failure(failure, job.run_dir.name)
        self.job_panel.refresh_history(self.project.workspace_path)
        self.refresh_artifacts()

    # -- A6: questions of a driven run ---------------------------------------- #

    def _on_question_asked(self, job, question) -> None:
        """Show the Question tab, focus it, ask for attention."""
        action = job.request.action
        self.question_view.set_evidence_context(EvidenceContext(
            run_dir=job.run_dir, engine=job.request.engine, action=action, python=self.runner.python,
            params_file=job.run_dir / PARAMS_NAME if action.params else None,
            inputs=job.request.input_paths(),
        ))
        self._question_new_style = question.entry is not None and question.entry.panel.is_new_style
        index = self.center_tabs.indexOf(self.question_view)
        if index >= 0 and index == self.center_tabs.currentIndex() and self._size_key(index) != self._shown_key:
            # the tab stays but the kind of question changed: its own sizes
            self._on_center_tab_changed(index)
        self.question_view.show_question(question)
        index = self.center_tabs.indexOf(self.question_view)
        if index < 0:
            self._tab_before_question = self.center_tabs.currentWidget()
            index = self.center_tabs.addTab(self.question_view, QUESTION_TAB)
        self.center_tabs.setCurrentIndex(index)
        self.question_view.focus_answer()
        self.job_panel.progress_display.set_waiting(WAITING_PREFIX + question.title)
        QApplication.alert(self)

    def _on_question_closed(self, _job) -> None:
        """No question waits: the tab goes (V10). While an answer is being
        sent it is only noted - what follows is decided once the send has
        returned (A7: a non-terminal answer keeps the tab)."""
        if self._answering:
            self._closed_during_answer = True
            return
        self._close_question_tab()

    def _move_focus_out_of_question(self) -> None:
        # the answer field must not hand its focus down the window's focus
        # chain - into the Engine tab's form, where typing ahead would
        # change a run parameter: the tab bar takes it (review V10-UI-3)
        focused = self.focusWidget()        # the window's own (also while inactive)
        if focused is not None and (
            focused is self.question_view or self.question_view.isAncestorOf(focused)
        ):
            self.center_tabs.tabBar().setFocus(Qt.FocusReason.OtherFocusReason)

    def _close_question_tab(self) -> None:
        """The tab goes; the tab shown before it comes back if the operator
        was still on the Question tab."""
        index = self.center_tabs.indexOf(self.question_view)
        if index >= 0:
            self._move_focus_out_of_question()
            back = self._tab_before_question
            if (
                self.center_tabs.currentIndex() == index
                and back is not None
                and self.center_tabs.indexOf(back) >= 0
            ):
                self.center_tabs.setCurrentWidget(back)
            self.center_tabs.removeTab(index)
        self._tab_before_question = None
        self.question_view.clear()
        self.job_panel.progress_display.set_waiting(None)

    def _on_answer_sent(self, question, text: str) -> None:
        # A7: a panel answer's label and typed values go into the record
        info = self.question_view.answer_info()
        record = {"label": info["label"], "fields": info["fields"]} if info is not None else None
        self._answering, self._closed_during_answer = True, False
        try:
            ok = self.runner.answer(question, text, record=record)
        finally:
            self._answering = False
        if ok and info is not None and not info["terminal"]:
            # A7: the same question will come back - the panel waits for it
            self._move_focus_out_of_question()
            self.question_view.show_waiting_for_engine()
            self.job_panel.progress_display.set_waiting(None)
        elif ok or self._closed_during_answer:
            self._close_question_tab()               # answered, or withdrawn meanwhile
            if ok:
                self.question_view.answer_accepted()
        elif question.same(self.question_view.question()):
            # still waiting, so the text was refused: it holds a line break
            self.question_view.show_message(
                "Not sent - an answer is one line (the engine would read the rest as "
                "the answer to its next question)."
            )
        # otherwise the question no longer waits and its tab has gone
