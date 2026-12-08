"""Derived datasets (Phase 20): explicit physical materialization of a virtual
join, plus bounded preview.

This is the ONLY code path in the data-models feature that creates a physical
table -- and it does so only on an explicit user action. Relationships and
analyses never merge anything (see service.py / join_path.py).

Safety properties:
- The JOIN plan is resolved server-side from ACCEPTED relationships only
  (JoinPathResolver); ambiguity (AMBIGUOUS_JOIN_PATH) and cycles
  (MODEL_HAS_CYCLE) are rejected, never silently resolved.
- Every identifier in the generated SQL is either a system-generated table
  name (souly_dataset_* / souly_derived_*) or an ingestion-normalized column
  name, quoted via quote_identifier. User input (the display name) never
  becomes an SQL identifier.
- The materialized Dataset is a NORMAL Dataset: analyzed with the existing
  single-table pipeline, no special casing downstream. Lineage is stored in
  derived_dataset_lineage. No scheduled refresh (out of scope for Phase 20).
"""

import logging
import re
import uuid
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.data_models.fanout import analyze_fanout
from app.data_models.join_path import JoinPath, JoinPathResolver
from app.data_models.schemas import (
    DerivedDatasetColumn,
    DerivedDatasetPreviewResponse,
    DerivedDatasetRequest,
)
from app.models import DataColumn, DataModel, DataModelTable, Dataset, DerivedDatasetLineage
from app.services.profiling_service import ProfilingService
from app.utils.errors import NotFoundError, SoulyError, ValidationFailedError
from app.utils.sql_identifiers import quote_identifier

logger = logging.getLogger(__name__)

_DERIVED_PREFIX = "souly_derived_"
_PREVIEW_MAX_LIMIT = 100
_PREVIEW_DEFAULT_LIMIT = 50
_MAX_IDENTIFIER_LEN = 63


@dataclass(frozen=True)
class _OutputColumn:
    dataset_id: uuid.UUID
    table_name: str  # physical source table
    source_column: str
    output_name: str
    detected_type: str


@dataclass(frozen=True)
class _Plan:
    join_path: JoinPath
    aliases: dict[uuid.UUID, str]  # dataset_id -> SQL alias (t0, t1, ...)
    columns: list[_OutputColumn]
    warnings: list[str]


def _slugify(raw: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", raw.strip().lower()).strip("_")


class DerivedDatasetService:
    def __init__(self, db: Session):
        self.db = db
        self._settings = get_settings()

    # ------------------------------------------------------------------ public

    def preview(self, model: DataModel, payload: DerivedDatasetRequest, limit: int = _PREVIEW_DEFAULT_LIMIT) -> DerivedDatasetPreviewResponse:
        plan = self._build_plan(model, payload)
        limit = max(1, min(limit, _PREVIEW_MAX_LIMIT))

        select_sql = self._select_sql(plan, limit=limit)
        result = self.db.execute(text(select_sql))
        column_names = list(result.keys())
        rows = [[v for v in row] for row in result.fetchall()]

        return DerivedDatasetPreviewResponse(
            data_model_id=model.id,
            join_plan=[f"{s.source_dataset_id}.{s.source_column} = {s.target_dataset_id}.{s.target_column}" for s in plan.join_path.steps],
            warnings=plan.warnings,
            columns=column_names,
            rows=rows,
            row_count=len(rows),
        )

    def materialize(self, model: DataModel, payload: DerivedDatasetRequest) -> tuple[Dataset, DerivedDatasetLineage]:
        """Creates the physical table + a normal Dataset row + lineage. Mirrors
        ingestion's failure policy: on any materialization error the physical
        table is dropped and the Dataset row is marked failed, never left half
        created (DERIVED_DATASET_FAILED)."""
        plan = self._build_plan(model, payload)

        dataset = Dataset(
            workspace_id=model.workspace_id,
            created_by_user_id=model.created_by_user_id,
            name=payload.name.strip(),
            original_filename="(derived dataset)",
            source_type="csv",  # schema CHECK requires a known source_type
            table_name=f"{_DERIVED_PREFIX}{uuid.uuid4().hex[:20]}",
            row_count=0,
            column_count=0,
            status="processing",
        )
        self.db.add(dataset)
        self.db.commit()
        self.db.refresh(dataset)

        try:
            self._materialize_table(dataset, plan)
            self._store_lineage(dataset, model, payload, plan)
            self.db.commit()
        except SoulyError:
            self._cleanup_failed(dataset)
            raise
        except Exception as exc:
            self._cleanup_failed(dataset)
            logger.warning("Derived dataset materialization failed: %s", type(exc).__name__)
            raise SoulyError(
                code="DERIVED_DATASET_FAILED",
                message="The derived dataset could not be created.",
                status_code=502,
            ) from exc

        self.db.refresh(dataset)
        logger.info(
            "derived_dataset_created dataset_id=%s model_id=%s rows=%d",
            dataset.id, model.id, dataset.row_count,
        )
        lineage = self.db.query(DerivedDatasetLineage).filter_by(dataset_id=dataset.id).one()
        return dataset, lineage

    # ------------------------------------------------------------------ plan

    def _build_plan(self, model: DataModel, payload: DerivedDatasetRequest) -> _Plan:
        # 1) Verify every requested dataset is a model member; collect metadata.
        members: dict[uuid.UUID, DataModelTable] = {}
        for dataset_id in payload.tables:
            entry = (
                self.db.query(DataModelTable)
                .filter_by(data_model_id=model.id, dataset_id=dataset_id)
                .one_or_none()
            )
            if entry is None:
                raise ValidationFailedError(
                    code="TABLE_NOT_IN_MODEL",
                    message="One of the requested tables is not part of the data model.",
                    details={"dataset_id": str(dataset_id)},
                )
            members[dataset_id] = entry

        # 2) Resolve which relationships define the join plan.
        from app.models import DataRelationship

        if payload.relationship_ids:
            relationships = []
            for rid in payload.relationship_ids:
                rel = self.db.get(DataRelationship, rid)
                if (
                    rel is None
                    or rel.data_model_id != model.id
                    or rel.status not in ("accepted", "manual")
                ):
                    raise ValidationFailedError(
                        code="RELATIONSHIP_INVALID",
                        message="Only accepted relationships of this model can define a derived dataset.",
                        details={"relationship_id": str(rid)},
                    )
                relationships.append(rel)
            # Every explicitly chosen relationship must be used by the plan;
            # leftover edges mean the selection contains a cycle.
            resolver = JoinPathResolver(model, relationships)
            join_path = resolver.resolve([str(t) for t in payload.tables])
            used_ids = {s.relationship_id for s in join_path.steps}
            unused = [r for r in relationships if str(r.id) not in used_ids]
            if unused:
                raise ValidationFailedError(
                    code="MODEL_HAS_CYCLE",
                    message="The selected relationships form a cycle and cannot be materialized.",
                    details={"unused_relationship_ids": [str(r.id) for r in unused]},
                )
        else:
            accepted = (
                self.db.query(DataRelationship)
                .filter(
                    DataRelationship.data_model_id == model.id,
                    DataRelationship.status.in_(("accepted", "manual")),
                )
                .all()
            )
            resolver = JoinPathResolver(model, accepted)
            join_path = resolver.resolve([str(t) for t in payload.tables])

        # 3) Warn (not block) about fanout multiplicity in the plan.
        all_accepted = (
            self.db.query(DataRelationship)
            .filter(
                DataRelationship.data_model_id == model.id,
                DataRelationship.status.in_(("accepted", "manual")),
            )
            .all()
        )
        path_ids = [uuid.UUID(t) for t in join_path.tables]
        fanout = analyze_fanout(all_accepted, path_ids)
        warnings = [
            "This join can produce duplicated rows on the 'many' side of a one-to-many "
            "relationship. Aggregating measures over the derived dataset will double-count "
            "unless aggregated at the correct grain."
        ] if fanout.has_risk else []

        # 4) Resolve output columns (explicit selection or all member columns).
        columns = self._resolve_columns(members, payload.columns)

        # 5) Assign SQL aliases (t0..tn in join order). Keyed by UUID to match
        # _OutputColumn.dataset_id / _select_sql's UUID lookups.
        aliases = {uuid.UUID(t): f"t{i}" for i, t in enumerate(join_path.tables)}

        return _Plan(join_path=join_path, aliases=aliases, columns=columns, warnings=warnings)

    def _resolve_columns(
        self, members: dict[uuid.UUID, DataModelTable], requested: list[DerivedDatasetColumn]
    ) -> list[_OutputColumn]:
        """Determines the output column list. With no explicit selection every
        member column is included; with one, every requested column must exist
        in its dataset. Output names are deduplicated deterministically: the
        raw column name first, then table-label-prefixed variants."""
        wanted: dict[uuid.UUID, list[str]] = {}
        explicit_output: dict[tuple[uuid.UUID, str], str | None] = {}
        if requested:
            for item in requested:
                if item.source_dataset_id not in members:
                    raise ValidationFailedError(
                        code="TABLE_NOT_IN_MODEL",
                        message="A selected column belongs to a table that is not part of the model.",
                        details={"dataset_id": str(item.source_dataset_id)},
                    )
                wanted.setdefault(item.source_dataset_id, []).append(item.column_name)
                explicit_output[(item.source_dataset_id, item.column_name)] = item.output_name

        output_columns: list[_OutputColumn] = []
        used_names: set[str] = set()
        for ds_id, entry in members.items():
            dataset = entry.dataset
            label = _slugify(entry.alias or dataset.name) or "table"
            cols = (
                self.db.query(DataColumn)
                .filter_by(dataset_id=ds_id)
                .order_by(DataColumn.column_name)
                .all()
            )
            by_name = {c.column_name: c for c in cols}
            names = wanted.get(ds_id) or [c.column_name for c in cols]
            for name in names:
                meta = by_name.get(name)
                if meta is None:
                    raise ValidationFailedError(
                        code="RELATIONSHIP_INVALID",
                        message=f"Column '{name}' does not exist in dataset '{dataset.name}'.",
                        details={"dataset_id": str(ds_id), "column_name": name},
                    )
                output = explicit_output.get((ds_id, name)) or name
                output = _slugify(output) or _slugify(name)
                if output in used_names:
                    output = f"{label}_{name}"[:_MAX_IDENTIFIER_LEN]
                suffix = 2
                while output in used_names:
                    tail = f"_{suffix}"
                    output = f"{output[: _MAX_IDENTIFIER_LEN - len(tail)]}{tail}"
                    suffix += 1
                used_names.add(output)
                output_columns.append(
                    _OutputColumn(
                        dataset_id=ds_id,
                        table_name=dataset.table_name,
                        source_column=name,
                        output_name=output,
                        detected_type=meta.effective_type,
                    )
                )
        return output_columns

    # ------------------------------------------------------------------- SQL

    def _select_sql(self, plan: _Plan, limit: int | None = None) -> str:
        aliases = plan.aliases
        # Anchor = the resolver's start table = join_path.tables[0]. The
        # resolver guarantees every step's source is already in the FROM/JOIN
        # chain by the time that step applies, so applying steps in order is
        # always well-formed.
        anchor = uuid.UUID(plan.join_path.tables[0])
        from_sql = quote_identifier(self._physical_table(anchor))
        select_parts: list[str] = []
        for col in plan.columns:
            alias = aliases[col.dataset_id]
            select_parts.append(
                f"{alias}.{quote_identifier(col.source_column)} AS {quote_identifier(col.output_name)}"
            )
        seen_tables: set[uuid.UUID] = {anchor}
        join_sql_parts: list[str] = []
        for step in plan.join_path.steps:
            src_id = uuid.UUID(step.source_dataset_id)
            tgt_id = uuid.UUID(step.target_dataset_id)
            if tgt_id not in seen_tables:
                join_sql_parts.append(
                    f"{step.join_type.upper()} JOIN {quote_identifier(self._physical_table(tgt_id))} AS {aliases[tgt_id]}"
                    f" ON {aliases[src_id]}.{quote_identifier(step.source_column)}"
                    f" = {aliases[tgt_id]}.{quote_identifier(step.target_column)}"
                )
                seen_tables.add(tgt_id)
            elif src_id not in seen_tables:
                # Step stored against the join direction we traversed: swapped
                # when the resolver walked the relationship backwards.
                join_sql_parts.append(
                    f"{step.join_type.upper()} JOIN {quote_identifier(self._physical_table(src_id))} AS {aliases[src_id]}"
                    f" ON {aliases[tgt_id]}.{quote_identifier(step.target_column)}"
                    f" = {aliases[src_id]}.{quote_identifier(step.source_column)}"
                )
                seen_tables.add(src_id)
        sql = f"SELECT {', '.join(select_parts)} FROM {from_sql} AS {aliases[anchor]}"
        for part in join_sql_parts:
            sql += f" {part}"
        if limit is not None:
            sql += f" LIMIT {int(limit)}"
        return sql

    def _physical_table(self, dataset_id: uuid.UUID) -> str:
        dataset = self.db.get(Dataset, dataset_id)
        if dataset is None:
            raise NotFoundError(code="DATASET_NOT_FOUND", message="The requested dataset does not exist.")
        return dataset.table_name

    # ---------------------------------------------------------- materialization

    def _materialize_table(self, dataset: Dataset, plan: _Plan) -> None:
        """CREATE TABLE ... AS (SELECT ...), then DataColumn rows from source
        profiling metadata + exact null/unique counts, then the standard
        profile. Runs DDL on the session connection (transactional in PG).

        The table carries the same system _row_id column as ingested datasets
        so ALL existing dataset tooling (preview ordering, per-row identity)
        works on derived datasets unchanged."""
        ctas = (
            f"CREATE TABLE {quote_identifier(dataset.table_name)} AS "
            f"SELECT ROW_NUMBER() OVER ()::bigint AS _row_id, * FROM ({self._select_sql(plan)}) AS join_result"
        )
        self.db.execute(text(ctas))

        count_sql = text(f"SELECT COUNT(*) FROM {quote_identifier(dataset.table_name)}")
        row_count = int(self.db.execute(count_sql).scalar() or 0)

        # Exact per-column null/unique counts in ONE aggregate pass (no full
        # Python-side load, no per-column scans).
        agg_parts = ["COUNT(*) AS total_rows"]
        for col in plan.columns:
            c = quote_identifier(col.output_name)
            agg_parts.append(f"COUNT(*) FILTER (WHERE {c} IS NULL) AS nulls_{col.output_name}")
            agg_parts.append(f"COUNT(DISTINCT {c}) AS uniq_{col.output_name}")
        stats_row = (
            self.db.execute(text(f"SELECT {', '.join(agg_parts)} FROM {quote_identifier(dataset.table_name)}"))
            .mappings()
            .first()
        )

        sample_limit = self._settings.max_sample_values
        for col in plan.columns:
            sample_sql = text(
                f"SELECT DISTINCT {quote_identifier(col.output_name)} FROM {quote_identifier(dataset.table_name)} "
                f"WHERE {quote_identifier(col.output_name)} IS NOT NULL LIMIT :limit"
            )
            samples = [row[0] for row in self.db.execute(sample_sql, {"limit": sample_limit}).fetchall()]
            total_rows = stats_row["total_rows"] or 0
            self.db.add(
                DataColumn(
                    dataset_id=dataset.id,
                    column_name=col.output_name,
                    detected_type=col.detected_type,
                    nullable=(stats_row[f"nulls_{col.output_name}"] or 0) > 0,
                    null_count=int(stats_row[f"nulls_{col.output_name}"] or 0),
                    unique_count=int(stats_row[f"uniq_{col.output_name}"] or 0),
                    sample_values=samples,
                )
            )

        dataset.row_count = row_count
        dataset.column_count = len(plan.columns)
        self.db.flush()

        ProfilingService(self.db).profile_and_store(dataset)
        dataset.status = "ready"

    def _store_lineage(
        self,
        dataset: Dataset,
        model: DataModel,
        payload: DerivedDatasetRequest,
        plan: _Plan,
    ) -> None:
        transformation = {
            "kind": "join_materialization",
            "join_plan": [
                {
                    "relationship_id": s.relationship_id,
                    "source_dataset_id": s.source_dataset_id,
                    "source_column": s.source_column,
                    "target_dataset_id": s.target_dataset_id,
                    "target_column": s.target_column,
                    "join_type": s.join_type,
                }
                for s in plan.join_path.steps
            ],
            "selected_tables": [str(t) for t in payload.tables],
            "columns": [
                {
                    "source_dataset_id": str(c.dataset_id),
                    "source_table": c.table_name,
                    "source_column": c.source_column,
                    "output_name": c.output_name,
                    "detected_type": c.detected_type,
                }
                for c in plan.columns
            ],
        }
        self.db.add(
            DerivedDatasetLineage(
                dataset_id=dataset.id,
                data_model_id=model.id,
                source_dataset_ids=sorted(str(t) for t in payload.tables),
                relationship_ids=[s.relationship_id for s in plan.join_path.steps],
                transformation=transformation,
            )
        )

    def _cleanup_failed(self, dataset: Dataset) -> None:
        """Rolls back a failed materialization: drops the physical table if it
        was created and marks the Dataset row failed (mirrors ingestion)."""
        try:
            self.db.rollback()
            dataset.status = "failed"
            self.db.commit()
            self.db.execute(text(f"DROP TABLE IF EXISTS {quote_identifier(dataset.table_name)}"))
            self.db.commit()
        except Exception:  # pragma: no cover - best-effort cleanup
            self.db.rollback()
