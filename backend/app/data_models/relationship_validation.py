"""Server-side relationship validation (Phase 20). Never trust a relationship
proposal from the frontend (or the AI): both endpoints must be member datasets
of the model, both columns must really exist in those datasets' profiled
metadata, and the column types must be plausibly joinable.
"""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models import DataColumn, DataModel, Dataset
from app.utils.errors import NotFoundError, ValidationFailedError

# detected_type groups that can be joined to each other. Identifiers are
# integers/strings; dates can join to dates; floats to numerics. A string is
# deliberately NOT compatible with an integer even when both look like ids --
# silent casts at join time are how wrong results get manufactured.
_COMPATIBLE_TYPE_GROUPS: dict[str, set[str]] = {
    "integer": {"integer", "float", "numeric"},
    "float": {"float", "numeric", "integer"},
    "numeric": {"numeric", "float", "integer"},
    "string": {"string"},
    "boolean": {"boolean"},
    "date": {"date", "datetime"},
    "datetime": {"datetime", "date"},
}


@dataclass(frozen=True)
class ValidatedRelationshipPair:
    source_dataset: Dataset
    source_column: DataColumn
    target_dataset: Dataset
    target_column: DataColumn


def _type_group(detected_type: str) -> set[str]:
    return _COMPATIBLE_TYPE_GROUPS.get(detected_type, {detected_type})


def are_types_compatible(source_type: str, target_type: str) -> bool:
    """Deterministic, documented compatibility rule: two columns are joinable
    when their detected types fall in the same compatibility group. Used by
    manual validation, detection pre-filtering, and analysis-time checks."""
    return bool(_type_group(source_type) & _type_group(target_type))


def validate_relationship_pair(
    db: Session,
    model: DataModel,
    *,
    source_dataset_id,
    source_column: str,
    target_dataset_id,
    target_column: str,
) -> ValidatedRelationshipPair:
    """Validates one proposed relationship pair end-to-end and returns the
    verified Dataset + DataColumn objects. Raises the Phase 20 error codes:
    DATASET_NOT_FOUND / TABLE_NOT_IN_MODEL / RELATIONSHIP_INVALID (missing
    column) / INCOMPATIBLE_COLUMNS (type mismatch)."""
    source = db.get(Dataset, source_dataset_id)
    if source is None:
        raise NotFoundError(code="DATASET_NOT_FOUND", message="The requested dataset does not exist.")
    target = db.get(Dataset, target_dataset_id)
    if target is None:
        raise NotFoundError(code="DATASET_NOT_FOUND", message="The requested dataset does not exist.")

    # Both endpoints must be members of THIS model (no cross-model misuse).
    model_membership(db, model.id, source.id)
    model_membership(db, model.id, target.id)

    source_col = (
        db.query(DataColumn)
        .filter_by(dataset_id=source.id, column_name=source_column)
        .one_or_none()
    )
    if source_col is None:
        raise ValidationFailedError(
            code="RELATIONSHIP_INVALID",
            message=f"Column '{source_column}' does not exist in dataset '{source.name}'.",
            details={"dataset_id": str(source.id), "column_name": source_column},
        )
    target_col = (
        db.query(DataColumn)
        .filter_by(dataset_id=target.id, column_name=target_column)
        .one_or_none()
    )
    if target_col is None:
        raise ValidationFailedError(
            code="RELATIONSHIP_INVALID",
            message=f"Column '{target_column}' does not exist in dataset '{target.name}'.",
            details={"dataset_id": str(target.id), "column_name": target_column},
        )

    if not are_types_compatible(source_col.effective_type, target_col.effective_type):
        raise ValidationFailedError(
            code="INCOMPATIBLE_COLUMNS",
            message=(
                f"Columns '{source_column}' ({source_col.effective_type}) and "
                f"'{target_column}' ({target_col.effective_type}) have incompatible types."
            ),
            details={
                "source_type": source_col.effective_type,
                "target_type": target_col.effective_type,
            },
        )

    return ValidatedRelationshipPair(
        source_dataset=source,
        source_column=source_col,
        target_dataset=target,
        target_column=target_col,
    )


def model_membership(db: Session, model_id, dataset_id):
    from app.models import DataModelTable

    entry = db.query(DataModelTable).filter_by(data_model_id=model_id, dataset_id=dataset_id).one_or_none()
    if entry is None:
        raise ValidationFailedError(
            code="TABLE_NOT_IN_MODEL",
            message="This dataset is not part of the data model.",
        )
    return entry
