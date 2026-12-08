# Souly Dashboard Builder — API Reference

All routes are under `/dashboards` and are protected by the existing server API
key and workspace-access dependencies. Mutations require an editor role; reads
require a viewer role. Errors use Souly's established shape:

```json
{"error": {"code": "CODE", "message": "Human-readable message", "details": {}}}
```

## Board endpoints

### `POST /dashboards`

Create a board.

```json
{
  "dataset_id": "uuid",
  "name": "Revenue overview",
  "description": "Optional",
  "filters": []
}
```

Returns `201 DashboardDetail`.

### `GET /dashboards?dataset_id=uuid`

Returns `{ "dashboards": DashboardSummary[] }`, including `item_count`. The
optional dataset filter is the same one used by the add-to-board picker.

### `GET /dashboards/{dashboard_id}`

Returns the full board in one request: metadata, `filters`, `warnings`, and items
with embedded `analysis` briefs (`result`, `visualization`, `insights`, `sql`,
`summary`).

### `PATCH /dashboards/{dashboard_id}`

PATCH semantics. Fields: `name`, `description`, `filters`.

```json
{"filters": [{"column": "region", "operator": "eq", "value": "North"}]}
```

Filters are validated against the dataset profile. Returns `DashboardDetail`.

### `DELETE /dashboards/{dashboard_id}`

`204`. Deletes the board and its items; referenced analyses remain in dataset
history.

### `POST /dashboards/{dashboard_id}/refresh`

Re-executes every spec-backed widget with the current global filters. Returns
`DashboardDetail`. Legacy spec-less cards are left unchanged.

## Widget endpoints

### `POST /dashboards/{dashboard_id}/widgets`

```json
{
  "widget": {
    "widget_type": "bar",
    "title": "Revenue by region",
    "metric": "revenue",
    "aggregation": "sum",
    "dimension": "region",
    "time_column": null,
    "time_granularity": "month",
    "filters": [],
    "chart_configuration": {"limit": 20, "sort": "desc"}
  },
  "position_x": 0,
  "position_y": 0,
  "width": 6,
  "height": 4
}
```

Returns `201 DashboardItemDetail` with the persisted specification and the
verified analysis brief. The backend generates and validates the SQL.

### `PATCH /dashboards/{dashboard_id}/widgets/{item_id}`

PATCH semantics. Send `widget` to change the specification (which rebuilds the
analysis), or layout/title fields alone to avoid a query.

```json
{"widget": {"widget_type": "line", "metric": "revenue", "aggregation": "sum", "time_column": "month"}}
```

Returns `DashboardItemDetail`.

### `DELETE /dashboards/{dashboard_id}/widgets/{item_id}`

`204`. Removes the item and leaves its referenced analysis in history.

### Legacy item endpoints

`POST|GET /dashboards/{id}/items` and `PATCH|DELETE /dashboards/{id}/items/{item_id}`
remain for adding/editing existing analyses, including the existing
"Add to Board" flow. These endpoints accept only presentation configuration
(`show_title`, `show_description`, `show_legend`) and cannot change a widget's
analysis relationship.

## AI endpoints

### `POST /dashboards/{id}/ai/generate`

Populate an **empty** board from a prompt.

```json
{"prompt": "Create a sales dashboard with revenue, monthly trend and top regions."}
```

Returns `DashboardDetail`. `warnings` explains omitted/unsupported requests.
Errors include `DASHBOARD_NOT_EMPTY`, `DASHBOARD_AI_NO_SUPPORTED_WIDGETS`,
and the provider's existing AI error codes.

### `POST /dashboards/ai`

Create a new board and generate it in one request.

```json
{"dataset_id": "uuid", "prompt": "...", "name": "Optional title"}
```

Returns `201 DashboardDetail`.

### `POST /dashboards/{id}/ai/edit`

Ask for a proposal. Nothing is applied.

```json
{"prompt": "Replace the pie chart with a bar chart and add a region filter."}
```

```json
{
  "assistant_message": "I'll replace ...",
  "operations": [
    {"op": "update_widget", "widget_id": "uuid", "widget": {"widget_type": "bar", "...": "..."}}
  ],
  "warnings": []
}
```

Operations are one of `add_widget`, `update_widget`, `remove_widget`,
`move_widget`, `set_filters`, `set_metadata`.

### `POST /dashboards/{id}/ai/apply`

Apply a reviewed proposal. The server revalidates all operations and applies
them atomically. No AI provider is required for this step.

Request body is the `DashboardEditProposal` returned by `/ai/edit`.

Returns `DashboardDetail`.

## Templates

### `GET /dashboards/templates?dataset_id=uuid`

Returns `DashboardTemplateSummary[]`:

```json
{
  "id": "sales",
  "name": "Sales",
  "description": "Revenue, growth, product, region and margin.",
  "widget_count": 5,
  "supported_widget_count": 4,
  "warnings": ["Profit margin needs numeric revenue and cost columns, so it was skipped."]
}
```

### `POST /dashboards/from-template`

```json
{"dataset_id": "uuid", "template_id": "sales", "name": "Sales board"}
```

Creates a new board with only supported widgets. Returns `201 DashboardDetail`.

## Export

### `GET /dashboards/{id}/export?format=csv|xlsx`

Returns an attachment generated from persisted analysis results only. No SQL is
re-executed. CSV columns: `widget, widget_type, row, column, value`. XLSX uses
one sheet per widget. Both neutralize spreadsheet formula prefixes.

## Core error codes

| Code | Meaning |
|---|---|
| `DATASET_NOT_FOUND` | Board/dataset id does not resolve for this workspace |
| `DASHBOARD_NOT_FOUND` | Board id does not resolve for this workspace |
| `DASHBOARD_ITEM_NOT_FOUND` | Item is not on this board |
| `DASHBOARD_FULL` | Widget limit reached |
| `INVALID_WIDGET_METRIC` | Metric not in profile or wrong type for aggregation |
| `INVALID_WIDGET_AGGREGATION` | Unsupported aggregation/derived combination |
| `INVALID_WIDGET_DIMENSION` | Missing/invalid grouping or time column |
| `INVALID_WIDGET_FILTER` | Unknown column, bad operator/value, too many filters |
| `UNSUPPORTED_WIDGET_METRIC` | Derived metric lacks required columns |
| `WIDGET_SQL_VALIDATION_FAILED` | SQLGlot safety boundary rejected the generated SQL |
| `WIDGET_QUERY_FAILED` | Read-only execution failed |
| `INVALID_WIDGET_DATASET` | Widget dataset differs from board dataset |
| `DASHBOARD_AI_NO_SUPPORTED_WIDGETS` | Request had no calculable widgets |
| `DASHBOARD_TEMPLATE_EMPTY` | Template has no supported widgets for this profile |
| `DASHBOARD_NOT_EXPORTABLE` | No completed widget results |

## Example: create and inspect a widget

```bash
curl -X POST http://localhost:3000/api/backend/dashboards/$BOARD/widgets \
  -H 'Content-Type: application/json' \
  -d '{
    "widget": {
      "widget_type": "kpi",
      "title": "Total revenue",
      "metric": "revenue",
      "aggregation": "sum",
      "filters": []
    },
    "width": 3,
    "height": 2
  }'
```

The response includes `analysis.result.rows`, which are the persisted values the
UI displays; it also includes `analysis.sql.normalized_sql` and validation
metadata for evidence.
