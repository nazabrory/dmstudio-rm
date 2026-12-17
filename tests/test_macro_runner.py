import os
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch


_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestMacroRunner(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_lint_error_fails_fast_without_spawning_subprocess(self):
        from dmstudio.macro.runner import MacroRunResult, run_and_diagnose_macro

        bad_mac = "!START bad\n!LOCVAR $X=1\n!END\n"
        with patch('subprocess.run') as mock_subproc:
            res = run_and_diagnose_macro(
                macro_text=bad_mac,
                lint_first=True,
                sandbox_dir=self.temp_dir,
            )

        mock_subproc.assert_not_called()
        self.assertIsInstance(res, MacroRunResult)
        self.assertFalse(res.success)
        self.assertEqual(res.stage, 'lint')
        self.assertEqual(res.error_type, 'LINT_ERROR')
        self.assertEqual(res.macro_name, 'bad')
        self.assertGreater(len(res.lint_diagnostics), 0)
        self.assertTrue(any(d['code'] == 'MYTH_DIRECTIVE' for d in res.lint_diagnostics))
        self.assertEqual(res.noxrun_log_delta, '')
        self.assertEqual(res.xrun_log_delta, '')

    def test_preflight_validation_errors(self):
        from dmstudio.macro.runner import run_and_diagnose_macro

        res_missing = run_and_diagnose_macro(file_path=os.path.join(self.temp_dir, "missing.mac"))
        self.assertFalse(res_missing.success)
        self.assertEqual(res_missing.stage, 'preflight')
        self.assertEqual(res_missing.error_type, 'FILE_NOT_FOUND')

        res_neither = run_and_diagnose_macro()
        self.assertFalse(res_neither.success)
        self.assertEqual(res_neither.error_type, 'INVALID_INPUT')

        res_both = run_and_diagnose_macro(
            file_path=os.path.join(self.temp_dir, "a.mac"),
            macro_text="!START a\n!END\n",
        )
        self.assertFalse(res_both.success)
        self.assertEqual(res_both.error_type, 'INVALID_INPUT')

        res_bad_mode = run_and_diagnose_macro(
            macro_text="!START a\n!END\n",
            mode="invalid_mode",
        )
        self.assertFalse(res_bad_mode.success)
        self.assertEqual(res_bad_mode.error_type, 'INVALID_INPUT')

        res_unknown_macro = run_and_diagnose_macro(
            macro_text="!START alpha\n!END\n",
            macro_name="beta",
        )
        self.assertFalse(res_unknown_macro.success)
        self.assertEqual(res_unknown_macro.error_type, 'INVALID_INPUT')
        self.assertIn("beta", res_unknown_macro.summary)

    def test_short_path_staging_and_finally_cleanup(self):
        from dmstudio.macro.runner import (
            JSON_END_SENTINEL,
            JSON_START_SENTINEL,
            SYSFILE_MAX_CHARS,
            run_and_diagnose_macro,
        )

        # Create a source .mac file under a >60-char path with spaces
        long_dir = os.path.join(
            self.temp_dir,
            "very long directory name exceeding fifty six chars limit for sysfile",
        )
        os.makedirs(long_dir, exist_ok=True)
        src_mac = os.path.join(long_dir, "my long macro file with spaces.mac")
        macro_body = "!START demo\n!COPY &IN(t_collars),&OUT(t_out)\n!END\n"
        with open(src_mac, "w", encoding="utf-8") as fh:
            fh.write(macro_body)

        sandbox = os.path.join(self.temp_dir, "sandbox")
        os.makedirs(sandbox, exist_ok=True)

        observed_staged = []

        def fake_subprocess_run(cmd, **kwargs):
            staged_files = [f for f in os.listdir(sandbox) if f.endswith(".mac")]
            self.assertEqual(len(staged_files), 1, f"Expected 1 staged .mac file, got {staged_files}")
            staged_name = staged_files[0]
            self.assertLessEqual(len(staged_name), SYSFILE_MAX_CHARS)
            self.assertTrue(staged_name.isascii())
            self.assertNotIn(" ", staged_name)
            with open(os.path.join(sandbox, staged_name), "r", encoding="utf-8") as sf:
                self.assertEqual(sf.read(), macro_body)
            observed_staged.append(staged_name)
            payload = {
                "success": True,
                "stage": "xrun",
                "macro_name": "demo",
                "noxrun_log_delta": ">>> NOXRUN Complete <<<",
                "xrun_log_delta": ">>> XRUN Complete <<<",
                "dm_errors": [],
                "dm_warnings": [],
                "error_type": None,
                "summary": "Macro 'demo' executed cleanly.",
            }
            return subprocess.CompletedProcess(
                args=cmd,
                returncode=0,
                stdout=f"{JSON_START_SENTINEL}\n{__import__('json').dumps(payload)}\n{JSON_END_SENTINEL}\n",
                stderr="",
            )

        with patch("subprocess.run", side_effect=fake_subprocess_run):
            res = run_and_diagnose_macro(
                file_path=src_mac,
                sandbox_dir=sandbox,
            )

        self.assertTrue(res.success)
        self.assertEqual(len(observed_staged), 1)
        # Staged file must be removed in finally
        self.assertEqual([f for f in os.listdir(sandbox) if f.endswith(".mac")], [])

        # Also verify finally cleanup on TimeoutExpired
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd=["python"], timeout=2)):
            res_timeout = run_and_diagnose_macro(
                file_path=src_mac,
                timeout=2,
                sandbox_dir=sandbox,
            )

        self.assertFalse(res_timeout.success)
        self.assertEqual(res_timeout.error_type, "TIMEOUT")
        self.assertEqual([f for f in os.listdir(sandbox) if f.endswith(".mac")], [])

    def test_nested_run_or_xrun_auto_skips_noxrun_with_note(self):
        import json
        from dmstudio.macro.runner import (
            JSON_END_SENTINEL,
            JSON_START_SENTINEL,
            run_and_diagnose_macro,
        )

        nested_xrun_mac = (
            "!START main_mac\n"
            "!XRUN sub_mac\n"
            "SYSFILE>sub_lib.mac\n"
            "!END\n"
        )
        observed_cmds = []

        def fake_subproc(cmd, **kwargs):
            observed_cmds.append(cmd)
            payload = {
                "success": True,
                "stage": "xrun",
                "macro_name": "main_mac",
                "noxrun_log_delta": "",
                "xrun_log_delta": ">>> XRUN Complete <<<",
                "dm_errors": [],
                "dm_warnings": [],
                "error_type": None,
                "summary": "Executed !XRUN for 'main_mac'.",
            }
            return subprocess.CompletedProcess(
                args=cmd,
                returncode=0,
                stdout=f"{JSON_START_SENTINEL}\n{json.dumps(payload)}\n{JSON_END_SENTINEL}\n",
                stderr="",
            )

        with patch("subprocess.run", side_effect=fake_subproc):
            res_both = run_and_diagnose_macro(
                macro_text=nested_xrun_mac,
                mode="both",
                sandbox_dir=self.temp_dir,
            )

        self.assertTrue(res_both.success)
        self.assertEqual(len(observed_cmds), 1)
        mode_idx = observed_cmds[0].index("--mode")
        self.assertEqual(observed_cmds[0][mode_idx + 1], "xrun")
        self.assertEqual(res_both.noxrun_log_delta, "")
        self.assertIn("NOXRUN", res_both.summary)
        self.assertIn("nested", res_both.summary.lower())

        # Nested !RUN inside !IF block with mode='noxrun' skips without spawning COM
        nested_run_mac = (
            "!START parent_m\n"
            "!LET $FLAG#=1\n"
            "!IF $FLAG#=1, THEN\n"
            "!RUN child_m\n"
            "!ENDIF\n"
            "!END\n"
        )
        with patch("subprocess.run") as mock_subproc:
            res_noxrun = run_and_diagnose_macro(
                macro_text=nested_run_mac,
                mode="noxrun",
                sandbox_dir=self.temp_dir,
            )

        mock_subproc.assert_not_called()
        self.assertTrue(res_noxrun.success)
        self.assertEqual(res_noxrun.stage, "noxrun")
        self.assertEqual(res_noxrun.noxrun_log_delta, "")
        self.assertIn("NOXRUN", res_noxrun.summary)
        self.assertIn("nested", res_noxrun.summary.lower())

    def test_worker_synthetic_command_log_delta_classification(self):
        from unittest.mock import MagicMock
        from dmstudio.macro.runner import _execute_macro_worker

        log_path = os.path.join(self.temp_dir, "Command.log")
        with open(log_path, "w", encoding="utf-8") as fh:
            fh.write("15/12/2026 09:59:00 : Prior session log\n")

        staged_file = os.path.join(self.temp_dir, "dm_test1234.mac")
        with open(staged_file, "w", encoding="utf-8") as fh:
            fh.write("!START demo\n!COPY &IN(t_collars),&OUT(t_out)\n!END\n")

        # Scenario 1: mode='both' succeeds on both NOXRUN and XRUN
        calls = []

        class FakeScript:
            ActiveProject = None

            def Parsecommand(self, command):
                calls.append(command)
                with open(log_path, "a", encoding="utf-8") as lf:
                    if command.startswith("noxrun "):
                        lf.write("15/12/2026 10:00:00 : >>> NOXRUN   Complete <<<\n")
                    else:
                        lf.write("15/12/2026 10:00:01 : >>> WARNING: MINOR NOTICE <<<\n")
                        lf.write("15/12/2026 10:00:02 : >>> COPY     Complete <<<\n")

        import dmstudio

        def _patch_fake_init(fake_app):
            fake_init = types.ModuleType("dmstudio.initialize")
            fake_init.studio = lambda *args, **kwargs: fake_app
            return patch.dict(sys.modules, {"dmstudio.initialize": fake_init}), patch.dict(
                dmstudio.__dict__, {"initialize": fake_init}
            )

        p_sys, p_pkg = _patch_fake_init(FakeScript())
        with p_sys, p_pkg:
            res_ok = _execute_macro_worker(
                staged_name="dm_test1234.mac",
                macro_name="demo",
                mode="both",
                staged_path=staged_file,
                custom_log_path=log_path,
            )

        self.assertEqual(calls, ["noxrun dm_test1234.mac demo", "xrun dm_test1234.mac demo"])
        self.assertTrue(res_ok["success"])
        self.assertEqual(res_ok["stage"], "xrun")
        self.assertIn("NOXRUN   Complete", res_ok["noxrun_log_delta"])
        self.assertIn("COPY     Complete", res_ok["xrun_log_delta"])
        self.assertEqual(res_ok["dm_errors"], [])
        self.assertEqual(len(res_ok["dm_warnings"]), 1)

        # Scenario 2: NOXRUN fails with ERR 72 -> halts before XRUN
        calls_err72 = []

        class FakeFailNoxrun:
            ActiveProject = None

            def Parsecommand(self, command):
                calls_err72.append(command)
                with open(log_path, "a", encoding="utf-8") as lf:
                    lf.write("15/12/2026 10:01:00 : >>>  MACRO NAME NOT FOUND <<<\n")
                    lf.write("15/12/2026 10:01:00 : >>>  ERR 72 <<< ( 0) IN RUN\n")

        p_sys, p_pkg = _patch_fake_init(FakeFailNoxrun())
        with p_sys, p_pkg:
            res_nox_fail = _execute_macro_worker(
                staged_name="dm_test1234.mac",
                macro_name="demo",
                mode="both",
                staged_path=staged_file,
                custom_log_path=log_path,
            )

        self.assertEqual(calls_err72, ["noxrun dm_test1234.mac demo"])
        self.assertFalse(res_nox_fail["success"])
        self.assertEqual(res_nox_fail["stage"], "noxrun")
        self.assertEqual(res_nox_fail["error_type"], "DATAMINE_ERROR")
        self.assertTrue(any("ERR 72" in e for e in res_nox_fail["dm_errors"]))
        self.assertEqual(res_nox_fail["xrun_log_delta"], "")

        # Scenario 3: NOXRUN passes, XRUN fails with ERR 75 / MACRO ABORTED
        class FakeFailXrun:
            ActiveProject = None

            def Parsecommand(self, command):
                with open(log_path, "a", encoding="utf-8") as lf:
                    if command.startswith("noxrun "):
                        lf.write("15/12/2026 10:02:00 : >>> NOXRUN   Complete <<<\n")
                    else:
                        lf.write("15/12/2026 10:02:01 : >>>  ERR 75 <<< ( 3) IN MACGET\n")
                        lf.write("15/12/2026 10:02:01 : MACRO ABORTED\n")

        p_sys, p_pkg = _patch_fake_init(FakeFailXrun())
        with p_sys, p_pkg:
            res_x_fail = _execute_macro_worker(
                staged_name="dm_test1234.mac",
                macro_name="demo",
                mode="both",
                staged_path=staged_file,
                custom_log_path=log_path,
            )

        self.assertFalse(res_x_fail["success"])
        self.assertEqual(res_x_fail["stage"], "xrun")
        self.assertEqual(res_x_fail["error_type"], "DATAMINE_ERROR")
        self.assertTrue(any("ERR 75" in e for e in res_x_fail["dm_errors"]))
        self.assertTrue(any("MACRO ABORTED" in e for e in res_x_fail["dm_errors"]))

    def test_real_subprocess_sentinel_roundtrip_and_zero_com_import(self):
        # 1. Zero-COM import isolation on dmstudio, dmstudio.macro, dmstudio.macro.runner
        env = os.environ.copy()
        env["PYTHONPATH"] = _PROJECT_ROOT
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "import sys, dmstudio, dmstudio.macro, dmstudio.macro.runner; "
                    "assert 'win32com' not in sys.modules, 'win32com imported'; "
                    "assert 'dmstudio.initialize' not in sys.modules, 'initialize imported'"
                ),
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)

        # 2. Real out-of-process invocation with an injected mock initialize module
        #    verifies full JSON sentinel parsing & Command.log delta classification end-to-end
        fake_pkg_dir = os.path.join(self.temp_dir, "fake_site")
        os.makedirs(fake_pkg_dir, exist_ok=True)
        custom_log = os.path.join(self.temp_dir, "subproc_Command.log")
        with open(custom_log, "w", encoding="utf-8") as fh:
            fh.write("Initial line\n")

        sitecustomize = os.path.join(fake_pkg_dir, "sitecustomize.py")
        with open(sitecustomize, "w", encoding="utf-8") as fh:
            fh.write(
                "import sys, types\n"
                f"LOG_PATH = {custom_log!r}\n"
                "class _FakeApp:\n"
                "    ActiveProject = None\n"
                "    def Parsecommand(self, cmd):\n"
                "        with open(LOG_PATH, 'a', encoding='utf-8') as f:\n"
                "            if cmd.startswith('noxrun '):\n"
                "                f.write('15/12/2026 11:00:00 : >>> NOXRUN Complete <<<\\n')\n"
                "            else:\n"
                "                f.write('15/12/2026 11:00:01 : >>> XRUN Complete <<<\\n')\n"
                "fake_init = types.ModuleType('dmstudio.initialize')\n"
                "fake_init.studio = lambda *a, **kw: _FakeApp()\n"
                "sys.modules['dmstudio.initialize'] = fake_init\n"
            )

        from dmstudio.macro.runner import run_and_diagnose_macro

        with patch.dict(os.environ, {"PYTHONPATH": fake_pkg_dir}):
            res = run_and_diagnose_macro(
                macro_text="!START demo\n!COPY &IN(t_collars),&OUT(t_out)\n!END\n",
                mode="both",
                sandbox_dir=self.temp_dir,
                custom_log_path=custom_log,
                timeout=30,
            )

        self.assertTrue(res.success, msg=res.summary)
        self.assertEqual(res.stage, "xrun")
        self.assertIn("NOXRUN Complete", res.noxrun_log_delta)
        self.assertIn("XRUN Complete", res.xrun_log_delta)
        self.assertEqual([f for f in os.listdir(self.temp_dir) if f.endswith(".mac")], [])


if __name__ == '__main__':
    unittest.main()
