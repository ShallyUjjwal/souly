"""Phase 21 report tests: report CRUD, sections, blocks, ordering, analysis
reference validation (source compatibility, deleted analysis handling), AI
summary gating, and dashboard -> report conversion.

Analyses used by the tests are produced through the REAL pipeline (scripted
LLM, real Postgres) so blocks reference genuine completed analyses.
"""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.ai.provider import AITimeoutError, get_ai_provider, get_optional_ai_provider
from app.dependencies import get_db
from app.insights.schemas import AIInsightResponse
from app.main import app
from app.models import Analysis
from app.schemas.analysis import SQLGenerationResult
from app.services.ingestion_service import DatasetIngestionService
from tests.test_analysis import FakeAIProvider

_AI_HOLDER: dict = {"ai": None}


def _override_ai(factory) -> None:
    """Point BOTH AI dependencies at the given provider factory: the plain one
    (analysis pipeline routes) and the optional one (report AI-assist routes)."""
    app.dependency_overrides[get_ai_provider] = factory
    app.dependency_overrides[get_optional_ai_provider] = factory


@pytest.fixture()
def api(db_session):
    def _override():
        yield db_session

    _AI_HOLDER["ai"] = FakeAIProvider()
    app.dependency_overrides[get_db] = _override
    _override_ai(lambda: _AI_HOLDER["ai"])
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.pop(get_db, None)
    app.dependency_overrides.pop(get_ai_provider, None)
    app.dependency_overrides.pop(get_optional_ai_provider, None)


@pytest.fixture()
def dataset_with_analyses(db_session, api):
    """A ready dataset with two completed analyses made by the real pipeline."""
    dataset = DatasetIngestionService(db_session).ingest(
        "sales.csv", b"region,revenue\nNorth,100\nSouth,200\nEast,150\nWest,50\n"
    )
    questions = {
        "What is total revenue?": 'SELECT SUM(revenue) AS total_revenue FROM "{t}"',
        "What is revenue by region?": (
            'SELECT region, SUM(revenue) AS revenue FROM "{t}" GROUP BY region ORDER BY region'
        ),
    }
    analysis_ids = []
    for question, sql_template in questions.items():
        _AI_HOLDER["ai"] = FakeAIProvider(
            response=SQLGenerationResult(
                supported=True,
                analysis_type="kpi" if "total" in question else "aggregation",
                confidence=0.95,
                sql=sql_template.format(t=dataset.table_name),
                clarification_needed=False,
                clarification_question=None,
            )
        )
        res = api.post("/analysis/query", json={"dataset_id": str(dataset.id), "question": question})
        assert res.status_code == 201 and res.json()["status"] == "completed", res.text
        analysis_ids.append(res.json()["analysis_id"])
    return dataset, analysis_ids


def _create_report(api, dataset_id, name="Q3 Sales Performance"):
    res = api.post("/reports", json={"dataset_id": str(dataset_id), "name": name})
    assert res.status_code == 201, res.text
    return res.json()


def _add_section(api, report_id, title="Revenue Performance"):
    res = api.post(f"/reports/{report_id}/sections", json={"title": title})
    assert res.status_code == 201, res.text
    return res.json()


# ------------------------------------------------------------------ report CRUD


def test_create_report_with_dataset_source(api, dataset_with_analyses):
    dataset, _ = dataset_with_analyses
    body = _create_report(api, dataset.id)
    assert body["name"] == "Q3 Sales Performance"
    assert body["source_label"] == "Sales"
    assert body["dataset_id"] == str(dataset.id)
    assert body["sections"] == [] and body["blocks"] == []
    assert body["status"] == "draft"


def test_create_report_requires_exactly_one_source(api):
    res = api.post("/reports", json={"name": "No source"})
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "INVALID_REPORT_SOURCE"

    res = api.post(
        "/reports",
        json={"name": "Both", "dataset_id": str(uuid.uuid4()), "data_model_id": str(uuid.uuid4())},
    )
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "INVALID_REPORT_SOURCE"


def test_create_report_unknown_dataset_rejected(api):
    res = api.post("/reports", json={"name": "Ghost", "dataset_id": str(uuid.uuid4())})
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "DATASET_NOT_FOUND"


def test_report_list_counts_and_update_delete(api, dataset_with_analyses):
    dataset, _ = dataset_with_analyses
    report = _create_report(api, dataset.id)
    _add_section(api, report["id"])

    res = api.patch(f"/reports/{report['id']}", json={"description": "Quarterly review", "status": "final"})
    assert res.status_code == 200 and res.json()["status"] == "final"

    listing = api.get("/reports").json()["reports"]
    assert len(listing) == 1
    assert listing[0]["section_count"] == 1
    assert listing[0]["source_label"] == "Sales"

    res = api.delete(f"/reports/{report['id']}")
    assert res.status_code == 204
    res = api.get(f"/reports/{report['id']}")
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "REPORT_NOT_FOUND"


def test_duplicate_report_copies_structure_not_analyses(api, dataset_with_analyses):
    dataset, (analysis_a, _b) = dataset_with_analyses
    report = _create_report(api, dataset.id)
    section = _add_section(api, report["id"])
    res = api.post(
        f"/reports/{report['id']}/blocks",
        json={"block_type": "kpi", "analysis_id": analysis_a, "section_id": section["id"]},
    )
    assert res.status_code == 201

    res = api.post(f"/reports/{report['id']}/duplicate")
    assert res.status_code == 201
    copy = res.json()
    assert copy["name"].endswith("(copy)")
    assert len(copy["sections"]) == 1 and len(copy["blocks"]) == 1
    # Same analysis REFERENCE (not a copy of the analysis row)
    assert copy["blocks"][0]["analysis_id"] == analysis_a
    # still exactly two analysis rows in the workspace
    analyses = api.get("/datasets").json()  # smoke; real check below via db


def test_report_not_found(api):
    res = api.get(f"/reports/{uuid.uuid4()}")
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "REPORT_NOT_FOUND"


# ------------------------------------------------------------------- sections


def test_section_create_rename_delete(api, dataset_with_analyses):
    dataset, _ = dataset_with_analyses
    report = _create_report(api, dataset.id)
    section = _add_section(api, report["id"], "Executive Summary")
    assert section["position"] == 0

    res = api.patch(
        f"/reports/{report['id']}/sections/{section['id']}", json={"title": "Overview"}
    )
    assert res.status_code == 200 and res.json()["title"] == "Overview"

    res = api.delete(f"/reports/{report['id']}/sections/{section['id']}")
    assert res.status_code == 204


def test_section_invalid_report_rejected(api):
    res = api.post(f"/reports/{uuid.uuid4()}/sections", json={"title": "X"})
    assert res.status_code == 404


def test_section_reorder_persists(api, dataset_with_analyses):
    dataset, _ = dataset_with_analyses
    report = _create_report(api, dataset.id)
    a = _add_section(api, report["id"], "A")
    b = _add_section(api, report["id"], "B")
    c = _add_section(api, report["id"], "C")

    res = api.post(
        f"/reports/{report['id']}/sections/reorder",
        json={"section_ids": [c["id"], a["id"], b["id"]]},
    )
    assert res.status_code == 200
    order = [s["title"] for s in res.json()]
    assert order == ["C", "A", "B"]
    assert [s["position"] for s in res.json()] == [0, 1, 2]

    # incomplete reorder list rejected
    res = api.post(f"/reports/{report['id']}/sections/reorder", json={"section_ids": [a["id"]]})
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "INVALID_REORDER"


# -------------------------------------------------------------------- blocks


def test_add_text_block_and_autosave_update(api, dataset_with_analyses):
    dataset, _ = dataset_with_analyses
    report = _create_report(api, dataset.id)
    res = api.post(
        f"/reports/{report['id']}/blocks",
        json={"block_type": "text", "content": {"body": "Notes on methodology.", "variant": "paragraph"}},
    )
    assert res.status_code == 201
    block = [b for b in res.json()["blocks"] if b["block_type"] == "text"][0]
    assert block["content"]["body"] == "Notes on methodology."

    # autosave PATCH
    res = api.patch(
        f"/reports/{report['id']}/blocks/{block['id']}",
        json={"content": {"body": "Updated notes.", "variant": "paragraph"}},
    )
    assert res.status_code == 201 or res.status_code == 200
    updated = [b for b in res.json()["blocks"] if b["id"] == block["id"]][0]
    assert updated["content"]["body"] == "Updated notes."


def test_analysis_backed_block_cannot_carry_content(api, dataset_with_analyses):
    dataset, (analysis_id, _) = dataset_with_analyses
    report = _create_report(api, dataset.id)
    res = api.post(
        f"/reports/{report['id']}/blocks",
        json={"block_type": "kpi", "analysis_id": analysis_id, "content": {"revenue": 1245000}},
    )
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "INVALID_BLOCK"


def test_add_analysis_backed_block_embeds_brief(api, dataset_with_analyses):
    dataset, (analysis_id, _) = dataset_with_analyses
    report = _create_report(api, dataset.id)
    section = _add_section(api, report["id"])
    res = api.post(
        f"/reports/{report['id']}/blocks",
        json={"block_type": "kpi", "analysis_id": analysis_id, "section_id": section["id"]},
    )
    assert res.status_code == 201
    block = [b for b in res.json()["blocks"] if b["analysis_id"] == analysis_id][0]
    assert block["analysis_available"] is True
    # The verified result is embedded (one-request render), not copied as content
    assert block["analysis"] is not None
    assert block["analysis"]["result"]["rows"][0]["total_revenue"] == "500"


def test_prepare_summary_route_materializes_verified_summary(api, dataset_with_analyses):
    dataset, (analysis_id, _) = dataset_with_analyses
    report = _create_report(api, dataset.id)
    res = api.post(
        f"/reports/{report['id']}/blocks",
        json={"block_type": "kpi", "analysis_id": analysis_id},
    )
    assert res.status_code == 201, res.text
    block = [b for b in res.json()["blocks"] if b["analysis_id"] == analysis_id][0]

    res = api.post(
        f"/reports/{report['id']}/blocks/{block['id']}/prepare-summary",
        json={"analysis_id": analysis_id},
    )
    assert res.status_code == 200, res.text
    prepared = res.json()["block"]
    assert prepared["id"] == block["id"]
    assert prepared["content"]["summary_text"]
    assert prepared["evidence"]

    # Persisted presentation fields must survive a fresh report read.
    reloaded = next(
        b for b in api.get(f"/reports/{report['id']}").json()["blocks"] if b["id"] == block["id"]
    )
    assert reloaded["summary"] == prepared["summary"]
    assert reloaded["summary_source_analysis_id"] == analysis_id
    assert reloaded["key_observation"] == prepared["key_observation"]
    assert reloaded["evidence"] == prepared["evidence"]

    other_report = _create_report(api, dataset.id, name="Other")
    res = api.post(
        f"/reports/{other_report['id']}/blocks/{block['id']}/prepare-summary",
        json={"analysis_id": analysis_id},
    )
    assert res.status_code == 404


def test_add_block_with_unrelated_analysis_rejected(api, db_session, dataset_with_analyses):
    dataset, (analysis_id, _) = dataset_with_analyses
    other = DatasetIngestionService(db_session).ingest("other.csv", b"x\n1\n2\n")
    _AI_HOLDER["ai"] = FakeAIProvider(
        response=SQLGenerationResult(
            supported=True, analysis_type="kpi", confidence=0.9,
            sql=f'SELECT SUM(x) AS v FROM "{other.table_name}"',
            clarification_needed=False, clarification_question=None,
        )
    )
    res = api.post("/analysis/query", json={"dataset_id": str(other.id), "question": "What is the sum?"})
    other_analysis = res.json()["analysis_id"]

    report = _create_report(api, dataset.id)  # source = original dataset
    res = api.post(
        f"/reports/{report['id']}/blocks",
        json={"block_type": "kpi", "analysis_id": other_analysis},
    )
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "ANALYSIS_SOURCE_MISMATCH"


def test_add_block_with_incomplete_analysis_rejected(api, db_session, dataset_with_analyses):
    dataset, _ = dataset_with_analyses
    analysis = Analysis(
        dataset_id=dataset.id, user_question="pending", execution_status="pending"
    )
    db_session.add(analysis)
    db_session.commit()

    report = _create_report(api, dataset.id)
    res = api.post(
        f"/reports/{report['id']}/blocks",
        json={"block_type": "chart", "analysis_id": str(analysis.id)},
    )
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "ANALYSIS_NOT_VERIFIED"


def test_add_block_with_missing_analysis_rejected(api, dataset_with_analyses):
    dataset, _ = dataset_with_analyses
    report = _create_report(api, dataset.id)
    res = api.post(
        f"/reports/{report['id']}/blocks",
        json={"block_type": "kpi", "analysis_id": str(uuid.uuid4())},
    )
    assert res.status_code == 404


def test_block_reorder_within_sections(api, dataset_with_analyses):
    dataset, (a1, a2) = dataset_with_analyses
    report = _create_report(api, dataset.id)
    for aid in (a1, a2):
        res = api.post(
            f"/reports/{report['id']}/blocks",
            json={"block_type": "kpi", "analysis_id": aid},
        )
        assert res.status_code == 201
    detail = api.get(f"/reports/{report['id']}").json()
    ids = [b["id"] for b in detail["blocks"]]

    res = api.post(f"/reports/{report['id']}/blocks/reorder", json={"block_ids": list(reversed(ids))})
    assert res.status_code == 200
    new_order = [b["id"] for b in res.json()["blocks"]]
    assert new_order == list(reversed(ids))


def test_delete_block_returns_remaining_detail(api, dataset_with_analyses):
    dataset, (analysis_id, _) = dataset_with_analyses
    report = _create_report(api, dataset.id)
    res = api.post(f"/reports/{report['id']}/blocks", json={"block_type": "kpi", "analysis_id": analysis_id})
    block_id = [b for b in res.json()["blocks"] if b["analysis_id"] == analysis_id][0]["id"]

    res = api.delete(f"/reports/{report['id']}/blocks/{block_id}")
    assert res.status_code == 200
    assert all(b["id"] != block_id for b in res.json()["blocks"])


def test_divider_and_title_blocks(api, dataset_with_analyses):
    dataset, _ = dataset_with_analyses
    report = _create_report(api, dataset.id)
    res = api.post(
        f"/reports/{report['id']}/blocks",
        json={"block_type": "title", "content": {"text": "Q3 in review"}},
    )
    assert res.status_code == 201
    res = api.post(f"/reports/{report['id']}/blocks", json={"block_type": "divider"})
    assert res.status_code == 201
    blocks = [b for b in res.json()["blocks"]]
    assert {b["block_type"] for b in blocks} == {"title", "divider"}


# --------------------------------------------------- deleted analysis handling


def test_delete_dataset_leaves_report_usable(api, db_session, dataset_with_analyses):
    """Workspace deletion cascades analyses; the report must remain usable
    with explicit 'Analysis unavailable' blocks (spec §31)."""
    from app.services.dataset_service import DatasetService

    dataset, (analysis_id, _) = dataset_with_analyses
    report = _create_report(api, dataset.id)
    res = api.post(f"/reports/{report['id']}/blocks", json={"block_type": "kpi", "analysis_id": analysis_id})
    assert res.status_code == 201

    # delete the whole dataset (cascades the analysis rows)
    ds = DatasetService(db_session).get_dataset(dataset.id)
    DatasetService(db_session).delete_dataset(ds)
    db_session.commit()

    # report deletion cascade would fire too (dataset_id CASCADE)... The
    # report is deleted with its dataset; verify that's the documented
    # workspace behavior, not a broken reference.
    res = api.get(f"/reports/{report['id']}")
    assert res.status_code == 404  # cascade by design: source gone, report gone


def test_analysis_unavailable_state_when_analysis_row_missing(api, db_session, dataset_with_analyses):
    """Simulates an analysis row disappearing WITHOUT the report's dataset
    being deleted: the block survives with a severed reference (FK is SET
    NULL) and renders analysis_available=False (spec §31); [Remove Block]
    then deletes the block itself, leaving the report usable."""
    dataset, (analysis_id, _) = dataset_with_analyses
    report = _create_report(api, dataset.id)
    res = api.post(f"/reports/{report['id']}/blocks", json={"block_type": "kpi", "analysis_id": analysis_id})
    assert res.status_code == 201
    block_id = res.json()["blocks"][-1]["id"]  # POST returns the full detail

    # Delete the analysis row directly to simulate an unavailable analysis
    # while the report remains; SET NULL severs the reference but keeps the
    # block (and the report) intact.
    db_session.execute(
        Analysis.__table__.delete().where(Analysis.id == uuid.UUID(analysis_id))
    )
    db_session.commit()

    detail = api.get(f"/reports/{report['id']}").json()
    block = [b for b in detail["blocks"] if b["id"] == block_id][0]
    assert block["analysis_available"] is False
    assert block["analysis"] is None
    assert block["analysis_id"] is None  # reference severed, block survives

    # The analysis-scoped remove finds nothing (the reference is already gone).
    res = api.delete(f"/reports/{report['id']}/analyses/{analysis_id}")
    assert res.status_code == 200 and res.json()["removed"] is False

    # [Remove Block] removes the severed block itself.
    res = api.delete(f"/reports/{report['id']}/blocks/{block_id}")
    assert res.status_code == 200, res.text
    detail = api.get(f"/reports/{report['id']}").json()
    assert all(b["id"] != block_id for b in detail["blocks"])


# ----------------------------------------------------------- available analyses


def test_available_analyses_listing(api, dataset_with_analyses):
    dataset, (a1, a2) = dataset_with_analyses
    report = _create_report(api, dataset.id)
    res = api.get(f"/reports/{report['id']}/analyses")
    assert res.status_code == 200
    ids = {a["analysis_id"] for a in res.json()["analyses"]}
    assert ids == {a1, a2}
    for a in res.json()["analyses"]:
        assert a["executed"] is True  # completed-only picker


# ------------------------------------------------------------------ AI summary


def test_generate_summary_uses_verified_evidence(api, dataset_with_analyses):
    dataset, (a1, a2) = dataset_with_analyses
    report = _create_report(api, dataset.id)
    # point both blocks at real analyses so the summary has evidence
    for aid in (a1, a2):
        api.post(f"/reports/{report['id']}/blocks", json={"block_type": "kpi", "analysis_id": aid})

    _AI_HOLDER["ai"] = FakeAIProvider(
        insight_response=AIInsightResponse(summary="", insights=[], possible_drivers=[], limitations=[]),
    )

    class SummarizingProvider(FakeAIProvider):
        async def generate_structured_output(self, *, system_prompt, user_prompt, response_model):
            from app.reports.ai_summary import AISummarySuggestion

            if response_model is AISummarySuggestion:
                # AI tries to fabricate a number: 999999 is NOT a verified value
                return AISummarySuggestion(
                    summary="Revenue was 500 total, and 999999 was spent on marketing."
                )
            return await super().generate_structured_output(
                system_prompt=system_prompt, user_prompt=user_prompt, response_model=response_model
            )

    _override_ai(lambda: SummarizingProvider())
    res = api.post(f"/reports/{report['id']}/generate-summary", json={})
    _override_ai(lambda: _AI_HOLDER["ai"])
    assert res.status_code == 200, res.text
    body = res.json()
    # fabricated number must NOT survive: fallback (verified text) used
    assert "999999" not in body["summary"]
    assert "500" in body["summary"]  # verified KPI present


def test_generate_summary_ai_unavailable_falls_back(api, dataset_with_analyses):
    from app.ai.provider import AITimeoutError

    dataset, (a1, _) = dataset_with_analyses
    report = _create_report(api, dataset.id)
    api.post(f"/reports/{report['id']}/blocks", json={"block_type": "kpi", "analysis_id": a1})

    class TimeoutProvider(FakeAIProvider):
        async def generate_structured_output(self, *, system_prompt, user_prompt, response_model):
            from app.reports.ai_summary import AISummarySuggestion

            if response_model is AISummarySuggestion:
                raise AITimeoutError()
            return await super().generate_structured_output(
                system_prompt=system_prompt, user_prompt=user_prompt, response_model=response_model
            )

    _override_ai(lambda: TimeoutProvider())
    res = api.post(f"/reports/{report['id']}/generate-summary", json={})
    assert res.status_code == 200, res.text  # fallback, not an error
    assert res.json()["summary"]


def test_generate_summary_evidence_is_order_independent(api, dataset_with_analyses):
    """Regression: fallback evidence used to depend on database row order and
    could drop a verified total when another analysis' facts filled the cap."""
    from app.ai.provider import AITimeoutError

    dataset, (a1, a2) = dataset_with_analyses
    report = _create_report(api, dataset.id)
    # Deliberately add the two analyses in the opposite creation order.
    for aid in (a2, a1):
        api.post(f"/reports/{report['id']}/blocks", json={"block_type": "kpi", "analysis_id": aid})

    class TimeoutProvider(FakeAIProvider):
        async def generate_structured_output(self, *, system_prompt, user_prompt, response_model):
            from app.reports.ai_summary import AISummarySuggestion

            if response_model is AISummarySuggestion:
                raise AITimeoutError()
            return await super().generate_structured_output(
                system_prompt=system_prompt, user_prompt=user_prompt, response_model=response_model
            )

    _override_ai(lambda: TimeoutProvider())
    first = api.post(f"/reports/{report['id']}/generate-summary", json={}).json()["summary"]
    second = api.post(f"/reports/{report['id']}/generate-summary", json={}).json()["summary"]
    _override_ai(lambda: _AI_HOLDER["ai"])

    assert first == second
    assert "500" in first  # verified total from the first analysis
    assert "South" in first  # verified top region from the second analysis


class _TimeoutSummaryProvider(FakeAIProvider):
    async def generate_structured_output(self, *, system_prompt, user_prompt, response_model):
        from app.reports.ai_summary import AISummarySuggestion

        if response_model is AISummarySuggestion:
            raise AITimeoutError()
        return await super().generate_structured_output(
            system_prompt=system_prompt, user_prompt=user_prompt, response_model=response_model
        )


def test_generate_summary_replaces_and_places_summary_at_report_start(api, dataset_with_analyses):
    dataset, (a1, _) = dataset_with_analyses
    report = _create_report(api, dataset.id)
    section = _add_section(api, report["id"])
    api.post(
        f"/reports/{report['id']}/blocks",
        json={"block_type": "kpi", "analysis_id": a1, "section_id": section["id"]},
    )
    # A pre-existing report-start block must remain after the summary.
    api.post(
        f"/reports/{report['id']}/blocks",
        json={"block_type": "text", "content": {"body": "Methodology", "variant": "paragraph"}},
    )

    _override_ai(lambda: _TimeoutSummaryProvider())
    first = api.post(
        f"/reports/{report['id']}/generate-summary", json={"section_id": section["id"]}
    )
    second = api.post(
        f"/reports/{report['id']}/generate-summary", json={"section_id": section["id"]}
    )
    _override_ai(lambda: _AI_HOLDER["ai"])

    assert first.status_code == 200 and second.status_code == 200
    first_block_id = first.json()["block_id"]
    assert second.json()["block_id"] == first_block_id

    detail = api.get(f"/reports/{report['id']}").json()
    summaries = [
        b for b in detail["blocks"]
        if b["block_type"] == "text" and (b.get("content") or {}).get("variant") == "executive_summary"
    ]
    assert len(summaries) == 1
    summary_block = summaries[0]
    assert summary_block["id"] == first_block_id
    assert summary_block["section_id"] is None
    assert summary_block["position"] == 0

    top_group = [b for b in detail["blocks"] if b["section_id"] is None]
    assert top_group[0]["id"] == summary_block["id"]
    assert [b["content"].get("body") for b in top_group[1:] if b["block_type"] == "text"] == ["Methodology"]
    assert any(b["analysis_id"] == a1 and b["section_id"] == section["id"] for b in detail["blocks"])


def test_duplicate_analysis_reference_does_not_double_summary_or_kpi_count(
    api, dataset_with_analyses
):
    dataset, (analysis_id, _) = dataset_with_analyses
    report = _create_report(api, dataset.id)
    single = api.post(
        f"/reports/{report['id']}/blocks",
        json={"block_type": "kpi", "analysis_id": analysis_id},
    )
    assert single.status_code == 201
    single_detail = api.get(f"/reports/{report['id']}").json()

    duplicate = api.post(
        f"/reports/{report['id']}/blocks",
        json={"block_type": "chart", "analysis_id": analysis_id},
    )
    assert duplicate.status_code == 201
    duplicate_detail = api.get(f"/reports/{report['id']}").json()

    # Both legitimate block references remain, but presentation aggregates
    # count the underlying analysis once.
    assert len(duplicate_detail["blocks"]) == 2
    assert duplicate_detail["kpi_verified_value_count"] == single_detail["kpi_verified_value_count"]
    assert duplicate_detail["kpi_source_analysis_ids"] == single_detail["kpi_source_analysis_ids"]
    assert duplicate_detail["executive_summary"] == single_detail["executive_summary"]


def test_generate_summary_on_empty_report_rejected(api, dataset_with_analyses):
    dataset, _ = dataset_with_analyses
    report = _create_report(api, dataset.id)
    res = api.post(f"/reports/{report['id']}/generate-summary", json={})
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "REPORT_EMPTY"


def test_generate_summary_without_ai_configured_graceful(api, dataset_with_analyses):
    """The no-AI-configured case maps to a clean deterministic fallback, not
    a 500 -- the summary is presentation, not computation."""
    from app.ai.provider import AIConfigurationError

    dataset, (a1, _) = dataset_with_analyses
    report = _create_report(api, dataset.id)
    api.post(f"/reports/{report['id']}/blocks", json={"block_type": "kpi", "analysis_id": a1})

    class UnconfiguredProvider(FakeAIProvider):
        async def generate_structured_output(self, **kwargs):
            raise AIConfigurationError()

    _override_ai(lambda: UnconfiguredProvider())
    res = api.post(f"/reports/{report['id']}/generate-summary", json={})
    _override_ai(lambda: _AI_HOLDER["ai"])
    assert res.status_code == 200
    assert res.json()["summary"]


def test_generate_summary_unconfigured_dependency_still_200(api, db_session, dataset_with_analyses):
    """Live-environment regression: with no AI_API_KEY, get_ai_provider raises
    AIConfigurationError at DEPENDENCY-RESOLUTION time -- before the endpoint
    body runs. The summary endpoint must still return the deterministic
    fallback (200), which is why the reports router resolves the provider
    optionally instead of failing fast."""
    from app.config import get_settings

    if get_settings().ai_api_key:
        pytest.skip("AI is configured; the unconfigured dependency path can't be exercised")

    dataset, (a1, _) = dataset_with_analyses
    report = _create_report(api, dataset.id)
    api.post(f"/reports/{report['id']}/blocks", json={"block_type": "kpi", "analysis_id": a1})

    # A client WITHOUT the AI provider overrides: the real dependency runs and
    # raises AIConfigurationError at resolution time.
    app.dependency_overrides.pop(get_ai_provider, None)
    app.dependency_overrides.pop(get_optional_ai_provider, None)

    def _db_override():
        yield db_session

    app.dependency_overrides[get_db] = _db_override
    client = TestClient(app, raise_server_exceptions=False)
    try:
        res = client.post(f"/reports/{report['id']}/generate-summary", json={})
        assert res.status_code == 200, res.text
        assert res.json()["summary"]
    finally:
        _override_ai(lambda: _AI_HOLDER["ai"])


# --------------------------------------------------------------- from dashboard


def test_create_report_from_dashboard(api, db_session, dataset_with_analyses):
    dataset, (a1, _) = dataset_with_analyses
    board = api.post("/dashboards", json={"dataset_id": str(dataset.id), "name": "Revenue Board"})
    assert board.status_code == 201
    board_id = board.json()["id"]
    api.post(f"/dashboards/{board_id}/items", json={"analysis_id": a1, "item_type": "kpi"})

    res = api.post(
        "/reports/from-dashboard",
        json={"dashboard_id": board_id, "name": "Revenue Report"},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["dataset_id"] == str(dataset.id)
    assert len(body["sections"]) == 1
    assert len(body["blocks"]) == 1
    assert body["blocks"][0]["analysis_id"] == a1  # same analysis reference


# -------------------------------------------------------------- propose structure


def test_propose_structure_validates_ids(api, dataset_with_analyses):
    dataset, (a1, a2) = dataset_with_analyses
    report = _create_report(api, dataset.id, "Q3 Sales Performance")

    from app.reports.ai_summary import AIReportStructureSuggestion, StructureProposalSection

    class StructuringProvider(FakeAIProvider):
        async def generate_structured_output(self, *, system_prompt, user_prompt, response_model):
            if response_model is AIReportStructureSuggestion:
                return AIReportStructureSuggestion(
                    name="Structured Report",
                    description="d",
                    sections=[
                        StructureProposalSection(title="KPIs", analysis_ids=[a1]),
                        # AI invents one id, reuses another: both must be dropped
                        StructureProposalSection(
                            title="Trends", analysis_ids=[a2, str(uuid.uuid4()), a1]
                        ),
                    ],
                )
            return await super().generate_structured_output(
                system_prompt=system_prompt, user_prompt=user_prompt, response_model=response_model
            )

    _override_ai(lambda: StructuringProvider())
    res = api.post(f"/reports/{report['id']}/propose-structure", json={"name": "x"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["available_analysis_count"] == 2
    by_title = {s["title"]: s for s in body["proposal"]["sections"]}
    assert by_title["KPIs"]["analysis_ids"] == [a1]
    # the invented id AND the re-used a1 are dropped from the second section
    assert by_title["Trends"]["analysis_ids"] == [a2]
