# Requirements traceability

Baseline is the Group 01 updated SRS v1.0 and the companion UML. The SRS marks the prototype targets and institutional access dependencies as proposed. The implementation follows the UML review and confirmation sequences, user-scoped synchronization and domain boundaries. Paths below are relative to the Git repository.

| SRS requirement | Implementation and API | Automated verification |
|---|---|---|
| FR-01.01 | `auth/tokens.py`, `api/accounts.py` for `/me`, Supabase JWKS and profile onboarding | `test_auth.py`, `test_security_and_two_user_rls` |
| FR-01.02, FR-01.05 | `integrations/oauth.py`, `integrations/service.py` for `/connections`, start/callback, disconnect | `test_oauth_lease_recovery_rate_limit_and_cache` |
| FR-01.03, FR-01.04, FR-01.06 | `integrations/sync.py`, `jobs/queue.py`, `jobs/worker.py` for manual/scheduled sync and `/sync/jobs` | Gmail, Canvas and Classroom pagination fixtures and leased recovery, cached error and RDS3 dedupe tests |
| FR-02.01–FR-02.03 | `api/productivity.py` for `/dashboard`, `/terms`, source links and selected term | Dashboard performance fixture and worker-failure dashboard test |
| FR-03.01 | `integrations/gmail.py`, `api/productivity.py` for `/inbox` and source detail/filters | Gmail fixture and cached inbox assertions |
| FR-03.02, FR-03.03 | `ai/provider.py`, `ai/workflows.py` for message analysis and candidate review | `test_ai.py`, `test_ai_inbox_outline_calendar_and_grades` |
| FR-03.04–FR-03.06 | `ai/workflows.py`, `calendar/service.py` for grounded extraction, uncertainties, conflict scanning and analysis-error state | Annotated ambiguity/date change, SDK schema/tool isolation and candidate state tests |
| FR-04.01–FR-04.04 | `integrations/{gmail,classroom,canvas,sync}.py`, `api/academic.py` for course workspace, source mapping confirmation and access metadata | Classroom material/result and Canvas restricted-file fixture coverage |
| FR-05.01–FR-05.03 | `api/academic.py`, `ai/workflows.py`, `academic/calculations.py` for outline text/PDF, evidence and validation | PDF extraction, upload rejection, and policy validity tests |
| FR-05.04–FR-05.06 | `academic/service.py` for versioned drafts, review, current policy gate, manual fallback | Current outline revision disables old calculation, and the API rejects invalid policy confirmation |
| FR-06.01–FR-06.04 | `academic/calculations.py`, `academic/service.py` for session records, known denominator, and confirmed equal weighting | 5/24 reference case, unknown/upcoming states, imported and corrected sessions |
| FR-07.01–FR-07.04 | `academic/calculations.py`, `academic/service.py` for deterministic weighted and best-N ranges, explicit unavailable and actual zeros | Unit grade calculation vectors and policy review end-to-end test |
| FR-07.05–FR-07.06 | `api/academic.py`, `academic/calculations.py` for hypothetical simulations and separate provider-published grade | Calculation simulations, invalid policy and Canvas published-grade fixture |
| FR-08.01–FR-08.04 | `calendar/service.py`, `api/productivity.py`, `integrations/sync.py` for calendar CRUD, range filters, source dedupe, timestamps and candidate review | Date-only candidate and Classroom deadline, controlled calendar scope tests |
| FR-09.01–FR-09.03 | `planner/service.py`, `ai/workflows.py` for verified course topics, available days and time budgets, draft constraints | Planner workflow generation and supported duration checks |
| FR-09.04–FR-09.05 | `api/productivity.py`, `planner/service.py` for manual tasks and plans, acceptance, replacement guard and regeneration | Active-plan protection, plan generation and task review test |
| FR-10.01–FR-10.04 | `api/productivity.py`, `planner/service.py` for filtered task states, completion, overdue and study activity metrics | Completion and progress counts exercised in PostgreSQL test |
| FR-11.01–FR-11.04 | `api/academic.py`, `academic/calculations.py` for authorized history/summary import, available official Canvas grades, rules-gated scenarios | GPA retake vectors and PostgreSQL history/import tests |
| FR-12.01–FR-12.04 | `notifications/service.py`, `api/productivity.py` for preference and timing rules, persistent in-app reminders, read state and recomputation | Read/unread, completed-task reminder removal, FK-backed data removal |
| FR-12.05 | Push delivery is deferred to a later milestone | In-app path exercised locally |

Implementation paths are relative to `backend/app/`. Automated cases are under `backend/tests/`.

| Quality requirement | Acceptance evidence and remaining scope |
|---|---|
| NFR-P01 | Ten local API trials seed five courses and 100 upcoming items. Measure the cached response against three seconds. React render, network and device acceptance remain frontend work. |
| NFR-P02 | Local sync request is timed at the API with a two-second limit. AI follows the same queue acknowledgement path, and acceptance executes the three AI workflows. Multi-user and hosted load targets remain deployment measurements. |
| NFR-P03 | Local API attendance recalculation with 100+ records runs under one second. Fixed grade vectors exercise Decimal logic. |
| NFR-P04 | Provider and Gemini timeouts, request and response limits, pagination limits, provider retry hints and bounded queue attempts. Rate-limit retry and stale-cache evidence are automated. |
| NFR-SA01 | Candidate and policy review gates, confirmed event classification and source distinctions exercised end to end. |
| NFR-SA02 | Invalid, incomplete or superseded policy paths are tested, including actual-zero and supported best-N vectors. |
| NFR-SA03 | Connectors use read endpoints and authorization management. Deterministic simulations avoid source mutation. |
| NFR-SE01 | Supabase verification tests cover signature, issuer, audience, expiry and authenticated role. Direct PostgreSQL and API tests cover two actors and restricted dispatcher permissions. |
| NFR-SE02 | Server-only encrypted grants, no token in responses, production HTTPS configuration and explicit origins. Hosted TLS, backup and ingress verification require a deployment. |
| NFR-SE03 | Provider-scoped queries and tokens, state/PKCE, Canvas origin checks and RDS3 loopback only. Live provider approval remains pending. |
| NFR-SE04 | Explicit consent before real AI processing, minimized inputs, schema and evidence validation, PDF/text size and media constraints. Institutional processing approval remains pending. |
| NFR-SE05 | Disconnection, revocation attempt, purge and dependent-row removal tested. Institutional retention and backup periods remain open. |
| NFR-Q01 | Mobile UI and viewport acceptance are deferred to the React milestone. Backend error and recovery contracts are documented. |
| NFR-Q02 | Cached records and dashboard survive a Gmail provider failure. Repeated mock sync and authorized imports avoid duplicates. |
| NFR-Q03 | Automated deterministic cases cover reference attendance marks, actual zero, pending, missing, best-N, unsupported rules and simulations. |
| NFR-Q04 | Module boundaries, version-controlled migration, generated API contract, lockfile and setup/handoff documents. |
| NFR-Q05 | A GitHub Actions workflow configures lint, format, OpenAPI drift and real PostgreSQL tests. Local commands provide the acceptance evidence while GitHub is unavailable. |
| NFR-Q06 | Synthetic annotated cases cover ordinary academic notices, date changes, ambiguous dates, outline extraction and unsupported policy. Real Gemini accuracy and university data-processing targets are pending. |
| BR-01–BR-05 and OR-01–OR-03 | Ownership and provenance constraints, synchronization/import/manual fallback, canonical mapping confirmation, deterministic confirmed policies, Unicode seed content, stable IDs, and Dhaka display. See the [database](DATABASE.md) and [integration status](INTEGRATION_STATUS.md). |

## v2 full-stack mapping

| SRS domains | React surface and Playwright evidence |
|---|---|
| FR-01 and FR-02 | Session onboarding, academic term selection, provider sync failure/recovery, sign-out and two-user separation |
| FR-03 and FR-08 | Literal inbox search, evidence review and confirmed date-only event; calendar views, manual creation, edit and delete |
| FR-04 and FR-05 | Course tabs, restricted source materials, uploaded outline, evidence, confirmation and version selection |
| FR-06 and FR-07 | Attendance denominator and estimated loss, verified policy, distinct actual zero and simulated scores, attendance what-if |
| FR-09 and FR-10 | Available study time, generation, acceptance, completion and measurable progress |
| FR-11 and FR-12 | Authorized import mapping, academic history and server-defined scenario rules, reminder delivery/read state |
| NFR-Q01 | Chromium overflow assertions at 390×844 and 360×800, with screenshots. Desktop evidence at 1440×900. |
| NFR-SE01 | PostgreSQL suite plus fresh-browser checks for separate demo identities and inaccessible owned records |
