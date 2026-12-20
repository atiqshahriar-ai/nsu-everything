# Architecture

NSU Everything is a modular monolith. FastAPI serves the typed REST interface. A separate worker imports the same modules and handles durable provider and AI jobs. Both connect directly to the same PostgreSQL schema using their respective login roles.

```mermaid
flowchart LR
    Client[Future React client] --> Auth[Supabase Auth · Google sign-in]
    Client --> API[FastAPI v1]
    API --> Store[User-scoped repositories]
    Store --> PostgreSQL
    API --> Academic[Deterministic academic services]
    API --> ProviderAuth[Provider authorization]
    ProviderAuth --> Google[Google Gmail and Classroom]
    ProviderAuth --> Canvas[Approved Canvas origin]
    PostgreSQL --> Dispatch[Worker dispatcher]
    Dispatch --> Worker[Worker with leased user scope]
    Worker --> Google
    Worker --> Canvas
    Worker --> Mock[Loopback RDS3 mock]
    Worker --> Gemini[Gemini or local synthetic AI]
    Worker --> Store
```

| Package | Responsibility |
|---|---|
| `app.auth` | Supabase JWT verification with bounded JWKS fetching and signing-key validation. |
| `app.api` | Route-specific validation, status and error envelopes, paging and OpenAPI. |
| `app.database` | Scoped transactions, parameterized persistence, shared projection and provenance. |
| `app.integrations` | Read-only connectors, provider consent, encrypted grants, normalized source writes and source recovery. |
| `app.academic` | Policy lifecycle, grade/attendance/GPA rules, source versus estimated outputs. |
| `app.ai` | Prompt versions, minimized input, structured Gemini output, synthetic provider, evidence and review. |
| `app.calendar`, `app.planner`, `app.notifications` | Event and conflict management, draft and active plans, student-reported tasks, durable in-app reminders. |
| `app.jobs` | Queue insertion and duplicate suppression, schedule scanning, leased dispatch, bounded retries and claim recovery. |

## Request and worker lifecycle

1. FastAPI verifies the bearer token against the trusted issuer. It takes the UUID subject from its signed claim. A private database transaction sets that UUID locally with the `nsu_app` role. Application queries include the same ownership scope. An owner-filtered lookup returning no row produces 404.
2. Sync and AI endpoints enqueue a typed operation and return HTTP 202 with the job ID. The dedupe index permits one queued or running job for an operation key per student. The poll response excludes internal parameters such as uploaded content and provider credentials.
3. The worker scans due connections and claims jobs using `FOR UPDATE SKIP LOCKED`. Claims expire after five minutes. The worker retries eligible failures using exponential delay and a bounded provider retry hint, up to four processing attempts. An abandoned claim is available for recovery after expiry.
4. The worker uses a fresh user transaction to load inputs. Provider and AI calls run outside data transactions. Refresh grants are encrypted and fenced to the current connection generation. Source upserts, ingestion reminders and final leased job completion share a transaction.
5. Changed credentials, disconnected accounts and expired leases fence writes. A source failure affects its connection status and keeps cached views usable. A terminal job clears its input payload.
6. An AI operation checks consent before a real Gemini call and checks it again at persistence. Evidence is verified against minimized text. The student must confirm a candidate or policy separately. No connector or AI service modifies upstream records.

## Academic semantics

- A canonical course starts separate for every source mapping. A student can explicitly associate an external mapping with another course. Provider term and section labels remain in the mapping and are available in the workspace.
- An undated provider course stays in a provider-specific unassigned term. The dashboard auto-selects a term only when exactly one dated term covers the Dhaka date.
- Attendance percentage is attended divided by eligible attended plus missed records. Unknown and upcoming sessions remain separate. An elapsed session still marked upcoming contributes to unknown metrics. Mock RDS3 aggregate counts remain separate from session metrics. An equal-weight loss uses `missed × marks / planned` and labels incomplete inputs.
- Each supported assessment category has a declared slot count. Ordinary weighting distributes weights equally across the slots in a category. Best-N distributes the category weight across the retained N normalized scores. Pending scores and as-yet-unrecorded slots can raise the attainable ceiling. An actual zero counts as a known result. An estimate uses the active confirmed version and preserves published grades separately.
- Calculations use Decimal with half-up display rounding to hundredths. Grade thresholds and target feasibility use the displayed hundredth. Attendance mark loss retains the Decimal quotient. Policy and future inputs outside the supported range return a typed unavailable state or validation error.
- Calendar date-only entries keep their date. Time-based conflict detection uses aware instants and identifies likely duplicates separately. In-app reminder scheduling uses 09:00 in Dhaka for date-only items, then applies the student's lead time. The event itself remains date-only.
- Task states record study activity reported by the student. Plan acceptance preserves an existing active plan unless replacement is explicitly authorized. Completion suppresses the pending task reminder.
- GPA/CGPA scenarios require explicit credit, grade-point, retake and completeness confirmation. Supported retake modes count all attempts or keep the latest attempt. Published grades, imported history and simulated output retain distinct provenance.

## Operational boundaries

Canvas origin and external Google clients are operator-controlled configuration. The API accepts no student-provided fetch URL. Canvas pagination stays on the configured origin. The RDS3 reader accepts only a local port and connects to `127.0.0.1`. A prototype job is limited by request timeouts, a page and request budget, payload caps and lease lifetime. Use an edge request limiter and separate API and worker processes for hosting.

Privacy-sensitive production operations include Supabase Auth configuration, consent wording, Gemini processing approval, secret rotation, backup retention and provider quotas. See [integration status](INTEGRATION_STATUS.md) for local evidence and institutional dependencies.

## React workspace

Vite builds a React and TypeScript SPA. React Router owns navigation and two separate OAuth callback routes. The frontend loads capability flags, then restores either a Supabase PKCE session or an explicitly selected demo identity. OpenAPI-generated types drive openapi-fetch requests and TanStack Query caches. Authentication changes discard private cached queries. Long-running jobs use abortable polling with bounded retries and keep results in the backend job list.

The responsive shell switches from a persistent sidebar to mobile bottom navigation and an expandable drawer. Functional CSS variables carry the amended terracotta, sage, dusk and sandstone visual specification. The interface links providers to their authenticated file views. Uploading a PDF for outline analysis is distinct from previewing an external file.

Vite proxies the API for local work. Compose serves the production SPA through nginx with same-origin API forwarding. The browser acceptance harness runs a fresh database, real API and worker processes, a production frontend bundle and a fictional loopback provider that can simulate an outage.
