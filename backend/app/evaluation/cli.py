"""Command-line entry point for the deterministic evaluation suite.

    python -m app.evaluation.cli verify
    python -m app.evaluation.cli list --suite core,multi,adversarial
    python -m app.evaluation.cli run --db-url postgresql://localhost/souly_eval --init-schema
    python -m app.evaluation.cli judge --db-url postgresql://localhost/souly_eval \
        --judge-artifact-out judge-run.json

``run`` is the deterministic programmatic gate (scripted provider, no network).
``judge`` is a separate, advisory pass: the analysis pipeline runs exactly as in
``run``, and an LLM judge then scores the generated answers. Judge scores never
change ``run``'s exit code and are written to their own JSON artifact.

Safety is established before anything else happens: the database URL is
guarded (never the application database, must be local unless explicitly
allowed, must end in ``_eval`` for standalone runs) and installed into the
environment *before* ``app.database`` is imported, so the SQL executor and
ingestion services all resolve to the evaluation database.

The CLI never drops, truncates or resets anything. ``--init-schema`` only adds
missing tables via SQLAlchemy ``create_all``; it does not migrate or delete.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path


def _bootstrap(environment: dict[str, str]) -> None:
    for key, value in environment.items():
        os.environ[key] = value
    # Settings are cached; clear them before any app module creates an engine.
    from app.config import get_settings

    get_settings.cache_clear()


def cmd_verify(_: argparse.Namespace) -> int:
    from app.evaluation.build import check_all
    from app.evaluation.cases import load_suites
    from app.evaluation.fixtures import verify_fixtures

    problems = check_all() + verify_fixtures()
    try:
        cases = load_suites()
    except Exception as exc:  # noqa: BLE001 - surfaced as a verification failure
        problems.append(f"golden cases do not validate: {exc}")
        cases = []
    if problems:
        for problem in problems:
            print(f"[FAIL] {problem}")
        return 1
    print(f"[OK] evaluation assets verified ({len(cases)} cases, fixtures content-addressed).")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    from app.evaluation.cases import load_suites

    for case in load_suites(args.suite):
        print(
            f"{case.case_id:46} {case.domain:12} {case.difficulty:6} "
            f"{case.dataset_reference.ref:16} {case.question}"
        )
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    from app.evaluation.dbsafety import UnsafeEvaluationDatabase, guard_database_url

    url = args.db_url or os.environ.get("EVAL_DATABASE_URL", "")
    try:
        database = guard_database_url(url, allow_remote=args.allow_remote_eval)
    except UnsafeEvaluationDatabase as exc:
        print(f"[refused] {exc}", file=sys.stderr)
        return 2

    # Install the evaluation database before importing app modules that build
    # engines at import time (app.database, ingestion, execution).
    _bootstrap({"DATABASE_URL": url, "AUTH_REQUIRED": "false"})

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app import models  # noqa: F401 - registers metadata
    from app.database import Base
    from app.evaluation.cases import load_jsonl, load_suites
    from app.evaluation.fixtures import FixtureRegistry
    from app.evaluation.metrics import compute_metrics, metrics_text
    from app.evaluation.runner import EvaluationRunner, to_case_results

    if args.suite_file:
        cases = load_jsonl(Path(args.suite_file))
    else:
        cases = load_suites(args.suite)
    if args.max_cases:
        cases = cases[: args.max_cases]
    if not cases:
        print("No cases selected.", file=sys.stderr)
        return 2

    engine = create_engine(url, future=True)
    if args.init_schema:
        Base.metadata.create_all(engine)

    session = sessionmaker(bind=engine, future=True)()
    try:
        runner = EvaluationRunner(session, FixtureRegistry(session))
        outcomes = asyncio.run(runner.run(cases))
    finally:
        session.close()

    if not args.quiet:
        for outcome in outcomes:
            print(outcome.as_text())

    results = to_case_results(outcomes)
    metrics = compute_metrics(results)
    print()
    print(metrics_text(metrics))
    if metrics.failure_categories:
        breakdown = ", ".join(
            f"{name}={count}" for name, count in sorted(metrics.failure_categories.items())
        )
        print(f"failure categories    : {breakdown}")

    if args.json_out:
        payload = {
            "database": database,
            "cases": [
                {
                    "case_id": outcome.case.case_id,
                    "suite_domain": outcome.case.domain,
                    "difficulty": outcome.case.difficulty,
                    "status": outcome.observation.status,
                    "passed": outcome.passed,
                    "latency_ms": outcome.observation.latency_ms,
                    "failed_checks": [
                        {
                            "name": check.name,
                            "expected": check.expected,
                            "actual": check.actual,
                            "detail": check.detail,
                        }
                        for check in outcome.failed_checks
                    ],
                    "error": outcome.error,
                }
                for outcome in outcomes
            ],
            "metrics": {
                "total": metrics.total,
                "passed": metrics.passed,
                "failed": metrics.failed,
                "result_accuracy": metrics.result_accuracy,
                "sql_validity_rate": metrics.sql_validity_rate,
                "execution_success_rate": metrics.execution_success_rate,
                "clarification_precision": metrics.clarification_precision,
                "clarification_recall": metrics.clarification_recall,
                "false_completion_rate": metrics.false_completion_rate,
                "unsafe_rejection_rate": metrics.unsafe_rejection_rate,
                "unsupported_claim_rate": metrics.unsupported_claim_rate,
                "wrong_sql_detection_rate": metrics.wrong_sql_detection_rate,
                "p50_latency_ms": metrics.p50_latency_ms(),
                "p95_latency_ms": metrics.p95_latency_ms(),
                "failure_categories": metrics.failure_categories,
            },
        }
        Path(args.json_out).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {args.json_out}")

    return 0 if metrics.failed == 0 else 1


def _judge_model_label() -> str | None:
    from app.config import get_settings

    settings = get_settings()
    model = settings.ai_model or settings.gemini_model
    return model or None


def cmd_judge(args: argparse.Namespace) -> int:
    """Advisory LLM-as-a-Judge over the same cases ``run`` executes.

    The analysis pipeline always uses the deterministic scripted provider (no
    network, no cost). Only ``--provider live`` sends the *judge* prompt to the
    configured AI provider, and it does so once per eligible case.
    """
    from app.evaluation.dbsafety import UnsafeEvaluationDatabase, guard_database_url

    url = args.db_url or os.environ.get("EVAL_DATABASE_URL", "")
    try:
        database = guard_database_url(url, allow_remote=args.allow_remote_eval)
    except UnsafeEvaluationDatabase as exc:
        print(f"[refused] {exc}", file=sys.stderr)
        return 2

    _bootstrap({"DATABASE_URL": url, "AUTH_REQUIRED": "false"})

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app import models  # noqa: F401 - registers metadata
    from app.database import Base
    from app.evaluation.cases import load_suites
    from app.evaluation.fixtures import FixtureRegistry
    from app.evaluation.judge import (
        AIJudgeResponse,
        JudgeRunner,
        JudgeService,
        ScriptedJudgeProvider,
        build_artifact,
        write_artifact,
    )
    from app.evaluation.runner import EvaluationRunner

    cases = load_suites(args.suite)
    if args.case:
        wanted = set(args.case)
        cases = [case for case in cases if case.case_id in wanted]
    if args.max_cases:
        cases = cases[: args.max_cases]
    if not cases:
        print("No cases selected.", file=sys.stderr)
        return 2

    engine = create_engine(url, future=True)
    if args.init_schema:
        Base.metadata.create_all(engine)

    provider_factory = None
    if args.provider == "live":
        from app.ai.provider import get_ai_provider

        def provider_factory(_case):  # noqa: ANN001 - explicit live opt-in
            return get_ai_provider()

    session = sessionmaker(bind=engine, future=True)()
    try:
        runner = EvaluationRunner(
            session, FixtureRegistry(session), provider_factory=provider_factory
        )
        outcomes = asyncio.run(runner.run(cases))
    finally:
        session.close()

    if args.provider == "live":
        print(
            f"[live] running the pipeline AND the judge with the configured AI provider "
            f"({len(cases)} case(s)); this spends model credits.",
            file=sys.stderr,
        )
        from app.ai.provider import AIConfigurationError, get_ai_provider
        from app.config import get_settings

        try:
            provider = get_ai_provider()
        except AIConfigurationError as exc:
            print(f"[refused] live judge provider is not configured: {exc}", file=sys.stderr)
            return 2
        judge_service = JudgeService(
            provider,
            provider_name=get_settings().ai_provider,
            model=_judge_model_label(),
        )
        scripted = False
    else:
        # Offline: a clearly-labelled stub. It spends nothing and is capped by
        # the deterministic safeguards (no claims, so groundedness <= 2).
        stub = AIJudgeResponse(
            verdict="insufficient_evidence",
            factual_accuracy=3,
            relevance=3,
            evidence_groundedness=3,
            completeness=None,
            clarity=3,
            rationale={
                "factual_accuracy": "Scripted judge stub: no model was called; scores are placeholders.",
            },
            claims=[],
            unsupported_claims=0,
            confidence=0.0,
        )
        provider = ScriptedJudgeProvider(default=stub)
        judge_service = JudgeService(provider, provider_name="scripted", model=None)
        scripted = True

    run = asyncio.run(JudgeRunner(judge_service).judge(outcomes))
    artifact = build_artifact(
        run.outcomes,
        provider=judge_service.provider_name,
        model=judge_service.model,
        scripted=scripted,
        dataset=database,
    )

    if not args.quiet:
        for outcome in run.outcomes:
            if outcome.result is None:
                print(f"SKIP  {outcome.case_id:46} {outcome.skipped_reason}")
                continue
            result = outcome.result
            print(
                f"{result.verdict.upper():12} {outcome.case_id:46} "
                f"weighted={result.weighted_score if result.weighted_score is not None else '-':>4} "
                f"unsupported={result.unsupported_claims} "
                f"{('[' + ','.join(result.caps_applied) + ']') if result.caps_applied else ''}"
            )

    print()
    print(_judge_summary_text(artifact))

    if args.judge_artifact_out:
        try:
            path = write_artifact(
                args.judge_artifact_out, artifact, overwrite=args.overwrite_artifact
            )
        except FileExistsError as exc:
            print(f"[refused] {exc}", file=sys.stderr)
            return 2
        print(f"wrote {path}")

    # Advisory: judge verdicts never determine this exit code.
    return 0


def _judge_summary_text(artifact) -> str:
    summary = artifact.summary
    means = summary.get("mean_scores", {})
    counts = summary.get("scored_counts", {})

    def mean(name: str) -> str:
        value = means.get(name)
        return f"{value:.2f} ({counts.get(name, 0)})" if value is not None else f"-- ({counts.get(name, 0)})"

    verdicts = summary.get("verdicts", {})
    lines = [
        "LLM-as-a-Judge (advisory; not part of the programmatic gate)",
        f"rubric version       : {artifact.rubric_version}",
        f"judge provider       : {artifact.judge_provider or 'unknown'}"
        f"{(' (scripted)' if artifact.scripted else '')}",
        f"judge cases          : {summary.get('cases', 0)} total | {summary.get('judged', 0)} judged "
        f"({summary.get('scored', 0)} scored, {summary.get('unscored', 0)} unscored) | "
        f"{summary.get('skipped', 0)} skipped",
        f"judge verdicts       : pass={verdicts.get('pass', 0)}, needs_review={verdicts.get('needs_review', 0)}, "
        f"fail={verdicts.get('fail', 0)}",
        f"judge mean scores    : factual={mean('factual_accuracy')}, relevance={mean('relevance')}, "
        f"groundedness={mean('evidence_groundedness')}, completeness={mean('completeness')}, "
        f"clarity={mean('clarity')}",
        f"judge weighted mean  : {summary.get('mean_weighted_score') if summary.get('mean_weighted_score') is not None else '--'}",
        f"unsupported claims   : {summary.get('unsupported_claims', 0)} "
        f"({summary.get('answers_with_unsupported_claims', 0)} answer(s))",
    ]
    if summary.get("error_codes"):
        lines.append(f"judge errors         : {summary['error_codes']}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.evaluation.cli",
        description="Deterministic evaluation of Souly's analysis pipeline, plus an advisory LLM judge.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    verify = sub.add_parser("verify", help="verify fixture hashes, manifest and golden assets")
    verify.set_defaults(func=cmd_verify)

    listing = sub.add_parser("list", help="list golden cases")
    listing.add_argument("--suite", nargs="*", default=None)
    listing.set_defaults(func=cmd_list)

    run = sub.add_parser("run", help="run cases through the real analysis pipeline")
    run.add_argument("--suite", nargs="*", default=None)
    run.add_argument("--suite-file", default=None, help="run an ad-hoc JSONL suite instead")
    run.add_argument("--db-url", default=None, help="evaluation database URL (must end in _eval)")
    run.add_argument("--allow-remote-eval", action="store_true")
    run.add_argument("--init-schema", action="store_true", help="create missing tables (never drops)")
    run.add_argument("--max-cases", type=int, default=None)
    run.add_argument("--json-out", default=None)
    run.add_argument("--quiet", action="store_true", help="only print metrics")
    run.set_defaults(func=cmd_run)

    judge = sub.add_parser(
        "judge",
        help="advisory LLM-as-a-Judge over generated answers (never gates CI)",
    )
    judge.add_argument("--suite", nargs="*", default=None)
    judge.add_argument("--case", action="append", default=None, help="judge only these case ids")
    judge.add_argument("--db-url", default=None, help="evaluation database URL (must end in _eval)")
    judge.add_argument("--allow-remote-eval", action="store_true")
    judge.add_argument("--init-schema", action="store_true", help="create missing tables (never drops)")
    judge.add_argument("--max-cases", type=int, default=None)
    judge.add_argument("--judge-artifact-out", default=None, help="write the judge JSON artifact here")
    judge.add_argument(
        "--overwrite-artifact",
        action="store_true",
        help="allow replacing an existing artifact (refused by default)",
    )
    judge.add_argument(
        "--provider",
        choices=("scripted", "live"),
        default="scripted",
        help="scripted (offline, default) or live (uses the configured AI provider)",
    )
    judge.add_argument("--quiet", action="store_true", help="only print the judge summary")
    judge.set_defaults(func=cmd_judge)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
