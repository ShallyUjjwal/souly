# Archived scratch artifacts — Phase 1 frontend stabilization

These files were found in the `frontend/` root and were not referenced by the
application, the test suite, or either build configuration. They were moved
here (outside `frontend/src`) with a `.bak` suffix so TypeScript and ESLint no
longer treat them as source, without weakening `tsconfig.json` or
`eslint.config.mjs`.

Nothing was deleted. Contents are byte-for-byte preserved.

| File | What it was |
|---|---|
| `t.tsx.bak` | 268-byte fragment of a dataset-picker button (`cn`, `selected`, `r` undefined) |
| `t2.tsx.bak` | Partial duplicate of `AddToReportDialog`; the maintained version lives in `src/components/reports/report-components.tsx` |
| `t3.tsx.bak` | Duplicate of `t.tsx` |
| `test_empty.tsx.bak` | Fragment of the report empty state; maintained copy is inside `report-components.tsx` |
| `report-components.tsx.crlf.bak` | 29 KB CRLF working copy of an earlier `report-components.tsx` |
| `new_blocks.txt.bak` | JSX block snippets used during manual editing |
| `check_braces.js/.py.bak`, `find_backticks.js/.py.bak` | One-off source scanners |
| `check_div.mjs.bak`, `edit_switch.mjs.bak`, `fix_dialog.mjs.bak`, `scan_tsx.js.bak` | One-off codemods/scanners |
| `edit_components.mjs/.py.bak` | One-off bulk-edit scripts |
| `tsconfig.bak.json.bak` | Stale copy of `tsconfig.json` (identical at archive time) |
| `frontend.log.bak` | Local dev-server log |

If any snippet is ever needed, it is still here in full; none of it is
production code.
