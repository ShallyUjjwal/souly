"""Offline scripted judge provider for deterministic tests and ``--provider scripted``.

It implements the same ``AIProvider`` interface as the real providers, so the
judge service is exercised end-to-end without a network call. Scripts are keyed
by case id, which the prompt carries on its ``CASE:`` line.
"""

from __future__ import annotations

from collections.abc import Mapping

from app.ai.provider import AIProvider
from app.evaluation.judge.schemas import AIJudgeResponse


class UnscriptedJudgeCall(RuntimeError):
    """No scripted outcome exists for the case currently being judged."""


def extract_case_id(user_prompt: str) -> str | None:
    for line in user_prompt.splitlines():
        if line.startswith("CASE:"):
            value = line.split(":", 1)[1].strip()
            return value or None
    return None


class ScriptedJudgeProvider(AIProvider):
    """Returns a canned response or raises a canned exception, per case id.

    ``responses`` maps a case id to either an ``AIJudgeResponse`` or an
    exception instance (to simulate malformed responses and provider failures).
    """

    def __init__(
        self,
        responses: Mapping[str, AIJudgeResponse | BaseException] | None = None,
        *,
        default: AIJudgeResponse | BaseException | None = None,
    ):
        self.responses = dict(responses or {})
        self.default = default
        self.calls: list[str] = []

    async def generate_structured_output(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_model: type,
    ):
        case_id = extract_case_id(user_prompt) or ""
        self.calls.append(case_id)
        outcome = self.responses.get(case_id, self.default) if case_id else self.default
        if outcome is None:
            raise UnscriptedJudgeCall(f"No scripted judge response for case {case_id or '<unknown>'}")
        if isinstance(outcome, BaseException):
            raise outcome
        return response_model.model_validate(outcome.model_dump())


__all__ = ["ScriptedJudgeProvider", "UnscriptedJudgeCall", "extract_case_id"]
