# Repository rules

## Non-negotiable rules

1. **Identity.** Derive the caller's `user_id` (JWT `sub`), `tenant_id` and roles
   only from the verified JWT in `Authorization: Bearer <token>`. Never read
   caller identity, tenant scope or roles from request bodies, query parameters
   or other headers. Check the user, tenant, session and current memberships
   against SQL. These checks can revoke or restrict access, never expand it.
2. **Vector search.** Apply tenant and document ACL filters inside every Qdrant
   query before ranking and selecting the top results. Never fetch unfiltered
   results and post-filter them to enforce access.
3. **Chunk verification.** After retrieval, independently recheck every chunk's
   tenant and ACL in application code using fresh SQL records. Drop and log
   each violation using IDs and a reason code only. Hydrate only authorized
   text before building a prompt or returning results.
4. **Ingestion.** Reject any chunk with a missing, empty or mismatched
   `tenant_id` before storage or indexing. Never substitute a default tenant.
5. **Audit logs.** Keep all audit logs append-only. Never add `UPDATE` or
   `DELETE` paths. Commit the retrieval audit before returning hits or
   calling the model. Fail closed if authentication, authorization or
   retrieval auditing fails.
6. **Tests.** Ship pytest tests with every feature. Run the full suite before
   declaring any task complete. Never weaken, skip or delete tests to make
   them pass. Explain test updates when intended behavior changes.
7. **Commits.** Make small, reviewable commits with clear messages. Do not
   rewrite unrelated files.
8. **Secrets.** Never commit secrets. Document configuration with placeholders
   in `.env.example` and keep local values in an untracked `.env`. Never log
   passwords, tokens, query text or document text.

## Additional safeguards

- Scope every new endpoint to a tenant and enforce authorization on the server
  even when the UI hides an action. Test cross-tenant, wrong-role, disabled-user
  and unauthenticated requests.
- Tenant admins manage users and access. Admin membership alone grants no right
  to read document content. Never implement impersonation or "view as another user".
- Never store answers, document text or chat history in browser storage. Add
  server-side chat history only when a phase explicitly requests it.
- Add a new Alembic migration for every schema change. Never edit existing
  migrations. Search the repository, including the README and scripts, for
  hardcoded revision IDs and update references meant to track the new revision.

## Run the app locally

Use PowerShell from the repository root with Python 3.11+ and Docker Compose.
Create the virtual environment once and activate it in each new shell.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

In `.env`, set unique MySQL passwords and a random `JWT_SECRET_KEY` of at least
32 characters. Match `DATABASE_URL` to the MySQL credentials and host port
(`127.0.0.1:3307` by default). Use a dedicated development database.
Choose one API startup method. Both use port 8000 by default.

### Local Python API with containerized dependencies

```powershell
docker compose up -d --wait mysql redis qdrant
alembic upgrade head
uvicorn app.main:app --reload --no-proxy-headers
```

### Entire stack in Docker Compose

For a fresh development stack, build the API from the checkout so the image
includes the latest migrations.

```powershell
docker compose build api
docker compose up -d --wait mysql redis qdrant
docker compose run --rm --no-deps api alembic upgrade head
docker compose up -d api
```

### Verify either startup method

In another shell, run `Invoke-RestMethod http://127.0.0.1:8000/health`.
Open `http://127.0.0.1:8000/docs` for the interactive API.

## Run tests and lint

With the development environment active, finish every task by running both
commands from the repository root. The test fixtures use SQLite, in-memory
Qdrant and FakeRedis.

```powershell
pytest -q
ruff check .
```

Report actual output and any checks you could not run, including applicable
Docker checks. Never invent test results or benchmark numbers.
