# Database and ownership

PostgreSQL schema `nsu` is defined by versioned files under `supabase/migrations/`. The initial migration targets PostgreSQL 16 and can run on a Supabase database. Keep `nsu` out of Supabase's externally exposed Data API schema list.

```mermaid
erDiagram
    PROFILES ||--o{ TERMS : owns
    TERMS ||--o{ COURSES : groups
    PROFILES ||--o{ CONNECTIONS : authorizes
    CONNECTIONS ||--o| CREDENTIALS : encrypts
    CONNECTIONS ||--o{ COURSE_MAPPINGS : maps
    COURSES ||--o{ COURSE_MAPPINGS : associates
    COURSES ||--o{ POLICIES : versions
    COURSES ||--o{ ASSESSMENTS : contains
    ASSESSMENTS ||--o| RESULTS : has
    COURSES ||--o{ ATTENDANCE_SESSIONS : schedules
    COURSES ||--o{ ATTENDANCE_SUMMARIES : summarizes
    COURSES ||--o{ MESSAGES : groups
    COURSES ||--o{ MATERIALS : references
    MESSAGES ||--o{ CANDIDATES : suggests
    CANDIDATES |o--o| EVENTS : confirms
    EVENTS ||--o| NOTIFICATIONS : reminds
    PROFILES ||--o{ STUDY_PLANS : drafts
    STUDY_PLANS |o--o{ TASKS : includes
    TASKS ||--o| NOTIFICATIONS : reminds
    PROFILES ||--o{ HISTORY : records
    PROFILES ||--o{ HISTORY_OVERVIEWS : summarizes
    COURSES ||--o{ COURSE_GRADES : publishes
    PROFILES ||--o{ JOBS : queues
    PROFILES ||--o{ AUDIT : records
```

## Persistence details

- `profiles.owner_id` is the Supabase subject UUID. PostgreSQL-generated UUIDs identify owned records. Foreign keys to other owned rows pair the actor ID with the target ID. All tables enable and force RLS. The `nsu_app` policy compares every row's owner to `nsu.actor()` from a transaction-local setting. The app sets the actor from a verified bearer token, or from dispatcher routing for a leased worker job.
- The runtime API login has only `nsu_app`. The worker login can also switch to `nsu_dispatch`. Its dispatch policy grants narrowly enumerated queue-routing and scheduling columns. Only the subsequent user-scoped transaction can read a payload or provider grant. The API and worker must not connect as the migration owner or a bypass-RLS role.
- `connections` has a unique provider per student and a generation UUID for fencing. Stored external access and refresh tokens live in a separate encrypted `credentials` row. A one-way provider-account fingerprint prevents a different reconnect grant from writing into an existing cache. OAuth state is hashed, time-limited, bound to the student and consumed once.
- Indexed record families carry canonical course references, creation and update timestamps, source mode, connection, original ID, permitted UI URL and a Dhaka day when relevant. Typed JSONB stores provider-specific payloads. Provider upserts use the unique owner, connection and source key. Assessments, assessment results, policies, attendance, candidates, tasks, calendar and notification targets have typed cross-record references where required.
- `course_mappings` preserves separate provider IDs with term and section. Only the confirmation route reassigns a mapping to another canonical course. `policies` retains monotonically numbered drafts and confirmed versions. A partial unique index enforces a single current policy per course.
- `attendance_sessions.correction` stores the student's corrected interpretation of an imported session while retaining its original payload. RDS3 mock aggregates live in `attendance_summaries`. Imported final history, term/CGPA snapshots and available Canvas final grade rows have distinct tables and provenance.
- `study_plans` has at most one active plan per actor. Tasks live separately from the proposal and carry the accepted plan ID. A reminder has an owned event or task FK and a stable reminder key. Reconciliation updates schedule and title when the source changes. Linked deletions cascade.
- `jobs` tracks availability, lease token/expiry, attempts, operation kind and safe result IDs. Its partial index prevents multiple live jobs for one dedupe key. Terminal jobs clear their payload. Audit rows contain action codes, owned UUIDs and timestamps.

## Removal and retention

Disconnection deletes the encrypted grant and pending source jobs, and fences in-flight work. PostgreSQL preserves cache with stale indicators until optional source removal. Purge deletes that connection's imported and synchronized payloads, dependent candidates, events and reminders. User-authored canonical courses and academic work stay in the student's workspace. Deleting the workspace cascades through all owned data. Supabase identity deletion and backup retention follow the hosting operator's lifecycle. The course team still needs to agree on production retention and deletion periods.

## Migration and test targets

Apply SQL as a migration owner, then create the runtime roles according to the [deployment guide](../README.md). The PostgreSQL test suite provisions a disposable database, applies the actual SQL migration and exercises API isolation, direct SQL reads, writes and deletes under a second actor, and restricted dispatch columns. CI is configured to fail if the PostgreSQL test DSN is absent.

## v2 migrations and imports

`20260902000000_oauth_claim.sql` adds a single-use claim flag. The callback first claims the state, exchanges the external authorization without a long database write lock, then consumes the still-valid claim while committing the connection. Starting a new grant or disconnecting can invalidate an in-flight exchange. Apply this additive migration when upgrading v1.0.0.

RDS3 preview parses up to 700 authorized records and resolves source course and semester pairs to explicit canonical mappings. Preview does not write. The existing bulk import route validates again, locks the owned connection and rejects reuse of a stable external ID with a different canonical course or date. Reimports matching an existing identity update the authorized source payload while preserving separate attendance corrections.
