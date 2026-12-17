# dmstudio-rm: Offline Classic `.mac` & Windows COM Automation for Datamine Studio RM

<p align="center">
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.9+-blue.svg" alt="Python Version"></a>
  <a href="https://img.shields.io/badge/version-2.0.0b18-purple.svg" alt="Version"></a>
  <a href="LICENSE.txt"><img src="https://img.shields.io/badge/license-GPL--3.0-blue.svg" alt="License"></a>
  <a href="https://www.dataminesoftware.com/"><img src="https://img.shields.io/badge/Datamine-Studio%20RM-orange.svg" alt="Datamine Studio RM"></a>
</p>

**dmstudio** is a Python workflow platform for geologists and mining engineers working with **Datamine Studio RM** on Windows. It pairs **offline-first classic `.mac` macro tooling** (authoring, parsing, deterministic linting, and `.mac` → Python/Jupyter conversion with zero COM or license required) with **live Windows COM automation & JupyterLab notebooks** (`dmcommands`, `dmfiles`, and direct `dm_io` binary table access).

> **Unofficial Disclaimer & Licensing**  
> This is a community-maintained library and is **NOT** an official product of Datamine Software. Datamine Software does not provide support or warranties for this package.
>
> Live COM automation (`dmcommands`, `dmfiles`, `dm_io`, and headless macro/notebook runners) uses official Datamine COM Automation APIs (`Datamine.StudioRM.Application` and `DmFile.DmTableADO`) built into Studio RM, so running workflows in Studio RM requires a valid, licensed Windows installation of Datamine Studio RM. Offline macro authoring, parsing, linting, conversion (`dmstudio.macro`), and command schema discovery (`dmstudio.command_registry`) run purely in Python without launching Studio RM.

For deep developer and AI-agent guidance (full module map, COM & `.mac` engineering rules, generators, code style), see **[AGENTS.md](AGENTS.md)**.

---

## 🏗️ Architecture & Workflow Modes

`dmstudio` supports three complementary automation modes while keeping interactive 3D viewport operations clearly separated:

1. **Pure `.mac` (Offline authoring → Native Studio RM `!XRUN`)**: Author and lint classic `.mac` files offline with `dmstudio.macro` (`MacroBuilder`, `MacroLibrary`, `lint_macro`), then execute natively inside Studio RM with zero Python runtime dependency.
2. **Hybrid Offline (`.mac` + Python)**: Keep Studio RM processes in linted `.mac` files while Python handles multi-cutoff/multi-pit loops, Excel (`.xlsx`), JSON, charts, and `pandas` pivots offline via clean file handoffs.
3. **Pure Python / COM (Live Studio RM + JupyterLab)**: Drive an active Studio RM session step-by-step via `dmcommands`, `dmfiles`, `dm_io`, `NotebookBuilder`, and out-of-process `run_and_diagnose_notebook` / `run_and_diagnose_macro`.

```mermaid
flowchart TD
    classDef user fill:#1a252f,stroke:#2c3e50,stroke-width:2px,color:#ffffff;
    classDef mac fill:#0e6251,stroke:#1abc9c,stroke-width:2px,color:#ffffff;
    classDef dm fill:#16a085,stroke:#1abc9c,stroke-width:2px,color:#ffffff;
    classDef com fill:#2980b9,stroke:#3498db,stroke-width:2px,color:#ffffff;
    classDef rm fill:#d35400,stroke:#e67e22,stroke-width:2px,color:#ffffff;

    subgraph OfflineLayer ["Offline Layer (Zero COM / Zero Studio RM Required)"]
        U1["Python Script / AI Agent / Legacy .mac"]:::user
        M1["dmstudio.macro<br/>(MacroBuilder, MacroParser, MacroLinter,<br/>assess_workflow_mode, converter)"]:::mac
        M2["command_registry<br/>(280+ process schemas)"]:::mac
        M3[("Linted .mac Files<br/>& Converted .py / .ipynb")]:::mac
        U1 --> M1
        M1 --> M2
        M1 --> M3
    end

    subgraph LiveCOMLayer ["Live Windows COM Layer (JupyterLab / Python)"]
        J1["Jupyter Notebook (.ipynb) or Script"]:::user
        C1["dmcommands / dmfiles<br/>(COM command wrappers)"]:::dm
        C2["dm_io (DataFrame ↔ .dm / .dmx)<br/>+ dialog_dismiss_context()"]:::dm
        COM1["Datamine.StudioRM.Application"]:::com
        COM2["DmFile.DmTableADO"]:::com
        J1 --> C1 --> COM1
        J1 --> C2 --> COM2
    end

    subgraph StudioRM ["Datamine Studio RM (Windows Desktop App)"]
        RM1["Active Project (.rmproj)"]:::rm
        RM2["!XRUN / Parsecommand()"]:::rm
        RM3[("Datamine Binary Tables<br/>(.dm / .dmx on disk)")]:::rm
        M3 -.->|"Native !XRUN"| RM2
        COM1 --> RM2 --> RM1
        RM2 --> RM3
        COM2 --> RM3
    end
```

---

## ⚡ Side-by-Side Quickstarts

<table>
<tr>
<th width="50%">Quickstart A: Offline Classic <code>.mac</code> (No Studio RM Required)</th>
<th width="50%">Quickstart B: Live Windows COM (Studio RM Open)</th>
</tr>
<tr>
<td>

```python
from dmstudio.macro import (
    MacroBuilder,
    lint_macro_file,
    macro_file_to_python,
)

# 1. Author a classic .mac macro offline
mb = MacroBuilder(
    'dh_prep',
    description='Sort collars and filter high-grade AU',
)
mb.cmd.mgsort(in_i='t_collars', out_o='t_col_srt', keys_f=['BHID'])
mb.cmd.copy(in_i='t_assays', out_o='t_au_hi', retrieval='AU >= 1.0')

# 2. Validate deterministically and save (blocks save if errors > 0)
mac_path = mb.save('dh_prep.mac', validate=True)
report = lint_macro_file(mac_path)
print(f'Valid={report.is_valid}, Errors={report.error_count}')

# 3. Optional: migrate classic .mac -> Python COM or .ipynb
py_res = macro_file_to_python(mac_path)
print(py_res.code)
```

Run inside Studio RM with `!XRUN dh_prep, SYSFILE>dh_prep.mac`.

</td>
<td>

```python
from dmstudio import dmcommands, dm_io, dialog

# 1. Attach to your open Studio RM session
cmd = dmcommands.init()

# 2. Run Datamine processes with modal protection
with dialog.dialog_dismiss_context():
    cmd.mgsort(
        in_i='t_collars',
        out_o='t_col_srt',
        keys_f=['BHID'],
    )
    cmd.copy(
        in_i='t_assays',
        out_o='t_au_hi',
        retrieval='AU >= 1.0',
    )

# 3. Read binary .dm / .dmx output straight into pandas
df = dm_io.read_datamine('t_au_hi.dmx')
print(df[['BHID', 'FROM', 'TO', 'AU']].head())
```

Requires Studio RM open on Windows with an active `.rmproj`.

</td>
</tr>
</table>

---

## 📖 User Guide

### 📋 Prerequisites & Environment Preference

Before setting up `dmstudio`, note what each mode requires:

1. **Windows OS + Datamine Studio RM (for live execution)**: Studio RM runs exclusively on Windows. Live COM scripts, `dm_io`, and running `.mac` files inside Studio RM require a licensed Windows Studio RM installation. *(Offline `dmstudio.macro` authoring, linting, parsing, conversion, and `dmstudio-mcp` discovery run in pure Python.)*
2. **Python Environment (Anaconda/Miniconda Preferred)**:
   * **Preference**: We recommend **Anaconda** or **Miniconda** ([docs.conda.io](https://docs.conda.io/en/latest/miniconda.html)) for managing Python environments and scientific packages.
   * **Alternative (Vanilla Python)**: Install from [Python.org](https://www.python.org/downloads/windows/) with **"Add Python to PATH"** checked.
   * **Also supported**: [uv](https://github.com/astral-sh/uv) for fast virtual environment creation.

Open your Datamine project (e.g., `MyProject.rmproj`) in Studio RM before running any script or notebook that uses live COM automation.

---

### 🛠️ Installation

#### 📦 Option A: Install from PyPI (Recommended)
```bash
pip install dmstudio-rm
```

#### 🔧 Option B: Local Source Installation (For Contributors & Tutorials)
Clone or download this repository (e.g., into `C:\path\to\dmstudio-rm`) and choose one of the options below:

##### Conda (Recommended)
```cmd
cd C:\path\to\dmstudio-rm
conda env create -f environment.yml
conda activate dmstudio
pip install -e .
```

##### Using uv
```cmd
cd C:\path\to\dmstudio-rm
uv venv
.venv\Scripts\activate
uv pip install -r requirements.txt
uv pip install -e .
uv pip install jupyterlab
```

##### One-Click Windows Setup (Vanilla Python)
1. Open **Datamine Studio RM** and load your active project file (e.g., `MyProject.rmproj`).
2. Open the repository folder `C:\path\to\dmstudio-rm`.
3. Double-click **`setup_env.bat`** (or run `.\setup_env.ps1` in PowerShell). This creates `.venv`, installs dependencies (including `pywin32`, `pandas`, `nbformat`, `mcp`), and installs `dmstudio` in editable mode.
4. Double-click **`start_jupyter.bat`** to launch JupyterLab in your browser.

---

### ⚠️ Directory Alignment: Connecting Python & Datamine

> [!IMPORTANT]
> **Working Directory Mismatch**  
> Datamine commands execute relative to your **active Datamine project folder**, whereas Python runs relative to the directory where your **script or Jupyter Notebook** is launched.

#### Best Practice for Aligning Directories

Always place and launch your scripts or Jupyter Notebooks **inside your Datamine project folder** (e.g., `C:\path\to\MyMineProject`).

1. Create a script named `start_project.bat` in your **Datamine Project Folder**:
   ```bat
   @echo off
   call C:\path\to\dmstudio-rm\.venv\Scripts\activate.bat
   jupyter lab
   ```
   *(For Conda, replace the activate call with `call conda activate dmstudio`.)*
2. Double-click `start_project.bat` to launch JupyterLab inside your project directory so Python and Studio RM share the same working folder.

---

### 🚀 Running the Included Tutorials

The repository ships with both **offline synthetic macro tutorials** and **live COM Jupyter notebooks**:

> [!NOTE]
> **Automatic Directory Alignment for COM Tutorials**  
> The included COM notebook tutorials automatically align Python's working directory to `tutorials/test_sandbox/` using `initialize_sandbox()`.

#### Option A: Running from a Local Git Repository

1. **Classic `.mac` & Hybrid Tutorials (`tutorials/macros/`)** — Zero COM required offline:
   * `01_pure_drillhole_prep.mac`: Pure `.mac` drillhole sort (`!MGSORT`), `EXTRA` classification, and `!STATS` against `t_collars` / `t_assays` (0 lint errors).
   * `02_hybrid_cutoff_sweep.py` + `02_hybrid_cutoff_sweep.mac`: Offline Hybrid workflow using `MacroBuilder` to sweep 5 gold cutoffs on `t_mod1` with a 3-stage operator runbook and `pandas` CSV aggregation.
   * `03_parse_lint_convert.py`: Offline `parse_macro`, `lint_macro`, `macro_to_python`, and `macro_to_notebook` walkthrough.
2. **COM Workflows & Case Studies (`tutorials/workflows/`)** — Open `tutorials/test_sandbox/Project.rmproj` in Studio RM first:
   * Start with `holes3d_desurvey/Holes3D_Tutorial.ipynb` or `grade_estimation/Grade_Estimation_Examples.ipynb`, or explore `ai_agent_workflow_tutorial.ipynb`.
3. **Single-Command COM Collections (`tutorials/collections/`)**:
   * Reference `.ipynb` notebooks for verified commands (`cokrig_example.ipynb`, `estima_example.ipynb`, `protom_example.ipynb`, etc.).

#### Option B: Downloading Tutorials Dynamically (For `pip` / `conda` Installs)

If you installed `dmstudio-rm` without cloning the repository, use `dmstudio.download_tutorials(target_dir, include='all')`:

```python
import dmstudio

# Download only the lightweight offline classic .mac & Hybrid tutorials (no 200 MB Database)
dmstudio.download_tutorials(r'C:\path\to\workspace', include='macros')

# Or download only the COM notebooks + test_sandbox + Database
dmstudio.download_tutorials(r'C:\path\to\workspace', include='notebooks')

# Or download everything (default, backward-compatible)
dmstudio.download_tutorials(r'C:\path\to\workspace', include='all')
```

---

### 💡 Live COM Scripting Reference

For live COM automation in a Jupyter Notebook:

```python
from dmstudio import dmcommands

# 1. Connect to your open Studio RM session (automatically detects version)
cmd = dmcommands.init()

# 2. Sort drillhole assays by Hole ID (BHID) and Depth (FROM)
cmd.mgsort(in_i='assays', out_o='sorted_assays', keys_f=['BHID', 'FROM'])

# 3. Filter for samples with gold grade (AU) greater than 1.5
cmd.copy(in_i='sorted_assays', out_o='high_grade_assays', retrieval='AU > 1.5')
```

#### Unified Command Wrapper Architecture & Suffix Guide

* **Verified & Experimental (`from dmstudio import dmcommands, dmfiles`)**: Over 280 command wrappers are exposed on `dmcommands.init()` and `dmfiles.init()`. Unverified experimental wrappers emit a `UserWarning` when called.
* **Suffix Naming Convention**:

| Suffix | Meaning | Example |
|--------|---------|---------|
| `_i` | **Input File** | `in_i='assays'` |
| `_o` | **Output File** | `out_o='sorted_assays'` |
| `_f` | **Field Name** | `keys_f=['BHID']` |
| `_p` | **Parameter Value** | `allrecs_p=1` |

#### Direct Binary Table I/O & Modal Dismissal

**Prefer canonical modules (`dm_io`, `dialog`, `command_registry`).** Older scripts may import `from dmstudio import agent`, which re-exports these helpers for backward compatibility.

```python
from dmstudio import dmcommands, dm_io, dialog

cmd = dmcommands.init()
with dialog.dialog_dismiss_context():
    cmd.copy(in_i='assays', out_o='high_grade_assays', retrieval='AU > 1.5')

# Read/write .dm or .dmx directly via DmFile.DmTableADO
df = dm_io.read_datamine('high_grade_assays.dmx')
dm_io.to_datamine(df, 'from_pandas.dmx')
```

#### Important COM Scripting Rules

1. **No Backslashes or Spaces in Command Paths**: Register external files with `cmd.oScript.ActiveProject.AddFile(r'C:\My Data\file.dm')`, then pass the logical name (`in_i='file'`).
2. **In-Memory Scratch Files**: Leading underscore names (e.g., `_sorted`) remain in RAM and are not written to disk; use non-`_` names for durable outputs.
3. **Blocking Modals**: Wrap risky COM calls in `dialog.dialog_dismiss_context()`. Full COM & `.mac` checklist: [AGENTS.md](AGENTS.md).

---

### 🤖 AI Integration & 3-Layer Onboarding

`dmstudio` provides a 3-layer AI onboarding stack for Antigravity, Claude Code, Claude Desktop, Cursor, and Windsurf:

1. **Layer 1 — Unified `dmstudio` Agent Skill (`.agents/skills/dmstudio/`)**: Progressive-disclosure workflow router (`SKILL.md`) plus four focused reference guides (`mac-syntax`, `hybrid-handoff`, `com-notebooks`, `extra-syntax`). Defaults to offline-first classic `.mac` workflows and routes to Hybrid or Pure Python/COM only when triggered.
2. **Layer 2 — Skill Installer CLI (`dmstudio.skill`)**: Installs `SKILL.md` and `references/*.md` into project or global directories for Antigravity (`.agents/skills/dmstudio`), Claude Code (`.claude/skills/dmstudio`), Cursor (`.cursor/skills/dmstudio`), or `all`:
   ```cmd
   python -m dmstudio.skill --install --target all
   ```
   *(Or in Python: `import dmstudio; dmstudio.install_agent_skills(target='antigravity')`.)*
3. **Layer 3 — 12-Tool `dmstudio-mcp` Server (`dmstudio.mcp_server`)**: Exposes offline `.mac` tooling, command schema discovery, skill resources, and isolated out-of-process execution:
   ```cmd
   python -m dmstudio.mcp_server --install
   ```

#### 💬 AI-Assisted Setup Prompt (Recommended)

Copy and paste this prompt into your IDE's AI assistant to configure both the unified skill and the 12-tool MCP server for your workspace:

```text
I want to set up the `dmstudio` AI tools and unified Agent Skill for this project. Please run the setup:

1. Locate the active Python environment where `dmstudio` is installed (checking `.venv`, `venv`, `.conda`, or `python -c "import sys; print(sys.executable)"`).
2. Run `python -m dmstudio.skill --install --target all` (or `--target antigravity` / `claude` / `cursor` as appropriate for this IDE) to install `SKILL.md` and `references/*.md`.
3. Register the 12-tool `dmstudio` MCP server in the IDE's local/project MCP config (e.g. `.mcp.json`, `.cursor/mcp.json`, `.windsurf/mcp.json`, or Claude Desktop via `python -m dmstudio.mcp_server --install`) pointing `command` to the absolute Python executable and `args` to `["-m", "dmstudio.mcp_server"]`.
4. Verify offline imports (`python -c "import dmstudio, dmstudio.macro; print('ready')"`) and tell me once complete so I can reload my chat session.
```

#### 12-Tool `dmstudio-mcp` Surface & COM Isolation

To prevent project locking and Studio RM crashes, the MCP server **never imports `win32com` or touches COM in-process**. Automated verification (`run_and_diagnose_macro` and `run_and_diagnose_notebook`) spawns short-lived, isolated subprocesses with modal auto-dismissal and timeouts.

* **Classic `.mac` & Routing Tools (Offline)**:
  * `assess_workflow_mode` — Route tasks across Pure `.mac`, Hybrid, Pure Python/COM, and Manual GUI steps
  * `parse_macro` — Parse `.mac` text/files into line-anchored `MacroDocument` IR
  * `lint_macro` — Run deterministic offline syntax/schema/capability diagnostics
  * `build_macro` — Construct `.mac` files from declarative steps with a `strict_lint` write gate
  * `convert_macro` — Convert `.mac` files/text to Python COM scripts or Jupyter `.ipynb` notebooks
* **Command Discovery, Notebooks & Logs (Offline)**:
  * `list_commands`, `get_command_schema`, `search_commands`, `create_jupyter_workflow`, `read_recent_command_log`
* **Headless Execution Tools (Out-of-Process Subprocess)**:
  * `run_and_diagnose_macro` — Lint-gate, stage under 56-char `SYSFILE>`, run `!NOXRUN` / `!XRUN`, and return `Command.log` deltas
  * `run_and_diagnose_notebook` — Execute `.ipynb` cells sequentially and pair tracebacks with `Command.log` deltas
* **MCP Resources & Prompts**:
  * Resources: `resource://dmstudio/skill`, `resource://dmstudio/references/{topic}` (`mac-syntax`, `hybrid-handoff`, `com-notebooks`, `extra-syntax`), and legacy alias `resource://dmstudio/agent-rules`
  * Prompts: `dmstudio-workflow` and legacy alias `dmstudio-rules`

Full registration details: [AGENTS.md](AGENTS.md).

---

## 🛠️ Developer & Contributor Guide

Depth lives in **[AGENTS.md](AGENTS.md)**; the essentials are below.

### 🧪 Running Test Suites

#### Tier 1: Offline Suite (Zero Studio RM / Zero License Required)

Runs on Windows or Linux without Studio RM:

```cmd
.venv\Scripts\python -m unittest -v tests/test_macro_capabilities.py tests/test_macro_builder.py tests/test_macro_parser.py tests/test_macro_linter.py tests/test_macro_converter.py tests/test_macro_runner.py tests/test_mcp_server.py tests/test_skill.py tests/test_bootstrap.py tests/test_output_capture.py tests/test_validator.py tests/test_notebook_runner.py
```

#### Tier 2: Live Studio RM Sandbox Suite (Open `tutorials/test_sandbox/Project.rmproj` First)

```cmd
.venv\Scripts\python -m unittest -v tests/test_sandbox_macro.py tests/test_sandbox_batch_append.py tests/test_sandbox_export.py tests/test_sandbox_transform_model.py
.venv\Scripts\python tests\run_sandbox_tests.py
```

### ⚙️ Developer Helper Scripts

* **`tests/generate_wrappers.py`**: Regenerates `dmstudio/dmcommands.py` / `dmfiles.py` wrapper classes from Studio RM help XML.
* **`tests/generate_collections.py`**: Regenerates individual sandbox notebooks under `tutorials/collections/` for verified core commands.
* **`tests/restructure_case_studies.py`**: Workflows/case-studies layout helper.
* **`dmstudio.macro.MacroBuilder` & `dmstudio.notebook_builder.NotebookBuilder`**: Programmatic offline `.mac` and `.ipynb` builders.

Changelog: **[CHANGELOG.md](CHANGELOG.md)**. Domain vocabulary: **[CONTEXT.md](CONTEXT.md)**.

---

## ⚖️ License & Attribution

This repository is a combined work licensed under the **GNU General Public License v3.0 (GPL-3.0)**. 

* Original work Copyright (c) 2018 Sean D. Horan — released under [MIT License](LICENSE.txt) (terms preserved at the end of LICENSE.txt).  
* Modifications and new contributions Copyright (c) 2026 Achmad Nazar Abrory — released under GPL-3.0.

See the [LICENSE.txt](LICENSE.txt) file for the full GPL-3.0 text, original MIT terms, and trademark/affiliation disclaimers.
