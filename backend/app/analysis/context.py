"""Builds the compact, bounded-size dataset description sent to the AI (for both
planning and SQL generation) -- never the raw rows. Shared by app/ai/analyst.py
and app/analysis/planner.py so both stages describe the dataset identically.
"""

import re

from app.config import get_settings
from app.models import Dataset
from app.schemas.profile import ColumnProfile, DatasetProfileData

_MAX_TOP_VALUES_IN_CONTEXT = 5
_MAX_SAMPLE_VALUES_IN_CONTEXT = 3

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_SSN_RE = re.compile(r"^\d{3}-\d{2}-\d{4}$")
# Phone-like only when separators/leading + make the intent unambiguous. Plain
# business numbers (revenue, counts) must never be redacted as phone numbers.
_PHONE_RE = re.compile(r"^\+?\d[\d()\-\s]{6,}\d$")
_CARD_RE = re.compile(r"^\d[\d\s-]{11,18}\d$")
_SENSITIVE_NAME_HINTS = (
    "email",
    "phone",
    "mobile",
    "ssn",
    "social_security",
    "credit_card",
    "card_number",
    "passport",
    "iban",
    "account_number",
    "routing_number",
    "date_of_birth",
    "dob",
    "home_address",
    "street_address",
)


# Semantic types (app/services/semantic_detection.py) whose values are personal data.
_SENSITIVE_SEMANTIC_TYPES = frozenset({"name", "email", "phone", "address"})


def _luhn_valid(digits: str) -> bool:
    total = 0
    parity = len(digits) % 2
    for i, ch in enumerate(digits):
        value = int(ch)
        if i % 2 == parity:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def _sensitive_column(name: str) -> bool:
    lowered = name.lower()
    return any(hint in lowered for hint in _SENSITIVE_NAME_HINTS)


def sanitize_sample_value(value, max_chars: int) -> object:
    """Redacts obvious PII patterns and bounds string length before prompting.

    Numeric business values pass through untouched; only stringified patterns
    that are unambiguously personal data are replaced.
    """
    if not isinstance(value, str):
        return value
    text = value.strip()
    if _EMAIL_RE.fullmatch(text):
        return "[redacted email]"
    if _SSN_RE.fullmatch(text):
        return "[redacted ssn]"
    digits = re.sub(r"[\s-]", "", text)
    if digits.isdigit() and 13 <= len(digits) <= 19 and _luhn_valid(digits):
        return "[redacted card number]"
    has_phone_formatting = any(ch in text for ch in "+() -")
    digit_count = sum(ch.isdigit() for ch in text)
    looks_like_iso_date = bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", text))
    if (
        _PHONE_RE.fullmatch(text)
        and has_phone_formatting
        and not looks_like_iso_date
        and 10 <= digit_count <= 15
    ):
        return "[redacted phone]"
    if len(text) > max_chars:
        return text[:max_chars] + "…"
    return text


def _safe_sample_values(values: list[object], max_chars: int) -> list[object]:
    return [sanitize_sample_value(v, max_chars) for v in values]


def _describe_column(column: ColumnProfile) -> str:
    settings = get_settings()
    redact = settings.llm_redact_sensitive_values
    max_chars = settings.llm_sample_max_chars
    header = f"- {column.name}: type={column.type}, nullable={column.null_count > 0}, likely_role={column.role}"
    semantic = getattr(column, "semantic_type", None)
    if semantic and semantic != "unknown":
        header += f", meaning={semantic}"
    parts = [header]

    # Identifiers, named-sensitive fields and columns whose VALUES were
    # classified as personal data never contribute raw values.
    values_are_sensitive = redact and (
        _sensitive_column(column.name)
        or column.role == "likely_identifier"
        or semantic in _SENSITIVE_SEMANTIC_TYPES
    )

    if column.numeric_statistics is not None:
        s = column.numeric_statistics
        parts.append(f"    stats: min={s.min}, max={s.max}, mean={s.mean}, sum={s.sum}")
    elif column.categorical_statistics is not None and column.categorical_statistics.top_values:
        if values_are_sensitive:
            parts.append("    top_values: [omitted: sensitive column]")
        else:
            top = ", ".join(
                str(v.value) if not redact else str(sanitize_sample_value(v.value, max_chars))
                for v in column.categorical_statistics.top_values[:_MAX_TOP_VALUES_IN_CONTEXT]
            )
            parts.append(f"    top_values: {top}")
    elif column.date_statistics is not None:
        d = column.date_statistics
        parts.append(f"    range: {d.min_date} to {d.max_date}, granularity={d.likely_granularity}")
    elif column.boolean_statistics is not None:
        b = column.boolean_statistics
        parts.append(f"    true_count={b.true_count}, false_count={b.false_count}")

    if column.sample_values:
        if values_are_sensitive:
            parts.append("    sample_values: [omitted: sensitive column]")
        else:
            samples = _safe_sample_values(
                column.sample_values[:_MAX_SAMPLE_VALUES_IN_CONTEXT], max_chars
            )
            parts.append(f"    sample_values: {samples}")

    return "\n".join(parts)


def build_dataset_context(dataset: Dataset, profile: DatasetProfileData) -> str:
    """A compact, bounded-size text description of the dataset -- never the raw
    rows. Size grows with column count, not row count."""
    lines = [f"Dataset: {dataset.name}", f"Row count: {dataset.row_count}", "Columns:"]
    lines.extend(_describe_column(col) for col in profile.column_profiles)
    return "\n".join(lines)
