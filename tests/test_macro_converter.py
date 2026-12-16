'''
tests/test_macro_converter.py
-----------------------------

Offline unit tests for dmstudio.macro.converter (PRD #22 / Issue #27).
'''

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest


_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_FIXTURES_DIR = os.path.join(_PROJECT_ROOT, 'tests', 'fixtures', 'macros')


class TestMacroConverterSlice1(unittest.TestCase):
    '''Core exports, ProcessCall via command_registry, !LET/$VAR#, and ast.parse().'''

    def test_exports_and_basic_process_translation(self):
        import dmstudio
        from dmstudio import (
            macro_file_to_notebook as root_file_to_nb,
            macro_file_to_python as root_file_to_py,
            macro_to_notebook as root_to_nb,
            macro_to_python as root_to_py,
        )
        from dmstudio.macro import (
            ConversionResult,
            ConversionWarning,
            macro_file_to_notebook,
            macro_file_to_python,
            macro_to_notebook,
            macro_to_python,
            parse_macro,
        )

        self.assertIs(root_to_py, macro_to_python)
        self.assertIs(root_file_to_py, macro_file_to_python)
        self.assertIs(root_to_nb, macro_to_notebook)
        self.assertIs(root_file_to_nb, macro_file_to_notebook)
        for name in (
            'macro_to_python',
            'macro_file_to_python',
            'macro_to_notebook',
            'macro_file_to_notebook',
        ):
            self.assertIn(name, dmstudio.__all__)

        mac = (
            "!START dh_prep, Sort and copy\n"
            "!LET $IN_COL#=t_collars\n"
            "!LET $PREF#=t_dh\n"
            "!LET $CNT#={INT(1+2)}\n"
            "!MGSORT &IN($IN_COL#),&OUT($PREF#_srt),\n"
            "        *KEY1(BHID),*KEY2(FROM),@ORDER=1.0,@KEYSFRST=1.0\n"
            "!COPY &IN($PREF#_srt),&OUT(t_out),{ZONE == 1}\n"
            "!END\n"
        )

        res = macro_to_python(mac)
        self.assertIsInstance(res, ConversionResult)
        self.assertIsInstance(res.code, str)
        self.assertIsNone(res.notebook)
        self.assertEqual(res.warnings, [])
        self.assertGreaterEqual(res.stats['translated_processes'], 2)

        # Valid Python AST
        ast.parse(res.code)

        # Expected variable & f-string translations
        self.assertIn("in_col = 't_collars'", res.code)
        self.assertIn("pref = 't_dh'", res.code)
        self.assertIn("cnt = int(1 + 2)", res.code)
        self.assertIn("cmd.mgsort(", res.code)
        self.assertIn("in_i=in_col", res.code)
        self.assertIn("out_o=f'{pref}_srt'", res.code)
        self.assertIn("keys_f=['BHID', 'FROM']", res.code)
        self.assertIn("order_p=1.0", res.code)
        self.assertIn("cmd.copy(", res.code)
        self.assertIn("retrieval='ZONE == 1'", res.code)

        # MacroDocument.to_python() parity
        doc_res = parse_macro(mac).to_python()
        self.assertEqual(doc_res.code, res.code)

        # MacroBuilder -> MacroParser -> MacroLinter -> MacroConverter retrieval round-trip
        from dmstudio.macro import MacroBuilder, lint_macro

        mb = MacroBuilder('ret_rt', description='Retrieval round-trip', locdboff=False)
        mb.cmd.copy(in_i='t_mod1', out_o='t_c_0_3', retrieval='AU >= 0.3')
        mac_rt = mb.render()
        self.assertIn('!COPY &IN(t_mod1),&OUT(t_c_0_3),{AU >= 0.3}', mac_rt)
        self.assertEqual(lint_macro(mac_rt).error_count, 0)
        doc_rt = parse_macro(mac_rt)
        proc_rt = doc_rt.macros[0].statements[0]
        self.assertEqual(proc_rt.retrieval, 'AU >= 0.3')
        self.assertEqual(proc_rt.positional_args, [])
        conv_rt = doc_rt.to_python(strict=True)
        ast.parse(conv_rt.code)
        self.assertIn("retrieval='AU >= 0.3'", conv_rt.code)

        # Save to disk
        tmp = tempfile.mkdtemp()
        try:
            out_py = os.path.join(tmp, 'converted.py')
            saved_path = res.save(out_py)
            self.assertEqual(saved_path, os.path.abspath(out_py))
            self.assertTrue(os.path.isfile(out_py))
            with open(out_py, 'r', encoding='utf-8') as f:
                ast.parse(f.read())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestMacroConverterSlice2(unittest.TestCase):
    '''!EXTRA, !PROTOM, !INPFIL, !OUTPUT, and structured !IF/!ELSEIF/!ELSE/!ENDIF.'''

    def test_extra_protom_inpfil_and_output_wrappers(self):
        from dmstudio.macro import macro_file_to_python

        fixture = os.path.join(_FIXTURES_DIR, 'valid_extra_protom_inpfil.mac')
        res = macro_file_to_python(fixture)
        ast.parse(res.code)

        # !PROTOM -> files.protom(...)
        self.assertIn("files.protom(", res.code)
        self.assertIn("out_o='t_proto'", res.code)
        self.assertIn("rotmod_p=0", res.code)
        self.assertIn("100.0", res.code)

        # !INPFIL -> inpfil wrapper (special.inpfil or files.inpfil)
        self.assertIn("inpfil(", res.code)
        self.assertIn("out_o='t_cutoff'", res.code)

        # !EXTRA -> cmd.extra(..., expression=[...])
        self.assertIn("cmd.extra(", res.code)
        self.assertIn("in_i='t_assays'", res.code)
        self.assertIn("out_o='t_asy_flg'", res.code)
        self.assertIn("expression=[", res.code)
        self.assertIn('MAT_CLS;a8 = "WASTE"', res.code)
        self.assertIn("ERASE(DENSITY)", res.code)

        # !OUTPUT -> cmd.output(..., arguments=...)
        self.assertIn("cmd.output(", res.code)
        self.assertIn("in_i='t_asy_flg'", res.code)
        self.assertIn("csv_p=1.0", res.code)
        self.assertIn("t_asy_flg_export.csv", res.code)

    def test_structured_if_elseif_else_and_single_line_let(self):
        from dmstudio.macro import macro_to_python

        mac = (
            "!START branch_ok\n"
            "!LET $FLAG#=1\n"
            "!LET $SUB#=2\n"
            "!IF $FLAG# = 1, $SUB# <> 0, THEN\n"
            "  !IF $SUB# = 2, THEN\n"
            "    !COPY &IN(t_collars),&OUT(t_sub)\n"
            "  !ENDIF\n"
            "!ELSEIF $FLAG# = 2, THEN\n"
            "  !LET $MODE#=ALT\n"
            "!ELSE\n"
            "  !COPY &IN(t_collars),&OUT(t_default)\n"
            "!ENDIF\n"
            "!IF $FLAG#=1, $SUB#=2, LET $DONE#=1\n"
            "!END\n"
        )
        res = macro_to_python(mac, strict=True)
        ast.parse(res.code)
        self.assertEqual(res.warnings, [])
        self.assertIn("if flag == 1 and sub != 0:", res.code)
        self.assertIn("if sub == 2:", res.code)
        self.assertIn("elif flag == 2:", res.code)
        self.assertIn("mode = 'ALT'", res.code)
        self.assertIn("else:", res.code)
        self.assertIn("if flag == 1 and sub == 2:", res.code)
        self.assertIn("done = 1", res.code)


class TestMacroConverterSlice3(unittest.TestCase):
    '''Multi-macro scoping, !RUN/!XRUN, lossless degradation, and strict=True.'''

    def test_multi_macro_scoping_macro_name_filter_and_run_mapping(self):
        from dmstudio.macro import macro_file_to_python, macro_to_python

        lib_path = os.path.join(_FIXTURES_DIR, 'valid_multi_macro_lib.mac')
        res_all = macro_file_to_python(lib_path, strict=True)
        ast.parse(res_all.code)
        self.assertEqual(res_all.warnings, [])
        self.assertEqual(res_all.stats['converted_macros'], 2)
        self.assertIn("def prep_dh(", res_all.code)
        self.assertIn("def mod_stat(", res_all.code)
        self.assertIn("cmd.stats(", res_all.code)
        self.assertIn("fields_f=['AU', 'CU']", res_all.code)

        # macro_name filtering
        res_one = macro_file_to_python(lib_path, macro_name='mod_stat', strict=True)
        ast.parse(res_one.code)
        self.assertEqual(res_one.stats['converted_macros'], 1)
        self.assertNotIn("def prep_dh(", res_one.code)
        self.assertIn("def mod_stat(", res_one.code)

        with self.assertRaises(ValueError):
            macro_file_to_python(lib_path, macro_name='does_not_exist')

        # Same-file !RUN vs external !RUN / !XRUN (no disk crawling)
        mac = (
            "!START driver\n"
            "!RUN helper\n"
            "!RUN nonexistent_external_sub\n"
            "!XRUN other_lib.mac,sub_task\n"
            "!END\n\n"
            "!START helper\n"
            "!COPY &IN(t_a),&OUT(t_b)\n"
            "!END\n"
        )
        res_run = macro_to_python(mac)
        ast.parse(res_run.code)
        self.assertIn("helper(cmd, files, oScript)", res_run.code)
        # main() calls entry point driver(), not helper() redundantly
        main_section = res_run.code.split("def main():", 1)[1]
        self.assertIn("driver(cmd, files, oScript)", main_section)
        self.assertNotIn("helper(cmd, files, oScript)", main_section)

        ext_warnings = [w for w in res_run.warnings if w.code == 'EXTERNAL_RUN']
        self.assertEqual(len(ext_warnings), 2)
        self.assertIn("# TODO (line 3)", res_run.code)
        self.assertIn("# TODO (line 4)", res_run.code)

    def test_lossless_degradation_and_strict_mode(self):
        from dmstudio.macro import (
            ConversionWarning,
            MacroConversionError,
            macro_file_to_python,
            macro_to_python,
        )

        # Fixture with !FILE, !IF..GOTO, !LABEL, !FIELD, !ECHO, !PICREC, !OPSYS
        cf_path = os.path.join(_FIXTURES_DIR, 'valid_control_flow_and_opsys.mac')
        res_cf = macro_file_to_python(cf_path)
        ast.parse(res_cf.code)
        self.assertGreater(len(res_cf.warnings), 0)
        self.assertTrue(all(isinstance(w, ConversionWarning) for w in res_cf.warnings))
        for expected_line_ref in ('# TODO (line 7)', '# TODO (line 8)', '# TODO (line 12)', '# TODO (line 13)', '# TODO (line 16)', '# TODO (line 23)'):
            self.assertIn(expected_line_ref, res_cf.code)
        self.assertIn("DEL t_zone_*.dm", res_cf.code)
        self.assertIn("AU >= 0.5 AND ZONE == 1", res_cf.code)

        # Interactive processes, !SCREEN, !PROMPT, !GOSUB, !ONERR, unknown process
        mac = (
            "!START mixed_legacy\n"
            "!ONERR GOTO ERR_H\n"
            "!GOSUB SUB_R\n"
            "!SCREEN\n"
            "Enter cutoff:\n"
            "!PROMPT 1,2\n"
            "0 Cutoffs\n"
            "!INTEXT &OUT(t_pts)\n"
            "!DIR &OUT(t_list),t_?\n"
            "!ERR_H:\n"
            "!END\n"
        )
        res = macro_to_python(mac)
        ast.parse(res.code)
        codes = {w.code for w in res.warnings}
        self.assertIn('INTERACTIVE_PROCESS', codes)
        self.assertIn('INTERACTIVE_DIRECTIVE', codes)
        self.assertIn('UNKNOWN_PROCESS', codes)
        self.assertIn("oScript.Parsecommand('dir &out=t_list t_?')", res.code)
        self.assertIn("# TODO (line 2)", res.code)
        self.assertIn("!ONERR GOTO ERR_H", res.code)
        self.assertIn("# TODO (line 3)", res.code)
        self.assertIn("!GOSUB SUB_R", res.code)
        self.assertIn("Human Checkpoint", res.code)

        # strict=True raises MacroConversionError
        with self.assertRaises(MacroConversionError):
            macro_to_python(mac, strict=True)


class TestMacroConverterSlice4(unittest.TestCase):
    '''NotebookBuilder conversion, cell grouping, Human Checkpoints, and isolation.'''

    def test_notebook_cell_mapping_and_ipynb_validity(self):
        import nbformat
        from dmstudio.macro import macro_to_notebook, parse_macro

        mac = (
            "!START dh_nb, Drillhole notebook\n"
            "# Step 1: Configure input table names\n"
            "# Using standard sandbox tables\n"
            "!LET $IN_COL#=t_collars\n"
            "!LET $OUT_COL#=t_col_srt\n"
            "!MGSORT &IN($IN_COL#),&OUT($OUT_COL#),*KEY1(BHID),@ORDER=1.0\n"
            "!IF $IN_COL# = t_collars, THEN\n"
            "  !COPY &IN($OUT_COL#),&OUT(t_col_cp)\n"
            "!ENDIF\n"
            "!END\n"
        )

        res = macro_to_notebook(mac, title='Drillhole Prep', strict=True)
        self.assertIsNone(res.code)
        self.assertIsNotNone(res.notebook)
        self.assertEqual(res.warnings, [])
        self.assertEqual(res.stats['target'], 'notebook')

        nb_obj = nbformat.from_dict(res.notebook)
        nbformat.validate(nb_obj)

        cells = res.notebook['cells']
        # Every code cell must parse cleanly as Python
        code_cells = [''.join(c['source']) for c in cells if c['cell_type'] == 'code']
        md_cells = [''.join(c['source']) for c in cells if c['cell_type'] == 'markdown']
        for cc in code_cells:
            ast.parse(cc)

        # Contiguous comments grouped into one Markdown cell
        self.assertTrue(
            any('Step 1: Configure input table names' in m and 'Using standard sandbox tables' in m for m in md_cells),
            f'Expected grouped comment markdown cell, got: {md_cells}',
        )

        # Contiguous !LET assignments grouped into one setup cell
        self.assertTrue(
            any("in_col = 't_collars'" in c and "out_col = 't_col_srt'" in c for c in code_cells),
            f'Expected grouped !LET setup cell, got: {code_cells}',
        )

        # One code cell per top-level process call and one for the if block
        self.assertTrue(any('cmd.mgsort(' in c and 'cmd.copy(' not in c for c in code_cells))
        self.assertTrue(any("if in_col == 't_collars':" in c and 'cmd.copy(' in c for c in code_cells))

        # MacroDocument.to_notebook parity and .save()
        doc_nb = parse_macro(mac).to_notebook(title='Drillhole Prep', strict=True)
        self.assertEqual(len(doc_nb.notebook['cells']), len(cells))

        tmp = tempfile.mkdtemp()
        try:
            nb_path = os.path.join(tmp, 'out.ipynb')
            saved = res.save(nb_path)
            self.assertEqual(saved, os.path.abspath(nb_path))
            with open(nb_path, 'r', encoding='utf-8') as f:
                loaded = json.load(f)
            self.assertEqual(loaded['nbformat'], 4)
            nbformat.validate(nbformat.from_dict(loaded))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_notebook_multi_macro_checkpoints_and_stubs(self):
        from dmstudio.macro import MacroConversionError, macro_to_notebook

        mac = (
            "!START main_nb, Primary routine\n"
            "!RUN sub_nb\n"
            "!XRUN ext_file.mac,ext_mac\n"
            "!SCREEN\n"
            "Enter parameter:\n"
            "!INTEXT &OUT(t_pts)\n"
            "!DIR &OUT(t_list),t_?\n"
            "!GOTO DONE\n"
            "!DONE:\n"
            "!END\n\n"
            "!START sub_nb, Helper section\n"
            "!COPY &IN(t_a),&OUT(t_b)\n"
            "!END\n"
        )
        res = macro_to_notebook(mac)
        cells = res.notebook['cells']
        md_cells = [''.join(c['source']) for c in cells if c['cell_type'] == 'markdown']
        code_cells = [''.join(c['source']) for c in cells if c['cell_type'] == 'code']

        for cc in code_cells:
            ast.parse(cc)

        # Macro sections in Markdown
        self.assertTrue(any('Macro: main_nb' in m for m in md_cells))
        self.assertTrue(any('Macro: sub_nb' in m for m in md_cells))

        # Human Checkpoint Markdown cells for !SCREEN and !INTEXT
        checkpoint_mds = [m for m in md_cells if 'Human Checkpoint' in m]
        self.assertGreaterEqual(len(checkpoint_mds), 2)

        # Same-file !RUN references section, external !XRUN emits # TODO + warning
        self.assertTrue(any('sub_nb' in (c + m) for c in code_cells for m in md_cells))
        self.assertTrue(any('# TODO (line 3)' in c for c in code_cells))
        self.assertTrue(any("oScript.Parsecommand('dir &out=t_list t_?')" in c for c in code_cells))
        self.assertTrue(any('# TODO (line 8)' in c for c in code_cells))

        # macro_name filter on notebook
        res_filtered = macro_to_notebook(mac, macro_name='sub_nb', strict=True)
        self.assertEqual(res_filtered.stats['converted_macros'], 1)
        filtered_mds = [''.join(c['source']) for c in res_filtered.notebook['cells'] if c['cell_type'] == 'markdown']
        self.assertFalse(any('Macro: main_nb' in m for m in filtered_mds))
        self.assertTrue(any('Macro: sub_nb' in m for m in filtered_mds))

        with self.assertRaises(MacroConversionError):
            macro_to_notebook(mac, strict=True)

    def test_model_parser_and_macro_dependency_isolation(self):
        # 1. Static AST verification that model.py and parser.py have no top-level
        #    NotebookBuilder or codegen (converter) imports.
        for rel in ('dmstudio/macro/model.py', 'dmstudio/macro/parser.py'):
            fpath = os.path.join(_PROJECT_ROOT, rel)
            with open(fpath, 'r', encoding='utf-8') as fh:
                tree = ast.parse(fh.read(), filename=fpath)
            for node in tree.body:
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn('notebook_builder', alias.name)
                        self.assertNotIn('converter', alias.name)
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ''
                    self.assertNotIn('notebook_builder', mod)
                    self.assertNotIn('converter', mod)

        # 2. Subprocess runtime check: loading model.py + parser.py directly never loads
        #    NotebookBuilder or converter, and importing dmstudio.macro never imports win32com.
        env = os.environ.copy()
        env['PYTHONPATH'] = _PROJECT_ROOT
        iso_script = "\n".join([
            'import importlib.util, os, sys, types',
            'root = os.environ["PYTHONPATH"]',
            'dm_pkg = types.ModuleType("dmstudio")',
            'dm_pkg.__path__ = [os.path.join(root, "dmstudio")]',
            'mac_pkg = types.ModuleType("dmstudio.macro")',
            'mac_pkg.__path__ = [os.path.join(root, "dmstudio", "macro")]',
            'sys.modules["dmstudio"] = dm_pkg',
            'sys.modules["dmstudio.macro"] = mac_pkg',
            'for mod_name in ("model", "parser"):',
            '    spec = importlib.util.spec_from_file_location(f"dmstudio.macro.{mod_name}", os.path.join(root, "dmstudio", "macro", f"{mod_name}.py"))',
            '    mod = importlib.util.module_from_spec(spec)',
            '    sys.modules[spec.name] = mod',
            '    spec.loader.exec_module(mod)',
            'sys.modules["dmstudio.macro.parser"].parse_macro("!START a\\n!COPY &IN(x),&OUT(y)\\n!END")',
            'assert "dmstudio.notebook_builder" not in sys.modules, "notebook_builder leaked"',
            'assert "dmstudio.macro.converter" not in sys.modules, "converter leaked"',
            'assert "win32com" not in sys.modules, "win32com leaked"',
        ])
        proc = subprocess.run(
            [sys.executable, '-c', iso_script],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f'Isolated model/parser check failed.\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}',
        )

        proc_pkg = subprocess.run(
            [
                sys.executable,
                '-c',
                (
                    'import sys, dmstudio, dmstudio.macro; '
                    'assert "win32com" not in sys.modules, "win32com leaked into dmstudio.macro"'
                ),
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc_pkg.returncode,
            0,
            f'Package zero-COM check failed.\nSTDOUT:\n{proc_pkg.stdout}\nSTDERR:\n{proc_pkg.stderr}',
        )

    def test_all_fixture_macros_convert_to_valid_python_and_notebooks(self):
        import nbformat
        from dmstudio.macro import (
            MacroConversionError,
            macro_file_to_notebook,
            macro_file_to_python,
        )

        fixtures = sorted(f for f in os.listdir(_FIXTURES_DIR) if f.endswith('.mac'))
        self.assertGreaterEqual(len(fixtures), 5)

        for fname in fixtures:
            fpath = os.path.join(_FIXTURES_DIR, fname)
            with self.subTest(fixture=fname):
                py_res = macro_file_to_python(fpath)
                ast.parse(py_res.code)

                nb_res = macro_file_to_notebook(fpath)
                nbformat.validate(nbformat.from_dict(nb_res.notebook))
                for cell in nb_res.notebook['cells']:
                    if cell['cell_type'] == 'code':
                        ast.parse(''.join(cell['source']))

        malformed_path = os.path.join(_FIXTURES_DIR, 'malformed_partial.mac')
        mal_py = macro_file_to_python(malformed_path)
        warning_codes = {w.code for w in mal_py.warnings}
        self.assertIn('UNCLOSED_MACRO_BLOCK', warning_codes)
        self.assertIn('UNTERMINATED_EXTRA_BLOCK', warning_codes)
        self.assertIn('UNSUPPORTED_OPSYS_BLOCK', warning_codes)
        self.assertIn('MALFORMED_STATEMENT', warning_codes)
        with self.assertRaises(MacroConversionError):
            macro_file_to_python(malformed_path, strict=True)


if __name__ == '__main__':
    unittest.main()
