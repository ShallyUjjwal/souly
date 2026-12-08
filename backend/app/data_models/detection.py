"""Relationship detection engine (Phase 20).

Turns profiling metadata (DataColumn rows) plus small bounded SQL probes into
ranked relationship suggestions with a confidence score and human-readable
reasons. Hard performance rule (spec §42): never load a full table. All value
statistics come from already-stored profiling metadata (unique_count,
null_count, sample_values ≤ 5) plus bounded `SELECT DISTINCT ... LIMIT` probes
when samples are insufficient.

Signals (each independently evidenced in `reasons`):
- name similarity (customer_id / customerId / customerID ...)
- type compatibility (see relationship_validation)
- parent uniqueness (unique_count == row_count on the candidate parent)
- null-rate penalty on both sides
- value overlap between bounded samples
- cardinality inference from uniqueness asymmetry

Confidence is a weighted score of these signals -- support for a decision,
never a guarantee.
"""

import logging
import re

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.data_models.relationship_validation import are_types_compatible
from app.data_models.schemas import DetectionResponse, DetectionSuggestion
from app.models import DataColumn, DataModel, DataModelTable, Dataset
from app.utils.errors import ValidationFailedError
from app.utils.sql_identifiers import quote_identifier

logger = logging.getLogger(__name__)

_MAX_SUGGESTIONS = 25

# Signal weights (sum to 1.0). Tunable constants, deliberately documented.
_W_NAME = 0.30
_W_TYPE = 0.10
_W_UNIQUE = 0.25
_W_OVERLAP = 0.25
_W_NULL = 0.10

# Confidence floor: below this a suggestion is noise (e.g. two categorical
# columns that happen to share a sample value) and is not surfaced.
_MIN_CONFIDENCE = 0.35

# Bounded distinct-value probe: fetch at most this many distinct values from
# each side when stored sample_values are insufficient for an overlap check.
# (Default mirrors detection_probe_values in config; resolved per-request.)
_DEFAULT_PROBE_VALUES = 50

_NORMALIZE_RE = re.compile(r"[^a-z0-9]")


def _normalize_name(name: str) -> str:
    """customerId / customer_id / CustomerID / Customer-ID all -> customerid."""
    return _NORMALIZE_RE.sub("", name.lower())


def _name_similarity(a: str, b: str) -> float:
    na, nb = _normalize_name(a), _normalize_name(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    # Common FK naming: the FK column carries the PK's name plus a suffix
    # (customer_id in orders vs customer_id in customers), or is the parent's
    # table name as a column prefix (customers.customer_name-like). Prefix
    # containment both ways, with a floor so a 3-char prefix can't dominate.
    shorter, longer = (na, nb) if len(na) <= len(nb) else (nb, na)
    if len(shorter) >= 4 and longer.startswith(shorter):
        return 0.8
    return 0.0


def _unique_ratio(column: DataColumn, row_count: int) -> float:
    if row_count <= 0:
        return 0.0
    return min(column.unique_count / row_count, 1.0)


class RelationshipDetectionService:
    def __init__(self, db: Session):
        self.db = db
        self._settings = get_settings()

    # ------------------------------------------------------------------ public

    def detect(self, model: DataModel) -> DetectionResponse:
        entries = (
            self.db.query(DataModelTable)
            .filter_by(data_model_id=model.id)
            .order_by(DataModelTable.created_at)
            .all()
        )
        if len(entries) < 2:
            raise ValidationFailedError(
                code="RELATIONSHIP_INVALID",
                message="Relationship detection needs at least two tables in the model.",
            )

        members: list[tuple[DataModelTable, Dataset, list[DataColumn]]] = []
        for entry in entries:
            dataset = entry.dataset
            if dataset.status != "ready":
                continue
            columns = (
                self.db.query(DataColumn)
                .filter_by(dataset_id=dataset.id)
                .order_by(DataColumn.column_name)
                .all()
            )
            members.append((entry, dataset, columns))

        suggestions: list[DetectionSuggestion] = []
        seen_pairs: set[tuple] = set()
        for i, (src_entry, src_ds, src_cols) in enumerate(members):
            for tgt_entry, tgt_ds, tgt_cols in members[i + 1 :]:
                for src_col in src_cols:
                    for tgt_col in tgt_cols:
                        suggestion = self._score_pair(
                            model.id, src_ds, src_col, tgt_ds, tgt_col
                        )
                        if suggestion is None:
                            continue
                        key = (suggestion.source_dataset_id, suggestion.source_column,
                               suggestion.target_dataset_id, suggestion.target_column)
                        if key in seen_pairs:
                            continue
                        seen_pairs.add(key)
                        suggestions.append(suggestion)

        suggestions.sort(key=lambda s: s.confidence, reverse=True)
        suggestions = [s for s in suggestions if s.confidence >= _MIN_CONFIDENCE][:_MAX_SUGGESTIONS]
        logger.info("relationship_detected model_id=%s suggestions=%d", model.id, len(suggestions))
        return DetectionResponse(suggestions=suggestions)

    # ----------------------------------------------------------------- scoring

    def _score_pair(self, model_id, src_ds: Dataset, src_col: DataColumn,
                    tgt_ds: Dataset, tgt_col: DataColumn) -> DetectionSuggestion | None:
        """Scores one unordered candidate pair. BOTH orientations are scored
        (orders.customer_id -> customers.customer_id and the reverse) and the
        higher-confidence direction wins: the side with the unique, low-null
        column should come out as the parent, not whichever side the loop
        happened to visit first."""
        if src_ds.id == tgt_ds.id:
            return None
        if not are_types_compatible(src_col.effective_type, tgt_col.effective_type):
            return None

        name_sim = _name_similarity(src_col.column_name, tgt_col.column_name)
        if name_sim <= 0:
            # Name signal is the entry gate: without ANY name affinity, pairing
            # arbitrary numeric columns would flood the UI with noise. Value
            # overlap alone on non-name-matching columns is too weak to suggest.
            return None

        best: DetectionSuggestion | None = None
        for source_ds, source_col, target_ds, target_col in (
            (src_ds, src_col, tgt_ds, tgt_col),
            (tgt_ds, tgt_col, src_ds, src_col),
        ):
            result = self._score_oriented(
                model_id, source_ds, source_col, target_ds, target_col, name_sim
            )
            if result is not None and (best is None or result.confidence > best.confidence):
                best = result
        return best

    def _score_oriented(self, model_id, source_ds, source_col, target_ds, target_col, name_sim):
        """Scores source -> target where target is the hypothesized PARENT
        (the unique, low-null side). Returns None when there is not enough
        signal for a suggestion in this orientation."""
        src_rows = source_ds.row_count
        tgt_rows = target_ds.row_count

        target_unique = _unique_ratio(target_col, tgt_rows)
        source_unique = _unique_ratio(source_col, src_rows)

        src_null_rate = (source_col.null_count / src_rows) if src_rows else 0.0
        tgt_null_rate = (target_col.null_count / tgt_rows) if tgt_rows else 0.0

        reasons: list[str] = []
        score = 0.0

        # 1) name similarity
        if name_sim >= 1.0:
            reasons.append("Matching column names")
            score += _W_NAME
        elif name_sim > 0:
            reasons.append("Similar column names (e.g. customer_id / customerId)")
            score += _W_NAME * name_sim

        # 2) type compatibility (already required to reach here)
        reasons.append(f"Compatible data types ({source_col.effective_type})")
        score += _W_TYPE

        # 3) parent uniqueness: the target side should look like a key.
        if tgt_rows >= 10 and target_unique >= 0.99:
            reasons.append("Target column values are unique (looks like a primary key)")
            score += _W_UNIQUE
        elif tgt_rows >= 10 and target_unique >= 0.90:
            reasons.append("Target column is nearly unique")
            score += _W_UNIQUE * 0.7
        elif tgt_rows < 10 and target_unique >= 0.99 and tgt_rows >= 2:
            reasons.append("Target column values are unique (small table)")
            score += _W_UNIQUE * 0.5
        else:
            reasons.append("Target column is not unique (many-to-many likely)")
            score += _W_UNIQUE * 0.3

        # 4) value overlap (bounded: stored samples first, probe second)
        overlap = self._value_overlap(source_col, target_col)
        if overlap is not None:
            pct = round(overlap * 100)
            if overlap >= 0.9:
                reasons.append(f"High value overlap ({pct}%)")
                score += _W_OVERLAP
            elif overlap >= 0.5:
                reasons.append(f"Moderate value overlap ({pct}%)")
                score += _W_OVERLAP * overlap
            elif overlap > 0:
                reasons.append(f"Low value overlap ({pct}%)")
                score += _W_OVERLAP * overlap * 0.5
            else:
                return None  # zero shared values: not a join key, stop here

        # 5) null-rate penalty on both sides
        if src_null_rate <= 0.02 and tgt_null_rate <= 0.02:
            reasons.append("Almost no null values on either side")
            score += _W_NULL
        elif src_null_rate <= 0.30 and tgt_null_rate <= 0.02:
            reasons.append("Low null rate on the key column")
            score += _W_NULL * 0.6
        else:
            reasons.append(
                "High null rate on one side (weakens confidence)"
            )
            score += _W_NULL * 0.2

        # Cardinality: unique parent + non-unique child => one-to-many from
        # parent's perspective; reported from source(fact) -> target(dim) as
        # many_to_one to match the UI's "Many -> One" wording.
        if target_unique >= 0.99 and source_unique < 0.99:
            cardinality = "many_to_one"
        elif target_unique >= 0.99 and source_unique >= 0.99:
            cardinality = "one_to_one"
        else:
            cardinality = "many_to_many"

        if not reasons:
            return None

        return DetectionSuggestion(
            source_dataset_id=source_ds.id,
            source_table=source_ds.name,
            source_column=source_col.column_name,
            target_dataset_id=target_ds.id,
            target_table=target_ds.name,
            target_column=target_col.column_name,
            relationship_type=cardinality,
            join_type="left",
            confidence=round(min(max(score, 0.0), 1.0), 2),
            reasons=reasons,
        )

    # ------------------------------------------------------------ bounded probes

    def _value_overlap(self, source_col: DataColumn, target_col: DataColumn) -> float | None:
        """Bounded overlap estimate between two candidate key columns.

        Order of preference (cheapest first, never a full-table load):
        1. Stored sample_values on both sides (<= 5 values each -- free).
        2. A DISTINCT ... LIMIT probe on each side (bounded rows).
        Returns None when there is no comparable sample at all.
        """
        src_samples = [str(v) for v in (source_col.sample_values or [])]
        tgt_samples = [str(v) for v in (target_col.sample_values or [])]

        if src_samples and tgt_samples:
            src_set, tgt_set = set(src_samples), set(tgt_samples)
            denom = min(len(src_set), len(tgt_set))
            if denom == 0:
                return None
            return len(src_set & tgt_set) / denom

        return self._probed_overlap(source_col, target_col)

    def _probed_overlap(self, source_col: DataColumn, target_col: DataColumn) -> float | None:
        from app.models import Dataset

        src_ds = self.db.get(Dataset, source_col.dataset_id)
        tgt_ds = self.db.get(Dataset, target_col.dataset_id)
        if src_ds is None or tgt_ds is None or src_ds.status != "ready" or tgt_ds.status != "ready":
            return None

        src_values = self._probe_distinct(src_ds.table_name, source_col.column_name)
        tgt_values = self._probe_distinct(tgt_ds.table_name, target_col.column_name)
        if not src_values or not tgt_values:
            return None
        denom = min(len(src_values), len(tgt_values))
        if denom == 0:
            return None
        return len(src_values & tgt_values) / denom

    def _probe_distinct(self, table_name: str, column_name: str) -> set[str]:
        limit = self._settings.detection_probe_values
        sql = text(
            f"SELECT DISTINCT {quote_identifier(column_name)}::text AS v "
            f"FROM {quote_identifier(table_name)} "
            f"WHERE {quote_identifier(column_name)} IS NOT NULL "
            f"LIMIT :limit"
        )
        rows = self.db.execute(sql, {"limit": limit}).fetchall()
        return {row[0] for row in rows}
