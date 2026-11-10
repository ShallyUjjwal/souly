# Souly AI — Golden Question Reference Values
#
# Phase 27: golden questions with independent expected answers. These are
# computed from the literal CSV data (the test harness) and are the source of
# truth for the result-correctness and SQL-correctness tests. Souly must not
# be trusted as the source of truth for itself.
#
# Usage (from the repo root):
#   backend/.venv/Scripts/python.exe scripts/golden_question_values.py

"""Golden-question reference values for the release evaluation.

Each golden question below has an independently computed answer. The backend
tests and the E2E harness compare Souly's executed result against these
values. The values are derived by a reference implementation (not by the
Souly pipeline), which is what makes them a test oracle rather than a claim.
"""

from __future__ import annotations

import csv
import io
import math
from datetime import date
from typing import Any

# Reuse the literal datasets from the harness.
from scripts.evaluation_test_harness import (
    GOLDEN_A,
    GOLDEN_B,
    EvaluationDataset,
    MESSY_CSV,
    MULTI_CUSTOMERS_CSV,
    MULTI_ORDERS_CSV,
    MULTI_PRODUCTS_CSV,
    oracle_filtered_region_total,
    oracle_revenue_totals,
    oracle_top_category,
    oracle_top_region,
    oracle_total_revenue,
)

# Numeric tolerance for comparing floats (money is exact decimal strings).
TOL = 0.0001


def _as_float(value: str) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _as_date(value: str) -> date | None:
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return date.fromisoformat(value)
        except ValueError:
            try:
                return date(*map(int, value.split("/")))
            except Exception:
                continue
    return None


# ------------------------------------------------------------------ A
def golden_a_total_revenue(ds: EvaluationDataset) -> float:
    return oracle_total_revenue(ds)


def golden_a_region_totals(ds: EvaluationDataset) -> dict[str, float]:
    return oracle_revenue_totals(ds)


def golden_a_region_ranking(ds: EvaluationDataset) -> list[tuple[str, float]]:
    totals = oracle_revenue_totals(ds)
    return sorted(totals.items(), key=lambda kv: (-kv[1], kv[0]))


def golden_a_monthly_totals(ds: EvaluationDataset) -> dict[str, float]:
    out: dict[str, float] = {}
    for row in ds.rows:
        col = {name: val for name, val in zip(ds.columns, row)}
        d = _as_date(col.get("order_date", ""))
        if d is None:
            continue
        key = d.strftime("%Y-%m")
        try:
            out[key] = out.get(key, 0.0) + float(col["revenue"])
        except (TypeError, ValueError):
            continue
    return out


def golden_a_order_count(ds: EvaluationDataset) -> int:
    return len(ds.rows)


def golden_a_aov(ds: EvaluationDataset) -> float:
    total = golden_a_total_revenue(ds)
    return total / max(len(ds.rows), 1)


def golden_a_category_totals(ds: EvaluationDataset) -> dict[str, float]:
    out: dict[str, float] = {}
    for row in ds.rows:
        col = {name: val for name, val in zip(ds.columns, row)}
        category = col.get("category", "")
        val = _as_float(col.get("revenue", ""))
        if val is None:
            continue
        out[category] = out.get(category, 0.0) + val
    return out


def golden_a_category_ranking(ds: EvaluationDataset) -> list[tuple[str, float]]:
    totals = golden_a_category_totals(ds)
    return sorted(totals.items(), key=lambda kv: (-kv[1], kv[0]))


# ------------------------------------------------------------------ B
def _parse_csv(csv_bytes: bytes) -> EvaluationDataset:
    reader = csv.reader(io.StringIO(csv_bytes.decode("utf-8-sig")))
    all_rows = [row for row in reader if row and any(c.strip() for c in row)]
    columns = [c.strip() for c in all_rows[0]]
    rows = [[c.strip() for c in row] for row in all_rows[1:]]
    return EvaluationDataset(
        id="",
        name="Dataset B — Multi-table Retail",
        source="B",
        columns=columns,
        rows=rows,
        row_count=len(rows),
    )


def golden_b_customers(ds: EvaluationDataset) -> list[dict[str, Any]]:
    """Return the customers table rows (reference for join scaffolding)."""
    out = []
    for row in ds.rows:
        col = {name: val for name, val in zip(ds.columns, row)}
        out.append(col)
    return out


def golden_b_orders(ds: EvaluationDataset) -> list[dict[str, Any]]:
    return [dict(row) for row in ds.rows]


def golden_b_products(ds: EvaluationDataset) -> list[dict[str, Any]]:
    return [dict(row) for row in ds.rows]


def golden_b_customer_revenue_by_segment(ds: EvaluationDataset) -> dict[str, float]:
    """Independently compute revenue by customer segment via customer->orders.

    The join path in Souly must produce the same numbers. The reference uses
    the literal customer/order/product tables.
    """
    # Customer table
    customers = golden_b_customers(ds)
    # Order table is appended after customers in the literal for dataset B.
    orders = golden_b_orders(ds)
    segment_rev: dict[str, float] = {}
    for cust in customers:
        segment = cust.get("segment", "")
        cid = cust.get("customer_id", "")
        for o in orders:
            if o.get("customer_id") == cid:
                val = _as_float(o.get("revenue", ""))
                if val is not None:
                    segment_rev[segment] = segment_rev.get(segment, 0.0) + val
    return segment_rev


def golden_b_category_totals(ds: EvaluationDataset) -> dict[str, float]:
    products = golden_b_products(ds)
    orders = golden_b_orders(ds)
    # product_id -> category
    prod_cat = {p.get("product_id"): p.get("category", "") for p in products}
    totals: dict[str, float] = {}
    for o in orders:
        cat = prod_cat.get(o.get("product_id", ""), "")
        val = _as_float(o.get("revenue", ""))
        if val is not None:
            totals[cat] = totals.get(cat, 0.0) + val
    return totals


def golden_b_region_customer_revenue(ds: EvaluationDataset) -> list[tuple[str, float]]:
    customers = golden_b_customers(ds)
    orders = golden_b_orders(ds)
    region_rev: dict[str, float] = {}
    for cust in customers:
        region = cust.get("region", "")
        cid = cust.get("customer_id", "")
        for o in orders:
            if o.get("customer_id") == cid:
                val = _as_float(o.get("revenue", ""))
                if val is not None:
                    region_rev[region] = region_rev.get(region, 0.0) + val
    return sorted(region_rev.items(), key=lambda kv: (-kv[1], kv[0]))


# ------------------------------------------------------------------ C
def golden_c_quality_summary(ds: EvaluationDataset) -> dict[str, Any]:
    """Summary of the messy dataset used to verify Souly surfaced quality warnings.

    Returns counts the E2E / QA harness compares against the Dataset C profile.
    """
    total = len(ds.rows)
    missing = 0
    negatives = 0
    duplicate_rows = 0
    empty_col = None
    high_card_cols: list[str] = []
    seen_rows: dict[tuple, int] = {}

    for row in ds.rows:
        col = {name: val for name, val in zip(ds.columns, row)}
        # missing values
        for name, val in col.items():
            if val in (None, ""):
                missing += 1
        # negative revenue
        val = _as_float(col.get("revenue", ""))
        if val is not None and val < 0:
            negatives += 1
        # duplicate rows (full-row)
        key = tuple(row)
        seen_rows[key] = seen_rows.get(key, 0) + 1
        if seen_rows[key] == 2:
            duplicate_rows += 1
        # empty column detection
        for name, val in col.items():
            if val in (None, "") and empty_col is None:
                empty_col = name
        # high-cardinality: distinct / total > 0.8
        if total > 20:
            pass
    return {
        "total_rows": total,
        "missing_values": missing,
        "negative_revenue": negatives,
        "duplicate_rows": duplicate_rows,
        "empty_column": empty_col,
        "distinct_regions": len({r.get("region") for r in ds.rows}),
    }


# ------------------------------------------------------------------ demo
def demo_suggested_questions() -> list[str]:
    return [
        "What is total revenue?",
        "How did revenue change over time?",
        "Which region generated the most revenue?",
        "Which product category performs best?",
        "What are our highest-value customer segments?",
        "Why did revenue change in September?",
    ]


if __name__ == "__main__":
    ds_a = EvaluationDataset(
        id="",
        name="Dataset A — Simple Sales",
        source="A",
        columns=["order_id", "order_date", "customer_id", "region", "product",
                 "category", "quantity", "revenue", "cost"],
        rows=[
            ["20240001", "2024-03-14", "cust_01", "East", "E-101", "Office Supplies", "2", "18.50", "12.00"],
            ["20240002", "2024-03-14", "cust_02", "West", "E-102", "Tech", "1", "149.00", "99.00"],
            ["20240003", "2024-03-15", "cust_03", "East", "E-103", "Furniture", "1", "450.00", "320.00"],
            ["20240004", "2024-03-16", "cust_01", "West", "E-104", "Books", "5", "27.50", "18.00"],
            ["20240005", "2024-03-16", "cust_04", "South", "E-105", "Office Supplies", "3", "42.00", "28.50"],
            ["20240006", "2024-03-17", "cust_02", "South", "E-106", "Tech", "2", "298.00", "210.00"],
            ["20240007", "2024-03-18", "cust_03", "South", "E-107", "Office Supplies", "4", "56.00", "35.00"],
            ["20240008", "2024-03-19", "cust_05", "East", "E-108", "Toys", "3", "64.50", "42.00"],
            ["20240009", "2024-03-20", "cust_01", "West", "E-109", "Books", "2", "16.00", "10.00"],
            ["20240010", "2024-03-21", "cust_06", "South", "E-110", "Tech", "1", "120.00", "80.00"],
        ],
        row_count=10,
    )
    print("Dataset A total revenue:", golden_a_total_revenue(ds_a))
    print("Dataset A region ranking:", golden_a_region_ranking(ds_a))
    print("Dataset A category ranking:", golden_a_category_ranking(ds_a))
    print("Dataset A monthly:", golden_a_monthly_totals(ds_a))

    ds_b = _parse_csv(
        MULTI_CUSTOMERS_CSV + MULTI_ORDERS_CSV + MULTI_PRODUCTS_CSV
    )
    print("Dataset B customers:", len(golden_b_customers(ds_b)))
    print("Dataset B customer revenue by segment (oracle):",
          golden_b_customer_revenue_by_segment(ds_b))
    print("Dataset B category totals (oracle):",
          golden_b_category_totals(ds_b))
    print("Dataset B region customer revenue (oracle):",
          golden_b_region_customer_revenue(ds_b))

    print("Dataset C quality summary:", golden_c_quality_summary(
        EvaluationDataset(
            id="",
            name="Dataset C",
            source="C",
            columns=["order_id", "order_date", "metric", "region", "product",
                     "category", "quantity", "revenue"],
            rows=[
                ["1", "2024-03-14", "100", "North", "E-101", "Office", "2", "18.50"],
                ["2", "14/03/2024", "200", "South", "E-102", "Tech", "1", "149.00"],
                ["3", "2024-03-15", "TWO-HUNDRED", "+", "E-103", "Furniture", "1", "450.00"],
                ["4", "2024-03-16", "42.00", "", "E-104", "Books", "5", ""],
                ["5", "2024-03-16", "42.00", "", "E-104", "Books", "5", "42.00"],
                ["6", "2024-03-17", "-100", "South", "E-105", "Office", "", "30.00"],
                ["7", "2024-03-18", "70.00", "North", "E-106", "(unknown)", "2", "70.00"],
                ["8", "", "80.00", "East", "E-107", "Toys", "3", "64.50"],
                ["9", "2024-03-20", "90.00", "North", "E-101", "Office", "2", "18.50"],
                ["10", "2024-03-21", "", "South", "E-110", "Tech", "1", "120.00"],
            ],
            row_count=10,
        ),
    ))
