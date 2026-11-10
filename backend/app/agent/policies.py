"""Deterministic agent policy layer (Step 14).

Every AI decision passes through here BEFORE anything executes. These checks
are plain backend code -- no LLM output is ever trusted to expand its own
permissions. Enforced invariants:

- the action is from the closed allowlist (Pydantic already rejects unknown
  actions; this re-checks after any transform),
- the step budget (MAX_AGENT_STEPS) is never exceeded,
- the dataset is pinned: the agent cannot select, name, or switch datasets --
  its tools receive the dataset from server-side state only,
- no write operations / arbitrary SQL / arbitrary code exist as tools at all:
  the ONLY way to run analysis is create_analysis, which calls the existing
  Planner -> Generator -> Validator -> Executor pipeline,
- loop prevention: an identical question to one already run this investigation
  is rejected (no repeated identical steps),
- retry budget: at most MAX_AGENT_RETRIES retries per investigation, and every
  retry re-enters the pipeline through the SQL validator like any other step.
"""

import logging

from app.agent.schemas import AgentActionSuggestion, AgentState
from app.config import get_settings
from app.utils.errors import SoulyError

logger = logging.getLogger(__name__)

ALLOWED_ACTIONS = frozenset(
    {"create_analysis", "inspect_result", "compare_results", "request_clarification", "finish"}
)

# Actions that consume an analysis step (subject to the step budget).
STEP_CONSUMING_ACTIONS = frozenset({"create_analysis"})


class PolicyViolation(SoulyError):
    def __init__(self, code: str, message: str):
        super().__init__(code=code, message=message, status_code=422)


def _normalize(question: str) -> str:
    return " ".join(question.lower().split())


def check_action_allowed(action: str) -> None:
    if action not in ALLOWED_ACTIONS:
        raise PolicyViolation(
            code="AGENT_ACTION_NOT_ALLOWED",
            message="The requested agent action is not allowed.",
        )


def check_step_budget(state: AgentState) -> None:
    settings = get_settings()
    used = sum(1 for s in state.steps if s.status in ("completed", "failed"))
    if used >= settings.max_agent_steps:
        raise PolicyViolation(
            code="AGENT_MAX_STEPS_REACHED",
            message="The investigation reached its maximum number of analytical steps.",
        )


def check_dataset_pin(state: AgentState, requested_dataset_id) -> None:
    """The agent cannot address any dataset other than the investigation's own
    (which it never chose -- it was fixed server-side at creation)."""
    if requested_dataset_id is not None and requested_dataset_id != state.dataset_id:
        raise PolicyViolation(
            code="AGENT_DATASET_SWITCH_DENIED",
            message="An investigation cannot switch datasets.",
        )


def check_not_repeated(state: AgentState, question: str) -> bool:
    """True if this exact normalized question was already submitted during this
    investigation. Also records it when new. The CALLER decides what to do
    (the orchestrator stops instead of looping)."""
    normalized = _normalize(question)
    if normalized in state.asked_questions:
        return True
    state.asked_questions.append(normalized)
    return False


def check_retry_budget(state: AgentState) -> bool:
    """True if a retry is still available. Retries are bounded and every retry
    goes through the full pipeline (including the SQL validator) again."""
    settings = get_settings()
    if state.retries_used >= settings.max_agent_retries:
        return False
    state.retries_used += 1
    return True


def clamp_plan_steps(steps: list) -> list:
    """Clamp an AI-proposed plan to the configured maximum. Backend owns the
    budget; the LLM only proposes."""
    settings = get_settings()
    return steps[: settings.max_agent_steps]
