"""Phase 1B acceptance dataset builder for Souly.

Creates a deterministic 120-row sales CSV and independently computes the ten
acceptance answers by RE-READING the written file with the standard-library
`csv` module + `Decimal` (a separate code path from the generator below).

Run with the backend interpreter:
    backend/.venv/Scripts/python.exe qa/phase1b/build_phase1b_dataset.py

Outputs (all inside qa/phase1b/, never application source):
    sales_orders_phase1b.csv
    expected_answers.json
    expected_answers.md

Money rule: every row is stored in whole cents, so all sums are exact.
Rounding is ROUND_HALF_UP to 2 dp for derived ratios/per-order values.
"""

from __future__ import annotations

import csv
import json
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent
CSV_PATH = OUT_DIR / "sales_orders_phase1b.csv"
JSON_PATH = OUT_DIR / "expected_answers.json"
MD_PATH = OUT_DIR / "expected_answers.md"

ROW_COUNT = 120

COLUMNS = [
    "order_id",
    "order_date",
    "region",
    "product",
    "channel",
    "units",
    "unit_price",
    "revenue",
    "cost",
    "order_status",
]

REGIONS = ["North", "South", "East", "West"]
CHANNELS = ["Online", "Retail", "Partner"]
# product -> (base unit price, price steps of 5.00, unit-cost ratios)
PRODUCTS = {
    "Aurora Desk Lamp": (45, 11, ["0.55", "0.60", "0.65", "0.70"]),
    "Nimbus Chair": (120, 29, ["0.55", "0.60", "0.65", "0.70"]),
    "Vertex Monitor": (210, 43, ["0.55", "0.60", "0.65", "0.70"]),
    "Orbit Keyboard": (65, 16, ["0.55", "0.60", "0.65", "0.70"]),
}
PRODUCT_NAMES = list(PRODUCTS)


class Rng:
    """SplitMix64 — deterministic across Python versions and platforms.

    A plain LCG was rejected here deliberately: its low-order bits cycle with a
    period of 2, so consecutive `next_int(4)` draws are correlated and columns
    like region/product end up statistically locked together. SplitMix64 mixes
    every bit, so regenerating this file always yields identical, independent
    looking data.
    """

    _MASK = (1 << 64) - 1

    def __init__(self, seed: int) -> None:
        self._state = seed & self._MASK

    def next_int(self, bound: int) -> int:
        self._state = (self._state + 0x9E3779B97F4A7C15) & self._MASK
        z = self._state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & self._MASK
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & self._MASK
        z ^= z >> 31
        return z % bound


def money(value: Decimal) -> str:
    return str(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def build_rows(seed: int) -> list[dict[str, str]]:
    rng = Rng(seed)
    rows: list[dict[str, str]] = []
    for i in range(ROW_COUNT):
        month = i // 10 + 1  # 10 orders per month, Jan..Dec 2025
        day = 1 + rng.next_int(28)
        region = REGIONS[rng.next_int(len(REGIONS))]
        product = PRODUCT_NAMES[rng.next_int(len(PRODUCT_NAMES))]
        channel = CHANNELS[rng.next_int(len(CHANNELS))]
        units = 1 + rng.next_int(8)

        base, steps, ratios = PRODUCTS[product]
        price = Decimal(base + 5 * rng.next_int(steps))
        cost_ratio = Decimal(ratios[rng.next_int(len(ratios))])

        # Every 7th order is cancelled: kept in the file so cancellation counts
        # are answerable, with booked revenue and cost both zeroed below.
        cancelled = i % 7 == 0

        if cancelled:
            revenue = Decimal("0.00")
            cost = Decimal("0.00")
        else:
            revenue = (price * units).quantize(Decimal("0.01"))
            cost = (revenue * cost_ratio).quantize(Decimal("0.01"))

        rows.append(
            {
                "order_id": f"SO-{1001 + i}",
                "order_date": f"2025-{month:02d}-{day:02d}",
                "region": region,
                "product": product,
                "channel": channel,
                "units": str(units),
                "unit_price": money(price),
                "revenue": money(revenue),
                "cost": money(cost),
                "order_status": "cancelled" if cancelled else "completed",
            }
        )
    return rows


def write_csv(rows: list[dict[str, str]]) -> None:
    with CSV_PATH.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def pct(numerator: Decimal, denominator: Decimal) -> str:
    if denominator == 0:
        return "0.00"
    return money(numerator / denominator * Decimal(100))


def compute_expected() -> dict:
    """Independent verification: read the CSV back and aggregate with Decimal."""
    with CSV_PATH.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    assert rows, "CSV is empty"
    assert list(rows[0].keys()) == COLUMNS, "unexpected header"

    total_revenue = Decimal("0")
    total_cost = Decimal("0")
    cancelled = 0
    completed = 0
    units_completed = 0
    units_all = 0
    by_region: dict[str, Decimal] = {}
    by_product: dict[str, Decimal] = {}
    by_channel: dict[str, Decimal] = {}
    by_month: dict[str, Decimal] = {}

    for row in rows:
        revenue = Decimal(row["revenue"])
        cost = Decimal(row["cost"])
        units = int(row["units"])
        total_revenue += revenue
        total_cost += cost
        units_all += units
        by_region[row["region"]] = by_region.get(row["region"], Decimal("0")) + revenue
        by_product[row["product"]] = by_product.get(row["product"], Decimal("0")) + revenue
        by_channel[row["channel"]] = by_channel.get(row["channel"], Decimal("0")) + revenue
        by_month[row["order_date"][:7]] = by_month.get(row["order_date"][:7], Decimal("0")) + revenue
        if row["order_status"] == "cancelled":
            cancelled += 1
        elif row["order_status"] == "completed":
            completed += 1
            units_completed += units

    total_orders = len(rows)
    profit = total_revenue - total_cost
    top_region = max(by_region, key=lambda k: by_region[k])
    top_product = max(by_product, key=lambda k: by_product[k])
    top_channel = max(by_channel, key=lambda k: by_channel[k])
    top_month = max(by_month, key=lambda k: by_month[k])

    return {
        "row_count": total_orders,
        "completed_orders": completed,
        "cancelled_orders": cancelled,
        "total_revenue": money(total_revenue),
        "total_cost": money(total_cost),
        "total_profit": money(profit),
        "profit_margin_pct": pct(profit, total_revenue),
        "average_order_value_completed": money(total_revenue / Decimal(completed)),
        "average_order_value_all_orders": money(total_revenue / Decimal(total_orders)),
        "cancellation_rate_pct": pct(Decimal(cancelled), Decimal(total_orders)),
        "units_completed": units_completed,
        "units_all_orders": units_all,
        "revenue_by_region": {k: money(v) for k, v in sorted(by_region.items())},
        "top_region": {"name": top_region, "revenue": money(by_region[top_region])},
        "revenue_by_product": {k: money(v) for k, v in sorted(by_product.items())},
        "top_product": {"name": top_product, "revenue": money(by_product[top_product])},
        "revenue_by_channel": {k: money(v) for k, v in sorted(by_channel.items())},
        "top_channel": {"name": top_channel, "revenue": money(by_channel[top_channel])},
        "revenue_by_month": {k: money(v) for k, v in sorted(by_month.items())},
        "top_month": {"month": top_month, "revenue": money(by_month[top_month])},
    }


BASE_SEED = 20261124


def invariant_failures(answers: dict) -> list[str]:
    """Reject a seed whose group totals collide.

    If two different questions (e.g. revenue by region and revenue by product)
    produced the same headline number, a wrong grouping could still look
    correct. Ties at the top are rejected for the same reason.
    """
    failures: list[str] = []
    for label, bucket in (
        ("region", answers["revenue_by_region"]),
        ("product", answers["revenue_by_product"]),
        ("channel", answers["revenue_by_channel"]),
        ("month", answers["revenue_by_month"]),
    ):
        totals = list(bucket.values())
        top = max(totals)
        if totals.count(top) > 1:
            failures.append(f"tie for the top {label} total ({top})")

    headline = {
        "top_region": answers["top_region"]["revenue"],
        "top_product": answers["top_product"]["revenue"],
        "top_channel": answers["top_channel"]["revenue"],
        "top_month": answers["top_month"]["revenue"],
        "total_revenue": answers["total_revenue"],
    }
    if len(set(headline.values())) != len(headline):
        failures.append(f"colliding headline totals: {headline}")
    return failures


def main() -> None:
    answers: dict = {}
    seed = BASE_SEED
    for candidate in range(BASE_SEED, BASE_SEED + 50):
        seed = candidate
        write_csv(build_rows(candidate))
        answers = compute_expected()
        if not invariant_failures(answers):
            break
    else:  # pragma: no cover - 50 deterministic seeds is ample
        raise SystemExit("no seed produced distinct group totals")

    write_csv(build_rows(seed))  # rewrite for the chosen seed (idempotent)
    answers = compute_expected()
    assert not invariant_failures(answers), invariant_failures(answers)

    # Sanity: the file on disk must round-trip to exactly ROW_COUNT data rows.
    with CSV_PATH.open("r", encoding="utf-8", newline="") as handle:
        persisted = sum(1 for _ in csv.DictReader(handle))
    assert persisted == ROW_COUNT, f"expected {ROW_COUNT} rows, found {persisted}"

    payload = {
        "dataset": {
            "file": CSV_PATH.name,
            "rows": ROW_COUNT,
            "columns": COLUMNS,
            "generator": f"deterministic SplitMix64, seed {seed} (first seed with distinct group totals)",
            "seed": seed,
            "money_unit": "2-dp decimals (cents)",
        },
        "definitions": {
            "revenue": (
                "Booked revenue. Cancelled orders are present in the file with "
                "revenue = 0.00 and cost = 0.00, so any SUM over revenue is "
                "already net of cancellations."
            ),
            "cost": "Booked cost of goods for completed orders; 0.00 when cancelled.",
            "units": "Ordered units. For 'units sold', count completed orders only.",
            "profit": "revenue - cost (equals SUM(revenue) - SUM(cost)).",
            "profit_margin_pct": "profit / revenue * 100.",
            "average_order_value": "revenue / number of COMPLETED orders.",
            "cancellation_rate_pct": "cancelled orders / all orders * 100.",
            "rounding": "ROUND_HALF_UP to 2 dp for all derived values.",
        },
        "questions": [
            {
                "id": 1,
                "question": "What is the total revenue?",
                "expected": answers["total_revenue"],
                "sql_equivalent": "SELECT SUM(revenue) FROM <table>",
            },
            {
                "id": 2,
                "question": "How many orders are in this dataset?",
                "expected": answers["row_count"],
                "sql_equivalent": "SELECT COUNT(*) FROM <table>",
            },
            {
                "id": 3,
                "question": (
                    "How many orders were cancelled, and what percentage of all "
                    "orders is that?"
                ),
                "expected": {
                    "cancelled_orders": answers["cancelled_orders"],
                    "cancellation_rate_pct": answers["cancellation_rate_pct"],
                },
                "sql_equivalent": (
                    "SELECT COUNT(*) FILTER (WHERE order_status='cancelled'), "
                    "100.0*COUNT(*) FILTER (WHERE order_status='cancelled')/COUNT(*) FROM <table>"
                ),
            },
            {
                "id": 4,
                "question": "What is the total revenue by region?",
                "expected": answers["revenue_by_region"],
                "also": {"top_region": answers["top_region"]},
                "sql_equivalent": "SELECT region, SUM(revenue) FROM <table> GROUP BY region",
            },
            {
                "id": 5,
                "question": "Which product generated the most revenue, and how much?",
                "expected": answers["top_product"],
                "also": {"revenue_by_product": answers["revenue_by_product"]},
                "sql_equivalent": (
                    "SELECT product, SUM(revenue) AS r FROM <table> "
                    "GROUP BY product ORDER BY r DESC LIMIT 1"
                ),
            },
            {
                "id": 6,
                "question": "What is the average order value for completed orders?",
                "expected": answers["average_order_value_completed"],
                "also": {
                    "completed_orders": answers["completed_orders"],
                    "note": (
                        "Dividing by all 120 orders instead of 102 completed orders "
                        f"would give {answers['average_order_value_all_orders']} — "
                        "that is the wrong answer."
                    ),
                },
                "sql_equivalent": (
                    "SELECT AVG(revenue) FROM <table> WHERE order_status='completed'"
                ),
            },
            {
                "id": 7,
                "question": "Which month in 2025 had the highest revenue, and how much was it?",
                "expected": answers["top_month"],
                "also": {"revenue_by_month": answers["revenue_by_month"]},
                "sql_equivalent": (
                    "SELECT date_trunc('month', order_date) AS m, SUM(revenue) AS r "
                    "FROM <table> GROUP BY m ORDER BY r DESC LIMIT 1"
                ),
            },
            {
                "id": 8,
                "question": (
                    "What is the total profit (revenue minus cost) and the profit "
                    "margin as a percentage?"
                ),
                "expected": {
                    "total_profit": answers["total_profit"],
                    "profit_margin_pct": answers["profit_margin_pct"],
                },
                "also": {"total_cost": answers["total_cost"]},
                "sql_equivalent": (
                    "SELECT SUM(revenue)-SUM(cost) AS profit, "
                    "100.0*(SUM(revenue)-SUM(cost))/SUM(revenue) AS margin FROM <table>"
                ),
            },
            {
                "id": 9,
                "question": "What is the total revenue by sales channel?",
                "expected": answers["revenue_by_channel"],
                "also": {"top_channel": answers["top_channel"]},
                "sql_equivalent": "SELECT channel, SUM(revenue) FROM <table> GROUP BY channel",
            },
            {
                "id": 10,
                "question": "How many units were sold in completed orders?",
                "expected": answers["units_completed"],
                "also": {
                    "units_all_orders": answers["units_all_orders"],
                    "note": "Summing units across all 120 orders counts cancelled units too.",
                },
                "sql_equivalent": (
                    "SELECT SUM(units) FROM <table> WHERE order_status='completed'"
                ),
            },
        ],
    }

    JSON_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    lines = [
        "# Souly Phase 1B — deterministic sales acceptance dataset",
        "",
        f"- File: `{CSV_PATH.name}` (same folder as this document)",
        f"- Rows: **{ROW_COUNT}** data rows + 1 header row",
        f"- Columns: {', '.join(f'`{c}`' for c in COLUMNS)}",
        f"- Generation: deterministic SplitMix64, seed {seed} (first seed whose top "
        "group totals are all distinct); regenerate with `build_phase1b_dataset.py`",
        "",
        "## Data rules",
        "",
        "- **Cancelled orders stay in the file** (18 of 120) so cancellation counts "
        "are answerable. Their `revenue` and `cost` are `0.00`, so `SUM(revenue)` "
        "is already net of cancellations — no filter is required for revenue.",
        "- `units` is *ordered* units. “Units sold” must filter `order_status = 'completed'`.",
        "- Money is stored to 2 dp (whole cents), so sums are exact.",
        "- Derived values are rounded half-up to 2 dp.",
        "",
        "## Ten acceptance questions and expected answers",
        "",
    ]

    for q in payload["questions"]:
        lines.append(f"### Q{q['id']}. {q['question']}")
        lines.append("")
        expected = q["expected"]
        if isinstance(expected, dict):
            for key, value in expected.items():
                lines.append(f"- **{key}**: `{value}`")
        else:
            lines.append(f"- **Expected**: `{expected}`")
        also = q.get("also") or {}
        for key, value in also.items():
            if isinstance(value, dict):
                pretty = ", ".join(f"{k} = {v}" for k, v in value.items())
                lines.append(f"- {key}: {pretty}")
            else:
                lines.append(f"- {key}: `{value}`")
        lines.append(f"- SQL equivalent: `{q['sql_equivalent']}`")
        lines.append("")

    lines += [
        "## Summary values",
        "",
        f"- Total revenue: **{answers['total_revenue']}**",
        f"- Total cost: **{answers['total_cost']}**",
        f"- Total profit: **{answers['total_profit']}** "
        f"(margin {answers['profit_margin_pct']}%)",
        f"- Completed orders: **{answers['completed_orders']}**",
        f"- Cancelled orders: **{answers['cancelled_orders']}** "
        f"({answers['cancellation_rate_pct']}%)",
        f"- AOV (completed): **{answers['average_order_value_completed']}**",
        f"- Units sold (completed): **{answers['units_completed']}**",
        "",
    ]
    MD_PATH.write_text("\n".join(lines), encoding="utf-8")

    print(f"wrote {CSV_PATH}")
    print(f"rows={ROW_COUNT} columns={len(COLUMNS)}")
    for key in (
        "completed_orders",
        "cancelled_orders",
        "total_revenue",
        "total_cost",
        "total_profit",
        "profit_margin_pct",
        "average_order_value_completed",
        "cancellation_rate_pct",
        "units_completed",
    ):
        print(f"  {key}: {answers[key]}")
    print("  revenue_by_region:", answers["revenue_by_region"])
    print("  top_region:", answers["top_region"])
    print("  top_product:", answers["top_product"])
    print("  revenue_by_channel:", answers["revenue_by_channel"])
    print("  top_month:", answers["top_month"])
    print(f"wrote {JSON_PATH}")
    print(f"wrote {MD_PATH}")


if __name__ == "__main__":
    main()
