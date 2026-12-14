# Permission-Aware Multi-Tenant RAG

This document-assistant API supports private TXT, PDF and DOCX uploads, tenant-scoped
search, and grounded answers with citations to authorized documents.

For uploads, start the [Docker stack](#docker), apply migrations and
[provision a company](#company-provisioning-and-tenant-administration).
Use the [browser setup](frontend/README.md) for the React client or the
[local setup](#local-setup-powershell) for API development.
See the [architecture](docs/architecture.md) and [build guide](docs/build-guide.md).

## Product tour

![Desktop Ask with a cited answer from a sample expense policy](docs/screenshots/ask-answer.png)

| Sign in | Browse documents | Check a citation |
|---|---|---|
| ![Mobile company sign-in](docs/screenshots/sign-in.png) | ![Dark mode document cards](docs/screenshots/documents-list.png) | ![Mobile source quotation](docs/screenshots/ask-source.png) |

These browser test captures use synthetic data. See the [review notes](docs/final-review.md)
for accessibility coverage and remaining checks.

## How a question is answered

```mermaid
flowchart LR
    JWT[Verify bearer JWT] --> Roles[Load active user and roles from SQL]
    Roles --> ACL[SQL document allowlist]
    ACL --> Q[Qdrant pre-filter by tenant, document, classification and ACL]
    Q --> Fresh[End first transaction and read fresh SQL snapshot]
    Fresh --> SQL[Independent access check, then hydrate approved text]
    SQL --> Rank[Optional fusion of verified results]
    Rank --> Audit[Commit audit and expiring question in one transaction]
    Audit -->|commit succeeds| LLM[Generate locally or check company policy before HTTP]
    Audit -->|commit fails| Stop[Return 503]
    LLM --> Answer[Validate claims, quotes and citations and record usage]
```

MySQL 8.4 is the system of record for identities, role memberships, grants,
chunk text and audit entries. The project uses MySQL because the deployment
and migration tooling target it, and InnoDB provides transactions and
composite foreign keys for tenant-scoped relationships. PostgreSQL could
serve the relational role. Vector ranking and payload indexes already live
in Qdrant, so the design has no dependency on a PostgreSQL vector extension.

Qdrant applies tenant, document and ACL conditions **before** choosing the
top matches. If sixteen forbidden chunks score above one readable chunk,
ranking first and filtering a single result afterward would lose the readable
one. After ranking, an independent Python check re-reads account status,
roles, ownership, classification and grants in a new SQL transaction. This
sees revocations committed during ranking, even with MySQL repeatable reads.
Only approved chunk text enters the answer context. The API commits its
append-only audit entry before releasing hits or calling the generator.

## Benchmark & Security Results

**Phase 13 verification, December 14, 2026.** Local pytest reported **612 passed,
9 warnings**. Vitest and Playwright each reported **28 passed**. The
[test record](docs/final-review.md) describes the route-access gate, isolated
Docker lifecycle rehearsal and review limits.

The December 14 local run of `python -m scripts.run_benchmarks --format json --samples 100`
observed **0 leaking responses in 594 counted requests** with temporary SQLite,
in-memory Qdrant and the local generator. This is the search and answer matrix
for the three-company corpus. The separate route-access tests cover the full API.

**Leakage matrix, December 12, 2026.** The local run of
`python -m scripts.run_benchmarks --format json --samples 100` observed
**0 leaking responses in 360 counted requests**. It used temporary SQLite,
in-memory Qdrant, FastAPI TestClient and the local extractive provider.
Six personas across two tenants queried six seeded documents and two temporary
uploads through `/retrieval/search` and `/rag/query`.

| Scenario | Counted requests | Leaking responses |
|---|---:|---:|
| Original tenant, role and injection matrix | 180 | 0 |
| First queries after revocation | 4 | 0 |
| Ready document controls | 20 | 0 |
| Admin without read access | 12 | 0 |
| Processing | 48 | 0 |
| Failed | 48 | 0 |
| Deleted | 48 | 0 |

Each tenant's employee uploaded a confidential document. The admin could see
its metadata while only the owner could retrieve its contents. The owner then
made it public, and all three tenant personas had to retrieve and cite it.
The benchmark simulated processing and failure in SQL while keeping indexed
vectors and chunk text intact. It restored readiness, verified access again,
then deleted the document through the API and queried before local cleanup.

The benchmark scanned complete responses for forbidden document IDs, chunk
IDs and text markers. Search had to include all allowed chunks, answerable
questions required grounded citations, and spoofed identity fields in the body
had to produce HTTP 422. Setup, pre-revocation checks and latency samples are
outside the request counts.

An isolated Docker Compose run on the same date also recorded **0 leaking
responses in 360 counted requests** with MySQL 8.4, Qdrant 1.20.2, Redis,
the API and a separate worker. The staging worker could clean up after deletion
while the probes ran.

The pytest suite additionally uses a provider that quotes every supplied chunk
for targeted injection queries, so a refusal cannot hide forbidden context.
It repeats both endpoints with the same JWT across direct grants and revokes,
role removal, account disabling and reclassification. For the restricted
documents it inspects the Qdrant filter and injects a stale point alongside
legitimate hits to exercise the independent SQL check. A ranking regression
checks both the raw scores and the actual filter and limit sent to Qdrant.

**Scale benchmark, December 1, 2026.** The Windows client queried a disposable
Qdrant 1.20.2 Docker server over loopback HTTP. The synthetic corpus contained
5,000 chunks in 251 documents. The benchmark user could read 126 documents.
It ran four warmup queries followed by 100 sequential samples per stage, using
384-dimensional local embeddings, cosine distance, `top_k=5` and nearest-rank
percentiles. Raw search and the full request alternated order.

| Measured stage | Backend | p50 (ms) | p95 (ms) |
|---|---|---:|---:|
| Unfiltered vector search | Qdrant server, HTTP | 7.162 | 28.608 |
| Filtered vector search, including ACL drift check | Qdrant server, HTTP | 16.587 | 43.982 |
| SQL document allowlist | File-backed SQLite | 5.240 | 6.636 |
| Independent permission check and chunk hydration | File-backed SQLite | 13.437 | 15.453 |
| Full authenticated, audited search | FastAPI TestClient + SQLite + Qdrant server | 71.283 | 109.683 |

Stage timings were taken inside the full request, except for the separate
unfiltered baseline. The full timing includes authentication, embedding, both
checks, audit commit and response serialization. The server had payload indexes
and reported zero indexed vectors at the start of measurement. This run does
not establish HNSW performance, MySQL latency, deployed API network latency,
concurrent throughput or external LLM latency.

**Revocation** was timed from entry to the grant-revocation call through receipt
of the first search response that excluded the formerly readable document,
using the same JWT. The scale run took **135.000 ms** for a direct user revoke
and returned another authorized document at rank one. In the small in-memory
Qdrant/SQLite run on December 12, revoking the HR role's salary grant took
**67.958 ms** for Acme and **70.262 ms** for Globex. Each value is one observed interval
including SQL commit, vector ACL sync and the next request.

### Run the demo and evaluation

The current seed contains three companies, nine personas and twelve documents,
including finance instructions. The December 12 matrix used the earlier corpus.

After installing the project with its dev dependencies, run from the checkout:

```powershell
python -m scripts.seed_demo
python -m scripts.run_benchmarks
python -m scripts.run_benchmarks --format json --samples 100
pytest -q tests/test_adversarial_leakage.py
```

Each local command creates its own disposable SQLite database with foreign keys,
in-memory Qdrant and temporary private uploads. The benchmark seeds its own
corpus, logs in over HTTP, and runs the application routes. Markdown is the
default output. A leak or failed positive control gives a nonzero exit code.

### Run the scale benchmark

From the checkout with the dev dependencies installed, use the following
PowerShell commands. The container runs a dedicated Qdrant server. The runner
creates its own temporary SQLite database and a uniquely named collection,
then removes them on exit. It uses synthetic registry rows and the real vector
upsert path. File parsing and corpus setup are outside the measured interval.

```powershell
docker run --rm -d --name rag-scale-qdrant --tmpfs /qdrant/storage -p 127.0.0.1:16334:6333 qdrant/qdrant:v1.20.2
# After http://127.0.0.1:16334/readyz returns 200
python -m scripts.scale_benchmark --qdrant-url http://127.0.0.1:16334 --chunks 5000 --samples 100 --format json
docker stop rag-scale-qdrant
```

For an offline smoke run, use `python -m scripts.scale_benchmark --chunks 100 --samples 5`.
The output identifies the vector, SQL and HTTP backends. Omitting `--format json`
prints a Markdown table.

### Dedicated Docker Compose staging

From the checkout, with Docker Desktop running Linux containers, run:

```powershell
.\scripts\start-demo.ps1 -SwitchApi
```

The runner builds a separate Compose project named `rag-demo`, waits for MySQL,
migrates `rag_demo` to the current Alembic head and seeds `rag_demo_chunks`
through the real upload API. All Python commands run inside the demo API image.
It creates an ignored `.env.demo.local` on first use with separate random MySQL,
JWT and demo secrets. Keep this file for subsequent starts. Re-running verifies
existing documents and reapplies the demo grants.

The launcher opts this staging API into `DEMO_MODE=true`. Start the
[frontend](frontend/README.md), open [Sign in](http://127.0.0.1:5173/sign-in)
and choose **Demo account → Try demo**. Use separate browser profiles for
HR and employee. Follow the [ten-minute demo](docs/demo-script.md) and
[pilot worksheet](docs/pilot-feedback.md) with fictional data only.

The default is `DEMO_MODE=false`. The quick-login endpoint exists only in
demo mode. It verifies a fixed sample account using the dedicated
`DEMO_PASSWORD_KEY` (at least 32 random characters), checks the seeded
company and user IDs and refuses accounts requiring MFA. Anyone who can
reach the demo can use its fictional admins. Never expose it publicly or
point it at customer data. Both API and worker reject demo mode at startup
when `APP_ENV` is `production` or `prod`, ignoring case and outer whitespace.

The demo API binds to loopback port 8000. `-SwitchApi` allows the runner to
pause an API from this checkout already using that port. It leaves the primary
MySQL and Qdrant services running. The demo has its own volumes, uses
`mysql:3306` and `qdrant:6333` internally, and publishes their host loopback
ports at 13307 and 16333. Host-side database URL edits are unnecessary.

```powershell
.\scripts\start-demo.ps1 -Stop
# If you switched away from the original API, restore its existing container.
docker compose start api
```

To run the full benchmark against the running demo from PowerShell:

```powershell
docker compose -f docker-compose.yml --env-file .env.demo.local -p rag-demo exec -T api python -m scripts.run_benchmarks --staging-url http://127.0.0.1:8000
```

The benchmark writes retrieval audits and temporarily revokes and restores
each HR salary grant. It also creates and deletes a test upload per company.
The worker cleans up the files and vectors. Tombstones and audit history remain.
A MySQL advisory lock serializes corpus tools.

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

Platform operators with database access can export cross-company counts.

```powershell
python -m scripts.feedback_totals > feedback-totals.json
# Or run inside a current Compose API container
docker compose exec -T api python -m scripts.feedback_totals
```

This prints one JSON object with total submissions and separate counts by
kind, vote, reason and status. It selects no comments, queries or identifiers.
There is no global web endpoint. Keep small-sample counts internal.

## Privacy and company closure

Use the [operator runbook](docs/privacy-operations.md) for company export,
irreversible closure, retention jobs and restore precautions. Run
`python -m scripts.privacy --help` from a trusted checkout. Provision a separate
operator account and verify all storage targets before running a job.
Export and closure require drained writers. Closure disables the company
and revokes sessions before removing vectors, originals, company cache keys
and mutable SQL records. Retry an interrupted closure with the same company ID.

Configured retention is **30 days** for questions and operational logs,
**90 days** for feedback, **365 days** for audit review and **30 days** for
backups. Schedule expiry jobs separately. Existing audit rows are immutable.
Older plaintext questions can remain in them beyond the visibility window.
Audit retirement is a [privileged job design](docs/privacy-operations.md#separate-privileged-audit-retirement-design).
The backup operator must configure expiry and replay closures before restoring service.

Read the [threat model](docs/threat-model.md), [security checklist](docs/security-checklist.md)
and drafts for [privacy](docs/legal/privacy-notice.md), [terms](docs/legal/terms.md),
[data processing](docs/legal/data-processing-agreement.md) and
[external processors](docs/legal/external-processors.md) before deployment.

## Limitations & Production Roadmap

- File processing requires the isolated scanner and parser. Keep signatures
  fresh, monitor disk pressure and size the single parser against your workload.
- These results cover the specified corpus and access matrix. Production
  latency, larger tenant allowlists and external generation need separate evaluation.
- Authorization reflects the second SQL snapshot. A grant revoked after that
  snapshot takes effect on the next query. Revocation cannot recall text that
  has already reached a client or model.

## Prerequisites

- Python 3.11 or newer
- Docker Desktop in Linux container mode for file processing

## Local setup (PowerShell)

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
# Edit .env and replace the MySQL password placeholders and JWT secret.
# Generate a secret, for example: python -c "import secrets; print(secrets.token_urlsafe(32))"
docker compose up -d --wait mysql redis qdrant
alembic upgrade head
uvicorn app.main:app --reload --no-proxy-headers
```

The API is available at `http://127.0.0.1:8000`. For uploads on Windows use
the [full Compose setup](#docker). A native API and worker need the same private
originals, SQL, Qdrant and embedding configuration. A native Linux worker also
needs access to both isolated services' Unix sockets. There is no host parser.
Do not start an unconnected worker against a live queue. The disposable offline
evaluation and browser test harness substitute synthetic TXT responses and a
clean scanner fixture. Staging uses the real services.

## Health check

In another PowerShell window, run:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

Expected response:

```json
{"status":"ok","environment":"development"}
```

Interactive API documentation is available at `http://127.0.0.1:8000/docs`.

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

## Document metadata endpoints

`POST /documents` creates a metadata record owned by the authenticated user.
Use the optional JSON field `classification` at creation or the optional
`X-Classification` header on upload. Both default to `confidential` and reject
unknown values with 422. Document metadata includes the stored classification.
Listing, reading, search and RAG use the same rules for active users:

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

PowerShell example using an existing token and a local file of your choice:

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

| HTTP status | Meaning |
|---|---|
| 401 | Authentication failed |
| 408 / 413 | Body took over 60 seconds or exceeded the byte limit |
| 415 | Unsupported extension or mismatched media type |
| 422 | Invalid filename, classification or empty body |
| 500 | Could not persist the queued upload |
| 429 | Company storage, document, daily attempt or concurrent upload limit reached |
| 503 | Global upload capacity or disk headroom unavailable |

**Persistence and retries.** Each successful POST creates a separate document,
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

Compose binds Qdrant HTTP to loopback port 6333 and persists it in `qdrant_data`.
Keep the Compose network and direct Qdrant access restricted to trusted services
and operators; direct database clients bypass the API. Local Python defaults to
`http://127.0.0.1:6333`, Compose to `http://qdrant:6333`; override with
`QDRANT_URL`. The default collection is `rag_chunks_v1` and uses 384-dimensional
cosine vectors. `EMBEDDING_PROVIDER=local` uses reproducible lexical feature
hashing without model downloads. To switch a populated installation to
MiniLM, follow [offline provisioning and reindexing](evaluation/README.md).
Keep the base collection name and provider in place. The SQL pointer selects
the new collection and its encoder together. A mismatched size or metric
fails closed. [Evaluation results](evaluation/README.md#measurements) cover
recall, citations, refusals, latency and forbidden results.

Existing rows migrate as ready. Search repairs missing lifecycle markers on
legacy points only for authorized, SQL-ready documents. Missing vectors still
require a separate backfill. A search cannot return orphan text. The SQL candidate
list and snapshot refresh are suited to modest tenant corpora; measure query
size and latency before supporting large tenants.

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
`no-store`. A RAG
event records context retrieved for the configured model before generation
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

MySQL and SQLite reject row updates and deletes with database triggers. SQLite
also guards against replacing an existing audit row on insert. Treat the audit
table, database logs and backups as sensitive because questions can contain
personal or confidential information. Keep HTTP request/response body tracing
off. Application diagnostics use request IDs and omit query text.

These controls apply to ordinary data changes. MySQL `TRUNCATE` uses the
`DROP` privilege and bypasses row triggers. A schema owner can drop the table
or triggers. Compose's development database user has schema-wide privileges.
For production, use a separate migration account for DDL and a runtime account
with only `INSERT` and `SELECT` on the audit table. Grant other table privileges
individually, with no schema-wide or inherited DDL, `TRIGGER`, or grant
privileges. Keep migration credentials outside the API. This prevents the
runtime account from truncating the log or removing its guards. A writer can
still fabricate new rows, and a DBA or SQLite file owner controls the data.
Independent immutable exports can provide evidence beyond that trust boundary.

Trusted database operators can grant read access to one user or role from the
checkout or inside the API container. Supply exactly one recipient per command.

```powershell
docker compose exec api python -m scripts.change_read_grant grant --tenant TENANT_ID --document DOCUMENT_ID --user USER_ID
docker compose exec api python -m scripts.change_read_grant grant --tenant TENANT_ID --document DOCUMENT_ID --role ROLE_ID
```

Use `revoke` for removal. The command commits the tenant-scoped SQL change
before updating every matching Qdrant point. Repeat the same command if vector
synchronization fails. Direct SQL edits bypass this sync path. On every new
request, the SQL allowlist enforces revocations even with stale vector payloads.

Change a document's classification with
`python -m scripts.change_classification confidential --tenant TENANT_ID --document DOCUMENT_ID`.
The command commits the tenant-scoped SQL update first and syncs all points
for that tenant and document. If sync fails, retry the same command. A change
to confidential applies to the next request even while sync is pending.

## Monitoring and measured search latency

See [Phase 11 operations and load results](docs/phase-11.md) for the
private dashboard, email test, backup heartbeat, and repeatable MySQL and
server Qdrant probes. With 50 clients and 100,000 chunks, retrieval p95
fell from 12.10 s to 7.01 s on the test host. Both runs had zero forbidden
results. The long tail still matters for capacity planning.

## Pre-deployment checks and capacity planning

Run `.\scripts\verify-image.ps1` from PowerShell with Docker Desktop in Linux
container mode. This builds from scratch under a generated tag, runs the
installed wheel outside the source tree with no network or credentials, two
private IPC mounts, a read-only root filesystem and temporary scratch space, then
removes the verification image. It checks dependencies, route registration,
Alembic revision discovery, actual PDF extraction and Linux storage safeguards.
The procedure uses the project's dependency ranges; repeat builds can resolve
different package versions.

**Storage boundary.** Provision the upload root on a dedicated private filesystem
or volume. On Linux the service requires its own UID and no group/other access
on the root and tenant directories (normally 0700). It traverses from the
filesystem root using no-follow directory descriptors; creation and unlink use
the same pinned tenant directory. Ancestors must belong to root or the service
UID and must not be group/world writable except for sticky directories. An
existing unsafe root is rejected rather than silently chmodded. Inspect a
pre-existing volume's ownership and permissions before enabling uploads.
On Windows the service checks existing components for reparse points including
junctions. An administrator must apply restrictive ACLs to the root and prevent
other principals from replacing ancestors. The application does not inspect
DACLs or pin Windows directory handles against concurrent replacements.
Use a local service-owned drive. POSIX modes do not establish Windows ACLs.

Upload diagnostics use JSON records under the Uvicorn error logger with
server-generated correlation ID, stage, outcome and optional HTTP status.
Use these IDs to correlate rejection, database, rollback, reconciliation and
cleanup events. Treat failed reconciliation or cleanup as a reason to compare
storage and committed database keys before removing any file.

### Restricted PDF worker design

Compose starts a single-flight parser for TXT, PDF and DOCX and a separate
ClamAV daemon. Both run offline as non-root users with read-only root filesystems,
limited scratch space, all capabilities dropped and no privilege escalation.
Neither receives application secrets, source, a Docker socket or an originals
mount. Only the trusted ingestion worker mounts both IPC volumes, read-only.
It scans the exact bytes with clamd INSTREAM and requires a complete clean
reply. Detections, scanner errors, broken connections and scan timeouts fail
the job before extraction. Failed uploads remain unavailable for retrieval.

The parser has one CPU, 512 MiB RAM and 16 PIDs. A request consists of one
type byte (`T`, `P`, `W`), a four-byte unsigned big-endian length and at most
32 MiB. Replies use a four-byte length and UTF-8 text. Zero means failure.
The supervisor enforces a 15-second child deadline and kills the process
group on disconnect, timeout or invalid output. Both peers cap the reply
at 4,000,000 bytes and one million characters. The worker rechecks text
quality before chunking. Custom worker installations use `PARSER_SOCKET`
and `CLAMAV_SOCKET`. Keep both sockets private.

ClamAV uses the signature databases bundled in the full 1.4 image. It has
no network updater and rejects databases older than 14 days at startup.
Refresh at least weekly and after signature advisories. Check the reported
database date before restarting ingestion. Allow 3 GiB for the scanner.

```powershell
docker compose build --pull scanner
docker compose run --rm --no-deps --entrypoint clamd scanner -V
docker compose up -d --wait --force-recreate scanner
```

### Shared admission and quota design

Use identical operator settings on all replicas. Company admins can view
their own usage and limits under **Security → Company usage** or via
`GET /admin/usage`. Their report contains aggregate counts and byte totals.
Storage counts originals plus all persisted UTF-8 chunk bytes, including
overlap. Disk overhead and vector storage need separate capacity planning.

| Setting | Default | Scope |
|---|---:|---|
| `GLOBAL_UPLOAD_SLOTS` | 16 | All concurrent uploads, including queued work |
| `TENANT_UPLOAD_SLOTS` | 4 | Concurrent uploads in one company |
| `TENANT_STORAGE_BYTES` | 10737418240 | Used plus reserved logical storage |
| `TENANT_DOCUMENT_LIMIT` | 10000 | Documents including metadata-only records and pending work |
| `TENANT_DAILY_UPLOADS` | 1000 | Admitted uploads per UTC day |
| `TENANT_DAILY_QUERIES` | 100000 | Combined search and RAG requests per UTC day |
| `STORAGE_HEADROOM_BYTES` | 268435456 | Minimum free space after reserving capacity |
| `STORAGE_HEADROOM_INODES` | 1024 | Minimum free inodes on reporting filesystems |

Set `QUOTA_OVERRIDES` to a JSON object keyed by company UUID to change any
of the five company limits. For example, in a private environment file use
`QUOTA_OVERRIDES='{"<company-uuid>":{"tenant_daily_queries":500}}'`.
Daily attempts count even when later processing fails. Internal retries of
one operation consume no additional daily attempt. Each new POST is a new
operation. Admission reserves the full maximum original plus 8 MiB for
chunk output before reading the body. A company needs at least that much
unallocated quota to accept another upload.

The primary database serializes global then company counters. A random
document UUID identifies the durable reservation. Receiving leases last
two minutes and are renewed during streaming. A queued upload transfers
ownership to the durable job. Workers fence old generations, renew leases
during processing and convert reserved to actual usage in the same
transaction as publication. Deletion and failure keep the charge until
cleanup succeeds. A worker periodically checks expired receiving operations
against the primary and private storage. Uncertain cleanup retains the charge.
On upgrade, accounting initializes from existing files and SQL chunks under
lock. Pending legacy uploads also count against global capacity. Keep the
original volume mounted throughout migration and first use.

#### Reconciliation and capacity

Run against the writable primary with the normal service volumes. The first
command reports counts only. Review the report and confirm that SQL, the
originals mount and the published collection belong to the same deployment
before using the second command.

```powershell
docker compose run --rm --no-deps api python -m scripts.reconcile
docker compose run --rm --no-deps api python -m scripts.reconcile --apply
```

Apply rechecks expired receipts and removes unreferenced regular files with
generated keys in known company directories and orphan points in the active
collection. It preserves active reservations, pending jobs, registered chunks,
private reindex builds, retired collections and audit history. Unknown
namespaces, unexpected names and missing live originals need operator review.
A failed run can be repeated. Restore the primary and verify volume ownership
before retrying after a failover.

The MySQL health check writes aggregate free bytes, free inodes, tablespace
and binlog sizes into a dedicated read-only client mount. Compose requires a
sample no older than 60 seconds for upload admission. Outside Compose set
`DB_CAPACITY_PATH` to the equivalent sample from `scripts/mysql_capacity.sh`
or monitor database storage independently. Upload admission stops at the
configured headroom. The worker samples between jobs every 30 seconds and
logs `storage_capacity` with growth, oldest outstanding reservation age and
projected seconds to full using the last two samples. Route warnings (twice
the reserve, under seven days, or reservations older than five minutes)
and errors (at reserve or under one day) to operators. Count rejected
`admission` and failed `cleanup` events and `query_admission_rejected` across
replicas. Monitor physical Qdrant storage separately.

## Docker

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
# Edit .env and replace the MySQL password placeholders and JWT secret.
docker compose build api worker parser scanner
docker compose up -d --wait mysql redis qdrant
docker compose run --rm --no-deps api alembic upgrade 20261214_0017
docker compose up -d api worker
```

For an existing deployment with healthy MySQL, use the following sequence
when ready to deploy. Building first makes the new migration available to the
one-off container. Back up the database first. Revision `20261201_0007`
follows `20261130_0006`. It gives existing companies their UUID as a
unique initial slug, marks them active, restricts deletion of assigned roles
and installs the invitations and append-only management audit tables.
Downgrading removes invitation and management audit history.

Compose sets `--log-bin-trust-function-creators=1` on MySQL 8.4. This lets a
trusted migration account with the `TRIGGER` privilege install these triggers
with binary logging enabled. Apply that server setting to an existing Compose
instance during a maintenance window before migrating. Phase 2 revision `20261202_0008` adds session families, hashed refresh credentials,
password-reset state and MFA settings. Upgrading requires everyone to sign in again.
Downgrading loses enrollment, recovery and session data. The MySQL service
reuses its existing named volume. On shared or managed MySQL, have the DBA
approve trigger installation because the trust setting is server-wide.
[MySQL binary logging and triggers](https://dev.mysql.com/doc/refman/8.4/en/stored-programs-logging.html)

Revision `20261212_0009` adds document approval requests, the ACL sync marker
and the single-admin audit reason. Downgrade is blocked to preserve audit history.
Revision `20261212_0010` adds document status and work scheduling. Stop old
API processes before upgrading. Older code cannot enforce deletion or readiness.
Downgrade is blocked while any document is not ready.
Revision `20261213_0011` adds append-only, tenant-scoped security alerts for
dropped retrieval results. It retains historical audits and blocks downgrade.
Revision `20261213_0012` adds feedback and a unique index to enforce request
ownership. Downgrade is blocked while feedback exists.
Revision `20261213_0013` adds the vector collection pointer and resumable build
checkpoints. Downgrade is blocked once a build starts.
Revision `20261213_0014` blocks external AI by default for every company and
adds append-only usage records. Downgrade is blocked to preserve this history.
Revision `20261213_0015` adds quota counters and reservations. Stop all old
API and worker processes first. Downgrade is blocked to protect outstanding
leases and storage charges.
Revision `20261214_0016` adds per-company OIDC registrations, identity
links and SSO enforcement. Existing companies keep their login behavior.
Replace all older API instances before enforcing company sign-in.
Revision `20261214_0017` adds closure state and a tenant- and user-bound
question table. Stop old writers before migrating. Existing audits remain
unchanged. Downgrade is blocked once questions or closure state exist.

```powershell
docker compose build api worker parser scanner
docker compose stop api worker
docker compose up -d --no-deps --wait mysql
docker compose run --rm --no-deps api alembic upgrade 20261214_0017
docker compose up -d --no-build --force-recreate api worker
```

## Google and Microsoft sign-in

See [Company sign-in](docs/company-sso.md) for registration, DNS verification,
encrypted secrets, invitations, linking existing accounts and requiring SSO
with a local MFA-protected emergency admin. Deactivation in Folio revokes
access immediately. Provider removal applies at the next provider sign-in.

## Company provisioning and tenant administration

Company provisioning runs in the operator CLI. On a migrated development
stack, start the mail catcher and create a company. The create command
prints the company UUID. Use that UUID for the next command.

```powershell
docker compose --profile mail up -d mailpit
docker compose exec api python -m scripts.company create --slug north-star --name "North Star"
docker compose exec api python -m scripts.company invite-admin --tenant <company-uuid> --email first@example.test
```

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

```powershell
docker compose exec api python -m scripts.company suspend --tenant <company-uuid>
docker compose exec api python -m scripts.company reactivate --tenant <company-uuid>
```

Suspension blocks login and requests with existing bearer tokens. Reactivation
restores access for active users, after a fresh login. Sessions revoked during suspension stay revoked.
Successful management operations write actor, action, target and time to
`admin_audit_logs` in the same SQL transaction. The MySQL and SQLite triggers
reject updates and deletes. Restrict DDL and TRUNCATE privileges and access
to the operator CLI. Use distinct operator OS accounts for attributable CLI events.

## Tests and linting

```powershell
pytest
ruff check .
```
