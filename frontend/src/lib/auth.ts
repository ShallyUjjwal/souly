/** Minimum password length enforced by the Souly backend. */
export const MIN_PASSWORD_LENGTH = 12;

/** Only allow relative app paths for post-login redirects. */
export function safeNextPath(value: string | null | undefined): string {
  if (
    !value ||
    !value.startsWith("/") ||
    value.startsWith("//") ||
    value.includes("\\") ||
    /[\u0000-\u001f]/.test(value)
  ) {
    return "/";
  }
  return value;
}

const AUTH_MESSAGES: Record<string, string> = {
  INVALID_CREDENTIALS: "That email and password combination doesn't match an account.",
  EMAIL_ALREADY_REGISTERED: "An account with that email already exists. Sign in instead.",
  WEAK_PASSWORD: `Use a password with at least ${MIN_PASSWORD_LENGTH} characters.`,
  REQUEST_VALIDATION_FAILED: `Check the email address, and use a password with at least ${MIN_PASSWORD_LENGTH} characters.`,
  AUTH_RATE_LIMITED: "Too many attempts. Wait a moment and try again.",
  EMAIL_NOT_VERIFIED: "Confirm your email address before signing in. Check your inbox for the link.",
  ACCOUNT_DISABLED: "This account is disabled. Contact a workspace owner.",
  INVALID_RESET_TOKEN: "That password link is invalid or has expired. Request a new one.",
  INVALID_VERIFICATION_TOKEN: "That verification link is invalid or has expired. Request a new one.",
  CSRF_TOKEN_INVALID: "Your security token expired. Reload the page and try again.",
  CROSS_ORIGIN_REQUEST: "This request was blocked for your security. Reload the page and try again.",
  BACKEND_UNREACHABLE: "Souly is unreachable right now. Try again in a moment.",
  NETWORK_ERROR: "Souly is unreachable right now. Try again in a moment.",
  BACKEND_NOT_CONFIGURED:
    "Sign-in is not configured on this deployment yet. The site owner needs to finish setting up the server.",
  TOKEN_EXPIRED: "Your session expired. Please sign in again.",
  INVALID_REFRESH_TOKEN: "Your session expired. Please sign in again.",
  REFRESH_TOKEN_REUSED: "Your session expired. Please sign in again.",
};

/** Human-readable auth errors keyed by Souly error codes; never echoes internals. */
export function authErrorMessage(error: unknown): string {
  const code =
    error && typeof error === "object" && "code" in error
      ? String((error as { code?: unknown }).code ?? "")
      : "";
  return AUTH_MESSAGES[code] ?? "Authentication failed. Please try again.";
}
