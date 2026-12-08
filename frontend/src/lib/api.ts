import type {
  WorkbookInspectResponse,
  WorkbookUploadResponse,
  AgentResponse,
  AnalystInvestigationDetail,
  AnomalyDetectionInput,
  AnomalyDetectionResponse,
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
  DashboardWidgetCreateInput,
  DashboardWidgetPreview,
  DashboardWidgetSpec,
  DashboardWidgetUpdateInput,
  DashboardEditProposal,
  DashboardFilter,
  DashboardTemplateSummary,
  Dataset,
  DatasetDetail,
  DatasetListResponse,
  DatasetPreviewResponse,
  DatasetProfileResponse,
  DatasetSchemaResponse,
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
  ApplyStructureInput,
  ApplyStructureResponse,
  RecentAnalysisEntry,
  HumanEvaluation,
  HumanEvaluationInput,
  HumanEvaluationList,
  HumanEvaluationSummary,
  PendingReviewList,
  ReportBlockCreateInput,
  ReportBlockUpdateInput,
  ReportCreateInput,
  ReportDetail,
  ReportListResponse,
  ReportSectionEntry,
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
  InvalidValueStrategy,
  SchemaAIResponse,
  DatasetSemanticsResponse,
  DatasetOverviewResponse,
  SemanticOverrideInput,
  SchemaColumnInput,
  SchemaValidationResponse,
} from "@/lib/types";

import { clearWorkspaceId, getWorkspaceId } from "@/lib/workspace";
import { GUEST_BOOTSTRAP_HEADER, guestBootstrapKey } from "@/lib/guest-bootstrap";
import { CSRF_HEADER, ensureCsrfToken } from "@/lib/csrf";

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
  CSRF_TOKEN_INVALID: "Your security token expired. Reload the page and try again.",
  AUTH_RATE_LIMITED: "Too many attempts. Wait a moment and try again.",
  ACCOUNT_REQUIRED:
    "That part of Souly needs an account. Your guest work stays available for this browser session.",
  GUEST_SESSION_EXPIRED:
    "Start a new guest session to keep exploring. Guest data is not kept after a session ends.",
  GUEST_SESSION_REQUIRED: "Start a guest session to continue.",
  GUEST_QUOTA_EXCEEDED:
    "You've reached this guest session's hourly limit. Create a free account to keep going.",
  GUEST_DATASET_LIMIT:
    "A guest session can hold 3 datasets. Delete one, or create an account to keep more.",
  GUEST_OPERATION_BUSY:
    "Guest data is being updated. Please retry in a moment.",
  GUEST_TRANSFER_BUSY:
    "This guest work is already being moved. Please retry in a moment.",
  NETWORK_ERROR:
    "We couldn't reach the Souly backend. Make sure the API server is running, then try again.",
  AI_NOT_CONFIGURED:
    "Souly's AI engine isn't configured on this server yet, so questions can't be answered right now. Uploading and exploring datasets still works.",
  AI_TIMEOUT: "The analysis took too long and was stopped. Try a narrower question.",
  AI_PROVIDER_ERROR: "The AI provider hit an error. Please try again in a moment.",
  AI_INVALID_RESPONSE:
    "The AI returned something unexpected. Please try rephrasing your question.",
  // Confirmed in Phase 10E.1: AI rate limit uses the same recovery UX as other
  // provider errors. Kept explicit here so it has a friendly message even when it
  // arrives as a 201 generation_failed error block (not just as a transport error).
  AI_RATE_LIMITED:
    "Souly is rate-limited on the AI provider right now. Please wait a moment and try again.",
  AI_GENERATION_FAILED:
    "Souly couldn't generate a query for this question right now. No query was run. Please try again in a moment.",
  // Phase 10E.1 fix: this code is produced by the backend when a generated query
  // fails the safety validator. Keep wording aligned with the existing safety message.
  SQL_VALIDATION_FAILED:
    "The generated query was blocked by safety validation before it could run, so nothing was queried. Try rephrasing your question.",
  // Specific validation outcomes: the reason a query was blocked changes what
  // the user should do, so each one keeps its own accurate message.
  INVALID_TABLE:
    "The generated query referenced a table outside this dataset, so it was blocked before anything ran.",
  SYSTEM_TABLE_ACCESS:
    "The generated query tried to read a database system table, so it was blocked before anything ran.",
  UNSAFE_JOIN:
    "The generated query joined data in a way that isn't verified for this dataset, so it was blocked before anything ran.",
  REPEATED_TABLE_REFERENCE:
    "The generated query read the same table more than once, which can duplicate rows and distort totals, so it was blocked.",
  NON_READ_ONLY:
    "The generated query tried to change data. Souly only runs read-only analysis, so nothing was run.",
  MULTIPLE_STATEMENTS:
    "The generated query contained more than one statement, so it was blocked before anything ran.",
  DANGEROUS_FUNCTION:
    "The generated query called a database function Souly doesn't allow, so it was blocked before anything ran.",
  QUERY_TOO_LARGE:
    "The generated query would return more rows than allowed, so it was blocked. Try a narrower question.",
  INVALID_COLUMN:
    "The generated query referenced a column that doesn't exist in this dataset, so it was blocked before anything ran.",
  PLAN_CONFORMANCE_FAILED:
    "The generated query left out part of what you asked for (a time period, comparison, or filter), so Souly didn't run it. Try restating what you want to see.",
  AI_RESPONSE_TRUNCATED:
    "The AI's answer was cut off before it finished. Try a narrower question.",
  DATASET_NOT_FOUND: "This dataset doesn't exist anymore. It may have been deleted.",
  DATASET_NOT_READY: "This dataset is still being processed. Try again in a moment.",
  DATASET_DELETE_FAILED: "The dataset couldn't be deleted. Please try again.",
  DATASET_UPDATE_FAILED: "The dataset couldn't be updated. Please try again.",
  INVALID_ANOMALY_METRIC: "Choose a numeric column for anomaly detection.",
  INVALID_ANOMALY_TIME_COLUMN: "Choose a date or datetime column for the time axis.",
  INSUFFICIENT_ANOMALY_HISTORY:
    "There aren't enough time periods in this dataset to compare against a baseline.",
  ANALYSIS_NOT_EXPORTABLE: "Only a completed analysis can be exported.",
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
  WORKSPACE_ACCESS_DENIED:
    "That workspace isn't available to your account anymore. Reload the page to continue in your default workspace.",
  INVALID_RESPONSE:
    "Souly returned an unexpected response. Reload the page and try again.",
  // Phase 25: AI Analyst investigations.
  INVESTIGATION_NOT_FOUND: "This investigation doesn't exist anymore. It may have been deleted.",
  INVESTIGATION_INVALID_STATE: "That action doesn't fit this investigation's current state. Refresh and try again.",
  INVESTIGATION_SOURCE_INVALID: "The investigation's data source isn't available. Pick another dataset or data model.",
  PLAN_TOO_LARGE: "The AI proposed too many steps for one investigation. Try a narrower goal.",
  PLAN_DUPLICATE_STEP: "The AI proposed the same step twice. Ask it to plan again.",
  PLAN_INVALID_DEPENDENCY: "The AI proposed a step order that isn't possible. Ask it to plan again.",
  PLAN_CIRCULAR_DEPENDENCY: "The AI proposed steps that depend on each other in a loop. Ask it to plan again.",
  PLAN_INVALID_FIELD: "The AI referenced fields this source doesn't have. Ask it to plan again.",
  // Schema review.
  SCHEMA_VERSION_CONFLICT:
    "This dataset's schema changed in another tab. Reload the page before saving.",
  SEMANTIC_OVERRIDE_INVALID:
    "Some choices don't fit the columns' stored values. Nothing was saved.",
  SCHEMA_VALIDATION_FAILED:
    "Some values don't fit the chosen types. Review the validation messages and try again.",
  DUPLICATE_COLUMN_NAME: "Two columns have the same name. Give each column a unique name.",
  EMPTY_FINAL_SCHEMA: "Keep at least one column in the final schema.",
  SCHEMA_COLUMN_SET_MISMATCH:
    "The column list is out of date. Reload the page and try again.",
  RAW_SNAPSHOT_UNAVAILABLE:
    "This older dataset has no raw value snapshot, so its schema can't be rebuilt.",
  SCHEMA_SAVE_FAILED:
    "The schema couldn't be applied. The previous dataset was left unchanged.",
};

async function requestBlob(path: string): Promise<Blob> {
  return (await requestFile(path, "text/csv, application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")).blob;
}

/**
 * The server's download name from Content-Disposition: the RFC 5987
 * `filename*` (UTF-8) when present, otherwise the plain `filename`.
 */
export function filenameFromDisposition(header: string | null): string | null {
  if (!header) return null;
  const extended = /filename\*\s*=\s*UTF-8''([^;]+)/i.exec(header);
  if (extended) {
    try {
      return decodeURIComponent(extended[1].trim());
    } catch {
      // Malformed encoding: fall back to the plain name.
    }
  }
  const plain = /filename\s*=\s*"([^"]*)"/i.exec(header) ?? /filename\s*=\s*([^;]+)/i.exec(header);
  const name = plain?.[1]?.trim();
  return name ? name : null;
}

/**
 * Authenticated file download (same workspace header and guest key as every
 * other API call, so it works in any workspace). Errors surface as ApiError
 * instead of the browser saving an error page as the "file".
 */
async function requestFile(path: string, accept: string): Promise<{ blob: Blob; filename: string | null }> {
  const workspaceId = getWorkspaceId();
  const bootstrapKey = guestBootstrapKey();
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      credentials: "same-origin",
      headers: {
        Accept: accept,
        ...(workspaceId ? { "X-Workspace-Id": workspaceId } : {}),
        ...(bootstrapKey ? { [GUEST_BOOTSTRAP_HEADER]: bootstrapKey } : {}),
      },
    });
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", "Network request failed.");
  }
  if (!res.ok) {
    let body: unknown = null;
    try {
      body = await res.json();
    } catch {
      // Keep the generic message when the body is not JSON.
    }
    const err = (body as { error?: { code?: string; message?: string; details?: unknown } } | null)?.error;
    throw new ApiError(
      res.status,
      err?.code ?? `HTTP_${res.status}`,
      err?.message ?? `Request failed with status ${res.status}.`,
      err?.details,
    );
  }
  return { blob: await res.blob(), filename: filenameFromDisposition(res.headers.get("content-disposition")) };
}

async function request<T>(
  path: string,
  init?: RequestInit,
  allowWorkspaceRetry = true,
): Promise<T> {
  const workspaceId = getWorkspaceId();
  const bootstrapKey = guestBootstrapKey();
  const method = (init?.method ?? "GET").toUpperCase();
  // Cookie-authenticated mutations carry the double-submit CSRF token.
  const csrf = method === "GET" || method === "HEAD" ? "" : await ensureCsrfToken();
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...init,
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        ...(init?.headers as Record<string, string> | undefined),
        ...(workspaceId ? { "X-Workspace-Id": workspaceId } : {}),
        ...(bootstrapKey ? { [GUEST_BOOTSTRAP_HEADER]: bootstrapKey } : {}),
        ...(csrf ? { [CSRF_HEADER]: csrf } : {}),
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

  // A guest session that ended is not a failed sign-in: routing that visitor
  // to the login screen hides the "start a new guest session" offer. Let the
  // guest surface handle its own expiry instead.
  const guestAuthCode = (body as { error?: { code?: string } } | null)?.error?.code;
  const isGuestAuthError =
    guestAuthCode === "GUEST_SESSION_EXPIRED" || guestAuthCode === "GUEST_SESSION_REQUIRED";
  if (res.status === 401 && typeof window !== "undefined" && !isGuestAuthError) {
    window.dispatchEvent(new CustomEvent("souly:session-expired"));
  }

  if (!res.ok) {
    const err =
      (body as { error?: { code?: string; message?: string; details?: unknown } } | null)
        ?.error ?? undefined;

    // The selected workspace is a 30-day cookie, so it can outlive membership
    // or a sign-in as another account. When the backend rejects that selection
    // every request fails — including /auth/me, which the workspace switcher
    // needs — leaving dataset loading permanently broken. Drop the stale
    // preference once and retry against the account's default workspace;
    // authorization is still enforced server-side on the retry.
    if (err?.code === "WORKSPACE_ACCESS_DENIED" && workspaceId && allowWorkspaceRetry) {
      clearWorkspaceId();
      return request<T>(path, init, false);
    }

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

// Directed lookup used by analysis pages so failed-state error text always
// comes from the same friendly-message table the transport layer uses.
export const FRIENDLY_ANALYSIS_ERRORS: Readonly<Record<string, string>> = FRIENDLY_MESSAGES;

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
    // Never hand `undefined` to the page: that would leave its loading state
    // (datasets === null) on screen forever after a contract drift.
    if (!data || !Array.isArray(data.datasets)) {
      throw new ApiError(
        502,
        "INVALID_RESPONSE",
        "The datasets response was not valid.",
      );
    }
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

  /** Server-side table search and sorting; identifiers are validated server-side. */
  getDatasetGrid(
    id: string,
    input: {
      limit: number;
      offset: number;
      search?: string;
      sortBy?: string;
      sortDir?: "asc" | "desc";
    },
  ): Promise<DatasetPreviewResponse> {
    return request<DatasetPreviewResponse>(`/datasets/${id}/grid`, {
      ...jsonInit("POST", {
        limit: input.limit,
        offset: input.offset,
        search: input.search || null,
        sort_by: input.sortBy || null,
        sort_dir: input.sortDir ?? "asc",
      }),
    });
  },

  /**
   * Multipart CSV/Excel upload. With background=true the request returns as
   * soon as the file is staged; the schema page polls processing progress.
   */
  async uploadDataset(file: File, background = false): Promise<DatasetUploadResponse> {
    const form = new FormData();
    form.append("file", file);
    return request<DatasetUploadResponse>(
      `/datasets/upload${background ? "?background=true" : ""}`,
      { method: "POST", body: form },
    );
  },

  /** Read-only worksheet metadata for a workbook, so the UI can offer a selection. */
  inspectDatasetWorkbook(file: File): Promise<WorkbookInspectResponse> {
    const form = new FormData();
    form.append("file", file);
    return request<WorkbookInspectResponse>("/datasets/inspect", { method: "POST", body: form });
  },

  /**
   * Imports each selected worksheet as its own dataset. Synchronous by design:
   * the response already carries every ready dataset and per-sheet error.
   */
  uploadWorkbook(file: File, sheets: string[]): Promise<WorkbookUploadResponse> {
    const form = new FormData();
    form.append("file", file);
    for (const sheet of sheets) form.append("sheets", sheet);
    return request<WorkbookUploadResponse>("/datasets/upload/workbook", {
      method: "POST",
      body: form,
    });
  },

  /** Detected, AI-suggested and final schema for manual review. */
  getDatasetSchema(id: string): Promise<DatasetSchemaResponse> {
    return request<DatasetSchemaResponse>(`/datasets/${id}/schema`);
  },

  validateDatasetSchema(
    id: string,
    columns: SchemaColumnInput[],
    strategy: InvalidValueStrategy,
  ): Promise<SchemaValidationResponse> {
    return request<SchemaValidationResponse>(
      `/datasets/${id}/schema/validate`,
      jsonInit("POST", { columns, invalid_value_strategy: strategy }),
    );
  },

  /** Validates and rebuilds the final table from the retained raw snapshot. */
  saveDatasetSchema(
    id: string,
    columns: SchemaColumnInput[],
    strategy: InvalidValueStrategy,
    expectedVersion: number,
  ): Promise<DatasetSchemaResponse> {
    return request<DatasetSchemaResponse>(`/datasets/${id}/schema`, {
      ...jsonInit("PUT", {
        columns,
        invalid_value_strategy: strategy,
        expected_version: expectedVersion,
      }),
    });
  },

  /** Schema-adaptive dashboard: KPIs, quality, slicers, charts, evidence insights. */
  getDatasetOverview(id: string, filters: DashboardFilter[] = []): Promise<DatasetOverviewResponse> {
    const query = filters.length ? `?filters=${encodeURIComponent(JSON.stringify(filters))}` : "";
    return request<DatasetOverviewResponse>(`/datasets/${id}/overview${query}`);
  },

  /** What each column means: rules, optional calibrated AI, user overrides. */
  getDatasetSemantics(id: string): Promise<DatasetSemanticsResponse> {
    return request<DatasetSemanticsResponse>(`/datasets/${id}/semantics`);
  },

  /** Advisory AI review; degrades to rule-based detection when AI is unavailable. */
  classifyDatasetSemantics(id: string): Promise<DatasetSemanticsResponse> {
    return request<DatasetSemanticsResponse>(`/datasets/${id}/semantics/ai`, { method: "POST" });
  },

  /** Saves user overrides (authoritative); null clears a field back to detection. */
  saveDatasetSemantics(id: string, columns: SemanticOverrideInput[]): Promise<DatasetSemanticsResponse> {
    return request<DatasetSemanticsResponse>(`/datasets/${id}/semantics`, jsonInit("PUT", { columns }));
  },

  /** Advisory AI suggestions; never changes final types. */
  suggestDatasetSchema(id: string): Promise<SchemaAIResponse> {
    return request<SchemaAIResponse>(`/datasets/${id}/schema/ai-suggest`, {
      method: "POST",
    });
  },

  /** Renames the display label only; the physical table is unchanged. */
  renameDataset(id: string, name: string): Promise<DatasetDetail> {
    return request<DatasetDetail>(`/datasets/${id}`, jsonInit("PATCH", { name }));
  },

  /** Deterministic statistical deviations; no AI call and no data mutation. */
  detectAnomalies(
    id: string,
    input: AnomalyDetectionInput,
  ): Promise<AnomalyDetectionResponse> {
    return request<AnomalyDetectionResponse>(
      `/datasets/${id}/anomalies`,
      jsonInit("POST", input),
    );
  },

  /** Downloads the persisted verified result without re-running SQL. */
  async downloadAnalysisExport(
    id: string,
    format: "csv" | "xlsx",
  ): Promise<Blob> {
    const workspaceId = getWorkspaceId();
    let res: Response;
    try {
      res = await fetch(`${API_BASE}/analysis/${id}/export?format=${format}`, {
        headers: workspaceId ? { "X-Workspace-Id": workspaceId } : undefined,
      });
    } catch {
      throw new ApiError(0, "NETWORK_ERROR", "Network request failed.");
    }
    if (!res.ok) {
      let body: { error?: { code?: string; message?: string } } | null = null;
      try {
        body = await res.json();
      } catch {
        // Fall through to a generic error.
      }
      const err = body?.error;
      throw new ApiError(
        res.status,
        err?.code ?? `HTTP_${res.status}`,
        err?.message ?? `Request failed with status ${res.status}.`,
      );
    }
    return res.blob();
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
      dataset_name: response.evidence?.dataset_name ?? null,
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

  // ------------------------------------------------------- human evaluations
  /** Submit one human review. `submission_token` makes a retry idempotent. */
  submitEvaluation(
    analysisId: string,
    input: HumanEvaluationInput,
  ): Promise<HumanEvaluation> {
    return request<HumanEvaluation>(
      `/analysis/${analysisId}/evaluations`,
      jsonInit("POST", input),
    );
  },

  /** Every review stored for one analysis, newest first. */
  listAnalysisEvaluations(analysisId: string): Promise<HumanEvaluationList> {
    return request<HumanEvaluationList>(`/analysis/${analysisId}/evaluations`);
  },

  /** Workspace review library (optionally only the caller's own). */
  listEvaluations(params?: {
    mine?: boolean;
    correctness?: string;
    limit?: number;
    offset?: number;
  }): Promise<HumanEvaluationList> {
    const query = new URLSearchParams();
    if (params?.mine) query.set("mine", "true");
    if (params?.correctness) query.set("correctness", params.correctness);
    if (params?.limit) query.set("limit", String(params.limit));
    if (params?.offset) query.set("offset", String(params.offset));
    const suffix = query.toString();
    return request<HumanEvaluationList>(`/evaluations${suffix ? `?${suffix}` : ""}`);
  },

  /** Completed workspace analyses this reviewer has not evaluated yet. */
  listPendingReviews(limit = 20): Promise<PendingReviewList> {
    return request<PendingReviewList>(`/evaluations/pending?limit=${limit}`);
  },

  /** Workspace review aggregates (counts, mean rating, coverage). */
  evaluationSummary(): Promise<HumanEvaluationSummary> {
    return request<HumanEvaluationSummary>("/evaluations/summary");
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
    filters?: DashboardFilter[];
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
    input: { name?: string; description?: string | null; filters?: DashboardFilter[] },
  ): Promise<DashboardDetail> {
    return request<DashboardDetail>(`/dashboards/${id}`, jsonInit("PATCH", input));
  },

  refreshDashboard(id: string): Promise<DashboardDetail> {
    return request<DashboardDetail>(`/dashboards/${id}/refresh`, { method: "POST" });
  },

  exportDashboard(id: string, format: "csv" | "xlsx"): Promise<Blob> {
    return requestBlob(`/dashboards/${id}/export?format=${format}`);
  },

  createDashboardWidget(
    dashboardId: string,
    input: DashboardWidgetCreateInput,
  ): Promise<DashboardItemDetail> {
    return request<DashboardItemDetail>(
      `/dashboards/${dashboardId}/widgets`,
      jsonInit("POST", input),
    );
  },

  updateDashboardWidget(
    dashboardId: string,
    itemId: string,
    input: DashboardWidgetUpdateInput,
  ): Promise<DashboardItemDetail> {
    return request<DashboardItemDetail>(
      `/dashboards/${dashboardId}/widgets/${itemId}`,
      jsonInit("PATCH", input),
    );
  },

  /** Explore: execute a widget spec through validation without persisting it. */
  previewDashboardWidget(
    datasetId: string,
    widget: DashboardWidgetSpec,
    filters: DashboardFilter[] = [],
  ): Promise<DashboardWidgetPreview> {
    return request<DashboardWidgetPreview>(
      "/dashboards/preview-widget",
      jsonInit("POST", { dataset_id: datasetId, widget, filters }),
    );
  },

  async removeDashboardWidget(dashboardId: string, itemId: string): Promise<void> {
    await request<void>(`/dashboards/${dashboardId}/widgets/${itemId}`, { method: "DELETE" });
  },

  listDashboardTemplates(datasetId: string): Promise<DashboardTemplateSummary[]> {
    return request<DashboardTemplateSummary[]>(`/dashboards/templates?dataset_id=${datasetId}`);
  },

  createDashboardFromTemplate(input: {
    dataset_id: string;
    template_id: string;
    name?: string | null;
  }): Promise<DashboardDetail> {
    return request<DashboardDetail>("/dashboards/from-template", jsonInit("POST", input));
  },

  generateDashboard(input: {
    dataset_id: string;
    prompt: string;
    name?: string | null;
  }): Promise<DashboardDetail> {
    return request<DashboardDetail>("/dashboards/ai", jsonInit("POST", input));
  },

  generateDashboardInto(id: string, prompt: string): Promise<DashboardDetail> {
    return request<DashboardDetail>(
      `/dashboards/${id}/ai/generate`,
      jsonInit("POST", { prompt }),
    );
  },

  proposeDashboardEdit(id: string, prompt: string): Promise<DashboardEditProposal> {
    return request<DashboardEditProposal>(
      `/dashboards/${id}/ai/edit`,
      jsonInit("POST", { prompt }),
    );
  },

  applyDashboardEdit(id: string, proposal: DashboardEditProposal): Promise<DashboardDetail> {
    return request<DashboardDetail>(
      `/dashboards/${id}/ai/apply`,
      jsonInit("POST", proposal),
    );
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

  addSection(reportId: string, input: ReportSectionCreateInput): Promise<ReportSectionEntry> {
    return request<ReportSectionEntry>(
      `/reports/${reportId}/sections`,
      jsonInit("POST", input),
    );
  },

  updateSection(
    reportId: string,
    sectionId: string,
    input: ReportSectionUpdateInput,
  ): Promise<ReportSectionEntry> {
    return request<ReportSectionEntry>(
      `/reports/${reportId}/sections/${sectionId}`,
      jsonInit("PATCH", input),
    );
  },

  async deleteSection(reportId: string, sectionId: string): Promise<void> {
    await request<void>(`/reports/${reportId}/sections/${sectionId}`, {
      method: "DELETE",
    });
  },

  reorderSections(reportId: string, sectionIds: string[]): Promise<ReportSectionEntry[]> {
    return request<ReportSectionEntry[]>(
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
  /** Creates every section and analysis block of a structure in ONE transaction. */
  applyReportStructure(reportId: string, input: ApplyStructureInput): Promise<ApplyStructureResponse> {
    return request<ApplyStructureResponse>(
      `/reports/${reportId}/apply-structure`,
      jsonInit("POST", input),
    );
  },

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

  /** The stored export file and the server's download name for it. */
  downloadReportExport(reportId: string, exportId: string): Promise<{ blob: Blob; filename: string | null }> {
    return requestFile(
      `/reports/${reportId}/exports/${exportId}`,
      "application/pdf, application/vnd.openxmlformats-officedocument.presentationml.presentation",
    );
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

  // ------------------------------------------------------- guest access ----

  guestConfig(): Promise<GuestConfig> {
    return request<GuestConfig>(`/guest/config`);
  },

  /** Continues this browser's live guest session, or starts a fresh one. */
  startGuestSession(): Promise<GuestSessionInfo> {
    return request<GuestSessionInfo>(`/guest/session`, jsonInit("POST", {}));
  },

  getGuestSession(): Promise<GuestSessionInfo> {
    return request<GuestSessionInfo>(`/guest/session`);
  },

  async endGuestSession(): Promise<void> {
    await request<void>(`/guest/session`, { method: "DELETE" });
  },

  /** Requires a signed-in user: what would move, before anything moves. */
  guestTransferPreview(): Promise<GuestTransferPreview> {
    return request<GuestTransferPreview>(`/guest/transfer-preview`);
  },

  /** Only ever called after explicit confirmation in the transfer dialog. */
  transferGuestWork(idempotencyKey: string): Promise<GuestTransferResult> {
    return request<GuestTransferResult>(
      `/guest/transfer`,
      jsonInit("POST", { idempotency_key: idempotencyKey }),
    );
  },

  async declineGuestTransfer(): Promise<void> {
    await request<void>(`/guest/transfer/decline`, { method: "POST" });
  },
};

export interface GuestConfig {
  enabled: boolean;
  idle_minutes: number;
  absolute_hours: number;
}

export interface GuestLimits {
  datasets_used: number;
  datasets_limit: number;
  uploads_used: number;
  uploads_limit: number;
  analyses_used: number;
  analyses_limit: number;
  idle_expires_at: string;
  expires_at: string;
  idle_minutes: number;
  absolute_hours: number;
}

export interface GuestSessionInfo {
  active: boolean;
  expires_at: string;
  idle_expires_at: string;
  state: string;
  limits: GuestLimits;
}

export interface GuestTransferPreview {
  dataset_count: number;
  conversation_count: number;
  analysis_count: number;
  dataset_names: string[];
  state: string;
  transferable: boolean;
}

export interface GuestTransferResult {
  transfer_id: string;
  status: string;
  dataset_count: number;
  conversation_count: number;
  idempotent_replay: boolean;
}
