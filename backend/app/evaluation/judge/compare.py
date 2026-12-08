"""Offline comparison between human evaluations and a judge artifact.

This module is deliberately offline and read-only: it takes a saved
``JudgeArtifact`` plus human evaluation rows and returns aggregate metrics. It
never writes to the database and never mutates an analysis or an artifact.

Joining is only possible where both sides carry the *same real* analysis id.
Golden/scripted judge cases have no ``analysis_id`` and are therefore never
compared -- fabricating a link between a golden case and a production analysis
would make the numbers meaningless.

Exclusions, applied before any metric is computed:

* judge entries that were skipped (no result) or left ``unscored``;
* human evaluations with ``cannot_determine`` correctness, which carry no
  ground truth to agree or disagree with;
* rows from either side whose ``analysis_id`` has no partner.

Quality metrics (MAE, score bias) additionally require a judge weighted score
and a human quality rating on the same pair.
"""

from __future__ import annotations

from typing import Iterable, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.evaluation.judge.schemas import JudgeArtifact, JudgeCaseEntry, JudgeResult

HumanCorrectness = Literal["correct", "partially_correct", "incorrect", "cannot_determine"]
JudgedCorrectness = Literal["correct", "partially_correct", "incorrect"]

_CORRECTNESS_VALUES: tuple[str, ...] = (
    "correct",
    "partially_correct",
    "incorrect",
    "cannot_determine",
)


class HumanReviewPair(BaseModel):
    """The minimum a human evaluation must expose to be comparable."""

    model_config = ConfigDict(extra="ignore")

    analysis_id: str
    correctness: HumanCorrectness
    quality_rating: int | None = Field(default=None, ge=1, le=5)

    @field_validator("analysis_id", mode="before")
    @classmethod
    def _stringify_analysis_id(cls, value: object) -> str:
        if value is None or value == "":
            raise ValueError("analysis_id is required to compare a human evaluation")
        return str(value)

    @field_validator("correctness", mode="before")
    @classmethod
    def _normalise_correctness(cls, value: object) -> str:
        text = str(value).strip().lower()
        if text not in _CORRECTNESS_VALUES:
            raise ValueError(
                f"unsupported correctness {value!r}; expected one of {_CORRECTNESS_VALUES}"
            )
        return text


def normalize_human_rows(rows: Iterable[HumanReviewPair | dict]) -> list[HumanReviewPair]:
    """Coerce raw rows (dicts, ORM-shaped mappings) into comparison pairs."""

    pairs: list[HumanReviewPair] = []
    for row in rows:
        if isinstance(row, HumanReviewPair):
            pairs.append(row)
        else:
            pairs.append(HumanReviewPair.model_validate(row))
    return pairs


def cohens_kappa(outcomes: Iterable[tuple[bool, bool]]) -> float | None:
    """Nominal Cohen's kappa for two binary raters.

    ``None`` when kappa is undefined: fewer than two pairs, or both raters used
    a single category for every pair (chance agreement is 1, so the statistic
    has no denominator).
    """

    pairs = list(outcomes)
    total = len(pairs)
    if total < 2:
        return None
    agreements = sum(1 for judge, human in pairs if judge == human)
    observed = agreements / total
    judge_positive = sum(1 for judge, _ in pairs if judge) / total
    human_positive = sum(1 for _, human in pairs if human) / total
    expected = judge_positive * human_positive + (1 - judge_positive) * (1 - human_positive)
    if expected >= 1.0:
        return None
    return (observed - expected) / (1 - expected)


def _judge_says_correct(result: JudgeResult) -> bool:
    return result.verdict == "pass"


def _matched_pairs(
    artifact: JudgeArtifact, pairs: list[HumanReviewPair]
) -> tuple[list[tuple[JudgeCaseEntry, JudgeResult, HumanReviewPair]], dict[str, int]]:
    by_analysis: dict[str, HumanReviewPair] = {}
    duplicates = 0
    for pair in pairs:
        if pair.analysis_id in by_analysis:
            duplicates += 1
            continue
        by_analysis[pair.analysis_id] = pair

    matched: list[tuple[JudgeCaseEntry, JudgeResult, HumanReviewPair]] = []
    skipped = 0
    unscored = 0
    without_analysis_id = 0
    matched_analyses: set[str] = set()
    for entry in artifact.cases:
        if entry.analysis_id is None:
            without_analysis_id += 1
            continue
        result = entry.result
        if result is None:
            skipped += 1
            continue
        if result.verdict == "unscored":
            unscored += 1
            continue
        human = by_analysis.get(entry.analysis_id)
        if human is None:
            continue
        matched.append((entry, result, human))
        matched_analyses.add(entry.analysis_id)

    unmatched_human = sum(1 for key in by_analysis if key not in matched_analyses)
    counts = {
        "human_rows": len(pairs),
        "duplicate_human_rows_ignored": duplicates,
        "judge_cases": len(artifact.cases),
        "judge_cases_without_analysis_id": without_analysis_id,
        "judge_cases_skipped": skipped,
        "judge_cases_unscored": unscored,
        "matched": len(matched),
        "unmatched_human": unmatched_human,
    }
    return matched, counts


def compute_comparison(
    artifact: JudgeArtifact, human_rows: Iterable[HumanReviewPair | dict]
) -> dict:
    """Aggregate agreement and calibration metrics for one judge artifact."""

    pairs = normalize_human_rows(human_rows)
    matched, counts = _matched_pairs(artifact, pairs)

    comparable = [item for item in matched if item[2].correctness != "cannot_determine"]
    excluded_cannot_determine = len(matched) - len(comparable)
    counts["excluded_cannot_determine"] = excluded_cannot_determine

    outcomes: list[tuple[bool, bool]] = []
    judge_pass_human_correct = 0
    judge_pass_human_not_correct = 0
    judge_not_pass_human_correct = 0
    judge_not_pass_human_not_correct = 0
    missed_errors = 0
    missed_errors_incorrect_only = 0
    false_alarms = 0
    for _, result, human in comparable:
        judge_correct = _judge_says_correct(result)
        human_correct = human.correctness == "correct"
        outcomes.append((judge_correct, human_correct))
        if judge_correct and human_correct:
            judge_pass_human_correct += 1
        elif judge_correct and not human_correct:
            judge_pass_human_not_correct += 1
            missed_errors += 1
            if human.correctness == "incorrect":
                missed_errors_incorrect_only += 1
        elif not judge_correct and human_correct:
            judge_not_pass_human_correct += 1
            false_alarms += 1
        else:
            judge_not_pass_human_not_correct += 1

    total = len(outcomes)
    agreements = judge_pass_human_correct + judge_not_pass_human_not_correct
    counts["comparable"] = total
    agreement = {
        "pairs": total,
        "agreements": agreements,
        "rate": round(agreements / total, 4) if total else None,
        "kappa": (
            round(kappa, 4)
            if (kappa := cohens_kappa(outcomes)) is not None
            else None
        ),
        "confusion": {
            "judge_pass_human_correct": judge_pass_human_correct,
            "judge_pass_human_not_correct": judge_pass_human_not_correct,
            "judge_not_pass_human_correct": judge_not_pass_human_correct,
            "judge_not_pass_human_not_correct": judge_not_pass_human_not_correct,
        },
        "missed_errors": missed_errors,
        "missed_errors_incorrect_only": missed_errors_incorrect_only,
        "false_alarms": false_alarms,
    }

    differences: list[float] = []
    for _, result, human in comparable:
        if result.weighted_score is None or human.quality_rating is None:
            continue
        differences.append(float(result.weighted_score) - float(human.quality_rating))
    quality = {
        "pairs": len(differences),
        "mean_absolute_error": (
            round(sum(abs(value) for value in differences) / len(differences), 4)
            if differences
            else None
        ),
        # Positive bias means the judge is more generous than the reviewer.
        "score_bias": (
            round(sum(differences) / len(differences), 4) if differences else None
        ),
    }

    return {
        "artifact_run_id": str(artifact.run_id) if artifact.run_id else None,
        "artifact_rubric_version": artifact.rubric_version,
        "judge_model": artifact.judge_model,
        "judge_provider": artifact.judge_provider,
        "counts": counts,
        "agreement": agreement,
        "quality": quality,
    }


__all__ = [
    "HumanCorrectness",
    "HumanReviewPair",
    "cohens_kappa",
    "compute_comparison",
    "normalize_human_rows",
]
