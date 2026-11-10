"""Calls the AI provider for one structured insight-explanation response.
Knows nothing about evidence validation (evidence.py), the database, or
orchestration (insight_service.py) -- mirrors the layering of
app/ai/sql_generator.py.
"""

from app.ai.provider import AIProvider
from app.insights.prompts import INSIGHT_SYSTEM_PROMPT, build_insight_prompt
from app.insights.schemas import AIInsightResponse


class InsightGenerator:
    def __init__(self, provider: AIProvider):
        self._provider = provider

    async def generate(
        self,
        *,
        question: str,
        analysis_type: str | None,
        dataset_context: str,
        sql: str | None,
        result_summary: str,
        verified_facts_lines: list[str],
        visualization_summary: str | None,
        candidate_dimensions: list[str],
    ) -> AIInsightResponse:
        user_prompt = build_insight_prompt(
            question=question,
            analysis_type=analysis_type,
            dataset_context=dataset_context,
            sql=sql,
            result_summary=result_summary,
            verified_facts_lines=verified_facts_lines,
            visualization_summary=visualization_summary,
            candidate_dimensions=candidate_dimensions,
        )
        return await self._provider.generate_structured_output(
            system_prompt=INSIGHT_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            response_model=AIInsightResponse,
        )
