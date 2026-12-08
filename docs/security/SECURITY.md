# Souly AI - Security Model and Review

## Scope

This document covers the repository's application security controls and the
tests/review performed in this session. It is not a third-party penetration
test and does not certify a deployed environment.

## Trust boundaries

1. **Browser -> Next.js same-origin proxy.** The browser is untrusted. It never
   receives the backend API key or a database credential.
2. **Proxy -> FastAPI.** The proxy adds the server API key, a server-derived
   session token and a validated workspace id. Browser-supplied versions are
   discarded.
3. **FastAPI -> PostgreSQL.** Authorization is checked before resource lookup;
   AI SQL is parsed and executed read-only with limits.
4. **AI provider.** Untrusted proposal source. It sees bounded metadata/samples,
   not credentials or unrestricted rows.

## Authentication and authorization

- Souly access tokens are HS256 JWTs. Verification pins the algorithm and
  requires signature, `exp`, `iat`, `sub`, `sid`, issuer, audience and
  `typ=access`, then checks the session is still active. Tokens from other
  issuers (including the former Supabase project) are rejected.
- Passwords are hashed with Argon2id. Refresh tokens are random, stored only as
  SHA-256 hashes, rotated on every use; replaying a used one revokes the whole
  session. Logout and password reset revoke sessions server-side.
- `/auth/*` endpoints are rate limited per client and per email; errors never
  reveal whether an account exists.
- The browser never holds a token: the Next.js server keeps them in HttpOnly,
  SameSite=Lax cookies (Secure in production). Mutations through the BFF must
  be same-origin and carry the double-submit CSRF token.
- The application user is resolved from the verified subject, never from a
  client-supplied user id.
- Workspace membership is required on business routes. Roles: owner, admin,
  editor, viewer.
- Viewers read; editors mutate content; admins manage members; ownership rules
  apply to sensitive workspace actions.
- Foreign resource ids return 404 so the API does not confirm existence.
- `AUTH_REQUIRED=false` is a local/test mode and is rejected by production
  startup validation.

**Live auth status:** registration, login, refresh rotation and reuse
detection, logout, password reset, email confirmation, role checks and
two-account isolation are exercised by backend tests against PostgreSQL
(`tests/test_custom_auth.py`) and by frontend BFF/middleware/component tests.
A live browser run on a deployed origin, and real email delivery, have not
been done.

## SQL injection and execution boundary

- SQL is parsed with sqlglot, not checked with substring matching.
- Only a single read-only `SELECT`/`UNION` statement is accepted.
- The expected physical table is resolved server-side from a dataset id.
- System schemas and an explicit dangerous-function list are rejected.
- Multi-table queries require model membership, verified JOIN conditions and
  existing columns.
- The executor re-validates and runs in a read-only transaction with a
  PostgreSQL statement timeout and row/byte caps.
- DDL/DML, multiple statements, cross-dataset references and unsafe joins have
  dedicated rejection tests.

## Input, output and resource controls

- Upload extension, magic bytes, binary content and size are checked; the
  upload is read with a hard byte cap.
- Request bodies are capped in the proxy and backend.
- CSV/XLSX analysis exports neutralize formula injection (`=`, `+`, `-`, `@`,
  tab, carriage return).
- Errors use a stable `{error: {code, message}}` envelope; stack traces and
  internal paths are not returned.
- Dataset samples sent to an LLM are truncated and sensitive-looking values are
  redacted.
- Reports are private by default; share links use high-entropy tokens stored as
  hashes and expose only a sanitized presentation payload.
- Frontend code avoids raw HTML injection and keeps server secrets out of
  `NEXT_PUBLIC_*` values.

## Reviewed attack classes

| Attack class | Control | Evidence |
|---|---|---|
| SQL injection / stacked statements | AST allow-list, single statement | SQL validation tests, unsafe-SQL evaluation cases |
| DDL/DML | Non-read-only statement rejection | Validator tests |
| Unauthorized table/column | Server-resolved table, model policy, column checks | Validator/executor tests |
| Prompt injection | Untrusted-data framing, schema validation, independent SQL checks | AI/prompt tests; `docs/architecture/AI.md` |
| Cross-workspace/IDOR | Central resource authorization; 404 for foreign ids | Authorization/workspace tests |
| Malicious/oversized upload | Extension/magic/byte checks | Ingestion/security tests |
| Formula injection | Neutralized CSV/XLSX cells | `test_analysis_export.py` |
| XSS | No raw HTML; React text rendering | Frontend review/tests |
| Secret/API-key exposure | Server-only env; proxy strips browser auth | Proxy tests, build inspection |
| Invalid/missing/expired JWT | Verification and startup checks | Auth tests (live identity blocked) |
| Abuse/rate limits | In-process production limiter; proxy/backend body caps | Config/security tests |

## Findings in this session

### Fixed - same-host mutation incorrectly rejected

**Severity:** medium (functional/security-integration edge case, not a data
exposure).

The proxy compared the browser `Origin` to `request.url.origin`. Next.js can
canonicalize its internal URL (`127.0.0.1` -> `localhost`), so a legitimate
same-origin mutation from a non-canonical host was rejected with
`CROSS_ORIGIN_REQUEST`. The check now compares the origin host with the actual
`Host`/`X-Forwarded-Host` header and rejects unparsable/disallowed origins.

Evidence:
- Unit test added for the canonicalized-host case.
- Live `curl` through the proxy: matching `127.0.0.1` origin -> 200;
  `https://evil.example` -> 403.
- Rendered anomaly panel successfully executed after the fix.

### No critical/high findings

### Dependency advisories resolved

`pip-audit` initially flagged `sqlparse 0.5.3` (unused, not required by any
installed package) plus `pillow 12.3.0` and `certifi 2026.7.22`. The unused
package was removed, Pillow was upgraded to 13.0.0 and certifi to 2026.10.23,
and both security floors are pinned in `backend/requirements.txt`. The audit
then reported **no known vulnerabilities** and `pip check` reported no broken
requirements. Export/report tests were rerun against Pillow 13.

No critical or high-severity vulnerability was identified in the reviewed
repository scope. This does not replace a deployed-environment penetration
test or dependency monitoring.

## Residual risks and limitations

- In-process rate limiting and scheduling are per worker; production with
  multiple workers needs a shared limiter/scheduler.
- Auth rate limits and the BFF refresh coordinator are in-process; multiple
  backend or frontend replicas need shared state.
- Live email delivery for reset/confirmation links is unverified.
- AI-generated SQL safety depends on the validator/executor, which are tested
  but should continue to receive adversarial cases.
- Public share tokens are bearer capabilities; anyone with a token can view the
  sanitized report.
- No external security audit or production header/TLS verification was
  performed.

## Reporting

Do not include secrets, dataset rows, tokens or customer data in a report.
Rotate any credential that has been exposed outside its server-side secret
store.
