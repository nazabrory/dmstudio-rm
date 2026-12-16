'''
dmstudio.macro.builder
----------------------

Zero-COM offline authoring API (MacroBuilder, MacroLibrary, MacroVar) for
generating production-idiomatic classic Datamine .mac files and multi-macro
libraries without opening Studio RM.
'''

import os
import re
from contextlib import contextmanager
from typing import Any, Dict, Iterable, Iterator, List, Mapping, Optional, Sequence, Tuple, Union

from dmstudio import command_registry
from dmstudio.macro.capabilities import (
    FORBIDDEN_MACRO_NAME_CHARS,
    FORBIDDEN_MACRO_NAME_PREFIXES,
    MAC_HARD_LIMITS,
)
from dmstudio.macro.linter import LintReport, _sequential_prefix_and_suffix, lint_macro


_LINE_MAX_CHARS = MAC_HARD_LIMITS['line_max_chars']
_MACRO_NAME_MAX_CHARS = MAC_HARD_LIMITS['macro_name_max_chars']
_STDIN_HELPER_COMMANDS = frozenset({'extra', 'inpfil', 'protom', 'output', 'picrec', 'opsys'})


def _validate_macro_name(name: str) -> str:
    '''Validate classic Datamine <macroname> rules (<= 8 chars, no forbidden chars).'''
    if not isinstance(name, str) or not name or name.strip() != name:
        raise ValueError(f'Invalid macro name {name!r}: must be a non-empty string without leading/trailing whitespace.')
    if len(name) > _MACRO_NAME_MAX_CHARS:
        raise ValueError(
            f'Macro name {name!r} exceeds Studio RM maximum of {_MACRO_NAME_MAX_CHARS} characters '
            f'(got {len(name)}).'
        )
    if name[0] in FORBIDDEN_MACRO_NAME_PREFIXES:
        raise ValueError(f'Macro name {name!r} cannot start with {name[0]!r}.')
    bad_chars = [ch for ch in name if ch in FORBIDDEN_MACRO_NAME_CHARS]
    if bad_chars:
        raise ValueError(f'Macro name {name!r} contains forbidden character(s): {bad_chars!r}.')
    return name


def _validate_rendered_lines(lines: List[str]) -> None:
    '''Enforce Studio RM hard invariants: no <Tab> characters and <= 256 chars per line.'''
    for idx, line in enumerate(lines, start=1):
        if '\t' in line:
            raise ValueError(f'Rendered line {idx} contains an illegal <Tab> character: {line!r}')
        if len(line) > _LINE_MAX_CHARS:
            raise ValueError(
                f'Rendered line {idx} exceeds Studio RM {_LINE_MAX_CHARS}-character limit '
                f'({len(line)} chars): {line!r}'
            )


def _save_macro_text(
    text: str,
    path: Union[str, os.PathLike],
    *,
    encoding: str = 'utf-8',
    validate: bool = True,
) -> str:
    '''Optionally lint rendered .mac text and write it to disk, returning the absolute path.'''
    if validate:
        report = lint_macro(text)
        if not report.is_valid:
            details = '; '.join(f'line {d.line} [{d.code}]: {d.message}' for d in report.errors)
            raise ValueError(f'Macro lint failed with {report.error_count} error(s): {details}')
    abs_path = os.path.abspath(os.fspath(path))
    parent = os.path.dirname(abs_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(abs_path, 'w', encoding=encoding, newline='\n') as fh:
        fh.write(text)
    return abs_path


class MacroVar(str):
    '''
    String-like reference to a classic Datamine macro substitution variable ($NAME#).

    Subclasses str so f-strings and suffix concatenation (e.g. f"{topo}tr")
    naturally evaluate to "$TOPO#tr".
    '''

    def __new__(cls, name: str) -> 'MacroVar':
        clean = _normalize_var_name(name)
        token = f'${clean}#'
        obj = super().__new__(cls, token)
        obj.name = clean
        obj.token = token
        return obj

    def __repr__(self) -> str:
        return f'MacroVar({super().__repr__()})'


def _format_let_value(value: Any, *, quote: Optional[bool] = None) -> str:
    '''Format a !LET RHS value, preserving expressions/variables while quoting plain spaced strings.'''
    if isinstance(value, bool):
        return '1' if value else '0'
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value)
    if '\t' in text or '\n' in text or '\r' in text:
        raise ValueError('!LET value cannot contain tabs or newlines.')
    if quote is True:
        return text if (text.startswith("'") and text.endswith("'")) else f"'{text}'"
    if quote is False:
        return text
    is_already_quoted = len(text) >= 2 and text.startswith("'") and text.endswith("'")
    is_braced_expr = len(text) >= 2 and text.startswith('{') and text.endswith('}')
    has_expr_syntax = any(ch in text for ch in ('$', '{', '}', '+', '*', '/', '(', ')'))
    if not is_already_quoted and not is_braced_expr and not has_expr_syntax and (' ' in text or ',' in text):
        return f"'{text}'"
    return text


def _normalize_stdin_lines(lines: Union[str, Sequence[Any]]) -> List[str]:
    '''Normalize a str or sequence of lines into a flat list of strings without tabs.'''
    raw = lines.splitlines() if isinstance(lines, str) else [str(item) for item in lines]
    result: List[str] = []
    for item in raw:
        for sub in item.splitlines() or ['']:
            if '\t' in sub:
                raise ValueError(f'Inline stdin line cannot contain <Tab>: {sub!r}')
            result.append(sub)
    return result


def _ensure_terminator(lines: List[str], terminator: str) -> List[str]:
    '''Append a process stdin terminator (GO, END, EXIT) unless already present at the end.'''
    term_upper = terminator.upper()
    last_non_empty = ''
    for ln in reversed(lines):
        stripped = ln.strip()
        if stripped:
            last_non_empty = stripped
            break
    if last_non_empty.upper() != term_upper:
        return [*lines, terminator]
    return list(lines)


def _format_dd_field(field: Union[str, Sequence[Any], Mapping[str, Any]]) -> str:
    '''Format an INPFIL Data Definition field line from str, tuple/list, or dict.'''
    if isinstance(field, str):
        line = field.strip()
        if not line or '\t' in line:
            raise ValueError(f'Invalid INPFIL field definition {field!r}.')
        return line
    if isinstance(field, Mapping):
        fname = str(field['name']).strip()
        ftype = str(field.get('type', 'N')).strip().upper()
        stored = str(field.get('stored', 'Y')).strip().upper()
        default = str(field.get('default', '-')).strip()
        if ftype == 'A':
            length = int(field.get('length', 8))
            return f'{fname} A {length} {stored} {default}'
        if ftype == 'N':
            return f'{fname} N {stored} {default}'
        raise ValueError(f'Unsupported INPFIL field type {ftype!r}; expected A or N.')
    if isinstance(field, Sequence):
        parts = list(field)
        if len(parts) < 2:
            raise ValueError(f'INPFIL field tuple must have at least (name, type): {field!r}.')
        fname = str(parts[0]).strip()
        ftype = str(parts[1]).strip().upper()
        if ftype == 'A':
            length = int(parts[2]) if len(parts) > 2 else 8
            stored = str(parts[3]).strip().upper() if len(parts) > 3 else 'Y'
            default = str(parts[4]).strip() if len(parts) > 4 else '-'
            return f'{fname} A {length} {stored} {default}'
        if ftype == 'N':
            stored = str(parts[2]).strip().upper() if len(parts) > 2 else 'Y'
            default = str(parts[3]).strip() if len(parts) > 3 else '-'
            return f'{fname} N {stored} {default}'
        raise ValueError(f'Unsupported INPFIL field type {ftype!r}; expected A or N.')
    raise ValueError(f'Unsupported INPFIL field spec: {field!r}.')


def _yn_flag(value: Union[bool, str]) -> str:
    if isinstance(value, bool):
        return 'Y' if value else 'N'
    text = str(value).strip().upper()
    if text in ('Y', 'YES', '1', 'TRUE'):
        return 'Y'
    if text in ('N', 'NO', '0', 'FALSE'):
        return 'N'
    raise ValueError(f'Expected Y/N or bool, got {value!r}.')


def _normalize_label(label: str) -> str:
    '''Validate and clean a classic .mac jump label (up to 16 chars, no whitespace/colons).'''
    if not isinstance(label, str):
        raise ValueError(f'Label must be a string, got {type(label).__name__}.')
    clean = label.strip().lstrip('!').rstrip(':')
    max_len = MAC_HARD_LIMITS['label_max_chars']
    if not clean or any(ch.isspace() or ch == ':' for ch in clean):
        raise ValueError(f'Invalid label {label!r}: must be a non-empty token without spaces or colons.')
    if len(clean) > max_len:
        raise ValueError(f'Label {clean!r} exceeds Studio RM maximum of {max_len} characters ({len(clean)}).')
    return clean


def _format_condition(condition: Union[str, Sequence[str]]) -> str:
    '''Normalize a single condition string or sequence of ANDed conditions.'''
    if isinstance(condition, str):
        cond = condition.strip()
    elif isinstance(condition, Sequence):
        cond = ', '.join(str(c).strip() for c in condition if str(c).strip())
    else:
        cond = str(condition).strip()
    if cond.upper().endswith(', THEN'):
        cond = cond[:-6].rstrip()
    elif cond.upper().endswith(' THEN'):
        cond = cond[:-5].rstrip().rstrip(',').rstrip()
    if not cond:
        raise ValueError('Conditional expression cannot be empty.')
    if '\t' in cond or '\n' in cond or '\r' in cond:
        raise ValueError('Conditional expression cannot contain tabs or newlines.')
    return cond


def _normalize_var_name(name: str) -> str:
    if not isinstance(name, str):
        raise ValueError(f'Variable name must be a string, got {type(name).__name__}.')
    clean = name.strip()
    if clean.startswith('$'):
        clean = clean[1:]
    if clean.endswith('#'):
        clean = clean[:-1]
    clean = clean.upper()
    if not clean or not re.fullmatch(r'[A-Z0-9_]+', clean):
        raise ValueError(f'Invalid macro variable name {name!r}: must contain alphanumeric/underscore characters.')
    token = f'${clean}#'
    max_modern = MAC_HARD_LIMITS['var_name_max_chars_modern']
    if len(token) > max_modern:
        raise ValueError(
            f'Variable token {token!r} exceeds maximum length of {max_modern} characters ({len(token)}).'
        )
    return clean


def _format_param_value(value: Any) -> str:
    '''Format an @PARAM value for classic .mac rendering.'''
    if isinstance(value, bool):
        return '1' if value else '0'
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value)
    if '\t' in text or '\n' in text or '\r' in text:
        raise ValueError(f'Parameter value {text!r} cannot contain tabs or newlines.')
    is_quoted = len(text) >= 2 and text.startswith("'") and text.endswith("'")
    is_braced = len(text) >= 2 and text.startswith('{') and text.endswith('}')
    is_var = text.startswith('$') and text.endswith('#')
    if not is_quoted and not is_braced and not is_var and (' ' in text or ',' in text):
        return f"'{text}'"
    return text


def _resolve_sequential_arg(
    list_name: str,
    prefix: str,
    suffix: str,
    list_val: Any,
    kwargs_dict: Dict[str, Any],
) -> Optional[List[str]]:
    '''Resolve canonical list, numbered kwargs (key1_f), or singular alias (key_f).'''
    pat_numbered = re.compile(rf'^{re.escape(prefix)}(\d+)(?:_{re.escape(suffix)})?$', re.IGNORECASE)
    pat_singular = re.compile(rf'^{re.escape(prefix)}(?:_{re.escape(suffix)})?$', re.IGNORECASE)

    numbered: Dict[int, Any] = {}
    singular: Dict[str, Any] = {}
    consumed: List[str] = []

    for k, v in kwargs_dict.items():
        m_num = pat_numbered.match(k)
        if m_num:
            idx = int(m_num.group(1))
            if idx < 1:
                raise ValueError(f"Sequential index for '{prefix}' must be >= 1, got {idx}.")
            if idx in numbered:
                raise ValueError(f"Duplicate sequential argument provided for '{prefix}{idx}'.")
            numbered[idx] = v
            consumed.append(k)
        elif pat_singular.match(k):
            singular[k] = v
            consumed.append(k)

    for k in consumed:
        del kwargs_dict[k]

    has_list = list_val is not None and list_val != ['optional'] and list_val != 'optional'

    if singular:
        if len(singular) > 1:
            raise ValueError(f"Duplicate singular alias arguments provided for '{prefix}': {list(singular.keys())}")
        singular_k, singular_v = next(iter(singular.items()))
        if has_list:
            raise ValueError(f"Cannot specify both canonical list '{list_name}' and singular alias '{singular_k}'.")
        if numbered:
            raise ValueError(
                f"Cannot specify both individual keyword arguments and singular alias '{singular_k}' for '{prefix}'."
            )
        if singular_v is None or singular_v == 'optional':
            return None
        if isinstance(singular_v, (list, tuple)):
            return [str(x) for x in singular_v]
        return [str(singular_v)]

    if numbered:
        if has_list:
            raise ValueError(f"Cannot specify both canonical list '{list_name}' and individual keyword arguments for '{prefix}'.")
        sorted_indices = sorted(numbered.keys())
        for expected_idx in range(1, len(sorted_indices) + 1):
            if expected_idx not in numbered:
                raise ValueError(
                    f"Gap detected in sequential arguments for '{list_name}': expected index {expected_idx}, but it was not provided."
                )
        return [str(numbered[i]) for i in range(1, len(sorted_indices) + 1)]

    if not has_list:
        return None
    if isinstance(list_val, str):
        return [list_val]
    return [str(x) for x in list_val]


def _format_token(pname: str, value: Any) -> str:
    '''Format a single canonical _i/_o/_f/_p parameter into classic .mac syntax.'''
    val_str = str(value)
    if '\t' in val_str or '\n' in val_str or '\r' in val_str:
        raise ValueError(f'Argument {pname!r} value cannot contain tabs or newlines.')
    if pname.endswith('_i') or pname.endswith('_o'):
        token_name = pname[:-2].upper()
        return f'&{token_name}({val_str})'
    if pname.endswith('_f'):
        token_name = pname[:-2].upper()
        return f'*{token_name}({val_str})'
    if pname.endswith('_p'):
        token_name = pname[:-2].upper()
        return f'@{token_name}={_format_param_value(value)}'
    raise ValueError(f'Unsupported parameter naming convention {pname!r}: expected _i, _o, _f, or _p suffix.')


def _format_retrieval_token(retrieval: Any) -> Optional[str]:
    '''Format retrieval criteria as a Studio RM {criteria} token without double-bracing.'''
    if retrieval is None or retrieval == 'optional':
        return None
    ret_str = str(retrieval).strip()
    if not ret_str:
        return None
    if '\t' in ret_str or '\n' in ret_str or '\r' in ret_str:
        raise ValueError('Retrieval criteria cannot contain tabs or newlines.')
    if ret_str.startswith('{') and ret_str.endswith('}'):
        return ret_str
    return f'{{{ret_str}}}'


def _schema_to_tokens(schema: Dict[str, Any], kwargs: Dict[str, Any]) -> List[str]:
    '''Convert command_registry schema + user kwargs into canonical .mac argument tokens.'''
    cmd_name = schema['name']
    remaining = dict(kwargs)
    tokens: List[str] = []
    has_kwargs = any(p['name'] == 'kwargs' for p in schema['parameters'])

    for p in schema['parameters']:
        pname = p['name']
        pdefault = p['default']
        if pname in ('arguments', 'retrieval', 'kwargs'):
            continue

        if pdefault == "['optional']":
            prefix, suffix = _sequential_prefix_and_suffix(pname)
            list_val = remaining.pop(pname, None)
            if has_kwargs:
                seq_vals = _resolve_sequential_arg(pname, prefix, suffix, list_val, remaining)
            else:
                if list_val is None or list_val == ['optional'] or list_val == 'optional':
                    seq_vals = None
                elif isinstance(list_val, str):
                    seq_vals = [list_val]
                else:
                    seq_vals = [str(x) for x in list_val]
            if seq_vals:
                vtype = '&' if suffix in ('i', 'o') else '*'
                for idx, val in enumerate(seq_vals, start=1):
                    val_str = str(val)
                    if '\t' in val_str or '\n' in val_str or '\r' in val_str:
                        raise ValueError(f'Sequential argument {pname!r} cannot contain tabs or newlines.')
                    tokens.append(f'{vtype}{prefix.upper()}{idx}({val_str})')
            continue

        val = remaining.pop(pname, None)
        if val is None or val == 'optional' or val == 'required':
            if pdefault == 'required':
                raise ValueError(f'{pname} is required for command {cmd_name!r}.')
            continue
        tokens.append(_format_token(pname, val))

    raw_arguments = remaining.pop('arguments', None)
    if raw_arguments is not None and raw_arguments != 'optional':
        arg_str = str(raw_arguments).strip()
        if arg_str:
            tokens.append(arg_str)

    retrieval_tok = _format_retrieval_token(remaining.pop('retrieval', None))
    if retrieval_tok:
        tokens.append(retrieval_tok)

    if remaining:
        bad_key = next(iter(remaining))
        raise TypeError(f"{cmd_name}() got an unexpected keyword argument '{bad_key}'")

    return tokens


def _wrap_process_lines(cmd_name: str, tokens: Sequence[str], indent_str: str, line_width: int) -> List[str]:
    '''Render !PROCESS line with trailing-comma wrapping near line_width and strict <=256 guard.'''
    head = f'{indent_str}!{cmd_name.upper()}'
    if not tokens:
        return [head]

    cont_indent = indent_str + ' ' * (len(cmd_name) + 2)
    max_wrap = min(line_width, _LINE_MAX_CHARS - 1)
    lines: List[str] = []
    current = f'{head} {tokens[0]}'

    for tok in tokens[1:]:
        candidate = f'{current},{tok}'
        # Reserve 1 char for trailing ',' on continuation lines
        if len(candidate) <= max_wrap:
            current = candidate
        else:
            lines.append(f'{current},')
            current = f'{cont_indent}{tok}'

    lines.append(current)
    return lines


class _CommandProxy:
    '''Zero-COM dynamic proxy backed by dmstudio.command_registry.'''

    def __init__(self, builder: 'MacroBuilder') -> None:
        self._builder = builder

    def __getattr__(self, name: str):
        if name.startswith('_'):
            raise AttributeError(name)
        lower = name.lower()
        if lower in _STDIN_HELPER_COMMANDS and hasattr(self._builder, lower):
            return getattr(self._builder, lower)
        try:
            schema = command_registry.get_command_schema(lower)
        except ValueError as exc:
            raise AttributeError(
                f"Unknown Datamine command {name!r}; use .process() or .raw() for custom processes."
            ) from exc

        def _invoke(**kwargs: Any) -> 'MacroBuilder':
            tokens = _schema_to_tokens(schema, kwargs)
            return self._builder._emit_process(lower, tokens)

        _invoke.__name__ = lower
        _invoke.__doc__ = schema.get('doc', '')
        return _invoke


class MacroBuilder:
    '''
    Zero-COM builder for a single classic Datamine Studio RM !START ... !END macro block.
    '''

    def __init__(
        self,
        name: str,
        description: str = '',
        *,
        locdboff: bool = True,
        comment_style: str = '#',
        indent: int = 2,
        line_width: int = 110,
    ) -> None:
        self.name = _validate_macro_name(name)
        if not isinstance(description, str) or '\t' in description or '\n' in description or '\r' in description:
            raise ValueError('Macro description must be a single-line string without tabs.')
        self.description = description.strip()
        self.locdboff = bool(locdboff)

        style_norm = comment_style.strip().upper()
        if style_norm in ('#', 'HASH'):
            self.comment_style = '#'
        elif style_norm in ('!REM', 'REM'):
            self.comment_style = '!REM'
        else:
            raise ValueError(f"comment_style must be '#' or '!REM', got {comment_style!r}.")

        if indent < 1:
            raise ValueError('indent must be >= 1 space.')
        self.indent = indent

        if line_width < 40 or line_width > _LINE_MAX_CHARS:
            raise ValueError(f'line_width must be between 40 and {_LINE_MAX_CHARS}, got {line_width}.')
        self.line_width = line_width

        self._lines: List[str] = []
        self._active_depth: int = 0
        self._pending_close_depth: Optional[int] = None
        self.cmd = _CommandProxy(self)
        self.files = _CommandProxy(self)

    @property
    def lines(self) -> Tuple[str, ...]:
        '''Snapshot of current macro body lines (without !START/!LOCDBOFF/!END).'''
        if self._pending_close_depth is not None:
            return (*self._lines, f'{self._indent_prefix(self._pending_close_depth)}!ENDIF')
        return tuple(self._lines)

    def _indent_prefix(self, depth: Optional[int] = None) -> str:
        level = self._active_depth if depth is None else depth
        return ' ' * (self.indent * level)

    def _flush_pending_endif(self) -> None:
        if self._pending_close_depth is not None:
            depth = self._pending_close_depth
            self._pending_close_depth = None
            self._lines.append(f'{self._indent_prefix(depth)}!ENDIF')

    def _emit_line(self, line: str) -> None:
        self._flush_pending_endif()
        self._lines.append(f'{self._indent_prefix()}{line}' if line else '')

    def _emit_process(
        self,
        cmd_name: str,
        tokens: Sequence[str],
        stdin_lines: Optional[Sequence[str]] = None,
    ) -> 'MacroBuilder':
        self._flush_pending_endif()
        self._lines.extend(_wrap_process_lines(cmd_name, tokens, self._indent_prefix(), self.line_width))
        if stdin_lines is not None:
            for ln in stdin_lines:
                line_str = str(ln)
                if '\t' in line_str:
                    raise ValueError('Inline stdin lines cannot contain <Tab> characters.')
                self._lines.append(line_str)
        return self

    def process(
        self,
        name: str,
        *positional_args: Any,
        params: Optional[Mapping[str, Any]] = None,
        stdin_lines: Union[str, Sequence[str], None] = None,
        arguments: Optional[str] = None,
        retrieval: Optional[str] = None,
        **kwargs: Any,
    ) -> 'MacroBuilder':
        '''Escape hatch for invoking any Datamine process with optional inline stdin lines.'''
        clean_name = str(name).strip().lstrip('!')
        if not clean_name or any(ch.isspace() for ch in clean_name):
            raise ValueError(f'Invalid process name {name!r}.')

        merged: Dict[str, Any] = {}
        if params:
            merged.update(params)
        merged.update(kwargs)

        tokens: List[str] = []
        for k, v in merged.items():
            if v is None or v == 'optional':
                continue
            if k.endswith(('_i', '_o', '_f', '_p')):
                if isinstance(v, (list, tuple)):
                    prefix, suffix = _sequential_prefix_and_suffix(k)
                    vtype = '&' if suffix in ('i', 'o') else '*'
                    for idx, item in enumerate(v, start=1):
                        tokens.append(f'{vtype}{prefix.upper()}{idx}({item})')
                else:
                    tokens.append(_format_token(k, v))
            else:
                tokens.append(f'{k}={v}')

        for pos in positional_args:
            tokens.append(str(pos))
        if arguments is not None and arguments != 'optional' and str(arguments).strip():
            tokens.append(str(arguments).strip())
        retrieval_tok = _format_retrieval_token(retrieval)
        if retrieval_tok:
            tokens.append(retrieval_tok)

        normalized_stdin: Optional[List[str]] = None
        if stdin_lines is not None:
            if isinstance(stdin_lines, str):
                normalized_stdin = stdin_lines.splitlines()
            else:
                normalized_stdin = [str(ln) for ln in stdin_lines]

        return self._emit_process(clean_name, tokens, stdin_lines=normalized_stdin)

    def raw(self, lines: Union[str, Iterable[str]]) -> 'MacroBuilder':
        '''Escape hatch emitting raw .mac lines verbatim (still enforcing no-<Tab> and <=256-char rules).'''
        self._flush_pending_endif()
        raw_list = lines.splitlines() if isinstance(lines, str) else list(lines)
        prefix = self._indent_prefix()
        for ln in raw_list:
            text = str(ln)
            if '\t' in text:
                raise ValueError(f'Raw macro line cannot contain <Tab>: {text!r}')
            self._lines.append(f'{prefix}{text}' if text else '')
        return self

    def comment(self, text: str, *, style: Optional[str] = None) -> 'MacroBuilder':
        '''Emit one or more comment lines using "#" (default) or "!REM".'''
        self._flush_pending_endif()
        use_style = self.comment_style if style is None else style.strip().upper()
        if use_style in ('#', 'HASH'):
            prefix = '#'
            max_len = _LINE_MAX_CHARS
        elif use_style in ('!REM', 'REM'):
            prefix = '!REM'
            max_len = MAC_HARD_LIMITS['prompt_rem_max_chars']
        else:
            raise ValueError(f"comment style must be '#' or '!REM', got {style!r}.")

        indent_str = self._indent_prefix()
        for raw_line in str(text).splitlines() or ['']:
            if '\t' in raw_line:
                raise ValueError('Comments cannot contain <Tab> characters.')
            if not raw_line:
                self._lines.append(f'{indent_str}{prefix}')
            else:
                full = f'{indent_str}{prefix} {raw_line}'
                if len(full) <= max_len:
                    self._lines.append(full)
                else:
                    avail = max_len - len(indent_str) - len(prefix) - 1
                    remaining = raw_line
                    while remaining:
                        if len(remaining) <= avail:
                            self._lines.append(f'{indent_str}{prefix} {remaining}')
                            break
                        cut = remaining.rfind(' ', 0, avail + 1)
                        if cut <= 0:
                            cut = avail
                        self._lines.append(f'{indent_str}{prefix} {remaining[:cut].rstrip()}')
                        remaining = remaining[cut:].lstrip()
        return self

    def blank(self) -> 'MacroBuilder':
        '''Emit a blank line for visual readability.'''
        self._flush_pending_endif()
        self._lines.append('')
        return self

    def let(self, name: str, value: Any, *, quote: Optional[bool] = None) -> MacroVar:
        '''Emit !LET $NAME#=value and return a string-like MacroVar ($NAME#).'''
        var = MacroVar(name)
        formatted = _format_let_value(value, quote=quote)
        self._emit_line(f'!LET {var}={formatted}')
        return var

    def echo(self, message: str = '') -> 'MacroBuilder':
        '''Emit an !ECHO message line.'''
        text = str(message)
        if '\n' in text or '\r' in text or '\t' in text:
            raise ValueError('!ECHO message must be a single-line string without tabs.')
        self._emit_line(f'!ECHO {text}' if text else '!ECHO')
        return self

    @contextmanager
    def if_(self, condition: Union[str, Sequence[str]]) -> Iterator['MacroBuilder']:
        '''Context manager emitting balanced !IF <cond>, THEN ... !ENDIF.'''
        self._flush_pending_endif()
        cond_str = _format_condition(condition)
        self._lines.append(f'{self._indent_prefix()}!IF {cond_str}, THEN')
        entry_depth = self._active_depth
        self._active_depth += 1
        try:
            yield self
        finally:
            self._flush_pending_endif()
            self._active_depth = entry_depth
            self._pending_close_depth = entry_depth

    @contextmanager
    def elseif_(self, condition: Union[str, Sequence[str]]) -> Iterator['MacroBuilder']:
        '''Context manager emitting !ELSEIF <cond>, THEN immediately after an if_() or elseif_().'''
        if self._pending_close_depth != self._active_depth:
            raise ValueError('elseif_() must immediately follow an exited if_() or elseif_() block.')
        cond_str = _format_condition(condition)
        self._pending_close_depth = None
        self._lines.append(f'{self._indent_prefix()}!ELSEIF {cond_str}, THEN')
        entry_depth = self._active_depth
        self._active_depth += 1
        try:
            yield self
        finally:
            self._flush_pending_endif()
            self._active_depth = entry_depth
            self._pending_close_depth = entry_depth

    @contextmanager
    def else_(self) -> Iterator['MacroBuilder']:
        '''Context manager emitting !ELSE ... !ENDIF immediately after an if_() or elseif_().'''
        if self._pending_close_depth != self._active_depth:
            raise ValueError('else_() must immediately follow an exited if_() or elseif_() block.')
        self._pending_close_depth = None
        self._lines.append(f'{self._indent_prefix()}!ELSE')
        entry_depth = self._active_depth
        self._active_depth += 1
        try:
            yield self
        finally:
            self._flush_pending_endif()
            self._active_depth = entry_depth
            self._lines.append(f'{self._indent_prefix(entry_depth)}!ENDIF')

    def label(self, name: str, comment: str = '') -> 'MacroBuilder':
        '''Emit a classic .mac jump label (!LABEL: or !LABEL:REM comment).'''
        clean = _normalize_label(name)
        if comment:
            if '\n' in comment or '\r' in comment or '\t' in comment:
                raise ValueError('Label comment must be a single-line string without tabs.')
            self._emit_line(f'!{clean}:REM {comment}')
        else:
            self._emit_line(f'!{clean}:')
        return self

    def goto(self, label: str) -> 'MacroBuilder':
        '''Emit !GOTO <LABEL>.'''
        clean = _normalize_label(label)
        self._emit_line(f'!GOTO {clean}')
        return self

    def if_goto(self, condition: Union[str, Sequence[str]], label: str) -> 'MacroBuilder':
        '''Emit single-line !IF <condition>, GOTO <LABEL> (without !ENDIF).'''
        cond_str = _format_condition(condition)
        clean = _normalize_label(label)
        self._emit_line(f'!IF {cond_str}, GOTO {clean}')
        return self

    def gosub(self, label: str) -> 'MacroBuilder':
        '''Emit !GOSUB <LABEL>.'''
        clean = _normalize_label(label)
        self._emit_line(f'!GOSUB {clean}')
        return self

    def return_(self) -> 'MacroBuilder':
        '''Emit !RETURN.'''
        self._emit_line('!RETURN')
        return self

    def onerr_goto(self, label: str) -> 'MacroBuilder':
        '''Emit !ONERR GOTO <LABEL>.'''
        clean = _normalize_label(label)
        self._emit_line(f'!ONERR GOTO {clean}')
        return self

    def file_check(
        self,
        exists_var: str,
        filename: str,
        recs_var: Optional[str] = None,
    ) -> Union[MacroVar, Tuple[MacroVar, MacroVar]]:
        '''Emit !FILE $EXIST#=file[,$RECS#=RECS] and return MacroVar(s).'''
        v_exists = MacroVar(exists_var)
        fname = str(filename).strip()
        if not fname or '\t' in fname:
            raise ValueError(f'Invalid filename {filename!r} for !FILE.')
        if recs_var is not None:
            v_recs = MacroVar(recs_var)
            self._emit_line(f'!FILE {v_exists}={fname},{v_recs}=RECS')
            return v_exists, v_recs
        self._emit_line(f'!FILE {v_exists}={fname}')
        return v_exists

    def field_read(
        self,
        filename: str,
        record: Any,
        fields: Union[Mapping[str, str], Sequence[Tuple[str, str]]],
        *,
        exists_var: str = 'EXIST',
        recs_var: str = 'RECS',
    ) -> Dict[str, MacroVar]:
        '''Emit !FIELD $EXIST#=file,$RECS#=record,$VAR#=FIELD,... with safe line wrapping.'''
        self._flush_pending_endif()
        fname = str(filename).strip()
        if not fname or '\t' in fname:
            raise ValueError(f'Invalid filename {filename!r} for !FIELD.')
        v_exists = MacroVar(exists_var)
        v_recs = MacroVar(recs_var)

        pairs = list(fields.items()) if isinstance(fields, Mapping) else list(fields)
        if not pairs:
            raise ValueError('field_read() requires at least one output variable -> field mapping.')

        tokens = [f'{v_exists}={fname}', f'{v_recs}={record}']
        result_vars: Dict[str, MacroVar] = {}
        for var_key, field_name in pairs:
            mvar = MacroVar(var_key)
            fld = str(field_name).strip()
            if not fld or '\t' in fld:
                raise ValueError(f'Invalid field name {field_name!r} for !FIELD.')
            tokens.append(f'{mvar}={fld}')
            result_vars[str(var_key)] = mvar

        self._lines.extend(_wrap_process_lines('FIELD', tokens, self._indent_prefix(), self.line_width))
        return result_vars

    # ------------------------------------------------------------------
    # Macro-safe inline stdin process helpers
    # ------------------------------------------------------------------

    def extra(
        self,
        in_i: str,
        out_o: str,
        expression: Union[str, Sequence[str], None] = None,
        *,
        stdin_lines: Union[str, Sequence[str], None] = None,
        arguments: Union[str, Sequence[str], None] = None,
        approx_p: Optional[Any] = None,
        seed_p: Optional[Any] = None,
        fldfail_p: Optional[Any] = None,
        print_p: Optional[Any] = None,
        retrieval: Optional[str] = None,
    ) -> 'MacroBuilder':
        '''Emit !EXTRA with macro-safe inline expression lines terminated by GO.'''
        body_src = expression if expression is not None else (stdin_lines if stdin_lines is not None else arguments)
        if body_src is None:
            raise ValueError('extra() requires expression (or stdin_lines) for the inline EXTRA body.')
        body_lines = _normalize_stdin_lines(body_src)
        if not any(ln.strip() for ln in body_lines):
            raise ValueError('extra() expression body cannot be empty.')
        body_lines = _ensure_terminator(body_lines, 'GO')

        schema = command_registry.get_command_schema('extra')
        tokens = _schema_to_tokens(
            schema,
            {
                'in_i': in_i,
                'out_o': out_o,
                'approx_p': approx_p,
                'seed_p': seed_p,
                'fldfail_p': fldfail_p,
                'print_p': print_p,
                'retrieval': retrieval,
            },
        )
        return self._emit_process('extra', tokens, stdin_lines=body_lines)

    def inpfil(
        self,
        out_o: str,
        fields: Optional[Sequence[Union[str, Sequence[Any], Mapping[str, Any]]]] = None,
        rows: Optional[Sequence[Union[str, Sequence[Any]]]] = None,
        *,
        description: str = '',
        dd_terminator: str = ']',
        confirm: str = 'ok',
        sysfile: Optional[str] = None,
        print_p: Optional[Any] = None,
        stdin_lines: Union[str, Sequence[str], None] = None,
        retrieval: Optional[str] = None,
    ) -> 'MacroBuilder':
        '''Emit !INPFIL using macro-safe "]" DD terminator, "ok" confirm, and "!" end-of-data.'''
        schema = command_registry.get_command_schema('inpfil')
        tokens = _schema_to_tokens(
            schema,
            {
                'out_o': out_o,
                'print_p': print_p,
                'retrieval': retrieval,
            },
        )

        if stdin_lines is not None and fields is None:
            lines = _normalize_stdin_lines(stdin_lines)
            return self._emit_process('inpfil', tokens, stdin_lines=lines)

        if not fields:
            raise ValueError('inpfil() requires fields (or explicit stdin_lines).')
        term = str(dd_terminator).strip()
        if not term or term == '!':
            raise ValueError("inpfil() dd_terminator cannot be '!' inside a .mac file (use ']' or '[').")
        if '\t' in description or '\n' in description or '\r' in description:
            raise ValueError('inpfil() description must be a single line without tabs.')

        lines: List[str] = [description]
        for fld in fields:
            lines.append(_format_dd_field(fld))
        lines.append(term)
        lines.append(str(confirm).strip() or 'ok')
        lines.append(str(sysfile).strip() if sysfile else '')

        if rows:
            for row in rows:
                row_str = row if isinstance(row, str) else ','.join(str(cell) for cell in row)
                if '\t' in row_str or '\n' in row_str or '\r' in row_str:
                    raise ValueError(f'inpfil() data row cannot contain tabs or newlines: {row_str!r}')
                if row_str.lstrip().startswith('!'):
                    raise ValueError(f"inpfil() data row cannot start with '!': {row_str!r}")
                lines.append(row_str)

        if not sysfile or rows:
            lines.append('!')

        return self._emit_process('inpfil', tokens, stdin_lines=lines)

    def protom(
        self,
        out_o: str,
        *,
        rotmod_p: Optional[Any] = None,
        mined: Union[bool, str] = 'N',
        subcells: Union[bool, str] = 'N',
        origin: Sequence[Any] = (0, 0, 0),
        cell_size: Sequence[Any] = (10, 10, 10),
        cell_count: Sequence[Any] = (10, 10, 10),
        local_origin: Optional[Sequence[Any]] = None,
        rotations: Optional[Sequence[Sequence[Any]]] = None,
        answers: Union[str, Sequence[Any], None] = None,
        stdin_lines: Union[str, Sequence[Any], None] = None,
        retrieval: Optional[str] = None,
    ) -> 'MacroBuilder':
        '''Emit !PROTOM with sequential prompt answers for prototype block model creation.'''
        is_rotated = bool(
            (rotmod_p is not None and float(rotmod_p) == 1.0)
            or local_origin is not None
            or rotations is not None
        )
        effective_rotmod = 1 if (rotmod_p is None and is_rotated) else rotmod_p

        schema = command_registry.get_command_schema('protom')
        tokens = _schema_to_tokens(
            schema,
            {
                'out_o': out_o,
                'rotmod_p': effective_rotmod,
                'retrieval': retrieval,
            },
        )

        raw_answers = answers if answers is not None else stdin_lines
        if raw_answers is not None:
            lines = _normalize_stdin_lines(raw_answers)
        else:
            if len(origin) != 3 or len(cell_size) != 3 or len(cell_count) != 3:
                raise ValueError('protom() origin, cell_size, and cell_count must each have 3 values (X, Y, Z).')
            lines = [
                _yn_flag(mined),
                _yn_flag(subcells),
                str(origin[0]),
                str(origin[1]),
                str(origin[2]),
            ]
            if is_rotated:
                loc = origin if local_origin is None else local_origin
                if len(loc) != 3:
                    raise ValueError('protom() local_origin must have 3 values (X, Y, Z).')
                lines.extend([str(loc[0]), str(loc[1]), str(loc[2])])
                rot_pairs = list(rotations or [])
                if len(rot_pairs) > 3:
                    raise ValueError('protom() accepts at most 3 rotation (angle, axis) pairs.')
                while len(rot_pairs) < 3:
                    rot_pairs.append((0, 0))
                for angle, axis in rot_pairs:
                    lines.append(str(angle))
                    lines.append(str(axis))
            lines.extend([
                str(cell_size[0]),
                str(cell_size[1]),
                str(cell_size[2]),
                str(cell_count[0]),
                str(cell_count[1]),
                str(cell_count[2]),
            ])

        return self._emit_process('protom', tokens, stdin_lines=lines)

    def output(
        self,
        in_i: str,
        out_file: Optional[str] = None,
        *,
        csv_path: Optional[str] = None,
        stdin_lines: Union[str, Sequence[str], None] = None,
        fieldlst_i: Optional[str] = None,
        fields_f: Optional[Sequence[str]] = None,
        fieldnam_f: Optional[str] = None,
        csv_p: Optional[Any] = None,
        nodd_p: Optional[Any] = None,
        dplace_p: Optional[Any] = None,
        implicit_p: Optional[Any] = None,
        retrieval: Optional[str] = None,
        **kwargs: Any,
    ) -> 'MacroBuilder':
        '''Emit !OUTPUT followed by the trailing output/CSV filename prompt line.'''
        target_path = out_file if out_file is not None else csv_path
        if stdin_lines is not None:
            path_lines = _normalize_stdin_lines(stdin_lines)
        elif target_path is not None and str(target_path).strip():
            path_str = str(target_path).strip()
            if '\t' in path_str or '\n' in path_str or '\r' in path_str:
                raise ValueError('output() path cannot contain tabs or newlines.')
            path_lines = [path_str]
        else:
            raise ValueError("output() requires 'out_file' (or 'csv_path') for the trailing output path line.")

        effective_csv = csv_p
        if effective_csv is None and path_lines and path_lines[0].lower().endswith('.csv'):
            effective_csv = 1.0

        schema = command_registry.get_command_schema('output')
        cmd_kwargs: Dict[str, Any] = {
            'in_i': in_i,
            'fieldlst_i': fieldlst_i,
            'fields_f': fields_f if fields_f is not None else ['optional'],
            'fieldnam_f': fieldnam_f,
            'csv_p': effective_csv,
            'nodd_p': nodd_p,
            'dplace_p': dplace_p,
            'implicit_p': implicit_p,
            'retrieval': retrieval,
        }
        cmd_kwargs.update(kwargs)
        tokens = _schema_to_tokens(schema, cmd_kwargs)
        return self._emit_process('output', tokens, stdin_lines=path_lines)

    def picrec(
        self,
        in_i: str,
        out_o: str,
        expressions: Union[str, Sequence[str], None] = None,
        *,
        criteria: Union[str, Sequence[str], None] = None,
        stdin_lines: Union[str, Sequence[str], None] = None,
        fieldlst_i: Optional[str] = None,
        fields_f: Optional[Sequence[str]] = None,
        fieldnam_f: Optional[str] = None,
        append_p: Optional[Any] = None,
        retrieval: Optional[str] = None,
        **kwargs: Any,
    ) -> 'MacroBuilder':
        '''Emit !PICREC with inline retrieval criteria lines terminated by END.'''
        body_src = expressions if expressions is not None else (criteria if criteria is not None else stdin_lines)
        if body_src is None:
            raise ValueError('picrec() requires expressions (or criteria / stdin_lines).')
        body_lines = _normalize_stdin_lines(body_src)
        if not any(ln.strip() for ln in body_lines):
            raise ValueError('picrec() expressions cannot be empty.')
        body_lines = _ensure_terminator(body_lines, 'END')

        schema = command_registry.get_command_schema('picrec')
        cmd_kwargs: Dict[str, Any] = {
            'in_i': in_i,
            'fieldlst_i': fieldlst_i,
            'out_o': out_o,
            'fields_f': fields_f if fields_f is not None else ['optional'],
            'fieldnam_f': fieldnam_f,
            'append_p': append_p,
            'retrieval': retrieval,
        }
        cmd_kwargs.update(kwargs)
        tokens = _schema_to_tokens(schema, cmd_kwargs)
        return self._emit_process('picrec', tokens, stdin_lines=body_lines)

    def opsys(
        self,
        commands: Union[str, Sequence[str], None] = None,
        *,
        stdin_lines: Union[str, Sequence[str], None] = None,
    ) -> 'MacroBuilder':
        '''Emit !OPSYS shell commands terminated by EXIT.'''
        src = commands if commands is not None else stdin_lines
        if src is None:
            raise ValueError('opsys() requires at least one shell command.')
        cmd_lines = _normalize_stdin_lines(src)
        if not any(ln.strip() for ln in cmd_lines):
            raise ValueError('opsys() commands cannot be empty.')
        cmd_lines = _ensure_terminator(cmd_lines, 'EXIT')
        return self._emit_process('opsys', [], stdin_lines=cmd_lines)

    def render(self) -> str:
        '''Render the complete !START ... !END macro block as a string.'''
        if self._active_depth > 0:
            raise ValueError('Unclosed conditional block (!IF/!ELSEIF/!ELSE) detected during render().')
        self._flush_pending_endif()
        name = _validate_macro_name(self.name)
        header = f'!START {name}, {self.description}' if self.description else f'!START {name}'
        out_lines: List[str] = [header]
        if self.locdboff:
            out_lines.append('!LOCDBOFF')
        out_lines.extend(self._lines)
        out_lines.append('!END')
        _validate_rendered_lines(out_lines)
        return '\n'.join(out_lines) + '\n'

    def build(self) -> str:
        '''Alias for render().'''
        return self.render()

    def lint(self) -> LintReport:
        '''Render and lint this macro block offline, returning a LintReport.'''
        return lint_macro(self.render())

    def save(
        self,
        path: Union[str, os.PathLike],
        *,
        encoding: str = 'utf-8',
        validate: bool = True,
    ) -> str:
        '''Write rendered .mac output to disk (lint-gated by default) and return the absolute path.'''
        return _save_macro_text(self.render(), path, encoding=encoding, validate=validate)

    def __str__(self) -> str:
        return self.render()

    def __repr__(self) -> str:
        return f'MacroBuilder(name={self.name!r}, lines={len(self._lines)})'


class MacroLibrary:
    '''Container emitting multiple named !START ... !END blocks into one .mac file.'''

    def __init__(self, header_comment: str = '') -> None:
        if not isinstance(header_comment, str) or '\t' in header_comment:
            raise ValueError('header_comment must be a string without <Tab> characters.')
        self.header_comment = header_comment
        self._macros: List[MacroBuilder] = []

    @property
    def macros(self) -> Tuple[MacroBuilder, ...]:
        return tuple(self._macros)

    def add(self, macro: MacroBuilder) -> 'MacroLibrary':
        '''Add an existing MacroBuilder block, enforcing unique case-sensitive macro names.'''
        if not isinstance(macro, MacroBuilder):
            raise TypeError(f'Expected MacroBuilder, got {type(macro).__name__}.')
        name = _validate_macro_name(macro.name)
        if any(m.name == name for m in self._macros):
            raise ValueError(f'Duplicate macro name {name!r} in MacroLibrary (names are case-sensitive).')
        self._macros.append(macro)
        return self

    def macro(
        self,
        name: str,
        description: str = '',
        *,
        locdboff: bool = True,
        comment_style: str = '#',
        indent: int = 2,
        line_width: int = 110,
    ) -> MacroBuilder:
        '''Create, register, and return a new MacroBuilder belonging to this library.'''
        mb = MacroBuilder(
            name,
            description,
            locdboff=locdboff,
            comment_style=comment_style,
            indent=indent,
            line_width=line_width,
        )
        self.add(mb)
        return mb

    def __len__(self) -> int:
        return len(self._macros)

    def __iter__(self) -> Iterator[MacroBuilder]:
        return iter(self._macros)

    def __getitem__(self, key: Union[int, slice, str]) -> Union[MacroBuilder, List[MacroBuilder]]:
        if isinstance(key, str):
            for m in self._macros:
                if m.name == key:
                    return m
            raise KeyError(key)
        return self._macros[key]

    def render(self) -> str:
        '''Render all registered !START ... !END macro blocks into a single .mac string.'''
        seen = set()
        for m in self._macros:
            name = _validate_macro_name(m.name)
            if name in seen:
                raise ValueError(f'Duplicate macro name {name!r} in MacroLibrary.')
            seen.add(name)

        parts: List[str] = []
        if self.header_comment:
            header_lines = [f'# {ln}' if ln else '#' for ln in self.header_comment.splitlines()]
            _validate_rendered_lines(header_lines)
            parts.append('\n'.join(header_lines))

        blocks = [m.render().rstrip('\n') for m in self._macros]
        if parts and blocks:
            return parts[0] + '\n' + '\n\n'.join(blocks) + '\n'
        if blocks:
            return '\n\n'.join(blocks) + '\n'
        return (parts[0] + '\n') if parts else ''

    def build(self) -> str:
        '''Alias for render().'''
        return self.render()

    def lint(self) -> LintReport:
        '''Render and lint this multi-macro library offline, returning a LintReport.'''
        return lint_macro(self.render())

    def save(
        self,
        path: Union[str, os.PathLike],
        *,
        encoding: str = 'utf-8',
        validate: bool = True,
    ) -> str:
        '''Write rendered multi-macro .mac library to disk (lint-gated by default) and return absolute path.'''
        return _save_macro_text(self.render(), path, encoding=encoding, validate=validate)

    def __str__(self) -> str:
        return self.render()

    def __repr__(self) -> str:
        return f'MacroLibrary(macros={[m.name for m in self._macros]!r})'
