# Official Datamine Studio RM Classic `.mac` Syntax and Directives

**Research ticket:** #13 (Map #12: Offline-first classic Datamine `.mac` support for `dmstudio`)  
**Primary sources verified:**
- Locally installed Datamine Studio RM HTML command documentation (`C:\Program Files\Datamine\StudioRM\Html\commands\Descriptions\*.htm`)
- Official Datamine Studio RM online product documentation (`docs.dataminesoftware.com/StudioRM` — *Writing Macros*, *Macro Restrictions*, *Macro Commands*, *Macros vs. Scripts*, *`!LOCDBON` / `!LOCDBOFF`*)
- Current `dmstudio` implementation (`dmstudio/validator.py`, `dmstudio/dmcommands.py`, `dmstudio/dmfiles.py`, `CONTEXT.md`)

---

## 1. `.mac` File Structure & Macro Libraries

A classic Datamine `.mac` file is a plain-text (ASCII/Windows-1252) **macro library** containing one or more named macro or menu routines executed natively by Studio RM's macro processor (`!XRUN` for external character-format `.mac` files, `!RUN` for database-stored macros, or `!LOADCF` + `!MENU` for pre-processed menus).

*Source: `start-d.htm`, `end-d.htm`, `macst-d.htm`, `noxrun-d.htm`, `loadcf-d.htm`; `docs.dataminesoftware.com` (Writing Macros).*

### Top-Level Structure

```datamine
!START MYMAC Optional macro description
!REM Optional full-line comment
!LOCDBOFF
!PROCESS &IN(infile), &OUT(outfile), *FIELD(fname), @PARAM=1
!END
```

### Structural Rules

| Element | Official Rule | Primary Source |
|---------|---------------|----------------|
| Opening directive | `!START <macroname> [<description>]` **must be the first command** in each macro or menu. Use whitespace (not an attached comma `,`) after `<macroname>` so Studio RM `OPNSTK` does not include `,` in the name. | `start-d.htm` |
| Closing directive | `!END` terminates the macro or menu within the library. | `end-d.htm` |
| Multiple macros per `.mac` file | Supported. Multiple `!START <name> ... !END` blocks may reside in a single `.mac` library file (e.g., appended by successive `!MACST` / `!MACEND` recording sessions). Each `<macroname>` must be unique within the library. Note: `!LOADCF` only loads the **first** macro in a file. | `start-d.htm`, `macst-d.htm`, `noxrun-d.htm`, `loadcf-d.htm` |
| Macro name (`<macroname>`) | Up to **8 characters**; **case-sensitive** (`MyMacro` != `MYMACRO`); cannot start with `@`, `&`, `*`, or `!`; cannot contain embedded spaces or `=`, `>`, `<`, `'`, `,`. Exceeding 8 chars causes `ERR 72: MACRO NAME NOT FOUND`. | `start-d.htm`, `docs.dataminesoftware.com` (Macro Restrictions) |
| Macro name + description | Optional description follows `<macroname>` separated by whitespace (never attach `,` directly to `<macroname>`); combined length max **256 characters**. Displayed when `!RUN`/`!XRUN` prompts the user to pick from a multi-macro library. | `start-d.htm`, `docs.dataminesoftware.com` (Macro Restrictions) |
| Macro file path/name | Max **256 characters** total (within or outside the project directory). However, `SYSFILE>` prompts in `!XRUN`, `!NOXRUN`, `!SYSFILE`, `!STKPAR`, `!STKSAV`, `!VARLOAD`, `!VARSAVE`, and `!LOADCF` truncate or cap paths at **56 characters**. | `sysfile-d.htm`, `stkpar-d.htm`, `varload-d.htm`, `loadcf-d.htm`, `docs.dataminesoftware.com` (Macro Restrictions) |
| Indentation | **Do not use `<Tab>` characters**; use spaces only for indentation. | `docs.dataminesoftware.com` (Macro Restrictions) |
| Comments | `!REM <text>` (full-line comment, anywhere in macro) and `# <text>` (inline or full-line remark; stripped alongside `!REM` by `!LOADCF`). | `rem-d.htm`, `loadcf-d.htm`, `include-d.htm` |

---

## 2. Complete Official Macro Directive Catalog

All macro directives ("soft commands" / "macro commands") are prefixed with `!`. Below is the verified set from Studio RM's local `Html\commands\Descriptions\` reference and `docs.dataminesoftware.com`.

### 2.1 Structure, Recording & Execution

| Directive | Syntax | Behavior | Source |
|-----------|--------|----------|--------|
| `!START` | `!START <macroname>[, <desc>]` | Begins a named macro/menu (max 8 chars, case-sensitive). Must be first line. | `start-d.htm` |
| `!END` | `!END` | Terminates a macro/menu block within a `.mac` file. | `end-d.htm` |
| `!REM` | `!REM <comment>` | Full-line comment; everything after `!REM` is ignored. | `rem-d.htm` |
| `!XRUN` | `!XRUN [<macroname>][,$1='val',...]` + `SYSFILE><file.mac>` | Executes a macro from an external character-format `.mac` library. Implicitly sets `!KBOFF`. | `xrun.xml`, `noxrun-d.htm`, `kboff-d.htm`, `docs.dataminesoftware.com` |
| `!RUN` | `!RUN [<macroname>][,$1='val',...]` | Executes a macro stored in a Datamine database file. Implicitly sets `!KBOFF`. | `start-d.htm`, `kboff-d.htm`, `noxrun-d.htm` |
| `!NOXRUN` | `!NOXRUN [<macroname>][,$1='val',...]` + `SYSFILE><file.mac>` | Syntax-checks every macro command line through the Command Processor **without** executing processes. Cannot validate nested macros; aliases prohibited inside macros. | `noxrun-d.htm` |
| `!MACST` | `!MACST [<macroname>]` + `SYSFILE><file>` | Begins recording interactive input to a `.mac` file (appends if file exists). | `macst-d.htm` |
| `!MACEND` | `!MACEND` | Writes `!END` and closes the macro recording file opened by `!MACST`. | `macend-d.htm` |
| `!LOADCF` | `!LOADCF` (`SYSFILE>`, `NAME>`) | Pre-processes first macro in `.mac` into binary `.MEN`/`.STK` (and `.SCC`/`.SCT` at `LEVEL=1`). | `loadcf-d.htm` |
| `!MENU` / `!NOMENU` | `!MENU` / `!NOMENU` (`NAME><menu>`) | Runs or syntax-checks a compiled binary menu file. Max **250 labels** and **250 substitution variables**. `!MENU` cannot be nested. | `menu-d.htm`, `nomenu-d.htm` |
| `!INCLUDE` | `!INCLUDE FILE(<dbfile>)[,TEXT(<fld>)][,KEY(<kfld>),VALUE='<val>']` | Injects records from a Datamine database table as macro command/data lines at runtime. Supports comma continuation and nesting. **Restrictions:** control commands (`GOTO`/`GOSUB`) defer until buffer drains; labels inside included text are ignored; multi-line soft commands (`FIELD`, `VARLOAD`, `VARSAVE`) and `PROMPT` cannot be used inside included text. | `include-d.htm` |

### 2.2 Control Flow, Subroutines & Labels

| Directive | Syntax | Behavior | Source |
|-----------|--------|----------|--------|
| Label definition | `!<LABEL>:` or `!<LABEL>:REM ...` (also `:LABEL` in newer docs) | Case-sensitive jump target; up to **16 characters** (legacy `!ONERR` / `!IF ... GOTO` error messages note a 4-char legacy limit for `GOTOXXXX`). Max **250 labels** per menu/macro. | `goto-d.htm`, `gosub-d.htm`, `onerr-d.htm`, `menu-d.htm`, `docs.dataminesoftware.com` |
| `!IF` (Simple) | `!IF <cond1>[, <cond2>, ...], GOTO <label>` / `GOSUB <label>` / `LET <expr>` | Evaluates comma-separated conditions left-to-right (logical AND, short-circuiting). Executes trailing `GOTO`, `GOSUB`, or `LET` if all pass. | `if-d.htm` |
| `!IF` (Blocked) | `!IF <cond>, ..., THEN` ... `[!ELSEIF <cond>, ..., THEN ...]` `[!ELSE ...]` `!ENDIF` | Structured conditional block. Nesting allowed. `GOSUB` out of a branch is legal; jumping (`GOTO`/`GOSUB`) **into** an `IF` block or across branches is **illegal**. | `if-d.htm`, `elseif-d.htm`, `else-d.htm`, `endif-d.htm` |
| `!GOTO` | `!GOTO <LABEL>` | Unconditional jump to `<LABEL>` in the current macro/menu (`ERR 75` if missing). | `goto-d.htm` |
| `!GOSUB` | `!GOSUB <LABEL>` | Pushes current line and branches to subroutine starting at `!<LABEL>:`. Up to **16 nested/pending `RETURN`s** allowed. Must return within the same macro. | `gosub-d.htm` |
| `!RETURN` | `!RETURN` | Returns execution to the line following the matching `!GOSUB`. Error if executed without a prior `!GOSUB`. | `return-d.htm`, `gosub-d.htm` |
| `!BACKTO` | `!BACKTO <LABEL or SCREEN_NAME>` | Jumps to a previously traversed `!SCREEN` name (in current or ancestor macro) or falls back to local `!GOTO <LABEL>` (up to 16 chars). | `backto-d.htm` |

> **Loops in classic `.mac`:** There is **no** `!LOOP`, `!FOR`, or `!WHILE` directive. Iteration is implemented using a counter variable initialized with `!LET`, a label (`!<LABEL>:`), conditional check via `!IF`, counter increment via `!LET`, and `!GOTO` back to the label.

### 2.3 Variables, File Inspection & Persistence

| Directive | Syntax | Behavior | Source |
|-----------|--------|----------|--------|
| `!LET` | `!LET <var>=<expr>` | Assigns constants, performs binary arithmetic (`+`, `-`, `*`, `/`), string concatenation (when operator is omitted), math functions, string functions, or environment queries (see Section 3). | `let-d.htm` |
| `!VARINIT` | `!VARINIT` | Clears all substitution variables for the current macro level (resets count to 0). | `varinit-d.htm` |
| `!VARLOAD` | `!VARLOAD <file>[,@MERGE=0\|1][,@DESC=$d#][,$v1#,...]` | Loads substitution variables from a system file (path max 56 chars). `MERGE=0` (default) erases current variables; `MERGE=1` updates/adds. Supports comma continuation. | `varload-d.htm` |
| `!VARSAVE` | `!VARSAVE <file>[,@MERGE=0\|1][,@DESC='text'][,$v1#,...]` | Saves/merges substitution variables to a system file (path max 56 chars; description max 68 chars). Supports comma continuation. | `varsave-d.htm` |
| `!STKPAR` | `!STKPAR <file>` | Legacy stack load (replaces all variables in stack; max 25 vars, 8-char name + 72-char value per line; path max 56 chars). | `stkpar-d.htm` |
| `!STKSAV` | `!STKSAV <file>` | Legacy stack save (max 50 vars, 8-char name + 72-char value per line; path max 56 chars). | `stksav-d.htm` |
| `!FILE` | `!FILE <var1>=<dbfile>[,<var2>=recs]` | Checks if Datamine database file exists & is readable (`1` or `0`) and optionally returns record count in `<var2>`. | `file-d.htm` |
| `!FIELD` | `!FIELD <v1>=<dbfile>,<v2>=<rec>,<v3>=<fld1>[,...]` | Checks file/fields (`<v1>=1/0`), sets `<v2>` to total record count, and reads field values from record `<rec>` (`0` = header/default values; `+` or `>max` = last record). Supports comma continuation. | `field-d.htm` |
| `!SYSFILE` | `!SYSFILE <var>=<pathname>` | Checks if an external OS/system file exists (`1` or `0`). Path truncated to **56 characters**. Existence does not guarantee readability. | `sysfile-d.htm` |

### 2.4 Error Handling, Debugging & Execution Control

| Directive | Syntax | Behavior | Source |
|-----------|--------|----------|--------|
| `!HOLD` | `!HOLD` | Prevents fatal Datamine process errors from aborting the macro; execution continues on the next command. | `hold-d.htm` |
| `!NOHOLD` | `!NOHOLD` | Restores default behavior: fatal errors (or user entering `!`) abort the macro and return to the command prompt. Also cancels `!ONERR` and `!SCROFF`. | `nohold-d.htm`, `onerr-d.htm`, `scroff-d.htm` |
| `!ONERR` | `!ONERR GOTO <LABEL>` (or `GOTOXXXX`) | Like `!HOLD`, but transfers control to `<LABEL>` on fatal error. Remains active until `!NOHOLD`. Label is not validated until an error actually triggers the jump. | `onerr-d.htm` |
| `!MDEBUG` | `!MDEBUG` | Invokes the interactive macro source debugger (`ASSIGN`, `BREAKPOINT`, `CLEAR`, `DELETE`, `EXECUTE`, `FIND`, `HELP`, `INFO`, `LIST`, `PROCEED`, `REVIEW`, `STEP`, `TYPE`). | `mdebug-d.htm` |
| `!PAUSE` | `!PAUSE @DELAY=<n>` | Suspends macro execution via a busy-wait `DO` loop (`@DELAY * 100` iterations) to hold screen output. | `pause-d.htm` |
| `!LOCDBON` | `!LOCDBON` | Restricts macro file lookups strictly to the local project folder (default, introduced in Studio RM 1.5 / June 2019). | `docs.dataminesoftware.com` |
| `!LOCDBOFF` | `!LOCDBOFF` | Allows macros to resolve files residing outside the local project folder **if** they have been added to the active project. | `docs.dataminesoftware.com` |

### 2.5 Console Output, Interactive Prompts & Legacy Screens

| Directive | Syntax | Behavior | Source |
|-----------|--------|----------|--------|
| `!ECHO` | `!ECHO <message>` | Prints text (with substitution variables expanded) to the Command control bar / output window. | `if-d.htm`, `scroff-d.htm`, `docs.dataminesoftware.com` |
| `!SCROFF` / `!SCRON` | `!SCROFF` / `!SCRON` | Diverts process screen output to a log file (`XXXXXLOG.DAT` or `ScreenLog` env var), leaving only `!ECHO`, `!PROMPT`, `!SCREEN`, and interactive prompts visible. Requires `!HOLD` or `!ONERR` to be active first. | `scroff-d.htm`, `scron-d.htm` |
| `!KBON` / `!KBOFF` | `!KBON` / `!KBOFF` | Switches prompted process input between keyboard (`!KBON`) and the macro file (`!KBOFF`, default). `!PROMPT`, `!RUN`, `!XRUN`, and `!MENU` implicitly set `!KBOFF`. | `kbon-d.htm`, `kboff-d.htm` |
| `!PROMPT` | `!PROMPT` followed by `0`/`1`/`2` lines | Displays text (`0`), clears screen (`2`), and prompts for validated numeric (`n`) or alphanumeric (`a`) input (`1`) with defaults in `[...]` and permitted lists. Each data line max **80 chars** (up to **240 chars** across comma-continued `1` lines). Entering `!!` dumps the stack; `!` aborts the macro; `!<cmd>` executes an ad-hoc batch command and resumes. | `prompt-d.htm` |
| `!SCREEN`, `!SCREND`, `!SCRFMT` | Legacy formatted screen/form commands | Full-screen text forms, pick lists, and formatted text (max 500 lines for `!SCRFMT`). Superseded in Studio RM by HTML/VBScript/JScript UI scripts. | `screen-d.htm`, `scrend-d.htm`, `scrfmt-d.htm`, `docs.dataminesoftware.com` |

### 2.6 Myth vs. Reality: Non-Existent Directives Frequently Confused with Classic `.mac`

| Candidate Name | Exists in Official Studio RM `.mac`? | Actual Official Equivalent |
|----------------|--------------------------------------|----------------------------|
| `!LOCVAR` | **No** | `!LET` (assign), `!VARINIT` (clear), `!VARLOAD`/`!VARSAVE` (persist), `!PROMPT` (prompt with default). For local folder scope: `!LOCDBON` / `!LOCDBOFF`. |
| `!LOOP` / `!ENDLOOP` | **No** | Label (`!<LABEL>:`) + `!LET` counter + `!IF ... GOTO` / `!GOTO`. |
| `!RUNMAC` | **No** | `!XRUN` (external `.mac` via `SYSFILE>`) or `!RUN` (database macro). |
| `!ENDM` | **No** | `!END` (end macro block) or `!MACEND` (stop `!MACST` recording). |
| `!ECHOON` / `!ECHOOFF` | **No** | `!SCRON` / `!SCROFF` (toggle screen output diversion) and `!ECHO` (print message). |
| `!WAIT` / `!STOP` | **No** | `!PAUSE @DELAY=n` (delay), `!MDEBUG` (breakpoint), `!NOHOLD` / `!END` (terminate). |
| `#1`..`#n` parameters | **No** (Micromine / other packages) | `$1`, `$2`, ... or `$name#` substitution variables passed via `!XRUN MAC,$1='val'`. |

---

## 3. Substitution Variables, Expressions, Quoting & Formatting Rules

### 3.1 Variable Naming, Scope & Limits
- **Syntax:** Prefixed with `$` (e.g., `$1`, `$2`, `$proj`, `$value#`). Modern Studio RM docs specify starting with `$` and ending with `#` (`$MyVariable#`) so the parser can cleanly delimit the variable name when adjacent to literal text (e.g., `$s#SUB.DAT`).
- **Length limits:**
  - Variable name: max **16 characters** in Studio RM (`docs.dataminesoftware.com`), though legacy `!IF`/`!STKPAR` docs enforce **8 characters** (`ERR 88: SUBSTITUTION VARIABLE BLANK OR >8 CHARACTERS`). Using `<= 8` chars (including `$` and `#`) guarantees universal compatibility.
  - Substituted value: max **80 characters** (`docs.dataminesoftware.com`; `72` chars in `!PROMPT` / `!STKPAR` / `!STKSAV`).
  - Active variable count: max **250 substitution variables** in memory (`ERR 84` warning beyond 250; excess ignored).
- **Case sensitivity:** Variable names and alphanumeric string values are **case-sensitive**.
- **Undefined variables:** Testing an undefined variable in `!IF` causes fatal `ERR 80`. Idiomatic existence check from `if-d.htm`:
  ```datamine
  !LET $test#=$value#
  !IF $test#='$value' '#', LET $value#='New Value'
  ```
- **Precedence:** Positional/named variables passed on `!XRUN` / `!RUN` / `!NOXRUN` (e.g. `!XRUN MACRO,$1='MYFILE'`) **must be enclosed in single quotes** (`ERR 76` if unquoted; `ERR 77` if null/blank). Values later assigned by `!PROMPT`, `!LET`, or `!STKPAR` override command-line values.

*Sources: `let-d.htm`, `if-d.htm`, `noxrun-d.htm`, `prompt-d.htm`, `stkpar-d.htm`, `menu-d.htm`, `docs.dataminesoftware.com` (Macro Restrictions).*

### 3.2 `!LET` Arithmetic, String & Environment Functions

| Category | Supported Operations / Functions | Notes |
|----------|----------------------------------|-------|
| Assignment | `!LET <var>=<var1>` | Copies variable or assigns numeric/string constant. |
| Binary arithmetic | `<var2> + <var3>`, `-`, `*`, `/` | Operates on numeric variables/constants. |
| String concatenation | `!LET $s=$s1$s2` (operator omitted) | Concatenates adjacent variables/literals as strings (e.g., `!let $s=$sSUB.DAT`). |
| Unary math (`func1`) | `SQRT`, `EXP`, `LOG` (base-10), `LOGE`, `LOGN`, `INT`, `SIN`, `COS`, `TAN`, `ASIN`, `ACOS`, `ATAN`, `ABS` | Angles in degrees (consistent with Datamine convention). |
| Binary math (`func2`) | `MOD`, `RAIS` (power), `MAX`, `MIN` | Two numeric arguments. |
| String & env functions | `ENV(<name>[,<idx>])`, `EVAR(<str>)` (1 if valid substitution string else 0), `INDX(<s1>,<s2>)` (1-based index or 0), `LENG(<str>)` (length to first trailing blank), `LWC(<str>)`, `UPC(<str>)`, `SUBS(<str>,<start>[,<len>])` | Enclose `<str>` in single quotes `'` to preserve embedded spaces. |

*Source: `let-d.htm`.*

### 3.3 Comparison & Typing Rules (`!IF`)
- **Operators:** `<`, `<=`, `=`, `>=`, `>`, `<>`.
- **Type coercion:** If both `<VAR1>` and `<VAR2>` are numeric, they are compared numerically (`3` == `3.0`). Otherwise, they are compared character-by-character using the Datamine collating sequence (case-sensitive).
- **Logical variables (`<LVAR>`):** `0` or `0.0` evaluates to **false**; all other numeric values and **all alphanumeric strings** evaluate to **true**.
- **Whitespace stripping:** During character tests, blanks are stripped from `<val>` unless enclosed in **single quotes `'...'`** — even when `<val>` is a substitution variable.

*Source: `if-d.htm`.*

### 3.4 Line Length, Quoting & Continuation Rules
- **Maximum line length:** **256 characters** per macro line (characters beyond 256 are silently ignored). Legacy `!REM` and `!PROMPT` continued lines cap at **240 characters** (`80` chars per individual `!PROMPT` data line).
- **Line continuation:** Ending a line with a trailing comma (`,`) implies continuation on the next line for multi-line directives (`!FIELD`, `!INCLUDE`, `!VARLOAD`, `!VARSAVE`, `!PROMPT` `1` lines) and multi-argument process calls.
- **Quoting:**
  - Macro directives (`!LET`, `!IF`, `!XRUN`, `!INCLUDE`, `!PROMPT`, `!VARSAVE`): use **single quotes `'...'`** to preserve spaces or commas.
  - Inside `!EXTRA` expression blocks: string constants **must use double quotes `"..."`** (single quotes `'...'` in `EXTRA` are reserved for quoting field names containing reserved characters like `'g/t'`, `'NUM-FLDS'`, or function-name collisions like `'max'`).

*Sources: `let-d.htm`, `if-d.htm`, `extra-d.htm`, `prompt-d.htm`, `field-d.htm`, `include-d.htm`, `varsave-d.htm`, `docs.dataminesoftware.com` (Macro Restrictions).*

---

## 4. Process Invocation & Inline Data Blocks Inside `.mac`

### 4.1 Process Command Syntax
Inside a `.mac` file, any Datamine Studio RM process is invoked with a leading `!`:

```datamine
!PROCESS &IN(infile), &OUT(outfile), *FIELD(fname), @PARAM=value
!PROCESS &IN=infile &OUT=outfile *FIELD=fname @PARAM=value {RETRIEVAL_EXPR}
```

- **Prefixes:**
  - `&` — input/output Datamine files (`&IN(file)` or `&IN=file`). Symbolic file names are **not case-sensitive** (`&IN(MyFile)` == `&IN(myfile)`) and max **55 characters**. Leading underscore (`_temp`) denotes an in-memory **scratch file** (not written to disk). Output files are always written to the current project directory regardless of input file location.
  - `*` — field mappings (`*KEY1=BHID`, `*F1(AU)`). Field names max **24 characters** in extended-precision/long-field mode (**8 characters** in legacy single-precision mode).
  - `@` — numeric/control parameters (`@KEYSORT=1`, `@ROTMOD=0`).
  - `{...}` — optional retrieval criteria filter (e.g., `{ZONE == 1 AND AU >= 0.5}`).
- **Whitespace safety (verified in `dmstudio/validator.py`):** Parameter tokens (`&`, `*`, `@`) must be separated by whitespace (or comma in classic `.mac` syntax) from preceding arguments; concatenated tokens cause silent parse failures or COM freezes.
- **Path separators:** Official `.mac` docs state link/system paths use `\` (backslash), whereas COM `Parsecommand()` in `dmstudio` breaks/deadlocks on `\` in process arguments (`dmstudio/validator.py`, `AGENTS.md`). Prefer logical project file names registered in the active project (with `!LOCDBOFF` if external to the local folder).

*Sources: `docs.dataminesoftware.com` (Macro Restrictions, Process Command Syntax), `dmstudio/validator.py`, `dmstudio/dmcommands.py`, `dmstudio/dmfiles.py`, `CONTEXT.md`.*

### 4.2 Interactive / Inline Data Processes (`!EXTRA`, `!PROTOM`, `!INPFIL`)

Because `!KBOFF` is active by default in macros, processes that read interactive console input consume subsequent lines directly from the `.mac` file until their process-specific terminator is reached (`kboff-d.htm`):

1. **`!EXTRA` (Expression Translator)** — terminated by **`go`** on its own line (`extra-d.htm`):
   ```datamine
   !EXTRA &IN(raw_samples), &OUT(processed)
   # New numeric (;n) and alphanumeric (;a<len>, max 80 chars) fields
   ACCUM;n = WIDTH * GRADE
   CLASS;a8 = "WASTE"
   if (GRADE >= 5.0 and GRADE != absent())
     CLASS = "ORE"
   elseif (GRADE >= 1.0)
     CLASS = "LOW"
   else
     CLASS = "WASTE"
   end
   erase(WIDTH)
   go
   ```
   - `elseif` must be one word; every `if` requires a matching `end`.
   - String literals require `"double quotes"`; field names with `-`, `+`, `/`, `*`, `=`, `<`, `>`, `(`, `)` or function collisions (`max`) require `'single quotes'` (`extra-d.htm`; note `CONTEXT.md` also documents `[...]` bracket escaping in newer Studio RM builds).
   - Expressions may span multiple lines (break anywhere except mid-word).

2. **`!PROTOM` (Prototype Block Model)** — consumes fixed sequential prompt answers (`protom-d.htm`):
   ```datamine
   !PROTOM &OUT(modlprot), @ROTMOD=0
   N
   Y
   250
   300
   -50
   10
   15
   12
   20
   20
   10
   ```
   - Sequence: `MINED? (Y/N)`, `SUBCELLS? (Y/N)`, origin `X, Y, Z` (plus local origin `X, Y, Z` and 3 `angle, axis` pairs if `@ROTMOD=1`), cell sizes `DX, DY, DZ`, cell counts `NX, NY, NZ`. No `go` keyword is required (`protom-d.htm`).

3. **`!INPFIL` (Free-format Data Definition + CSV Data)** — **cannot** use `!` to terminate the Data Definition inside a macro (`inpfil-d.htm`, `include-d.htm`, `dmstudio/dmfiles.py`):
   ```datamine
   !INPFIL &OUT(plotspec)
   TEXT A 72 Y ' '
   ]
   ok
   
   ( FILE .P OR FILE ???????P ) END
   !
   ```
   - **Critical quirk:** Inside a macro, `!` terminates the entire `INPFIL` process, so the Data Definition section must be terminated by another special character (e.g., `[` or `]`), followed by `ok` (confirm DD), a blank line or external filename for `SYSFILE>`, inline CSV data lines (none may start with `!`), and `!` to terminate data entry (`inpfil-d.htm`, `include-d.htm`).

---

## 5. Documented Limitations of Classic `.mac` Files

Directly from Datamine's official Studio RM documentation (*Macros vs. Scripts*, *Macro Restrictions*, and individual command specs):

| Limitation Category | Specific Constraint | Source |
|---------------------|---------------------|--------|
| **Disk-only data model** | Macros operate strictly on **physical files on disk**; they cannot directly inspect or manipulate 3D design objects loaded in memory (requiring COM/VBScript/JScript/Python or `parseCommand` bridges for in-memory objects). | `docs.dataminesoftware.com` (Macros vs. Scripts) |
| **No GUI / 3D viewport interactivity** | Cannot drive modern dialogs, 3D viewport picks, or interactive graphics commands (`intext`, `dmedit`, `plot*`). Legacy `!SCREEN` / `!PROMPT` text UIs are officially superseded by HTML/JS/VBScript scripting. | `docs.dataminesoftware.com` (Macros vs. Scripts), `screen-d.htm`, `CONTEXT.md` |
| **External file I/O & formats** | No native Excel (`.xlsx`), JSON, Parquet, REST API, SQL database, or arbitrary binary I/O. External file access is limited to simple text/CSV (`!INPFIL`, `!INPUTC`) and `!SYSFILE` existence checks (56-char path cap). | `sysfile-d.htm`, `inpfil-d.htm` |
| **Plotting, charting & reporting** | Limited to legacy Datamine batch plot processes and plain-text `!ECHO`/`!SCRFMT` (max 500 lines). No modern charting, dashboards, or rich PDF/HTML report generation. | `scrfmt-d.htm`, `docs.dataminesoftware.com` |
| **Data structures & math** | Flat scalar substitution variables only (max **250** active, **80-char** values). No arrays, dictionaries, records, or user-defined functions; `!LET` supports only single binary ops or 1–2 arg math/string calls per line (no arbitrary nested expressions). | `let-d.htm`, `menu-d.htm`, `docs.dataminesoftware.com` |
| **Control flow & subroutines** | No native `FOR`/`WHILE` loops (must use `!LET` + `!IF` + `!GOTO`). Max **16** nested `!GOSUB` calls; max **250** labels; no parameterized subroutines or local variable scoping (all variables share the macro stack level). | `gosub-d.htm`, `if-d.htm`, `menu-d.htm` |
| **Dynamic file discovery** | No directory listing / globbing directive. `!FILE` and `!SYSFILE` can only test existence of a known filename; `!FIELD` reads one record at a time. | `file-d.htm`, `field-d.htm`, `sysfile-d.htm` |
| **Error handling & recovery** | Coarse-grained only: abort (`!NOHOLD`), ignore and continue (`!HOLD`), or jump to a single label (`!ONERR GOTO <label>`). No structured `try/catch`, exception objects, or error codes exposed to variables. | `hold-d.htm`, `nohold-d.htm`, `onerr-d.htm` |
| **Validation & nesting** | `!NOXRUN` cannot validate nested macros (`!XRUN` calls) and cannot verify file existence or schemas; `!LOADCF` only compiles the first macro in a multi-macro `.mac` file. | `noxrun-d.htm`, `loadcf-d.htm` |
| **Hard character/path limits** | 8-char macro name; 256-char line limit (silent truncation); 240-char `!PROMPT`/`!REM` limit; 55-char symbolic file name; 56-char `SYSFILE>` path limit; 8/24-char field name limit; no `<Tab>` indentation; `!LOCDBON` restricts lookups to the local project folder by default. | `start-d.htm`, `sysfile-d.htm`, `docs.dataminesoftware.com` (Macro Restrictions) |

---

## 6. Implications for `dmstudio` Offline-First `.mac` Support (Map #12)

1. **Generator/Exporter must emit strictly valid Studio RM directives:** Use `!START <name>` (`<= 8` chars, case-sensitive), `!END`, `!REM`, `!LOCDBOFF`/`!LOCDBON`, `!LET`, `!IF ... THEN` / `!ELSEIF` / `!ELSE` / `!ENDIF`, `!GOTO`/`!GOSUB`/`!RETURN`, `!ONERR GOTO`, `!ECHO`, `!FILE`/`!FIELD`/`!SYSFILE`, `!XRUN` — and **never** emit non-existent directives like `!LOCVAR`, `!LOOP`, `!RUNMAC`, or `!ENDM`.
2. **Offline linter/validator checks to support:**
   - `!START` first-line & `<= 8`-char macro name (no `@&*!=><',` or spaces) + matching `!END`.
   - Line length `<= 256` chars (and warning at `> 240` for `!REM`/`!PROMPT`), no `<Tab>` characters.
   - Substitution variable syntax (`$name#`, `<= 8`/`16` chars), quoted `!XRUN` variable assignments, and `<= 250` variable / label / `<= 16` `GOSUB` nesting budgets.
   - Balanced `!IF ... !ENDIF` blocks, valid label targets (`!<LABEL>:`), and no jumps into `!IF` blocks.
   - Process-specific inline block checks: `!EXTRA` terminated by `go` with double-quoted strings and `elseif` (one word); `!INPFIL` using non-`!` DD terminator (e.g., `]`); no `\` backslashes in process args if targeting COM parity.
3. **Clear boundary between `.mac` and Python/COM:** Any workflow step needing Excel/JSON I/O, DataFrame math, plotting, dynamic directory globbing, or 3D viewport interaction cannot be expressed natively in classic `.mac` and should be flagged during translation/export.
