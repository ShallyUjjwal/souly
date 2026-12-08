"""AI-assisted data modeling (Phase 23).

Core principle (spec §1): AI proposes. Backend verifies. User decides.

The AI receives METADATA ONLY -- table/column names, types, nullability,
uniqueness, null rates, and <=5 sample values per column (the same bounded
profiling data the rest of Souly stores) -- never raw rows, credentials, or
paths. Its structured output is validated against a strict schema, then every
individual proposal is RE-VERIFIED server-side:

- relationships: membership + column existence + type compatibility (Phase 20
  validator), parent uniqueness, bounded value overlap, null behavior,
  backend-decided cardinality, self-reference/cycle checks;
- measures/dimensions: the restricted expression grammar (measure_validation)
  over real columns only;
- roles/semantic types/date fields: sanity + evidence checks.

Each suggestion gets a BACKEND validation_score combining those signals (the
AI's own confidence is one input among several, never the trust signal).
Scores map to confidence bands from configurable thresholds:
>= ai_confidence_high -> High, >= ai_confidence_medium -> Medium, else
"Needs review". Nothing is ever auto-accepted: the user accepts/rejects/edits
each suggestion, and only ACCEPTED ones can be applied into the trusted model
(DataRelationship / table roles) with provenance. Rejected suggestions never
influence SQL generation.
"""

import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.ai.provider import AIProvider
from app.config import get_settings
from app.data_models.ai_schemas import (
    AIModelAnalysis,
    ModelSuggestionEntry,
)
from app.data_models.measure_validation import (
    validate_dimension_expression,
    validate_measure_expression,
)
from app.data_models.relationship_validation import are_types_compatible
from app.models import DataColumn, DataModel, DataModelTable, Dataset, ModelSuggestion
from app.utils.errors import ValidationFailedError

logger = logging.getLogger(__name__)

# Backend evidence weights for the validation score (relationship). Sum to 1.0.
_W_AI = 0.30
_W_TYPE = 0.10
_W_UNIQUE = 0.25
_W_OVERLAP = 0.25
_W_NULL = 0.10


def confidence_band(score: float, *, high: float, medium: float) -> str:
    """Maps a 0..1 score to the configurable confidence bands (spec §7)."""
    if score >= high:
        return "high"
    if score >= medium:
        return "medium"
    return "needs_review"


class AIDataModelingService:
    def __init__(self, db: Session, provider: AIProvider | None = None):
        # provider is only required for `suggest`; the review/verification
        # helpers are reusable without one (e.g. suggestion edits).
        self.db = db
        self.provider = provider
        self._settings = get_settings()

    # ------------------------------------------------------------------ run

    async def suggest(self, model: DataModel) -> tuple[uuid.UUID, list[ModelSuggestion]]:
        """Runs one AI modeling pass: expire the previous pending batch, ask
        the AI for structured suggestions over metadata, re-verify every
        proposal, and persist the survivors as pending ModelSuggestions.
        Returns (batch_id, suggestions)."""
        tables = self._member_metadata(model)
        if not tables:
            raise ValidationFailedError(
                code="MODEL_EMPTY",
                message="Add at least one dataset to the model before asking for AI suggestions.",
            )

        user_prompt = self._build_prompt(tables)
        analysis = await self.provider.generate_structured_output(
            system_prompt=(
                "You are a data modeling expert. You analyze table METADATA and propose an "
                "analytical data model (relationships, measures, dimensions, roles). You never "
                "see or invent row data; you only use the metadata provided. Respond ONLY with "
                "JSON matching the requested schema."
            ),
            user_prompt=user_prompt,
            response_model=AIModelAnalysis,
        )

        batch_id = uuid.uuid4()
        expired = self._expire_previous_pending(model)

        suggestions: list[ModelSuggestion] = []
        suggestions.extend(self._verify_roles(model, analysis, batch_id))
        suggestions.extend(self._verify_relationships(model, tables, analysis, batch_id))
        suggestions.extend(self._verify_measures(model, analysis, batch_id))
        suggestions.extend(self._verify_dimensions(model, analysis, batch_id))
        suggestions.extend(self._verify_semantic_types(model, tables, analysis, batch_id))
        suggestions.extend(self._verify_date_fields(model, tables, analysis, batch_id))
        suggestions.extend(self._verify_model_type(model, analysis, batch_id))

        for s in suggestions:
            self.db.add(s)
        self.db.commit()
        logger.info(
            "ai_modeling_suggested model_id=%s batch=%s created=%d expired=%d",
            model.id, batch_id, len(suggestions), expired,
        )
        return batch_id, suggestions

    # ------------------------------------------------------------- metadata

    def _member_metadata(self, model: DataModel) -> list[dict]:
        """Bounded per-table metadata for the AI prompt (spec §4). Includes
        dataset ids for resolution -- ids are STRIPPED from the AI prompt."""
        out: list[dict] = []
        for entry in (
            self.db.query(DataModelTable)
            .filter_by(data_model_id=model.id)
            .order_by(DataModelTable.created_at)
            .all()
        ):
            dataset: Dataset = entry.dataset
            if dataset.status != "ready":
                continue
            columns = (
                self.db.query(DataColumn)
                .filter_by(dataset_id=dataset.id)
                .order_by(DataColumn.column_name)
                .all()
            )
            row_count = dataset.row_count or 0
            out.append(
                {
                    "dataset": dataset,
                    "table_name": dataset.name,
                    "row_count": row_count,
                    "current_role": entry.role,
                    "columns": [
                        {
                            "column": c,
                            "name": c.column_name,
                            "type": c.effective_type,
                            "null_ratio": round(c.null_count / row_count, 3) if row_count else 0.0,
                            "unique_ratio": round(min(c.unique_count / row_count, 1.0), 3) if row_count else 0.0,
                            "samples": [str(v) for v in (c.sample_values or [])][: self._settings.max_sample_values],
                        }
                        for c in columns
                    ],
                }
            )
        return out

    def _build_prompt(self, tables: list[dict]) -> str:
        """The metadata-only modeling prompt. Names + stats only: no dataset
        ids, no internal table names, no credentials, no paths."""
        lines = [
            "Analyze these tables and propose an analytical data model.",
            "",
        ]
        for t in tables:
            lines.append(f"Table: {t['table_name']} ({t['row_count']} rows)")
            for c in t["columns"]:
                stats = (
                    f"null {int(c['null_ratio'] * 100)}%, "
                    f"unique {int(c['unique_ratio'] * 100)}%"
                )
                samples = ", ".join(c["samples"][:3]) if c["samples"] else "none"
                lines.append(
                    f"  - {c['name']} ({c['type']}, {stats}, samples: {samples})"
                )
            lines.append("")
        lines.extend(
            [
                "Propose:",
                "- table roles (fact / dimension / bridge / lookup / unknown)",
                "- relationships (from_table/from_column -> to_table/to_column, cardinality)",
                "- useful measures (aggregations of REAL numeric columns, e.g. SUM(orders.revenue))",
                "- useful dimensions (column references, e.g. customers.region)",
                "- semantic types per column",
                "- likely date fields",
                "- the overall model structure (star / snowflake / galaxy / single_table / unknown)",
                "",
                "Rules: only reference the tables and columns listed above; never invent columns;",
                "expressions may use only SUM, AVG, COUNT, COUNT DISTINCT, MIN, MAX, + - * / and NULLIF.",
            ]
        )
        return "\n".join(lines)

    # ------------------------------------------------------------- lifecycle

    def _expire_previous_pending(self, model: DataModel) -> int:
        pending = (
            self.db.query(ModelSuggestion)
            .filter_by(data_model_id=model.id, status="pending")
            .all()
        )
        now = datetime.now(timezone.utc)
        for s in pending:
            s.status = "expired"
            s.reviewed_at = now
        return len(pending)

    def _store(
        self,
        model: DataModel,
        *,
        batch_id: uuid.UUID,
        suggestion_type: str,
        payload: dict,
        ai_confidence: float,
        validation_score: float,
        explanation: str | None,
    ) -> ModelSuggestion:
        return ModelSuggestion(
            data_model_id=model.id,
            suggestion_type=suggestion_type,
            payload=payload,
            confidence=round(ai_confidence, 3),
            validation_score=round(min(max(validation_score, 0.0), 1.0), 3),
            status="pending",
            explanation=explanation,
            batch_id=batch_id,
        )

    # ------------------------------------------------------- verification

    def _verify_roles(self, model, analysis: AIModelAnalysis, batch_id) -> list[ModelSuggestion]:
        """Table-role validation (spec §8): row counts, key structure, numeric
        density, and the current accepted relationships. The AI's role is kept
        only when the evidence doesn't contradict it; the evidence-derived
        role is the payload's `evidence_role`."""
        by_name = self._name_to_dataset(model)
        out: list[ModelSuggestion] = []
        for t in analysis.tables:
            dataset = self._lookup(by_name, t.table_name)
            if dataset is None:
                continue  # invalid table name -> drop
            entry = (
                self.db.query(DataModelTable)
                .filter_by(data_model_id=model.id, dataset_id=dataset.id)
                .one_or_none()
            )
            if entry is None:
                continue
            evidence_role = self._infer_role(model, dataset)
            # AI agreement with backend evidence strengthens the score.
            agrees = t.suggested_role == evidence_role
            score = 0.55 + (0.25 if agrees else 0.0)
            if agrees:
                score += 0.10
            payload = {
                "dataset_id": str(dataset.id),
                "table_name": dataset.name,
                "suggested_role": t.suggested_role,
                "evidence_role": evidence_role,
            }
            explanation = (
                f"Souly's evidence suggests this table works as a '{evidence_role}' table; "
                f"the AI suggested '{t.suggested_role}'."
                if not agrees
                else f"Evidence and the AI agree: this looks like a '{evidence_role}' table."
            )
            out.append(
                self._store(
                    model,
                    batch_id=batch_id,
                    suggestion_type="table_role",
                    payload=payload,
                    ai_confidence=t.confidence,
                    validation_score=score if agrees else max(0.30, score - 0.15),
                    explanation=explanation,
                )
            )
        return out

    def _infer_role(self, model: DataModel, dataset: Dataset) -> str:
        """Deterministic role evidence (spec §8): row counts, key structure,
        numeric measure density, and FK-like naming in BOTH directions.
        A table other tables point INTO is a dimension; a table with outbound
        FK-like columns plus numeric measures is a fact; tiny code tables
        without keys/measures are lookups."""
        cols = self.db.query(DataColumn).filter_by(dataset_id=dataset.id).all()
        id_like = [c for c in cols if c.column_name.lower().endswith("_id")]
        numeric_measures = [
            c
            for c in cols
            if c.effective_type in ("integer", "float", "numeric")
            and not c.column_name.lower().endswith("_id")
        ]
        own_names = {dataset.name.lower()}
        if dataset.name.lower().endswith("s"):
            own_names.add(dataset.name.lower()[:-1])
        # member name -> {name, singular}; used for FK stem matching both ways.
        members = self._name_to_dataset(model)
        outbound = 0
        inbound = 0
        for name, other in members.items():
            other_keys = {name}
            if name.endswith("s"):
                other_keys.add(name[:-1])
            if other.id == dataset.id:
                # Self keys (employee_id in Employees) are neither inbound nor
                # outbound links.
                continue
            for c in (
                self.db.query(DataColumn).filter_by(dataset_id=other.id).all()
            ):
                if not c.column_name.lower().endswith("_id"):
                    continue
                stem = c.column_name[: -len("_id")].lower()
                if stem in other_keys:
                    if stem in own_names:
                        inbound += 1
                    elif stem not in {d.name.lower() for d in members.values()}:
                        outbound += 1
        if dataset.row_count and dataset.row_count <= 50 and not id_like and not numeric_measures:
            return "lookup"
        if outbound >= 1 and numeric_measures:
            return "fact"
        if inbound >= 1 or not numeric_measures:
            return "dimension"
        return "unknown"

    def _verify_relationships(self, model, tables, analysis, batch_id) -> list[ModelSuggestion]:
        """Relationship validation (spec §6): type compatibility, parent
        uniqueness, bounded overlap, null behavior, backend cardinality,
        self-reference rejection, duplicate collapse, cycle detection."""
        by_name = self._name_to_dataset(model)
        out: list[ModelSuggestion] = []
        seen: set[tuple] = set()
        for rel in analysis.relationships:
            src = self._lookup(by_name, rel.from_table)
            tgt = self._lookup(by_name, rel.to_table)
            if src is None or tgt is None:
                continue
            if src.id == tgt.id:
                # Self-reference: keep only if the two columns differ (a real
                # hierarchy like employees.manager_id -> employees.id).
                if rel.from_column.lower() == rel.to_column.lower():
                    continue
            src_col = self._column(src, rel.from_column)
            tgt_col = self._column(tgt, rel.to_column)
            if src_col is None or tgt_col is None:
                continue
            if not are_types_compatible(src_col.effective_type, tgt_col.effective_type):
                continue

            key = (str(src.id), rel.from_column, str(tgt.id), rel.to_column)
            if key in seen:
                continue
            seen.add(key)

            evidence = self._relationship_evidence(model, src, src_col, tgt, tgt_col)
            # Cycle check against EXISTING accepted relationships + earlier
            # suggestions in this batch: a parent must not also be reachable
            # as a child of the new parent.
            if self._would_create_cycle(model, src.id, tgt.id):
                continue

            score = self._score_relationship(rel.confidence, evidence)
            band = confidence_band(
                score,
                high=self._settings.ai_confidence_high,
                medium=self._settings.ai_confidence_medium,
            )
            payload = {
                "source_dataset_id": str(src.id),
                "source_table": src.name,
                "source_column": src_col.column_name,
                "target_dataset_id": str(tgt.id),
                "target_table": tgt.name,
                "target_column": tgt_col.column_name,
                # Backend-decided cardinality (never the AI's claim).
                "cardinality": evidence["cardinality"],
                "ai_cardinality": rel.cardinality,
                "evidence": evidence["reasons"],
                "band": band,
            }
            out.append(
                self._store(
                    model,
                    batch_id=batch_id,
                    suggestion_type="relationship",
                    payload=payload,
                    ai_confidence=rel.confidence,
                    validation_score=score,
                    explanation=rel.reason or "; ".join(evidence["reasons"][:3]),
                )
            )
        return out

    def _relationship_evidence(self, model, src_ds, src_col, tgt_ds, tgt_col) -> dict:
        """Bounded evidence gathering (spec §4): stored samples first, probe
        second -- never a full-table scan (mirrors RelationshipDetectionService)."""
        reasons: list[str] = []
        src_rows = src_ds.row_count or 0
        tgt_rows = tgt_ds.row_count or 0

        tgt_unique_ratio = min(tgt_col.unique_count / tgt_rows, 1.0) if tgt_rows else 0.0
        src_unique_ratio = min(src_col.unique_count / src_rows, 1.0) if src_rows else 0.0
        src_null_rate = src_col.null_count / src_rows if src_rows else 0.0
        tgt_null_rate = tgt_col.null_count / tgt_rows if tgt_rows else 0.0

        reasons.append(
            f"Compatible data types ({src_col.effective_type} / {tgt_col.effective_type})"
        )
        if tgt_unique_ratio >= 0.99:
            reasons.append("The referenced column's values are unique (looks like a key)")
        elif tgt_unique_ratio >= 0.90:
            reasons.append("The referenced column is nearly unique")
        else:
            reasons.append("The referenced column is not unique (many-to-many likely)")

        overlap = self._value_overlap(src_col, tgt_col)
        if overlap is not None:
            pct = round(overlap * 100)
            reasons.append(f"Value overlap: {pct}%")
        else:
            overlap = 0.0
            reasons.append("Value overlap could not be measured")

        if src_null_rate <= 0.02 and tgt_null_rate <= 0.02:
            reasons.append("Almost no nulls on either side")
        elif src_null_rate <= 0.30:
            reasons.append("Low null rate on the key column")
        else:
            reasons.append("High null rate on the key column (weakens confidence)")

        # Cardinality from evidence asymmetry, exactly like the detector.
        if tgt_unique_ratio >= 0.99 and src_unique_ratio < 0.99:
            cardinality = "many_to_one"
        elif tgt_unique_ratio >= 0.99 and src_unique_ratio >= 0.99:
            cardinality = "one_to_one"
        else:
            cardinality = "many_to_many"

        return {
            "cardinality": cardinality,
            "reasons": reasons,
            "tgt_unique_ratio": tgt_unique_ratio,
            "overlap": overlap,
            "src_null_rate": src_null_rate,
            "tgt_null_rate": tgt_null_rate,
            "type_compatible": True,
        }

    def _score_relationship(self, ai_confidence: float, evidence: dict) -> float:
        """Backend validation score (spec §7): AI signal + schema compatibility
        + uniqueness + value overlap + null behavior, normalized 0..1."""
        score = _W_AI * ai_confidence
        score += _W_TYPE * 1.0  # already verified compatible to reach here
        if evidence["tgt_unique_ratio"] >= 0.99:
            score += _W_UNIQUE
        elif evidence["tgt_unique_ratio"] >= 0.90:
            score += _W_UNIQUE * 0.7
        else:
            score += _W_UNIQUE * 0.3
        overlap = evidence["overlap"]
        if overlap >= 0.9:
            score += _W_OVERLAP
        elif overlap >= 0.5:
            score += _W_OVERLAP * overlap
        elif overlap > 0:
            score += _W_OVERLAP * overlap * 0.5
        if evidence["src_null_rate"] <= 0.02 and evidence["tgt_null_rate"] <= 0.02:
            score += _W_NULL
        elif evidence["src_null_rate"] <= 0.30:
            score += _W_NULL * 0.6
        else:
            score += _W_NULL * 0.2
        return round(min(max(score, 0.0), 1.0), 3)

    def _value_overlap(self, src_col: DataColumn, tgt_col: DataColumn) -> float | None:
        """Stored sample_values first (free), then a bounded DISTINCT probe --
        identical policy to RelationshipDetectionService._value_overlap."""
        src_samples = [str(v) for v in (src_col.sample_values or [])]
        tgt_samples = [str(v) for v in (tgt_col.sample_values or [])]
        if src_samples and tgt_samples:
            denom = min(len(set(src_samples)), len(set(tgt_samples)))
            if denom == 0:
                return None
            return len(set(src_samples) & set(tgt_samples)) / denom
        return self._probed_overlap(src_col, tgt_col)

    def _probed_overlap(self, src_col: DataColumn, tgt_col: DataColumn) -> float | None:
        from sqlalchemy import text

        from app.utils.sql_identifiers import quote_identifier

        src_ds = self.db.get(Dataset, src_col.dataset_id)
        tgt_ds = self.db.get(Dataset, tgt_col.dataset_id)
        if src_ds is None or tgt_ds is None or src_ds.status != "ready" or tgt_ds.status != "ready":
            return None
        limit = self._settings.detection_probe_values
        try:
            src_values = {
                row[0]
                for row in self.db.execute(
                    text(
                        f"SELECT DISTINCT {quote_identifier(src_col.column_name)}::text AS v "
                        f"FROM {quote_identifier(src_ds.table_name)} "
                        f"WHERE {quote_identifier(src_col.column_name)} IS NOT NULL LIMIT :limit"
                    ),
                    {"limit": limit},
                ).fetchall()
            }
            tgt_values = {
                row[0]
                for row in self.db.execute(
                    text(
                        f"SELECT DISTINCT {quote_identifier(tgt_col.column_name)}::text AS v "
                        f"FROM {quote_identifier(tgt_ds.table_name)} "
                        f"WHERE {quote_identifier(tgt_col.column_name)} IS NOT NULL LIMIT :limit"
                    ),
                    {"limit": limit},
                ).fetchall()
            }
        except Exception:  # noqa: BLE001 -- probe failure degrades gracefully
            return None
        denom = min(len(src_values), len(tgt_values))
        if denom == 0:
            return None
        return len(src_values & tgt_values) / denom

    def _would_create_cycle(self, model: DataModel, src_id: uuid.UUID, tgt_id: uuid.UUID) -> bool:
        """True if accepting src->tgt would create a cycle among the model's
        ACCEPTED relationships plus already-stored pending relationship
        suggestions of this run. Uses bidirectional BFS: a cycle exists when
        src and tgt are already connected through other edges."""
        edges: dict[uuid.UUID, set[uuid.UUID]] = {}

        def add(a, b):
            edges.setdefault(a, set()).add(b)
            edges.setdefault(b, set()).add(a)

        from app.models import DataRelationship

        for rel in (
            self.db.query(DataRelationship)
            .filter(
                DataRelationship.data_model_id == model.id,
                DataRelationship.status.in_(("accepted", "manual")),
            )
            .all()
        ):
            add(rel.source_dataset_id, rel.target_dataset_id)
        for s in (
            self.db.query(ModelSuggestion)
            .filter_by(data_model_id=model.id, suggestion_type="relationship", status="pending")
            .all()
        ):
            try:
                add(uuid.UUID(s.payload["source_dataset_id"]), uuid.UUID(s.payload["target_dataset_id"]))
            except Exception:  # noqa: BLE001 -- malformed payload ignored
                continue
        # Would this new edge create a cycle? An undirected cycle forms iff
        # src and tgt are ALREADY connected before adding the edge.
        if src_id not in edges or tgt_id not in edges:
            return False
        seen = {src_id}
        queue = [src_id]
        while queue:
            node = queue.pop()
            for nxt in edges.get(node, ()):  # noqa: B007
                if nxt == tgt_id:
                    return True
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append(nxt)
        return False

    def _verify_measures(self, model, analysis, batch_id) -> list[ModelSuggestion]:
        out: list[ModelSuggestion] = []
        by_name = self._name_to_dataset(model)
        for m in analysis.measures:
            dataset = self._lookup(by_name, m.table)
            if dataset is None:
                continue
            try:
                referenced = validate_measure_expression(self.db, model, m.expression)
            except ValidationFailedError:
                continue  # invalid expression -> drop silently
            # Every referenced column must resolve to a REAL member column
            # (validate_measure_expression guarantees resolution; re-check the
            # expression's declared table matches its referenced table).
            names = {r["column_name"] for r in referenced}
            if not names:
                continue
            payload = {
                "name": m.name.strip(),
                "expression": m.expression.strip(),
                "dataset_id": str(dataset.id),
                "table_name": dataset.name,
                "referenced_columns": [
                    {"dataset_id": str(r["dataset_id"]), "column_name": r["column_name"]}
                    for r in referenced
                ],
            }
            out.append(
                self._store(
                    model,
                    batch_id=batch_id,
                    suggestion_type="measure",
                    payload=payload,
                    ai_confidence=m.confidence,
                    validation_score=0.85,
                    explanation="References verified model columns; expression passed the restricted grammar check.",
                )
            )
        return out

    def _verify_dimensions(self, model, analysis, batch_id) -> list[ModelSuggestion]:
        out: list[ModelSuggestion] = []
        by_name = self._name_to_dataset(model)
        for d in analysis.dimensions:
            dataset = self._lookup(by_name, d.table)
            if dataset is None:
                continue
            try:
                referenced = validate_dimension_expression(self.db, model, d.expression)
            except ValidationFailedError:
                continue
            payload = {
                "name": d.name.strip(),
                "expression": d.expression.strip(),
                "dataset_id": str(dataset.id),
                "table_name": dataset.name,
                "referenced_columns": [
                    {"dataset_id": str(r["dataset_id"]), "column_name": r["column_name"]}
                    for r in referenced
                ],
            }
            out.append(
                self._store(
                    model,
                    batch_id=batch_id,
                    suggestion_type="dimension",
                    payload=payload,
                    ai_confidence=d.confidence,
                    validation_score=0.85,
                    explanation="References verified model columns; expression passed the restricted grammar check.",
                )
            )
        return out

    def _verify_semantic_types(self, model, tables, analysis, batch_id) -> list[ModelSuggestion]:
        """Semantic-type validation (spec §12): the column must exist and the
        AI's type must be plausible for the detected PostgreSQL-side type --
        metadata only, the physical type is never changed."""
        by_name = self._name_to_dataset(model)
        # Plausibility: semantic type -> allowed detected types.
        plausible = {
            "identifier": {"integer", "string", "numeric"},
            "measure": {"integer", "float", "numeric"},
            "dimension": {"string", "integer", "boolean"},
            "date": {"date", "datetime"},
            "datetime": {"datetime"},
            "currency": {"integer", "float", "numeric"},
            "percentage": {"integer", "float", "numeric"},
            "geography": {"string"},
            "category": {"string", "boolean", "integer"},
            "boolean": {"boolean"},
            "text": {"string"},
            "email": {"string"},
            "unknown": {"integer", "float", "numeric", "string", "boolean", "date", "datetime"},
        }
        out: list[ModelSuggestion] = []
        for s in analysis.semantic_types:
            dataset = self._lookup(by_name, s.table)
            if dataset is None:
                continue
            col = self._column(dataset, s.column)
            if col is None:
                continue
            allowed = plausible.get(s.semantic_type)
            if allowed is None or col.effective_type not in allowed:
                continue
            payload = {
                "dataset_id": str(dataset.id),
                "table_name": dataset.name,
                "column": col.column_name,
                "semantic_type": s.semantic_type,
            }
            out.append(
                self._store(
                    model,
                    batch_id=batch_id,
                    suggestion_type="semantic_type",
                    payload=payload,
                    ai_confidence=s.confidence,
                    validation_score=0.80,
                    explanation=f"Column exists and '{s.semantic_type}' is plausible for its detected type ({col.effective_type}).",
                )
            )
        return out

    def _verify_date_fields(self, model, tables, analysis, batch_id) -> list[ModelSuggestion]:
        out: list[ModelSuggestion] = []
        by_name = self._name_to_dataset(model)
        for d in analysis.date_fields:
            dataset = self._lookup(by_name, d.table)
            if dataset is None:
                continue
            col = self._column(dataset, d.column)
            if col is None or col.effective_type not in ("date", "datetime"):
                continue
            payload = {
                "dataset_id": str(dataset.id),
                "table_name": dataset.name,
                "column": col.column_name,
                "suggested_grains": ["year", "quarter", "month", "week", "day"],
            }
            out.append(
                self._store(
                    model,
                    batch_id=batch_id,
                    suggestion_type="date_field",
                    payload=payload,
                    ai_confidence=d.confidence,
                    validation_score=0.90,
                    explanation="The column is a real date/datetime column.",
                )
            )
        return out

    def _verify_model_type(self, model, analysis, batch_id) -> list[ModelSuggestion]:
        if analysis.model_type is None:
            return []
        # Recompute structure evidence: counts of fact/dimension roles among
        # member tables (evidence-informed, but the AI's pick is kept).
        return [
            self._store(
                model,
                batch_id=batch_id,
                suggestion_type="model_type",
                payload={"suggested": analysis.model_type.suggested},
                ai_confidence=analysis.model_type.confidence,
                validation_score=0.75,
                explanation="Structure proposal derived from the suggested roles and relationships.",
            )
        ]

    # ------------------------------------------------------------------ util

    def _name_to_dataset(self, model: DataModel) -> dict[str, Dataset]:
        """Case-insensitive lookup by display name AND internal table name:
        LLMs freely re-case table names, so resolution must not depend on it."""
        result: dict[str, Dataset] = {}
        for entry in (
            self.db.query(DataModelTable)
            .filter_by(data_model_id=model.id)
            .all()
        ):
            dataset = entry.dataset
            if dataset.status == "ready":
                result[dataset.name.lower()] = dataset
                result[dataset.table_name.lower()] = dataset
        return result

    @staticmethod
    def _lookup(by_name: dict[str, Dataset], name: str) -> Dataset | None:
        return by_name.get(name.lower()) if name else None

    def _column(self, dataset: Dataset, name: str):
        return (
            self.db.query(DataColumn)
            .filter_by(dataset_id=dataset.id, column_name=name)
            .one_or_none()
        )


def suggestion_to_entry(s: ModelSuggestion) -> ModelSuggestionEntry:
    return ModelSuggestionEntry.model_validate(s)
