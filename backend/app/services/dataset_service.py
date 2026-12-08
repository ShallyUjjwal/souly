"""Dataset management: list, detail, preview, delete.

Preview and delete both resolve dataset_id -> the verified Dataset row -> its
trusted, system-generated table_name; the caller never supplies (and the SQL
built here never interpolates) a raw table name.
"""

import uuid
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.guest.fence import acquire as acquire_guest_fence
from app.models import Dashboard, DashboardItem, DataColumn, Dataset, Report, ReportBlock, ReportSection
from app.utils.errors import NotFoundError, SoulyError
from app.utils.sql_identifiers import quote_identifier


class DatasetService:
    def __init__(self, db: Session):
        self.db = db

    # ------------------------------------------------------------------ read

    def list_datasets(
        self,
        *,
        workspace_id: uuid.UUID | None = None,
        guest_session_id: uuid.UUID | None = None,
    ) -> list[Dataset]:
        """List datasets for exactly one owner kind.

        A guest session must never fall through to the unfiltered branch: that
        branch exists only for the AUTH_REQUIRED=false test mode, and treating
        it as "no filter" is how a listing endpoint leaks other sessions' rows.
        """
        query = self.db.query(Dataset)
        if guest_session_id is not None:
            query = query.filter(Dataset.guest_session_id == guest_session_id)
        elif workspace_id is not None:
            query = query.filter(Dataset.workspace_id == workspace_id)
        return query.order_by(Dataset.created_at.desc()).all()

    def get_dataset(self, dataset_id: uuid.UUID) -> Dataset:
        dataset = self.db.get(Dataset, dataset_id)
        if dataset is None:
            raise NotFoundError(code="DATASET_NOT_FOUND", message="The requested dataset does not exist.")
        return dataset

    def ordered_columns(self, dataset: Dataset) -> list[DataColumn]:
        """DataColumn rows in the dataset table's actual physical column order.

        A plain ORM query has no guaranteed row order, and excluded columns no
        longer exist in the table, so order is read from PostgreSQL's catalog
        (scoped to exactly this dataset's physical table).
        """
        order = self._physical_column_order(dataset.table_name)
        by_name = {c.column_name: c for c in self.db.query(DataColumn).filter_by(dataset_id=dataset.id).all()}
        return [by_name[name] for name in order if name in by_name]

    # --------------------------------------------------------------- preview

    def preview(
        self,
        dataset: Dataset,
        limit: int,
        offset: int,
        *,
        search: str | None = None,
        sort_by: str | None = None,
        sort_dir: str = "asc",
    ) -> tuple[list[str], list[list[Any]], int]:
        self.require_ready(dataset, action="previewed")
        if dataset.guest_session_id is not None:
            acquire_guest_fence(self.db, dataset.guest_session_id, exclusive=False)

        column_names = self._physical_column_order(dataset.table_name)
        if not column_names:
            return [], [], 0

        if sort_by and sort_by not in column_names:
            raise SoulyError(
                code="INVALID_SORT_COLUMN",
                message="The requested sort column is not part of this dataset.",
                status_code=422,
            )
        if sort_dir not in {"asc", "desc"}:
            raise SoulyError(
                code="INVALID_SORT_DIRECTION",
                message="Sort direction must be asc or desc.",
                status_code=422,
            )

        cols_sql = ", ".join(quote_identifier(c) for c in column_names)
        where = ""
        params: dict[str, Any] = {"limit": limit, "offset": offset}
        if search and search.strip():
            # Search compares the text representation of every visible column.
            # Names come from the physical catalog, values stay parameters.
            where = " WHERE " + " OR ".join(
                f"CAST({quote_identifier(c)} AS TEXT) ILIKE :search" for c in column_names
            )
            params["search"] = f"%{search.strip()}%"

        table = quote_identifier(dataset.table_name)
        total = self.db.execute(
            text(f"SELECT COUNT(*) FROM {table}{where}"),
            {k: v for k, v in params.items() if k == "search"},
        ).scalar_one()
        order = (
            f"{quote_identifier(sort_by)} {sort_dir.upper()}, _row_id ASC"
            if sort_by
            else "_row_id ASC"
        )
        sql = text(
            f"SELECT {cols_sql} FROM {table}{where} ORDER BY {order} LIMIT :limit OFFSET :offset"
        )
        result = self.db.execute(sql, params)
        rows = [list(row) for row in result.fetchall()]
        return column_names, rows, int(total)

    # ---------------------------------------------------------------- rename

    def rename_dataset(self, dataset: Dataset, name: str) -> Dataset:
        """Update only the display name.

        The physical table name is system-generated and deliberately immutable:
        analyses, previews and lineage all resolve through dataset_id, so a
        rename can never break a stored reference or an executed query.
        """
        try:
            dataset.name = name.strip()
            self.db.commit()
            self.db.refresh(dataset)
            return dataset
        except Exception as exc:
            self.db.rollback()
            raise SoulyError(
                code="DATASET_UPDATE_FAILED",
                message="The dataset name could not be updated.",
                status_code=500,
            ) from exc

    # ---------------------------------------------------------------- delete

    def delete_dataset(self, dataset: Dataset) -> None:
        table_name = dataset.table_name
        raw_table_name = dataset.raw_table_name
        if dataset.guest_session_id is not None:
            # Destroying a relation is exclusive: it must not race another
            # guest operation or the purge.
            acquire_guest_fence(self.db, dataset.guest_session_id, exclusive=True)
        try:
            # DataColumn/Analysis/Conversation(->ConversationMessage)/DatasetProfile
            # all cascade via ON DELETE CASCADE -- no need to delete them explicitly.
            # DashboardItems reference analyses with ON DELETE RESTRICT (a board
            # must never expose a broken reference), so boards are removed first;
            # Dashboards themselves would cascade from the dataset anyway.
            self.db.query(DashboardItem).filter(
                DashboardItem.dashboard_id.in_(
                    select(Dashboard.id).where(Dashboard.dataset_id == dataset.id)
                )
            ).delete(synchronize_session=False)
            # Phase 21: reports sourced on this dataset are removed first for
            # the same reason -- their blocks RESTRICT analysis deletion, and
            # a report whose entire source is gone has no meaning.
            self.db.query(ReportBlock).filter(
                ReportBlock.report_id.in_(select(Report.id).where(Report.dataset_id == dataset.id))
            ).delete(synchronize_session=False)
            self.db.query(ReportSection).filter(
                ReportSection.report_id.in_(select(Report.id).where(Report.dataset_id == dataset.id))
            ).delete(synchronize_session=False)
            self.db.query(Report).filter(Report.dataset_id == dataset.id).delete(
                synchronize_session=False
            )
            self.db.delete(dataset)
            self.db.flush()
            self.db.execute(text(f"DROP TABLE IF EXISTS {quote_identifier(table_name)}"))
            if raw_table_name and raw_table_name != table_name:
                self.db.execute(text(f"DROP TABLE IF EXISTS {quote_identifier(raw_table_name)}"))
            self.db.commit()
        except Exception as exc:
            self.db.rollback()
            raise SoulyError(
                code="DATASET_DELETE_FAILED",
                message="The dataset could not be deleted.",
                status_code=500,
            ) from exc

    # ------------------------------------------------------------------ misc

    def require_ready(self, dataset: Dataset, action: str) -> None:
        if dataset.status == "processing":
            raise SoulyError(
                code="DATASET_NOT_READY",
                message=f"The dataset is not ready to be {action}.",
                status_code=409,
            )
        if dataset.status == "failed":
            raise SoulyError(
                code="DATASET_INGESTION_FAILED",
                message=f"This dataset failed to ingest and cannot be {action}.",
                status_code=409,
            )

    def _physical_column_order(self, table_name: str) -> list[str]:
        sql = text(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = :table_name AND column_name != '_row_id' "
            "ORDER BY ordinal_position"
        )
        return [row[0] for row in self.db.execute(sql, {"table_name": table_name}).fetchall()]
