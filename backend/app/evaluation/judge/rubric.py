"""LLM-as-a-Judge rubric.

This rubric describes an *advisory* quality opinion about one generated
analytical answer. It is deliberately separate from the programmatic golden
checks (``app/evaluation/checks.py``), which remain the only source of
pass/fail truth for the evaluation gate.

Design rules encoded here:

* Five criteria, each scored 1-5 with explicit anchors, so two runs of the
  same rubric ask for the same thing.
* Completeness needs a reference answer to be meaningful. Golden coverage is
  currently 7/60, so the judge marks completeness as *insufficient evidence*
  instead of guessing when no reference exists.
* The version string is included in every prompt and every result, so scores
  from different rubric revisions are never compared silently.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

RUBRIC_VERSION = "1.0"

Criterion = Literal[
    "factual_accuracy",
    "relevance",
    "evidence_groundedness",
    "completeness",
    "clarity",
]

CRITERIA: tuple[Criterion, ...] = (
    "factual_accuracy",
    "relevance",
    "evidence_groundedness",
    "completeness",
    "clarity",
)


@dataclass(frozen=True)
class CriterionDefinition:
    key: Criterion
    label: str
    weight: float
    definition: str
    anchors: dict[int, str]
    requires_reference: bool = False


CRITERIA_DEFINITIONS: dict[Criterion, CriterionDefinition] = {
    "factual_accuracy": CriterionDefinition(
        key="factual_accuracy",
        label="Factual accuracy",
        weight=0.35,
        definition=(
            "Every number, category and comparison stated in the answer matches a value "
            "produced by the executed query. No invented, rounded-away or misattributed values."
        ),
        anchors={
            5: "All stated values match the result exactly; no unsupported value appears.",
            4: "All material values match; at most a cosmetic rounding difference.",
            3: "Values are mostly right but one secondary value is wrong or unsupported.",
            2: "A headline value is wrong or unsupported.",
            1: "The answer contradicts the executed result or invents its numbers.",
        },
    ),
    "relevance": CriterionDefinition(
        key="relevance",
        label="Relevance",
        weight=0.15,
        definition="The answer addresses the question that was asked, in the analysis shape the plan implies.",
        anchors={
            5: "Directly answers the question with the right analysis shape and no filler.",
            4: "Answers the question; a small amount of unrelated context.",
            3: "Answers part of the question or drifts to an adjacent question.",
            2: "Mostly discusses something other than the question.",
            1: "Does not address the question at all.",
        },
    ),
    "evidence_groundedness": CriterionDefinition(
        key="evidence_groundedness",
        label="Evidence groundedness",
        weight=0.30,
        definition=(
            "Each claim names or is traceable to columns/rows/aggregates of the supplied result. "
            "Interpretation is clearly separated from verified fact, and no causal claim is "
            "presented as proven."
        ),
        anchors={
            5: "Every claim cites traceable evidence; interpretation is labelled as such.",
            4: "Claims are traceable; one claim lacks an explicit citation.",
            3: "Some claims are traceable, others are unanchored.",
            2: "Claims float free of the result or cite columns that do not exist.",
            1: "Invents evidence or states a causal conclusion as fact.",
        },
    ),
    "completeness": CriterionDefinition(
        key="completeness",
        label="Completeness",
        weight=0.10,
        definition=(
            "The answer covers what a reference answer covers: the same headline finding and the "
            "material comparisons or caveats it implies."
        ),
        anchors={
            5: "Covers the reference answer's findings and caveats.",
            4: "Covers the headline finding; one minor omission.",
            3: "Covers part of the expected finding.",
            2: "Misses the main finding the reference states.",
            1: "Omits the substance of the reference answer.",
        },
        requires_reference=True,
    ),
    "clarity": CriterionDefinition(
        key="clarity",
        label="Clarity",
        weight=0.10,
        definition="The answer is readable, ordered and concise, without hedging noise or repeated disclaimers.",
        anchors={
            5: "Clear, well-ordered, concise.",
            4: "Clear with minor verbosity.",
            3: "Understandable but wordy or loosely ordered.",
            2: "Hard to follow.",
            1: "Unreadable or self-contradictory.",
        },
    ),
}

WEIGHTS: dict[Criterion, float] = {
    key: definition.weight for key, definition in CRITERIA_DEFINITIONS.items()
}

# A pass needs strong factual and evidence scores, a solid weighted average,
# and no criterion scored at the bottom of the scale.
PASS_MIN_CORE_SCORE = 4
PASS_MIN_WEIGHTED_SCORE = 3.8
PASS_MIN_ANY_SCORE = 2


def weighted_score(scores: dict[str, int | None]) -> float | None:
    """Weighted mean over the criteria that actually have a score.

    Unscored criteria (completeness without a reference) are dropped and the
    remaining weights renormalised, so a missing reference cannot silently
    lower the score.
    """
    total_weight = 0.0
    total = 0.0
    for key in CRITERIA:
        value = scores.get(key)
        if value is None:
            continue
        weight = WEIGHTS[key]
        total += value * weight
        total_weight += weight
    if total_weight == 0:
        return None
    return round(total / total_weight, 2)


def meets_pass_threshold(scores: dict[str, int | None]) -> bool:
    """Structural pass test on scores only; the service may still downgrade."""
    factual = scores.get("factual_accuracy")
    grounded = scores.get("evidence_groundedness")
    if factual is None or grounded is None:
        return False
    if factual < PASS_MIN_CORE_SCORE or grounded < PASS_MIN_CORE_SCORE:
        return False
    scored = [value for value in scores.values() if value is not None]
    if any(value < PASS_MIN_ANY_SCORE for value in scored):
        return False
    overall = weighted_score(scores)
    return overall is not None and overall >= PASS_MIN_WEIGHTED_SCORE


def rubric_text() -> str:
    """The rubric as prompt text, generated from the same definitions used in code."""
    lines = [f"Rubric version: {RUBRIC_VERSION}", ""]
    for key in CRITERIA:
        definition = CRITERIA_DEFINITIONS[key]
        suffix = " (requires a reference answer; otherwise report it as unscored)" if definition.requires_reference else ""
        lines.append(f"{definition.label} (weight {definition.weight:.2f}){suffix}")
        lines.append(f"  Definition: {definition.definition}")
        for score in (5, 4, 3, 2, 1):
            lines.append(f"  {score}: {definition.anchors[score]}")
        lines.append("")
    return "\n".join(lines).strip()


def thresholds_text() -> str:
    return (
        f"Auto-pass requires factual accuracy >= {PASS_MIN_CORE_SCORE}, evidence groundedness >= "
        f"{PASS_MIN_CORE_SCORE}, every scored criterion >= {PASS_MIN_ANY_SCORE}, and a weighted "
        f"score >= {PASS_MIN_WEIGHTED_SCORE}. Anything else is needs_review or fail."
    )


__all__ = [
    "CRITERIA",
    "CRITERIA_DEFINITIONS",
    "Criterion",
    "CriterionDefinition",
    "PASS_MIN_ANY_SCORE",
    "PASS_MIN_CORE_SCORE",
    "PASS_MIN_WEIGHTED_SCORE",
    "RUBRIC_VERSION",
    "WEIGHTS",
    "meets_pass_threshold",
    "rubric_text",
    "thresholds_text",
    "weighted_score",
]
