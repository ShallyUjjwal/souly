"""Multi-table (cross-table) analysis pipeline (Phase 20).

Runs the SAME verified pipeline as single-table analysis (plan -> SQL -> AST
validation -> read-only execution) over a data model's tables, with one hard
rule added: every JOIN must correspond to an ACCEPTED relationship, verified
again at validation and execution time.

"AI proposes; backend verifies" here means:
- The AI may propose which tables matter and how to join them (via its SQL and
  the join hints we hand it). The backend independently resolves the join path
  with BFS over ACCEPTED relationships only, and hands the SQL validator an
  explicit allow-list of tables + exact join column pairs.
- Scope detection (which model/tables a question needs) is deterministic
  backend keyword matching over member datasets' names/columns -- never an AI
  decision (spec §18's scope metadata is computed, not hallucinated).
- Fanout (spec §20): a one-to-many join on the path means an aggregated
  measure may be duplicated. Policy: pre-aggregate the many-side table at its
  own grain, then join (correct strategy), and warn in metadata. Never present
  a possibly-duplicated metric as verified.
"""

import logging
import re
import uuid
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.ai.provider import AIProvider
from app.ai.sql_generator import SQLGenerator
from app.config import get_settings
from app.data_models.fanout import FanoutReport, analyze_fanout
from app.data_models.join_path import JoinPath, JoinStep, JoinPathResolver
from app.models import (
    Analysis,
    DataColumn,
    DataModel,
    DataModelTable,
    DataRelationship,
    Dataset,
    DatasetProfile,
)
from app.schemas.analysis import SQLGenerationResult
from app.schemas.profile import DatasetProfileData
from app.services.dataset_service import DatasetService
from app.services.sql_execution_service import SQLExecutionService
from app.analysis.conformance import check_plan_conformance
from app.services.sql_validation_service import SQLValidationService, TablePolicy
from app.utils.errors import SoulyError, ValidationFailedError

logger = logging.getLogger(__name__)

# Fanout policy (spec §20): when a measure column of a "many"-side table is
# aggregated alongside a join that can duplicate it, pre-aggregate that table
# at its own grain first (sub-select), then join. Also emitted as a warning.
_FANOUT_AGGREGATES = ("sum", "avg", "count")

# Per-table context cap (chars) when building the multi-table AI prompt.
_MAX_TABLE_CONTEXT_CHARS = 4000


@dataclass
class MultiTablePlan:
    scope: str = "multi_table"
    tables: list[str] = field(default_factory=list)  # dataset names
    relationships: list[str] = field(default_factory=list)  # "a.x -> b.y" strings
    dimensions: list[str] = field(default_factory=list)  # "dataset.column"
    measures: list[str] = field(default_factory=list)
    join_path_tables: list[str] = field(default_factory=list)  # dataset ids
    join_steps: list[JoinStep] = field(default_factory=list)
    fanout: FanoutReport | None = None
    ambiguous_options: list[list[str]] = field(default_factory=list)


class MultiTableAnalysisService:
    def __init__(self, db: Session, provider: AIProvider):
        self.db = db
        self._provider = provider
        self._settings = get_settings()

    # ------------------------------------------------------------------ public

    async def analyze_model_question(
        self,
        model: DataModel,
        question: str,
        *,
        dataset_id: uuid.UUID | None = None,
    ) -> Analysis:
        """Full multi-table pipeline. `dataset_id` optionally anchors the
        conversation to one member dataset (e.g. the detail page's picker)."""
        members = self._load_members(model)
        if not members:
            raise ValidationFailedError(
                code="MODEL_HAS_NO_TABLES",
                message="This data model has no tables yet.",
            )

        # --- 1) Scope detection: which tables does the question need? -------
        relevant_ids = self._select_relevant_tables(question, members)
        if len(relevant_ids) == 1 and dataset_id is not None and relevant_ids[0] == dataset_id:
            # A single member table matched: the ordinary single-table
            # pipeline is the correct (simpler, equally verified) route.
            anchor = members[relevant_ids[0]].dataset
            profile = self._load_profile(anchor)
            from app.analysis.planner import AnalysisPlanner

            plan = await AnalysisPlanner(self._provider).plan(question, anchor, profile)
            from app.ai.analyst import AnalystService

            return await AnalystService(self.db, self._provider).run_plan(
                dataset=anchor, profile=profile, question=question, plan=plan
            )

        if not relevant_ids:
            relevant_ids = list(members.keys())[:3]
            scope_note = "no explicit table match; defaulted to the first member tables"
        else:
            scope_note = None

        # --- 2) Join path over ACCEPTED relationships ------------------------
        accepted = (
            self.db.query(DataRelationship)
            .filter(
                DataRelationship.data_model_id == model.id,
                DataRelationship.status.in_(("accepted", "manual")),
            )
            .all()
        )
        resolver = JoinPathResolver(model, accepted)
        try:
            join_path = resolver.resolve(relevant_ids)
        except ValidationFailedError as exc:
            if exc.code == "AMBIGUOUS_JOIN_PATH":
                # Re-raise with a user-facing clarification (spec §19).
                options = exc.details.get("options", [])
                raise SoulyError(
                    code="AMBIGUOUS_JOIN_PATH",
                    message=(
                        "There are multiple ways to connect the tables needed for this "
                        "question. Which relationship should be used?"
                    ),
                    status_code=422,
                    details={"options": options},
                ) from exc
            if exc.code == "RELATIONSHIP_INVALID":
                # The needed tables exist but no ACCEPTED relationship connects
                # them: a structured clarification (never a silent single-table
                # answer and never a raw 500).
                analysis = Analysis(
                    dataset_id=relevant_ids[0],
                    user_question=question,
                    execution_status="needs_clarification",
                )
                analysis.result_metadata = {
                    "scope": "multi_table",
                    "data_model_id": str(model.id),
                    "clarification_question": (
                        "The tables needed for this question aren't connected yet. "
                        "Accept or create the relationships between them first."
                    ),
                    "error": {"code": "RELATIONSHIP_INVALID", "message": exc.message},
                }
                self.db.add(analysis)
                self.db.commit()
                self.db.refresh(analysis)
                return analysis
            raise

        path_ids = [uuid.UUID(t) for t in join_path.tables]
        profile_by_id = {m.dataset.id: self._load_profile(m.dataset) for m in members.values()}

        # --- 3) Planner on the COMBINED context ------------------------------
        combined_profile = self._combined_profile(members, join_path)
        from app.analysis.planner import AnalysisPlanner

        plan = await AnalysisPlanner(self._provider).plan(question, anchor_dataset(), combined_profile)
        if plan.needs_clarification or not plan.supported:
            return self._store_unsupported(model, question, plan, join_path, members)
        plan = self._bind_grouping_tables(plan, members, join_path)

        # --- 4) SQL generation with join-aware context -----------------------
        generator = SQLGenerator(self._provider)
        context = self._build_join_context(model, members, join_path, combined_profile)
        try:
            result = await generator.generate(
                question=question,
                dataset_context=context,
                # The PHYSICAL table name: join_path.tables holds dataset ids, and a
                # model that was handed an id wrote FROM "<uuid>" (blocked by the
                # validator) whenever the question needed only one table.
                verified_table_name=members[uuid.UUID(join_path.tables[0])].dataset.table_name,
                plan=plan,
            )
        except (Exception,) as exc:  # AI failures -> generation_failed analysis
            return self._store_generation_failed(model, question, plan, join_path, members, exc)

        analysis = Analysis(
            dataset_id=uuid.UUID(join_path.tables[0]),
            user_question=question,
            execution_status="pending",
        )
        self.db.add(analysis)
        self.db.flush()

        metadata: dict = {
            "scope": "multi_table",
            "data_model_id": str(model.id),
            "plan": plan.model_dump(mode="json"),
            "tables": [members[uuid.UUID(t)].dataset.name for t in join_path.tables],
            "relationships": [s.describe() for s in join_path.steps],
            "scope_note": scope_note,
        }
        analysis.analysis_type = plan.analysis_type.value
        analysis.generated_sql = result.sql
        metadata["confidence"] = result.confidence

        if result.clarification_needed or not result.supported or not result.sql:
            analysis.execution_status = "needs_clarification"
            analysis.result_metadata = metadata
            self.db.commit()
            self.db.refresh(analysis)
            return analysis

        # --- 5) Fanout: pre-aggregate risky many-side tables -----------------
        fanout = analyze_fanout(accepted, path_ids)
        metadata["fanout"] = {
            "risky_tables": fanout.risky_tables,
            "warnings": fanout.warnings,
        }

        sql_to_run = result.sql
        if fanout.has_risk:
            adjusted, adjusted_sql = self._adjust_for_fanout(
                result.sql, join_path, members, path_ids, plan
            )
            metadata["fanout"]["strategy_applied"] = adjusted
            sql_to_run = adjusted_sql

        # --- 6) Validate (multi-table policy), then execute ------------------
        # The validator's join allow-list is keyed by PHYSICAL table names;
        # resolve each path step's dataset ids to their trusted table names.
        policies = self._table_policies(members, join_path)
        id_to_physical = {
            ds_id: entry.dataset.table_name for ds_id, entry in members.items()
        }
        allowed_joins = [
            (
                id_to_physical[uuid.UUID(s.source_dataset_id)],
                s.source_column,
                id_to_physical[uuid.UUID(s.target_dataset_id)],
                s.target_column,
            )
            for s in join_path.steps
        ]
        validation = SQLValidationService(
            members[uuid.UUID(join_path.tables[0])].dataset.table_name,
            allowed_tables=policies,
            allowed_joins=allowed_joins,
        ).validate(sql_to_run)
        metadata["validation"] = validation.model_dump(mode="json")

        if not validation.valid:
            analysis.execution_status = "validation_failed"
            analysis.result_metadata = metadata
            self.db.commit()
            self.db.refresh(analysis)
            return analysis

        # Grouping identity: every dimension the question asked for must be
        # grouped by, from the TABLE it named (a same-named column of another
        # table does not count). Only grouping constraints are enforced here:
        # multi-table plans use qualified column names, which the time/filter
        # string checks of the single-table path cannot interpret.
        grouping_only = plan.model_copy(
            update={"constraints": [c for c in plan.constraints if c.kind == "grouping"]}
        )
        violations = check_plan_conformance(grouping_only, validation.normalized_sql)
        if violations:
            metadata["conformance"] = {"violations": violations}
            metadata["error"] = {
                "code": "PLAN_CONFORMANCE_FAILED",
                "message": (
                    "The generated query did not include everything this question requires, "
                    "so it was not run."
                ),
            }
            metadata["clarification_question"] = (
                "I couldn't confirm that the query groups by what you asked for ("
                + "; ".join(violations)
                + "). Could you restate which table's column you want?"
            )
            analysis.generated_sql = result.sql
            analysis.execution_status = "needs_clarification"
            analysis.result_metadata = metadata
            self.db.commit()
            self.db.refresh(analysis)
            return analysis

        # R15: generated_sql must describe what actually ran. The fanout rewrite
        # can replace the generated statement, so the executed/normalized SQL is
        # what gets stored there and the original is preserved separately.
        if result.sql and validation.normalized_sql != result.sql:
            metadata["generated_sql"] = result.sql
        analysis.generated_sql = validation.normalized_sql

        try:
            execution_result, execution_meta = SQLExecutionService().execute_multi_table(
                members[uuid.UUID(join_path.tables[0])].dataset,
                validation.normalized_sql,
                allowed_tables=policies,
                allowed_joins=allowed_joins,
            )
        except SoulyError as exc:
            analysis.execution_status = "execution_failed"
            metadata["error"] = {"code": exc.code, "message": exc.message}
            analysis.result_metadata = metadata
            self.db.commit()
            self.db.refresh(analysis)
            return analysis

        metadata["result"] = execution_result.model_dump(mode="json")
        metadata["execution"] = execution_meta.model_dump(mode="json")
        analysis.execution_status = "completed"
        analysis.completed_at = _utcnow()

        try:
            from app.visualization.recommender import VisualizationRecommender

            visualization = VisualizationRecommender().recommend(execution_result, plan=plan)
            from app.insights.insight_service import InsightService

            insights = await InsightService(self._provider).generate_insights(
                question=question,
                analysis_type=analysis.analysis_type,
                confidence=result.confidence,
                plan=plan,
                dataset=members[uuid.UUID(join_path.tables[0])].dataset,
                sql=validation.normalized_sql,
                result=execution_result,
                visualization=visualization,
            )
            analysis.insights = insights.model_dump(mode="json")
        except Exception:
            logger.exception(
                "Insight generation crashed unexpectedly for multi-table analysis %s", analysis.id
            )

        analysis.result_metadata = metadata
        self.db.commit()
        self.db.refresh(analysis)
        logger.info(
            "multi_table_analysis_completed analysis_id=%s model_id=%s tables=%d",
            analysis.id, model.id, len(path_ids),
        )
        return analysis

    # ------------------------------------------------------------- scope detect

    def _select_relevant_tables(self, question: str, members) -> list[str]:
        """Deterministic scope detection: a member table is relevant when the
        question names the dataset, its alias, or one of its profiled columns
        (identifier/dimension/date columns weigh the same as measures here).
        Multi-hop reachability is handled by the join resolver, not here."""
        q = question.lower()
        scored: list[tuple[int, str]] = []
        for ds_id, entry in members.items():
            dataset = entry.dataset
            score = 0
            # NOTE: the alias must be checked TRUTHY first -- ("" in q) is
            # always True, which would pull every member table into scope
            # even when the question matches nothing (spurious
            # "no accepted relationship" clarifications for isolated tables).
            alias = (entry.alias or "").strip().lower()
            if dataset.name.lower() in q or (alias and alias in q):
                score += 2
            for col in self.db.query(DataColumn).filter_by(dataset_id=ds_id).all():
                label = col.column_name.lower().replace("_", " ")
                if col.column_name.lower() in q or (len(label) > 3 and label in q):
                    score += 1
            if score > 0:
                scored.append((score, str(ds_id)))
        scored.sort(key=lambda pair: (-pair[0], pair[1]))
        return [ds_id for _, ds_id in scored]

    # ------------------------------------------------------------------ loading

    def _load_members(self, model: DataModel) -> dict[uuid.UUID, DataModelTable]:
        entries = (
            self.db.query(DataModelTable)
            .filter_by(data_model_id=model.id)
            .all()
        )
        return {entry.dataset_id: entry for entry in entries}

    def _load_profile(self, dataset: Dataset) -> DatasetProfileData:
        record = self.db.query(DatasetProfile).filter_by(dataset_id=dataset.id).one_or_none()
        if record is None:
            raise SoulyError(
                code="PROFILE_NOT_FOUND",
                message=f"Dataset '{dataset.name}' has no profile yet; run profiling before analyzing the model.",
                status_code=409,
            )
        return DatasetProfileData.model_validate(record.profile_data)

    def _bind_grouping_tables(self, plan, members, join_path: JoinPath):
        """Ties each qualified grouping constraint ("Customers.region") to the
        PHYSICAL table it names, so conformance can reject SQL that groups by a
        same-named column of another table, and tells the SQL generator which
        table's column is required."""
        physical = {
            members[uuid.UUID(t)].dataset.name.lower(): members[uuid.UUID(t)].dataset.table_name
            for t in join_path.tables
        }
        bound = []
        for constraint in plan.constraints:
            if constraint.kind == "grouping" and constraint.column and "." in constraint.column:
                display, bare = constraint.column.rsplit(".", 1)
                table = physical.get(display.lower())
                if table:
                    constraint = constraint.model_copy(update={
                        "table": table,
                        "description": f"results grouped by {table}.{bare} (the {display} table's {bare} column)",
                    })
            bound.append(constraint)
        return plan.model_copy(update={"constraints": bound})

    def _combined_profile(self, members, join_path: JoinPath) -> DatasetProfileData:
        """A synthetic profile across the path's tables, so the planner sees
        every dimension/measure candidate. Column names are qualified
        (dataset.column) to keep provenance explicit."""
        from app.schemas.profile import (
            ColumnProfile,
            DatasetProfileSummary,
        )

        all_columns: list[ColumnProfile] = []
        measures: list[str] = []
        dimensions: list[str] = []
        dates: list[str] = []
        identifiers: list[str] = []
        for ds_id in join_path.tables:
            entry = members[uuid.UUID(ds_id)]
            profile = self._load_profile(entry.dataset)
            for col in profile.column_profiles:
                qualified = f"{entry.dataset.name}.{col.name}"
                all_columns.append(col.model_copy(update={"name": qualified}))
                if col.role == "likely_measure":
                    measures.append(qualified)
                elif col.role in ("likely_dimension", "categorical"):
                    dimensions.append(qualified)
                elif col.role == "date":
                    dates.append(qualified)
                elif col.role == "likely_identifier":
                    identifiers.append(qualified)

        row_count = sum(members[uuid.UUID(t)].dataset.row_count for t in join_path.tables)
        summary = DatasetProfileSummary(
            rows=row_count,
            columns=len(all_columns),
            numeric_columns=sum(1 for c in all_columns if c.type in ("integer", "float")),
            categorical_columns=sum(1 for c in all_columns if c.type == "string"),
            date_columns=len(dates),
            boolean_columns=sum(1 for c in all_columns if c.type == "boolean"),
            missing_value_count=0,
            duplicate_row_count=0,
            likely_measures=measures,
            likely_dimensions=dimensions,
            likely_date_columns=dates,
            likely_identifiers=identifiers,
        )
        from app.schemas.profile import DataQualityProfile

        return DatasetProfileData(
            dataset=summary,
            quality=DataQualityProfile(
                missing_values=0, duplicate_rows=0, duplicate_percentage=0.0
            ),
            column_profiles=all_columns,
            generated_at=_utcnow(),
        )

    def _build_join_context(self, model, members, join_path: JoinPath, combined_profile) -> str:
        """The SQL generator's dataset context, replaced by a join-aware one:
        per-table verified table names + columns + the EXACT allowed join
        conditions. The AI gets everything it needs to write joins that will
        pass validation -- and nothing else.

        Phase 23 (§24): ACCEPTED, applied AI modeling metadata is layered on
        top -- verified measures/dimensions from applied ModelSuggestions and
        each table's role. REJECTED suggestions never appear here (they are
        never applied), so the AI's rejected output can never influence SQL.
        """
        lines = [
            "Multi-table model context (relationships are verified; use exactly these joins):",
        ]
        for ds_id in join_path.tables:
            entry = members[uuid.UUID(ds_id)]
            dataset = entry.dataset
            lines.append(f"\nTable: {dataset.table_name} (display name: {dataset.name})")
            cols = (
                self.db.query(DataColumn)
                .filter_by(dataset_id=ds_id)
                .order_by(DataColumn.column_name)
                .all()
            )
            lines.extend(f"  - {c.column_name} ({c.effective_type})" for c in cols)
        if len(join_path.tables) > 1:
            lines.append(
                "\nColumn qualification: more than one table is in scope, so ALWAYS qualify every column "
                "with its table name or alias (for example o.region or customers_table.region). An "
                "unqualified column that exists in more than one table is rejected."
            )
        lines.append("\nVerified join conditions (every JOIN must use exactly one of these ON equalities):")
        for step in join_path.steps:
            src = members[uuid.UUID(step.source_dataset_id)].dataset
            tgt = members[uuid.UUID(step.target_dataset_id)].dataset
            lines.append(
                f"  {src.table_name}.{step.source_column} = {tgt.table_name}.{step.target_column}"
            )
        lines.extend(self._semantic_context(model, join_path))
        text_block = "\n".join(lines)
        return text_block[: _MAX_TABLE_CONTEXT_CHARS * len(join_path.tables)]

    def _semantic_context(self, model, join_path: JoinPath) -> list[str]:
        """Phase 23 (§24): trusted semantic metadata for the SQL generator --
        table roles + applied measures/dimensions. Sources: DataModelTable.role
        (applied table roles) and ACCEPTED-then-APPLIED ModelSuggestions
        (status accepted/modified). Rejected/expired/pending suggestions are
        never included, so AI output can only influence SQL after a user
        explicitly accepted and applied it."""
        from app.models import ModelSuggestion
        from sqlalchemy import or_

        lines: list[str] = []
        try:
            roles = [
                (entry.role, entry.dataset.name)
                for entry in self.db.query(DataModelTable)
                .filter(DataModelTable.data_model_id == model.id)
                .all()
                if entry.role and entry.dataset.name in {members[uuid.UUID(t)].dataset.name for t in join_path.tables}
            ]
            if roles:
                lines.append("\nTable roles (from the accepted data model):")
                lines.extend(f"  {name}: {role}" for role, name in roles)
            applied = (
                self.db.query(ModelSuggestion)
                .filter(
                    ModelSuggestion.data_model_id == model.id,
                    ModelSuggestion.suggestion_type.in_(("measure", "dimension")),
                    ModelSuggestion.status.in_(("accepted", "modified")),
                )
                .all()
            )
            measures = [s for s in applied if s.suggestion_type == "measure"]
            dimensions = [s for s in applied if s.suggestion_type == "dimension"]
            if measures:
                lines.append("\nPredefined measures (prefer these for the metrics they describe):")
                for s in measures[:25]:
                    lines.append(f"  {s.payload.get('name')}: {s.payload.get('expression')}")
            if dimensions:
                lines.append("\nPredefined dimensions:")
                for s in dimensions[:25]:
                    lines.append(f"  {s.payload.get('name')}: {s.payload.get('expression')}")
        except Exception:  # noqa: BLE001 -- semantic hints must never break analysis
            logger.warning("semantic context build failed", exc_info=True)
            return []
        return lines

    # ----------------------------------------------------------------- fanout

    def _adjust_for_fanout(
        self, sql: str, join_path: JoinPath, members, path_ids, plan
    ) -> tuple[bool, str]:
        """Fanout strategy (spec §20 option 1): when the anchor table is the
        'many' side on the path and the query aggregates a measure, rewrite the
        anchor reference into a pre-aggregated sub-select at the anchor's own
        grain. Returns (strategy_applied, sql)."""
        fanout_ids = set(path_ids)
        # Only rewrite when the plan actually aggregates (GROUP BY present or
        # aggregate functions) -- a plain row listing has no duplication issue.
        aggregates = re.findall(r"\b(sum|avg|count)\s*\(", sql.lower())
        if not aggregates or not plan.group_by_columns:
            return False, sql
        # The anchor is many-side iff it appears as source of a many_to_one
        # step (or target of one_to_many). The fanout report flags tables by
        # id; we rewrite only the ANCHOR's reference (FROM "tbl") -- the safest
        # mechanical adjustment without a full SQL rewrite engine.
        anchor_id = join_path.tables[0]
        if anchor_id not in fanout_ids:
            return False, sql
        anchor_table = members[uuid.UUID(anchor_id)].dataset.table_name
        group_cols = plan.group_by_columns
        if not group_cols:
            return False, sql
        # Build a deterministic pre-aggregation sub-select: group the anchor at
        # its own grain (its key columns) and aggregate the plan's measures.
        key_cols = [
            c.column_name
            for c in self.db.query(DataColumn)
            .filter_by(dataset_id=uuid.UUID(anchor_id))
            .all()
            if c.column_name.endswith("_id") or c.effective_type == "date"
        ] or None
        measure_cols = [c for c in plan.metric_columns if c in [x.column_name for x in self.db.query(DataColumn).filter_by(dataset_id=uuid.UUID(anchor_id)).all()]]
        if not measure_cols:
            return False, sql
        grain = key_cols or group_cols
        # Qualify grain columns with their table prefix if the plan used them
        # qualified, else raw.
        def _col_expr(name: str) -> str:
            if "." in name:
                tbl, col = name.split(".", 1)
                for entry in members.values():
                    if entry.dataset.name == tbl:
                        return f'"{entry.dataset.table_name}"."{col}"'
                return f'"{name.split(".", 1)[1]}"'
            return f'"{name}"'

        select_parts = [_col_expr(g) for g in grain]
        agg_parts = []
        for m in measure_cols:
            m_expr = _col_expr(m)
            agg_parts.append(f'SUM({m_expr}) AS "{m.split(".")[-1]}"')
        inner = (
            f'SELECT {", ".join(select_parts + agg_parts)} '
            f'FROM "{anchor_table}" GROUP BY {", ".join(select_parts)}'
        )
        rewritten = sql.replace(f'FROM "{anchor_table}"', f"FROM ({inner}) AS {anchor_table}", 1)
        return True, rewritten

    def _store_unsupported(self, model, question, plan, join_path, members) -> Analysis:
        analysis = Analysis(
            dataset_id=uuid.UUID(join_path.tables[0]),
            user_question=question,
            execution_status="needs_clarification",
        )
        analysis.analysis_type = plan.analysis_type.value
        analysis.result_metadata = {
            "scope": "multi_table",
            "data_model_id": str(model.id),
            "plan": plan.model_dump(mode="json"),
            "tables": [members[uuid.UUID(t)].dataset.name for t in join_path.tables],
            "relationships": [s.describe() for s in join_path.steps],
            # Surface WHY the plan needs clarification (e.g. an ambiguous
            # same-named column), exactly like the single-table pipeline does.
            "clarification_question": plan.clarification_question,
        }
        self.db.add(analysis)
        self.db.commit()
        self.db.refresh(analysis)
        return analysis

    def _store_generation_failed(self, model, question, plan, join_path, members, exc) -> Analysis:
        analysis = Analysis(
            dataset_id=uuid.UUID(join_path.tables[0]),
            user_question=question,
            execution_status="generation_failed",
        )
        analysis.analysis_type = plan.analysis_type.value
        # Preserve the specific AI/provider failure (AI_TIMEOUT, AI_RATE_LIMITED,
        # AI_INVALID_RESPONSE, AI_RESPONSE_TRUNCATED, ...) instead of flattening
        # every failure into a generic SQL-generation error -- the user-facing
        # advice differs (wait vs. rephrase vs. retry).
        if isinstance(exc, SoulyError):
            error = {"code": exc.code, "message": exc.message}
        else:
            error = {
                "code": "AI_GENERATION_FAILED",
                "message": "The AI service could not produce a query for this question right now.",
            }
        analysis.result_metadata = {
            "scope": "multi_table",
            "data_model_id": str(model.id),
            "plan": plan.model_dump(mode="json"),
            "tables": [members[uuid.UUID(t)].dataset.name for t in join_path.tables],
            "relationships": [s.describe() for s in join_path.steps],
            "error": error,
        }
        self.db.add(analysis)
        self.db.commit()
        self.db.refresh(analysis)
        logger.warning("Multi-table SQL generation failed: %s", error["code"])
        return analysis

    # ----------------------------------------------------------- policies

    def _table_policies(self, members, join_path: JoinPath) -> list[TablePolicy]:
        policies = []
        for ds_id in join_path.tables:
            entry = members[uuid.UUID(ds_id)]
            dataset = entry.dataset
            cols = (
                self.db.query(DataColumn)
                .filter_by(dataset_id=ds_id)
                .all()
            )
            policies.append(
                TablePolicy(
                    name=dataset.table_name,
                    alias=None,
                    columns=frozenset(c.column_name.lower() for c in cols),
                )
            )
        return policies


def anchor_dataset() -> Dataset:
    """A minimal placeholder Dataset for the planner's context build (the
    combined profile carries the real data; the planner only reads
    name/row_count from this)."""
    return Dataset(
        name="model (virtual)",
        original_filename="(multi-table)",
        source_type="csv",
        table_name="souly_virtual_model",
        row_count=0,
        column_count=0,
        status="ready",
    )


def _utcnow():
    from datetime import datetime, timezone

    return datetime.now(timezone.utc)
