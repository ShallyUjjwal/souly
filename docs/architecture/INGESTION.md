# Dataset ingestion: CSV, JSON and workbooks

Everything below is implemented by `backend/app/services/ingestion_service.py`;
the HTTP surface lives in `backend/app/routers/datasets.py`.

Supported formats and extensions:

| Format | Extensions | Endpoint |
| --- | --- | --- |
| CSV | `.csv` | `POST /datasets/upload` |
| Excel (single worksheet) | `.xlsx`, `.xls` | `POST /datasets/upload` |
| JSON | `.json` | `POST /datasets/upload` |
| Excel (one or many worksheets) | `.xlsx`, `.xls` | `POST /datasets/inspect` + `POST /datasets/upload/workbook` |

Common rules for every format:

- Extension and content are both verified. `.xlsx`/`.xls` are sniffed for their
  ZIP/OLE2 magic numbers; `.csv`/`.json` are rejected if they contain NUL bytes.
  A renamed file is rejected instead of being mis-parsed.
- Maximum upload size is `max_upload_size_mb` (50 MB) and the request body limit
  is 60 MB. The endpoint reads at most limit + 1 byte.
- Every dataset becomes its own PostgreSQL table plus `Dataset`/`DataColumn`
  rows. Only a 100%-valid typed conversion is written; anything else keeps the
  column as text with the invalid values reported, never silently NULLed.
- Original values are retained in an all-text `raw_*` snapshot table, so a later
  schema change can be validated and rebuilt without the source file.
- Uploads default to synchronous processing. `POST /datasets/upload?background=true`
  stages the file and processes it after the response; the workbook endpoint is
  always synchronous.

## JSON datasets

`POST /datasets/upload` with a `.json` file, `multipart/form-data`, field `file`.

The document must be a **single JSON document whose top level is an array of
objects**. JSON Lines/NDJSON is deliberately not accepted: one document, one
dataset, so a malformed byte fails loudly instead of quietly changing shape.

```json
[
  {"id": 1, "customer": {"name": "Ana", "address": {"city": "Lisbon"}}, "total": 10.5},
  {"id": 2, "customer": {"name": "Bo", "address": {"city": "Porto"}}, "tags": ["vip", "eu"]}
]
```

How values map to columns:

- Nested objects are flattened to **dot-separated paths**: `customer.name`,
  `customer.address.city`.
- Arrays are stored as **compact JSON text** in a single column:
  `["vip","eu"]`, `[1,{"k":"v"}]`.
- An empty object is stored as the compact JSON text `{}` rather than dropped.
- A **missing key** becomes `NULL`, and an explicit `null` also becomes `NULL`.
- Duplicate rows are preserved; nothing is deduplicated.
- Column order follows first appearance across the document's objects.
- A literal key containing `.` is escaped (`a.b` → `a\.b`), so it cannot collide
  with the nested path `a.b`. Column identifiers are then normalized to safe SQL
  names and deduplicated deterministically (`a_b`, `a_b_2`); **no value is
  overwritten**.

Errors (HTTP 422, `error.code`):

| Code | Cause |
| --- | --- |
| `UNSUPPORTED_FILE_TYPE` | Not `.csv`, `.xlsx`, `.xls` or `.json` |
| `EMPTY_FILE` | Zero bytes, or whitespace only |
| `FILE_TOO_LARGE` | Above the configured limit |
| `INVALID_DATASET` | Not UTF-8, malformed JSON, NDJSON, top level not an array, a row that is not an object, or no columns/rows |

## Workbooks with one or many worksheets

### 1. Inspect (read-only)

`POST /datasets/inspect`, `multipart/form-data`, field `file`.

```json
{
  "filename": "quarterly.xlsx",
  "source_type": "xlsx",
  "sheets": [
    {"name": "Sales", "row_count": 120, "column_count": 4, "columns": ["Product", "Units", "Price", "Date"]},
    {"name": "Returns", "row_count": 8, "column_count": 3, "columns": ["Product", "Refund", "Date"]}
  ],
  "sheet_count": 2,
  "max_sheets": 20
}
```

Inspection creates no dataset, no table and no rows. Unnamed header cells are
reported as `Column 1`, `Column 2`, … for display only.

### 2. Import the selection

`POST /datasets/upload/workbook`, `multipart/form-data`:

- `file` — the workbook (the same bytes that were inspected).
- `sheets` — repeat the field once per worksheet, e.g.
  `sheets=Sales&sheets=Returns`. Each selected worksheet becomes a **separate
  dataset** with its own table, schema and profile. Sheets are never combined.

```json
{
  "filename": "quarterly.xlsx",
  "source_type": "xlsx",
  "datasets": [
    {"id": "…", "name": "Quarterly — Sales", "sheet_name": "Sales", "row_count": 120, "status": "ready", "...": "…"},
    {"id": "…", "name": "Quarterly — Returns", "sheet_name": "Returns", "row_count": 8, "status": "ready", "...": "…"}
  ],
  "errors": [
    {"sheet_name": "Notes", "code": "EMPTY_SHEET", "message": "The worksheet has no data rows to import.", "dataset_id": null}
  ],
  "imported_count": 2,
  "failed_count": 1
}
```

Behaviour and limits:

- Maximum **20 worksheets** per import (`max_sheets` above). Selecting more is
  rejected before anything is created.
- An empty or header-only worksheet is reported in `errors` and produces **no
  dataset row**.
- A worksheet that fails during processing is marked `failed` (visible as a
  dataset with `status=failed` and a sanitized error message) and reported in
  `errors` with its `dataset_id`; sheets that already succeeded stay ready and
  keep their data. A partial import is therefore explicit, never silently lost.
- Duplicate names in `sheets` are imported once.
- Unknown worksheet names, an empty selection, and non-workbook files are
  rejected for the whole request before any dataset is created.

Workbook errors (HTTP 422, `error.code`):

| Code | Cause |
| --- | --- |
| `UNSUPPORTED_FILE_TYPE` | Not `.xlsx`/`.xls` (inspect only accepts workbooks) |
| `NO_SHEETS_SELECTED` | `sheets` resolved to nothing |
| `TOO_MANY_SHEETS` | More than 20 selected |
| `SHEET_NOT_FOUND` | A selected name is not in the workbook |
| `INVALID_DATASET` | The bytes are not a readable workbook |

## Capacity and isolation

- Guest sessions enforce `GUEST_DATASET_LIMIT` **before** any row is written.
  A workbook counts every selected worksheet, so a guest cannot exceed the cap
  with one multi-sheet import. The check and the first insert happen under the
  guest session fence.
- Workspace uploads currently have no dataset-count cap, so there is nothing to
  enforce for them; workspace boundaries are still applied to every created
  dataset.
- Each worksheet is processed in its own transaction. A failure rolls back only
  that worksheet's table and columns.

## Backward compatibility

- `POST /datasets/upload` is unchanged for CSV. For `.xlsx`/`.xls` it still
  imports the **first worksheet only**, so existing single-sheet uploads behave
  exactly as before; multi-sheet import is an explicit opt-in through the new
  endpoint.
- Existing response fields are untouched; `sheet_name` is additive (`null` for
  CSV/JSON and first-sheet uploads).
- `Widen ck_datasets_source_type` and the nullable `sheet_name` column are added
  by migration `0022_json_and_sheets`.

## Tests

- `backend/tests/test_ingestion_json.py` — JSON contract, flattening, collisions,
  nulls, duplicates, malformed/NDJSON/encoding errors.
- `backend/tests/test_ingestion_workbook.py` — inspection, per-sheet datasets,
  subset selection, empty sheets, failure isolation, selection limits, capacity.
- `backend/tests/test_datasets_api.py` — JSON upload, inspect, workbook upload
  and `sheet_name` on list/detail responses.
- `backend/tests/test_ingestion.py` — unchanged CSV/single-sheet regressions.

## Known limitations

- Workbook import is synchronous. A large workbook holds the request open for
  the duration of its sheets; there is no background/polling variant yet.
- Nested arrays remain JSON text, not a queryable child table.
- JSON documents larger than the configured limit are rejected before parsing.
