"""Executes AI-generated SQL that has already passed SQL validation, and only
that. This is the last line of defense before the database actually runs
something -- see the module docstring on SQLValidationService for why the AI
prompt and the validator are not, on their own, sufficient trust boundaries.

Defense in depth, all independently enforced (not just documented):
  1. AI prompt instructions                      (app/ai/prompts.py -- advisory only)
  2. AST-based SQL validation + dataset isolation (SQLValidationService -- re-run here too)
  3. A fresh, dedicated, read-only transaction    (SET TRANSACTION READ ONLY)
  4. A PostgreSQL statement timeout               (SET LOCAL statement_timeout)
  5. Row-count and result-byte limits             (ResultProcessingService)

Execution runs on its own Connection from the existing `engine` (app.database),
not on the caller's ORM Session -- putting a Session's connection into a
read-only transaction would also block that same request's ordinary writes
(e.g. updating the Analysis row afterward). This is still "the existing
SQLAlchemy database layer", just a separate bounded Connection checkout from
the same engine/pool, not a second connection system.
"""

import logging
import time

from sqlalchemy import text
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from app.config import get_settings
from app.database import engine
from app.guest.fence import acquire_for_connection
from app.models import Dataset
from app.schemas.analysis_result import AnalysisResult, ExecutionMetadata
from app.services.result_processing_service import ResultProcessingService
from app.services.sql_validation_service import SQLValidationService, TablePolicy
from app.utils.errors import SoulyError

logger = logging.getLogger(__name__)

# PostgreSQL SQLSTATE for "query_canceled" -- what a statement_timeout produces.
_QUERY_CANCELED_SQLSTATE = "57014"


class SQLExecutionService:
    def execute(
        self, dataset: Dataset, sql: str, *, guest_session_id=None
    ) -> tuple[AnalysisResult, ExecutionMetadata]:
        # Never trust that the caller already validated this SQL -- re-validate
        # independently, so there is no public path from "some SQL string" to
        # "executed" that skips validation, regardless of caller behavior.
        validation = SQLValidationService(dataset.table_name).validate(sql)
        return self._execute_validated(dataset, sql, validation, guest_session_id=guest_session_id)

    def execute_multi_table(
        self,
        anchor_dataset: Dataset,
        sql: str,
        *,
        allowed_tables: list[TablePolicy],
        allowed_joins: list[tuple[str, str, str, str]],
        guest_session_id=None,
    ) -> tuple[AnalysisResult, ExecutionMetadata]:
        """Multi-table execution path (Phase 20): re-validates against the
        model's verified table set + accepted-relationship join conditions,
        then runs exactly like the single-table path (read-only transaction,
        timeout, row/byte limits). No caller can skip validation by choosing
        which method to call -- both funnel into the same _execute_validated."""
        validation = SQLValidationService(
            anchor_dataset.table_name, allowed_tables=allowed_tables, allowed_joins=allowed_joins
        ).validate(sql)
        return self._execute_validated(
            anchor_dataset, sql, validation, guest_session_id=guest_session_id
        )

    def _execute_validated(
        self, dataset: Dataset, sql: str, validation, *, guest_session_id=None
    ) -> tuple[AnalysisResult, ExecutionMetadata]:
        if not validation.valid:
            raise SoulyError(
                code="QUERY_EXECUTION_BLOCKED",
                message="This query did not pass SQL validation and cannot be executed.",
                status_code=422,
            )

        settings = get_settings()
        timeout_ms = settings.max_query_execution_seconds * 1000
        start = time.monotonic()

        try:
            with engine.connect() as connection:
                with connection.begin():
                    connection.execute(text("SET TRANSACTION READ ONLY"))
                    # Pin unqualified identifiers to the application schema.
                    # Validation separately rejects explicit non-public schemas;
                    # this prevents a permissive database search_path from
                    # resolving a generated table name to another schema.
                    connection.execute(text("SET LOCAL search_path TO public"))
                    # `timeout_ms` is our own validated int config, never request
                    # input -- SET does not support bind parameters in PostgreSQL.
                    connection.execute(text(f"SET LOCAL statement_timeout = {timeout_ms}"))
                    # Guest-owned tables are read on this separate connection, so
                    # the request session's fence does not cover them. Re-acquire
                    # the shared advisory fence here, inside this read-only
                    # transaction, before any table SQL.
                    if guest_session_id is not None:
                        acquire_for_connection(
                            connection, guest_session_id, statement_timeout_ms=timeout_ms
                        )
                    cursor_result = connection.execute(text(validation.normalized_sql))
                    column_names = list(cursor_result.keys())
                    raw_rows = cursor_result.fetchmany(settings.max_query_rows + 1)
                # `with connection.begin()` commits on clean exit -- harmless,
                # the transaction was read-only. `with engine.connect()` then
                # returns the connection to the pool, ready for reuse.
        except OperationalError as exc:
            pg_code = getattr(getattr(exc, "orig", None), "pgcode", None)
            if pg_code == _QUERY_CANCELED_SQLSTATE:
                logger.warning("Query execution timed out after %ss", settings.max_query_execution_seconds)
                raise SoulyError(
                    code="QUERY_TIMEOUT",
                    message="The analysis took too long to complete.",
                    status_code=504,
                ) from exc
            logger.warning("Query execution failed (OperationalError): %s", type(exc.orig or exc).__name__)
            raise SoulyError(
                code="QUERY_EXECUTION_FAILED",
                message="The analysis query could not be executed.",
                status_code=502,
            ) from exc
        except SQLAlchemyError as exc:
            logger.warning("Query execution failed: %s", type(exc).__name__)
            raise SoulyError(
                code="QUERY_EXECUTION_FAILED",
                message="The analysis query could not be executed.",
                status_code=502,
            ) from exc

        execution_time_ms = int((time.monotonic() - start) * 1000)
        processor = ResultProcessingService(max_rows=settings.max_query_rows, max_bytes=settings.max_result_bytes)
        result = processor.process(column_names, raw_rows)

        metadata = ExecutionMetadata(
            row_count=result.row_count,
            column_count=len(result.columns),
            columns=result.columns,
            execution_time_ms=execution_time_ms,
            truncated=result.truncated,
        )
        return result, metadata
