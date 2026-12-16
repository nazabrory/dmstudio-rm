'''
tests/test_sandbox_macro.py
---------------------------

Tier 2 live sandbox smoke tests for headless classic Datamine (.mac) execution
via run_and_diagnose_macro() against tutorials/test_sandbox/Project.rmproj.

Requires a running Datamine Studio RM instance attached via COM ROT with
tutorials/test_sandbox/Project.rmproj active. Gracefully calls skipTest() when
Studio RM or the test sandbox is unavailable.
'''

import os
import sys
import unittest

# Ensure project root is on sys.path
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from dmstudio import dm_io, initialize, sandbox
from dmstudio.macro import MacroBuilder, MacroLibrary, run_and_diagnose_macro


_GENERATED_TABLES = (
    't_mac_cp',
    't_mac_sr',
    't_mac_if',
    't_mac_ex',
    't_mac_l1',
    't_mac_l2',
)


def _best_effort_remove(path: str) -> None:
    '''Remove path if it exists, tolerating WinError 32 file locks from Studio RM.'''
    if not os.path.exists(path):
        return
    try:
        os.remove(path)
    except (PermissionError, OSError) as exc:
        if getattr(exc, 'winerror', None) == 32 or isinstance(exc, PermissionError):
            return
        return


def _resolve_output_table(sandbox_dir: str, table_stem: str) -> str:
    for ext in ('.dmx', '.dm'):
        candidate = os.path.join(sandbox_dir, f'{table_stem}{ext}')
        if os.path.exists(candidate):
            return candidate
    raise AssertionError(f'Expected Datamine output table {table_stem}.dm/.dmx in {sandbox_dir}')


class TestSandboxMacro(unittest.TestCase):
    '''Tier 2 live Studio RM sandbox smoke tests for run_and_diagnose_macro.'''

    @classmethod
    def setUpClass(cls):
        cls.sandbox_dir = os.path.join(_PROJECT_ROOT, 'tutorials', 'test_sandbox')
        cls.proj_file = os.path.join(cls.sandbox_dir, 'Project.rmproj')
        cls.has_sandbox = False
        cls.skip_reason = ''

        if not os.path.isfile(cls.proj_file):
            cls.skip_reason = f'Test sandbox project not found at {cls.proj_file}.'
            return

        try:
            oScript = initialize.studio('StudioRM', attach_only=True)
        except Exception as exc:
            cls.skip_reason = f'Datamine Studio RM COM session unavailable: {exc}'
            return

        active_proj = getattr(oScript, 'ActiveProject', None) if oScript else None
        if active_proj is None:
            cls.skip_reason = 'No active project open in Studio RM; open tutorials/test_sandbox/Project.rmproj.'
            return

        proj_folder = getattr(active_proj, 'Folder', None) or getattr(active_proj, 'Directory', None)
        if not proj_folder or os.path.normcase(os.path.abspath(proj_folder)) != os.path.normcase(
            os.path.abspath(cls.sandbox_dir)
        ):
            cls.skip_reason = (
                f'Active Studio RM project ({proj_folder}) is not tutorials/test_sandbox; '
                'skipping live sandbox macro tests.'
            )
            return

        sandbox.copy_database_files(['_vb_collars.dmx', '_vb_assays.dmx'], target_dir=cls.sandbox_dir)
        cls.has_sandbox = True

    def setUp(self):
        if not self.has_sandbox:
            self.skipTest(self.skip_reason or 'Studio RM test sandbox unavailable.')
        self._cleanup_outputs()

    def tearDown(self):
        if self.has_sandbox:
            self._cleanup_outputs()

    def _cleanup_outputs(self):
        for stem in _GENERATED_TABLES:
            for ext in ('.dmx', '.dm'):
                _best_effort_remove(os.path.join(self.sandbox_dir, f'{stem}{ext}'))

    def test_copy_and_mgsort_verified_via_dm_io(self):
        mb = MacroBuilder('copysort', description='Copy collars and sort by BHID')
        mb.cmd.copy(in_i='t_collars', out_o='t_mac_cp')
        mb.cmd.mgsort(in_i='t_mac_cp', out_o='t_mac_sr', keys_f=['BHID'])

        res = run_and_diagnose_macro(
            macro_text=mb.render(),
            sandbox_dir=self.sandbox_dir,
            timeout=120,
        )
        self.assertTrue(res.success, msg=f'{res.error_type}: {res.summary}\n{res.xrun_log_delta}')

        df_in = dm_io.read_datamine(os.path.join(self.sandbox_dir, 't_collars.dmx'))
        out_path = _resolve_output_table(self.sandbox_dir, 't_mac_sr')
        df_out = dm_io.read_datamine(out_path)
        self.assertEqual(len(df_out), len(df_in))
        bhids = [str(v).strip() for v in df_out['BHID']]
        self.assertEqual(bhids, sorted(bhids))

    def test_let_and_if_block(self):
        mb = MacroBuilder('letif', description='Conditional copy via !LET and !IF')
        flag = mb.let('DO_CP', 1)
        with mb.if_(f'{flag}=1'):
            mb.cmd.copy(in_i='t_collars', out_o='t_mac_if')
        with mb.else_():
            mb.echo('Skipped copy')

        res = run_and_diagnose_macro(
            macro_text=mb.render(),
            sandbox_dir=self.sandbox_dir,
            timeout=120,
        )
        self.assertTrue(res.success, msg=f'{res.error_type}: {res.summary}\n{res.xrun_log_delta}')

        df_in = dm_io.read_datamine(os.path.join(self.sandbox_dir, 't_collars.dmx'))
        out_path = _resolve_output_table(self.sandbox_dir, 't_mac_if')
        df_out = dm_io.read_datamine(out_path)
        self.assertEqual(len(df_out), len(df_in))

    def test_extra_inline_stdin_block(self):
        mb = MacroBuilder('extratst', description='Inline !EXTRA grade classification')
        mb.extra(
            in_i='t_assays',
            out_o='t_mac_ex',
            expression=[
                'AU_X2;n = AU * 2.0',
                'CLASS;a8 = "LOW"',
                'if (AU >= 1.0)',
                '  CLASS = "HIGH"',
                'end',
            ],
        )

        res = run_and_diagnose_macro(
            macro_text=mb.render(),
            sandbox_dir=self.sandbox_dir,
            timeout=120,
        )
        self.assertTrue(res.success, msg=f'{res.error_type}: {res.summary}\n{res.xrun_log_delta}')

        out_path = _resolve_output_table(self.sandbox_dir, 't_mac_ex')
        df_out = dm_io.read_datamine(out_path)
        self.assertIn('AU_X2', df_out.columns)
        self.assertIn('CLASS', df_out.columns)
        self.assertGreater(len(df_out), 0)

    def test_multi_macro_library_targeting_named_macro(self):
        lib = MacroLibrary(header_comment='Multi-macro smoke test library')
        m1 = lib.macro('step_one', description='Copy collars')
        m1.cmd.copy(in_i='t_collars', out_o='t_mac_l1')

        m2 = lib.macro('step_two', description='Copy assays')
        m2.cmd.copy(in_i='t_assays', out_o='t_mac_l2')

        res = run_and_diagnose_macro(
            macro_text=lib.render(),
            macro_name='step_two',
            sandbox_dir=self.sandbox_dir,
            timeout=120,
        )
        self.assertTrue(res.success, msg=f'{res.error_type}: {res.summary}\n{res.xrun_log_delta}')
        self.assertEqual(res.macro_name, 'step_two')

        out_path = _resolve_output_table(self.sandbox_dir, 't_mac_l2')
        df_out = dm_io.read_datamine(out_path)
        self.assertGreater(len(df_out), 0)
        self.assertFalse(os.path.exists(os.path.join(self.sandbox_dir, 't_mac_l1.dmx')))
        self.assertFalse(os.path.exists(os.path.join(self.sandbox_dir, 't_mac_l1.dm')))


if __name__ == '__main__':
    unittest.main()
