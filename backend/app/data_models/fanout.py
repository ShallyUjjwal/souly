"""Fanout (chasm/duplication) risk analysis (Phase 20).

When a one-to-many join duplicates a fact table's rows, SUM/AVG on a measure
silently inflates. This module reasons over the join path + cardinality
metadata BEFORE execution and classifies each required table as:
  - "one_to_one" relative to the rest of the path (safe to join and sum), or
  - fanout-risky (joining it can duplicate rows of already-joined fact tables).

Policy (spec §20): either aggregate at the child level first (pre-aggregation
strategy emitted by the planner/analyst), or warn explicitly. Never present a
potentially duplicated metric as verified. The warning travels in analysis
metadata as FANOUT_RISK.
"""

from dataclasses import dataclass, field

from app.models import DataRelationship


@dataclass
class FanoutReport:
    risky_tables: list[str] = field(default_factory=list)  # dataset ids that can duplicate rows
    join_multiplicity: dict[str, str] = field(default_factory=dict)  # dataset id -> "one"|"many"
    warnings: list[str] = field(default_factory=list)

    @property
    def has_risk(self) -> bool:
        return bool(self.risky_tables)


def analyze_fanout(
    relationships: list[DataRelationship],
    path_dataset_ids: list[str],
) -> FanoutReport:
    """Inspects the resolved join path's cardinality metadata.

    A table T is fanout-risky when an accepted relationship on the path
    connects T (the "many" side) to another path table (the "one" side) -- i.e.
    joining T can multiply the rows of the already-joined tables. Direction is
    read from relationship_type:
      - many_to_one: source is the many side, target is the one side.
      - one_to_many: target is the many side, source is the one side.
      - one_to_one: no duplication.
      - many_to_many: both sides can duplicate (reported as such).
    """
    path_set = {str(ds_id) for ds_id in path_dataset_ids}
    report = FanoutReport()
    many_side: dict[str, list[str]] = {}  # dataset id (str) -> relationship descriptors

    for rel in relationships:
        src, tgt = str(rel.source_dataset_id), str(rel.target_dataset_id)
        if src not in path_set or tgt not in path_set:
            continue
        rtype = rel.relationship_type
        if rtype == "many_to_one":
            many_side.setdefault(src, []).append(f"{rel.source_column_name} -> {rel.target_column_name}")
        elif rtype == "one_to_many":
            many_side.setdefault(tgt, []).append(f"{rel.source_column_name} -> {rel.target_column_name}")
        elif rtype == "many_to_many":
            for ds_id in (src, tgt):
                many_side.setdefault(ds_id, []).append("many-to-many relationship")

    report.join_multiplicity = {
        str(ds_id): ("many" if str(ds_id) in many_side else "one") for ds_id in path_dataset_ids
    }
    report.risky_tables = sorted(many_side.keys())
    if many_side:
        for ds_id, descriptors in many_side.items():
            report.warnings.append(
                f"Joining this table can duplicate rows on the 'many' side "
                f"({', '.join(descriptors)}); measures may be counted more than once "
                "unless aggregated at the correct grain."
            )
    return report
