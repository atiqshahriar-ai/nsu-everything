# NSU Everything backend

The SRS version 1.0 approved for this academic prototype defines the feature baseline. Read [requirements traceability](docs/REQUIREMENTS_TRACEABILITY.md) before changing behavior. The UML and RDS3 M04 bundle were reviewed separately. Keep provider status and limitations current.

## Boundaries

- `api` validates HTTP input, identifies the actor from Supabase Auth and coordinates a user-scoped transaction.
- `database` owns parameterized SQL and PostgreSQL sessions. Use explicit ownership predicates and composite ownership foreign keys. Keep RLS enabled and forced. Keep runtime users separate from the migration owner.
- `integrations` fetches authorized external data and normalizes source records. Store source IDs and stable provenance. Keep the RDS3 reader independent and loopback-only.
- `academic` contains the deterministic attendance, grade and GPA engines. Use Decimal. Preserve actual zero, pending and unknown as distinct states.
- `ai` accepts untrusted content, sends minimized context after consent, validates the response and generates reviewable drafts. Keep prompt versions and evidence.
- `jobs` leases work without giving the dispatcher academic payload access. Commit side effects and leased completion together. Apply the connection generation fence for sync writes.

## Operating rules

- Keep Google application sign-in separate from Gmail and Classroom OAuth. Validate signature, issuer, audience, expiration and authenticated role. Use provider scopes only as needed. Keep provider credentials server-side and encrypted.
- Keep external records read-only. Require explicit confirmation for cross-source course mappings, candidate events and grading policy activation. Preserve official, draft, estimated, simulated, student-reported, import and mock labels.
- Keep RDS3 passwords, browser-login automation, Cloudflare workarounds, privileged client database keys, raw private attachments and provider tokens out of the repository, logs and exports.
- Use synthetic records in examples. Leave transport failures visible and permit recovery without deleting previously usable caches.
- Add migrations for schema changes. Regenerate the OpenAPI contract and update frontend handoff when API behavior changes.

## Checks

Run `uv sync --locked`, `uv run ruff check backend scripts`, `uv run ruff format --check backend scripts` and `PYTHONPATH=backend uv run python -m scripts.openapi --check`. Run `uv run python -m pytest -q` and use a disposable PostgreSQL admin DSN via `NSU_TEST_DATABASE_URL` with `NSU_REQUIRE_DB_TESTS=true` for acceptance. The PostgreSQL suite creates and drops an isolated database and temporary roles.

## Frontend and full-stack work

- React routes and layout live under `frontend/src/app/`. Feature pages live under `frontend/src/features/`. Keep typed HTTP, session state, jobs and date formatting in `frontend/src/lib/`. Reuse the accessible controls in `frontend/src/components/`.
- The backend owns academic calculations, course and source authorization, reminder timing and calendar conflict rules. Keep visible provenance in every academic view. Keep production integrations unavailable until explicitly configured. Use safe provider links for files that lack a verified preview path.
- Preserve the warm dark theme, keyboard focus, responsive bottom navigation and semantic forms. Keep variable accent themes client-local. Support 360 px widths without horizontal page scrolling.
- Regenerate `frontend/src/lib/schema.d.ts` from `contracts/openapi.json`. Run `npm --prefix frontend run lint`, `npm --prefix frontend run test`, `npm --prefix frontend run build` and the full-stack PostgreSQL browser suite via `PYTHONPATH=backend uv run --locked python -m scripts.e2e_stack`.
- Report provider evidence using the five statuses in the integration guide. Preserve previous facts in milestone tags and work from the release checkpoint.
