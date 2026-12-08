# Souly Dashboard Builder — User Guide

A dashboard is a board of verified widgets built from exactly one dataset. Every
number on the board comes from a saved analysis whose SQL was validated and
executed read-only against that dataset.

## Open the workspace

1. Sign in to Souly.
2. Open **Dashboards** in the sidebar.
3. Choose **New dashboard**, pick a ready dataset, and name the board.
4. The new board opens in the dashboard studio.

You can also open an existing board. The board retains its widgets, layout,
global filters and dataset relationship.

## Create a dashboard with AI

1. Open an empty board.
2. The **Souly assistant** panel appears below the canvas (or beside it on wide
   screens).
3. Describe the outcome, for example:

   > Create a sales dashboard showing total revenue, monthly revenue growth, top
   > products, regional performance and profit margins. Include date and region
   > filters.

4. Press Send. Souly builds the widgets it can calculate from the actual dataset
   profile.
5. If the dataset cannot answer part of the request (for example, no cost column
   means no profit margin), Souly lists that omission under the assistant reply.
   It does not invent the missing metric.

AI generation is intentionally limited to empty boards. To change an existing
board, use conversational editing.

## Build a widget manually

Choose **Add widget** in the top bar.

1. Select a visualization: KPI, line, bar, pie, donut, area or table.
2. Give it an optional title.
3. Choose a metric. Numeric columns are available. **Row count** counts rows.
   If the dataset contains numeric `revenue` and `cost`, **profit** and
   **margin** are also available.
4. Choose an aggregation: sum, average, count, count distinct, minimum or
   maximum.
5. For bar/pie/donut, choose a dimension.
6. For line/area, choose a date column and time bucket.
7. Set a row limit and sort order, then choose **Add to dashboard**.

Souly validates the combination against the dataset before creating the widget.
If the combination cannot produce a meaningful query, it explains why rather
than showing a placeholder.

## Edit, move and resize

Choose **Edit** in the top bar.

- **Edit widget** opens the same builder with the current saved values.
- Use the arrow controls for keyboard-accessible movement.
- Use the shrink/grow controls to resize within the grid.
- Drag a card onto another card to swap their positions.
- Use the trash control to remove a widget. This does not delete the underlying
  analysis from dataset history.

Choose **Done** to leave edit mode. Every change saves automatically; the header
shows “Saving…”, “All changes saved” or the error state.

## Global filters

The filter bar applies conditions to every spec-backed widget on the board.

1. Choose **Add filter**.
2. Select a dataset column.
3. Choose a condition: equals, not equal, greater/less than, is one of, between,
   is empty or is not empty.
4. Enter a value and choose **Apply filter**.

Souly validates the filter and refreshes the widgets. Filters can be removed
individually or cleared with **Clear all**. A filter on a column the dataset does
not have is rejected.

## Edit with the assistant

1. Open the assistant if it is closed.
2. Ask for a change, for example:
   - “Add a monthly revenue chart.”
   - “Show only the last six months.”
   - “Replace the pie chart with a bar chart.”
   - “Add a region filter.”
   - “Move revenue KPIs to the top.”
   - “Remove the customer chart.”
   - “Explain the revenue decline.”
3. Souly replies with a proposed set of operations and warnings.
4. Review the list, then choose **Apply changes** or **Discard**.

Nothing is changed until you apply. Apply revalidates the proposal on the server
and runs the affected queries. If a provider is unavailable, an already-reviewed
proposal can still be applied.

## Templates

Choose **Templates** in the top bar. The list adapts to the selected dataset:

- **Sales:** revenue, time trend, product/region breakdowns and margin when the
  data supports it.
- **Finance:** revenue, cost, profit and margin where available.
- **Marketing:** volume, value and channel/source breakdown.
- **Operations:** volume, status/category mix and record trend.
- **General analytics:** a safe starting point for any profile.

A template creates a new board. Unsupported widgets are skipped with an
explanation.

## Refresh and export

- **Refresh** re-executes the widgets with the current global filters.
- **Export → CSV** downloads a long-form table of every persisted result row.
- **Export → Excel** downloads one worksheet per widget.

Exports use the stored analysis results and do not re-run SQL. Spreadsheet
formulas in data values are neutralized.

## Settings and deletion

**Settings** edits the board name and description. The dataset is shown there;
because a board is scoped to one dataset, selecting a different dataset from the
top-bar selector offers to create a new board instead of silently mixing data.

**Delete dashboard** removes the board and its widgets after confirmation.
Dataset and analysis history are not deleted by this action.

## Troubleshooting

| Situation | What to do |
|---|---|
| “No supported widgets” from AI | Try a narrower request or build widgets manually from the available columns. |
| A metric is missing | The dataset profile does not contain the necessary column. Upload a dataset with that field; do not expect a fabricated number. |
| Widget query failed | Check that the profile is available and the dataset is ready, then Refresh. |
| AI not configured | Use the manual builder and templates; AI requires a configured provider. |
| The board is empty | Generate with AI, add a widget, use a template, or add an existing verified analysis from the Analyst workspace. |
