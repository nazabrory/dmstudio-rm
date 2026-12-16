'''
tests/test_macro_builder.py
---------------------------

Offline golden-snapshot unit tests for dmstudio.macro.builder
(MacroBuilder, MacroLibrary, MacroVar) — PRD #22 / Issue #24.
'''

import os
import shutil
import subprocess
import sys
import tempfile
import unittest


_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestMacroBuilderCore(unittest.TestCase):
    '''Core envelope, macroname validation, LOCDBOFF, comments, and exports.'''

    def test_exports_and_basic_envelope_with_defaults(self):
        import dmstudio
        from dmstudio import MacroBuilder, MacroLibrary
        from dmstudio.macro import (
            MacroBuilder as MacroPkgBuilder,
            MacroLibrary as MacroPkgLibrary,
            MacroVar,
        )

        self.assertIs(MacroBuilder, MacroPkgBuilder)
        self.assertIs(MacroLibrary, MacroPkgLibrary)
        self.assertIn('MacroBuilder', dmstudio.__all__)
        self.assertIn('MacroLibrary', dmstudio.__all__)
        self.assertTrue(issubclass(MacroVar, str))

        m = MacroBuilder('TOPO_CUT', description='Cut block model')
        m.comment('Header comment')
        rendered = m.render()

        expected = (
            '!START TOPO_CUT, Cut block model\n'
            '!LOCDBOFF\n'
            '# Header comment\n'
            '!END\n'
        )
        self.assertEqual(rendered, expected)

    def test_locdboff_opt_out_and_rem_comment_style(self):
        from dmstudio import MacroBuilder

        m = MacroBuilder('TESTMAC', locdboff=False, comment_style='!REM')
        m.comment('First note\nSecond note')
        rendered = m.render()

        expected = (
            '!START TESTMAC\n'
            '!REM First note\n'
            '!REM Second note\n'
            '!END\n'
        )
        self.assertEqual(rendered, expected)

    def test_macroname_validation_rejects_over_8_chars_and_bad_chars(self):
        from dmstudio import MacroBuilder

        for bad_name in ('', '   ', 'CUT_EVALUATION', 'A B', '@BAD', '&BAD', '*BAD', '!BAD', 'A=B', 'A,B'):
            with self.subTest(bad_name=bad_name):
                with self.assertRaises(ValueError):
                    MacroBuilder(bad_name)

        # Exactly 8 characters is valid and case-sensitive
        m = MacroBuilder('CutEval8')
        self.assertIn('!START CutEval8\n', m.render())

    def test_save_writes_file_to_disk(self):
        from dmstudio import MacroBuilder

        tmp_dir = tempfile.mkdtemp()
        try:
            out_path = os.path.join(tmp_dir, 'nested', 'simple.mac')
            m = MacroBuilder('SIMPLE')
            m.comment('Saved macro')
            saved_path = m.save(out_path)
            self.assertEqual(saved_path, os.path.abspath(out_path))
            with open(saved_path, 'r', encoding='utf-8') as fh:
                self.assertEqual(fh.read(), m.render())
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_zero_win32com_import(self):
        env = os.environ.copy()
        env['PYTHONPATH'] = _PROJECT_ROOT
        proc = subprocess.run(
            [
                sys.executable,
                '-c',
                (
                    'import sys; '
                    'from dmstudio import MacroBuilder, MacroLibrary; '
                    'from dmstudio.macro import MacroVar; '
                    'm = MacroBuilder("ZERO"); '
                    'm.comment("ok"); '
                    'assert "!START ZERO" in m.render(); '
                    'assert "win32com" not in sys.modules'
                ),
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


class TestMacroBuilderVariables(unittest.TestCase):
    '''!LET, MacroVar interpolation, suffix concatenation, and !ECHO.'''

    def test_let_returns_macrovar_and_supports_interpolation(self):
        from dmstudio import MacroBuilder
        from dmstudio.macro import MacroVar

        m = MacroBuilder('VARS')
        topo = m.let('topo', 'TOPO_WF_')
        thick = m.let('thick', 0.3)
        flag = m.let('flag', True)
        loop = m.let('loop', 1)
        next_loop = m.let('loop', f'{{INT({loop}+1)}}')
        m.echo(f'Cutting with {topo}tr and {topo}pt')

        self.assertIsInstance(topo, MacroVar)
        self.assertIsInstance(topo, str)
        self.assertEqual(str(topo), '$TOPO#')
        self.assertEqual(f'{topo}tr', '$TOPO#tr')
        self.assertEqual(f'{topo}pt', '$TOPO#pt')
        self.assertEqual(next_loop, '$LOOP#')

        expected = (
            '!START VARS\n'
            '!LOCDBOFF\n'
            '!LET $TOPO#=TOPO_WF_\n'
            '!LET $THICK#=0.3\n'
            '!LET $FLAG#=1\n'
            '!LET $LOOP#=1\n'
            '!LET $LOOP#={INT($LOOP#+1)}\n'
            '!ECHO Cutting with $TOPO#tr and $TOPO#pt\n'
            '!END\n'
        )
        self.assertEqual(m.render(), expected)

    def test_let_quotes_strings_with_spaces_and_validates_var_name(self):
        from dmstudio import MacroBuilder

        m = MacroBuilder('LETQUOT')
        m.let('$proj#', 'Ore Zone A')
        m.let('expr', '$A# + 1')

        expected = (
            '!START LETQUOT\n'
            '!LOCDBOFF\n'
            "!LET $PROJ#='Ore Zone A'\n"
            '!LET $EXPR#=$A# + 1\n'
            '!END\n'
        )
        self.assertEqual(m.render(), expected)

        with self.assertRaises(ValueError):
            m.let('THIS_VAR_NAME_IS_TOO_LONG', 1)
        with self.assertRaises(ValueError):
            m.let('BAD-NAME', 1)


class TestMacroBuilderProxiesAndFormatting(unittest.TestCase):
    '''Zero-COM .cmd/.files proxies, .process/.raw, canonical tokens, and wrapping.'''

    def test_cmd_proxy_mgsort_copy_append_and_retrieval(self):
        from dmstudio import MacroBuilder

        m = MacroBuilder('SORTMOD')
        modin = m.let('modin', 'BM_MODEL')
        m.cmd.mgsort(in_i=modin, out_o='t_sorted', keys_f=['BHID', 'FROM'], order_p=1)
        m.cmd.copy(in_i='t_sorted', out_o='t_zone1', retrieval='ZONE=1')
        m.cmd.append(inmods_i=['t_zone1', 't_zone2'], out_o='t_all', sequence_p=1)

        expected = (
            '!START SORTMOD\n'
            '!LOCDBOFF\n'
            '!LET $MODIN#=BM_MODEL\n'
            '!MGSORT &IN($MODIN#),&OUT(t_sorted),*KEY1(BHID),*KEY2(FROM),@ORDER=1\n'
            '!COPY &IN(t_sorted),&OUT(t_zone1),{ZONE=1}\n'
            '!APPEND &IN1(t_zone1),&IN2(t_zone2),&OUT(t_all),@SEQUENCE=1\n'
            '!END\n'
        )
        self.assertEqual(m.render(), expected)

        # Already-braced retrieval is not double-braced
        m_braced = MacroBuilder('RETBR')
        m_braced.cmd.copy(in_i='t_sorted', out_o='t_out', retrieval='{AU >= 0.3}')
        self.assertIn('!COPY &IN(t_sorted),&OUT(t_out),{AU >= 0.3}\n', m_braced.render())

    def test_dual_mode_sequential_kwargs_and_typo_safety(self):
        from dmstudio import MacroBuilder

        m = MacroBuilder('SEQ')
        m.cmd.mgsort(in_i='collars', out_o='sorted', key1_f='BHID', key2_f='FROM')
        m.cmd.join(inmods_i=['a', 'b'], out_o='joined', key_f='BHID')

        rendered = m.render()
        self.assertIn('!MGSORT &IN(collars),&OUT(sorted),*KEY1(BHID),*KEY2(FROM)\n', rendered)
        self.assertIn('!JOIN &IN1(a),&IN2(b),&OUT(joined),*KEY1(BHID)\n', rendered)

        # Gap in numbered args -> ValueError
        with self.assertRaises(ValueError):
            m.cmd.mgsort(in_i='a', out_o='b', key1_f='BHID', key3_f='TO')

        # Missing required param -> ValueError
        with self.assertRaises(ValueError):
            m.cmd.copy(in_i='a')

        # Unknown kwarg -> TypeError
        with self.assertRaises(TypeError):
            m.cmd.copy(in_i='a', out_o='b', nonexistent_p=1)

        # Unknown command -> AttributeError
        with self.assertRaises(AttributeError):
            _ = m.cmd.totally_unknown_cmd_xyz

    def test_files_proxy_and_process_and_raw_escape_hatches(self):
        from dmstudio import MacroBuilder

        m = MacroBuilder('ESCAPE')
        m.files.sortx(arguments='&IN(t1),&OUT(t2),*KEY1(BHID)')
        m.process('dir', 't_?', out_o='t_list')
        m.process('custom', in_i='a', out_o='b', flag_p=1, stdin_lines=['LINE1', 'END'])
        m.raw(['# raw line 1', '!DELETE &IN(t_list)'])

        expected = (
            '!START ESCAPE\n'
            '!LOCDBOFF\n'
            '!SORTX &IN(t1),&OUT(t2),*KEY1(BHID)\n'
            '!DIR &OUT(t_list),t_?\n'
            '!CUSTOM &IN(a),&OUT(b),@FLAG=1\n'
            'LINE1\n'
            'END\n'
            '# raw line 1\n'
            '!DELETE &IN(t_list)\n'
            '!END\n'
        )
        self.assertEqual(m.render(), expected)

    def test_comma_continuation_wrapping_and_256_char_and_tab_guards(self):
        from dmstudio import MacroBuilder

        m = MacroBuilder('WRAP', line_width=100)
        topo = m.let('topo', 'TOPO_WF_')
        m.cmd.modsplit(
            modelin_i='BM_MODEL_LONG',
            wiretr_i=f'{topo}tr',
            wirept_i=f'{topo}pt',
            modelout_o='t_cut_model_out',
            fullmod_o='t_cut_model_full',
            mined_f='TOPO_FLG',
            modltype_p=3.0,
            plane_p='XY  ',
            tolernce_p=0.001,
        )

        rendered = m.render()
        lines = rendered.splitlines()
        # Must wrap onto multiple lines with trailing comma and space-only indentation
        proc_lines = [ln for ln in lines if ln.startswith('!MODSPLIT') or ln.startswith(' ')]
        self.assertGreater(len(proc_lines), 1)
        for ln in proc_lines[:-1]:
            self.assertTrue(ln.endswith(','), f'Expected trailing comma on wrapped line: {ln!r}')
        for ln in lines:
            self.assertNotIn('\t', ln)
            self.assertLessEqual(len(ln), 256)
        self.assertIn("@PLANE='XY  '", rendered)

        # Single line > 256 chars in raw() or echo() must raise ValueError
        m_bad = MacroBuilder('TOOLONG')
        m_bad.raw('!ECHO ' + 'X' * 260)
        with self.assertRaises(ValueError):
            m_bad.render()

        # Tab in raw() must raise ValueError
        m_tab = MacroBuilder('NOTAB')
        with self.assertRaises(ValueError):
            m_tab.raw('\t!COPY &IN(a),&OUT(b)')


class TestMacroBuilderControlFlow(unittest.TestCase):
    '''if_/elseif_/else_ context managers and imperative directives.'''

    def test_if_elseif_else_and_nesting(self):
        from dmstudio import MacroBuilder

        m = MacroBuilder('COND')
        zone = m.let('zone', 1)
        sub = m.let('sub', 1)

        with m.if_(f'{zone} = 1'):
            with m.if_(sub):
                m.cmd.copy(in_i='in_a', out_o='out_a')
            m.cmd.copy(in_i='out_a', out_o='out_b')
        with m.elseif_(f'{zone} = 2'):
            m.cmd.copy(in_i='in_b', out_o='out_b')
        with m.else_():
            m.echo('Skipped')
        m.comment('Done')

        expected = (
            '!START COND\n'
            '!LOCDBOFF\n'
            '!LET $ZONE#=1\n'
            '!LET $SUB#=1\n'
            '!IF $ZONE# = 1, THEN\n'
            '  !IF $SUB#, THEN\n'
            '    !COPY &IN(in_a),&OUT(out_a)\n'
            '  !ENDIF\n'
            '  !COPY &IN(out_a),&OUT(out_b)\n'
            '!ELSEIF $ZONE# = 2, THEN\n'
            '  !COPY &IN(in_b),&OUT(out_b)\n'
            '!ELSE\n'
            '  !ECHO Skipped\n'
            '!ENDIF\n'
            '# Done\n'
            '!END\n'
        )
        self.assertEqual(m.render(), expected)

    def test_orphan_elseif_or_else_raises_value_error(self):
        from dmstudio import MacroBuilder

        m = MacroBuilder('BADCOND')
        with self.assertRaises(ValueError):
            with m.elseif_('$A# = 1'):
                pass
        with self.assertRaises(ValueError):
            with m.else_():
                pass

        with m.if_('$A# = 1'):
            with self.assertRaises(ValueError):
                with m.else_():
                    pass

    def test_imperative_directives_and_table_loop_idiom(self):
        from dmstudio import MacroBuilder

        m = MacroBuilder('BATCHLP')
        m.onerr_goto('ERR_EXIT')
        itbl = m.let('itbl', 'MODEL_LIST')
        exist, nrecs = m.file_check('exist', itbl, recs_var='numrecs')
        m.if_goto(f'{exist}=0', 'FINISH')

        loop = m.let('loop', 1)
        m.label('TOP')
        row = m.field_read(itbl, loop, {'CUR_MOD': 'MODEL'}, exists_var='fok', recs_var='recs')
        m.echo(f"Processing {row['CUR_MOD']}")
        m.cmd.stats(in_i=row['CUR_MOD'], out_o=f't_stat_{loop}', fields_f=['AU', 'CU'])
        m.let('loop', f'{{INT({loop}+1)}}')
        m.if_goto(f'{loop}<={nrecs}', 'TOP')
        m.gosub('CLEANUP')
        m.goto('FINISH')

        m.label('CLEANUP', comment='subroutine')
        m.echo('Cleaning up')
        m.return_()

        m.label('ERR_EXIT')
        m.echo('Error occurred')
        m.label('FINISH')

        expected = (
            '!START BATCHLP\n'
            '!LOCDBOFF\n'
            '!ONERR GOTO ERR_EXIT\n'
            '!LET $ITBL#=MODEL_LIST\n'
            '!FILE $EXIST#=$ITBL#,$NUMRECS#=RECS\n'
            '!IF $EXIST#=0, GOTO FINISH\n'
            '!LET $LOOP#=1\n'
            '!TOP:\n'
            '!FIELD $FOK#=$ITBL#,$RECS#=$LOOP#,$CUR_MOD#=MODEL\n'
            '!ECHO Processing $CUR_MOD#\n'
            '!STATS &IN($CUR_MOD#),&OUT(t_stat_$LOOP#),*F1(AU),*F2(CU)\n'
            '!LET $LOOP#={INT($LOOP#+1)}\n'
            '!IF $LOOP#<=$NUMRECS#, GOTO TOP\n'
            '!GOSUB CLEANUP\n'
            '!GOTO FINISH\n'
            '!CLEANUP:REM subroutine\n'
            '!ECHO Cleaning up\n'
            '!RETURN\n'
            '!ERR_EXIT:\n'
            '!ECHO Error occurred\n'
            '!FINISH:\n'
            '!END\n'
        )
        self.assertEqual(m.render(), expected)


class TestMacroBuilderInlineStdinHelpers(unittest.TestCase):
    '''First-class macro-safe inline stdin helpers and .cmd/.files delegation.'''

    def test_extra_appends_go_without_duplicating_and_delegates_from_cmd(self):
        from dmstudio import MacroBuilder

        m = MacroBuilder('EXTRA_T')
        m.extra(
            in_i='t_cut_01',
            out_o='BM_OUT',
            approx_p=0.0,
            expression=[
                'MAT_TYPE;a8 = "ROCK"',
                'IF (ZONE == 1 AND NOT ABSENT(AU))',
                '  MAT_TYPE = "ORE"',
                'END',
                'ERASE(MD_ZN_1)',
            ],
        )
        m.cmd.extra(
            in_i='BM_OUT',
            out_o='BM_OUT2',
            expression=['AU_CUT = AU * 1.0', 'go'],
        )

        expected = (
            '!START EXTRA_T\n'
            '!LOCDBOFF\n'
            '!EXTRA &IN(t_cut_01),&OUT(BM_OUT),@APPROX=0.0\n'
            'MAT_TYPE;a8 = "ROCK"\n'
            'IF (ZONE == 1 AND NOT ABSENT(AU))\n'
            '  MAT_TYPE = "ORE"\n'
            'END\n'
            'ERASE(MD_ZN_1)\n'
            'GO\n'
            '!EXTRA &IN(BM_OUT),&OUT(BM_OUT2)\n'
            'AU_CUT = AU * 1.0\n'
            'go\n'
            '!END\n'
        )
        self.assertEqual(m.render(), expected)

    def test_inpfil_uses_macro_safe_dd_terminator_ok_and_bang(self):
        from dmstudio import MacroBuilder

        m = MacroBuilder('INPFIL_T')
        m.files.inpfil(
            out_o='epar1',
            description='Estimation Params',
            fields=[
                ('VALUE_IN', 'A', 8, 'Y', '-'),
                ('IMETHOD', 'N', 'Y', 0),
            ],
            rows=[
                ('AU', 2),
                'CU,2',
            ],
        )

        expected = (
            '!START INPFIL_T\n'
            '!LOCDBOFF\n'
            '!INPFIL &OUT(epar1)\n'
            'Estimation Params\n'
            'VALUE_IN A 8 Y -\n'
            'IMETHOD N Y 0\n'
            ']\n'
            'ok\n'
            '\n'
            'AU,2\n'
            'CU,2\n'
            '!\n'
            '!END\n'
        )
        self.assertEqual(m.render(), expected)

        with self.assertRaises(ValueError):
            m.inpfil('bad', fields=['X N Y 0'], dd_terminator='!')
        with self.assertRaises(ValueError):
            m.inpfil('bad', fields=['X N Y 0'], rows=['!illegal'])

    def test_protom_unrotated_and_rotated_and_delegated(self):
        from dmstudio import MacroBuilder

        m = MacroBuilder('PROTOM_T')
        m.files.protom(
            out_o='proto1',
            mined='N',
            subcells='Y',
            origin=(250, 300, -50),
            cell_size=(10, 15, 12),
            cell_count=(20, 20, 10),
        )
        m.protom(
            out_o='proto2',
            rotmod_p=1,
            mined=True,
            subcells=False,
            origin=(0, 0, 0),
            local_origin=(10, 20, 30),
            rotations=[(35, 1), (15, 3)],
            cell_size=(5, 5, 5),
            cell_count=(10, 10, 10),
        )

        expected = (
            '!START PROTOM_T\n'
            '!LOCDBOFF\n'
            '!PROTOM &OUT(proto1)\n'
            'N\n'
            'Y\n'
            '250\n'
            '300\n'
            '-50\n'
            '10\n'
            '15\n'
            '12\n'
            '20\n'
            '20\n'
            '10\n'
            '!PROTOM &OUT(proto2),@ROTMOD=1\n'
            'Y\n'
            'N\n'
            '0\n'
            '0\n'
            '0\n'
            '10\n'
            '20\n'
            '30\n'
            '35\n'
            '1\n'
            '15\n'
            '3\n'
            '0\n'
            '0\n'
            '5\n'
            '5\n'
            '5\n'
            '10\n'
            '10\n'
            '10\n'
            '!END\n'
        )
        self.assertEqual(m.render(), expected)

    def test_output_picrec_and_opsys_helpers_and_delegation(self):
        from dmstudio import MacroBuilder

        m = MacroBuilder('STDIN_T')
        m.cmd.picrec(in_i='bm_cut', out_o='t_ore', append_p=0.0, expressions='AU >= 0.5 AND RESCAT <= 3')
        m.cmd.output(in_i='t_ore', out_file='ore_export.csv', nodd_p=0.0, dplace_p=-1.0, implicit_p=1.0)
        m.cmd.opsys(['DEL t_ore*.*'])

        expected = (
            '!START STDIN_T\n'
            '!LOCDBOFF\n'
            '!PICREC &IN(bm_cut),&OUT(t_ore),@APPEND=0.0\n'
            'AU >= 0.5 AND RESCAT <= 3\n'
            'END\n'
            '!OUTPUT &IN(t_ore),@CSV=1.0,@NODD=0.0,@DPLACE=-1.0,@IMPLICIT=1.0\n'
            'ore_export.csv\n'
            '!OPSYS\n'
            'DEL t_ore*.*\n'
            'EXIT\n'
            '!END\n'
        )
        self.assertEqual(m.render(), expected)

        with self.assertRaises(ValueError):
            m.output('t_ore')


class TestMacroLibrary(unittest.TestCase):
    '''Multi-macro MacroLibrary container and golden snapshot rendering.'''

    def test_library_emits_multiple_named_blocks_and_enforces_unique_names(self):
        from dmstudio import MacroBuilder, MacroLibrary

        lib = MacroLibrary(header_comment='Synthetic Pit Pipeline Library')

        m1 = lib.macro('STEP1', description='Sort collars')
        m1.cmd.mgsort(in_i='_vb_collars', out_o='t_sorted', keys_f=['BHID'])

        m2 = MacroBuilder('STEP2', description='Filter ore', locdboff=False)
        m2.cmd.copy(in_i='t_sorted', out_o='ore_collars', retrieval='AU>0.5')
        lib.add(m2)

        self.assertEqual(len(lib), 2)
        self.assertIs(lib['STEP1'], m1)
        self.assertIs(lib[1], m2)

        expected = (
            '# Synthetic Pit Pipeline Library\n'
            '!START STEP1, Sort collars\n'
            '!LOCDBOFF\n'
            '!MGSORT &IN(_vb_collars),&OUT(t_sorted),*KEY1(BHID)\n'
            '!END\n'
            '\n'
            '!START STEP2, Filter ore\n'
            '!COPY &IN(t_sorted),&OUT(ore_collars),{AU>0.5}\n'
            '!END\n'
        )
        self.assertEqual(lib.render(), expected)

        # Duplicate macro name (case-sensitive) raises ValueError; different case is allowed
        with self.assertRaises(ValueError):
            lib.add(MacroBuilder('STEP1'))
        lib.add(MacroBuilder('step1'))

        tmp_dir = tempfile.mkdtemp()
        try:
            lib_path = os.path.join(tmp_dir, 'pipeline.mac')
            saved = lib.save(lib_path)
            self.assertEqual(saved, os.path.abspath(lib_path))
            with open(saved, 'r', encoding='utf-8') as fh:
                self.assertEqual(fh.read(), lib.render())
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_golden_snapshot_topo_cut_production_idiom(self):
        from dmstudio import MacroBuilder

        m = MacroBuilder('TOPO_CUT', description='Block model topo cut', line_width=105)
        m.comment('SYNTHETIC TOPOGRAPHY CUT & TOPSOIL FLAGGING')
        modin = m.let('modin', 'BM_MODEL')
        topo = m.let('topo', 'TOPO_WF_')
        modout = m.let('modout', 'BM_MODEL_CUT')
        flag_soil = m.let('flag_sl', 1)
        soil_thick = m.let('thick', 0.30)
        clean_temp = m.let('clean', 1)
        m.blank()

        m.cmd.modsplit(
            modelin_i=modin,
            wiretr_i=f'{topo}tr',
            wirept_i=f'{topo}pt',
            modelout_o='t_cut_01',
            fullmod_o='t_cut_01_full',
            mined_f='TOPO_FLG',
            modltype_p=3.0,
            plane_p='XY  ',
            tolernce_p=0.001,
        )
        m.blank()

        with m.if_(f'{flag_soil} = 1'):
            m.cmd.extra(
                in_i=f'{topo}pt',
                out_o='t_cut_soil_pt',
                approx_p=0.0,
                expression=[f'ZP = ZP - {soil_thick}'],
            )
            m.cmd.extra(
                in_i='t_cut_01',
                out_o=modout,
                approx_p=0.0,
                expression=[
                    'MAT_TYPE;a8 = "ROCK"',
                    'IF (ZONE == 1 AND NOT ABSENT(AU))',
                    '  MAT_TYPE = "ORE"',
                    'ELSEIF (ZONE == 7)',
                    '  MAT_TYPE = "SOIL"',
                    'END',
                    'ERASE(MD_ZN_1)',
                ],
            )
        with m.else_():
            m.cmd.copy(in_i='t_cut_01', out_o=modout)

        with m.if_(f'{clean_temp} = 1'):
            m.process('dir', 't_cut_?', out_o='t_cut_')
            m.cmd.delete(in_i='t_cut_')

        expected = (
            '!START TOPO_CUT, Block model topo cut\n'
            '!LOCDBOFF\n'
            '# SYNTHETIC TOPOGRAPHY CUT & TOPSOIL FLAGGING\n'
            '!LET $MODIN#=BM_MODEL\n'
            '!LET $TOPO#=TOPO_WF_\n'
            '!LET $MODOUT#=BM_MODEL_CUT\n'
            '!LET $FLAG_SL#=1\n'
            '!LET $THICK#=0.3\n'
            '!LET $CLEAN#=1\n'
            '\n'
            '!MODSPLIT &MODELIN($MODIN#),&WIRETR($TOPO#tr),&WIREPT($TOPO#pt),&MODELOUT(t_cut_01),\n'
            '          &FULLMOD(t_cut_01_full),*MINED(TOPO_FLG),@MODLTYPE=3.0,@PLANE=\'XY  \',@TOLERNCE=0.001\n'
            '\n'
            '!IF $FLAG_SL# = 1, THEN\n'
            '  !EXTRA &IN($TOPO#pt),&OUT(t_cut_soil_pt),@APPROX=0.0\n'
            'ZP = ZP - $THICK#\n'
            'GO\n'
            '  !EXTRA &IN(t_cut_01),&OUT($MODOUT#),@APPROX=0.0\n'
            'MAT_TYPE;a8 = "ROCK"\n'
            'IF (ZONE == 1 AND NOT ABSENT(AU))\n'
            '  MAT_TYPE = "ORE"\n'
            'ELSEIF (ZONE == 7)\n'
            '  MAT_TYPE = "SOIL"\n'
            'END\n'
            'ERASE(MD_ZN_1)\n'
            'GO\n'
            '!ELSE\n'
            '  !COPY &IN(t_cut_01),&OUT($MODOUT#)\n'
            '!ENDIF\n'
            '!IF $CLEAN# = 1, THEN\n'
            '  !DIR &OUT(t_cut_),t_cut_?\n'
            '  !DELETE &IN(t_cut_)\n'
            '!ENDIF\n'
            '!END\n'
        )
        self.assertEqual(m.render(), expected)


if __name__ == '__main__':
    unittest.main()
