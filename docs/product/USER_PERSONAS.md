# Souly — User Personas

| | |
|---|---|
| **Document type** | User Personas |
| **Product** | Souly — AI-assisted data analysis workspace |
| **Audience** | Product, design, engineering, and portfolio reviewers |
| **Status** | Working personas; assumptions to validate through user research |
| **Last reviewed** | 2026-12-10 |
| **Related documents** | [Product Overview](PRODUCT.md) · [Master PRD](PRD/Souly_PRD.md) |

## 1. Purpose

These personas describe the main user types Souly is designed to support. They help connect product decisions to user needs, workflows, and pain points.

**Research note:** These are working personas based on the product's intended use cases. They are not based on completed customer interviews, surveys, or validated market research. Names are illustrative.

## 2. Primary persona — Business analyst

### Maya — The insight-driven analyst

**Profile:** Maya works with operational or business data and regularly prepares analysis for managers and other stakeholders.

**Goals**
- Answer business questions without waiting for every SQL request to be handled by a specialist.
- Explore datasets and identify useful trends.
- Prepare clear findings, charts, and reports for stakeholders.
- Check where figures came from before sharing them.

**Pain points**
- Repetitive data preparation and ad-hoc analysis take time.
- Business questions can require SQL knowledge or help from a data team.
- Moving between spreadsheets, query tools, charts, and reporting tools interrupts the workflow.
- AI-generated answers are difficult to trust when the query and supporting data are hidden.

**Needs from Souly**
- Upload and understand structured datasets.
- Ask questions in natural language and receive analysis based on executed data.
- Inspect SQL, results, charts, and supporting evidence.
- Continue with follow-up questions and reuse findings in dashboards or reports.

**Product opportunity:** Reduce the effort required to move from a business question to an inspectable, shareable analysis.

## 3. Secondary persona — Founder or business operator

### Arjun — The hands-on business owner

**Profile:** Arjun runs or supports a small business team and reviews data such as sales, customers, or operations, but does not want to write SQL for routine questions.

**Goals**
- Understand how the business is performing.
- Find changes or unusual patterns in key metrics.
- Get answers quickly enough to support day-to-day decisions.
- Share useful findings with the team.

**Pain points**
- Business information is spread across exported files and spreadsheets.
- There may be no dedicated analyst available for every question.
- Building reports manually takes time.
- A confident-sounding AI answer is not useful if its numbers cannot be checked.

**Needs from Souly**
- A straightforward upload and question-answering workflow.
- Clear explanations of results and charts.
- Access to the figures and evidence behind an answer.
- Simple ways to revisit and present useful analysis.

**Product opportunity:** Make routine business-data exploration more accessible without hiding how answers were produced.

## 4. Supporting persona — Analytical reviewer

### Priya — The quality-conscious reviewer

**Profile:** Priya reviews analyses produced by colleagues or AI-assisted tools. She may work in an analytics, finance, operations, or data team.

**Goals**
- Check that an answer addresses the original question.
- Confirm that reported numbers match the underlying results.
- Identify incomplete, unsupported, or misleading conclusions.
- Give feedback that can improve analysis quality.

**Pain points**
- It can be difficult to trace a conclusion back to its source.
- A correct-looking chart may hide an incorrect query or interpretation.
- Review feedback is inconsistent when there are no shared evaluation criteria.

**Needs from Souly**
- Visibility into SQL, query results, and supporting evidence.
- A clear way to assess answer quality.
- Consistent review verdicts: correct, partially correct, incorrect, or cannot determine.
- Enough context to explain a review decision.

**Product opportunity:** Make AI-assisted analysis reviewable and create a feedback loop for quality improvement.

## 5. Supporting persona — Workspace administrator

### Raj — The workspace administrator

**Profile:** Raj manages access for a team using a shared analytics workspace.

**Goals**
- Ensure users can access only the workspaces and data they are authorized to use.
- Manage membership and roles.
- Support a predictable and secure team workflow.

**Pain points**
- Shared business data can be sensitive.
- Unclear roles create access and ownership confusion.
- Frontend-only restrictions are not sufficient to protect workspace data.

**Needs from Souly**
- Clear workspace membership and role controls.
- Server-side authorization and workspace-level access boundaries.
- Understandable access behavior for members and guests.

**Product opportunity:** Make team access manageable while protecting workspace data.

## 6. Persona summary

| Persona | Priority | Main job to be done | Most important product need |
|---|---|---|---|
| Maya — Business analyst | Primary | Turn business questions into stakeholder-ready analysis | Inspectable natural-language analysis |
| Arjun — Founder / operator | Secondary | Understand business performance without writing SQL | Simple answers grounded in real data |
| Priya — Analytical reviewer | Supporting | Assess whether an analysis is reliable | SQL, results, evidence, and review tools |
| Raj — Workspace administrator | Supporting | Manage secure team access | Workspace roles and server-side permissions |

## 7. Product implications

These personas suggest several product priorities:

1. **Make the first analysis approachable:** Upload, understand, and ask should form a clear workflow.
2. **Keep answers inspectable:** SQL, results, and evidence should be available without overwhelming the main answer.
3. **Support reuse:** Useful analysis should be easy to continue, revisit, and turn into dashboards or reports.
4. **Design for review:** Human evaluation should use consistent verdicts and enough context to support a decision.
5. **Build trust in team use:** Workspace permissions must be enforced by the backend, not just hidden in the interface.

## 8. Research needed to validate these personas

Before treating these personas as confirmed customer segments, validate them through interviews or workflow observation.

Suggested research questions:
- Which user group experiences the most frequent and costly analysis delays?
- What tools do they currently use to answer business questions?
- How often do they need SQL help?
- Which parts of an AI-generated answer do they need to inspect before trusting it?
- How do they currently prepare and share reports?
- Who reviews analysis quality and manages access in their team?

Update these personas when research reveals different needs, behaviors, or priorities. Do not treat illustrative names or assumptions as real customer evidence.

## 9. Related documents

- [Product Overview](PRODUCT.md)
- [Master PRD](PRD/Souly_PRD.md)
- [Customer Journey Maps](CUSTOMER_JOURNEY_MAPS.md)
- [User Stories](USER_STORIES.md)
