# Folio design brief

Folio helps people find documents they can read and helps administrators manage access. The first line on a screen should tell the reader what they can do next. Keep ownership, classification, access, processing status and source evidence distinct. In particular, a public document is still scoped to its company. An administrator may see metadata without a read grant.

## What is already here

- `frontend/` is a React 19 and TypeScript SPA built with Vite 8. React Router handles routes, TanStack Query handles server state, and React Hook Form and Zod support forms. The lazy `/design` route is guarded by `import.meta.env.DEV` in `src/main.tsx`.
- Tailwind 4 runs through the Vite plugin. `src/index.css` holds theme variables, the Tailwind mapping and shared styles. `src/design.tsx` is the component gallery. There is no separate token package or design directory. The root follows the system color scheme initially and the appearance toggle lives in memory.
- `components.json` describes shadcn/ui New York. The local primitives in `src/components/ui` combine CVA, clsx, tailwind-merge, Radix Slot and Tabs, Lucide SVGs and native controls. Drawers and dialogs use native modal dialogs. The workspace uses a Radix account menu. Keep native keyboard behavior, visible labels, focus return and busy states intact.
- The previous type stack used local Fontsource Inter at three static weights and JetBrains Mono regular. Use Fontsource Inter Variable for the interface and keep JetBrains Mono for codes and identifiers. Bundle WOFF2 files with the app. No third-party requests, remote fonts, analytics, icon scripts or external artwork.

## Design direction

Design the dark palette first. Keep the same hierarchy on light backgrounds. Use graphite and paper surfaces, an indigo-violet accent, teal for healthy or allowed states, amber for attention and red for danger or restricted states. Pair classification names with distinct globe, building and lock silhouettes. Never rely on hue alone.

Use a static gradient mesh behind solid reading surfaces. Layer a thin gradient edge and soft shadows around 16–20 px cards. Give overview links unequal widths where space permits, tabular counts and a clear destination. Use only existing response values for workspace data. Confine translucency to the top bar, sign-in panel and modal surfaces, with opaque fallbacks. Keep tables sharp. Use 150–250 ms transitions, small lifts on interactive cards and short staggered entrances. Disable transitions, animation and smooth movement for reduced motion.

### Principles from public pages

| Source | Principle to apply |
| --- | --- |
| [Linear](https://linear.app/) | Group workspace tools separately from management tasks and keep contextual actions close to their subject. |
| [Stripe](https://stripe.com/) | Lead with the primary task and let secondary actions recede. |
| [Vercel](https://vercel.com/) | Separate platform navigation from technical detail and make identifiers easy to scan. |
| [Mercury](https://mercury.com/) | Organize complex choices around familiar tasks with brief explanations. |
| [Supabase](https://supabase.com/) | Give related capabilities a consistent icon, label and description rhythm. |
| [PostHog](https://posthog.com/) | Let people try a component to learn what it does. |
| [Plausible](https://plausible.io/) | Keep the overview compact and make the path to detail obvious. |

Keep Folio’s own mark, wording, illustrations and layouts. These references inform principles only.

## Security and hosting

- Preserve all request paths, session handling, token lifetime, server authorization, audit boundaries and permission checks. No new persistence, identity inputs, client-side access decisions or additional data fetches. Keep preview fixtures separate from live workspace data.
- `frontend/vite.config.ts` sets default, base, object, form and frame ancestry policies to deny. Images, fonts and connections are same-origin. Scripts and styles are same-origin with a nonce for Vite development injection only. Use local stylesheets and classes. Avoid inline scripts, style attributes, data URLs and CSP exceptions.
- Vite proxies authentication, health, feedback, Ask and nested document, admin and audit API paths. Leave the password-reset page and browser routes to the router. The isolated browser tests use port 8011 instead of 8000. The API’s SSO handoff in `app/api/routes/browser_sessions.py` has its own nonce-only script policy and same-origin connections.
- The root Dockerfile runs Uvicorn with proxy headers disabled. Compose configures the API and dependencies and supplies no SPA host or reverse proxy. The production build injects a CSP meta tag. A static host must also send the response headers from Vite, especially `frame-ancestors 'none'` (HTTP only), `no-referrer`, `no-store` and `nosniff`. Preserve the browser origin and streaming proxy behavior.

## Acceptance checks

Target WCAG AA in both themes. Check ordinary text at 4.5:1, large text and essential control boundaries at 3:1, visible keyboard focus, non-color state cues, reading order, reflow, touch targets and reduced motion. Keep 14 px body text and 44 px form controls. Review translucent surfaces against their actual backgrounds.

Run the production build and Vitest from `frontend/`. Playwright starts a dedicated Vite server and isolated Python API. The sign-in, Ask, design, documents, administration, feedback and SSO galleries exercise Chromium at 1440 × 900 and 390 × 844 with light and dark preferences and reduced motion. The gallery checks overflow, focus, CSP errors and axe WCAG A/AA tags through 2.2. Inspect `frontend/screenshots/<project>/design.png` and `design-full.png` alongside the workspace and modal captures. Screenshots are ignored locally. Automated scans are only part of an accessibility review. Run pytest and Ruff from the repository root. There is no frontend lint script.
