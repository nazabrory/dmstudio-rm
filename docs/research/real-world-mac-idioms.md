# Real-World Datamine `.mac` Idioms, Pitfalls, and Pain Points

> **Wayfinder Research Ticket**: [#14](https://github.com/nazabrory/dmstudio-rm/issues/14) (Map [#12](https://github.com/nazabrory/dmstudio-rm/issues/12): *Offline-first classic Datamine `.mac` support for `dmstudio`*)
> **Privacy & Anonymization Notice**: All findings below are distilled from aggregate statistics and structural analysis of real-world production `.mac` files alongside official Datamine Studio RM tutorial macros. No proprietary files, site/deposit/project names, network paths, usernames, or proprietary numeric parameters are included. Every code snippet in this document is 100% synthetic.

---

## 1. Corpus Overview & Methodology

To ground `dmstudio`'s offline `.mac` parser, linter, and Python↔`.mac` tooling in how mining engineers actually write macros — rather than only textbook syntax — we surveyed a large real-world enterprise and local archive (~6,700 unarchived `.mac` files) and drew a **stratified, stem-deduplicated sample** covering 11 workflow domains:

| Corpus Split | Unique Files Analyzed | Line Count (min / median / p90 / max) | Workflow Coverage |
| :--- | :---: | :---: | :--- |
| **Production Corpus** (local + enterprise archives) | **185** | 3 / 124 / 472 / 1,503 | Block modeling, wireframe/topo cutting, drillhole compositing, unfolding/coordinate transforms, variography/EDA/QKNA, grade estimation (`COKRIG`/`ESTIMA`), pit optimization, resource reporting (`TONGRAD`/`STATS`), plotting (`CHART`), orchestration |
| **Official Datamine Tutorials** (baseline) | **28** | 11 / 142 / 373 / 501 | `S3MacrosTut`, `GeoTut`, `S3ScriptTut`, dynamic anisotropy tutorials |

**Key corpus-level observations:**
- **High copy-paste duplication**: Even after normalizing filename revision suffixes (`_r1`, `_rev2`, `_v3`, `(1)`), **~16% (42 of 255)** of sampled files were byte-for-byte duplicates across project folders — reflecting the common practice of copying entire macro folders per deposit, year, or model update.
- **Line lengths exceed legacy limits**: **43.8% (81/185)** of production macros contain lines longer than 80 characters, compared to **0% (0/28)** of official tutorial macros.
- **Monolithic sprawl**: **30 of 185 (16.2%)** production macros exceed 400 lines, and **69.2% (128/185)** invoke the same Datamine process 5 or more times in a single file due to the lack of functions or array loops.

---

## 2. Directive & Control-Flow Frequencies in Practice

Comparing production macros against official Datamine tutorials reveals sharp divergences between documented features and what teams actually use:

| Directive / Construct | Production (`N=185`) | Production Total | Official Tutorials (`N=28`) | Notes |
| :--- | :---: | :---: | :---: | :--- |
| `!START` | **96.8%** (179) | 180 | 100.0% (28) | 99.5% of production files have at most one `!START` block |
| `!END` | **96.2%** (178) | 197 | 100.0% (28) | Occasional stray/missing `!END` from macro recorder |
| `#` line comment | **78.4%** (145) | — | — | **Dominant comment style** (nearly 5× more common than `!REM`) |
| `!LET` | **54.6%** (101) | 967 | 57.1% (16) | Primary variable assignment (`!LET $VAR#=value`) |
| `!LOCDBOFF` | **27.6%** (51) | 51 | 7.1% (2) | Suppresses local DB / log chatter at top of production macros |
| `!IF` | **23.8%** (44) | 131 | 42.9% (12) | Both block (`!IF ..., THEN ... !ENDIF`) and single-line (`!IF ..., GOTO ...`) |
| `!FIELD` | **18.4%** (34) | 1,153 | 25.0% (7) | Reads a record's field value from a `.dm` table into a macro variable |
| `!ENDIF` | **17.8%** (33) | 99 | 42.9% (12) | Lower than `!IF` because single-line `!IF ..., GOTO` omits `!ENDIF` |
| `!GOTO` + `!LABEL` | **17.8%** (33) | 48 | 53.6% (15) | Labels like `!TOP`, `!NEXT`, `!FINISH` drive loops and error exits |
| `!SCREEN` / `!SCROFF` | **17.8%** (33) | 38 | 14.3% (4) | Interactive terminal-style input forms embedded in legacy macros |
| `!REM` | **16.8%** (31) | 188 | 10.7% (3) | Often appears as `#|!REM` from Studio's macro recorder |
| `!FILE` | **15.7%** (29) | 67 | 25.0% (7) | File-existence check (`$EXIST#=`) and record count (`$NUMRECS#=RECS`) |
| `!OPSYS` | **12.4%** (23) | 34 | 0.0% (0) | Shells out to Windows/DOS (`DEL t_*.*` then `EXIT`) |
| `!ECHO` | **11.4%** (21) | 172 | 35.7% (10) | Progress banners during long multi-step runs |
| `!PROMPT` | **11.4%** (21) | 41 | 46.4% (13) | Modal pause / missing-file alert with `0` wait lines |
| `!VARLOAD` / `!VARSAVE` | **8.6%** (16) | 30 | 57.1% (16) | Persists macro variables in `.VAR` files (`@MERGE=1`) |
| `!ELSE` / `!ELSEIF` | **4.3%** (8) / **1.6%** (3) | 38 / 24 | 32.1% (9) / 0% | Used in modern configurable/multi-area macros |
| `!RUN` | **<1%** (1) | 5 | 0.0% (0) | Sub-macro invocation (`!RUN sub_macro.mac`) — rare in practice |
| `!ONERR` | **1.1%** (2) | 2 | 17.9% (5) | `!ONERR GOTO ERROR` — common in tutorials, rare in production |
| `!GOSUB` / `!RETURN` | **0.5%** (1) | 1 | 53.6% (15) | Heavily taught in tutorials, almost unused in production |
| `!SYSFILE` | **0.0%** (0) | 0 | 42.9% (12) | Common in tutorials, absent from sampled production corpus |
| `!LOCVAR` | **0.0%** (0) | 0 | 0.0% (0) | Not observed; teams universally use `!LET` instead |
| `!RUNMAC` | **0.0%** (0) | 0 | 0.0% (0) | Not observed; sub-macro calls use `!RUN <file.mac>` |

**Takeaway for parser design**: Any parser modeled only on official tutorials would over-index on `!SYSFILE`, `!GOSUB`, and `!ONERR` while missing high-frequency production realities such as `#` comments, `!LOCDBOFF`, `!OPSYS`, `!FILE`/`!FIELD` table-driven loops, and single-line `!IF <cond>, GOTO <label>`.

---

## 3. Top Datamine Process Commands in Real Workflows

Across the 185 production macros, data-wrangling and table-manipulation processes dominate over specialized geostatistical processes:

| Rank | Process | Files (`N=185`) | Total Calls | Typical Role in Production Macros |
| :---: | :--- | :---: | :---: | :--- |
| 1 | `!EXTRA` | **61.1%** (113) | 746 | Field math, conditional flagging, type declarations, `ERASE()` cleanup |
| 2 | `!COPY` | **47.6%** (88) | 489 | Subsetting, renaming, or snapshotting intermediate tables |
| 3 | `!DELETE` | **47.0%** (87) | 847 | Cleaning up temp tables (standalone or paired with `!DIR`) |
| 4 | `!SORTX` | **43.8%** (81) | 586 | Sorting prior to `!JOIN`, `!DIFFRN`, or `!EXTRA` `PREV()`/`NEXT()` |
| 5 | `!JOIN` | **36.8%** (68) | 293 | Relational joins (e.g., attaching zone/domain/cutoff lookup tables) |
| 6 | `!STATS` | **33.0%** (61) | 683 | Summary statistics for QA/QC and manual report table assembly |
| 7 | `!SELCOP` | **26.5%** (49) | 226 | Selecting records/fields into subset files |
| 8 | `!DIR` | **24.3%** (45) | 81 | Generating wildcard file lists (`t_?`) for bulk `!DELETE` |
| 9 | `!OUTPUT` | **21.6%** (40) | 77 | Exporting `.dm` tables to CSV (`@CSV=1.0`) for Excel/Python |
| 10 | `!SELEXY` | **18.9%** (35) | 193 | Spatial 2D perimeter/polygon selection |
| 11 | `!APPEND` | **13.5%** (25) | 135 | Combining domain/bench/pit subset outputs |
| 12 | `!INPFIL` | **10.8%** (20) | 44 | Inline table creation (parameter tables or assembled QC reports) |
| 13 | `!IJKGEN` | **9.7%** (18) | 49 | Generating block model IJK indices for joins/transforms |
| 14 | `!COMPDH` | **9.2%** (17) | 36 | Drillhole compositing |
| 15 | `!DIFFRN` | **9.2%** (17) | 53 | Set-difference comparisons between sorted tables |
| 16 | `!MGSORT` | **8.6%** (16) | 66 | Multi-key sorting |
| 17 | `!HOLMER` | **8.1%** (15) | 20 | Merging drillhole interval tables |
| 18 | `!TONGRAD` | **7.6%** (14) | 41 | Tonnage-grade reporting by cutoff/category |
| 19 | `!MODTRA` | **7.6%** (14) | 17 | Block model coordinate/grid transformation |
| 20 | `!SELWF` / `!MODSPLIT` | **7.0%** (13) each | 20 / 37 | Wireframe selection and topo/pit subcell splitting |
| 21 | `!COKRIG` | **6.5%** (12) | 90 | Multi-element kriging / cokriging runs |
| 22 | `!CHART` | **6.5%** (12) | 73 | Automated histogram/scatter/QQ plots |
| 23 | `!ADDMOD` | **5.9%** (11) | 14 | Combining block models |

---

## 4. Parameter, Continuation, Variable, and Comment Idioms

### 4.1 Mixed `key(val)` vs. `key=val` Parameter Syntax
Unlike `dmstudio`'s `Parsecommand()` wrappers (which emit `&IN=file *FIELD=col @PARAM=1`), classic `.mac` files overwhelmingly put **files (`&`) and fields (`*`) in parentheses** and **parameters (`@`) with `=`**:
- Across the 185 production macros: **21,163** `key(val)` tokens vs. **10,917** `key=val` tokens.
- **83.2% (154/185)** of production macros mix **both** forms in the same command:
  ```
  !MODSPLIT &MODELIN($MODIN#),&WIRETR($TOPO#tr),&WIREPT($TOPO#pt),
            &MODELOUT(t_cut_out),*MINED(TOPO_FLG),
            @MODLTYPE=3.0,@PLANE='XY  ',@TOLERNCE=0.001
  ```
- Note padded string parameters such as `@PLANE='XY  '` (4-character fixed-width string literal required by legacy Fortran-backed processes).

### 4.2 Continuation Lines
- **99.8% (6,582 of 6,593)** of continuation lines are signaled by a **trailing comma `,`** at the end of the preceding line, followed by indented `&`/`*`/`@` arguments.
- Only 11 continuation lines across the entire corpus omitted the trailing comma.

### 4.3 Macro Variables (`$VAR#`), Concatenation, and Inline `{...}` Expressions
- **Standard reference**: `$VAR#` (used in **65.4% (121/185)** of production macros; 5,137 line occurrences vs. only 1 bare `$VAR` without `#` and 12 positional `$1`..`$9` references).
- **Direct string concatenation**: `$VAR#suffix` appears in **27.6% (51/185)** of production macros — most commonly for wireframe pairs (`$TOPO#tr`, `$TOPO#pt`) and derived output names (`$MODIN#_cut`, `tgo_$MODOUT#`).
- **CRITICAL — Curly braces `{...}` in classic `.mac` are inline arithmetic/expression evaluation, NOT retrieval criteria**:
  - Examples observed in production:
    - `!LET $LOOP#={INT($LOOP#+1)}`
    - `!LET $CUTOFF#={($CUTOFF#+$STEP#)}`
    - `!IF $CUTOFF#<{($MAX_CUT#+0.025)}, GOTO NEXT_CUT`
    - `!LET $TOTAL_D#={$D1#+$D2#+$D3#}`
  - Retrieval criteria in classic `.mac` are instead passed as **inline stdin lines** to processes like `!PICREC` (terminated by `END`), or via process parameters. This differs from Studio RM's COM `Parsecommand()` string syntax where `{...}` denotes retrieval criteria.

### 4.4 Comment & Documentation Conventions
- `#` comments: **78.4% (145/185)** of production macros — used for section banners (`# ----`), inline notes, and temporarily disabling commands.
- `!REM` comments: **16.8% (31/185)** — frequently prefixed as `#|!REM` when generated by Studio RM's macro recorder.
- **Prose outside `!START ... !END`**: **7.0% (13/185)** of files contain free-form change logs, usage instructions, or author notes before `!START` or after `!END`. Parsers must ignore non-directive text outside `!START ... !END` rather than throwing syntax errors.

---

## 5. Multi-Step Workflow Architecture & File Conventions

### 5.1 Numbered Standalone Suites Over `!RUN` Chaining
- **99.5% (184/185)** of production `.mac` files contain a single `!START ... !END` block (vs. 14.3% multi-`!START` files in tutorials).
- Rather than chaining sub-macros with `!RUN`, teams almost universally organize pipelines as **numbered standalone `.mac` files** executed sequentially by the engineer (e.g., `01_topo_cut.mac`, `02_resource_filter.mac`, `03_recon_flag.mac`, or `a_01_eda.mac`, `b_01_wireframe.mac`, `c_01_composite.mac`).
- When batch orchestration *is* used across multiple deposits/domains, a thin master macro calls `!RUN area_a.mac`, `!RUN area_b.mac`, etc.

### 5.2 Top-of-File Configuration & Toggle Block
Modern production macros cluster all user-editable inputs at the top of `!START` using `!LET` assignments plus `0`/`1` workflow toggles:
- Input/output model and wireframe names (`!LET $MODIN#=BM_MODEL`)
- Feature toggles (`!LET $FLAG_TOPSOIL#=1`, `!LET $CLEAN_TEMP#=1`) guarded by `!IF $FLAG_TOPSOIL# = 1, THEN ... !ENDIF`
- Schema mode switches (`!LET $ZONE_MODE#=2`, `!LET $DENS_MODE#=1`) to reuse one macro across slightly different deposit schemas.

### 5.3 Temporary/Scratch File Naming & Cleanup
- Datamine's built-in `_` in-memory scratch prefix is **rarely used in production** (**3.2%**, 6/185 files) because engineers need to inspect intermediate `.dm` files when debugging multi-hour runs.
- Instead, teams prefix intermediates with `t_` or `T_` (e.g., `t_step1_out`, `T_TMP01`) and bulk-delete them at the end using one of two idioms:
  1. **Datamine native cleanup** (**24.3%**, 45/185 files): `!DIR &OUT(t_list),t_?` followed by `!DELETE &IN(t_list)`. Often duplicated in lowercase and uppercase (`t_?` and `T_?`) to guard against case-matching quirks.
  2. **OS shell cleanup** (**12.4%**, 23/185 files): `!OPSYS` followed by `DEL T_*.*` and `EXIT`.

### 5.4 Session Persistence (`!VARLOAD` / `!VARSAVE`)
- **8.6% (16/185)** of production macros persist user inputs between runs via `!VARLOAD RUN_CFG.VAR,@MERGE=1` at the top and `!VARSAVE RUN_CFG.VAR` after `!SCREEN` prompts, letting engineers re-run a macro without re-typing 10+ interactive parameters.

---

## 6. `!EXTRA`, Interactive Stdin Bodies, and `GO`/`END` Patterns

### 6.1 `!EXTRA` Feature Usage
`!EXTRA` is the single most-used process in production (**61.1%** of files, **746 blocks**, **7,141 lines**). Within those 113 `!EXTRA`-using macros:

| `!EXTRA` Construct | Files Using (`N=113`) | Total Occurrences | Notes |
| :--- | :---: | :---: | :--- |
| `IF (...)` | **79.6%** (90) | 2,256 | Core conditional logic for domain/cutoff/category flagging |
| `END` (closing `IF`) | **63.7%** (72) | 758 | **Parser trap**: closes `IF`, does *not* terminate `!EXTRA` |
| `ERASE(...)` | **42.5%** (48) | 506 | Drops temporary or legacy fields; crashes if any field is absent |
| Typed declarations (`;A8`, `;N`) | **40.7%** (46) | 238 | Explicit string width or numeric declaration (`LAYER;a8="ORE"`) |
| `ABSENT(...)` | **30.1%** (34) | 605 | Guarding missing/absent Datamine values (`-`) |
| `PREV()` / `NEXT()` | **28.3%** (32) | 263 | Row-to-row comparisons (requires prior `!SORTX`) |
| `ELSEIF` | **17.7%** (20) | 314 | Multi-branch domain/grade classification |
| `#` comments inside `EXTRA` | **8.8%** (10) | 58 | Inline documentation inside expression blocks |
| `!REM` inside `EXTRA` | **4.4%** (5) | 89 | Legacy recorder comments inside `EXTRA` blocks |
| `ELSE` | **3.5%** (4) | 14 | Default branch |
| `SAVEONLY(...)` | **0.9%** (1) | 9 | Rarely used compared to `ERASE(...)` |

### 6.2 `GO` vs. `END` vs. Inline Stdin Terminators
Classic `.mac` embeds interactive process stdin directly beneath the `!PROCESS` line. Different processes use different terminators:
- **`!EXTRA`**: Terminated by `GO` (440+ blocks). Inside `!EXTRA`, `END` closes `IF`/`ELSEIF`/`ELSE` blocks — **never** treat `END` as the end of `!EXTRA`.
- **`!PICREC` / `!GENTRA` / `!DMEDIT`**: Interactive criteria/edit lines terminated by `END` (e.g., `!PICREC` followed by `$FLAG#<>1` then `END`).
- **`!OUTPUT`**: Expects a single trailing line with the target filename (e.g., `export_summary.csv`) when `@CSV=1.0`.
- **`!INPFIL`**: Expects a title line, field definition lines (`FIELD A 8 Y -` or `FIELD N Y -`), a blank/`!` end-of-schema marker, and inline data rows (often interpolating `$VAR#` scalars).
- **`!OPSYS`**: Expects DOS command lines terminated by `EXIT`.
- **`!PROMPT`**: Expects lines beginning with `0` (screen wait/message lines).

### 6.3 Two-Pass `!EXTRA` Field-Rename Idiom
Because `EXTRA` does not offer a direct `RENAME(OLD, NEW)` function and overwriting an existing field's type/default in place can fail, production macros frequently run two sequential `!EXTRA` blocks: copy `ZONE2` → `ZONE3`, `ERASE(ZONE2)`, modify `ZONE3`, then in a second `!EXTRA` copy `ZONE3` → `ZONE2` and `ERASE(ZONE3)`.

---

## 7. Common Pitfalls, Brittle Patterns, and Legacy Bugs

1. **`EXTRA` `ERASE()` crashes on missing fields**: If `ERASE(FIELD_A, FIELD_B)` references a field not present in the input block model (common when reusing a macro across deposits with slightly different element suites), Studio RM aborts immediately. Production macros work around this by isolating `ERASE()` calls inside `!IF` schema-mode guards.
2. **Wireframe base-name `_` suffix mismatch**: Because macros concatenate `$TOPO#tr` and `$TOPO#pt`, forgetting or doubling a trailing underscore (`TOPO_WF_` vs `TOPO_WF`) causes silent file-not-found failures mid-run.
3. **Two incompatible `!IF` syntaxes**:
   - Block form: `!IF $FLAG# = 1, THEN` ... `!ENDIF` (with optional space before comma: `!IF $LOOP#=1 ,THEN`).
   - Single-line form: `!IF $LOOP#<$NUMRECS#, GOTO NEXT` (**no leading `!` on `GOTO`**, and **no `!ENDIF`**).
   - **15.1% (28/185)** of production macros have unequal `!IF` and `!ENDIF` counts solely due to this single-line form.
4. **Macro-recorder corruption**: Recorded macros occasionally contain unmatched `!START`/`!END` counts (**2.2%**, 4/185) — including missing `!END` at EOF or bursts of stray `!END`/`!ENDIF` lines.
5. **Interactive `!SCREEN` / `!PROMPT` deadlocks in automation**: **17.8%** of production macros contain `!SCREEN` forms and **11.4%** contain `!PROMPT` modals, which hang indefinitely in headless/COM execution unless bypassed or parameterized.
6. **Case-sensitive `!DIR` wildcard cleanup**: Teams duplicate `!DIR &OUT(t_tmp),t_tmp?` / `!DELETE` in both lowercase and uppercase because Datamine's project directory matching can miss mixed-case filenames.
7. **Hardcoded paths & non-ASCII characters**: Rare (**~0.5%**) in `.mac` files (since Studio RM runs relative to the active project directory), but fatal when present — especially backslashes or spaces in paths passed to `Parsecommand()`.
8. **Silent copy-paste drift**: With **69.2%** of macros repeating the same process ≥5 times (up to 127 `!FIELD` and 58 `!DELETE` calls in one file), editing a cutoff or parameter in 11 of 12 repeated blocks is a recurring source of reconciliation discrepancies.

---

## 8. Real-World Pain Points Where Users Hit Classic `.mac` Limitations

These patterns in the corpus show exact places where engineers are fighting the `.mac` language and where `dmstudio`'s Python + offline `.mac` workflow delivers the highest leverage:

1. **No arrays, lists, or `for`-loops** → Engineers create a `.dm` control table of models/pits/domains, call `!FILE $EXIST#=$TBL#,$NUMRECS#=RECS`, and hand-roll a `GOTO` loop with `!FIELD` + `{INT($LOOP#+1)}`. Any typo in a label or counter causes an infinite loop or silent skip.
2. **No DataFrames, `groupby`, or pivot tables** → To build a multi-domain QA/QC or resource summary table for Excel, engineers run **50+ `!STATS` calls** and **90–127 `!FIELD` calls** in a single 500–600 line macro, extracting `MEAN`, `NRECORDS`, and `NSAMPLES` into numbered scalar variables (`$M01#`, `$M02#`, ...) and injecting them into an inline `!INPFIL` table before exporting via `!OUTPUT @CSV=1.0`.
3. **No functions or parameterized subroutines** → Even though `!GOSUB` exists, teams almost never use it (0.5%) because all variables are global and there are no arguments or return values. Instead, workflows bloat into 400–1,500 line copy-pasted monoliths forked per deposit (`_r1`, `_r2`, `_rev2`).
4. **Brittle plotting and visualization** → `!CHART` calls require **30–35 boilerplate parameters** repeated verbatim for every element, domain, and plot type, producing legacy static plots that teams still replace with Python/Excel charts afterward.
5. **No schema introspection** → Macros cannot inspect a block model's field list before running `!EXTRA` `ERASE(...)` or `!TONGRAD`, forcing fragile manual toggles (`$ZONE_MODE#`, `$DENS_MODE#`) and pre-run checklists.
6. **No filesystem/OS abstraction** → Cleaning up temp files or moving exported CSVs requires shelling out to DOS via `!OPSYS` (`DEL T_*.*` / `EXIT`), which bypasses Datamine's project catalog and leaves stale project references.

---

## 9. Clean Synthetic Examples of Canonical Real-World Idioms

All examples below are 100% synthetic and illustrate the exact grammar constructs observed across the production corpus.

### Idiom A: Parameterized Header, `!IF ..., THEN` Toggle, `!EXTRA`, and Dual-Case Cleanup
```datamine
!START topo_cut
!LOCDBOFF

# ==============================================================================
# SYNTHETIC EXAMPLE: BLOCK MODEL TOPOGRAPHY CUT & TOPSOIL FLAGGING
# ==============================================================================
!LET $MODIN#=BM_MODEL
!LET $TOPO#=TOPO_WF_
!LET $MODOUT#=BM_MODEL_CUT
!LET $FLAG_SOIL#=1
!LET $SOIL_THICK#=0.30
!LET $CLEAN_TEMP#=1

!MODSPLIT &MODELIN($MODIN#),&WIRETR($TOPO#tr),&WIREPT($TOPO#pt),
          &MODELOUT(t_cut_01),&FULLMOD(t_cut_01_full),
          @MODLTYPE=3.0,@PLANE='XY  ',@TOLERNCE=0.001

!IF $FLAG_SOIL# = 1, THEN
!EXTRA    &IN($TOPO#pt),&OUT(t_cut_soil_pt),@APPROX=0.0
ZP = ZP - $SOIL_THICK#
GO

!EXTRA    &IN(t_cut_01),&OUT($MODOUT#),@APPROX=0.0
# Two-step conditional flagging with typed string declaration
MAT_TYPE;a8 = "ROCK"
IF (ZONE == 1 AND NOT ABSENT(AU))
  MAT_TYPE = "ORE"
ELSEIF (ZONE == 7)
  MAT_TYPE = "SOIL"
END
ERASE(MD_ZN_1)
GO
!ELSE
!COPY     &IN(t_cut_01),&OUT($MODOUT#)
!ENDIF

!IF $CLEAN_TEMP# = 1, THEN
!DIR      &OUT(t_cut_),t_cut_?
!DELETE   &IN(t_cut_)
!DIR      &OUT(T_CUT_),T_CUT_?
!DELETE   &IN(T_CUT_)
!ENDIF

!END
```

### Idiom B: Table-Driven Dynamic Loop (`!FILE` + `!FIELD` + `{INT(...)}` + Single-Line `!IF ..., GOTO`)
```datamine
!START batch_stats
!LOCDBOFF

!LET $ITBL#=MODEL_LIST
!FILE $EXIST#=$ITBL#,$NUMRECS#=RECS
!IF $EXIST#=0, GOTO FINISH

!LET $LOOP#=1
!TOP
!FIELD $EXIST#=$ITBL#,$RECS#=$LOOP#,$CUR_MOD#=MODEL
!ECHO Processing model $CUR_MOD# ($LOOP# of $NUMRECS#)

!STATS &IN($CUR_MOD#),&OUT(t_stat_$LOOP#),*F1(AU),*F2(CU)

!LET $LOOP#={INT($LOOP#+1)}
!IF $LOOP#<=$NUMRECS#, GOTO TOP

!OPSYS
DEL t_stat_*.*
EXIT

!FINISH
!END
```

### Idiom C: `!PICREC` Retrieval Body (`END`), `!INPFIL` Schema/Data, and `!OUTPUT` CSV Export
```datamine
!START filter_and_export
!LET $MODIN#=BM_MODEL_CUT

!PICREC &IN($MODIN#),&OUT(t_ore_only),@APPEND=0.0
AU >= 0.5 AND RESCAT <= 3
END

!OUTPUT &IN(t_ore_only),@CSV=1.0,@NODD=0.0,@DPLACE=-1.0,@IMPLICIT=1.0
ore_only_export.csv

!END
```

### Idiom D: Legacy Interactive `!SCREEN` + `!VARLOAD`/`!VARSAVE` + `!PROMPT` Guard
```datamine
!START interactive_qc
!VARLOAD QC_CFG.VAR,@MERGE=1

!SCREEN
abort:FINISH
   title:
text:"[date] [time][jc,bold]Block Model QC Summary"
   prompt:
var:$MODIN#,A12," Input block model name .. ~"
   default:BM_MODEL
!VARSAVE QC_CFG.VAR

!FILE $EXIST#=$MODIN#
!IF $EXIST#=0, THEN
  !PROMPT
  0
  0         !!! FILE "$MODIN#" DOES NOT EXIST !!!
  !GOTO FINISH
!ENDIF

!STATS &IN($MODIN#),&OUT(t_qc_stats),*F1(AU)

!FINISH
!END
```

---

## 10. Design Implications for `dmstudio` Offline-First `.mac` Support

For downstream Wayfinder tickets ([#15](https://github.com/nazabrory/dmstudio-rm/issues/15), [#16](https://github.com/nazabrory/dmstudio-rm/issues/16)):

1. **Parser & Lexer Must Handle Real-World Grammar**:
   - Accept `#`, `!REM`, and `#|!REM` comments, plus free-form prose outside `!START ... !END`.
   - Accept **both** `key(val)` and `key=val` syntax for `&`, `*`, `@` arguments, and trailing-comma continuations.
   - Distinguish **inline `{expr}` arithmetic** (in `!LET` / `!IF`) from `Parsecommand()` `{retrieval}` strings.
   - Support **both** `!IF <cond>, THEN ... !ENDIF` (tolerating spaces around `,`) and single-line `!IF <cond>, GOTO <label>` (without `!` before `GOTO` and without `!ENDIF`).
   - Track process-specific stdin body terminators: `!EXTRA` → `GO` (not `END`!), `!PICREC`/`!GENTRA`/`!DMEDIT` → `END`, `!OPSYS` → `EXIT`, `!OUTPUT` → 1 filename line, `!INPFIL` → schema + data block, `!SCREEN` → block until next `!` directive.
2. **Offline Linter High-Value Rules**:
   - Flag missing `!END` or unbalanced `!START`/`!END` and block `!IF`/`!ENDIF` (while allowing single-line `!IF ..., GOTO`).
   - Warn on interactive `!SCREEN` / `!PROMPT` blocks when targeting headless automation.
   - Warn on `!OPSYS` shell calls and hardcoded Windows/UNC paths.
   - Warn on `EXTRA` `ERASE(...)` fields when a known model schema is supplied, and check `$VAR#` undefined variables or suspicious `$VAR#tr` double-underscore concatenations.
3. **Python ↔ `.mac` Authoring Value Proposition**:
   - Generate clean, idiomatic `.mac` files (top `!LET` config block, `#` section headers, `&IN(file)` / `@PARAM=val`, trailing-comma continuations, safe `!DIR`/`!DELETE` cleanup) that any Datamine engineer can read and run offline in Studio RM without Python installed.
   - Let Python handle the tasks where `.mac` breaks down — looping over dynamic lists of pits/models/cutoffs, inspecting schemas before generating `ERASE()` lists, aggregating `TONGRAD`/`STATS` CSVs into DataFrames/Excel, and generating modern QA/QC plots.
