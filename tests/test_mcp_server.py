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
            "lint_macro",
            "build_macro",
            "convert_macro",
            "run_and_diagnose_macro",
        }
        self.assertEqual(len(expected), 12)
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

    def test_lint_macro_tool_duality_and_diagnostics(self):
        from dmstudio.mcp_server import lint_macro

        # 1. Neither provided -> clean JSON error
        err_neither = json.loads(lint_macro())
        self.assertIn("error", err_neither)

        # 2. Both provided -> clean JSON error
        fixture_path = os.path.join(
            _PROJECT_ROOT, "tests", "fixtures", "macros", "valid_sort_copy.mac"
        )
        err_both = json.loads(lint_macro(file_path=fixture_path, macro_text="!START a\n!END\n"))
        self.assertIn("error", err_both)

        # 3. Missing file -> clean JSON error
        err_missing = json.loads(lint_macro(file_path="nonexistent_lint_xyz.mac"))
        self.assertIn("error", err_missing)

        # 4. Valid file_path
        res_file = json.loads(lint_macro(file_path=fixture_path))
        self.assertNotIn("error", res_file)
        self.assertTrue(res_file["valid"])
        self.assertEqual(res_file["error_count"], 0)

        # 5. Failing macro_text catches errors
        res_bad = json.loads(
            lint_macro(macro_text="!START bad\n!LOCVAR $X=1\n!GOTO MISSING\n!END\n")
        )
        self.assertFalse(res_bad["valid"])
        self.assertEqual(res_bad["error_count"], 2)
        codes = {d["code"] for d in res_bad["diagnostics"]}
        self.assertEqual(codes, {"MYTH_DIRECTIVE", "UNDEFINED_LABEL"})

    def test_build_macro_tool_contract_and_strict_lint_write_blocking(self):
        import shutil
        from dmstudio.mcp_server import build_macro

        tmp_dir = tempfile.mkdtemp()
        try:
            # 1. Valid steps without output_path -> saved=False, valid=True, contract keys present
            res_mem = json.loads(
                build_macro(
                    macro_name="dh_prep",
                    steps=[
                        {"type": "comment", "text": "Sort collars"},
                        {"type": "let", "name": "IN_COL", "value": "t_collars"},
                        {
                            "type": "command",
                            "command_name": "mgsort",
                            "args": {"in_i": "$IN_COL#", "out_o": "t_sorted", "keys_f": ["BHID"]},
                        },
                    ],
                )
            )
            for key in ("macro_text", "saved", "output_path", "lint_report", "line_count", "next_steps"):
                self.assertIn(key, res_mem)
            self.assertFalse(res_mem["saved"])
            self.assertTrue(res_mem["lint_report"]["valid"])
            self.assertEqual(res_mem["lint_report"]["error_count"], 0)
            self.assertIn("!START dh_prep", res_mem["macro_text"])
            self.assertGreater(res_mem["line_count"], 0)
            self.assertIsInstance(res_mem["next_steps"], list)

            # 2. Valid steps with output_path -> writes to disk (saved=True)
            good_path = os.path.join(tmp_dir, "dh_prep.mac")
            res_saved = json.loads(
                build_macro(
                    macro_name="dh_prep",
                    steps=[
                        {"type": "command", "command_name": "copy", "args": {"in_i": "t_collars", "out_o": "t_out"}},
                    ],
                    output_path=good_path,
                )
            )
            self.assertTrue(res_saved["saved"])
            self.assertTrue(os.path.isfile(good_path))
            with open(good_path, "r", encoding="utf-8") as fh:
                self.assertEqual(fh.read(), res_saved["macro_text"])

            # 3. Error diagnostic + strict_lint=True -> BLOCKS disk write (saved=False)
            blocked_path = os.path.join(tmp_dir, "blocked.mac")
            res_blocked = json.loads(
                build_macro(
                    macro_name="bad_mac",
                    steps=[
                        {"type": "raw", "lines": ["!LOCVAR $X=1"]},
                        {"type": "goto", "label": "NO_SUCH_LABEL"},
                    ],
                    output_path=blocked_path,
                    strict_lint=True,
                )
            )
            self.assertFalse(res_blocked["saved"])
            self.assertFalse(os.path.exists(blocked_path))
            self.assertFalse(res_blocked["lint_report"]["valid"])
            self.assertGreaterEqual(res_blocked["lint_report"]["error_count"], 2)

            # 4. Missing required process param + strict_lint=True -> ALSO blocks disk write
            blocked_schema_path = os.path.join(tmp_dir, "blocked_schema.mac")
            res_schema_blocked = json.loads(
                build_macro(
                    macro_name="bad_arg",
                    steps=[
                        {"type": "command", "command_name": "copy", "args": {"in_i": "t_collars"}},
                    ],
                    output_path=blocked_schema_path,
                    strict_lint=True,
                )
            )
            self.assertFalse(res_schema_blocked["saved"])
            self.assertFalse(os.path.exists(blocked_schema_path))
            self.assertTrue(
                any(d["code"] == "MISSING_REQUIRED_PARAM" for d in res_schema_blocked["lint_report"]["diagnostics"])
            )

            # 5. strict_lint=False allows writing despite errors
            forced_path = os.path.join(tmp_dir, "forced.mac")
            res_forced = json.loads(
                build_macro(
                    macro_name="bad_mac",
                    steps=[{"type": "goto", "label": "NO_SUCH_LABEL"}],
                    output_path=forced_path,
                    strict_lint=False,
                )
            )
            self.assertTrue(res_forced["saved"])
            self.assertTrue(os.path.isfile(forced_path))
            self.assertFalse(res_forced["lint_report"]["valid"])

            # 6. >8-char macro_name blocks write via lint_report instead of crashing
            long_name_path = os.path.join(tmp_dir, "long_name.mac")
            res_long = json.loads(
                build_macro(
                    macro_name="TOO_LONG_MACNAME",
                    steps=[{"type": "comment", "text": "hello"}],
                    output_path=long_name_path,
                    strict_lint=True,
                )
            )
            self.assertFalse(res_long["saved"])
            self.assertFalse(os.path.exists(long_name_path))
            self.assertTrue(
                any(d["code"] == "MACRO_NAME_TOO_LONG" for d in res_long["lint_report"]["diagnostics"])
            )

            # 7. Nested raw step with <Tab> / >256 chars inside if/elseif/else uses recursive
            #    fallback without crashing with {"error": ...}
            nested_bad_path = os.path.join(tmp_dir, "nested_bad.mac")
            long_raw = "!ECHO " + ("X" * 260)
            res_nested_bad = json.loads(
                build_macro(
                    macro_name="nest_bad",
                    steps=[
                        {"type": "let", "name": "FLAG", "value": 1},
                        {
                            "type": "if",
                            "condition": "$FLAG# = 1",
                            "then_steps": [
                                {"type": "raw", "lines": ["\t!COPY &IN(t_collars),&OUT(t_out)"]},
                            ],
                            "elseif_branches": [
                                {
                                    "condition": "$FLAG# = 2",
                                    "steps": [{"type": "comment", "text": "alt"}],
                                }
                            ],
                            "else_steps": [
                                {"type": "raw", "lines": [long_raw]},
                            ],
                        },
                    ],
                    output_path=nested_bad_path,
                    strict_lint=True,
                )
            )
            self.assertNotIn("error", res_nested_bad)
            for key in ("macro_text", "saved", "output_path", "lint_report", "line_count", "next_steps"):
                self.assertIn(key, res_nested_bad)
            self.assertFalse(res_nested_bad["saved"])
            self.assertFalse(os.path.exists(nested_bad_path))
            self.assertIn("\t!COPY &IN(t_collars),&OUT(t_out)", res_nested_bad["macro_text"])
            self.assertIn(long_raw, res_nested_bad["macro_text"])
            diag_codes = {d["code"] for d in res_nested_bad["lint_report"]["diagnostics"]}
            self.assertIn("TAB_CHARACTER", diag_codes)
            self.assertIn("LINE_TOO_LONG", diag_codes)
        finally:
            if os.path.exists(tmp_dir):
                shutil.rmtree(tmp_dir)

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

    def test_run_and_diagnose_macro_tool_contract_and_package_exports(self):
        from dmstudio import run_and_diagnose_macro as top_run_macro
        from dmstudio.macro import (
            MacroRunResult,
            run_and_diagnose_macro as macro_run_macro,
        )
        from dmstudio.mcp_server import run_and_diagnose_macro

        self.assertIs(top_run_macro, macro_run_macro)

        # 1. Missing file -> FILE_NOT_FOUND
        res_missing = json.loads(run_and_diagnose_macro(file_path="missing_macro_xyz.mac"))
        self.assertFalse(res_missing["success"])
        self.assertEqual(res_missing["error_type"], "FILE_NOT_FOUND")
        self.assertEqual(res_missing["stage"], "preflight")

        # 2. Neither/both -> INVALID_INPUT
        res_neither = json.loads(run_and_diagnose_macro())
        self.assertFalse(res_neither["success"])
        self.assertEqual(res_neither["error_type"], "INVALID_INPUT")

        # 3. Lint failure -> LINT_ERROR without COM spawn
        res_lint = json.loads(
            run_and_diagnose_macro(macro_text="!START bad\n!LOCVAR $X=1\n!END\n")
        )
        self.assertFalse(res_lint["success"])
        self.assertEqual(res_lint["stage"], "lint")
        self.assertEqual(res_lint["error_type"], "LINT_ERROR")
        self.assertGreater(len(res_lint["lint_diagnostics"]), 0)
        for key in MacroRunResult(success=False, stage="lint").to_dict():
            self.assertIn(key, res_lint)

    def test_mcp_skill_resources_prompts_instructions_and_legacy_aliases(self):
        import asyncio
        import shutil
        from dmstudio.mcp_server import (
            dmstudio_rules,
            dmstudio_workflow,
            get_agent_rules,
            get_skill,
            get_skill_reference,
            mcp,
        )
        from dmstudio.skill import REFERENCE_TOPICS, read_reference_markdown, read_skill_markdown

        # 0. Standalone agent_rules.md retired
        self.assertFalse(
            os.path.exists(os.path.join(_PROJECT_ROOT, "dmstudio", "agent_rules.md")),
            "Standalone dmstudio/agent_rules.md should be retired",
        )

        # 1. Macro-first server instructions
        self.assertIsInstance(mcp.instructions, str)
        self.assertIn(".mac", mcp.instructions)
        self.assertIn("build_macro", mcp.instructions)
        self.assertIn("lint_macro", mcp.instructions)
        self.assertIn("assess_workflow_mode", mcp.instructions)
        self.assertIn("resource://dmstudio/skill", mcp.instructions)

        # 2. Resources & template registration via FastMCP
        async def _inspect():
            resources = await mcp.list_resources()
            templates = await mcp.list_resource_templates()
            prompts = await mcp.list_prompts()
            skill_res = await mcp.read_resource("resource://dmstudio/skill")
            legacy_res = await mcp.read_resource("resource://dmstudio/agent-rules")
            ref_res = {
                topic: await mcp.read_resource(f"resource://dmstudio/references/{topic}")
                for topic in REFERENCE_TOPICS
            }
            wf_prompt = await mcp.get_prompt("dmstudio-workflow")
            legacy_prompt = await mcp.get_prompt("dmstudio-rules")
            return resources, templates, prompts, skill_res, legacy_res, ref_res, wf_prompt, legacy_prompt

        resources, templates, prompts, skill_res, legacy_res, ref_res, wf_prompt, legacy_prompt = asyncio.run(
            _inspect()
        )

        resource_uris = {str(r.uri) for r in resources}
        self.assertIn("resource://dmstudio/skill", resource_uris)
        self.assertIn("resource://dmstudio/agent-rules", resource_uris)

        template_uris = {str(t.uriTemplate) for t in templates}
        self.assertIn("resource://dmstudio/references/{topic}", template_uris)

        prompt_names = {p.name for p in prompts}
        self.assertIn("dmstudio-workflow", prompt_names)
        self.assertIn("dmstudio-rules", prompt_names)

        expected_skill = read_skill_markdown()
        self.assertEqual(skill_res[0].content, expected_skill)
        self.assertEqual(legacy_res[0].content, expected_skill)
        self.assertEqual(get_skill(), expected_skill)
        self.assertEqual(get_agent_rules(), expected_skill)

        for topic in REFERENCE_TOPICS:
            expected_ref = read_reference_markdown(topic)
            self.assertEqual(ref_res[topic][0].content, expected_ref)
            self.assertEqual(get_skill_reference(topic), expected_ref)

        with self.assertRaises(ValueError):
            get_skill_reference("nonexistent-topic")

        self.assertIn(expected_skill, wf_prompt.messages[0].content.text)
        self.assertIn(expected_skill, legacy_prompt.messages[0].content.text)
        self.assertIn(expected_skill, dmstudio_workflow()[0]["content"])
        self.assertIn(expected_skill, dmstudio_rules()[0]["content"])

        # 3. Legacy CLI --install-skills delegates to dmstudio.skill into cwd
        tmp_dir = tempfile.mkdtemp()
        try:
            env = os.environ.copy()
            env["PYTHONPATH"] = _PROJECT_ROOT
            proc = subprocess.run(
                [sys.executable, "-m", "dmstudio.mcp_server", "--install-skills"],
                cwd=tmp_dir,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f"STDERR:\n{proc.stderr}\nSTDOUT:\n{proc.stdout}")
            self.assertTrue(os.path.isfile(os.path.join(tmp_dir, ".agents", "skills", "dmstudio", "SKILL.md")))
            for topic in REFERENCE_TOPICS:
                self.assertTrue(
                    os.path.isfile(os.path.join(tmp_dir, ".agents", "skills", "dmstudio", "references", f"{topic}.md"))
                )
        finally:
            if os.path.exists(tmp_dir):
                shutil.rmtree(tmp_dir)


if __name__ == "__main__":
    unittest.main()
