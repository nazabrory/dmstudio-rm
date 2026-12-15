# Context: dmstudio

Ubiquitous language for the dmstudio package: Studio RM automation, package surface, and notebook verification.

## Language

### Product surface

**Command wrapper**:
A Python method on `dmcommands.init` or `dmfiles.init` that builds a Studio CLI string and sends it via COM `Parsecommand`.
_Avoid_: macro, process method (when you mean the Python API)

**Approved command wrapper**:
A command wrapper that has been tested inside the sandbox environment and verified to execute successfully without raising python validation errors, COM errors, or triggering blocking interactive dialog popups.


**Process command**:
A Studio process exposed through `dmcommands` (e.g. sort, copy, holes3d) — roughly one sandbox under `tutorials/collections/processes/`.
_Avoid_: file command (those live under `dmfiles`)

**File command**:
A Studio file-generation or directory utility exposed through `dmfiles` (e.g. INPFIL, PROTOM) — sandboxes under `tutorials/collections/files/`.
_Avoid_: process command

**File-based process**:
A Datamine Studio RM command (`process_type == "file_based"`) that runs entirely headless taking input files/parameters and outputting binary Datamine files without requiring GUI viewport interaction.
_Avoid_: interactive process

**Interactive process**:
A Datamine Studio RM command (`process_type == "interactive"`) that requires user interaction via the 3D graphics window / viewport picking or interactive screens (e.g., `intext`, `dmedit`, `digitise_doughnut`, `smooth_gradient`, `plot*`).
_Avoid_: batch process

**Active project**:
The Datamine project currently open in the running Studio RM instance; COM automation targets this workspace and its folder.
_Avoid_: working directory (Python cwd may differ until aligned)

**Scratch file**:
A Datamine logical name with a leading underscore; kept in memory and not written to disk as a normal project file.
_Avoid_: temp file (unless you mean an on-disk name without `_`)

**Canonical module**:
The module that implements a capability today (`command_registry`, `dm_io`, `dialog`, `bootstrap`, `sandbox`). Prefer importing from here in new code and docs.
_Avoid_: treating `agent` as the implementation home

**Compat re-export**:
The `agent` module’s public surface that re-exports helpers from canonical modules so older scripts and notebooks keep working.
_Avoid_: “agent owns I/O / discovery / dialogs” as current architecture

**Sequential parameter**:
A Datamine CLI argument that Studio RM numbers sequentially (e.g. `*F1...*Fn`, `*KEY1...*KEYn`, `&IN1...&INn`).
_Avoid_: numbered parameter (when referring to Datamine CLI sequences)

**Canonical list parameter**:
The primary Python parameter representing a sequential CLI sequence as a list of strings (e.g. `fields_f=['...']`, `keys_f=['...']`, `inmods_i=['...']`).
_Avoid_: multi-field string

**Dual-mode parameter resolution**:
The adapter layer in command wrappers allowing callers to provide either the canonical list parameter, individual numbered keyword arguments (`f1_f`, `f2_f`, `key1_f`, etc.), or intuitive singular aliases (`key_f`), automatically packing them into sequential order without gaps.
_Avoid_: raw kwargs passthrough


### Notebook testing

**Test sandbox**:
An isolated workspace directory with a single Datamine project (`Project.rmproj`) used to run notebooks without multi-project COM conflicts.
_Avoid_: temporary folder (generic OS temp)

**Notebook runner**:
The coordinator that runs notebooks sequentially in a test sandbox: project checks, path patching, dialog dismissal, timeouts, and post-run cleanup.
_Avoid_: nbconvert alone (when you mean the full orchestration)

**Test results**:
Timestamped storage of a run’s summary (`summary.md`) and failing/errored evaluated notebooks.
_Avoid_: output folder (unspecified)

### EXTRA Process Syntax

**EXTRA Expression List**:
A Python list of string transformation statements passed to `dm_cmd.extra(in_i=..., out_o=..., expression=[...])`.
- String constants **must use double quotes** (`"VAL"`).
- New numeric fields require `;N` (`VAL;N = 10.0`). New string fields require `;A<len>` (`CODE;A16 = "STR"`).
- Reserved characters or functions used as field names must be enclosed in brackets (`[g/t]`, `[max]`).
- Conditional statements must use `elseif` (one word) and end with `end`.
- Missing values must be tested using `absent()` function (`IF (AU == ABSENT()) ...`).
- Fields referenced in `prev()`, `next()`, or arithmetic expressions must exist or be calculated in earlier lines.
- Temporary scratch fields can be removed before output with `erase(FIELD)`.

### Pipeline Integration & Compatibility

**Facade adapter**:
A domain-specific mediation layer (e.g. `pymri_dm`) that wraps `dmstudio` primitives into workflow-specific routines for notebooks.
_Avoid_: helper script, COM wrapper

**Binary I/O modernization**:
The direct ingestion and serialization of Datamine binary tables (`.dm`, `.dmx`) via `dmstudio.dm_io.read_datamine` and `to_datamine`, bypassing intermediate CSV files and Studio COM export processes.
_Avoid_: CSV export fallback, pandas export

**Lightweight header inspection**:
Direct interrogation of Datamine binary table schemas, field types, character widths, record counts, and global block model attributes (e.g. `XMORIG`, `YMORIG`, `ZMORIG`, cell increments) via `read_datamine_header` and `read_datamine_summary` using underlying COM ADO objects without materializing records into memory or invoking `STATS`.
_Avoid_: table scan, full read inspection


### Command Execution & Output Capture

**Command output stream**:
The real-time log of process diagnostics, record counts, and execution summaries written by Studio RM to `%APPDATA%\Datamine\StudioRM\Command.log`, mirroring the text displayed in the interactive Command Window.
_Avoid_: console stdout, terminal redirect

**Session log delta**:
The slice of text appended to `Command.log` between the start and completion of a `Parsecommand` invocation, capturing the specific output of that command.
_Avoid_: full log dump

**Output control bar**:
The Studio RM GUI docking window hosting the Command, Output, and Desurvey tabs. Exposed via COM as `IDmOutputControlBar`, which is strictly write-only for scripts.
_Avoid_: terminal buffer, command line reader

**Headless notebook runner**:
A subprocess coordinator that executes a Jupyter Notebook against the active Studio RM session, wrapped in modal dialog dismissal and timeout guards, without attaching direct COM handles to the MCP server.
_Avoid_: interactive kernel, manual notebook run

**Cell-paired diagnostic bundle**:
A structured error payload grouping a failing notebook cell's source code, Python exception traceback, and the exact session log delta produced during that specific cell's execution.
_Avoid_: full notebook log dump

### Classic Macros

**Datamine macro**:
A classic Datamine `.mac` plain-text script (`!START`…`!END`) executed natively by Studio RM's macro processor, distinct from COM-driven Python wrappers and Studio RM VBScript/JScript/HTML scripts.
_Avoid_: script (ambiguous with Python or Studio VBScript/JScript), notebook

**Pure `.mac` workflow**:
A self-contained, offline-authored workflow consisting solely of one or more classic `.mac` files executed natively in Studio RM with no Python runtime dependency.
_Avoid_: macro-only mode, standalone script

**Hybrid workflow**:
An offline-decoupled two-stage workflow combining classic `.mac` files for Studio RM mining/geological processes with Python for pre-processing (generating `.mac` files from configs/schemas) and/or post-processing (analytics, Excel reporting, plotting) via file handoffs, requiring no live COM session.
_Avoid_: mixed mode, COM-hybrid (live COM orchestration belongs to Pure Python/COM)

**Pure Python/COM workflow**:
A live-session workflow (Jupyter `.ipynb` or Python script) that drives an active Studio RM instance over Windows COM via `dmcommands`, `dmfiles`, or `!XRUN`, enabling mid-run branching, in-memory/active-project interaction, and automated notebook verification.
_Avoid_: Python-only (it requires a live Studio RM COM session)

**Macro library**:
A classic `.mac` file containing one or more named `!START ... !END` macro blocks (single-macro by default, or multi-macro when several routines share one file).
_Avoid_: macro script (ambiguous with a single routine)

**Inline stdin block**:
Process-specific input lines embedded directly beneath a `!PROCESS` invocation inside a `.mac` file (consumed automatically because `!KBOFF` is active), each closed by its own terminator (`GO` for `!EXTRA`, `END` for `!PICREC`, `]`+`ok`+`!` for `!INPFIL`, `EXIT` for `!OPSYS`).
_Avoid_: body block, raw arguments

**Headless macro runner**:
A subprocess coordinator (`dmstudio.macro.runner`) that pre-flight lints, short-path stages, syntax-checks (`!NOXRUN`), and executes (`!XRUN`) a classic `.mac` file against the active Studio RM sandbox wrapped in modal dialog dismissal, timeout guards, and `Command.log` capture, without attaching direct COM handles to the MCP server.
_Avoid_: direct COM macro call, manual `!XRUN`
