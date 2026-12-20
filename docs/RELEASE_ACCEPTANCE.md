# NSU Everything v2 release acceptance

CSE327 Software Engineering · Group 01 · North South University

## Milestones

| Checkpoint | Evidence |
|---|---|
| Backend v1.0.0 | Recovered checked-out commit `10de1d3a58ac7e23775006dc005acdf5c7d351c1`, verified previous archive checksums, and reran all 23 baseline PostgreSQL tests. |
| M02 `milestone-m02` | 29 PostgreSQL tests after OAuth claim fencing, early token renewal, configuration validation and literal source search. |
| M03 `milestone-m03` | Typed React workspace, production build, frontend lint and component tests. |
| M04 `milestone-m04` | 33 PostgreSQL-backed and fixture tests, assisted import preview, documented Canvas coverage and redacted smoke toolkit. |
| M05 `milestone-m05` | Final release checkpoint, end-to-end checks, captured previews and independent source recovery. |

## Acceptance commands

| Check | Result |
|---|---|
| `NSU_REQUIRE_DB_TESTS=true .venv/bin/python -m pytest -q` with a disposable PostgreSQL DSN | 34 tests passed. The suite exercised real PostgreSQL 16.2 migrations, scoped actor transactions, direct two-user RLS, worker recovery, approved import and validation cases. |
| `.venv/bin/ruff check backend scripts` and `.venv/bin/ruff format --check backend scripts` | Passed. |
| `PYTHONPATH=backend .venv/bin/python -m scripts.openapi --check` and `npm --prefix frontend run types` | Generated OpenAPI and TypeScript types verified. |
| `npm --prefix frontend run check`, `npm --prefix frontend run lint`, and `npm --prefix frontend run format:check` | Passed. |
| `npm --prefix frontend run test` and `npm --prefix frontend run build` | 3 component or display tests passed. The Vite production bundle built. |
| `PYTHONPATH=backend .venv/bin/python -m scripts.e2e_stack` | 9 Chromium tests against FastAPI, a separate worker, synthetic AI and a fresh PostgreSQL database. The test provider is a fictional HTTP service reached on loopback. |
| Clean dependency directories | `uv sync --locked` and `npm ci` installed the exact lockfiles in a fresh scratch directory. The Python installation imported FastAPI and psycopg. |
| Compose and owner preview | `docker compose config --quiet` passed. A native synthetic stack ran behind the owner-authenticated Cloud preview. The full Compose runtime still needs a host with sufficient Docker image storage. |

The Pytest run emitted one test-client deprecation warning. npm emitted an ESLint version support warning and listed the locked esbuild install script. GitHub Actions is configured and awaits a repository runner.

## Browser coverage

The actual browser navigated the running app for all listed workflows. It checked demo sign-in and new-profile onboarding, semester selection, course materials and assessments, two-user access, sync failure and recovery, inbox search and analysis, event review, outline upload and confirmation, grade and attendance simulations, plan task completion, authorized CSV mapping, GPA/CGPA, calendar navigation/edit/delete, notifications and settings.

Chromium verified desktop at 1440×900 and mobile at 390×844 and 360×800. Mobile tests check that dashboard, inbox, calendar and academic progress fit without horizontal page scrolling, and exercise mobile navigation. The screenshots show fictional data only. Calendar dates follow the execution environment's Dhaka date.

## External actions

| Area | Status | Remaining action |
|---|---|---|
| Canvas | MOCK_VERIFIED | Institution approves the test Developer Key and scopes. Owner configures the isolated integration and runs the approved OAuth or developer-only PAT smoke. |
| Gmail | MOCK_VERIFIED | Institution and Google approve the read integration. Owner configures test credentials and an academic label and runs the redacted smoke. |
| Classroom | MOCK_VERIFIED | Institution approves an OAuth test account with access to a real permitted classroom. Owner configures and runs the smoke. |
| RDS3 | MOCK_VERIFIED | Institution approves any future live connection. Assisted RDS3 import and local mock work without live access. |
| Supabase Auth | MOCK_VERIFIED | Owner configures hosted Supabase and Google sign-in, then runs two-user verification with authorized identities. |
| Gemini | MOCK_VERIFIED | Owner and institution approve processing and configure server-side credentials. Run all three fictional live smoke cases and review usage. |
| Deployment | Ready for configuration | Developer runs Docker Compose on a host with adequate space, then validates HTTPS routing, backup restore, hosted load and health. |
| Retention and faculty-specific rules | Awaiting policy | Institution confirms retention and any grading or CGPA rules outside the currently supported set. |

## Recovery

The final tag is `v2.0.0`. Run `git rev-parse v2.0.0^{}` in the recovered repository. The distributed report provides the release commit and transport checks. Verify the hashes before using a downloaded package. Both source formats recover without GitHub. Development environment files, credentials, virtual environments, npm dependencies, local databases, generated build directories and private academic records are excluded.
