# Repository rules

- Derive the authenticated user and tenant from a verified token and authoritative database records. Resolve current roles from database memberships. Never accept identity, tenant scope, or role authority from request fields, headers, or query parameters.
- Apply tenant and document access controls inside the Qdrant vector query, before ranking and returning hits. Keep SQL authorization and hydration as a second check. Never use post-filtering as the primary access control.
- Fail closed when authentication, authorization, or retrieval auditing fails. Never weaken, skip, or delete a test to make it pass. When intended behavior changes, update the test and explain the change.
- Add a new Alembic migration for every database schema change. Never edit existing migrations. Search the repository, including the README and scripts, for hardcoded revision IDs and update references that should point to the new revision.
- Finish every task with `pytest -q` and `ruff check .`. Report their actual output and identify any verification you could not run, including Docker checks when applicable. Never invent test results or benchmark numbers.
- Scope every new endpoint to a tenant and authorize access on the server. Test other-tenant, wrong-role, disabled-user and unauthenticated access.
- The frontend is never a security control. Enforce authorization even when the UI hides an action.
- Tenant admins manage users and access. Admin membership alone grants no right to read document content.
- Never commit secrets. Never log passwords, tokens, query text or document text.
- Never implement impersonation or "view as another user".
- Never store answers, document text or chat history in browser storage. Add server-side chat history only when a phase explicitly requests it.
- Work in small steps. Finish with tests and lint, report real output and list anything you could not verify.
