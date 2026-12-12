# Phase 2 review — Safer login

Reviewed commit `3d75f95` against [the nine Phase 2 requirements](build-guide.md#phase-2-safer-login).
**5 DONE · 4 PARTIAL · 0 MISSING.** The session controls passed the focused checks,
including concurrent refresh. The main open items are browser token storage, the
reset email and response timing, audit coverage, and repeatable integration tests.

DONE means the implementation and observed tests support the requirement.
PARTIAL means a component or important verification is outstanding. MISSING
means no implementation was found. Line numbers refer to the reviewed commit.
**B** below means [tests/test_browser_auth.py](../tests/test_browser_auth.py).
The additional checks described below ran separately from pytest.

## Phase 2 checklist

| Guide line | Result | Implementation evidence | Checked-in test evidence |
|---|---|---|---|
| 68 · Company slug, email and password | **DONE** | `app/schemas/browser.py:17–53` forbids extra fields. `app/api/routes/auth.py:18–39` and `app/services/browser_auth.py:29–48` resolve the slug before checking credentials against the active account and company in `app/services/auth_service.py:26–50`. | B 57–60 rejects the old UUID payload with 422. `tests/test_auth_routes.py:81–144` covers success and generic failures. B 333–375 checks tenant separation. |
| 69 · Short-lived in-memory access tokens and rotating refresh families | **PARTIAL** | `app/core/config.py:51` defaults to 15 minutes. `app/core/tokens.py:35–83` signs and verifies expiry and session ID. `app/services/auth_sessions.py:23–44`, `app/db/models/session.py:19–47` and `app/services/browser_auth.py:51–132` implement hashed credentials and rotation. `README.md:224–228` specifies memory-only use. The browser login client is deferred to Phase 4, so storage is unverified. | `tests/test_tokens.py:27–77` checks claims and expiry. B 57–93 checks cookie flags, rotation, hash storage, reuse, both JWTs, successor refresh and audit. B 110–127 checks family expiry. Concurrent results below. |
| 70 · CSRF on every cookie-authenticated route | **DONE** | Both routes in `app/api/routes/browser_sessions.py:57–64` use the same family-bound proof in `app/services/browser_auth.py:72–105`. `app/main.py:38–50` also checks supplied origins. | B 96–107 parameterizes both routes. B 333–357 checks mismatched families on refresh. Both routes also passed the separate cross-family check. |
| 71 · Logout and next-request revocation | **DONE** | `app/api/routes/browser_sessions.py:62–86,179–204`, `app/services/management.py:236–242` and `scripts/company.py:68–71` revoke sessions. `app/services/auth_sessions.py:47–60` also clears pending resets. | B 110–147, 150–188, 407–457 and `tests/test_management.py:274–285`. See the lifecycle results below. |
| 72 · Shared limits, recovery and trusted proxy | **DONE** | `app/main.py:34–63` and `app/services/auth_limits.py:12–71` apply Redis counters and validate the immediate peer. Account checks are mapped below. | B 255–330 covers sharing, fixed expiry, IP checks, account checks, Redis failure and proxy trust. B 461–471 covers invitation throttling with a limitation below. |
| 73 · Single-use emailed reset and account privacy | **PARTIAL** | `app/api/routes/browser_sessions.py:141–240` issues a 20-minute hashed secret and returns a generic 202. The SMTP message has a formatting defect in `app/integrations/mail.py:32–38`. Equivalent response timing is unverified. | B 150–194 checks equal responses, configured origin, expiry, supersession, reuse and revocation. B 377–404 and 421–440 check scope and disabled accounts. The tests mock the mailer. |
| 74 · Password policy, TOTP and recovery | **DONE** | `app/core/passwords.py:9–19` enforces 12–1024 characters and a common-password list. `app/schemas/browser.py:21–26,65–72` and `app/schemas/management.py:30–32` share the validator. `app/services/auth_sessions.py:63–112`, `app/api/routes/browser_sessions.py:89–138` and `scripts/company.py:52–67` implement encrypted TOTP, replay checks, hashed recovery codes and mandatory admin MFA. | B 197–252 tests all three password entry points, optional and required enrollment, stale sessions, TOTP and recovery-code reuse, and mandatory-policy disable denial. The test sets the policy directly. |
| 75 · Admin security events | **PARTIAL** | `app/services/management.py:39–61` adds audit rows in the transaction. Authentication and lifecycle events are present, but some attributable denials have no row. See below. | B 88–93 and 189–192 assert reuse and reset events. `tests/test_management.py:143–152,183–192,418–429` checks lifecycle events, immutability and rollback for role creation. |
| 76 · Tests for each item and local development | **PARTIAL** | `README.md:191–220,240–247,267–274` and `docker-compose.yml:12–14,38–50` describe the local API, cookies, Redis and mail. The checkout supports local API tests and disposable services. A full browser and email round trip remains unverified. | `tests/test_health.py:10–16` and B cover API behavior. `tests/conftest.py:25–58` uses FakeRedis and single-connection SQLite. The concurrent test at `tests/test_management.py:409–415` concerns the last admin, not refresh. |

## Refresh rotation under concurrency

A login creates a seven-day family. The refresh cookie is host-only, HttpOnly,
Secure, SameSite=Strict and scoped to `/`. SQL retains a digest and a used flag
for each credential. The access JWT carries the family's `sid`.

The initial lookup in `app/services/browser_auth.py:79–90` obtains only a tenant
ID. `company_transaction` in `app/services/management.py:100–119` ends that
transaction, takes a tenant row lock in a new one and then allows the credential
and family to be read again. With valid CSRF proof, reuse sets the family to
revoked and records `session.refresh_reuse`. The 401 is raised **after** the
transaction exits, so the revocation commits. A CSRF failure returns 403 before
reuse detection. It does not revoke the family.

**Observed in three independent pairs.** Two HTTPS TestClients shared one
synthetic login and used separate database sessions. A barrier synchronized the
requests immediately before the tenant lock. Each pair returned one 200 and one
401. Each family had one rotation event, one reuse event and a committed
revocation. After both responses, the original JWT, new JWT and new refresh
credential each returned 401. Another family for that user still returned 200.
Concurrent tabs can therefore end their own session. The client should serialize
refresh across tabs as described in `README.md:244–247`.

## Complete cookie and CSRF inventory

Searching the registered routers (`app/main.py:22–31`) and all application cookie
reads found exactly two cookie-authenticated operations.

| Endpoint | Success | Failure evidence |
|---|---|---|
| `POST /auth/refresh` | Rotates the credential and issues a JWT, 200 | B 72–87, 96–107, 354–357 |
| `POST /auth/logout` | Revokes the current family and clears both cookies, 204 | B 96–115 |

Both require the refresh cookie plus a readable `__Host-rag-csrf` cookie that
matches `X-CSRF-Token` and the family’s stored digest. Missing or wrong proof
and a foreign Origin return 403. With no cookies, a bearer token alone gets 401.
An absent Origin still requires the proof. In the isolated checks, a matching
cookie/header pair belonging to another family returned 403 on **both** routes.

Login issues cookies using credentials. Logout everywhere, password change,
MFA disable and `/auth/me` require bearer authentication. MFA setup and
confirmation use credentials. Invitation acceptance and reset confirmation use
one-time secrets. Reset request and the reset form are public. The reset form
explicitly omits credentials. See `app/api/deps.py:21–45`,
`app/api/routes/auth.py:18–52`, `app/api/routes/browser_sessions.py:67–225`
and `app/api/routes/management.py:60–80`.

## Next-request revocation

`app/services/auth_service.py:70–99` checks an active user, active tenant,
unexpired and unrevoked matching session, and MFA policy for each bearer request.
`app/services/browser_auth.py:108–116` checks the equivalent state on refresh.

| Event | Evidence after the change commits |
|---|---|
| Logout | B 110–115 rejects the current JWT and preserves a second login. |
| Logout everywhere | B 116–119 rejects both JWTs and refresh. B 358–364 preserves the other tenant. |
| Password change | B 130–147 checks the current password and old credentials. The isolated check rejected both pre-change JWTs and both refresh cookies with 401. |
| Password reset | B 181–188 rejects the old JWT and password. The same user-scoped revocation helper runs on reset and change. |
| User deactivation | After the admin PATCH, the next use of each old JWT and refresh credential returned 401. All four still failed after reactivation. This complements the direct database flag change in B 430–457. |
| Company suspension | The operator CLI revoked both sessions. All four checks returned 401 during suspension and after reactivation. B 407–418 also verifies fresh login after reactivation. |

## Rate limits and proxy boundary

The IP check runs before request validation for the nine POST routes in
`app/services/auth_limits.py:15–25`. Each group permits 90 attempts per IP
and 12 per account in 300 seconds. Values are case-folded and hashed.

| Group | Route and account evidence |
|---|---|
| Login | `/auth/login`, `/auth/mfa/setup` and `/auth/mfa/confirm` charge slug/email in `app/services/browser_auth.py:30–32`. `/auth/password/change` and `/auth/mfa/disable` use the authenticated account in `app/api/routes/browser_sessions.py:74–77,119–122`. |
| Invite | `/admin/invitations` charges issuer and recipient separately in `app/api/routes/management.py:60–72`. `/auth/invitations/accept` charges the recipient after validating the invitation in `app/services/management.py:191–214`. |
| Reset | `/auth/password-reset/request` charges slug/email before lookup. `/auth/password-reset/confirm` charges the account when the digest resolves in `app/api/routes/browser_sessions.py:151–190`. Unresolvable tokens have only the IP check. |

Redis applies an increment and expiry with `NX` in a transaction. Denied requests
return 429 with `Retry-After` and do not extend the window. Redis errors return
503. No permanent account lock flag is set. Repeated traffic can still consume
each new window. Requests and confirmations also share a reset budget.

**Isolated Redis check.** Both dimensions started with a 300-second TTL. A new
client saw the existing limit, received 429 and did not extend a deliberately
shortened expiry. Both dimensions allowed traffic after expiration. This used
the limiter directly with a test threshold, not multiple deployed API replicas.

**Coverage gap.** B 461–471 repeats the same issuer and recipient. The issuer
check runs first, so that 429 cannot prove the recipient check works independently.
Separate tests should hold one identity fixed while varying the other, and
assert account limits on invitation acceptance and reset confirmation.

**Proxy trust.** `app/core/config.py:90–91` validates one configured IP.
`app/services/auth_limits.py:35–45` reads only the rightmost `X-Forwarded-For`
address when the direct peer equals that IP. A missing or invalid value falls
back to the peer. B 271–280 and 309–330 cover an untrusted peer and a trusted
multi-address header. `Dockerfile:18` and `README.md:272–274` disable Uvicorn
proxy rewriting. The proxy must append the peer address or overwrite the header with it.
No deployed proxy was exercised.

## Remaining findings

1. **Reset mail formatting.** The SMTP adapter at `app/integrations/mail.py:37`
   writes literal `\n\n` before the URL. Capturing the generated MIME message
   with SMTP mocked confirmed that the URL lacks its own line. B 150–168
   intercepts the mailer before message construction. Use real line breaks and
   assert the decoded message contains a standalone link. Mail-client link
   detection was not tested.
2. **Reset privacy.** Active, absent, unknown-company, disabled and suspended
   cases returned the same 202, body, content type and cache policy. Only the
   active account queued mail. The unknown-company path skips the company
   transaction. Only eligible accounts write reset and audit state before
   returning. No timing difference was measured or proven. Compare latency
   across these states before asserting response indistinguishability, as
   recommended by the [OWASP reset guidance](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html#forgot-password-request).
3. **Audit completeness.** The isolated runs confirmed session reuse, CSRF
   denial, password change, reset request, deactivation and suspension events.
   The mandatory-MFA disable refusal at `app/api/routes/browser_sessions.py:123–126`
   and the identified inactive or expired family denial at
   `app/services/browser_auth.py:108–116` exit without an audit event. The
   limiter at `app/services/auth_limits.py:62–67` emits no admin event either.
   Define which denials require tenant records and test durable writes for
   those cases. Early requests without a trusted tenant cannot safely be
   attributed to a company (`README.md:276–279`).
4. **Regression coverage.** Preserve the concurrent refresh check with independent
   MySQL connections and assert family state after both requests. Add durable
   tests for both sessions across lifecycle changes, independent invitation
   limits and the actual reset message. Verify memory-only access tokens when
   the browser client ships.

**Separate repository rule conflict.** `AGENTS.md` rule 1 requires JWT-sourced
roles. `app/core/tokens.py:55–63` issues no roles and
`app/services/auth_service.py:109–136` loads memberships from SQL.
`tests/test_authorization.py:98–117` expects current database roles.
Reconcile the written rule with the intended authority model while retaining
next-request revocation. This is outside the nine Phase 2 ratings.

## Verification record

| Command | Result |
|---|---|
| `pytest -q` | `319 passed, 4 warnings in 80.55s (0:01:20)` |
| `ruff check .` | `All checks passed!` |
| `docker compose config --quiet` | Exit 0 |
| Alembic upgrade on two empty disposable MySQL databases | Reached `20261202_0008` in both runs |

Warnings came from Starlette's TestClient dependency, local Qdrant payload
indexes and two Alembic configuration warnings. The extra checks used the
checkout's FastAPI app in process, synthetic users, MySQL 8.4.11 at
`REPEATABLE-READ` and Redis 7.4.12. Both pairs of temporary Docker containers
were removed. No application or test files changed.

The review did not build a new API image, exercise a deployed proxy or multiple
API replicas, measure reset timing, deliver real mail, or run a browser UI.
The additional checks are review observations, outside the 319 pytest cases.
