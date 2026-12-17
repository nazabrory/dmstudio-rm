# Classic Datamine `.mac` Syntax & Idioms Reference

Consult this reference whenever authoring, editing, or debugging classic Datamine Studio RM `.mac` files.

## Hard Studio RM Limits (Linter Errors)

- **Envelope**: Every macro block begins with `!START <macroname> [<description>]` (whitespace-separated; never attach a comma directly to `<macroname>`) and ends with `!END`.
- **Macro name**: ≤8 alphanumeric characters (`!START CUT_EVAL` is valid; `!START CUT_EVALUATION` fails).
- **Line length**: Strictly ≤256 characters per physical line (target ~100–120 chars).
- **Whitespace**: Spaces only — **no `<Tab>` characters** anywhere in the file.
- **No myth directives**: Never emit `!LOCVAR`, `!LOOP`, `!ENDLOOP`, `!RUNMAC`, `!ENDM`, `!ECHOON`, `!ECHOOFF`, `!WAIT`, or `!STOP`. Classic Studio RM does not recognize them.
- **Balanced control flow**: Every block `!IF (...)` must close with `!ENDIF`; every `!GOTO` / `!GOSUB` target must have a matching label (`!<name>:` or `:<name>`).

## Canonical Formatting & Directives

- **Project database mode**: Emit `!LOCDBOFF` near the top of the macro by default (unless the user explicitly needs local DB indexing).
- **Comments**: Use `#` for comments (`!REM` is valid but `#` is canonical).
- **Variables**: Declare with `!LET $NAME#=value` and reference as `$NAME#`. Concatenate directly for wireframe pairs (`$TOPO#tr`, `$TOPO#pt`).
- **Parameter syntax**:
  - Input/output files: `&IN(model_in)`, `&OUT(model_out)`
  - Field names: `*KEY1(BHID)`, `*F1(NI)`
  - Numeric/flag parameters: `@CUTOFF=1.5`, `@PRINT=1`
  - Line continuation: trailing comma `,` at end of line, indented with spaces on the next line.
- **Paths**: Use logical project filenames (≤56 chars for `SYSFILE>`). Avoid Windows backslashes outside `!OPSYS`.
- **Scratch files**: Leading underscore (`_tmp_bm`) stays in memory and is not written to disk; use non-`_` names for durable outputs.

## Inline Stdin Blocks & Terminators

Because macros run with `!KBOFF` active, interactive process prompts are supplied as inline lines immediately below the `!PROCESS` call. Always include the exact process terminator:

| Process | Inline Stdin Pattern | Required Terminator |
| :--- | :--- | :--- |
| `!EXTRA` | Expression lines (see `extra-syntax.md`) | `GO` |
| `!INPFIL` | Data definition lines (never use `!` inside DD) | `]` then `ok` then `!` |
| `!PROTOM` | Sequential prototype answers (origin, cell size, count) | Process-defined final prompt |
| `!OUTPUT` | Target CSV/output path line (with `@CSV=1.0`) | Path line completes input |
| `!PICREC` | Record selection lines | `END` |
| `!OPSYS` | Windows shell commands (backslashes allowed here) | `EXIT` |

## Table-Driven Control Flow (When Pure `.mac` Loops Are Explicitly Requested)

Classic `.mac` has no `for`/`while` loop syntax. Iterate over rows using `!FILE` / `!FIELD` with `!IF ... GOTO` and labels (`!<LABEL>:` or `:<LABEL>`):
- Prefer **Hybrid** (`Python → .mac`) when iterating over ≥5 pits/models/cutoffs to avoid `!GOTO` drift.
- Only emit `!GOTO` loops when the user explicitly requires zero Python dependency.
