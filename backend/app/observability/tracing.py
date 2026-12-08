"""Optional Langfuse Cloud tracing for Souly's AI pipeline.

Guiding rules (Phase 2):

* **Tracing is best-effort.** If Langfuse is unconfigured, unreachable, slow or
  raises, the AI request behaves exactly as it did before tracing existed. No
  call in this module propagates an exception to the caller.
* **One trace per analysis request.** ``AnalystService`` opens the root
  observation; planning, SQL generation, validation, execution and insight
  generation are children, and every real provider call adds a ``generation``
  child beneath them. Nested observations use Langfuse's OpenTelemetry context,
  so no trace ids are passed around by hand and no duplicate roots are created.
* **Content is minimized.** Prompts/completions are optional
  (``LANGFUSE_CAPTURE_CONTENT``), truncated to ``LANGFUSE_MAX_CONTENT_CHARS``
  and masked for obvious PII before they enter an observation. Dataset sample
  values already pass through ``app.analysis.context`` redaction first.
* **Token usage is real or absent.** Numbers come only from the provider's own
  ``usage`` payload; nothing is estimated, and cost is never fabricated.
"""

from __future__ import annotations

import logging
import re
import sys
import threading
from contextlib import contextmanager
from typing import Any, Iterator

from app.config import get_settings

logger = logging.getLogger(__name__)

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
# Card-like digit runs only (13-19 digits, optional space/dash separators).
_CARD_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")

# response_model -> stable, human-meaningful operation name. Every AI call in
# the app goes through AIProvider.generate_structured_output, and the requested
# Pydantic model identifies the operation unambiguously.
_OPERATION_NAMES = {
    "AIAnalysisPlanSuggestion": "plan",
    "SQLGenerationResult": "sql_generation",
    "AIInsightResponse": "insights",
    "AISummarySuggestion": "report_summary",
    "AIStructureProposal": "report_structure",
    "AIModelingSuggestion": "data_modeling",
}

_client: Any = None
_client_loaded = False
_client_lock = threading.Lock()


def _redact_text(text: str) -> str:
    text = _EMAIL_RE.sub("[redacted email]", text)
    text = _SSN_RE.sub("[redacted ssn]", text)
    return _CARD_RE.sub("[redacted card number]", text)


def _redact_value(value: Any, depth: int = 0) -> Any:
    """Recursively masks obvious PII in strings sent to Langfuse."""
    if depth > 8:
        return "[truncated]"
    if isinstance(value, str):
        return _redact_text(value)
    if isinstance(value, dict):
        return {key: _redact_value(item, depth + 1) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_redact_value(item, depth + 1) for item in value]
    return value


def _mask(*, data: Any, **_kwargs: Any) -> Any:
    """Langfuse 5.x mask hook: keyword-only ``data`` argument.

    Fail closed: if redaction itself raises, return ``None`` (content
    suppressed) instead of letting the SDK fall back with the original value
    or a placeholder that suggests the data was inspected. The exception type
    is logged, never its message (which may quote the input).
    """
    try:
        return _redact_value(data)
    except Exception as exc:  # pragma: no cover - defensive, tested by monkeypatch
        logger.warning("Langfuse mask failed (%s); content suppressed", type(exc).__name__)
        return None


def capture_text(value: Any, *, max_chars: int | None = None) -> str | None:
    """Bounded, masked prompt/completion text -- or None when capture is off."""
    if value is None:
        return None
    settings = get_settings()
    if not getattr(settings, "langfuse_capture_content", True):
        return None
    try:
        text = value if isinstance(value, str) else str(value)
        text = _redact_text(text)
        limit = max_chars or int(getattr(settings, "langfuse_max_content_chars", 4000) or 4000)
        if limit > 0 and len(text) > limit:
            text = f"{text[:limit]}…[truncated]"
        return text
    except Exception as exc:  # pragma: no cover - defensive, tested by monkeypatch
        # Never emit unmasked content just because masking/truncation failed.
        logger.warning("Content masking failed (%s); content suppressed", type(exc).__name__)
        return None


def operation_name(response_model: type) -> str:
    return _OPERATION_NAMES.get(getattr(response_model, "__name__", ""), "ai_call")


def usage_details(
    *,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    total_tokens: int | None = None,
) -> dict[str, int] | None:
    """Only the counts the provider actually reported; never estimated."""
    details: dict[str, int] = {}
    for key, value in (
        ("input", input_tokens),
        ("output", output_tokens),
        ("total", total_tokens),
    ):
        if isinstance(value, int) and value >= 0:
            details[key] = value
    return details or None


def _build_client(settings) -> Any:
    """Returns a configured Langfuse client, or None when tracing is disabled."""
    public_key = (getattr(settings, "langfuse_public_key", "") or "").strip()
    secret_key = (getattr(settings, "langfuse_secret_key", "") or "").strip()
    if not public_key or not secret_key:
        # Unconfigured is the normal development/CI state. No client, no threads.
        return None

    # Imported lazily so the package is only required when tracing is enabled.
    from langfuse import Langfuse

    return Langfuse(
        public_key=public_key,
        secret_key=secret_key,
        base_url=(getattr(settings, "langfuse_base_url", "") or "").strip() or None,
        environment=getattr(settings, "environment", None),
        mask=_mask,
    )


def get_client() -> Any:
    """Thread-safe lazy singleton; a failed initialization degrades to no-op."""
    global _client, _client_loaded
    if _client_loaded:
        return _client
    with _client_lock:
        if _client_loaded:
            return _client
        _client_loaded = True
        try:
            _client = _build_client(get_settings())
        except Exception:  # pragma: no cover - defensive
            logger.warning("Langfuse client initialization failed; tracing is disabled", exc_info=True)
            _client = None
        return _client


def _safe_update(observation: Any, **kwargs: Any) -> None:
    if observation is None:
        return
    try:
        observation.update(**kwargs)
    except Exception:  # pragma: no cover - defensive
        logger.debug("Langfuse observation update failed", exc_info=True)


def update(observation: Any, **kwargs: Any) -> None:
    _safe_update(observation, **kwargs)


def mark_error(observation: Any, error: BaseException) -> None:
    """Records a sanitized error code, never raw provider text or secrets."""
    code = getattr(error, "code", None) or type(error).__name__
    message = getattr(error, "message", None)
    status = f"{code}: {message}" if message else str(code)
    _safe_update(observation, level="ERROR", status_message=status[:500])


@contextmanager
def observation(name: str, *, as_type: str = "span", **kwargs: Any) -> Iterator[Any]:
    """Best-effort Langfuse observation; yields None when tracing is disabled.

    A Langfuse failure at entry/exit/update is logged at debug level and
    swallowed. Exceptions raised by the wrapped application code always
    propagate unchanged.
    """
    client = get_client()
    if client is None:
        yield None
        return

    try:
        context_manager = client.start_as_current_observation(
            as_type=as_type, name=name, **kwargs
        )
        span = context_manager.__enter__()
    except Exception:  # pragma: no cover - defensive
        logger.warning("Langfuse observation could not be created; continuing untraced", exc_info=True)
        yield None
        return

    raised = (None, None, None)
    try:
        yield span
    except BaseException:
        raised = sys.exc_info()
        mark_error(span, raised[1])  # type: ignore[arg-type]
        raise
    finally:
        try:
            context_manager.__exit__(*raised)
        except Exception:  # pragma: no cover - defensive
            logger.debug("Langfuse observation exit failed", exc_info=True)


def flush() -> None:
    client = get_client()
    if client is None:
        return
    try:
        client.flush()
    except Exception:  # pragma: no cover - defensive
        logger.debug("Langfuse flush failed", exc_info=True)


def shutdown() -> None:
    """Flushes and stops the client at application shutdown (best-effort)."""
    client = get_client()
    if client is None:
        return
    try:
        client.shutdown()
    except Exception:  # pragma: no cover - defensive
        logger.debug("Langfuse shutdown failed", exc_info=True)
