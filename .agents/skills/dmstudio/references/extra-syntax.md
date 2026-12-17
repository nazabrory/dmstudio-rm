# Datamine `EXTRA` Expression Syntax Reference

Consult this reference whenever writing `EXTRA` expressions — whether inside a `.mac` `!EXTRA` inline stdin block (`MacroBuilder.extra(..., expression=[...])`) or via Python COM (`dm_cmd.extra(..., arguments=...)`).

1. **String literals**: Always use **double quotes** (`"HIGH_GRADE"`). Single quotes are not string delimiters in `EXTRA`.
2. **New field declarations**:
   - Numeric: append `;N` (`LENGTH;N = TO - FROM`).
   - Alphanumeric (string, max 256): append `;A<len>` (`LITH;A12 = "BASALT"`).
3. **Reserved characters & function-name collisions**: Enclose field names containing `+ - / * = < > ( )` or matching `EXTRA` functions (`min`, `max`, `type`) in square brackets (`[g/t]`, `[max]`).
4. **Missing values**: Test with `ABSENT()` (`IF (NI == ABSENT()) NI = 0.0 END`). Use `minia(...)` / `maxia(...)` to ignore absent values.
5. **Conditionals**:
   - `ELSEIF` is **one word** (never `ELSE IF`).
   - Every `IF` requires a matching `END`.
   - **No `#` comments inside `IF ... END` blocks.**
6. **Sequential dependency**: Any field used in `prev(FIELD)`, `next(FIELD)`, or a formula must already exist in the input schema or be declared on an earlier line. Use `first()` / `last()` for boundary checks.
7. **Scratch field cleanup**: `erase(F1, F2)` removes temporary fields before writing output, but crashes if a listed field was not created earlier.
8. **Macro terminator**: Inside a classic `.mac` `!EXTRA` block, end the expression block with `GO` on its own line (`MacroBuilder.extra(..., expression=[...])` appends `GO` automatically if omitted).
