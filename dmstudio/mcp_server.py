'''
mcp_server.py
-------------

Datamine Studio RM - Model Context Protocol (MCP) stdio server.

Exposes Datamine capabilities as MCP tools for use with:
  - Claude Desktop
  - Antigravity / Google Gemini
  - Any MCP-compatible AI client

Tools provided:
  - list_commands             : List all available Datamine commands.
  - get_command_schema        : Get full signature and parameters for a command.
  - search_commands           : Fuzzy-search commands by keyword.
  - read_datamine_file        : Load a .dm/.dmx file and return a data preview.
  - create_jupyter_workflow   : Generate an auditable .ipynb notebook from workflow steps.

Usage (standalone):
-------------------
    python -m dmstudio.mcp_server
'''

import json
import sys
import os
from typing import Any, Callable, Dict, List, Optional, Tuple

# Add project root to path so dmstudio package is importable when run directly
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

try:
    from mcp.server.fastmcp import FastMCP
except ImportError:
    raise ImportError(
        'mcp v1 package is required. Install with: pip install "mcp>=1.0.0,<2"'
    )

from dmstudio import command_registry
from dmstudio.macro import (
    MacroBuilder,
    assess_workflow_mode as _assess_workflow_mode,
    lint_macro as _lint_macro,
    macro_to_notebook as _macro_to_notebook,
    macro_to_python as _macro_to_python,
    parse_macro as _parse_macro,
    run_and_diagnose_macro as _run_macro,
)
from dmstudio.macro.parser import resolve_macro_source
from dmstudio.notebook_builder import NotebookBuilder
from dmstudio.notebook_runner import run_and_diagnose_notebook as _run_nb
from dmstudio.output_capture import CommandLogCapture
from dmstudio.skill import (
    get_server_instructions,
    install_skill as _install_skill,
    read_reference_markdown,
    read_skill_markdown,
)

mcp = FastMCP('dmstudio', instructions=get_server_instructions())


# ---------------------------------------------------------------------------
# Tool: list_commands
# ---------------------------------------------------------------------------

@mcp.tool()
def list_commands() -> str:
    '''
    List all available Datamine Studio RM command wrappers.

    Returns a JSON array of objects with 'name' and 'doc' (short description)
    for every command exposed by the dmstudio.dmcommands module.
    '''
    commands = command_registry.list_commands()
    return json.dumps(commands, indent=2)


# ---------------------------------------------------------------------------
# Tool: get_command_schema
# ---------------------------------------------------------------------------

@mcp.tool()
def get_command_schema(command_name: str) -> str:
    '''
    Get the full signature and parameter schema for a Datamine command.

    Args:
        command_name: The Datamine command name (case-insensitive), e.g. "copy" or "MGSORT".

    Returns:
        JSON object with 'name', 'doc', and 'parameters' (list of param dicts).
    '''
    try:
        schema = command_registry.get_command_schema(command_name)
        return json.dumps(schema, indent=2)
    except ValueError as e:
        return json.dumps({'error': str(e)})


# ---------------------------------------------------------------------------
# Tool: search_commands
# ---------------------------------------------------------------------------

@mcp.tool()
def search_commands(query: str) -> str:
    '''
    Search Datamine command names and descriptions for a keyword.

    Args:
        query: Search keyword or phrase (case-insensitive), e.g. "sort", "drillhole", "grade".

    Returns:
        JSON array of matching commands with 'name' and 'doc'.
    '''
    results = command_registry.search_commands(query)
    return json.dumps(results, indent=2)


# ---------------------------------------------------------------------------
# Tool: create_jupyter_workflow
# ---------------------------------------------------------------------------

@mcp.tool()
def create_jupyter_workflow(notebook_name: str, steps: list) -> str:
    '''
    Generate an auditable Jupyter Notebook (.ipynb) from a list of workflow steps.

    Each step is a dict with:
      - "type": "markdown", "code", "command", or "interactive"
      - "content": cell text or code string (for markdown/code steps)
      - "command_name": Datamine command name (for command/interactive steps)
      - "args": dict of keyword parameters (for batch command steps)
      - "instructions": human guidance instructions (for interactive viewport steps)
      - "output_verify_file": filename to verify upon completion (for interactive steps)

    Interactive processes are automatically formatted as Markdown instruction cells
    with 3D viewport guidance accompanied by dataset verification code cells.

    The notebook is written to disk and can be executed with:
        jupyter nbconvert --to notebook --execute --inplace <notebook_name>

    Args:
        notebook_name: Output filename (e.g. "my_workflow.ipynb"). If the path is
                       relative, it is written to the current working directory.
        steps: List of step dicts. Example:
               [
                 {"type": "markdown", "content": "## Step 1: Initialize"},
                 {"type": "code",     "content": "from dmstudio import dmcommands\\ncmd = dmcommands.init()"},
                 {"type": "command",  "command_name": "copy", "args": {"in_i": "collars", "out_o": "sorted"}},
                 {"type": "command",  "command_name": "intext", "instructions": "Select text file in dialog", "output_verify_file": "imported_pts"}
               ]

    Returns:
        JSON object with 'notebook_path' and 'cell_count'.
    '''
    try:
        if not notebook_name.endswith('.ipynb'):
            notebook_name += '.ipynb'

        # Derive a title from the filename
        title = os.path.splitext(os.path.basename(notebook_name))[0].replace('_', ' ').title()

        nb = NotebookBuilder(notebook_name, title=title)

        for step in steps:
            step_type = step.get('type', '').lower()
            cmd_name = step.get('command_name') or step.get('command')
            content = step.get('content', '')

            if step_type == 'markdown':
                nb.add_markdown(content)
            elif cmd_name:
                nb.add_command_step(
                    command_name=cmd_name,
                    args=step.get('args'),
                    instructions=step.get('instructions'),
                    output_verify_file=step.get('output_verify_file'),
                    is_interactive=(step_type == 'interactive')
                )
            else:
                nb.add_code(content)

        path = nb.save()
        return json.dumps({
            'notebook_path': path,
            'cell_count': nb.cell_count,
            'execute_command': 'jupyter nbconvert --to notebook --execute --inplace "{}"'.format(path),
        }, indent=2)
    except Exception as e:
        return json.dumps({'error': str(e)})


# ---------------------------------------------------------------------------
# Tool: run_and_diagnose_notebook
# ---------------------------------------------------------------------------

@mcp.tool()
def run_and_diagnose_notebook(notebook_path: str, timeout: int = 120, sandbox_dir: str = '') -> str:
    '''
    Execute a Jupyter Notebook headlessly against the active Datamine Studio RM session,
    monitoring each cell's Python traceback and pairing it with real-time Command.log output.

    If any cell fails (due to a Python exception or Datamine syntax/field error), execution
    halts and returns a Cell-Paired Diagnostic Bundle detailing the exact failing cell,
    code, error type, and Datamine Command Window output delta.

    Args:
        notebook_path: Path to the .ipynb file.
        timeout: Maximum execution timeout in seconds (default 120).
        sandbox_dir: Optional sandbox working directory (e.g. "tutorials/test_sandbox").

    Returns:
        JSON object with 'success', 'total_cells', 'failed_cell_index', 'failed_cell_code',
        'error_type', 'error_message', 'command_log_delta', and 'summary'.
    '''
    sbox = sandbox_dir if sandbox_dir.strip() else None
    report = _run_nb(notebook_path=notebook_path, timeout=timeout, sandbox_dir=sbox)
    return json.dumps(report, indent=2)


# ---------------------------------------------------------------------------
# Tool: read_recent_command_log
# ---------------------------------------------------------------------------

@mcp.tool()
def read_recent_command_log(lines: int = 50) -> str:
    '''
    Read the most recent lines from Datamine Studio RM's native Command.log file
    located in %APPDATA%/Datamine/StudioRM/Command.log.

    Allows the AI agent to inspect recent Datamine CLI diagnostic messages and
    execution output without attaching to COM.

    Args:
        lines: Number of trailing log lines to retrieve (default 50).

    Returns:
        JSON object with 'log_path', 'line_count', and 'content'.
    '''
    log_path = CommandLogCapture.default_log_path()
    if not os.path.exists(log_path):
        return json.dumps({
            'error': f'Command.log not found at {log_path}',
            'log_path': log_path,
        }, indent=2)

    try:
        with open(log_path, 'r', encoding='utf-8', errors='replace') as f:
            all_lines = f.readlines()
        tail = all_lines[-lines:] if len(all_lines) > lines else all_lines
        return json.dumps({
            'log_path': log_path,
            'line_count': len(tail),
            'content': ''.join(tail),
        }, indent=2)
    except Exception as e:
        return json.dumps({'error': str(e), 'log_path': log_path}, indent=2)


# ---------------------------------------------------------------------------
# Tool: assess_workflow_mode
# ---------------------------------------------------------------------------

@mcp.tool()
def assess_workflow_mode(
    task_description: str,
    commands: Optional[List[str]] = None,
    preferred_format: str = '',
    repeated_blocks: int = 0,
    require_zero_python: bool = False,
) -> str:
    '''
    Assess whether a Studio RM workflow fits Pure .mac, offline Hybrid (.mac + Python),
    Pure Python/COM (.ipynb), or a Manual Studio RM GUI step.

    Args:
        task_description: Plain-language description of the workflow requirements.
        commands: Optional list of Datamine command names involved (e.g. ["mgsort", "intext"]).
        preferred_format: Optional user preference ("mac", "ipynb", "hybrid").
        repeated_blocks: Optional count of repeated process blocks (>= 5 triggers soft warning).
        require_zero_python: Set True if zero Python runtime dependency is mandatory.

    Returns:
        JSON object with 'recommended_mode', 'alternatives', 'reasons',
        'soft_triggers', 'suggested_tools', and 'guidance'.
    '''
    result = _assess_workflow_mode(
        task_description=task_description,
        commands=commands,
        preferred_format=preferred_format or None,
        repeated_blocks=repeated_blocks,
        require_zero_python=require_zero_python,
    )
    return json.dumps(result, indent=2)


# ---------------------------------------------------------------------------
# Tool: parse_macro
# ---------------------------------------------------------------------------

def _load_macro_input_json(
    file_path: str,
    macro_text: str,
) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    '''Validate mutually exclusive file_path / macro_text and return (source_text, abs_path, err_json).'''
    try:
        source_text, abs_path = resolve_macro_source(file_path=file_path, macro_text=macro_text)
        return source_text, abs_path, None
    except FileNotFoundError as e:
        return None, None, json.dumps({'error': str(e), 'file_path': file_path}, indent=2)
    except ValueError as e:
        return None, None, json.dumps({'error': str(e)}, indent=2)


def _resolve_step_type(step: Dict[str, Any]) -> str:
    step_type = str(step.get('type', '')).strip().lower()
    if not step_type and (step.get('command_name') or step.get('command') or step.get('name')):
        return 'command'
    return step_type


def _handle_field_read_step(mb: MacroBuilder, step: Dict[str, Any]) -> None:
    kw: Dict[str, Any] = {}
    if 'exists_var' in step:
        kw['exists_var'] = step['exists_var']
    if 'recs_var' in step:
        kw['recs_var'] = step['recs_var']
    mb.field_read(step['filename'], step['record'], step['fields'], **kw)


def _handle_if_step(mb: MacroBuilder, step: Dict[str, Any]) -> None:
    then_steps = step.get('then_steps', step.get('steps', []))
    with mb.if_(step['condition']):
        _apply_macro_steps(mb, then_steps)
    for branch in step.get('elseif_branches', []):
        with mb.elseif_(branch['condition']):
            _apply_macro_steps(mb, branch.get('steps', []))
    else_steps = step.get('else_steps')
    if else_steps:
        with mb.else_():
            _apply_macro_steps(mb, else_steps)


def _make_stdin_step_handler(step_type: str) -> Callable[[MacroBuilder, Dict[str, Any]], None]:
    def _handler(mb: MacroBuilder, step: Dict[str, Any]) -> None:
        args = dict(step.get('args') or {})
        for k, v in step.items():
            if k not in ('type', 'args'):
                args.setdefault(k, v)
        try:
            getattr(mb, step_type)(**args)
        except (ValueError, TypeError):
            mb.process(
                step_type,
                stdin_lines=args.pop('stdin_lines', None),
                **{k: v for k, v in args.items() if k.endswith(('_i', '_o', '_f', '_p'))},
            )
    return _handler


def _handle_command_or_process_step(mb: MacroBuilder, step: Dict[str, Any], *, try_cmd_proxy: bool) -> None:
    cmd_name = step.get('command_name') or step.get('command') or step.get('name')
    if not cmd_name:
        raise ValueError("Command/process step requires 'command_name' or 'name'.")
    args = dict(step.get('args') or {})
    positional = step.get('positional') or []
    stdin_lines = step.get('stdin_lines')
    if try_cmd_proxy and stdin_lines is None and not positional:
        proxy_args = dict(args)
        if step.get('retrieval') is not None:
            proxy_args.setdefault('retrieval', step['retrieval'])
        try:
            getattr(mb.cmd, str(cmd_name))(**proxy_args)
            return
        except (AttributeError, ValueError, TypeError):
            pass
    mb.process(
        str(cmd_name),
        *positional,
        params=step.get('params'),
        stdin_lines=stdin_lines,
        arguments=step.get('arguments'),
        retrieval=step.get('retrieval'),
        **args,
    )


_STEP_HANDLERS: Dict[str, Callable[[MacroBuilder, Dict[str, Any]], None]] = {
    'comment': lambda mb, s: mb.comment(str(s.get('text', s.get('content', ''))), style=s.get('style')),
    'blank': lambda mb, s: mb.blank(),
    'let': lambda mb, s: mb.let(s['name'], s['value'], quote=s.get('quote')),
    'echo': lambda mb, s: mb.echo(s.get('message', s.get('text', s.get('content', '')))),
    'label': lambda mb, s: mb.label(s['name'], comment=s.get('comment', '')),
    'goto': lambda mb, s: mb.goto(s.get('label', s.get('target', ''))),
    'if_goto': lambda mb, s: mb.if_goto(s['condition'], s.get('label', s.get('target', ''))),
    'gosub': lambda mb, s: mb.gosub(s.get('label', s.get('target', ''))),
    'return': lambda mb, s: mb.return_(),
    'onerr_goto': lambda mb, s: mb.onerr_goto(s.get('label', s.get('target', ''))),
    'file_check': lambda mb, s: mb.file_check(s['exists_var'], s['filename'], recs_var=s.get('recs_var')),
    'field_read': _handle_field_read_step,
    'if': _handle_if_step,
    'command': lambda mb, s: _handle_command_or_process_step(mb, s, try_cmd_proxy=True),
    'process': lambda mb, s: _handle_command_or_process_step(mb, s, try_cmd_proxy=False),
    'raw': lambda mb, s: mb.raw(s.get('lines', s.get('content', s.get('text', '')))),
    **{
        stype: _make_stdin_step_handler(stype)
        for stype in ('extra', 'inpfil', 'protom', 'output', 'picrec', 'opsys')
    },
}


def _apply_macro_steps(mb: MacroBuilder, steps: list) -> None:
    '''Translate declarative MCP step dicts onto a MacroBuilder instance.'''
    for step in steps:
        if not isinstance(step, dict):
            raise ValueError(f'Each step must be a dict, got {type(step).__name__}.')
        step_type = _resolve_step_type(step)
        handler = _STEP_HANDLERS.get(step_type)
        if handler is None:
            raise ValueError(f'Unsupported macro step type: {step_type!r}')
        handler(mb, step)


def _render_macro_steps_fallback(
    steps: list,
    indent_depth: int = 0,
    indent: int = 2,
) -> List[str]:
    '''
    Recursive fallback renderer used when strict MacroBuilder invariants fail
    (e.g. >8-char macro_name, <Tab>, or >256-char line inside raw/if blocks)
    so build_macro() preserves offending lines for lint_report reporting.
    '''
    prefix = ' ' * (indent * indent_depth)
    out: List[str] = []
    for st in steps:
        if not isinstance(st, dict):
            raise ValueError(f'Each step must be a dict, got {type(st).__name__}.')
        stype = _resolve_step_type(st)
        if stype == 'raw':
            raw_val = st.get('lines', st.get('content', st.get('text', '')))
            raw_lines = raw_val.splitlines() if isinstance(raw_val, str) else [str(x) for x in raw_val]
            for ln in raw_lines:
                out.append(f'{prefix}{ln}' if ln else '')
        elif stype == 'if':
            cond = str(st['condition']).strip()
            out.append(f'{prefix}!IF {cond}, THEN')
            then_steps = st.get('then_steps', st.get('steps', []))
            out.extend(_render_macro_steps_fallback(then_steps, indent_depth + 1, indent))
            for branch in st.get('elseif_branches', []):
                b_cond = str(branch['condition']).strip()
                out.append(f'{prefix}!ELSEIF {b_cond}, THEN')
                out.extend(_render_macro_steps_fallback(branch.get('steps', []), indent_depth + 1, indent))
            else_steps = st.get('else_steps')
            if else_steps:
                out.append(f'{prefix}!ELSE')
                out.extend(_render_macro_steps_fallback(else_steps, indent_depth + 1, indent))
            out.append(f'{prefix}!ENDIF')
        else:
            sub = MacroBuilder('TMP_LINT', locdboff=False, indent=indent)
            _apply_macro_steps(sub, [st])
            for ln in sub.lines:
                out.append(f'{prefix}{ln}' if ln else '')
    return out


@mcp.tool()
def parse_macro(file_path: str = '', macro_text: str = '') -> str:
    '''
    Parse a classic Datamine (.mac) file or inline macro text offline into a
    line-anchored MacroDocument intermediate representation (IR).

    Provide exactly one of `file_path` or `macro_text` (mutually exclusive).

    Args:
        file_path: Path to an existing .mac file on disk.
        macro_text: Raw classic .mac source text.

    Returns:
        JSON representation of MacroDocument (preamble, macros, epilogue,
        diagnostics), or a JSON object with an 'error' key on invalid input.
    '''
    source_text, abs_path, err_json = _load_macro_input_json(file_path, macro_text)
    if err_json is not None:
        return err_json

    try:
        doc = _parse_macro(source_text, source_path=abs_path)
        return json.dumps(doc.to_dict(), indent=2)
    except Exception as e:
        return json.dumps({'error': str(e)}, indent=2)


# ---------------------------------------------------------------------------
# Tool: lint_macro
# ---------------------------------------------------------------------------

@mcp.tool()
def lint_macro(file_path: str = '', macro_text: str = '') -> str:
    '''
    Lint a classic Datamine (.mac) file or inline macro text offline for syntax,
    schema, and capability diagnostics across error, warning, and info levels.

    Provide exactly one of `file_path` or `macro_text` (mutually exclusive).

    Args:
        file_path: Path to an existing .mac file on disk.
        macro_text: Raw classic .mac source text.

    Returns:
        JSON LintReport with 'valid', 'error_count', 'warning_count',
        'info_count', 'source_path', 'line_count', 'macro_names', and
        'diagnostics', or an 'error' key on invalid input.
    '''
    source_text, abs_path, err_json = _load_macro_input_json(file_path, macro_text)
    if err_json is not None:
        return err_json

    try:
        report = _lint_macro(source_text, source_path=abs_path)
        return json.dumps(report.to_dict(), indent=2)
    except Exception as e:
        return json.dumps({'error': str(e)}, indent=2)


# ---------------------------------------------------------------------------
# Tool: build_macro
# ---------------------------------------------------------------------------

@mcp.tool()
def build_macro(
    macro_name: str,
    steps: list,
    output_path: str = '',
    locdboff: bool = True,
    strict_lint: bool = True,
) -> str:
    '''
    Build a classic Datamine (.mac) macro from structured steps, lint it offline,
    and optionally write it to disk when lint-gated validation passes.

    Args:
        macro_name: Name of the !START <name> macro block (1-8 chars).
        steps: List of declarative step dicts (comment, blank, let, echo,
               command, process, extra, inpfil, protom, output, picrec, opsys,
               label, goto, if_goto, gosub, return, onerr_goto, file_check,
               field_read, if, raw).
        output_path: Optional file path to save the .mac file. Empty string skips disk write.
        locdboff: Emit !LOCDBOFF immediately after !START (default True).
        strict_lint: When True (default), block writing to output_path if any
                     error-severity lint diagnostic is present.

    Returns:
        JSON object with 'macro_text', 'saved', 'output_path', 'lint_report',
        'line_count', and 'next_steps'.
    '''
    try:
        if not isinstance(steps, list):
            return json.dumps({'error': f'steps must be a list, got {type(steps).__name__}.'}, indent=2)

        try:
            mb = MacroBuilder(macro_name, locdboff=locdboff)
            _apply_macro_steps(mb, steps)
            macro_text = mb.render()
        except ValueError:
            # Fallback assembly when macro_name > 8 chars or a (possibly nested) step violates
            # hard line/tab limits so build_macro still returns lint_report + strict_lint gate.
            body_lines = _render_macro_steps_fallback(steps)
            header = f'!START {macro_name}'
            rendered = [header]
            if locdboff:
                rendered.append('!LOCDBOFF')
            rendered.extend(body_lines)
            rendered.append('!END')
            macro_text = '\n'.join(rendered) + '\n'

        report = _lint_macro(macro_text)
        requested_out = output_path.strip() if isinstance(output_path, str) else ''
        abs_out = os.path.abspath(requested_out) if requested_out else ''
        saved = False
        next_steps: List[str] = []

        if requested_out:
            if strict_lint and not report.is_valid:
                saved = False
                next_steps.append(
                    f'Write blocked by strict_lint=True due to {report.error_count} lint error(s).'
                )
                for diag in report.errors:
                    next_steps.append(
                        f'Fix line {diag.line} [{diag.code}]: {diag.hint or diag.message}'
                    )
            else:
                parent = os.path.dirname(abs_out)
                if parent:
                    os.makedirs(parent, exist_ok=True)
                with open(abs_out, 'w', encoding='utf-8', newline='\n') as fh:
                    fh.write(macro_text)
                saved = True
                next_steps.append(f'Saved macro to {abs_out}.')
                next_steps.append(
                    f'Execute inside Studio RM via !XRUN {macro_name} with SYSFILE>{os.path.basename(abs_out)}.'
                )
        else:
            if not report.is_valid:
                for diag in report.errors:
                    next_steps.append(
                        f'Fix line {diag.line} [{diag.code}]: {diag.hint or diag.message}'
                    )
            else:
                next_steps.append('Pass output_path to write the validated .mac file to disk.')

        if report.warning_count > 0:
            next_steps.append(f'Review {report.warning_count} lint warning(s) in lint_report.')
        if report.info_count > 0:
            next_steps.append(f'Note {report.info_count} Hybrid capability hint(s) in lint_report.')

        return json.dumps({
            'macro_text': macro_text,
            'saved': saved,
            'output_path': abs_out,
            'lint_report': report.to_dict(),
            'line_count': len(macro_text.splitlines()),
            'next_steps': next_steps,
        }, indent=2)
    except Exception as e:
        return json.dumps({'error': str(e)}, indent=2)


# ---------------------------------------------------------------------------
# Tool: convert_macro
# ---------------------------------------------------------------------------

@mcp.tool()
def convert_macro(
    file_path: str = '',
    macro_text: str = '',
    target: str = 'python',
    output_path: str = '',
    macro_name: str = '',
    strict: bool = False,
) -> str:
    '''
    Convert a classic Datamine (.mac) file or inline macro text offline into
    either a COM Python script (.py) or a NotebookBuilder Jupyter notebook (.ipynb).

    Provide exactly one of `file_path` or `macro_text` (mutually exclusive).

    Args:
        file_path: Path to an existing .mac file on disk.
        macro_text: Raw classic .mac source text.
        target: Output format: 'python' or 'notebook'.
        output_path: Optional output path to save the converted .py or .ipynb file.
        macro_name: Optional single macro name to convert from a multi-macro library.
        strict: If True, raise an error on interactive/unstructured/unknown constructs.

    Returns:
        JSON object with 'target', 'saved', 'output_path', 'code_or_summary',
        'warnings', and 'stats', or {'error': ...} on invalid input/failure.
    '''
    source_text, abs_path, err_json = _load_macro_input_json(file_path, macro_text)
    if err_json is not None:
        return err_json

    norm_target = (target or '').strip().lower()
    if norm_target not in ('python', 'notebook'):
        return json.dumps({
            'error': f"Invalid target {target!r}. Expected 'python' or 'notebook'.",
        }, indent=2)

    resolved_macro_name = macro_name.strip() if isinstance(macro_name, str) and macro_name.strip() else None
    resolved_out = output_path.strip() if isinstance(output_path, str) and output_path.strip() else None

    try:
        if norm_target == 'python':
            res = _macro_to_python(
                source_text,
                macro_name=resolved_macro_name,
                strict=strict,
                source_path=abs_path,
            )
            code_or_summary = res.code or ''
        else:
            res = _macro_to_notebook(
                source_text,
                macro_name=resolved_macro_name,
                strict=strict,
                output_path=resolved_out,
                source_path=abs_path,
            )
            nb_cells = res.notebook.get('cells', []) if res.notebook else []
            md_count = sum(1 for c in nb_cells if c.get('cell_type') == 'markdown')
            code_count = sum(1 for c in nb_cells if c.get('cell_type') == 'code')
            code_or_summary = (
                f'Generated Jupyter notebook with {len(nb_cells)} cell(s) '
                f'({md_count} markdown, {code_count} code).'
            )

        saved = False
        saved_path = None
        if resolved_out:
            saved_path = res.save(resolved_out)
            saved = True

        return json.dumps({
            'target': norm_target,
            'saved': saved,
            'output_path': saved_path,
            'code_or_summary': code_or_summary,
            'warnings': [w.to_dict() for w in res.warnings],
            'stats': res.stats,
        }, indent=2)
    except Exception as e:
        return json.dumps({'error': str(e)}, indent=2)


# ---------------------------------------------------------------------------
# Tool: run_and_diagnose_macro
# ---------------------------------------------------------------------------

@mcp.tool()
def run_and_diagnose_macro(
    file_path: str = '',
    macro_text: str = '',
    macro_name: str = '',
    mode: str = 'both',
    lint_first: bool = True,
    timeout: int = 120,
    sandbox_dir: str = '',
) -> str:
    '''
    Lint, stage, and execute a classic Datamine (.mac) macro headlessly
    out-of-process against the active Datamine Studio RM session.

    Provide exactly one of `file_path` or `macro_text` (mutually exclusive).

    Args:
        file_path: Path to an existing .mac file on disk.
        macro_text: Raw classic .mac source text.
        macro_name: Target !START macro name inside a multi-macro library.
        mode: Execution mode: 'both' (default: !NOXRUN then !XRUN), 'noxrun', or 'xrun'.
        lint_first: Run offline MacroLinter gate before spawning COM (default True).
        timeout: Maximum execution timeout in seconds (default 120).
        sandbox_dir: Optional sandbox working directory (e.g. "tutorials/test_sandbox").

    Returns:
        JSON MacroRunResult with 'success', 'stage', 'macro_name', 'duration',
        'lint_diagnostics', 'noxrun_log_delta', 'xrun_log_delta', 'dm_errors',
        'dm_warnings', 'error_type', and 'summary'.
    '''
    res = _run_macro(
        file_path=file_path if isinstance(file_path, str) and file_path.strip() else None,
        macro_text=macro_text if isinstance(macro_text, str) and macro_text.strip() else None,
        macro_name=macro_name if isinstance(macro_name, str) and macro_name.strip() else None,
        mode=mode,
        lint_first=lint_first,
        timeout=timeout,
        sandbox_dir=sandbox_dir if isinstance(sandbox_dir, str) and sandbox_dir.strip() else None,
    )
    return json.dumps(res.to_dict(), indent=2)


# ---------------------------------------------------------------------------
# MCP Resources: dmstudio skill & progressive-disclosure references
# ---------------------------------------------------------------------------

@mcp.resource(
    uri="resource://dmstudio/skill",
    name="Datamine Studio RM Agent Skill",
    description="Canonical unified dmstudio Agent Skill (environment readiness gate, three-mode workflow routing, and lint-gated authoring).",
    mime_type="text/markdown",
)
def get_skill() -> str:
    '''Retrieve the canonical unified dmstudio SKILL.md document.'''
    return read_skill_markdown()


@mcp.resource(
    uri="resource://dmstudio/references/{topic}",
    name="Datamine Studio RM Skill Reference",
    description="Progressive-disclosure reference docs by topic: mac-syntax, hybrid-handoff, com-notebooks, extra-syntax.",
    mime_type="text/markdown",
)
def get_skill_reference(topic: str) -> str:
    '''Retrieve a progressive-disclosure reference document for the active workflow branch.'''
    return read_reference_markdown(topic)


@mcp.resource(
    uri="resource://dmstudio/agent-rules",
    name="Datamine Studio RM AI Agent Rules (Legacy Alias)",
    description="Legacy alias for resource://dmstudio/skill returning the unified dmstudio Agent Skill.",
    mime_type="text/markdown",
)
def get_agent_rules() -> str:
    '''Legacy alias for get_skill() returning the unified dmstudio SKILL.md document.'''
    return read_skill_markdown()


# ---------------------------------------------------------------------------
# MCP Prompts: dmstudio-workflow & legacy dmstudio-rules alias
# ---------------------------------------------------------------------------

@mcp.prompt(
    name="dmstudio-workflow",
    title="Datamine Studio RM Workflow Skill",
    description="Inject the unified macro-first dmstudio Agent Skill and progressive-disclosure reference map into context.",
)
def dmstudio_workflow() -> list:
    '''Provide the canonical dmstudio Agent Skill as a prompt message.'''
    content = read_skill_markdown()
    return [
        {
            "role": "user",
            "content": (
                "Follow the unified dmstudio workflow skill below (load branch references via "
                "resource://dmstudio/references/{topic} for mac-syntax, hybrid-handoff, "
                f"com-notebooks, or extra-syntax only as needed):\n\n{content}"
            ),
        }
    ]


@mcp.prompt(
    name="dmstudio-rules",
    title="Datamine Studio RM AI Rules (Legacy Alias)",
    description="Legacy alias for dmstudio-workflow injecting the unified dmstudio Agent Skill into context.",
)
def dmstudio_rules() -> list:
    '''Legacy alias for dmstudio_workflow().'''
    return dmstudio_workflow()


# ---------------------------------------------------------------------------
# Installer & Entry point
# ---------------------------------------------------------------------------


def install_mcp_config():
    '''Registers the MCP server in Claude Desktop config and prints setup info.'''
    appdata = os.environ.get('APPDATA')
    if not appdata:
        print("Error: APPDATA environment variable not found. Cannot auto-install Claude Desktop config.")
        return False

    config_dir = os.path.join(appdata, 'Claude')
    config_path = os.path.join(config_dir, 'claude_desktop_config.json')

    # Ensure config directory exists
    os.makedirs(config_dir, exist_ok=True)

    # Load existing or initialize new config
    config = {}
    if os.path.exists(config_path):
        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                config = json.load(f)
        except Exception as e:
            print(f"Warning: Failed to parse existing Claude Desktop config: {e}. Starting fresh.")

    if 'mcpServers' not in config:
        config['mcpServers'] = {}

    # Register the server with the absolute path of the current python interpreter
    config['mcpServers']['dmstudio'] = {
        'command': sys.executable,
        'args': ['-m', 'dmstudio.mcp_server']
    }

    try:
        with open(config_path, 'w', encoding='utf-8') as f:
            json.dump(config, f, indent=2)
        print(f"Successfully auto-configured Claude Desktop!")
        print(f"Config file updated: {config_path}")
    except Exception as e:
        print(f"Error writing to Claude Desktop config file: {e}")
        return False
    return True


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Datamine Studio RM MCP Server")
    parser.add_argument("--install", action="store_true", help="Install/register this MCP server on the host machine")
    parser.add_argument("--install-skills", action="store_true", help="Install AI agent skill markdown files into the current workspace (.agents/skills/)")
    args = parser.parse_args()

    if args.install_skills:
        try:
            res = _install_skill()
            print(f"Installed dmstudio skill to: {res['skill_dir']}")
            sys.exit(0)
        except Exception as e:
            print("Error: {}".format(e))
            sys.exit(1)
    elif args.install:
        success = install_mcp_config()
        print("\nConfiguration for other IDEs / AI harnesses (e.g. Cursor, Windsurf, Antigravity, etc.):")
        print("Add a command-type MCP server with the following settings:")
        print("  Name: dmstudio")
        print("  Command: {} -m dmstudio.mcp_server".format(sys.executable))
        sys.exit(0 if success else 1)
    else:
        mcp.run(transport='stdio')

if __name__ == '__main__':
    main()
