'''
dmstudio package
----------------

Python package for Datamine Studio RM scripting via Windows COM automation.

Submodules:
    dmcommands      - Auto-generated wrappers for all Studio RM commands.
    dmfiles         - Studio commands that generate Datamine files (INPFIL etc).
    initialize      - COM initialization helpers.
    special         - Special/adapted Studio command helpers.
    superprocess    - Multi-command workflow helpers.
    agent           - Backward compatibility re-export layer for legacy AI agent scripts.
    notebook_builder- Jupyter Notebook builder for auditable agent workflows.
    sandbox         - Sandbox management and dataset copy helpers.
    dm_io           - High-level DataFrame ↔ Datamine file I/O operations.
    dialog          - Windows modal dialog auto-dismissal context.
    bootstrap       - Tutorial bootstrapping and download helpers.
    validator       - Pre-flight CLI command parser linter and safe validator.
    scratch         - Managed in-memory scratch file context manager.
    command_registry- Command discovery without COM or threading dependencies.
    macro           - Zero-COM offline classic .mac capability routing, authoring, linting, parsing, and conversion.
'''

import importlib as _importlib

# Proactively import pandas at the package root to avoid Python 3.14 / Cython circular import conflicts in debuggers
try:
    import pandas as _pd
except ImportError:
    pass

from dmstudio import notebook_builder
from dmstudio import dialog
from dmstudio import bootstrap
from dmstudio import validator
from dmstudio import scratch
from dmstudio import command_registry
from dmstudio import output_capture
from dmstudio import notebook_runner
from dmstudio import macro
from dmstudio import skill

# Shortcuts (offline / zero-COM)
from dmstudio.version import __version__
from dmstudio.bootstrap import download_tutorials, install_agent_skills
from dmstudio.validator import lint_command, validate_command
from dmstudio.scratch import scratch_context, ScratchManager
from dmstudio.dialog import dialog_dismiss_context
from dmstudio.notebook_builder import NotebookBuilder
from dmstudio.command_registry import list_commands, get_command_schema, search_commands
from dmstudio.output_capture import (
    CommandLogCapture,
    ExecutionResult,
    classify_log_delta,
    command_capture,
)
from dmstudio.notebook_runner import run_and_diagnose_notebook
from dmstudio.macro import (
    MacroBuilder,
    MacroLibrary,
    MacroLinter,
    MacroParser,
    MacroRunResult,
    assess_workflow_mode,
    lint_macro,
    lint_macro_file,
    macro_file_to_notebook,
    macro_file_to_python,
    macro_to_notebook,
    macro_to_python,
    parse_macro,
    parse_macro_file,
    run_and_diagnose_macro,
)

_LAZY_SUBMODULES = {
    'agent',
    'dm_io',
    'dmcommands',
    'dmfiles',
    'initialize',
    'sandbox',
    'special',
    'superprocess',
}

_LAZY_ATTRS = {
    'batch_append': ('dmstudio.superprocess', 'batch_append'),
    'transform_model': ('dmstudio.superprocess', 'transform_model'),
    'transform_block_model': ('dmstudio.superprocess', 'transform_block_model'),
    'coordinate_transform': ('dmstudio.superprocess', 'coordinate_transform'),
    'copy_database_files': ('dmstudio.sandbox', 'copy_database_files'),
    'initialize_sandbox': ('dmstudio.sandbox', 'initialize_sandbox'),
    'read_datamine': ('dmstudio.dm_io', 'read_datamine'),
    'to_datamine': ('dmstudio.dm_io', 'to_datamine'),
    'read_datamine_header': ('dmstudio.dm_io', 'read_datamine_header'),
    'read_datamine_summary': ('dmstudio.dm_io', 'read_datamine_summary'),
    'read_dm_header': ('dmstudio.dm_io', 'read_dm_header'),
    'read_dm_summary': ('dmstudio.dm_io', 'read_dm_summary'),
    'resolve_table_path': ('dmstudio.dm_io', 'resolve_table_path'),
    'patch_dataframe': ('dmstudio.dm_io', 'patch_dataframe'),
}


def __getattr__(name):
    if name in _LAZY_SUBMODULES:
        mod = _importlib.import_module(f'dmstudio.{name}')
        globals()[name] = mod
        return mod
    if name in _LAZY_ATTRS:
        mod_path, attr_name = _LAZY_ATTRS[name]
        mod = _importlib.import_module(mod_path)
        val = getattr(mod, attr_name)
        globals()[name] = val
        return val
    raise AttributeError(f"module 'dmstudio' has no attribute {name!r}")


def __dir__():
    return sorted(set(globals()) | set(__all__))


__all__ = [
    '__version__',
    # Canonical submodules
    'agent',
    'bootstrap',
    'command_registry',
    'dialog',
    'dm_io',
    'dmcommands',
    'dmfiles',
    'initialize',
    'macro',
    'notebook_builder',
    'notebook_runner',
    'output_capture',
    'sandbox',
    'scratch',
    'skill',
    'special',
    'superprocess',
    'validator',
    # Offline macro capabilities, routing, authoring, linting, parsing, and conversion
    'MacroBuilder',
    'MacroLibrary',
    'MacroLinter',
    'MacroParser',
    'MacroRunResult',
    'assess_workflow_mode',
    'lint_macro',
    'lint_macro_file',
    'macro_to_python',
    'macro_file_to_python',
    'macro_to_notebook',
    'macro_file_to_notebook',
    'parse_macro',
    'parse_macro_file',
    'run_and_diagnose_macro',
    # Command output capture & diagnostics
    'CommandLogCapture',
    'ExecutionResult',
    'classify_log_delta',
    'command_capture',
    'run_and_diagnose_notebook',
    # Datamine binary table I/O
    'read_datamine',
    'to_datamine',
    'read_datamine_header',
    'read_datamine_summary',
    'read_dm_header',
    'read_dm_summary',
    'resolve_table_path',
    'patch_dataframe',
    # Command discovery
    'list_commands',
    'get_command_schema',
    'search_commands',
    # Scratch file management
    'scratch_context',
    'ScratchManager',
    # CLI command validation & linting
    'lint_command',
    'validate_command',
    # Modal dialog handling
    'dialog_dismiss_context',
    # Multi-command superprocesses
    'batch_append',
    'transform_model',
    'transform_block_model',
    'coordinate_transform',
    # Bootstrapping & sandboxing
    'download_tutorials',
    'install_agent_skills',
    'copy_database_files',
    'initialize_sandbox',
    # Notebook builder
    'NotebookBuilder',
]