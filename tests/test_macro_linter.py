'''
tests/test_macro_linter.py
--------------------------

Offline unit tests for dmstudio.macro.linter and MacroBuilder/MacroLibrary
lint integration (PRD #22 / Issue #26).
'''

import os
import subprocess
import sys
import unittest


_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_FIXTURES_DIR = os.path.join(_PROJECT_ROOT, 'tests', 'fixtures', 'macros')


class TestMacroLinterCoreAndFixtures(unittest.TestCase):
    '''Exports, COM isolation, and positive 0-error synthetic fixtures.'''

    def test_exports_and_com_isolation(self):
        import dmstudio
        from dmstudio import MacroLinter, lint_macro, lint_macro_file
        from dmstudio.macro import (
            LintDiagnostic,
            LintReport,
            MacroLinter as MacroPkgLinter,
            lint_macro as macro_lint_macro,
            lint_macro_file as macro_lint_macro_file,
        )

        self.assertIs(MacroLinter, MacroPkgLinter)
        self.assertIs(lint_macro, macro_lint_macro)
        self.assertIs(lint_macro_file, macro_lint_macro_file)
        for sym in ('MacroLinter', 'lint_macro', 'lint_macro_file'):
            self.assertIn(sym, dmstudio.__all__)

        self.assertIsNotNone(LintDiagnostic)
        self.assertIsNotNone(LintReport)

        env = os.environ.copy()
        env['PYTHONPATH'] = _PROJECT_ROOT
        proc = subprocess.run(
            [
                sys.executable,
                '-c',
                (
                    'import sys; '
                    'from dmstudio import MacroLinter, lint_macro, lint_macro_file; '
                    'from dmstudio.macro.linter import LintReport, LintDiagnostic; '
                    "forbidden = ('win32com', 'dmstudio.initialize', 'dmstudio.dm_io'); "
                    'leaked = [m for m in forbidden if m in sys.modules]; '
                    "assert not leaked, f'Forbidden modules imported: {leaked}'"
                ),
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_positive_valid_fixtures_have_zero_errors(self):
        from dmstudio.macro import LintDiagnostic, LintReport, lint_macro, lint_macro_file

        valid_fixtures = (
            'valid_sort_copy.mac',
            'valid_extra_protom_inpfil.mac',
            'valid_control_flow_and_opsys.mac',
            'valid_multi_macro_lib.mac',
        )
        for fname in valid_fixtures:
            path = os.path.join(_FIXTURES_DIR, fname)
            with self.subTest(fixture=fname):
                report = lint_macro_file(path)
                self.assertIsInstance(report, LintReport)
                self.assertTrue(report.is_valid, f'{fname} errors: {report.errors}')
                self.assertEqual(report.error_count, 0)
                self.assertEqual(report.errors, [])
                self.assertEqual(report.source_path, path)
                self.assertGreater(report.line_count, 0)
                self.assertGreaterEqual(len(report.macro_names), 1)
                for diag in report.diagnostics:
                    self.assertIsInstance(diag, LintDiagnostic)
                    self.assertIn(diag.severity, ('error', 'warning', 'info'))
                report_dict = report.to_dict()
                self.assertTrue(report_dict['valid'])
                self.assertEqual(report_dict['error_count'], 0)

        # Inline clean macro produces 0 errors, 0 warnings, 0 infos
        clean_text = (
            '!START clean_dh Sort and copy collars\n'
            '!LOCDBOFF\n'
            '!LET $IN#=t_collars\n'
            '!MGSORT &IN($IN#),&OUT(t_sorted),*KEY1(BHID),@ORDER=1.0\n'
            '!COPY &IN(t_sorted),&OUT(t_out)\n'
            '!END\n'
        )
        clean_report = lint_macro(clean_text)
        self.assertTrue(clean_report.is_valid)
        self.assertEqual(clean_report.diagnostics, [])


class TestMacroLinterErrorRules(unittest.TestCase):
    '''Error-severity rules: limits, structure, myth directives, inline blocks, labels, schemas.'''

    def test_line_length_tab_and_macro_name_errors(self):
        from dmstudio.macro import lint_macro

        long_comment = '# ' + ('A' * 260)
        text = (
            '!START too_long_name Invalid macro name over 8 chars\n'
            '\t!COPY &IN(t_collars),&OUT(t_out)\n'
            f'{long_comment}\n'
            '!END\n'
        )
        report = lint_macro(text)
        self.assertFalse(report.is_valid)
        codes = {(d.code, d.severity, d.line) for d in report.errors}
        self.assertIn(('MACRO_NAME_TOO_LONG', 'error', 1), codes)
        self.assertIn(('TAB_CHARACTER', 'error', 2), codes)
        self.assertIn(('LINE_TOO_LONG', 'error', 3), codes)

        bad_char_report = lint_macro('!START @bad\n!END\n')
        self.assertTrue(any(d.code == 'INVALID_MACRO_NAME' and d.severity == 'error' for d in bad_char_report.errors))

        comma_report = lint_macro('!START bad_mac, Attached comma\n!END\n')
        self.assertTrue(
            any(d.code == 'INVALID_MACRO_NAME' and d.severity == 'error' and 'comma' in d.message.lower()
                for d in comma_report.errors)
        )

    def test_unmatched_start_end_and_if_endif_errors(self):
        from dmstudio.macro import lint_macro

        text = (
            '!END\n'
            '!START blk_err\n'
            '!ENDIF\n'
            '!IF $A#=1, THEN\n'
            '!COPY &IN(t_collars),&OUT(t_out)\n'
        )
        report = lint_macro(text)
        err_codes = {d.code for d in report.errors}
        self.assertIn('UNEXPECTED_END', err_codes)
        self.assertIn('UNEXPECTED_IF_BRANCH', err_codes)
        self.assertIn('UNCLOSED_IF_BLOCK', err_codes)
        self.assertIn('UNCLOSED_MACRO_BLOCK', err_codes)

    def test_myth_directives_rejected_as_errors(self):
        from dmstudio.macro import lint_macro

        for myth in ('!LOCVAR', '!LOOP', '!ENDLOOP', '!RUNMAC', '!ENDM', '!ECHOON', '!ECHOOFF', '!WAIT', '!STOP'):
            with self.subTest(myth=myth):
                text = f'!START myth_t\n{myth} arg1\n!END\n'
                report = lint_macro(text)
                self.assertFalse(report.is_valid)
                myth_errs = [d for d in report.errors if d.code == 'MYTH_DIRECTIVE']
                self.assertEqual(len(myth_errs), 1)
                self.assertEqual(myth_errs[0].line, 2)
                self.assertTrue(myth_errs[0].hint)

    def test_missing_go_in_extra_and_bare_bang_in_inpfil_dd(self):
        from dmstudio.macro import lint_macro

        # EXTRA with IF/END but missing GO
        bad_extra = (
            '!START bad_ext\n'
            '!EXTRA &IN(t_assays),&OUT(t_out)\n'
            'IF (AU > 1.0)\n'
            '  FLAG = 1\n'
            'END\n'
            '!END\n'
        )
        ext_report = lint_macro(bad_extra)
        self.assertFalse(ext_report.is_valid)
        self.assertTrue(
            any(d.code == 'UNTERMINATED_EXTRA_BLOCK' and d.line == 2 for d in ext_report.errors)
        )

        # INPFIL using bare '!' as Data Definition terminator instead of ']'
        bad_inpfil = (
            '!START bad_inp\n'
            '!INPFIL &OUT(t_cutoff)\n'
            'ZONE N Y 0\n'
            '!\n'
            'ok\n'
            '\n'
            '1\n'
            '!\n'
            '!END\n'
        )
        inp_report = lint_macro(bad_inpfil)
        self.assertFalse(inp_report.is_valid)
        self.assertTrue(
            any(d.code == 'INPFIL_BANG_IN_DD' and d.severity == 'error' for d in inp_report.errors),
            f'Expected INPFIL_BANG_IN_DD error, got: {inp_report.diagnostics}',
        )

    def test_undefined_goto_gosub_and_if_goto_labels(self):
        from dmstudio.macro import lint_macro

        text = (
            '!START lbl_err\n'
            '!TOP:\n'
            '!GOTO MISSING_LBL\n'
            '!GOSUB NO_SUB\n'
            '!IF $A#=1, GOTO top\n'  # case mismatch vs !TOP:
            '!END\n'
        )
        report = lint_macro(text)
        self.assertFalse(report.is_valid)
        undef = [d for d in report.errors if d.code == 'UNDEFINED_LABEL']
        self.assertEqual([d.line for d in undef], [3, 4, 5])
        self.assertTrue(any('case-sensitive' in d.hint.lower() for d in undef if d.line == 5))

        # Valid label inside block and colon-less label target
        valid_lbls = (
            '!START lbl_ok\n'
            '!LET $A#=1\n'
            '!IF $A#=1, GOSUB SUB1\n'
            '!GOTO DONE\n'
            '!SUB1:\n'
            '!RETURN\n'
            '!DONE\n'
            '!END\n'
        )
        ok_report = lint_macro(valid_lbls)
        self.assertTrue(ok_report.is_valid, ok_report.errors)

    def test_missing_required_process_parameters_via_command_registry(self):
        from dmstudio.macro import lint_macro

        text = (
            '!START req_err\n'
            '!COPY &IN(t_collars)\n'
            '!MGSORT &OUT(t_sorted),*KEY1(BHID)\n'
            '!EXTRA &IN(t_assays)\n'
            'AU2 = AU * 2\n'
            'GO\n'
            '!PROTOM\n'
            'N\nN\n0\n0\n0\n10\n10\n10\n1\n1\n1\n'
            '!END\n'
        )
        report = lint_macro(text)
        self.assertFalse(report.is_valid)
        missing = [d for d in report.errors if d.code == 'MISSING_REQUIRED_PARAM']
        self.assertEqual([d.line for d in missing], [2, 3, 4, 7])
        self.assertIn('OUT', missing[0].message)
        self.assertIn('IN', missing[1].message)
        self.assertIn('OUT', missing[2].message)
        self.assertIn('OUT', missing[3].message)


class TestMacroLinterWarningAndInfoRules(unittest.TestCase):
    '''Warning-severity and info-severity rules backed by command_registry and capabilities.'''

    def test_unknown_param_unknown_process_and_interactive_hazards(self):
        from dmstudio.macro import lint_macro

        text = (
            '!START warn_cmd\n'
            '!COPY &IN(t_collars),&OUT(t_out),&BOGUS(x),*BADF(AU),@NOPE=1\n'
            '!MYSUPERPROC &IN(t_collars)\n'
            '!INTEXT &OUT(t_pts)\n'
            '!DMEDIT &IN(t_out)\n'
            '!SCREEN\n'
            '   title:\n'
            'text:"Test"\n'
            '!PROMPT\n'
            '0 Press enter\n'
            '!END\n'
        )
        report = lint_macro(text)
        self.assertTrue(report.is_valid, f'Warnings should not be errors: {report.errors}')
        warn_codes = [d.code for d in report.warnings]
        self.assertEqual(warn_codes.count('UNKNOWN_PARAM'), 3)
        self.assertIn('UNKNOWN_PROCESS', warn_codes)
        self.assertEqual(warn_codes.count('INTERACTIVE_PROCESS'), 2)
        self.assertEqual(warn_codes.count('INTERACTIVE_DIRECTIVE'), 2)

    def test_uninitialized_vars_sysfile_length_and_backslash_outside_opsys(self):
        from dmstudio.macro import lint_macro

        long_sysfile = 'very_long_folder_name/' + ('a' * 40) + '.mac'
        text = (
            '!START warn_hyg\n'
            '!LET $OK_VAR#=t_collars\n'
            '!FILE $EXIST#=$OK_VAR#\n'
            '!COPY &IN($OK_VAR#),&OUT($MISSING_VAR#)\n'
            '!COPY &IN(sub\\t_collars),&OUT(t_out)\n'
            '!XRUN SUBMAC\n'
            f'SYSFILE>{long_sysfile}\n'
            f'!VARLOAD {long_sysfile}\n'
            '!OPSYS\n'
            'DEL sub\\t_*.dm\n'
            'EXIT\n'
            '!END\n'
        )
        report = lint_macro(text)
        self.assertTrue(report.is_valid, report.errors)
        warns = {(d.code, d.line) for d in report.warnings}
        self.assertIn(('UNINITIALIZED_VAR', 4), warns)
        self.assertIn(('BACKSLASH_OUTSIDE_OPSYS', 5), warns)
        self.assertIn(('SYSFILE_PATH_TOO_LONG', 7), warns)
        self.assertIn(('SYSFILE_PATH_TOO_LONG', 8), warns)
        # Backslash inside !OPSYS must NOT trigger BACKSLASH_OUTSIDE_OPSYS
        self.assertNotIn(('BACKSLASH_OUTSIDE_OPSYS', 10), warns)
        # Initialized $OK_VAR# must NOT trigger UNINITIALIZED_VAR
        self.assertFalse(any(d.code == 'UNINITIALIZED_VAR' and 'OK_VAR' in d.message for d in report.warnings))

    def test_info_rules_surface_hybrid_capability_hints(self):
        from dmstudio.macro import lint_macro

        repeated_stats = '\n'.join(
            f'!STATS &IN(t_mod1),&OUT(t_st_{i}),*F1(AU)' for i in range(1, 6)
        )
        text = (
            '!START hyb_hint\n'
            '!LOCDBOFF\n'
            '# Export results to Excel .xlsx chart via Python\n'
            f'{repeated_stats}\n'
            '!OUTPUT &IN(t_st_1),@CSV=1.0\n'
            'summary.csv\n'
            '!END\n'
        )
        report = lint_macro(text)
        self.assertTrue(report.is_valid)
        self.assertGreaterEqual(report.info_count, 1)
        self.assertTrue(any(d.code == 'HYBRID_CAPABILITY_HINT' and d.severity == 'info' for d in report.infos))


class TestMacroBuilderLintIntegration(unittest.TestCase):
    '''MacroBuilder.lint(), MacroBuilder.save(..., validate=True), and MacroLibrary equivalents.'''

    def test_builder_lint_and_validate_gated_save(self):
        import shutil
        import tempfile
        from dmstudio import MacroBuilder
        from dmstudio.macro import LintReport

        tmp_dir = tempfile.mkdtemp()
        try:
            clean = MacroBuilder('OK_MAC', description='Valid pipeline')
            in_var = clean.let('IN', 't_collars')
            clean.cmd.mgsort(in_i=in_var, out_o='t_sorted', keys_f=['BHID'])
            clean_rep = clean.lint()
            self.assertIsInstance(clean_rep, LintReport)
            self.assertTrue(clean_rep.is_valid)

            ok_path = os.path.join(tmp_dir, 'ok.mac')
            saved_path = clean.save(ok_path, validate=True)
            self.assertTrue(os.path.isfile(saved_path))

            bad = MacroBuilder('BAD_MAC')
            bad.goto('MISSING_TARGET')
            bad_rep = bad.lint()
            self.assertFalse(bad_rep.is_valid)
            self.assertTrue(any(d.code == 'UNDEFINED_LABEL' for d in bad_rep.errors))

            blocked_path = os.path.join(tmp_dir, 'blocked.mac')
            with self.assertRaises(ValueError):
                bad.save(blocked_path)  # validate=True by default
            self.assertFalse(os.path.exists(blocked_path))

            # Explicit validate=False bypasses the lint gate
            unvalidated_path = bad.save(blocked_path, validate=False)
            self.assertTrue(os.path.isfile(unvalidated_path))
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_library_lint_and_validate_gated_save(self):
        import shutil
        import tempfile
        from dmstudio import MacroLibrary

        tmp_dir = tempfile.mkdtemp()
        try:
            lib = MacroLibrary(header_comment='Library lint check')
            m1 = lib.macro('STEP1')
            m1.cmd.copy(in_i='t_collars', out_o='t_copy')
            m2 = lib.macro('STEP2')
            m2.raw('!LOCVAR $X=1')

            rep = lib.lint()
            self.assertFalse(rep.is_valid)
            self.assertTrue(any(d.code == 'MYTH_DIRECTIVE' for d in rep.errors))

            lib_path = os.path.join(tmp_dir, 'lib.mac')
            with self.assertRaises(ValueError):
                lib.save(lib_path, validate=True)
            self.assertFalse(os.path.exists(lib_path))

            saved_path = lib.save(lib_path, validate=False)
            self.assertTrue(os.path.isfile(saved_path))
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
