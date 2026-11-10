path = "app/reports/service.py"
src = open(path, encoding="utf-8").read()

def rep(old, new):
    global src
    assert old in src, "NOT FOUND: " + old[:80]
    src = src.replace(old, new, 1)

# 0) add imports
imp = "\nimport hashlib\nimport json\nimport logging\nimport uuid\n"
old_fmt = "import logging\nimport uuid\n"
assert old_fmt in src
src = src.replace(old_fmt, imp, 1)

ir = "\nfrom app.schemas.analysis_result import AnalysisResult\n"
old_svc = "\nfrom app.services.analysis_response_service import build_analysis_brief\n"
assert old_svc in src
src = src.replace(old_svc, ir + old_svc, 1)

# 1) add presentation-summary helper methods (insert after the presentation summary section)
anchor = '    # ------------------------------------------------------------- presentation summary\n\n    # Presentation-only summary fields attached to an analysis-backed block in\n    # the API contract. Everything here is shown to the reader; the underlying\n    # authoritative numbers always come from the referenced Analysis at render\n    # time, never recomputed inside the report.\n    PRESENTATION_SUMMARY_KEYS = ("summary", "key_observation", "evidence", "source_analyses")\n'
addition = anchor + '''
    # Report-level presentation fields derived from verified analyses.
    def _report_summary_blocks(self, report):
        """Build report-level presentation fields from verified analyses."""
        analyses = [
            self.db.get(Analysis, b.analysis_id)
            for b in report.blocks
            if b.analysis_id is not None
        ]
        analyses = [a for a in analyses if a is not None and a.execution_status == "completed"]

        exec_summary = None
        if analyses:
            try:
                exec_summary, _, _ = generate_executive_summary(self.db, report, None)
            except Exception:
                exec_summary = None

        conclusion = None
        if analyses:
            try:
                result, proposed, _ = self._compose_conclusion(report, analyses)
                if result.get("supported"):
                    conclusion = result.get("text")
            except Exception:
                conclusion = None

        kpi_source_ids = []
        kpi_verified_value_count = 0
        if analyses:
            kpi_source_ids = sorted({str(a.id) for a in analyses})
            for a in analyses:
                data = a.result_metadata or {}
                result = data.get("result")
                if not result:
                    continue
                try:
                    parsed = AnalysisResult.model_validate(result)
                except Exception:
                    continue
                facts = extract_verified_facts(parsed)
                kpi_verified_value_count += len(facts.numeric_values())

        report_check = self._deterministic_report_check(report)

        return {
            "executive_summary": exec_summary,
            "conclusion": conclusion,
            "kpi_source_analysis_ids": kpi_source_ids,
            "kpi_verified_value_count": kpi_verified_value_count,
            "report_check": report_check,
        }

    def _compose_conclusion(self, report, analyses):
        """Ask the existing Phase 24 assistant for a conclusion."""
        context = self._build_report_context(report)
        verified_values = self._verified_values(report)
        analysis_ids = {str(a.id) for a in analyses}

        from app.reports.ai_assistant import AIReportAssistantService

        service = AIReportAssistantService(self.db, None)
        result, proposed, reason = service._conclusion(
            report, context, verified_values, analysis_ids
        )
        return result, proposed, reason

    def _deterministic_report_check(self, report):
        """Deterministic report quality check. Categories only (no score)."""
        from app.reports.ai_assistant import check_report

        return check_report(report, self.db)

    def _build_report_context(self, report):
        """Structured, injection-hardened context for the AI report assistant."""
        from app.reports.ai_assistant import ReportContextBuilder

        builder = ReportContextBuilder(self.db)
        return builder.build(report)

    def _verified_values(self, report):
        """Every verified numeric value in the report analyses."""
        from app.reports.ai_assistant import ReportContextBuilder

        builder = ReportContextBuilder(self.db)
        return builder._verified_values(report)
'''
rep(anchor, addition)

# 2) enrich get_report_detail
old_get = """        return ReportDetail(
            id=report.id,
            name=report.name,
            description=report.description,
            status=report.status,
            source_label=self._source_label(report),
            dataset_id=report.dataset_id,
            data_model_id=report.data_model_id,
            dataset_name=self._dataset_name(report),
            source_updated_at=self._source_updated_at(report),
            sections=[ReportSectionEntry.model_validate(s) for s in sections],
            blocks=rendered,
            created_at=report.created_at,
            updated_at=report.updated_at,
        )
"""
new_get = """        summary = self._report_summary_blocks(report)

        return ReportDetail(
            id=report.id,
            name=report.name,
            description=report.description,
            status=report.status,
            source_label=self._source_label(report),
            dataset_id=report.dataset_id,
            data_model_id=report.data_model_id,
            dataset_name=self._dataset_name(report),
            source_updated_at=self._source_updated_at(report),
            executive_summary=summary["executive_summary"],
            conclusion=summary["conclusion"],
            kpi_source_analysis_ids=summary["kpi_source_analysis_ids"],
            kpi_verified_value_count=summary["kpi_verified_value_count"],
            report_check=summary["report_check"],
            sections=[ReportSectionEntry.model_validate(s) for s in sections],
            blocks=rendered,
            created_at=report.created_at,
            updated_at=report.updated_at,
        )
"""
rep(old_get, new_get)

# 3) add prepare_analysis_summary + _summarize_analysis
old_end = """        self.db.add(block)
        self.db.commit()
        self.db.refresh(block)
        return AddAnalysisResponse(block=self._render_block(block), section_id=payload.section_id)
"""
addition2 = old_end + '''
    def prepare_analysis_summary(self, report_id, payload):
        """Create a presentation-only summary for ONE analysis block."""
        report = self._get_report(report_id)
        if payload.section_id is not None:
            self._get_section(report, payload.section_id)

        block = self.db.query(ReportBlock).filter_by(
            report_id=report.id, analysis_id=payload.analysis_id
        ).first()
        if block is None:
            raise NotFoundError(
                code="REPORT_BLOCK_NOT_FOUND",
                message="Attach this analysis to a block first (use + Add analysis).",
            )
        if block.block_type not in ANALYSIS_BACKED_BLOCK_TYPES:
            raise ValidationFailedError(
                code="INVALID_BLOCK",
                message="Only analysis-backed blocks can carry a presentation summary.",
            )

        analysis = self.db.get(Analysis, payload.analysis_id)
        if analysis is None or analysis.execution_status != "completed":
            raise NotFoundError(
                code="ANALYSIS_NOT_FOUND",
                message="The referenced analysis does not exist.",
            )

        summary, key_observation, evidence, source_question = self._summarize_analysis(analysis)
        if not summary:
            raise ValidationFailedError(
                code="NO_SUMMARY",
                message="This analysis has no verified summary to present.",
            )

        content = {
            "summary_text": summary,
            "key_observation": key_observation,
            "source_question": source_question,
            "source_analysis_id": str(analysis.id),
        }
        block.content = content
        self.db.commit()
        self.db.refresh(block)
        rendered = self._render_block(block)
        rendered.summary = summary
        rendered.summary_source_analysis_id = str(analysis.id)
        rendered.key_observation = key_observation
        rendered.evidence = evidence[:12]
        rendered.source_question = source_question
        return PrepareSummaryResponse(block=rendered)

    def _summarize_analysis(self, analysis):
        """Deterministic summary + strongest key observation + evidence lines
        for a single completed analysis."""
        if analysis.execution_status != "completed":
            return "", [], [], ""

        analysis_summary = (analysis.insights or {}).get("summary")
        key_observation = (analysis.insights or {}).get("summary") or analysis_summary

        lines = []
        result_data = (analysis.result_metadata or {}).get("result")
        if result_data:
            try:
                result = AnalysisResult.model_validate(result_data)
            except Exception:
                result = None
            if result is not None:
                facts = extract_verified_facts(result)
                lines.extend(facts.as_context_lines())

        for insight in (analysis.insights or {}).get("key_insights", []) or []:
            statement = insight.get("statement")
            if statement and statement_numbers_are_supported(statement, facts.numeric_values()):
                lines.append(statement)

        for driver in (analysis.insights or {}).get("possible_drivers", []) or []:
            statement = driver.get("statement")
            if statement:
                lines.append("Possible driver (not a confirmed cause): " + statement)

        if analysis_summary:
            lines = [analysis_summary] + [l for l in lines if l != analysis_summary]

        if not lines:
            return "", [], [], analysis.user_question

        summary = " ".join(lines[:4])[:2000]
        evidence = lines[:12]

        return summary, key_observation, evidence, analysis.user_question
'''
rep(old_end, addition2)

# 4) add generate_conclusion
old_rem = "        return RemoveAnalysisResponse(removed=deleted > 0)\n\n    def available_analyses("
new_rem = """        return RemoveAnalysisResponse(removed=deleted > 0)

    def generate_conclusion(self, report_id, payload):
        """Compose a verified conclusion for the whole report.

        Returns the action as a SUGGESTION. Every number is verified against the
        the report deterministic verified facts before the text is returned;
        unsupported numbers degrade to the deterministic verified-evidence
        conclusion instead of being shipped.
        """
        report = self._get_report(report_id)
        analyses = [
            a for a in (
                self.db.query(Analysis).filter_by(report_id=report.id).all()
            )
            if a.execution_status == "completed"
        ]
        if not analyses:
            raise ValidationFailedError(
                code="REPORT_EMPTY",
                message="Add verified analyses to this report before generating a conclusion.",
            )

        result, proposed, reason = self._compose_conclusion(report, analyses)

        if not result.get("supported"):
            verified_values = self._verified_values(report)
            if not statement_numbers_are_supported(result.get("text", ""), verified_values):
                fallback = []
                for a in analyses:
                    facts = extract_verified_facts(a.result_metadata.get("result") or AnalysisResult())
                    fallback.extend(facts.as_context_lines()[:4])
                result = {
                    "text": " ".join(fallback)[:2000] or "No verified findings to conclude yet.",
                    "target": "report.conclusion",
                    "claims": [],
                    "supported": True,
                }
                proposed = {"text": result["text"]}
                reason = "AI conclusion contained unsupported numbers; deterministic verified conclusion applied."

        action = ReportAIAction(
            report_id=report.id,
            action_type="conclusion",
            input_context_hash=hashlib.sha256(
                json.dumps(
                    {
                        "report": str(report.id),
                        "updated_at": report.updated_at.isoformat(),
                        "request": payload.request or "",
                    },
                    sort_keys=True,
                ).encode()
            ).hexdigest(),
            request_text=payload.request,
            proposed_changes=proposed,
            result=result,
            reason=reason,
            status="suggested",
        )
        self.db.add(action)
        self.db.commit()
        self.db.refresh(action)
        return GenerateConclusionResponse(action=ReportAIActionEntry.model_validate(action))
"""
rep(old_rem, new_rem)

open(path, "w", encoding="utf-8").write(src)
print("service.py updated OK")
