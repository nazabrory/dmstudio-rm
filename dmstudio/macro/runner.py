'''
dmstudio.macro.runner
---------------------

Out-of-process headless classic Datamine (.mac) macro runner.

Follows ADR-0002 COM isolation: importing this module (or dmstudio.macro /
dmstudio.mcp_server) never imports win32com or attaches to Studio RM COM.
Live COM execution occurs strictly inside a dedicated short-lived subprocess.
'''

from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
import json
import os
import shutil
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Tuple
import uuid

from dmstudio.macro.linter import lint_macro
from dmstudio.macro.model import IfBlock, MacroBlock, MacroNode, RawStatement
from dmstudio.macro.parser import parse_macro
from dmstudio.output_capture import CommandLogCapture, classify_log_delta

JSON_START_SENTINEL = '===DMSTUDIO_MACRO_RUNNER_JSON_START==='
JSON_END_SENTINEL = '===DMSTUDIO_MACRO_RUNNER_JSON_END==='
SYSFILE_MAX_CHARS = 56
VALID_MODES = ('both', 'noxrun', 'xrun')


@dataclass
class MacroRunResult:
    '''Structured diagnostic result from headless .mac execution.'''

    success: bool
    stage: str
    macro_name: str = ''
    duration: float = 0.0
    lint_diagnostics: List[Dict[str, Any]] = field(default_factory=list)
    noxrun_log_delta: str = ''
    xrun_log_delta: str = ''
    dm_errors: List[str] = field(default_factory=list)
    dm_warnings: List[str] = field(default_factory=list)
    error_type: Optional[str] = None
    summary: str = ''

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def __bool__(self) -> bool:
        return self.success


def _resolve_default_sandbox() -> Optional[str]:
    '''Locates tutorials/test_sandbox if present in repository root.'''
    cur = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(os.path.dirname(cur))
    sandbox = os.path.join(root, 'tutorials', 'test_sandbox')
    if os.path.isdir(sandbox):
        return sandbox
    return None


def _load_macro_source(
    file_path: Optional[str],
    macro_text: Optional[str],
    macro_name: Optional[str],
    start_time: float,
) -> Tuple[Optional[str], Optional[str], Optional[MacroRunResult]]:
    '''Validate mutually exclusive file_path / macro_text and load source text.'''
    has_file = bool(isinstance(file_path, str) and file_path.strip())
    has_text = bool(isinstance(macro_text, str) and macro_text.strip())
    name_hint = macro_name.strip() if isinstance(macro_name, str) else ''

    if has_file and has_text:
        return None, None, MacroRunResult(
            success=False,
            stage='preflight',
            macro_name=name_hint,
            duration=time.monotonic() - start_time,
            error_type='INVALID_INPUT',
            summary='Provide either file_path or macro_text, not both.',
        )
    if not has_file and not has_text:
        return None, None, MacroRunResult(
            success=False,
            stage='preflight',
            macro_name=name_hint,
            duration=time.monotonic() - start_time,
            error_type='INVALID_INPUT',
            summary='Provide exactly one of file_path or macro_text.',
        )

    if has_file:
        abs_path = os.path.abspath(file_path.strip())
        if not os.path.isfile(abs_path):
            return None, None, MacroRunResult(
                success=False,
                stage='preflight',
                macro_name=name_hint,
                duration=time.monotonic() - start_time,
                error_type='FILE_NOT_FOUND',
                summary=f'Macro file not found: {file_path}',
            )
        with open(abs_path, 'r', encoding='utf-8', errors='replace') as fh:
            return fh.read(), abs_path, None

    return macro_text, None, None


def _iter_block_nodes(nodes: List[MacroNode]):
    '''Yield all AST nodes in a block, descending into IfBlock branches.'''
    for node in nodes:
        yield node
        if isinstance(node, IfBlock):
            yield from _iter_block_nodes(node.then_body)
            for branch in node.elseif_branches:
                yield from _iter_block_nodes(branch.body)
            yield from _iter_block_nodes(node.else_body)


def _has_nested_macro_call(block: MacroBlock) -> bool:
    '''Return True if block contains nested !RUN or !XRUN directives.'''
    for node in _iter_block_nodes(block.statements):
        if isinstance(node, RawStatement):
            directive = (node.directive or '').strip().upper()
            if directive in ('!RUN', '!XRUN'):
                return True
    return False


def _resolve_target_macro(
    doc_macros: List[MacroBlock],
    macro_name: Optional[str],
) -> Tuple[Optional[MacroBlock], str, Optional[str]]:
    '''Resolve target MacroBlock and name, returning (block, name, error_message).'''
    if isinstance(macro_name, str) and macro_name.strip():
        requested = macro_name.strip()
        for blk in doc_macros:
            if blk.name == requested:
                return blk, requested, None
        available = ', '.join(m.name for m in doc_macros) if doc_macros else '<none>'
        return None, requested, f"Macro {requested!r} not found. Available macros: {available}."

    if not doc_macros:
        return None, '', 'No !START ... !END macro block found in input.'

    first = doc_macros[0]
    return first, first.name, None


def _parse_subprocess_report(
    proc: subprocess.CompletedProcess,
    resolved_name: str,
    lint_diags: List[Dict[str, Any]],
    start_time: float,
) -> MacroRunResult:
    '''Parse JSON sentinel payload returned by the runner subprocess.'''
    if proc.returncode != 0 and not proc.stdout.strip():
        return MacroRunResult(
            success=False,
            stage='subprocess',
            macro_name=resolved_name,
            duration=time.monotonic() - start_time,
            lint_diagnostics=lint_diags,
            error_type='SUBPROCESS_CRASH',
            summary=f'Macro runner crashed with code {proc.returncode}: {proc.stderr}',
        )

    raw_stdout = proc.stdout
    start_idx = raw_stdout.find(JSON_START_SENTINEL)
    end_idx = raw_stdout.rfind(JSON_END_SENTINEL)

    if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
        payload = raw_stdout[start_idx + len(JSON_START_SENTINEL):end_idx].strip()
    else:
        if proc.returncode != 0:
            return MacroRunResult(
                success=False,
                stage='subprocess',
                macro_name=resolved_name,
                duration=time.monotonic() - start_time,
                lint_diagnostics=lint_diags,
                error_type='SUBPROCESS_CRASH',
                summary=f'Macro runner crashed with code {proc.returncode}: {proc.stderr or proc.stdout}',
            )
        payload = raw_stdout.strip()

    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        return MacroRunResult(
            success=False,
            stage='subprocess',
            macro_name=resolved_name,
            duration=time.monotonic() - start_time,
            lint_diagnostics=lint_diags,
            error_type='OUTPUT_PARSE_ERROR',
            summary=f'Unparseable runner output: {proc.stdout}\nErrors: {proc.stderr}',
        )

    return MacroRunResult(
        success=bool(data.get('success', False)),
        stage=str(data.get('stage', 'xrun')),
        macro_name=str(data.get('macro_name', resolved_name)),
        duration=time.monotonic() - start_time,
        lint_diagnostics=lint_diags,
        noxrun_log_delta=str(data.get('noxrun_log_delta', '')),
        xrun_log_delta=str(data.get('xrun_log_delta', '')),
        dm_errors=list(data.get('dm_errors', [])),
        dm_warnings=list(data.get('dm_warnings', [])),
        error_type=data.get('error_type'),
        summary=str(data.get('summary', '')),
    )


def run_and_diagnose_macro(
    file_path: Optional[str] = None,
    macro_text: Optional[str] = None,
    macro_name: Optional[str] = None,
    mode: str = 'both',
    lint_first: bool = True,
    timeout: int = 120,
    sandbox_dir: Optional[str] = None,
    custom_log_path: Optional[str] = None,
) -> MacroRunResult:
    '''
    Validate, stage, and execute a classic Datamine (.mac) macro out-of-process
    against an active Datamine Studio RM session.

    Parameters:
    -----------
    file_path: str, optional
        Path to an existing .mac file (mutually exclusive with macro_text).
    macro_text: str, optional
        Raw classic .mac source text (mutually exclusive with file_path).
    macro_name: str, optional
        Target !START macro name inside a multi-macro library. Defaults to first macro.
    mode: str, optional
        Execution mode: 'both' (default: !NOXRUN then !XRUN), 'noxrun', or 'xrun'.
    lint_first: bool, optional
        Run offline MacroLinter gate before spawning Studio RM COM (default True).
    timeout: int, optional
        Maximum execution timeout in seconds (default 120).
    sandbox_dir: str, optional
        Working directory for staging and execution. Defaults to tutorials/test_sandbox/.
    custom_log_path: str, optional
        Custom Command.log path for offline testing.

    Returns:
    --------
    MacroRunResult
        Structured diagnostic report covering lint, !NOXRUN, !XRUN, and errors.
    '''
    start_time = time.monotonic()

    norm_mode = (mode or '').strip().lower() if isinstance(mode, str) else ''
    if norm_mode not in VALID_MODES:
        return MacroRunResult(
            success=False,
            stage='preflight',
            macro_name=macro_name.strip() if isinstance(macro_name, str) else '',
            duration=time.monotonic() - start_time,
            error_type='INVALID_INPUT',
            summary=f"Invalid mode {mode!r}. Expected one of: {', '.join(VALID_MODES)}.",
        )

    source_text, abs_path, load_err = _load_macro_source(
        file_path=file_path,
        macro_text=macro_text,
        macro_name=macro_name,
        start_time=start_time,
    )
    if load_err is not None:
        return load_err

    doc = parse_macro(source_text, source_path=abs_path)
    target_block, resolved_name, target_err = _resolve_target_macro(doc.macros, macro_name)

    lint_diags: List[Dict[str, Any]] = []
    if lint_first:
        report = lint_macro(source_text, source_path=abs_path)
        lint_diags = [d.to_dict() for d in report.diagnostics]
        if not report.is_valid:
            first_err = report.errors[0]
            return MacroRunResult(
                success=False,
                stage='lint',
                macro_name=resolved_name,
                duration=time.monotonic() - start_time,
                lint_diagnostics=lint_diags,
                error_type='LINT_ERROR',
                summary=(
                    f'Offline lint failed with {report.error_count} error(s); '
                    f'first at line {first_err.line} [{first_err.code}]: {first_err.message}'
                ),
            )

    if target_err is not None or target_block is None:
        return MacroRunResult(
            success=False,
            stage='preflight',
            macro_name=resolved_name,
            duration=time.monotonic() - start_time,
            lint_diagnostics=lint_diags,
            error_type='INVALID_INPUT',
            summary=target_err or 'Unable to resolve target macro.',
        )

    if any(ch.isspace() or ch == '\\' for ch in resolved_name):
        return MacroRunResult(
            success=False,
            stage='preflight',
            macro_name=resolved_name,
            duration=time.monotonic() - start_time,
            lint_diagnostics=lint_diags,
            error_type='INVALID_INPUT',
            summary=f'Invalid macro_name {resolved_name!r}: must not contain whitespace or backslashes.',
        )

    if sandbox_dir is not None and not os.path.isdir(sandbox_dir):
        return MacroRunResult(
            success=False,
            stage='preflight',
            macro_name=resolved_name,
            duration=time.monotonic() - start_time,
            lint_diagnostics=lint_diags,
            error_type='FILE_NOT_FOUND',
            summary=f'Sandbox directory not found: {sandbox_dir}',
        )

    effective_mode = norm_mode
    skip_note = ''
    if _has_nested_macro_call(target_block):
        if norm_mode == 'noxrun':
            return MacroRunResult(
                success=True,
                stage='noxrun',
                macro_name=resolved_name,
                duration=time.monotonic() - start_time,
                lint_diagnostics=lint_diags,
                noxrun_log_delta='',
                xrun_log_delta='',
                dm_errors=[],
                dm_warnings=[],
                error_type=None,
                summary=(
                    f'Skipped !NOXRUN for macro {resolved_name!r} because nested !RUN/!XRUN '
                    'directives cannot be validated by Studio RM !NOXRUN.'
                ),
            )
        if norm_mode == 'both':
            effective_mode = 'xrun'
            skip_note = (
                f'Skipped !NOXRUN for macro {resolved_name!r} (nested !RUN/!XRUN detected); '
                'proceeded directly to !XRUN.'
            )

    target_sandbox = (
        os.path.abspath(sandbox_dir)
        if sandbox_dir
        else (_resolve_default_sandbox() or (os.path.dirname(abs_path) if abs_path else None) or os.getcwd())
    )

    staged_name = f'dm_{uuid.uuid4().hex[:8]}.mac'
    if len(staged_name) > SYSFILE_MAX_CHARS:
        raise RuntimeError(f'Internal error: staged filename exceeds {SYSFILE_MAX_CHARS} chars')
    staged_path = os.path.join(target_sandbox, staged_name)

    env = os.environ.copy()
    env['PYTHONUTF8'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    pkg_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    existing_pythonpath = env.get('PYTHONPATH', '')
    env['PYTHONPATH'] = f'{pkg_dir}{os.pathsep}{existing_pythonpath}' if existing_pythonpath else pkg_dir

    cmd = [
        sys.executable,
        '-m',
        'dmstudio.macro.runner',
        staged_name,
        resolved_name,
        '--mode',
        effective_mode,
        '--staged-path',
        staged_path,
    ]
    if custom_log_path:
        cmd.extend(['--log-path', custom_log_path])

    try:
        with open(staged_path, 'w', encoding='utf-8', newline='\n') as fh:
            fh.write(source_text)

        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace',
                timeout=timeout,
                cwd=target_sandbox,
                env=env,
            )
        except subprocess.TimeoutExpired:
            return MacroRunResult(
                success=False,
                stage='subprocess',
                macro_name=resolved_name,
                duration=time.monotonic() - start_time,
                lint_diagnostics=lint_diags,
                error_type='TIMEOUT',
                summary=f'Macro execution timed out after {timeout} seconds.',
            )
        except Exception as e:
            return MacroRunResult(
                success=False,
                stage='subprocess',
                macro_name=resolved_name,
                duration=time.monotonic() - start_time,
                lint_diagnostics=lint_diags,
                error_type='SUBPROCESS_ERROR',
                summary=f'Failed to launch macro runner subprocess: {e}',
            )

        res = _parse_subprocess_report(proc, resolved_name, lint_diags, start_time)
        if skip_note:
            res.summary = f'{skip_note} {res.summary}'.strip()
        return res
    finally:
        if os.path.exists(staged_path):
            try:
                os.remove(staged_path)
            except OSError:
                pass


@contextmanager
def _safe_dialog():
    '''Opt-in Win32 modal dismisser inside runner subprocess only.'''
    try:
        from dmstudio.dialog import dialog_dismiss_context
        with dialog_dismiss_context():
            yield
    except Exception:
        yield


def _invoke_stage(
    oScript: Any,
    capture: CommandLogCapture,
    stage: str,
    staged_name: str,
    macro_name: str,
) -> Tuple[bool, str, List[str], List[str], Optional[str], Optional[str]]:
    '''Run a single !NOXRUN or !XRUN command under CommandLogCapture.'''
    capture.mark()
    try:
        oScript.Parsecommand(f'{stage} {staged_name} {macro_name}')
    except Exception as e:
        delta = capture.get_delta()
        return False, delta, [str(e)], [], 'COM_ERROR', f'!{stage.upper()} raised COM error for macro {macro_name!r}: {e}'

    delta = capture.get_delta()
    ok, errs, warns = classify_log_delta(delta)
    if not ok:
        err_summary = '; '.join(errs) if errs else f'Datamine !{stage.upper()} error detected'
        return False, delta, errs, warns, 'DATAMINE_ERROR', f'!{stage.upper()} failed for macro {macro_name!r}: {err_summary}'
    return True, delta, [], warns, None, None


def _execute_macro_worker(
    staged_name: str,
    macro_name: str,
    mode: str = 'both',
    staged_path: Optional[str] = None,
    custom_log_path: Optional[str] = None,
) -> Dict[str, Any]:
    '''
    In-subprocess execution worker. Attaches to active Studio RM COM session,
    runs !NOXRUN and/or !XRUN under dialog_dismiss_context(), and returns a
    structured diagnostic dictionary from Command.log deltas.
    '''
    capture = CommandLogCapture(log_path=custom_log_path)
    noxrun_delta = ''
    xrun_delta = ''
    noxrun_warns: List[str] = []

    try:
        from dmstudio import initialize
        oScript = initialize.studio('StudioRM', attach_only=True)
    except Exception as e:
        return {
            'success': False,
            'stage': 'noxrun' if mode in ('both', 'noxrun') else 'xrun',
            'macro_name': macro_name,
            'noxrun_log_delta': '',
            'xrun_log_delta': '',
            'dm_errors': [],
            'dm_warnings': [],
            'error_type': 'COM_ERROR',
            'summary': f'Failed to attach to Studio RM COM session: {e}',
        }

    proj_staged_copy: Optional[str] = None
    try:
        active_proj = getattr(oScript, 'ActiveProject', None)
        if active_proj is not None and staged_path and os.path.isfile(staged_path):
            proj_folder = getattr(active_proj, 'Folder', None) or getattr(active_proj, 'Directory', None)
            if proj_folder and os.path.isdir(proj_folder):
                src_dir = os.path.abspath(os.path.dirname(staged_path))
                dst_dir = os.path.abspath(proj_folder)
                if src_dir != dst_dir:
                    proj_staged_copy = os.path.join(dst_dir, staged_name)
                    shutil.copy2(staged_path, proj_staged_copy)

        with _safe_dialog():
            if mode in ('both', 'noxrun'):
                ok, noxrun_delta, errs, noxrun_warns, err_type, summary = _invoke_stage(
                    oScript, capture, 'noxrun', staged_name, macro_name
                )
                if not ok:
                    return {
                        'success': False,
                        'stage': 'noxrun',
                        'macro_name': macro_name,
                        'noxrun_log_delta': noxrun_delta,
                        'xrun_log_delta': '',
                        'dm_errors': errs,
                        'dm_warnings': noxrun_warns,
                        'error_type': err_type,
                        'summary': summary or '',
                    }

            if mode in ('both', 'xrun'):
                ok, xrun_delta, errs, xrun_warns, err_type, summary = _invoke_stage(
                    oScript, capture, 'xrun', staged_name, macro_name
                )
                all_warns = noxrun_warns + xrun_warns
                if not ok:
                    return {
                        'success': False,
                        'stage': 'xrun',
                        'macro_name': macro_name,
                        'noxrun_log_delta': noxrun_delta,
                        'xrun_log_delta': xrun_delta,
                        'dm_errors': errs,
                        'dm_warnings': all_warns,
                        'error_type': err_type,
                        'summary': summary or '',
                    }

                return {
                    'success': True,
                    'stage': 'xrun',
                    'macro_name': macro_name,
                    'noxrun_log_delta': noxrun_delta,
                    'xrun_log_delta': xrun_delta,
                    'dm_errors': [],
                    'dm_warnings': all_warns,
                    'error_type': None,
                    'summary': f'Macro {macro_name!r} completed successfully in Studio RM.',
                }

            return {
                'success': True,
                'stage': 'noxrun',
                'macro_name': macro_name,
                'noxrun_log_delta': noxrun_delta,
                'xrun_log_delta': '',
                'dm_errors': [],
                'dm_warnings': noxrun_warns,
                'error_type': None,
                'summary': f'!NOXRUN syntax check passed for macro {macro_name!r}.',
            }
    finally:
        if proj_staged_copy and os.path.exists(proj_staged_copy):
            try:
                os.remove(proj_staged_copy)
            except OSError:
                pass


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    if hasattr(sys.stderr, 'reconfigure'):
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')

    import argparse
    parser = argparse.ArgumentParser(description='Headless Datamine Classic Macro Runner')
    parser.add_argument('staged_name', help='Staged short ASCII .mac filename')
    parser.add_argument('macro_name', help='Target !START macro name')
    parser.add_argument('--mode', choices=VALID_MODES, default='both')
    parser.add_argument('--staged-path', default=None)
    parser.add_argument('--log-path', default=None)
    args = parser.parse_args()

    result = _execute_macro_worker(
        staged_name=args.staged_name,
        macro_name=args.macro_name,
        mode=args.mode,
        staged_path=args.staged_path,
        custom_log_path=args.log_path,
    )
    print(f'{JSON_START_SENTINEL}\n{json.dumps(result)}\n{JSON_END_SENTINEL}')
