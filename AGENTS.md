# AGENTS.md - dmstudio Development Guide

## Project Overview

Offline-first classic Datamine `.mac` workflow platform and Windows COM automation library for **Datamine Studio RM**.
The package source lives in `dmstudio/` (including zero-COM `dmstudio/macro/` and `dmstudio/skill.py`, plus lazy-loaded COM wrappers). The project root holds packaging config, canonical `.agents/skills/dmstudio/` skill files, tutorials, tests, MCP server, and setup scripts.

User-facing install and quick start: **[README.md](README.md)**. Domain vocabulary: **[CONTEXT.md](CONTEXT.md)**.

---

## Project Preparation & Setup

1. **Offline Macro Authoring / Linting / Conversion**: Pure Python (`>= 3.9`), zero Studio RM license or COM session required.
2. **Live Studio RM Execution (Windows)**: Windows with Datamine Studio RM installed and licensed. Open a `.rmproj` (e.g. `tutorials/test_sandbox/Project.rmproj`) in Studio RM before any live COM script or Tier 2 sandbox test.
3. **Environment Setup** (Conda recommended):
   ```bash
   # Option A: Conda (recommended)
   conda env create -f environment.yml
   conda activate dmstudio
   pip install -e .

   # Option B: uv
   uv venv
   .venv\Scripts\activate
   uv pip install -r requirements.txt
   uv pip install -e .
   uv pip install jupyterlab

   # Option C: One-click Windows helpers
   setup_env.bat        # CMD
   .\setup_env.ps1      # PowerShell
   ```
4. **Active COM Session**: Live COM wrappers attach to the running Studio RM instance. Keep Studio open with the intended project active.

---

## File Structure

```
dmstudio-rm/                      ← Project root
├── .agents/skills/dmstudio/      ← Canonical unified Agent Skill (SKILL.md + references/)
│   ├── SKILL.md                  ← Progressive-disclosure router (Pure .mac / Hybrid / COM)
│   └── references/               ← mac-syntax.md, hybrid-handoff.md, com-notebooks.md, extra-syntax.md
├── dmstudio/                     ← Python package source
│   ├── __init__.py               ← Zero-COM root shortcuts + lazy COM submodule/attr loading
│   ├── version.py                ← Version string ('2.0.0b18')
│   ├── macro/                    ← Zero-COM offline classic .mac subpackage
│   │   ├── __init__.py           ← Public macro API exports
│   │   ├── capabilities.py       ← Three-mode routing (assess_workflow_mode) & MAC_HARD_LIMITS
│   │   ├── model.py              ← Line-anchored MacroDocument IR nodes
│   │   ├── parser.py             ← MacroParser / parse_macro / parse_macro_file
│   │   ├── builder.py            ← MacroBuilder / MacroLibrary / MacroVar
│   │   ├── linter.py             ← MacroLinter / lint_macro / lint_macro_file
│   │   ├── converter.py          ← macro_to_python* / macro_to_notebook*
│   │   └── runner.py             ← Out-of-process headless .mac runner (run_and_diagnose_macro)
│   ├── skill.py                  ← Zero-COM Agent Skill reader, server instructions & CLI installer
│   ├── initialize.py             ← COM init; StudioRM3.x dynamic resolution
│   ├── dmcommands.py             ← ~268 process command wrappers
│   ├── dmfiles.py                ← ~32 file-command wrappers (INPFIL, PROTOM, …)
│   ├── command_registry.py       ← list_commands / get_command_schema / search_commands (zero-COM)
│   ├── dm_io.py                  ← read_datamine / to_datamine (DataFrame ↔ .dm/.dmx)
│   ├── dialog.py                 ← dialog_dismiss_context (Win32 modal dismisser)
│   ├── output_capture.py         ← CommandLogCapture / ExecutionResult / classify_log_delta
│   ├── bootstrap.py              ← download_tutorials(target_dir, include=...) & install_agent_skills
│   ├── sandbox.py                ← Sandbox / dataset copy helpers
│   ├── agent.py                  ← Compat re-export layer (see below)
│   ├── special.py                ← Adapted COM helpers
│   ├── superprocess.py           ← Multi-command workflows
│   ├── validator.py              ← Pre-flight CLI command parser linter and validator
│   ├── notebook_builder.py       ← Jupyter Notebook builder
│   ├── notebook_runner.py        ← Out-of-process headless .ipynb diagnostic runner
│   └── mcp_server.py             ← 12-tool FastMCP stdio server (CLI entry point dmstudio-mcp)
├── tutorials/
│   ├── macros/                   ← Synthetic zero-proprietary .mac, Hybrid, & convert tutorials
│   │   ├── README.md
│   │   ├── 01_pure_drillhole_prep.mac
│   │   ├── 02_hybrid_cutoff_sweep.py
│   │   ├── 02_hybrid_cutoff_sweep.mac
│   │   └── 03_parse_lint_convert.py
│   ├── test_sandbox/             ← Isolated runtime sandbox for running notebooks/macros
│   │   └── Project.rmproj        ← Active project file to open in Studio RM
│   ├── Database/                 ← Tutorial source data
│   ├── collections/              ← Single-command COM notebooks (flat list; keep COM-only)
│   └── workflows/                ← Multi-command COM workflows and case studies
│       ├── holes3d_desurvey/
│       ├── grade_estimation/
│       └── ai_agent_workflow_tutorial.ipynb
├── tests/
│   ├── fixtures/macros/          ← Synthetic offline .mac test fixtures
│   ├── test_macro_*.py           ← Tier 1 offline unit suites (capabilities/builder/parser/linter/converter/runner)
│   ├── test_mcp_server.py        ← Tier 1 offline 12-tool MCP + skill resource/prompt tests
│   ├── test_skill.py             ← Tier 1 offline Agent Skill & installer tests
│   ├── test_bootstrap.py         ← Tier 1 offline download_tutorials filter & tutorial hygiene tests
│   ├── test_sandbox_macro.py     ← Tier 2 live Studio RM headless macro smoke tests
│   ├── quick_test.py / test_workflow.py
│   ├── integration_test.py / stress_test.py / diagnose_project.py / run_sandbox_tests.py
│   └── generate_wrappers.py / generate_collections.py / restructure_case_studies.py
├── requirements.txt
├── environment.yml
├── pyproject.toml
├── setup.py
├── setup_env.bat / setup_env.ps1
├── start_jupyter.bat
├── README.md
├── AGENTS.md
├── CONTEXT.md
└── CHANGELOG.md
```

### Repository Layout Decisions

To maintain codebase simplicity and a clean experience for the user:
- **Root-level setup and launch scripts** (`setup_env.bat`, `setup_env.ps1`, `start_jupyter.bat`) are explicitly placed in the root directory. This makes the package highly accessible to Windows automation users by offering immediate "first-click" environment setup and starting Jupyter Lab directly at the workspace root.
- **MCP Server Package Location**: The `mcp_server.py` resides inside the `dmstudio/` directory so it is cleanly packaged when publishing to PyPI. It is exposed to the user as a console command `dmstudio-mcp`.
- **Canonical Skill & Wheel Bundling**: `.agents/skills/dmstudio/` is the canonical Agent Skill source; `dmstudio/skill.py` resolves `dmstudio/_bundled_skill` (for wheel installs) with fallback to `.agents/skills/dmstudio/`.
- **Single-Command Collections Separation**: `tutorials/collections/` remains strictly for single-command COM notebooks; offline `.mac` and Hybrid tutorials live in `tutorials/macros/`.
- **Excluded Runtime Files**: Local files `dmdir.py` and the root `__init__.py` are created dynamically during execution by `_make_dmdir()` and are git-ignored. Developers should keep the root clean by deleting these files when not running scripts.

---

## Package surface (canonical vs compat)

### Zero-COM root loading & lazy COM modules

`dmstudio/__init__.py` eagerly imports only zero-COM modules (`macro`, `skill`, `command_registry`, `validator`, `bootstrap`, `scratch`, `dialog`, `notebook_builder`, `output_capture`, `notebook_runner`) and exposes root shortcuts (`MacroBuilder`, `MacroLibrary`, `MacroLinter`, `MacroParser`, `MacroRunResult`, `assess_workflow_mode`, `parse_macro`, `parse_macro_file`, `lint_macro`, `lint_macro_file`, `macro_to_python`, `macro_file_to_python`, `macro_to_notebook`, `macro_file_to_notebook`, `run_and_diagnose_macro`, `install_agent_skills`, `download_tutorials`, etc.).
COM-touching modules (`agent`, `dm_io`, `dmcommands`, `dmfiles`, `initialize`, `sandbox`, `special`, `superprocess`) and their root shortcuts are lazy-loaded via `__getattr__` so importing `dmstudio`, `dmstudio.macro`, `dmstudio.skill`, or `dmstudio.mcp_server` never imports `win32com`.

### Canonical modules

| Module | Role | Key API |
|--------|------|---------|
| `macro` | Offline `.mac` routing, authoring, parsing, linting, conversion, headless runner | `assess_workflow_mode()`, `MacroBuilder`, `MacroLibrary`, `MacroVar`, `parse_macro()`, `parse_macro_file()`, `lint_macro()`, `lint_macro_file()`, `macro_to_python()`, `macro_to_notebook()`, `run_and_diagnose_macro()`, `MacroRunResult` |
| `skill` | Zero-COM Agent Skill resolver, MCP instructions & multi-harness installer | `get_skill_source_dir()`, `read_skill_markdown()`, `read_reference_markdown()`, `get_server_instructions()`, `install_skill()`, `python -m dmstudio.skill --install` |
| `dmcommands` | Process command wrappers (COM) | `dmcommands.init()` |
| `dmfiles` | File-generation wrappers (COM) | `dmfiles.init()` |
| `initialize` | COM / Studio bootstrap | `studio()` |
| `command_registry` | Discovery without side effects of full agent import (zero-COM) | `list_commands()`, `get_command_schema()`, `search_commands()` |
| `dm_io` | Binary table I/O via `DmFile.DmTableADO` (COM) | `read_datamine()`, `read_datamine_header()`, `read_datamine_summary()`, `to_datamine()`, `patch_dataframe()` |
| `dialog` | Opt-in modal dismissal | `dialog_dismiss_context()` |
| `output_capture` | `Command.log` delta capture & error classification | `CommandLogCapture`, `ExecutionResult`, `classify_log_delta()`, `command_capture()` |
| `validator` | Pre-flight CLI command parser linter and validator | `lint_command()`, `validate_command()` |
| `scratch` | Managed in-memory scratch file context manager | `scratch_context()`, `ScratchManager` |
| `bootstrap` | Tutorial download & skill install wrapper | `download_tutorials(target_dir, include='all')`, `install_agent_skills()` (also on `dmstudio.*`) |
| `sandbox` | Sandbox dataset helpers | `copy_database_files()`, `initialize_sandbox()` |
| `notebook_builder` | Programmatic `.ipynb` | `NotebookBuilder` |
| `notebook_runner` | Out-of-process headless `.ipynb` diagnostic runner | `run_and_diagnose_notebook()` |
| `superprocess` | Multi-command COM workflows | `batch_append()`, `transform_model()`, `dxf_to_dm()`, `display_ellipsoids()` |
| `special` | Extra COM workflows | `dmfile_def`, `inpfil`, plot/PDF helpers |

### `dmstudio/agent.py` (compat re-export)

Import: `from dmstudio import agent`.

**Does not own implementations.** Re-exports for backward compatibility:

| Symbol | Canonical home |
|--------|----------------|
| `list_commands`, `get_command_schema`, `search_commands` | `command_registry` |
| `read_datamine`, `read_datamine_header`, `read_datamine_summary`, `to_datamine`, `patch_dataframe` | `dm_io` |
| `dialog_dismiss_context` | `dialog` |
| `lint_command`, `validate_command` | `validator` |
| `scratch_context`, `ScratchManager` | `scratch` |
| `batch_append`, `transform_model` | `superprocess` |
| `copy_database_files`, `initialize_sandbox` | `sandbox` |
| `download_tutorials` | `bootstrap` |

Prefer **canonical modules** in new code and docs. Tutorials/tests may still use `agent.*`.

### `dmstudio/macro` (`MacroBuilder` & `lint_macro`)

```python
from dmstudio.macro import MacroBuilder, lint_macro_file

mb = MacroBuilder('dh_prep', description='Sort collars and copy assays')
mb.cmd.mgsort(in_i='t_collars', out_o='t_sorted', keys_f=['BHID'])
mb.save('dh_prep.mac', validate=True)  # raises ValueError if lint errors > 0
print(lint_macro_file('dh_prep.mac').to_dict())
```

### `dmstudio/notebook_builder.py`

```python
from dmstudio.notebook_builder import NotebookBuilder
nb = NotebookBuilder('workflow.ipynb', title='My Workflow')
nb.add_markdown('## Step 1')
nb.add_code("cmd.mgsort(in_i='collars', out_o='sorted', keys_f=['BHID'])")
nb.save()
```

### Skill Installer CLI (`dmstudio.skill`)

Install the unified `dmstudio` Agent Skill (`SKILL.md` + `references/*.md`):
```bash
.venv\Scripts\python -m dmstudio.skill --install --target all
.venv\Scripts\python -m dmstudio.skill --install --target antigravity --target-dir .
.venv\Scripts\python -m dmstudio.skill --install --target claude --global
```
Targets: `antigravity` (`.agents/skills/dmstudio`, default), `claude` (`.claude/skills/dmstudio`), `cursor` (`.cursor/skills/dmstudio`), `all`.

### MCP Server (`dmstudio-mcp`)

Run/register standard command:
```bash
.venv\Scripts\python -m dmstudio.mcp_server --install
.venv\Scripts\python -m dmstudio.mcp_server --install-skills
```
Or run the server directly (stdio transport):
```bash
.venv\Scripts\python -m dmstudio.mcp_server
```

12 MCP tools (via `command_registry`, `dmstudio.macro`, `NotebookBuilder`, `output_capture`, and `notebook_runner`):

- `list_commands`
- `get_command_schema(command_name)`
- `search_commands(query)`
- `create_jupyter_workflow(notebook_name, steps)`
- `run_and_diagnose_notebook(notebook_path, timeout=120, sandbox_dir="")`
- `read_recent_command_log(lines=50)`
- `assess_workflow_mode(task_description, commands=None, preferred_format="", repeated_blocks=0, require_zero_python=False)`
- `parse_macro(file_path="", macro_text="")`
- `lint_macro(file_path="", macro_text="")`
- `build_macro(macro_name, steps, output_path="", locdboff=True, strict_lint=True)`
- `convert_macro(file_path="", macro_text="", target="python", output_path="", macro_name="", strict=False)`
- `run_and_diagnose_macro(file_path="", macro_text="", macro_name="", mode="both", lint_first=True, timeout=120, sandbox_dir="")`

MCP Resources & Prompts (via `dmstudio.skill`):

- Resources:
  - `resource://dmstudio/skill` — canonical unified `SKILL.md`
  - `resource://dmstudio/references/{topic}` — `mac-syntax`, `hybrid-handoff`, `com-notebooks`, `extra-syntax`
  - `resource://dmstudio/agent-rules` — legacy alias returning `SKILL.md`
- Prompts:
  - `dmstudio-workflow` — injects unified macro-first skill & reference map
  - `dmstudio-rules` — legacy alias for `dmstudio-workflow`

#### COM Isolation Policy (CRITICAL)
To prevent lock conflicts and application crashes, the MCP server is completely decoupled from active COM sessions.
- **NO Direct COM Executions**: `dmstudio.mcp_server`, `dmstudio.macro`, and `dmstudio.skill` have zero in-process `win32com` imports.
- **Out-of-Process Execution**: Automated verification (`run_and_diagnose_notebook` and `run_and_diagnose_macro`) spawns a dedicated, isolated subprocess with modal auto-dismissal guards and timeouts, ensuring the MCP server never hangs on COM modals. `run_and_diagnose_macro` additionally enforces an offline `lint_macro` preflight gate and stages files under a short `SYSFILE>` path (<=56 chars) before launching COM.
- **Workflow-Driven Design**: Default to Pure `.mac` (via `build_macro` + `lint_macro`) or offline Hybrid when appropriate; construct `.ipynb` workflows (via `create_jupyter_workflow`) when live COM or interactive notebook execution is required.

#### Claude Desktop (`%APPDATA%\Claude\claude_desktop_config.json`)
Automatically configured using the `--install` CLI argument. It will register:
```json
{
  "mcpServers": {
    "dmstudio": {
      "command": "C:\\path\\to\\python.exe",
      "args": ["-m", "dmstudio.mcp_server"]
    }
  }
}
```

#### Other AI Harnesses (Cursor, Windsurf, Antigravity, etc.)
Register as a command-type MCP server pointing to the absolute path of the environment's python executable:
* **Command**: `<PATH_TO_VENV_PYTHON> -m dmstudio.mcp_server`
* **Name**: `dmstudio`

---

## Local handoffs

- Write session handoff notes / scratch plans under **`.agents/`** (gitignored).
- Scan that folder for recent handoffs when resuming work across tools.

---

## Agent skills (repo docs)

- Issue tracker: [docs/agents/issue-tracker.md](docs/agents/issue-tracker.md)
- Triage labels: [docs/agents/triage-labels.md](docs/agents/triage-labels.md)
- Domain docs layout: [docs/agents/domain.md](docs/agents/domain.md)

---

## Verification & commands

### Tier 1: Offline Suite (Zero Studio RM / Zero License Required)

```bash
# 1. Verify COM-free imports
.venv\Scripts\python -c "import sys, dmstudio, dmstudio.macro, dmstudio.skill, dmstudio.mcp_server; assert 'win32com' not in sys.modules"

# 2. Run zero-COM & offline unit test suites (also run in .github/workflows/offline-tests.yml)
.venv\Scripts\python -m unittest -v tests/test_macro_capabilities.py tests/test_macro_builder.py tests/test_macro_parser.py tests/test_macro_linter.py tests/test_macro_converter.py tests/test_macro_runner.py tests/test_mcp_server.py tests/test_skill.py tests/test_bootstrap.py tests/test_output_capture.py tests/test_validator.py tests/test_notebook_runner.py

# 3. Legacy smoke checks
.venv\Scripts\python tests\quick_test.py
.venv\Scripts\python tests\test_workflow.py
```

### Tier 2: Live Studio RM Sandbox Suite (Active Studio + Loaded `tutorials/test_sandbox/Project.rmproj`)

```bash
.venv\Scripts\python -m unittest -v tests/test_sandbox_macro.py tests/test_sandbox_batch_append.py tests/test_sandbox_export.py tests/test_sandbox_transform_model.py
.venv\Scripts\python tests\diagnose_project.py
.venv\Scripts\python tests\stress_test.py
.venv\Scripts\python tests\integration_test.py
.venv\Scripts\python tests\run_sandbox_tests.py
```

### Rebuild editable install

```bash
.venv\Scripts\pip install -e .
```

### Generators

- **`tests/generate_wrappers.py`** — regenerates `dmcommands.py` from StudioRM help XML.
- **`tests/generate_collections.py`** — regenerates sandbox notebooks under `tutorials/collections/`.
- **`tests/restructure_case_studies.py`** — workflows/case-studies layout helper (migration).

---

## Code style guide

### Imports

- Stdlib → third-party → local (blank line between groups)
- Absolute package imports: `from dmstudio import dmcommands`
- Prefer canonical modules over `agent` for new code

### Naming

- Parameters follow Datamine CLI semantics:
  - `_i` = input file (`in_i`)
  - `_o` = output file (`out_o`)
  - `_f` = field name (`zone_f`)
  - `_p` = parameter (`allrecs_p`)
  - `retrieval` = retrieval criteria string
- Classes: `PascalCase` (`dmfile_def`, `init`)
- Functions: `snake_case`
- Constants: `UPPER_SNAKE_CASE`
- Private: leading `_`

### Formatting

- No formatter configured — match existing style
- Single quotes preferred; triple single quotes for docstrings
- 4-space indent; ~120 char lines; do not reflow auto-generated `dmcommands.py`

### Type hints

- Codebase largely untyped; add sparingly on new public APIs only

### Docstrings

Triple-single-quoted blocks; auto-generated command style:

```
'''
FUNCTION_NAME
-------------
Description.

Parameters:
-----------
param_name: type
    Description.

Returns:
--------
return_type
    Description.
'''
```

### Error handling

- `ValueError` for bad params; `RuntimeError` for init failures
- Sentinel `"required"` / `"optional"` pattern in wrappers
- Avoid bare `except:`; use `except Exception as e:`
- `assert` for helper preconditions where already used

### Datamine command string syntax

- `&` files: `&infile=filename`
- `*` fields: `*field=FIELDNAME`
- `@` params: `@param=value`
- `{}` retrieval: `{RETRIEVAL_STRING}`

### pandas

- pandas 3+: wrap scalar dicts: `pd.DataFrame([scalar_dict])`
- Prefer `pd.concat` over deprecated `DataFrame.append`

---

## Critical COM engineering rules

1. **Backslashes break `Parsecommand()`** — do not pass Windows paths as command args. Use `ActiveProject.AddFile(absolute_path)` then logical names.
2. **Spaces in paths break the parser** — same fix: `AddFile()`.
3. **Leading underscore = scratch file** — not written to disk; use non-`_` names for durable outputs.
4. **Blocking modals** — `Parsecommand()` is main-thread; hang risk. Prefer `dialog.dialog_dismiss_context()` (also available as `agent.dialog_dismiss_context` re-export) or the `win32gui` pattern in `stress_test.py`.
5. **COM ProgID is version-agnostic** — `Datamine.StudioRM.Application`; version string in `initialize.studio()` is metadata.
6. **`DmFile.DmTableADO` fields are 1-indexed** — `Schema.GetFieldName(1)` is first field.
7. **`dmdir.py` and runtime root `__init__.py`** from `_make_dmdir()` — do not commit.

---

## Classic `.mac` & Privacy engineering rules

1. **Envelope & macro naming** — Every block begins with `!START <name>` (1–8 chars, no leading `@`, `&`, `*`, `!`, no spaces/separators) and closes with `!END`; emit `!LOCDBOFF` near the top by default.
2. **Line length & whitespace** — Strictly `<= 256` characters per physical line (split long arguments with trailing `,` continuations) and spaces only (**zero `<Tab>` characters**).
3. **No myth directives** — Never emit `!LOCVAR`, `!LOOP`, `!ENDLOOP`, `!RUNMAC`, `!ENDM`, `!ECHOON`, `!ECHOOFF`, `!WAIT`, or `!STOP`.
4. **Balanced control flow & `SYSFILE>` cap** — Every block `!IF (...)` must close with `!ENDIF`, every `!GOTO` / `!GOSUB` target label must be defined (case-sensitive), keep `SYSFILE>` paths `<= 56` chars, and avoid backslashes outside `!OPSYS`.
5. **Inline stdin terminators** — Terminate inline process blocks accurately: `!EXTRA` → `GO`, `!INPFIL` → `]` then `ok` then `!` (never bare `!` inside DD), `!PICREC`/`!GENTRA`/`!DMEDIT` → `END`, `!OPSYS` → `EXIT`.
6. **Deterministic lint gate** — Always validate authored `.mac` files with `lint_macro` / `lint_macro_file` (requiring `error_count == 0`) before delivery.
7. **Privacy & zero-proprietary boundary (CRITICAL)** — Never commit raw proprietary/company `.mac` files, Windows drive paths, UNC/NAS paths (`\\server\share`), or site/project identifiers anywhere in code, tests, fixtures, or tutorials. All committed `.mac` fixtures and `tutorials/macros/` examples must be 100% synthetic and built against `tutorials/` schemas (`t_collars`, `t_assays`, `t_mod1`).

---

## Versioning policy (PEP 440)

1. Pre-releases: `2.0.0b0`, `2.0.0b1`, … (not `2.0-beta-patch`).
2. Releases: `2.0.0`, `2.0.1`, `2.1.0`, …
3. On version bump update:
   - `dmstudio/version.py` (`__version__`)
   - `pyproject.toml` `[project].version`
   - `CHANGELOG.md` heading
4. **NO AUTOMATED PYPI PUBLISHING**: AI agents must never automatically build or upload packages to PyPI (e.g. using `twine`) unless explicitly and specifically directed to run a release/publish by the user. Keep changes local/committed to git by default.
