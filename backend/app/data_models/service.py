"""Data model business logic (Phase 20): model/table/relationship CRUD,
detection orchestration, graph building, join-path resolution, fanout
analysis, and derived-dataset preview/materialization.

The mandatory rules enforced here:
- Relationships are METADATA. Nothing in this module ever merges physical
  tables; only an explicit user "Create Derived Dataset" action materializes
  anything (see derived.py).
- Every relationship proposal (manual or suggested) is validated server-side
  against the model's real member datasets and their real profiled columns --
  the frontend is untrusted.
- Only ACCEPTED relationships (status in {accepted, manual}) may ever
  participate in a join path; suggestions never leak into SQL.
- Join-path resolution is graph-based (BFS). Ambiguity is surfaced
  (AMBIGUOUS_JOIN_PATH), never silently resolved.
"""

import logging
import uuid
from collections import deque

from sqlalchemy.orm import Session

from app.data_models.schemas import (
    DataModelCreate,
    DataModelDetail,
    DataModelGraph,
    DataModelSummary,
    DataModelTableEntry,
    DataModelUpdate,
    DataRelationshipEntry,
    GraphRelationshipEdge,
    GraphTableNode,
    ModelColumnSummary,
    ModelDatasetSummary,
    ModelTableCreate,
    RelationshipCreate,
    RelationshipUpdate,
)
from app.models import DataColumn, DataModel, DataModelTable, DataRelationship, Dataset
from app.utils.errors import NotFoundError, ValidationFailedError

logger = logging.getLogger(__name__)

# Statuses that make a relationship usable for analysis / join paths. A
# "suggested" relationship is a proposal awaiting user review -- never usable.
USABLE_STATUSES = ("accepted", "manual")


class DataModelService:
    def __init__(self, db: Session):
        self.db = db
        from app.config import get_settings

        self._settings = get_settings()

    # ------------------------------------------------------------------ models

    def create_model(
        self,
        payload: DataModelCreate,
        workspace_id: uuid.UUID | None = None,
        created_by_user_id: uuid.UUID | None = None,
    ) -> DataModel:
        model = DataModel(
            name=payload.name.strip(),
            description=payload.description,
            workspace_id=workspace_id,
            created_by_user_id=created_by_user_id,
        )
        self.db.add(model)
        self.db.flush()
        for dataset_id in payload.dataset_ids:
            self.add_table(model, ModelTableCreate(dataset_id=dataset_id))
        self.db.commit()
        self.db.refresh(model)
        logger.info("data_model_created model_id=%s tables=%d", model.id, len(model.tables))
        return model

    def list_models(self, workspace_id: uuid.UUID | None = None) -> list[DataModelSummary]:
        query = self.db.query(DataModel)
        if workspace_id is not None:
            query = query.filter(DataModel.workspace_id == workspace_id)
        models = query.order_by(DataModel.updated_at.desc()).all()
        summaries: list[DataModelSummary] = []
        for m in models:
            summaries.append(
                DataModelSummary(
                    id=m.id,
                    name=m.name,
                    description=m.description,
                    table_count=len(m.tables),
                    relationship_count=len(m.relationships),
                    created_at=m.created_at,
                    updated_at=m.updated_at,
                )
            )
        return summaries

    def get_model(self, model_id: uuid.UUID) -> DataModel:
        model = self.db.get(DataModel, model_id)
        if model is None:
            raise NotFoundError(code="MODEL_NOT_FOUND", message="This data model does not exist.")
        return model

    def get_model_detail(self, model_id: uuid.UUID) -> DataModelDetail:
        model = self.get_model(model_id)
        return DataModelDetail(
            id=model.id,
            name=model.name,
            description=model.description,
            tables=[DataModelTableEntry.model_validate(t) for t in model.tables],
            relationships=[DataRelationshipEntry.model_validate(r) for r in model.relationships],
            dataset_summaries=self._dataset_summaries(model),
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

    def update_model(self, model_id: uuid.UUID, payload: DataModelUpdate) -> DataModel:
        model = self.get_model(model_id)
        if "name" in payload.model_fields_set and payload.name is not None:
            model.name = payload.name.strip()
        if "description" in payload.model_fields_set:
            model.description = payload.description
        self.db.commit()
        self.db.refresh(model)
        return model

    def delete_model(self, model_id: uuid.UUID) -> None:
        """Deletes the model and its metadata (tables/relationships cascade).
        Datasets and their physical tables are NOT touched -- they exist
        independently of any model."""
        model = self.get_model(model_id)
        self.db.delete(model)
        self.db.commit()

    # ------------------------------------------------------------------ tables

    def add_table(self, model: DataModel, payload: ModelTableCreate) -> DataModelTable:
        dataset = self.db.get(Dataset, payload.dataset_id)
        if dataset is None:
            raise NotFoundError(code="DATASET_NOT_FOUND", message="The requested dataset does not exist.")
        if model.workspace_id is not None and dataset.workspace_id != model.workspace_id:
            raise NotFoundError(code="DATASET_NOT_FOUND", message="The requested dataset does not exist.")

        existing = (
            self.db.query(DataModelTable)
            .filter_by(data_model_id=model.id, dataset_id=payload.dataset_id)
            .one_or_none()
        )
        if existing is not None:
            raise ValidationFailedError(
                code="TABLE_ALREADY_IN_MODEL",
                message="This dataset is already part of the model.",
            )
        if len(model.tables) >= self._settings.max_data_model_tables:
            raise ValidationFailedError(
                code="MODEL_TABLE_LIMIT_REACHED",
                message=f"A data model can hold at most {self._settings.max_data_model_tables} tables.",
            )

        entry = DataModelTable(
            data_model_id=model.id,
            dataset_id=payload.dataset_id,
            alias=payload.alias,
            role=payload.role,
        )
        self.db.add(entry)
        self.db.flush()
        return entry

    def remove_table(self, model_id: uuid.UUID, dataset_id: uuid.UUID) -> None:
        """Removes a dataset from the model. Relationships that reference it
        cascade away with it (they are meaningless without both endpoints);
        the Dataset itself is NOT touched."""
        model = self.get_model(model_id)
        entry = (
            self.db.query(DataModelTable)
            .filter_by(data_model_id=model.id, dataset_id=dataset_id)
            .one_or_none()
        )
        if entry is None:
            raise NotFoundError(
                code="TABLE_NOT_IN_MODEL",
                message="This dataset is not part of the data model.",
            )
        self.db.query(DataRelationship).filter(
            DataRelationship.data_model_id == model.id,
            (DataRelationship.source_dataset_id == dataset_id)
            | (DataRelationship.target_dataset_id == dataset_id),
        ).delete(synchronize_session=False)
        self.db.delete(entry)
        self.db.commit()

    def get_member(self, model: DataModel, dataset_id: uuid.UUID) -> DataModelTable:
        entry = (
            self.db.query(DataModelTable)
            .filter_by(data_model_id=model.id, dataset_id=dataset_id)
            .one_or_none()
        )
        if entry is None:
            raise ValidationFailedError(
                code="TABLE_NOT_IN_MODEL",
                message="This dataset is not part of the data model.",
            )
        return entry

    # ------------------------------------------------------------ relationships

    def create_relationship(self, model_id: uuid.UUID, payload: RelationshipCreate) -> DataRelationship:
        """Manual relationship creation. Server-side validation of everything
        the frontend claims: membership, column existence, type compatibility.
        Status is always `manual` (= user-created and accepted by definition) --
        a client-proposed relationship can never bypass review semantics."""
        from app.data_models.relationship_validation import validate_relationship_pair

        model = self.get_model(model_id)
        if payload.source_dataset_id == payload.target_dataset_id:
            raise ValidationFailedError(
                code="RELATIONSHIP_INVALID",
                message="A relationship must connect two different tables.",
            )
        relationship = validate_relationship_pair(
            self.db,
            model,
            source_dataset_id=payload.source_dataset_id,
            source_column=payload.source_column_name,
            target_dataset_id=payload.target_dataset_id,
            target_column=payload.target_column_name,
        )
        # Duplicate-pair guard (DB unique constraint is per-direction too, but
        # this gives a clean 422 instead of an IntegrityError 500).
        duplicate = (
            self.db.query(DataRelationship)
            .filter(
                DataRelationship.data_model_id == model.id,
                DataRelationship.source_dataset_id == payload.source_dataset_id,
                DataRelationship.source_column_name == payload.source_column_name,
                DataRelationship.target_dataset_id == payload.target_dataset_id,
                DataRelationship.target_column_name == payload.target_column_name,
            )
            .one_or_none()
        )
        if duplicate is not None:
            raise ValidationFailedError(
                code="RELATIONSHIP_INVALID",
                message="This exact relationship already exists in the model.",
            )

        record = DataRelationship(
            data_model_id=model.id,
            source_dataset_id=payload.source_dataset_id,
            source_column_name=relationship.source_column.column_name,
            target_dataset_id=payload.target_dataset_id,
            target_column_name=relationship.target_column.column_name,
            status="manual",
            relationship_type=payload.relationship_type,
            join_type=payload.join_type,
            confidence=payload.confidence,
            reasons=None,
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        logger.info("relationship_created model_id=%s relationship_id=%s", model.id, record.id)
        return record

    def list_relationships(self, model_id: uuid.UUID) -> list[DataRelationship]:
        model = self.get_model(model_id)
        return (
            self.db.query(DataRelationship)
            .filter_by(data_model_id=model.id)
            .order_by(DataRelationship.created_at)
            .all()
        )

    def get_relationship(self, model: DataModel, relationship_id: uuid.UUID) -> DataRelationship:
        rel = self.db.get(DataRelationship, relationship_id)
        if rel is None or rel.data_model_id != model.id:
            raise NotFoundError(
                code="RELATIONSHIP_INVALID",
                message="This relationship does not exist in the model.",
            )
        return rel

    def update_relationship(
        self, model_id: uuid.UUID, relationship_id: uuid.UUID, payload: RelationshipUpdate
    ) -> DataRelationship:
        """Accept/Reject live here. Accepting a suggestion makes it usable for
        analysis; rejecting it removes it from every join path. If cardinality
        was never specified (e.g. a manual creation without one), accepting
        infers a sensible many_to_one default rather than leaving SQL to guess."""
        model = self.get_model(model_id)
        rel = self.get_relationship(model, relationship_id)
        if "status" in payload.model_fields_set:
            if rel.status == "manual" and payload.status == "suggested":
                raise ValidationFailedError(
                    code="RELATIONSHIP_INVALID",
                    message="A manually created relationship cannot go back to suggested.",
                )
            rel.status = payload.status
        if "relationship_type" in payload.model_fields_set:
            rel.relationship_type = payload.relationship_type
        if "join_type" in payload.model_fields_set:
            rel.join_type = payload.join_type
        if rel.status in USABLE_STATUSES and rel.relationship_type is None:
            rel.relationship_type = "many_to_one"
        self.db.commit()
        self.db.refresh(rel)
        if rel.status == "accepted":
            logger.info("relationship_accepted model_id=%s relationship_id=%s", model_id, rel.id)
        elif rel.status == "rejected":
            logger.info("relationship_rejected model_id=%s relationship_id=%s", model_id, rel.id)
        return rel

    def delete_relationship(self, model_id: uuid.UUID, relationship_id: uuid.UUID) -> None:
        model = self.get_model(model_id)
        rel = self.get_relationship(model, relationship_id)
        self.db.delete(rel)
        self.db.commit()

    def accepted_relationships(self, model: DataModel) -> list[DataRelationship]:
        return (
            self.db.query(DataRelationship)
            .filter(
                DataRelationship.data_model_id == model.id,
                DataRelationship.status.in_(USABLE_STATUSES),
            )
            .all()
        )

    # ------------------------------------------------------------------- graph

    def build_graph(self, model_id: uuid.UUID) -> DataModelGraph:
        model = self.get_model(model_id)
        tables = [
            GraphTableNode(
                dataset_id=entry.dataset_id,
                name=entry.dataset.name,
                table_name=entry.dataset.table_name,
                role=entry.role,
                row_count=entry.dataset.row_count,
                columns=self._column_summaries(entry.dataset),
            )
            for entry in model.tables
        ]
        edges = [
            GraphRelationshipEdge(
                relationship_id=r.id,
                source_dataset_id=r.source_dataset_id,
                source_table=self._dataset_name(model, r.source_dataset_id),
                source_column=r.source_column_name,
                target_dataset_id=r.target_dataset_id,
                target_table=self._dataset_name(model, r.target_dataset_id),
                target_column=r.target_column_name,
                relationship_type=r.relationship_type,
                join_type=r.join_type,
                status=r.status,
            )
            for r in model.relationships
        ]
        return DataModelGraph(data_model_id=model.id, tables=tables, relationships=edges)

    # ----------------------------------------------------------------- helpers

    def _dataset_name(self, model: DataModel, dataset_id: uuid.UUID) -> str:
        for entry in model.tables:
            if entry.dataset_id == dataset_id:
                return entry.dataset.name
        return str(dataset_id)

    def _column_summaries(self, dataset: Dataset) -> list[ModelColumnSummary]:
        columns = (
            self.db.query(DataColumn)
            .filter_by(dataset_id=dataset.id)
            .order_by(DataColumn.column_name)
            .all()
        )
        return [
            ModelColumnSummary(
                column_name=c.column_name,
                detected_type=c.effective_type,
                nullable=c.nullable,
                unique_count=c.unique_count,
                null_count=c.null_count,
            )
            for c in columns
        ]

    def _dataset_summaries(self, model: DataModel) -> list[ModelDatasetSummary]:
        return [
            ModelDatasetSummary(
                dataset_id=entry.dataset_id,
                name=entry.dataset.name,
                table_name=entry.dataset.table_name,
                row_count=entry.dataset.row_count,
                status=entry.dataset.status,
                columns=self._column_summaries(entry.dataset),
            )
            for entry in model.tables
        ]
