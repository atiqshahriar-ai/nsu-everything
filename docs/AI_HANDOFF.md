# Independent AI handoff

NSU Everything is the CSE327 Software Engineering project for Group 01 at North South University. It is a portable academic workspace for privately aggregating permitted records, calculating academic estimates, and reviewing AI suggestions. Use the Group 01 SRS v1.0 and UML as the requirements baseline. The owner's replacement UI specification defines the visual direction.

## Recovery and release state

- Backend v1.0.0 baseline `10de1d3a58ac7e23775006dc005acdf5c7d351c1`
- M02 backend hardening tag `milestone-m02`
- M03 frontend tag `milestone-m03`
- M04 integration and portability tag `milestone-m04`
- M05 acceptance and v2 release tags `milestone-m05` and `v2.0.0`
- Resolve the complete release commit with `git rev-parse v2.0.0^{}` after cloning the delivery bundle. See the distributed copy of this handoff for the release hash.

Recover with `sha256sum -c SHA256SUMS.txt` and `git clone NSU_Everything_FullStack_v2.bundle nsu-everything`. Run `git -C nsu-everything fsck --full`. The ZIP contains the same tracked source. Use the tagged checkpoint compatible with the migrated database. For a schema rollback use an approved backup restored and tested in isolation before cutover. [Deployment](DEPLOYMENT.md)

## Architecture and feature inventory

| Domain | Frontend | Backend and data |
|---|---|---|
| Identity and onboarding | `app/Entry.tsx`, `lib/auth.tsx` | `auth/tokens.py`, `api/accounts.py`, profiles and preferences |
| Dashboard and course workspace | `features/courses.tsx` | `api/productivity.py`, `api/academic.py`, terms, courses, mappings and normalized records |
| Connected accounts | `features/settings.tsx` | `integrations/{oauth,canvas,gmail,classroom,service,sync}.py`, Fernet vault, PostgreSQL jobs and leases |
| Smart Inbox | `features/inbox.tsx` | Inbox routes, structured candidates, source evidence and explicit event creation |
| Outline, grade, attendance and analytics | `features/academic.tsx` | `academic/`, confirmed policies, deterministic Decimal calculations and stored records |
| Assisted imports | `features/imports.tsx` | `integrations/rds3/imports.py`, preview, explicit canonical mapping and idempotent import |
| Calendar | `features/calendar.tsx` | `calendar/`, timed overlap, date-only events and reminders |
| Study plans and tasks | `features/planner.tsx` | `planner/`, editable drafts, active plan guard and progress |
| Notifications and data removal | `features/settings.tsx` | `notifications/`, settings, connection and profile deletion |

Frontend paths are under `frontend/src/`. Backend paths are under `backend/app/`. The API starts at `app.main:app`. The worker entry point is `app.jobs.worker`. PostgreSQL schema and roles are versioned under `supabase/migrations/`. The generated `contracts/openapi.json` drives `frontend/src/lib/schema.d.ts`. Durable queue and worker logic live in `backend/app/jobs/`.

The stack is FastAPI, Python 3.12, PostgreSQL 16, Supabase Auth, Fernet, Gemini SDK, React, TypeScript, Vite, React Router, TanStack Query, Lucide and CSS design tokens. Scoped transactions and forced RLS derive the actor from the verified signed subject. Unrestricted worker dispatch access is limited to job routing metadata. Provider writes, publish operations and portal-login automation are outside the application.

The desktop uses a persistent sidebar, compact utilities, terracotta-accented hero and colored course cards. Phones switch to bottom navigation and full-width inbox details. Theme selection is local. Imported materials link to an authenticated source when supported. No document viewer fabricates content. No hardcoded academic records are sent on API errors.

## Start, test and check

1. Use `scripts/fullstack.sh up` to start the Compose demo. Shut down with `scripts/fullstack.sh down`.
2. For native setup use an empty PostgreSQL 16 development database and the isolated DSNs described in the README. Run `PYTHONPATH=backend uv run --locked python -m scripts.dev migrate`, then `scripts/fullstack.sh native`. The native command seeds only missing demo profiles and starts the API, worker, Vite and fictional RDS3 service.
3. Validate configuration through `PYTHONPATH=backend uv run --locked python -m scripts.config_check api` and use `worker` for the worker service. Regenerate both contracts after API changes.
4. Run the backend suite with `NSU_REQUIRE_DB_TESTS=true uv run --locked python -m pytest -q` and a disposable `NSU_TEST_DATABASE_URL`. Run npm lint, test and build in `frontend/`. Run `PYTHONPATH=backend uv run --locked python -m scripts.e2e_stack` to build and test the application against isolated PostgreSQL with Chromium.
5. Sign in as Alice, select a term, open an assessment and run a what-if. Analyze a fictional inbox message and confirm an event. Upload the sample policy text, confirm a draft, and generate a study plan. Mark a task complete. Test provider failure and recovery with the browser harness. Use Bob to verify owner isolation. Verify the remapped RDS3 CSV under Utilities and compare its provenance in Attendance or Academic Analytics.

Test coordinates, outcomes and remaining limitations are in [Release acceptance](RELEASE_ACCEPTANCE.md).

## External configuration and next actions

1. **Owner and institution** provision a Supabase project, enable Google sign-in and supply two onboarded test identities. Use distinct TLS-verified API and worker database DSNs, HTTPS origins, Fernet keys, the Supabase project URL and the frontend publishable key. Run the two-user live smoke.
2. **Institution** approve Canvas Developer Key scopes, Gmail academic label ingestion, Classroom test access and Gemini educational-data processing. **Owner** set matching server variables in the secrets manager and run redacted smoke commands. Gemini smoke uses fictional inputs. Canvas developer PAT tests are for an allowlisted developer account only.
3. **Institution** confirm approved RDS3 access if available, official faculty grading rules and retention policy. The current assisted import and manual workflows are the operational path.
4. **Developer** run the Compose runtime test on a host with adequate disk and validate hosted routing, backup restoration and deployment load. Current PostgreSQL and synthetic browser results are local evidence. Push reminders, institutional grade rules outside confirmed supported policies and genuine external file previews without a permitted source remain out of the verified release.

Use the exact redirect paths, variables, role grants and smoke commands in the [Live Setup Guide](LIVE_SETUP_GUIDE.md). The configured provider should never be enabled solely to change an evidence status.

## Phone activation checklist

1. Save all release files and keep the checksum manifest with them.
2. Open the owner-only demo or ask the developer to start the local demo. Select **Alice**.
3. Open **Courses**, then **Inbox** and **Calendar**. Try the fictional analysis and confirmation.
4. Before connecting real accounts, confirm institutional permission and have the developer configure Supabase and provider secrets.
5. Save the redacted smoke reports. Use assisted RDS3 import while approved live access is pending.

## Continuation prompt

> Continue NSU Everything from Git tag v2.0.0. Read AGENTS.md, AI_HANDOFF.md, LIVE_SETUP_GUIDE.md, DEPLOYMENT.md and RELEASE_ACCEPTANCE.md. Preserve the current API, policy calculations, worker queue, and tenant isolation. First verify the checksum, database migration, and working synthetic browser suite. Then configure only the institution-approved live services available in secure environment settings and run their redacted smoke checks. Record actual evidence levels, fix reproducible defects, update the implementation plan, and deliver a verified Git checkpoint. Never request secrets in the transcript, use real student data in the demo, or bypass RDS3 access controls.
