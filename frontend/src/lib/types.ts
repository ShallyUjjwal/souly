/*
 * Domain types — an exact TypeScript mirror of the Souly backend contracts
 * (Pydantic response schemas). Field names and casing match the wire format
 * 1:1; there is deliberately no adapter layer.
 *
 * Semantics are deliberate:
 *  - InsightType includes "possible_driver" — never "cause" or "prediction".
 *  - Confidence is 0..1 support-confidence (confidence that the interpretation
 *    is supported by the evidence), never a probability of correctness, and
 *    must never be rendered as a percentage.
 *  - Numeric values arrive as exact decimal strings from the backend
 *    (PostgreSQL NUMERIC is serialized as exact strings, never float).
 */

// ------------------------------------------------------------- datasets ----

/** Free-form string in the API; these are the values the ingester writes. */
export type DatasetStatus = "processing" | "ready" | "failed";

export interface DatasetColumn {
  name: string;
  type: string;
}

export interface Dataset {
  id: string;
  name: string;
  original_filename: string;
  source_type: string;
  /** Worksheet this dataset came from; null for CSV/JSON and first-sheet uploads. */
  sheet_name?: string | null;
  row_count: number;
  column_count: number;
  status: DatasetStatus;
  created_at: string;
  updated_at: string;
}

/** GET /datasets/{id} — metadata + columns (no profile). */
export interface DatasetDetail extends Dataset {
  columns: DatasetColumn[];
}

export interface DatasetListResponse {
  datasets: Dataset[];
}

export interface DatasetUploadResponse {
  id: string;
  name: string;
  original_filename: string;
  source_type: string;
  sheet_name?: string | null;
  row_count: number;
  column_count: number;
  status: DatasetStatus;
  table_name: string;
  columns: DatasetColumn[];
}

/** POST /datasets/inspect — read-only worksheet metadata. */
export interface WorkbookSheet {
  name: string;
  row_count: number;
  column_count: number;
  columns: string[];
}

export interface WorkbookInspectResponse {
  filename: string;
  source_type: string;
  sheets: WorkbookSheet[];
  sheet_count: number;
  max_sheets: number;
}

/** A worksheet that produced no dataset; the other sheets are unaffected. */
export interface WorkbookSheetError {
  sheet_name: string;
  code: string;
  message: string;
  /** Present when a failed dataset row was created for this sheet. */
  dataset_id: string | null;
}

export interface WorkbookUploadResponse {
  filename: string;
  source_type: string;
  datasets: DatasetUploadResponse[];
  errors: WorkbookSheetError[];
  imported_count: number;
  failed_count: number;
}

export interface PaginationMetadata {
  limit: number;
  offset: number;
  returned: number;
  total_rows: number;
  has_more: boolean;
}

export interface DatasetPreviewResponse {
  dataset_id: string;
  columns: string[];
  rows: (string | number | boolean | null)[][];
  pagination: PaginationMetadata;
}

// ---------------------------------------------------------------- schema ----
// The three representations are deliberately separate: detected_type is the
// deterministic profile, ai_type is advisory only, and final_type is what the
// user approved (and what every downstream query uses).

export type SchemaType =
  | "string"
  | "text"
  | "integer"
  | "bigint"
  | "float"
  | "decimal"
  | "boolean"
  | "date"
  | "timestamp";

export type InvalidValueStrategy = "reject" | "null";
export type SchemaStatus = "processing" | "detected" | "reviewed" | "failed";

export interface TypeCandidate {
  type: string;
  confidence: number;
  valid_count: number;
  invalid_count: number;
  reason: string | null;
}

export interface SchemaColumnState {
  id: string;
  name: string;
  original_name: string;
  detected_type: string;
  ai_type: string | null;
  final_type: string;
  nullable: boolean;
  is_primary_key: boolean;
  is_unique: boolean;
  excluded: boolean;
  confidence: number | null;
  role: string | null;
  null_count: number;
  null_percentage: number;
  distinct_count: number;
  unique_percentage: number;
  sample_values: (string | number | boolean | null)[];
  min_value: string | number | null;
  max_value: string | number | null;
  date_patterns: string[];
  primary_key_candidate: boolean;
  invalid_count: number;
  invalid_samples: (string | number | boolean | null)[];
  candidates: TypeCandidate[];
  issues: string[];
}

export interface DatasetSchemaResponse {
  dataset_id: string;
  name: string;
  status: DatasetStatus;
  schema_status: SchemaStatus;
  schema_version: number;
  processing_stage: string | null;
  processing_progress: number;
  processing_error: string | null;
  raw_available: boolean;
  columns: SchemaColumnState[];
  detected_at: string | null;
  ai_generated_at: string | null;
}

export interface SchemaColumnInput {
  id: string;
  name: string;
  final_type: SchemaType;
  nullable: boolean;
  is_primary_key: boolean;
  is_unique: boolean;
  excluded: boolean;
}

export interface SchemaValidationColumn {
  name: string;
  final_type: string;
  invalid_count: number;
  invalid_samples: (string | number | boolean | null)[];
  null_count: number;
  nullable_conflict_count: number;
  duplicate_count: number;
  issues: string[];
}

export interface SchemaValidationResponse {
  valid: boolean;
  can_save: boolean;
  strategy: InvalidValueStrategy;
  columns: SchemaValidationColumn[];
  errors: string[];
  warnings: string[];
}

export interface SchemaAIResponse {
  dataset_id: string;
  columns: SchemaColumnState[];
  ai_generated_at: string | null;
  notice: string | null;
}

// --------------------------------------------------------------- profile ----

export type ColumnRole =
  | "likely_identifier"
  | "likely_measure"
  | "likely_dimension"
  | "categorical"
  | "text"
  | "date"
  | "boolean";

export interface DatasetProfileSummary {
  rows: number;
  columns: number;
  numeric_columns: number;
  categorical_columns: number;
  date_columns: number;
  boolean_columns: number;
  missing_value_count: number;
  duplicate_row_count: number;
  likely_measures: string[];
  likely_dimensions: string[];
  likely_date_columns: string[];
  likely_identifiers: string[];
}

export interface DatasetQuality {
  missing_values: number;
  duplicate_rows: number;
  duplicate_percentage: number;
  constant_columns: string[];
  high_null_columns: string[];
  high_cardinality_columns: string[];
  suspected_mixed_type_columns: string[];
  /** Heuristic 0-100 score; absent on profiles created before it existed. */
  quality_score?: number | null;
  quality_band?: "good" | "fair" | "poor" | null;
}

export interface NumericStatistics {
  min: string | null;
  max: string | null;
  mean: string | null;
  median: string | null;
  stddev: string | null;
  sum: string | null;
  p25: string | null;
  p50: string | null;
  p75: string | null;
  zero_count: number;
  negative_count: number;
  outlier_count: number;
}

export interface CategoricalStatistics {
  top_values: { value: string; count: number; percentage: number }[];
}

export interface DateStatistics {
  min_date: string | null;
  max_date: string | null;
  distinct_dates: number;
  likely_granularity: "daily" | "weekly" | "monthly" | "quarterly" | "yearly";
}

export interface BooleanStatistics {
  true_count: number;
  false_count: number;
  null_count: number;
}

export interface ColumnProfile {
  name: string;
  type: string;
  role: ColumnRole;
  row_count: number;
  non_null_count: number;
  null_count: number;
  null_percentage: number;
  unique_count: number;
  unique_percentage: number;
  sample_values: (string | number | boolean | null)[];
  numeric_statistics?: NumericStatistics;
  categorical_statistics?: CategoricalStatistics;
  date_statistics?: DateStatistics;
  boolean_statistics?: BooleanStatistics;
}

export interface DatasetProfileData {
  dataset: DatasetProfileSummary;
  quality: DatasetQuality;
  column_profiles: ColumnProfile[];
  generated_at: string;
}

export interface DatasetProfileResponse {
  dataset_id: string;
  profile: DatasetProfileData;
}

// ------------------------------------------------------------- anomalies ----

export type AnomalyGranularity = "day" | "week" | "month";
export type AnomalyMethod = "robust_zscore" | "iqr";

export interface AnomalyDetectionInput {
  metric: string;
  time_column: string;
  granularity?: AnomalyGranularity;
  method?: AnomalyMethod;
}

export interface AnomalyPoint {
  period: string;
  observed_value: number;
  baseline_value: number;
  deviation: number;
  deviation_percentage: number | null;
  direction: "above" | "below";
  score: number;
  explanation: string;
}

export interface AnomalyDetectionResponse {
  dataset_id: string;
  metric: string;
  time_column: string;
  granularity: AnomalyGranularity;
  method: AnomalyMethod;
  points_analyzed: number;
  baseline_value: number;
  threshold: number;
  anomalies: AnomalyPoint[];
  limitations: string[];
}

// ------------------------------------------------------------- analyses ----

export type AnalysisStatus =
  | "pending"
  | "generated"
  | "validation_failed"
  | "validated"
  | "executing"
  | "completed"
  | "execution_failed"
  | "needs_clarification"
  | "generation_failed";

export type AnalysisType =
  | "kpi"
  | "aggregation"
  | "comparison"
  | "ranking"
  | "trend"
  | "distribution"
  | "segmentation"
  | "anomaly"
  | "correlation"
  | "driver_analysis"
  | "exploratory";

export type TimeGranularity = "year" | "quarter" | "month" | "week" | "day";

export interface PlanSummary {
  analysis_type: AnalysisType;
  metric_columns: string[];
  group_by_columns: string[];
  time_column: string | null;
  time_granularity: TimeGranularity | null;
  sort_direction: "asc" | "desc" | null;
  limit: number | null;
  comparison_period: string | null;
}

/**
 * Result column type is INFERRED from executed values by the backend
 * (result_processing_service) — these are the exact values it produces.
 */
export type ResultColumnType =
  | "boolean"
  | "integer"
  | "numeric"
  | "datetime"
  | "date"
  | "string"
  | "unknown";

export interface ResultColumn {
  name: string;
  type: ResultColumnType;
}

/** Numeric values are exact decimal strings or null, mirroring the API. */
export type ResultValue = string | number | boolean | null;

export interface AnalysisResultData {
  columns: ResultColumn[];
  rows: Record<string, ResultValue>[];
  row_count: number;
  truncated: boolean;
}

export interface SqlInfo {
  /** The AI's proposal. Never present this as the executed query. */
  query: string;
  validated: boolean;
  /** What the backend validator normalized and the read-only executor ran. */
  executed_query?: string | null;
  /** Validator error codes when the proposal was rejected. */
  rejection_reasons?: string[];
}

/** The SQL that actually ran, or null when nothing was executed. */
export function executedSql(sql: SqlInfo | null | undefined): string | null {
  if (!sql || !sql.validated) return null;
  return sql.executed_query ?? sql.query;
}

export interface AnalysisEvidence {
  source: "dataset";
  dataset_id: string;
  dataset_name?: string | null;
  analysis_id: string;
  validated_sql: boolean;
  executed: boolean;
}

export interface AnalysisMetadata {
  row_count: number;
  column_count: number;
  execution_time_ms: number;
  truncated: boolean;
  quality: "complete" | "truncated" | "empty";
  warnings: string[];
}

/**
 * Insight type vocabulary mirrors the backend: facts, changes, trends,
 * comparisons, rankings, distributions, observations, data-quality notes, and
 * possible drivers. Deliberately no "prediction" or "cause" type.
 */
export type InsightType =
  | "fact"
  | "change"
  | "trend"
  | "comparison"
  | "ranking"
  | "distribution"
  | "observation"
  | "possible_driver"
  | "data_quality";

export interface InsightEvidence {
  columns: string[];
  values: Record<string, string | number | boolean | null>;
  calculation: string | null;
}

export interface Insight {
  type: InsightType;
  title: string;
  statement: string;
  evidence: InsightEvidence;
  /** 0..1 confidence that the evidence supports this reading — never a %. */
  confidence: number;
  limitations: string[];
}

export interface SuggestedAnalysis {
  question: string;
  reason: string;
  analysis_type: AnalysisType;
}

export interface BusinessInsightResponse {
  summary: string;
  key_insights: Insight[];
  /** Every entry has type "possible_driver" — never read as proven cause. */
  possible_drivers: Insight[];
  suggested_analyses: SuggestedAnalysis[];
  limitations: string[];
  /** False when the insight pass was skipped/failed; result unaffected. */
  generated: boolean;
}

export interface VisualizationRecommendation {
  type: VisualizationType;
  title: string;
  description: string | null;
  x_axis: string | null;
  y_axis: string | null;
  series: string[];
  aggregation: string | null;
  sort: "asc" | "desc" | "chronological" | null;
  limit: number | null;
  format: "number" | "integer" | "decimal" | "percentage" | "date" | "datetime" | null;
  reason: string;
  confidence: number;
}

export interface VisualizationResponse {
  primary: VisualizationRecommendation;
  alternatives: VisualizationRecommendation[];
}

export type VisualizationType =
  | "kpi"
  | "table"
  | "bar"
  | "horizontal_bar"
  | "line"
  | "area"
  | "pie"
  | "donut"
  | "scatter"
  | "histogram";

/** Inline error detail on an AnalysisResponse; also the global error body. */
export interface AnalysisErrorDetail {
  code: string;
  message: string;
}

/**
 * POST /analysis/query and GET /analysis/{id} response — the full
 * evidence-backed report in one payload.
 */
export interface AnalysisResponse {
  analysis_id: string;
  status: AnalysisStatus;
  question: string;
  analysis_type: AnalysisType | null;
  confidence: number | null;
  plan: PlanSummary | null;
  sql: SqlInfo | null;
  result: AnalysisResultData | null;
  summary: string | null;
  visualization: VisualizationResponse | null;
  insights: BusinessInsightResponse | null;
  evidence: AnalysisEvidence;
  metadata: AnalysisMetadata | null;
  clarification_question: string | null;
  error: AnalysisErrorDetail | null;
}

// ---------------------------------------------------------- conversations ----

export type ConversationMessageRole = "user" | "assistant" | "system";

export interface MessageResponse {
  id: string;
  role: ConversationMessageRole;
  content: string;
  analysis_id: string | null;
  created_at: string;
}

export interface ConversationResponse {
  id: string;
  dataset_id: string;
  title: string | null;
  created_at: string;
  updated_at: string;
  messages: MessageResponse[];
}

export interface ConversationSummaryResponse {
  id: string;
  dataset_id: string;
  title: string | null;
  created_at: string;
  updated_at: string;
  message_count: number;
}

/** Compact analysis attached to a conversation turn. */
export interface AnalysisBrief {
  analysis_id: string;
  dataset_name?: string | null;
  status: AnalysisStatus;
  question: string;
  analysis_type: AnalysisType | null;
  sql: SqlInfo | null;
  result: AnalysisResultData | null;
  visualization: VisualizationResponse | null;
  insights: BusinessInsightResponse | null;
  summary: string | null;
}

export interface ConversationMessageTurnResponse {
  message: MessageResponse;
  assistant_message: MessageResponse;
  analysis: AnalysisBrief | null;
  needs_clarification: boolean;
}

/**
 * A client-cached analysis: the brief fields every POST returns, optionally
 * carrying the evidence/metadata that only POST /analysis/query provides
 * (the conversation-turn brief omits them). `dataset_id` is filled in by the
 * client when known so follow-up questions can be re-asked.
 */
export interface CachedAnalysis extends AnalysisBrief {
  dataset_id?: string;
  evidence?: AnalysisEvidence;
  metadata?: AnalysisMetadata | null;
  /** Present when status is needs_clarification. */
  clarification_question?: string | null;
  /** Inline failure detail for failed statuses. */
  error?: AnalysisErrorDetail | null;
}

/** Navigation-only projection returned by GET /analyses. */
export interface RecentAnalysisEntry {
  analysis_id: string;
  question: string;
  created_at: string;
}

// ----------------------------------------------------------------- agent ----

export type InvestigationStatus =
  | "planning"
  | "running"
  | "waiting_for_clarification"
  | "completed"
  | "failed"
  | "cancelled";

export interface AgentKeyFinding {
  fact: string;
  analysis_id: string;
  step_id: string | null;
}

export interface AgentResponse {
  investigation_id: string;
  status: InvestigationStatus;
  question: string;
  answer: string | null;
  key_findings: AgentKeyFinding[];
  analyses: Record<string, unknown>[];
  limitations: string[];
  suggested_next_questions: string[];
  steps_used: number;
  max_steps: number;
  created_at: string | null;
}

// ------------------------------------------- investigations (AI Analyst) ----
// Phase 25 workspace: a broad goal becomes a bounded, user-approved plan whose
// steps each run the EXISTING verified analysis pipeline. (The `Investigation*`
// types above are the Phase 20 conversation-scoped agent; these are the
// standalone AI Analyst workspace entities.)

export type AnalystInvestigationStatus =
  | "draft"
  | "planning"
  | "awaiting_approval"
  | "running"
  | "paused"
  | "waiting_for_clarification"
  | "completed"
  | "failed"
  | "cancelled";

export type AnalystStepType =
  | "analysis"
  | "comparison"
  | "trend"
  | "segmentation"
  | "anomaly_check"
  | "driver_analysis"
  | "synthesis";

export type AnalystStepStatus =
  | "pending"
  | "running"
  | "completed"
  | "failed"
  | "skipped"
  | "cancelled";

export type AnalystFindingStatus = "verified" | "supported" | "inconclusive";

export interface AnalystInvestigationSummary {
  id: string;
  title: string | null;
  goal: string;
  status: AnalystInvestigationStatus;
  source_label: string;
  dataset_id: string | null;
  data_model_id: string | null;
  step_count: number;
  completed_steps: number;
  finding_count: number;
  created_at: string;
  updated_at: string;
}

export interface AnalystInvestigationListResponse {
  investigations: AnalystInvestigationSummary[];
}

export interface AnalystStepEntry {
  id: string;
  investigation_id: string;
  step_type: AnalystStepType;
  title: string;
  objective: string | null;
  question: string;
  analysis_id: string | null;
  depends_on: string[];
  position: number;
  status: AnalystStepStatus;
  result_summary: string | null;
  error: string | null;
  origin: string;
  completed_at: string | null;
  created_at: string;
}

/** The verified analysis behind a step (same analytical core as /analysis/query). */
export interface AnalystAnalysisStepResult {
  analysis_id: string;
  status: string;
  question: string;
  analysis_type: string | null;
  result: Record<string, unknown> | null;
  visualization: Record<string, unknown> | null;
  insights: Record<string, unknown> | null;
  summary: string | null;
}

export interface AnalystStepDetail extends AnalystStepEntry {
  analysis: AnalystAnalysisStepResult | null;
}

export interface AnalystEvidenceItem {
  metric: string;
  value: string;
}

export interface AnalystFinding {
  id: string;
  title: string;
  statement: string;
  status: AnalystFindingStatus;
  source_analysis_ids: string[];
  evidence: AnalystEvidenceItem[];
  step_id: string | null;
}

export interface AnalystInvestigationDetail {
  id: string;
  title: string | null;
  goal: string;
  status: AnalystInvestigationStatus;
  source_label: string;
  dataset_id: string | null;
  data_model_id: string | null;
  max_steps: number;
  steps: AnalystStepDetail[];
  findings: AnalystFinding[];
  summary: string | null;
  limitations: string[];
  stop_reason: string | null;
  adaptive_steps_used: number;
  runtime_seconds: number | null;
  budget_exhausted: boolean;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
}

export interface AnalystPlanPreview {
  investigation_id: string;
  goal: string;
  steps: AnalystStepEntry[];
  estimated_analyses: number;
  requires_clarification: boolean;
  clarification_question: string | null;
}

export interface CreateReportFromInvestigationResponse {
  report_id: string;
  sections: number;
  blocks: number;
}

export interface CreateDashboardFromInvestigationResponse {
  dashboard_id: string;
  items: number;
}

// ------------------------------------------------------------ dashboards ----

export type DashboardItemType = "kpi" | "chart" | "table" | "insight";
export type DashboardWidgetType = "kpi" | "line" | "bar" | "pie" | "donut" | "area" | "table";
export type DashboardAggregation = "sum" | "avg" | "count" | "count_distinct" | "min" | "max";
export type DashboardTimeGranularity = "day" | "week" | "month" | "quarter" | "year";
export type DashboardFilterOperator =
  | "eq"
  | "neq"
  | "gt"
  | "gte"
  | "lt"
  | "lte"
  | "in"
  | "between"
  | "is_null"
  | "not_null";

export interface DashboardFilter {
  column: string;
  operator: DashboardFilterOperator;
  value?: unknown;
}

export interface DashboardWidgetChartConfiguration {
  sort?: "asc" | "desc";
  limit?: number;
  show_legend?: boolean;
  stacked?: boolean;
  orientation?: "vertical" | "horizontal";
}

/** The typed widget specification persisted in DashboardItem.configuration. */
export interface DashboardWidgetSpec {
  widget_id?: string | null;
  widget_type: DashboardWidgetType;
  title?: string | null;
  dataset_id?: string | null;
  metric: string;
  aggregation: DashboardAggregation;
  dimension?: string | null;
  time_column?: string | null;
  time_granularity?: DashboardTimeGranularity;
  filters?: DashboardFilter[];
  chart_configuration?: DashboardWidgetChartConfiguration;
  query_reference?: string | null;
  validation_status?: "validated" | "unsupported";
}

export interface DashboardWidgetCreateInput {
  widget: DashboardWidgetSpec;
  position_x?: number;
  position_y?: number;
  width?: number;
  height?: number;
}

export interface DashboardWidgetUpdateInput {
  widget?: DashboardWidgetSpec;
  title?: string | null;
  position_x?: number;
  position_y?: number;
  width?: number;
  height?: number;
}

/** Transient Explore result: validated and executed, never persisted. */
export interface DashboardWidgetPreview {
  analysis: AnalysisBrief;
}

export interface DashboardEditOperation {
  op:
    | "add_widget"
    | "update_widget"
    | "remove_widget"
    | "move_widget"
    | "set_filters"
    | "set_metadata";
  widget?: Omit<DashboardWidgetSpec, "widget_id" | "dataset_id" | "query_reference"> | null;
  widget_id?: string | null;
  filters?: DashboardFilter[] | null;
  name?: string | null;
  description?: string | null;
  position_x?: number | null;
  position_y?: number | null;
  width?: number | null;
  height?: number | null;
}

export interface DashboardEditProposal {
  assistant_message: string;
  operations: DashboardEditOperation[];
  warnings: string[];
}

export interface DashboardTemplateSummary {
  id: string;
  name: string;
  description: string;
  widget_count: number;
  supported_widget_count: number;
  warnings: string[];
}

export interface DashboardSummary {
  id: string;
  dataset_id: string;
  name: string;
  description: string | null;
  item_count: number;
  created_at: string;
  updated_at: string;
}

export interface DashboardListResponse {
  dashboards: DashboardSummary[];
}

export interface DashboardItemResponse {
  id: string;
  dashboard_id: string;
  analysis_id: string;
  item_type: DashboardItemType;
  title: string | null;
  position_x: number;
  position_y: number;
  width: number;
  height: number;
  configuration: { widget?: DashboardWidgetSpec; [key: string]: unknown } | null;
  created_at: string;
  updated_at: string;
}

/** A board card with its embedded analysis brief (one-request render). */
export interface DashboardItemDetail extends DashboardItemResponse {
  analysis: AnalysisBrief;
}

export interface DashboardDetail {
  id: string;
  dataset_id: string;
  dataset_name: string;
  name: string;
  description: string | null;
  items: DashboardItemDetail[];
  filters: DashboardFilter[];
  warnings: string[];
  created_at: string;
  updated_at: string;
}

export interface DashboardItemCreateInput {
  analysis_id: string;
  item_type: DashboardItemType;
  title?: string | null;
  position_x?: number;
  position_y?: number;
  width?: number;
  height?: number;
  configuration?: Record<string, unknown> | null;
}

export interface DashboardItemUpdateInput {
  title?: string | null;
  position_x?: number;
  position_y?: number;
  width?: number;
  height?: number;
  configuration?: Record<string, unknown> | null;
}

// ------------------------------------------------------------ data models ----

export type RelationshipStatus = "suggested" | "accepted" | "rejected" | "manual";
export type RelationshipCardinality =
  | "one_to_one"
  | "one_to_many"
  | "many_to_one"
  | "many_to_many";
export type JoinType = "inner" | "left" | "right" | "full";
/** Phase 23: bridge (many-to-many connector) and lookup (code table) added. */
export type TableRole = "fact" | "dimension" | "bridge" | "lookup" | "unknown";
export type ModelSuggestionListStatus =
  | "pending"
  | "accepted"
  | "rejected"
  | "modified"
  | "expired";

export interface ModelColumnSummary {
  column_name: string;
  detected_type: string;
  nullable: boolean;
  unique_count: number;
  null_count: number;
}

export interface ModelDatasetSummary {
  dataset_id: string;
  name: string;
  table_name: string;
  row_count: number;
  status: string;
  columns: ModelColumnSummary[];
}

export interface DataModelTableEntry {
  id: string;
  dataset_id: string;
  alias: string | null;
  role: TableRole | null;
  created_at: string;
}

export interface DataRelationshipEntry {
  id: string;
  source_dataset_id: string;
  source_column_name: string;
  target_dataset_id: string;
  target_column_name: string;
  status: RelationshipStatus;
  relationship_type: RelationshipCardinality | null;
  join_type: JoinType;
  /** 0..1 support-confidence for detector suggestions; null for manual. */
  confidence: number | null;
  reasons: string[] | null;
  created_at: string;
  updated_at: string;
}

export interface DataModelSummary {
  id: string;
  name: string;
  description: string | null;
  table_count: number;
  relationship_count: number;
  created_at: string;
  updated_at: string;
}

export interface DataModelDetail {
  id: string;
  name: string;
  description: string | null;
  tables: DataModelTableEntry[];
  relationships: DataRelationshipEntry[];
  dataset_summaries: ModelDatasetSummary[];
  created_at: string;
  updated_at: string;
}

export interface DataModelListResponse {
  data_models: DataModelSummary[];
}

export interface DetectionSuggestion {
  source_dataset_id: string;
  source_table: string;
  source_column: string;
  target_dataset_id: string;
  target_table: string;
  target_column: string;
  relationship_type: RelationshipCardinality;
  join_type: JoinType;
  /** Support for the suggestion — never a guarantee (rendered with context). */
  confidence: number;
  reasons: string[];
}

export interface DetectionResponse {
  suggestions: DetectionSuggestion[];
}

export interface GraphTableNode {
  dataset_id: string;
  name: string;
  table_name: string;
  role: TableRole | null;
  row_count: number;
  columns: ModelColumnSummary[];
}

export interface GraphRelationshipEdge {
  relationship_id: string;
  source_dataset_id: string;
  source_table: string;
  source_column: string;
  target_dataset_id: string;
  target_table: string;
  target_column: string;
  relationship_type: RelationshipCardinality | null;
  join_type: JoinType;
  status: RelationshipStatus;
}

export interface DataModelGraph {
  data_model_id: string;
  tables: GraphTableNode[];
  relationships: GraphRelationshipEdge[];
}

export interface DerivedDatasetColumnInput {
  source_dataset_id: string;
  source_table: string;
  column_name: string;
  output_name?: string | null;
}

export interface DerivedDatasetRequestInput {
  name: string;
  description?: string | null;
  tables: string[];
  relationship_ids?: string[];
  columns?: DerivedDatasetColumnInput[];
}

export interface DerivedDatasetPreviewResponse {
  data_model_id: string;
  join_plan: string[];
  warnings: string[];
  columns: string[];
  rows: (string | number | boolean | null)[][];
  row_count: number;
}

export interface DerivedDatasetSummary {
  id: string;
  name: string;
  original_filename: string;
  source_type: string;
  table_name: string;
  row_count: number;
  column_count: number;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface DerivedDatasetCreateResponse {
  dataset: DerivedDatasetSummary;
  lineage: {
    kind: string;
    join_plan: {
      relationship_id: string;
      source_dataset_id: string;
      source_column: string;
      target_dataset_id: string;
      target_column: string;
      join_type: string;
    }[];
    selected_tables: string[];
    columns: {
      source_dataset_id: string;
      source_table: string;
      source_column: string;
      output_name: string;
      detected_type: string;
    }[];
  };
}

export interface RelationshipListResponse {
  relationships: DataRelationshipEntry[];
}

// --------------------------------------------------------------- reports ----
// Phase 21: document-style business reports composed from EXISTING verified
// analyses. Blocks never carry authoritative numbers — analysis-backed blocks
// render whatever their referenced analysis returns at request time; `content`
// on text/title/summary blocks is presentation-only.

export type ReportBlockType =
  | "title"
  | "text"
  | "kpi"
  | "chart"
  | "table"
  | "insight"
  | "possible_driver"
  | "analysis"
  | "divider";

export type ReportStatus = "draft" | "final";

export interface ReportSummary {
  id: string;
  name: string;
  description: string | null;
  status: string;
  source_label: string;
  dataset_id: string | null;
  data_model_id: string | null;
  section_count: number;
  block_count: number;
  analysis_count: number;
  created_at: string;
  updated_at: string;
}

export interface ReportListResponse {
  reports: ReportSummary[];
}

export interface ReportSectionEntry {
  id: string;
  title: string;
  description: string | null;
  position: number;
  created_at: string;
  updated_at: string;
}

export interface ReportBlockEntry {
  id: string;
  report_id: string;
  section_id: string | null;
  block_type: ReportBlockType;
  analysis_id: string | null;
  title: string | null;
  description: string | null;
  content: Record<string, unknown> | null;
  position: number;
  width: number;
  configuration: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
}

/**
 * A block with its referenced analysis's renderable brief embedded (one
 * request renders the whole report). Blocks whose analysis no longer resolves
 * carry analysis=null + analysis_available=false — the UI shows "Analysis
 * unavailable" with a remove action, and the report stays usable.
 */
export interface ReportBlockRendered extends ReportBlockEntry {
  analysis: AnalysisBrief | null;
  analysis_available: boolean;
  // Presentation-only compound content for this analysis-backed block.
  summary: string | null;
  summary_source_analysis_id: string | null;
  key_observation: string | null;
  evidence: string[];
  source_question: string | null;
}

export interface ReportDetail {
  id: string;
  name: string;
  description: string | null;
  status: string;
  source_label: string;
  dataset_id: string | null;
  data_model_id: string | null;
  dataset_name: string | null;
  source_updated_at: string | null;
  /** Report-level framing the API derives from the report's text blocks. */
  executive_summary?: string | null;
  conclusion?: string | null;
  kpi_source_analysis_ids?: string[];
  kpi_verified_value_count?: number;
  report_check?: Record<string, unknown> | null;
  sections: ReportSectionEntry[];
  blocks: ReportBlockRendered[];
  created_at: string;
  /** Version token: send back as expected_updated_at to detect edit conflicts. */
  updated_at: string;
}

export interface ReportCreateInput {
  name: string;
  description?: string | null;
  dataset_id?: string | null;
  data_model_id?: string | null;
}

export interface ReportUpdateInput {
  name?: string;
  description?: string | null;
  status?: ReportStatus;
  /** The report's updated_at when the edit began; a mismatch is a 409 REPORT_EDIT_CONFLICT. */
  expected_updated_at?: string | null;
}

export interface ReportSectionCreateInput {
  title: string;
  description?: string | null;
}

export interface ReportSectionUpdateInput {
  title?: string;
  description?: string | null;
  expected_updated_at?: string | null;
}

export interface ReportBlockCreateInput {
  block_type: ReportBlockType;
  section_id?: string | null;
  analysis_id?: string | null;
  title?: string | null;
  description?: string | null;
  content?: Record<string, unknown> | null;
  width?: number;
  configuration?: Record<string, unknown> | null;
}

export interface ReportBlockUpdateInput {
  title?: string | null;
  description?: string | null;
  content?: Record<string, unknown> | null;
  width?: number;
  configuration?: Record<string, unknown> | null;
  section_id?: string | null;
  expected_updated_at?: string | null;
}

export interface AddAnalysisInput {
  analysis_id: string;
  section_id?: string | null;
  block_type?: ReportBlockType;
  title?: string | null;
}

export interface AddAnalysisResponse {
  block: ReportBlockRendered;
  section_id: string | null;
  /** True when the analysis was already in the report as that block type (nothing added). */
  already_present?: boolean;
}

export interface RemoveAnalysisResponse {
  removed: boolean;
}

export interface AvailableAnalysis {
  analysis_id: string;
  question: string;
  analysis_type: string | null;
  status: string;
  executed: boolean;
  created_at: string;
}

export interface AvailableAnalysesResponse {
  analyses: AvailableAnalysis[];
}

export interface GenerateSummaryResponse {
  summary: string;
  block_id: string;
  verified_values_used: string[];
}

export interface StructureProposalSection {
  title: string;
  description: string | null;
  analysis_ids: string[];
}

export interface StructureProposal {
  name: string;
  description: string | null;
  sections: StructureProposalSection[];
}

export interface ProposeStructureResponse {
  proposal: StructureProposal;
  available_analysis_count: number;
}

/** POST /reports/{id}/apply-structure — all sections and blocks in one transaction. */
export interface ApplyStructureInput {
  sections: { title: string; description?: string | null; analysis_ids: string[] }[];
  block_type?: ReportBlockType;
}

export interface ApplyStructureResponse {
  report: ReportDetail;
  created_sections: number;
  added_analyses: number;
  /** Analyses already in the report as that block type (not added twice). */
  skipped_analysis_ids: string[];
}

// ------------------------------------------------- report distribution ----
// Phase 22: exports, share links, refresh, schedules, deliveries. Exports
// render the CURRENT verified report state (no recomputation); refresh re-runs
// the report's analyses through the normal verified pipeline.

export type ExportFormat = "pdf" | "pptx";

export interface ReportExport {
  id: string;
  report_id: string;
  format: ExportFormat;
  status: "queued" | "processing" | "completed" | "failed";
  error_message: string | null;
  snapshot: {
    report_id: string;
    report_updated_at: string | null;
    generated_at: string;
    source_label: string | null;
    section_count: number;
    block_count: number;
    analysis_ids: string[];
  } | null;
  has_file: boolean;
  created_at: string;
  completed_at: string | null;
}

export interface ReportShareState {
  status: "none" | "active" | "revoked";
  url: string | null;
  created_at: string | null;
  revoked_at: string | null;
}

export interface ReportRefreshItem {
  analysis_id: string;
  question: string;
  status: "updated" | "failed" | "skipped";
  error: string | null;
}

export interface ReportRefreshResponse {
  results: ReportRefreshItem[];
  updated_count: number;
  failed_count: number;
  skipped_count: number;
}

export interface ReportSchedule {
  id: string;
  report_id: string;
  enabled: boolean;
  frequency: "daily" | "weekly" | "monthly";
  day_of_week: number | null;
  day_of_month: number | null;
  time_of_day: string;
  timezone: string;
  recipient_email: string;
  refresh_before_send: boolean;
  attach_pdf: boolean;
  last_run_at: string | null;
  next_run_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ReportScheduleInput {
  frequency: "daily" | "weekly" | "monthly";
  time_of_day: string;
  timezone: string;
  recipient_email: string;
  day_of_week?: number | null;
  day_of_month?: number | null;
  refresh_before_send?: boolean;
  attach_pdf?: boolean;
}

export interface ReportDelivery {
  id: string;
  report_id: string;
  schedule_id: string | null;
  delivery_type: "email" | "share_link" | "export";
  status: "queued" | "processing" | "completed" | "failed";
  recipient: string | null;
  error_message: string | null;
  export_id: string | null;
  created_at: string;
  completed_at: string | null;
}

/** Public share payload: presentation only — no SQL, no ids, no source tables. */
export interface SharedAnalysis {
  question: string;
  analysis_type: string | null;
  result: AnalysisResultData | null;
  visualization: VisualizationResponse | null;
  insights: BusinessInsightResponse | null;
  summary: string | null;
}

export interface SharedBlock {
  block_type: ReportBlockType;
  title: string | null;
  description: string | null;
  content: Record<string, unknown> | null;
  /** KPI blocks: the result column the report author chose to show. */
  kpi_metric?: string | null;
  width: number;
  position: number;
  /** Positional index into `sections` (null = report start). */
  section_index: number | null;
  analysis: SharedAnalysis | null;
  analysis_available: boolean;
}

export interface SharedSection {
  title: string;
  description: string | null;
  position: number;
}

export interface SharedReportPayload {
  name: string;
  description: string | null;
  source_label: string;
  status: string;
  sections: SharedSection[];
  blocks: SharedBlock[];
  shared_at: string;
  branding: string;
}

// ------------------------------------------------- AI modeling (Phase 23) ----

/** One AI-proposed modeling suggestion awaiting (or past) user review.
 *  The payload shape depends on `suggestion_type`; fields are server-normalized
 *  (dataset ids are always the verified ones, never AI-claimed names). */
export type ModelSuggestionType =
  | "table_role"
  | "relationship"
  | "measure"
  | "dimension"
  | "semantic_type"
  | "date_field"
  | "model_type";

export type ModelSuggestionStatus =
  | "pending"
  | "accepted"
  | "rejected"
  | "modified"
  | "expired";

export interface RelationshipSuggestionPayload {
  source_dataset_id: string;
  source_table: string;
  source_column: string;
  target_dataset_id: string;
  target_table: string;
  target_column: string;
  cardinality: RelationshipCardinality;
  ai_cardinality?: RelationshipCardinality;
  evidence: string[];
  band: "high" | "medium" | "needs_review";
}

export interface MeasureSuggestionPayload {
  name: string;
  expression: string;
  dataset_id: string;
  table_name: string;
  referenced_columns?: { dataset_id: string; column_name: string }[];
}

export interface TableRoleSuggestionPayload {
  dataset_id: string;
  table_name: string;
  suggested_role: TableRole;
  evidence_role?: TableRole;
}

export interface SemanticTypeSuggestionPayload {
  dataset_id: string;
  table_name: string;
  column: string;
  semantic_type: string;
}

export interface DateFieldSuggestionPayload {
  dataset_id: string;
  table_name: string;
  column: string;
  suggested_grains?: string[];
}

export interface ModelTypeSuggestionPayload {
  suggested: "star" | "snowflake" | "galaxy" | "single_table" | "unknown";
}

export interface ModelSuggestionEntry {
  id: string;
  data_model_id: string;
  suggestion_type: ModelSuggestionType;
  payload: Record<string, unknown>;
  /** The AI's own confidence — one signal, never the trust signal. */
  confidence: number | null;
  /** The BACKEND's validation score (evidence-based). Render this one. */
  validation_score: number | null;
  status: ModelSuggestionStatus;
  explanation: string | null;
  batch_id: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ModelSuggestionsRunResponse {
  batch_id: string;
  created: number;
  expired: number;
  suggestions: ModelSuggestionEntry[];
}

export interface ModelSuggestionListResponse {
  suggestions: ModelSuggestionEntry[];
}

export interface AppliedModelResponse {
  applied_relationships: number;
  applied_table_roles: number;
  applied_measures: number;
  applied_dimensions: number;
  applied_semantic_types: number;
  skipped: string[];
  warnings: string[];
}

// --------------------------------------------- AI Report Assistant (Ph. 24) ----

export type ReportAIActionType =
  | "assistant"
  | "executive_summary"
  | "restructure"
  | "rewrite"
  | "conclusion"
  | "check"
  | "missing_analysis";

export type ReportAIActionStatus = "suggested" | "applied" | "dismissed";

/** Per-sentence verification status of an AI narrative (spec §10). Only
 *  "verified" claims are backed by numbers in the report's evidence. */
export interface NarrativeClaim {
  text: string;
  status: "verified" | "supported" | "unsupported" | "narrative" | string;
  analysis_ids?: string[];
}

export interface AITextChangePreview {
  target: string;
  before: string;
  after: string;
  numbers_preserved: boolean;
  claims: NarrativeClaim[];
}

export interface ReportAIActionResult {
  kind?: "text" | "restructure" | "suggestions" | string;
  text?: string;
  target?: string;
  claims?: NarrativeClaim[];
  supported?: boolean;
  order?: string[];
  renames?: Record<string, string>;
  preview?: {
    section_id: string;
    before_title: string;
    after_title: string;
    position: number;
  }[];
  audience?: string;
  changes?: AITextChangePreview[];
  all_numbers_preserved?: boolean;
  suggestions?: { type: string; title: string; reason: string }[];
  checks?: { category: string; status: string; detail: string }[];
  issues?: { category: string; title: string; detail: string }[];
  stale?: { stale: boolean; newest_completed_at: string; age_days: number; message: string } | null;
  ai_observations?: { type: string; title: string; reason: string }[];
}

export interface ReportAIActionEntry {
  id: string;
  report_id: string;
  action_type: ReportAIActionType;
  input_context_hash: string | null;
  request_text: string | null;
  proposed_changes: Record<string, unknown>;
  result: ReportAIActionResult;
  reason: string | null;
  status: ReportAIActionStatus;
  applied_at: string | null;
  reviewed_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface ReportAIApplyResponse {
  applied: Record<string, unknown>;
  report: ReportDetail;
}

// ------------------------------------------------ identity / workspaces ----

export type WorkspaceRole = "owner" | "admin" | "editor" | "viewer";

export interface WorkspaceEntry {
  id: string;
  name: string;
  slug: string;
  role: WorkspaceRole;
  created_at: string;
}

export interface MeResponse {
  authenticated: boolean;
  id?: string | null;
  email?: string | null;
  display_name?: string | null;
  email_verified?: boolean | null;
  current_workspace_id?: string | null;
  role?: WorkspaceRole | null;
  workspaces: WorkspaceEntry[];
}

export interface WorkspaceListResponse {
  workspaces: WorkspaceEntry[];
}

export interface WorkspaceMemberEntry {
  user_id: string;
  email: string;
  display_name: string | null;
  role: WorkspaceRole;
}

export interface WorkspaceMemberListResponse {
  members: WorkspaceMemberEntry[];
}

// ------------------------------------------------- semantic column detection
// Mirrors backend/app/schemas/semantics.py. `detection` is rules (optionally
// refined by AI with calibrated confidence); `override_*` is the user's
// decision and is authoritative; `effective_*` resolves between them.

export type SemanticType =
  | "id"
  | "name"
  | "email"
  | "phone"
  | "address"
  | "date"
  | "datetime"
  | "boolean"
  | "category"
  | "currency"
  | "percentage"
  | "numeric_measure"
  | "text"
  | "geographic"
  | "url"
  | "unknown";

export type SemanticRole = "identifier" | "dimension" | "measure" | "time" | "attribute";

export interface SemanticDetection {
  semantic_type: SemanticType;
  label: string;
  confidence: number;
  reason: string;
  recommended_role: SemanticRole | null;
  source: "rules" | "ai" | "rules+ai";
  alternatives: { semantic_type: string; confidence: number; reason: string }[];
}

export interface SemanticColumnState {
  id: string;
  name: string;
  storage_type: string;
  detection: SemanticDetection;
  ai: {
    semantic_type: string;
    confidence: number;
    reason: string;
    accepted: boolean;
    rejected_reason: string | null;
  } | null;
  override_semantic_type: SemanticType | null;
  override_role: SemanticRole | null;
  effective_semantic_type: SemanticType;
  effective_role: SemanticRole | null;
  profile_role: string | null;
  sensitive: boolean;
  signals: Record<string, unknown>;
  warnings: string[];
}

export interface DatasetSemanticsResponse {
  dataset_id: string;
  columns: SemanticColumnState[];
  summary: {
    column_count: number;
    measures: string[];
    dimensions: string[];
    identifiers: string[];
    time_columns: string[];
    sensitive_columns: string[];
    unknown_columns: string[];
    average_confidence: number | null;
    low_confidence_count: number;
    overridden_count: number;
  };
  ai_status: "not_run" | "applied" | "unavailable" | "not_configured";
  ai_generated_at: string | null;
  notice: string | null;
}

export interface SemanticOverrideInput {
  column_id: string;
  semantic_type: SemanticType | null;
  role: SemanticRole | null;
}

// ----------------------------------------------- schema-adaptive dashboard
// Mirrors backend/app/schemas/overview.py. Every number is computed from
// read-only, validated queries; nothing here comes from a language model.

export interface OverviewKPIs {
  rows: number;
  columns: number;
  quality_score: number | null;
  quality_band: string | null;
  missing_pct: number;
  duplicate_pct: number;
  detection_confidence: number | null;
  dimensions: number;
  measures: number;
  time_columns: number;
  sensitive_columns: number;
  needs_review: number;
}

export interface MetricKPI {
  column: string;
  label: string;
  aggregation: "sum" | "avg" | "count";
  value: number | null;
  semantic_type: string | null;
}

export interface OverviewQualityColumn {
  name: string;
  storage_type: string;
  semantic_label: string | null;
  completeness_pct: number;
  null_count: number;
  invalid_count: number;
  unique_pct: number;
  outlier_count: number | null;
}

export interface OverviewSlicer {
  column: string;
  label: string;
  kind: "category" | "date_range" | "numeric_range";
  options: { value: string; count: number }[];
  options_truncated: boolean;
  min: string | number | null;
  max: string | number | null;
}

export interface ChartRecommendation {
  id: string;
  title: string;
  kind: "trend" | "breakdown" | "share" | "comparison" | "distribution" | "geographic";
  rationale: string;
  widget: DashboardWidgetSpec;
  cross_filter_column: string | null;
  drill_column: string | null;
}

export interface EvidenceInsight {
  id: string;
  kind: "trend" | "driver" | "concentration" | "correlation" | "quality";
  statement: string;
  confidence: number;
  caveats: string[];
  generated_by: "deterministic";
  evidence: {
    metric: string | null;
    aggregation: string | null;
    period: string | null;
    filter_context: string[];
    source_columns: string[];
    calculation: string;
    values: Record<string, unknown>;
    sql: string | null;
  };
}

export interface DatasetOverviewResponse {
  dataset_id: string;
  dataset_name: string;
  kpis: OverviewKPIs;
  metric_kpis: MetricKPI[];
  quality: {
    columns: OverviewQualityColumn[];
    type_distribution: Record<string, number>;
    duplicate_rows: number;
    duplicate_pct: number;
    flags: Record<string, string[]>;
    score_formula: string;
  };
  slicers: OverviewSlicer[];
  recommendations: ChartRecommendation[];
  insights: EvidenceInsight[];
  filters: DashboardFilter[];
  notes: string[];
  cached: boolean;
}

// ---------------------------------------------------------- human evaluations

export type HumanCorrectness =
  | "correct"
  | "partially_correct"
  | "incorrect"
  | "cannot_determine";

export interface HumanEvaluationReviewer {
  user_id: string;
  display_name: string | null;
  role: string | null;
}

export interface HumanEvaluation {
  id: string;
  analysis_id: string;
  correctness: HumanCorrectness;
  quality_rating: number;
  feedback: string | null;
  rubric_version: string;
  reviewer: HumanEvaluationReviewer;
  created_at: string;
  updated_at: string;
}

export interface HumanEvaluationList {
  evaluations: HumanEvaluation[];
}

export interface HumanEvaluationSummary {
  total: number;
  correctness: Record<HumanCorrectness, number>;
  mean_quality_rating: number | null;
  reviewers: number;
  reviewed_analyses: number;
  completed_analyses: number;
  coverage: number;
  pending_for_reviewer: number;
}

export interface PendingReview {
  analysis_id: string;
  dataset_id: string;
  dataset_name: string;
  question: string;
  analysis_type: string | null;
  created_at: string;
}

export interface PendingReviewList {
  analyses: PendingReview[];
}

export interface HumanEvaluationInput {
  correctness: HumanCorrectness;
  quality_rating: number;
  feedback?: string | null;
  rubric_version?: string;
  submission_token: string;
}
