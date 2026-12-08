"""Phase 2 (report builder stabilization) regression tests, against souly_test.

Each test pins one reliability or integrity rule of the report workflow:
- names and titles that are only whitespace are rejected (create and edit);
- analysis references are deduplicated (same analysis + block type);
- KPI metric selection is validated and persisted;
- text blocks are editable and keep their variant/provenance;
- stale edits are refused (optimistic concurrency on updated_at), never
  silently overwrite newer data;
- a suggested structure is applied atomically by ONE backend request;
- AI text with unsupported claims or changed numbers can never be applied,
  and every AI apply is all-or-nothing;
- the executive summary is one block at the report start, whichever path
  (deterministic generate or AI apply) wrote it;
- prepared summaries hydrate after reload;
- deleting sections/reports never deletes datasets or analyses;
- workspace authorization covers every nested report route and every
  analysis id carried in a request body.
"""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.ai.provider import get_optional_ai_provider
from app.dependencies import get_db
from app.main import app
from app.models import Analysis, Dataset, Report, ReportAIAction, ReportBlock, ReportSection
from app.services.ingestion_service import DatasetIngestionService
from tests.test_auth_workspaces import (  # noqa: F401  (auth_enabled is a fixture)
    _context,
    _dataset,
    _use,
    _user_workspace,
    auth_enabled,
)
from tests.test_report_ai_assistant import ScriptedAssistantAI

_AI: dict = {"ai": None}

SALES_CSV = (
    b"region,product,revenue,orders\n"
    b"North,Electronics,500,10\nNorth,Books,200,5\nSouth,Electronics,100,2\n"
    b"South,Toys,50,1\nEast,Books,150,3\n"
)


@pytest.fixture()
def api(db_session):
    def _override():
        yield db_session

    _AI["ai"] = ScriptedAssistantAI()
    app.dependency_overrides[get_db] = _override
    app.dependency_overrides[get_optional_ai_provider] = lambda: _AI["ai"]
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.pop(get_db, None)
    app.dependency_overrides.pop(get_optional_ai_provider, None)


def _completed_analysis(db, dataset_id, question, columns, rows, insights=None) -> Analysis:
    analysis = Analysis(
        dataset_id=dataset_id,
        user_question=question,
        analysis_type="aggregation",
        execution_status="completed",
        result_metadata={
            "result": {"columns": columns, "rows": rows, "row_count": len(rows), "truncated": False}
        },
        insights=insights or {"generated": True, "summary": f"Verified result for: {question}", "key_insights": []},
    )
    db.add(analysis)
    db.commit()
    db.refresh(analysis)
    return analysis


@pytest.fixture()
def seeded(api, db_session):
    """A dataset with two completed analyses: a one-row, two-metric KPI result
    and a grouped revenue-by-region result."""
    dataset = DatasetIngestionService(db_session).ingest("sales.csv", SALES_CSV)
    totals = _completed_analysis(
        db_session,
        dataset.id,
        "What are total revenue and orders?",
        [{"name": "total_revenue", "type": "numeric"}, {"name": "order_count", "type": "integer"}],
        [{"total_revenue": 1000, "order_count": 21}],
    )
    by_region = _completed_analysis(
        db_session,
        dataset.id,
        "What is revenue by region?",
        [{"name": "region", "type": "string"}, {"name": "revenue", "type": "numeric"}],
        [
            {"region": "North", "revenue": 700},
            {"region": "South", "revenue": 150},
            {"region": "East", "revenue": 150},
        ],
        insights={
            "generated": True,
            "summary": "North leads regional revenue.",
            "key_insights": [{"type": "ranking", "title": "North", "statement": "North generated 700.", "confidence": 0.9}],
        },
    )
    return {"dataset": dataset, "totals": str(totals.id), "by_region": str(by_region.id)}


def _report(api, seeded, name="Q3 Review"):
    res = api.post("/reports", json={"name": name, "dataset_id": str(seeded["dataset"].id)})
    assert res.status_code == 201, res.text
    return res.json()


def _section(api, report_id, title="Revenue"):
    res = api.post(f"/reports/{report_id}/sections", json={"title": title})
    assert res.status_code == 201, res.text
    return res.json()


def _text_block(api, report_id, body, variant=None, section_id=None):
    content = {"body": body}
    if variant:
        content["variant"] = variant
    res = api.post(
        f"/reports/{report_id}/blocks",
        json={"block_type": "text", "content": content, "section_id": section_id},
    )
    assert res.status_code == 201, res.text
    return res.json()["blocks"][-1] if variant is None else next(
        b for b in res.json()["blocks"] if (b["content"] or {}).get("variant") == variant
    )


def _detail(api, report_id):
    res = api.get(f"/reports/{report_id}")
    assert res.status_code == 200, res.text
    return res.json()


# ------------------------------------------------------------ blank names/titles


@pytest.mark.parametrize("blank", ["", "   ", "\t\n "])
def test_blank_report_name_rejected_on_create_and_update(api, seeded, blank):
    res = api.post("/reports", json={"name": blank, "dataset_id": str(seeded["dataset"].id)})
    assert res.status_code == 422, res.text
    report = _report(api, seeded)
    res = api.patch(f"/reports/{report['id']}", json={"name": blank})
    assert res.status_code == 422, res.text
    assert _detail(api, report["id"])["name"] == "Q3 Review"


@pytest.mark.parametrize("blank", ["", "   ", "\t\n "])
def test_blank_section_title_rejected_on_create_and_rename(api, seeded, blank):
    report = _report(api, seeded)
    res = api.post(f"/reports/{report['id']}/sections", json={"title": blank})
    assert res.status_code == 422, res.text
    section = _section(api, report["id"])
    res = api.patch(f"/reports/{report['id']}/sections/{section['id']}", json={"title": blank})
    assert res.status_code == 422, res.text
    assert [s["title"] for s in _detail(api, report["id"])["sections"]] == ["Revenue"]


def test_names_and_titles_are_trimmed(api, seeded):
    report = _report(api, seeded, name="  Padded  ")
    assert report["name"] == "Padded"
    section = _section(api, report["id"], title="  Revenue  ")
    assert section["title"] == "Revenue"


# ------------------------------------------------------- analysis dedupe


def test_adding_the_same_analysis_twice_is_idempotent(api, seeded):
    report = _report(api, seeded)
    section = _section(api, report["id"])
    payload = {"analysis_id": seeded["by_region"], "block_type": "chart", "section_id": section["id"]}
    first = api.post(f"/reports/{report['id']}/analyses", json=payload)
    assert first.status_code == 201, first.text
    second = api.post(f"/reports/{report['id']}/analyses", json=payload)
    assert second.status_code == 200, second.text
    assert second.json()["already_present"] is True
    assert second.json()["block"]["id"] == first.json()["block"]["id"]
    blocks = _detail(api, report["id"])["blocks"]
    assert len(blocks) == 1


def test_duplicate_analysis_block_rejected_but_other_views_allowed(api, seeded):
    report = _report(api, seeded)
    ok = api.post(f"/reports/{report['id']}/blocks", json={"block_type": "chart", "analysis_id": seeded["by_region"]})
    assert ok.status_code == 201
    dup = api.post(f"/reports/{report['id']}/blocks", json={"block_type": "chart", "analysis_id": seeded["by_region"]})
    assert dup.status_code == 409, dup.text
    assert dup.json()["error"]["code"] == "DUPLICATE_ANALYSIS_BLOCK"
    # A different view of the same analysis (table) is a legitimate block.
    table = api.post(f"/reports/{report['id']}/blocks", json={"block_type": "table", "analysis_id": seeded["by_region"]})
    assert table.status_code == 201
    assert len(_detail(api, report["id"])["blocks"]) == 2


# ---------------------------------------------------------------- KPI metric


def test_kpi_metric_selection_is_validated_and_persisted(api, seeded):
    report = _report(api, seeded)
    res = api.post(
        f"/reports/{report['id']}/blocks",
        json={"block_type": "kpi", "analysis_id": seeded["totals"], "configuration": {"metric": "order_count"}},
    )
    assert res.status_code == 201, res.text
    block = res.json()["blocks"][0]
    assert block["configuration"] == {"metric": "order_count"}

    bad = api.patch(f"/reports/{report['id']}/blocks/{block['id']}", json={"configuration": {"metric": "nope"}})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "INVALID_BLOCK_CONFIGURATION"
    text_col = api.patch(f"/reports/{report['id']}/blocks/{block['id']}", json={"configuration": {"metric": "region"}})
    assert text_col.status_code == 422

    ok = api.patch(f"/reports/{report['id']}/blocks/{block['id']}", json={"configuration": {"metric": "total_revenue"}})
    assert ok.status_code == 200, ok.text
    assert _detail(api, report["id"])["blocks"][0]["configuration"] == {"metric": "total_revenue"}


def test_kpi_metric_rejected_for_grouped_results_and_non_kpi_blocks(api, seeded):
    report = _report(api, seeded)
    grouped = api.post(
        f"/reports/{report['id']}/blocks",
        json={"block_type": "kpi", "analysis_id": seeded["by_region"], "configuration": {"metric": "revenue"}},
    )
    assert grouped.status_code == 422, grouped.text
    chart = api.post(
        f"/reports/{report['id']}/blocks",
        json={"block_type": "chart", "analysis_id": seeded["by_region"], "configuration": {"anything": 1}},
    )
    assert chart.status_code == 422, chart.text


# --------------------------------------------------------- text block editing


def test_text_block_edit_persists_and_keeps_variant(api, seeded):
    report = _report(api, seeded)
    summary = _text_block(api, report["id"], "Draft summary.", variant="executive_summary")
    res = api.patch(
        f"/reports/{report['id']}/blocks/{summary['id']}",
        json={"content": {"body": "  Edited by hand.  "}},
    )
    assert res.status_code == 200, res.text
    block = next(b for b in _detail(api, report["id"])["blocks"] if b["id"] == summary["id"])
    assert block["content"]["body"] == "Edited by hand."
    assert block["content"]["variant"] == "executive_summary"

    empty = api.patch(f"/reports/{report['id']}/blocks/{summary['id']}", json={"content": {"body": "   "}})
    assert empty.status_code == 422


# ------------------------------------------------------- optimistic concurrency


def test_stale_block_edit_is_refused(api, seeded):
    report = _report(api, seeded)
    block = _text_block(api, report["id"], "Version one.")
    stamp = block["updated_at"]
    first = api.patch(
        f"/reports/{report['id']}/blocks/{block['id']}",
        json={"content": {"body": "Version two."}, "expected_updated_at": stamp},
    )
    assert first.status_code == 200, first.text
    stale = api.patch(
        f"/reports/{report['id']}/blocks/{block['id']}",
        json={"content": {"body": "Old tab overwrite."}, "expected_updated_at": stamp},
    )
    assert stale.status_code == 409, stale.text
    assert stale.json()["error"]["code"] == "REPORT_EDIT_CONFLICT"
    body = next(b for b in _detail(api, report["id"])["blocks"] if b["id"] == block["id"])["content"]["body"]
    assert body == "Version two."


def test_stale_report_and_section_edits_are_refused(api, seeded):
    report = _report(api, seeded)
    stamp = report["updated_at"]
    assert api.patch(f"/reports/{report['id']}", json={"name": "New", "expected_updated_at": stamp}).status_code == 200
    stale = api.patch(f"/reports/{report['id']}", json={"name": "Older", "expected_updated_at": stamp})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "REPORT_EDIT_CONFLICT"
    assert _detail(api, report["id"])["name"] == "New"

    section = _section(api, report["id"])
    s_stamp = section["updated_at"]
    ok = api.patch(
        f"/reports/{report['id']}/sections/{section['id']}", json={"title": "Sales", "expected_updated_at": s_stamp}
    )
    assert ok.status_code == 200
    stale_section = api.patch(
        f"/reports/{report['id']}/sections/{section['id']}", json={"title": "Old", "expected_updated_at": s_stamp}
    )
    assert stale_section.status_code == 409
    assert _detail(api, report["id"])["sections"][0]["title"] == "Sales"


# ------------------------------------------------- suggested structure (atomic)


def _structure(seeded, *sections):
    return {"sections": [{"title": t, "analysis_ids": ids} for t, ids in sections]}


def test_apply_structure_creates_everything_in_one_request(api, seeded):
    report = _report(api, seeded)
    res = api.post(
        f"/reports/{report['id']}/apply-structure",
        json=_structure(seeded, ("Totals", [seeded["totals"]]), ("Regions", [seeded["by_region"]])),
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["created_sections"] == 2 and body["added_analyses"] == 2
    detail = _detail(api, report["id"])
    assert [s["title"] for s in detail["sections"]] == ["Totals", "Regions"]
    by_section = {b["section_id"]: b["analysis_id"] for b in detail["blocks"]}
    assert set(by_section.values()) == {seeded["totals"], seeded["by_region"]}


def test_apply_structure_with_invalid_reference_writes_nothing(api, seeded, db_session):
    report = _report(api, seeded)
    res = api.post(
        f"/reports/{report['id']}/apply-structure",
        json=_structure(seeded, ("Totals", [seeded["totals"]]), ("Ghost", [str(uuid.uuid4())])),
    )
    assert res.status_code in (404, 422), res.text
    detail = _detail(api, report["id"])
    assert detail["sections"] == [] and detail["blocks"] == []


def test_apply_structure_with_blank_title_writes_nothing(api, seeded):
    report = _report(api, seeded)
    res = api.post(
        f"/reports/{report['id']}/apply-structure",
        json=_structure(seeded, ("Totals", [seeded["totals"]]), ("   ", [seeded["by_region"]])),
    )
    assert res.status_code == 422, res.text
    assert _detail(api, report["id"])["sections"] == []


def test_apply_structure_rolls_back_on_a_mid_write_failure(api, seeded, db_session, monkeypatch):
    from app.reports.service import ReportService

    report = _report(api, seeded)
    calls = {"n": 0}
    original = ReportService._insert_structure_block

    def flaky(self, *args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("simulated database failure")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(ReportService, "_insert_structure_block", flaky)
    res = api.post(
        f"/reports/{report['id']}/apply-structure",
        json=_structure(seeded, ("Totals", [seeded["totals"]]), ("Regions", [seeded["by_region"]])),
    )
    assert res.status_code == 500
    db_session.expire_all()
    assert db_session.query(ReportSection).filter_by(report_id=report["id"]).count() == 0
    assert db_session.query(ReportBlock).filter_by(report_id=report["id"]).count() == 0


def test_apply_structure_dedupes_and_skips_analyses_already_in_report(api, seeded):
    report = _report(api, seeded)
    api.post(f"/reports/{report['id']}/analyses", json={"analysis_id": seeded["totals"], "block_type": "analysis"})
    res = api.post(
        f"/reports/{report['id']}/apply-structure",
        json=_structure(
            seeded,
            ("Regions", [seeded["by_region"], seeded["by_region"]]),
            ("Totals", [seeded["totals"]]),
        ),
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["added_analyses"] == 1
    assert body["skipped_analysis_ids"] == [seeded["totals"]]
    blocks = _detail(api, report["id"])["blocks"]
    assert sorted(b["analysis_id"] for b in blocks) == sorted([seeded["totals"], seeded["by_region"]])


# ------------------------------------------------------------ AI apply guards


def _ai_summary_action(api, report_id, text):
    _AI["ai"] = ScriptedAssistantAI(result={"text": text, "source_analysis_ids": [], "reason": "r"})
    res = api.post(f"/reports/{report_id}/ai/executive-summary", json={})
    assert res.status_code == 200, res.text
    return res.json()


def _report_with_analysis(api, seeded):
    report = _report(api, seeded)
    section = _section(api, report["id"])
    api.post(
        f"/reports/{report['id']}/analyses",
        json={"analysis_id": seeded["by_region"], "block_type": "chart", "section_id": section["id"]},
    )
    return report, section


def test_ai_summary_with_unsupported_claims_cannot_be_applied(api, seeded):
    report, _ = _report_with_analysis(api, seeded)
    action = _ai_summary_action(api, report["id"], "Revenue reached 12.4M this quarter.")
    assert action["result"]["supported"] is False
    res = api.post(f"/reports/{report['id']}/ai/actions/{action['id']}/apply", json={})
    assert res.status_code == 422, res.text
    assert res.json()["error"]["code"] == "AI_ACTION_UNSUPPORTED_CLAIMS"
    detail = _detail(api, report["id"])
    assert not any((b["content"] or {}).get("variant") == "executive_summary" for b in detail["blocks"])
    actions = api.get(f"/reports/{report['id']}/ai/actions").json()["actions"]
    assert actions[0]["status"] == "suggested"


def test_ai_rewrite_with_changed_numbers_cannot_be_applied(api, seeded):
    report, _ = _report_with_analysis(api, seeded)
    block = _text_block(api, report["id"], "North generated 700 of revenue.")
    _AI["ai"] = ScriptedAssistantAI(
        result={"changes": [{"target": block["id"], "new_text": "North generated 999 of revenue.", "source_analysis_ids": []}]}
    )
    action = api.post(f"/reports/{report['id']}/ai/rewrite", json={"audience": "concise"}).json()
    res = api.post(f"/reports/{report['id']}/ai/actions/{action['id']}/apply", json={})
    assert res.status_code == 422, res.text
    assert res.json()["error"]["code"] == "AI_ACTION_UNSUPPORTED_CLAIMS"
    body = next(b for b in _detail(api, report["id"])["blocks"] if b["id"] == block["id"])["content"]["body"]
    assert body == "North generated 700 of revenue."


def test_ai_rewrite_apply_keeps_block_variant_and_provenance(api, seeded):
    report, _ = _report_with_analysis(api, seeded)
    summary = _text_block(api, report["id"], "North generated 700 of revenue.", variant="executive_summary")
    _AI["ai"] = ScriptedAssistantAI(
        result={"changes": [{"target": summary["id"], "new_text": "North led with 700 in revenue.", "source_analysis_ids": []}]}
    )
    action = api.post(f"/reports/{report['id']}/ai/rewrite", json={"audience": "executive"}).json()
    res = api.post(f"/reports/{report['id']}/ai/actions/{action['id']}/apply", json={})
    assert res.status_code == 200, res.text
    block = next(b for b in _detail(api, report["id"])["blocks"] if b["id"] == summary["id"])
    assert block["content"]["body"] == "North led with 700 in revenue."
    assert block["content"]["variant"] == "executive_summary"
    assert block["content"]["ai_action_id"] == action["id"]


def test_ai_text_apply_is_all_or_nothing(api, seeded, db_session):
    report, _ = _report_with_analysis(api, seeded)
    block = _text_block(api, report["id"], "North generated 700 of revenue.")
    action = ReportAIAction(
        report_id=uuid.UUID(report["id"]),
        action_type="rewrite",
        proposed_changes={},
        result={
            "changes": [
                {"target": block["id"], "after": "North led with 700.", "numbers_preserved": True, "claims": []},
                {"target": str(uuid.uuid4()), "after": "Ghost.", "numbers_preserved": True, "claims": []},
            ]
        },
        status="suggested",
    )
    db_session.add(action)
    db_session.commit()
    res = api.post(f"/reports/{report['id']}/ai/actions/{action.id}/apply", json={})
    assert res.status_code in (404, 422), res.text
    body = next(b for b in _detail(api, report["id"])["blocks"] if b["id"] == block["id"])["content"]["body"]
    assert body == "North generated 700 of revenue."
    db_session.expire_all()
    assert db_session.get(ReportAIAction, action.id).status == "suggested"


def test_ai_restructure_apply_is_all_or_nothing(api, seeded, db_session):
    report = _report(api, seeded)
    first = _section(api, report["id"], "First")
    second = _section(api, report["id"], "Second")
    action = ReportAIAction(
        report_id=uuid.UUID(report["id"]),
        action_type="restructure",
        proposed_changes={},
        result={"order": [second["id"], first["id"]], "renames": {str(uuid.uuid4()): "Ghost"}},
        status="suggested",
    )
    db_session.add(action)
    db_session.commit()
    res = api.post(f"/reports/{report['id']}/ai/actions/{action.id}/apply", json={})
    assert res.status_code in (404, 422), res.text
    assert [s["title"] for s in _detail(api, report["id"])["sections"]] == ["First", "Second"]


# ------------------------------------------------------- executive summary


def _summary_blocks(detail):
    return [b for b in detail["blocks"] if (b["content"] or {}).get("variant") == "executive_summary"]


def test_executive_summary_is_one_block_at_report_start_across_paths(api, seeded):
    report, _ = _report_with_analysis(api, seeded)
    _text_block(api, report["id"], "Methodology note.")

    from app.reports.ai_summary import AISummarySuggestion

    _AI["ai"] = ScriptedAssistantAI(result=AISummarySuggestion(summary="North generated 700 in revenue."))
    assert api.post(f"/reports/{report['id']}/generate-summary", json={}).status_code == 200
    action = _ai_summary_action(api, report["id"], "North led regional revenue with 700.")
    applied = api.post(f"/reports/{report['id']}/ai/actions/{action['id']}/apply", json={})
    assert applied.status_code == 200, applied.text

    detail = _detail(api, report["id"])
    summaries = _summary_blocks(detail)
    assert len(summaries) == 1
    assert summaries[0]["content"]["body"] == "North led regional revenue with 700."
    assert summaries[0]["section_id"] is None and summaries[0]["position"] == 0
    top = [b for b in detail["blocks"] if b["section_id"] is None]
    assert top[0]["id"] == summaries[0]["id"]

    # And back again: the deterministic path replaces, never stacks.
    _AI["ai"] = ScriptedAssistantAI(result=AISummarySuggestion(summary="North generated 700 in revenue."))
    assert api.post(f"/reports/{report['id']}/generate-summary", json={}).status_code == 200
    assert len(_summary_blocks(_detail(api, report["id"]))) == 1


def test_ai_summary_apply_collapses_existing_duplicates(api, seeded, db_session):
    report, _ = _report_with_analysis(api, seeded)
    for body in ("Old summary one.", "Old summary two."):
        db_session.add(
            ReportBlock(
                report_id=uuid.UUID(report["id"]),
                block_type="text",
                content={"body": body, "variant": "executive_summary"},
                position=5,
            )
        )
    db_session.commit()
    action = _ai_summary_action(api, report["id"], "North led regional revenue with 700.")
    assert api.post(f"/reports/{report['id']}/ai/actions/{action['id']}/apply", json={}).status_code == 200
    summaries = _summary_blocks(_detail(api, report["id"]))
    assert len(summaries) == 1 and summaries[0]["position"] == 0


def test_ai_summary_is_rechecked_against_the_current_report(api, seeded):
    """A suggestion that was supported when made is refused once the analysis
    backing its numbers has been removed from the report."""
    report, _ = _report_with_analysis(api, seeded)
    action = _ai_summary_action(api, report["id"], "North led regional revenue with 700.")
    assert action["result"]["supported"] is True
    removed = api.delete(f"/reports/{report['id']}/analyses/{seeded['by_region']}")
    assert removed.status_code == 200, removed.text
    res = api.post(f"/reports/{report['id']}/ai/actions/{action['id']}/apply", json={})
    assert res.status_code == 422, res.text
    assert res.json()["error"]["code"] == "AI_ACTION_UNSUPPORTED_CLAIMS"
    assert not _summary_blocks(_detail(api, report["id"]))


def test_ai_conclusion_apply_keeps_a_single_conclusion(api, seeded, db_session):
    report, _ = _report_with_analysis(api, seeded)
    for body in ("Old conclusion one.", "Old conclusion two."):
        db_session.add(
            ReportBlock(
                report_id=uuid.UUID(report["id"]),
                block_type="text",
                content={"body": body, "variant": "conclusion"},
                position=3,
            )
        )
    db_session.commit()
    _AI["ai"] = ScriptedAssistantAI(
        result={"text": "North should stay the focus with 700 in revenue.", "source_analysis_ids": [], "reason": "r"}
    )
    action = api.post(f"/reports/{report['id']}/ai/conclusion", json={}).json()
    res = api.post(f"/reports/{report['id']}/ai/actions/{action['id']}/apply", json={})
    assert res.status_code == 200, res.text
    conclusions = [
        b for b in _detail(api, report["id"])["blocks"] if (b["content"] or {}).get("variant") == "conclusion"
    ]
    assert len(conclusions) == 1
    assert conclusions[0]["content"]["body"] == "North should stay the focus with 700 in revenue."


def test_ai_rewrite_of_text_edited_since_the_suggestion_is_refused(api, seeded):
    report, _ = _report_with_analysis(api, seeded)
    block = _text_block(api, report["id"], "North generated 700 of revenue.")
    _AI["ai"] = ScriptedAssistantAI(
        result={"changes": [{"target": block["id"], "new_text": "North led with 700.", "source_analysis_ids": []}]}
    )
    action = api.post(f"/reports/{report['id']}/ai/rewrite", json={"audience": "concise"}).json()
    edited = api.patch(
        f"/reports/{report['id']}/blocks/{block['id']}", json={"content": {"body": "My own wording, 700."}}
    )
    assert edited.status_code == 200
    res = api.post(f"/reports/{report['id']}/ai/actions/{action['id']}/apply", json={})
    assert res.status_code == 409, res.text
    assert res.json()["error"]["code"] == "REPORT_EDIT_CONFLICT"
    body = next(b for b in _detail(api, report["id"])["blocks"] if b["id"] == block["id"])["content"]["body"]
    assert body == "My own wording, 700."


def test_shared_report_hides_internal_ids_and_keeps_kpi_metric(api, seeded):
    report = _report(api, seeded)
    added = api.post(f"/reports/{report['id']}/analyses", json={"analysis_id": seeded["totals"], "block_type": "kpi"})
    kpi = added.json()["block"]
    assert api.patch(
        f"/reports/{report['id']}/blocks/{kpi['id']}", json={"configuration": {"metric": "order_count"}}
    ).status_code == 200
    action = _ai_summary_action(api, report["id"], "Total revenue was 1000 across 21 orders.")
    assert api.post(f"/reports/{report['id']}/ai/actions/{action['id']}/apply", json={}).status_code == 200
    assert any((b["content"] or {}).get("ai_action_id") for b in _detail(api, report["id"])["blocks"])

    token = api.post(f"/reports/{report['id']}/share", json={}).json()["url"].rsplit("/", 1)[-1]
    public = api.get(f"/shared/reports/{token}")
    assert public.status_code == 200, public.text
    raw = public.text
    assert "ai_action_id" not in raw and "source_analysis_ids" not in raw
    assert action["id"] not in raw and seeded["totals"] not in raw
    blocks = public.json()["blocks"]
    assert next(b for b in blocks if b["block_type"] == "kpi")["kpi_metric"] == "order_count"
    summary = next(b for b in blocks if b["block_type"] == "text")
    assert summary["content"] == {"body": "Total revenue was 1000 across 21 orders.", "variant": "executive_summary"}


def test_prepared_summary_hydrates_after_reload(api, seeded):
    report, section = _report_with_analysis(api, seeded)
    block = _detail(api, report["id"])["blocks"][0]
    res = api.post(
        f"/reports/{report['id']}/blocks/{block['id']}/prepare-summary",
        json={"analysis_id": seeded["by_region"], "section_id": section["id"]},
    )
    assert res.status_code == 200, res.text
    reloaded = _detail(api, report["id"])["blocks"][0]
    assert reloaded["summary"] and reloaded["summary"].startswith("North leads regional revenue.")
    assert reloaded["summary_source_analysis_id"] == seeded["by_region"]
    assert reloaded["evidence"]
    # Hydration is stable: a second reload returns the same presentation.
    assert _detail(api, report["id"])["blocks"][0]["summary"] == reloaded["summary"]


# ---------------------------------------------------------------- safe deletes


def test_deleting_sections_and_reports_never_deletes_datasets_or_analyses(api, seeded, db_session):
    report, section = _report_with_analysis(api, seeded)
    other = _section(api, report["id"], "Keep me")
    _text_block(api, report["id"], "Stays.", section_id=other["id"])

    assert api.delete(f"/reports/{report['id']}/sections/{section['id']}").status_code == 204
    detail = _detail(api, report["id"])
    assert [s["title"] for s in detail["sections"]] == ["Keep me"]
    assert [b["content"]["body"] for b in detail["blocks"]] == ["Stays."]

    assert api.delete(f"/reports/{report['id']}").status_code == 204
    assert api.get(f"/reports/{report['id']}").status_code == 404
    db_session.expire_all()
    assert db_session.get(Dataset, seeded["dataset"].id) is not None
    assert db_session.get(Analysis, uuid.UUID(seeded["by_region"])) is not None
    assert db_session.get(Analysis, uuid.UUID(seeded["totals"])) is not None
    assert db_session.query(ReportBlock).filter_by(report_id=report["id"]).count() == 0


def test_section_endpoints_return_the_section_contract(api, seeded):
    """The builder merges these responses into ReportDetail.sections, so every
    section response must carry exactly the ReportSectionEntry fields."""
    report = _report(api, seeded)
    expected = {"id", "title", "description", "position", "created_at", "updated_at"}
    created = _section(api, report["id"], "A")
    assert set(created) == expected
    other = _section(api, report["id"], "B")
    renamed = api.patch(f"/reports/{report['id']}/sections/{created['id']}", json={"title": "A2"}).json()
    assert set(renamed) == expected and renamed["title"] == "A2"
    reordered = api.post(
        f"/reports/{report['id']}/sections/reorder", json={"section_ids": [other["id"], created["id"]]}
    ).json()
    assert [set(s) for s in reordered] == [expected, expected]
    assert [s["title"] for s in reordered] == ["B", "A2"]
    assert [s["position"] for s in reordered] == [0, 1]


# --------------------------------------------------------- authorization


def _foreign_setup(db_session):
    user_a, ws_a = _user_workspace(db_session, "alice")
    user_b, ws_b = _user_workspace(db_session, "bob")
    ds_a = _dataset(db_session, user_a, ws_a)
    ds_b = _dataset(db_session, user_b, ws_b)
    an_a = _completed_analysis(db_session, ds_a.id, "q", [{"name": "v", "type": "numeric"}], [{"v": 1}])
    an_b = _completed_analysis(db_session, ds_b.id, "q", [{"name": "v", "type": "numeric"}], [{"v": 2}])
    report = Report(dataset_id=ds_a.id, name="Alice report", status="draft")
    db_session.add(report)
    db_session.commit()
    section = ReportSection(report_id=report.id, title="S", position=0)
    db_session.add(section)
    db_session.commit()
    block = ReportBlock(report_id=report.id, section_id=section.id, block_type="kpi", analysis_id=an_a.id, position=0)
    db_session.add(block)
    db_session.commit()
    return user_a, ws_a, user_b, ws_b, ds_a, an_a, an_b, report, section, block


def test_other_workspace_cannot_read_or_change_any_report_part(auth_enabled, client, db_session):
    user_a, ws_a, user_b, ws_b, ds_a, an_a, an_b, report, section, block = _foreign_setup(db_session)
    r, s, b = report.id, section.id, block.id
    _use(client, _context(user_b, ws_b))
    attempts = [
        client.get(f"/reports/{r}"),
        client.patch(f"/reports/{r}", json={"name": "stolen"}),
        client.delete(f"/reports/{r}"),
        client.post(f"/reports/{r}/sections", json={"title": "x"}),
        client.patch(f"/reports/{r}/sections/{s}", json={"title": "x"}),
        client.delete(f"/reports/{r}/sections/{s}"),
        client.post(f"/reports/{r}/sections/reorder", json={"section_ids": [str(s)]}),
        client.post(f"/reports/{r}/blocks", json={"block_type": "divider"}),
        client.patch(f"/reports/{r}/blocks/{b}", json={"width": 2}),
        client.delete(f"/reports/{r}/blocks/{b}"),
        client.post(f"/reports/{r}/analyses", json={"analysis_id": str(an_a.id)}),
        client.post(f"/reports/{r}/apply-structure", json={"sections": [{"title": "x", "analysis_ids": []}]}),
        client.get(f"/reports/{r}/analyses"),
        client.post(f"/reports/{r}/duplicate"),
    ]
    assert [a.status_code for a in attempts] == [404] * len(attempts)
    assert client.get("/reports").json()["reports"] == []

    db_session.expire_all()
    assert db_session.get(Report, r).name == "Alice report"
    assert db_session.get(ReportSection, s) is not None
    assert db_session.get(ReportBlock, b) is not None


def test_analysis_from_another_workspace_is_not_found(auth_enabled, client, db_session):
    """An analysis id in a request body is authorized like a path id: a
    foreign one is indistinguishable from a missing one (no id probing)."""
    user_a, ws_a, user_b, ws_b, ds_a, an_a, an_b, report, section, block = _foreign_setup(db_session)
    _use(client, _context(user_a, ws_a))
    for res in (
        client.post(f"/reports/{report.id}/analyses", json={"analysis_id": str(an_b.id)}),
        client.post(f"/reports/{report.id}/blocks", json={"block_type": "chart", "analysis_id": str(an_b.id)}),
        client.post(
            f"/reports/{report.id}/apply-structure",
            json={"sections": [{"title": "x", "analysis_ids": [str(an_b.id)]}]},
        ),
    ):
        assert res.status_code == 404, res.text
        assert res.json()["error"]["code"] == "ANALYSIS_NOT_FOUND"
    db_session.expire_all()
    assert db_session.query(ReportBlock).filter_by(report_id=report.id).count() == 1


def test_viewer_cannot_change_report_structure(auth_enabled, client, db_session):
    from app.models import User, WorkspaceMember

    user_a, ws_a, user_b, ws_b, ds_a, an_a, an_b, report, section, block = _foreign_setup(db_session)
    viewer = User(email=f"viewer-{uuid.uuid4().hex[:6]}@example.com", display_name="Viewer", is_active=True)
    db_session.add(viewer)
    db_session.flush()
    db_session.add(WorkspaceMember(workspace_id=ws_a.id, user_id=viewer.id, role="viewer"))
    db_session.commit()
    _use(client, _context(viewer, ws_a, role="viewer"))
    assert client.get(f"/reports/{report.id}").status_code == 200
    for res in (
        client.post(f"/reports/{report.id}/sections", json={"title": "x"}),
        client.patch(f"/reports/{report.id}/blocks/{block.id}", json={"width": 2}),
        client.delete(f"/reports/{report.id}/sections/{section.id}"),
        client.post(f"/reports/{report.id}/apply-structure", json={"sections": [{"title": "x", "analysis_ids": []}]}),
        client.delete(f"/reports/{report.id}"),
    ):
        assert res.status_code == 403, res.text
