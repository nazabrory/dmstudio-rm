---
name: dmstudio
description: Automate Datamine Studio RM workflows offline or live — author, parse, lint, convert, and debug classic .mac macros; build Hybrid .mac + Python analytics/plotting/Excel pipelines; write Pure Python/COM scripts and Jupyter notebooks; and craft Studio RM EXTRA expressions.
---

# Datamine Studio RM (`dmstudio`)

Turn a user's Studio RM problem and workspace files into a deterministically validated workflow — defaulting to offline-first classic `.mac` macros, routing to offline **Hybrid** (`.mac` + Python) when Python strengths are needed, and using **Pure Python/COM** only when a live Studio RM session is required.

## 1. Environment Readiness Gate (Required)

Never deliver an unlinted `.mac` file. Before authoring any workflow, verify that at least one deterministic `dmstudio` runtime is available:

1. **`dmstudio-mcp` tools** are available in this session (`get_command_schema`, `lint_macro`, `build_macro`, `assess_workflow_mode`), **OR**
2. **Local Python `dmstudio`** is importable (`python -c "import dmstudio, dmstudio.macro"`).

If **neither** is available, stop and help the user prepare their environment before generating workflows:
- Install the package: `pip install dmstudio-rm` (or activate the project's Conda/venv environment).
- Optionally register MCP (`python -m dmstudio.mcp_server --install`) and install agent skills (`python -m dmstudio.skill --install`).
- Re-verify `python -c "import dmstudio, dmstudio.macro"` before proceeding.

## 2. Ground in the Workspace & Schemas

- Inspect the user's working directory for real input files (`.dm`, `.dmx`, `.mac`, `.csv`, wireframe `*tr.dm`/`*pt.dm` pairs, configs) so every filename in the output matches actual files on disk.
- Look up any unfamiliar Studio RM process name or parameter via `dmstudio-mcp` (`search_commands`, `get_command_schema`) or Python (`dmstudio.command_registry.get_command_schema`). Never guess parameter names or required flags.
- Respect data prerequisites: verify coordinate-system/bounding-box alignment (e.g., `PROTOM` extents covering samples) and sort inputs (`MGSORT`) before processes that require sorted keys (`ESTIMATE`, `COKRIG`, block-model evaluation).

## 3. Route the Workflow Mode

Use `assess_workflow_mode` (MCP tool or `dmstudio.macro.assess_workflow_mode`) when routing complex requests, and classify against the supported modes before writing files:

| Request Pattern | Mode | Agent Behavior |
| :--- | :--- | :--- |
| Standard file-based Studio RM processes, static/parameterized inputs | **Pure `.mac`** *(or **Pure Python/COM**)* | If the user did not specify a format, briefly offer **`.mac` (recommended — offline, native Studio RM, zero Python dependency)** vs. **`.ipynb` (live COM, interactive inspection)** with pros/cons, and honor their choice. |
| **Soft triggers:** looping over many pits/models/cutoffs, multi-domain pivot assembly, ≥5 repeated process blocks | **Hybrid (recommended)** *(Pure `.mac` allowed on request)* | Warn plainly about `.mac` maintainability traps (`!GOTO` loops, copy-paste drift), recommend **Hybrid**, and still generate **Pure `.mac`** if the user explicitly requires zero Python dependency. |
| **Hard offline triggers:** `.xlsx`/JSON/SQL/API I/O, charts/dashboards, pandas `groupby`/pivots/ML, OS directory globbing, pre-run `.dm` schema inspection | **Hybrid** | Explain the exact `.mac` limitation in plain language and route to offline **Hybrid** (`Python → .mac` and/or `.mac → Python`). |
| **Hard live triggers:** live mid-run Studio↔Python branching, active-project COM manipulation (`ActiveProject.AddFile`, in-memory objects), headless `notebook_runner` verification | **Pure Python/COM** | Explain why a live Studio RM COM session is required and route to `.ipynb` / Python COM. |
| **Interactive GUI commands:** 3D viewport picks (`intext`, `dmedit`, `plot*`, etc.) | **Manual Studio RM step** | Flag as non-automatable in all three modes; isolate as a manual GUI step before or after automated stages. |

## 4. Load Branch References (Progressive Disclosure)

Read **only** the sibling reference file(s) needed for the active branch (locally under `references/` or via `resource://dmstudio/references/{topic}`):

- Authoring, editing, or debugging classic `.mac` files → read [`references/mac-syntax.md`](references/mac-syntax.md) (`mac-syntax`).
- Building an offline **Hybrid** workflow (paired scripts + operator runbook) → read [`references/hybrid-handoff.md`](references/hybrid-handoff.md) (`hybrid-handoff`) and [`references/mac-syntax.md`](references/mac-syntax.md) (`mac-syntax`).
- Building a **Pure Python/COM** script or Jupyter `.ipynb` workflow → read [`references/com-notebooks.md`](references/com-notebooks.md) (`com-notebooks`).
- Writing any `EXTRA` expression (`!EXTRA` in `.mac` or `dm_cmd.extra` in Python) → read [`references/extra-syntax.md`](references/extra-syntax.md) (`extra-syntax`).

## 5. Author → Deterministic Lint → Deliver

1. **Author**:
   - **Pure `.mac`**: Emit a clean classic `.mac` file via `build_macro` (MCP) or `dmstudio.macro.MacroBuilder` (macro names ≤8 chars, lines ≤256 chars, spaces only).
   - **Hybrid**: Emit the paired Python + `.mac` artifacts following the explicit filename contract in `references/hybrid-handoff.md`.
   - **Pure Python/COM**: Construct a Jupyter `.ipynb` (via `NotebookBuilder` or `create_jupyter_workflow`) following `references/com-notebooks.md`.
   - **Legacy migration**: Convert existing `.mac` files to Python or `.ipynb` via `convert_macro` (`macro_to_python` / `macro_to_notebook`).
2. **Validate (Hard Gate for `.mac`)**:
   - Run the offline linter via `dmstudio-mcp` (`lint_macro`, or `build_macro(..., strict_lint=True)`) or Python (`from dmstudio.macro import lint_macro_file; print(lint_macro_file("<path>"))`).
   - Fix **every `error`** diagnostic and re-run until `error_count == 0` (`valid == True`).
   - Review all `warning` diagnostics (e.g., unknown process/param, interactive hazards, uninitialized `$VAR#`, `SYSFILE>` >56 chars) and either fix them or explain them explicitly to the user.
   - When a live Studio RM session is open and headless execution is requested, verify via `run_and_diagnose_macro` or `run_and_diagnose_notebook`.
3. **Deliver**:
   - **Pure `.mac`**: Present the lint summary (0 errors) and the exact Studio RM run instruction (`!XRUN <macroname>, SYSFILE><file.mac>` or macro menu).
   - **Hybrid**: Present the lint summary plus the concise **2–3 step operator checklist** connecting the Python and Studio RM stages.
   - **Pure Python/COM**: Present the notebook path and verification status.
