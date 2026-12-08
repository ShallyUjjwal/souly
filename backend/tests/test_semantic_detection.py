"""Unit tests for semantic column detection (pure, no database, no network).

Covers: per-type detection from values (not names), calibrated confidence,
abstention ("unknown"), storage-type compatibility used to validate AI output
and user overrides, AI calibration rules, and the golden-set quality gate.
"""

import pytest

from app.evaluation.semantic_golden import build_golden_set
from app.evaluation.semantic_metrics import evaluate
from app.services.semantic_detection import (
    AI_ONLY_CONFIDENCE_CAP,
    MAX_CONFIDENCE,
    ColumnEvidence,
    combine_with_ai,
    compatibility_error,
    detect_semantic,
)


def ev(name, storage, values, *, rows=None, nulls=0):
    rows = rows if rows is not None else len(values) + nulls
    return ColumnEvidence(name, storage, rows, nulls, len({str(v) for v in values}), list(values))


# ------------------------------------------------------------- detection


def test_user_example_columns():
    n = 120
    people = ["Asha Rao", "John Smith", "Mei Lin", "Carlos Diaz", "Fatima Khan"] * (n // 5)
    expected = {
        "customer_id": (ev("customer_id", "integer", list(range(1, n + 1))), "id", "identifier"),
        "customer_name": (ev("customer_name", "string", people), "name", "attribute"),
        "dob": (ev("dob", "date", ["1990-01-01"] * n), "date", "time"),
        "email": (ev("email", "string", [f"u{i}@example.com" for i in range(n)]), "email", "attribute"),
        "purchase_amount": (ev("purchase_amount", "float", [12.5, 900.0, 4500.25, 33.10] * (n // 4)), "currency", "measure"),
        "order_date": (ev("order_date", "date", ["2024-03-01"] * n), "date", "time"),
    }
    for name, (evidence, semantic, role) in expected.items():
        result = detect_semantic(evidence)
        assert result.semantic_type == semantic, (name, result)
        assert result.recommended_role == role, name
        assert result.confidence >= 0.8, (name, result.confidence)
    assert detect_semantic(expected["dob"][0]).label == "Date of birth"
    assert detect_semantic(expected["order_date"][0]).label == "Order date"


def test_values_outrank_names_for_personal_data():
    # Emails behind a neutral column name are still emails, and sensitive.
    result = detect_semantic(ev("contact_info", "string", [f"a{i}@mail.test" for i in range(50)]))
    assert result.semantic_type == "email" and result.sensitive
    # A name that SAYS email but holds no emails is not classified as email.
    fake = detect_semantic(ev("email", "string", ["North", "South"] * 25))
    assert fake.semantic_type != "email"


def test_name_only_evidence_never_reaches_high_confidence():
    result = detect_semantic(ev("customer_name", "string", ["x1", "y2", "z3", "q4"] * 10))
    assert result.confidence < 0.85


def test_amount_example_currency_or_measure():
    result = detect_semantic(ev("amount", "float", [1200.50, 900.00, 4500.25]))
    assert result.semantic_type in {"currency", "numeric_measure"}
    assert result.recommended_role == "measure"


def test_customer_email_example_high_confidence():
    result = detect_semantic(ev("customer_email", "string", ["a@example.com", "b@example.com"]))
    assert result.semantic_type == "email"
    assert result.confidence > 0.9


def test_percentage_requires_value_range():
    assert detect_semantic(ev("churn_rate", "float", [0.1, 0.25, 0.9] * 10)).semantic_type == "percentage"
    assert detect_semantic(ev("growth_rate", "float", [-300.0, 120.0, 850.0] * 10)).semantic_type != "percentage"


def test_noise_abstains_as_unknown():
    result = detect_semantic(ev("col", "string", [], rows=40, nulls=40))
    assert result.semantic_type == "unknown"
    assert result.recommended_role is None


def test_ambiguous_unique_integers_are_not_overclaimed():
    result = detect_semantic(ev("c7", "integer", list(range(1000, 1100))))
    assert result.confidence <= 0.5


def test_missing_values_warning_and_confidence_bounds():
    result = detect_semantic(ev("bonus", "float", [10.5, 20.25] * 10, rows=100, nulls=80))
    assert any("missing" in w for w in result.warnings)
    assert 0 <= result.confidence <= MAX_CONFIDENCE


def test_numeric_semantic_on_text_storage_warns():
    result = detect_semantic(ev("price_display", "string", [f"${i}.99" for i in range(40)]))
    assert result.semantic_type == "currency"
    assert any("Stored as text" in w for w in result.warnings)


def test_large_sample_is_handled():
    values = [round(i * 1.37, 2) for i in range(500)]
    result = detect_semantic(ev("revenue", "float", values, rows=1_000_000))
    assert result.semantic_type == "currency"
    assert result.signals["sampled"] == 500


# --------------------------------------------------------- compatibility


@pytest.mark.parametrize(
    "semantic,role,storage,ok",
    [
        ("currency", None, "float", True),
        ("currency", None, "string", False),
        ("date", None, "string", False),
        ("email", None, "integer", False),
        ("category", "dimension", "integer", True),
        (None, "measure", "string", False),
        (None, "time", "integer", False),
        (None, "time", "date", True),
        ("unknown", None, "string", True),
        ("bogus", None, "string", False),
    ],
)
def test_compatibility(semantic, role, storage, ok):
    assert (compatibility_error(semantic, role, storage) is None) is ok


def test_text_stored_currency_allowed_only_with_pattern_evidence():
    assert compatibility_error("currency", None, "string", {"currency_string_rate": 0.97}) is None
    assert compatibility_error("currency", None, "string", {"currency_string_rate": 0.2}) is not None


# ------------------------------------------------------- AI calibration


def _rules(evidence):
    return detect_semantic(evidence)


def test_ai_agreement_raises_confidence_but_caps():
    evidence = ev("region", "string", ["North", "South", "East", "West"] * 30)
    rules = _rules(evidence)
    merged, record = combine_with_ai(rules, rules.semantic_type, 0.99, "matches", evidence)
    assert record["accepted"] and merged.source == "rules+ai"
    assert rules.confidence <= merged.confidence <= round(min(MAX_CONFIDENCE, rules.confidence + 0.08), 3)


def test_ai_cannot_override_strong_value_evidence():
    evidence = ev("contact", "string", [f"u{i}@example.com" for i in range(60)])
    rules = _rules(evidence)
    merged, record = combine_with_ai(rules, "category", 0.99, "looks categorical", evidence)
    assert merged.semantic_type == "email"
    assert record["accepted"] is False
    assert merged.confidence < rules.confidence  # disagreement is surfaced, not hidden


def test_ai_only_classification_is_capped():
    # Distinct short strings with no pattern: rules say weak "text", AI says category.
    evidence = ev("field_a", "string", [f"k{i % 10}{chr(97 + i % 26)}{chr(98 + i // 26)}" for i in range(30)])
    rules = _rules(evidence)
    assert rules.semantic_type != "category" and rules.confidence < 0.85
    merged, record = combine_with_ai(rules, "category", 0.97, "short repeating codes", evidence)
    assert merged.semantic_type == "category" and merged.source == "ai"
    assert merged.confidence <= AI_ONLY_CONFIDENCE_CAP
    assert merged.alternatives and merged.alternatives[0]["semantic_type"] == rules.semantic_type


@pytest.mark.parametrize("ai_type", ["spaceship", "currency"])
def test_ai_unsupported_or_incompatible_types_are_rejected(ai_type):
    evidence = ev("notes", "string", ["delivery was late again please call back soon"] * 20)
    rules = _rules(evidence)
    merged, record = combine_with_ai(rules, ai_type, 0.95, "x", evidence)
    assert merged.semantic_type == rules.semantic_type
    assert record["accepted"] is False and record["rejected_reason"]


def test_missing_ai_answer_keeps_rules():
    evidence = ev("units", "integer", [1, 2, 3] * 10)
    rules = _rules(evidence)
    merged, record = combine_with_ai(rules, None, None, None, evidence)
    assert merged is rules and record is None


# ----------------------------------------------------------- golden set


def test_golden_set_quality_gate():
    """Regression gate. The golden set is author-written and synthetic, so
    these numbers are NOT an unbiased benchmark of real-world accuracy."""
    report = evaluate(build_golden_set(), lambda case: detect_semantic(case.evidence))
    assert report.total >= 50
    assert report.accuracy >= 0.9, report.as_text()
    assert report.macro_f1 >= 0.85, report.as_text()
    assert report.sensitive_recall >= 0.95, report.as_text()
    assert report.overconfident_errors == [], report.as_text()
    assert report.ece <= 0.25, report.as_text()
