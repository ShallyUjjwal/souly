# Souly — Product Roadmap

**Purpose:** Communicate the proposed order of product work based on current implementation maturity, known gaps, and the core user journey.  
**Audience:** Product, engineering, QA, and portfolio reviewers.

This is a proposed, outcome-oriented roadmap, not a committed delivery schedule. No dates are assigned because team capacity and release timing have not been confirmed.

## Roadmap principles

1. Make the core analysis journey dependable before expanding the feature set.
2. Prioritise trust, data safety, and evidence over adding more AI capabilities.
3. Verify existing features end to end before describing them as production-ready.
4. Keep deployment readiness separate from feature completeness.
5. Revisit priorities using user feedback once product discovery with target users has taken place.

## Now — Stabilise the core experience

**Outcome:** A user can upload data, ask a question, and receive a safe, understandable answer supported by the actual query result.

| Priority | Focus area | Proposed work | Exit condition |
|---|---|---|---|
| P0 | Analysis reliability | Resolve known report-generation and analysis-quality issues; verify representative single-table and multi-table questions. | Core analysis scenarios pass documented tests; unsupported or incomplete answers are handled clearly. |
| P0 | SQL safety and data access | Preserve server-side SQL validation, read-only execution, workspace authorisation, and result limits. | Security and regression checks pass for allowed and rejected query patterns. |
| P0 | Evidence and answer quality | Check that summaries, figures, and charts match query results and do not add unsupported claims. | Results are traceable to returned data and known limitations are visible. |
| P1 | Evaluation workflow | Keep the 60-case programmatic suite, opt-in LLM-as-a-Judge, and human review usable and documented. | Evaluation outputs are understandable; provider failures are not counted as successful scores. |
| P1 | Observability | Verify Langfuse tracing in each intended runtime configuration, including deployment configuration. | Traces and relevant observations appear in the configured Langfuse environment, with masking preserved. |

**Why now:** These items support Souly's main promise: AI can help formulate analysis, but the database provides the actual numbers.

## Next — Complete the reporting and sharing experience

**Outcome:** Users can turn trusted analysis into useful, reviewable outputs.

| Priority | Focus area | Proposed work | Exit condition |
|---|---|---|---|
| P1 | Report builder | Complete and verify report creation, editing, and rendering from saved analysis records. | Representative reports render correctly and accurately reflect their persisted source analyses. |
| P1 | PDF/PPTX exports | Recheck export quality, formatting, and failure handling after report-builder work. | Both supported formats produce usable files for representative reports. |
| P1 | Dashboards | Verify saving, loading, and permission handling for dashboard content. | A user can revisit saved analyses without misleading or stale-state behaviour. |
| P2 | Dashboard assistance | Complete the partially implemented assisted dashboard workflow only after core dashboard behaviour is reliable. | Users can review and adjust proposed dashboard content before relying on it. |
| P2 | Sharing and guest access | Verify access boundaries, link validity, and guest feature restrictions end to end. | Shared and guest experiences expose only explicitly permitted information. |

**Why next:** Reporting and dashboards help users reuse and communicate analysis, but depend on the reliability of the underlying results.

## Later — Expand workflows based on user evidence

**Outcome:** Extend Souly where real user needs justify the added complexity.

| Priority | Opportunity | Proposed direction | Evidence needed before prioritising |
|---|---|---|---|
| P2 | Anomaly investigations | Improve the workflow for exploring statistically detected anomalies and their context. | User interviews showing which anomaly types and follow-up actions are valuable. |
| P2 | Scheduled report delivery | Complete scheduling and delivery reliability, including failure visibility and operational controls. | Confirmed recurring reporting needs and a verified delivery setup. |
| P2 | Multi-dataset analysis | Improve relationship discovery and multi-table question handling. | Representative user datasets and measured success on multi-table tasks. |
| P3 | Additional AI provider support | Validate alternative provider integrations, including Gemini, against the same evaluation approach. | Comparative quality, latency, cost, and reliability results. |
| P3 | Broader analytics workflows | Consider additional KPI monitoring, investigations, or workflow automation. | Validated user problems and clear value beyond the current core workflow. |

**Why later:** These opportunities may add value, but should follow core reliability and user discovery rather than being treated as launch blockers by default.

## Cross-cutting release readiness

Feature completion alone does not establish production readiness. Before a public release, the team should separately verify:

- Deployment configuration and environment-specific integrations.
- Database migration, backup, and restore procedures.
- Authentication, authorisation, and security checks in the target environment.
- Monitoring and operational failure visibility.
- Production-like user acceptance testing.
- Any required external delivery configuration, such as scheduled report delivery.

**Current status:** A public production deployment has not been established by the available project audit. Local Docker/Compose work and prior local checks should not be presented as proof of production readiness.

## Prioritisation summary

1. **First:** dependable analysis, safe SQL execution, evidence quality, evaluation, and observability.
2. **Second:** complete and verify reports, exports, dashboards, and controlled sharing.
3. **Later:** expand anomaly, scheduling, multi-dataset, and provider capabilities based on user evidence.

## Assumptions and review points

- The roadmap is based on repository documentation, recorded verification notes, and owner-provided status; it is not a fresh test report.
- Persona and journey assumptions have not yet been validated through formal customer research.
- Priorities should be revisited after core workflow verification and initial user interviews.
- No delivery dates, staffing assumptions, or numeric business targets are implied.

## Related documents

- [Product Overview](PRODUCT.md)
- [Master PRD](PRD/Souly_PRD.md)
- [Feature Implementation & Verification Register](FEATURE_IMPLEMENTATION_AND_VERIFICATION_REGISTER.md)
- [User Personas](USER_PERSONAS.md)
- [Customer Journey Maps](CUSTOMER_JOURNEY_MAPS.md)
- [User Stories](USER_STORIES.md)
- [Acceptance Criteria](ACCEPTANCE_CRITERIA.md)
- [Product Metrics & KPI Framework](PRODUCT_METRICS_AND_KPI_FRAMEWORK.md) (to be added)
