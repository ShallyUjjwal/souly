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
