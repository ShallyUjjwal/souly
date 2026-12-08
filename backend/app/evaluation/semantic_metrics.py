"""Metrics for semantic column detection.

* accuracy           -- prediction is one of the case's acceptable types.
* per-class P/R/F1   -- precision over predictions of a class; recall over cases
                        whose PRIMARY label is that class.
* abstention rate    -- share of "unknown" predictions.
* calibration (ECE)  -- expected calibration error over confidence bins.
* overconfident_errors -- wrong predictions reported with confidence >= 0.85
                        (the failure mode that hurts trust most).
* sensitive P/R      -- personal-data flag vs. ground truth (recall matters:
                        a missed PII column can reach an LLM prompt).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from app.evaluation.semantic_golden import GoldenCase
from app.services.semantic_detection import SemanticResult


@dataclass
class CaseOutcome:
    case_id: str
    predicted: str
    confidence: float
    acceptable: tuple[str, ...]
    correct: bool
    sensitive_expected: bool
    sensitive_predicted: bool


@dataclass
class SemanticReport:
    total: int
    accuracy: float
    abstention_rate: float
    ece: float
    overconfident_errors: list[str]
    per_class: dict[str, dict[str, float]]
    macro_f1: float
    sensitive_precision: float
    sensitive_recall: float
    false_positive_rate: dict[str, float]
    failures: list[CaseOutcome] = field(default_factory=list)

    def as_text(self) -> str:
        lines = [
            f"cases={self.total} accuracy={self.accuracy:.1%} macro_F1={self.macro_f1:.3f} "
            f"abstention={self.abstention_rate:.1%} ECE={self.ece:.3f}",
            f"sensitive: precision={self.sensitive_precision:.1%} recall={self.sensitive_recall:.1%}",
            f"overconfident errors (>=0.85): {self.overconfident_errors or 'none'}",
            "per class (precision / recall / F1 / support):",
        ]
        for cls, m in sorted(self.per_class.items()):
            lines.append(f"  {cls:16} {m['precision']:.2f} / {m['recall']:.2f} / {m['f1']:.2f} / {int(m['support'])}")
        if self.failures:
            lines.append("misclassified:")
            for f in self.failures:
                lines.append(f"  {f.case_id:24} predicted={f.predicted} ({f.confidence:.2f}) acceptable={list(f.acceptable)}")
        return "\n".join(lines)


def evaluate(cases: list[GoldenCase], classify: Callable[[GoldenCase], SemanticResult]) -> SemanticReport:
    outcomes: list[CaseOutcome] = []
    for case in cases:
        result = classify(case)
        outcomes.append(
            CaseOutcome(
                case_id=case.case_id,
                predicted=result.semantic_type,
                confidence=float(result.confidence),
                acceptable=case.acceptable,
                correct=result.semantic_type in case.acceptable,
                sensitive_expected=case.sensitive,
                sensitive_predicted=bool(result.sensitive),
            )
        )

    total = len(outcomes)
    correct = sum(o.correct for o in outcomes)
    classes = sorted({c.primary for c in cases} | {o.predicted for o in outcomes})
    per_class: dict[str, dict[str, float]] = {}
    fpr: dict[str, float] = {}
    for cls in classes:
        predicted_cls = [o for o in outcomes if o.predicted == cls]
        tp = sum(1 for o in predicted_cls if o.correct)
        primary_cls = [o for o, c in zip(outcomes, cases) if c.primary == cls]
        recalled = sum(1 for o in primary_cls if o.correct)
        precision = tp / len(predicted_cls) if predicted_cls else 1.0
        recall = recalled / len(primary_cls) if primary_cls else 1.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
        per_class[cls] = {"precision": precision, "recall": recall, "f1": f1, "support": len(primary_cls)}
        negatives = [o for o in outcomes if cls not in o.acceptable]
        fp = sum(1 for o in negatives if o.predicted == cls)
        fpr[cls] = fp / len(negatives) if negatives else 0.0

    supported = [m["f1"] for m in per_class.values() if m["support"] > 0]
    bins = [(0.0, 0.5), (0.5, 0.7), (0.7, 0.85), (0.85, 0.95), (0.95, 1.01)]
    ece = 0.0
    for lo, hi in bins:
        members = [o for o in outcomes if lo <= o.confidence < hi]
        if members:
            avg_conf = sum(o.confidence for o in members) / len(members)
            acc = sum(o.correct for o in members) / len(members)
            ece += len(members) / total * abs(avg_conf - acc)

    sens_pred = [o for o in outcomes if o.sensitive_predicted]
    sens_true = [o for o in outcomes if o.sensitive_expected]
    return SemanticReport(
        total=total,
        accuracy=correct / total if total else 0.0,
        abstention_rate=sum(1 for o in outcomes if o.predicted == "unknown") / total if total else 0.0,
        ece=round(ece, 4),
        overconfident_errors=[o.case_id for o in outcomes if not o.correct and o.confidence >= 0.85],
        per_class=per_class,
        macro_f1=sum(supported) / len(supported) if supported else 0.0,
        sensitive_precision=(sum(1 for o in sens_pred if o.sensitive_expected) / len(sens_pred)) if sens_pred else 1.0,
        sensitive_recall=(sum(1 for o in sens_true if o.sensitive_predicted) / len(sens_true)) if sens_true else 1.0,
        false_positive_rate=fpr,
        failures=[o for o in outcomes if not o.correct],
    )
