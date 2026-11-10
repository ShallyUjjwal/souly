"""Join-path resolution over accepted relationships (Phase 20).

Given the accepted-relationship graph of a data model, resolves the join path
connecting the tables an analysis needs. Hard rules:
- Only ACCEPTED (or manual) relationships are edges. Suggestions never route SQL.
- Multiple distinct minimal paths between the required tables are AMBIGUITY,
  surfaced as a structured clarification (AMBIGUOUS_JOIN_PATH) -- never
  silently resolved.
- Relationship edges are traversable in both directions; traversing one
  backwards swaps its endpoints (and its join type) for the JOIN clause.
"""

import logging
from collections import deque
from dataclasses import dataclass, field

from app.models import DataModel, DataRelationship
from app.utils.errors import ValidationFailedError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class JoinStep:
    relationship_id: str
    source_dataset_id: str  # join FROM
    source_column: str
    target_dataset_id: str  # join TO
    target_column: str
    join_type: str

    def describe(self) -> str:
        return f"{self.source_dataset_id}.{self.source_column} -> {self.target_dataset_id}.{self.target_column}"


@dataclass
class JoinPath:
    steps: list[JoinStep] = field(default_factory=list)
    tables: list[str] = field(default_factory=list)  # ordered dataset ids

    def describe(self, names: dict[str, str] | None = None) -> list[str]:
        """Human-readable step descriptions for clarifications and evidence."""
        names = names or {}
        return [
            f"{names.get(s.source_dataset_id, s.source_dataset_id)}.{s.source_column}"
            f" -> {names.get(s.target_dataset_id, s.target_dataset_id)}.{s.target_column}"
            for s in self.steps
        ]


def _reverse_join(join_type: str) -> str:
    return {"left": "right", "right": "left", "inner": "inner", "full": "full"}[join_type]


class JoinPathResolver:
    """BFS over the undirected accepted-relationship graph."""

    def __init__(self, model: DataModel, relationships: list[DataRelationship]):
        self._model = model
        # Keys are STRINGS (str(uuid)) throughout: resolve() is called with
        # string dataset ids, so the edge map must match that namespace.
        self._edges: dict[str, list[DataRelationship]] = {}
        for rel in relationships:
            self._edges.setdefault(str(rel.source_dataset_id), []).append(rel)
            self._edges.setdefault(str(rel.target_dataset_id), []).append(rel)

    def resolve(self, required: list[str]) -> JoinPath:
        """Finds the minimal set of join steps connecting every required
        dataset id. Raises AMBIGUOUS_JOIN_PATH when more than one distinct
        minimal path family connects a table to the rest, RELATIONSHIP_INVALID
        when none does."""
        unique_required = list(dict.fromkeys(required))
        if not unique_required:
            return JoinPath()

        joined = [unique_required[0]]
        steps: list[JoinStep] = []

        for next_table in unique_required[1:]:
            families = self._minimal_paths(joined, next_table)
            if not families:
                raise ValidationFailedError(
                    code="RELATIONSHIP_INVALID",
                    message=(
                        "No accepted relationship connects the tables required "
                        "for this analysis."
                    ),
                    details={"unconnected_table": next_table},
                )
            if len(families) > 1:
                paths = [JoinPath(steps=f, tables=[]) for f in families]
                raise ValidationFailedError(
                    code="AMBIGUOUS_JOIN_PATH",
                    message=(
                        "There are multiple ways to connect the tables for this "
                        "analysis. Which relationship should be used?"
                    ),
                    details={
                        "options": [p.describe() for p in paths],
                        "connecting_table": next_table,
                    },
                )
            steps.extend(families[0])
            joined = self._reachable(joined, steps)

        # Ordered table list: the anchor (first required table) first, then
        # tables in join order. Every step's source precedes its target in
        # this list, which is exactly what "FROM anchor LEFT JOIN ..." needs.
        ordered = [unique_required[0]]
        for step in steps:
            if step.source_dataset_id not in ordered:
                ordered.append(step.source_dataset_id)
            if step.target_dataset_id not in ordered:
                ordered.append(step.target_dataset_id)
        for table in joined:
            if table not in ordered:
                ordered.append(table)

        return JoinPath(steps=steps, tables=ordered)

    def _minimal_paths(self, joined: list[str], target: str) -> list[list[JoinStep]]:
        """ALL minimal edge-paths from the joined set to `target`. >1 distinct
        path means ambiguity. Multi-source BFS that keeps every shortest chain
        (not just one) so alternative routes are detected, not missed."""
        best: dict[str, int] = {t: 0 for t in joined}
        # node -> list of chains; each chain is a list of
        # (prev_node, relationship, traversed_forward)
        chains: dict[str, list[list[tuple[str, DataRelationship, bool]]]] = {t: [[]] for t in joined}

        queue = deque(t for t in joined)
        while queue:
            node = queue.popleft()
            for rel in self._edges.get(node, []):
                src, tgt = str(rel.source_dataset_id), str(rel.target_dataset_id)
                neighbor = tgt if src == node else src
                forward = src == node
                if neighbor in best:
                    # Already reached at least as fast via another route: only
                    # an equally-short alternate route contributes a family.
                    if best[node] + 1 == best[neighbor]:
                        chains[neighbor].extend(
                            c + [(node, rel, forward)] for c in chains[node]
                        )
                    continue
                best[neighbor] = best[node] + 1
                chains[neighbor] = [
                    c + [(node, rel, forward)] for c in chains[node]
                ]
                queue.append(neighbor)

        if target not in chains:
            return []

        families: dict[tuple, list[JoinStep]] = {}
        for chain in chains[target]:
            steps = [self._step_for(node, rel, forward) for node, rel, forward in chain]
            # De-dupe chains that are the same edges in the same order.
            families.setdefault(tuple(s.relationship_id for s in steps), steps)
        return list(families.values())

    @staticmethod
    def _step_for(node: str, rel: DataRelationship, forward: bool) -> JoinStep:
        # JoinStep dataset ids are ALWAYS strings (str(uuid)); rel carries UUIDs.
        if forward:
            return JoinStep(
                relationship_id=str(rel.id),
                source_dataset_id=str(rel.source_dataset_id),
                source_column=rel.source_column_name,
                target_dataset_id=str(rel.target_dataset_id),
                target_column=rel.target_column_name,
                join_type=rel.join_type,
            )
        # Traversed backwards: swap endpoints for the JOIN clause.
        return JoinStep(
            relationship_id=str(rel.id),
            source_dataset_id=str(rel.target_dataset_id),
            source_column=rel.target_column_name,
            target_dataset_id=str(rel.source_dataset_id),
            target_column=rel.source_column_name,
            join_type=_reverse_join(rel.join_type),
        )

    @staticmethod
    def _reachable(joined: list[str], steps: list[JoinStep]) -> list[str]:
        """The full connected table set after applying `steps` (multi-hop
        paths pull their intermediate tables into the join set)."""
        if not steps:
            return joined
        adjacency: dict[str, list[str]] = {}
        for step in steps:
            adjacency.setdefault(step.source_dataset_id, []).append(step.target_dataset_id)
            adjacency.setdefault(step.target_dataset_id, []).append(step.source_dataset_id)
        seen = set(joined)
        stack = list(joined)
        while stack:
            node = stack.pop()
            for nb in adjacency.get(node, []):
                if nb not in seen:
                    seen.add(nb)
                    stack.append(nb)
        return sorted(seen)
