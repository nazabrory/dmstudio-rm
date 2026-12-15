'''
tests/test_macro_capabilities.py
--------------------------------

Offline unit tests for dmstudio.macro workflow capability routing
and assess_workflow_mode() (PRD #22 / Issue #23).
'''

import os
import subprocess
import sys
import unittest


_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestAssessWorkflowMode(unittest.TestCase):
    '''Tier 1 offline tests for dmstudio.macro.assess_workflow_mode.'''

    def test_standard_file_based_task_routes_to_pure_mac_with_ipynb_alternative(self):
        from dmstudio.macro import assess_workflow_mode

        result = assess_workflow_mode(
            'Sort drillhole collars with mgsort and copy filtered intervals to output',
            commands=['mgsort', 'copy'],
        )

        self.assertEqual(result['recommended_mode'], 'pure_mac')
        self.assertTrue(result['pure_mac_allowed'])
        self.assertEqual(result['soft_triggers'], [])
        self.assertEqual(result['manual_steps'], [])
        self.assertTrue(
            any(alt.get('mode') == 'pure_python_com' for alt in result['alternatives']),
            f"Expected pure_python_com (.ipynb) alternative, got: {result['alternatives']}",
        )
        self.assertTrue(len(result['reasons']) > 0)
        self.assertTrue(len(result['suggested_tools']) > 0)
        self.assertTrue(isinstance(result['guidance'], str) and len(result['guidance']) > 0)

    def test_soft_triggers_warn_and_recommend_hybrid_while_permitting_pure_mac(self):
        from dmstudio.macro import assess_workflow_mode

        cases = [
            ('looping over many pits and cutoffs', {
                'task_description': 'Evaluate grade across 12 pits and multiple cutoffs using tongrad',
                'commands': ['tongrad'],
            }, 'dynamic_iteration'),
            ('multi-domain pivot assembly', {
                'task_description': 'Assemble multi-domain summary tables across 8 ore zones',
                'commands': ['stats', 'tongrad'],
            }, 'multi_domain_pivot_assembly'),
            ('repeated process blocks >= 5', {
                'task_description': 'Run extra and stats for five benches',
                'commands': ['extra', 'stats'],
                'repeated_blocks': 6,
            }, 'repeated_process_blocks'),
        ]

        for label, kwargs, expected_trigger_id in cases:
            with self.subTest(label=label):
                result = assess_workflow_mode(**kwargs)
                self.assertEqual(result['recommended_mode'], 'hybrid')
                self.assertTrue(result['pure_mac_allowed'])
                self.assertTrue(
                    any(t['id'] == expected_trigger_id for t in result['soft_triggers']),
                    f"Expected soft trigger {expected_trigger_id}, got: {result['soft_triggers']}",
                )
                self.assertTrue(
                    any(alt.get('mode') == 'pure_mac' for alt in result['alternatives']),
                    f"Expected pure_mac alternative when pure_mac_allowed=True, got: {result['alternatives']}",
                )
                self.assertIn('pure', result['guidance'].lower())

    def test_soft_trigger_with_require_zero_python_permits_pure_mac_with_warning(self):
        from dmstudio.macro import assess_workflow_mode

        result = assess_workflow_mode(
            'Evaluate block model across 10 pits and 6 cutoffs',
            commands=['modsplit', 'tongrad'],
            require_zero_python=True,
        )

        self.assertEqual(result['recommended_mode'], 'pure_mac')
        self.assertTrue(result['pure_mac_allowed'])
        self.assertGreater(len(result['soft_triggers']), 0)
        self.assertTrue(any('loop' in t['warning'].lower() or 'drift' in t['warning'].lower() for t in result['soft_triggers']))

    def test_hard_offline_triggers_route_to_hybrid_with_mac_limitation_reasons(self):
        from dmstudio.macro import assess_workflow_mode

        cases = [
            ('Excel output', 'Run TONGRAD and export formatted .xlsx Excel workbook'),
            ('JSON/API input', 'Fetch cutoff config from REST API JSON and run extra'),
            ('SQL query', 'Query assay limits from SQL database before compositing'),
            ('Charts', 'Generate matplotlib grade-tonnage chart and dashboard PNG'),
            ('DataFrame pivots', 'Compute pandas DataFrame groupby pivot summary from stats'),
            ('OS globbing', 'Glob all *.dm block model files in the folder dynamically'),
            ('Schema introspection', 'Inspect .dm schema header fields before running EXTRA erase'),
        ]

        for label, description in cases:
            with self.subTest(label=label):
                result = assess_workflow_mode(description, require_zero_python=True)
                self.assertEqual(result['recommended_mode'], 'hybrid')
                self.assertFalse(result['pure_mac_allowed'])
                self.assertGreater(len(result['hard_triggers']), 0)
                self.assertTrue(len(result['reasons']) > 0)

    def test_hard_live_triggers_route_to_pure_python_com(self):
        from dmstudio.macro import assess_workflow_mode

        cases = [
            ('Live COM ActiveProject', 'Add external file via ActiveProject.AddFile over live COM'),
            ('Mid-run branching', 'Inspect intermediate results mid-run in Python and branch COM calls'),
            ('Notebook verification', 'Run and diagnose Jupyter notebook headlessly via run_and_diagnose_notebook'),
        ]

        for label, description in cases:
            with self.subTest(label=label):
                result = assess_workflow_mode(description)
                self.assertEqual(result['recommended_mode'], 'pure_python_com')
                self.assertFalse(result['pure_mac_allowed'])
                self.assertGreater(len(result['hard_triggers']), 0)
                self.assertIn('create_jupyter_workflow', result['suggested_tools'])

    def test_preferred_format_ipynb_honored_for_standard_task(self):
        from dmstudio.macro import assess_workflow_mode

        result = assess_workflow_mode(
            'Copy and sort collars',
            commands=['copy', 'mgsort'],
            preferred_format='ipynb',
        )
        self.assertEqual(result['recommended_mode'], 'pure_python_com')
        self.assertTrue(result['pure_mac_allowed'])
        self.assertTrue(any(alt.get('mode') == 'pure_mac' for alt in result['alternatives']))

    def test_interactive_commands_flagged_as_manual_studio_steps_using_command_registry(self):
        from dmstudio import command_registry
        from dmstudio.macro import assess_workflow_mode

        # Mixed workflow: file-based + interactive command from command_registry
        mixed = assess_workflow_mode(
            'Import points with intext then sort collars',
            commands=['intext', 'mgsort'],
        )
        self.assertEqual(mixed['recommended_mode'], 'pure_mac')
        self.assertEqual(len(mixed['manual_steps']), 1)
        self.assertEqual(mixed['manual_steps'][0]['command'], 'intext')
        self.assertEqual(mixed['manual_steps'][0]['process_type'], 'interactive')
        self.assertIn('manual', mixed['guidance'].lower())

        # Purely interactive request (detected from description via command_registry.INTERACTIVE_COMMANDS)
        only_interactive = assess_workflow_mode(
            'Run dmedit and plotva interactively in Studio RM'
        )
        self.assertEqual(only_interactive['recommended_mode'], 'manual_studio_step')
        self.assertFalse(only_interactive['pure_mac_allowed'])
        flagged_names = {step['command'] for step in only_interactive['manual_steps']}
        self.assertTrue({'dmedit', 'plotva'}.issubset(flagged_names))
        for name in ('dmedit', 'plotva'):
            self.assertIn(name, command_registry.INTERACTIVE_COMMANDS)

    def test_root_reexport_and_hard_limit_metadata(self):
        import dmstudio
        from dmstudio import assess_workflow_mode
        from dmstudio.macro import MAC_HARD_LIMITS, assess_workflow_mode as macro_assess

        self.assertIn('assess_workflow_mode', dmstudio.__all__)
        self.assertIn('macro', dmstudio.__all__)
        self.assertIs(assess_workflow_mode, macro_assess)
        self.assertEqual(MAC_HARD_LIMITS['macro_name_max_chars'], 8)
        self.assertEqual(MAC_HARD_LIMITS['line_max_chars'], 256)
        self.assertEqual(MAC_HARD_LIMITS['sysfile_path_max_chars'], 56)
        self.assertFalse(MAC_HARD_LIMITS['allow_tabs'])
        self.assertIn('!LOCVAR', MAC_HARD_LIMITS['myth_directives'])
        self.assertEqual(MAC_HARD_LIMITS['inline_stdin_terminators']['extra'], 'GO')

    def test_import_dmstudio_macro_has_zero_win32com_in_subprocess(self):
        env = os.environ.copy()
        env['PYTHONPATH'] = _PROJECT_ROOT
        proc = subprocess.run(
            [
                sys.executable,
                '-c',
                (
                    'import sys; '
                    'import dmstudio; '
                    'from dmstudio.macro import assess_workflow_mode; '
                    'res = assess_workflow_mode("Copy collars", commands=["copy"]); '
                    'assert res["recommended_mode"] == "pure_mac"; '
                    'assert "win32com" not in sys.modules, f"win32com leaked: {list(sys.modules)}"'
                ),
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f'Subprocess failed.\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}',
        )


if __name__ == '__main__':
    unittest.main()
