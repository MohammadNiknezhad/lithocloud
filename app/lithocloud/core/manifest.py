"""Load, validate and discover engine manifests (``engine.yaml``).

The manifest is the **only** thing the shell knows about an engine
(docs/architecture.md section 5). Schema v1 is documented by the reference pair
in ``docs/examples/``::

    id: str                 # unique; must equal the engine folder name
    name: str
    version: str
    actions:
      - id: str
        label: str
        interactive: bool             # true -> runs attached to a console window
        inputs:  [{key, type, multiple?: bool, optional?: bool}]
        outputs: [{key, type, indexed?: bool, optional?: bool,
                   label?: str, caption?: str, first?: bool}]
                                      # label / caption / first and optional
                                      # outputs: amendment A9, 2026-11-24
        params: str                   # relative path to a params JSON (optional)
        presets: str                  # relative path to a presets JSON (optional,
                                      # needs params; amendment A4, 2026-11-09)
        progress: {file, schema, poll_ms?, fields, terminal, stages?}
                                      # optional: progress from a file the
                                      # engine writes (amendment A8,
                                      # 2026-11-24; core/progress.py)
        preflight: str                # optional command template: the
                                      # engine's own check before a run
        import_config: str            # optional command template: reads a
                                      # config file back into form values
                                      # (both amendment A11, 2026-11-25;
                                      # core/engine_check.py)
        prompts: str                  # optional, interactive actions only:
                                      # a prompts file relative to the
                                      # engine folder - the action runs
                                      # DRIVEN over pipes (amendment A6,
                                      # 2026-11-26; core/prompts.py)
        live_outputs: {file, poll_ms?}
                                      # optional, actions with outputs only:
                                      # the file a running engine keeps of
                                      # the results written so far - listed
                                      # live, never registered (amendment
                                      # A14, 2026-11-27; core/live_outputs.py)
    run:
      command: str          # template; see FIXED_PLACEHOLDERS
      cwd: str              # relative to the engine folder
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence, Union

import jsonschema
import yaml

from .live_outputs import LiveOutputsError, LiveOutputsSpec
from .progress import ProgressError, ProgressSpec

__all__ = [
    "ARTIFACT_TYPES",
    "COMMAND_KEYS",
    "JSON_FILE_PLACEHOLDER",
    "MANIFEST_NAME",
    "MAX_OUTPUT_LABEL",
    "MANIFEST_SCHEMA_VERSION",
    "PLACEHOLDER_RE",
    "Action",
    "Engine",
    "IOSpec",
    "ManifestError",
    "ManifestProblem",
    "RunSpec",
    "discover_engines",
    "find_engines",
    "load_manifest",
    "render_action_argv",
    "render_argv",
    "render_command",
    "template_placeholders",
]

_log = logging.getLogger(__name__)

MANIFEST_NAME = "engine.yaml"
MANIFEST_SCHEMA_VERSION = 1

#: Closed list of artifact types for v1 (docs/architecture.md section 4).
ARTIFACT_TYPES: tuple[str, ...] = (
    "pointcloud",
    "transform",
    "table",
    "figure",
    "map",
    "report",
    "model",
)

#: Placeholders the shell fills in ``run.command``, besides ``{input:<key>}``.
FIXED_PLACEHOLDERS: tuple[str, ...] = ("python", "action", "params_file", "run_dir")

PLACEHOLDER_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)(?::([A-Za-z0-9_.-]+))?\}")

#: Amendment A11 (2026-11-25): the per-action command templates the shell
#: runs itself - the engine's check before a run, and its reader of a config
#: file. Rendered like ``run.command``, in a fresh scratch ``{run_dir}``.
COMMAND_KEYS: tuple[str, ...] = ("preflight", "import_config")

#: A11: the extra placeholder of ``import_config`` - the file the operator
#: picked with Import...
JSON_FILE_PLACEHOLDER = "json_file"

#: Amendment A9 (2026-11-24): an output's ``label`` is a short name shown in
#: the result list instead of its key - one line, at most this many characters
#: (the ``caption`` carries the explanation).
MAX_OUTPUT_LABEL = 40

#: Keys of an output slot that only outputs may carry (A9).
_OUTPUT_ONLY_KEYS: tuple[str, ...] = ("indexed", "label", "caption", "first")

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")

PathLike = Union[str, Path]


class ManifestError(ValueError):
    """An ``engine.yaml`` is missing, unreadable or invalid."""


def _text(value: Any) -> Any:
    """A label or caption as shown: surrounding whitespace dropped (a YAML
    folded block ends in a newline). Anything but a string is returned as is,
    for the schema and :func:`_check_semantics` to refuse."""
    return value.strip() if isinstance(value, str) else value


# --------------------------------------------------------------------------- #
# JSON Schema - structural validation. Semantic rules are checked afterwards.
# --------------------------------------------------------------------------- #

_IO_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["key", "type"],
    "additionalProperties": False,
    "properties": {
        "key": {"type": "string", "minLength": 1},
        "type": {"type": "string", "enum": list(ARTIFACT_TYPES)},
        "multiple": {"type": "boolean"},
        "optional": {"type": "boolean"},
        # outputs only (2026-09-21): the engine may emit any number of
        # outputs.json keys '<key><n>' (registered_scan1, registered_scan2, ...)
        # and each registers as its own artifact.
        "indexed": {"type": "boolean"},
        # outputs only (A9, 2026-11-24): the texts the shell shows beside a
        # result - never interpreted - and whether it heads its run's list.
        # Non-empty, one-line and length rules are in _check_semantics, which
        # names the action and the output.
        "label": {"type": "string"},
        "caption": {"type": "string"},
        "first": {"type": "boolean"},
    },
}

ENGINE_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "LithoCloud engine manifest v1",
    "type": "object",
    "required": ["id", "name", "version", "actions", "run"],
    "additionalProperties": False,
    "properties": {
        "id": {"type": "string", "minLength": 1},
        "name": {"type": "string", "minLength": 1},
        "version": {"type": "string", "minLength": 1},
        "description": {"type": "string"},
        # A3 (2026-09-22): optional card icon, an SVG path relative to the
        # engine folder. Absent -> the shell draws a neutral fallback.
        "icon": {"type": "string", "minLength": 1},
        "actions": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["id", "label"],
                "additionalProperties": False,
                "properties": {
                    "id": {"type": "string", "minLength": 1},
                    "label": {"type": "string", "minLength": 1},
                    "description": {"type": "string"},
                    "interactive": {"type": "boolean"},
                    "inputs": {"type": "array", "items": _IO_SCHEMA},
                    "outputs": {"type": "array", "items": _IO_SCHEMA},
                    "params": {"type": "string", "minLength": 1},
                    # A4 (2026-11-09): optional presets file for the action's
                    # params, relative to the engine folder like 'params'.
                    "presets": {"type": "string", "minLength": 1},
                    # A8 (2026-11-24): progress from a file the engine
                    # writes; its rules are in core/progress.py, which names
                    # the action and the key in each refusal.
                    "progress": {"type": "object"},
                    # A11 (2026-11-25): command templates the shell runs
                    # before a run and to read a config file back; their
                    # placeholder rules are in _check_action_commands.
                    "preflight": {"type": "string", "minLength": 1},
                    "import_config": {"type": "string", "minLength": 1},
                    # A6 (2026-11-26): the prompts file of a driven action,
                    # relative to the engine folder; its contents are
                    # core/prompts.py's (read when the action runs driven).
                    "prompts": {"type": "string", "minLength": 1},
                    # A14 (2026-11-27): the live file of a running engine;
                    # its rules are in core/live_outputs.py, which names the
                    # key in each refusal.
                    "live_outputs": {"type": "object"},
                },
            },
        },
        "run": {
            "type": "object",
            "required": ["command"],
            "additionalProperties": False,
            "properties": {
                "command": {"type": "string", "minLength": 1},
                "cwd": {"type": "string"},
            },
        },
    },
}


# --------------------------------------------------------------------------- #
# Data model
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class IOSpec:
    """One declared input or output slot of an action."""

    key: str
    type: str
    multiple: bool = False
    #: input: the slot may stay empty. Output (A9, 2026-11-24): the engine may
    #: not write it, so a run without it gets no "declared output missing"
    #: warning.
    optional: bool = False
    #: outputs only: registers every outputs.json key '<key><n>' separately.
    indexed: bool = False
    #: outputs only (A9): short name shown instead of the key, or None.
    label: str | None = None
    #: outputs only (A9): how to read the result, shown with it, or None.
    caption: str | None = None
    #: outputs only (A9): list this result under its run's "Key results".
    first: bool = False

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "IOSpec":
        return cls(
            key=data["key"],
            type=data["type"],
            multiple=bool(data.get("multiple", False)),
            optional=bool(data.get("optional", False)),
            indexed=bool(data.get("indexed", False)),
            label=_text(data.get("label")),
            caption=_text(data.get("caption")),
            first=bool(data.get("first", False)),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"key": self.key, "type": self.type}
        if self.multiple:
            out["multiple"] = True
        if self.optional:
            out["optional"] = True
        if self.indexed:
            out["indexed"] = True
        if self.label is not None:
            out["label"] = self.label
        if self.caption is not None:
            out["caption"] = self.caption
        if self.first:
            out["first"] = True
        return out

    def matches(self, output_key: str) -> bool:
        """Whether an outputs.json key belongs to this slot."""
        if output_key == self.key:
            return not self.indexed
        if not self.indexed or not output_key.startswith(self.key):
            return False
        suffix = output_key[len(self.key):]
        # ASCII digits only, and a sane length: str.isdigit() also accepts
        # '\u00b2' and the like, which int() refuses (review REG-CORRECTNESS-8)
        return suffix.isascii() and suffix.isdigit() and len(suffix) <= 18


@dataclass(frozen=True)
class Action:
    """One runnable action of an engine (a geohazard stage, ricp's register...)."""

    id: str
    label: str
    interactive: bool = False
    inputs: tuple[IOSpec, ...] = ()
    outputs: tuple[IOSpec, ...] = ()
    params: str | None = None
    description: str = ""
    #: relative path of the action's presets JSON (amendment A4), or None
    presets: str | None = None
    #: the action's progress file (amendment A8), or None: no progress display
    progress: ProgressSpec | None = None
    #: A11: the command template of the engine's own check before a run, or
    #: None - Run starts the engine at once, as before
    preflight: str | None = None
    #: A11: the command template that reads a config file back into form
    #: values, or None - no Import... button
    import_config: str | None = None
    #: A6: the prompts file (relative to the engine folder) of an interactive
    #: action that runs DRIVEN over pipes, or None - a console window, as before
    prompts: str | None = None
    #: A14: the live file a running engine keeps of the results written so far,
    #: or None - results are listed only once the run has registered them
    live_outputs: LiveOutputsSpec | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Action":
        """Raises :class:`ProgressError` for a bad ``progress:`` block and
        :class:`LiveOutputsError` for a bad ``live_outputs:`` block
        (load_manifest names the file and the action)."""
        return cls(
            id=data["id"],
            label=data["label"],
            interactive=bool(data.get("interactive", False)),
            inputs=tuple(IOSpec.from_dict(item) for item in data.get("inputs", ())),
            outputs=tuple(IOSpec.from_dict(item) for item in data.get("outputs", ())),
            params=data.get("params"),
            description=data.get("description", ""),
            presets=data.get("presets"),
            progress=(
                ProgressSpec.from_dict(data["progress"]) if "progress" in data else None
            ),
            preflight=data.get("preflight"),
            import_config=data.get("import_config"),
            prompts=data.get("prompts"),
            live_outputs=(
                LiveOutputsSpec.from_dict(data["live_outputs"]) if "live_outputs" in data else None
            ),
        )

    def input(self, key: str) -> IOSpec:
        for item in self.inputs:
            if item.key == key:
                return item
        raise KeyError("action {0!r} has no input {1!r}".format(self.id, key))

    def output(self, key: str) -> IOSpec:
        for item in self.outputs:
            if item.key == key:
                return item
        raise KeyError("action {0!r} has no output {1!r}".format(self.id, key))


@dataclass(frozen=True)
class RunSpec:
    """How to launch the engine: a command template and a working directory."""

    command: str
    cwd: str = "."


@dataclass(frozen=True)
class Engine:
    """A validated ``engine.yaml`` plus where it was found."""

    id: str
    name: str
    version: str
    actions: tuple[Action, ...]
    run: RunSpec
    path: Path = field(default_factory=Path)
    manifest_path: Path = field(default_factory=Path)
    description: str = ""
    #: relative SVG path inside the engine folder, or None (A3)
    icon: str | None = None

    @property
    def icon_path(self) -> Path | None:
        """Absolute path of the card icon, or None when the manifest has none.

        Existence is NOT checked here - the shell falls back to a neutral
        icon when the file is missing or unreadable.
        """
        if not self.icon:
            return None
        return (self.path / self.icon).resolve()

    def action(self, action_id: str) -> Action:
        for item in self.actions:
            if item.id == action_id:
                return item
        known = ", ".join(a.id for a in self.actions)
        raise KeyError(
            "engine {0!r} has no action {1!r} (have: {2})".format(self.id, action_id, known)
        )

    @property
    def action_ids(self) -> tuple[str, ...]:
        return tuple(a.id for a in self.actions)

    def params_path(self, action: "Action | str") -> Path | None:
        """Absolute path of the action's params JSON, or ``None`` if it has none."""
        act = self.action(action) if isinstance(action, str) else action
        if not act.params:
            return None
        return (self.path / act.params).resolve()

    def presets_path(self, action: "Action | str") -> Path | None:
        """Absolute path of the action's presets JSON, or ``None`` if it has none
        (amendment A4). Validating the file against the params is
        :func:`lithocloud.core.presets.load_presets`'s job."""
        act = self.action(action) if isinstance(action, str) else action
        if not act.presets:
            return None
        return (self.path / act.presets).resolve()

    def prompts_path(self, action: "Action | str") -> Path | None:
        """Absolute path of the action's prompts file, or ``None`` if it has
        none (amendment A6). Validating it is
        :func:`lithocloud.core.prompts.load_prompts`'s job."""
        act = self.action(action) if isinstance(action, str) else action
        if not act.prompts:
            return None
        return (self.path / act.prompts).resolve()

    def working_dir(self) -> Path:
        """Absolute working directory for the subprocess (may be a sibling repo)."""
        return (self.path / self.run.cwd).resolve()


@dataclass(frozen=True)
class ManifestProblem:
    """A manifest that could not be loaded. Discovery reports it, never raises."""

    path: Path
    message: str

    def __str__(self) -> str:  # pragma: no cover - trivial
        return "{0}: {1}".format(self.path, self.message)


# --------------------------------------------------------------------------- #
# Loading
# --------------------------------------------------------------------------- #


def load_manifest(path: PathLike) -> Engine:
    """Load and fully validate one ``engine.yaml``.

    *path* may be the manifest file or the engine folder that contains it.
    Raises :class:`ManifestError` on anything that is not a valid v1 manifest.
    """
    path = Path(path)
    if path.is_dir():
        path = path / MANIFEST_NAME
    if not path.is_file():
        raise ManifestError("{0}: no such manifest file".format(path))

    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ManifestError("{0}: cannot read YAML - {1}".format(path, exc)) from exc

    if raw is None:
        raise ManifestError("{0}: manifest is empty".format(path))
    if not isinstance(raw, dict):
        raise ManifestError(
            "{0}: top level must be a mapping, got {1}".format(path, type(raw).__name__)
        )

    try:
        jsonschema.validate(raw, ENGINE_SCHEMA)
    except jsonschema.ValidationError as exc:
        where = "/".join(str(part) for part in exc.absolute_path) or "<root>"
        hint = ""
        if list(exc.absolute_path) == ["version"] and not isinstance(raw.get("version"), str):
            # 'version: 1.10' is a float in YAML and would round to 1.1, so the
            # schema insists on a string. Say so instead of just "not of type".
            hint = " - quote it, e.g. version: \"1.0.0\""
        hint += _slot_hint(raw, list(exc.absolute_path))
        raise ManifestError(
            "{0}: at {1}: {2}{3}".format(path, where, exc.message, hint)
        ) from exc

    actions: list[Action] = []
    for item in raw["actions"]:
        try:
            actions.append(Action.from_dict(item))
        except ProgressError as exc:
            raise ManifestError(
                "{0}: action {1!r}: progress: {2}".format(path, item.get("id"), exc)
            ) from exc
        except LiveOutputsError as exc:
            raise ManifestError(
                "{0}: action {1!r}: live_outputs: {2}".format(path, item.get("id"), exc)
            ) from exc

    engine = Engine(
        id=raw["id"],
        name=raw["name"],
        version=raw["version"],
        actions=tuple(actions),
        run=RunSpec(command=raw["run"]["command"], cwd=raw["run"].get("cwd", ".")),
        path=path.parent.resolve(),
        manifest_path=path.resolve(),
        description=raw.get("description", ""),
        icon=raw.get("icon"),
    )
    _check_semantics(engine, path)
    return engine


def _slot_hint(raw: Mapping[str, Any], where: list[Any]) -> str:
    """' (action 'run', output 'stats')' for a schema error inside an input or
    output slot, so the operator need not count list positions (A9)."""
    if len(where) < 4 or where[0] != "actions" or where[2] not in ("inputs", "outputs"):
        return ""
    try:
        action = raw["actions"][where[1]]
        slot = action[where[2]][where[3]]
    except (KeyError, IndexError, TypeError):
        return ""
    if not isinstance(action, Mapping) or not isinstance(slot, Mapping):
        return ""
    return " (action {0!r}, {1} {2!r})".format(
        action.get("id", "?"), where[2][:-1], slot.get("key", "?")
    )


def _check_output_texts(action: Action, slot: IOSpec, prefix: str) -> None:
    """Amendment A9: label and caption are non-empty strings, the label one
    line of at most MAX_OUTPUT_LABEL characters. The schema has already
    refused any other type."""
    where = prefix + "action {0!r}: output {1!r}: ".format(action.id, slot.key)
    for name in ("label", "caption"):
        value = getattr(slot, name)
        if value is not None and not value:
            raise ManifestError(
                where + "{0} must be a non-empty string (leave the key out for "
                "none)".format(name)
            )
    if slot.label is None:
        return
    # one line by every reading: \n, \r and U+2028 break a Qt label or tree
    # row; U+2029, U+0085, VT and FF (str.splitlines() splits on them too)
    # are refused with them (review MANIFEST-3)
    if len(slot.label.splitlines()) > 1:
        raise ManifestError(
            where + "label must be one line - it names the result in the list; "
            "put the explanation in 'caption'"
        )
    if len(slot.label) > MAX_OUTPUT_LABEL:
        raise ManifestError(
            where + "label is {0} characters long; at most {1} are allowed - put the "
            "explanation in 'caption'".format(len(slot.label), MAX_OUTPUT_LABEL)
        )


def _check_semantics(engine: Engine, path: Path) -> None:
    """Rules that JSON Schema cannot express."""
    prefix = "{0}: ".format(path)

    if not _ID_RE.match(engine.id):
        raise ManifestError(
            prefix
            + "id {0!r} must be lower-case letters, digits, '_' or '-'".format(engine.id)
        )

    if engine.icon is not None:
        icon = engine.icon.strip()
        icon_path = Path(icon)
        # Path.is_absolute() is False for '/x' on Windows (no drive); a leading
        # separator still leaves the engine folder, so reject it explicitly.
        rooted = icon_path.is_absolute() or icon[:1] in ("/", "\\")
        if not icon or rooted or ".." in icon_path.parts:
            raise ManifestError(
                prefix
                + "icon {0!r} must be a path relative to the engine folder, inside "
                "it (no absolute path, no '..')".format(engine.icon)
            )
        if icon_path.suffix.lower() != ".svg":
            raise ManifestError(
                prefix + "icon {0!r} must be an .svg file".format(engine.icon)
            )

    seen_actions: set[str] = set()
    for action in engine.actions:
        if not _ID_RE.match(action.id):
            raise ManifestError(
                prefix
                + "action id {0!r} must be lower-case letters, digits, '_' or '-'".format(
                    action.id
                )
            )
        if action.id in seen_actions:
            raise ManifestError(prefix + "duplicate action id {0!r}".format(action.id))
        seen_actions.add(action.id)

        if action.presets and not action.params:
            raise ManifestError(
                prefix
                + "action {0!r} declares presets but no params file - presets are "
                "values of the action's params".format(action.id)
            )

        for slot_name, slots in (("input", action.inputs), ("output", action.outputs)):
            seen_keys: set[str] = set()
            for slot in slots:
                if not _KEY_RE.match(slot.key):
                    raise ManifestError(
                        prefix
                        + "action {0!r}: bad {1} key {2!r}".format(
                            action.id, slot_name, slot.key
                        )
                    )
                if slot.key in seen_keys:
                    raise ManifestError(
                        prefix
                        + "action {0!r}: duplicate {1} key {2!r}".format(
                            action.id, slot_name, slot.key
                        )
                    )
                seen_keys.add(slot.key)
                # A9 (2026-11-24): an output may be 'optional' (the engine may
                # not write it - no missing-output warning); never 'multiple'.
                if slot_name == "output" and slot.multiple:
                    raise ManifestError(
                        prefix
                        + "action {0!r}: output {1!r} may not be 'multiple'".format(
                            action.id, slot.key
                        )
                    )
                if slot_name == "input":
                    for name in _OUTPUT_ONLY_KEYS:
                        if getattr(slot, name) not in (None, False):
                            raise ManifestError(
                                prefix
                                + "action {0!r}: input {1!r}: {2!r} applies to "
                                "outputs only".format(action.id, slot.key, name)
                            )
                else:
                    _check_output_texts(action, slot, prefix)

        _check_action_commands(action, prefix)
        _check_action_prompts(action, prefix)
        if action.live_outputs is not None and not action.outputs:
            # A14: a live result is one of the action's outputs, listed early
            raise ManifestError(
                prefix + "action {0!r}: live_outputs: the action declares no outputs - a live "
                "result is one of its declared outputs".format(action.id)
            )

    _check_command_template(engine, prefix)


def _check_action_prompts(action: Action, prefix: str) -> None:
    """Amendment A6: ``prompts`` belongs to an interactive action (it is
    what makes the action run driven instead of in a console window) and
    names a file inside the engine folder. The file itself is read and
    validated when the action runs driven (core/prompts.py)."""
    if action.prompts is None:
        return
    where = prefix + "action {0!r}: prompts: ".format(action.id)
    if not action.interactive:
        raise ManifestError(
            where + "only an interactive action can be driven - set 'interactive: true' "
            "or remove 'prompts'"
        )
    text = action.prompts.strip()
    rel = Path(text)
    # as for 'icon': Path.is_absolute() is False for '/x' on Windows
    rooted = rel.is_absolute() or text[:1] in ("/", "\\")
    if not text or rooted or ".." in rel.parts:
        raise ManifestError(
            where + "{0!r} must be a path relative to the engine folder, inside it (no "
            "absolute path, no '..')".format(action.prompts)
        )


def template_placeholders(template: str) -> set[str]:
    """The placeholders *template* uses, as written inside the braces:
    ``{"python", "params_file", "input:cloud"}`` (A11: the shell writes the
    params file, or asks for an input, only when the command uses it)."""
    out: set[str] = set()
    for match in PLACEHOLDER_RE.finditer(template):
        name, arg = match.group(1), match.group(2)
        out.add(name if arg is None else "{0}:{1}".format(name, arg))
    return out


def _check_action_commands(action: Action, prefix: str) -> None:
    """Amendment A11: the rules of an action's ``preflight`` and
    ``import_config`` templates. Unlike ``run.command`` they belong to one
    action, so an ``{input:<key>}`` must name one of ITS inputs. The command
    writes its answer into ``{run_dir}``, so it must be told where;
    ``{json_file}`` (the file picked with Import...) belongs to
    ``import_config`` only, which must use it."""
    input_keys = [slot.key for slot in action.inputs]
    for key in COMMAND_KEYS:
        template = getattr(action, key)
        if template is None:
            continue
        where = prefix + "action {0!r}: {1}: ".format(action.id, key)
        if not template.split():
            raise ManifestError(where + "the command template is blank")
        if key == "import_config" and not action.params:
            raise ManifestError(
                where + "the action declares no params file - an import fills the form"
            )
        names = FIXED_PLACEHOLDERS + ((JSON_FILE_PLACEHOLDER,) if key == "import_config" else ())
        allowed = ", ".join("{" + name + "}" for name in names) + ", {input:<key>}"
        for match in PLACEHOLDER_RE.finditer(template):
            name, arg = match.group(1), match.group(2)
            if name == "input":
                if arg is None:
                    raise ManifestError(where + "'{input}' needs a key, e.g. {input:cloud}")
                if arg not in input_keys:
                    raise ManifestError(
                        where + "{{input:{0}}} names no input of this action (its inputs: "
                        "{1})".format(arg, ", ".join(input_keys) or "none")
                    )
            elif name == JSON_FILE_PLACEHOLDER and arg is None and key != "import_config":
                raise ManifestError(
                    where + "'{json_file}' is only allowed in import_config - it is the "
                    "file the operator picks with Import..."
                )
            elif arg is not None or name not in names:
                raise ManifestError(
                    where + "unknown placeholder {0!r} (allowed: {1})".format(match.group(0), allowed)
                )
        multiple = {slot.key for slot in action.inputs if slot.multiple}
        for token in template.split():
            if PLACEHOLDER_RE.fullmatch(token):
                continue
            for match in PLACEHOLDER_RE.finditer(token):
                if match.group(1) == "input" and match.group(2) in multiple:
                    raise ManifestError(
                        where + "{{input:{0}}} is a multiple input - give it its own token, "
                        "not {1!r}".format(match.group(2), token)
                    )
        used = template_placeholders(template)
        if "run_dir" not in used:
            raise ManifestError(
                where + "never uses {run_dir} - the command writes its answer into that folder"
            )
        if "params_file" in used and not action.params:
            raise ManifestError(
                where + "uses {params_file} but the action declares no params file"
            )
        if key == "import_config" and JSON_FILE_PLACEHOLDER not in used:
            raise ManifestError(
                where + "never uses {json_file} - the command must be told which file to read"
            )


def _check_command_template(engine: Engine, prefix: str) -> None:
    """Every placeholder in ``run.command`` must be one the shell can fill.

    ``run.command`` is one template shared by all actions, so an
    ``{input:<key>}`` only has to be declared by **at least one** action - an
    engine like geohazard has six stages with different inputs. For an action
    that does not declare the key, rendering treats it as an omitted optional
    (approved 2026-08-27); a key NO action declares is rejected here, so a typo
    still fails at manifest load.
    """
    allowed = ", ".join("{" + name + "}" for name in FIXED_PLACEHOLDERS)
    known_inputs = {slot.key for action in engine.actions for slot in action.inputs}

    for match in PLACEHOLDER_RE.finditer(engine.run.command):
        name, arg = match.group(1), match.group(2)
        if name == "input":
            if arg is None:
                raise ManifestError(
                    prefix + "run.command: '{input}' needs a key, e.g. {input:cloud}"
                )
            if arg not in known_inputs:
                raise ManifestError(
                    prefix
                    + "run.command uses {{input:{0}}} but no action declares an input "
                    "with that key".format(arg)
                )
        elif arg is not None or name not in FIXED_PLACEHOLDERS:
            raise ManifestError(
                prefix
                + "run.command: unknown placeholder {0!r} (allowed: {1}, "
                "{{input:<key>}})".format(match.group(0), allowed)
            )

    for action in engine.actions:
        if action.params and "{params_file}" not in engine.run.command:
            raise ManifestError(
                prefix
                + "action {0!r} declares params but run.command never uses "
                "{{params_file}}".format(action.id)
            )


# --------------------------------------------------------------------------- #
# Discovery
# --------------------------------------------------------------------------- #


def discover_engines(
    root: PathLike, *, include_private: bool = False
) -> tuple[list[Engine], list[ManifestProblem]]:
    """Scan ``<root>/engines/*/engine.yaml``.

    *root* may be the repository root or the ``engines`` folder itself. Folders
    whose name starts with ``_`` or ``.`` are skipped unless *include_private*
    is true (session 2 uses that for its ``_demo`` engine).

    Returns ``(engines, problems)``. A broken manifest becomes a
    :class:`ManifestProblem`; discovery never raises because of one bad engine.
    """
    root = Path(root)
    engines_dir = root if root.name == "engines" else root / "engines"

    engines: list[Engine] = []
    problems: list[ManifestProblem] = []
    if not engines_dir.is_dir():
        return engines, problems

    for folder in sorted(p for p in engines_dir.iterdir() if p.is_dir()):
        if not include_private and folder.name.startswith(("_", ".")):
            continue
        manifest_path = folder / MANIFEST_NAME
        if not manifest_path.is_file():
            continue  # scaffold folder, adapter not written yet - not an error
        try:
            engine = load_manifest(manifest_path)
            # Layout rule, enforced here rather than in load_manifest: the shell
            # locates an engine by its folder. A private '_demo' folder holds
            # the engine 'demo'.
            if engine.id != folder.name.lstrip("_"):
                raise ManifestError(
                    "{0}: id {1!r} must match the engine folder name {2!r}".format(
                        manifest_path, engine.id, folder.name
                    )
                )
            engines.append(engine)
        except ManifestError as exc:
            problems.append(ManifestProblem(manifest_path, str(exc)))
        except Exception as exc:  # defensive: discovery must never crash the shell
            problems.append(
                ManifestProblem(manifest_path, "unexpected error - {0!r}".format(exc))
            )

    seen: dict[str, Engine] = {}
    unique: list[Engine] = []
    for engine in engines:
        if engine.id in seen:
            problems.append(
                ManifestProblem(
                    engine.manifest_path,
                    "duplicate engine id {0!r} (already loaded from {1})".format(
                        engine.id, seen[engine.id].manifest_path
                    ),
                )
            )
            continue
        seen[engine.id] = engine
        unique.append(engine)

    unique.sort(key=lambda e: e.id)
    return unique, problems


def find_engines(root: PathLike, *, include_private: bool = False) -> list[Engine]:
    """Engines found under *root*. Broken manifests are logged and skipped.

    Use :func:`discover_engines` when the caller wants to show the problems.
    """
    engines, problems = discover_engines(root, include_private=include_private)
    for problem in problems:
        _log.warning("skipping engine manifest - %s", problem)
    return engines


# --------------------------------------------------------------------------- #
# Command template
# --------------------------------------------------------------------------- #


def render_command(
    engine: Engine,
    action: "Action | str",
    *,
    python: PathLike,
    run_dir: PathLike,
    params_file: PathLike | None = None,
    inputs: Mapping[str, Any] | None = None,
) -> str:
    """Fill ``run.command`` for one concrete run.

    Pure string substitution: how the result is split and executed is the
    shell's decision (session 2). A multi-valued input is joined with spaces.
    Raises :class:`ManifestError` if a required input or the params file is
    missing.
    """
    act = engine.action(action) if isinstance(action, str) else action
    values: dict[str, Any] = dict(inputs or {})

    def replace(match: "re.Match[str]") -> str:
        name, arg = match.group(1), match.group(2)
        if name == "python":
            return str(python)
        if name == "action":
            return act.id
        if name == "run_dir":
            return str(run_dir)
        if name == "params_file":
            if params_file is None:
                raise ManifestError(
                    "{0}/{1}: run.command uses {{params_file}} but no params file was "
                    "given".format(engine.id, act.id)
                )
            return str(params_file)
        if name == "input":
            try:
                slot = act.input(arg)
            except KeyError:
                # Approved 2026-08-27: the template is shared by all actions, so
                # a key the CURRENT action does not declare renders as empty
                # (like an omitted optional). Typos are still caught at load
                # time - load_manifest rejects keys NO action declares.
                return ""
            if arg not in values or values[arg] is None:
                if slot.optional:
                    return ""
                raise ManifestError(
                    "{0}/{1}: missing input {2!r}".format(engine.id, act.id, arg)
                )
            value = values[arg]
            if isinstance(value, (str, Path)):
                return str(value)
            if isinstance(value, Sequence):
                return " ".join(str(item) for item in value)
            return str(value)
        raise ManifestError(
            "{0}/{1}: unknown placeholder {2!r}".format(engine.id, act.id, match.group(0))
        )

    return PLACEHOLDER_RE.sub(replace, engine.run.command).strip()


def render_argv(
    engine: Engine,
    action: "Action | str",
    *,
    python: PathLike,
    run_dir: PathLike,
    params_file: PathLike | None = None,
    inputs: Mapping[str, Any] | None = None,
) -> list[str]:
    """Fill ``run.command`` as an **argument list** - the form to execute.

    Added in session 2 (approved 2026-08-27): a path containing spaces must
    survive as ONE argument on Windows, so execution never goes through a
    single command string. The template is split on whitespace first, then each
    token has its placeholders substituted:

    * a token that is exactly one placeholder becomes one argument - or, for a
      ``multiple`` input, one argument **per file**;
    * a token that is exactly an omitted ``optional`` input is dropped
      (prefer ``--mask={input:mask}`` style for optionals so no dangling flag
      is left behind);
    * inside a larger token (``--out={run_dir}``) the value is substituted
      in place; a multi-valued input embedded like that has no unambiguous
      argv form and raises :class:`ManifestError`.

    Same error behaviour as :func:`render_command` (which remains the
    display/logging form): missing required input, missing params file, or an
    ``{input:<key>}`` the action does not declare all raise
    :class:`ManifestError`.
    """
    act = engine.action(action) if isinstance(action, str) else action
    return _render_argv(
        engine,
        act,
        engine.run.command,
        "run.command",
        python=python,
        run_dir=run_dir,
        params_file=params_file,
        inputs=inputs,
    )


def render_action_argv(
    engine: Engine,
    action: "Action | str",
    key: str,
    *,
    python: PathLike,
    run_dir: PathLike,
    params_file: PathLike | None = None,
    inputs: Mapping[str, Any] | None = None,
    json_file: PathLike | None = None,
) -> list[str]:
    """Fill an action's ``preflight`` or ``import_config`` template (*key*,
    amendment A11) as an argument list - the rules of :func:`render_argv`,
    plus ``{json_file}`` for ``import_config``. Raises :class:`ManifestError`
    when the action declares no such template, or for what render_argv
    refuses (a missing required input, a params file or json file not given).
    """
    if key not in COMMAND_KEYS:
        raise ValueError("key must be one of {0}, got {1!r}".format(", ".join(COMMAND_KEYS), key))
    act = engine.action(action) if isinstance(action, str) else action
    template = getattr(act, key)
    if template is None:
        raise ManifestError("{0}/{1}: the action declares no {2}".format(engine.id, act.id, key))
    return _render_argv(
        engine,
        act,
        template,
        key,
        python=python,
        run_dir=run_dir,
        params_file=params_file,
        inputs=inputs,
        json_file=json_file,
    )


def render_prompt_command(
    engine: Engine,
    action: Action,
    template: str,
    *,
    python: PathLike,
    run_dir: PathLike,
    params_file: PathLike | None,
    inputs: Mapping[str, Any] | None,
    prompt_id: str,
    evidence_dir: PathLike,
) -> list[str]:
    """Amendment A7: the argument list of a prompts entry's
    ``evidence_command`` - rendered as ``run.command`` is (one argument per
    whole-token placeholder, never a joined string), with ``{prompt_id}``
    and ``{evidence_dir}`` (``<run_dir>/_evidence/<prompt_id>``) added. Its
    placeholders were checked when the prompts file loaded
    (core/prompts.py)."""
    return _render_argv(
        engine,
        action,
        template,
        "evidence_command",
        python=python,
        run_dir=run_dir,
        params_file=params_file,
        inputs=inputs,
        extra={"prompt_id": prompt_id, "evidence_dir": str(evidence_dir)},
    )


def _render_argv(
    engine: Engine,
    act: Action,
    template: str,
    what: str,
    *,
    python: PathLike,
    run_dir: PathLike,
    params_file: PathLike | None,
    inputs: Mapping[str, Any] | None,
    json_file: PathLike | None = None,
    extra: Mapping[str, str] | None = None,
) -> list[str]:
    """The renderer behind :func:`render_argv` (``run.command``),
    :func:`render_action_argv` (the A11 templates) and
    :func:`render_prompt_command` (A7); *what* names the template in an
    error; *extra* adds placeholders of its own (A7: ``prompt_id``)."""
    values: dict[str, Any] = dict(inputs or {})
    extra = dict(extra or {})

    _MISSING_OPTIONAL = object()

    def fill(match: "re.Match[str]", *, whole_token: bool) -> Any:
        name, arg = match.group(1), match.group(2)
        if name == "python":
            return str(python)
        if name == "action":
            return act.id
        if name == "run_dir":
            return str(run_dir)
        if arg is None and name in extra:
            return extra[name]
        if name == "params_file":
            if params_file is None:
                raise ManifestError(
                    "{0}/{1}: {2} uses {{params_file}} but no params file was "
                    "given".format(engine.id, act.id, what)
                )
            return str(params_file)
        if name == JSON_FILE_PLACEHOLDER and arg is None and what == "import_config":
            if json_file is None:
                raise ManifestError(
                    "{0}/{1}: import_config uses {{json_file}} but no file was given".format(
                        engine.id, act.id
                    )
                )
            return str(json_file)
        if name == "input":
            try:
                slot = act.input(arg)
            except KeyError:
                # Approved 2026-08-27: shared template, heterogeneous actions -
                # a key this action does not declare behaves like an omitted
                # optional (whole token dropped, embedded form empty). Keys NO
                # action declares are still rejected by load_manifest.
                return _MISSING_OPTIONAL
            if arg not in values or values[arg] is None:
                if slot.optional:
                    return _MISSING_OPTIONAL
                raise ManifestError(
                    "{0}/{1}: missing input {2!r}".format(engine.id, act.id, arg)
                )
            value = values[arg]
            if isinstance(value, (str, Path)):
                return str(value)
            if isinstance(value, Sequence):
                items = [str(item) for item in value]
                if not whole_token and len(items) != 1:
                    raise ManifestError(
                        "{0}/{1}: multi-valued input {2!r} cannot be embedded inside "
                        "a larger argument - give {{input:{2}}} its own token".format(
                            engine.id, act.id, arg
                        )
                    )
                return items if whole_token else items[0]
            return str(value)
        raise ManifestError(
            "{0}/{1}: unknown placeholder {2!r}".format(engine.id, act.id, match.group(0))
        )

    argv: list[str] = []
    for token in template.split():
        match = PLACEHOLDER_RE.fullmatch(token)
        if match is not None:
            value = fill(match, whole_token=True)
            if value is _MISSING_OPTIONAL:
                continue
            if isinstance(value, list):
                argv.extend(value)
            else:
                argv.append(value)
            continue

        def replace(m: "re.Match[str]") -> str:
            value = fill(m, whole_token=False)
            return "" if value is _MISSING_OPTIONAL else value

        argv.append(PLACEHOLDER_RE.sub(replace, token))
    return argv
