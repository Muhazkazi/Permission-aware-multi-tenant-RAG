# Phase 11 operations and load results

## Operator dashboard

After [setting up Compose and migrating MySQL](../README.md), start the
worker, API and one monitor. The local mail catcher is for development.
Keep its inbox private because it also receives invitations.

```powershell
docker compose --profile monitoring up --build -d api worker mailpit monitor
docker compose --profile monitoring run --rm --no-deps monitor python -m scripts.monitor --test-alert
Start-Process http://127.0.0.1:8025
Start-Process .\operations\reports\index.html
```

Check for **[RAG] test** in Mailpit. A local SMTP test was received during
verification. For a real operator address configure `SMTP_HOST`, `SMTP_PORT`,
`ALERT_SENDER` and `ALERT_RECIPIENT` in the untracked environment. Use a
trusted relay accepting mail from the monitor. Non-local relays require
STARTTLS and a valid certificate. SMTP credentials are not supported.
Run the test again after changing delivery settings. Watch the monitor's
own process, log and dashboard timestamp from outside the host. A stopped
monitor or total host outage cannot send its own alert.

Every 30 seconds the monitor writes `index.html` and `metrics.json` in
`operations/reports` by atomic replacement. Restrict filesystem access to
operators. These deployment-wide aggregates have no public HTTP route.
Run one instance per database and dedicated Redis DB. Use `--once` in
place of `--test-alert` for one snapshot and real alert evaluation.
Continuing alerts repeat every 15 minutes. Cleared alarms can fire again
on the next observation. Restarting the monitor resets this cooldown.

| Alarm | Trigger and response |
|---|---|
| Security | Any dropped retrieval candidate in the last five minutes. Inspect the security audit by request ID and check for stale payloads or cross-tenant points. |
| Login | At least `LOGIN_ALERT_THRESHOLD` (12) failures in five minutes across the deployment. Uses the larger of SQL denials and HTTP login denials including throttles. Review sign-in audits. |
| ACL | A pending document last updated at least `ACL_MAX_AGE_SECONDS` (300) ago. Check Qdrant and retry synchronization. A later metadata write can reset this age estimate. |
| Backup | Missing, malformed, failed, future-dated or stale status. The default maximum age is 26 hours. Inspect the backup job and validate restores. |
| Disk | Missing samples or at most twice the configured headroom in bytes or inodes. Byte thresholds also allow for outstanding reservations. Inspect originals and MySQL volumes. |
| Service | API health, Qdrant readiness, SQL reads, Redis access, worker heartbeat or a synthetic scan and parse fails. The worker publishes every 30 seconds with a 180-second expiry. A long blocked job can trip this alarm. |

The backup job must atomically replace `operations/backup/status.json`
after each attempt. Write an object with boolean `ok` and numeric
`last_success_unix` in UTC seconds. On failure set `ok` to false and
retain the previous success time. The monitor mounts this directory
read-only. It does not create backups. Without a job the alarm stays on.

The capacity panel separates ready, queued and processing documents
from quota counters. Storage totals reflect the admission ledger, which
bootstraps legacy files on first storage use. Daily counters reset at
midnight UTC. Peak company utilization takes the largest fraction across
company limits and respects overrides.

Compose enables `MONITORING_ENABLED` for API and worker. Request events
use a server-generated UUID returned in `X-Request-ID` and reused as the
retrieval audit ID. Upload correlation uses the same UUID without hyphens.
Route templates, status, failure flag and stage timings exclude raw URLs,
headers, exception messages, prompts and document text. Keep access logging
off at proxies too. Existing protected SQL audits have separate access rules.
Redis stores counts and elapsed-time histograms for 15 minutes. The dashboard
combines the current and four preceding minute bins. p50 and p95 show bucket
upper bounds, with overflow above 30 seconds. Errors include 4xx, 5xx and
failed response streams. HTTP includes queue time. Stage times accumulate
across pages. Metrics delivery is best effort. Audit persistence is mandatory.

## Retrieval design

1. Admit at most `SEARCH_CONCURRENCY` searches and RAG requests per API
   process (default 10). Wait on the event loop before taking a database
   connection. Slow model streams occupy a slot. Size this against the
   SQL pool, service capacity and replica count.
2. Read SQL-authorized, ready IDs in keyset pages of 2,048. Grant subqueries
   are scoped to the tenant and verified user or active signed roles.
   MySQL returns a bounded JSON array and computes the cursor with MAX in
   database collation. Continuations use the existing tenant and ID index
   to avoid repeated storage-key sorts. There is no cross-request ACL cache.
3. For each page Qdrant requires the tenant, an explicit allowed document
   ID, readiness and classification or user/role visibility before ranking.
   Both hybrid branches use this filter. The separate drift scan reads only
   identifiers within the authorized page and repairs only affected documents.
4. End the read snapshot. In fresh SQL independently check **all** page
   candidates, including losers, against current account, tenant, memberships,
   grants, document state and point-to-chunk mapping. Record each violation.
   Hydrate approved text only. Merge by score, or fuse the verified global
   branch leaders. Commit the retrieval audit before returning hits or
   invoking a model. External model attempts reauthorize the submitted IDs.

Paging bounds each ID filter and SQL batch, while total work still grows
with access breadth. The verifier holds at most the per-page winners from
each branch. Approximate vector search can return different neighbors
across partitions. Security tests cover both branches and a mid-search
revocation below the final cutoff.

## Results on December 13, 2026

Baseline `0cd19c1` and the working tree used the same isolated Docker
data, MySQL 8.4 and Qdrant server 1.20.2. Times below are measured in
milliseconds, using nearest-rank HTTP percentiles rather than dashboard
buckets. Each cell shows **before → after**.

| Concurrent users | Requests per version | p50 | p95 | HTTP errors | Revocation to safe response |
|---:|---:|---:|---:|---:|---:|
| 1 | 500 | 123.942 → 89.874 | 279.827 → 113.291 | 0 → 0 | 172.771 → 175.180 |
| 10 | 500 | 839.233 → 407.652 | 1,034.646 → 590.786 | 0 → 0 | 179.628 → 170.798 |
| 50 | 500 | 1,950.310 → 1,416.144 | 12,098.609 → 7,013.495 | 0 → 0 | 185.057 → 160.231 |

Each version had **zero forbidden hits and zero security drops**. Median
SQL scope time fell from 30.261 to 9.048 ms at one user and from 100.832
to 15.966 ms at ten. At 50, verification p50 fell from 55.623 to 22.154 ms.
End-to-end p95 improved by 42% at 50, but seven seconds is still a high
tail. These single-host runs measure the combined changes. They do not
isolate individual effects or establish a production capacity guarantee.

* The driver used real loopback HTTP to one Uvicorn process, with 500 signed
  sessions rotating across 10 companies. Each company had 800 public and
  200 confidential documents, one owner, 49 other users and ten chunks per
  document. SQL and exact Qdrant counts were checked before load. Qdrant
  reported 98,000 indexed vectors out of 100,000 stored.
* Each level warmed up with the larger of four and the client count.
  Closed-loop clients requested five dense results with local 384-dimensional
  embeddings. Timings include auth, quota admission, search, fresh verification
  and durable audit. They exclude login, ingestion and model calls. The driver
  disables access and request log output and checks returned document IDs
  against an independently constructed set.
* After each level, one positive control had to rank a directly granted
  confidential document first. Timing started before revoking the grant
  and ended with the first safe search using the same token, including SQL
  commit and vector sync. These are individual observations after load.
  The single-user observation was 2.409 ms slower.

### Access breadth probe

A separate tenant had 10,000 confidential single-chunk documents, one owner
and seven readers with direct grants. Qdrant reported zero indexed vectors
for this smaller collection. One client ran four warmups and 12 measured
requests per grant count. The short-run p95 here is the maximum.

| Allowed IDs | HTTP p50 in ms | HTTP p95 in ms | SQL scope p50 in ms |
|---:|---:|---:|---:|
| 1 | 171.739 → 117.017 | 324.543 → 226.616 | 90.246 → 41.748 |
| 10 | 176.385 → 115.255 | 267.620 → 145.911 | 102.149 → 44.488 |
| 100 | 177.224 → 125.260 | 218.043 → 149.534 | 94.401 → 43.477 |
| 500 | 188.884 → 116.799 | 260.889 → 212.292 | 110.039 → 41.489 |
| 1,000 | 220.522 → 129.988 | 373.829 → 159.690 | 132.047 → 52.855 |
| 5,000 | 485.477 → 258.323 | 596.814 → 319.382 | 322.982 → 142.747 |
| 10,000 | 734.162 → 460.960 | 921.780 → 652.750 | 514.017 → 279.618 |

No hard failure appeared through 10,000 grants. The baseline median more
than doubled between 1,000 and 5,000. At 10,000, SQL scope alone consumed
514 ms and a single compact UUID array was roughly 390 KB. Five smaller
ranking calls now cap each array at about 80 KB. There were zero errors or
security violations in both sweeps.

## Reproduce the probes

Run in a fresh PowerShell process from the repository root. Close that
process afterwards to discard the temporary environment. This example
builds the current checkout and uses two disposable Compose projects
with randomly assigned loopback ports. Each project owns its own data and
is removed on exit. Seeding refuses a populated database or collection.
Allow time for indexing and check the printed indexed vector count before
comparing runs. The driver exits unsuccessfully for an unexpected count,
forbidden ID, security alert, HTTP error or failed revocation control.

```powershell
$ErrorActionPreference = "Stop"
$env:APP_ENV = "loadtest"
$env:MYSQL_USER = "loadtest"
$env:MYSQL_PASSWORD = [guid]::NewGuid().ToString("N")
$env:MYSQL_ROOT_PASSWORD = [guid]::NewGuid().ToString("N")
$env:JWT_SECRET_KEY = [guid]::NewGuid().ToString("N") + [guid]::NewGuid().ToString("N")
$env:MYSQL_HOST_PORT = $env:REDIS_HOST_PORT = $env:QDRANT_HOST_PORT = "0"
$env:EMBEDDING_PROVIDER = $env:LLM_PROVIDER = "local"
$env:EMBEDDING_DIMENSION = "384"
$env:HYBRID_SEARCH = $env:DEMO_MODE = "false"
$env:QDRANT_URL = "http://qdrant:6333"

function Invoke-LoadCompose {
    docker compose --env-file .env.example -p $project @args
    if ($LASTEXITCODE) { throw "Load test Compose command failed" }
}

foreach ($name in "rag_load", "rag_load_wide") {
    $project = "ragprobe" + [guid]::NewGuid().ToString("N")
    $env:MYSQL_DATABASE = $name
    $env:QDRANT_COLLECTION_NAME = $name + "_chunks"
    $options = @("--samples", "500")
    if ($name -eq "rag_load_wide") { $options = @("--wide", "--samples", "12") }
    try {
        Invoke-LoadCompose build api
        Invoke-LoadCompose up -d --wait mysql redis qdrant
        Invoke-LoadCompose run --rm --no-deps -T api alembic upgrade head
        Invoke-LoadCompose run --rm --no-deps -T api python -m scripts.load_test --seed @options
        Start-Sleep -Seconds 60
        Invoke-LoadCompose run --rm --no-deps -T api python -m scripts.load_test @options
    } finally {
        Invoke-LoadCompose down --volumes --rmi local
    }
}
```

For the before/after comparison, build the baseline API from an isolated
copy of revision `0cd19c1`. That revision predates the harness. Mount
`-v "${PWD}/scripts/load_test.py:/app/scripts/load_test.py:ro"` before
`api` on each load command using the baseline image. Seed once. Run
the baseline and then the candidate against that same project before
teardown, without reseeding. The measured candidate was mounted with
`-v "${PWD}/app:/app/app:ro"` on the baseline image to keep dependencies
fixed. The two measured corpora used separate databases and collections
on the same servers. No other API clients were exercising them.
