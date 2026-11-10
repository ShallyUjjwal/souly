"""Dataset management: list, detail, preview, delete.

Preview and delete both resolve dataset_id -> the verified Dataset row -> its
trusted, system-generated table_name; the caller never supplies (and the SQL
built here never interpolates) a raw table name.
"""

import uuid
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import Dashboard, DashboardItem, DataColumn, Dataset, Report, ReportBlock, ReportSection
from app.utils.errors import NotFoundError, SoulyError
from app.utils.sql_identifiers import quote_identifier


class DatasetService:
    def __init__(self, db: Session):
        self.db = db

    # ------------------------------------------------------------------ read

    def list_datasets(self, workspace_id: uuid.UUID | None = None) -> list[Dataset]:
        query = self.db.query(Dataset)
        if workspace_id is not None:
            query = query.filter(Dataset.workspace_id == workspace_id)
        return query.order_by(Dataset.created_at.desc()).all()

    def get_dataset(self, dataset_id: uuid.UUID) -> Dataset:
        dataset = self.db.get(Dataset, dataset_id)
        if dataset is None:
            raise NotFoundError(code="DATASET_NOT_FOUND", message="The requested dataset does not exist.")
        return dataset

    def ordered_columns(self, dataset: Dataset) -> list[DataColumn]:
        """DataColumn rows in the dataset table's actual physical column order.

        DataColumn has no explicit ordinal field, and a plain ORM query has no
        guaranteed row order -- so column order is read from PostgreSQL's own
        catalog (scoped to exactly this dataset's table) rather than guessed.
        """
        order = self._physical_column_order(dataset.table_name)
        by_name = {c.column_name: c for c in self.db.query(DataColumn).filter_by(dataset_id=dataset.id).all()}
        return [by_name[name] for name in order if name in by_name]

    # --------------------------------------------------------------- preview

    def preview(self, dataset: Dataset, limit: int, offset: int) -> tuple[list[str], list[list[Any]]]:
        self.require_ready(dataset, action="previewed")

        column_names = self._physical_column_order(dataset.table_name)
        if not column_names:
            return [], []

        cols_sql = ", ".join(quote_identifier(c) for c in column_names)
        sql = text(
            f"SELECT {cols_sql} FROM {quote_identifier(dataset.table_name)} "
            f"ORDER BY _row_id LIMIT :limit OFFSET :offset"
        )
        result = self.db.execute(sql, {"limit": limit, "offset": offset})
        rows = [list(row) for row in result.fetchall()]
        return column_names, rows

    # ---------------------------------------------------------------- delete

    def delete_dataset(self, dataset: Dataset) -> None:
        table_name = dataset.table_name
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
