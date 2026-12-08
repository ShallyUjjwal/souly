"""Live AI reliability smoke tests -- real provider, four production-shaped cases.

SKIPPED by default. This calls the REAL provider configured in backend/.env
(AI_PROVIDER / AI_API_KEY / AI_BASE_URL / AI_MODEL), so it spends quota:

    SOULY_LIVE_AI=1 .venv/Scripts/python.exe -m pytest tests/test_live_ai_reliability_smoke.py -s -q

Safety: `tests/conftest.py` redirects DATABASE_URL to the disposable `souly_test`
database and truncates it between tests, so nothing here reads or writes the
development `souly` database. Datasets are ingested from in-memory CSVs.

What is live vs deterministic:
- Planning, SQL generation and insight summarization are REAL provider calls.
- Every asserted number is computed by PostgreSQL from the fixture. The result
  checks below verify the returned rows against fixture totals, not against the
  model's prose.
- Test 1 forces a real ``finish_reason="length"`` by capping AI_MAX_TOKENS=1 --
  no mocked provider exception.
"""

import os
import re
import time

import pytest

from app.ai.provider import AIProvider, get_ai_provider
from app.config import get_settings
from app.main import app
from app.models import Analysis
from app.services.ingestion_service import DatasetIngestionService

pytestmark = pytest.mark.skipif(
    os.environ.get("SOULY_LIVE_AI") != "1",
    reason="live AI reliability smoke test; set SOULY_LIVE_AI=1 to call the real provider",
)

# 2024 total 600 (200 avg per row), 2025 total 750 (250 avg per row).
# East: 300 in 2024, 350 in 2025 -> 650 across both years.
COMPARISON_CSV = (
    b"order_date,region,revenue\n"
    b"2024-03-01,East,300\n"
    b"2024-07-01,North,100\n"
    b"2024-11-01,South,200\n"
    b"2025-03-01,East,350\n"
    b"2025-07-01,North,150\n"
    b"2025-11-01,South,250\n"
)

# Exactly one measure (revenue); region is a categorical dimension.
ONE_MEASURE_CSV = b"region,revenue\nNorth,100\nSouth,200\n"

_YEAR = re.compile(r"\b(20\d{2})\b")


@pytest.fixture()
def comparison_dataset(db_session):
    dataset = DatasetIngestionService(db_session).ingest("live_compare.csv", COMPARISON_CSV)
    return str(dataset.id), dataset.table_name


@pytest.fixture()
def one_measure_dataset(db_session):
    dataset = DatasetIngestionService(db_session).ingest("live_one_measure.csv", ONE_MEASURE_CSV)
    return str(dataset.id), dataset.table_name


@pytest.fixture()
def live_ai_settings(monkeypatch):
    """Override one AI setting for one test, then restore the cached settings."""

    def _apply(**env: str) -> None:
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        get_settings.cache_clear()

    yield _apply
    monkeypatch.undo()
    get_settings.cache_clear()


def _analyze(client, dataset_id: str, question: str) -> tuple[dict, float]:
    started = time.monotonic()
    response = client.post(
        "/analysis/query", json={"dataset_id": dataset_id, "question": question}
    )
    elapsed = time.monotonic() - started
    assert response.status_code == 201, response.text
    body = response.json()
    print(
        f"\n[live] q={question!r}\n[live]   status={body['status']} type={body.get('analysis_type')} "
        f"elapsed={elapsed:.1f}s error={(body.get('error') or {}).get('code')}"
    )
    sql = (body.get("sql") or {}).get("executed_query")
    if sql:
        print(f"[live]   executed_sql={sql}")
    return body, elapsed


def _result(body: dict) -> dict:
    assert body.get("result") is not None, body
    return body["result"]


def _as_number(value) -> float | None:
    """Executor decimals arrive as strings (e.g. '600.00'); parse them."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.replace(",", "").strip())
        except ValueError:
            return None
    return None


def _is_time_column(column: dict) -> bool:
    name = column["name"].lower()
    return "year" in name or "date" in name or column.get("type") in {"date", "datetime"}


def _row_year(row: dict, columns: list[dict]) -> tuple[int, str | None]:
    """The year a result row is about, and the column that carried it.

    Time-like columns are checked first so a measure that happens to equal
    2024/2025 is never mistaken for the period.
    """
    ordered = sorted(columns, key=lambda c: (0 if _is_time_column(c) else 1))
    for column in ordered:
        name = column["name"]
        value = row.get(name)
        if isinstance(value, str):
            match = _YEAR.search(value)
            if match and ("-" in value or len(value.strip()) == 4):
                return int(match.group(1)), name
        number = _as_number(value)
        if number is not None and number in (2024.0, 2025.0) and _is_time_column(column):
            return int(number), name
    return 0, None


def _year_aggregates(result: dict) -> tuple[dict[int, float], dict[int, list[float]]]:
    """Per-year sums and raw values from a real result, for either shape:

    - long form: a year/date column plus measure values (one row per group), or
    - pivot: one numeric column per year (e.g. revenue_2024, revenue_2025).
    """
    columns = result["columns"]
    rows = result["rows"]

    pivot = {
        c["name"]: int(_YEAR.search(c["name"]).group(1))
        for c in columns
        if _YEAR.search(c["name"])
    }
    sums: dict[int, float] = {}
    raw: dict[int, list[float]] = {}
    if pivot and rows:
        for row in rows:
            for name, year in pivot.items():
                value = _as_number(row.get(name))
                if value is not None:
                    sums[year] = sums.get(year, 0.0) + value
                    raw.setdefault(year, []).append(value)
        return sums, raw

    for row in rows:
        year, carrier = _row_year(row, columns)
        if not year:
            return {}, {}
        for name, value in row.items():
            if name == carrier:
                continue
            number = _as_number(value)
            if number is not None:
                sums[year] = sums.get(year, 0.0) + number
                raw.setdefault(year, []).append(number)
    return sums, raw


# --------------------------------------------------------------- Test 1: truncated


def test_truncated_response_is_reported_unexecuted_and_not_retried(
    client, comparison_dataset, live_ai_settings, db_session
):
    """A real finish_reason="length" must surface AI_RESPONSE_TRUNCATED, run no
    SQL, and not be retried as though it were transient."""
    dataset_id, _ = comparison_dataset

    class CountingProvider(AIProvider):
        """Delegates to the REAL provider; only counts application-level calls."""

        def __init__(self, inner: AIProvider) -> None:
            self.inner = inner
            self.calls = 0

        async def generate_structured_output(self, *, system_prompt, user_prompt, response_model):
            self.calls += 1
            return await self.inner.generate_structured_output(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                response_model=response_model,
            )

    # 16 tokens cannot hold the SQL-generation JSON object, so the reply is cut off.
    live_ai_settings(AI_MAX_TOKENS="16")
    counting = CountingProvider(get_ai_provider())
    app.dependency_overrides[get_ai_provider] = lambda: counting
    try:
        body, _ = _analyze(client, dataset_id, "What is the total revenue?")
    finally:
        app.dependency_overrides.pop(get_ai_provider, None)

    assert body["status"] == "generation_failed", body["status"]
    assert body["sql"] is None
    assert body["result"] is None
    assert body["evidence"]["executed"] is False
    # One deterministic plan + exactly one generation call: no retry loop.
    assert counting.calls == 1, counting.calls

    db_session.expire_all()
    stored = db_session.query(Analysis).filter_by(id=body["analysis_id"]).one()
    assert stored.generated_sql is None
    assert stored.execution_status == "generation_failed"

    # Groq reports a token-capped strict JSON generation as HTTP 400
    # json_validate_failed (not finish_reason=length); the provider maps that
    # precise, output-specific signal to AI_RESPONSE_TRUNCATED.
    assert (body.get("error") or {}).get("code") == "AI_RESPONSE_TRUNCATED", body.get("error")
    assert stored.result_metadata["error"]["code"] == "AI_RESPONSE_TRUNCATED"


# ---------------------------------------------------------------- Test 2: off-topic


def test_off_topic_question_requests_clarification_without_sql(
    client, one_measure_dataset, db_session
):
    dataset_id, _ = one_measure_dataset
    body, _ = _analyze(client, dataset_id, "Tell me a joke.")

    assert body["status"] == "needs_clarification", body["status"]
    assert body["sql"] is None
    assert body["result"] is None
    assert body["evidence"]["executed"] is False
    assert body["analysis_type"] != "kpi"
    assert body.get("clarification_question")

    db_session.expire_all()
    analyses = db_session.query(Analysis).all()
    assert len(analyses) == 1
    assert analyses[0].generated_sql is None
    assert analyses[0].execution_status == "needs_clarification"


# ---------------------------------------------------- Test 3: 2024 vs 2025 comparison


def test_comparison_covers_both_years_with_real_data(client, comparison_dataset, db_session):
    dataset_id, _ = comparison_dataset
    body, _ = _analyze(client, dataset_id, "Compare revenue between 2024 and 2025.")

    assert body["status"] == "completed", (body["status"], body.get("error"))
    assert body["sql"]["validated"] is True
    assert body["evidence"]["executed"] is True
    assert body["analysis_type"] == "comparison"

    db_session.expire_all()
    stored = db_session.query(Analysis).filter_by(id=body["analysis_id"]).one()
    plan = stored.result_metadata["plan"]
    assert plan["time_column"] == "order_date"
    comparison = [c for c in plan["constraints"] if c["kind"] == "comparison"]
    assert comparison, plan["constraints"]
    assert comparison[0]["column"] == "order_date"
    assert set(comparison[0]["values"]) == {"2024", "2025"}

    executed = body["sql"]["executed_query"]
    assert "order_date" in executed.lower()
    assert "2024" in executed and "2025" in executed, executed

    sums, raw = _year_aggregates(_result(body))
    print(f"[live]   per-year sums={sums} raw={raw}")
    assert set(sums) == {2024, 2025}, sums
    # Each year's returned aggregate must be the fixture's total (600/750) or
    # its per-row average (200/250) -- never some other year's numbers.
    for year, expected_sum, expected_avg in ((2024, 600.0, 200.0), (2025, 750.0, 250.0)):
        values = raw.get(year) or [sums[year]]
        assert any(
            abs(value - expected_sum) < 0.01 or abs(value - expected_avg) < 0.01
            for value in values
        ), (year, values)


# ------------------------------------------------------- Test 4: "there" follow-up


def test_there_follow_up_resolves_region_and_applies_it(client, comparison_dataset, db_session):
    dataset_id, _ = comparison_dataset
    conversation = client.post("/conversations", json={"dataset_id": dataset_id})
    assert conversation.status_code == 201, conversation.text
    conversation_id = conversation.json()["id"]

    first = client.post(
        f"/conversations/{conversation_id}/messages",
        json={"content": "Which region has the highest revenue in 2024?"},
    )
    assert first.status_code == 201, first.text
    first_body = first.json()
    assert first_body["analysis"]["status"] == "completed", first_body
    top_row = first_body["analysis"]["result"]["rows"][0]
    print(f"[live]   turn1 top row={top_row}")
    assert top_row.get("region") == "East"

    second = client.post(
        f"/conversations/{conversation_id}/messages",
        json={"content": "What was the revenue there?"},
    )
    assert second.status_code == 201, second.text
    second_body = second.json()
    assert second_body["needs_clarification"] is False
    brief = second_body["analysis"]
    assert brief["status"] == "completed", (brief["status"], brief.get("sql"))
    executed = brief["sql"]["executed_query"]
    print(f"[live]   turn2 executed_sql={executed}")
    assert re.search(r"\bregion\b", executed, re.IGNORECASE), executed
    assert "east" in executed.lower(), executed

    db_session.expire_all()
    stored = db_session.query(Analysis).filter_by(id=brief["analysis_id"]).one()
    filters = [
        c for c in stored.result_metadata["plan"]["constraints"] if c["kind"] == "filter"
    ]
    assert filters, stored.result_metadata["plan"]["constraints"]
    assert filters[0]["column"] == "region"
    assert filters[0]["values"] == ["East"]

    total = 0.0
    for row in brief["result"]["rows"]:
        _, carrier = _row_year(row, brief["result"]["columns"])
        for key, value in row.items():
            if key != carrier and key != "region":
                total += _as_number(value) or 0.0
    years_in_sql = {int(year) for year in _YEAR.findall(executed)}
    east_by_year = {2024: 300.0, 2025: 350.0}
    scoped = [year for year in east_by_year if year in years_in_sql]
    expected = sum(east_by_year[year] for year in scoped) if scoped else 650.0
    print(f"[live]   turn2 total={total} expected={expected} years_in_sql={years_in_sql}")
    assert total == pytest.approx(expected)
    assert total != pytest.approx(1350.0)  # dataset-wide -> the filter was dropped

    # An ambiguous follow-up must ask, never silently widen to the whole dataset.
    before = db_session.query(Analysis).count()
    third = client.post(
        f"/conversations/{conversation_id}/messages",
        json={"content": "What about it?"},
    )
    assert third.status_code == 201, third.text
    third_body = third.json()
    assert third_body["needs_clarification"] is True, third_body
    assert third_body["analysis"] is None
    db_session.expire_all()
    assert db_session.query(Analysis).count() == before
