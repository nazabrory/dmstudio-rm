'''
dmstudio.macro
--------------

Zero-COM subpackage for offline classic Datamine (.mac) workflow routing,
capability metadata, authoring, linting, parsing, and conversion.
'''

from dmstudio.macro.builder import (
    MacroBuilder,
    MacroLibrary,
    MacroVar,
)
from dmstudio.macro.capabilities import (
    HARD_LIVE_TRIGGERS,
    HARD_OFFLINE_TRIGGERS,
    INTERACTIVE_MAC_DIRECTIVES,
    MAC_HARD_LIMITS,
    SOFT_TRIGGERS,
    WORKFLOW_MODES,
    assess_workflow_mode,
)
from dmstudio.macro.linter import (
    LintDiagnostic,
    LintReport,
    MacroLinter,
    lint_macro,
    lint_macro_file,
)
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
from dmstudio.macro.converter import (
    ConversionResult,
    ConversionWarning,
    MacroConversionError,
    macro_file_to_notebook,
    macro_file_to_python,
    macro_to_notebook,
    macro_to_python,
)
from dmstudio.macro.parser import MacroParser, parse_macro, parse_macro_file
from dmstudio.macro.runner import MacroRunResult, run_and_diagnose_macro

__all__ = [
    'HARD_LIVE_TRIGGERS',
    'HARD_OFFLINE_TRIGGERS',
    'INTERACTIVE_MAC_DIRECTIVES',
    'MAC_HARD_LIMITS',
    'MacroBuilder',
    'MacroLibrary',
    'MacroVar',
    'SOFT_TRIGGERS',
    'WORKFLOW_MODES',
    'assess_workflow_mode',
    'ConversionResult',
    'ConversionWarning',
    'MacroConversionError',
    'macro_to_python',
    'macro_file_to_python',
    'macro_to_notebook',
    'macro_file_to_notebook',
    'MacroParser',
    'parse_macro',
    'parse_macro_file',
    'MacroRunResult',
    'run_and_diagnose_macro',
    'MacroLinter',
    'LintReport',
    'LintDiagnostic',
    'lint_macro',
    'lint_macro_file',
    'ParseDiagnostic',
    'MacroDocument',
    'MacroBlock',
    'MacroNode',
    'ElseIfBranch',
    'ProcessCall',
    'LetDirective',
    'IfBlock',
    'IfSingleLine',
    'LabelDirective',
    'GotoDirective',
    'FileDirective',
    'FieldDirective',
    'ExtraBlock',
    'InpfilBlock',
    'ProtomBlock',
    'PicrecBlock',
    'OpsysBlock',
    'Comment',
    'BlankLine',
    'RawStatement',
]
