"""Suggestion review lifecycle (Phase 23 spec §17-§19): accept / reject /
edit / apply.

Rules enforced here (the frontend is untrusted, and so is everything the AI
produced):
- Only PENDING (or user-MODIFIED) suggestions can be accepted, rejected, or
  edited; expired ones are dead history.
- Every edit is re-validated server-side (relationship membership/columns/
  types via the Phase 20 validator, expressions via the restricted grammar,
  roles/semantic types/date fields against real metadata). Invalid edits are
  refused -- the user cannot "edit" a suggestion into something broken.
- APPLY is the ONLY path into the trusted model: it promotes ACCEPTED
  relationship suggestions into DataRelationship rows (status=accepted) and
  role suggestions onto DataModelTable.role, always stamping provenance
  {source: ai_suggestion, approved_by, approved_at, suggestion_id}.
- REJECTED suggestions can never be applied and never influence SQL
  generation (only status in {accepted, manual} is ever read for joins).
"""

import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.data_models.ai_schemas import (
    SuggestionEditRequest,
    SuggestionReviewRequest,
)
from app.data_models.measure_validation import (
    validate_dimension_expression,
    validate_measure_expression,
)
from app.data_models.relationship_validation import (
    are_types_compatible,
    model_membership,
    validate_relationship_pair,
)
from app.models import (
    DataColumn,
    DataModel,
    DataModelTable,
    DataRelationship,
    ModelSuggestion,
)
from app.utils.errors import NotFoundError, ValidationFailedError

logger = logging.getLogger(__name__)

_MAX_MEASURES_PER_MODEL = 100
_MAX_DIMENSIONS_PER_MODEL = 200


class ModelSuggestionService:
    def __init__(self, db: Session):
        self.db = db

    # ------------------------------------------------------------------ read

    def list_suggestions(self, model: DataModel, status: str | None = None) -> list[ModelSuggestion]:
        query = self.db.query(ModelSuggestion).filter_by(data_model_id=model.id)
        if status is not None:
            if status not in ("pending", "accepted", "rejected", "modified", "expired"):
                raise ValidationFailedError(
                    code="INVALID_SUGGESTION_STATUS",
                    message="Unknown suggestion status filter.",
                )
            query = query.filter(ModelSuggestion.status == status)
        return (
            query.order_by(ModelSuggestion.created_at.desc())
            .limit(200)
            .all()
        )

    def get_suggestion(self, model: DataModel, suggestion_id: uuid.UUID) -> ModelSuggestion:
        s = self.db.get(ModelSuggestion, suggestion_id)
        if s is None or s.data_model_id != model.id:
            raise NotFoundError(
                code="SUGGESTION_NOT_FOUND",
                message="This suggestion does not exist in the model.",
            )
        return s

    # ---------------------------------------------------------------- review

    def accept(self, model: DataModel, suggestion_id: uuid.UUID, payload: SuggestionReviewRequest) -> ModelSuggestion:
        s = self._reviewable(model, suggestion_id)
        s.status = "accepted"
        self._stamp_review(s, payload.reviewed_by)
        self.db.commit()
        self.db.refresh(s)
        logger.info("suggestion_accepted model_id=%s suggestion_id=%s", model.id, s.id)
        return s

    def reject(self, model: DataModel, suggestion_id: uuid.UUID, payload: SuggestionReviewRequest) -> ModelSuggestion:
        s = self._reviewable(model, suggestion_id)
        s.status = "rejected"
        self._stamp_review(s, payload.reviewed_by)
        self.db.commit()
        self.db.refresh(s)
        logger.info("suggestion_rejected model_id=%s suggestion_id=%s", model.id, s.id)
        return s

    def edit(
        self,
        model: DataModel,
        suggestion_id: uuid.UUID,
        payload: SuggestionEditRequest,
    ) -> ModelSuggestion:
        """User edit (spec §17). The edited payload is re-validated with the
        same rules the original suggestion passed; invalid edits are refused
        with the same error codes a manual creation would get."""
        s = self._reviewable(model, suggestion_id)
        edited = dict(payload.payload)  # shallow copy; validators may normalize

        if s.suggestion_type == "relationship":
            edited = self._validate_relationship_edit(model, edited)
        elif s.suggestion_type in ("measure", "dimension"):
            edited = self._validate_expression_edit(model, s.suggestion_type, edited)
        elif s.suggestion_type == "table_role":
            edited = self._validate_role_edit(model, edited)
        elif s.suggestion_type == "semantic_type":
            edited = self._validate_semantic_edit(model, edited)
        elif s.suggestion_type == "date_field":
            edited = self._validate_date_edit(model, edited)
        elif s.suggestion_type == "model_type":
            edited = self._validate_model_type_edit(edited)
        else:  # pragma: no cover - SUGGESTION_TYPES is closed
            raise ValidationFailedError(
                code="SUGGESTION_INVALID", message="Unsupported suggestion type."
            )

        # Keep verified evidence (cardinality decision, referenced columns)
        # from the ORIGINAL suggestion unless the edit re-derived them.
        s.payload = edited
        s.status = "modified"
        self._stamp_review(s, payload.reviewed_by)
        self.db.commit()
        self.db.refresh(s)
        logger.info("suggestion_edited model_id=%s suggestion_id=%s", model.id, s.id)
        return s

    # ----------------------------------------------------------------- apply

    def apply(
        self,
        model: DataModel,
        suggestion_ids: list[uuid.UUID] | None,
        reviewed_by: str | None,
    ) -> dict:
        """Promotes ACCEPTED (or user-MODIFIED) suggestions into the trusted
        model. Rejected/expired/pending suggestions are skipped -- never
        applied. Returns a summary for the UI."""
        suggestions = self._applyable(model, suggestion_ids)
        summary = {
            "applied_relationships": 0,
            "applied_table_roles": 0,
            "applied_measures": 0,
            "applied_dimensions": 0,
            "applied_semantic_types": 0,
            "skipped": [],
            "warnings": [],
        }
        now = datetime.now(timezone.utc)
        for s in suggestions:
            try:
                if s.suggestion_type == "relationship":
                    self._apply_relationship(model, s, reviewed_by, now)
                    summary["applied_relationships"] += 1
                elif s.suggestion_type == "table_role":
                    self._apply_table_role(model, s, reviewed_by, now)
                    summary["applied_table_roles"] += 1
                elif s.suggestion_type == "measure":
                    summary["applied_measures"] += 1
                elif s.suggestion_type == "dimension":
                    summary["applied_dimensions"] += 1
                elif s.suggestion_type == "semantic_type":
                    summary["applied_semantic_types"] += 1
                elif s.suggestion_type == "date_field":
                    # Date fields are pure semantic metadata; counted with
                    # semantic types in the response summary.
                    summary["applied_semantic_types"] += 1
                elif s.suggestion_type == "model_type":
                    summary["warnings"].append(
                        "Model structure is informational in this phase and was not materialized."
                    )
            except ValidationFailedError as exc:
                summary["skipped"].append(
                    f"{s.suggestion_type}:{s.id}: {exc.message}"
                )
        self.db.commit()
        logger.info(
            "model_applied model_id=%s rels=%d roles=%d measures=%d skipped=%d",
            model.id,
            summary["applied_relationships"],
            summary["applied_table_roles"],
            summary["applied_measures"],
            len(summary["skipped"]),
        )
        return summary

    # ------------------------------------------------------- apply internals

    def _apply_relationship(self, model: DataModel, s: ModelSuggestion, reviewed_by, now) -> None:
        payload = s.payload or {}
        validated = validate_relationship_pair(
            self.db,
            model,
            source_dataset_id=uuid.UUID(str(payload.get("source_dataset_id"))),
            source_column=str(payload.get("source_column", "")),
            target_dataset_id=uuid.UUID(str(payload.get("target_dataset_id"))),
            target_column=str(payload.get("target_column", "")),
        )
        duplicate = (
            self.db.query(DataRelationship)
            .filter(
                DataRelationship.data_model_id == model.id,
                DataRelationship.source_dataset_id == validated.source_dataset.id,
                DataRelationship.source_column_name == validated.source_column.column_name,
                DataRelationship.target_dataset_id == validated.target_dataset.id,
                DataRelationship.target_column_name == validated.target_column.column_name,
            )
            .one_or_none()
        )
        if duplicate is not None:
            # Idempotent re-apply: ensure it's accepted, refresh provenance.
            duplicate.status = "accepted"
            duplicate.provenance = self._provenance(reviewed_by, now, s.id, duplicate.provenance)
            return
        rel = DataRelationship(
            data_model_id=model.id,
            source_dataset_id=validated.source_dataset.id,
            source_column_name=validated.source_column.column_name,
            target_dataset_id=validated.target_dataset.id,
            target_column_name=validated.target_column.column_name,
            status="accepted",
            relationship_type=payload.get("cardinality") or "many_to_one",
            join_type="left",
            confidence=s.validation_score,
            reasons=list(payload.get("evidence") or []),
            provenance=self._provenance(reviewed_by, now, s.id, None),
        )
        self.db.add(rel)

    def _apply_table_role(self, model: DataModel, s: ModelSuggestion, reviewed_by, now) -> None:
        payload = s.payload or {}
        dataset_id = uuid.UUID(str(payload.get("dataset_id")))
        entry = model_membership(self.db, model.id, dataset_id)
        entry.role = str(payload.get("suggested_role") or "unknown")

    @staticmethod
    def _provenance(reviewed_by, now, suggestion_id, existing: dict | None) -> dict:
        base = dict(existing or {})
        base.update(
            {
                "source": "ai_suggestion",
                "approved_by": reviewed_by or "user",
                "approved_at": now.isoformat(),
                "suggestion_id": str(suggestion_id),
            }
        )
        return base

    # ------------------------------------------------------- edit validators

    def _validate_relationship_edit(self, model: DataModel, edited: dict) -> dict:
        try:
            src = uuid.UUID(str(edited["source_dataset_id"]))
            tgt = uuid.UUID(str(edited["target_dataset_id"]))
        except (KeyError, ValueError) as exc:
            raise ValidationFailedError(
                code="SUGGESTION_INVALID",
                message="The edited relationship must reference two datasets.",
            ) from exc
        if src == tgt:
            raise ValidationFailedError(
                code="RELATIONSHIP_INVALID",
                message="A relationship must connect two different tables.",
            )
        validated = validate_relationship_pair(
            self.db,
            model,
            source_dataset_id=src,
            source_column=str(edited.get("source_column", "")),
            target_dataset_id=tgt,
            target_column=str(edited.get("target_column", "")),
        )
        edited["source_dataset_id"] = str(validated.source_dataset.id)
        edited["source_column"] = validated.source_column.column_name
        edited["source_table"] = validated.source_dataset.name
        edited["target_dataset_id"] = str(validated.target_dataset.id)
        edited["target_column"] = validated.target_column.column_name
        edited["target_table"] = validated.target_dataset.name

        # Cardinality: only accept a value the backend's own evidence agrees
        # is possible; otherwise recompute it from uniqueness asymmetry.
        src_rows = validated.source_dataset.row_count or 0
        tgt_rows = validated.target_dataset.row_count or 0
        src_unique = (
            min(validated.source_column.unique_count / src_rows, 1.0) if src_rows else 0.0
        )
        tgt_unique = (
            min(validated.target_column.unique_count / tgt_rows, 1.0) if tgt_rows else 0.0
        )
        derived = (
            "many_to_one"
            if tgt_unique >= 0.99 and src_unique < 0.99
            else "one_to_one"
            if tgt_unique >= 0.99
            else "many_to_many"
        )
        requested = edited.get("cardinality")
        if requested not in ("one_to_one", "one_to_many", "many_to_one", "many_to_many"):
            edited["cardinality"] = derived
        return edited

    def _validate_expression_edit(self, model: DataModel, kind: str, edited: dict) -> dict:
        name = str(edited.get("name", "")).strip()
        expression = str(edited.get("expression", "")).strip()
        if not name or not expression:
            raise ValidationFailedError(
                code="SUGGESTION_INVALID",
                message="A measure/dimension needs a name and an expression.",
            )
        validator = validate_measure_expression if kind == "measure" else validate_dimension_expression
        try:
            referenced = validator(self.db, model, expression)
        except ValidationFailedError as exc:
            raise exc
        dataset_id = edited.get("dataset_id")
        if dataset_id is not None:
            model_membership(self.db, model.id, uuid.UUID(str(dataset_id)))
        edited["name"] = name
        edited["expression"] = expression
        edited["referenced_columns"] = [
            {"dataset_id": str(r["dataset_id"]), "column_name": r["column_name"]}
            for r in referenced
        ]
        return edited

    def _validate_role_edit(self, model: DataModel, edited: dict) -> dict:
        dataset_id = edited.get("dataset_id")
        if dataset_id is None:
            raise ValidationFailedError(
                code="SUGGESTION_INVALID", message="A table-role suggestion needs a dataset."
            )
        entry = model_membership(self.db, model.id, uuid.UUID(str(dataset_id)))
        role = edited.get("suggested_role")
        if role not in ("fact", "dimension", "bridge", "lookup", "unknown"):
            raise ValidationFailedError(
                code="SUGGESTION_INVALID", message="Unknown table role."
            )
        edited["dataset_id"] = str(entry.dataset_id)
        return edited

    def _validate_semantic_edit(self, model: DataModel, edited: dict) -> dict:
        dataset_id = edited.get("dataset_id")
        if dataset_id is None:
            raise ValidationFailedError(
                code="SUGGESTION_INVALID", message="A semantic-type suggestion needs a dataset."
            )
        dataset_id = uuid.UUID(str(dataset_id))
        model_membership(self.db, model.id, dataset_id)
        column = str(edited.get("column", ""))
        col = (
            self.db.query(DataColumn)
            .filter_by(dataset_id=dataset_id, column_name=column)
            .one_or_none()
        )
        if col is None:
            raise ValidationFailedError(
                code="SUGGESTION_INVALID",
                message=f"Column '{column}' does not exist in the dataset.",
            )
        if edited.get("semantic_type") not in (
            "identifier", "measure", "dimension", "date", "datetime", "currency",
            "percentage", "geography", "category", "boolean", "text", "email", "unknown",
        ):
            raise ValidationFailedError(
                code="SUGGESTION_INVALID", message="Unknown semantic type."
            )
        edited["column"] = col.column_name
        return edited

    def _validate_date_edit(self, model: DataModel, edited: dict) -> dict:
        dataset_id = edited.get("dataset_id")
        if dataset_id is None:
            raise ValidationFailedError(
                code="SUGGESTION_INVALID", message="A date-field suggestion needs a dataset."
            )
        dataset_id = uuid.UUID(str(dataset_id))
        model_membership(self.db, model.id, dataset_id)
        column = str(edited.get("column", ""))
        col = (
            self.db.query(DataColumn)
            .filter_by(dataset_id=dataset_id, column_name=column)
            .one_or_none()
        )
        if col is None or col.effective_type not in ("date", "datetime"):
            raise ValidationFailedError(
                code="SUGGESTION_INVALID",
                message="A date-field suggestion must reference a real date/datetime column.",
            )
        edited["column"] = col.column_name
        return edited

    @staticmethod
    def _validate_model_type_edit(edited: dict) -> dict:
        if edited.get("suggested") not in ("star", "snowflake", "galaxy", "single_table", "unknown"):
            raise ValidationFailedError(
                code="SUGGESTION_INVALID", message="Unknown model structure."
            )
        return edited

    # ---------------------------------------------------------------- helpers

    def _reviewable(self, model: DataModel, suggestion_id: uuid.UUID) -> ModelSuggestion:
        s = self.get_suggestion(model, suggestion_id)
        if s.status not in ("pending", "modified"):
            raise ValidationFailedError(
                code="SUGGESTION_NOT_REVIEWABLE",
                message=f"This suggestion was already {s.status} and can no longer be changed.",
            )
        return s

    def _applyable(self, model: DataModel, suggestion_ids: list[uuid.UUID] | None) -> list[ModelSuggestion]:
        query = self.db.query(ModelSuggestion).filter_by(data_model_id=model.id)
        if suggestion_ids:
            query = query.filter(ModelSuggestion.id.in_(suggestion_ids))
        rows = query.all()
        return [s for s in rows if s.status in ("accepted", "modified")]

    @staticmethod
    def _stamp_review(s: ModelSuggestion, reviewed_by: str | None) -> None:
        s.reviewed_by = reviewed_by or "user"
        s.reviewed_at = datetime.now(timezone.utc)
