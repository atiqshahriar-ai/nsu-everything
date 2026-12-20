# React and TypeScript handoff

The server contract is [OpenAPI 3.1](../contracts/openapi.json). Generate TypeScript types from that file and bind requests to `/api/v1`. Swagger at `/docs` and machine-readable `/openapi.json` run on the API origin. Read `/health` for process health and `/ready` for database readiness.

## Sign-in and onboarding

1. Start Google sign-in with Supabase Auth and let the Supabase client manage application session refresh.
2. Add `Authorization: Bearer <Supabase access token>` to every private call. Fetch `GET /me`. On `409 onboarding_required`, collect a display name and send `PUT /me` with `{"display_name":"Fictional Student"}`. A valid token determines the actor.
3. Read `GET /settings`. Present the institution-approved AI policy, then update the full preferences document with `PUT /settings`. AI language should explain academic data processing and allow withdrawal. Preferences include `timezone`, `ai_consent` and notification settings.
4. For each provider, read `GET /connections`. When the student selects Connect, send `POST /connections/{provider}/oauth/start`. Direct the browser to the returned `authorization_url`. At the configured application callback route, remove code and state from the visible URL after reading them. Send them in the JSON body of `POST /connections/{provider}/oauth/callback` using the current Supabase session. The callback rebinds the transaction to the original user and consumes the state once.
5. Request a refresh with `POST /connections/{provider}/refresh` and poll the job. Use `PUT /connections/{provider}/schedule` with `interval_minutes` or `null` to set or pause scheduled sync. Support revocation from the account and connection pages. `DELETE /connections/{provider}?purge=true` removes stored source records, credentials and associated derivatives. `DELETE /me` deletes the backend workspace.

Synthetic demo tokens are `demo-alice` and `demo-bob`, enabled only by the local demo configuration. Supabase application tokens and external provider tokens are separate credentials. The browser needs the Supabase project URL and publishable key for Auth. Provider client secrets, private database credentials, Supabase service keys and provider grants are server secrets.

## Pages and operations

| Page | Endpoints and behavior |
|---|---|
| Account and integrations | `GET/PUT/DELETE /me`, `GET/PUT /settings`, connection list/start/callback/refresh/schedule/delete, `GET /sync/jobs` and job detail. Treat each provider's status independently. |
| Dashboard | `GET /dashboard?term_id=<id>&item_limit=20`, `GET /terms`. If `term=null`, show term selection and permit term creation. The dashboard selects a dated term automatically only when its date is unambiguous. |
| Inbox | `GET /inbox` with `course_id`, `start`, `end`, `provider`, `category` or `priority`. `GET /inbox/{message_id}` loads original content, latest candidate and analysis warning. Request `POST /inbox/{id}/analysis`, then `GET /inbox/candidates/{id}` and `POST /inbox/candidates/{id}/review`. Associate a message via `PUT /inbox/{id}/course` when its course is otherwise unassigned. |
| Course workspace | `GET /courses?term_id=<id>`, `GET /courses/{id}`, `GET /courses/{id}/workspace`. Workspace assessment results link via `assessment_id`. Display restrictions, source links, section, source term and mapping confirmation. Confirm a mapping via `PUT /courses/mappings/{mapping_id}/confirm` with `course_id` and `confirmed:true`. |
| Outlines and policies | `POST /policies/outline/text` with course and text, or `POST /policies/outline/upload` with multipart `course_id` and `file`. Review results with `GET /policies/{id}` and `POST /policies/{id}/review`. Use `POST /policies` for a manual draft. `GET /policies?course_id=<id>` lists previous versions. An unsupported or unresolved policy returns errors on confirmation. |
| Attendance | `GET /attendance/{course_id}`, `POST /attendance/{course_id}/sessions`, `PUT /attendance/sessions/{id}`. Show the known eligible denominator. Display aggregate mock rows independently of session-derived metrics. Use `POST /connections/rds3/imports` for authorized structured imports. |
| Grades | `GET /grades/{course_id}` and `POST /grades/{course_id}/simulations`. `POST /courses/{id}/assessments` creates a manual assessment. `PUT /grades/assessments/{id}/category` records a student-confirmed category. `PUT /grades/assessments/{id}/result` records a result for a manual assessment. |
| Calendar | `GET /calendar?start=YYYY-MM-DD&end=YYYY-MM-DD`, optionally with `course_id`. Use `GET/PUT/DELETE /calendar/{id}` or `POST /calendar`. Use candidate review for AI events. Render day-only events in an untimed section. |
| Planner and progress | `GET /study-plans`, `GET /study-plans/{id}`, `POST /study-plans/generate`, `POST /study-plans` for a manual draft, `POST /study-plans/{id}/review`. Manage `/tasks` and use `GET /study-plans/{id}/progress`. Show counts and minutes as student-reported activity. |
| Analytics | `GET /analytics/history` returns published course outcomes, available imported overviews and course history with separated provenance. `POST /analytics/history` adds a student-reported result. `POST /analytics/gpa-scenarios` takes confirmed rule declarations and proposed attempts. |
| Notifications | `GET /notifications?unread=true` and `PATCH /notifications/{id}` with `{"read":true}`. Use each item's `target_type` and `target_id` for the underlying calendar event or task. Show in-app reminders once their delivery time is reached. |

## Request and response shapes

The examples use fictional IDs. Dates follow ISO 8601, and date-times include an offset. Decimal math responses serialize precise numbers as strings. Use decimal-aware formatting rather than JavaScript floats for marks and thresholds.

```http
POST /api/v1/inbox/ab121234-2a36-45b2-88ec-480b92844abe/analysis
Authorization: Bearer <access-token>
```

```json
{
  "job_id": "8d4648a7-e848-43fd-af9d-a20a9efbfcf4",
  "state": "queued",
  "status_url": "/api/v1/sync/jobs/8d4648a7-e848-43fd-af9d-a20a9efbfcf4"
}
```

Poll `status_url` with the same authorization, starting around two seconds and backing off on continued queueing. `queued` may include a retry `error_code` and future `available_at`. A running job carries an attempt count. Stop on `succeeded`, `failed` or `cancelled`. Result keys include `candidate_id`, `policy_id`, `plan_id`, or sync course and record counts. Cancel polling when leaving a screen and show the stored job on return. On 429 use `Retry-After` if present.

```json
{
  "action": "confirm",
  "create_event": true,
  "allow_distinct_duplicate": false
}
```

Use the candidate's `suggestion.evidence`, `uncertainty`, `conflicts` and `potential_duplicates` to render review controls. A candidate can be edited, rejected, confirmed as inbox metadata, or confirmed with event creation. An event with unresolved uncertainty needs a correction. Use `allow_distinct_duplicate:true` only after an explicit student decision to preserve both entries.

```json
{
  "course_id": null,
  "event": {
    "title": "Fictional presentation",
    "kind": "personal",
    "day": "2027-01-15",
    "starts_at": null,
    "ends_at": null
  }
}
```

A successful calendar response returns the server UUID, typed event data, provenance and arrays of conflict and possible duplicate IDs. For general list results the response shape is `{items, limit, offset, next_offset}`. Pass back `next_offset` until null. Nested course-workspace sections share the pagination parameters in the request. Reload the page after an edit when sort keys change.

## Status and error behavior

Every failed business request returns `{"code":"...","message":"..."}`. Branch on stable `code`, and treat message text as display fallback.

| HTTP | Codes and user action |
|---|---|
| 400 | `invalid_oauth_state` means restart the provider grant in the signed-in session. |
| 401 | `authentication_required` or `invalid_token` means obtain a current Supabase session. |
| 403 | `ai_consent_required` needs a preferences update. `provider_scope_incomplete` requires a fresh grant. `developer_access_unavailable` describes restricted local test access. |
| 404 | `record_not_found` covers an absent or inaccessible owned record. |
| 409 | `onboarding_required`, `active_plan_exists`, `potential_duplicate_event`, `source_record_read_only`, `provider_account_mismatch`, `sync_connection_unavailable`, `outline_superseded` and `record_conflict` require state-appropriate action. |
| 413 / 415 | `request_too_large`, `outline_too_large` or `unsupported_outline_type` require smaller text, a permitted PDF or a UTF-8 text file. |
| 422 | `invalid_request`, `policy_invalid`, `invalid_simulation_score`, `event_requires_clarification` and `plan_exceeds_availability` require input correction. The policy detail contains `issues`. |
| 429 / 503 | `ai_daily_limit`, `provider_rate_limit`, `ai_unavailable`, `database_unavailable` or `provider_oauth_unconfigured` indicate quota or dependency recovery. Keep cached and manual workflows reachable. |

Use plain text for academic messages, extracted text, model summaries and provider error handling. Treat rendered source URLs as links into an authenticated provider and use safe new-tab attributes. Display `provenance.source`, `provider`, `last_sync_at` and `stale` badges when present. Add known official, draft, confirmed, estimated, hypothetical and student-reported distinctions alongside values. Preserve date-only Dhaka dates even if timestamps are shown in UTC. Format timed values using the student's timezone preference.

The UI should avoid duplicating grade, attendance, GPA, reminder timing and plan-fit logic. Present unavailable status and its cause, plus required corrective input. Preserve completed work if a connector fails or a proposal is discarded. Mobile layout and interactive browser acceptance are part of the frontend milestone.

## v2 implementation

The React app is now in `frontend/`. Route paths are in `src/main.tsx`, the signed-in shell is in `src/app/`, generated types are in `src/lib/schema.d.ts`, and feature pages are in `src/features/`. See the [deployment guide](DEPLOYMENT.md) for public Vite variables and native process commands.

Supabase sign-in returns through `/auth/callback`. Individual external OAuth grants use `/integrations/callback`. The frontend correlates external state in the current browser session and removes the callback query before completion. Public `GET /api/v1/capabilities` drives demo sign-in and configured connection controls. `GET /inbox?q=...` performs literal owner-scoped search. Attendance what-if results are exposed by `POST /attendance/{course_id}/simulations`. RDS3 preview uses `POST /connections/rds3/import-previews` and its server-normalized payload feeds the original commit operation after explicit course/term verification.
