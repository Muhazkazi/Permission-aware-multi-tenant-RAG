# Company sign-in with Google or Microsoft

Company sign-in is optional. A platform operator manages registrations and
existing account links using `python -m scripts.sso`. Tenant admins can use
the existing invitation, role and deactivation controls. SSO adds no grants
to documents and does not change the bearer-token requirements of protected
API endpoints.

## Register an application

1. Use an HTTPS browser origin serving Folio and the API together. Set
   `PUBLIC_ORIGIN` to that exact origin without a trailing slash. Allow the
   frontend router to handle `/sso`, `/sso/finish` and `/sso/error`. Proxy
   `/auth/sso/*` to the API. Keep query strings out of access logs, tracing,
   error reporting and analytics. The callback carries a short-lived code.
2. Register a confidential web application with one or both providers.
   The exact redirect URI is `<PUBLIC_ORIGIN>/auth/sso/callback`. Use the
   authorization code flow. The app requests `openid email profile` and
   uses S256 PKCE. It does not request offline access.
   * For [Google Workspace](https://developers.google.com/identity/openid-connect/openid-connect)
     use a web OAuth client. The signed `hd` claim must match the verified
     domain and `email_verified` must be true. Consumer accounts are excluded.
   * For [Microsoft Entra ID](https://learn.microsoft.com/en-us/entra/identity-platform/v2-protocols-oidc)
     register a single-tenant web app. Use the directory UUID, not a shared
     authority. Both the v2 issuer and `tid` must match. Configure the
     [email claim](https://learn.microsoft.com/en-us/entra/identity-platform/id-token-claims-reference)
     for invitation redemption. A mutable Microsoft email or username cannot
     establish an account link.
3. Generate a separate Fernet key for `SSO_ENCRYPTION_KEY`. Keep it stable
   across all API replicas and the operator CLI. Store it outside the database
   and back it up securely. For local development the following adds a key
   only if the untracked `.env` lacks one. Do not overwrite an existing key.

```powershell
if (-not (Select-String -Path .env -Pattern '^SSO_ENCRYPTION_KEY=' -Quiet)) {
    $key = python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    Add-Content -Path .env -Value ("`nSSO_ENCRYPTION_KEY=" + $key) -Encoding ascii
    Remove-Variable key
}
```

Rebuild and migrate to the current head before use. Replace every older API
instance before enforcing SSO. Redis 7 is used for short-lived one-use
proofs. The API must reach the provider's HTTPS token and signing-key
endpoints. The operator process needs a trusted DNS resolver.

## Verify a domain and register a company

Run from the repository root in the activated environment using the same
database and encryption key as the API. Each company can configure one
domain and client per provider. Use a lowercase ASCII domain. The tenant ID
is the local company UUID from the provisioning CLI.

```powershell
$company = "<company-uuid>"
$domain = "example.com"
python -m scripts.sso --tenant $company challenge --domain $domain
```

Publish the returned TXT value at the exact name shown and wait for DNS
propagation. The proof is specific to the company and domain. Configuration
and secret rotation both check the record. Ownership is checked at
configuration time. Reverify after changes to company domain ownership.

In a short-lived operator shell, inject `SSO_CLIENT_ID` and
`SSO_CLIENT_SECRET` from your secret manager. For Microsoft also set
`SSO_MICROSOFT_TENANT_ID`. Keep provider credentials out of command
arguments and shell history. Choose the matching command with the
corresponding credentials loaded.

```powershell
python -m scripts.sso --tenant $company configure --provider google --domain $domain
python -m scripts.sso --tenant $company configure --provider microsoft --domain $domain
```

For a Compose-only installation, pass the environment names to a disposable
operator container. For example, with Microsoft's variables loaded, run

```powershell
docker compose run --rm --no-deps -e SSO_CLIENT_ID -e SSO_CLIENT_SECRET -e SSO_MICROSOFT_TENANT_ID api python -m scripts.sso --tenant $company configure --provider microsoft --domain $domain
```

The API reads the encrypted client secret from SQL. It never needs the
plaintext provider secret in its environment. Close the operator shell
after use. Repeat configure with the same identifiers to rotate the client
secret. Remove affected links before changing the client, directory or
domain. Keep the previous encryption key until all affected registrations
have been reconfigured with the replacement key and tested.

## Allow an account

* **New members** receive an ordinary company invitation. Choose
  **Continue with Google or Microsoft**, enter the company slug and the
  invitation code, and select the provider. Only a valid, unexpired code
  for this company, the verified domain and the matching provider email
  can create an account. The transaction consumes the invitation and binds
  the identity. It cannot claim an existing account or bootstrap an admin.
  Assign roles in Folio. An account created this way has a random unknown
  password. Use local password recovery to set one for local MFA enrollment.
* **Existing members** need an explicit link. Obtain the exact case-sensitive
  OIDC `sub` for this application's issuer from a trusted, verified provider
  record. Microsoft subjects can be specific to the client application.
  Do not substitute a directory object ID, email or an unverified user
  assertion. Load the subject into `SSO_SUBJECT` in the operator environment.
  The local user ID comes from the tenant directory.

```powershell
$user = "<local-user-uuid>"
python -m scripts.sso --tenant $company link --provider google --user $user
```

Use `--provider microsoft` for an Entra link. To remove a link and revoke
the user's sessions, run the corresponding command with `unlink` in place
of `link`. The encrypted registration is company-bound. Account lookups
use a tenant-scoped hash of the exact issuer and subject. Provider roles,
groups and email matches never grant permissions.

## Require SSO and retain emergency access

First test a linked account in a separate browser. Create or designate a
local-only active admin with a tested password and enrolled Folio MFA.
Store recovery codes securely apart from the password. Keep this account
independent of both providers.

```powershell
$emergency = "<local-admin-uuid>"
python -m scripts.sso --tenant $company require --break-glass $emergency
```

The change revokes existing sessions and pending password resets for the
company. Password sign-in now requires the designated admin, its password
and local second factor. Password resets and factor enrollment do not
issue sessions. The designated account cannot be linked, deactivated,
demoted or have MFA disabled. To replace it run `require` with another
eligible admin. To restore ordinary password access and revoke existing
sessions, run

```powershell
python -m scripts.sso --tenant $company optional
```

## Session and offboarding behavior

* Application state and nonce are fresh for each sign-in. The browser
  receives a Secure, HttpOnly binding cookie. Redis consumes encrypted
  state atomically with a five-minute limit. A separate single-use cookie
  completes sign-in within five minutes, including any required local MFA.
  Retry from the start after an error. No provider token is stored in
  browser storage or sent to the frontend.
* Completion rechecks the registration, company, account and policy under
  the company lock. Normal session rotation, CSRF checks and SQL membership
  checks apply. Configuration, linking, policy changes and login results
  use the existing append-only audit.
* **Deactivate users in Folio for immediate revocation.** Provider removal
  applies on the next provider sign-in. There is no provisioning or
  continuous provider session check. Local refresh can continue until
  revocation or family expiry. In optional mode, local password access
  is independent of provider access.
