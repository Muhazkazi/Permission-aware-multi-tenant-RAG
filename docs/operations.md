# Operations guide

Run commands from the repository root in PowerShell. Choose the [sample deployment](#dedicated-docker-compose-staging)
for the browser demo, [local Python](#local-setup-powershell) for API development or
[Docker Compose](#docker) for the full upload pipeline. See the [API reference](api.md)
for requests, upload limits and search behavior.

[Benchmarks](#benchmarks) · [Monitoring](#monitoring-and-measured-search-latency) ·
[Capacity planning](#pre-deployment-checks-and-capacity-planning) ·
[Company provisioning](#company-provisioning-and-tenant-administration) ·
[Privacy](#privacy-and-company-closure)

## Dedicated Docker Compose staging

Use Docker Desktop in Linux container mode and a free loopback port 8000.
A fresh checkout needs an unused `rag-demo` project. If Docker already has demo
volumes, use their original checkout and matching `.env.demo.local`. The launcher
refuses to generate replacement credentials for existing data.

```powershell
.\scripts\start-demo.ps1
```

The runner builds a separate Compose project named `rag-demo`, waits for MySQL,
migrates `rag_demo` to the current Alembic head and seeds `rag_demo_chunks`
through the real upload API. All Python commands run inside the demo API image.
It creates an ignored `.env.demo.local` on first use with separate random MySQL,
JWT and demo secrets. Keep this file for subsequent starts. Re-running verifies
existing documents and reapplies the demo grants.

The launcher opts this staging API into `DEMO_MODE=true`. Follow the [Vite instructions](demo-script.md#before-the-call), open [Sign in](http://127.0.0.1:5173/sign-in)
and choose **Demo account → Try demo**. Use separate browser profiles for
HR and employee. Follow the [ten-minute demo](demo-script.md) and
[pilot worksheet](pilot-feedback.md) with fictional data only.

The default is `DEMO_MODE=false`. The quick-login endpoint exists only in
demo mode. It verifies a fixed sample account using the dedicated
`DEMO_PASSWORD_KEY` (at least 32 random characters), checks the seeded
company and user IDs and refuses accounts requiring MFA. Anyone who can
reach the demo can use its fictional admins. Never expose it publicly or
point it at customer data. Both API and worker reject demo mode at startup
when `APP_ENV` is `production` or `prod`, ignoring case and outer whitespace.

The optional `-SwitchApi` flag allows the runner to
pause an API from this checkout already using port 8000. It leaves the primary
MySQL and Qdrant services running. The demo has its own volumes, uses
`mysql:3306` and `qdrant:6333` internally, and publishes their host loopback
ports at 13307 and 16333. Host-side database URL edits are unnecessary.

```powershell
.\scripts\start-demo.ps1 -Stop
# If you switched away from the original API, restore its existing container.
docker compose start api
```

Run the full benchmark from PowerShell after the demo reports that the sample companies are ready.

```powershell
docker compose -f docker-compose.yml --env-file .env.demo.local -p rag-demo exec -T api python -m scripts.run_benchmarks --staging-url http://127.0.0.1:8000
```

The benchmark writes retrieval audits and temporarily revokes and restores
each HR salary grant. It also creates and deletes a test upload per company.
The worker cleans up the files and vectors. Tombstones and audit history remain.
A MySQL advisory lock serializes corpus tools.

## Prerequisites

- Python 3.11 or newer
- Docker Desktop in Linux container mode for file processing

## Local setup (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Set unique MySQL passwords and a random `JWT_SECRET_KEY` of at least 32 characters
in the untracked `.env`. Match `DATABASE_URL` to the development database credentials
and host port (by default `127.0.0.1:3307`). Keep secrets out of version control.
Activate the virtual environment in each new PowerShell session.

```powershell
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

## Docker

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
# Set the MySQL passwords and JWT secret as described under Local setup.
$env:API_HOST_BIND = "127.0.0.1"
docker compose build api worker parser scanner
docker compose up -d --wait mysql redis qdrant
docker compose run --rm --no-deps api alembic upgrade head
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
docker compose run --rm --no-deps api alembic upgrade head
docker compose up -d --no-build --force-recreate api worker
```

## Health check

Check the running API in another PowerShell window.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

A development instance returns the following response. The managed demo reports `staging`.

```json
{"status":"ok","environment":"development"}
```

Interactive API documentation is available at `http://127.0.0.1:8000/docs`.

## Company provisioning and tenant administration

Company provisioning runs in the operator CLI. On a migrated development
stack, start the mail catcher and create a company. The create command
prints the company UUID. Use that UUID for the next command.

```powershell
docker compose --profile mail up -d mailpit
docker compose exec api python -m scripts.company create --slug north-star --name "North Star"
$companyId = Read-Host "Company UUID"
docker compose exec api python -m scripts.company invite-admin --tenant $companyId --email first@example.test
```

Open the development inbox at http://127.0.0.1:8025. Send the invitation
token and a new password (at least 12 characters) in the JSON body of
`POST /auth/invitations/accept`. The response contains the tenant UUID
for identification. Use the company slug in the invitation email to log in.

See [tenant administration](api.md#tenant-administration) for invitation rules, roles and grants.
Choose the appropriate command for the company UUID. Run each operation separately.

```powershell
docker compose exec api python -m scripts.company suspend --tenant $companyId
# To restore service later
docker compose exec api python -m scripts.company reactivate --tenant $companyId
```

Suspension blocks login and requests with existing bearer tokens. Reactivation
restores access for active users, after a fresh login. Sessions revoked during suspension stay revoked.

### Operator changes to document access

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

## Qdrant and embeddings

Compose binds Qdrant HTTP to loopback port 6333 and persists it in `qdrant_data`.
Keep the Compose network and direct Qdrant access restricted to trusted services
and operators. Direct database clients bypass the API. Local Python defaults to
`http://127.0.0.1:6333`, Compose to `http://qdrant:6333`. Override with
`QDRANT_URL`. The default collection is `rag_chunks_v1` and uses 384-dimensional
cosine vectors. `EMBEDDING_PROVIDER=local` uses reproducible lexical feature
hashing without model downloads. To switch a populated installation to
MiniLM, follow [offline provisioning and reindexing](../evaluation/README.md).
Keep the base collection name and provider in place. The SQL pointer selects
the new collection and its encoder together. A mismatched size or metric
fails closed. [Evaluation results](../evaluation/README.md#measurements) cover
recall, citations, refusals, latency and forbidden results.

## Audit storage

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

## Feedback totals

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

Use the [operator runbook](privacy-operations.md) for company export,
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
Audit retirement is a [privileged job design](privacy-operations.md#separate-privileged-audit-retirement-design).
The backup operator must configure expiry and replay closures before restoring service.

Read the [threat model](threat-model.md), [security checklist](security-checklist.md)
and drafts for [privacy](legal/privacy-notice.md), [terms](legal/terms.md),
[data processing](legal/data-processing-agreement.md) and
[external processors](legal/external-processors.md) before deployment.

## Benchmarks

### Local demo and evaluation

The seed contains three companies with an employee, an HR user and an admin
in each. Each company has a visitor policy, finance instructions, a runbook
and a confidential salary worksheet.

Run these commands independently from the checkout with the development environment active.

```powershell
python -m scripts.seed_demo
python -m scripts.run_benchmarks
python -m scripts.run_benchmarks --format json --samples 100
pytest -q tests/test_adversarial_leakage.py
```

Each local command creates its own disposable SQLite database with foreign keys,
in-memory Qdrant and temporary private uploads. The benchmark seeds its own
corpus and runs the application routes through FastAPI TestClient. Markdown is the
default output. A leak or failed positive control gives a nonzero exit code.

The [benchmark](../scripts/run_benchmarks.py) scans responses for forbidden
document IDs, chunk IDs and text markers. It checks search hits and citations
against allowed document and chunk pairs. A successful search must return
all expected chunks in this small corpus. Answerable control questions must
produce grounded citations. Spoofed body fields must yield HTTP 422.

The matrix covers tenant boundaries, roles, prompt injection and identity
spoofing. Each company also contributes post-revocation probes and a temporary
upload. The owner can read the confidential upload while an admin sees only
metadata. After the owner makes it public, all company personas must be able
to retrieve and cite it. The script simulates processing and failure in SQL
with vectors still present, restores readiness, deletes the document and
probes before local cleanup. The staging worker may clean up during those probes.

The pytest suite additionally uses a provider that quotes every supplied chunk
for targeted injection queries, so a refusal cannot hide forbidden context.
It repeats both endpoints with the same JWT across direct grants and revokes,
role removal, account disabling and reclassification. For the restricted
documents it inspects the Qdrant filter and injects a stale point alongside
legitimate hits to exercise the independent SQL check. A ranking regression
checks both the raw scores and the actual filter and limit sent to Qdrant.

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

The [scale script](../scripts/scale_benchmark.py) alternates an unfiltered
vector query with an authenticated search. Only the synthetic baseline omits
the access filter. After one warmup per query, it times the SQL allowlist,
filtered ranking and verification inside each full request. The full request
includes authentication, local embedding, database work, audit commit and
serialization. It excludes login and answer generation.

The Windows run on December 14, 2026 used 5,000 chunks in 251 documents,
126 readable by the benchmark user, with local 384-dimensional embeddings,
cosine distance and `top_k=5`. It used four warmups and 100 sequential samples
per stage. The local demo benchmark was also running on the host. Qdrant
reported zero indexed vectors at the start, so the timings do not establish
HNSW performance. The revocation trial verified the directly granted document
ranked first, revoked the grant and checked that the same token retrieved
another permitted document on its first search.

## Monitoring and measured search latency

See [Phase 11 operations and load results](phase-11.md) for the
private dashboard, email test, backup heartbeat, and repeatable MySQL and
server Qdrant probes. The load driver uses real HTTP and a separate synthetic corpus.

## Pre-deployment checks and capacity planning

Run `.\scripts\verify-image.ps1` from PowerShell with Docker Desktop in Linux
container mode. This builds from scratch under a generated tag, runs the
installed wheel outside the source tree with no network or credentials, two
private IPC mounts, a read-only root filesystem and temporary scratch space, then
removes the verification image. It checks dependencies, route registration,
Alembic revision discovery, actual PDF extraction and Linux storage safeguards.
The procedure uses the project's dependency ranges. Repeat builds can resolve
different package versions.

**Storage boundary.** Provision the upload root on a dedicated private filesystem
or volume. On Linux the service requires its own UID and no group/other access
on the root and tenant directories (normally 0700). It traverses from the
filesystem root using no-follow directory descriptors. Creation and unlink use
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

### Isolated scanner and parser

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

## Tests and linting

```powershell
pytest -q
ruff check .
```
