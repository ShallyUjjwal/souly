"""Conversation orchestration (Step 13).

Responsibilities: conversation CRUD, message storage, context loading,
reference resolution, and connecting messages to analyses. Deliberately NOT
responsible for SQL generation/validation/execution -- those live in the
existing analysis pipeline (AnalystService), which is REUSED for every
follow-up via run_plan(). Conversation context never bypasses dataset
isolation: every follow-up resolves its dataset from the server-side
Conversation row, and the SQL is generated from a structured plan against that
dataset's verified table name, then validated and executed exactly as in
/analysis/query.

Security posture: conversation text is untrusted input. It flows into the
planner/SQL-generator prompts ONLY inside clearly-marked untrusted context
blocks; it is never spliced into instructions, never converted to SQL
directly, and never changes the dataset under analysis.
"""

import logging
import uuid

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.ai.provider import AIProvider
from app.analysis.schemas import AnalysisPlan, PlanConstraint
from app.conversations.context import build_conversation_context, resolve_references
from app.conversations.schemas import (
    AnalysisBrief,
    ConversationMessageTurnResponse,
    MessageResponse,
    ResolvedConversationContext,
)
from app.models import Analysis, Conversation, ConversationMessage, Dataset, DatasetProfile
from app.schemas.profile import DatasetProfileData
from app.services.dataset_service import DatasetService
from app.utils.errors import NotFoundError, SoulyError

logger = logging.getLogger(__name__)

_MAX_PREVIOUS_ANALYSES = 5


class ConversationService:
    def __init__(self, db: Session, provider: AIProvider | None = None):
        self.db = db
        self._provider = provider
        self._dataset_service = DatasetService(db)

    # ------------------------------------------------------------------ CRUD

    def create_conversation(self, dataset_id: uuid.UUID, title: str | None) -> Conversation:
        dataset = self._dataset_service.get_dataset(dataset_id)
        if dataset.guest_session_id is not None:
            from app.guest.fence import acquire as acquire_guest_fence

            acquire_guest_fence(self.db, dataset.guest_session_id, exclusive=False)
        conversation = Conversation(dataset_id=dataset.id, title=title)
        self.db.add(conversation)
        self.db.commit()
        self.db.refresh(conversation)
        return conversation

    def list_conversations(
        self,
        workspace_id: uuid.UUID | None = None,
        guest_session_id: uuid.UUID | None = None,
    ) -> list[tuple[Conversation, int]]:
        """Conversations with message counts, newest first, for one owner kind.

        Ownership derives from the dataset; a guest session filters on
        `Dataset.guest_session_id` and can never reach another session's rows.
        """
        counts = (
            self.db.query(ConversationMessage.conversation_id, func.count(ConversationMessage.id).label("n"))
            .group_by(ConversationMessage.conversation_id)
            .subquery()
        )
        query = self.db.query(Conversation, func.coalesce(counts.c.n, 0)).outerjoin(
            counts, counts.c.conversation_id == Conversation.id
        )
        if guest_session_id is not None:
            query = query.join(Dataset, Dataset.id == Conversation.dataset_id).filter(
                Dataset.guest_session_id == guest_session_id
            )
        elif workspace_id is not None:
            query = query.join(Dataset, Dataset.id == Conversation.dataset_id).filter(
                Dataset.workspace_id == workspace_id
            )
        rows = query.order_by(Conversation.created_at.desc()).all()
        return [(conversation, int(count)) for conversation, count in rows]

    def rename_conversation(self, conversation_id: uuid.UUID, title: str) -> Conversation:
        conversation = self.get_conversation(conversation_id)
        conversation.title = title
        self.db.commit()
        self.db.refresh(conversation)
        return conversation

    def get_conversation(self, conversation_id: uuid.UUID) -> Conversation:
        conversation = self.db.get(Conversation, conversation_id)
        if conversation is None:
            raise NotFoundError(code="CONVERSATION_NOT_FOUND", message="Conversation not found.")
        return conversation

    def delete_conversation(self, conversation_id: uuid.UUID) -> None:
        conversation = self.get_conversation(conversation_id)
        self.db.delete(conversation)
        self.db.commit()

    # -------------------------------------------------------------- messages

    def get_messages(self, conversation_id: uuid.UUID) -> list[ConversationMessage]:
        return (
            self.db.query(ConversationMessage)
            .filter_by(conversation_id=conversation_id)
            .order_by(ConversationMessage.created_at.asc(), ConversationMessage.id.asc())
            .all()
        )

    def add_message(
        self,
        conversation_id: uuid.UUID,
        role: str,
        content: str,
        analysis_id: uuid.UUID | None = None,
    ) -> ConversationMessage:
        message = ConversationMessage(
            conversation_id=conversation_id,
            role=role,
            content=content,
            analysis_id=analysis_id,
        )
        self.db.add(message)
        self.db.commit()
        self.db.refresh(message)
        return message

    # ---------------------------------------------------------------- context

    def _previous_analyses(self, conversation: Conversation) -> list[Analysis]:
        """Newest-first analyses linked to this conversation's assistant
        messages -- the conversation's verified analytical history."""
        rows = (
            self.db.query(ConversationMessage.analysis_id)
            .filter(
                ConversationMessage.conversation_id == conversation.id,
                ConversationMessage.analysis_id.isnot(None),
            )
            .order_by(ConversationMessage.created_at.desc())
            .limit(_MAX_PREVIOUS_ANALYSES)
            .all()
        )
        ids = [row[0] for row in rows]
        if not ids:
            return []
        analyses = self.db.query(Analysis).filter(Analysis.id.in_(ids)).all()
        analyses.sort(key=lambda a: ids.index(a.id))
        return analyses

    def _profile(self, dataset: Dataset) -> DatasetProfileData:
        profile_record = (
            self.db.query(DatasetProfile).filter_by(dataset_id=dataset.id).one_or_none()
        )
        if profile_record is None:
            raise SoulyError(
                code="PROFILE_NOT_FOUND",
                message="This dataset has no profile yet, so it cannot be analyzed.",
                status_code=409,
            )
        return DatasetProfileData.model_validate(profile_record.profile_data)

    # -------------------------------------------------------------- follow-ups

    async def handle_message(
        self,
        conversation_id: uuid.UUID,
        content: str,
    ) -> ConversationMessageTurnResponse:
        """The full follow-up flow: store user message -> load bounded context
        -> resolve references (deterministic, from verified results only) ->
        plan -> run the EXISTING analysis pipeline -> store assistant message
        linked to the new Analysis. Every follow-up creates a NEW Analysis
        (never overwrites), and clarification never runs SQL."""
        conversation = self.get_conversation(conversation_id)
        dataset = self._dataset_service.get_dataset(conversation.dataset_id)
        self._dataset_service.require_ready(dataset, action="analyzed")

        user_message = self.add_message(conversation.id, "user", content)

        messages = self.get_messages(conversation.id)
        analyses = self._previous_analyses(conversation)

        # Context + reference resolution -- deterministic backend rules over
        # VERIFIED previous results only. No LLM guessing, no raw-text filters.
        resolved = resolve_references(content, analyses)
        context_text = build_conversation_context(messages=messages[:-1], analyses=analyses)
        profile = self._profile(dataset)

        # Follow-up planning: the existing planner sees the conversation
        # context (clearly-marked untrusted block) and the resolved references
        # (structured data). If a reference is ambiguous, ask -- never guess.
        from app.analysis.planner import AnalysisPlanner

        planner = AnalysisPlanner(self._provider)
        plan = await planner.plan(content, dataset, profile, conversation_context=context_text)
        plan = self._apply_resolved_context(plan, resolved, content)

        if plan.needs_clarification or not plan.supported:
            assistant = self.add_message(
                conversation.id,
                "assistant",
                plan.clarification_question or "Could you clarify what you'd like to analyze?",
                analysis_id=None,
            )
            return ConversationMessageTurnResponse(
                message=self._to_message_response(user_message),
                assistant_message=self._to_message_response(assistant),
                analysis=None,
                needs_clarification=True,
            )

        # --- Run the EXISTING, verified analysis pipeline for this follow-up ---
        from app.ai.analyst import AnalystService

        analysis = await AnalystService(self.db, self._provider).run_plan(
            dataset=dataset,
            profile=profile,
            # plan.question carries the explicit reference interpretation
            # (e.g. 'there' -> region='West') when one was resolved.
            question=plan.question,
            plan=plan,
            conversation_context=context_text,
        )

        assistant = self.add_message(
            conversation.id,
            "assistant",
            self._assistant_content_for(analysis),
            analysis_id=analysis.id,
        )

        return ConversationMessageTurnResponse(
            message=self._to_message_response(user_message),
            assistant_message=self._to_message_response(assistant),
            analysis=self._to_analysis_brief(analysis, dataset.id, dataset_name=dataset.name),
            needs_clarification=False,
        )

    def _apply_resolved_context(
        self, plan: AnalysisPlan, resolved: ResolvedConversationContext, question: str
    ) -> AnalysisPlan:
        """Fold structured references into the plan BEFORE generation. Filters
        come only from verified previous-result values (column=value pairs the
        planner will re-check against the real schema via _reconcile). An
        ambiguous reference can never reach SQL: it forces clarification."""
        if any(r.needs_clarification for r in resolved.references):
            return plan.model_copy(
                update={
                    "supported": False,
                    "needs_clarification": True,
                    "clarification_question": (
                        "Could you clarify what you'd like me to look at? For example, name the "
                        "region, product, or time period you mean."
                    ),
                }
            )

        if resolved.resolved_filters:
            # Structured, not just prose: the filter is carried on the plan as a
            # mandatory constraint, so conformance.py verifies the final SQL
            # actually restricts by it. Prose alone could be silently ignored.
            constraints = [
                PlanConstraint(
                    kind="filter",
                    description=(
                        f"only rows where {column} = '{value}' "
                        "(resolved from the previous verified result)"
                    ),
                    column=column,
                    values=[str(value)],
                )
                for column, value in resolved.resolved_filters.items()
            ]
            filter_text = [
                f"{column} = '{value}'" for column, value in resolved.resolved_filters.items()
            ]
            plan = plan.model_copy(
                update={
                    "constraints": [*plan.constraints, *constraints],
                    "filters": [*plan.filters, *filter_text],
                }
            )
            # Surface the interpretation explicitly in the question context so
            # the AI plans/generates against the intended filter, e.g.
            # 'there' -> region='West' (from the previous verified result).
            refs = "; ".join(
                f"'{r.source_column}' = '{r.source_value}'"
                for r in resolved.references
                if r.reference_type == "previous_result_value" and r.source_column
            )
            interpretation = (
                f"(Interpreted from conversation context: {refs} -- based on the previous "
                f"verified analysis in this conversation. Apply this as a WHERE filter.)"
            )
            question = f"{question}\n\n{interpretation}"

        if resolved.resolved_metric and not plan.metric_columns:
            plan = plan.model_copy(update={"metric_columns": [resolved.resolved_metric]})

        return plan.model_copy(update={"question": question})

    # ---------------------------------------------------------------- helpers

    def _assistant_content_for(self, analysis: Analysis) -> str:
        """The assistant's stored reply: grounded in the new verified analysis,
        honest about failures, never fabricating a conclusion."""
        metadata = analysis.result_metadata or {}
        if analysis.execution_status == "completed":
            insights = analysis.insights or {}
            summary = insights.get("summary")
            if summary:
                return summary
            result = metadata.get("result")
            if result:
                names = [c["name"] for c in result.get("columns", [])]
                return f"The analysis completed ({', '.join(names) or 'no columns'})."
            return "The analysis completed."
        if analysis.execution_status == "needs_clarification":
            return metadata.get("clarification_question") or "Could you clarify what you'd like to analyze?"
        if analysis.execution_status == "validation_failed":
            return (
                "I couldn't complete this analysis: the generated query failed safety "
                "validation, so it was never run."
            )
        if analysis.execution_status == "execution_failed":
            error = metadata.get("error") or {}
            message = error.get("message") or "The query could not be executed."
            return f"I couldn't complete this analysis: {message}"
        if analysis.execution_status == "generation_failed":
            return "I couldn't generate an analysis for this question right now. Please try rephrasing it."
        return "This analysis is still in progress."

    def _to_message_response(self, message: ConversationMessage) -> MessageResponse:
        return MessageResponse(
            id=message.id,
            role=message.role,
            content=message.content,
            analysis_id=message.analysis_id,
            created_at=message.created_at,
        )

    def _to_analysis_brief(
        self,
        analysis: Analysis,
        dataset_id: uuid.UUID,
        *,
        dataset_name: str | None = None,
    ) -> AnalysisBrief:
        from app.services.analysis_response_service import AnalysisResponseService

        response = AnalysisResponseService().build(
            analysis, dataset_id, dataset_name=dataset_name
        )
        return AnalysisBrief(
            analysis_id=response.analysis_id,
            dataset_name=response.evidence.dataset_name,
            status=response.status,
            question=response.question,
            analysis_type=response.analysis_type,
            sql=response.sql.model_dump(mode="json") if response.sql else None,
            result=response.result.model_dump(mode="json") if response.result else None,
            visualization=(
                response.visualization.model_dump(mode="json") if response.visualization else None
            ),
            insights=response.insights.model_dump(mode="json") if response.insights else None,
            summary=response.summary,
        )
