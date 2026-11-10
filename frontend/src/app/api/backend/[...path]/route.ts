import type { NextRequest } from "next/server";

import { proxyBackendRequest, type BackendProxyConfig } from "@/lib/backend-proxy";
import { getSupabaseServerClient } from "@/lib/supabase/server";
import { WORKSPACE_COOKIE } from "@/lib/workspace";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

type RouteContext = { params: Promise<{ path: string[] }> };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function proxyConfig(): BackendProxyConfig {
  const configuredMax = Number(process.env.SOULY_MAX_REQUEST_BYTES ?? "");
  return {
    // Server-only env. Never NEXT_PUBLIC_*.
    backendUrl: process.env.SOULY_BACKEND_URL ?? "http://127.0.0.1:8000",
    apiKey: process.env.SOULY_API_KEY ?? "",
    maxBodyBytes:
      Number.isFinite(configuredMax) && configuredMax > 0
        ? configuredMax
        : 60 * 1024 * 1024,
    isProduction: process.env.NODE_ENV === "production",
  };
}

async function handle(request: NextRequest, context: RouteContext): Promise<Response> {
  const { path } = await context.params;

  let accessToken: string | undefined;
  try {
    const supabase = await getSupabaseServerClient();
    if (supabase) {
      const {
        data: { session },
      } = await supabase.auth.getSession();
      accessToken = session?.access_token;
    }
  } catch {
    // Treat an unavailable identity service as unauthenticated. The API still
    // returns its own 401 rather than the proxy failing open.
    accessToken = undefined;
  }

  const workspaceParam =
    request.headers.get("x-workspace-id") ??
    request.cookies.get(WORKSPACE_COOKIE)?.value ??
    "";
  const workspaceId = UUID.test(workspaceParam) ? workspaceParam : undefined;

  return proxyBackendRequest(request, path, {
    ...proxyConfig(),
    accessToken,
    workspaceId,
  });
}

export const GET = handle;
export const HEAD = handle;
export const POST = handle;
export const PUT = handle;
export const PATCH = handle;
export const DELETE = handle;
