import type {
  AgentResponse,
  AnalystInvestigationDetail,
  AnalystInvestigationListResponse,
  AnalystInvestigationSummary,
  AnalystPlanPreview,
  AnalysisBrief,
  AnalysisResponse,
  CachedAnalysis,
  ConversationMessageTurnResponse,
  ConversationResponse,
  ConversationSummaryResponse,
  CreateDashboardFromInvestigationResponse,
  CreateReportFromInvestigationResponse,
  DashboardDetail,
  DashboardItemCreateInput,
  DashboardItemDetail,
  DashboardItemUpdateInput,
  DashboardListResponse,
  Dataset,
  DatasetDetail,
  DatasetListResponse,
  DatasetPreviewResponse,
  DatasetProfileResponse,
  DatasetUploadResponse,
  DataModelDetail,
  DataModelGraph,
  DataModelListResponse,
  DataModelSummary,
  DataModelTableEntry,
  DataRelationshipEntry,
  DerivedDatasetCreateResponse,
  DerivedDatasetPreviewResponse,
  DerivedDatasetRequestInput,
  DetectionResponse,
  AppliedModelResponse,
  ModelSuggestionEntry,
  ModelSuggestionListResponse,
  ModelSuggestionsRunResponse,
  ReportAIActionEntry,
  ReportAIApplyResponse,
  JoinType,
  ModelSuggestionListStatus,
  RelationshipCardinality,
  RelationshipListResponse,
  RelationshipStatus,
  AddAnalysisInput,
  AddAnalysisResponse,
  AvailableAnalysesResponse,
  GenerateSummaryResponse,
  ProposeStructureResponse,
  RecentAnalysisEntry,
  ReportBlockCreateInput,
  ReportBlockUpdateInput,
  ReportCreateInput,
  ReportDetail,
  ReportListResponse,
  ReportSectionCreateInput,
  ReportSectionUpdateInput,
  ReportSummary,
  ReportUpdateInput,
  RemoveAnalysisResponse,
  ReportDelivery,
  ReportExport,
  ReportRefreshResponse,
  ReportSchedule,
  ReportScheduleInput,
  ReportShareState,
  SharedReportPayload,
  MeResponse,
  WorkspaceEntry,
  WorkspaceListResponse,
  WorkspaceMemberEntry,
  WorkspaceMemberListResponse,
  WorkspaceRole,
} from "@/lib/types";

import { getWorkspaceId } from "@/lib/workspace";

/*
 * API abstraction — the ONLY module that talks to the backend. UI components
 * never call fetch directly.
 *
 * Every request goes to the same-origin Next.js proxy (`/api/backend/*`),
 * which adds the server-only backend API key. No credential is ever inlined
 * into the browser bundle, and the browser never talks to the API host
 * directly.
 */

const API_BASE = "/api/backend";

/** Backend error with a friendly, human-readable message — never a raw code. */
export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }

  /** Copy vetted for the UI; falls back to the backend's safe message. */
  get friendlyMessage(): string {
    return FRIENDLY_MESSAGES[this.code] ?? this.message;
  }
}

const FRIENDLY_MESSAGES: Record<string, string> = {
  NETWORK_ERROR:
    "We couldn't reach the Souly backend. Make sure the API server is running, then try again.",
  AI_NOT_CONFIGURED:
    "Souly's AI engine isn't configured on this server yet, so questions can't be answered right now. Uploading and exploring datasets still works.",
  AI_TIMEOUT: "The analysis took too long and was stopped. Try a narrower question.",
  AI_PROVIDER_ERROR: "The AI provider hit an error. Please try again in a moment.",
  AI_INVALID_RESPONSE:
    "The AI returned something unexpected. Please try rephrasing your question.",
  DATASET_NOT_FOUND: "This dataset doesn't exist anymore. It may have been deleted.",
  DATASET_NOT_READY: "This dataset is still being processed. Try again in a moment.",
  DATASET_DELETE_FAILED: "The dataset couldn't be deleted. Please try again.",
  CONVERSATION_NOT_FOUND: "This conversation doesn't exist anymore.",
  PROFILE_NOT_FOUND: "No profile has been generated for this dataset yet.",
  UNSUPPORTED_FILE_TYPE: "That file type isn't supported. Upload a CSV or Excel file.",
  EMPTY_FILE: "That file is empty.",
  FILE_TOO_LARGE: "That file is too large to upload.",
  INVALID_DATASET: "That file doesn't contain usable tabular data.",
  INVALID_PAGINATION: "That page of data doesn't exist.",
  UNAUTHORIZED:
    "Your session is no longer valid. Sign in again to continue.",
  QUERY_EXECUTION_BLOCKED:
    "The generated query was blocked by safety validation before it could run.",
  QUERY_TIMEOUT: "The query took too long to run. Try narrowing the question.",
  QUERY_EXECUTION_FAILED: "The query couldn't be executed against this dataset.",
  ANALYSIS_NOT_AVAILABLE:
    "This analysis isn't available. It may have been deleted.",
  REQUEST_VALIDATION_FAILED: "The request was invalid. Please try again.",
  INTERNAL_SERVER_ERROR: "Something went wrong on our side. Please try again.",
  // Phase 21: reports.
  REPORT_NOT_FOUND: "This report doesn't exist anymore. It may have been deleted.",
  REPORT_SECTION_NOT_FOUND: "That section doesn't exist anymore. Reload the report to see its current structure.",
  REPORT_BLOCK_NOT_FOUND: "That block doesn't exist anymore. Reload the report to see its current structure.",
  INVALID_REPORT_SOURCE: "A report needs exactly one source: a dataset or a data model.",
  INVALID_BLOCK: "That block isn't valid — check its type and content, then try again.",
  ANALYSIS_NOT_FOUND: "That analysis doesn't exist anymore.",
  ANALYSIS_NOT_VERIFIED: "Only completed analyses can be added to a report.",
  ANALYSIS_SOURCE_MISMATCH: "That analysis belongs to a different source than this report.",
  INVALID_REORDER: "The new order was incomplete or invalid — nothing was changed. Reload and try again.",
  REPORT_EMPTY: "Add verified analyses to this report before generating a summary.",
  REPORT_NO_ANALYSES: "No verified analyses are available for this report's source yet.",
  AI_REPORT_STRUCTURE_UNAVAILABLE:
    "The AI report assistant is unavailable right now. You can still arrange sections manually.",
  // Phase 22: export, share, refresh, delivery.
  REPORT_EXPORT_FAILED: "The export could not be generated. Please try again.",
  PDF_RENDER_FAILED: "PDF generation failed on the server. Please try again.",
  PPTX_RENDER_FAILED: "PowerPoint generation failed on the server. Please try again.",
  SHARE_LINK_NOT_FOUND: "This report link is no longer available.",
  REPORT_REFRESH_FAILED: "The report could not be refreshed. Please try again.",
  EMAIL_DELIVERY_FAILED: "The email could not be delivered right now. Please try again later.",
  SCHEDULE_INVALID: "That schedule isn't valid — check the frequency, time, and recipient.",
  // Phase 25: AI Analyst investigations.
  INVESTIGATION_NOT_FOUND: "This investigation doesn't exist anymore. It may have been deleted.",
  INVESTIGATION_INVALID_STATE: "That action doesn't fit this investigation's current state. Refresh and try again.",
  INVESTIGATION_SOURCE_INVALID: "The investigation's data source isn't available. Pick another dataset or data model.",
  PLAN_TOO_LARGE: "The AI proposed too many steps for one investigation. Try a narrower goal.",
  PLAN_DUPLICATE_STEP: "The AI proposed the same step twice. Ask it to plan again.",
  PLAN_INVALID_DEPENDENCY: "The AI proposed a step order that isn't possible. Ask it to plan again.",
  PLAN_CIRCULAR_DEPENDENCY: "The AI proposed steps that depend on each other in a loop. Ask it to plan again.",
  PLAN_INVALID_FIELD: "The AI referenced fields this source doesn't have. Ask it to plan again.",
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const workspaceId = getWorkspaceId();
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: {
        Accept: "application/json",
        ...(init?.headers as Record<string, string> | undefined),
        ...(workspaceId ? { "X-Workspace-Id": workspaceId } : {}),
      },
    });
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", "Network request failed.");
  }

  if (res.status === 204) return undefined as T;

  let body: unknown = null;
  const raw = await res.text();
  if (raw) {
    try {
      body = JSON.parse(raw);
    } catch {
      // Non-JSON body — handled as a generic error below when not ok.
    }
  }

  if (res.status === 401 && typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent("souly:session-expired"));
  }

  if (!res.ok) {
    const err =
      (body as { error?: { code?: string; message?: string; details?: unknown } } | null)
        ?.error ?? undefined;
    throw new ApiError(
      res.status,
      err?.code ?? `HTTP_${res.status}`,
      err?.message ?? `Request failed with status ${res.status}.`,
      err?.details,
    );
  }

  return body as T;
}

function jsonInit(method: string, payload: unknown): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  };
}

// ---------------------------------------------------------------------------
// Session analysis cache. GET /analysis/{id} is the source of truth; this
// cache only lets the page paint instantly (and keep showing the last copy
// while an offline refresh fails). It is deliberately session-scoped, never
// authoritative.
// ---------------------------------------------------------------------------

const ANALYSIS_CACHE_KEY = "souly.analyses.v1";
const ANALYSIS_CACHE_LIMIT = 25;

function loadAnalysisCache(): Map<string, CachedAnalysis> {
  if (typeof window === "undefined") return new Map();
  try {
    const raw = window.sessionStorage.getItem(ANALYSIS_CACHE_KEY);
    if (!raw) return new Map();
    return new Map(JSON.parse(raw) as [string, AnalysisBrief][]);
  } catch {
    return new Map();
  }
}

function persistAnalysisCache(cache: Map<string, CachedAnalysis>): void {
  if (typeof window === "undefined") return;
  while (cache.size > ANALYSIS_CACHE_LIMIT) {
    cache.delete(cache.keys().next().value as string);
  }
  try {
    window.sessionStorage.setItem(
      ANALYSIS_CACHE_KEY,
      JSON.stringify([...cache.entries()]),
    );
  } catch {
    // Quota exceeded (large results) — the cache is best-effort; drop it.
    window.sessionStorage.removeItem(ANALYSIS_CACHE_KEY);
  }
}

function rememberAnalysis(analysis: AnalysisBrief, datasetId?: string): void {
  const cache = loadAnalysisCache();
  cache.set(analysis.analysis_id, {
    ...analysis,
    dataset_id: datasetId,
  } as CachedAnalysis);
  persistAnalysisCache(cache);
}

export function getCachedAnalysis(id: string): CachedAnalysis | undefined {
  return loadAnalysisCache().get(id);
}

/** Insertion-order entries for "recent analyses" UI (oldest first). */
export function getCachedAnalysisEntries(): {
  analysis_id: string;
  question: string;
}[] {
  return [...loadAnalysisCache().values()].map((a) => ({
    analysis_id: a.analysis_id,
    question: a.question,
  }));
}

export const api = {
  // ------------------------------------------------------ identity/workspaces

  getMe(): Promise<MeResponse> {
    return request<MeResponse>("/auth/me");
  },

  updateProfile(displayName: string): Promise<MeResponse> {
    return request<MeResponse>("/auth/me", jsonInit("PATCH", { display_name: displayName }));
  },

  async listWorkspaces(): Promise<WorkspaceEntry[]> {
    const data = await request<WorkspaceListResponse>("/workspaces");
    return data.workspaces;
  },

  async listWorkspaceMembers(workspaceId: string): Promise<WorkspaceMemberEntry[]> {
    const data = await request<WorkspaceMemberListResponse>(
      `/workspaces/${workspaceId}/members`,
    );
    return data.members;
  },

  updateWorkspaceMember(
    workspaceId: string,
    userId: string,
    role: WorkspaceRole,
  ): Promise<WorkspaceMemberEntry> {
    return request<WorkspaceMemberEntry>(
      `/workspaces/${workspaceId}/members/${userId}`,
      jsonInit("PATCH", { role }),
    );
  },

  // ---------------------------------------------------------------- datasets
  async listDatasets(): Promise<Dataset[]> {
    const data = await request<DatasetListResponse>("/datasets");
    return data.datasets;
  },

  getDataset(id: string): Promise<DatasetDetail> {
    return request<DatasetDetail>(`/datasets/${id}`);
  },

  /** Structured profile view of one dataset (health + columns). */
  getDatasetProfile(id: string): Promise<DatasetProfileResponse> {
    return request<DatasetProfileResponse>(`/datasets/${id}/profile`);
  },

  /** Paginated row preview. limit must be 1–100 (backend-validated). */
  getDatasetPreview(
    id: string,
    limit: number,
    offset: number,
  ): Promise<DatasetPreviewResponse> {
    return request<DatasetPreviewResponse>(
      `/datasets/${id}/preview?limit=${limit}&offset=${offset}`,
    );
  },

  /** Multipart CSV/Excel upload; the backend ingests and profiles it. */
  async uploadDataset(file: File): Promise<DatasetUploadResponse> {
    const form = new FormData();
    form.append("file", file);
    return request<DatasetUploadResponse>("/datasets/upload", {
      method: "POST",
      body: form,
    });
  },

  /** Deletes the dataset and its physical table (204, no body). */
  async deleteDataset(id: string): Promise<void> {
    await request<void>(`/datasets/${id}`, { method: "DELETE" });
  },

  // ---------------------------------------------------------------- analyses
  /**
   * Submits a question and remembers the returned analysis for
   * /analysis/[id]. NOTE: requires the backend's AI engine to be configured;
   * otherwise it fails with AI_NOT_CONFIGURED (503).
   */
  async queryAnalysis(datasetId: string, question: string): Promise<AnalysisResponse> {
    const analysis = await request<AnalysisResponse>(
      "/analysis/query",
      jsonInit("POST", { dataset_id: datasetId, question }),
    );
    rememberAnalysis(analysis, datasetId);
    return analysis;
  },

  /**
   * Loads a persisted analysis from the backend and refreshes the session
   * cache with it. Throws ANALYSIS_NOT_FOUND (404) for a missing record;
   * network/server failures surface as their own ApiError.
   */
  async getAnalysis(id: string): Promise<CachedAnalysis> {
    const response = await request<AnalysisResponse>(`/analysis/${id}`);
    const analysis: CachedAnalysis = {
      analysis_id: response.analysis_id,
      status: response.status,
      question: response.question,
      analysis_type: response.analysis_type,
      sql: response.sql,
      result: response.result,
      visualization: response.visualization,
      insights: response.insights,
      summary: response.summary,
      dataset_id: response.evidence?.dataset_id,
      evidence: response.evidence,
      metadata: response.metadata,
      clarification_question: response.clarification_question,
      error: response.error,
    };
    rememberAnalysis(analysis, analysis.dataset_id);
    return analysis;
  },

  /** Newest-first navigation entries; fields are navigation-only. */
  listRecentAnalyses(limit = 5): Promise<RecentAnalysisEntry[]> {
    return request<RecentAnalysisEntry[]>(`/analyses?limit=${limit}`);
  },

  // ------------------------------------------------------------ conversations
  async listConversations(): Promise<ConversationSummaryResponse[]> {
    return request<ConversationSummaryResponse[]>("/conversations");
  },

  async createConversation(datasetId: string, title?: string): Promise<ConversationResponse> {
    return request<ConversationResponse>(
      "/conversations",
      jsonInit("POST", title ? { dataset_id: datasetId, title } : { dataset_id: datasetId }),
    );
  },

  getConversation(id: string): Promise<ConversationResponse> {
    return request<ConversationResponse>(`/conversations/${id}`);
  },

  /** Renames a conversation (editor role required; title is trimmed server-side). */
  renameConversation(id: string, title: string): Promise<ConversationResponse> {
    return request<ConversationResponse>(`/conversations/${id}`, jsonInit("PATCH", { title }));
  },

  /** Deletes the conversation and its messages; linked analyses remain. */
  async deleteConversation(id: string): Promise<void> {
    await request<void>(`/conversations/${id}`, { method: "DELETE" });
  },

  /**
   * One conversational turn through the verified analysis pipeline. When
   * clarification is needed, `needs_clarification` is true and `analysis` is
   * null — no analysis runs and none is fabricated.
   */
  async postConversationMessage(
    conversationId: string,
    content: string,
    datasetId?: string,
  ): Promise<ConversationMessageTurnResponse> {
    const turn = await request<ConversationMessageTurnResponse>(
      `/conversations/${conversationId}/messages`,
      jsonInit("POST", { content }),
    );
    if (turn.analysis) rememberAnalysis(turn.analysis, datasetId);
    return turn;
  },

  /**
   * Bounded agentic investigation for a complex question. Every step runs the
   * same verified pipeline against the conversation's dataset.
   */
  startInvestigation(conversationId: string, question: string): Promise<AgentResponse> {
    return request<AgentResponse>(
      `/conversations/${conversationId}/investigations`,
      jsonInit("POST", { question }),
    );
  },

  // ------------------------------------------- investigations (AI Analyst) ----
  // Phase 25 workspace: a broad goal → AI plan → user approval → bounded
  // execution of ordinary analyses through the verified pipeline.
  createInvestigation(input: {
    title: string;
    goal: string;
    dataset_id?: string | null;
    data_model_id?: string | null;
  }): Promise<AnalystInvestigationSummary> {
    return request<AnalystInvestigationSummary>("/investigations", jsonInit("POST", input));
  },

  async listInvestigations(): Promise<AnalystInvestigationSummary[]> {
    const r = await request<AnalystInvestigationListResponse>("/investigations");
    return r.investigations;
  },

  getInvestigation(id: string): Promise<AnalystInvestigationDetail> {
    return request<AnalystInvestigationDetail>(`/investigations/${id}`);
  },

  /** AI generates the plan; the backend validates it. Nothing executes yet. */
  generateInvestigationPlan(id: string): Promise<AnalystPlanPreview> {
    return request<AnalystPlanPreview>(`/investigations/${id}/plan`, jsonInit("POST", {}));
  },

  /** User gate: validates the plan is awaiting approval (nothing executes). */
  approveInvestigation(id: string): Promise<AnalystInvestigationSummary> {
    return request<AnalystInvestigationSummary>(
      `/investigations/${id}/approve`,
      jsonInit("POST", {}),
    );
  },

  /**
   * Runs pending steps + bounded adaptive follow-ups + synthesis.
   * Synchronous by design, bounded by the backend's runtime cap.
   */
  runInvestigation(id: string): Promise<AnalystInvestigationDetail> {
    return request<AnalystInvestigationDetail>(
      `/investigations/${id}/run`,
      jsonInit("POST", {}),
    );
  },

  pauseInvestigation(id: string): Promise<AnalystInvestigationSummary> {
    return request<AnalystInvestigationSummary>(
      `/investigations/${id}/pause`,
      jsonInit("POST", {}),
    );
  },

  resumeInvestigation(id: string): Promise<AnalystInvestigationDetail> {
    return request<AnalystInvestigationDetail>(
      `/investigations/${id}/resume`,
      jsonInit("POST", {}),
    );
  },

  async cancelInvestigation(id: string): Promise<void> {
    await request<AnalystInvestigationSummary>(
      `/investigations/${id}/cancel`,
      jsonInit("POST", {}),
    );
  },

  /** A follow-up question becomes one more bounded step in the investigation. */
  followUpInvestigation(id: string, question: string): Promise<AnalystInvestigationDetail> {
    return request<AnalystInvestigationDetail>(
      `/investigations/${id}/follow-up`,
      jsonInit("POST", { question }),
    );
  },

  createReportFromInvestigation(
    id: string,
    title?: string | null,
  ): Promise<CreateReportFromInvestigationResponse> {
    return request<CreateReportFromInvestigationResponse>(
      `/investigations/${id}/create-report`,
      jsonInit("POST", { title: title ?? null }),
    );
  },

  createDashboardFromInvestigation(
    id: string,
    title?: string | null,
  ): Promise<CreateDashboardFromInvestigationResponse> {
    return request<CreateDashboardFromInvestigationResponse>(
      `/investigations/${id}/create-dashboard`,
      jsonInit("POST", { title: title ?? null }),
    );
  },

  // --------------------------------------------------------------- dashboards
  async createDashboard(input: {
    dataset_id: string;
    name: string;
    description?: string | null;
  }): Promise<DashboardDetail> {
    return request<DashboardDetail>("/dashboards", jsonInit("POST", input));
  },

  listDashboards(datasetId?: string): Promise<DashboardListResponse["dashboards"]> {
    const query = datasetId ? `?dataset_id=${datasetId}` : "";
    return request<DashboardListResponse>(`/dashboards${query}`).then((r) => r.dashboards);
  },

  getDashboard(id: string): Promise<DashboardDetail> {
    return request<DashboardDetail>(`/dashboards/${id}`);
  },

  updateDashboard(
    id: string,
    input: { name?: string; description?: string | null },
  ): Promise<DashboardDetail> {
    return request<DashboardDetail>(`/dashboards/${id}`, jsonInit("PATCH", input));
  },

  async deleteDashboard(id: string): Promise<void> {
    await request<void>(`/dashboards/${id}`, { method: "DELETE" });
  },

  addDashboardItem(dashboardId: string, input: DashboardItemCreateInput): Promise<DashboardItemDetail> {
    return request<DashboardItemDetail>(
      `/dashboards/${dashboardId}/items`,
      jsonInit("POST", input),
    );
  },

  async listDashboardItems(dashboardId: string): Promise<DashboardItemDetail[]> {
    return request<DashboardItemDetail[]>(`/dashboards/${dashboardId}/items`);
  },

  updateDashboardItem(
    dashboardId: string,
    itemId: string,
    input: DashboardItemUpdateInput,
  ): Promise<DashboardItemDetail> {
    return request<DashboardItemDetail>(
      `/dashboards/${dashboardId}/items/${itemId}`,
      jsonInit("PATCH", input),
    );
  },

  async removeDashboardItem(dashboardId: string, itemId: string): Promise<void> {
    await request<void>(`/dashboards/${dashboardId}/items/${itemId}`, { method: "DELETE" });
  },

  // -------------------------------------------------------------- data models

  async createDataModel(input: {
    name: string;
    description?: string | null;
    dataset_ids?: string[];
  }): Promise<DataModelDetail> {
    return request<DataModelDetail>("/data-models", jsonInit("POST", input));
  },

  async listDataModels(): Promise<DataModelSummary[]> {
    return request<DataModelListResponse>("/data-models").then((r) => r.data_models);
  },

  getDataModel(id: string): Promise<DataModelDetail> {
    return request<DataModelDetail>(`/data-models/${id}`);
  },

  async updateDataModel(
    id: string,
    input: { name?: string; description?: string | null },
  ): Promise<DataModelDetail> {
    return request<DataModelDetail>(`/data-models/${id}`, jsonInit("PATCH", input));
  },

  async deleteDataModel(id: string): Promise<void> {
    await request<void>(`/data-models/${id}`, { method: "DELETE" });
  },

  async addDataModelTable(modelId: string, datasetId: string): Promise<DataModelTableEntry> {
    return request<DataModelTableEntry>(
      `/data-models/${modelId}/tables`,
      jsonInit("POST", { dataset_id: datasetId }),
    );
  },

  async removeDataModelTable(modelId: string, datasetId: string): Promise<void> {
    await request<void>(`/data-models/${modelId}/tables/${datasetId}`, { method: "DELETE" });
  },

  createRelationship(
    modelId: string,
    input: {
      source_dataset_id: string;
      source_column_name: string;
      target_dataset_id: string;
      target_column_name: string;
      relationship_type?: RelationshipCardinality | null;
      join_type?: JoinType;
    },
  ): Promise<DataRelationshipEntry> {
    return request<DataRelationshipEntry>(
      `/data-models/${modelId}/relationships`,
      jsonInit("POST", input),
    );
  },

  listRelationships(modelId: string): Promise<DataRelationshipEntry[]> {
    return request<RelationshipListResponse>(`/data-models/${modelId}/relationships`).then(
      (r) => r.relationships,
    );
  },

  updateRelationship(
    modelId: string,
    relationshipId: string,
    input: {
      status?: RelationshipStatus;
      relationship_type?: RelationshipCardinality | null;
      join_type?: JoinType | null;
    },
  ): Promise<DataRelationshipEntry> {
    return request<DataRelationshipEntry>(
      `/data-models/${modelId}/relationships/${relationshipId}`,
      jsonInit("PATCH", input),
    );
  },

  async deleteRelationship(modelId: string, relationshipId: string): Promise<void> {
    await request<void>(
      `/data-models/${modelId}/relationships/${relationshipId}`,
      { method: "DELETE" },
    );
  },

  detectRelationships(modelId: string): Promise<DetectionResponse> {
    return request<DetectionResponse>(`/data-models/${modelId}/relationships/detect`, {
      method: "POST",
    });
  },

  getDataModelGraph(modelId: string): Promise<DataModelGraph> {
    return request<DataModelGraph>(`/data-models/${modelId}/graph`);
  },

  // ------------------------------------------------ AI modeling (Phase 23)

  suggestModel(modelId: string): Promise<ModelSuggestionsRunResponse> {
    return request<ModelSuggestionsRunResponse>(
      `/data-models/${modelId}/ai/suggest`,
      { method: "POST" },
    );
  },

  listModelSuggestions(
    modelId: string,
    status?: ModelSuggestionListStatus,
  ): Promise<ModelSuggestionEntry[]> {
    const qs = status ? `?status=${encodeURIComponent(status)}` : "";
    return request<ModelSuggestionListResponse>(
      `/data-models/${modelId}/ai/suggestions${qs}`,
    ).then((r) => r.suggestions);
  },

  acceptModelSuggestion(
    modelId: string,
    suggestionId: string,
  ): Promise<ModelSuggestionEntry> {
    return request<{ suggestion: ModelSuggestionEntry }>(
      `/data-models/${modelId}/ai/suggestions/${suggestionId}/accept`,
      jsonInit("POST", {}),
    ).then((r) => r.suggestion);
  },

  rejectModelSuggestion(
    modelId: string,
    suggestionId: string,
  ): Promise<ModelSuggestionEntry> {
    return request<{ suggestion: ModelSuggestionEntry }>(
      `/data-models/${modelId}/ai/suggestions/${suggestionId}/reject`,
      jsonInit("POST", {}),
    ).then((r) => r.suggestion);
  },

  editModelSuggestion(
    modelId: string,
    suggestionId: string,
    payload: Record<string, unknown>,
  ): Promise<ModelSuggestionEntry> {
    return request<{ suggestion: ModelSuggestionEntry }>(
      `/data-models/${modelId}/ai/suggestions/${suggestionId}`,
      jsonInit("PATCH", { payload }),
    ).then((r) => r.suggestion);
  },

  applyModel(modelId: string): Promise<AppliedModelResponse> {
    return request<AppliedModelResponse>(
      `/data-models/${modelId}/ai/apply`,
      jsonInit("POST", {}),
    );
  },

  previewDerivedDataset(
    modelId: string,
    input: DerivedDatasetRequestInput,
    limit = 50,
  ): Promise<DerivedDatasetPreviewResponse> {
    return request<DerivedDatasetPreviewResponse>(
      `/data-models/${modelId}/derived-datasets/preview?limit=${limit}`,
      jsonInit("POST", input),
    );
  },

  createDerivedDataset(
    modelId: string,
    input: DerivedDatasetRequestInput,
  ): Promise<DerivedDatasetCreateResponse> {
    return request<DerivedDatasetCreateResponse>(
      `/data-models/${modelId}/derived-datasets`,
      jsonInit("POST", input),
    );
  },

  analyzeModel(modelId: string, question: string): Promise<AnalysisResponse> {
    return request<AnalysisResponse>(
      `/data-models/${modelId}/analysis`,
      jsonInit("POST", { question }),
    );
  },

  // ----------------------------------------------------------------- reports

  async listReports(): Promise<ReportSummary[]> {
    return request<ReportListResponse>("/reports").then((r) => r.reports);
  },

  createReport(input: ReportCreateInput): Promise<ReportDetail> {
    return request<ReportDetail>("/reports", jsonInit("POST", input));
  },

  getReport(id: string): Promise<ReportDetail> {
    return request<ReportDetail>(`/reports/${id}`);
  },

  updateReport(id: string, input: ReportUpdateInput): Promise<ReportDetail> {
    return request<ReportDetail>(`/reports/${id}`, jsonInit("PATCH", input));
  },

  async deleteReport(id: string): Promise<void> {
    await request<void>(`/reports/${id}`, { method: "DELETE" });
  },

  duplicateReport(id: string): Promise<ReportDetail> {
    return request<ReportDetail>(`/reports/${id}/duplicate`, { method: "POST" });
  },

  createReportFromDashboard(input: {
    dashboard_id: string;
    name: string;
    description?: string | null;
  }): Promise<ReportDetail> {
    return request<ReportDetail>("/reports/from-dashboard", jsonInit("POST", input));
  },

  addSection(reportId: string, input: ReportSectionCreateInput): Promise<ReportDetail> {
    return request<ReportDetail>(
      `/reports/${reportId}/sections`,
      jsonInit("POST", input),
    );
  },

  updateSection(
    reportId: string,
    sectionId: string,
    input: ReportSectionUpdateInput,
  ): Promise<ReportDetail> {
    return request<ReportDetail>(
      `/reports/${reportId}/sections/${sectionId}`,
      jsonInit("PATCH", input),
    );
  },

  async deleteSection(reportId: string, sectionId: string): Promise<void> {
    await request<void>(`/reports/${reportId}/sections/${sectionId}`, {
      method: "DELETE",
    });
  },

  reorderSections(reportId: string, sectionIds: string[]): Promise<ReportDetail> {
    return request<ReportDetail>(
      `/reports/${reportId}/sections/reorder`,
      jsonInit("POST", { section_ids: sectionIds }),
    );
  },

  /** Adds a block; the backend returns the FULL report detail (1-request refresh). */
  addBlock(reportId: string, input: ReportBlockCreateInput): Promise<ReportDetail> {
    return request<ReportDetail>(
      `/reports/${reportId}/blocks`,
      jsonInit("POST", input),
    );
  },

  updateBlock(
    reportId: string,
    blockId: string,
    input: ReportBlockUpdateInput,
  ): Promise<ReportDetail> {
    return request<ReportDetail>(
      `/reports/${reportId}/blocks/${blockId}`,
      jsonInit("PATCH", input),
    );
  },

  async deleteBlock(reportId: string, blockId: string): Promise<void> {
    await request<void>(`/reports/${reportId}/blocks/${blockId}`, {
      method: "DELETE",
    });
  },

  reorderBlocks(reportId: string, blockIds: string[]): Promise<ReportDetail> {
    return request<ReportDetail>(
      `/reports/${reportId}/blocks/reorder`,
      jsonInit("POST", { block_ids: blockIds }),
    );
  },

  /** Adds an existing verified analysis as a block (returns { block, section_id }). */
  addAnalysisToReport(
    reportId: string,
    input: AddAnalysisInput,
  ): Promise<AddAnalysisResponse> {
    return request<AddAnalysisResponse>(
      `/reports/${reportId}/analyses`,
      jsonInit("POST", input),
    );
  },

  /**
   * Removes every block of the report that references the analysis (the
   * [Remove Block] action). Returns removed=false when nothing referenced it.
   */
  removeAnalysisFromReport(reportId: string, analysisId: string): Promise<RemoveAnalysisResponse> {
    return request<RemoveAnalysisResponse>(
      `/reports/${reportId}/analyses/${analysisId}`,
      { method: "DELETE" },
    );
  },

  /**
   * The report builder's analysis picker: existing completed analyses for the
   * report's source, populated with zero SQL executions.
   */
  listReportAnalyses(reportId: string): Promise<AvailableAnalysesResponse["analyses"]> {
    return request<AvailableAnalysesResponse>(`/reports/${reportId}/analyses`).then(
      (r) => r.analyses,
    );
  },

  /**
   * Generates an executive-summary text block from VERIFIED evidence only.
   * Falls back to the deterministic evidence text when AI is unavailable —
   * it never raises and never ships an unverified number.
   */
  generateReportSummary(
    reportId: string,
    sectionId?: string | null,
  ): Promise<GenerateSummaryResponse> {
    return request<GenerateSummaryResponse>(
      `/reports/${reportId}/generate-summary`,
      jsonInit("POST", sectionId ? { section_id: sectionId } : {}),
    );
  },

  /** AI-proposed section skeleton over the report's existing verified analyses. */
  proposeReportStructure(reportId: string, name: string): Promise<ProposeStructureResponse> {
    return request<ProposeStructureResponse>(
      `/reports/${reportId}/propose-structure`,
      jsonInit("POST", { name }),
    );
  },

  // ------------------------------------------- AI report assistant (Ph. 24)

  /** Freeform assistant request; always returns a SUGGESTION, never applies. */
  aiAnalyzeReport(reportId: string, requestText: string): Promise<ReportAIActionEntry> {
    return request<ReportAIActionEntry>(
      `/reports/${reportId}/ai/analyze`,
      jsonInit("POST", { request: requestText }),
    );
  },

  aiExecutiveSummary(reportId: string): Promise<ReportAIActionEntry> {
    return request<ReportAIActionEntry>(
      `/reports/${reportId}/ai/executive-summary`,
      jsonInit("POST", {}),
    );
  },

  aiConclusion(reportId: string): Promise<ReportAIActionEntry> {
    return request<ReportAIActionEntry>(
      `/reports/${reportId}/ai/conclusion`,
      jsonInit("POST", {}),
    );
  },

  aiRewriteReport(
    reportId: string,
    audience: "executive" | "business" | "technical" | "simple" | "concise",
  ): Promise<ReportAIActionEntry> {
    return request<ReportAIActionEntry>(
      `/reports/${reportId}/ai/rewrite`,
      jsonInit("POST", { audience }),
    );
  },

  aiRestructureReport(reportId: string): Promise<ReportAIActionEntry> {
    return request<ReportAIActionEntry>(
      `/reports/${reportId}/ai/restructure`,
      jsonInit("POST", {}),
    );
  },

  aiMissingAnalysis(reportId: string): Promise<ReportAIActionEntry> {
    return request<ReportAIActionEntry>(
      `/reports/${reportId}/ai/missing-analysis`,
      jsonInit("POST", {}),
    );
  },

  /** Deterministic report check (works without AI; adds AI observations). */
  aiCheckReport(reportId: string): Promise<ReportAIActionEntry> {
    return request<ReportAIActionEntry>(
      `/reports/${reportId}/ai/check`,
      jsonInit("POST", {}),
    );
  },

  listReportAIActions(reportId: string): Promise<ReportAIActionEntry[]> {
    return request<{ actions: ReportAIActionEntry[] }>(
      `/reports/${reportId}/ai/actions`,
    ).then((r) => r.actions);
  },

  applyReportAIAction(reportId: string, actionId: string): Promise<ReportAIApplyResponse> {
    return request<ReportAIApplyResponse>(
      `/reports/${reportId}/ai/actions/${actionId}/apply`,
      jsonInit("POST", {}),
    );
  },

  dismissReportAIAction(reportId: string, actionId: string): Promise<ReportAIActionEntry> {
    return request<ReportAIActionEntry>(
      `/reports/${reportId}/ai/actions/${actionId}/dismiss`,
      jsonInit("POST", {}),
    );
  },

  // ------------------------------------------------- report distribution ----

  /** Renders the report to PDF/PPTX from its CURRENT verified state. */
  exportReport(reportId: string, format: "pdf" | "pptx"): Promise<ReportExport> {
    return request<ReportExport>(
      `/reports/${reportId}/export`,
      jsonInit("POST", { format }),
    );
  },

  listReportExports(reportId: string): Promise<ReportExport[]> {
    return request<{ exports: ReportExport[] }>(`/reports/${reportId}/exports`).then(
      (r) => r.exports,
    );
  },

  /** Download URL for a completed export (browser navigates / anchors to it). */
  reportExportDownloadUrl(reportId: string, exportId: string): string {
    return `${API_BASE}/reports/${reportId}/exports/${exportId}`;
  },

  createReportShare(reportId: string): Promise<ReportShareState> {
    return request<ReportShareState>(
      `/reports/${reportId}/share`,
      jsonInit("POST", { access: "link" }),
    );
  },

  getReportShare(reportId: string): Promise<ReportShareState> {
    return request<ReportShareState>(`/reports/${reportId}/share`);
  },

  revokeReportShare(reportId: string): Promise<ReportShareState> {
    return request<ReportShareState>(`/reports/${reportId}/share`, { method: "DELETE" });
  },

  /**
   * Refreshes the report's analyses through the verified pipeline. Partial
   * failures keep the previous verified results and are reported per analysis.
   */
  refreshReport(reportId: string): Promise<ReportRefreshResponse> {
    return request<ReportRefreshResponse>(`/reports/${reportId}/refresh`, {
      method: "POST",
    });
  },

  createReportSchedule(reportId: string, input: ReportScheduleInput): Promise<ReportSchedule> {
    return request<ReportSchedule>(
      `/reports/${reportId}/schedules`,
      jsonInit("POST", input),
    );
  },

  listReportSchedules(reportId: string): Promise<ReportSchedule[]> {
    return request<{ schedules: ReportSchedule[] }>(`/reports/${reportId}/schedules`).then(
      (r) => r.schedules,
    );
  },

  updateReportSchedule(
    reportId: string,
    scheduleId: string,
    input: Partial<ReportScheduleInput> & { enabled?: boolean },
  ): Promise<ReportSchedule> {
    return request<ReportSchedule>(
      `/reports/${reportId}/schedules/${scheduleId}`,
      jsonInit("PATCH", input),
    );
  },

  async deleteReportSchedule(reportId: string, scheduleId: string): Promise<void> {
    await request<void>(`/reports/${reportId}/schedules/${scheduleId}`, { method: "DELETE" });
  },

  listReportDeliveries(reportId: string): Promise<ReportDelivery[]> {
    return request<{ deliveries: ReportDelivery[] }>(`/reports/${reportId}/deliveries`).then(
      (r) => r.deliveries,
    );
  },

  /** Public share access — no API key required, token IS the credential. */
  getSharedReport(token: string): Promise<SharedReportPayload> {
    return request<SharedReportPayload>(`/shared/reports/${token}`);
  },
};
