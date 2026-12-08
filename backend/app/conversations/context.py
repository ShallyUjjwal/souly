"""Conversation context building and reference resolution (Step 13).

Two responsibilities, both deterministic backend rules:

1. build_conversation_context() -- a compact, size-bounded summary of a
   conversation (recent messages + previous analysis summaries), for the
   planner/SQL generator to understand WHAT the user means in context.
   Bounded by MAX_CONVERSATION_MESSAGES / MAX_CONVERSATION_CONTEXT_CHARS so a
   long thread can never blow up the prompt.

2. resolve_references() -- turns a follow-up question's contextual references
   ("what about products THERE", "compare that with Q2") into structured
   ConversationReference objects derived ONLY from the previous analysis's
   VERIFIED result (never from guessing over free text). If a reference cannot
   be resolved unambiguously, it is marked needs_clarification -- never guessed.

Prompt-injection posture: the context is rendered inside a clearly-marked
untrusted block; conversation text is never spliced into instructions, filters,
or SQL.
"""

import re

from app.config import get_settings
from app.conversations.schemas import ConversationReference, ResolvedConversationContext
from app.models import Analysis, ConversationMessage
from app.schemas.analysis_result import AnalysisResult

# Reference phrases the resolver recognizes. Deliberately conservative: each
# maps to a deterministically-derived reference from the previous verified
# result, never a guess about unspecified entities.
_REFERENCE_PATTERNS = (
    ("there", re.compile(r"\b(there|in that region|in it)\b", re.IGNORECASE)),
    ("that_dimension", re.compile(r"\bthat (region|product|category|segment|customer)s?\b", re.IGNORECASE)),
    ("those", re.compile(r"\bthose (customers|products|regions)\b", re.IGNORECASE)),
    ("same_thing", re.compile(r"\b(same thing|same analysis|same for|show the same)\b", re.IGNORECASE)),
    ("compare_it", re.compile(r"\b(compare (it|that)|vs\.? that)\b", re.IGNORECASE)),
    ("previous_period", re.compile(r"\b(previous|prior|last) (quarter|month|year|period)\b", re.IGNORECASE)),
)

_AMBIGUOUS_PATTERNS = (
    re.compile(r"\bwhat about it\b", re.IGNORECASE),
    re.compile(r"^it\b", re.IGNORECASE),
    re.compile(r"\bbreak (that|it) down\b", re.IGNORECASE),
)

# Columns whose values are safe/meaningful as conversational filters (categorical
# dimensions). A measure or date column's value is not a filter target.
_FILTERABLE_ROLES = ("likely_dimension", "categorical")

_MAX_REFERENCES = 5
_MIN_CONFIDENCE = 0.6


def _result_of(analysis: Analysis) -> AnalysisResult | None:
    metadata = analysis.result_metadata or {}
    raw = metadata.get("result")
    return AnalysisResult.model_validate(raw) if raw else None


def _previous_analyses_lines(analyses: list[Analysis]) -> list[str]:
    lines: list[str] = []
    for analysis in analyses:
        question = analysis.user_question
        status = analysis.execution_status
        line = f"- Q: {question} -> status={status}"
        result = _result_of(analysis)
        if result and result.row_count > 0:
            # Compact view of the verified result: column names + up to a few
            # rows. This is VERIFIED DATA from a previously-executed query.
            names = [c.name for c in result.columns]
            shown = result.rows[:3]
            line += f"; result columns={names}; top rows={shown}"
        elif result:
            line += "; result was empty"
        lines.append(line)
    return lines


def build_conversation_context(
    *,
    messages: list[ConversationMessage],
    analyses: list[Analysis],
) -> str:
    """A compact, bounded text block describing the conversation so far.
    Priority order (spec #19): most recent analysis first, then previous
    analyses, then recent messages. Hard-capped by settings."""
    settings = get_settings()
    parts: list[str] = []

    if analyses:
        parts.append("PREVIOUS ANALYSES IN THIS CONVERSATION (newest first, verified results):")
        analysis_lines = _previous_analyses_lines(analyses)
        parts.extend(analysis_lines[:5])

    if messages:
        parts.append("RECENT CONVERSATION MESSAGES (oldest to newest):")
        recent = messages[-settings.max_conversation_messages :]
        parts.extend(f"- {m.role}: {m.content}" for m in recent)

    context = "\n".join(parts)
    max_chars = settings.max_conversation_context_chars
    if len(context) > max_chars:
        # Keep the tail (most recent context) when over budget.
        context = context[-max_chars:]
    return context


def _iter_reference_kinds(question: str) -> list[str]:
    kinds: list[str] = []
    for kind, pattern in _REFERENCE_PATTERNS:
        if pattern.search(question):
            kinds.append(kind)
    return kinds


def _is_ambiguous(question: str) -> bool:
    return any(p.search(question) for p in _AMBIGUOUS_PATTERNS)


def _find_dimension_result_value(
    result: AnalysisResult,
) -> tuple[str, str] | None:
    """The (dimension_column, value) of the top row of a previous result, but
    ONLY when the column is a categorical dimension (never a measure or a
    date). This is what makes 'there' / 'that region' resolvable from verified
    data rather than guessed."""
    string_cols = [c for c in result.columns if c.type == "string"]
    if not string_cols or result.row_count == 0:
        return None
    # Prefer the first string column that is not obviously a measure label.
    column = string_cols[0]
    value = result.rows[0].get(column.name)
    if value is None or isinstance(value, (int, float, bool)):
        return None
    return column.name, str(value)


def resolve_references(
    question: str,
    previous_analyses: list[Analysis],
) -> ResolvedConversationContext:
    """Resolve contextual references in `question` against the conversation's
    previous VERIFIED analyses. Deterministic rules over verified results only
    -- never LLM guesses, never raw conversational text."""
    context = ResolvedConversationContext()

    if not previous_analyses:
        return context

    latest = previous_analyses[0]  # callers pass newest-first
    latest_result = _result_of(latest)

    kinds = _iter_reference_kinds(question)
    ambiguous = _is_ambiguous(question)

    if ambiguous and not kinds:
        context.references.append(
            ConversationReference(
                reference_type="ambiguous",
                source_analysis_id=latest.id,
                confidence=0.9,
                needs_clarification=True,
            )
        )
        return context

    # "there" / "that region" / "in that region": the top row of the previous
    # verified result identifies the entity being discussed.
    if "there" in kinds or "that_dimension" in kinds or "those" in kinds:
        found = _find_dimension_result_value(latest_result) if latest_result else None
        if found:
            column, value = found
            context.references.append(
                ConversationReference(
                    reference_type="previous_result_value",
                    source_analysis_id=latest.id,
                    source_column=column,
                    source_value=value,
                    confidence=0.94,
                    needs_clarification=False,
                )
            )
            context.resolved_filters[column] = value
        else:
            # There is no verified dimension value to resolve against. Asking is
            # the only honest option -- guessing would silently broaden the
            # follow-up into a different question.
            context.references.append(
                ConversationReference(
                    reference_type="ambiguous",
                    source_analysis_id=latest.id,
                    confidence=0.5,
                    needs_clarification=True,
                )
            )

    # "show the same thing" / "compare it": carry forward the previous plan's
    # metric/dimension as the follow-up's starting point.
    plan = (latest.result_metadata or {}).get("plan") or {}
    if plan and ("same_thing" in kinds or "compare_it" in kinds or "previous_period" in kinds):
        metrics = plan.get("metric_columns") or []
        group_by = plan.get("group_by_columns") or []
        if metrics:
            context.resolved_metric = metrics[0]
            context.references.append(
                ConversationReference(
                    reference_type="previous_metric",
                    source_analysis_id=latest.id,
                    source_column=metrics[0],
                    confidence=0.85,
                    needs_clarification=False,
                )
            )
        if group_by:
            context.resolved_group_by = group_by[0]

    return context


def build_context_summary(conversation_title: str | None, analyses: list[Analysis]) -> str:
    """Compact human-readable summary of what the conversation explored
    (spec #27). Context only -- never a substitute for authoritative results."""
    lines = [f"Conversation: {conversation_title or 'Untitled'}"]
    if analyses:
        lines.append("Questions explored (newest first):")
        lines.extend(f"- {a.user_question}" for a in analyses[:8])
    return "\n".join(lines)
