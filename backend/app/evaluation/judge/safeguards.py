"""Deterministic safeguards wrapped around the model's judgement.

The judge is an opinion; these functions are facts. They decide the effective
verdict, cap scores that the evidence cannot justify, and refuse to trust the
model's own unsupported-claim count.

The only external dependency is the existing evidence layer
(``app.insights.evidence``), so numbers are checked with exactly the same
tolerance rules the production insight pipeline already uses.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Sequence

from app.evaluation.judge.rubric import meets_pass_threshold, weighted_score
from app.evaluation.judge.schemas import (
    AIJudgeResponse,
    DeterministicCheck,
    JudgeClaimVerdict,
    JudgeScores,
    JudgeVerdict,
)
from app.insights.evidence import extract_verified_facts, statement_numbers_are_supported
from app.schemas.analysis_result import AnalysisResult

_HAS_DIGIT = re.compile(r"\d")

CORE_SCORE_WHEN_UNSUPPORTED = 3
GROUNDING_SCORE_WHEN_UNSUPPORTED = 2
GROUNDING_SCORE_WITHOUT_CLAIMS = 2
TRUNCATED_MAX_SCORE = 3


@dataclass
class JudgeAudit:
    scores: JudgeScores
    verdict: JudgeVerdict
    weighted_score: float | None
    claims: list[JudgeClaimVerdict] = field(default_factory=list)
    unsupported_claims: int = 0
    deterministic_unsupported_claims: int = 0
    caps_applied: list[str] = field(default_factory=list)
    insufficient_evidence: list[str] = field(default_factory=list)


def classify_text(text: str, verified_values: Sequence[float]) -> DeterministicCheck:
    """Does this text cite only numbers the executed result actually produced?"""
    if not _HAS_DIGIT.search(text or ""):
        return "no_numbers"
    return "supported" if statement_numbers_are_supported(text, list(verified_values)) else "unsupported"


def _add_cap(caps: list[str], message: str) -> None:
    if message not in caps:
        caps.append(message)


def audit_judge_response(
    response: AIJudgeResponse,
    *,
    answer_texts: Sequence[str],
    result: AnalysisResult,
    reference_available: bool,
) -> JudgeAudit:
    """Re-check a judge response and compute the effective verdict in code."""
    verified_values = extract_verified_facts(result).numeric_values()

    claims: list[JudgeClaimVerdict] = []
    deterministic_overrides = 0
    for claim in response.claims:
        check = classify_text(claim.text, verified_values)
        if claim.supported and check == "unsupported":
            deterministic_overrides += 1
        claims.append(
            JudgeClaimVerdict(
                text=claim.text,
                judge_supported=claim.supported,
                deterministic_check=check,
                evidence=claim.evidence,
            )
        )

    # Answer-level check: numbers anywhere in the judged text, including text
    # the judge did not bother to extract as a claim.
    claimed_texts = {claim.text.strip() for claim in response.claims}
    unsupported_answer_texts = [
        text.strip()
        for text in answer_texts
        if text.strip() and text.strip() not in claimed_texts and classify_text(text, verified_values) == "unsupported"
    ]

    unsupported_claims = sum(
        1 for claim in claims if not claim.judge_supported or claim.deterministic_check == "unsupported"
    ) + len(unsupported_answer_texts)
    deterministic_unsupported = deterministic_overrides + len(unsupported_answer_texts)

    scores = JudgeScores(
        factual_accuracy=response.factual_accuracy,
        relevance=response.relevance,
        evidence_groundedness=response.evidence_groundedness,
        # A model score without a reference is not evidence; drop it.
        completeness=response.completeness if reference_available else None,
        clarity=response.clarity,
    )
    caps: list[str] = []
    insufficient: list[str] = []

    if not reference_available:
        insufficient.append("no_reference_answer")
        _add_cap(caps, "completeness_unscored_no_reference")

    if deterministic_unsupported:
        scores.factual_accuracy = min(scores.factual_accuracy or 0, CORE_SCORE_WHEN_UNSUPPORTED)
        scores.evidence_groundedness = min(
            scores.evidence_groundedness or 0, GROUNDING_SCORE_WHEN_UNSUPPORTED
        )
        _add_cap(caps, "deterministic_unsupported_claim")

    if not response.claims:
        scores.evidence_groundedness = min(
            scores.evidence_groundedness or 0, GROUNDING_SCORE_WITHOUT_CLAIMS
        )
        _add_cap(caps, "no_claims_cited")

    if result.truncated:
        scores.factual_accuracy = min(scores.factual_accuracy or 0, TRUNCATED_MAX_SCORE)
        scores.evidence_groundedness = min(scores.evidence_groundedness or 0, TRUNCATED_MAX_SCORE)
        _add_cap(caps, "result_truncated")

    score_dict = scores.as_dict()
    overall = weighted_score(score_dict)

    if deterministic_unsupported:
        verdict: JudgeVerdict = "fail"
    elif (scores.factual_accuracy or 0) <= 2:
        verdict = "fail"
    elif response.verdict == "insufficient_evidence":
        verdict = "needs_review"
    elif result.truncated:
        verdict = "needs_review"
    elif unsupported_claims == 0 and meets_pass_threshold(score_dict):
        verdict = "pass"
    else:
        verdict = "needs_review"

    return JudgeAudit(
        scores=scores,
        verdict=verdict,
        weighted_score=overall,
        claims=claims,
        unsupported_claims=unsupported_claims,
        deterministic_unsupported_claims=deterministic_unsupported,
        caps_applied=caps,
        insufficient_evidence=insufficient,
    )


__all__ = ["JudgeAudit", "audit_judge_response", "classify_text"]
