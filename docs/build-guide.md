# Build guide: from prototype to company-ready product

## How to use this

1. Save this file in your repository as `docs/build-guide.md`.
2. Run **one phase per Codex task**, in order, on Codex Astra 6.2 high.
3. Work only on the main branch. Never create or switch branches. For each phase: paste the prompt, test it yourself, commit only after approval, and check CI is green.
4. After each phase, run the **review prompt** (end of file) in a fresh Codex task.
5. If Codex asks you to make a decision, make it. Don't tell it to "just do anything" on security.

| Phase | What gets built | Milestone |
|---|---|---|
| 0 | Rules and plan | |
| 1 | Companies, users, roles | |
| 2 | Safer login | |
| 3 | Document management | |
| 4 | Frontend design system and login | You approve the look |
| 5 | Ask and Documents pages | |
| 6 | Admin pages | |
| 7 | Feedback and demo mode | **Show companies, sample data only** |
| 8 | Smarter search and AI answers | |
| 9 | Safe file processing and limits | |
| 10 | Secure hosting and backups | |
| 11 | Monitoring and speed | |
| 12 | Google and Microsoft sign-in | |
| 13 | Privacy, final testing | **Security review, then real data** |

---

## Phase 0: Rules and plan

```text
Read the whole repository (README.md, AGENTS.md, app/, scripts/, tests/, alembic/, .github/). It is a working permission-aware multi-tenant RAG backend: FastAPI, SQLAlchemy/MySQL, Qdrant. We are turning it into a company-ready product. The full plan is in docs/build-guide.md. Implement only the current phase.

1. Keep every existing rule in AGENTS.md and add:
   - Every new endpoint is tenant-scoped, authorised server-side, and has tests for other-tenant, wrong-role, disabled-user and unauthenticated access.
   - The frontend is never a security control. Hiding a button is not authorisation.
   - A tenant admin manages users and access but gets no automatic right to read document content.
   - Never commit secrets. Never log passwords, tokens, query text or document text.
   - Never add impersonation or "view as another user".
   - Never store answers, document text or chat history in browser storage. Do not add server-side chat history unless a phase asks for it.
   - Work in small steps. Finish with tests and lint, report real output, and list what you could not verify.
2. Fix the missing String(36) types on user_id and role_id in app/db/models/user_role.py. Confirm `alembic check` runs against MySQL.
3. Add a CI job with real MySQL 8.4 and Qdrant 1.20.2 service containers that runs migrations from empty, `alembic check`, seeding and the leakage benchmark.
4. Write docs/architecture.md: current components, data model, trust boundaries and the planned changes. Flag any conflict between this plan and the code before changing application behaviour.
```

## Phase 1: Companies, users and roles

```text
Follow AGENTS.md. Add management APIs. Today users and companies are only created by the demo seed script.

- Platform operator CLI (not a public API): create a company with a unique login slug, invite its first admin, suspend and reactivate a company. A suspended company's tokens stop working immediately.
- Tenant admin APIs: list, invite, deactivate and reactivate users; create, rename and delete roles; assign and remove roles.
- Never hard-delete users: audit history references them. Roles in use cannot be deleted without first removing assignments and grants, and affected vector payloads must be synced.
- The "admin" role name is reserved. Never allow removing or deactivating the last active admin, including under concurrent requests.
- Invitations: single-use, expiring, stored only as hashes. Email goes through a provider interface; use Mailpit in development.
- Record every management action in a new append-only admin audit log with actor, action, target and timestamp.
- Paginate all list endpoints. Add Alembic migrations and update the demo seed.
- Tests: tenant isolation on every endpoint, privilege escalation attempts, invite reuse and expiry, last-admin protection, role removal taking effect on the next query.
```

## Phase 2: Safer login

```text
Follow AGENTS.md. Harden authentication for a browser frontend served from the same origin as the API.

- Log in with company slug, email and password instead of a tenant UUID.
- Keep short-lived access tokens, held in memory by the client. Add rotating refresh tokens in HttpOnly, Secure, SameSite cookies, hashed in the database, with reuse detection that revokes the token family.
- CSRF protection on every cookie-authenticated endpoint.
- Logout, logout everywhere, and session revocation on password change, deactivation or company suspension, effective on the next request.
- Rate limit login, invite and reset endpoints per account and per IP, shared across API instances (Redis). Avoid permanent lockout that an attacker could trigger. Trust forwarded IP headers only from the configured proxy.
- Password reset by single-use expiring emailed link. Responses must not reveal whether an account exists.
- Password policy: at least 12 characters, reject common passwords. Add optional TOTP two-factor with recovery codes, required for admins when a company setting is on.
- Security events go to the admin audit log.
- Tests for each item, including refresh reuse, CSRF failure, expired and reused reset links, and rate limits. Local development must still work.
```

## Phase 3: Document management

```text
Follow AGENTS.md. Everything currently done by operator scripts must be possible through authorised APIs.

- Permission rule: a document's owner and tenant admins may rename, reclassify, share and delete it. Managing a document does not grant reading its content.
- Admin document list shows metadata only for documents the admin cannot read.
- An admin must not silently give themselves access: block self-grants (directly or through their own role or a classification change) unless a second admin approves. If a company has only one admin, require a written reason and flag it in the admin audit log.
- APIs: view and change grants for users and roles, change classification, rename, delete. Reuse the lock, commit, sync, retry logic in document_acl.py. If vector sync is pending, say so in the response and retry it automatically.
- Warn (require a confirm field) when a change widens access, such as confidential to public.
- Delete: mark the document deleted first so it is blocked on the very next query in both enforcement layers, then remove vectors, chunk text, grants and the stored file with a retryable job. Keep a metadata tombstone so "who retrieved this document" still works. Check how foreign keys and legacy audit rows are affected.
- Upload: move extraction and indexing to a background worker with states queued, processing, ready, failed. A document is not retrievable until ready.
- Every change goes to the admin audit log.
- Extend the adversarial leakage suite for deleted, processing and failed documents and for admins without read access.
```

## Phase 4: Frontend design system and login

Attach 3 or 4 screenshots of apps whose style you like (for example Linear, Stripe Dashboard or Notion) to this prompt. This helps Codex more than adjectives do. Ask it to take the quality and spacing as reference, not copy them.

```text
Follow AGENTS.md. Create the frontend in frontend/. In this phase build ONLY the design system, app shell, and sign-in related screens. Stop afterwards so I can approve the look.

STACK: React, TypeScript (strict), Vite, Tailwind CSS, shadcn/ui, Lucide icons, TanStack Query, React Router, React Hook Form with Zod. Generate API types from the FastAPI OpenAPI schema. Self-host fonts with @fontsource.

PRODUCT FEEL: a calm, precise, trustworthy tool for company documents. Dense enough for work, never cramped. The attached screenshots show the quality bar; do not copy them.

DESIGN TOKENS (define once as CSS variables; no raw hex in components):
- Light: background #F7F8FA, surface #FFFFFF, border #E3E6EB, text #14181F, muted text #5B6472, accent #1F5EFF, success #137A4B, warning #9A5B00, danger #B42318.
- Dark: matching tokens with near-black blue-grey backgrounds (not pure black). Check contrast in both themes (WCAG AA).
- Font: Inter for UI, JetBrains Mono only for IDs. Sizes 12, 14 (body), 16, 20, 28. Weights 400, 500, 600. Tabular numbers in tables.
- Spacing on a 4px grid. Radius 6px controls, 10px cards. Borders first; shadows only for popovers and dialogs. Motion 120-180ms, respect reduced motion.
- Classification badges: Public (green, globe icon), Internal (amber, building icon), Confidential (red, lock icon). Always icon plus text, never colour alone.

LAYOUT: 240px left sidebar (collapses to a drawer on mobile), slim top bar with company name and user menu, page header with title, one-line description and at most one primary button. Reading content max width 760px, data pages 1200px.

DO NOT: use purple gradients, glassmorphism, glowing effects, emoji as icons, giant hero sections, decorative charts, fake statistics, lorem ipsum, a card around every element, or centre-align body content.

EVERY SCREEN needs designed loading (skeletons), empty (explains the next action), error (plain words plus retry), disabled and success states. Keyboard accessible, visible focus rings, labelled inputs, usable at 390px width without horizontal scroll.

BUILD: tokens, base components (button, input, select, table, badge, dialog, drawer, toast, tabs, pagination, empty state, error state, skeleton), app shell, sign-in, two-factor, accept invite, forgot and reset password, 404 and no-access pages. Add a development-only /design page showing every component and state in both themes.

AUTH: access token in memory only, refresh via cookie, one shared refresh request at a time, clear all cached data on logout or user change. Render all document-derived text as plain text, never as raw HTML. Add a strict Content Security Policy.

VERIFY YOUR OWN DESIGN: run the app, take Playwright screenshots of every screen at 1440x900 and 390x844 in light and dark, look at them, list alignment, spacing, hierarchy and contrast problems, fix them, and repeat at least twice. Show me the final screenshots. Add component tests and automated accessibility checks to CI.
```

## Phase 5: Ask and Documents pages

```text
Follow AGENTS.md and the existing design system. Do not invent new colours or components without adding them to /design.

ASK page (home):
- Large question box, Enter to send, Shift+Enter for a new line, example questions only when empty.
- Answer in readable 760px column with numbered citations. Clicking a citation opens a side drawer (full screen on mobile) with the quoted passage highlighted, document name and classification badge.
- A clear, friendly "no information found in documents you can access" state that never hints that hidden documents exist.
- Loading shows real progress states, and a request can be cancelled.
- Conversation stays in memory for the current session only.

DOCUMENTS page:
- Table: name, classification, owner, status, updated. Server-side search, filter, sort and pagination, added to the API with the same access rules. Cards on mobile.
- Upload dialog with drag and drop, file type and size checks, classification choice (default confidential) with a one-line explanation of each level, and live processing status.
- Document drawer: details, who has access, add or remove users and roles, change classification, rename, delete. Show controls only when the API says the user may use them. Confirm dialogs state the exact effect ("3 people will lose access").
- Any user picker for owners must return only minimal fields from their own company.

Add Playwright end-to-end tests with HR, employee and admin accounts, including revoke then ask again. Repeat the screenshot critique loop.
```

## Phase 6: Admin pages

```text
Follow AGENTS.md and the design system. Build admin-only pages, with the backend enforcing access.

- People: list, search, invite, deactivate, reactivate, assign roles.
- Roles: create, rename, delete, see members and document grants.
- Document activity: pick a document and see who retrieved it, filtered by 7, 30, 90 days or a custom range. Table with time, person, action, outcome and expandable query text. Add CSV export that is audited, tenant-scoped and protected against spreadsheet formula injection.
- Admin activity: the management audit log with filters.
- Security: failed logins, dropped-result alerts, two-factor requirement setting. Store security alerts in a tenant-scoped table if only logs exist today.
- Overview: only real numbers from the API (users, documents, queries this week, alerts). No invented trends.
Destructive actions need confirmation. Add end-to-end tests proving non-admins get 403 from the API, not just hidden menus. Repeat the screenshot critique loop.
```

## Phase 7: Feedback and demo mode

```text
Follow AGENTS.md.

- On each answer: thumbs up/down, reason (wrong, incomplete, bad source, too slow, other) and optional comment. Tie it to the request_id; users can only rate their own requests.
- A "Send feedback" button on every page for product feedback and bugs, without attaching document text or screenshots automatically.
- Admin feedback page with filters and status (new, reviewed, resolved). Comments are tenant-scoped sensitive data. An admin must not see answers or source text they cannot read.
- Platform operator command exporting anonymised totals across companies, with no comments or query text.
- Demo mode: one command creates fictional companies (including a third one) with realistic HR, finance, engineering and policy documents. Persona quick-login exists only when DEMO_MODE=true, and the app refuses to start if DEMO_MODE is on in production.
- Write docs/demo-script.md (10 minutes: same question as HR and employee in two browser windows, live revoke, audit view, injection attempt) and docs/pilot-feedback.md (questions to ask a company, and success criteria).
```

**Stop here and show 1 or 2 companies, using sample data only.** Note their feedback and adjust later phases.

## Phase 8: Smarter search and AI answers

```text
Follow AGENTS.md. Improve quality without weakening permissions.

- Create an evaluation set of at least 60 questions with expected source documents, including paraphrases, unanswerable questions and forbidden ones. Measure the current baseline first.
- Use a multilingual or English sentence-transformers embedding model baked into the image or provisioned offline. Add a resumable reindex command that builds a new collection and switches over safely, applying ACL changes and deletions made during reindexing.
- Improve chunking along headings, paragraphs and sentences. Add DOCX support. Consider hybrid keyword plus vector search; the same ACL filter must apply to every search branch and reranker input.
- Connect a configurable OpenAI-compatible model. Support written answers where every claim cites a retrieved chunk, and verify citations and quotes server-side. Refuse when evidence is weak. Treat document text as untrusted and test prompt injection inside uploaded documents.
- Per-company setting to allow or block external AI; when blocked, no text leaves the system. Add timeouts, retries, token limits and per-company usage tracking.
- Report recall at 5, citation correctness, refusal accuracy and latency before and after. Any forbidden result is a failure. Ask me before choosing a paid provider.
```

## Phase 9: Safe file processing and limits

```text
Follow AGENTS.md. Implement the two pending designs in README.md: "Restricted PDF worker design" and "Shared admission and quota design".

- File parsers run in a separate non-root container: no network, no database credentials, no access to stored originals, read-only filesystem, dropped capabilities, memory, CPU, process and time limits. No fallback to local parsing.
- Cover DOCX zip bombs and malformed files. Add malware scanning (ClamAV) that fails closed.
- Per-company limits for storage, documents, uploads and queries, enforced across API instances with reservations and reconciliation. Show usage to admins.
- Reconciliation command for orphan files and vectors, dry-run by default.
- Tests for crashes, timeouts, concurrent quota requests and retries.
```

## Phase 10: Secure hosting and backups

Decide your host first (a single VPS is enough for a pilot) and put it in the first line.

```text
Follow AGENTS.md. Hosting target: <WRITE IT HERE>. Create a production deployment; do not deploy anything or buy services without asking me.

- Production Docker Compose or equivalent: reverse proxy with automatic HTTPS and security headers, built frontend served from the same origin, non-root containers, health checks, restart policy, resource limits.
- MySQL, Qdrant and Redis on a private network with no public ports; Qdrant API key.
- Separate database users: migration user for schema changes; runtime user with least privilege and only INSERT and SELECT on audit tables. Prove the runtime user cannot drop, truncate or alter them.
- Secrets from a secret store or protected files, with rotation steps for the JWT key and passwords. Startup refuses weak or default secrets in production, and disables public API docs.
- Encryption at rest for volumes and backups.
- Automated encrypted off-server backups of database, files and vectors, with retention and a tested restore script. After restore, reconcile permissions and deletions before serving traffic so removed access does not return.
- CI: dependency, secret and container image scanning; versioned images; a deployment and rollback runbook in docs/operations.md.
```

## Phase 11: Monitoring and speed

```text
Follow AGENTS.md.

- Structured logs with request IDs and no sensitive text; metrics for latency per stage, errors, queue length, pending ACL syncs, quota use, backup age and disk space.
- Dashboards and alerts to email or chat for: dropped-hit security events, login attack patterns, ACL sync stuck, backup failure, disk nearly full, service down. Send a test alert.
- Load test with 10 companies, 500 users, 10,000 documents and 100,000 chunks on MySQL and server Qdrant, at 1, 10 and 50 concurrent users. Report p50, p95, errors and revocation time.
- The current design builds a list of every permitted document ID per query. Measure where this breaks, then propose a fix. Show me the design before changing the security filter, and keep both enforcement layers.
- Fix the biggest bottlenecks with before and after numbers.
```

## Phase 12: Google and Microsoft sign-in

You need to register an app with each provider and give Codex the settings through environment variables, not in the prompt.

```text
Follow AGENTS.md. Add company sign-in with Google and Microsoft using OpenID Connect authorization code flow with PKCE and a maintained library.

- Configured per company by its admin or the platform operator, with verified domains and client secrets encrypted at rest.
- Verify issuer, audience, signature, state, nonce and expiry. For Microsoft, validate the tenant ID. Identify accounts by issuer and subject, never by email alone.
- Only invited or explicitly allowed users can join. Roles come from our database.
- Option to require SSO, keeping a protected break-glass admin.
- Deactivation in our system takes effect immediately; document that removal at the provider applies at next sign-in unless provisioning is added.
- Tests with a mock identity provider covering account takeover and cross-company cases.
```

## Phase 13: Privacy and final testing

```text
Follow AGENTS.md.

- Per-company data export and account closure covering database, files, vectors, caches and a statement about backups.
- Configurable retention for queries, feedback and logs. Audit tables are append-only: design purging as a separate, logged operator job using a privileged account, never the runtime user. Ask me to confirm retention periods.
- Draft privacy notice, terms, data processing agreement outline and list of external processors in docs/legal/, each marked "DRAFT - needs lawyer review".
- Write docs/threat-model.md and a checklist against OWASP ASVS and the OWASP Top 10 for LLM applications, with evidence per item and honest gaps.
- Full end-to-end test from creating a company to deleting it, the leakage suite across every API route (fail CI if a new route has no access test), accessibility pass and final screenshot review.
- Update README with setup, architecture, screenshots, limitations and only measured numbers.
```

---

## Review prompt (after every phase, in a new task)

```text
Review the changes on this branch against main as a strict security and quality reviewer. Read AGENTS.md and the current phase in docs/build-guide.md. Look for: cross-tenant or permission leaks, missing server-side checks, race conditions, weakened or deleted tests, secrets or sensitive logging, unsafe migrations, missing requirements, and for UI changes broken states or mobile layout. Run tests and lint. Report findings ordered by severity with file and line and how to reproduce. Do not change code until I approve.
```

## Fix prompt (when something is broken)

```text
Follow AGENTS.md. Problem: <what you did, what you expected, what happened, error text or screenshot>. First reproduce it with a failing test, explain the cause, then make the smallest fix. Do not weaken security checks or tests.
```

## Design polish prompt (if a page looks poor)

```text
Screenshot <page> at 1440x900 and 390x844 in light and dark. Critique it as a senior product designer on hierarchy, alignment, spacing, density, consistency, empty and error states, and readability. List the 10 biggest problems, fix them using existing design tokens only, and show before and after screenshots. Do not change behaviour.
```

## What Codex cannot do for you

- Hire an **independent security review** before real sensitive data goes in.
- Get a **lawyer** to review privacy terms and data protection duties (for India, ask about the DPDP Act).
- Register domains, hosting, email and sign-in apps, and pay for them.
- Practise a **restore from backup** yourself.
- Talk to companies and decide what matters to them.
