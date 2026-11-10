"""Mock OpenAI-compatible AI server for local E2E testing (Phase 23).

Returns a canned AIModelAnalysis for the modeling call and a valid
SQLGenerationResult for analysis calls. NOT used by the app or tests -- purely
a local development aid so the full pipeline can be exercised without a real
AI provider. Run with:

    backend/.venv/Scripts/python.exe scripts/mock_ai_server.py
"""

import json
import os
import re
from http.server import BaseHTTPRequestHandler, HTTPServer

# Physical dataset table names for generated analysis SQL (set by the E2E
# harness; defaults match the phase-23 E2E fixture naming convention).
ORDERS_TABLE = os.environ.get("MOCK_ORDERS_TABLE", "souly_e2e_orders")
CUSTOMERS_TABLE = os.environ.get("MOCK_CUSTOMERS_TABLE", "souly_e2e_customers")

ANALYSIS = {
    "tables": [
        {"table_name": "Orders", "suggested_role": "fact", "confidence": 0.94},
        {"table_name": "Customers", "suggested_role": "dimension", "confidence": 0.97},
        {"table_name": "Products", "suggested_role": "dimension", "confidence": 0.95},
    ],
    "relationships": [
        {
            "from_table": "Orders",
            "from_column": "customer_id",
            "to_table": "Customers",
            "to_column": "customer_id",
            "cardinality": "many_to_one",
            "confidence": 0.96,
            "reason": "Order customer ids map to unique customers.",
        },
        {
            "from_table": "Orders",
            "from_column": "product_id",
            "to_table": "Products",
            "to_column": "product_id",
            "cardinality": "many_to_one",
            "confidence": 0.95,
            "reason": "Order product ids map to unique products.",
        },
    ],
    "measures": [
        {"name": "Total Revenue", "expression": "SUM(Orders.revenue)", "table": "Orders", "confidence": 0.95},
        {"name": "Total Quantity", "expression": "SUM(Orders.quantity)", "table": "Orders", "confidence": 0.9},
    ],
    "dimensions": [
        {"name": "Customer Region", "expression": "Customers.region", "table": "Customers", "confidence": 0.93}
    ],
    "semantic_types": [
        {"table": "Orders", "column": "revenue", "semantic_type": "measure", "confidence": 0.9},
        {"table": "Customers", "column": "region", "semantic_type": "category", "confidence": 0.88},
    ],
    "date_fields": [
        {"table": "Orders", "column": "order_date", "confidence": 0.98}
    ],
    "model_type": {"suggested": "star", "confidence": 0.91},
}

SQL_RESULT = {
    "supported": True,
    "analysis_type": "aggregation",
    "confidence": 0.9,
    "sql": None,  # filled per-request from the question
    "clarification_needed": False,
    "clarification_question": None,
}


def sql_for(question: str) -> str:
    q = question.lower()
    single = os.environ.get("MOCK_SINGLE_TABLE")
    if single:
        # Single-table fixture (Phase 24/25 E2E): revenue by region or month.
        if "month" in q:
            return (
                f'SELECT "month" AS "Month", SUM("revenue") AS "Revenue" '
                f'FROM "{ORDERS_TABLE}" GROUP BY "month" ORDER BY "Month"'
            )
        return (
            f'SELECT "region" AS "Region", SUM("revenue") AS "Revenue" '
            f'FROM "{ORDERS_TABLE}" GROUP BY "region" ORDER BY "Region"'
        )
    if "region" in q:
        return (
            f'SELECT c."region" AS "Region", SUM(o."revenue") AS "Revenue" '
            f'FROM "{ORDERS_TABLE}" o JOIN "{CUSTOMERS_TABLE}" c '
            f'ON o."customer_id" = c."customer_id" GROUP BY c."region" ORDER BY "Region"'
        )
    return f'SELECT COUNT(*) AS "Orders" FROM "{ORDERS_TABLE}"'


# Phase 25: AI Analyst investigation plan (AIPlanOutput) for the E2E fixture
# dataset (region, product, revenue, orders, month).
ANALYST_PLAN = {
    "investigation_goal": "Understand regional revenue performance",
    "steps": [
        {
            "title": "Revenue by Region",
            "objective": "Compare revenue across regions",
            "step_type": "segmentation",
            "question": "What is revenue by region?",
            "required_fields": ["revenue", "region"],
            "depends_on": [],
        },
        {
            "title": "Monthly Revenue Trend",
            "objective": "Compare revenue by month",
            "step_type": "trend",
            "question": "What is revenue by month?",
            "required_fields": ["revenue", "month"],
            "depends_on": [],
        },
    ],
}

# Phase 25: evidence-validated insights (AIInsightResponse). The statement's
# numbers must trace to the executed result to classify as "verified".
INSIGHT_RESULT = {
    "summary": "North generated the most revenue (700) of any region.",
    "key_insights": [
        {
            "type": "ranking",
            "title": "North leads",
            "statement": "North generated 700 in revenue, ahead of the other regions.",
            "confidence": 0.9,
        }
    ],
    "generated": True,
}


REPORT_TEXT = {
    "text": "North generated 700 in revenue, ahead of South and East at 150 each.",
    "source_analysis_ids": [],
    "reason": "Grounded in the report's verified regional revenue analysis.",
}

REPORT_REWRITE = {
    "changes": [],  # filled per-request to echo the block id
    "reason": "Simpler wording, same numbers.",
}

REPORT_RESTRUCTURE = {
    "section_ids": [],  # filled per-request from the listed sections
    "renames": {},
    "reason": "Groups revenue sections first.",
}

REPORT_SUGGESTIONS = {
    "suggestions": [
        {
            "type": "missing_analysis",
            "title": "Average Order Value",
            "reason": "The report contains revenue and order counts, so AOV may add context.",
        }
    ],
    "reason": "Coverage gap analysis.",
}

REPORT_CHECK = {
    "evidence_status": "complete",
    "structure_status": "attention",
    "readability_status": "complete",
    "coverage_status": "complete",
    "observations": [],
}


def report_action_response(user_prompt: str, system_prompt: str) -> dict | None:
    """Detects the AI Report Assistant task from the prompt and returns the
    matching structured payload (or None for non-report calls)."""
    if "report-writing assistant" not in system_prompt and "report assistant" not in system_prompt \
            and "report-structuring assistant" not in system_prompt and "analysis advisor" not in system_prompt:
        return None

    def block_ids() -> list[str]:
        return re.findall(r"block ([0-9a-f-]{36})", user_prompt)

    def section_ids() -> list[str]:
        return re.findall(r"section_id=([0-9a-f-]{36})", user_prompt)

    if "TASK: Rewrite" in user_prompt:
        ids = block_ids()
        return {
            "changes": [
                {"target": i, "new_text": f"Region North leads with 700 in revenue.", "source_analysis_ids": []}
                for i in ids[:1]
            ],
            "reason": "Simpler wording, same numbers.",
        }
    if "TASK: Propose a better section order" in user_prompt:
        ids = section_ids()
        return {"section_ids": list(reversed(ids)), "renames": {ids[0]: "Revenue Overview"} if ids else {}, "reason": "Revenue first."}
    if "TASK: Suggest up to 5 useful missing analyses" in user_prompt:
        return REPORT_SUGGESTIONS
    if "TASK: Assess this report's" in user_prompt:
        return REPORT_CHECK
    if "TASK: Fulfil the request" in user_prompt:
        return {**REPORT_TEXT, "target": "report.executive_summary"}
    return REPORT_TEXT


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        messages = body.get("messages", [])
        user_prompt = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")
        system_prompt = next((m["content"] for m in messages if m.get("role") == "system"), "")

        if "AI Analyst planner" in system_prompt:
            # Phase 25: the investigation planner. The adaptive follow-up call
            # answers with an empty steps list (= evidence is sufficient); the
            # initial plan call returns the fixture plan.
            if "TASK: Decide whether" in user_prompt:
                content = json.dumps({"steps": []})
            else:
                content = json.dumps(ANALYST_PLAN)
        elif "business analysis explanation layer" in system_prompt:
            content = json.dumps(INSIGHT_RESULT)
        elif "data modeling expert" in system_prompt:
            content = json.dumps(ANALYSIS)
        elif "plan" in system_prompt.lower() and "analysis" in system_prompt.lower() and "SQL" not in system_prompt:
            # Planner fallback: rank revenue by region (Phase 24 E2E fixture).
            content = json.dumps(
                {
                    "analysis_type": "ranking",
                    "confidence": 0.9,
                    "metric_columns": ["revenue"],
                    "group_by_columns": ["region"],
                }
            )
        else:
            report_action = report_action_response(user_prompt, system_prompt)
            if report_action is not None:
                content = json.dumps(report_action)
            else:
                m = re.search(r"question[:\s]+(.+)", user_prompt, re.IGNORECASE)
                question = m.group(1)[:200] if m else user_prompt[:200]
                content = json.dumps({**SQL_RESULT, "sql": sql_for(question)})

        resp = json.dumps(
            {
                "id": "chatcmpl-mock",
                "object": "chat.completion",
                "created": 0,
                "model": "mock",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(resp)))
        self.end_headers()
        self.wfile.write(resp)

    def log_message(self, *args):  # quiet
        pass


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 8971), Handler).serve_forever()
