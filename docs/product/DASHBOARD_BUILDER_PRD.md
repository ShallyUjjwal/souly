# Souly Dashboard Builder — Product Requirements Document

**Status:** Implemented  
**Date:** 2026-11-22  
**Related:** [PRD.md](PRD/Souly_PRD_v1_2026-11.md), [DASHBOARD_BUILDER_TECHNICAL_DESIGN.md](../architecture/DASHBOARD_BUILDER_TECHNICAL_DESIGN.md), [DASHBOARD_BUILDER_API.md](../architecture/DASHBOARD_BUILDER_API.md), [DASHBOARD_BUILDER_TESTING.md](../testing/DASHBOARD_BUILDER_TESTING.md), [DASHBOARD_BUILDER_USER_GUIDE.md](DASHBOARD_BUILDER_USER_GUIDE.md)

## 1. Problem

Souly could answer one question at a time and add those analyses to a board, but
it could not create a multi-widget dashboard from a description, let users build
widgets from dataset fields, or edit a board conversationally. Users had to leave
the dashboard workflow to ask each question separately in the Analyst workspace.

## 2. Goals

1. Let a user describe a dashboard and receive a real, interactive board built
   from verified dataset queries.
2. Let a user build and edit widgets manually without writing SQL.
3. Let a user change a board with natural language, review the proposed changes,
   and apply them explicitly.
4. Keep the trust boundary: the AI proposes a typed specification; the backend
   validates it, generates safe SQL, validates the SQL with SQLGlot, and executes
   it read-only.
5. Preserve the existing dataset, workspace, analysis, chart, export and
   authorization architecture.

## 3. Non-goals

- Generating arbitrary React, HTML, CSS or JavaScript from a model.
- Cross-dataset dashboards. A dashboard remains scoped to one dataset.
- Replacing the existing analysis or chart renderer.
- Editing source dataset rows from a dashboard.
- Claiming a metric exists when the profile does not support it.
- A sharing/permissions UI for dashboards when no dashboard-share contract exists.

## 4. Users and jobs

| User | Job |
|---|---|
| Business analyst | “Build me a sales dashboard from this file.” |
| Operator | “Add a KPI and a regional breakdown without writing SQL.” |
| Manager | “Show only the last six months and move revenue to the top.” |
| Reviewer | “Show me the query, result and evidence behind this number.” |

## 5. Creation modes

### 5.1 AI generation

The user selects a dataset and writes a prompt. Souly:

1. reads the selected dataset profile and column roles;
2. asks the configured AI provider for a typed dashboard specification;
3. rejects widgets that reference missing columns or unsupported metrics;
4. reports omitted requests instead of inventing them;
5. compiles each accepted widget through the deterministic query builder;
6. validates and executes the SQL through existing services;
7. persists the resulting analyses and board layout;
8. returns the complete board in one response.

Generation is only available on an empty board. Existing boards use
conversational editing.

### 5.2 Manual builder

The user can add KPI, line, bar, pie/donut, area and table widgets. They choose a
metric, aggregation, dimension or date column, time bucket, row limit and sort.
They can rename a widget, change its visualization, resize it, move it with
arrows or drag-and-drop, and remove it. Every save rebuilds the widget analysis
when its specification changes.

### 5.3 Templates

Five starter templates are available: Sales, Finance, Marketing, Operations and
General analytics. A template emits only widgets supported by the current
profile. For example, profit and margin are skipped when the dataset lacks
numeric `revenue` and `cost` columns, with an explanation shown to the user.

## 6. Conversational editing

The assistant receives the current board specification (not SQL) and returns a
proposal containing operations:

- `add_widget`
- `update_widget`
- `remove_widget`
- `move_widget`
- `set_filters`
- `set_metadata`

The user sees the assistant message, warnings and a compact list of operations,
then chooses Apply or Discard. Apply re-validates the complete proposal on the
server and applies it atomically. A proposal is never trusted because it was
previously shown in the browser.

## 7. Dashboard workspace

- Sticky top navigation: title, dataset selector, save status, refresh, export,
  settings, templates, add widget, edit mode and AI toggle.
- Global filter bar: add/remove filters, clear all, auto-refresh widgets.
- Canvas: responsive 1/8/12-column grid, KPI cards, charts, tables, drag to swap,
  arrow controls and resize controls.
- AI side panel: prompt, quick prompts, chat history, review/apply proposal,
  warnings and unsupported requests.
- Empty state: generate with AI, add a widget or use a template.
- Settings: name, description, dataset label and delete action.

## 8. Functional requirements

| ID | Requirement | Status |
|---|---|---|
| DB-01 | Create/read/update/delete a board scoped to a dataset | Implemented |
| DB-02 | Persist widget specifications and grid layout | Implemented |
| DB-03 | Persist global filters | Implemented |
| DB-04 | KPI, line, bar, pie, donut, area and table widgets | Implemented |
| DB-05 | Metric/aggregation/dimension/time-bucket configuration | Implemented |
| DB-06 | Rename, retype, resize, move and remove widgets | Implemented |
| DB-07 | Native drag-and-drop swap with accessible arrow fallback | Implemented |
| DB-08 | AI generation from a prompt | Implemented |
| DB-09 | Conversational proposal with review and apply | Implemented |
| DB-10 | Dataset-adaptive templates | Implemented |
| DB-11 | Global filters applied to widget queries on refresh | Implemented |
| DB-12 | CSV/XLSX dashboard export from persisted results | Implemented |
| DB-13 | Workspace/dataset authorization on every route | Reused existing authorization |
| DB-14 | Unsupported metrics explained, never fabricated | Implemented |
| DB-15 | One-request board rendering with embedded analysis briefs | Implemented |

## 9. Acceptance criteria

- A generated dashboard contains only widgets whose metrics and columns exist in
  the dataset profile.
- Every widget references a completed `Analysis` row produced by validated,
  read-only SQL.
- An invalid metric returns a 422 error with a user-readable explanation.
- A filter value containing SQL syntax remains a literal and cannot alter the
  statement.
- Switching to edit mode exposes move/resize/remove/edit controls; drag-and-drop
  swaps positions and persists them.
- Reopening the board shows the same widgets, layouts and filters.
- Export does not re-run SQL and contains the persisted result rows.
- Cross-dataset analysis references and cross-workspace dashboard ids are
  rejected by existing isolation rules.

## 10. Success measures

- Time from prompt to a usable multi-widget board.
- Percentage of AI-proposed widgets accepted by profile validation.
- Number of unsupported requests surfaced explicitly.
- Dashboard refresh/export success rate.
- No successful request that bypasses SQL validation or dataset authorization.

## 11. Known limitations

- A board cannot switch datasets in place; the dataset selector creates a new
  board after confirmation.
- AI quality depends on the configured provider and dataset profile. There is no
  live-model quality benchmark in the hermetic test suite.
- The chart renderer supports one grouping dimension per widget; it does not
  support multi-series or dual-axis widgets.
- Dashboard sharing is not implemented because the existing product has no
  dashboard-share contract.
- CSV export is a long-form table (`widget, widget_type, row, column, value`);
  XLSX export uses one sheet per widget.
