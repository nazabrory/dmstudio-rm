# Synthetic Classic `.mac` & Hybrid Tutorials

All examples in this folder are **100% synthetic**, contain zero proprietary identifiers or local/NAS paths, and target the standard tutorial schemas shipped in `tutorials/test_sandbox/` (`t_collars`, `t_assays`, `t_mod1`).

> **Lightweight download:** If you installed `dmstudio-rm` from PyPI, you can download only this folder without the 200 MB sample database:
>
> ```python
> import dmstudio
> dmstudio.download_tutorials('.', include='macros')
> ```

---

## 1. Pure `.mac` Workflow (`01_pure_drillhole_prep.mac`)

- **Mode:** Pure `.mac` (zero Python runtime required inside Studio RM).
- **Schemas:** `t_collars` (`BHID`), `t_assays` (`BHID`, `FROM`, `TO`, `AU`, `CU`).
- **Processes:** `!MGSORT`, `!EXTRA` (sample length + `AU_CLS` grade banding with `GO` terminator), `!STATS`.
- **Lint offline:**
  ```python
  from dmstudio.macro import lint_macro_file
  print(lint_macro_file('tutorials/macros/01_pure_drillhole_prep.mac'))
  ```
- **Run inside Studio RM** (with `tutorials/test_sandbox/Project.rmproj` open):
  ```text
  !XRUN dh_prep, SYSFILE>01_pure_drillhole_prep.mac
  ```

---

## 2. Hybrid Offline Workflow (`02_hybrid_cutoff_sweep.py` + `02_hybrid_cutoff_sweep.mac`)

- **Mode:** Offline Hybrid (`Python -> .mac -> Python`), zero live COM required.
- **Schemas:** `t_mod1` (`XC`, `YC`, `ZC`, `ZONE`, `DENSITY`, `AU`, `CU`).
- **Why Hybrid:** Sweeping 5 cutoff grades (`0.3, 0.5, 0.8, 1.0, 1.5` g/t AU) in Pure `.mac` creates copy-paste drift or fragile `!GOTO` loops. Python generates a lint-verified `.mac` via `MacroBuilder` and summarizes exported CSVs with `pandas`.

### 3-Stage Operator Runbook

1. **Stage 1 (Python, offline):** Generate and lint-validate the macro:
   ```bash
   python tutorials/macros/02_hybrid_cutoff_sweep.py
   ```
2. **Stage 2 (Studio RM, native):** Run the generated macro inside your project folder:
   ```text
   !XRUN cut_swp, SYSFILE>02_hybrid_cutoff_sweep.mac
   ```
3. **Stage 3 (Python, offline):** Aggregate the exported `t_cut_*.csv` tables in `pandas`:
   ```bash
   python tutorials/macros/02_hybrid_cutoff_sweep.py --summarize-dir tutorials/test_sandbox
   ```

---

## 3. Parse, Lint & Convert Legacy Macros (`03_parse_lint_convert.py`)

- **Mode:** Pure offline Python (`dmstudio.macro`), zero Studio RM license required.
- **Demonstrates:**
  - `parse_macro` / `parse_macro_file` -> line-anchored `MacroDocument` IR.
  - `lint_macro` / `lint_macro_file` -> catching `MYTH_DIRECTIVE` (`!LOCVAR`) and `UNDEFINED_LABEL` (`!GOTO`) offline.
  - `macro_to_python` / `macro_file_to_python` -> Python COM script validated with `ast.parse()`.
  - `macro_to_notebook` / `macro_file_to_notebook` -> Jupyter `.ipynb` workflow built via `NotebookBuilder`.
- **Run offline:**
  ```bash
  python tutorials/macros/03_parse_lint_convert.py
  ```
