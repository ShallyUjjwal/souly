"""Deterministic evidence extraction and validation -- the layer that makes
"evidence-grounded" actually mean something, rather than being a claim the LLM
makes about itself.

Two jobs:
  1. extract_verified_facts(): computes a small set of deterministic facts
     from an already-executed AnalysisResult (BEFORE any AI call), using the
     same calculation utilities as the deterministic summary layer (Step 9).
     These facts are what gets shown to the LLM as "the only numbers you may
     cite", and what generated insights are checked against afterward.
  2. validate_insight(): independently re-checks a generated insight's
     evidence_columns (must exist in the result) and any numbers mentioned in
     its statement (must be within tolerance of a verified fact) -- an insight
     that fails either check is rejected outright, never "softened" or
     silently kept. The backend never trusts a raw LLM claim.
"""

import re
from dataclasses import dataclass, field
from typing import Any

from app.schemas.analysis_result import AnalysisResult
from app.services.analysis_calculations import (
    category_share,
    difference,
    percentage_change,
    rank_rows_descending,
    to_number,
    trend_direction,
)

_NUMERIC_TYPES = ("integer", "numeric")
_DATE_TYPES = ("date", "datetime")

# Numbers that look like calendar years are excluded from claim-checking --
# they're almost always labels ("in 2024"), not computed values, and would
# otherwise need to coincidentally appear in the verified-facts list.
_YEAR_RANGE = range(1900, 2100)

# How close a claimed number must be to a verified one to count as supported.
_RELATIVE_TOLERANCE_PCT = 3.0
_ABSOLUTE_TOLERANCE = 0.5

# Results this small are shown to the LLM in full (see insight_max_context_rows),
# so every numeric cell is a database-computed value it may legitimately cite.
# Larger results deliberately do NOT contribute raw cells: with thousands of
# values, a fabricated number would coincidentally fall within tolerance of
# some cell, which would hollow out the check.
_SMALL_RESULT_ROWS = 10


@dataclass
class VerifiedFacts:
    """Deterministically-computed numbers, keyed by short label, plus the
    plain-text description of how each was calculated. `numeric_values()` is
    what generated statements are checked against.

    `cell_values` holds raw numeric cells of a small executed result: they are
    verified (Postgres computed them) but are not repeated as context lines,
    since the rows themselves are already in the prompt."""

    facts: dict[str, Any] = field(default_factory=dict)
    calculations: dict[str, str] = field(default_factory=dict)
    cell_values: list[float] = field(default_factory=list)

    def add(self, label: str, value: Any, calculation: str) -> None:
        if value is None:
            return
        self.facts[label] = value
        self.calculations[label] = calculation

    def numeric_values(self) -> list[float]:
        values: list[float] = []
        for value in self.facts.values():
            if isinstance(value, bool):
                continue
            if isinstance(value, (int, float)):
                values.append(float(value))
            elif isinstance(value, dict):
                values.extend(v for v in value.values() if isinstance(v, (int, float)) and not isinstance(v, bool))
        values.extend(self.cell_values)
        return values

    def as_context_lines(self) -> list[str]:
        lines = []
        for label, value in self.facts.items():
            calc = self.calculations.get(label, "")
            lines.append(f"- {label} = {value}  ({calc})" if calc else f"- {label} = {value}")
        return lines


def extract_verified_facts(result: AnalysisResult) -> VerifiedFacts:
    facts = VerifiedFacts()
    if result.row_count == 0:
        return facts

    numeric_cols = [c for c in result.columns if c.type in _NUMERIC_TYPES]
    date_cols = [c for c in result.columns if c.type in _DATE_TYPES]
    other_cols = [c for c in result.columns if c.type not in _NUMERIC_TYPES and c.type not in _DATE_TYPES]

    if result.row_count <= _SMALL_RESULT_ROWS:
        for row in result.rows:
            for col in numeric_cols:
                number = to_number(row.get(col.name))
                if number is not None:
                    facts.cell_values.append(float(number))

    # Single value (KPI-style).
    if result.row_count == 1 and len(result.columns) == 1 and numeric_cols:
        value = to_number(result.rows[0].get(numeric_cols[0].name))
        facts.add(numeric_cols[0].name, value, "single aggregate value from the executed query")
        return facts

    # Single row, several columns (e.g. "top region" answered with LIMIT 1):
    # every column of that one row is a fact computed by the database.
    if result.row_count == 1:
        row = result.rows[0]
        for col in result.columns:
            value = to_number(row.get(col.name)) if col in numeric_cols else row.get(col.name)
            facts.add(col.name, value, "value from the executed query's single result row")
        return facts

    # Category + numeric (ranking-style): top/bottom + share of total.
    if len(numeric_cols) == 1 and len(other_cols) == 1 and not date_cols and result.row_count > 1:
        category_col, value_col = other_cols[0], numeric_cols[0]
        ranked = rank_rows_descending(result.rows, value_col.name)
        if ranked:
            top_value = to_number(ranked[0].get(value_col.name))
            facts.add(f"top_{category_col.name}", ranked[0].get(category_col.name), "row with the maximum value")
            facts.add(f"top_{value_col.name}", top_value, "max(value)")
            if len(ranked) > 1:
                bottom_value = to_number(ranked[-1].get(value_col.name))
                facts.add(f"bottom_{category_col.name}", ranked[-1].get(category_col.name), "row with the minimum value")
                facts.add(f"bottom_{value_col.name}", bottom_value, "min(value)")
                facts.add(
                    "top_vs_bottom_difference", difference(top_value, bottom_value), "top value - bottom value"
                )
        shares = category_share(result.rows, category_col.name, value_col.name)
        if shares:
            facts.add("category_share_pct", {k: round(v, 2) for k, v in shares.items()}, "value / total(value) * 100")

    # Date + numeric (trend-style): first vs last, change, % change, direction.
    if date_cols and len(numeric_cols) == 1 and result.row_count > 1:
        date_col, value_col = date_cols[0], numeric_cols[0]
        first_row, last_row = result.rows[0], result.rows[-1]
        first_value = to_number(first_row.get(value_col.name))
        last_value = to_number(last_row.get(value_col.name))
        facts.add(f"first_{value_col.name}", first_value, f"value at {first_row.get(date_col.name)}")
        facts.add(f"last_{value_col.name}", last_value, f"value at {last_row.get(date_col.name)}")
        facts.add("change", difference(last_value, first_value), "last value - first value")
        facts.add("percentage_change", percentage_change(first_value, last_value), "(last - first) / first * 100")
        facts.facts["trend_direction"] = trend_direction([first_value, last_value])
        facts.calculations["trend_direction"] = "sign of (last value - first value)"

    return facts


def _extract_claimed_numbers(statement: str) -> list[float]:
    numbers: list[float] = []
    # Negative lookbehind for a letter excludes digits embedded in labels like
    # "Q2", "Q3", "H1", "FY24" -- those are identifiers, not computed values,
    # and would otherwise need to coincidentally match a verified fact.
    for match in re.finditer(r"(?<![A-Za-z])-?\d[\d,]*\.?\d*\s*%?", statement):
        raw = match.group().strip()
        is_percent = raw.endswith("%")
        cleaned = raw.rstrip("%").replace(",", "").strip()
        if not cleaned or cleaned in ("-", "."):
            continue
        try:
            value = float(cleaned)
        except ValueError:
            continue
        # A bare 4-digit integer in the year range, with no decimal point and
        # not written as a percentage, is almost always a calendar-year label
        # ("Q3 2024") rather than a computed value -- don't require it to
        # match a verified fact.
        if not is_percent and cleaned.isdigit() and int(cleaned) in _YEAR_RANGE:
            continue
        numbers.append(value)
    return numbers


def _within_tolerance(claimed: float, verified: float) -> bool:
    # Compare magnitudes, not signed values: natural language expresses a
    # decrease as "decreased by 18.5%" (a positive number) even when the
    # underlying verified calculation is signed (-18.46%). The direction is
    # conveyed by the surrounding words ("decreased"/"increased"), not by a
    # literal minus sign in the claimed text, so signed comparison here would
    # reject perfectly correct statements.
    claimed_abs, verified_abs = abs(claimed), abs(verified)
    if abs(claimed_abs - verified_abs) <= _ABSOLUTE_TOLERANCE:
        return True
    if verified_abs == 0:
        return False
    return abs(claimed_abs - verified_abs) / verified_abs * 100 <= _RELATIVE_TOLERANCE_PCT


def statement_numbers_are_supported(statement: str, verified_values: list[float]) -> bool:
    """True if every number mentioned in `statement` is within tolerance of
    SOME verified value. A statement with no numbers at all trivially passes
    (nothing to verify) -- this function only ever rejects unsupported
    numbers, never non-numeric claims (see the LLM prompt for those rules)."""
    claimed = _extract_claimed_numbers(statement)
    if not claimed:
        return True
    if not verified_values:
        return False
    return all(any(_within_tolerance(c, v) for v in verified_values) for c in claimed)


def evidence_columns_exist(columns: list[str], result: AnalysisResult) -> bool:
    valid = {c.name for c in result.columns}
    return all(col in valid for col in columns)


def validate_insight_claim(
    *, evidence_columns: list[str], statement: str, result: AnalysisResult, verified_values: list[float]
) -> bool:
    """The single gate every generated insight/possible-driver must pass
    before being included in the response. Rejects (does not modify) anything
    that references a column outside the result or a number that isn't
    traceable to a verified calculation."""
    if not evidence_columns_exist(evidence_columns, result):
        return False
    if not statement_numbers_are_supported(statement, verified_values):
        return False
    return True
