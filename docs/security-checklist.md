# Security review checklist

Reviewed against the repository on 14 December 2026. Each unchecked row needs independent verification. Evidence identifies a specific test or implementation to inspect and its scope. A green test cannot establish full compliance or production readiness. Treat unverified requirements as open. Record the environment, build, test result, owner and exception expiry when closing a row. See the [threat model](threat-model.md) and [privacy runbook](privacy-operations.md).

## LLM applications

The IDs refer to the [OWASP Top 10 for Large Language Model Applications, 2025](https://genai.owasp.org/llm-top-10/). Test filenames are relative to `tests/` and service filenames to `app/services/`.

| Check | Repository evidence | Remaining work |
|---|---|---|
| [ ] LLM01 · Prompt injection | `test_company_ai.py::test_instructions_inside_upload_cannot_supply_evidence` exercises document instructions. `llm.py` checks returned claims. | Evaluate obfuscated, multilingual and multi-passage instructions with the configured model. |
| [ ] LLM02 · Disclosure | `test_adversarial_leakage.py` checks unauthorized content. `generation.py` checks policy and access on each outbound attempt. | Review question content, provider logging and authorized recipients who redistribute content. |
| [ ] LLM03 · Supply chain | `minilm.py`, `scripts/check_image.py` and `test_file_services.py` cover local model loading and isolated processing. | Attest build inputs, model provenance, scanner freshness and supplier updates. |
| [ ] LLM04 · Data and model poisoning | `test_structured_documents.py` checks failure before publication. `test_reindex.py` covers rebuilt indexes. | Authorized authors can still upload false information. Establish provenance and editorial review. |
| [ ] LLM05 · Unsafe output | `test_company_ai.py::test_entire_answer_refused_if_one_claim_is_invalid` and `frontend/src/ask.tsx` cover verification and text rendering. | Test downstream copying into spreadsheets, mail and automation. |
| [ ] LLM06 · Excessive agency | `generation.py` and `llm.py` expose an answer contract with no tool execution. `test_route_access.py` checks user authorization. | Reassess permissions and human approval before adding actions or provider tools. |
| [ ] LLM07 · Prompt leakage | Inspect `llm.py` prompt construction. `test_company_ai.py` checks refusal of unsupported output. Access policy lives in SQL and application code. | Direct prompt extraction testing remains open. Keep credentials out of instructions. |
| [ ] LLM08 · Vector isolation | `test_hybrid.py`, `test_paged_retrieval.py` and `test_retrieval_verification.py` exercise prefilters and independent verification. | Check server credentials, custom collections, snapshots, index drift and embedding inference risk. |
| [ ] LLM09 · Misinformation | `test_company_ai.py::test_weak_evidence_and_token_budgets` and `test_evaluate.py` cover refusal and evaluation. | Matching a source cannot prove truth or resolve contradictory documents. Evaluate each domain. |
| [ ] LLM10 · Resource consumption | `test_quota.py`, `test_file_services.py` and `test_company_ai.py::test_provider_errors_are_bounded_and_recorded` cover limits and retries. | Load-test production scale and enforce provider spend and infrastructure budgets. |

## Application verification

The following section-level checklist maps the requirement IDs in [OWASP ASVS 5.0.0](https://owasp.org/www-project-application-security-verification-standard/) ([versioned source](https://github.com/OWASP/ASVS/releases/download/v5.0.0_release/OWASP_Application_Security_Verification_Standard_5.0.0_en.csv), OWASP contributors, [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)). This mapping uses the source identifiers and original review notes. Consult the source for each requirement and level. The evidence is a starting point for each group. Verify every listed ID individually before checking its row. No ASVS level is claimed. Confirm exclusions against the actual deployment.

### V1 · Encoding and Sanitization

| Section and requirements | Evidence to inspect | Open checks or exclusion boundary |
|---|---|---|
| [ ] Encoding and Sanitization Architecture <br> V1.1.1, V1.1.2 | Upload validation and decoding in `app/services/upload.py` and `extraction.py` | Trace normalization at proxy and parser boundaries. |
| [ ] Injection Prevention <br> V1.2.1, V1.2.2, V1.2.3, V1.2.4, V1.2.5, V1.2.6, V1.2.7, V1.2.8, V1.2.9, V1.2.10 | ORM predicates in `document_service.py`, CSV protection in `test_admin_pages.py` | Review every output sink and operator script. |
| [ ] Sanitization <br> V1.3.1, V1.3.2, V1.3.3, V1.3.4, V1.3.5, V1.3.6, V1.3.7, V1.3.8, V1.3.9, V1.3.10, V1.3.11, V1.3.12 | `test_structured_documents.py` exercises malformed DOCX, UI renders text in `frontend/src/ask.tsx` | No general sanitizer guarantee for exported originals. |
| [ ] Memory, String, and Unmanaged Code <br> V1.4.1, V1.4.2, V1.4.3 | `test_file_services.py` covers resource limits across parser processes | Native library memory safety remains unverified. |
| [ ] Safe Deserialization <br> V1.5.1, V1.5.2, V1.5.3 | Explicit JSON structures in `app/services/llm.py` and `scripts/privacy.py` | Review parser dependencies and all persisted formats. |

### V2 · Validation and Business Logic

| Section and requirements | Evidence to inspect | Open checks or exclusion boundary |
|---|---|---|
| [ ] Validation and Business Logic Documentation <br> V2.1.1, V2.1.2, V2.1.3 | `docs/architecture.md` documents classification, grants and ingestion transitions | Complete a field-by-field validation inventory. |
| [ ] Input Validation <br> V2.2.1, V2.2.2, V2.2.3 | `test_upload.py` and `test_auth_routes.py` exercise server-side rejection | Boundary and Unicode coverage varies by endpoint. |
| [ ] Business Logic Security <br> V2.3.1, V2.3.2, V2.3.3, V2.3.4, V2.3.5 | `test_document_management.py` and `test_management.py` exercise approval and admin invariants | Check every interleaving on replicated deployments. |
| [ ] Anti-automation <br> V2.4.1, V2.4.2 | `test_browser_auth.py` covers shared login limits, `test_quota.py` covers admission | Distributed abuse and real upstream limits untested. |

### V3 · Web Frontend Security

| Section and requirements | Evidence to inspect | Open checks or exclusion boundary |
|---|---|---|
| [ ] Web Frontend Security Documentation <br> V3.1.1 | `frontend/README.md` and `frontend/tests/gallery.spec.ts` identify browser states and CSP errors | Document all trusted origins and browser assumptions. |
| [ ] Unintended Content Interpretation <br> V3.2.1, V3.2.2, V3.2.3 | `frontend/src/ask.tsx` renders passages, `test_upload.py` checks media | Review MIME handling on each deployed edge. |
| [ ] Cookie Setup <br> V3.3.1, V3.3.2, V3.3.3, V3.3.4, V3.3.5 | `browser_auth.py` sets Secure, Strict refresh and CSRF cookies, `test_browser_auth.py` tests rotation | Verify cookie attributes through the deployed proxy and SSO redirects. |
| [ ] Browser Security Mechanism Headers <br> V3.4.1, V3.4.2, V3.4.3, V3.4.4, V3.4.5, V3.4.6, V3.4.7, V3.4.8 | `frontend/tests/gallery.spec.ts` checks for CSP violations | No live audit of all response headers or framing controls. |
| [ ] Browser Origin Separation <br> V3.5.1, V3.5.2, V3.5.3, V3.5.4, V3.5.5, V3.5.6, V3.5.7, V3.5.8 | `test_sso.py` checks origins, `test_browser_auth.py` checks CSRF | Review production CORS, proxy and cross-origin isolation. |
| [ ] External Resource Integrity <br> V3.6.1 | `frontend/package-lock.json` records pinned resources | Review external Swagger assets and integrity coverage. |
| [ ] Other Browser Security Considerations <br> V3.7.1, V3.7.2, V3.7.3, V3.7.4, V3.7.5 | `frontend/tests/gallery.spec.ts` exercises browser navigation | Inspect redirects, history, caching and extension exposure manually. |

### V4 · API and Web Service

| Section and requirements | Evidence to inspect | Open checks or exclusion boundary |
|---|---|---|
| [ ] Generic Web Service Security <br> V4.1.1, V4.1.2, V4.1.3, V4.1.4, V4.1.5 | `test_route_access.py` checks live route inventory and responses | Review verbs, encodings and error content through the proxy. |
| [ ] HTTP Message Structure Validation <br> V4.2.1, V4.2.2, V4.2.3, V4.2.4, V4.2.5 | `test_sso.py` rejects repeated callback parameters, `test_upload.py` checks bodies | Gateway and application framing agreement unverified. |
| [ ] GraphQL <br> V4.3.1, V4.3.2 | Outside scope. `app/main.py` and route inventory expose no GraphQL API | Reassess if a schema or gateway is added. |
| [ ] WebSocket <br> V4.4.1, V4.4.2, V4.4.3, V4.4.4 | Outside scope. `test_route_access.py` requires HTTP method coverage | Reassess on any WebSocket transport. |

### V5 · File Handling

| Section and requirements | Evidence to inspect | Open checks or exclusion boundary |
|---|---|---|
| [ ] File Handling Documentation <br> V5.1.1 | README upload and restricted worker sections define formats and boundaries | Verify production signature freshness and isolation. |
| [ ] File Upload and Content <br> V5.2.1, V5.2.2, V5.2.3, V5.2.4, V5.2.5, V5.2.6 | `test_upload.py`, `test_file_services.py` and `test_structured_documents.py` cover ingestion | Scanner misses and unknown file formats remain risks. |
| [ ] File Storage <br> V5.3.1, V5.3.2, V5.3.3 | `private_storage.py` and `test_document_lifecycle.py` cover tenant files and removal | Host encryption, permissions and snapshots need inspection. |
| [ ] File Download <br> V5.4.1, V5.4.2, V5.4.3 | `scripts/privacy.py` uses numbered archive paths and exclusive publication | Operator delivery, handling and cleanup require separate evidence. |

### V6 · Authentication

| Section and requirements | Evidence to inspect | Open checks or exclusion boundary |
|---|---|---|
| [ ] Authentication Documentation <br> V6.1.1, V6.1.2, V6.1.3 | README authentication and `docs/company-sso.md` describe local and federated paths | Record assurance requirements per role and recovery policy. |
| [ ] Password Security <br> V6.2.1, V6.2.2, V6.2.3, V6.2.4, V6.2.5, V6.2.6, V6.2.7, V6.2.8, V6.2.9, V6.2.10, V6.2.11, V6.2.12 | `test_passwords.py` and `test_browser_auth.py` check hashing and password policy | Check breached-password screening and production cost settings. |
| [ ] General Authentication Security <br> V6.3.1, V6.3.2, V6.3.3, V6.3.4, V6.3.5, V6.3.6, V6.3.7, V6.3.8 | `test_browser_auth.py` covers account limits and disabled users | Measure enumeration via timing across sign-in paths. |
| [ ] Authentication Factor Lifecycle and Recovery <br> V6.4.1, V6.4.2, V6.4.3, V6.4.4, V6.4.5, V6.4.6 | `test_browser_auth.py` exercises reset token expiry, replay and recovery | Review support overrides and identity proofing. |
| [ ] General Multi-factor authentication requirements <br> V6.5.1, V6.5.2, V6.5.3, V6.5.4, V6.5.5, V6.5.6, V6.5.7, V6.5.8 | `auth_sessions.py` and `test_browser_auth.py` cover admin MFA and replay | MFA coverage depends on policy. No phishing-resistant guarantee. |
| [ ] Out-of-Band authentication mechanisms <br> V6.6.1, V6.6.2, V6.6.3, V6.6.4 | `test_signin_mail.py` and `test_browser_auth.py` cover delivery and reset capabilities | Email recovery relies on mailbox security. Review delivery lifecycle. |
| [ ] Cryptographic authentication mechanism <br> V6.7.1, V6.7.2 | `test_browser_auth.py` covers TOTP enrollment and recovery | No WebAuthn implementation or hardware key assurance. |
| [ ] Authentication with an Identity Provider <br> V6.8.1, V6.8.2, V6.8.3, V6.8.4 | `test_sso.py` covers invalid claims, cross-company links and disabled accounts | Provider assurance settings and live registration remain open. |

### V7 · Session Management

| Section and requirements | Evidence to inspect | Open checks or exclusion boundary |
|---|---|---|
| [ ] Session Management Documentation <br> V7.1.1, V7.1.2, V7.1.3 | `docs/architecture.md` documents SQL session families and rotating cookies | Formal timeout and reauthentication matrix missing. |
| [ ] Fundamental Session Management Security <br> V7.2.1, V7.2.2, V7.2.3, V7.2.4 | `test_tokens.py` and `test_browser_auth.py` cover token validation and rotation | Review entropy sources and production secret sharing. |
| [ ] Session Timeout <br> V7.3.1, V7.3.2 | `test_browser_auth.py` checks expiry, `app/core/config.py` exposes lifetimes | Check idle and absolute timeout requirements separately. |
| [ ] Session Termination <br> V7.4.1, V7.4.2, V7.4.3, V7.4.4, V7.4.5 | `test_browser_auth.py` covers logout and suspension, `test_privacy.py` covers closure | Third-party provider sessions can survive app logout. |
| [ ] Defenses Against Session Abuse <br> V7.5.1, V7.5.2, V7.5.3 | `test_browser_auth.py` exercises refresh reuse and request protection | Verify simultaneous replay and user-facing session management. |
| [ ] Federated Re-authentication <br> V7.6.1, V7.6.2 | `test_sso.py` checks pending sign-in against policy changes | No evidence of coordinated provider logout or forced fresh login. |

### V8 · Authorization

| Section and requirements | Evidence to inspect | Open checks or exclusion boundary |
|---|---|---|
| [ ] Authorization Documentation <br> V8.1.1, V8.1.2, V8.1.3, V8.1.4 | `docs/architecture.md` defines ownership, roles and grants | Maintain an explicit permission matrix as new operations ship. |
| [ ] General Authorization Design <br> V8.2.1, V8.2.2, V8.2.3, V8.2.4 | `test_authorization.py` and `test_route_access.py` exercise server enforcement | The route inventory cannot prove every field projection safe. |
| [ ] Operation Level Authorization <br> V8.3.1, V8.3.2, V8.3.3 | `test_retrieval_verification.py` checks fresh SQL authorization, `test_user_grants.py` checks grants | Revocations after the final snapshot cannot recall returned data. |
| [ ] Other Authorization Considerations <br> V8.4.1, V8.4.2 | `test_adversarial_leakage.py` and `test_privacy.py` check cross-company isolation | Infrastructure and privileged operator isolation need separate review. |

### V9 · Self-contained Tokens

| Section and requirements | Evidence to inspect | Open checks or exclusion boundary |
|---|---|---|
| [ ] Token source and integrity <br> V9.1.1, V9.1.2, V9.1.3 | `app/core/tokens.py` pins verification algorithm, `test_tokens.py` checks invalid tokens | Operational key rotation and emergency revocation drills pending. |
| [ ] Token content <br> V9.2.1, V9.2.2, V9.2.3, V9.2.4 | `app/core/tokens.py` requires subject, tenant, session and time claims | Local JWTs lack explicit issuer and audience binding. Isolate signing keys. |

### V10 · OAuth and OIDC

| Section and requirements | Evidence to inspect | Open checks or exclusion boundary |
|---|---|---|
| [ ] Generic OAuth and OIDC Security <br> V10.1.1, V10.1.2 | `docs/company-sso.md` and `test_sso.py` cover issuer and callback constraints | Review live clients and provider metadata changes. |
| [ ] OAuth Client <br> V10.2.1, V10.2.2, V10.2.3 | `oidc.py` and `test_sso.py` cover PKCE, state and callback replay | Validate redirect registrations with each provider. |
| [ ] OAuth Resource Server <br> V10.3.1, V10.3.2, V10.3.3, V10.3.4, V10.3.5 | `app/core/tokens.py` accepts local credentials for protected resources | No third-party OAuth resource API. Revisit before accepting delegated access tokens. |
| [ ] OAuth Authorization Server <br> V10.4.1, V10.4.2, V10.4.3, V10.4.4, V10.4.5, V10.4.6, V10.4.7, V10.4.8, V10.4.9, V10.4.10, V10.4.11, V10.4.12, V10.4.13, V10.4.14, V10.4.15, V10.4.16 | Outside scope. `app/api/routes/sso.py` implements a relying party | No OAuth authorization server in the route inventory. |
| [ ] OIDC Client <br> V10.5.1, V10.5.2, V10.5.3, V10.5.4, V10.5.5 | `test_sso.py` checks claims, issuer binding and provider subject | Provider key rollover and outages need live drills. |
| [ ] OpenID Provider <br> V10.6.1, V10.6.2 | Outside scope. `docs/company-sso.md` identifies external identity providers | Obtain provider assurances separately. |
| [ ] Consent Management <br> V10.7.1, V10.7.2, V10.7.3 | `docs/company-sso.md` documents registration and linking | Review provider scopes, consent notices and withdrawal procedures. |

### V11 · Cryptography

| Section and requirements | Evidence to inspect | Open checks or exclusion boundary |
|---|---|---|
| [ ] Cryptographic Inventory and Documentation <br> V11.1.1, V11.1.2, V11.1.3, V11.1.4 | `app/core/config.py` and `docs/company-sso.md` identify key material | Document every key owner, purpose, lifetime and rotation method. |
| [ ] Secure Cryptography Implementation <br> V11.2.1, V11.2.2, V11.2.3, V11.2.4, V11.2.5 | `app/core/tokens.py` and `oidc.py` use library primitives | Independent cryptographic implementation review pending. |
| [ ] Encryption Algorithms <br> V11.3.1, V11.3.2, V11.3.3, V11.3.4, V11.3.5 | `oidc.py` protects client configuration and tickets | Verify algorithm policy and at-rest coverage beyond these secrets. |
| [ ] Hashing and Hash-based Functions <br> V11.4.1, V11.4.2, V11.4.3, V11.4.4 | `test_passwords.py` covers verifiers, `retrieval.py` hashes questions | Guessable input hashes may be linkable. Review all hash purposes. |
| [ ] Random Values <br> V11.5.1, V11.5.2 | `management.py` uses secrets for invitations, `test_browser_auth.py` covers one-use capabilities | Inventory generators and assess effective entropy across flows. |
| [ ] Public Key Cryptography <br> V11.6.1, V11.6.2 | `oidc.py` and `test_sso.py` exercise signed ID token verification | Verify provider key lifecycle, TLS trust and rotation. |
| [ ] In-Use Data Cryptography <br> V11.7.1, V11.7.2 | `retrieval_verification.py` limits plaintext hydration, `scripts/privacy.py` handles plaintext archives | No confidential computing or verified memory clearing. |

### V12 · Secure Communication

| Section and requirements | Evidence to inspect | Open checks or exclusion boundary |
|---|---|---|
| [ ] General TLS Security Guidance <br> V12.1.1, V12.1.2, V12.1.3, V12.1.4, V12.1.5 | README distinguishes development and deployment, `browser_auth.py` requires secure cookies | Verify deployed TLS versions and certificate policy. |
| [ ] HTTPS Communication with External Facing Services <br> V12.2.1, V12.2.2 | `docs/company-sso.md` specifies HTTPS callback setup | Obtain live HSTS, redirect and certificate evidence. |
| [ ] General Service to Service Communication Security <br> V12.3.1, V12.3.2, V12.3.3, V12.3.4, V12.3.5 | `docker-compose.yml` lists internal services, README describes socket isolation | Development service links lack comprehensive TLS. Inspect production network controls. |

### V13 · Configuration

| Section and requirements | Evidence to inspect | Open checks or exclusion boundary |
|---|---|---|
| [ ] Configuration Documentation <br> V13.1.1, V13.1.2, V13.1.3, V13.1.4 | .env.example and README describe settings and startup | Check deployed configuration drift and secure overrides. |
| [ ] Backend Communication Configuration <br> V13.2.1, V13.2.2, V13.2.3, V13.2.4, V13.2.5, V13.2.6 | `docker-compose.yml` and `extraction.py` describe private services | Verify egress allowlists, DNS and managed endpoint authentication. |
| [ ] Secret Management <br> V13.3.1, V13.3.2, V13.3.3, V13.3.4 | `app/core/config.py` and `docs/privacy-operations.md` separate operator credentials | Prove actual grants, vault controls and rotation. |
| [ ] Unintended Information Leakage <br> V13.4.1, V13.4.2, V13.4.3, V13.4.4, V13.4.5, V13.4.6, V13.4.7 | `test_route_access.py` checks private markers, `test_sso.py` checks log handling | Review error middleware, documentation exposure and upstream logs. |

### V14 · Data Protection

| Section and requirements | Evidence to inspect | Open checks or exclusion boundary |
|---|---|---|
| [ ] Data Protection Documentation <br> V14.1.1, V14.1.2 | `docs/legal/privacy-notice.md` and `docs/privacy-operations.md` map data and lifetimes | Legal approval and supplier details pending. |
| [ ] General Data Protection <br> V14.2.1, V14.2.2, V14.2.3, V14.2.4, V14.2.5, V14.2.6, V14.2.7, V14.2.8 | `test_privacy.py` covers export, cleanup, legacy visibility and closure retry | External copies, backup expiry and evidence retirement remain operational gaps. |
| [ ] Client-side Data Protection <br> V14.3.1, V14.3.2, V14.3.3 | `frontend/src/auth.tsx` and `test_browser_auth.py` cover browser session handling | Inspect browser history, caches, shared devices and downloaded CSVs. |

### V15 · Secure Coding and Architecture

| Section and requirements | Evidence to inspect | Open checks or exclusion boundary |
|---|---|---|
| [ ] Secure Coding and Architecture Documentation <br> V15.1.1, V15.1.2, V15.1.3, V15.1.4, V15.1.5 | `docs/architecture.md` and `docs/threat-model.md` identify boundaries and abuse cases | Independent design review and owner sign-off pending. |
| [ ] Security Architecture and Dependencies <br> V15.2.1, V15.2.2, V15.2.3, V15.2.4, V15.2.5 | `pyproject.toml`, `frontend/package-lock.json` and Dockerfile describe dependencies | Require provenance, vulnerability review and update SLAs. |
| [ ] Defensive Coding <br> V15.3.1, V15.3.2, V15.3.3, V15.3.4, V15.3.5, V15.3.6, V15.3.7 | `test_retrieval_verification.py` checks fail-closed handling, `test_model_metadata.py` checks schema | Review exception paths and unsafe defaults outside tested cases. |
| [ ] Safe Concurrency <br> V15.4.1, V15.4.2, V15.4.3, V15.4.4 | `test_quota.py`, `test_reindex.py` and `test_management.py` exercise coordinated writes | Prove multi-host fault behavior. Privacy jobs require quiescence. |

### V16 · Security Logging and Error Handling

| Section and requirements | Evidence to inspect | Open checks or exclusion boundary |
|---|---|---|
| [ ] Security Logging Documentation <br> V16.1.1 | README and `docs/privacy-operations.md` separate diagnostics, evidence and retention | Define sink ownership, incident SLAs and escalation. |
| [ ] General Logging <br> V16.2.1, V16.2.2, V16.2.3, V16.2.4, V16.2.5 | `test_monitoring.py` checks telemetry, `retrieval.py` emits identifier-based events | Check clocks, redaction and injection handling in downstream collectors. |
| [ ] Security Events <br> V16.3.1, V16.3.2, V16.3.3, V16.3.4 | `test_audit_storage.py` and `test_monitoring.py` cover retrieval evidence and alerts | Compare event inventory against each required security event. |
| [ ] Log Protection <br> V16.4.1, V16.4.2, V16.4.3 | `test_audit_storage.py` tests append-only guards, README documents DDL trust | Schema owners remain privileged. External immutable storage unverified. |
| [ ] Error Handling <br> V16.5.1, V16.5.2, V16.5.3, V16.5.4 | `test_company_ai.py` and `test_retrieval_verification.py` exercise refusal and dependency failure | Review deployment error pages, timeouts and stack traces. |

### V17 · WebRTC

| Section and requirements | Evidence to inspect | Open checks or exclusion boundary |
|---|---|---|
| [ ] TURN Server <br> V17.1.1, V17.1.2 | Outside scope. `app/main.py` has no TURN service | Reassess if real-time relay functionality is introduced. |
| [ ] Media <br> V17.2.1, V17.2.2, V17.2.3, V17.2.4, V17.2.5, V17.2.6, V17.2.7, V17.2.8 | Outside scope. `docs/architecture.md` describes document processing only | Reassess before adding real-time media. |
| [ ] Signaling <br> V17.3.1, V17.3.2 | Outside scope. `test_route_access.py` inventories HTTP routes | Reassess before adding signaling channels. |
