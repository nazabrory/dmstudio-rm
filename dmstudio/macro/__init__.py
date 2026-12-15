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
]
