'''
tests/test_bootstrap.py
-----------------------

Offline unit tests for dmstudio.bootstrap.download_tutorials(..., include=...)
and verification of synthetic tutorials under tutorials/macros/ (PRD #22 / #30).
'''

import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile


_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_MACROS_TUTORIAL_DIR = os.path.join(_PROJECT_ROOT, 'tutorials', 'macros')


def _build_synthetic_repo_zip_bytes(top_dir: str = 'dmstudio-rm-master') -> bytes:
    '''Create an in-memory GitHub-style repo archive containing tutorials/* entries.'''
    buf = io.BytesIO()
    entries = {
        f'{top_dir}/README.md': b'# Repo README\n',
        f'{top_dir}/tutorials/macros/README.md': b'# Synthetic Macro Tutorials\n',
        f'{top_dir}/tutorials/macros/01_pure_drillhole_prep.mac': b'!START dh_prep\n!END\n',
        f'{top_dir}/tutorials/macros/02_hybrid_cutoff_sweep.py': b'# hybrid\n',
        f'{top_dir}/tutorials/collections/copy_example.ipynb': b'{"cells": []}\n',
        f'{top_dir}/tutorials/workflows/grade_estimation/Grade_Estimation_Examples.ipynb': b'{"cells": []}\n',
        f'{top_dir}/tutorials/test_sandbox/Project.rmproj': b'PROJECT',
        f'{top_dir}/tutorials/Database/DMTutorials/Data/VBOP/Datamine/_vb_collars.dmx': b'DMX',
    }
    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f'{top_dir}/tutorials/', b'')
        zf.writestr(f'{top_dir}/tutorials/macros/', b'')
        zf.writestr(f'{top_dir}/tutorials/collections/', b'')
        for arcname, payload in entries.items():
            zf.writestr(arcname, payload)
    return buf.getvalue()


class TestDownloadTutorialsFilter(unittest.TestCase):
    '''Tests for dmstudio.bootstrap.download_tutorials(target_dir, include=...).'''

    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        self.zip_bytes = _build_synthetic_repo_zip_bytes()

    def tearDown(self):
        if os.path.exists(self.tmp_dir):
            shutil.rmtree(self.tmp_dir)

    def _fake_urlretrieve(self, url, filename):
        with open(filename, 'wb') as fh:
            fh.write(self.zip_bytes)
        return filename, None

    def test_invalid_include_raises_value_error_without_network_call(self):
        from dmstudio import download_tutorials

        for bad_include in ('unknown', '', None, 123):
            with self.subTest(include=bad_include):
                with mock.patch('dmstudio.bootstrap.urllib.request.urlretrieve') as mock_dl:
                    with self.assertRaises(ValueError):
                        download_tutorials(self.tmp_dir, include=bad_include)
                    mock_dl.assert_not_called()

    def test_include_all_default_extracts_macros_and_notebooks(self):
        from dmstudio import download_tutorials

        out_root = os.path.join(self.tmp_dir, 'all_out')
        with mock.patch('dmstudio.bootstrap.urllib.request.urlretrieve', side_effect=self._fake_urlretrieve):
            download_tutorials(out_root)

        tut_dir = os.path.join(out_root, 'tutorials')
        self.assertTrue(os.path.isfile(os.path.join(tut_dir, 'macros', '01_pure_drillhole_prep.mac')))
        self.assertTrue(os.path.isfile(os.path.join(tut_dir, 'collections', 'copy_example.ipynb')))
        self.assertTrue(
            os.path.isfile(os.path.join(tut_dir, 'workflows', 'grade_estimation', 'Grade_Estimation_Examples.ipynb'))
        )
        self.assertTrue(os.path.isfile(os.path.join(tut_dir, 'test_sandbox', 'Project.rmproj')))
        self.assertTrue(
            os.path.isfile(os.path.join(tut_dir, 'Database', 'DMTutorials', 'Data', 'VBOP', 'Datamine', '_vb_collars.dmx'))
        )
        self.assertFalse(os.path.exists(os.path.join(out_root, 'README.md')))

    def test_include_macros_extracts_only_macros_folder(self):
        from dmstudio.bootstrap import download_tutorials

        out_root = os.path.join(self.tmp_dir, 'macros_out')
        with mock.patch('dmstudio.bootstrap.urllib.request.urlretrieve', side_effect=self._fake_urlretrieve):
            download_tutorials(out_root, include='macros')

        tut_dir = os.path.join(out_root, 'tutorials')
        self.assertTrue(os.path.isfile(os.path.join(tut_dir, 'macros', 'README.md')))
        self.assertTrue(os.path.isfile(os.path.join(tut_dir, 'macros', '01_pure_drillhole_prep.mac')))
        self.assertTrue(os.path.isfile(os.path.join(tut_dir, 'macros', '02_hybrid_cutoff_sweep.py')))
        self.assertFalse(os.path.exists(os.path.join(tut_dir, 'collections')))
        self.assertFalse(os.path.exists(os.path.join(tut_dir, 'workflows')))
        self.assertFalse(os.path.exists(os.path.join(tut_dir, 'test_sandbox')))
        self.assertFalse(os.path.exists(os.path.join(tut_dir, 'Database')))

    def test_include_notebooks_extracts_com_tutorials_without_macros(self):
        from dmstudio.bootstrap import download_tutorials

        out_root = os.path.join(self.tmp_dir, 'notebooks_out')
        with mock.patch('dmstudio.bootstrap.urllib.request.urlretrieve', side_effect=self._fake_urlretrieve):
            download_tutorials(out_root, include='notebooks')

        tut_dir = os.path.join(out_root, 'tutorials')
        self.assertFalse(os.path.exists(os.path.join(tut_dir, 'macros')))
        self.assertTrue(os.path.isfile(os.path.join(tut_dir, 'collections', 'copy_example.ipynb')))
        self.assertTrue(
            os.path.isfile(os.path.join(tut_dir, 'workflows', 'grade_estimation', 'Grade_Estimation_Examples.ipynb'))
        )
        self.assertTrue(os.path.isfile(os.path.join(tut_dir, 'test_sandbox', 'Project.rmproj')))
        self.assertTrue(
            os.path.isfile(os.path.join(tut_dir, 'Database', 'DMTutorials', 'Data', 'VBOP', 'Datamine', '_vb_collars.dmx'))
        )


class TestSyntheticMacroTutorials(unittest.TestCase):
    '''Verify tutorials/macros/ examples lint cleanly, run offline, and pass privacy hygiene.'''

    def test_macro_tutorials_folder_and_required_examples_exist(self):
        self.assertTrue(os.path.isdir(_MACROS_TUTORIAL_DIR), f'Missing {_MACROS_TUTORIAL_DIR}')
        expected = (
            'README.md',
            '01_pure_drillhole_prep.mac',
            '02_hybrid_cutoff_sweep.py',
            '02_hybrid_cutoff_sweep.mac',
            '03_parse_lint_convert.py',
        )
        for fname in expected:
            path = os.path.join(_MACROS_TUTORIAL_DIR, fname)
            self.assertTrue(os.path.isfile(path), f'Missing synthetic tutorial file: {path}')

    def test_all_mac_tutorials_lint_with_zero_errors(self):
        from dmstudio.macro import lint_macro_file

        mac_files = sorted(
            os.path.join(_MACROS_TUTORIAL_DIR, f)
            for f in os.listdir(_MACROS_TUTORIAL_DIR)
            if f.lower().endswith('.mac')
        )
        self.assertGreaterEqual(len(mac_files), 2)
        for mac_path in mac_files:
            with self.subTest(file=os.path.basename(mac_path)):
                report = lint_macro_file(mac_path)
                self.assertTrue(report.is_valid, f'{mac_path} lint errors: {report.errors}')
                self.assertEqual(report.error_count, 0)

    def test_all_tutorial_files_pass_privacy_and_path_hygiene(self):
        drive_path_re = re.compile(r'(?<![A-Za-z0-9_])[A-Za-z]:[/\\]')
        unc_path_re = re.compile(r'\\\\[A-Za-z0-9_.-]+')

        files = sorted(
            os.path.join(_MACROS_TUTORIAL_DIR, f)
            for f in os.listdir(_MACROS_TUTORIAL_DIR)
            if os.path.isfile(os.path.join(_MACROS_TUTORIAL_DIR, f))
        )
        self.assertGreater(len(files), 0)
        for fpath in files:
            with self.subTest(file=os.path.basename(fpath)):
                with open(fpath, 'r', encoding='utf-8') as fh:
                    content = fh.read()
                self.assertIsNone(
                    drive_path_re.search(content),
                    f'Found Windows drive path in {fpath}',
                )
                self.assertIsNone(
                    unc_path_re.search(content),
                    f'Found UNC/NAS path in {fpath}',
                )

    def test_hybrid_and_convert_tutorials_run_offline_end_to_end(self):
        import ast
        import json
        import nbformat
        from dmstudio.macro import lint_macro_file

        tmp_dir = tempfile.mkdtemp()
        try:
            env = os.environ.copy()
            env['PYTHONPATH'] = _PROJECT_ROOT

            hybrid_script = os.path.join(_MACROS_TUTORIAL_DIR, '02_hybrid_cutoff_sweep.py')
            proc_hybrid = subprocess.run(
                [sys.executable, hybrid_script, '--output-dir', tmp_dir],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                proc_hybrid.returncode,
                0,
                f'Hybrid tutorial failed:\nSTDOUT:\n{proc_hybrid.stdout}\nSTDERR:\n{proc_hybrid.stderr}',
            )
            generated_mac = os.path.join(tmp_dir, '02_hybrid_cutoff_sweep.mac')
            self.assertTrue(os.path.isfile(generated_mac))
            self.assertEqual(lint_macro_file(generated_mac).error_count, 0)
            self.assertIn('Stage 1', proc_hybrid.stdout)
            self.assertIn('Stage 2', proc_hybrid.stdout)
            self.assertIn('Stage 3', proc_hybrid.stdout)

            convert_script = os.path.join(_MACROS_TUTORIAL_DIR, '03_parse_lint_convert.py')
            proc_conv = subprocess.run(
                [sys.executable, convert_script, '--output-dir', tmp_dir],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                proc_conv.returncode,
                0,
                f'Convert tutorial failed:\nSTDOUT:\n{proc_conv.stdout}\nSTDERR:\n{proc_conv.stderr}',
            )
            py_out = os.path.join(tmp_dir, '01_pure_drillhole_prep_converted.py')
            nb_out = os.path.join(tmp_dir, '01_pure_drillhole_prep_converted.ipynb')
            self.assertTrue(os.path.isfile(py_out))
            self.assertTrue(os.path.isfile(nb_out))

            with open(py_out, 'r', encoding='utf-8') as fh:
                ast.parse(fh.read())
            with open(nb_out, 'r', encoding='utf-8') as fh:
                nbformat.validate(nbformat.from_dict(json.load(fh)))
        finally:
            if os.path.exists(tmp_dir):
                shutil.rmtree(tmp_dir)


if __name__ == '__main__':
    unittest.main()
