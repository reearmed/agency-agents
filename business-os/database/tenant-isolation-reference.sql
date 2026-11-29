-- REFERENCE ONLY: tenant ownership extension for a NEW, isolated Business OS database.
-- Apply only after reviewing TENANT_ISOLATION.md and validating against the exact
-- PostgreSQL/Supabase version and restricted application-role design.
-- NEVER execute against NOREVYO production or an existing database.
-- This file is not run by CI and has not been executed against PostgreSQL.
BEGIN;

CREATE TABLE business_os.tenants (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  slug text NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9][a-z0-9-]{1,62}$'),
  display_name text NOT NULL,
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','suspended','closed')),
  created_at timestamptz NOT NULL DEFAULT now()
);

-- This initial model permits exactly one active tenant per identity.
-- Multi-tenant membership and tenant switching require a separate reviewed flow.
CREATE TABLE business_os.tenant_memberships (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES business_os.tenants(id) ON DELETE RESTRICT,
  issuer text NOT NULL CHECK (length(issuer) BETWEEN 1 AND 512),
  subject text NOT NULL CHECK (length(subject) BETWEEN 1 AND 256),
  role text NOT NULL CHECK (role IN (
    'business-os:operator',
    'business-os:human-approver',
    'business-os:budget-operator',
    'business-os:independent-verifier'
  )),
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','disabled')),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, issuer, subject)
);

CREATE UNIQUE INDEX tenant_memberships_one_active_tenant_per_identity
  ON business_os.tenant_memberships(issuer, subject)
  WHERE status = 'active';

-- Business units are platform-wide portfolio categories. Every operational
-- record below is tenant-owned and carries tenant_id.
ALTER TABLE business_os.projects
  DROP CONSTRAINT IF EXISTS projects_unit_key_slug_key;
ALTER TABLE business_os.projects
  ADD COLUMN tenant_id uuid NOT NULL REFERENCES business_os.tenants(id) ON DELETE RESTRICT;
ALTER TABLE business_os.projects
  ADD CONSTRAINT projects_tenant_id_id_key UNIQUE (tenant_id, id);
ALTER TABLE business_os.projects
  ADD CONSTRAINT projects_tenant_unit_slug_key UNIQUE (tenant_id, unit_key, slug);

ALTER TABLE business_os.tasks
  DROP CONSTRAINT IF EXISTS tasks_idempotency_key_key;
ALTER TABLE business_os.tasks
  ADD COLUMN tenant_id uuid NOT NULL REFERENCES business_os.tenants(id) ON DELETE RESTRICT;
ALTER TABLE business_os.tasks
  ADD CONSTRAINT tasks_tenant_id_id_key UNIQUE (tenant_id, id);
ALTER TABLE business_os.tasks
  ADD CONSTRAINT tasks_tenant_idempotency_key_key UNIQUE (tenant_id, idempotency_key);
ALTER TABLE business_os.tasks
  ADD CONSTRAINT tasks_tenant_project_fk
  FOREIGN KEY (tenant_id, project_id)
  REFERENCES business_os.projects(tenant_id, id) ON DELETE RESTRICT;
ALTER TABLE business_os.tasks
  ADD CONSTRAINT tasks_tenant_parent_fk
  FOREIGN KEY (tenant_id, parent_task_id)
  REFERENCES business_os.tasks(tenant_id, id) ON DELETE RESTRICT;

ALTER TABLE business_os.task_events
  ADD COLUMN tenant_id uuid NOT NULL REFERENCES business_os.tenants(id) ON DELETE RESTRICT;
ALTER TABLE business_os.task_events
  ADD CONSTRAINT task_events_tenant_task_fk
  FOREIGN KEY (tenant_id, task_id)
  REFERENCES business_os.tasks(tenant_id, id) ON DELETE RESTRICT;

ALTER TABLE business_os.approvals
  ADD COLUMN tenant_id uuid NOT NULL REFERENCES business_os.tenants(id) ON DELETE RESTRICT;
ALTER TABLE business_os.approvals
  ADD CONSTRAINT approvals_tenant_task_fk
  FOREIGN KEY (tenant_id, task_id)
  REFERENCES business_os.tasks(tenant_id, id) ON DELETE RESTRICT;

ALTER TABLE business_os.artifacts
  ADD COLUMN tenant_id uuid NOT NULL REFERENCES business_os.tenants(id) ON DELETE RESTRICT;
ALTER TABLE business_os.artifacts
  ADD CONSTRAINT artifacts_tenant_task_fk
  FOREIGN KEY (tenant_id, task_id)
  REFERENCES business_os.tasks(tenant_id, id) ON DELETE RESTRICT;

ALTER TABLE business_os.experiments
  ADD COLUMN tenant_id uuid NOT NULL REFERENCES business_os.tenants(id) ON DELETE RESTRICT;
ALTER TABLE business_os.experiments
  ADD CONSTRAINT experiments_tenant_project_fk
  FOREIGN KEY (tenant_id, project_id)
  REFERENCES business_os.projects(tenant_id, id) ON DELETE RESTRICT;

ALTER TABLE business_os.cost_events
  ADD COLUMN tenant_id uuid NOT NULL REFERENCES business_os.tenants(id) ON DELETE RESTRICT;
ALTER TABLE business_os.cost_events
  ADD CONSTRAINT cost_events_tenant_task_fk
  FOREIGN KEY (tenant_id, task_id)
  REFERENCES business_os.tasks(tenant_id, id) ON DELETE RESTRICT;

ALTER TABLE business_os.prospect_records
  ADD COLUMN tenant_id uuid NOT NULL REFERENCES business_os.tenants(id) ON DELETE RESTRICT;

ALTER TABLE business_os.integration_grants
  ADD COLUMN tenant_id uuid NOT NULL REFERENCES business_os.tenants(id) ON DELETE RESTRICT;

CREATE INDEX projects_tenant_status_idx
  ON business_os.projects(tenant_id, status, created_at);
CREATE INDEX tasks_tenant_status_created_idx
  ON business_os.tasks(tenant_id, status, created_at);
CREATE INDEX task_events_tenant_task_created_idx
  ON business_os.task_events(tenant_id, task_id, created_at);
CREATE INDEX approvals_tenant_pending_expiry_idx
  ON business_os.approvals(tenant_id, decision, expires_at);
CREATE INDEX artifacts_tenant_task_idx
  ON business_os.artifacts(tenant_id, task_id);
CREATE INDEX experiments_tenant_status_idx
  ON business_os.experiments(tenant_id, status);
CREATE INDEX cost_events_tenant_date_idx
  ON business_os.cost_events(tenant_id, occurred_at);
CREATE INDEX prospect_records_tenant_retention_idx
  ON business_os.prospect_records(tenant_id, suppression_status, retention_until);
CREATE INDEX integration_grants_tenant_status_idx
  ON business_os.integration_grants(tenant_id, status);

-- The app must use a restricted PostgreSQL role that does NOT have BYPASSRLS.
-- Do not assume Supabase service_role is constrained by RLS: it can bypass RLS.
-- The server sets app.tenant_id transaction-locally after trusted membership lookup.
DO $$
DECLARE
  table_name text;
BEGIN
  FOREACH table_name IN ARRAY ARRAY[
    'projects','tasks','task_events','approvals','artifacts',
    'experiments','cost_events','prospect_records','integration_grants'
  ]
  LOOP
    EXECUTE format('ALTER TABLE business_os.%I ENABLE ROW LEVEL SECURITY', table_name);
    EXECUTE format('ALTER TABLE business_os.%I FORCE ROW LEVEL SECURITY', table_name);
    EXECUTE format(
      'CREATE POLICY tenant_isolation ON business_os.%I USING (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid) WITH CHECK (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid)',
      table_name
    );
  END LOOP;
END
$$;

-- Membership lookup is a separate trusted service operation: do not grant
-- tenant_memberships access to anon/authenticated clients or agent processes.
ALTER TABLE business_os.tenants ENABLE ROW LEVEL SECURITY;
ALTER TABLE business_os.tenant_memberships ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON business_os.tenants, business_os.tenant_memberships
  FROM PUBLIC, anon, authenticated;
GRANT ALL PRIVILEGES ON business_os.tenants, business_os.tenant_memberships
  TO service_role;

COMMENT ON TABLE business_os.tenant_memberships IS
  'Private membership registry. Access only through the trusted identity/membership service; never expose through Data API.';
COMMENT ON TABLE business_os.tasks IS
  'Tenant-owned tasks. Every application query must use a restricted non-BYPASSRLS role and transaction-local app.tenant_id.';

COMMIT;
