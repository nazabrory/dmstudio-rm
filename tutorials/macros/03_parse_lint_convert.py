'''
03_parse_lint_convert.py
------------------------

Offline Parse / Lint / Convert tutorial using dmstudio.macro:
1. Parse an existing classic .mac file into MacroDocument IR (parse_macro_file).
2. Lint both a valid macro and a defective macro snippet (lint_macro_file / lint_macro).
3. Convert a parsed classic .mac file into a Python COM script (macro_file_to_python)
   and a Jupyter Notebook (macro_file_to_notebook).
'''

import argparse
import ast
import os
import tempfile

from dmstudio.macro import (
    lint_macro,
    lint_macro_file,
    macro_file_to_notebook,
    macro_file_to_python,
    macro_to_notebook,
    macro_to_python,
    parse_macro,
    parse_macro_file,
)


DEFECTIVE_SNIPPET = (
    '!START bad_demo\n'
    '!LOCVAR $CUT=0.5\n'
    '!GOTO MISSING_LBL\n'
    '!END\n'
)


def run_tutorial(output_dir: str) -> None:
    mac_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '01_pure_drillhole_prep.mac')

    # 1. Parse file -> MacroDocument IR
    doc = parse_macro_file(mac_path)
    print(f'[1] Parsed {os.path.basename(mac_path)}: {len(doc.macros)} macro(s), {doc.line_count} lines')
    for blk in doc.macros:
        print(f'    - Macro !START {blk.name}: {len(blk.statements)} statements (lines {blk.line_start}-{blk.line_end})')

    # Also demonstrate inline parsing via parse_macro
    inline_doc = parse_macro('!START quick_cp\n!COPY &IN(t_collars),&OUT(t_out)\n!END\n')
    print(f'    - Inline parse_macro: {inline_doc.macros[0].name} ({len(inline_doc.macros[0].statements)} stmt)')

    # 2. Lint valid file and defective inline text
    clean_report = lint_macro_file(mac_path)
    print(f'[2] Lint valid macro: valid={clean_report.is_valid}, errors={clean_report.error_count}, warnings={clean_report.warning_count}')

    bad_report = lint_macro(DEFECTIVE_SNIPPET)
    print(f'    Lint defective snippet: valid={bad_report.is_valid}, errors={bad_report.error_count}')
    for diag in bad_report.errors:
        print(f'      line {diag.line} [{diag.code}]: {diag.message}')

    # 3. Convert .mac -> Python COM script & Jupyter Notebook
    os.makedirs(output_dir, exist_ok=True)
    py_out = os.path.join(output_dir, '01_pure_drillhole_prep_converted.py')
    nb_out = os.path.join(output_dir, '01_pure_drillhole_prep_converted.ipynb')

    py_res = macro_file_to_python(mac_path)
    ast.parse(py_res.code)
    py_res.save(py_out)
    print(f'[3] Converted to Python: {py_out} (warnings={len(py_res.warnings)})')

    nb_res = macro_file_to_notebook(mac_path, output_path=nb_out)
    nb_res.save(nb_out)
    print(f'    Converted to Notebook: {nb_out} (cells={len(nb_res.notebook["cells"])})')

    # Also demonstrate inline conversion APIs
    inline_py = macro_to_python('!START demo\n!MGSORT &IN(t_collars),&OUT(t_srt),*KEY1(BHID)\n!END\n')
    inline_nb = macro_to_notebook('!START demo\n!MGSORT &IN(t_collars),&OUT(t_srt),*KEY1(BHID)\n!END\n')
    ast.parse(inline_py.code)
    assert len(inline_nb.notebook['cells']) >= 2


def main() -> int:
    parser = argparse.ArgumentParser(description='Demonstrate offline parse, lint, and convert APIs.')
    parser.add_argument(
        '--output-dir',
        default=None,
        help='Directory to write converted .py and .ipynb outputs (defaults to a temp folder).',
    )
    args = parser.parse_args()
    out_dir = os.path.abspath(args.output_dir) if args.output_dir else tempfile.mkdtemp(prefix='dmstudio_mac_conv_')
    run_tutorial(out_dir)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
