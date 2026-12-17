'''
dmstudio.macro.linter
---------------------

Offline syntax, schema, and capability linter for classic Datamine (.mac) files.

Zero COM dependencies: reuses dmstudio.command_registry, dmstudio.macro.capabilities,
and dmstudio.macro.parser without duplicating process schemas.
'''

import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Pattern, Set, Tuple

from dmstudio import command_registry
from dmstudio.macro.capabilities import (
    FORBIDDEN_MACRO_NAME_CHARS,
    FORBIDDEN_MACRO_NAME_PREFIXES,
    INTERACTIVE_MAC_DIRECTIVES,
    MAC_HARD_LIMITS,
    assess_workflow_mode,
)
from dmstudio.macro.model import (
    BlankLine,
    Comment,
    ExtraBlock,
    FieldDirective,
    FileDirective,
    GotoDirective,
    IfBlock,
    IfSingleLine,
    InpfilBlock,
    LabelDirective,
    LetDirective,
    MacroBlock,
    MacroDocument,
    MacroNode,
    OpsysBlock,
    PicrecBlock,
    ProcessCall,
    ProtomBlock,
    RawStatement,
    iter_block_nodes,
)
from dmstudio.macro.parser import MacroParser, _strip_inline_comment


_MYTH_DIRECTIVE_HINTS = {
    '!LOCVAR': 'Use !LET $NAME#=value to assign macro variables (or !LOCDBOFF for project folder lookup scope).',
    '!LOOP': 'Classic .mac has no !LOOP directive. Use a label (!TOP:), !LET counter, and !IF ..., GOTO TOP.',
    '!ENDLOOP': 'Classic .mac has no !ENDLOOP directive. Close iteration with !IF $LOOP#<=..., GOTO <LABEL>.',
    '!RUNMAC': 'Use !XRUN <macroname>, SYSFILE><file.mac> for external macros or !RUN for database macros.',
    '!ENDM': 'Use !END to terminate a macro block (or !MACEND to stop !MACST recording).',
    '!ECHOON': 'Use !SCRON to restore screen output or !ECHO <message> to print progress.',
    '!ECHOOFF': 'Use !SCROFF (with !HOLD or !ONERR) to divert screen output.',
    '!WAIT': 'Use !PAUSE @DELAY=<n> to pause or !MDEBUG for interactive macro debugging.',
    '!STOP': 'Use !END to terminate the macro or !NOHOLD to abort on fatal error.',
}
_MYTH_DIRECTIVES = frozenset(d.upper() for d in MAC_HARD_LIMITS['myth_directives'])
_INTERACTIVE_DIRECTIVES = frozenset(d.upper() for d in INTERACTIVE_MAC_DIRECTIVES)

_SEQUENTIAL_PREFIX_OVERRIDES = {
    'fields_f': 'f',
    'inmods_i': 'in',
    'priorties_f': 'priorty',
}

_GOSUB_RE = re.compile(r'^!GOSUB\s+([A-Za-z0-9_$-]+)\b', re.IGNORECASE)
_VAR_REF_RE = re.compile(r'\$([A-Za-z0-9_]+)#')
_SCREEN_VAR_RE = re.compile(r'var:\s*(\$[A-Za-z0-9_]+#)', re.IGNORECASE)
_SYSFILE_PROMPT_RE = re.compile(r'SYSFILE>\s*([^\s,]+)', re.IGNORECASE)
_START_ATTACHED_COMMA_RE = re.compile(r'^\s*!START\s+([^\s,]+),', re.IGNORECASE)
_SYSFILE_DIRECTIVE_RE = re.compile(r'^!SYSFILE\s+(\$[A-Za-z0-9_]+#?)\s*=\s*([^\s,]+)', re.IGNORECASE)
_SYSPATH_DIRECTIVE_RE = re.compile(r'^!(VARLOAD|VARSAVE|STKPAR|STKSAV)\s+([^\s,]+)', re.IGNORECASE)

_PROCESS_NODE_TYPES = (ProcessCall, ExtraBlock, InpfilBlock, ProtomBlock, PicrecBlock)


@dataclass
class LintDiagnostic:
    '''Single structured diagnostic emitted by MacroLinter.'''

    code: str
    severity: str  # 'error' | 'warning' | 'info'
    line: int
    message: str
    hint: str = ''

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class LintReport:
    '''Structured lint report across error, warning, and info severities.'''

    diagnostics: List[LintDiagnostic] = field(default_factory=list)
    source_path: Optional[str] = None
    line_count: int = 0
    macro_names: List[str] = field(default_factory=list)

    @property
    def errors(self) -> List[LintDiagnostic]:
        return [d for d in self.diagnostics if d.severity == 'error']

    @property
    def warnings(self) -> List[LintDiagnostic]:
        return [d for d in self.diagnostics if d.severity == 'warning']

    @property
    def infos(self) -> List[LintDiagnostic]:
        return [d for d in self.diagnostics if d.severity == 'info']

    @property
    def error_count(self) -> int:
        return sum(1 for d in self.diagnostics if d.severity == 'error')

    @property
    def warning_count(self) -> int:
        return sum(1 for d in self.diagnostics if d.severity == 'warning')

    @property
    def info_count(self) -> int:
        return sum(1 for d in self.diagnostics if d.severity == 'info')

    @property
    def is_valid(self) -> bool:
        return self.error_count == 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            'valid': self.is_valid,
            'error_count': self.error_count,
            'warning_count': self.warning_count,
            'info_count': self.info_count,
            'source_path': self.source_path,
            'line_count': self.line_count,
            'macro_names': list(self.macro_names),
            'diagnostics': [d.to_dict() for d in self.diagnostics],
        }


def _param_prefix_and_dict(node: Any, pname: str) -> Tuple[str, Dict[str, str]]:
    if pname.endswith(('_i', '_o')):
        return '&', node.files
    if pname.endswith('_f'):
        return '*', node.fields
    if pname.endswith('_p'):
        return '@', node.params
    return '', {}


def _sequential_prefix_and_suffix(list_name: str) -> Tuple[str, str]:
    suffix = list_name.rsplit('_', 1)[-1]
    if list_name in _SEQUENTIAL_PREFIX_OVERRIDES:
        return _SEQUENTIAL_PREFIX_OVERRIDES[list_name], suffix
    stem = list_name[: -(len(suffix) + 1)]
    if stem.endswith('s') and len(stem) > 1:
        stem = stem[:-1]
    return stem, suffix


def _collect_opsys_lines(doc: MacroDocument) -> Set[int]:
    opsys_lines: Set[int] = set()
    for block in doc.macros:
        for node in iter_block_nodes(block.statements):
            if isinstance(node, OpsysBlock):
                opsys_lines.update(range(node.line_start, node.line_end + 1))
    return opsys_lines


def _strip_comment_for_code_scan(line: str) -> str:
    stripped = line.strip()
    if not stripped or stripped.startswith('#') or stripped.upper().startswith('!REM'):
        return ''
    code_part, _ = _strip_inline_comment(line)
    return code_part


class MacroLinter:
    '''Offline linter for classic Datamine Studio RM .mac macro text and files.'''

    def __init__(self, parser: Optional[MacroParser] = None) -> None:
        self._parser = parser or MacroParser()

    def _check_raw_lines(
        self,
        lines: List[str],
        opsys_lines: Set[int],
        diags: List[LintDiagnostic],
    ) -> None:
        line_max = MAC_HARD_LIMITS['line_max_chars']
        allow_tabs = MAC_HARD_LIMITS['allow_tabs']
        sysfile_max = MAC_HARD_LIMITS['sysfile_path_max_chars']

        for line_no, raw_line in enumerate(lines, start=1):
            if not allow_tabs and '\t' in raw_line:
                diags.append(
                    LintDiagnostic(
                        code='TAB_CHARACTER',
                        severity='error',
                        line=line_no,
                        message='Illegal <Tab> character detected; Studio RM macros require space-only indentation.',
                        hint='Replace all <Tab> characters with spaces.',
                    )
                )
            if len(raw_line) > line_max:
                diags.append(
                    LintDiagnostic(
                        code='LINE_TOO_LONG',
                        severity='error',
                        line=line_no,
                        message=(
                            f'Line exceeds Studio RM {line_max}-character limit '
                            f'({len(raw_line)} characters; trailing characters are silently truncated).'
                        ),
                        hint="Split long argument lists across multiple lines using trailing ',' continuations.",
                    )
                )

            code_only = _strip_comment_for_code_scan(raw_line)
            if not code_only:
                continue

            if line_no not in opsys_lines and '\\' in code_only:
                diags.append(
                    LintDiagnostic(
                        code='BACKSLASH_OUTSIDE_OPSYS',
                        severity='warning',
                        line=line_no,
                        message="Backslash ('\\') detected outside !OPSYS block.",
                        hint='Use logical project file names (or forward slashes / ActiveProject.AddFile) for Studio RM portability.',
                    )
                )

            for m_sys in _SYSFILE_PROMPT_RE.finditer(code_only):
                path_val = m_sys.group(1).strip("'\"")
                if len(path_val) > sysfile_max:
                    diags.append(
                        LintDiagnostic(
                            code='SYSFILE_PATH_TOO_LONG',
                            severity='warning',
                            line=line_no,
                            message=(
                                f'SYSFILE> path exceeds Studio RM {sysfile_max}-character limit '
                                f'({len(path_val)} chars) and will be truncated.'
                            ),
                            hint=f'Use a path or filename of {sysfile_max} characters or fewer.',
                        )
                    )

            stripped_code = code_only.strip()
            m_sysdir = _SYSFILE_DIRECTIVE_RE.match(stripped_code)
            if m_sysdir:
                path_val = m_sysdir.group(2).strip("'\"")
                if len(path_val) > sysfile_max:
                    diags.append(
                        LintDiagnostic(
                            code='SYSFILE_PATH_TOO_LONG',
                            severity='warning',
                            line=line_no,
                            message=(
                                f'!SYSFILE path exceeds Studio RM {sysfile_max}-character limit '
                                f'({len(path_val)} chars) and will be truncated.'
                            ),
                            hint=f'Shorten the !SYSFILE path to {sysfile_max} characters or fewer.',
                        )
                    )
            else:
                m_syspath = _SYSPATH_DIRECTIVE_RE.match(stripped_code)
                if m_syspath:
                    path_val = m_syspath.group(2).strip("'\"")
                    if len(path_val) > sysfile_max:
                        diags.append(
                            LintDiagnostic(
                                code='SYSFILE_PATH_TOO_LONG',
                                severity='warning',
                                line=line_no,
                                message=(
                                    f'!{m_syspath.group(1).upper()} file path exceeds Studio RM '
                                    f'{sysfile_max}-character limit ({len(path_val)} chars).'
                                ),
                                hint=f'Shorten the system file path to {sysfile_max} characters or fewer.',
                            )
                        )

    def _check_macro_header(self, block: MacroBlock, diags: List[LintDiagnostic]) -> None:
        name = block.name
        if not name:
            return
        max_name = MAC_HARD_LIMITS['macro_name_max_chars']
        if len(name) > max_name:
            diags.append(
                LintDiagnostic(
                    code='MACRO_NAME_TOO_LONG',
                    severity='error',
                    line=block.line_start,
                    message=(
                        f"Macro name '{name}' exceeds Studio RM maximum of {max_name} characters "
                        f'(got {len(name)}).'
                    ),
                    hint=f'Shorten the !START macro name to {max_name} characters or fewer.',
                )
            )
        if name[0] in FORBIDDEN_MACRO_NAME_PREFIXES or any(ch in FORBIDDEN_MACRO_NAME_CHARS for ch in name):
            diags.append(
                LintDiagnostic(
                    code='INVALID_MACRO_NAME',
                    severity='error',
                    line=block.line_start,
                    message=f"Macro name '{name}' contains illegal prefix or separator characters.",
                    hint="Use 1-8 alphanumeric/underscore characters without leading @, &, *, ! or spaces/=><',.",
                )
            )
        if block.start_raw_line and _START_ATTACHED_COMMA_RE.match(block.start_raw_line):
            diags.append(
                LintDiagnostic(
                    code='INVALID_MACRO_NAME',
                    severity='error',
                    line=block.line_start,
                    message=(
                        f"Macro name '{name}' has an attached comma in !START; Studio RM treats "
                        f"'{name},' as part of the macro name (ERR 72)."
                    ),
                    hint=f"Separate the macro name and description with whitespace: '!START {name} <description>'.",
                )
            )

    def _check_raw_statement(self, node: MacroNode, diags: List[LintDiagnostic]) -> None:
        if not isinstance(node, RawStatement) or not node.directive:
            return
        directive_upper = node.directive.upper()
        if directive_upper in _MYTH_DIRECTIVES:
            diags.append(
                LintDiagnostic(
                    code='MYTH_DIRECTIVE',
                    severity='error',
                    line=node.line_start,
                    message=f"'{directive_upper}' does not exist in official Datamine Studio RM .mac syntax.",
                    hint=_MYTH_DIRECTIVE_HINTS.get(
                        directive_upper,
                        'Replace with an official Studio RM macro directive.',
                    ),
                )
            )
        elif directive_upper in _INTERACTIVE_DIRECTIVES:
            diags.append(
                LintDiagnostic(
                    code='INTERACTIVE_DIRECTIVE',
                    severity='warning',
                    line=node.line_start,
                    message=f"'{directive_upper}' is an interactive Studio RM directive that blocks headless execution.",
                    hint='Parameterize inputs via !LET / Hybrid Python generation or isolate as a manual step.',
                )
            )

    def _check_inpfil_block(
        self,
        node: InpfilBlock,
        diags: List[LintDiagnostic],
        suppressed_cascade_lines: Set[int],
        all_lines: List[str],
    ) -> None:
        has_bare_bang_dd = False
        bang_line = node.line_start

        if node.dd_terminator == '!':
            has_bare_bang_dd = True
        elif node.terminated and node.confirm_line is None:
            has_bare_bang_dd = True
            bang_line = node.line_end
            cur = node.line_end + 1
            while cur <= len(all_lines):
                s = all_lines[cur - 1].strip()
                if s.startswith('!') and s != '!':
                    break
                suppressed_cascade_lines.add(cur)
                if s == '!':
                    break
                cur += 1
        else:
            for offset, sl in enumerate(node.schema_lines, start=1):
                if sl.strip().startswith('!'):
                    has_bare_bang_dd = True
                    bang_line = node.line_start + offset
                    break

        if has_bare_bang_dd:
            diags.append(
                LintDiagnostic(
                    code='INPFIL_BANG_IN_DD',
                    severity='error',
                    line=bang_line,
                    message="Bare '!' inside !INPFIL Data Definition prematurely terminates the !INPFIL process.",
                    hint="Use ']' (or '[') to end the Data Definition, followed by 'ok', then end data with '!'.",
                )
            )

        sys_max = MAC_HARD_LIMITS['sysfile_path_max_chars']
        if node.sysfile_line and len(node.sysfile_line.strip()) > sys_max:
            diags.append(
                LintDiagnostic(
                    code='SYSFILE_PATH_TOO_LONG',
                    severity='warning',
                    line=node.line_start,
                    message=(
                        f'!INPFIL SYSFILE> path exceeds Studio RM {sys_max}-character limit '
                        f'({len(node.sysfile_line.strip())} chars).'
                    ),
                    hint=f'Shorten the !INPFIL external file path to {sys_max} characters or fewer.',
                )
            )

    def _check_labels_in_block(self, block: MacroBlock, diags: List[LintDiagnostic]) -> bool:
        '''Validate !GOTO / !GOSUB labels and return True if a backward loop jump exists.'''
        label_lines: Dict[str, int] = {}
        lower_map: Dict[str, str] = {}
        for node in iter_block_nodes(block.statements):
            if isinstance(node, LabelDirective) and node.label:
                label_lines.setdefault(node.label, node.line_start)
                lower_map.setdefault(node.label.lower(), node.label)

        has_backward_jump = False

        def _validate_target(target: str, line_no: int, directive_name: str) -> None:
            nonlocal has_backward_jump
            clean = target.strip()
            if not clean:
                return
            if clean in label_lines:
                if label_lines[clean] < line_no and 'GOTO' in directive_name:
                    has_backward_jump = True
                return
            ci_match = lower_map.get(clean.lower())
            if ci_match:
                hint = (
                    f"Did you mean '{ci_match}'? Studio RM labels are case-sensitive; "
                    f"ensure !{clean}: matches {directive_name} {clean}."
                )
            else:
                hint = f"Define label '!{clean}:' inside macro '{block.name or '<unnamed>'}'."
            diags.append(
                LintDiagnostic(
                    code='UNDEFINED_LABEL',
                    severity='error',
                    line=line_no,
                    message=f"{directive_name} target label '{clean}' is not defined in this macro block.",
                    hint=hint,
                )
            )

        for node in iter_block_nodes(block.statements):
            if isinstance(node, GotoDirective):
                _validate_target(node.target, node.line_start, '!GOTO')
            elif isinstance(node, IfSingleLine) and node.action_type in ('GOTO', 'GOSUB'):
                target_tok = node.action_target.split(None, 1)[0] if node.action_target else ''
                _validate_target(target_tok, node.line_start, f'!IF ... {node.action_type}')
            elif isinstance(node, RawStatement) and (node.directive or '').upper() == '!GOSUB':
                m = _GOSUB_RE.match(node.text.strip())
                if m:
                    _validate_target(m.group(1), node.line_start, '!GOSUB')

        return has_backward_jump

    def _check_process_schema(self, node: Any, diags: List[LintDiagnostic]) -> None:
        cmd_lower = (node.command or '').lower()
        if not cmd_lower:
            return
        is_interactive_cmd = cmd_lower in command_registry.INTERACTIVE_COMMANDS

        try:
            schema = command_registry.get_command_schema(cmd_lower)
        except ValueError:
            if is_interactive_cmd:
                diags.append(
                    LintDiagnostic(
                        code='INTERACTIVE_PROCESS',
                        severity='warning',
                        line=node.line_start,
                        message=(
                            f"Process '!{cmd_lower.upper()}' is an interactive GUI/viewport Studio RM command."
                        ),
                        hint='Interactive commands cannot run unattended; isolate as a manual Studio RM GUI step.',
                    )
                )
            else:
                diags.append(
                    LintDiagnostic(
                        code='UNKNOWN_PROCESS',
                        severity='warning',
                        line=node.line_start,
                        message=f"Process '!{cmd_lower.upper()}' is not in dmstudio's command_registry.",
                        hint='Verify the Datamine process spelling or confirm whether it is a custom/legacy command.',
                    )
                )
            return

        if is_interactive_cmd or schema.get('process_type') == 'interactive':
            diags.append(
                LintDiagnostic(
                    code='INTERACTIVE_PROCESS',
                    severity='warning',
                    line=node.line_start,
                    message=(
                        f"Process '!{cmd_lower.upper()}' is an interactive GUI/viewport/plot Studio RM command."
                    ),
                    hint='Interactive commands cannot run unattended; isolate as a manual Studio RM GUI step.',
                )
            )

        exact_allowed: Dict[str, Set[str]] = {'&': set(), '*': set(), '@': set()}
        seq_patterns: Dict[str, List[Pattern[str]]] = {'&': [], '*': [], '@': []}
        typed_param_count = 0

        for param in schema.get('parameters', ()):
            pname = param['name']
            pdefault = param.get('default')
            if pname in ('arguments', 'retrieval', 'kwargs'):
                continue
            prefix, mapping = _param_prefix_and_dict(node, pname)
            if not prefix:
                continue
            typed_param_count += 1

            if pdefault == "['optional']":
                seq_prefix, _ = _sequential_prefix_and_suffix(pname)
                seq_patterns[prefix].append(re.compile(rf'^{re.escape(seq_prefix.upper())}\d*$'))
                continue

            token_name = pname[:-2].upper()
            exact_allowed[prefix].add(token_name)

            if pdefault == 'required':
                val = mapping.get(token_name, '')
                if token_name not in mapping or not str(val).strip():
                    diags.append(
                        LintDiagnostic(
                            code='MISSING_REQUIRED_PARAM',
                            severity='error',
                            line=node.line_start,
                            message=(
                                f"Process '!{cmd_lower.upper()}' is missing required parameter "
                                f"'{prefix}{token_name}' ({pname})."
                            ),
                            hint=f'Supply {prefix}{token_name}(<value>) on !{cmd_lower.upper()}.',
                        )
                    )

        if typed_param_count == 0:
            return

        for prefix, mapping in (('&', node.files), ('*', node.fields), ('@', node.params)):
            allowed = exact_allowed[prefix]
            patterns = seq_patterns[prefix]
            for arg_name in mapping:
                upper_arg = arg_name.upper()
                if upper_arg in allowed or any(pat.match(upper_arg) for pat in patterns):
                    continue
                diags.append(
                    LintDiagnostic(
                        code='UNKNOWN_PARAM',
                        severity='warning',
                        line=node.line_start,
                        message=(
                            f"Unknown parameter '{prefix}{upper_arg}' for process '!{cmd_lower.upper()}'."
                        ),
                        hint=f"Check valid parameters for '{cmd_lower}' via get_command_schema.",
                    )
                )

    def _check_uninitialized_vars_in_block(self, block: MacroBlock, diags: List[LintDiagnostic]) -> None:
        seen_warnings: Set[Tuple[str, int]] = set()

        def _scan_text(text: str, line_no: int, initialized: Set[str]) -> None:
            for m in _VAR_REF_RE.finditer(text):
                token = f'${m.group(1)}#'
                if token not in initialized and (token, line_no) not in seen_warnings:
                    seen_warnings.add((token, line_no))
                    diags.append(
                        LintDiagnostic(
                            code='UNINITIALIZED_VAR',
                            severity='warning',
                            line=line_no,
                            message=f"Substitution variable '{token}' is referenced before initialization in this macro.",
                            hint=f"Initialize '{token}' with !LET {token}=<value> (or !FILE / !FIELD) prior to use.",
                        )
                    )

        def _walk(nodes: List[MacroNode], initialized: Set[str]) -> Set[str]:
            env = set(initialized)
            for node in nodes:
                if isinstance(node, (Comment, BlankLine, LabelDirective, GotoDirective)):
                    continue
                if isinstance(node, LetDirective):
                    _scan_text(node.expression, node.line_start, env)
                    if node.variable.startswith('$') and node.variable.endswith('#'):
                        env.add(node.variable)
                    continue
                if isinstance(node, FileDirective):
                    for offset_idx, (lhs, rhs) in enumerate(node.assignments):
                        _scan_text(rhs, node.line_start, env)
                        if lhs.startswith('$') and lhs.endswith('#'):
                            env.add(lhs)
                    continue
                if isinstance(node, FieldDirective):
                    for lhs, rhs in node.assignments:
                        _scan_text(rhs, node.line_start, env)
                        if lhs.startswith('$') and lhs.endswith('#'):
                            env.add(lhs)
                    continue
                if isinstance(node, IfSingleLine):
                    _scan_text(node.condition, node.line_start, env)
                    if node.action_type == 'LET' and '=' in node.action_target:
                        lhs, rhs = node.action_target.split('=', 1)
                        _scan_text(rhs, node.line_start, env)
                        lhs_clean = lhs.strip()
                        if lhs_clean.startswith('$') and lhs_clean.endswith('#'):
                            env.add(lhs_clean)
                    else:
                        _scan_text(node.action_target, node.line_start, env)
                    continue
                if isinstance(node, IfBlock):
                    _scan_text(node.condition, node.line_start, env)
                    merged = set(env)
                    merged.update(_walk(node.then_body, env))
                    for branch in node.elseif_branches:
                        _scan_text(branch.condition, branch.line_start, env)
                        merged.update(_walk(branch.body, env))
                    merged.update(_walk(node.else_body, env))
                    env = merged
                    continue
                if isinstance(node, RawStatement):
                    d_upper = (node.directive or '').upper()
                    if d_upper == '!SYSFILE':
                        m_sys = _SYSFILE_DIRECTIVE_RE.match(node.text.strip())
                        if m_sys:
                            _scan_text(m_sys.group(2), node.line_start, env)
                            var_tok = m_sys.group(1)
                            if var_tok.startswith('$') and var_tok.endswith('#'):
                                env.add(var_tok)
                        continue
                    if d_upper == '!SCREEN':
                        for b_line in node.body_lines:
                            for m_var in _SCREEN_VAR_RE.finditer(b_line):
                                env.add(m_var.group(1))
                        continue
                    if d_upper == '!PROMPT':
                        for offset, b_line in enumerate(node.body_lines, start=1):
                            bs = b_line.strip()
                            if bs.startswith('1'):
                                for m_var in _VAR_REF_RE.finditer(bs):
                                    env.add(f'${m_var.group(1)}#')
                            else:
                                _scan_text(bs, node.line_start + offset, env)
                        continue
                    for offset, raw_ln in enumerate(node.raw_lines):
                        code_part = _strip_comment_for_code_scan(raw_ln)
                        if code_part:
                            _scan_text(code_part, node.line_start + offset, env)
                    continue
                if isinstance(node, OpsysBlock):
                    continue
                if isinstance(node, _PROCESS_NODE_TYPES):
                    for offset, raw_ln in enumerate(node.raw_lines):
                        code_part = _strip_comment_for_code_scan(raw_ln)
                        if code_part:
                            _scan_text(code_part, node.line_start + offset, env)
            return env

        _walk(block.statements, set())

    def _check_capability_hints(
        self,
        doc: MacroDocument,
        block_has_backward_loop: Dict[int, bool],
        opsys_lines: Set[int],
        lines: List[str],
        diags: List[LintDiagnostic],
    ) -> None:
        '''Surface info-level Hybrid workflow capability hints from capabilities.py.'''
        all_commands: List[str] = []
        max_repeated = 0
        has_csv_output = False
        first_proc_line = 1

        for block in doc.macros:
            cmd_counts: Counter = Counter()
            for node in iter_block_nodes(block.statements):
                if isinstance(node, _PROCESS_NODE_TYPES) and node.command:
                    cmd_lower = node.command.lower()
                    cmd_counts[cmd_lower] += 1
                    all_commands.append(cmd_lower)
                    if first_proc_line == 1:
                        first_proc_line = node.line_start
                    if cmd_lower == 'output' and (
                        str(node.params.get('CSV', '')).startswith('1')
                        or any('.csv' in ln.lower() for ln in node.stdin_lines)
                    ):
                        has_csv_output = True
            if cmd_counts:
                max_repeated = max(max_repeated, max(cmd_counts.values()))

        non_opsys_text = '\n'.join(
            ln for idx, ln in enumerate(lines, start=1) if idx not in opsys_lines
        )
        assessment = assess_workflow_mode(
            task_description=non_opsys_text,
            commands=all_commands,
            repeated_blocks=max_repeated,
        )

        any_backward_loop = any(block_has_backward_loop.values())
        if assessment.get('recommended_mode') == 'hybrid' or any_backward_loop or has_csv_output:
            reasons: List[str] = []
            for trig in assessment.get('hard_triggers', []):
                reasons.append(trig['description'])
            for trig in assessment.get('soft_triggers', []):
                reasons.append(trig['description'])
            if any_backward_loop and not any('iteration' in r.lower() for r in reasons):
                reasons.append('Backward !GOTO loop detected (dynamic iteration is cleaner in Python -> .mac).')
            if has_csv_output and not reasons:
                reasons.append('CSV export via !OUTPUT detected (ready for Hybrid .mac -> Python post-processing).')

            hint_line = doc.macros[0].line_start if doc.macros else first_proc_line
            diags.append(
                LintDiagnostic(
                    code='HYBRID_CAPABILITY_HINT',
                    severity='info',
                    line=hint_line,
                    message='Hybrid workflow (.mac + Python) opportunity: ' + '; '.join(reasons),
                    hint=assessment.get(
                        'guidance',
                        'Consider generating repetitive .mac blocks or post-processing CSV outputs with Python offline.',
                    ),
                )
            )

    def lint(self, text: str, source_path: Optional[str] = None) -> LintReport:
        if text is None:
            raise ValueError('macro text must not be None')
        lines = text.splitlines()
        doc = self._parser.parse(text, source_path=source_path)

        diagnostics: List[LintDiagnostic] = []
        suppressed_cascade_lines: Set[int] = set()
        opsys_lines = _collect_opsys_lines(doc)

        self._check_raw_lines(lines, opsys_lines, diagnostics)

        for node in iter_block_nodes(doc.preamble):
            self._check_raw_statement(node, diagnostics)

        block_has_backward_loop: Dict[int, bool] = {}
        for idx, block in enumerate(doc.macros):
            self._check_macro_header(block, diagnostics)
            block_has_backward_loop[idx] = self._check_labels_in_block(block, diagnostics)
            self._check_uninitialized_vars_in_block(block, diagnostics)
            for node in iter_block_nodes(block.leading_nodes):
                self._check_raw_statement(node, diagnostics)
            for node in iter_block_nodes(block.statements):
                self._check_raw_statement(node, diagnostics)
                if isinstance(node, InpfilBlock):
                    self._check_inpfil_block(node, diagnostics, suppressed_cascade_lines, lines)
                if isinstance(node, _PROCESS_NODE_TYPES):
                    self._check_process_schema(node, diagnostics)

        for node in iter_block_nodes(doc.epilogue):
            self._check_raw_statement(node, diagnostics)

        for d in doc.diagnostics:
            if d.code == 'UNEXPECTED_NON_DIRECTIVE' and d.line in suppressed_cascade_lines:
                continue
            diagnostics.append(
                LintDiagnostic(
                    code=d.code,
                    severity=d.severity,
                    line=d.line,
                    message=d.message,
                    hint=d.hint,
                )
            )

        self._check_capability_hints(doc, block_has_backward_loop, opsys_lines, lines, diagnostics)

        diagnostics.sort(key=lambda d: (d.line, 0 if d.severity == 'error' else 1 if d.severity == 'warning' else 2, d.code))
        macro_names = [m.name for m in doc.macros if m.name]
        return LintReport(
            diagnostics=diagnostics,
            source_path=source_path,
            line_count=doc.line_count,
            macro_names=macro_names,
        )

    def lint_file(self, path: str, encoding: str = 'utf-8') -> LintReport:
        with open(path, 'r', encoding=encoding, errors='replace') as fh:
            text = fh.read()
        return self.lint(text, source_path=path)


def lint_macro(text: str, source_path: Optional[str] = None) -> LintReport:
    '''Lint classic Datamine .mac source text offline and return a LintReport.'''
    return MacroLinter().lint(text, source_path=source_path)


def lint_macro_file(path: str, encoding: str = 'utf-8') -> LintReport:
    '''Read and lint a classic Datamine .mac file offline and return a LintReport.'''
    return MacroLinter().lint_file(path, encoding=encoding)
