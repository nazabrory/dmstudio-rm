'''
dmstudio.macro.converter
------------------------

Offline converter turning parsed classic Datamine (.mac) MacroDocument IR
into Python COM scripts (.py) and NotebookBuilder Jupyter notebooks (.ipynb)
with lossless degradation and structured warnings.

Zero COM runtime dependency: uses command_registry schemas and NotebookBuilder
without attaching to or spawning Studio RM.
'''

from dataclasses import asdict, dataclass, field
import json
import keyword
import os
import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from dmstudio import command_registry, dmcommands, dmfiles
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
)
from dmstudio.macro.parser import parse_macro, parse_macro_file


_VAR_TOKEN_RE = re.compile(r'\$([A-Za-z0-9_]+)#?')
_NUMBER_RE = re.compile(r'^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$')
_IDENT_CLEAN_RE = re.compile(r'[^A-Za-z0-9_]+')
_NUMBERED_KEY_RE = re.compile(r'^([A-Za-z_]+?)(\d+)$')


class MacroConversionError(ValueError):
    '''Raised when strict=True conversion encounters unsupported or degraded constructs.'''


@dataclass
class ConversionWarning:
    '''Structured warning emitted during lossless .mac conversion.'''

    code: str
    line: int
    node_type: str
    message: str
    hint: str = ''

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ConversionResult:
    '''Result returned by macro_to_python* and macro_to_notebook* converters.'''

    code: Optional[str] = None
    notebook: Optional[Dict[str, Any]] = None
    warnings: List[ConversionWarning] = field(default_factory=list)
    stats: Dict[str, Any] = field(default_factory=dict)

    def save(self, path: str) -> str:
        '''Write converted Python script or Jupyter notebook to disk.'''
        abs_path = os.path.abspath(path)
        parent = os.path.dirname(abs_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        if self.notebook is not None and (path.lower().endswith('.ipynb') or self.code is None):
            with open(abs_path, 'w', encoding='utf-8') as fh:
                json.dump(self.notebook, fh, indent=1, ensure_ascii=False)
            return abs_path
        content = self.code if self.code is not None else ''
        with open(abs_path, 'w', encoding='utf-8') as fh:
            fh.write(content)
        return abs_path

    def to_dict(self) -> Dict[str, Any]:
        return {
            'code': self.code,
            'notebook': self.notebook,
            'warnings': [w.to_dict() for w in self.warnings],
            'stats': dict(self.stats),
        }


class _VarScope:
    '''Maps Datamine $VAR# substitution variables to valid Python identifiers.'''

    def __init__(self) -> None:
        self._map: Dict[str, str] = {}
        self._used: Set[str] = set()

    def register(self, raw_var: str) -> str:
        key = self._normalize_key(raw_var)
        if key in self._map:
            return self._map[key]
        base = self._to_ident(key)
        cand = base
        idx = 2
        while cand in self._used:
            cand = f'{base}_{idx}'
            idx += 1
        self._map[key] = cand
        self._used.add(cand)
        return cand

    def lookup(self, raw_var: str) -> str:
        key = self._normalize_key(raw_var)
        if key in self._map:
            return self._map[key]
        return self.register(raw_var)

    @staticmethod
    def _normalize_key(raw_var: str) -> str:
        s = raw_var.strip()
        if s.startswith('$'):
            s = s[1:]
        if s.endswith('#'):
            s = s[:-1]
        return s

    @staticmethod
    def _to_ident(name: str) -> str:
        cleaned = _IDENT_CLEAN_RE.sub('_', name).strip('_').lower()
        if not cleaned:
            return 'var'
        if cleaned[0].isdigit():
            cleaned = f'var_{cleaned}'
        if keyword.iskeyword(cleaned) or cleaned in ('cmd', 'files', 'oScript', 'math', 'pd', 'special'):
            cleaned = f'{cleaned}_var'
        return cleaned


def _sanitize_func_name(name: str, used: Set[str]) -> str:
    cleaned = _IDENT_CLEAN_RE.sub('_', (name or '').strip()).strip('_').lower()
    if not cleaned:
        cleaned = 'macro'
    if cleaned[0].isdigit():
        cleaned = f'macro_{cleaned}'
    if keyword.iskeyword(cleaned) or cleaned in ('main', 'cmd', 'files', 'oscript'):
        cleaned = f'macro_{cleaned}'
    cand = cleaned
    idx = 2
    while cand in used:
        cand = f'{cleaned}_{idx}'
        idx += 1
    used.add(cand)
    return cand


def _unquote_single(text: str) -> str:
    s = text.strip()
    if len(s) >= 2 and s[0] == "'" and s[-1] == "'":
        return s[1:-1]
    return s


def _parse_numeric_literal(text: str) -> Optional[Any]:
    s = text.strip()
    if not _NUMBER_RE.match(s):
        return None
    if '.' not in s and 'e' not in s.lower():
        try:
            return int(s)
        except ValueError:
            return None
    try:
        return float(s)
    except ValueError:
        return None


def _translate_interpolated_string(raw: str, scope: _VarScope) -> str:
    '''Translate a value containing $VAR# tokens or literals to a Python expression.'''
    s = raw.strip()
    unquoted = _unquote_single(s) if (s.startswith("'") and s.endswith("'")) else s
    matches = list(_VAR_TOKEN_RE.finditer(unquoted))
    if not matches:
        num = _parse_numeric_literal(s)
        if num is not None:
            return repr(num)
        return repr(unquoted)

    if len(matches) == 1 and matches[0].start() == 0 and matches[0].end() == len(unquoted) and not (
        s.startswith("'") and s.endswith("'")
    ):
        return scope.lookup(matches[0].group(0))

    parts: List[str] = []
    pos = 0
    for m in matches:
        lit = unquoted[pos:m.start()]
        if lit:
            parts.append(lit.replace('{', '{{').replace('}', '}}'))
        parts.append('{' + scope.lookup(m.group(0)) + '}')
        pos = m.end()
    tail = unquoted[pos:]
    if tail:
        parts.append(tail.replace('{', '{{').replace('}', '}}'))
    joined = ''.join(parts)
    if "'" not in joined:
        return f"f'{joined}'"
    escaped = joined.replace('"', '\\"')
    return f'f"{escaped}"'


def _translate_math_expr(expr: str, scope: _VarScope, needs: Set[str]) -> str:
    '''Translate a Datamine {expr} arithmetic/string expression into Python.'''
    inner = expr.strip()
    if inner.startswith('{') and inner.endswith('}'):
        inner = inner[1:-1].strip()

    # Replace $VAR# tokens outside single quotes
    out: List[str] = []
    i = 0
    n = len(inner)
    while i < n:
        ch = inner[i]
        if ch in ("'", '"'):
            quote = ch
            j = i + 1
            while j < n and inner[j] != quote:
                j += 1
            out.append(inner[i:j + 1])
            i = j + 1
            continue
        if ch == '$':
            m = _VAR_TOKEN_RE.match(inner, i)
            if m:
                out.append(scope.lookup(m.group(0)))
                i = m.end()
                continue
        out.append(ch)
        i += 1
    code = ''.join(out)

    func_map = {
        'INT': 'int',
        'ABS': 'abs',
        'MIN': 'min',
        'MAX': 'max',
        'SQRT': 'math.sqrt',
        'EXP': 'math.exp',
        'LOG': 'math.log10',
        'LOGE': 'math.log',
        'LOGN': 'math.log',
    }

    def _repl_func(m: re.Match) -> str:
        mapped = func_map[m.group(1).upper()]
        if mapped.startswith('math.'):
            needs.add('math')
        return f'{mapped}('

    code = re.sub(
        r'\b(INT|ABS|MIN|MAX|SQRT|EXP|LOGE|LOGN|LOG)\s*\(',
        _repl_func,
        code,
        flags=re.IGNORECASE,
    )

    # Space binary arithmetic operators cleanly (avoid splitting scientific notation like 1e-5)
    code = re.sub(r'(?<=[A-Za-z0-9_\)])\s*([+\-*/])\s*(?=[A-Za-z0-9_\(])', r' \1 ', code)
    return code.strip()


def _translate_let_rhs(rhs: str, scope: _VarScope, needs: Set[str]) -> str:
    s = rhs.strip()
    if not s:
        return "''"
    if s.startswith('{') and s.endswith('}'):
        return _translate_math_expr(s, scope, needs)
    if s.startswith("'") and s.endswith("'"):
        return _translate_interpolated_string(s, scope)
    num = _parse_numeric_literal(s)
    if num is not None:
        return repr(num)
    if _VAR_TOKEN_RE.search(s):
        return _translate_interpolated_string(s, scope)
    if re.search(r'(?<!^)[+\-*/]', s):
        return _translate_math_expr(s, scope, needs)
    return repr(s)


def _get_engine_and_schema(cmd_lower: str) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    try:
        schema = command_registry.get_command_schema(cmd_lower)
    except ValueError:
        return None, None
    if hasattr(dmcommands.init, cmd_lower):
        return 'cmd', schema
    if hasattr(dmfiles.init, cmd_lower):
        return 'files', schema
    return 'cmd', schema


def _match_list_param(prefix_lower: str, suffix: str, list_params: Dict[str, Dict[str, Any]]) -> Optional[str]:
    candidates = [
        f'{prefix_lower}s_{suffix}',
        f'{prefix_lower}_{suffix}',
    ]
    if prefix_lower == 'f':
        candidates.append(f'fields_{suffix}')
    if prefix_lower == 'in':
        candidates.append(f'inmods_{suffix}')
    for cand in candidates:
        if cand in list_params:
            return cand
    for pname in list_params:
        if pname.endswith(f'_{suffix}') and pname.startswith(prefix_lower):
            return pname
    return None


def _build_process_kwargs(
    node: ProcessCall,
    schema: Dict[str, Any],
    scope: _VarScope,
) -> Tuple[List[Tuple[str, str]], List[str]]:
    '''Map ProcessCall files/fields/params/retrieval to wrapper keyword arguments.'''
    params_list = schema.get('parameters', [])
    param_map = {p['name']: p for p in params_list}
    list_params = {
        p['name']: p for p in params_list if p.get('default') == "['optional']"
    }

    kwargs_pairs: List[Tuple[str, str]] = []
    unmapped_tokens: List[str] = []

    # 1. Files (&IN, &OUT, &IN1, &IN2, ...)
    grouped_files: Dict[str, List[Tuple[int, str]]] = {}
    for fname_upper, fval in node.files.items():
        flow = fname_upper.lower()
        if f'{flow}_i' in param_map:
            kwargs_pairs.append((f'{flow}_i', _translate_interpolated_string(fval, scope)))
            continue
        if f'{flow}_o' in param_map:
            kwargs_pairs.append((f'{flow}_o', _translate_interpolated_string(fval, scope)))
            continue
        m_num = _NUMBERED_KEY_RE.match(flow)
        if m_num:
            target = _match_list_param(m_num.group(1), 'i', list_params)
            if target:
                grouped_files.setdefault(target, []).append((int(m_num.group(2)), fval))
                continue
        unmapped_tokens.append(f'&{flow}={fval}')

    for target, items in grouped_files.items():
        items.sort(key=lambda x: x[0])
        rendered = ', '.join(_translate_interpolated_string(v, scope) for _, v in items)
        kwargs_pairs.append((target, f'[{rendered}]'))

    # 2. Fields (*BHID, *KEY1, *KEY2, *F1, *F2, ...)
    grouped_fields: Dict[str, List[Tuple[int, str]]] = {}
    for fld_upper, fld_val in node.fields.items():
        flow = fld_upper.lower()
        if f'{flow}_f' in param_map:
            kwargs_pairs.append((f'{flow}_f', _translate_interpolated_string(fld_val, scope)))
            continue
        m_num = _NUMBERED_KEY_RE.match(flow)
        if m_num:
            target = _match_list_param(m_num.group(1), 'f', list_params)
            if target:
                grouped_fields.setdefault(target, []).append((int(m_num.group(2)), fld_val))
                continue
        if f'{flow}_f_f' in param_map:
            kwargs_pairs.append((f'{flow}_f_f', _translate_interpolated_string(fld_val, scope)))
            continue
        unmapped_tokens.append(f'*{flow}={fld_val}')

    for target, items in grouped_fields.items():
        items.sort(key=lambda x: x[0])
        rendered = ', '.join(_translate_interpolated_string(v, scope) for _, v in items)
        kwargs_pairs.append((target, f'[{rendered}]'))

    # 3. Parameters (@ORDER=1.0, ...)
    for pname_upper, pval in node.params.items():
        plow = pname_upper.lower()
        if f'{plow}_p' in param_map:
            kwargs_pairs.append((f'{plow}_p', _translate_interpolated_string(pval, scope)))
        else:
            unmapped_tokens.append(f'@{plow}={pval}')

    # 4. Positional args / stdin_lines (e.g. OUTPUT filename) / unmapped tokens -> arguments
    extra_arg_tokens: List[str] = list(unmapped_tokens)
    for pos_tok in node.positional_args:
        extra_arg_tokens.append(pos_tok)
    for stdin_line in node.stdin_lines:
        extra_arg_tokens.append(f"'{stdin_line}'")

    if extra_arg_tokens:
        raw_arg_str = ' '.join(extra_arg_tokens)
        if 'arguments' in param_map:
            if _VAR_TOKEN_RE.search(raw_arg_str):
                kwargs_pairs.append(('arguments', _translate_interpolated_string(raw_arg_str, scope)))
            else:
                kwargs_pairs.append(('arguments', repr(raw_arg_str)))

    # 5. Retrieval criteria
    if node.retrieval is not None and 'retrieval' in param_map:
        kwargs_pairs.append(('retrieval', _translate_interpolated_string(node.retrieval, scope)))

    return kwargs_pairs, ([] if 'arguments' in param_map else extra_arg_tokens)


class _ConverterContext:
    '''Shared conversion state across macro blocks within a single MacroDocument.'''

    def __init__(self, doc: MacroDocument, selected_blocks: List[MacroBlock], strict: bool) -> None:
        self.doc = doc
        self.selected_blocks = selected_blocks
        self.strict = strict
        self.warnings: List[ConversionWarning] = []
        self.needs: Set[str] = set()
        self.same_file_macros: Dict[str, str] = {}
        self.called_same_file_macros: Set[str] = set()
        self.stats: Dict[str, Any] = {
            'total_macros': len(doc.macros),
            'converted_macros': len(selected_blocks),
            'total_statements': 0,
            'translated_processes': 0,
            'fallback_processes': 0,
            'interactive_checkpoints': 0,
            'todo_stubs': 0,
            'let_assignments': 0,
            'if_blocks': 0,
            'warnings_count': 0,
        }

        used_funcs: Set[str] = set()
        for blk in selected_blocks:
            self.same_file_macros[blk.name] = _sanitize_func_name(blk.name, used_funcs)

    def add_warning(self, code: str, line: int, node_type: str, message: str, hint: str = '') -> None:
        self.warnings.append(
            ConversionWarning(
                code=code,
                line=line,
                node_type=node_type,
                message=message,
                hint=hint,
            )
        )


def _format_call(engine: str, proc_lower: str, kwargs_pairs: List[Tuple[str, str]], indent: str = '') -> List[str]:
    if not kwargs_pairs:
        return [f'{indent}{engine}.{proc_lower}()']
    has_multiline = any('\n' in v for _, v in kwargs_pairs)
    single = f"{indent}{engine}.{proc_lower}({', '.join(f'{k}={v}' for k, v in kwargs_pairs)})"
    if not has_multiline and len(single) <= 100:
        return [single]
    lines = [f'{indent}{engine}.{proc_lower}(']
    for k, v in kwargs_pairs:
        if '\n' in v:
            v_lines = v.splitlines()
            lines.append(f'{indent}    {k}={v_lines[0]}')
            for vl in v_lines[1:]:
                lines.append(f'{indent}    {vl}')
            lines[-1] = lines[-1] + ','
        else:
            lines.append(f'{indent}    {k}={v},')
    lines.append(f'{indent})')
    return lines


def _translate_condition_clause(clause: str, scope: _VarScope, needs: Set[str]) -> str:
    '''Translate a single Datamine !IF condition clause into a Python boolean expression.'''
    s = clause.strip()
    m = re.match(r'^(.+?)\s*(<=|>=|<>|=|<|>)\s*(.+)$', s)
    if not m:
        if _VAR_TOKEN_RE.fullmatch(s):
            return f'bool({scope.lookup(s)})'
        return _translate_math_expr(s, scope, needs)

    lhs_raw, op, rhs_raw = m.group(1).strip(), m.group(2), m.group(3).strip()
    py_op = {'=': '==', '<>': '!='}.get(op, op)
    lhs_py = _translate_let_rhs(lhs_raw, scope, needs)
    rhs_py = _translate_let_rhs(rhs_raw, scope, needs)
    return f'{lhs_py} {py_op} {rhs_py}'


def _translate_conditions(conditions: Sequence[str], fallback_condition: str, scope: _VarScope, needs: Set[str]) -> str:
    clauses = [c for c in conditions if c.strip()] if conditions else ([fallback_condition] if fallback_condition.strip() else [])
    if not clauses:
        return 'True'
    return ' and '.join(_translate_condition_clause(c, scope, needs) for c in clauses)


def _convert_extra_block_python(node: ExtraBlock, ctx: _ConverterContext, scope: _VarScope, indent: str) -> List[str]:
    if not node.terminated:
        ctx.add_warning(
            code='UNTERMINATED_EXTRA_BLOCK',
            line=node.line_start,
            node_type=node.node_type,
            message='!EXTRA block is missing its terminating GO line.',
            hint="Verify the generated expression list is complete and add 'GO' in the source .mac.",
        )

    schema = command_registry.get_command_schema('extra')
    proc_stub = ProcessCall(
        line_start=node.line_start,
        line_end=node.line_end,
        files=node.files,
        fields=node.fields,
        params=node.params,
        positional_args=node.positional_args,
        arguments=node.arguments,
    )
    kwargs_pairs, _ = _build_process_kwargs(proc_stub, schema, scope)

    expr_items: List[str] = []
    for raw_expr in node.expressions:
        stripped = raw_expr.strip()
        if not stripped:
            continue
        if stripped.startswith('#'):
            expr_items.append(f'    {stripped}')
            continue
        if _VAR_TOKEN_RE.search(stripped):
            expr_items.append(f'    {_translate_interpolated_string(stripped, scope)},')
        else:
            expr_items.append(f'    {stripped!r},')

    if expr_items:
        expr_value = '[\n' + '\n'.join(expr_items) + '\n]'
    else:
        expr_value = '[]'
    kwargs_pairs.append(('expression', expr_value))
    ctx.stats['translated_processes'] += 1
    return _format_call('cmd', 'extra', kwargs_pairs, indent=indent)


def _convert_protom_block_python(node: ProtomBlock, ctx: _ConverterContext, scope: _VarScope, indent: str) -> List[str]:
    if not node.terminated:
        ctx.add_warning(
            code='INCOMPLETE_PROTOM_BLOCK',
            line=node.line_start,
            node_type=node.node_type,
            message='!PROTOM block has fewer prompt responses than expected.',
            hint='Verify mined/subcells/origin/cell_size/cell_count prompt values.',
        )

    schema = command_registry.get_command_schema('protom')
    proc_stub = ProcessCall(
        line_start=node.line_start,
        line_end=node.line_end,
        files=node.files,
        fields=node.fields,
        params=node.params,
        positional_args=node.positional_args,
        arguments=node.arguments,
    )
    kwargs_pairs, _ = _build_process_kwargs(proc_stub, schema, scope)
    if node.responses:
        quoted_responses = ' '.join(f"'{r}'" for r in node.responses)
        if _VAR_TOKEN_RE.search(quoted_responses):
            arg_expr = _translate_interpolated_string(f' {quoted_responses}', scope)
        else:
            arg_expr = repr(f' {quoted_responses}')
        kwargs_pairs.append(('arguments', arg_expr))
    ctx.stats['translated_processes'] += 1
    return _format_call('files', 'protom', kwargs_pairs, indent=indent)


def _parse_inpfil_schema_line(line: str) -> Optional[Dict[str, Any]]:
    tokens = line.strip().split()
    if len(tokens) < 2:
        return None
    name = tokens[0]
    ftype = tokens[1].upper()
    if ftype == 'A':
        if len(tokens) < 4:
            return None
        length = tokens[2]
        keep = tokens[3]
        default_raw = ' '.join(tokens[4:]) if len(tokens) > 4 else ''
        return {'name': name, 'type': 'A', 'length': _parse_numeric_literal(length) or length, 'keep': keep, 'default': _unquote_single(default_raw)}
    if ftype == 'N':
        if len(tokens) < 3:
            return None
        keep = tokens[2]
        default_raw = ' '.join(tokens[3:]) if len(tokens) > 3 else ''
        num_def = _parse_numeric_literal(default_raw) if default_raw else ''
        return {'name': name, 'type': 'N', 'length': '', 'keep': keep, 'default': num_def if num_def is not None else default_raw}
    return None


def _convert_inpfil_block_python(node: InpfilBlock, ctx: _ConverterContext, scope: _VarScope, indent: str) -> List[str]:
    if not node.terminated:
        ctx.add_warning(
            code='UNTERMINATED_INPFIL_BLOCK',
            line=node.line_start,
            node_type=node.node_type,
            message='!INPFIL block is missing its terminating ! line.',
            hint="Close Data Definition with ']' + 'ok' and end inline data with '!'.",
        )

    out_raw = node.files.get('OUT', '')
    out_expr = _translate_interpolated_string(out_raw, scope) if out_raw else "''"
    parsed_fields = [_parse_inpfil_schema_line(ln) for ln in node.schema_lines if ln.strip()]
    has_sysfile = bool(node.sysfile_line and node.sysfile_line.strip())

    if parsed_fields and all(f is not None for f in parsed_fields) and not has_sysfile:
        ctx.needs.add('pandas')
        ctx.needs.add('special')
        ctx.stats['translated_processes'] += 1

        field_specs = [f for f in parsed_fields if f is not None]
        col_names = [f['name'] for f in field_specs]
        rows: List[List[Any]] = []
        parse_ok = True
        for dline in node.data_lines:
            ds = dline.strip()
            if not ds:
                continue
            vals = [v.strip() for v in ds.split(',')]
            if len(vals) != len(col_names):
                parse_ok = False
                break
            parsed_row: List[Any] = []
            for fspec, raw_v in zip(field_specs, vals):
                if fspec['type'] == 'N':
                    num = _parse_numeric_literal(raw_v)
                    parsed_row.append(num if num is not None else raw_v)
                else:
                    parsed_row.append(_unquote_single(raw_v))
            rows.append(parsed_row)

        if parse_ok:
            lines: List[str] = [f'{indent}_dd = special.dmfile_def()']
            for fspec in field_specs:
                lines.append(
                    f"{indent}_dd.add_field({fspec['name']!r}, {fspec['type']!r}, "
                    f"length={fspec['length']!r}, keep={fspec['keep']!r}, default={fspec['default']!r})"
                )
            lines.append(f'{indent}_df = pd.DataFrame({rows!r}, columns={col_names!r})')
            lines.append(
                f'{indent}special.inpfil(df=_df, out_o={out_expr}, definition=_dd.definition, cmd=files)'
            )
            return lines

    # Fallback to files.inpfil(...) wrapper
    schema = command_registry.get_command_schema('inpfil')
    proc_stub = ProcessCall(
        line_start=node.line_start,
        line_end=node.line_end,
        files=node.files,
        fields=node.fields,
        params=node.params,
        positional_args=node.positional_args,
        arguments=node.arguments,
    )
    kwargs_pairs, _ = _build_process_kwargs(proc_stub, schema, scope)
    arg_tokens: List[str] = []
    if has_sysfile:
        arg_tokens.append(f"'{node.sysfile_line.strip()}'")
    if arg_tokens:
        kwargs_pairs.append(('arguments', repr(' '.join(arg_tokens))))
    ctx.stats['translated_processes'] += 1
    return _format_call('files', 'inpfil', kwargs_pairs, indent=indent)


def _convert_if_block_python(node: IfBlock, ctx: _ConverterContext, scope: _VarScope, indent: str) -> List[str]:
    ctx.stats['if_blocks'] += 1
    if not node.closed:
        ctx.add_warning(
            code='UNCLOSED_IF_BLOCK',
            line=node.line_start,
            node_type=node.node_type,
            message='!IF ... THEN block is missing matching !ENDIF.',
            hint='Add !ENDIF in the source .mac to close the conditional block.',
        )

    lines: List[str] = []
    cond_py = _translate_conditions(node.conditions, node.condition, scope, ctx.needs)
    lines.append(f'{indent}if {cond_py}:')
    then_lines, then_exec = _convert_block_statements_python(node.then_body, ctx, scope, indent=indent + '    ')
    lines.extend(then_lines)
    if not then_exec:
        lines.append(f'{indent}    pass')

    for branch in node.elseif_branches:
        ei_cond_py = _translate_conditions(branch.conditions, branch.condition, scope, ctx.needs)
        lines.append(f'{indent}elif {ei_cond_py}:')
        ei_lines, ei_exec = _convert_block_statements_python(branch.body, ctx, scope, indent=indent + '    ')
        lines.extend(ei_lines)
        if not ei_exec:
            lines.append(f'{indent}    pass')

    if node.else_body or node.else_line is not None:
        lines.append(f'{indent}else:')
        else_lines, else_exec = _convert_block_statements_python(node.else_body, ctx, scope, indent=indent + '    ')
        lines.extend(else_lines)
        if not else_exec:
            lines.append(f'{indent}    pass')

    return lines


def _format_todo_stub(
    line_start: int,
    summary: str,
    hint: str,
    raw_lines: Sequence[str],
    indent: str,
) -> List[str]:
    out = [f'{indent}# TODO (line {line_start}): {summary}']
    if hint:
        out.append(f'{indent}# Hint: {hint}')
    for raw in raw_lines:
        text = raw.rstrip('\r\n')
        out.append(f'{indent}#   {text}' if text else f'{indent}#')
    return out


def _extract_run_target(raw_text: str) -> Tuple[str, str]:
    '''Return (target_name, trailing_args) from !RUN or !XRUN statement text.'''
    s = raw_text.strip()
    parts = s.split(None, 1)
    rest = parts[1].strip() if len(parts) > 1 else ''
    if ',' in parts[0]:
        _, extra = parts[0].split(',', 1)
        rest = (extra + (' ' + rest if rest else '')).strip()
    if not rest:
        return '', ''
    if ',' in rest:
        first, tail = rest.split(',', 1)
        return _unquote_single(first.strip()), tail.strip()
    tokens = rest.split(None, 1)
    return _unquote_single(tokens[0].strip()), (tokens[1].strip() if len(tokens) > 1 else '')


def _directive_rewrite_hint(directive: Optional[str]) -> str:
    d = (directive or '').upper()
    hints = {
        '!GOSUB': 'Refactor subroutine target into a Python helper function and call it directly.',
        '!RETURN': 'Use Python function return instead of !GOSUB/!RETURN.',
        '!BACKTO': 'Replace !BACKTO with a Python while/for loop.',
        '!ONERR': 'Wrap operations in Python try/except blocks.',
        '!LOCDBOFF': 'Use ActiveProject.AddFile(...) or logical names registered in the active Studio RM project.',
        '!LOCDBON': 'Use logical names registered in the active Studio RM project.',
        '!ECHO': 'Replace !ECHO with Python print(...).',
        '!PAUSE': 'Remove !PAUSE or replace with input(...) for manual confirmation.',
        '!VARLOAD': 'Load parameters from JSON/CSV or Python dict instead of !VARLOAD.',
        '!VARSAVE': 'Save parameters to JSON/CSV instead of !VARSAVE.',
    }
    return hints.get(d, 'Rewrite this directive using standard Python or dmstudio COM APIs.')


def _convert_process_call_python(node: ProcessCall, ctx: _ConverterContext, scope: _VarScope, indent: str) -> List[str]:
    cmd_lower = node.command.lower()
    engine, schema = _get_engine_and_schema(cmd_lower)

    is_interactive = cmd_lower in command_registry.INTERACTIVE_COMMANDS or (
        schema is not None and schema.get('process_type') == 'interactive'
    )
    if is_interactive:
        ctx.stats['interactive_checkpoints'] += 1
        ctx.stats['todo_stubs'] += 1
        hint = f"Execute '!{cmd_lower.upper()}' manually in Studio RM 3D Viewport / dialog before resuming."
        ctx.add_warning(
            code='INTERACTIVE_PROCESS',
            line=node.line_start,
            node_type=node.node_type,
            message=f"Interactive process '!{node.raw_command or cmd_lower}' cannot be automated headlessly.",
            hint=hint,
        )
        return _format_todo_stub(
            node.line_start,
            f"Human Checkpoint — interactive process '!{node.raw_command or cmd_lower}'",
            hint,
            node.raw_lines or [f'!{cmd_lower}'],
            indent,
        )

    if schema is None:
        ctx.stats['fallback_processes'] += 1
        ctx.add_warning(
            code='UNKNOWN_PROCESS',
            line=node.line_start,
            node_type=node.node_type,
            message=f"Process '!{node.raw_command or cmd_lower}' is not in command_registry; emitted oScript.Parsecommand() fallback.",
            hint='Verify the process name against Studio RM or wrap custom command syntax manually.',
        )
        raw_parts = [cmd_lower]
        for k, v in node.files.items():
            raw_parts.append(f'&{k.lower()}={v}')
        for k, v in node.fields.items():
            raw_parts.append(f'*{k.lower()}={v}')
        for k, v in node.params.items():
            raw_parts.append(f'@{k.lower()}={v}')
        raw_parts.extend(node.positional_args)
        cmd_str = ' '.join(raw_parts)
        if node.retrieval:
            cmd_str += f'{{{node.retrieval}}}'
        expr = _translate_interpolated_string(cmd_str, scope)
        return [f'{indent}oScript.Parsecommand({expr})']

    ctx.stats['translated_processes'] += 1
    kwargs_pairs, _ = _build_process_kwargs(node, schema, scope)
    return _format_call(engine or 'cmd', cmd_lower, kwargs_pairs, indent=indent)


def _convert_raw_statement_python(node: RawStatement, ctx: _ConverterContext, indent: str) -> Tuple[List[str], bool]:
    directive = (node.directive or '').upper()

    if node.kind == 'prose':
        return [f'{indent}# {ln.rstrip()}' if ln.strip() else f'{indent}#' for ln in node.raw_lines], False

    if directive == '!RUN':
        target, trailing = _extract_run_target(node.text)
        if target and target in ctx.same_file_macros:
            ctx.called_same_file_macros.add(target)
            fn_name = ctx.same_file_macros[target]
            call_line = f'{indent}{fn_name}(cmd, files, oScript)'
            if trailing:
                return [f'{indent}# !RUN args: {trailing}', call_line], True
            return [call_line], True
        ctx.stats['todo_stubs'] += 1
        hint = f"Convert target macro '{target or '<unknown>'}' separately and call its Python function here."
        ctx.add_warning(
            code='EXTERNAL_RUN',
            line=node.line_start,
            node_type=node.node_type,
            message=f"External !RUN target '{target}' is outside this single-file conversion scope.",
            hint=hint,
        )
        return _format_todo_stub(node.line_start, f'External !RUN call ({target})', hint, node.raw_lines or [node.text], indent), False

    if directive in ('!XRUN', '!NOXRUN'):
        target, _ = _extract_run_target(node.text)
        ctx.stats['todo_stubs'] += 1
        hint = f"Convert external macro '{target or '<external>'}' separately without crawling external paths."
        ctx.add_warning(
            code='EXTERNAL_RUN',
            line=node.line_start,
            node_type=node.node_type,
            message=f"External {directive} call is not followed across disk paths.",
            hint=hint,
        )
        return _format_todo_stub(node.line_start, f'External {directive} call', hint, node.raw_lines or [node.text], indent), False

    if directive in ('!SCREEN', '!PROMPT'):
        ctx.stats['interactive_checkpoints'] += 1
        ctx.stats['todo_stubs'] += 1
        hint = f"Replace interactive '{directive}' prompt with explicit Python parameters or a Human Checkpoint."
        ctx.add_warning(
            code='INTERACTIVE_DIRECTIVE',
            line=node.line_start,
            node_type=node.node_type,
            message=f"Interactive directive '{directive}' blocks unattended execution.",
            hint=hint,
        )
        return _format_todo_stub(
            node.line_start,
            f'Human Checkpoint — interactive directive {directive}',
            hint,
            node.raw_lines or [node.text],
            indent,
        ), False

    ctx.stats['todo_stubs'] += 1
    code = 'MALFORMED_STATEMENT' if node.kind == 'malformed' else 'UNSTRUCTURED_DIRECTIVE'
    hint = _directive_rewrite_hint(directive)
    ctx.add_warning(
        code=code,
        line=node.line_start,
        node_type=node.node_type,
        message=f"Unsupported or unstructured statement '{directive or node.kind}' preserved as # TODO stub.",
        hint=hint,
    )
    return _format_todo_stub(
        node.line_start,
        f"Unsupported {directive or node.kind} statement",
        hint,
        node.raw_lines or [node.text],
        indent,
    ), False


def _convert_block_statements_python(
    statements: Sequence[MacroNode],
    ctx: _ConverterContext,
    scope: _VarScope,
    indent: str = '    ',
) -> Tuple[List[str], bool]:
    '''Convert a list of MacroNode statements to Python lines. Returns (lines, has_exec_stmt).'''
    lines: List[str] = []
    has_exec = False

    for node in statements:
        ctx.stats['total_statements'] += 1
        if isinstance(node, BlankLine):
            if lines and lines[-1] != '':
                lines.append('')
        elif isinstance(node, Comment):
            text = node.text.strip()
            lines.append(f'{indent}# {text}' if text else f'{indent}#')
        elif isinstance(node, LetDirective):
            ctx.stats['let_assignments'] += 1
            py_var = scope.register(node.variable)
            py_rhs = _translate_let_rhs(node.expression, scope, ctx.needs)
            suffix = f'  # {node.inline_comment}' if node.inline_comment else ''
            lines.append(f'{indent}{py_var} = {py_rhs}{suffix}')
            has_exec = True
        elif isinstance(node, ProcessCall):
            call_lines = _convert_process_call_python(node, ctx, scope, indent)
            lines.extend(call_lines)
            has_exec = True
        elif isinstance(node, ExtraBlock):
            lines.extend(_convert_extra_block_python(node, ctx, scope, indent))
            has_exec = True
        elif isinstance(node, ProtomBlock):
            lines.extend(_convert_protom_block_python(node, ctx, scope, indent))
            has_exec = True
        elif isinstance(node, InpfilBlock):
            lines.extend(_convert_inpfil_block_python(node, ctx, scope, indent))
            has_exec = True
        elif isinstance(node, IfBlock):
            lines.extend(_convert_if_block_python(node, ctx, scope, indent))
            has_exec = True
        elif isinstance(node, IfSingleLine):
            if node.action_type == 'LET' and '=' in node.action_target:
                ctx.stats['if_blocks'] += 1
                ctx.stats['let_assignments'] += 1
                cond_py = _translate_conditions(node.conditions, node.condition, scope, ctx.needs)
                lhs, rhs = node.action_target.split('=', 1)
                py_var = scope.register(lhs.strip())
                py_rhs = _translate_let_rhs(rhs.strip(), scope, ctx.needs)
                lines.append(f'{indent}if {cond_py}:')
                lines.append(f'{indent}    {py_var} = {py_rhs}')
                has_exec = True
            else:
                ctx.stats['todo_stubs'] += 1
                hint = 'Replace single-line conditional jump with structured if/else or Python loop.'
                ctx.add_warning(
                    code='UNSTRUCTURED_IF_JUMP',
                    line=node.line_start,
                    node_type=node.node_type,
                    message=f"Unstructured single-line !IF {node.action_type} jump preserved as # TODO stub.",
                    hint=hint,
                )
                lines.extend(_format_todo_stub(node.line_start, f'Unstructured !IF {node.action_type}', hint, node.raw_lines, indent))
        elif isinstance(node, LabelDirective):
            ctx.stats['todo_stubs'] += 1
            hint = 'Replace !LABEL/!GOTO control flow with Python functions or while/for loops.'
            ctx.add_warning(
                code='UNSTRUCTURED_LABEL',
                line=node.line_start,
                node_type=node.node_type,
                message=f"Unstructured label '{node.label}' preserved as # TODO stub.",
                hint=hint,
            )
            lines.extend(_format_todo_stub(node.line_start, f'Unstructured label {node.label}', hint, node.raw_lines, indent))
        elif isinstance(node, GotoDirective):
            ctx.stats['todo_stubs'] += 1
            hint = 'Replace !GOTO with structured Python if/while/for control flow.'
            ctx.add_warning(
                code='UNSTRUCTURED_GOTO',
                line=node.line_start,
                node_type=node.node_type,
                message=f"Unstructured !GOTO '{node.target}' preserved as # TODO stub.",
                hint=hint,
            )
            lines.extend(_format_todo_stub(node.line_start, f'Unstructured !GOTO {node.target}', hint, node.raw_lines, indent))
        elif isinstance(node, FileDirective):
            ctx.stats['todo_stubs'] += 1
            hint = 'Use os.path.exists(...) or dm_io.read_datamine_header(...) instead of !FILE.'
            ctx.add_warning(
                code='UNSUPPORTED_FILE_DIRECTIVE',
                line=node.line_start,
                node_type=node.node_type,
                message='!FILE existence/record-count check preserved as # TODO stub.',
                hint=hint,
            )
            lines.extend(_format_todo_stub(node.line_start, 'Unsupported !FILE directive', hint, node.raw_lines, indent))
        elif isinstance(node, FieldDirective):
            ctx.stats['todo_stubs'] += 1
            hint = 'Use dm_io.read_datamine(...) and pandas DataFrame indexing instead of !FIELD.'
            ctx.add_warning(
                code='UNSUPPORTED_FIELD_DIRECTIVE',
                line=node.line_start,
                node_type=node.node_type,
                message='!FIELD record lookup preserved as # TODO stub.',
                hint=hint,
            )
            lines.extend(_format_todo_stub(node.line_start, 'Unsupported !FIELD directive', hint, node.raw_lines, indent))
        elif isinstance(node, PicrecBlock):
            ctx.stats['todo_stubs'] += 1
            hint = 'Use cmd.selcop(..., retrieval=...) or cmd.copy(..., retrieval=...) instead of inline !PICREC.'
            ctx.add_warning(
                code='UNSUPPORTED_PICREC_BLOCK',
                line=node.line_start,
                node_type=node.node_type,
                message='Inline !PICREC selection block preserved as # TODO stub.',
                hint=hint,
            )
            lines.extend(_format_todo_stub(node.line_start, 'Inline !PICREC block', hint, node.raw_lines, indent))
        elif isinstance(node, OpsysBlock):
            ctx.stats['todo_stubs'] += 1
            hint = 'Use Python os, shutil, glob, or subprocess.run(...) instead of !OPSYS.'
            ctx.add_warning(
                code='UNSUPPORTED_OPSYS_BLOCK',
                line=node.line_start,
                node_type=node.node_type,
                message='Inline !OPSYS shell command block preserved as # TODO stub.',
                hint=hint,
            )
            lines.extend(_format_todo_stub(node.line_start, 'Inline !OPSYS block', hint, node.raw_lines, indent))
        elif isinstance(node, RawStatement):
            raw_out, raw_exec = _convert_raw_statement_python(node, ctx, indent)
            lines.extend(raw_out)
            if raw_exec:
                has_exec = True

    while lines and lines[-1] == '':
        lines.pop()
    return lines, has_exec


def _select_blocks(doc: MacroDocument, macro_name: Optional[str]) -> List[MacroBlock]:
    if macro_name is None:
        return list(doc.macros)
    matches = [b for b in doc.macros if b.name == macro_name]
    if not matches:
        available = [b.name for b in doc.macros]
        raise ValueError(f"Macro '{macro_name}' not found. Available macros: {available}")
    return matches


def _convert_outside_nodes_python(
    nodes: Sequence[MacroNode],
    ctx: _ConverterContext,
) -> List[str]:
    '''Convert preamble/epilogue/leading nodes outside macro blocks into module-level comments/stubs.'''
    out: List[str] = []
    scope = _VarScope()
    for node in nodes:
        if isinstance(node, BlankLine):
            continue
        if isinstance(node, Comment):
            txt = node.text.strip()
            out.append(f'# {txt}' if txt else '#')
        elif isinstance(node, RawStatement):
            raw_out, _ = _convert_raw_statement_python(node, ctx, indent='')
            out.extend(raw_out)
        else:
            stub, _ = _convert_block_statements_python([node], ctx, scope, indent='')
            out.extend(stub)
    return out


def _render_python_script(ctx: _ConverterContext) -> str:
    body_sections: List[List[str]] = []

    preamble_lines: List[str] = []
    if len(ctx.selected_blocks) == len(ctx.doc.macros) and ctx.doc.preamble:
        preamble_lines = _convert_outside_nodes_python(ctx.doc.preamble, ctx)

    for blk in ctx.selected_blocks:
        if not blk.closed:
            ctx.add_warning(
                code='UNCLOSED_MACRO_BLOCK',
                line=blk.line_start,
                node_type='MacroBlock',
                message=f"Macro '{blk.name or '<unnamed>'}' was not closed with !END.",
                hint='Add !END at the end of the macro block.',
            )
        scope = _VarScope()
        fn_name = ctx.same_file_macros[blk.name]
        fn_lines: List[str] = []
        if len(ctx.selected_blocks) == len(ctx.doc.macros) and blk.leading_nodes:
            fn_lines.extend(_convert_outside_nodes_python(blk.leading_nodes, ctx))
        fn_lines.append(f'def {fn_name}(cmd, files, oScript=None):')
        if blk.description:
            fn_lines.append(f"    '''{blk.description}'''")
        stmt_lines, has_exec = _convert_block_statements_python(blk.statements, ctx, scope, indent='    ')
        fn_lines.extend(stmt_lines)
        if not has_exec:
            fn_lines.append('    pass')
        body_sections.append(fn_lines)

    epilogue_lines: List[str] = []
    if len(ctx.selected_blocks) == len(ctx.doc.macros) and ctx.doc.epilogue:
        epilogue_lines = _convert_outside_nodes_python(ctx.doc.epilogue, ctx)

    header_lines: List[str] = [
        "'''",
        'Auto-generated Python COM workflow converted from classic Datamine .mac.',
        "'''",
        '',
    ]
    if 'math' in ctx.needs:
        header_lines.append('import math')
    if 'pandas' in ctx.needs:
        header_lines.append('import pandas as pd')
    header_lines.append('from dmstudio import dmcommands, dmfiles')
    if 'special' in ctx.needs:
        header_lines.append('from dmstudio import special')
    header_lines.append('')
    header_lines.append('')

    out_lines: List[str] = list(header_lines)
    if preamble_lines:
        out_lines.extend(preamble_lines)
        out_lines.append('')
    for sec in body_sections:
        out_lines.extend(sec)
        out_lines.append('')
        out_lines.append('')
    if epilogue_lines:
        out_lines.extend(epilogue_lines)
        out_lines.append('')

    out_lines.append('def main():')
    out_lines.append("    cmd = dmcommands.init(version='StudioRM')")
    out_lines.append("    files = dmfiles.init(version='StudioRM')")
    out_lines.append("    oScript = getattr(cmd, 'oScript', None)")
    if ctx.selected_blocks:
        entry_blocks = [
            blk for blk in ctx.selected_blocks if blk.name not in ctx.called_same_file_macros
        ] or list(ctx.selected_blocks)
        for blk in entry_blocks:
            fn_name = ctx.same_file_macros[blk.name]
            out_lines.append(f'    {fn_name}(cmd, files, oScript)')
    else:
        out_lines.append('    pass')
    out_lines.append('')
    out_lines.append('')
    out_lines.append("if __name__ == '__main__':")
    out_lines.append('    main()')
    out_lines.append('')

    return '\n'.join(out_lines)


def document_to_python(
    doc: MacroDocument,
    macro_name: Optional[str] = None,
    strict: bool = False,
) -> ConversionResult:
    '''Convert a parsed MacroDocument into a Python COM script ConversionResult.'''
    selected = _select_blocks(doc, macro_name)
    ctx = _ConverterContext(doc=doc, selected_blocks=selected, strict=strict)
    ctx.stats['target'] = 'python'
    code = _render_python_script(ctx)
    ctx.stats['warnings_count'] = len(ctx.warnings)
    if strict and ctx.warnings:
        summary = '; '.join(f'line {w.line} [{w.code}]: {w.message}' for w in ctx.warnings)
        raise MacroConversionError(f'Strict conversion failed with {len(ctx.warnings)} warning(s): {summary}')
    return ConversionResult(code=code, notebook=None, warnings=ctx.warnings, stats=ctx.stats)


def macro_to_python(
    text: str,
    macro_name: Optional[str] = None,
    strict: bool = False,
    source_path: Optional[str] = None,
) -> ConversionResult:
    '''Parse classic Datamine .mac text and convert it to a Python COM script.'''
    doc = parse_macro(text, source_path=source_path)
    return document_to_python(doc, macro_name=macro_name, strict=strict)


def macro_file_to_python(
    path: str,
    macro_name: Optional[str] = None,
    strict: bool = False,
    encoding: str = 'utf-8',
) -> ConversionResult:
    '''Read, parse, and convert a classic .mac file to a Python COM script.'''
    doc = parse_macro_file(path, encoding=encoding)
    return document_to_python(doc, macro_name=macro_name, strict=strict)


def _convert_block_statements_notebook(
    statements: Sequence[MacroNode],
    ctx: _ConverterContext,
    scope: _VarScope,
    nb: Any,
) -> None:
    '''Emit grouped Markdown, setup, process, and checkpoint cells for a macro block.'''
    comment_buf: List[str] = []
    let_buf: List[str] = []

    def _flush_comments() -> None:
        if comment_buf:
            nb.add_markdown('\n'.join(comment_buf))
            comment_buf.clear()

    def _flush_lets() -> None:
        if let_buf:
            nb.add_code('# Macro variable setup\n' + '\n'.join(let_buf))
            let_buf.clear()

    for node in statements:
        if isinstance(node, BlankLine):
            ctx.stats['total_statements'] += 1
            continue

        if isinstance(node, Comment):
            ctx.stats['total_statements'] += 1
            _flush_lets()
            comment_buf.append(node.text.strip())
            continue

        _flush_comments()

        if isinstance(node, LetDirective):
            ctx.stats['total_statements'] += 1
            ctx.stats['let_assignments'] += 1
            py_var = scope.register(node.variable)
            py_rhs = _translate_let_rhs(node.expression, scope, ctx.needs)
            suffix = f'  # {node.inline_comment}' if node.inline_comment else ''
            let_buf.append(f'{py_var} = {py_rhs}{suffix}')
            continue

        _flush_lets()
        ctx.stats['total_statements'] += 1

        if isinstance(node, ProcessCall):
            cmd_lower = node.command.lower()
            _, schema = _get_engine_and_schema(cmd_lower)
            is_interactive = cmd_lower in command_registry.INTERACTIVE_COMMANDS or (
                schema is not None and schema.get('process_type') == 'interactive'
            )
            if is_interactive:
                ctx.stats['interactive_checkpoints'] += 1
                hint = f"Execute '!{cmd_lower.upper()}' manually in Studio RM 3D Viewport / dialog before continuing."
                ctx.add_warning(
                    code='INTERACTIVE_PROCESS',
                    line=node.line_start,
                    node_type=node.node_type,
                    message=f"Interactive process '!{node.raw_command or cmd_lower}' cannot be automated headlessly.",
                    hint=hint,
                )
                raw_text = '\n'.join(node.raw_lines or [f'!{cmd_lower}'])
                out_file = node.files.get('OUT')
                instructions = f"{hint}\n\nOriginal macro (line {node.line_start}):\n```datamine\n{raw_text}\n```"
                nb.add_command_step(
                    command_name=cmd_lower,
                    instructions=instructions,
                    output_verify_file=out_file if out_file and not _VAR_TOKEN_RE.search(out_file) else None,
                    is_interactive=True,
                )
            else:
                lines = _convert_process_call_python(node, ctx, scope, indent='')
                nb.add_code('\n'.join(lines))
            continue

        if isinstance(node, ExtraBlock):
            nb.add_code('\n'.join(_convert_extra_block_python(node, ctx, scope, indent='')))
            continue

        if isinstance(node, ProtomBlock):
            nb.add_code('\n'.join(_convert_protom_block_python(node, ctx, scope, indent='')))
            continue

        if isinstance(node, InpfilBlock):
            nb.add_code('\n'.join(_convert_inpfil_block_python(node, ctx, scope, indent='')))
            continue

        if isinstance(node, IfBlock):
            nb.add_code('\n'.join(_convert_if_block_python(node, ctx, scope, indent='')))
            continue

        if isinstance(node, IfSingleLine) and node.action_type == 'LET' and '=' in node.action_target:
            ctx.stats['if_blocks'] += 1
            ctx.stats['let_assignments'] += 1
            cond_py = _translate_conditions(node.conditions, node.condition, scope, ctx.needs)
            lhs, rhs = node.action_target.split('=', 1)
            py_var = scope.register(lhs.strip())
            py_rhs = _translate_let_rhs(rhs.strip(), scope, ctx.needs)
            nb.add_code(f'if {cond_py}:\n    {py_var} = {py_rhs}')
            continue

        if isinstance(node, RawStatement):
            directive = (node.directive or '').upper()
            if directive == '!RUN':
                target, trailing = _extract_run_target(node.text)
                if target and target in ctx.same_file_macros:
                    ctx.called_same_file_macros.add(target)
                    note = f'### Same-file Macro Call: `{target}`\n\nSee section **`## Macro: {target}`**.'
                    if trailing:
                        note += f'\n\nArguments: `{trailing}`'
                    nb.add_markdown(note)
                    continue
            if directive in ('!SCREEN', '!PROMPT'):
                ctx.stats['interactive_checkpoints'] += 1
                hint = f"Replace interactive '{directive}' prompt with explicit Python parameters or a manual step."
                ctx.add_warning(
                    code='INTERACTIVE_DIRECTIVE',
                    line=node.line_start,
                    node_type=node.node_type,
                    message=f"Interactive directive '{directive}' blocks unattended execution.",
                    hint=hint,
                )
                raw_text = '\n'.join(node.raw_lines or [node.text])
                nb.add_markdown(
                    f"### Interactive Directive: {directive}\n\n"
                    f"> **Human Checkpoint (Studio RM Macro Prompt)**\n"
                    f"> {hint}\n\n"
                    f"```datamine\n{raw_text}\n```"
                )
                continue

        # Remaining unstructured directives / external !RUN / !XRUN / RawStatement
        # Note: total_statements was already incremented above, so emit stub via a single-node helper
        stub_lines, _ = _convert_block_statements_python([node], ctx, scope, indent='')
        ctx.stats['total_statements'] -= 1
        if stub_lines:
            nb.add_code('\n'.join(stub_lines))

    _flush_comments()
    _flush_lets()


def _emit_outside_nodes_notebook(nodes: Sequence[MacroNode], ctx: _ConverterContext, nb: Any) -> None:
    md_lines: List[str] = []
    todo_lines: List[str] = []

    def _flush_md() -> None:
        if md_lines:
            nb.add_markdown('\n'.join(md_lines))
            md_lines.clear()

    def _flush_todo() -> None:
        if todo_lines:
            nb.add_code('\n'.join(todo_lines))
            todo_lines.clear()

    for node in nodes:
        if isinstance(node, BlankLine):
            continue
        if isinstance(node, Comment):
            _flush_todo()
            txt = node.text.strip()
            if txt:
                md_lines.append(txt)
        elif isinstance(node, RawStatement) and node.kind == 'prose':
            _flush_todo()
            txt = node.text.rstrip()
            if txt:
                md_lines.append(txt)
        else:
            _flush_md()
            todo_lines.extend(_convert_outside_nodes_python([node], ctx))
    _flush_md()
    _flush_todo()


def document_to_notebook(
    doc: MacroDocument,
    macro_name: Optional[str] = None,
    strict: bool = False,
    title: Optional[str] = None,
    output_path: Optional[str] = None,
) -> ConversionResult:
    '''Convert a parsed MacroDocument into a NotebookBuilder Jupyter notebook ConversionResult.'''
    from dmstudio.notebook_builder import NotebookBuilder, _split_lines

    selected = _select_blocks(doc, macro_name)
    ctx = _ConverterContext(doc=doc, selected_blocks=selected, strict=strict)
    ctx.stats['target'] = 'notebook'

    resolved_title = title
    if not resolved_title:
        if macro_name:
            resolved_title = f'Macro Workflow: {macro_name}'
        elif doc.source_path:
            resolved_title = f'Macro Workflow: {os.path.basename(doc.source_path)}'
        elif selected:
            resolved_title = f'Macro Workflow: {selected[0].name}'
        else:
            resolved_title = 'Converted Datamine Macro Workflow'

    nb = NotebookBuilder(output_path or 'workflow.ipynb', title=resolved_title)
    init_cell_idx = len(nb._cells)
    nb.add_code('# Datamine COM session initialization (populated after conversion)')

    if macro_name is None and doc.preamble:
        _emit_outside_nodes_notebook(doc.preamble, ctx, nb)

    for blk in selected:
        if not blk.closed:
            ctx.add_warning(
                code='UNCLOSED_MACRO_BLOCK',
                line=blk.line_start,
                node_type='MacroBlock',
                message=f"Macro '{blk.name or '<unnamed>'}' was not closed with !END.",
                hint='Add !END at the end of the macro block.',
            )
        if macro_name is None and blk.leading_nodes:
            _emit_outside_nodes_notebook(blk.leading_nodes, ctx, nb)
        scope = _VarScope()
        header = f'## Macro: {blk.name}'
        if blk.description:
            header += f'\n\n{blk.description}'
        nb.add_markdown(header)
        _convert_block_statements_notebook(blk.statements, ctx, scope, nb)

    if macro_name is None and doc.epilogue:
        _emit_outside_nodes_notebook(doc.epilogue, ctx, nb)

    init_lines: List[str] = ['# Connect to active Datamine Studio RM COM session']
    if 'math' in ctx.needs:
        init_lines.append('import math')
    if 'pandas' in ctx.needs:
        init_lines.append('import pandas as pd')
    init_lines.append('from dmstudio import dmcommands, dmfiles')
    if 'special' in ctx.needs:
        init_lines.append('from dmstudio import special')
    init_lines.append('')
    init_lines.append("cmd = dmcommands.init(version='StudioRM')")
    init_lines.append("files = dmfiles.init(version='StudioRM')")
    init_lines.append("oScript = getattr(cmd, 'oScript', None)")
    nb._cells[init_cell_idx]['source'] = _split_lines('\n'.join(init_lines))

    ctx.stats['warnings_count'] = len(ctx.warnings)
    if strict and ctx.warnings:
        summary = '; '.join(f'line {w.line} [{w.code}]: {w.message}' for w in ctx.warnings)
        raise MacroConversionError(f'Strict conversion failed with {len(ctx.warnings)} warning(s): {summary}')

    return ConversionResult(code=None, notebook=nb.to_dict(), warnings=ctx.warnings, stats=ctx.stats)


def macro_to_notebook(
    text: str,
    macro_name: Optional[str] = None,
    strict: bool = False,
    title: Optional[str] = None,
    output_path: Optional[str] = None,
    source_path: Optional[str] = None,
) -> ConversionResult:
    doc = parse_macro(text, source_path=source_path)
    return document_to_notebook(
        doc,
        macro_name=macro_name,
        strict=strict,
        title=title,
        output_path=output_path,
    )


def macro_file_to_notebook(
    path: str,
    macro_name: Optional[str] = None,
    strict: bool = False,
    title: Optional[str] = None,
    output_path: Optional[str] = None,
    encoding: str = 'utf-8',
) -> ConversionResult:
    doc = parse_macro_file(path, encoding=encoding)
    return document_to_notebook(
        doc,
        macro_name=macro_name,
        strict=strict,
        title=title,
        output_path=output_path,
    )
