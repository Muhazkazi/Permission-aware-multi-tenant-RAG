# External processor register

**DRAFT - needs lawyer review**

This inventory describes possible recipients. [Operator] must verify the actual enabled services, contracting entities, controller or processor roles, locations, subprocessors, agreements, transfers, retention, training restrictions and deletion evidence per deployment. Record the approving owner, date and customer notification for every change. Unfilled entries require review before use.

| Recipient or integration | Condition and purpose | Data potentially shared | Open decision |
|---|---|---|---|
| [Hosting, managed storage, recovery and support suppliers] | If infrastructure or support is outsourced | All hosted records, files, indexes, secrets and backups within scope | Identify regions, access logs, keys, expiry and recovery tests |
| [SMTP or notification relay] | Invitations, recovery and configured operations alerts | Recipient addresses, one-time links and event metadata | Verify transport, link scanning, message deletion and relay logs |
| Google identity services | Company enables Google OIDC | Sign-in request, account identifiers, claims and browser network metadata | Confirm customer contract and responsibility for sign-in records |
| Microsoft Entra ID | Company enables Microsoft OIDC | Directory and sign-in identifiers, claims and browser network metadata | Confirm tenant registration and identity log policies |
| [DNS resolver] | Domain verification and endpoint resolution | Hostnames, domain verification records and network metadata | Identify resolver operator and logging |
| [Configured OpenAI-compatible endpoint] | HTTP generation enabled and company permits external AI | Question, selected authorized passages and citation context | Identify actual operator, region, training use and retention before enabling. Protocol compatibility does not identify the supplier. |
| [Log, monitoring and incident services] | If telemetry or alerts leave the installation | Operational identifiers, timing, counters and security events | Review redaction, recipient access and expiry |
| API documentation asset hosts | When browser documentation loads third-party assets | Browser IP and request metadata | Inventory loaded domains, restrict docs or self-host assets |

Self-hosted MySQL, Qdrant, Redis, parser, scanner and local embeddings run within the deployment. Their software publishers do not receive uploads merely because the software is installed. Inventory build-time registries, model downloads and signature updates separately. Keep company content out of build jobs. No supplier approval or live external model use is implied here.
