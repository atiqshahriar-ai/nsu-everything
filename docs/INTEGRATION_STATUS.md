# Integration status

Baseline documents reviewed include the Group 01 SRS and UML PDFs, attached M04 bundle and `INTEGRATION.md`. The main repository was created independently. The RDS3 bundle restored at commit `fa87deea170a1083feadfcd0842f684e896ce217`. Its standard-library `consumer.py` is carried with formatting-only changes under `backend/app/integrations/rds3/`. The original connector and browser labs remain in the separate restored checkout.

| Service | Implemented | Local evidence | Live evidence and dependency |
|---|---|---|---|
| Supabase Auth | Google sign-in via Supabase, bearer verification using JWKS or configured legacy HS256, profile onboarding | Signed JWT claim/signature tests, demo bearer flows, actual PostgreSQL RLS | A provisioned Supabase project and configured Google provider are required for live validation. |
| Gmail | Read-only OAuth, configured academic label allowlist, body/metadata, source links, list pagination, history cursor with full refresh fallback, rate limits and revocation | Synthetic HTTP responses test pagination, filtered ingestion, state and PKCE, cache on rate limit, reconnect fencing and job recovery | Institution/user consent and Google verification for restricted Gmail scope are required. Configure the account's academic label IDs before connection. Bootstrap caps each user sync at 250 labeled messages. |
| Google Classroom | Read-only OAuth, separate grant, courses, coursework, published material metadata, announcements and student-visible submissions/results | Synthetic HTTP responses cover course pagination, date-only deadlines, scoped submissions and actual zero | Approved institutional authorization and an authorized student account are required. Classroom does not expose a reliable academic term. Associate the course with the verified term. |
| Canvas | Approved developer-key OAuth at a configured HTTPS origin, paginated courses/enrollment terms, modules, files, announcements, assignments and exposed grades. Limited developer PAT path for operator-allowlisted application users. | Synthetic HTTP responses cover pagination and origin protection, date conversion, term identity, restricted file access and returned final grades | Confirm approved APIs and scoped developer key with the institution. Live Canvas OAuth and PAT were untested here. Student enrollment and endpoint restrictions determine completeness. Canvas grant removal may require revocation in Canvas. |
| RDS3 | Reused M04 snapshot envelope reader for a local mock, authorized bulk attendance, history and GPA/CGPA snapshot import, manual correction, and a protocol for future approved access | Bundle verified and restored separately. The worker exercised loopback sync twice against a fictional v1 snapshot. PostgreSQL handled import idempotency and correction. | Approved live access remains unavailable. Snapshot totals are mock aggregates. Imported data is labelled as authorized import and individual corrections are labelled as student-reported. |
| Gemini | Official Google Gen AI SDK adapter, consent, prompt versions, schema validation, usage controls and bounded job retries | Local SDK-call test asserts schema and disabled tools. Synthetic workflows exercise inbox, outline and study plan drafts with local review. | A real Gemini key, organizational processing permission and an annotated live accuracy/cost evaluation are required. Do not use university records for the demo. |

## OAuth setup

Register the exact configured `NSU_OAUTH_RETURN_URL` for each provider. The frontend uses its Supabase session to call the API start and completion endpoints. The server verifies one-time state for the same student and checks the returned account identity before accepting a grant.

- Gmail uses `gmail.readonly` and OIDC identity. Label IDs scope ingestion to explicitly approved academic messages. OAuth authorizes the Gmail read scope because Google does not issue per-label tokens.
- Classroom uses `courses.readonly`, `announcements.readonly`, `coursework.me.readonly` and `courseworkmaterials.readonly`, plus OIDC identity. Google uses PKCE S256. Use independent Google OAuth clients for Gmail and Classroom so granting or revoking a scope affects the intended integration.
- Canvas uses a confidential developer key with an explicit read-only endpoint allowlist. Confirm each configured scope with Canvas administration. The state-protected code exchange uses the server-only secret. The standard Canvas flow used here does not require unsupported PKCE behavior.
- The developer Canvas PAT path uses an operator-configured PAT and explicit application-user allowlist. It is disabled in production. The API has no client PAT upload route.
- Provider authorization and Supabase sign-in are separate. Keep Supabase's Google sign-in client separate from the external provider clients and use the actual provider consoles to add approved redirect destinations.

## SRS feasibility items

TBD-01 and TBD-02 require live institutional Canvas, Gmail and Classroom access. TBD-03 uses the implemented assisted import fallback while approved RDS3 connectivity is unresolved. TBD-04 requires faculty rules and real permitted samples for anything beyond supported deterministic rules. TBD-05 requires approved Gemini processing and live accuracy and cost acceptance criteria. TBD-06 requires hosting approval and load tests beyond the local prototype. TBD-07 requires documented retention periods and backup handling.

## v2 release evidence

| Provider | Evidence status | Remaining dependency |
|---|---|---|
| Canvas | MOCK_VERIFIED | Institution approves a scoped developer key. Owner may use an individually permitted developer PAT. Live credentials were unavailable. |
| Gmail | MOCK_VERIFIED | Approved labels, OAuth test users and institutional/Google authorization. |
| Classroom | MOCK_VERIFIED | Approved OAuth test users with course permissions. |
| RDS3 | MOCK_VERIFIED | Assisted import and loopback work. Institution-approved live access is blocked. |
| Supabase Auth | MOCK_VERIFIED | Local signed-JWT/JWKS and PostgreSQL tests passed. Owner must configure a project and two authorized test identities for hosted sign-in. |
| Gemini | MOCK_VERIFIED | Schema-adapter fixtures and all synthetic workflows passed. Owner and institution must approve use and supply a server key before a fictional live smoke. |

The redacted commands in `scripts/provider_smoke.py` emit the evidence levels `LIVE_VERIFIED`, `MOCK_VERIFIED`, `IMPLEMENTED_NOT_VERIFIED` and `BLOCKED`. Use `NOT_IMPLEMENTED` for absent provider pathways. The current cloud session has no approved live secret configuration. The Canvas documentation pages were reachable and the adapter fixture tests cover self identity, module items, pagination, permissions and rate limiting. [Live Setup Guide](LIVE_SETUP_GUIDE.md)
