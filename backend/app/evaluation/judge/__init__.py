"""Advisory LLM-as-a-Judge for generated analytical answers.

Nothing in this package participates in the programmatic golden gate
(``app/evaluation/checks.py`` / ``metrics.py``) or runs inside the user-facing
analysis request path.
"""

from app.evaluation.judge.artifact import build_artifact, summarize, write_artifact
from app.evaluation.judge.compare import (
    HumanReviewPair,
    cohens_kappa,
    compute_comparison,
    normalize_human_rows,
)
from app.evaluation.judge.rubric import CRITERIA, RUBRIC_VERSION, weighted_score
from app.evaluation.judge.runner import JudgeCaseOutcome, JudgeRunner, JudgeRun
from app.evaluation.judge.safeguards import audit_judge_response, classify_text
from app.evaluation.judge.schemas import (
    AIJudgeClaim,
    AIJudgeResponse,
    JudgeArtifact,
    JudgeCaseEntry,
    JudgeClaimVerdict,
    JudgeResult,
    JudgeScores,
)
from app.evaluation.judge.scripted import ScriptedJudgeProvider, UnscriptedJudgeCall
from app.evaluation.judge.service import JudgeService, answer_texts_from_insights

__all__ = [
    "AIJudgeClaim",
    "AIJudgeResponse",
    "CRITERIA",
    "HumanReviewPair",
    "JudgeArtifact",
    "JudgeCaseEntry",
    "JudgeCaseOutcome",
    "JudgeClaimVerdict",
    "JudgeResult",
    "JudgeRun",
    "JudgeRunner",
    "JudgeScores",
    "JudgeService",
    "RUBRIC_VERSION",
    "ScriptedJudgeProvider",
    "UnscriptedJudgeCall",
    "answer_texts_from_insights",
    "audit_judge_response",
    "build_artifact",
    "classify_text",
    "cohens_kappa",
    "compute_comparison",
    "normalize_human_rows",
    "summarize",
    "weighted_score",
    "write_artifact",
]
