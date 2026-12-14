# Phase 13 review · 14 December 2026

## Backend and storage

- Local `pytest -q` completed with **612 passed, 9 warnings**. The warnings concerned Starlette and Authlib HTTP clients, local Qdrant index behavior and Alembic configuration. `ruff check .` reported **All checks passed!**
- `tests/test_privacy.py` creates a company, accepts an invitation, authenticates, uploads, asks, records feedback, exports, interrupts closure and retries. It checks surviving audit evidence, session denial and another company's data. It also checks retention, operator identity restrictions and rotated log selection. A separate SQLite rehearsal verified an existing company's upgrade, an unused migration downgrade and refusal to downgrade during closure.
- The local retrieval benchmark counted **0 leaks in 594 requests**. The counts were 324 matrix requests, 6 after revocation, 30 ready controls, 18 admin-without-read requests and 72 each for processing, failed and deleted documents. The command used 100 separate latency pairs. These probes used synthetic content, local generation, SQLite and in-memory Qdrant.
- `tests/test_route_access.py` compares the running app's method/path pairs with executed cases, including hidden, documentation and conditional demo routes. Public routes receive anonymous or invalid-capability probes. Protected routes receive unauthenticated, disabled and foreign-company requests with spoofed scope. Admin routes also receive a non-admin probe. Status expectations distinguish access to one's own company from access to foreign objects. This supplements the adversarial retrieval suite. CI runs both and fails on an unregistered route.
- `scripts/verify-image.ps1` verified the Linux wheel, upload route, migration, PDF and DOCX extraction and storage. A separate disposable Compose rehearsal seeded a company at revision 0016, upgraded to 0017 and ran `alembic check` with no new operations. Using MySQL, Redis, server Qdrant and the worker services, a fresh company went through invitation, login, upload, search, export, retention and closure. The ZIP contained vectors and the original, the old bearer returned 401 and the isolated collection count was zero.
- Repeating the rehearsal with a restricted MySQL operator exposed an unnecessary exclusive lock on the vector registry. After switching to a shared lock, the export, retention and close commands passed with read-only registry access and no audit update or delete grants. Production grants, backup expiry and restore replay still need verification.

## Browser and accessibility

TypeScript and Vite builds succeeded. Vitest reported **28 passed** and Playwright reported **28 passed**. Run `npm test` and `npm run e2e` from [frontend](../frontend/README.md) after installing its dependencies and Chromium. The suite includes axe checks tagged for WCAG 2.0, 2.1 and 2.2 through AA, gallery overflow checks and light and dark projects at 1440 × 900 and 390 × 844. Gallery fixtures use synthetic data.

| Manually inspected capture | Observation |
|---|---|
| [Desktop Ask](screenshots/ask-answer.png) | Answer, citation and composer are visible together. |
| [Mobile sign-in](screenshots/sign-in.png) and [source](screenshots/ask-source.png) | Sign-in fields and the quoted passage fit the viewport. |
| [Mobile documents](screenshots/documents-list.png) and dark feedback | Cards scroll vertically. The company header truncates long text. |
| Mobile Ask error and desktop dark security | Retry is visible. The success toast briefly overlaps the lower-right part of the alert table. |
| Mobile activity, access denial, no results and document deletion | The expanded question wraps in its card. Denial and no-results screens show a next step. The deletion dialog shows the affected count and separates Cancel from Delete. |

These were sampled visual checks. The remaining gallery captures can be regenerated locally. Manual screen-reader, high zoom, assistive input and broader device testing remain open. Automated checks alone cannot establish WCAG conformance.
