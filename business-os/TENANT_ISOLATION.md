# Tenant isolation and resource access boundary

Status: **tenant-resolution reference module implemented; persistence and HTTP enforcement are not wired**.

## Security objective

Every authenticated request that can access tenant-owned data must resolve to exactly one active tenant through trusted server-side membership state. A tenant ID supplied by a browser, agent, request body, query parameter, URL path or arbitrary header is never an authority source.

## Required request sequence

1. Validate the bearer token cryptographically (issuer, audience, allowed algorithm, signature, iat, nbf, exp, jti, key rotation and revocation/session policy).
2. Construct the minimal VerifiedPrincipal from verified claims.
3. Resolve active membership using the exact verified (issuer, subject) pair through a trusted membership store.
4. Require exactly one active tenant. If membership is missing, disabled, ambiguous, malformed or unavailable, deny the request.
5. Create an immutable TenantContext for that request. Never reuse it across requests or background jobs.
6. Apply tenant predicates to every read, insert, update, delete, join, aggregate, export, artifact lookup, approval, budget event and audit query.
7. Verify resource ownership before returning data or performing a state transition.
8. Include tenant and actor identity in audit events without recording bearer tokens or unnecessary personal data.

## Implemented reference boundary

control_plane/tenant_boundary.py provides:

- resolve_tenant_context(principal, membership_lookup): accepts only a VerifiedPrincipal, calls a trusted resolver with issuer and subject, and fails closed on lookup errors or missing membership.
- UUID validation and canonicalization for tenant IDs.
- An immutable TenantContext binding tenant ID, issuer, actor subject and membership role. A process-local HMAC seal detects context field tampering; contexts are not portable across process restarts.
- require_tenant_access(context, resource_tenant_id): rejects malformed contexts and cross-tenant resource access using constant-time comparison.

Synthetic tests cover successful lookup, missing membership, resolver outage, unverified principals, malformed/noncanonical IDs, same-tenant access, cross-tenant denial, context tampering and role enforcement. Package import regression coverage includes the module.

## Explicit limitations

This is a pure reference helper, not a complete tenant security system:

- No persistent membership table or membership administration workflow exists.
- No invitation, tenant switching, membership revocation or role-per-tenant model exists.
- The HTTP transport does not call the resolver and all business handlers remain 501.
- SQLite task/approval/outbox tables do not have tenant ownership columns.
- No repository query layer injects tenant predicates or prevents unscoped SQL.
- The reference PostgreSQL schema has not yet been revised or executed with tenant ownership constraints.
- No PostgreSQL RLS policies, role/grant review or cross-tenant integration tests exist.
- No background job context propagation or tenant-bound idempotency namespace exists.

## Database requirements before any data handler is enabled

- Add tenants and tenant_memberships with unique issuer/subject membership and explicit active/disabled state.
- Add non-null tenant_id to every tenant-owned record.
- Use composite foreign keys such as (tenant_id, project_id) and (tenant_id, task_id) so cross-tenant references are structurally impossible.
- Scope idempotency keys, approval IDs, artifacts, budget reservations, outbox intents and audit references to tenant.
- Use transaction-local tenant context and database-enforced policies where supported; do not assume a privileged service role is constrained by RLS.
- Keep the database schema private and backend-only. The API must enforce tenant predicates even when using a service role.
- Deny queries without a tenant context. Test both direct row access and indirect leakage through counts, errors, joins, search and timing-sensitive existence checks.
- Keep platform-wide operations on a separately reviewed, separately authenticated administrative path.

## Required security tests

- Tenant A cannot read, mutate, approve, cancel, export or infer Tenant B resources.
- Tenant A cannot attach a task to Tenant B's project or artifact.
- Reusing an idempotency key across tenants does not collide or disclose the other tenant's result.
- An inactive or revoked membership is denied immediately according to the documented revocation SLA.
- Missing, ambiguous or unavailable membership state fails closed.
- Tenant identity from request payload/path/header is ignored.
- Background jobs retain the original tenant context and cannot change it from task input.
- Audit and billing aggregates are tenant-scoped; platform-wide aggregates require an explicit administrative principal.
- A privileged database credential cannot accidentally bypass application tenant predicates.
- Tenant switching requires an explicit authenticated membership selection and a fresh server-side authorization decision.

## Activation gate

Do not implement or enable task read/write HTTP handlers until membership persistence, tenant-scoped repository methods, database constraints, API context propagation and cross-tenant integration tests are complete and reviewed. The current helper is a foundation only.


## PostgreSQL reference DDL draft

A companion draft exists at database/tenant-isolation-reference.sql. It sketches tenant and membership registries, tenant_id columns for operational tables, composite tenant/resource foreign keys, tenant-scoped idempotency uniqueness, and transaction-local app.tenant_id RLS policies.

**This SQL is a design draft only.** It has not been parsed by PostgreSQL, executed, reviewed against a concrete Supabase role configuration, or tested. It assumes a new empty Business OS database. It is not a migration for an existing database. In particular, the application must not use a BYPASSRLS credential for tenant data access; Supabase service_role can bypass RLS. A restricted application role and separately controlled membership lookup are required before use.


## HTTP transport resource bound

The HTTP transport shell now uses BoundedThreadingHTTPServer with a default 16-worker semaphore, a bounded request backlog, and a five-second accepted-socket timeout. Excess connections receive 503 instead of creating unbounded worker threads. The 198-test hosted CI run includes two loopback tests for configuration validation and overload behavior. This does not replace network-level rate limiting, a reverse proxy, TLS, or production-grade denial-of-service controls.


## Tenant-scoped SQLite repository prototype

An additive `tenant_sqlite_repository.py` reference module provides a small tenant-owned record store without changing the existing control-plane SQLite schema. Every read and write requires a resolver-sealed `TenantContext`; SQL predicates and primary keys include `tenant_id`. Record identifiers and idempotency keys are unique within a tenant. Exact idempotent replay is accepted; reuse with changed intent is rejected. The store applies private filesystem checks and bounded list results.

Synthetic tests cover cross-tenant read/list isolation, identical record IDs across tenants, tenant-scoped idempotency, changed-intent replay rejection, duplicate records, forged contexts, bounded listing and symlink paths.

This is not a migration, is not connected to the HTTP API, and does not replace `SQLiteControlPlane`. It has no production membership database, tenant role authorization, PostgreSQL/RLS implementation, hosted multi-process coordination or external security review. Do not point it at NOREVYO production data.


## Local membership registry prototype

A separate `SQLiteTenantMembershipStore` now provides a private, single-host membership registry. It maps verified identity issuer+subject pairs to tenant UUIDs and tenant roles, ignores disabled memberships, and fails closed if an identity has multiple active tenant memberships. The resolver can use `lookup_active_tenant` directly as its trusted membership callback.

Synthetic tests cover single membership resolution, missing and disabled memberships, ambiguous multi-tenant identities, deactivation, duplicate membership and invalid role/identity/tenant values.

This registry is a local reference only. It is not connected to an authenticated provisioning API, does not itself authenticate callers, and does not authenticate provisioning callers or connect to API routes. The tenant resolver now carries the stored role in an HMAC-sealed `TenantContext`; the isolated SQLite record prototype denies writes to `viewer` and allows writes only to `owner`, `admin` and `operator`. Multi-tenant selection remains intentionally blocked. Do not use it for NOREVYO production identity or customer data.
