"""A fake engine for the user presets tests (amendment A12, session V13) -
NOT a test module. ``write_engine(root)`` writes ``<root>/engines/upfake/``:
an action ``checked`` with two engine presets, a pre-flight and an import
that both get ``{params_file}``, an action ``plain`` without presets, and
``fake.py`` (stdlib only), whose every command - run, pre-flight, import,
evidence - appends the params.json it was given to ``seen.jsonl`` in the
engine folder (its cwd), so a test can tell exactly what the engine side
received. Imported by bare name (tests/ has no ``__init__.py``)."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtWidgets import QApplication

from lithocloud.core import find_engines, user_presets_path
from lithocloud.ui import settings
from lithocloud.ui.engine_panel import EnginePanel

ENGINE_ID = "upfake"
ENGINE_NAME = "User preset fake"
ENGINE_VERSION = "2.1"

MANIFEST = """
id: upfake
name: User preset fake
version: "2.1"
actions:
  - id: checked
    label: Checked action
    params: params.json
    presets: presets.json
    preflight: "{python} fake.py preflight {params_file} {run_dir}"
    import_config: "{python} fake.py import {json_file} {run_dir} {params_file}"
    outputs:
      - {key: result, type: report, optional: true}
  - id: plain
    label: Plain action
    params: params.json
    outputs:
      - {key: result, type: report, optional: true}
run:
  command: "{python} fake.py run {params_file} {run_dir}"
"""

PARAMS = {
    "version": 2,
    "fields": [
        {"key": "mode", "label": "Mode", "type": "choice", "default": "a", "choices": ["a", "b"]},
        {"key": "rows", "label": "Rows", "type": "int", "default": 10, "min": 1, "max": 1000},
        {"key": "ratio", "label": "Ratio", "type": "float", "default": 0.5, "min": 0.0, "max": 1.0},
        {"key": "site", "label": "Site", "type": "str", "default": "Francon"},
        {"key": "tag", "label": "Tag", "type": "str", "default": "", "required": True},
        {"key": "careful_note", "label": "Careful-only note", "type": "str", "default": "",
         "visible_when": {"field": "preset", "in": ["careful"]}},
        {"key": "point", "label": "Point", "type": "number_tuple", "default": None, "count": 2,
         "labels": ["E", "N"]},
    ],
}

PRESETS = {
    "schema": 1,
    "default": "fast",
    "presets": {
        "fast": {"label": "Fast (default)", "values": {"rows": 5, "tag": "f"}},
        "careful": {"label": "Careful", "warning": "Slow: twenty times the rows.",
                    "values": {"rows": 100, "mode": "b", "tag": "c", "careful_note": "under careful"}},
    },
}

FAKE = r'''
import json
import sys
from pathlib import Path


def seen(entry):
    with open("seen.jsonl", "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")


def params_of(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


if __name__ == "__main__":
    kind = sys.argv[1]
    if kind == "preflight":
        params = params_of(sys.argv[2])
        seen({"kind": kind, "params": params})
        answer = {"ok": True}
        if params.get("site") == "fixme":            # a warning with a one-click fix
            answer["warnings"] = [{"text": "Site is a placeholder.", "fix": {"label": "Fix it", "set": {"site": "fixed"}}}]
        (Path(sys.argv[3]) / "preflight.json").write_text(json.dumps(answer), encoding="utf-8")
    elif kind == "import":
        seen({"kind": kind, "params": params_of(sys.argv[4])})
        answer = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
        (Path(sys.argv[3]) / "import.json").write_text(json.dumps(answer), encoding="utf-8")
    elif kind == "evidence":
        params = params_of(sys.argv[2])
        seen({"kind": kind, "params": params})
        out = Path(sys.argv[3])
        out.mkdir(parents=True, exist_ok=True)
        (out / "evidence.json").write_text(json.dumps({"notes": ["preset " + str(params.get("preset"))]}),
                                           encoding="utf-8")
    else:
        seen({"kind": kind, "params": params_of(sys.argv[2])})
        (Path(sys.argv[3]) / "outputs.json").write_text("{}", encoding="utf-8")
'''

#: the evidence command a prompts entry of this engine would declare (A7)
EVIDENCE_TEMPLATE = "{python} fake.py evidence {params_file} {evidence_dir}"


def write_engine(root: Path, presets: dict | None = None) -> Path:
    folder = root / "engines" / ENGINE_ID
    folder.mkdir(parents=True)
    (folder / "engine.yaml").write_text(MANIFEST, encoding="utf-8")
    (folder / "params.json").write_text(json.dumps(PARAMS), encoding="utf-8")
    (folder / "presets.json").write_text(json.dumps(presets or PRESETS), encoding="utf-8")
    (folder / "fake.py").write_text(FAKE, encoding="utf-8")
    return folder


def seen(folder: Path) -> list[dict]:
    path = folder / "seen.jsonl"
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def full_values(**over) -> dict:
    """A full snapshot of the form: every field, as the 'fast' preset sets it."""
    values = {"mode": "a", "rows": 5, "ratio": 0.5, "site": "Francon", "tag": "f", "careful_note": "",
              "point": None}
    values.update(over)
    return values


def preset_entry(name: str, based_on: str = "fast", *, version: str = ENGINE_VERSION,
                 created: str = "2026-11-27T18:04:11Z", values: dict | None = None) -> dict:
    return {"name": name, "based_on": based_on, "engine_version": version, "created": created,
            "values": full_values() if values is None else values}


def write_user_presets(workspace: Path, *entries: dict, action: str = "checked", raw: str | None = None) -> Path:
    path = user_presets_path(workspace, ENGINE_ID, action)
    path.parent.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        path.write_text(raw, encoding="utf-8")
    else:
        path.write_text(json.dumps({"schema": 1, "presets": list(entries)}, indent=2), encoding="utf-8")
    return path


def read_file(workspace: Path, action: str = "checked") -> dict:
    return json.loads(user_presets_path(workspace, ENGINE_ID, action).read_text(encoding="utf-8"))


#: every Studio of the running test, kept until its teardown (keep_studios):
#: pytest-qt holds widgets weakly, so a Studio freed with the test's locals
#: would destroy its panel before pytest-qt closes it - while a finished
#: command's deleteLater is still pending, which aborts the process (the
#: shell keeps its panel for the window's life; the A11 tests keep theirs
#: in a fixture)
_LIVE: list = []


class Studio:
    """An EnginePanel on the fake engine with a project workspace; what it
    sent (run requests) and logged."""

    def __init__(self, qtbot, root: Path, *, workspace: bool = True, store=None, action: str = "checked") -> None:
        _LIVE.append(self)
        self.folder = write_engine(root) if not (root / "engines" / ENGINE_ID).is_dir() else \
            root / "engines" / ENGINE_ID
        self.workspace = root / "ws"
        self.workspace.mkdir(exist_ok=True)
        self.engine = [e for e in find_engines(root) if e.id == ENGINE_ID][0]
        panel = EnginePanel()
        qtbot.addWidget(panel)
        if workspace:
            panel.set_workspace(self.workspace)
        panel.set_python(sys.executable)
        self.sent: list = []
        self.logs: list[str] = []
        panel.run_requested.connect(self.sent.append)
        panel.log_message.connect(self.logs.append)
        if store is not None:
            panel.set_form_state_store(store)
        panel.set_engines([self.engine])
        panel._action_combo.setCurrentIndex([a.id for a in self.engine.actions].index(action))
        panel.resize(560, 820)
        panel.show()
        self.panel = panel
        self.qtbot = qtbot

    @property
    def form(self):
        return self.panel.form

    @property
    def combo(self):
        return self.panel._preset_combo

    def items(self) -> list[tuple[str, bool]]:
        """(text, enabled) of every combo entry; a separator reads '---'."""
        combo = self.combo
        model = combo.model()
        out = []
        for index in range(combo.count()):
            if combo.itemData(index, Qt.ItemDataRole.AccessibleDescriptionRole) == "separator":
                out.append(("---", False))
                continue
            out.append((combo.itemText(index), bool(model.item(index).isEnabled())))
        return out

    def tip(self, text: str) -> str:
        return self.combo.itemData(self.combo.findText(text), Qt.ItemDataRole.ToolTipRole)

    def pick(self, text: str) -> None:
        """What the operator's pick of an entry does."""
        index = self.combo.findText(text)
        assert index >= 0, text
        self.combo.setCurrentIndex(index)
        self.combo.activated.emit(index)

    def run(self, *, timeout: int = 20000):
        """Press Run and wait for the pre-flight's outcome; returns it."""
        with self.qtbot.waitSignal(self.panel.command_finished, timeout=timeout) as blocker:
            self.panel._run_button.click()
        return blocker.args[0]

    def save_as(self, name: str, *, expect_replace: bool = False) -> None:
        """Save as preset… with *name*, through the dialog."""
        self.panel._save_preset_button.click()
        dialog = self.panel.save_dialog
        assert dialog is not None
        dialog.set_name(name)
        assert dialog.save_button.isEnabled(), dialog.message()
        assert (dialog.save_button.text() == "Replace") is expect_replace
        dialog.save_button.click()
        self.qtbot.waitUntil(lambda: self.panel.save_dialog is None, timeout=5000)

    def seen(self) -> list[dict]:
        return seen(self.folder)


@pytest.fixture(autouse=True)
def keep_studios():
    """Every Studio lives until the test's teardown (see _LIVE)."""
    yield
    _LIVE.clear()


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch, tmp_path: Path):
    """Never the registry: a collapsed group's state is a setting."""
    new_ini, legacy_ini = str(tmp_path / "lithocloud.ini"), str(tmp_path / "legacy.ini")
    monkeypatch.setattr(settings, "_store", lambda: QSettings(new_ini, QSettings.Format.IniFormat))
    monkeypatch.setattr(settings, "_legacy_store", lambda: QSettings(legacy_ini, QSettings.Format.IniFormat))


@pytest.fixture(autouse=True)
def no_dialog_left_open(qtbot):
    """A modal box nobody answers would hang the suite: one open for more
    than 5 s is rejected and the test fails at its end."""
    stuck: list[str] = []
    first_seen: dict[int, float] = {}

    def check() -> None:
        box = QApplication.activeModalWidget()
        if box is None:
            return
        since = first_seen.setdefault(id(box), time.monotonic())
        if time.monotonic() - since > 5.0:
            stuck.append(box.windowTitle())
            box.reject()

    timer = QTimer()
    timer.setInterval(250)
    timer.timeout.connect(check)
    timer.start()
    yield
    timer.stop()
    assert stuck == [], "a dialog was left open: {0}".format(stuck)
