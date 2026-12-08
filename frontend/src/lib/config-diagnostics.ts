/**
 * Operator-facing diagnostics for a mis-configured deployment.
 *
 * Visitors only ever see a generic "not configured" message. The precise
 * cause (which variable is missing) goes to the server log, once per cause,
 * and names variables only, never their values.
 */

const reported = new Set<string>();

export type MissingBackendConfig = "SOULY_API_KEY" | "SOULY_BACKEND_URL";

export function reportMissingBackendConfig(variable: MissingBackendConfig): void {
  if (reported.has(variable)) return;
  reported.add(variable);
  console.error(
    `[souly] ${variable} is not set on the frontend service. Sign-in and every ` +
      `API call will fail with BACKEND_NOT_CONFIGURED until it is set ` +
      `(frontend env vars: SOULY_API_KEY, SOULY_BACKEND_URL). See docs/RENDER_DEPLOYMENT.md.`,
  );
}
