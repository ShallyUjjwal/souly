import logging

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db

router = APIRouter(tags=["health"])
logger = logging.getLogger(__name__)


@router.get("/health")
def health_check() -> dict[str, str]:
    settings = get_settings()
    return {"status": "ok", "service": settings.app_name}


@router.get("/health/db")
def health_check_db(db: Session = Depends(get_db)) -> JSONResponse:
    """Verifies the API can actually reach PostgreSQL, not just that the process is up.

    Returns 503 (not an unhandled 500) when the database is unreachable, so
    orchestrators see a clean signal and clients never get a stack trace."""
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        logger.warning("Database health check failed", exc_info=True)
        return JSONResponse(
            status_code=503,
            content={"status": "degraded", "database": "unreachable"},
        )
    return JSONResponse(status_code=200, content={"status": "ok", "database": "connected"})
