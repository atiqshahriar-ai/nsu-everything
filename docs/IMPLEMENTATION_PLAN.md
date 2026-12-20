# Implementation plan

## Verified baseline

Backend v1.0.0 is commit `10de1d3a58ac7e23775006dc005acdf5c7d351c1`. The checkout and bundle checksum match the release. Preserve FastAPI, PostgreSQL RLS, Supabase Auth, Gemini and the database-backed worker. The Group 01 SRS and UML define workflows. The owner's amended design specification defines the interface.

| Milestone | Implementation | Acceptance |
|---|---|---|
| M02 | Audit all 12 modules, close lifecycle and validation gaps, regenerate OpenAPI | PostgreSQL suite, owner isolation, targeted regressions and Git checkpoint |
| M03 | React workspace with TypeScript contracts, separate demo and Supabase sign-in, server-backed workflows | Type checking, lint, component tests, build and Git checkpoint |
| M04 | Provider coverage, secure smoke commands, assisted import, local and hosted setup | Fixture tests, accurate evidence levels and Git checkpoint |
| M05 | Browser acceptance against FastAPI and PostgreSQL, screenshots, handoff and transport exports | Desktop/mobile evidence, bundle restoration, byte comparison, checksums and Git checkpoint |

Keep provider credentials and student data server-side, use backend calculations throughout, and use native PostgreSQL if container startup is unavailable. Provider credentials and institutional permission are dependencies for live evidence. The synthetic path is independent.

## M02 checkpoint

The unchanged baseline passed 23 tests against PostgreSQL. The hardened checkpoint passed 29. The audit covered ownership and SQL constraints, capability boundaries, token renewal, assignment and result association, calendar range semantics, task and reminder deduplication, evidence validation, upload isolation and durable-worker terminal states.

| Surface | Decision |
|---|---|
| Authentication, integration and isolation | Bind callbacks to a claimed, expiring database row through completion. Refresh once on early authorization failure. Reject insecure production DSNs and malformed origins. Retain actor-scoped database transactions. |
| Dashboard and course workspace | Preserve term scoping and raw result provenance. Project confirmed category overrides into the workspace. Flag changed source mappings for student review. |
| Inbox and outline | Use literal owner-scoped search. Preserve versioning and the bounded PDF subprocess. |
| Attendance, grades and analytics | Retain the audited Decimal functions and confirmed-policy gates. |
| Calendar, planner, progress and notifications | Retain server-owned day boundaries, overlap rules, active plan guards and idempotent reminders. |

## M03 checkpoint

React, Vite, typed OpenAPI calls, TanStack Query, React Router, Lucide and a shared CSS theme split the UI into domain workspaces. The application reads the server's enabled capabilities at sign-in. The demo and Supabase pathways have separate session handling. The server computes every grade, attendance and GPA result and returns separate estimates and hypothetical values.

TypeScript checks, frontend lint, the production bundle and three component tests passed. M04 replaces the initial JSON-only import form with a server-validated preview and term mapping. M05 exercises all workflows over a real HTTP stack.

## M04 checkpoint

The assisted import accepts CSV and JSON with a backend-validated dry run, canonical course/term mapping, duplicate and conflict reports, and checked commit. The existing import entry point remains available. Canvas adds self-identity rechecks and paginated module items. The operator toolkit provides one redacted smoke command per provider, and the deploy scripts support isolated demo setup on Compose or native PostgreSQL. Approved provider secrets remain external dependencies.

## M05 checkpoint

Use the production frontend bundle with real API and worker processes over disposable PostgreSQL. Chromium validates demo sign-in and onboarding, source workflows, academic calculations, calendar and notifications, and checks both phone widths for overflow. A deliberate loopback provider outage tests recovery without live institutional access. Keep the accepted screenshots in the transport archive only. The release checklist finishes with independent bundle clone, ZIP comparison and checksum verification.
