# Company portability, closure and expiry

This is an offline platform operation. A company admin cannot download the whole corpus through the API. The operator can see material beyond any individual user's grants. Require a verified company representative, a second approver, a case ID, a confirmed company UUID, an inventory of stores and a hold check before proceeding. Keep approvals and completion evidence in a separate protected register. Never paste secrets, document names or content into it.

## Prepare the operator environment

1. Use a trusted host and the matching checkout and virtual environment from [setup](operations.md#local-setup-powershell). Stop old processes, migrate with the separate schema owner using `alembic upgrade head`, then deploy matching code everywhere. Old writers can still put questions into immutable history. Allow old unscoped cache keys to expire before certifying closure.
2. Load the deployment settings, including the correct MySQL database, UTC time zone, Redis database, Qdrant endpoint and base collection and the exact private originals mount. Match the worker's filesystem permissions. Validate against known inventory on **each** store. An empty mount or the wrong empty Redis instance can look like successful cleanup. Reserve the database, key prefixes and collection namespace for this installation.
3. Inject `PRIVACY_DATABASE_URL` into this process from the operator vault. Use a named, non-root MySQL account distinct from the runtime account, with the same `mysql+pymysql` host, port, database and connection options as `DATABASE_URL`. The CLI checks the effective MySQL username. Keep operator credentials out of the API, worker, Compose environment files and shell history. Use authenticated private links. This tool runs from the checkout.
4. Give runtime only SELECT and INSERT on evidence and retained queries, and SELECT, INSERT and status UPDATE on feedback. Grant unrelated runtime privileges individually. Give the privacy account SELECT on required tables, INSERT on admin audit, DELETE on mutable company data, and the necessary UPDATE privileges on tenants, users, login sessions and quota counters. **No** DDL, grants or evidence UPDATE/DELETE for either account. Verify actual grants, including inherited roles. Development Compose privileges are too broad.
5. For a consistent export or closure block ingress, drain queued and in-flight work and stop all writers including API replicas, workers, reindexing and other operators. Reconcile stale claims. The command cannot prove quiescence. Capture the command's JSON start, completion or failure and exit status in an independently protected append-only sink. Bind the OS username to a verified operator via host access logs. Investigate missing completions, including crashes.

### Operator grant review

Use the following table as a review list for revision `20261214_0017`. The operator needs SELECT on referenced tables. The additional permissions below were exercised on disposable MySQL. Restrict the account to trusted maintenance hosts and disable it outside the approved window.

| Additional permission | Tables |
|---|---|
| INSERT | `admin_audit_logs` |
| UPDATE | `tenants`, `users`, `login_sessions`, `quota_counters` |
| DELETE | `login_sessions`, `sso_policies`, `sso_identities`, `sso_providers`, `invitations`, `retained_queries`, `feedback`, `document_approvals`, `document_permissions`, `document_user_permissions`, `document_chunks`, `documents`, `upload_reservations`, `quota_counters`, `user_roles`, `roles`, `users` |

The vector registry needs only SELECT. Refresh credentials cascade from their session. Check the grants again after schema changes. Keep an operator's effective filesystem identity consistent with the private storage owner. Maintain independent attribution of the human invoking the job.

## Export and close

Set `$id` to the canonical company UUID and `$archive` to an unused absolute ZIP path in a private directory on an encrypted volume with hard-link support.

```powershell
python -m scripts.privacy export --tenant $id --output $archive
```

Check the exit code, ZIP integrity, company manifest, counts and a separately recorded checksum before encrypted transfer to the verified recipient. The ZIP is plaintext. Restrict parent directory ACLs before starting, inspect for abandoned temporary files after interruption and destroy local copies after delivery. Treat all content, including original files and metadata, as untrusted.

The manifest describes the company, active collection and backup target. JSON Lines files contain selected user, role, access, invitation, sign-in, quota and audit metadata plus in-window questions and feedback. Each ready document has a numbered folder with metadata, chunks, registered active vectors and the original where stored. Synthetic fixtures can lack originals. A registry mismatch or missing expected vector aborts publication. The admin event records authorization before publication, so check the final job result separately. Credentials, transient caches, failed/deleted content, retired indexes and backups are excluded. This is a portability package, unsuitable for database restore.

**Closure is irreversible.** Verify any requested export first. Record the approved closure outside the system for restore replay. Set `$confirmedId` independently from the approval.

```powershell
python -m scripts.privacy close --tenant $id --confirm $confirmedId
```

- The first commit fences the company as `closing`, disables access and revokes sessions. Subsequent provisioning cannot reopen it. On failure keep traffic stopped, repair storage connectivity or inconsistencies and rerun with the same ID. Do not undo the fence.
- Cleanup removes tenant points and verifies exact counts in the base, SQL active/building and discovered `minilm_<32 lowercase hex digits>` collections. Inventory custom, copied or formerly renamed collections separately. It removes private originals and tenant account limits and OIDC tickets. Shared IP limits and aggregate metrics age independently. No whole-cache flush occurs.
- The last transaction removes mutable rows, reconciles reservations and marks the company `closed`. Immutable retrieval, admin, security and usage evidence survives, along with disabled pseudonymous tenant and necessary user references. Hashes, IDs, self-grant reasons and legacy questions can still be sensitive. This is logical cleanup. Database pages, replicas, backups, client downloads and provider copies need separate controls.
- Verify the closed state, storage inventory, rejected login and unchanged control tenant before restarting. Record exceptions and completion externally. A completed rerun is a no-op.

## Confirmed policy and daily jobs

Use positive integer days in [the settings template](../.env.example). Keep all processes synchronized. Schedule these commands externally and alert on failure or a missed run. The repository installs no scheduler.

| Setting | Days | Enforcement |
|---|---:|---|
| QUERY_RETENTION_DAYS | 30 | Admin reports and export hide expired text. Expiry removes new question copies. Legacy immutable text requires review. |
| FEEDBACK_RETENTION_DAYS | 90 | Queue, status changes and company export exclude expired entries. Expiry removes rows. Aggregate operator counts reflect physical rows until cleanup. |
| OPERATIONAL_LOG_RETENTION_DAYS | 30 | Rotate the collector daily in UTC and expire completed files. Configure host, container, proxy and remote log sinks separately. |
| AUDIT_RETENTION_DAYS | 365 | Review counts only. Retirement requires the separate procedure below. |
| BACKUP_RETENTION_DAYS | 30 | Operator policy and export disclosure. Configure and verify expiry at the backup service. |

```powershell
# Repeat per company, including suspended and closed companies.
python -m scripts.privacy retention --tenant $id
python -m scripts.privacy retention --tenant $id --apply
# Once per installation, with a dedicated absolute collector directory.
python -m scripts.privacy logs --directory $rotations
python -m scripts.privacy logs --directory $rotations --apply
```

Review dry runs first. Tenant runs append an admin event even on dry run. Apply removes rows strictly older than the UTC cutoff. It reports evidence counts and legacy questions without modifying them. Log runs require the same operator identity. They only consider regular, non-symlink `rag-YYYY-MM-DD.jsonl` rotations with both date and modification time older than the cutoff. Route application stdout through a collector that produces that format. Keep active files, audits, approvals and job evidence elsewhere. Increasing a window can reveal still-present data again. Complete cleanup and assess legacy exceptions before changing policy.

## Separate privileged audit retirement design

Design only. No runtime or privacy command purges audit records. Until commissioned, evidence may exceed the target. Address expired pre-migration plaintext as a priority exception and disclose it to affected customers.

1. A scheduled inventory job under an independent evidence custodian identifies eligible records by UTC creation time, retention class, tenant and holds. Include foreign-key dependents and outstanding investigations. Defer records with live references. Escalate any earlier legacy-text removal requirement for separate approval. Never silently change a retained row.
2. Two reviewers approve the scope and signed inventory of IDs, hashes, counts, policy version and cutoff. Write the run ID, actors, decision and start to a tamper-resistant external journal. Fail closed if unavailable.
3. A short-lived privileged job, isolated from runtime and privacy credentials, builds a successor database from a consistent offline snapshot. Preserve all live data and retained evidence verbatim with keys, constraints and triggers. Exclude only approved expired records. Verify row hashes, referential integrity, tenant isolation, append-only enforcement and rollback readiness before an atomic cutover. Never disable triggers or update or delete audit rows.
4. Seal the old generation pending validation, holds and recovery approval, then retire the entire eligible storage generation under dual control. Record verification, destruction receipts, failures and retries against the run ID externally. On failure keep the original protected, block inconsistent cutover and reconcile the journal before resuming. Verify expiry of every replica and backup separately.

## Backup and restore boundary

Closure does not rewrite backups. Require encryption, restricted access, a 30-day expiry lifecycle on all copies including snapshots and offsite replicas, hold exceptions and provider deletion evidence. Test restores in isolation. Before enabling traffic, replay the external closure register, revocations, ACL changes and elapsed expiry, invalidate old sessions, rebuild indexes from surviving SQL data and check for closed tenants across all stores. Document provider retention and any exceptions. Backup scheduling, expiry and restore replay remain deployment responsibilities.
