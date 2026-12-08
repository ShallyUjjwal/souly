# Souly Dashboard Builder — Testing and Verification

**Date:** 2026-11-22  
**Environment:** local Windows development host, backend `.venv`, PostgreSQL test database `souly_test`, Next.js 15.5.29 / React 19 / Vitest.

## Automated backend tests

Command:

```bash
cd backend
./.venv/Scripts/python.exe -m pytest tests/test_dashboard_builder.py -q
```

Result: **11 passed** on 2026-11-22.

### What these tests exercise

| Test | Behavior |
|---|---|
| `test_create_widget_executes_and_persists_verified_analysis` | Spec -> safe SQL -> validation -> execution -> persisted Analysis -> embedded brief; KPI value is the real `SUM(revenue)` (600). |
| `test_bar_widget_groups_by_dimension` | Dimension grouping, bar recommendation, exact region values. |
| `test_invalid_metric_and_unsupported_derived_metric` | Unknown metric rejected; margin rejected on a dataset without cost. |
| `test_profit_and_margin_work_when_revenue_and_cost_exist` | Derived metrics work only with numeric revenue + cost. |
| `test_widget_rejects_dataset_from_another_dataset` | Widget spec cannot point at another dataset. |
| `test_global_filter_is_validated_applied_and_refreshed` | Dashboard filter persists, refresh re-queries, KPI changes from 600 to 400. |
| `test_filter_value_cannot_escape_literal` | A value containing `'; DROP TABLE ...` remains a literal; aggregate returns NULL, not an injected statement. |
| `test_templates_adapt_and_apply` | Template catalog is profile-aware; application creates only completed widgets. |
| `test_ai_generation_uses_only_supported_widgets_and_explains_omissions` | Scripted provider proposes two valid widgets and one invented metric; only valid widgets are persisted; both the validation warning and the provider's unsupported request are returned. |
| `test_ai_edit_is_proposed_then_applied` | Edit endpoint returns a proposal without mutating; apply creates the verified widget. |
| `test_export_uses_persisted_results` | CSV contains stored results; XLSX is a valid ZIP/XLSX payload. |

The tests use the real ingestion, profile, SQL validation and read-only execution
services. The AI provider is scripted so the suite is hermetic and does not spend
provider quota.

## Existing dashboard regression tests

```bash
cd backend
./.venv/Scripts/python.exe -m pytest tests/test_dashboards.py -q
```

Result: **22 passed** after the migration and schema changes. These cover board
CRUD, existing analysis items, dataset mismatch, layout bounds, configuration
whitelist, item cap, cascade, full journey and API-key protection.

Combined dashboard suites:

```bash
cd backend
./.venv/Scripts/python.exe -m pytest tests/test_dashboard_builder.py tests/test_dashboards.py -q
```

Result: **33 passed** on 2026-11-22.

## Frontend tests

```bash
cd frontend
npm test
```

Result: **176 passed across 20 test files** after adding two dashboard-component
tests for widget-type rendering and the three empty-state creation modes.

Additional checks:

```bash
cd frontend
npx tsc --noEmit
npm run build
```

Both passed. The production build compiled the new `/dashboard/[dashboardId]`
route at 17.9 kB page size.

## Browser smoke verification

Performed against the local running application (Next.js on port 3000, FastAPI on
port 8000) with a real ready dataset:

- Opened `/dashboard/{id}` for a board with two KPIs, a bar chart, a line chart
  and a donut/pie chart.
- Confirmed KPI values (`1,865` revenue, `181` orders) came from the embedded
  analysis briefs.
- Confirmed the bar, line and pie visualizations rendered through the existing
  Recharts renderer. The line chart initially fell back to a table because the
  existing `firstDate` helper ignored `datetime` result columns; that was fixed
  and the line chart then rendered.
- Opened **Add widget**: the dialog loaded the real profile, offered numeric
  metrics (`orders`, `revenue`, row count) and the `region` dimension.
- Opened **Add filter**: the dialog loaded the profile columns and operators.
- Entered edit mode: move, resize, edit and remove controls were present.
- Verified the top bar, filters bar, AI panel and responsive grid rendered
  without a client exception.

Not performed in this browser pass:

- A live-provider AI generation/edit, because no live AI credential was used.
  AI contracts are covered by scripted backend tests.
- Pixel-level visual review at every breakpoint, and exhaustive click-through of
  every control. No screenshot-based regression suite was added.

## Full backend suite

A full backend run was started after the feature work but did not finish inside
the available command window. It is not reported as a pass. The focused dashboard
suites and the frontend suite are the authoritative checks recorded for this
change; rerun the full suite with a longer window before release.

## What is not claimed

- The scripted AI tests do not measure live model quality or rate-limit behavior.
- The tests do not prove a dashboard is business-correct; they prove that every
  displayed value came from validated, executed SQL and that invalid
  specifications were rejected.
- Browser behavior at every viewport and every interaction is not exhaustively
  tested.
