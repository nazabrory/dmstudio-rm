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


if __name__ == "__main__":
    unittest.main()
