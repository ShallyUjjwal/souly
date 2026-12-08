"""Judge artifacts: a JSON file per run, never a database row.

Artifacts hold judge output only. They deliberately contain no programmatic
check results, so the two evaluation layers cannot be confused for one another.
An existing artifact is never overwritten unless the caller asks explicitly.
"""

from __future__ import annotations

import datetime
import json
import uuid
from collections import Counter
from pathlib import Path
from typing import Iterable

from app.evaluation.judge.rubric import RUBRIC_VERSION
from app.evaluation.judge.runner import JudgeCaseOutcome
from app.evaluation.judge.schemas import JudgeArtifact, JudgeCaseEntry, JudgeResult

_CRITERIA = (
    "factual_accuracy",
    "relevance",
    "evidence_groundedness",
    "completeness",
    "clarity",
)


def summarize(results: Iterable[JudgeResult], *, skipped: int, total: int) -> dict:
    results = list(results)
    scored = [result for result in results if result.verdict != "unscored"]
    verdicts = Counter(result.verdict for result in results)
    means: dict[str, float | None] = {}
    scored_counts: dict[str, int] = {}
    for criterion in _CRITERIA:
        values = [
            value
            for result in scored
            if (value := getattr(result.scores, criterion)) is not None
        ]
        means[criterion] = round(sum(values) / len(values), 2) if values else None
        scored_counts[criterion] = len(values)
    weighted = [result.weighted_score for result in scored if result.weighted_score is not None]
    return {
        "cases": total,
        "judged": len(results),
        "scored": len(scored),
        "unscored": verdicts.get("unscored", 0),
        "skipped": skipped,
        "verdicts": {verdict: verdicts.get(verdict, 0) for verdict in ("pass", "needs_review", "fail", "unscored")},
        "mean_scores": means,
        "scored_counts": scored_counts,
        "mean_weighted_score": round(sum(weighted) / len(weighted), 2) if weighted else None,
        "unsupported_claims": sum(result.unsupported_claims for result in results),
        "answers_with_unsupported_claims": sum(1 for result in results if result.unsupported_claims),
        "error_codes": dict(Counter(result.error_code for result in results if result.error_code)),
        "completeness_unscored": sum(
            1 for result in scored if "no_reference_answer" in result.insufficient_evidence
        ),
    }


def build_artifact(
    outcomes: Iterable[JudgeCaseOutcome],
    *,
    provider: str | None = None,
    model: str | None = None,
    scripted: bool = False,
    dataset: str | None = None,
    run_id: uuid.UUID | None = None,
) -> JudgeArtifact:
    entries: list[JudgeCaseEntry] = []
    results: list[JudgeResult] = []
    skipped = 0
    for outcome in outcomes:
        if outcome.result is None:
            skipped += 1
        else:
            results.append(outcome.result)
        entries.append(
            JudgeCaseEntry(
                case_id=outcome.case_id,
                suite=outcome.suite,
                pipeline_status=outcome.pipeline_status,
                skipped_reason=outcome.skipped_reason,
                result=outcome.result,
                analysis_id=outcome.analysis_id,
                run_id=run_id,
            )
        )
    return JudgeArtifact(
        run_id=run_id if run_id is not None else uuid.uuid4(),
        rubric_version=RUBRIC_VERSION,
        generated_at=datetime.datetime.now(datetime.timezone.utc),
        judge_provider=provider,
        judge_model=model,
        scripted=scripted,
        dataset=dataset,
        cases=entries,
        summary=summarize(results, skipped=skipped, total=len(entries)),
    )


def write_artifact(path: str | Path, artifact: JudgeArtifact, *, overwrite: bool = False) -> Path:
    destination = Path(path)
    if destination.exists() and not overwrite:
        raise FileExistsError(
            f"Refusing to overwrite existing judge artifact '{destination}'. "
            "Choose a new path or pass --overwrite-artifact."
        )
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(artifact.model_dump(mode="json"), indent=2) + "\n",
        encoding="utf-8",
    )
    return destination


__all__ = ["build_artifact", "summarize", "write_artifact"]
