import json
import os
import subprocess
import sys
import tempfile
import unittest


_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

class TestMcpServer(unittest.TestCase):

    def test_read_recent_command_log(self):
        from dmstudio.mcp_server import read_recent_command_log

        res_str = read_recent_command_log(lines=10)
        res = json.loads(res_str)
        self.assertIn("log_path", res)
        # If Command.log exists on this system, content should be present
        if "error" not in res:
            self.assertIn("line_count", res)
            self.assertIn("content", res)

    def test_run_and_diagnose_notebook_missing_file(self):
        from dmstudio.mcp_server import run_and_diagnose_notebook

        res_str = run_and_diagnose_notebook("non_existent_notebook.ipynb")
        res = json.loads(res_str)
        self.assertFalse(res["success"])
        self.assertEqual(res["error_type"], "FILE_NOT_FOUND")

    def test_run_and_diagnose_notebook_success(self):
        from dmstudio.mcp_server import run_and_diagnose_notebook

        temp_dir = tempfile.mkdtemp()
        try:
            nb_data = {
                "cells": [
                    {
                        "cell_type": "code",
                        "execution_count": None,
                        "metadata": {},
                        "outputs": [],
                        "source": ["x = 42\n", "assert x == 42"],
                    }
                ],
                "metadata": {},
                "nbformat": 4,
                "nbformat_minor": 5,
            }
            nb_path = os.path.join(temp_dir, "mcp_test.ipynb")
            with open(nb_path, "w", encoding="utf-8") as f:
                json.dump(nb_data, f)

            res_str = run_and_diagnose_notebook(nb_path)
            res = json.loads(res_str)
            self.assertTrue(res["success"])
            self.assertEqual(res["total_cells"], 1)
        finally:
            import shutil
            if os.path.exists(temp_dir):
                shutil.rmtree(temp_dir)

    def test_assess_workflow_mode_tool_contract(self):
        from dmstudio.mcp_server import assess_workflow_mode

        res = json.loads(
            assess_workflow_mode(
                task_description="Sort collars and export summary to Excel .xlsx chart",
                commands=["mgsort", "tongrad"],
            )
        )
        for key in (
            "recommended_mode",
            "alternatives",
            "reasons",
            "soft_triggers",
            "suggested_tools",
            "guidance",
        ):
            self.assertIn(key, res)
        self.assertEqual(res["recommended_mode"], "hybrid")

    def test_existing_and_new_mcp_tools_registered(self):
        from dmstudio.mcp_server import mcp

        tool_names = {tool.name for tool in mcp._tool_manager.list_tools()}
        expected = {
            "list_commands",
            "get_command_schema",
            "search_commands",
            "create_jupyter_workflow",
            "run_and_diagnose_notebook",
            "read_recent_command_log",
            "assess_workflow_mode",
            "parse_macro",
            "convert_macro",
        }
        self.assertTrue(expected.issubset(tool_names), f"Missing tools: {expected - tool_names}")

    def test_mcp_server_import_has_no_win32com(self):
        env = os.environ.copy()
        env["PYTHONPATH"] = _PROJECT_ROOT
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "import sys; "
                    "import dmstudio.mcp_server; "
                    "assert 'win32com' not in sys.modules, 'win32com imported by mcp_server'; "
                    "assert 'dmstudio.initialize' not in sys.modules, 'initialize imported by mcp_server'; "
                    "assert 'dmstudio.dm_io' not in sys.modules, 'dm_io imported by mcp_server'"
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
            f"COM isolation check failed.\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )

    def test_parse_macro_tool_accepts_text_or_file_and_rejects_invalid_inputs(self):
        from dmstudio.mcp_server import parse_macro

        # 1. Neither provided -> clean JSON error
        err_neither = json.loads(parse_macro())
        self.assertIn("error", err_neither)

        # 2. Both provided -> clean JSON error
        fixture_path = os.path.join(
            _PROJECT_ROOT, "tests", "fixtures", "macros", "valid_sort_copy.mac"
        )
        err_both = json.loads(parse_macro(file_path=fixture_path, macro_text="!START a\n!END"))
        self.assertIn("error", err_both)

        # 3. Missing file -> clean JSON error
        err_missing = json.loads(parse_macro(file_path="nonexistent_macro_xyz.mac"))
        self.assertIn("error", err_missing)

        # 4. Valid macro_text
        res_text = json.loads(
            parse_macro(macro_text="!START demo\n!COPY &IN(t_collars),&OUT(t_out)\n!END\n")
        )
        self.assertNotIn("error", res_text)
        self.assertEqual(len(res_text["macros"]), 1)
        self.assertEqual(res_text["macros"][0]["name"], "demo")
        self.assertEqual(res_text["macros"][0]["statements"][0]["node_type"], "ProcessCall")

        # 5. Valid file_path
        res_file = json.loads(parse_macro(file_path=fixture_path))
        self.assertNotIn("error", res_file)
        self.assertEqual(res_file["source_path"], fixture_path)
        self.assertEqual(res_file["macros"][0]["name"], "dh_prep")
        self.assertEqual(res_file["diagnostics"], [])

    def test_convert_macro_tool_duality_targets_save_and_errors(self):
        import ast
        import nbformat
        import shutil
        from dmstudio.mcp_server import convert_macro

        # 1. Invalid inputs (neither, both, missing file, invalid target)
        self.assertIn("error", json.loads(convert_macro()))
        fixture_path = os.path.join(
            _PROJECT_ROOT, "tests", "fixtures", "macros", "valid_multi_macro_lib.mac"
        )
        self.assertIn(
            "error",
            json.loads(convert_macro(file_path=fixture_path, macro_text="!START a\n!END")),
        )
        self.assertIn("error", json.loads(convert_macro(file_path="missing_xyz.mac")))
        self.assertIn(
            "error",
            json.loads(convert_macro(macro_text="!START a\n!END", target="rust")),
        )

        # 2. Inline macro_text -> python (in-memory)
        res_py = json.loads(
            convert_macro(
                macro_text="!START demo\n!COPY &IN(t_collars),&OUT(t_out)\n!END\n",
                target="python",
            )
        )
        self.assertNotIn("error", res_py)
        self.assertEqual(res_py["target"], "python")
        self.assertFalse(res_py["saved"])
        self.assertIsNone(res_py["output_path"])
        ast.parse(res_py["code_or_summary"])
        self.assertIn("cmd.copy(", res_py["code_or_summary"])
        self.assertEqual(res_py["warnings"], [])
        self.assertEqual(res_py["stats"]["translated_processes"], 1)

        # 3. file_path + macro_name + output_path -> saved .py and saved .ipynb
        tmp_dir = tempfile.mkdtemp()
        try:
            out_py = os.path.join(tmp_dir, "mod_stat.py")
            saved_py = json.loads(
                convert_macro(
                    file_path=fixture_path,
                    target="python",
                    output_path=out_py,
                    macro_name="mod_stat",
                    strict=True,
                )
            )
            self.assertNotIn("error", saved_py)
            self.assertTrue(saved_py["saved"])
            self.assertEqual(saved_py["output_path"], os.path.abspath(out_py))
            self.assertTrue(os.path.isfile(out_py))
            self.assertEqual(saved_py["stats"]["converted_macros"], 1)

            out_nb = os.path.join(tmp_dir, "lib.ipynb")
            saved_nb = json.loads(
                convert_macro(
                    file_path=fixture_path,
                    target="notebook",
                    output_path=out_nb,
                )
            )
            self.assertNotIn("error", saved_nb)
            self.assertEqual(saved_nb["target"], "notebook")
            self.assertTrue(saved_nb["saved"])
            self.assertEqual(saved_nb["output_path"], os.path.abspath(out_nb))
            self.assertTrue(isinstance(saved_nb["code_or_summary"], str))
            self.assertIn("cell", saved_nb["code_or_summary"].lower())
            with open(out_nb, "r", encoding="utf-8") as f:
                nb_json = json.load(f)
            nbformat.validate(nbformat.from_dict(nb_json))

            # 4. strict=True failure returns clean JSON error
            strict_err = json.loads(
                convert_macro(
                    macro_text="!START bad\n!GOTO L1\n!L1:\n!END\n",
                    target="python",
                    strict=True,
                )
            )
            self.assertIn("error", strict_err)
        finally:
            if os.path.exists(tmp_dir):
                shutil.rmtree(tmp_dir)


if __name__ == "__main__":
    unittest.main()
