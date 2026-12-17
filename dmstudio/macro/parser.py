'''
dmstudio.macro.parser
---------------------

Offline parser for classic Datamine (.mac) macro libraries into the
line-anchored MacroDocument intermediate representation.

Zero COM, NotebookBuilder, or codegen dependencies.
'''

import os
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from dmstudio.macro.model import (
    BlankLine,
    Comment,
    ElseIfBranch,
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
    ParseDiagnostic,
    PicrecBlock,
    ProcessCall,
    ProtomBlock,
    RawStatement,
)

_START_RE = re.compile(r'^!START\b(.*)$', re.IGNORECASE)
_END_RE = re.compile(r'^!END\b(.*)$', re.IGNORECASE)
_REM_RE = re.compile(r'^!REM\b(.*)$', re.IGNORECASE)
_HASH_REM_RE = re.compile(r'^#\|!REM\b(.*)$', re.IGNORECASE)

_IF_RE = re.compile(r'^!IF\b(.*)$', re.IGNORECASE)
_ELSEIF_RE = re.compile(r'^!ELSEIF\b(.*)$', re.IGNORECASE)
_ELSE_RE = re.compile(r'^!ELSE\b(.*)$', re.IGNORECASE)
_ENDIF_RE = re.compile(r'^!ENDIF\b(.*)$', re.IGNORECASE)
_THEN_TAIL_RE = re.compile(r'^(.*?)(?:,\s*|\s+)THEN\s*$', re.IGNORECASE)

_LABEL_COLON_RE = re.compile(r'^!([A-Za-z0-9_$-]+):(?:\s*(?:REM\b|#)\s*(.*))?$', re.IGNORECASE)
_LEADING_COLON_LABEL_RE = re.compile(r'^:([A-Za-z0-9_$-]+)\s*(?:#\s*(.*))?$')
_GOTO_RE = re.compile(r'^!GOTO\s+([A-Za-z0-9_$-]+)\b(.*)$', re.IGNORECASE)
_LET_RE = re.compile(r'^!LET\s+([^=\s]+)\s*=\s*(.*)$', re.IGNORECASE)
_FILE_RE = re.compile(r'^!FILE\b(.*)$', re.IGNORECASE)
_FIELD_RE = re.compile(r'^!FIELD\b(.*)$', re.IGNORECASE)
_IF_GOTO_TARGET_RE = re.compile(r'\b(?:GOTO|GOSUB)\s+([A-Za-z0-9_$-]+)\b', re.IGNORECASE)
_ONERR_TARGET_RE = re.compile(r'^!ONERR\s+GOTO\s*([A-Za-z0-9_$-]+)\b', re.IGNORECASE)

# Directives that are NOT Datamine processes
_NON_PROCESS_DIRECTIVES = {
    '!START', '!END', '!REM', '!XRUN', '!RUN', '!NOXRUN', '!MACST', '!MACEND',
    '!LOADCF', '!MENU', '!NOMENU', '!INCLUDE', '!IF', '!ELSEIF', '!ELSE', '!ENDIF',
    '!GOTO', '!GOSUB', '!RETURN', '!BACKTO', '!LET', '!VARINIT', '!VARLOAD',
    '!VARSAVE', '!STKPAR', '!STKSAV', '!FILE', '!FIELD', '!SYSFILE', '!HOLD',
    '!NOHOLD', '!ONERR', '!MDEBUG', '!PAUSE', '!LOCDBON', '!LOCDBOFF', '!ECHO',
    '!SCROFF', '!SCRON', '!KBON', '!KBOFF', '!PROMPT', '!SCREEN', '!SCREND',
    '!SCRFMT',
    # Myth directives (kept out of ProcessCall so linter can diagnose them)
    '!LOCVAR', '!LOOP', '!ENDLOOP', '!RUNMAC', '!ENDM', '!ECHOON', '!ECHOOFF',
    '!WAIT', '!STOP',
}

_NO_CONTINUATION_DIRECTIVES = {
    '!START', '!END', '!REM', '!LET', '!ELSE', '!ENDIF', '!GOTO', '!GOSUB',
    '!RETURN', '!BACKTO', '!HOLD', '!NOHOLD', '!LOCDBON', '!LOCDBOFF',
    '!SCROFF', '!SCRON', '!KBON', '!KBOFF', '!MDEBUG', '!VARINIT', '!MACEND',
}


def _split_start_header(rest: str) -> Tuple[str, str]:
    stripped = rest.strip()
    if not stripped:
        return '', ''
    parts = stripped.split(None, 1)
    raw_name = parts[0]
    tail = parts[1].strip() if len(parts) > 1 else ''
    if ',' in raw_name:
        name, extra_desc = raw_name.split(',', 1)
        desc = (extra_desc + (' ' + tail if tail else '')).lstrip(' ,').strip()
        return name.strip(), desc
    return raw_name, tail.lstrip(' ,').strip()


def _strip_inline_comment(text: str) -> Tuple[str, Optional[str]]:
    '''Split trailing unquoted `# comment` outside parentheses/braces.'''
    in_single = False
    in_double = False
    paren_depth = 0
    brace_depth = 0
    for idx, ch in enumerate(text):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif not in_single and not in_double:
            if ch == '(':
                paren_depth += 1
            elif ch == ')' and paren_depth > 0:
                paren_depth -= 1
            elif ch == '{':
                brace_depth += 1
            elif ch == '}' and brace_depth > 0:
                brace_depth -= 1
            elif ch == '#' and paren_depth == 0 and brace_depth == 0:
                # Only treat '#' as inline comment when preceded by whitespace or comma
                if idx == 0 or text[idx - 1].isspace() or text[idx - 1] == ',':
                    return text[:idx].rstrip(), text[idx + 1:].strip()
    return text, None


def _parse_comment_or_blank(line: str, line_no: int) -> Optional[MacroNode]:
    stripped = line.strip()
    if not stripped:
        return BlankLine(line_start=line_no, line_end=line_no, raw_lines=[line])

    m_hash_rem = _HASH_REM_RE.match(stripped)
    if m_hash_rem:
        return Comment(
            line_start=line_no,
            line_end=line_no,
            raw_lines=[line],
            style='hash_rem',
            text=m_hash_rem.group(1).strip(),
        )

    if stripped.startswith('#'):
        return Comment(
            line_start=line_no,
            line_end=line_no,
            raw_lines=[line],
            style='hash',
            text=stripped[1:].strip(),
        )

    m_rem = _REM_RE.match(stripped)
    if m_rem:
        return Comment(
            line_start=line_no,
            line_end=line_no,
            raw_lines=[line],
            style='rem',
            text=m_rem.group(1).strip(),
        )

    return None


def _split_top_level_commas(text: str) -> List[str]:
    '''Split string on commas outside quotes, parentheses, and braces.'''
    parts: List[str] = []
    cur: List[str] = []
    in_single = False
    in_double = False
    paren_depth = 0
    brace_depth = 0
    for ch in text:
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif not in_single and not in_double:
            if ch == '(':
                paren_depth += 1
            elif ch == ')' and paren_depth > 0:
                paren_depth -= 1
            elif ch == '{':
                brace_depth += 1
            elif ch == '}' and brace_depth > 0:
                brace_depth -= 1
            elif ch == ',' and paren_depth == 0 and brace_depth == 0:
                parts.append(''.join(cur).strip())
                cur = []
                continue
        cur.append(ch)
    tail = ''.join(cur).strip()
    if tail:
        parts.append(tail)
    return parts


def _split_process_tokens(arg_text: str) -> List[str]:
    '''Split process argument string on top-level commas and whitespace.'''
    tokens: List[str] = []
    cur: List[str] = []
    in_single = False
    in_double = False
    paren_depth = 0
    brace_depth = 0

    for ch in arg_text:
        if ch == "'" and not in_double:
            in_single = not in_single
            cur.append(ch)
        elif ch == '"' and not in_single:
            in_double = not in_double
            cur.append(ch)
        elif not in_single and not in_double:
            if ch == '(':
                paren_depth += 1
                cur.append(ch)
            elif ch == ')' and paren_depth > 0:
                paren_depth -= 1
                cur.append(ch)
            elif ch == '{':
                brace_depth += 1
                cur.append(ch)
            elif ch == '}' and brace_depth > 0:
                brace_depth -= 1
                cur.append(ch)
            elif (ch == ',' or ch.isspace()) and paren_depth == 0 and brace_depth == 0:
                if cur:
                    tokens.append(''.join(cur).strip())
                    cur = []
            else:
                cur.append(ch)
        else:
            cur.append(ch)

    if cur:
        tokens.append(''.join(cur).strip())
    return [t for t in tokens if t]


def _parse_process_arguments(arg_text: str) -> Tuple[
    Dict[str, str],
    Dict[str, str],
    Dict[str, str],
    List[str],
    Optional[str],
    List[Dict[str, Any]],
]:
    files: Dict[str, str] = {}
    fields: Dict[str, str] = {}
    params: Dict[str, str] = {}
    positional: List[str] = []
    retrieval: Optional[str] = None
    arguments: List[Dict[str, Any]] = []

    tokens = _split_process_tokens(arg_text)
    for tok in tokens:
        if tok.startswith('{') and tok.endswith('}'):
            retrieval = tok[1:-1].strip()
            arguments.append({
                'prefix': '',
                'name': '',
                'value': retrieval,
                'syntax': 'retrieval',
            })
            continue

        prefix = tok[0] if tok and tok[0] in ('&', '*', '@') else ''
        if prefix:
            body = tok[1:]
            m_paren = re.match(r'^([A-Za-z0-9_$-]+)\((.*)\)$', body)
            if m_paren:
                name = m_paren.group(1).upper()
                val = m_paren.group(2).strip()
                syntax = 'paren'
            elif '=' in body:
                raw_name, raw_val = body.split('=', 1)
                name = raw_name.strip().upper()
                val = raw_val.strip()
                syntax = 'equals'
            else:
                name = body.strip().upper()
                val = ''
                syntax = 'flag'

            if prefix == '&':
                files[name] = val
            elif prefix == '*':
                fields[name] = val
            elif prefix == '@':
                params[name] = val

            arguments.append({
                'prefix': prefix,
                'name': name,
                'value': val,
                'syntax': syntax,
            })
        else:
            positional.append(tok)
            arguments.append({
                'prefix': '',
                'name': '',
                'value': tok,
                'syntax': 'positional',
            })

    return files, fields, params, positional, retrieval, arguments


def _parse_assignments(text: str) -> List[Tuple[str, str]]:
    pairs: List[Tuple[str, str]] = []
    for part in _split_top_level_commas(text):
        if '=' in part:
            lhs, rhs = part.split('=', 1)
            pairs.append((lhs.strip(), rhs.strip()))
    return pairs


def _collect_jump_targets(lines: List[str], start_idx: int) -> Set[str]:
    '''Scan ahead within the current macro block for !GOTO / !GOSUB / !IF ... GOTO targets.'''
    targets: Set[str] = set()
    for j in range(start_idx, len(lines)):
        s = lines[j].strip()
        if _START_RE.match(s) or _END_RE.match(s):
            break
        m_goto = _GOTO_RE.match(s)
        if m_goto:
            targets.add(m_goto.group(1))
            continue
        m_onerr = _ONERR_TARGET_RE.match(s)
        if m_onerr:
            targets.add(m_onerr.group(1))
            continue
        if s.upper().startswith('!IF') or s.upper().startswith('!GOSUB'):
            for m in _IF_GOTO_TARGET_RE.finditer(s):
                targets.add(m.group(1))
    return targets


class MacroParser:
    '''Parser turning classic .mac text or files into a line-anchored MacroDocument.'''

    def _gather_continuations(self, lines: List[str], start_idx: int) -> Tuple[int, List[str], str]:
        '''Collect trailing-comma continuation lines starting at start_idx.'''
        raw_lines = [lines[start_idx]]
        code_part, _ = _strip_inline_comment(lines[start_idx].strip())
        first_tok = code_part.split(None, 1)[0].split(',', 1)[0].upper() if code_part else ''
        if first_tok in _NO_CONTINUATION_DIRECTIVES:
            return start_idx + 1, raw_lines, lines[start_idx].strip()

        parts = [code_part]
        idx = start_idx + 1
        while parts[-1].rstrip().endswith(',') and idx < len(lines):
            nxt = lines[idx]
            nxt_stripped = nxt.strip()
            if _START_RE.match(nxt_stripped) or _END_RE.match(nxt_stripped):
                break
            if nxt_stripped.upper().startswith(('!ENDIF', '!ELSEIF', '!ELSE')):
                break
            raw_lines.append(nxt)
            nxt_code, _ = _strip_inline_comment(nxt_stripped)
            parts.append(nxt_code)
            idx += 1

        joined = ' '.join(p.strip() for p in parts if p.strip())
        return idx, raw_lines, joined

    def _parse_if_block(
        self,
        lines: List[str],
        start_idx: int,
        raw_lines: List[str],
        cond_text: str,
        jump_targets: Set[str],
        doc: MacroDocument,
    ) -> Tuple[int, IfBlock]:
        line_no = start_idx + 1
        conditions = _split_top_level_commas(cond_text)
        block_raw_lines = list(raw_lines)

        idx = start_idx + len(raw_lines)
        then_body, idx, stop_tok = self._parse_body_until(
            lines, idx, jump_targets, doc, stop_on_if_clauses=True
        )
        for stmt in then_body:
            block_raw_lines.extend(stmt.raw_lines)

        elseif_branches: List[ElseIfBranch] = []
        else_body: List[MacroNode] = []
        else_line: Optional[int] = None
        endif_line: Optional[int] = None
        closed = False
        diags: List[ParseDiagnostic] = []

        while stop_tok == 'ELSEIF':
            ei_next_idx, ei_raw, ei_joined = self._gather_continuations(lines, idx)
            ei_line_no = idx + 1
            ei_code, _ = _strip_inline_comment(ei_joined)
            ei_rest = _ELSEIF_RE.match(ei_code).group(1).strip()
            m_then = _THEN_TAIL_RE.match(ei_rest)
            ei_cond = m_then.group(1).strip() if m_then else ei_rest
            ei_conds = _split_top_level_commas(ei_cond)
            ei_branch_raw = list(ei_raw)
            block_raw_lines.extend(ei_raw)

            ei_body, idx, stop_tok = self._parse_body_until(
                lines, ei_next_idx, jump_targets, doc, stop_on_if_clauses=True
            )
            for stmt in ei_body:
                ei_branch_raw.extend(stmt.raw_lines)
                block_raw_lines.extend(stmt.raw_lines)
            ei_end = ei_body[-1].line_end if ei_body else (ei_line_no + len(ei_raw) - 1)
            elseif_branches.append(
                ElseIfBranch(
                    condition=ei_cond,
                    conditions=ei_conds,
                    body=ei_body,
                    line_start=ei_line_no,
                    line_end=ei_end,
                    raw_lines=ei_branch_raw,
                )
            )

        if stop_tok == 'ELSE':
            else_line = idx + 1
            block_raw_lines.append(lines[idx])
            else_body, idx, stop_tok = self._parse_body_until(
                lines, idx + 1, jump_targets, doc, stop_on_if_clauses=True
            )
            for stmt in else_body:
                block_raw_lines.extend(stmt.raw_lines)

        if stop_tok == 'ENDIF':
            endif_line = idx + 1
            block_raw_lines.append(lines[idx])
            idx += 1
            closed = True
        else:
            diag = ParseDiagnostic(
                code='UNCLOSED_IF_BLOCK',
                severity='error',
                line=line_no,
                message='!IF ... THEN block is missing matching !ENDIF.',
                hint='Add !ENDIF to close the conditional block.',
            )
            diags.append(diag)
            doc.diagnostics.append(diag)

        line_end = line_no + len(block_raw_lines) - 1
        return idx, IfBlock(
            line_start=line_no,
            line_end=line_end,
            raw_lines=block_raw_lines,
            diagnostics=diags,
            condition=cond_text,
            conditions=conditions,
            then_body=then_body,
            elseif_branches=elseif_branches,
            else_body=else_body,
            else_line=else_line,
            endif_line=endif_line,
            closed=closed,
        )

    def _parse_body_until(
        self,
        lines: List[str],
        idx: int,
        jump_targets: Set[str],
        doc: MacroDocument,
        stop_on_if_clauses: bool = False,
    ) -> Tuple[List[MacroNode], int, Optional[str]]:
        nodes: List[MacroNode] = []
        n = len(lines)
        while idx < n:
            line = lines[idx]
            line_no = idx + 1
            stripped = line.strip()

            trivia = _parse_comment_or_blank(line, line_no)
            if trivia is not None:
                nodes.append(trivia)
                idx += 1
                continue

            if _START_RE.match(stripped):
                return nodes, idx, 'START'
            if _END_RE.match(stripped):
                return nodes, idx, 'END'

            if stop_on_if_clauses:
                if _ELSEIF_RE.match(stripped):
                    return nodes, idx, 'ELSEIF'
                if _ELSE_RE.match(stripped):
                    return nodes, idx, 'ELSE'
                if _ENDIF_RE.match(stripped):
                    return nodes, idx, 'ENDIF'

            idx, stmt = self._parse_statement_in_block(lines, idx, jump_targets, doc)
            nodes.append(stmt)

        return nodes, idx, 'EOF'

    def _parse_statement_in_block(
        self,
        lines: List[str],
        idx: int,
        jump_targets: Set[str],
        doc: MacroDocument,
    ) -> Tuple[int, MacroNode]:
        line = lines[idx]
        line_no = idx + 1
        stripped = line.strip()

        # Colon-less leading-colon label (:LABEL)
        m_leading_colon = _LEADING_COLON_LABEL_RE.match(stripped)
        if m_leading_colon:
            return idx + 1, LabelDirective(
                line_start=line_no,
                line_end=line_no,
                raw_lines=[line],
                label=m_leading_colon.group(1),
                has_colon=True,
                comment=m_leading_colon.group(2).strip() if m_leading_colon.group(2) else None,
            )

        # Label with colon (!LABEL: or !LABEL:REM ...)
        m_lbl = _LABEL_COLON_RE.match(stripped)
        if m_lbl:
            return idx + 1, LabelDirective(
                line_start=line_no,
                line_end=line_no,
                raw_lines=[line],
                label=m_lbl.group(1),
                has_colon=True,
                comment=m_lbl.group(2).strip() if m_lbl.group(2) else None,
            )

        if not stripped.startswith('!'):
            diag = ParseDiagnostic(
                code='UNEXPECTED_NON_DIRECTIVE',
                severity='warning',
                line=line_no,
                message=f'Unexpected non-directive line inside macro block: {stripped!r}',
                hint='Prefix Datamine processes/directives with ! or comments with #.',
            )
            doc.diagnostics.append(diag)
            return idx + 1, RawStatement(
                line_start=line_no,
                line_end=line_no,
                raw_lines=[line],
                diagnostics=[diag],
                text=line,
                directive=None,
                kind='unrecognized',
            )

        # !LET
        m_let = _LET_RE.match(stripped)
        if m_let:
            rhs_raw = m_let.group(2)
            rhs_clean, comment = _strip_inline_comment(rhs_raw)
            return idx + 1, LetDirective(
                line_start=line_no,
                line_end=line_no,
                raw_lines=[line],
                variable=m_let.group(1).strip(),
                expression=rhs_clean.strip(),
                inline_comment=comment,
            )

        # !GOTO
        m_goto = _GOTO_RE.match(stripped)
        if m_goto:
            return idx + 1, GotoDirective(
                line_start=line_no,
                line_end=line_no,
                raw_lines=[line],
                target=m_goto.group(1).strip(),
            )

        # Gather possible trailing-comma continuations
        next_idx, raw_lines, joined = self._gather_continuations(lines, idx)
        line_end = next_idx  # 1-based end line is next_idx

        # Stray !ELSEIF / !ELSE / !ENDIF outside an IfBlock
        if _ELSEIF_RE.match(stripped) or _ELSE_RE.match(stripped) or _ENDIF_RE.match(stripped):
            token = stripped.split(None, 1)[0].split(',', 1)[0].upper()
            diag = ParseDiagnostic(
                code='UNEXPECTED_IF_BRANCH',
                severity='error',
                line=line_no,
                message=f"Unexpected '{token}' without matching !IF ... THEN block.",
                hint='Remove the stray branch directive or pair it with !IF ... THEN.',
            )
            doc.diagnostics.append(diag)
            return idx + 1, RawStatement(
                line_start=line_no,
                line_end=line_no,
                raw_lines=[line],
                diagnostics=[diag],
                text=stripped,
                directive=token,
                kind='malformed',
            )

        # !IF (single-line or block)
        m_if = _IF_RE.match(joined)
        if m_if:
            code_if, _ = _strip_inline_comment(m_if.group(1).strip())
            m_then = _THEN_TAIL_RE.match(code_if)
            if m_then:
                return self._parse_if_block(
                    lines, idx, raw_lines, m_then.group(1).strip(), jump_targets, doc
                )

            clauses = _split_top_level_commas(code_if)
            if len(clauses) >= 2:
                action_raw = clauses[-1].strip()
                conds = [c.strip() for c in clauses[:-1] if c.strip()]
                m_act = re.match(r'^(GOTO|GOSUB|LET)\b\s*(.*)$', action_raw, re.IGNORECASE)
                if m_act:
                    act_type = m_act.group(1).upper()
                    act_target = m_act.group(2).strip()
                    return next_idx, IfSingleLine(
                        line_start=line_no,
                        line_end=line_end,
                        raw_lines=raw_lines,
                        condition=', '.join(conds),
                        conditions=conds,
                        action_type=act_type,
                        action_target=act_target,
                        action_raw=action_raw,
                    )

            diag = ParseDiagnostic(
                code='MALFORMED_IF_DIRECTIVE',
                severity='error',
                line=line_no,
                message=f'Malformed !IF directive: {joined}',
                hint='Use !IF <cond>, THEN ... !ENDIF or !IF <cond>, GOTO <label>.',
            )
            doc.diagnostics.append(diag)
            return next_idx, RawStatement(
                line_start=line_no,
                line_end=line_end,
                raw_lines=raw_lines,
                diagnostics=[diag],
                text=joined,
                directive='!IF',
                kind='malformed',
            )

        # !FILE
        m_file = _FILE_RE.match(joined)
        if m_file:
            pairs = _parse_assignments(m_file.group(1))
            exists_var = pairs[0][0] if pairs else ''
            filename = pairs[0][1] if pairs else ''
            records_var = pairs[1][0] if len(pairs) > 1 else None
            diags: List[ParseDiagnostic] = []
            if not pairs:
                diag = ParseDiagnostic(
                    code='MALFORMED_FILE_DIRECTIVE',
                    severity='error',
                    line=line_no,
                    message='!FILE directive has no variable=filename assignment.',
                    hint='Use !FILE $EXIST#=<dbfile>[,$NUMRECS#=RECS].',
                )
                diags.append(diag)
                doc.diagnostics.append(diag)
                return next_idx, RawStatement(
                    line_start=line_no,
                    line_end=line_end,
                    raw_lines=raw_lines,
                    diagnostics=diags,
                    text=joined,
                    directive='!FILE',
                    kind='malformed',
                )
            return next_idx, FileDirective(
                line_start=line_no,
                line_end=line_end,
                raw_lines=raw_lines,
                exists_var=exists_var,
                filename=filename,
                records_var=records_var,
                assignments=pairs,
            )

        # !FIELD
        m_field = _FIELD_RE.match(joined)
        if m_field:
            pairs = _parse_assignments(m_field.group(1))
            if not pairs:
                diag = ParseDiagnostic(
                    code='MALFORMED_FIELD_DIRECTIVE',
                    severity='error',
                    line=line_no,
                    message='!FIELD directive has no variable assignments.',
                    hint='Use !FIELD $v1#=<dbfile>,$v2#=<rec>,$v3#=<field>[,...].',
                )
                doc.diagnostics.append(diag)
                return next_idx, RawStatement(
                    line_start=line_no,
                    line_end=line_end,
                    raw_lines=raw_lines,
                    diagnostics=[diag],
                    text=joined,
                    directive='!FIELD',
                    kind='malformed',
                )
            exists_var, filename = pairs[0]
            record_var = pairs[1][0] if len(pairs) > 1 else None
            record_expr = pairs[1][1] if len(pairs) > 1 else None
            mappings = pairs[2:] if len(pairs) > 2 else []
            return next_idx, FieldDirective(
                line_start=line_no,
                line_end=line_end,
                raw_lines=raw_lines,
                exists_var=exists_var,
                filename=filename,
                record_var=record_var,
                record_expr=record_expr,
                field_mappings=mappings,
                assignments=pairs,
            )

        # Check leading directive token
        code_joined, inline_comment = _strip_inline_comment(joined)
        parts = code_joined.split(None, 1)
        head_tok = parts[0]
        rest = parts[1].strip() if len(parts) > 1 else ''
        if ',' in head_tok:
            head_tok, extra_rest = head_tok.split(',', 1)
            rest = (extra_rest + (' ' + rest if rest else '')).strip()
        head_upper = head_tok.upper()
        cmd_raw = head_tok[1:]

        # Colon-less label if bare !NAME matches a jump target in the macro block
        if not rest and cmd_raw in jump_targets and head_upper not in _NON_PROCESS_DIRECTIVES:
            return idx + 1, LabelDirective(
                line_start=line_no,
                line_end=line_no,
                raw_lines=[line],
                label=cmd_raw,
                has_colon=False,
                comment=inline_comment,
            )

        # Known non-process directive -> RawStatement
        if head_upper in _NON_PROCESS_DIRECTIVES:
            body_lines: List[str] = []
            if head_upper == '!SCREEN':
                cur = next_idx
                while cur < len(lines):
                    nxt_line = lines[cur]
                    nxt_s = nxt_line.strip()
                    if nxt_s.startswith('!'):
                        break
                    body_lines.append(nxt_line)
                    raw_lines.append(nxt_line)
                    cur += 1
                next_idx = cur
                line_end = line_no + len(raw_lines) - 1
            elif head_upper == '!PROMPT':
                cur = next_idx
                while cur < len(lines):
                    nxt_line = lines[cur]
                    nxt_s = nxt_line.strip()
                    if nxt_s.startswith('!') or not nxt_s or nxt_s[0] not in ('0', '1', '2'):
                        break
                    body_lines.append(nxt_line)
                    raw_lines.append(nxt_line)
                    cur += 1
                next_idx = cur
                line_end = line_no + len(raw_lines) - 1

            return next_idx, RawStatement(
                line_start=line_no,
                line_end=line_end,
                raw_lines=raw_lines,
                text=joined,
                directive=head_upper,
                kind='directive',
                body_lines=body_lines,
            )

        # Inline stdin process blocks & standard ProcessCall
        files, fields, params, positional, retrieval, arguments = _parse_process_arguments(rest)
        cmd_lower = cmd_raw.lower()

        if cmd_lower == 'extra':
            return self._parse_extra_block(
                lines, next_idx, line_no, raw_lines, cmd_lower, cmd_raw,
                files, fields, params, positional, arguments, doc,
            )
        if cmd_lower == 'inpfil':
            return self._parse_inpfil_block(
                lines, next_idx, line_no, raw_lines, cmd_lower, cmd_raw,
                files, fields, params, positional, arguments, doc,
            )
        if cmd_lower == 'protom':
            return self._parse_protom_block(
                lines, next_idx, line_no, raw_lines, cmd_lower, cmd_raw,
                files, fields, params, positional, arguments, doc,
            )
        if cmd_lower == 'picrec':
            return self._parse_terminated_block(
                PicrecBlock, 'END', 'UNTERMINATED_PICREC_BLOCK',
                lines, next_idx, line_no, raw_lines, cmd_lower, cmd_raw,
                files, fields, params, positional, arguments, doc,
                body_attr='criteria_lines',
            )
        if cmd_lower == 'opsys':
            return self._parse_terminated_block(
                OpsysBlock, 'EXIT', 'UNTERMINATED_OPSYS_BLOCK',
                lines, next_idx, line_no, raw_lines, cmd_lower, cmd_raw,
                files, fields, params, positional, arguments, doc,
                body_attr='commands',
            )

        stdin_lines: List[str] = []

        # !OUTPUT consumes a single trailing filename line when not given via SYSFILE>
        if cmd_lower == 'output' and next_idx < len(lines):
            nxt_line = lines[next_idx]
            nxt_s = nxt_line.strip()
            if nxt_s and not nxt_s.startswith('!') and not nxt_s.startswith('#'):
                stdin_lines.append(nxt_s)
                raw_lines.append(nxt_line)
                next_idx += 1
                line_end = next_idx

        return next_idx, ProcessCall(
            line_start=line_no,
            line_end=line_end,
            raw_lines=raw_lines,
            command=cmd_lower,
            raw_command=cmd_raw,
            files=files,
            fields=fields,
            params=params,
            positional_args=positional,
            retrieval=retrieval,
            arguments=arguments,
            stdin_lines=stdin_lines,
            inline_comment=inline_comment,
        )

    def _is_macro_boundary_directive(self, stripped: str) -> bool:
        if not stripped.startswith('!'):
            return False
        if _REM_RE.match(stripped):
            return False
        return True

    def _parse_extra_block(
        self,
        lines: List[str],
        cur: int,
        line_no: int,
        raw_lines: List[str],
        cmd_lower: str,
        cmd_raw: str,
        files: Dict[str, str],
        fields: Dict[str, str],
        params: Dict[str, str],
        positional: List[str],
        arguments: List[Dict[str, Any]],
        doc: MacroDocument,
    ) -> Tuple[int, ExtraBlock]:
        body_lines: List[str] = []
        terminator: Optional[str] = None
        terminated = False
        diags: List[ParseDiagnostic] = []

        while cur < len(lines):
            nxt = lines[cur]
            s = nxt.strip()
            if self._is_macro_boundary_directive(s):
                break
            raw_lines.append(nxt)
            code_s, _ = _strip_inline_comment(s)
            if code_s.strip().upper() == 'GO':
                terminator = code_s.strip()
                terminated = True
                cur += 1
                break
            body_lines.append(nxt)
            cur += 1

        if not terminated:
            diag = ParseDiagnostic(
                code='UNTERMINATED_EXTRA_BLOCK',
                severity='error',
                line=line_no,
                message='!EXTRA block is missing its terminating GO line.',
                hint="Add 'GO' on its own line at the end of the !EXTRA expression block.",
            )
            diags.append(diag)
            doc.diagnostics.append(diag)

        return cur, ExtraBlock(
            line_start=line_no,
            line_end=line_no + len(raw_lines) - 1,
            raw_lines=raw_lines,
            diagnostics=diags,
            command=cmd_lower,
            raw_command=cmd_raw,
            files=files,
            fields=fields,
            params=params,
            positional_args=positional,
            arguments=arguments,
            body_lines=body_lines,
            expressions=list(body_lines),
            terminator=terminator,
            terminated=terminated,
        )

    def _parse_inpfil_block(
        self,
        lines: List[str],
        cur: int,
        line_no: int,
        raw_lines: List[str],
        cmd_lower: str,
        cmd_raw: str,
        files: Dict[str, str],
        fields: Dict[str, str],
        params: Dict[str, str],
        positional: List[str],
        arguments: List[Dict[str, Any]],
        doc: MacroDocument,
    ) -> Tuple[int, InpfilBlock]:
        body_lines: List[str] = []
        terminator: Optional[str] = None
        terminated = False
        diags: List[ParseDiagnostic] = []

        while cur < len(lines):
            nxt = lines[cur]
            s = nxt.strip()
            if s == '!':
                raw_lines.append(nxt)
                terminator = '!'
                terminated = True
                cur += 1
                break
            if self._is_macro_boundary_directive(s):
                break
            raw_lines.append(nxt)
            body_lines.append(nxt)
            cur += 1

        if not terminated:
            diag = ParseDiagnostic(
                code='UNTERMINATED_INPFIL_BLOCK',
                severity='error',
                line=line_no,
                message='!INPFIL block is missing its terminating ! line.',
                hint="Close the Data Definition with ']' + 'ok' and end inline data with '!'.",
            )
            diags.append(diag)
            doc.diagnostics.append(diag)

        schema_lines: List[str] = []
        dd_terminator: Optional[str] = None
        confirm_line: Optional[str] = None
        sysfile_line: Optional[str] = None
        data_lines: List[str] = []

        ok_idx: Optional[int] = None
        for idx_b, b_line in enumerate(body_lines):
            if b_line.strip().lower() == 'ok':
                ok_idx = idx_b
                break

        if ok_idx is not None:
            confirm_line = body_lines[ok_idx].strip()
            if ok_idx > 0 and body_lines[ok_idx - 1].strip() in (']', '[', '*', '!', ''):
                dd_terminator = body_lines[ok_idx - 1].strip()
                schema_lines = list(body_lines[:ok_idx - 1])
            else:
                schema_lines = list(body_lines[:ok_idx])
            after_ok = body_lines[ok_idx + 1:]
            if after_ok:
                sysfile_line = after_ok[0]
                data_lines = list(after_ok[1:])
        else:
            schema_lines = list(body_lines)

        return cur, InpfilBlock(
            line_start=line_no,
            line_end=line_no + len(raw_lines) - 1,
            raw_lines=raw_lines,
            diagnostics=diags,
            command=cmd_lower,
            raw_command=cmd_raw,
            files=files,
            fields=fields,
            params=params,
            positional_args=positional,
            arguments=arguments,
            body_lines=body_lines,
            terminator=terminator,
            terminated=terminated,
            schema_lines=schema_lines,
            dd_terminator=dd_terminator,
            confirm_line=confirm_line,
            sysfile_line=sysfile_line,
            data_lines=data_lines,
        )

    def _parse_protom_block(
        self,
        lines: List[str],
        cur: int,
        line_no: int,
        raw_lines: List[str],
        cmd_lower: str,
        cmd_raw: str,
        files: Dict[str, str],
        fields: Dict[str, str],
        params: Dict[str, str],
        positional: List[str],
        arguments: List[Dict[str, Any]],
        doc: MacroDocument,
    ) -> Tuple[int, ProtomBlock]:
        rotmod_val = params.get('ROTMOD', '0')
        try:
            is_rot = float(rotmod_val.strip("'\"")) == 1.0
        except ValueError:
            is_rot = False
        expected = 20 if is_rot else 11

        responses: List[str] = []
        diags: List[ParseDiagnostic] = []
        while cur < len(lines) and len(responses) < expected:
            nxt = lines[cur]
            s = nxt.strip()
            if s.startswith('!'):
                break
            raw_lines.append(nxt)
            responses.append(s)
            cur += 1

        terminated = len(responses) >= expected
        if not terminated:
            diag = ParseDiagnostic(
                code='INCOMPLETE_PROTOM_BLOCK',
                severity='warning',
                line=line_no,
                message=f'!PROTOM expected {expected} prompt responses, found {len(responses)}.',
                hint='Supply mined, subcells, origin (X,Y,Z), cell size (DX,DY,DZ), and counts (NX,NY,NZ).',
            )
            diags.append(diag)
            doc.diagnostics.append(diag)

        mined_flag = responses[0] if len(responses) > 0 else None
        subcells_flag = responses[1] if len(responses) > 1 else None
        origin = responses[2:5] if len(responses) >= 5 else None
        if is_rot:
            cell_size = responses[14:17] if len(responses) >= 17 else None
            cell_count = responses[17:20] if len(responses) >= 20 else None
        else:
            cell_size = responses[5:8] if len(responses) >= 8 else None
            cell_count = responses[8:11] if len(responses) >= 11 else None

        return cur, ProtomBlock(
            line_start=line_no,
            line_end=line_no + len(raw_lines) - 1,
            raw_lines=raw_lines,
            diagnostics=diags,
            command=cmd_lower,
            raw_command=cmd_raw,
            files=files,
            fields=fields,
            params=params,
            positional_args=positional,
            arguments=arguments,
            body_lines=list(responses),
            terminator=None,
            terminated=terminated,
            responses=responses,
            mined_flag=mined_flag,
            subcells_flag=subcells_flag,
            origin=origin,
            cell_size=cell_size,
            cell_count=cell_count,
        )

    def _parse_terminated_block(
        self,
        cls,
        term_word: str,
        diag_code: str,
        lines: List[str],
        cur: int,
        line_no: int,
        raw_lines: List[str],
        cmd_lower: str,
        cmd_raw: str,
        files: Dict[str, str],
        fields: Dict[str, str],
        params: Dict[str, str],
        positional: List[str],
        arguments: List[Dict[str, Any]],
        doc: MacroDocument,
        body_attr: str,
    ):
        body_lines: List[str] = []
        terminator: Optional[str] = None
        terminated = False
        diags: List[ParseDiagnostic] = []

        while cur < len(lines):
            nxt = lines[cur]
            s = nxt.strip()
            if self._is_macro_boundary_directive(s):
                break
            raw_lines.append(nxt)
            code_s, _ = _strip_inline_comment(s)
            if code_s.strip().upper() == term_word:
                terminator = code_s.strip()
                terminated = True
                cur += 1
                break
            body_lines.append(nxt)
            cur += 1

        if not terminated:
            diag = ParseDiagnostic(
                code=diag_code,
                severity='error',
                line=line_no,
                message=f'!{cmd_raw.upper()} block is missing its terminating {term_word} line.',
                hint=f"Add '{term_word}' on its own line to close !{cmd_raw.upper()}.",
            )
            diags.append(diag)
            doc.diagnostics.append(diag)

        kwargs = {
            'line_start': line_no,
            'line_end': line_no + len(raw_lines) - 1,
            'raw_lines': raw_lines,
            'diagnostics': diags,
            'command': cmd_lower,
            'raw_command': cmd_raw,
            'files': files,
            'fields': fields,
            'params': params,
            'positional_args': positional,
            'arguments': arguments,
            'body_lines': body_lines,
            'terminator': terminator,
            'terminated': terminated,
            body_attr: list(body_lines),
        }
        return cur, cls(**kwargs)

    def parse(self, text: str, source_path: Optional[str] = None) -> MacroDocument:
        if text is None:
            raise ValueError('macro text must not be None')
        lines = text.splitlines()
        doc = MacroDocument(source_path=source_path, line_count=len(lines))

        outside_buffer: List[MacroNode] = []
        current_block: Optional[MacroBlock] = None
        jump_targets: Set[str] = set()
        i = 0
        n = len(lines)

        while i < n:
            line = lines[i]
            line_no = i + 1
            stripped = line.strip()

            trivia = _parse_comment_or_blank(line, line_no)
            if trivia is not None:
                if current_block is not None:
                    current_block.statements.append(trivia)
                    current_block.raw_lines.append(line)
                    current_block.line_end = line_no
                else:
                    outside_buffer.append(trivia)
                i += 1
                continue

            m_start = _START_RE.match(stripped)
            if m_start:
                if current_block is not None:
                    diag = ParseDiagnostic(
                        code='UNCLOSED_MACRO_BLOCK',
                        severity='error',
                        line=current_block.line_start,
                        message=f"Macro '{current_block.name or '<unnamed>'}' was not closed by !END before next !START.",
                        hint='Add !END before starting a new macro block.',
                    )
                    current_block.closed = False
                    current_block.diagnostics.append(diag)
                    doc.diagnostics.append(diag)
                    doc.macros.append(current_block)
                    current_block = None

                name, desc = _split_start_header(m_start.group(1))
                leading: List[MacroNode] = []
                if not doc.macros:
                    doc.preamble.extend(outside_buffer)
                else:
                    leading = list(outside_buffer)
                outside_buffer = []

                current_block = MacroBlock(
                    name=name,
                    description=desc,
                    line_start=line_no,
                    line_end=line_no,
                    raw_lines=[line],
                    closed=False,
                    start_raw_line=line,
                    leading_nodes=leading,
                )
                jump_targets = _collect_jump_targets(lines, i + 1)
                if not name:
                    diag = ParseDiagnostic(
                        code='MISSING_MACRO_NAME',
                        severity='error',
                        line=line_no,
                        message='!START directive is missing a macro name.',
                        hint='Provide a 1-8 character macro name after !START.',
                    )
                    current_block.diagnostics.append(diag)
                    doc.diagnostics.append(diag)
                i += 1
                continue

            m_end = _END_RE.match(stripped)
            if m_end:
                if current_block is not None:
                    current_block.closed = True
                    current_block.end_raw_line = line
                    current_block.raw_lines.append(line)
                    current_block.line_end = line_no
                    doc.macros.append(current_block)
                    current_block = None
                    jump_targets = set()
                else:
                    diag = ParseDiagnostic(
                        code='UNEXPECTED_END',
                        severity='error',
                        line=line_no,
                        message='Unexpected !END outside of any !START ... !END block.',
                        hint='Remove the stray !END or add a matching !START directive.',
                    )
                    node = RawStatement(
                        line_start=line_no,
                        line_end=line_no,
                        raw_lines=[line],
                        diagnostics=[diag],
                        text=stripped,
                        directive='!END',
                        kind='malformed',
                    )
                    doc.diagnostics.append(diag)
                    outside_buffer.append(node)
                i += 1
                continue

            if current_block is None:
                if stripped.startswith('!'):
                    token = stripped.split(None, 1)[0].split(',', 1)[0]
                    diag = ParseDiagnostic(
                        code='DIRECTIVE_OUTSIDE_MACRO',
                        severity='warning',
                        line=line_no,
                        message=f"Directive '{token}' appears outside !START ... !END.",
                        hint='Wrap macro directives inside !START <name> ... !END.',
                    )
                    node = RawStatement(
                        line_start=line_no,
                        line_end=line_no,
                        raw_lines=[line],
                        diagnostics=[diag],
                        text=stripped,
                        directive=token.upper(),
                        kind='malformed',
                    )
                    doc.diagnostics.append(diag)
                else:
                    node = RawStatement(
                        line_start=line_no,
                        line_end=line_no,
                        raw_lines=[line],
                        text=line,
                        directive=None,
                        kind='prose',
                    )
                outside_buffer.append(node)
                i += 1
                continue

            next_i, stmt = self._parse_statement_in_block(lines, i, jump_targets, doc)
            current_block.statements.append(stmt)
            current_block.raw_lines.extend(stmt.raw_lines)
            current_block.line_end = stmt.line_end
            i = next_i

        if current_block is not None:
            diag = ParseDiagnostic(
                code='UNCLOSED_MACRO_BLOCK',
                severity='error',
                line=current_block.line_start,
                message=f"Macro '{current_block.name or '<unnamed>'}' reached EOF without !END.",
                hint='Add !END at the end of the macro block.',
            )
            current_block.closed = False
            current_block.diagnostics.append(diag)
            doc.diagnostics.append(diag)
            doc.macros.append(current_block)

        if outside_buffer:
            if not doc.macros:
                doc.preamble.extend(outside_buffer)
            else:
                doc.epilogue.extend(outside_buffer)

        return doc

    def parse_file(self, path: str, encoding: str = 'utf-8') -> MacroDocument:
        with open(path, 'r', encoding=encoding, errors='replace') as f:
            text = f.read()
        return self.parse(text, source_path=path)


def resolve_macro_source(
    file_path: Optional[str] = None,
    macro_text: Optional[str] = None,
    encoding: str = 'utf-8',
) -> Tuple[str, Optional[str]]:
    '''
    Validate mutually exclusive file_path / macro_text inputs and return
    (source_text, abs_source_path_or_none).

    Raises ValueError when neither or both inputs are provided, and
    FileNotFoundError when file_path does not exist on disk.
    '''
    has_file = bool(isinstance(file_path, str) and file_path.strip())
    has_text = bool(isinstance(macro_text, str) and macro_text.strip())

    if has_file and has_text:
        raise ValueError('Provide either file_path or macro_text, not both.')
    if not has_file and not has_text:
        raise ValueError('Provide exactly one of file_path or macro_text.')

    if has_file:
        abs_path = os.path.abspath(file_path.strip())
        if not os.path.isfile(abs_path):
            raise FileNotFoundError(f'Macro file not found: {file_path}')
        with open(abs_path, 'r', encoding=encoding, errors='replace') as fh:
            return fh.read(), abs_path

    return macro_text, None  # type: ignore[return-value]


def parse_macro(text: str, source_path: Optional[str] = None) -> MacroDocument:
    '''Parse classic Datamine .mac text into a line-anchored MacroDocument.'''
    return MacroParser().parse(text, source_path=source_path)


def parse_macro_file(path: str, encoding: str = 'utf-8') -> MacroDocument:
    '''Read and parse a classic Datamine .mac file into a line-anchored MacroDocument.'''
    return MacroParser().parse_file(path, encoding=encoding)
