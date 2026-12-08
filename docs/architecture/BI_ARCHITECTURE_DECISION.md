# Decision record: BI layer for Souly — build vs. Databricks AI/BI

_Status: decided 2026-11-30 · Owner: product/engineering · Revisit when a customer
brings an existing Databricks lakehouse._

## Context

Souly's value is the pipeline **upload → understand (semantic detection) → profile →
recommend → explore → evidence-backed insight**, with one trust rule: *AI proposes,
the backend verifies, the user decides.* Concretely, every number on screen comes from
SQL that passed `SQLValidationService` and ran in a read-only, time-limited
transaction against a workspace-isolated table (`SQLExecutionService`).

Current stack: Next.js 15 / React 19 / Recharts frontend; FastAPI + PostgreSQL +
SQLGlot backend; a vendor-neutral `AIProvider` (Groq-compatible verified live, Gemini
implemented). Datasets are user-uploaded CSV/XLS/XLSX files materialized as Postgres
tables — typically thousands to low millions of rows.

## What Databricks AI/BI offers (checked 2026-11-30)

- **AI/BI Dashboards** (formerly Lakeview) and **Genie** (natural-language Q&A over
  Unity Catalog tables), running on Databricks SQL warehouses.
- **External embedding of dashboards is GA**: viewers do not need Databricks accounts;
  the host app authenticates with a service principal ([embedding admin docs](https://docs.databricks.com/aws/en/ai-bi/admin/embed),
  [2026 release notes](https://docs.databricks.com/aws/en/ai-bi/release-notes/2026)).
  Genie embedding for external users is documented by Databricks but third-party
  guides disagree on its maturity — verify before relying on it.
- **Pricing**: no per-viewer fee for (embedded) dashboards; you pay warehouse compute
  ([Oct 2025 roundup](https://www.databricks.com/blog/whats-new-aibi-october-2025-roundup)).
  Third-party guides quote serverless/pro SQL at roughly $0.70/$0.55 per DBU vs $0.22
  classic, and report Genie usage free until 2027-01-31, then metered
  ([upsolve.ai](https://upsolve.ai/blog/databricks-genie), [wisdom.ai](https://www.wisdom.ai/resources/guides/tools/databricks-genie-review)).
  **These are third-party list prices — confirm on Databricks' pricing page.**
- **Free Edition** exists but is non-commercial, best-effort, with fair-use/daily
  quotas ([limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations)).

## Options

| | A. Improve Souly's own dashboard | B. Souly + BI chart library | C. Souly + Databricks AI/BI | D. Hybrid (Souly UX, Databricks processing) |
|---|---|---|---|---|
| Fits current architecture | Fully — reuses widget specs, validator, executor, semantics | Fully — Recharts already in use; a heavier lib (ECharts/Vega) only swaps rendering | Poorly — data must move from Postgres into Unity Catalog; a second query engine and auth model | Partially — needs a Databricks connector behind the same validator contract |
| Trust model (validated, read-only SQL; evidence) | Preserved end to end | Preserved | **Broken at the seam**: Genie/AI/BI generate and run their own SQL outside Souly's validator and evidence layer | Preserved only if Souly's validator stays in front |
| Workspace isolation | Existing workspace authorization | Same | Must be re-modelled in Unity Catalog + service principals per tenant | Mapping required per tenant |
| Cost | Existing Postgres | Existing Postgres | Warehouse DBUs from the first viewer; ops for a second platform | DBUs only for heavy workloads |
| Lock-in | None | Low (rendering only) | High (data, dashboards, NL layer) | Moderate, isolated behind an adapter |
| Portfolio signal | Shows product judgment + AI evaluation + trust design | Same, nicer charts | Shows integration, but hides Souly's own AI/trust work behind a vendor UI | Strong *later* story ("scales to a lakehouse") |
| Effort now | Small–medium (done in this pass) | Medium | Large (ETL, auth, embedding, cost controls) | Large |

## Decision

**Option A now, keeping B open; do not integrate Databricks AI/BI in v1.**

Reasons:
1. **Trust is the product.** Souly's differentiator is that every insight quotes
   validated SQL, filters, columns and the calculation. Genie and AI/BI generate SQL
   Souly cannot validate or attach evidence to, which removes the property that
   makes Souly worth using.
2. **Scale doesn't call for it.** Uploaded files are small-to-medium; Postgres
   aggregation with row/time caps already keeps the dashboard responsive (≤ ~8
   aggregate queries per view, a 120 s overview cache, no raw rows sent to the browser).
3. **Cost and complexity.** Databricks adds warehouse spend from the first viewer,
   a second auth/tenancy model, and an ETL hop — none of which a solo-operated
   portfolio product or an early SaaS can justify.
4. **Lock-in.** Dashboards and NL questions would live in a vendor format.

## When to revisit (Option D)

Adopt a **Databricks connector** — not Databricks AI/BI as the UX — when either holds:
- a customer's data already lives in a Databricks lakehouse (bring compute to data); or
- datasets outgrow single-node Postgres aggregation (tens of millions of rows per view).

Shape it as a new execution backend behind the existing contract: the widget/query
builder emits SQL, `SQLValidationService` validates it, and an adapter executes it on
a SQL warehouse with a read-only service principal. The Souly dashboard, semantics,
evidence and evaluation stay unchanged.

## What was built instead (this pass)

- Semantic column detection (rules + calibrated AI + user override) driving roles.
- A schema-adaptive dataset dashboard: KPI strip, slicers, cross-filtering, time
  drill-down, quality panel, CSV export, deterministic evidence-backed insights, and
  "save as board" into the existing dashboard builder.
