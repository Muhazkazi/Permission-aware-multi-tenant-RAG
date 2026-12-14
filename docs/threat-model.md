# Threat model

## Scope and trust

A shared assistant stores private company documents and answers employee questions. The primary failure is any unauthorized disclosure, including an ID, snippet, count, quote or model input. Other losses include unauthorized changes, stale access after revocation, account takeover, lost evidence, unexpected processing cost and incomplete closure.

Assume hostile browsers, file bytes, questions, retrieved instructions, generated responses and network input. Consider a curious employee, a malicious tenant administrator, an attacker with a stolen session, a compromised supplier and an operator making a mistake. SQL identity records and the application enforcing them are trusted. Qdrant payloads can be stale or wrong. A host or schema owner can bypass application controls. Independent operator controls are necessary.

| Boundary | Data and decision |
|---|---|
| Browser, mail or identity provider → API | One-time capabilities establish sessions. Protected calls require a verified bearer and current SQL identity. Redis holds expiring limits and encrypted sign-in proofs. |
| API → SQL, files and queue | Store metadata, grants, verifiers, original bytes and work claims under a company ID. Never rely on UI visibility. |
| Worker → scanner, parser and index | Isolated processes handle hostile input. Validate extracted text and tenant bindings before publishing. Keep original files private. |
| Qdrant → SQL → generator | Filter tenant and ACL before ranking on every branch. Verify candidates against fresh SQL before hydrating text. Commit audit and retained question together before releasing hits or invoking generation. |
| Generator → user | Local by default. External calls require company permission and fresh access checks. Verify quotes and source references before responding. |
| Operator → stores, collector and backups | A separate operator can export all company content or close an account. The application cannot recall copies after transfer. |

## Abuse cases and controls

| Threat | Mitigation and test evidence | Residual risk and owner |
|---|---|---|
| Substitute a company ID, elevate JWT roles or reuse a disabled session | Verified claims intersect current memberships. See `tests/test_route_access.py`, `test_tokens.py` and `test_browser_auth.py`. | Identity team must protect keys, mailboxes, trusted proxy configuration and MFA recovery. |
| Replay sign-in callbacks or link an unrelated account | Domain and issuer checks, PKCE, one-use proofs and explicit account linking in `test_sso.py`. | Identity team reviews live client registrations and emergency access. |
| Use management authority to read confidential files | Separate read rules, audited approvals and self-grant controls in `test_document_management.py` and `test_user_grants.py`. | Company owners review sole-admin exceptions, collusion and admin visibility of recent questions. |
| Leak ranked IDs during revocation or reindex | Filtered pages, fresh SQL verification, identifier-only security alerts and mandatory audit in `test_hybrid.py`, `test_reindex.py` and `test_retrieval_verification.py`. | Retrieval owners monitor dropped points and stale indexes. A change after the last check cannot recall a response. |
| Exhaust parser capacity or publish malicious documents | Size and quota limits, isolated scanner/parser, leases and ready-only indexing in `test_file_services.py`, `test_quota.py` and `test_structured_documents.py`. | Platform team maintains signatures, resource limits and patches. A clean scan cannot establish accuracy. |
| Induce model disclosure, fabricated citations or repeated paid calls | Bounded attempts, opt-in, access recheck, quote checks, refusal and usage recording in `test_company_ai.py`. | AI service owner evaluates new models, supplier retention, misleading sources and cost limits. |
| Suppress evidence or leak content through errors | Append-only guards, rollback on failed audit and redacted engine diagnostics in `test_audit_storage.py` and `test_retrieval_verification.py`. | DBA restricts DDL. Operations reviews sink access, tracing, event completeness and tamper evidence. |
| Export the wrong company, leave data after failure or resurrect a closed account | Tenant-scoped archive and cleanup, committed closure fence and retry tests in `test_privacy.py`. | Privacy operator verifies request, storage identity, recipients and external closure register. Legacy text, downloaded copies and backups need separate handling. |

## Release and incident decisions

Block release on a forbidden result, a missing route probe, audit bypass or evidence of cross-company mutation. On suspected disclosure, isolate the affected path, suspend affected sessions, halt external generation and preserve request IDs, timestamps and reason codes under restricted access. Escalate to the security and privacy leads for impact analysis and notification decisions. Reconcile ACLs and indexes, replay closure records after any restore and rerun the leakage suite before resuming traffic.

Review this model when adding a route, transport, supplier, role, index, file format or data store. Track residual risks in the [ASVS and LLM checklist](security-checklist.md). See the [data flow](architecture.md), [operator procedure](privacy-operations.md) and [test record](final-review.md).
