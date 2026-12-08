"""Tests for the advisory LLM-as-a-Judge.

Everything here is offline: the judge is driven by ``ScriptedJudgeProvider`` and
the analysis pipeline by ``ScriptedProvider``. The single DB-backed test reuses
the repository's isolated ``souly_test`` database and only asserts the judge's
eligibility path, never a model call.
"""

from __future__ import annotations

import asyncio
import json

import pytest

from app.ai.provider import (
    AIConfigurationError,
    AIProviderError,
    AIRateLimitError,
    AIResponseError,
    AITimeoutError,
)
from app.evaluation.checks import Observation
from app.evaluation.judge import (
    AIJudgeClaim,
    AIJudgeResponse,
    JudgeCaseOutcome,
    JudgeRunner,
    JudgeService,
    ScriptedJudgeProvider,
    UnscriptedJudgeCall,
    build_artifact,
    summarize,
    write_artifact,
)
from app.evaluation.judge.rubric import RUBRIC_VERSION, meets_pass_threshold, weighted_score
from app.evaluation.judge.safeguards import audit_judge_response, classify_text
from app.schemas.analysis_result import AnalysisResult, ResultColumn


# ----------------------------------------------------------------- helpers


def make_result(*, truncated: bool = False, value: float = 80650.0) -> AnalysisResult:
    return AnalysisResult(
        columns=[
            ResultColumn(name="region", type="text"),
            ResultColumn(name="total_revenue", type="numeric"),
        ],
        rows=[{"region": "EMEA", "total_revenue": value}],
        row_count=1,
        truncated=truncated,
    )


def make_response(**overrides) -> AIJudgeResponse:
    payload = dict(
        verdict="pass",
        factual_accuracy=5,
        relevance=5,
        evidence_groundedness=5,
        completeness=None,
        clarity=5,
        rationale={},
        claims=[AIJudgeClaim(text="EMEA total revenue was 80650", supported=True, evidence="total_revenue")],
        unsupported_claims=0,
        confidence=0.8,
    )
    payload.update(overrides)
    return AIJudgeResponse(**payload)


def judge(case_id: str, response: AIJudgeResponse, *, texts=None, reference=None, truncated=False):
    return asyncio.run(
        JudgeService(ScriptedJudgeProvider(default=response)).evaluate(
            case_id=case_id,
            question="What was total revenue for EMEA?",
            result=make_result(truncated=truncated),
            insights={"summary": "EMEA total revenue was 80650."},
            sql="SELECT region, SUM(revenue) FROM t GROUP BY region",
            analysis_type="comparison",
            reference_answer=reference,
            answer_texts=texts,
        )
    )


# ------------------------------------------------------------- schema/rubric


def test_schema_rejects_out_of_range_scores():
    with pytest.raises(Exception):
        make_response(factual_accuracy=0)
    with pytest.raises(Exception):
        make_response(clarity=6)
    with pytest.raises(Exception):
        make_response(confidence=1.5)
    with pytest.raises(Exception):
        AIJudgeResponse(verdict="pass", factual_accuracy=5, relevance=5, clarity=5)


def test_schema_defaults_and_rubric_version():
    response = make_response()
    assert response.rubric_version == RUBRIC_VERSION
    assert response.unsupported_claims == 0


def test_weighted_score_renormalises_missing_completeness():
    with_completeness = weighted_score(
        {
            "factual_accuracy": 5,
            "relevance": 5,
            "evidence_groundedness": 5,
            "completeness": 5,
            "clarity": 5,
        }
    )
    without = weighted_score(
        {
            "factual_accuracy": 5,
            "relevance": 5,
            "evidence_groundedness": 5,
            "completeness": None,
            "clarity": 5,
        }
    )
    assert with_completeness == 5.0
    assert without == 5.0
    lowered = weighted_score(
        {
            "factual_accuracy": 5,
            "relevance": 5,
            "evidence_groundedness": 5,
            "completeness": 1,
            "clarity": 5,
        }
    )
    assert lowered is not None and lowered < 5.0
    assert weighted_score({"factual_accuracy": None, "completeness": None}) is None


def test_pass_threshold_requires_strong_core_scores():
    assert meets_pass_threshold(
        {
            "factual_accuracy": 5,
            "relevance": 4,
            "evidence_groundedness": 5,
            "completeness": None,
            "clarity": 4,
        }
    )
    assert not meets_pass_threshold(
        {
            "factual_accuracy": 3,
            "relevance": 5,
            "evidence_groundedness": 5,
            "completeness": None,
            "clarity": 5,
        }
    )
    assert not meets_pass_threshold(
        {
            "factual_accuracy": 5,
            "relevance": 1,
            "evidence_groundedness": 5,
            "completeness": None,
            "clarity": 5,
        }
    )


# ------------------------------------------------------- deterministic layer


def test_classify_text_ignores_number_free_text_and_rejects_invented_numbers():
    assert classify_text("Revenue grew in EMEA", [80650.0]) == "no_numbers"
    assert classify_text("Revenue was 80,650", [80650.0]) == "supported"
    assert classify_text("Revenue was 999,999", [80650.0]) == "unsupported"


def test_pass_verdict_when_every_claim_is_verified():
    result = judge("sales.001", make_response())
    assert result.verdict == "pass"
    assert result.weighted_score == 5.0
    assert result.unsupported_claims == 0
    # The only note is the informational “no reference answer” cap, not a penalty.
    assert result.caps_applied == ["completeness_unscored_no_reference"]


def test_unsupported_judge_claim_forces_fail_and_caps_scores():
    response = make_response(
        claims=[AIJudgeClaim(text="EMEA total revenue was 999999", supported=True, evidence="total_revenue")]
    )
    result = judge("sales.002", response, texts=["EMEA total revenue was 999999"])
    assert result.verdict == "fail"
    assert result.deterministic_unsupported_claims == 1
    assert result.unsupported_claims >= 1
    assert result.scores.factual_accuracy <= 3
    assert result.scores.evidence_groundedness <= 2
    assert "deterministic_unsupported_claim" in result.caps_applied


def test_judge_cannot_hide_an_unsupported_number_by_omitting_claims():
    response = make_response(claims=[], verdict="pass")
    result = judge("sales.003", response, texts=["EMEA total revenue was 999999"])
    assert result.verdict == "fail"
    assert result.deterministic_unsupported_claims == 1
    assert result.unsupported_claims >= 1
    assert "no_claims_cited" in result.caps_applied


def test_judge_reported_count_is_kept_but_never_trusted():
    response = make_response(
        claims=[AIJudgeClaim(text="Revenue was 999999", supported=True)],
        unsupported_claims=0,
    )
    result = judge("sales.004", response, texts=["Revenue was 999999"])
    assert result.judge_reported_unsupported == 0
    assert result.unsupported_claims == 1
    assert result.verdict == "fail"


def test_judge_insufficient_evidence_verdict_never_becomes_pass():
    result = judge("sales.005b", make_response(verdict="insufficient_evidence"))
    assert result.verdict == "needs_review"
    assert result.judge_verdict == "insufficient_evidence"


def test_truncated_result_caps_scores_and_requires_review():
    result = judge("sales.005", make_response(), truncated=True)
    assert result.verdict == "needs_review"
    assert result.scores.factual_accuracy <= 3
    assert result.scores.evidence_groundedness <= 3
    assert "result_truncated" in result.caps_applied


def test_missing_reference_marks_completeness_unscored():
    result = judge("sales.006", make_response(completeness=5))
    assert result.scores.completeness is None
    assert "no_reference_answer" in result.insufficient_evidence
    assert result.verdict == "pass"


def test_reference_allows_completeness_to_count():
    result = judge(
        "sales.007",
        make_response(completeness=5),
        reference="EMEA total revenue was 80650.",
    )
    assert result.scores.completeness == 5
    assert "no_reference_answer" not in result.insufficient_evidence


def test_low_factual_score_fails_even_with_good_grounding():
    result = judge("sales.008", make_response(factual_accuracy=2))
    assert result.verdict == "fail"


def test_audit_is_pure_and_reports_caps_without_provider():
    audit = audit_judge_response(
        make_response(factual_accuracy=2),
        answer_texts=["EMEA total revenue was 80650"],
        result=make_result(),
        reference_available=False,
    )
    assert audit.verdict == "fail"
    assert audit.scores.completeness is None


# -------------------------------------------------------- provider handling


def _unscored(exc: Exception):
    return asyncio.run(
        JudgeService(ScriptedJudgeProvider(default=exc)).evaluate(
            case_id="sales.009",
            question="What was total revenue?",
            result=make_result(),
            insights={"summary": "EMEA total revenue was 80650."},
        )
    )


def test_malformed_judge_response_is_unscored():
    result = _unscored(AIResponseError("judge returned invalid JSON"))
    assert result.verdict == "unscored"
    assert result.error_code == "AI_INVALID_RESPONSE"
    assert result.scores.factual_accuracy is None
    assert result.weighted_score is None


@pytest.mark.parametrize(
    ("exc", "code"),
    [
        (AIProviderError("upstream 502"), "AI_PROVIDER_ERROR"),
        (AITimeoutError("timed out"), "AI_TIMEOUT"),
        (AIRateLimitError("429"), "AI_RATE_LIMITED"),
        (AIConfigurationError("no key"), "AI_NOT_CONFIGURED"),
        (RuntimeError("boom"), "JUDGE_ERROR"),
    ],
)
def test_provider_failures_are_unscored_with_codes(exc, code):
    result = _unscored(exc)
    assert result.verdict == "unscored"
    assert result.error_code == code
    assert result.judge_verdict is None
    assert result.confidence is None


def test_scripted_provider_is_keyed_by_case_and_records_calls():
    provider = ScriptedJudgeProvider(
        {"sales.010": make_response()},
        default=AIJudgeResponse(
            verdict="needs_review",
            factual_accuracy=3,
            relevance=3,
            evidence_groundedness=3,
            clarity=3,
            confidence=0.1,
        ),
    )
    service = JudgeService(provider)
    asyncio.run(
        service.evaluate(
            case_id="sales.010",
            question="q",
            result=make_result(),
            insights={"summary": "EMEA total revenue was 80650."},
        )
    )
    assert provider.calls == ["sales.010"]


def test_unscripted_judge_call_raises():
    with pytest.raises(UnscriptedJudgeCall):
        asyncio.run(
            ScriptedJudgeProvider().generate_structured_output(
                system_prompt="s",
                user_prompt="CASE: unknown.case\n",
                response_model=AIJudgeResponse,
            )
        )


# ------------------------------------------------------------- runner/artifact


def _observation(**overrides) -> Observation:
    payload = dict(
        status="completed",
        generated_sql="SELECT 1",
        validated=True,
        normalized_sql="SELECT 1",
        executed=True,
        result=make_result(),
        insights={"summary": "EMEA total revenue was 80650."},
        analysis_type="comparison",
    )
    payload.update(overrides)
    return Observation(**payload)


class _Case:
    case_id = "sales.011"
    domain = "sales"
    question = "What was total revenue for EMEA?"
    reference_answer = None


def test_runner_skips_ineligible_cases():
    runner = JudgeRunner(JudgeService(ScriptedJudgeProvider(default=make_response())))

    blocked = asyncio.run(runner.judge_case(_Case(), _observation(status="validation_failed")))
    assert blocked.result is None
    assert blocked.skipped_reason == "pipeline_status:validation_failed"

    no_result = asyncio.run(runner.judge_case(_Case(), _observation(result=None)))
    assert no_result.skipped_reason == "no_result"

    no_answer = asyncio.run(runner.judge_case(_Case(), _observation(insights={"summary": ""})))
    assert no_answer.skipped_reason == "no_generated_answer"


def test_runner_judges_an_eligible_case():
    runner = JudgeRunner(JudgeService(ScriptedJudgeProvider(default=make_response())))
    outcome = asyncio.run(runner.judge_case(_Case(), _observation()))
    assert outcome.judged
    assert outcome.result is not None
    assert outcome.result.verdict == "pass"


def test_artifact_contains_judge_only_fields_and_refuses_overwrite(tmp_path):
    outcomes = [
        JudgeCaseOutcome(
            case_id="sales.012",
            suite="sales",
            pipeline_status="completed",
            result=judge("sales.012", make_response()),
        ),
        JudgeCaseOutcome(
            case_id="adv.001",
            suite="adversarial",
            pipeline_status="validation_failed",
            skipped_reason="pipeline_status:validation_failed",
        ),
    ]
    artifact = build_artifact(outcomes, provider="scripted", model=None, scripted=True, dataset="souly_eval")
    assert artifact.rubric_version == RUBRIC_VERSION
    assert artifact.summary["cases"] == 2
    assert artifact.summary["judged"] == 1
    assert artifact.summary["skipped"] == 1
    assert artifact.summary["verdicts"]["pass"] == 1

    path = write_artifact(tmp_path / "judge.json", artifact)
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["kind"] == "llm_judge"
    assert payload["cases"][0]["result"]["verdict"] == "pass"
    assert "checks" not in json.dumps(payload)
    assert payload["summary"]["unsupported_claims"] == 0

    with pytest.raises(FileExistsError):
        write_artifact(path, artifact)
    write_artifact(path, artifact, overwrite=True)


def test_cli_judge_command_writes_artifact_without_a_database(monkeypatch, tmp_path, capsys):
    import argparse

    from app.evaluation import cli
    from app.evaluation.cases import load_suites
    from app.evaluation.runner import CaseOutcome

    case = load_suites()[0]
    outcome = CaseOutcome(
        case=case,
        observation=_observation(),
        checks=[],
        passed=True,
    )

    class _FakeRunner:
        def __init__(self, *args, **kwargs):
            pass

        async def run(self, cases):
            return [outcome for _ in cases]

    monkeypatch.setattr("app.evaluation.runner.EvaluationRunner", _FakeRunner)
    # No database is involved: skip the env bootstrap (which would repoint the
    # whole test session at a `_eval` database) and the fixture registry.
    monkeypatch.setattr("app.evaluation.cli._bootstrap", lambda environment: None)
    monkeypatch.setattr("app.evaluation.fixtures.FixtureRegistry", lambda session: None)

    artifact_path = tmp_path / "judge-run.json"
    namespace = argparse.Namespace(
        suite=None,
        case=None,
        db_url="postgresql://localhost/souly_eval",
        allow_remote_eval=False,
        init_schema=False,
        max_cases=1,
        judge_artifact_out=str(artifact_path),
        overwrite_artifact=False,
        provider="scripted",
        quiet=True,
    )
    assert cli.cmd_judge(namespace) == 0
    payload = json.loads(artifact_path.read_text(encoding="utf-8"))
    assert payload["scripted"] is True
    assert payload["summary"]["judged"] == 1
    assert "LLM-as-a-Judge (advisory" in capsys.readouterr().out


def test_parser_exposes_the_judge_subcommand():
    from app.evaluation.cli import build_parser

    args = build_parser().parse_args(["judge", "--max-cases", "2"])
    assert args.command == "judge"
    assert args.provider == "scripted"
    assert args.max_cases == 2
    assert args.func.__name__ == "cmd_judge"


def test_summarize_counts_unscored_and_error_codes():
    unscored = asyncio.run(
        JudgeService(ScriptedJudgeProvider(default=AIResponseError("bad"))).evaluate(
            case_id="x",
            question="q",
            result=make_result(),
        )
    )
    summary = summarize([unscored], skipped=0, total=1)
    assert summary["unscored"] == 1
    assert summary["scored"] == 0
    assert summary["error_codes"] == {"AI_INVALID_RESPONSE": 1}
    assert summary["mean_weighted_score"] is None


# ------------------------------------------------------------- integration


def test_runner_provider_hook_defaults_to_scripted():
    from types import SimpleNamespace

    from app.evaluation.cases import load_suites
    from app.evaluation.providers import ScriptedProvider
    from app.evaluation.runner import EvaluationRunner

    class _Registry:
        def instance(self, ref):
            return SimpleNamespace(
                datasets={"main": SimpleNamespace(table_name="souly_dataset_x")},
                definition=SimpleNamespace(anchor="main"),
            )

    case = load_suites()[0]
    default_provider, anchor = EvaluationRunner(None, registry=_Registry())._provider_for(case)
    assert isinstance(default_provider, ScriptedProvider)
    assert anchor == "main"

    sentinel = object()
    live_provider, _ = EvaluationRunner(
        None, registry=_Registry(), provider_factory=lambda case: sentinel
    )._provider_for(case)
    assert live_provider is sentinel


def test_judge_runs_alongside_the_programmatic_gate(db_session):
    """The scripted pipeline has no generated insight prose, so cases are
    skipped -- and the programmatic results are untouched either way."""
    from app.evaluation.cases import load_suites
    from app.evaluation.fixtures import FixtureRegistry
    from app.evaluation.metrics import compute_metrics
    from app.evaluation.runner import EvaluationRunner, to_case_results

    cases = [case for case in load_suites() if case.expected_status == "completed"][:2]
    runner = EvaluationRunner(db_session, FixtureRegistry(db_session))
    outcomes = asyncio.run(runner.run(cases))
    metrics = compute_metrics(to_case_results(outcomes))
    assert metrics.total == 2
    assert metrics.failed == 0

    run = asyncio.run(JudgeRunner(JudgeService(ScriptedJudgeProvider(default=make_response()))).judge(outcomes))
    assert len(run.outcomes) == 2
    assert all(outcome.programmatic_passed is True for outcome in run.outcomes)
    assert all(outcome.programmatic_checks > 0 for outcome in run.outcomes)
    assert all(outcome.result is None for outcome in run.outcomes)
    assert all(outcome.skipped_reason == "no_generated_answer" for outcome in run.outcomes)

    artifact = build_artifact(run.outcomes, provider="scripted", scripted=True)
    assert artifact.summary["judged"] == 0
    assert artifact.summary["skipped"] == 2
