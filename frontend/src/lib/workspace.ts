/**
 * The selected workspace is a non-sensitive UI preference stored in a cookie
 * so the server-side BFF can attach it to API requests. The backend verifies
 * membership for every request; this cookie never grants access on its own.
 */
export const WORKSPACE_COOKIE = "souly_workspace_id";

export function getWorkspaceId(): string | null {
  if (typeof document === "undefined") return null;
  const prefix = `${WORKSPACE_COOKIE}=`;
  for (const part of document.cookie.split(";")) {
    const entry = part.trim();
    if (entry.startsWith(prefix)) {
      const value = decodeURIComponent(entry.slice(prefix.length));
      return /^[0-9a-f-]{36}$/i.test(value) ? value : null;
    }
  }
  return null;
}

export function setWorkspaceId(id: string): void {
  if (typeof document === "undefined") return;
  const secure = window.location.protocol === "https:" ? "; Secure" : "";
  document.cookie = `${WORKSPACE_COOKIE}=${encodeURIComponent(id)}; Path=/; Max-Age=2592000; SameSite=Lax${secure}`;
}

export function clearWorkspaceId(): void {
  if (typeof document === "undefined") return;
  document.cookie = `${WORKSPACE_COOKIE}=; Path=/; Max-Age=0; SameSite=Lax`;
}
