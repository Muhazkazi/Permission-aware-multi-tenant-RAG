# Architecture and product boundaries

The current product is a FastAPI document assistant with MySQL 8.4, Qdrant
1.20.2, Redis and a private filesystem. React and Swagger UI are its clients. The
[build guide](build-guide.md) starts a new product roadmap on top of this
working backend.

## Who can see a document?

An active user can read public documents in their own tenant. Internal
documents require a current tenant role or an explicit grant. Confidential
documents require ownership or an explicit grant. Role and direct-user grants
are additive at every level. The tenant's `admin` role authorizes the document
audit endpoint. Admins reading content follow the same rules as employees.
The demo admin's access to the salary sheet comes from ownership.

## Components and trust boundaries

| Path | Decision and data flow |
|---|---|
| Client → FastAPI | At login, company slug and email identify the account whose Argon2 hash is checked. For protected requests, the server verifies the JWT signature and required claims, then resolves the active user, tenant and current roles from MySQL. API dependencies enforce authorization regardless of client controls. |
| Upload → private storage | The API bounds the request, validates the filename and media type, writes a private tenant-scoped original and commits queued metadata. The worker claims a lease, extracts and chunks text, indexes vectors and commits chunks and readiness together. The worker streams bytes to offline ClamAV and parser containers through separate private sockets. Only clean, validated text reaches chunking. |
| SQL → vector search | MySQL pages through the principal's ready document IDs in batches of up to 2,048. Qdrant filters on tenant, allowed document IDs, ready status and classification, owner or grant visibility before ranking. ACL writers lock the document, commit SQL changes, then sync the vector snapshot. |
| Ranked points → SQL | Both search and RAG start a fresh SQL transaction after ranking. An independent Python predicate checks current account status, memberships, readiness, classification, ownership and grants. The service hydrates text only for verified chunks, drops unrecognized or forbidden points, and emits a structured alert with identifiers and reason. |
| Delete → cleanup | The owner or an admin commits a tombstone, invalidates any ingestion claim and schedules cleanup in one transaction. The worker removes vectors, the original, chunk contents, grants and approvals. Retained chunk IDs link older audit rows to the tombstone. |
| Verified context → model/client | Optional rank fusion accepts only SQL-verified hits. The API commits the retrieval audit before returning hits or calling the generator. Local generation selects passages. The optional HTTP provider receives the question and verified context only after the tenant opts in. Each outbound attempt rechecks policy and read access. The API verifies claims and quotes and records usage before releasing the answer. |

The API, document worker, database operators, private storage and vector service are inside the
trusted deployment boundary. Direct access to a volume or database bypasses
the HTTP policy. Any external model provider is a separate recipient of
tenant data. The browser is an untrusted client.

## Data model

| Tables | Relationships and integrity |
|---|---|
| `quota_counters`, `upload_reservations` | Global and company counters serialize admission. The document UUID identifies a leased reservation. Publication converts reserved bytes to actual usage. Confirmed cleanup releases the charge. |
| `ai_usage_logs` | Each immutable record references a retrieval request in the same tenant for the same user. The company admin can see aggregate usage and change `tenants.allow_external_ai`, which defaults to false. |
| `tenants`, `users`, `roles` | Companies have a globally unique login slug and active flag. Users and roles belong to one company. Email and role-name uniqueness are tenant-scoped. Users carry a password hash and active flag. |
| `invitations`, `admin_audit_logs` | An invitation binds a token digest to a company, recipient, expiry and bootstrap privilege. Acceptance creates the account and consumes the invitation in one transaction. Management audit entries retain the actor, action, target and timestamp, with database triggers protecting existing rows. |
| `user_roles` | The composite primary key is tenant, user and role. Composite foreign keys prevent membership across tenants. Both member identifiers are 36-character strings in the existing MySQL migration. |
| `documents`, `document_chunks` | Documents have a same-tenant owner, classification, metadata and private storage key. Chunks reference their tenant and document and store ordered text, hash, token count and a unique Qdrant point ID. |
| `document_permissions`, `document_user_permissions` | Each read grant links a document to a role or user. Composite foreign keys require document and recipient to share a tenant. |
| `feedback` | A report belongs to its authenticated author and tenant. A rating also references the same author’s committed RAG audit via a composite foreign key. The admin projection excludes author and request IDs, queries, answers and sources. Only status can change. Review operations create separate admin audit events. The operator CLI aggregates fixed categories across companies. |
| `retrieval_audit_logs` | An append-only row records tenant, user, time, query hash, outcome, returned IDs and retrieval details. The row ID correlates security alerts. Only legacy rows may contain plaintext. Database triggers reject updates and deletes. Schema owners retain DDL privileges. |
| `retained_queries` | A composite tenant, user and request reference binds each question to its audit. Both commit together. Admin activity and CSV apply the visibility cutoff to new and legacy questions. The operator expires separate copies. |
| Offline operator | Export collects allowlisted SQL fields, ready originals and registered vectors. Closure commits an access fence, clears external stores and removes mutable SQL data. Pseudonymous foreign-key anchors preserve immutable history. |

## Phase 0 verification

The fast CI job runs Ruff, the adversarial tests and the complete pytest suite.
A second job migrates an empty MySQL service to head, runs `alembic check`,
starts Uvicorn and the document worker and seeds the dedicated `rag_demo` database and
`rag_demo_chunks` collection. The leakage benchmark exercises the real API
and Qdrant server, checking both endpoints for forbidden identifiers and text,
positive controls and revocation with the same token. It exits unsuccessfully
on a leak or a failed control. This job uses disposable service containers and
per-run credentials.

## Planned changes and compatibility decisions

| Guide phases | Changes and decisions |
|---|---|
| 1 · Companies, users and roles (implemented) | Operators provision companies and bootstrap the first admin through the CLI. Tenant admins manage users and roles. Writers lock the company and recheck caller authority before counting active admins. The invitation secret authorizes acceptance before the recipient has a login. A suspended company fails authentication and the second retrieval check. Assigned or granted roles cannot be deleted. |
| 2 · Authentication (implemented) | Login resolves a company slug and email. MySQL binds each JWT to a revocable session family. Rotating refresh cookies require a CSRF header. Redis enforces shared expiring quotas. Account recovery uses emailed capabilities, and a company may require TOTP for admins. |
| 3 · Document management (implemented) | Owners and admins can manage documents independently of read access. Self-grants require a second admin or an audited sole-admin reason. Widening requires confirmation. The document row stores the processing state, work deadline and claim token. |
| 4–7 · Browser product and sample-data pilot (implemented) | The same-origin frontend keeps answers in memory and clears client caches on identity changes. Feedback review requires a current tenant admin. The sample sign-in route runs only in demo mode, validates allowlisted sample credentials and creates ordinary revocable sessions. The API and worker refuse production demo mode. |
| 8 · Retrieval and answers (implemented) | Offline MiniLM, resumable reindexing, optional hybrid search, structured chunking and company-controlled generation retain both ACL checks. |
| 9 · File processing (implemented) | Offline scanning and isolated parsing, shared quota enforcement, admin usage and dry-run reconciliation. |
| 10 · Deployment | Separate migration and runtime DB identities, isolate networks, configure HTTPS, rotate secrets, encrypt backups and test restores. A schema owner can truncate audit tables or remove triggers, so production runtime privileges on audit tables should be limited to SELECT and INSERT. |
| 11 · Monitoring and speed (implemented) | [Private dashboards, notifications and measured load results](phase-11.md). The query path uses bounded positive ID filters and independently verifies all page winners before global ranking. |
| 12 · Company sign-in (implemented) | [Operator-configured Google and Microsoft OIDC](company-sso.md) uses PKCE, DNS-verified domains and company-scoped issuer and subject links. Local sessions, MFA and SQL roles remain authoritative. |
| 13 · Privacy | [Export, closure and expiry](privacy-operations.md) run offline. Audit retirement is a separate design. See the [threat model](threat-model.md) and [verification record](final-review.md). |

The guide reserves real company data for the security review milestone. See
the [README](../README.md) for configuration, operational limits and benchmark
methodology.
