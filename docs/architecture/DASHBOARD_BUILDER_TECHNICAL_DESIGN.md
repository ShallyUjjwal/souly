# Souly Dashboard Builder — Technical Design

**Status:** Implemented  
**Date:** 2026-11-22  
**Related:** [DASHBOARD_BUILDER_PRD.md](../product/DASHBOARD_BUILDER_PRD.md), [DASHBOARD_BUILDER_API.md](DASHBOARD_BUILDER_API.md), [TDD.md](../testing/TDD.md), [SECURITY.md](../security/SECURITY.md)

## 1. Architecture summary

The builder extends the existing dashboard module rather than creating a second
dashboard system.

```text
Browser (Next.js / React)
  -> typed DashboardWidgetSpec / filters
  -> FastAPI dashboard routes
      -> DashboardService (boards, layout, filters, refresh)
      -> DashboardWidgetService (spec -> analysis)
          -> query_builder.py (deterministic SQL + profile validation)
          -> SQLValidationService (SQLGlot AST boundary)
          -> SQLExecutionService (read-only bounded executor)
          -> Analysis row (persisted evidence)
      -> DashboardAIService (typed specs only)
      -> templates.py / export_service.py
  -> persisted AnalysisBrief, rendered by the existing Recharts components
```

The AI never sees a SQL execution interface. It returns only Pydantic-validated
dashboard or edit specification objects.

## 2. Data model

### Existing models reused

- `Dashboard`: one dataset, name, description, timestamps.
- `DashboardItem`: grid position/size, title, item type, `analysis_id`, JSONB
  `configuration`.
- `Analysis`: persisted verified query, result metadata, execution status.

### Change

`Dashboard.filters` (`JSONB`, nullable) stores a validated list of
`{column, operator, value}` specifications. Widget specifications live in the
existing `DashboardItem.configuration` as:

```json
{
  "widget": {
    "widget_id": "...",
    "widget_type": "bar",
    "title": "Revenue by region",
    "dataset_id": "...",
    "metric": "revenue",
    "aggregation": "sum",
    "dimension": "region",
    "time_column": null,
    "time_granularity": "month",
    "filters": [],
    "chart_configuration": {"limit": 20, "sort": "desc"},
    "query_reference": "<analysis id>",
    "validation_status": "validated"
  }
}
```

Migration: `0017_dashboard_builder` adds only `dashboards.filters`. It is
additive and data-preserving.

## 3. Typed specification

Backend Pydantic contracts live in `backend/app/dashboards/schemas.py`; the
frontend mirrors them in `frontend/src/lib/types.ts`.

- `DashboardWidgetType`: `kpi | line | bar | pie | donut | area | table`.
- `DashboardAggregation`: `sum | avg | count | count_distinct | min | max`.
- `DashboardTimeGranularity`: `day | week | month | quarter | year`.
- `DashboardFilter`: exact column, constrained operator allowlist, value.
- `DashboardWidgetSpec`: widget type, metric, aggregation, one grouping, chart
  options, optional reference/status.
- AI draft schemas deliberately omit `dataset_id`, SQL, HTML and executable
  content.

The frontend never submits SQL. It submits a widget specification and layout.

## 4. Deterministic query builder

`backend/app/dashboards/query_builder.py` is the only path from a widget
specification to SQL.

Validation:

1. Dataset must match the board.
2. Metric must be an exact profile column or a supported derived metric.
3. Numeric aggregations require a numeric column.
4. Count can use `*`; count distinct needs a real column.
5. `profit` and `margin` require numeric `revenue` and `cost`; nothing is
   inferred from similar names.
6. Dimension must be an exact non-grouping column.
7. Time column must be date/datetime and time granularity must be allow-listed.
8. KPI must not have a grouping; line/area need a grouping; bar/pie/donut need a
   dimension.
9. Every filter column is checked against the profile and each value is type
   checked.

SQL construction:

- identifiers use `quote_identifier` and come only from the profile;
- literals are produced by SQLGlot `exp.Literal.string(...)` / `number(...)`;
- aggregate functions are an allowlist;
- date buckets use `DATE_TRUNC('<allowlisted unit>', column)`;
- row limits are bounded by `max_query_rows`;
- no parameter is concatenated from raw request text.

The generated SQL still goes through `SQLValidationService` and
`SQLExecutionService`; the deterministic builder does not bypass either.

## 5. Widget service

`DashboardWidgetService`:

- loads the dataset profile;
- calls `build_widget_query`;
- validates the generated SQL;
- creates a pending `Analysis`, executes read-only SQL, records result and
  validation metadata, marks the analysis completed;
- creates/updates the `DashboardItem` and stores the specification with its
  `query_reference`;
- returns an embedded `AnalysisBrief` so the browser needs no second query.

Widget create/update/refresh is transactional. AI apply uses `commit=False` for
each widget and one final commit, so a failed proposal does not leave a partial
dashboard.

## 6. AI specification workflow

`DashboardAIService` uses the existing `AIProvider.generate_structured_output`
and the existing sanitized dataset context.

1. Ask for `AIDashboardDraft` or `AIDashboardEditDraft`.
2. Convert draft widgets to `DashboardWidgetSpec`.
3. Validate each widget with `build_widget_query` **without executing** it.
4. Omit invalid/supportedness failures and add warnings.
5. Create the accepted widgets through the normal widget service.

For generation, all accepted widgets are executed and persisted. For editing,
the first request returns a proposal; the user applies it explicitly. Apply
re-validates every operation and rebuilds only affected analyses. A provider
outage does not prevent applying a proposal the user already reviewed.

The prompt includes exact available metrics, dimensions and date columns. The
dataset metadata is labeled as untrusted data. Unsupported requests are surfaced
verbatim as warnings and are never replaced by fabricated values.

## 7. Templates

`backend/app/dashboards/templates.py` defines five code-based templates. Each
template reads the profile and emits only supported specs. It reports warnings
for skipped parts. Template application goes through the same widget service, so
templates cannot create unverified data.

## 8. Global filters

Dashboard filters are validated on write and applied when a widget is created or
refreshed. `DashboardService.refresh_dashboard` rebuilds spec-backed widgets with
the current filters in one transaction. Legacy, spec-less analysis cards are left
untouched because they have no rebuildable specification.

## 9. Export

`backend/app/dashboards/export_service.py` reads each widget's persisted Analysis.
It never executes SQL. CSV is long-form; XLSX is one sheet per widget. Formula
injection prefixes are neutralized in both formats.

## 10. Frontend design

- `frontend/src/app/dashboard/[dashboardId]/page.tsx` mounts `DashboardStudio`.
- `frontend/src/components/dashboards/dashboard-studio.tsx` owns navigation,
  filters, templates, settings, export, AI panel, widget editor and drag/drop.
- `dashboard-components.tsx` renders cards from the persisted widget type and
  analysis brief, with edit/move/resize/drag controls.
- `globals.css` defines responsive 1/8/12-column canvas rules.
- No new chart library was added; the existing Recharts renderer is reused.

Save behavior is immediate/automatic. The header reports saving, saved or failed
state. Drag-and-drop swaps positions and persists both items; arrow controls are
the accessible fallback. Resizing is bounded to 2–12 columns and 1–12 rows.

## 11. Authorization

Existing router-level `require_api_key` and `require_workspace_access` protect
the dashboard routes. The latter resolves `dashboard_id` to its dataset workspace
and role before the route body. Create/AI/template routes assert dataset access
explicitly from the body/query id.

Widget dataset ids are checked against the board. Analysis references remain
dataset-scoped. Export and refresh use the same board authorization.

## 12. Error handling

- Invalid metric/dimension/filter: `422` with a specific code.
- Unsupported derived metric: `UNSUPPORTED_WIDGET_METRIC`.
- SQL validation failure: `WIDGET_SQL_VALIDATION_FAILED`.
- Query failure: `WIDGET_QUERY_FAILED`.
- AI unavailable: provider's existing 429/502/503/504 error contract.
- Empty AI result: `DASHBOARD_AI_NO_SUPPORTED_WIDGETS` plus warnings.
- No completed widgets to export: `DASHBOARD_NOT_EXPORTABLE`.

No stack trace or provider credential reaches the browser.

## 13. Performance and limits

- One board request returns all widgets and embedded briefs.
- Widget SQL is aggregate/grouped with a bounded limit.
- Execution uses the existing statement timeout, row cap and byte cap.
- Maximum widgets per board: `max_dashboard_items` (24 by default).
- AI generation is capped by the widget limit; extra drafts are not silently
  represented as done.

## 14. Testing

See [DASHBOARD_BUILDER_TESTING.md](../testing/DASHBOARD_BUILDER_TESTING.md) for exact
commands and counts.
