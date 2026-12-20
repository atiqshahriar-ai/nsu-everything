# Live provider setup

Run the demo and complete the security smoke tests before asking students to connect real accounts. Configure deployment secrets through the host's secrets manager. The CLI commands read environment settings and report categories and counts.

## 1. Supabase and Google sign-in

1. Create a Supabase project under the approved organization. Save the project origin and publishable key from its Connect dialog. Keep database, migration and service-role credentials in the operator's secret store.
2. Apply the SQL files under `supabase/migrations/` in filename order using the migration owner and `psql -v ON_ERROR_STOP=1`, or a linked Supabase CLI with migration history. On a v1.0.0 database apply only the later migrations. Use the direct endpoint or the session pooler with CA verification. Keep the `nsu` schema out of exposed Data API schemas.
3. Open a privileged `psql` session and provision distinct login roles. Supply their randomly generated passwords through `\password` or an equivalent operator interface.

```sql
CREATE ROLE nsu_api LOGIN NOINHERIT;
CREATE ROLE nsu_worker LOGIN NOINHERIT;
GRANT nsu_app TO nsu_api, nsu_worker;
GRANT nsu_dispatch TO nsu_worker;
\password nsu_api
\password nsu_worker
```

4. In Google Cloud create a Web OAuth client for Supabase sign-in. Record its secret in Supabase Authentication → Providers → Google. Its authorized redirect URI is `https://PROJECT_REF.supabase.co/auth/v1/callback`. Add the app's `https://APP_HOST/auth/callback` to Supabase Auth URL Configuration and set the site's base URL. Use dedicated OAuth clients for Gmail and Classroom.
5. Configure `NSU_ENVIRONMENT=production`, `NSU_SUPABASE_URL=https://PROJECT_REF.supabase.co`, `NSU_API_PUBLIC_URL=https://API_HOST`, `NSU_CORS_ORIGINS=["https://APP_HOST"]`, `NSU_OAUTH_RETURN_URL=https://APP_HOST/integrations/callback`, and `NSU_CREDENTIAL_KEYS`. Use `NSU_DATABASE_URL` for the API and `NSU_WORKER_DATABASE_URL` for the worker. Both require `sslmode=verify-full` and valid CA trust. Use unique, randomly generated Fernet keys.
6. Build the frontend with `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY`. Set `VITE_API_ORIGIN` only when the frontend and API use different origins.
7. Sign in with two authorized test identities, onboard both, and add a course as the first. Provide each user's current access token through the test process's secure environment, using `NSU_SMOKE_ACCESS_TOKEN` and `NSU_SMOKE_SECOND_TOKEN`. Run `PYTHONPATH=backend uv run --locked python -m scripts.provider_smoke supabase`. The smoke test checks distinct identities and a 404 on access to the other user's course. Run the local PostgreSQL suite to verify direct SQL RLS separately.

## 2. Canvas

The operator-configured base origin defaults to `https://northsouth.instructure.com`. An institutional administrator must approve a scoped Developer Key for multi-user access. Register `https://APP_HOST/integrations/callback` and configure `NSU_CANVAS_CLIENT_ID` and `NSU_CANVAS_CLIENT_SECRET`. Review the declared read permissions in `backend/app/integrations/oauth.py` against the deployed Canvas developer key and account defaults. Endpoints cover the self profile, courses with enrollment terms and sections, modules and module items, files, assignments with submissions, and announcements. The adapter follows same-origin Link pagination. Explicitly denied resources remain restricted and expired authorization prompts reconnection.

For developer testing only, configure an independently approved and permitted personal token belonging to the developer. Set `NSU_CANVAS_DEVELOPER_PAT=true`, `NSU_CANVAS_DEVELOPER_IDS` to the explicit application UUID allowlist, and `NSU_CANVAS_PAT` in the developer environment. Run the smoke command below in development. Remove the token and disable the path after testing. Students use authorized OAuth.

```sh
PYTHONPATH=backend uv run --locked python -m scripts.provider_smoke canvas-pat
PYTHONPATH=backend uv run --locked python -m scripts.provider_smoke canvas-oauth
```

Checkout evidence uses the public Instructure developer documentation for the Canvas APIs. [Courses](https://developerdocs.instructure.com/services/canvas/resources/courses) · [Modules](https://developerdocs.instructure.com/services/canvas/resources/modules) · [Files](https://developerdocs.instructure.com/services/canvas/resources/files) · [Assignments](https://developerdocs.instructure.com/services/canvas/resources/assignments) · [Announcements](https://developerdocs.instructure.com/services/canvas/resources/announcements) · [Users](https://developerdocs.instructure.com/services/canvas/resources/users) · [OAuth](https://developerdocs.instructure.com/services/canvas/basics/file.oauth) · [Pagination](https://developerdocs.instructure.com/services/canvas/basics/file.pagination)

## 3. Gmail and Google Classroom

Create two Web OAuth clients. Register `https://APP_HOST/integrations/callback` and obtain organizational and Google approval where required. Configure `NSU_GMAIL_CLIENT_ID`, `NSU_GMAIL_CLIENT_SECRET`, `NSU_CLASSROOM_CLIENT_ID` and `NSU_CLASSROOM_CLIENT_SECRET`. Configure approved Gmail label IDs in `NSU_GMAIL_LABEL_IDS`. Gmail's OAuth read scope applies to the mailbox because Google issues no per-label scope. Ingestion filters to the approved academic labels. Classroom uses scoped read-only courses, announcements, personal coursework and material scopes. Both use OIDC identity, PKCE and a verified account fingerprint.

Use Connected Accounts to grant permissions and sync. If the provider expires or revokes the grant, reconnect with the original account or purge its stored source data before changing identities. Recent jobs show the last error and retry status. Run the smoke commands with an owner access token in the operator environment after connecting.

```sh
PYTHONPATH=backend uv run --locked python -m scripts.provider_smoke gmail
PYTHONPATH=backend uv run --locked python -m scripts.provider_smoke classroom
```

## 4. Gemini

Set `NSU_AI_PROVIDER=gemini`, `NSU_GEMINI_API_KEY` and `NSU_GEMINI_MODEL` in the worker's secret configuration and enable the same capability settings in the API. The supported SDK sends schema-shaped requests with bounded timeout and worker retry. Each actor gets a configurable daily request cutoff. The fictional smoke command exercises all three schema contracts. Provider availability and usage vary by deployment. The current local evidence includes no live usage or cost results.

```sh
PYTHONPATH=backend uv run --locked python -m scripts.provider_smoke gemini
```

An approved privacy policy and real-user consent are required before sending real educational data. Removing consent stops pending work. User review still governs every generated candidate.

## 5. RDS3

Keep live RDS3 access disabled until an institution-approved connection exists. Local mock access uses the M04 snapshot envelope and loopback port. For permitted real exports, download the CSV or JSON templates in Utilities, preview the file, map its course code and term to an owned course, and confirm the preview. Stable external IDs make reruns idempotent. Conflicting dates or identities for a previously used ID require correction before the batch can commit. Imported data records its provenance. Corrections to attendance are student-reported.

```sh
PYTHONPATH=backend NSU_RDS3_MOCK_PORT=5301 uv run --locked python -m scripts.provider_smoke rds3-mock
```

Future approved adapters should implement `ApprovedRDS3` and add fixture coverage for authorized read scope, source IDs, cancellation and pagination. Use a separately reviewed driver. Never store portal passwords or automate security challenges.

## 6. Smoke evidence

Run `PYTHONPATH=backend uv run --locked python -m scripts.config_check api` and the matching `worker` command before starting services. The scope of a passed smoke check is the environment, consent and test accounts used in that check. Record provider, date, configured model when relevant, counts and sanitized error categories. Credentials and returned academic records belong in neither the report nor the transcript.
