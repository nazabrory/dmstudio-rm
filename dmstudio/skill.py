'''
dmstudio.skill
--------------

Zero-COM canonical Agent Skill resolver, reader, and CLI installer for the
unified ``dmstudio`` skill (``SKILL.md`` + 4 progressive-disclosure references).
'''

import argparse
import os
import shutil
import sys
from typing import Any, Dict, List, Optional, Tuple


REFERENCE_TOPICS: Tuple[str, ...] = (
    'mac-syntax',
    'hybrid-handoff',
    'com-notebooks',
    'extra-syntax',
)

_TARGET_SUBDIRS: Dict[str, str] = {
    'antigravity': os.path.join('.agents', 'skills', 'dmstudio'),
    'claude': os.path.join('.claude', 'skills', 'dmstudio'),
    'cursor': os.path.join('.cursor', 'skills', 'dmstudio'),
}

_TARGET_ALIASES: Dict[str, str] = {
    'antigravity': 'antigravity',
    'agents': 'antigravity',
    'project': 'antigravity',
    'claude': 'claude',
    'claude-code': 'claude',
    'cursor': 'cursor',
}


def get_skill_source_dir(package_dir: Optional[str] = None) -> str:
    '''
    Resolve the directory containing the canonical ``dmstudio`` skill files.

    Checks the wheel-bundled directory (``dmstudio/_bundled_skill``) first,
    then falls back to the repository canonical source tree
    (``.agents/skills/dmstudio``).
    '''
    pkg_dir = os.path.abspath(package_dir) if package_dir else os.path.dirname(os.path.abspath(__file__))

    bundled_dir = os.path.join(pkg_dir, '_bundled_skill')
    if os.path.isfile(os.path.join(bundled_dir, 'SKILL.md')):
        return bundled_dir

    repo_skill_dir = os.path.join(os.path.dirname(pkg_dir), '.agents', 'skills', 'dmstudio')
    if os.path.isfile(os.path.join(repo_skill_dir, 'SKILL.md')):
        return repo_skill_dir

    raise FileNotFoundError(
        'Canonical dmstudio skill directory not found in bundled package data '
        f'({bundled_dir}) or repository tree ({repo_skill_dir}).'
    )


def read_skill_markdown(package_dir: Optional[str] = None) -> str:
    '''Read and return the canonical ``SKILL.md`` markdown content.'''
    skill_path = os.path.join(get_skill_source_dir(package_dir=package_dir), 'SKILL.md')
    with open(skill_path, 'r', encoding='utf-8') as fh:
        return fh.read()


def read_reference_markdown(topic: str, package_dir: Optional[str] = None) -> str:
    '''
    Read one of the 4 progressive-disclosure reference documents by topic name.

    Supported topics: ``mac-syntax``, ``hybrid-handoff``, ``com-notebooks``,
    ``extra-syntax``.
    '''
    if not isinstance(topic, str):
        raise ValueError(f'Reference topic must be a string, got {type(topic).__name__}.')

    normalized = topic.strip().lower()
    if normalized.endswith('.md'):
        normalized = normalized[:-3]

    if normalized not in REFERENCE_TOPICS:
        valid = ', '.join(REFERENCE_TOPICS)
        raise ValueError(f'Unknown reference topic {topic!r}. Expected one of: {valid}.')

    ref_path = os.path.join(
        get_skill_source_dir(package_dir=package_dir),
        'references',
        f'{normalized}.md',
    )
    if not os.path.isfile(ref_path):
        raise FileNotFoundError(f'Reference document not found: {ref_path}')

    with open(ref_path, 'r', encoding='utf-8') as fh:
        return fh.read()


def get_server_instructions(package_dir: Optional[str] = None) -> str:
    '''
    Build macro-first FastMCP server instructions grounded in the bundled skill.
    '''
    skill_text = read_skill_markdown(package_dir=package_dir)
    has_readiness = 'Environment Readiness Gate' in skill_text
    topics_csv = ', '.join(REFERENCE_TOPICS)

    lines = [
        'Datamine Studio RM (dmstudio) MCP Server — offline-first, macro-first workflow platform.',
        '',
        'Core routing & safety rules (from bundled dmstudio skill):',
        '1. Ground in workspace & schemas: inspect local files first and verify command names/parameters '
        'via search_commands and get_command_schema before authoring.',
        '2. Route workflow mode via assess_workflow_mode:',
        '   - Pure .mac (default for standard file-based Studio RM workflows): offline, native Studio RM, zero Python dependency. '
        'Author with build_macro and validate with lint_macro.',
        '   - Hybrid (.mac + Python, offline): when Excel/JSON/SQL/charts/pandas/OS globbing or >=5 repeated blocks apply.',
        '   - Pure Python/COM (.ipynb via create_jupyter_workflow / run_and_diagnose_notebook): only when live COM / active-project '
        'manipulation or mid-run Python branching is required.',
        '   - Interactive GUI commands (intext, dmedit, plot*): isolate as manual Studio RM steps.',
        '3. Deterministic lint gate: never deliver an unlinted .mac file; fix all errors until lint_macro / build_macro reports error_count == 0.',
    ]
    if has_readiness:
        lines.append(
            '4. Progressive disclosure: read resource://dmstudio/skill (or invoke prompt dmstudio-workflow) for full workflow rules, '
            f'and read resource://dmstudio/references/{{topic}} ({topics_csv}) only for the active branch.'
        )
    return '\n'.join(lines)


def _copy_skill_tree(source_dir: str, dest_dir: str) -> List[str]:
    '''Copy SKILL.md and references/*.md from source_dir into dest_dir safely.'''
    copied: List[str] = []
    os.makedirs(dest_dir, exist_ok=True)
    refs_dst = os.path.join(dest_dir, 'references')
    os.makedirs(refs_dst, exist_ok=True)

    rel_files = ['SKILL.md'] + [os.path.join('references', f'{topic}.md') for topic in REFERENCE_TOPICS]
    for rel in rel_files:
        src = os.path.join(source_dir, rel)
        dst = os.path.join(dest_dir, rel)
        if not os.path.isfile(src):
            raise FileNotFoundError(f'Required skill file missing from source: {src}')
        if os.path.normcase(os.path.abspath(src)) != os.path.normcase(os.path.abspath(dst)):
            shutil.copy2(src, dst)
        copied.append(os.path.abspath(dst))

    return copied


def install_skill(
    target: str = 'antigravity',
    target_dir: Optional[str] = None,
    global_install: bool = False,
    package_dir: Optional[str] = None,
) -> Dict[str, Any]:
    '''
    Install the canonical ``dmstudio`` Agent Skill (``SKILL.md`` and 4 reference docs)
    for Antigravity, Claude Code, Cursor, or all supported targets.

    Parameters:
    -----------
    target: str
        Target harness: ``'antigravity'`` (default, ``.agents/skills/dmstudio``),
        ``'claude'`` (``.claude/skills/dmstudio``), ``'cursor'``
        (``.cursor/skills/dmstudio``), or ``'all'``.
    target_dir: str, optional
        Base project directory (defaults to current working directory).
    global_install: bool
        When True, install under the user's home directory (``~``) instead of ``target_dir``.
    '''
    norm = (target or '').strip().lower()
    if norm == 'all':
        targets = ('antigravity', 'claude', 'cursor')
    elif norm in _TARGET_ALIASES:
        targets = (_TARGET_ALIASES[norm],)
    else:
        supported = ', '.join(('antigravity', 'claude', 'cursor', 'all'))
        raise ValueError(f'Unsupported skill target {target!r}. Expected one of: {supported}.')

    if global_install:
        base_dir = os.path.abspath(os.path.expanduser('~'))
    else:
        base_dir = os.path.abspath(target_dir) if target_dir else os.path.abspath(os.getcwd())

    source_dir = get_skill_source_dir(package_dir=package_dir)

    installations: List[Dict[str, Any]] = []
    for t in targets:
        dest_dir = os.path.join(base_dir, _TARGET_SUBDIRS[t])
        copied_files = _copy_skill_tree(source_dir, dest_dir)
        installations.append({
            'target': t,
            'skill_dir': os.path.abspath(dest_dir),
            'skill_md': os.path.abspath(os.path.join(dest_dir, 'SKILL.md')),
            'files': copied_files,
        })

    if norm == 'all':
        return {
            'target': 'all',
            'installations': installations,
            'skill_dir': installations[0]['skill_dir'],
            'skill_md': installations[0]['skill_md'],
            'files': [f for item in installations for f in item['files']],
        }
    return installations[0]


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog='python -m dmstudio.skill',
        description='Install or inspect the unified dmstudio Agent Skill.',
    )
    parser.add_argument(
        '--install',
        action='store_true',
        help='Install the dmstudio skill (SKILL.md + references/) into the target directory.',
    )
    parser.add_argument(
        '--target',
        default='antigravity',
        choices=('antigravity', 'agents', 'project', 'claude', 'claude-code', 'cursor', 'all'),
        help='Target AI harness directory convention (default: antigravity -> .agents/skills/dmstudio).',
    )
    parser.add_argument(
        '--target-dir',
        default=None,
        help='Project root directory for local skill installation (defaults to cwd).',
    )
    parser.add_argument(
        '--global',
        dest='global_install',
        action='store_true',
        help='Install into the user home directory instead of a project directory.',
    )
    parser.add_argument(
        '--show',
        action='store_true',
        help='Print the resolved canonical skill source directory and exit.',
    )

    args = parser.parse_args(argv)

    if args.show:
        print(get_skill_source_dir())
        return 0

    if not args.install:
        parser.print_help()
        return 0

    try:
        res = install_skill(
            target=args.target,
            target_dir=args.target_dir,
            global_install=args.global_install,
        )
        if res['target'] == 'all':
            for item in res['installations']:
                print(f"Installed dmstudio skill ({item['target']}) to: {item['skill_dir']}")
        else:
            print(f"Installed dmstudio skill ({res['target']}) to: {res['skill_dir']}")
        return 0
    except Exception as e:
        print(f'Error: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
