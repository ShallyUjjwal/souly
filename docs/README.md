# Souly AI Documentation

This directory is the product, architecture, security, testing and case-study
package for the repository as it exists today. It describes implemented
behavior, not a planned product presented as shipped.

## Documents

| Document | Contents |
|---|---|
| [PROJECT_DISCOVERY.md](project-status/PROJECT_DISCOVERY.md) | Phase 1 repository, architecture, feature-status and evidence inventory |
| [DEVELOPMENT_HISTORY.md](project-status/DEVELOPMENT_HISTORY.md) | Phase 2 evidence-based development chronology, capability history, milestones and documentation contradictions |
| [BRD.md](product/BRD.md) | Phase 3 business requirements: problem, stakeholders, business rules, metrics, risks, acceptance criteria |
| [PRD.md](product/PRD/Souly_PRD_v1_2026-11.md) | Phase 3 product requirements: users, journeys, feature specifications, status categories A–E, acceptance criteria, roadmap |
| [TDD.md](testing/TDD.md) | Phase 4 technical design: architecture, modules, request lifecycle, schema, APIs, AI/SQL pipeline, security, testing, deployment |
| [LOCAL_DEVELOPMENT.md](deployment/LOCAL_DEVELOPMENT.md) | Phase 5 reproducible local setup, isolated database, configuration, run/test commands and troubleshooting |
| [EXECUTION_LOG.md](project-status/EXECUTION_LOG.md) | Phase 6 chronological commands, results, issues and evidence boundary |
| [RELEASE_READINESS_REPORT.md](product/reports/RELEASE_READINESS_REPORT.md) | Phase 6 release gate, feature matrix, blockers, risk and recommendation |
| [PRODUCT.md](product/PRODUCT.md) | Problem, users, vision, principles, personas, journeys, MVP, PRD, prioritization, metrics, risks, trade-offs, roadmap |
| [ARCHITECTURE.md](architecture/ARCHITECTURE.md) | System, frontend, backend, database, AI, SQL-security, authentication and workspace isolation |
| [AI.md](architecture/AI.md) | Provider abstraction, planner, verification, evaluation, streaming/repair decisions |
| [SECURITY.md](security/SECURITY.md) | Trust boundaries, controls, reviewed attack classes, findings and limitations |
| [TESTING.md](testing/TESTING.md) | Test strategy, pyramid, exact commands/results, browser QA matrix |
| [DEPLOYMENT.md](deployment/DEPLOYMENT.md) | Environment, Docker, migrations, health, production checklist and external blockers |
| [RELEASE_CHECKLIST.md](deployment/RELEASE_CHECKLIST.md) | Exact single-VM Docker Compose + Caddy launch checklist, auth/AI setup, backups and rollback |
| [CASE_STUDY.md](product/CASE_STUDY.md) | Honest portfolio case study: decisions, challenges, results and limitations |
| [DASHBOARD_BUILDER_PRD.md](product/DASHBOARD_BUILDER_PRD.md) | AI/manual dashboard builder product requirements and acceptance criteria |
| [DASHBOARD_BUILDER_TECHNICAL_DESIGN.md](architecture/DASHBOARD_BUILDER_TECHNICAL_DESIGN.md) | Typed specifications, safe SQL compilation, AI editing, templates, filters and persistence |
| [DASHBOARD_BUILDER_API.md](architecture/DASHBOARD_BUILDER_API.md) | Dashboard/widget/AI/template/export API contracts and error codes |
| [DASHBOARD_BUILDER_TESTING.md](testing/DASHBOARD_BUILDER_TESTING.md) | Test commands, exact results and browser smoke evidence |
| [DASHBOARD_BUILDER_USER_GUIDE.md](product/DASHBOARD_BUILDER_USER_GUIDE.md) | End-user workflows for AI generation, manual building, editing, filters and export |
| [diagrams/](architecture/diagrams/) | Nine Mermaid diagrams: architecture, data flow, ER, auth, workspace authorization, ingestion, SQL generation, SQL execution, report generation |

## Implemented v1.0 snapshot

- CSV/XLSX/XLS ingestion, profiling, data preview and quality observations.
- Natural-language analysis through planner -> proposed SQL -> AST validation
  -> read-only PostgreSQL execution -> verified result, charts and evidence.
- Conversations, dashboards, data models/joins, reports, PDF/PPTX export,
  sharing, schedules, bounded AI investigations and AI report assistance.
- Built-in authentication (FastAPI + PostgreSQL: Argon2id, rotating refresh
  tokens, HttpOnly cookie sessions) and role authorization.
- Dataset display-name rename.
- Persisted-result CSV/XLSX analysis export with formula-injection defense.
- Deterministic standalone anomaly detection over a numeric metric and date
  column, exposed in the dataset workspace.
- Documented heuristic data-quality score (0-100), explicitly not a
  correctness guarantee.
- A 50-case deterministic evaluation suite for execution, planning and unsafe
  SQL rejection. It is not a live model-quality benchmark.

## Verification summary

Current audit (2026-11-22):

- Backend: **694 passed, 12 skipped** (hermetic suite; live-AI tests are opt-in)
  against an isolated PostgreSQL 18 container.
- Frontend: **176 passed**; TypeScript and production build pass. Dashboard
  builder backend integration tests: **11 passed**, plus **22** existing
  dashboard regression tests. The full backend suite was not completed inside
  the available command window.
- 17 migrations applied; `alembic check` reports no drift. The dashboard builder
  added additive migration `0017_dashboard_builder`.
- `pip check`, `pip-audit`, `npm audit --omit=dev --audit-level=high`: clean.
- Compose configuration validates; existing images confirmed but not rebuilt.
- Local native FastAPI + Next.js run; CSV/XLSX analysis, conversations, exports,
  reports/PDF/PPTX and anomalies exercised. Browser smoke checks passed on the
  pages exercised. See [EXECUTION_LOG.md](project-status/EXECUTION_LOG.md).

Earlier browser QA at 1440x900, 1280x800, 768x1024 and 390x844 is preserved in
[`qa/`](testing/qa/) with screenshots; it is not a substitute for the current audit’s
smoke checks.

## Current release status

**Ready for further testing / controlled pilot preparation — not public
production.** Full evidence and blockers:
[RELEASE_READINESS_REPORT.md](product/reports/RELEASE_READINESS_REPORT.md).

## External blockers

1. Live browser sign-in and two-account isolation on a deployed origin are not
   verified (automated tests cover them); no email provider is configured.
2. No live AI credential was available for this audit; a scripted
   OpenAI-compatible provider was used. Live Groq/Gemini quality and rate
   behavior are not re-verified here.
3. No deployment/hosting credentials: Docker and configuration are prepared,
   but nothing is deployed. No host/domain/TLS/managed PostgreSQL exists.
4. SMTP/scheduled delivery, multi-worker scheduling/rate limiting, backup
   restore, load testing and external security review are not verified.
5. No production PostgreSQL instance: an isolated local PostgreSQL 18
   container was used for tests and browser checks.

These are environment/access blockers, not claims of working production
integrations.

## Folder layout

| Folder | Contents |
|---|---|
| `product/` | PRDs (`PRD/`), presentation (`presentations/`), reports (`reports/`), BRD, requirements, user guides |
| `architecture/` | Architecture, AI, ingestion, dashboard design, Mermaid `diagrams/` |
| `deployment/` | Deployment, production guide, release and staging checklists, local development |
| `testing/` | Test strategy, evaluation, audits, E2E reports, QA and verification screenshots |
| `security/` | Security model |
| `project-status/` | Completion status, execution log, development history |

`RENDER_DEPLOYMENT.md` stays at the top of `docs/` because `render.yaml` refers to it.
