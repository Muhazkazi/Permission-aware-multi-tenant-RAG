# Folio

Run from the repository root with the Python development environment active and Node.js 24 on PATH. Start the local API with the browser origin set for this PowerShell session. If the API is already running in Docker on port 8000, use the Docker instructions below instead.

```powershell
.\.venv\Scripts\Activate.ps1
$env:PUBLIC_ORIGIN = "http://127.0.0.1:5173"
docker compose --profile mail up -d --wait mysql redis qdrant mailpit
alembic upgrade head
uvicorn app.main:app --no-proxy-headers --no-access-log
```

For a containerized API, set the same `PUBLIC_ORIGIN` in the terminal running Compose. Follow the repository's Docker startup steps including rebuilding the API from this checkout and applying migrations. Start Mailpit with `docker compose --profile mail up -d mailpit`.

For uploads, run `python -m app.worker` from the repository root in another activated terminal. When using Compose, run the worker service from the same build as the API. They must share the upload directory.

In another PowerShell terminal, start Vite.

```powershell
.\.venv\Scripts\Activate.ps1
Set-Location frontend
npm ci
npm run dev
```

Open [Sign in](http://127.0.0.1:5173/sign-in) or the development-only [design system](http://127.0.0.1:5173/design). Use the exact loopback address so the server origin check and secure cookies work. After login, Ask opens at `/`. Enter sends a question and Shift+Enter inserts a line break. Open a numbered source to read its verified quote. Reloading or signing out clears the conversation. Each question runs a fresh search.

Use the company slug from the invitation. Select **Use two-factor authentication** to verify a code, enroll an authenticator or use a recovery code. Login failures intentionally do not reveal which accounts require a second factor. The [development inbox](http://127.0.0.1:8025) receives invitation codes and password reset links. Opening a reset link removes its fragment immediately. Reopen the email link if you reload the page.

Open [Documents](http://127.0.0.1:5173/documents) to search by document name or owner email. The API applies access rules before filtering, counting and paging. Owners and administrators can manage metadata and grants. A “Metadata only” label means the document is unavailable to that account in Ask. Uploads default to Confidential. Access confirmations show the effective change for active people, counting overlapping grants once.

## Administration

Sign in as a tenant admin and open **Administration** in the sidebar or
mobile drawer. Start at [Overview](http://127.0.0.1:5173/administration/overview).
The totals count active accounts, non-deleted documents, retrieval attempts
since Monday at 00:00 UTC, and failed sign-ins plus dropped results from
the last 30 days. Security shows new dropped-result alerts from revision
`20261213_0011` onward. Failed credentials are shown as unverified.

Use **People** to invite, manage roles and change account status. **Roles**
shows membership and explicit document grants. New roles require a fresh
access token. Removing a role restricts the next request. Requiring two-factor
authentication signs out admins who signed in without a second factor.
They can enroll from the sign-in screen.

**Document activity** shows the selected document’s retrieval history.
The CSV contains queries across all pages in the selected period. **Admin
activity** includes the export event. These pages confer no document read
grant.

**Send feedback** opens a product or bug report on every page. Sign in
to submit it to your own company. Rate an answer using its thumbs and
optionally add a reason and comment. Only your explicit report is sent.
Keep sensitive information out of comments. Admins can filter submissions
and change status in [Feedback](http://127.0.0.1:5173/administration/feedback).
For a sample-data session, follow the [demo script](../docs/demo-script.md).

## Verification

From `frontend/` with the Python environment active, run the following commands. Regenerate types after FastAPI schema changes. CI checks for drift.

```powershell
npm run generate
npm run build
npm test
npx playwright install chromium --only-shell
npm run e2e
```

Playwright starts Vite on port 5174 and an isolated FastAPI server and worker on port 8011 with temporary SQLite, in-memory Qdrant and FakeRedis. The Ask and Documents tests sign in as HR, employee and admin and exercise live grant revocation. Documents screenshots use the isolated API. The sign-in and Ask galleries use synthetic responses. The administration suite covers direct HTTP denials, account and role changes, CSV exports and policy enforcement. All galleries check accessibility with axe in both themes at 1440 × 900 and 390 × 844. The PNGs go to the ignored `screenshots/` directory. Run the Python suite and Ruff from the repository root as described in AGENTS.md.

For a local production build preview, stop the Vite development server and run `npm run preview`. Both commands proxy auth requests, `GET /health`, `POST /feedback`, `POST /rag/query`, `/documents/*`, `/admin/*` and `/audit/*` to FastAPI at 127.0.0.1:8000. Serve the browser routes `GET /documents`, `GET /administration/*` and `GET /auth/password-reset` from the frontend. The production build omits /design. A separate static host must serve the SPA for browser routes, proxy the same API requests without buffering streamed progress and send the security headers from vite.config.ts, including frame-ancestors in the HTTP response.
