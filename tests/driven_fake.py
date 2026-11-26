"""A stdlib fake engine for the driven-mode tests (amendment A6, session V10).

``write_driven_engine(root)`` writes ``<root>/engines/fake/`` with an
``engine.yaml`` (a driven action ``ask``, an interactive action ``plain``
without prompts, a background action ``background``), ``params.json``, the
prompts file and ``fake.py``. The form's ``case`` field picks what the
engine does; the quiet times are short (60 / 300 ms) so a test never waits
long. Imported by bare name (tests/ has no ``__init__.py``).
"""

from __future__ import annotations

import json
from pathlib import Path

ENGINE_ID = "fake"
SETTLE_MS = 60
UNKNOWN_MS = 300

GRID = "Proceed with the default grid (2.0 m)? [Y/n] "
MAPPING = "Accept the proposed column mapping x, y, z -> E, N, Z? [y/n] "
FACE = "Which set is the face? [1/2/3] "
NOTE = "Type a short note and press Enter: "

CASES = (
    "flow", "refuse", "adapter_error", "engine_cancel", "wait", "ask_then_exit", "crash",
    "chunks", "goes_on", "quiet", "reask", "split_prompt", "mixed_stderr", "review_loop",
)

#: the refusal's text on stderr, as the engine writes it (indented lines kept)
REFUSAL = "fake: refused - the run cannot start:\n    'case' is 'refuse' on purpose.\n    Nothing was written."
ADAPTER_ERROR = "Adapter: the input file is missing.\n  Expected: C:/data/in.csv"

MANIFEST = """\
id: fake
name: Fake driven engine
version: "1.0"
actions:
  - id: ask
    label: Ask (driven)
    interactive: true
    prompts: prompts_ask.json
    outputs:
      - {key: answers, type: report, optional: true}
    params: params.json
  - id: plain
    label: Plain console
    interactive: true
    outputs:
      - {key: answers, type: report, optional: true}
    params: params.json
  - id: background
    label: Background
    outputs:
      - {key: answers, type: report, optional: true}
    params: params.json
run:
  command: "{python} fake.py {action} --params {params_file} --out {run_dir}"
  cwd: .
"""

PARAMS = {
    "version": 2,
    "fields": [
        {"key": "case", "label": "Case", "type": "choice", "default": "flow", "choices": list(CASES)},
        {"key": "accept", "label": "Accept input proposals", "type": "bool", "default": False},
        {"key": "message", "label": "Message", "type": "str", "default": "hello"},
    ],
}

PROMPTS = {
    "schema": 1,
    "settle_ms": SETTLE_MS,
    "unknown_ms": UNKNOWN_MS,
    "prompts": [
        {"id": "grid", "anchor": "default grid", "mode": "auto", "answer": "",
         "title": "Default grid", "help": "Answered with Enter."},
        {"id": "map", "anchor": "column mapping", "mode": "check",
         "auto_if": {"param": "accept", "answer": "y"},
         "title": "Column mapping", "help": "Check the proposed columns."},
        {"id": "face", "anchor": "Which set is the face?", "mode": "decision",
         "title": "Face set", "help": "Choose the set that is the face."},
    ],
}

SCRIPT = r'''
import argparse, json, os, sys, time
from pathlib import Path

GRID = %(grid)r
MAPPING = %(mapping)r
FACE = %(face)r
NOTE = %(note)r
REFUSAL = %(refusal)r
ADAPTER_ERROR = %(adapter_error)r


def ask(text):
    try:
        return input(text)
    except EOFError:
        return "<EOF>"


def evidence(prompt, folder):
    """A7: the evidence command - folder is <run_dir>/_evidence/<prompt>."""
    run = folder.parent.parent
    mode = (run / "evidence_mode.txt").read_text(encoding="utf-8").strip() if (run / "evidence_mode.txt").exists() else "ok"
    with open(run / "evidence_calls.log", "a", encoding="utf-8") as log:
        log.write(prompt + " " + mode + "\n")
    if mode == "slow":
        time.sleep(30)
    state = (run / "model" / "state.csv").read_text(encoding="utf-8").splitlines()[1]
    (folder / "k_table.csv").write_text("method,K\nward,3\nkmeans,4\n", encoding="utf-8")
    answer = {"tabs": [{"label": "K table", "files": ["k_table.csv"]},
                       {"label": "State", "files": [str(run / "model" / "state.csv")]}],
              "notes": ["state " + state]}
    (folder / "evidence.json").write_text(json.dumps(answer), encoding="utf-8")
    return 0


def review_loop(out):
    """A7: a decision that comes back after its non-terminal answers (k N,
    u), ends with a terminal one (<method> N, accept), then a confirmation
    (s / b = back to the review / q = quit)."""
    k, history, rounds = 3, [], 0
    (out / "model").mkdir(exist_ok=True)
    def state():
        (out / "model" / "state.csv").write_text("round,k\n%%d,%%d\n" %% (rounds + 1, k), encoding="utf-8")
    state()
    while True:
        undo = " / u = undo" if history else ""
        answer = ask("Model review (K = %%d): action? [k N = refit%%s / <method> N = adopt / accept]: " %% (k, undo))
        rounds += 1
        if answer.startswith("k ") and answer[2:].isdigit():
            history.append(k)
            k = int(answer[2:])
            print("fake: refit with K = %%d" %% k, flush=True)
            state()
            continue
        if answer == "u" and history:
            k = history.pop()
            print("fake: undo to K = %%d" %% k, flush=True)
            state()
            continue
        parts = answer.split()
        if answer == "accept" or (len(parts) == 2 and parts[0] in ("ward", "kmeans") and parts[1].isdigit()):
            if len(parts) == 2:
                k = int(parts[1])
            confirm = ask("Save this model (K = %%d)? [s = save / b = back to the review / q = quit]: " %% k)
            if confirm == "s":
                break
            if confirm == "q":
                (out / "adapter_cancelled.txt").write_text("Stopped at the confirmation.", encoding="utf-8")
                return 1
            print("fake: back to the review", flush=True)
            continue
        print("fake: unusable answer " + repr(answer), flush=True)
    (out / "answers.json").write_text(json.dumps({"k": k, "rounds": rounds}), encoding="utf-8")
    (out / "outputs.json").write_text(json.dumps({"answers": ["answers.json"]}), encoding="utf-8")
    print("fake: saved K = %%d" %% k, flush=True)
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action")
    parser.add_argument("--params")
    parser.add_argument("--out")
    parser.add_argument("--prompt")
    args = parser.parse_args()
    if args.action == "evidence":
        return evidence(args.prompt, Path(args.out))
    params = json.loads(Path(args.params).read_text(encoding="utf-8"))
    out = Path(args.out)
    case = params.get("case", "flow")
    print("fake: start %%s (%%s)" %% (args.action, case), flush=True)
    if case == "quiet":
        print("fake: nothing to ask", flush=True)
        return 0
    if case == "refuse":
        print(REFUSAL, file=sys.stderr, flush=True)
        return 1
    if case == "adapter_error":
        (out / "adapter_error.txt").write_text(ADAPTER_ERROR, encoding="utf-8")
        print("fake: see adapter_error.txt", file=sys.stderr, flush=True)
        return 1
    if case == "crash":
        raise RuntimeError("fake: injected crash")
    if case == "engine_cancel":
        answer = ask(FACE)
        (out / "adapter_cancelled.txt").write_text("Stopped by the operator (" + answer + ").", encoding="utf-8")
        return 1
    if case == "wait":
        answer = ask(FACE)
        print("fake: got " + answer, flush=True)
        return 0
    if case == "ask_then_exit":
        # asks, never reads: ends when the test drops a file 'go' in the run folder
        sys.stdout.write(FACE)
        sys.stdout.flush()
        deadline = time.time() + 60
        while not (out / "go").exists() and time.time() < deadline:
            time.sleep(0.02)
        os._exit(0)
    if case == "chunks":
        sys.stdout.write("Proceed with the def")
        sys.stdout.flush()
        time.sleep(0.02)
        answer = ask("ault grid (2.0 m)? [Y/n] ")
        (out / "answers.json").write_text(json.dumps({"grid": answer}), encoding="utf-8")
        (out / "outputs.json").write_text(json.dumps({"answers": ["answers.json"]}), encoding="utf-8")
        return 0
    if case == "review_loop":
        return review_loop(out)
    if case == "mixed_stderr":
        # the engine's UTF-8 line, then a line a native tool writes in cp1252
        print("engine: cannot read C:/donn\u00e9es/scan \u2014 2.0 \u00b0", file=sys.stderr, flush=True)
        sys.stderr.buffer.write("tool: Datei Gr\u00f6\u00dfe ung\u00fcltig\r\n".encode("cp1252"))
        sys.stderr.buffer.flush()
        return 1
    if case == "reask":
        # rejects every answer but "y" and asks again
        while ask(GRID) != "y":
            print("fake: please answer y", flush=True)
        print("fake: got y", flush=True)
        return 0
    if case == "split_prompt":
        # the question in two writes: its second half when the test drops "go"
        sys.stdout.write("Which set is the face?")
        sys.stdout.flush()
        deadline = time.time() + 60
        while not (out / "go").exists() and time.time() < deadline:
            time.sleep(0.02)
        print("fake: got " + ask(" [1/2/3] "), flush=True)
        return 0
    if case == "goes_on":
        sys.stdout.write("Working... ")
        sys.stdout.flush()
        time.sleep(1.5)
        print("done", flush=True)
        return 0
    # case "flow"
    print("fake: caf\u00e9 \u2014 \u0394 \u00b0", flush=True)
    print("fake: a note on stderr", file=sys.stderr, flush=True)
    for i in range(1, 4):
        print("\rcount %%d/3" %% i, end="", flush=True)
    print(flush=True)
    answers = {
        "grid": ask(GRID),
        "mapping": ask(MAPPING),
        "face": ask(FACE),
        "note": ask(NOTE),
        "env": [os.environ.get("PYTHONIOENCODING"), os.environ.get("PYTHONUNBUFFERED")],
    }
    (out / "answers.json").write_text(json.dumps(answers, ensure_ascii=False), encoding="utf-8")
    (out / "outputs.json").write_text(json.dumps({"answers": ["answers.json"]}), encoding="utf-8")
    print("fake: done", flush=True)
    return 0


sys.exit(main())
''' % {"grid": GRID, "mapping": MAPPING, "face": FACE, "note": NOTE, "refusal": REFUSAL,
       "adapter_error": ADAPTER_ERROR}


def write_driven_engine(root: Path, *, prompts: dict | None = None) -> Path:
    """Write the fake engine under ``<root>/engines/fake``; return its folder."""
    folder = Path(root) / "engines" / ENGINE_ID
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "engine.yaml").write_text(MANIFEST, encoding="utf-8")
    (folder / "params.json").write_text(json.dumps(PARAMS, indent=2), encoding="utf-8")
    (folder / "prompts_ask.json").write_text(
        json.dumps(PROMPTS if prompts is None else prompts, indent=2), encoding="utf-8"
    )
    (folder / "fake.py").write_text(SCRIPT, encoding="utf-8")
    return folder


def defaults(**over) -> dict:
    values = {field["key"]: field["default"] for field in PARAMS["fields"]}
    values.update(over)
    return values


#: A7: a prompts file with the panel's keys for the fake's review_loop case
PANEL_PROMPTS = {
    "schema": 1,
    "settle_ms": SETTLE_MS,
    "unknown_ms": UNKNOWN_MS,
    "prompts": [
        {"id": "grid", "anchor": "default grid", "mode": "auto", "answer": "", "title": "Default grid"},
        {"id": "review", "anchor": "Model review", "mode": "decision", "title": "Model review",
         "header": "K is now {k}", "header_regex": "Model review \\(K = (?P<k>\\d+)\\)",
         "answers": [
             {"label": "Refit with N", "template": "k {n}", "terminal": False,
              "fields": [{"key": "n", "label": "N", "type": "int", "min": 2, "max": 9}]},
             {"label": "Undo", "template": "u", "terminal": False, "enabled_when": "u = undo"},
             {"label": "Adopt", "template": "{method} {k}", "terminal": True,
              "fields": [{"key": "method", "label": "Method", "type": "choice", "choices": ["ward", "kmeans"]},
                         {"key": "k", "label": "K", "type": "int", "min": 2, "max": 9}]},
             {"label": "Accept", "template": "accept", "terminal": True}],
         "evidence": {"tables": ["model/*.csv"]},
         "evidence_command": "{python} fake.py evidence --params {params_file} --out {evidence_dir} --prompt {prompt_id}",
         "row_fill": [{"file": "k_table.csv", "answer": "Adopt", "map": {"method": "method", "K": "k"}}]},
        {"id": "confirm", "anchor": "Save this model", "mode": "decision", "title": "Save the model",
         "answers": [
             {"label": "Save", "template": "s", "terminal": True},
             {"label": "Back to the review", "template": "b", "terminal": True},
             {"label": "Quit", "template": "q", "terminal": True}]},
    ],
}
