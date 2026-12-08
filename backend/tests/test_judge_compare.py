"""Tests for the offline human-vs-judge comparison.

No database, no provider calls: artifacts and human rows are built in memory.
"""

from __future__ import annotations

import datetime
import uuid

import pytest

from app.evaluation.judge.compare import (
    HumanReviewPair,
    cohens_kappa,
    compute_comparison,
    normalize_human_rows,
)
from app.evaluation.judge.schemas import JudgeArtifact, JudgeCaseEntry, JudgeResult


def _result(
    case_id: str,
    verdict: str,
    *,
    weighted_score: float | None = None,
    analysis_id: str | None = None,
) -> JudgeResult:
    return JudgeResult(
        case_id=case_id,
        verdict=verdict,  # type: ignore[arg-type]
        weighted_score=weighted_score,
        analysis_id=analysis_id,
        judged_at=datetime.datetime.now(datetime.timezone.utc),
    )


def _artifact(*entries: tuple[str, str | None, JudgeResult | None]) -> JudgeArtifact:
    return JudgeArtifact(
        run_id=uuid.uuid4(),
        generated_at=datetime.datetime.now(datetime.timezone.utc),
        cases=[
            JudgeCaseEntry(case_id=case_id, analysis_id=analysis_id, result=result)
            for case_id, analysis_id, result in entries
        ],
    )


def _human(analysis_id: str, correctness: str, rating: int | None = None) -> dict:
    return {
        "analysis_id": analysis_id,
        "correctness": correctness,
        "quality_rating": rating,
    }


# ------------------------------------------------------------------ kappa

def test_kappa_is_undefined_without_enough_or_varying_pairs():
    assert cohens_kappa([]) is None
    assert cohens_kappa([(True, True)]) is None
    # Both raters used one category throughout: chance agreement is 1.
    assert cohens_kappa([(True, True), (True, True)]) is None


def test_kappa_is_one_for_perfect_disagreement_free_split():
    assert cohens_kappa([(True, True), (False, False)]) == pytest.approx(1.0)


def test_kappa_matches_the_standard_formula():
    pairs = [(True, True), (True, True), (False, False), (True, False)]
    # po = 0.75, pe = 0.5 -> kappa = 0.5
    assert cohens_kappa(pairs) == pytest.approx(0.5)


# ------------------------------------------------------------ normalisation

def test_normalize_human_rows_stringifies_ids_and_ignores_extra_fields():
    analysis_id = uuid.uuid4()
    pairs = normalize_human_rows(
        [{"analysis_id": analysis_id, "correctness": "Correct", "quality_rating": 4, "id": "x"}]
    )
    assert pairs[0].analysis_id == str(analysis_id)
    assert pairs[0].correctness == "correct"
    assert pairs[0].quality_rating == 4


def test_normalize_human_rows_rejects_unknown_correctness_and_bad_ratings():
    with pytest.raises(Exception):
        normalize_human_rows([{"analysis_id": "a", "correctness": "mostly_fine"}])
    with pytest.raises(Exception):
        normalize_human_rows([{"analysis_id": "a", "correctness": "correct", "quality_rating": 6}])
    with pytest.raises(Exception):
        normalize_human_rows([{"analysis_id": "", "correctness": "correct"}])


# ------------------------------------------------------------- agreement

def test_agreement_and_kappa_on_mixed_pairs():
    artifact = _artifact(
        ("c1", "a1", _result("c1", "pass")),
        ("c2", "a2", _result("c2", "pass")),
        ("c3", "a3", _result("c3", "fail")),
        ("c4", "a4", _result("c4", "pass")),
    )
    human = [
        _human("a1", "correct"),
        _human("a2", "correct"),
        _human("a3", "incorrect"),
        _human("a4", "incorrect"),
    ]

    comparison = compute_comparison(artifact, human)

    assert comparison["counts"]["matched"] == 4
    assert comparison["agreement"]["pairs"] == 4
    assert comparison["agreement"]["agreements"] == 3
    assert comparison["agreement"]["rate"] == pytest.approx(0.75)
    assert comparison["agreement"]["kappa"] == pytest.approx(0.5)
    assert comparison["agreement"]["missed_errors"] == 1
    assert comparison["agreement"]["false_alarms"] == 0


def test_missed_errors_and_false_alarms_are_separated():
    artifact = _artifact(
        ("c1", "a1", _result("c1", "pass")),
        ("c2", "a2", _result("c2", "needs_review")),
        ("c3", "a3", _result("c3", "fail")),
        ("c4", "a4", _result("c4", "pass")),
    )
    human = [
        _human("a1", "incorrect"),
        _human("a2", "correct"),
        _human("a3", "partially_correct"),
        _human("a4", "correct"),
    ]

    comparison = compute_comparison(artifact, human)
    agreement = comparison["agreement"]

    assert agreement["missed_errors"] == 1
    assert agreement["missed_errors_incorrect_only"] == 1
    assert agreement["false_alarms"] == 1
    assert agreement["confusion"] == {
        "judge_pass_human_correct": 1,
        "judge_pass_human_not_correct": 1,
        "judge_not_pass_human_correct": 1,
        "judge_not_pass_human_not_correct": 1,
    }
    # partially_correct vs fail still counts as agreement.
    assert agreement["agreements"] == 2


# -------------------------------------------------------------- exclusions

def test_cannot_determine_is_excluded_from_agreement_and_quality():
    artifact = _artifact(
        ("c1", "a1", _result("c1", "pass", weighted_score=5.0)),
        ("c2", "a2", _result("c2", "pass", weighted_score=5.0)),
    )
    human = [
        _human("a1", "cannot_determine", rating=1),
        _human("a2", "correct", rating=4),
    ]

    comparison = compute_comparison(artifact, human)

    assert comparison["counts"]["matched"] == 2
    assert comparison["counts"]["excluded_cannot_determine"] == 1
    assert comparison["agreement"]["pairs"] == 1
    assert comparison["quality"]["pairs"] == 1
    assert comparison["quality"]["mean_absolute_error"] == pytest.approx(1.0)


def test_unscored_skipped_and_golden_cases_are_never_compared():
    artifact = _artifact(
        ("c1", "a1", _result("c1", "unscored")),
        ("c2", "a2", None),
        ("c_golden", None, _result("c_golden", "pass")),
        ("c3", "a3", _result("c3", "pass")),
    )
    human = [
        _human("a1", "correct"),
        _human("a2", "correct"),
        _human("a3", "correct"),
        _human(str(uuid.uuid4()), "incorrect"),
    ]

    comparison = compute_comparison(artifact, human)

    counts = comparison["counts"]
    assert counts["judge_cases_unscored"] == 1
    assert counts["judge_cases_skipped"] == 1
    assert counts["judge_cases_without_analysis_id"] == 1
    assert counts["matched"] == 1
    assert counts["unmatched_human"] == 3
    assert comparison["agreement"]["pairs"] == 1


def test_duplicate_human_rows_for_one_analysis_keep_the_first():
    artifact = _artifact(("c1", "a1", _result("c1", "pass")))
    human = [
        _human("a1", "correct", rating=5),
        _human("a1", "incorrect", rating=1),
    ]

    comparison = compute_comparison(artifact, human)

    assert comparison["counts"]["duplicate_human_rows_ignored"] == 1
    assert comparison["counts"]["matched"] == 1
    assert comparison["agreement"]["missed_errors"] == 0


# ----------------------------------------------------------------- quality

def test_mean_absolute_error_and_score_bias():
    artifact = _artifact(
        ("c1", "a1", _result("c1", "pass", weighted_score=5.0)),
        ("c2", "a2", _result("c2", "needs_review", weighted_score=3.0)),
        ("c3", "a3", _result("c3", "fail", weighted_score=2.0)),
        ("c4", "a4", _result("c4", "pass", weighted_score=None)),
    )
    human = [
        _human("a1", "correct", rating=4),
        _human("a2", "partially_correct", rating=3),
        _human("a3", "incorrect", rating=4),
        _human("a4", "correct", rating=5),
    ]

    quality = compute_comparison(artifact, human)["quality"]

    assert quality["pairs"] == 3
    # |5-4| + |3-3| + |2-4| = 3 over 3 pairs
    assert quality["mean_absolute_error"] == pytest.approx(1.0)
    # (1 + 0 - 2) / 3
    assert quality["score_bias"] == pytest.approx(-1 / 3, abs=1e-4)


def test_quality_is_none_when_no_pair_has_both_scores():
    artifact = _artifact(("c1", "a1", _result("c1", "pass")))
    human = [_human("a1", "correct")]

    quality = compute_comparison(artifact, human)["quality"]

    assert quality["pairs"] == 0
    assert quality["mean_absolute_error"] is None
    assert quality["score_bias"] is None


def test_human_review_pair_accepts_model_instances():
    pair = HumanReviewPair(analysis_id="a1", correctness="correct", quality_rating=5)
    artifact = _artifact(("c1", "a1", _result("c1", "pass", weighted_score=5.0)))

    comparison = compute_comparison(artifact, [pair])

    assert comparison["agreement"]["rate"] == pytest.approx(1.0)
