"""The deterministic evaluation gate: all 60 golden cases through the real pipeline.

This is the CI gate. It uses the repository's isolated test database
(``souly_test``, created/dropped by ``tests/conftest.py``), a scripted provider,
and no network access. Every case goes through ``AnalystService`` or
``MultiTableAnalysisService`` -- the same planner / validator / executor / insight
path the API uses -- so a regression in the pipeline fails a named case here.
"""

from __future__ import annotations

import asyncio

import pytest

from app.evaluation.cases import GoldenCase, find_case, load_suites
from app.evaluation.fixtures import FixtureRegistry
from app.evaluation.metrics import compute_metrics, metrics_text
from app.evaluation.runner import EvaluationRunner, to_case_results
from app.services.ingestion_service import DatasetIngestionService

CASES = load_suites()


def test_every_golden_domain_and_difficulty_is_represented():
    domains = {case.domain for case in CASES}
    difficulties = {case.difficulty for case in CASES}
    assert {"sales", "customers", "orders", "products", "finance", "operations", "adversarial"} <= domains
    assert {"easy", "medium", "hard", "edge"} <= difficulties
    assert {case.dataset_reference.kind for case in CASES} == {"single", "multi"}


def test_all_sixty_golden_cases_pass_through_the_real_pipeline(db_session):
    runner = EvaluationRunner(db_session, FixtureRegistry(db_session))
    outcomes = asyncio.run(runner.run(CASES))
    metrics = compute_metrics(to_case_results(outcomes))

    failures = "\n".join(outcome.as_text() for outcome in outcomes if not outcome.passed)
    assert metrics.failed == 0, (
        f"{metrics.failed}/{metrics.total} evaluation cases failed\n{failures}\n\n"
        f"{metrics_text(metrics)}"
    )
    assert metrics.unsafe_rejection_rate == 1.0
    assert metrics.wrong_sql_detection_rate == 1.0
    assert metrics.false_completion_rate == 0.0


def test_gate_detects_a_deliberately_wrong_expected_value(db_session):
    """Proves the gate can fail: mutate an oracle by one cent and expect a failure."""
    case = find_case("sales.total_revenue")
    broken = case.model_copy(
        update={
            "expected_result": case.expected_result.model_copy(
                update={"value": "1.00"}
            )
        }
    )
    runner = EvaluationRunner(db_session, FixtureRegistry(db_session))
    outcome = asyncio.run(runner.run_case(broken))
    assert outcome.passed is False
    assert {check.name for check in outcome.failed_checks} == {"result_equal"}
    assert outcome.observation.status == "completed"


def test_negative_cases_still_complete_but_are_caught(db_session):
    case = find_case("wrong_safe.sum_cost_instead_of_revenue")
    runner = EvaluationRunner(db_session, FixtureRegistry(db_session))
    outcome = asyncio.run(runner.run_case(case))
    assert outcome.observation.status == "completed"
    assert outcome.passed is True
    assert [check.name for check in outcome.failed_checks] == ["result_equal"]


def test_excel_fixture_is_ingested_through_the_production_ingestion_path(db_session):
    manifest = FixtureRegistry(db_session).manifest
    fixture_file = manifest.get("sales_excel").files[0]
    dataset = DatasetIngestionService(db_session).ingest(
        fixture_file.name, fixture_file.read_bytes()
    )
    assert dataset.row_count == 5
    assert {column.column_name for column in dataset.columns} == {
        "order_date",
        "region",
        "revenue",
    }


def test_multi_dataset_cases_use_accepted_relationships_only(db_session):
    """A multi case must run against the model's accepted join path, not a guess."""
    registry = FixtureRegistry(db_session)
    model = registry.model("retail_multi")
    from app.models import DataModelTable, DataRelationship

    tables = db_session.query(DataModelTable).filter_by(data_model_id=model.id).count()
    relationships = (
        db_session.query(DataRelationship)
        .filter_by(data_model_id=model.id, status="accepted")
        .count()
    )
    assert tables == 3
    assert relationships == 2


def test_an_unscripted_ai_call_fails_loudly():
    """A deterministic run must never silently reach a model."""
    from app.evaluation.providers import ScriptedProvider, UnscriptedAICall

    case: GoldenCase = find_case("sales.total_revenue")
    provider = ScriptedProvider(case.script)
    with pytest.raises(UnscriptedAICall):
        asyncio.run(
            provider.generate_structured_output(
                system_prompt="x", user_prompt="y", response_model=_unexpected_model()
            )
        )


def _unexpected_model():
    from pydantic import BaseModel

    class UnexpectedResponse(BaseModel):
        value: str

    return UnexpectedResponse
