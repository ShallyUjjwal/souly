import { beforeEach, describe, expect, it, vi } from "vitest";

const fetchMock = vi.fn();

function jsonResponse(status: number, body: unknown) {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: () => Promise.resolve(JSON.stringify(body)),
  };
}

function turnResponse(i: number) {
  return jsonResponse(201, {
    message: { id: `m${i}`, role: "user", content: "x", analysis_id: null, created_at: "" },
    assistant_message: { id: `a${i}`, role: "assistant", content: "y", analysis_id: `an-turn-${i}`, created_at: "" },
    analysis: {
      analysis_id: `an-turn-${i}`,
      question: `Q${i}`,
      status: "completed",
      analysis_type: null,
      sql: null,
      result: null,
      visualization: null,
      insights: null,
      summary: null,
    },
    needs_clarification: false,
  });
}

function analysisResponse(overrides: Record<string, unknown> = {}) {
  return {
    analysis_id: "an-1",
    status: "completed",
    question: "Q?",
    analysis_type: "kpi",
    confidence: 0.9,
    plan: null,
    sql: { query: "SELECT 1", validated: true },
    result: {
      columns: [{ name: "total", type: "numeric" }],
      rows: [{ total: "5" }],
      row_count: 1,
      truncated: false,
    },
    summary: null,
    visualization: null,
    insights: null,
    evidence: {
      source: "dataset",
      dataset_id: "ds-1",
      analysis_id: "an-1",
      validated_sql: true,
      executed: true,
    },
    metadata: {
      row_count: 1,
      column_count: 1,
      execution_time_ms: 3,
      truncated: false,
      quality: "complete",
      warnings: [],
    },
    clarification_question: null,
    error: null,
    ...overrides,
  };
}

const CSRF = "c".repeat(64);

// Each test loads a fresh module instance after stubbing the environment.
async function loadApi() {
  return import("@/lib/api");
}

beforeEach(() => {
  vi.resetModules();
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
  window.sessionStorage.clear();
  document.cookie = "souly_workspace_id=; Path=/; Max-Age=0";
  // The middleware issues this double-submit cookie on every page load.
  document.cookie = `souly_csrf=${CSRF}; Path=/`;
});

describe("api transport", () => {
  it("uses the same-origin backend proxy and never sends a key", async () => {
    vi.stubEnv("NEXT_PUBLIC_API_KEY", "must-not-be-used");
    vi.stubEnv("NEXT_PUBLIC_API_URL", "https://api.example.com");
    fetchMock.mockResolvedValue(jsonResponse(200, { datasets: [] }));
    const { api } = await loadApi();

    await api.listDatasets();

    const call = fetchMock.mock.calls[0];
    expect(call[0]).toBe("/api/backend/datasets");
    expect(call[1].headers).not.toHaveProperty("X-API-Key");
  });

  it("attaches the selected workspace cookie to API requests", async () => {
    document.cookie =
      "souly_workspace_id=b0000000-0000-4000-8000-000000000002; Path=/";
    fetchMock.mockResolvedValue(jsonResponse(200, { datasets: [] }));
    const { api } = await loadApi();

    await api.listDatasets();

    expect(fetchMock.mock.calls[0][1].headers["X-Workspace-Id"]).toBe(
      "b0000000-0000-4000-8000-000000000002",
    );
  });

  it("sends one stable guest bootstrap key for concurrent first-page requests", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { datasets: [] }));
    const { api } = await loadApi();

    await Promise.all([api.listDatasets(), api.listDatasets()]);

    const first = fetchMock.mock.calls[0][1].headers["x-souly-guest-bootstrap"];
    const second = fetchMock.mock.calls[1][1].headers["x-souly-guest-bootstrap"];
    expect(first).toEqual(expect.any(String));
    expect(second).toBe(first);
  });

  it("loads the authenticated profile from the auth endpoint", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(200, { authenticated: true, email: "user@example.com", workspaces: [] }),
    );
    const { api } = await loadApi();

    const me = await api.getMe();

    expect(fetchMock.mock.calls[0][0]).toBe("/api/backend/auth/me");
    expect(me.authenticated).toBe(true);
  });
});

describe("api error handling", () => {
  it("parses the backend error envelope into a friendly ApiError", async () => {
    const { api, ApiError } = await loadApi();
    fetchMock.mockResolvedValue(
      jsonResponse(404, {
        error: { code: "DATASET_NOT_FOUND", message: "The requested dataset does not exist." },
      }),
    );

    const err = await api.getDataset("nope").catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(404);
    expect(err.code).toBe("DATASET_NOT_FOUND");
    expect(err.friendlyMessage).toMatch(/deleted/i);
  });

  it("maps AI_NOT_CONFIGURED to a friendly message instead of the raw one", async () => {
    const { api } = await loadApi();
    fetchMock.mockResolvedValue(
      jsonResponse(503, {
        error: { code: "AI_NOT_CONFIGURED", message: "internal detail" },
      }),
    );

    const err = await api
      .queryAnalysis("ds-1", "What is total revenue?")
      .catch((e) => e);
    expect(err.status).toBe(503);
    expect(err.friendlyMessage).toMatch(/AI engine isn't configured/i);
    expect(err.friendlyMessage).not.toContain("internal detail");
  });

  it("synthesizes an error for non-JSON failure bodies", async () => {
    const { api } = await loadApi();
    fetchMock.mockResolvedValue({
      ok: false,
      status: 502,
      text: () => Promise.resolve("<html>Bad Gateway</html>"),
    });

    const err = await api.listDatasets().catch((e) => e);
    expect(err.code).toBe("HTTP_502");
    expect(err.message).toMatch(/status 502/);
  });

  it("maps fetch rejections to NETWORK_ERROR", async () => {
    const { api } = await loadApi();
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));

    const err = await api.listDatasets().catch((e) => e);
    expect(err.code).toBe("NETWORK_ERROR");
    expect(err.status).toBe(0);
  });

  it("returns undefined for 204 responses", async () => {
    const { api } = await loadApi();
    fetchMock.mockResolvedValue({ ok: true, status: 204, text: () => Promise.resolve("") });
    await expect(api.deleteDataset("ds-1")).resolves.toBeUndefined();
  });

  it("clears a stale workspace selection and retries once without it", async () => {
    document.cookie =
      "souly_workspace_id=b0000000-0000-4000-8000-0000000000ff; Path=/";
    const { api } = await loadApi();
    fetchMock
      .mockResolvedValueOnce(
        jsonResponse(403, {
          error: {
            code: "WORKSPACE_ACCESS_DENIED",
            message: "You do not have access to that workspace.",
          },
        }),
      )
      .mockResolvedValueOnce(jsonResponse(200, { datasets: [] }));

    await expect(api.listDatasets()).resolves.toEqual([]);

    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(fetchMock.mock.calls[0][1].headers["X-Workspace-Id"]).toBe(
      "b0000000-0000-4000-8000-0000000000ff",
    );
    expect(fetchMock.mock.calls[1][1].headers).not.toHaveProperty("X-Workspace-Id");
    expect(document.cookie).not.toContain("b0000000-0000-4000-8000-0000000000ff");
  });

  it("does not retry a workspace denial when no workspace was selected", async () => {
    const { api } = await loadApi();
    fetchMock.mockResolvedValue(
      jsonResponse(403, {
        error: {
          code: "WORKSPACE_ACCESS_DENIED",
          message: "You do not have access to that workspace.",
        },
      }),
    );

    const err = await api.listDatasets().catch((e) => e);

    expect(err.code).toBe("WORKSPACE_ACCESS_DENIED");
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("rejects a malformed dataset list instead of returning undefined", async () => {
    const { api } = await loadApi();
    fetchMock.mockResolvedValue(jsonResponse(200, { items: [] }));

    const err = await api.listDatasets().catch((e) => e);

    expect(err.code).toBe("INVALID_RESPONSE");
    expect(err.friendlyMessage).toMatch(/unexpected response/i);
  });
});

describe("analysis session cache", () => {
  it("remembers analyses returned by queryAnalysis", async () => {
    const { api, getCachedAnalysis } = await loadApi();
    fetchMock.mockResolvedValue(
      jsonResponse(201, { analysis_id: "an-1", question: "Q?", status: "completed" }),
    );

    await api.queryAnalysis("ds-1", "Q?");
    expect(getCachedAnalysis("an-1")?.question).toBe("Q?");
    expect(getCachedAnalysis("an-1")?.dataset_id).toBe("ds-1");
  });

  it("getAnalysis loads a persisted analysis and refreshes the session cache", async () => {
    const { api, getCachedAnalysis } = await loadApi();
    fetchMock.mockResolvedValue(jsonResponse(200, analysisResponse()));

    const analysis = await api.getAnalysis("an-1");

    expect(fetchMock.mock.calls[0][0]).toBe("/api/backend/analysis/an-1");
    expect(analysis.status).toBe("completed");
    expect(analysis.result?.rows[0].total).toBe("5");
    expect(getCachedAnalysis("an-1")?.dataset_id).toBe("ds-1");
  });

  it("maps the evidence dataset name onto the cached analysis", async () => {
    const { api } = await loadApi();
    fetchMock.mockResolvedValue(
      jsonResponse(
        200,
        analysisResponse({
          evidence: {
            source: "dataset",
            dataset_id: "ds-1",
            dataset_name: "Sales",
            analysis_id: "an-1",
            validated_sql: true,
            executed: true,
          },
        }),
      ),
    );

    const analysis = await api.getAnalysis("an-1");

    expect(analysis.dataset_name).toBe("Sales");
  });

  it("propagates ANALYSIS_NOT_FOUND from the backend", async () => {
    const { api, ApiError } = await loadApi();
    fetchMock.mockResolvedValue(
      jsonResponse(404, {
        error: {
          code: "ANALYSIS_NOT_FOUND",
          message: "The requested analysis does not exist.",
        },
      }),
    );

    const err = await api.getAnalysis("missing").catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(404);
    expect(err.code).toBe("ANALYSIS_NOT_FOUND");
    expect(err.friendlyMessage).toMatch(/doesn't exist/i);
  });

  it("listRecentAnalyses requests the bounded navigation endpoint", async () => {
    const { api } = await loadApi();
    fetchMock.mockResolvedValue(
      jsonResponse(200, [
        { analysis_id: "an-1", question: "Q?", created_at: "2026-01-01T00:00:00Z" },
      ]),
    );

    const entries = await api.listRecentAnalyses(5);

    expect(fetchMock.mock.calls[0][0]).toBe("/api/backend/analyses?limit=5");
    expect(entries).toHaveLength(1);
  });

  it("caches conversation-turn analyses and enforces the cache limit", async () => {
    const { api, getCachedAnalysis } = await loadApi();
    // One fetch per turn (the page, not the API method, refreshes history).
    for (let i = 0; i < 27; i++) {
      fetchMock.mockImplementationOnce(() => turnResponse(i));
      await api.postConversationMessage("c1", "x", "ds-1");
    }

    expect(getCachedAnalysis("an-turn-0")).toBeUndefined(); // evicted (oldest)
    expect(getCachedAnalysis("an-turn-26")).toBeDefined(); // newest kept
  });

  it("drops the whole cache when storage quota is exceeded", async () => {
    const { api, getCachedAnalysis } = await loadApi();
    fetchMock.mockResolvedValue(
      jsonResponse(201, { analysis_id: "an-q", question: "Q", status: "completed" }),
    );
    const setSpy = vi
      .spyOn(Storage.prototype, "setItem")
      .mockImplementation(() => {
        throw new DOMException("quota", "QuotaExceededError");
      });

    await api.queryAnalysis("ds-1", "Q");
    expect(getCachedAnalysis("an-q")).toBeUndefined();
    setSpy.mockRestore();
  });
});

describe("csrf protection", () => {
  it("sends the double-submit token on mutations but not on reads", async () => {
    const { api } = await loadApi();
    fetchMock.mockResolvedValue(jsonResponse(200, { id: "ds-1", name: "Q1" }));
    await api.renameDataset("ds-1", "Q1");
    expect(fetchMock.mock.calls[0][1].headers["x-csrf-token"]).toBe(CSRF);

    fetchMock.mockResolvedValue(jsonResponse(200, { datasets: [] }));
    await api.listDatasets();
    expect(fetchMock.mock.calls[1][1].headers).not.toHaveProperty("x-csrf-token");
  });

  it("asks the server for a token before the first mutation when none exists", async () => {
    document.cookie = "souly_csrf=; Path=/; Max-Age=0";
    const { api } = await loadApi();
    fetchMock.mockImplementation(async (url: string) => {
      if (url === "/api/auth/csrf") {
        document.cookie = `souly_csrf=${"d".repeat(64)}; Path=/`;
        return new Response(null, { status: 204 });
      }
      return jsonResponse(200, { id: "ds-1", name: "Q1" });
    });
    await api.renameDataset("ds-1", "Q1");
    expect(fetchMock.mock.calls[0][0]).toBe("/api/auth/csrf");
    expect(fetchMock.mock.calls[1][1].headers["x-csrf-token"]).toBe("d".repeat(64));
  });
});

describe("request shapes", () => {
  it("POST /analysis/query sends the backend's exact contract", async () => {
    const { api } = await loadApi();
    fetchMock.mockResolvedValue(jsonResponse(201, { analysis_id: "x" }));
    await api.queryAnalysis("ds-9", "How many?");
    const [, init] = fetchMock.mock.calls[0];
    expect(init.method).toBe("POST");
    expect(init.headers["Content-Type"]).toBe("application/json");
    expect(JSON.parse(init.body)).toEqual({ dataset_id: "ds-9", question: "How many?" });
  });

  it("renameDataset PATCHes only the display name", async () => {
    const { api } = await loadApi();
    fetchMock.mockResolvedValue(jsonResponse(200, { id: "ds-1", name: "Q1 Revenue" }));
    await api.renameDataset("ds-1", "Q1 Revenue");
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/backend/datasets/ds-1");
    expect(init.method).toBe("PATCH");
    expect(init.headers["Content-Type"]).toBe("application/json");
    expect(JSON.parse(init.body)).toEqual({ name: "Q1 Revenue" });
  });

  it("detectAnomalies posts the selected metric and time column", async () => {
    const { api } = await loadApi();
    fetchMock.mockResolvedValue(
      jsonResponse(200, { anomalies: [], limitations: [] }),
    );
    await api.detectAnomalies("ds-1", {
      metric: "revenue",
      time_column: "month",
      granularity: "month",
      method: "iqr",
    });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/backend/datasets/ds-1/anomalies");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({
      metric: "revenue",
      time_column: "month",
      granularity: "month",
      method: "iqr",
    });
  });

  it("uploadDataset sends multipart form-data with the file field", async () => {
    const { api } = await loadApi();
    fetchMock.mockResolvedValue(jsonResponse(201, { id: "ds-new" }));
    const file = new File(["a,b\n1,2\n"], "data.csv", { type: "text/csv" });
    await api.uploadDataset(file);
    const [, init] = fetchMock.mock.calls[0];
    expect(init.method).toBe("POST");
    expect(init.body).toBeInstanceOf(FormData);
    expect(init.body.get("file")).toBe(file);
  });

  it("uploadDataset can stage the file for background processing", async () => {
    const { api } = await loadApi();
    fetchMock.mockResolvedValue(jsonResponse(201, { id: "ds-new", status: "processing" }));
    const file = new File(["a,b\n1,2\n"], "data.csv", { type: "text/csv" });
    await api.uploadDataset(file, true);
    expect(fetchMock.mock.calls[0][0]).toBe("/api/backend/datasets/upload?background=true");
  });

  it("validateDatasetSchema posts every column and the conversion strategy", async () => {
    const { api } = await loadApi();
    fetchMock.mockResolvedValue(jsonResponse(200, { can_save: true }));
    const columns = [
      {
        id: "c-1",
        name: "amount",
        final_type: "decimal" as const,
        nullable: true,
        is_primary_key: false,
        is_unique: false,
        excluded: false,
      },
    ];
    await api.validateDatasetSchema("ds-1", columns, "null");
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/backend/datasets/ds-1/schema/validate");
    expect(JSON.parse(init.body)).toEqual({ columns, invalid_value_strategy: "null" });
  });

  it("saveDatasetSchema sends the optimistic version", async () => {
    const { api } = await loadApi();
    fetchMock.mockResolvedValue(jsonResponse(200, { schema_version: 2 }));
    const columns = [
      {
        id: "c-1",
        name: "amount",
        final_type: "decimal" as const,
        nullable: true,
        is_primary_key: false,
        is_unique: true,
        excluded: false,
      },
    ];
    await api.saveDatasetSchema("ds-1", columns, "reject", 1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/backend/datasets/ds-1/schema");
    expect(init.method).toBe("PUT");
    expect(JSON.parse(init.body)).toEqual({
      columns,
      invalid_value_strategy: "reject",
      expected_version: 1,
    });
  });

  it("postConversationMessage posts content and caches the returned analysis", async () => {
    const { api, getCachedAnalysis } = await loadApi();
    fetchMock.mockImplementationOnce(() => turnResponse(7));
    const turn = await api.postConversationMessage("conv-1", "hello", "ds-1");

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toContain("/conversations/conv-1/messages");
    expect(JSON.parse(init.body)).toEqual({ content: "hello" });
    expect(turn.analysis?.analysis_id).toBe("an-turn-7");
    expect(getCachedAnalysis("an-turn-7")?.dataset_id).toBe("ds-1");
  });
});

describe("guest session handling", () => {
  it("does not report a guest expiry as a failed sign-in", async () => {
    const { api } = await loadApi();
    fetchMock.mockResolvedValue(
      jsonResponse(401, {
        error: { code: "GUEST_SESSION_EXPIRED", message: "Your guest session ended." },
      }),
    );
    const expired = vi.fn();
    window.addEventListener("souly:session-expired", expired);

    const error = await api.getGuestSession().catch((caught) => caught);

    window.removeEventListener("souly:session-expired", expired);
    expect(error?.code).toBe("GUEST_SESSION_EXPIRED");
    expect(expired).not.toHaveBeenCalled();
  });

  it("still reports an unreadable sign-in session", async () => {
    const { api } = await loadApi();
    fetchMock.mockResolvedValue(
      jsonResponse(401, { error: { code: "UNAUTHORIZED", message: "Sign in again." } }),
    );
    const expired = vi.fn();
    window.addEventListener("souly:session-expired", expired);

    await api.listDatasets().catch(() => null);

    window.removeEventListener("souly:session-expired", expired);
    expect(expired).toHaveBeenCalledTimes(1);
  });
});
