# Architecture and product boundaries

The current product is a FastAPI document assistant with MySQL 8.4, Qdrant
1.20.2 and a private filesystem. Swagger UI is its interactive client. The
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
| Upload → private storage | The API bounds the request, validates TXT/PDF input, extracts text and chunks it synchronously. It creates an exclusive file under an opaque tenant-scoped key, stages SQL metadata and text, indexes vectors, then commits. On an uncertain commit it checks the primary before removing files or points. The PDF subprocess shares the API's OS privileges. |
| SQL → vector search | MySQL determines the principal's document allowlist. Inside Qdrant, tenant and document ID are mandatory filters, alongside classification, owner or grant visibility. Filtering before ranking preserves an authorized result even when higher-scoring documents are forbidden. Qdrant stores vectors and ACL snapshots. Trusted operator commands lock a document, commit ACL changes in SQL, then sync its points. Repeating the operation repairs a failed sync. |
| Ranked points → SQL | Both search and RAG start a fresh SQL transaction after ranking. An independent Python predicate checks current account status, memberships, classification, ownership and grants. The service hydrates text only for verified chunks, drops unrecognized or forbidden points, and emits a structured alert with identifiers and reason. |
| Verified context → model/client | The API must commit the retrieval audit before returning hits or calling the generator. Verification or audit failure returns 503. Local generation selects passages. The optional OpenAI-compatible provider receives the question and verified context. The API checks citation IDs and exact quotes before returning an answer. External egress is currently configured per deployment. |

The API, database operators, private storage and vector service are inside the
trusted deployment boundary. Direct access to a volume or database bypasses
the HTTP policy. Any external model provider is a separate recipient of
tenant data. The browser is an untrusted client.

## Data model

| Tables | Relationships and integrity |
|---|---|
| `tenants`, `users`, `roles` | Companies have a globally unique login slug and active flag. Users and roles belong to one company. Email and role-name uniqueness are tenant-scoped. Users carry a password hash and active flag. |
| `invitations`, `admin_audit_logs` | An invitation binds a token digest to a company, recipient, expiry and bootstrap privilege. Acceptance creates the account and consumes the invitation in one transaction. Management audit entries retain the actor, action, target and timestamp, with database triggers protecting existing rows. |
| `user_roles` | The composite primary key is tenant, user and role. Composite foreign keys prevent membership across tenants. Both member identifiers are 36-character strings in the existing MySQL migration. |
| `documents`, `document_chunks` | Documents have a same-tenant owner, classification, metadata and private storage key. Chunks reference their tenant and document and store ordered text, hash, token count and a unique Qdrant point ID. |
| `document_permissions`, `document_user_permissions` | Each read grant links a document to a role or user. Composite foreign keys require document and recipient to share a tenant. |
| `retrieval_audit_logs` | An append-only row records tenant, user, time, query hash, nullable query text, outcome, returned IDs and retrieval details. The row ID correlates security alerts. The tenant-admin document activity endpoint exposes the stored question. Database triggers reject updates and deletes. Schema owners retain DDL privileges. |

## Phase 0 verification

The fast CI job runs Ruff, the adversarial tests and the complete pytest suite.
A second job migrates an empty MySQL service to head, runs `alembic check`,
starts Uvicorn and seeds the dedicated `rag_demo` database and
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
| 3 · Document management | Separate management authority from content access. Guard admin self-grants and widening changes. Add processing states, queued indexing, soft deletion and retryable cleanup. Legacy audit entries resolve chunk IDs through the registry, so preserve their document association before deleting registry rows. |
| 4–7 · Browser product and sample-data pilot | Build the same-origin frontend, user and admin pages, feedback and gated demo. Keep answers and conversations in memory. Clear client caches on identity changes. Server-side policy determines which actions succeed. The existing opt-in demo runner prints passwords and bearer tokens to the operator's terminal, where captured output could expose them. CI omits credential display. Review that workflow before enabling a hosted demo. |
| 8–9 · Retrieval and file processing | Evaluate semantic search, hybrid retrieval and safe reindexing while preserving both ACL checks. Add tenant-specific external-AI consent, an isolated parser, scanning and durable quotas. Today upload admission is per process. |
| 10–11 · Deployment and operations | Separate migration and runtime DB identities, isolate networks, configure HTTPS, rotate secrets, encrypt backups and test restores. Add monitoring and load testing. A schema owner can truncate audit tables or remove triggers, so production runtime privileges on audit tables should be limited to SELECT and INSERT. |
| 12–13 · SSO and privacy | Add tenant-configured OIDC, retention, export and closure. The rule against logging query text must be reconciled with the existing sensitive database audit and the guide's expandable query view. Operational logs omit query and document text. Changing audit retention or implementing privileged purges requires an explicit policy decision. |

The guide reserves real company data for the security review milestone. See
the [README](../README.md) for configuration, operational limits and benchmark
methodology.
