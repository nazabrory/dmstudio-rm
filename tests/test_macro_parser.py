'''
tests/test_macro_parser.py
--------------------------

Offline unit tests for dmstudio.macro.parser and dmstudio.macro.model
(PRD #22 / Issue #25).
'''

import os
import unittest


_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestMacroParserSlice1(unittest.TestCase):
    '''Basic document structure, preamble/epilogue preservation, and root exports.'''

    def test_minimal_macro_with_preamble_comments_blank_lines_and_epilogue(self):
        from dmstudio import MacroParser, parse_macro as root_parse_macro
        from dmstudio.macro import (
            BlankLine,
            Comment,
            MacroBlock,
            MacroDocument,
            RawStatement,
            parse_macro,
        )

        self.assertIs(root_parse_macro, parse_macro)
        self.assertIsNotNone(MacroParser)

        text = (
            "Synthetic changelog note before macro\n"
            "# Header comment\n"
            "\n"
            "!START prep_dh, Prepare drillholes\n"
            "# Inside comment\n"
            "!REM Legacy remark\n"
            "#|!REM Recorder remark\n"
            "!LOCDBOFF\n"
            "\n"
            "!END\n"
            "Trailing epilogue note\n"
        )

        doc = parse_macro(text)
        self.assertIsInstance(doc, MacroDocument)
        self.assertEqual(doc.line_count, 11)
        self.assertEqual(doc.diagnostics, [])

        # Preamble preserves prose, comment, blank line losslessly
        self.assertEqual(len(doc.preamble), 3)
        self.assertIsInstance(doc.preamble[0], RawStatement)
        self.assertEqual(doc.preamble[0].line_start, 1)
        self.assertEqual(doc.preamble[0].raw_lines, ["Synthetic changelog note before macro"])
        self.assertIsInstance(doc.preamble[1], Comment)
        self.assertEqual(doc.preamble[1].style, "hash")
        self.assertEqual(doc.preamble[1].line_start, 2)
        self.assertIsInstance(doc.preamble[2], BlankLine)
        self.assertEqual(doc.preamble[2].line_start, 3)

        # Macro block
        self.assertEqual(len(doc.macros), 1)
        block = doc.macros[0]
        self.assertIsInstance(block, MacroBlock)
        self.assertEqual(block.name, "prep_dh")
        self.assertEqual(block.description, "Prepare drillholes")
        self.assertTrue(block.closed)
        self.assertEqual(block.line_start, 4)
        self.assertEqual(block.line_end, 10)
        self.assertEqual(len(block.statements), 5)
        self.assertIsInstance(block.statements[0], Comment)
        self.assertEqual(block.statements[0].style, "hash")
        self.assertIsInstance(block.statements[1], Comment)
        self.assertEqual(block.statements[1].style, "rem")
        self.assertIsInstance(block.statements[2], Comment)
        self.assertEqual(block.statements[2].style, "hash_rem")
        self.assertIsInstance(block.statements[3], RawStatement)
        self.assertEqual(block.statements[3].directive, "!LOCDBOFF")
        self.assertIsInstance(block.statements[4], BlankLine)

        # Epilogue
        self.assertEqual(len(doc.epilogue), 1)
        self.assertIsInstance(doc.epilogue[0], RawStatement)
        self.assertEqual(doc.epilogue[0].line_start, 11)

        # Structural round-trip preserves exact line sequence
        self.assertEqual(doc.to_text(), text.rstrip("\n"))


class TestMacroParserSlice2(unittest.TestCase):
    '''Typed directives: ProcessCall, Let, File, Field, Label, Goto, continuations.'''

    def test_process_call_mixed_syntax_continuations_and_directives(self):
        from dmstudio.macro import (
            FieldDirective,
            FileDirective,
            GotoDirective,
            LabelDirective,
            LetDirective,
            ProcessCall,
            parse_macro,
        )

        text = (
            "!START eval_dh\n"
            "!LET $MODIN#=t_mod1\n"
            "!LET $LOOP#={INT($LOOP#+1)}\n"
            "!FILE $EXIST#=$MODIN#,$NUMRECS#=RECS\n"
            "!TOP:\n"
            "!FIELD $EXIST#=$MODIN#,$RECS#=$LOOP#,$CUR_AU#=AU\n"
            "!MGSORT &IN(t_collars),&OUT(t_sorted),\n"
            "        *KEY1(BHID),@ORDER=1.0,@KEYSFRST=1.0\n"
            "!DIR &OUT(t_list),t_?\n"
            "!OUTPUT &IN(t_sorted),@CSV=1.0\n"
            "sorted_collars.csv\n"
            "!GOTO TOP\n"
            "!END\n"
        )

        doc = parse_macro(text)
        self.assertEqual(doc.diagnostics, [])
        stmts = doc.macros[0].statements
        self.assertEqual(len(stmts), 9)

        let1, let2, fdir, lbl, fld, sort_call, dir_call, out_call, goto_stmt = stmts

        self.assertIsInstance(let1, LetDirective)
        self.assertEqual(let1.variable, "$MODIN#")
        self.assertEqual(let1.expression, "t_mod1")
        self.assertEqual(let1.line_start, 2)

        self.assertIsInstance(let2, LetDirective)
        self.assertEqual(let2.variable, "$LOOP#")
        self.assertEqual(let2.expression, "{INT($LOOP#+1)}")

        self.assertIsInstance(fdir, FileDirective)
        self.assertEqual(fdir.exists_var, "$EXIST#")
        self.assertEqual(fdir.filename, "$MODIN#")
        self.assertEqual(fdir.records_var, "$NUMRECS#")

        self.assertIsInstance(lbl, LabelDirective)
        self.assertEqual(lbl.label, "TOP")
        self.assertTrue(lbl.has_colon)

        self.assertIsInstance(fld, FieldDirective)
        self.assertEqual(fld.exists_var, "$EXIST#")
        self.assertEqual(fld.filename, "$MODIN#")
        self.assertEqual(fld.record_var, "$RECS#")
        self.assertEqual(fld.record_expr, "$LOOP#")
        self.assertEqual(fld.field_mappings, [("$CUR_AU#", "AU")])

        self.assertIsInstance(sort_call, ProcessCall)
        self.assertEqual(sort_call.command, "mgsort")
        self.assertEqual(sort_call.line_start, 7)
        self.assertEqual(sort_call.line_end, 8)
        self.assertEqual(sort_call.files, {"IN": "t_collars", "OUT": "t_sorted"})
        self.assertEqual(sort_call.fields, {"KEY1": "BHID"})
        self.assertEqual(sort_call.params, {"ORDER": "1.0", "KEYSFRST": "1.0"})

        self.assertIsInstance(dir_call, ProcessCall)
        self.assertEqual(dir_call.command, "dir")
        self.assertEqual(dir_call.files, {"OUT": "t_list"})
        self.assertEqual(dir_call.positional_args, ["t_?"])

        self.assertIsInstance(out_call, ProcessCall)
        self.assertEqual(out_call.command, "output")
        self.assertEqual(out_call.line_start, 10)
        self.assertEqual(out_call.line_end, 11)
        self.assertEqual(out_call.stdin_lines, ["sorted_collars.csv"])

        self.assertIsInstance(goto_stmt, GotoDirective)
        self.assertEqual(goto_stmt.target, "TOP")
        self.assertEqual(goto_stmt.line_start, 12)

        self.assertEqual(doc.to_text(), text.rstrip("\n"))


class TestMacroParserSlice3(unittest.TestCase):
    '''Control flow: IfSingleLine, nested IfBlock, ElseIf/Else, and graceful errors.'''

    def test_single_line_and_nested_if_blocks(self):
        from dmstudio.macro import (
            IfBlock,
            IfSingleLine,
            LetDirective,
            ProcessCall,
            parse_macro,
        )

        text = (
            "!START flow_test\n"
            "!IF $EXIST#=0, GOTO FINISH\n"
            "!IF $A#=1, $B#=2, LET $C#=3\n"
            "!IF $FLAG# = 1, THEN\n"
            "  !IF $SUB# = 2, THEN\n"
            "    !COPY &IN(t_collars),&OUT(t_sub)\n"
            "  !ENDIF\n"
            "!ELSEIF $FLAG# = 2, THEN\n"
            "  !LET $MODE#=ALT\n"
            "!ELSE\n"
            "  !COPY &IN(t_collars),&OUT(t_default)\n"
            "!ENDIF\n"
            "!FINISH\n"
            "!END\n"
        )

        doc = parse_macro(text)
        self.assertEqual(doc.diagnostics, [])
        stmts = doc.macros[0].statements
        self.assertEqual(len(stmts), 4)

        if_goto, if_let, if_blk, finish_lbl = stmts

        self.assertIsInstance(if_goto, IfSingleLine)
        self.assertEqual(if_goto.conditions, ["$EXIST#=0"])
        self.assertEqual(if_goto.action_type, "GOTO")
        self.assertEqual(if_goto.action_target, "FINISH")

        self.assertIsInstance(if_let, IfSingleLine)
        self.assertEqual(if_let.conditions, ["$A#=1", "$B#=2"])
        self.assertEqual(if_let.action_type, "LET")
        self.assertEqual(if_let.action_target, "$C#=3")

        self.assertIsInstance(if_blk, IfBlock)
        self.assertTrue(if_blk.closed)
        self.assertEqual(if_blk.line_start, 4)
        self.assertEqual(if_blk.line_end, 12)
        self.assertEqual(if_blk.endif_line, 12)
        self.assertEqual(if_blk.condition, "$FLAG# = 1")
        self.assertEqual(len(if_blk.then_body), 1)
        nested = if_blk.then_body[0]
        self.assertIsInstance(nested, IfBlock)
        self.assertTrue(nested.closed)
        self.assertIsInstance(nested.then_body[0], ProcessCall)

        self.assertEqual(len(if_blk.elseif_branches), 1)
        self.assertEqual(if_blk.elseif_branches[0].condition, "$FLAG# = 2")
        self.assertIsInstance(if_blk.elseif_branches[0].body[0], LetDirective)

        self.assertEqual(len(if_blk.else_body), 1)
        self.assertIsInstance(if_blk.else_body[0], ProcessCall)
        self.assertEqual(finish_lbl.label, "FINISH")
        self.assertEqual(doc.to_text(), text.rstrip("\n"))

    def test_label_variants_builder_parser_linter_round_trip(self):
        from dmstudio.macro import LabelDirective, MacroBuilder, lint_macro, parse_macro

        mb = MacroBuilder('lbl_rt')
        mb.goto('TOP')
        mb.label('TOP', comment='start')
        mb.cmd.copy(in_i='t_collars', out_o='t_out')
        mac_text = mb.render()
        doc = parse_macro(mac_text)
        self.assertEqual(doc.diagnostics, [])
        labels = [s for s in doc.macros[0].statements if isinstance(s, LabelDirective)]
        self.assertEqual(len(labels), 1)
        self.assertEqual(labels[0].label, 'TOP')
        self.assertEqual(labels[0].comment, 'start')
        self.assertEqual(lint_macro(mac_text).error_count, 0)

        # Leading-colon :LABEL syntax also parses and lints with 0 errors
        colon_mac = (
            '!START lbl_col\n'
            '!GOTO NEXT\n'
            ':NEXT\n'
            '!END\n'
        )
        colon_doc = parse_macro(colon_mac)
        self.assertEqual(colon_doc.diagnostics, [])
        self.assertIsInstance(colon_doc.macros[0].statements[1], LabelDirective)
        self.assertEqual(colon_doc.macros[0].statements[1].label, 'NEXT')
        self.assertEqual(lint_macro(colon_mac).error_count, 0)

    def test_unclosed_if_block_and_stray_endif_degrade_gracefully(self):
        from dmstudio.macro import IfBlock, RawStatement, parse_macro

        text = (
            "!START bad_if\n"
            "!ENDIF\n"
            "!IF $FLAG#=1, THEN\n"
            "!COPY &IN(t_collars),&OUT(t_out)\n"
            "!END\n"
        )
        doc = parse_macro(text)
        stmts = doc.macros[0].statements
        self.assertEqual(len(stmts), 2)
        self.assertIsInstance(stmts[0], RawStatement)
        self.assertTrue(len(stmts[0].diagnostics) > 0)
        self.assertIsInstance(stmts[1], IfBlock)
        self.assertFalse(stmts[1].closed)
        self.assertTrue(len(stmts[1].diagnostics) > 0)
        self.assertGreaterEqual(len(doc.diagnostics), 2)
        self.assertEqual(doc.to_text(), text.rstrip("\n"))


class TestMacroParserSlice4(unittest.TestCase):
    '''Inline stdin blocks: ExtraBlock, InpfilBlock, ProtomBlock, PicrecBlock, OpsysBlock.'''

    def test_extra_inpfil_protom_picrec_opsys_and_screen_prompt(self):
        from dmstudio.macro import (
            ExtraBlock,
            InpfilBlock,
            OpsysBlock,
            PicrecBlock,
            ProtomBlock,
            RawStatement,
            parse_macro,
        )

        text = (
            "!START inline_all\n"
            "!EXTRA &IN(t_assays),&OUT(t_assays_flg),@APPROX=0.0\n"
            "# Check grade class; END inside IF must not close EXTRA\n"
            "CLASS;a8 = \"WASTE\"\n"
            "IF (AU >= 1.0 AND NOT ABSENT(AU))\n"
            "  CLASS = \"ORE\"\n"
            "ELSEIF (AU >= 0.3)\n"
            "  CLASS = \"LOW\"\n"
            "END\n"
            "ERASE(DENSITY)\n"
            "GO\n"
            "!PROTOM &OUT(t_proto),@ROTMOD=0\n"
            "N\n"
            "Y\n"
            "100\n"
            "200\n"
            "0\n"
            "10\n"
            "10\n"
            "5\n"
            "20\n"
            "20\n"
            "10\n"
            "!INPFIL &OUT(t_params)\n"
            "ZONE N Y 0\n"
            "CUTOFF N Y 0.0\n"
            "]\n"
            "ok\n"
            "\n"
            "1,0.5\n"
            "2,0.3\n"
            "!\n"
            "!PICREC &IN(t_assays_flg),&OUT(t_ore)\n"
            "AU >= 0.5\n"
            "END\n"
            "!OPSYS\n"
            "DEL t_tmp_*.*\n"
            "EXIT\n"
            "!SCREEN\n"
            "abort:FINISH\n"
            "var:$MODIN#,A12,\"Model\"\n"
            "!PROMPT\n"
            "0\n"
            "0 Done\n"
            "!END\n"
        )

        doc = parse_macro(text)
        self.assertEqual(doc.diagnostics, [])
        stmts = doc.macros[0].statements
        self.assertEqual(len(stmts), 7)

        extra, protom, inpfil, picrec, opsys, scr, prmpt = stmts

        self.assertIsInstance(extra, ExtraBlock)
        self.assertTrue(extra.terminated)
        self.assertEqual(extra.terminator, "GO")
        self.assertEqual(extra.files, {"IN": "t_assays", "OUT": "t_assays_flg"})
        self.assertIn("END", extra.expressions)
        self.assertIn("ERASE(DENSITY)", extra.expressions)

        self.assertIsInstance(protom, ProtomBlock)
        self.assertTrue(protom.terminated)
        self.assertEqual(protom.mined_flag, "N")
        self.assertEqual(protom.subcells_flag, "Y")
        self.assertEqual(protom.origin, ["100", "200", "0"])
        self.assertEqual(protom.cell_size, ["10", "10", "5"])
        self.assertEqual(protom.cell_count, ["20", "20", "10"])

        self.assertIsInstance(inpfil, InpfilBlock)
        self.assertTrue(inpfil.terminated)
        self.assertEqual(inpfil.dd_terminator, "]")
        self.assertEqual(inpfil.confirm_line, "ok")
        self.assertEqual(inpfil.schema_lines, ["ZONE N Y 0", "CUTOFF N Y 0.0"])
        self.assertEqual(inpfil.data_lines, ["1,0.5", "2,0.3"])
        self.assertEqual(inpfil.terminator, "!")

        self.assertIsInstance(picrec, PicrecBlock)
        self.assertTrue(picrec.terminated)
        self.assertEqual(picrec.criteria_lines, ["AU >= 0.5"])
        self.assertEqual(picrec.terminator, "END")

        self.assertIsInstance(opsys, OpsysBlock)
        self.assertTrue(opsys.terminated)
        self.assertEqual(opsys.commands, ["DEL t_tmp_*.*"])
        self.assertEqual(opsys.terminator, "EXIT")

        self.assertIsInstance(scr, RawStatement)
        self.assertEqual(scr.directive, "!SCREEN")
        self.assertEqual(scr.body_lines, ["abort:FINISH", "var:$MODIN#,A12,\"Model\""])

        self.assertIsInstance(prmpt, RawStatement)
        self.assertEqual(prmpt.directive, "!PROMPT")
        self.assertEqual(prmpt.body_lines, ["0", "0 Done"])

        self.assertEqual(doc.to_text(), text.rstrip("\n"))

    def test_unterminated_inline_blocks_degrade_gracefully(self):
        from dmstudio.macro import ExtraBlock, OpsysBlock, parse_macro

        text = (
            "!START broken\n"
            "!EXTRA &IN(t_assays),&OUT(t_out)\n"
            "X = 1\n"
            "!OPSYS\n"
            "DIR\n"
            "!END\n"
        )
        doc = parse_macro(text)
        self.assertTrue(doc.macros[0].closed)
        stmts = doc.macros[0].statements
        self.assertEqual(len(stmts), 2)
        self.assertIsInstance(stmts[0], ExtraBlock)
        self.assertFalse(stmts[0].terminated)
        self.assertTrue(len(stmts[0].diagnostics) > 0)
        self.assertIsInstance(stmts[1], OpsysBlock)
        self.assertFalse(stmts[1].terminated)
        self.assertTrue(len(stmts[1].diagnostics) > 0)
        self.assertEqual(doc.to_text(), text.rstrip("\n"))


class TestMacroFixturesAndIsolation(unittest.TestCase):
    '''Fixture corpus parsing, structural round-trip, privacy hygiene, and import isolation.'''

    FIXTURES_DIR = os.path.join(_PROJECT_ROOT, "tests", "fixtures", "macros")

    def test_valid_fixtures_parse_cleanly_and_round_trip(self):
        from dmstudio.macro import parse_macro_file

        valid_files = [
            "valid_sort_copy.mac",
            "valid_extra_protom_inpfil.mac",
            "valid_control_flow_and_opsys.mac",
            "valid_multi_macro_lib.mac",
        ]
        for fname in valid_files:
            path = os.path.join(self.FIXTURES_DIR, fname)
            with self.subTest(fixture=fname):
                with open(path, "r", encoding="utf-8") as f:
                    raw_lines = f.read().splitlines()
                doc = parse_macro_file(path)
                self.assertEqual(doc.source_path, path)
                self.assertEqual(doc.diagnostics, [], f"Unexpected diagnostics in {fname}: {doc.diagnostics}")
                self.assertEqual(doc.to_lines(), raw_lines)
                for block in doc.macros:
                    self.assertTrue(block.closed)
                    self.assertLessEqual(block.line_start, block.line_end)

        lib_doc = parse_macro_file(os.path.join(self.FIXTURES_DIR, "valid_multi_macro_lib.mac"))
        self.assertEqual([m.name for m in lib_doc.macros], ["prep_dh", "mod_stat"])

    def test_malformed_fixture_degrades_gracefully_and_round_trips(self):
        from dmstudio.macro import ExtraBlock, OpsysBlock, RawStatement, parse_macro_file

        path = os.path.join(self.FIXTURES_DIR, "malformed_partial.mac")
        with open(path, "r", encoding="utf-8") as f:
            raw_lines = f.read().splitlines()

        doc = parse_macro_file(path)
        self.assertEqual(doc.to_lines(), raw_lines)
        self.assertGreaterEqual(len(doc.diagnostics), 4)
        self.assertTrue(any(isinstance(n, RawStatement) and n.diagnostics for n in doc.preamble))
        self.assertEqual(len(doc.macros), 1)
        blk = doc.macros[0]
        self.assertFalse(blk.closed)
        self.assertTrue(any(isinstance(s, ExtraBlock) and not s.terminated for s in blk.statements))
        self.assertTrue(any(isinstance(s, OpsysBlock) and not s.terminated for s in blk.statements))

    def test_synthetic_fixtures_privacy_hygiene(self):
        import re

        self.assertTrue(os.path.isdir(self.FIXTURES_DIR))
        fixture_files = sorted(
            f for f in os.listdir(self.FIXTURES_DIR)
            if os.path.isfile(os.path.join(self.FIXTURES_DIR, f))
        )
        self.assertGreaterEqual(len(fixture_files), 5)

        win_drive_re = re.compile(r"[A-Za-z]:[\\/]")
        unc_path_re = re.compile(r"\\\\[A-Za-z0-9_.-]+")
        proprietary_re = re.compile(
            r"\b(netapp\d*|mri_ptvi|mrmr_ptvi|ptvi|sorowako|pomalaa|bahodopi|mind\s*id|vale)\b",
            re.IGNORECASE,
        )

        for fname in fixture_files:
            path = os.path.join(self.FIXTURES_DIR, fname)
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIsNone(
                win_drive_re.search(content),
                f"Absolute Windows drive path found in synthetic fixture {fname}",
            )
            self.assertIsNone(
                unc_path_re.search(content),
                f"UNC/NAS path found in synthetic fixture {fname}",
            )
            self.assertIsNone(
                proprietary_re.search(content),
                f"Proprietary/site identifier found in synthetic fixture {fname}",
            )

    def test_model_and_parser_have_no_com_or_notebook_builder_deps(self):
        import ast
        import subprocess
        import sys

        forbidden_everywhere = (
            "notebook_builder",
            "NotebookBuilder",
            "nbformat",
            "win32com",
            "initialize",
            "dmcommands",
            "dmfiles",
        )
        for rel_path in ("dmstudio/macro/model.py", "dmstudio/macro/parser.py"):
            full_path = os.path.join(_PROJECT_ROOT, rel_path)
            with open(full_path, "r", encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=rel_path)
            # Top-level imports must also be free of converter/codegen dependencies
            for node in tree.body:
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn("converter", alias.name, f"{rel_path} top-level imports {alias.name}")
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    self.assertNotIn("converter", mod, f"{rel_path} top-level imports from {mod}")
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        for bad in forbidden_everywhere:
                            self.assertNotIn(bad, alias.name, f"{rel_path} imports {alias.name}")
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    for bad in forbidden_everywhere:
                        self.assertNotIn(bad, mod, f"{rel_path} imports from {mod}")
                        for alias in node.names:
                            self.assertNotIn(bad, alias.name, f"{rel_path} imports {alias.name}")
                    if rel_path.endswith("parser.py"):
                        self.assertNotIn("converter", mod, f"{rel_path} imports from {mod}")

        env = os.environ.copy()
        env["PYTHONPATH"] = _PROJECT_ROOT
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "import sys; "
                    "import dmstudio.macro.model; "
                    "import dmstudio.macro.parser; "
                    "forbidden = ('win32com', 'dmstudio.initialize', 'dmstudio.dm_io'); "
                    "leaked = [m for m in forbidden if m in sys.modules]; "
                    "assert not leaked, f'Forbidden modules imported: {leaked}'"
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
            f"Isolation check failed.\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )



if __name__ == "__main__":
    unittest.main()
