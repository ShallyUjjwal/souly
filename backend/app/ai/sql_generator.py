"""Turns (question, dataset context, analysis plan, verified table name) into a
SQLGenerationResult via the AIProvider abstraction. Knows nothing about HTTP,
the database, or which vendor is behind the provider -- see app/ai/analyst.py
for orchestration, and app/analysis/planner.py for where the plan comes from.
"""

from app.ai.prompts import SYSTEM_PROMPT, build_user_prompt
from app.ai.provider import AIProvider
from app.analysis.schemas import AnalysisPlan
from app.schemas.analysis import SQLGenerationResult


class SQLGenerator:
    def __init__(self, provider: AIProvider):
        self._provider = provider

    async def generate(
        self,
        *,
        question: str,
        dataset_context: str,
        verified_table_name: str,
        plan: AnalysisPlan | None = None,
        conversation_context: str | None = None,
    ) -> SQLGenerationResult:
        user_prompt = build_user_prompt(
            question=question,
            dataset_context=dataset_context,
            verified_table_name=verified_table_name,
            plan=plan,
            conversation_context=conversation_context,
        )
        return await self._provider.generate_structured_output(
            system_prompt=SYSTEM_PROMPT,
            user_prompt=user_prompt,
            response_model=SQLGenerationResult,
        )
