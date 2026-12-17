# Pure Python/COM & Jupyter Notebook Reference

Consult this reference **only** when a request requires a live Studio RM COM session (mid-run Studio↔Python branching, active-project COM manipulation, `notebook_runner` verification, or user-requested `.ipynb`).

## Project Directory Isolation

- All input (`in_i`, `in1_i`) and output (`out_o`, `out1_o`) arguments must be **logical names** inside the active Studio RM project folder.
- To use an external file, register it first via COM, then reference only its logical name:
  ```python
  from dmstudio import initialize

  oScript = initialize.studio('StudioRM')
  oScript.ActiveProject.AddFile(absolute_path)
  ```

## Critical COM Engineering Constraints

- **No backslashes or spaces in `Parsecommand()` args**: Pass logical names after `ActiveProject.AddFile()`.
- **Scratch files**: Leading underscore (`'_temp'`) stays in memory; omit `_` for durable disk outputs.
- **Modal dialog hang protection**: `Parsecommand()` runs on the main UI thread. Wrap commands that may trigger popups:
  ```python
  from dmstudio.dialog import dialog_dismiss_context

  with dialog_dismiss_context():
      dm_cmd.some_command(...)
  ```
- **1-indexed ADO tables**: `DmFile.DmTableADO` fields (`Schema.GetFieldName(1)`) are 1-indexed.
- **Canonical modules**: Import from `dmstudio.dmcommands`, `dmstudio.dmfiles`, `dmstudio.dm_io`, `dmstudio.command_registry`, `dmstudio.dialog`, `dmstudio.notebook_builder` (avoid `dmstudio.agent` in new code).

## MCP COM Isolation Policy

- `dmstudio-mcp` never holds an in-process COM session.
- Deliver live COM workflows as Jupyter `.ipynb` notebooks via `NotebookBuilder` / `create_jupyter_workflow`, and verify them out-of-process with `run_and_diagnose_notebook` when a live Studio RM project is open.
