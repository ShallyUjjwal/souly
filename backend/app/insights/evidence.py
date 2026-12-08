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
    order_rows_by_date,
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

# Direction words an insight may use to describe a change. Natural language
# states a decrease with a positive magnitude ("fell by 18.5%"), so checking
# numbers alone cannot tell "increased by 18.5%" from "decreased by 18.5%" --
# both are within tolerance of a verified -18.46%. Grouping the words by the
# direction they assert lets the gate compare wording with the sign of the
# verified change.
_INCREASE_WORDS = frozenset({
    "increase", "increased", "increases", "increasing",
    "rise", "rises", "rose", "rising",
    "grow", "grows", "grew", "growing", "growth",
    "gain", "gained", "gains",
    "climb", "climbed", "climbs",
    "jump", "jumped", "jumps",
    "surge", "surged", "surges",
    "improve", "improved", "improves", "improving",
    "higher", "up",
})
_DECREASE_WORDS = frozenset({
    "decrease", "decreased", "decreases", "decreasing",
    "fall", "falls", "fell", "falling",
    "decline", "declined", "declines", "declining",
    "drop", "dropped", "drops", "dropping",
    "shrink", "shrinks", "shrank", "shrinking",
    "slide", "slides", "slid", "sliding",
    "contract", "contracted", "contracts",
    "reduce", "reduced", "reduces",
    "lower", "down",
})
_DIRECTION_PATTERN = re.compile(
    r"\b(" + "|".join(sorted(_INCREASE_WORDS | _DECREASE_WORDS, key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)
# "did not increase" / "no growth" / "never fell" assert the absence of that
# direction -- reading them as an increase/decrease claim would reject correct,
# deliberately cautious statements.
_NEGATION_BEFORE_DIRECTION = re.compile(r"(?:n't|\bnot|\bno|\bnever|\bwithout)\s*$", re.IGNORECASE)
_NEGATION_WINDOW = 24

# Magnitude shorthand people actually write ("20.9k", "1.2 million", "450K").
# Applied only to how a *claimed* number is read; the verified values it is
# compared against are unchanged, so this widens what can be recognised as a
# match without loosening the tolerance itself.
_MAGNITUDE_SUFFIXES: dict[str, float] = {
    "k": 1_000.0,
    "thousand": 1_000.0,
    "m": 1_000_000.0,
    "million": 1_000_000.0,
    "b": 1_000_000_000.0,
    "billion": 1_000_000_000.0,
    "tn": 1_000_000_000_000.0,
    "trillion": 1_000_000_000_000.0,
}

# Count nouns an insight may state ("4 regions", "120 rows"). Each maps to the
# canonical column-name token the count can be verified against; row-like nouns
# are verified against the result's own row count instead.
_COUNT_NOUNS: dict[str, str] = {
    "row": "row", "rows": "row",
    "record": "record", "records": "record",
    "result": "result", "results": "result",
    "entry": "entry", "entries": "entry",
    "region": "region", "regions": "region",
    "product": "product", "products": "product",
    "category": "category", "categories": "category",
    "segment": "segment", "segments": "segment",
    "customer": "customer", "customers": "customer",
    "client": "client", "clients": "client",
    "channel": "channel", "channels": "channel",
    "store": "store", "stores": "store",
    "employee": "employee", "employees": "employee",
    "supplier": "supplier", "suppliers": "supplier",
    "order": "order", "orders": "order",
}
_ROW_LIKE_NOUNS = {"row", "record", "result", "entry"}
_COUNT_CLAIM_RE = re.compile(r"\b(\d[\d,]*)\s+([A-Za-z]+)\b")

# Causal wording. A single executed result can show co-occurrence and change --
# never that one thing caused another -- so an unhedged causal claim is not
# evidence-supported. Hedged wording ("appears to be associated with") is kept.
_CAUSAL_TERMS = (
    "caused", "causes", "causing", "cause of", "because of", "due to", "led to",
    "lead to", "leads to", "resulted in", "results in", "results from", "driven by",
    "drives", "drove", "explains", "explained", "responsible for", "as a result of",
    "attributable to", "thanks to", "accounted for",
)
_CAUSAL_QUALIFIERS = (
    "associated with", "association", "correlat", "may", "might", "could", "suggests",
    "suggest", "appears", "appear", "possibly", "likely", "consistent with",
    "cannot be established", "not proven", "not necessarily", "accompanied by",
    "coincided with", "points to", "is one factor",
)
_CAUSAL_PATTERN = re.compile(r"\b(?:" + "|".join(_CAUSAL_TERMS) + r")\b", re.IGNORECASE)
_SHARE_ACCOUNTED_FOR_RE = re.compile(
    r"\baccounted for\s+(?:about |roughly |approximately |nearly |around |almost )?\d", re.IGNORECASE
)
_QUALIFIER_PATTERN = re.compile(r"\b(?:" + "|".join(_CAUSAL_QUALIFIERS) + r")", re.IGNORECASE)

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
        # "First" and "last" mean earliest and latest in time, not first and last
        # in whatever order SQL returned. If that order cannot be established
        # (missing/unparseable/duplicate dates), no trend facts are emitted at
        # all: a made-up direction here would then be "verified" by the gate.
        ordered_rows = order_rows_by_date(result.rows, date_col.name)
        if ordered_rows is None:
            return facts
        first_row, last_row = ordered_rows[0], ordered_rows[-1]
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
    pattern = re.compile(
        r"(?<![A-Za-z])-?\d[\d,]*(?:\.\d+)?"
        r"(?:\s*(%|thousand|million|billion|trillion|tn|k|m|b))?"
        r"(?![\w])",
        re.IGNORECASE,
    )
    for match in pattern.finditer(statement):
        raw = match.group().strip()
        suffix = (match.group(1) or "").lower()
        is_percent = suffix == "%"
        cleaned = raw
        if is_percent:
            cleaned = cleaned[:-1]
        elif suffix:
            cleaned = cleaned[: -len(suffix)]
        cleaned = cleaned.replace(",", "").strip()
        if not cleaned or cleaned in ("-", "."):
            continue
        try:
            value = float(cleaned)
        except ValueError:
            continue
        # A plain number immediately followed by a count noun ("across 4
        # regions") is verified structurally against the result, not against a
        # numeric fact -- see count_claims_are_supported().
        if not suffix and _count_noun_after(statement, match.end()) is not None:
            continue
        # A bare 4-digit integer in the year range, with no decimal point and
        # not written as a percentage, is almost always a calendar-year label
        # ("Q3 2024") rather than a computed value -- don't require it to
        # match a verified fact.
        if not is_percent and not suffix and cleaned.isdigit() and int(cleaned) in _YEAR_RANGE:
            continue
        if suffix and suffix != "%":
            value *= _MAGNITUDE_SUFFIXES[suffix]
        numbers.append(value)
    return numbers


def _count_noun_after(statement: str, position: int) -> str | None:
    """The canonical count noun immediately following a number, if any."""
    match = re.match(r"\s+([A-Za-z]+)\b", statement[position:])
    if not match:
        return None
    return _COUNT_NOUNS.get(match.group(1).lower())


def _extract_count_claims(statement: str) -> list[tuple[float, str]]:
    claims: list[tuple[float, str]] = []
    for match in _COUNT_CLAIM_RE.finditer(statement):
        canonical = _COUNT_NOUNS.get(match.group(2).lower())
        if canonical is None:
            continue
        try:
            claims.append((float(match.group(1).replace(",", "")), canonical))
        except ValueError:
            continue
    return claims


def _category_column(result: AnalysisResult, noun: str) -> str | None:
    """The result column a stated category count refers to, matched on the
    column's own name tokens ("region" -> region, sales_region)."""
    candidates = [
        column.name
        for column in result.columns
        if noun in {_count_token(token) for token in column.name.lower().split("_") if token}
    ]
    non_numeric = [name for name in candidates if _column_type(result, name) not in _NUMERIC_TYPES]
    return (non_numeric or candidates or [None])[0]


def _count_token(token: str) -> str:
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _column_type(result: AnalysisResult, name: str) -> str:
    for column in result.columns:
        if column.name == name:
            return column.type
    return ""


def _distinct_non_null(rows: list[dict[str, Any]], key: str) -> int:
    return len({row.get(key) for row in rows if row.get(key) is not None})


def count_claims_are_supported(
    statement: str, result: AnalysisResult, verified_values: list[float]
) -> bool:
    """True if every stated count is the count the executed result actually
    shows: the result's own row count for "rows/records", or the number of
    distinct values of the matching category column for "4 regions". A count
    that cannot be checked either way is rejected, never assumed.

    A count that also matches a verified aggregate (a COUNT(*) result aliased
    "orders", say) is accepted -- that number is database-computed evidence.
    """
    for number, noun in _extract_count_claims(statement):
        if noun in _ROW_LIKE_NOUNS:
            if not result.truncated and number == result.row_count:
                continue
        else:
            column = _category_column(result, noun)
            if column is not None and _distinct_non_null(result.rows, column) == number:
                continue
        if any(_within_tolerance(number, value) for value in verified_values):
            continue
        return False
    return True


def causal_claims_are_qualified(statement: str) -> bool:
    """A single executed result can support an observed change or association,
    never proven causation. Unhedged causal wording ("delivery delays caused
    revenue to decline") is rejected; hedged wording that describes an
    association is preserved."""
    # "accounted for 15.79% of revenue" states a share, not a cause.
    statement = _SHARE_ACCOUNTED_FOR_RE.sub(" ", statement)
    if not _CAUSAL_PATTERN.search(statement):
        return True
    return _QUALIFIER_PATTERN.search(statement) is not None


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


def _asserted_directions(statement: str) -> set[str]:
    """Which directions a statement asserts: {"increase"}, {"decrease"}, both,
    or neither. Negated mentions ("did not rise") are not claims."""
    claimed: set[str] = set()
    for match in _DIRECTION_PATTERN.finditer(statement):
        prefix = statement[max(0, match.start() - _NEGATION_WINDOW):match.start()]
        if _NEGATION_BEFORE_DIRECTION.search(prefix):
            continue
        claimed.add("increase" if match.group().lower() in _INCREASE_WORDS else "decrease")
    return claimed


def direction_claims_agree(statement: str, verified_change: float | None) -> bool:
    """True when a statement's direction wording does not contradict the signed
    verified change (last - first, chronologically).

    Only enforced when the sign is actually known and the statement asserts
    exactly one direction. No direction claim means there is nothing to
    contradict, and a statement asserting both ("revenue rose while margin
    fell") cannot be judged from a single change. A flat verified change
    (zero) contradicts either direction.
    """
    if verified_change is None:
        return True
    claimed = _asserted_directions(statement)
    if len(claimed) != 1:
        return True
    claims_increase = claimed == {"increase"}
    if verified_change > 0:
        return claims_increase
    if verified_change < 0:
        return not claims_increase
    return False


def _trend_change(result: AnalysisResult) -> float | None:
    """The signed change (chronological last - first) of a single-date,
    single-measure result -- the only result shape where a direction word has a
    verified underlying sign. None for every other shape."""
    if result.row_count <= 1:
        return None
    date_cols = [c for c in result.columns if c.type in _DATE_TYPES]
    numeric_cols = [c for c in result.columns if c.type in _NUMERIC_TYPES]
    if not date_cols or len(numeric_cols) != 1:
        return None
    ordered_rows = order_rows_by_date(result.rows, date_cols[0].name)
    if ordered_rows is None:
        return None
    value_key = numeric_cols[0].name
    return difference(to_number(ordered_rows[-1].get(value_key)), to_number(ordered_rows[0].get(value_key)))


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
    that references a column outside the result, a number that isn't traceable
    to a verified calculation, or a direction word that contradicts the sign of
    the verified change."""
    if not evidence_columns_exist(evidence_columns, result):
        return False
    if not statement_numbers_are_supported(statement, verified_values):
        return False
    if not direction_claims_agree(statement, _trend_change(result)):
        return False
    if not count_claims_are_supported(statement, result, verified_values):
        return False
    if not causal_claims_are_qualified(statement):
        return False
    return True


# ------------------------------------------------------------ summary claim gate
#
# The number check above only rejects unsupported NUMBERS. A narrative summary
# can still assert things with no number at all (a market size, a forecast, a
# trend, a reporting period) or with a bare calendar year, which the number
# check deliberately ignores. This gate checks those claims against what the
# executed results can actually support.

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_YEAR_TOKEN_RE = re.compile(r"(?<![\d.,$])((?:19|20)\d{2})(?![\d%]|\s*(?:%|percent))")

# Speculation about things no executed result contains: market size/position,
# competitors, forecasts and outlook.
_SPECULATION_RE = re.compile(
    r"\b(?:"
    r"market\s+(?:size|share|worth|value|opportunity|leader|leadership|position|conditions|demand|potential)"
    r"|(?:global|overall|wider|broader|total addressable|addressable|domestic|local|industry)\s+market"
    r"|the\s+market"
    r"|industry|competitor|competitors|competitive|competition"
    r"|worth\s+(?:billions?|millions?|trillions?)|multi-?(?:billion|million|trillion)"
    r"|forecast|forecasts|projected|projection|projections|outlook|going\s+forward"
    r"|in\s+the\s+(?:coming|next)\s+\w+|expected\s+to|is\s+set\s+to|poised\s+to|on\s+track\s+to"
    r"|will\s+(?:continue|grow|increase|rise|reach|decline|fall|drive|likely)"
    r"|likely\s+to\s+(?:continue|grow|increase|rise|reach|decline|fall)"
    r")\b",
    re.IGNORECASE,
)
# Period references that are relative to an unknown "now", or that name a
# reporting calendar the data never established.
_RELATIVE_PERIOD_RE = re.compile(
    r"\b(?:last|next|this|current|previous|prior|past|coming|recent)\s+"
    r"(?:fiscal\s+)?(?:year|quarter|month|week|day|period|season|decade)s?\b"
    r"|\b(?:year[- ]over[- ]year|yoy|month[- ]over[- ]month|mom|quarter[- ]over[- ]quarter|qoq|ytd|year[- ]to[- ]date)\b"
    r"|\brecently\b|\blately\b|\bhistorically\b",
    re.IGNORECASE,
)
_CALENDAR_PERIOD_RE = re.compile(
    r"\b(?:q[1-4]|h[12]|fy\s?\d{0,4}|fiscal|quarterly|monthly|annual|annually|yearly|weekly|daily|seasonal|seasonality)\b",
    re.IGNORECASE,
)
# Trend wording needs a verified time series behind it.
_TREND_RE = re.compile(
    r"\b(?:trend|trends|trending|upward|downward|momentum|growing|declining|growth|grew|decline|declined|"
    r"accelerat\w*|slowdown|slowing|rebound\w*|recover\w*|surge\w*|plunge\w*|stagnat\w*)\b",
    re.IGNORECASE,
)


_TREND_NEGATION_RE = re.compile(
    r"(?:\bnot?\b|n't|\bnever\b|\bwithout\b|\bcannot\b|\bnor\b|\black(?:s|ing)?\b|\blimited to\b|"
    r"\babsence of\b|\bunable to\b)[^.]{0,40}$",
    re.IGNORECASE,
)


def _asserts_trend(sentence: str) -> bool:
    """True when the sentence ASSERTS a trend. A trend word that is negated or
    named as a limitation ("does not include temporal trends") is an honest
    statement about the evidence, not a trend claim."""
    for match in _TREND_RE.finditer(sentence):
        if not _TREND_NEGATION_RE.search(sentence[: match.start()]):
            return True
    return False


@dataclass
class SummaryEvidence:
    """What the executed results can support, for checking narrative claims."""

    verified_values: list[float] = field(default_factory=list)
    corpus: str = ""  # lower-cased cell values, column names and questions
    has_date_evidence: bool = False
    has_trend_evidence: bool = False


def build_summary_evidence(items: list[tuple[AnalysisResult, str | None]]) -> SummaryEvidence:
    """`items` are (executed result, the question that produced it)."""
    evidence = SummaryEvidence()
    parts: list[str] = []
    for result, question in items:
        facts = extract_verified_facts(result)
        evidence.verified_values.extend(facts.numeric_values())
        if question:
            parts.append(question.lower())
        parts.extend(c.name.lower() for c in result.columns)
        for row in result.rows:
            parts.extend(str(v).lower() for v in row.values() if v is not None)
        if any(c.type in _DATE_TYPES for c in result.columns):
            evidence.has_date_evidence = True
        if "trend_direction" in facts.facts:
            evidence.has_trend_evidence = True
    evidence.corpus = "\n".join(parts)
    return evidence


def unsupported_summary_claims(text: str, evidence: SummaryEvidence) -> list[tuple[str, str]]:
    """(sentence, reason) for every sentence of a narrative summary that the
    verified evidence cannot support. Empty means nothing unsupported was
    detected. This only ever REJECTS; it never edits or invents wording."""
    problems: list[tuple[str, str]] = []
    for sentence in _SENTENCE_SPLIT_RE.split(text.strip()):
        sentence = sentence.strip()
        if not sentence:
            continue
        reason: str | None = None
        if not statement_numbers_are_supported(sentence, evidence.verified_values):
            reason = "contains a number that no verified result supports"
        elif any(year not in evidence.corpus for year in _YEAR_TOKEN_RE.findall(sentence)):
            reason = "names a year that does not appear in the verified data"
        elif _RELATIVE_PERIOD_RE.search(sentence):
            reason = "refers to a period the data does not establish"
        elif not evidence.has_date_evidence and _CALENDAR_PERIOD_RE.search(sentence):
            reason = "refers to a reporting period but the results contain no dates"
        elif _SPECULATION_RE.search(sentence):
            reason = "makes a market, forecast or outlook claim that no verified result supports"
        elif not evidence.has_trend_evidence and _asserts_trend(sentence):
            reason = "describes a trend but no verified time series exists"
        elif not causal_claims_are_qualified(sentence):
            reason = "states a cause as fact; a result can only show an association"
        if reason:
            problems.append((sentence, reason))
    return problems
