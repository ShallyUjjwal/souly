# Souly — PM Portfolio Document Index

This index brings together the nine core Product Management portfolio documents for Souly and the available presentation artifact.

**Repository:** [ShallyUjjwal/souly](https://github.com/ShallyUjjwal/souly)  
**Working branch:** `docs/souly-pm-portfolio`

## Core PM portfolio documents

| No. | Document | Purpose | Link |
|---:|---|---|---|
| 1 | Product Overview | Explains the product, problem, target users, value proposition, and scope. | [Open](PRODUCT.md) |
| 2 | Master PRD | Defines product goals, requirements, user journey, scope, risks, and success measures. | [Open](PRD/Souly_PRD.md) |
| 3 | Feature Implementation & Verification Register | Summarises what is implemented, how it has been verified, and what remains incomplete. | [Open](FEATURE_IMPLEMENTATION_AND_VERIFICATION_REGISTER.md) |
| 4 | User Personas | Describes the intended user groups, their goals, needs, and pain points. | [Open](USER_PERSONAS.md) |
| 5 | Customer Journey Maps | Maps key user journeys, friction points, and product opportunities. | [Open](CUSTOMER_JOURNEY_MAPS.md) |
| 6 | User Stories | Converts user needs into prioritised product stories. | [Open](USER_STORIES.md) |
| 7 | Acceptance Criteria | Defines testable conditions for important product workflows. | [Open](ACCEPTANCE_CRITERIA.md) |
| 8 | Product Roadmap | Communicates proposed product priorities and sequencing. | [Open](PRODUCT_ROADMAP.md) |
| 9 | Product Metrics & KPI Framework | Defines the proposed North Star, product metrics, AI quality measures, and guardrails. | [Open](PRODUCT_METRICS_AND_KPI_FRAMEWORK.md) |

## Presentation files

| Artifact | Availability | Link / note |
|---|---|---|
| PPT presentation | Available in the repository | [Souly Presentation.pptx](presentations/Souly_Presentation.pptx) |
| PDF presentation | No standalone PDF presentation was found in the repository during this index check. | Not currently available; add a PDF link here if a PDF version is created and committed. |

## Recommended reading order

For someone reviewing Souly as a Product Management case study:

1. Start with the **Product Overview** to understand the product and the problem.
2. Read the **Master PRD** to understand the product requirements and boundaries.
3. Review the **Feature Implementation & Verification Register** to distinguish implemented, partially verified, and future capabilities.
4. Read **Personas** and **Customer Journey Maps** to understand the intended users and workflows.
5. Review **User Stories** and **Acceptance Criteria** to see how needs translate into requirements that can be tested.
6. Read the **Product Roadmap** and **Metrics & KPI Framework** to understand prioritisation and measurement.

## Important context

- This is the PM portfolio documentation set, not a replacement for the repository's engineering, architecture, testing, security, or deployment documentation.
- Persona and journey descriptions are working hypotheses; they should not be represented as findings from formal customer research.
- KPI definitions and the North Star Metric are proposed. No verified production usage baselines or achieved business outcomes are claimed.
- Feature status reflects documented implementation and verification notes. It is not a fresh test run.
- Langfuse monitoring is working in the owner's verified environment; activation remains dependent on runtime configuration.
- The current product architecture does not use RAG or a vector database.
- A public production deployment has not been established by the available project audit.
- These documentation changes are on `docs/souly-pm-portfolio`; they have not been merged into `main`.

## Related existing product material

- [Existing Business Requirements Document](BRD.md)
- [Existing Product Case Study](CASE_STUDY.md)
- [Dashboard Builder PRD](DASHBOARD_BUILDER_PRD.md)
- [Dashboard Builder User Guide](DASHBOARD_BUILDER_USER_GUIDE.md)
- [Release Readiness Report](reports/RELEASE_READINESS_REPORT.md)
