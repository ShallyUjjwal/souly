/** Only allow relative app paths for post-login redirects. */
export function safeNextPath(value: string | null | undefined): string {
  if (!value || !value.startsWith("/") || value.startsWith("//")) return "/";
  return value;
}

/** Human-readable auth errors without exposing provider internals. */
export function authErrorMessage(error: unknown): string {
  const message =
    error instanceof Error && error.message
      ? error.message
      : "Authentication failed. Please try again.";

  if (/invalid login credentials/i.test(message)) {
    return "That email and password combination doesn't match an account.";
  }
  if (/email not confirmed/i.test(message)) {
    return "Check your inbox and confirm your email before signing in.";
  }
  if (/user already registered|already been registered/i.test(message)) {
    return "An account with that email already exists. Sign in instead.";
  }
  if (/password should be at least|password is too short/i.test(message)) {
    return "Use a password with at least 8 characters.";
  }
  if (/rate limit|too many requests/i.test(message)) {
    return "Too many attempts. Wait a moment and try again.";
  }
  if (/authentication is not configured/i.test(message)) {
    return "Sign-in is not configured on this deployment yet.";
  }
  if (/session|expired|token/i.test(message)) {
    return "Your session expired. Please sign in again.";
  }
  return message;
}
