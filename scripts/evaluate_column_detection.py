"""Evaluate semantic column detection on the synthetic golden set.

Rules only (offline, deterministic):
    backend/.venv/Scripts/python.exe scripts/evaluate_column_detection.py

Rules + the configured live AI provider (costs quota; synthetic data only,
values are redacted exactly as in production before any prompt):
    backend/.venv/Scripts/python.exe scripts/evaluate_column_detection.py --live-ai

Prints accuracy, per-class precision/recall/F1, abstention, expected
calibration error, overconfident errors and personal-data recall, and for
--live-ai the same report for rules+AI so the two can be compared.

Caveat: the golden set is author-written and synthetic. It is a regression
gate and a calibration check, not an unbiased estimate of real-world accuracy;
an independently labelled set from real (consented, anonymised) uploads is the
next step.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND))


def main() -> int:
    import os

    os.chdir(BACKEND)  # settings read backend/.env
    from app.evaluation.semantic_golden import build_golden_set
    from app.evaluation.semantic_metrics import evaluate
    from app.services.semantic_detection import combine_with_ai, detect_semantic

    cases = build_golden_set()
    print("== rules only ==")
    print(evaluate(cases, lambda c: detect_semantic(c.evidence)).as_text())

    if "--live-ai" not in sys.argv:
        return 0

    from app.ai.provider import get_ai_provider
    from app.services.semantic_service import AI_BATCH_SIZE, _AIResponse, _SYSTEM_PROMPT, SemanticService

    provider = get_ai_provider()
    helper = SemanticService.__new__(SemanticService)
    from app.config import get_settings

    helper.settings = get_settings()
    rules = {c.case_id: detect_semantic(c.evidence) for c in cases}
    keys = {c.case_id: f"c{i:02d}" for i, c in enumerate(cases, 1)}
    by_key = {v: k for k, v in keys.items()}

    async def classify() -> dict[str, tuple[str, float, str]]:
        answers: dict[str, tuple[str, float, str]] = {}
        for start in range(0, len(cases), AI_BATCH_SIZE):
            batch = cases[start : start + AI_BATCH_SIZE]
            # Key each column by a NEUTRAL id: case ids (e.g. "email_hidden")
            # would leak the expected answer. The real column name stays in
            # the evidence as "column_name".
            payload = []
            for case in batch:
                item = helper._prompt_evidence(case.evidence, rules[case.case_id])
                item["column_name"] = item["name"]
                item["name"] = keys[case.case_id]
                payload.append(item)
            response = await provider.generate_structured_output(
                system_prompt=_SYSTEM_PROMPT,
                user_prompt=f"Columns (JSON evidence):\n{payload}",
                response_model=_AIResponse,
            )
            for col in response.columns:
                if col.name in by_key:
                    answers[by_key[col.name]] = (col.semantic_type, col.confidence, col.reason)
        return answers

    answers = asyncio.run(classify())
    print(f"\n== rules + live AI ({type(provider).__name__}; {len(answers)}/{len(cases)} answered) ==")

    def merged(case):
        ai = answers.get(case.case_id)
        result, _ = combine_with_ai(rules[case.case_id], *(ai if ai else (None, None, None)), case.evidence)
        return result

    print(evaluate(cases, merged).as_text())
    raw_correct = sum(1 for c in cases if answers.get(c.case_id, ("",))[0] in c.acceptable)
    print(f"\nraw AI (before calibration) accuracy: {raw_correct}/{len(cases)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
