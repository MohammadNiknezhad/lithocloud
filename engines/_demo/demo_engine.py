"""Demo engine - dev only, zero science.

Sleeps, prints progress lines, writes a small CSV, and demonstrates the
outputs.json contract the shell registers artifacts from. Its 'results'
action writes one file of each kind the Results view shows (A9); 'progress'
writes a progress file (A8); 'fields' echoes record rows and number tuples
(A10); 'check' runs like 'run' after the engine's own check, whose
'preflight' and 'import' commands are here too (A11); 'ask' asks four
questions a driven run answers in the studio (A6); 'live' keeps a live file
of the results written so far (A14). Stdlib only: this file must run under
any Python the studio hands it.

Called by the studio as (see engine.yaml):

    python demo_engine.py run --params <params.json> --out <run_dir> --previous=<file|empty>
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import struct
import sys
import time
import zlib
from pathlib import Path


def load_params(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def write_outputs(run_dir: Path, mapping: dict) -> None:
    """The contract (decided 2026-08-27): <run_dir>/outputs.json maps each
    declared output key to the files produced for it, relative to run_dir."""
    with open(run_dir / "outputs.json", "w", encoding="utf-8") as handle:
        json.dump(mapping, handle, indent=2)


def action_run(run_dir: Path, params: dict, previous: str) -> int:
    seconds = float(params.get("seconds", 3.0))
    steps = int(params.get("steps", 6))
    rows = int(params.get("rows", 20))
    mode = params.get("mode", "normal")
    message = params.get("message", "")

    print("demo: {0}".format(message), flush=True)
    if previous:
        print("demo: continuing from {0}".format(previous), flush=True)

    crash_at = steps // 2 if mode == "crash" else -1
    for step in range(1, steps + 1):
        time.sleep(seconds / steps)
        print("progress {0}/{1}".format(step, steps), flush=True)
        if step == crash_at:
            print("demo: injected crash (mode=crash)", file=sys.stderr, flush=True)
            return 3  # no outputs.json, no artifact - the shell must survive

    csv_path = run_dir / "stats.csv"
    with open(csv_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("# {0}\n".format(message))
        handle.write("row,value\n")
        for row in range(rows):
            handle.write("{0},{1}\n".format(row, row * row))

    write_outputs(run_dir, {"stats": ["stats.csv"]})
    print("demo: wrote {0} rows".format(rows), flush=True)
    return 0


#: the demo's questions, in the order 'ask' asks them (prompts_ask.json names
#: the first three; the fourth is one no entry knows)
ASK_GRID = "Proceed with the default grid (2.0 m)? [Y/n] "
ASK_MAPPING = "Accept the proposed column mapping x, y, z -> E, N, Z? [y/n] "
ASK_FACE = "Which set is the face? [1/2/3] "
ASK_NOTE = "Type a short note and press Enter: "
# amendment A7 (2026-11-26): the questions of the prompt panel
ASK_SPACING = "Set 2: use the proposed spacing 0.25 m? [Enter = yes / or a value in m]: "
ASK_RADIUS = "Point radius in m (a number > 0): "
ASK_REVIEW = "Model review (K = {k}): action? [k N = refit / m i,j = merge{undo} / <method> N = adopt / accept]: "
ASK_CONFIRM = "Save this model ({method}, K = {k})? [s = save / b = back to the review / q = quit]: "
NO_CONSOLE = "(no console attached)"
METHODS = ("ward", "kmeans")
ASK_REFUSAL = (
    "demo: refused - mode 'refuse' stops before the first question:\n"
    "    nothing is written and the run ends with exit code 1.\n"
    "    Choose mode 'normal' to answer the questions."
)


def _ask(question: str) -> str:
    try:
        return input(question)
    except EOFError:
        # No console attached (e.g. launched non-interactively in a test):
        # behave deterministically instead of hanging.
        return NO_CONSOLE


def _model_files(run_dir: Path, method: str, k: int, rounds: int) -> None:
    """The evidence the model review shows: two figures, a summary table and
    the state the evidence command reads (the same files in a console)."""
    model = run_dir / "model"
    model.mkdir(exist_ok=True)
    write_png(model / "criteria.png", 160, 100, bars_pixel([k, 9 - k, 4, 6, 3][: max(2, k)], 160, 100))
    write_png(model / "stereonet.png", 100, 100, gradient_pixel(100, 100))
    with open(model / "summary.csv", "w", encoding="utf-8") as handle:
        handle.write("round,method,K\n{0},{1},{2}\n".format(rounds + 1, method, k))
    with open(model / "state.json", "w", encoding="utf-8") as handle:
        json.dump({"round": rounds + 1, "method": method, "k": k}, handle)


def _review(run_dir: Path) -> tuple[str, list, int]:
    """A decision that comes back after its non-terminal answers (k N, m i,j,
    u) and ends with a terminal one (<method> N, accept) and its
    confirmation, where 'b' goes back to the review. Returns (the model,
    every answer given, the exit code - 1 for q)."""
    method, k, history, given, rounds = "ward", 3, [], [], 0
    _model_files(run_dir, method, k, rounds)
    while True:
        answer = _ask(ASK_REVIEW.format(k=k, undo=" / u = undo" if history else ""))
        given.append(answer)
        rounds += 1
        if answer == NO_CONSOLE:
            break
        parts = answer.split()
        if len(parts) == 2 and parts[0] == "k" and parts[1].isdigit():
            history.append((method, k))
            k = int(parts[1])
            print("demo: refit with K = {0}".format(k), flush=True)
            _model_files(run_dir, method, k, rounds)
            continue
        if len(parts) == 2 and parts[0] == "m":
            ids = [item for item in parts[1].split(",") if item.isdigit()]
            if len(set(ids)) >= 2:
                history.append((method, k))
                k = max(2, k - (len(set(ids)) - 1))
                print("demo: merged sets {0} - K = {1}".format(",".join(ids), k), flush=True)
                _model_files(run_dir, method, k, rounds)
                continue
        if answer == "u" and history:
            method, k = history.pop()
            print("demo: undo - K = {0}".format(k), flush=True)
            _model_files(run_dir, method, k, rounds)
            continue
        if answer == "accept" or (len(parts) == 2 and parts[0] in METHODS and parts[1].isdigit()):
            if len(parts) == 2:
                method, k = parts[0], int(parts[1])
            print("demo: the model to save - {0}, K = {1}".format(method, k), flush=True)
            confirm = _ask(ASK_CONFIRM.format(method=method, k=k))
            given.append(confirm)
            if confirm == "s":
                break
            if confirm == "q":
                with open(run_dir / "adapter_cancelled.txt", "w", encoding="utf-8") as handle:
                    handle.write("The operator quit at the confirmation.\n")
                return "{0} {1}".format(method, k), given, 1
            print("demo: back to the review", flush=True)
            continue
        print("demo: unusable answer {0!r} - try again".format(answer), flush=True)
    return "{0} {1}".format(method, k), given, 0


def action_evidence(out: Path, prompt: str) -> int:
    """The evidence command of the model review (A7): <out> is
    <run_dir>/_evidence/<prompt>; it writes a small K table and evidence.json
    (a tab of the two figures, the table) - only in its own folder."""
    run_dir = out.parent.parent
    with open(run_dir / "model" / "state.json", "r", encoding="utf-8") as handle:
        state = json.load(handle)
    k = state["k"]
    rows = [("ward", k, 0.41), ("kmeans", k, 0.37), ("ward", k + 1, 0.52), ("kmeans", k + 1, 0.33)]
    with open(out / "k_table.csv", "w", encoding="utf-8") as handle:
        handle.write("method,K,score\n")
        for method, kk, score in rows:
            handle.write("{0},{1},{2}\n".format(method, kk, score))
    answer = {
        "tabs": [
            {"label": "Model figures", "files": [str(run_dir / "model" / "criteria.png"),
                                                 str(run_dir / "model" / "stereonet.png")]},
            {"label": "K table", "files": ["k_table.csv"]},
        ],
        "notes": ["Round {0}: the model shown is {1}, K = {2}.".format(state["round"], state["method"], k)],
    }
    with open(out / "evidence.json", "w", encoding="utf-8") as handle:
        json.dump(answer, handle, indent=2)
    print("demo (evidence): {0} rows for {1}".format(len(rows), prompt), flush=True)
    return 0


def action_ask(run_dir: Path, params: dict, previous: str) -> int:
    """Interactive: real input() questions, as the wrapped pipelines have.

    Run driven (A6, prompts_ask.json), the studio answers the first question
    by itself, the second by itself when 'accept_mapping' is ticked, and
    shows the others in its Question tab: with the prompt panel (A7) a check
    with a header, a proposal and a typed value (spacing), a question whose
    bad answer would crash the engine (radius: only a typed number can be
    sent), the V10 decision (face), a model review that comes back after its
    non-terminal answers, with evidence and a confirmation where 'b' goes
    back to the review, and a question no entry knows (the note). In a
    console window (Settings) all of them are typed there. It also
    prints a non-ASCII line, writes a line to stderr and redraws a counter
    with "\r" (as a real engine does: print(..., end="\r")); mode 'refuse'
    stops before the questions with a message on stderr and exit code 1.
    """
    print("demo (interactive): {0}".format(params.get("message", "")), flush=True)
    print("demo: caf\u00e9 \u2014 a non-ASCII line (\u00b0, \u0394)", flush=True)
    print("demo: a note on stderr - not an error", file=sys.stderr, flush=True)
    if params.get("mode") == "refuse":
        print(ASK_REFUSAL, file=sys.stderr, flush=True)
        return 1
    for step in range(1, 6):
        print("  counting {0}/5".format(step), end="\r", flush=True)
        time.sleep(0.05)
    print(flush=True)

    grid = _ask(ASK_GRID)
    mapping = _ask(ASK_MAPPING)
    spacing = _ask(ASK_SPACING)
    while spacing not in ("", NO_CONSOLE):           # guarded: a bad value is asked again
        try:
            if float(spacing) > 0:
                break
        except ValueError:
            pass
        print("demo: not a spacing - try again", flush=True)
        spacing = _ask(ASK_SPACING)
    radius = _ask(ASK_RADIUS)
    # NOT guarded, as some real engine questions are: anything but a number
    # ends the run with a traceback (the panel's typed field prevents it)
    radius_m = 0.5 if radius == NO_CONSOLE else float(radius)
    face = _ask(ASK_FACE)
    model, review, code = _review(run_dir)
    if code:
        return code
    note = _ask(ASK_NOTE)

    with open(run_dir / "note.txt", "w", encoding="utf-8") as handle:
        handle.write(note + "\n")
    with open(run_dir / "answers.txt", "w", encoding="utf-8") as handle:
        handle.write(
            "grid: {0}\nmapping: {1}\nspacing: {2}\nradius: {3}\nface: {4}\nreview: {5}\nmodel: {6}\n"
            "note: {7}\n".format(grid, mapping, spacing, radius_m, face, " | ".join(review), model, note)
        )

    write_outputs(run_dir, {"note": ["note.txt"], "answers": ["answers.txt"]})
    print("demo: note saved", flush=True)
    return 0


# --------------------------------------------------------------------------- #
# 'results' (amendment A9, 2026-11-24): one of every kind of file the studio's
# Results view handles, so each viewer can be tried without a real engine.
# --------------------------------------------------------------------------- #


def write_png(path: Path, width: int, height: int, pixel) -> None:
    """A truecolour PNG from pixel(x, y) -> (r, g, b), with the stdlib only."""
    rows = []
    for y in range(height):
        row = bytearray(b"\x00")  # filter type 0 for this scanline
        for x in range(width):
            row.extend(pixel(x, y))
        rows.append(bytes(row))

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    data = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(b"".join(rows), 9))
        + chunk(b"IEND", b"")
    )
    path.write_bytes(data)


def bars_pixel(values: list, width: int, height: int):
    margin = 24
    top = max(values) or 1
    slot = (width - 2 * margin) / max(len(values), 1)

    def pixel(x: int, y: int):
        if x < margin or x >= width - margin or y < margin or y >= height - margin:
            return (255, 255, 255)
        if y == height - margin - 1 or x == margin:
            return (60, 60, 60)  # axes
        index = int((x - margin) / slot)
        inside = (x - margin) - index * slot
        if index >= len(values) or inside < slot * 0.15 or inside > slot * 0.85:
            return (255, 255, 255)
        bar_top = height - margin - 1 - (height - 2 * margin - 1) * values[index] / top
        return (70, 110, 170) if y >= bar_top else (255, 255, 255)

    return pixel


def gradient_pixel(width: int, height: int):
    def pixel(x: int, y: int):
        return (int(255 * x / (width - 1)), int(255 * y / (height - 1)), 160)

    return pixel


def action_results(run_dir: Path, params: dict, previous: str) -> int:
    rows = int(params.get("rows", 20))
    message = params.get("message", "")
    values = [row * row for row in range(rows)]
    print("demo (results): {0}".format(message), flush=True)

    for folder in ("figures", "table", "record", "cloud", "model"):
        (run_dir / folder).mkdir(exist_ok=True)

    write_png(run_dir / "figures" / "bars.png", 480, 320, bars_pixel(values, 480, 320))
    write_png(run_dir / "figures" / "gradient.png", 320, 200, gradient_pixel(320, 200))
    print("progress 1/4 figures", flush=True)

    with open(run_dir / "table" / "values.csv", "w", encoding="utf-8", newline="\n") as handle:
        handle.write("row,value,label\n")
        for row, value in enumerate(values):
            handle.write('{0},{1},"bar {0}, {2}"\n'.format(row, value, "odd" if row % 2 else "even"))
    with open(run_dir / "table" / "long.csv", "w", encoding="utf-8", newline="\n") as handle:
        handle.write("i\ti_squared\n")
        for row in range(6000):
            handle.write("{0}\t{1}\n".format(row, row * row))
    (run_dir / "table" / "empty.csv").write_bytes(b"")
    print("progress 2/4 tables", flush=True)

    # written as text, so the viewer can show 1.10 exactly as the file has it
    summary = (
        "{\n"
        '  "engine": "demo",\n'
        '  "message": ' + json.dumps(message) + ",\n"
        '  "rows": ' + str(rows) + ",\n"
        '  "ratio": 1.10,\n'
        '  "ok": true,\n'
        '  "missing": null,\n'
        '  "values": ' + json.dumps(values) + ",\n"
        '  "nested": {"level": 1, "inner": {"level": 2, "items": ["a", "b"]}}\n'
        "}\n"
    )
    (run_dir / "record" / "summary.json").write_text(summary, encoding="utf-8")
    with open(run_dir / "record" / "events.jsonl", "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps({"event": "start", "rows": rows}) + "\n")
        handle.write(json.dumps({"event": "figures", "files": 2}) + "\n")
        handle.write("this line is not JSON\n")
        handle.write(json.dumps({"event": "end", "ok": True}) + "\n")
    (run_dir / "record" / "readme.md").write_text(
        "# Demo results\n\nWritten by the demo engine's *results* action.\n"
        "Markdown is shown as plain text.\n",
        encoding="utf-8",
    )
    print("progress 3/4 records", flush=True)

    with open(run_dir / "cloud" / "points.xyz", "w", encoding="utf-8", newline="\n") as handle:
        for i in range(200):
            handle.write("{0:.3f} {1:.3f} {2:.3f}\n".format(i % 20 * 0.1, i // 20 * 0.1, 0.01 * (i % 7)))
    (run_dir / "model" / "demo_model.bin").write_bytes(b"DEMO" + bytes(range(256)))
    print("progress 4/4 cloud and model", flush=True)

    # 'extra' is declared optional and deliberately not written: no warning
    write_outputs(run_dir, {
        "figures": ["figures/bars.png", "figures/gradient.png"],
        "table": ["table/values.csv", "table/long.csv", "table/empty.csv"],
        "record": ["record/summary.json", "record/events.jsonl", "record/readme.md"],
        "cloud": ["cloud/points.xyz"],
        "model": ["model/demo_model.bin"],
    })
    print("demo: wrote sample results", flush=True)
    return 0


# --------------------------------------------------------------------------- #
# 'progress' (amendment A8, 2026-11-24): a status file the studio polls.
# --------------------------------------------------------------------------- #


def write_status(path: Path, record: dict) -> None:
    """Replace the whole file at once (temp file + os.replace). On Windows a
    reader holding the file makes os.replace fail for a moment: retry a few
    times, then skip this write - the next one brings the file up to date."""
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(record, handle)
    for _attempt in range(10):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.02)
    try:
        os.unlink(tmp)
    except OSError:
        pass


def action_progress(run_dir: Path, params: dict, previous: str) -> int:
    seconds = float(params.get("seconds", 8.0))
    folder = run_dir / "progress"
    folder.mkdir(exist_ok=True)
    path = folder / "status.json"
    started = time.monotonic()

    def status(state, stage, task=None, method=None, fraction=None, done=None, total=None, detail=None,
               k=None, k_index=None, k_total=None):
        write_status(path, {
            "schema": "demo-progress-1",
            "state": state,
            "stage": stage,
            "task": task,
            "method": method,
            "K": k,
            "k_index": k_index,
            "k_total": k_total,
            "fraction": fraction,
            "done": done,
            "total": total,
            "detail": detail,
            "elapsed_s": round(time.monotonic() - started, 1),
            "updated": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        })

    status("running", "prepare", "reading the settings", fraction=0.0, done=0, total=1)
    print("demo (progress): prepare", flush=True)
    time.sleep(seconds * 0.1)

    rows = 20
    for done in range(rows + 1):
        status("running", "count", "counting rows", fraction=done / rows, done=done, total=rows,
               detail="row {0} of {1}".format(done, rows))
        time.sleep(seconds * 0.4 / rows)
    print("demo (progress): counted {0} rows".format(rows), flush=True)

    starts = 12
    plan = (2, 3, 4, 5)                          # the K values searched, three starts each
    for start in range(1, starts + 1):
        index = (start - 1) * len(plan) // starts
        status("running", "search", "searching", method="multi-start", fraction=None, done=start,
               total=None, detail="start {0} of max 50".format(start),
               k=plan[index], k_index=index + 1, k_total=len(plan))
        time.sleep(seconds * 0.4 / starts)
    print("demo (progress): search done after {0} starts".format(starts), flush=True)

    status("running", "write", "writing the summary", fraction=0.5, done=1, total=2)
    summary = run_dir / "summary.csv"
    with open(summary, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("stage,steps\nprepare,1\ncount,{0}\nsearch,{1}\nwrite,1\n".format(rows, starts))
    time.sleep(seconds * 0.1)
    write_outputs(run_dir, {"summary": ["summary.csv"]})
    status("finished", "write", "writing the summary", fraction=1.0, done=2, total=2)
    print("demo (progress): finished", flush=True)
    return 0


LIVE_FILE = "outputs.live.json"


def write_live(run_dir: Path, mapping: dict) -> None:
    """A14: the live file - the results written so far, in outputs.json's
    shape - written whole and replaced in one step. The studio reads it while
    the run goes on: on Windows its read makes os.replace fail for a moment,
    so the write retries as the status file's does (write_status)."""
    write_status(run_dir / LIVE_FILE, mapping)


def action_live(run_dir: Path, params: dict, previous: str) -> int:
    """A14: a figure, then a table, then the figure drawn again (same
    size), with pauses, the live file kept up to date; 'end' = 'fail' ends
    with exit code 1 and no outputs.json."""
    pause = max(0.0, float(params.get("pause_s", 4.0)))
    bars = [3, 7, 4, 8, 5]
    live: dict = {}

    write_png(run_dir / "figure.png", 320, 200, bars_pixel(bars, 320, 200))
    live["figure"] = ["figure.png"]
    write_live(run_dir, live)
    print("demo (live): figure written", flush=True)
    time.sleep(pause)

    with open(run_dir / "table.csv", "w", encoding="utf-8", newline="\n") as handle:
        handle.write("bar,height\n")
        for index, value in enumerate(bars, 1):
            handle.write("{0},{1}\n".format(index, value))
    live["table"] = ["table.csv"]
    write_live(run_dir, live)
    print("demo (live): table written", flush=True)
    time.sleep(pause)

    write_png(run_dir / "figure.png", 320, 200, bars_pixel(list(reversed(bars)), 320, 200))
    write_live(run_dir, live)
    print("demo (live): figure drawn again", flush=True)
    time.sleep(pause)

    if params.get("end") == "fail":
        print("demo (live): ending with a failure, as asked ('How it ends' = Failure)", file=sys.stderr,
              flush=True)
        return 1
    write_outputs(run_dir, live)
    print("demo (live): finished", flush=True)
    return 0


def action_fields(run_dir: Path, params: dict, previous: str) -> int:
    """A10: echo the record rows and the number tuples as received."""
    received = {key: params.get(key) for key in ("sets", "point", "face")}
    with open(run_dir / "fields.json", "w", encoding="utf-8") as handle:
        json.dump(received, handle, indent=2)
    print("demo (fields): {0} row(s), point {1}, face {2}".format(
        len(received["sets"] or []), received["point"], received["face"]), flush=True)
    write_outputs(run_dir, {"received": ["fields.json"]})
    return 0


# --------------------------------------------------------------------------- #
# A11 (2026-11-25): the engine's own check before a run and its reader of a
# config file. The studio runs these itself, each in a fresh folder (--out),
# and reads back preflight.json / import.json; they always exit 0 once that
# file is written - an error is said inside it. Printed text stays ASCII: a
# piped stdout on Windows is not UTF-8.
# --------------------------------------------------------------------------- #

CONFIG_NAME = "demo_config.json"


def write_answer(out: Path, name: str, data: dict) -> None:
    with open(out / name, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)


def preflight(out: Path, params: dict) -> int:
    """The demo's check, depending on the form: errors, warnings (with and
    without a fix), notes, and the config a run would get."""
    errors, warnings = [], []
    message = params.get("message", "")
    rows, steps, seconds = int(params["rows"]), int(params["steps"]), float(params["seconds"])
    if not message.strip():
        errors.append("Message is empty - the first line of stats.csv needs it.")
    if params.get("mode") == "crash":
        errors.append("Mode 'crash' stops the run halfway on purpose:\n"
                      "    no outputs.json is written and nothing registers.\n"
                      "    Choose another preset to run this action.")
    if rows > 1000:
        warnings.append({"text": "stats.csv would have {0} rows; the grid shows the first ones.".format(rows),
                         "fix": {"label": "Use 1000 rows", "set": {"rows": 1000}}})
    if steps > 100:
        # an engine's fix the form refuses: the studio shows it "not offered"
        warnings.append({"text": "{0} progress lines would flood the log.".format(steps),
                         "fix": {"label": "Print none", "set": {"steps": 0}}})
    if seconds > 10:
        warnings.append({"text": "The run would sleep {0:g} s; the demo usually takes 3 s.".format(seconds)})
    config = {
        "demo_config": 1,
        "message": message,
        "rows": rows,
        "steps": steps,
        "seconds": seconds,
        "mode": params.get("mode", "normal"),
        "note": "D\u00e9mo \u2013 \u00fcn\u00efcode \u2713 (written as UTF-8, exported byte for byte)",
    }
    with open(out / CONFIG_NAME, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(config, handle, indent=4, ensure_ascii=False)
        handle.write("\n")
    write_answer(out, "preflight.json", {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "notes": ["Would write {0} rows in {1:g} s, {2} progress lines.".format(rows, seconds, steps)],
        "config_file": CONFIG_NAME,
    })
    print("demo (preflight): {0} error(s), {1} warning(s)".format(len(errors), len(warnings)), flush=True)
    return 0


def import_config(out: Path, json_file: str) -> int:
    """Read a demo config (as Preview config exports it) back into form
    values; refuse anything else with a message."""
    name = Path(json_file).name
    try:
        with open(json_file, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        write_answer(out, "import.json", {"error": "{0} is not a JSON file the demo can read:\n    {1}".format(
            name, exc)})
        return 0
    if not isinstance(data, dict) or data.get("demo_config") != 1:
        write_answer(out, "import.json", {"error": "{0} is not a demo config - it has no \"demo_config\": 1.\n"
                                                    "Export one with Preview config first.".format(name)})
        return 0
    values = {key: data[key] for key in ("message", "rows", "steps", "seconds") if key in data}
    write_answer(out, "import.json", {"values": values, "notes": [
        "Read {0} values from {1}.".format(len(values), name),
        "'mode' is not read from a config file; it keeps its default.",
    ]})
    print("demo (import): {0} value(s)".format(len(values)), flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=["run", "ask", "results", "progress", "fields", "check", "preflight", "import", "evidence",
                 "live"],
    )
    parser.add_argument("--params", default="")
    parser.add_argument("--json", default="")
    parser.add_argument("--out", required=True)
    parser.add_argument("--previous", default="")
    parser.add_argument("--prompt", default="")
    args = parser.parse_args(argv)

    run_dir = Path(args.out)
    if args.action == "import":
        return import_config(run_dir, args.json)
    if args.action == "evidence":
        return action_evidence(run_dir, args.prompt)
    if not args.params:
        parser.error("--params is required for {0}".format(args.action))
    params = load_params(args.params)

    if args.action == "preflight":
        return preflight(run_dir, params)
    if args.action in ("run", "check"):
        return action_run(run_dir, params, args.previous)
    if args.action == "results":
        return action_results(run_dir, params, args.previous)
    if args.action == "progress":
        return action_progress(run_dir, params, args.previous)
    if args.action == "fields":
        return action_fields(run_dir, params, args.previous)
    if args.action == "live":
        return action_live(run_dir, params, args.previous)
    return action_ask(run_dir, params, args.previous)


if __name__ == "__main__":
    sys.exit(main())
