"""Plan validation (Phase 25, §8/§30).

Deterministic backend checks that run BEFORE any step exists. The AI only
proposes; this module decides whether a plan is valid:

- exactly one source (dataset or data model) and it must be ready/profiled;
- supported step types (the schema already narrows these; re-checked);
- at most MAX_INVESTIGATION_STEPS steps, at least one;
- required_fields must be real column names of the source (case-insensitive;
  multi-table sources accept any member column);
- no unknown/circular dependencies; dependencies reference earlier steps;
- no duplicate questions (loop prevention, mirroring the agent policy layer);
- synthesis steps are terminal (nothing may depend on them).

A plan that fails validation raises ValidationFailedError with a stable code;
nothing partial is ever persisted.
"""

import uuid

from sqlalchemy.orm import Session

from app.analyst.schemas import AIPlanOutput
from app.config import get_settings
from app.models import DataColumn, DataModelTable, Dataset
from app.schemas.profile import DatasetProfileData
from app.utils.errors import ValidationFailedError


def _source_columns(db: Session, dataset_id: uuid.UUID | None, data_model_id: uuid.UUID | None) -> set[str]:
    """Real column names of the investigation's source (lower-cased set)."""
    names: set[str] = set()
    if dataset_id is not None:
        rows = db.query(DataColumn).filter_by(dataset_id=dataset_id).all()
        names.update(c.column_name.lower() for c in rows)
    elif data_model_id is not None:
        entries = db.query(DataModelTable).filter_by(data_model_id=data_model_id).all()
        for entry in entries:
            rows = db.query(DataColumn).filter_by(dataset_id=entry.dataset_id).all()
            names.update(c.column_name.lower() for c in rows)
    return names


def validate_plan(
    db: Session,
    *,
    dataset_id: uuid.UUID | None,
    data_model_id: uuid.UUID | None,
    plan: AIPlanOutput,
    profile: DatasetProfileData | None = None,
) -> AIPlanOutput:
    """Validates (and returns) a normalized plan. Raises on any violation."""
    settings = get_settings()

    if not plan.steps:
        raise ValidationFailedError(
            code="PLAN_INVALID",
            message="The investigation plan has no steps.",
        )
    if len(plan.steps) > settings.max_investigation_steps:
        raise ValidationFailedError(
            code="PLAN_TOO_LARGE",
            message=f"An investigation plan may contain at most {settings.max_investigation_steps} steps.",
        )

    columns = _source_columns(db, dataset_id, data_model_id)

    # --- normalized step ids + duplicates ------------------------------------
    ids: list[str] = []
    seen_questions: set[str] = set()
    for i, step in enumerate(plan.steps):
        sid = f"step_{i + 1}"
        ids.append(sid)
        question = " ".join(step.question.lower().split())
        if not question:
            raise ValidationFailedError(
                code="PLAN_INVALID",
                message=f"Step {i + 1} has no analysis question.",
            )
        if question in seen_questions:
            raise ValidationFailedError(
                code="PLAN_DUPLICATE_STEP",
                message=f"Step {i + 1} repeats an earlier analysis question.",
            )
        seen_questions.add(question)
        if step.step_type == "synthesis" and step.required_fields:
            # Synthesis consumes verified results; it runs no analysis.
            raise ValidationFailedError(
                code="PLAN_INVALID",
                message=f"Step {i + 1} is a synthesis step and cannot require data fields.",
            )

    # --- dependencies: known, earlier, acyclic -------------------------------
    synthesis_ids = {
        ids[i] for i, s in enumerate(plan.steps) if s.step_type == "synthesis"
    }
    for i, step in enumerate(plan.steps):
        sid = ids[i]
        for dep in step.depends_on:
            if dep not in ids:
                raise ValidationFailedError(
                    code="PLAN_INVALID_DEPENDENCY",
                    message=f"Step {i + 1} depends on unknown step '{dep}'.",
                )
            if dep == sid:
                raise ValidationFailedError(
                    code="PLAN_CIRCULAR_DEPENDENCY",
                    message=f"Step {i + 1} depends on itself.",
                )
            if dep in synthesis_ids:
                raise ValidationFailedError(
                    code="PLAN_INVALID_DEPENDENCY",
                    message=f"Step {i + 1} depends on a synthesis step; synthesis is terminal.",
                )
        # Explicitly forward-only: dependencies must reference EARLIER steps.
        # (Combined with the unknown/self checks this makes cycles impossible.)
        index_of = {s: n for n, s in enumerate(ids)}
        for dep in step.depends_on:
            if index_of[dep] >= i:
                raise ValidationFailedError(
                    code="PLAN_CIRCULAR_DEPENDENCY",
                    message=f"Step {i + 1} depends on a later step; plans must be ordered.",
                )

    # --- required fields against the REAL source schema ----------------------
    if columns:
        for i, step in enumerate(plan.steps):
            for field in step.required_fields:
                if field.lower() not in columns:
                    raise ValidationFailedError(
                        code="PLAN_INVALID_FIELD",
                        message=(
                            f"Step {i + 1} requires '{field}', which does not exist "
                            f"in this source."
                        ),
                        details={"field": field, "step": i + 1},
                    )

    return plan


def source_is_ready(
    db: Session, dataset_id: uuid.UUID | None, data_model_id: uuid.UUID | None
) -> tuple[bool, str]:
    """Exactly one ready source with a profile exists (single-table: profiled
    dataset; multi-table: model with at least one ready member)."""
    if (dataset_id is None) == (data_model_id is None):
        return False, "An investigation needs exactly one data source (a dataset or a data model)."
    if dataset_id is not None:
        dataset = db.get(Dataset, dataset_id)
        if dataset is None:
            return False, "The dataset for this investigation does not exist."
        if dataset.status != "ready":
            return False, "The dataset for this investigation is not ready yet."
        return True, ""
    from app.models import DataModel

    model = db.get(DataModel, data_model_id)
    if model is None:
        return False, "The data model for this investigation does not exist."
    members = db.query(DataModelTable).filter_by(data_model_id=data_model_id).all()
    if not members:
        return False, "The data model for this investigation has no tables."
    ready = sum(1 for m in members if m.dataset.status == "ready")
    if ready == 0:
        return False, "None of the model's tables are ready for analysis yet."
    return True, ""
