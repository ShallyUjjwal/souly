"""Semantic column detection: what a column *means*, not how it is stored.

Pipeline position (storage types are already decided by schema_service):

    schema extraction -> storage-type detection (schema_service, deterministic)
      -> **semantic rules over values + stats + name (this module)**
      -> optional AI refinement (semantic_service, AIProvider)
      -> confidence calibration (combine_with_ai, this module)
      -> human review / override (semantic_service)
      -> profile roles -> planner, dashboards, insights

Design rules:
- Values outrank names. A column name is a weaker signal than what its values
  look like; name-only evidence never yields high confidence.
- Confidence is calibrated by evidence strength, never copied from a model.
  Below MIN_CONFIDENCE the answer is "unknown" (best guess kept as an
  alternative) instead of an overclaim.
- Personal-data patterns reuse the exact predicates that redact LLM prompts
  (app/analysis/context.sanitize_sample_value), so "this looks like an email"
  means the same thing everywhere in Souly.
- Pure functions only: no database, no network. Easy to test and evaluate.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Iterable

from app.analysis.context import _sensitive_column, sanitize_sample_value

SEMANTIC_TYPES: tuple[str, ...] = (
    "id",
    "name",
    "email",
    "phone",
    "address",
    "date",
    "datetime",
    "boolean",
    "category",
    "currency",
    "percentage",
    "numeric_measure",
    "text",
    "geographic",
    "url",
    "unknown",
)

SEMANTIC_LABELS: dict[str, str] = {
    "id": "Identifier",
    "name": "Person name",
    "email": "Email",
    "phone": "Phone number",
    "address": "Address",
    "date": "Date",
    "datetime": "Date & time",
    "boolean": "Yes / no flag",
    "category": "Category",
    "currency": "Currency amount",
    "percentage": "Percentage",
    "numeric_measure": "Numeric measure",
    "text": "Free text",
    "geographic": "Geographic",
    "url": "URL",
    "unknown": "Unknown",
}

# User-facing analytical roles and the profile roles they map onto. The profile
# vocabulary (app/schemas/profile.ColumnRole) is what the planner, dashboard
# templates and insight follow-ups consume.
ROLES: tuple[str, ...] = ("identifier", "dimension", "measure", "time", "attribute")
ROLE_TO_PROFILE: dict[str, str] = {
    "identifier": "likely_identifier",
    "dimension": "likely_dimension",
    "measure": "likely_measure",
    "time": "date",
    "attribute": "text",
}
PROFILE_TO_ROLE: dict[str, str] = {
    "likely_identifier": "identifier",
    "likely_dimension": "dimension",
    "categorical": "dimension",
    "likely_measure": "measure",
    "date": "time",
    "boolean": "dimension",
    "text": "attribute",
}
SEMANTIC_DEFAULT_ROLE: dict[str, str | None] = {
    "id": "identifier",
    "name": "attribute",
    "email": "attribute",
    "phone": "attribute",
    "address": "attribute",
    "date": "time",
    "datetime": "time",
    "boolean": "dimension",
    "category": "dimension",
    "currency": "measure",
    "percentage": "measure",
    "numeric_measure": "measure",
    "text": "attribute",
    "geographic": "dimension",
    "url": "attribute",
    "unknown": None,
}

SENSITIVE_TYPES = frozenset({"name", "email", "phone", "address"})
NUMERIC_SEMANTICS = frozenset({"currency", "percentage", "numeric_measure"})
STRING_ONLY_SEMANTICS = frozenset({"email", "url", "name", "address", "text"})

# Pairs where one type specialises the other; never treated as a tie.
_NESTED_TYPES = frozenset({
    frozenset({"currency", "numeric_measure"}),
    frozenset({"percentage", "numeric_measure"}),
    frozenset({"geographic", "category"}),
})

MIN_CONFIDENCE = 0.5
AI_ONLY_CONFIDENCE_CAP = 0.75
MAX_CONFIDENCE = 0.98
SAMPLE_LIMIT = 500

_NUMERIC = {"integer", "float"}
_DATES = {"date", "datetime"}

_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_URL_RE = re.compile(r"^(https?://|www\.)[^\s]+\.[^\s]+$", re.IGNORECASE)
_PERCENT_STR_RE = re.compile(r"^-?\d+(\.\d+)?\s?%$")
_CURRENCY_STR_RE = re.compile(r"^(-?[$€£₹¥]\s?-?[\d,]+(\.\d+)?|-?[\d,]+(\.\d+)?\s?(USD|EUR|GBP|INR|JPY))$", re.IGNORECASE)
_PERSON_NAME_RE = re.compile(r"^[A-Z][a-z'\-]+(?:\s(?:[A-Z]\.|[A-Z][a-z'\-]+)){1,3}$")
_ADDRESS_RE = re.compile(
    r"^\d+[A-Za-z]?\s+[\w\s.'-]+\b(st|street|ave|avenue|rd|road|blvd|boulevard|ln|lane|dr|drive|way|ct|court|pl|place|hwy)\b\.?",
    re.IGNORECASE,
)
_CODE_RE = re.compile(r"^[A-Za-z]{0,6}[-_]?\d{2,}[A-Za-z0-9-_]*$")

_ID_TOKENS = {"id", "uuid", "guid", "key", "code", "sku", "number", "no", "num", "ref", "reference"}
_MEASURE_TOKENS = {
    "revenue", "sales", "amount", "cost", "price", "qty", "quantity", "profit", "total", "count",
    "score", "value", "spend", "balance", "salary", "income", "units", "orders", "volume", "weight",
    "duration", "age", "tax", "fee", "discount", "budget", "margin",
}
_CURRENCY_TOKENS = {
    "revenue", "sales", "amount", "cost", "price", "profit", "spend", "balance", "salary", "income",
    "tax", "fee", "budget", "payment", "paid", "fare", "wage", "usd", "eur", "inr", "gbp", "gmv", "arr", "mrr",
}
_PERCENT_TOKENS = {"pct", "percent", "percentage", "rate", "ratio", "share", "margin"}
_NAME_TOKENS = {"name", "customer", "employee", "person", "first", "last", "full", "contact", "owner", "manager", "author", "user"}
_NON_PERSON_NAME_TOKENS = {"product", "company", "brand", "store", "item", "category", "file", "project", "team", "department", "dept", "city", "country", "region", "state"}
_GEO_TOKENS = {"country", "state", "city", "region", "province", "county", "territory", "location", "zip", "zipcode", "postal", "postcode", "lat", "latitude", "lon", "lng", "longitude", "continent", "district"}
_TEXT_TOKENS = {"description", "comment", "comments", "notes", "note", "feedback", "review", "message", "body", "summary"}
_BIRTH_TOKENS = {"dob", "birth", "birthday", "birthdate"}

# A deliberately small, dataset-independent vocabulary: enough to recognise
# country / US-state columns by their VALUES without a geo service.
_COUNTRIES = {
    "afghanistan", "argentina", "australia", "austria", "bangladesh", "belgium", "brazil", "canada", "chile",
    "china", "colombia", "denmark", "egypt", "finland", "france", "germany", "greece", "india", "indonesia",
    "ireland", "israel", "italy", "japan", "kenya", "malaysia", "mexico", "netherlands", "new zealand",
    "nigeria", "norway", "pakistan", "peru", "philippines", "poland", "portugal", "russia", "saudi arabia",
    "singapore", "south africa", "south korea", "spain", "sri lanka", "sweden", "switzerland", "thailand",
    "turkey", "uae", "united arab emirates", "uk", "united kingdom", "usa", "us", "united states",
    "vietnam", "nepal", "qatar", "ukraine",
}
_US_STATES = {
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut", "delaware", "florida",
    "georgia", "hawaii", "idaho", "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine",
    "maryland", "massachusetts", "michigan", "minnesota", "mississippi", "missouri", "montana", "nebraska",
    "nevada", "new hampshire", "new jersey", "new mexico", "new york", "north carolina", "north dakota", "ohio",
    "oklahoma", "oregon", "pennsylvania", "rhode island", "south carolina", "south dakota", "tennessee", "texas",
    "utah", "vermont", "virginia", "washington", "west virginia", "wisconsin", "wyoming",
}


@dataclass
class ColumnEvidence:
    """The minimum needed to classify a column. `values` is a bounded sample
    of NON-NULL values (never the full column)."""

    name: str
    storage_type: str  # effective analytical type: integer|float|string|boolean|date|datetime
    row_count: int
    null_count: int
    distinct_count: int
    values: list[Any] = field(default_factory=list)


@dataclass
class SemanticResult:
    semantic_type: str
    confidence: float
    reason: str
    recommended_role: str | None
    label: str
    source: str = "rules"
    sensitive: bool = False
    signals: dict[str, Any] = field(default_factory=dict)
    alternatives: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "semantic_type": self.semantic_type,
            "confidence": round(self.confidence, 3),
            "reason": self.reason,
            "recommended_role": self.recommended_role,
            "label": self.label,
            "source": self.source,
            "sensitive": self.sensitive,
            "signals": self.signals,
            "alternatives": self.alternatives,
            "warnings": self.warnings,
        }


# ----------------------------------------------------------------- helpers


def name_tokens(name: str) -> set[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    return {t for t in re.split(r"[^a-z0-9]+", spaced.lower()) if t}


def humanize(name: str) -> str:
    words = [w for w in re.split(r"[_\s]+", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)) if w]
    text = " ".join(words).strip()
    return (text[:1].upper() + text[1:].lower()) if text else name


def _rate(values: list[str], predicate) -> float:
    if not values:
        return 0.0
    return sum(1 for v in values if predicate(v)) / len(values)


def _as_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _decimal_places(value: Any) -> int:
    text = str(value)
    if "e" in text.lower() or "." not in text:
        return 0
    return len(text.split(".", 1)[1].rstrip("0"))


def _signals(ev: ColumnEvidence) -> dict[str, Any]:
    non_null = max(ev.row_count - ev.null_count, 0)
    signals: dict[str, Any] = {
        "row_count": ev.row_count,
        "null_pct": round(ev.null_count / ev.row_count * 100, 2) if ev.row_count else 0.0,
        "distinct_count": ev.distinct_count,
        "unique_ratio": round(ev.distinct_count / non_null, 4) if non_null else 0.0,
        "sampled": len(ev.values),
    }
    if ev.storage_type in _NUMERIC:
        numbers = [n for n in (_as_float(v) for v in ev.values) if n is not None]
        if numbers:
            signals["min"] = min(numbers)
            signals["max"] = max(numbers)
            signals["all_integral"] = all(float(n).is_integer() for n in numbers)
            signals["two_decimal_share"] = round(sum(1 for v in ev.values if _decimal_places(v) == 2) / len(numbers), 3)
            signals["non_negative"] = min(numbers) >= 0
    elif ev.storage_type == "string":
        strings = [str(v).strip() for v in ev.values if str(v).strip()]
        if strings:
            lengths = [len(s) for s in strings]
            signals["avg_length"] = round(sum(lengths) / len(lengths), 1)
            signals["max_length"] = max(lengths)
            signals["email_rate"] = round(_rate(strings, lambda s: sanitize_sample_value(s, 10_000) == "[redacted email]"), 3)
            signals["phone_rate"] = round(_rate(strings, lambda s: sanitize_sample_value(s, 10_000) == "[redacted phone]"), 3)
            signals["url_rate"] = round(_rate(strings, lambda s: bool(_URL_RE.match(s))), 3)
            signals["uuid_rate"] = round(_rate(strings, lambda s: bool(_UUID_RE.match(s))), 3)
            signals["percent_string_rate"] = round(_rate(strings, lambda s: bool(_PERCENT_STR_RE.match(s))), 3)
            signals["currency_string_rate"] = round(_rate(strings, lambda s: bool(_CURRENCY_STR_RE.match(s))), 3)
            signals["person_name_rate"] = round(_rate(strings, lambda s: bool(_PERSON_NAME_RE.match(s))), 3)
            signals["address_rate"] = round(_rate(strings, lambda s: bool(_ADDRESS_RE.match(s))), 3)
            signals["code_rate"] = round(_rate(strings, lambda s: bool(_CODE_RE.match(s))), 3)
            lowered = [s.lower() for s in strings]
            signals["geo_vocab_rate"] = round(_rate(lowered, lambda s: s in _COUNTRIES or s in _US_STATES), 3)
            signals["multiword_rate"] = round(_rate(strings, lambda s: len(s.split()) >= 6), 3)
    return signals


def _candidate(semantic_type: str, confidence: float, reason: str) -> dict[str, Any]:
    return {"semantic_type": semantic_type, "confidence": round(min(confidence, MAX_CONFIDENCE), 3), "reason": reason}


# ------------------------------------------------------------------- rules


def _numeric_candidates(ev: ColumnEvidence, tokens: set[str], s: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if "min" not in s:
        return [_candidate("numeric_measure", 0.55, "Numeric storage, but no values were available to sample.")]
    lo, hi = s["min"], s["max"]
    integral = s.get("all_integral", False)
    ratio = s["unique_ratio"]
    id_name = bool(tokens & _ID_TOKENS)
    measure_name = bool(tokens & _MEASURE_TOKENS)

    if id_name and not measure_name:
        if integral and ratio >= 0.98:
            out.append(_candidate("id", 0.93, "Identifier-like name and every sampled value is a distinct integer."))
        else:
            out.append(_candidate("id", 0.7, "Identifier-like name; values are not all unique integers, so confidence is reduced."))

    if tokens & {"lat", "latitude"} and -90 <= lo and hi <= 90:
        out.append(_candidate("geographic", 0.92, "Latitude-like name and every value lies within -90..90."))
    if tokens & {"lon", "lng", "longitude"} and -180 <= lo and hi <= 180:
        out.append(_candidate("geographic", 0.92, "Longitude-like name and every value lies within -180..180."))
    if tokens & {"zip", "zipcode", "postal", "postcode"} and integral:
        out.append(_candidate("geographic", 0.8, "Postal-code-like name with integer codes."))

    if tokens & _PERCENT_TOKENS:
        if 0 <= lo and hi <= 1:
            out.append(_candidate("percentage", 0.9, "Rate/percent-like name and every value lies within 0..1 (a fraction)."))
        elif 0 <= lo and hi <= 100:
            out.append(_candidate("percentage", 0.88, "Rate/percent-like name and every value lies within 0..100."))
        else:
            out.append(_candidate("numeric_measure", 0.6, "Rate-like name, but values fall outside 0..100, so it is not treated as a percentage."))

    if tokens & _CURRENCY_TOKENS:
        conf = 0.86 if s.get("two_decimal_share", 0) >= 0.5 else 0.8
        out.append(_candidate("currency", conf, "Monetary name and numeric values" + (" with cent precision." if conf > 0.8 else ".")))

    if not integral and s.get("two_decimal_share", 0) >= 0.8 and s.get("non_negative") and not (tokens & _PERCENT_TOKENS):
        out.append(_candidate("currency", 0.62, "Most values have exactly two decimal places, a common money format; the name gives no confirmation."))

    if integral and ev.distinct_count <= 2 and lo >= 0 and hi <= 1:
        out.append(_candidate("boolean", 0.8, "Only the values 0 and 1 occur."))

    if "year" in tokens and integral and 1900 <= lo and hi <= 2100:
        out.append(_candidate("category", 0.75, "Year-like name with four-digit years; treated as a period dimension, not summed."))

    specific_measure = any(c["semantic_type"] in {"currency", "percentage"} for c in out)
    if not out or (measure_name and not specific_measure):
        if integral and ratio >= 0.995 and not measure_name and ev.row_count >= 20:
            out.append(_candidate("id", 0.5, "Every value is a distinct integer, which can indicate an identifier; the name does not confirm it."))
            out.append(_candidate("numeric_measure", 0.5, "Numeric values; uniqueness makes measure vs identifier ambiguous."))
        else:
            conf = 0.85 if measure_name else 0.7
            out.append(_candidate("numeric_measure", conf, "Numeric values" + (" with a measure-like name." if measure_name else ".")))
    return out


def _string_candidates(ev: ColumnEvidence, tokens: set[str], s: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if "avg_length" not in s:
        return [_candidate("unknown", 0.2, "No non-empty values were available to sample.")]
    ratio = s["unique_ratio"]
    non_null = max(ev.row_count - ev.null_count, 0)

    def pattern(key: str, semantic: str, threshold: float, what: str) -> None:
        rate = s.get(key, 0)
        if rate >= threshold:
            out.append(_candidate(semantic, 0.6 + 0.38 * rate, f"{rate:.0%} of sampled values look like {what}."))

    pattern("email_rate", "email", 0.8, "email addresses")
    pattern("url_rate", "url", 0.8, "URLs")
    pattern("phone_rate", "phone", 0.8, "formatted phone numbers")
    pattern("percent_string_rate", "percentage", 0.9, "percent strings (e.g. '45%')")
    pattern("currency_string_rate", "currency", 0.9, "currency amounts with a symbol or code")
    if s.get("uuid_rate", 0) >= 0.9:
        out.append(_candidate("id", 0.97, "Sampled values are UUIDs."))

    if tokens & _ID_TOKENS:
        if ratio >= 0.9:
            out.append(_candidate("id", 0.9, "Identifier-like name and values are (nearly) all distinct."))
        else:
            out.append(_candidate("id", 0.6, "Identifier-like name, but values repeat, so it may be a code/category."))
    elif s.get("code_rate", 0) >= 0.9 and ratio >= 0.95 and non_null >= 20:
        out.append(_candidate("id", 0.78, "Code-shaped values (letters+digits) that are almost all distinct."))

    name_hint = bool(tokens & _NAME_TOKENS) and not (tokens & _NON_PERSON_NAME_TOKENS)
    person_rate = s.get("person_name_rate", 0)
    if name_hint and person_rate >= 0.6:
        out.append(_candidate("name", 0.8 + 0.15 * person_rate, f"Person-name-like column name and {person_rate:.0%} of values look like 'First Last'."))
    elif person_rate >= 0.9 and not (tokens & _NON_PERSON_NAME_TOKENS):
        # Repeating names (account managers, sales reps) are still personal
        # data: recall matters more than precision here, so classify them as
        # names at modest confidence instead of letting them pass as categories.
        conf = 0.68 if ratio >= 0.5 else 0.6
        out.append(_candidate("name", conf, f"{person_rate:.0%} of values look like personal names; the column name does not confirm it."))
    elif name_hint and "name" in tokens:
        out.append(_candidate("name", 0.55, "Person-name-like column name; values do not clearly look like names."))

    address_rate = s.get("address_rate", 0)
    if address_rate >= 0.6:
        out.append(_candidate("address", 0.7 + 0.25 * address_rate, f"{address_rate:.0%} of values look like street addresses."))
    elif tokens & {"address", "street", "addr"}:
        out.append(_candidate("address", 0.65, "Address-like column name."))

    geo_rate = s.get("geo_vocab_rate", 0)
    if geo_rate >= 0.8:
        out.append(_candidate("geographic", 0.8 + 0.15 * geo_rate, f"{geo_rate:.0%} of values are country or US-state names."))
    elif tokens & _GEO_TOKENS and ratio <= 0.9:
        out.append(_candidate("geographic", 0.72, "Geographic column name with repeating values."))

    if tokens & _TEXT_TOKENS or s.get("avg_length", 0) > 50 or s.get("multiword_rate", 0) >= 0.5:
        out.append(_candidate("text", 0.82, "Long or sentence-like values typical of free text."))

    if not out:
        if non_null >= 20 and (ratio <= 0.5 or (ev.distinct_count <= 50 and ratio <= 0.9)):
            out.append(_candidate("category", 0.82, f"{ev.distinct_count} distinct values repeat across rows (unique ratio {ratio:.0%})."))
        elif non_null < 20 and ev.distinct_count <= 10 and s.get("avg_length", 0) <= 30:
            out.append(_candidate("category", 0.6, "Short repeating values; too few rows to be confident it is a category."))
        elif ratio > 0.9:
            out.append(_candidate("text", 0.5, "Mostly distinct short strings with no recognisable pattern."))
        else:
            out.append(_candidate("category", 0.55, "Repeating string values."))
    return out


def detect_semantic(ev: ColumnEvidence) -> SemanticResult:
    """Rules + patterns + statistics -> one calibrated classification."""
    tokens = name_tokens(ev.name)
    s = _signals(ev)

    if ev.storage_type == "boolean":
        candidates = [_candidate("boolean", 0.97, "Stored as boolean.")]
    elif ev.storage_type == "datetime":
        candidates = [_candidate("datetime", 0.95, "Stored as a timestamp; every value parsed as a date and time.")]
    elif ev.storage_type == "date":
        candidates = [_candidate("date", 0.95, "Stored as a date; every value parsed as a calendar date.")]
    elif ev.storage_type in _NUMERIC:
        candidates = _numeric_candidates(ev, tokens, s)
    else:
        candidates = _string_candidates(ev, tokens, s)

    candidates.sort(key=lambda c: c["confidence"], reverse=True)
    best = candidates[0]
    alternatives = [c for c in candidates[1:3] if c["semantic_type"] != best["semantic_type"]]
    semantic_type, confidence, reason = best["semantic_type"], best["confidence"], best["reason"]

    # Two genuinely different readings with (near-)equal evidence: say so
    # rather than pick. A specialisation and its general type (currency vs
    # numeric measure) are not rival readings.
    rival = alternatives and frozenset({semantic_type, alternatives[0]["semantic_type"]}) not in _NESTED_TYPES
    if rival and abs(alternatives[0]["confidence"] - confidence) < 0.02:
        confidence = min(confidence, 0.5)
        reason = f"{reason} Equally consistent with {SEMANTIC_LABELS[alternatives[0]['semantic_type']].lower()}."

    if confidence < MIN_CONFIDENCE and semantic_type != "unknown":
        alternatives = [best, *alternatives][:2]
        semantic_type = "unknown"
        reason = f"Evidence is too weak to classify this column. Best guess: {SEMANTIC_LABELS[best['semantic_type']].lower()}."

    return _finish(ev, tokens, s, semantic_type, confidence, reason, "rules", alternatives)


def _finish(
    ev: ColumnEvidence,
    tokens: set[str],
    signals: dict[str, Any],
    semantic_type: str,
    confidence: float,
    reason: str,
    source: str,
    alternatives: list[dict[str, Any]],
) -> SemanticResult:
    warnings: list[str] = []
    if ev.storage_type == "string" and semantic_type in NUMERIC_SEMANTICS:
        warnings.append("Stored as text. Change the storage type in the schema step to aggregate these values.")
    if signals.get("null_pct", 0) >= 50:
        warnings.append(f"{signals['null_pct']:.0f}% of values are missing.")
    sensitive = (
        semantic_type in SENSITIVE_TYPES
        or _sensitive_column(ev.name)
        or signals.get("email_rate", 0) >= 0.5
        or signals.get("phone_rate", 0) >= 0.5
    )
    label = SEMANTIC_LABELS[semantic_type]
    if semantic_type in {"date", "datetime"}:
        label = "Date of birth" if tokens & _BIRTH_TOKENS else humanize(ev.name)
    return SemanticResult(
        semantic_type=semantic_type,
        confidence=round(min(confidence, MAX_CONFIDENCE), 3),
        reason=reason,
        recommended_role=SEMANTIC_DEFAULT_ROLE[semantic_type],
        label=label,
        source=source,
        sensitive=sensitive,
        signals=signals,
        alternatives=alternatives,
        warnings=warnings,
    )


# ---------------------------------------------------------- compatibility


def compatibility_error(semantic_type: str | None, role: str | None, storage_type: str, signals: dict[str, Any] | None = None) -> str | None:
    """Why a (semantic type, role) pair cannot apply to a column stored as
    `storage_type`, or None when it can. Used for AI output AND user overrides,
    so an obviously wrong label is caught no matter who proposed it."""
    signals = signals or {}
    if semantic_type is not None and semantic_type not in SEMANTIC_TYPES:
        return f"'{semantic_type}' is not a supported semantic type."
    if role is not None and role not in ROLES:
        return f"'{role}' is not a supported role."
    if semantic_type in NUMERIC_SEMANTICS and storage_type not in _NUMERIC:
        pattern_key = "percent_string_rate" if semantic_type == "percentage" else "currency_string_rate"
        if not (storage_type == "string" and signals.get(pattern_key, 0) >= 0.9):
            return f"{SEMANTIC_LABELS[semantic_type]} needs numeric values, but this column is stored as {storage_type}."
    if semantic_type in {"date", "datetime"} and storage_type not in _DATES:
        return f"{SEMANTIC_LABELS[semantic_type]} needs a date storage type; change it in the schema step first."
    if semantic_type in STRING_ONLY_SEMANTICS and storage_type != "string":
        return f"{SEMANTIC_LABELS[semantic_type]} applies to text values, but this column is stored as {storage_type}."
    if semantic_type == "boolean" and storage_type not in {"boolean", "integer", "string"}:
        return f"A yes/no flag cannot be stored as {storage_type}."
    if role == "measure" and storage_type not in _NUMERIC:
        return f"Only numeric columns can be measures; this column is stored as {storage_type}."
    if role == "time" and storage_type not in _DATES:
        return f"Only date or timestamp columns can be the time axis; this column is stored as {storage_type}."
    return None


# ------------------------------------------------------- AI calibration


def combine_with_ai(
    rules: SemanticResult,
    ai_type: str | None,
    ai_confidence: float | None,
    ai_reason: str | None,
    ev: ColumnEvidence,
) -> tuple[SemanticResult, dict[str, Any] | None]:
    """Merge an AI suggestion into the rule result with *calibrated*
    confidence. Returns (combined, ai_record). The model never gets the last
    word on strong value evidence and never reports more confidence than the
    evidence supports."""
    if ai_type is None:
        return rules, None
    ai_type = ai_type.strip().lower()
    reason = (ai_reason or "").strip()[:300]
    record: dict[str, Any] = {
        "semantic_type": ai_type,
        "confidence": round(float(ai_confidence or 0.0), 3),
        "reason": reason,
        "accepted": False,
    }
    if ai_type not in SEMANTIC_TYPES:
        record["rejected_reason"] = "Not a supported semantic type."
        return rules, record
    problem = compatibility_error(ai_type, None, ev.storage_type, rules.signals)
    if problem:
        record["rejected_reason"] = problem
        return rules, record

    tokens = name_tokens(ev.name)
    ai_conf = max(0.0, min(float(ai_confidence or 0.0), 1.0))

    if ai_type == rules.semantic_type:
        record["accepted"] = True
        confidence = min(MAX_CONFIDENCE, max(rules.confidence, min(ai_conf, rules.confidence + 0.08)))
        merged = _finish(ev, tokens, rules.signals, ai_type, confidence, rules.reason + " AI review agrees.", "rules+ai", rules.alternatives)
        return merged, record

    if ai_type == "unknown":
        return rules, record

    value_backed = rules.confidence >= 0.85 and rules.semantic_type != "unknown"
    if value_backed:
        record["rejected_reason"] = "Strong value evidence supports the rule-based classification."
        downgraded = _finish(
            ev, tokens, rules.signals, rules.semantic_type, rules.confidence - 0.08,
            rules.reason + f" AI suggested {SEMANTIC_LABELS[ai_type].lower()}; please confirm.",
            "rules", rules.alternatives,
        )
        return downgraded, record

    record["accepted"] = True
    confidence = min(ai_conf, AI_ONLY_CONFIDENCE_CAP)
    if confidence < MIN_CONFIDENCE:
        record["accepted"] = False
        record["rejected_reason"] = "AI confidence below the minimum."
        return rules, record
    alternatives = [{"semantic_type": rules.semantic_type, "confidence": rules.confidence, "reason": rules.reason}]
    merged = _finish(
        ev, tokens, rules.signals, ai_type, confidence,
        f"AI classification (not confirmed by value patterns): {reason or 'no reason given'}",
        "ai", alternatives,
    )
    return merged, record


def bounded_sample(values: Iterable[Any], limit: int = SAMPLE_LIMIT) -> list[Any]:
    out: list[Any] = []
    for value in values:
        if value is None or (isinstance(value, float) and math.isnan(value)):
            continue
        out.append(value)
        if len(out) >= limit:
            break
    return out
