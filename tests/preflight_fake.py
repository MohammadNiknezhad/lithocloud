"""A fake engine for the A11 tests (amendment A11, 2026-11-25): writes it
into a folder and builds an EnginePanel on it. Its pre-flight and import are
real subprocesses - ``fake.py``, stdlib only, ASCII output - whose answer
depends on the form's ``case`` field (pre-flight) or the picked file
(import). Each call appends what it received to ``seen.jsonl`` in the engine
folder (its cwd), so a test can tell what the engine was given."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication

from lithocloud.core import find_engines
from lithocloud.ui import settings
from lithocloud.ui.engine_panel import EnginePanel

CASES = [
    "clean", "error", "warn", "warn_fix", "warn_fix_slow", "badfix", "hugefix", "roundfix", "emptyfix",
    "errors_win", "garbage", "nofile", "exit3", "adapter", "mismatch", "sleep", "slow_clean", "ask",
    "big_output", "config", "nulconfig", "errors_win_nan", "adapter_accent", "adapter_markup", "big_accent",
    "confirmfix", "cr_progress", "long_line",
]

MANIFEST = """
id: fake
name: Fake
version: "1.0"
actions:
  - id: checked
    label: Checked action
    inputs:
      - {key: cloud, type: table, optional: true}
    params: params.json
    presets: presets.json
    preflight: "{python} fake.py preflight {params_file} {run_dir} --cloud={input:cloud}"
    import_config: "{python} fake.py import {json_file} {run_dir}"
  - id: needs_input
    label: Needs an input
    inputs:
      - {key: scan, type: table}
    params: params.json
    preflight: "{python} fake.py preflight {params_file} {run_dir} --cloud={input:scan}"
  - id: plain
    label: Plain action
    params: params.json
run:
  command: "{python} fake.py run {params_file} {run_dir}"
"""

PARAMS = {
    "version": 2,
    "fields": [
        {"key": "case", "label": "Case", "type": "choice", "default": "clean", "choices": CASES},
        {"key": "site", "label": "Site", "type": "str", "default": "Francon", "required": True},
        {"key": "tag", "label": "Tag", "type": "str", "default": "t1", "required": "confirm",
         "required_note": "It names the run."},
        {"key": "rows", "label": "Rows", "type": "int", "default": 10, "min": 1, "max": 100000},
        {"key": "big", "label": "Big", "type": "int", "default": 5},
        {"key": "ratio", "label": "Ratio", "type": "float", "default": 0.5},
        {"key": "point", "label": "Point", "type": "number_tuple", "default": None, "count": 2,
         "labels": ["E", "N"]},
        {"key": "hidden_note", "label": "Hidden note", "type": "str", "default": "kept",
         "visible_when": {"field": "case", "in": ["config"]}},
    ],
}

PRESETS = {
    "schema": 1,
    "default": "basic",
    "presets": {
        "basic": {"label": "Basic", "values": {}},
        "other": {"label": "Other", "values": {"case": "warn_fix", "rows": 500}},
    },
}

FAKE = r'''
import json
import sys
import time
from pathlib import Path


def seen(entry):
    with open("seen.jsonl", "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")


def answer(out, data):
    (out / "preflight.json").write_text(json.dumps(data), encoding="utf-8")


def preflight(params_file, out, extra):
    params = json.loads(Path(params_file).read_text(encoding="utf-8"))
    seen({"kind": "preflight", "params": params, "extra": extra, "out": str(out)})
    case = params["case"]
    if case == "clean":
        answer(out, {"ok": True, "notes": ["checked " + params["site"]]})
    elif case == "error":
        answer(out, {"ok": False, "errors": ["Site is wrong.", "<b>tags</b> & more\n    indented line two"],
                     "notes": ["one note"]})
    elif case == "warn":
        answer(out, {"ok": True, "warnings": [{"text": "Just a warning."}], "notes": ["n1"]})
    elif case in ("warn_fix", "warn_fix_slow"):
        if params["rows"] > 100:
            answer(out, {"ok": True, "warnings": [
                {"text": "Too many rows.", "fix": {"label": "Use 100 rows & go", "set": {"rows": 100}}},
                {"text": "A warning without a fix."}]})
        elif case == "warn_fix_slow":
            time.sleep(30)
        else:
            answer(out, {"ok": True, "notes": ["rows fine"]})
    elif case == "badfix":
        answer(out, {"ok": True, "warnings": [{"text": "w", "fix": {"label": "Zero rows", "set": {"rows": 0}}}]})
    elif case == "hugefix":
        answer(out, {"ok": True, "warnings": [{"text": "w", "fix": {"label": "Huge", "set": {"big": 3000000000}}}]})
    elif case == "roundfix":
        answer(out, {"ok": True, "warnings": [{"text": "w", "fix": {"label": "Fine", "set": {"ratio": 0.1234567}}}]})
    elif case == "emptyfix":
        answer(out, {"ok": True, "warnings": [{"text": "w", "fix": {"label": "Clear site", "set": {"site": ""}}}]})
    elif case == "errors_win":
        answer(out, {"ok": False, "errors": ["Blocked."], "notes": "not a list"})
    elif case == "garbage":
        (out / "preflight.json").write_bytes(b"\x00\xff\xfegarbage")
    elif case == "nofile":
        pass
    elif case == "exit3":
        answer(out, {"ok": True})
        sys.exit(3)
    elif case == "adapter":
        (out / "adapter_error.txt").write_text("Config refused: K must be 2-5.\nsecond line", encoding="utf-8")
        sys.exit(2)
    elif case == "mismatch":
        answer(out, {"ok": False})
    elif case == "sleep":
        time.sleep(30)
        answer(out, {"ok": True})
    elif case == "slow_clean":
        time.sleep(1.5)
        answer(out, {"ok": True})
    elif case == "ask":
        input("Continue? ")
        answer(out, {"ok": True})
    elif case == "big_output":
        for _ in range(16 * 1024):
            print("x" * 63)
        answer(out, {"ok": True, "notes": ["printed 1 MB"]})
    elif case == "config":
        config = '{\n  "site": "%s",\n  "titre": "Démo – ünïcode ✓"\n}\n' % params["site"]
        (out / "config used.json").write_bytes(config.encode("utf-8"))
        answer(out, {"ok": True, "warnings": [{"text": "Config warning.", "fix": {"label": "L", "set": {"rows": 5}}}],
                     "notes": ["config written"], "config_file": "config used.json"})
    elif case == "nulconfig":
        answer(out, {"ok": True, "config_file": "config\u0000.json"})
    elif case == "errors_win_nan":
        (out / "preflight.json").write_text(
            '{"ok": false, "errors": ["Blocked."], "warnings": [{"text": "w", "fix": {"label": "L", '
            '"set": {"ratio": NaN}}}]}', encoding="utf-8")
    elif case == "adapter_accent":
        print("r\u00e9sum\u00e9 20\u00b0C")                      # piped: the locale's code page
        (out / "adapter_error.txt").write_text("Temp\u00e9rature n\u00e9gative refus\u00e9e", encoding="utf-8")
        sys.exit(2)
    elif case == "adapter_markup":
        (out / "adapter_error.txt").write_text("Config refused: <b>K</b> must be 2-5.", encoding="utf-8")
        sys.exit(2)
    elif case == "big_accent":
        sys.stdout.flush()
        sys.stdout.buffer.write("\u00e9".encode("utf-8") * 40001 + b"\n")
        sys.stdout.buffer.write("fin: d\u00e9j\u00e0 vu!\n".encode("utf-8"))
        sys.stdout.buffer.flush()
        sys.exit(1)
    elif case == "cr_progress":
        sys.stdout.flush()
        for tile in range(1, 4001):
            sys.stdout.buffer.write("\rchecking tile {0}/4000".format(tile).encode("ascii"))
        sys.stdout.buffer.write(b"\rERROR: tile 3999 has no points\n")
        sys.stdout.buffer.flush()
        sys.exit(1)
    elif case == "long_line":
        sys.stdout.flush()
        sys.stdout.buffer.write(b"x" * 70000 + b" END\n")
        sys.stdout.buffer.flush()
        sys.exit(1)
    elif case == "confirmfix":
        answer(out, {"ok": True, "warnings": [{"text": "w", "fix": {"label": "Clear tag", "set": {"tag": ""}}}]})
    print("fake: done", case)


def do_import(json_file, out):
    seen({"kind": "import", "file": json_file})
    data = json.loads(Path(json_file).read_text(encoding="utf-8"))
    if "exit" in data:
        sys.exit(data["exit"])
    if "sleep" in data:
        time.sleep(data["sleep"])
    (out / "import.json").write_text(json.dumps(data["answer"]), encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1] == "preflight":
        preflight(sys.argv[2], Path(sys.argv[3]), sys.argv[4:])
    elif sys.argv[1] == "import":
        do_import(sys.argv[2], Path(sys.argv[3]))
    else:
        out = Path(sys.argv[3])
        (out / "outputs.json").write_text("{}", encoding="utf-8")
'''


def write_fake_engine(root: Path) -> Path:
    folder = root / "engines" / "fake"
    folder.mkdir(parents=True)
    (folder / "engine.yaml").write_text(MANIFEST, encoding="utf-8")
    (folder / "params.json").write_text(json.dumps(PARAMS), encoding="utf-8")
    (folder / "presets.json").write_text(json.dumps(PRESETS), encoding="utf-8")
    (folder / "fake.py").write_text(FAKE, encoding="utf-8")
    return folder


def seen(folder: Path) -> list[dict]:
    path = folder / "seen.jsonl"
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class Fake:
    """An EnginePanel on the fake engine, with what it sent and logged."""

    def __init__(self, qtbot, root: Path, *, action: str = "checked", workspace: bool = True) -> None:
        self.folder = write_fake_engine(root)
        self.workspace = root / "ws é x"
        self.workspace.mkdir()
        engine = [e for e in find_engines(root) if e.id == "fake"][0]
        self.engine = engine
        panel = EnginePanel()
        qtbot.addWidget(panel)
        if workspace:
            panel.set_workspace(self.workspace)
        panel.set_python(sys.executable)
        self.sent: list = []
        self.logs: list[str] = []
        panel.run_requested.connect(self.sent.append)
        panel.log_message.connect(self.logs.append)
        panel.set_engines([engine])
        panel._action_combo.setCurrentIndex([a.id for a in engine.actions].index(action))
        panel.resize(520, 760)
        panel.show()
        self.panel = panel
        self.qtbot = qtbot

    @property
    def form(self):
        return self.panel.form

    def set_case(self, case: str) -> None:
        combo = self.form.widget("case")
        combo.setCurrentIndex(CASES.index(case))

    def run(self, *, timeout: int = 20000):
        """Press Run and wait for the command's outcome; returns it."""
        with self.qtbot.waitSignal(self.panel.command_finished, timeout=timeout) as blocker:
            self.panel._run_button.click()
        return blocker.args[0]

    def checks(self) -> list[Path]:
        root = self.workspace / ".lithocloud" / "checks"
        return sorted(root.iterdir()) if root.is_dir() else []

    def seen(self) -> list[dict]:
        return seen(self.folder)


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch, tmp_path: Path):
    """Never the registry: a collapsed group's state is a setting."""
    new_ini, legacy_ini = str(tmp_path / "lithocloud.ini"), str(tmp_path / "legacy.ini")
    monkeypatch.setattr(settings, "_store", lambda: QSettings(new_ini, QSettings.Format.IniFormat))
    monkeypatch.setattr(settings, "_legacy_store", lambda: QSettings(legacy_ini, QSettings.Format.IniFormat))


@pytest.fixture(autouse=True)
def no_dialog_left_open(qtbot):
    """A modal box nobody answers would hang the suite: one open for more
    than 5 s is rejected and the test fails at its end. A test that leaves a
    dialog open on purpose closes it itself."""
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
