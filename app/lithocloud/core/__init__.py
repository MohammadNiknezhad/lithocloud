"""Core library — pure Python, no Qt.

Nothing in this package may import PySide6 (or any other GUI toolkit): the
engines and the command-line tools depend on it too. `tests/test_no_qt.py`
enforces this.

Modules
-------
manifest   load + validate ``engine.yaml``; discover engines
params     load + validate the per-action params JSON the UI turns into a form
presets    load + validate an action's named presets against its params (A4)
user_presets the operator's own presets of an action, kept in the project (A12)
runs       create run folders, write ``manifest.json`` / ``_DONE.json``
artifacts  write + read ``provenance.json``; scan a workspace for lineage
project    create / load ``project.json``
form_state the last state of each action's form, per project (A5)
results    an artifact's output slot, label and caption; runs with their
           key results first (A9)
progress   an action's progress block and the reader of the engine's file (A8)
engine_check the engine's check before a run and its reader of a config file:
           scratch folders and the two answer files (A11)
prompts    the prompts file of a driven action (A6)
prompt_panel the panel keys of a prompts entry and their rules (A7)
evidence   a panel's evidence: glob tabs and the command's evidence.json (A7)
live_outputs the live file of a running engine: its block, the reader of the
           results written so far, the runs that did not finish (A14)
"""

from .artifacts import (
    Artifact,
    ArtifactError,
    read_provenance,
    scan_project,
    write_provenance,
)
from .engine_check import (
    CheckWarning,
    ContractError,
    Fix,
    ImportResult,
    PreflightResult,
    load_import,
    load_preflight,
    make_check_dir,
    parse_import,
    parse_preflight,
    purge_stale_check_dirs,
    read_config_bytes,
    read_contract_file,
    remove_check_dir,
)
from .form_state import (
    FORM_STATE_DIRNAME,
    FORM_STATE_FILENAME,
    FORM_STATE_SCHEMA,
    ActionState,
    FormStateError,
    FormStateStore,
    action_key,
    artifact_entry,
    entry_target,
    file_entry,
    form_state_path,
    restore_preset,
    restore_values,
    usable_input_entries,
)
from .manifest import (
    ARTIFACT_TYPES,
    COMMAND_KEYS,
    Action,
    Engine,
    IOSpec,
    ManifestError,
    ManifestProblem,
    RunSpec,
    discover_engines,
    find_engines,
    load_manifest,
    render_action_argv,
    render_argv,
    render_command,
    template_placeholders,
)
from .params import (
    FIELD_TYPES,
    PARAMS_SCHEMA_VERSION,
    REQUIRABLE_TYPES,
    RecordColumn,
    REQUIRED_CONFIRM,
    SUPPORTED_PARAMS_VERSIONS,
    ParamField,
    ParamsError,
    ParamSpec,
    VisibleWhen,
    dump_params,
    load_params,
)
from .presets import (
    PRESET_FIELD_KEY,
    PRESETS_SCHEMA_VERSION,
    Preset,
    PresetsError,
    PresetSpec,
    load_presets,
    parse_presets,
)
from .project import Project, ProjectError, create_project, load_project, save_project
from .prompts import (
    PROMPT_MODES,
    PROMPTS_SCHEMA_VERSION,
    AutoIf,
    PromptEntry,
    PromptsError,
    PromptSpec,
    load_prompts,
    parse_prompts,
)
from .live_outputs import (
    LiveFile,
    LiveOutputsError,
    LiveOutputsReader,
    LiveOutputsSpec,
    LiveResult,
    LiveRun,
    incomplete_runs,
    run_status_word,
)
from .progress import (
    PROGRESS_SLOTS,
    ProgressError,
    ProgressReader,
    ProgressSnapshot,
    ProgressSpec,
    find_progress_file,
    read_snapshot,
)
from .results import (
    ResultEntry,
    RunGroup,
    group_by_run,
    output_key,
    output_spec,
    result_entry,
)
from .runs import (
    DONE_NAME,
    MANIFEST_NAME,
    RunError,
    RunRecord,
    create_run_dir,
    finish_run,
    is_done,
    list_runs,
    read_run_manifest,
    run_dir_name,
    write_run_manifest,
)
from .user_presets import (
    PRESET_ORIGIN_USER,
    USER_PRESET_NAME_MAX,
    USER_PRESETS_DIRNAME,
    USER_PRESETS_SCHEMA,
    UserPreset,
    UserPresetFile,
    UserPresetsError,
    delete_user_preset,
    name_problem,
    new_user_preset,
    preset_values,
    read_user_presets,
    save_user_preset,
    user_preset_line,
    user_presets_path,
)

__all__ = [
    # manifest
    "ARTIFACT_TYPES",
    "COMMAND_KEYS",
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
    # params
    "FIELD_TYPES",
    "PARAMS_SCHEMA_VERSION",
    "REQUIRABLE_TYPES",
    "RecordColumn",
    "REQUIRED_CONFIRM",
    "SUPPORTED_PARAMS_VERSIONS",
    "ParamField",
    "ParamSpec",
    "ParamsError",
    "VisibleWhen",
    "dump_params",
    "load_params",
    # presets (A4)
    "PRESET_FIELD_KEY",
    "PRESETS_SCHEMA_VERSION",
    "Preset",
    "PresetSpec",
    "PresetsError",
    "load_presets",
    "parse_presets",
    # user presets (A12)
    "PRESET_ORIGIN_USER",
    "USER_PRESET_NAME_MAX",
    "USER_PRESETS_DIRNAME",
    "USER_PRESETS_SCHEMA",
    "UserPreset",
    "UserPresetFile",
    "UserPresetsError",
    "delete_user_preset",
    "name_problem",
    "new_user_preset",
    "preset_values",
    "read_user_presets",
    "save_user_preset",
    "user_preset_line",
    "user_presets_path",
    # runs
    "DONE_NAME",
    "MANIFEST_NAME",
    "RunError",
    "RunRecord",
    "create_run_dir",
    "finish_run",
    "is_done",
    "list_runs",
    "read_run_manifest",
    "run_dir_name",
    "write_run_manifest",
    # artifacts
    "Artifact",
    "ArtifactError",
    "read_provenance",
    "scan_project",
    "write_provenance",
    # project
    "Project",
    "ProjectError",
    "create_project",
    "load_project",
    "save_project",
    # form state (A5)
    "FORM_STATE_DIRNAME",
    "FORM_STATE_FILENAME",
    "FORM_STATE_SCHEMA",
    "ActionState",
    "FormStateError",
    "FormStateStore",
    "action_key",
    "artifact_entry",
    "entry_target",
    "file_entry",
    "form_state_path",
    "restore_preset",
    "restore_values",
    "usable_input_entries",
    # progress (A8)
    "PROGRESS_SLOTS",
    "ProgressError",
    "ProgressReader",
    "ProgressSnapshot",
    "ProgressSpec",
    "find_progress_file",
    "read_snapshot",
    # live results (A14)
    "LiveFile",
    "LiveOutputsError",
    "LiveOutputsReader",
    "LiveOutputsSpec",
    "LiveResult",
    "LiveRun",
    "incomplete_runs",
    "run_status_word",
    # prompts (A6)
    "PROMPT_MODES",
    "PROMPTS_SCHEMA_VERSION",
    "AutoIf",
    "PromptEntry",
    "PromptSpec",
    "PromptsError",
    "load_prompts",
    "parse_prompts",
    # results (A9)
    "ResultEntry",
    "RunGroup",
    "group_by_run",
    "output_key",
    "output_spec",
    "result_entry",
    # engine check (A11)
    "CheckWarning",
    "ContractError",
    "Fix",
    "ImportResult",
    "PreflightResult",
    "load_import",
    "load_preflight",
    "make_check_dir",
    "parse_import",
    "parse_preflight",
    "purge_stale_check_dirs",
    "read_config_bytes",
    "read_contract_file",
    "remove_check_dir",
]
