# Souly AI - AI Architecture and Evaluation

## Principle

**AI proposes. The backend verifies. The user decides.**

The model is an untrusted proposal generator. It does not receive database
credentials, cannot name a physical table, cannot execute SQL directly and
cannot publish, share, email or modify source data.

## Provider abstraction

Two server-side providers are supported:

- Any OpenAI-compatible chat-completions endpoint (Groq is the configured
  development provider in this workspace).
- Gemini through the official SDK (`AI_PROVIDER=gemini`, `GEMINI_API_KEY`).

Configuration is server-only. The key is never sent to the browser, embedded in
frontend code, returned in an error, or logged. The app starts without a key and
serves non-AI functionality; AI endpoints return `503 AI_NOT_CONFIGURED`.

## Request pipeline

1. The hybrid planner converts the question into an analysis shape: type,
   metrics, dimensions, time grain and limits.
2. A strict prompt supplies only metadata and bounded/redacted samples.
3. The provider returns structured output or a SQL proposal.
4. SQL is parsed with sqlglot and validated against the selected dataset/model.
5. Execution is read-only, single-statement, time-limited and row/byte-capped.
6. Summaries, charts and insights are produced deterministically from the
   executed result; numeric claims are checked against it.

## Prompt-injection posture

- User text, report content and question text are framed as untrusted data.
- System instructions define the schema and constraints; the model cannot widen
  its table scope or the accepted relationship set.
- SQL from the model is not trusted because the prompt told it to be safe; the
  AST validator and executor enforce the boundary independently.
- Table names are resolved server-side from ids, never accepted from the model.

## Evaluation

`backend/tests/test_evaluation_suite.py` contains 50 deterministic cases:

- execution/oracle cases,
- planner cases,
- unsafe-SQL rejection cases,

plus guard tests. **53 tests pass.** The suite uses scripted providers and real
PostgreSQL behavior; it is a regression suite for pipeline invariants, not a
live model-quality benchmark.

The opt-in live provider suite (`tests/test_live_ai_smoke.py`) is skipped in the
hermetic run. A historical 8/8 Groq smoke result exists, but live Gemini has
never been called because `GEMINI_API_KEY` is absent.

In this session the configured Groq provider was exercised through the running
application: "What is total revenue by region?" completed through plan, SQL
validation, execution and persistence, returning North 1,205 and South 660.
This is a live provider integration check, not a model-quality score.

## Deterministic anomaly detection

Anomaly detection deliberately does **not** use an LLM. It aggregates one
metric by period through the read-only SQL executor and applies either a
modified robust z-score (median/MAD) or IQR bounds. Every result states the
observed value, baseline, magnitude, period, score, explanation and statistical
limitations. It is not a confirmed business problem or a causal claim.

## Deferred: token streaming

The current contract is one bounded request/response. Reliable streaming needs:

- a streaming endpoint and provider-specific event normalization,
- user cancellation and timeout semantics,
- no duplicated partial/final messages,
- exactly-once-enough persistence after completion,
- recovery after refresh/disconnect.

That work is deferred to v1.1 rather than adding an unreliable partial path.

## Deferred: controlled data repair

A safe repair workflow needs detection, proposed correction, explanation,
preview, explicit approval, creation of a derived dataset and an audit record,
while the original remains immutable. No automatic source-data modification is
permitted. This is intentionally not implemented in v1.0.
