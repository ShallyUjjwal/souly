/**
 * Browser calls to the Souly BFF authentication endpoints (/api/auth/*).
 *
 * Responses never contain tokens: the server keeps them in HttpOnly cookies.
 * Every call carries the double-submit CSRF header.
 */

import { ApiError } from "@/lib/api";
import { CSRF_HEADER, ensureCsrfToken } from "@/lib/csrf";
import type { MeResponse } from "@/lib/types";

async function post<T>(action: string, payload: Record<string, unknown> = {}): Promise<{ status: number; body: T }> {
  const token = await ensureCsrfToken();
  let res: Response;
  try {
    res = await fetch(`/api/auth/${action}`, {
      method: "POST",
      credentials: "same-origin",
      cache: "no-store",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
        [CSRF_HEADER]: token,
      },
      body: JSON.stringify(payload),
    });
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", "Network request failed.");
  }
  let body: unknown = null;
  const raw = res.status === 204 ? "" : await res.text();
  if (raw) {
    try {
      body = JSON.parse(raw);
    } catch {
      body = null;
    }
  }
  if (!res.ok) {
    const err = (body as { error?: { code?: string; message?: string; details?: unknown } } | null)?.error;
    throw new ApiError(
      res.status,
      err?.code ?? `HTTP_${res.status}`,
      err?.message ?? `Request failed with status ${res.status}.`,
      err?.details,
    );
  }
  return { status: res.status, body: body as T };
}

export type RegisterResult =
  | { kind: "session"; user: MeResponse }
  | { kind: "verification_required"; email: string | null };

export const authClient = {
  async login(email: string, password: string): Promise<MeResponse> {
    const { body } = await post<{ user: MeResponse }>("login", { email: email.trim(), password });
    return body.user;
  },

  async register(email: string, password: string, displayName?: string): Promise<RegisterResult> {
    const { status, body } = await post<{ user?: MeResponse; email?: string | null }>("register", {
      email: email.trim(),
      password,
      ...(displayName?.trim() ? { display_name: displayName.trim() } : {}),
    });
    if (status === 202 || !body.user) {
      return { kind: "verification_required", email: body.email ?? null };
    }
    return { kind: "session", user: body.user };
  },

  async logout(): Promise<void> {
    await post<null>("logout");
  },

  async forgotPassword(email: string): Promise<void> {
    await post("forgot-password", { email: email.trim() });
  },

  async resetPassword(token: string, newPassword: string): Promise<void> {
    await post("reset-password", { token, new_password: newPassword });
  },

  async verifyEmail(token: string): Promise<void> {
    await post("verify-email", { token });
  },

  async resendVerification(email: string): Promise<void> {
    await post("resend-verification", { email: email.trim() });
  },
};
