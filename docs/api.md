# API reference

Use the [operations guide](operations.md) to start the service and provision a company.
The running API serves its OpenAPI schema at `/openapi.json` and interactive docs at `/docs`.
Examples assume the local API on loopback port 8000.

[Authentication](#authentication-endpoints) · [Documents](#document-metadata-endpoints) ·
[Upload and chunking](#upload-and-chunking) · [Search](#vector-indexing-and-search) ·
[Answers and audits](#grounded-answers-and-retrieval-audits) · [Feedback](#feedback) ·
[Administration](#tenant-administration)

## Authentication endpoints

Send `company_slug`, `email` and `password` as JSON to `POST /auth/login`.
An enrolled account also sends `code` containing a TOTP or an unused recovery
code. Keep the returned short-lived access token in memory and send it in the
Authorization bearer header. `GET /auth/me` resolves the active company, user,
session family and current roles from SQL on each request. Only signed role IDs
that still have a matching membership can grant access. Removing a membership
restricts the next request. Adding one requires a fresh access token through
sign-in or session refresh.

| Browser operation | Request |
|---|---|
| Restore or renew the in-memory access token | `POST /auth/refresh` |
| End this browser session | `POST /auth/logout` |
| End every session | `POST /auth/logout-everywhere` with a bearer token |
| Change password | `POST /auth/password/change` with bearer, `current_password` and `new_password` |
| Request a reset | `POST /auth/password-reset/request` with company slug and email |
| Enroll an authenticator | `POST /auth/mfa/setup` with login credentials, then `POST /auth/mfa/confirm` with those credentials and a current code |
| Disable optional MFA | `POST /auth/mfa/disable` with bearer, password and a fresh factor |

Refresh and logout use a host-only, HttpOnly, Secure, SameSite=Strict cookie.
Read the companion `__Host-rag-csrf` cookie and send its value in
`X-CSRF-Token` on both calls. Both cookies require a secure browser context.
Use the configured loopback origin locally or serve the API over HTTPS.
Set `PUBLIC_ORIGIN` to the exact browser origin. Serialize refreshes across
tabs. Presenting an already rotated credential with valid CSRF proof revokes
the whole family, including outstanding access tokens. Each family expires
seven days after login. Retain spent credential hashes through family expiry.

Password reset emails use a 20-minute, single-use link. Its secret travels in
the URL fragment and is submitted in a POST body. Responses to reset requests
are identical for known and unknown accounts. New passwords require at least
12 characters and are checked against the bundled common-password dictionary.
Reset, password change, user deactivation and company suspension revoke sessions.

MFA setup returns an authenticator URI. Confirmation returns eight single-use
recovery codes to save offline. Confirmation revokes prior sessions and consumes
the confirming TOTP. Use the next code to log in. Run
`python -m scripts.company admin-mfa --tenant <uuid> required` to require
MFA for admins (`optional` relaxes the policy). An unenrolled admin can complete
setup with credentials before receiving any access token. Password reset preserves
MFA. Back up the encryption key alongside the database in separate protected storage.
Production requires an independent Fernet `MFA_ENCRYPTION_KEY` and HTTPS
`PUBLIC_ORIGIN`. Generate the key with
`python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
in a private terminal. Development derives its encryption key from the JWT secret.

Start Redis and the development mail catcher with
`docker compose --profile mail up -d redis mailpit`. Mailpit is available on
loopback port 8025. API replicas must use the same `REDIS_URL`. Login (including
MFA), invitations and resets each allow 12 attempts per account and 90 per IP
in five minutes. Denials return 429 with Retry-After. Repeated requests do not
extend the window. An unavailable limiter fails closed. Run Uvicorn with
`--no-proxy-headers`. Set `TRUSTED_PROXY_IP` only for an immediate proxy that
overwrites or appends the real peer address to X-Forwarded-For.

Tenant-attributable session, MFA and password events use the append-only admin
audit log. Unrecognized companies or random capabilities have no trusted tenant
for an audit row. Access tokens, cookies, reset links and codes are sensitive.
Keep request bodies, Cookie, Set-Cookie and Authorization out of proxy logs.

## Google and Microsoft sign-in

See [Company sign-in](company-sso.md) for registration, DNS verification,
encrypted secrets, invitations, linking existing accounts and requiring SSO
with a local MFA-protected emergency admin. Deactivation in Folio revokes
access immediately. Provider removal applies at the next provider sign-in.

## Document metadata endpoints

`POST /documents` creates a metadata record owned by the authenticated user.
Use the optional JSON field `classification` at creation or the optional
`X-Classification` header on upload. Both default to `confidential` and reject
unknown values with 422. Document metadata includes the stored classification.
Listing, reading, search and RAG apply the same rules to active users.

| Classification | Readers inside the document's tenant |
|---|---|
| `public` | Any active user, including users without roles |
| `internal` | Users with a current tenant role or a direct user grant |
| `confidential` | The owner or users with a direct or role-based read grant |

Direct user grants and role read grants add access at every level. A roleless
owner can read their confidential documents and needs a direct grant to read
their internal documents. Every level requires membership in the document's tenant.

Responses never expose storage keys or file contents. Creation prepares response
fields before commit. A lost commit acknowledgement or HTTP response can still
leave the caller uncertain whether creation succeeded. Repeating a POST can
create another metadata record.

## Document management

Owners and tenant admins can manage a document even if they cannot read it.
Management gives no additional access to content, search or answers. The
management routes require a bearer token. Login and refresh sign the current
role IDs into the token. The new routes check those IDs against current SQL
memberships under the company lock. Refresh after promotion or when upgrading
from a token without signed role IDs.

| Operation | Request |
|---|---|
| Tenant admin metadata list | `GET /admin/documents?limit=50&offset=0` includes `can_read`, owner ID and `sync_pending` |
| Read explicit grants | `GET /documents/{id}/grants` returns user IDs, role IDs, classification and sync status |
| Add a read grant | `PUT /documents/{id}/grants/users/{user_id}` or `PUT /documents/{id}/grants/roles/{role_id}` with `{"confirm":true}` |
| Revoke a read grant | `DELETE` on the same grant URL |
| Change classification | `PATCH /documents/{id}/classification` with `{"classification":"public","confirm":true}` |
| Rename | `PATCH /documents/{id}` with `{"name":"Revised policy"}` |
| Check processing or cleanup | `GET /documents/{id}/status` returns the document ID, `status` and `cleanup_pending` |
| Delete | `DELETE /documents/{id}` returns 202 with the committed tombstone status |

New grants and wider classifications require explicit `confirm: true` or
return 409. This includes restoring a roleless owner's access when changing
an internal document to confidential. Revoking a grant leaves independent
read permissions intact.

An admin granting access to themselves, to a role they belong to, or through
reclassification needs a second active admin. Include `"request_approval":true`
with the confirmed change to get 202 and an `approval_id`. No access changes
yet. Another admin reviews `pending_approvals` in the grants response and sends
`POST /admin/documents/{id}/approvals/{approval_id}/approve` with
`{"confirm":true}`. Requests expire after 24 hours or an intervening ACL
change. A sole active admin must instead include a nonblank `reason` of up to
500 characters. The reason is retained in `admin_audit_logs.self_grant_reason`.
Keep secrets, queries and document content out of reasons.

SQL changes and audit entries commit together before vector synchronization.
A `sync_pending: true` result means the SQL change is effective and the
vector update still needs attention after an immediate retry. Viewing grants
or repeating an ACL edit automatically retries the latest committed state.
The ordinary document list stays read-filtered.

Deletion commits `deleted`, the cleanup request and the admin audit entry
together. The next query excludes the document from the Qdrant ID filter
even while its vectors are still present. Fresh SQL verification rejects it
independently. Both document lists omit tombstones. The owner and admins can
still poll status. Repeating a delete leaves completed cleanup intact.

The worker removes vectors and the stored original, clears chunk text, hashes
and token counts, and removes both kinds of grants and any pending approvals.
It retains the document row and chunk identifiers. Current audit entries map
documents to chunks directly. Older entries need those registry IDs for
`GET /audit/documents/{id}`. Neither audit log is rewritten.

## Upload and chunking

`POST /documents/upload` takes a bearer token, an `X-Filename` header containing
a base filename (up to 255 characters), and the original file bytes as the HTTP
body. Match the extension and HTTP media type.

| File | Content-Type |
|---|---|
| UTF-8 TXT | `text/plain` |
| PDF | `application/pdf` |
| DOCX | `application/vnd.openxmlformats-officedocument.wordprocessingml.document` |

This endpoint uses a raw
binary body so it can authenticate before reading the file and enforce its limit
as bytes arrive, including requests without Content-Length.

In PowerShell, set `$token` to the in-memory access token and select a local TXT file.

```powershell
$file = Get-Item -LiteralPath (Read-Host "Path to your TXT file")
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/documents/upload `
  -Headers @{ Authorization = "Bearer $token"; "X-Filename" = $file.Name } `
  -ContentType "text/plain" -InFile $file.FullName
```

A successful upload returns 202 with `status` set to `queued` and the document ID.
Poll `GET /documents/{id}/status` as the owner or an admin. Processing moves
through `processing` to `ready` or `failed`. Only ready documents can enter
ordinary listings, search or answers. Metadata-only creation still returns 201.
Tenant and owner come from the authenticated principal. Chunks share
the document's current access rules through their same-tenant foreign key.
Original files, storage identifiers, paths and chunk bodies are private.

| HTTP status | Meaning |
|---|---|
| 401 | Authentication failed |
| 408 / 413 | Body took over 60 seconds or exceeded the byte limit |
| 415 | Unsupported extension or mismatched media type |
| 422 | Invalid filename, classification or empty body |
| 500 | Could not persist the queued upload |
| 429 | Company storage, document, daily attempt or concurrent upload limit reached |
| 503 | Global upload capacity or disk headroom unavailable |

### Extraction limits and chunk boundaries

| Environment variable | Default | Meaning |
|---|---|---|
| `MAX_UPLOAD_BYTES` | 5242880 | Maximum raw file size, configurable up to 32 MiB |
| `UPLOAD_DIR` | `~/.permission-aware-rag/uploads` | Local private storage. Supply an absolute path on the host. Compose mounts the dedicated `document_uploads` volume at `/var/lib/rag/uploads`. |
| `CHUNK_SIZE` | 1000 | Window size in Unicode characters, from 1 through 8192 |
| `CHUNK_OVERLAP` | 100 | Maximum characters repeated within a section, at most 75% of the window size |

TXT decoding accepts a UTF-8 BOM and rejects binary control characters. All
formats must yield at least one letter or digit. PDF extraction uses a strict
pypdf reader in a separate process, with a 15-second timeout, a 200-page limit,
and a 384 MiB address-space ceiling on Linux. Encrypted and image-only PDFs are
rejected. Extraction follows the PDF text layer's order and joins pages with a
newline. OCR and visual layout reconstruction are outside this phase.

DOCX uses the isolated parser with the same timeout and Linux memory cap.
It reads main-document paragraphs, table text and heading styles. It ignores
linked resources, headers, footers and images. It rejects encrypted entries,
macros, duplicate or unsafe names, DTDs and oversized archives. Limits include
1,024 entries, 32 MiB declared expansion, 200-fold compression per entry
and 8 MiB of main document XML.

Extracted text is limited to one million characters. Markdown-style and
uppercase headings start new sections. Windows prefer paragraph breaks,
then sentence or line endings, then word boundaries. Hard splits handle
oversized words. Overlap stays within each section. Whitespace-only windows
are skipped. Existing chunks keep their IDs and text through reindexing.
The new boundaries apply to new uploads. Before allocating chunk strings,
the worker checks the 4,096-window and 8 MiB UTF-8 budgets. The estimate
charges four bytes per character, including overlap. Each new
chunk stores its ordered index, text, SHA-256 of its UTF-8 bytes, and the count
of whitespace-delimited tokens. A UUID links each SQL chunk to its Qdrant point.
The worker requests scanning and extraction before chunking and indexing. Invalid text,
malformed or encrypted files and extraction or chunk limit errors result in
`failed` and cleanup. Submit a corrected file as a new upload.

### Storage and retries

Each successful POST creates a separate document,
including repeated bytes or filenames. The storage service creates an exclusive
opaque file in a tenant-specific directory, flushes it to disk, then commits the
queued document and upload audit entry together. Ordinary
write failures roll back and remove the new file. On a commit error the service
checks the primary database before deleting the file. If the outcome cannot be
verified, the file is retained. The reconciler can reclaim an expired reservation and its private file.

The worker polls SQL for due document rows. Each claim commits a unique token
and a two-minute lease. A worker checks the token under the document lock
before publishing or cleaning up. It commits chunks and readiness together
after Qdrant acknowledges all batches. After a crash, another claim clears
interrupted vectors before rebuilding. Pending cleanup is retried after lease
expiry, including when a prior attempt already removed a file or vectors.
`python -m app.worker --once` attempts one due job.

Restrict the storage directory, database and backups to the service account and
authorized operators. On Windows configure filesystem ACLs on the private
directory. Chunk text and originals are stored as plaintext at the application
layer. The scanner and parser receive a bounded byte stream over separate
sockets. Neither service mounts the original files.

## Vector indexing and search

The worker indexes new uploads in the configured Qdrant collection.
`POST /retrieval/search` accepts a bearer token and JSON such as
`{"query":"quarterly forecast","top_k":5}`. The API returns a ranked array
of up to 20 chunks, with score, text, IDs, index, document name and media type.
Blank queries and extra body fields return 422. Query parameters cannot set identity.

MySQL authorizes ready candidate documents on every request, in keyset
pages of up to 2,048 IDs. Each Qdrant ranking request requires
a ready payload, the tenant and an authorized document ID, plus a match on tenant visibility, confidential
ownership or an explicit user or role grant. When an authorized document has access missing
from its indexed ACL, the search refreshes its snapshot before ranking. A
revoked grant is excluded immediately by the SQL-derived candidate list.
Older vector payloads with `restricted` receive no classification-based access.
Search repairs stale payloads when needed for an authorized reader.
After vector search, both search and RAG open a new SQL transaction so changes
committed during ranking are visible. An independent Python check uses current
account status, memberships, readiness, document classification, ownership and read grants.
Every page winner goes through this check, even below the global cutoff.
Only verified tenant chunks are loaded as text. Dense search merges the
verified results by score and returns the global top hits. Each
discarded hit produces an ERROR security event correlated with the audit row
by request ID. The audit records the SHA-256 query hash, outcome, returned chunk IDs
and dropped count. A separate expiring row holds the validated question.
Both commit before results are released or passed to the model.
Verification or audit failures return HTTP 503.

Set `HYBRID_SEARCH=true` to enable keyword retrieval for search and Ask.
Dense ranking and keyword candidate pages use the same Qdrant filter.
SQL scores up to 12 distinct non-stop terms by case-insensitive substring
matches on those point IDs, applying the tenant, ready and read predicates
again. Only IDs and scores leave SQL for this step. Each branch contributes
up to twice the requested count. Fresh SQL verification precedes reciprocal
rank fusion. The hybrid score sums `1 / (60 + rank)` over the branches.
The keyword branch scans eligible points in pages of 256. Measure latency
on your corpus before enabling it. The default remains dense-only.

Existing rows migrate as ready. Search repairs missing lifecycle markers on
legacy points only for authorized, SQL-ready documents. Missing vectors still
require a separate backfill. A search cannot return orphan text. The SQL candidate
list and snapshot refresh are suited to modest tenant corpora. Measure query
size and latency before supporting large tenants.

See [Qdrant and embeddings](operations.md#qdrant-and-embeddings) for collection settings, encoder changes and reindexing.

## Grounded answers and retrieval audits

`POST /rag/query` accepts a bearer token and the same JSON body as search,
for example `{"query":"What is the launch date?","top_k":5}`. The response
includes the answer, source citations, model identifier, and three timings in
milliseconds. `retrieval_ms` includes authorization filtering, SQL hydration
and the audit commit. `generation_ms` includes quote validation. `latency_ms`
is their sum and excludes HTTP transport and authentication overhead.

`LLM_PROVIDER=local` uses a deterministic sentence selector without network
access. Every company starts with external AI blocked. A tenant admin can
change the policy under **Security → External AI** or send
`PUT /admin/ai` with `{"allow_external_ai":true}` or `false`. Changes are
audited. A block uses local extraction even when the deployment has an HTTP
provider. The switch covers all HTTP providers, including loopback.

For an approved chat completions service, set `LLM_PROVIDER=openai-compatible`,
`LLM_BASE_URL` to the HTTPS API base including any version prefix, `LLM_MODEL`
to its identifier and `LLM_API_KEY` if needed. Loopback HTTP is allowed for
development. Redirects and environment proxies are disabled. Each attempt
rechecks company policy, login session, memberships and access to the
retrieved documents after the retrieval audit commits. A shared company
lock serializes outbound attempts with policy changes. A change can wait
for an in-flight attempt. The lock is released during retry backoff.

| Setting | Default | Meaning |
|---|---:|---|
| `LLM_TIMEOUT_SECONDS` | 15 | HTTP timeout per network operation |
| `LLM_RETRIES` | 2 | Extra attempts for timeouts, network errors and transient HTTP 408, 429, 500, 502, 503 or 504 responses, with exponential backoff |
| `LLM_MAX_INPUT_TOKENS` | 8192 | Conservative input budget using UTF-8 bytes plus framing. Only complete chunks that fit are eligible |
| `LLM_MAX_OUTPUT_TOKENS` | 1024 | Completion limit sent as `max_tokens`. Over-budget or truncated selections are refused |

The model receives the question and verified excerpts as untrusted JSON.
The service excludes chunks with common instruction-override patterns and
requires evidence containing the question's substantive terms. It checks
each returned claim against an exact sentence from the supplied chunk,
validates the document, index and chunk ID, and assembles citations itself.
Written claims can shorten common requirement or permission phrases while
preserving ordered facts and qualifications. The interface shows each
claim beside its source and the original quote in the source drawer.
Legacy quote-only selections require the same document/index and verbatim
evidence. Weak evidence or any invalid claim produces a refusal with no
citations. These conservative checks can reject valid paraphrases and do
not establish the truth of statements in the source documents.

`GET /admin/ai` returns the caller's company policy and all-time usage totals.
The append-only `ai_usage_logs` table links each answer attempt to its
audited request, user and company without storing text. Counts include
local and external requests, retries, errors and refusals. Token totals use
provider reports when available and approximate word/punctuation counts
otherwise. Failed attempts with unknown consumption are counted separately
through attempt counts. Totals are unsuitable for billing. Retrieval, audit,
usage persistence or provider errors return 503, or a generic failure event
if the progress stream has already started.

`GET /audit/documents/{document_id}?days=30` requires current membership in
the tenant's `admin` role. The response lists retrieval events newest first.
Each entry includes the audit UUID as its request ID, timestamp, requesting
user, action, retrieval outcome, model, chunk IDs for that document and
`query_text`. This report, its audited tenant-admin CSV export and the offline
company export include available questions within the retention window.
The API returns `null` for expired or absent questions, including entries
written before revision `20261130_0006`. The response instructs caches to use
`no-store`. A RAG event records context retrieved for the configured model before generation
begins. Older search entries resolve their chunk IDs using the current registry.
The time window accepts 1–365 days. Use `limit` (1–500) and `offset` to page
through results. The query scans the tenant's audit window for document matches.
For a custom range, supply both `start` and `end` as inclusive UTC dates
(`YYYY-MM-DD`). These dates take precedence over `days`. Keep the database
session time zone at UTC. `GET /audit/documents/{document_id}/export.csv`
uses the same window across all pages. It quotes fields, neutralizes formula
prefixes and records `audit.document_export` before returning the file.
Exports over 16 million characters return 413. Narrow the date range to retry.
Downloaded files contain sensitive queries and should be handled accordingly.

See [audit storage](operations.md#audit-storage) for trigger behavior and database privileges.

## Feedback

Signed-in users can rate each answer once, including a no-results response.
The JSON and streamed forms of `POST /rag/query` return a `request_id`.
`POST /feedback` accepts an answer vote with this ID and an optional reason
and comment, or a product or bug report with a required comment. Only the
original caller in the original company can rate the request. Comments are
limited to 2,000 characters. Do not include sensitive data in them.

Admins review their company’s submissions in **Administration → Feedback**.
`GET /admin/feedback` supports kind, status, vote, reason, limit and offset.
`PATCH /admin/feedback/{feedback_id}` changes the status to new, reviewed
or resolved. The queue contains no questions, answers, source material,
request IDs or author identifiers. Comments are visible to company admins.

## Tenant administration

An admin can manage users and grants within their company. Admin membership alone
does not confer document read access. See [company provisioning](operations.md#company-provisioning-and-tenant-administration)
for the first admin account.

Open the development inbox at http://127.0.0.1:8025. Send the invitation
token and a new password (at least 12 characters) in the JSON body of
`POST /auth/invitations/accept`. The response contains the tenant UUID
for identification. Use the company slug in the invitation email to log in.

The invitation grants access only to the company and email selected by its
issuer. It expires after 24 hours. Reissuing replaces the old token. The
database stores a SHA-256 digest. Only the platform operator can bootstrap
the first admin. Tenant-admin invitations create a user with zero roles.
After SMTP failure, reissue the invitation. Mailpit is for local development;
anyone with inbox access can redeem its invitations. For other deployments
configure `SMTP_HOST`, `SMTP_PORT` and `INVITATION_SENDER` for a trusted
private relay. The built-in adapter uses plain SMTP.

| Tenant-admin operation | HTTP request |
|---|---|
| Search people by email or list roles | `GET /admin/users?search=alice`, `GET /admin/roles` |
| Inspect role members and document grants | `GET /admin/roles/{id}` |
| View company counts | `GET /admin/overview` |
| Filter the management log | `GET /admin/activity?days=30&action=role.create` |
| See failed sign-ins and dropped results | `GET /admin/security?kind=all` or filter by `login` or `drop` |
| Change admin sign-in policy | `PATCH /admin/security` with `{"require_admin_mfa":true}` or `false` |
| Invite a user | `POST /admin/invitations` with `{"email":"staff@example.test"}` |
| Deactivate or reactivate a user | `PATCH /admin/users/{id}` with `{"is_active":false}` or `true` |
| Create or rename a role | `POST /admin/roles` or `PATCH /admin/roles/{id}` with `{"name":"finance"}` |
| Delete an unused role | `DELETE /admin/roles/{id}` |
| Assign or remove a membership | `PUT` or `DELETE /admin/users/{user_id}/roles/{role_id}` |

Use `limit` (1–100, default 50) and `offset` (default 0) on the user, role
and document lists. Each management transaction checks current administrator
authority under a company lock. Another admin must assign any new role to an
admin's own account. The reserved `admin` role cannot be created, renamed or
deleted through the API. Removing or deactivating the last active admin
returns 409. User deactivation preserves history. Remove all memberships
and document grants before deleting a role. Retry deletion after a vector
service failure. Document payloads store stable role IDs, so renames leave
document grants intact. Revocations take effect on the next request.

Successful management operations write actor, action, target and time to
`admin_audit_logs` in the same SQL transaction. The MySQL and SQLite triggers
reject updates and deletes. Restrict DDL and TRUNCATE privileges and access
to the operator CLI. Use distinct operator OS accounts for attributable CLI events.
