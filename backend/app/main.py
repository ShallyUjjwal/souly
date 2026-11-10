import logging

from fastapi import FastAPI, Request
from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.http_security import BodySizeLimitMiddleware, RateLimitMiddleware, SlidingWindowRateLimiter
from app.logging_config import configure_logging
from app.middleware import RequestContextMiddleware, request_id_from
from app.dashboards.router import router as dashboards_router
from app.data_models.router import router as data_models_router
from app.reports.distribution_router import public_router as report_public_router
from app.reports.distribution_router import router as report_distribution_router
from app.reports.router import router as reports_router
from app.routers import analysis, auth, conversations, datasets, health
from app.routers import investigations as investigations_router
from app.utils.errors import SoulyError

configure_logging()
logger = logging.getLogger(__name__)
settings = get_settings()

app = FastAPI(
    title="Souly AI",
    description="AI-powered data analyst and decision-support platform.",
    version="0.1.0",
)

app.add_middleware(RequestContextMiddleware)
app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_request_bytes)

# In-process, best-effort per worker (production defaults on; documented for
# replacement with a shared limiter behind multiple workers).
app.state.rate_limiter = SlidingWindowRateLimiter(
    limit=settings.rate_limit_requests,
    window_seconds=settings.rate_limit_window_seconds,
)
if settings.rate_limiting_enabled:
    app.add_middleware(
        RateLimitMiddleware,
        limiter=app.state.rate_limiter,
        trust_proxy_headers=settings.trust_proxy_headers,
    )

# No cookie/credential auth exists: the browser never sends an API key (the
# Next.js proxy adds it server-side). CORS is for explicit, configured origins.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "X-API-Key",
        "Authorization",
        "X-Workspace-Id",
        "Content-Type",
        "Accept",
        "X-Request-ID",
    ],
)


@app.exception_handler(SoulyError)
async def souly_error_handler(request: Request, exc: SoulyError) -> JSONResponse:
    logger.warning("SoulyError on %s %s: %s (%s)", request.method, request.url.path, exc.message, exc.code)
    return JSONResponse(status_code=exc.status_code, content=exc.to_response())


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    # exc.errors() can embed raw input values (which may be sensitive); only
    # safe, scalar error fields are forwarded to the client.
    safe_errors = [
        {"loc": e.get("loc"), "msg": e.get("msg"), "type": e.get("type")}
        for e in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "REQUEST_VALIDATION_FAILED",
                "message": "The request payload failed validation.",
                "details": {"errors": safe_errors},
            }
        },
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """Normalize framework-raised HTTPException into the app's error envelope
    so every client-visible failure has one shape. Detail payloads that are
    already app-shaped (e.g. from auth) pass through; anything else is
    stringified safely -- never a stack trace or internal detail."""
    detail = exc.detail
    if isinstance(detail, dict) and "code" in detail and "message" in detail:
        body = {"code": detail["code"], "message": detail["message"]}
    else:
        body = {
            "code": f"HTTP_{exc.status_code}",
            "message": detail if isinstance(detail, str) else "Request failed.",
        }
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": body},
        headers=getattr(exc, "headers", None),
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled exception on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "INTERNAL_SERVER_ERROR",
                "message": "An unexpected error occurred. Please try again.",
                "details": {"request_id": request_id_from(request)},
            }
        },
    )


app.include_router(health.router)
app.include_router(auth.router)
app.include_router(auth.workspaces_router)
app.include_router(datasets.router)
app.include_router(analysis.router)
app.include_router(analysis.recent_router)
app.include_router(conversations.router)
app.include_router(dashboards_router)
app.include_router(data_models_router)
app.include_router(reports_router)
app.include_router(report_distribution_router)
app.include_router(report_public_router)
app.include_router(investigations_router.router)


@app.on_event("startup")
async def start_report_scheduler() -> None:
    """Phase 22 scheduled delivery (spec §27/§29): a small in-process loop
    when SOULY_SCHEDULER_ENABLED=true. No threads when disabled — the app
    never depends on scheduling infrastructure to run."""
    if not get_settings().scheduler_enabled:
        logger.info("report_scheduler_disabled")
        return

    import asyncio
    from datetime import datetime, timezone

    from app.database import SessionLocal
    from app.reports.distribution_service import ReportScheduleService

    async def _loop() -> None:
        interval = get_settings().scheduler_interval_seconds
        while True:
            try:
                db = SessionLocal()
                try:
                    await ReportScheduleService(db).run_due_schedules(datetime.now(timezone.utc))
                finally:
                    db.close()
            except Exception:
                logger.exception("report_scheduler_tick_failed")
            await asyncio.sleep(interval)

    app.state.scheduler_task = asyncio.create_task(_loop())
    logger.info("report_scheduler_started interval_seconds=%d", get_settings().scheduler_interval_seconds)
