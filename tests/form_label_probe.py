"""Helper for test_ui_form_labels.py - NOT a test module (pytest does not collect it).

    python tests/form_label_probe.py <scale> <work_dir> [--control]

Runs in its OWN process because QT_SCALE_FACTOR is fixed when Qt starts: the
test calls it once per scale factor. Headless: the offscreen platform, pointed
at the real Windows fonts (QT_QPA_FONTDIR) with Segoe UI 9 - the default UI
font Mohammad sees. The offscreen platform's own fallback font is a fixed
12 px box font that never wrapped a label the way Segoe UI does, which is why
the first wrap test (2974740) passed while real labels were clipped (G3c).

Builds the REAL engine panel for every action with a params file of the
geohazard, ricp, tlsphoto and _demo engines, at panel widths 380, 480, 640 and
900 px, with every collapsed section expanded - plus a frozen form of long
labels (the pre-G3c geohazard ones, which clipped), so the risky case is
measured whatever the engines' labels say today - and prints one JSON object:
for each visible row label whether it is shorter than the text needs at its
width (QLabel's own heightForWidth), and whether the form needed a horizontal
scrollbar. QSettings goes to an INI file in work_dir, never the registry.

--control swaps the fixed row label for a plain word-wrapped QLabel - the
pre-G3c behaviour - so the test can prove the check still detects clipping.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

SCALE, WORK = sys.argv[1], Path(sys.argv[2])
CONTROL = "--control" in sys.argv[3:]
FONT_DIR = r"C:\Windows\Fonts"
os.environ["QT_QPA_PLATFORM"] = "offscreen"          # set here, in this process only
os.environ["QT_SCALE_FACTOR"] = SCALE
if os.path.isdir(FONT_DIR):
    os.environ["QT_QPA_FONTDIR"] = FONT_DIR

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "app"))

from PySide6.QtCore import QEvent, QSettings, Qt  # noqa: E402
from PySide6.QtGui import QFont, QFontInfo, QFontMetrics  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QScrollArea  # noqa: E402

from lithocloud.core import ParamSpec, discover_engines  # noqa: E402
from lithocloud.ui import param_form, settings  # noqa: E402

WORK.mkdir(parents=True, exist_ok=True)
_INI = str(WORK / "settings.ini")
settings._store = lambda: QSettings(_INI, QSettings.Format.IniFormat)

if CONTROL:
    class _PlainLabel(QLabel):          # what every row label was before G3c
        pass

    param_form._FormLabel = _PlainLabel

from lithocloud.ui.engine_panel import EnginePanel  # noqa: E402

WIDTHS = (380, 480, 640, 900)
ENGINES = ("geohazard", "ricp", "tlsphoto", "demo")

#: The pre-G3c geohazard labels (frozen): content that QFormLayout clipped
#: with plain word-wrapped labels. Kept so the check never depends on how
#: short the engines' own labels are today.
LONG_LABELS = (
    ("str", "Reference E N Z (or dx dy dz)"),
    ("bool", "Use the cloud's own normals (Nx, Ny, Nz) — signs are verified"),
    ("bool", "Method: Watson mixture"),
    ("bool", "Method: spherical K-means"),
    ("bool", "Method: Gaussian mixture (gmm)"),
    ("choice", "Joint sets: K mode"),
    ("bool", "Criterion: axial silhouette"),
    ("bool", "Criterion: elbow (kneedle)"),
    ("bool", "Criterion: Calinski-Harabasz (axial)"),
    ("bool", "Bootstrap stability — slow, doubles stage 03"),
    ("float", "Edges: min chain length (m)"),
    ("bool", "Wedge category: joint-joint"),
    ("bool", "Wedge category: unresolved-unresolved"),
    ("bool", "Also ask about exclusion at the set-role question (adds x = exclude)"),
    ("float", "Kinematics: friction angle (deg)"),
    ("float", "Facets: max undefined-normal fraction"),
    ("int", "Joint sets: K-means++ min restarts"),
    ("choice", "Joint sets: downstream source"),
    ("str", "Kinematics: declared joint families"),
    ("float", "Kinematics: wedge intersection tolerance (deg)"),
    ("bool", "Edges: suppress duplicate chains (NMS)"),
    ("bool", "Waiver: allow an unverified outward orientation"),
)
_DEFAULTS = {"str": "", "bool": False, "float": 1.0, "int": 1, "choice": "a"}
LONG_SPEC = ParamSpec.from_dict({"version": 1, "fields": [
    dict({"key": "f{0}".format(i), "label": label, "type": kind, "default": _DEFAULTS[kind]},
         **({"choices": ["a", "b"]} if kind == "choice" else {}))
    for i, (kind, label) in enumerate(LONG_LABELS)
]})

app = QApplication([])
app.setFont(QFont("Segoe UI", 9))
info = QFontInfo(app.font())
metrics = QFontMetrics(app.font())
engines = {e.id: e for e in discover_engines(REPO, include_private=True)[0]}


def settle() -> None:
    for _ in range(4):
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QApplication.processEvents()


result = {
    "scale": SCALE, "control": CONTROL, "font_family": info.family(),
    "line_px": metrics.height(), "forms": [], "labels": 0, "multi_line": 0,
    "clipped": [], "scrollbars": [],
}


def measure(where: str, form, scroll) -> None:
    result["forms"].append(where)
    if scroll.horizontalScrollBar().maximum() > 0:
        result["scrollbars"].append(where)
    for key in form.spec.keys:
        label = form.label_widget(key)
        if label is None or not label.isVisibleTo(form):
            continue
        need = QLabel.heightForWidth(label, label.width())   # the text's own need
        result["labels"] += 1
        result["multi_line"] += need > metrics.height() + 4
        if label.height() < need:
            result["clipped"].append(
                {"where": where, "key": key, "text": label.text(),
                 "width": label.width(), "height": label.height(), "needs": need})


for engine_id in ENGINES:
    engine = engines[engine_id]
    for index, action in enumerate(engine.actions):
        if not action.params:
            continue
        for width in WIDTHS:
            panel = EnginePanel()
            panel.set_engines([engine])
            panel._action_combo.setCurrentIndex(index)
            panel.resize(width, 1400)
            panel.show()
            settle()
            form = panel.form
            for box in form._sections.values():          # measure Advanced too
                if box is not None and box.isCheckable():
                    box.setChecked(True)
            settle()
            measure("{0}/{1}@{2}".format(engine_id, action.id, width), form,
                    panel.findChild(QScrollArea))
            panel.close()
            panel.deleteLater()
            settle()

for width in WIDTHS:                                     # the frozen long labels
    form = param_form.ParamForm(LONG_SPEC)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setWidget(form)
    scroll.resize(width, 1400)
    scroll.show()
    settle()
    measure("long-labels@{0}".format(width), form, scroll)
    scroll.close()
    scroll.deleteLater()
    settle()

print(json.dumps(result))
