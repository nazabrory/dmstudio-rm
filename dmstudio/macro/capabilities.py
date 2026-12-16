'''
dmstudio.macro.capabilities
---------------------------

Single deterministic source of truth for offline workflow mode routing
(Pure .mac vs. Hybrid vs. Pure Python/COM) and classic .mac syntax/runtime
limitation metadata.

Zero COM dependency: reuses dmstudio.command_registry without duplicating
process schemas.
'''

import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from dmstudio import command_registry


WORKFLOW_MODES = {
    'pure_mac': {
        'label': 'Pure .mac workflow',
        'requires_python': False,
        'requires_live_com': False,
        'summary': 'Self-contained classic .mac file executed natively inside Studio RM.',
    },
    'hybrid': {
        'label': 'Hybrid offline workflow (.mac + Python)',
        'requires_python': True,
        'requires_live_com': False,
        'summary': 'Offline Python pre/post-processing paired with classic .mac Studio RM execution via file handoffs.',
    },
    'pure_python_com': {
        'label': 'Pure Python/COM workflow (.ipynb / .py)',
        'requires_python': True,
        'requires_live_com': True,
        'summary': 'Live Windows COM session driving an active Studio RM project via dmcommands/dmfiles.',
    },
    'manual_studio_step': {
        'label': 'Manual Studio RM GUI step',
        'requires_python': False,
        'requires_live_com': False,
        'summary': 'Interactive 3D viewport or dialog operation executed manually inside Studio RM.',
    },
}

# Grounded in official Studio RM classic .mac specification (docs/research/official-mac-syntax.md)
MAC_HARD_LIMITS: Dict[str, Any] = {
    'macro_name_max_chars': 8,
    'line_max_chars': 256,
    'prompt_rem_max_chars': 240,
    'prompt_line_max_chars': 80,
    'sysfile_path_max_chars': 56,
    'symbolic_filename_max_chars': 55,
    'field_name_max_chars_long': 24,
    'field_name_max_chars_legacy': 8,
    'max_variables': 250,
    'var_name_max_chars_modern': 16,
    'var_name_max_chars_legacy': 8,
    'var_value_max_chars': 80,
    'max_labels': 250,
    'label_max_chars': 16,
    'max_gosub_depth': 16,
    'scrfmt_max_lines': 500,
    'allow_tabs': False,
    'myth_directives': (
        '!LOCVAR',
        '!LOOP',
        '!ENDLOOP',
        '!RUNMAC',
        '!ENDM',
        '!ECHOON',
        '!ECHOOFF',
        '!WAIT',
        '!STOP',
    ),
    'inline_stdin_terminators': {
        'extra': 'GO',
        'picrec': 'END',
        'gentra': 'END',
        'dmedit': 'END',
        'inpfil': ']',
        'opsys': 'EXIT',
    },
}

INTERACTIVE_MAC_DIRECTIVES = ('!SCREEN', '!PROMPT')
FORBIDDEN_MACRO_NAME_PREFIXES = ('@', '&', '*', '!')
FORBIDDEN_MACRO_NAME_CHARS = frozenset(" \t\r\n=><',")

HARD_OFFLINE_TRIGGERS: List[Dict[str, Any]] = [
    {
        'id': 'excel_json_sql_api_io',
        'target_mode': 'hybrid',
        'description': 'Excel (.xlsx/.xls), JSON, Parquet, SQL database, or REST/HTTP API I/O.',
        'mac_limitation': (
            'Classic .mac has no native Excel (.xlsx), JSON, SQL, or HTTP API I/O; external access is limited '
            'to simple text/CSV (!INPFIL/!OUTPUT) and 56-char !SYSFILE checks.'
        ),
        'patterns': (
            re.compile(r'(\.xlsx?\b|\bexcel\b|\bopenpyxl\b|\bxlsxwriter\b|\bworkbook\b)', re.I),
            re.compile(r'(\bjson\b|\bparquet\b|\byaml\b|\bsql\b|\bpostgres\b|\bsqlite\b|\bodbc\b|\brest\s+api\b|\bhttp\b|\bapi\b)', re.I),
        ),
    },
    {
        'id': 'charts_dashboards',
        'target_mode': 'hybrid',
        'description': 'Modern charts, plots, dashboards, or rich PDF/HTML visual reports.',
        'mac_limitation': (
            'Classic .mac has no modern charting or dashboard rendering (only legacy batch plots and 500-line '
            'plain-text !SCRFMT).'
        ),
        'patterns': (
            re.compile(r'\b(matplotlib|plotly|seaborn|bokeh|chart|charts|histogram|scatter|qq\s*plot|dashboard|png|svg)\b', re.I),
        ),
    },
    {
        'id': 'dataframe_pivots',
        'target_mode': 'hybrid',
        'description': 'pandas DataFrame groupby, pivot tables, or Python/ML analytics.',
        'mac_limitation': (
            'Classic .mac only supports flat scalar variables (max 250) and lacks arrays, dictionaries, '
            'DataFrames, groupby, and pivot tables.'
        ),
        'patterns': (
            re.compile(r'\b(pandas|dataframe|groupby|pivot|crosstab|scikit|sklearn|scipy|machine\s+learning)\b', re.I),
        ),
    },
    {
        'id': 'os_globbing',
        'target_mode': 'hybrid',
        'description': 'OS directory scanning or dynamic wildcard file discovery.',
        'mac_limitation': (
            'Classic .mac has no directory listing or globbing directive; !FILE and !SYSFILE can only check '
            'known filenames.'
        ),
        'patterns': (
            re.compile(r'\b(glob|globbing|listdir|os\.walk|scandir|scan\s+(folder|directory)|all\s+\*\.dm)\b', re.I),
            re.compile(r'\*\.(dm|dmx|csv|mac)\b', re.I),
        ),
    },
    {
        'id': 'schema_introspection',
        'target_mode': 'hybrid',
        'description': 'Pre-run .dm/.dmx schema or field-list introspection.',
        'mac_limitation': (
            'Classic .mac cannot inspect a .dm/.dmx table schema before running processes like !EXTRA ERASE(...) '
            'or !TONGRAD.'
        ),
        'patterns': (
            re.compile(r'\b(schema\s+introspection|inspect\s+(\.dm|\.dmx|schema|header|fields?)|read_datamine_header|read_dm_header)\b', re.I),
        ),
    },
]

HARD_LIVE_TRIGGERS: List[Dict[str, Any]] = [
    {
        'id': 'mid_run_branching',
        'target_mode': 'pure_python_com',
        'description': 'Live mid-run Studio-to-Python inspection and conditional COM branching.',
        'mac_limitation': (
            'Classic .mac executes synchronously inside Studio RM and cannot hand off mid-run control to Python '
            'logic and resume based on live results.'
        ),
        'patterns': (
            re.compile(r'\b(mid[-\s]?run|between\s+steps?\s+in\s+python|branch\s+com|live\s+feedback)\b', re.I),
        ),
    },
    {
        'id': 'live_com_session',
        'target_mode': 'pure_python_com',
        'description': 'Active-project COM manipulation (ActiveProject.AddFile, in-memory 3D objects, Parsecommand).',
        'mac_limitation': (
            'Classic .mac operates strictly on disk files and cannot invoke ActiveProject COM APIs or manipulate '
            'in-memory 3D design objects.'
        ),
        'patterns': (
            re.compile(r'\b(activeproject|addfile|parsecommand|win32com|live\s+com|in[-\s]?memory\s+3d|dmcommands|dmfiles)\b', re.I),
        ),
    },
    {
        'id': 'headless_notebook_verification',
        'target_mode': 'pure_python_com',
        'description': 'Jupyter notebook (.ipynb) creation or automated COM verification via notebook_runner.',
        'mac_limitation': (
            'Automated cell-paired notebook verification runs Python COM cells out-of-process via run_and_diagnose_notebook.'
        ),
        'patterns': (
            re.compile(r'\b(run_and_diagnose_notebook|notebook_runner|create_jupyter_workflow|diagnose\s+.*notebook)\b', re.I),
        ),
    },
]
SOFT_TRIGGERS: List[Dict[str, Any]] = [
    {
        'id': 'dynamic_iteration',
        'description': 'Dynamic iteration over many pits, domains, models, benches, or cutoffs.',
        'warning': (
            'Classic .mac lacks native FOR/WHILE loops and arrays; iterating via !GOTO + !LET + !FIELD '
            'is fragile and prone to label/counter bugs.'
        ),
        'patterns': (
            re.compile(r'\b(many|multiple|\d+)\s+(pits?|domains?|models?|benches?|cutoffs?|zones?|wireframes?)\b', re.I),
            re.compile(r'\b(loop|iterate|iterating|sweep|each\s+(pit|domain|model|cutoff|zone))\b', re.I),
        ),
    },
    {
        'id': 'multi_domain_pivot_assembly',
        'description': 'Multi-domain or multi-cutoff summary table assembly across many statistics runs.',
        'warning': (
            'Assembling multi-domain summaries in classic .mac requires dozens of !STATS/!FIELD scalar '
            'extractions and inline !INPFIL glue; copy-paste drift risk is high.'
        ),
        'patterns': (
            re.compile(r'\bmulti[-\s]?domain\b', re.I),
            re.compile(r'\b(summary|reconciliation)\s+tables?\b.*\b(across|per)\s+(\d+|multiple|all|each)\b', re.I),
            re.compile(r'\bassemble\b.*\b(summary|pivot|domain)\b', re.I),
        ),
    },
    {
        'id': 'repeated_process_blocks',
        'description': 'Five or more repeated Datamine process blocks in one macro.',
        'warning': (
            'Classic .mac has no parameterized functions; repeating process blocks >= 5 times creates '
            'copy-paste drift risk.'
        ),
        'patterns': (
            re.compile(r'\b([5-9]|\d{2,})\s+repeated\s+(blocks?|calls?|steps?|processes?)\b', re.I),
            re.compile(r'\brepeat(ed|ing)?\b.*\b(5\+|five\s+or\s+more)\b', re.I),
        ),
    },
]


def _pure_mac_alternative() -> Dict[str, Any]:
    return {
        'mode': 'pure_mac',
        'label': 'Pure .mac workflow',
        'when_to_use': 'When zero Python runtime dependency is mandatory in Studio RM.',
        'pros': ['Zero Python dependency', 'Runs natively via !XRUN inside Studio RM'],
        'cons': ['Manual !GOTO loops / repeated blocks are harder to maintain than Python-generated .mac'],
    }


def _hybrid_alternative() -> Dict[str, Any]:
    return {
        'mode': 'hybrid',
        'label': 'Hybrid offline workflow (.mac + Python)',
        'when_to_use': 'When Python handles iteration/tables/charts offline while .mac executes Studio RM processes.',
        'pros': ['No live COM session required', 'Eliminates !GOTO loops and copy-paste drift'],
        'cons': ['Requires Python alongside Studio RM via a 2-3 step file handoff'],
    }


def _ipynb_alternative() -> Dict[str, Any]:
    return {
        'mode': 'pure_python_com',
        'label': 'Pure Python/COM (.ipynb Jupyter Notebook)',
        'when_to_use': 'When you want interactive cell-by-cell execution against an open Studio RM session.',
        'pros': ['Interactive inspection with pandas/dm_io', 'Headless notebook diagnostics via run_and_diagnose_notebook'],
        'cons': ['Requires Python environment and an active licensed Studio RM COM session'],
    }


def _match_rules(text: str, rules: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    matched = []
    for rule in rules:
        if any(pat.search(text) for pat in rule['patterns']):
            matched.append(rule)
    return matched


def _detect_commands_and_manual_steps(
    text: str,
    commands: Optional[Sequence[str]],
) -> Tuple[List[Dict[str, str]], List[str]]:
    '''
    Inspect explicit commands and distinctive command tokens in text using
    dmstudio.command_registry without duplicating process schemas.
    Returns (manual_steps, file_based_commands).
    '''
    manual_steps: List[Dict[str, str]] = []
    file_based_commands: List[str] = []
    seen_manual = set()
    seen_file_based = set()

    def _classify_cmd(raw_name: str) -> None:
        name_lower = raw_name.strip().lower().lstrip('!')
        if not name_lower:
            return
        try:
            schema = command_registry.get_command_schema(name_lower)
            proc_type = schema.get('process_type', 'file_based')
        except ValueError:
            proc_type = (
                'interactive'
                if name_lower in command_registry.INTERACTIVE_COMMANDS
                else 'file_based'
            )

        if proc_type == 'interactive':
            if name_lower not in seen_manual:
                seen_manual.add(name_lower)
                manual_steps.append({
                    'command': name_lower,
                    'process_type': 'interactive',
                    'reason': (
                        f"'{name_lower}' is an interactive GUI/viewport Studio RM process "
                        '(non-automatable across Pure .mac, Hybrid, and Pure Python/COM).'
                    ),
                })
        else:
            if name_lower not in seen_file_based:
                seen_file_based.add(name_lower)
                file_based_commands.append(name_lower)

    if commands:
        for cmd in commands:
            if isinstance(cmd, str):
                _classify_cmd(cmd)

    # Detect interactive commands mentioned in prose via command_registry.INTERACTIVE_COMMANDS
    for cmd_name in sorted(command_registry.INTERACTIVE_COMMANDS):
        if re.search(rf'(?<![A-Za-z0-9_]){re.escape(cmd_name)}(?![A-Za-z0-9_])', text, re.I):
            _classify_cmd(cmd_name)

    # Detect interactive classic .mac directives (!SCREEN / !PROMPT)
    for directive in INTERACTIVE_MAC_DIRECTIVES:
        if re.search(rf'(?<![A-Za-z0-9_]){re.escape(directive)}(?![A-Za-z0-9_])', text, re.I):
            key = directive.lower()
            if key not in seen_manual:
                seen_manual.add(key)
                manual_steps.append({
                    'command': directive,
                    'process_type': 'interactive',
                    'reason': (
                        f"'{directive}' is an interactive Studio RM macro directive that blocks headless execution."
                    ),
                })

    # Detect distinctive non-interactive Datamine commands in prose when commands list omitted
    if not commands:
        ambiguous_english = {'copy', 'count', 'delete', 'extra', 'join', 'link', 'list', 'output', 'rank', 'stats'}
        for cmd_name in command_registry.VERIFIED_COMMANDS - command_registry.INTERACTIVE_COMMANDS:
            if cmd_name in ambiguous_english and not re.search(rf'!{re.escape(cmd_name)}\b', text, re.I):
                continue
            if re.search(rf'(?<![A-Za-z0-9_])!?{re.escape(cmd_name)}(?![A-Za-z0-9_])', text, re.I):
                _classify_cmd(cmd_name)

    return manual_steps, file_based_commands


def assess_workflow_mode(
    task_description: str,
    commands: Optional[Sequence[str]] = None,
    preferred_format: Optional[str] = None,
    repeated_blocks: int = 0,
    require_zero_python: bool = False,
) -> Dict[str, Any]:
    '''
    Classify a Studio RM workflow request into Pure .mac, Hybrid, Pure Python/COM,
    or Manual Studio RM step using command_registry and structured .mac rules.
    '''
    text = task_description or ''
    manual_steps, file_based_commands = _detect_commands_and_manual_steps(text, commands)

    live_matches = _match_rules(text, HARD_LIVE_TRIGGERS)
    offline_matches = _match_rules(text, HARD_OFFLINE_TRIGGERS)
    soft_matches = _match_rules(text, SOFT_TRIGGERS)
    if repeated_blocks >= 5 and not any(r['id'] == 'repeated_process_blocks' for r in soft_matches):
        soft_matches.append(next(r for r in SOFT_TRIGGERS if r['id'] == 'repeated_process_blocks'))

    soft_triggers = [
        {
            'id': r['id'],
            'description': r['description'],
            'warning': r['warning'],
        }
        for r in soft_matches
    ]

    manual_reasons = [step['reason'] for step in manual_steps]
    manual_note = (
        ' Isolate interactive command(s) ('
        + ', '.join(s['command'] for s in manual_steps)
        + ') as a manual Studio RM GUI step before or after automated stages.'
        if manual_steps
        else ''
    )

    if live_matches:
        hard_triggers = [
            {
                'id': r['id'],
                'target_mode': r['target_mode'],
                'description': r['description'],
                'mac_limitation': r['mac_limitation'],
            }
            for r in live_matches + offline_matches
        ]
        reasons = (
            [r['mac_limitation'] for r in live_matches + offline_matches]
            + [t['warning'] for t in soft_triggers]
            + manual_reasons
        )
        return {
            'recommended_mode': 'pure_python_com',
            'alternatives': [],
            'reasons': reasons,
            'soft_triggers': soft_triggers,
            'hard_triggers': hard_triggers,
            'manual_steps': manual_steps,
            'pure_mac_allowed': False,
            'suggested_tools': [
                'get_command_schema',
                'create_jupyter_workflow',
                'run_and_diagnose_notebook',
                'read_recent_command_log',
            ],
            'guidance': (
                'Route to Pure Python/COM (.ipynb or Python script): this task requires a live Studio RM COM session '
                '(' + '; '.join(r['description'] for r in live_matches) + ').' + manual_note
            ),
        }

    if offline_matches:
        hard_triggers = [
            {
                'id': r['id'],
                'target_mode': r['target_mode'],
                'description': r['description'],
                'mac_limitation': r['mac_limitation'],
            }
            for r in offline_matches
        ]
        reasons = (
            [r['mac_limitation'] for r in offline_matches]
            + [t['warning'] for t in soft_triggers]
            + manual_reasons
        )
        return {
            'recommended_mode': 'hybrid',
            'alternatives': [_ipynb_alternative()],
            'reasons': reasons,
            'soft_triggers': soft_triggers,
            'hard_triggers': hard_triggers,
            'manual_steps': manual_steps,
            'pure_mac_allowed': False,
            'suggested_tools': [
                'get_command_schema',
                'build_macro',
                'lint_macro',
            ],
            'guidance': (
                'Route to offline Hybrid (.mac + Python): classic .mac cannot perform these steps natively ('
                + '; '.join(r['description'] for r in offline_matches)
                + '). Keep Studio RM processes in a linted .mac file and run Python offline via explicit file handoffs (zero live COM required).'
                + manual_note
            ),
        }

    if manual_steps and not file_based_commands and not soft_triggers:
        return {
            'recommended_mode': 'manual_studio_step',
            'alternatives': [],
            'reasons': manual_reasons,
            'soft_triggers': [],
            'hard_triggers': [],
            'manual_steps': manual_steps,
            'pure_mac_allowed': False,
            'suggested_tools': ['get_command_schema'],
            'guidance': (
                'Execute these interactive command(s) directly as a manual Studio RM GUI step: '
                + ', '.join(s['command'] for s in manual_steps)
                + '. Interactive viewport/dialog processes are non-automatable in Pure .mac, Hybrid, and Pure Python/COM.'
            ),
        }

    if soft_triggers:
        prefer_mac = require_zero_python or (preferred_format or '').strip().lower() in ('mac', 'pure_mac', '.mac')
        if prefer_mac:
            return {
                'recommended_mode': 'pure_mac',
                'alternatives': [_hybrid_alternative(), _ipynb_alternative()],
                'reasons': [t['warning'] for t in soft_triggers] + [
                    'Pure .mac was requested with zero Python dependency and remains permitted.'
                ] + manual_reasons,
                'soft_triggers': soft_triggers,
                'hard_triggers': [],
                'manual_steps': manual_steps,
                'pure_mac_allowed': True,
                'suggested_tools': ['get_command_schema', 'build_macro', 'lint_macro'],
                'guidance': (
                    'Proceeding with Pure .mac as requested, but note the maintainability warnings: '
                    + ' '.join(t['warning'] for t in soft_triggers)
                    + ' Consider Hybrid (Python -> .mac) if requirements grow.'
                    + manual_note
                ),
            }
        return {
            'recommended_mode': 'hybrid',
            'alternatives': [_pure_mac_alternative(), _ipynb_alternative()],
            'reasons': [t['warning'] for t in soft_triggers] + manual_reasons,
            'soft_triggers': soft_triggers,
            'hard_triggers': [],
            'manual_steps': manual_steps,
            'pure_mac_allowed': True,
            'suggested_tools': ['get_command_schema', 'build_macro', 'lint_macro'],
            'guidance': (
                'Hybrid (Python -> .mac) is recommended to avoid .mac !GOTO loop and copy-paste drift traps. '
                'Pure .mac is still permitted if zero Python dependency is strictly required.'
                + manual_note
            ),
        }

    pref = (preferred_format or '').strip().lower()
    if pref in ('ipynb', 'notebook', 'pure_python_com', 'python', 'com'):
        return {
            'recommended_mode': 'pure_python_com',
            'alternatives': [_pure_mac_alternative(), _hybrid_alternative()],
            'reasons': [
                'Standard file-based Studio RM processes are supported in both Pure .mac and Pure Python/COM; '
                'honoring requested notebook/Python format.'
            ] + manual_reasons,
            'soft_triggers': [],
            'hard_triggers': [],
            'manual_steps': manual_steps,
            'pure_mac_allowed': True,
            'suggested_tools': [
                'get_command_schema',
                'create_jupyter_workflow',
                'run_and_diagnose_notebook',
            ],
            'guidance': (
                'Using Pure Python/COM (.ipynb) as requested. Ensure Studio RM is open with the target project '
                'loaded before executing.'
                + manual_note
            ),
        }

    return {
        'recommended_mode': 'pure_mac',
        'alternatives': [_ipynb_alternative()],
        'reasons': [
            'All requested operations use standard file-based Studio RM processes with no Python-only or live COM triggers.'
        ] + manual_reasons,
        'soft_triggers': [],
        'hard_triggers': [],
        'manual_steps': manual_steps,
        'pure_mac_allowed': True,
        'suggested_tools': [
            'get_command_schema',
            'build_macro',
            'lint_macro',
            'create_jupyter_workflow',
        ],
        'guidance': (
            'Use Pure .mac (recommended — offline, native Studio RM execution with zero Python dependency). '
            'Alternatively, build a .ipynb notebook via create_jupyter_workflow for live COM inspection.'
            + manual_note
        ),
    }
