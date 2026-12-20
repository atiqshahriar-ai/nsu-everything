-- Run as the migration owner. Runtime logins are provisioned separately.
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'nsu_app') THEN CREATE ROLE nsu_app NOLOGIN; END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'nsu_dispatch') THEN CREATE ROLE nsu_dispatch NOLOGIN; END IF;
END $$;
CREATE SCHEMA nsu;
REVOKE ALL ON SCHEMA nsu FROM PUBLIC;
GRANT USAGE ON SCHEMA nsu TO nsu_app, nsu_dispatch;

CREATE FUNCTION nsu.actor() RETURNS uuid LANGUAGE sql STABLE
SET search_path = pg_catalog AS $$
  SELECT nullif(current_setting('nsu.actor', true), '')::uuid
$$;

CREATE TABLE nsu.profiles (
  owner_id uuid PRIMARY KEY,
  display_name text NOT NULL,
  settings jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE nsu.connections (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL REFERENCES nsu.profiles ON DELETE CASCADE,
  provider text NOT NULL CHECK (provider IN ('gmail','classroom','canvas','rds3')),
  mode text NOT NULL CHECK (mode IN ('live','mock','developer','import')),
  state text NOT NULL CHECK (state IN ('connected','expired','blocked','syncing','failed','disconnected')),
  account_fingerprint text,
  generation uuid NOT NULL DEFAULT gen_random_uuid(),
  next_sync_at timestamptz,
  interval_minutes integer CHECK (interval_minutes BETWEEN 15 AND 10080),
  last_success timestamptz,
  error_code text,
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE(owner_id, id), UNIQUE(owner_id, provider)
);
CREATE INDEX connections_due ON nsu.connections(next_sync_at) WHERE next_sync_at IS NOT NULL;
CREATE TABLE nsu.credentials (
  owner_id uuid NOT NULL,
  connection_id uuid PRIMARY KEY,
  ciphertext bytea NOT NULL,
  FOREIGN KEY(owner_id, connection_id) REFERENCES nsu.connections(owner_id,id) ON DELETE CASCADE
);
CREATE TABLE nsu.oauth_states (
  owner_id uuid NOT NULL REFERENCES nsu.profiles ON DELETE CASCADE,
  digest text PRIMARY KEY,
  provider text NOT NULL,
  verifier text NOT NULL,
  expires_at timestamptz NOT NULL
);

CREATE TABLE nsu.terms (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL REFERENCES nsu.profiles ON DELETE CASCADE,
  label text NOT NULL,
  starts_on date,
  ends_on date,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (starts_on IS NULL OR ends_on IS NULL OR starts_on <= ends_on),
  UNIQUE(owner_id, id), UNIQUE(owner_id, label)
);
CREATE TABLE nsu.courses (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL REFERENCES nsu.profiles ON DELETE CASCADE,
  term_id uuid NOT NULL,
  code text NOT NULL,
  title text NOT NULL,
  section text,
  topics jsonb NOT NULL DEFAULT '[]',
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE(owner_id, id),
  FOREIGN KEY(owner_id, term_id) REFERENCES nsu.terms(owner_id,id) ON DELETE CASCADE
);
CREATE INDEX courses_term ON nsu.courses(owner_id,term_id);
CREATE TABLE nsu.course_mappings (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL,
  connection_id uuid NOT NULL,
  source_id text NOT NULL,
  source_term text,
  source_section text,
  course_id uuid NOT NULL,
  mapping_confirmed boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE(owner_id, connection_id, source_id),
  FOREIGN KEY(owner_id, connection_id) REFERENCES nsu.connections(owner_id,id) ON DELETE CASCADE,
  FOREIGN KEY(owner_id, course_id) REFERENCES nsu.courses(owner_id,id) ON DELETE CASCADE
);

CREATE TABLE nsu.policies (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL,
  course_id uuid NOT NULL,
  version integer NOT NULL CHECK (version > 0),
  state text NOT NULL CHECK (state IN ('draft','confirmed','rejected')),
  current boolean NOT NULL DEFAULT false CHECK (NOT current OR state = 'confirmed'),
  outline_digest text,
  outline_requested_at timestamptz,
  data jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE(owner_id,id), UNIQUE(owner_id, course_id, version),
  FOREIGN KEY(owner_id, course_id) REFERENCES nsu.courses(owner_id,id) ON DELETE CASCADE
);
CREATE UNIQUE INDEX one_current_policy ON nsu.policies(owner_id,course_id) WHERE current;
CREATE TABLE nsu.study_plans (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL REFERENCES nsu.profiles ON DELETE CASCADE,
  state text NOT NULL CHECK (state IN ('draft','active','archived','rejected')),
  data jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE(owner_id,id)
);
CREATE UNIQUE INDEX one_active_plan ON nsu.study_plans(owner_id) WHERE state='active';

-- Record families share provenance and lifecycle columns. Payloads are typed at the service boundary.
DO $$
DECLARE name text;
BEGIN
  FOREACH name IN ARRAY ARRAY['messages','materials','assessments','results','attendance_sessions',
      'attendance_summaries','history','history_overviews','course_grades','events','tasks','candidates','notifications'] LOOP
    EXECUTE format('CREATE TABLE nsu.%I (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      owner_id uuid NOT NULL REFERENCES nsu.profiles ON DELETE CASCADE,
      course_id uuid,
      connection_id uuid,
      source_id text,
      external_course_key text,
      source_url text,
      source text NOT NULL CHECK (source IN (''manual'',''import'',''mock'',''developer'',''live'',''ai'',''system'')),
      occurred_on date,
      data jsonb NOT NULL CHECK (jsonb_typeof(data) = ''object''),
      created_at timestamptz NOT NULL DEFAULT now(),
      updated_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE(owner_id,id),
      UNIQUE(owner_id,connection_id,source_id),
      FOREIGN KEY(owner_id,course_id) REFERENCES nsu.courses(owner_id,id) ON DELETE CASCADE,
      FOREIGN KEY(owner_id,connection_id) REFERENCES nsu.connections(owner_id,id) ON DELETE CASCADE
    )', name);
    EXECUTE format('CREATE INDEX ON nsu.%I(owner_id,course_id,occurred_on,id)', name);
    EXECUTE format('CREATE INDEX ON nsu.%I(owner_id,occurred_on,id)', name);
  END LOOP;
END $$;
ALTER TABLE nsu.assessments ADD COLUMN category_override text;
ALTER TABLE nsu.attendance_sessions ADD COLUMN correction jsonb;
ALTER TABLE nsu.results ADD COLUMN assessment_id uuid,
  ADD FOREIGN KEY(owner_id,assessment_id) REFERENCES nsu.assessments(owner_id,id) ON DELETE CASCADE;
CREATE UNIQUE INDEX one_assessment_result ON nsu.results(owner_id,assessment_id) WHERE assessment_id IS NOT NULL;
ALTER TABLE nsu.tasks ADD COLUMN plan_id uuid,
  ADD FOREIGN KEY(owner_id,plan_id) REFERENCES nsu.study_plans(owner_id,id) ON DELETE CASCADE;
CREATE INDEX tasks_plan ON nsu.tasks(owner_id,plan_id);
ALTER TABLE nsu.candidates ADD COLUMN message_id uuid NOT NULL,
  ADD FOREIGN KEY(owner_id,message_id) REFERENCES nsu.messages(owner_id,id) ON DELETE CASCADE;
ALTER TABLE nsu.candidates ADD COLUMN message_revision text NOT NULL;
ALTER TABLE nsu.candidates ADD UNIQUE(owner_id,message_id,message_revision);
ALTER TABLE nsu.events ADD COLUMN candidate_id uuid,
  ADD FOREIGN KEY(owner_id,candidate_id) REFERENCES nsu.candidates(owner_id,id) ON DELETE CASCADE;
CREATE UNIQUE INDEX one_event_candidate ON nsu.events(owner_id,candidate_id) WHERE candidate_id IS NOT NULL;
ALTER TABLE nsu.notifications ADD COLUMN reminder_key text NOT NULL,
  ADD COLUMN deliver_at timestamptz NOT NULL,
  ADD COLUMN event_id uuid,
  ADD COLUMN task_id uuid,
  ADD CHECK (num_nonnulls(event_id,task_id)=1),
  ADD FOREIGN KEY(owner_id,event_id) REFERENCES nsu.events(owner_id,id) ON DELETE CASCADE,
  ADD FOREIGN KEY(owner_id,task_id) REFERENCES nsu.tasks(owner_id,id) ON DELETE CASCADE,
  ADD UNIQUE(owner_id,reminder_key);
CREATE INDEX notifications_delivery ON nsu.notifications(owner_id,deliver_at);

CREATE TABLE nsu.jobs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL REFERENCES nsu.profiles ON DELETE CASCADE,
  connection_id uuid,
  kind text NOT NULL CHECK (kind IN ('sync','inbox','outline','planner')),
  state text NOT NULL DEFAULT 'queued' CHECK (state IN ('queued','running','succeeded','failed','cancelled')),
  dedupe_key text NOT NULL,
  payload jsonb NOT NULL,
  result jsonb,
  error_code text,
  attempt integer NOT NULL DEFAULT 0,
  available_at timestamptz NOT NULL DEFAULT now(),
  lease_until timestamptz,
  lease_token uuid,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY(owner_id,connection_id) REFERENCES nsu.connections(owner_id,id) ON DELETE CASCADE
);
CREATE UNIQUE INDEX job_pending ON nsu.jobs(owner_id,dedupe_key) WHERE state IN ('queued','running');
CREATE INDEX job_due ON nsu.jobs(available_at,created_at) WHERE state IN ('queued','running');
CREATE INDEX job_owner ON nsu.jobs(owner_id,created_at);
CREATE TABLE nsu.audit (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  owner_id uuid NOT NULL REFERENCES nsu.profiles ON DELETE CASCADE,
  action text NOT NULL,
  target uuid,
  created_at timestamptz NOT NULL DEFAULT now()
);

DO $$
DECLARE item record;
BEGIN
  FOR item IN SELECT tablename AS name FROM pg_tables WHERE schemaname='nsu' LOOP
    EXECUTE format('ALTER TABLE nsu.%I ENABLE ROW LEVEL SECURITY', item.name);
    EXECUTE format('ALTER TABLE nsu.%I FORCE ROW LEVEL SECURITY', item.name);
    EXECUTE format('CREATE POLICY owned ON nsu.%I TO nsu_app USING (owner_id=nsu.actor())
      WITH CHECK (owner_id=nsu.actor())', item.name);
    EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON nsu.%I TO nsu_app', item.name);
  END LOOP;
END $$;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA nsu TO nsu_app;
-- Dispatch can see queue routing columns and due schedules. It cannot read payloads, academic rows or credentials.
CREATE POLICY dispatch_jobs ON nsu.jobs TO nsu_dispatch USING (true) WITH CHECK (true);
GRANT SELECT (id,owner_id,kind,state,available_at,attempt,lease_until,created_at)
  ON nsu.jobs TO nsu_dispatch;
GRANT UPDATE (state,attempt,lease_until,lease_token,updated_at) ON nsu.jobs TO nsu_dispatch;
CREATE POLICY dispatch_connections ON nsu.connections FOR SELECT TO nsu_dispatch USING (true);
GRANT SELECT (id,owner_id,next_sync_at,state) ON nsu.connections TO nsu_dispatch;
