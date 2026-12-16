'''
dmstudio.macro.model
--------------------

Line-anchored intermediate representation (IR) for classic Datamine (.mac)
macro files.

Zero COM, NotebookBuilder, or codegen dependencies.
'''

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple


@dataclass
class ParseDiagnostic:
    '''Diagnostic emitted while parsing a classic .mac document.'''

    code: str
    severity: str
    line: int
    message: str
    hint: str = ''

    def iter_nodes(self) -> 'Iterator[MacroNode]':
        '''Yield all IR nodes in this macro block, descending into IfBlock branches.'''
        return iter_block_nodes(self.statements)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class MacroNode:
    '''Base class for all line-anchored .mac IR nodes.'''

    line_start: int
    line_end: int
    raw_lines: List[str] = field(default_factory=list)
    diagnostics: List[ParseDiagnostic] = field(default_factory=list)

    @property
    def node_type(self) -> str:
        return type(self).__name__

    def to_lines(self) -> List[str]:
        return list(self.raw_lines)

    def iter_nodes(self) -> 'Iterator[MacroNode]':
        '''Yield all IR nodes in this macro block, descending into IfBlock branches.'''
        return iter_block_nodes(self.statements)

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data['node_type'] = self.node_type
        return data


@dataclass
class Comment(MacroNode):
    '''Full-line comment (#, !REM, or #|!REM).'''

    style: str = 'hash'
    text: str = ''


@dataclass
class BlankLine(MacroNode):
    '''Blank or whitespace-only line.'''


@dataclass
class RawStatement(MacroNode):
    '''Fallback or unstructured directive / prose line.'''

    text: str = ''
    directive: Optional[str] = None
    kind: str = 'raw'
    body_lines: List[str] = field(default_factory=list)


@dataclass
class ProcessCall(MacroNode):
    '''Invocation of a Datamine process (!PROCESS &IN(...), *FIELD(...), @PARAM=val).'''

    command: str = ''
    raw_command: str = ''
    files: Dict[str, str] = field(default_factory=dict)
    fields: Dict[str, str] = field(default_factory=dict)
    params: Dict[str, str] = field(default_factory=dict)
    positional_args: List[str] = field(default_factory=list)
    retrieval: Optional[str] = None
    arguments: List[Dict[str, Any]] = field(default_factory=list)
    stdin_lines: List[str] = field(default_factory=list)
    inline_comment: Optional[str] = None


@dataclass
class LetDirective(MacroNode):
    '''Variable assignment (!LET $VAR#=expr).'''

    variable: str = ''
    expression: str = ''
    inline_comment: Optional[str] = None


@dataclass
class LabelDirective(MacroNode):
    '''Jump target label (!LABEL: or !LABEL).'''

    label: str = ''
    has_colon: bool = True
    comment: Optional[str] = None


@dataclass
class GotoDirective(MacroNode):
    '''Unconditional jump (!GOTO LABEL).'''

    target: str = ''


@dataclass
class IfSingleLine(MacroNode):
    '''Single-line conditional (!IF <cond>, GOTO <label> | GOSUB <label> | LET ...).'''

    condition: str = ''
    conditions: List[str] = field(default_factory=list)
    action_type: str = ''
    action_target: str = ''
    action_raw: str = ''


@dataclass
class ElseIfBranch:
    '''A single !ELSEIF branch inside an IfBlock.'''

    condition: str
    conditions: List[str] = field(default_factory=list)
    body: List[MacroNode] = field(default_factory=list)
    line_start: int = 0
    line_end: int = 0
    raw_lines: List[str] = field(default_factory=list)

    def iter_nodes(self) -> 'Iterator[MacroNode]':
        '''Yield all IR nodes in this macro block, descending into IfBlock branches.'''
        return iter_block_nodes(self.statements)

    def to_dict(self) -> Dict[str, Any]:
        return {
            'condition': self.condition,
            'conditions': list(self.conditions),
            'body': [node.to_dict() for node in self.body],
            'line_start': self.line_start,
            'line_end': self.line_end,
            'raw_lines': list(self.raw_lines),
        }


@dataclass
class IfBlock(MacroNode):
    '''Structured !IF ... THEN [!ELSEIF ...] [!ELSE ...] !ENDIF block.'''

    condition: str = ''
    conditions: List[str] = field(default_factory=list)
    then_body: List[MacroNode] = field(default_factory=list)
    elseif_branches: List[ElseIfBranch] = field(default_factory=list)
    else_body: List[MacroNode] = field(default_factory=list)
    else_line: Optional[int] = None
    endif_line: Optional[int] = None
    closed: bool = True

    def iter_nodes(self) -> 'Iterator[MacroNode]':
        '''Yield all IR nodes in this macro block, descending into IfBlock branches.'''
        return iter_block_nodes(self.statements)

    def to_dict(self) -> Dict[str, Any]:
        return {
            'node_type': self.node_type,
            'line_start': self.line_start,
            'line_end': self.line_end,
            'raw_lines': list(self.raw_lines),
            'diagnostics': [d.to_dict() for d in self.diagnostics],
            'condition': self.condition,
            'conditions': list(self.conditions),
            'then_body': [n.to_dict() for n in self.then_body],
            'elseif_branches': [b.to_dict() for b in self.elseif_branches],
            'else_body': [n.to_dict() for n in self.else_body],
            'else_line': self.else_line,
            'endif_line': self.endif_line,
            'closed': self.closed,
        }


@dataclass
class FileDirective(MacroNode):
    '''File existence and record-count check (!FILE $EXIST#=$TBL#[,$NUMRECS#=RECS]).'''

    exists_var: str = ''
    filename: str = ''
    records_var: Optional[str] = None
    assignments: List[Tuple[str, str]] = field(default_factory=list)

    def iter_nodes(self) -> 'Iterator[MacroNode]':
        '''Yield all IR nodes in this macro block, descending into IfBlock branches.'''
        return iter_block_nodes(self.statements)

    def to_dict(self) -> Dict[str, Any]:
        data = super().to_dict()
        data['assignments'] = [list(pair) for pair in self.assignments]
        return data


@dataclass
class FieldDirective(MacroNode):
    '''Record field lookup (!FIELD $v1#=db,$v2#=rec,$v3#=fld[,...]).'''

    exists_var: Optional[str] = None
    filename: Optional[str] = None
    record_var: Optional[str] = None
    record_expr: Optional[str] = None
    field_mappings: List[Tuple[str, str]] = field(default_factory=list)
    assignments: List[Tuple[str, str]] = field(default_factory=list)

    def iter_nodes(self) -> 'Iterator[MacroNode]':
        '''Yield all IR nodes in this macro block, descending into IfBlock branches.'''
        return iter_block_nodes(self.statements)

    def to_dict(self) -> Dict[str, Any]:
        data = super().to_dict()
        data['field_mappings'] = [list(pair) for pair in self.field_mappings]
        data['assignments'] = [list(pair) for pair in self.assignments]
        return data


@dataclass
class _InlineProcessBlock(MacroNode):
    '''Shared fields for inline stdin process blocks (!EXTRA, !INPFIL, !PROTOM, !PICREC, !OPSYS).'''

    command: str = ''
    raw_command: str = ''
    files: Dict[str, str] = field(default_factory=dict)
    fields: Dict[str, str] = field(default_factory=dict)
    params: Dict[str, str] = field(default_factory=dict)
    positional_args: List[str] = field(default_factory=list)
    arguments: List[Dict[str, Any]] = field(default_factory=list)
    body_lines: List[str] = field(default_factory=list)
    terminator: Optional[str] = None
    terminated: bool = True


@dataclass
class ExtraBlock(_InlineProcessBlock):
    '''Inline !EXTRA expression block terminated by GO.'''

    expressions: List[str] = field(default_factory=list)


@dataclass
class InpfilBlock(_InlineProcessBlock):
    '''Inline !INPFIL data-definition and inline data block.'''

    schema_lines: List[str] = field(default_factory=list)
    dd_terminator: Optional[str] = None
    confirm_line: Optional[str] = None
    sysfile_line: Optional[str] = None
    data_lines: List[str] = field(default_factory=list)


@dataclass
class ProtomBlock(_InlineProcessBlock):
    '''Inline !PROTOM prototype block-model prompt response block.'''

    responses: List[str] = field(default_factory=list)
    mined_flag: Optional[str] = None
    subcells_flag: Optional[str] = None
    origin: Optional[List[str]] = None
    cell_size: Optional[List[str]] = None
    cell_count: Optional[List[str]] = None


@dataclass
class PicrecBlock(_InlineProcessBlock):
    '''Inline !PICREC selection criteria block terminated by END.'''

    criteria_lines: List[str] = field(default_factory=list)


@dataclass
class OpsysBlock(_InlineProcessBlock):
    '''Inline !OPSYS OS command block terminated by EXIT.'''

    commands: List[str] = field(default_factory=list)


@dataclass
class MacroBlock:
    '''A named !START <name>[, <desc>] ... !END macro routine.'''

    name: str
    description: str = ''
    statements: List[MacroNode] = field(default_factory=list)
    line_start: int = 0
    line_end: int = 0
    raw_lines: List[str] = field(default_factory=list)
    closed: bool = True
    start_raw_line: str = ''
    end_raw_line: Optional[str] = None
    leading_nodes: List[MacroNode] = field(default_factory=list)
    diagnostics: List[ParseDiagnostic] = field(default_factory=list)

    def to_lines(self) -> List[str]:
        lines: List[str] = []
        for node in self.leading_nodes:
            lines.extend(node.to_lines())
        if self.start_raw_line or self.line_start:
            lines.append(self.start_raw_line)
        for stmt in self.statements:
            lines.extend(stmt.to_lines())
        if self.end_raw_line is not None:
            lines.append(self.end_raw_line)
        return lines

    def iter_nodes(self) -> 'Iterator[MacroNode]':
        '''Yield all IR nodes in this macro block, descending into IfBlock branches.'''
        return iter_block_nodes(self.statements)

    def to_dict(self) -> Dict[str, Any]:
        return {
            'name': self.name,
            'description': self.description,
            'line_start': self.line_start,
            'line_end': self.line_end,
            'raw_lines': list(self.raw_lines),
            'closed': self.closed,
            'start_raw_line': self.start_raw_line,
            'end_raw_line': self.end_raw_line,
            'leading_nodes': [n.to_dict() for n in self.leading_nodes],
            'statements': [s.to_dict() for s in self.statements],
            'diagnostics': [d.to_dict() for d in self.diagnostics],
        }


@dataclass
class MacroDocument:
    '''Top-level parsed representation of a classic .mac library file.'''

    preamble: List[MacroNode] = field(default_factory=list)
    macros: List[MacroBlock] = field(default_factory=list)
    epilogue: List[MacroNode] = field(default_factory=list)
    source_path: Optional[str] = None
    line_count: int = 0
    diagnostics: List[ParseDiagnostic] = field(default_factory=list)

    def to_lines(self) -> List[str]:
        lines: List[str] = []
        for node in self.preamble:
            lines.extend(node.to_lines())
        for block in self.macros:
            lines.extend(block.to_lines())
        for node in self.epilogue:
            lines.extend(node.to_lines())
        return lines

    def to_text(self, newline: str = '\n') -> str:
        return newline.join(self.to_lines())

    def iter_nodes(self) -> 'Iterator[MacroNode]':
        '''Yield all IR nodes in this macro block, descending into IfBlock branches.'''
        return iter_block_nodes(self.statements)

    def to_dict(self) -> Dict[str, Any]:
        return {
            'source_path': self.source_path,
            'line_count': self.line_count,
            'preamble': [n.to_dict() for n in self.preamble],
            'macros': [m.to_dict() for m in self.macros],
            'epilogue': [n.to_dict() for n in self.epilogue],
            'diagnostics': [d.to_dict() for d in self.diagnostics],
        }

    def to_python(
        self,
        macro_name: Optional[str] = None,
        strict: bool = False,
    ) -> Any:
        '''Convert this MacroDocument into a Python COM script ConversionResult.'''
        from dmstudio.macro.converter import document_to_python

        return document_to_python(self, macro_name=macro_name, strict=strict)

    def to_notebook(
        self,
        macro_name: Optional[str] = None,
        strict: bool = False,
        title: Optional[str] = None,
        output_path: Optional[str] = None,
    ) -> Any:
        '''Convert this MacroDocument into a Jupyter notebook ConversionResult.'''
        from dmstudio.macro.converter import document_to_notebook

        return document_to_notebook(
            self,
            macro_name=macro_name,
            strict=strict,
            title=title,
            output_path=output_path,
        )


def iter_block_nodes(nodes: Sequence[MacroNode]) -> Iterator[MacroNode]:
    '''Yield all IR nodes in source order, descending into IfBlock branches.'''
    for node in nodes:
        yield node
        if isinstance(node, IfBlock):
            yield from iter_block_nodes(node.then_body)
            for branch in node.elseif_branches:
                yield from iter_block_nodes(branch.body)
            yield from iter_block_nodes(node.else_body)


NODE_TYPES = (
    ProcessCall,
    LetDirective,
    IfBlock,
    IfSingleLine,
    LabelDirective,
    GotoDirective,
    FileDirective,
    FieldDirective,
    ExtraBlock,
    InpfilBlock,
    ProtomBlock,
    PicrecBlock,
    OpsysBlock,
    Comment,
    BlankLine,
    RawStatement,
)
